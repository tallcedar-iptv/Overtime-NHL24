"""Texture RES parsing, slot scanning/search, read/preview/export and bounded slot cache (read side)."""
import base64
import gzip
import os

import pytest

import fake_gen4b
from overtime_roster.app import (suite_bc, suite_common, suite_engine, suite_gen4b, suite_image,
                                 suite_modlib, suite_texture)
from overtime_roster.app.suite_bc import BC6_DECODE_MESSAGE, mip_bytes
from overtime_roster.app.suite_common import Cancelled, RestoreConflict, SuiteError
from overtime_roster.app.suite_texture import (
    BASE_COEFF_MESSAGE, CONFLICT_MESSAGE, LAYER_MESSAGE, NOTHING_MESSAGE, PREVIEW_NOTE,
    TEX_HEADER_MESSAGE, TextureRes, apply_textures, build_texture, export_png, format_of,
    plan_textures, preview_data_url, preview_png, read_slot, scan_note, scan_slots,
    search_slots, texture_offset,
)

DATA_TOC_REL = 'game\\Data\\Gen4b\\superbundlelayout\\nhl_installpackage_01\\layout.toc'
PATCH_TOC_REL = 'game-UPDATE\\Patch\\Gen4b\\superbundlelayout\\nhl_installpackage_01\\layout.toc'
DATA_CAS_REL = 'game\\Data\\Gen4b\\superbundlelayout\\nhl_installpackage_01\\cas_00.cas'

G1 = '11111111-2222-3333-4444-555555555555'
G2 = 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
G3 = '01234567-89ab-cdef-0123-456789abcdef'
G4 = 'deadbeef-dead-beef-dead-beefdeadbeef'


def _texture_root(tmp_path, specs, *, name='root'):
    """Build a synthetic root whose bundle manifest has RES entries + chunk refs."""
    root = tmp_path / name
    root.mkdir(parents=True, exist_ok=True)
    res_items = []
    chunk_items = []
    for spec in specs:
        res_bytes = spec.get('res_bytes')
        res_items.append({'name': spec['name'], 'original_size': len(res_bytes or b''), 'type': 5})
        if spec.get('chunk_guid'):
            chunk_items.append({
                'guid': spec['chunk_guid'],
                'logical_offset': 0,
                'logical_size': int(spec.get('logical_size', len(spec.get('chunk_raw', b'')))),
            })
    manifest = fake_gen4b.manifest_bytes(ebx=[], res=res_items, chunks=chunk_items)
    cas = bytearray()
    entries = []
    man_off = len(cas)
    cas.extend(manifest)
    entries.append({'patch': 0, 'catalog': 1, 'cas': 0, 'offset': man_off, 'size': len(manifest)})
    for spec in specs:
        stored = bytes(spec['res_stored'])
        off = len(cas)
        cas.extend(stored)
        entries.append({'patch': 0, 'catalog': 1, 'cas': 0, 'offset': off, 'size': len(stored)})
    for spec in specs:
        if not spec.get('chunk_guid'):
            continue
        stored = bytes(spec['chunk_stored'])
        off = len(cas)
        cas.extend(stored)
        entries.append({'patch': 0, 'catalog': 1, 'cas': 0, 'offset': off, 'size': len(stored)})
    toc = fake_gen4b.toc_bytes(bundles=[{'entries': entries}])
    fake_gen4b.write_toc_cas(root, False, toc, bytes(cas), catalog=1, cas=0)
    index = suite_gen4b.build_index(str(root))
    return str(root), index


def _slot_spec(name, w=8, h=8, slices=1, mips=1, fmt=66, block=16, guid=G1,
               res_stored=None, chunk_raw=None, chunk_stored=None, raw_res=None,
               logical_size=None):
    res_bytes = raw_res if raw_res is not None else fake_gen4b.texture_res(
        w=w, h=h, slices=slices, mips=mips, fmt_byte=fmt, block_bytes=block, chunk_guid=guid)
    total = sum(mip_bytes(max(1, w >> i), max(1, h >> i), block) for i in range(mips)) * slices
    if chunk_raw is None:
        chunk_raw = bytes(total)
    if chunk_stored is None:
        chunk_stored = fake_gen4b.stored_blocks(chunk_raw)
    if res_stored is None:
        res_stored = fake_gen4b.stored_blocks(res_bytes)
    return {
        'name': name, 'res_bytes': res_bytes, 'res_stored': res_stored,
        'chunk_guid': guid, 'chunk_raw': chunk_raw, 'chunk_stored': chunk_stored,
        'logical_size': total if logical_size is None else logical_size,
        'w': w, 'h': h, 'slices': slices, 'mips': mips, 'fmt': fmt, 'block': block,
    }


def test_texture_res_parse_fields_mips_and_validation():
    chunk_guid = G1
    raw = fake_gen4b.texture_res(w=32, h=32, slices=2, mips=3, fmt_byte=66, block_bytes=16,
                                 chunk_guid=chunk_guid)
    res = TextureRes.parse(raw[:132], slot='slot/one')
    assert res.width == 32 and res.height == 32
    assert res.slices == 2 and res.mips == 3
    assert res.format_byte == 66 and res.block_bytes == 16
    assert res.chunk_guid == chunk_guid
    # 32/16/8 px mips all pad to 8x8 blocks in PS4 tiling (1024 bytes at 16 B/block).
    assert res.mip_sizes == [1024, 1024, 1024]
    assert res.payload_size == 3072
    assert texture_offset(res, 1, 0) == 1024
    assert texture_offset(res, 0, 1) == 2048
    assert texture_offset(res, 1, 2) == 2048 * 2 + 1024

    # slices_raw = 0 is clamped to 1
    raw0 = bytearray(raw[:132])
    raw0[26:28] = b'\x00\x00'
    assert TextureRes.parse(bytes(raw0)).slices == 1
    # 8-byte block deduction (BC1 default format_byte 0)
    raw8 = fake_gen4b.texture_res(w=32, h=32, slices=1, mips=2, fmt_byte=0, block_bytes=8,
                                  chunk_guid=G2)
    res8 = TextureRes.parse(raw8[:132])
    assert res8.block_bytes == 8 and res8.mip_sizes == [512, 512]
    assert format_of(0, 8) == 'bc1'

    # Validation errors carry the pinned header message and code.
    for bad in (b'', raw[:131]):
        with pytest.raises(SuiteError) as err:
            TextureRes.parse(bad, slot='x')
        assert err.value.code == 'tex_header'
        assert str(err.value) == TEX_HEADER_MESSAGE.format(slot='x')
    bad_mips = bytearray(raw[:132])
    bad_mips[30] = 0
    with pytest.raises(SuiteError):
        TextureRes.parse(bytes(bad_mips), slot='x')
    bad_w = bytearray(raw[:132])
    bad_w[22:24] = b'\x00\x00'
    with pytest.raises(SuiteError):
        TextureRes.parse(bytes(bad_w), slot='x')
    bad_size = bytearray(raw[:132])
    bad_size[48:52] = (1023).to_bytes(4, 'little')
    with pytest.raises(SuiteError) as err:
        TextureRes.parse(bytes(bad_size), slot='x')
    assert err.value.code == 'tex_header'
    bad_slices = bytearray(raw[:132])
    bad_slices[26:28] = (65).to_bytes(2, 'little')
    with pytest.raises(SuiteError):
        TextureRes.parse(bytes(bad_slices), slot='x')
    bad_huge = bytearray(raw[:132])
    bad_huge[22:24] = (9000).to_bytes(2, 'little')
    with pytest.raises(SuiteError):
        TextureRes.parse(bytes(bad_huge), slot='x')

    # Format map (62/63/64/66/67/68/default in both block sizes).
    assert format_of(62, 8) == 'bc4' and format_of(0, 8) == 'bc1'
    assert format_of(63, 16) == 'bc5'
    assert format_of(64, 16) == 'bc6'
    assert format_of(66, 16) == format_of(67, 16) == format_of(68, 16) == 'bc7'
    assert format_of(0, 16) == format_of(99, 16) == 'bc3'


def test_scan_slots_b2_fixtures_skip_counts_and_oodle_note(tmp_path):
    codec = fake_gen4b.reverse_codec()
    # type-17 first block with stored size > 512 bytes (B2 fixture)
    oodle_res = fake_gen4b.texture_res(w=8, h=8, slices=1, mips=1, fmt_byte=66, block_bytes=16,
                                       chunk_guid=G4)
    oodle_stored = fake_gen4b.oodle_block(oodle_res, codec)
    assert oodle_stored[4] == 17
    stored_size = ((oodle_stored[5] & 0x0F) << 16) | int.from_bytes(oodle_stored[6:8], 'big')
    assert stored_size > 512
    zero_res = fake_gen4b.zero_prefixed_raw_res(w=8, h=8, slices=1, fmt_byte=66, block_bytes=16,
                                                chunk_guid=G2)
    assert zero_res[:8] == b'\x00' * 8
    specs = [
        _slot_spec('good/bc7', guid=G1, fmt=66, block=16),
        _slot_spec('zero/raw', guid=G2, fmt=66, block=16, raw_res=zero_res, res_stored=zero_res),
        _slot_spec('non/block', guid=G3, fmt=67, block=16),
        _slot_spec('array/pair', w=8, h=8, slices=2, guid='22222222-2222-3333-4444-555555555555'),
        {'name': 'mesh/ignore_mesh',
         'res_bytes': fake_gen4b.texture_res(chunk_guid='33333333-2222-3333-4444-555555555555'),
         'res_stored': fake_gen4b.stored_blocks(fake_gen4b.texture_res(
             chunk_guid='33333333-2222-3333-4444-555555555555'))},
        {'name': 'bad/corrupt', 'res_bytes': b'', 'res_stored': fake_gen4b.corrupt_res_location()},
        {'name': 'bare/raw', 'res_bytes': b'', 'res_stored': fake_gen4b.bare_raw_non_texture()},
        _slot_spec('oodle/big', guid=G4, fmt=66, block=16, res_stored=oodle_stored),
    ]
    root, index = _texture_root(tmp_path, specs)

    out = scan_slots(index, root)
    slots = [r['slot'] for r in out['rows']]
    assert slots == ['array/pair', 'good/bc7', 'non/block', 'zero/raw']
    assert out['skipped'] == {'not_texture': 1, 'damaged': 1, 'oodle': 1}
    assert scan_note(out['skipped']) == (
        '1 texture(s) could not be read because they are Oodle-compressed. '
        + suite_common.OODLE_NOT_FOUND_MESSAGE)
    assert scan_note({'not_texture': 0, 'damaged': 0, 'oodle': 0}) == ''
    by_slot = {r['slot']: r for r in out['rows']}
    assert by_slot['good/bc7']['fmt'] == 'bc7' and by_slot['good/bc7']['kind'] == 'Texture'
    assert by_slot['good/bc7']['w'] == 8 and by_slot['good/bc7']['h'] == 8
    assert by_slot['good/bc7']['bytes'] == 1024
    assert by_slot['good/bc7']['chunk_guid'] == G1
    assert by_slot['good/bc7']['index_key'] == suite_gen4b.index_key(root)
    assert by_slot['array/pair']['kind'] == 'TextureArray'
    assert by_slot['array/pair']['slices'] == 2 and by_slot['array/pair']['bytes'] == 2048
    assert by_slot['zero/raw']['fmt'] == 'bc7'
    assert by_slot['non/block']['fmt'] == 'bc7'

    # With the fake Oodle codec, the big type-17 RES is read and listed.
    out2 = scan_slots(index, root, oodle=codec)
    slots2 = [r['slot'] for r in out2['rows']]
    assert 'oodle/big' in slots2
    assert out2['skipped'] == {'not_texture': 1, 'damaged': 1, 'oodle': 0}
    assert scan_note(out2['skipped']) == ''

    # The zero-prefixed raw RES reads raw through read_slot (not shifted blocks).
    data = read_slot(root, index, 'zero/raw')
    assert data['res'].chunk_guid == G2
    assert data['fmt'] == 'bc7'
    assert data['res_bytes'][:8] == b'\x00' * 8
    assert data['chunk'] == bytes(1024)
    # Non-block raw RES also reads.
    data2 = read_slot(root, index, 'non/block')
    assert data2['res'].format_byte == 67 and data2['fmt'] == 'bc7'
    # Missing slot message.
    with pytest.raises(SuiteError) as err:
        read_slot(root, index, 'not/there')
    assert str(err.value) == 'Pick a texture slot first.' and err.value.code == 'slot'


def test_search_tokens_prefix_kind_and_400_cap():
    rows = []
    for i in range(500):
        rows.append({'slot': f'team/jersey_{i:03d}', 'kind': 'Texture', 'w': 8, 'h': 8,
                     'slices': 1, 'mips': 1, 'fmt': 'bc7', 'bytes': 1024})
    rows.append({'slot': 'team/logos/array_a', 'kind': 'TextureArray', 'w': 8, 'h': 8,
                 'slices': 2, 'mips': 1, 'fmt': 'bc7', 'bytes': 2048})
    res = search_slots(rows, 'jersey')
    assert len(res['rows']) == 400 and res['truncated'] is True and res['total'] == 500
    res2 = search_slots(rows, 'kind:texturearray')
    assert [r['slot'] for r in res2['rows']] == ['team/logos/array_a']
    assert res2['truncated'] is False
    res3 = search_slots(rows, 'team jersey*')
    assert len(res3['rows']) == 400 and res3['total'] == 500
    res4 = search_slots(rows, 'kind:texture jersey_499')
    assert [r['slot'] for r in res4['rows']] == ['team/jersey_499']
    res5 = search_slots(rows, 'logos array*')
    assert [r['slot'] for r in res5['rows']] == ['team/logos/array_a']
    assert search_slots(rows, 'nothing_matches')['rows'] == []


def test_preview_png_data_url_downscale_and_bc6_fallback(tmp_path, monkeypatch):
    w = h = 16
    rgba = bytearray(w * h * 4)
    for y in range(h):
        for x in range(w):
            o = (y * w + x) * 4
            rgba[o:o + 4] = bytes((x * 16, y * 16, 64, 255))
    # BC1 slot (block_bytes 8; format_byte 0 defaults to bc1)
    chunk = suite_bc.encode_image('bc1', bytes(rgba), w, h)
    spec = _slot_spec('tex/gradient', w=w, h=h, fmt=0, block=8, guid=G1,
                      chunk_raw=chunk, chunk_stored=fake_gen4b.stored_blocks(chunk))
    bc6_spec = _slot_spec('tex/hdr', w=8, h=8, fmt=64, block=16, guid=G3)
    root, index = _texture_root(tmp_path, [spec, bc6_spec])
    out = preview_png(root, index, 'tex/gradient')
    assert out['png'].startswith(suite_image.PNG_SIG)
    assert (out['w'], out['h']) == (16, 16)
    assert out['note'] == PREVIEW_NOTE
    img = suite_image.read_image(out['png'])
    expected = suite_bc.decode_image('bc1', chunk, w, h)
    assert img['rgba'] == expected

    data_url = preview_data_url(root, index, 'tex/gradient')
    assert data_url['url'].startswith('data:image/png;base64,')
    assert data_url['note'] == PREVIEW_NOTE
    raw_png = base64.b64decode(data_url['url'].split(',', 1)[1])
    assert suite_image.read_image(raw_png)['w'] == data_url['w']

    # Downscale cap: shrink to 320 px when the first PNG is over the cap.
    monkeypatch.setattr(suite_texture, 'PREVIEW_MAX_SIDE', 8)
    monkeypatch.setattr(suite_texture, 'PREVIEW_SMALL_SIDE', 4)
    monkeypatch.setattr(suite_texture, 'PREVIEW_PNG_CAP', 1)
    small = preview_png(root, index, 'tex/gradient')
    assert max(small['w'], small['h']) <= 4

    # BC6 preview raises the honest fallback message.
    with pytest.raises(SuiteError) as err:
        preview_png(root, index, 'tex/hdr')
    assert err.value.code == 'bc6'
    assert str(err.value) == BC6_DECODE_MESSAGE


def test_read_slot_size_mismatch_and_export_png(tmp_path):
    w = h = 8
    # single-slice BC1 texture
    rgba = bytearray(w * h * 4)
    for y in range(h):
        for x in range(w):
            o = (y * w + x) * 4
            rgba[o:o + 4] = bytes((x * 30, y * 30, 20, 255))
    chunk1 = suite_bc.encode_image('bc1', bytes(rgba), w, h)
    single = _slot_spec('tex/deep/single', w=w, h=h, fmt=0, block=8, guid=G1,
                        chunk_raw=chunk1, chunk_stored=fake_gen4b.stored_blocks(chunk1))
    # two-slice array BC1 texture: mip0 slice0 = gradient, slice1 = solid blue
    rgba2 = bytearray(w * h * 4)
    for i in range(w * h):
        rgba2[i * 4:i * 4 + 4] = bytes((40, 60, 200, 255))
    chunk2a = suite_bc.encode_image('bc1', bytes(rgba), w, h)
    chunk2b = suite_bc.encode_image('bc1', bytes(rgba2), w, h)
    chunk2 = chunk2a + chunk2b
    array = _slot_spec('tex/deep/array', w=w, h=h, slices=2, fmt=0, block=8, guid=G2,
                       chunk_raw=chunk2, chunk_stored=fake_gen4b.stored_blocks(chunk2))
    # Short chunk for the size error
    short = _slot_spec('tex/short', w=w, h=h, fmt=0, block=8, guid=G3,
                       chunk_raw=bytes(4), chunk_stored=fake_gen4b.stored_blocks(bytes(4)))
    root, index = _texture_root(tmp_path, [single, array, short])
    with pytest.raises(SuiteError) as err:
        read_slot(root, index, 'tex/short')
    assert str(err.value) == (
        "The game's copy of this texture is not the size Overtime expected: tex/short.")

    folder = tmp_path / 'out'
    folder.mkdir()
    written = export_png(root, index, 'tex/deep/single', str(folder))
    assert len(written) == 1 and written[0].endswith('single.png')
    assert suite_image.read_image(written[0])['rgba'] == suite_bc.decode_image('bc1', chunk1, w, h)
    written_array = export_png(root, index, 'tex/deep/array', str(folder))
    names = sorted(os.path.basename(p) for p in written_array)
    assert names == ['array_layer0.png', 'array_layer1.png']
    by_name = {os.path.basename(p): p for p in written_array}
    assert suite_image.read_image(by_name['array_layer0.png'])['rgba'] == suite_bc.decode_image(
        'bc1', chunk2a, w, h)
    assert suite_image.read_image(by_name['array_layer1.png'])['rgba'] == suite_bc.decode_image(
        'bc1', chunk2b, w, h)
    # Choosing a single layer writes that layer with the _layer<i> suffix.
    one = export_png(root, index, 'tex/deep/array', str(folder), layer=1)
    assert [os.path.basename(p) for p in one] == ['array_layer1.png']
    # Missing folder refusal leaves nothing written.
    with pytest.raises(SuiteError) as err2:
        export_png(root, index, 'tex/deep/single', str(tmp_path / 'missing'))
    assert str(err2.value) == 'That folder is not there.'


def _ok_facts(root):
    return {'root': str(root), 'shape_ok': True, 'title': 'CUSA37933', 'region': 'us',
            'version': '01.00', 'update': '01.60', 'product_code': 'CUSA37933',
            'game_region': 'us', 'has_update': True, 'patch_layer': True}


def _tx_kw():
    return dict(facts_fn=_ok_facts, processes=lambda: [], program_path=lambda pid: '')


def _apply_root(tmp_path, specs, *, name='root'):
    """Like _texture_root but a full synthetic game root (Data + Patch layers) for write transactions."""
    root = tmp_path / name
    root.mkdir(parents=True, exist_ok=True)
    res_items = []
    chunk_items = []
    chunk_specs = []
    seen_chunks = set()
    for spec in specs:
        res_bytes = spec.get('res_bytes')
        res_items.append({'name': spec['name'], 'original_size': len(res_bytes or b''), 'type': 5})
        guid = spec.get('chunk_guid')
        if guid and guid not in seen_chunks:
            seen_chunks.add(guid)
            chunk_items.append({
                'guid': guid,
                'logical_offset': 0,
                'logical_size': int(spec.get('logical_size', len(spec.get('chunk_raw', b'')))),
            })
            chunk_specs.append(spec)
    manifest = fake_gen4b.manifest_bytes(ebx=[], res=res_items, chunks=chunk_items)
    cas = bytearray()
    entries = []
    man_off = len(cas)
    cas.extend(manifest)
    entries.append({'patch': 0, 'catalog': 1, 'cas': 0, 'offset': man_off, 'size': len(manifest)})
    for spec in specs:
        stored = bytes(spec['res_stored'])
        off = len(cas)
        cas.extend(stored)
        entries.append({'patch': 0, 'catalog': 1, 'cas': 0, 'offset': off, 'size': len(stored)})
    for spec in chunk_specs:
        stored = bytes(spec['chunk_stored'])
        off = len(cas)
        cas.extend(stored)
        entries.append({'patch': 0, 'catalog': 1, 'cas': 0, 'offset': off, 'size': len(stored)})
    data_toc = fake_gen4b.toc_bytes(bundles=[{'entries': entries}])
    fake_gen4b.build_root(root, update=True, patch_layer=True, data_toc=data_toc,
                          data_cas=bytes(cas))
    index = suite_gen4b.build_index(str(root))
    return str(root), index


def _pattern_png(path, w, h, shift=0):
    rgba = bytearray(w * h * 4)
    for y in range(h):
        for x in range(w):
            o = (y * w + x) * 4
            rgba[o:o + 4] = bytes(((x * 37 + shift) % 256, (y * 53 + shift * 3) % 256,
                                   (x * y + shift * 7) % 256, 255))
    path.write_bytes(suite_image.write_png(w, h, bytes(rgba)))
    return str(path)


def _encode_mips(fmt, rgba, w, h, mips):
    out = []
    cur, mw, mh = rgba, w, h
    for i in range(mips):
        out.append(suite_bc.encode_image(fmt, cur, mw, mh))
        if i + 1 < mips:
            cur, mw, mh = suite_image.halve(cur, mw, mh)
    return out


def test_slot_cache_writes_and_rejects_bomb_corrupt_schema_overcap(tmp_path, monkeypatch):
    spec = _slot_spec('tex/cached', w=8, h=8, fmt=0, block=8, guid=G1)
    root, index = _texture_root(tmp_path, [spec])
    cache_dir = tmp_path / 'cache' / 'slots'
    key = suite_gen4b.index_key(root)
    cache_path = cache_dir / (key + '.json.gz')
    first = scan_slots(index, root, cache_dir=str(cache_dir))
    assert [r['slot'] for r in first['rows']] == ['tex/cached']
    assert cache_path.exists()
    # A valid cache is reused (same rows/skipped).
    second = scan_slots(index, root, cache_dir=str(cache_dir))
    assert second == first

    # Gzip bomb with a small cap is rejected/deleted and the scan rebuilds.
    fake_gen4b.gzip_bomb(cache_path, b'{"schema":1,"key":"x","pad":"' + b'A' * 20000 + b'"}')
    monkeypatch.setattr(suite_common, 'CACHE_JSON_CAP', 4096)
    rebuilt = scan_slots(index, root, cache_dir=str(cache_dir))
    assert rebuilt == first
    # Corrupt gzip file is deleted and rebuilt.
    cache_path.write_bytes(b'not gzip at all')
    rebuilt2 = scan_slots(index, root, cache_dir=str(cache_dir))
    assert rebuilt2 == first
    # Wrong schema is rejected and rebuilt.
    fake_gen4b.gzip_json(cache_path, {'schema': 2, 'key': key, 'rows': [], 'skipped': {
        'not_texture': 0, 'damaged': 0, 'oodle': 0}})
    rebuilt3 = scan_slots(index, root, cache_dir=str(cache_dir))
    assert rebuilt3 == first
    # Over-SLOT_ROW_CAP cache is rejected and rebuilt.
    monkeypatch.setattr(suite_texture, 'SLOT_ROW_CAP', 1)
    fake_gen4b.gzip_json(cache_path, {'schema': 1, 'key': key, 'rows': [{}, {}], 'skipped': {
        'not_texture': 0, 'damaged': 0, 'oodle': 0}})
    rebuilt4 = scan_slots(index, root, cache_dir=str(cache_dir))
    assert rebuilt4 == first
    monkeypatch.setattr(suite_texture, 'SLOT_ROW_CAP', suite_common.SLOT_ROW_CAP)


def test_build_texture_source_layers_mips_resize_and_refusals(tmp_path):
    a = _pattern_png(tmp_path / 'a.png', 8, 8, 0)
    b = _pattern_png(tmp_path / 'b.png', 8, 8, 80)
    small = _pattern_png(tmp_path / 'small.png', 4, 4, 160)
    array = _slot_spec('tex/array', w=8, h=8, slices=2, mips=2, fmt=66, block=16, guid=G1)
    base_coeff = _slot_spec('tex/team_base_coeff', w=8, h=8, fmt=66, block=16, guid=G2)
    bc4 = _slot_spec('tex/bc4', w=8, h=8, fmt=62, block=8, guid=G3)
    bc6 = _slot_spec('tex/bc6', w=8, h=8, fmt=64, block=16, guid=G4)
    root, index = _apply_root(tmp_path, [array, base_coeff, bc4, bc6])
    stock = bytes(array['chunk_raw'])
    res = TextureRes.parse(array['res_bytes'][:132], slot='tex/array')

    built = build_texture(root, index, 'tex/array', source=a, layers={'1': b})
    assert len(built) == len(stock)
    img_a = suite_image.read_image(a)['rgba']
    img_b = suite_image.read_image(b)['rgba']
    for s, img in ((0, img_a), (1, img_b)):
        for i, enc in enumerate(_encode_mips('bc7', img, 8, 8, 2)):
            at = texture_offset(res, s, i)
            assert built[at:at + len(enc)] == enc
    mip0 = built[texture_offset(res, 0, 0):texture_offset(res, 0, 0) + res.mip_sizes[0]]
    assert suite_bc.decode_image('bc7', mip0, 8, 8) == suite_bc.decode_image(
        'bc7', suite_bc.encode_image('bc7', img_a, 8, 8), 8, 8)

    # Layer shorthand: source + layer=1 edits both slice 0 and slice 1 from the one source.
    built2 = build_texture(root, index, 'tex/array', source=a, layer=1)
    enc_a = suite_bc.encode_image('bc7', img_a, 8, 8)
    for s in (0, 1):
        at = texture_offset(res, s, 0)
        assert built2[at:at + len(enc_a)] == enc_a

    # Source resize 4x4 -> 8x8; untouched slice 1 stays stock.
    built3 = build_texture(root, index, 'tex/array', source=small)
    small_rgba = suite_image.read_image(small)['rgba']
    resized = suite_image.resize_smooth(small_rgba, 4, 4, 8, 8)
    enc_s = suite_bc.encode_image('bc7', resized, 8, 8)
    at0 = texture_offset(res, 0, 0)
    assert built3[at0:at0 + len(enc_s)] == enc_s
    at1 = texture_offset(res, 1, 0)
    assert built3[at1:at1 + res.mip_sizes[0]] == stock[at1:at1 + res.mip_sizes[0]]

    # Empty source / layers refusal.
    for kwargs in ({}, {'layers': {}}, {'source': None, 'layers': {}}):
        with pytest.raises(SuiteError) as err:
            build_texture(root, index, 'tex/array', **kwargs)
        assert str(err.value) == NOTHING_MESSAGE.format(slot='tex/array')
        assert err.value.code == 'no_source'
    with pytest.raises(SuiteError) as err_layer:
        build_texture(root, index, 'tex/array', layer=1)
    assert str(err_layer.value) == 'Nothing to write for tex/array.'

    # Layer index range and numeric-string key validation.
    for kwargs in ({'source': a, 'layer': 2}, {'source': a, 'layers': {'x': b}},
                   {'source': a, 'layers': {'-1': b}}):
        with pytest.raises(SuiteError) as err_l:
            build_texture(root, index, 'tex/array', **kwargs)
        assert str(err_l.value) == LAYER_MESSAGE.format(slices=2)
        assert err_l.value.code == 'layer'

    missing = str(tmp_path / 'nope.png')
    with pytest.raises(SuiteError) as err_m:
        build_texture(root, index, 'tex/array', source=missing)
    assert str(err_m.value) == f'The replacement picture is not there: {missing}.'
    assert err_m.value.code == 'missing'

    with pytest.raises(SuiteError) as err_b:
        build_texture(root, index, 'tex/team_base_coeff', source=a)
    assert str(err_b.value) == BASE_COEFF_MESSAGE.format(slot='tex/team_base_coeff')
    assert err_b.value.code == 'base_coeff'
    with pytest.raises(SuiteError) as err_4:
        build_texture(root, index, 'tex/bc4', source=a)
    assert str(err_4.value) == suite_bc.ENCODE_REFUSAL['bc4']
    assert err_4.value.code == 'not_writable'
    with pytest.raises(SuiteError) as err_6:
        build_texture(root, index, 'tex/bc6', source=a)
    assert str(err_6.value) == suite_bc.ENCODE_REFUSAL['bc6']
    assert err_6.value.code == 'not_writable'


def test_plan_textures_pure_builds_once_and_detects_chunk_conflict(tmp_path, monkeypatch):
    src_a = _pattern_png(tmp_path / 'a.png', 8, 8, 0)
    src_b = _pattern_png(tmp_path / 'b.png', 8, 8, 50)
    same_guid_1 = _slot_spec('tex/one', w=8, h=8, fmt=0, block=8, guid=G1)
    same_guid_2 = _slot_spec('tex/two', w=8, h=8, fmt=0, block=8, guid=G1)
    root, index = _apply_root(tmp_path, [same_guid_1, same_guid_2], name='conflict')

    calls = []
    orig_build = suite_texture.build_texture

    def spy(*args, **kwargs):
        calls.append(args[2])
        return orig_build(*args, **kwargs)

    monkeypatch.setattr(suite_texture, 'build_texture', spy)
    # Two slots sharing one chunk GUID with different bytes -> conflict names the later slot.
    with pytest.raises(SuiteError) as err:
        plan_textures(root, index, [('tex/one', src_a), ('tex/two', src_b)])
    assert str(err.value) == CONFLICT_MESSAGE.format(slot='tex/two')
    assert err.value.code == 'conflict'
    assert calls == ['tex/one', 'tex/two']

    # Same slot twice with identical bytes collapses; build_texture still called once per entry.
    calls.clear()
    plan = plan_textures(root, index, [('tex/one', src_a), ('tex/one', src_a)])
    assert calls == ['tex/one', 'tex/one']
    assert plan['changed'] is True

    # Purity: no writes, no backup folder, and readback did not mutate the tree.
    root_pure, index_pure = _apply_root(tmp_path, [
        _slot_spec('tex/pure', w=8, h=8, fmt=0, block=8, guid=G2)], name='pure')
    before = {}
    for top, _dirs, names in os.walk(root_pure):
        for name in sorted(names):
            p = os.path.join(top, name)
            with open(p, 'rb') as f:
                before[p] = f.read()
    calls.clear()
    plan2 = plan_textures(root_pure, index_pure, [('tex/pure', src_a)])
    after = {}
    for top, _dirs, names in os.walk(root_pure):
        for name in sorted(names):
            p = os.path.join(top, name)
            with open(p, 'rb') as f:
                after[p] = f.read()
    assert after == before
    assert calls == ['tex/pure']
    assert set(plan2.keys()) == {'slots', 'items', 'appends', 'appended', 'toc_writes', 'toc_before',
                                 'toc_bytes', 'after_state', 'readback', 'changed'}
    assert plan2['changed'] is True
    assert list(plan2['toc_writes'].keys()) == [DATA_TOC_REL]
    assert plan2['appends'][DATA_CAS_REL] == sum(len(d) for c, d in plan2['appended']
                                                 if c == DATA_CAS_REL)
    assert DATA_TOC_REL in plan2['toc_before']
    assert callable(plan2['readback'])


def test_build_apply_bc7_equality_skip_and_undo(tmp_path):
    assert suite_bc.can_encode('bc7') is True
    rgba = bytearray()
    for _y in range(8):
        for x in range(8):
            v = 20 + x * 24
            rgba.extend(bytes((v, v, v, 255)))
    src_path = tmp_path / 'bc7.png'
    src_path.write_bytes(suite_image.write_png(8, 8, bytes(rgba)))
    src = str(src_path)
    slot = _slot_spec('tex/bc7', w=8, h=8, fmt=66, block=16, guid=G1)
    root, index = _apply_root(tmp_path, [slot])
    stock = bytes(slot['chunk_raw'])
    built = build_texture(root, index, 'tex/bc7', source=src)
    assert len(built) == len(stock) == 1024
    assert built != stock
    src_rgba = suite_image.read_image(src)['rgba']
    decoded = suite_bc.decode_image('bc7', built, 8, 8)
    assert len(decoded) == 8 * 8 * 4
    for i in range(0, len(decoded), 4):
        for c in range(3):
            assert abs(decoded[i + c] - src_rgba[i + c]) <= 16

    backups = tmp_path / 'backups' / 'suite'
    cas_path = os.path.join(root, DATA_CAS_REL)
    cas_before = os.path.getsize(cas_path)
    result = apply_textures(root, str(backups), index, [('tex/bc7', src)], oodle=None,
                            **_tx_kw())
    assert result['noop'] is False and result['changed'] >= 1
    assert os.path.isdir(result['dir'])
    assert os.path.getsize(cas_path) > cas_before
    fresh = suite_gen4b.build_index(root)
    data = read_slot(root, fresh, 'tex/bc7')
    assert data['chunk'] == built

    undone = suite_engine.undo_last(root, str(backups), **_tx_kw())
    assert undone['ok'] is True and undone['outcome'] == 'undone'
    assert 'Put the game back to how it was before' in undone['message']
    fresh2 = suite_gen4b.build_index(root)
    assert read_slot(root, fresh2, 'tex/bc7')['chunk'] == stock
    assert os.path.getsize(cas_path) == cas_before
    assert not [e for e in suite_engine.find_backups(root, str(backups))['entries']
                if e['orphan']]
    assert os.path.isfile(os.path.join(undone['dir'], 'restored.txt'))

    # Apply again, then an equal replacement is a no-op with no new snapshot/undo entry.
    second = apply_textures(root, str(backups), suite_gen4b.build_index(root),
                            [('tex/bc7', src)], oodle=None, **_tx_kw())
    assert second['noop'] is False
    folders_before = sorted(os.listdir(str(backups)))
    entries_before = suite_engine.read_undo(root, str(backups))['entries']
    noop = apply_textures(root, str(backups), suite_gen4b.build_index(root),
                          [('tex/bc7', src)], oodle=None, **_tx_kw())
    assert noop == {'changed': 0, 'noop': True}
    assert sorted(os.listdir(str(backups))) == folders_before
    assert len(suite_engine.read_undo(root, str(backups))['entries']) == len(entries_before)


def test_apply_cancel_before_first_write_leaves_no_backup(tmp_path):
    src = _pattern_png(tmp_path / 'a.png', 8, 8, 0)
    slot = _slot_spec('tex/cancel', w=8, h=8, fmt=0, block=8, guid=G1)
    root, index = _apply_root(tmp_path, [slot])
    backups = tmp_path / 'backups' / 'suite'
    before = {}
    for top, _dirs, names in os.walk(root):
        for name in sorted(names):
            p = os.path.join(top, name)
            with open(p, 'rb') as f:
                before[p] = f.read()
    with pytest.raises(Cancelled) as err:
        apply_textures(root, str(backups), index, [('tex/cancel', src)], oodle=None,
                       cancelled=lambda: True, **_tx_kw())
    assert str(err.value) == 'Cancelled. Nothing was changed.'
    after = {}
    for top, _dirs, names in os.walk(root):
        for name in sorted(names):
            p = os.path.join(top, name)
            with open(p, 'rb') as f:
                after[p] = f.read()
    assert after == before
    assert not os.path.isdir(str(backups)) or not os.listdir(str(backups))


def test_restore_stock_conflict_guard_and_override(tmp_path):
    src = _pattern_png(tmp_path / 'a.png', 8, 8, 0)
    slot = _slot_spec('tex/guard', w=8, h=8, fmt=0, block=8, guid=G1)
    root, index = _apply_root(tmp_path, [slot])
    backups = tmp_path / 'backups' / 'suite'
    stock = bytes(slot['chunk_raw'])
    cas_path = os.path.join(root, DATA_CAS_REL)
    cas_before = os.path.getsize(cas_path)
    apply_textures(root, str(backups), index, [('tex/guard', src)], oodle=None, **_tx_kw())
    applied_chunk = read_slot(root, suite_gen4b.build_index(root), 'tex/guard')['chunk']
    cas_after = os.path.getsize(cas_path)

    # Another tool edits the untouched Patch TOC after Overtime's change.
    patch_toc = os.path.join(root, *PATCH_TOC_REL.split('\\'))
    with open(patch_toc, 'ab') as f:
        f.write(b'\x00')
    tampered = open(patch_toc, 'rb').read()
    with pytest.raises(RestoreConflict) as err:
        suite_engine.restore_stock(root, str(backups), **_tx_kw())
    assert err.value.code == 'restore_conflict'
    assert PATCH_TOC_REL in err.value.changed
    assert PATCH_TOC_REL in str(err.value)
    assert read_slot(root, suite_gen4b.build_index(root), 'tex/guard')['chunk'] == applied_chunk
    assert open(patch_toc, 'rb').read() == tampered
    assert os.path.getsize(cas_path) == cas_after

    result = suite_engine.restore_stock(root, str(backups), override=True, **_tx_kw())
    assert result['tocs_restored'] == 2
    assert result['message'] == 'Put the stock game files back (2 TOC file(s) restored).'
    assert read_slot(root, suite_gen4b.build_index(root), 'tex/guard')['chunk'] == stock
    assert os.path.getsize(cas_path) == cas_before
    assert open(patch_toc, 'rb').read() != tampered
    assert not [e for e in suite_engine.find_backups(root, str(backups))['entries']
                if e['orphan']]


def test_raw_old_texture_replacement_appends_type0_blocks_and_undo(tmp_path):
    zero_res = fake_gen4b.zero_prefixed_raw_res(w=8, h=8, slices=1, fmt_byte=0, block_bytes=8,
                                                chunk_guid=G1)
    raw_chunk = bytes(mip_bytes(8, 8, 8))
    slot = _slot_spec('tex/rawold', w=8, h=8, fmt=0, block=8, guid=G1, raw_res=zero_res,
                      res_stored=zero_res, chunk_raw=raw_chunk, chunk_stored=raw_chunk)
    root, index = _apply_root(tmp_path, [slot])
    src = _pattern_png(tmp_path / 'a.png', 8, 8, 0)
    expected = build_texture(root, index, 'tex/rawold', source=src)
    expected_stored = suite_gen4b.ChunkBlocks.encode_blocks(expected, 262144)
    assert suite_gen4b.ChunkBlocks.decode(expected_stored) == expected

    plan = plan_textures(root, index, [('tex/rawold', src)])
    assert any(data == expected_stored for _cas, data in plan['appended'])

    backups = tmp_path / 'backups' / 'suite'
    cas_path = os.path.join(root, DATA_CAS_REL)
    cas_before = os.path.getsize(cas_path)
    result = apply_textures(root, str(backups), index, [('tex/rawold', src)], oodle=None,
                            **_tx_kw())
    assert result['noop'] is False
    fresh = suite_gen4b.build_index(root)
    assert read_slot(root, fresh, 'tex/rawold')['chunk'] == expected
    undone = suite_engine.undo_last(root, str(backups), **_tx_kw())
    assert undone['ok'] is True
    assert read_slot(root, suite_gen4b.build_index(root), 'tex/rawold')['chunk'] == raw_chunk
    assert os.path.getsize(cas_path) == cas_before


def test_mods_planner_source_layers_apply_undo_and_no_apply_textures(tmp_path, monkeypatch):
    src_a = _pattern_png(tmp_path / 'a.png', 8, 8, 0)
    src_b = _pattern_png(tmp_path / 'b.png', 8, 8, 70)
    src_c = _pattern_png(tmp_path / 'c.png', 8, 8, 140)
    array = _slot_spec('tex/array', w=8, h=8, slices=2, mips=1, fmt=0, block=8, guid=G1)
    single = _slot_spec('tex/single', w=8, h=8, slices=1, mips=1, fmt=0, block=8, guid=G2)
    root, index = _apply_root(tmp_path, [array, single])
    suite_modlib.save_mod({
        'format': 1, 'name': 'Suite textures', 'kind': 'textures',
        'comment': 'Made in the Suite texture browser.',
        'replacements': [
            {'slot': 'tex/array', 'source': src_a, 'layers': {'1': src_b}},
            {'slot': 'tex/single', 'source': src_c},
        ],
        'legacy': [],
    })
    backups = tmp_path / 'backups' / 'suite'

    def must_not_call(*_args, **_kwargs):
        raise AssertionError('mods planner must not call apply_textures')

    monkeypatch.setattr(suite_texture, 'apply_textures', must_not_call)

    def planner(ctx):
        listed = suite_modlib.list_mods()
        plan_apply = suite_modlib.plan_apply(listed, root, ctx['index'])
        return plan_textures(root, ctx['index'], plan_apply['replacements'])

    result = suite_engine.write_transaction(root, str(backups), 'textures',
                                            'Apply 2 replacement(s)', planner,
                                            mod={'name': 'Suite textures'}, **_tx_kw())
    assert result['noop'] is False and result['changed'] >= 1
    fresh = suite_gen4b.build_index(root)
    arr = read_slot(root, fresh, 'tex/array')
    res = arr['res']
    off0 = texture_offset(res, 0, 0)
    assert arr['chunk'][off0:off0 + res.mip_sizes[0]] == suite_bc.encode_image(
        'bc1', suite_image.read_image(src_a)['rgba'], 8, 8)
    off1 = texture_offset(res, 1, 0)
    assert arr['chunk'][off1:off1 + res.mip_sizes[0]] == suite_bc.encode_image(
        'bc1', suite_image.read_image(src_b)['rgba'], 8, 8)
    one = read_slot(root, fresh, 'tex/single')
    assert one['chunk'] == suite_bc.encode_image(
        'bc1', suite_image.read_image(src_c)['rgba'], 8, 8)

    undone = suite_engine.undo_last(root, str(backups), **_tx_kw())
    assert undone['ok'] is True and undone['outcome'] == 'undone'
    fresh2 = suite_gen4b.build_index(root)
    assert read_slot(root, fresh2, 'tex/array')['chunk'] == bytes(array['chunk_raw'])
    assert read_slot(root, fresh2, 'tex/single')['chunk'] == bytes(single['chunk_raw'])
    assert not [e for e in suite_engine.find_backups(root, str(backups))['entries']
                if e['orphan']]


def test_mods_planner_missing_source_no_backup_and_equality_skip(tmp_path):
    src = _pattern_png(tmp_path / 'a.png', 8, 8, 0)
    slot = _slot_spec('tex/same', w=8, h=8, slices=1, mips=1, fmt=0, block=8, guid=G1)
    root, index = _apply_root(tmp_path, [slot], name='missing')
    gone = str(tmp_path / 'gone.png')
    suite_modlib.save_mod({'format': 1, 'name': 'broken', 'kind': 'textures',
                           'replacements': [{'slot': 'tex/same', 'source': gone}], 'legacy': []})
    backups = tmp_path / 'backups' / 'suite'

    def planner(ctx):
        listed = suite_modlib.list_mods()
        base = suite_modlib.plan_apply(listed, root, ctx['index'])
        return plan_textures(root, ctx['index'], base['replacements'])

    with pytest.raises(SuiteError) as err:
        suite_engine.write_transaction(root, str(backups), 'textures',
                                       'Apply 1 replacement(s)', planner, **_tx_kw())
    assert str(err.value) == f'Some files in the mod list are missing: {gone}.'
    assert not os.path.isdir(str(backups)) or not os.listdir(str(backups))

    # Equality skip: stock chunk already equals the source encoding -> no-op, no snapshot.
    rgba = suite_image.read_image(src)['rgba']
    chunk = suite_bc.encode_image('bc1', rgba, 8, 8)
    same_slot = _slot_spec('tex/same', w=8, h=8, slices=1, mips=1, fmt=0, block=8, guid=G1,
                           chunk_raw=chunk, chunk_stored=fake_gen4b.stored_blocks(chunk))
    root2, index2 = _apply_root(tmp_path, [same_slot], name='same')
    suite_modlib.save_mod({'format': 1, 'name': 'broken', 'kind': 'textures',
                           'replacements': [{'slot': 'tex/same', 'source': src}], 'legacy': []})
    backups2 = tmp_path / 'backups2' / 'suite'

    def planner2(ctx):
        listed = suite_modlib.list_mods()
        base = suite_modlib.plan_apply(listed, root2, ctx['index'])
        return plan_textures(root2, ctx['index'], base['replacements'])

    plan = plan_textures(root2, index2, [('tex/same', src)])
    assert plan['changed'] is False
    assert plan['appended'] == [] and plan['toc_writes'] == {}
    result = suite_engine.write_transaction(root2, str(backups2), 'textures',
                                            'Apply 1 replacement(s)', planner2, **_tx_kw())
    assert result == {'changed': 0, 'noop': True}
    assert not os.path.isdir(str(backups2)) or not os.listdir(str(backups2))


def test_superbundles_layout_toc_is_skipped_by_chunk_reads_and_previews(tmp_path):
    # Real NHL 24 roots have game/Data/layout.toc (and game-UPDATE/Patch/layout.toc): the Frostbite superBundles
    # layout shares the 3-byte TOC magic but is not a chunk table. Reading all TOCs for a texture preview used to
    # fail with 'The TOC file is damaged' because layout.toc was parsed as a chunk table.
    slot = _slot_spec('layout/ok', w=8, h=8, slices=1, mips=1, fmt=66, block=16, guid=G1)
    root, _index = _texture_root(tmp_path, [slot])
    layout_path = os.path.join(root, 'game', 'Data', 'layout.toc')
    blob = bytearray(1024)
    blob[0:3] = b'\x00\xd1\xce'
    blob[556:560] = b'\x01\x00\x00\x00'
    blob[560:572] = b'superBundles\x00'
    with open(layout_path, 'wb') as f:
        f.write(blob)
    index = suite_gen4b.build_index(root)
    assert 'game\\Data\\layout.toc' in index['tocs']
    assert suite_gen4b.is_layout_toc(bytes(blob)) is True
    assert suite_gen4b.is_layout_toc(fake_gen4b.toc_bytes()) is False
    # Preview/read path parses only real chunk TOCs and never raises the damaged-TOC error.
    data = read_slot(root, index, 'layout/ok')
    assert data['res'].width == 8 and data['fmt'] == 'bc7'
    preview = preview_png(root, index, 'layout/ok')
    assert preview['png'].startswith(b'\x89PNG\r\n\x1a\n')
    # Write planning also skips layout.toc as a chunk table but keeps its raw bytes for snapshot hashing.
    tocs, raws = suite_gen4b._parse_fresh_tocs(root)
    assert 'game\\Data\\layout.toc' not in tocs
    assert 'game\\Data\\layout.toc' in raws
    assert raws['game\\Data\\layout.toc'] == bytes(blob)


def test_preview_decodes_the_smallest_mip_that_still_fills_the_preview(tmp_path, monkeypatch):
    w = h = 16
    sizes = [mip_bytes(w >> i, h >> i, 8) for i in range(3)]
    chunk = bytearray()
    for i in range(3):
        chunk += suite_bc.encode_image('bc1', bytes((i * 70, 20, 30, 255)) * ((w >> i) * (h >> i)), w >> i, h >> i)
    spec = _slot_spec('tex/mips', w=w, h=h, mips=3, fmt=0, block=8, guid=G1,
                      chunk_raw=bytes(chunk), chunk_stored=fake_gen4b.stored_blocks(bytes(chunk)))
    root, index = _texture_root(tmp_path, [spec])
    assert sum(sizes) == len(chunk)
    seen = []
    real = suite_bc.decode_image
    monkeypatch.setattr(suite_bc, 'decode_image', lambda f, d, ww, hh: (seen.append((ww, hh)), real(f, d, ww, hh))[1])
    # Small preview target: mip 0 is not needed.
    monkeypatch.setattr(suite_texture, 'PREVIEW_MAX_SIDE', 8)
    out = preview_png(root, index, 'tex/mips')
    assert seen == [(8, 8)] and (out['w'], out['h']) == (8, 8)
    assert suite_image.read_image(out['png'])['rgba'] == real('bc1', bytes(chunk[sizes[0]:sizes[0] + sizes[1]]), 8, 8)
    # Default target (640) is larger than the whole texture: stay on mip 0.
    monkeypatch.setattr(suite_texture, 'PREVIEW_MAX_SIDE', 640)
    seen.clear()
    preview_png(root, index, 'tex/mips')
    assert seen == [(16, 16)]
