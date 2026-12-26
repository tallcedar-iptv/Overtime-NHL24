"""Rights mode (`rights=True`): drafted, unsigned players are written as their NHL club's prospects instead of going back
into the game's first draft. Off by default. The tests on a real roster are skipped without OT24_TEST_SAVES."""
import copy
import json
import os
import shutil

import pytest

from nhl24_core import players, prospect_board as pb, prospect_data, prospect_update as pu, timeshift as ts
from nhl24_core.world import CODES, NUMBERS
from test_timeshift import BITS, FakeWorld, HAGE, REFS, refs_with, roster

META = {'target_year': 2027, 'rights': True}
TAGS = ('YKzW', 'vgWu', 'ccjU', 'tTfW', 'dbBW', 'oENT', 'GowQ', 'BQVU')


@pytest.fixture(scope='module')
def plans():
    return pu.load_plan(), pu.load_plan(rights=True)


def _named(plan, name):
    return next(e for e in plan['entries'] if e['prospect']['identity']['name'] == name)


def _text(x):
    return json.dumps(x, sort_keys=True, default=str)


# --- the plan ------------------------------------------------------------------------------------------------------------
def test_it_is_off_by_default(plans):
    off, _on = plans
    assert 'rights' not in off and _text(off) == _text(pu.load_plan(rights=False))
    drafted = _named(off, 'Dean Letourneau')
    bio = pu._desired_bio(drafted['prospect'], drafted['result'], {'target_year': 2027})
    assert [bio[t] for t in TAGS] == [124, 0, 0, 0, 0, 0, 0, 1]             # in the 2024 draft, nobody's


def test_on_only_the_drafted_players_change_and_get_their_own_draft(plans):
    off, on = plans
    assert [e['prospect'] for e in on['entries']] == [e['prospect'] for e in off['entries']]      # same players
    assert [_text(e) for e in on['entries'] if not pu._is_drafted(e['prospect'])] == [
        _text(e) for e in off['entries'] if not pu._is_drafted(e['prospect'])]
    assert not any('draft_bump' in e for e in on['entries']) and any('draft_bump' in e for e in off['entries'])
    kept = 0
    for e in on['entries']:
        p, r = e['prospect'], e['result']
        was, now = pu._desired_bio(p, r, {'target_year': 2027}), pu._desired_bio(p, r, META)
        if p['status']['roster_status'] != 'drafted_amateur':
            assert now == was
            continue
        kept += 1
        d = p['status']['draft']
        assert now['YKzW'] == d['year'] - 1900 - 3 < 124
        assert CODES[now['dbBW']] == CODES[now['vgWu']] == d['team']
        assert (now['ccjU'], now['tTfW']) == (d['round'], d['overall'])
        assert (now['oENT'], now['GowQ'], now['BQVU']) == (now['YKzW'] + 1, 1, 0)
        assert {k: v for k, v in now.items() if k not in TAGS} == {k: v for k, v in was.items() if k not in TAGS}
        assert now['VrPQ'] == 0                                             # its meaning is unknown: never written
    assert kept == 80


def test_letourneau_is_a_boston_prospect_and_not_on_the_2024_board(plans):
    e = _named(plans[1], 'Dean Letourneau')
    bio = pu._desired_bio(e['prospect'], e['result'], META)
    assert (bio['YKzW'], bio['vgWu'], bio['ccjU'], bio['tTfW'], bio['dbBW']) == (121, NUMBERS['BOS'], 1, 25, 3)


def test_the_pick_written_is_the_overall_one(plans):
    e = _named(plans[1], 'Adam Goljer')                                     # round 2, the 17th pick in it, 49th overall
    assert pu._desired_bio(e['prospect'], e['result'], META)['tTfW'] == 49


def test_the_board_order_leaves_them_out(plans):
    off, on = plans
    board = {'certainty': pb.CERTAINTY}
    both = pu.load_plan(board=board, rights=True)
    assert [e['prospect']['prospect_id'] for e in both['entries']] == [e['prospect']['prospect_id'] for e in on['entries']]
    drafted = {e['prospect']['prospect_id'] for e in on['entries'] if pu._is_drafted(e['prospect'])}
    assert both['board']['log'] and not drafted & {x['prospect_id'] for x in both['board']['log']}
    for a, b in zip(on['entries'], both['entries']):
        if a['prospect']['prospect_id'] in drafted:
            assert a['result'] == b['result']                               # the model's own ratings
    assert drafted & {x['prospect_id'] for x in pu.load_plan(board=board)['board']['log']}      # with it off they are in


# --- a row the data does not say enough for ------------------------------------------------------------------------------
def _hage(**draft):
    p = copy.deepcopy(HAGE)
    p['status']['draft'].update(draft)
    return p


@pytest.mark.parametrize('draft, says', [
    ({'team': 'QUE'}, '"QUE" is not an NHL club'), ({'team': None}, 'does not say which NHL club'),
    ({'team': 'ALL'}, '"ALL" is not an NHL club'), ({'year': None}, "draft's year"),
    ({'round': 2, 'overall': None}, "draft's overall pick"), ({'round': None}, "draft's round"),
    ({'year': 2027}, 'not before the 2027 draft')])
def test_an_unusable_draft_is_refused_in_plain_words(draft, says):
    with pytest.raises(pu.EditError, match=says):
        pu._desired_bio(_hage(**draft), {'group': 'F'}, META)
    assert pu._desired_bio(_hage(**draft), {'group': 'F'}, {'target_year': 2027})['YKzW'] == 124    # off: as before


def test_in_the_first_round_the_pick_is_the_overall_one():
    assert pu._desired_bio(_hage(round=1, pick=21, overall=None), {'group': 'F'}, META)['tTfW'] == 21


# --- on a small roster: the list and the time shift --------------------------------------------------------------------
class World(FakeWorld):
    """The time shift's stand-in with the fields the update writes."""
    def __init__(self):
        super().__init__()
        for tag in (*pu.PROSPECT_TAGS, *players.BLANK):
            self.fields['ubPc'].setdefault(tag, (tag, 0, 0, 16))


def _world(back=0):
    w = World()
    src = roster(back)
    w._bio, w._names, w.rated, w._ratings = src._bio, src._names, src.rated, src._ratings
    return w


def _hage_row(w, back, born_back):
    """Michael Hage as rights mode writes him; `born_back`: how far his birth date is moved."""
    born = ts.shift_date(HAGE['identity']['birth_date'], -born_back)
    w.add(50, 'Michael', 'Hage', born, club=120, age_year=int(born[:4]) + 27 - 1900)
    p = {**HAGE, 'identity': {**HAGE['identity'], 'birth_date': born}}
    for tag, value in pu._desired_bio(p, {'group': 'F'}, META).items():
        if tag not in ('first', 'last'):
            w._bio[50][tag] = value


def test_an_unknown_club_leaves_out_that_player_only(monkeypatch):
    seed = prospect_data.load_dataset()
    data = {**seed, 'prospects': [_hage(team='QUE'), next(p for p in seed['prospects']
                                                           if p['identity']['name'] == 'Dean Letourneau')]}
    w = _world()
    w.add(50, 'Michael', 'Hage', HAGE['identity']['birth_date'], club=120, draft=124)
    w.add(51, 'Dean', 'Letourneau', '2006-02-21', club=121, draft=124)
    data['prospects'][1] = copy.deepcopy(data['prospects'][1])
    data['prospects'][1]['identity']['birth_date'] = '2006-02-21'
    monkeypatch.setattr(pu, '_keeps', lambda club, born: True)
    plan = pu.preview(w, dataset=data, rights=True)
    hage, dean = plan['changes']
    assert hage['action'] == 'skip' and '"QUE" is not an NHL club' in hage['reason']
    assert dean['action'] == 'update' and 'prospect (drafted 2024, round 1, pick 25)' in dean['text']
    assert 'draft class' not in dean['text']
    assert plan['rights'] == {'kept': 1} and plan['per_class'] == [] and plan['draft_classes'] == []
    assert any(n.startswith('1 drafted, unsigned player kept with his NHL club') for n in plan['notes'])
    off = pu.preview(w, dataset=data)
    assert 'rights' not in off and [c['count'] for c in off['per_class']] == [2]
    assert all(c['action'] == 'update' and 'draft class 2024' in c['text'] for c in off['changes'])


def _of(w, *tags):
    return tuple(w.bio(50, t) for t in tags)


def test_ages_after_the_prospects_do_not_move_his_draft_twice():
    w, refs = _world(0), REFS + refs_with(HAGE)
    del w._bio[9]                                   # born on 29 February with no known date: comes back as the 28th
    _hage_row(w, 0, 3)
    start = copy.deepcopy(w._bio)
    assert ts._rights_made(w, 50) and _of(w, 'YKzW', 'oENT') == (121, 122)
    ts.apply(w, ts.plan(w, 3, refs=refs))
    assert _of(w, 'YKzW', 'oENT') == (121, 122) and players.birth(w, 50) == ts.shift_date(HAGE['identity']['birth_date'], -3)
    ts.apply(w, ts.plan(w, 0, refs=refs))                                    # back to real dates: he stays on the game's
    assert w._bio == start


def test_ages_first_and_back_leaves_him_on_the_games_calendar():
    w, refs = _world(3), REFS + refs_with(HAGE)
    _hage_row(w, 3, 3)
    assert not ts.plan(w, 3, refs=refs)['changes']
    ts.apply(w, ts.plan(w, 0, refs=refs))
    assert w.bio(1, 'YKzW') == 115 and _of(w, 'YKzW', 'oENT') == (121, 122)


@pytest.mark.parametrize('back', [0, 3])
def test_a_roster_update_puts_him_back_exactly(back):
    w, refs, seen = _world(back), REFS + refs_with(HAGE), []
    _hage_row(w, back, 3)
    start = copy.deepcopy(w._bio)
    ts.run_on_real_calendar(w, lambda world: seen.append((players.birth(world, 50), world.bio(50, 'YKzW'))), refs=refs)
    assert seen == [(HAGE['identity']['birth_date'], 124)]                   # the update sees his real dates and draft
    assert w._bio == start


def test_one_nobody_has_a_birth_date_for_is_never_moved():
    w = _world(0)
    _hage_row(w, 0, 3)
    for part in (w._bio, w._names, w.rated, w._ratings):
        part[45000] = part.pop(50)                                           # a made player, from a CSV that is gone
    assert ts.added_shifted(w, 45000, players.birth(w, 45000))
    assert 45000 not in {c['id'] for c in ts.plan(w, 3, refs=REFS)['changes']}


def test_a_drafted_player_of_the_games_own_is_moved_as_before():
    w, refs = _world(0), REFS + refs_with(HAGE)
    w.add(50, 'Michael', 'Hage', HAGE['identity']['birth_date'], club=120, draft=124, drafted=True)
    assert not ts._rights_made(w, 50)
    ts.apply(w, ts.plan(w, 3, refs=refs))
    assert w.bio(50, 'YKzW') == 121
    ts.apply(w, ts.plan(w, 0, refs=refs))
    assert w.bio(50, 'YKzW') == 124


def test_the_stand_in_has_the_fields_it_needs():
    assert set(BITS) <= set(World().fields['ubPc']) and set(TAGS) <= set(World().fields['ubPc'])


# --- on a real roster ----------------------------------------------------------------------------------------------------
def test_rights_on_a_real_slot(real_slot, savedata):
    from nhl24_core import open_slot
    dst = savedata / os.path.basename(real_slot)
    shutil.copytree(real_slot, dst)
    r = open_slot(str(savedata), dst.name)
    w = r._world
    clubs = {n: [row['XSWT'] for row in w.teams.get(n, ())] for n in range(1, 69)}
    others = {p: tuple(w.bio(p, t) for t in TAGS) for p in w.named()}
    made = {}

    def work(world):
        made['plan'] = plan = pu.preview(world, rights=True)
        made['res'] = res = pu.apply(world, plan)
        return 'Prospects.', [], res['ids']
    before = bytes(w.db)
    r._edit('prospects', work)
    w, plan, res = r._world, made['plan'], made['res']
    assert not res['failed'] and plan['rights']['kept'] > 50
    kept = {c['id']: c for c in plan['changes'] if c['action'] in ('add', 'update') and pu._is_drafted(c['prospect'])}
    assert len(kept) == plan['rights']['kept'] - sum(c['action'] == 'same' for c in plan['changes'])
    for p, c in kept.items():
        d = c['prospect']['status']['draft']
        assert (w.bio(p, 'YKzW'), CODES[w.bio(p, 'dbBW')], CODES[w.bio(p, 'vgWu')]) == (d['year'] - 1903, d['team'], d['team'])
        assert (w.bio(p, 'ccjU'), w.bio(p, 'tTfW')) == (d['round'], d['overall'])
        assert w.club(p) > 68 and w.club_row(p) is not None and ts._rights_made(w, p)
    dean = next(p for p in kept if w.last(p) == 'Letourneau')
    assert w.bio(dean, 'dbBW') == 3 and w.bio(dean, 'YKzW') == 121
    # no NHL or AHL roster changed, and nobody else got a club, a draft or a rights club
    assert clubs == {n: [row['XSWT'] for row in w.teams.get(n, ())] for n in range(1, 69)}
    assert all(tuple(w.bio(p, t) for t in TAGS) == was for p, was in others.items() if p not in res['ids'])
    assert all(w.bio(p, 'YKzW') >= 124 and not w.bio(p, 'dbBW') for p in res['ids'] if p not in kept)
    assert not players.franchise_check(w, res['ids'])
    again = pu.preview(w, rights=True)
    assert again['counts']['add'] == again['counts']['update'] == 0
    # off again: the same players go back into the draft, nobody is added twice
    off = pu.preview(w)
    assert off['counts']['add'] == 0 and {c['id'] for c in off['changes'] if c['action'] == 'update'} == set(kept)
    # ages on top, then both undone: his draft year is moved once, and every byte comes back
    ts.apply_to_roster(r, 3, prospects=False, assume_current=0, message=lambda out: 'Ages.')
    assert r._world.bio(dean, 'YKzW') == 121
    ts.apply_to_roster(r, 0, assume_current=3)
    assert r._world.bio(dean, 'YKzW') == 121 and ts.default_offset() == ts.detect(
        r._world, ts.default_references())['rows'][dean]
    for _ in range(3):
        r.undo()
    r._world.flush()
    assert bytes(r._world.db) == before


def test_rights_after_the_ages_on_a_real_slot(real_slot, savedata):
    from nhl24_core import open_slot
    dst = savedata / os.path.basename(real_slot)
    shutil.copytree(real_slot, dst)
    r = open_slot(str(savedata), dst.name)
    before = bytes(r._world.db)
    ts.apply_to_roster(r, 3, prospects=False, assume_current=0, message=lambda out: 'Ages.')

    def work(world):
        res = pu.apply(world, ts.app_prospects_preview(world, rights=True))
        return 'Prospects.', [], res['ids']
    r._edit('prospects', work)
    w = r._world
    dean = next(p for p in w.named() if (w.first(p), w.last(p)) == ('Dean', 'Letourneau'))
    assert w.bio(dean, 'YKzW') == 121 and w.bio(dean, 'dbBW') == 3
    assert not [c for c in ts.plan(w, 3, refs=ts.default_references())['changes'] if c['id'] == dean]
    r.undo()
    r.undo()
    r._world.flush()
    assert bytes(r._world.db) == before
