"""Keep mine for a package's tuner values when Gameplay is locked or is all the package has. Made-up files only."""
import pathlib
import shutil

import pytest

import fake_mods
import jobwait
from test_tuner import program
from overtime_roster.app import builds, patch_ctl, paths, procs, tuner, tuner_scan
from overtime_roster.window import main as app_main

XML = (b'<NHL24KIT><Metadata Name="Tuning: gSkateSpeedNarrow = 9" AppVer="01.60" '
       b'isEnabled="true"/></NHL24KIT>')
BIN = {'path': 'game\\Data\\Gen4b\\a.bin', 'action': 'patch',
       'stock_bytes': b'0123456789' * 20,
       'mod_bytes': b'0123456789' + b'XXXX' + b'23456789' * 19 + b'TAIL'}
TUNER = {'path': 'user\\patches\\nhl24.xml', 'action': 'put', 'mod_bytes': XML}


class Usage:
    def __init__(self, free):
        self.free = free
        self.total = free
        self.used = 0


def setup(tmp_path, monkeypatch, files):
    monkeypatch.setattr(procs, 'processes', lambda: [])
    monkeypatch.setattr(procs, 'game_running', lambda: False)
    monkeypatch.setattr(patch_ctl, 'program_path', lambda pid: '')
    monkeypatch.setattr(builds, '_file_version', lambda path: '1.1.3')
    monkeypatch.setattr(tuner, 'FEWEST', 1)
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(100 * (1 << 30)))
    root = tmp_path / 'NHL24-PC-v1.0.2'
    fake_mods.make_game(root, update='01.60')
    (root / 'nhl24.exe').write_bytes(b'MZ')
    (root / 'bbport_dlss.dll').write_bytes(b'MZ')
    (root / builds.TALL_NATIVE).write_text('x')
    (root / 'game-UPDATE' / 'eboot.bin').write_bytes(program())
    (root / 'user').mkdir(exist_ok=True)
    monkeypatch.setenv('OT24_HILALS_ROOT', str(tmp_path / 'no-hilals'))
    monkeypatch.setenv('OT24_HAJDEO_ROOT', str(tmp_path / 'no-hajdeo'))
    monkeypatch.setenv('OT24_VRAM_ROOT', str(root))
    p = pathlib.Path(fake_mods.make_slim(tmp_path / 'm.cimspkg', files, (), streams_of=64))
    fake_mods.set_stock(root, p)
    host, ctl, api = app_main.build(reopen=False)
    jobwait.settle(ctl)
    return root, p, host, ctl, api


def xml_of(root):
    return root / 'user' / 'patches' / tuner.FILE


def catalog(root):
    place = tuner.locate(builds.Build(id=builds.VRAM, label='', root=str(root), exe='', version='1.1.3',
                                      version_from='exe', user_dir=str(root / 'user'), config='',
                                      save_dir='', eboot=str(root / 'game' / 'eboot.bin')))
    return tuner.read(place)[0]


def applied(root):
    if not xml_of(root).is_file():
        return {}
    return tuner_scan.applied(catalog(root), xml_of(root).read_text(encoding='utf-8'))


def tune(root, ctl, api, value):
    api.suite_tuner_open()
    jobwait.settle(ctl)
    reply = api.suite_tuner_set('gSkateSpeedNarrow', value)
    assert not (isinstance(reply, dict) and reply.get('error')), reply
    reply = api.suite_tuner_apply()
    assert not (isinstance(reply, dict) and reply.get('error')), reply
    jobwait.settle(ctl)
    assert applied(root) == {'gSkateSpeedNarrow': float(value)}


def scan_and_choose(root, p, ctl, api, tick):
    reply = api.mods_import(str(p))
    assert not (isinstance(reply, dict) and reply.get('error')), reply
    jobwait.settle(ctl)
    reply = api.mods_check()
    assert not (isinstance(reply, dict) and reply.get('error')), reply
    jobwait.settle(ctl)
    reply = api.mods_scan()
    assert not (isinstance(reply, dict) and reply.get('error')), reply
    jobwait.settle(ctl)
    part = ctl.parts['mods']
    scan = part._scan()
    assert scan is not None
    part._ticked[scan['package']] = set(tick)
    return part, scan


def test_keep_mine_leaves_the_players_tuning_in_the_build_when_gameplay_is_locked(tmp_path, monkeypatch):
    root, p, host, ctl, api = setup(tmp_path, monkeypatch, [BIN, TUNER])
    tune(root, ctl, api, 3)
    part, scan = scan_and_choose(root, p, ctl, api, ['gameplay'])
    why = 'the package removes or replaces whole game files, so it can only be installed whole'
    scan['types'] = [dict(t, locked=why) for t in scan['types']]
    part._scan = lambda: scan
    part._chosen = lambda: {t['id'] for t in scan['types']}
    reply = api.mods_apply({'tuner': 'keep'})
    assert 'asked' in reply, reply
    assert api.answer(reply['asked'], 'install') == {'ok': True}
    jobwait.settle(ctl)
    assert applied(root) == {'gSkateSpeedNarrow': 3.0}, (applied(root), ctl.status)
    assert b'gSkateSpeedNarrow = 9' not in xml_of(root).read_bytes()
    mod_xml = root / 'user' / 'patches' / 'nhl24.xml'
    assert not mod_xml.exists() or b'gSkateSpeedNarrow = 9' not in mod_xml.read_bytes()
    assert (root / 'game' / 'Data' / 'Gen4b' / 'a.bin').read_bytes() == BIN['mod_bytes']
    assert host.sources['mods']()['item']['status'] == 'installed'


def test_keep_mine_when_gameplay_is_the_only_type_says_so_and_unticks_it(tmp_path, monkeypatch):
    root, p, host, ctl, api = setup(tmp_path, monkeypatch, [TUNER])
    tune(root, ctl, api, 3)
    part, scan = scan_and_choose(root, p, ctl, api, ['gameplay'])
    reply = api.mods_apply({'tuner': 'keep'})
    assert 'error' in reply, reply
    assert 'Tick at least one type' not in reply['error'], reply
    assert 'kept' in reply['error'] or 'Nothing to install' in reply['error'], reply
    s = host.sources['mods']()
    assert all(not t['on'] for t in s['scan']['types']), s['scan']['types']
    assert applied(root) == {'gSkateSpeedNarrow': 3.0}
