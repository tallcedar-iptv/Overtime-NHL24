"""Centre Ice ratings: proven overall formula, attribute mapping, offline engine checks and no-ratings-file runtime guard."""
import json
import os
import pathlib
import re

import pytest

import nhl24_core as core
from nhl24_core import centre_ice as ci, players
from nhl24_core.errors import EditError

SNAP = os.environ.get('OT24_CI_SNAPSHOT', '')
ROOT = pathlib.Path(__file__).parents[2]


# --- formula and constants -------------------------------------------------------------------------------------------
def test_overall_formula():
    assert ci.ROLE_WEIGHTS['F'] == {'shoot': 16, 'puck': 16, 'sense': 16, 'skate': 20, 'physical': 10, 'defense': 22}
    assert ci.ROLE_WEIGHTS['D'] == {'shoot': 9, 'puck': 11, 'sense': 10, 'skate': 11, 'physical': 9, 'defense': 50}
    assert ci.ROLE_WEIGHTS['G'] == {'reflex': 60, 'control': 20, 'athletics': 20}
    assert ci.OFFSET == 30 and (ci.OVERALL_MIN, ci.OVERALL_MAX) == (40, 99)
    assert ci.overall_of('F', {'shoot': 80, 'puck': 70, 'sense': 90, 'skate': 85, 'physical': 60,
                               'defense': 75}) == 78
    assert ci.overall_of('D', {'shoot': 90, 'puck': 85, 'sense': 80, 'skate': 75, 'physical': 70,
                               'defense': 60}) == 70
    assert ci.overall_of('G', {'reflex': 90, 'control': 80, 'athletics': 70}) == 84


def test_overall_of_clip():
    assert ci.overall_of('F', {k: 1 for k in ci.SKATER_GROUPS}) == 40
    assert ci.overall_of('G', {k: 1 for k in ci.GOALIE_GROUPS}) == 40
    assert ci.overall_of('F', {k: 99 for k in ci.SKATER_GROUPS}) == 99
    assert ci.overall_of('G', {k: 99 for k in ci.GOALIE_GROUPS}) == 99


def test_overall_validation_messages():
    with pytest.raises(EditError, match='The player kind must be F, D or G.'):
        ci.overall_of('X', {})
    for bad in ({'shoot': 80}, {'shoot': 0, 'puck': 80, 'sense': 80, 'skate': 80, 'physical': 80, 'defense': 80},
                {'shoot': True, 'puck': 80, 'sense': 80, 'skate': 80, 'physical': 80, 'defense': 80},
                {'shoot': 80.0, 'puck': 80, 'sense': 80, 'skate': 80, 'physical': 80, 'defense': 80}):
        with pytest.raises(EditError, match='The group ratings must be whole numbers from 1 to 99.'):
            ci.overall_of('F', bad)


# --- attribute mapping ----------------------------------------------------------------------------------------------
def test_attribute_mapping_covers_all_attributes_once():
    assert set(ci.SKATER_ATTR_OFFSET) == set(players.tags('F'))
    assert set(ci.GOALIE_ATTR_OFFSET) == set(players.tags('G'))
    targets, labels = ci.attribute_targets('F', 'C', {'shoot': 80, 'puck': 80, 'sense': 80, 'skate': 80,
                                                      'physical': 80, 'defense': 80})
    assert set(targets) == set(players.tags('F'))
    assert len(targets) == len(set(targets)) == 25
    assert set(labels) == set(players.tags('F'))
    winger, _ = ci.attribute_targets('F', 'LW', {'shoot': 80, 'puck': 80, 'sense': 80, 'skate': 80,
                                                 'physical': 80, 'defense': 80})
    assert set(winger) == set(players.tags('F')) - {'faceoffs'}
    assert len(winger) == 24
    goal, _ = ci.attribute_targets('G', 'G', {'reflex': 90, 'control': 80, 'athletics': 70})
    assert set(goal) == set(players.tags('G')) and len(goal) == 19
    assert goal['vision'] == 85
    assert goal['glovesideHigh'] == goal['fiveHole'] == 90
    assert goal['reboundControl'] == 80 and goal['speed'] == 70
    low, _ = ci.attribute_targets('F', 'C', {k: 1 for k in ci.SKATER_GROUPS})
    high, _ = ci.attribute_targets('F', 'C', {k: 99 for k in ci.SKATER_GROUPS})
    assert min(low.values()) == 1 and max(high.values()) == 99
    assert low['fightingSkill'] == 1 and high['slapshotPower'] == 99


def test_goalie_attributes_cover_every_goalie_tag():
    goal, _ = ci.attribute_targets('G', 'G', {'reflex': 90, 'control': 80, 'athletics': 70})
    assert set(goal) == set(players.tags('G'))
    changed = {key: value for key, value in goal.items()}
    for key in ('fiveHole', 'reboundControl', 'sticksideHigh', 'breakaway', 'vision', 'angles'):
        assert key in changed
    assert changed['vision'] == 85 and changed['sticksideHigh'] == 90


# --- raw-stat engine helpers ----------------------------------------------------------------------------------------
def test_estimate_groups_reports_missing_sources():
    assert ci.estimate_groups({})[0] is None and ci.estimate_groups({})[1]
    for stats in ({}, None, {'gamesPlayed': 82, 'points': 80}, {'moneypuck': {'xGoals': 1}, 'edge': {}}):
        groups, reason = ci.estimate_groups(stats)
        assert groups is None and reason
    for rec in ({'role': 'F', 'gp': 82, 'start': 80}, {'role': 'D', 'gp': 0, 'start': 70},
                {'role': 'G', 'gp': 40, 'start': 80}):
        groups, reason = ci.estimate_groups(rec)
        assert groups is None and reason


# --- no ratings.json / no ratings-file feed in runtime code ---------------------------------------------------------
def test_ratings_file_is_not_exposed_or_read_by_runtime_code():
    assert not hasattr(core, 'load_ratings_feed')
    assert not hasattr(ci, 'load_ratings_feed')
    assert not hasattr(ci, 'plan_feed')
    names = ('centre_ice.py', 'ratings_model.py', 'ratings_constants.py', 'roster.py', 'update.py', '__init__.py', 'sources.py')
    text = '\n'.join((ROOT / 'nhl24_core' / n).read_text(encoding='utf-8') for n in names)
    text += (ROOT / 'overtime_roster' / 'app' / 'rosterupdate_ctl.py').read_text(encoding='utf-8')
    text += (ROOT / 'overtime_roster' / 'web' / 'js' / 'tabs' / 'patch.js').read_text(encoding='utf-8')
    for bad in ('ratings.json', 'ratings file', 'Ratings file', 'load_ratings_feed', 'plan_feed',
                'preview_ratings_feed', 'apply_ratings_feed', 'preview_centre_ice_raw', 'rosterupdate_ci',
                'cifeed', 'rosterupdate_feed'):
        assert bad not in text, bad
    assert 'rosterupdate_ci' not in (ROOT / 'overtime_roster' / 'app' / 'rosterupdate_ctl.py').read_text(encoding='utf-8')


# --- external snapshot check of the formula (not committed; skipped unless OT24_CI_SNAPSHOT is set) -----------------
@pytest.mark.skipif(not SNAP, reason='OT24_CI_SNAPSHOT is not set')
def test_snapshot_formula_check():
    """Dev only: the proven formula against an external ratings copy.  Nothing of it is read by the app."""
    rows = json.loads((pathlib.Path(SNAP) / 'ratings.json').read_bytes().decode('utf-8'))
    assert isinstance(rows, list) and len(rows) == 799
    errors = []
    for row in rows:
        diff = row['ovr'] - ci.overall_of(row['role'], row['groups'])
        errors.append(diff)
        assert abs(diff) <= 1
        saturated = max(row['groups'].values()) == 99
        if row['role'] == 'G' or not saturated:
            assert diff == 0
    assert errors.count(0) == 791 and errors.count(1) == 8 and errors.count(-1) == 0


# --- attribute profile kept through the group mapping ---------------------------------------------------------------
def _sniper_card():
    card, _ = ci.attribute_targets('F', 'C', {g: 85 for g in ci.SKATER_GROUPS}, keep=0)
    card = dict(card)
    card.update(wristshotAccuracy=95, wristshotPower=92, slapshotAccuracy=78, slapshotPower=80,
                fightingSkill=40, strength=88)
    return card


def test_flat_mapping_without_current_card_is_unchanged():
    groups = {'shoot': 80, 'puck': 81, 'sense': 82, 'skate': 83, 'physical': 84, 'defense': 85}
    flat, _ = ci.attribute_targets('F', 'C', groups)
    for key, value in flat.items():
        assert value == ci._clip_attr(groups[ci._SKATER_ATTR_GROUP[key]] + ci.SKATER_ATTR_OFFSET[key])
    assert ci.attribute_targets('F', 'C', groups, _sniper_card(), keep=0)[0] == flat


def test_profile_is_kept_and_group_means_are_unchanged():
    card = _sniper_card()
    groups = {'shoot': 88, 'puck': 84, 'sense': 84, 'skate': 84, 'physical': 80, 'defense': 80}
    out, _ = ci.attribute_targets('F', 'C', groups, card)
    assert out['wristshotAccuracy'] > out['slapshotAccuracy']
    assert out['wristshotPower'] > out['slapshotPower']
    assert out['fightingSkill'] < out['strength']
    for group in ci.SKATER_GROUPS:
        keys = [k for k, g in ci._SKATER_ATTR_GROUP.items() if g == group]
        mean = sum(out[k] - ci.SKATER_ATTR_OFFSET[k] for k in keys) / len(keys)
        assert abs(mean - groups[group]) <= 0.5, group


def test_profile_gaps_are_capped_and_values_stay_in_range():
    card = _sniper_card()
    card['fightingSkill'] = 1
    out, _ = ci.attribute_targets('F', 'C', {g: 98 for g in ci.SKATER_GROUPS}, card)
    assert all(1 <= v <= 99 for v in out.values())
    flat, _ = ci.attribute_targets('F', 'C', {g: 98 for g in ci.SKATER_GROUPS})
    assert out['fightingSkill'] >= flat['fightingSkill'] - ci.PROFILE_MAX_GAP - 1


def test_a_second_pass_on_its_own_output_asks_for_no_change():
    groups = {'shoot': 88, 'puck': 84, 'sense': 83, 'skate': 86, 'physical': 79, 'defense': 81}
    once, _ = ci.attribute_targets('F', 'C', groups, _sniper_card())
    twice, _ = ci.attribute_targets('F', 'C', groups, once)
    assert twice == once


def test_goalie_profile_and_vision_gap_are_kept():
    card, _ = ci.attribute_targets('G', 'G', {'reflex': 85, 'control': 85, 'athletics': 85}, keep=0)
    card = dict(card, glovesideHigh=95, sticksideLow=78, vision=92)
    out, _ = ci.attribute_targets('G', 'G', {'reflex': 88, 'control': 84, 'athletics': 80}, card)
    assert out['glovesideHigh'] > out['sticksideLow']
    assert out['vision'] > round(ci.VISION_MIX * 88 + (1 - ci.VISION_MIX) * 84)
    twice, _ = ci.attribute_targets('G', 'G', {'reflex': 88, 'control': 84, 'athletics': 80}, out)
    assert twice == out


def test_profile_survives_the_franchise_overall_solve():
    """v0.1.25 shifts the targets with overall.solve so NHL 24's own formula gives the model's overall; the kept
    profile must survive that shift and the written overall must still be exact."""
    from nhl24_core import overall
    card = _sniper_card()
    groups = {'shoot': 88, 'puck': 84, 'sense': 84, 'skate': 84, 'physical': 80, 'defense': 80}
    for current in (card, None):
        targets, _ = ci.attribute_targets('F', 'C', groups, current)
        movable = [k for k in targets if k in overall.default_movable('F')]
        attrs, achieved = overall.solve('F', {**card, **{k: targets[k] for k in movable}}, 86, movable=movable)
        assert achieved == 86 == overall.value('F', attrs)
        if current is card:
            assert attrs['wristshotAccuracy'] > attrs['slapshotAccuracy']
            assert attrs['wristshotPower'] > attrs['slapshotPower']
            kept = attrs
        else:
            flat = attrs
    assert flat['wristshotAccuracy'] == flat['slapshotAccuracy']      # the flat mapping loses the sniper's shape


def test_repeat_checks_are_stable_and_keep_the_profile():
    """The plan's own steps on 400 stock-like cards: targets with the kept profile, the Franchise overall solve, and the
    leave-alone rule. A second pass on the written card asks for no change, and the within-group shape survives."""
    import random
    from nhl24_core import overall
    mv = overall.default_movable('F')

    def check(card, groups, ovr):
        cur = {k: v for k, v in card.items() if k in mv}
        t, _ = ci.attribute_targets('F', 'C', groups, cur)
        movable = [k for k in t if k in mv]
        a, got = overall.solve('F', {**card, **{k: t[k] for k in movable}}, ovr, movable=movable)
        if overall.value('F', card) == got and ci.groups_already_on_card('F', cur, {k: a[k] for k in movable}):
            return dict(card), got
        return a, got

    def shape(a):
        out = {}
        for name in ci.SKATER_GROUPS:
            ks = [k for k in mv if ci._SKATER_ATTR_GROUP[k] == name]
            m = sum(a[k] - ci.SKATER_ATTR_OFFSET[k] for k in ks) / len(ks)
            out.update({k: a[k] - ci.SKATER_ATTR_OFFSET[k] - m for k in ks})
        return out

    rng = random.Random(11)
    drift = 0.0
    for _ in range(400):
        g0 = {x: rng.randint(65, 92) for x in ci.SKATER_GROUPS}
        card = {k: max(1, min(99, round(g0[ci._SKATER_ATTR_GROUP[k]] + ci.SKATER_ATTR_OFFSET[k] + rng.gauss(0, 5))))
                for k in ci.SKATER_ATTR_OFFSET}
        groups = {x: g0[x] + rng.randint(-3, 3) for x in g0}
        once, got = check(card, groups, overall.value('F', card) + rng.randint(-2, 2))
        assert check(once, groups, got)[0] == once
        before, after = shape(card), shape(once)
        drift += sum(abs(after[k] - before[k]) for k in before) / len(before)
    assert drift / 400 < 0.5
