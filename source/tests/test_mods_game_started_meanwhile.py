"""A game started while an install or a Revert is under way: the engine looks again before each step that writes, not only
at the start. Reading every file first can take minutes with a large package."""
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


def starts_after(calls):
    """A game_problem that answers 'not running' `calls` times, then 'running'."""
    seen = []

    def gp():
        seen.append(1)
        return '' if len(seen) <= calls else mods_engine.MSG_GAME_RUNNING
    return gp


def test_revert_stops_when_the_game_starts_after_its_first_look(tmp_path):
    root, p, pkg, snap, backups = build(tmp_path)
    stock = fake_mods.tree_hashes(root)
    mods_engine.apply(str(root), pkg, snap, backups)
    installed = fake_mods.tree_hashes(root)
    state = mods_engine.find_states(str(root), backups)['states'][0]
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.revert(str(root), state, state['dir'], game_problem=starts_after(1))
    assert str(err.value).startswith(mods_engine.MSG_GAME_RUNNING)
    assert 'Press Revert to try again' in str(err.value)
    assert fake_mods.tree_hashes(root) == installed          # nothing was written while the game ran
    state = mods_engine.find_states(str(root), backups)['states'][0]
    mods_engine.revert(str(root), state, state['dir'], game_problem=lambda: '')
    assert fake_mods.tree_hashes(root) == stock


def test_install_looks_again_before_its_last_step(tmp_path):
    root, p, pkg, snap, backups = build(tmp_path)
    stock = fake_mods.tree_hashes(root)
    finished = []
    looks = 2 + len(snap['entries'])                         # before the stock check, after it, and before each file
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root), pkg, snap, backups, game_problem=starts_after(looks),
                          finish=lambda state, save, data: finished.append(1))
    assert str(err.value).startswith(mods_engine.MSG_GAME_RUNNING)
    assert finished == []
    assert fake_mods.tree_hashes(root) == stock
    assert mods_engine.find_states(str(root), backups)['states'] == []
