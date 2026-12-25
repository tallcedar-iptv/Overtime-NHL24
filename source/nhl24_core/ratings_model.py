"""Ratings model: NHL 24 player ratings worked out from public raw statistics.

What this is: a least-squares model.  For every NHL and AHL player it turns the raw numbers the app already
downloads (MoneyPuck.com season tables, NHL Edge, NHL.com club stats and bios, AHL hockeytech stats) into the six
skater groups (shoot, puck, sense, skate, physical, defense) or the three goalie groups (reflex, control, athletics),
and from those into one overall with the proven formula `floor((sum(weight * group) + 30) / 100)`.  It applies to every
player the sources cover, including players no other rating list has ever rated.

Where the numbers come from: the coefficients in `ratings_constants.py` come from one offline fit (the tools in
`tools/fit_ratings_model.py`) of those public statistics against a published Centre Ice rating list that was used
only on the developer's computer.  Only the fitted aggregate constants are in this repository: no player data, no
rating list, no Centre Ice code or packages, and the app never reads or needs a rating list.  The idea of rating
players from raw statistics this way is Centre Ice's (see NOTICE.md: "the Centre Ice rating model ideas"); this code
is an independent reimplementation.  It is an approximation, not an exact reproduction.

Pure standard library, no I/O, no network, no clock (the caller passes the date).  Same input, same output.
"""
import datetime
import math
from dataclasses import dataclass, field

from . import ratings_constants as K

SKATER_GROUPS = ('shoot', 'puck', 'sense', 'skate', 'physical', 'defense')
GOALIE_GROUPS = ('reflex', 'control', 'athletics')
WEIGHTS = {
    'F': {'shoot': 16, 'puck': 16, 'sense': 16, 'skate': 20, 'physical': 10, 'defense': 22},
    'D': {'shoot': 9, 'puck': 11, 'sense': 10, 'skate': 11, 'physical': 9, 'defense': 50},
    'G': {'reflex': 60, 'control': 20, 'athletics': 20},
}
OFFSET = 30
ROLE_OF_POS = {'C': 'F', 'LW': 'F', 'RW': 'F', 'L': 'F', 'R': 'F', 'LD': 'D', 'RD': 'D', 'D': 'D', 'G': 'G'}

# the rates kept per season (per hour of ice time), in the order the constants list them
MP_RATES = ('g', 'xg', 'a1', 'a2', 'sog', 'hits', 'blk', 'tk', 'gv', 'pim', 'xgf', 'xga', 'gs')
MP_RAW = {'g': 'I_F_goals', 'xg': 'I_F_xGoals', 'a1': 'I_F_primaryAssists', 'a2': 'I_F_secondaryAssists',
          'sog': 'I_F_shotsOnGoal', 'hits': 'I_F_hits', 'blk': 'shotsBlockedByPlayer', 'tk': 'I_F_takeaways',
          'gv': 'I_F_giveaways', 'pim': 'I_F_penalityMinutes', 'xgf': 'OnIce_F_xGoals', 'xga': 'OnIce_A_xGoals',
          'gs': 'gameScore'}
CLUB_RATES = ('g', 'a', 'sog', 'pim', 'ppg')
CLUB_RAW = {'g': 'goals', 'a': 'assists', 'sog': 'shots', 'pim': 'penaltyMinutes', 'ppg': 'powerPlayGoals'}


@dataclass
class Rating:
    """One player's result.  `ovr` None means "no usable data: keep the rating the roster has"."""
    ovr: int = None
    groups: dict = None
    tier: str = 'none'          # model | blend | prior | club | ahl | none
    confidence: str = 'low'     # high | medium | low
    reasons: list = field(default_factory=list)
    S: float = None             # the frozen reference of the season (see rate); the caller stores it
    model_ovr: float = None     # the unblended model number
    prior: float = None
    hours: float = None         # NHL ice time over the three seasons (skaters), hours


def _f(x):
    if x is None or isinstance(x, bool):
        return 0.0
    try:
        x = float(x)
    except (TypeError, ValueError):
        return 0.0
    return x if math.isfinite(x) else 0.0


def _opt(x):
    if x is None or isinstance(x, bool):
        return None
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) and x > 0 else None


def _round(x):
    return int(math.floor(x + 0.5))


def ci_overall(role, groups):
    """The proven overall formula, clipped 40..99."""
    w = WEIGHTS[role]
    return max(40, min(99, (sum(w[k] * groups[k] for k in w) + OFFSET) // 100))


def age_on(birth, ref):
    """Age in years on `ref` ((y, m, d) or a date) from 'YYYY-MM-DD'; None when the date is not usable."""
    if isinstance(ref, (datetime.date, datetime.datetime)):
        ref = (ref.year, ref.month, ref.day)
    try:
        y, m, d = (int(x) for x in str(birth)[:10].split('-'))
        return (ref[0] - y) + ((ref[1] - m) * 30.4 + (ref[2] - d)) / 365.25
    except (TypeError, ValueError, AttributeError, IndexError):
        return None


# --- skater seasons and the blend ---------------------------------------------------------------------------------
def season_rates(mp_row, club_row=None):
    """One season's totals from a MoneyPuck row (preferred) -> dict, or None without ice time."""
    if not isinstance(mp_row, dict) or not _f(mp_row.get('icetime')):
        return None
    hours = _f(mp_row['icetime']) / 3600.0
    gp = _f(mp_row.get('games_played'))
    out = {'gp': gp, 'hours': hours}
    for k, col in MP_RAW.items():
        out[k] = _f(mp_row.get(col))
    oz, dz, nz = (_f(mp_row.get(c)) for c in ('I_F_oZoneShiftStarts', 'I_F_dZoneShiftStarts',
                                              'I_F_neutralZoneShiftStarts'))
    out['oz'] = oz / (oz + dz + nz) if oz + dz + nz else 0.33
    fw, fl = _f(mp_row.get('faceoffsWon')), _f(mp_row.get('faceoffsLost'))
    out['fow'], out['fot'] = fw, fw + fl
    return out


def club_season_rates(club_row):
    """One season's totals from an NHL.com club-stats row -> dict, or None without games or ice time."""
    if not isinstance(club_row, dict):
        return None
    gp, toi = _f(club_row.get('gamesPlayed')), _f(club_row.get('avgTimeOnIcePerGame'))
    if gp <= 0 or toi <= 0:
        return None
    out = {'gp': gp, 'hours': gp * toi / 3600.0}
    for k, col in CLUB_RAW.items():
        out[k] = _f(club_row.get(col))
    out['pm'] = _f(club_row.get('plusMinus'))
    out['sh'] = _f(club_row.get('avgShiftsPerGame')) * gp
    fo = club_row.get('faceoffWinPctg')
    out['fo'] = _f(fo) * gp if fo is not None else 0.0
    return out


def _blend_mp(seasons, w, k_hours, mu):
    """Season-blended per-hour rates shrunk toward the role mean `mu`; (vector or None, blended hours)."""
    tot, wsum = {}, 0.0
    for sea, wi in zip(seasons, w):
        if not sea or wi <= 0:
            continue
        for k in MP_RATES + ('fow', 'fot'):
            tot[k] = tot.get(k, 0.0) + wi * sea[k]
        tot['hours'] = tot.get('hours', 0.0) + wi * sea['hours']
        tot['gp'] = tot.get('gp', 0.0) + wi * sea['gp']
        tot['oz'] = tot.get('oz', 0.0) + wi * sea['oz'] * sea['hours']
        wsum += wi
    if not tot or tot.get('hours', 0.0) <= 0:
        return None, 0.0
    h = tot['hours']
    v = {k: tot[k] / h for k in MP_RATES}
    v['toi'] = h * 60 / tot['gp'] if tot['gp'] else 0.0
    v['oz'] = tot['oz'] / h
    v['fo'] = (tot['fow'] + 30) / (tot['fot'] + 60)
    v['xgpct'] = v['xgf'] / (v['xgf'] + v['xga']) if v['xgf'] + v['xga'] else 0.5
    v['pts'] = v['g'] + v['a1'] + v['a2']
    raw_h = h / wsum
    a = raw_h / (raw_h + k_hours)
    return {k: mu[k] + a * (x - mu[k]) if k in mu else x for k, x in v.items()}, raw_h


def _blend_club(seasons, w, k_hours, mu):
    tot, wsum = {}, 0.0
    for sea, wi in zip(seasons, w):
        if not sea or wi <= 0:
            continue
        for k in CLUB_RATES + ('pm', 'sh', 'fo', 'hours', 'gp'):
            tot[k] = tot.get(k, 0.0) + wi * sea[k]
        wsum += wi
    if not tot or tot.get('hours', 0.0) <= 0:
        return None, 0.0
    h = tot['hours']
    v = {k: tot[k] / h for k in CLUB_RATES}
    v['pm'] = tot['pm'] / h
    v['toi'] = h * 60 / tot['gp']
    v['sh'] = tot['sh'] / tot['gp']
    v['fo'] = tot['fo'] / tot['gp']
    v['pts'] = v['g'] + v['a']
    raw_h = h / wsum
    a = raw_h / (raw_h + k_hours)
    return {k: mu[k] + a * (x - mu[k]) if k in mu else x for k, x in v.items()}, raw_h


def _bio_features(bio, ref, default_age=25.0):
    bio = bio if isinstance(bio, dict) else {}
    age = age_on(bio.get('birth'), ref)
    if age is None:
        age = default_age
    return {'age_young': max(0.0, 24 - age), 'age_old': max(0.0, age - 31),
            'height': _f(bio.get('height')) or 73.0, 'weight': _f(bio.get('weight')) or 200.0}, age


def has_edge(rec):
    e = rec.get('edge')
    return isinstance(e, dict) and _opt(e.get('speed')) is not None


def skater_const(rec, kind):
    """The role's constants for this player -> (constants, uses Edge).  A player with no NHL Edge row gets the variant
    fitted without Edge (MoneyPuck kind); the club-only kind fills the Edge terms with their means."""
    role = rec['role']
    if kind != 'mp':
        return K.SKATER_CLUB_ONLY[role], True
    if not has_edge(rec) and role in (getattr(K, 'SKATER_NO_EDGE', None) or {}):
        return K.SKATER_NO_EDGE[role], False
    return K.SKATER[role], True


def skater_features(rec, ref, w=None, kind='mp', mu=None, const=None, use_edge=True):
    """The model's feature vector for a skater -> (features dict, blended hours, equal-weight hours) or None.
    `kind` 'mp' reads MoneyPuck rows (club rows add nothing there), 'club' reads only NHL.com club rows.
    `use_edge` False leaves the Edge terms out (the no-Edge variant).  With Edge missing and `const` given, the Edge
    terms take the means of that fit, so they add nothing and do not bias the rating."""
    w = w or K.SEASON_W
    role = rec['role']
    const = const or (K.SKATER if kind == 'mp' else K.SKATER_CLUB_ONLY).get(role) or {}
    mu = const['rate_mu'] if mu is None else mu
    if kind == 'mp':
        seasons = [season_rates(m) for m in _three(rec.get('mp'))]
        blend = _blend_mp
        keys = ('g', 'xg', 'a1', 'a2', 'sog', 'hits', 'blk', 'tk', 'gv', 'pim', 'xgf', 'xga', 'gs', 'toi', 'xgpct',
                'oz', 'fo')
    else:
        seasons = [club_season_rates(c) for c in _three(rec.get('club'))]
        blend = _blend_club
        keys = ('g', 'a', 'sog', 'pim', 'ppg', 'pm', 'toi', 'sh', 'fo')
    v, h = blend(seasons, w, K.K_HOURS, mu)
    v3, h3 = blend(seasons, (1, 1, 1), K.K_HOURS, mu)
    if v is None:
        return None
    f = {k: v[k] for k in keys}
    f['loghours'] = math.log1p(h)
    f['loghours3'] = math.log1p(h3)
    f['toi3'] = v3['toi']
    f['pts3'] = v3['pts']
    if use_edge:
        e = rec.get('edge') if has_edge(rec) else {}
        mean = dict(zip(const.get('features') or (), const.get('mu') or ()))
        f['e_speed'] = _opt(e.get('speed')) or mean.get('e_speed', 22.2)
        # Edge counts this season's bursts only, so they are rated per hour of this season, whatever the blend
        now = seasons[0]['hours'] if seasons[0] else 0.0
        f['e_bursts60'] = (math.log1p(_f(e.get('bursts')) / max(now, 1.0)) if e and now
                           else mean.get('e_bursts60', 1.6))
        f['e_shot'] = _opt(e.get('shot')) or mean.get('e_shot', 86.0)
        f['e_avgshot'] = _opt(e.get('avgshot')) or mean.get('e_avgshot', 58.0)
        f['e_has'] = 1.0 if e else 0.0
    bf, _age = _bio_features(rec.get('bio'), ref)
    f.update(bf)
    f['is_c'] = 1.0 if rec.get('pos') == 'C' else 0.0
    total = sum(s['hours'] for s in seasons if s)
    return f, h, total


def _three(rows):
    rows = list(rows or ())
    return (rows + [None, None, None])[:3]


def groups_from(features, const):
    """Group ratings (whole numbers 1..99) from a feature dict and one role's constants."""
    names = const['features']
    z = []
    for name, mu, sd in zip(names, const['mu'], const['sd']):
        z.append(max(-K.Z_CLIP, min(K.Z_CLIP, (features[name] - mu) / (sd or 1.0))))
    out = []
    for i, c in enumerate(const['intercept']):
        out.append(c + sum(zj * const['coef'][j][i] for j, zj in enumerate(z)))
    return [max(1, min(99, _round(x))) for x in out]


STOCK_SEASON = 2023      # the app's stock rosters hold the ratings of the 2023-24 season: growth counts from there
ROSTER_CURRENT_GAP = 0.75   # a roster is a current one when the median "model minus roster rating" is at or under this
ROSTER_MIN = 100            # ... judged on at least this many players (fewer: no verdict, growth is added)
ROSTER_MIN_HOURS = 20.0     # ... each with at least this much NHL ice time over three seasons (any time of year)


def roster_is_current(diffs):
    """True only when the roster is demonstrably a current one: for at least `ROSTER_MIN` skaters who have no stored
    first-seen rating, the model's own numbers (no prior, three seasons of data) sit at or under `ROSTER_CURRENT_GAP`
    above their roster ratings at the median.  A 2023 roster sits about 2 above, so too few players or a doubtful
    median both mean "not shown to be current": growth is added."""
    d = sorted(x for x in diffs if x is not None)
    if len(d) < ROSTER_MIN:
        return False
    mid = (d[(len(d) - 1) // 2] + d[len(d) // 2]) / 2.0
    return mid <= ROSTER_CURRENT_GAP


def stock_growth(start, age, grow=True, shift=0.0):
    """The prior from the first roster rating: ratings today run a little above a 2023 roster, young players more.
    `grow` False: the rating is already a current one and is the prior as it is.  `shift`: the years since the
    rating was first seen; the age terms use his age when it was first seen, so the prior does not fall every year
    he gets older (what he has done since is in the statistics)."""
    if start is None:
        return None
    if not grow:
        return float(start)
    a = 25.0 if age is None else age - max(0.0, shift)
    c0, c1, c2 = K.GROWTH
    return start + c0 + c1 * max(0.0, 25 - a) - c2 * max(0.0, a - 31)


def shift_groups(role, groups, target, fixed=()):
    """`groups` moved by the smallest equal amount so that `ci_overall` equals `target` (or as near as 1..99 allows).
    The groups named in `fixed` stay as they are."""
    keys = SKATER_GROUPS if role in ('F', 'D') else GOALIE_GROUPS
    base = [groups[k] for k in keys]
    best, best_err = None, None
    for step in range(0, 99):
        for delta in ((0,) if step == 0 else (step, -step)):
            cand = {k: g if k in fixed else max(1, min(99, g + delta)) for k, g in zip(keys, base)}
            err = abs(ci_overall(role, cand) - target)
            if best is None or err < best_err:
                best, best_err = cand, err
            if err == 0:
                return cand
    return best


def _confidence(gp, hours, tier, role):
    if tier in ('prior', 'ahl'):
        return 'low'
    if role == 'G':
        return 'high' if gp >= 10 else 'medium' if gp >= 3 else 'low'
    if gp >= 20 and hours >= 15:
        return 'high'
    if gp > 3 and hours >= K.MIN_HOURS:
        return 'medium'
    return 'low'


def _damp(value, S):
    """The weekly behaviour: a rise counts in full, a fall counts 0.8, and nobody drops more than 6 below S."""
    if S is None:
        return value
    d = value - S
    value = S + d if d > 0 else S + K.SLUMP * d
    return max(value, S - K.DROP_CAP)


# --- the entry point ----------------------------------------------------------------------------------------------
HOLD = 1    # a player whose rating is a current one (no base to compare with) is not moved by this much or less


def rate(rec, ref, S=None):
    """Rate one NHL player from raw data -> Rating (see `_rate`).  `rec['hold']`: the roster's own rating when it is
    a current one but no stored first-seen rating vouches for it (a copied slot, a lost bases file, Franchise
    progression): the model's number then only replaces it when it differs by more than HOLD, so a roster the model
    already wrote does not wander by rounding noise on every run."""
    out = _rate(rec, ref, S)
    hold = rec.get('hold')
    if out.ovr is not None and isinstance(hold, (int, float)) and not isinstance(hold, bool) \
            and abs(out.ovr - hold) <= HOLD:
        out.ovr, out.groups = int(round(hold)), None
    return out


def _rate(rec, ref, S=None):
    """Rate one NHL player from raw data -> Rating.  `groups` is None when only an overall could be worked out
    (the caller then moves the player's own attributes to that overall and keeps their shape).

    `rec`: {'role': 'F'|'D'|'G', 'pos', 'gp' (games this season), 'mp': [cur, prev, prev2 MoneyPuck rows or None],
    'club': [cur, prev, prev2 NHL.com club rows or None], 'edge': Edge dict or None, 'bio': {birth, height, weight},
    'ahl': [AHL season rows, newest first], 'start': the roster's own first-seen overall or None,
    'start_grow': False when `start` is already a current rating (no growth is added; default True),
    'start_shift': years since `start` was first seen (the growth ages count from then; default 0),
    'mp_down': True when MoneyPuck.com could not be read at all}.
    `ref`: the date to count ages from.  `S`: the season's frozen reference from an earlier run, or None.
    The thin-data rule: three or fewer games this season, or under 5 hours of NHL ice time in three seasons, rates
    the player from his earlier seasons and his roster rating, never from the few new numbers."""
    role = rec.get('role')
    if role == 'G':
        return _rate_goalie(rec, ref, S)
    if role not in ('F', 'D'):
        return Rating(reasons=['the player kind is not known'])
    has_mp = any(isinstance(m, dict) and _f(m.get('icetime')) for m in _three(rec.get('mp')))
    kind = 'mp' if has_mp else 'club'
    const, use_edge = skater_const(rec, kind)
    main = skater_features(rec, ref, kind=kind, const=const, use_edge=use_edge)
    if main is None:
        sg = stock_growth(rec.get('start'), _bio_features(rec.get('bio'), ref)[1], rec.get('start_grow', True),
                          rec.get('start_shift', 0.0))
        if sg is None or (rec.get('mp_down') and not any(rec.get('club') or ())):
            return Rating(reasons=['no NHL statistics for this player' if sg is not None else
                                   'no NHL statistics for this player and no roster rating to start from'])
        ovr = max(40, min(99, _round(_damp(sg, S if S is not None else sg))))
        return Rating(ovr=ovr, groups=None, tier='prior', confidence='low', prior=sg,
                      S=round(S if S is not None else sg, 2),
                      reasons=['no NHL statistics yet: rating from the roster rating and age'])
    feats, _h, hours = main
    gp = _f(rec.get('gp'))
    age = _bio_features(rec.get('bio'), ref)[1]
    model_groups = dict(zip(SKATER_GROUPS, groups_from(feats, const)))
    model = float(ci_overall(role, model_groups))
    # the prior: earlier seasons only, averaged with the roster rating plus growth
    prior_groups, prior_season = None, None
    pf = skater_features(rec, ref, w=(0.0, 0.7, 0.3), kind=kind, const=const, use_edge=use_edge)
    if pf is not None:
        prior_groups = dict(zip(SKATER_GROUPS, groups_from(pf[0], const)))
        prior_season = float(ci_overall(role, prior_groups))
    sg = stock_growth(rec.get('start'), age, rec.get('start_grow', True), rec.get('start_shift', 0.0))
    if prior_season is None and sg is not None:
        # no earlier seasons (a rookie): the other half of the prior is a league-average player
        prior_season = float(ci_overall(role, dict(zip(SKATER_GROUPS, groups_from(dict(zip(const['features'],
                                                                                           const['mu'])), const)))))
    parts = [x for x in (sg, prior_season) if x is not None]
    prior = sum(parts) / len(parts) if parts else None
    reasons = []
    thin = gp <= K.LOW_GP or hours < K.MIN_HOURS
    if thin and prior is not None:
        value, tier, groups = prior, 'prior', prior_groups
        reasons.append(f'few NHL games ({int(gp)}): rating from earlier seasons and age' if gp <= K.LOW_GP
                       else 'little NHL ice time: rating from earlier seasons and age')
    elif prior is not None:
        wgt = gp / (gp + K.K_SHRINK)
        value, groups = wgt * model + (1 - wgt) * prior, model_groups
        tier = 'blend' if wgt < 0.999 else 'model'
    else:
        value, tier, groups = model, 'model', model_groups
        if thin:
            reasons.append('little NHL data and no earlier rating to lean on')
    S_used = S if S is not None else prior
    value = _damp(value, S_used)
    ovr = max(40, min(99, _round(value)))
    if kind == 'club':
        reasons.append('MoneyPuck.com was not available: rated from NHL.com club stats only')
    conf = _confidence(gp, hours, tier, role)
    if kind == 'club' and conf == 'high':
        conf = 'medium'
    if not has_edge(rec):
        reasons.append('no NHL Edge numbers')
    return Rating(ovr=ovr, groups=shift_groups(role, groups, ovr) if groups else None, tier=tier,
                  confidence=conf, reasons=reasons, S=None if S_used is None else round(S_used, 2), model_ovr=model, prior=prior,
                  hours=hours)


# --- goalies ------------------------------------------------------------------------------------------------------
def goalie_season(mp_row, club_row):
    if not isinstance(mp_row, dict) or not _f(mp_row.get('ongoal')):
        return None
    c = club_row if isinstance(club_row, dict) else {}
    gp = _f(mp_row.get('games_played'))
    return {'gp': gp, 'sa': _f(mp_row['ongoal']), 'ga': _f(mp_row.get('goals')), 'xg': _f(mp_row.get('xGoals')),
            'reb': _f(mp_row.get('rebounds')), 'xreb': _f(mp_row.get('xRebounds')),
            'hdx': _f(mp_row.get('highDangerxGoals')), 'hdg': _f(mp_row.get('highDangerGoals')),
            'gs': _f(c['gamesStarted']) if c.get('gamesStarted') is not None else gp, 'w': _f(c.get('wins'))}


def goalie_features(rec, ref, w=None):
    """The goalie feature dict (see the constants for the names).  `w`: season weights (default the fitted ones)."""
    t = {k: 0.0 for k in ('gp', 'sa', 'ga', 'xg', 'reb', 'xreb', 'hdx', 'hdg', 'gs', 'w')}
    gp3 = 0.0
    for m, c, wi in zip(_three(rec.get('mp')), _three(rec.get('club')), w or K.GOALIE['season_w']):
        s = goalie_season(m, c)
        if s:
            for k in t:
                t[k] += wi * s[k]
            gp3 += s['gp']
    sv0, ks = K.GOALIE_SV0, K.GOALIE_KS
    f = {'gsax_rate': (t['xg'] - t['ga']) / (t['sa'] + ks), 'sv': (t['sa'] - t['ga'] + sv0 * ks) / (t['sa'] + ks),
         'hd': (t['hdx'] - t['hdg']) / (t['hdx'] + 20.0), 'reb': (t['xreb'] - t['reb']) / (t['sa'] + ks),
         'loggp': math.log1p(t['gp']), 'loggp3': math.log1p(gp3), 'start_share': t['gs'] / (t['gp'] + 5),
         'winpct': (t['w'] + 0.45 * 10) / (t['gp'] + 10)}
    a = {'gp': 0.0, 'sa': 0.0, 'sv': 0.0}
    for row, wi in zip(_three(rec.get('ahl')), K.GOALIE['season_w']):
        if isinstance(row, dict):
            a['gp'] += wi * _f(row.get('games_played'))
            a['sa'] += wi * _f(row.get('shots_against', row.get('shots')))
            a['sv'] += wi * _f(row.get('saves'))
    f['ahl_sv'] = (a['sv'] + 0.905 * ks) / (a['sa'] + ks)
    f['ahl_loggp'] = math.log1p(a['gp'])
    age = age_on((rec.get('bio') or {}).get('birth'), ref)
    age = 28.0 if age is None else age
    f['young'] = max(0.0, 26 - age)
    f['old'] = max(0.0, age - 33)
    return f, gp3, a['gp'], age


def _rate_goalie(rec, ref, S):
    feats, gp3, ahl_gp, age = goalie_features(rec, ref)
    gp = _f(rec.get('gp'))
    sg = stock_growth(rec.get('start'), age, rec.get('start_grow', True), rec.get('start_shift', 0.0))
    if (gp3 <= 0 and ahl_gp <= 0) or (rec.get('mp_down') and gp3 <= 0):
        if sg is None:
            return Rating(reasons=['no goalie statistics for this player'])
        ovr = max(40, min(99, _round(_damp(sg, S if S is not None else sg))))
        return Rating(ovr=ovr, groups=None, tier='prior', confidence='low', prior=sg,
                      S=round(S if S is not None else sg, 2),
                      reasons=['MoneyPuck.com was not available: rating from the roster rating and age'
                               if rec.get('mp_down') else
                               'no goalie games in the last three seasons: rating from the roster rating and age'])
    const = K.GOALIE
    if 0 < gp <= K.LOW_GP and sg is not None:
        # one to three games this season say nothing: like a skater, the goalie is rated from his earlier seasons and
        # his roster rating and age (a 70 backup with one shutout must not become a 79)
        later = dict(rec, mp=[None] + _three(rec.get('mp'))[1:], club=[None] + _three(rec.get('club'))[1:])
        pf, pgp, _a, _age = goalie_features(later, ref, w=(0.0, 0.7, 0.3))
        groups, prior = None, sg
        if pgp > 0:
            groups = dict(zip(GOALIE_GROUPS, groups_from(pf, const)))
            prior = (sg + ci_overall('G', groups)) / 2
        S_used = S if S is not None else prior
        ovr = max(40, min(99, _round(_damp(prior, S_used))))
        return Rating(ovr=ovr, groups=shift_groups('G', groups, ovr) if groups else None, tier='prior',
                      confidence='low', prior=prior, S=round(S_used, 2),
                      reasons=[f'few games played ({int(gp)}): rating from '
                               + ('earlier seasons and age' if pgp > 0 else 'the roster rating and age')])
    g = dict(zip(GOALIE_GROUPS, groups_from(feats, const)))
    model = float(ci_overall('G', g))
    value, tier = model, 'model'
    S_used = S if S is not None else sg
    value = _damp(value, S_used)
    ovr = max(40, min(99, _round(value)))
    reasons = []
    if gp < K.GOALIE_GP_GATE:
        reasons.append(f'few games played ({int(gp)}): less certain')
    return Rating(ovr=ovr, groups=shift_groups('G', g, ovr), tier=tier,
                  confidence='high' if gp >= K.GOALIE_GP_GATE else 'low', reasons=reasons,
                  S=None if S_used is None else round(S_used, 2), model_ovr=model, prior=sg)


# --- AHL ----------------------------------------------------------------------------------------------------------
def ahl_features(rows, role, start=None, bio=None, ref=None):
    """The AHL model's feature dict: per-game AHL numbers blended 0.6/0.3/0.1 over [current, prior, prior2] season
    rows, plus age and the roster rating as it is (no growth is added for AHL players) -> dict, or None without AHL
    games."""
    avail = [(r, w) for r, w in zip(_three(rows), K.SEASON_W) if isinstance(r, dict) and _f(r.get('games_played')) > 0]
    if not avail:
        return None
    tot = sum(w for _r, w in avail)
    gp = sum(w * _f(r['games_played']) for r, w in avail) / tot
    age = age_on((bio or {}).get('birth'), ref) if ref is not None else None
    f = {'loggp': math.log1p(gp), 'start': 70.0 if start is None else float(start),
         'has_start': 0.0 if start is None else 1.0}
    if role == 'G':
        shots = sum(w * _f(r.get('shots_against', r.get('shots'))) for r, w in avail) / tot
        saves = sum(w * _f(r.get('saves')) for r, w in avail) / tot
        ks = K.GOALIE_KS
        f['sv'] = (saves + 0.905 * ks) / (shots + ks)
        a = 28.0 if age is None else age
        f['age_young'], f['age_old'] = max(0.0, 26 - a), max(0.0, a - 33)
        return f
    for key, col in (('g', 'goals'), ('a', 'assists'), ('sog', 'shots'), ('pm', 'plus_minus'),
                     ('pim', 'penalty_minutes')):
        f[key] = sum(w * _f(r.get(col)) for r, w in avail) / tot / gp
    f['pts'] = f['g'] + f['a']
    a = 25.0 if age is None else age
    f['age_young'], f['age_old'] = max(0.0, 24 - a), max(0.0, a - 31)
    f['is_d'] = 1.0 if role == 'D' else 0.0
    return f


def rate_ahl(rec, ref, S=None):
    """Rate an AHL player from AHL season rows, age and his roster rating -> Rating.

    This is the weakest part of the model.  AHL box scores say little about NHL level (no ice time is published) and
    the only players with a published target are call-ups, so the rating is a rough one.  Three guards keep it from
    rewriting the AHL: no growth is added to the roster rating (a 19-year-old rated 58 stays near 58); the call-up
    model counts only for players whose roster rating is already at call-up level (below `st_lo` it is not used at all
    and he keeps his rating; it fades in up to `st_hi`); and no player moves more than AHL_MAX_MOVE.  Always low
    confidence."""
    role = rec.get('role')
    if role not in ('F', 'D', 'G'):
        return Rating(reasons=['the player kind is not known'])
    f = ahl_features(rec.get('ahl'), role, rec.get('start'), rec.get('bio'), ref)
    if f is None:
        return Rating(reasons=['no AHL numbers for this player'])
    if sum(_f(r.get('games_played')) for r in _three(rec.get('ahl')) if isinstance(r, dict)) < K.AHL_MIN_GP:
        return Rating(reasons=['few AHL games'])
    if not f['has_start']:
        return Rating(reasons=['no roster rating to start from'])
    start = float(rec['start'])
    if not rec.get('start_grow', True):
        # The roster rating is already a current one (the model wrote it earlier, or the roster is up to date): the
        # numbers here would move it again on every run, so it stays.
        return Rating(ovr=_round(start), groups=None, tier='ahl', confidence='low',
                      reasons=['AHL player: rating already up to date, kept'])
    const = K.AHL['G' if role == 'G' else 'skater']
    value = 0.0     # what the AHL numbers add or take away, against the call-ups the model was fitted on
    for name, mu, sd, c in zip(const['features'], const['mu'], const['sd'], const['coef']):
        if name not in ('start', 'has_start'):
            value += c * max(-K.Z_CLIP, min(K.Z_CLIP, (f[name] - mu) / (sd or 1.0)))
    t = max(0.0, min(1.0, (start - const['st_lo']) / max(const['st_hi'] - const['st_lo'], 1e-9)))
    move = max(-K.AHL_MAX_MOVE, min(K.AHL_MAX_MOVE, t * value))
    ovr = _round(start + move)
    ovr = min(ovr, max(K.AHL_CLIP[1], _round(start)))
    return Rating(ovr=ovr, groups=None, tier='ahl', confidence='low', model_ovr=start + value,
                  reasons=['AHL player: a rough rating, AHL numbers say little about NHL level'])
