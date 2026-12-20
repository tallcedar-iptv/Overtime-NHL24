"""The overlay's thread, its settings and its drawing. No window is put on the screen here: the live checks (focus, clicks,
following, the key) need the screen and are in docs/PERF.md."""
import subprocess
import sys
import time

import pytest

from overtime_roster import perf
from overtime_roster.perf import native, overlay, panel, sampler

GB = 1 << 30


@pytest.fixture
def program():
    """A running program without a window."""
    p = subprocess.Popen([sys._base_executable, '-c', 'import time; time.sleep(60)'])
    yield p
    perf.stop()
    p.kill()
    p.wait()


def wait_for(what, seconds=5):
    end = time.monotonic() + seconds
    while not what():
        assert time.monotonic() < end, 'took too long'
        time.sleep(.02)


def test_it_ends_with_the_game(program, user_dir):
    assert perf.start(program.pid, 'hajdeo', str(user_dir), {'view': 'detailed'})
    wait_for(lambda: perf.status()['reading'])
    program.kill()
    wait_for(lambda: not perf.status()['running'], 2)
    now = perf.status()
    assert now['ended'] == 'the game ended' and now['error'] == ''
    assert perf.sessions() == [now['log']]


def test_stop_is_quick_and_start_replaces(program, user_dir):
    assert perf.start(program.pid, 'a', str(user_dir))
    first = perf._overlay
    assert perf.start(program.pid, 'b', str(user_dir), {'log': False})
    assert not first.running and perf.status()['running'] and perf.status()['log'] is None
    began = time.monotonic()
    perf.stop()
    perf.stop()
    assert time.monotonic() - began < 1 and not perf.status()['running'] and program.poll() is None


def test_no_such_game(user_dir):
    assert perf.start(0xFFFFFFF0, 'x', str(user_dir)) is False
    assert perf.status()['error'] and not perf.status()['running']
    assert perf.sessions() == []


def test_a_reading_that_fails_ends_only_the_overlay(program, user_dir, monkeypatch):
    def broken(_self):
        raise ValueError('boom')
    monkeypatch.setattr(sampler.Sampler, 'sample', broken)
    perf.start(program.pid, 'x', str(user_dir))
    wait_for(lambda: not perf.status()['running'])
    assert perf.status()['error'] == 'ValueError: boom' and program.poll() is None


def test_it_writes_nothing_into_the_games_folder(program, user_dir):
    perf.start(program.pid, 'x', str(user_dir))
    wait_for(lambda: perf.status()['reading'])
    perf.stop()
    assert [p.name for p in user_dir.rglob('*')] == ['log']


def test_launch_env():
    assert perf.launch_env()['NHLPORT_DIAG'] == '1' and perf.launch_env({'fps': False}) == {}
    assert all(isinstance(v, str) for v in perf.launch_env({'fps': True}).values())


def test_settings_that_make_no_sense():
    assert overlay.clean(None) == overlay.DEFAULTS
    got = overlay.clean({'key': 'Q', 'view': 'big', 'corner': 3, 'size': 'x', 'target_fps': 5, 'other': 1})
    assert got == {**overlay.DEFAULTS, 'target_fps': 20}
    assert overlay.clean({'key': 'f8', 'size': 9})['key'] == 'F8' and overlay.clean({'size': 9})['size'] == 3


@pytest.mark.parametrize('rect', [(0, 0, 640, 360), (0, 0, 1600, 900), (-1920, -1080, 1920, 1080), (200, 100, 3840, 2160)])
@pytest.mark.parametrize('corner', overlay.CORNERS)
def test_it_stays_inside_the_picture(rect, corner):
    for dpi in (96, 240):
        scale = overlay.scale_for(rect, dpi, 1)
        w = int(panel.WIDE * scale)
        x, y = overlay.place(rect, w, 34, corner, 16 * scale)
        assert rect[0] <= x and x + w <= rect[0] + rect[2] and rect[1] <= y and y + 34 <= rect[1] + rect[3]


def reading(**kw):
    s = dict.fromkeys(('fps', 'frame_ms', 'worst_ms', 'low1', 'gpu', 'gpu_temp', 'gpu_clock', 'gpu_hot', 'vram_used', 'vram_total',
                       'game_vram', 'game_shared', 'cpu', 'cpu_game', 'ram_used', 'ram_total', 'game_private', 'game_ws',
                       'paging', 'gpu_built_in'))
    s.update(fps_why='', session=10.0, since_start={}, lately={}, lately_s=0.0)
    s.update(kw)
    s['levels'], s['hint'] = sampler.rate(s)
    return s


def test_what_is_not_known_says_so():
    s = reading()
    assert [c[1] for c in panel.compact_cells(s)] == ['n/a'] * 4
    assert all(r[1] == 'n/a' for r in panel.rows(s) if r)


def test_zero_is_a_figure():
    s = reading(gpu=0.0, game_shared=0.0, cpu=0.0, paging=0.0)
    shown = {r[0]: r[1] for r in panel.rows(s) if r}
    assert shown['Graphics card'] == '0%' and shown['VRAM data in RAM'] == '0.0 GB' and shown['Disk as memory'] == '0/s'


def test_the_strip_shows_spill_only_when_there_is_some():
    full = dict(vram_used=7.9 * GB, vram_total=8 * GB, game_shared=2 * GB)
    assert len(panel.compact_cells(reading(**full, lately={'shared': 0}))) == 4
    cells = panel.compact_cells(reading(**full, lately={'shared': 1.5 * GB}))
    assert cells[-1] == ('SPILL', '2.0 GB', 2)


@pytest.mark.parametrize('view', ['compact', 'detailed'])
def test_drawing(view):
    s = reading(fps=41.0, vram_used=7.9 * GB, vram_total=8 * GB, game_shared=2 * GB, lately={'shared': 1.5 * GB}, lately_s=600.0)
    look = panel.Panel(1.0)
    ruler = native.Surface(8, 8)
    w, h = look.size(ruler.gfx, s, view)
    ruler.close()
    surface = native.Surface(w, h)
    look.draw(surface.gfx, s, view, w, h, [60.0, None, 41.0, 40.0])
    _, _, pixels = surface.pixels()
    assert not surface.visible
    surface.close()
    colours = {pixels[i:i + 3] for i in range(0, len(pixels), 4)}
    assert bytes((0x7D, 0x5A, 0xFF)) in colours             # the problem colour, as blue green red
    assert pixels[3::4].count(0) == 0                       # a panel all over, no holes
