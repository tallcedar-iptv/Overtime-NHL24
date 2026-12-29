"""Rolling back the US 1.60 update while one of Overtime's own Suite edits is in game-UPDATE. Since 0.1.34 a picture that
the update also has (center ice of 11 NHL teams, other pictures) is written into the update's own files, so rolling the
update back deleted the edit with that folder while its undo record stayed: the edit was gone without a word, the list of
changes said something else had changed the files, and Undo last change refused. The same rule as for a mod package
(test_mods_update_rollback.py): the edit is taken out first. Made-up game files (test_putback.py)."""
import os

import pytest

import fake_mods
import test_putback as tp
from overtime_roster.app import suite_keep, suite_update
from overtime_roster.app.suite_common import SuiteError
from test_putback import app  # noqa: F401  (the fixture: a base game and a US 1.60 update with its own center ice 1)


def _rollback(a):
    return suite_update.rollback_update(a['root'], '', processes=lambda: [], program_path=lambda pid: '')


def _update(a):
    return os.path.join(a['root'], suite_update.UPDATE_FOLDER)


def _written(a):
    (entry,) = suite_keep.live(a['root'])['entries']
    return [rel.lower() for rel in entry['toc_written']]


def test_update_rollback_waits_for_own_edits_in_the_update(app):
    tp.logo(app, 1, tp.RED)                         # the update has its own center ice 1, so the edit goes there
    assert all(rel.startswith('game-update\\') for rel in _written(app))
    before = fake_mods.tree_hashes(app['root'])
    with pytest.raises(SuiteError) as err:
        _rollback(app)
    assert err.value.code == 'suite_edits' and 'Center ice' in str(err.value)
    assert fake_mods.tree_hashes(app['root']) == before and os.path.isdir(_update(app))
    tp.undo_all(app)                                # once the edit is out, the update can go
    _rollback(app)
    assert not os.path.isdir(_update(app))


def test_the_page_says_so_before_it_asks(app):
    tp.logo(app, 1, tp.RED)
    suite = app['ctl'].parts['suite']
    suite._remember_update_state('', app['root'])   # the update was installed by Overtime: Roll back is offered
    with app['ctl'].lock:
        suite.update_installed = True
    answer = app['api'].suite_update_rollback()
    assert 'asked' not in answer and 'game-UPDATE' in answer['error'] and 'Center ice' in answer['error']
    assert os.path.isdir(_update(app))


def test_own_edits_only_in_the_base_game_do_not_stop_it(app):
    tp.logo(app, 22, tp.GREEN)                      # only the base game has center ice 22
    assert not any(rel.startswith('game-update\\') for rel in _written(app))
    _rollback(app)
    assert not os.path.isdir(_update(app))


def test_an_edit_that_was_taken_out_by_itself_does_not_stop_it(app):
    tp.logo(app, 1, tp.RED)
    tp.logo(app, 22, tp.GREEN)
    from test_suite_changes import changes, restore
    assert [r['label'] for r in changes(app)][1].startswith('Center ice')
    restore(app, 1)                                 # the update's center ice 1 comes back by itself
    assert suite_update.own_edits_in_update(app['root']) == []


def test_a_damaged_undo_list_stops_the_rollback(app):
    """An unreadable list might hold edits in game-UPDATE: it must stop with a plain sentence, not count as none."""
    import pathlib
    from overtime_roster.app import paths, suite_engine
    ctl = app['ctl']
    backups = paths.app_path(paths.BACKUPS, 'suite')
    undo = pathlib.Path(suite_engine._undo_path(app['root'], backups))
    undo.parent.mkdir(parents=True, exist_ok=True)
    undo.write_text('{not a list', encoding='utf-8')
    before = fake_mods.tree_hashes(app['root'])
    with pytest.raises(SuiteError) as err:
        _rollback(app)
    assert err.value.code == 'suite_edits_unreadable' and 'could not be read' in str(err.value)
    assert fake_mods.tree_hashes(app['root']) == before and os.path.isdir(_update(app))
    suite = ctl.parts['suite']
    suite._remember_update_state('', app['root'])
    with ctl.lock:
        suite.update_installed = True
    answer = app['api'].suite_update_rollback()
    assert 'error' in answer and 'could not be read' in answer['error']
    assert fake_mods.tree_hashes(app['root']) == before and os.path.isdir(_update(app))


@pytest.mark.skipif(os.name != 'nt', reason='Windows file lock')
def test_a_locked_undo_list_stops_the_rollback(app):
    """Another program holding the undo list open means Overtime cannot tell whether edits are in the update."""
    import ctypes
    import pathlib
    from ctypes import wintypes
    from overtime_roster.app import paths, suite_engine
    ctl = app['ctl']
    backups = paths.app_path(paths.BACKUPS, 'suite')
    undo = pathlib.Path(suite_engine._undo_path(app['root'], backups))
    undo.parent.mkdir(parents=True, exist_ok=True)
    undo.write_text('{"schema": 1, "root": "x", "entries": []}', encoding='utf-8')
    k32 = ctypes.windll.kernel32
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = k32.CreateFileW(str(undo), 0x80000000 | 0x40000000, 0, None, 3, 0x80, None)
    assert handle not in (None, ctypes.c_void_p(-1).value)
    before = fake_mods.tree_hashes(app['root'])
    try:
        with pytest.raises(SuiteError) as err:
            _rollback(app)
        assert err.value.code == 'suite_edits_unreadable'
        suite = ctl.parts['suite']
        suite._remember_update_state('', app['root'])
        with ctl.lock:
            suite.update_installed = True
        answer = app['api'].suite_update_rollback()
        assert 'error' in answer and 'could not be read' in answer['error']
    finally:
        k32.CloseHandle(handle)
    assert fake_mods.tree_hashes(app['root']) == before and os.path.isdir(_update(app))
