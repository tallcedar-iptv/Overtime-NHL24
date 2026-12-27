"""The Roster tab on a real NHL 24 save, through the page's own calls. Like test_real_save.py: OT24_TEST_SAVES names a folder with a
copied RosterCustom0, which is copied again; without it only the tests that need no roster run."""
import os
import shutil
import time

import pytest

import jobwait

import nhl24_core as core
from nhl24_core import players
from overtime_roster.app import roster_check, sheets_ctl, sheets_xlsx as xlsx
from overtime_roster.window import main as app_main

SAVES = os.environ.get('OT24_TEST_SAVES', '')
real = pytest.mark.skipif(not os.path.isfile(os.path.join(SAVES, 'RosterCustom0', 'DATA')), reason='OT24_TEST_SAVES is not set')


class App:
    def __init__(self, savedata):
        self.savedata = savedata
        self.host, self.ctl, self.api = app_main.build(reopen=False)
        self.api.rosters_open('RosterCustom0')
        self.settle()
        self.api.tab('roster')

    def settle(self):
        end, calm = time.monotonic() + 60, 0
        while calm < 4 and time.monotonic() < end:
            jobwait.wait_jobs(max(0.0, end - time.monotonic()))
            time.sleep(.01)
            calm = 0 if self.ctl.busy else calm + 1
        assert not self.ctl.busy

    def view(self, name='roster'):
        return self.host.sources[name]()

    @property
    def roster(self):
        return self.ctl.session.roster

    @property
    def edits(self):
        return self.view('save')['edits_count']

    def values(self, pid):
        return {f['key']: f['value'] for f in self.roster.player(pid)['fields']}

    def bytes(self):
        return bytes(self.roster._db)

    def again(self):
        return core.open_slot(str(self.savedata), self.roster.slot)


@pytest.fixture
def app(two_builds, monkeypatch):
    from nhl24_core import slots
    monkeypatch.setattr(slots, 'game_running', lambda: False)
    savedata = two_builds[0] / 'user' / 'home' / '1000' / 'savedata' / 'CUSA37933'
    shutil.copytree(os.path.join(SAVES, 'RosterCustom0'), savedata / 'RosterCustom0')
    return App(savedata)


def skater(app, team=2, at=0):
    return [p for p in app.roster.team(team)['players'] if p['group'] == 'F' and p['rostered']][at]['id']


# --- no roster needed ----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize('typed, good', [('Jörgen', 'Jörgen'), ("  O'Neil  Jr. ", "O'Neil Jr."), ('Овечкин', None), ('山田', None), ('', None), ('A' * 24, 'A' * 24),
                                         ('A' * 25, None), ('é' * 13, None), ('Bob\x07', None), ('Bob2', None), ('e\u0301ric', 'éric')])
def test_names(typed, good):
    got, wrong = roster_check.name(typed, 'First name')
    assert got == good and bool(wrong) == (good is None)


@pytest.mark.parametrize('typed, good', [('88', 88), (88.0, 88), ('88.0', 88), ('', None), ('8.5', None), (8.5, None), ('0', None), ('100', None), ('-5', None), ('abc', None),
                                         ('٣', None), (True, None), ('1' * 400, None), (float('nan'), None), (float('inf'), None)])
def test_numbers(typed, good):
    field = {'key': 'speed', 'label': 'Speed', 'kind': 'int', 'low': 1, 'high': 99}
    got, wrong = roster_check.value(field, typed)
    assert got == good and bool(wrong) == (good is None)


def test_a_workbook_reads_back_as_written():
    book = [('One', [['a', 'b'], [1, "=O'x"], [], [None, 2.5]]), ('Two', [['é']])]
    assert xlsx.read(xlsx.write(__import__('io').BytesIO(), book)) == {'One': [['a', 'b'], [1, "=O'x"], [], [None, 2.5]], 'Two': [['é']]}


@pytest.mark.parametrize('data', [b'', b'PK\x03\x04broken', b'\xd0\xcf\x11\xe0\xa1', b'\x00\x01\x02', b'x' * (6 << 20)])
def test_a_file_that_is_no_spreadsheet_is_refused_in_words(data):
    with pytest.raises(sheets_ctl.SheetError) as err:
        sheets_ctl.read_book(data)
    assert str(err.value).endswith('.')


# --- the card --------------------------------------------------------------------------------------------------------------
@real
def test_wrong_values_are_told_at_their_field_and_change_nothing(app):
    pid, was = skater(app), app.bytes()
    other = next(p for p in app.roster.team(2)['players'] if p['id'] != pid)
    app.api.roster_pick(pid)
    got = app.api.roster_apply(pid, {'speed': '100', 'overall': '', 'first': 'Сидни', 'last': 'x' * 30, 'number': str(other['number']), 'birth': '2001-13-01'})
    assert not got['applied'] and {p['key'] for p in got['problems']} == {'speed', 'overall', 'first', 'last', 'number', 'birth'}
    assert other['name'] in next(p['text'] for p in got['problems'] if p['key'] == 'number')
    assert app.bytes() == was and app.edits == 0
    card = app.view()['card']
    assert card['typed']['speed'] == '100' and len(card['check']['problems']) == 6     # kept, to be put right


@real
def test_typed_values_survive_another_pick_and_save_asks(app):
    a, b = skater(app), skater(app, at=1)
    app.api.roster_pick(a)
    app.api.roster_pick(b, {'id': a, 'values': {'speed': '61'}})
    assert app.view()['drafts'] == [a] and 'kept' in app.ctl.status['text']
    assert [r['dirty'] for r in app.view('rail')['rows'] if r['id'] == 2] == [True]
    app.api.save({'id': b, 'values': {'speed': '62'}})          # what is on the card is applied, the other one asked about
    assert app.values(b)['speed'] == 62 and app.view('question')['title'] == 'Apply your changes first?'
    app.api.answer(app.view('question')['id'], 'back')
    app.api.roster_pick(a)
    assert app.view()['card']['typed'] == {'speed': '61'}
    app.api.roster_apply(a, {'speed': '61'})
    assert app.view()['drafts'] == [] and app.values(a)['speed'] == 61
    app.api.roster_typed(a, {'speed': '63'})
    app.api.rosters_open('RosterCustom0')
    assert app.ctl.session and app.values(a)['speed'] == 61 and app.view('question')


@real
def test_a_message_that_was_overtaken_is_left_out(app):
    pid = skater(app)
    app.api.roster_pick(pid, None, 5)
    app.api.roster_typed(pid, {'speed': '61'}, 7)
    app.api.roster_undo(pid, 'typed', 8)
    app.api.roster_typed(pid, {'speed': '61'}, 6)
    assert app.view()['drafts'] == []


@real
def test_undo_of_a_typed_overall_puts_the_attributes_back_after_a_later_edit(app):
    a, b = skater(app), skater(app, at=1)
    before = app.values(a)
    app.api.roster_apply(a, {'overall': '45'})
    assert app.values(a)['speed'] != before['speed']        # the attributes moved with the typed overall
    app.api.roster_apply(b, {'speed': '70' if app.values(b)['speed'] != 70 else '71'})
    app.api.roster_pick(a)
    app.api.roster_undo(a)
    back = app.values(a)
    assert {k: (v, back[k]) for k, v in before.items() if back[k] != v and k != 'overall'} == {}


@real
def test_undo_my_edit_leaves_later_edits(app):
    a, b = skater(app), skater(app, at=1)
    before, speed = app.values(a), app.values(b)['speed']
    app.api.roster_apply(a, {'speed': '61', 'potential': 'LOW' if before['potential'] != 'LOW' else 'HIGH'})
    app.api.roster_apply(b, {'speed': str(speed - 3)})
    app.api.roster_pick(a)
    app.api.roster_undo(a)
    back = app.values(a)       # everything is back; the overall is the one Franchise works out from those attributes
    assert {**back, 'overall': 0} == {**before, 'overall': 0} and abs(back['overall'] - before['overall']) <= 1
    assert app.values(b)['speed'] == speed - 3 and app.edits == 3
    assert not app.view()['card']['can_undo']
    app.api.edits_undo()                        # the undo taken back: his edit counts again
    assert app.values(a)['speed'] == 61 and app.view()['card']['can_undo']
    first = app.view('save')
    app.api.edits_open(True)
    app.api.edits_undo_to(app.view('save')['edits'][0]['id'])
    assert first['edits_count'] == 2 and app.edits == 0 and not app.ctl.session.dirty


# --- moves -----------------------------------------------------------------------------------------------------------------
@real
def test_a_trial_changes_nothing_not_even_redo(app):
    app.api.roster_apply(skater(app), {'speed': '61'})
    app.api.edits_undo()
    was = app.bytes()
    got = app.api.trade_try({'a': [skater(app)], 'to': 3, 'b': []})
    assert got['can'] and [c['after'] - c['before'] for c in got['clubs']] == [-1, 1]
    assert app.bytes() == was and app.roster.can_redo and app.edits == 0


@real
def test_a_club_cannot_lose_its_goalies_or_get_a_41st_player(app):
    goalies = [p['id'] for p in app.roster.team(2)['players'] if p['group'] == 'G' and p['rostered']]
    for pid in goalies:
        app.api.trade_make({'a': [pid], 'to': 0, 'b': []})
    left = [p['id'] for p in app.roster.team(2)['players'] if p['group'] == 'G' and p['rostered']]
    assert left and app.roster.problems()['blocking'] == []
    assert 'could not take' in app.api.trade_try({'a': [left[0]], 'to': 0, 'b': []})['problem']
    free = [p['id'] for p in app.roster.search('', free_agents=True, limit=200)['players'] if p['group'] != 'G']
    size = app.roster.team(5)['team']['rostered']
    for pid in free[:40 - size]:
        app.ctl.edit(lambda r, pid=pid: r.move_player(pid, 5))
    got = app.api.trade_make({'a': [free[41]], 'to': 5, 'b': []})
    assert not got['made'] and 'full' in got['problem']
    made = app.api.newplayer_make({'first': 'A', 'last': 'B', 'position': 'C', 'birth': '2001-01-01', 'overall': '70', 'team': 5})
    assert [p['key'] for p in made['problems']] == ['team'] and '40' in made['problems'][0]['text']
    app.api.save()
    app.settle()
    assert app.ctl.status['tone'] == 'good' and app.again().team(5)['team']['rostered'] == 40


@real
def test_trades_moves_and_hints(app):
    a, b = skater(app, 2), skater(app, 3)
    assert app.api.trade_try({'a': [a], 'to': None, 'b': []})['hint']
    assert app.api.trade_try({'a': [a], 'to': 2, 'b': []})['hint'] == 'They are already there.'
    assert app.api.trade_make({'a': [a], 'to': 3, 'b': [b]}) == {'made': 1, 'problem': ''}
    assert app.roster.player(a)['team'] == 3 and app.roster.player(b)['team'] == 2
    assert app.api.trade_make({'a': [a], 'to': 0, 'b': [b]})['made'] == 0
    keys = [x['value'] for x in app.api.trade_leagues()['leagues']]
    assert keys[0] == 'nhl' and keys[-1] == 'free' and 'national' not in keys


@real
def test_a_new_player(app):
    bad = app.api.newplayer_make({'first': '', 'last': '王', 'position': 'G', 'birth': 'soon', 'overall': '39', 'number': '500'})
    assert {p['key'] for p in bad['problems']} == {'first', 'last', 'birth', 'overall', 'number', 'team'} and app.edits == 0
    made = app.api.newplayer_make({'first': 'Jörgen', 'last': "O'Test", 'position': 'G', 'birth': '2004-02-29', 'overall': '81',
                                   'team': 7, 'type': 'BUT', 'height': '75', 'hand': 'R'})
    got = app.roster.player(made['id'])
    assert (got['team'], got['overall'], got['type'], got['hand']) == (7, 81, 'BUT', 'R')
    assert app.ctl.team == 7 and app.view()['card']['id'] == made['id']
    app.api.edits_undo()
    assert app.view()['card']['id'] != made['id'] and app.edits == 0


# --- the list --------------------------------------------------------------------------------------------------------------
@real
def test_the_list_and_the_search(app):
    got = app.api.roster_rows()
    assert got['key'] == app.view()['rows_key'] and len(got['rows']) == app.view()['count']
    app.api.roster_search('zzzz', 'all')
    assert app.view()['count'] == 0
    app.api.roster_search('slafkovsky juraj', 'all')
    assert [r[3].split()[0] for r in app.api.roster_rows()['rows']] == ['Juraj']
    team = app.api.roster_rows()['rows'][0][9]
    assert app.api.roster_chips([team])['teams'][team]['code'].isalpha()
    app.api.roster_search('', 'all')
    assert app.view()['count'] > 5000
    app.api.rail_league('free')
    assert app.view()['team']['code'] == 'FA' and app.view()['card']['locked']['letter']


@real
def test_who_holds_a_players_rights_is_on_the_card_and_in_the_list(app):
    app.api.roster_search('', 'all')
    rows, everybody = app.api.roster_rows()['rows'], {p['id']: p for p in app.roster.search('', limit=99999)['players']}
    held = [r for r in rows if r[10]]
    assert held and all(r[9] > 68 and r[10] == [everybody[r[0]]['parent'], everybody[r[0]]['rights']] for r in held)
    was = app.bytes()
    app.api.roster_pick(held[0][0])
    assert app.view()['card']['rights'] == held[0][10][1]
    app.api.roster_pick(next(r[0] for r in rows if r[9] == 11))
    assert app.view()['card']['rights'] == '' and app.bytes() == was and app.edits == 0


# --- spreadsheets ------------------------------------------------------------------------------------------------------------
@real
def test_export_change_and_import(app, tmp_path, two_builds):
    assert 'inside a game build' in app.api.sheets_export(str(two_builds[0]))['refused']
    assert app.api.sheets_export(str(tmp_path / 'nowhere'))['refused']
    out = tmp_path / 'out'
    out.mkdir()
    app.api.sheets_export(str(out))
    app.settle()
    path = next(out.glob('*.xlsx'))
    app.api.sheets_import_path(str(path))
    app.settle()
    same = app.view('sheets')
    assert same['changes_count'] == same['refused_count'] == 0 and same['notes'] == []      # a file nobody changed
    book = xlsx.read(path.read_bytes())
    head, rows = book['Skaters'][0], book['Skaters'][1:]
    at = {h: i for i, h in enumerate(head)}
    speed = app.values(rows[0][0])['speed']
    rows[0][at['Speed']] = speed - 1
    rows[1][at['Speed']], rows[2][at['Overall']], rows[3][at['ID']], rows[4][at['Role']] = 'fast', 100, 999999, 'Superstar'
    rows[5][at['Club']] = 'Somewhere else'
    xlsx.write(str(out / 'in.xlsx'), [('Skaters', [head, *rows[:6], rows[0]])])
    was = app.bytes()
    app.api.sheets_import_path(str(out / 'in.xlsx'))
    app.settle()
    seen = app.view('sheets')
    assert seen['changes_count'] == 1 and seen['refused_count'] == 5 and len(seen['notes']) == 1 and app.bytes() == was
    assert [r['where'] for r in seen['refused']] == [f'Skaters, row {n}' for n in (3, 4, 5, 6, 8)]
    app.api.sheets_apply()
    app.settle()
    assert app.values(rows[0][0])['speed'] == speed - 1 and app.edits == 1 and app.view('sheets') is None
    app.api.edits_undo()
    assert app.bytes() == was


@real
def test_a_csv_of_the_roster_tool_and_of_excel(app, tmp_path):
    lines = app.roster.export_csv().splitlines()
    (tmp_path / 'a.csv').write_text('\n'.join(lines), encoding='utf-8')
    (tmp_path / 'b.csv').write_text('ID;First name;Last name;Overall\n' + ';'.join([*lines[1].split(',')[:3], '41']), encoding='cp1252')
    (tmp_path / 'c.csv').write_text('hello;there\n1;2', encoding='utf-8')
    for name, n in (('a', 0), ('b', 1)):
        app.api.sheets_import_path(str(tmp_path / f'{name}.csv'))
        app.settle()
        assert app.view('sheets')['changes_count'] == n and app.view('sheets')['refused_count'] == 0
    app.api.sheets_close()
    app.api.sheets_import_path(str(tmp_path / 'c.csv'))
    app.settle()
    assert app.view('sheets') is None and 'no players' in app.ctl.status['text']


@real
def test_check_roster_is_in_plain_words(app):
    got = app.api.roster_check()
    assert got['blocking'] == [] and all(g['help'] and g['rows'] for g in got['warnings'])


@real
def test_the_card_previews_the_overall_that_apply_writes(app):
    pid = skater(app)
    app.api.roster_pick(pid)
    p = app.roster.player(pid)
    speed = 40
    both = app.api.roster_typed(pid, {'speed': str(speed), 'overall': '99'})
    assert both['overall'] < 99 and 'in Franchise' in both['warning'] and str(both['overall']) in both['warning']
    only = app.api.roster_typed(pid, {'overall': str(p['overall'] + 3)})
    assert only['overall'] == p['overall'] + 3 and 'ratings will move' in only['warning']
    app.api.roster_apply(pid, {'speed': str(speed), 'overall': '99'})
    assert app.roster.player(pid)['overall'] == both['overall']


@real
def test_make_franchise_ready_from_the_page(app):
    pid = skater(app)
    app.roster._edit('test', lambda wd: (wd.set_rating(pid, 'hFLF', min(99, wd.overall(pid) + 9)) or ('x', [], [pid])))
    stored = app.roster._world.overall(pid)
    flagged = {r['id'] for r in players.franchise_check(app.roster._world)}
    others = {w: (app.roster._world.overall(w), players.attrs_of(app.roster._world, w))
              for w in app.roster._world.rated if w not in flagged}
    got = app.api.roster_franchise_fix()
    assert got['changed'] and not got.get('error')
    assert app.roster._world.overall(pid) == stored
    assert not players.franchise_check(app.roster._world, [pid])
    assert all(app.roster._world.overall(w) == o and players.attrs_of(app.roster._world, w) == a
               for w, (o, a) in others.items())
    assert app.api.roster_franchise_fix()['changed'] is False
    assert all(g['rows'] for g in app.api.roster_check()['warnings'])
