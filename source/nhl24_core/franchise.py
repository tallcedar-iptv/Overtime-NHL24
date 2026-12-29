"""Reading an NHL 24 Franchise save.

A Franchise is a folder with DATA and INDEX.  INDEX names a BeAGM record holding a small header,
one outer LZ4 frame and a u32 unpacked size.  The outer frame decodes to a sequence of inner LZ4
frames separated by gaps and followed by a tail.  The inner frames hold the player record stream
and a DB08 database.  This module reads those by structure, joins the current-club rows to the
player records, and can take a save apart and put it back together.

The LZ4 frame reader/encoder and the padded-name record scan are adapted from
nhl27-save-editor (nhl_lz4.py, nhl_lz4_exact.py, nhl27_profile.py); see NOTICE.md.
"""
from __future__ import annotations

import datetime
import json
import re
import struct
from bisect import bisect_left
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import codec
from .errors import CoreError, SlotError
from .players import age as _age

# --- errors ----------------------------------------------------------------------------------------
class FranchiseError(CoreError):
    """A Franchise save could not be read, packed or understood; str() is one plain sentence."""
    code = 'franchise'


E_FOLDER = 'That folder does not hold a readable NHL 24 Franchise save.'
E_KIND = 'That folder holds a roster save, not a Franchise save.'
E_DAMAGED = 'The Franchise save is damaged and cannot be read.'
E_BEAGM = 'The Franchise save does not hold exactly one Franchise record.'
E_METADATA = 'The Franchise save has no readable season date.'
E_DB_MISSING = 'The Franchise save has no game database.'
E_DB_DUPLICATE = 'The Franchise save has more than one game database.'
E_DB_CRC = 'The Franchise save database has a wrong check number.'
E_CLUB_MISSING = 'The Franchise save has no club table.'
E_CLUB_DUPLICATE = 'The Franchise save has more than one club table.'
E_ROSTER_MISSING = 'The Franchise save has no roster table.'
E_ROSTER_DUPLICATE = 'The Franchise save has more than one roster table.'
E_TABLE = 'A Franchise table is damaged.'
E_RECORDS_MISSING = 'The Franchise save has no player records.'
E_RECORDS_DUPLICATE = 'The Franchise save has more than one player record stream.'
E_RECORDS_BAD = 'The Franchise save player records are damaged.'


def _fail(message: str, detail: str = '') -> None:
    if not message.endswith('.'):
        message += '.'
    raise FranchiseError(message, detail=detail)


# --- how a value is known ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Fact:
    """A value with how it is known: 'sure', 'likely', or 'unknown' (then value is None)."""
    value: Any
    how: str = 'sure'

    def __post_init__(self):
        if self.how not in ('sure', 'likely', 'unknown'):
            raise ValueError('a Fact is sure, likely or unknown')
        if self.how == 'unknown' and self.value is not None:
            raise ValueError('an unknown Fact has no value')


@dataclass(frozen=True)
class Club:
    number: int                 # 1..128, as the game numbers its club table
    name: str                   # cXHn
    city: str                   # bhQD
    short: str                  # xsnn

    @property
    def code(self) -> int:      # 0-based code used by dXSB, rights and draft fields
        return self.number - 1


@dataclass(frozen=True)
class Player:
    index: int                  # his place in the player record stream (XSWT points here)
    first_name: str
    last_name: str
    name: Fact                  # first + last, sure
    club: Fact                  # current Club or None, sure/unknown
    age: Fact                   # int or None, sure/unknown
    overall: Fact               # int or None, likely/unknown
    contract_years: Fact        # int or None, likely
    contract_amount: Fact       # dollars (stored u16 x $5,000) or None, likely
    draft_year: Fact            # int or None, sure/unknown
    draft_round: Fact           # int or None, sure/unknown
    draft_pick: Fact            # int or None, sure/unknown
    draft_club: Fact            # Club or None, sure/unknown
    rights: Fact                # Club or None, likely/unknown
    id: Fact                    # int or None, sure/unknown


# --- LZ4 frames (adapted from nhl27-save-editor / nhl_lz4.py) ---------------------------------------
_LZ4_MAGIC = b'\x04\x22\x4d\x18'


class _Lz4Error(ValueError):
    pass


def _rotl32(value: int, count: int) -> int:
    return ((value << count) | (value >> (32 - count))) & 0xFFFFFFFF


def xxh32(data: bytes, seed: int = 0) -> int:
    """The standard XXH32 digest used by LZ4 frame checksums."""
    p1, p2, p3, p4, p5 = 0x9E3779B1, 0x85EBCA77, 0xC2B2AE3D, 0x27D4EB2F, 0x165667B1
    pos = 0
    if len(data) >= 16:
        v1 = (seed + p1 + p2) & 0xFFFFFFFF
        v2 = (seed + p2) & 0xFFFFFFFF
        v3 = seed & 0xFFFFFFFF
        v4 = (seed - p1) & 0xFFFFFFFF
        limit = len(data) - 16
        while pos <= limit:
            values = struct.unpack_from('<4I', data, pos)
            pos += 16
            accumulators = [v1, v2, v3, v4]
            for index, value in enumerate(values):
                accumulator = (accumulators[index] + value * p2) & 0xFFFFFFFF
                accumulators[index] = (_rotl32(accumulator, 13) * p1) & 0xFFFFFFFF
            v1, v2, v3, v4 = accumulators
        result = (_rotl32(v1, 1) + _rotl32(v2, 7) + _rotl32(v3, 12) + _rotl32(v4, 18)) & 0xFFFFFFFF
    else:
        result = (seed + p5) & 0xFFFFFFFF
    result = (result + len(data)) & 0xFFFFFFFF
    while pos + 4 <= len(data):
        value = struct.unpack_from('<I', data, pos)[0]
        pos += 4
        result = (result + value * p3) & 0xFFFFFFFF
        result = (_rotl32(result, 17) * p4) & 0xFFFFFFFF
    while pos < len(data):
        result = (result + data[pos] * p5) & 0xFFFFFFFF
        pos += 1
        result = (_rotl32(result, 11) * p1) & 0xFFFFFFFF
    result ^= result >> 15
    result = (result * p2) & 0xFFFFFFFF
    result ^= result >> 13
    result = (result * p3) & 0xFFFFFFFF
    result ^= result >> 16
    return result & 0xFFFFFFFF


def _extended_length(data: bytes, pos: int, initial: int, limit: int) -> tuple[int, int]:
    length = initial
    if initial != limit:
        return length, pos
    while True:
        if pos >= len(data):
            raise _Lz4Error('truncated extended length')
        value = data[pos]
        pos += 1
        length += value
        if value != 255:
            return length, pos


def _decode_block(block: bytes, dictionary: bytes = b'') -> bytes:
    source = 0
    output = bytearray(dictionary[-65536:])
    prefix = len(output)
    while source < len(block):
        token = block[source]
        source += 1
        literal_length, source = _extended_length(block, source, token >> 4, 15)
        literal_end = source + literal_length
        if literal_end > len(block):
            raise _Lz4Error('literal run exceeds block')
        output.extend(block[source:literal_end])
        source = literal_end
        if source == len(block):
            break
        if source + 2 > len(block):
            raise _Lz4Error('truncated match offset')
        match_offset = struct.unpack_from('<H', block, source)[0]
        source += 2
        if match_offset == 0 or match_offset > len(output):
            raise _Lz4Error('invalid match offset')
        match_length, source = _extended_length(block, source, token & 0x0F, 15)
        match_length += 4
        match_pos = len(output) - match_offset
        for _ in range(match_length):
            output.append(output[match_pos])
            match_pos += 1
    return bytes(output[prefix:])


@dataclass
class Frame:
    """One decoded LZ4 frame with its original bytes and decoded content."""
    offset: int
    end: int
    raw: bytes
    original: bytes
    decoded: bytes
    flg: int
    bd: int
    header_extra: bytes
    block_size: int
    block_independent: bool
    block_checksum: bool
    content_checksum: bool


def _decode_frame(data: bytes, offset: int = 0) -> Frame:
    if data[offset:offset + 4] != _LZ4_MAGIC:
        raise _Lz4Error('LZ4 frame magic not found at requested offset')
    pos = offset + 4
    if pos + 3 > len(data):
        raise _Lz4Error('truncated frame header')
    descriptor_start = pos
    flg, bd = data[pos], data[pos + 1]
    pos += 2
    if flg >> 6 != 1:
        raise _Lz4Error('unsupported LZ4 frame version')
    if flg & 0x02:
        raise _Lz4Error('reserved FLG bit is set')
    block_code = (bd >> 4) & 0x07
    if block_code not in (4, 5, 6, 7) or bd & 0x8F:
        raise _Lz4Error('invalid block descriptor')
    block_independent = bool(flg & 0x20)
    block_checksum = bool(flg & 0x10)
    has_content_size = bool(flg & 0x08)
    content_checksum = bool(flg & 0x04)
    has_dictionary_id = bool(flg & 0x01)
    content_size = None
    if has_content_size:
        if pos + 8 > len(data):
            raise _Lz4Error('truncated content size')
        content_size = struct.unpack_from('<Q', data, pos)[0]
        pos += 8
    if has_dictionary_id:
        if pos + 4 > len(data):
            raise _Lz4Error('truncated dictionary id')
        pos += 4
    descriptor_end = pos
    header_extra = bytes(data[descriptor_start + 2:descriptor_end])
    header_checksum = data[pos]
    pos += 1
    if header_checksum != ((xxh32(data[descriptor_start:descriptor_end]) >> 8) & 0xFF):
        raise _Lz4Error('invalid frame header checksum')
    output = bytearray()
    blocks = 0
    sizes = []
    max_block_size = 1 << (8 + 2 * block_code)
    while True:
        if pos + 4 > len(data):
            raise _Lz4Error('truncated block size')
        raw_size = struct.unpack_from('<I', data, pos)[0]
        pos += 4
        if raw_size == 0:
            break
        uncompressed = bool(raw_size & 0x80000000)
        block_size = raw_size & 0x7FFFFFFF
        if block_size == 0 or block_size > max_block_size or pos + block_size > len(data):
            raise _Lz4Error('invalid or truncated block')
        block = data[pos:pos + block_size]
        pos += block_size
        if uncompressed:
            decoded = block
        else:
            dictionary = b'' if block_independent else bytes(output[-65536:])
            decoded = _decode_block(block, dictionary)
        output.extend(decoded)
        sizes.append(len(decoded))
        blocks += 1
        if block_checksum:
            if pos + 4 > len(data):
                raise _Lz4Error('truncated block checksum')
            expected = struct.unpack_from('<I', data, pos)[0]
            if expected != xxh32(block):
                raise _Lz4Error('invalid block checksum')
            pos += 4
    if content_checksum:
        if pos + 4 > len(data):
            raise _Lz4Error('truncated content checksum')
        expected = struct.unpack_from('<I', data, pos)[0]
        if expected != xxh32(bytes(output)):
            raise _Lz4Error('invalid content checksum')
        pos += 4
    if content_size is not None and len(output) != content_size:
        raise _Lz4Error('decoded size mismatch')
    decoded_bytes = bytes(output)
    return Frame(offset, pos, bytes(data[offset:pos]), decoded_bytes, decoded_bytes, flg, bd,
                 header_extra, max_block_size, block_independent, block_checksum, content_checksum)


def _find_frames(data: bytes) -> list[Frame]:
    frames = []
    start = 0
    while True:
        offset = data.find(_LZ4_MAGIC, start)
        if offset < 0:
            return frames
        try:
            frame = _decode_frame(data, offset)
        except _Lz4Error as exc:
            raise _Lz4Error(f'inner frame at {offset}: {exc}') from exc
        frames.append(frame)
        start = frame.end


# --- dense LZ4 block encoder (adapted from nhl27-save-editor / nhl_lz4_exact.py) --------------------
def _write_length(output: bytearray, extra: int) -> None:
    while extra >= 255:
        output.append(255)
        extra -= 255
    output.append(extra)


def _length_bytes(extra: int) -> bytes:
    result = bytearray()
    _write_length(result, extra)
    return bytes(result)


def _encode_sequence(literals: bytes, match_offset: int, match_length: int) -> bytes:
    literal_length = len(literals)
    match_code = match_length - 4
    result = bytearray((min(literal_length, 15) << 4 | min(match_code, 15),))
    if literal_length >= 15:
        result.extend(_length_bytes(literal_length - 15))
    result.extend(literals)
    result.extend(struct.pack('<H', match_offset))
    if match_code >= 15:
        result.extend(_length_bytes(match_code - 15))
    return bytes(result)


def _encode_last_literals(literals: bytes) -> bytes:
    result = bytearray((min(len(literals), 15) << 4,))
    if len(literals) >= 15:
        result.extend(_length_bytes(len(literals) - 15))
    result.extend(literals)
    return bytes(result)


def _previous_matches(data: bytes) -> list[tuple[int, int]]:
    size = len(data)
    if not size:
        return []
    suffixes = list(range(size))
    ranks = list(data)
    width = 1
    while width < size:
        keys = [(ranks[i], ranks[i + width] if i + width < size else -1) for i in range(size)]
        suffixes.sort(key=keys.__getitem__)
        new_ranks = [0] * size
        for index in range(1, size):
            prior, current = suffixes[index - 1:index + 1]
            new_ranks[current] = new_ranks[prior] + (keys[current] != keys[prior])
        ranks = new_ranks
        if ranks[suffixes[-1]] == size - 1:
            break
        width *= 2
    inverse = [0] * size
    for rank, position in enumerate(suffixes):
        inverse[position] = rank
    lcp = [0] * size
    length = 0
    for position in range(size):
        rank = inverse[position]
        if rank == 0:
            length = 0
            continue
        prior = suffixes[rank - 1]
        while position + length < size and prior + length < size and data[position + length] == data[prior + length]:
            length += 1
        lcp[rank] = length
        length = max(0, length - 1)
    base = 1 << (size - 1).bit_length()
    tree = [size] * (base * 2)
    tree[base:base + size] = lcp
    for index in range(base - 1, 0, -1):
        tree[index] = min(tree[index * 2], tree[index * 2 + 1])

    def common(left: int, right: int) -> int:
        left, right = sorted((left, right))
        left += base + 1
        right += base + 1
        result = size
        while left < right:
            if left & 1:
                result = min(result, tree[left])
                left += 1
            if right & 1:
                right -= 1
                result = min(result, tree[right])
            left //= 2
            right //= 2
        return result

    seen = []
    matches = []
    for position, rank in enumerate(inverse):
        index = bisect_left(seen, rank)
        best = (-1, 0)
        for neighbor in seen[max(0, index - 1):index + 1]:
            length = common(rank, neighbor)
            if length > best[1]:
                best = (suffixes[neighbor], length)
        matches.append(best)
        seen.insert(index, rank)
    return matches


_DENSE_CACHE: dict[bytes, bytes] = {}
_DENSE_CACHE_LIMIT = 64


def _encode_block_dense(data: bytes) -> bytes:
    if len(data) > 65536:
        raise _Lz4Error('dense block encoder is limited to 64 KiB')
    key = bytes(data)
    cached = _DENSE_CACHE.get(key)
    if cached is not None:
        return cached
    if not key:
        result = b''
    else:
        matches = _previous_matches(key)
        infinity = len(key) * 2 + 1024
        costs = [infinity] * (len(key) + 1)
        costs[0] = 0
        previous: dict[int, tuple[int, int, int, int]] = {}
        residue_costs = [infinity] * 255
        residue_anchors = [-1] * 255
        last_start = len(key) - 12
        for pos in range(max(0, last_start + 1)):
            if costs[pos] < infinity:
                residue = pos % 255
                anchor_cost = costs[pos] - pos - pos // 255
                if anchor_cost < residue_costs[residue]:
                    residue_costs[residue] = anchor_cost
                    residue_anchors[residue] = pos
            best_reference, best_length = matches[pos]
            maximum = len(key) - 5 - pos
            best_length = min(best_length, maximum)
            if best_reference < 0 or best_length < 4:
                continue
            quotient, residue = divmod(pos + 240, 255)
            low = min(range(residue + 1), key=residue_costs.__getitem__)
            best_residue = low
            adjusted_cost = residue_costs[low]
            if residue < 254:
                high = min(range(residue + 1, 255), key=residue_costs.__getitem__)
                if residue_costs[high] - 1 < adjusted_cost:
                    best_residue = high
                    adjusted_cost = residue_costs[high] - 1
            anchor = residue_anchors[best_residue]
            literal_cost = adjusted_cost + quotient + pos + 1
            lengths = set(range(4, min(best_length, 256) + 1))
            lengths.add(best_length)
            for length in lengths:
                end = pos + length
                cost = literal_cost + 2 + (length + 236) // 255
                if cost < costs[end]:
                    costs[end] = cost
                    previous[end] = (anchor, pos, best_reference, length)
        anchors = [0] + [a for a in previous if a <= len(key) - 5]
        final_anchor = min(anchors, key=lambda a: costs[a] + len(key) - a + 1 + (len(key) - a + 240) // 255)
        chunks = [_encode_last_literals(key[final_anchor:])]
        anchor = final_anchor
        while anchor:
            prior, match_start, reference, length = previous[anchor]
            chunks.append(_encode_sequence(key[prior:match_start], match_start - reference, length))
            anchor = prior
        result = b''.join(reversed(chunks))
        if _decode_block(result) != key:
            raise _Lz4Error('dense LZ4 block encoding failed verification')
    if len(_DENSE_CACHE) >= _DENSE_CACHE_LIMIT:
        _DENSE_CACHE.pop(next(iter(_DENSE_CACHE)))
    _DENSE_CACHE[key] = result
    return result


def _encode_frame_like(frame: Frame, content: bytes) -> bytes:
    if not frame.block_independent:
        raise _Lz4Error('cannot rebuild a dependent LZ4 frame')
    flg, bd = frame.flg, frame.bd
    descriptor = bytes((flg, bd))
    extra = frame.header_extra
    if flg & 0x08:                                  # a content-size field is present
        extra = struct.pack('<Q', len(content)) + extra[8:]
    header = _LZ4_MAGIC + descriptor + extra
    header += bytes(((xxh32(descriptor + extra) >> 8) & 0xFF,))
    output = bytearray(header)
    blocks = []
    for start in range(0, len(content), frame.block_size):
        raw = content[start:start + frame.block_size]
        encoded = _encode_block_dense(raw) if raw else b''
        if len(encoded) < len(raw):
            stored = False
            payload = encoded
            output.extend(struct.pack('<I', len(encoded)))
        else:
            stored = True
            payload = raw
            output.extend(struct.pack('<I', len(raw) | 0x80000000))
        output.extend(payload)
        blocks.append(payload)
        if frame.block_checksum:
            output.extend(struct.pack('<I', xxh32(payload)))
    output.extend(b'\0\0\0\0')
    if frame.content_checksum:
        output.extend(struct.pack('<I', xxh32(content)))
    return bytes(output)


# --- the container ----------------------------------------------------------------------------------
@dataclass
class Packed:
    """A save taken apart: INDEX entries, the outer frame and every inner frame."""
    _entries: list = field(repr=False)
    beagm: int
    outer: Frame
    inner: list

    @property
    def entries(self):
        """The INDEX entries without metadata payloads, so user/team text is not exposed."""
        return tuple(codec.Entry(entry.name, entry.extra, entry.stamp,
                                 b'' if entry.name == '__SaveLoadMetaData' else entry.payload,
                                 entry.unset, entry.start) for entry in self._entries)


def unpack(data: bytes, index: bytes) -> Packed:
    """Take DATA and INDEX apart into the outer and inner frames, keeping their raw bytes."""
    try:
        entries = codec.parse(index, data)
    except SlotError as exc:
        raise FranchiseError(E_DAMAGED, detail=str(exc)) from exc
    beagm = [i for i, entry in enumerate(entries) if entry.name.startswith('BeAGM')]
    if not beagm:
        _fail(E_KIND)
    if len(beagm) != 1:
        _fail(E_BEAGM)
    bi = beagm[0]
    payload = entries[bi].payload
    if len(payload) < 13 or payload[:1] != b'\x01':
        _fail(E_DAMAGED)
    try:
        outer = _decode_frame(payload, 1)
    except _Lz4Error as exc:
        raise FranchiseError(E_DAMAGED, detail=str(exc)) from exc
    if outer.end + 4 != len(payload):
        _fail(E_DAMAGED)
    if struct.unpack_from('<I', payload, outer.end)[0] != len(outer.decoded):
        _fail(E_DAMAGED)
    try:
        inner = _find_frames(outer.decoded)
    except _Lz4Error as exc:
        raise FranchiseError(E_DAMAGED, detail=str(exc)) from exc
    return Packed(entries, bi, outer, inner)


def pack(packed: Packed) -> tuple[bytes, bytes]:
    """Put a taken-apart save together again; returns (INDEX, DATA)."""
    if not isinstance(packed, Packed):
        _fail(E_DAMAGED)
    try:
        base = packed.outer.original
        frames = sorted(packed.inner, key=lambda frame: frame.offset)
        parts = []
        cursor = 0
        for frame in frames:
            if frame.offset < cursor or frame.offset > len(base) or frame.end > len(base):
                _fail(E_DAMAGED)
            parts.append(base[cursor:frame.offset])
            if frame.decoded == frame.original:
                parts.append(frame.raw)
            else:
                parts.append(_encode_frame_like(frame, frame.decoded))
            cursor = frame.end
        parts.append(base[cursor:])
        outer_decoded = b''.join(parts)
        if outer_decoded == base:
            outer_raw = packed.outer.raw
        else:
            outer_raw = _encode_frame_like(packed.outer, outer_decoded)
        payload = b'\x01' + outer_raw + struct.pack('<I', len(outer_decoded))
        old = packed._entries[packed.beagm]
        entries = list(packed._entries)
        entries[packed.beagm] = codec.Entry(old.name, old.extra, old.stamp, payload, old.unset, old.start)
        return codec.build(entries)
    except FranchiseError:
        raise
    except Exception as exc:
        raise FranchiseError(E_DAMAGED, detail=str(exc)) from exc


# --- records and tables -----------------------------------------------------------------------------
def _padded_text(stream: bytes, offset: int, size: int, empty: bool = False) -> str | None:
    raw = stream[offset:offset + size]
    text, separator, padding = raw.partition(b'\0')
    if len(raw) != size or not separator or any(padding) or (not empty and not text):
        return None
    try:
        value = text.decode('utf-8')
    except UnicodeDecodeError:
        return None
    return value if all(c.isprintable() for c in value) else None


def _record_positions(stream: bytes) -> list[int]:
    records = {}
    for match in re.finditer(rb'[^\x00\r\n]{1,24}\x00', stream):
        p = match.start() - 0x28
        if p < 0 or p + 0x1C0 > len(stream):
            continue
        city = _padded_text(stream, p, 40, empty=True)
        first = _padded_text(stream, p + 0x28, 25)
        last = _padded_text(stream, p + 0x41, 25)
        nickname = _padded_text(stream, p + 0x5A, 25, empty=True)
        if None in (city, first, last, nickname):
            continue
        if stream[p + 0x15F] not in (0, 1):
            continue
        keys = struct.unpack_from('<iii', stream, p + 0x74)
        if any(not -1 <= value <= 10_000_000 for value in keys):
            continue
        records[p] = (city, first, last, nickname)
    return sorted(records)


def _check_record_header(stream: bytes, positions: list[int]) -> None:
    if len(stream) < 8:
        _fail(E_RECORDS_BAD)
    body_length, count = struct.unpack_from('<II', stream, 0)
    if body_length + 4 != len(stream) or count != len(positions):
        _fail(E_RECORDS_BAD)


def _field_map(table) -> dict[str, tuple[int, int, int]]:
    return {name: (kind, bit, bits) for name, kind, bit, bits in table.fields}


def _read_bits(row: bytes, bit: int, bits: int) -> int:
    return (int.from_bytes(row, 'little') >> bit) & ((1 << bits) - 1)


def _read_text(db: bytes, table, row: int, fields, name: str) -> str:
    kind, bit, bits = fields[name]
    if kind != 0 or bit % 8 or bits % 8 or bits == 0:
        _fail(E_TABLE)
    start = table.rows + row * table.row_size + bit // 8
    raw = db[start:start + bits // 8]
    text, separator, padding = raw.partition(b'\0')
    if len(raw) != bits // 8 or not separator or any(padding) or not text:
        _fail(E_TABLE)
    try:
        value = text.decode('utf-8')
    except UnicodeDecodeError:
        _fail(E_TABLE)
    if not all(c.isprintable() for c in value):
        _fail(E_TABLE)
    return value


def _read_int(db: bytes, table, row: int, fields, name: str) -> int:
    kind, bit, bits = fields[name]
    if kind != 3 or bits <= 0 or bit + bits > table.row_size * 8:
        _fail(E_TABLE)
    start = table.rows + row * table.row_size
    return _read_bits(db[start:start + table.row_size], bit, bits)


def _season_date(packed: Packed) -> datetime.date:
    metas = [entry for entry in packed._entries if entry.name == '__SaveLoadMetaData']
    if len(metas) != 1:
        _fail(E_METADATA)
    try:
        info = json.loads(metas[0].payload.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError):
        _fail(E_METADATA)
    if not isinstance(info, dict):
        _fail(E_METADATA)
    raw = info.get('SeasonYear')
    if not isinstance(raw, int) or isinstance(raw, bool):
        _fail(E_METADATA)
    text = str(raw)
    if len(text) != 8:
        _fail(E_METADATA)
    try:
        return datetime.date(int(text[:4]), int(text[4:6]), int(text[6:]))
    except ValueError:
        _fail(E_METADATA)


def _row_deleted(db: bytes, table, row: int) -> bool:
    """DB08 tables mark deleted rows with the bit ``last_bit``; free rows are skipped when reading."""
    last_bit = struct.unpack_from('<I', db, table.start + 12)[0]
    if last_bit == 0xFFFFFFFF:
        return False
    if last_bit >= table.row_size * 8:
        _fail(E_TABLE)
    start = table.rows + row * table.row_size
    raw = db[start:start + table.row_size]
    if len(raw) != table.row_size:
        _fail(E_TABLE)
    return bool((int.from_bytes(raw, 'little') >> last_bit) & 1)


def _clubs(db: bytes, table) -> tuple[tuple[Club, ...], dict[int, Club]]:
    fields = _field_map(table)
    if not {'bhQD', 'cXHn', 'xsnn', 'vfEq'} <= set(fields):
        _fail(E_CLUB_MISSING)
    if table.row_size != 500 or table.count != 128:
        _fail(E_TABLE)
    by_code: dict[int, Club] = {}
    for r in range(table.count):
        if _row_deleted(db, table, r):
            continue
        code = _read_int(db, table, r, fields, 'vfEq')
        if code in by_code or not 0 <= code < table.count:
            _fail(E_TABLE)
        city = _read_text(db, table, r, fields, 'bhQD')
        name = _read_text(db, table, r, fields, 'cXHn')
        short = _read_text(db, table, r, fields, 'xsnn')
        by_code[code] = Club(code + 1, name, city, short)
    if len(by_code) != table.count:
        _fail(E_TABLE)
    clubs = tuple(by_code[code] for code in range(table.count))
    return clubs, by_code


def _roster_rows(db: bytes, table, clubs_by_code: dict[int, Club], records_count: int) -> dict[int, Club]:
    fields = _field_map(table)
    if not {'dXSB', 'XSWT', 'sVRt', 'QgFs', 'toWX'} <= set(fields):
        _fail(E_ROSTER_MISSING)
    if table.row_size != 20 or table.count <= 0:
        _fail(E_TABLE)
    rows: dict[int, Club] = {}
    for r in range(table.count):
        if _row_deleted(db, table, r):
            continue
        index = _read_int(db, table, r, fields, 'XSWT')
        code = _read_int(db, table, r, fields, 'dXSB')
        if index in rows or not 0 <= index < records_count:
            _fail(E_TABLE)
        club = clubs_by_code.get(code)
        if club is None:
            _fail(E_TABLE)
        rows[index] = club
    return rows


def _u16(stream: bytes, at: int) -> int:
    return struct.unpack_from('<H', stream, at)[0]


def _i8(stream: bytes, at: int) -> int:
    return struct.unpack_from('<b', stream, at)[0]


def _build_player(stream: bytes, p: int, index: int, season_date: datetime.date,
                  clubs_by_code: dict[int, Club], roster: dict[int, Club]) -> Player:
    city = _padded_text(stream, p, 40, empty=True)
    first = _padded_text(stream, p + 0x28, 25)
    last = _padded_text(stream, p + 0x41, 25)
    if first is None or last is None:
        _fail(E_TABLE)
    base = p + 0x41
    raw_id = struct.unpack_from('<i', stream, p + 0x78)[0]
    if raw_id >= 0:
        id_fact = Fact(raw_id, 'sure')
    else:
        id_fact = Fact(None, 'unknown')

    club = roster.get(index)
    club_fact = Fact(club, 'sure') if club is not None else Fact(None, 'unknown')

    day, month, year = stream[p + 298], stream[p + 299], stream[p + 301]
    born = None
    try:
        year_value = 1900 + year
        if 1800 <= year_value <= 2200:
            born_date = datetime.date(year_value, month + 1, day + 1)
            if born_date <= season_date:
                born = born_date.isoformat()
    except (ValueError, OverflowError):
        born = None
    if born is None:
        age_fact = Fact(None, 'unknown')
    else:
        age_fact = Fact(_age(born, season_date), 'sure')

    overall_raw = stream[p + 423]
    overall_fact = Fact(overall_raw, 'likely') if 1 <= overall_raw <= 99 else Fact(None, 'unknown')

    salary = _u16(stream, base + 87)
    years = stream[base + 238]
    contract_years = Fact(years, 'likely')
    contract_amount = Fact(salary * 5000, 'likely')

    pick = _u16(stream, base + 91)
    round_raw = stream[base + 243]
    draft_club_raw = stream[base + 244]
    draft_year_raw = stream[base + 245]
    if round_raw > 0 and pick > 0:
        draft_round = Fact(round_raw, 'sure')
        draft_pick = Fact(pick, 'sure')
        if 1 <= draft_year_raw <= 254:
            draft_year = Fact(1900 + draft_year_raw, 'sure')
        else:
            draft_year = Fact(None, 'unknown')
        club_draft = clubs_by_code.get(draft_club_raw) if 0 <= draft_club_raw < 32 else None
        draft_club = Fact(club_draft, 'sure') if club_draft is not None else Fact(None, 'unknown')
    else:
        draft_year = draft_round = draft_pick = draft_club = Fact(None, 'unknown')

    rights_raw = _i8(stream, base + 336)
    if 0 <= rights_raw < 32 and rights_raw in clubs_by_code:
        rights = Fact(clubs_by_code[rights_raw], 'likely')
    else:
        rights = Fact(None, 'unknown')

    return Player(index, first, last, Fact(f'{first} {last}'.strip(), 'sure'), club_fact, age_fact,
                  overall_fact, contract_years, contract_amount, draft_year, draft_round, draft_pick,
                  draft_club, rights, id_fact)


@dataclass
class Franchise:
    slot: str
    season_date: datetime.date
    clubs: tuple[Club, ...]
    players: tuple[Player, ...]
    packed: Packed
    roles: dict[str, Any] = field(default_factory=dict)

    @property
    def date(self) -> datetime.date:
        return self.season_date

    def pack(self) -> tuple[bytes, bytes]:
        return pack(self.packed)


def _read_folder(packed: Packed) -> Franchise:
    season_date = _season_date(packed)
    db_candidates = []
    for i, frame in enumerate(packed.inner):
        if frame.decoded[:4] != b'DB\x00\x08':
            continue
        try:
            tables = codec.tables(frame.decoded)
            bad = codec.bad_crcs(frame.decoded)
        except SlotError as exc:
            raise FranchiseError(E_DAMAGED, detail=str(exc)) from exc
        if bad:
            raise FranchiseError(E_DB_CRC, detail=', '.join(bad))
        db_candidates.append((i, tables))
    if not db_candidates:
        _fail(E_DB_MISSING)
    if len(db_candidates) != 1:
        _fail(E_DB_DUPLICATE)
    db_frame_index, db_tables = db_candidates[0]
    db = packed.inner[db_frame_index].decoded

    club_tables = [t for t in db_tables.values()
                   if {'bhQD', 'cXHn', 'xsnn', 'vfEq'} <= {f[0] for f in t.fields}]
    if not club_tables:
        _fail(E_CLUB_MISSING)
    if len(club_tables) != 1:
        _fail(E_CLUB_DUPLICATE)
    club_table = club_tables[0]
    clubs, clubs_by_code = _clubs(db, club_table)

    record_candidates = []
    for i, frame in enumerate(packed.inner):
        if frame.decoded[:4] == b'DB\x00\x08':
            continue
        positions = _record_positions(frame.decoded)
        if positions:
            _check_record_header(frame.decoded, positions)
            record_candidates.append((i, positions))
    if not record_candidates:
        _fail(E_RECORDS_MISSING)
    if len(record_candidates) != 1:
        _fail(E_RECORDS_DUPLICATE)
    record_frame_index, positions = record_candidates[0]
    stream = packed.inner[record_frame_index].decoded

    roster_tables = [t for t in db_tables.values()
                     if {'dXSB', 'XSWT', 'sVRt', 'QgFs', 'toWX'} <= {f[0] for f in t.fields}]
    if not roster_tables:
        _fail(E_ROSTER_MISSING)
    if len(roster_tables) != 1:
        _fail(E_ROSTER_DUPLICATE)
    roster_table = roster_tables[0]
    roster = _roster_rows(db, roster_table, clubs_by_code, len(positions))

    players = tuple(_build_player(stream, p, index, season_date, clubs_by_code, roster)
                    for index, p in enumerate(positions))
    roles = {'db': db_frame_index, 'records': record_frame_index,
             'club_table': club_table.tag, 'roster_table': roster_table.tag,
             'table_count': len(db_tables)}
    return Franchise(packed._entries[packed.beagm].name, season_date, clubs, players, packed, roles)


def open_folder(path) -> Franchise:
    """Read a Franchise folder (DATA and INDEX) and return its clubs, players and season date."""
    folder = Path(path)
    try:
        data = (folder / 'DATA').read_bytes()
        index = (folder / 'INDEX').read_bytes()
    except (OSError, TypeError) as exc:
        raise FranchiseError(E_FOLDER, detail=str(exc)) from exc
    try:
        packed = unpack(data, index)
        return _read_folder(packed)
    except FranchiseError:
        raise
    except Exception as exc:
        raise FranchiseError(E_DAMAGED, detail=str(exc)) from exc
