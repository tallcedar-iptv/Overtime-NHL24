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
