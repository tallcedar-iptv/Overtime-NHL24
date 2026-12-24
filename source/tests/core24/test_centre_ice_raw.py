"""Centre Ice raw-stat ratings engine + MoneyPuck.com source tests (synthetic, no network).

Gated external validation runs only when OT24_CI_SNAPSHOT (baseline ratings.json folder) and OT24_CI_RAW_DIR
(raw MoneyPuck CSVs + web cache copy) are set; no snapshot data is committed.
"""
import csv
import glob
import hashlib
import io
import json
import math
import os
import pathlib
import re

import pytest

from nhl24_core import centre_ice as ci, players, sources, update
from nhl24_core import roster as roster_mod
from nhl24_core.errors import EditError
from nhl24_core.world import CODES, World, group as group_of


# --- MoneyPuck.com CSV parser fixtures -----------------------------------------------------------------------------
SK_COLS = ['playerId', 'season', 'name', 'team', 'position', 'situation', 'games_played', 'icetime', 'shifts',
           'I_F_goals', 'I_F_xGoals', 'I_F_shotsOnGoal', 'I_F_primaryAssists', 'I_F_secondaryAssists',
           'I_F_points', 'I_F_hits', 'I_F_takeaways', 'I_F_giveaways', 'I_F_penalityMinutes',
           'shotsBlockedByPlayer', 'OnIce_F_xGoals', 'OnIce_A_xGoals', 'OnIce_F_goals', 'OnIce_A_goals',
           'onIce_xGoalsPercentage', 'I_F_oZoneShiftStarts', 'I_F_dZoneShiftStarts', 'I_F_highDangerGoals',
           'I_F_highDangerxGoals', 'I_F_rebounds', 'faceoffsWon', 'faceoffsLost',
           'gameScore', 'onIce_corsiPercentage', 'onIce_fenwickPercentage', 'I_F_neutralZoneShiftStarts',
           'I_F_highDangerShots']
GL_COLS = ['playerId', 'season', 'name', 'team', 'situation', 'games_played', 'icetime', 'xGoals', 'goals',
           'ongoal', 'unblocked_shot_attempts', 'highDangerShots', 'highDangerxGoals', 'highDangerGoals',
           'lowDangerxGoals', 'lowDangerGoals', 'mediumDangerxGoals', 'mediumDangerGoals', 'xRebounds',
           'rebounds', 'xFreeze', 'freeze', 'blocked_shot_attempts']


def mp_skaters_csv(n=50, season=2026, situation='all', **overrides):
    buf = io.StringIO(newline='')
    w = csv.DictWriter(buf, fieldnames=SK_COLS)
    w.writeheader()
    for i in range(n):
        row = {'playerId': str(8480000 + i), 'season': str(season), 'name': f'Skater {i}', 'team': 'TOR',
               'position': 'C', 'situation': situation, 'games_played': '40', 'icetime': '30000',
               'shifts': '800', 'gameScore': '0.7', 'onIce_xGoalsPercentage': '0.53',
               'onIce_corsiPercentage': '0.51', 'onIce_fenwickPercentage': '0.50',
               'I_F_goals': '10', 'I_F_xGoals': '9.5', 'I_F_shotsOnGoal': '90',
               'I_F_primaryAssists': '12', 'I_F_secondaryAssists': '8', 'I_F_points': '30',
               'I_F_hits': '40', 'I_F_takeaways': '15', 'I_F_giveaways': '10', 'I_F_penalityMinutes': '12',
               'shotsBlockedByPlayer': '25', 'OnIce_F_xGoals': '32', 'OnIce_A_xGoals': '28',
               'OnIce_F_goals': '33', 'OnIce_A_goals': '27', 'I_F_oZoneShiftStarts': '100',
               'I_F_dZoneShiftStarts': '70', 'I_F_neutralZoneShiftStarts': '60',
               'I_F_highDangerGoals': '4', 'I_F_highDangerxGoals': '3.8', 'I_F_highDangerShots': '18',
               'I_F_rebounds': '6', 'faceoffsWon': '200', 'faceoffsLost': '180'}
        row.update({k: str(v) for k, v in overrides.items() if k in row})
        w.writerow(row)
    return buf.getvalue().encode('utf-8')


def mp_goalies_csv(n=10, season=2026, situation='all', **overrides):
    buf = io.StringIO(newline='')
    w = csv.DictWriter(buf, fieldnames=GL_COLS)
    w.writeheader()
    for i in range(n):
        row = {'playerId': str(8470000 + i), 'season': str(season), 'name': f'Goalie {i}', 'team': 'TOR',
               'situation': situation, 'games_played': '30', 'icetime': '108000', 'xGoals': '70',
               'goals': '65', 'ongoal': '900', 'unblocked_shot_attempts': '850', 'highDangerShots': '40',
               'highDangerxGoals': '12', 'highDangerGoals': '10', 'lowDangerxGoals': '30',
               'lowDangerGoals': '28', 'mediumDangerxGoals': '28', 'mediumDangerGoals': '27',
               'xRebounds': '50', 'rebounds': '48', 'xFreeze': '80', 'freeze': '82', 'blocked_shot_attempts': '150'}
        row.update({k: str(v) for k, v in overrides.items() if k in row})
        w.writerow(row)
    return buf.getvalue().encode('utf-8')


def test_parse_moneypuck_valid_and_filters_situation():
    body = sources.parse_moneypuck_skaters(mp_skaters_csv(52))
    assert body['season'] == 2026 and len(body['players']) == 52
    row = body['players']['8480001']
    assert row['playerId'] == 8480001 and row['season'] == 2026
    assert row['games_played'] == 40 and row['icetime'] == 30000.0
    assert row['I_F_goals'] == 10 and row['name'] == 'Skater 1'
    assert 'gameScore' in row and row['onIce_corsiPercentage'] == 0.51
    # Situation rows that are not all are ignored; the file may carry them.
    text = mp_skaters_csv(50).decode() + '\n'.join([
        ','.join(['8489999', '2026', 'Other', 'TOR', 'C', '5on5'] + ['0'] * (len(SK_COLS) - 6)),
        ','.join(['8489998', '2026', 'Other2', 'TOR', 'C', 'powerPlay'] + ['0'] * (len(SK_COLS) - 6)),
    ])
    body = sources.parse_moneypuck_skaters(text.encode())
    assert len(body['players']) == 50 and '8489999' not in body['players']
    goals = sources.parse_moneypuck_goalies(mp_goalies_csv(12))
    assert goals['season'] == 2026 and len(goals['players']) == 12
    g = goals['players']['8470003']
    assert g['games_played'] == 30 and g['xGoals'] == 70.0 and g['ongoal'] == 900


def test_parse_moneypuck_optional_columns_not_required():
    cols = [c for c in SK_COLS if c not in ('gameScore', 'onIce_corsiPercentage', 'onIce_fenwickPercentage',
                                            'I_F_neutralZoneShiftStarts', 'I_F_highDangerShots')]
    buf = io.StringIO(newline='')
    w = csv.DictWriter(buf, fieldnames=cols)
    w.writeheader()
    for i in range(50):
        row = {c: '1' for c in cols}
        row.update({'playerId': str(9000 + i), 'season': '2026', 'name': f'P{i}', 'team': 'TOR',
                    'position': 'D', 'situation': 'all', 'games_played': '10', 'icetime': '6000'})
        w.writerow(row)
    body = sources.parse_moneypuck_skaters(buf.getvalue().encode())
    assert len(body['players']) == 50 and body['players']['9000']['team'] == 'TOR'


def test_parse_moneypuck_rejects_bad_tables():
    with pytest.raises(sources.FormatError):
        sources.parse_moneypuck_skaters(b'<html>error</html>')
    with pytest.raises(sources.FormatError):
        sources.parse_moneypuck_skaters(b'')
    with pytest.raises(sources.FormatError):
        sources.parse_moneypuck_skaters(b'a,b,c\n1,2,3\n')
    with pytest.raises(sources.FormatError):
        sources.parse_moneypuck_skaters(mp_skaters_csv(49))           # too few skaters
    with pytest.raises(sources.FormatError):
        sources.parse_moneypuck_goalies(mp_goalies_csv(9))            # too few goalies
    # Duplicate id
    text = mp_skaters_csv(50).decode() + '\n'.join([
        ','.join(['8480000', '2026', 'Dup', 'TOR', 'C', 'all'] + ['0'] * (len(SK_COLS) - 6))])
    with pytest.raises(sources.FormatError):
        sources.parse_moneypuck_skaters(text.encode())
    # Non-numeric field
    with pytest.raises(sources.FormatError):
        sources.parse_moneypuck_skaters(mp_skaters_csv(50, icetime='fast'))
    # Two seasons in one table
    two = mp_skaters_csv(50).decode() + '\n'.join([
        ','.join(['8489997', '2025', 'Old', 'TOR', 'C', 'all'] + ['0'] * (len(SK_COLS) - 6))])
    with pytest.raises(sources.FormatError):
        sources.parse_moneypuck_skaters(two.encode())
    # Missing required column
    body = mp_skaters_csv(50).decode().splitlines()
    cut = [line.split(',', 1)[0] + ',' + line.split(',', 2)[2] for line in [body[0]]]  # not used
    header = body[0].replace('I_F_goals', 'I_F_bogus')
    with pytest.raises(sources.FormatError):
        sources.parse_moneypuck_skaters(('\n'.join([header] + body[1:])).encode())


def test_moneypuck_cache_stale_and_no_network_when_off(tmp_path, monkeypatch):
    sources.use_cache_dir(str(tmp_path))
    raw = mp_skaters_csv(50)
    calls = []

    def fake_get(url):
        calls.append(url)
        return raw
    monkeypatch.setattr(sources, '_get', fake_get)
    url = sources.MONEYPUCK.format(year=2026, kind='skaters')
    web = sources.Web(refresh=True, clock=lambda: 1000.0)
    first = web.read(url, sources.parse_moneypuck_skaters)
    assert first['season'] == 2026 and len(calls) == 1
    second = web.read(url, sources.parse_moneypuck_skaters)       # fresh cache, no new download
    assert second['season'] == 2026 and len(calls) == 1
    # refresh=False never reaches the network, even with an empty cache folder
    for name in os.listdir(tmp_path / 'web'):
        os.remove(tmp_path / 'web' / name)
    monkeypatch.setattr(sources, '_get', lambda url: (_ for _ in ()).throw(AssertionError('network')))
    with pytest.raises(sources.NoCopy):
        sources.Web(refresh=False).read(url, sources.parse_moneypuck_skaters)
    # A failed refresh falls back to the old saved copy and marks it saved.
    calls.clear()
    monkeypatch.setattr(sources, '_get', fake_get)
    sources.Web(refresh=True, clock=lambda: 1000.0).read(url, sources.parse_moneypuck_skaters)
    monkeypatch.setattr(sources, '_get', lambda url: (_ for _ in ()).throw(OSError('offline')))
    web2 = sources.Web(refresh=True, clock=lambda: 9999.0)
    got = web2.read(url, sources.parse_moneypuck_skaters)
    assert got['season'] == 2026 and web2.saved is True and web2.error is not None


# --- AHL hockeytech feed parser fixtures ----------------------------------------------------------------------------
def ahl_skater_row(i, pos='C', team='TOR', name=None, gp=40, goals=10, assists=12, shots=100, pp=2, pm=3, pim=20):
    return {'player_id': str(7000 + i), 'name': name or f'Ahl Skater {i}', 'active': '1', 'position': pos,
            'rookie': '0', 'team_code': team, 'games_played': str(gp), 'goals': str(goals), 'assists': str(assists),
            'points': str(goals + assists), 'points_per_game': '0.55', 'shots': str(shots), 'plus_minus': str(pm),
            'penalty_minutes': str(pim), 'power_play_goals': str(pp), 'short_handed_goals': '0',
            'shootout_goals': '0', 'shootout_attempts': '0', 'shootout_winning_goals': '0',
            'shootout_percentage': '0.0', 'penalty_minutes_per_game': '0.50', 'rank': i + 1}


def ahl_goalie_row(i, team='TOR', name=None, gp=30, saves=850, shots=940, svpct='0.904', ga=90, gaa='2.60',
                   minutes='1800:00', wins=18, shutouts=2):
    return {'player_id': str(8000 + i), 'name': name or f'Ahl Goalie {i}', 'active': '1', 'team_code': team,
            'rookie': '0', 'games_played': str(gp), 'minutes_played': minutes, 'saves': str(saves),
            'shots': str(shots), 'save_percentage': str(svpct), 'goals_against': str(ga),
            'goals_against_average': str(gaa), 'wins': str(wins), 'losses': '8', 'ot_losses': '2',
            'shutouts': str(shutouts), 'shootout_goals_against': '0', 'shootout_attempts': '0', 'goals': '0',
            'assists': '1', 'points': '1', 'penalty_minutes': '2', 'shootout_percentage': '0.000', 'rank': i + 1}


def ahl_json(rows):
    return ('(' + json.dumps([{'sections': [{'title': '', 'data': [{'row': r} for r in rows]}]}]) + ')').encode()


def ahl_skaters_fixture(n=50):
    rows = []
    for i in range(n):
        pos = ('C', 'LW', 'RW', 'D')[i % 4]
        rows.append(ahl_skater_row(i, pos=pos))
    rows.append({'player_id': '99999', 'name': 'Goal In Skater View', 'position': 'G', 'team_code': 'TOR',
                 'games_played': '10', 'goals': '0', 'assists': '0', 'points': '0', 'shots': '0', 'plus_minus': '0',
                 'penalty_minutes': '0', 'power_play_goals': '0', 'short_handed_goals': '0'})
    return ahl_json(rows)


def ahl_goalies_fixture(n=10):
    return ahl_json([ahl_goalie_row(i) for i in range(n)])


def ahl_bootstrap_fixture(seasons=(94, 90, 86), teams=None):
    if teams is None:
        teams = [{'id': '-1', 'name': 'All Teams'},
                 {'id': '440', 'name': 'Abbotsford Canucks', 'team_code': 'ABB'},
                 {'id': '319', 'name': 'Hershey Bears', 'team_code': 'HER'},
                 {'id': '384', 'name': 'Charlotte Checkers', 'team_code': 'CLT'}]
    body = {'current_season_id': str(seasons[0]),
            'regularSeasons': [{'id': str(s), 'name': f'{2000 + s}-{str(2001 + s)[-2:]} Regular Season',
                                'start_date': '2026-10-01'} for s in seasons],
            'teams': teams}
    return ahl_json([body])[1:-1].encode() if False else ('(' + json.dumps(body) + ')').encode()


def test_parse_ahl_stats_skaters_goalies_bootstrap():
    sk = sources.parse_ahl_stats_skaters(ahl_skaters_fixture(52), 94)
    assert sk['season'] == 94 and len(sk['players']) == 52
    assert '99999' not in sk['players']          # goalie row in the skaters view is left to the goalie feed
    row = sk['players']['7001']
    assert row['player_id'] == 7001 and row['name'] == 'Ahl Skater 1' and row['position'] == 'LW'
    assert row['games_played'] == 40 and row['goals'] == 10 and row['points'] == 22 and row['shots'] == 100
    gl = sources.parse_ahl_stats_goalies(ahl_goalies_fixture(12), 90)
    assert gl['season'] == 90 and len(gl['players']) == 12
    g = gl['players']['8002']
    assert g['games_played'] == 30 and g['shots_against'] == 940 and g['saves'] == 850
    assert g['minutes_played'] == 1800.0 and g['save_percentage'] == 0.904 and g['goals_against'] == 90
    assert g['wins'] == 18 and g['shutouts'] == 2
    boot = sources.parse_ahl_bootstrap(ahl_bootstrap_fixture((94, 90, 86)))
    assert boot['current_season'] == '94' and boot['seasons'] == [94, 90, 86]
    assert [t['code'] for t in boot['teams']] == ['ABB', 'HER', 'CLT']


def test_parse_ahl_stats_rejects_bad_pages():
    with pytest.raises(sources.FormatError):
        sources.parse_ahl_stats_skaters(b'not json')
    with pytest.raises(sources.FormatError):
        sources.parse_ahl_stats_skaters(b'({"error": "InvalidView error: players"})')
    with pytest.raises(sources.FormatError):
        sources.parse_ahl_stats_skaters(b'([{"sections": [{"data": []}]}])')
    with pytest.raises(sources.FormatError):
        sources.parse_ahl_stats_skaters(ahl_skaters_fixture(49))            # too few skaters
    with pytest.raises(sources.FormatError):
        sources.parse_ahl_stats_goalies(ahl_goalies_fixture(9))             # too few goalies
    bad = ahl_skater_row(1)
    bad.pop('points')
    rows = [ahl_skater_row(i) for i in range(50)]
    rows[0] = bad
    with pytest.raises(sources.FormatError):
        sources.parse_ahl_stats_skaters(ahl_json(rows))
    rows = [ahl_skater_row(i) for i in range(50)]
    rows[0]['goals'] = 'many'
    with pytest.raises(sources.FormatError):
        sources.parse_ahl_stats_skaters(ahl_json(rows))
    rows = [ahl_skater_row(i) for i in range(50)] + [ahl_skater_row(1)]
    with pytest.raises(sources.FormatError):
        sources.parse_ahl_stats_skaters(ahl_json(rows))                     # duplicate id
    rows = [ahl_skater_row(i) for i in range(50)]
    rows[0]['position'] = 'X'
    with pytest.raises(sources.FormatError):
        sources.parse_ahl_stats_skaters(ahl_json(rows))
    rows = [ahl_goalie_row(i) for i in range(10)]
    rows[0]['minutes_played'] = 'ages'
    with pytest.raises(sources.FormatError):
        sources.parse_ahl_stats_goalies(ahl_json(rows))
    with pytest.raises(sources.FormatError):
        sources.parse_ahl_bootstrap(b'({"current_season_id": "94", "regularSeasons": [], "teams": []})')
    with pytest.raises(sources.FormatError):
        sources.parse_ahl_bootstrap(b'({"error": "x"})')


def test_ahl_stats_cache_stale_and_no_network_when_off(tmp_path, monkeypatch):
    sources.use_cache_dir(str(tmp_path))
    raw = ahl_skaters_fixture(50)
    calls = []

    def fake_get(url):
        calls.append(url)
        return raw
    monkeypatch.setattr(sources, '_get', fake_get)
    url = sources.AHL + '&view=players&season=94&season_id=94&limit=5000&position=skaters'
    web = sources.Web(refresh=True, clock=lambda: 1000.0)
    got = web.read(url, lambda raw: sources.parse_ahl_stats_skaters(raw, 94))
    assert len(got['players']) == 50 and len(calls) == 1
    web.read(url, lambda raw: sources.parse_ahl_stats_skaters(raw, 94))
    assert len(calls) == 1
    for name in os.listdir(tmp_path / 'web'):
        os.remove(tmp_path / 'web' / name)
    monkeypatch.setattr(sources, '_get', lambda url: (_ for _ in ()).throw(AssertionError('network')))
    with pytest.raises(sources.NoCopy):
        sources.Web(refresh=False).read(url, lambda raw: sources.parse_ahl_stats_skaters(raw, 94))
    monkeypatch.setattr(sources, '_get', fake_get)
    sources.Web(refresh=True, clock=lambda: 1000.0).read(url, lambda raw: sources.parse_ahl_stats_skaters(raw, 94))
    monkeypatch.setattr(sources, '_get', lambda url: (_ for _ in ()).throw(OSError('offline')))
    web2 = sources.Web(refresh=True, clock=lambda: 9999.0)
    got2 = web2.read(url, lambda raw: sources.parse_ahl_stats_skaters(raw, 94))
    assert len(got2['players']) == 50 and web2.saved is True and web2.error is not None


# --- raw-stat engine -----------------------------------------------------------------------------------------------
class FakeWorld:
    def __init__(self, specs, team_names=None):
        self._p, self._vals, self.rated = {}, {}, {}
        self._team_names = dict(team_names or {})
        for spec in specs:
            w = spec['id']
            pos = spec.get('pos', 'C')
            grp = group_of(pos)
            self._p[w] = {'first': spec.get('first', 'Test'), 'last': spec.get('last', 'Player'),
                          'pos': pos, 'club': spec.get('club', 1), 'group': grp}
            vals = {tag: 50 for tag in set(players.tags(grp).values()) | set(players.SKATER_BEHIND)
                    | set(players.GOALIE_BEHIND) | {'hFLF', 'QgFs', 'QoMA', 'mBef', 'JGFa'}}
            if 'overall' in spec:
                vals['hFLF'] = spec['overall']
            self._vals[w] = vals
            self.rated[w] = ('dSvy' if grp != 'G' else 'mHuy', 0)
        self.CODES = CODES

    def name(self, w):
        p = self._p[w]
        return f"{p['first']} {p['last']}".strip()

    def first(self, w):
        return self._p[w]['first']

    def position(self, w):
        return self._p[w]['pos']

    def group(self, w):
        return self._p[w]['group']

    def club(self, w):
        return self._p[w]['club']

    def team_name(self, number):
        if number in self._team_names:
            return self._team_names[number]
        return f'{CODES.get(number, "?")} Team'

    def rating(self, w, tag):
        return self._vals[w].get(tag, 50)

    def set_rating(self, w, tag, value):
        self._vals[w][tag] = value

    def overall(self, w):
        return self.rating(w, 'hFLF')

    def ids(self):
        return set(self._p)


def _mp_row(pid=8480001, season=2026, goals=10, xg=9.5, shots=90, gp=40, ice=30000, **extra):
    row = {'playerId': pid, 'season': season, 'name': 'Test Player', 'team': 'TOR', 'position': 'C',
           'games_played': gp, 'icetime': ice, 'shifts': 800, 'gameScore': 0.7,
           'onIce_xGoalsPercentage': 0.53, 'onIce_corsiPercentage': 0.51, 'onIce_fenwickPercentage': 0.50,
           'I_F_goals': goals, 'I_F_xGoals': xg, 'I_F_shotsOnGoal': shots, 'I_F_primaryAssists': 12,
           'I_F_secondaryAssists': 8, 'I_F_points': goals + 20, 'I_F_hits': 40, 'I_F_takeaways': 15,
           'I_F_giveaways': 10, 'I_F_penalityMinutes': 12, 'shotsBlockedByPlayer': 25,
           'OnIce_F_xGoals': 32, 'OnIce_A_xGoals': 28, 'OnIce_F_goals': 33, 'OnIce_A_goals': 27,
           'I_F_oZoneShiftStarts': 100, 'I_F_dZoneShiftStarts': 70, 'I_F_neutralZoneShiftStarts': 60,
           'I_F_highDangerGoals': 4, 'I_F_highDangerxGoals': 3.8, 'I_F_highDangerShots': 18,
           'I_F_rebounds': 6, 'faceoffsWon': 200, 'faceoffsLost': 180}
    row.update(extra)
    return row


def _goalie_row(pid=8470001, season=2026, gp=30, goals=65, ongoal=900, xg=70, rebounds=48, xrebounds=50):
    return {'playerId': pid, 'season': season, 'name': 'Test Goalie', 'team': 'TOR', 'games_played': gp,
            'icetime': 108000, 'xGoals': xg, 'goals': goals, 'ongoal': ongoal,
            'unblocked_shot_attempts': 850, 'highDangerShots': 40, 'highDangerxGoals': 12,
            'highDangerGoals': 10, 'lowDangerxGoals': 30, 'lowDangerGoals': 28, 'mediumDangerxGoals': 28,
            'mediumDangerGoals': 27, 'xRebounds': xrebounds, 'rebounds': rebounds, 'xFreeze': 80,
            'freeze': 82, 'blocked_shot_attempts': 150}


def _data(skater_rows=None, goalie_rows=None, edge=None, club_skaters=None, club_goalies=None):
    seasons = {str(y): {'skaters': None, 'goalies': None} for y in (2026, 2025, 2024)}
    for y, rows in (skater_rows or {}).items():
        seasons[str(y)]['skaters'] = {'season': y, 'players': {str(r['playerId']): r for r in rows}}
    for y, rows in (goalie_rows or {}).items():
        seasons[str(y)]['goalies'] = {'season': y, 'players': {str(r['playerId']): r for r in rows}}
    return {'moneypuck': {'years': [2026, 2025, 2024], 'seasons': seasons},
            'ratings': {'seasons': [20262027, 20252026, 20242025],
                        'players': {**(club_skaters or {}), **(club_goalies or {})},
                        'edge': edge or {}}}


def test_estimate_groups_skater_goalie_and_low_gp():
    cur = ci.skater_season_features(_mp_row(), {'speed': 23.0, 'bursts': 50, 'shot': 92, 'avgshot': 55,
                                                'dzone': 0.42}, {'gamesPlayed': 40, 'plusMinus': 4,
                                                                 'powerPlayGoals': 3, 'shots': 90})
    prev = ci.skater_season_features(_mp_row(season=2025, goals=8, xg=8.5), None, None, False)
    groups, reason = ci.estimate_groups({'role': 'F', 'gp': 40, 'start': 80, 'cur': cur, 'prev': prev})
    assert reason == '' and set(groups) == set(ci.SKATER_GROUPS)
    assert all(1 <= v <= 99 and isinstance(v, int) for v in groups.values())
    # gp <= 3 shifts groups so the proven overall equals start
    low, reason = ci.estimate_groups({'role': 'F', 'gp': 2, 'start': 84, 'cur': cur, 'prev': prev})
    assert reason == '' and ci.overall_of('F', low) == 84
    low_prev = ci.estimate_groups({'role': 'F', 'gp': 0, 'start': 70, 'cur': {}, 'prev': None, 'prev2': prev})
    assert low_prev[0] is not None and ci.overall_of('F', low_prev[0]) == 70
    # Goalie gp=0 -> prior offset vector, overall start
    g, reason = ci.estimate_groups({'role': 'G', 'gp': 0, 'start': 82})
    assert g == {'reflex': 83, 'control': 81, 'athletics': 80} and reason == ''
    # Goalie with stats
    gf = ci.goalie_features_from_seasons(_goalie_row(), None, None,
                                         {'gamesPlayed': 30, 'gamesStarted': 28}, None, None, 30, 82)
    g2, reason = ci.estimate_groups({'role': 'G', 'gp': 30, 'start': 82, 'goalie_features': gf})
    assert reason == '' and set(g2) == set(ci.GOALIE_GROUPS)
    assert ci.overall_of('G', g2) == ci._predict_goalie(gf, 82, 30)[1]
    # Picked skater/goalie kept verbatim
    picked = {'shoot': 90, 'puck': 90, 'sense': 90, 'skate': 90, 'physical': 90, 'defense': 90}
    pg, _ = ci.estimate_groups({'role': 'F', 'gp': 82, 'start': 70, 'cur': cur, 'picked': True, 'groups': picked})
    assert pg == picked


def _ahl_data(skaters=None, goalies=None, teams=None, seasons=(94, 90, 86)):
    """data['ahl_stats'] with compact rows directly (the shape the parsers return)."""
    players = {str(s): {'skaters': None, 'goalies': None} for s in seasons}
    def inp(rows):
        return {'season': seasons[0], 'players': {str(r['player_id']): r for r in rows}}
    if skaters is not None:
        players[str(seasons[0])]['skaters'] = inp(skaters)
    if goalies is not None:
        players[str(seasons[0])]['goalies'] = inp(goalies)
    return {'seasons': list(seasons), 'current_season': str(seasons[0]), 'teams': teams or [],
            'players': players}


def _ahl_sk(pid, name, pos='C', team='LAV', gp=40, goals=10, assists=12, shots=100, pp=2, pm=3, pim=20):
    return {'player_id': pid, 'name': name, 'position': pos, 'team_code': team, 'games_played': gp,
            'goals': goals, 'assists': assists, 'points': goals + assists, 'shots': shots, 'plus_minus': pm,
            'penalty_minutes': pim, 'power_play_goals': pp, 'short_handed_goals': 0}


def _ahl_gl(pid, name, team='LAV', gp=30, saves=850, shots=940, ga=90, minutes=1800.0, wins=18, so=2):
    return {'player_id': pid, 'name': name, 'team_code': team, 'games_played': gp, 'minutes_played': minutes,
            'saves': saves, 'shots_against': shots, 'save_percentage': saves / shots if shots else 0.0,
            'goals_against': ga, 'goals_against_average': ga * 60 / minutes if minutes else 0.0,
            'wins': wins, 'losses': 8, 'ot_losses': 2, 'shutouts': so}


def test_plan_estimated_shapes_scope_nhl_ahl_and_counts():
    world = FakeWorld([
        {'id': 1, 'first': 'Test', 'last': 'Player', 'pos': 'C', 'club': 1, 'overall': 75},
        {'id': 2, 'first': 'Ahl', 'last': 'Star', 'pos': 'C', 'club': 50, 'overall': 65},
        {'id': 3, 'first': 'Ahl', 'last': 'Grinder', 'pos': 'LW', 'club': 50, 'overall': 65},
        {'id': 4, 'first': 'Ahl', 'last': 'Goalie', 'pos': 'G', 'club': 50, 'overall': 65},
        {'id': 5, 'first': 'Ahl', 'last': 'Missing', 'pos': 'LD', 'club': 50, 'overall': 66},
        {'id': 6, 'first': 'Echl', 'last': 'Guy', 'pos': 'C', 'club': 70, 'overall': 60},
        {'id': 7, 'first': 'Free', 'last': 'Agent', 'pos': 'C', 'club': 0, 'overall': 60},
    ])
    sk = [_ahl_sk(1, 'Ahl Star', 'C', gp=40, goals=38, assists=42, shots=160, pp=12, pm=25, pim=18),
          _ahl_sk(2, 'Ahl Grinder', 'LW', gp=40, goals=2, assists=4, shots=38, pp=0, pm=-18, pim=90),
          _ahl_sk(3, 'Ahl Unused', 'D', gp=40)]
    gl = [_ahl_gl(4, 'Ahl Goalie', gp=35, saves=920, shots=960, ga=50, minutes=2100.0, wins=26, so=4)]
    data = _data(skater_rows={2026: [_mp_row(pid=9001)], 2025: [_mp_row(pid=9001, season=2025)]},
                 edge={'9001': {'speed': 23.0, 'bursts': 50, 'shot': 92, 'avgshot': 55, 'dzone': 0.42}},
                 club_skaters={'9001': {20262027: {'gamesPlayed': 40, 'plusMinus': 4, 'powerPlayGoals': 3,
                                                   'shots': 90}}})
    data['ahl_stats'] = _ahl_data(sk, gl)
    placed = {1: ({'nhl': 9001, 'first': 'Test', 'last': 'Player', 'position': 'C', 'birth': '2000-01-01'}, 1)}
    plan = ci.plan_estimated(world, placed, data, edited={1})
    assert set(plan) == {'rows', 'counts', 'unmatched', 'notes', 'feed'}
    assert plan['counts'] == {'change': 4, 'same': 0, 'skipped': 1, 'unmatched': 0,
                              'outside': 2, 'total': 7, 'nhl_ahl': 5}
    assert [r['id'] for r in plan['rows']] == [1, 2, 3, 4, 5]
    assert {r['league'] for r in plan['rows']} == {'NHL', 'AHL'}
    assert plan['feed']['row_count'] == 5 and plan['feed']['total_rows'] == 7 and plan['feed']['outside'] == 2
    by = {r['id']: r for r in plan['rows']}
    assert set(by[1]) == {'id', 'nhl_id', 'name', 'team', 'team_name', 'position', 'league', 'type', 'overall',
                          'new_overall', 'groups', 'weeks', 'status', 'confidence', 'reason', 'attrs', 'notes'}
    assert set(by[1]['groups']) == set(ci.SKATER_GROUPS)
    assert by[1]['status'] == 'change' and by[1]['new_overall'] == ci.overall_of('F', by[1]['groups'])
    assert any('changed this player by hand' in n for n in by[1]['notes'])
    assert set(by[2]['groups']) == set(ci.SKATER_GROUPS) and by[2]['new_overall'] > by[3]['new_overall'] + 5
    assert 70 <= by[2]['new_overall'] <= 86 and 55 <= by[3]['new_overall'] <= 75
    assert set(by[4]['groups']) == set(ci.GOALIE_GROUPS)
    assert ci.overall_of('G', by[4]['groups']) == by[4]['new_overall']
    assert 65 <= by[4]['new_overall'] <= 86
    # Missing AHL raw data: kept unchanged, low confidence reason, not hidden or outside
    assert by[5]['status'] == 'skipped' and by[5]['confidence'] == 'low'
    assert by[5]['new_overall'] == 66 and by[5]['attrs'] == []
    assert 'no AHL statistics' in by[5]['reason']
    assert sum(plan['counts'][k] for k in ('change', 'same', 'skipped', 'unmatched')) == plan['counts']['nhl_ahl']
    assert plan['counts']['nhl_ahl'] + plan['counts']['outside'] == plan['counts']['total']
    assert 'outside the model scope' in ' '.join(plan['notes'])
    small = {'fightingSkill', 'discipline', 'aggression', 'faceoffs'}     # no weight in the formula: left as they were
    assert not [c for r in plan['rows'] for c in r['attrs'] if c['key'] in small]
    json.dumps(plan)


def test_plan_estimated_goalie_high_save_and_low_gp_prior():
    world = FakeWorld([
        {'id': 1, 'first': 'Good', 'last': 'Starter', 'pos': 'G', 'club': 50, 'overall': 62},
        {'id': 2, 'first': 'Weak', 'last': 'Backup', 'pos': 'G', 'club': 50, 'overall': 62},
        {'id': 3, 'first': 'Thin', 'last': 'Sample', 'pos': 'G', 'club': 50, 'overall': 68},
    ])
    gl = [_ahl_gl(1, 'Good Starter', gp=35, saves=920, shots=960, ga=50, minutes=2100.0, wins=26, so=4),
          _ahl_gl(2, 'Weak Backup', gp=20, saves=420, shots=500, ga=80, minutes=1100.0, wins=3, so=0),
          _ahl_gl(3, 'Thin Sample', gp=2, saves=30, shots=34, ga=4, minutes=120.0, wins=1, so=0)]
    data = _data()
    data['ahl_stats'] = _ahl_data([], gl)
    plan = ci.plan_estimated(world, {}, data)
    by = {r['id']: r for r in plan['rows']}
    assert by[1]['new_overall'] > by[2]['new_overall'] + 5
    assert by[3]['status'] == 'skipped' and by[3]['new_overall'] == 68 and by[3]['attrs'] == []
    assert by[3]['confidence'] == 'low' and 'AHL' in by[3]['reason']


def test_plan_estimated_ahl_matches_accented_names_by_team_when_needed():
    world = FakeWorld([
        {'id': 1, 'first': 'Jean', 'last': 'Bélanger', 'pos': 'LD', 'club': 50, 'overall': 65},
    ], team_names={50: 'Laval', 51: 'Abbotsford'})
    teams = [{'id': '415', 'name': 'Laval Rocket', 'code': 'LAV'},
             {'id': '440', 'name': 'Abbotsford Canucks', 'code': 'ABB'}]
    sk = [_ahl_sk(10, 'Jean Belanger', 'D', team='LAV', gp=40, goals=2, assists=4, shots=40, pp=0, pm=-10, pim=60),
          _ahl_sk(11, 'Jean Belanger', 'D', team='ABB', gp=40, goals=15, assists=30, shots=140, pp=7, pm=20, pim=20)]
    data = _data()
    data['ahl_stats'] = _ahl_data(sk, [], teams=teams)
    plan = ci.plan_estimated(world, {}, data)
    row = plan['rows'][0]
    assert row['league'] == 'AHL' and row['status'] == 'change'
    assert row['groups']['shoot'] < 75 and row['new_overall'] < 72     # matched the Laval low scorer, not Abbotsford's


def test_nhl_missing_raw_and_picked_and_unplaced_are_kept():
    world = FakeWorld([
        {'id': 1, 'first': 'No', 'last': 'Edge', 'pos': 'C', 'overall': 75},
        {'id': 2, 'first': 'No', 'last': 'Stats', 'pos': 'LW', 'overall': 75},
        {'id': 3, 'first': 'Pick', 'last': 'Player', 'pos': 'C', 'overall': 75},
        {'id': 4, 'first': 'Ghost', 'last': 'Player', 'pos': 'C', 'overall': 70},
    ])
    data = _data({2026: [_mp_row(pid=9001)], 2025: [_mp_row(pid=9001, season=2025)]})
    placed = {
        1: ({'nhl': 9001, 'first': 'No', 'last': 'Edge', 'position': 'C', 'birth': '2000-01-01'}, 1),
        2: ({'nhl': 9002, 'first': 'No', 'last': 'Stats', 'position': 'C', 'birth': '2000-01-01'}, 1),
        3: ({'nhl': 9005, 'first': 'Pick', 'last': 'Player', 'position': 'C', 'birth': '2000-01-01'}, 1),
    }
    bases = {'3': {'picked': True, 'start': 75, 'prior_g': {k: 80 for k in ci.SKATER_GROUPS}, 'written': 75}}
    plan = ci.plan_estimated(world, placed, data, bases=bases, edited={1})
    by = {r['id']: r for r in plan['rows']}
    assert by[1]['confidence'] == 'low' and any('no NHL Edge' in n for n in by[1]['notes'])
    assert any('changed this player by hand' in n for n in by[1]['notes'])
    assert by[2]['status'] == 'skipped' and by[2]['confidence'] == 'low'
    assert 'no MoneyPuck' in by[2]['reason'] and by[2]['new_overall'] == 75 and by[2]['attrs'] == []
    assert by[3]['status'] == 'skipped' and by[3]['groups'] == {k: 80 for k in ci.SKATER_GROUPS}
    assert by[4]['status'] == 'skipped' and by[4]['reason'] and world.ids() == {1, 2, 3, 4}


def test_update_run_ratings_writes_attributes_and_proven_overall_directly():
    world = FakeWorld([{'id': 1, 'first': 'Test', 'last': 'Player', 'pos': 'C', 'outside': 75}])
    world._vals[1]['hFLF'] = 68
    data = _data({2026: [_mp_row(pid=9001)], 2025: [_mp_row(pid=9001, season=2025)]},
                 edge={'9001': {'speed': 23.0, 'bursts': 50, 'shot': 92, 'avgshot': 55, 'dzone': 0.42}},
                 club_skaters={'9001': {20262027: {'gamesPlayed': 40, 'plusMinus': 4, 'powerPlayGoals': 3,
                                                   'shots': 90}}})
    placed = {1: ({'nhl': 9001, 'first': 'Test', 'last': 'Player', 'position': 'C', 'birth': '2000-01-01'}, 1)}
    hand = {'club': set(), 'number': set(), 'letter': set(), 'lines': set()}
    run = update.Run(world, data, {**update.DEFAULTS, 'ratings': True}, [], hand)
    run.place = placed
    run._ratings()
    assert run.ratings and run.ratings[0]['id'] == 1
    change = next(c for c in run.changes if c['key'] == 'rating:1')
    assert change['switch'] == 'ratings' and change['kind'] == 'rating'
    row = run.ratings[0]
    assert world.overall(1) == row['new_overall'] and isinstance(row['new_overall'], int)
    assert row['new_overall'] == ci.overall_of('F', row['groups'])
    tags = players.tags('F')
    assert all(world.rating(1, tags[a['key']]) == a['new'] for a in row['attrs'])
    # A second run with the bases the app keeps finds him already up to date (no change).
    world2 = FakeWorld([{'id': 1, 'first': 'Test', 'last': 'Player', 'pos': 'C'}])
    world2._vals[1].update({tags[a['key']]: a['new'] for a in row['attrs']})
    world2._vals[1]['hFLF'] = row['new_overall']
    run2 = update.Run(world2, data, {**update.DEFAULTS, 'ratings': True}, [], hand,
                      bases={'1': {'start': 68, 'prior_g': row['groups'], 'written': row['new_overall']}})
    run2.place = placed
    run2._ratings()
    assert not [c for c in run2.changes if c['key'] == 'rating:1']
    assert run2.ratings[0]['status'] == 'same' and run2.ratings[0]['attrs'] == []


# --- gather wiring, controller-entry raw preview/replan and no-auto-network ------------------------------------------
def _roster_jsons(special=None):
    out = {}
    for ci_i, code in enumerate(sources.CLUBS):
        rows = []
        seq = 100000 + ci_i * 100
        for i in range(2):
            rows.append({'nhl': seq + i, 'first': 'Goal', 'last': f'Keeper{ci_i}_{i}', 'birth': '1995-01-01',
                         'position': 'G', 'number': 1 + i, 'hand': 'L', 'height': 74, 'weight': 190})
        for i in range(5):
            rows.append({'nhl': seq + 10 + i, 'first': 'Def', 'last': f'Man{ci_i}_{i}', 'birth': '1998-01-01',
                         'position': 'D', 'number': 10 + i, 'hand': 'L', 'height': 74, 'weight': 195})
        for i in range(9):
            pos = ('C', 'L', 'R')[i % 3]
            rows.append({'nhl': seq + 20 + i, 'first': 'Fwd', 'last': f'Man{ci_i}_{i}', 'birth': '1999-01-01',
                         'position': pos, 'number': 20 + i, 'hand': 'R', 'height': 72, 'weight': 190})
        if special and code == 'TOR':
            rows.append(special)
        out[code] = rows
    return out


def _roster_page(rows):
    groups = {'forwards': [], 'defensemen': [], 'goalies': []}
    for p in rows:
        key = {'D': 'defensemen', 'G': 'goalies'}.get(p['position'], 'forwards')
        groups[key].append({'id': p['nhl'], 'firstName': {'default': p['first']},
                            'lastName': {'default': p['last']}, 'sweaterNumber': p.get('number'),
                            'positionCode': p['position'], 'shootsCatches': p.get('hand', 'L'),
                            'heightInInches': p.get('height', 72), 'weightInPounds': p.get('weight', 190),
                            'birthDate': p['birth'], 'birthCity': {'default': 'Testville'},
                            'birthCountry': 'CAN'})
    return json.dumps(groups).encode()


def test_gather_moneypuck_wiring_cache_and_no_network_when_off(tmp_path, monkeypatch):
    monkeypatch.setattr(sources, '_cache_dir', str(tmp_path / 'cache'))
    rosters = _roster_jsons()
    asked = []

    def fake_get(url):
        asked.append(url)
        if m := re.search(r'/roster/(\w+)/current$', url):
            return _roster_page(rosters[m[1]])
        if re.search(r'/club-stats/\w+/now$', url):
            return json.dumps({'season': 20262027, 'skaters': [], 'goalies': []}).encode()
        if m := re.search(r'moneypuck\.com/moneypuck/playerData/seasonSummary/(\d+)/regular/(skaters|goalies)\.csv$',
                          url):
            year = int(m[1])
            return mp_skaters_csv(50, season=year) if m[2] == 'skaters' else mp_goalies_csv(10, season=year)
        raise AssertionError(url)

    monkeypatch.setattr(sources, '_get', fake_get)
    progress = []
    data = sources.gather({'nhl', 'stats', 'moneypuck'}, list(sources.CLUBS), refresh=True,
                          progress=lambda *a: progress.append(a))
    assert data['moneypuck']['years'] == [2026, 2025, 2024]
    for year in (2026, 2025, 2024):
        season = data['moneypuck']['seasons'][str(year)]
        assert season['skaters']['season'] == year and len(season['skaters']['players']) == 50
        assert season['goalies']['season'] == year and len(season['goalies']['players']) == 10
        assert '8480000' in season['skaters']['players'] and '8470000' in season['goalies']['players']
    by_key = {x['key']: x for x in data['sources']}
    assert by_key['moneypuck']['name'] == 'MoneyPuck.com'
    assert by_key['moneypuck']['problem'] == '' and by_key['moneypuck']['saved'] is False
    assert sum('moneypuck.com' in u for u in asked) == 6
    assert progress and all(0 <= done <= total for _text, done, total in progress)
    # refresh=False works from the saved copies only; no request may touch the network.
    calls = len(asked)
    monkeypatch.setattr(sources, '_get',
                        lambda url: (_ for _ in ()).throw(AssertionError(f'network: {url}')))
    cached = sources.gather({'nhl', 'stats', 'moneypuck'}, list(sources.CLUBS), refresh=False)
    assert len(asked) == calls
    assert len(cached['moneypuck']['seasons']['2026']['skaters']['players']) == 50
    cby = {x['key']: x for x in cached['sources']}
    assert cby['moneypuck']['saved'] is True and cby['moneypuck']['problem'] == ''
    # Asking for moneypuck without the stats part still fetches/uses the current season year.
    only = sources.gather({'nhl', 'moneypuck'}, list(sources.CLUBS), refresh=False)
    assert only['moneypuck']['years'] == [2026, 2025, 2024]
    assert only['stats'] == {}
    assert len(asked) == calls


def test_gather_ahl_stats_wiring_cache_and_no_network_when_off(tmp_path, monkeypatch):
    monkeypatch.setattr(sources, '_cache_dir', str(tmp_path / 'cache'))
    rosters = _roster_jsons()
    asked = []

    def fake_get(url):
        asked.append(url)
        if m := re.search(r'/roster/(\w+)/current$', url):
            return _roster_page(rosters[m[1]])
        if 'view=bootstrap' in url:
            return ahl_bootstrap_fixture((94, 90, 86))
        if m := re.search(r'view=players.*season=(\d+).*position=skaters', url):
            return ahl_skaters_fixture(52)
        if m := re.search(r'view=players.*season=(\d+).*position=goalies', url):
            return ahl_goalies_fixture(10)
        raise AssertionError(url)

    monkeypatch.setattr(sources, '_get', fake_get)
    data = sources.gather({'nhl', 'ahl_stats'}, list(sources.CLUBS), refresh=True)
    a = data['ahl_stats']
    assert a['current_season'] == '94' and a['seasons'] == [94, 90, 86]
    assert set(a['players']) == {'94', '90', '86'}
    for sid in ('94', '90', '86'):
        assert len(a['players'][sid]['skaters']['players']) == 52
        assert len(a['players'][sid]['goalies']['players']) == 10
    assert sum('view=players' in u and 'season=90' in u for u in asked) == 2
    assert sum('season_id=90' in u for u in asked) == 2
    by_key = {x['key']: x for x in data['sources']}
    assert by_key['ahl_stats']['name'] == 'AHL stats' and by_key['ahl_stats']['problem'] == ''
    assert by_key['ahl_stats']['saved'] is False
    # refresh=False reads only saved copies and never touches the network.
    calls = len(asked)
    monkeypatch.setattr(sources, '_get',
                        lambda url: (_ for _ in ()).throw(AssertionError(f'network: {url}')))
    cached = sources.gather({'nhl', 'ahl_stats'}, list(sources.CLUBS), refresh=False)
    assert len(asked) == calls and len(cached['ahl_stats']['players']['90']['goalies']['players']) == 10
    cby = {x['key']: x for x in cached['sources']}
    assert cby['ahl_stats']['saved'] is True and cby['ahl_stats']['problem'] == ''


def test_gather_ahl_and_ahl_stats_share_bootstrap_url_without_cache_collision(tmp_path, monkeypatch):
    # Roster + ratings asks for both AHL rosters and AHL stats; both read the same hockeytech bootstrap URL but
    # parse it into different shapes. Each parser now has its own cache entry, so one cannot overwrite the other
    # (that previously raised KeyError: 'seasons' during Patch Check).
    monkeypatch.setattr(sources, '_cache_dir', str(tmp_path / 'cache'))
    rosters = _roster_jsons()
    teams = [{'id': str(400 + i), 'name': f'Club {i}', 'team_code': f'C{i:02d}'} for i in range(22)]
    boot = ahl_bootstrap_fixture((94, 90, 86), teams=teams)
    roster_rows = [{'row': {'name': f'Player {i} On Roster', 'position': 'C', 'height_hyphenated': '6-0',
                             'tp_jersey_number': str(i + 1), 'w': '190', 'birthdate': '2000-01-01',
                             'shoots': 'L'}} for i in range(10)]
    roster_raw = ('(' + json.dumps({'roster': [{'sections': [{'title': 'Forwards', 'data': roster_rows}]}]})
                  + ')').encode()
    bootstrap_calls = []

    def fake_get(url):
        if m := re.search(r'/roster/(\w+)/current$', url):
            return _roster_page(rosters[m[1]])
        if 'view=bootstrap' in url:
            bootstrap_calls.append(url)
            return boot
        if 'view=roster' in url:
            return roster_raw
        if re.search(r'view=players.*position=skaters', url):
            return ahl_skaters_fixture(52)
        if re.search(r'view=players.*position=goalies', url):
            return ahl_goalies_fixture(10)
        raise AssertionError(url)

    monkeypatch.setattr(sources, '_get', fake_get)
    data = sources.gather({'nhl', 'ahl', 'ahl_stats'}, list(sources.CLUBS), refresh=True)
    assert len(bootstrap_calls) == 2
    assert len(data['ahl']) == 22
    assert data['ahl_stats']['current_season'] == '94' and data['ahl_stats']['seasons'] == [94, 90, 86]
    by_key = {x['key']: x for x in data['sources']}
    assert by_key['ahl']['problem'] == '' and by_key['ahl_stats']['problem'] == ''
    # Both shapes remain separately readable from the cache with the network off.
    monkeypatch.setattr(sources, '_get',
                        lambda url: (_ for _ in ()).throw(AssertionError(f'network: {url}')))
    cached = sources.gather({'nhl', 'ahl'}, list(sources.CLUBS), refresh=False)
    assert len(cached['ahl']) == 22


def test_preview_update_ratings_gathers_moneypuck_ahl_stats_and_replans_offline(monkeypatch):
    special = {'nhl': 9001, 'first': 'Test', 'last': 'Player', 'birth': '2000-01-01', 'position': 'C',
               'number': 91, 'hand': 'L', 'height': 73, 'weight': 190}
    rosters = _roster_jsons(special=special)
    data = _data(skater_rows={2026: [_mp_row(pid=9001)], 2025: [_mp_row(pid=9001, season=2025)]},
                 edge={'9001': {'speed': 23.0, 'bursts': 50, 'shot': 92, 'avgshot': 55, 'dzone': 0.42}},
                 club_skaters={'9001': {20262027: {'gamesPlayed': 40, 'plusMinus': 4, 'powerPlayGoals': 3, 'shots': 90}}})
    data['nhl'] = rosters
    data['stats'] = {}
    data['sources'] = []
    data['ahl_stats'] = _ahl_data([_ahl_sk(1, 'Ahl Star', 'C', gp=40, goals=30, assists=30, shots=140)], [])
    world = FakeWorld([{'id': 1, 'first': 'Test', 'last': 'Player', 'pos': 'C', 'overall': 75},
                       {'id': 2, 'first': 'Ahl', 'last': 'Star', 'pos': 'C', 'club': 50, 'overall': 65}])
    monkeypatch.setattr(roster_mod, 'World', lambda _db: world)
    monkeypatch.setattr(roster_mod.sources, 'check_clubs', lambda rosters: None)
    calls = []

    def fake_gather(parts, clubs, refresh=True, progress=None):
        calls.append({'parts': set(parts), 'clubs': list(clubs), 'refresh': refresh, 'progress': progress})
        return data

    class CapturingRun:
        def __init__(self, w, d, options, clubs, hand, skip=(), take=(), bases=None, rating_model='centre_ice'):
            calls.append({'bases': bases, 'rating_model': rating_model, 'options': dict(options)})
            self.changes, self.conflicts, self.notes, self.failed, self.ratings = [], [], [], [], []

        def run(self):
            return self

        def sorted_changes(self):
            return self.changes

        def teams(self):
            return [{'code': c, 'name': c, 'game': 20, 'real': 20, 'matching': 20, 'after': 20}
                    for c in sources.CLUBS]

    monkeypatch.setattr(roster_mod.sources, 'gather', fake_gather)
    monkeypatch.setattr(roster_mod.update, 'Run', CapturingRun)
    r = roster_mod.Roster.__new__(roster_mod.Roster)
    r._db, r._steps, r._undone, r._next = bytearray(b'RAWDB'), [], [], 1
    r._hand_now = lambda: {'club': set(), 'number': set(), 'letter': set(), 'lines': set()}
    r._bases = None
    before = bytes(r._db)
    bases = {'1': {'start': 75, 'written': 75}}
    plan = r.preview_update({**update.DEFAULTS, 'ratings': True}, refresh=True,
                            progress=lambda *a: None, bases=bases)
    assert {'nhl', 'stats', 'ratings', 'moneypuck', 'ahl_stats'} <= calls[0]['parts']
    assert calls[0]['clubs'] == list(sources.CLUBS) and calls[0]['refresh'] is True and calls[0]['progress'] is not None
    assert calls[1]['bases'] == bases and calls[1]['rating_model'] == 'centre_ice'
    assert set(plan) >= {'options', 'sources', 'changes', 'conflicts', 'notes', 'teams', 'counts', 'ratings'}
    assert plan['options']['ratings'] is True and plan['ratings'] == []
    assert bytes(r._db) == before
    # refresh=False passes no-refresh through to gather (no forced fetch).
    r.preview_update({**update.DEFAULTS, 'ratings': True}, refresh=False, bases=bases)
    assert calls[2]['refresh'] is False and calls[2]['parts'] == calls[0]['parts']
    # Ratings off does not ask for the ratings-only sources.
    r.preview_update({**update.DEFAULTS}, refresh=False, bases=bases)
    assert calls[4]['refresh'] is False
    assert 'moneypuck' not in calls[4]['parts'] and 'ahl_stats' not in calls[4]['parts']


# --- gated external validation (no snapshot data in the repo) ------------------------------------------------------
SNAP = os.environ.get('OT24_CI_SNAPSHOT', '')
RAW_DIR = os.environ.get('OT24_CI_RAW_DIR') or os.environ.get('OT24_CI_RAW') or ''


@pytest.mark.skipif(not (SNAP and RAW_DIR), reason='OT24_CI_SNAPSHOT / OT24_CI_RAW_DIR not set')
def test_snapshot_raw_validation():
    folder = pathlib.Path(SNAP)
    raw_dir = pathlib.Path(RAW_DIR)
    baseline = json.loads((folder / 'ratings.json').read_text(encoding='utf-8'))
    raw_files = {}
    for y in (2026, 2025, 2024):
        for kind in ('skaters', 'goalies'):
            found = list(raw_dir.rglob(f'moneypuck_{kind}_{y}.csv'))
            assert found, f'missing moneypuck_{kind}_{y}.csv under {raw_dir}'
            raw_files[(kind, y)] = sources.parse_moneypuck_skaters(found[0].read_bytes())['players'] \
                if kind == 'skaters' else sources.parse_moneypuck_goalies(found[0].read_bytes())['players']
    cache = pathlib.Path(os.environ.get('OT24_CI_CACHE_DIR', '')) if os.environ.get('OT24_CI_CACHE_DIR') else None
    if cache is None:
        for cand in (raw_dir / 'cache' / 'web', raw_dir / 'web', raw_dir.parent / 'cache' / 'web'):
            if cand.is_dir():
                cache = cand
                break
    edge, club = {}, {}
    if cache and cache.is_dir():
        for path in glob.glob(str(cache / '*.json')):
            try:
                doc = json.load(open(path, encoding='utf-8'))
            except Exception:
                continue
            url = doc.get('url', '')
            m = re.search(r'edge/skater-comparison/(\d+)/(\d+)/2', url)
            if m and m.group(2) == '20262027':
                edge[m.group(1)] = doc.get('body') or {}
            m = re.search(r'club-stats/([A-Z]+)/(now|\d+)(?:/2)?$', url)
            if m:
                label = '20262027' if m.group(2) == 'now' else m.group(2)
                body = doc.get('body') or {}
                for kind, dest in (('skaters', club.setdefault('skaters', {})),
                                   ('goalies', club.setdefault('goalies', {}))):
                    rows = body.get(kind) or {}
                    if isinstance(rows, list):
                        rows = {str(x.get('playerId')): x for x in rows if isinstance(x, dict)}
                    for pid, row in rows.items():
                        if not isinstance(row, dict):
                            continue
                        dest.setdefault(label, {}).setdefault(str(pid), {'gp': 0, 'gs': 0, 'plusMinus': 0,
                                                                          'powerPlayGoals': 0, 'shots': 0,
                                                                          'gamesPlayed': 0, 'gamesStarted': 0})
                        agg = dest[label][str(pid)]
                        gp = row.get('gamesPlayed') or 0
                        agg['gamesPlayed'] += gp
                        agg['gamesStarted'] += row.get('gamesStarted') or 0
                        agg['plusMinus'] += row.get('plusMinus') or 0
                        agg['powerPlayGoals'] += row.get('powerPlayGoals') or 0
                        agg['shots'] += row.get('shots') or 0
    # Build predictions from the baseline rows (ids, starts, gp, picked) and the external raw cache.
    preds = {}
    for row in baseline:
        pid, role = str(row['id']), row['role']
        if role == 'G':
            mp = [raw_files.get(('goalies', y), {}).get(pid) for y in (2026, 2025, 2024)]
            nhl = [club.get('goalies', {}).get(label, {}).get(pid)
                   for label in ('20262027', '20252026', '20242025')]
            if row.get('picked'):
                preds[row['id']] = {'id': row['id'], 'ovr': row['ovr'], 'groups': row['groups'],
                                    'status': 'preserved', 'start': row['start']}
                continue
            if not any(mp):
                gr = {g: int(math.floor(row['start'] + ci._MODEL['goalie']['global']['prior_offsets'][g] + 0.5))
                      for g in ci.GOALIE_GROUPS}
                ovr = ci._goalie_overall(gr, row['start'])
            else:
                f = ci.goalie_features_from_seasons(mp[0], mp[1], mp[2], nhl[0], nhl[1], nhl[2], row['gp'],
                                                    row['start'])
                gr, ovr, _why, _pick = ci._predict_goalie(f, row['start'], row['gp'])
                if gr is None:
                    gr = {g: int(round(row['start'] + ci._MODEL['goalie']['global']['prior_offsets'][g]))
                          for g in ci.GOALIE_GROUPS}
                    ovr = ci._goalie_overall(gr, row['start'])
            preds[row['id']] = {'id': row['id'], 'ovr': ovr, 'groups': gr, 'start': row['start']}
        else:
            cur_mp = raw_files.get(('skaters', 2026), {}).get(pid)
            prev_mp = raw_files.get(('skaters', 2025), {}).get(pid)
            prev2_mp = raw_files.get(('skaters', 2024), {}).get(pid)
            cur = ci.skater_season_features(cur_mp, edge.get(pid), club.get('skaters', {}).get('20262027', {}).get(pid), True)
            prev = ci.skater_season_features(prev_mp, None, club.get('skaters', {}).get('20252026', {}).get(pid), False) \
                if prev_mp is not None else None
            prev2 = ci.skater_season_features(prev2_mp, None, club.get('skaters', {}).get('20242025', {}).get(pid), False) \
                if prev2_mp is not None else None
            gr, ovr, _f = ci._predict_skater({'role': role, 'gp': row['gp'], 'start': row['start'],
                                              'cur': cur, 'prev': prev, 'prev2': prev2})
            preds[row['id']] = {'id': row['id'], 'ovr': ovr, 'groups': gr, 'start': row['start']}
    errs = [preds[r['id']]['ovr'] - r['ovr'] for r in baseline]
    mae = sum(abs(e) for e in errs) / len(errs)
    within3 = sum(1 for e in errs if abs(e) <= 3) / len(errs)
    assert len(baseline) == 799 and len(preds) == 799
    assert mae <= 1.0, f'overall MAE {mae:.3f}'
    assert within3 >= 0.98, f'within +/-3 {within3:.3f}'
    low_sk = [r for r in baseline if r['role'] != 'G' and r['gp'] <= 3]
    assert len(low_sk) == 27
    assert all(abs(preds[r['id']]['ovr'] - r['start']) <= 1 for r in low_sk)
    zero_sk = [r for r in baseline if r['role'] != 'G' and r['gp'] == 0]
    assert len(zero_sk) == 14 and all(preds[r['id']]['ovr'] == r['start'] for r in zero_sk)
    picked_rows = [r for r in baseline if r.get('picked')]
    assert picked_rows and all(preds[r['id']]['ovr'] == r['ovr']
                               and preds[r['id']]['groups'] == r['groups'] for r in picked_rows)


@pytest.mark.skipif(not (SNAP and RAW_DIR), reason='OT24_CI_SNAPSHOT / OT24_CI_RAW_DIR not set')
def test_snapshot_raw_validation_through_production_plan_estimated():
    """Stage 04 M4: run the production `centre_ice.plan_estimated` join/placement path against the external
    snapshot, not just the private model helpers. The 799-row gate, low-GP, gp=0 and picked rules must hold."""
    folder = pathlib.Path(SNAP)
    raw_dir = pathlib.Path(RAW_DIR)
    baseline = json.loads((folder / 'ratings.json').read_text(encoding='utf-8'))
    assert len(baseline) == 799
    raw_files = {}
    sections = {}
    for y in (2026, 2025, 2024):
        sections[str(y)] = {}
        for kind, parser in (('skaters', sources.parse_moneypuck_skaters),
                             ('goalies', sources.parse_moneypuck_goalies)):
            found = list(raw_dir.rglob(f'moneypuck_{kind}_{y}.csv'))
            assert found, f'missing moneypuck_{kind}_{y}.csv under {raw_dir}'
            parsed = parser(found[0].read_bytes())
            raw_files[(kind, y)] = parsed['players']
            sections[str(y)][kind] = parsed
    cache = pathlib.Path(os.environ.get('OT24_CI_CACHE_DIR', '')) if os.environ.get('OT24_CI_CACHE_DIR') else None
    if cache is None:
        for cand in (raw_dir / 'cache' / 'web', raw_dir / 'web', raw_dir.parent / 'cache' / 'web'):
            if cand.is_dir():
                cache = cand
                break
    edge, club = {}, {}
    if cache and cache.is_dir():
        for path in glob.glob(str(cache / '*.json')):
            try:
                doc = json.load(open(path, encoding='utf-8'))
            except Exception:
                continue
            url = doc.get('url', '')
            m = re.search(r'edge/skater-comparison/(\d+)/(\d+)/2', url)
            if m and m.group(2) == '20262027':
                edge[m.group(1)] = doc.get('body') or {}
            m = re.search(r'club-stats/([A-Z]+)/(now|\d+)(?:/2)?$', url)
            if m:
                label = '20262027' if m.group(2) == 'now' else m.group(2)
                body = doc.get('body') or {}
                for kind, dest in (('skaters', club.setdefault('skaters', {})),
                                   ('goalies', club.setdefault('goalies', {}))):
                    rows = body.get(kind) or {}
                    if isinstance(rows, list):
                        rows = {str(x.get('playerId')): x for x in rows if isinstance(x, dict)}
                    for pid, row in rows.items():
                        if not isinstance(row, dict):
                            continue
                        dest.setdefault(label, {}).setdefault(str(pid), {
                            'gamesPlayed': 0, 'gamesStarted': 0, 'plusMinus': 0, 'powerPlayGoals': 0,
                            'shots': 0, 'goals': 0, 'assists': 0, 'points': 0})
                        agg = dest[label][str(pid)]
                        for key in ('gamesPlayed', 'gamesStarted', 'plusMinus', 'powerPlayGoals', 'shots',
                                    'goals', 'assists', 'points'):
                            agg[key] += row.get(key) or 0
    players = {}
    for kind in ('skaters', 'goalies'):
        for label, rows in (club.get(kind) or {}).items():
            season_int = int(label)
            for pid, row in rows.items():
                players.setdefault(str(pid), {})[season_int] = row
    data = {
        'moneypuck': {'years': [2026, 2025, 2024], 'seasons': sections},
        'ratings': {'seasons': [20262027, 20252026, 20242025], 'players': players, 'edge': edge},
        'nhl': {}, 'stats': {}, 'sources': [],
    }
    specs, placed = [], {}
    for row in baseline:
        name_parts = str(row.get('name') or '').split()
        # The snapshot uses C/LW/RW/D/G; Overtime rosters store defencemen as LD/RD (world.group).
        sim_pos = 'LD' if row['pos'] == 'D' else row['pos']
        specs.append({'id': row['id'], 'pos': sim_pos, 'overall': row['start'],
                      'first': name_parts[0] if name_parts else 'Test',
                      'last': ' '.join(name_parts[1:]) if len(name_parts) > 1 else 'Player'})
        placed[row['id']] = ({'nhl': row['id'], 'role': row['role'], 'pos': row['pos'],
                              'picked': bool(row.get('picked')), 'groups': row['groups'],
                              'ovr': row['ovr'], 'start': row['start'], 'gp': row['gp'],
                              'name': row.get('name', '')}, None)
    world = FakeWorld(specs)
    plan = ci.plan_estimated(world, placed, data, bases={})
    rows = {r['id']: r for r in plan['rows']}
    assert len(plan['rows']) == 799 and set(rows) == {r['id'] for r in baseline}
    assert all(rows[r['id']]['nhl_id'] == r['id'] for r in baseline)
    errs = [rows[r['id']]['new_overall'] - r['ovr'] for r in baseline]
    mae = sum(abs(e) for e in errs) / len(errs)
    within3 = sum(1 for e in errs if abs(e) <= 3) / len(errs)
    assert mae <= 1.0, f'production plan_estimated overall MAE {mae:.3f}'
    assert within3 >= 0.98, f'production plan_estimated within +/-3 {within3:.3f}'
    low_sk = [r for r in baseline if r['role'] != 'G' and r['gp'] <= 3]
    assert low_sk and all(abs(rows[r['id']]['new_overall'] - r['start']) <= 1 for r in low_sk)
    zero_sk = [r for r in baseline if r['role'] != 'G' and r['gp'] == 0]
    assert zero_sk and all(rows[r['id']]['new_overall'] == r['start'] for r in zero_sk)
    picked_rows = [r for r in baseline if r.get('picked')]
    assert picked_rows and all(rows[r['id']]['groups'] == r['groups']
                               and rows[r['id']]['new_overall'] == r['ovr'] for r in picked_rows)
