"""Render resolution, "Settings for a weaker PC" and the one word about overlay programs (Tallcedar-native from 1.1.7)."""
import itertools

import pytest

from nhl24_core import slots
from overtime_roster.app import builds as B, configfile, emusettings as E, gpuinfo, launch, pcinfo, procs, render
from overtime_roster.window import main as app_main
from setup_kit import install, tree

GB = 1 << 30


@pytest.fixture
def app(tmp_path, monkeypatch):
    roots = {i: install(tmp_path / 'b' / n, i) for i, n in (('hilals', 'h'), ('hajdeo', 'j'), (B.VRAM, 'emulator/dist'))}
    for i, root in roots.items():
        monkeypatch.setenv(B.ENV[i], str(root))
    monkeypatch.setattr(procs, 'game_running', lambda: False)
    monkeypatch.setattr(slots, 'game_running', lambda: False)
    versions = {i: '1.1.7' for i in roots}
    monkeypatch.setattr(B, '_file_version', lambda path: next((versions[i] for i, r in roots.items() if str(path).startswith(str(r))), ''))
    _host, ctl, api = app_main.build(reopen=False)
    ctl.roots, ctl.versions = roots, versions
    ctl.parts['setup']._gpu = {'name': 'NVIDIA GeForce RTX 4070', 'rtx': 40, 'dlss': True}
    ctl.parts['setup']._vram_gb = 8
    return ctl, api


def row(ctl):
    return ctl.parts['setup'].view()['render']


def press(ctl, answer):
    return ctl.shell.answer(ctl.shell.asking['id'], answer)


@pytest.mark.parametrize('gb', (0, 2, 4, 6, 8, 24))
def test_automatic_is_1080p_on_every_card(app, gb):
    ctl, _api = app
    ctl.parts['setup']._vram_gb = gb
    assert row(ctl)['drawn'] == '1920 x 1080'
    assert next(o for o in row(ctl)['options'] if o['value'] == 'auto')['title'] == '1080p on this PC'


@pytest.mark.parametrize('gb', (0, 4, 8))
def test_a_saved_720p_becomes_automatic_without_an_error(app, monkeypatch, gb):
    ctl, api = app
    monkeypatch.setattr(gpuinfo, 'game_vram', lambda: gb)
    ctl.parts['setup']._vram_gb = gb
    ctl.prefs['setup'] = {'render_res': '1280x720'}
    assert row(ctl)['value'] == 'auto' and row(ctl)['drawn'] == '1920 x 1080'
    assert launch.build_env(ctl.builds.get(B.VRAM), {}, ctl.prefs).get(render.VARIABLE) is None
    assert '720p' not in [o['label'] for o in row(ctl)['options']]
    assert 'error' in api.setup_render('1280x720')


def test_the_card_the_game_uses():
    real = [('NVIDIA GeForce RTX 5050 Laptop GPU', 8546942976), ('Intel(R) Arc(TM) 140T GPU (8GB)', 0)]
    assert gpuinfo.game_vram(real) == gpuinfo.game_vram(real[::-1]) == 8
    assert gpuinfo.game_vram([('Intel(R) UHD Graphics', 16 * GB), ('AMD Radeon RX 6500 XT', 4278190080)]) == 4
    assert gpuinfo.game_vram([('AMD Radeon(TM) Graphics', GB // 2), ('AMD Radeon RX 7600', 8 * GB)]) == 8
    assert gpuinfo.game_vram([('Microsoft Basic Display Adapter', 0)]) == gpuinfo.game_vram([]) == 0


class Registry:
    """A stand-in for winreg with the values of made-up cards."""
    HKEY_LOCAL_MACHINE = 0

    def __init__(self, cards):
        self.cards = cards

    class Key:
        def __init__(self, values):
            self.values = values

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    def OpenKey(self, root, name):
        return self.Key(self.cards if root == 0 else self.cards[name])

    def EnumKey(self, _root, i):
        try:
            return list(self.cards)[i]
        except IndexError:
            raise OSError from None

    def QueryValueEx(self, key, name):
        if name not in key.values:
            raise OSError(name)
        return key.values[name], 0


def test_memory_from_the_registry_also_when_it_cannot_be_read():
    size = 'HardwareInformation.qwMemorySize'
    cards = {'0000': {'DriverDesc': 'A', size: 6 * GB}, '0001': {'DriverDesc': 'B', size: (4 * GB).to_bytes(8, 'little')},
             '0002': {'DriverDesc': 'C'}, '0003': {'DriverDesc': 'D', size: 'junk'}, '0004': {}, 'Properties': {'DriverDesc': 'E'}}
    assert gpuinfo.adapter_memory(Registry(cards)) == [('A', 6 * GB), ('B', 4 * GB), ('C', 0), ('D', 0)]


def test_only_the_tallcedar_build_from_1_1_7(app):
    ctl, api = app
    assert ctl.builds.current.id == B.VRAM and row(ctl)['value'] == 'auto'
    for version in ('1.1.7', '9.0'):
        ctl.versions.update(hilals=version, hajdeo=version)
        ctl.builds.refresh()
        for ident in ('hilals', 'hajdeo'):
            api.setup_build(ident)
            assert row(ctl) is None and 'error' in api.setup_render('1280x720') and 'error' in api.setup_weaker()
            assert render.VARIABLE not in launch.build_env(ctl.builds.current, {}, {'setup': {'render_res': '1280x720'}})
    ctl.versions[B.VRAM] = '1.1.6'
    ctl.builds.refresh()
    api.setup_build(B.VRAM)
    assert row(ctl) is None
    assert render.VARIABLE not in launch.build_env(ctl.builds.current, {}, {'setup': {'render_res': '1280x720'}})


def test_what_the_emulator_is_told(app, monkeypatch):
    ctl, api = app
    build = ctl.builds.get(B.VRAM)

    def told():
        return launch.build_env(build, {}, ctl.prefs)[render.VARIABLE]
    for gb in (0, 4, 6, 8):
        monkeypatch.setattr(gpuinfo, 'game_vram', lambda gb=gb: gb)
        assert launch.build_env(build, {}, ctl.prefs).get(render.VARIABLE) is None
    for value in ('2560x1440', '3840x2160'):
        assert api.setup_render(value) == {'ok': True}
        assert told() == value
    api.setup_render('1920x1080')
    assert told() is None                       # the game's own size: nothing is changed in the emulator
    for bad in ('800x600', '', None, 7):
        assert 'error' in api.setup_render(bad)
    ctl.prefs['setup']['render_res'] = 'junk'
    assert render.picked(ctl.prefs) == 'auto'


def test_the_sizes_offered(app):
    ctl, api = app
    part = ctl.parts['setup']

    def offered():
        return [o['label'] for o in row(ctl)['options']]
    part._vram_gb = 6
    assert offered() == ['Automatic', '1080p']
    part._vram_gb = 8
    assert offered() == ['Automatic', '1080p']
    part._vram_gb = 10
    assert offered() == ['Automatic', '1080p', '1440p']
    part._vram_gb = 16
    assert offered()[-1] == '4K'
    api.setup_render('3840x2160')
    part._vram_gb = 4
    assert offered()[-1] == '4K'                # what is picked stays in the list
    api.setup_render('auto')
    part._vram_gb = 0
    assert row(ctl)['drawn'] == '1920 x 1080'


def test_the_game_folder_is_never_written(app):
    ctl, api = app
    games = [r / 'game' for r in ctl.roots.values() if (r / 'game').is_dir()]
    before = tree(*games)
    assert games and before
    api.setup_vram(str(games[0]))
    for value in (*dict(render.SIZES), 'auto'):
        api.setup_render(value)
        launch.build_env(ctl.builds.get(B.VRAM), {}, ctl.prefs)
    api.setup_weaker()
    press(ctl, 'go')
    api.setup_weaker_undo()
    assert tree(*games) == before


def write(build, **sections):
    """Change the build's own settings file as the emulator or its launcher would; a value of None takes the key out."""
    cfg = E.read(build)
    for sec, keys in sections.items():
        for key, value in keys.items():
            cfg.setdefault(sec, {})[key] = value
            if value is None:
                del cfg[sec][key]
    old, rev = configfile.load(build.config)
    configfile.write(build, build.config, E.dump(cfg, old), rev)


@pytest.mark.parametrize('size, pro, fps, ignore, ready', list(itertools.product(
    (None, '1280x720', '2560x1440'), (None, False, True), (30, 60, 90, 144), (None, False, True), (None, True))))
def test_the_weaker_pc_button_and_back(app, size, pro, fps, ignore, ready):
    ctl, api = app
    build = ctl.builds.get(B.VRAM)
    write(build, General={'neo_mode': pro}, GPU={'vblank_frequency': fps, 'ignore_flip_rate': ignore, 'flip_when_ready': ready,
                                             'frame_gen': 'off'})
    if size:
        ctl.prefs['setup'] = {'render_res': size}
    settings, prefs = E.read(build), dict(ctl.prefs.get('setup') or {})
    slow = fps > 60
    half = fps >= 60 and not (ignore is False and ready is True)    # under 60, half the limit would be under 30
    api.setup_weaker()
    if not (pro or slow or half):
        assert ctl.shell.asking is None and 'already' in ctl.status['text']
        return
    said = ' | '.join(ctl.shell.asking['lines'])
    assert ('PS4 Pro mode' in said) is bool(pro) and (f'Frame rate limit: {fps} to 60' in said) is slow
    assert ('30 FPS' in said) is half and '720p' not in said and 'Render' not in said
    assert E.read(build) == settings and row(ctl)['weaker'] is False        # shown first, nothing written yet
    drawn = row(ctl)['drawn']
    press(ctl, 'go')
    now = E.read(build)
    assert row(ctl)['weaker'] and row(ctl)['drawn'] == drawn                # the resolution is never touched
    assert not now['General'].get('neo_mode')
    assert now['GPU']['vblank_frequency'] == min(fps, 60)
    assert now['GPU'].get('ignore_flip_rate') == (False if half else ignore)
    assert now['GPU'].get('flip_when_ready') == (True if half else ready)
    assert api.setup_weaker_undo() == {'ok': True}
    assert E.read(build) == settings
    assert (ctl.prefs.get('setup') or {}) == prefs


def test_the_weaker_pc_button_leaves_frame_generation_alone(app):
    ctl, api = app
    build = ctl.builds.get(B.VRAM)
    write(build, GPU={'frame_gen': 'dlss'})
    api.setup_weaker()
    assert not any('rame generation' in line for line in ctl.shell.asking['lines'])
    press(ctl, 'go')
    assert E.get_frame_gen(E.read(build))
    api.setup_weaker_undo()
    assert E.get_frame_gen(E.read(build))


@pytest.mark.parametrize('before', (None, 'auto', '1280x720', '2560x1440'))
def test_putting_back_what_0_1_43_changed_brings_no_720p_or_frame_generation(app, before):
    ctl, api = app
    build = ctl.builds.get(B.VRAM)
    write(build, General={'neo_mode': False}, GPU={'frame_gen': 'off', 'present_mode': 'Fifo', 'vblank_frequency': 60})
    # what 0.1.43's button left behind
    ctl.prefs['setup'] = {'render_res': '1280x720', 'weaker': {build.id: {
        'General.neo_mode': True, 'GPU.frame_gen': True, 'render_res': before, 'vsync': 'Fifo', 'present': 'Mailbox'}}}
    assert row(ctl)['weaker'] and row(ctl)['drawn'] == '1920 x 1080'
    assert api.setup_weaker_undo() == {'ok': True}
    cfg = E.read(build)
    assert cfg['General']['neo_mode'] is True and not E.get_frame_gen(cfg) and cfg['GPU']['present_mode'] == 'Fifo'
    assert cfg['GPU']['vblank_frequency'] == 60
    assert ctl.prefs['setup'].get('render_res') == (None if before == '1280x720' else before)
    assert launch.build_env(build, {}, ctl.prefs).get(render.VARIABLE) == ('2560x1440' if before == '2560x1440' else None)
    assert 'weaker' not in ctl.prefs['setup'] and 'frame_gen_vsync' not in ctl.prefs['setup']


def test_cancel_changes_nothing_and_a_later_choice_stays(app, monkeypatch):
    ctl, api = app
    build = ctl.builds.get(B.VRAM)
    write(build, General={'neo_mode': True}, GPU={'vblank_frequency': 120, 'ignore_flip_rate': True})
    api.setup_weaker()
    press(ctl, 'cancel')
    assert not row(ctl)['weaker'] and E.read(build)['GPU']['vblank_frequency'] == 120
    api.setup_weaker()
    press(ctl, 'go')
    write(build, GPU={'vblank_frequency': 90})          # the player changes their mind about one of them
    api.setup_weaker_undo()
    cfg = E.read(build)
    assert cfg['GPU']['vblank_frequency'] == 90 and cfg['GPU']['ignore_flip_rate'] is True and cfg['General']['neo_mode'] is True
    assert not row(ctl)['weaker']
    api.setup_weaker()
    monkeypatch.setattr(procs, 'game_running', lambda: True)
    before = open(build.config, 'rb').read()
    press(ctl, 'go')
    assert open(build.config, 'rb').read() == before and not row(ctl)['weaker']


def card(ctl):
    return ctl.parts['setup'].view()['card']


def test_cutscenes_and_menus_are_a_row_on_the_page(app):
    ctl, api = app
    build = ctl.builds.get(B.VRAM)
    write(build, GPU={'ignore_flip_rate': None, 'flip_when_ready': None, 'vblank_frequency': 60})
    assert card(ctl)['cutscenes'] is True                   # not changed for anybody by itself
    assert [o['label'] for o in card(ctl)['cutscene_choices']] == ['Full speed', 'Steady 30, as on the console']
    note = card(ctl)['cutscene_note']
    assert 'Play itself stays at 60' in note and 'late' in note and 'Not yet seen in the game.' in note
    assert api.setup_set('GPU.ignore_flip_rate', False, card(ctl)['rev']) == {'ok': True}
    gpu = E.read(build)['GPU']
    assert gpu['ignore_flip_rate'] is False and gpu['flip_when_ready'] is True and card(ctl)['cutscenes'] is False
    field = next(f for f in api.setup_settings()['fields'] if f['id'] == 'GPU.ignore_flip_rate')
    assert field['value'] is False                          # the same setting as in Game settings
    assert '45' in field['help'] and 'Not yet seen in the game.' in field['help']


@pytest.mark.parametrize('before', (False, True))
@pytest.mark.parametrize('through', ('the page', 'game settings', 'the weaker PC button'))
def test_full_speed_puts_late_frames_back_to_what_they_were(app, before, through):
    ctl, api = app
    build = ctl.builds.get(B.VRAM)
    write(build, GPU={'ignore_flip_rate': True, 'flip_when_ready': before, 'vblank_frequency': 60})

    def pick(value):
        if through == 'game settings':
            assert 'error' not in api.setup_settings_save({'GPU.ignore_flip_rate': value}, api.setup_settings()['rev'])
        else:
            assert api.setup_set('GPU.ignore_flip_rate', value, card(ctl)['rev']) == {'ok': True}
    if through == 'the weaker PC button':
        api.setup_weaker()
        press(ctl, 'go')
    else:
        pick(False)
    gpu = E.read(build)['GPU']
    assert gpu['ignore_flip_rate'] is False and gpu['flip_when_ready'] is True
    pick(True)
    gpu = E.read(build)['GPU']
    assert gpu['ignore_flip_rate'] is True and gpu['flip_when_ready'] is before


@pytest.mark.parametrize('limit, half', [(90, '45'), (120, '60'), (144, '72'), (30, '15')])
def test_the_cutscene_row_tells_the_truth_at_another_limit(app, limit, half):
    ctl, _api = app
    write(ctl.builds.get(B.VRAM), GPU={'vblank_frequency': limit})
    assert card(ctl)['cutscene_choices'][1]['label'] == f'Half the limit ({half})'
    note = card(ctl)['cutscene_note']
    assert f'limit of {limit}' in note and f'at {half}, not 30' in note and 'Not yet seen in the game.' in note


def test_a_frame_rate_limit_above_60_says_why_not(app):
    ctl, _api = app
    build = ctl.builds.get(B.VRAM)
    for limit, said in ((60, False), (90, True), (144, True), (45, False)):
        write(build, GPU={'vblank_frequency': limit})
        note = card(ctl)['fps_note']
        assert ('NHL 24 is made for 60' in note and 'rougher dips' in note) if said else note == ''


def test_one_word_about_an_overlay(app, monkeypatch):
    ctl, _api = app
    part, started, running = ctl.parts['setup'], [], []
    monkeypatch.setattr(part, '_go', lambda: started.append(1))
    monkeypatch.setattr(procs, 'processes', lambda: running)
    running[:] = [(1, 'explorer.exe')]
    part._overlay_first()
    assert started == [1] and ctl.shell.asking is None
    running[:] = [(1, 'RTSS.exe'), (2, 'obs64.exe'), (3, 'OBS64.EXE')]
    part._overlay_first()
    assert started == [1] and ctl.shell.asking['title'] == 'OBS and RivaTuner Statistics Server are running'
    assert ctl.shell.asking['buttons'][0]['label'] == 'Play'
    press(ctl, 'play')
    assert started == [1, 1]
    part._overlay_first()                       # told once
    assert started == [1, 1, 1] and ctl.shell.asking is None
    running.append((4, 'Overwolf.exe'))
    part._overlay_first()
    assert ctl.shell.asking['title'] == 'Overwolf is running'

    def silent():
        raise OSError
    monkeypatch.setattr(procs, 'processes', silent)
    assert pcinfo.overlays() == []
