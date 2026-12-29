"""app/launch.py and the Play button, with a stand-in nhl24.exe: how it is started, what stops a start, what is said when the
game closes. No real build is ever started."""
import os
import pathlib
import shutil
import sys
import time

import pytest

from fake_core import Fake
from overtime_roster import hud, perf
from overtime_roster.app import builds as B, emusettings, launch, pcinfo, procs
from overtime_roster.app.session import RosterSession
from overtime_roster.window import main as app_main
from setup_kit import CSC, compile_standin, image_of, install

pytestmark = pytest.mark.skipif(sys.platform != 'win32' or not CSC.exists(), reason='needs Windows and its C# compiler')
IDS = ('hilals', 'hajdeo', B.VRAM)
PLENTY = {'total': 32 << 30, 'free': 20 << 30, 'commit_free': 40 << 30}


@pytest.fixture(scope='session')
def standin(tmp_path_factory):
    return compile_standin(tmp_path_factory.mktemp('standin'))


class Bench:
    def __init__(self, ctl, roots, out):
        self.ctl, self.roots, self.out = ctl, roots, out
        self.part, self.game = ctl.parts['setup'], ctl.parts['setup'].game
        self.overlay = []

    def asked(self):
        return (self.ctl.shell.asking or {}).get('title')

    def answer(self, what):
        return self.ctl.shell.answer(self.ctl.shell.asking['id'], what)

    def report(self):
        """What the stand-in wrote: (argument count, folder, environment)."""
        end = time.monotonic() + 20
        while not self.out.exists() and time.monotonic() < end:
            time.sleep(.02)
        for _ in range(100):        # a virus scanner can hold the new file for a moment
            try:
                lines = self.out.read_text(encoding='utf-8').splitlines()
                break
            except PermissionError:
                time.sleep(.05)
        else:
            lines = self.out.read_text(encoding='utf-8').splitlines()
        env = dict(x[4:].split('=', 1) for x in lines if x.startswith('env:') and '=' in x[5:])
        return lines[0], lines[1][4:], env

    def stop(self, code=0):
        tmp = pathlib.Path(f'{self.out}.stop.tmp')      # the file appears whole, never empty
        tmp.write_text(str(code))
        os.replace(tmp, f'{self.out}.stop')
        self.game.thread.join(30)
        assert not self.game.thread.is_alive()


@pytest.fixture
def bench(tmp_path, monkeypatch, standin):
    roots = {i: install(tmp_path / 'builds' / f'{i} v1.0.2', i) for i in IDS}
    for i, root in roots.items():
        shutil.copy(standin, root / 'nhl24.exe')
        monkeypatch.setenv(B.ENV[i], str(root))
    (roots[B.VRAM] / 'user' / 'game_path.txt').write_text(str(roots['hajdeo'] / 'game' / 'eboot.bin'))
    out = tmp_path / 'report.txt'
    monkeypatch.setenv('OT24_STANDIN_OUT', str(out))
    for name in ('NHLPORT_DIAG', 'NHLPORT_VRAM_GC', 'NHLPORT_USER_DIR', 'NHLPORT_LOD_BIAS', 'DISABLE_VK_LAYER_reshade_1'):
        monkeypatch.delenv(name, raising=False)
    # only this test's stand-ins count as NHL 24: a game the player has open must not fail the tests
    mine = os.path.normcase(str(tmp_path))
    monkeypatch.setattr(procs, 'game_pids', lambda: [p for p, n in procs.processes() if n.lower() == procs.GAME_EXE
                                                     and os.path.normcase(image_of(p)).startswith(mine)])
    monkeypatch.setattr(pcinfo, 'memory', lambda: dict(PLENTY))
    monkeypatch.setattr(launch, 'FOLLOW', .5)
    _host, ctl, _api = app_main.build(reopen=False)
    ctl.builds.pick('hilals')           # these tests start from hilals, the memory-fix build being the default
    b = Bench(ctl, roots, out)
    b.api = _api
    monkeypatch.setattr(perf, 'start', lambda *a: b.overlay.append(a) or True)
    yield b
    if b.game.thread and b.game.thread.is_alive():
        b.stop()


def test_hilals_starts_as_its_launcher_starts_it(bench):
    assert bench.part.play() is None
    args, folder, env = bench.report()
    assert args == 'args=0' and folder == str(bench.roots['hilals'])
    assert env['DISABLE_VK_LAYER_reshade_1'] == '1' and env['NHLPORT_FORCE_ANISO'] == '16' and env['NHLPORT_LOD_BIAS'] == '-0.10'
    assert {k: env.get(k) for k in perf.launch_env()} == perf.launch_env()
    assert 'NHLPORT_USER_DIR' not in env and 'NHLPORT_VRAM_GC' not in env
    (pid, build, user, settings, _view), = bench.overlay
    assert (pid, build, user) == (bench.game.proc.pid, 'hilals', str(bench.roots['hilals'] / 'user'))
    assert settings['view'] == 'off' and settings['target_fps'] == 60
    state = launch.play_state(bench.ctl)
    assert state['running'] and not state['can']
    bench.stop()


def test_hilals_environment_follows_its_settings():
    cfg = {'GPU': {'mip_lod_bias': -0.25, 'anisotropic_filtering': 0}, 'Launcher': {'sharpen_mode': 1}}
    build = B.Build('hilals', 'hilals', '', '', '1.0.2', 'exe', '', '', '', '')
    off = {'perf': {'on': False}}
    assert launch.build_env(build, cfg, off) == {'NHLPORT_FORCE_ANISO': '0', 'NHLPORT_LOD_BIAS': '-0.25'}
    assert launch.build_env(build, {}, off) == {'DISABLE_VK_LAYER_reshade_1': '1', 'NHLPORT_FORCE_ANISO': '16', 'NHLPORT_LOD_BIAS': '-0.10'}
    assert launch.build_env(build, {'GPU': {'mip_lod_bias': 0}}, off)['NHLPORT_LOD_BIAS'] == '0.00'


def test_hajdeo_gets_nothing_extra_with_the_overlay_off(bench):
    bench.part.pick('hajdeo')
    bench.part.set_perf('on', False)
    bench.part.play()
    _args, folder, env = bench.report()
    assert folder == str(bench.roots['hajdeo']) and bench.overlay == []
    assert not [k for k in env if k.upper().startswith('NHLPORT') or 'RESHADE' in k.upper()]
    bench.stop()


def test_the_memory_fix_switch(bench):
    bench.part.pick(B.VRAM)
    bench.part.set_vram_gc(False)
    bench.part.set_perf('fps', False)
    bench.part.play()
    env = bench.report()[2]
    assert env['NHLPORT_VRAM_GC'] == '0' and 'NHLPORT_DIAG' not in env and len(bench.overlay) == 1
    bench.stop()
    bench.part.set_vram_gc(True)
    assert launch.build_env(bench.ctl.builds.get(B.VRAM), {}, bench.ctl.prefs)['NHLPORT_VRAM_GC'] == '1'
    bench.out.unlink(missing_ok=True)
    pathlib.Path(f'{bench.out}.stop').unlink(missing_ok=True)   # the first play's stop file must not stop the second
    bench.part.play()
    assert bench.report()[2]['NHLPORT_VRAM_GC'] == '1'
    bench.stop()


@pytest.mark.parametrize('ident', IDS)
def test_a_build_without_its_user_folder_is_never_started(bench, ident):
    bench.part.pick(ident)
    os.rename(bench.roots[ident] / 'user', bench.roots[ident] / 'gone')
    state = launch.play_state(bench.ctl)
    assert not state['can'] and '"user" folder' in state['why']
    assert '"user" folder' in bench.part.play()['error']
    with pytest.raises(launch.LaunchError, match='user'):       # also past the button
        bench.game.start(bench.ctl.builds.get(ident))
    time.sleep(.5)
    assert not bench.out.exists() and bench.game.proc is None and not (bench.roots[ident] / 'user').exists()


def test_a_second_start_is_refused(bench):
    bench.part.play()
    bench.report()
    assert 'already running' in bench.part.play()['error']
    with pytest.raises(launch.LaunchError, match='already'):
        bench.game.start(bench.ctl.builds.get('hajdeo'))
    bench.stop()


def test_a_game_started_elsewhere_stops_a_start_too(bench, monkeypatch):
    monkeypatch.setattr(procs, 'game_pids', lambda: [4242])
    assert 'already running' in bench.part.play()['error']
    with pytest.raises(launch.LaunchError, match='already running'):
        bench.game.start(bench.ctl.builds.current)

    def silent():
        raise OSError
    monkeypatch.setattr(procs, 'game_pids', silent)
    with pytest.raises(launch.LaunchError, match='did not say'):
        bench.game.start(bench.ctl.builds.current)
    assert not bench.out.exists()


def test_an_early_end_is_told_with_the_log(bench):
    log = bench.roots['hilals'] / 'user' / 'log'
    log.mkdir()
    bench.part.play()
    bench.report()
    (log / 'shad_log.txt').write_text('why')
    opened = []
    bench.ctl.host.open_path = opened.append
    bench.stop(1)
    assert bench.asked() == 'NHL 24 closed by itself'
    assert 'it stopped with an error (code 1)' in bench.ctl.shell.asking['lines'][0]
    bench.answer('log')
    assert opened == [str(log / 'shad_log.txt')]
    assert launch.play_state(bench.ctl)['can']              # and it can be started again


def test_an_early_end_without_a_log(bench):
    bench.part.play()
    bench.report()
    bench.stop(0)
    lines = bench.ctl.shell.asking['lines']
    assert 'before its first picture' in lines[0] and 'no log' in lines[1]
    assert [b['answer'] for b in bench.ctl.shell.asking['buttons']] == ['ok']


def test_the_end_in_words():
    assert launch.in_words(0, 600) == ''
    assert 'it crashed (code 0xC0000005)' in launch.in_words(-1073741819, 3) and '3 seconds' in launch.in_words(0xC0000005, 3)
    assert '40 minutes: it crashed' in launch.in_words(0xC0000409, 2400)
    assert 'a DLL it needs is missing' in launch.in_words(0xC0000135, 0)


def test_a_game_that_starts_itself_again_is_still_the_same_game(bench):
    bench.part.play()
    bench.report()
    first = bench.game.proc.pid
    import subprocess
    bench.out.unlink()
    second = subprocess.Popen([str(bench.roots['hilals'] / 'nhl24.exe')])
    bench.report()
    bench.game.proc.terminate()
    end = time.monotonic() + 10
    while len(bench.overlay) < 2 and time.monotonic() < end:
        time.sleep(.05)
    assert [o[0] for o in bench.overlay] == [first, second.pid] and launch.play_state(bench.ctl)['running']
    bench.stop(0)
    second.wait(10)
    assert not bench.game.running(fresh=True)


def test_little_memory_is_asked_about_and_nothing_is_closed(bench, monkeypatch):
    monkeypatch.setattr(pcinfo, 'memory', lambda: {'total': 16 << 30, 'free': 2 << 30, 'commit_free': 30 << 30})
    monkeypatch.setattr(pcinfo, 'top_memory', lambda n: [('firefox', 3 << 30), ('Teams', 1 << 30)])
    bench.part.play()
    assert bench.asked() == 'Little memory is free'
    text = ' '.join(bench.ctl.shell.asking['lines'])
    assert 'Only 2.0 GB of 16.0 GB' in text and 'firefox (3.0 GB), Teams (1.0 GB)' in text and 'closes nothing' in text
    assert not bench.game.ours()
    bench.answer('cancel')
    assert not bench.game.ours()
    bench.part.play()
    bench.answer('again')
    assert bench.asked() == 'Little memory is free'
    bench.answer('play')
    bench.report()
    bench.stop()


def test_unsaved_edits_are_asked_about(bench, monkeypatch):
    monkeypatch.setattr(bench.ctl.parts['save'], 'unsaved', lambda: 2)
    bench.part.play()
    assert bench.asked() == 'Your edits are not saved' and not bench.game.ours()
    bench.answer('play')
    bench.report()
    bench.stop()


def test_missing_files_are_told(bench):
    root = bench.roots['hilals']
    os.remove(root / B.DLSS_FILE)
    texts = {p['text']: p['stop'] for p in launch.problems(bench.ctl.builds.current)}
    assert any('DLSS does not work' in t and not stop for t, stop in texts.items())
    os.remove(root / 'game' / 'eboot.bin')
    bench.ctl.builds.refresh()
    assert 'eboot.bin' in launch.play_state(bench.ctl)['why']
    (root / 'user' / 'custom_configs').mkdir()
    (root / 'user' / 'custom_configs' / 'CUSA37933.json').write_text('{}')
    assert any('CUSA37933.json' in p['text'] for p in launch.problems(bench.ctl.builds.current))
    assert emusettings.own_file(bench.ctl.builds.current)


def test_f9_is_remembered_for_the_next_start(bench):
    bench.part.play()
    bench.report()
    bench.overlay[0][4]('compact')
    assert bench.ctl.prefs['perf']['view'] == 'compact' and bench.part.view()['perf']['view'] == 'compact'
    bench.stop()


def record_window(bench):
    events = []
    bench.ctl.hide_app = lambda: events.append('hide')
    bench.ctl.show_app = lambda: events.append('show')
    return events


def wait_for(check, timeout=10):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if check():
            return True
        time.sleep(.01)
    return False


def test_the_window_hides_while_the_game_runs_and_comes_back(bench, monkeypatch):
    events = record_window(bench)
    monkeypatch.setattr(hud, 'game_rect', lambda: (0, 0, 1280, 720))
    assert bench.part.play() is None
    bench.report()
    assert wait_for(lambda: events == ['hide']), events
    bench.stop(0)
    assert events == ['hide', 'show']


def test_the_window_comes_back_before_a_crash_is_asked_about(bench, monkeypatch):
    events, asked_when_shown = [], []
    bench.ctl.hide_app = lambda: events.append('hide')

    def show():
        events.append('show')
        asked_when_shown.append(bench.asked())
    bench.ctl.show_app = show
    monkeypatch.setattr(hud, 'game_rect', lambda: (0, 0, 1280, 720))
    bench.part.play()
    bench.report()
    assert wait_for(lambda: events == ['hide']), events
    bench.stop(1)
    assert events == ['hide', 'show'] and asked_when_shown == [None]
    assert bench.asked() == 'NHL 24 closed by itself'


def test_hiding_stays_hidden_across_an_emulator_restart(bench, monkeypatch):
    events = record_window(bench)
    monkeypatch.setattr(hud, 'game_rect', lambda: (0, 0, 1280, 720))
    bench.part.play()
    bench.report()
    assert wait_for(lambda: events == ['hide']), events
    import subprocess
    bench.out.unlink()
    second = subprocess.Popen([str(bench.roots['hilals'] / 'nhl24.exe')])
    bench.report()
    bench.game.proc.terminate()
    assert wait_for(lambda: len(bench.overlay) >= 2, 10)
    assert events == ['hide']
    bench.stop(0)
    second.wait(10)
    assert events == ['hide', 'show']


def test_a_start_that_fails_at_once_never_hides(bench, monkeypatch):
    events = record_window(bench)
    monkeypatch.setattr(hud, 'game_rect', lambda: None)
    pathlib.Path(f'{bench.out}.stop').write_text('1')
    assert bench.part.play() is None
    bench.report()
    bench.game.thread.join(30)
    assert not bench.game.thread.is_alive()
    assert events == [] and bench.asked() == 'NHL 24 closed by itself'


def test_a_window_check_error_does_not_stop_the_wait_or_the_end_message(bench, monkeypatch):
    monkeypatch.setattr(hud, 'game_rect', lambda: (_ for _ in ()).throw(RuntimeError('EnumWindows')))
    bench.part.play()
    bench.report()
    bench.stop(1)
    assert bench.asked() == 'NHL 24 closed by itself'


def test_a_process_that_lives_without_a_window_hides_after_the_wait(bench, monkeypatch):
    events = record_window(bench)
    monkeypatch.setattr(hud, 'game_rect', lambda: None)
    monkeypatch.setattr(launch, 'HIDE_AFTER', .15)
    monkeypatch.setattr(launch, 'POLL', .02)
    bench.part.play()
    bench.report()
    assert wait_for(lambda: events == ['hide'], 5), events
    bench.stop(0)
    assert events == ['hide', 'show']


def test_a_wait_that_breaks_still_shows_the_window(bench, monkeypatch):
    events = record_window(bench)
    monkeypatch.setattr(hud, 'game_rect', lambda: (0, 0, 1280, 720))

    def boom(old):
        raise RuntimeError('wait broke')
    bench.game._again = boom
    bench.part.play()
    bench.report()
    assert wait_for(lambda: events == ['hide']), events
    bench.stop(0)
    assert events == ['hide', 'show']
    assert bench.game.proc is None and bench.game.build is None
    assert any('The wait for the game stopped: wait broke' in line for line in bench.ctl.host.lines)


def test_the_switch_is_on_and_only_shown_in_a_window(bench):
    assert bench.part.view()['hide_play'] == {'on': True, 'shown': False}
    assert bench.ctl.windowed is False
    bench.ctl.windowed = True
    assert bench.part.view()['hide_play'] == {'on': True, 'shown': True}
    bench.api.setup_hide_play(False)
    assert bench.part.view()['hide_play']['on'] is False and bench.ctl.prefs['setup']['hide_play'] is False
    assert bench.ctl.hide_app() is None and bench.ctl.show_app() is None


def test_with_the_switch_off_nothing_is_hidden(bench, monkeypatch):
    events = record_window(bench)
    bench.api.setup_hide_play(False)
    monkeypatch.setattr(hud, 'game_rect', lambda: (0, 0, 1280, 720))
    bench.part.play()
    bench.report()
    bench.stop(0)
    assert events == []


def test_an_unsaved_edit_is_still_there_after_hiding(bench, monkeypatch):
    events = record_window(bench)
    monkeypatch.setattr(hud, 'game_rect', lambda: (0, 0, 1280, 720))
    fake = Fake().install(monkeypatch)
    session = RosterSession(fake.open_slot('', 'RosterCustom0'), 'hilals')
    session.edit(lambda r: r.add(1))
    bench.ctl.session = session
    bench.part.play()
    assert bench.asked() == 'Your edits are not saved'
    bench.answer('play')
    bench.report()
    assert wait_for(lambda: events == ['hide']), events
    bench.stop(0)
    assert events == ['hide', 'show']
    assert bench.ctl.parts['save'].unsaved() == 1 and bench.ctl.session.roster.value == 2


def test_free_memory_and_the_programs_that_use_the_most(monkeypatch):
    monkeypatch.undo()
    m = pcinfo.memory()
    assert 0 < m['free'] < m['total'] and m['commit_free'] > 0
    top = pcinfo.top_memory(3)
    assert len(top) == 3 and top[0][1] >= top[1][1] >= top[2][1] > 0


def test_nothing_starts_while_the_app_is_busy(bench, monkeypatch):
    """A build update or a save holds the busy flag: not from the button, and not from a question that was open when it began."""
    ctl = bench.ctl
    with ctl.working('Updating hilals...'):
        state = launch.play_state(ctl)
        assert not state['can'] and 'Updating hilals' in state['why']
        assert bench.part.play()['error'] == 'Wait for this to finish first: Updating hilals...'
    monkeypatch.setattr(pcinfo, 'memory', lambda: {'total': 16 << 30, 'free': 2 << 30, 'commit_free': 30 << 30})
    bench.part.play()
    with ctl.working('Saving...'):
        assert bench.answer('play')['error'] == 'Wait for this to finish first: Saving...'
    time.sleep(.5)
    assert not bench.out.exists() and not bench.game.ours() and not ctl.busy
    assert launch.play_state(ctl)['can']
