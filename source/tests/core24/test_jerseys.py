"""The jersey lists of a roster follow the installed game's. The 'game' here is the roster's own database, changed."""
import struct
from types import SimpleNamespace

import pytest

import nhl24_core as core
from nhl24_core import codec, jerseys

import helpers


def game_with(db, rows):
    """`db` as a game database whose jersey list holds `rows(old rows)`."""
    out = bytearray(db)
    t = codec.tables(out)[jerseys.LIST]
    new = rows(jerseys._rows(out, t))
    raw = b''.join(new) + bytes(t.row_size * max(0, t.count - len(new)))
    out[t.rows:t.rows + len(raw)] = raw
    struct.pack_into('<H', out, t.start + 22, len(new))
    return bytes(out)


def test_new_jerseys_come_in_and_nothing_else_changes(roster):
    before = bytes(roster._db)
    game = game_with(before, lambda rows: rows[:5] + [rows[0], rows[1]] + rows[5:])
    made = roster.match_jerseys(game)
    assert made['changed'] and '2 more jersey entries' in made['message']
    assert codec.changed_tables(before, bytes(roster._db)) == [jerseys.LIST]
    assert not roster.match_jerseys(game)['changed']
    roster.save()
    db = helpers.sound(roster.folder)
    assert jerseys._rows(db, codec.tables(db)[jerseys.LIST]) == jerseys._rows(game, codec.tables(game)[jerseys.LIST])


def test_undo_and_the_way_back(roster):
    before = bytes(roster._db)
    game = game_with(before, lambda rows: rows + rows[:1])
    assert '1 more jersey entry.' in roster.match_jerseys(game)['message']
    roster.undo()
    assert bytes(roster._db) == before
    roster.match_jerseys(game)
    assert '1 fewer jersey entry.' in roster.match_jerseys(before)['message']
    assert roster.jersey_lists() == jerseys.read(before)        # the bytes after the last row may be other ones
    assert set(codec.changed_tables(before, bytes(roster._db))) <= {jerseys.LIST}


def fake(monkeypatch, mine, game):
    """match() over made-up tables: {tag: (fields, capacity, rows)}."""
    dbs = {'mine': mine, 'game': game}

    def tables(db):
        return {tag: SimpleNamespace(tag=tag, fields=f, row_size=2, capacity=cap, count=len(rows), rows=rows)
                for tag, (f, cap, rows) in dbs[db].items()}
    monkeypatch.setattr(codec, 'tables', tables)
    monkeypatch.setattr(jerseys, '_rows', lambda db, t: list(t.rows))
    written = {}
    return SimpleNamespace(db='mine', _rewrite=lambda tag, rows: written.update({tag: rows})), written


F = (('a', 0, 0, 16),)


def test_both_lists_are_written(monkeypatch):
    world, written = fake(monkeypatch, {'xjgw': (F, 5, [b'aa']), 'hHbv': (F, 5, [b'bb'])},
                          {'xjgw': (F, 9, [b'aa', b'cc']), 'hHbv': (F, 9, [b'dd'])})
    message, changes, ids = jerseys.match(world, 'game')
    assert written == {'xjgw': [b'aa', b'cc'], 'hHbv': [b'dd']} and ids == []
    assert '1 more jersey entry.' in message and changes


@pytest.mark.parametrize('game', [
    {'xjgw': (F, 9, [b'aa'] * 6), 'hHbv': (F, 9, [b'bb'])},                         # no room
    {'xjgw': ((('b', 0, 0, 16),), 9, [b'aa']), 'hHbv': (F, 9, [b'bb'])},            # other columns
    {'xjgw': (F, 9, [b'cc'])},                                                       # a list is not there
    {'xjgw': (F, 9, []), 'hHbv': (F, 9, [b'bb'])},                                   # an empty list
])
def test_a_game_that_does_not_fit_changes_nothing(monkeypatch, game):
    world, written = fake(monkeypatch, {'xjgw': (F, 5, [b'aa']), 'hHbv': (F, 5, [b'bb'])}, game)
    with pytest.raises(core.EditError, match='nothing was changed'):
        jerseys.match(world, 'game')
    assert written == {}


def test_a_broken_game_database_is_refused():
    with pytest.raises(core.EditError):
        jerseys.read(b'not a database')


# --- picking which new jerseys come in
COLS = ('mCXg', 10), ('tYnx', 8), ('UuZg', 4), ('cVLR', 2), ('FccT', 7), ('XMjH', 8)
FIELDS = tuple((tag, 3, sum(b for _t, b in COLS[:i]), bits) for i, (tag, bits) in enumerate(COLS))


def jersey(team, style, kind, folder=0, order=0):
    """A row of the jersey list for the core's team number."""
    v = 0
    for (_tag, _k, at, _bits), value in zip(FIELDS, (team - 1, style, kind, 2, folder, order)):
        v |= value << at
    return v.to_bytes(5, 'little')


HOME, AWAY = jersey(1, 0, 0), jersey(1, 1, 1)
MINE = [HOME, AWAY, jersey(1, 2, 6), jersey(2, 0, 0), jersey(2, 1, 1)]


def picked(monkeypatch, game, leave_out, mine=MINE, capacity=9):
    world, written = fake(monkeypatch, {'xjgw': (FIELDS, capacity, mine), 'hHbv': (F, 5, [b'bb'])},
                          {'xjgw': (FIELDS, 99, game), 'hHbv': (F, 9, [b'dd'])})
    monkeypatch.setattr(codec, 'tables', lambda db, real=codec.tables: {
        tag: SimpleNamespace(**{**vars(t), 'row_size': 5 if tag == 'xjgw' else 2}) for tag, t in real(db).items()})
    return jerseys.match(world, 'game', leave_out), written


def test_left_out_jerseys_stay_out_and_the_colours_come_whole(monkeypatch):
    a, b, c = jersey(1, 3, 2), jersey(1, 4, 6), jersey(2, 5, 2)
    made, written = picked(monkeypatch, MINE + [a, b, c], [(1, 4), (2, 5)])
    assert written == {'xjgw': MINE + [a], 'hHbv': [b'dd']}
    assert made[0] == "1 jersey added. 2 of the game's jerseys left out."


def test_what_the_roster_has_follows_the_game_whatever_is_left_out(monkeypatch):
    changed, new = jersey(1, 2, 6, folder=9), jersey(1, 7, 6)
    game = [HOME, AWAY, changed, jersey(2, 0, 0), jersey(2, 1, 1), new]
    made, written = picked(monkeypatch, game, [(1, 2), (1, 7)])
    assert written['xjgw'] == game[:-1] and 'left out' in made[0]
    game = [HOME, AWAY, jersey(2, 0, 0), jersey(2, 1, 1), new]                    # (1, 2) is gone from the game
    made, written = picked(monkeypatch, game, [(1, 7)])
    assert written['xjgw'] == game[:-1] and made[0].startswith('1 that the game no longer has taken out.')


def test_a_new_home_or_away_jersey_always_comes_in(monkeypatch):
    game = [jersey(1, 0, 6), AWAY, jersey(1, 8, 0), *MINE[2:]]                       # another jersey is the home one now
    _made, written = picked(monkeypatch, game, [(1, 8)])
    assert written['xjgw'] == game


@pytest.mark.parametrize('leave_out', [(), [(1, 9)]])
def test_no_team_may_lose_its_home_or_away_jersey(monkeypatch, leave_out):
    with pytest.raises(core.EditError, match='home or away'):
        picked(monkeypatch, MINE[1:] + [jersey(1, 9, 6)], leave_out)


def test_the_room_is_counted_without_what_is_left_out(monkeypatch):
    game = MINE + [jersey(1, 3, 2), jersey(1, 4, 6)]
    _made, written = picked(monkeypatch, game, [(1, 4)], capacity=6)
    assert len(written['xjgw']) == 6
    with pytest.raises(core.EditError, match='room for 5'):
        picked(monkeypatch, game, [(1, 4)], capacity=5)


def test_reading_and_comparing():
    game = {'xjgw': (FIELDS, 5, [HOME, jersey(1, 1, 1, folder=4), jersey(3, 2, 2, folder=22, order=7)]), 'hHbv': (F, 2, [])}
    mine = {'xjgw': (FIELDS, 5, [HOME, AWAY, jersey(1, 5, 6)]), 'hHbv': (F, 2, [])}
    assert jerseys.entries(game)[2] == {'team': 3, 'style': 2, 'kind': 2, 'era': 2, 'folder': 22, 'order': 7}
    assert jerseys.compare(mine, game) == {'new': [(3, 2)], 'gone': [(1, 5)], 'changed': [(1, 1)]}


def test_a_partial_choice_on_a_real_roster(roster):
    """Saved, opened again and sound; no other table is touched."""
    before = bytes(roster._db)
    fields, size, rows = roster.jersey_lists()[jerseys.LIST]
    at = {f[0]: f for f in fields}
    old = {jerseys.key(e) for e in jerseys.entries(roster.jersey_lists())}
    assert len(old) == len(rows)

    def new(team, style, kind):
        v = int.from_bytes(rows[0], 'little')
        for tag, value in ((jerseys.TEAM, team - 1), (jerseys.STYLE, style), (jerseys.KIND, kind)):
            _t, _k, off, bits = at[tag]
            v = v & ~((1 << bits) - 1 << off) | value << off
        return v.to_bytes(size, 'little')
    game = game_with(before, lambda had: had + [new(1, 200, 2), new(1, 201, 6), new(3, 200, 2)])
    made = roster.match_jerseys(jerseys.read(game), [(1, 201), (3, 200)])
    assert made['changed'] and made['message'].startswith('1 jersey added.')
    assert codec.changed_tables(before, bytes(roster._db)) == [jerseys.LIST]
    roster.save()
    helpers.sound(roster.folder)
    again = core.open_folder(roster.folder)
    assert again.jersey_lists()[jerseys.LIST][2] == rows + [new(1, 200, 2)]
    assert jerseys.compare(again.jersey_lists(), jerseys.read(game)) == {'new': [(1, 201), (3, 200)], 'gone': [], 'changed': []}


# --- one jersey more, one jersey less
ACOLS = (*COLS, ('GDQL', 15), ('Ughr', 1), ('yFSM', 2), ('kKYN', 1), ('ddOX', 7), ('opkv', 7), ('free', 2))
GCOLS = ('dXSB', 10), ('TtEM', 15), ('VhbR', 3), ('FccT', 7), ('vfEq', 14), ('Sgir', 15), ('jJpM', 5)
AFIELDS, GFIELDS = (tuple((tag, 3, sum(b for _t, b in cols[:i]), bits) for i, (tag, bits) in enumerate(cols)) for cols in (ACOLS, GCOLS))


def packed(fields, *values):
    return sum(value << f[2] for f, value in zip(fields, values)).to_bytes(12, 'little')


def full(team, number, kind, folder=0, order=0, art=None, light=0, default=0, free=0):
    return packed(AFIELDS, team - 1, number, kind, 2, folder, order, team - 1 if art is None else art, light, default, 1, folder, folder, free)


def gear(team, index, colour, art=None, era=0, folder=0, piece=0):
    return packed(GFIELDS, team, team if art is None else art + 1, era, folder, index, colour, piece)


BASE = [full(1, 0, 0, default=1, free=1), full(1, 1, 1, 1, 1, default=1), full(2, 0, 0, default=1), full(2, 1, 1, 1, 1, default=1),
        full(2, 4, 2, 7, 5, light=1, free=2), full(3, 0, 0), full(3, 1, 1, 1)]
GEAR = [gear(1, 0, 11), gear(2, 1, 21), gear(2, 2, 22, era=3, folder=8), gear(2, 3, 23, era=3, folder=9), gear(3, 4, 31)]


def world(monkeypatch, rows=BASE, colours=GEAR, room=(20, 20)):
    """A made-up roster whose tables take what is written: (world, {table: rows})."""
    held = {'xjgw': list(rows), 'hHbv': list(colours)}
    monkeypatch.setattr(codec, 'tables', lambda db: {
        tag: SimpleNamespace(tag=tag, fields=f, row_size=12, capacity=cap, count=len(held[tag]), rows=0)
        for tag, f, cap in (('xjgw', AFIELDS, room[0]), ('hHbv', GFIELDS, room[1]))})
    monkeypatch.setattr(jerseys, '_rows', lambda db, t: list(held[t.tag]))
    return SimpleNamespace(db='mine', _rewrite=held.__setitem__), held


def test_a_jersey_of_another_team_comes_with_its_gear_colours(monkeypatch):
    here, held = world(monkeypatch)
    jerseys.add(here, 1, 1, 2, 7, source=2)
    new = full(1, 2, 2, 7, 2, art=1, light=1, free=2)               # the row of the team it comes from, on this team
    assert held['xjgw'] == BASE[:2] + [new] + BASE[2:]              # sorted by team and number
    assert held['hHbv'] == [gear(1, 0, 11), gear(1, 1, 21, art=1), gear(1, 2, 22, art=1, era=3, folder=8), gear(2, 3, 21),
                            gear(2, 4, 22, era=3, folder=8), gear(2, 5, 23, era=3, folder=9), gear(3, 6, 31)]
    jerseys.remove(here, 1, 2, art=0)
    assert held == {'xjgw': BASE, 'hHbv': GEAR}


def test_added_gear_goes_to_the_same_piece_of_gear(monkeypatch):
    """The game sorts by team and piece. Rows a package has put in another order stay where they are."""
    colours = [gear(1, 0, 10, piece=1), gear(1, 1, 11, piece=3), gear(2, 2, 21, piece=0), gear(2, 3, 22, piece=1), gear(2, 4, 23, piece=2),
               gear(2, 5, 24, piece=3), gear(1, 6, 19, piece=1)]
    here, held = world(monkeypatch, colours=colours)
    jerseys.add(here, 1, 1, 2, 7, source=2)
    now = [(row.get('dXSB'), row.get('jJpM'), row.get('Sgir'), row.get('vfEq')) for row in map(Read, held['hHbv'])]
    assert now == [(1, 0, 21, 0), (1, 1, 10, 1), (1, 3, 11, 2), (1, 3, 24, 3), (2, 0, 21, 4), (2, 1, 22, 5), (2, 2, 23, 6), (2, 3, 24, 7),
                   (1, 1, 19, 8), (1, 1, 22, 9), (1, 2, 23, 10)]
    jerseys.remove(here, 1, 2, art=0)
    assert held == {'xjgw': BASE, 'hHbv': colours}


class Read:
    def __init__(self, row):
        self.v = int.from_bytes(row, 'little')

    def get(self, tag):
        return next(self.v >> f[2] & (1 << f[3]) - 1 for f in GFIELDS if f[0] == tag)


def test_a_team_that_never_had_an_away_jersey_can_lose_an_added_one(monkeypatch):
    rows = [*BASE[:5], full(3, 0, 0), full(3, 2, 2, 5)]
    here, held = world(monkeypatch, rows)
    jerseys.add(here, 3, 1, 2, 7, source=2)
    jerseys.remove(here, 3, 3, art=2)
    assert held == {'xjgw': rows, 'hHbv': GEAR}
    with pytest.raises(core.EditError, match='home or away'):
        jerseys.remove(here, 3, 0)


def test_a_number_of_the_players_own_does_not_hide_a_new_jersey(monkeypatch):
    here, held = world(monkeypatch)
    jerseys.add(here, 1, 1, 2, 7, source=2)
    game = {'xjgw': (AFIELDS, 12, BASE[:2] + [full(1, 2, 2, 9, 2)] + BASE[2:]), 'hHbv': (GFIELDS, 12, GEAR)}
    mine = {'xjgw': (AFIELDS, 12, held['xjgw']), 'hHbv': (GFIELDS, 12, held['hHbv'])}
    assert jerseys.compare(mine, game, {(1, 2)}) == {'new': [(1, 2)], 'gone': [], 'changed': []}
    before = list(held['xjgw'])
    jerseys.match(here, game, leave_out=[(1, 2)], keep=[(1, 2)])
    assert held['xjgw'] == before                                       # left out, and the player's own stays


def test_a_jersey_no_list_shows(monkeypatch):
    here, held = world(monkeypatch)
    jerseys.add(here, 1, 0, 2, 39, source=1, kind=6, light=True)
    assert held['xjgw'][2] == full(1, 2, 6, 39, 2, light=1, free=1) and held['hHbv'] == GEAR
    with pytest.raises(core.EditError, match='already has this jersey'):
        jerseys.add(here, 1, 0, 2, 39)


def test_the_games_list_gives_the_row_and_the_next_free_number(monkeypatch):
    here, held = world(monkeypatch)
    game = {'xjgw': (AFIELDS, 12, BASE[:2] + [full(1, 9, 2, 5, 3, light=1, free=3)] + BASE[2:]), 'hHbv': (GFIELDS, 12, GEAR)}
    jerseys.add(here, 1, 0, 2, 5, game=game)
    assert held['xjgw'][2] == full(1, 10, 2, 5, 2, light=1, free=3)     # 9 stays free for the game's own


@pytest.mark.parametrize('rows, room, team, why', [
    (BASE, (7, 20), 1, r'list of jerseys is full \(7\)'),
    (BASE, (20, 5), 1, 'list of gear colours is full'),
    (BASE, (20, 20), 9, 'has no jerseys in this roster'),
    ([full(1, 0, 0), full(1, 255, 1, 1, 1), *BASE[2:]], (20, 20), 1, 'no room for another'),
    ([full(1, 0, 0), full(1, 1, 1, 1, 255), *BASE[2:]], (20, 20), 1, 'no room for another'),
])
def test_no_room_changes_nothing(monkeypatch, rows, room, team, why):
    here, held = world(monkeypatch, rows, room=room)
    with pytest.raises(core.EditError, match=why):
        jerseys.add(here, team, 1, 2, 7, source=2)
    assert held == {'xjgw': rows, 'hHbv': GEAR}


def test_a_team_keeps_its_home_and_away_jersey(monkeypatch):
    here, held = world(monkeypatch)
    for number in (0, 1):
        with pytest.raises(core.EditError, match='home or away'):
            jerseys.remove(here, 1, number)
    with pytest.raises(core.EditError, match='does not have that jersey'):
        jerseys.remove(here, 1, 7)
    assert held['xjgw'] == BASE


def test_what_was_added_stays_when_the_list_follows_the_game(monkeypatch):
    here, held = world(monkeypatch)
    jerseys.add(here, 1, 1, 2, 7, source=2)
    before = {tag: list(rows) for tag, rows in held.items()}
    game = {'xjgw': (AFIELDS, 12, BASE), 'hHbv': (GFIELDS, 12, GEAR)}
    assert jerseys.match(here, game, keep=[(1, 2)])[1] == [] and held == before             # nothing new in the game
    game['xjgw'] = (AFIELDS, 12, BASE[:2] + [full(1, 2, 2, 9, 2)] + BASE[2:])                   # its number is the game's now
    jerseys.match(here, game, keep=[(1, 2)])
    assert held['xjgw'][2:4] == [full(1, 2, 2, 9, 2), full(1, 3, 2, 7, 2, art=1, light=1, free=2)] and held['hHbv'] == before['hHbv']
    game['xjgw'] = (AFIELDS, 12, BASE[:2] + [full(1, 5, 2, 7, 2, art=1)] + BASE[2:])            # the game lists the jersey itself
    jerseys.match(here, game, keep=[(1, 3)])
    assert held['xjgw'] == game['xjgw'][2]
    jerseys.match(here, {**game, 'xjgw': (AFIELDS, 12, BASE)})
    assert held == {'xjgw': BASE, 'hHbv': GEAR}


def test_an_added_jersey_does_not_turn_arizona_into_utah(monkeypatch):
    from overtime_roster.app.utah_colours import pick_lists
    here, held = world(monkeypatch)
    stock, utah = ({'xjgw': (AFIELDS, 12, BASE), 'hHbv': (GFIELDS, 12, GEAR[:-1] + [last])} for last in (GEAR[-1], gear(3, 4, 99)))
    jerseys.add(here, 1, 1, 2, 7, source=2)
    mine = {'xjgw': (AFIELDS, 12, held['xjgw']), 'hHbv': (GFIELDS, 12, held['hHbv'])}
    assert pick_lists(mine, stock, utah) is stock and pick_lists(utah, stock, utah) is utah


def test_adding_and_removing_on_a_real_roster(roster):
    """One step for Undo each, sorted, saved, opened again and sound; no other table is touched."""
    before = bytes(roster._db)
    lists = roster.jersey_lists()
    had, art = {jerseys.key(e): e for e in jerseys.entries(lists)}, jerseys.arts(before)
    if 'art' not in next(iter(had.values())):
        pytest.skip('an older list')
    assert all(e['art'] == art[e['team']] for e in had.values() if e['team'] <= 32)      # Vegas and Seattle too
    theirs = next(e for e in had.values() if e['team'] == 28 and e['kind'] not in jerseys.ALWAYS)
    made = roster.add_jersey(3, theirs['art'], theirs['era'], theirs['folder'], source=28, game=lists, name='Boston Bruins')
    assert made['changed'] and made['message'] == 'Boston Bruins: a jersey added.'
    assert set(codec.changed_tables(before, bytes(roster._db))) == {'xjgw', 'hHbv'}
    now = jerseys.entries(roster.jersey_lists())
    assert [jerseys.key(e) for e in now] == sorted(jerseys.key(e) for e in now)
    mine, = [e for e in now if jerseys.key(e) not in had]
    assert mine['team'] == 3 and jerseys.look(mine) == jerseys.look(theirs) and mine['style'] == 1 + max(s for t, s in had if t == 3)
    gear_ = jerseys._Table(*roster.jersey_lists()['hHbv'])
    places = [(gear_.get(r, 'dXSB'), gear_.get(r, 'jJpM')) for r in gear_.rows]
    old = jerseys._Table(*lists['hHbv'])
    assert jerseys._numbered(gear_) and places == sorted(places)            # as the game keeps it
    here, theirs = ([t.put(r, vfEq=0) for r in t.rows] for t in (gear_, old))
    rest = iter(here)
    assert len(here) > len(theirs) and all(r in rest for r in theirs)       # what was there is there, in its order
    folder = roster.folder
    roster.save()
    helpers.sound(folder)
    again = core.open_folder(folder)
    assert jerseys.entries(again.jersey_lists()) == now
    again.remove_jersey(3, mine['style'], art=art[3])
    assert again.jersey_lists() == lists
    again.undo()
    assert jerseys.entries(again.jersey_lists()) == now
    roster.undo()
    assert bytes(roster._db) == before
