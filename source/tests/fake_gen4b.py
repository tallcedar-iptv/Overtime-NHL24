"""Synthetic Gen4b game trees and caches for the Suite engine tests (no live S:/, no real game bytes, no network)."""
import gzip
import hashlib
import json
import os
import pathlib
import struct
import zlib

from overtime_roster.app import suite_common
from overtime_roster.app.suite_common import guid_le, guid_le_bytes, guid_toc, guid_toc_bytes
from overtime_roster.app.suite_gen4b import ChunkBlocks, MANIFEST_MAGIC, Manifest, TOC_MAGIC

LAYOUT_DIR = 'Gen4b\\superbundlelayout\\nhl_installpackage_01'


def sha1(data):
    return hashlib.sha1(data).digest()


def guid_case(guid):
    """All container byte forms for one canonical GUID (M1 cross-container fixture)."""
    le = guid_le_bytes(guid)
    return {
        'guid': str(guid),
        'le': le,
        'toc': guid_toc_bytes(guid),
        'manifest': le,
        'texture_res': le,
        'legacy_record': le,
        'legacy_marker': le,
    }


def _sfo(values):
    """A minimal param.sfo that builds._sfo can read."""
    keys, data = b'', b''
    table = b''
    for key, value in values.items():
        kb = key.encode() + b'\0'
        vb = value.encode() + b'\0'
        table += struct.pack('<HHIII', len(keys), 0x0204, len(vb), len(vb), len(data))
        keys += kb
        data += vb + b'\0' * ((4 - len(vb) % 4) % 4)
    header_len = 20 + 16 * len(values)
    keys_at = header_len
    data_at = keys_at + len(keys)
    return struct.pack('<4s4I', b'\0PSF', 0x0101, keys_at, data_at, len(values)) + table + keys + data


def toc_bytes(bundles=None, chunks=None):
    """Build a minimal valid Frostbite TOC with chunk locations and inline bundle records."""
    bundles = list(bundles or [])
    chunks = list(chunks or [])
    locs = []
    loc_index = {}
    chunk_entries = []
    for spec in chunks:
        loc = spec.get('loc') if isinstance(spec.get('loc'), dict) else spec
        patch = 1 if loc.get('patch', spec.get('patch', 0)) else 0
        catalog = int(loc.get('catalog', spec.get('catalog', 0)))
        cas = int(loc.get('cas', spec.get('cas', 0)))
        offset = int(loc.get('offset', spec.get('offset', 0)))
        size = int(loc.get('size', spec.get('size', 0)))
        key = (patch, catalog, cas, offset, size)
        if 'loc_index' in spec:
            idx = int(spec['loc_index'])
            while len(locs) <= idx:
                locs.append(key)
        else:
            if key not in loc_index:
                loc_index[key] = len(locs)
                locs.append(key)
            idx = loc_index[key]
        chunk_entries.append((spec['guid'], idx))

    rel = 48                      # bytes 556..604 hold F(0..11)
    bundle_table_rel = rel
    rel += len(bundles) * 16
    chunk_table_rel = rel
    rel += len(chunk_entries) * 20
    loc_table_rel = rel
    rel += len(locs) * 12
    rel = (rel + 7) & ~7

    records = []
    for spec in bundles:
        entries = list(spec.get('entries', []))
        rec_offset = rel
        rec = bytearray(32)
        pairs = bytearray()
        flags = bytearray()
        for entry in entries:
            has_word = entry.get('word', True)
            if has_word:
                flags.append(1)
                word = ((1 if entry.get('patch') else 0) << 16) | ((int(entry.get('catalog', 0)) & 0xFF) << 8) \
                       | (int(entry.get('cas', 0)) & 0xFF)
                pairs += struct.pack('>I', word)
            else:
                flags.append(0)
            pairs += struct.pack('>II', int(entry['offset']), int(entry['size']))
        name_off = 32 + len(pairs)
        struct.pack_into('>I', rec, 8, name_off)
        struct.pack_into('>I', rec, 12, len(entries))
        struct.pack_into('>I', rec, 16, 32)
        record_bytes = bytes(rec) + bytes(pairs) + bytes(flags)
        records.append((rec_offset, len(entries), record_bytes))
        rel = rec_offset + len(record_bytes)

    total = max(620, 556 + rel)
    out = bytearray(total)
    out[0:3] = TOC_MAGIC
    base = 556
    struct.pack_into('>I', out, base + 4 * 1, bundle_table_rel)
    struct.pack_into('>I', out, base + 4 * 2, len(bundles))
    struct.pack_into('>I', out, base + 4 * 4, chunk_table_rel)
    struct.pack_into('>I', out, base + 4 * 5, len(chunk_entries))
    struct.pack_into('>I', out, base + 4 * 6, loc_table_rel)
    for j, (rec_offset, count, rec_bytes) in enumerate(records):
        row = base + bundle_table_rel + j * 16
        struct.pack_into('>II', out, row, 0, 0x40000000)
        struct.pack_into('>Q', out, row + 8, rec_offset)
    for j, (guid, idx) in enumerate(chunk_entries):
        row = base + chunk_table_rel + j * 20
        out[row:row + 16] = guid_toc_bytes(guid)
        # The locator low 24 bits are a 4-byte word offset into the location table (12-byte rows -> *3).
        struct.pack_into('>I', out, row + 16, (idx * 3) & 0xFFFFFF)
    for i, (patch, catalog, cas, offset, size) in enumerate(locs):
        row = base + loc_table_rel + i * 12
        word = (patch << 16) | (catalog << 8) | cas
        struct.pack_into('>III', out, row, word, offset, size)
    for rec_offset, _count, rec_bytes in records:
        at = base + rec_offset
        out[at:at + len(rec_bytes)] = rec_bytes
    return bytes(out)


def _norm_manifest_entries(ebx, res, chunks):
    out_ebx = []
    for i, item in enumerate(ebx or []):
        item = dict(item)
        item.setdefault('name', f'ebx_{i}')
        item.setdefault('original_size', 0)
        item.setdefault('sha1', sha1(f'ebx-{i}'.encode()))
        out_ebx.append(item)
    out_res = []
    for i, item in enumerate(res or []):
        item = dict(item)
        item.setdefault('name', f'res_{i}')
        item.setdefault('original_size', 0)
        item.setdefault('sha1', sha1(f'res-{i}'.encode()))
        item.setdefault('type', 0)
        item.setdefault('meta', b'\x00' * 16)
        item.setdefault('rid', 0)
        out_res.append(item)
    out_chunks = []
    for i, item in enumerate(chunks or []):
        item = dict(item)
        guid = item.get('guid', f'00000000-0000-0000-0000-{i:012d}')
        if isinstance(guid, (bytes, bytearray)):
            guid = guid_le(guid)
        item['guid'] = str(guid)
        item.setdefault('logical_offset', 0)
        item.setdefault('logical_size', 0)
        item.setdefault('sha1', sha1(f'chunk-{i}'.encode()))
        out_chunks.append(item)
    return out_ebx, out_res, out_chunks


def manifest_bytes(ebx=None, res=None, chunks=None, chunk_meta=b'', magic=MANIFEST_MAGIC):
    e, r, c = _norm_manifest_entries(ebx, res, chunks)
    return Manifest.build(e, r, c, chunk_meta=chunk_meta, magic=magic).to_bytes()


def _pack_block(raw, oodle=None):
    return ChunkBlocks.encode_blocks(raw, oodle=oodle)


def stored_blocks(raw, block_raw_size=262144):
    return ChunkBlocks.encode_blocks(raw, block_raw_size=block_raw_size, oodle=None)


def cas_bytes(chunks=None):
    return b''.join(bytes(c) for c in (chunks or []))


class FakeOodle:
    """Reversible fake codec (zlib by default; custom encode/decode for size/transform fixtures)."""

    def __init__(self, encode=None, decode=None, available=True):
        self._encode = encode or (lambda raw: zlib.compress(bytes(raw), 9))
        self._decode = decode or (lambda src: zlib.decompress(bytes(src)))
        self._available = available

    def available(self):
        return bool(self._available)

    def compress(self, raw):
        return bytes(self._encode(bytes(raw)))

    def decompress(self, src, raw_size):
        out = self._decode(bytes(src))
        if not isinstance(out, (bytes, bytearray)) or len(out) != int(raw_size):
            from overtime_roster.app.suite_common import SuiteError
            raise SuiteError('Oodle could not unpack a block. Nothing was changed.', 'oodle_unpack')
        return bytes(out)


FakeCodec = FakeOodle


def reverse_codec():
    return FakeOodle(encode=lambda raw: bytes(raw)[::-1], decode=lambda src: bytes(src)[::-1])


REVERSE_CODEC = reverse_codec()


def oodle_block(raw, fake_codec=None):
    """A type-17 block whose payload is produced by the fake codec (never a real DLL)."""
    codec = fake_codec or FakeOodle()
    raw = bytes(raw)
    comp = codec.compress(raw)
    if len(comp) > 0xFFFFF:
        raise ValueError('fixture block too big')
    return struct.pack('>IBBH', len(raw) & 0xFFFFFF, 17,
                       0x70 | ((len(comp) >> 16) & 0x0F), len(comp) & 0xFFFF) + bytes(comp)


def oodle_block_big(raw_len=300000, fake_codec=None):
    """A type-17 first block whose stored size is > 512 bytes (B2 slot-scan fixture)."""
    codec = fake_codec or REVERSE_CODEC
    raw = bytes((i % 251) for i in range(int(raw_len)))
    comp = codec.compress(raw)
    if len(comp) <= 512 or len(comp) > 0xFFFFF:
        raise ValueError('fixture needs a stored payload between 513 and 1048575 bytes')
    return struct.pack('>IBBH', len(raw) & 0xFFFFFF, 17,
                       0x70 | ((len(comp) >> 16) & 0x0F), len(comp) & 0xFFFF) + bytes(comp)


def raw_res_location(res_bytes, patch=0, catalog=1, cas=0, offset=0):
    """A location holding raw TextureRes bytes with no block header."""
    data = bytes(res_bytes)
    return {'patch': patch, 'catalog': catalog, 'cas': cas, 'offset': int(offset),
            'size': len(data), 'data': data}


def _mip_bytes(w, h, block_bytes):
    def up8(x):
        return ((x + 7) // 8) * 8
    return up8((w + 3) // 4) * up8((h + 3) // 4) * block_bytes


def zero_prefixed_raw_res(w=32, h=32, slices=1, fmt_byte=66, block_bytes=16, chunk_guid=None, mips=1):
    """A raw non-block TextureRes whose bytes 0..7 are all zero (B2 fixture)."""
    chunk_guid = chunk_guid or '11111111-2222-3333-4444-555555555555'
    header = bytearray(132)
    header[12] = int(fmt_byte)
    struct.pack_into('<HHH', header, 22, int(w), int(h), int(slices))
    header[30] = int(mips)
    header[32:48] = guid_le_bytes(chunk_guid)
    total = 0
    ww, hh = int(w), int(h)
    for i in range(int(mips)):
        size = _mip_bytes(ww, hh, block_bytes)
        struct.pack_into('<I', header, 48 + 4 * i, size)
        total += size
        ww, hh = max(1, ww // 2), max(1, hh // 2)
    payload = bytes(total * int(slices))
    return bytes(header) + payload


def texture_res(w=32, h=32, slices=1, mips=1, fmt_byte=66, block_bytes=16, chunk_guid=None):
    chunk_guid = chunk_guid or '11111111-2222-3333-4444-555555555555'
    header = bytearray(132)
    header[0:4] = b'RES\x01'
    header[12] = int(fmt_byte)
    struct.pack_into('<HHH', header, 22, int(w), int(h), int(slices))
    header[30] = int(mips)
    header[32:48] = guid_le_bytes(chunk_guid)
    total = 0
    ww, hh = int(w), int(h)
    for i in range(int(mips)):
        size = _mip_bytes(ww, hh, block_bytes)
        struct.pack_into('<I', header, 48 + 4 * i, size)
        total += size
        ww, hh = max(1, ww // 2), max(1, hh // 2)
    return bytes(header) + bytes(total * int(slices))


def corrupt_res_location():
    """Stored bytes with one plausible type-0 block then a wrong type (damaged on decode, raw_after_bad_blocks)."""
    first = struct.pack('>IBBH', 4, 0, 0x70, 4) + b'abcd'
    second = struct.pack('>IBBH', 4, 0x42, 0x70, 4) + b'efgh'
    return first + second


def bare_raw_non_texture():
    return b'\x00' * 8 + b'not a texture resource'


def gzip_bomb(path, uncompressed_bytes, *, repeat=1):
    """Write a small valid gzip whose decompressed output is larger than a small cache cap."""
    data = uncompressed_bytes if isinstance(uncompressed_bytes, (bytes, bytearray)) else b'A' * int(uncompressed_bytes)
    payload = bytes(data) * int(repeat)
    path = str(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(gzip.compress(payload, 9))
    return path


def gzip_json(path, obj):
    path = str(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    payload = json.dumps(obj, separators=(',', ':')).encode('utf-8')
    with open(path, 'wb') as f:
        f.write(gzip.compress(payload, 6))
    return path


def _layer_dir(root, patch, base_patch=False):
    if patch and base_patch:
        return os.path.join(root, 'game', 'Patch')
    if patch:
        return os.path.join(root, 'game-UPDATE', 'Patch')
    return os.path.join(root, 'game', 'Data')


def write_toc_cas(root, patch, toc_data, cas_data, *, catalog=1, cas=0, base_patch=False):
    root = os.path.abspath(str(root))
    layer = _layer_dir(root, patch, base_patch=base_patch)
    folder = os.path.join(layer, 'Gen4b', 'superbundlelayout', f'nhl_installpackage_{catalog:02d}')
    os.makedirs(folder, exist_ok=True)
    toc_path = os.path.join(folder, 'layout.toc')
    cas_path = os.path.join(folder, f'cas_{cas:02d}.cas')
    with open(toc_path, 'wb') as f:
        f.write(toc_data)
    with open(cas_path, 'wb') as f:
        f.write(cas_data)
    toc_rel = os.path.relpath(toc_path, root).replace('/', '\\')
    cas_rel = os.path.relpath(cas_path, root).replace('/', '\\')
    return {'toc_rel': toc_rel, 'toc_path': toc_path, 'cas_rel': cas_rel, 'cas_path': cas_path}


def build_root(tmp, update=False, patch_layer=True, eu=False, version='01.00', update_version='01.60',
               update_param=True, base_patch=False, data_toc=None, data_cas=None,
               patch_toc=None, patch_cas=None, mods=False):
    """A synthetic game root: game/ plus optional game-UPDATE/Patch; never a real game tree."""
    root = pathlib.Path(tmp)
    root.mkdir(parents=True, exist_ok=True)
    (root / 'game' / 'sce_sys').mkdir(parents=True, exist_ok=True)
    (root / 'game' / 'eboot.bin').write_bytes(b'\x7fELF-stub')
    product = 'CUSA37934' if eu else 'CUSA37933'
    region = 'eu' if eu else 'us'
    (root / 'game' / 'package.mft').write_text(f'ProductCode {product}\nGameRegion {region}\n', encoding='ascii')
    (root / 'game' / 'sce_sys' / 'param.sfo').write_bytes(
        _sfo({'TITLE_ID': product, 'APP_VER': version, 'APP_TYPE': '1'}))
    data_toc = toc_bytes() if data_toc is None else data_toc
    write_toc_cas(root, False, data_toc, b'' if data_cas is None else data_cas, catalog=1, cas=0)
    if base_patch:
        patch_toc = toc_bytes() if patch_toc is None else patch_toc
        write_toc_cas(root, True, patch_toc, b'' if patch_cas is None else patch_cas,
                      catalog=1, cas=0, base_patch=True)
    elif patch_layer:
        patch_toc = toc_bytes() if patch_toc is None else patch_toc
        write_toc_cas(root, True, patch_toc, b'' if patch_cas is None else patch_cas, catalog=1, cas=0)
    if update or (patch_layer and not base_patch):
        upd = root / 'game-UPDATE'
        if update and update_param:
            (upd / 'sce_sys').mkdir(parents=True, exist_ok=True)
            (upd / 'sce_sys' / 'param.sfo').write_bytes(
                _sfo({'TITLE_ID': product, 'APP_VER': update_version, 'APP_TYPE': '1'}))
        else:
            # A game-UPDATE folder can exist without sce_sys/param.sfo (row 5 provisional variant).
            upd.mkdir(parents=True, exist_ok=True)
    if mods:
        pathlib.Path(str(root) + '-mods').mkdir(parents=True, exist_ok=True)
    return root


def write_file(path, data):
    path = str(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as f:
        f.write(bytes(data))
    return path
