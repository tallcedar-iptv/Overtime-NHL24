"""A candidate game folder that has game\\eboot.bin but no game\\Data says what is really missing."""
import pathlib
import shutil

import fake_mods
from overtime_roster.app import mods_engine, patch_ctl, procs
from overtime_roster.window import main as app_main
import jobwait


class Usage:
    def __init__(self, free):
        self.free = free
        self.total = free
        self.used = 0


def test_missing_data_folder_is_named_not_eboot(tmp_path, monkeypatch):
    monkeypatch.setattr(procs, 'processes', lambda: [])
    monkeypatch.setattr(patch_ctl, 'program_path', lambda pid: '')
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(100 << 30))
    bad = tmp_path / 'NHL24-PC-v1.0.2'
    (bad / 'game').mkdir(parents=True)
    (bad / 'nhl24.exe').write_bytes(b'MZ')
    (bad / 'game' / 'eboot.bin').write_bytes(b'x')
    monkeypatch.setenv('OT24_HILALS_ROOT', str(bad))
    monkeypatch.setenv('OT24_HAJDEO_ROOT', str(tmp_path / 'none-hajdeo'))
    monkeypatch.setenv('OT24_VRAM_ROOT', str(tmp_path / 'none-vram'))
    host, ctl, api = app_main.build(reopen=False)
    jobwait.settle(ctl)
    f = mods_engine.game_facts(str(bad))
    assert f['shape_ok'] is False
    assert 'game\\Data' in f['problem'] and 'eboot.bin' not in f['problem']
    s = ctl.host.sources['mods']()
    assert 'game\\Data' in s['game']['problem'] and 'eboot.bin' not in s['game']['problem']
    g = mods_engine.gate(str(bad), f)
    assert 'game\\Data' in g['message'] and 'eboot.bin' not in g['message']
