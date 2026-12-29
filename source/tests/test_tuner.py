"""The Suite's Tuner page (tuner.py, tuner_ctl.py): it writes one file in the build, or nothing, and loads only when opened."""
import json
import os
import pathlib
import re
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

import jobwait
from fake_builds import make_build
from overtime_roster.app import builds, configfile, paths, procs, registry, tuner, tuner_scan as T
from overtime_roster.app.controller import Controller
from overtime_roster.window.api import Api
from overtime_roster.window.host import WebHost
from test_tuner_scan import Program, apply as emulate

WEB = pathlib.Path(tuner.__file__).parents[1] / 'web' / 'js' / 'tabs'


def program(speed=5.0):
    p = Program()
    p.add('gSkateSpeedNarrow', T.FLOAT, speed, 0.0, 100.0)
    p.add('gGoalieSaveWide', T.FLOAT, 0.8, -1.0, 90.0, wide=True)
    p.add('gPuckFrames', T.INT, 2, 0, 50)
    p.add('gCF_Switch', T.BOOL, 1)
    p.add('Shot Power - Slap', T.REF, 0.5, 0.0, 5.0)
    return p.build()


def sfo(version):
    key, value = b'APP_VER\0', version.encode() + b'\0'
    return (struct.pack('<4s4I', b'\0PSF', 0x101, 36, 36 + len(key), 1) + struct.pack('<HHIII', 0, 0x0204, len(value), 8, 0) + key + value)


def put_game(folder, data, version):
    (folder / 'sce_sys').mkdir(parents=True, exist_ok=True)
    (folder / 'eboot.bin').write_bytes(data)
    (folder / 'sce_sys' / 'param.sfo').write_bytes(sfo(version))


@pytest.fixture
def build(tmp_path, monkeypatch):
    root = make_build(tmp_path / 'native', 'hajdeo-vram')
    (root / builds.TALL_NATIVE).write_text('x')
    put_game(root / 'game', b'the base game', '01.00')
    put_game(root / 'game-UPDATE', program(), '01.60')
    monkeypatch.setenv('OT24_VRAM_ROOT', str(root))
    monkeypatch.setattr(builds, '_file_version', lambda path: '1.1.3')
    monkeypatch.setattr(tuner, 'FEWEST', 1)
    monkeypatch.setattr(procs, 'game_running', lambda: False)
    return root


def app():
    host = WebHost(disk=False)
    ctl = Controller(host, reopen=False)
    jobwait.settle(ctl)
    return ctl, Api(ctl, host)


@pytest.fixture
def page(build):
    ctl, api = app()
    assert api.suite_tuner_open() == {'ok': True}
    jobwait.settle(ctl)
    assert view(ctl)['state'] == 'ready'
    return ctl, api


def view(ctl):
    return ctl.host.sources['suite_tuner']()


def answer(ctl, what):
    asked = ctl.shell.asking
    return ctl.shell.answer(asked['id'], what)


def xml_of(root):
    return root / 'user' / 'patches' / tuner.FILE


def tree(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob('*') if p.is_file()}


# --- it is not there until it is opened -----------------------------------------------------------------------------------------
def test_starting_the_app_does_not_load_the_tuner(tmp_path):
    code = ('import sys\nfrom overtime_roster.window.host import WebHost\nfrom overtime_roster.app.controller import Controller\n'
            'h = WebHost(disk=False)\nc = Controller(h, reopen=False)\nc.parts["suite"].page("tuner")\nc.builds_changed()\nh.first()\n'
            'print([m for m in sys.modules if m.rsplit(".", 1)[-1] in ("tuner", "tuner_scan")], h.sources["suite_tuner"]())')
    env = dict(os.environ, OT24_APP_DIR=str(tmp_path / 'a'), PYTHONPATH=str(pathlib.Path(tuner.__file__).parents[2]))
    done = subprocess.run([sys.executable, '-c', code], env=env, capture_output=True, text=True, timeout=120)
    assert done.stdout.strip() == "[] {'state': 'unread'}", done.stderr


def test_a_tuner_that_cannot_be_loaded_harms_nothing_else(build, monkeypatch):
    ctl, api = app()
    monkeypatch.setitem(sys.modules, 'overtime_roster.app.tuner', None)      # its import fails
    monkeypatch.delattr('overtime_roster.app.tuner')
    assert 'error' in api.suite_tuner_open()
    ctl.builds_changed()
    first = ctl.host.first()['slices']
    assert first['suite']['pages'] and first['setup'] and first['suite_tuner'] == {'state': 'unread'}


def test_the_page_is_loaded_apart_from_the_other_suite_pages():
    text = (WEB / 'suite.js').read_text(encoding='utf-8')
    assert "import('./suite-tuner.js')" in text and not re.search(r"from '\./suite-tuner\.js'", text)
    assert re.search(r'<\$\{Alone\}><\$\{page\.View\}', text)


# --- where it works -------------------------------------------------------------------------------------------------------------
def opened(expect_state='refused'):
    ctl, api = app()
    api.suite_tuner_open()
    jobwait.settle(ctl)
    v = view(ctl)
    assert v['state'] == expect_state
    if expect_state == 'refused':
        for reply in (api.suite_tuner_list({}), api.suite_tuner_set('gPuckFrames', 3), api.suite_tuner_apply(), api.suite_tuner_reset_all()):
            assert 'error' in reply
        assert 'can_apply' not in v and ctl.shell.asking is None
    return v.get('text')


@pytest.mark.parametrize('version', ['1.1.2', '1.0.9', ''])
def test_an_older_emulator_offers_nothing(build, monkeypatch, version):
    monkeypatch.setattr(builds, '_file_version', lambda path: version)
    before = tree(build)
    assert '1.1.3 or newer' in opened()
    assert tree(build) == before


def test_another_build_offers_nothing(build, two_builds):
    ctl, api = app()
    ctl.builds.pick('hajdeo')
    api.suite_tuner_open()
    assert view(ctl) == {'state': 'refused', 'text': tuner.MSG_BUILD, 'gen': 0}


def test_no_build_and_no_game(build, monkeypatch):
    (build / 'game' / 'eboot.bin').unlink()
    assert opened() == tuner.MSG_GAME
    monkeypatch.setenv('OT24_VRAM_ROOT', str(build / 'nothing'))
    assert opened() == tuner.MSG_BUILD


@pytest.mark.parametrize('data', [b'', b'not a game', b'\x7fELF' + bytes(300)])
def test_an_unknown_eboot_offers_nothing(build, data):
    (build / 'game-UPDATE' / 'eboot.bin').write_bytes(data)
    assert opened() == tuner.MSG_UNKNOWN


def test_an_eboot_with_too_few_settings_is_not_known(build, monkeypatch):
    monkeypatch.setattr(tuner, 'FEWEST', 6)
    assert opened() == tuner.MSG_UNKNOWN


def test_an_eboot_in_a_mods_folder_is_refused(build):
    put_game(build / 'game-mods', program(), '01.60')
    assert 'game-mods' in opened()


def test_the_updates_eboot_is_the_one_read(build):
    game = str(build / 'game' / 'eboot.bin')
    assert tuner.played_eboot(game) == str(build / 'game-UPDATE' / 'eboot.bin')
    (build / 'game-UPDATE' / 'eboot.bin').unlink()
    assert tuner.played_eboot(game) == game
    (build / 'game-UPDATE').rename(build / 'game-patch')
    put_game(build / 'game-patch', program(), '01.60')
    assert tuner.played_eboot(game) == str(build / 'game-patch' / 'eboot.bin')


# --- the list -------------------------------------------------------------------------------------------------------------------
def test_the_list_shows_names_values_ranges_and_groups(page):
    _ctl, api = page
    r = api.suite_tuner_list({})
    assert [x['key'] for x in r['rows']] == ['gSkateSpeedNarrow', 'gGoalieSaveWide', 'gPuckFrames', 'gCF_Switch', 'Shot Power - Slap']
    assert r['rows'][1] == {'key': 'gGoalieSaveWide', 'name': 'gGoalieSaveWide', 'words': 'Goalie Save Wide', 'about': '', 'kind': 'float', 'value': 0.8,
                            'game': 0.8, 'lo': -1.0, 'hi': 90.0, 'changed': False, 'waiting': False}
    assert {g['id'] for g in r['groups'] if g['count']} == {'skating', 'goalies', 'puck', 'feedback', 'shooting'}
    assert [x['key'] for x in api.suite_tuner_list({'group': 'goalies'})['rows']] == ['gGoalieSaveWide']
    assert [x['key'] for x in api.suite_tuner_list({'text': 'SPEED skate'})['rows']] == ['gSkateSpeedNarrow']
    assert api.suite_tuner_list({'text': 'nothing like it'})['total'] == 0
    for odd in (None, 7, {'offset': 'x'}, {'offset': -5}, {'offset': 10 ** 9}, {'group': 3}):
        assert 'rows' in api.suite_tuner_list(odd)


def test_a_page_of_rows_never_holds_more_than_its_size(page, monkeypatch):
    monkeypatch.setattr(tuner, 'PAGE', 2)
    _ctl, api = page
    assert [len(api.suite_tuner_list({'offset': n, 'limit': 9999})['rows']) for n in (0, 2, 4)] == [2, 2, 1]


def test_settings_have_plain_names_and_are_found_by_other_words(build):
    p = Program()
    p.add('gPuckFrames', T.INT, 2, 0, 50)
    p.add('gPickupStickRadius', T.FLOAT, 0.75, 0.0, 5.0)
    p.add('gGoalieMaxChallengeFeetAggressiveGoalie', T.FLOAT, 8.25, 0.0, 100.0)
    (build / 'game-UPDATE' / 'eboot.bin').write_bytes(p.build())
    ctl, api = app()
    api.suite_tuner_open()
    jobwait.settle(ctl)

    def keys(**ask):
        return [x['key'] for x in api.suite_tuner_list(ask)['rows']]
    first = api.suite_tuner_list({})['rows'][0]
    assert first['words'] == 'Stick reach for a loose puck' and first['name'] == 'gPickupStickRadius' and 'feet' in first['about']
    assert keys()[-1] == 'gPuckFrames'                    # no plain name: after the others
    assert keys(text='stick reach') == keys(text='gPickupStickRadius') == ['gPickupStickRadius']
    assert keys(text='goaltenders depth') == ['gGoalieMaxChallengeFeetAggressiveGoalie']
    assert len(keys(group='known')) == 2


def test_the_guarding_effort_is_plain_and_in_the_ice_house_preset():
    from overtime_roster.app import tuner_presets
    from overtime_roster.app.tuner_words import NAMES
    plain, other, about = NAMES['gGuardingActionEffort']
    assert plain == "Computer's effort when guarding you" and about
    ice = next(p for p in tuner_presets.PRESETS if p[0] == 'icehouse')
    assert ice[4]['gGuardingActionEffort'] == 0.95


def test_a_setting_without_its_label_shows_its_plain_name(build):
    p = Program()
    p.add_carried_label('gGuardingActionEffort', T.FLOAT, 0.5, 0.0, 1.0, about='Effort', path='AI/Checking/CPU/Guarding')
    put_game(build / 'game-UPDATE', p.build(), '01.60')
    ctl, api = app()
    api.suite_tuner_open()
    jobwait.settle(ctl)
    row = api.suite_tuner_list({})['rows'][0]
    assert row['key'] == row['name'] == 'gGuardingActionEffort'
    assert row['words'] == "Computer's effort when guarding you" and row['about']
    assert [x['key'] for x in api.suite_tuner_list({'text': 'computer guarding effort'})['rows']] == ['gGuardingActionEffort']
    api.suite_tuner_preset('icehouse', True)
    changed = api.suite_tuner_list({'changed': True})['rows']
    assert [(x['name'], x['value']) for x in changed] == [('gGuardingActionEffort', 0.95)]


def test_every_plain_name_is_its_own():
    from overtime_roster.app.tuner_words import ALSO, NAMES, spelled
    assert len({n for n, _other, _about in NAMES.values()}) == len(NAMES)
    assert all(k == k.lower() and ' ' not in k for k in ALSO) and 'goalie' in spelled('goalies') and spelled('puck') == ('puck',)


def test_words_and_groups():
    assert tuner.words_of('gMinSpeedForHop') == 'Min Speed For Hop' and tuner.words_of('Max ticks before goal') == 'Max ticks before goal'
    assert tuner.group_of('gOneTimerWindow') == 'shooting' and tuner.group_of('Something Else') == 'other'
    assert set(tuner.LABELS) == {g[0] for g in tuner.GROUPS} | {'other'}


# --- changing, Apply, Reset -----------------------------------------------------------------------------------------------------
def test_apply_writes_only_the_one_file_with_the_bytes_that_were_there(page, build):
    ctl, api = page
    before = tree(build)
    assert api.suite_tuner_set('gSkateSpeedNarrow', '7,5')['row']['value'] == 7.5
    api.suite_tuner_set('gPuckFrames', 9)
    api.suite_tuner_set('gCF_Switch', False)
    api.suite_tuner_set('Shot Power - Slap', 0.75)
    assert tree(build) == before                                    # nothing before Apply
    assert view(ctl)['changed'] == 4 and view(ctl)['pending']
    assert api.suite_tuner_apply() == {'ok': True}
    after = tree(build)
    name = os.path.join('user', 'patches', tuner.FILE)
    assert set(after) - set(before) == {name} and all(after[k] == v for k, v in before.items())
    root = ET.fromstring(after[name])
    assert [m.get('AppVer') for m in root.iter('Metadata')] == ['01.60']
    rows = [(int(x.get('Address'), 16) - T.BASE, bytes.fromhex(x.get('Expect')), bytes.fromhex(x.get('Value'))) for x in root.iter('Line')]
    emulate(program(), rows)                                        # every expected byte is in the eboot
    catalog = T.scan(program())
    assert T.applied(catalog, after[name].decode()) == {'gSkateSpeedNarrow': 7.5, 'gPuckFrames': 9, 'gCF_Switch': 0, 'Shot Power - Slap': 0.75}
    assert not view(ctl)['pending'] and not any(x['waiting'] for x in api.suite_tuner_list({})['rows'])


def test_a_value_is_clamped_to_its_range_and_text_is_refused(page):
    _ctl, api = page
    assert api.suite_tuner_set('gSkateSpeedNarrow', 1e9)['row']['value'] == 100
    assert api.suite_tuner_set('gGoalieSaveWide', '-50')['row']['value'] == -1
    for bad in ('fast', '', 'nan', None, [1], True, float('nan'), '1e999x'):
        r = api.suite_tuner_set('gSkateSpeedNarrow', bad)
        assert 'error' in r and r['row']['value'] == 100, bad
    assert 'error' in api.suite_tuner_set('gPuckFrames', 2.5)
    for key in ('gNoSuch', None, ['x']):
        assert 'error' in api.suite_tuner_set(key, 1)


def test_reset_of_one_setting_and_of_all_takes_the_file_away(page, build):
    ctl, api = page
    before = tree(build)
    api.suite_tuner_set('gSkateSpeedNarrow', 7)
    api.suite_tuner_set('gPuckFrames', 9)
    api.suite_tuner_apply()
    assert api.suite_tuner_reset('gPuckFrames')['row']['changed'] is False
    assert [x['key'] for x in api.suite_tuner_list({'changed': True})['rows']] == ['gSkateSpeedNarrow']
    api.suite_tuner_reset_all()
    assert xml_of(build).exists()                                   # it asks first
    answer(ctl, 'reset')
    assert not xml_of(build).exists() and tree(build) == before
    assert view(ctl)['changed'] == 0 and not view(ctl)['can_reset'] and not view(ctl)['can_apply']


def test_apply_without_changes_takes_the_file_away(page, build):
    ctl, api = page
    api.suite_tuner_set('gPuckFrames', 9)
    api.suite_tuner_apply()
    api.suite_tuner_set('gPuckFrames', 2)                           # the game's own value
    assert view(ctl)['can_apply']
    api.suite_tuner_apply()
    assert not xml_of(build).exists()


@pytest.mark.parametrize('silent', [False, True])
def test_nothing_is_written_while_the_game_runs(page, build, monkeypatch, silent):
    ctl, api = page
    api.suite_tuner_set('gPuckFrames', 9)
    api.suite_tuner_apply()
    held = xml_of(build).read_bytes()

    def running():
        if silent:
            raise OSError('Windows does not answer')
        return True
    monkeypatch.setattr(procs, 'game_running', running)
    api.suite_tuner_set('gPuckFrames', 10)
    assert 'NHL 24' in api.suite_tuner_apply()['error']
    api.suite_tuner_reset_all()
    assert 'error' in answer(ctl, 'reset')
    assert xml_of(build).read_bytes() == held and view(ctl)['changed'] == 1


def test_apply_waits_for_another_job(page, build):
    ctl, api = page
    api.suite_tuner_set('gPuckFrames', 9)
    with ctl.working('Updating the build...'):
        assert 'Updating the build' in api.suite_tuner_apply()['error']
    assert not xml_of(build).exists()


def test_a_file_changed_outside_is_not_written_over_unseen(page, build):
    ctl, api = page
    api.suite_tuner_set('gPuckFrames', 9)
    xml_of(build).parent.mkdir(exist_ok=True)
    xml_of(build).write_text('mine')
    assert 'changed outside' in api.suite_tuner_apply()['error'] and xml_of(build).read_text() == 'mine'
    assert view(ctl)['stale']
    assert api.suite_tuner_apply() == {'ok': True}                  # now the player has been told
    assert b'mine' in [p.read_bytes() for p in pathlib.Path(configfile.backups('hajdeo-vram')).iterdir()]


def test_a_patches_folder_that_is_a_link_is_refused(page, build, monkeypatch, tmp_path):
    _ctl, api = page
    api.suite_tuner_set('gPuckFrames', 9)
    real = os.path.realpath
    monkeypatch.setattr(tuner.os.path, 'realpath', lambda p: str(tmp_path / 'other' / 'patches') if str(p).endswith('patches') else real(p))
    assert 'link' in api.suite_tuner_apply()['error'] and not xml_of(build).exists()


# --- another game file ----------------------------------------------------------------------------------------------------------
def test_another_eboot_is_read_again_before_anything_is_written(page, build):
    ctl, api = page
    api.suite_tuner_set('gPuckFrames', 9)
    put_game(build / 'game-UPDATE', program(speed=6.0) + b'\0', '01.60')
    assert 'changed' in api.suite_tuner_apply()['error'] and not xml_of(build).exists()
    assert view(ctl)['state'] == 'unread'
    api.suite_tuner_open()
    jobwait.settle(ctl)
    rows = {x['key']: x for x in api.suite_tuner_list({})['rows']}
    assert rows['gSkateSpeedNarrow']['game'] == 6 and rows['gPuckFrames']['value'] == 9 and rows['gPuckFrames']['waiting']


def test_a_tuning_of_another_eboot_is_told(page, build):
    _ctl, api = page
    api.suite_tuner_set('gPuckFrames', 9)
    api.suite_tuner_apply()
    put_game(build / 'game-UPDATE', program(speed=6.0) + b'\0', '01.60')
    ctl, api = app()
    api.suite_tuner_open()
    jobwait.settle(ctl)
    assert view(ctl)['stale'] == tuner.MSG_STALE and view(ctl)['can_apply'] and view(ctl)['applied'] == 0
    api.suite_tuner_apply()
    assert not view(ctl)['stale'] and view(ctl)['applied'] == 1


def test_the_settings_are_read_once_for_one_eboot(page, monkeypatch):
    ctl, api = page
    monkeypatch.setattr(tuner, 'read', lambda *a: pytest.fail('read again'))
    api.suite_tuner_open()
    ctl.builds_changed()
    assert view(ctl)['state'] == 'unread'
    api.suite_tuner_open()
    assert view(ctl)['state'] == 'ready'


def test_opening_waits_while_another_job_runs(build):
    ctl, api = app()
    with ctl.working('Reading the roster...'):
        assert api.suite_tuner_open() == {'ok': True} and view(ctl)['state'] == 'unread'
    api.suite_tuner_open()
    jobwait.settle(ctl)
    assert view(ctl)['state'] == 'ready'


# --- kept, saved and loaded -----------------------------------------------------------------------------------------------------
def test_changes_are_there_after_a_restart(page):
    _ctl, api = page
    api.suite_tuner_set('gPuckFrames', 9)
    ctl, api = app()
    api.suite_tuner_open()
    jobwait.settle(ctl)
    assert view(ctl)['changed'] == 1 and view(ctl)['pending']


def test_a_broken_kept_file_falls_back_to_what_is_in_the_build(page):
    _ctl, api = page
    api.suite_tuner_set('gPuckFrames', 9)
    api.suite_tuner_apply()
    with open(paths.app_path('tuner', 'hajdeo-vram.json'), 'w') as f:
        f.write('{')
    ctl, api = app()
    api.suite_tuner_open()
    jobwait.settle(ctl)
    assert view(ctl)['changed'] == 1 and not view(ctl)['pending']


def test_save_and_load_share_names_and_values_only(page, tmp_path):
    ctl, api = page
    assert 'error' in api.suite_tuner_save(str(tmp_path))
    api.suite_tuner_set('gGoalieSaveWide', 0.9)
    assert api.suite_tuner_save('') == {'type': True}               # no Windows picker here
    first, second = (api.suite_tuner_save(str(tmp_path))['path'] for _ in range(2))
    assert first != second
    assert json.loads(pathlib.Path(first).read_text()) == {'format': tuner.FORMAT, 'game': '01.60', 'values': {'gGoalieSaveWide': 0.9}}
    api.suite_tuner_set('gGoalieSaveWide', 3)
    api.suite_tuner_load(first)
    assert view(ctl)['changed'] == 1
    answer(ctl, 'load')
    assert {x['key']: x['value'] for x in api.suite_tuner_list({'changed': True})['rows']} == {'gGoalieSaveWide': 0.9}


def test_a_loaded_tuning_is_checked_value_by_value(page, tmp_path):
    ctl, api = page
    f = tmp_path / 't.json'
    f.write_text(json.dumps({'format': tuner.FORMAT, 'game': '01.60', 'values': {
        'gSkateSpeedNarrow': 5000, 'gPuckFrames': 'x', 'gNoSuch': 1, 'gCF_Switch': None, 'gGoalieSaveWide': 0.8, 'Shot Power - Slap': 1}}))
    api.suite_tuner_load(str(f))
    assert {x['key']: x['value'] for x in api.suite_tuner_list({'changed': True})['rows']} == {'gSkateSpeedNarrow': 100, 'Shot Power - Slap': 1}
    assert '3 not in this game left out' in ctl.status['text'] and '1 moved into range' in ctl.status['text']


@pytest.mark.parametrize('text', ['', '[]', '{}', '{"format": "x", "values": {}}', '[' * 5000, '{"format": "overtime-nhl24-tuning", "values": 3}'])
def test_another_file_is_not_loaded(page, tmp_path, text):
    _ctl, api = page
    f = tmp_path / 't.json'
    f.write_text(text)
    assert api.suite_tuner_load(str(f)) == {'error': tuner.MSG_FILE}
    assert api.suite_tuner_load(str(tmp_path)) == {'error': tuner.MSG_FILE}


def test_a_name_used_twice_is_not_taken_from_another_version():
    p = Program()
    p.add('Enabled', T.INT, 1, 0, 5)
    p.add('Enabled', T.INT, 2, 0, 5)
    catalog = T.scan(p.build())
    text = tuner.dump({'Enabled #2': 4}, '01.60')
    assert tuner.parse(text, catalog, '01.60') == ({'Enabled #2': 4}, 0, 0) and tuner.parse(text, catalog, '01.00') == ({}, 1, 0)


# --- the parts of the table -----------------------------------------------------------------------------------------------------
def test_the_part_is_registered_with_its_page_file():
    assert registry.slices()['suite_tuner'] == 'tuner'
    calls = {n for n, (key, _m) in registry.calls().items() if key == 'tuner'}
    text = (WEB / 'suite-tuner.js').read_text(encoding='utf-8')
    used = set(re.findall(r"call\('(\w+)'", text)) | {'suite_tuner_save', 'suite_tuner_load'}
    assert used == calls and 'call(`suite_tuner_${what}`' in text


def test_a_preset_goes_into_the_changes_and_out_again(page, build, monkeypatch):
    ctl, api = page
    monkeypatch.setattr(tuner.tuner_presets, 'PRESETS', (('a', 'A', 'Me', 'x', {'gSkateSpeedNarrow': 4, 'gCF_Switch': 0, 'gNotHere': 1}),
                                                         ('b', 'B', 'Me', 'x', {'gNotHere': 1})))
    api.suite_tuner_set('gPuckFrames', 9)
    first, none = view(ctl)['presets']
    assert (first['count'], first['left'], first['on']) == (2, 1, False) and (none['count'], none['on']) == (0, False)
    gen = view(ctl)['gen']
    api.suite_tuner_preset('a', True)
    assert view(ctl)['presets'][0]['on'] and view(ctl)['changed'] == 3 and view(ctl)['gen'] > gen and view(ctl)['pending']
    assert not (build / 'user' / 'patches' / tuner.FILE).exists()       # nothing before Apply
    api.suite_tuner_set('gSkateSpeedNarrow', 6)
    assert not view(ctl)['presets'][0]['on']
    api.suite_tuner_preset('a', False)
    assert view(ctl)['changed'] == 1 and api.suite_tuner_list({'changed': True})['rows'][0]['name'] == 'gPuckFrames'
    for bad in ('b', 'nothing', None, []):
        api.suite_tuner_preset(bad, True)
        assert view(ctl)['changed'] == 1


def test_the_presets_name_each_setting_once_and_who_played_with_it():
    codes = [c for p in tuner.tuner_presets.PRESETS for c in p[4]]
    assert len(codes) == len(set(codes)) and len({p[0] for p in tuner.tuner_presets.PRESETS}) == len(tuner.tuner_presets.PRESETS)
    assert all(p[1] and p[2] and p[3] and p[4] for p in tuner.tuner_presets.PRESETS)


def test_a_preset_gives_the_players_own_numbers_back(page, build, monkeypatch):
    ctl, api = page
    monkeypatch.setattr(tuner.tuner_presets, 'PRESETS', (('a', 'A', 'Me', 'x', {'gSkateSpeedNarrow': 4, 'gPuckFrames': 7}),))
    shown = lambda: {r['name']: r['value'] for r in api.suite_tuner_list({'changed': True})['rows']}
    api.suite_tuner_set('gSkateSpeedNarrow', 6)
    api.suite_tuner_preset('a', True)
    assert shown() == {'gSkateSpeedNarrow': 4, 'gPuckFrames': 7} and '1 number of your own is replaced' in ctl.status['text']
    api.suite_tuner_preset('a', False)
    assert shown() == {'gSkateSpeedNarrow': 6} and 'Your own numbers are back' in ctl.status['text']
    api.suite_tuner_preset('a', True)
    api.suite_tuner_set('gPuckFrames', 9)
    row = view(ctl)['presets'][0]
    assert not row['on'] and row['part'] == 1
    api.suite_tuner_preset('a', False)
    assert shown() == {'gSkateSpeedNarrow': 6} and view(ctl)['presets'][0]['part'] == 0
    api.suite_tuner_preset('a', True)
    ctl.parts['tuner'].tuner._write({})             # what Reset all does once it is confirmed
    api.suite_tuner_preset('a', False)
    assert shown() == {}
