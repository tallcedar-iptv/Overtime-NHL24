"""NHL 24 (PS4/shadPS4) save container: chunk chain + LZ4 frame + EA DB."""
import struct, lz4.block as lb, xxhash, json, os, shutil, re

MAGIC = b'\x04\x22\x4d\x18'

CRC_TAB = []
for _i in range(256):
    _c = _i << 24
    for _ in range(8):
        _c = ((_c << 1) ^ 0x04C11DB7) & 0xFFFFFFFF if (_c & 0x80000000) else (_c << 1) & 0xFFFFFFFF
    CRC_TAB.append(_c)

def crc32_msb(data, init=0xFFFFFFFF):
    """Normal (MSB-first) CRC-32 with polynomial 0x04C11DB7, init=0xFFFFFFFF, xorout=0 used by EA TDB."""
    c = init
    for b in data:
        c = ((c << 8) & 0xFFFFFFFF) ^ CRC_TAB[((c >> 24) ^ b) & 0xFF]
    return c

ALPHA62 = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'
def b62_encode(v):
    out = []
    for _ in range(6):
        out.append(ALPHA62[v % 62])
        v //= 62
    return ''.join(reversed(out))

def update_tdb_crcs(db, ref_db=None):
    """Recompute and write TDB header, table-directory, table-header, and per-table trailing CRC-32s."""
    struct.pack_into('<I', db, 0x14, crc32_msb(db[0:0x14]))
    struct.pack_into('<I', db, 0x1b8, crc32_msb(db[0x18:0x1b8]))
    base = 0x1b8
    mv = memoryview(db)
    ref_mv = memoryview(ref_db) if ref_db is not None and len(ref_db) == len(db) else None
    for i in range(52):
        tag, o = struct.unpack_from('<4sI', db, 0x18 + 8 * i)
        t = base + o
        cap = struct.unpack_from('<H', db, t + 20)[0]
        rs = struct.unpack_from('<I', db, t + 8)[0]
        nf = struct.unpack_from('<I', db, t + 28)[0]
        rec0 = t + 40 + 16 * nf
        end = rec0 + cap * rs
        if ref_mv is not None and mv[t + 4 : end] == ref_mv[t + 4 : end]:
            continue
        struct.pack_into('<I', db, t + 36, crc32_msb(mv[t + 4 : t + 36]))
        struct.pack_into('<I', db, end, crc32_msb(mv[t + 40 : end]))

def compute_table_crc_segment(db, tag):
    """Compute the 6-char base-62 CRCValue segment for a single table (0x67554c0 in eboot.bin)."""
    from .edb import load_by_tag
    T = load_by_tag(db)[tag]
    rec_cnt = struct.unpack_from('<H', db, T.t + 22)[0]
    del_bit = T.cnt
    del_byte, del_mask = del_bit // 8, 1 << (del_bit % 8)
    crcs = []
    for r in range(rec_cnt):
        off = T.rec0 + r * T.rs
        if db[off + del_byte] & del_mask:
            continue
        crcs.append(crc32_msb(db[off : off + T.rs]))
    crcs.sort()
    packed = struct.pack(f'<{len(crcs)}I', *crcs)
    return b62_encode(crc32_msb(packed))

CRC_SEG_TABLES = ['mHuy', 'ubPc', 'ZBac', 'eGlu', 'dSvy', 'EeYo', 'hHbv', 'xjgw']

def update_metadata_crcvalue(chunks, db, ref_db=None):
    """Update segments 1..8 of CRCValue in the JSON metadata chunk to match the current DB."""
    import re
    from .edb import load_by_tag
    T = load_by_tag(db) if ref_db is not None else None
    for c in chunks:
        if b'CRCValue' in c[1]:
            txt = c[1].decode('latin1')
            m = re.search(r'"CRCValue":"([0-9A-Za-z]{54})"', txt)
            if m:
                cur = m.group(1)
                segs = [cur[i:i+6] for i in range(0, 54, 6)]
                for idx, t in enumerate(CRC_SEG_TABLES, 1):
                    if ref_db is not None and T is not None:
                        s = T[t]
                        if db[s.t+4 : s.end] == ref_db[s.t+4 : s.end]:
                            continue
                    segs[idx] = compute_table_crc_segment(db, t)
                c[1] = txt.replace(cur, ''.join(segs), 1).encode('latin1')

def read_chunks(d, index=None):
    if index is not None and len(index) != 320:
        pos = 0
        out = []
        while pos + 48 <= len(index):
            n_ext, total_sz = struct.unpack_from('<QQ', index, pos + 32)
            pos += 48
            raw = bytearray()
            hdr = None
            for e_idx in range(n_ext):
                start, end, _, _ = struct.unpack_from('<4Q', index, pos)
                pos += 32
                if e_idx == 0:
                    hdr = d[start + 8 : start + 16]
                    raw.extend(d[start + 16 : end])
                else:
                    raw.extend(d[start : end])
            out.append([hdr, bytes(raw)])
        return out
    out = []; p = 0
    while p + 16 <= len(d):
        n = struct.unpack_from('<Q', d, p)[0]
        if p + 16 + n > len(d): break
        out.append([d[p+8:p+16], d[p+16:p+16+n]])
        p += 16 + n
    if p == len(d): return out
    # the game sometimes writes extra bytes between the chunks its INDEX lists (seen in a game-saved slot): keep them as opaque RAW pieces
    if index is not None and len(index) % 0x50 == 0:
        ents = sorted(set((struct.unpack_from('<Q', index, k + 48)[0], struct.unpack_from('<Q', index, k + 56)[0]) for k in range(0, len(index), 0x50)))
        out = []; pos = 0
        for st, en in ents:
            if en <= st: continue
            if st < pos: raise AssertionError('overlapping INDEX entries')
            if st > pos: out.append([RAW, bytes(d[pos:st])])
            n = struct.unpack_from('<Q', d, st)[0]
            assert st + 16 + n == en, 'INDEX entry does not match a chunk'
            out.append([d[st+8:st+16], d[st+16:en]]); pos = en
        if pos < len(d): out.append([RAW, bytes(d[pos:])])
        return out
    raise AssertionError('trailing bytes in DATA')

RAW = b'RAW!RAW!'          # marker header: an opaque piece written back verbatim (no length/header)
def write_chunks(chunks):
    return b''.join(b if i == RAW else struct.pack('<Q', len(b)) + i + b for i, b in chunks)

def lz4_unpack(c):
    """c = 0x01 + LZ4 frame (+ u32 uncompressed size). returns decoded bytes"""
    assert c[0] == 1 and c[1:5] == MAGIC, 'not an LZ4 payload'
    flg = c[5]; p = 1 + 7; out = []
    while True:
        bs = struct.unpack_from('<I', c, p)[0]; p += 4
        if bs == 0: break
        n = bs & 0x7fffffff; blk = c[p:p+n]; p += n
        out.append(blk if bs >> 31 else lb.decompress(blk, uncompressed_size=65536))
        if flg & 0x10: p += 4
    data = b''.join(out)
    if flg & 4:
        assert struct.unpack_from('<I', c, p)[0] == xxhash.xxh32(data).intdigest(), 'xxh32 mismatch'
    return data

PACK = 'hc9'
def lz4_pack(data, level=9):
    hdr = MAGIC + bytes([0x64, 0x40, 0xa7])
    parts = [b'\x01', hdr]
    for i in range(0, len(data), 65536):
        raw = data[i:i+65536]
        if PACK == 'raw': comp = raw
        elif PACK == 'fast': comp = lb.compress(raw, store_size=False, mode='default')
        elif PACK == 'hc3': comp = lb.compress(raw, store_size=False, mode='high_compression', compression=3)
        else: comp = lb.compress(raw, store_size=False, mode='high_compression', compression=level)
        if len(comp) >= len(raw):
            parts.append(struct.pack('<I', len(raw) | 0x80000000) + raw)
        else:
            parts.append(struct.pack('<I', len(comp)) + comp)
    parts.append(b'\0\0\0\0')
    parts.append(struct.pack('<I', xxhash.xxh32(data).intdigest()))
    parts.append(struct.pack('<I', len(data)))
    return b''.join(parts)

def _chunk_spans(chs):
    """(start, end) of each chunk as write_chunks lays them out in DATA."""
    p = 0; out = []
    for i, b in chs:
        sz = len(b) if i == RAW else 16 + len(b)
        out.append((p, p + sz)); p += sz
    return out

def rebuild_extent_index(index, new_chunks):
    """INDEX for the game-saved layout (any INDEX that is not the fixed 320 bytes; see read_chunks).
    Each entry is a 32-byte name, an extent count, the total size, then that many 32-byte extents
    (start, end, 0, 0). The game splits the DB chunk into two extents around its metadata chunks, but
    write_chunks lays every chunk out in one piece, in entry order. So write one extent per chunk at its
    new position; this is the same shape as the 320-byte INDEX of tool-written slots. Issue: saving a
    slot the game had saved failed with 'Bad Request' (reindex only knew the 0x50-stride layout)."""
    spans = _chunk_spans(new_chunks)
    out = bytearray(); pos = 0; n = 0
    while pos + 48 <= len(index):
        n_ext = struct.unpack_from('<Q', index, pos + 32)[0]
        if n >= len(spans) or n_ext < 1 or pos + 48 + 32 * n_ext > len(index):
            raise AssertionError('INDEX does not match the chunks in DATA')
        start, end = spans[n]
        tail = index[pos + 48 + 16 : pos + 48 + 32]                # the two unused words of the first extent
        out += index[pos : pos + 32] + struct.pack('<4Q', 1, end - start, start, end) + tail
        pos += 48 + 32 * n_ext; n += 1
    if n != len(spans) or pos != len(index):
        raise AssertionError('INDEX does not match the chunks in DATA')
    return bytes(out)

def reindex(index, old_chunks, new_chunks):
    """Rewrite INDEX start/end/size for each entry, following the chunk it pointed at."""
    if len(index) != 320:                                          # same test read_chunks uses for the extent layout
        return rebuild_extent_index(index, new_chunks)
    olds, news = _chunk_spans(old_chunks), _chunk_spans(new_chunks)
    b = bytearray(index)
    for k in range(0, len(b) - 0x4f, 0x50):
        flag, size, start, end = struct.unpack_from('<4Q', b, k + 32)
        for ci, (os_, oe) in enumerate(olds):
            if os_ == start and oe == end:
                ns, ne = news[ci]
                struct.pack_into('<4Q', b, k + 32, flag, ne - ns, ns, ne)
    return bytes(b)

def slot_name_of(raw, fallback):
    """The slot name stored in a NAME file. A slot saved by another platform or emulator can carry a trailing
    newline, NUL bytes or spaces, so take just the RosterCustom<digits> part; if there is none, the NAME text with
    that padding stripped, and if that is empty too, the fallback (the folder name). Issue: Save failed with
    'slot names must keep the same length' because the raw NAME text was compared to the target slot."""
    text = raw.decode('latin1') if isinstance(raw, (bytes, bytearray)) else str(raw)
    m = re.search(r'RosterCustom\d+', text)
    return m.group(0) if m else (text.strip(' \t\r\n\x00') or fallback)

# The INDEX entry that names the slot starts with a zero-padded 32-byte name; the other entries are the game's
# own __SaveLoad* records, which never carry the slot name.
INDEX_NAME_LEN = 32

class Roster:
    """A RosterCustomN save: DATA chunk list, decoded DB in .db (mutable bytearray)."""
    def __init__(self, folder):
        self.folder = folder
        self.name = slot_name_of(open(os.path.join(folder, 'NAME'), 'rb').read(), os.path.basename(os.path.normpath(folder)))
        self.index = open(os.path.join(folder, 'INDEX'), 'rb').read()
        d = open(os.path.join(folder, 'DATA'), 'rb').read()
        self.chunks = read_chunks(d, self.index)
        self._old_chunks = [list(c) for c in self.chunks]      # as read from disk; INDEX is re-pointed from these
        self.di = next(i for i, c in enumerate(self.chunks) if c[1][:5] == b'\x01' + MAGIC)
        self._orig_db = lz4_unpack(self.chunks[self.di][1])
        self.db = bytearray(self._orig_db)
    def set_display_name(self, name):
        """Change FileDisplayName in the metadata chunk (the INDEX is fixed up on save)."""
        import re
        for c in self.chunks:
            if b'FileDisplayName' in c[1]:
                c[1] = re.sub(rb'"FileDisplayName":"[^"]*"', b'"FileDisplayName":"' + name.encode('latin1') + b'"', c[1], count=1)
                return True
        return False
    def save(self, out_folder=None, slot=None, title=None, update_table_crcs=True, update_crc_value=True):
        out = out_folder or self.folder
        os.makedirs(out, exist_ok=True)
        if update_table_crcs:
            update_tdb_crcs(self.db, self._orig_db)
        payload = lz4_pack(bytes(self.db))
        chunks = [list(c) for c in self.chunks]
        chunks[self.di] = [chunks[self.di][0], payload]
        if update_crc_value:
            update_metadata_crcvalue(chunks, self.db, self._orig_db)
        data = write_chunks(chunks)
        idx = reindex(self.index, self._old_chunks, chunks)
        if out != self.folder:
            for f in os.listdir(self.folder):
                s = os.path.join(self.folder, f)
                if os.path.isdir(s): shutil.copytree(s, os.path.join(out, f), dirs_exist_ok=True)
        name = self.name
        if slot is None: slot = os.path.basename(os.path.normpath(out))
        old = self.name if self.name.startswith('RosterCustom') else os.path.basename(os.path.normpath(self.folder))
        idx = bytearray(idx)
        idx = bytearray(rename_in_index(bytes(idx), slot))     # whatever slot name the INDEX carries, it must be this slot's
        if slot != old:
            name = slot
        open(os.path.join(out, 'DATA'), 'wb').write(data)
        open(os.path.join(out, 'INDEX'), 'wb').write(bytes(idx))
        open(os.path.join(out, 'NAME'), 'wb').write(name.encode())
        patch_sfo(os.path.join(out, 'sce_sys', 'param.sfo'), slot, title)
        return len(data)


def rename_in_index(idx, new):
    """INDEX with the entry that names the slot (a zero-padded 32-byte name RosterCustom<digits>) renamed to new.
    A name of a different length is written by padding that field again; nothing else in INDEX moves. (Used to be
    a same-length text replace over the whole file, keyed on the NAME file's text.)"""
    n = new.encode('latin1')
    if len(n) >= INDEX_NAME_LEN:
        raise ValueError('slot name %r is too long for the INDEX name field (%d bytes at most)' % (new, INDEX_NAME_LEN - 1))
    b = bytearray(idx); pos = 0
    while pos + INDEX_NAME_LEN <= len(b):
        if re.fullmatch(rb'RosterCustom\d+', bytes(b[pos:pos + INDEX_NAME_LEN]).rstrip(b'\0')):
            b[pos:pos + INDEX_NAME_LEN] = n.ljust(INDEX_NAME_LEN, b'\0')
        pos += 0x50 if len(b) == 320 else _extent_entry_len(b, pos)
    return bytes(b)

def _extent_entry_len(b, pos):
    """Size of the extent-layout INDEX entry at pos (48-byte header + n x 32-byte extents), never less than 48."""
    if pos + 40 > len(b): return len(b) - pos or 48
    n_ext = struct.unpack_from('<Q', b, pos + 32)[0]
    return 48 + 32 * n_ext if 48 + 32 * n_ext <= len(b) - pos else len(b) - pos

def patch_sfo(path, slot, title=None):
    """Point param.sfo at the new save-slot directory (and optionally the display title)."""
    import struct
    b = bytearray(open(path, 'rb').read())
    _, _, kt, dt, cnt = struct.unpack('<4sIIII', b[:20])
    for i in range(cnt):
        ko, fmt, ln, mx, do = struct.unpack('<HHIII', b[20+i*16:36+i*16])
        k = bytes(b[kt+ko:b.index(b'\0', kt+ko)]).decode()
        new = None
        if k == 'SAVEDATA_DIRECTORY': new = slot
        elif k in ('MAINTITLE',) and title: new = title
        if new is not None:
            v = new.encode() + b'\0'
            assert len(v) <= mx
            b[dt+do:dt+do+mx] = v.ljust(mx, b'\0')
            b[20+i*16+4:20+i*16+8] = struct.pack('<I', len(v))
    open(path, 'wb').write(bytes(b))
