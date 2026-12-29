"""Restore of the Utah files: nothing puts them back by itself, and Restore undoes every colour change."""
import pathlib

import pytest

from overtime_roster.app import paths, setup_ctl, suite_engine, suite_gen4b, suite_legacy
from test_setup_download import add_vram, fresh, settle, web  # noqa: F401 (fixtures)
from test_suite_legacy import (DATA_G, IDX_G, _block_ranges, _game_root, _index, _index_raw, _record, _stored,
                               _type0_blocks, _wk)


def _count_jobs(ctl, monkeypatch):
    started = []
    real = ctl.job

    def job(title, *a, **k):
        started.append(title)
        return real(title, *a, **k)
    monkeypatch.setattr(ctl, 'job', job)
    return started


def test_after_restore_four_looks_start_no_apply_job(fresh, monkeypatch):
    home, hajdeo, ctl, api = fresh
    vram, vroot = add_vram(home, ctl)
    tex = pathlib.Path(vram.user_dir) / 'texture_override'
    api.setup_utah()
    settle(ctl)
    assert (tex / 'a.dds').exists()
    ctl.parts['setup']._run_utah_restore()
    settle(ctl)
    assert not (tex / 'a.dds').exists()
    assert 'utah_restored' not in ctl.prefs['setup']
    started = _count_jobs(ctl, monkeypatch)
    for _ in range(4):
        api.setup_look()
        settle(ctl)
    assert started == [] and not (tex / 'a.dds').exists()
    ctl.parts['setup'].ready()
    settle(ctl)
    assert started == []


def test_apply_utah_update_puts_them_back_whatever_an_old_setting_says(fresh):
    home, hajdeo, ctl, api = fresh
    vram, vroot = add_vram(home, ctl)
    tex = pathlib.Path(vram.user_dir) / 'texture_override'
    api.setup_utah()
    settle(ctl)
    ctl.parts['setup']._run_utah_restore()
    settle(ctl)
    assert 'utah_restored' not in ctl.prefs['setup']
    ctl.remember(setup={'utah_restored': True})             # an old setting is neither read nor changed
    api.setup_utah()
    settle(ctl)
    assert ctl.prefs['setup']['utah_restored'] is True
    assert (tex / 'a.dds').exists() and ctl.prefs['setup']['utah']['textures'] == 2


def test_restore_undoes_colours_applied_in_two_separate_steps(fresh, monkeypatch, tmp_path):
    home, hajdeo, ctl, api = fresh
    raw = b'A' * 512 + b'B' * 512
    stored = _type0_blocks(raw, 512)
    ranges = _block_ranges(stored)
    r1 = _record('nhl/ui/a.bin', DATA_G, 0, 512, ranges[0][0], ranges[0][1])
    r2 = _record('nhl/ui/b.bin', DATA_G, 512, 512, ranges[1][0], ranges[1][1])
    idx_stored = _stored(_index_raw([r1, r2]), 262144)
    root = _game_root(tmp_path, 'game', [idx_stored, stored], [(IDX_G, 0), (DATA_G, 1)])
    backups = paths.app_path(paths.BACKUPS, 'suite')

    def read(name):
        return suite_legacy.read_legacy(root, _index(root), name, oodle=None)
    new_a = bytes((i * 7 + 3) % 256 for i in range(512))
    new_b = bytes((i * 5 + 1) % 256 for i in range(512))
    for name, data in (('nhl/ui/a.bin', new_a), ('nhl/ui/b.bin', new_b)):     # two separate transactions
        suite_legacy.replace_legacy(root, _index(root), {name: data}, backups_dir=backups, oodle=None,
                                    kind='utah-colours', note='Utah Mammoth team colours', **_wk())
    assert read('nhl/ui/a.bin') == new_a and read('nhl/ui/b.bin') == new_b
    assert len(suite_engine.read_undo(str(root), backups)['entries']) == 2
    ctl.remember(setup={'utah_colours': {'applied': True, 'root': str(root), 'when': 'then'}})
    monkeypatch.setattr(setup_ctl.SetupCtl, '_utah_game_root', lambda self, build=None: str(root))
    real_undo = suite_engine.undo_last
    monkeypatch.setattr(suite_engine, 'undo_last', lambda r, b, **k: real_undo(r, b, **{**k, **_wk()}))
    ctl.parts['setup']._run_utah_restore()
    settle(ctl)
    assert read('nhl/ui/a.bin') == b'A' * 512 and read('nhl/ui/b.bin') == b'B' * 512
    assert suite_engine.read_undo(str(root), backups)['entries'] == []
    assert 'Stock game colours restored: 2 Utah colour changes undone' in ctl.status['text']
    assert 'utah_colours' not in ctl.prefs['setup'] and 'utah_restored' not in ctl.prefs['setup']

