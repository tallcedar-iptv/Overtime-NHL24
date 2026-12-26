"""Rolling back or replacing the US 1.60 update while a mod package is installed. The package's files in game-UPDATE
would be deleted with that folder, while its changes in game\\ stay: the game then mixes the package with another
update, and the Mods tab's Revert refuses for good ("changed by something else"), because the files it would put back
are gone. Suite Game asks for the package to be reverted first."""
import shutil

import pytest

import fake_mods
from overtime_roster.app import mods_engine, patch_ctl, procs, suite_update
from overtime_roster.app.suite_common import SuiteError
from test_mods_engine import GI, Usage, build

FILES = [
    {'path': 'game\\Data\\Gen4b\\a.bin', 'action': 'patch', 'stock_bytes': b'A' * 64, 'mod_bytes': b'a' * 64},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\u.bin', 'action': 'patch', 'stock_bytes': b'U' * 64, 'mod_bytes': b'u' * 64},
]


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setattr(procs, 'processes', lambda: [])
    monkeypatch.setattr(patch_ctl, 'program_path', lambda pid: '')
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(100 * GI))


def test_update_rollback_waits_for_the_mod_package_to_be_reverted(tmp_path):
    root, p, pkg, snap, backups = build(tmp_path, files=FILES)
    stock = fake_mods.tree_hashes(root)
    earlier = root / (suite_update.UPDATE_BACKUP_PREFIX + 'earlier')      # the update that was there before Overtime's
    earlier.mkdir()
    mods_engine.apply(str(root), pkg, snap, backups)
    installed = fake_mods.tree_hashes(root)
    with pytest.raises(SuiteError) as err:
        suite_update.rollback_update(str(root), str(earlier), processes=lambda: [], program_path=lambda pid: '')
    assert 'Mods tab' in str(err.value)
    assert fake_mods.tree_hashes(root) == installed and earlier.is_dir()
    state = mods_engine.find_states(str(root), backups)['states'][0]
    mods_engine.revert(str(root), state, state['dir'])
    shutil.rmtree(earlier)
    assert fake_mods.tree_hashes(root) == stock
