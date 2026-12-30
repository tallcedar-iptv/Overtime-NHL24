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


@pytest.mark.parametrize('gb, want', [(0, '1920x1080'), (2, '1280x720'), (4, '1280x720'), (6, '1920x1080'), (8, '1920x1080'), (24, '1920x1080')])
def test_automatic(gb, want):
    assert render.automatic(gb) == want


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
    for gb, want in ((0, None), (4, '1280x720'), (6, None), (8, None)):
        monkeypatch.setattr(gpuinfo, 'game_vram', lambda gb=gb: gb)
        assert told() == want
    for value in ('1280x720', '2560x1440', '3840x2160'):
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
    assert offered() == ['Automatic', '720p', '1080p']
    part._vram_gb = 8
    assert offered() == ['Automatic', '720p', '1080p', '1440p'] and '8 GB' in row(ctl)['note']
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


@pytest.mark.parametrize('size, pro, frame_gen, present', list(itertools.product(
    (None, 'auto', '1280x720', '2560x1440'), (None, False, True), (False, True), ('Mailbox', 'Fifo', 'Immediate'))))
def test_the_weaker_pc_button_and_back(app, size, pro, frame_gen, present):
    ctl, api = app
    part, build = ctl.parts['setup'], ctl.builds.get(B.VRAM)
    cfg = E.read(build)
    cfg.setdefault('General', {}).pop('neo_mode', None)
    if pro is not None:
        cfg['General']['neo_mode'] = pro
    cfg['GPU'].update(present_mode=present)
    if frame_gen:
        cfg['GPU'].update(frame_gen='dlss')
        part._frame_gen_remember(build.id, 'Fifo')
    old, rev = configfile.load(build.config)
    configfile.write(build, build.config, E.dump(cfg, old), rev)
    if size:
        api.setup_render(size)
    settings, prefs = E.read(build), {k: v for k, v in (ctl.prefs.get('setup') or {}).items()}
    api.setup_weaker()
    if ctl.shell.asking is None:                # nothing to change
        assert size == '1280x720' and not pro and not frame_gen
        return
    assert E.read(build) == settings and row(ctl)['weaker'] is False        # shown first, nothing written yet
    press(ctl, 'go')
    now = E.read(build)
    assert row(ctl)['weaker'] and row(ctl)['drawn'] == '1280 x 720'
    assert not now['General'].get('neo_mode') and not E.get_frame_gen(now)
    if frame_gen:
        assert now['GPU']['present_mode'] == 'Fifo'                         # as when frame generation is switched off by hand
    assert api.setup_weaker_undo() == {'ok': True}
    assert E.read(build) == settings
    assert (ctl.prefs.get('setup') or {}) == prefs


def test_cancel_changes_nothing_and_a_later_choice_stays(app, monkeypatch):
    ctl, api = app
    build = ctl.builds.get(B.VRAM)
    api.setup_weaker()
    press(ctl, 'cancel')
    assert not row(ctl)['weaker'] and row(ctl)['value'] == 'auto'
    api.setup_weaker()
    press(ctl, 'go')
    api.setup_render('1920x1080')               # the player changes their mind about one of them
    api.setup_weaker_undo()
    assert row(ctl)['value'] == '1920x1080' and not row(ctl)['weaker']
    api.setup_weaker()
    monkeypatch.setattr(procs, 'game_running', lambda: True)
    before = open(build.config, 'rb').read()
    press(ctl, 'go')
    assert open(build.config, 'rb').read() == before and not row(ctl)['weaker']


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
