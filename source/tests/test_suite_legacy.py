"""Suite legacy engine tests: index scan/read, bounded cache, in-place/shared-resized replace (M4), raw-old (C-M3)."""
import gzip
import hashlib
import json
import os
import pathlib
import struct

import pytest

import fake_gen4b
from overtime_roster.app import suite_common, suite_engine, suite_gen4b, suite_legacy
from overtime_roster.app.suite_common import (
    Cancelled, OodleMissing, OODLE_MISSING_MESSAGE, SuiteError,
    guid_le, guid_le_bytes, guid_toc, guid_toc_bytes,
)

IDX_G = '11111111-2222-3333-4444-555555555555'
DATA_G = 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
DATA2_G = '01234567-89ab-cdef-0123-456789abcdef'
C1_G = 'deadbeef-dead-beef-dead-beefdeadbeef'
C2_G = '99999999-8888-7777-6666-555555555555'
DATA_TOC_REL = 'game\\Data\\Gen4b\\superbundlelayout\\nhl_installpackage_01\\layout.toc'
PATCH_TOC_REL = 'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_01\\layout.toc'
DATA_CAS_REL = 'game\\Data\\Gen4b\\superbundlelayout\\nhl_installpackage_01\\cas_00.cas'


def _facts(root):
    return {'root': str(root), 'shape_ok': True, 'title': 'CUSA37933', 'region': 'us',
            'version': '01.00', 'update': '01.60', 'product_code': 'CUSA37933',
            'game_region': 'us', 'has_update': True, 'patch_layer': True}


def _wk():
    return dict(facts_fn=_facts, processes=lambda: [], program_path=lambda pid: '')


def _type0_blocks(raw, block_size):
    raw = bytes(raw)
    if not raw:
        return b'\x00' * 8
    out = bytearray()
    for i in range(0, len(raw), block_size):
        piece = raw[i:i + block_size]
        out += struct.pack('>IBBH', len(piece) & 0xFFFFFF, 0, 0x70 | ((len(piece) >> 16) & 0x0F),
                           len(piece) & 0xFFFF) + piece
    return bytes(out)


def _stored(raw, block_size=262144, raw_old=False):
    if raw_old:
        return bytes(raw)
    if block_size >= 4096:
        return fake_gen4b.stored_blocks(raw, block_size)
    return _type0_blocks(raw, block_size)


def _block_ranges(stored):
    out = []
    pos = 0
    while pos < len(stored):
        _rs, _typ, _flags, ss = suite_gen4b._parse_block_header(stored, pos)
        end = pos + 8 + ss
        out.append((pos, end))
        pos = end
    return out


def _stop_blocks(stored):
    """Raises when the block stream does not decode with no codec (used by tests to sanity check fixtures)."""
    return suite_gen4b.ChunkBlocks.decode(stored)


def _record(name, guid, raw_offset, raw_size, stored_start=0, stored_end=0):
    return {'name': name, 'guid': guid, 'raw_offset': raw_offset, 'raw_size': raw_size,
            'stored_start': stored_start, 'stored_end': stored_end}


def _index_raw(records, prefix=b'', suffix=b''):
    n = len(records)
    base = len(prefix) + 56 * n
    names = b''
    name_offsets = []
    for r in records:
        nm = r['name'].encode('ascii') + b'\0'
        name_offsets.append(base + len(names))
        names += nm
    raw = bytearray(prefix + b'\x00' * (56 * n) + names + suffix)
    for i, r in enumerate(records):
        off = len(prefix) + i * 56
        struct.pack_into('<q', raw, off, name_offsets[i])
        struct.pack_into('<q', raw, off + 8, int(r.get('stored_start', 0)))
        struct.pack_into('<q', raw, off + 16, int(r.get('stored_end', 0)))
        struct.pack_into('<q', raw, off + 24, int(r.get('raw_offset', 0)))
        struct.pack_into('<q', raw, off + 32, int(r.get('raw_size', 0)))
        raw[off + 40:off + 56] = guid_le_bytes(r['guid'])
    return bytes(raw)


def _game_root(tmp_path, name, parts, toc_specs, patch_toc=None, patch_parts=None, patch_specs=None):
    cas = bytearray()
    offs = []
    for p in parts:
        offs.append(len(cas))
        cas.extend(p)

    def make_toc(specs, offsets, content):
        chunks = []
        for guid, idx in specs:
            chunks.append({'guid': guid, 'patch': 0, 'catalog': 1, 'cas': 0,
                           'offset': offsets[idx], 'size': len(content[idx])})
        return fake_gen4b.toc_bytes(chunks=chunks)

    toc = make_toc(toc_specs, offs, parts)
    if patch_specs is not None:
        pcas = bytearray()
        poffs = []
        for p in patch_parts or []:
            poffs.append(len(pcas))
            pcas.extend(p)
        ptoc = make_toc(patch_specs, poffs, patch_parts or [])
        pcas_bytes = bytes(pcas)
    else:
        ptoc = patch_toc if patch_toc is not None else fake_gen4b.toc_bytes()
        pcas_bytes = b''
    root = fake_gen4b.build_root(tmp_path / name, update=True, patch_layer=True,
                                 data_toc=toc, data_cas=bytes(cas), patch_toc=ptoc, patch_cas=pcas_bytes)
    return root


def _simple(tmp_path, name='root', raw=b'LEGACY FILE DATA', file_name='nhl/ui/file.gfx',
            block_size=262144, raw_old=False, marker=False, index_raw_old=False,
            index_prefix=b'', index_suffix=b''):
    stored = _stored(raw, block_size=block_size, raw_old=raw_old)
    rec = _record(file_name, DATA_G, 0, len(raw), 0, 0)
    idx_raw = _index_raw([rec], prefix=index_prefix, suffix=index_suffix)
    if marker:
        idx_raw = idx_raw + suite_legacy.marker_bytes(DATA_G, len(raw))
    idx_stored = idx_raw if index_raw_old else _stored(idx_raw, block_size=262144)
    root = _game_root(tmp_path, name, [idx_stored, stored],
                      [(IDX_G, 0), (DATA_G, 1)])
    return {'root': root, 'file_name': file_name, 'raw': raw, 'stored': stored,
            'idx_stored': idx_stored, 'idx_raw': idx_raw, 'block_size': block_size}


def _index(root):
    return suite_gen4b.build_index(root)


def _backups(tmp_path):
    return tmp_path / 'backups' / 'suite'


# --- scan / read / M1 -------------------------------------------------------------------------------------------------
def test_legacy_scan_read_guid_bytes_marker_4byte_stride_and_missing(tmp_path):
    raw = b'LEGACY DATA ' * 200
    part = raw[10:110]
    stored = _stored(raw, 262144)
    rec = _record('nhl/ui/file.gfx', DATA_G, 10, 100, 0, 0)
    prefix = b'\x00\x00\x00\x00'             # records start at a 4-byte (non-0) offset
    marker = suite_legacy.marker_bytes(DATA_G, len(raw))
    idx_raw = _index_raw([rec], prefix=prefix, suffix=marker)
    idx_stored = _stored(idx_raw, 262144)
    root = _game_root(tmp_path, 'root', [idx_stored, stored], [(IDX_G, 0), (DATA_G, 1)])
    index = _index(root)
    res = suite_legacy.find_index(root, index, 'nhl/ui/file.gfx', oodle=None)
    assert res['chunk_guid'] == IDX_G and res['toc'].endswith('layout.toc')
    assert res['rec']['guid'] == DATA_G and res['rec']['name'] == 'nhl/ui/file.gfx'
    assert res['rec']['raw_offset'] == 10 and res['rec']['raw_size'] == 100
    assert res['raw'] == idx_raw
    assert res['skipped'] == {'oodle': 0, 'damaged': 0}
    # M1: record GUID and marker use guid_le_bytes, NOT the TOC reversed form
    assert guid_le(guid_le_bytes(DATA_G)) == DATA_G
    assert guid_le_bytes(DATA_G) != guid_toc_bytes(DATA_G)
    assert guid_toc(guid_toc_bytes(DATA_G)) == DATA_G
    assert marker == struct.pack('<q', len(raw)) + guid_le_bytes(DATA_G)
    assert marker != struct.pack('<q', len(raw)) + guid_toc_bytes(DATA_G)
    # TOC bytes carry the reversed GUID while the index record carries bytes_le
    toc_bytes = pathlib.Path(root / 'game' / 'Data' / 'Gen4b' / 'superbundlelayout' /
                             'nhl_installpackage_01' / 'layout.toc').read_bytes()
    assert guid_toc_bytes(DATA_G) in toc_bytes and guid_le_bytes(DATA_G) in idx_raw
    # read_legacy slices the record's raw range
    assert suite_legacy.read_legacy(root, index, 'nhl/ui/file.gfx', oodle=None) == part
    # Missing name
    with pytest.raises(SuiteError) as err:
        suite_legacy.find_index(root, index, 'nhl/ui/missing.gfx', oodle=None)
    assert str(err.value) == "This file was not found in the game's legacy file index: nhl/ui/missing.gfx."
    assert err.value.code == 'legacy_missing'
    with pytest.raises(SuiteError) as err:
        suite_legacy.read_legacy(root, index, 'nhl/ui/missing.gfx', oodle=None)
    assert err.value.code == 'legacy_missing'


def test_legacy_record_validation_and_adjacent_i_plus_52(tmp_path):
    raw = b'0123456789' * 4
    stored = _stored(raw, 262144)
    r1 = _record('nhl/ui/one.bin', DATA_G, 0, 10, 0, 0)
    r2 = _record('nhl/ui/two.bin', DATA_G, 10, 20, 0, 0)
    # adjacent records at offsets 0 and 56 (the i += 52 + 4 rule)
    idx_raw = _index_raw([r1, r2])
    assert suite_legacy._parse_records(idx_raw) and len(suite_legacy._parse_records(idx_raw)) == 2
    # Invalid records are rejected: name without '/', bad raw_size, bad stored range, bad guid
    bads = [
        _record('noslash', DATA_G, 0, 10),
        _record('nhl/ui/x.bin', DATA_G, 0, 0),          # raw_size 0
        _record('nhl/ui/y.bin', DATA_G, 0, 10, 20, 10),  # stored_start > stored_end
        _record('nhl/ui/z.bin', DATA_G, -1, 10),        # raw_offset < 0
    ]
    for bad in bads:
        raw_bad = _index_raw([bad])
        assert suite_legacy._parse_records(raw_bad) == []
    # A record whose GUID is not in the allowed set is skipped
    idx_stored = _stored(idx_raw, 262144)
    root = _game_root(tmp_path, 'root', [idx_stored, stored], [(IDX_G, 0), (DATA_G, 1)])
    index = _index(root)
    assert suite_legacy.find_index(root, index, 'nhl/ui/two.bin', oodle=None)['raw'] == idx_raw
    assert suite_legacy.read_legacy(root, index, 'nhl/ui/two.bin', oodle=None) == raw[10:30]


# --- in-place replace / M4 all records remapped ---------------------------------------------------------------
def test_legacy_in_place_same_size_and_equality_skip(tmp_path):
    raw = b'A' * 512 + b'B' * 512
    stored = _type0_blocks(raw, 512)
    ranges = _block_ranges(stored)
    r1 = _record('nhl/ui/a.bin', DATA_G, 0, 512, ranges[0][0], ranges[0][1])
    r2 = _record('nhl/ui/b.bin', DATA_G, 512, 512, ranges[1][0], ranges[1][1])
    idx_raw = _index_raw([r1, r2])
    idx_stored = _stored(idx_raw, 262144)
    root = _game_root(tmp_path, 'root', [idx_stored, stored], [(IDX_G, 0), (DATA_G, 1)])
    index = _index(root)
    new_a = bytes((i * 7 + 3) % 256 for i in range(512))
    backups = _backups(tmp_path)
    res = suite_legacy.replace_legacy(root, index, {'nhl/ui/a.bin': new_a},
                                     backups_dir=str(backups), oodle=None, **_wk())
    assert res['noop'] is False
    fresh = _index(root)
    assert suite_legacy.read_legacy(root, fresh, 'nhl/ui/a.bin', oodle=None) == new_a
    assert suite_legacy.read_legacy(root, fresh, 'nhl/ui/b.bin', oodle=None) == b'B' * 512
    # Equality skip: replacing with the same bytes is a no-op with no snapshot
    info = _simple(tmp_path, name='eq', raw=b'SAME DATA')
    idx = _index(info['root'])
    res = suite_legacy.replace_legacy(info['root'], idx, {info['file_name']: b'SAME DATA'},
                                      backups_dir=str(_backups(tmp_path / 'eq')), oodle=None, **_wk())
    assert res == {'changed': 0, 'noop': True}
    assert not _backups(tmp_path / 'eq').exists()


def test_legacy_in_place_shifted_unmodified_record_m4(tmp_path):
    codec = fake_gen4b.FakeOodle()
    raw = b'A' * 4096 + b'B' * 4096
    part0 = fake_gen4b.oodle_block(b'A' * 4096, codec)
    part1 = fake_gen4b.oodle_block(b'B' * 4096, codec)
    stored = part0 + part1
    ranges = _block_ranges(stored)
    assert ranges[0] == (0, len(part0)) and ranges[1] == (len(part0), len(stored))
    r1 = _record('nhl/ui/a.bin', DATA_G, 0, 4096, ranges[0][0], ranges[0][1])
    r2 = _record('nhl/ui/b.bin', DATA_G, 4096, 4096, ranges[1][0], ranges[1][1])
    idx_raw = _index_raw([r1, r2])
    idx_stored = _stored(idx_raw, 262144)
    root = _game_root(tmp_path, 'root', [idx_stored, stored], [(IDX_G, 0), (DATA_G, 1)])
    index = _index(root)
    # Incompressible replacement for block 0 -> new block 0 is type-0 (larger), shifting block 1
    new_a = bytes((i * 37 + 11) % 256 for i in range(4096))
    backups = _backups(tmp_path)
    res = suite_legacy.replace_legacy(root, index, {'nhl/ui/a.bin': new_a},
                                     backups_dir=str(backups), oodle=codec, **_wk())
    assert res['noop'] is False
    fresh = _index(root)
    assert suite_legacy.read_legacy(root, fresh, 'nhl/ui/a.bin', oodle=codec) == new_a
    assert suite_legacy.read_legacy(root, fresh, 'nhl/ui/b.bin', oodle=codec) == b'B' * 4096
    res2 = suite_legacy.find_index(root, fresh, 'nhl/ui/b.bin', oodle=codec)
    rec_b = res2['rec']
    # The unmodified record was remapped to the shifted block range (M4)
    new_index = suite_legacy.find_index(root, fresh, 'nhl/ui/a.bin', oodle=codec)
    new_idx_raw = new_index['raw']
    rec_a = new_index['rec']
    # Read fresh data chunk and parse new block ranges
    data_entry = next(e for e in fresh['toc_refs'][DATA_G])
    stored_new = suite_gen4b._read_cas_strict(
        str(root), suite_gen4b.cas_rel(str(root), data_entry['patch'], data_entry['catalog'],
                                       data_entry['cas']),
        data_entry['offset'], data_entry['size'])
    new_ranges = _block_ranges(stored_new)
    assert len(new_ranges) == 2
    assert rec_a['stored_start'] == new_ranges[0][0] and rec_a['stored_end'] == new_ranges[0][1]
    assert rec_b['stored_start'] == new_ranges[1][0] and rec_b['stored_end'] == new_ranges[1][1]
    assert rec_b['stored_start'] > rec_a['stored_end'] - 1
    assert new_index['raw'] != idx_raw


# --- resized single record --------------------------------------------------------------------------------------------
def test_legacy_resized_single_record_fast_path_and_marker(tmp_path):
    raw = b'x' * 50
    stored = _stored(raw, 512)
    rec = _record('nhl/ui/movie.gfx', DATA_G, 0, len(raw), 0, 0)
    marker = suite_legacy.marker_bytes(DATA_G, len(raw))
    idx_raw = _index_raw([rec], suffix=marker)
    idx_stored = _stored(idx_raw, 262144)
    root = _game_root(tmp_path, 'root', [idx_stored, stored], [(IDX_G, 0), (DATA_G, 1)])
    index = _index(root)
    new_bytes = bytes((i * 13) % 256 for i in range(2000))
    backups = _backups(tmp_path)
    res = suite_legacy.replace_legacy(root, index, {'nhl/ui/movie.gfx': new_bytes},
                                     backups_dir=str(backups), oodle=None, **_wk())
    assert res['noop'] is False
    fresh = _index(root)
    got = suite_legacy.find_index(root, fresh, 'nhl/ui/movie.gfx', oodle=None)
    rec2 = got['rec']
    assert rec2['stored_start'] == 0 and rec2['stored_end'] == 0
    assert rec2['raw_offset'] == 0 and rec2['raw_size'] == len(new_bytes)
    assert suite_legacy.marker_bytes(DATA_G, len(new_bytes)) in got['raw']
    assert suite_legacy.read_legacy(root, fresh, 'nhl/ui/movie.gfx', oodle=None) == new_bytes
    # Appended chunk uses encode_blocks with block size clamped 4096..262144 (old first block was 512)
    entry = fresh['toc_refs'][DATA_G][0]
    blocks = (len(new_bytes) + 4095) // 4096
    assert entry['size'] == len(new_bytes) + 8 * blocks

    # Absent marker is fine on the single-record fast path
    info = _simple(tmp_path, name='nomarker', raw=b'abcde', file_name='nhl/ui/nom.bin')
    idx2 = _index(info['root'])
    res2 = suite_legacy.replace_legacy(info['root'], idx2, {'nhl/ui/nom.bin': b'LONGER CONTENT'},
                                      backups_dir=str(_backups(tmp_path / 'nm')), oodle=None, **_wk())
    assert res2['noop'] is False
    fresh2 = _index(info['root'])
    assert suite_legacy.read_legacy(info['root'], fresh2, 'nhl/ui/nom.bin', oodle=None) == b'LONGER CONTENT'


def test_legacy_malformed_shared_layout_refused(tmp_path):
    raw = b'Z' * 1024
    stored = _type0_blocks(raw, 512)
    ranges = _block_ranges(stored)
    r1 = _record('nhl/ui/one.bin', DATA_G, 0, 50, 0, 0)                  # claims whole chunk
    r2 = _record('nhl/ui/two.bin', DATA_G, 50, 50, ranges[0][0], ranges[0][1])
    idx_raw = _index_raw([r1, r2])
    root = _game_root(tmp_path, 'root', [_stored(idx_raw, 262144), stored], [(IDX_G, 0), (DATA_G, 1)])
    index = _index(root)
    backups = _backups(tmp_path)
    toc_before = pathlib.Path(root / 'game' / 'Data' / 'Gen4b' / 'superbundlelayout' /
                              'nhl_installpackage_01' / 'layout.toc').read_bytes()
    cas_path = root / 'game' / 'Data' / 'Gen4b' / 'superbundlelayout' / 'nhl_installpackage_01' / 'cas_00.cas'
    cas_before = cas_path.read_bytes()
    with pytest.raises(SuiteError) as err:
        suite_legacy.plan_legacy(root, index, {'nhl/ui/two.bin': b'N' * 80}, oodle=None)
    assert str(err.value) == ("The game's file layout for this change is not one Overtime can rebuild safely; "
                              "nothing was changed.")
    assert err.value.code == 'layout'
    with pytest.raises(SuiteError) as err:
        suite_legacy.replace_legacy(root, index, {'nhl/ui/two.bin': b'N' * 80},
                                    backups_dir=str(backups), oodle=None, **_wk())
    assert err.value.code == 'layout'
    assert not backups.exists()
    assert cas_path.read_bytes() == cas_before


# --- M4 shared resized placement + duplicate reuse + marker ------------------------------------------------
def test_legacy_m4_shared_resized_placement_duplicate_and_marker(tmp_path):
    block = 512
    old_raw = bytes((i * 5 + 1) % 256 for i in range(1024))
    old_stored = _type0_blocks(old_raw, block)
    ranges = _block_ranges(old_stored)
    assert len(ranges) == 2
    r_u = _record('nhl/ui/u.bin', DATA_G, 50, 50, ranges[0][0], ranges[0][1])
    r_a = _record('nhl/ui/a.bin', DATA_G, 0, 50, ranges[0][0], ranges[0][1])
    r_b = _record('nhl/ui/b.bin', DATA_G, 100, 50, ranges[0][0], ranges[0][1])
    r_c = _record('nhl/ui/c.bin', DATA_G, 150, 50, ranges[0][0], ranges[0][1])
    marker = suite_legacy.marker_bytes(DATA_G, len(old_raw))
    idx_raw = _index_raw([r_u, r_a, r_b, r_c], suffix=marker)
    root = _game_root(tmp_path, 'root', [_stored(idx_raw, 262144), old_stored],
                      [(IDX_G, 0), (DATA_G, 1)])
    index = _index(root)
    new_a = bytes((i * 11 + 2) % 256 for i in range(50))
    new_b = bytes((i * 17 + 9) % 256 for i in range(600))
    files = {'nhl/ui/a.bin': new_a, 'nhl/ui/b.bin': new_b, 'nhl/ui/c.bin': new_b}
    backups = _backups(tmp_path)
    plan = suite_legacy.plan_legacy(root, index, files, oodle=None)
    assert plan['changed'] is True
    assert len(plan['appended']) == 2          # data chunk + rebuilt index chunk
    new_data_stored = plan['appended'][0][1]
    # new raw layout: baseAt = 512 (unmodified U end = 100), A at 0, B at 512, C reuses B
    expected_new_raw = bytearray(old_raw[:512])
    expected_new_raw[0:50] = new_a
    expected_new_raw.extend(new_b)
    expected_new = bytes(expected_new_raw)
    assert _block_ranges(new_data_stored) == _block_ranges(_type0_blocks(expected_new, block))
    res = suite_legacy.replace_legacy(root, index, files, backups_dir=str(backups),
                                      oodle=None, **_wk())
    assert res['noop'] is False
    fresh = _index(root)
    assert suite_legacy.read_legacy(root, fresh, 'nhl/ui/a.bin', oodle=None) == new_a
    assert suite_legacy.read_legacy(root, fresh, 'nhl/ui/b.bin', oodle=None) == new_b
    assert suite_legacy.read_legacy(root, fresh, 'nhl/ui/c.bin', oodle=None) == new_b
    assert suite_legacy.read_legacy(root, fresh, 'nhl/ui/u.bin', oodle=None) == old_raw[50:100]
    got_b = suite_legacy.find_index(root, fresh, 'nhl/ui/b.bin', oodle=None)
    got_c = suite_legacy.find_index(root, fresh, 'nhl/ui/c.bin', oodle=None)
    got_a = suite_legacy.find_index(root, fresh, 'nhl/ui/a.bin', oodle=None)
    got_u = suite_legacy.find_index(root, fresh, 'nhl/ui/u.bin', oodle=None)
    assert got_a['rec']['raw_offset'] == 0 and got_a['rec']['raw_size'] == 50
    assert got_b['rec']['raw_offset'] == 512 and got_b['rec']['raw_size'] == 600
    assert got_c['rec']['raw_offset'] == 512 and got_c['rec']['raw_size'] == 600
    assert got_b['rec']['stored_start'] == got_c['rec']['stored_start']
    assert got_u['rec']['raw_offset'] == 50 and got_u['rec']['raw_size'] == 50
    new_len = len(expected_new)
    assert new_len == 1112
    assert suite_legacy.marker_bytes(DATA_G, new_len) in got_b['raw']
    assert suite_legacy.marker_bytes(DATA_G, len(old_raw)) not in got_b['raw']


# --- indexes as mods write them ----------------------------------------------------------------------------------------
def _mod_written(tmp_path, old_len=None, past_end=0, shared=False, extra=b''):
    """Four files in a chunk of two blocks; `c` is in the last one, `b` does not begin at a block."""
    old_raw = bytes((i * 5 + 1) % 256 for i in range(900))
    stored = _type0_blocks(old_raw, 512)
    first, last = _block_ranges(stored)
    recs = [_record('nhl/ui/a.bin', DATA_G, 0, 50, *first), _record('nhl/ui/b.bin', DATA_G, 100, 50, *first),
            _record('nhl/ui/c.bin', DATA_G, 600, 200, last[0], last[1] + past_end),
            _record('nhl/ui/d.bin', DATA_G, 100 if shared else 200, 50, *first)]
    idx_raw = _index_raw(recs, suffix=suite_legacy.marker_bytes(DATA_G, old_len or len(old_raw)) + extra)
    root = _game_root(tmp_path, 'root', [_stored(idx_raw, 262144), stored], [(IDX_G, 0), (DATA_G, 1)])
    return root, old_raw


def _replace_and_read(tmp_path, root, files):
    suite_legacy.replace_legacy(root, _index(root), files, backups_dir=str(_backups(tmp_path)), oodle=None, **_wk())
    fresh = _index(root)
    return {n: suite_legacy.read_legacy(root, fresh, f'nhl/ui/{n}.bin', oodle=None) for n in 'abcd'}, \
        suite_legacy.find_index(root, fresh, 'nhl/ui/a.bin', oodle=None)


def test_legacy_chunk_length_left_old_by_a_mod(tmp_path):
    root, old = _mod_written(tmp_path, old_len=700)
    got, index = _replace_and_read(tmp_path, root, {'nhl/ui/a.bin': b'N' * 80})
    assert got == {'a': b'N' * 80, 'b': old[100:150], 'c': old[600:800], 'd': old[200:250]}
    assert suite_legacy.marker_bytes(DATA_G, 700) not in index['raw']
    assert suite_legacy.marker_bytes(DATA_G, 1024 + 80) in index['raw']


def test_legacy_two_old_chunk_lengths_are_refused(tmp_path):
    root, _old = _mod_written(tmp_path, old_len=700, extra=suite_legacy.marker_bytes(DATA_G, 701))
    with pytest.raises(SuiteError) as err:
        suite_legacy.plan_legacy(root, _index(root), {'nhl/ui/a.bin': b'N' * 80}, oodle=None)
    assert err.value.code == 'layout'


@pytest.mark.parametrize('new', [b'N' * 80, b'N' * 50])
def test_legacy_record_that_ends_past_its_chunk(tmp_path, new):
    root, old = _mod_written(tmp_path, past_end=124)
    got, _ = _replace_and_read(tmp_path, root, {'nhl/ui/a.bin': new})
    assert got == {'a': new, 'b': old[100:150], 'c': old[600:800], 'd': old[200:250]}


def test_legacy_same_size_file_beside_a_resized_one(tmp_path):
    root, old = _mod_written(tmp_path)
    got, _ = _replace_and_read(tmp_path, root, {'nhl/ui/a.bin': b'N' * 80, 'nhl/ui/b.bin': b'M' * 50})
    assert got == {'a': b'N' * 80, 'b': b'M' * 50, 'c': old[600:800], 'd': old[200:250]}


def test_legacy_same_size_file_whose_bytes_another_file_uses(tmp_path):
    root, old = _mod_written(tmp_path, shared=True)
    got, _ = _replace_and_read(tmp_path, root, {'nhl/ui/a.bin': b'N' * 80, 'nhl/ui/b.bin': b'M' * 50})
    assert got == {'a': b'N' * 80, 'b': b'M' * 50, 'c': old[600:800], 'd': old[100:150]}


# --- raw-old (C-M3) and strict raw fallback (m9) ---------------------------------------------------------------------
def test_legacy_raw_old_in_place_shared_resized_and_bad_stream(tmp_path):
    # m9: raw non-block data chunk is read as raw
    raw = b'\x00' * 8 + bytes(range(100))
    info = _simple(tmp_path, name='rawread', raw=raw, raw_old=True)
    idx = _index(info['root'])
    assert suite_legacy.read_legacy(info['root'], idx, info['file_name'], oodle=None) == raw

    # A plausible block stream with a bad later block raises (never falls back to raw)
    bad_stored = fake_gen4b.corrupt_res_location()
    rec = _record('nhl/ui/bad.bin', DATA_G, 0, 8, 0, 0)
    idx_raw = _index_raw([rec])
    root_bad = _game_root(tmp_path, 'bad', [_stored(idx_raw, 262144), bad_stored],
                          [(IDX_G, 0), (DATA_G, 1)])
    idx_bad = _index(root_bad)
    with pytest.raises(SuiteError) as err:
        suite_legacy.read_legacy(root_bad, idx_bad, 'nhl/ui/bad.bin', oodle=None)
    assert str(err.value) == 'Unsupported block compression 0x42.' and err.value.code == 'block_type'

    # C-M3 raw-old in-place: records with non-empty stored ranges are remapped via raw block map
    old_raw = b'\x00' * 8 + bytes((i * 3 + 1) % 256 for i in range(1016))
    rec1 = _record('nhl/ui/one.bin', DATA_G, 0, 100, 0, 100)
    rec2 = _record('nhl/ui/two.bin', DATA_G, 100, 100, 100, 200)
    idx_raw = _index_raw([rec1, rec2])
    root = _game_root(tmp_path, 'rawinplace', [_stored(idx_raw, 262144), old_raw],
                      [(IDX_G, 0), (DATA_G, 1)])
    index = _index(root)
    new_one = bytes((i * 29 + 5) % 256 for i in range(100))
    plan = suite_legacy.plan_legacy(root, index, {'nhl/ui/one.bin': new_one}, oodle=None)
    assert plan['changed'] is True
    new_raw = new_one + old_raw[100:]
    expected_stored = suite_gen4b.ChunkBlocks.encode_blocks(new_raw, 262144)
    assert plan['appended'][0][1] == expected_stored
    assert plan['appended'][0][1][4] == 0      # type-0 blocks
    res = suite_legacy.replace_legacy(root, index, {'nhl/ui/one.bin': new_one},
                                      backups_dir=str(_backups(tmp_path / 'ri')),
                                      oodle=None, **_wk())
    assert res['noop'] is False
    fresh = _index(root)
    assert suite_legacy.read_legacy(root, fresh, 'nhl/ui/one.bin', oodle=None) == new_one
    assert suite_legacy.read_legacy(root, fresh, 'nhl/ui/two.bin', oodle=None) == old_raw[100:200]
    got1 = suite_legacy.find_index(root, fresh, 'nhl/ui/one.bin', oodle=None)['rec']
    assert got1['stored_start'] == 0 and got1['stored_end'] == len(expected_stored)

    # C-M3 raw-old shared-resized: block = 262144; records remapped from raw ranges; marker required
    block = 262144
    old_raw = b'\x00' * 8 + bytes((i * 5 + 3) % 256 for i in range(1016))
    rec_u = _record('nhl/ui/u.bin', DATA_G, 100, 100, 100, 200)
    rec_a = _record('nhl/ui/a.bin', DATA_G, 0, 100, 0, 100)
    rec_b = _record('nhl/ui/b.bin', DATA_G, 200, 50, 200, 250)
    marker = suite_legacy.marker_bytes(DATA_G, len(old_raw))
    idx_raw = _index_raw([rec_u, rec_a, rec_b], suffix=marker)
    root = _game_root(tmp_path, 'rawshared', [_stored(idx_raw, 262144), old_raw],
                      [(IDX_G, 0), (DATA_G, 1)])
    index = _index(root)
    new_a = bytes((i * 19 + 4) % 256 for i in range(100))
    new_b = bytes((i * 23 + 7) % 256 for i in range(600))
    plan = suite_legacy.plan_legacy(root, index, {'nhl/ui/a.bin': new_a, 'nhl/ui/b.bin': new_b},
                                    oodle=None)
    new_data_stored = plan['appended'][0][1]
    expected_new_raw = bytearray(old_raw[:1024])
    expected_new_raw.extend(b'\x00' * (block - len(expected_new_raw)))
    expected_new_raw.extend(new_b)
    expected_new_raw[0:100] = new_a
    expected_new = bytes(expected_new_raw)
    assert len(expected_new) == block + 600
    assert new_data_stored == suite_gen4b.ChunkBlocks.encode_blocks(expected_new, block)
    res = suite_legacy.replace_legacy(root, index, {'nhl/ui/a.bin': new_a, 'nhl/ui/b.bin': new_b},
                                      backups_dir=str(_backups(tmp_path / 'rs')),
                                      oodle=None, **_wk())
    assert res['noop'] is False
    fresh = _index(root)
    assert suite_legacy.read_legacy(root, fresh, 'nhl/ui/a.bin', oodle=None) == new_a
    assert suite_legacy.read_legacy(root, fresh, 'nhl/ui/b.bin', oodle=None) == new_b
    assert suite_legacy.read_legacy(root, fresh, 'nhl/ui/u.bin', oodle=None) == old_raw[100:200]
    got_b = suite_legacy.find_index(root, fresh, 'nhl/ui/b.bin', oodle=None)
    assert got_b['rec']['raw_offset'] == block and got_b['rec']['raw_size'] == 600
    assert suite_legacy.marker_bytes(DATA_G, len(expected_new)) in got_b['raw']


# --- find_index skip logic / OodleMissing / ordering / cap / cancel ---------------------------------------------------
def test_legacy_find_index_skips_oodle_and_damaged_and_raises_correctly(tmp_path):
    codec = fake_gen4b.FakeOodle()
    raw = b'payload inside'
    data_stored = _stored(raw, 262144)
    rec = _record('nhl/ui/file.gfx', DATA_G, 0, len(raw), 0, 0)
    idx_raw = _index_raw([rec])
    idx_stored = _stored(idx_raw, 262144)
    damaged_candidate = fake_gen4b.corrupt_res_location()
    oodle_candidate = fake_gen4b.oodle_block(b'not the index' * 8, codec)
    assert oodle_candidate[4] == 17
    parts = [damaged_candidate, oodle_candidate, idx_stored, data_stored]
    root = _game_root(tmp_path, 'root', parts,
                      [(C1_G, 0), (C2_G, 1), (IDX_G, 2), (DATA_G, 3)])
    index = _index(root)
    res = suite_legacy.find_index(root, index, 'nhl/ui/file.gfx', oodle=None)
    assert res['chunk_guid'] == IDX_G
    assert res['skipped'] == {'oodle': 1, 'damaged': 1}
    # Not found with an Oodle-skipped candidate -> OodleMissing (not legacy_missing)
    with pytest.raises(OodleMissing) as err:
        suite_legacy.find_index(root, index, 'nhl/ui/unknown.gfx', oodle=None)
    assert str(err.value) == OODLE_MISSING_MESSAGE and err.value.code == 'oodle'
    # With the fake codec the type-17 candidate decodes (no records), no Oodle skip -> legacy_missing
    with pytest.raises(SuiteError) as err:
        suite_legacy.find_index(root, index, 'nhl/ui/unknown.gfx', oodle=codec)
    assert err.value.code == 'legacy_missing' and not isinstance(err.value, OodleMissing)

    # A stored index whose data chunk is type-17: find_index works, read_legacy raises OodleMissing
    oodle_data = fake_gen4b.oodle_block(raw, codec)
    root2 = _game_root(tmp_path, 'root2', [idx_stored, oodle_data], [(IDX_G, 0), (DATA_G, 1)])
    index2 = _index(root2)
    found = suite_legacy.find_index(root2, index2, 'nhl/ui/file.gfx', oodle=None)
    assert found['chunk_guid'] == IDX_G
    with pytest.raises(OodleMissing) as err:
        suite_legacy.read_legacy(root2, index2, 'nhl/ui/file.gfx', oodle=None)
    assert str(err.value) == OODLE_MISSING_MESSAGE
    assert suite_legacy.read_legacy(root2, index2, 'nhl/ui/file.gfx', oodle=codec) == raw


def test_legacy_find_index_globals_first_cap_cancel_progress_and_damaged_index(tmp_path):
    # globals.toc first: layout.toc has a compressed candidate, globals.toc has the real stored index
    codec = fake_gen4b.FakeOodle()
    raw = b'globals first data'
    data_stored = _stored(raw, 262144)
    rec = _record('nhl/ui/file.gfx', DATA_G, 0, len(raw), 0, 0)
    idx_raw = _index_raw([rec])
    idx_stored = _stored(idx_raw, 262144)
    oodle_candidate = fake_gen4b.oodle_block(b'noise' * 30, codec)
    root = _game_root(tmp_path, 'globals', [oodle_candidate, idx_stored, data_stored],
                      [(C2_G, 0), (IDX_G, 1), (DATA_G, 2)])
    folder = root / 'game' / 'Data' / 'Gen4b' / 'superbundlelayout' / 'nhl_installpackage_01'
    # globals.toc references the stored index at its CAS offset (after oodle_candidate)
    globals_toc = fake_gen4b.toc_bytes(chunks=[
        {'guid': IDX_G, 'patch': 0, 'catalog': 1, 'cas': 0,
         'offset': len(oodle_candidate), 'size': len(idx_stored)}])
    (folder / 'globals.toc').write_bytes(globals_toc)
    index = suite_legacy._index if hasattr(suite_legacy, '_index') else _index(root)
    index = _index(root)
    res = suite_legacy.find_index(root, index, 'nhl/ui/file.gfx', oodle=None)
    assert res['toc'].endswith('globals.toc')
    assert res['skipped'] == {'oodle': 0, 'damaged': 0}
    assert res['chunk_guid'] == IDX_G

    # candidate cap: first decodable chunk has no records, second has the real index
    raw_non = b'\x00' * 16
    root2 = _game_root(tmp_path, 'cap', [raw_non, idx_stored, data_stored],
                       [(C1_G, 0), (IDX_G, 1), (DATA_G, 2)])
    index2 = _index(root2)
    monkeypatch_cap = suite_legacy.MAX_CANDIDATES
    suite_legacy.MAX_CANDIDATES = 1
    try:
        with pytest.raises(SuiteError) as err:
            suite_legacy.find_index(root2, index2, 'nhl/ui/file.gfx', oodle=None)
        assert err.value.code == 'legacy_missing'
    finally:
        suite_legacy.MAX_CANDIDATES = monkeypatch_cap

    # progress and cancel
    events = []
    suite_legacy.find_index(root2, index2, 'nhl/ui/file.gfx', oodle=None,
                            progress=lambda text, done, total: events.append((text, done, total)))
    assert events and events[-1][1] == events[-1][2]
    calls = {'n': 0}

    def cancel_after_one():
        calls['n'] += 1
        return calls['n'] >= 2

    with pytest.raises(Cancelled) as err:
        suite_legacy.find_index(root2, index2, 'nhl/ui/file.gfx', oodle=None, cancelled=cancel_after_one)
    assert str(err.value) == 'Cancelled. Nothing was changed.'

    # Damaged index: name NUL present in a decoded chunk but no valid records -> legacy_index message
    bad_raw = b'xx' + b'nhl/ui/gone.gfx\x00' + b'\x00' * 40
    root3 = _game_root(tmp_path, 'damaged', [bad_raw], [(IDX_G, 0)])
    index3 = _index(root3)
    with pytest.raises(SuiteError) as err:
        suite_legacy.find_index(root3, index3, 'nhl/ui/gone.gfx', oodle=None)
    assert str(err.value) == "The game's legacy file index is damaged; nothing was changed."
    assert err.value.code == 'legacy_index'


# --- M3 legacy cache bounds ------------------------------------------------------------------------------------------
def test_legacy_cache_m3_bomb_corrupt_wrongkey_overcap_deleted(tmp_path, monkeypatch):
    info = _simple(tmp_path, name='root', raw=b'CACHE TEST DATA')
    root = info['root']
    index = _index(root)
    cache_dir = tmp_path / 'cache'
    key = suite_gen4b.index_key(root)
    path = cache_dir / (key + '.json.gz')

    res = suite_legacy.find_index(root, index, info['file_name'], oodle=None, cache_dir=str(cache_dir))
    assert res['chunk_guid'] == IDX_G
    assert path.is_file()
    loaded = suite_common.read_cache_json(str(path), key=key, schema=1,
                                          validate=suite_legacy._validate_legacy_cache)
    assert loaded is not None and 'nhl/ui/file.gfx' in loaded['entries']
    # Cache hit path still returns the rec/raw
    res_hit = suite_legacy.find_index(root, index, info['file_name'], oodle=None, cache_dir=str(cache_dir))
    assert res_hit.get('cached') is True and res_hit['rec']['guid'] == DATA_G
    assert res_hit['raw'] == info['idx_raw']

    # 1) gzip bomb whose decompressed JSON exceeds a small CACHE_JSON_CAP (bounded inflate, never json.load)
    monkeypatch.setattr(suite_common, 'CACHE_JSON_CAP', 2048)
    bomb = b'{"schema":1,"key":"' + key.encode('ascii') + b'","entries":{"pad":"' + b'A' * 200000 + b'"}}'
    fake_gen4b.gzip_bomb(str(path), bomb)
    orig_loads = suite_common.json.loads

    def no_unbounded(*a, **k):
        raise AssertionError('json.loads must not be called on the gzip bomb')
    monkeypatch.setattr(suite_common.json, 'loads', no_unbounded)
    res = suite_legacy.find_index(root, index, info['file_name'], oodle=None, cache_dir=str(cache_dir))
    assert res['chunk_guid'] == IDX_G
    monkeypatch.setattr(suite_common.json, 'loads', orig_loads)
    monkeypatch.setattr(suite_common, 'CACHE_JSON_CAP', 256 * 1024 * 1024)
    assert suite_common.read_cache_json(str(path), key=key, schema=1,
                                        validate=suite_legacy._validate_legacy_cache) is not None

    # 2) corrupt gzip
    path.write_bytes(b'not gzip at all')
    res = suite_legacy.find_index(root, index, info['file_name'], oodle=None, cache_dir=str(cache_dir))
    assert res['chunk_guid'] == IDX_G

    # 3) wrong schema, wrong key
    fake_gen4b.gzip_json(str(path), {'schema': 2, 'key': key, 'entries': {}})
    assert suite_legacy.find_index(root, index, info['file_name'], oodle=None,
                                   cache_dir=str(cache_dir))['chunk_guid'] == IDX_G
    fake_gen4b.gzip_json(str(path), {'schema': 1, 'key': 'wrong', 'entries': {}})
    assert suite_legacy.find_index(root, index, info['file_name'], oodle=None,
                                   cache_dir=str(cache_dir))['chunk_guid'] == IDX_G

    # 4) over LEGACY_CACHE_ENTRY_CAP -> deleted and lookup succeeds
    fake_gen4b.gzip_json(str(path), {'schema': 1, 'key': key, 'entries': {'a': {}, 'b': {}}})
    monkeypatch.setattr(suite_common, 'LEGACY_CACHE_ENTRY_CAP', 1)
    res = suite_legacy.find_index(root, index, info['file_name'], oodle=None, cache_dir=str(cache_dir))
    assert res['chunk_guid'] == IDX_G
    monkeypatch.setattr(suite_common, 'LEGACY_CACHE_ENTRY_CAP', 50_000)
    assert suite_common.read_cache_json(str(path), key=key, schema=1,
                                        validate=suite_legacy._validate_legacy_cache) is not None


# --- planner purity / wrapper / M5 fresh readback / rollback ---------------------------------------------------------
def test_legacy_plan_pure_replace_m5_fresh_readback_and_rollback(tmp_path, monkeypatch):
    info = _simple(tmp_path, name='root', raw=b'STOCK LEGACY', file_name='nhl/ui/file.gfx')
    root = info['root']
    index = _index(root)
    backups = _backups(tmp_path)
    new_bytes = b'HELLO LEGACY'
    # pure planner writes nothing
    before = {}
    for top, _d, names in os.walk(root):
        for n in names:
            p = os.path.join(top, n)
            before[p] = pathlib.Path(p).read_bytes()
    plan = suite_legacy.plan_legacy(root, index, {info['file_name']: new_bytes}, oodle=None)
    after = {}
    for top, _d, names in os.walk(root):
        for n in names:
            p = os.path.join(top, n)
            after[p] = pathlib.Path(p).read_bytes()
    assert before == after and not backups.exists()
    assert plan['changed'] is True
    for key in ('items', 'appends', 'appended', 'toc_writes', 'toc_before', 'toc_bytes',
                'after_state', 'readback', 'changed'):
        assert key in plan
    assert set(plan['toc_writes']) == {DATA_TOC_REL}
    assert plan['after_state']['toc_written'] == [DATA_TOC_REL]
    assert [t['rel'] for t in plan['after_state']['toc_after']] == [PATCH_TOC_REL, DATA_TOC_REL]
    assert plan['toc_before'][DATA_TOC_REL] == hashlib.sha256(before[str(
        root / 'game' / 'Data' / 'Gen4b' / 'superbundlelayout' / 'nhl_installpackage_01' /
        'layout.toc')]).hexdigest()

    # execute through the thin wrapper
    res = suite_legacy.replace_legacy(root, index, {info['file_name']: new_bytes},
                                      backups_dir=str(backups), oodle=None, **_wk())
    assert res['noop'] is False and res['changed'] >= 1
    fresh_tocs = {}
    for rel, path in suite_gen4b.list_tocs(str(root)):
        fresh_tocs[rel] = suite_gen4b.TocFile.load(pathlib.Path(path).read_bytes(), path)
    # M5: read_legacy with fresh TOCs resolves the new index/data locations by GUID
    assert suite_legacy.read_legacy(root, index, info['file_name'], oodle=None,
                                    fresh_tocs=fresh_tocs) == new_bytes
    assert suite_legacy.read_legacy(root, index, info['file_name'], oodle=None) == new_bytes

    # Fresh readback failure rolls back
    info2 = _simple(tmp_path, name='root2', raw=b'ROLLBACK OLD', file_name='nhl/ui/rb.gfx')
    root2 = info2['root']
    idx2 = _index(root2)
    backups2 = _backups(tmp_path / 'r2')
    orig_append = suite_engine.append_cas

    def fail_after(path, data):
        orig_append(path, data)
        raise RuntimeError('injected legacy append failure')

    monkeypatch.setattr(suite_engine, 'append_cas', fail_after)
    toc_path = root2 / 'game' / 'Data' / 'Gen4b' / 'superbundlelayout' / 'nhl_installpackage_01' / 'layout.toc'
    cas_path = root2 / 'game' / 'Data' / 'Gen4b' / 'superbundlelayout' / 'nhl_installpackage_01' / 'cas_00.cas'
    toc_before = toc_path.read_bytes()
    cas_before = cas_path.read_bytes()
    with pytest.raises(SuiteError) as err:
        suite_legacy.replace_legacy(root2, idx2, {'nhl/ui/rb.gfx': b'ROLLBACK NEW'}, backups_dir=str(backups2),
                                    oodle=None, **_wk())
    assert str(err.value).endswith('The stock files were put back.')
    assert toc_path.read_bytes() == toc_before and cas_path.read_bytes() == cas_before
    folder = next(backups2.iterdir())
    assert (folder / 'restored.txt').is_file() and not (folder / 'pending.txt').exists()
    assert suite_engine.read_undo(root2, str(backups2))['entries'] == []
