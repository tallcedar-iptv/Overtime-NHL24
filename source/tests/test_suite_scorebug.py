"""Scorebug engine tests: descriptors, settings, movie block, packs, apply/read, preview and style sourcing."""
import io
import json
import os
import shutil
import pathlib
import re
import struct
import uuid
import zipfile
import zlib

import pytest

import fake_gen4b
from overtime_roster.app import paths, suite_engine, suite_gen4b, suite_image, suite_legacy
from overtime_roster.app import suite_scorebug as sb
from overtime_roster.app.suite_common import SuiteError, guid_le_bytes

GAME_A = sb.GAME_FILES[0]
GAME_B = sb.GAME_FILES[1]


# --- synthetic fixtures (no real game files, no real suite binary) ----------------------------------------------------
def _movie(style='espn', settings='', cfx=True, decoy=False, block_offset=256, tail=b'TAIL'):
    offset = max(16, int(block_offset))
    if decoy:
        head = bytearray(b'#NHL24KIT_CFG#')
        head.extend(b'X' * (offset - 2 - len(head)))
    else:
        head = bytearray((i * 7 + 3) % 256 for i in range(offset - 2))
    assert len(head) == offset - 2
    payload = b'#NHL24KIT_CFG#' + settings.encode('ascii')
    payload += b' ' * (4096 - len(payload))
    body = bytes(head) + b'\x80\x20' + payload + tail
    total = len(body) + 8
    header = (b'CFX\x11' if cfx else b'GFX\x11') + struct.pack('<I', total)
    return header + (zlib.compress(body, 9) if cfx else body)


def _stock_movie():
    header = b'GFX\x11' + struct.pack('<I', 32)
    return header + b'STOCK SCOREBUG MOVIE WITH NO SETTINGS BLOCK'


def _varint(n):
    out = bytearray()
    while True:
        byte = n & 0x7F
        n >>= 7
        out.append(byte | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _raw_deflate(data):
    comp = zlib.compressobj(9, zlib.DEFLATED, -15)
    return comp.compress(bytes(data)) + comp.flush()


def _mini_bundle(path, entries, header_offset=0x100, bundle_id=b'mini-suite'):
    """A tiny synthetic .NET single-file bundle (outer exe layout, pure stdlib)."""
    prepared = []
    for entry in entries:
        data = bytes(entry['data'])
        comp = _raw_deflate(data) if entry.get('compress') else b''
        prepared.append((entry['path'], data, comp))
    manifest_len = 12 + len(_varint(len(bundle_id))) + len(bundle_id) + 40
    for p, _data, _comp in prepared:
        pb = p.encode('utf-8')
        manifest_len += 25 + len(_varint(len(pb))) + len(pb)
    cursor = header_offset + manifest_len
    offsets = []
    for _p, data, comp in prepared:
        offsets.append(cursor)
        cursor += len(comp or data)
    header = bytearray()
    header += struct.pack('<III', 6, 0, len(prepared))
    header += _varint(len(bundle_id)) + bundle_id
    header += struct.pack('<QQQQQ', 0, 0, 0, 0, 1)
    for (p, data, comp), off in zip(prepared, offsets):
        pb = p.encode('utf-8')
        header += struct.pack('<QQQB', off, len(data), len(comp), 0)
        header += _varint(len(pb)) + pb
    assert len(header) == manifest_len
    buf = bytearray(header_offset) + header
    for _p, data, comp in prepared:
        buf += comp if comp else data
    buf += struct.pack('<Q', header_offset) + sb.BUNDLE_SIG
    out = pathlib.Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(bytes(buf))
    return out


def _index_raw(records):
    n = len(records)
    base = 56 * n
    names = bytearray()
    offsets = []
    for rec in records:
        offsets.append(base + len(names))
        names += rec['name'].encode('ascii') + b'\0'
    raw = bytearray(base + len(names))
    raw[base:base + len(names)] = names
    for i, rec in enumerate(records):
        off = i * 56
        struct.pack_into('<q', raw, off, offsets[i])
        struct.pack_into('<q', raw, off + 8, 0)
        struct.pack_into('<q', raw, off + 16, 0)
        struct.pack_into('<q', raw, off + 24, 0)
        struct.pack_into('<q', raw, off + 32, len(rec['raw']))
        raw[off + 40:off + 56] = guid_le_bytes(rec['guid'])
    return bytes(raw)


def _legacy_root(tmp_path, name, files):
    idx_guid = '11111111-2222-3333-4444-555555555555'
    records = []
    data_parts = []
    for i, (file_name, raw) in enumerate(files.items()):
        guid = str(uuid.UUID(int=0x1000 + i))
        raw = bytes(raw)
        records.append({'name': file_name, 'guid': guid, 'raw': raw})
        data_parts.append((guid, raw))
    idx_raw = _index_raw(records)
    parts = [(idx_guid, fake_gen4b.stored_blocks(idx_raw))]
    for guid, raw in data_parts:
        parts.append((guid, fake_gen4b.stored_blocks(raw)))
    cas = bytearray()
    chunks = []
    for guid, stored in parts:
        off = len(cas)
        cas.extend(stored)
        chunks.append({'guid': guid, 'patch': 0, 'catalog': 1, 'cas': 0,
                       'offset': off, 'size': len(stored)})
    toc = fake_gen4b.toc_bytes(chunks=chunks)
    root = fake_gen4b.build_root(tmp_path / name, update=True, patch_layer=True,
                                 data_toc=toc, data_cas=bytes(cas))
    return str(root)


def _facts(root):
    return {'root': str(root), 'shape_ok': True, 'title': 'CUSA37933', 'region': 'us',
            'version': '01.00', 'update': '01.60', 'product_code': 'CUSA37933',
            'game_region': 'us', 'has_update': True, 'patch_layer': True}


def _wk():
    return dict(facts_fn=_facts, processes=lambda: [], program_path=lambda pid: '')


# --- descriptors and settings -----------------------------------------------------------------------------------------
def test_descriptors_counts_and_exact_samples():
    assert len(sb.ESPN_SPECS) == 56
    assert len(sb.PRIME_SPECS) == 52
    assert len(sb.specs('espn')) == 56 and len(sb.specs('prime')) == 52
    assert len({row[1] for row in sb.ESPN_SPECS}) == 56
    assert len({row[1] for row in sb.PRIME_SPECS}) == 52
    by_key = {row[1]: row for row in sb.ESPN_SPECS}
    assert by_key['x'] == ('Position and size', 'x', 'Left edge (px)', 'Number', '56', '0',
                           '1600', '1', 'Distance from the left of a 1920x1080 screen.')
    assert by_key['scale'][4:8] == ('1', '0.5', '2', '0.05')
    assert by_key['cHighlight'][4] == 'F5CF2D'
    assert by_key['lPowerPlay'][3:5] == ('Text', 'POWERPLAY')
    assert by_key['sideHold'][8] == 'How long goal and player info stays up.'
    assert by_key['shotsHold'][8] == ''
    prime = {row[1]: row for row in sb.PRIME_SPECS}
    assert prime['showWatermark'][2] == 'NHL | prime corner logo'
    assert prime['clockW'][4:8] == ('162', '110', '260', '1')
    assert prime['showShots'][3:5] == ('Flag', '0')
    assert prime['lPowerPlay'][4] == 'POWER PLAY'
    assert prime['cPrimeBlue'][4] == '1A8CFF'
    assert prime['sPPTime'][4:8] == ('27', '12', '50', '1')
    assert [s['id'] for s in sb.styles()] == ['ea', 'espn', 'prime']
    assert sb.style_name('ea') == 'EA default' and sb.is_default_style('ea')
    assert sb.style_name('espn') == 'ESPN+'
    assert sb.style_name('prime') == 'NHL on Prime Video'
    assert sb.style_movie_name('espn') == 'score_clock_espn.gfx'
    with pytest.raises(SuiteError) as err:
        sb.style_info('nope')
    assert str(err.value) == 'That scorebug style is not one of the Overtime scorebug options.'
    with pytest.raises(SuiteError):
        sb.Settings('ea')
    with pytest.raises(SuiteError):
        sb.specs('ea')
    descs = sb.descriptors('espn')
    assert len(descs) == 56 and descs[0]['key'] == 'x' and descs[0]['kind'] == 'Number'
    groups = sb.setting_groups('espn')
    assert [g['group'] for g in groups][0] == 'Position and size'
    assert sum(len(g['items']) for g in groups) == 56
    assert groups[0]['items'][0]['changed'] is False
    assert len(sb.fallback_teams()) == 32
    assert [t['name'] for t in sb.fallback_teams() if t['abbr'] == 'UTA'] == ['Utah Mammoth']


def test_normalise_each_kind_and_settings_behaviour(tmp_path):
    x_spec = {row[1]: row for row in sb.ESPN_SPECS}['x']
    alpha_spec = {row[1]: row for row in sb.ESPN_SPECS}['ppLogoAlpha']
    scale_spec = {row[1]: row for row in sb.ESPN_SPECS}['scale']
    # Colour: #, 0x, zero-pad, uppercase, invalid keeps current.
    assert sb.normalise('Colour', '#abc', {'default': '131313'}) == '000ABC'
    assert sb.normalise('Colour', '0x12ab', {'default': '131313'}) == '0012AB'
    assert sb.normalise('Colour', ' abcdef ', {'default': '131313'}) == 'ABCDEF'
    assert sb.normalise('Colour', 'zz', {'default': '131313'}, current='112233') == '112233'
    assert sb.normalise('Colour', '1234567', {'default': '131313'}, current='112233') == '112233'
    assert sb.normalise('Colour', '', {'default': '131313'}, current='112233') == '112233'
    # Number: clamp, snap, format, non-finite/parse error keeps current.
    assert sb.normalise('Number', '75.2', x_spec) == '75'
    assert sb.normalise('Number', '-5', x_spec) == '0'
    assert sb.normalise('Number', '9999', x_spec) == '1600'
    assert sb.normalise('Number', '0.555', scale_spec) == '0.55'
    assert sb.normalise('Number', '0.284', alpha_spec) == '0.28'
    for bad in ('abc', 'nan', 'inf', '-inf', ''):
        assert sb.normalise('Number', bad, x_spec, current='42') == '42'
    # Flag: only 1/true/True are on.
    for yes in ('1', 'true', 'True'):
        assert sb.normalise('Flag', yes, x_spec) == '1'
    for no in ('0', 'false', 'TRUE', 'yes', ''):
        assert sb.normalise('Flag', no, x_spec) == '0'
    # Text: uppercase, filter ;=| and non-printable, empty -> default.
    text_spec = {'default': 'POWERPLAY'}
    assert sb.normalise('Text', ' power play ', text_spec) == ' POWER PLAY '
    assert sb.normalise('Text', 'a;b=c|d\n', text_spec) == 'ABCD'
    assert sb.normalise('Text', ';;==||\n', text_spec) == 'POWERPLAY'

    s = sb.Settings('espn')
    assert s.changed_count == 0
    assert s.set('x', '100') == '100' and s.values == {'x': '100'}
    assert s.set('x', '56') == '56' and s.values == {}
    assert s.set('unknownKey', '1') is None
    assert s.set('scale', '0.555') == '0.55' and s.get('scale') == '0.55'
    assert s.changed_count == 1
    assert s.set_team_colour('uta', '#6cace4', '0x010101') is True
    assert s.team_colours == [['UTA', '6CACE4', '010101']]
    assert s.set_team_colour('TOOLONG', '112233', '445566') is True
    assert s.team_colours[-1][0] == 'TOOL'
    assert s.set_team_colour('UTA', '', '') is False
    assert all(c[0] != 'UTA' for c in s.team_colours)
    assert s.set_team_colour('TOR', 'zzz', 'FFFFFF') is False
    assert all(c[0] != 'TOR' for c in s.team_colours)
    assert s.colour_for('tool') == ('112233', '445566')

    # Stored JSON roundtrip and atomic persistence.
    s.set('x', '100')
    s.set('cClock', '#112233')
    text = sb.settings_to_json(s)
    obj = json.loads(text)
    assert obj['Style'] == 'espn' and obj['Values']['x'] == '100'
    assert obj['TeamColours'] == [['TOOL', '112233', '445566']]
    loaded = sb.settings_from_json('espn', text)
    assert loaded.values == s.values and loaded.team_colours == s.team_colours
    saved = sb.save_settings(s, tmp_path / 'espn.json')
    assert pathlib.Path(saved).is_file()
    reloaded = sb.load_settings('espn', saved)
    assert reloaded.values == s.values and reloaded.team_colours == s.team_colours
    assert sb.load_settings('espn', tmp_path / 'missing.json').values == {}
    s.reset()
    assert s.values == {} and s.team_colours == []


def test_settings_string_roundtrip_colours_teamcolors_unknowns():
    s = sb.Settings('espn')
    s.set('x', '100')
    s.set('scale', '0.555')
    s.set('cClock', '#112233')
    s.set('lPowerPlay', 'power play')
    s.set_team_colour('uta', '6cace4', '010101')
    s.set_team_colour('tor', '#003e7e', 'ffffff')
    text = sb.settings_string(s)
    assert text == ('x=100;scale=0.55;cClock=0x112233;lPowerPlay=POWER PLAY;'
                    'teamColors=UTA:6CACE4:010101|TOR:003E7E:FFFFFF')
    back = sb.from_settings_string('espn', text)
    assert back.values == s.values and back.team_colours == s.team_colours
    assert sb.settings_string(back) == text
    parsed = sb.from_settings_string('espn', 'bogus=1;x=nan;scale=7;cClock=0xabc;teamColors=bad;A:1:2')
    assert parsed.get('x') == '56' and parsed.get('scale') == '2'
    assert parsed.get('cClock') == '000ABC'
    assert parsed.team_colours == []
    assert sb.settings_string(sb.Settings('espn')) == ''
    # Non-finite keeps the current stored value when present.
    stored = sb.Settings('espn')
    stored.set('x', '120')
    stored.set('x', 'inf')
    assert stored.get('x') == '120'


# --- movie settings block ---------------------------------------------------------------------------------------------
def test_movie_unpack_variants_errors_and_find_block_decoy():
    espn = _movie('espn', 'x=100', cfx=True)
    header, body = sb.unpack_movie(espn)
    assert header[:3] == b'CFX' and len(header) == 8
    assert b'#NHL24KIT_CFG#' in body
    gfx = _movie('espn', 'x=50', cfx=False)
    header_g, body_g = sb.unpack_movie(gfx)
    assert header_g[:3] == b'GFX' and body_g == gfx[8:]
    cws = b'CWS\x11' + struct.pack('<I', 0) + zlib.compress(_movie('espn', '', cfx=False)[8:], 9)
    header_c, body_c = sb.unpack_movie(cws)
    assert header_c[:3] == b'CWS' and b'#NHL24KIT_CFG#' in body_c
    fws = b'FWS\x11' + struct.pack('<I', 0) + body_g
    header_f, body_f = sb.unpack_movie(fws)
    assert header_f[:3] == b'FWS' and body_f == body_g

    with pytest.raises(SuiteError) as err:
        sb.unpack_movie(b'NOPE' + b'\x00' * 20)
    assert str(err.value) == 'Not a Scaleform/Flash movie.'
    with pytest.raises(SuiteError) as err:
        sb.unpack_movie(b'ABC')
    assert str(err.value) == 'Not a Scaleform/Flash movie.'
    with pytest.raises(SuiteError) as err:
        sb.unpack_movie(b'CFX\x11\x00')
    assert str(err.value) == 'This movie could not be unpacked; it may be damaged.'
    with pytest.raises(SuiteError) as err:
        sb.unpack_movie(b'CFX\x11\x00\x00\x00\x00' + b'not zlib data')
    assert str(err.value) == 'This movie could not be unpacked; it may be damaged.'

    # Decoy marker without the 0x80 0x20 prefix before the real block is skipped (m12).
    decoy = _movie('espn', 'x=100', cfx=False, decoy=True)
    _h, dbody = sb.unpack_movie(decoy)
    assert dbody.find(b'#NHL24KIT_CFG#') == 0
    assert sb.find_block(dbody) == 256
    assert sb.read_settings(decoy) == 'x=100'
    assert sb.write_settings(decoy, 'x=200')
    assert sb.read_settings(sb.write_settings(decoy, 'x=200')) == 'x=200'
    # A marker too close to the end is not a block.
    short_body = b'X' * 20 + b'\x80\x20#NHL24KIT_CFG#' + b' ' * 100
    assert sb.find_block(short_body) == -1


def test_movie_read_write_padding_recompress_errors_and_fingerprint():
    base = _movie('espn', 'x=100', cfx=True)
    assert sb.read_settings(base) == 'x=100'
    text = 'x=200;cClock=0x112233'
    built = sb.write_settings(base, text)
    assert built[:3] == b'CFX'
    assert sb.read_settings(built) == text
    _h, body = sb.unpack_movie(built)
    pos = sb.find_block(body)
    assert pos == 256
    assert body[pos:pos + 14] == b'#NHL24KIT_CFG#'
    assert body[pos + 14:pos + 14 + len(text)] == text.encode('ascii')
    assert body[pos + 14 + len(text):pos + 4096].strip(b' ') == b''

    # GFX/FWS stay raw (not zlib-compressed).
    gfx = _movie('espn', 'x=100', cfx=False)
    built_g = sb.write_settings(gfx, text)
    assert built_g[:3] == b'GFX'
    assert len(built_g) == len(gfx)
    assert sb.read_settings(built_g) == text
    assert built_g[8:] == _movie('espn', 'x=100', cfx=False)[8:][:256 - 2] + b'\x80\x20' + \
        (b'#NHL24KIT_CFG#' + text.encode('ascii')).ljust(4096, b' ') + b'TAIL'

    # Errors: no block, ASCII refusal, length refusal, missing block.
    stock = _stock_movie()
    with pytest.raises(SuiteError) as err:
        sb.read_settings(stock)
    assert str(err.value) == ('This movie has no scorebug settings block '
                              '(it is not one of the custom scorebugs).')
    with pytest.raises(SuiteError) as err:
        sb.write_settings(stock, 'x=1')
    assert str(err.value) == ('This movie has no scorebug settings block '
                              '(it is not one of the custom scorebugs).')
    with pytest.raises(SuiteError) as err:
        sb.write_settings(base, 'x=1\n')
    assert str(err.value) == 'Scorebug settings must be plain ASCII text.'
    with pytest.raises(SuiteError) as err:
        sb.write_settings(base, 'x=é')
    assert str(err.value) == 'Scorebug settings must be plain ASCII text.'
    too_long = 'a' * 4083
    with pytest.raises(SuiteError) as err:
        sb.write_settings(base, too_long)
    assert str(err.value) == 'Scorebug settings are too long (4097 of 4096 characters).'
    assert sb.read_settings(sb.write_settings(base, 'a' * 4082)) == 'a' * 4082

    # Fingerprint ignores the 4096 block bytes (so settings edits keep the same fingerprint).
    f0 = sb.fingerprint(base)
    f1 = sb.fingerprint(sb.write_settings(base, 'x=200;cClock=0x112233'))
    f2 = sb.fingerprint(sb.write_settings(base, ''))
    assert f0 == f1 == f2 and len(f0) == 64
    changed_tail = _movie('espn', 'x=100', cfx=True, tail=b'OTHER')
    assert sb.fingerprint(changed_tail) != f0
    assert sb.fingerprint(sb.write_settings(gfx, text)) == sb.fingerprint(gfx)


# --- packs ------------------------------------------------------------------------------------------------------------
def test_pack_write_read_roundtrip_preview_and_mods(tmp_path):
    settings = sb.Settings('prime')
    settings.set('x', '99')
    settings.set('cClock', '#0d0e11')
    settings.set_team_colour('uta', '6cace4', '010101')
    preview = sb.render_preview('prime', settings)
    mods = [{'Kind': 'texture', 'Name': 'slot', 'Data': {'a': 1}}]
    path = tmp_path / 'my-pack.nhl24bug'
    manifest = sb.pack_write(path, 'My Pack', 'Tester', 'prime', settings,
                             preview_png=preview, mods=mods)
    assert manifest['Format'] == 1 and manifest['Scorebug']['Style'] == 'prime'
    assert re.fullmatch(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}', manifest['Created'])
    assert not pathlib.Path(str(path) + '.ot24-tmp').exists()
    with zipfile.ZipFile(path, 'r') as zf:
        names = zf.namelist()
        assert names == ['pack.json', 'preview.png']
        assert zf.getinfo('pack.json').compress_type == zipfile.ZIP_DEFLATED
        assert zf.getinfo('preview.png').compress_type == zipfile.ZIP_STORED
        obj = json.loads(zf.read('pack.json').decode('utf-8'))
        assert list(obj.keys()) == ['Format', 'Name', 'Author', 'Created', 'Scorebug', 'Mods']
        assert obj['Scorebug']['Values'] == {'x': '99'}
    got = sb.pack_read(path)
    assert got['name'] == 'My Pack' and got['author'] == 'Tester'
    assert got['style'] == 'prime' and got['format'] == 1
    assert got['settings'].values == settings.values
    assert got['settings'].team_colours == settings.team_colours
    assert got['preview_png'] == preview and got['mods'] == mods
    assert sb.pack_read(path.read_bytes(), filename='Ignored')['name'] == 'My Pack'
    # Imported Mods survive re-export (m17), and default export names follow the style name.
    assert sb.default_export_name('espn') == 'ESPN Plus scorebug.nhl24bug'
    assert sb.default_export_name('prime') == 'NHL on Prime Video scorebug.nhl24bug'
    again = tmp_path / sb.default_export_name('prime')
    sb.pack_write(again, got['name'], got['author'], got['style'], got['settings'],
                  preview_png=got['preview_png'], mods=got['mods'])
    reread = sb.pack_read(again)
    assert reread['mods'] == mods and reread['preview_png'] == preview


def test_pack_read_errors_format_name_style_normalisation_and_caps(tmp_path, monkeypatch):
    def zip_bytes(entries):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
            for name, data in entries:
                zf.writestr(name, data)
        return buf.getvalue()

    with pytest.raises(SuiteError) as err:
        sb.pack_read(zip_bytes([('other.txt', b'hi')]))
    assert str(err.value) == 'This is not a scorebug pack (no pack.json).'
    with pytest.raises(SuiteError) as err:
        sb.pack_read(b'not a zip file')
    assert str(err.value) == 'This is not a scorebug pack (no pack.json).'
    with pytest.raises(SuiteError) as err:
        sb.pack_read(zip_bytes([('pack.json', b'')]))
    assert str(err.value) == 'pack.json is empty.'
    for bad in (b'{', b'[]', b'not json'):
        with pytest.raises(SuiteError) as err:
            sb.pack_read(zip_bytes([('pack.json', bad)]))
        assert str(err.value) == "This scorebug pack's pack.json could not be read."
    for bad_obj in ({'Name': 'x'}, {'Format': '1'}, {'Format': 1.0}, {'Format': True}):
        with pytest.raises(SuiteError) as err:
            sb.pack_read(zip_bytes([('pack.json', json.dumps(bad_obj).encode())]))
        assert str(err.value) == "This scorebug pack's pack.json could not be read."
    with pytest.raises(SuiteError) as err:
        sb.pack_read(zip_bytes([('pack.json', json.dumps({'Format': 2}).encode())]))
    assert str(err.value) == 'This pack has format 2; Overtime reads format 1.'
    # Formats 0 and 1 are read; missing Name falls back to the file name without extension.
    body = {'Format': 0, 'Scorebug': {
        'Style': 'unknown-style',
        'Values': {'x': '100.4', 'scale': 'nan', 'unknown': '1', 'cFlag': 'true'},
        'TeamColours': [['uta', '#6cace4', '010101'], ['BAD'], ['X', 'zz', '111111']],
    }}
    pack_path = tmp_path / 'No Name Pack.nhl24bug'
    pack_path.write_bytes(zip_bytes([('pack.json', json.dumps(body).encode())]))
    got = sb.pack_read(pack_path)
    assert got['name'] == 'No Name Pack' and got['format'] == 0
    assert got['style'] == 'espn'
    assert got['settings'].values == {'x': '100'}
    assert got['settings'].team_colours == [['UTA', '6CACE4', '010101']]
    assert got['preview_png'] is None and got['mods'] == []
    assert sb.pack_read(zip_bytes([('pack.json', json.dumps({'Format': 1}).encode())]),
                        filename='Bytes Pack')['name'] == 'Bytes Pack'

    # preview.png only read when 0 < size < current cap (8 MiB by default).
    def with_preview(data):
        return sb.pack_read(zip_bytes([('pack.json', json.dumps({'Format': 1}).encode()),
                                       ('preview.png', data)]))['preview_png']

    assert with_preview(b'') is None
    monkeypatch.setattr(sb, 'PREVIEW_READ_CAP', 10)
    assert with_preview(b'123456789') == b'123456789'
    assert with_preview(b'1234567890') is None


# --- apply / read game / rollback -------------------------------------------------------------------------------------
def test_read_game_reports_progress_and_honours_cancel(tmp_path):
    from overtime_roster.app.suite_common import Cancelled
    stock = _stock_movie()
    root = _legacy_root(tmp_path, 'cancel-game', {GAME_A: stock, GAME_B: stock})
    idx = suite_gen4b.build_index(root)
    seen = []
    state = sb.read_game(root, idx, ['espn'], progress=lambda text, done, total: seen.append((text, done, total)))
    assert state['state'] == 'stock' and any('scorebug movie' in t.lower() for t, _d, _n in seen)
    with pytest.raises(Cancelled):
        sb.read_game(root, idx, ['espn'], cancelled=lambda: True)


def test_apply_read_game_states_and_rollback(tmp_path, monkeypatch):
    # none: no legacy index records.
    empty_root = fake_gen4b.build_root(tmp_path / 'empty', update=True, patch_layer=True)
    empty_idx = suite_gen4b.build_index(str(empty_root))
    assert sb.read_game(str(empty_root), empty_idx, ['espn', 'prime']) == {'state': 'none'}

    stock = _stock_movie()
    root = _legacy_root(tmp_path, 'game', {GAME_A: stock, GAME_B: stock})
    idx = suite_gen4b.build_index(root)
    assert sb.read_game(root, idx, ['espn', 'prime']) == {
        'state': 'stock', 'text': "The game's own scorebug is in the game files."}

    style_dir = tmp_path / 'styles'
    style_dir.mkdir()
    espn_movie = _movie('espn', '', cfx=True)
    (style_dir / 'score_clock_espn.gfx').write_bytes(espn_movie)
    settings = sb.Settings('espn')
    settings.set('x', '120')
    settings.set('cClock', '#112233')
    settings.set_team_colour('UTA', '6cace4', '010101')
    backups = tmp_path / 'backups'
    res = sb.apply(root, idx, 'espn', settings, espn_movie, backups_dir=str(backups), **_wk())
    assert res['changed'] >= 1 and res['noop'] is False
    assert res['style'] == 'espn' and res['settings_length'] == len(sb.settings_string(settings))
    built = sb.write_settings(espn_movie, sb.settings_string(settings))
    assert res['bytes'] == len(built)
    fresh = suite_gen4b.build_index(root)
    assert suite_legacy.read_legacy(root, fresh, GAME_A, oodle=None) == built
    assert suite_legacy.read_legacy(root, fresh, GAME_B, oodle=None) == built
    assert sb.read_settings(built) == sb.settings_string(settings)
    state = sb.read_game(root, fresh, ['espn', 'prime'], str(style_dir))
    assert state == {
        'state': 'custom', 'style': 'espn', 'changed': 2, 'settings': sb.settings_string(settings),
        'text': 'In the game now: ESPN+, 2 changed setting(s).', 'current': True,
    }
    other_dir = tmp_path / 'styles2'
    other_dir.mkdir()
    unknown = sb.read_game(root, fresh, ['espn', 'prime'], str(other_dir))
    assert unknown['state'] == 'custom' and unknown['style'] == ''
    assert unknown['changed'] == 2 and unknown['settings'] == sb.settings_string(settings)
    assert unknown['text'] == 'In the game now: a custom scorebug Overtime has no style movie for.'
    assert any(backups.iterdir())
    assert len(suite_engine.read_undo(root, str(backups))['entries']) == 1

    # Re-applying identical settings is a no-op refusal.
    with pytest.raises(SuiteError) as err:
        sb.apply(root, fresh, 'espn', settings, espn_movie, backups_dir=str(backups), **_wk())
    assert str(err.value) == 'The game already has this scorebug movie. Nothing was changed.'
    assert err.value.code == 'noop'

    # No-block style movie is refused before any write/backup.
    root_nb = _legacy_root(tmp_path, 'noblock', {GAME_A: stock, GAME_B: stock})
    idx_nb = suite_gen4b.build_index(root_nb)
    backups_nb = tmp_path / 'backups_nb'
    with pytest.raises(SuiteError) as err:
        sb.apply(root_nb, idx_nb, 'espn', sb.Settings('espn'), stock,
                 backups_dir=str(backups_nb), **_wk())
    assert str(err.value) == ('This movie has no scorebug settings block '
                              '(it is not one of the custom scorebugs).')
    assert not backups_nb.exists()
    assert suite_legacy.read_legacy(root_nb, idx_nb, GAME_A, oodle=None) == stock

    # Injected failure after the CAS append rolls back both game files.
    root_rb = _legacy_root(tmp_path, 'rollback', {GAME_A: stock, GAME_B: stock})
    idx_rb = suite_gen4b.build_index(root_rb)
    backups_rb = tmp_path / 'backups_rb'
    orig_append = suite_engine.append_cas

    def fail_after(path, data):
        orig_append(path, data)
        raise RuntimeError('injected scorebug append failure')

    monkeypatch.setattr(suite_engine, 'append_cas', fail_after)
    with pytest.raises(SuiteError) as err:
        sb.apply(root_rb, idx_rb, 'espn', settings, espn_movie, backups_dir=str(backups_rb), **_wk())
    monkeypatch.setattr(suite_engine, 'append_cas', orig_append)
    assert str(err.value).endswith('The stock files were put back.')
    assert suite_legacy.read_legacy(root_rb, suite_gen4b.build_index(root_rb), GAME_A, oodle=None) == stock
    assert suite_legacy.read_legacy(root_rb, suite_gen4b.build_index(root_rb), GAME_B, oodle=None) == stock
    folder = next(backups_rb.iterdir())
    assert (folder / 'restored.txt').is_file() and not (folder / 'pending.txt').exists()
    assert suite_engine.read_undo(root_rb, str(backups_rb))['entries'] == []


# --- preview PNG ------------------------------------------------------------------------------------------------------
def test_render_preview_png_deterministic_transparent_and_small():
    assert sb.PREVIEW_NOTE == ("Rough layout preview drawn by Overtime; the game's own scorebug movie "
                               "draws the real one.")
    settings = sb.Settings('espn')
    settings.set_team_colour('UTA', '6cace4', '010101')
    teams = {'away': {'abbr': 'TOR', 'primary': '003E7E', 'secondary': 'FFFFFF'},
             'home': {'abbr': 'UTA', 'primary': 'FFFFFF', 'secondary': '111111'}}
    png1 = sb.render_preview('espn', settings, teams)
    png2 = sb.render_preview('espn', settings, teams)
    assert png1 == png2 and png1[:8] == b'\x89PNG\r\n\x1a\n'
    assert len(png1) < 50 * 1024
    img = suite_image.read_image(png1)
    # Preview is trimmed around the drawn bug (with the offset kept) so the card shows it large and legible.
    assert img['w'] == 552 and img['h'] == 190
    rgba = img['rgba']
    assert len(rgba) == img['w'] * img['h'] * 4
    assert rgba[3] == 0                                      # corner transparent
    assert any(rgba[i * 4 + 3] for i in range(0, len(rgba) // 4))   # something drawn
    settings.set('x', '100')
    png_moved = sb.render_preview('espn', settings, teams)
    assert png_moved != png1
    img_moved = suite_image.read_image(png_moved)
    assert img_moved['w'] == img['w'] + 44 and img_moved['h'] == img['h']

    prime = sb.Settings('prime')
    png_prime = sb.render_preview('prime', prime, teams)
    assert png_prime[:8] == b'\x89PNG\r\n\x1a\n' and len(png_prime) < 50 * 1024
    assert png_prime != png1
    img_p = suite_image.read_image(png_prime)
    assert img_p['w'] == 488 and img_p['h'] == 167
    assert img_p['rgba'][3] == 0
    # List/None teams and raw-values dict also work deterministically.
    assert sb.render_preview('espn', settings) == sb.render_preview('espn', settings, None)
    assert sb.render_preview('espn', {'x': '80'}, None) == sb.render_preview('espn', {'x': '80'}, None)


# --- style movie sourcing from the user's own CenterIceModdingSuite.exe bundle and game legacy -------------------------
def test_bundle_parser_extracts_style_movies_and_sourcing_caches(tmp_path, monkeypatch):
    monkeypatch.setattr(sb, 'BUNDLED_STYLE_DIR', str(tmp_path / 'no-bundled'))
    espn_movie = _movie('espn', '', cfx=True, tail=b'ESPN-ENTRY')
    prime_movie = _movie('prime', '', cfx=False, tail=b'PRIME-ENTRY')
    exe = _mini_bundle(tmp_path / 'CenterIceModdingSuite.exe', [
        {'path': 'data/scorebug/score_clock_espn.gfx', 'data': espn_movie, 'compress': True},
        {'path': 'data/scorebug/score_clock_prime.gfx', 'data': prime_movie, 'compress': False},
        {'path': 'Suite.Scorebug.dll', 'data': b'assembly-bytes', 'compress': False},
    ], header_offset=0x200)
    entries = sb.bundle_entries(str(exe))
    assert len(entries) == 3
    assert {e['path'] for e in entries} >= {'data/scorebug/score_clock_espn.gfx',
                                            'data/scorebug/score_clock_prime.gfx'}
    assert sb.extract_bundle_entry(str(exe), 'data/scorebug/score_clock_espn.gfx') == espn_movie
    assert sb.extract_bundle_entry(str(exe), 'data\\scorebug\\score_clock_prime.gfx') == prime_movie
    assert sb.extract_bundle_entry(str(exe), 'data/scorebug/missing.gfx') is None
    not_bundle = tmp_path / 'not-a-suite.exe'
    not_bundle.write_bytes(b'MZ' + b'\x00' * 200)
    assert sb.bundle_entries(str(not_bundle)) == []
    assert sb.extract_bundle_entry(str(not_bundle), 'data/scorebug/score_clock_espn.gfx') is None
    assert sb.candidate_suite_exes(str(exe), dirs=[], env={}) == [os.path.abspath(str(exe))]

    cache_path = pathlib.Path(paths.app_path('suite', 'scorebug', 'score_clock_espn.gfx'))
    # Explicit exe path: extracts, validates, caches under app data suite/scorebug.
    res = sb.source_style_movie('espn', explicit=str(exe), dirs=[], env={})
    assert res['ok'] is True and res['path'] == str(cache_path)
    assert cache_path.read_bytes() == espn_movie
    tpl = sb.template('espn', dirs=[], env={})
    assert tpl['ok'] is True and tpl['exists'] is True
    assert tpl['path'] == str(cache_path)
    assert tpl['note'] == 'Your own score_clock_espn.gfx is used to write the scorebug to the game.'
    assert tpl['problem'] == ''
    # Cache hit avoids touching the source again.
    res_cache = sb.source_style_movie('espn', explicit=None, dirs=[], env={})
    assert res_cache['ok'] is True and res_cache['source'] == 'cache'
    # A second call with a modified exe still returns the valid cache first.
    assert sb.load_style_movie('espn', explicit=None, dirs=[], env={}) == espn_movie

    # Env path works (clear the cache first) and a folder path finds the exe inside.
    cache_path.unlink()
    res_env = sb.source_style_movie('espn', dirs=[], env={'OT24_CENTRE_ICE_SUITE': str(exe)})
    assert res_env['ok'] is True and cache_path.read_bytes() == espn_movie
    res_folder = sb.source_style_movie('prime', dirs=[str(tmp_path)], env={})
    prime_cache = pathlib.Path(paths.app_path('suite', 'scorebug', 'score_clock_prime.gfx'))
    assert res_folder['ok'] is True and res_folder['source'] == 'suite'
    assert prime_cache.read_bytes() == prime_movie

    # A source in a Centre Ice/app folder is reported honestly before the first apply (without caching).
    cache_path.unlink()
    tpl_source = sb.template('espn', dirs=[str(tmp_path)], env={})
    assert tpl_source['ok'] is True and tpl_source['exists'] is True
    assert tpl_source['path'] == str(exe)
    assert 'your own mod suite files' in tpl_source['note'] and tpl_source['problem'] == ''
    assert not cache_path.exists()

    # Missing optional inputs give the plain sourced message (bundled style movies disabled in this test).
    fresh_cache = tmp_path / 'fresh-cache'
    missing = sb.source_style_movie('espn', explicit=None, dirs=[], env={},
                                    cache_dir=str(fresh_cache))
    assert missing['ok'] is False and missing['problem'] == sb.STYLE_MOVIE_MISSING
    assert not fresh_cache.exists()
    with pytest.raises(SuiteError) as err:
        sb.load_style_movie('espn', explicit=None, dirs=[], env={}, cache_dir=str(tmp_path / 'nope'))
    assert str(err.value) == sb.STYLE_MOVIE_MISSING
    assert sb.STYLE_MOVIE_MISSING == (
        'The scorebug style movie could not be found. Reinstall Overtime or put score_clock_espn.gfx / '
        'score_clock_prime.gfx in the Suite style folder, then try again.')

    # Template states: missing file and file without a block have exact plain messages.
    empty_dir = tmp_path / 'empty-styles'
    empty_dir.mkdir()
    prime_cache = pathlib.Path(paths.app_path('suite', 'scorebug', 'score_clock_prime.gfx'))
    for leftover in (cache_path, prime_cache):
        if leftover.exists():
            leftover.unlink()
    tpl_missing = sb.template('prime', str(empty_dir), dirs=[], env={})
    assert set(tpl_missing) == {'path', 'exists', 'ok', 'problem', 'note', 'source'}
    assert tpl_missing['exists'] is False and tpl_missing['ok'] is False
    assert tpl_missing['problem'] == sb.TEMPLATE_NOTE_GAME
    (empty_dir / 'score_clock_prime.gfx').write_bytes(_stock_movie())
    tpl_nb = sb.template('prime', str(empty_dir), dirs=[], env={})
    assert tpl_nb['exists'] is True and tpl_nb['ok'] is False
    assert tpl_nb['problem'] == (
        'The scorebug movie for NHL on Prime Video has no settings block. Choose '
        'score_clock_prime.gfx from a bundled/custom scorebug.')
    (empty_dir / 'score_clock_espn.gfx').write_bytes(espn_movie)
    tpl_ok = sb.template('espn', str(empty_dir), dirs=[], env={})
    assert tpl_ok['ok'] is True and tpl_ok['problem'] == ''

    # Movie decompression/read are bounded (bounded failure instead of exhausting memory).
    with monkeypatch.context() as m:
        m.setattr(sb, 'MAX_MOVIE_EXTRACT', 1024)
        big = _movie('espn', '', cfx=True, block_offset=1024, tail=b'Z' * 4096)
        with pytest.raises(SuiteError) as err:
            sb.unpack_movie(big)
        assert str(err.value) == sb.MSG_MOVIE_DAMAGED
        big_file = tmp_path / 'big.gfx'
        big_file.write_bytes(b'GFX\x11' + b'X' * 2048)
        assert sb._read_movie_file(str(big_file)) is None

    # Fallback to game legacy when no suite exe is available and the game movie has a block.
    legacy_movie = _movie('espn', '', cfx=False, tail=b'GAME-LEGACY')
    scene = _legacy_root(tmp_path, 'legacy-scene', {GAME_A: legacy_movie, GAME_B: legacy_movie})
    scene_idx = suite_gen4b.build_index(scene)
    legacy_cache = tmp_path / 'legacy-cache'
    res_game = sb.source_style_movie('espn', explicit=None, dirs=[], env={},
                                     cache_dir=str(legacy_cache), game_root=scene, index=scene_idx)
    assert res_game['ok'] is True and res_game['source'] == 'game'
    assert pathlib.Path(res_game['path']).read_bytes() == legacy_movie

    # Stock game legacy movie (no block) is not treated as a style movie.
    stock_scene = _legacy_root(tmp_path, 'legacy-stock', {GAME_A: _stock_movie(), GAME_B: _stock_movie()})
    stock_idx = suite_gen4b.build_index(stock_scene)
    res_stock = sb.source_style_movie('espn', explicit=None, dirs=[], env={},
                                      cache_dir=str(tmp_path / 'stock-cache'),
                                      game_root=stock_scene, index=stock_idx)
    assert res_stock['ok'] is False and res_stock['problem'] == sb.STYLE_MOVIE_MISSING


def test_bundled_style_movies_are_shipped_and_default(tmp_path):
    expected = {
        'espn': ('score_clock_espn.gfx', 163258,
                 '3ee81974290f930b4c655adbddff73704ea3d615c36a1ac6344352f9459fb3e9'),
        'prime': ('score_clock_prime.gfx', 184884,
                  'f785e9adc5044081a2c2f7bd84980fda694dcbb7d912a087efd68149d6ae4ff8'),
    }
    for sid, (name, size, sha) in expected.items():
        path = pathlib.Path(sb._bundled_movie_path(sid))
        assert path.is_file() and path.name == name and path.stat().st_size == size
        assert sb._valid_style_movie(path.read_bytes())
        assert __import__('hashlib').sha256(path.read_bytes()).hexdigest() == sha
        cache_dir = tmp_path / ('cache-' + sid)
        res = sb.source_style_movie(sid, explicit=None, dirs=[], env={}, cache_dir=str(cache_dir))
        assert res['ok'] is True and res['source'] == 'bundled'
        assert pathlib.Path(res['path']) == path
        assert not cache_dir.exists()
        tpl = sb.template(sid, dirs=[], env={})
        assert tpl == {'path': str(path), 'exists': True, 'ok': True, 'problem': '',
                       'note': sb.TEMPLATE_NOTE_BUNDLED.format(id=sid), 'source': 'bundled'}
    # A style folder still overrides the bundled movie.
    override = tmp_path / 'override'
    override.mkdir()
    custom = _movie('espn', '', cfx=True, tail=b'CUSTOM-OVERRIDE')
    (override / 'score_clock_espn.gfx').write_bytes(custom)
    res_override = sb.source_style_movie('espn', explicit=None, style_dir=str(override),
                                         dirs=[], env={}, cache_dir=str(tmp_path / 'no-cache'))
    assert res_override['ok'] is True and res_override['source'] == 'folder'
    assert pathlib.Path(res_override['path']).read_bytes() == custom


def _tagged_stock(tag):
    body = b'STOCK SCOREBUG MOVIE WITH NO SETTINGS BLOCK ' + tag
    return b'GFX\x11' + struct.pack('<I', 8 + len(body)) + body


def test_ea_default_capture_restore_and_recovery(tmp_path):
    stock_a = _tagged_stock(b'A')
    stock_b = _tagged_stock(b'B')
    root = _legacy_root(tmp_path, 'ea-game', {GAME_A: stock_a, GAME_B: stock_b})
    backups = str(tmp_path / 'backups')
    stock_dir = str(tmp_path / 'stock-backup')
    espn_movie = _movie('espn', '', cfx=True)
    settings = sb.Settings('espn')
    settings.set('x', '100')
    res = sb.apply(root, suite_gen4b.build_index(root), 'espn', settings, espn_movie,
                   backups_dir=backups, stock_dir=stock_dir, **_wk())
    assert res['style'] == 'espn'
    assert sb._load_stock_backup(root, stock_dir) == {GAME_A: stock_a, GAME_B: stock_b}
    # Applying another style keeps the original EA stock backup.
    prime_movie = _movie('prime', '', cfx=True)
    sb.apply(root, suite_gen4b.build_index(root), 'prime', sb.Settings('prime'), prime_movie,
             backups_dir=backups, stock_dir=stock_dir, **_wk())
    fresh = suite_gen4b.build_index(root)
    assert sb.read_game(root, fresh, ['espn', 'prime'])['state'] == 'custom'
    restored = sb.restore_default(root, fresh, backups_dir=backups, stock_dir=stock_dir, **_wk())
    assert restored['style'] == 'ea' and restored['restored_default'] is True and restored['changed'] >= 1
    fresh = suite_gen4b.build_index(root)
    assert suite_legacy.read_legacy(root, fresh, GAME_A, oodle=None) == stock_a
    assert suite_legacy.read_legacy(root, fresh, GAME_B, oodle=None) == stock_b
    assert sb.read_game(root, fresh, ['espn', 'prime']) == {'state': 'stock', 'text': sb.MSG_STOCK}
    # Already EA default is a no-op.
    again = sb.restore_default(root, fresh, backups_dir=backups, stock_dir=stock_dir, **_wk())
    assert again['noop'] is True and again['already_default'] is True
    assert again['message'] == sb.MSG_DEFAULT_ALREADY

    # A custom game with no saved stock backup gets a plain message.
    root2 = _legacy_root(tmp_path, 'ea-nobackup', {GAME_A: _movie('espn', 'x=1'), GAME_B: _movie('espn', 'x=1')})
    idx2 = suite_gen4b.build_index(root2)
    with pytest.raises(SuiteError) as err:
        sb.restore_default(root2, idx2, backups_dir=str(tmp_path / 'backups2'),
                           stock_dir=str(tmp_path / 'empty-stock'), **_wk())
    assert str(err.value) == sb.MSG_DEFAULT_UNAVAILABLE and err.value.code == 'scorebug_default'

    # Recovery: an older apply (before stock capture existed) left a Suite snapshot; restore finds the stock movies.
    root3 = _legacy_root(tmp_path, 'ea-recover', {GAME_A: _tagged_stock(b'C'), GAME_B: _tagged_stock(b'D')})
    backups3 = str(tmp_path / 'backups3')
    stock_dir3 = str(tmp_path / 'stock-backup3')
    sb.apply(root3, suite_gen4b.build_index(root3), 'espn', settings, espn_movie,
             backups_dir=backups3, stock_dir=stock_dir3, **_wk())
    shutil.rmtree(stock_dir3)
    fresh3 = suite_gen4b.build_index(root3)
    restored3 = sb.restore_default(root3, fresh3, backups_dir=backups3, stock_dir=stock_dir3, **_wk())
    assert restored3['restored_default'] is True
    fresh3 = suite_gen4b.build_index(root3)
    assert suite_legacy.read_legacy(root3, fresh3, GAME_A, oodle=None) == _tagged_stock(b'C')
    assert suite_legacy.read_legacy(root3, fresh3, GAME_B, oodle=None) == _tagged_stock(b'D')
    assert sb._load_stock_backup(root3, stock_dir3) == {
        GAME_A: _tagged_stock(b'C'), GAME_B: _tagged_stock(b'D')}


def test_bundled_style_movies_apply_to_game_legacy_movies(tmp_path):
    from overtime_roster.app.suite_scorehold import versions
    for sid in ('espn', 'prime'):
        root = _legacy_root(tmp_path, 'game-' + sid, {GAME_A: _stock_movie(), GAME_B: _stock_movie()})
        idx = suite_gen4b.build_index(root)
        movie = sb.load_style_movie(sid, explicit=None, dirs=[], env={},
                                    cache_dir=str(tmp_path / ('cache-' + sid)))
        settings = sb.Settings(sid)
        settings.set('x', '100')
        res = sb.apply(root, idx, sid, settings, movie,
                       backups_dir=str(tmp_path / ('backups-' + sid)), **_wk())
        assert res['style'] == sid and res['changed'] >= 1 and res['noop'] is False
        fresh = suite_gen4b.build_index(root)
        expected = sb.write_settings(versions(movie)[-1], sb.settings_string(settings))      # with both repairs
        assert suite_legacy.read_legacy(root, fresh, GAME_A, oodle=None) == expected
        assert suite_legacy.read_legacy(root, fresh, GAME_B, oodle=None) == expected
        assert sb.read_game(root, fresh)['style'] == sid


# --- bundled Ruffle previewer options, query building, team logos ----------------------------------------------------
def _swf_doubles(path):
    """The shared number table of a movie's script, in order."""
    data = open(path, 'rb').read()
    body = zlib.decompress(data[8:]) if data[:1] == b'C' else data[8:]
    pos = (5 + 4 * (body[0] >> 3) + 7) // 8 + 4
    while True:
        code, = struct.unpack_from('<H', body, pos)
        pos += 2
        kind, size = code >> 6, code & 63
        if size == 63:
            size, = struct.unpack_from('<I', body, pos)
            pos += 4
        if kind == 82:
            break
        assert kind, 'no script in the movie'
        pos += size
    pos = body.index(b'\0', pos + 4) + 1 + 4

    def u30():
        nonlocal pos
        value = shift = 0
        while True:
            byte = body[pos]
            pos += 1
            value |= (byte & 127) << shift
            shift += 7
            if byte < 128:
                return value
    for _ in range(2):
        for _ in range(max(0, u30() - 1)):
            u30()
    count = max(0, u30() - 1)
    return struct.unpack_from(f'<{count}d', body, pos)


def test_preview_draws_logos_at_the_size_the_game_uses():
    # The movie places a logo by its top-left corner for the size in the settings, so a smaller
    # size sent only to the preview moves the logo off centre. The settings go through unchanged.
    for style in ('espn', 'prime'):
        q = sb.preview_query(style, sb.Settings(style), None, 'UTA', 'BOS', sb.default_preview_options())
        assert 'cfg=&' in q
    big = sb.Settings('espn')
    for key, value in (('logoSize', '120'), ('goalLogo', '300'), ('ppLogoSize', '90')):
        big.set(key, value)
    q = sb.preview_query('espn', big, None, 'UTA', 'BOS', sb.default_preview_options())
    for part in ('logoSize%3D120', 'goalLogo%3D300', 'ppLogoSize%3D90'):
        assert q.count(part) == 1
    assert q.count('ogoSize%3D') == 2 and q.count('goalLogo%3D') == 1


def test_prime_preview_movie_has_the_games_goal_logo_scale():
    # The goal banner's logo is 1.45 times the scorebug's height in the game's movie.
    preview = _swf_doubles(os.path.join(sb.PREVIEW_ASSET_DIR, 'prime.swf'))
    game = _swf_doubles(os.path.join(os.path.dirname(sb.PREVIEW_ASSET_DIR), 'score_clock_prime.gfx'))
    assert 1.45 in game and 1.45 in preview and 0.95 not in preview


def test_preview_message_priority_and_fallback_size():
    # Message is applied before Goal and wins over the PP/PK warning so it is visible.
    opts = sb.normalise_preview_options({'show': {'pk': True, 'pp': True, 'shots': True, 'goal': True, 'popup': True}})
    q2 = sb.preview_query('espn', sb.Settings('espn'), None, 'UTA', 'BOS', opts)
    assert '&state=shots%2Cpopup%2Cgoal&' in q2
    # The fallback badge is 256x256 like the game's medium team logos.
    png = sb.fallback_logo_png(22)
    assert struct.unpack('>II', png[16:24]) == (256, 256)


def test_preview_options_defaults_normalise_strings_and_updates():
    assert sb.PREVIEW_SHOW_KEYS == ('pp', 'pk', 'shots', 'info', 'goal', 'popup')
    opts = sb.default_preview_options()
    assert opts['show'] == {'pp': False, 'pk': True, 'shots': True, 'info': False, 'goal': False, 'popup': False}
    assert opts['animate'] is False and opts['whole_screen'] is False and opts['dark'] is False
    assert (opts['away_score'], opts['home_score'], opts['period'], opts['clock'], opts['zoom']) == (
        '2', '3', '2ND', '12:34', '1.6')
    # string roundtrip and parsing
    opts = sb.update_preview_option(opts, 'animate', 'true')
    opts = sb.update_preview_option(opts, 'whole_screen', 1)
    opts = sb.update_preview_option(opts, 'dark', 'on')
    opts = sb.update_preview_option(opts, 'pp', True)
    opts = sb.update_preview_option(opts, 'info', 'yes')
    opts = sb.update_preview_option(opts, 'away_score', ' 5 ')
    opts = sb.update_preview_option(opts, 'home_score', '4')
    opts = sb.update_preview_option(opts, 'period', 'OT')
    opts = sb.update_preview_option(opts, 'clock', '05:00')
    opts = sb.update_preview_option(opts, 'zoom', '2.5')
    text = sb.preview_options_to_string(opts)
    assert text == ('pp=1;pk=1;shots=1;info=1;goal=0;popup=0;animate=1;whole_screen=1;dark=1;'
                    'away_score=5;home_score=4;period=OT;clock=05:00;zoom=2.5')
    back = sb.parse_preview_options(text)
    assert back == opts
    # aliases, invalid keys, clamping and printable-ASCII filtering
    aliased = sb.normalise_preview_options({'full': True, 'awayScore': ' 9 ', 'homeScore': '8',
                                            'away': '7', 'whole': False, 'zoom': '99'})
    assert aliased['whole_screen'] is False and aliased['away_score'] == '7' and aliased['zoom'] == '4'
    assert sb.update_preview_option(opts, 'nope', '1') is None
    cleaned = sb.update_preview_option(opts, 'period', ' ;=|\n ')
    assert cleaned['period'] == 'OT'  # empty after filtering keeps the current value
    cleaned = sb.update_preview_option(opts, 'period', ' 1ST\n')
    assert cleaned['period'] == '1ST'
    assert sb.normalise_preview_options('garbage') == sb.default_preview_options()
    assert sb.parse_preview_options(None) == sb.default_preview_options()
    assert sb.normalise_preview_options({'show': {'pk': False, 'bogus': True}, 'dark': False})['show']['pk'] is False
    # base merge preserves other options
    merged = sb.normalise_preview_options({'period': '3RD'}, base=opts)
    assert merged['period'] == '3RD' and merged['clock'] == '05:00' and merged['show']['pp'] is True


def test_preview_query_encodes_flashvars_teams_logos_dark_full_and_zoom():
    settings = sb.Settings('espn')
    settings.set('x', '120')
    settings.set('cClock', '#112233')
    settings.set_team_colour('UTA', '6cace4', '010101')
    opts = sb.default_preview_options()
    opts = sb.update_preview_option(opts, 'pp', True)
    opts = sb.update_preview_option(opts, 'clock', '12:34')
    teams = [{'abbr': 'UTA', 'name': 'Utah Mammoth', 'primary': '999999', 'secondary': '111111'},
             {'abbr': 'SEA', 'name': 'Seattle Kraken', 'primary': '001628', 'secondary': '99D9D9'}]
    q = sb.preview_query('espn', settings, teams, 'UTA', 'SEA', opts)
    assert q.startswith('movie=espn.swf&view=band&band=0.135&state=pp%2Cpk%2Cshots&instant=1&cfg=')
    assert 'cfg=x%3D120%3BcClock%3D0x112233%3BteamColors%3DUTA%3A6CACE4%3A010101' in q
    assert 'awayScore=2&homeScore=3&period=2ND&clock=12%3A34' in q
    assert 'awayName=UTA&awayColor=0x6CACE4&awaySecondary=0x010101&awayLogo=logos%2Ft22.png' in q
    assert 'homeName=SEA&homeColor=0x001628&homeSecondary=0x99D9D9&homeLogo=logos%2Ft33.png' in q
    assert q.endswith('&zoom=1.6') and 'bg=dark' not in q
    # full screen omits zoom; animate turns instant off; dark adds bg; empty state allowed
    opts2 = sb.normalise_preview_options({'whole_screen': True, 'animate': True, 'dark': True})
    q2 = sb.preview_query('prime', sb.Settings('prime'), teams, 'SEA', 'UTA', opts2)
    assert 'movie=prime.swf&view=full&band=0.135&state=pk%2Cshots&instant=0' in q2
    assert 'zoom=' not in q2 and q2.endswith('&bg=dark')
    assert 'awayLogo=logos%2Ft33.png' in q2 and 'homeLogo=logos%2Ft22.png' in q2
    # unknown team abbreviation gets no logo path; EA default and missing assets have no query
    odd = [{'abbr': 'XXX', 'name': 'Team X', 'primary': '123456', 'secondary': '654321'},
           {'abbr': 'YYY', 'name': 'Team Y', 'primary': '234567', 'secondary': '765432'}]
    q3 = sb.preview_query('espn', settings, odd, 'XXX', 'YYY', opts)
    assert 'Logo=' not in q3 and 'awayName=XXX' in q3 and 'homeName=YYY' in q3
    assert sb.preview_query('ea', settings, teams, 'UTA', 'SEA', opts) == ''
    missing = pathlib.Path(__file__).parent / 'does-not-exist-preview'
    assert sb.preview_available('espn', str(missing)) is False
    assert sb.preview_query('espn', settings, teams, 'UTA', 'SEA', opts, preview_dir=str(missing)) == ''
    # payload: available bundle, missing bundle and EA default
    payload = sb.preview_payload('espn', settings, teams, 'UTA', 'SEA', opts,
                                 {'ok': True, 'exists': True, 'source': 'bundled'})
    assert payload['available'] is True and payload['style'] == 'espn' and payload['movie'] == 'espn.swf'
    assert payload['view'] == 'band' and payload['path'] == 'preview.html?' + payload['query']
    assert payload['note'] == ''
    assert payload['template'] == {'movie': 'espn.swf', 'available': True, 'ok': True, 'exists': True,
                                   'source': 'bundled'}
    missing_payload = sb.preview_payload('prime', sb.Settings('prime'), teams, 'UTA', 'SEA', opts,
                                         preview_dir=str(missing))
    assert missing_payload['available'] is False and missing_payload['path'] == '' and missing_payload['query'] == ''
    assert missing_payload['note'] == sb.PREVIEW_UNAVAILABLE
    ea_payload = sb.preview_payload('ea', settings, teams, 'UTA', 'SEA', opts)
    assert ea_payload['available'] is False and ea_payload['note'] == sb.PREVIEW_NOTE_DEFAULT
    assert ea_payload['template']['movie'] == ''


def test_bundled_utah_logo_overrides_stock_t22(monkeypatch):
    from overtime_roster.app import utah_bundle
    # isolated_utah_assets empties utah_bundle.DIR for normal tests; point it at the real bundle here.
    monkeypatch.setattr(utah_bundle, 'DIR', str(pathlib.Path(__file__).parents[1] / 'overtime_roster' / 'assets' / 'utah'))
    monkeypatch.setattr(sb, '_UTAH_LOGO_CACHE', None)
    png = sb.bundled_utah_logo_png()
    assert png and png[:8] == b'\x89PNG\r\n\x1a\n'
    assert struct.unpack('>II', png[16:24]) == (256, 256)
    assert sb.logo_png(22) == png
    assert sb.logo_png(33) != png


def test_team_logo_ids_badges_cache_and_game_texture_export(tmp_path, monkeypatch):
    assert sb.logo_id_for('ANA') == 0 and sb.logo_id_for('WSH') == 29
    assert sb.logo_id_for('VGK') == 32 and sb.logo_id_for('SEA') == 33
    assert sb.logo_id_for('UTA') == 22 and sb.logo_id_for('LAK') == 13 and sb.logo_id_for('LA') == 13
    assert sb.logo_id_for('SJS') == 25 and sb.logo_id_for('SJ') == 25
    assert sb.logo_id_for('XXX') is None
    assert sb.team_for_logo_id(32) == 'VGK' and sb.team_for_logo_id(33) == 'SEA'
    assert sb.team_for_logo_id(999) == '' and sb.team_for_logo_id('x') == ''
    png = sb.fallback_logo_png(22)
    assert png[:8] == b'\x89PNG\r\n\x1a\n' and png == sb.fallback_logo_png(22)
    assert png != sb.fallback_logo_png(33) and sb.fallback_logo_png(999) is None
    assert sb.logo_png(22) == png
    # cached game PNG is served when present and valid; anything else falls back to the badge
    cache = tmp_path / 'logo-cache'
    cache.mkdir()
    assert sb.logo_cache_path(22, str(cache)).endswith('t22.png')
    assert sb.logo_cache_path(999, str(cache)) == ''
    (cache / 't22.png').write_bytes(png)
    assert sb.logo_png(22, str(cache)) == png
    (cache / 't22.png').write_bytes(b'not a png')
    assert sb.logo_png(22, str(cache)) == png
    assert sb.logo_png(999, str(cache)) is None
    # export reads the game's medium team logo texture slots and writes the cache PNGs atomically
    from types import SimpleNamespace
    from overtime_roster.app import suite_bc, suite_texture
    slot = sb.logo_slot(22)
    out = tmp_path / 'exported-logos'
    assert sb.export_team_logos(str(tmp_path / 'game'), {'res': {}}, str(out)) == 0
    assert not out.exists()
    calls = []

    def fake_read(root, index, name, *, oodle=None):
        calls.append(name)
        return {'res': SimpleNamespace(width=4, height=4, slices=1, mips=1, mip_sizes=[16]),
                'fmt': 'bc7', 'chunk': bytes(16)}

    monkeypatch.setattr(suite_texture, 'read_slot', fake_read)
    monkeypatch.setattr(suite_bc, 'decode_image', lambda fmt, data, w, h: bytes((10, 20, 30, 255)) * (w * h))
    index = {'res': {slot: {'loc': {}}}}
    assert sb.export_team_logos(str(tmp_path / 'game'), index, str(out)) == 1
    assert calls == [slot]
    target = out / 't22.png'
    assert target.is_file() and target.read_bytes()[:8] == b'\x89PNG\r\n\x1a\n'
    assert not list(out.glob('*.ot24-tmp'))
    assert sb.export_team_logos(str(tmp_path / 'game'), index, str(out)) == 0
    assert sb.logo_png(22, str(out)) == target.read_bytes()
