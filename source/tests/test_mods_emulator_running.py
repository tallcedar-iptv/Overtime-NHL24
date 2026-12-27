"""The Mods tab's process check sees every program the Suite's check sees: the PS4 emulator and the other names the game
runs under. Otherwise an install or a Revert writes into files a running game has open."""
import pathlib
import shutil

import pytest

import fake_mods
from overtime_roster.app import mods_engine, mods_pkg, patch_ctl, paths, procs, suite_engine
from test_mods_engine import FILES, GI, Usage, build  # noqa: F401


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setattr(procs, 'processes', lambda: [])
    monkeypatch.setattr(patch_ctl, 'program_path', lambda pid: '')
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(100 * GI))


@pytest.mark.parametrize('exe', ['shadps4.exe', 'shadPS4.exe', 'nhl24_new.exe', 'NHL24PC.exe'])
def test_mods_and_suite_see_the_same_running_programs(tmp_path, exe):
    running = lambda: [(9, exe)]    # noqa: E731
    suite = suite_engine.game_problem(str(tmp_path), processes=running, program_path=lambda pid: '')
    assert suite                                    # the Suite tab refuses to write
    assert mods_engine.game_problem(str(tmp_path), processes=running, program_path=lambda pid: '') == suite


def test_install_refused_while_the_emulator_runs(tmp_path, monkeypatch):
    root, p, pkg, snap, backups = build(tmp_path)
    before = fake_mods.tree_hashes(root)
    monkeypatch.setattr(procs, 'processes', lambda: [(9, 'shadps4.exe')])
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root), pkg, snap, backups)
    assert str(err.value) == suite_engine.MSG_SHADPS4
    assert fake_mods.tree_hashes(root) == before
    assert not pathlib.Path(backups).exists()
