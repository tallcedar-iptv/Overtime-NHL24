"""The ratings model (nhl24_core/ratings_model.py) on synthetic players only.

No ratings list, no per-player rating from anywhere and no real statistics are used: every record below is made up.
The accuracy against an external rating list is checked only by the gated test at the end (OT24_CI_SNAPSHOT).
"""
import datetime
import json
import math
import os
import pathlib
import re
import subprocess

import pytest

from nhl24_core import centre_ice as ci, overall, players
from nhl24_core import ratings_constants as K
from nhl24_core import ratings_model as M
from test_centre_ice_raw import FakeWorld, _data, _goalie_row, _mp_row

REF = datetime.date(2026, 12, 21)
BIO = {'birth': '2000-01-01', 'height': 73, 'weight': 200}


ROOT = pathlib.Path(__file__).parents[2]
EDGE = {'speed': 23.0, 'bursts': 50, 'shot': 92, 'avgshot': 55, 'dzone': 0.42}


def skater(gp=60, pos='C', role='F', seasons=3, start=78, edge=EDGE, ice=40000, cur=None, **row):
    """A made-up NHL skater record: `seasons` MoneyPuck seasons of 60 games each unless `gp` says otherwise."""
    mp = [_mp_row(season=2026 - i, gp=gp if i == 0 else 60, ice=ice, **({**row, **(cur or {})} if i == 0 else row))
          if i < seasons else None for i in range(3)]
    return {'role': role, 'pos': pos, 'gp': gp, 'mp': mp, 'club': [None, None, None], 'edge': edge, 'bio': BIO,
            'ahl': [], 'start': start}


def goalie(gp=40, seasons=3, start=80, **row):
    mp = [_goalie_row(season=2026 - i, gp=gp if i == 0 else 40, **row) if i < seasons else None for i in range(3)]
    club = [{'gamesPlayed': 40, 'gamesStarted': 36, 'wins': 20}] * 3
    return {'role': 'G', 'pos': 'G', 'gp': gp, 'mp': mp, 'club': club, 'bio': BIO, 'start': start}


def ahl_row(gp=40, goals=10, assists=14, shots=100, pm=2, pim=20, **extra):
    return {'games_played': gp, 'goals': goals, 'assists': assists, 'shots': shots, 'plus_minus': pm,
            'penalty_minutes': pim, **extra}


# --- AHL ------------------------------------------------------------------------------------------------------------
def born(age):
    return {'birth': f'{2026 - age}-06-01', 'height': 73, 'weight': 195}


def test_ahl_rating_is_rough_capped_low_confidence_and_has_no_groups():
    rec = {'role': 'F', 'pos': 'C', 'bio': BIO, 'start': 74, 'ahl': [ahl_row(), ahl_row(gp=50), None]}
    r = M.rate_ahl(rec, REF)
    assert r.tier == 'ahl' and r.confidence == 'low' and r.groups is None and r.reasons
    assert M.rate_ahl(rec, REF) == r                                       # same input, same output
    for start in (30, 58, 66, 74, 80, 99):
        out = M.rate_ahl(dict(rec, start=start), REF).ovr
        assert abs(out - start) <= K.AHL_MAX_MOVE and out <= max(K.AHL_CLIP[1], start)


def test_ahl_young_players_are_not_lifted_by_growth_or_to_the_call_up_scale():
    """The first model lifted every 19-22 year old to about 78 whatever he did: no growth is added to AHL players."""
    for age in (19, 20, 21, 22, 23):
        for start in (58, 60, 62, 66):
            for line in (ahl_row(), ahl_row(goals=2, assists=4), ahl_row(goals=25, assists=30, shots=200)):
                rec = {'role': 'F', 'pos': 'C', 'bio': born(age), 'start': start, 'ahl': [line, None, None]}
                assert abs(M.rate_ahl(rec, REF).ovr - start) <= K.AHL_MAX_MOVE, (age, start)
    kid = {'role': 'F', 'pos': 'C', 'bio': born(19), 'start': 58, 'ahl': [ahl_row(), None, None]}
    assert abs(M.rate_ahl(kid, REF).ovr - 58) <= 2
    older = M.rate_ahl(dict(kid, bio=born(28)), REF).ovr
    assert abs(M.rate_ahl(kid, REF).ovr - older) <= 1                      # age alone does not move the rating


def test_ahl_call_up_model_is_never_used_below_its_range_and_never_moves_a_player_more_than_the_cap():
    low = K.AHL['skater']['st_lo']
    rec = {'role': 'D', 'pos': 'D', 'bio': BIO, 'ahl': [ahl_row(goals=30, assists=40, shots=250), None, None]}
    below = int(low) - 4
    assert M.rate_ahl(dict(rec, start=below), REF).ovr == below          # best numbers, still below the range: kept
    top = M.rate_ahl(dict(rec, start=76), REF).ovr
    assert 76 <= top <= 76 + K.AHL_MAX_MOVE


def test_ahl_does_not_pile_up_at_the_call_up_scale():
    outs = []
    for i in range(300):
        start = 58 + i % 19
        age = 19 + i % 9
        line = ahl_row(goals=2 + i % 20, assists=4 + i % 25, shots=40 + i % 150, pm=i % 9 - 4, pim=i % 60)
        rec = {'role': ('F', 'D')[i % 2], 'pos': 'C', 'bio': born(age), 'start': start, 'ahl': [line, None, None]}
        outs.append((start, M.rate_ahl(rec, REF).ovr))
    moves = [o - s for s, o in outs]
    assert max(abs(m) for m in moves) <= K.AHL_MAX_MOVE
    assert abs(sum(moves) / len(moves)) < 1.0
    assert sum(1 for _s, o in outs if 78 <= o <= 80) / len(outs) < 0.15


def test_ahl_needs_numbers_and_enough_games():
    assert M.rate_ahl({'role': 'F', 'start': 70, 'bio': BIO}, REF).ovr is None
    assert M.rate_ahl({'role': 'F', 'start': 70, 'bio': BIO, 'ahl': [ahl_row(gp=2), None, None]}, REF).ovr is None
    assert M.rate_ahl({'role': 'X', 'ahl': [ahl_row()]}, REF).ovr is None


def test_ahl_goalie_and_missing_start():
    g = {'role': 'G', 'bio': BIO, 'start': 70, 'ahl': [{'games_played': 30, 'saves': 800, 'shots': 880}, None, None]}
    r = M.rate_ahl(g, REF)
    assert r.tier == 'ahl' and abs(r.ovr - 70) <= K.AHL_MAX_MOVE and r.confidence == 'low'
    # no roster rating to start from: nothing to rate (the plan keeps the player)
    assert M.rate_ahl({'role': 'F', 'bio': BIO, 'ahl': [ahl_row(), None, None]}, REF).ovr is None


# --- the model ----------------------------------------------------------------------------------------------------------
def test_more_production_never_lowers_the_matching_group_and_groups_stay_in_range():
    base = M.rate(skater(), REF)
    assert base.tier in ('model', 'blend') and base.confidence == 'high' and base.reasons == []
    assert set(base.groups) == set(M.SKATER_GROUPS) and all(1 <= g <= 99 for g in base.groups.values())
    assert 40 <= base.ovr <= 99 and ci.overall_of('F', base.groups) == base.ovr
    low = M.groups_from(M.skater_features(skater(I_F_goals=2), REF)[0], K.SKATER['F'])
    high = M.groups_from(M.skater_features(skater(I_F_goals=40), REF)[0], K.SKATER['F'])
    assert high[0] > low[0]                                         # shoot follows goals
    lo_hits = M.groups_from(M.skater_features(skater(I_F_hits=5), REF)[0], K.SKATER['F'])
    hi_hits = M.groups_from(M.skater_features(skater(I_F_hits=200), REF)[0], K.SKATER['F'])
    assert hi_hits[4] > lo_hits[4]                                  # physical follows hits
    extreme = M.groups_from(M.skater_features(skater(I_F_goals=10000), REF)[0], K.SKATER['F'])
    assert all(1 <= g <= 99 for g in extreme)
    clipped = M.groups_from(M.skater_features(skater(I_F_goals=40000), REF)[0], K.SKATER['F'])
    assert extreme == clipped                                       # a wild outlier counts the same as the z-clip


def test_the_same_inputs_give_the_same_rating_and_nothing_else_is_read():
    rec = skater()
    first = M.rate(rec, REF)
    assert M.rate(json.loads(json.dumps(rec)), REF) == first
    assert M.rate(rec, REF, S=first.S) == first                     # a second weekly run with the frozen S changes nothing


def test_slump_damping_a_fall_counts_eighty_percent_and_a_rise_in_full(monkeypatch):
    rec = skater(gp=60)
    monkeypatch.setattr(K, 'SLUMP', 1.0)
    monkeypatch.setattr(K, 'DROP_CAP', 99)
    plain = M.rate(rec, REF, S=70.0)                                 # S far under: a rise
    assert M.rate(skater(gp=60, I_F_goals=1, I_F_hits=1), REF, S=95.0).ovr < 95
    monkeypatch.undo()
    full = M.rate(rec, REF, S=70.0)
    assert full.ovr == plain.ovr                                     # a rise is never damped
    fall_rec = skater(gp=60, I_F_goals=2, I_F_primaryAssists=1, I_F_secondaryAssists=1)
    monkeypatch.setattr(K, 'SLUMP', 1.0)
    monkeypatch.setattr(K, 'DROP_CAP', 99)
    raw_fall = M.rate(fall_rec, REF, S=84.0).ovr
    monkeypatch.undo()
    damped = M.rate(fall_rec, REF, S=84.0).ovr
    d = raw_fall - 84.0
    assert d < -2 and damped == max(round(84.0 + 0.8 * d), 84 - 6) and damped > raw_fall


def test_nobody_drops_more_than_six_below_the_season_reference():
    bad = skater(I_F_goals=0, I_F_primaryAssists=0, I_F_secondaryAssists=0, I_F_hits=0, I_F_shotsOnGoal=3,
                 OnIce_F_xGoals=5, OnIce_A_xGoals=60)
    for S in (85.0, 90.0, 95.0):
        assert M.rate(bad, REF, S=S).ovr >= S - K.DROP_CAP
    assert M._damp(60.0, 90.0) == 84.0 and M._damp(95.0, 90.0) == 95.0 and M._damp(88.0, 90.0) == 88.4 - 0.0
    assert M._damp(70.0, None) == 70.0


def test_three_games_or_fewer_use_earlier_seasons_and_the_roster_rating_only():
    quiet = M.rate(skater(gp=2, cur=dict(I_F_goals=0, I_F_hits=0)), REF)
    loud = M.rate(skater(gp=2, cur=dict(I_F_goals=3, I_F_hits=5)), REF)
    assert quiet.tier == loud.tier == 'prior' and quiet.confidence == 'low'
    assert quiet.ovr == loud.ovr and 'few NHL games' in quiet.reasons[0]
    assert M.rate(skater(gp=3), REF).tier == 'prior' and M.rate(skater(gp=4), REF).tier != 'prior'
    # the roster rating moves the prior: a higher stored rating gives a higher number
    assert M.rate(skater(gp=1, start=88), REF).ovr > M.rate(skater(gp=1, start=70), REF).ovr


def test_thin_data_goes_to_the_prior_not_to_a_shrunk_model_number():
    thin = skater(gp=30, seasons=1, ice=3000)                         # about 0.8 hours in the only season
    r = M.rate(thin, REF)
    assert r.tier == 'prior' and r.confidence == 'low' and 'little NHL ice time' in r.reasons[0]
    assert r.ovr == M.rate(skater(gp=30, seasons=1, ice=3600, cur=dict(I_F_goals=20)), REF).ovr
    # no earlier rating to lean on: the model number is used, flagged
    bare = M.rate(dict(thin, start=None), REF)
    assert bare.tier == 'model' and bare.confidence == 'low' and bare.reasons


def test_no_statistics_at_all_keeps_the_roster_rating_unless_there_is_a_prior():
    none = {'role': 'D', 'pos': 'D', 'gp': 0, 'mp': [None] * 3, 'club': [None] * 3, 'bio': BIO}
    assert M.rate(none, REF).ovr is None and M.rate(none, REF).reasons
    young = M.rate(dict(none, start=60), REF)
    assert young.tier == 'prior' and young.groups is None and young.ovr > 60
    assert M.rate(dict(none, start=60, mp_down=True), REF).ovr is None   # every source down: nothing is invented


def test_moneypuck_down_rates_from_club_stats_only_and_caps_confidence():
    club = {'gamesPlayed': 60, 'goals': 20, 'assists': 30, 'shots': 160, 'penaltyMinutes': 20, 'powerPlayGoals': 5,
            'plusMinus': 4, 'avgTimeOnIcePerGame': 1100.0, 'avgShiftsPerGame': 22.0, 'faceoffWinPctg': 0.5}
    rec = {'role': 'F', 'pos': 'C', 'gp': 60, 'mp': [None] * 3, 'club': [club, club, club], 'edge': EDGE, 'bio': BIO,
           'start': 78, 'mp_down': True}
    r = M.rate(rec, REF)
    assert r.ovr is not None and r.groups and r.confidence in ('medium', 'low')
    assert any('MoneyPuck.com was not available' in x for x in r.reasons)
    assert M.rate(rec, REF) == r
    better = dict(rec, club=[dict(club, goals=45, assists=55)] * 3)
    assert M.rate(better, REF).ovr >= r.ovr
    # goalies need MoneyPuck.com: without it they keep the roster rating plus age, low confidence
    g = M.rate({'role': 'G', 'gp': 30, 'mp': [None] * 3, 'club': [None] * 3, 'start': 80, 'bio': BIO, 'mp_down': True}, REF)
    assert g.tier == 'prior' and g.groups is None and g.confidence == 'low'


def test_missing_edge_numbers_do_not_break_the_rating():
    with_edge = M.rate(skater(), REF)
    without = M.rate(skater(edge=None), REF)
    assert without.ovr is not None and abs(without.ovr - with_edge.ovr) <= 3
    assert 'no NHL Edge numbers' in without.reasons


def test_shift_groups_hits_every_target_from_60_to_99():
    for role, keys in (('F', M.SKATER_GROUPS), ('D', M.SKATER_GROUPS), ('G', M.GOALIE_GROUPS)):
        for target in range(60, 100):
            groups = M.shift_groups(role, {k: 70 + i for i, k in enumerate(keys)}, target)
            assert M.ci_overall(role, groups) == target and all(1 <= v <= 99 for v in groups.values())


def test_the_overall_formula_here_is_the_proven_one():
    assert M.WEIGHTS == ci.ROLE_WEIGHTS and M.OFFSET == ci.OFFSET
    groups = {'shoot': 80, 'puck': 70, 'sense': 90, 'skate': 85, 'physical': 60, 'defense': 75}
    assert M.ci_overall('F', groups) == ci.overall_of('F', groups) == 78


def test_an_average_player_gets_the_intercepts():
    const = K.SKATER['F']
    feats = dict(zip(const['features'], const['mu']))
    assert M.groups_from(feats, const) == [max(1, min(99, round(x))) for x in const['intercept']]


# --- NHL Edge missing ---------------------------------------------------------------------------------------------------
def test_a_missing_edge_row_does_not_push_the_rating_up_or_down():
    """The first model read a missing Edge row as 'no bursts at all' and rated 1 higher on average."""
    moves = []
    for goals in (3, 8, 14, 20, 30):
        for pos, role in (('C', 'F'), ('D', 'D')):
            kw = dict(pos=pos, role=role, I_F_goals=goals)
            const = K.SKATER[role]
            rate = math.expm1(dict(zip(const['features'], const['mu']))['e_bursts60'])      # bursts per hour
            avg_edge = {'speed': 22.2, 'bursts': round(rate * 40000 / 3600), 'shot': 84.3, 'avgshot': 52.5, 'dzone': 0.4}
            with_edge = M.rate(skater(edge=avg_edge, **kw), REF)
            without = M.rate(skater(edge=None, **kw), REF)
            assert without.ovr is not None and 'no NHL Edge numbers' in without.reasons
            assert abs(without.ovr - with_edge.ovr) <= 2
            moves.append(without.ovr - with_edge.ovr)
    assert abs(sum(moves) / len(moves)) <= 0.5, moves
    assert M.rate(skater(edge={}), REF).ovr == M.rate(skater(edge=None), REF).ovr


def test_the_no_edge_fit_has_no_edge_terms_and_the_club_only_fit_fills_them_with_means():
    assert not any(n.startswith('e_') for n in K.SKATER_NO_EDGE['F']['features'])
    rec = skater(edge=None)
    feats = M.skater_features(rec, REF, kind='mp', const=K.SKATER['F'])[0]
    mean = dict(zip(K.SKATER['F']['features'], K.SKATER['F']['mu']))
    assert feats['e_speed'] == mean['e_speed'] and feats['e_bursts60'] == mean['e_bursts60'] and feats['e_has'] == 0.0
    club = dict(rec, mp=[None] * 3, club=[{'gamesPlayed': 60, 'avgTimeOnIcePerGame': 1000, 'goals': 12, 'assists': 20,
                                          'shots': 150, 'penaltyMinutes': 20, 'powerPlayGoals': 3}] * 3, mp_down=True)
    assert M.rate(club, REF).ovr is not None


# --- goalies ------------------------------------------------------------------------------------------------------------
def test_goalie_path_better_saves_rate_higher_and_the_groups_give_the_overall():
    good = M.rate(goalie(goals=55, ongoal=1000, xg=75), REF)
    poor = M.rate(goalie(goals=100, ongoal=1000, xg=75), REF)
    assert good.tier == poor.tier == 'model' and good.confidence == 'high'
    assert set(good.groups) == set(M.GOALIE_GROUPS) and ci.overall_of('G', good.groups) == good.ovr
    assert good.ovr > poor.ovr + 3
    assert M.rate(goalie(goals=55, ongoal=1000, xg=75), REF) == good


def test_goalie_without_games_uses_the_roster_rating_and_age_and_has_no_groups():
    r = M.rate({'role': 'G', 'gp': 0, 'mp': [None] * 3, 'club': [None] * 3, 'start': 82, 'bio': BIO}, REF)
    assert r.tier == 'prior' and r.groups is None and r.confidence == 'low' and r.ovr >= 82
    assert M.rate({'role': 'G', 'gp': 0, 'mp': [None] * 3, 'bio': BIO}, REF).ovr is None
    few = M.rate(goalie(gp=4), REF)
    assert few.confidence == 'low' and few.reasons


def test_a_goalie_with_one_to_three_games_is_rated_from_earlier_seasons_and_age_not_the_few_new_games():
    for start in (65, 70, 75):
        one = M.rate(goalie(gp=1, goals=0, ongoal=22, xg=2, start=start, seasons=1), REF)       # one shutout, no history
        assert one.tier == 'prior' and one.confidence == 'low' and one.groups is None
        assert abs(one.ovr - start) <= 5 and 'few games played (1)' in one.reasons[0]
    backed = M.rate(goalie(gp=2, goals=4, ongoal=60, xg=5, start=70), REF)                      # two seasons of history
    assert backed.tier == 'prior' and set(backed.groups) == set(M.GOALIE_GROUPS)
    assert ci.overall_of('G', backed.groups) == backed.ovr
    four = M.rate(goalie(gp=4, goals=0, ongoal=100, xg=10, start=70), REF)
    assert four.tier == 'model'                                                                 # from four games on: the model
    assert M.rate(goalie(gp=0, start=70, seasons=2), REF).tier == 'model'                      # no games this season: unchanged


# --- plan_estimated on a made-up world ------------------------------------------------------------------------------------
def fake_world_and_data():
    specs = [
        {'id': 1, 'pos': 'C', 'club': 1, 'overall': 80}, {'id': 2, 'pos': 'LW', 'club': 1, 'overall': 72},
        {'id': 3, 'pos': 'RW', 'club': 2, 'overall': 66}, {'id': 4, 'pos': 'D', 'club': 2, 'overall': 74},
        {'id': 5, 'pos': 'LD', 'club': 3, 'overall': 70}, {'id': 6, 'pos': 'G', 'club': 3, 'overall': 79},
        {'id': 7, 'pos': 'C', 'club': 4, 'overall': 64},        # three games: the prior path
        {'id': 8, 'pos': 'C', 'club': 4, 'overall': 60},        # never rated by any list, no games at all
        {'id': 9, 'pos': 'G', 'club': 4, 'overall': 74},        # a goalie with no games
        {'id': 10, 'pos': 'RD', 'club': 50, 'overall': 66}, {'id': 11, 'pos': 'G', 'club': 50, 'overall': 62},
        {'id': 12, 'pos': 'C', 'club': 70, 'overall': 55},      # another league: left alone
    ]
    world = FakeWorld([{'first': 'P', 'last': str(s['id']), **s} for s in specs])
    cur, prev = {}, {}
    rows = {2026: [], 2025: []}
    spec = {9001: (60, dict(I_F_goals=30)), 9002: (60, dict(I_F_goals=4, I_F_hits=120)), 9003: (60, dict(I_F_goals=1)),
            9004: (60, dict(I_F_goals=3, I_F_shotsOnGoal=60)), 9005: (60, dict(I_F_goals=2, shotsBlockedByPlayer=90)),
            9007: (3, dict(I_F_goals=5))}
    for pid, (gp, extra) in spec.items():
        rows[2026].append(_mp_row(pid=pid, season=2026, gp=gp, ice=gp * 800, **extra))
        rows[2025].append(_mp_row(pid=pid, season=2025, gp=70, ice=70 * 800, **extra))
    grows = {2026: [_goalie_row(pid=9006, season=2026)], 2025: [_goalie_row(pid=9006, season=2025)]}
    club = {str(pid): {20262027: {'gamesPlayed': gp, 'plusMinus': 3, 'powerPlayGoals': 2, 'shots': 80}}
            for pid, (gp, _x) in spec.items()}
    data = _data(skater_rows=rows, goalie_rows=grows, edge={str(p): EDGE for p in spec}, club_skaters=club)
    data['ahl_stats'] = {'seasons': [94], 'current_season': '94', 'teams': [],
                         'players': {'94': {'skaters': {'season': 94, 'players': {'1': {
                             'player_id': 1, 'name': 'P 10', 'position': 'D', 'team_code': 'X', 'games_played': 40,
                             'goals': 4, 'assists': 14, 'points': 18, 'shots': 70, 'plus_minus': 3,
                             'penalty_minutes': 20, 'power_play_goals': 1, 'short_handed_goals': 0}}},
                             'goalies': {'season': 94, 'players': {'2': {
                                 'player_id': 2, 'name': 'P 11', 'team_code': 'X', 'games_played': 30,
                                 'minutes_played': 1700.0, 'saves': 800, 'shots_against': 880,
                                 'save_percentage': 0.909, 'goals_against': 80, 'goals_against_average': 2.8,
                                 'wins': 15, 'losses': 10, 'ot_losses': 2, 'shutouts': 1}}}}}}
    pos = {1: 'C', 2: 'LW', 3: 'RW', 4: 'D', 5: 'D', 6: 'G', 7: 'C', 8: 'C', 9: 'G'}
    nhl = {1: 9001, 2: 9002, 3: 9003, 4: 9004, 5: 9005, 6: 9006, 7: 9007, 8: 9008, 9: 9009}
    placed = {w: ({'nhl': nhl[w], 'first': 'P', 'last': str(w), 'position': pos[w], 'birth': '1998-05-05',
                   'height': 73, 'weight': 200}, world.club(w)) for w in nhl}
    return world, placed, data


def test_franchise_invariant_holds_for_every_rated_player_on_the_fake_world():
    """Every stored overall equals NHL 24's own formula over the attributes written, and only the attributes the
    overall formula can move are moved."""
    world, placed, data = fake_world_and_data()
    plan = ci.plan_estimated(world, placed, data, today=REF)
    rated = [r for r in plan['rows'] if r['status'] == 'change']
    assert len(rated) >= 9
    tags_of = {}
    for row in rated:
        w = row['id']
        group = world.group(w)
        kind = overall.kind_of(group)
        tags = tags_of.setdefault(group, players.tags(group))
        attrs = dict(players.attrs_of(world, w))
        movable = set(overall.default_movable(kind, world.position(w)))
        for a in row['attrs']:
            assert a['key'] in movable, (w, a)
            attrs[a['key']] = a['new']
        assert overall.value(kind, attrs) == row['new_overall'], row['name']
        assert row['new_overall'] == row['weeks'][0]
    assert {r['id'] for r in plan['rows']} == set(range(1, 12))
    assert plan['counts']['outside'] == 1 and plan['counts']['total'] == 12


def test_a_player_no_rating_list_knows_is_rated_from_raw_numbers_alone():
    world, placed, data = fake_world_and_data()
    plan = ci.plan_estimated(world, placed, data, today=REF)
    by = {r['id']: r for r in plan['rows']}
    assert by[1]['tier'] in ('model', 'blend') and by[1]['confidence'] == 'high' and by[1]['groups']
    assert by[1]['new_overall'] > by[3]['new_overall'] > 40 and by[1]['new_overall'] != by[1]['overall']
    assert by[7]['tier'] == 'prior' and by[7]['confidence'] == 'low' and 'few NHL games' in by[7]['reason']
    assert by[8]['tier'] == 'prior' and by[8]['groups'] == {} and by[8]['confidence'] == 'low'
    assert by[9]['tier'] == 'prior' and by[6]['tier'] == 'model'
    assert by[10]['tier'] == by[11]['tier'] == 'ahl' and by[10]['confidence'] == 'low'
    assert all(r['season'] == '2026-27' for r in plan['rows'])
    assert ci.plan_estimated(world, placed, data, today=REF) == plan          # deterministic


def test_the_frozen_reference_is_kept_for_the_season_and_dropped_after_a_hand_edit():
    world, placed, data = fake_world_and_data()
    first = {r['id']: r for r in ci.plan_estimated(world, placed, data, today=REF)['rows']}
    row = first[1]
    assert isinstance(row['S'], float)
    bases = {'1': {'start': 80, 'S': row['S'] + 5, 'season': row['season'], 'written': 80}}
    kept = {r['id']: r for r in ci.plan_estimated(world, placed, data, bases=bases, today=REF)['rows']}[1]
    assert kept['S'] == row['S'] + 5                                    # this season's frozen value is used
    old = {'1': {'start': 80, 'S': 99.0, 'season': '2025-26', 'written': 80}}
    new = {r['id']: r for r in ci.plan_estimated(world, placed, data, bases=old, today=REF)['rows']}[1]
    assert new['S'] == row['S']                                         # another season's value is ignored
    hand = {'1': {'start': 50, 'S': 99.0, 'season': row['season'], 'written': 55}}      # the roster says 80, not 55
    reset = {r['id']: r for r in ci.plan_estimated(world, placed, data, bases=hand, today=REF)['rows']}[1]
    assert reset['S'] != 99.0 and reset['S'] != row['S']     # the frozen value is dropped, his stored start of 50 stays


def test_moneypuck_down_plan_uses_club_stats_and_says_so():
    world, placed, data = fake_world_and_data()
    data = dict(data)
    data.pop('moneypuck')
    plan = ci.plan_estimated(world, placed, data, today=REF)
    by = {r['id']: r for r in plan['rows']}
    assert by[1]['tier'] in ('model', 'blend', 'prior') and by[1]['confidence'] != 'high'
    assert any('MoneyPuck.com was not available' in n for n in plan['notes'])
    assert by[6]['tier'] == 'prior'


# --- growth is added once -------------------------------------------------------------------------------------------
def stock_world(n=40, start=80, now_gp=None):
    """n made-up NHL skaters on an old (low) roster, three seasons of stats each, ages 19-34 and some thin players."""
    specs = [{'id': i, 'pos': 'C', 'club': 1 + i % 30, 'overall': start + i % 5} for i in range(1, n + 1)]
    world = FakeWorld(specs)
    rows = {2026: [], 2025: [], 2024: []}
    for i in range(1, n + 1):
        gp = now_gp if now_gp is not None else 3 if i % 9 == 0 else 60
        for yr in rows:
            rows[yr].append(_mp_row(pid=9100 + i, season=yr, gp=gp if yr == 2026 else 60, ice=(gp if yr == 2026 else 60) * 900,
                                    goals=6 + i % 17, xg=7 + i % 11, shots=70 + i % 40))
    data = _data(skater_rows=rows, edge={str(9100 + i): EDGE for i in range(1, n + 1)})
    placed = {i: ({'nhl': 9100 + i, 'first': 'P', 'last': str(i), 'position': 'C', 'birth': f'{2007 - i % 16 - 8}-03-03',
                   'height': 73, 'weight': 200}, 1 + i % 30) for i in range(1, n + 1)}
    return world, placed, data


def apply_rows(world, plan, bases=None):
    """Write a plan into the fake roster and return the bases the app would keep (see rosterupdate_ctl._keep_bases)."""
    bases = {} if bases is None else bases
    for r in plan['rows']:
        if r['status'] != 'change':
            continue
        w = r['id']
        tags = players.tags(world.group(w))
        for a in r['attrs']:
            world.set_rating(w, tags[a['key']], a['new'])
        prev = bases.get(str(w)) or {}
        valid = 'start' in prev
        bases[str(w)] = {'start': prev['start'] if valid else r['overall'], 'written': r['new_overall'], 'S': r['S'],
                         'season': r['season'], 'since': prev['since'] if valid else r['season'],
                         **({'grow': False} if (prev.get('grow') if valid else r['grow']) is False else {})}
        world.set_rating(w, 'hFLF', r['new_overall'])
    return bases


def written(plan):
    return {r['id']: r['new_overall'] for r in plan['rows']}


def test_a_roster_is_current_only_when_the_model_agrees_with_it_for_enough_players():
    assert not M.roster_is_current([0.0] * (M.ROSTER_MIN - 1))               # too few players: no verdict
    assert M.roster_is_current([0.0] * M.ROSTER_MIN) and M.roster_is_current([-3.0] * 200)
    assert not M.roster_is_current([2.0] * 500) and not M.roster_is_current([1.0] * 500) and not M.roster_is_current([])
    assert M.STOCK_SEASON == 2023


def test_growth_is_not_added_to_a_rating_that_is_already_current():
    rec = skater(gp=2, start=70)
    young = dict(rec, bio={'birth': '2006-01-01', 'height': 73, 'weight': 200}, mp=[None, rec['mp'][0], None])
    grown, flat = M.rate(young, REF), M.rate(dict(young, start_grow=False), REF)
    assert grown.prior > flat.prior + 3                                  # growth: about 2 plus 2.2 per year under 25
    assert M.stock_growth(70, 20, grow=False) == 70.0
    g = M.rate({'role': 'G', 'gp': 0, 'mp': [None] * 3, 'club': [None] * 3, 'start': 70, 'bio': BIO, 'start_grow': False}, REF)
    assert g.ovr == 70


def test_apply_then_plan_without_bases_changes_next_to_nothing_and_never_drifts_up():
    world, placed, data = stock_world(n=120)
    first = ci.plan_estimated(world, placed, data, today=REF)
    assert any(r['grow'] for r in first['rows'])                          # a roster this old gets growth once
    assert sum(1 for r in first['rows'] if r['status'] == 'change') >= 30
    bases = apply_rows(world, first)
    assert all(r['status'] != 'change' for r in ci.plan_estimated(world, placed, data, bases=bases, today=REF)['rows'])
    original = written(first)
    for _ in range(3):                                                   # the bases are lost each time
        plan = ci.plan_estimated(world, placed, data, today=REF)
        assert all(not r['grow'] for r in plan['rows']), 'a current roster must not get growth again'
        moved = [r['new_overall'] - r['overall'] for r in plan['rows'] if r['status'] == 'change']
        assert len(moved) <= len(plan['rows']) // 10 and all(abs(m) <= 4 for m in moved)
        apply_rows(world, plan)
    now = {w: world.overall(w) for w in original}
    mae = sum(abs(now[w] - original[w]) for w in original) / len(original)
    drift = sum(now[w] - original[w] for w in original) / len(original)
    assert mae < 0.6 and abs(drift) < 0.3, (mae, drift)


def test_a_copied_slot_or_franchise_progression_does_not_add_growth_again():
    world, placed, data = stock_world()
    first = ci.plan_estimated(world, placed, data, today=REF)
    bases = apply_rows(world, first)
    for w in list(world.ids()):                                           # the game moved every rating by +1 or +2
        world.set_rating(w, 'hFLF', world.overall(w) + 1 + w % 2)
    before = {w: world.overall(w) for w in world.ids()}
    plan = ci.plan_estimated(world, placed, data, bases=bases, today=REF)    # the stored written no longer matches
    # same start, same growth: the target is the one written before, unless the moved rating is within HOLD of it
    assert all(r['new_overall'] in (written(first)[r['id']], before[r['id']]) for r in plan['rows'])
    assert all(abs(r['new_overall'] - written(first)[r['id']]) <= M.HOLD for r in plan['rows'])
    lost = ci.plan_estimated(world, placed, data, today=REF)              # a copied slot: no entries at all
    moved = [r['new_overall'] - before[r['id']] for r in lost['rows']]
    assert max(moved) <= 4 and sum(moved) / len(moved) < 1.0, moved


def test_a_world_id_reused_for_another_player_does_not_inherit_the_stored_start():
    world, placed, data = stock_world()
    first = ci.plan_estimated(world, placed, data, today=REF)
    bases = apply_rows(world, first)
    for b in bases.values():
        b['who'] = ci.base_tag(None, 'Somebody Else')
    plan = ci.plan_estimated(world, placed, data, bases=bases, today=REF)
    assert plan == ci.plan_estimated(world, placed, data, today=REF)        # the foreign entries are ignored
    mine = {str(r['id']): dict(bases[str(r['id'])], who=ci.base_tag(r['nhl_id'], r['name'])) for r in first['rows']}
    assert all(r['status'] != 'change' for r in ci.plan_estimated(world, placed, data, bases=mine, today=REF)['rows'])
    assert ci.base_tag(1, 'Ünï Çode') == ci.base_tag(1, 'unicode') and ci.base_tag(1, 'a b') == ci.base_tag(None, 'a b')   # a call-up keeps his entry


def test_the_prior_does_not_fall_every_year_a_player_gets_older():
    young = dict(skater(gp=2, start=70), bio={'birth': '2004-01-01', 'height': 73, 'weight': 200})
    now = M.rate(young, REF).prior
    later = datetime.date(REF.year + 3, REF.month, REF.day)
    older = M.rate(young, later).prior
    assert older < now - 1.5                                             # three years older, growth counted from today
    assert M.rate(dict(young, start_shift=3), later).prior > older + 1.5          # counted from the season first seen
    assert M.stock_growth(70, 25, shift=3) == M.stock_growth(70, 22)


def test_the_plan_counts_growth_from_the_season_the_start_was_first_seen():
    world, placed, data = stock_world()
    first = ci.plan_estimated(world, placed, data, today=REF)
    bases = apply_rows(world, first)
    for b in bases.values():
        b.pop('S')
    base_plan = ci.plan_estimated(world, placed, data, bases=bases, today=REF)
    for b in bases.values():
        b['since'] = '2024-25'                                           # first seen two seasons ago
    older = ci.plan_estimated(world, placed, data, bases=bases, today=REF)
    pairs = [(a['S'], b['S']) for a, b in zip(base_plan['rows'], older['rows']) if a['tier'] == 'prior']
    assert pairs and all(b >= a for a, b in pairs) and any(b > a for a, b in pairs)


def test_the_bases_remember_the_first_seen_rating_and_the_season_and_stay_small():
    world, placed, data = stock_world()
    first = ci.plan_estimated(world, placed, data, today=REF)
    bases = apply_rows(world, first)
    assert all(b['since'] == '2026-27' and b['start'] == first_row['overall']
               for b, first_row in ((bases[str(r['id'])], r) for r in first['rows'] if r['status'] == 'change'))
    assert len(json.dumps(bases)) / max(1, len(bases)) < 150            # a hundred bytes or so per player


# --- the app never reads or ships a ratings list --------------------------------------------------------------------------
def repo_files():
    """The tracked files (git, when it is there), else every file under the repository folder except the working notes
    (claude_corrections/), the git folder, caches and the build environment."""
    repo = ROOT.parent
    try:
        out = subprocess.run(['git', 'ls-files', '-z'], cwd=repo, capture_output=True, timeout=60, check=True).stdout
        found = [repo / p for p in out.decode('utf-8').split('\0') if p]
        if found:
            return [p for p in found if p.is_file()]
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError):
        pass
    skip = {'.git', '__pycache__', 'node_modules', 'claude_corrections', '.venv-build', '.pytest_cache'}
    return [pathlib.Path(folder) / f for folder, dirs, files in os.walk(repo)
            if not dirs.__setitem__(slice(None), [d for d in dirs if d not in skip]) for f in files]


def test_no_rating_list_or_per_player_rating_is_in_the_repository_or_the_build():
    names = {'ratings.json', 'weeks.json', 'rows_DEV_ONLY.json'}
    files = repo_files()
    assert len(files) > 100 and not [p for p in files if p.name in names]
    # no NHL id next to a rating, in any tracked text file (code, tests, docs)
    pair = re.compile(r"""["']?id["']?\s*[:=]\s*8[0-9]{6}\b[^\n]{0,20}\bovr\b|["']8[0-9]{6}["']\s*:\s*\{\s*["']ovr["']""", re.I)
    for p in files:
        if p.suffix.lower() in ('.py', '.md', '.js', '.json', '.txt', '.ps1', '.css', '.html'):
            text = p.read_text(encoding='utf-8', errors='ignore')
            if p.suffix.lower() == '.json' and len(text) > 2_000_000:
                continue
            assert not pair.search(text), p
    # the build packs the web page, the assets and the package: not the developer tools, never a rating list
    build = (ROOT / 'packaging' / 'build.ps1').read_text(encoding='utf-8')
    packed = [ln for ln in build.splitlines() if '--add-data' in ln or '--collect' in ln]
    assert packed and not any('tools' in ln or 'ratings.json' in ln for ln in packed)
    assert 'ratings.json' not in build
    runtime = ''.join(p.read_text(encoding='utf-8') for p in (ROOT / 'nhl24_core').glob('*.py'))
    assert 'ratings.json' not in runtime and 'OT24_CI' not in runtime
    text = (ROOT / 'nhl24_core' / 'ratings_constants.py').read_text(encoding='utf-8')
    assert len(text) < 40000 and 'name' not in text.lower().replace('names', '')


# --- gated: the shipped model against an external ratings copy (dev only) -----------------------------------------------
SNAP = os.environ.get('OT24_CI_SNAPSHOT', '')
RAW = os.environ.get('OT24_CI_RAW_DIR', '')


@pytest.mark.skipif(not (SNAP and RAW), reason='OT24_CI_SNAPSHOT / OT24_CI_RAW_DIR not set')
def test_shipped_model_against_an_external_ratings_copy():
    """Dev only.  The copy is read here as the answer key; the app never reads it.  The shipped constants are the full
    fit, so this is a regression guard (in-sample): MAE <= 1.05 and within 3 >= 96.5% are the held-out gates of the
    research, the full fit has to stay inside them with room.  Held-out numbers: tools/fit_ratings_model.py --cv."""
    import sys
    sys.path.insert(0, str(ROOT / 'tools'))
    import ratings_data
    target = pathlib.Path(SNAP) / 'ratings.json'
    stock = None
    if os.environ.get('OT24_CI_STOCK'):
        stock = {str(k): v for k, v in json.load(open(os.environ['OT24_CI_STOCK'], encoding='utf-8')).items()}
    rows = ratings_data.build_rows(RAW, str(target), stock)
    errs = {'F': [], 'D': [], 'G': []}
    for r in rows:
        if r['picked']:
            continue
        out = M.rate(ratings_data.record_of(r), datetime.date(*ratings_data.REF_DATE))
        if out.ovr is not None:
            errs[r['role']].append(out.ovr - r['ovr'])
    every = [e for v in errs.values() for e in v]
    mae = sum(abs(e) for e in every) / len(every)
    within3 = sum(abs(e) <= 3 for e in every) / len(every)
    print(f'model vs external copy: n={len(every)} MAE {mae:.3f} within3 {within3:.3f}')
    assert mae <= 1.05 and within3 >= 0.965
    assert sum(abs(e) for e in errs['F']) / len(errs['F']) <= 0.90
    assert sum(abs(e) for e in errs['D']) / len(errs['D']) <= 1.15
    assert sum(abs(e) for e in errs['G']) / len(errs['G']) <= 1.70


def test_a_stock_roster_checked_before_anyone_has_20_games_still_gets_growth_and_keeps_it_later():
    world, placed, data = stock_world(n=120, now_gp=5)                   # October: five games into the season
    early = ci.plan_estimated(world, placed, data, today=REF)
    assert all(r['grow'] for r in early['rows']) and sum(1 for r in early['rows'] if r['status'] == 'change') >= 30
    assert not any(b.get('grow') is False for b in apply_rows(world, early).values())      # nothing stored as "current"
    world2, placed2, data2 = stock_world(n=120)                          # the same roster, with a full season behind it
    again = ci.plan_estimated(world2, placed2, data2, today=REF)
    assert all(r['grow'] for r in again['rows'])                          # decided from three seasons, not this one


def test_a_partly_applied_roster_does_not_retarget_the_players_left_out():
    world, placed, data = stock_world(n=120)
    first = ci.plan_estimated(world, placed, data, today=REF)
    left = {r['id'] for r in first['rows'] if r['id'] % 4 == 0}           # 30 players unticked: too few to judge a roster
    bases = apply_rows(world, {'rows': [r for r in first['rows'] if r['id'] not in left]})
    again = ci.plan_estimated(world, placed, data, bases=bases, today=REF)
    assert {r['id']: r['new_overall'] for r in again['rows'] if r['id'] in left} == \
           {r['id']: r['new_overall'] for r in first['rows'] if r['id'] in left}
    assert all(r['status'] != 'change' for r in again['rows'] if r['id'] not in left)


def test_hand_lowering_many_players_adds_no_growth():
    world, placed, data = stock_world(n=120)
    first = ci.plan_estimated(world, placed, data, today=REF)
    bases = apply_rows(world, first)
    for w in range(1, 121):
        if w % 2:
            world.set_rating(w, 'hFLF', world.overall(w) - 3)             # 60 players toned down by hand
    again = ci.plan_estimated(world, placed, data, bases=bases, today=REF)
    assert written(again) == written(first) and all(r['grow'] == first_row['grow']
                                                    for r, first_row in zip(again['rows'], first['rows']))


def test_a_slot_whose_stored_entries_say_current_keeps_growth_off_for_the_rest():
    bases = {str(i): {'start': 70, 'grow': False} for i in range(1, M.ROSTER_MIN + 1)}
    assert ci._slot_is_current(bases) and not ci._slot_is_current({str(i): {'start': 70} for i in range(1, 300)})
    assert not ci._slot_is_current({k: v for k, v in list(bases.items())[:M.ROSTER_MIN - 1]})


# --- a player held up by the drop floor --------------------------------------------------------------------------------
def test_a_capped_player_has_groups_that_give_the_written_overall():
    """The floor holds the overall up, so the groups are lifted with it (the card must not be worth less than hFLF)."""
    bad = dict(I_F_goals=0, I_F_xGoals=1, I_F_shotsOnGoal=20, I_F_primaryAssists=0, I_F_secondaryAssists=1,
               OnIce_F_xGoals=8, OnIce_A_xGoals=45)
    for pos, role in (('C', 'F'), ('D', 'D')):
        free = M.rate(skater(pos=pos, role=role, **bad), REF)
        rating = M.rate(skater(pos=pos, role=role, **bad), REF, S=95.0)
        assert free.ovr < 95 - K.DROP_CAP == rating.ovr
        assert M.ci_overall(role, rating.groups) == rating.ovr


def test_the_written_overall_of_a_capped_player_is_the_one_his_attributes_give():
    world, placed, data = fake_world_and_data()
    season = ci.plan_estimated(world, placed, data, today=REF)['rows'][0]['season']
    bases = {str(w): {'start': world.overall(w), 'written': world.overall(w), 'S': 95.0, 'season': season}
             for w in (1, 2, 3, 4, 5, 6)}
    rows = {r['id']: r for r in ci.plan_estimated(world, placed, data, bases=bases, today=REF)['rows']}
    for w in (1, 2, 3, 4, 5, 6):
        row = rows[w]
        kind = overall.kind_of(world.group(w))
        attrs = {**players.attrs_of(world, w), **{a['key']: a['new'] for a in row['attrs']}}
        assert row['new_overall'] == 95 - K.DROP_CAP
        assert ci.overall_of(kind, row['groups']) == row['new_overall'] == overall.value(kind, attrs)


# --- NHL Edge bursts count this season only ----------------------------------------------------------------------------
def test_edge_bursts_are_rated_per_hour_of_this_season():
    """Edge counts this season's bursts, so the same skating early and late in a season must read the same."""
    rates = []
    for share in (0.15, 0.5, 1.0):
        rec = skater(cur={'icetime': 80000 * share}, edge=dict(EDGE, bursts=round(200 * share)))
        rates.append(M.skater_features(rec, REF, const=K.SKATER['F'])[0]['e_bursts60'])
        # the prior-season blend leaves this season's statistics out, not the season the bursts were counted in
        rates.append(M.skater_features(rec, REF, w=(0.0, 0.7, 0.3), const=K.SKATER['F'])[0]['e_bursts60'])
    assert max(rates) - min(rates) < 0.02, rates


def test_edge_bursts_without_ice_time_this_season_count_as_unknown():
    mean = dict(zip(K.SKATER['F']['features'], K.SKATER['F']['mu']))['e_bursts60']
    rec = skater()
    rec['mp'][0] = None
    assert M.skater_features(rec, REF, const=K.SKATER['F'])[0]['e_bursts60'] == mean


def test_club_stats_only_bursts_are_rated_per_hour_of_this_season():
    row = {'gamesPlayed': 40, 'avgTimeOnIcePerGame': 900, 'goals': 10, 'assists': 15, 'shots': 90}
    rec = dict(skater(), mp=[None] * 3, club=[row, dict(row, gamesPlayed=82), None], mp_down=True)
    got = M.skater_features(rec, REF, kind='club', const=K.SKATER_CLUB_ONLY['F'])[0]['e_bursts60']
    assert got == pytest.approx(math.log1p(EDGE['bursts'] / 10.0))
