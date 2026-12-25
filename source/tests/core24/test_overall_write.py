"""Writing an overall on a made-up world (no save needed): players.write_overall, players.edit, franchise_fix."""
import random

import pytest

from nhl24_core import overall, players
from test_centre_ice_raw import FakeWorld


class CardWorld(FakeWorld):
    """FakeWorld with the bio, club and ability calls a card edit reads."""
    def __init__(self, specs):
        super().__init__(specs)
        self._bio = {}

    def bio(self, w, tag):
        return self._bio.get((w, tag), {'ypBQ': 20, 'sNZW': 80, 'qFnd': 100, 'JKLp': 0, 'Kswi': 0}.get(tag, 0))

    def set_bio(self, w, tag, value):
        self._bio[(w, tag)] = value

    def club_row(self, w):
        return None

    def ability_tags(self):
        return ['JGFa']

    def last(self, w):
        return self._p[w]['last']

    def team_name(self, number):
        return 'Team'


def world_with(pos, rnd=0, overall_=70, group_attrs=None):
    spec = {'id': 1, 'pos': pos, 'overall': overall_}
    w = CardWorld([spec])
    r = random.Random(rnd)
    for key, tag in players.tags(w.group(1)).items():
        w.set_rating(1, tag, r.randint(55, 85))
    w.set_rating(1, 'hFLF', overall_)
    return w


SMALL = ('faceoffs', 'fightingSkill', 'discipline', 'aggression')


@pytest.mark.parametrize('pos', ['LW', 'RW'])
@pytest.mark.parametrize('target', [60, 75, 88])
def test_a_winger_keeps_faceoffs_and_the_small_traits(pos, target):
    w = world_with(pos)
    before = players.attrs_of(w, 1)
    got = players.write_overall(w, 1, target)
    after = players.attrs_of(w, 1)
    assert got == target == w.overall(1) == players.franchise_overall(w, 1)
    assert all(after[k] == before[k] for k in SMALL)
    assert any(after[k] != before[k] for k in after)


def test_a_centre_may_move_faceoffs_only_by_weight_and_goalies_keep_small_traits():
    assert 'faceoffs' not in overall.default_movable('F', 'C')      # weight 0.004: too small to be worth moving
    assert 'faceoffs' not in overall.default_movable('D', 'LD')
    assert all(overall.POSITIVE['F'][k] >= overall.MIN_MOVE for k in overall.default_movable('F', 'C'))
    w = world_with('G')
    before = players.attrs_of(w, 1)
    players.write_overall(w, 1, 82)
    after = players.attrs_of(w, 1)
    assert w.overall(1) == 82 and after['pokeCheck'] == before['pokeCheck']
    assert after['puckplayingFrequency'] == before['puckplayingFrequency']


def test_legend_cards_at_the_clamp_are_not_flagged():
    w = world_with('C', overall_=96)
    for tag in players.tags('F').values():
        w.set_rating(1, tag, 99)
    assert players.franchise_overall(w, 1) == 99 and w.overall(1) == 96
    assert players.franchise_check(w) == []
    w.set_rating(1, 'hFLF', 90)                                      # a hand-edited 90 on those attributes is still flagged
    assert [r['id'] for r in players.franchise_check(w)] == [1]
    low = world_with('C', overall_=60)
    assert [r['id'] for r in players.franchise_check(low)] == [1]    # not at the clamp: flagged as before


# --- players.edit -----------------------------------------------------------------------------------------------
def test_edit_attributes_only_writes_the_overall_they_give():
    w = world_with('LW')
    said = players.edit(w, 1, {'speed': 40})
    assert w.overall(1) == players.franchise_overall(w, 1) and w.overall(1) < 70
    assert any(s.startswith('Overall 70 -> ') for s in said)


def test_edit_overall_only_moves_the_attributes():
    w = world_with('LW')
    before = players.attrs_of(w, 1)
    bio = dict(w._bio)
    said = players.edit(w, 1, {'overall': 80})
    assert w.overall(1) == 80 == players.franchise_overall(w, 1)
    assert players.attrs_of(w, 1) != before and w._bio == bio
    assert 'Ratings moved to give overall 80' in said


def test_edit_both_writes_what_the_attributes_give_and_says_so():
    w = world_with('LW')
    said = players.edit(w, 1, {'speed': 40, 'overall': 95})
    got = players.franchise_overall(w, 1)
    assert got != 95 and w.overall(1) == got
    assert any('typed overall 95 would not hold in Franchise' in s for s in said)
    # history records the real result, never the typed overall as a change
    assert not any(s.startswith('Overall 70 -> 95') or s == 'Overall 95' for s in said)
    assert f'Overall 70 -> {got}' in said and not any('-> 95' in s for s in said)


def test_edit_nothing_changes_nothing():
    w = world_with('D')
    before = (players.attrs_of(w, 1), w.overall(1))
    assert players.edit(w, 1, {'overall': 70}) == []
    assert (players.attrs_of(w, 1), w.overall(1)) == before


def test_write_overall_for_every_group_hits_the_target():
    for pos in ('C', 'RW', 'LD', 'G'):
        for target in (50, 72, 90):
            w = world_with(pos, rnd=3)
            assert players.write_overall(w, 1, target) == target
            assert w.overall(1) == players.franchise_overall(w, 1) == target


# --- Roster.franchise_fix, on a made-up world ------------------------------------------------------------------
def test_franchise_fix_fixes_the_flagged_once_and_leaves_the_rest():
    from nhl24_core.roster import Roster
    spec = [{'id': i, 'pos': 'LW' if i % 2 else 'D', 'overall': 70} for i in range(1, 7)]
    w = CardWorld(spec)
    for i in range(1, 7):
        for tag in players.tags(w.group(i)).values():
            w.set_rating(i, tag, 60 + i)
        w.set_rating(i, 'hFLF', players.franchise_overall(w, i))
    w.set_rating(2, 'hFLF', w.overall(2) + 8)                      # two cards that no longer match their attributes
    w.set_rating(5, 'hFLF', w.overall(5) - 6)
    stored = {2: w.overall(2), 5: w.overall(5)}
    rest = {i: (w.overall(i), players.attrs_of(w, i)) for i in (1, 3, 4, 6)}
    r = Roster.__new__(Roster)
    r._world, r._who = w, lambda i: i
    r._edit = lambda kind, work: dict(zip(('message', 'changes', 'players'), work(w)))
    first = r.franchise_fix()
    assert first['players'] == [2, 5] and not players.franchise_check(w)
    assert {i: w.overall(i) for i in stored} == stored
    assert all((w.overall(i), players.attrs_of(w, i)) == v for i, v in rest.items())
    assert r.franchise_fix()['players'] == []                      # a second call finds nothing to do
    w.set_rating(2, 'hFLF', 99)
    r.franchise_fix(keep='attributes')
    assert w.overall(2) == players.franchise_overall(w, 2)


# --- prospect_update uses the player's own group -----------------------------------------------------------------
def _result(group, targets=None, ovr=60):
    return {'group': group, 'projected_current_ovr': ovr, 'attribute_targets': targets,
            'potential_tier': {'code': 3}, 'potential_letter': {'raw_field_value': 4, 'value': 'B'},
            'player_type': {'raw_field_value': 1, 'code': 1}}


def test_a_winger_the_model_calls_a_defenceman_gets_the_forward_formula():
    from nhl24_core import prospect_update as pu
    w = world_with('LW')
    result = _result('D', {'defensiveAwareness': 80, 'offensiveAwareness': 55, 'puckControl': 50}, ovr=66)
    attrs, achieved = pu._solved(w, 1, result)
    assert achieved == 66 and overall.value('F', attrs) == 66          # what Franchise works out for a forward


def test_a_goalie_with_a_skater_result_does_not_raise():
    from nhl24_core import prospect_update as pu
    w = world_with('G')
    before = players.attrs_of(w, 1)
    attrs, achieved = pu._solved(w, 1, _result('F', {'offensiveAwareness': 70, 'faceoffs': 70}))
    assert attrs == before and achieved == overall.value('G', before)    # skater-only keys are dropped


def test_a_prospect_without_attribute_targets_is_written_through_write_overall():
    from nhl24_core import prospect_update as pu
    w = world_with('RW')
    w.fields = {'ubPc': ()}
    w.set_style = lambda i, style: w.set_rating(i, 'QgFs', style)
    pu._write_prospect(w, 1, {}, _result('F', None, ovr=64), {})
    assert w.overall(1) == 64 == players.franchise_overall(w, 1)


@pytest.mark.parametrize('pos', ['C', 'LW', 'RW', 'LD', 'RD'])
def test_the_prospect_update_keeps_the_small_traits_of_an_existing_player(pos):
    from nhl24_core import prospect_update
    w = world_with(pos, overall_=60)
    before = players.attrs_of(w, 1)
    group = w.group(1)
    result = {'attribute_targets': {k: 70 for k in players.tags(group)}, 'projected_current_ovr': 78}
    attrs, achieved = prospect_update._solved(w, 1, result)
    kind = overall.kind_of(group)
    assert achieved == overall.value(kind, attrs) == 78
    small = [k for k in attrs if k not in overall.default_movable(kind, w.position(1))]
    assert small and all(attrs[k] == before[k] for k in small)
    assert all(attrs[k] == before[k] for k in SMALL)

