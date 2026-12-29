"""Changing a Franchise copy from the app: staging, Save as a copy, refusals. Made-up saves only."""
import json
import os
import pathlib
import struct
import types

import pytest

import jobwait
from nhl24_core import codec, franchise, slots
from nhl24_core.errors import SaveError
from overtime_roster.app import paths, procs
from overtime_roster.window import main as app_main
from tests.core24 import test_franchise as tf
from tests.test_franchise_tab import App, PLAYERS, make_save, tree

ROOT = pathlib.Path(__file__).resolve().parents[1]
WEB = ROOT / 'overtime_roster' / 'web'


def make_sfo(slot, title=None):
    return tf.make_sfo(slot, title)


def sfo_texts(raw):
    magic, _ver, keys, data, count = struct.unpack_from('<4sIIII', raw)
    assert magic == b'\0PSF'
    out = {}
    for i in range(count):
        ko, _fmt, _used, room, do = struct.unpack_from('<HHIII', raw, 20 + 16 * i)
        key = raw[keys + ko:raw.index(b'\0', keys + ko)].decode('ascii')
        out[key] = raw[data + do:data + do + room].split(b'\0')[0].decode('utf-8')
    return out


def add_extras(folder, slot, title=None):
    (folder / 'sce_sys').mkdir(exist_ok=True)
    (folder / 'sce_sys' / 'param.sfo').write_bytes(make_sfo(slot, title))
    (folder / 'sce_sys' / 'icon0.png').write_bytes(b'fake-png')


@pytest.fixture
def app(two_builds, monkeypatch):
    monkeypatch.setattr(procs, 'game_running', lambda: False)
    monkeypatch.setattr(slots, 'game_running', lambda: False)
    savedata = two_builds[0] / 'user' / 'home' / '1000' / 'savedata' / 'CUSA37933'
    build = types.SimpleNamespace(id='hilals', name='Hilals', label='Hilals', root=str(two_builds[0]),
                                  save_dir=str(savedata))
    a = App(build)
    yield a
    a.close()


def cache_copies():
    root = pathlib.Path(paths.app_dir(paths.CACHE, 'franchise'))
    return [p.name for p in root.iterdir()] if root.exists() else []


def test_change_stage_save_copy_names_new_slot_and_opens_changed_values(app):
    folder = make_save(app.save_dir / 'BeAGM7', slot='BeAGM7')
    add_extras(folder, 'BeAGM7')
    original_before = tree(folder)
    app.open_newest()
    assert app.view()['changes'] == [] and app.view()['saved_slot'] == ''

    no = app.api.franchise_save_copy()
    assert no['refused'] == 'Change a player first.' and app.view()['problem'] == no['refused']
    assert app.ctl.status['tone'] == 'bad'
    assert sorted(p.name for p in app.save_dir.iterdir()) == ['BeAGM7']

    got = app.api.franchise_change(0, 4, 4_000_000, 2)
    assert got['ok']
    view = app.view()
    assert len(view['changes']) == 1
    c = view['changes'][0]
    assert c['index'] == 0 and c['name'] == 'Alpha One'
    assert c['old'] == {'years': 3, 'amount': 775_000, 'rights': 6}
    assert c['new'] == {'years': 4, 'amount': 4_000_000, 'rights': 2}
    assert c['fields'] == ['years', 'amount', 'rights']
    assert tree(folder) == original_before
    assert sorted(p.name for p in app.save_dir.iterdir()) == ['BeAGM7']
    app.api.franchise_drop_change(0)
    assert app.view()['changes'] == []
    app.api.franchise_change(0, 4, 4_000_000, 2)
    assert len(app.view()['changes']) == 1

    before_cache = set(cache_copies())
    assert app.api.franchise_save_copy() == {'ok': True}
    app.settle()
    view = app.view()
    assert view['changes'] == [] and view['saved_slot'] == 'BeAGM0'
    assert not view['problem'] and view['saved_slot'] == 'BeAGM0'
    assert app.ctl.status['text'] == 'Saved as BeAGM0.' and app.ctl.status['tone'] == 'good'
    assert sorted(p.name for p in app.save_dir.iterdir()) == ['BeAGM0', 'BeAGM7']
    assert tree(folder) == original_before                   # the source Franchise was never written
    assert set(cache_copies()) - before_cache == set()       # staging folder was removed
    new = app.save_dir / 'BeAGM0'
    assert (new / 'NAME').read_bytes() == b'BeAGM0'
    assert (new / 'sce_sys' / 'icon0.png').read_bytes() == b'fake-png'
    assert b'BeAGM0\0' in (new / 'sce_sys' / 'param.sfo').read_bytes()
    assert b'BeAGM7\0' in (folder / 'sce_sys' / 'param.sfo').read_bytes()
    copy = franchise.open_folder(new)
    alpha = next(p for p in copy.players if p.last_name == 'One')
    assert alpha.contract_years.value == 4 and alpha.contract_amount.value == 4_000_000
    assert alpha.rights.value.number == 2
    assert [p.last_name for p in copy.players] == [p.last_name for p in franchise.open_folder(folder).players]

    app.api.franchise_open('BeAGM0')
    app.settle()
    app.api.franchise_search('alpha')
    row = app.rows()[0]
    assert row['years']['value'] == 4 and row['amount']['value'] == 4_000_000
    assert row['rights']['name'] == 'Fake Club 1'


@pytest.mark.parametrize('source_slot,is_backup,current_id,source_title', [
    ('BeAGM2', False, -1, 'Franchise Mode 3'),
    ('BeAGM15', True, 6, '(Franchise Mode 7 Backup) Franchise Mode 16'),
])
def test_copy_from_own_or_backup_has_all_five_own_values(app, source_slot, is_backup, current_id, source_title):
    metadata = tf.make_metadata(20240115, is_backup=is_backup, current_save_id=current_id, pretty=True)
    file_info = tf.make_file_info(is_backup, pretty=True)
    folder = make_save(app.save_dir / source_slot, slot=source_slot, metadata=metadata, file_info=file_info)
    add_extras(folder, source_slot, source_title)
    before = tree(folder)
    app.api.franchise_view('franchise')
    app.settle()
    assert app.view()['slot'] == source_slot
    assert app.api.franchise_change(0, 4, 4_000_000, 2)['ok']
    assert app.api.franchise_save_copy() == {'ok': True}
    app.settle()
    new = app.save_dir / 'BeAGM0'
    assert app.view()['saved_slot'] == 'BeAGM0' and tree(folder) == before

    entries = codec.parse((new / 'INDEX').read_bytes(), (new / 'DATA').read_bytes())
    names = [e.name for e in entries]
    assert 'BeAGM0' in names and source_slot not in names
    info = next(e.payload for e in entries if e.name == '__SaveLoadFileInfo')
    meta = next(e.payload for e in entries if e.name == '__SaveLoadMetaData')
    assert info == b'{\n"IsBackup":false\n}'
    expected_meta = metadata.decode().replace(f'"CurrentSaveId":{current_id}', '"CurrentSaveId":-1') \
        .replace(f'"IsBackup":{"true" if is_backup else "false"}', '"IsBackup":false')
    assert meta.decode() == expected_meta
    values = json.loads(meta.decode())
    assert list(values) == ['TeamFullName', 'PlayerLastName', 'CurrentSaveId', 'IsBackup', 'SeasonYear', 'UserName']
    assert values['CurrentSaveId'] == -1 and values['IsBackup'] is False
    texts = sfo_texts((new / 'sce_sys' / 'param.sfo').read_bytes())
    assert texts['MAINTITLE'] == 'Franchise Mode 1' and texts['SAVEDATA_DIRECTORY'] == 'BeAGM0'
    assert (new / 'NAME').read_bytes() == b'BeAGM0'
    copy = franchise.open_folder(new)
    assert copy.slot == 'BeAGM0'
    assert next(p for p in copy.players if p.last_name == 'One').contract_years.value == 4


def test_copy_refuses_when_source_was_played_since_it_was_opened(app):
    folder = make_save(app.save_dir / 'BeAGM7', slot='BeAGM7')
    add_extras(folder, 'BeAGM7')
    app.open_newest()
    assert app.api.franchise_change(0, 4, 4_000_000, 2)['ok']
    make_save(folder, slot='BeAGM7', players=[dict(PLAYERS[0], first='Newer')], rows=[(0, 0)])
    add_extras(folder, 'BeAGM7')
    changed = tree(folder)
    refused = app.api.franchise_save_copy()
    message = 'This Franchise was played since you opened it. Open it again first.'
    assert refused == {'refused': message}
    view = app.view()
    assert view['problem'] == message and len(view['changes']) == 1 and view['saved_slot'] == ''
    assert app.ctl.status['tone'] == 'bad'
    assert tree(folder) == changed
    assert sorted(p.name for p in app.save_dir.iterdir()) == ['BeAGM7']


def test_refusals_keep_changes_and_write_nothing(app, monkeypatch):
    folder = make_save(app.save_dir / 'BeAGM7', slot='BeAGM7')
    add_extras(folder, 'BeAGM7')
    original_before = tree(folder)
    app.open_newest()

    bad = app.api.franchise_change(0, 4, 1234, 5)
    assert bad['refused'] and app.view()['changes'] == []
    assert app.view()['problem'].endswith('.') and app.view()['problem'].count('.') == 1
    assert app.ctl.status['tone'] == 'bad'
    assert tree(folder) == original_before

    bad = app.api.franchise_change(0, 4, 4_000_000, 33)
    assert bad['refused'] and app.view()['changes'] == []

    assert app.api.franchise_change(0, 4, 4_000_000, 5)['ok']
    monkeypatch.setattr(slots, 'game_running', lambda: True)
    refused = app.api.franchise_save_copy()
    assert refused['refused'] and 'running' in app.view()['problem'].lower()
    assert len(app.view()['changes']) == 1
    assert sorted(p.name for p in app.save_dir.iterdir()) == ['BeAGM7']
    monkeypatch.setattr(slots, 'game_running', lambda: False)

    # Fill every Franchise place: no free place and nothing written.
    for i in range(slots.FRANCHISE_SLOTS):
        (app.save_dir / f'BeAGM{i}').mkdir(exist_ok=True)
    refused = app.api.franchise_save_copy()
    assert refused['refused'] and 'slot' in app.view()['problem'].lower()
    assert app.ctl.status['tone'] == 'bad'
    assert len(app.view()['changes']) == 1
    assert tree(folder) == original_before
    assert not list(app.save_dir.glob('.overtime-*'))


def test_refuses_player_whose_record_is_not_understood(app):
    folder = make_save(app.save_dir / 'BeAGM7', slot='BeAGM7', players=[dict(PLAYERS[0], id=-1)], rows=[(0, 5)])
    add_extras(folder, 'BeAGM7')
    before = tree(folder)
    app.open_newest()
    refused = app.api.franchise_change(0, 4, 4_000_000, 2)
    assert refused['refused'] and 'not fully understood' in app.view()['problem'].lower()
    assert app.view()['changes'] == [] and tree(folder) == before


def test_failed_write_keeps_original_and_changes(app, monkeypatch):
    folder = make_save(app.save_dir / 'BeAGM7', slot='BeAGM7')
    add_extras(folder, 'BeAGM7')
    before = tree(folder)
    app.open_newest()
    assert app.api.franchise_change(0, 4, 4_000_000, 5)['ok']
    before_cache = set(cache_copies())

    def broken(*args, **kwargs):
        raise SaveError('The disk is full, so nothing was saved.')

    monkeypatch.setattr(slots, 'put_franchise_copy', broken)
    assert app.api.franchise_save_copy() == {'ok': True}
    app.settle()
    view = app.view()
    assert view['problem'] == 'The disk is full, so nothing was saved.'
    assert view['changes'] and len(view['changes']) == 1
    assert view['saved_slot'] == ''
    assert app.ctl.status['tone'] == 'bad'
    assert tree(folder) == before
    assert sorted(p.name for p in app.save_dir.iterdir()) == ['BeAGM7']
    assert set(cache_copies()) - before_cache == set()


def test_page_shows_change_and_first_time_sentence():
    js = (WEB / 'js' / 'tabs' / 'roster-franchise.js').read_text(encoding='utf-8')
    css = (WEB / 'css' / 'tabs' / 'roster.css').read_text(encoding='utf-8')
    assert 'This is new. Your own Franchise stays as it is.' in js
    for call_name in ('franchise_change', 'franchise_drop_change', 'franchise_save_copy'):
        assert call_name in js
    assert 'Save as a copy' in js and 'Change' in js
    assert 'hint="0 to 8"' in js and '0 to 255' not in js
    assert '.fr-change' in css


def test_staged_changes_are_unsaved_work_and_asked_about(app):
    make_save(app.save_dir / 'BeAGM3', slot='BeAGM3', players=[dict(PLAYERS[0], first='Older')], rows=[(0, 5)])
    make_save(app.save_dir / 'BeAGM7', slot='BeAGM7')
    stamp_behind = 1_700_000_000
    for name in ('DATA', 'INDEX'):
        os.utime(app.save_dir / 'BeAGM3' / name, (stamp_behind, stamp_behind))
        os.utime(app.save_dir / 'BeAGM7' / name, (stamp_behind + 100, stamp_behind + 100))
    app.open_newest()
    assert app.view()['slot'] == 'BeAGM7'
    part = app.ctl.parts['franchise']
    assert part.drafts() == ''
    assert app.api.franchise_change(0, 4, 4_000_000, 5)['ok']
    assert part.drafts() == '1 Franchise change not saved yet.'
    assert app_main.unsaved_edits(app.ctl) == 1

    # Closing the window asks before dropping staged changes.
    closing = app_main.closing_guard(app.ctl, lambda: None)
    assert closing() is False
    q = app.ctl.shell.question()
    assert q and q['title'] == 'Your changes are not applied'
    assert '1 Franchise change not saved yet.' in q['lines']
    assert app.view()['slot'] == 'BeAGM7' and len(app.view()['changes']) == 1
    app.api.answer(q['id'], 'cancel')
    assert app.ctl.shell.question() is None

    # Switching build asks too and keeps the changes when told to go back.
    other = next(b.id for b in app.ctl.builds.all() if b.id != app.ctl.builds.current.id)
    asked = app.api.setup_build(other)
    q = app.ctl.shell.question()
    assert asked == {'asked': q['id']}
    assert '1 Franchise change not saved yet.' in q['lines']
    app.api.answer(q['id'], 'cancel')
    assert app.ctl.shell.question() is None
    assert app.view()['slot'] == 'BeAGM7' and len(app.view()['changes']) == 1

    # Picking another Franchise save asks before replacing the staged changes.
    asked = app.api.franchise_open('BeAGM3')
    q = app.ctl.shell.question()
    assert asked == {'asked': q['id']} and q['title'] == 'Your changes are not applied'
    assert '1 Franchise change not saved yet.' in q['lines']
    assert app.view()['slot'] == 'BeAGM7' and len(app.view()['changes']) == 1
    app.api.answer(q['id'], 'cancel')
    assert app.view()['slot'] == 'BeAGM7' and len(app.view()['changes']) == 1
    asked = app.api.franchise_open('BeAGM3')
    q = app.ctl.shell.question()
    app.api.answer(q['id'], 'lose')
    app.settle()
    assert app.view()['slot'] == 'BeAGM3' and app.view()['changes'] == []


def test_stale_view_and_copy_folders_are_cleaned_on_open_and_close(app):
    root = pathlib.Path(paths.app_dir(paths.CACHE, 'franchise'))
    stale_view = root / 'view-stale'
    stale_copy = root / 'copy-stale'
    for folder in (stale_view, stale_copy):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / 'DATA').write_bytes(b'stale')
    other = root / 'keep-me.txt'
    other.write_text('keep', encoding='utf-8')
    make_save(app.save_dir / 'BeAGM7', slot='BeAGM7')
    app.open_newest()
    assert not stale_view.exists() and not stale_copy.exists() and other.read_text(encoding='utf-8') == 'keep'
    current = [p.name for p in root.iterdir() if p.name.startswith('view-')]
    assert len(current) == 1
    # A folder left by a killed save-copy job is cleaned too (not the live view while the app runs).
    stale_during = root / 'copy-left'
    stale_during.mkdir()
    app.close()
    assert not any(p.name.startswith(('view-', 'copy-')) for p in root.iterdir())
    assert other.read_text(encoding='utf-8') == 'keep'
