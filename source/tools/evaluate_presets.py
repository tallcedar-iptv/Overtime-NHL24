"""Evaluate the ratings presets on a simulated league whose true abilities are known.

A real league cannot answer "which preset is closer to the truth", because nobody knows a player's true ability.
A simulated one can: every player gets a hidden true rating per group (shoot, puck, sense, skate, physical,
defense), an age with an ageing curve, a stored card that is the truth seen through EA-style noise and a year of lag,
and three seasons of MoneyPuck-shaped stats (plus NHL Edge and NHL.com club rows) drawn from those abilities with
noise that shrinks with ice time.  Both presets then rate the league through ratings_model.plan(), exactly as the
app does, and are scored against the truth.

    python tools/evaluate_presets.py                 # 5 seeds, summary table
    python tools/evaluate_presets.py --seeds 11 12   # chosen seeds
    python tools/evaluate_presets.py --detail        # per ice-time and age band too

Stdlib only, deterministic for a seed, no network, no files written.  docs/RATINGS_MODEL.md.
"""
import argparse
import datetime
import math
import os
import random
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from nhl24_core import centre_ice as ci  # noqa: E402
from nhl24_core import players, ratings_model as rm  # noqa: E402
from nhl24_core.world import CODES, group as group_of  # noqa: E402

GROUPS = ci.SKATER_GROUPS
YEARS = (2026, 2025, 2024)
CLUB_SEASONS = (20262027, 20252026, 20242025)

# ageing of true ability, in rating points relative to the player's peak, by group
AGEING = {
    'skate': lambda a: -0.45 * max(0, a - 26) ** 1.25 - 1.2 * max(0, 22 - a),
    'shoot': lambda a: -0.30 * max(0, a - 28) ** 1.25 - 1.6 * max(0, 23 - a),
    'puck': lambda a: -0.22 * max(0, a - 29) ** 1.25 - 1.6 * max(0, 24 - a),
    'sense': lambda a: -0.12 * max(0, a - 31) ** 1.25 - 1.8 * max(0, 25 - a),
    'physical': lambda a: -0.20 * max(0, a - 30) ** 1.2 - 1.0 * max(0, 23 - a),
    'defense': lambda a: -0.15 * max(0, a - 31) ** 1.2 - 1.4 * max(0, 25 - a),
}


class World:
    """The parts of nhl24_core.world.World that the ratings presets read."""

    def __init__(self):
        self._p, self._vals, self.rated = {}, {}, {}
        self.CODES = CODES

    def add(self, w, pos, club, overall, card, age):
        grp = group_of(pos)
        tags = players.tags(grp)
        vals = {tag: 50 for tag in set(tags.values()) | set(players.SKATER_BEHIND) | set(players.GOALIE_BEHIND)
                | {'hFLF', 'QgFs', 'QoMA', 'mBef', 'JGFa'}}
        vals['hFLF'] = overall
        for key, value in card.items():
            vals[tags[key]] = value
        today = datetime.date.today()
        self._p[w] = {'pos': pos, 'club': club, 'group': grp, 'born': (today.year - age, 0, 0)}
        self._vals[w] = vals
        self.rated[w] = ('dSvy', 0)

    def name(self, w):
        return f'Sim Player{w}'

    def first(self, w):
        return 'Sim'

    def position(self, w):
        return self._p[w]['pos']

    def group(self, w):
        return self._p[w]['group']

    def club(self, w):
        return self._p[w]['club']

    def team_name(self, number):
        return f'{CODES.get(number, "?")} Team'

    def rating(self, w, tag):
        return self._vals[w].get(tag, 50)

    def set_rating(self, w, tag, value):
        self._vals[w][tag] = value

    def overall(self, w):
        return self.rating(w, 'hFLF')

    def bio(self, w, tag):
        y, m, d = self._p[w]['born']
        return {'qFnd': y - 1900, 'JKLp': m, 'Kswi': d}[tag]


def _poisson(rnd, lam):
    if lam <= 0:
        return 0
    if lam > 60:
        return max(0, int(round(rnd.gauss(lam, math.sqrt(lam)))))
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rnd.random()
        if p <= limit:
            return k
        k += 1


def _season_row(rnd, pid, year, kind, talent, team_fx, minutes, gp, is_center):
    """One MoneyPuck seasonSummary row (the columns centre_ice.skater_season_features reads)."""
    z = {g: (talent[g] - 82.0) / 4.0 for g in GROUPS}
    d = kind == 'D'
    hours = minutes / 60.0
    xg60 = (0.22 if d else 0.85) * math.exp((0.30 if d else 0.25) * z['shoot'] + 0.05 * z['sense'])
    finish = 1.0 + 0.05 * z['shoot']
    shots60 = (3.9 if d else 6.3) * math.exp(0.20 * z['shoot'] + 0.03 * z['skate'])
    a1_60 = (0.36 if d else 0.65) * math.exp(0.30 * z['puck'] + 0.10 * z['sense'])
    a2_60 = (0.42 if d else 0.45) * math.exp(0.10 * z['puck'] + 0.10 * z['sense'])
    hits60 = (3.4 if d else 6.0) * math.exp(0.40 * z['physical'])
    pim60 = (1.6 if d else 1.9) * math.exp(0.20 * z['physical'])
    take60 = (0.76 if d else 0.85) * math.exp(0.20 * z['defense'] + 0.10 * z['sense'])
    give60 = (0.80 if d else 0.75) * math.exp(-0.15 * z['puck'])
    blocks60 = (4.2 if d else 2.0) * math.exp(0.20 * z['defense'])
    xgf60 = 3.0 * math.exp(0.07 * z['sense'] + 0.05 * z['puck'] + 0.03 * z['shoot'] + team_fx[0])
    xga60 = 2.9 * math.exp(-0.08 * z['defense'] - 0.03 * z['sense'] + team_fx[1])
    xg = _poisson(rnd, xg60 * hours * 10) / 10.0
    goals = _poisson(rnd, xg * finish)
    sog = max(goals, _poisson(rnd, shots60 * hours))
    a1, a2 = _poisson(rnd, a1_60 * hours), _poisson(rnd, a2_60 * hours)
    onf = _poisson(rnd, xgf60 * hours * 10) / 10.0
    ona = _poisson(rnd, xga60 * hours * 10) / 10.0
    cf = _poisson(rnd, (55 + 5 * z['sense'] + 3 * z['puck']) * hours)
    ca = _poisson(rnd, (54 - 4 * z['defense']) * hours)
    starts = max(1, int(gp * (10 if d else 8)))
    oz_share = min(0.6, max(0.1, 0.33 + 0.02 * z['shoot'] + 0.02 * z['puck'] - 0.01 * z['defense']))
    dz_share = min(0.6, max(0.1, 0.28 + 0.02 * z['defense'] - 0.01 * z['shoot']))
    oz = _poisson(rnd, starts * oz_share)
    dz = _poisson(rnd, starts * dz_share)
    nz = max(0, starts - oz - dz)
    fo = _poisson(rnd, 15 * gp) if is_center else _poisson(rnd, 0.5 * gp)
    fo_pct = min(0.7, max(0.3, 0.5 + 0.015 * z['defense'] + rnd.gauss(0, 0.02)))
    fw = int(round(fo * fo_pct))
    blocks = _poisson(rnd, blocks60 * hours)
    hits = _poisson(rnd, hits60 * hours)
    pim = 2 * _poisson(rnd, pim60 * hours / 2)
    take, give = _poisson(rnd, take60 * hours), _poisson(rnd, give60 * hours)
    game_score = 0.75 * goals + 0.7 * a1 + 0.55 * a2 + 0.075 * sog + 0.05 * blocks + 0.15 * (onf - ona)
    row = {'playerId': pid, 'season': year, 'name': f'Sim {pid}', 'team': 'TOR', 'position': 'C',
           'games_played': gp, 'icetime': minutes * 60.0, 'shifts': int(gp * (23 if d else 19)),
           'gameScore': game_score,
           'onIce_xGoalsPercentage': onf / (onf + ona) if onf + ona > 0 else 0.5,
           'onIce_corsiPercentage': cf / (cf + ca) if cf + ca > 0 else 0.5,
           'onIce_fenwickPercentage': cf / (cf + ca) if cf + ca > 0 else 0.5,
           'I_F_goals': goals, 'I_F_xGoals': xg, 'I_F_shotsOnGoal': sog, 'I_F_primaryAssists': a1,
           'I_F_secondaryAssists': a2, 'I_F_points': goals + a1 + a2, 'I_F_hits': hits,
           'I_F_takeaways': take, 'I_F_giveaways': give, 'I_F_penalityMinutes': pim,
           'shotsBlockedByPlayer': blocks, 'OnIce_F_xGoals': onf, 'OnIce_A_xGoals': ona,
           'OnIce_F_goals': _poisson(rnd, onf), 'OnIce_A_goals': _poisson(rnd, ona),
           'I_F_oZoneShiftStarts': oz, 'I_F_dZoneShiftStarts': dz, 'I_F_neutralZoneShiftStarts': nz,
           'I_F_highDangerGoals': int(goals * 0.35), 'I_F_highDangerxGoals': xg * 0.35,
           'I_F_highDangerShots': int(sog * 0.2), 'I_F_rebounds': int(sog * 0.13),
           'faceoffsWon': fw, 'faceoffsLost': fo - fw}
    club = {'gamesPlayed': gp, 'plusMinus': row['OnIce_F_goals'] - row['OnIce_A_goals'],
            'powerPlayGoals': int(goals * 0.2), 'shots': sog, 'goals': goals}
    return row, club


def simulate(seed, n_forwards=200, n_defence=110):
    """(world, placed, data, truth) for a simulated league; truth[w] = {'groups', 'overall', 'age', 'minutes'}."""
    rnd = random.Random(seed)
    world = World()
    placed, truth = {}, {}
    rows = {y: [] for y in YEARS}
    clubs, edge = {}, {}
    team_fx = {n: (rnd.gauss(0, 0.06), rnd.gauss(0, 0.06)) for n in range(1, 33)}
    w = 0
    for kind, count in (('F', n_forwards), ('D', n_defence)):
        for i in range(count):
            w += 1
            pid = 8400000 + w
            if kind == 'F':
                pos = ('C', 'LW', 'RW')[i % 3]
            else:
                pos = ('LD', 'RD')[i % 2]
            age = int(min(38, max(19, round(rnd.gauss(27, 4)))))
            level = rnd.gauss(84.0, 3.6)
            peak = {g: level + rnd.gauss(0, 3.2) for g in GROUPS}
            if kind == 'D':
                peak['defense'] += 2.0
                peak['shoot'] -= 1.0

            def at(a):
                return {g: max(40.0, min(99.0, peak[g] + AGEING[g](a))) for g in GROUPS}
            true_now = at(age)
            true_groups = {g: int(round(v)) for g, v in true_now.items()}
            true_ovr = ci.overall_of(kind, true_groups)
            # EA's card: last season's ability seen with error, a shared bias plus per-group noise
            last = at(age - 1)
            bias = rnd.gauss(0, 1.8)
            card_groups = {g: max(1, min(99, int(round(last[g] + bias + rnd.gauss(0, 3.0))))) for g in GROUPS}
            start = ci.overall_of(kind, card_groups)
            card, _ = ci.attribute_targets(kind, pos, card_groups)
            club = 1 + (w % 32)
            world.add(w, pos, club, start, card, age)
            placed[w] = ({'nhl': pid, 'position': pos}, club)
            # ice time and games per season (current season is about 40% played)
            toi = (16.0 + 0.55 * (true_ovr - 84)) if kind == 'D' else (13.5 + 0.55 * (true_ovr - 84))
            toi = min(26.0 if kind == "D" else 22.0, max(8.0, toi + rnd.gauss(0, 2.0)))
            r = rnd.random()
            per_season = []
            for s, year in enumerate(YEARS):
                full = 33 if s == 0 else 82
                if age - s < 20 or (s > 0 and r < 0.06):
                    gp = 0                              # not yet in the NHL
                elif s == 0 and r > 0.95:
                    gp = rnd.randint(3, 12)             # call-up
                elif rnd.random() < 0.15:
                    gp = rnd.randint(int(full * 0.25), int(full * 0.7))   # injured part of the season
                else:
                    gp = rnd.randint(int(full * 0.85), full)
                per_season.append(gp)
            minutes_now = minutes_total = 0.0
            for s, year in enumerate(YEARS):
                gp = per_season[s]
                if gp <= 0:
                    continue
                minutes = gp * toi * rnd.uniform(0.92, 1.08)
                minutes_total += minutes
                if s == 0:
                    minutes_now = minutes
                row, club_row = _season_row(rnd, pid, year, kind, at(age - s), team_fx[club], minutes, gp,
                                            pos == 'C')
                rows[year].append(row)
                clubs.setdefault(str(pid), {})[CLUB_SEASONS[s]] = club_row
            if per_season[0] > 0 and rnd.random() > 0.15:
                z_skate = (true_now['skate'] - 82.0) / 4.0
                z_shoot = (true_now['shoot'] - 82.0) / 4.0
                b60 = (2.0 if kind == 'D' else 6.1) * math.exp(0.45 * z_skate)
                edge[str(pid)] = {
                    'speed': (21.6 if kind == 'D' else 22.2) + 0.65 * z_skate + rnd.gauss(0, 0.35),
                    'bursts': _poisson(rnd, b60 * minutes_now / 60.0),
                    'shot': (90.0 if kind == 'D' else 84.3) + 3.0 * z_shoot + rnd.gauss(0, 2.0),
                    'avgshot': (68.0 if kind == 'D' else 52.5) + 2.5 * z_shoot + rnd.gauss(0, 1.5),
                    'dzone': 0.40}
            truth[w] = {'groups': true_groups, 'overall': true_ovr, 'age': age, 'minutes': minutes_total,
                        'minutes_now': minutes_now,
                        'kind': kind, 'start': start, 'card_groups': card_groups}
    seasons = {str(y): {'skaters': {'season': y, 'players': {str(r['playerId']): r for r in rows[y]}},
                        'goalies': None} for y in YEARS}
    data = {'moneypuck': {'years': list(YEARS), 'seasons': seasons},
            'ratings': {'seasons': list(CLUB_SEASONS), 'players': clubs, 'edge': edge}}
    return world, placed, data, truth


def _ranks(values):
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2.0
        i = j + 1
    return ranks


def spearman(a, b):
    if len(a) < 3:
        return float('nan')
    ra, rb = _ranks(a), _ranks(b)
    ma, mb = statistics.fmean(ra), statistics.fmean(rb)
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = math.sqrt(sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb))
    return num / den if den else float('nan')


def score(seed, n_forwards=200, n_defence=110, config_overrides=None):
    """{source: {metric_key: (spearman, mae)}} for 'start', 'calibrated' and 'realistic', with per-band keys."""
    world, placed, data, truth = simulate(seed, n_forwards, n_defence)
    cal = {r['id']: r for r in rm.plan(world, placed, data, preset='centre_ice')['rows']}
    world2, placed2, data2, _ = simulate(seed, n_forwards, n_defence)
    real = {r['id']: r for r in rm.plan(world2, placed2, data2, preset='realistic',
                                        config_overrides=config_overrides)['rows']}
    ids = [w for w in truth if w in cal and w in real and cal[w].get('status') in ('change', 'same')
           and real[w].get('status') in ('change', 'same')]

    def band_minutes(m):
        return 'min<300' if m < 300 else 'min300-900' if m <= 900 else 'min>900'   # all seasons' ice time

    def band_age(a):
        return 'age<=23' if a <= 23 else 'age24-29' if a <= 29 else 'age>=30'
    out = {}
    sources = {
        'start': lambda w: (truth[w]['card_groups'], truth[w]['start']),
        'calibrated': lambda w: (cal[w]['groups'], cal[w]['new_overall']),
        'realistic': lambda w: (real[w]['groups'], real[w]['new_overall']),
    }
    subsets = {'all': ids}
    for w in ids:
        subsets.setdefault(band_minutes(truth[w]['minutes']), []).append(w)
        subsets.setdefault(band_age(truth[w]['age']), []).append(w)
    for name, get in sources.items():
        res = {}
        for subset, members in subsets.items():
            for metric in ('overall',) + GROUPS:
                pred, true = [], []
                for w in members:
                    groups, ovr = get(w)
                    pred.append(ovr if metric == 'overall' else groups[metric])
                    true.append(truth[w]['overall'] if metric == 'overall' else truth[w]['groups'][metric])
                mae = statistics.fmean(abs(p - t) for p, t in zip(pred, true)) if pred else float('nan')
                res[(subset, metric)] = (spearman(pred, true), mae, len(pred))
        out[name] = res
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--seeds', type=int, nargs='*', default=[1, 2, 3, 4, 5])
    ap.add_argument('--detail', action='store_true', help='also show ice-time and age bands')
    args = ap.parse_args(argv)
    results = [score(s) for s in args.seeds]
    subsets = ['all']
    if args.detail:
        subsets += ['min<300', 'min300-900', 'min>900', 'age<=23', 'age24-29', 'age>=30']
    print(f'Seeds {args.seeds}; median across seeds. rho = Spearman vs truth, MAE in rating points.')
    for subset in subsets:
        n = statistics.median(r['realistic'].get((subset, 'overall'), (0, 0, 0))[2] for r in results)
        print(f'\n[{subset}] players per seed: {int(n)}')
        if not n:
            continue
        print(f"{'metric':<9} | {'start rho':>9} {'MAE':>5} | {'calib rho':>9} {'MAE':>5} | "
              f"{'real rho':>8} {'MAE':>5} | {'diff rho':>8}")
        for metric in ('overall',) + GROUPS:
            row = []
            for src in ('start', 'calibrated', 'realistic'):
                vals = [r[src].get((subset, metric)) for r in results if r[src].get((subset, metric))]
                row.append((statistics.median(v[0] for v in vals), statistics.median(v[1] for v in vals)))
            diffs = [r['realistic'][(subset, metric)][0] - r['calibrated'][(subset, metric)][0] for r in results
                     if (subset, metric) in r['realistic']]
            print(f'{metric:<9} | {row[0][0]:9.3f} {row[0][1]:5.2f} | {row[1][0]:9.3f} {row[1][1]:5.2f} | '
                  f'{row[2][0]:8.3f} {row[2][1]:5.2f} | {statistics.median(diffs):+8.3f}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
