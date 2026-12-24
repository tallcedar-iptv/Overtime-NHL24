"""Attribute-based rating refresh: an approximate model built from NHL numbers, not EA's formula.

LEGACY: the app does not use this module (only its own test does) and it still uses `ovr_calc`, not `overall.py`, so
its overalls are not what Franchise shows. Do not build on it.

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
     share, plus the age adjustment. A defenceman's defensive value (positioning, blocks, matchups) is not in these
     numbers, so his stored rating keeps a large share of the weight (`D_TRUST_AGE`: 85% model at 23 and under, 50%
     at 24-28, 35% at 29 and over), a rise is capped at `D_CAP_AGE` (15 points young, 10 after) and a fall at
     `D_DROP_AGE` (4 points young, 3 at 24-28, 2 at 29 and over) from where he was. A big offensive season lifts him
     without turning him into the league's best; a bad one cannot bury a good defensive defenceman.
   - Goalies: 83.0 + 4.5 x save % + 1.0 x starts + 0.8 x win share + 0.6 x goals against/60 (saves are better) + the
     goalie age curve (`GOALIE_AGE_TABLE`, steep from 33 on: an old goalie is fading), then pulled toward 80 for fewer
     games than a full season (`FULL_GP`). Save percentage alone cannot tell a good goalie from a busy one (no
     shot-quality or team-defence numbers here), so the stored rating keeps most of the weight: the numbers only
     nudge a goalie by `GOALIE_TRUST` (30% of the gap) and at most `GOALIE_MAX_MOVE` (4) points either way, plus the
     age curve's pull (Vasilevskiy stays near the top, a 38-year-old who is slipping drops further).
   - Age adjustment (`AGE_TABLE`): young players get a few points (about +4 at 21-22, +3 at 24, falling to 0 at
     27-28, then a little less for players past 30). A 22-year-old scoring at an ordinary third-line rate per 60 is
     rated on his trajectory, not just his totals.
   - z-scores are capped at 2.5; anything above is compressed (`_soft`) so the top of the league stays near 98-99.
   - **Floor.** Nobody on an NHL club roster is rated under `FLOOR` (75): a target below it is lifted to 75. A player
     the numbers could not rate (too few NHL games, no type, no numbers, too few peers) but who is on an NHL roster is
     lifted to 75 as well, by the same attribute shift, marked low confidence with that reason: the roster floor is
     not a guess from numbers. A roster of another format (`_format_ok` False) is still left alone.
6. **Attributes.** The target overall is reached by moving the player's attributes together along **shares** that
   depend only on numbers, position and playing type, never on his current attributes (so running the refresh again
   on a roster it already refreshed asks for no change). Each attribute's share is its **importance** for the
   position and playing type (`_importance`: a Sniper's shooting and a Playmaker's hands carry more; body checking,
   fighting and so on carry little or nothing; goalies' own attributes carry theirs) tilted by the stat z-scores
   (`_weights_for`, `PROFILE_MIX` x the weighted z-score of the numbers that speak to the attribute, by group: a big
   shooter's wrist shot accuracy gets a little more of the change). One shift scales all shares, solved so that
   `ovr_calc`'s fitted formula makes the new attributes worth the target overall; attributes that would move less
   than `MIN_CHANGE` (2) are dropped and the shift solved again on the rest, so the saved attributes are worth the
   target. Values stay in 1-99. The stored overall then moves by what those same attributes are worth in `ovr_calc`
   (`players.overall_after`), as when the attributes are edited on a player's card. It is never set on its own.
   Playing type, role, position, potential and X-Factors are left untouched.
   Defencemen and goalies are anchored to their **stored rating before the first refresh** (`data['bases']`, kept by
   the app per roster slot and player): so a second Check finds them already at their target and asks for no change.
   If the stored rating no longer equals what the refresh wrote (edited by hand, a backup restored), the current
   rating is the base again.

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
PROFILE_MIX = 0.35                     # how far a metric z tilts its attribute's share of the change (0: none)
AGE_TABLE = ((21, 3.6), (22, 4.2), (23, 3.6), (24, 3.0), (25, 2.2), (26, 1.2), (28, 0.0), (29, -0.2),
             (30, -0.4), (31, -0.6), (32, -0.8), (33, -1.4), (34, -2.0), (35, -2.6), (99, -3.5))
# goalies: their own curve, declining from 33 and steep after 35 (not the skater curve scaled down)
GOALIE_AGE_TABLE = ((21, 2.0), (22, 2.4), (23, 2.0), (24, 1.6), (25, 1.0), (26, 0.4), (28, 0.0), (29, -0.4),
                    (30, -0.8), (31, -1.2), (32, -1.8), (33, -2.4), (34, -3.2), (35, -4.0), (36, -4.8),
                    (37, -5.6), (38, -6.4), (39, -7.2), (99, -7.2))
FLOOR = 75                             # nobody on an NHL club roster is rated below this
D_TRUST_AGE = ((23, 0.85), (28, 0.50), (99, 0.35))   # how far the model may pull a defenceman from his stored rating
D_CAP_AGE = ((23, 15), (28, 10), (99, 10))            # the most a refresh may lift him
D_DROP_AGE = ((23, 4), (28, 3), (99, 2))              # the most it may drop him (defensive play is not in these numbers)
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
    if goalie:
        return next(b for limit, b in GOALIE_AGE_TABLE if age <= limit)
    return next((b for limit, b in AGE_TABLE if age <= limit), AGE_TABLE[-1][1])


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
        model = base + p60 * _soft(_z(rec, s, 'p60', cap=4.5)) + toi * _z(rec, s, 'toi') + pp * _z(rec, s, 'pp60') \
            + plus * _z(rec, s, 'plusp') + dz * _z(rec, s, 'dzone') + age
        old = rec['prior']
        trust = next(t for limit, t in D_TRUST_AGE if rec['age'] <= limit)
        rise = next(c for limit, c in D_CAP_AGE if rec['age'] <= limit)
        drop = next(c for limit, c in D_DROP_AGE if rec['age'] <= limit)
        v = old + trust * (model - old)
        v = max(old - drop, min(old + rise, v))
    else:
        base, sv, starts, win, gaa = G_TARGET
        v = base + sv * _soft(_z(rec, s, 'svpct', cap=3.5), 2.0) + starts * _z(rec, s, 'starts') + win * _z(rec, s, 'winpct') \
            + gaa * _z(rec, s, 'gaa', neg=True) + age
        rel = max(0.45, min(1.0, rec['gp'] / float(FULL_GP['G'])))
        v = base + (v - base) * rel
        # A save percentage cannot tell a good goalie from a busy one: there are no shot-quality numbers here (high-
        # danger chances, the defence in front of him). So the stored rating keeps most of the weight and the numbers
        # only nudge a goalie, at most GOALIE_MAX_MOVE points, from the rating he had before the first refresh.
        prior = rec['prior']
        v = prior + GOALIE_TRUST * (v - prior)
        v = max(prior - GOALIE_MAX_MOVE, min(prior + GOALIE_MAX_MOVE, v))
    return max(v, float(FLOOR))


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


def _weights_for(rec, stats, old):
    """{attribute: share} of the change: importance by position and playing type, tilted by the attribute's stat
    z-score (`PROFILE_MIX`). Depends only on numbers and type, never on the current rating, so the result is stable:
    running the refresh again on a refreshed roster asks for no change."""
    imp = _importance(rec, old)
    goalie = rec['group'] == 'G'
    weights_of = G_ATTRS if goalie else (D_ATTRS if rec['position'] in ('LD', 'RD') else F_ATTRS)
    s = stats.get(rec['group'], {})
    out = {}
    for k in old:
        base = imp.get(k, 0.0)
        if base <= 0:
            out[k] = 0.0
            continue
        z = 0.0
        w = weights_of.get(k)
        if w:
            num = den = 0.0
            for mk, weight in w.items():
                if mk in s and isinstance(rec['m'].get(mk), (int, float)):
                    num += weight * _z(rec, s, mk, neg=(mk in NEGATE))
                    den += abs(weight)
            if den:
                z = max(-2.0, min(2.0, num / den))
        out[k] = base * (1.0 + PROFILE_MIX * z)
    return out


def _attributes(world, rec, stats, target):
    """({attribute: new value}, new overall) for one player: each attribute moves by its share (`_weights_for`) times
    one shift, solved so that `ovr_calc`'s fitted formula makes the attributes worth the target overall. Attributes
    whose move would stay under `MIN_CHANGE` are dropped and the shift solved again on the rest, so the overall the
    saved attributes are actually worth lands on the target (a second run over the same roster asks for no change)."""
    w = rec['w']
    goalie = rec['group'] == 'G'
    tags = players.tags('G' if goalie else 'S')
    old = {k: world.rating(w, t) for k, t in tags.items()}
    pos = rec['position']
    try:
        weights = ovr_calc.WEIGHTS[pos][1]
    except KeyError:
        return {}, rec['overall']
    share = _weights_for(rec, stats, old)
    active = {k for k in old if share.get(k, 0.0) > 0}

    def value(k, x):
        return max(1, min(99, int(round(old[k] + x * share.get(k, 0.0)))))

    def derived(x, keys):
        return ovr_calc.derive_raw(pos, {k: (value(k, x) if k in keys else old[k]) for k in old})

    d_old = ovr_calc.derive_raw(pos, old)
    want = target + (d_old - rec['overall'])
    x = 0.0
    for _outer in range(8):
        best_x, best = x, abs(want - derived(x, active))
        for _ in range(30):
            diff = want - derived(x, active)
            if abs(diff) < 0.02:
                break
            slope = 0.0
            for k in active:
                wt = weights.get(k, 0.0)
                v = old[k] + x * share.get(k, 0.0)
                if (diff > 0 and v < 99) or (diff < 0 and v > 1):
                    slope += wt * share.get(k, 0.0)
            if slope <= 1e-6:
                break
            x += diff / slope
            d = abs(want - derived(x, active))
            if d < best:
                best, best_x = d, x
            if d < 0.02:
                break
        x = best_x
        if best > 0.08:                        # rounded attributes can land between two values: scan nearby shifts
            for step in range(-20, 21):
                cand = best_x + step * 0.01
                d = abs(want - derived(cand, active))
                if d < best:
                    best, x = d, cand
        if best > 0.3:
            return {}, rec['overall']          # cannot get near it with these attributes
        keep = {k for k in active if abs(value(k, x) - old[k]) >= MIN_CHANGE}
        if keep == active:
            break
        active = keep
        if not active:
            return {}, rec['overall']
    changes = {k: value(k, x) for k in active if value(k, x) != old[k]}
    if not changes:
        return {}, rec['overall']
    try:
        new_overall = players.legacy_overall_after(world, w, changes)
    except (KeyError, ValueError, TypeError):
        return {}, rec['overall']
    return changes, new_overall


def _with_floor(world, rec, stats, target):
    """_attributes, nudged up until the rounded attributes are worth at least FLOOR (attribute rounding can leave a
    75 target at 74); only ever for a target at or over the floor."""
    changes, new_overall = _attributes(world, rec, stats, target)
    for _ in range(6):
        if changes and new_overall >= FLOOR:
            break
        if not changes:
            if rec['overall'] >= FLOOR:
                break
            target += 1                      # already at the formula's value: nudge it over the floor
        else:
            target += FLOOR - new_overall
        changes, new_overall = _attributes(world, rec, stats, target)
    return changes, new_overall


def _result(rec, confidence, reason='', attrs=None, new_overall=None):
    d = {'id': rec['w'], 'name': rec['name'], 'team': rec.get('team', ''), 'team_name': rec.get('team_name', ''),
         'position': rec['position'], 'type': rec.get('type_name', ''), 'bucket': rec.get('bucket', ''),
         'overall': rec['overall'], 'new_overall': rec['overall'] if new_overall is None else new_overall,
         'confidence': confidence, 'reason': reason, 'attrs': attrs or []}
    return d


def plan(world, placed, data, bases=None):
    """Every matched NHL player (placed: {player id: (real player, team number)}) with what the model makes of him:
    old and new overall, the attributes it would change, and a confidence flag. Does not write anything.
    `bases`: optional {str(player id): [rating before the first refresh, what the refresh wrote]} from the app, so
    defencemen and goalies keep the same anchor across runs and a re-run asks for no change."""
    data = data or {}
    bases = bases or {}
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
        overall = world.overall(w)
        entry = bases.get(str(w))
        prior = overall
        if isinstance(entry, (list, tuple)) and len(entry) == 2 and entry[1] == overall:
            prior = entry[0]                   # still what the refresh wrote: anchor to the rating before it
        rec = {'w': w, 'name': world.name(w), 'position': pos, 'group': group, 'type_code': type_code,
               'type_name': type_name, 'team': CODES.get(number, '') if number else '',
               'team_name': world.team_name(number) if number else '', 'bucket': bucket,
               'overall': overall, 'prior': prior, 'age': players.age(players.birth(world, w))}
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
        target = max(FLOOR, min(99, int(round(_target(rec, stats)))))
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
        changes, new_overall = _with_floor(world, rec, stats, target)
        if changes:
            tags = players.tags('G' if rec['group'] == 'G' else 'S')
            attrs = [{'key': k, 'label': LABELS.get(k, k), 'old': world.rating(rec['w'], tags[k]), 'new': n}
                     for k, n in changes.items()]
            r.update(confidence=conf, reason=reason, attrs=attrs, new_overall=new_overall)
        else:
            r.update(confidence=conf, reason=(reason + '; ' if reason else '') + 'no change: his numbers match his rating',
                     attrs=[], new_overall=rec['overall'])
    # The roster floor: a player on an NHL club roster who was skipped (too few games or numbers, no type, too few
    # peers) but is rated under FLOOR is raised to it by the same attribute shift, so the floor is not a bare overall.
    if not failed:
        for rec, r in results:
            if r['confidence'] != 'skipped' or rec['overall'] >= FLOOR:
                continue
            changes, new_overall = _with_floor(world, rec, {}, FLOOR)
            if not changes:
                continue
            tags = players.tags('G' if rec['group'] == 'G' else 'S')
            attrs = [{'key': k, 'label': LABELS.get(k, k), 'old': world.rating(rec['w'], tags[k]), 'new': n}
                     for k, n in changes.items()]
            old_reason = r['reason']
            r.update(confidence='low', attrs=attrs, new_overall=new_overall,
                     reason=f'below the {FLOOR} roster minimum, raised to {FLOOR}'
                            + (f' ({old_reason})' if old_reason else ''))
    return [r for _rec, r in results]
