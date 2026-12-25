"""Centre Ice ratings: proven overall formula, attribute mapping, offline engine checks and no-ratings-file runtime guard."""
import hashlib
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
    names = ('centre_ice.py', 'centre_ice_model.py', 'roster.py', 'update.py', '__init__.py', 'sources.py')
    text = '\n'.join((ROOT / 'nhl24_core' / n).read_text(encoding='utf-8') for n in names)
    text += (ROOT / 'overtime_roster' / 'app' / 'rosterupdate_ctl.py').read_text(encoding='utf-8')
    text += (ROOT / 'overtime_roster' / 'web' / 'js' / 'tabs' / 'patch.js').read_text(encoding='utf-8')
    for bad in ('ratings.json', 'ratings file', 'Ratings file', 'load_ratings_feed', 'plan_feed',
                'preview_ratings_feed', 'apply_ratings_feed', 'preview_centre_ice_raw', 'rosterupdate_ci',
                'cifeed', 'rosterupdate_feed'):
        assert bad not in text, bad
    assert 'rosterupdate_ci' not in (ROOT / 'overtime_roster' / 'app' / 'rosterupdate_ctl.py').read_text(encoding='utf-8')


# --- external snapshot validation (not committed; skipped unless OT24_CI_SNAPSHOT is set) ---------------------------
@pytest.mark.skipif(not SNAP, reason='OT24_CI_SNAPSHOT is not set')
def test_snapshot_model_validation():
    folder = pathlib.Path(SNAP)
    raw = (folder / 'ratings.json').read_bytes()
    weeks_raw = (folder / 'weeks.json').read_bytes()
    assert len(raw) == 166109 and hashlib.sha256(raw).hexdigest() == \
        '8745e6226fd52f9a1aee760e395a5693eb1bfa09af0810f3264bd300dc3ac457'
    assert len(weeks_raw) == 148 and hashlib.sha256(weeks_raw).hexdigest() == \
        '77db5dfc21b3076cf97b92f9a40551ee662e08c1d52179364bc0c45e5df26115'
    rows = json.loads(raw.decode('utf-8'))
    assert isinstance(rows, list) and len(rows) == 799
    weeks = json.loads(weeks_raw.decode('utf-8'))
    assert weeks['season'] == '2026-27' and weeks['weeks'] == ['2026-12-21']
    assert all(name in weeks['source'] for name in ('MoneyPuck', 'NHL Edge', 'NHL.com', 'AHL'))
    assert {r: sum(1 for x in rows if x['role'] == r) for r in ('F', 'D', 'G')} == {'F': 472, 'D': 252, 'G': 75}
    assert {p: sum(1 for x in rows if x['pos'] == p) for p in ('C', 'LW', 'RW', 'D', 'G')} == \
        {'C': 224, 'LW': 122, 'RW': 126, 'D': 252, 'G': 75}
    assert len({x['team'] for x in rows}) == 32 and len({x['id'] for x in rows}) == 799
    names = [x['name'] for x in rows]
    assert len(set(names)) == 798 and [n for n in set(names) if names.count(n) > 1] == ['Elias Pettersson']

    errors = []
    for row in rows:
        calc = ci.overall_of(row['role'], row['groups'])
        diff = row['ovr'] - calc
        errors.append(diff)
        assert abs(diff) <= 1
        saturated = max(row['groups'].values()) == 99
        if row['role'] == 'G' or not saturated:
            assert diff == 0
        if diff != 0:
            assert diff == 1 and saturated
    assert errors.count(0) == 791 and errors.count(1) == 8 and errors.count(-1) == 0
    assert min(r['ovr'] - r['start'] for r in rows) == -6
    low = [r for r in rows if r['role'] != 'G' and r['gp'] <= 3]
    assert low and all(abs(r['ovr'] - r['start']) <= 1 for r in low)
    postava = next(r for r in rows if r['picked'])
    assert postava['name'] == 'Michal Postava'
    assert ci.overall_of(postava['role'], postava['groups']) == postava['ovr']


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
