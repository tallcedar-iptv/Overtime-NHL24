"""Attribute-based rating refresh: an approximate model built from NHL numbers, not EA's formula.

The model, in short
-------------------
A player's rating comes first from what he does per minute on the ice, not from how many points he has in a game:
points, goals, assists, shots and power-play goals per 60 minutes played. Rate stats compare a 13-minute third-liner
with a 20-minute first-liner. Playing time is used too (coaches' trust), and so is age: a young player on a rising
rate is rated above his raw pace. Then the attributes are set so that the card supports that rating, the way the game's
overall is worked out from them (`ovr_calc`).

1. **Seasons.** Up to three NHL seasons (the current one and the two before it), weighted toward the current one
   (`SEASON_WEIGHTS`: 0.5, 0.3, 0.2). A season counts with `MIN_GP`: 20 games for skaters, 10 for goalies. No season
   with that many games and the player is skipped.
2. **Numbers.** Per 60 minutes of ice time: points, goals, assists, shots, power-play goals; plus ice time per game,
   plus/minus per game, face-off %; from NHL Edge: top skating speed, 20+ mph bursts per 60, top and average shot
   speed, defensive-zone share. Goalies: save percentage (shrunk to 0.905 over 150 shots), goals against per 60, shots
   against per 60, starts and win share.
3. **Small samples.** Each rate is shrunk toward the position group's average by minutes played (`SHRINK_MINUTES`,
   450): a player with 300 minutes of 3 points per 60 is pulled well toward the league rate; a regular with 1000+
   minutes barely. (Goal save percentage is shrunk by shots.) So a hot streak in a handful of games cannot make a
   superstar, nor a cold one a bust.
4. **Standardising.** Every number becomes a z-score inside its position group (forwards, defencemen, goalies), so a
   defenceman's scoring is not compared with a forward's. A group with fewer than `MIN_GROUP_PEERS` (10) players
   holding enough data is skipped whole.
5. **Target overall.**
   - Forwards: 81.3 + 2.4 x pts/60 + 3.0 x ice time + 0.8 x PP goals/60 + 0.3 x plus/minus, each as its z-score,
     plus the age adjustment.
   - Defencemen: 80.0 + 2.5 x pts/60 + 2.5 x ice time + 0.8 x PP goals/60 + 0.3 x plus/minus + 0.5 x defensive-zone
     share, plus the age adjustment.
   - Goalies: 83.0 + 4.5 x save % + 1.0 x starts + 0.8 x win share + 0.6 x goals against/60 (saves are better) + the age adjustment,
     then pulled toward 80 for fewer games than a full season (`FULL_GP`). Save percentage alone cannot tell a good
     goalie from a busy one (no shot-quality or team-defence numbers here), so the stored rating keeps most of the
     weight: the numbers only nudge a goalie by `GOALIE_TRUST` (30% of the gap) and at most `GOALIE_MAX_MOVE` (4)
     points either way. An ordinary starter stays where he is; a genuinely poor or fine run moves him a little.
   - Age adjustment (`AGE_TABLE`): young players get a few points (about +4 at 21-22, +3 at 24, falling to 0 at
     27-28, then a little less for players past 30). A 22-year-old scoring at an ordinary third-line rate per 60 is
     rated on his trajectory, not just his totals.
   - z-scores are capped at 2.5; anything above is compressed (`_soft`) so the top of the league stays near 98-99.
6. **Attributes.** Each attribute gets two parts:
   - a metric-driven profile (`F_ATTRS`, `D_ATTRS` for skaters by position; `G_ATTRS` for goalies): the same z-scores
     weighted per attribute, scaled by `PROFILE` (2.5 points per z, capped at 10). A sniper's wrist shot accuracy
     rises with his goals and shooting percentage; a defenceman's defensive awareness with defensive usage and
     plus/minus; a goalie's angles and rebound control with his save percentage and workload. Playing type (`SENS`)
     says how much a Sniper, Playmaker, Two-way forward, Power forward, Grinder, Enforcer, Offensive / Defensive /
     Two-way / Enforcer defenceman answers to each attribute group;
   - a uniform shift, the same for all of the player's attributes scaled by the player's **importance** for his
     position and playing type (`_importance`), solved so that `ovr_calc`'s fitted formula makes the new attributes
     worth the target overall. A playmaker's passing and puck skills carry most of the rise; his body checking carries
     little. Goalies' own attributes carry theirs.
   An attribute is written only when it would move by at least `MIN_CHANGE` (2) points; values stay in 1-99. The stored
   overall then moves by what those same attributes are worth in `ovr_calc` (`players.overall_after`), as when the
   attributes are edited on a player's card. It is never set on its own. Playing type, role, position, potential and
   X-Factors are left untouched.

Confidence:
  high     two or more seasons of enough games, a full season's games over them (82 skaters, 40 goalies), and for
           skaters NHL Edge numbers. His attributes may change.
  low      has at least one season of enough games, but not all of the above (fewer games, one season, or no Edge
           numbers). Computed the same way; also applied when ticked, but shown as low confidence in the preview.
  skipped  no season with enough games, no type or ratings in this roster, or the roster is not the format this
           reads (`_format_ok`). Nothing is written for him.

Nothing here knows EA's own ratings formula: this is a guess from numbers, and is labelled so in the app.
"""
import statistics

from . import players
from .vendor.rostertool import ovr_calc
from .world import CODES, GOALIE, SKATER

SEASON_WEIGHTS = (0.5, 0.3, 0.2)       # the current season first, then each season before it
MIN_GP = {'F': 20, 'D': 20, 'G': 10}
FULL_GP = {'F': 82, 'D': 82, 'G': 40}
MIN_GROUP_PEERS = 10
MIN_CHANGE = 2
SHRINK_MINUTES = 450.0                 # minutes a per-60 rate is shrunk toward the group mean by
K_SV = 150.0                           # shots a save percentage is shrunk toward 0.905 with
LEAGUE_SV = 0.905
Z_CAP = 2.5
PROFILE = 2.5                          # points of attribute per z in the metric-driven profile
MAX_PROFILE = 10.0
AGE_TABLE = ((21, 3.6), (22, 4.2), (23, 3.6), (24, 3.0), (25, 2.2), (26, 1.2), (28, 0.0), (29, -0.2),
             (30, -0.4), (31, -0.6), (32, -0.8), (33, -1.4), (34, -2.0), (35, -2.6), (99, -3.5))
F_TARGET = (81.3, 2.4, 3.0, 0.8, 0.3)              # base, pts/60, ice time, PP goals/60, plus-minus
D_TARGET = (80.0, 2.5, 2.5, 0.8, 0.3, 0.5)         # base, pts/60, ice time, PP goals/60, plus-minus, d-zone share
G_TARGET = (83.0, 4.5, 1.0, 0.8, 0.6)              # base, save %, starts, win share, goals against/60
GOALIE_TRUST = 0.3                     # how far a goalie's numbers may pull him from his stored rating
GOALIE_MAX_MOVE = 4                    # at most this many points either way

# attribute -> {'metric': weight}: which numbers drive each attribute's profile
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
G_ATTRS = {
    'angles': {'svpct': .60, 'gaa': .40},
    'reboundControl': {'svpct': .50, 'sapg': .50},
    'vision': {'svpct': .50, 'gaa': .30, 'starts': .20},
    'shotRecover': {'sapg': .40, 'svpct': .40, 'starts': .20},
    'poise': {'svpct': .40, 'winpct': .30, 'gaa': .30},
}
NEGATE = {'gaa'}                        # a lower number is better

# how strongly a playing type's attribute group carries the shift: the type's style
GROUPS = {
    'wristshotAccuracy': 'shoot', 'wristshotPower': 'shoot', 'slapshotAccuracy': 'shoot', 'slapshotPower': 'shoot',
    'deking': 'hands', 'handeye': 'hands', 'puckControl': 'hands', 'passing': 'hands',
    'speed': 'skate', 'acceleration': 'skate', 'agility': 'skate', 'balance': 'skate', 'endurance': 'skate',
    'offensiveAwareness': 'off', 'poise': 'mind', 'discipline': 'mind',
    'defensiveAwareness': 'def', 'stickChecking': 'def', 'shotBlocking': 'def', 'faceoffs': 'face',
    'bodyChecking': 'phys', 'strength': 'phys', 'aggression': 'phys', 'fightingSkill': 'phys', 'durability': 'phys',
}
SENS = {
    'SNP': {'shoot': 1.1, 'hands': .7, 'skate': .9, 'off': 1.0, 'def': .5, 'phys': .4, 'face': .6, 'mind': .8},
    'PLY': {'shoot': .7, 'hands': 1.1, 'skate': .9, 'off': 1.1, 'def': .5, 'phys': .4, 'face': .6, 'mind': .9},
    'PWF': {'shoot': .9, 'hands': .8, 'skate': .7, 'off': 1.0, 'def': .6, 'phys': 1.1, 'face': .7, 'mind': .8},
    'GRN': {'shoot': .5, 'hands': .6, 'skate': .8, 'off': .5, 'def': 1.0, 'phys': 1.0, 'face': .6, 'mind': .7},
    'TWF': {'shoot': .9, 'hands': .9, 'skate': .9, 'off': .9, 'def': 1.0, 'phys': .7, 'face': .7, 'mind': .9},
    'ENF': {'shoot': .4, 'hands': .5, 'skate': .6, 'off': .4, 'def': .8, 'phys': 1.2, 'face': .5, 'mind': .5},
    'OFD': {'shoot': 1.1, 'hands': 1.1, 'skate': 1.0, 'off': 1.1, 'def': .8, 'phys': .5, 'face': .5, 'mind': .9},
    'DFD': {'shoot': .5, 'hands': .7, 'skate': .8, 'off': .6, 'def': 1.2, 'phys': .9, 'face': .5, 'mind': .8},
    'TWD': {'shoot': .8, 'hands': .9, 'skate': .9, 'off': .8, 'def': 1.1, 'phys': .7, 'face': .5, 'mind': .9},
    'END': {'shoot': .4, 'hands': .5, 'skate': .6, 'off': .4, 'def': .9, 'phys': 1.2, 'face': .5, 'mind': .5},
}
GOALIE_IMP = {'angles': 1.0, 'reboundControl': 1.0, 'vision': 1.0, 'shotRecover': 1.0, 'poise': 1.0,
              'aggressiveness': .7, 'breakaway': .8, 'fiveHole': .9, 'glovesideHigh': .9, 'glovesideLow': .9,
              'sticksideHigh': .9, 'sticksideLow': .9, 'speed': .6, 'agility': .6, 'endurance': .5,
              'durability': .5, 'passing': .5, 'pokeCheck': .5, 'puckplayingFrequency': .5}

TYPES = {code: name for code, name in players.TYPES.values()}
GOALIE_TYPES = {code: name for code, name in players.GOALIE_TYPES.values()}
TYPE_OF = {i: code for i, (code, _name) in players.TYPES.items()}
LABELS = {key: label for _title, names in (*players.SKATER_CARD, *players.GOALIE_CARD) for key, label in names}


def _soft(z, cap=Z_CAP, k=0.6):
    """Cap a z-score, letting the very top compress instead of stopping dead."""
    if z <= cap:
        return z if z >= -cap else -cap
    return cap + (z - cap) * k


def _age_bonus(age, goalie):
    v = next((b for limit, b in AGE_TABLE if age <= limit), AGE_TABLE[-1][1])
    return v * (0.6 if goalie else 1.0)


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


def _f(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0


def _wstats(rows, seasons, ok, weights, edge, gp_now):
    """The weighted numbers of one player from the seasons that count."""
    R = {i: (rows.get(seasons[i]) or {}) for i in ok}
    W = {i: weights[i] for i in ok}

    def tot(field):
        return sum(W[i] * _f(R[i].get(field)) for i in W)

    gp = sum(W[i] * _f(R[i].get('gamesPlayed')) for i in W)
    mins = sum(W[i] * _f(R[i].get('gamesPlayed')) * _f(R[i].get('avgTimeOnIcePerGame')) / 60.0 for i in W)

    def per60(field):
        return tot(field) * 60.0 / mins if mins > 0 else 0.0

    def per_gp(field):
        return sum(W[i] * (_f(R[i].get(field)) / _f(R[i].get('gamesPlayed')) if _f(R[i].get('gamesPlayed')) else 0.0)
                   for i in W)

    fo = sum(W[i] * _f(R[i].get('faceoffWinPctg')) * _f(R[i].get('gamesPlayed')) for i in W)
    fog = sum(W[i] * _f(R[i].get('gamesPlayed')) for i in W)
    goals, shots = tot('goals'), tot('shots')
    m = {'gp': gp, 'mins': mins,
         'p60': per60('points'), 'g60': per60('goals'), 'a60': per60('assists'), 'sh60': per60('shots'),
         'pp60': per60('powerPlayGoals'),
         'ppg': per_gp('points'), 'gpg': per_gp('goals'), 'apg': per_gp('assists'), 'spg': per_gp('shots'),
         'ppgp': per_gp('powerPlayGoals'), 'pimg': per_gp('penaltyMinutes'), 'plusp': per_gp('plusMinus'),
         'toi': (mins / gp) if gp > 0 else 0.0,
         'shpct': (goals + 0.09 * 100.0) / (shots + 100.0),
         'fopct': (fo / fog) if fog > 0 else None}
    if edge:
        m['speed'] = edge.get('speed')
        m['shot'] = edge.get('shot')
        m['avgshot'] = edge.get('avgshot')
        m['bursts'] = (edge.get('bursts') * 60.0 / mins) if mins > 0 else None
        m['dzone'] = edge.get('dzone')
    return m


def _goalie_stats(rows, seasons, ok, weights):
    R = {i: (rows.get(seasons[i]) or {}) for i in ok}
    W = {i: weights[i] for i in ok}

    def tot(field):
        return sum(W[i] * _f(R[i].get(field)) for i in W)

    gp = tot('gamesPlayed')
    sa, sv, ga = tot('shotsAgainst'), tot('saves'), tot('goalsAgainst')
    toi_min = tot('timeOnIce') / 60.0
    if gp <= 0:
        return None
    m = {'gp': gp, 'starts': tot('gamesStarted'), 'winpct': tot('wins') / gp,
         'sapg': (sa / gp) if gp else 0.0}
    if sa > 0:
        m['svpct'] = (sv + LEAGUE_SV * K_SV) / (sa + K_SV)
    if toi_min > 0:
        m['gaa'] = ga * 60.0 / toi_min
        m['sap60'] = sa * 60.0 / toi_min
    return m


def _group_stats(records, keys):
    """{group: {metric: (mean, spread)}} over the records that have the metric."""
    out = {}
    for grp in ('F', 'D', 'G'):
        members = [r for r in records if r['group'] == grp]
        out[grp] = {}
        for k in keys:
            vals = [r['m'][k] for r in members if isinstance(r['m'].get(k), (int, float))]
            if len(vals) >= MIN_GROUP_PEERS and statistics.pstdev(vals) > 1e-9:
                out[grp][k] = (statistics.mean(vals), statistics.pstdev(vals))
    return out


def _z(rec, stats, key, neg=False, cap=Z_CAP):
    v = rec['m'].get(key)
    if not isinstance(v, (int, float)) or key not in stats:
        return 0.0
    mu, spread = stats[key]
    z = max(-cap, min(cap, (v - mu) / spread))
    return -z if neg else z


def _shrink(records, stats):
    """Pull per-60 rates and save % toward their group's mean by sample size (minutes or shots)."""
    for rec in records:
        s = stats[rec['group']]
        m = rec['m']
        mins = _f(m.get('mins'))
        for k in ('p60', 'g60', 'a60', 'sh60', 'pp60'):
            if k in s:
                mu = s[k][0]
                m[k] = mu + (m[k] - mu) * (mins / (mins + SHRINK_MINUTES)) if mins > 0 else mu


def _target(rec, stats):
    """(raw target overall, confidence, reason) of one record from its numbers."""
    grp, s, m = rec['group'], stats[rec['group']], rec['m']
    age = _age_bonus(rec['age'], grp == 'G')
    if grp == 'F':
        base, p60, toi, pp, plus = F_TARGET
        v = base + p60 * _soft(_z(rec, s, 'p60', cap=4.5)) + toi * _z(rec, s, 'toi') + pp * _z(rec, s, 'pp60') \
            + plus * _z(rec, s, 'plusp') + age
    elif grp == 'D':
        base, p60, toi, pp, plus, dz = D_TARGET
        v = base + p60 * _soft(_z(rec, s, 'p60', cap=4.5)) + toi * _z(rec, s, 'toi') + pp * _z(rec, s, 'pp60') \
            + plus * _z(rec, s, 'plusp') + dz * _z(rec, s, 'dzone') + age
    else:
        base, sv, starts, win, gaa = G_TARGET
        v = base + sv * _soft(_z(rec, s, 'svpct', cap=3.5), 2.0) + starts * _z(rec, s, 'starts') + win * _z(rec, s, 'winpct') \
            + gaa * _z(rec, s, 'gaa', neg=True) + age
        rel = max(0.45, min(1.0, rec['gp'] / float(FULL_GP['G'])))
        v = base + (v - base) * rel
        # A save percentage cannot tell a good goalie from a busy one: there are no shot-quality numbers here (high-
        # danger chances, the defence in front of him). So the stored rating keeps most of the weight and the numbers
        # only nudge a goalie, at most GOALIE_MAX_MOVE points.
        v = rec['overall'] + GOALIE_TRUST * (v - rec['overall'])
        v = max(rec['overall'] - GOALIE_MAX_MOVE, min(rec['overall'] + GOALIE_MAX_MOVE, v))
    return v


def _importance(rec, old):
    """{attribute: importance} for the uniform shift: how much of the rating each attribute carries for this kind
    of player."""
    if rec['group'] == 'G':
        return {k: GOALIE_IMP.get(k, 0.5) for k in old}
    sens = SENS.get(rec['type_code'], SENS['TWF'])
    imp = {k: sens.get(GROUPS.get(k, 'mind'), 0.7) for k in old}
    if rec['position'] != 'C':
        imp['faceoffs'] = 0.0
    if rec['type_code'] not in ('ENF', 'PWF', 'GRN'):
        imp['aggression'] = 0.0
    return imp


def _profile(rec, stats):
    """{attribute: points}: the metric-driven part of each attribute's change."""
    goalie = rec['group'] == 'G'
    weights_of = G_ATTRS if goalie else (D_ATTRS if rec['position'] in ('LD', 'RD') else F_ATTRS)
    type_code = rec.get('type_code')
    out = {}
    for a, weights in weights_of.items():
        if not goalie:
            if a == 'aggression' and type_code not in ('ENF', 'PWF', 'GRN'):
                continue
            if a == 'faceoffs' and rec['position'] != 'C':
                continue
            if not SENS.get(type_code, SENS['TWF']).get(GROUPS.get(a, ''), 0.0):
                continue
        num = den = 0.0
        for mk, weight in weights.items():
            if mk in stats and isinstance(rec['m'].get(mk), (int, float)):
                num += weight * _z(rec, stats, mk, neg=(mk in NEGATE))
                den += abs(weight)
        if den:
            out[a] = max(-MAX_PROFILE, min(MAX_PROFILE, PROFILE * (num / den)))
    return out


def _attributes(world, rec, stats, target):
    """({attribute: new value}, new overall) for one player: the profile, then the uniform shift that makes the
    attributes worth the target overall in ovr_calc's fitted formula."""
    w = rec['w']
    goalie = rec['group'] == 'G'
    group = 'G' if goalie else 'S'
    tags = players.tags(group)
    old = {k: world.rating(w, t) for k, t in tags.items()}
    pos = rec['position']
    try:
        weights = ovr_calc.WEIGHTS[pos][1]
    except KeyError:
        return {}, rec['overall']
    imp = _importance(rec, old)
    prof = _profile(rec, stats.get(rec['group'], {}))
    base = {k: old[k] + prof.get(k, 0.0) for k in old}

    def value(k, x):
        return max(1, min(99, base[k] + x * imp.get(k, 0.0)))

    def derived(x):
        return ovr_calc.derive_raw(pos, {k: max(1, min(99, int(round(value(k, x))))) for k in old})

    d_old = ovr_calc.derive_raw(pos, old)
    want = target + (d_old - rec['overall'])
    x = 0.0
    for _ in range(12):
        diff = want - derived(x)
        if abs(diff) < 0.03:
            break
        slope = 0.0
        for k, wt in weights.items():
            v = value(k, x)
            if (diff > 0 and v < 99) or (diff < 0 and v > 1):
                slope += wt * imp.get(k, 0.0)
        if slope <= 1e-6:
            break
        x += diff / slope
    final = {k: max(1, min(99, int(round(value(k, x))))) for k in old}
    changes = {k: n for k, n in final.items() if n != old[k] and abs(n - old[k]) >= MIN_CHANGE}
    if not changes:
        return {}, rec['overall']
    try:
        new_overall = players.overall_after(world, w, changes)
    except (KeyError, ValueError, TypeError):
        return {}, rec['overall']
    return changes, new_overall


def _result(rec, confidence, reason='', attrs=None, new_overall=None):
    d = {'id': rec['w'], 'name': rec['name'], 'team': rec.get('team', ''), 'team_name': rec.get('team_name', ''),
         'position': rec['position'], 'type': rec.get('type_name', ''), 'bucket': rec.get('bucket', ''),
         'overall': rec['overall'], 'new_overall': rec['overall'] if new_overall is None else new_overall,
         'confidence': confidence, 'reason': reason, 'attrs': attrs or []}
    return d


def plan(world, placed, data):
    """Every matched NHL player (placed: {player id: (real player, team number)}) with what the model makes of him:
    old and new overall, the attributes it would change, and a confidence flag. Does not write anything."""
    data = data or {}
    seasons = [int(s) for s in (data.get('seasons') or [])]
    stats_by_id, edge = data.get('players') or {}, data.get('edge') or {}
    failed = not _format_ok(world)
    results, records = [], []
    for w, (p, number) in placed.items():
        if w not in world.rated:
            continue
        pos = world.position(w)
        group = 'G' if pos == 'G' else 'D' if pos in ('LD', 'RD') else 'F'
        code = world.rating(w, 'QgFs')
        type_code = None if group == 'G' else TYPE_OF.get(code)
        type_name = (GOALIE_TYPES.get(code, '') or 'Goalie') if group == 'G' else TYPES.get(type_code or '', '')
        bucket = 'G' if group == 'G' else (f'{"D" if group == "D" else pos}-{type_code}' if type_code else '')
        rec = {'w': w, 'name': world.name(w), 'position': pos, 'group': group, 'type_code': type_code,
               'type_name': type_name, 'team': CODES.get(number, '') if number else '',
               'team_name': world.team_name(number) if number else '', 'bucket': bucket,
               'overall': world.overall(w), 'age': players.age(players.birth(world, w))}
        result = _result(rec, 'skipped', 'this roster is not the format the rating refresh reads'
                         if failed else 'not on an NHL list today')
        results.append((rec, result))
        if failed:
            continue
        if p is None or 'nhl' not in p:
            continue
        rows = stats_by_id.get(str(p['nhl'])) or {}
        if not seasons:
            result['reason'] = 'no NHL season numbers'
            continue
        if group == 'G':
            need = MIN_GP['G']
        else:
            if not type_code:
                result['reason'] = 'no playing type in this roster'
                continue
            need = MIN_GP[group]
        ok = [i for i, s in enumerate(seasons) if (rows.get(s) or {}).get('gamesPlayed', 0) >= need]
        if not ok:
            result['reason'] = f'fewer than {need} NHL games in a season'
            continue
        weights = {i: SEASON_WEIGHTS[i] for i in ok}
        total = sum(weights.values()) or 1.0
        weights = {i: v / total for i, v in weights.items()}
        gp_now = _f((rows.get(seasons[0]) or {}).get('gamesPlayed'))
        e = edge.get(str(p['nhl'])) if group != 'G' else None
        if group == 'G':
            m = _goalie_stats(rows, seasons, ok, weights)
        else:
            m = _wstats(rows, seasons, ok, weights, e, gp_now)
        if not m or (group == 'G' and 'svpct' not in m):
            result['reason'] = 'no usable NHL numbers'
            continue
        rec['m'] = m
        rec['gp'] = sum(_f((rows.get(seasons[i]) or {}).get('gamesPlayed')) for i in ok)
        rec['nseasons'] = len(ok)
        rec['has_edge'] = bool(group == 'G' or (e and m.get('speed') is not None))
        rec['result'] = result
        records.append(rec)
    keys = ('p60', 'g60', 'a60', 'sh60', 'pp60', 'toi', 'ppgp', 'plusp', 'pimg', 'gpg', 'apg', 'spg', 'shpct', 'fopct',
            'dzone', 'speed', 'shot', 'avgshot', 'bursts', 'svpct', 'gaa', 'sapg', 'starts', 'winpct')
    stats = _group_stats(records, keys)           # means for the shrinkage
    _shrink(records, stats)
    stats = _group_stats(records, keys)           # after shrinkage
    counts = {g: sum(1 for r in records if r['group'] == g) for g in ('F', 'D', 'G')}
    kept = []
    for rec in records:
        r = rec['result']
        if counts[rec['group']] < MIN_GROUP_PEERS:
            r['confidence'] = 'skipped'
            r['reason'] = f'fewer than {MIN_GROUP_PEERS} comparable players in his position group'
            continue
        kept.append(rec)
    for rec in kept:
        r = rec['result']
        target = max(40, min(99, int(round(_target(rec, stats)))))
        high = rec['nseasons'] >= 2 and rec['gp'] >= FULL_GP[rec['group']] and rec['has_edge']
        conf = 'high' if high else 'low'
        bits = []
        if not high:
            if rec['nseasons'] < 2:
                bits.append('one season of enough games')
            if rec['gp'] < FULL_GP[rec['group']]:
                bits.append(f"only {rec['gp']:.0f} games in the seasons used (under {FULL_GP[rec['group']]})")
            if not rec['has_edge']:
                bits.append('no NHL Edge numbers')
        reason = '; '.join(bits)
        changes, new_overall = _attributes(world, rec, stats, target)
        if changes:
            tags = players.tags('G' if rec['group'] == 'G' else 'S')
            attrs = [{'key': k, 'label': LABELS.get(k, k), 'old': world.rating(rec['w'], tags[k]), 'new': n}
                     for k, n in changes.items()]
            r.update(confidence=conf, reason=reason, attrs=attrs, new_overall=new_overall)
        else:
            r.update(confidence=conf, reason=(reason + '; ' if reason else '') + 'no change: his numbers match his rating',
                     attrs=[], new_overall=rec['overall'])
    return [r for _rec, r in results]
