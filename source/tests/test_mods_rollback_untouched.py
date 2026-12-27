"""When an install stops part way, the rollback puts back only what it changed. The file it was about to write is still
the original: copying it again needs as much free space as the file, and fails the same way the install did when another
program holds it."""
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


def test_a_file_held_for_good_still_stops_the_install(tmp_path, monkeypatch):
    root, p, pkg, snap, backups = build(tmp_path)
    stock = fake_mods.tree_hashes(root)
    real = os.replace
    monkeypatch.setattr(mods_engine.time, 'sleep', lambda s: None)
    monkeypatch.setattr(os, 'replace', lambda src, dst, *a, **k: (_ for _ in ()).throw(PermissionError(13, 'Access is denied'))
                        if str(dst).endswith('b.bin') else real(src, dst, *a, **k))
    with pytest.raises(mods_engine.ModsError) as err:
        mods_engine.apply(str(root), pkg, snap, backups)
    assert 'The stock files were put back.' in str(err.value)
    monkeypatch.setattr(os, 'replace', real)
    assert fake_mods.tree_hashes(root) == stock
    assert mods_engine.find_states(str(root), backups)['states'] == []      # nothing is left for Revert to do


def test_a_cancelled_install_does_not_copy_the_untouched_file_again(tmp_path, monkeypatch):
    root, p, pkg, snap, backups = build(tmp_path)
    stock = fake_mods.tree_hashes(root)
    b = root / 'game' / 'Data' / 'Gen4b' / 'b.bin'
    real, replaced = os.replace, []
    monkeypatch.setattr(os, 'replace', lambda src, dst, *a, **k: (replaced.append(str(dst)), real(src, dst, *a, **k))[1])
    with pytest.raises(mods_engine.Cancelled):
        mods_engine.apply(str(root), pkg, snap, backups,       # Cancel pressed while b.bin, the last file, is written
                          cancelled=lambda: os.path.exists(str(b) + mods_engine.NEW_SUFFIX))
    assert str(b) not in replaced
    assert fake_mods.tree_hashes(root) == stock
