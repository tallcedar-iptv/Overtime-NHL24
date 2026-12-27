"""The session log and its summary."""
import csv
import datetime
import os

import pytest

from overtime_roster.perf import sessionlog, sessions, summarise
from overtime_roster.perf.sessionlog import COLUMNS, GB, MB, SessionLog


def reading(t, fps=60.0, vram=5.0, shared=.4, ram=11.0, **kw):
    return {**dict(t=float(t), session=float(t), new=[1000 / fps] * round(fps) if fps else [], low1=fps and fps * .9,
                   gpu=50.0, gpu_temp=70.0, gpu_clock=2000.0, gpu_hot=False, vram_used=vram * GB, vram_total=8 * GB, budget=None,
                   game_vram=vram * GB, game_shared=shared * GB, cache=None, cpu=40.0, cpu_game=30.0, ram_used=ram * GB,
                   ram_total=16 * GB, game_private=9 * GB, game_ws=5 * GB, paging=5.0), **kw}


def record(folder, made, build='hajdeo', now=None):
    log = SessionLog(build, str(folder), now=now)
    for r in made:
        log.add(r)
    log.close()
    assert log.error == ''
    return log.path


def test_one_row_every_five_seconds(tmp_path):
    path = record(tmp_path, [reading(t) for t in range(0, 61)])
    with open(path, newline='') as f:
        rows = list(csv.DictReader(f))
    assert tuple(rows[0]) == COLUMNS and 10 <= len(rows) <= 12
    assert float(rows[1]['fps']) == pytest.approx(60, abs=.1) and rows[1]['vram_used_mb'] == '5120'
    assert rows[1]['vram_budget_mb'] == ''                       # not known: empty, not 0


def test_the_fps_of_a_row_is_frames_over_time(tmp_path):
    made = [reading(t, new=[100.0] * 5 + [10.0] * 50) for t in range(6)]
    with open(record(tmp_path, made), newline='') as f:
        assert float(next(csv.DictReader(f))['fps']) == 55.0


def test_only_the_newest_ten_stay(tmp_path):
    (tmp_path / 'mine.csv').write_text('keep')
    day = datetime.datetime(2026, 12, 1, 12)
    for n in range(14):
        record(tmp_path, [reading(0)], now=day + datetime.timedelta(minutes=n))
    kept = sessions(str(tmp_path))
    assert len(kept) == 10 and '120400' in kept[-1] and '121300' in kept[0]
    assert (tmp_path / 'mine.csv').exists()


def test_two_starts_within_a_second_do_not_share_a_file(tmp_path):
    now = datetime.datetime(2026, 12, 1, 12)
    first, second = (record(tmp_path, [reading(t) for t in range(n)], now=now) for n in (30, 10))
    assert first != second and sorted(sessions(str(tmp_path))) == sorted([first, second])
    assert os.path.getsize(first) > os.path.getsize(second)


def test_the_file_stops_growing(tmp_path, monkeypatch):
    monkeypatch.setattr(sessionlog, 'MAX_BYTES', 3000)
    path = record(tmp_path, [reading(t) for t in range(2000)])
    assert 3000 <= os.path.getsize(path) < 3300


def test_a_folder_that_cannot_be_made(tmp_path):
    (tmp_path / 'file').write_text('')
    log = SessionLog('x', str(tmp_path / 'file' / 'logs'))
    log.add(reading(0))
    log.close()
    assert log.error


def test_the_default_folder_is_the_apps(tmp_path):
    assert sessionlog.default_dir() == os.path.join(os.environ['OT24_APP_DIR'], 'logs', 'perf')
    assert 'hajdeo-vram.csv' in SessionLog('hajdeo-vram').path
    assert os.path.basename(SessionLog('../../x y').path).endswith('-..-..-x-y.csv')
    assert len(sessions()) == 2


def test_a_session_that_slows_down_when_memory_spills(tmp_path):
    made = [reading(t, vram=5 + min(2.8, t / 600), shared=.4) for t in range(0, 1800)]
    made += [reading(t, fps=35.0, vram=7.8, shared=.4 + (t - 1800) / 600, ram=14.9) for t in range(1800, 2400)]
    got = summarise(record(tmp_path, made))
    assert got['typical_fps'] == pytest.approx(60, abs=.2) and got['cause'] == 'spill'
    assert len(got['drops']) == 1
    drop = got['drops'][0]
    assert 1790 <= drop['at'] <= 1810 and 585 <= drop['seconds'] <= 615 and drop['fps'] == pytest.approx(35, abs=.1)
    assert drop['vram'] > 97 and drop['ram'] > 92 and drop['shared_mb'] == pytest.approx(1433, abs=5)
    assert 'graphics memory 97%' in got['text'] and 'points to graphics memory' in got['text']
    assert '30 min into the game: down to 35 FPS, for 10 min' in got['text'] and 'more than 5 minutes before it' in got['text']


def test_a_smooth_session(tmp_path):
    got = summarise(record(tmp_path, [reading(t) for t in range(0, 900)]))
    assert got['drops'] == [] and got['cause'] is None
    assert 'never stayed low' in got['text'] and 'Memory stayed about the same' in got['text']


def test_a_drop_nothing_explains_is_not_explained(tmp_path):
    made = [reading(t, fps=30.0 if 300 <= t < 330 else 60.0) for t in range(0, 900)]
    got = summarise(record(tmp_path, made))
    assert len(got['drops']) == 1 and got['cause'] is None and 'does not show why' in got['text']


def test_memory_that_was_always_full_is_not_the_cause(tmp_path):
    made = [reading(t, fps=30.0 if 300 <= t < 400 else 60.0, vram=7.8, shared=.4 if t < 200 else 1.2) for t in range(0, 900)]
    assert summarise(record(tmp_path, made))['cause'] is None


def test_without_fps(tmp_path):
    got = summarise(record(tmp_path, [reading(t, fps=None) for t in range(0, 700)]))
    assert got['typical_fps'] is None and 'FPS was not recorded' in got['text']


def test_one_percent_lows_and_freezes(tmp_path):
    made = [reading(t) for t in range(0, 900)]
    made[20]['new'] = [900.0]                           # while loading: left out
    made[600]['new'] = [1833.0]
    for s in made:
        s['low1'] = 31.0 if s is made[700] or s is made[704] else 52.0
    for s in made[700:705]:
        s['low1'] = 31.0
    got = summarise(record(tmp_path, made))
    assert got['low1'] == 52 and [round(x['ms']) for x in got['freezes']] == [1833]
    assert '1% lows were usually 52 FPS, and 31 at the lowest' in got['text'] and 'froze for 0.4 s or more at 1 moment, loading screens included: 1.8 s at' in got['text']


def test_a_log_cut_short(tmp_path):
    path = record(tmp_path, [reading(t) for t in range(0, 100)])
    with open(path, 'rb+') as f:
        f.truncate(os.path.getsize(path) - 60)
    assert summarise(path)['typical_fps'] == pytest.approx(60, abs=.1)
    with open(path, 'w') as f:
        f.write(','.join(COLUMNS) + '\n2026-12-19 10:')
    assert 'too short' in summarise(path)['text']
    open(path, 'w').close()
    assert 'too short' in summarise(path)['text']
