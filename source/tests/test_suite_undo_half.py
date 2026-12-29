"""An undo that cannot write every file: it takes itself back, or "Undo last change" goes on from where it stopped, also after a
restart. And the look at the files behind the list of changes never keeps a write from its .toc files. Made-up game files."""
import os
import threading
import time

import pytest

import fake_mods
import test_putback as tp
from overtime_roster.app import durable, mods_own, paths, suite_common, suite_engine, suite_keep, suite_restore
from test_mods_tab import ask_answer, run, settle, view
from test_putback import BLUE, GREEN, PIC, RED, STOCK, colour_of, install, logo
from test_suite_changes import app, changes, labels, pictures, restore      # noqa: F401 (app is the fixture)


def back():
    return paths.app_path(paths.BACKUPS, 'suite')


def locked(monkeypatch, a, *which, cas=False):
    """The n-th writes of a .toc file of the game fail (1: the first), and with `cas` every cut of a .cas file."""
    real, n = suite_common.write_atomic, [0]

    def write(path, data, **k):
        if path.endswith('.toc') and path.startswith(a['root']):
            n[0] += 1
            if n[0] in which or -1 in which and n[0] > 1:
                raise PermissionError(13, 'The file is in use', path)
        return real(path, data, **k)
    monkeypatch.setattr(suite_common, 'write_atomic', write)
    if cas:
        def cut(_root, rel, _length):
            raise PermissionError(13, 'The file is in use', rel)
        monkeypatch.setattr(suite_engine, '_truncate_cas', cut)


def two_edits(a):
    """A logo, and pictures that are in both .toc files. Returns the files as they were between the two."""
    logo(a, 22, BLUE)
    between = fake_mods.tree_hashes(a['root'])
    pictures(a, pic=GREEN, ice1=RED)
    assert len(suite_keep.live(a['root'])['entries'][-1]['toc_written']) == 2
    return between


def undo(a):
    run(a['ctl'], a['ctl'].parts['suite']._run_mods_undo)
    return a['ctl'].status


def list_restore(a):
    return restore(a, 0)


def stock(a):
    ask_answer(a['ctl'], a['api'], a['api'].suite_mods_restore_stock()['asked'], 'restore')
    return a['ctl'].status


@pytest.mark.parametrize('how', [undo, list_restore, stock])
@pytest.mark.parametrize('cas', [False, True])
def test_a_file_in_use_takes_the_undo_back(app, monkeypatch, how, cas):     # noqa: F811
    between = two_edits(app)
    changes(app)
    before = fake_mods.tree_hashes(app['root'])
    with monkeypatch.context() as m:
        locked(m, app, *(() if cas else (2,)), cas=cas)
        said = how(app)
    assert 'Nothing was changed' in said['text'] and 'in use' in said['text'] and said['tone'] == 'bad'
    assert fake_mods.tree_hashes(app['root']) == before
    assert all(r['can'] for r in changes(app)) and len(changes(app)) == 2
    how(app)
    assert fake_mods.tree_hashes(app['root']) == (app['stock'] if how is stock else between)


def half(a, monkeypatch):
    """Neither the undo nor its way back can write the second .toc file or the first one again."""
    with monkeypatch.context() as m:
        locked(m, a, -1)
        said = undo(a)
    assert 'half way' in said['text'] and 'Nothing was changed' not in said['text']


@pytest.mark.parametrize('how', ['undo', 'stock', 'restart', 'package'])
def test_an_undo_that_stopped_half_way_goes_on(app, monkeypatch, how):     # noqa: F811
    between = two_edits(app)
    half(app, monkeypatch)
    now = fake_mods.tree_hashes(app['root'])
    assert now not in (between, app['stock']) and mods_own.interrupted(app['root']) and mods_own.half_done(app['root'])
    assert [(r['can'], r['why']) for r in changes(app)] == [(False, suite_restore.MSG_HALF)] * 2
    if how == 'package':                    # it takes Overtime's edits off first, and that repairs it
        assert [e['kind'] for e in mods_own.take_off(app['root'], [])] == ['centerice', 'textures']
        assert fake_mods.tree_hashes(app['root']) == app['stock']
        return
    if how == 'restart':                    # nothing but the files and the undo list tells it
        app = {**app, **tp.start()}
    if how == 'stock':
        assert stock(app)['tone'] == 'good' and fake_mods.tree_hashes(app['root']) == app['stock']
        return
    assert undo(app)['tone'] == 'good' and fake_mods.tree_hashes(app['root']) == between
    assert len(labels(app)) == 1 and colour_of(app, 22) == BLUE and colour_of(app, PIC) == STOCK


def test_restore_stock_that_stopped_half_way_goes_on(app, monkeypatch):     # noqa: F811
    pictures(app, pic=RED, ice1=BLUE)
    logo(app, 22, BLUE)
    pictures(app, pic=GREEN, ice1=RED)
    with monkeypatch.context() as m:
        locked(m, app, -1)
        said = stock(app)['text']
    assert 'Restore stock game' in said and '(The file is in use)' in said and fake_mods.tree_hashes(app['root']) != app['stock']
    assert {(r['can'], r['why']) for r in changes(app)} == {(False, suite_engine.MSG_HALF_STOCK.format(why=''))}
    before = fake_mods.tree_hashes(app['root'])
    assert undo(app)['text'] == suite_engine.MSG_HALF_STOCK.format(why='') and fake_mods.tree_hashes(app['root']) == before
    assert stock(app)['tone'] == 'good' and fake_mods.tree_hashes(app['root']) == app['stock'] and changes(app) == []


def test_the_undo_list_that_cannot_be_written(app, monkeypatch):     # noqa: F811
    between = two_edits(app)
    with monkeypatch.context() as m:
        def full(*_a):
            raise OSError(28, 'No space left')
        m.setattr(suite_engine, '_save_undo_entries', full)
        assert 'half way' in undo(app)['text']
    assert fake_mods.tree_hashes(app['root']) == between
    assert {r['why'] for r in changes(app)} == {suite_restore.MSG_HALF}
    assert undo(app)['tone'] == 'good' and fake_mods.tree_hashes(app['root']) == between and len(changes(app)) == 1


def test_a_half_undone_change_that_another_program_changed_too(app, monkeypatch):     # noqa: F811
    two_edits(app)
    half(app, monkeypatch)
    path = os.path.join(app['root'], *suite_keep.live(app['root'])['entries'][-1]['toc_written'][0].split('\\'))
    with open(path, 'ab') as f:
        f.write(b'other')
    before = fake_mods.tree_hashes(app['root'])
    assert undo(app)['text'] == suite_engine.MSG_UNDO_CONFLICT and fake_mods.tree_hashes(app['root']) == before


def test_a_file_held_for_a_moment_is_waited_for(tmp_path, monkeypatch):
    (tmp_path / 'new').write_bytes(b'new')
    (tmp_path / 'old').write_bytes(b'old')
    real, left = os.replace, [2]

    def replace(src, dst):
        if left[0]:
            left[0] -= 1
            raise PermissionError(5, 'Access is denied')
        real(src, dst)
    monkeypatch.setattr(durable.os, 'replace', replace)
    monkeypatch.setattr(durable, 'RETRY_PAUSE', 0)
    durable.replace(str(tmp_path / 'new'), str(tmp_path / 'old'))
    assert (tmp_path / 'old').read_bytes() == b'new'
    (tmp_path / 'new').write_bytes(b'newer')
    left[0] = 99
    with pytest.raises(PermissionError):
        durable.replace(str(tmp_path / 'new'), str(tmp_path / 'old'))
    assert (tmp_path / 'old').read_bytes() == b'new'


def test_the_look_at_the_files_never_meets_a_write(app, monkeypatch):     # noqa: F811
    """The look has a .toc file open when the player presses Undo: the undo waits for it. Pressed the other way round, the look
    waits for the next time the page asks."""
    between = two_edits(app)
    ctl, inside, go = app['ctl'], threading.Event(), threading.Event()
    changes(app)
    real, opened = suite_engine._sha256_file, []

    def slow(path):
        if threading.current_thread().name == 'suite-changes' and str(path).endswith('.toc') and str(path).startswith(app['root']):
            opened.append(ctl.busy)
            with open(path, 'rb') as f:
                f.read(10)
                inside.set()
                go.wait(5)
        return real(path)
    monkeypatch.setattr(suite_engine, '_sha256_file', slow)
    ctl.parts['changes']._seen = (None, None)
    view(ctl, 'suite_mods')
    assert inside.wait(5)
    wrote = []
    monkeypatch.setattr(suite_engine, 'undo_last', lambda *a, real=suite_engine.undo_last, **k: (wrote.append(go.is_set()), real(*a, **k))[1])
    ctl.parts['suite']._run_mods_undo()
    time.sleep(.2)
    assert not wrote and ctl.busy
    go.set()
    settle(ctl)
    assert wrote == [True] and ctl.status['tone'] == 'good' and fake_mods.tree_hashes(app['root']) == between
    changes(app)
    opened.clear()
    ctl.parts['changes']._seen = (None, None)
    with ctl.reading:                       # the thread is started, then a job takes the busy flag before it reads
        view(ctl, 'suite_mods')
        ctl.busy = 'Writing'
    time.sleep(.2)
    assert opened == []
    ctl.busy = None
    assert len(changes(app)) == 1 and opened


def test_a_package_after_a_half_undone_change_asks_for_the_undo(app, monkeypatch):     # noqa: F811
    logo(app, 22, BLUE)
    pictures(app, pic=GREEN, ice1=RED)
    half(app, monkeypatch)
    undo(app)
    install(app)
    assert app['ctl'].parts['mods'].state['status'] == 'installed'


def test_an_old_unfinished_record_does_not_stop_the_undo_from_going_on(app, monkeypatch):     # noqa: F811
    before = set(os.listdir(back())) if os.path.isdir(back()) else set()
    real = suite_common.write_atomic
    seen = []

    def full(path, data, **k):                  # the disk is full right after the snapshot: no game file is touched
        seen.append(str(path))
        if len([p for p in seen if 'snapshot.json' in p or 'pending' in p]) >= 3:
            raise OSError(28, 'No space left on device')
        return real(path, data, **k)
    with monkeypatch.context() as m:
        m.setattr(suite_common, 'write_atomic', full)
        run(app['ctl'], app['ctl'].parts['suite']._run_centerice_apply, 22, tp.picture(GREEN))
    assert 'No space' in app['ctl'].status['text']
    assert fake_mods.tree_hashes(app['root']) == app['stock'] and set(os.listdir(back())) != before
    assert [b for b in suite_engine.find_backups(app['root'], back())['entries'] if b.get('orphan')]
    between = two_edits(app)
    half(app, monkeypatch)
    assert fake_mods.tree_hashes(app['root']) != between
    said = undo(app)
    assert said['tone'] == 'good', said
    assert fake_mods.tree_hashes(app['root']) == between


def test_the_list_never_stays_at_checking(app, monkeypatch):     # noqa: F811
    logo(app, 22, BLUE)
    with monkeypatch.context() as m:
        def broken(*_a, **_k):
            raise MemoryError
        m.setattr(suite_restore, 'history', broken)
        rows = changes(app)
    assert rows and not rows[0]['can'] and rows[0]['why'] and app['ctl'].parts['changes']._looking is None


def test_restore_stock_with_files_already_back_and_undo_list_unwritable(app, monkeypatch):  # noqa: F811
    pictures(app, pic=RED, ice1=BLUE)
    logo(app, 22, BLUE)
    pictures(app, pic=GREEN, ice1=RED)
    with monkeypatch.context() as m:
        def full(*_a):
            raise OSError(28, 'No space left')
        m.setattr(suite_engine, '_save_undo_entries', full)
        said = stock(app)['text']
    assert 'half way' in said and 'No space' in said
    assert fake_mods.tree_hashes(app['root']) == app['stock']
    assert stock(app)['tone'] == 'good'
    assert fake_mods.tree_hashes(app['root']) == app['stock'] and changes(app) == []


def test_restore_stock_after_an_undo_whose_list_was_not_written(app, monkeypatch):  # noqa: F811
    pictures(app, pic=RED, ice1=BLUE)
    logo(app, 22, BLUE)
    pictures(app, pic=GREEN, ice1=RED)
    with monkeypatch.context() as m:
        def full(*_a):
            raise OSError(28, 'No space left')
        m.setattr(suite_engine, '_save_undo_entries', full)
        said = undo(app)['text']
    assert 'half way' in said
    assert fake_mods.tree_hashes(app['root']) != app['stock']
    assert stock(app)['tone'] == 'good'
    assert fake_mods.tree_hashes(app['root']) == app['stock'] and changes(app) == []
