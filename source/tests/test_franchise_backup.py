"""Franchise copies (app/franchise_backup.py, nhl24_core.slots.swap_folder): copied before Play, listed in Settings, put back."""
import json
import os
import pathlib
import time
import types

import pytest

from jobwait import settle
import nhl24_core as core
from nhl24_core import slots
from overtime_roster.app import builds as B, franchise_backup as fb, launch, procs
from overtime_roster.window import main as app_main
from overtime_roster.window.host import WebHost
from setup_kit import install


@pytest.fixture(autouse=True)
def franchise_tests_do_not_ask_windows_about_nhl24(monkeypatch):
    monkeypatch.setattr(slots, 'game_running', lambda: False)
    monkeypatch.setattr(core, 'game_running', lambda: False)


def make_build(tmp_path, ident='hilals'):
    savedata = tmp_path / ident / 'user' / 'home' / '1000' / 'savedata' / 'CUSA37933'
    savedata.mkdir(parents=True)
    return types.SimpleNamespace(id=ident, name=ident.title(), label=ident.title(), save_dir=str(savedata),
                                 root=str(tmp_path / ident), user_dir=str(tmp_path / ident / 'user'))


def put_save(build, slot='BeAGM0', data=b'data-1', index=b'index-1'):
    folder = pathlib.Path(build.save_dir) / slot
    folder.mkdir(parents=True, exist_ok=True)
    (folder / 'DATA').write_bytes(data)
    (folder / 'INDEX').write_bytes(index)
    (folder / 'NAME').write_bytes(slot.encode())
    (folder / 'sce_sys').mkdir(exist_ok=True)
    (folder / 'sce_sys' / 'param.sfo').write_bytes(b'sfo')


def tree(folder):
    top = pathlib.Path(folder)
    return {str(p.relative_to(top)).replace('\\', '/'): p.read_bytes() for p in sorted(top.rglob('*')) if p.is_file()}


def test_two_starts_without_a_change_make_one_copy_and_content_changes_make_more(tmp_path):
    b = make_build(tmp_path)
    put_save(b)
    copied, problem = fb.before_play(b)
    assert copied and not problem and len(fb.list_copies(b)) == 1
    copied, problem = fb.before_play(b)
    assert copied == [] and problem == '' and len(fb.list_copies(b)) == 1
    # dates are not contents: changing only the modified time copies nothing
    future = time.time() + 1000
    for name in ('DATA', 'INDEX'):
        os.utime(pathlib.Path(b.save_dir) / 'BeAGM0' / name, (future, future))
    assert fb.before_play(b) == ([], '') and len(fb.list_copies(b)) == 1
    put_save(b, data=b'data-2')
    fb.before_play(b)
    assert len(fb.list_copies(b)) == 2
    put_save(b, data=b'data-2', index=b'index-2')
    fb.before_play(b)
    assert len(fb.list_copies(b)) == 3


def test_the_eleventh_drops_the_oldest_and_the_last_copy_stays(tmp_path, monkeypatch):
    b = make_build(tmp_path)
    put_save(b, data=b'data-0')
    fb.before_play(b)
    first = fb.list_copies(b)[0]['id']
    for n in range(1, 11):
        put_save(b, data=f'data-{n}'.encode())
        fb.before_play(b)
    rows = fb.list_copies(b)
    assert len(rows) == 10 and first not in [r['id'] for r in rows]
    assert rows[0]['id'] != first
    monkeypatch.setattr(fb, 'KEEP', 0)
    put_save(b, data=b'data-11')
    fb.before_play(b)
    rows = fb.list_copies(b)
    assert len(rows) == 1 and rows[0]['reason'] == 'play'


def test_put_back_returns_exact_bytes_and_can_itself_be_taken_back(tmp_path):
    b = make_build(tmp_path)
    put_save(b, data=b'DATA-A', index=b'INDEX-A')
    was_a = tree(pathlib.Path(b.save_dir) / 'BeAGM0')
    fb.before_play(b)
    id_a = fb.list_copies(b)[0]['id']
    put_save(b, data=b'DATA-B', index=b'INDEX-B')
    was_b = tree(pathlib.Path(b.save_dir) / 'BeAGM0')
    fb.before_play(b)
    assert len(fb.list_copies(b)) == 2
    fb.put_back(b, id_a)
    assert tree(pathlib.Path(b.save_dir) / 'BeAGM0') == was_a
    rows = fb.list_copies(b)
    before = [r for r in rows if r['reason'] == 'before put back']
    assert len(before) == 1
    fb.put_back(b, before[0]['id'])
    assert tree(pathlib.Path(b.save_dir) / 'BeAGM0') == was_b


@pytest.mark.parametrize('damage', ['missing-index', 'empty'])
def test_put_back_restores_over_a_damaged_franchise(tmp_path, damage):
    b = make_build(tmp_path)
    put_save(b, data=b'GOOD-DATA', index=b'GOOD-INDEX')
    fb.before_play(b)
    ident = fb.list_copies(b)[0]['id']
    folder = pathlib.Path(b.save_dir) / 'BeAGM0'
    if damage == 'missing-index':
        (folder / 'INDEX').unlink()
    else:
        for child in list(folder.iterdir()):
            if child.is_dir():
                import shutil
                shutil.rmtree(child)
            else:
                child.unlink()
    was = tree(folder)
    fb.put_back(b, ident)
    assert (folder / 'DATA').read_bytes() == b'GOOD-DATA'
    assert (folder / 'INDEX').read_bytes() == b'GOOD-INDEX'
    rows = fb.list_copies(b)
    before = [r for r in rows if r['reason'] == 'before put back']
    assert len(before) == 1
    fb.put_back(b, before[0]['id'])
    assert tree(folder) == was


def _future_copies(build, future):
    for row in fb.list_copies(build):
        note = pathlib.Path(row['folder']) / 'copy.json'
        data = json.loads(note.read_text(encoding='utf-8'))
        data['created'] = future
        note.write_text(json.dumps(data), encoding='utf-8')


def test_a_copy_made_with_the_clock_set_back_is_never_pruned(tmp_path):
    b = make_build(tmp_path)
    put_save(b, data=b'data-0')
    fb.before_play(b)
    for n in range(1, 10):
        put_save(b, data=f'data-{n}'.encode())
        fb.before_play(b)
    _future_copies(b, time.time() + 400 * 86400)
    put_save(b, data=b'NEWEST-CURRENT')
    copied, problem = fb.before_play(b)
    assert copied == ['BeAGM0'] and not problem
    rows = fb.list_copies(b)
    assert len(rows) == 10
    assert any((pathlib.Path(r['folder']) / 'DATA').read_bytes() == b'NEWEST-CURRENT' for r in rows)


def test_put_back_keeps_the_before_put_back_copy_when_the_clock_is_set_back(tmp_path):
    b = make_build(tmp_path)
    put_save(b, data=b'data-0')
    fb.before_play(b)
    for n in range(1, 10):
        put_save(b, data=f'data-{n}'.encode())
        fb.before_play(b)
    rows = fb.list_copies(b)
    chosen = rows[-1]['id']
    _future_copies(b, time.time() + 400 * 86400)
    put_save(b, data=b'CURRENT-SAVE')
    fb.put_back(b, chosen)
    rows = fb.list_copies(b)
    before = [r for r in rows if r['reason'] == 'before put back']
    assert len(before) == 1
    fb.put_back(b, before[0]['id'])
    assert (pathlib.Path(b.save_dir) / 'BeAGM0' / 'DATA').read_bytes() == b'CURRENT-SAVE'


def test_put_back_refuses_while_the_game_runs(tmp_path, monkeypatch):
    b = make_build(tmp_path)
    put_save(b, data=b'A', index=b'A')
    fb.before_play(b)
    id_a = fb.list_copies(b)[0]['id']
    put_save(b, data=b'B', index=b'B')
    was, copies = tree(pathlib.Path(b.save_dir) / 'BeAGM0'), len(fb.list_copies(b))
    monkeypatch.setattr(slots, 'game_running', lambda: True)
    with pytest.raises(fb.CopyError, match='running'):
        fb.put_back(b, id_a)
    assert tree(pathlib.Path(b.save_dir) / 'BeAGM0') == was and len(fb.list_copies(b)) == copies


def test_put_back_says_windows_did_not_answer_when_it_cannot_list_running_programs(tmp_path, monkeypatch):
    b = make_build(tmp_path)
    put_save(b, data=b'A', index=b'A')
    fb.before_play(b)
    ident = fb.list_copies(b)[0]['id']
    was = tree(pathlib.Path(b.save_dir) / 'BeAGM0')
    monkeypatch.setattr(slots, 'game_running', lambda: (_ for _ in ()).throw(OSError('not available')))
    with pytest.raises(fb.CopyError, match='Windows did not say whether NHL 24 is running'):
        fb.put_back(b, ident)
    assert tree(pathlib.Path(b.save_dir) / 'BeAGM0') == was


def test_a_damaged_franchise_is_not_skipped_silently_before_play(tmp_path):
    b = make_build(tmp_path)
    folder = pathlib.Path(b.save_dir) / 'BeAGM0'
    folder.mkdir(parents=True)
    (folder / 'DATA').write_bytes(b'left from a crash')
    copied, problem = fb.before_play(b)
    assert copied == [] and 'BeAGM0' in problem and 'DATA' in problem and 'INDEX' in problem


def test_low_disk_skips_and_says_so(tmp_path, monkeypatch):
    b = make_build(tmp_path)
    put_save(b)
    monkeypatch.setattr(fb.shutil, 'disk_usage', lambda path: types.SimpleNamespace(total=10 << 30, used=9 << 30, free=1 << 30))
    copied, problem = fb.before_play(b)
    assert copied == [] and '2 GB' in problem and fb.list_copies(b) == []


def test_a_partial_or_failed_copy_is_never_listed_and_tidy_recovers(tmp_path, monkeypatch):
    b = make_build(tmp_path)
    put_save(b)
    fb.before_play(b)
    rows = fb.list_copies(b)
    assert len(rows) == 1
    root = pathlib.Path(fb.root(b))
    partial = root / '.tmp-dead'
    partial.mkdir()
    (partial / 'DATA').write_bytes(b'x')
    assert len(fb.list_copies(b)) == 1
    # a complete-looking folder missing DATA/INDEX is not listed
    damaged = root / rows[0]['id']
    (damaged / 'INDEX').unlink()
    assert fb.list_copies(b) == []
    # a failed copy removes its temp and leaves no listed copy
    b2 = make_build(tmp_path, 'hajdeo')
    put_save(b2)
    real = fb.shutil.copytree

    def boom(a, b_, *args, **kw):
        raise OSError(28, 'No space left on device')
    monkeypatch.setattr(fb.shutil, 'copytree', boom)
    copied, problem = fb.before_play(b2)
    assert copied == [] and 'copy' in problem.lower() and fb.list_copies(b2) == []
    monkeypatch.setattr(fb.shutil, 'copytree', real)


def test_tidy_recovers_a_franchise_folder_after_a_power_cut(tmp_path):
    b = make_build(tmp_path)
    put_save(b, data=b'old', index=b'old-index')
    was = tree(pathlib.Path(b.save_dir) / 'BeAGM0')
    savedata = pathlib.Path(b.save_dir)
    old = slots.OLD + 'BeAGM0-0123abcd'
    os.rename(savedata / 'BeAGM0', savedata / old)
    (savedata / (slots.INTENT + 'BeAGM0')).write_text('{"old": "' + old + '"}')
    slots.tidy(str(savedata))
    assert tree(savedata / 'BeAGM0') == was
    assert not [n for n in os.listdir(savedata) if n.startswith('.')]


def test_each_build_has_its_own_copies_and_they_never_mix(tmp_path):
    a, c = make_build(tmp_path, 'hilals'), make_build(tmp_path, 'hajdeo')
    put_save(a, slot='BeAGM0', data=b'A', index=b'A')
    put_save(c, slot='BeAGM1', data=b'C', index=b'C')
    assert fb.root(a) != fb.root(c)
    fb.before_play(a)
    fb.before_play(c)
    ra, rc = fb.list_copies(a), fb.list_copies(c)
    assert [r['slot'] for r in ra] == ['BeAGM0'] and [r['slot'] for r in rc] == ['BeAGM1']
    assert ra[0]['id'] != rc[0]['id']
    was_c = tree(pathlib.Path(c.save_dir) / 'BeAGM1')
    with pytest.raises(fb.CopyError):
        fb.put_back(a, rc[0]['id'])
    assert tree(pathlib.Path(c.save_dir) / 'BeAGM1') == was_c
    put_save(a, slot='BeAGM0', data=b'AA', index=b'AA')
    fb.put_back(a, ra[0]['id'])
    assert (pathlib.Path(a.save_dir) / 'BeAGM0' / 'DATA').read_bytes() == b'A'
    assert tree(pathlib.Path(c.save_dir) / 'BeAGM1') == was_c


def test_a_fifty_megabyte_copy_is_under_a_second(tmp_path):
    b = make_build(tmp_path)
    put_save(b, data=b'x' * (50 << 20), index=b'index')
    started = time.perf_counter()
    copied, problem = fb.before_play(b)
    first = time.perf_counter() - started
    assert copied and not problem
    started = time.perf_counter()
    copied, problem = fb.before_play(b)
    second = time.perf_counter() - started
    assert copied == [] and not problem
    assert first < 1.0 and second < 1.0, (first, second)


@pytest.fixture
def app(tmp_path, monkeypatch):
    root = install(tmp_path / 'b' / 'v1.0.2', 'hilals')
    monkeypatch.setenv(B.ENV['hilals'], str(root))
    monkeypatch.setenv(B.ENV['hajdeo'], str(tmp_path / 'none-hajdeo'))
    monkeypatch.setenv(B.ENV[B.VRAM], str(tmp_path / 'none-vram'))
    monkeypatch.setattr(procs, 'game_running', lambda: False)
    monkeypatch.setattr(slots, 'game_running', lambda: False)
    _host, ctl, api = app_main.build(reopen=False)
    return ctl, api, root


def test_franchise_tests_do_not_ask_windows_whether_nhl24_is_running(monkeypatch):
    monkeypatch.setattr(slots, 'process_names', lambda: (_ for _ in ()).throw(AssertionError('asked Windows')))
    assert slots.game_running() is False


def test_setup_lists_franchise_copies_and_put_back_call_restores(app):
    ctl, api, root = app
    build = ctl.builds.current
    savedata = pathlib.Path(build.save_dir)
    savedata.mkdir(parents=True, exist_ok=True)
    put_save(build, data=b'old', index=b'old-index')
    fb.before_play(build)
    put_save(build, data=b'new', index=b'new-index')
    rows = ctl.parts['setup'].view()['franchise']['rows']
    assert len(rows) == 1 and rows[0]['slot'] == 'BeAGM0' and rows[0]['when'] and rows[0]['size_text']
    assert api.setup_franchise_put(rows[0]['id']) == {'ok': True}
    settle(ctl)
    assert (savedata / 'BeAGM0' / 'DATA').read_bytes() == b'old'
    assert (savedata / 'BeAGM0' / 'INDEX').read_bytes() == b'old-index'
    rows = ctl.parts['setup'].view()['franchise']['rows']
    assert len(rows) == 2 and any(r['reason'] == 'before put back' for r in rows)


def test_play_copies_a_changed_franchise_before_popen_and_a_problem_never_stops_the_start(tmp_path, monkeypatch):
    host = WebHost({}, disk=False)
    ctl = types.SimpleNamespace(host=host, prefs={}, hide_app=lambda: None, show_app=lambda: None,
                                toast=lambda text, tone='info': host.send('toast', {'text': text, 'tone': tone}))
    b = make_build(tmp_path)
    root = pathlib.Path(b.root)
    (root / 'user').mkdir(parents=True, exist_ok=True)
    b.exe, b.eboot, b.config, b.version, b.version_from = str(root / 'nhl24.exe'), '', '', '', ''
    calls = []

    class Proc:
        pid = 4242
    monkeypatch.setattr(launch, 'problems', lambda build: [])
    monkeypatch.setattr(launch.emusettings, 'read', lambda build: {})
    monkeypatch.setattr(launch.procs, 'game_running', lambda: False)
    monkeypatch.setattr(launch.procs, 'clean_environment', lambda: {})
    monkeypatch.setattr(launch.Game, '_watch', lambda self, *a: None)
    monkeypatch.setattr(launch.Game, '_wait', lambda self, *a: None)
    monkeypatch.setattr(launch.subprocess, 'Popen', lambda args, cwd=None, env=None: calls.append('popen') or Proc())
    put_save(b, data=b'A', index=b'A')
    real = fb.before_play

    def copied(build):
        calls.append('copy')
        return real(build)
    monkeypatch.setattr(launch.franchise_backup, 'before_play', copied)
    assert launch.Game(ctl).start(b) == 4242
    assert calls == ['copy', 'popen'] and len(fb.list_copies(b)) == 1

    calls.clear()
    monkeypatch.setattr(launch.franchise_backup, 'before_play', lambda build: ([], 'Franchise copies were skipped: less than 2 GB is free.'))
    assert launch.Game(ctl).start(b) == 4242
    assert calls == ['popen'] and any('less than 2 GB' in line for line in host.lines)
    events = host.take('quick') or {}
    assert any(e[0] == 'toast' and 'less than 2 GB' in e[1]['text'] for e in events.get('events', []))

    calls.clear()

    def boom(build):
        calls.append('copy')
        raise OSError('disk full')
    monkeypatch.setattr(launch.franchise_backup, 'before_play', boom)
    assert launch.Game(ctl).start(b) == 4242
    assert calls == ['copy', 'popen'] and any('Franchise copies were not made: disk full' in line for line in host.lines)
