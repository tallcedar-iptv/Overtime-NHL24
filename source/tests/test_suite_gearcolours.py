"""Gloves and helmet colours of one outfit (app/suite_gearcolours.py). Made-up tables only."""
import struct

import pytest

import nhl24_core as core
from nhl24_core import codec, jerseys
from overtime_roster.app import (paths, suite_engine, suite_gearcolours as gear, suite_gen4b, suite_legacy,
                                 suite_restore, suite_t3db, utah_colours)
from overtime_roster.app import suite_gearread, suite_jerseys
from overtime_roster.ai import actions
from overtime_roster.app.suite_common import SuiteError
from test_suite_t3db import _db_bytes, _field, _table
from test_suite_tab import legacy_root

NHL, INIT = 'gamemodes/database/t3db/nhl_game.db', 'gamemodes/roster/initial_experience.db'
TEAM, ART, OTHER_TEAM = 23, 22, 24
RED, WHITE, BLACK, GOLD = 0x6B141A, 0xE7E7E7, 0x202020, 0xC8A020
GREEN, BLUE = '#006633', '#1122AA'
ZONE_AT = dict(zip(gear.ZONES, (264, 72, 0, 48, 96, 168, 336, 216, 312, 24, 120, 192, 288, 240, 144)))
COLUMNS = {'dXSB': (360, 10), 'TKWL': (370, 10), 'TtEM': (380, 15), 'jJpM': (395, 4), 'VhbR': (399, 3),
           'FccT': (402, 7), 'vfEq': (409, 14), **{z: (at, 24) for z, at in ZONE_AT.items()}}


def gear_row(team, piece, zones, era=0, look=0, variant=0, art=None, index=0):
    values = {'dXSB': team, 'jJpM': piece, 'VhbR': era, 'FccT': look, 'TKWL': variant,
              'TtEM': (ART if art is None else art) + 1, 'vfEq': index, **dict(zip(gear.ZONES, zones))}
    number = 0
    for tag, value in values.items():
        number |= value << COLUMNS[tag][0]
    return number.to_bytes(56, 'little')


def fifteen(main, cuff=None):
    zones = [main] * 15
    zones[5] = zones[4] = main if cuff is None else cuff
    return zones


def helmet(shell, other=WHITE):
    return [shell, other, BLACK] + [0] * 12


def stock_rows(extra=()):
    """Arizona: gloves only as "any", a home helmet as "any" and a white away one. The next team follows it."""
    rows = [(TEAM, 1, fifteen(WHITE), {}), (TEAM, 5, fifteen(RED, WHITE), {'era': 3}),
            (TEAM, 8, helmet(RED), {'era': 3}), (TEAM, 8, helmet(WHITE), {'era': 3, 'look': 2}),
            *extra, (OTHER_TEAM, 5, fifteen(BLACK), {'art': 23}), (OTHER_TEAM, 8, helmet(BLACK), {'art': 23})]
    rows.sort(key=lambda r: (r[0], r[1]))
    return [gear_row(t, p, z, index=i, **kw) for i, (t, p, z, kw) in enumerate(rows)]


def packed(values, order):
    number, at = 0, 0
    for tag, bits in order:
        number |= values.get(tag, 0) << at
        at += bits
    return number.to_bytes((at + 7) // 8, 'little')


JERSEY = (('mCXg', 10), ('tYnx', 6), ('UuZg', 4), ('cVLR', 3), ('FccT', 7), ('XMjH', 6), ('GDQL', 15))


def make_db(rows, cap=None):
    fields, at = [], 0
    for tag, bits in JERSEY:
        fields.append(_field(tag, 3, at, bits))
        at += bits
    listed = [packed({'mCXg': TEAM - 1, 'tYnx': n, 'UuZg': n, 'cVLR': 2, 'FccT': look, 'XMjH': n, 'GDQL': ART}, JERSEY)
              for n, look in enumerate((0, 1, 3))]
    colours = [_field(tag, 3, at_, bits) for tag, (at_, bits) in COLUMNS.items()]
    return _db_bytes([_table('xjgw', fields, listed, cap=6, row_size=(at + 7) // 8),
                      _table('hHbv', colours, rows, cap=cap or len(rows) + 8, row_size=56)])


def numbers(db):
    table = codec.tables(db)['hHbv']
    out = []
    for i in range(table.count):
        value = int.from_bytes(db[table.rows + i * 56:table.rows + (i + 1) * 56], 'little')
        out.append({tag: value >> at & (1 << bits) - 1 for tag, (at, bits) in COLUMNS.items()})
    return out


def numbers_of(row):
    value = int.from_bytes(row, 'little')
    return {tag: value >> at & (1 << bits) - 1 for tag, (at, bits) in COLUMNS.items()}


def test_read_says_each_outfit_by_part():
    db = make_db(stock_rows())
    home = gear.read_db(db, TEAM, 'adidas', 'home')
    assert home['gloves'] == {'main': '#6B141A', 'second': '#E7E7E7', 'trim': '#6B141A', 'lettering': '#6B141A'}
    assert home['helmet'] == {'shell': '#6B141A', 'second': '#E7E7E7', 'lettering': '#202020'}
    assert gear.read_db(db, TEAM, 'adidas', 'away')['helmet']['shell'] == '#E7E7E7'     # its own row beats "any"


def test_an_outfit_the_team_does_not_have_is_refused():
    with pytest.raises(SuiteError, match='outfit'):
        gear.read_db(make_db(stock_rows()), TEAM, 'adidas', 'nine')


def test_a_shared_row_is_not_changed_a_row_of_its_own_is_added():
    db = make_db(stock_rows())
    new, changes = gear.plan_db(db, TEAM, 'adidas', 'three', {'gloves': {'main': GREEN}, 'helmet': {'shell': BLUE}})[:2]
    assert len(new) == len(db) and codec.bad_crcs(new) == [] and codec.changed_tables(db, new) == ['hHbv']
    rows = numbers(new)
    assert len(rows) == len(numbers(db)) + 2
    assert [r['vfEq'] for r in rows] == list(range(len(rows)))
    assert [(r['dXSB'], r['jJpM']) for r in rows] == sorted((r['dXSB'], r['jJpM']) for r in rows)
    assert gear.read_db(new, TEAM, 'adidas', 'three')['gloves']['main'] == GREEN
    assert gear.read_db(new, TEAM, 'adidas', 'three')['gloves']['second'] == '#E7E7E7'  # not asked: as before
    assert gear.read_db(new, TEAM, 'adidas', 'three')['helmet']['shell'] == BLUE
    for other in ('home', 'away'):
        assert gear.read_db(new, TEAM, 'adidas', other) == gear.read_db(db, TEAM, 'adidas', other)
    assert {c['done'] for c in changes} == {'added'}


def test_an_outfit_with_its_own_row_keeps_the_row_count():
    db = make_db(stock_rows())
    new = gear.plan_db(db, TEAM, 'adidas', 'away', {'helmet': {'shell': GREEN}})[0]
    assert len(numbers(new)) == len(numbers(db))
    assert gear.read_db(new, TEAM, 'adidas', 'away')['helmet']['shell'] == GREEN
    assert gear.read_db(new, TEAM, 'adidas', 'home') == gear.read_db(db, TEAM, 'adidas', 'home')


def test_the_colours_it_has_change_nothing():
    db = make_db(stock_rows())
    new, changes = gear.plan_db(db, TEAM, 'adidas', 'home', {'helmet': {'shell': '#6b141a'}})[:2]
    assert new == db and changes == []


def test_a_model_with_its_own_colours_gets_them_too():
    db = make_db(stock_rows(extra=[(TEAM, 5, fifteen(GOLD), {'variant': 59})]))
    new = gear.plan_db(db, TEAM, 'adidas', 'home', {'gloves': {'main': GREEN}})[0]
    mine = [r for r in numbers(new) if r['dXSB'] == TEAM and r['jJpM'] == 5 and r['FccT'] == 1]
    assert sorted(r['TKWL'] for r in mine) == [0, 59] and {r['Sgir'] for r in mine} == {0x006633}


def test_an_outfit_with_only_one_models_row_still_reads_and_changes():
    rows = [(TEAM, 5, fifteen(GOLD), {'variant': 59})]
    db = make_db([gear_row(t, p, z, index=i, **kw) for i, (t, p, z, kw) in enumerate(rows)])
    assert gear.read_db(db, TEAM, 'adidas', 'home')['gloves']['main'] == '#C8A020'
    new = gear.plan_db(db, TEAM, 'adidas', 'home', {'gloves': {'main': GREEN}})[0]
    assert gear.read_db(new, TEAM, 'adidas', 'home')['gloves']['main'] == GREEN
    assert sorted(r['TKWL'] for r in numbers(new) if r['FccT'] == 1) == [0, 59]


@pytest.mark.parametrize('colours', [{}, {'gloves': {}}, {'pads': {'main': GREEN}}, {'gloves': {'shell': GREEN}},
                                     {'helmet': {'shell': 'green'}}])
def test_what_cannot_be_asked_is_refused(colours):
    with pytest.raises(SuiteError):
        gear.plan_db(make_db(stock_rows()), TEAM, 'adidas', 'home', colours)


def test_an_outfit_without_a_colour_row_is_refused():
    db = make_db([r for r in stock_rows() if numbers_of(r)['jJpM'] != 8])
    with pytest.raises(SuiteError, match='no helmet colours'):
        gear.plan_db(db, TEAM, 'adidas', 'home', {'helmet': {'shell': GREEN}})


def test_a_full_table_is_refused():
    rows = stock_rows()
    with pytest.raises(SuiteError, match='full'):
        gear.plan_db(make_db(rows, cap=len(rows)), TEAM, 'adidas', 'home', {'gloves': {'main': GREEN}})


# --- in a made-up game -------------------------------------------------------------------------------------------------
@pytest.fixture
def game(tmp_path, monkeypatch):
    own = [(TEAM, 8, helmet(RED), {'era': 3, 'look': 4})]                # the third jersey has a helmet row of its own
    files = {NHL: make_db(stock_rows(own)), INIT: make_db(stock_rows(own))}
    root = str(legacy_root(tmp_path, files))
    monkeypatch.setattr(suite_engine, 'game_problem', lambda *a, **k: '')
    return {'root': root, 'index': suite_gen4b.build_index(root), 'stock': files}


def now(game, name):
    return suite_legacy.read_legacy(game['root'], suite_gen4b.build_index(game['root']), name, oodle=None)


def change(game, colours, look='home'):
    game['index'] = suite_gen4b.build_index(game['root'])
    return gear.apply(game, gear.plan(game, TEAM, 'adidas', look, colours))


def restore(game, done):
    return gear.undo(game['root'], done['dir'])


def test_apply_writes_both_databases_and_undo_puts_every_byte_back(game):
    done = change(game, {'gloves': {'main': GREEN}})
    for name in (NHL, INIT):
        assert gear.read_db(now(game, name), TEAM, 'adidas', 'home')['gloves']['main'] == GREEN
    assert gear.read(game_now(game), TEAM, 'adidas', 'home')['gloves']['main'] == GREEN
    restore(game, done)
    for name in (NHL, INIT):
        assert now(game, name) == game['stock'][name]


def game_now(game):
    return {'root': game['root'], 'index': suite_gen4b.build_index(game['root'])}


def test_plan_says_what_changes_and_writes_nothing(game):
    plan = gear.plan(game, TEAM, 'adidas', 'home', {'gloves': {'main': GREEN}})
    assert any('Only this outfit' in line for line in plan['says'])
    assert now(game, NHL) == game['stock'][NHL]


def test_refused_while_the_game_runs(game, monkeypatch):
    plan = gear.plan(game, TEAM, 'adidas', 'home', {'gloves': {'main': GREEN}})
    monkeypatch.setattr(suite_engine, 'game_problem', lambda *a, **k: 'NHL 24 is running.')
    with pytest.raises(SuiteError, match='running'):
        gear.apply(game, plan)
    assert now(game, NHL) == game['stock'][NHL]


def test_a_plan_is_not_used_on_other_files(game):
    old = gear.plan(game, TEAM, 'adidas', 'home', {'gloves': {'main': GREEN}})
    change(game, {'gloves': {'main': BLUE}})
    with pytest.raises(SuiteError, match='changed'):
        gear.apply(game_now(game), old)


def test_a_value_changed_since_is_not_overwritten(game):
    done = change(game, {'helmet': {'shell': GREEN}}, look='away')
    later = change(game, {'helmet': {'shell': BLUE}}, look='away')
    with pytest.raises(SuiteError):
        restore(game, done)
    assert gear.read_db(now(game, NHL), TEAM, 'adidas', 'away')['helmet']['shell'] == BLUE
    restore(game, later)
    restore(game, done)
    assert now(game, NHL) == game['stock'][NHL]


# --- with the Utah colours ----------------------------------------------------------------------------------------------
@pytest.fixture
def utah(monkeypatch, game):
    """A made-up Utah patch on the same team: every red zone of its gear rows turns blue."""
    patch = {}
    for name, short in ((NHL, 'nhl_game'), (INIT, 'initial_experience')):
        edits = [{'tag': 'hHbv', 'row': i, 'field': tag, 'was': RED, 'value': 0x4D88C0}
                 for i, row in enumerate(numbers(game['stock'][name])) if row['dXSB'] == TEAM
                 for tag in gear.ZONES if row[tag] == RED]
        patch[short] = {'legacy_path': name, 'edits': edits}
    monkeypatch.setattr(utah_colours, 'load_patch', lambda path=None: patch)
    monkeypatch.setattr(utah_colours, 'load_savedata_patch', lambda path=None: patch['nhl_game']['edits'])
    return patch


def put_utah(game):
    return utah_colours.apply_to_game(game['root'], suite_gen4b.build_index(game['root']))


def check_utah(game):
    return utah_colours.check_game(game['root'], suite_gen4b.build_index(game['root']))


def test_utah_first_then_gear(game, utah):
    put_utah(game)
    with_utah = {name: now(game, name) for name in (NHL, INIT)}
    done = change(game, {'gloves': {'main': GREEN}, 'helmet': {'shell': GREEN}})
    assert check_utah(game)['state'] == 'applied'
    assert gear.read_db(now(game, NHL), TEAM, 'adidas', 'home')['gloves']['main'] == GREEN
    assert gear.read_db(now(game, NHL), TEAM, 'adidas', 'away')['gloves']['main'] == '#4D88C0'
    restore(game, done)
    assert {name: now(game, name) for name in (NHL, INIT)} == with_utah


def test_gear_first_then_utah(game, utah):
    done = change(game, {'gloves': {'main': GREEN}, 'helmet': {'shell': GREEN}})
    put_utah(game)
    assert check_utah(game)['state'] == 'applied'
    home = gear.read_db(now(game, NHL), TEAM, 'adidas', 'home')
    assert (home['gloves']['main'], home['helmet']['shell']) == (GREEN, GREEN)         # the player's stay
    assert gear.read_db(now(game, NHL), TEAM, 'adidas', 'away')['gloves']['main'] == '#4D88C0'
    with pytest.raises(SuiteError):                  # rows moved by ours: the newer Utah change comes off first
        restore(game, done)
    assert gear.read_db(now(game, NHL), TEAM, 'adidas', 'home')['gloves']['main'] == GREEN


def test_utah_leaves_what_the_player_set_in_a_row_the_game_already_had(game, utah):
    change(game, {'helmet': {'shell': GREEN}}, look='three')             # its own red row: changed where it is
    put_utah(game)
    assert check_utah(game)['state'] == 'applied'
    for name in (NHL, INIT):
        assert gear.read_db(now(game, name), TEAM, 'adidas', 'three')['helmet']['shell'] == GREEN


# --- the open roster -----------------------------------------------------------------------------------------------------
def test_an_open_roster_gets_the_same_rows_as_one_undoable_edit():
    db = make_db(stock_rows())
    edits = []

    class World:
        def __init__(self, data):
            self.db = data

    class Roster:
        def _edit(self, kind, work):
            world = World(bytearray(db))
            made = work(world)
            edits.append((kind, bytes(world.db), made))
            return {'changed': bool(made[1]), 'message': made[0]}

    out = gear.apply_to_roster(Roster(), {'team': TEAM, 'make': 'adidas', 'look': 'three',
                                          'colours': {'gloves': {'main': GREEN}}})
    assert out['changed'] and edits[0][0] == 'gear-colours'
    assert edits[0][1] == gear.plan_db(db, TEAM, 'adidas', 'three', {'gloves': {'main': GREEN}})[0]


# --- the AI helpers read, and only read ---------------------------------------------------------------------------------
def test_a_helper_reads_the_colours_and_gets_words_to_propose(game, monkeypatch, tmp_path):
    monkeypatch.setattr(jerseys, 'teams', lambda db: {TEAM: ('Arizona Coyotes', None)})

    class Bridge:
        class textures:
            get = staticmethod(lambda: (game['root'], '01.60', game['index'], {}))

    def tree():
        return {str(p): p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    before = tree()
    out = actions.BY_NAME['gear_colours'].run(Bridge(), team='coyotes', look='home')
    assert tree() == before
    assert out['team'] == 'Arizona Coyotes' and out['gloves']['main'] == {'colour': '#6B141A', 'near': 'maroon'}
    assert out['helmet']['shell']['near'] == 'maroon'
    assert 'helmet shell maroon (#6B141A)' in out['propose'] and 'press' in out['propose']
    assert now(game, NHL) == game['stock'][NHL]
    with pytest.raises(actions.ActionError, match='outfit'):
        actions.BY_NAME['gear_colours'].run(Bridge(), team='coyotes', look='nine')
    with pytest.raises(actions.ActionError, match='team'):
        actions.BY_NAME['gear_colours'].run(Bridge(), team='nobody')


def test_the_reader_names_makes_and_looks_as_the_jerseys_page_does():
    assert (suite_gearread.MAKES, suite_gearread.LOOKS) == (suite_jerseys.MAKES, suite_jerseys.LOOKS)


def test_a_new_jersey_the_game_does_not_list_is_named_by_its_art(game):
    with pytest.raises(SuiteError, match='outfit'):
        gear.plan(game, TEAM, 'adidas', 'five', {'gloves': {'main': GREEN}})
    planned = gear.plan(game, TEAM, 'adidas', 'five', {'gloves': {'main': GREEN}}, art=ART)
    assert planned['art'] == ART and planned['changes']
    gear.apply(game, planned)
    assert gear.read_db(now(game, NHL), TEAM, 'adidas', 'five', art=ART)['gloves']['main'] == GREEN
