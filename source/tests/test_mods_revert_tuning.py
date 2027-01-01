"""Revert's "put my tuning back" offer: it belongs to the install, remembers no tuning before, keeps what it overwrites,
says when the player changed tuning after the install, works after a restart and for the build the values went into."""
import json
import os
import pathlib
import shutil

import pytest

import fake_mods
import jobwait
from test_tuner import program
from overtime_roster.app import builds, patch_ctl, paths, procs, tuner, tuner_scan
from overtime_roster.window import main as app_main

GI = 1 << 30
TUNER_XML = (b'<NHL24KIT><Metadata Name="Tuning: gSkateSpeedNarrow = 9" AppVer="01.60" '
             b'isEnabled="true"/></NHL24KIT>')
MOD_FILE = {'path': 'game\\Data\\Gen4b\\a.bin', 'action': 'patch',
            'stock_bytes': b'0123456789' * 20,
            'mod_bytes': b'0123456789' + b'XXXX' + b'23456789' * 19 + b'TAIL'}
FILES_WITH_TUNER = [MOD_FILE, {'path': 'user\\patches\\nhl24.xml', 'action': 'put', 'mod_bytes': TUNER_XML}]
FILES_NO_TUNER = [MOD_FILE]


class Usage:
    def __init__(self, free):
        self.free = free
        self.total = free
        self.used = 0


def make_game(tmp_path, name='NHL24-PC-v1.0.2'):
    root = tmp_path / name
    fake_mods.make_game(root, update='01.60')
    (root / 'nhl24.exe').write_bytes(b'MZ')
    (root / 'bbport_dlss.dll').write_bytes(b'MZ')
    (root / builds.TALL_NATIVE).write_text('x')
    (root / 'game-UPDATE' / 'eboot.bin').write_bytes(program())
    (root / 'user').mkdir(exist_ok=True)
    return root


def setup(tmp_path, monkeypatch, files, package_name='m.cimspkg', extra_build=False):
    monkeypatch.setattr(procs, 'processes', lambda: [])
    monkeypatch.setattr(procs, 'game_running', lambda: False)
    monkeypatch.setattr(patch_ctl, 'program_path', lambda pid: '')
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(100 * GI))
    monkeypatch.setattr(builds, '_file_version', lambda path: '1.1.3')
    monkeypatch.setattr(tuner, 'FEWEST', 1)
    root = make_game(tmp_path)
    monkeypatch.setenv('OT24_VRAM_ROOT', str(root))
    monkeypatch.setenv('OT24_HILALS_ROOT', str(tmp_path / 'none-hilals'))
    monkeypatch.setenv('OT24_HAJDEO_ROOT', str(tmp_path / 'none-hajdeo'))
    if extra_build:
        other = make_game(tmp_path, 'hilals')
        monkeypatch.setenv('OT24_HILALS_ROOT', str(other))
    p = pathlib.Path(fake_mods.make_slim(tmp_path / package_name, files, (), streams_of=64))
    fake_mods.set_stock(root, p)
    host, ctl, api = app_main.build(reopen=False)
    jobwait.settle(ctl)
    return root, p, ctl, api


def reopen(monkeypatch, tmp_path):
    host, ctl, api = app_main.build(reopen=False)
    jobwait.settle(ctl)
    return ctl, api


def rebuild(root, p, ctl, api):
    r = api.mods_import(str(p))
    assert not (isinstance(r, dict) and r.get('error')), r
    jobwait.settle(ctl)
    r = api.mods_check()
    assert not (isinstance(r, dict) and r.get('error')), r
    jobwait.settle(ctl)
    r = api.mods_scan()
    assert not (isinstance(r, dict) and r.get('error')), r
    jobwait.settle(ctl)
    api.mods_choose('other', True)
    s = ctl.host.sources['mods']()
    assert s['package']['path'] == str(p), (s['package'], s['game']['problem'])
    assert s['can']['apply'], (s['game']['problem'], s['item'])


def install(ctl, api, p, choices=None):
    rebuild(None, p, ctl, api)
    r = api.mods_apply(choices or {})
    assert 'asked' in r, r
    r = api.answer(ctl.shell.asking['id'], 'install')
    assert not (isinstance(r, dict) and r.get('error')), r
    jobwait.settle(ctl)
    s = ctl.host.sources['mods']()
    assert s['item']['status'] == 'installed', s['item']


def revert_ask(ctl, api):
    r = api.mods_revert()
    assert 'asked' in r, r
    return ctl.shell.asking


def labels(q):
    return [b['label'] if isinstance(b, dict) else b[0] for b in q['buttons']]


def words(q):
    out = []
    for line in q.get('lines') or []:
        out.append(line if isinstance(line, str) else str(line))
    return ' '.join(out)


def revert_do(ctl, api, answer='revert'):
    q = revert_ask(ctl, api)
    r = api.answer(q['id'], answer)
    assert not (isinstance(r, dict) and r.get('error')), r
    jobwait.settle(ctl)
    return q


def xml_of(root):
    return root / 'user' / 'patches' / tuner.FILE


def values_in_build(root):
    if not xml_of(root).is_file():
        return {}
    return json.loads(json.dumps(tuner_scan.applied(_catalog(root), xml_of(root).read_text(encoding='utf-8'))))


def _catalog(root):
    import test_tuner as T
    # the catalog of the made-up update eboot
    from overtime_roster.app import builds as B
    place = tuner.locate(B.Build(id=B.VRAM, label='', root=str(root), exe='', version='1.1.3', version_from='exe',
                                user_dir=str(root / 'user'), config='', save_dir='', eboot=str(root / 'game' / 'eboot.bin')))
    return tuner.read(place)[0]


def tune(ctl, api, value):
    api.suite_tuner_open()
    jobwait.settle(ctl)
    r = api.suite_tuner_set('gSkateSpeedNarrow', value)
    assert not (isinstance(r, dict) and r.get('error')), r
    r = api.suite_tuner_apply()
    assert not (isinstance(r, dict) and r.get('error')), r
    jobwait.settle(ctl)
    assert values_in_build(pathlib.Path(ctl.builds.current.root)) == {'gSkateSpeedNarrow': float(value)}


def before_record_for(ctl):
    folder = pathlib.Path(paths.app_path('tuner'))
    found = list(folder.glob('*-before-mod.meta.json')) if folder.is_dir() else []
    return found


def test_no_tuning_before_is_remembered_and_put_back_takes_mod_values_out(tmp_path, monkeypatch):
    root, p, ctl, api = setup(tmp_path, monkeypatch, FILES_WITH_TUNER)
    install(ctl, api, p, {'tuner': 'mod'})
    assert values_in_build(root) == {'gSkateSpeedNarrow': 9.0}
    q = revert_ask(ctl, api)
    assert 'Revert and put my tuning back' in labels(q)
    text = words(q)
    assert 'no tuning' in text.lower()
    revert_do(ctl, api, 'revert_tuning')
    assert values_in_build(root) == {}
    assert not [x for x in before_record_for(ctl) if 'before-mod' in x.name]
    assert ctl.host.sources['mods']()['item']['status'] == 'stock'
    # once used, no offer remains
    r = api.mods_revert()
    if isinstance(r, dict) and 'asked' in r:
        q2 = ctl.shell.asking
        assert 'Revert and put my tuning back' not in labels(q2)
        api.answer(q2['id'], 'cancel')
        jobwait.settle(ctl)
    assert not [x for x in pathlib.Path(paths.app_path('tuner')).glob('*-before-mod*')]


def test_offer_belongs_to_the_install_and_a_no_tuner_mod_never_offers(tmp_path, monkeypatch):
    root, p, ctl, api = setup(tmp_path, monkeypatch, FILES_WITH_TUNER)
    install(ctl, api, p, {'tuner': 'mod'})
    # plain Revert leaves the mod's tuner values in the build; its old before-mod file must not travel to the next mod
    revert_do(ctl, api, 'revert')
    assert values_in_build(root) == {'gSkateSpeedNarrow': 9.0}
    p2 = pathlib.Path(fake_mods.make_slim(tmp_path / 'plain.cimspkg', FILES_NO_TUNER, (), streams_of=64))
    fake_mods.set_stock(root, p2)
    install(ctl, api, p2, {})
    q = revert_ask(ctl, api)
    assert 'Revert and put my tuning back' not in labels(q)
    assert 'tuner values stay' not in words(q)


def test_player_who_kept_own_tuning_is_never_offered_to_put_it_back(tmp_path, monkeypatch):
    root, p, ctl, api = setup(tmp_path, monkeypatch, FILES_WITH_TUNER)
    tune(ctl, api, 3)
    install(ctl, api, p, {'tuner': 'keep'})
    assert values_in_build(root) == {'gSkateSpeedNarrow': 3.0}
    q = revert_ask(ctl, api)
    assert 'Revert and put my tuning back' not in labels(q)


def test_tuning_in_the_build_is_kept_before_put_back_and_the_message_names_it(tmp_path, monkeypatch):
    root, p, ctl, api = setup(tmp_path, monkeypatch, FILES_WITH_TUNER)
    tune(ctl, api, 3)
    install(ctl, api, p, {'tuner': 'mod'})
    assert values_in_build(root) == {'gSkateSpeedNarrow': 9.0}
    q = revert_ask(ctl, api)
    before = list((pathlib.Path(paths.app_path('tuner'))).glob('*-before-mod.json'))
    assert len(before) == 1 and str(before[0]) in words(q)
    revert_do(ctl, api, 'revert_tuning')
    assert values_in_build(root) == {'gSkateSpeedNarrow': 3.0}
    kept = list((pathlib.Path(paths.app_path('tuner'))).glob('*-before-put-back-*.json'))
    assert len(kept) == 1
    assert json.loads(kept[0].read_text(encoding='utf-8'))['values'] == {'gSkateSpeedNarrow': 9.0}
    assert str(kept[0]) in ctl.status['text']


def test_player_changed_tuning_after_install_and_is_told(tmp_path, monkeypatch):
    root, p, ctl, api = setup(tmp_path, monkeypatch, FILES_WITH_TUNER)
    tune(ctl, api, 3)
    install(ctl, api, p, {'tuner': 'mod'})
    tune(ctl, api, 7)
    q = revert_ask(ctl, api)
    assert 'changed the tuning' in words(q).lower()
    revert_do(ctl, api, 'revert_tuning')
    assert values_in_build(root) == {'gSkateSpeedNarrow': 3.0}


def test_offer_still_there_after_the_app_restarts(tmp_path, monkeypatch):
    root, p, ctl, api = setup(tmp_path, monkeypatch, FILES_WITH_TUNER)
    install(ctl, api, p, {'tuner': 'mod'})
    ctl2, api2 = reopen(monkeypatch, tmp_path)
    q = revert_ask(ctl2, api2)
    assert 'Revert and put my tuning back' in labels(q)
    r = api2.answer(q['id'], 'revert_tuning')
    assert not (isinstance(r, dict) and r.get('error')), r
    jobwait.settle(ctl2)
    assert values_in_build(root) == {}


def test_put_back_goes_to_the_build_the_values_went_into_even_if_another_is_chosen(tmp_path, monkeypatch):
    root, p, ctl, api = setup(tmp_path, monkeypatch, FILES_WITH_TUNER, extra_build=True)
    ctl.prefs['setup'] = {'game': str(root / 'game')}        # the game folder the mod is installed into
    install(ctl, api, p, {'tuner': 'mod'})
    assert values_in_build(root) == {'gSkateSpeedNarrow': 9.0}
    records = before_record_for(ctl)
    assert len(records) == 1
    before = records[0].with_name(records[0].name[:-len('.meta.json')] + '.json')
    assert before.is_file()
    ctl.builds.pick('hilals')
    other = pathlib.Path(ctl.builds.current.root)
    assert other != root
    revert_do(ctl, api, 'revert_tuning')
    assert values_in_build(root) == {}
    assert public_tuning_files(other) == []
    assert not before.exists() and not records[0].exists()


def public_tuning_files(root):
    folder = root / 'user' / 'patches'
    return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


def test_a_mod_without_tuner_values_says_nothing_about_an_earlier_mods_tuning(tmp_path, monkeypatch):
    root, p, ctl, api = setup(tmp_path, monkeypatch, FILES_WITH_TUNER)
    install(ctl, api, p, {'tuner': 'mod'})
    revert_do(ctl, api)                                     # the first mod goes, its offer was not used
    other = pathlib.Path(fake_mods.make_slim(tmp_path / 'other.cimspkg', FILES_NO_TUNER, (), streams_of=64))
    install(ctl, api, other)
    q = revert_do(ctl, api)
    assert 'tuner values' not in words(q) and labels(q) == ['Revert', 'Cancel']
    assert 'tuner values' not in ctl.status['text'], ctl.status['text']
