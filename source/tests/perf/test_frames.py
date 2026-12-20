"""The frame log: the emulator's own format, read while it grows, and everything that can be wrong with it."""
import os
import time

import pytest
import standin

from overtime_roster.perf.frames import Diag, Frames, Tail


def write(user_dir, rows, name='nhl24_frames.csv', mode='a'):
    with open(user_dir / 'log' / name, mode, newline='\n') as f:
        f.write(rows)


def frames(start, count, ms):
    return ''.join(standin.row(start + i, i * ms / 1000, ms) + '\n' for i in range(count))


def test_the_stand_in_row_has_every_column():
    assert len(standin.HEADER.split(',')) == 64
    assert len(standin.row(1, 1.0, 16.67, 'SC').split(',')) == 64


def test_fps_frame_time_and_low(user_dir):
    f = Frames(str(user_dir), time.time() - 5)
    write(user_dir, standin.HEADER + '\n' + frames(1, 590, 16.67) + frames(600, 10, 50))
    got = f.poll(1.0)
    # the last second: ten frames of 50 ms, then 30 of 16.67
    assert got['fps'] == pytest.approx(1000 * 40 / (10 * 50 + 30 * 16.67), rel=.01)
    assert got['frame_ms'] == pytest.approx(1000 / got['fps'])
    assert got['worst_ms'] == 50
    assert got['low1'] == pytest.approx(20)
    assert len(got['new']) == 600 and f.why == ''


def test_only_what_is_new_is_read_and_a_half_row_waits(user_dir):
    f = Frames(str(user_dir), time.time() - 5)
    row = standin.row(1, 0, 20.0) + '\n'
    write(user_dir, standin.HEADER + '\n' + row + row[:40])
    assert f.poll(1)['new'] == [20.0]
    write(user_dir, row[40:] + row)
    assert f.poll(2)['new'] == [20.0, 20.0]
    assert f.poll(3)['new'] == [] and f.bad_rows == 0


@pytest.mark.parametrize('bad', ['1,2.0,16.6', '', 'x' * 500, standin.row(1, 0, 16.67).replace('16.67', 'abc'),
                                 standin.row(1, 0, float('nan')), standin.row(1, 0, float('inf')), standin.row(1, 0, -4),
                                 standin.row(1, 0, 16.67) + standin.row(2, 0, 16.67), '\x00\xff,,,'])
def test_broken_rows_are_left_out(user_dir, bad):
    f = Frames(str(user_dir), time.time() - 5)
    good = standin.row(1, 0, 25.0) + '\n'
    write(user_dir, standin.HEADER + '\n' + good)
    with open(user_dir / 'log' / 'nhl24_frames.csv', 'ab') as out:
        out.write(bad.encode('latin-1') + b'\n' + good.encode())
    got = f.poll(1)
    assert got['new'] == [25.0, 25.0] and got['fps'] == pytest.approx(40)


def test_without_the_file_there_is_no_fps(user_dir, tmp_path):
    for folder in (user_dir, tmp_path / 'nowhere'):
        f = Frames(str(folder), time.time())
        got = f.poll(1)
        assert got['fps'] is got['frame_ms'] is got['low1'] is got['worst_ms'] is None
        assert f.why == 'The game writes no frame log.'


def test_the_last_games_file_is_not_this_games_fps(user_dir):
    write(user_dir, standin.HEADER + '\n' + frames(1, 300, 16.67))
    path = user_dir / 'log' / 'nhl24_frames.csv'
    os.utime(path, (time.time() - 3600,) * 2)
    f = Frames(str(user_dir), time.time() - 5)
    assert f.poll(1)['fps'] is None and f.poll(2)['fps'] is None
    write(user_dir, standin.HEADER + '\n' + frames(1, 100, 33.3), mode='w')          # the game starts it again
    assert f.poll(3)['fps'] == pytest.approx(30, abs=.5)


def test_a_new_file_while_watching_drops_the_old_frames(user_dir):
    f = Frames(str(user_dir), time.time() - 5)
    write(user_dir, standin.HEADER + '\n' + frames(1, 400, 16.67))
    f.poll(1)
    write(user_dir, standin.HEADER + '\n' + frames(1, 50, 100), mode='w')
    assert f.poll(2)['fps'] == pytest.approx(10)


def test_when_frames_stop_the_figure_goes(user_dir):
    f = Frames(str(user_dir), time.time() - 5)
    write(user_dir, standin.HEADER + '\n' + frames(1, 100, 16.67))
    assert f.poll(1)['fps'] is not None
    assert f.poll(3)['fps'] is not None                 # one late write is not a stop
    assert f.poll(6)['fps'] is None and f.why == 'The game is not showing new frames.'


def test_another_header(user_dir):
    f = Frames(str(user_dir), time.time() - 5)
    write(user_dir, 'frame,time\n1,16\n')
    assert f.poll(1)['fps'] is None
    assert Frames(str(user_dir), time.time() - 5)


def test_columns_are_found_by_name(user_dir):
    f = Frames(str(user_dir), time.time() - 5)
    write(user_dir, 'new,frame,dt_ms,flags\n' + '9,1,20.0,\n' * 60)
    assert f.poll(1)['fps'] == pytest.approx(50)


def test_a_large_file_is_joined_near_its_end(user_dir):
    write(user_dir, standin.HEADER + '\n' + frames(1, 9000, 16.67) + frames(1, 4000, 20))
    f = Frames(str(user_dir), time.time() - 5)
    got = f.poll(1)
    assert 2000 < len(got['new']) < 5000 and got['fps'] == pytest.approx(50) and f.bad_rows == 0
    assert got['low1'] == pytest.approx(50, abs=.1)


def test_the_tail_never_keeps_a_lock(user_dir):
    write(user_dir, 'a\nb\n')
    tail = Tail(str(user_dir / 'log' / 'nhl24_frames.csv'), time.time() - 5)
    assert tail.poll() == ['b']
    os.remove(user_dir / 'log' / 'nhl24_frames.csv')
    assert tail.poll() == []


def test_the_emulators_graphics_memory(user_dir):
    d = Diag(str(user_dir), time.time() - 5)
    assert d.poll() == {'budget': None, 'cache': None}
    write(user_dir, '# log\n' + standin.memory_line(10, 6000, 7195, 2900) + '\n[ 11.0] stutter: frame 3\n', 'nhl24_diag.log')
    assert d.poll() == {'budget': 7195 << 20, 'cache': 2900 << 20}
    write(user_dir, '[ 20.0] summary: memory: working set 1 MB | vram 5 / \n', 'nhl24_diag.log')
    assert d.poll()['budget'] == 7195 << 20


def test_the_patched_builds_longer_memory_line(user_dir):
    """hajdeo-vram adds where the memory went (video_core/vram_reclaim.h, DiagLine) to the same line."""
    d = Diag(str(user_dir), time.time() - 5)
    more = (' | vram detail (NHLPORT_VRAM_GC=7): images 3100 MB (in system RAM 220 MB, idle but not collectable 90 MB in 14), '
            'buffer arena 900 MB in 31 allocations (idle GPU-owned 12 MB) | reclaimed: superseded 40, written back 6 (55 MB, 0 '
            'dropped), arena 128 MB')
    write(user_dir, '# environment overrides: NHLPORT_VRAM_GC=7\n' + standin.memory_line(10, 6000, 7195, 2900) + more + '\n',
          'nhl24_diag.log')
    assert d.poll() == {'budget': 7195 << 20, 'cache': 2900 << 20}
