"""A power cut or a killed app during an install or a Revert leaves the half-written copy beside a game file
(name.ot24-mod-new or name.ot24-mod-restore). It can be as large as the file, up to 4 GB. Revert takes them away with
the backup, so nothing of Overtime's stays in the game folder."""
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


@pytest.mark.parametrize('suffix', [mods_engine.NEW_SUFFIX, mods_engine.RESTORE_SUFFIX])
def test_revert_takes_away_half_written_copies(tmp_path, suffix):
    root, p, pkg, snap, backups = build(tmp_path)
    stock = fake_mods.tree_hashes(root)
    mods_engine.apply(str(root), pkg, snap, backups)
    state = mods_engine.find_states(str(root), backups)['states'][0]
    data = root / 'game' / 'Data' / 'Gen4b'
    for name in ('a.bin', 'b.bin'):
        (data / (name + suffix)).write_bytes(b'half written' * 100)
    # the power cut came before b.bin was written: it is still the original
    (data / 'b.bin').write_bytes(b'B' * 40)
    mods_engine.revert(str(root), state, state['dir'])
    assert fake_mods.tree_hashes(root) == stock
