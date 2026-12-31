"""The Franchise view under Roster (app/franchise_ctl.py, web/js/tabs/roster-franchise.js), on made-up saves only."""
import csv
import json
import os
import pathlib
import re
import shutil
import struct
import threading
import time
import types

import pytest

import jobwait
from nhl24_core import franchise
from tests.core24 import test_franchise as tf
from overtime_roster.app import durable, paths, procs
from overtime_roster.window import main as app_main

ROOT = pathlib.Path(__file__).resolve().parents[1]
WEB = ROOT / 'overtime_roster' / 'web'

PLAYERS = [
    dict(first='Alpha', last='One', id=1001, born=(2002, 5, 10), overall=84, salary=155, years=3,
         pick=5, round=1, draft_club=5, draft_year=120, rights=5),
    dict(first='Beta', last='Two', id=1002, born=(2000, 1, 2), overall=77, salary=500, years=2,
         pick=40, round=2, draft_club=0, draft_year=119, rights=2),
    dict(first='Gamma', last='Three', id=1003, born=(2004, 12, 31), overall=62, salary=800, years=1,
         pick=12, round=1, draft_club=5, draft_year=122, rights=5),
    dict(first='Delta', last='Four', id=1004, born=(2003, 9, 15), overall=71, salary=700, years=2,
         pick=101, round=4, draft_club=5, draft_year=121, rights=5),
    dict(first='Echo', last='Five', id=1005, born=(2001, 4, 4), overall=68, salary=650, years=1,
         pick=0, round=0, draft_club=255, draft_year=124, rights=5),
    dict(first='Foxtrot', last='Six', id=1006, born=(2005, 8, 8), overall=55, salary=775, years=3,
         pick=20, round=1, draft_club=5, draft_year=123, rights=2),
    dict(first='Émile', last='Zed', id=1007, born=(1999, 7, 7), overall=80, salary=1000, years=4,
         pick=15, round=1, draft_club=0, draft_year=117, rights=0),
]


def make_db(rows):
    tables = {
        'ZZZZ': (4, 2, [struct.pack('<I', 7)], [('vfEq', 3, 0, 8), ('othr', 3, 8, 8)], 16, True),
        'CLUB': tf.make_club_table(),
        'ROWS': tf.make_roster_table(rows),
    }
    return tf.make_db(tables)


def make_save(folder, players=None, rows=None, slot='BeAGM7', metadata=None, **kw):
    players = PLAYERS if players is None else players
    rows = [(0, 5), (1, 0), (2, 5), (6, 0)] if rows is None else rows
    if metadata is None:
        metadata = tf.make_metadata(20240115)
    return tf.build_save(folder, slot=slot, db=make_db(rows), record_stream=tf.make_record_stream(players),
                         metadata=metadata, **kw)


def stamp(folder, when):
    for name in ('DATA', 'INDEX'):
        os.utime(pathlib.Path(folder) / name, (when, when))


def tree(folder):
    top = pathlib.Path(folder)
    return {str(p.relative_to(top)).replace('\\', '/'): p.read_bytes() for p in sorted(top.rglob('*')) if p.is_file()}


class App:
    def __init__(self, build):
        self.build = build
        self.save_dir = pathlib.Path(build.save_dir)
        self.host, self.ctl, self.api = app_main.build(reopen=False)

    def settle(self):
        jobwait.settle(self.ctl)

    def view(self, name='franchise'):
        return self.host.sources[name]()

    def open_newest(self):
        self.api.franchise_view('franchise')
        self.settle()
        return self.view()

    def rows(self):
        got = self.api.franchise_rows()
        return got['rows']

    def close(self):
        self.ctl.shutdown()


@pytest.fixture
def app(two_builds, monkeypatch):
    monkeypatch.setattr(procs, 'game_running', lambda: False)
    savedata = two_builds[0] / 'user' / 'home' / '1000' / 'savedata' / 'CUSA37933'
    build = types.SimpleNamespace(id='hilals', name='Hilals', label='Hilals', root=str(two_builds[0]),
                                  save_dir=str(savedata))
    a = App(build)
    yield a
    a.close()


def copies_under_cache():
    root = pathlib.Path(paths.app_dir(paths.CACHE, 'franchise'))
    return [p for p in root.iterdir() if p.is_dir()] if root.exists() else []


def test_one_press_opens_the_newest_franchise_from_a_copy(app):
    make_save(app.save_dir / 'BeAGM3', slot='BeAGM3', players=[dict(PLAYERS[1], first='Older')], rows=[(0, 0)])
    make_save(app.save_dir / 'BeAGM7', slot='BeAGM7')
    stamp(app.save_dir / 'BeAGM3', 1_700_000_000)
    stamp(app.save_dir / 'BeAGM7', 1_700_000_100)
    before = tree(app.save_dir)
    assert app.view()['view'] == 'roster' and not app.view()['loaded']

    view = app.open_newest()
    assert view['view'] == 'franchise' and view['loaded'] and view['slot'] == 'BeAGM7'
    assert [s['slot'] for s in view['saves']] == ['BeAGM7', 'BeAGM3']
    assert view['saves'][0]['label'].startswith('Franchise Mode 8 · Secret Club Name · ') and view['clubs'][0]['name'] == 'Fake Club 0'
    assert view['club'] == 1 and view['scope'] == 'club' and view['warning'] == ''
    assert str(app.save_dir) not in json.dumps(view) and 'OT24' not in json.dumps(view)
    assert tree(app.save_dir) == before                    # the save itself was not touched
    copied = copies_under_cache()
    assert len(copied) == 1 and str(app.save_dir) not in str(copied[0])
    assert (copied[0] / 'DATA').read_bytes() == (app.save_dir / 'BeAGM7' / 'DATA').read_bytes()

    app.api.franchise_open('BeAGM3')
    app.settle()
    assert app.view()['slot'] == 'BeAGM3' and len(copies_under_cache()) == 1
    app.ctl.shutdown()
    assert copies_under_cache() == []
    assert tree(app.save_dir) == before


def test_backups_stay_after_owns_and_unreadable_stays_in_list(app):
    make_save(app.save_dir / 'BeAGM3', slot='BeAGM3')
    make_save(app.save_dir / 'BeAGM7', slot='BeAGM7')
    make_save(app.save_dir / 'BeAGM2', slot='BeAGM2',
              metadata=tf.make_metadata(20240115, is_backup=True, current_save_id=6),
              file_info=tf.make_file_info(True))
    make_save(app.save_dir / 'BeAGM15', slot='BeAGM15',
              metadata=tf.make_metadata(20240115, is_backup=True, current_save_id=2),
              file_info=tf.make_file_info(True))
    make_save(app.save_dir / 'BeAGM4', slot='BeAGM4', corrupt_outer=True)
    make_save(app.save_dir / 'BeAGM1', slot='RosterCustom0')
    for name, when in (('BeAGM3', 1_700_000_100), ('BeAGM7', 1_700_000_200),
                       ('BeAGM2', 1_700_000_300), ('BeAGM15', 1_700_000_250),
                       ('BeAGM4', 1_700_000_400), ('BeAGM1', 1_700_000_350)):
        stamp(app.save_dir / name, when)
    view = app.open_newest()
    assert view['slot'] == 'BeAGM7'                       # newest own save, not the newer backup
    rows = view['saves']
    assert [r['slot'] for r in rows] == ['BeAGM7', 'BeAGM3', 'BeAGM2', 'BeAGM15', 'BeAGM4', 'BeAGM1']
    assert rows[0]['backup'] is False and rows[0]['label'].startswith('Franchise Mode 8 · Secret Club Name · ')
    assert rows[1]['label'].startswith('Franchise Mode 4 · Secret Club Name · ')
    assert rows[2]['backup'] is True and rows[2]['backup_of'] == 6
    assert rows[2]['label'].startswith('Backup of Franchise Mode 7')
    assert rows[3]['backup'] is True and rows[3]['backup_of'] == 2
    assert rows[3]['label'].startswith('Backup of Franchise Mode 3')
    assert rows[4]['problem'] and rows[4]['label'] == 'BeAGM4 · unreadable'
    assert rows[5]['problem'] and rows[5]['label'] == 'BeAGM1 · unreadable'
    assert all(r['problem'].endswith('.') and r['problem'].count('.') == 1 for r in rows if r['problem'])

    app.api.franchise_open('BeAGM2')                      # an older backup can still be opened
    app.settle()
    assert app.view()['slot'] == 'BeAGM2'
    refused = app.api.franchise_open('BeAGM4')
    assert refused['refused'] and 'damaged' in refused['refused'].lower()
    assert app.view()['slot'] == 'BeAGM2' and app.ctl.status['tone'] == 'bad'


def test_entering_franchise_during_a_job_opens_newest_when_it_ends(app):
    make_save(app.save_dir / 'BeAGM7', slot='BeAGM7')
    gate = threading.Event()

    def slow():
        gate.wait(10)
        return 'done'

    app.ctl.job('Opening the roster...', slow)
    assert app.ctl.busy
    app.api.franchise_view('franchise')
    mid = app.view()
    gate.set()
    app.settle()
    assert mid['view'] == 'franchise' and mid['saves'][0]['slot'] == 'BeAGM7'
    view = app.view()
    assert view['view'] == 'franchise' and view['loaded'] and view['slot'] == 'BeAGM7'
    assert not view['busy'] and view['problem'] == ''


def test_build_change_drops_the_franchise_view_and_copy(app):
    make_save(app.save_dir / 'BeAGM7', slot='BeAGM7')
    app.open_newest()
    assert app.view()['loaded'] and len(copies_under_cache()) == 1
    app.ctl.builds_changed()
    view = app.view()
    assert view['view'] == 'roster' and not view['loaded'] and view['slot'] is None and view['problem'] == ''
    assert copies_under_cache() == []
    app.api.franchise_view('franchise')
    app.settle()
    view = app.view()
    assert view['view'] == 'franchise' and view['loaded'] and view['slot'] == 'BeAGM7'


def test_club_prospects_rights_and_search_over_the_league(app):
    make_save(app.save_dir / 'BeAGM7', slot='BeAGM7')
    app.open_newest()
    # default club: the alphabetically first club that has current players
    assert app.view()['club'] == 1
    assert sorted(r['name'] for r in app.rows()) == ['Beta Two', 'Émile Zed']
    assert all(r['club']['name'] == 'Fake Club 0' for r in app.rows())

    app.api.franchise_pick_club(6)                         # Fake Club 5
    assert app.view()['club'] == 6
    assert sorted(r['name'] for r in app.rows()) == ['Alpha One', 'Gamma Three']
    app.api.franchise_search('', 'prospects')
    assert sorted(r['name'] for r in app.rows()) == ['Delta Four', 'Foxtrot Six']
    assert all(r['draft']['club'] == 'Fake Club 5' and r['draft']['how'] == 'sure' for r in app.rows())
    app.api.franchise_search('', 'rights')
    assert sorted(r['name'] for r in app.rows()) == ['Alpha One', 'Delta Four', 'Echo Five', 'Gamma Three']
    assert all(r['rights']['name'] == 'Fake Club 5' and r['rights']['how'] == 'likely' for r in app.rows())

    # search is over the whole league even while Fake Club 5 is picked
    app.api.franchise_search('  ALPHA  ')
    view = app.view()
    assert view['query'] == 'ALPHA' and view['scope'] == 'rights'
    got = app.api.franchise_rows()
    assert got['key'] == view['rows_key'] and len(got['rows']) == 1
    assert got['rows'][0]['name'] == 'Alpha One' and got['rows'][0]['club']['name'] == 'Fake Club 5'
    app.api.franchise_search('beta t')
    assert [r['name'] for r in app.rows()] == ['Beta Two']
    app.api.franchise_search('emile')                      # accent and case ignored
    assert [r['name'] for r in app.rows()] == ['Émile Zed']
    app.api.franchise_search('')
    assert app.view()['query'] == '' and sorted(r['name'] for r in app.rows()) == ['Alpha One', 'Delta Four', 'Echo Five', 'Gamma Three']
    app.api.franchise_pick_club(1)                         # Fake Club 0; scope stays rights
    assert sorted(r['name'] for r in app.rows()) == ['Émile Zed']
    app.api.franchise_search('', 'club')
    assert sorted(r['name'] for r in app.rows()) == ['Beta Two', 'Émile Zed']


def test_pick_club_clears_the_search_and_keeps_the_scope(app):
    make_save(app.save_dir / 'BeAGM7', slot='BeAGM7')
    app.open_newest()
    app.api.franchise_pick_club(6)
    app.api.franchise_search('beta')
    assert [r['name'] for r in app.rows()] == ['Beta Two']
    app.api.franchise_pick_club(1)
    assert app.view()['query'] == '' and app.view()['club'] == 1
    assert app.view()['scope'] == 'club'
    app.api.franchise_pick_club(999)                       # ignored, not an error
    assert app.view()['club'] == 1


def test_pick_club_moves_the_rail_and_an_unmatched_club_leaves_it_alone(app, monkeypatch):
    from fake_core import Fake
    Fake().install(monkeypatch)
    make_save(app.save_dir / 'BeAGM7', slot='BeAGM7')
    app.api.rosters_open('RosterCustom0')
    app.settle()
    assert app.ctl.team == 1
    app.api.franchise_view('franchise')
    app.settle()
    assert app.view()['loaded'] and app.view()['club'] == 1
    app.api.franchise_pick_club(2)                         # Fake Club 1 is Winnipeg in the made-up roster
    assert app.view()['club'] == 2 and app.ctl.team == 2
    rail = app.view('rail')
    assert [(r['id'], r['sel']) for r in rail['rows']] == [(1, False), (2, True)]
    app.api.rail_team(1)
    app.api.franchise_pick_club(2)
    assert app.ctl.team == 2 and app.view()['club'] == 2
    app.api.franchise_pick_club(6)                         # Fake Club 5 is not in the made-up roster
    assert app.view()['club'] == 6 and app.ctl.team == 2
    assert [(r['id'], r['sel']) for r in app.view('rail')['rows']] == [(1, False), (2, True)]


def test_money_certainty_and_club_names_come_from_facts(app):
    make_save(app.save_dir / 'BeAGM7', slot='BeAGM7')
    app.open_newest()
    app.api.franchise_pick_club(6)
    app.api.franchise_search('alpha')
    row = app.rows()[0]
    assert row['amount'] == {'value': 775000, 'how': 'likely'}
    assert row['overall'] == {'value': 84, 'how': 'likely'}
    assert row['years'] == {'value': 3, 'how': 'likely'}
    assert row['club'] == {'name': 'Fake Club 5', 'how': 'sure'}
    assert row['age'] == {'value': 21, 'how': 'sure'}
    assert row['rights'] == {'name': 'Fake Club 5', 'how': 'likely'}
    assert row['draft'] == {'year': 2020, 'round': 1, 'pick': 5, 'club': 'Fake Club 5', 'how': 'sure'}
    app.api.franchise_search('echo')
    row = app.rows()[0]
    assert row['club'] == {'name': None, 'how': 'unknown'} and row['draft']['how'] == 'unknown'
    assert row['rights'] == {'name': 'Fake Club 5', 'how': 'likely'}


def test_damaged_wrong_kind_missing_and_bad_slot_keep_the_old_view_with_one_sentence(app):
    assert app.open_newest()['problem']                     # no saves at all
    assert app.view()['problem'].endswith('.') and app.view()['problem'].count('.') == 1
    make_save(app.save_dir / 'BeAGM7', slot='BeAGM7')
    make_save(app.save_dir / 'BeAGM2', slot='BeAGM2', corrupt_outer=True)
    make_save(app.save_dir / 'BeAGM1', slot='RosterCustom0')
    stamp(app.save_dir / 'BeAGM7', 1_700_000_100)
    stamp(app.save_dir / 'BeAGM2', 1_700_000_200)
    stamp(app.save_dir / 'BeAGM1', 1_700_000_300)
    app.api.franchise_open('BeAGM7')
    app.settle()
    assert app.view()['slot'] == 'BeAGM7'
    for bad in ('BeAGM2', 'BeAGM1', 'BeAGM99'):
        app.api.franchise_open(bad)
        app.settle()
        view = app.view()
        assert view['slot'] == 'BeAGM7' and view['problem'] and view['problem'].endswith('.')
        assert view['problem'].count('.') == 1 and 'Alpha' not in view['problem']
        assert app.ctl.status['tone'] == 'bad'


def test_copy_failure_keeps_no_copy_and_says_one_sentence(app, monkeypatch):
    make_save(app.save_dir / 'BeAGM7', slot='BeAGM7')
    monkeypatch.setattr(shutil, 'copyfile', lambda *a: (_ for _ in ()).throw(PermissionError('in use')))
    app.api.franchise_view('franchise')
    app.settle()
    view = app.view()
    assert not view['loaded'] and 'could not be copied' in view['problem']
    assert view['problem'].endswith('.') and view['problem'].count('.') == 1
    assert copies_under_cache() == []


def test_game_running_says_the_view_may_be_old(app, monkeypatch):
    make_save(app.save_dir / 'BeAGM7', slot='BeAGM7')
    monkeypatch.setattr(procs, 'game_running', lambda: True)
    view = app.open_newest()
    assert view['warning'] == 'NHL 24 is running. This view may be old.'
    monkeypatch.setattr(procs, 'game_running', lambda: (_ for _ in ()).throw(OSError('no process list')))
    app.api.franchise_list()
    assert 'Windows did not say' in app.view()['warning'] and 'may be old' in app.view()['warning']
    monkeypatch.setattr(procs, 'game_running', lambda: False)
    app.api.franchise_list()
    assert app.view()['warning'] == ''


def test_export_csv_writes_every_player_and_refuses_bad_folders(app, tmp_path, monkeypatch):
    make_save(app.save_dir / 'BeAGM7', slot='BeAGM7')
    app.open_newest()
    before = tree(app.save_dir)
    out = tmp_path / 'out'
    out.mkdir()
    app.api.franchise_export(str(out))
    app.settle()
    made = sorted(out.glob('*.csv'))
    assert len(made) == 1 and made[0].name.startswith('Franchise BeAGM7 ')
    rows = list(csv.DictReader(made[0].open(encoding='utf-8')))
    assert list(rows[0]) == ['id', 'first', 'last', 'club', 'age', 'overall', 'contract_years',
                             'contract_amount', 'draft_year', 'draft_round', 'draft_pick', 'draft_club', 'rights']
    assert len(rows) == len(PLAYERS)
    by_name = {r['first'] + ' ' + r['last']: r for r in rows}
    assert by_name['Alpha One'] == {
        'id': '1001', 'first': 'Alpha', 'last': 'One', 'club': 'Fake Club 5', 'age': '21', 'overall': '84',
        'contract_years': '3', 'contract_amount': '775000', 'draft_year': '2020', 'draft_round': '1',
        'draft_pick': '5', 'draft_club': 'Fake Club 5', 'rights': 'Fake Club 5'}
    assert by_name['Émile Zed']['club'] == 'Fake Club 0' and by_name['Émile Zed']['first'] == 'Émile'
    assert by_name['Echo Five']['draft_year'] == '' and by_name['Echo Five']['club'] == ''
    assert app.ctl.status['text'].startswith(f'{len(PLAYERS)} players written to ') and str(out) not in app.ctl.status['text']
    app.api.franchise_export(str(out))
    app.settle()
    assert len(list(out.glob('*.csv'))) == 2 and any('(2).csv' in p.name for p in out.glob('*.csv'))
    assert tree(app.save_dir) == before

    got = app.api.franchise_export(str(app.save_dir))
    assert got['refused'] and tree(app.save_dir) == before
    assert app.api.franchise_export(str(tmp_path / 'nowhere'))['refused']
    monkeypatch.setattr(app.host, 'pick', lambda *a: None)
    assert app.api.franchise_export() == {'type': True}


def test_export_write_failure_leaves_no_temp_file(app, tmp_path, monkeypatch):
    make_save(app.save_dir / 'BeAGM7', slot='BeAGM7')
    app.open_newest()
    out = tmp_path / 'out'
    out.mkdir()
    monkeypatch.setattr(durable, 'replace', lambda *a: (_ for _ in ()).throw(OSError('disk full')))
    app.api.franchise_export(str(out))
    app.settle()
    assert list(out.iterdir()) == [] and app.ctl.status['tone'] == 'bad'


def test_page_files_and_static_expectations():
    main = (ROOT / 'overtime_roster' / 'window' / 'main.py').read_text(encoding='utf-8')
    assert 'roster-franchise' in main
    js = (WEB / 'js' / 'tabs' / 'roster-franchise.js').read_text(encoding='utf-8')
    assert 'echo' in js and 'franchise_search' in js and 'franchise_export' in js
    assert 'Info' in js and 'toFixed(3)' in js and '$' in js
    calls = set(re.findall(r"\bcall\('(\w+)'", js))
    assert calls <= {'franchise_list', 'franchise_open', 'franchise_pick_club', 'franchise_search', 'franchise_rows',
                     'franchise_export', 'franchise_change', 'franchise_drop_change', 'franchise_save_copy'}
    assert not re.search(r'later|coming soon|not yet|edit contract|save changes', js, re.I)
    assert re.search(r"\buseSlice\('franchise'\)", js)
    roster = (WEB / 'js' / 'tabs' / 'roster.js').read_text(encoding='utf-8')
    assert 'franchise_view' in roster and 'Franchise' in roster
    assert 'fr-mode' in (WEB / 'js' / 'main.js').read_text(encoding='utf-8')
