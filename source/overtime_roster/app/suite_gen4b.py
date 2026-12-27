"""Frostbite Gen4b engine (read side + format helpers) for the Suite tab.

Covers TOC chunk tables (556-byte header), bundle tables/records, bundle manifests, stored/Oodle chunk blocks,
bundle index build/cache, CAS path resolution and fresh-resolving chunk reads. The write planners live here too
(step B2) but are added after the read side. Pure stdlib; headless (no Controller/Part/shell imports).
Credit: Centre Ice Mods for the Frostbite Gen4b layout.
"""
import hashlib
import json
import os
import struct
import uuid
from collections import OrderedDict

from . import suite_common, suite_oodle
from .suite_common import (
    Cancelled, OodleMissing, OODLE_MISSING_MESSAGE, SuiteError,
    guid_le, guid_le_bytes, guid_toc, guid_toc_bytes,
)

TOC_HEADER = 556
TOC_MAGIC = b'\x00\xd1\xce'
MANIFEST_MAGIC = b'\xd6\x8e\x79\x9d'
MANIFEST_MAX = 64 * 1024 * 1024
MAX_BUNDLES = 500_000
MAX_BUNDLE_ENTRIES = 200_000
MAX_MANIFEST_ENTRIES = 100_000
TOC_MAGIC_MESSAGE = 'This file is not a Frostbite TOC file.'
TOC_DAMAGED_MESSAGE = 'The TOC file is damaged (its tables run past the end of the file).'


def is_layout_toc(data):
    """True for Frostbite's layout.toc (the superBundles table): it shares the 3-byte TOC magic but is not
    a chunk table. Chunk readers skip it; snapshot/hash/backup bookkeeping still keeps its raw bytes."""
    try:
        head = bytes(data[TOC_HEADER:TOC_HEADER + 256])
    except Exception:  # noqa: BLE001 - not a buffer; let the caller treat it as a normal TOC/error
        return False
    return b'superBundles' in head
TOC_CHANGED_MESSAGE = 'The TOC changed after Overtime read it. Nothing was changed.'
INDEX_TOO_LARGE_MESSAGE = "The game's bundle index is larger than Overtime can hold. Nothing was changed."
SIZE_MESSAGE = "The game's copy of this file is not the size Overtime expected; nothing was changed."
MANIFEST_CHUNK_MISSING = 'The bundle manifest is damaged (the chunk entry is missing).'
READBACK_MESSAGE = 'The game files did not read back as what Overtime wrote. The stock files were put back.'
CONFLICT_TOC_MESSAGE = 'Two replacements change the same TOC location in different ways.'


def _u32be(data, pos):
    return struct.unpack_from('>I', data, pos)[0]


def _u16be(data, pos):
    return struct.unpack_from('>H', data, pos)[0]


def _u32le(data, pos):
    return struct.unpack_from('<I', data, pos)[0]


def _i32le(data, pos):
    return struct.unpack_from('<i', data, pos)[0]


def _u64be(data, pos):
    return struct.unpack_from('>Q', data, pos)[0]


def _u64le(data, pos):
    return struct.unpack_from('<Q', data, pos)[0]


def _write_u32be(buf, pos, value, *, what=TOC_DAMAGED_MESSAGE, code='toc_damage'):
    if not isinstance(value, int) or value < 0 or value > 0xFFFFFFFF:
        raise SuiteError(what, code)
    struct.pack_into('>I', buf, pos, value)


def _canon_guid(guid):
    try:
        return str(uuid.UUID(str(guid)))
    except (ValueError, AttributeError, TypeError):
        return str(guid or '').lower()


def _rel_abs(root, rel):
    return os.path.join(root, *str(rel).replace('/', '\\').split('\\'))


def _cancel(cancelled):
    if cancelled is not None and cancelled():
        raise Cancelled('Cancelled. Nothing was changed.', 'cancelled')


def _progress(progress, text, done=None, total=None):
    if progress is not None:
        progress(text, done, total)


# --- TOC file (chunk table) --------------------------------------------------------------------------------------------
class TocFile:
    """A Frostbite TOC file's chunk table and chunk locations (556-byte header)."""

    def __init__(self, data, path=''):
        self.path = path
        self.data = bytearray(data)

    @classmethod
    def load(cls, data, path=''):
        raw = bytes(data)
        if len(raw) < 620 or raw[0:3] != TOC_MAGIC:
            raise SuiteError(TOC_MAGIC_MESSAGE, 'toc_magic')
        toc = cls(raw, path)
        fields = toc._fields()
        if fields[5] != 0 and TOC_HEADER + fields[4] + fields[5] * 20 > len(raw):
            raise SuiteError(TOC_DAMAGED_MESSAGE, 'toc_damage')
        return toc

    def _fields(self):
        if len(self.data) < TOC_HEADER + 48:
            raise SuiteError(TOC_DAMAGED_MESSAGE, 'toc_damage')
        return [struct.unpack_from('>I', self.data, TOC_HEADER + 4 * i)[0] for i in range(12)]

    def entries(self):
        """Fresh list of chunk entries: guid, entry_pos, loc_pos, patch, catalog, cas, offset, size."""
        fields = self._fields()
        count = fields[5]
        if count == 0:
            return []
        table = TOC_HEADER + fields[4]
        locbase = TOC_HEADER + fields[6]
        if table + count * 20 > len(self.data):
            raise SuiteError(TOC_DAMAGED_MESSAGE, 'toc_damage')
        out = []
        for j in range(count):
            entry_pos = table + j * 20
            raw = bytes(self.data[entry_pos:entry_pos + 16])
            guid = guid_toc(raw)
            word = _u32be(self.data, entry_pos + 16)
            loc_pos = locbase + (word & 0xFFFFFF) * 4
            if loc_pos + 12 > len(self.data):
                continue
            loc_word = _u32be(self.data, loc_pos)
            out.append({
                'guid': guid,
                'entry_pos': entry_pos,
                'loc_pos': loc_pos,
                'patch': 1 if ((loc_word >> 16) & 0xFF) else 0,
                'catalog': (loc_word >> 8) & 0xFF,
                'cas': loc_word & 0xFF,
                'offset': _u32be(self.data, loc_pos + 4),
                'size': _u32be(self.data, loc_pos + 8),
            })
        return out

    def find(self, guid):
        """Canonical GUID lookup, fresh reads; None when absent."""
        want = _canon_guid(guid)
        for entry in self.entries():
            if entry['guid'] == want:
                return entry
        return None

    def repoint(self, loc_pos, offset, size):
        if loc_pos < 0 or loc_pos + 12 > len(self.data):
            raise SuiteError(TOC_DAMAGED_MESSAGE, 'toc_damage')
        _write_u32be(self.data, loc_pos + 4, offset)
        _write_u32be(self.data, loc_pos + 8, size)

    def repoint_to(self, loc_pos, patch, catalog, cas, offset, size):
        if loc_pos < 0 or loc_pos + 12 > len(self.data):
            raise SuiteError(TOC_DAMAGED_MESSAGE, 'toc_damage')
        if not (0 <= int(catalog) <= 255) or not (0 <= int(cas) <= 255):
            raise SuiteError('That CAS number is not valid.', 'cas')
        self.data[loc_pos + 1] = 1 if patch else 0
        self.data[loc_pos + 2] = int(catalog) & 0xFF
        self.data[loc_pos + 3] = int(cas) & 0xFF
        self.repoint(loc_pos, offset, size)

    def check_location(self, loc_pos, patch, catalog, cas, offset, size):
        """Precondition compare against scanned values; mismatch raises toc_changed."""
        if loc_pos < 0 or loc_pos + 12 > len(self.data):
            raise SuiteError(TOC_CHANGED_MESSAGE, 'toc_changed')
        loc_word = _u32be(self.data, loc_pos)
        cur_patch = 1 if ((loc_word >> 16) & 0xFF) else 0
        if (cur_patch != (1 if patch else 0)
                or ((loc_word >> 8) & 0xFF) != int(catalog)
                or (loc_word & 0xFF) != int(cas)
                or _u32be(self.data, loc_pos + 4) != int(offset)
                or _u32be(self.data, loc_pos + 8) != int(size)):
            raise SuiteError(TOC_CHANGED_MESSAGE, 'toc_changed')
        return True

    def to_bytes(self):
        return bytes(self.data)


# --- bundle record walker ---------------------------------------------------------------------------------------------
def walk_bundle_record(toc_bytes, record_at):
    """Walk one inline bundle record; record_at is the TOC-row recordOffset (relative to the 556 header).

    Returns per entry {ordinal, loc_word_pos, patch, catalog, cas, pair_pos, offset, size}; entry 0 is the manifest.
    """
    data = bytes(toc_bytes)
    rec = TOC_HEADER + int(record_at)
    n = len(data)

    def damaged():
        raise SuiteError(TOC_DAMAGED_MESSAGE, 'toc_damage')

    if rec < TOC_HEADER or rec + 20 > n:
        damaged()
    name_off = _u32be(data, rec + 8)
    count = _u32be(data, rec + 12)
    if _u32be(data, rec + 16) != 32:
        damaged()
    if count < 1 or count > MAX_BUNDLE_ENTRIES:
        damaged()
    flags_at = rec + name_off
    if flags_at < rec + 32 or flags_at + count > n:
        damaged()
    cursor = rec + 32
    patch = catalog = cas = 0
    have_loc = False
    out = []
    for k in range(count):
        flag = data[flags_at + k]
        loc_word_pos = None
        if flag == 1 or (flag & 0x80):
            if cursor + 4 > flags_at:
                damaged()
            loc_word_pos = cursor
            word = _u32be(data, cursor)
            patch = (word >> 16) & 0xFF
            catalog = (word >> 8) & 0xFF
            cas = word & 0xFF
            have_loc = True
            cursor += 4
        if not have_loc or cursor + 8 > flags_at:
            damaged()
        pair_pos = cursor
        offset = _u32be(data, cursor)
        size = _u32be(data, cursor + 4)
        cursor += 8
        out.append({
            'ordinal': k,
            'loc_word_pos': loc_word_pos,
            'patch': patch,
            'catalog': catalog,
            'cas': cas,
            'pair_pos': pair_pos,
            'offset': offset,
            'size': size,
        })
    return out


# --- bundle manifest --------------------------------------------------------------------------------------------------
class Manifest:
    """A parsed bundle manifest (EBX/RES/chunk tables, SHA-1s, strings and chunk metadata)."""

    def __init__(self, ebx=None, res=None, chunks=None, chunk_meta=b'', magic=MANIFEST_MAGIC):
        self.ebx = list(ebx or [])
        self.res = list(res or [])
        self.chunks = list(chunks or [])
        self.chunk_meta = bytes(chunk_meta or b'')
        self.magic = bytes(magic)

    @classmethod
    def parse(cls, data):
        b = bytes(data)

        def bad(why):
            raise SuiteError(f'The bundle manifest is damaged ({why}).', 'manifest')

        if len(b) < 40:
            bad('its header is too short')
        if _u32be(b, 0) != len(b) - 4:
            bad('its size does not match its payload')
        magic = b[4:8]
        if magic != MANIFEST_MAGIC:
            bad('its magic is not a bundle manifest')
        total = _i32le(b, 8)
        n_ebx = _i32le(b, 12)
        n_res = _i32le(b, 16)
        n_chunks = _i32le(b, 20)
        strings = _u32le(b, 24)
        meta_off = _u32le(b, 28)
        meta_len = _u32le(b, 32)
        if n_ebx < 0 or n_res < 0 or n_chunks < 0 or total != n_ebx + n_res + n_chunks or total > MAX_MANIFEST_ENTRIES:
            bad('its counts are not valid')
        if strings < 32:
            bad('its string table is not valid')
        sha_table = 36
        ebx_table = sha_table + 20 * total
        res_table = ebx_table + 8 * n_ebx
        res_types = res_table + 8 * n_res
        res_meta = res_types + 4 * n_res
        res_rid = res_meta + 16 * n_res
        chunks_at = res_rid + 8 * n_res
        if chunks_at + 24 * n_chunks > len(b) or 4 + strings > len(b):
            bad('its tables run past its payload')

        def name_at(offset):
            if offset < 0 or 4 + strings + offset >= len(b):
                bad('a name is outside its string table')
            start = 4 + strings + offset
            end = b.find(b'\x00', start)
            if end < 0:
                bad('a name is not terminated')
            try:
                name = b[start:end].decode('ascii')
            except UnicodeDecodeError:
                bad('a name is not printable ASCII')
            if not name or any(not (' ' <= ch <= '~') for ch in name):
                bad('a name is not printable ASCII')
            return name

        ebx = []
        res = []
        chunks = []
        names_ebx = set()
        names_res = set()
        for i in range(total):
            sha = b[sha_table + 20 * i:sha_table + 20 * (i + 1)]
            if i < n_ebx:
                row = ebx_table + 8 * i
                name = name_at(_i32le(b, row))
                if name in names_ebx:
                    bad(f'duplicate EBX name {name}')
                names_ebx.add(name)
                ebx.append({'name': name, 'original_size': _u32le(b, row + 4), 'sha1': sha})
            elif i < n_ebx + n_res:
                k = i - n_ebx
                row = res_table + 8 * k
                name = name_at(_i32le(b, row))
                if name in names_res:
                    bad(f'duplicate RES name {name}')
                names_res.add(name)
                res.append({
                    'name': name,
                    'original_size': _u32le(b, row + 4),
                    'sha1': sha,
                    'type': _u32le(b, res_types + 4 * k),
                    'meta': b[res_meta + 16 * k:res_meta + 16 * (k + 1)],
                    'rid': _u64le(b, res_rid + 8 * k),
                })
            else:
                k = i - n_ebx - n_res
                row = chunks_at + 24 * k
                guid = guid_le(b[row:row + 16])
                lo = _u32le(b, row + 16)
                ls = _u32le(b, row + 20)
                if lo + ls > 0xFFFFFFFF:
                    bad("a chunk's logical range exceeds 4 GB")
                chunks.append({'guid': guid, 'logical_offset': lo, 'logical_size': ls, 'sha1': sha})
        if len({c['guid'] for c in chunks}) != len(chunks):
            bad('a bundle cannot contain the same chunk ID twice')
        if meta_len and not n_chunks:
            bad('chunk metadata requires a chunk')
        chunk_meta = b''
        if meta_len:
            if meta_off < 32 or 4 + meta_off + meta_len > len(b):
                bad('chunk metadata runs past the bundle manifest')
            chunk_meta = b[4 + meta_off:4 + meta_off + meta_len]
        return cls(ebx, res, chunks, chunk_meta, magic)

    @classmethod
    def load(cls, data):
        return cls.parse(data)

    @classmethod
    def build(cls, ebx=None, res=None, chunks=None, chunk_meta=b'', magic=MANIFEST_MAGIC):
        """Construct a Manifest from entry dicts (same shape as parse() returns)."""
        return cls(ebx, res, chunks, chunk_meta, magic)

    def to_bytes(self):
        def bad(why):
            raise SuiteError(f'The bundle manifest is damaged ({why}).', 'manifest')

        if len(self.magic) != 4:
            bad('a four-byte bundle-manifest magic is required')
        ebx_names = set()
        res_names = set()
        for item in self.ebx:
            name = item.get('name', '')
            if not isinstance(name, str) or not name or any(not (' ' <= ch <= '~') for ch in name):
                bad('EBX names must be printable ASCII')
            if name in ebx_names:
                bad(f'duplicate EBX name {name}')
            ebx_names.add(name)
            if len(item.get('sha1', b'')) != 20:
                bad('invalid SHA1 length')
        for item in self.res:
            name = item.get('name', '')
            if not isinstance(name, str) or not name or any(not (' ' <= ch <= '~') for ch in name):
                bad('RES names must be printable ASCII')
            if name in res_names:
                bad(f'duplicate RES name {name}')
            res_names.add(name)
            if len(item.get('sha1', b'')) != 20 or len(item.get('meta', b'')) != 16:
                bad('invalid SHA1 or RES metadata length')
        chunk_ids = set()
        for item in self.chunks:
            if len(item.get('sha1', b'')) != 20:
                bad('invalid SHA1 length')
            guid = str(item.get('guid', ''))
            try:
                uuid.UUID(guid)
            except (ValueError, AttributeError, TypeError):
                bad('invalid chunk GUID')
            if guid in chunk_ids:
                bad('a bundle cannot contain the same chunk ID twice')
            chunk_ids.add(guid)
            if int(item.get('logical_offset', 0)) + int(item.get('logical_size', 0)) > 0xFFFFFFFF:
                bad("a chunk's logical range exceeds 4 GB")
        if self.chunks and len(self.chunk_meta) and len(self.chunk_meta) > 0xFFFFFFFF:
            bad('chunk metadata is too large')
        if not self.chunks and self.chunk_meta:
            bad('chunk metadata requires a chunk')
        if len(self.ebx) + len(self.res) + len(self.chunks) > MAX_MANIFEST_ENTRIES:
            bad('too many entries')

        strings = {}
        order = []
        string_bytes = 0

        def string_offset(name):
            nonlocal string_bytes
            if name in strings:
                return strings[name]
            off = string_bytes
            strings[name] = off
            order.append(name)
            string_bytes += len(name.encode('ascii')) + 1
            return off

        ebx_offsets = [(string_offset(item['name']), int(item['original_size'])) for item in self.ebx]
        res_offsets = [(string_offset(item['name']), int(item['original_size'])) for item in self.res]

        body = bytearray()
        for item in self.ebx:
            body.extend(item['sha1'])
        for item in self.res:
            body.extend(item['sha1'])
        for item in self.chunks:
            body.extend(item['sha1'])
        for off, original_size in ebx_offsets:
            body.extend(struct.pack('<II', off, original_size & 0xFFFFFFFF))
        for off, original_size in res_offsets:
            body.extend(struct.pack('<II', off, original_size & 0xFFFFFFFF))
        for item in self.res:
            body.extend(struct.pack('<I', int(item.get('type', 0)) & 0xFFFFFFFF))
        for item in self.res:
            body.extend(bytes(item.get('meta', b'')))
        for item in self.res:
            body.extend(struct.pack('<Q', int(item.get('rid', 0)) & 0xFFFFFFFFFFFFFFFF))
        for item in self.chunks:
            body.extend(guid_le_bytes(item['guid']))
            body.extend(struct.pack('<II', int(item['logical_offset']) & 0xFFFFFFFF,
                                    int(item['logical_size']) & 0xFFFFFFFF))
        chunk_meta_offset = 0
        chunk_meta_length = 0
        if self.chunk_meta:
            chunk_meta_offset = len(body) + 32
            body.extend(self.chunk_meta)
            chunk_meta_length = len(self.chunk_meta)
        strings_offset = len(body) + 32
        for name in order:
            body.extend(name.encode('ascii'))
            body.append(0)
        while (len(body) + 36) % 16 != 0:
            body.append(0)
        header = bytearray(36)
        struct.pack_into('>I', header, 0, len(body) + 36 - 4)
        header[4:8] = self.magic
        struct.pack_into('<iiii', header, 8, len(self.ebx) + len(self.res) + len(self.chunks),
                         len(self.ebx), len(self.res), len(self.chunks))
        struct.pack_into('<III', header, 24, strings_offset, chunk_meta_offset, chunk_meta_length)
        return bytes(header + body)

    def _entries(self, kind):
        k = str(kind).lower()
        if k == 'ebx':
            return self.ebx
        if k in ('res', 'resource'):
            return self.res
        if k in ('chunk', 'chunks'):
            return self.chunks
        raise SuiteError(f'Unknown manifest kind: {kind}.', 'manifest')

    def names(self, kind):
        return [item['name'] for item in self._entries(kind)]

    def sha1_at(self, kind, index):
        k = str(kind).lower()
        if k == 'ebx':
            idx = len(self.ebx) * 0 + index
        elif k in ('res', 'resource'):
            idx = len(self.ebx) + index
        elif k in ('chunk', 'chunks'):
            idx = len(self.ebx) + len(self.res) + index
        else:
            raise SuiteError(f'Unknown manifest kind: {kind}.', 'manifest')
        if index < 0:
            raise SuiteError('That manifest index is not valid.', 'manifest')
        return 36 + 20 * idx

    def location_index(self, kind, index):
        k = str(kind).lower()
        if k == 'ebx':
            return 1 + index
        if k in ('res', 'resource'):
            return 1 + len(self.ebx) + index
        if k in ('chunk', 'chunks'):
            return 1 + len(self.ebx) + len(self.res) + index
        raise SuiteError(f'Unknown manifest kind: {kind}.', 'manifest')


def parse_manifest(data):
    return Manifest.parse(data)


def patch_sha1(manifest_bytes, kind, index, new_sha1):
    """Return a copy of manifest_bytes with exactly the 20-byte SHA-1 at (kind, index) replaced."""
    b = bytes(manifest_bytes)
    if len(new_sha1) != 20:
        raise SuiteError('A manifest SHA-1 must be 20 bytes.', 'manifest')
    if len(b) < 40 or _u32be(b, 0) != len(b) - 4 or b[4:8] != MANIFEST_MAGIC:
        raise SuiteError('The bundle manifest is damaged (its size does not match its payload).', 'manifest')
    n_ebx = _i32le(b, 12)
    n_res = _i32le(b, 16)
    n_chunks = _i32le(b, 20)
    k = str(kind).lower()
    if k == 'ebx':
        idx = index
    elif k in ('res', 'resource'):
        idx = n_ebx + index
    elif k in ('chunk', 'chunks'):
        idx = n_ebx + n_res + index
    else:
        raise SuiteError(f'Unknown manifest kind: {kind}.', 'manifest')
    if index < 0:
        raise SuiteError('That manifest index is not valid.', 'manifest')
    at = 36 + 20 * idx
    if at + 20 > len(b):
        raise SuiteError('The bundle manifest is damaged (a SHA-1 entry is out of range).', 'manifest')
    out = bytearray(b)
    out[at:at + 20] = bytes(new_sha1)
    return bytes(out)


# --- chunk block streams and Oodle ------------------------------------------------------------------------------------
MSG_BLOCK_TRUNCATED = 'Truncated block header.'
MSG_BLOCK_PAST = 'Block runs past the chunk.'
MSG_BLOCK_SIZE = "The block's stored data does not match its size."
MSG_OODLE_UNPACK = 'Oodle could not unpack a block. Nothing was changed.'

BLOCK_ERROR_CODES = {'block_type', 'block_truncated', 'block_past', 'block_size', 'oodle_unpack'}


def _codec(oodle):
    return suite_oodle if oodle is None else oodle


def _codec_available(codec):
    try:
        return bool(codec.available())
    except Exception:
        return False


def _parse_block_header(data, pos):
    if len(data) - pos < 8:
        raise SuiteError(MSG_BLOCK_TRUNCATED, 'block_truncated')
    word = _u32be(data, pos)
    raw_size = word & 0xFFFFFF
    if raw_size > 0xFFFFF:
        raise SuiteError(MSG_BLOCK_SIZE, 'block_size')
    typ = data[pos + 4]
    flags = data[pos + 5]
    stored_size = ((flags & 0x0F) << 16) | _u16be(data, pos + 6)
    if pos + 8 + stored_size > len(data):
        raise SuiteError(MSG_BLOCK_PAST, 'block_past')
    return raw_size, typ, flags, stored_size


def _decode_block_at(data, pos, oodle):
    raw_size, typ, _flags, stored_size = _parse_block_header(data, pos)
    payload = bytes(data[pos + 8:pos + 8 + stored_size])
    if typ == 0:
        if stored_size != raw_size:
            raise SuiteError(MSG_BLOCK_SIZE, 'block_size')
        return raw_size, typ, stored_size, payload
    if typ == 17:
        codec = _codec(oodle)
        if not _codec_available(codec):
            raise OodleMissing(OODLE_MISSING_MESSAGE, 'oodle')
        try:
            out = codec.decompress(payload, raw_size)
        except OodleMissing:
            raise
        except SuiteError:
            raise
        except Exception as exc:
            raise SuiteError(MSG_OODLE_UNPACK, 'oodle_unpack') from exc
        if not isinstance(out, (bytes, bytearray)) or len(out) != raw_size:
            raise SuiteError(MSG_OODLE_UNPACK, 'oodle_unpack')
        return raw_size, typ, stored_size, bytes(out)
    raise SuiteError(f'Unsupported block compression 0x{typ:02X}.', 'block_type')


def _encode_one(raw, codec=None):
    if len(raw) == 0:
        return b'\x00' * 8
    stored = bytes(raw)
    typ = 0
    if codec is not None and _codec_available(codec):
        try:
            comp = codec.compress(stored)
        except SuiteError:
            raise
        except Exception:
            comp = None
        if isinstance(comp, (bytes, bytearray)) and len(comp) < len(stored):
            stored = bytes(comp)
            typ = 17
    if len(stored) > 0xFFFFF:
        raise SuiteError(MSG_BLOCK_SIZE, 'block_size')
    header = struct.pack('>IBBH', len(raw) & 0xFFFFFF, typ,
                         0x70 | ((len(stored) >> 16) & 0x0F), len(stored) & 0xFFFF)
    return header + stored


class ChunkBlocks:
    """Stored/Oodle chunk block stream helpers (strict decode; loose probe_prefix for slot scans)."""

    @staticmethod
    def plausible_block_header(blob, pos=0, *, size=None):
        data = blob
        if pos < 0 or pos + 8 > len(data):
            return False
        avail = (len(data) - pos) if size is None else int(size)
        if avail == 8 and bytes(data[pos:pos + 8]) == b'\x00' * 8:
            return True
        if avail < 8:
            return False
        word = _u32be(data, pos)
        raw_size = word & 0xFFFFFF
        typ = data[pos + 4]
        flags = data[pos + 5]
        stored_size = ((flags & 0x0F) << 16) | _u16be(data, pos + 6)
        if typ not in (0, 17):
            return False
        if not (1 <= raw_size <= 0xFFFFF) or not (1 <= stored_size <= 0xFFFFF):
            return False
        if 8 + stored_size > avail:
            return False
        if typ == 0 and stored_size != raw_size:
            return False
        return True

    @staticmethod
    def decode_blocks(blob, oodle=None):
        data = bytes(blob)
        out = []
        pos = 0
        while pos < len(data):
            raw_size, typ, stored_size, raw = _decode_block_at(data, pos, oodle)
            out.append((pos, raw_size, typ, raw))
            pos += 8 + stored_size
        return out

    @staticmethod
    def decode(blob, oodle=None):
        return b''.join(raw for _pos, _raw_size, _typ, raw in ChunkBlocks.decode_blocks(blob, oodle))

    @staticmethod
    def decode_or_raw(blob, oodle=None):
        """Strict: decode a plausible block stream (errors raise); raw only when not a plausible stream."""
        data = bytes(blob)
        if not ChunkBlocks.plausible_block_header(data, 0):
            return data
        return ChunkBlocks.decode(data, oodle)

    @staticmethod
    def encode_blocks(raw, block_raw_size=262144, oodle=None):
        data = bytes(raw)
        if not (4096 <= int(block_raw_size) <= 0xFFFFF):
            raise SuiteError('The block size must be between 4096 and 1048575 bytes.', 'block_size')
        if len(data) == 0:
            return b'\x00' * 8
        codec = _codec(oodle)
        have = _codec_available(codec)
        out = bytearray()
        step = int(block_raw_size)
        for i in range(0, len(data), step):
            out.extend(_encode_one(data[i:i + step], codec if have else None))
        return bytes(out)

    @staticmethod
    def reencode_like(old_stored, new_raw, *, oodle=None):
        """Re-encode new_raw using the old block stream's RawSize sequence; verifies decode."""
        old = bytes(old_stored)
        new_raw = bytes(new_raw)
        if not ChunkBlocks.plausible_block_header(old, 0):
            raise SuiteError('The old stored chunk is not a block stream.', 'block_stream')
        raw_sizes = []
        pos = 0
        while pos < len(old):
            raw_size, typ, _flags, stored_size = _parse_block_header(old, pos)
            if typ not in (0, 17):
                raise SuiteError(f'Unsupported block compression 0x{typ:02X}.', 'block_type')
            if typ == 0 and stored_size != raw_size:
                raise SuiteError(MSG_BLOCK_SIZE, 'block_size')
            raw_sizes.append(raw_size)
            pos += 8 + stored_size
        total = sum(raw_sizes)
        if total != len(new_raw):
            raise SuiteError(f'New data is {len(new_raw)} bytes, the stored copy holds {total}.', 'size')
        codec = _codec(oodle)
        have = _codec_available(codec)
        out = bytearray()
        offset = 0
        for raw_size in raw_sizes:
            piece = new_raw[offset:offset + raw_size]
            offset += raw_size
            out.extend(_encode_one(piece, codec if have else None))
        result = bytes(out)
        try:
            decoded = ChunkBlocks.decode(result, oodle)
        except SuiteError as exc:
            raise SuiteError('Re-encoded chunk does not decode back.', 'reencode') from exc
        if decoded != new_raw:
            raise SuiteError('Re-encoded chunk does not decode back.', 'reencode')
        return result

    @staticmethod
    def stored_size(raw_len, block_raw_size=262144):
        raw_len = int(raw_len)
        block_raw_size = int(block_raw_size)
        blocks = max(1, (raw_len + block_raw_size - 1) // block_raw_size) if raw_len > 0 else 1
        return raw_len + 8 * blocks

    @staticmethod
    def probe_prefix(root, loc, min_raw=132, *, oodle=None, handles=None):
        """Loose prefix reader for slot scans; returns {'data', 'kind', 'problem'}."""
        return _probe_prefix(root, loc, min_raw, oodle=oodle, handles=handles)

    @staticmethod
    def read_prefix(root, loc, min_raw=132, *, oodle=None, handles=None):
        return ChunkBlocks.probe_prefix(root, loc, min_raw, oodle=oodle, handles=handles)['data']


# --- CAS path resolution and reads ------------------------------------------------------------------------------------
def _layers(root):
    data_abs = os.path.join(root, 'game', 'Data')
    patch_abs = None
    patch_rel = ''
    p1 = os.path.join(root, 'game', 'Patch')
    p2 = os.path.join(root, 'game-UPDATE', 'Patch')
    if os.path.isdir(p1):
        patch_abs, patch_rel = p1, 'game\\Patch'
    elif os.path.isdir(p2):
        patch_abs, patch_rel = p2, 'game-UPDATE\\Patch'
    layers = []
    if patch_abs is not None:
        layers.append((patch_abs, patch_rel))
    layers.append((data_abs, 'game\\Data'))
    return layers


def list_tocs(root):
    """[(root-relative backslash path, abs path)] in snapshot order: Patch first, then Data, sorted."""
    result = []
    for layer_abs, _layer_rel in _layers(root):
        if not os.path.isdir(layer_abs):
            continue
        found = []
        for top, dirs, names in os.walk(layer_abs):
            dirs.sort()
            for name in sorted(names):
                if name.lower().endswith('.toc'):
                    path = os.path.join(top, name)
                    rel = os.path.relpath(path, root).replace('/', '\\')
                    found.append((rel, path))
        found.sort(key=lambda item: item[0])
        result.extend(found)
    return result


def list_cas(root):
    """[(root-relative backslash path, abs path)] of every *.cas under the layers (Patch first, then Data)."""
    result = []
    for layer_abs, _layer_rel in _layers(root):
        if not os.path.isdir(layer_abs):
            continue
        found = []
        for top, dirs, names in os.walk(layer_abs):
            dirs.sort()
            for name in sorted(names):
                if name.lower().endswith('.cas'):
                    path = os.path.join(top, name)
                    rel = os.path.relpath(path, root).replace('/', '\\')
                    found.append((rel, path))
        found.sort(key=lambda item: item[0])
        result.extend(found)
    return result


def cas_rel(root, patch, catalog, cas):
    """Root-relative backslash CAS path; patch requested and file missing falls back to Data."""
    catalog = int(catalog)
    cas = int(cas)
    suffix = f'Gen4b\\superbundlelayout\\nhl_installpackage_{catalog:02d}\\cas_{cas:02d}.cas'
    if patch:
        if os.path.isdir(os.path.join(root, 'game', 'Patch')):
            rel = f'game\\Patch\\{suffix}'
            if os.path.isfile(_rel_abs(root, rel)):
                return rel
        elif os.path.isdir(os.path.join(root, 'game-UPDATE', 'Patch')):
            rel = f'game-UPDATE\\Patch\\{suffix}'
            if os.path.isfile(_rel_abs(root, rel)):
                return rel
    return f'game\\Data\\{suffix}'


class CasHandles:
    """Scoped read-only CAS handle cache (LRU-bounded; close() in finally on Windows).

    Index builds and texture scans read thousands of small blocks from the same handful of CAS files;
    keeping a few handles open avoids an open/close per probe. A failed read closes and reopens the handle once.
    """

    def __init__(self, root, max_open=64):
        self.root = os.path.abspath(str(root))
        self.max_open = max(1, int(max_open))
        self._handles = OrderedDict()
        self._rel_by_key = {}

    def resolve(self, patch, catalog, cas):
        """Root-relative CAS path for a location, cached per (patch, catalog, cas)."""
        key = (1 if patch else 0, int(catalog), int(cas))
        rel = self._rel_by_key.get(key)
        if rel is None:
            rel = cas_rel(self.root, key[0], key[1], key[2])
            self._rel_by_key[key] = rel
        return rel

    def path_for(self, loc):
        rel = self.resolve(bool(loc.get('patch')), int(loc['catalog']), int(loc['cas']))
        return rel, _rel_abs(self.root, rel)

    def _get(self, path):
        handle = self._handles.get(path)
        if handle is not None:
            self._handles.move_to_end(path)
            return handle
        handle = open(path, 'rb')
        self._handles[path] = handle
        while len(self._handles) > self.max_open:
            _old_path, old = self._handles.popitem(last=False)
            try:
                old.close()
            except OSError:
                pass
        return handle

    def drop(self, path):
        handle = self._handles.pop(path, None)
        if handle is not None:
            try:
                handle.close()
            except OSError:
                pass

    def read_path(self, path, abs_pos, n):
        """Read n bytes at abs_pos, reopening the handle once when it becomes stale."""
        abs_pos = int(abs_pos)
        n = int(n)
        if abs_pos < 0 or n <= 0:
            return b''
        last_exc = None
        for attempt in (0, 1):
            try:
                f = self._get(path)
                f.seek(abs_pos)
                return f.read(n)
            except FileNotFoundError:
                self.drop(path)
                raise
            except (OSError, ValueError) as exc:
                self.drop(path)
                last_exc = exc
                if attempt == 0:
                    continue
                raise
        if last_exc is not None:
            raise last_exc
        return b''

    def read_loc(self, loc, length):
        """Best-effort read of length bytes at loc['offset']; None on any file problem."""
        try:
            _rel, path = self.path_for(loc)
            data = self.read_path(path, int(loc['offset']), int(length))
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return data

    def close(self):
        for handle in list(self._handles.values()):
            try:
                handle.close()
            except OSError:
                pass
        self._handles.clear()
        self._rel_by_key.clear()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False


def _read_cas_strict(root, rel, offset, size):
    offset = int(offset)
    size = int(size)
    path = _rel_abs(root, rel)
    try:
        f = open(path, 'rb')
    except FileNotFoundError as exc:
        raise SuiteError(f'The game file is missing: {rel}. Nothing was changed.', 'cas_missing') from exc
    except OSError as exc:
        if not os.path.exists(path):
            raise SuiteError(f'The game file is missing: {rel}. Nothing was changed.', 'cas_missing') from exc
        raise SuiteError(f'The game file is missing: {rel}. Nothing was changed.', 'cas_missing') from exc
    with f:
        if offset < 0 or size < 0:
            raise SuiteError(SIZE_MESSAGE, 'size')
        f.seek(0, os.SEEK_END)
        length = f.tell()
        if offset + size > length:
            raise SuiteError(SIZE_MESSAGE, 'size')
        f.seek(offset)
        data = f.read(size)
    if len(data) != size:
        raise SuiteError(SIZE_MESSAGE, 'size')
    return data


def read_location(index, loc):
    """Read [offset, offset+size) bytes from a CAS location using index['root']."""
    root = index['root'] if isinstance(index, dict) else str(index)
    rel = cas_rel(root, bool(loc.get('patch')), int(loc['catalog']), int(loc['cas']))
    return _read_cas_strict(root, rel, int(loc['offset']), int(loc['size']))


def _probe_from_reader(read_at, total, min_raw, *, oodle=None):
    """Classify and read the first bytes of one RES location through a read_at(rel_pos, n) callback."""
    head = read_at(0, min(total, 8))
    if len(head) < 8 or not ChunkBlocks.plausible_block_header(head, 0, size=total):
        return {'data': read_at(0, min(total, min_raw)), 'kind': 'raw', 'problem': ''}

    collected = bytearray()
    pos = 0
    blocks = 0
    stored_total = 0
    raw_total = 0
    try:
        while len(collected) < min_raw and blocks < 8 and stored_total < 65536 and pos < total:
            block_head = read_at(pos, 8)
            if len(block_head) < 8:
                raise SuiteError(MSG_BLOCK_TRUNCATED, 'block_truncated')
            word = _u32be(block_head, 0)
            raw_size = word & 0xFFFFFF
            if raw_size > 0xFFFFF:
                raise SuiteError(MSG_BLOCK_SIZE, 'block_size')
            typ = block_head[4]
            flags = block_head[5]
            stored_size = ((flags & 0x0F) << 16) | _u16be(block_head, 6)
            if typ not in (0, 17):
                raise SuiteError(f'Unsupported block compression 0x{typ:02X}.', 'block_type')
            if pos + 8 + stored_size > total:
                raise SuiteError(MSG_BLOCK_PAST, 'block_past')
            if typ == 0:
                if stored_size != raw_size:
                    raise SuiteError(MSG_BLOCK_SIZE, 'block_size')
                take = min(raw_size, min_raw - len(collected))
                payload = read_at(pos + 8, take)
                if len(payload) < take:
                    raise SuiteError(MSG_BLOCK_PAST, 'block_past')
                collected.extend(payload)
            else:
                if raw_size < 1 or raw_size > 0xFFFFF or stored_size < 1 or stored_size > 0xFFFFF:
                    raise SuiteError(MSG_BLOCK_SIZE, 'block_size')
                if stored_total + stored_size > 4 * 1024 * 1024 or raw_total + raw_size > 4 * 1024 * 1024:
                    raise SuiteError(MSG_BLOCK_SIZE, 'block_size')
                codec = _codec(oodle)
                if not _codec_available(codec):
                    raise OodleMissing(OODLE_MISSING_MESSAGE, 'oodle')
                payload = read_at(pos + 8, stored_size)
                if len(payload) < stored_size:
                    raise SuiteError(MSG_BLOCK_PAST, 'block_past')
                try:
                    out = codec.decompress(payload, raw_size)
                except OodleMissing:
                    raise
                except SuiteError:
                    raise
                except Exception as exc:
                    raise SuiteError(MSG_OODLE_UNPACK, 'oodle_unpack') from exc
                if not isinstance(out, (bytes, bytearray)) or len(out) != raw_size:
                    raise SuiteError(MSG_OODLE_UNPACK, 'oodle_unpack')
                take = min(len(out), min_raw - len(collected))
                collected.extend(out[:take])
                raw_total += raw_size
            stored_total += stored_size
            blocks += 1
            pos += 8 + stored_size
    except OodleMissing:
        raise
    except SuiteError as exc:
        if exc.code in BLOCK_ERROR_CODES:
            return {
                'data': read_at(0, min(total, min_raw)),
                'kind': 'raw_after_bad_blocks',
                'problem': str(exc),
            }
        raise
    return {'data': bytes(collected), 'kind': 'blocks', 'problem': ''}


def _probe_prefix(root, loc, min_raw, *, oodle=None, handles=None):
    total = int(loc['size'])
    offset = int(loc['offset'])
    min_raw = int(min_raw)
    if handles is not None:
        try:
            rel, path = handles.path_for(loc)
        except (TypeError, ValueError, KeyError) as exc:
            raise SuiteError(SIZE_MESSAGE, 'size') from exc

        def read_at(rel_pos, n):
            if rel_pos < 0 or rel_pos >= total or n <= 0:
                return b''
            n = min(n, total - rel_pos)
            if n <= 0:
                return b''
            try:
                return handles.read_path(path, offset + rel_pos, n)
            except OSError as exc:
                raise SuiteError(f'The game file is missing: {rel}. Nothing was changed.', 'cas_missing') from exc

        return _probe_from_reader(read_at, total, min_raw, oodle=oodle)
    rel = cas_rel(root, bool(loc.get('patch')), int(loc['catalog']), int(loc['cas']))
    path = _rel_abs(root, rel)
    try:
        f = open(path, 'rb')
    except FileNotFoundError as exc:
        raise SuiteError(f'The game file is missing: {rel}. Nothing was changed.', 'cas_missing') from exc
    except OSError as exc:
        raise SuiteError(f'The game file is missing: {rel}. Nothing was changed.', 'cas_missing') from exc
    with f:
        def read_at(rel_pos, n):
            if rel_pos < 0 or rel_pos >= total or n <= 0:
                return b''
            n = min(n, total - rel_pos)
            if n <= 0:
                return b''
            try:
                f.seek(offset + rel_pos)
                return f.read(n)
            except OSError:
                return b''
        return _probe_from_reader(read_at, total, min_raw, oodle=oodle)


# --- bundle index -----------------------------------------------------------------------------------------------------
def _new_index(root):
    return {
        'root': root,
        'tocs': [],
        'bundles': {},
        'ebx': {},
        'res': {},
        'chunks': {},
        'toc_refs': {},
    }


def _index_entry_count(index):
    return (len(index.get('bundles', {})) + len(index.get('ebx', {})) + len(index.get('res', {}))
            + sum(len(v) for v in index.get('chunks', {}).values()))


def _check_index_cap(index):
    if len(index.get('bundles', {})) > MAX_BUNDLES or _index_entry_count(index) > suite_common.INDEX_ENTRY_CAP:
        raise SuiteError(INDEX_TOO_LARGE_MESSAGE, 'index_cap')


def _loc_of(entry):
    return {
        'patch': entry['patch'],
        'catalog': entry['catalog'],
        'cas': entry['cas'],
        'offset': entry['offset'],
        'size': entry['size'],
    }


def _cas_read_best_effort(root, loc, length, handles=None):
    if handles is not None:
        return handles.read_loc(loc, int(length))
    rel = cas_rel(root, bool(loc.get('patch')), int(loc['catalog']), int(loc['cas']))
    path = _rel_abs(root, rel)
    try:
        with open(path, 'rb') as f:
            f.seek(int(loc['offset']))
            return f.read(int(length))
    except (OSError, ValueError):
        return None


def _in_update(rel):
    return '\\patch\\' in rel.lower()


def build_index(root, *, oodle=None, progress=None, cancelled=None):
    """Build the bundle index in memory (no cache write; see load_or_build_index). A name that both the update and the
    base game have is the update's, as in the game: the base copy is never shown."""
    root_abs = os.path.abspath(root)
    index = _new_index(root_abs)
    tocs = list_tocs(root_abs)
    index['tocs'] = [rel for rel, _path in tocs]
    total_tocs = len(tocs)
    entry_count = 0
    updated = {'ebx': set(), 'res': set()}          # the names the update has
    handles = CasHandles(root_abs)
    try:
        for ti, (rel, toc_path) in enumerate(tocs):
            _cancel(cancelled)
            _progress(progress, f'{ti}/{total_tocs}', ti, total_tocs)
            try:
                with open(toc_path, 'rb') as f:
                    data = f.read()
            except OSError:
                continue
            # TOC chunk refs: only a strict TocFile (magic [0:3] == 00 D1 CE) is parsed.
            if len(data) >= 620 and data[0:3] == TOC_MAGIC and not is_layout_toc(data):
                try:
                    toc = TocFile.load(data, toc_path)
                    for entry in toc.entries():
                        ref = {
                            'toc': rel,
                            'loc_pos': entry['loc_pos'],
                            'patch': entry['patch'],
                            'catalog': entry['catalog'],
                            'cas': entry['cas'],
                            'offset': entry['offset'],
                            'size': entry['size'],
                        }
                        index['toc_refs'].setdefault(entry['guid'], []).append(ref)
                except SuiteError:
                    pass
            # Bundle records tolerate byte 0 != 0 (suite BundleIndex.Records), require [1:3] == D1 CE.
            if len(data) < 620 or data[1:3] != TOC_MAGIC[1:3]:
                continue
            try:
                f1 = _u32be(data, TOC_HEADER + 4 * 1)
                f2 = _u32be(data, TOC_HEADER + 4 * 2)
            except struct.error:
                continue
            if f2 == 0:
                continue
            table = TOC_HEADER + f1
            # A real bundle TOC's bundle table must fit in the file. layout.toc and other non-bundle
            # TOCs share the 556-byte magic but hold unrelated bytes there; skip them instead of
            # mistaking a garbage count for an oversized game index.
            if f1 <= 0 or f2 > MAX_BUNDLES or table + f2 * 16 > len(data):
                if table + f2 * 16 > len(data):
                    continue
                raise SuiteError(INDEX_TOO_LARGE_MESSAGE, 'index_cap')
            for j in range(f2):
                _cancel(cancelled)
                row = table + j * 16
                record_offset = _u64be(data, row + 8)
                rec_at = TOC_HEADER + record_offset
                if rec_at + 20 <= len(data):
                    try:
                        raw_count = _u32be(data, rec_at + 12)
                    except struct.error:
                        raw_count = 0
                    if raw_count > MAX_BUNDLE_ENTRIES:
                        raise SuiteError(INDEX_TOO_LARGE_MESSAGE, 'index_cap')
                try:
                    entries = walk_bundle_record(data, record_offset)
                except SuiteError:
                    continue
                if not entries:
                    continue
                manifest_entry = entries[0]
                manifest_loc = _loc_of(manifest_entry)
                if not (40 <= manifest_loc['size'] <= MANIFEST_MAX):
                    continue
                head = _cas_read_best_effort(root_abs, manifest_loc, 40, handles=handles)
                if head is None or len(head) < 40 or head[4:8] != MANIFEST_MAGIC:
                    continue
                raw_manifest = _cas_read_best_effort(root_abs, manifest_loc, manifest_loc['size'], handles=handles)
                if raw_manifest is None or len(raw_manifest) != manifest_loc['size']:
                    continue
                try:
                    manifest = Manifest.parse(raw_manifest)
                except SuiteError:
                    continue
                n_ebx, n_res, n_chunks = len(manifest.ebx), len(manifest.res), len(manifest.chunks)
                if len(entries) != 1 + n_ebx + n_res + n_chunks:
                    continue
                bundle_id = f'{rel}#{record_offset}'
                bundle = {
                    'id': bundle_id,
                    'toc': rel,
                    'record_at': record_offset,
                    'count': len(entries),
                    'manifest': {
                        'patch': manifest_entry['patch'],
                        'catalog': manifest_entry['catalog'],
                        'cas': manifest_entry['cas'],
                        'offset': manifest_entry['offset'],
                        'size': manifest_entry['size'],
                        'pair_pos': manifest_entry['pair_pos'],
                    },
                    'bundle_name': manifest.ebx[0]['name'] if manifest.ebx else '',
                }
                index['bundles'][bundle_id] = bundle
                entry_count += 1 + n_ebx + n_res + n_chunks
                if len(index['bundles']) > MAX_BUNDLES or entry_count > suite_common.INDEX_ENTRY_CAP:
                    raise SuiteError(INDEX_TOO_LARGE_MESSAGE, 'index_cap')
                newer = _in_update(rel)
                for i, item in enumerate(manifest.ebx):
                    rec_entry = entries[1 + i]
                    if newer:
                        updated['ebx'].add(item['name'])
                    elif item['name'] in updated['ebx']:
                        continue
                    index['ebx'][item['name']] = {
                        'name': item['name'],
                        'loc': _loc_of(rec_entry),
                        'bundle_id': bundle_id,
                        'pair_pos': rec_entry['pair_pos'],
                        'sha1_rel': 36 + 20 * i,
                        'kind': 'ebx',
                        'index': i,
                    }
                for i, item in enumerate(manifest.res):
                    rec_entry = entries[1 + n_ebx + i]
                    if newer:
                        updated['res'].add(item['name'])
                    elif item['name'] in updated['res']:
                        continue
                    meta = item['meta']
                    index['res'][item['name']] = {
                        'name': item['name'],
                        'loc': _loc_of(rec_entry),
                        'bundle_id': bundle_id,
                        'pair_pos': rec_entry['pair_pos'],
                        'sha1_rel': 36 + 20 * (n_ebx + i),
                        'index': i,
                        'res_type': item['type'],
                        'meta': meta.hex() if isinstance(meta, (bytes, bytearray)) else str(meta),
                        'rid': item['rid'],
                    }
                for i, item in enumerate(manifest.chunks):
                    rec_entry = entries[1 + n_ebx + n_res + i]
                    ref = {
                        'guid': item['guid'],
                        'logical_offset': item['logical_offset'],
                        'logical_size': item['logical_size'],
                        'loc': _loc_of(rec_entry),
                        'bundle_id': bundle_id,
                        'pair_pos': rec_entry['pair_pos'],
                        'sha1_rel': 36 + 20 * (n_ebx + n_res + i),
                        'index': i,
                        'chunk_entry_index': i,
                    }
                    index['chunks'].setdefault(item['guid'], []).append(ref)
    finally:
        handles.close()
    _progress(progress, f'{total_tocs}/{total_tocs}', total_tocs, total_tocs)
    return index


def state_identity(root):
    """Fast stat-only identity of the root path and every TOC/CAS (size + mtime_ns); no hashing or reads."""
    root_abs = os.path.abspath(str(root))
    parts = [os.path.normcase(root_abs)]
    for kind, items in (('toc', list_tocs(root_abs)), ('cas', list_cas(root_abs))):
        for rel, path in sorted(items, key=lambda item: item[0]):
            try:
                st = os.stat(path)
                parts.append(f'{kind}:{rel}|{st.st_size}|{st.st_mtime_ns}')
            except OSError:
                parts.append(f'{kind}:{rel}|-|-')
    return '|'.join(parts)


_TOC_DIGEST = {}


def _toc_digest(path):
    """(size, mtime_ns, SHA-1) of one TOC. The digest is remembered per (path, size, mtime_ns) for the session."""
    st = os.stat(path)
    memo = (os.path.normcase(path), st.st_size, st.st_mtime_ns)
    digest = _TOC_DIGEST.get(memo)
    if digest is None:
        with open(path, 'rb') as f:
            data = f.read()
        digest = hashlib.sha1(data).hexdigest()
        if len(_TOC_DIGEST) > 256:
            _TOC_DIGEST.clear()
        _TOC_DIGEST[memo] = digest
        # The size is that of the bytes hashed; a change between the stat and the read gets its own entry next time.
        return len(data), st.st_mtime_ns, digest
    return st.st_size, st.st_mtime_ns, digest


def index_key(root):
    """Cache key: SHA-1 of normcase(root), each TOC's rel|size|mtime_ns|content SHA-1 and each CAS's
    rel|size|mtime_ns, first 20 hex. TOC content catches same-size same-tick rewrites; CAS size/mtime
    invalidates index and slot caches after a mod install or revert changes CAS bytes.
    A TOC is hashed once per size and mtime_ns in one app session, so a rewrite that keeps both the size and the
    mtime_ns (NTFS has 100 ns steps) inside one session is not caught.
    """
    root_abs = os.path.abspath(root)
    parts = ['update first', os.path.normcase(root_abs)]      # the first word drops what older versions cached
    for rel, path in sorted(list_tocs(root_abs), key=lambda item: item[0]):
        try:
            size, mtime_ns, digest = _toc_digest(path)
        except OSError:
            size, mtime_ns, digest = -1, -1, ''
        parts.append(f'toc:{rel}|{size}|{mtime_ns}|{digest}')
    for rel, path in sorted(list_cas(root_abs), key=lambda item: item[0]):
        try:
            st = os.stat(path)
            parts.append(f'cas:{rel}|{st.st_size}|{st.st_mtime_ns}')
        except OSError:
            parts.append(f'cas:{rel}|-|-')
    return hashlib.sha1('|'.join(parts).encode('utf-8')).hexdigest()[:20]


def toc_digests(root):
    """{.toc: SHA-1 of what is in it}, for follow()."""
    return {rel: _toc_digest(path)[2] for rel, path in list_tocs(os.path.abspath(root))}


def follow(index, root, rels, made_from):
    """Bring an index up to date, in place, after Overtime's own write (or its undo) of these .toc files, and return its new key.
    Such a write only moves chunks and bundle parts: the same entries stand in the same places with another offset and size.
    `made_from`: toc_digests() of the files the index was made from. SuiteError when any other .toc file is not that one now."""
    rels, tocs = set(rels), {}
    now = toc_digests(root)
    if now.keys() != made_from.keys() or any(sha != made_from[rel] for rel, sha in now.items() if rel not in rels):
        raise SuiteError(TOC_CHANGED_MESSAGE, 'toc_changed')
    for rel, path in list_tocs(root):
        if rel in rels:
            with open(path, 'rb') as f:
                tocs[rel] = f.read()

    def move(rel, at, loc):
        loc['offset'], loc['size'] = struct.unpack_from('>II', tocs[rel], at)
    home = {}
    for bundle_id, bundle in index['bundles'].items():
        if bundle['toc'] in tocs:
            home[bundle_id] = bundle['toc']
            move(bundle['toc'], bundle['manifest']['pair_pos'], bundle['manifest'])
    for item in (*index['ebx'].values(), *index['res'].values(), *(ref for refs in index['chunks'].values() for ref in refs)):
        rel = home.get(item['bundle_id'])
        if rel is not None:
            move(rel, item['pair_pos'], item['loc'])
    for refs in index['toc_refs'].values():
        for ref in refs:
            if ref['toc'] in tocs:
                move(ref['toc'], ref['loc_pos'] + 4, ref)
    return index_key(root)


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _valid_loc(loc):
    return isinstance(loc, dict) and all(_is_int(loc.get(k)) for k in ('patch', 'catalog', 'cas', 'offset', 'size'))


def _validate_index_cache(data):
    if not isinstance(data, dict):
        return False
    root = data.get('root')
    tocs = data.get('tocs')
    bundles = data.get('bundles')
    ebx = data.get('ebx')
    res = data.get('res')
    chunks = data.get('chunks')
    toc_refs = data.get('toc_refs')
    if not isinstance(root, str) or not isinstance(tocs, list):
        return False
    if not all(isinstance(t, str) for t in tocs):
        return False
    if not isinstance(bundles, dict) or not isinstance(ebx, dict) or not isinstance(res, dict):
        return False
    if not isinstance(chunks, dict) or not isinstance(toc_refs, dict):
        return False
    if len(bundles) > MAX_BUNDLES or _index_entry_count(data) > suite_common.INDEX_ENTRY_CAP:
        return False
    for bid, bundle in bundles.items():
        if not isinstance(bid, str) or not isinstance(bundle, dict):
            return False
        if not isinstance(bundle.get('id'), str) or not isinstance(bundle.get('toc'), str):
            return False
        if not _is_int(bundle.get('record_at')) or not _is_int(bundle.get('count')):
            return False
        if bundle.get('count', 0) < 1 or bundle.get('count', 0) > MAX_BUNDLE_ENTRIES:
            return False
        man = bundle.get('manifest')
        if not isinstance(man, dict) or not _valid_loc(man) or not _is_int(man.get('pair_pos')):
            return False
        if 'bundle_name' in bundle and not isinstance(bundle.get('bundle_name'), str):
            return False
    for name, item in ebx.items():
        if not isinstance(name, str) or not isinstance(item, dict):
            return False
        if item.get('name') != name or item.get('kind') != 'ebx':
            return False
        if not _valid_loc(item.get('loc')):
            return False
        for key in ('bundle_id', 'sha1_rel', 'index', 'pair_pos'):
            if key not in item:
                return False
        if not isinstance(item.get('bundle_id'), str) or not all(
                _is_int(item.get(k)) for k in ('sha1_rel', 'index', 'pair_pos')):
            return False
    for name, item in res.items():
        if not isinstance(name, str) or not isinstance(item, dict):
            return False
        if item.get('name') != name or not _valid_loc(item.get('loc')):
            return False
        if not isinstance(item.get('bundle_id'), str):
            return False
        for key in ('bundle_id', 'sha1_rel', 'index', 'pair_pos', 'res_type', 'meta', 'rid'):
            if key not in item:
                return False
        if not all(_is_int(item.get(k)) for k in ('sha1_rel', 'index', 'pair_pos', 'res_type', 'rid')):
            return False
        if not isinstance(item.get('meta'), str):
            return False
    for guid, refs in chunks.items():
        if not isinstance(guid, str) or not isinstance(refs, list):
            return False
        for ref in refs:
            if not isinstance(ref, dict):
                return False
            required = ('guid', 'logical_offset', 'logical_size', 'loc', 'bundle_id', 'pair_pos',
                        'sha1_rel', 'index', 'chunk_entry_index')
            if any(k not in ref for k in required):
                return False
            if ref.get('guid') != guid or not isinstance(ref.get('bundle_id'), str):
                return False
            if not _valid_loc(ref.get('loc')):
                return False
            if not all(_is_int(ref.get(k)) for k in
                       ('logical_offset', 'logical_size', 'pair_pos', 'sha1_rel', 'index', 'chunk_entry_index')):
                return False
    for guid, refs in toc_refs.items():
        if not isinstance(guid, str) or not isinstance(refs, list):
            return False
        for ref in refs:
            if not isinstance(ref, dict):
                return False
            if not isinstance(ref.get('toc'), str):
                return False
            if not all(_is_int(ref.get(k)) for k in ('loc_pos', 'patch', 'catalog', 'cas', 'offset', 'size')):
                return False
    return True


def _prune_index_cache(cache_dir, keep=2, keep_path=None):
    try:
        names = [n for n in os.listdir(cache_dir) if n.lower().endswith('.json.gz')]
    except OSError:
        return
    entries = []
    for name in names:
        path = os.path.join(cache_dir, name)
        try:
            mtime = os.stat(path).st_mtime_ns
        except OSError:
            mtime = 0
        entries.append((path == keep_path, mtime, name, path))
    entries.sort(reverse=True)
    for _is_keep, _mtime, _name, path in entries[keep:]:
        for victim in (path, path + suite_common.SIDECAR_SUFFIX):
            try:
                os.remove(victim)
            except OSError:
                pass


def load_or_build_index(root, *, cache_dir, progress=None, cancelled=None):
    """Load the index cache when valid, else build it; cache writes are bounded and atomic."""
    root_abs = os.path.abspath(root)
    if not cache_dir:
        return build_index(root_abs, progress=progress, cancelled=cancelled)
    key = index_key(root_abs)
    path = os.path.join(cache_dir, key + '.json.gz')

    def validate(data):
        if os.path.normcase(str(data.get('root', ''))) != os.path.normcase(root_abs):
            return False
        return _validate_index_cache(data)

    loaded = suite_common.read_cache_json(path, key=key, schema=1, validate=validate)
    if loaded is not None:
        out = dict(loaded)
        out.pop('schema', None)
        out.pop('key', None)
        return out
    index = build_index(root_abs, progress=progress, cancelled=cancelled)
    payload = dict(index)
    payload['schema'] = 1
    payload['key'] = key
    try:
        os.makedirs(cache_dir, exist_ok=True)
        suite_common.write_cache_json(path, payload)
    except SuiteError as exc:
        if exc.code == 'payload_cap':
            raise SuiteError(INDEX_TOO_LARGE_MESSAGE, 'index_cap') from exc
        raise
    _prune_index_cache(cache_dir, keep=2, keep_path=path)
    return index


def follow_chunks(root, index, guids):
    """Bring an index in memory up to date after a write that replaced only these chunks: a full build takes about a minute.
    Such a write moves the chunks' copies and the manifests of their bundles, and nothing else. SuiteError when a TOC is not
    as expected: then the index must be built again."""
    tocs = {}

    def toc_of(rel):
        if rel not in tocs:
            tocs[rel] = _load_toc_rel(index['root'], rel)
        return tocs[rel]
    for guid in {_canon_guid(g) for g in guids}:
        for ref in index['toc_refs'].get(guid, ()):
            now = next((e for e in toc_of(ref['toc']).entries() if e['loc_pos'] == ref['loc_pos']), None)
            if now is None or now['guid'] != guid:
                raise SuiteError(TOC_CHANGED_MESSAGE, 'toc_changed')
            ref.update(_loc_of(now))
        for ref in index['chunks'].get(guid, ()):
            bundle = index['bundles'][ref['bundle_id']]
            walk = walk_bundle_record(toc_of(bundle['toc']).data, bundle['record_at'])
            now = next((e for e in walk if e['pair_pos'] == ref['pair_pos']), None)
            if now is None or len(walk) != bundle['count']:
                raise SuiteError(TOC_CHANGED_MESSAGE, 'toc_changed')
            ref['loc'] = _loc_of(now)
            bundle['manifest'].update(_loc_of(walk[0]))


def _fresh_toc_map(root, index, tocs=None):
    if tocs is not None:
        if isinstance(tocs, dict):
            return dict(tocs)
        return {toc.path: toc for toc in tocs}
    out = {}
    rels = index.get('tocs')
    if not rels:
        rels = sorted({b.get('toc') for b in index.get('bundles', {}).values() if b.get('toc')}
                      | {r.get('toc') for refs in index.get('toc_refs', {}).values() for r in refs if r.get('toc')})
    for rel in rels:
        path = _rel_abs(root, rel)
        with open(path, 'rb') as f:
            data = f.read()
        if is_layout_toc(data):
            continue
        out[rel] = TocFile.load(data, path)
    return out


def _load_toc_rel(root, rel):
    path = _rel_abs(root, rel)
    with open(path, 'rb') as f:
        data = f.read()
    return TocFile.load(data, path)


def read_chunk_all(root, index, guid, *, tocs=None, oodle=None):
    """Freshly resolve every TOC and bundle copy of a chunk GUID; returns raw decoded payloads."""
    root_abs = index['root'] if isinstance(index, dict) and index.get('root') else os.path.abspath(root)
    want = _canon_guid(guid)
    toc_map = _fresh_toc_map(root_abs, index, tocs)
    out = []
    for rel, toc in toc_map.items():
        ref = toc.find(want)
        if ref is None:
            continue
        stored = read_location(index, ref)
        raw = ChunkBlocks.decode_or_raw(stored, oodle)
        out.append({
            'kind': 'toc',
            'ref': {**ref, 'toc': rel},
            'logical_offset': 0,
            'logical_size': len(raw),
            'raw': raw,
        })
    for ref in index.get('chunks', {}).get(want, []):
        bundle = index.get('bundles', {}).get(ref.get('bundle_id'))
        if bundle is None:
            continue
        brel = bundle['toc']
        toc = toc_map.get(brel)
        if toc is None:
            toc = _load_toc_rel(root_abs, brel)
            toc_map[brel] = toc
        walk = walk_bundle_record(toc.data, bundle['record_at'])
        if not walk:
            raise SuiteError(MANIFEST_CHUNK_MISSING, 'manifest')
        man_entry = walk[0]
        manifest_bytes = read_location(index, _loc_of(man_entry))
        manifest = Manifest.parse(manifest_bytes)
        k = None
        for i, item in enumerate(manifest.chunks):
            if item['guid'] == want:
                k = i
                break
        if k is None:
            raise SuiteError(MANIFEST_CHUNK_MISSING, 'manifest')
        ordinal = 1 + len(manifest.ebx) + len(manifest.res) + k
        if ordinal >= len(walk):
            raise SuiteError(MANIFEST_CHUNK_MISSING, 'manifest')
        fe = walk[ordinal]
        stored = read_location(index, _loc_of(fe))
        raw = ChunkBlocks.decode_or_raw(stored, oodle)
        chunk_item = manifest.chunks[k]
        out.append({
            'kind': 'bundle',
            'ref': ref,
            'logical_offset': chunk_item['logical_offset'],
            'logical_size': chunk_item['logical_size'],
            'raw': raw,
        })
    return out


# --- chunk replace planner and wrapper (M2/M7) ------------------------------------------------------------------------
def _sha256_bytes(data):
    return hashlib.sha256(bytes(data)).hexdigest()


def _cas_len_required(root_abs, rel):
    path = _rel_abs(root_abs, rel)
    if not os.path.isfile(path):
        raise SuiteError(f'The game file is missing: {rel}. Nothing was changed.', 'cas_missing')
    try:
        return os.path.getsize(path)
    except OSError as exc:
        raise SuiteError(f'The game file is missing: {rel}. Nothing was changed.', 'cas_missing') from exc


def _parse_fresh_tocs(root_abs):
    tocs = {}
    raws = {}
    for rel, path in list_tocs(root_abs):
        try:
            with open(path, 'rb') as f:
                data = f.read()
        except OSError:
            continue
        raws[rel] = data
        if is_layout_toc(data):
            continue
        tocs[rel] = TocFile.load(data, path)
    return tocs, raws


def _encode_replacement(old_stored, new_raw, oodle):
    """Re-encode new_raw keeping old block sizes when plausible, else encode_blocks (C-M3)."""
    if ChunkBlocks.plausible_block_header(old_stored, 0):
        try:
            new_stored = ChunkBlocks.reencode_like(old_stored, new_raw, oodle=oodle)
        except SuiteError:
            block = 262144
            try:
                first = _u32be(old_stored, 0) & 0xFFFFFF
                if 4096 <= first <= 0xFFFFF:
                    block = first
            except Exception:  # noqa: BLE001
                pass
            new_stored = ChunkBlocks.encode_blocks(new_raw, block, oodle=oodle)
    else:
        new_stored = ChunkBlocks.encode_blocks(new_raw, 262144, oodle=oodle)
    try:
        decoded = ChunkBlocks.decode(new_stored, oodle)
    except SuiteError as exc:
        raise SuiteError('Re-encoded chunk does not decode back.', 'reencode') from exc
    if decoded != bytes(new_raw):
        raise SuiteError('Re-encoded chunk does not decode back.', 'reencode')
    return new_stored


def part_of(whole, start, size, now):
    """What a write of the whole chunk puts into a bundle's copy, which holds the part `start`, `size` of it and is `now` bytes
    long: the part alone, all of it, or all from somewhere before the part to the end."""
    if now == size:
        return whole[start:start + size]
    if start and size < now <= len(whole):
        return whole[-now:]
    return whole if not start and size == len(whole) and now < size else whole[start:start + size]


def plan_chunks(root, index, replacements, *, oodle=None, progress=None, cancelled=None):
    """Pure planner: encodes replacements in memory and returns the Plan dict (no writes, no snapshot)."""
    root_abs = os.path.abspath(str(root))
    _cancel(cancelled)
    dedupe = {}
    for item in replacements or []:
        guid, full_raw = item
        canon = _canon_guid(guid)
        dedupe[canon] = bytes(full_raw)
    fresh_tocs, raw_tocs = _parse_fresh_tocs(root_abs)
    entries_by_guid = {}
    for rel, toc in fresh_tocs.items():
        for entry in toc.entries():
            entries_by_guid.setdefault(entry['guid'], []).append((rel, entry))
    idx = index if isinstance(index, dict) else {}
    bundles = idx.get('bundles') or {}
    chunks_idx = idx.get('chunks') or {}

    toc_loc_groups = {}
    bundle_groups = {}
    for canon, full_raw in dedupe.items():
        trefs = entries_by_guid.get(canon, [])
        raw_brefs = chunks_idx.get(canon, [])
        if isinstance(raw_brefs, dict):           # C-M2: never trust a dict shape
            raise SuiteError('The bundle index is not valid.', 'index')
        brefs = list(raw_brefs or [])
        if not trefs and not brefs:
            raise SuiteError(f'Chunk {canon} is not in this game.', 'chunk_missing')
        for rel, entry in trefs:
            key = (entry['patch'], entry['catalog'], entry['cas'], entry['offset'], entry['size'])
            grp = toc_loc_groups.get(key)
            if grp is None:
                toc_loc_groups[key] = {'full_raw': full_raw, 'guid': canon, 'refs': [(rel, entry)]}
            else:
                if grp['full_raw'] != full_raw:
                    raise SuiteError(CONFLICT_TOC_MESSAGE, 'conflict')
                grp['refs'].append((rel, entry))
        for ref in brefs:
            if not isinstance(ref, dict):
                raise SuiteError('The bundle index is not valid.', 'index')
            bid = ref.get('bundle_id')
            bundle = bundles.get(bid)
            if bundle is None:
                raise SuiteError(TOC_CHANGED_MESSAGE, 'toc_changed')
            grp = bundle_groups.setdefault(bid, {'refs': [], 'bundle': bundle})
            grp['refs'].append((canon, full_raw, ref))

    cas_next = {}

    def alloc(cas_r, n):
        if cas_r not in cas_next:
            cas_next[cas_r] = _cas_len_required(root_abs, cas_r)
        off = cas_next[cas_r]
        cas_next[cas_r] = off + int(n)
        return off

    appended = []
    items = []
    toc_ops = {}
    expect_bundle = {}

    def sort_key(key):
        patch, catalog, cas, offset, size = key
        return (cas_rel(root_abs, patch, catalog, cas), offset, size)

    total_toc_groups = len(toc_loc_groups)
    for gi, key in enumerate(sorted(toc_loc_groups.keys(), key=sort_key)):
        _cancel(cancelled)
        _progress(progress, f'{gi}/{total_toc_groups}', gi, total_toc_groups)
        patch, catalog, cas, offset, size = key
        grp = toc_loc_groups[key]
        full_raw = grp['full_raw']
        cas_r = cas_rel(root_abs, patch, catalog, cas)
        for rel, entry in grp['refs']:
            buf = raw_tocs.get(rel)
            if buf is None or entry['loc_pos'] + 12 > len(buf):
                raise SuiteError(TOC_CHANGED_MESSAGE, 'toc_changed')
            if _u32be(buf, entry['loc_pos'] + 4) != offset or _u32be(buf, entry['loc_pos'] + 8) != size:
                raise SuiteError(TOC_CHANGED_MESSAGE, 'toc_changed')
        stored = _read_cas_strict(root_abs, cas_r, offset, size)
        cur_raw = ChunkBlocks.decode_or_raw(stored, oodle)
        if len(cur_raw) != len(full_raw):
            raise SuiteError(SIZE_MESSAGE, 'size')
        if cur_raw == full_raw:
            items.append({'guid': grp['guid'], 'kind': 'toc', 'toc': grp['refs'][0][0],
                          'changed': False, 'stored_size': len(stored)})
            continue
        new_stored = _encode_replacement(stored, full_raw, oodle)
        new_off = alloc(cas_r, len(new_stored))
        appended.append((cas_r, new_stored))
        for rel, entry in grp['refs']:
            toc_ops.setdefault(rel, []).append(('loc', entry['loc_pos'], offset, size,
                                                new_off, len(new_stored)))
        items.append({'guid': grp['guid'], 'kind': 'toc', 'toc': grp['refs'][0][0],
                      'changed': True, 'stored_size': len(new_stored), 'offset': new_off})

    def bundle_sort_key(bid):
        bundle = bundles.get(bid) or {}
        return (str(bundle.get('toc', '')), int(bundle.get('record_at', 0)))

    total_bundles = len(bundle_groups)
    for bi, bid in enumerate(sorted(bundle_groups.keys(), key=bundle_sort_key)):
        _cancel(cancelled)
        _progress(progress, f'{bi}/{total_bundles}', bi, total_bundles)
        grp = bundle_groups[bid]
        bundle = grp['bundle']
        toc_rel = bundle.get('toc')
        toc = fresh_tocs.get(toc_rel)
        if toc is None:
            raise SuiteError(TOC_CHANGED_MESSAGE, 'toc_changed')
        record_at = bundle.get('record_at')
        walk = walk_bundle_record(toc.data, record_at)
        man_old = bundle.get('manifest') or {}
        me = walk[0]
        if (me['offset'], me['size'], me['patch'], me['catalog'], me['cas']) != (
                man_old.get('offset'), man_old.get('size'), man_old.get('patch'),
                man_old.get('catalog'), man_old.get('cas')):
            raise SuiteError(TOC_CHANGED_MESSAGE, 'toc_changed')
        manifest_cas = cas_rel(root_abs, me['patch'], me['catalog'], me['cas'])
        manifest_bytes = _read_cas_strict(root_abs, manifest_cas, me['offset'], me['size'])
        manifest = Manifest.parse(manifest_bytes)
        n_ebx, n_res, n_chunks = len(manifest.ebx), len(manifest.res), len(manifest.chunks)
        resolved = []
        for canon, full_raw, ref in grp['refs']:
            k = None
            for i, item in enumerate(manifest.chunks):
                if item['guid'] == canon:
                    k = i
                    break
            if k is None:
                raise SuiteError(MANIFEST_CHUNK_MISSING, 'manifest')
            ordinal = 1 + n_ebx + n_res + k
            if ordinal >= len(walk):
                raise SuiteError(MANIFEST_CHUNK_MISSING, 'manifest')
            fe = walk[ordinal]
            loc = ref.get('loc') or {}
            if (fe['patch'], fe['catalog'], fe['cas'], fe['offset'], fe['size']) != (
                    loc.get('patch'), loc.get('catalog'), loc.get('cas'),
                    loc.get('offset'), loc.get('size')) or fe['pair_pos'] != ref.get('pair_pos'):
                raise SuiteError(TOC_CHANGED_MESSAGE, 'toc_changed')
            resolved.append((fe['pair_pos'], ordinal, canon, full_raw, fe, k, manifest.chunks[k], ref))
        resolved.sort(key=lambda r: (r[0], r[1]))
        patched_manifest = bytearray(manifest_bytes)
        changed_any = False
        for pair_pos, ordinal, canon, full_raw, fe, k, chunk_item, ref in resolved:
            lo = int(chunk_item['logical_offset'])
            ls = int(chunk_item['logical_size'])
            if lo + ls > len(full_raw):
                raise SuiteError(SIZE_MESSAGE, 'size')
            cas_r = cas_rel(root_abs, fe['patch'], fe['catalog'], fe['cas'])
            stored_cur = _read_cas_strict(root_abs, cas_r, fe['offset'], fe['size'])
            cur_raw = ChunkBlocks.decode_or_raw(stored_cur, oodle)
            new_raw = part_of(full_raw, lo, ls, len(cur_raw))
            expect_bundle[(canon, bid, ref.get('pair_pos'))] = new_raw
            if cur_raw == new_raw:
                items.append({'guid': canon, 'kind': 'bundle', 'bundle_id': bid,
                              'changed': False, 'stored_size': len(stored_cur)})
                continue
            new_stored = _encode_replacement(stored_cur, new_raw, oodle)
            new_off = alloc(cas_r, len(new_stored))
            appended.append((cas_r, new_stored))
            sha_at = 36 + 20 * (n_ebx + n_res + k)
            if sha_at + 20 > len(patched_manifest):
                raise SuiteError(MANIFEST_CHUNK_MISSING, 'manifest')
            patched_manifest[sha_at:sha_at + 20] = hashlib.sha1(new_stored).digest()
            toc_ops.setdefault(toc_rel, []).append(('pair', pair_pos, fe['offset'], fe['size'],
                                                    new_off, len(new_stored)))
            changed_any = True
            items.append({'guid': canon, 'kind': 'bundle', 'bundle_id': bid, 'changed': True,
                          'stored_size': len(new_stored), 'offset': new_off})
        if changed_any:
            new_man = bytes(patched_manifest)
            man_off = alloc(manifest_cas, len(new_man))
            appended.append((manifest_cas, new_man))
            toc_ops.setdefault(toc_rel, []).append(('pair', walk[0]['pair_pos'], me['offset'], me['size'],
                                                    man_off, len(new_man)))

    toc_writes = {}
    toc_before = {}
    toc_bytes = 0
    for rel, _path in list_tocs(root_abs):
        raw = raw_tocs.get(rel, b'')
        toc_bytes += len(raw)
        ops = toc_ops.get(rel)
        if not ops:
            continue
        buf = bytearray(raw)
        for op in ops:
            if op[0] == 'loc':
                _tag, loc_pos, old_off, old_size, new_off, new_size = op
                if loc_pos + 12 > len(buf):
                    raise SuiteError(TOC_DAMAGED_MESSAGE, 'toc_damage')
                if _u32be(buf, loc_pos + 4) != old_off or _u32be(buf, loc_pos + 8) != old_size:
                    raise SuiteError(TOC_CHANGED_MESSAGE, 'toc_changed')
                struct.pack_into('>II', buf, loc_pos + 4, new_off, new_size)
            else:
                _tag, pair_pos, old_off, old_size, new_off, new_size = op
                if pair_pos + 8 > len(buf):
                    raise SuiteError(TOC_DAMAGED_MESSAGE, 'toc_damage')
                if _u32be(buf, pair_pos) != old_off or _u32be(buf, pair_pos + 4) != old_size:
                    raise SuiteError(TOC_CHANGED_MESSAGE, 'toc_changed')
                struct.pack_into('>II', buf, pair_pos, new_off, new_size)
        new_bytes = bytes(buf)
        if new_bytes != raw:
            toc_writes[rel] = new_bytes
            toc_before[rel] = _sha256_bytes(raw)

    appends = {}
    for cas_r, data in appended:
        appends[cas_r] = appends.get(cas_r, 0) + len(data)
    for cas_r, total in appends.items():
        cur = _cas_len_required(root_abs, cas_r)
        if cur + total > suite_common.CAS_LIMIT:
            raise SuiteError(f'{cas_r} would grow past 4 GB. Nothing was changed.', 'cas_cap')
    total_payload = sum(len(d) for _c, d in appended)
    cap = suite_common.PAYLOAD_CAP
    if total_payload > cap:
        raise SuiteError(
            f'This change is too large to prepare at once ({total_payload} of {cap}); split it into smaller changes.',
            'payload_cap')

    toc_after = []
    for rel, _path in list_tocs(root_abs):
        if rel in toc_writes:
            sha = _sha256_bytes(toc_writes[rel])
        else:
            sha = _sha256_bytes(raw_tocs.get(rel, b''))
        toc_after.append({'rel': rel, 'sha256': sha})
    cas_after = []
    for rel, _path in list_cas(root_abs):
        cur = _cas_len_required(root_abs, rel)
        cas_after.append({'rel': rel, 'length': cur + appends.get(rel, 0)})
    after_state = {
        'toc_after': toc_after,
        'toc_written': sorted(toc_writes.keys()),
        'cas_after': cas_after,
    }

    dedupe_copy = dict(dedupe)
    expect_bundle_copy = dict(expect_bundle)
    index_copy = dict(idx) if isinstance(idx, dict) else {}
    index_copy.setdefault('root', root_abs)

    def readback():
        fresh_map = {}
        for rel, path in list_tocs(root_abs):
            try:
                with open(path, 'rb') as f:
                    data = f.read()
            except OSError:
                continue
            if is_layout_toc(data):
                continue
            fresh_map[rel] = TocFile.load(data, path)
        for guid, full_raw in dedupe_copy.items():
            got = read_chunk_all(root_abs, index_copy, guid, tocs=fresh_map, oodle=oodle)
            if not got:
                raise SuiteError(READBACK_MESSAGE, 'readback')
            for entry in got:
                if entry['kind'] == 'toc':
                    if entry['raw'] != full_raw:
                        raise SuiteError(READBACK_MESSAGE, 'readback')
                else:
                    ref = entry.get('ref') or {}
                    key = (guid, ref.get('bundle_id'), ref.get('pair_pos'))
                    expected = expect_bundle_copy.get(key)
                    if expected is None:
                        lo = int(entry.get('logical_offset') or 0)
                        ls = int(entry.get('logical_size') or 0)
                        expected = full_raw[lo:lo + ls]
                        if entry['raw'][lo:lo + ls] != expected:
                            raise SuiteError(READBACK_MESSAGE, 'readback')
                    elif entry['raw'] != expected:
                        raise SuiteError(READBACK_MESSAGE, 'readback')

    return {
        'items': items,
        'appends': appends,
        'appended': appended,
        'toc_writes': toc_writes,
        'toc_before': toc_before,
        'toc_bytes': toc_bytes,
        'after_state': after_state,
        'readback': readback,
        'changed': bool(appended),
    }


def replace_chunks(root, index, replacements, *, backups_dir=None, oodle=None, progress=None,
                   cancelled=None, **tx):
    """Thin wrapper around suite_engine.write_transaction (no write code here)."""
    from . import paths, suite_engine
    replacements = list(replacements)
    if backups_dir is None:
        backups_dir = paths.app_path(paths.BACKUPS, 'suite')
    kind = tx.pop('kind', 'textures')
    if 'note' not in tx:
        note = f'Replace {len(replacements)} chunk(s)'
    else:
        note = tx.pop('note')

    def planner(ctx):
        return plan_chunks(root, ctx.get('index', index), replacements, oodle=oodle,
                           progress=progress, cancelled=cancelled)

    return suite_engine.write_transaction(root, backups_dir, kind, note, planner, oodle=oodle,
                                          progress=progress, cancelled=cancelled, **tx)


class BundleIndex:
    """Namespaced facade for the bundle index helpers."""

    build = staticmethod(build_index)
    load_or_build = staticmethod(load_or_build_index)
    index_key = staticmethod(index_key)
    read_location = staticmethod(read_location)
    read_chunk_all = staticmethod(read_chunk_all)
    cas_rel = staticmethod(cas_rel)


# Module-level aliases matching the design's prose names.
decode = ChunkBlocks.decode
decode_blocks = ChunkBlocks.decode_blocks
plausible_block_header = ChunkBlocks.plausible_block_header
decode_or_raw = ChunkBlocks.decode_or_raw
probe_prefix = ChunkBlocks.probe_prefix
read_prefix = ChunkBlocks.read_prefix
encode_blocks = ChunkBlocks.encode_blocks
reencode_like = ChunkBlocks.reencode_like
stored_size = ChunkBlocks.stored_size
