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
