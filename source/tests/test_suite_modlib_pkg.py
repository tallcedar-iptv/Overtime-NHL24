"""Suite mod library tests (mod files, history, list/delete, plan_apply).

Package builder tests (suite_pkg) land in phase C in this file.
"""
import json
import os

import pytest

from overtime_roster.app import paths, suite_image, suite_modlib
from overtime_roster.app.suite_common import SuiteError


def _png(path, w=4, h=4, rgba=(120, 40, 200, 255)):
    data = bytes(rgba) * (w * h)
    path.write_bytes(suite_image.write_png(w, h, data))
    return str(path)


def _mods_dir():
    return paths.app_path('mods', 'suite')


def test_sanitize_name_reserved_trailing_and_bad_chars():
    assert suite_modlib.sanitize_name('CON') == 'CON_'
    assert suite_modlib.sanitize_name('con') == 'con_'
    assert suite_modlib.sanitize_name('NUL') == 'NUL_'
    assert suite_modlib.sanitize_name('COM1') == 'COM1_'
    assert suite_modlib.sanitize_name('LPT9') == 'LPT9_'
    assert suite_modlib.sanitize_name('CON.txt') == 'CON_.txt'
    assert suite_modlib.sanitize_name('a/b:c*d?e"f<g>h|i') == 'a_b_c_d_e_f_g_h_i'
    assert suite_modlib.sanitize_name('  my mod. . ') == 'my mod'
    assert suite_modlib.sanitize_name('   ') == 'mod'
    assert suite_modlib.sanitize_name('') == 'mod'
    assert suite_modlib.sanitize_name(None) == 'mod'


def test_save_list_delete_history_and_sorting(tmp_path):
    src = _png(tmp_path / 'src.png')
    src2 = _png(tmp_path / 'src2.png', rgba=(10, 200, 30, 255))
    mod = {
        'format': 1, 'name': 'Texture replacements', 'kind': 'textures',
        'comment': 'Made in the Suite texture browser.',
        'replacements': [{'slot': 'content/a', 'source': src}], 'legacy': [],
    }
    saved = suite_modlib.save_mod(mod, now='2026-12-23 05:00:00')
    assert saved['name'] == 'Texture replacements'
    assert saved['saved'] == '2026-12-23 05:00:00'
    path = os.path.join(_mods_dir(), 'Texture replacements.json')
    assert os.path.isfile(path)
    stored = json.loads(open(path, 'r', encoding='utf-8').read())
    assert stored['format'] == 1
    assert stored['replacements'] == [{'slot': 'content/a', 'source': src}]
    assert stored['legacy'] == []

    # Second save archives the previous file into history (history kept on delete).
    mod['replacements'] = [{'slot': 'content/a', 'source': src2}]
    suite_modlib.save_mod(mod, now='2026-12-23 05:00:01')
    hist_dir = os.path.join(_mods_dir(), 'history')
    hist = sorted(os.listdir(hist_dir))
    assert len(hist) == 1
    assert hist[0].startswith('Texture replacements.') and hist[0].endswith('.json')
    old = json.loads(open(os.path.join(hist_dir, hist[0]), 'r', encoding='utf-8').read())
    assert old['replacements'][0]['source'] == src

    # Reserved / trailing names are sanitised to creatable files.
    for raw_name, expected in [('CON', 'CON_'), ('NUL', 'NUL_'), ('COM1', 'COM1_'),
                               ('lpt9.pack', 'lpt9_.pack'), ('name. . ', 'name')]:
        suite_modlib.save_mod({'format': 1, 'name': raw_name, 'kind': 'textures',
                               'replacements': [{'slot': 's', 'source': src}], 'legacy': []},
                              now='2026-12-23 05:00:02')
        assert os.path.isfile(os.path.join(_mods_dir(), expected + '.json'))

    # Saved-then-name sorting (equal saved sorts by name).
    for name, when in [('zeta', '2026-12-23 05:00:05'), ('alpha', '2026-12-23 05:00:04'),
                       ('beta', '2026-12-23 05:00:04')]:
        suite_modlib.save_mod({'format': 1, 'name': name, 'kind': 'textures',
                               'replacements': [], 'legacy': []}, now=when)
    listed = suite_modlib.list_mods()
    names = [m['name'] for m in listed]
    assert names[-1] == 'zeta'
    assert names.index('alpha') < names.index('beta')
    assert set(listed[0].keys()) == {'format', 'name', 'kind', 'comment', 'saved',
                                     'replacements', 'legacy', 'missing'}

    # delete_mod resolves against the listed basename and keeps history.
    deleted = suite_modlib.delete_mod('Texture replacements')
    assert deleted['deleted'] is True
    assert not os.path.isfile(path)
    assert os.path.isdir(hist_dir) and os.listdir(hist_dir)
    deleted_reserved = suite_modlib.delete_mod('CON')
    assert deleted_reserved['deleted'] is True
    assert not os.path.isfile(os.path.join(_mods_dir(), 'CON_.json'))

    before = set(os.listdir(_mods_dir()))
    with pytest.raises(SuiteError) as err:
        suite_modlib.delete_mod('not listed')
    assert str(err.value) == 'That mod is not in the list.'
    assert err.value.code == 'mod_missing'
    with pytest.raises(SuiteError) as err2:
        suite_modlib.delete_mod('../outside')
    assert str(err2.value) == 'That mod is not in the list.'
    assert set(os.listdir(_mods_dir())) == before


def test_history_keeps_newest_30(tmp_path):
    src = _png(tmp_path / 'src.png')
    for i in range(35):
        suite_modlib.save_mod({
            'format': 1, 'name': 'histmod', 'kind': 'textures',
            'replacements': [{'slot': 's', 'source': src}], 'legacy': [],
        }, now=f'2026-12-23 00:00:{i:02d}')
    hist_dir = os.path.join(_mods_dir(), 'history')
    files = sorted(n for n in os.listdir(hist_dir) if n.startswith('histmod.'))
    assert len(files) == 30
    saved = []
    for name in files:
        obj = json.loads(open(os.path.join(hist_dir, name), 'r', encoding='utf-8').read())
        saved.append(obj['saved'])
    # 35 saves archive 34 versions (0..33); the newest 30 keep versions 4..33.
    assert len(set(saved)) == 30
    assert min(saved) == '2026-12-23 00:00:04'
    assert max(saved) == '2026-12-23 00:00:33'


def test_corrupt_invalid_and_oversize_mod_json(tmp_path, monkeypatch):
    base = _mods_dir()
    os.makedirs(base, exist_ok=True)
    bad = os.path.join(base, 'bad.json')
    with open(bad, 'wb') as f:
        f.write(b'{not json at all')
    with pytest.raises(SuiteError) as err:
        suite_modlib.list_mods()
    assert str(err.value) == 'The mod file could not be read: bad.'
    with pytest.raises(SuiteError) as err2:
        suite_modlib.load_mod('bad')
    assert str(err2.value) == 'The mod file could not be read: bad.'
    with pytest.raises(SuiteError):
        suite_modlib.load_file(bad)

    with open(bad, 'w', encoding='utf-8') as f:
        json.dump({'format': 2, 'name': 'bad', 'kind': 'textures',
                   'replacements': [], 'legacy': []}, f)
    with pytest.raises(SuiteError) as err3:
        suite_modlib.list_mods()
    assert str(err3.value) == 'The mod file could not be read: bad.'

    with open(bad, 'w', encoding='utf-8') as f:
        json.dump({'format': 1, 'name': 'bad', 'kind': 'other',
                   'replacements': [], 'legacy': []}, f)
    with pytest.raises(SuiteError) as err4:
        suite_modlib.load_mod('bad')
    assert str(err4.value) == 'The mod file could not be read: bad.'

    # Missing mod is None for load (merge support), separate from corrupt.
    assert suite_modlib.load_mod('does-not-exist') is None

    os.remove(bad)
    ok = suite_modlib.save_mod({'format': 1, 'name': 'okmod', 'kind': 'textures',
                                'comment': 'a comment long enough', 'replacements': [],
                                'legacy': []})
    assert ok['name'] == 'okmod'
    monkeypatch.setattr(suite_modlib, 'MOD_MAX_BYTES', 8)
    with pytest.raises(SuiteError) as err5:
        suite_modlib.list_mods()
    assert str(err5.value) == 'The mod file could not be read: okmod.'


def test_plan_apply_dedupe_specs_missing_and_refusals(tmp_path):
    p1 = _png(tmp_path / 'p1.png')
    p2 = _png(tmp_path / 'p2.png', rgba=(1, 2, 3, 255))
    p3 = _png(tmp_path / 'p3.png', rgba=(9, 8, 7, 255))
    mods = [
        {'format': 1, 'name': 'first', 'kind': 'textures',
         'replacements': [{'slot': 'tex/a', 'source': p1, 'layers': {'1': p2}}], 'legacy': []},
        {'format': 1, 'name': 'second', 'kind': 'textures',
         'replacements': [
             {'slot': 'tex/a', 'source': p3},
             {'slot': 'tex/b', 'source': None, 'layers': {'0': p2, '1': p1}},
         ], 'legacy': []},
    ]
    plan = suite_modlib.plan_apply(mods, '/unused/root', {})
    assert set(plan.keys()) == {'replacements', 'legacy', 'sources'}
    by_slot = dict(plan['replacements'])
    assert by_slot['tex/a'] == {'source': p3, 'layers': {}}
    assert by_slot['tex/b'] == {'source': None, 'layers': {0: p2, 1: p1}}
    assert plan['legacy'] == []
    assert plan['sources'] == 3

    # Overridden earlier entry with a missing source does not block the last-wins plan.
    override = [
        {'format': 1, 'name': 'one', 'kind': 'textures',
         'replacements': [{'slot': 'tex/a', 'source': str(tmp_path / 'gone.png')}], 'legacy': []},
        {'format': 1, 'name': 'two', 'kind': 'textures',
         'replacements': [{'slot': 'tex/a', 'source': p1}], 'legacy': []},
    ]
    assert suite_modlib.plan_apply(override, '', {})['replacements'] == [
        ('tex/a', {'source': p1, 'layers': {}})]

    # _base_coeff refusal (all offending slots listed, sorted).
    with pytest.raises(SuiteError) as err:
        suite_modlib.plan_apply([
            {'replacements': [{'slot': 'team/z_base_coeff', 'source': p1},
                              {'slot': 'team/a_base_coeff', 'source': p2}]},
        ], '', {})
    assert str(err.value) == 'Base coeff sheets stay stock: team/a_base_coeff, team/z_base_coeff.'
    assert err.value.code == 'base_coeff'

    # Missing source/layer files are listed.
    gone1 = str(tmp_path / 'gone one.png')
    gone2 = str(tmp_path / 'gone two.png')
    with pytest.raises(SuiteError) as err2:
        suite_modlib.plan_apply([
            {'replacements': [{'slot': 'tex/a', 'source': gone1,
                               'layers': {'1': gone2}}]},
        ], '', {})
    assert str(err2.value) == (f'Some files in the mod list are missing: {gone1}, {gone2}.')
    assert err2.value.code == 'missing'

    # Non-empty legacy entries refuse the whole plan.
    legacy_message = ('This mod list has legacy file changes that this version cannot apply. '
                      'Remove them or use the Scorebug or Teams & DB pages.')
    with pytest.raises(SuiteError) as err3:
        suite_modlib.plan_apply([
            {'replacements': [{'slot': 'tex/a', 'source': p1}],
             'legacy': [{'name': 'nhl/ui/x', 'source': p2}]},
        ], '', {})
    assert str(err3.value) == legacy_message
    assert err3.value.code == 'legacy'
    with pytest.raises(SuiteError) as err4:
        suite_modlib.plan_apply([
            {'replacements': [], 'legacy': [{'name': 'nhl/ui/x', 'source': p2}]},
        ], '', {})
    assert str(err4.value) == legacy_message

    # Empty plan.
    for empty in ([], [{'replacements': [], 'legacy': []}]):
        with pytest.raises(SuiteError) as err5:
            suite_modlib.plan_apply(empty, '', {})
        assert str(err5.value) == 'Nothing in the mod list changes the game.'
        assert err5.value.code == 'empty_plan'


def test_list_mods_missing_and_plan_from_saved_mods(tmp_path):
    src = _png(tmp_path / 'present.png')
    gone = str(tmp_path / 'missing.png')
    suite_modlib.save_mod({
        'format': 1, 'name': 'with-missing', 'kind': 'textures',
        'replacements': [{'slot': 'tex/a', 'source': src, 'layers': {'1': gone}}],
        'legacy': [],
    })
    listed = suite_modlib.list_mods()
    assert len(listed) == 1
    assert listed[0]['missing'] == [gone]
    with pytest.raises(SuiteError) as err:
        suite_modlib.plan_apply(listed, '', {})
    assert str(err.value) == f'Some files in the mod list are missing: {gone}.'

    suite_modlib.save_mod({
        'format': 1, 'name': 'with-missing', 'kind': 'textures',
        'replacements': [{'slot': 'tex/a', 'source': src}], 'legacy': [],
    })
    listed2 = suite_modlib.list_mods()
    assert listed2[0]['missing'] == []
    plan = suite_modlib.plan_apply(listed2, '', {})
    assert plan['replacements'] == [('tex/a', {'source': src, 'layers': {}})]


# --- package builder (suite_pkg) tests --------------------------------------------------------------------------------
import hashlib
import pathlib
import zlib

from overtime_roster.app import mods_pkg, suite_pkg
from overtime_roster.app.suite_common import Cancelled


def _tree(base, files, *, eboot=b'ELF-stub'):
    root = pathlib.Path(base)
    (root / 'game' / 'Data').mkdir(parents=True, exist_ok=True)
    (root / 'game' / 'eboot.bin').write_bytes(eboot)
    for rel, data in files.items():
        path = root / rel.replace('\\', '/')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(bytes(data))
    return str(root)


def _inflate_blob(pkg_path, entry):
    with open(pkg_path, 'rb') as f:
        f.seek(entry['blob_offset'])
        compressed = f.read(entry['blob_length'])
    dec = zlib.decompressobj(-15)
    out = dec.decompress(compressed) + dec.flush()
    assert dec.eof and not dec.unused_data
    return out


def test_package_build_actions_ranges_guide_readback_and_inspect(tmp_path):
    pattern = bytes((i * 7 + 3) % 256 for i in range(12000))
    same_mod = bytearray(pattern)
    for i in range(10, 20):
        same_mod[i] = (same_mod[i] + 1) % 256
    for i in range(100, 105):
        same_mod[i] = (same_mod[i] + 2) % 256
    for i in range(9000, 9010):
        same_mod[i] = (same_mod[i] + 3) % 256
    stock = _tree(tmp_path / 'stock', {
        'game\\Data\\same.bin': pattern,
        'game\\Data\\equal.bin': b'identical',
        'game-UPDATE\\Patch\\append.bin': b'A' * 200,
        'game-UPDATE\\Patch\\shrink.bin': b'Z' * 100,
        'game-UPDATE\\Patch\\gone.bin': b'remove me',
    })
    modded = _tree(tmp_path / 'modded', {
        'game\\Data\\same.bin': bytes(same_mod),
        'game\\Data\\equal.bin': b'identical',
        'game-UPDATE\\Patch\\append.bin': b'A' * 200 + b'X' * 50,
        'game-UPDATE\\Patch\\shrink.bin': b'Z' * 40,
        'game-UPDATE\\Patch\\added.bin': b'brand new file',
    })
    out_dir = tmp_path / 'out'
    res = suite_pkg.build(stock, modded, str(out_dir), 'Test Mod', '1.0', 'My notes',
                          now='2026-12-23 12:00:00')
    assert set(['package_path', 'guide_path', 'files', 'patch', 'add', 'put', 'delete', 'size']) <= set(res)
    assert res['files'] == 5 and res['patch'] == 2 and res['add'] == 1 and res['put'] == 1 and res['delete'] == 1
    pkg_path = res['package_path']
    assert os.path.dirname(pkg_path) == str(out_dir / 'Test Mod 1.0')
    assert os.path.basename(pkg_path) == 'Test Mod 1.0.cimspkg'
    assert not os.path.exists(pkg_path + '.ot24-tmp')
    pkg = mods_pkg.read_package(pkg_path)
    assert pkg['name'] == 'Test Mod' and pkg['version'] == '1.0'
    assert pkg['created'] == '2026-12-23 12:00:00' and pkg['notes'] == 'My notes'
    assert pkg['requires'] == suite_pkg.DEFAULT_REQUIRES
    by_path = {e['path']: e for e in pkg['entries']}
    assert set(by_path) == {
        'game\\Data\\same.bin', 'game-UPDATE\\Patch\\append.bin',
        'game-UPDATE\\Patch\\shrink.bin', 'game-UPDATE\\Patch\\added.bin',
        'game-UPDATE\\Patch\\gone.bin',
    }
    same = by_path['game\\Data\\same.bin']
    assert same['action'] == 'patch' and same['ranges'] == [[10, 95], [9000, 10]]
    assert same['stock_size'] == 12000 and same['mod_size'] == 12000
    assert same['stock_sha256'] == hashlib.sha256(pattern).hexdigest()
    assert same['mod_sha256'] == hashlib.sha256(bytes(same_mod)).hexdigest()
    blob = _inflate_blob(pkg_path, same)
    assert blob == bytes(same_mod[10:105]) + bytes(same_mod[9000:9010])
    append = by_path['game-UPDATE\\Patch\\append.bin']
    assert append['action'] == 'patch' and append['ranges'] == [[200, 50]]
    assert append['stock_size'] == 200 and append['mod_size'] == 250
    assert _inflate_blob(pkg_path, append) == b'X' * 50
    shrink = by_path['game-UPDATE\\Patch\\shrink.bin']
    assert shrink['action'] == 'put' and shrink['stock_size'] == 0 and shrink['stock_sha256'] is None
    assert shrink['mod_size'] == 40 and shrink['ranges'] == [[0, 40]]
    assert _inflate_blob(pkg_path, shrink) == b'Z' * 40
    added = by_path['game-UPDATE\\Patch\\added.bin']
    assert added['action'] == 'add' and added['ranges'] == [[0, len(b'brand new file')]]
    assert _inflate_blob(pkg_path, added) == b'brand new file'
    gone = by_path['game-UPDATE\\Patch\\gone.bin']
    assert gone['action'] == 'delete' and gone['blob_length'] == 0 and gone['ranges'] == []
    assert gone['mod_size'] == 0 and gone['mod_sha256'] is None

    assert os.path.isfile(res['guide_path']) and os.path.basename(res['guide_path']) == 'INSTALL GUIDE.txt'
    raw_guide = pathlib.Path(res['guide_path']).read_bytes()
    assert b'\r\n' in raw_guide
    bare = raw_guide.replace(b'\r\n', b'')
    assert b'\n' not in bare and b'\r' not in bare
    text = raw_guide.decode('utf-8')
    for needle in ('Test Mod', '1.0', '2026-12-23 12:00:00', 'My notes', '5 changed',
                   '2 patched', '1 added', '1 replaced', '1 removed', suite_pkg.DEFAULT_REQUIRES,
                   suite_pkg.GUIDE_NO_INSTALLER, suite_pkg.GUIDE_MODS_SENTENCE):
        assert needle in text
    assert suite_pkg.GUIDE_COPY_SENTENCE not in text
    assert sorted(os.listdir(os.path.dirname(pkg_path))) == ['INSTALL GUIDE.txt', 'Test Mod 1.0.cimspkg']

    summary = suite_pkg.inspect(pkg_path)
    assert summary == {
        'path': os.path.abspath(pkg_path), 'name': 'Test Mod', 'version': '1.0',
        'created': '2026-12-23 12:00:00', 'notes': 'My notes',
        'requires': suite_pkg.DEFAULT_REQUIRES, 'files': 5, 'patch': 2, 'add': 1,
        'put': 1, 'delete': 1, 'size': os.path.getsize(pkg_path), 'problem': '',
    }
    assert res['size'] == os.path.getsize(pkg_path)
    bad = suite_pkg.inspect(str(tmp_path / 'missing.cimspkg'))
    assert bad['problem'] == 'This is not a Centre Ice mod package.' and bad['files'] == 0


def test_package_append_only_and_changed_size_rules(tmp_path):
    stock_bytes = bytes((i * 3) % 256 for i in range(20000))
    # Pure append over a non-empty stock is a patch with only the appended tail.
    stock = _tree(tmp_path / 'stock', {'game\\Data\\append.bin': stock_bytes})
    modded = _tree(tmp_path / 'modded', {'game\\Data\\append.bin': stock_bytes + b'TAIL' * 10})
    res = suite_pkg.build(stock, modded, str(tmp_path / 'out'), 'App', '1')
    pkg = mods_pkg.read_package(res['package_path'])
    entry = pkg['entries'][0]
    assert entry['action'] == 'patch' and entry['ranges'] == [[20000, 40]]
    assert entry['stock_size'] == 20000 and entry['mod_size'] == 20040
    assert _inflate_blob(res['package_path'], entry) == b'TAIL' * 10

    # A changed prefix plus a size change is put (full modded file).
    changed = bytearray(stock_bytes + b'TAIL' * 10)
    for i in range(10, 15):
        changed[i] = (changed[i] + 9) % 256
    modded2 = _tree(tmp_path / 'modded2', {'game\\Data\\append.bin': bytes(changed)})
    res2 = suite_pkg.build(stock, modded2, str(tmp_path / 'out2'), 'App', '1')
    entry2 = mods_pkg.read_package(res2['package_path'])['entries'][0]
    assert entry2['action'] == 'put' and entry2['stock_size'] == 0 and entry2['stock_sha256'] is None
    assert entry2['ranges'] == [[0, len(changed)]]
    assert _inflate_blob(res2['package_path'], entry2) == bytes(changed)


def test_package_exclusions_zero_growth_and_empty_refusals(tmp_path):
    stock = _tree(tmp_path / 'stock', {
        'game\\Data\\ok.bin': b'one',
        'game\\Data\\zero.bin': b'',
        'game\\Data\\e.bin': b'abc',
    }, eboot=b'STOCK-EBOOT')
    modded = _tree(tmp_path / 'modded', {
        'game\\Data\\ok.bin': b'two',
        'game\\Data\\zero.bin': b'new bytes',
        'game\\Data\\e.bin': b'xyz',
        'game\\Data\\x.orig': b'orig-change',
        'game\\sce_sys\\param.sfo': b'sfo-change',
        'game\\package.mft': b'mft-change',
        'game-UPDATE\\Patch\\chunk.ot24-mod-new': b'temp-new',
        'game-UPDATE\\Patch\\chunk.ot24-mod-restore': b'temp-restore',
        'game-UPDATE\\Patch\\chunk.ot24-tmp': b'tmp',
        'game-UPDATE\\Patch\\chunk.ot24-original': b'orig',
    }, eboot=b'MOD-EBOOT')
    # stock-only excluded/changed metadata that would be skipped
    _tree(tmp_path / 'stock', {
        'game\\Data\\ok.bin': b'one',
        'game\\Data\\zero.bin': b'',
        'game\\Data\\e.bin': b'abc',
        'game\\Data\\x.orig': b'orig',
        'game\\sce_sys\\param.sfo': b'sfo',
        'game\\package.mft': b'mft',
    }, eboot=b'STOCK-EBOOT')
    log_lines = []
    res = suite_pkg.build(stock, modded, str(tmp_path / 'out'), 'Excl', '1',
                          progress=lambda text, *a: log_lines.append(str(text)))
    pkg = mods_pkg.read_package(res['package_path'])
    by_path = {e['path']: e for e in pkg['entries']}
    assert set(by_path) == {'game\\Data\\ok.bin', 'game\\Data\\zero.bin', 'game\\Data\\e.bin'}
    zero = by_path['game\\Data\\zero.bin']
    assert zero['action'] == 'put' and zero['stock_size'] == 0 and zero['stock_sha256'] is None
    assert zero['mod_size'] == 9 and zero['ranges'] == [[0, 9]]
    log = '\n'.join(log_lines)
    assert 'Skipped game\\eboot.bin: a package may not change this file.' in log
    assert 'Skipped game\\Data\\x.orig: a package may not change this file.' in log
    assert 'Skipped game\\sce_sys\\param.sfo: a package may not change this file.' in log
    assert 'Skipped game\\package.mft: a package may not change this file.' in log
    for name in ('chunk.ot24-mod-new', 'chunk.ot24-mod-restore', 'chunk.ot24-tmp', 'chunk.ot24-original'):
        assert f'game-UPDATE\\Patch\\{name}' in log

    # Empty modded file over non-empty stock is refused.
    modded2 = _tree(tmp_path / 'modded2', {'game\\Data\\e.bin': b''})
    stock2 = _tree(tmp_path / 'stock2', {'game\\Data\\e.bin': b'abc'})
    with pytest.raises(SuiteError) as err:
        suite_pkg.build(stock2, modded2, str(tmp_path / 'out2'), 'E', '1')
    assert str(err.value) == 'An empty file in the modded folder cannot be packed: game\\Data\\e.bin.'

    # New empty file is refused.
    modded3 = _tree(tmp_path / 'modded3', {'game\\Data\\newempty.bin': b''})
    stock3 = _tree(tmp_path / 'stock3', {})
    with pytest.raises(SuiteError) as err2:
        suite_pkg.build(stock3, modded3, str(tmp_path / 'out3'), 'E', '1')
    assert str(err2.value) == 'An empty new file cannot be packed: game\\Data\\newempty.bin.'

    # Nothing changed.
    same_a = _tree(tmp_path / 'same_a', {'game\\Data\\a.bin': b'x'})
    same_b = _tree(tmp_path / 'same_b', {'game\\Data\\a.bin': b'x'})
    with pytest.raises(SuiteError) as err3:
        suite_pkg.build(same_a, same_b, str(tmp_path / 'out3'), 'E', '1')
    assert str(err3.value) == 'Nothing in the modded folder differs from stock.'


def test_package_validation_output_creation_readback_cap_and_cancel(tmp_path, monkeypatch):
    stock = _tree(tmp_path / 'stock', {'game\\Data\\a.bin': b'one', 'game\\Data\\b.bin': b'two'})
    modded = _tree(tmp_path / 'modded', {'game\\Data\\a.bin': b'ONE', 'game\\Data\\b.bin': b'TWO'})

    # Shape errors.
    bad_root = tmp_path / 'bad_root'
    (bad_root / 'game' / 'Data').mkdir(parents=True)
    with pytest.raises(SuiteError) as err:
        suite_pkg.build(stock, str(bad_root), str(tmp_path / 'o'), 'A', '1')
    assert str(err.value) == 'The modded folder is not an NHL24PC folder (no game\\eboot.bin).'
    with pytest.raises(SuiteError) as err3:
        suite_pkg.build(str(bad_root), modded, str(tmp_path / 'o'), 'A', '1')
    assert str(err3.value) == 'Pick a fresh stock NHL24PC folder (game\\eboot.bin and game\\Data).'

    # Same folder.
    with pytest.raises(SuiteError) as err4:
        suite_pkg.build(stock, stock, str(tmp_path / 'o'), 'A', '1')
    assert str(err4.value) == 'Stock and modded must be different folders.'

    # Name/version validation.
    for name, version in [('', '1'), ('A', ''), ('bad/name', '1'), ('A', '1:2'),
                          (' name', '1'), ('name ', '1'), ('name.', '1'), ('A', '1.'),
                          ('CON', '1'), ('con.txt', '1'), ('NUL', '1'), ('COM1', '1'),
                          ('LPT9', '1'), ('a<b', '1'), ('A', 'a|b')]:
        with pytest.raises(SuiteError) as err5:
            suite_pkg.build(stock, modded, str(tmp_path / 'o'), name, version)
        assert str(err5.value) == suite_pkg.MSG_BAD_NAME

    # Output folder required; missing folder is created by the build.
    with pytest.raises(SuiteError) as err6:
        suite_pkg.build(stock, modded, '', 'A', '1')
    assert str(err6.value) == 'Pick an output folder.'
    nested = tmp_path / 'new' / 'output'
    res = suite_pkg.build(stock, modded, str(nested), 'A', '1')
    assert os.path.isfile(res['package_path']) and os.path.isdir(nested)
    assert os.path.isfile(res['guide_path'])

    # Output path is a file -> That folder is not there.
    blocker = tmp_path / 'blocker'
    blocker.write_bytes(b'file')
    with pytest.raises(SuiteError) as err7:
        suite_pkg.build(stock, modded, str(blocker), 'A', '1')
    assert str(err7.value) == 'That folder is not there.'

    # Read-back failure removes the built package.
    real_read = mods_pkg.read_package
    monkeypatch.setattr(mods_pkg, 'read_package',
                        lambda path: (_ for _ in ()).throw(mods_pkg.ModsError('test read failure')))
    out_bad = tmp_path / 'out_bad'
    with pytest.raises(SuiteError) as err8:
        suite_pkg.build(stock, modded, str(out_bad), 'A', '1')
    assert str(err8.value) == 'The built package could not be read back: test read failure'
    assert not (out_bad / 'A 1' / 'A 1.cimspkg').exists()
    assert not list((out_bad / 'A 1').glob('*.ot24-tmp'))
    monkeypatch.setattr(mods_pkg, 'read_package', real_read)

    # Too many changed files (cap patched low).
    monkeypatch.setattr(suite_pkg, 'MAX_CHANGED_FILES', 1)
    with pytest.raises(SuiteError) as err9:
        suite_pkg.build(stock, modded, str(tmp_path / 'o'), 'A', '1')
    assert str(err9.value) == 'The modded folder has too many changed files (2); a package holds at most 10000.'

    # Cancel before writing leaves no package.
    with pytest.raises(Cancelled) as err10:
        suite_pkg.build(stock, modded, str(tmp_path / 'cancelled'), 'A', '1', cancelled=lambda: True)
    assert str(err10.value) == 'Cancelled. Nothing was changed.'
    assert not (tmp_path / 'cancelled').exists()
