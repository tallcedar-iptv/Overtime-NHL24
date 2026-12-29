"""The bytes of an NHL 24 roster save: the INDEX/DATA container, the LZ4 payload, the database's CRCs and CRCValue.

INDEX lists four files, each stored in one or more extents of DATA: a 32-byte name, u64 extent count, u64 size, then per
extent u64 start, u64 end and 16 bytes the game leaves unset. A file is u32 payload length, u32 (0, or garbage the game
left there: 7 in a slot written under v1.0.1), an 8-byte time stamp and the payload. The roster's own payload is u8 1,
an LZ4 frame and the u32 unpacked size; unpacked it is an EA database ("DB") with an 18-byte trailer.

The CRCs and the meaning of CRCValue's values 1-8 come from hilals' nhl24-roster-tool (FINDINGS_AND_FIX.md).
"""
import hashlib
import os
import re
import struct
import zlib
from bisect import bisect_right
from dataclasses import dataclass

import lz4.block
import xxhash

from .errors import SlotError

NAME_LEN = 32
OWN_FILES = ('DATA', 'INDEX', 'NAME', 'backup.json')      # what a save writes anew, and a backup's note
SLOT = re.compile(r'RosterCustom\d+')
LZ4_MAGIC = b'\x04\x22\x4d\x18'
BLOCK = 65536
DIRECTORY = 0x18                # the table directory: 8 bytes a table (tag, offset)
META_CRC = re.compile(r'("CRCValue"\s*:\s*")([0-9A-Za-z]{54})(")')
META_NAME = re.compile(r'("FileDisplayName"\s*:\s*")([^"]*)(")')
# CRCValue: nine values of six base-62 digits. 1-8 cover one table each; 0 covers a group of tables in an order that is
# not known for NHL 24, and stays as it was.
CRC_TABLES = ('mHuy', 'ubPc', 'ZBac', 'eGlu', 'dSvy', 'EeYo', 'hHbv', 'xjgw')
BASE62 = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'

_REVERSED = bytes(int(f'{i:08b}'[::-1], 2) for i in range(256))


def crc(data):
    """CRC-32/MPEG-2 (poly 04C11DB7, start FFFFFFFF, most significant bit first), by way of zlib's reflected CRC."""
    v = zlib.crc32(bytes(data).translate(_REVERSED)) ^ 0xFFFFFFFF
    return int.from_bytes(v.to_bytes(4, 'little').translate(_REVERSED), 'big')


def base62(v):
    out = ''
    for _ in range(6):
        v, digit = divmod(v, 62)
        out = BASE62[digit] + out
    return out


# --- the container ---------------------------------------------------------------------------------
@dataclass
class Entry:
    name: str
    extra: bytes        # the u32 after the length
    stamp: bytes
    payload: bytes
    unset: bytes        # the extent's last 16 bytes
    start: int          # where its first extent was, which gives the order in DATA


def parse(index, data):
    entries, pos = [], 0
    try:
        while pos < len(index):
            name = index[pos:pos + NAME_LEN].rstrip(b'\0').decode('ascii')
            count, size = struct.unpack_from('<QQ', index, pos + NAME_LEN)
            pos += NAME_LEN + 16
            if not 1 <= count <= 1024:
                raise SlotError(f'INDEX gives {name} {count} pieces')
            blob, first, unset = bytearray(), None, b''
            for _ in range(count):
                a, b = struct.unpack_from('<QQ', index, pos)
                if not a <= b <= len(data):
                    raise SlotError(f'{name} points outside DATA (the file is cut off)')
                if first is None:
                    first, unset = a, index[pos + 16:pos + 32].ljust(16, b'\0')
                blob += data[a:b]
                pos += 32
            if len(blob) != size or len(blob) < 16 or struct.unpack_from('<I', blob)[0] + 16 != size:
                raise SlotError(f'{name} has the wrong length')
            entries.append(Entry(name, bytes(blob[4:8]), bytes(blob[8:16]), bytes(blob[16:]), unset, first))
    except (struct.error, UnicodeDecodeError):
        raise SlotError('INDEX is damaged') from None
    return entries


def build(entries):
    """(INDEX, DATA): every file in one piece, in the order they had in DATA; INDEX keeps its own order."""
    where, data = {}, bytearray()
    for e in sorted(entries, key=lambda e: e.start):
        a = len(data)
        data += struct.pack('<I', len(e.payload)) + e.extra + e.stamp + e.payload
        where[e.name] = (a, len(data))
    index = bytearray()
    for e in entries:
        a, b = where[e.name]
        index += e.name.encode('ascii').ljust(NAME_LEN, b'\0') + struct.pack('<QQQQ', 1, b - a, a, b) + e.unset
    return bytes(index), bytes(data)


def _rename(index, slot):
    b, pos = bytearray(index), 0
    while pos < len(b):
        if SLOT.fullmatch(bytes(b[pos:pos + NAME_LEN]).rstrip(b'\0').decode('ascii')):
            b[pos:pos + NAME_LEN] = slot.encode('ascii').ljust(NAME_LEN, b'\0')
        pos += NAME_LEN + 16 + 32 * struct.unpack_from('<Q', b, pos + NAME_LEN)[0]
    return bytes(b)


# --- LZ4 -------------------------------------------------------------------------------------------
def unpack(payload):
    if payload[:1] != b'\x01' or payload[1:5] != LZ4_MAGIC:
        raise SlotError('the roster file is not packed the way NHL 24 packs it')
    try:
        flags, pos, out = payload[5], 8, []
        while True:
            size = struct.unpack_from('<I', payload, pos)[0]
            pos += 4
            if size == 0:
                break
            n = size & 0x7FFFFFFF
            block = payload[pos:pos + n]
            if len(block) != n:
                raise SlotError('the roster file is cut off')
            out.append(block if size >> 31 else lz4.block.decompress(block, uncompressed_size=BLOCK))
            pos += n + (4 if flags & 0x10 else 0)
        data = b''.join(out)
        if flags & 4 and struct.unpack_from('<I', payload, pos)[0] != xxhash.xxh32(data).intdigest():
            raise SlotError('the roster file is damaged (its check number is wrong)')
        if struct.unpack_from('<I', payload, len(payload) - 4)[0] != len(data):
            raise SlotError('the roster file has the wrong size inside')
    except (struct.error, lz4.block.LZ4BlockError):
        raise SlotError('the roster file is damaged') from None
    return data


def pack(data):
    parts = [b'\x01', LZ4_MAGIC, bytes([0x64, 0x40, 0xA7])]
    for i in range(0, len(data), BLOCK):
        raw = data[i:i + BLOCK]
        small = lz4.block.compress(raw, store_size=False, mode='high_compression', compression=9)
        if len(small) < len(raw):
            parts += [struct.pack('<I', len(small)), small]
        else:
            parts += [struct.pack('<I', len(raw) | 0x80000000), raw]
    return b''.join(parts + [struct.pack('<III', 0, xxhash.xxh32(data).intdigest(), len(data))])


# --- the database ----------------------------------------------------------------------------------
@dataclass(frozen=True)
class Table:
    tag: str
    start: int          # its CRC slot and header
    row_size: int
    last_bit: int       # the game's deleted flag
    capacity: int
    count: int
    rows: int           # the first row
    end: int            # the next table's start (or the last table's rows CRC): the CRC stands here
    fields: tuple       # (tag, type, bit offset, bits)


def tables(db):
    """{tag: Table} of a database."""
    try:
        if db[:4] != b'DB\x00\x08':
            raise SlotError('the roster file holds no EA database')
        n = struct.unpack_from('<I', db, 0x10)[0]
        base = DIRECTORY + 8 * n
        if n > 500 or base > len(db):
            raise SlotError('the roster database is damaged')
        raw = []
        seen_tags, seen_offsets = set(), set()
        for i in range(n):
            tag, offset = struct.unpack_from('<4sI', db, DIRECTORY + 8 * i)
            tag, t = tag.decode('latin1'), base + offset
            if tag in seen_tags or offset in seen_offsets:
                raise SlotError('the roster database is damaged')
            seen_tags.add(tag); seen_offsets.add(offset)
            if t < base or t + 40 > len(db) - 4:
                raise SlotError('the roster database is damaged')
            raw.append((tag, t))
        starts = sorted(t for _tag, t in raw)
        out = {}
        for tag, t in raw:
            row_size, last_bit = struct.unpack_from('<II', db, t + 8)
            cap, count = struct.unpack_from('<HH', db, t + 20)
            nf = db[t + 28]                         # only the low byte counts field descriptors
            rows = t + 40 + 16 * nf
            next_index = bisect_right(starts, t)
            if next_index < len(starts):
                end = starts[next_index]
            else:
                # The last table's rows CRC lives at the next 4 bytes.  Roster databases carry
                # an 18-byte trailer after that CRC; Franchise databases end at the CRC itself
                # (or have trailing padding before it, as some tables do before the next table).
                natural = rows + cap * row_size
                if natural == len(db) - 4 or natural == len(db) - 22:
                    end = natural
                else:
                    end = len(db) - 4
            if rows > end or rows + cap * row_size > end:
                raise SlotError('the roster database is damaged')
            fields = []
            for k in range(nf):
                kind, off, name, bits = struct.unpack_from('<II4sI', db, t + 40 + 16 * k)
                fields.append((name.decode('latin1'), kind, off, bits))
            out[tag] = Table(tag, t, row_size, last_bit, cap, count, rows, end, tuple(fields))
    except struct.error:
        raise SlotError('the roster database is damaged') from None
    return out


def _crc_places(db):
    """[(name, where the CRC stands, the bytes it covers)]"""
    n = struct.unpack_from('<I', db, 0x10)[0]
    base = DIRECTORY + 8 * n
    out = [('header', 0x14, (0, 0x14)), ('directory', base, (DIRECTORY, base))]
    for t in tables(db).values():
        out.append((t.tag + ' header', t.start + 36, (t.start + 4, t.start + 36)))
        out.append((t.tag + ' rows', t.end, (t.start + 40, t.end)))
    return out


def bad_crcs(db):
    """Names of the CRCs that do not fit the bytes they cover; [] for a sound database."""
    view = memoryview(db)
    return [name for name, at, (a, b) in _crc_places(db) if struct.unpack_from('<I', db, at)[0] != crc(view[a:b])]


def changed_tables(a, b):
    """Tags of the tables whose header, fields or rows differ between two databases of the same layout."""
    a, b = bytes(a), bytes(b)
    return [t.tag for t in tables(a).values() if a[t.start + 4:t.start + 36] != b[t.start + 4:t.start + 36]
            or a[t.start + 40:t.end] != b[t.start + 40:t.end]]


def with_crcs(db, original):
    """(`db` as bytes with right CRCs, the tags of the tables that differ from `original`'s).

    The CRCs `db` carries count for nothing: an open roster keeps the ones it was opened with through every edit, undo and
    save. Tables that differ get new ones, the rest the ones `original` has."""
    out = bytearray(db)
    touched = changed_tables(original, out)
    for name, at, (a, b) in _crc_places(out):
        if name.split()[0] in touched:
            struct.pack_into('<I', out, at, crc(out[a:b]))
        else:
            out[at:at + 4] = original[at:at + 4]
    return bytes(out), touched


def table_value(db, table):
    """One value of CRCValue: the CRC of the live rows' CRCs, sorted."""
    byte, mask = table.last_bit // 8, 1 << table.last_bit % 8
    rows = []
    for a in range(table.rows, table.rows + table.count * table.row_size, table.row_size):
        if not db[a + byte] & mask:
            rows.append(crc(db[a:a + table.row_size]))
    rows.sort()
    return base62(crc(struct.pack(f'<{len(rows)}I', *rows)))


def bad_values(db, meta):
    """Tags whose value in the metadata's CRCValue does not fit; [] when all eight do (or there is no CRCValue)."""
    m = META_CRC.search(meta)
    if not m:
        return []
    tabs = tables(db)
    return [tag for i, tag in enumerate(CRC_TABLES, 1) if m[2][6 * i:6 * i + 6] != table_value(db, tabs[tag])]


def with_values(meta, db, touched):
    """The metadata text with CRCValue's values of the `touched` tables made right."""
    m = META_CRC.search(meta)
    if not m:
        return meta
    tabs, value = tables(db), m[2]
    for i, tag in enumerate(CRC_TABLES, 1):
        if tag in touched:
            value = value[:6 * i] + table_value(db, tabs[tag]) + value[6 * i + 6:]
    return meta[:m.start(2)] + value + meta[m.end(2):]


# --- a slot's files --------------------------------------------------------------------------------
def patch_sfo(raw, values):
    """param.sfo with text values replaced ({key: text}); keys it does not have are left out."""
    b = bytearray(raw)
    _magic, _ver, keys, data, count = struct.unpack_from('<4sIIII', b)
    for i in range(count):
        at = 20 + 16 * i
        ko, _fmt, _used, room, do = struct.unpack_from('<HHIII', b, at)
        key = bytes(b[keys + ko:b.index(b'\0', keys + ko)]).decode('ascii')
        if key in values:
            text = values[key].encode('utf-8')[:room - 1] + b'\0'
            b[data + do:data + do + room] = text.ljust(room, b'\0')
            struct.pack_into('<I', b, at + 4, len(text))
    return bytes(b)


def label(slot):
    m = re.fullmatch(r'RosterCustom(\d+)', slot or '')
    return f'Custom Roster {int(m[1]) + 1}' if m else slot


def seal_of(index, data):
    return hashlib.sha1(index).hexdigest() + hashlib.sha1(data).hexdigest()


class SaveFile:
    """A roster slot read from its folder. `db` is the unpacked database as bytes; nothing here changes after reading."""

    def __init__(self, folder):
        def read(name):
            with open(os.path.join(folder, name), 'rb') as f:
                return f.read()
        self.folder = folder
        try:
            self.index, self.data = read('INDEX'), read('DATA')
            self.rest = {}          # the slot's other files (sce_sys\...), so it can be written again without its folder
            for top, _dirs, names in os.walk(folder):
                for n in names:
                    part = os.path.relpath(os.path.join(top, n), folder)
                    if part not in OWN_FILES:
                        self.rest[part] = read(part)
        except OSError as e:
            raise SlotError(f'the slot has no readable {os.path.basename(e.filename or "file")}',
                            'missing' if isinstance(e, FileNotFoundError) else 'unreadable') from None
        self.entries = parse(self.index, self.data)
        packed = [e for e in self.entries if e.payload[:5] == b'\x01' + LZ4_MAGIC]
        if len(packed) != 1 or not SLOT.fullmatch(packed[0].name):
            raise SlotError('the slot holds no custom roster')
        self.roster = packed[0]
        self.db = unpack(self.roster.payload)
        self.meta_entry = next((e for e in self.entries if b'"CRCValue"' in e.payload), None)
        self.meta = self.meta_entry.payload.decode('latin1') if self.meta_entry else ''
        tabs = tables(self.db)
        missing = [t for t in CRC_TABLES + ('kOtt',) if t not in tabs]
        if missing:
            raise SlotError('this is not an NHL 24 roster (tables missing: ' + ', '.join(missing) + ')')

    @property
    def seal(self):
        """Tells these files from any others: of the bytes that were read, not of what is on the disk by now."""
        return seal_of(self.index, self.data)

    @property
    def display_name(self):
        m = META_NAME.search(self.meta)
        return m[2].encode('latin1').decode('utf-8', 'replace') if m else ''

    def files(self, db, slot, name=None):
        """({'DATA', 'INDEX', 'NAME': bytes}, the database with right CRCs, its changed tables, the metadata text) for
        `db` saved as `slot`. Nothing edited: DATA is the bytes that were read."""
        if not SLOT.fullmatch(slot) or len(slot) >= NAME_LEN:
            raise SlotError(f'{slot!r} is not a slot name')
        out, touched = with_crcs(db, self.db)
        meta = with_values(self.meta, out, touched)
        if name is not None:
            clean = re.sub(r'["\\\x00-\x1f]', '', name).strip() or 'Custom Roster'
            clean = clean.encode('utf-8').decode('latin1')
            meta = META_NAME.sub(lambda m: m[1] + clean + m[3], meta, count=1)
        if not touched and meta == self.meta:
            return {'DATA': self.data, 'INDEX': _rename(self.index, slot), 'NAME': slot.encode()}, out, touched, meta
        entries = []
        for e in self.entries:
            payload, title = e.payload, e.name
            if e is self.roster:
                title = slot
                if touched:
                    payload = pack(out)
            elif e is self.meta_entry:
                payload = meta.encode('latin1')
            entries.append(Entry(title, e.extra, e.stamp, payload, e.unset, e.start))
        index, data = build(entries)
        return {'DATA': data, 'INDEX': index, 'NAME': slot.encode()}, out, touched, meta
