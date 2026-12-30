"""The Setup tab's part: looking writes nothing, folders, the build with the memory fix, copying rosters."""
import os
import pathlib
import shutil
import threading

import pytest

from nhl24_core import slots
from overtime_roster.app import builds as B, configfile, pcinfo, procs, rostercopy
from overtime_roster.window import main as app_main
from setup_kit import install, tree

SAVES = os.environ.get('OT24_TEST_SAVES', '')
real_saves = pytest.mark.skipif(not os.path.isdir(os.path.join(SAVES, 'RosterCustom0')), reason='OT24_TEST_SAVES names no copied roster')


@pytest.fixture
def app(tmp_path, monkeypatch):
    roots = {i: install(tmp_path / 'b' / f'{n}', i) for i, n in (('hilals', 'v1.0.2'), ('hajdeo', 'v0.9.5'), (B.VRAM, 'emulator/dist'))}
    for i, root in roots.items():
        monkeypatch.setenv(B.ENV[i], str(root))
    monkeypatch.setattr(procs, 'game_running', lambda: False)
    monkeypatch.setattr(slots, 'game_running', lambda: False)
    _host, ctl, api = app_main.build(reopen=False)
    ctl.roots = roots
    return ctl, api


def wait(ctl):
    """Until the job is over and its last step (done, which runs after the busy flag is free) has been."""
    for t in threading.enumerate():
        if t.name == 'job':
            t.join(60)
    assert not ctl.busy


def test_looking_at_everything_writes_nothing(app):
    ctl, api = app
    before = tree(*ctl.roots.values())
    for ident in (*B.IDS, 'hilals'):
        api.setup_build(ident)
        for tab in app_main.TABS:
            api.tab(tab)
        api.setup_refresh()
        api.setup_look()
        api.setup_settings()
        api.setup_input('pad')
        api.setup_input('keys')
        api.setup_copy_targets('RosterCustom0')
        ctl.parts['setup'].view()
    assert tree(*ctl.roots.values()) == before


def test_the_memory_fix_is_the_default_build(app, monkeypatch):
    ctl, api = app
    assert ctl.builds.current.id == B.VRAM                   # the memory-fix build is the one the app starts on
    api.setup_build('hilals')
    assert ctl.builds.current.id == 'hilals'                 # a pick is remembered
    monkeypatch.setenv(B.ENV['hilals'], 'gone')
    monkeypatch.setenv(B.ENV['hajdeo'], 'gone')
    ctl.builds.refresh()
    assert [b.id for b in ctl.builds.all()] == [B.VRAM] and ctl.builds.current.id == B.VRAM
    assert ctl.builds.get(B.VRAM).label == 'Tallcedar-native'
    os.remove(ctl.roots[B.VRAM] / 'nhl24.exe')          # the folder is there, the program is not (yet)
    ctl.builds.refresh()
    assert ctl.builds.all() == [] and ctl.parts['setup'].view()['builds'] == []


def test_the_memory_fix_is_found_in_its_place(tmp_path):
    assert B.find_vram([str(tmp_path)]) == ''
    (tmp_path / 'emulator' / 'dist').mkdir(parents=True)
    assert B.find_vram([str(tmp_path)]) == ''
    (tmp_path / 'emulator' / 'dist' / 'nhl24.exe').write_bytes(b'MZ')
    assert B.find_vram([str(tmp_path)]) == str(tmp_path / 'emulator' / 'dist')


def test_setting_up_the_memory_fix(app):
    ctl, api = app
    vram, twin = ctl.roots[B.VRAM], ctl.roots['hajdeo']
    api.setup_build(B.VRAM)
    view = ctl.parts['setup'].view()
    assert not view['vram']['ready'] and str(twin / 'game') in [g['path'] for g in view['vram']['games']]
    assert 'no game yet' in view['problems'][0]['text'] and 'fps' in view['card']
    (twin / 'user' / 'config.json').write_bytes((twin / 'user' / 'config.json').read_bytes().replace(b'"volume_slider": 100', b'"volume_slider": 55'))
    before = tree(twin, ctl.roots['hilals'])
    assert 'error' in api.setup_vram(str(vram), True, False)            # no game there
    assert api.setup_vram(str(twin / 'game'), True, False) == {'ok': True}
    assert (vram / 'user' / 'game_path.txt').read_bytes() == f"{twin / 'game' / 'eboot.bin'}\r\n".encode()
    assert (vram / 'user' / 'config.json').read_bytes() == (twin / 'user' / 'config.json').read_bytes()
    # one game for every build: hilals is pointed at the same game too; HajDEO's own files stay as they were
    after = tree(twin, ctl.roots['hilals'])
    added = {k: v for k, v in after.items() if k not in before}
    assert list(added) == [str(ctl.roots['hilals'] / 'user' / 'game_path.txt')]
    assert all(after[k] == v for k, v in before.items())
    assert ctl.builds.current.playable


def test_find_game_and_auto(app, tmp_path, monkeypatch):
    ctl, api = app
    home = tmp_path / 'app-folder'
    home.mkdir()
    monkeypatch.setattr(B, 'app_folder', lambda: str(home))
    game = tmp_path / 'elsewhere'
    game.mkdir()
    assert 'eboot.bin' in api.setup_find_set(str(game))['error']
    (game / 'eboot.bin').write_bytes(b'x')
    api.setup_find_set(f'"{game}"')
    named = {i: root / 'user' / 'game_path.txt' for i, root in ctl.roots.items()}
    # one game for every build: each has its own user folder, all point at the same game
    assert all(b.eboot == str(game / 'eboot.bin') for b in ctl.builds.all())
    assert named['hilals'].exists() and named['hajdeo'].exists() and named[B.VRAM].exists()
    assert named['hilals'].read_bytes() == f"{game / 'eboot.bin'}\r\n".encode()
    folders = {f['key']: f for f in ctl.parts['setup'].view()['build']['folders']}
    assert folders['game']['custom'] and folders['game']['path'] == str(game)
    api.setup_auto('game')
    assert not named['hilals'].exists()
    assert ctl.builds.get('hilals').eboot == str(ctl.roots['hilals'] / 'game' / 'eboot.bin')
    api.setup_find_set(str(game))
    api.setup_find_set(str(ctl.roots['hilals'] / 'game'))            # its own folder needs no file, as in its launcher
    assert not named['hilals'].exists()
    bad = tmp_path / 'Hráč'
    bad.mkdir()
    (bad / 'eboot.bin').write_bytes(b'x')
    assert 'special letters' in api.setup_find_set(str(bad))['error'] and not named['hilals'].exists()


def test_a_card_choice_is_written_and_one_from_an_old_page_is_not(app):
    ctl, api = app
    card = ctl.parts['setup'].view()['card']
    assert api.setup_set('vsync', True, card['rev']) == {'ok': True}
    now = ctl.parts['setup'].view()['card']
    assert now['vsync'] and now['rev'] != card['rev']
    assert 'outside this app' in api.setup_set('vsync', False, card['rev'])['error']
    assert ctl.parts['setup'].view()['card']['vsync']
    reply = api.setup_settings_save({'General.volume_slider': 10}, card['rev'])
    assert reply['changed'] and api.setup_settings_save({'General.volume_slider': 10}, now['rev'])['rev'] != now['rev']


def test_a_change_from_outside_is_noticed(app, monkeypatch):
    ctl, api = app
    api.setup_look()
    told = []
    monkeypatch.setattr(ctl, 'changed', lambda *names: told.extend(names))
    monkeypatch.setattr(pcinfo, 'memory', lambda: None)
    api.setup_look()
    told.clear()
    api.setup_look()
    assert told == []
    path = pathlib.Path(ctl.builds.current.config)
    path.write_bytes(path.read_bytes() + b'\n')
    api.setup_look()
    assert 'setup' in told


def test_a_copy_is_refused_while_the_game_runs(app, monkeypatch):
    ctl, api = app
    monkeypatch.setattr(procs, 'game_running', lambda: True)
    assert 'running' in api.setup_copy('RosterCustom0', 'hajdeo', 'RosterCustom0')['error']
    monkeypatch.setattr(slots, 'game_running', lambda: True)
    with pytest.raises(rostercopy.CopyError, match='running'):
        rostercopy.copy(ctl.builds.get('hilals'), 'RosterCustom0', ctl.builds.get('hajdeo'), 'RosterCustom0')


@real_saves
def test_copying_a_roster(app, tmp_path):
    ctl, api = app
    api.setup_build('hilals')
    hilals, hajdeo = ctl.builds.get('hilals'), ctl.builds.get('hajdeo')
    for b in (hilals, hajdeo):
        shutil.copytree(os.path.join(SAVES, 'RosterCustom0'), os.path.join(b.save_dir, 'RosterCustom0'))
    source, there = tree(hilals.root), tree(hajdeo.save_dir)
    t = {x['id']: x for x in api.setup_copy_targets('RosterCustom0')['targets']}
    assert set(t) == {'hajdeo', B.VRAM} and t['hajdeo']['free'] == 'RosterCustom1'
    api.setup_copy('RosterCustom0', 'hajdeo', 'RosterCustom1')          # a free slot: at once
    wait(ctl)
    assert ctl.status['tone'] == 'good', ctl.status
    copied = slots.read(os.path.join(hajdeo.save_dir, 'RosterCustom1'))
    assert copied.db == slots.read(os.path.join(hilals.save_dir, 'RosterCustom0')).db
    assert {k: v for k, v in tree(hajdeo.save_dir).items() if 'RosterCustom0' in k} == there
    api.setup_copy('RosterCustom0', 'hajdeo', 'RosterCustom0')          # one that is there: only after the question
    assert ctl.shell.asking['title'] == 'Write over that roster?' and not ctl.busy
    ctl.shell.answer(ctl.shell.asking['id'], 'back')
    assert {k: v for k, v in tree(hajdeo.save_dir).items() if 'RosterCustom0' in k} == there
    api.setup_copy('RosterCustom0', 'hajdeo', 'RosterCustom0')
    ctl.shell.answer(ctl.shell.asking['id'], 'copy')
    wait(ctl)
    kept = os.listdir(tmp_path / 'app' / 'backups')
    assert any(n.startswith('RosterCustom0_') for n in kept) and tree(hilals.root) == source
    api.setup_vram(str(pathlib.Path(hajdeo.root) / 'game'), False, True)
    wait(ctl)
    vram = ctl.builds.get(B.VRAM)
    assert sorted(os.listdir(vram.save_dir)) == ['RosterCustom0', 'RosterCustom1']
    assert sorted(os.listdir(pathlib.Path(vram.save_dir).parents[1])) == ['inputs', 'savedata', 'trophy']
    with pytest.raises(rostercopy.CopyError, match='already'):
        rostercopy.copy(hilals, 'RosterCustom0', hajdeo, 'RosterCustom0')


def test_backups_of_settings_stay_apart_from_the_rosters(app):
    ctl, api = app
    api.setup_build('hilals')
    api.setup_set('vsync', True, ctl.parts['setup'].view()['card']['rev'])
    assert os.listdir(configfile.backups('hilals')) == ['first-config.json']


def test_only_dist_of_the_workshop_is_a_build(app, tmp_path, monkeypatch):
    """emulator\\records holds an unsafe old nhl24.exe: never found, and refused when picked by hand or left in the settings."""
    ctl, api = app
    top = tmp_path / 'Overtime-NHL24'
    for name in ('records', 'records/old', 'build/nhl24', 'dist'):
        (top / 'emulator' / name).mkdir(parents=True, exist_ok=True)
        (top / 'emulator' / name / 'nhl24.exe').write_bytes(b'MZ')
        (top / 'emulator' / name / 'user').mkdir()
    for parents in ([str(top)], [str(top / 'emulator'), str(top)]):
        monkeypatch.setattr(B, '_parents', lambda p=parents: p)
        assert B.scan() == {}
        assert B.find_vram() == str(top / 'emulator' / 'dist')
    for name in ('records', 'records/old', 'build/nhl24'):
        bad = str(top / 'emulator' / name)
        assert B.read(bad) is None and B.read(bad, B.VRAM) is None
        assert 'not safe' in api.setup_find_set(bad)['error']
    assert 'builds' not in ctl.prefs


def test_the_battery_colours_are_the_players(app):
    ctl, api = app
    look = lambda: ctl.parts['setup'].view()['pad_colours']
    assert look() == {}
    api.setup_pad_colour('low', '#ff00aa')
    api.setup_pad_colour('charging', '#0000ff')
    assert look() == {'low': '#ff00aa', 'charging': '#0000ff'}
    for bad in (('low', 'red'), ('low', None), ('gone', '#ffffff'), ('low', '#ffffff;x')):
        assert 'error' in api.setup_pad_colour(*bad)
    api.setup_pad_colour('low', '')
    assert look() == {'charging': '#0000ff'}
    ctl.prefs['pad_colours'] = ['nonsense']                         # a damaged settings file
    assert look() == {}


FRAME_GEN_DLLS = ('sl.interposer.dll', 'sl.common.dll', 'sl.dlss_g.dll', 'nvngx_dlssg.dll', 'sl.reflex.dll', 'sl.pcl.dll')


def test_frame_gen_switch_only_on_the_1_1_6_exe_and_rtx_40_or_50(app, monkeypatch):
    from overtime_roster.app import emusettings as E
    ctl, api = app
    root = ctl.roots[B.VRAM]
    for name in FRAME_GEN_DLLS:
        (root / name).write_bytes(b'MZ')
    monkeypatch.setattr(ctl.parts['setup'], '_gpu', {'name': 'NVIDIA GeForce RTX 4070', 'rtx': 40, 'dlss': True})
    monkeypatch.setattr(B, '_file_version', lambda path: '1.1.5')
    ctl.builds.refresh()
    assert 'frame_gen' not in ctl.parts['setup'].view()['card']
    monkeypatch.setattr(B, '_file_version', lambda path: '1.1.6' if path.startswith(str(root)) else '1.1.5')
    ctl.builds.refresh()
    card = ctl.parts['setup'].view()['card']
    assert ctl.builds.current.id == B.VRAM
    assert card['frame_gen'] is False and card['frame_gen_why'] == ''
    assert 'Experimental' in card['frame_gen_note'] and 'six files do not come with Overtime' in card['frame_gen_note']
    # old build's own nhl24.exe stays hidden even with a newer one beside it
    api.setup_build('hajdeo')
    assert 'frame_gen' not in ctl.parts['setup'].view()['card']
    api.setup_build(B.VRAM)
    # missing NVIDIA files: one line says what is missing; the switch cannot be turned on
    (root / 'sl.reflex.dll').unlink()
    card = ctl.parts['setup'].view()['card']
    assert card['frame_gen'] is False and card['frame_gen_why'] == 'Missing beside nhl24.exe: sl.reflex.dll'
    start = open(ctl.builds.current.config, 'rb').read()
    reply = api.setup_set('frame_gen', True, card['rev'])
    assert 'sl.reflex.dll' in reply['error'] and open(ctl.builds.current.config, 'rb').read() == start
    (root / 'sl.reflex.dll').write_bytes(b'MZ')
    # wrong card: hidden and refused
    monkeypatch.setattr(ctl.parts['setup'], '_gpu', {'name': 'NVIDIA GeForce RTX 3060', 'rtx': 30, 'dlss': True})
    card = ctl.parts['setup'].view()['card']
    assert 'frame_gen' not in card
    start = open(ctl.builds.current.config, 'rb').read()
    reply = api.setup_set('frame_gen', True, card['rev'])
    assert 'RTX 40' in reply['error'] and open(ctl.builds.current.config, 'rb').read() == start


def test_frame_gen_on_turns_vsync_off_and_off_puts_it_back(app, monkeypatch):
    from overtime_roster.app import emusettings as E
    ctl, api = app
    root, build = ctl.roots[B.VRAM], ctl.builds.get(B.VRAM)
    for name in FRAME_GEN_DLLS:
        (root / name).write_bytes(b'MZ')
    monkeypatch.setattr(ctl.parts['setup'], '_gpu', {'name': 'NVIDIA GeForce RTX 5080', 'rtx': 50, 'dlss': True})
    monkeypatch.setattr(B, '_file_version', lambda path: '1.1.6' if path.startswith(str(root)) else '1.1.5')
    ctl.builds.refresh()
    build = ctl.builds.get(B.VRAM)
    for before in ('Fifo', 'Immediate'):
        E.save(build, {'GPU.present_mode': before}, configfile.load(build.config)[1])
        card = ctl.parts['setup'].view()['card']
        assert card['vsync'] is (before == 'Fifo')
        assert api.setup_set('frame_gen', True, card['rev']) == {'ok': True}
        cfg = E.read(build)
        assert cfg['GPU']['frame_gen'] == 'dlss' and cfg['GPU']['present_mode'] == 'Mailbox'
        assert ctl.prefs['setup']['frame_gen_vsync'][B.VRAM] == before
        assert 'V-Sync goes off' in ctl.status['text']
        now = ctl.parts['setup'].view()['card']
        assert now['frame_gen'] is True and now['vsync'] is False and 'V-Sync goes off' in now['frame_gen_note']
        assert 'V-Sync' in api.setup_set('vsync', True, now['rev'])['error']
        assert E.read(build)['GPU']['present_mode'] == 'Mailbox'
        assert api.setup_set('frame_gen', False, now['rev']) == {'ok': True}
        cfg = E.read(build)
        assert cfg['GPU']['frame_gen'] == 'off' and cfg['GPU']['present_mode'] == before
        assert B.VRAM not in (ctl.prefs.get('setup', {}).get('frame_gen_vsync') or {})
        back = ctl.parts['setup'].view()['card']
        assert back['frame_gen'] is False and back['vsync'] is (before == 'Fifo')


def test_frame_gen_off_to_on_always_remembers_the_present_mode_now(app, monkeypatch):
    from overtime_roster.app import emusettings as E
    ctl, api = app
    root = ctl.roots[B.VRAM]
    for name in FRAME_GEN_DLLS:
        (root / name).write_bytes(b'MZ')
    monkeypatch.setattr(ctl.parts['setup'], '_gpu', {'name': 'NVIDIA GeForce RTX 4070', 'rtx': 40, 'dlss': True})
    monkeypatch.setattr(B, '_file_version', lambda path: '1.1.6' if path.startswith(str(root)) else '1.1.5')
    ctl.builds.refresh()
    build = ctl.builds.get(B.VRAM)
    E.save(build, {'GPU.present_mode': 'Fifo'}, configfile.load(build.config)[1])
    card = ctl.parts['setup'].view()['card']
    assert api.setup_set('frame_gen', True, card['rev']) == {'ok': True}
    assert ctl.prefs['setup']['frame_gen_vsync'][B.VRAM] == 'Fifo'
    # turned off directly in config.json, leaving Mailbox; then Mailbox picked while off; then on again
    cfg = E.read(build)
    cfg['GPU']['frame_gen'] = 'off'
    configfile.write(build, build.config, E.dump(cfg), configfile.load(build.config)[1])
    assert E.read(build)['GPU']['present_mode'] == 'Mailbox'
    rev = api.setup_settings()['rev']
    reply = api.setup_settings_save({'GPU.present_mode': 'Mailbox'}, rev)
    assert 'error' not in reply
    card = ctl.parts['setup'].view()['card']
    assert api.setup_set('frame_gen', True, card['rev']) == {'ok': True}
    assert ctl.prefs['setup']['frame_gen_vsync'][B.VRAM] == 'Mailbox'
    card = ctl.parts['setup'].view()['card']
    assert api.setup_set('frame_gen', False, card['rev']) == {'ok': True}
    assert E.read(build)['GPU']['present_mode'] == 'Mailbox'
    assert B.VRAM not in (ctl.prefs.get('setup', {}).get('frame_gen_vsync') or {})


def test_frame_gen_that_is_on_stays_shown_with_off_possible_when_it_no_longer_qualifies(app, monkeypatch):
    from overtime_roster.app import emusettings as E
    ctl, api = app
    root = ctl.roots[B.VRAM]
    for name in FRAME_GEN_DLLS:
        (root / name).write_bytes(b'MZ')
    monkeypatch.setattr(ctl.parts['setup'], '_gpu', {'name': 'NVIDIA GeForce RTX 4070', 'rtx': 40, 'dlss': True})
    monkeypatch.setattr(B, '_file_version', lambda path: '1.1.6' if path.startswith(str(root)) else '1.1.5')
    ctl.builds.refresh()
    build = ctl.builds.get(B.VRAM)
    E.save(build, {'GPU.present_mode': 'Fifo'}, configfile.load(build.config)[1])
    card = ctl.parts['setup'].view()['card']
    assert api.setup_set('frame_gen', True, card['rev']) == {'ok': True}
    # the build's own exe no longer says 1.1.6, yet the row stays with Off possible
    monkeypatch.setattr(B, '_file_version', lambda path: '1.1.5')
    ctl.builds.refresh()
    card = ctl.parts['setup'].view()['card']
    assert ctl.builds.current.id == B.VRAM and card['frame_gen'] is True
    assert api.setup_set('frame_gen', False, card['rev']) == {'ok': True}
    cfg = E.read(ctl.builds.get(B.VRAM))
    assert cfg['GPU']['frame_gen'] == 'off' and cfg['GPU']['present_mode'] == 'Fifo'
    assert B.VRAM not in (ctl.prefs.get('setup', {}).get('frame_gen_vsync') or {})
    # on again, then the card no longer qualifies and a file is missing: still shown, with Off possible
    monkeypatch.setattr(B, '_file_version', lambda path: '1.1.6' if path.startswith(str(root)) else '1.1.5')
    ctl.builds.refresh()
    card = ctl.parts['setup'].view()['card']
    assert api.setup_set('frame_gen', True, card['rev']) == {'ok': True}
    monkeypatch.setattr(ctl.parts['setup'], '_gpu', {'name': 'NVIDIA GeForce RTX 3060', 'rtx': 30, 'dlss': True})
    (root / 'sl.common.dll').unlink()
    card = ctl.parts['setup'].view()['card']
    assert card['frame_gen'] is True
    assert api.setup_set('frame_gen', False, card['rev']) == {'ok': True}
    cfg = E.read(ctl.builds.get(B.VRAM))
    assert cfg['GPU']['frame_gen'] == 'off' and cfg['GPU']['present_mode'] == 'Fifo'


def test_frame_gen_failed_write_or_stale_page_changes_nothing(app, monkeypatch):
    from overtime_roster.app import emusettings as E
    ctl, api = app
    root = ctl.roots[B.VRAM]
    for name in FRAME_GEN_DLLS:
        (root / name).write_bytes(b'MZ')
    monkeypatch.setattr(ctl.parts['setup'], '_gpu', {'name': 'NVIDIA GeForce RTX 4070', 'rtx': 40, 'dlss': True})
    monkeypatch.setattr(B, '_file_version', lambda path: '1.1.6' if path.startswith(str(root)) else '1.1.5')
    ctl.builds.refresh()
    build = ctl.builds.get(B.VRAM)
    E.save(build, {'GPU.present_mode': 'Fifo'}, configfile.load(build.config)[1])
    card = ctl.parts['setup'].view()['card']
    reply = api.setup_set('frame_gen', True, 'stale-rev')
    assert 'outside this app' in reply['error']
    start = open(build.config, 'rb').read()
    assert not E.get_frame_gen(E.read(build)) and 'frame_gen_vsync' not in (ctl.prefs.get('setup') or {})

    def full(*_a):
        raise OSError(28, 'No space left on device')
    monkeypatch.setattr(configfile.durable, 'replace', full)
    reply = api.setup_set('frame_gen', True, card['rev'])
    assert 'as it was' in reply['error']
    assert open(build.config, 'rb').read() == start
    assert not E.get_frame_gen(E.read(build)) and 'frame_gen_vsync' not in (ctl.prefs.get('setup') or {})


def test_game_settings_present_mode_while_frame_gen_is_on(app, monkeypatch):
    """Game settings cannot put V-Sync back while Frame generation is on; a mode picked there is kept when it is turned off."""
    from overtime_roster.app import emusettings as E
    ctl, api = app
    root = ctl.roots[B.VRAM]
    for name in FRAME_GEN_DLLS:
        (root / name).write_bytes(b'MZ')
    monkeypatch.setattr(ctl.parts['setup'], '_gpu', {'name': 'NVIDIA GeForce RTX 4070', 'rtx': 40, 'dlss': True})
    monkeypatch.setattr(B, '_file_version', lambda path: '1.1.6' if path.startswith(str(root)) else '1.1.5')
    ctl.builds.refresh()
    build = ctl.builds.get(B.VRAM)
    E.save(build, {'GPU.present_mode': 'Fifo'}, configfile.load(build.config)[1])
    card = ctl.parts['setup'].view()['card']
    assert api.setup_set('frame_gen', True, card['rev']) == {'ok': True}
    assert ctl.prefs['setup']['frame_gen_vsync'][B.VRAM] == 'Fifo'
    rev = api.setup_settings()['rev']
    reply = api.setup_settings_save({'GPU.present_mode': 'Fifo', 'General.volume_slider': 10}, rev)
    assert 'Frame generation keeps V-Sync off' in reply['error']
    assert E.read(build)['GPU']['present_mode'] == 'Mailbox' and E.get(E.read(build), 'General', 'volume_slider', 100) != 10
    assert ctl.prefs['setup']['frame_gen_vsync'][B.VRAM] == 'Fifo'
    reply = api.setup_settings_save({'GPU.present_mode': 'Immediate'}, rev)
    assert 'error' not in reply
    assert E.read(build)['GPU']['present_mode'] == 'Immediate'
    assert ctl.prefs['setup']['frame_gen_vsync'][B.VRAM] == 'Immediate'
    card = ctl.parts['setup'].view()['card']
    assert api.setup_set('frame_gen', False, card['rev']) == {'ok': True}
    assert E.read(build)['GPU']['present_mode'] == 'Immediate'
    assert B.VRAM not in (ctl.prefs.get('setup', {}).get('frame_gen_vsync') or {})
