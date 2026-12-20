"""Attribute-based rating refresh: an approximate model built from NHL numbers, not EA's formula.

The numbers:
- up to three NHL seasons (the current one and the two before), each weighted by how recent it is (`SEASON_WEIGHTS`);
  a season counts only with enough games (`MIN_GP`: 20 for skaters, 10 for goalies), and a player needs two such
  seasons (`MIN_SEASONS`) or is skipped;
- what the player did in them: goals, assists, shots, shooting percentage (shrunk to the league's 0.09), power-play
  goals, penalty minutes, plus/minus, ice time, face-off wins, and from NHL Edge the top skating speed, 20+ mph bursts
  per game, top and average shot speed, and defensive-zone share; for goalies save percentage (shrunk to 0.905 over
  150 shots), goals against per 60, shots against per game, starts and wins. No other source is read.
- players are put in buckets by position (C, LW, RW, D, G) and player type (Sniper, Playmaker, Two-way, Power
  forward, Grinder, Enforcer, Offensive/Defensive/Two-way/Enforcer defenceman; all goalies one bucket). Every number is
  turned into a z-score inside its bucket, so no league-wide formula is used. A bucket with fewer than `MIN_PEERS` (10)
  players holding enough data is skipped whole.

What is written: attributes only, chosen for the bucket and the position (shooting, hands, skating, awareness,
defence, body; goalies: angles, rebound control, vision, shot recovery, poise). Each attribute's z-composite is built
from the metrics that belong to it (weights in `F_ATTRS`, `D_ATTRS`, `G_ATTRS`; `SENS` says how far a type's
attribute group may move). The target is the bucket's median stored attribute plus `BASE` x the bucket's spread x the
composite; it is blended half-way with the stored value (`BLEND`) and written only when it still differs by at least
`MIN_CHANGE` (3) points. The stored overall then moves by what the same attributes are worth in `ovr_calc`'s fitted
formula (`players.overall_after`), exactly as when the attributes are edited on a player's card; it is never set on
its own. Player types, roles, positions and X-Factors are left untouched.

Confidence:
  high     two seasons, `FULL_GP` games over them (82 skaters, 40 goalies), a large enough bucket, and for skaters
           the NHL Edge page. Its attributes may change.
  low      the player has the minimum, but not a full season's games over the seasons used, or (skaters) no Edge
           numbers. Nothing is written for him.
  skipped  fewer than two seasons with enough games, fewer than ten comparable players in the bucket, no ratings or
           type in this roster, or the roster is not the format this reads. Nothing is written for him.

Nothing here knows EA's own ratings formula: this is a guess from numbers, and is labelled so in the app.
"""
import statistics

from . import players
from .world import CODES, GOALIE, SKATER

SEASON_WEIGHTS = (0.5, 0.3, 0.2)       # the current season first, then each season before it
MIN_GP = {'skater': 20, 'goalie': 10}
MIN_SEASONS = 2
MIN_PEERS = 10
FULL_GP = {'skater': 82, 'goalie': 40}
MIN_CHANGE = 3
BLEND = 0.5
BASE = 0.9
K_SHPCT = 100.0                        # shots a shooting percentage is shrunk toward the league's 0.09 with
K_SV = 150.0                           # shots a save percentage is shrunk toward 0.905 with
LEAGUE_SHPCT = 0.09
LEAGUE_SV = 0.905
CAP_Z = 2.5

TYPES = {code: name for code, name in players.TYPES.values()}
GOALIE_TYPES = {code: name for code, name in players.GOALIE_TYPES.values()}

# every attribute key this module may write, by card group
GROUPS = {
    'wristshotAccuracy': 'shoot', 'wristshotPower': 'shoot', 'slapshotAccuracy': 'shoot', 'slapshotPower': 'shoot',
    'deking': 'hands', 'puckControl': 'hands', 'passing': 'hands',
    'speed': 'skate', 'acceleration': 'skate', 'agility': 'skate',
    'offensiveAwareness': 'off', 'defensiveAwareness': 'def', 'stickChecking': 'def', 'shotBlocking': 'def',
    'bodyChecking': 'phys', 'strength': 'phys', 'aggression': 'phys', 'faceoffs': 'face',
}
# how strongly a type's attribute group answers to the numbers (1 = the bucket's whole spread): the type's style
SENS = {
    'SNP': {'shoot': 1.1, 'hands': .7, 'skate': .9, 'off': 1.0, 'def': .5, 'phys': .4, 'face': .6},
    'PLY': {'shoot': .7, 'hands': 1.1, 'skate': .9, 'off': 1.1, 'def': .5, 'phys': .4, 'face': .6},
    'PWF': {'shoot': .9, 'hands': .8, 'skate': .7, 'off': 1.0, 'def': .6, 'phys': 1.1, 'face': .7},
    'GRN': {'shoot': .5, 'hands': .6, 'skate': .8, 'off': .5, 'def': 1.0, 'phys': 1.0, 'face': .6},
    'TWF': {'shoot': .9, 'hands': .9, 'skate': .9, 'off': .9, 'def': 1.0, 'phys': .7, 'face': .7},
    'ENF': {'shoot': .4, 'hands': .5, 'skate': .6, 'off': .4, 'def': .8, 'phys': 1.2, 'face': .5},
    'OFD': {'shoot': 1.1, 'hands': 1.1, 'skate': 1.0, 'off': 1.1, 'def': .8, 'phys': .5},
    'DFD': {'shoot': .5, 'hands': .7, 'skate': .8, 'off': .6, 'def': 1.2, 'phys': .9},
    'TWD': {'shoot': .8, 'hands': .9, 'skate': .9, 'off': .8, 'def': 1.1, 'phys': .7},
    'END': {'shoot': .4, 'hands': .5, 'skate': .6, 'off': .4, 'def': .9, 'phys': 1.2},
}

# attribute -> {metric: weight}: which numbers drive each attribute (weights are relative within one attribute)
F_ATTRS = {
    'wristshotAccuracy': {'gpg': .50, 'shpct': .35, 'spg': .15},
    'wristshotPower': {'shot': .60, 'avgshot': .40},
    'slapshotAccuracy': {'spg': .45, 'shpct': .30, 'gpg': .25},
    'slapshotPower': {'shot': .70, 'avgshot': .30},
    'deking': {'apg': .30, 'gpg': .30, 'pts': .20, 'bursts': .20},
    'puckControl': {'pts': .40, 'apg': .30, 'bursts': .30},
    'passing': {'apg': .65, 'pts': .35},
    'speed': {'speed': .65, 'bursts': .35},
    'acceleration': {'bursts': .60, 'speed': .40},
    'agility': {'bursts': .50, 'speed': .25, 'apg': .25},
    'offensiveAwareness': {'pts': .45, 'gpg': .30, 'ppgp': .25},
    'defensiveAwareness': {'plusp': .45, 'dzone': .35, 'toi': .20},
    'stickChecking': {'plusp': .55, 'dzone': .45},
    'shotBlocking': {'dzone': .60, 'plusp': .40},
    'bodyChecking': {'pimg': .60, 'plusp': .40},
    'strength': {'pimg': .50, 'shot': .30, 'bursts': .20},
    'aggression': {'pimg': 1.0},
    'faceoffs': {'fopct': 1.0},
}
D_ATTRS = {
    'wristshotAccuracy': {'gpg': .55, 'shpct': .30, 'spg': .15},
    'wristshotPower': {'shot': .60, 'avgshot': .40},
    'slapshotAccuracy': {'spg': .45, 'ppgp': .30, 'gpg': .25},
    'slapshotPower': {'shot': .70, 'avgshot': .30},
    'deking': {'apg': .30, 'pts': .30, 'gpg': .20, 'bursts': .20},
    'puckControl': {'pts': .40, 'apg': .30, 'toi': .15, 'bursts': .15},
    'passing': {'apg': .60, 'pts': .40},
    'speed': {'speed': .65, 'bursts': .35},
    'acceleration': {'bursts': .60, 'speed': .40},
    'agility': {'bursts': .50, 'speed': .25, 'apg': .25},
    'offensiveAwareness': {'pts': .45, 'ppgp': .35, 'gpg': .20},
    'defensiveAwareness': {'dzone': .35, 'plusp': .40, 'toi': .25},
    'stickChecking': {'plusp': .60, 'dzone': .40},
    'shotBlocking': {'dzone': .55, 'plusp': .45},
    'bodyChecking': {'pimg': .60, 'plusp': .40},
    'strength': {'pimg': .50, 'shot': .30, 'bursts': .20},
}
# Goalie card attributes driven by goalie numbers (no face-offs, no hands; goalie style is not split)
G_ATTRS = {
    'angles': {'svpct': .60, 'gaa': .40},
    'reboundControl': {'svpct': .50, 'sapg': .50},
    'vision': {'svpct': .50, 'gaa': .30, 'starts': .20},
    'shotRecover': {'sapg': .40, 'svpct': .40, 'starts': .20},
    'poise': {'svpct': .40, 'winpct': .30, 'gaa': .30},
}
NEGATE = {'gaa'}                        # a lower number is better

LABELS = {key: label for _title, names in (*players.SKATER_CARD, *players.GOALIE_CARD) for key, label in names}


def _acceptable(type_code, attr):
    """Whether this kind of player gets this attribute refreshed: forwards and defencemen the skater groups (centres
    face-offs, enforcers/power forwards/grinders aggression); goalies only their own."""
    if type_code in ('ENF', 'PWF', 'GRN') and attr == 'aggression':
        return True
    return attr not in ('aggression', 'faceoffs')


def _format_ok(world):
    """The roster has the rating tables and fields this model writes. A save of another format is not touched."""
    try:
        for group, table in (('S', SKATER), ('G', GOALIE)):
            fields = world.fields[table]
            if any(tag not in fields for tag in players.tags(group).values()):
                return False
            if 'hFLF' not in fields or 'QgFs' not in fields:
                return False
        return True
    except (KeyError, TypeError, AttributeError):
        return False


def _usable(rows, seasons, need):
    """The indexes (into `seasons`) of the seasons with at least `need` games."""
    return [i for i, s in enumerate(seasons) if (rows.get(s) or {}).get('gamesPlayed', 0) >= need]


def _weights(indexes):
    w = {i: SEASON_WEIGHTS[i] for i in indexes}
    total = sum(w.values()) or 1.0
    return {i: v / total for i, v in w.items()}


def _f(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0


def _skater_metrics(rows, seasons, ok, wts, edge, gp_now):
    R = [rows.get(seasons[i]) or {} for i in ok]
    W = [wts[i] for i in ok]
    gp = sum(w * _f(r.get('gamesPlayed')) for w, r in zip(W, R))
    if gp <= 0:
        return None

    def per(field):
        return sum(w * _f(r.get(field)) for w, r in zip(W, R)) / gp
    goals = sum(w * _f(r.get('goals')) for w, r in zip(W, R))
    shots = sum(w * _f(r.get('shots')) for w, r in zip(W, R))
    fo = sum(w * _f(r.get('faceoffWinPctg')) * _f(r.get('gamesPlayed')) for w, r in zip(W, R))
    fo_games = sum(w * _f(r.get('gamesPlayed')) for w, r in zip(W, R))
    m = {'gpg': per('goals'), 'apg': per('assists'), 'spg': per('shots'), 'ppgp': per('powerPlayGoals'),
         'pimg': per('penaltyMinutes'), 'plusp': per('plusMinus'),
         'shpct': (goals + LEAGUE_SHPCT * K_SHPCT) / (shots + K_SHPCT),
         'toi': sum(w * _f(r.get('avgTimeOnIcePerGame')) for w, r in zip(W, R)) / 60.0,
         'fopct': fo / fo_games if fo_games > 0 else None}
    m['pts'] = m['gpg'] + m['apg']
    if edge:
        m['speed'] = edge.get('speed')
        m['shot'] = edge.get('shot')
        m['avgshot'] = edge.get('avgshot')
        m['bursts'] = (edge.get('bursts') / gp_now) if gp_now else None
        m['dzone'] = edge.get('dzone')
    return {k: v for k, v in m.items() if isinstance(v, (int, float))}


def _goalie_metrics(rows, seasons, ok, wts):
    R = [rows.get(seasons[i]) or {} for i in ok]
    W = [wts[i] for i in ok]
    gp = sum(w * _f(r.get('gamesPlayed')) for w, r in zip(W, R))
    sa = sum(w * _f(r.get('shotsAgainst')) for w, r in zip(W, R))
    sv = sum(w * _f(r.get('saves')) for w, r in zip(W, R))
    ga = sum(w * _f(r.get('goalsAgainst')) for w, r in zip(W, R))
    toi = sum(w * _f(r.get('timeOnIce')) for w, r in zip(W, R)) / 60.0
    wins = sum(w * _f(r.get('wins')) for w, r in zip(W, R))
    starts = sum(w * _f(r.get('gamesStarted')) for w, r in zip(W, R))
    if gp <= 0:
        return None
    out = {'starts': starts, 'winpct': wins / gp}
    if sa > 0:
        out['svpct'] = (sv + LEAGUE_SV * K_SV) / (sa + K_SV)
    if toi > 0:
        out['gaa'] = ga * 60.0 / toi
    out['sapg'] = sa / gp
    return {k: v for k, v in out.items() if isinstance(v, (int, float))}


def _zstats(members):
    """{metric: (mean, spread, negate)} of the members' metrics."""
    keys = set()
    for p in members:
        keys |= set(p['metrics'])
    out = {}
    for k in sorted(keys):
        vals = [p['metrics'][k] for p in members if k in p['metrics']]
        if len(vals) < MIN_PEERS:
            continue
        out[k] = (statistics.mean(vals), statistics.pstdev(vals) if len(vals) > 1 else 0.0, k in NEGATE)
    return out


def _base(w, number, world, position, type_name, bucket, overall):
    """One player's result for the preview. `attrs` is [{'key', 'label', 'old', 'new'}]."""
    return {'id': w, 'name': world.name(w), 'team': CODES.get(number, '') if number else '',
            'team_name': world.team_name(number) if number else '', 'position': position, 'type': type_name,
            'bucket': bucket, 'overall': overall, 'new_overall': overall, 'confidence': 'skipped', 'reason': '',
            'attrs': []}


def plan(world, placed, data):
    """Every matched NHL player (placed: {player id: (real player, team number)}) with what the model makes of him:
    old and new overall, the attributes it would change, and a confidence flag. Does not write anything."""
    data = data or {}
    seasons = [int(s) for s in (data.get('seasons') or [])]
    stats, edge = data.get('players') or {}, data.get('edge') or {}
    type_of = {i: c for i, (c, _n) in players.TYPES.items()}
    failed = not _format_ok(world)
    results, records = [], []
    for w, (p, number) in placed.items():
        if w not in world.rated:
            continue
        pos = world.position(w)
        group = 'G' if pos == 'G' else 'D' if pos in ('LD', 'RD') else pos
        code = world.rating(w, 'QgFs')
        type_code = None if group == 'G' else type_of.get(code)
        type_name = (GOALIE_TYPES.get(code, '') or 'Goalie') if group == 'G' else TYPES.get(type_code, '')
        bucket = 'G' if group == 'G' else (f'{group}-{type_code}' if type_code else '')
        result = _base(w, number, world, pos, type_name, bucket, world.overall(w))
        results.append(result)
        if failed:
            result['reason'] = 'this roster is not the format the rating refresh reads'
            continue
        if p is None or 'nhl' not in p:
            result['reason'] = 'not on an NHL list today'
            continue
        rows = stats.get(str(p['nhl'])) or {}
        if group == 'G':
            ok = _usable(rows, seasons, MIN_GP['goalie'])
        else:
            if not type_code:
                result['reason'] = 'no playing type in this roster'
                continue
            ok = _usable(rows, seasons, MIN_GP['skater'])
        if len(ok) < MIN_SEASONS:
            result['reason'] = f'fewer than {MIN_SEASONS} seasons of enough NHL games'
            continue
        wts = _weights(ok)
        gp_now = _f((rows.get(seasons[0]) or {}).get('gamesPlayed')) if seasons else 0
        e = edge.get(str(p['nhl'])) if group != 'G' else None
        metrics = _goalie_metrics(rows, seasons, ok, wts) if group == 'G' else _skater_metrics(rows, seasons, ok, wts, e, gp_now)
        if not metrics:
            result['reason'] = 'no usable NHL numbers'
            continue
        records.append({'w': w, 'base': result, 'metrics': metrics, 'bucket': bucket, 'position': pos,
                        'type_code': type_code, 'gp': sum(_f((rows.get(seasons[i]) or {}).get('gamesPlayed')) for i in ok),
                        'has_edge': bool(e and metrics.get('speed') is not None), 'overall': world.overall(w)})
    buckets = {}
    for rec in records:
        buckets.setdefault(rec['bucket'], []).append(rec)
    for key, members in buckets.items():
        for rec, (conf, reason, attrs, new_overall) in zip(members, _bucket(world, key, members)):
            r = rec['base']
            r['confidence'], r['reason'] = conf, reason
            if conf == 'high' and attrs:
                r['attrs'], r['new_overall'] = attrs, new_overall
            elif conf == 'high':
                r['reason'] = 'no change: his numbers match his rating'
            else:
                r['confidence'], r['reason'] = conf, reason
    return results


def _bucket(world, key, members):
    """[(confidence, reason, attrs, new_overall)] for one bucket, in the order of `members`."""
    if len(members) < MIN_PEERS:
        why = f'fewer than {MIN_PEERS} comparable players in his position and type ({len(members)})'
        return [('skipped', why, [], None)] * len(members)
    goalie = key == 'G'
    group = 'G' if goalie else 'S'
    tags = players.tags(group)
    stats = _zstats(members)
    type_code = None if goalie else key.split('-', 1)[1]
    attrs_of = G_ATTRS if goalie else (D_ATTRS if members[0]['position'] in ('LD', 'RD') else F_ATTRS)
    stored = {}
    for a in attrs_of:
        vals = [world.rating(p['w'], tags[a]) for p in members]
        stored[a] = (statistics.median(vals), statistics.pstdev(vals) if len(vals) > 1 else 1.0)
    out = []
    for p in members:
        if p['gp'] < FULL_GP['goalie' if goalie else 'skater']:
            out.append(('low', f"only {p['gp']:.0f} games in the seasons used (under "
                               f"{FULL_GP['goalie' if goalie else 'skater']})", [], None))
            continue
        if not goalie and not p['has_edge']:
            out.append(('low', 'no NHL Edge numbers', [], None))
            continue
        changes = {}
        for a, weights in attrs_of.items():
            if not goalie and not _acceptable(type_code, a):
                continue
            if a == 'faceoffs' and p['position'] != 'C':
                continue
            num = den = 0.0
            for mk, weight in weights.items():
                v = p['metrics'].get(mk)
                if v is None or mk not in stats:
                    continue
                mean, spread, neg = stats[mk]
                if spread <= 0:
                    continue
                z = max(-CAP_Z, min(CAP_Z, (v - mean) / spread))
                if neg:
                    z = -z
                num += weight * z
                den += abs(weight)
            if not den:
                continue
            sens = 1.0 if goalie else SENS.get(type_code, {}).get(GROUPS[a], 0.0)
            if not sens:
                continue
            median, spread = stored[a]
            old = world.rating(p['w'], tags[a])
            target = max(1, min(99, int(round(median + BASE * sens * max(1.0, spread) * (num / den)))))
            new = max(1, min(99, int(round(old + BLEND * (target - old)))))
            if abs(new - old) >= MIN_CHANGE and new != old:
                changes[a] = (old, new)
        if not changes:
            out.append(('high', '', [], p['overall']))
            continue
        try:
            new_overall = players.overall_after(world, p['w'], {a: n for a, (_o, n) in changes.items()})
        except (KeyError, ValueError, TypeError):
            out.append(('skipped', 'the overall could not be worked out from these attributes', [], None))
            continue
        attrs = [{'key': a, 'label': LABELS.get(a, a), 'old': o, 'new': n} for a, (o, n) in changes.items()]
        out.append(('high', '', attrs, new_overall))
    return out
