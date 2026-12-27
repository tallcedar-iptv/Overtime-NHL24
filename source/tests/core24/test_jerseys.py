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
    assert bytes(roster._db) == before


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
