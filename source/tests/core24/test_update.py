"""The update to today's NHL, with made-up web pages: no test uses the network. The made-up NHL is the open roster's own, with
known differences, so what the update must find is known."""
import csv
import io
import json
import pickle
import re
import urllib.error

import pytest

import nhl24_core as core
from helpers import diff, sound
from nhl24_core import players, sources, update
from nhl24_core.world import NUMBERS, World

MADE = {}
REAL_GET = sources._get
POS = {'C': 'C', 'LW': 'L', 'RW': 'R', 'LD': 'D', 'RD': 'D', 'G': 'G'}


class FakeWeb:
    """Answers for every page the update reads, made from a roster."""

    def __init__(self, r):
        self.clubs, self.letters, self.asked, self.broken = {}, {}, [], {}
        self.pages, self.ahl = {}, {}
        self.ahl_clubs = AHL
        self.ovr, self.no_edge, self.thin = {}, set(), {}      # for the rating refresh's numbers
        for code, number in NUMBERS.items():
            rows = []
            for p in r.team(number)['players']:
                card = {f['key']: f['value'] for f in r.player(p['id'])['fields']}
                self.ovr[8000000 + p['id']] = card['overall']
                rows.append({'nhl': 8000000 + p['id'], 'id': p['id'], 'first': p['first'], 'last': p['last'],
                             'birth': card['birth'], 'number': p['number'], 'position': POS[p['position']], 'hand': p['hand'],
                             'height': card['height'], 'weight': card['weight']})
                if p['letter']:
                    self.letters.setdefault(code, []).append((p['number'], f"{p['first']} {p['last']}".upper(), p['letter']))
            self.clubs[code] = rows
            units = {u['key']: u['players'] for u in r.lines(number)['units']} or r.auto_lines(number)['units']
            name = {p['id']: p['name'] for p in r.lines(number)['players']}
            self.pages[code] = (
                [(name[w], f'f{i // 3 + 1}', ('lw', 'c', 'rw')[i % 3], None) for i, w in enumerate(units['F'])]
                + [(name[w], f'd{i // 2 + 1}', ('ld', 'rd')[i % 2], None) for i, w in enumerate(units['D'])]
                + [(name[w], 'g', f'g{i + 1}', None) for i, w in enumerate(units['G'])]
                + [(name[w], k.lower(), f'sk{i + 1}', None) for k in ('PP1', 'PP2', 'PK1', 'PK2')
                   for i, w in enumerate(units[k])])
        self._seed_ahl(r)

    def _seed_ahl(self, r):
        """The synthetic AHL lists match the game's AHL clubs, so the default update has nothing to move or create."""
        names = {}
        for n in range(37, 69):
            try:
                names[update.norm(r.team(n)['team']['name'])] = n
            except Exception:
                pass
        for club in AHL:
            town = next((g for a, g in sources.AHL_NAMES.items() if club.startswith(a)), None)
            n = names.get(update.norm(town)) if town else max(
                ((len(name), n) for name, n in names.items() if update.norm(club).startswith(name)),
                default=(0, None))[1]
            if n is None:
                continue
            rows = []
            for p in r.team(n)['players']:
                card = {f['key']: f['value'] for f in r.player(p['id'])['fields']}
                h = max(0, int(card['height']))
                rows.append({'name': f"{p['first'].split()[0]} {p['last']}", 'birthdate': card['birth'], 'position': p['position'],
                             'shoots': p['hand'], 'height_hyphenated': f'{h // 12}-{h % 12}',
                             'w': str(card['weight']), 'tp_jersey_number': str(p['number'])})
            self.ahl[club] = rows

    def find(self, w):
        return next((code, p) for code, rows in self.clubs.items() for p in rows if p['id'] == w)

    def season_stats(self, code, season):
        """Made-up numbers of a club's season: they rise with the player's overall, so a bucket has a spread."""
        out = {'season': season, 'skaters': [], 'goalies': []}
        at = {20262027: 0, 20252026: 1, 20242025: 2}.get(season, 0)
        for p in self.clubs[code]:
            gp = self.thin[p['nhl']][at] if p['nhl'] in self.thin else (30 if season == 20262027 else 82)
            skill = max(0.0, (self.ovr.get(p['nhl'], 70) - 68) / 10.0)
            if p['position'] == 'G':
                sa = round(gp * (26 + 4 * skill))
                svpct = min(0.95, 0.88 + 0.006 * skill)
                saves = round(sa * svpct)
                out['goalies'].append({
                    'playerId': p['nhl'], 'gamesPlayed': gp, 'gamesStarted': gp, 'wins': round(gp * min(0.7, 0.3 + 0.1 * skill)),
                    'losses': 0, 'overtimeLosses': 0, 'goalsAgainst': sa - saves, 'shotsAgainst': sa, 'saves': saves,
                    'shutouts': 0, 'timeOnIce': gp * 3400, 'savePercentage': svpct,
                    'goalsAgainstAverage': (sa - saves) * 3400 / max(1, gp * 3400) * 60, 'goals': 0, 'assists': 0,
                    'points': 0, 'penaltyMinutes': 0})
            else:
                goals, assists = round(gp * (0.05 + 0.07 * skill), 2), round(gp * (0.08 + 0.10 * skill), 2)
                out['skaters'].append({
                    'playerId': p['nhl'], 'positionCode': p['position'], 'gamesPlayed': gp, 'goals': goals,
                    'assists': assists, 'points': goals + assists, 'shots': round(gp * (1.0 + 0.8 * skill), 2),
                    'powerPlayGoals': round(gp * (0.01 + 0.02 * skill), 2), 'shorthandedGoals': 0, 'gameWinningGoals': 0,
                    'overtimeGoals': 0, 'plusMinus': round(gp * (-0.1 + 0.15 * skill), 2),
                    'penaltyMinutes': round(gp * 0.4, 2), 'avgTimeOnIcePerGame': 60 * (10 + 5 * skill),
                    'avgShiftsPerGame': 20, 'faceoffWinPctg': min(0.65, 0.40 + 0.05 * skill),
                    'shootingPctg': 0.08})
        return out

    def edge_for(self, nhl):
        skill = max(0.0, (self.ovr.get(nhl, 70) - 68) / 10.0)
        return {'player': {'id': nhl},
                'skatingSpeedDetails': {'maxSkatingSpeed': {'imperial': 20 + 0.8 * skill},
                                        'burstsOver22': int(10 * skill), 'bursts20To22': int(20 * skill)},
                'shotSpeedDetails': {'topShotSpeed': {'imperial': 82 + 4 * skill}, 'avgShotSpeed': {'imperial': 45 + 4 * skill}},
                'zoneTimeDetails': {'defensiveZonePctg': max(0.2, 0.48 - 0.03 * skill)}}

    def move(self, w, to):
        code, p = self.find(w)
        self.clubs[code].remove(p)
        self.pages[code] = [x for x in self.pages[code] if x[0] != f"{p['first']} {p['last']}"]
        if to:
            self.clubs[to].append(p)

    def moneypuck_csv(self, kind, year):
        """A synthetic public MoneyPuck.com seasonSummary CSV matching this roster's made-up players."""
        season_index = {2026: 0, 2025: 1, 2024: 2}.get(year, 0)
        season = (20262027, 20252026, 20242025)[season_index]
        months = {20262027: 1, 20252026: 12, 20242025: 24}.get(season, 1)
        if kind == 'skaters':
            cols = ['playerId', 'season', 'name', 'team', 'position', 'situation', 'games_played', 'icetime', 'shifts',
                    'I_F_goals', 'I_F_xGoals', 'I_F_shotsOnGoal', 'I_F_primaryAssists', 'I_F_secondaryAssists',
                    'I_F_points', 'I_F_hits', 'I_F_takeaways', 'I_F_giveaways', 'I_F_penalityMinutes',
                    'shotsBlockedByPlayer', 'OnIce_F_xGoals', 'OnIce_A_xGoals', 'OnIce_F_goals', 'OnIce_A_goals',
                    'onIce_xGoalsPercentage', 'I_F_oZoneShiftStarts', 'I_F_dZoneShiftStarts', 'I_F_highDangerGoals',
                    'I_F_highDangerxGoals', 'I_F_rebounds', 'faceoffsWon', 'faceoffsLost', 'gameScore',
                    'onIce_corsiPercentage', 'onIce_fenwickPercentage', 'I_F_neutralZoneShiftStarts',
                    'I_F_highDangerShots']
        else:
            cols = ['playerId', 'season', 'name', 'team', 'situation', 'games_played', 'icetime', 'xGoals', 'goals',
                    'ongoal', 'unblocked_shot_attempts', 'highDangerShots', 'highDangerxGoals', 'highDangerGoals',
                    'lowDangerxGoals', 'lowDangerGoals', 'mediumDangerxGoals', 'mediumDangerGoals', 'xRebounds',
                    'rebounds', 'xFreeze', 'freeze', 'blocked_shot_attempts']
        buf = io.StringIO(newline='')
        w = csv.DictWriter(buf, fieldnames=cols)
        w.writeheader()
        for code, rows in self.clubs.items():
            for p in rows:
                goalie = p['position'] == 'G'
                if goalie != (kind == 'goalies'):
                    continue
                gp = self.thin[p['nhl']][season_index] if p['nhl'] in self.thin else (30 if season_index == 0 else 82)
                gp = max(1, gp)
                skill = max(0.0, (self.ovr.get(p['nhl'], 70) - 68) / 10.0)
                ice = gp * (3400 if goalie else int(60 * (10 + 5 * skill)))
                if kind == 'skaters':
                    goals, assists = round(gp * (0.06 + 0.08 * skill), 2), round(gp * (0.09 + 0.11 * skill), 2)
                    shots = max(1, round(gp * (1.1 + 0.9 * skill)))
                    row = {'playerId': p['nhl'], 'season': season, 'name': f"{p['first']} {p['last']}", 'team': code,
                           'position': p['position'], 'situation': 'all', 'games_played': gp, 'icetime': ice,
                           'shifts': gp * 20, 'I_F_goals': goals, 'I_F_xGoals': round(goals * 0.94, 2),
                           'I_F_shotsOnGoal': shots, 'I_F_primaryAssists': round(assists * 0.6, 2),
                           'I_F_secondaryAssists': round(assists * 0.4, 2), 'I_F_points': round(goals + assists, 2),
                           'I_F_hits': round(gp * (1.0 + 0.4 * skill)), 'I_F_takeaways': round(gp * 0.2),
                           'I_F_giveaways': round(gp * 0.15), 'I_F_penalityMinutes': round(gp * 0.4),
                           'shotsBlockedByPlayer': round(gp * (0.5 + 0.2 * skill)),
                           'OnIce_F_xGoals': round(gp * (0.8 + 0.4 * skill), 2),
                           'OnIce_A_xGoals': round(gp * (0.9 - 0.2 * skill), 2),
                           'OnIce_F_goals': round(gp * (0.8 + 0.4 * skill), 2),
                           'OnIce_A_goals': round(gp * (0.9 - 0.2 * skill), 2),
                           'onIce_xGoalsPercentage': min(0.65, 0.45 + 0.03 * skill),
                           'I_F_oZoneShiftStarts': round(gp * 2.0), 'I_F_dZoneShiftStarts': round(gp * 1.5),
                           'I_F_highDangerGoals': round(goals * 0.3, 2), 'I_F_highDangerxGoals': round(goals * 0.3, 2),
                           'I_F_rebounds': round(gp * 0.15), 'faceoffsWon': round(gp * 4), 'faceoffsLost': round(gp * 4),
                           'gameScore': round(0.4 + 0.08 * skill, 3), 'onIce_corsiPercentage': min(0.6, 0.48 + 0.02 * skill),
                           'onIce_fenwickPercentage': min(0.6, 0.48 + 0.02 * skill),
                           'I_F_neutralZoneShiftStarts': round(gp * 1.2),
                           'I_F_highDangerShots': max(1, round(goals * 0.6))}
                else:
                    sa = max(1, round(gp * (25 + 3 * skill)))
                    svpct = min(0.95, max(0.84, 0.885 + 0.004 * skill))
                    ga = round(sa * (1 - svpct))
                    row = {'playerId': p['nhl'], 'season': season, 'name': f"{p['first']} {p['last']}", 'team': code, 'situation': 'all',
                           'games_played': gp, 'icetime': ice, 'xGoals': round(sa * 0.09, 2), 'goals': ga,
                           'ongoal': sa, 'unblocked_shot_attempts': sa - 20, 'highDangerShots': round(sa * 0.1),
                           'highDangerxGoals': round(sa * 0.01, 2), 'highDangerGoals': max(0, round(ga * 0.25)),
                           'lowDangerxGoals': round(sa * 0.05, 2), 'lowDangerGoals': max(0, round(ga * 0.4)),
                           'mediumDangerxGoals': round(sa * 0.03, 2), 'mediumDangerGoals': max(0, round(ga * 0.35)),
                           'xRebounds': round(sa * 0.08, 2), 'rebounds': round(sa * 0.075, 2), 'xFreeze': round(sa * 0.12, 2),
                           'freeze': round(sa * 0.13, 2), 'blocked_shot_attempts': round(sa * 0.2)}
                w.writerow(row)
        return buf.getvalue().encode('utf-8')

    def ahl_stats_page(self, kind, season):
        """Synthetic AHL hockeytech stats: generic rows (enough for the parser's minimum counts)."""
        n = 52 if kind == 'skaters' else 12
        rows = []
        for i in range(n):
            pid = 700000 + i + (1000 if kind == 'goalies' else 0)
            if kind == 'skaters':
                pos = ('C', 'LW', 'RW', 'D')[i % 4]
                rows.append({'player_id': str(pid), 'name': f'Generic AHL {i}', 'position': pos,
                             'team_code': 'TOR', 'games_played': str(20 + i % 20), 'goals': str(i % 9),
                             'assists': str(i % 12), 'points': str(i % 9 + i % 12), 'shots': str(40 + i),
                             'plus_minus': str(i % 7 - 3), 'penalty_minutes': str(i % 40),
                             'power_play_goals': str(i % 3), 'short_handed_goals': '0'})
            else:
                rows.append({'player_id': str(pid), 'name': f'Generic AHL Goalie {i}', 'team_code': 'TOR',
                             'games_played': str(5 + i), 'minutes_played': f'{300 + 60 * i}:00',
                             'saves': str(250 + 30 * i), 'shots': str(280 + 30 * i),
                             'save_percentage': f'{min(0.95, 0.88 + 0.003 * i):.3f}',
                             'goals_against': str(30 + i), 'goals_against_average': '2.80',
                             'wins': str(i % 10), 'losses': '5', 'ot_losses': '1', 'shutouts': str(i % 2)})
        return ('(' + json.dumps([{'sections': [{'title': '', 'data': [{'row': r} for r in rows]}]}]) + ')').encode()

    def get(self, url):
        self.asked.append(url)
        for part, e in self.broken.items():
            if part in url:
                if isinstance(e, Exception):
                    raise e
                return e
        if m := re.search(r'/roster/(\w+)/current$', url):
            groups = {'forwards': [], 'defensemen': [], 'goalies': []}
            for p in self.clubs[m[1]]:
                groups[{'D': 'defensemen', 'G': 'goalies'}.get(p['position'], 'forwards')].append({
                    'id': p['nhl'], 'firstName': {'default': p['first']}, 'lastName': {'default': p['last']},
                    'sweaterNumber': p['number'], 'positionCode': p['position'], 'shootsCatches': p['hand'],
                    'heightInInches': p['height'], 'weightInPounds': p['weight'], 'birthDate': p['birth'],
                    'birthCity': {'default': 'Testville'}, 'birthCountry': 'CAN'})
            return json.dumps(groups).encode()
        if m := re.search(r'/edge/skater-comparison/(\d+)/(\d{8})/2$', url):
            nhl = int(m[1])
            if nhl in self.no_edge:
                raise urllib.error.HTTPError(url, 404, 'Not Found', {}, None)
            return json.dumps(self.edge_for(nhl)).encode()
        if m := re.search(r'/club-stats/(\w+)/(now|\d{8})(?:/2)?$', url):
            season = 20262027 if m[2] == 'now' else int(m[2])
            return json.dumps(self.season_stats(m[1], season)).encode()
        if m := re.search(r'/club-schedule-season/(\w+)/now$', url):
            n = NUMBERS[m[1]]
            return json.dumps({'games': [
                {'id': 2026020100 + n, 'season': 20262027, 'gameType': 2, 'gameDate': '2026-12-18', 'gameState': 'OFF'},
                {'id': 2026020900, 'season': 20262027, 'gameType': 2, 'gameDate': '2026-12-20', 'gameState': 'FUT'},
                {'id': 2026010001, 'season': 20262027, 'gameType': 1, 'gameDate': '2026-12-19', 'gameState': 'OFF'}]}).encode()
        if m := re.search(r'/20262027/RO020(\d+)\.HTM$', url):
            code = next(c for c, n in NUMBERS.items() if n == int(m[1]) - 100)
            rows = ''.join(f'<tr><td>{i}</td>\n<td>C</td>\n<td align="left" class="">{n}  ({x})</td></tr>'
                           for i, n, x in self.letters[code])
            return f'<td class="teamHeading + border">X</td>{rows}<td>NO LETTER</td>'.encode('latin1', 'xmlcharrefreplace')
        if m := re.search(r'/teams/([\w-]+)/line-combinations$', url):
            code = next(c for c, s in sources.SLUGS.items() if s == m[1])
            body = {'props': {'pageProps': {'combinations': {'updatedAt': '2026-12-18T10:00:00Z', 'players': [
                {'name': n, 'groupIdentifier': u, 'positionIdentifier': s, 'injuryStatus': h}
                for n, u, s, h in self.pages[code]]}}}}
            return f'<html><script id="__NEXT_DATA__" type="application/json">{json.dumps(body)}</script>'.encode()
        if 'view=bootstrap' in url:
            return ('(' + json.dumps({'current_season_id': '94',
                'regularSeasons': [{'id': s, 'name': f'{s} Regular Season'} for s in ('94', '90', '86')],
                'teams': [{'id': -1, 'name': 'All Teams'}, *(
                    {'id': str(i), 'name': n, 'team_code': f'T{i}'} for i, n in enumerate(getattr(self, 'ahl_clubs', AHL)))]}) + ')').encode()
        if m := re.search(r'view=players&season=(\d+).*position=(skaters|goalies)', url):
            return self.ahl_stats_page(m[2], int(m[1]))
        if m := re.search(r'moneypuck\.com/moneypuck/playerData/seasonSummary/(\d+)/regular/(skaters|goalies)\.csv$',
                          url):
            return self.moneypuck_csv(m[2], int(m[1]))
        if m := re.search(r'view=roster&season_id=94&team_id=(\d+)$', url):
            clubs = getattr(self, 'ahl_clubs', AHL)
            rows = self.ahl.get(clubs[int(m[1])]) or [dict(FILLER, name=f'Nobody Fillerman{m[1]}x{i}') for i in range(12)]
            return ('(' + json.dumps({'roster': [{'sections': [
                {'title': 'Forwards', 'data': [{'row': x} for x in rows]},
                {'title': 'Team Personnel', 'data': [{'row': {'name': 'A Coach', 'role': 'Head Coach'}}]}]}]}) + ')').encode()
        raise AssertionError(url)


FILLER = {'position': 'F', 'birthdate': '1890-01-01', 'shoots': 'L', 'height_hyphenated': '6-1', 'w': '190',
          'tp_jersey_number': '9'}
AHL = ['Laval Rocket', 'Hamilton Hammers', 'Wilkes-Barre/Scranton Penguins', 'Calgary Wranglers',
       *(f'Somewhere {i}' for i in range(20))]


@pytest.fixture
def web(roster, real_slot, monkeypatch):
    if real_slot not in MADE:                   # the same for every test of a slot: made once, copied
        MADE[real_slot] = pickle.dumps(FakeWeb(roster))
    w = pickle.loads(MADE[real_slot])
    monkeypatch.setattr(sources, '_get', w.get)
    monkeypatch.setattr(sources.time, 'sleep', lambda s: None)
    return w


def ids(r, code):
    return {p['id'] for p in r.team(code)['players']}


def pick(r, code, group='F', n=0, dressed=True):
    return [p for p in r.team(code)['players'] if p['group'] == group and p['dressed'] == dressed][n]


def kinds(u, kind):
    return [c for c in u['changes'] if c['kind'] == kind]


def test_a_roster_that_is_today_s_needs_nothing(roster, web):
    u = roster.preview_update()
    over = {c for c in NUMBERS if sum(p['letter'] != '' for p in roster.team(c)['players']) > 3}     # more than may be
    assert u['conflicts'] == []
    assert [c for c in u['changes'] if c['kind'] not in ('number', 'lines', 'contract') and not (c['kind'] == 'letter' and c['team'] in over)
            ] == []
    assert all(t['matching'] == t['after'] == t['real'] for t in u['teams']) and len(u['teams']) == 32
    assert not roster.dirty and not roster.can_undo
    json.dumps(u)


def test_moves_new_players_releases_numbers_letters_and_lines(roster, web, backups):
    r = roster
    traded, gone, hurt = pick(r, 'MTL'), pick(r, 'MTL', 'D'), pick(r, 'TOR', 'F', 1)
    renumbered, captain = pick(r, 'BOS'), pick(r, 'BOS', 'F', 2)
    ratings = {p['id']: (p['overall'], p['type'], p['role']) for c in NUMBERS for p in r.team(c)['players']}
    web.move(traded['id'], 'TOR')
    web.move(gone['id'], None)
    # hurt: not on NHL.com's roster, but Daily Faceoff lists him as out with his club
    web.move(hurt['id'], None)
    web.pages['TOR'].append((hurt['name'], 'ir', 'ir1', 'ir'))
    free = next(n for n in range(1, 99) if n not in {p['number'] for p in web.clubs['BOS']})
    web.find(renumbered['id'])[1]['number'] = free
    web.letters['BOS'] = [(captain['number'], captain['name'].upper(), 'C')]
    rookie = {'nhl': 8999999, 'id': None, 'first': 'Rémi', 'last': 'Nouveau', 'birth': '2007-03-04', 'number': 77,
              'position': 'D', 'hand': 'R', 'height': 73, 'weight': 190}
    web.clubs['MTL'] = [p for p in web.clubs['MTL'] if p['number'] != 77] + [p for p in web.clubs['MTL'] if p['number'] == 77]
    for p in web.clubs['MTL']:
        if p['number'] == 77:
            p['number'] = None
    web.clubs['MTL'].append(rookie)
    old = web.pages['MTL']
    web.pages['MTL'] = [x for x in old if x[1] != 'f1'] + [(x[0], 'f1', s, None) for x, s in zip(
        sorted((x for x in old if x[1] == 'f1'), key=lambda x: x[2], reverse=True), ('lw', 'c', 'rw'))]

    before, steps = bytes(r._db), []
    u = r.preview_update(progress=lambda *a: steps.append(a))
    assert bytes(r._db) == before and steps[0][1] == 0 and steps[-1][1] == steps[-1][2]
    assert all(0 <= done <= total for _t, done, total in steps)
    assert [(c['id'], c['team']) for c in kinds(u, 'move') if c['id'] == traded['id']] == [(traded['id'], 'TOR')]
    assert gone['id'] in {c['id'] for c in kinds(u, 'release')} and hurt['id'] not in {c['id'] for c in kinds(u, 'release')}
    assert [(c['name'], c['team'], c['position'], c['id']) for c in kinds(u, 'create')] == [('Rémi Nouveau', 'MTL', 'RD', None)]

    edit = r.apply_update()
    assert edit['changed'] and edit['failed'] == [] and edit['done']['create'] == 1 and len(r.edits()) == 1
    assert traded['id'] in ids(r, 'TOR') and gone['id'] not in ids(r, 'MTL') and hurt['id'] in ids(r, 'TOR')
    assert hurt['id'] not in {w for x in r.lines('TOR')['units'] for w in x['players']}         # he is hurt: not dressed
    new = r.search('nouveau')['players'][0]
    assert (new['team_code'], new['number'], new['hand'], new['birth_year']) == ('MTL', 77, 'R', 2007)
    assert 60 <= new['overall'] <= update.CAP
    assert r.player(renumbered['id'])['number'] == free
    assert [p['name'] for p in r.team('BOS')['players'] if p['letter'] == 'C'] == [captain['name']]
    for w, was in ratings.items():
        now = r.player(w)
        assert (now['overall'], now['type'], now['role']) == was
    for code in NUMBERS:
        numbers = [p['number'] for p in r.team(code)['players']]
        assert len(numbers) == len(set(numbers)), code
    assert r.problems()['blocking'] == []
    nobody_twice(r, before)
    again = r.preview_update(refresh=False)
    assert again['changes'] == []                                       # nothing is left to do
    r.save(backups=backups)
    sound(r.folder)
    after = core.open_slot(r.savedata, r.slot)
    assert all(ids(after, c) == ids(r, c) for c in NUMBERS)
    r.undo()
    assert bytes(r._db) == before


def test_the_lines_are_the_page_s(roster, web):
    r = roster
    f = [x for x in web.pages['EDM'] if x[1][0] == 'f']
    turned = [(b[0], a[1], a[2], None) for a, b in zip(f, f[3:] + f[:3])]           # line 2 is the first now
    web.pages['EDM'] = turned + [x for x in web.pages['EDM'] if x[1][0] != 'f']
    only = {k: False for k in update.DEFAULTS}
    u = r.preview_update({**only, 'lines': True}, teams=['EDM'])
    assert [c['key'] for c in u['changes']] == ['lines:EDM'] and [t['code'] for t in u['teams']] == ['EDM']
    r.apply_update()
    name = {p['id']: p['name'] for p in r.lines('EDM')['players']}
    assert [name[w] for w in r.lines('EDM')['units'][0]['players']] == [x[0] for x in turned]


def test_switches_skip_and_teams(roster, web):
    r = roster
    a, b = pick(r, 'MTL'), pick(r, 'MTL', 'F', 3)
    web.move(a['id'], 'TOR')
    web.move(b['id'], 'TOR')
    assert not kinds(r.preview_update({'moves': False, 'releases': False}), 'move')
    u = r.preview_update(refresh=False)
    key = next(c['key'] for c in u['changes'] if c['id'] == a['id'] and c['kind'] == 'move')
    r.apply_update(skip=[key])
    assert a['id'] in ids(r, 'MTL') and b['id'] in ids(r, 'TOR') and r.problems()['blocking'] == []
    r.undo()
    u = r.preview_update(refresh=False, teams=['SEA'])
    assert not kinds(u, 'move') and {c['team'] for c in u['changes']} <= {'SEA'}
    for bad in ({'nonsense': True},):
        with pytest.raises(core.EditError):
            r.preview_update(bad)
    with pytest.raises(core.EditError):
        r.preview_update(teams=['Laval'])


def nobody_twice(r, before):
    """No two players share name and birth date who did not before."""
    def twins(world):
        seen = {}
        for w in world.named():
            seen.setdefault((update.norm(world.name(w)), players.birth(world, w)), []).append(w)
        return {k: len(v) for k, v in seen.items() if len(v) > 1}
    old, new = twins(World(bytearray(before))), twins(r._world)
    assert all(new[k] <= old.get(k, 1) for k in new), new


def test_called_up_and_still_on_the_farm_s_list(roster, web):
    """He is on his AHL club's list too, and plays there in the game: he moves up, nobody is made."""
    r, before = roster, bytes(roster._db)
    kid = pick(r, 50)
    card = {f['key']: f['value'] for f in r.player(kid['id'])['fields']}
    up = {'nhl': 8111111, 'id': kid['id'], 'first': kid['first'], 'last': kid['last'], 'birth': card['birth'], 'number': None,
          'position': POS[kid['position']], 'hand': kid['hand'], 'height': 72, 'weight': 190}
    web.clubs['MTL'].append(up)
    web.ahl['Laval Rocket'] = [{**FILLER, 'name': kid['name'], 'birthdate': card['birth']},
                               *(dict(FILLER, name=f'Nobody Else{i}', birthdate='') for i in range(10))]
    for options in (None, {'ahl': True, 'ahl_create': True}):
        u = r.preview_update(options)
        assert not [c for c in kinds(u, 'create') if 'fillerman' not in c['name'].lower()]
        r.apply_update(skip=[c['key'] for c in kinds(u, 'create')])
        assert r.player(kid['id'])['team_code'] == 'MTL'
        nobody_twice(r, before)
        r.undo()


def test_nobody_is_made_who_is_in_the_game(roster, web):
    """The same man under another position than the game can match: said, not doubled."""
    r, before = roster, bytes(roster._db)
    p = pick(r, 50)
    card = {f['key']: f['value'] for f in r.player(p['id'])['fields']}
    web.clubs['MTL'].append({'nhl': 8111112, 'id': None, 'first': p['first'], 'last': p['last'], 'birth': card['birth'],
                             'number': None, 'position': 'G', 'hand': 'L', 'height': 72, 'weight': 190})
    u = r.preview_update()
    assert kinds(u, 'create') == [] and any(p['last'] in n and 'not made' in n for n in u['notes'])
    r.apply_update()
    nobody_twice(r, before)


def test_twins_on_the_nhl_and_ahl_lists_stay_two_men(roster, web):
    r = roster
    p = pick(r, 'MTL', 'F')
    card = {f['key']: f['value'] for f in r.player(p['id'])['fields']}
    twin = {**FILLER, 'name': f"{p['first'][:1]}zq {p['last']}", 'birthdate': card['birth'], 'position': p['position']}
    web.ahl['Calgary Wranglers'] = [x for x in web.ahl.get('Calgary Wranglers', []) if x.get('name') != twin['name']] + [twin]
    u = r.preview_update()
    made = [c for c in kinds(u, 'create') if c['name'] == twin['name']]
    assert made, (twin['name'], u['notes'])


def test_a_brother_born_the_same_day_is_another_man(roster, web):
    r = roster
    p = pick(r, 'MTL')
    code, real = web.find(p['id'])
    web.clubs[code].remove(real)
    web.clubs['TOR'].append({**real, 'nhl': 8111113, 'id': None, 'first': 'Zebulon', 'number': None})
    u = r.preview_update()
    assert [(c['name'], c['team']) for c in kinds(u, 'create')] == [(f"Zebulon {p['last']}", 'TOR')]
    assert p['id'] not in {c['id'] for c in kinds(u, 'move')}


def test_releases_wait_for_the_injury_list(roster, web):
    r, gone = roster, pick(roster, 'MTL')
    web.move(gone['id'], None)
    web.broken['montreal-canadiens'] = b'<html>new look</html>'
    u = r.preview_update()
    held = [c for c in u['conflicts'] if c['id'] == gone['id']]
    assert [c['key'] for c in held] == [f"release:{gone['id']}"] and 'Held back' in held[0]['reason']
    assert gone['id'] not in {c['id'] for c in kinds(u, 'release')}
    r.apply_update()
    assert gone['id'] in ids(r, 'MTL')
    r.undo()
    r.apply_update(take=[held[0]['key']])
    assert gone['id'] not in ids(r, 'MTL')


@pytest.mark.parametrize('what', ['no goalies', 'cut', 'twin'])
def test_club_lists_that_cannot_be_right(roster, web, what):
    edm = web.clubs['EDM']
    web.clubs['EDM'] = {'no goalies': [p for p in edm if p['position'] != 'G'], 'cut': edm[:16],
                        'twin': [dict(p) for p in web.clubs['TOR']]}[what]
    with pytest.raises(core.SyncError) as e:
        roster.preview_update()
    assert e.value.code == 'format' and 'Nothing was changed' in str(e.value)


def test_a_number_given_by_hand_is_a_conflict(roster, web):
    r = roster
    mine, real = pick(r, 'MTL'), pick(r, 'MTL', 'D')
    free = next(n for n in r.player(mine['id'])['free_numbers'] if n not in {p['number'] for p in r.team('MTL')['players']})
    r.edit_player(mine['id'], {'number': free})
    web.move(mine['id'], None)
    web.pages['MTL'].append((mine['name'], 'ir', 'ir1', 'ir'))          # on no list with a number of his own
    web.find(real['id'])[1]['number'] = free
    u = r.preview_update()
    key = f"number:{mine['id']}"
    assert key in {c['key'] for c in u['conflicts']} and key not in {c['key'] for c in u['changes']}
    r.apply_update()
    assert r.player(mine['id'])['number'] == free != r.player(real['id'])['number']
    r.undo()
    r.apply_update(take=[key])
    assert r.player(real['id'])['number'] == free != r.player(mine['id'])['number']
    numbers = [p['number'] for p in r.team('MTL')['players']]
    assert len(set(numbers)) == len(numbers)


def test_what_was_done_by_hand_stays(roster, web, backups):
    """B: hand edits are kept or reported, in this session and the next."""
    r = roster
    moved, worn = pick(r, 'MTL'), pick(r, 'BOS')
    number = next(n for n in r.player(worn['id'])['free_numbers'] if n != worn['number'])
    r.move_player(moved['id'], 'TOR')
    r.edit_player(worn['id'], {'number': number})
    f = r.lines('SEA')['units'][0]['players']
    r.set_lines('SEA', {'F': f[3:] + f[:3]})
    made = r.create_player({'first': 'My', 'last': 'Self', 'position': 'C', 'birth': '2000-01-01', 'overall': 99,
                            'team': 'NYR'})['id']

    def check(r):
        u = r.preview_update(refresh=False)
        keys = {c['key']: c for c in u['conflicts']}
        assert {f"move:{moved['id']}", f"number:{worn['id']}", 'lines:SEA', f'release:{made}'} <= set(keys), sorted(keys)
        assert all(c['reason'] for c in u['conflicts'])
        return keys
    r.preview_update()
    check(r)
    r.apply_update()
    assert moved['id'] in ids(r, 'TOR') and made in ids(r, 'NYR') and r.player(worn['id'])['number'] == number
    r.save(backups=backups)
    later = core.open_slot(r.savedata, r.slot)          # another day
    check(later)
    later.apply_update(take=[f"move:{moved['id']}"])
    assert moved['id'] in ids(later, 'MTL') and made in ids(later, 'NYR')
    assert f"move:{moved['id']}" not in {c['key'] for c in later.preview_update(refresh=False)['conflicts']}


def all_ahl_lists(r):
    """A synthetic AHL list for every game AHL club, matching its roster; the keys map back to the club."""
    out = {}
    for n in range(37, 69):
        name = r.team(n)['team']['name']
        rows = []
        for p in r.team(n)['players']:
            card = {f['key']: f['value'] for f in r.player(p['id'])['fields']}
            h = max(0, int(card['height']))
            rows.append({'name': f"{p['first'].split()[0]} {p['last']}", 'birthdate': card['birth'],
                         'position': p['position'], 'shoots': p['hand'], 'height_hyphenated': f'{h // 12}-{h % 12}',
                         'w': str(card['weight']), 'tp_jersey_number': str(p['number'])})
        out[f'{name} Synthetic'] = rows
    return out


def test_ahl_release_keeps_a_goal_to_fill_the_minimum(roster, web):
    """A fringe AHL goalie the club still needs for its second goalie is not released and filled again."""
    r = roster
    lists = all_ahl_lists(r)
    for n in range(37, 69):
        players = r.team(n)['players']
        goalies = [p for p in players if p['group'] == 'G']
        if len(goalies) != 2:
            continue
        drop = goalies[1]
        card = {f['key']: f['value'] for f in r.player(drop['id'])['fields']}
        key = f"{r.team(n)['team']['name']} Synthetic"
        lists[key] = [x for x in lists[key] if not (x['birthdate'] == card['birth']
                                                    and x['name'].split()[-1] == drop['last'])]
        web.ahl_clubs, web.ahl = list(lists), lists
        u = r.preview_update()
        assert not [c for c in u['changes'] if c['id'] == drop['id']]
        assert not [c for c in u['changes'] if c['switch'] == 'ahl' or c['key'].startswith('fill:')]
        assert u['conflicts'] == []
        r.apply_update()
        again = r.preview_update(refresh=False)
        assert again['changes'] == [] and again['conflicts'] == []
        assert r.player(drop['id'])['team'] == n
        assert sum(p['group'] == 'G' for p in r.team(n)['players']) == 2
        return
    pytest.skip('no AHL club with two goalies')


def test_ahl_release_surplus_keeps_the_minimum_and_is_idempotent(roster, web):
    """An unlisted spare forward still leaves; the club keeps 12 forwards and the next preview is empty."""
    r = roster
    lists = all_ahl_lists(r)
    for n in range(37, 69):
        players = r.team(n)['players']
        forwards = [p for p in players if p['group'] == 'F']
        if len(forwards) <= 12:
            continue
        drop = min(forwards, key=lambda p: p['overall'])
        card = {f['key']: f['value'] for f in r.player(drop['id'])['fields']}
        key = f"{r.team(n)['team']['name']} Synthetic"
        lists[key] = [x for x in lists[key] if not (x['birthdate'] == card['birth']
                                                    and x['name'].split()[-1] == drop['last'])]
        web.ahl_clubs, web.ahl = list(lists), lists
        u = r.preview_update()
        assert [(c['switch'], c['kind']) for c in u['changes'] if c['id'] == drop['id']] == [('ahl', 'release')]
        r.apply_update()
        assert r.player(drop['id'])['team'] == 0
        assert sum(p['group'] == 'F' for p in r.team(n)['players']) >= 12
        again = r.preview_update(refresh=False)
        assert again['changes'] == [] and again['conflicts'] == []
        return
    pytest.skip('no AHL club with a spare forward')


def test_ahl_fill_to_cover_a_moved_goalie_is_not_oscillating(roster, web):
    """An AHL club that loses a listed goalie fills the hole; the unlisted filler stays and the next preview is empty."""
    r = roster
    lists = all_ahl_lists(r)
    for n in range(37, 69):
        goalies = [p for p in r.team(n)['players'] if p['group'] == 'G']
        if len(goalies) != 2:
            continue
        other = 38 if n != 38 else 37
        moved = goalies[1]
        card = {f['key']: f['value'] for f in r.player(moved['id'])['fields']}
        key_a, key_b = (f"{r.team(x)['team']['name']} Synthetic" for x in (n, other))
        row = next(x for x in lists[key_a] if x['birthdate'] == card['birth']
                   and x['name'].split()[-1] == moved['last'])
        lists[key_a].remove(row)
        lists[key_b].append(row)
        web.ahl_clubs, web.ahl = list(lists), lists
        u = r.preview_update()
        assert [c['text'] for c in kinds(u, 'move') if c['id'] == moved['id']] == [
            f"{r._world.where(n)} -> {r._world.where(other)}"]
        r.apply_update()
        assert r.player(moved['id'])['team'] == other
        assert sum(p['group'] == 'G' for p in r.team(n)['players']) >= 2
        again = r.preview_update(refresh=False)
        assert again['changes'] == [] and again['conflicts'] == []
        assert r.problems()['blocking'] == []
        return
    pytest.skip('no AHL club with two goalies')


def test_the_ahl(roster, web, backups):
    r = roster
    star, kid = pick(r, 50), {**FILLER, 'name': 'Petit Nouveau', 'birthdate': '2006-01-02'}
    card = {f['key']: f['value'] for f in r.player(star['id'])['fields']}
    web.ahl['Laval Rocket'] = [x for x in web.ahl.get('Laval Rocket', []) if x.get('name') != star['name']]
    web.ahl['Calgary Wranglers'] = [{**FILLER, 'name': star['name'], 'birthdate': card['birth'], 'tp_jersey_number': '98'}, kid,
                                    *(dict(FILLER, name=f'Nobody Else{i}', birthdate='') for i in range(10))]
    u = r.preview_update({'ahl': True, 'ahl_create': False})
    assert [c['text'] for c in u['changes'] if c['id'] == star['id'] and c['kind'] == 'move'] == ['Laval (AHL) -> Calgary (AHL)']
    assert not [c for c in u['changes'] if c['name'] == 'Petit Nouveau']
    r.preview_update({'ahl': True, 'ahl_create': True}, refresh=False)
    r.apply_update(skip=[c['key'] for c in r.preview_update({'ahl': True, 'ahl_create': True}, refresh=False)['changes']
                         if 'fillerman' in c['name'].lower()])
    assert r.player(star['id'])['team'] == 61 and r.player(star['id'])['number'] == 98
    assert r.search('petit nouveau')['players'][0]['team'] == 61
    assert r.problems()['blocking'] == []
    r.save(backups=backups)
    sound(r.folder)


# --- trouble with the sources ----------------------------------------------------------------------
OFFLINE = urllib.error.URLError('getaddrinfo failed')


def test_offline(roster, web):
    web.broken[''] = OFFLINE
    with pytest.raises(core.SyncError) as e:
        roster.preview_update()
    assert e.value.code == 'network' and 'Nothing was changed' in str(e.value)
    assert 'getaddrinfo' not in str(e.value) and 'getaddrinfo' in e.value.detail
    with pytest.raises(core.SyncError) as e:
        roster.apply_update()
    assert e.value.code == 'preview'
    with pytest.raises(core.SyncError):
        roster.preview_update(refresh=False)
    web.broken.clear()
    roster.preview_update()
    asked = len(web.asked)
    roster.preview_update()
    assert len(web.asked) == asked                              # ten minutes old at most: not asked again


def test_saved_copies_are_used_offline(roster, web, monkeypatch):
    roster.preview_update()
    real = sources.time.time
    monkeypatch.setattr(sources.Web.__init__, '__defaults__', (True, lambda: real() + 3600, None))
    web.broken[''] = OFFLINE
    u = roster.preview_update()
    assert all(s['saved'] and 'saved copy' in s['problem'] and s['as_of'] for s in u['sources'])
    assert all('getaddrinfo' not in s['problem'] and 'getaddrinfo' in s['detail'] for s in u['sources'])


def test_old_and_damaged_cache_files_are_read_again(roster, web, tmp_path):
    r = roster
    good = r.preview_update()
    files = sorted((tmp_path / 'cache' / 'web').iterdir())
    for i, path in enumerate(files):
        d = json.loads(path.read_text(encoding='utf-8'))
        if i % 4 == 0:                                  # as the first version of this module wrote them
            path.write_text(json.dumps({'url': d['url'], 'at': d['at'], 'body': {'SOME NAME': 'C'}}), encoding='utf-8')
        elif i % 4 == 1:
            path.write_text(path.read_text(encoding='utf-8')[:60], encoding='utf-8')
        elif i % 4 == 2:
            path.write_text(json.dumps({**d, 'body': [[1]]}), encoding='utf-8')
        else:
            path.write_text(json.dumps({**d, 'version': 1}), encoding='utf-8')
    web.asked.clear()
    again = r.preview_update()
    assert len(web.asked) == len(files) and again['changes'] == good['changes']
    assert all(s['problem'] == '' for s in again['sources'])


@pytest.mark.parametrize('part, page, key, code', [
    ('/roster/BOS', b'{"players": []}', 'nhl', 'format'), ('/roster/BOS', b'<html>Moved</html>', 'nhl', 'format'),
    ('/roster/BOS', b'{"forwards": [], "defensemen": [], "goalies": []}', 'nhl', 'format'),
    ('dailyfaceoff', b'<html>new look</html>', 'lines', None), ('htmlreports', b'<html></html>', 'letters', None),
    ('club-stats', b'[]', 'stats', None), ('hockeytech', b'({"nothing": 1})', 'ahl', None)])
def test_a_source_that_changed_its_format(roster, web, part, page, key, code):
    web.broken[part] = page
    if code:
        with pytest.raises(core.SyncError) as e:
            roster.preview_update()
        assert e.value.code == code
        return
    u = roster.preview_update({'ahl': True})
    source = next(s for s in u['sources'] if s['key'] == key)
    assert 'changed the page' in source['problem'] or 'no letters' in source['problem']
    roster.apply_update()
    assert roster.problems()['blocking'] == []


def test_a_cancelled_update_changes_nothing(roster, web):
    class Stop(Exception):
        pass

    def stop(text, done, total):
        raise Stop
    with pytest.raises(Stop):
        roster.preview_update(progress=stop)
    web.move(pick(roster, 'MTL')['id'], 'TOR')
    roster.preview_update()
    before = bytes(roster._db)
    with pytest.raises(Stop):
        roster.apply_update(progress=stop)
    assert bytes(roster._db) == before and not roster.can_undo
    roster.apply_update()


# --- without a save --------------------------------------------------------------------------------
def test_names():
    assert update.norm('Øystein Müller-Straße') == 'oysteinmullerstrasse'
    for a, b in (('matthew', 'matt'), ('alexander', 'alex'), ('jj', 'janis'), ('mitchell', 'mitch'), ('aleksei', 'alexey'),
                 ('alexei', 'aleksey'), ('yegor', 'egor'), ('nikolai', 'nikolay'), ('filip', 'phillip')):
        assert update.same_first(a, b) and update.same_first(b, a)
    assert not update.same_first('paul', 'peter') and not update.same_first('', 'x')


def test_redirects_and_slow_pages(monkeypatch):
    import http.server
    import threading
    import time

    class Site(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path == '/away':
                self.send_response(302)
                self.send_header('Location', f'http://localhost:{self.server.server_port}/drip')
                return self.end_headers()
            self.send_response(200)
            self.end_headers()
            for _ in range(30 if self.path == '/drip' else 1):
                self.wfile.write(b'x')
                time.sleep(.05)
    site = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Site)
    threading.Thread(target=site.serve_forever, daemon=True).start()
    at = f'http://127.0.0.1:{site.server_port}'
    try:
        assert REAL_GET(at + '/page') == b'x'
        with pytest.raises(sources.FormatError):
            REAL_GET(at + '/away')
        monkeypatch.setattr(sources, 'WHOLE', .3)
        start = time.monotonic()
        with pytest.raises(OSError):
            REAL_GET(at + '/drip')
        assert time.monotonic() - start < 1.2
    finally:
        site.shutdown()


def test_pages_are_checked():
    with pytest.raises(sources.FormatError):
        sources.parse_report(b'<td class="teamHeading">A</td><td>NOBODY</td>')
    assert sources.parse_report('<td class="teamHeading">A</td><td>4</td><td>C</td><td align="left">JEAN BÉLIVEAU  (C)</td>'.encode(
        'latin1')) == [[4, 'JEAN BÉLIVEAU', 'C']]
    assert sources.parse_schedule(b'{"games": []}') is None
    with pytest.raises(sources.FormatError):
        sources.parse_lines(b'<html></html>')


def test_only_named_hosts_are_ever_asked():
    text = open(sources.__file__, encoding='utf-8').read()
    assert set(re.findall(r'https://([\w.-]+)', text)) == {'api-web.nhle.com', 'www.nhl.com', 'www.dailyfaceoff.com',
                                                         'lscluster.hockeytech.com', 'moneypuck.com'}
    assert sources.USER_AGENT == 'overtime-nhl24'


def test_the_options_are_described():
    assert [o['key'] for o in core.update_options()] == list(update.DEFAULTS)
    json.dumps([core.update_options(), core.create_options(), core.strategy_layout(), core.player_fields('G')])


# --- Centre Ice raw-stat ratings in Roster + ratings (off by default)
def rating_options():
    return {**{k: False for k in update.DEFAULTS}, 'ratings': True}


def test_the_rating_refresh_is_off_by_default_and_changes_nothing(roster, web):
    r = roster
    before = bytes(r._db)
    u = r.preview_update({k: False for k in update.DEFAULTS})
    assert u['ratings'] == [] and u['counts']['ratings'] == 0 and not kinds(u, 'rating')
    assert bytes(r._db) == before
    assert not any('/edge/' in asked or 'moneypuck' in asked or 'position=goalies' in asked for asked in web.asked)


def test_roster_plus_ratings_previews_writes_attributes_and_undo(roster, web, backups):
    """Roster + ratings runs the new Centre Ice model (NHL MoneyPuck.com + Edge + NHL.com, AHL hockeytech) in the
    same preview/apply/undo step as the roster update, writing attributes and the proven overall directly."""
    from nhl24_core import centre_ice as ci
    r = roster
    before = bytes(r._db)
    world = World(bytearray(r._db))
    # make one player thin on Edge and one with thin current games so the low-confidence path is exercised
    nhl_ids = sorted(int(p['nhl']) for c in NUMBERS for p in web.clubs.get(c, []))
    assert nhl_ids
    web.no_edge.add(nhl_ids[0])
    web.thin[nhl_ids[1]] = [2, 40, 40]
    steps = []
    u = r.preview_update(rating_options(), progress=lambda _text, done, total: steps.append(done / total))
    assert steps[0] == 0 and steps[-1] == 1 and steps == sorted(steps)
    assert bytes(r._db) == before
    rated = {x['id']: x for x in u['ratings']}
    assert rated and any(x['league'] == 'NHL' for x in rated.values())
    assert all(set(x['groups']) in (set(ci.SKATER_GROUPS), set(ci.GOALIE_GROUPS), set()) for x in rated.values())
    assert all((x['attrs'] or x['status'] != 'change') for x in rated.values())
    changes = [c for c in u['changes'] if c['kind'] == 'rating']
    assert u['counts']['ratings'] == len(changes) > 0
    assert u['counts']['ratings_total'] == len(u['ratings']) + u['counts']['ratings_outside']
    assert any('outside the model scope' in n for n in u['notes'])
    assert any(x['confidence'] == 'low' and x['reason'] for x in rated.values())
    assert any('Edge' in n for x in rated.values() for n in x.get('notes', []))
    # the preview row's overall is the proven formula over its groups (or the drop cap max(start-6, formula))
    for x in rated.values():
        if x['status'] != 'change' or not x['groups']:
            continue
        role = world.group(x['id'])
        calc = ci.overall_of(role, x['groups'])
        assert x['new_overall'] == calc, x['name']
    # apply: only rating tables change; types/roles/potentials stay
    was = {w: r.player(w) for w in rated}
    out = r.apply_update()
    assert out['done'].get('ratings') == len(changes) and out['failed'] == []
    d = diff(before, bytes(r._db))
    assert set(d) <= {'dSvy', 'mHuy'} and all(v['rows'] <= set(rated) for v in d.values())
    world = r._world
    applied = 0
    for w, x in rated.items():
        now = r.player(w)
        assert (now['type'], now['role'], now['position'], now['potential'], now['gold'], now['silver']) == \
               (was[w]['type'], was[w]['role'], was[w]['position'], was[w]['potential'], was[w]['gold'], was[w]['silver'])
        if x['status'] == 'change' and x['attrs']:
            applied += 1
            card = {f['key']: f['value'] for f in now['fields']}
            assert now['overall'] == x['new_overall']
            assert all(card[a['key']] == a['new'] for a in x['attrs'])
            assert players.franchise_overall(world, w) == x['new_overall'] == world.overall(w)
        elif x['status'] == 'same':
            assert now['overall'] == was[w]['overall']
    assert applied > 0
    r.undo()
    assert bytes(r._db) == before
    # unticking one player leaves only him as he was; the rest stays through Save
    r.preview_update(rating_options(), refresh=False)
    first = changes[0]['id']
    r.apply_update(skip=[f'rating:{first}'])
    assert r.player(first)['overall'] == was[first]['overall']
    other = next(c['id'] for c in changes if c['id'] != first)
    assert r.player(other)['overall'] == rated[other]['new_overall']
    r.save(backups=backups)
    assert core.open_slot(r.savedata, r.slot).player(other)['overall'] == rated[other]['new_overall']
    sound(r.folder)


@pytest.mark.parametrize('skaters', [5, 700, 2000])
def test_the_progress_never_goes_back_when_more_has_to_be_asked(monkeypatch, skaters):
    """NHL Edge is asked about every skater, and how many there are is known only after the rosters came in."""
    each = skaters // 32 + 1
    season = {'season': 20262027, 'skaters': {}, 'goalies': {}}

    class Quick:
        saved, oldest, error = False, None, None

        def __init__(self, refresh):
            pass

        def each(self, jobs, step):
            out = {}
            for key in jobs:
                if key in sources.CLUBS and self is webs['nhl']:
                    n = list(sources.CLUBS).index(key) * each
                    out[key] = [{'nhl': n + k, 'position': 'C'} for k in range(each)]
                else:
                    out[key] = {**season}
                step()
            return out

        def read(self, url, parse, tag=''):
            return None
    webs = {}

    def web(refresh):
        made = Quick(refresh)
        webs.setdefault('nhl', made)            # the rosters are the first thing asked for
        return made
    monkeypatch.setattr(sources, 'Web', web)
    steps = []
    sources.gather({'nhl', 'stats', 'ratings'}, list(sources.CLUBS), progress=lambda *a: steps.append(a))
    shares = [done / total for _text, done, total in steps]
    assert shares[0] == 0 and shares[-1] == 1 and shares == sorted(shares)
    assert 'NHL Edge' in {text for text, _done, _total in steps}
    edge = [done for text, done, _total in steps if text == 'NHL Edge']
    assert edge[0] < .97 and len(set(edge)) > len(edge) * .9            # it still moves while Edge is read
