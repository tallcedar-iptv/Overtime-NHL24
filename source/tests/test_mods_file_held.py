"""On Windows a file cannot be replaced while another program reads it (an antivirus, the search indexer, or Overtime's
own picture previews reading a game file): the rename fails with 'Access is denied' for a moment. An install or a Revert
waits that moment out instead of undoing everything. Simulated here by a rename that fails once."""
import os
import shutil

import pytest

import fake_mods
from overtime_roster.app import mods_engine, patch_ctl, procs
from test_mods_engine import FILES, GI, Usage, build


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setattr(procs, 'processes', lambda: [])
    monkeypatch.setattr(patch_ctl, 'program_path', lambda pid: '')
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(100 * GI))


def held_once(monkeypatch, ends):
    """os.replace fails once, as Windows does while another program has the file open, for each target ending in `ends`."""
    real, failed = os.replace, []

    def replace(src, dst, *a, **k):
        if str(dst).endswith(ends) and dst not in failed:
            failed.append(dst)
            raise PermissionError(13, 'Access is denied', str(src))
        return real(src, dst, *a, **k)
    monkeypatch.setattr(os, 'replace', replace)
    return failed


@pytest.mark.parametrize('ends', ['state.json', 'a.bin'])
def test_install_waits_for_a_file_held_a_moment(tmp_path, monkeypatch, ends):
    root, p, pkg, snap, backups = build(tmp_path)
    failed = held_once(monkeypatch, ends)
    mods_engine.apply(str(root), pkg, snap, backups)
    assert failed
    assert (root / 'game' / 'Data' / 'Gen4b' / 'a.bin').read_bytes() == FILES[0]['mod_bytes']
    assert mods_engine.find_states(str(root), backups)['states'][0]['status'] == 'installed'


def test_revert_waits_for_a_file_held_a_moment(tmp_path, monkeypatch):
    root, p, pkg, snap, backups = build(tmp_path)
    stock = fake_mods.tree_hashes(root)
    mods_engine.apply(str(root), pkg, snap, backups)
    state = mods_engine.find_states(str(root), backups)['states'][0]
    failed = held_once(monkeypatch, 'a.bin')
    mods_engine.revert(str(root), state, state['dir'])
    assert failed
    assert fake_mods.tree_hashes(root) == stock

