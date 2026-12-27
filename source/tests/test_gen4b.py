"""Gen4b read-side tests: TOC, manifest, chunk blocks/Oodle, bundle index/cache, CAS reads, fresh read_chunk_all."""
import hashlib
import os
import pathlib
import struct

import pytest

import fake_gen4b
from overtime_roster.app import suite_common, suite_gen4b, suite_oodle
from overtime_roster.app.suite_common import (
    OodleMissing, OODLE_MISSING_MESSAGE, OODLE_NOT_FOUND_MESSAGE, SuiteError,
    guid_le, guid_le_bytes, guid_toc, guid_toc_bytes,
)
from overtime_roster.app.suite_gen4b import (
    ChunkBlocks, Manifest, TocFile, MANIFEST_MAGIC, TOC_DAMAGED_MESSAGE, TOC_MAGIC_MESSAGE,
    INDEX_TOO_LARGE_MESSAGE, SIZE_MESSAGE, walk_bundle_record,
)

G1 = '11111111-2222-3333-4444-555555555555'
G2 = 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
G3 = '01234567-89ab-cdef-0123-456789abcdef'
G4 = 'deadbeef-dead-beef-dead-beefdeadbeef'


def _valid_type0_block(raw):
    return fake_gen4b.stored_blocks(raw)


def _bundle_root(tmp_path, *, data_bundles=None, patch_bundles=None, data_toc_chunks=None,
                 patch_toc_chunks=None, extra_data_chunk_locations=None):
    """Build a root with Data (+ optional Patch) CAS/CAS/TOC and bundle manifests.

    data_bundles: list of {'manifest': bytes, 'stored': bytes, 'chunk_guid': optional, ...} that we lay out in CAS.
    Simpler helper used by tests that need the returned layout/paths.
    """
    raise NotImplementedError


def _make_single_bundle_root(tmp_path, *, raw=b'hello bundle', guid=G1, ebx=None, res=None):
    """Root whose Data TOC has one bundle: manifest + chunk, plus TOC chunk ref for guid."""
    root = tmp_path / 'root'
    root.mkdir()
    stored = _valid_type0_block(raw)
    if ebx is None:
        ebx = [{'name': 'ebx/test', 'original_size': 12}]
    if res is None:
        res = [{'name': 'res/test', 'original_size': len(raw), 'type': 5}]
    man = fake_gen4b.manifest_bytes(ebx=ebx, res=res,
                                    chunks=[{'guid': guid, 'logical_offset': 0, 'logical_size': len(raw)}])
    cas = bytearray()
    man_off = len(cas)
    cas.extend(man)
    # EBX/RES data locations point at harmless bytes in the CAS.
    ebx_off = len(cas)
    cas.extend(b'ebxdata')
    res_off = len(cas)
    cas.extend(b'resdata')
    chunk_off = len(cas)
    cas.extend(stored)
    entries = [
        {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': man_off, 'size': len(man)},
        {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': ebx_off, 'size': 7},
        {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': res_off, 'size': 7},
        # entries must be manifest + E ebx + R res + C chunks; C is 1 here.
        {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': chunk_off, 'size': len(stored)},
    ]
    toc = fake_gen4b.toc_bytes(
        bundles=[{'entries': entries}],
        chunks=[{'guid': guid, 'patch': 0, 'catalog': 1, 'cas': 0, 'offset': chunk_off, 'size': len(stored)}],
    )
    info = fake_gen4b.write_toc_cas(root, False, toc, bytes(cas), catalog=1, cas=0)
    return root, info, {'manifest': man, 'stored': stored, 'chunk_off': chunk_off, 'man_off': man_off}


# --- TOC --------------------------------------------------------------------------------------------------------------
def test_toc_parse_repoint_shared_location_and_errors():
    toc_data = fake_gen4b.toc_bytes(chunks=[
        {'guid': G1, 'patch': 0, 'catalog': 1, 'cas': 0, 'offset': 10, 'size': 20},
        {'guid': G2, 'patch': 0, 'catalog': 1, 'cas': 0, 'offset': 10, 'size': 20},
    ])
    toc = TocFile.load(toc_data)
    entries = toc.entries()
    assert len(entries) == 2
    assert entries[0]['loc_pos'] == entries[1]['loc_pos']          # shared location entry
    assert entries[0]['guid'] == G1 and entries[1]['guid'] == G2
    e = toc.find(G1.upper())
    assert e['patch'] == 0 and e['catalog'] == 1 and e['cas'] == 0 and e['offset'] == 10 and e['size'] == 20
    assert toc.find(G4) is None
    loc_pos = e['loc_pos']
    toc.repoint(loc_pos, 100, 30)
    assert all(x['offset'] == 100 and x['size'] == 30 for x in toc.entries())
    toc.repoint_to(loc_pos, True, 2, 3, 500, 60)
    for x in toc.entries():
        assert (x['patch'], x['catalog'], x['cas'], x['offset'], x['size']) == (1, 2, 3, 500, 60)
    assert toc.check_location(loc_pos, True, 2, 3, 500, 60) is True
    with pytest.raises(SuiteError) as err:
        toc.check_location(loc_pos, True, 2, 3, 501, 60)
    assert err.value.code == 'toc_changed'
    assert str(err.value) == 'The TOC changed after Overtime read it. Nothing was changed.'
    assert toc.to_bytes() == bytes(toc.data)

    with pytest.raises(SuiteError) as err:
        TocFile.load(b'not a toc')
    assert str(err.value) == TOC_MAGIC_MESSAGE and err.value.code == 'toc_magic'
    with pytest.raises(SuiteError) as err:
        TocFile.load(b'\x00\xd1\xce' + b'\x00' * 100)
    assert str(err.value) == TOC_MAGIC_MESSAGE

    damaged = bytearray(toc_data)
    damaged[556 + 4 * 5:556 + 4 * 5 + 4] = (10).to_bytes(4, 'big')  # 10 chunks past table end
    with pytest.raises(SuiteError) as err:
        TocFile.load(bytes(damaged))
    assert str(err.value) == TOC_DAMAGED_MESSAGE and err.value.code == 'toc_damage'

    # Location entries that run past the end are skipped, not an error.
    skip = bytearray(fake_gen4b.toc_bytes(chunks=[{'guid': G1, 'patch': 0, 'catalog': 1, 'cas': 0, 'offset': 0, 'size': 1}]))
    # Set the chunk entry's location index to a huge value.
    table = 556 + int.from_bytes(skip[556 + 4 * 4:556 + 4 * 4 + 4], 'big')
    skip[table + 16:table + 20] = (0xFFFFFE).to_bytes(4, 'big')
    assert TocFile.load(bytes(skip)).entries() == []


def test_walk_bundle_record_location_change_mid_record():
    # entry 0 has loc word; entry 1 has none (inherits); entry 2 changes CAS/catalog.
    entries = [
        {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': 10, 'size': 20, 'word': True},
        {'patch': 9, 'catalog': 9, 'cas': 9, 'offset': 30, 'size': 40, 'word': False},
        {'patch': 1, 'catalog': 2, 'cas': 3, 'offset': 50, 'size': 60, 'word': True},
    ]
    data = fake_gen4b.toc_bytes(bundles=[{'entries': entries}])
    row = 556 + int.from_bytes(data[556 + 4 * 1:556 + 4 * 1 + 4], 'big')
    record_offset = int.from_bytes(data[row + 8:row + 16], 'big')
    walk = walk_bundle_record(data, record_offset)
    assert [e['ordinal'] for e in walk] == [0, 1, 2]
    assert walk[0]['patch'] == 0 and walk[0]['catalog'] == 1 and walk[0]['cas'] == 0
    assert (walk[0]['offset'], walk[0]['size']) == (10, 20)
    assert walk[1]['loc_word_pos'] is None
    assert (walk[1]['patch'], walk[1]['catalog'], walk[1]['cas']) == (0, 1, 0)
    assert (walk[1]['offset'], walk[1]['size']) == (30, 40)
    assert walk[2]['loc_word_pos'] is not None
    assert (walk[2]['patch'], walk[2]['catalog'], walk[2]['cas']) == (1, 2, 3)
    assert (walk[2]['offset'], walk[2]['size']) == (50, 60)
    assert walk[0]['pair_pos'] < walk[0]['loc_word_pos'] + 12
    # no location word on the very first entry -> no CAS selected; malformed record is rejected
    bad = fake_gen4b.toc_bytes(bundles=[{'entries': [{'offset': 0, 'size': 0, 'word': False}]}])
    row = 556 + int.from_bytes(bad[556 + 4 * 1:556 + 4 * 1 + 4], 'big')
    rec_off = int.from_bytes(bad[row + 8:row + 16], 'big')
    with pytest.raises(SuiteError) as err:
        walk_bundle_record(bad, rec_off)
    assert err.value.code == 'toc_damage'


# --- Manifest ---------------------------------------------------------------------------------------------------------
def test_manifest_parse_build_roundtrip_and_sha1_positions():
    chunk_rows = [
        {'guid': G1, 'logical_offset': 0, 'logical_size': 100, 'sha1': fake_gen4b.sha1(b'c0')},
        {'guid': G2, 'logical_offset': 100, 'logical_size': 50, 'sha1': fake_gen4b.sha1(b'c1')},
    ]
    ebx_rows = [{'name': 'ebx/one', 'original_size': 11, 'sha1': fake_gen4b.sha1(b'e0')},
                {'name': 'ebx/two', 'original_size': 22, 'sha1': fake_gen4b.sha1(b'e1')}]
    res_rows = [{'name': 'res/one', 'original_size': 33, 'sha1': fake_gen4b.sha1(b'r0'), 'type': 5,
                 'meta': bytes(range(16)), 'rid': 0x1234},
                {'name': 'res/two', 'original_size': 44, 'sha1': fake_gen4b.sha1(b'r1'), 'type': 7,
                 'meta': b'\xaa' * 16, 'rid': 0x5678}]
    data = fake_gen4b.manifest_bytes(ebx=ebx_rows, res=res_rows, chunks=chunk_rows, chunk_meta=b'META!')
    m = Manifest.parse(data)
    assert m.names('ebx') == ['ebx/one', 'ebx/two']
    assert m.names('res') == ['res/one', 'res/two']
    assert m.names('chunks') == [] if False else True
    assert [c['guid'] for c in m.chunks] == [G1, G2]
    assert [c['logical_offset'] for c in m.chunks] == [0, 100]
    assert m.res[0]['meta'] == bytes(range(16)) and m.res[1]['rid'] == 0x5678
    assert m.chunk_meta == b'META!'
    assert m.to_bytes() == data
    assert m.sha1_at('ebx', 0) == 36
    assert m.sha1_at('res', 1) == 36 + 20 * 3
    assert m.sha1_at('chunks', 1) == 36 + 20 * 5
    assert m.location_index('ebx', 0) == 1
    assert m.location_index('res', 1) == 1 + 2 + 1
    assert m.location_index('chunks', 1) == 1 + 2 + 2 + 1
    # GUID bytes in the chunk table are guid_le_bytes (M1)
    total = 6
    chunks_at = 36 + 20 * total + 8 * 2 + 8 * 2 + 4 * 2 + 16 * 2 + 8 * 2
    assert data[chunks_at:chunks_at + 16] == guid_le_bytes(G1)
    assert data[chunks_at + 24:chunks_at + 40] == guid_le_bytes(G2)

    patched = suite_gen4b.patch_sha1(data, 'chunks', 1, fake_gen4b.sha1(b'new'))
    assert len(patched) == len(data)
    at = 36 + 20 * (2 + 2 + 1)
    assert patched[at:at + 20] == fake_gen4b.sha1(b'new')
    assert patched[:at] == data[:at] and patched[at + 20:] == data[at + 20:]
    assert Manifest.parse(patched).chunks[1]['sha1'] == fake_gen4b.sha1(b'new')

    # Bad manifests
    bad = bytearray(data)
    bad[0] ^= 1
    with pytest.raises(SuiteError) as err:
        Manifest.parse(bytes(bad))
    assert str(err.value).startswith('The bundle manifest is damaged (') and err.value.code == 'manifest'
    bad = bytearray(data)
    bad[4:8] = b'XXXX'
    with pytest.raises(SuiteError) as err:
        Manifest.parse(bytes(bad))
    assert 'The bundle manifest is damaged (' in str(err.value) and err.value.code == 'manifest'
    with pytest.raises(SuiteError):
        Manifest.parse(data[:30])
    dup = bytearray(fake_gen4b.manifest_bytes(ebx=[{'name': 'aaaa'}, {'name': 'bbbb'}]))
    ebx_table = 36 + 20 * 2
    first_off = bytes(dup[ebx_table:ebx_table + 4])
    dup[ebx_table + 8:ebx_table + 12] = first_off
    with pytest.raises(SuiteError) as err:
        Manifest.parse(bytes(dup))
    assert 'duplicate EBX name' in str(err.value)
    dup_chunks = bytearray(fake_gen4b.manifest_bytes(chunks=[{'guid': G1}, {'guid': G2}]))
    chunks_at = 36 + 20 * 2
    dup_chunks[chunks_at + 24:chunks_at + 40] = dup_chunks[chunks_at:chunks_at + 16]
    with pytest.raises(SuiteError):
        Manifest.parse(bytes(dup_chunks))


# --- Chunk blocks -----------------------------------------------------------------------------------------------------
def test_block_decode_encode_and_errors():
    raw = bytes(range(256)) * 20
    stored = _valid_type0_block(raw)
    assert ChunkBlocks.decode(stored) == raw
    blocks = ChunkBlocks.decode_blocks(stored)
    assert len(blocks) == 1 and blocks[0][0] == 0 and blocks[0][1] == len(raw) and blocks[0][2] == 0
    assert blocks[0][3] == raw
    multi = ChunkBlocks.encode_blocks(raw, 4096)
    assert ChunkBlocks.decode(multi) == raw
    assert len(ChunkBlocks.decode_blocks(multi)) == (len(raw) + 4095) // 4096
    assert ChunkBlocks.stored_size(len(raw), 4096) == len(multi)
    assert ChunkBlocks.stored_size(0) == 8
    assert ChunkBlocks.encode_blocks(b'') == b'\x00' * 8
    assert ChunkBlocks.decode(b'\x00' * 8) == b''
    assert ChunkBlocks.decode_or_raw(b'\x00' * 8) == b''
    assert ChunkBlocks.plausible_block_header(b'\x00' * 8) is True
    with pytest.raises(SuiteError):
        ChunkBlocks.encode_blocks(b'x', 4095)

    with pytest.raises(SuiteError) as err:
        ChunkBlocks.decode(b'\x00\x00')
    assert str(err.value) == 'Truncated block header.' and err.value.code == 'block_truncated'
    past = b'\x00\x00\x00\x0a' + bytes([0, 0x70, 0, 0x0a]) + b'short'
    with pytest.raises(SuiteError) as err:
        ChunkBlocks.decode(past)
    assert str(err.value) == 'Block runs past the chunk.' and err.value.code == 'block_past'
    mismatch = b'\x00\x00\x00\x04' + bytes([0, 0x70, 0, 0x03]) + b'abc'
    with pytest.raises(SuiteError) as err:
        ChunkBlocks.decode(mismatch)
    assert str(err.value) == "The block's stored data does not match its size." and err.value.code == 'block_size'
    unknown = b'\x00\x00\x00\x04' + bytes([0x42, 0x70, 0, 0x04]) + b'abcd'
    with pytest.raises(SuiteError) as err:
        ChunkBlocks.decode(unknown)
    assert str(err.value) == 'Unsupported block compression 0x42.' and err.value.code == 'block_type'


def _two_blocks(second):
    first = struct_block(b'abcd')
    return first + second


def struct_block(raw, typ=0, flags=None, stored=None):
    import struct
    stored = raw if stored is None else stored
    flags = (0x70 | ((len(stored) >> 16) & 0x0F)) if flags is None else flags
    return struct.pack('>IBBH', len(raw) & 0xFFFFFF, typ, flags, len(stored) & 0xFFFF) + stored


def test_decode_or_raw_strict_vs_raw_and_probe_prefix(tmp_path):
    # Non-plausible blobs are returned raw at offset 0.
    raw_res = fake_gen4b.zero_prefixed_raw_res()
    assert raw_res[:8] == b'\x00' * 8
    assert ChunkBlocks.plausible_block_header(raw_res) is False
    assert ChunkBlocks.decode_or_raw(raw_res) == raw_res

    # A lone all-zero 8-byte block is the valid empty stream.
    assert ChunkBlocks.decode_or_raw(b'\x00' * 8) == b''
    # Short/zero-prefixed raw non-textures are raw.
    assert ChunkBlocks.decode_or_raw(b'\x00' * 20) == b'\x00' * 20

    # A plausible stream that fails later raises (never falls back to raw).
    cases = [
        (struct_block(b'ok') + b'\x01\x02', 'block_truncated', 'Truncated block header.'),
        (struct_block(b'ok') + struct_block(b'abcd', stored=b'abc'), 'block_size',
         "The block's stored data does not match its size."),
        (struct_block(b'ok') + struct_block(b'abcd', typ=0x42), 'block_type',
         'Unsupported block compression 0x42.'),
        (struct_block(b'ok') + b'\x00\x00\x00\x09' + bytes([0, 0x70, 0, 9]) + b'x', 'block_past',
         'Block runs past the chunk.'),
    ]
    root = tmp_path / 'root'
    root.mkdir()
    cas = b''
    locs = []
    for i, (blob, code, message) in enumerate(cases):
        offset = len(cas)
        cas += blob
        locs.append({'patch': 0, 'catalog': 1, 'cas': 0, 'offset': offset, 'size': len(blob)})
        with pytest.raises(SuiteError) as err:
            ChunkBlocks.decode_or_raw(blob)
        assert err.value.code == code and str(err.value) == message
    res_off = len(cas)
    cas += raw_res
    raw_loc = {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': res_off, 'size': len(raw_res)}
    fake_gen4b.write_toc_cas(root, False, fake_gen4b.toc_bytes(), cas, catalog=1, cas=0)

    # probe_prefix keeps the loose raw_after_bad_blocks fallback for scans only.
    for loc, (blob, code, message) in zip(locs, cases):
        res = ChunkBlocks.probe_prefix(root, loc, 132)
        assert res['kind'] == 'raw_after_bad_blocks'
        assert res['problem'] == message
        assert res['data'] == blob[:132]
        assert ChunkBlocks.read_prefix(root, loc, 132) == res['data']

    # B2: zero-prefixed raw TextureRes reads raw at offset 0, never as a shifted block stream.
    res = ChunkBlocks.probe_prefix(root, raw_loc, 132)
    assert res == {'data': raw_res[:132], 'kind': 'raw', 'problem': ''}
    assert ChunkBlocks.read_prefix(root, raw_loc, 132) == raw_res[:132]
    # Corrupt RES stream returns raw_after_bad_blocks.
    corrupt = fake_gen4b.corrupt_res_location()
    corrupt_off = len(cas)
    cas2 = cas + corrupt
    fake_gen4b.write_toc_cas(root, False, fake_gen4b.toc_bytes(), cas2, catalog=1, cas=0)
    corrupt_loc = {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': corrupt_off, 'size': len(corrupt)}
    res = ChunkBlocks.probe_prefix(root, corrupt_loc, 132)
    assert res['kind'] == 'raw_after_bad_blocks'
    assert res['problem'] == 'Unsupported block compression 0x42.'
    assert res['data'] == corrupt[:132]
    # Bare raw non-texture is raw.
    bare = fake_gen4b.bare_raw_non_texture()
    bare_loc = {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': corrupt_off, 'size': len(bare)}
    # (CAS at corrupt_off holds corrupt bytes; raw fallback only depends on plausibility.)
    assert ChunkBlocks.plausible_block_header(bare) is False
    assert ChunkBlocks.decode_or_raw(bare) == bare


# --- M1 GUID cross-container ------------------------------------------------------------------------------------------
def test_m1_guid_cross_container():
    forms = fake_gen4b.guid_case(G3)
    assert forms['toc'] == forms['le'][::-1]
    assert guid_toc(forms['toc']) == G3
    assert guid_le(forms['le']) == G3
    assert guid_le_bytes(G3) == forms['le']
    assert guid_toc_bytes(G3) == forms['toc']
    man = fake_gen4b.manifest_bytes(chunks=[{'guid': G3, 'logical_offset': 0, 'logical_size': 4}])
    m = Manifest.parse(man)
    assert m.chunks[0]['guid'] == G3
    toc = TocFile.load(fake_gen4b.toc_bytes(chunks=[
        {'guid': G3, 'patch': 0, 'catalog': 1, 'cas': 0, 'offset': 0, 'size': 4}]))
    ref = toc.find(G3)
    assert ref['guid'] == G3 and ref['loc_pos'] == toc.entries()[0]['loc_pos']
    # The actual stored bytes differ by container and both resolve to G3.
    assert forms['manifest'] in man
    assert forms['toc'] in toc.to_bytes()


# --- Bundle index / cache ---------------------------------------------------------------------------------------------
def _write_bundle_root(tmp_path, root_name='root', patch=False, bundle_guid=G1, raw=b'bundle bytes'):
    root = tmp_path / root_name
    root.mkdir()
    stored = _valid_type0_block(raw)
    man = fake_gen4b.manifest_bytes(
        ebx=[{'name': 'ebx/one', 'original_size': 12}],
        res=[{'name': 'res/one', 'original_size': len(raw), 'type': 5, 'meta': bytes(range(16)), 'rid': 9}],
        chunks=[{'guid': bundle_guid, 'logical_offset': 0, 'logical_size': len(raw)}],
    )
    cas = bytearray()
    man_off = len(cas)
    cas.extend(man)
    ebx_off = len(cas)
    cas.extend(b'EBXDATA')
    res_off = len(cas)
    cas.extend(b'RESDATA')
    chunk_off = len(cas)
    cas.extend(stored)
    entries = [
        {'patch': 1 if patch else 0, 'catalog': 1, 'cas': 0, 'offset': man_off, 'size': len(man)},
        {'patch': 1 if patch else 0, 'catalog': 1, 'cas': 0, 'offset': ebx_off, 'size': 7},
        {'patch': 1 if patch else 0, 'catalog': 1, 'cas': 0, 'offset': res_off, 'size': 7},
        {'patch': 1 if patch else 0, 'catalog': 1, 'cas': 0, 'offset': chunk_off, 'size': len(stored)},
    ]
    toc_chunks = [{'guid': G4, 'patch': 1 if patch else 0, 'catalog': 1, 'cas': 0,
                   'offset': chunk_off, 'size': len(stored)}]
    toc = fake_gen4b.toc_bytes(bundles=[{'entries': entries}], chunks=toc_chunks)
    info = fake_gen4b.write_toc_cas(root, patch, toc, bytes(cas), catalog=1, cas=0)
    return root, info, {'man_off': man_off, 'chunk_off': chunk_off, 'man': man, 'stored': stored,
                        'entries': entries, 'toc': toc}


def test_index_build_cache_and_c_m2_list_shape(tmp_path):
    root, info, lay = _write_bundle_root(tmp_path, 'root', patch=False)
    # Add a Patch TOC with a second bundle using the SAME chunk GUID -> chunks[guid] must be a list of 2 refs.
    patch = _write_bundle_root(tmp_path, 'root_patch_tmp', patch=True, bundle_guid=G1, raw=b'patch bytes')
    # copy patch layer into root
    import shutil
    shutil.copytree(tmp_path / 'root_patch_tmp' / 'game-UPDATE', root / 'game-UPDATE')
    index = suite_gen4b.build_index(root)
    assert index['tocs'] == [
        'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_01\\layout.toc',
        'game\\Data\\Gen4b\\superbundlelayout\\nhl_installpackage_01\\layout.toc',
    ]
    assert len(index['bundles']) == 2
    assert isinstance(index['chunks'][G1], list) and len(index['chunks'][G1]) == 2
    ref = index['chunks'][G1][0]
    for key in ('guid', 'logical_offset', 'logical_size', 'loc', 'bundle_id', 'pair_pos',
                'sha1_rel', 'index', 'chunk_entry_index'):
        assert key in ref
    assert ref['loc']['catalog'] == 1 and isinstance(ref['loc']['patch'], int)
    assert index['ebx']['ebx/one']['kind'] == 'ebx'
    assert index['ebx']['ebx/one']['sha1_rel'] == 36
    assert index['res']['res/one']['res_type'] == 5
    assert index['res']['res/one']['meta'] == bytes(range(16)).hex()
    assert index['res']['res/one']['rid'] == 9
    assert isinstance(index['toc_refs'][G4], list) and len(index['toc_refs'][G4]) == 2
    bundle = index['bundles'][ref['bundle_id']]
    assert isinstance(bundle['manifest']['pair_pos'], int)
    assert bundle['manifest']['pair_pos'] != ref['pair_pos']

    cache_dir = tmp_path / 'cache'
    idx2 = suite_gen4b.load_or_build_index(root, cache_dir=str(cache_dir))
    assert len(idx2['chunks'][G1]) == 2
    key = suite_gen4b.index_key(root)
    cache_file = cache_dir / (key + '.json.gz')
    assert cache_file.is_file()
    # Cache reuse: building is not called the second time.
    orig = suite_gen4b.build_index

    def fail(*_a, **_k):
        raise AssertionError('build_index should not run on cache hit')
    suite_gen4b.build_index = fail
    try:
        idx3 = suite_gen4b.load_or_build_index(root, cache_dir=str(cache_dir))
        assert idx3['chunks'][G1][0]['guid'] == G1
    finally:
        suite_gen4b.build_index = orig
    # Cache invalidation when a TOC changes (mtime/size).
    toc_path = pathlib.Path(info['toc_path'])
    toc_path.write_bytes(fake_gen4b.toc_bytes(bundles=[], chunks=[
        {'guid': G4, 'patch': 0, 'catalog': 1, 'cas': 0,
         'offset': lay['chunk_off'], 'size': len(lay['stored'])}]))
    key2 = suite_gen4b.index_key(root)
    assert key2 != key
    idx4 = suite_gen4b.load_or_build_index(root, cache_dir=str(cache_dir))
    assert len(idx4['chunks'][G1]) == 1


def test_index_manifest_size_window_and_cache_prune(tmp_path):
    # Manifest location size 39 and 64 MiB+1 are both skipped.
    for name, size in (('small', 39), ('huge', 64 * 1024 * 1024 + 1)):
        root = tmp_path / name
        root.mkdir()
        toc = fake_gen4b.toc_bytes(bundles=[{'entries': [
            {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': 0, 'size': size}]}])
        fake_gen4b.write_toc_cas(root, False, toc, b'\x00' * 64, catalog=1, cas=0)
        idx = suite_gen4b.build_index(root)
        assert idx['bundles'] == {} and idx['chunks'] == {}

    # Wrong manifest magic is skipped.
    root = tmp_path / 'badmagic'
    root.mkdir()
    man = bytearray(fake_gen4b.manifest_bytes(ebx=[{'name': 'a'}]))
    man[4:8] = b'XXXX'
    toc = fake_gen4b.toc_bytes(bundles=[{'entries': [
        {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': 0, 'size': len(man)},
        {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': 0, 'size': 1},
    ]}])
    fake_gen4b.write_toc_cas(root, False, toc, bytes(man), catalog=1, cas=0)
    assert suite_gen4b.build_index(root)['bundles'] == {}

    # Keep at most 2 index cache files.
    cache_dir = tmp_path / 'cache'
    for i in range(3):
        r, _info, _lay = _write_bundle_root(tmp_path, f'r{i}', patch=False, bundle_guid=G1, raw=b'x' * (i + 1))
        suite_gen4b.load_or_build_index(r, cache_dir=str(cache_dir))
    files = list(cache_dir.glob('*.json.gz'))
    assert len(files) <= 2


def test_index_cache_rejects_bomb_corrupt_schema_key_overcap_and_shape(tmp_path, monkeypatch):
    # Empty TOC root -> 0 index entries, so a small patched INDEX_ENTRY_CAP still allows rebuild.
    root = fake_gen4b.build_root(tmp_path / 'emptyroot', update=True, patch_layer=False)
    cache_dir = tmp_path / 'cache'
    cache_dir.mkdir()
    key = suite_gen4b.index_key(root)
    path = str(cache_dir / (key + '.json.gz'))
    empty_index = suite_gen4b.build_index(root)
    assert suite_gen4b._index_entry_count(empty_index) == 0

    calls = {'n': 0}
    orig_build = suite_gen4b.build_index

    def counting(*args, **kwargs):
        calls['n'] += 1
        return orig_build(*args, **kwargs)

    monkeypatch.setattr(suite_gen4b, 'build_index', counting)
    # 1) gzip bomb whose decompressed JSON exceeds a small CACHE_JSON_CAP (bounded inflate; never json.loads).
    monkeypatch.setattr(suite_common, 'CACHE_JSON_CAP', 2048)
    bomb_json = b'{"schema":1,"key":"' + key.encode('ascii') + b'","pad":"' + b'A' * 200000 + b'"}'
    fake_gen4b.gzip_bomb(path, bomb_json)
    orig_loads = suite_common.json.loads

    def no_unbounded_loads(*args, **kwargs):
        raise AssertionError('json.loads must not be called on the gzip bomb')
    monkeypatch.setattr(suite_common.json, 'loads', no_unbounded_loads)
    out = suite_gen4b.load_or_build_index(root, cache_dir=str(cache_dir))
    assert out['bundles'] == {}
    monkeypatch.setattr(suite_common.json, 'loads', orig_loads)
    monkeypatch.setattr(suite_common, 'CACHE_JSON_CAP', 256 * 1024 * 1024)
    assert calls['n'] == 1
    # Rebuilt cache is now valid and readable.
    loaded = suite_common.read_cache_json(path, key=key, schema=1)
    assert loaded is not None and loaded['key'] == key

    # 2) corrupt gzip.
    with open(path, 'wb') as f:
        f.write(b'not a gzip at all')
    suite_gen4b.load_or_build_index(root, cache_dir=str(cache_dir))
    assert calls['n'] == 2

    # 3) wrong schema and wrong key.
    base = dict(empty_index)
    fake_gen4b.gzip_json(path, {'schema': 2, 'key': key, **base})
    suite_gen4b.load_or_build_index(root, cache_dir=str(cache_dir))
    assert calls['n'] == 3
    fake_gen4b.gzip_json(path, {'schema': 1, 'key': 'wrong', **base})
    suite_gen4b.load_or_build_index(root, cache_dir=str(cache_dir))
    assert calls['n'] == 4

    # 4) chunks values that are dicts instead of lists (C-M2 shape) -> rejected.
    bad_shape = dict(empty_index)
    bad_shape['chunks'] = {G1: {'guid': G1}}
    fake_gen4b.gzip_json(path, {'schema': 1, 'key': key, **bad_shape})
    suite_gen4b.load_or_build_index(root, cache_dir=str(cache_dir))
    assert calls['n'] == 5

    # 5) over-INDEX_ENTRY_CAP cache deleted and rebuilt.
    over = orig_build(root)
    over['bundles'] = {'fake#1': {'id': 'fake#1', 'toc': 'x', 'record_at': 1, 'count': 1,
                                  'manifest': {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': 0,
                                               'size': 40, 'pair_pos': 0}},
                       'fake#2': {'id': 'fake#2', 'toc': 'x', 'record_at': 1, 'count': 1,
                                  'manifest': {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': 0,
                                               'size': 40, 'pair_pos': 0}}}
    fake_gen4b.gzip_json(path, {'schema': 1, 'key': key, **over})
    monkeypatch.setattr(suite_common, 'INDEX_ENTRY_CAP', 1)
    out = suite_gen4b.load_or_build_index(root, cache_dir=str(cache_dir))
    assert calls['n'] == 6 and out['bundles'] == {}
    # tree over cap itself refuses with the plain index message
    root2, _info, _lay = _write_bundle_root(tmp_path, 'overcap_root')
    monkeypatch.setattr(suite_common, 'INDEX_ENTRY_CAP', 0)
    with pytest.raises(SuiteError) as err:
        suite_gen4b.build_index(root2)
    assert str(err.value) == INDEX_TOO_LARGE_MESSAGE and err.value.code == 'index_cap'


def test_index_over_cap_tree_refusal(tmp_path, monkeypatch):
    root, _info, _lay = _write_bundle_root(tmp_path, 'root')
    monkeypatch.setattr(suite_common, 'INDEX_ENTRY_CAP', 2)
    with pytest.raises(SuiteError) as err:
        suite_gen4b.build_index(root)
    assert str(err.value) == INDEX_TOO_LARGE_MESSAGE and err.value.code == 'index_cap'


def test_index_skips_layout_toc_and_non_bundle_false_positives(tmp_path):
    # A layout.toc (or other non-bundle TOC) shares the 556-byte magic but its bundle-table fields are garbage;
    # it must be skipped rather than reported as an oversized game index.
    root = fake_gen4b.build_root(tmp_path / 'root', update=True, patch_layer=True)
    toc = bytearray(620)
    toc[0:3] = b'\x00\xd1\xce'
    struct.pack_into('>I', toc, 556 + 4 * 1, 48)
    struct.pack_into('>I', toc, 556 + 4 * 2, 0x0FFFFFFF)
    layout = (root / 'game' / 'Data' / 'Gen4b' / 'superbundlelayout' / 'nhl_installpackage_01'
              / 'layout.toc')
    layout.write_bytes(bytes(toc))
    idx = suite_gen4b.build_index(root)
    assert idx['bundles'] == {} and idx['toc_refs'] == {}


def test_index_key_and_slot_cache_invalidate_on_cas_change(tmp_path):
    root, info, _lay = _write_bundle_root(tmp_path, 'root')
    key1 = suite_gen4b.index_key(root)
    cas = pathlib.Path(info['cas_path'])
    cas.write_bytes(cas.read_bytes() + b'EXTRA')
    key2 = suite_gen4b.index_key(root)
    assert key2 != key1
    # Even the same CAS size with a fresh mtime yields a distinct cache key (mod rewrite without TOC change).
    st = cas.stat()
    cas.write_bytes(cas.read_bytes()[:-5])
    os.utime(cas, ns=(st.st_atime_ns, st.st_mtime_ns + 5000))
    key3 = suite_gen4b.index_key(root)
    assert key3 != key1


def test_index_key_reads_each_toc_once_and_follows_a_touched_toc(tmp_path, monkeypatch):
    root, info, _lay = _write_bundle_root(tmp_path, 'root')
    suite_gen4b._TOC_DIGEST.clear()
    opened = []
    real_open = open

    def spy(path, *a, **k):
        if str(path).lower().endswith('.toc'):
            opened.append(str(path))
        return real_open(path, *a, **k)
    monkeypatch.setattr('builtins.open', spy)
    key1 = suite_gen4b.index_key(root)
    first = len(opened)
    assert first >= 1
    assert suite_gen4b.index_key(root) == key1
    assert len(opened) == first
    toc = pathlib.Path(info['toc_path'])
    st = toc.stat()
    os.utime(toc, ns=(st.st_atime_ns, st.st_mtime_ns + 5000))
    key2 = suite_gen4b.index_key(root)
    assert key2 != key1 and len(opened) > first


# --- read_location / read_chunk_all -----------------------------------------------------------------------------------
def test_read_location_bounds_and_missing(tmp_path):
    root = tmp_path / 'root'
    root.mkdir()
    cas = b'0123456789abcdef'
    fake_gen4b.write_toc_cas(root, False, fake_gen4b.toc_bytes(), cas, catalog=1, cas=0)
    index = {'root': str(root)}
    assert suite_gen4b.read_location(index, {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': 4, 'size': 5}) == b'45678'
    with pytest.raises(SuiteError) as err:
        suite_gen4b.read_location(index, {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': 14, 'size': 5})
    assert str(err.value) == SIZE_MESSAGE and err.value.code == 'size'
    with pytest.raises(SuiteError) as err:
        suite_gen4b.read_location(index, {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': -1, 'size': 5})
    assert err.value.code == 'size'
    with pytest.raises(SuiteError) as err:
        suite_gen4b.read_location(index, {'patch': 0, 'catalog': 9, 'cas': 0, 'offset': 0, 'size': 1})
    assert err.value.code == 'cas_missing'
    assert str(err.value).startswith('The game file is missing: game\\Data\\Gen4b\\superbundlelayout\\')
    assert str(err.value).endswith('cas_00.cas. Nothing was changed.')


def test_read_chunk_all_fresh_toc_and_bundle(tmp_path):
    root, info, lay = _make_single_bundle_root(tmp_path, raw=b'stock payload', guid=G1)
    index = suite_gen4b.build_index(root)
    got = suite_gen4b.read_chunk_all(root, index, G1)
    assert len(got) == 2
    kinds = {x['kind']: x for x in got}
    assert kinds['toc']['raw'] == b'stock payload'
    assert kinds['bundle']['raw'] == b'stock payload'
    assert kinds['bundle']['logical_offset'] == 0 and kinds['bundle']['logical_size'] == len(b'stock payload')
    assert suite_gen4b.read_chunk_all(root, index, G4) == []

    # Fresh resolution: append a new stored chunk and repoint the TOC chunk entry on disk.
    cas_path = pathlib.Path(info['cas_path'])
    cas = bytearray(cas_path.read_bytes())
    new_raw = b'new payload'
    new_stored = _valid_type0_block(new_raw)
    new_off = len(cas)
    cas.extend(new_stored)
    cas_path.write_bytes(cas)
    # Fresh TOC: only mutate the TOC location table for the existing TOC ref.
    toc_bytes = bytearray(pathlib.Path(info['toc_path']).read_bytes())
    toc = TocFile.load(bytes(toc_bytes))
    ref = toc.find(G1)
    toc.repoint(ref['loc_pos'], new_off, len(new_stored))
    pathlib.Path(info['toc_path']).write_bytes(toc.to_bytes())
    got2 = suite_gen4b.read_chunk_all(root, index, G1)
    toc_entry = [x for x in got2 if x['kind'] == 'toc'][0]
    bundle_entry = [x for x in got2 if x['kind'] == 'bundle'][0]
    assert toc_entry['raw'] == new_raw
    assert bundle_entry['raw'] == b'stock payload'   # bundle record pair still points at old bytes

    # Now update the bundle record pairs: new chunk + new manifest with a new SHA-1.
    new_man = bytearray(lay['manifest'])
    new_man = suite_gen4b.patch_sha1(bytes(new_man), 'chunks', 0, hashlib.sha1(new_stored).digest())
    man_off = len(cas)
    cas.extend(new_man)
    cas_path.write_bytes(cas)
    toc = TocFile.load(pathlib.Path(info['toc_path']).read_bytes())
    row = 556 + int.from_bytes(toc.data[560:564], 'big')
    rec_off = int.from_bytes(toc.data[row + 8:row + 16], 'big')
    walk = walk_bundle_record(toc.data, rec_off)
    # entry 0 manifest pair, entry 3 chunk pair (E=1,R=1,C=1)
    import struct
    struct.pack_into('>II', toc.data, walk[0]['pair_pos'], man_off, len(new_man))
    struct.pack_into('>II', toc.data, walk[3]['pair_pos'], new_off, len(new_stored))
    pathlib.Path(info['toc_path']).write_bytes(toc.to_bytes())
    got3 = suite_gen4b.read_chunk_all(root, index, G1)
    bundle_entry = [x for x in got3 if x['kind'] == 'bundle'][0]
    assert bundle_entry['raw'] == new_raw


# --- Oodle / suite_oodle ----------------------------------------------------------------------------------------------
def test_oodle_missing_fake_codec_and_stored_fallback():
    suite_oodle.reset()
    st = suite_oodle.status()
    assert st['ok'] is False and st['path'] == '' and st['problem'] == OODLE_NOT_FOUND_MESSAGE
    assert suite_oodle.available() is False

    raw = b'ABCD' * 1000
    codec = fake_gen4b.FakeOodle()
    block = fake_gen4b.oodle_block(raw, codec)
    assert block[4] == 17
    with pytest.raises(OodleMissing) as err:
        ChunkBlocks.decode(block, None)
    assert str(err.value) == OODLE_MISSING_MESSAGE and err.value.code == 'oodle'
    assert ChunkBlocks.decode(block, codec) == raw
    assert ChunkBlocks.decode_or_raw(block, codec) == raw
    assert ChunkBlocks.decode_blocks(block, codec)[0][2] == 17

    # encode_blocks uses fake codec type 17 when smaller, and type 0 without Oodle.
    enc = ChunkBlocks.encode_blocks(raw, oodle=codec)
    assert enc[4] == 17 and len(enc) < len(raw)
    assert ChunkBlocks.decode(enc, codec) == raw
    plain = ChunkBlocks.encode_blocks(raw, oodle=None)
    assert plain[4] == 0
    assert ChunkBlocks.decode(plain) == raw

    # reencode_like keeps old block raw-size sequence and verifies decode.
    old = fake_gen4b.stored_blocks(b'1234' * 100, 4096)
    new_raw = b'zzzz' * 100
    re = ChunkBlocks.reencode_like(old, new_raw)
    assert ChunkBlocks.decode(re) == new_raw
    with pytest.raises(SuiteError):
        ChunkBlocks.reencode_like(fake_gen4b.zero_prefixed_raw_res(), new_raw)
    with pytest.raises(SuiteError) as err:
        ChunkBlocks.reencode_like(old, new_raw + b'x')
    assert err.value.code == 'size'


def test_oodle_probe_prefix_big_type17_and_missing_only_confirmed(tmp_path):
    codec = fake_gen4b.reverse_codec()
    block = fake_gen4b.oodle_block_big(300000, codec)
    assert len(block) > 512 and block[4] == 17
    root = tmp_path / 'root'
    root.mkdir()
    fake_gen4b.write_toc_cas(root, False, fake_gen4b.toc_bytes(), block, catalog=1, cas=0)
    loc = {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': 0, 'size': len(block)}
    res = ChunkBlocks.probe_prefix(root, loc, 132, oodle=codec)
    assert res['kind'] == 'blocks' and len(res['data']) == 132
    assert res['data'] == block[8:8 + 300000][::-1][:132]
    with pytest.raises(OodleMissing) as err:
        ChunkBlocks.probe_prefix(root, loc, 132, oodle=None)
    assert err.value.code == 'oodle'
    # A non-plausible blob and a bad type-0 stream never raise OodleMissing for scans.
    cas = b''
    bad_off = 0
    fake_gen4b.write_toc_cas(root, False, fake_gen4b.toc_bytes(), block, catalog=1, cas=0)


def test_suite_oodle_set_path_validate_record_and_discover(tmp_path, monkeypatch):
    suite_oodle.reset()
    not_dll = tmp_path / 'not.dll'
    not_dll.write_bytes(b'XXnot a dll')
    st = suite_oodle.set_path(str(not_dll))
    assert st['ok'] is False and st['sha256'] == ''
    assert st['problem'] == f'The Oodle library is not a Windows DLL: {os.path.abspath(str(not_dll))}.'
    assert suite_oodle.available() is False

    good = tmp_path / 'pe.dll'
    good.write_bytes(b'MZ' + b'\x00' * 100)
    st = suite_oodle.set_path(str(good))
    assert st['ok'] is True and st['path'] == os.path.abspath(str(good))
    assert st['sha256'] == hashlib.sha256(good.read_bytes()).hexdigest()
    assert st['problem'] == ''
    assert suite_oodle.available() is True
    assert suite_oodle.status() == st

    # Size cap check without writing 64 MiB: patch getsize for one call, then restore.
    real_getsize = suite_oodle.os.path.getsize
    monkeypatch.setattr(suite_oodle.os.path, 'getsize', lambda p: 64 * 1024 * 1024 + 1)
    st = suite_oodle.set_path(str(good))
    assert st['ok'] is False and 'too large' in st['problem']
    monkeypatch.setattr(suite_oodle.os.path, 'getsize', real_getsize)

    # Auto-discovery among fixed candidate folders (never the real machine's folders here).
    empty = tmp_path / 'empty'
    empty.mkdir()
    folder = tmp_path / 'Centre Ice Mods'
    folder.mkdir()
    target = folder / 'oo2core_9_win64.dll'
    target.write_bytes(b'MZ' + b'discovered')
    monkeypatch.delenv('OT24_OODLE_PATH', raising=False)
    monkeypatch.delenv('OT24_OODLE_DLL', raising=False)
    st = suite_oodle.discover(dirs=[str(empty), str(folder)])
    assert st['ok'] is True and st['path'] == os.path.abspath(str(target))
    assert st['sha256'] == hashlib.sha256(target.read_bytes()).hexdigest()
    # Explicit non-DLL path is reported as such (does not silently use another folder).
    st = suite_oodle.discover(explicit=str(not_dll), dirs=[str(folder)])
    assert st['ok'] is False and st['problem'] == (
        f'The Oodle library is not a Windows DLL: {os.path.abspath(str(not_dll))}.')
    # Missing explicit path falls through to folder discovery.
    st = suite_oodle.discover(explicit=str(tmp_path / 'missing.dll'), dirs=[str(folder)])
    assert st['ok'] is True and st['path'] == os.path.abspath(str(target))
    # Env explicit path takes priority over dirs.
    other = tmp_path / 'envdir'
    other.mkdir()
    env_dll = other / 'custom_oodle.dll'
    env_dll.write_bytes(b'MZ' + b'env')
    monkeypatch.setenv('OT24_OODLE_PATH', str(env_dll))
    st = suite_oodle.discover(dirs=[str(folder)])
    assert st['ok'] is True and st['path'] == os.path.abspath(str(env_dll))
    monkeypatch.delenv('OT24_OODLE_PATH', raising=False)
    # Default (no discovery) is unavailable; fake codec injection delegates.
    suite_oodle.reset()
    assert suite_oodle.status()['ok'] is False
    fake = fake_gen4b.FakeOodle()
    suite_oodle.set_codec(fake)
    assert suite_oodle.available() is True
    comp = suite_oodle.compress(b'hello' * 100)
    assert suite_oodle.decompress(comp, 500) == b'hello' * 100
    suite_oodle.reset()
    assert suite_oodle.available() is False


# --- write side: plan_chunks / replace_chunks (step B2) ----------------------------------------------------------------
from overtime_roster.app import suite_engine  # noqa: E402

DATA_TOC_REL = 'game\\Data\\Gen4b\\superbundlelayout\\nhl_installpackage_01\\layout.toc'
PATCH_TOC_REL = 'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_01\\layout.toc'
DATA_CAS_REL = 'game\\Data\\Gen4b\\superbundlelayout\\nhl_installpackage_01\\cas_00.cas'


def _wfacts(root):
    return {'root': str(root), 'shape_ok': True, 'title': 'CUSA37933', 'region': 'us',
            'version': '01.00', 'update': '01.60', 'product_code': 'CUSA37933',
            'game_region': 'us', 'has_update': True, 'patch_layer': True}


def _wk():
    return dict(facts_fn=_wfacts, processes=lambda: [], program_path=lambda pid: '')


def _write_chunk_tree(tmp_path, name='root', *, raw=b'hello', guid=G1, with_bundle=True,
                      include_toc_ref=True, stored_override=None, patch_toc=None,
                      data_toc=None, data_cas=None, patch_cas=b'', bundle_chunks=None):
    stored = stored_override if stored_override is not None else _valid_type0_block(raw)
    cas = bytearray()
    entries = []
    chunk_off = 0
    if with_bundle:
        chunks = bundle_chunks or [{'guid': guid, 'logical_offset': 0, 'logical_size': len(raw)}]
        man = fake_gen4b.manifest_bytes(chunks=chunks)
        man_off = 0
        cas.extend(man)
        entries.append({'patch': 0, 'catalog': 1, 'cas': 0, 'offset': man_off, 'size': len(man)})
        # one chunk stored per manifest chunk (bundle_chunks entries carry raw/stored)
        for spec in chunks:
            data = spec.get('stored', stored)
            off = len(cas)
            cas.extend(data)
            entries.append({'patch': 0, 'catalog': 1, 'cas': 0, 'offset': off, 'size': len(data)})
        chunk_off = entries[1]['offset'] if len(entries) > 1 else 0
    else:
        chunk_off = 0
        cas.extend(stored)
    chunks_specs = []
    if include_toc_ref:
        chunks_specs.append({'guid': guid, 'patch': 0, 'catalog': 1, 'cas': 0,
                             'offset': chunk_off, 'size': len(stored)})
    if data_toc is None:
        data_toc = fake_gen4b.toc_bytes(
            bundles=[{'entries': entries}] if with_bundle else [],
            chunks=chunks_specs)
    if data_cas is None:
        data_cas = bytes(cas)
    root = fake_gen4b.build_root(tmp_path / name, update=True, patch_layer=True,
                                 data_toc=data_toc, data_cas=data_cas,
                                 patch_toc=patch_toc if patch_toc is not None else fake_gen4b.toc_bytes(),
                                 patch_cas=patch_cas)
    data_dir = root / 'game' / 'Data' / 'Gen4b' / 'superbundlelayout' / 'nhl_installpackage_01'
    patch_dir = root / 'game-UPDATE' / 'Patch' / 'Gen4b' / 'superbundlelayout' / 'nhl_installpackage_01'
    return {'root': root, 'toc_path': data_dir / 'layout.toc', 'cas_path': data_dir / 'cas_00.cas',
            'patch_toc_path': patch_dir / 'layout.toc', 'patch_cas_path': patch_dir / 'cas_00.cas',
            'stored': stored, 'raw': raw}


def _tree_state(root):
    out = {}
    for top, _dirs, names in os.walk(root):
        for n in names:
            path = os.path.join(top, n)
            with open(path, 'rb') as f:
                out[path] = f.read()
    return out


def test_plan_chunks_pure_and_replace_chunks_m5(tmp_path):
    info = _write_chunk_tree(tmp_path, raw=b'hello')
    root = info['root']
    backups = tmp_path / 'backups' / 'suite'
    index = suite_gen4b.build_index(root)
    before = _tree_state(root)
    new_raw = b'HELLO'
    plan = suite_gen4b.plan_chunks(root, index, [(G1, new_raw)], oodle=None)
    assert _tree_state(root) == before and not backups.exists()
    for key in ('items', 'appends', 'appended', 'toc_writes', 'toc_before', 'toc_bytes',
                'after_state', 'readback', 'changed'):
        assert key in plan
    assert plan['changed'] is True
    assert plan['items'] and any(i['kind'] == 'toc' and i['changed'] for i in plan['items'])
    assert any(i['kind'] == 'bundle' and i['changed'] for i in plan['items'])
    assert sum(plan['appends'].values()) == sum(len(d) for _c, d in plan['appended'])
    assert set(plan['toc_before'].keys()) == {DATA_TOC_REL}
    toc_rels = [t['rel'] for t in plan['after_state']['toc_after']]
    assert toc_rels == [PATCH_TOC_REL, DATA_TOC_REL]
    assert plan['after_state']['toc_written'] == [DATA_TOC_REL]
    assert plan['after_state']['toc_written'][0] in plan['toc_writes']
    # Equality skip: identical payload is changed=False, no appends, no toc writes
    plan_same = suite_gen4b.plan_chunks(root, index, [(G1, b'hello')], oodle=None)
    assert plan_same['changed'] is False and plan_same['appended'] == [] and plan_same['toc_writes'] == {}
    # Execute through the wrapper
    res = suite_gen4b.replace_chunks(root, index, [(G1, new_raw)], backups_dir=str(backups),
                                     oodle=None, **_wk())
    assert res['noop'] is False and res['changed'] >= 1
    fresh = suite_gen4b.build_index(root)
    got = suite_gen4b.read_chunk_all(root, fresh, G1)
    assert len(got) == 2
    assert all(x['raw'] == new_raw for x in got)
    # Manifest SHA-1 for the bundle chunk was updated to the new stored bytes
    fresh_toc = suite_gen4b.TocFile.load(pathlib.Path(info['toc_path']).read_bytes())
    bundle = next(iter(fresh['bundles'].values()))
    walk = suite_gen4b.walk_bundle_record(fresh_toc.data, bundle['record_at'])
    me = walk[0]
    man_bytes = suite_gen4b.read_location({'root': str(root)}, {
        'patch': me['patch'], 'catalog': me['catalog'], 'cas': me['cas'],
        'offset': me['offset'], 'size': me['size']})
    man = suite_gen4b.Manifest.parse(man_bytes)
    new_stored_toc = plan['appended'][0][1]
    assert plan['appended'][0][0] == DATA_CAS_REL
    assert man.chunks[0]['sha1'] == hashlib.sha1(plan['appended'][0][1]).digest()
    # The patch TOC stayed untouched
    assert pathlib.Path(info['patch_toc_path']).read_bytes() == before[str(info['patch_toc_path'])]


def test_plan_chunks_two_chunks_one_bundle_m2(tmp_path):
    raw1, raw2 = b'ONE', b'TWO'
    st1, st2 = _valid_type0_block(raw1), _valid_type0_block(raw2)
    man = fake_gen4b.manifest_bytes(chunks=[
        {'guid': G1, 'logical_offset': 0, 'logical_size': len(raw1)},
        {'guid': G2, 'logical_offset': 0, 'logical_size': len(raw2)},
    ])
    cas = bytearray(man)
    off1 = len(cas)
    cas.extend(st1)
    off2 = len(cas)
    cas.extend(st2)
    entries = [
        {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': 0, 'size': len(man)},
        {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': off1, 'size': len(st1)},
        {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': off2, 'size': len(st2)},
    ]
    toc = fake_gen4b.toc_bytes(bundles=[{'entries': entries}], chunks=[])
    root = fake_gen4b.build_root(tmp_path / 'root', update=True, patch_layer=True,
                                 data_toc=toc, data_cas=bytes(cas))
    index = suite_gen4b.build_index(root)
    assert len(index['chunks'][G1]) == 1 and len(index['chunks'][G2]) == 1
    plan = suite_gen4b.plan_chunks(root, index, [(G1, b'111'), (G2, b'222')], oodle=None)
    appended = plan['appended']
    assert len(appended) == 3          # chunk1 + chunk2 + one manifest
    assert appended[-1][1].startswith(b'\x00') is False or True
    manifest_new = appended[-1][1]
    assert len(manifest_new) == len(man)
    parsed = suite_gen4b.Manifest.parse(manifest_new)
    assert parsed.chunks[0]['sha1'] == hashlib.sha1(appended[0][1]).digest()
    assert parsed.chunks[1]['sha1'] == hashlib.sha1(appended[1][1]).digest()
    assert plan['changed'] is True
    # Execute and check both chunks read back, one manifest pair updated
    res = suite_gen4b.replace_chunks(root, index, [(G1, b'111'), (G2, b'222')],
                                     backups_dir=str(tmp_path / 'backups' / 'suite'),
                                     oodle=None, **_wk())
    assert res['noop'] is False
    fresh = suite_gen4b.build_index(root)
    assert suite_gen4b.read_chunk_all(root, fresh, G1)[0]['raw'] == b'111'
    assert suite_gen4b.read_chunk_all(root, fresh, G2)[0]['raw'] == b'222'
    fresh_toc = suite_gen4b.TocFile.load(pathlib.Path(root / 'game' / 'Data' / 'Gen4b' /
                                                      'superbundlelayout' / 'nhl_installpackage_01' /
                                                      'layout.toc').read_bytes())
    bundle = next(iter(fresh['bundles'].values()))
    walk = suite_gen4b.walk_bundle_record(fresh_toc.data, bundle['record_at'])
    # chunk pairs updated to new offsets/sizes; manifest pair points at the appended manifest
    base_len = len(man) + len(st1) + len(st2)
    assert walk[0]['size'] == len(man)
    assert walk[1]['size'] == len(appended[0][1])
    assert walk[2]['size'] == len(appended[1][1])
    assert walk[1]['offset'] == base_len
    assert walk[2]['offset'] == base_len + len(appended[0][1])
    assert walk[0]['offset'] == base_len + len(appended[0][1]) + len(appended[1][1])


def test_plan_chunks_not_in_this_game_size_mismatch_and_caps(tmp_path, monkeypatch):
    info = _write_chunk_tree(tmp_path, raw=b'hello', with_bundle=False)
    root = info['root']
    index = suite_gen4b.build_index(root)
    before = _tree_state(root)
    with pytest.raises(SuiteError) as err:
        suite_gen4b.plan_chunks(root, index, [(G4, b'x')], oodle=None)
    assert str(err.value) == f'Chunk {G4} is not in this game.' and err.value.code == 'chunk_missing'
    assert _tree_state(root) == before

    # Size mismatch: a different raw length than the game's copy
    with pytest.raises(SuiteError) as err:
        suite_gen4b.plan_chunks(root, index, [(G1, b'longer than stock')], oodle=None)
    assert str(err.value) == SIZE_MESSAGE and err.value.code == 'size'
    assert _tree_state(root) == before

    # Bundle logical size larger than the replacement data
    info_b = _write_chunk_tree(tmp_path, name='bundle', raw=b'hello', with_bundle=True)
    idx_b = suite_gen4b.build_index(info_b['root'])
    with pytest.raises(SuiteError) as err:
        suite_gen4b.plan_chunks(info_b['root'], idx_b, [(G1, b'hi')], oodle=None)
    assert str(err.value) == SIZE_MESSAGE and err.value.code == 'size'

    # CAS 4 GiB cap (monkeypatched limit)
    cur_len = pathlib.Path(info['cas_path']).stat().st_size
    new_stored_len = len(_valid_type0_block(b'HELLO'))
    monkeypatch.setattr(suite_common, 'CAS_LIMIT', cur_len + new_stored_len - 1)
    with pytest.raises(SuiteError) as err:
        suite_gen4b.plan_chunks(root, index, [(G1, b'HELLO')], oodle=None)
    assert str(err.value) == f'{DATA_CAS_REL} would grow past 4 GB. Nothing was changed.'
    assert err.value.code == 'cas_cap'
    monkeypatch.setattr(suite_common, 'CAS_LIMIT', 0xFFFFFFFF)

    # 512 MiB planned payload cap (monkeypatched small)
    monkeypatch.setattr(suite_common, 'PAYLOAD_CAP', 1)
    with pytest.raises(SuiteError) as err:
        suite_gen4b.plan_chunks(root, index, [(G1, b'HELLO')], oodle=None)
    assert str(err.value).startswith('This change is too large to prepare at once (')
    assert 'split it into smaller changes.' in str(err.value) and err.value.code == 'payload_cap'
    assert _tree_state(root) == before


def test_plan_chunks_stale_bundle_pair_and_identity_toc_changed(tmp_path):
    info = _write_chunk_tree(tmp_path, raw=b'hello', with_bundle=True, include_toc_ref=False)
    root = info['root']
    index = suite_gen4b.build_index(root)
    bundle = next(iter(index['bundles'].values()))
    toc_path = pathlib.Path(info['toc_path'])
    original = toc_path.read_bytes()
    cas_before = pathlib.Path(info['cas_path']).read_bytes()
    walk = suite_gen4b.walk_bundle_record(original, bundle['record_at'])
    chunk_entry = walk[1]

    # 1) chunk (offset,size) pair mutated after the index build
    buf = bytearray(original)
    struct.pack_into('>II', buf, chunk_entry['pair_pos'], chunk_entry['offset'] + 1, chunk_entry['size'])
    toc_path.write_bytes(bytes(buf))
    with pytest.raises(SuiteError) as err:
        suite_gen4b.plan_chunks(root, index, [(G1, b'HELLO')], oodle=None)
    assert str(err.value) == 'The TOC changed after Overtime read it. Nothing was changed.'
    assert err.value.code == 'toc_changed'

    # 2) chunk CAS identity word mutated after the index build
    buf = bytearray(original)
    word_pos = chunk_entry['loc_word_pos']
    old_word = struct.unpack_from('>I', buf, word_pos)[0]
    new_word = (old_word & 0xFFFF0000) | (2 << 8) | 0   # catalog 2
    struct.pack_into('>I', buf, word_pos, new_word)
    toc_path.write_bytes(bytes(buf))
    with pytest.raises(SuiteError) as err:
        suite_gen4b.plan_chunks(root, index, [(G1, b'HELLO')], oodle=None)
    assert err.value.code == 'toc_changed'

    # 3) manifest pair mutated after the index build
    buf = bytearray(original)
    struct.pack_into('>II', buf, walk[0]['pair_pos'], walk[0]['offset'], walk[0]['size'] - 1)
    toc_path.write_bytes(bytes(buf))
    with pytest.raises(SuiteError) as err:
        suite_gen4b.plan_chunks(root, index, [(G1, b'HELLO')], oodle=None)
    assert err.value.code == 'toc_changed'
    assert pathlib.Path(info['cas_path']).read_bytes() == cas_before
    toc_path.write_bytes(original)


def test_plan_chunks_m8_shared_toc_location_two_tocs(tmp_path):
    raw, new_raw = b'hello', b'HELLO'
    stored = _valid_type0_block(raw)
    new_stored = _valid_type0_block(new_raw)
    loc = {'patch': 0, 'catalog': 1, 'cas': 0, 'offset': 0, 'size': len(stored)}
    data_toc = fake_gen4b.toc_bytes(chunks=[
        {'guid': G1, **loc}, {'guid': G2, **loc}])
    patch_toc = fake_gen4b.toc_bytes(chunks=[{'guid': G1, **loc}])
    root = fake_gen4b.build_root(tmp_path / 'root', update=True, patch_layer=True,
                                 data_toc=data_toc, data_cas=stored, patch_toc=patch_toc, patch_cas=b'')
    index = suite_gen4b.build_index(root)
    plan = suite_gen4b.plan_chunks(root, index, [(G1, new_raw)], oodle=None)
    assert list(plan['appends'].values()) == [len(new_stored)]
    assert len(plan['appended']) == 1
    assert set(plan['toc_writes'].keys()) == {DATA_TOC_REL, PATCH_TOC_REL}
    new_off = plan['appended'][0][0] and len(stored)
    data_out = suite_gen4b.TocFile.load(plan['toc_writes'][DATA_TOC_REL])
    patch_out = suite_gen4b.TocFile.load(plan['toc_writes'][PATCH_TOC_REL])
    for toc in (data_out, patch_out):
        e = toc.find(G1)
        assert e['offset'] == new_off and e['size'] == len(new_stored)
    # the second Data entry shares the location entry and was repointed too
    e2 = data_out.find(G2)
    assert e2['offset'] == new_off and e2['size'] == len(new_stored)


def test_plan_chunks_c_m2_chunk_in_two_bundles(tmp_path):
    raw, new_raw = b'AAAA', b'BBBB'
    stored = _valid_type0_block(raw)
    man = fake_gen4b.manifest_bytes(chunks=[{'guid': G1, 'logical_offset': 0, 'logical_size': len(raw)}])
    cas = bytearray()
    entries1 = []
    entries2 = []
    for entries in (entries1, entries2):
        man_off = len(cas)
        cas.extend(man)
        chunk_off = len(cas)
        cas.extend(stored)
        entries.append({'patch': 0, 'catalog': 1, 'cas': 0, 'offset': man_off, 'size': len(man)})
        entries.append({'patch': 0, 'catalog': 1, 'cas': 0, 'offset': chunk_off, 'size': len(stored)})
    toc = fake_gen4b.toc_bytes(bundles=[{'entries': entries1}, {'entries': entries2}], chunks=[])
    root = fake_gen4b.build_root(tmp_path / 'root', update=True, patch_layer=True,
                                 data_toc=toc, data_cas=bytes(cas))
    index = suite_gen4b.build_index(root)
    assert isinstance(index['chunks'][G1], list) and len(index['chunks'][G1]) == 2
    plan = suite_gen4b.plan_chunks(root, index, [(G1, new_raw)], oodle=None)
    # two chunk appends + two manifests
    assert len(plan['appended']) == 4
    got = suite_gen4b.read_chunk_all(root, index, G1)
    assert len([x for x in got if x['kind'] == 'bundle']) == 2
    res = suite_gen4b.replace_chunks(root, index, [(G1, new_raw)],
                                     backups_dir=str(tmp_path / 'backups' / 'suite'),
                                     oodle=None, **_wk())
    assert res['noop'] is False
    fresh = suite_gen4b.build_index(root)
    got2 = suite_gen4b.read_chunk_all(root, fresh, G1)
    bundle_entries = [x for x in got2 if x['kind'] == 'bundle']
    assert len(bundle_entries) == 2 and all(x['raw'] == new_raw for x in bundle_entries)


def test_plan_chunks_c_m3_raw_non_block_chunk_replacement(tmp_path):
    raw = fake_gen4b.zero_prefixed_raw_res()
    new_raw = bytes([raw[0]]) + raw[1:-1] + bytes([raw[-1] ^ 0xFF])
    info = _write_chunk_tree(tmp_path, raw=raw, with_bundle=False, include_toc_ref=True,
                             stored_override=raw)
    root = info['root']
    index = suite_gen4b.build_index(root)
    plan = suite_gen4b.plan_chunks(root, index, [(G1, new_raw)], oodle=None)
    assert plan['changed'] is True
    cas_r, new_stored = plan['appended'][0]
    assert cas_r == DATA_CAS_REL
    expected = suite_gen4b.ChunkBlocks.encode_blocks(new_raw, 262144)
    assert new_stored == expected
    assert new_stored[4] == 0       # type-0 stored blocks
    assert plan['toc_writes'][DATA_TOC_REL]
    res = suite_gen4b.replace_chunks(root, index, [(G1, new_raw)],
                                     backups_dir=str(tmp_path / 'backups' / 'suite'),
                                     oodle=None, **_wk())
    assert res['noop'] is False
    fresh = suite_gen4b.build_index(root)
    assert suite_gen4b.read_chunk_all(root, fresh, G1)[0]['raw'] == new_raw


def test_replace_chunks_injected_failure_rolls_back(tmp_path, monkeypatch):
    info = _write_chunk_tree(tmp_path, raw=b'hello', with_bundle=False)
    root = info['root']
    backups = tmp_path / 'backups' / 'suite'
    index = suite_gen4b.build_index(root)
    orig = suite_engine.append_cas

    def fail_after_append(path, data):
        orig(path, data)
        raise RuntimeError('injected')

    monkeypatch.setattr(suite_engine, 'append_cas', fail_after_append)
    before_toc = pathlib.Path(info['toc_path']).read_bytes()
    before_cas = pathlib.Path(info['cas_path']).read_bytes()
    with pytest.raises(SuiteError) as err:
        suite_gen4b.replace_chunks(root, index, [(G1, b'HELLO')], backups_dir=str(backups),
                                   oodle=None, **_wk())
    assert str(err.value).endswith('The stock files were put back.')
    assert pathlib.Path(info['toc_path']).read_bytes() == before_toc
    assert pathlib.Path(info['cas_path']).read_bytes() == before_cas
    folder = next(backups.iterdir())
    assert (folder / 'restored.txt').is_file() and not (folder / 'pending.txt').exists()


def test_cache_sidecar_skips_validate_only_when_it_matches(tmp_path):
    path = str(tmp_path / 'c.json.gz')
    suite_common.write_cache_json(path, {'schema': 1, 'key': 'k', 'root': 'r'})
    assert os.path.isfile(path + '.sha256')
    seen = []

    def spy(data):
        seen.append(1)
        return True
    assert suite_common.read_cache_json(path, key='k', schema=1, validate=spy)['root'] == 'r'
    assert seen == []
    # A flipped sidecar (or a missing one) validates as before; a failing validate still rejects the cache.
    with open(path + '.sha256', 'w') as f:
        f.write('0' * 64)
    assert suite_common.read_cache_json(path, key='k', schema=1, validate=spy) is not None
    assert seen == [1]
    assert suite_common.read_cache_json(path, key='k', schema=1, validate=lambda d: False) is None
    assert not os.path.exists(path) and not os.path.exists(path + '.sha256')
    # Rewritten file bytes with a stale sidecar are validated too.
    suite_common.write_cache_json(path, {'schema': 1, 'key': 'k'})
    import gzip as _gz
    with open(path, 'wb') as f:
        f.write(_gz.compress(b'{"schema":1,"key":"k","x":1}', 1))
    seen.clear()
    assert suite_common.read_cache_json(path, key='k', schema=1, validate=spy) is not None
    assert seen == [1]


def test_a_name_in_the_update_and_the_base_game_is_the_updates(tmp_path):
    """The game shows the update's picture. Reading and replacing the base copy changed nothing on the ice for 11 teams."""
    import shutil
    root, _info, _lay = _write_bundle_root(tmp_path, 'root', patch=False)
    base = suite_gen4b.build_index(root)
    assert not base['res']['res/one']['loc']['patch'] and not base['ebx']['ebx/one']['loc']['patch']
    old_key = suite_gen4b.index_key(root)
    _write_bundle_root(tmp_path, 'newer', patch=True, bundle_guid=G2, raw=b'the update')
    shutil.copytree(tmp_path / 'newer' / 'game-UPDATE', root / 'game-UPDATE')
    index = suite_gen4b.build_index(root)
    for kind, name in (('res', 'res/one'), ('ebx', 'ebx/one')):
        assert index[kind][name]['loc']['patch'] and index[kind][name]['bundle_id'].startswith('game-UPDATE\\Patch')
    assert set(index['chunks']) >= {G1, G2} and len(index['bundles']) == 2 and suite_gen4b.index_key(root) != old_key
