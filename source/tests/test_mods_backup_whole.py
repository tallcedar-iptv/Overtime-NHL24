"""A mod backup is whole or gone. When Windows keeps its state.json for a moment (another program, or a page of this app
reading it), deleting the folder must not leave state.json behind without the data and list it names: Overtime would then
call the backup unreadable and refuse every later install in that game folder."""
import os
import shutil

import pytest

import fake_mods
from overtime_roster.app import mods_engine, patch_ctl, procs
from test_mods_engine import GI, Usage, build


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setattr(procs, 'processes', lambda: [])
    monkeypatch.setattr(patch_ctl, 'program_path', lambda pid: '')
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(100 * GI))


def state_json_held(monkeypatch):
    real_remove, real_unlink = os.remove, os.unlink

    def held(real):
        def delete(path, *a, **k):
            if os.path.basename(str(path)) == 'state.json':
                raise PermissionError(13, 'Access is denied', str(path))
            return real(path, *a, **k)
        return delete
    monkeypatch.setattr(os, 'remove', held(real_remove))
    monkeypatch.setattr(os, 'unlink', held(real_unlink))
    return lambda: (monkeypatch.setattr(os, 'remove', real_remove), monkeypatch.setattr(os, 'unlink', real_unlink))


def test_revert_never_leaves_a_state_json_without_its_backup(tmp_path, monkeypatch):
    root, p, pkg, snap, backups = build(tmp_path)
    stock = fake_mods.tree_hashes(root)
    mods_engine.apply(str(root), pkg, snap, backups)
    state = mods_engine.find_states(str(root), backups)['states'][0]
    let_go = state_json_held(monkeypatch)
    try:
        mods_engine.revert(str(root), state, state['dir'])
    except mods_engine.ModsError as err:
        assert 'Press Revert again' in str(err)
    let_go()
    assert fake_mods.tree_hashes(root) == stock
    found = mods_engine.find_states(str(root), backups)
    assert found['problems'] == []                      # never "a saved mod backup could not be read"
    facts = mods_engine.game_facts(str(root), game_info=lambda path: {'title': 'CUSA37933', 'version': '01.00',
                                                                       'update': '01.60'})
    states = found['states']
    if states:                                          # still whole: a second Revert finishes it
        mods_engine.revert(str(root), states[0], states[0]['dir'])
    assert mods_engine.find_states(str(root), backups) == {'states': [], 'problems': []}
    assert mods_engine.gate(str(root), facts)['gate'] == 'ok'
    mods_engine.apply(str(root), pkg, snap, backups)    # the next install is not blocked


def test_a_stopped_install_never_leaves_a_state_json_without_its_backup(tmp_path, monkeypatch):
    root, p, pkg, snap, backups = build(tmp_path)
    stock = fake_mods.tree_hashes(root)
    let_go = state_json_held(monkeypatch)
    with pytest.raises(mods_engine.ModsError):
        mods_engine.apply(str(root), pkg, snap, backups, game_problem=iter(['', '', '', '', 'NHL 24 is running.']).__next__)
    let_go()
    assert fake_mods.tree_hashes(root) == stock
    assert mods_engine.find_states(str(root), backups)['problems'] == []
