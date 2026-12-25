"""Centre Ice ratings: proven overall formula, raw-stat -> group engine, AHL model and attribute mapping.

The overall formula and its role weights are PROVEN against the 799-row Centre Ice snapshot (791 exact,
799 within +/-1).  The raw-stat engine computes groups from MoneyPuck.com public seasonSummary CSVs +
NHL Edge + NHL.com club stats for NHL players, and from the AHL hockeytech statviewfeed for AHL players
(calibrated constants embedded in centre_ice_model.py; no calibration data, baseline or raw data is
committed or shipped).  Mapping groups to NHL 24 card attributes uses ESTIMATED offsets (see
SKATER_ATTR_OFFSET and VISION_MIX).  No external ratings data is read or imported.  No network, no UI,
no import-time I/O.  docs/CORE24.md.
"""
import math

from . import players, update
from .centre_ice_model import MODEL as _MODEL
from .errors import EditError
from .world import CODES, NUMBERS

ROLE_WEIGHTS = {
    'F': {'shoot': 16, 'puck': 16, 'sense': 16, 'skate': 20, 'physical': 10, 'defense': 22},
    'D': {'shoot': 9, 'puck': 11, 'sense': 10, 'skate': 11, 'physical': 9, 'defense': 50},
    'G': {'reflex': 60, 'control': 20, 'athletics': 20},
}
OFFSET = 30
OVERALL_MIN, OVERALL_MAX = 40, 99
ROLE_OF_POS = {'C': 'F', 'LW': 'F', 'RW': 'F', 'D': 'D', 'G': 'G'}
SKATER_GROUPS = ('shoot', 'puck', 'sense', 'skate', 'physical', 'defense')
GOALIE_GROUPS = ('reflex', 'control', 'athletics')
# ESTIMATED: the mapping is this app's best estimate, not Centre Ice's own code.
SKATER_ATTR_OFFSET = {
    'slapshotAccuracy': -1, 'slapshotPower': 2, 'wristshotAccuracy': -1, 'wristshotPower': 1,
    'deking': 0, 'handeye': -1, 'passing': 1, 'puckControl': 0,
    'acceleration': 0, 'agility': 0, 'balance': -2, 'endurance': -1, 'speed': 1,
    'aggression': 0, 'bodyChecking': 1, 'durability': -2, 'fightingSkill': -4, 'strength': 1,
    'discipline': -2, 'offensiveAwareness': 1, 'poise': 0,
    'defensiveAwareness': 1, 'faceoffs': 0, 'shotBlocking': 0, 'stickChecking': 0,
}
GOALIE_ATTR_OFFSET = {
    'glovesideHigh': 0, 'glovesideLow': 0, 'sticksideHigh': 0, 'sticksideLow': 0, 'fiveHole': 0,
    'breakaway': 0, 'shotRecover': 0, 'reboundControl': 0, 'angles': 0, 'poise': 0,
    'aggressiveness': 0, 'speed': 0, 'agility': 0, 'endurance': 0, 'durability': 0, 'pokeCheck': 0,
    'passing': 0, 'puckplayingFrequency': 0, 'vision': 0,
}
VISION_MIX = 0.5
# How much of a player's own attribute profile is kept when his groups are written to the card. Each attribute's
# gap from the mean of its group (offsets removed) is read from the card before the change and added back to the
# new group value, so a sniper keeps his wrist shot above his slap shot and an enforcer keeps his fighting skill.
# The mean of every group is unchanged by the gaps, so the overall and the group ratings are exactly as before.
# 0 gives the flat 0.1.24 mapping (every attribute = group + fixed offset).
PROFILE_KEEP = 1.0
PROFILE_MAX_GAP = 15         # a kept gap is capped at this many points either way
DROP_CAP = 6
SKATER_PRIOR_GP = 3
GOALIE_GP_GATE = 10
SLUMP_DAMP = 0.5
GP_RAMP = 16

_SKATER_ATTR_GROUP = {
    'slapshotAccuracy': 'shoot', 'slapshotPower': 'shoot', 'wristshotAccuracy': 'shoot',
    'wristshotPower': 'shoot', 'deking': 'puck', 'handeye': 'puck', 'passing': 'puck',
    'puckControl': 'puck', 'acceleration': 'skate', 'agility': 'skate', 'balance': 'skate',
    'endurance': 'skate', 'speed': 'skate', 'aggression': 'physical', 'bodyChecking': 'physical',
    'durability': 'physical', 'fightingSkill': 'physical', 'strength': 'physical',
    'discipline': 'sense', 'offensiveAwareness': 'sense', 'poise': 'sense',
    'defensiveAwareness': 'defense', 'faceoffs': 'defense', 'shotBlocking': 'defense',
    'stickChecking': 'defense',
}
_GOALIE_ATTR_GROUP = {
    'glovesideHigh': 'reflex', 'glovesideLow': 'reflex', 'sticksideHigh': 'reflex',
    'sticksideLow': 'reflex', 'fiveHole': 'reflex', 'breakaway': 'reflex', 'shotRecover': 'reflex',
    'reboundControl': 'control', 'angles': 'control', 'poise': 'control',
    'aggressiveness': 'athletics', 'speed': 'athletics', 'agility': 'athletics',
    'endurance': 'athletics', 'durability': 'athletics', 'pokeCheck': 'athletics',
    'passing': 'athletics', 'puckplayingFrequency': 'athletics',
}

def overall_of(role, groups):
    """floor((sum(w * group) + 30) / 100), clipped 40..99.  PROVEN formula for the Centre Ice snapshot."""
    if role not in ('F', 'D', 'G'):
        raise EditError('The player kind must be F, D or G.')
    weights = ROLE_WEIGHTS[role]
    if not isinstance(groups, dict) or set(groups) != set(weights) or any(
            isinstance(groups[k], bool) or not isinstance(groups[k], int) or not 1 <= groups[k] <= 99
            for k in weights):
        raise EditError('The group ratings must be whole numbers from 1 to 99.')
    total = sum(w * groups[k] for k, w in weights.items())
    return max(OVERALL_MIN, min(OVERALL_MAX, (total + OFFSET) // 100))


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _whole(value, low, high):
    return _is_int(value) and low <= value <= high


def _round_half_up(value):
    return int(math.floor(value + 0.5))


def _clip_attr(value):
    return max(1, min(99, value))


# --- raw-stat engine (MoneyPuck.com + NHL Edge + NHL.com club stats) -----------------------------------------------
# Constants are embedded in centre_ice_model.py (calibrated from MoneyPuck.com public seasonSummary CSVs and
# the local NHL Edge/club-stats cache; no calibration data or baseline is committed).  MoneyPuck.com credit:
# free for non-commercial use; listed public seasonSummary CSVs only; local cache; no redistribution.
_SK_MIN = {'goals60', 'xg60', 'shots60', 'hdgoals60', 'hdxg60', 'hdshots60', 'g_minus_xg60', 'assists60',
           'primary_assists60', 'secondary_assists60', 'points60', 'hits60', 'pim60', 'takeaways60', 'blocks60',
           'giveaways60', 'xgfor60', 'xgagainst60', 'rebounds60', 'bursts60', 'onice_xg_pct', 'corsi_pct',
           'fenwick_pct', 'ozone_share', 'dzone_share_mp', 'shooting_talent'}
_SK_EDGE_MIN = {'speed', 'bursts', 'shot', 'avgshot', 'dzone'}
_SK_GP = {'goals_pg', 'assists_pg', 'points_pg', 'xg_pg', 'hits_pg', 'pim_pg', 'takeaways_pg', 'blocks_pg',
          'xgf_pg', 'xga_pg', 'toi_g'}
_SK_EDGE = {'speed', 'bursts', 'shot', 'avgshot', 'dzone', 'bursts60'}


def _num(value, default=0.0):
    if value is None or isinstance(value, bool):
        return default
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def _opt_num(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _clip_float(value, low, high):
    return low if value < low else high if value > high else value


def skater_season_features(mp_row, edge_row=None, club_row=None, include_edge=True):
    """One season's raw skater feature dict from a compact MoneyPuck row, Edge numbers and a club-stats row.
    Mirrors the calibration feature extraction; missing values stay None/0 rather than being invented."""
    d = {}
    if isinstance(mp_row, dict):
        ice = _num(mp_row.get('icetime'))
        minutes = ice / 60.0
        gp = _num(mp_row.get('games_played'))

        def p60(key):
            return _num(mp_row.get(key)) * 3600.0 / ice if ice > 0 else 0.0

        def pg(key):
            return _num(mp_row.get(key)) / gp if gp > 0 else 0.0
        goal = _num(mp_row.get('I_F_goals'))
        xg = _num(mp_row.get('I_F_xGoals'))
        shots = _num(mp_row.get('I_F_shotsOnGoal'))
        oz = _num(mp_row.get('I_F_oZoneShiftStarts'))
        dz = _num(mp_row.get('I_F_dZoneShiftStarts'))
        nz = _num(mp_row.get('I_F_neutralZoneShiftStarts'))
        zsum = oz + dz + nz
        fw, fl = _num(mp_row.get('faceoffsWon')), _num(mp_row.get('faceoffsLost'))
        d.update({
            'goals60': p60('I_F_goals'), 'xg60': p60('I_F_xGoals'), 'shots60': p60('I_F_shotsOnGoal'),
            'hdgoals60': p60('I_F_highDangerGoals'), 'hdxg60': p60('I_F_highDangerxGoals'),
            'hdshots60': p60('I_F_highDangerShots'),
            'g_minus_xg60': p60('I_F_goals') - p60('I_F_xGoals'),
            'shooting_talent': (goal - xg) / shots if shots > 5 else 0.0,
            'assists60': p60('I_F_primaryAssists') + p60('I_F_secondaryAssists'),
            'primary_assists60': p60('I_F_primaryAssists'), 'secondary_assists60': p60('I_F_secondaryAssists'),
            'points60': p60('I_F_points'),
            'goals_pg': pg('I_F_goals'), 'assists_pg': pg('I_F_primaryAssists') + pg('I_F_secondaryAssists'),
            'points_pg': pg('I_F_points'), 'xg_pg': pg('I_F_xGoals'),
            'hits60': p60('I_F_hits'), 'hits_pg': pg('I_F_hits'),
            'pim60': p60('I_F_penalityMinutes'), 'pim_pg': pg('I_F_penalityMinutes'),
            'takeaways60': p60('I_F_takeaways'), 'takeaways_pg': pg('I_F_takeaways'),
            'giveaways60': p60('I_F_giveaways'),
            'blocks60': p60('shotsBlockedByPlayer'), 'blocks_pg': pg('shotsBlockedByPlayer'),
            'rebounds60': p60('I_F_rebounds'),
            'xgfor60': p60('OnIce_F_xGoals'), 'xgagainst60': p60('OnIce_A_xGoals'),
            'xgf_pg': pg('OnIce_F_xGoals'), 'xga_pg': pg('OnIce_A_xGoals'),
            'onice_xg_pct': _num(mp_row.get('onIce_xGoalsPercentage')),
            'corsi_pct': _num(mp_row.get('onIce_corsiPercentage')),
            'fenwick_pct': _num(mp_row.get('onIce_fenwickPercentage')),
            'ozone_share': oz / zsum if zsum > 0 else 0.5,
            'dzone_share_mp': dz / zsum if zsum > 0 else 0.5,
            'toi_g': (ice / 60.0) / gp if gp > 0 else 0.0,
            'shifts_g': _num(mp_row.get('shifts')) / gp if gp > 0 else 0.0,
            'faceoff_pct': fw / (fw + fl) if (fw + fl) > 0 else 0.5,
            'gameScore': _num(mp_row.get('gameScore')),
        })
        d['_min'], d['_gp'] = minutes, gp
    if isinstance(edge_row, dict) and include_edge:
        for key in ('speed', 'bursts', 'shot', 'avgshot', 'dzone'):
            d[key] = _opt_num(edge_row.get(key))
        d['_edge_min'] = d.get('_min', 0.0)
        ice = _num(mp_row.get('icetime')) if isinstance(mp_row, dict) else 0.0
        bursts = d.get('bursts')
        d['bursts60'] = bursts * 3600.0 / ice if (bursts is not None and ice > 0) else None
    else:
        for key in ('speed', 'bursts', 'shot', 'avgshot', 'dzone', 'bursts60'):
            d[key] = None
        d['_edge_min'] = None
    if isinstance(club_row, dict):
        gp = _num(club_row.get('gamesPlayed', club_row.get('gp')))
        if gp > 0:
            d['pm_pg'] = _num(club_row.get('plusMinus', club_row.get('pm'))) / gp
            d['ppg_pg'] = _num(club_row.get('powerPlayGoals', club_row.get('ppg'))) / gp
            d['club_shots_g'] = _num(club_row.get('shots')) / gp
            d['club_goals_g'] = _num(club_row.get('goals')) / gp
        else:
            d['pm_pg'] = d['ppg_pg'] = d['club_shots_g'] = d['club_goals_g'] = None
    else:
        d['pm_pg'] = d['ppg_pg'] = d['club_shots_g'] = d['club_goals_g'] = None
    return d


def _sk_collect_raw(record, mode):
    gconst = _MODEL['skater']['global']
    wc, wp = gconst['season_w_cur'], gconst['season_w_prev']
    if mode == 'blend':
        cur = record.get('cur') or {}
        prev = record.get('prev') or {}
        use_prev = bool(record.get('prev'))

        def combine(key):
            a = cur.get(key)
            if a is None:
                return prev.get(key) if use_prev else None
            if use_prev:
                b = prev.get(key)
                if b is not None:
                    return wc * a + wp * b
            return a
        min_cur = cur.get('_min') or 0.0
        min_prev = (prev.get('_min') or 0.0) if use_prev else 0.0
        gp_cur = cur.get('_gp') or 0.0
        gp_prev = (prev.get('_gp') or 0.0) if use_prev else 0.0
        exp_min = wc * min_cur + wp * min_prev if (use_prev and min_prev > 0) else min_cur
        exp_gp = wc * gp_cur + wp * gp_prev if (use_prev and gp_prev > 0) else gp_cur
        exp_edge = cur.get('_edge_min') or 0.0
        feats = {}
        for key in set(cur) | set(prev):
            value = combine(key)
            if key in _SK_EDGE:
                value = cur.get(key)
            feats[key] = value
        feats['edge_skate'] = None
        if cur.get('speed') is not None and cur.get('bursts60') is not None:
            feats['edge_skate'] = (cur.get('speed'), cur.get('bursts60'))
        feats['xgagainst60_neg'] = -feats['xgagainst60'] if feats.get('xgagainst60') is not None else None
        feats['xga_pg_neg'] = -feats['xga_pg'] if feats.get('xga_pg') is not None else None
        feats['start'] = float(record['start'])
        for key in ('club_shots_g', 'club_goals_g'):
            a = cur.get(key)
            if a is not None:
                b = prev.get(key) if use_prev else None
                feats[key] = wc * a + wp * b if b is not None else a
            else:
                feats[key] = prev.get(key) if use_prev else None
        return feats, {'min': exp_min, 'gp': exp_gp, 'edge_min': exp_edge}
    src = record.get('prev') or record.get('prev2') or None
    if not src:
        return {'start': float(record['start']), 'edge_skate': None}, {'min': 0.0, 'gp': 0.0, 'edge_min': 0.0}
    feats = {}
    for key, value in src.items():
        if key in _SK_EDGE or key in ('speed', 'bursts', 'shot', 'avgshot', 'dzone'):
            value = None
        feats[key] = value
    feats['edge_skate'] = None
    feats['xgagainst60_neg'] = -feats['xgagainst60'] if feats.get('xgagainst60') is not None else None
    feats['xga_pg_neg'] = -feats['xga_pg'] if feats.get('xga_pg') is not None else None
    feats['start'] = float(record['start'])
    return feats, {'min': src.get('_min') or 0.0, 'gp': src.get('_gp') or 0.0, 'edge_min': 0.0}


def _sk_z(feature, value, expo, role_const, gconst):
    stats = role_const['feature_stats']
    if feature == 'edge_skate':
        if not isinstance(value, tuple):
            return 0.0
        ec = role_const['edge_comp']
        st = stats['edge_skate']
        comp = (value[0] - ec['speed_mu']) / ec['speed_sd'] + (value[1] - ec['bursts_mu']) / ec['bursts_sd']
        return _clip_float((comp - st['std_mean']) / st['std_sd'], -gconst['z_clip'], gconst['z_clip'])
    if value is None:
        return 0.0
    st = stats.get(feature)
    if not st:
        return 0.0
    mu = st['mu']
    if feature in _SK_MIN:
        e = expo.get('min', 0.0)
        value = mu + (value - mu) * (e / (e + gconst['K_min'])) if e > 0 else mu
    elif feature in _SK_EDGE_MIN:
        e = expo.get('edge_min', 0.0)
        value = mu + (value - mu) * (e / (e + gconst['K_min'])) if e > 0 else mu
    elif feature in _SK_GP:
        e = expo.get('gp', 0.0)
        value = mu + (value - mu) * (e / (e + gconst['K_gp'])) if e > 0 else mu
    return _clip_float((value - st['std_mean']) / st['std_sd'], -gconst['z_clip'], gconst['z_clip'])


def card_groups(group, current, pos=None):
    """Group ratings read back from a player's card ({key: value}): the mean of each group's attributes with the
    mapping offsets removed (the inverse of attribute_targets).  Groups with no readable attribute are left out.
    Face-offs count toward defense only for a centre (`pos` 'C'), as in attribute_targets: wingers and defencemen
    carry low face-off values on EA cards that would otherwise pull their defense group down by several points."""
    offsets, group_of = (GOALIE_ATTR_OFFSET, _GOALIE_ATTR_GROUP) if group == 'G' else (
        SKATER_ATTR_OFFSET, _SKATER_ATTR_GROUP)
    sums = {}
    for key, name in group_of.items():
        if key == 'faceoffs' and pos != 'C':
            continue
        value = (current or {}).get(key)
        if _whole(value, 1, 99):
            sums.setdefault(name, []).append(value - offsets[key])
    return {name: max(1, min(99, _round_half_up(sum(v) / len(v)))) for name, v in sums.items()}


def _predict_skater(record):
    """(groups, overall_final, formula_overall) for a skater record {role, gp, start, cur, prev, prev2}.

    `record['card_skate']` (optional): the player's skate group read from his card.  NHL Edge (top speed and
    20+ mph bursts) is the only real skating number the model has; without it the skate group fell back to the
    league average for every player, so a fast player lost 5-10 skating points whenever Edge had no row for him.
    With no Edge numbers this season, the skate group keeps the card's value instead."""
    gconst = _MODEL['skater']['global']
    role = record['role']
    role_const = _MODEL['skater']['roles'][role]
    gp, start = _num(record.get('gp')), _num(record.get('start', 82.2))
    mode = 'prevonly' if gp <= gconst['low_gp_threshold'] else 'blend'
    feats, expo = _sk_collect_raw(record, mode)
    raw = {}
    for group in SKATER_GROUPS:
        spec = role_const['groups'][group]
        value = spec['intercept']
        for feature, weight in spec['terms']:
            value += weight * _sk_z(feature, feats.get(feature), expo, role_const, gconst)
        raw[group] = value
    card_skate = record.get('card_skate')
    if not isinstance(feats.get('edge_skate'), tuple) and _whole(card_skate, 1, 99):
        raw['skate'] = float(card_skate)
    gi = {g: max(1, min(99, _round_half_up(raw[g]))) for g in SKATER_GROUPS}
    ov = overall_of(role, gi)
    if gp <= gconst['low_gp_threshold']:
        delta = int(round(start)) - ov
        gi = {g: max(1, min(99, gi[g] + delta)) for g in SKATER_GROUPS}
        ov = overall_of(role, gi)
    ov_cap = max(ov, int(round(start)) - gconst['drop_cap'])
    if ov_cap > ov:
        # The drop cap holds the overall up; lift the groups with it so the card attributes (which the game plays
        # with) are worth the overall that is written, instead of a card several points lower than its overall.
        gi = _lift_groups(role, gi, ov_cap)
    return gi, ov_cap, ov


def _lift_groups(role, groups, target):
    """Raise every group by the same whole number (each capped at 99) until overall_of reaches `target`."""
    lifted = dict(groups)
    for _ in range(99):
        if overall_of(role, lifted) >= target or all(v >= 99 for v in lifted.values()):
            break
        lifted = {g: min(99, v + 1) for g, v in lifted.items()}
    return lifted


def _goalie_season_metric(mp_row, nhl_row):
    r = {'has_mp': False, 'has_nhl': False}
    if isinstance(mp_row, dict):
        gp = _num(mp_row.get('games_played'))
        ice = _num(mp_row.get('icetime'))
        if gp >= 1 and ice > 0:
            goals, ongoal, xg = _num(mp_row.get('goals')), _num(mp_row.get('ongoal')), _num(mp_row.get('xGoals'))
            saves, gsaa = ongoal - goals, xg - goals
            r.update({'has_mp': True, 'gp_mp': gp, 'goals': goals, 'ongoal': ongoal, 'saves': saves,
                      'xGoals': xg, 'gsaa': gsaa,
                      'sv_above_x': (gsaa / ongoal) if ongoal > 0 else None,
                      'rebound_diff_pg': ((_num(mp_row.get('rebounds')) - _num(mp_row.get('xRebounds'))) / gp)
                      if gp > 0 else None})
    if isinstance(nhl_row, dict):
        gp = _num(nhl_row.get('gamesPlayed', nhl_row.get('gp')))
        if gp >= 1:
            r.update({'has_nhl': True, 'gp_nhl': gp, 'gs_nhl': _num(nhl_row.get('gamesStarted', nhl_row.get('gs')))})
    return r


def goalie_features_from_seasons(cur_mp=None, prev_mp=None, prev2_mp=None, cur_nhl=None, prev_nhl=None,
                                 prior2_nhl=None, gp=0, start=82.2):
    """Blended goalie feature row for the calibrated model (70/30 current/prior; prior dropped if GP<1)."""
    gconst = _MODEL['goalie']['global']
    w = gconst['season_weights']
    weights = (w['current'], w['prior'], w['prior2'])
    sm = [_goalie_season_metric(cur_mp, cur_nhl), _goalie_season_metric(prev_mp, prev_nhl),
          _goalie_season_metric(prev2_mp, prior2_nhl)]

    def blend(vals):
        tot = acc = 0.0
        for value, wi in zip(vals, weights):
            if value is None or wi <= 0:
                continue
            acc += wi * float(value)
            tot += wi
        return (acc / tot) if tot > 0 else None
    f = {'start': float(start), 'gp': float(_num(gp))}
    for name in ('gsaa', 'sv_above_x', 'rebound_diff_pg'):
        f[name] = blend([r.get(name) if r.get('has_mp') else None for r in sm])
    tot_saves = tot_sa = tot_w = 0.0
    for r, wi in zip(sm, weights):
        if wi <= 0 or not r.get('has_mp') or not r.get('ongoal'):
            continue
        tot_saves += wi * r['saves']
        tot_sa += wi * r['ongoal']
        tot_w += wi
    if tot_w > 0:
        tot_saves /= tot_w
        tot_sa /= tot_w
        f['sv_shrink_pooled'] = (tot_saves + gconst['sv_prior'] * gconst['sv_shrink_shots']) /             (tot_sa + gconst['sv_shrink_shots'])
    else:
        f['sv_shrink_pooled'] = None
    gp_cur = float(_num(gp))
    nhl_cur = cur_nhl if isinstance(cur_nhl, dict) else {}
    nhl_pri = prev_nhl if isinstance(prev_nhl, dict) else {}
    gp1 = _num(nhl_pri.get('gamesPlayed', nhl_pri.get('gp')))
    gs_cur = _num(nhl_cur.get('gamesStarted', nhl_cur.get('gs')))
    if gp_cur > 0 and gs_cur <= 0:
        gs_cur = gp_cur
    gs1 = _num(nhl_pri.get('gamesStarted', nhl_pri.get('gs')))

    def wl(cur, prior):
        w0, w1 = weights[0], weights[1]
        if w1 > 0 and gp1 < 1:
            w1 = 0.0
        tot = acc = 0.0
        for value, wi, ok in ((cur, w0, gp_cur > 0), (prior, w1, gp1 >= 1)):
            if ok and wi > 0:
                acc += wi * value
                tot += wi
        return acc / tot if tot > 0 else 0.0
    f['wk_gs'] = wl(gs_cur, gs1)
    return f


def _goalie_overall(groups, start):
    gconst = _MODEL['goalie']['global']
    num = sum(gconst['overall_weights'][g] * groups[g] for g in GOALIE_GROUPS) + gconst['floor_offset']
    ovr = int(math.floor(num / 100.0))
    if start is not None:
        ovr = max(int(round(start)) - gconst['drop_cap_from_start'], ovr)
    lo, hi = gconst['overall_clip']
    return min(hi, max(lo, ovr))


def _predict_goalie(features, start, gp, picked=False, stored_groups=None, stored_ovr=None):
    gconst = _MODEL['goalie']['global']
    specs = _MODEL['goalie']['groups']
    start_f = _num(start)
    if picked:
        if isinstance(stored_groups, dict) and set(stored_groups) == set(GOALIE_GROUPS):
            gr = {g: max(1, min(99, int(round(_num(stored_groups[g]))))) for g in GOALIE_GROUPS}
        else:
            gr = {g: int(round(start_f + gconst['prior_offsets'][g])) for g in GOALIE_GROUPS}
        ovr = int(round(_num(stored_ovr, _goalie_overall(gr, start_f))))
        return gr, ovr, 'set by hand; kept as it is', True
    if gp <= 0:
        gr = {g: int(round(start_f + gconst['prior_offsets'][g])) for g in GOALIE_GROUPS}
        return gr, _goalie_overall(gr, start_f), 'no games played yet; prior/start kept', False
    raw = {}
    for group in GOALIE_GROUPS:
        spec = specs[group]
        if any(features.get(k) is None for k in spec['features']):
            return None, None, 'no usable MoneyPuck.com goalie statistics; prior/start kept', False
        r = spec['intercept']
        for beta, name in zip(spec['beta'], spec['features']):
            r += beta * float(features[name])
        if spec['type'] == 'prior_gp_shrink':
            w = gp / (gp + spec['K'])
            p = start_f + spec['d_prior']
            raw[group] = p + w * (r - p)
        else:
            raw[group] = r
    gr = {g: max(1, min(99, _round_half_up(raw[g]))) for g in GOALIE_GROUPS}
    ovr = _goalie_overall(gr, start_f)
    if ovr > overall_of('G', gr):
        gr = _lift_groups('G', gr, ovr)
    return gr, ovr, '', False


def _record_skater_features(record):
    if any(k in record for k in ('cur', 'prev', 'prev2')):
        return {'cur': record.get('cur'), 'prev': record.get('prev'), 'prev2': record.get('prev2')}
    if any(k in record for k in ('cur_mp', 'prev_mp', 'prev2_mp')):
        edge = record.get('edge')
        cur_mp = record.get('cur_mp')
        prev_mp = record.get('prev_mp')
        prev2_mp = record.get('prev2_mp')
        cur = skater_season_features(cur_mp, edge, record.get('cur_club'), True) if (
            cur_mp is not None or edge is not None or record.get('cur_club') is not None) else None
        prev = skater_season_features(prev_mp, None, record.get('prev_club'), False) if prev_mp is not None else None
        prev2 = skater_season_features(prev2_mp, None, record.get('prev2_club'), False)             if prev2_mp is not None else None
        return {'cur': cur, 'prev': prev, 'prev2': prev2}
    if isinstance(record.get('features'), dict):
        return {'cur': record['features'], 'prev': record.get('prev'), 'prev2': record.get('prev2')}
    return None


def _record_goalie_features(record):
    if isinstance(record.get('goalie_features'), dict):
        return record['goalie_features']
    if isinstance(record.get('metrics'), dict):
        return record['metrics']
    if all(k in record for k in ('gsaa', 'sv_shrink_pooled', 'sv_above_x', 'rebound_diff_pg', 'wk_gs')):
        return {k: record.get(k) for k in ('gsaa', 'sv_shrink_pooled', 'sv_above_x', 'rebound_diff_pg', 'wk_gs')}
    if any(k in record for k in ('cur_mp', 'prev_mp', 'prev2_mp')):
        return goalie_features_from_seasons(record.get('cur_mp'), record.get('prev_mp'), record.get('prev2_mp'),
                                            record.get('cur_nhl'), record.get('prev_nhl'), record.get('prev2_nhl'),
                                            record.get('gp', 0), record.get('start', 82.2))
    return None


def estimate_groups(record):
    """Compute Centre Ice groups from an offline raw-stat record -> (groups | None, reason).

    Skater record: `{role: 'F'|'D', gp, start, cur, prev?, prev2?}` where the season dicts are what
    `skater_season_features` returns (or `cur_mp`/`prev_mp`/`prev2_mp` raw compact MoneyPuck rows + `edge` +
    `cur_club`/...).  Goalie record: `{role: 'G', gp, start, gsaa, sv_shrink_pooled, sv_above_x,
    rebound_diff_pg, wk_gs}` (or `cur_mp`/`prev_mp` + `cur_nhl`/`prev_nhl`, or `goalie_features`).
    Returns (groups, reason) with groups None when no usable raw statistics are there.  No network.
    """
    if not isinstance(record, dict):
        return None, 'no player record was given'
    role = record.get('role')
    if role not in ('F', 'D', 'G'):
        pos = record.get('pos') or record.get('position')
        role = ROLE_OF_POS.get(pos) if isinstance(pos, str) else None
    if role not in ('F', 'D', 'G'):
        return None, 'the player kind must be F, D or G'
    start = _num(record.get('start', 82.2))
    try:
        if role == 'G':
            features = _record_goalie_features(record)
            gp = _num(record.get('gp', (features or {}).get('gp', 0)))
            if features is None:
                if gp <= 0:
                    g0 = _MODEL['goalie']['global']
                    groups = {g: int(round(start + g0['prior_offsets'][g])) for g in GOALIE_GROUPS}
                    return groups, ''
                return None, 'no MoneyPuck.com goalie statistics'
            if record.get('picked'):
                groups, _ovr, reason, _picked = _predict_goalie(
                    features, start, gp, True, record.get('groups'), record.get('ovr'))
                if groups:
                    return groups, reason
            groups, _ovr, reason, _picked = _predict_goalie(features, start, gp)
            if groups is None:
                return None, reason
            return groups, ''
        feats = _record_skater_features(record)
        if feats is None:
            return None, 'no MoneyPuck.com skater statistics'
        rec = {'role': role, 'gp': _num(record.get('gp')), 'start': start,
               'cur': feats.get('cur'), 'prev': feats.get('prev'), 'prev2': feats.get('prev2')}
        if record.get('picked') and isinstance(record.get('groups'), dict)                 and set(record['groups']) == set(SKATER_GROUPS):
            return {g: max(1, min(99, int(round(_num(record['groups'][g]))))) for g in SKATER_GROUPS},                 'set by hand; kept as it is'
        groups, _ovr, _formula = _predict_skater(rec)
        return groups, ''
    except (KeyError, TypeError, ValueError, ZeroDivisionError, EditError) as err:
        return None, f'raw statistics could not be used ({err})'


def _mp_players(data, year, kind):
    mp = data.get('moneypuck') if isinstance(data, dict) else None
    seasons = mp.get('seasons') if isinstance(mp, dict) else None
    if not isinstance(seasons, dict) or year is None:
        return {}
    body = (seasons.get(str(year)) or {}).get(kind)
    if isinstance(body, dict):
        if isinstance(body.get('players'), dict):
            return body['players']
        if not any(k in body for k in ('season', 'players')) and all(isinstance(v, dict) for v in body.values()):
            return body
    return {}


def _mp_years(data):
    mp = data.get('moneypuck') if isinstance(data, dict) else None
    years = mp.get('years') if isinstance(mp, dict) else None
    out = []
    if isinstance(years, list):
        for y in years[:3]:
            try:
                out.append(int(y))
            except (TypeError, ValueError):
                pass
    if out:
        return out
    ratings = data.get('ratings') if isinstance(data, dict) else None
    for s in (ratings.get('seasons') if isinstance(ratings, dict) else []) or []:
        try:
            out.append(int(s) // 10000)
        except (TypeError, ValueError):
            pass
    return out[:3]


def _season_label(year):
    if year is None:
        return ''
    try:
        y = int(year)
    except (TypeError, ValueError):
        return ''
    return f'{y}-{str(y + 1)[-2:]}'



# --- AHL raw-stat model (AHL hockeytech feed; constants in centre_ice_model.py) -------------------------------------
_AHL_MODEL = _MODEL['ahl']


def _ahl_minutes_value(row):
    value = row.get('minutes_played') if isinstance(row, dict) else None
    if isinstance(value, str) and ':' in value:
        try:
            parts = [int(x) for x in value.strip().split(':')]
        except ValueError:
            return 0.0
        if len(parts) == 2:
            return parts[0] + parts[1] / 60.0
        if len(parts) == 3:
            return parts[0] * 60.0 + parts[1] + parts[2] / 60.0
        return 0.0
    return _num(value)


def _ahl_pick_rows(rows):
    """Pick the seasons an AHL player is rated from: current + prior, else the newest prior with enough games."""
    rows = (list(rows) + [None, None, None])[:3]

    def gp(r):
        return _num(r.get('games_played')) if isinstance(r, dict) else 0.0
    if gp(rows[0]) > _AHL_MODEL['low_gp_threshold']:
        return rows, tuple(_AHL_MODEL['season_weights'])
    if gp(rows[1]) > _AHL_MODEL['low_gp_threshold']:
        return [None, rows[1], rows[2]], (0.0, 1.0, 0.0)
    if gp(rows[2]) > _AHL_MODEL['low_gp_threshold']:
        return [None, None, rows[2]], (0.0, 0.0, 1.0)
    return None, None


def ahl_skater_features(rows, weights=None):
    """Blended AHL skater features from compact season rows [current, prior, prior2] -> dict or None."""
    weights = weights or _AHL_MODEL['season_weights']
    avail = [(r, w) for r, w in zip(rows, weights)
             if isinstance(r, dict) and _num(r.get('games_played')) > 0 and w > 0]
    if not avail:
        avail = [(r, 1.0) for r in rows if isinstance(r, dict) and _num(r.get('games_played')) > 0]
    if not avail:
        return None
    tot = sum(w for _r, w in avail)
    avail = [(r, w / tot) for r, w in avail]
    gp = sum(w * _num(r.get('games_played')) for r, w in avail)
    if gp <= 0:
        return None
    goals = sum(w * _num(r.get('goals')) for r, w in avail)
    assists = sum(w * _num(r.get('assists')) for r, w in avail)
    shots = sum(w * _num(r.get('shots')) for r, w in avail)
    pp = sum(w * _num(r.get('power_play_goals')) for r, w in avail)
    pm = sum(w * _num(r.get('plus_minus')) for r, w in avail)
    pim = sum(w * _num(r.get('penalty_minutes')) for r, w in avail)
    return {'gpg': goals / gp, 'apg': assists / gp, 'ppg': (goals + assists) / gp, 'spg': shots / gp,
            'ppgp': pp / gp, 'pmpg': pm / gp, 'pimpg': pim / gp,
            'shpct': (goals + 0.09 * 80) / (shots + 80), 'gp': math.log1p(gp), '_gp': gp}


def ahl_goalie_features(rows, weights=None):
    """Blended AHL goalie features (shrunk save %, GAA and win rate, workload) -> dict or None."""
    spec = _AHL_MODEL['goalie']
    weights = weights or _AHL_MODEL['season_weights']
    avail = [(r, w) for r, w in zip(rows, weights)
             if isinstance(r, dict) and _num(r.get('games_played')) > 0 and w > 0]
    if not avail:
        avail = [(r, 1.0) for r in rows if isinstance(r, dict) and _num(r.get('games_played')) > 0]
    if not avail:
        return None
    tot = sum(w for _r, w in avail)
    avail = [(r, w / tot) for r, w in avail]
    gp = sum(w * _num(r.get('games_played')) for r, w in avail)
    if gp <= 0:
        return None
    saves = sum(w * _num(r.get('saves')) for r, w in avail)
    shots = sum(w * _num(r.get('shots_against', r.get('shots'))) for r, w in avail)
    ga = sum(w * _num(r.get('goals_against')) for r, w in avail)
    wins = sum(w * _num(r.get('wins')) for r, w in avail)
    so = sum(w * _num(r.get('shutouts')) for r, w in avail)
    mins = sum(w * _ahl_minutes_value(r) for r, w in avail)
    ks = spec['sv_shrink_shots']
    sv = (saves + spec['sv_prior'] * ks) / (shots + ks) if shots + ks > 0 else spec['sv_prior']
    km = spec['gaa_shrink_minutes']
    gaa = (ga * 60.0 + spec['gaa_prior'] * km) / (mins + km) if mins + km > 0 else spec['gaa_prior']
    kw = spec['win_shrink_gp']
    winpct = (wins + spec['win_prior'] * kw) / (gp + kw) if gp + kw > 0 else spec['win_prior']
    return {'sv': sv, 'gaa': gaa, 'winpct': winpct, 'gp': math.log1p(gp),
            'shots_pg': shots / gp, 'so_pg': so / gp, '_gp': gp}


def _ahl_target(feats, features, stats, weights, spec, start):
    zf = {}
    for i, key in enumerate(features):
        mu, sd = _num(stats['mu'][i]), _num(stats['sd'][i]) or 1.0
        zf[key] = _clip_float((_num(feats.get(key)) - mu) / sd, -4.0, 4.0)
    score = sum(_num(weights.get(k)) * zf.get(k, 0.0) for k in features)
    sd = _num(stats.get('score_sd')) or 1.0
    z = _clip_float((score - _num(stats.get('score_mu'))) / sd, -spec['z_clip'], spec['z_clip'])
    target = spec['base'] + spec['scale'] * z
    gp = _num(feats.get('_gp'))
    w = min(1.0, gp / spec['gp_shrink']) if spec['gp_shrink'] > 0 else 1.0
    target = float(start) + w * (target - float(start))
    return zf, target, w, z


def _ahl_groups(zf, target, facets, group_weights, role):
    y = max(40, min(99, int(math.floor(target + 0.5))))
    offs = {g: sum(_num(coef) * zf.get(feat, 0.0) for feat, coef in (facets.get(g) or {}).items())
            for g in group_weights}
    mean_o = sum(group_weights[g] * offs[g] for g in group_weights) / 100.0
    raw = {g: max(1, min(99, int(math.floor(y - 0.3 + offs[g] - mean_o + 0.5)))) for g in group_weights}
    order = GOALIE_GROUPS if role == 'G' else SKATER_GROUPS
    groups = {g: raw[g] for g in order}
    return groups, overall_of(role, groups)


def _predict_ahl_skater(role, start, rows, weights=None):
    feats = ahl_skater_features(rows, weights)
    if feats is None:
        return None
    spec = _AHL_MODEL['skater']
    zf, target, w, z = _ahl_target(feats, spec['features'], spec['stats'][role], spec['weights'][role], spec, start)
    groups, overall = _ahl_groups(zf, target, spec['facets'][role], ROLE_WEIGHTS[role], role)
    return groups, overall, {'gp': feats['_gp'], 'target': target, 'weight': w, 'z': z}


def _predict_ahl_goalie(start, rows, weights=None):
    feats = ahl_goalie_features(rows, weights)
    if feats is None:
        return None
    spec = _AHL_MODEL['goalie']
    zf, target, w, z = _ahl_target(feats, spec['features'], spec['stats'], spec['weights'], spec, start)
    groups, overall = _ahl_groups(zf, target, spec['facets'], ROLE_WEIGHTS['G'], 'G')
    return groups, overall, {'gp': feats['_gp'], 'target': target, 'weight': w, 'z': z}


def _ahl_stats_index(data):
    ahl = data.get('ahl_stats') if isinstance(data, dict) else None
    if not isinstance(ahl, dict):
        return [], {}, []
    seasons, by_season = [], {}
    for raw_sid in ahl.get('seasons') or []:
        try:
            sid = int(raw_sid)
        except (TypeError, ValueError):
            continue
        if sid in by_season:
            continue
        seasons.append(sid)
        season_rows = (ahl.get('players') or {}).get(str(sid)) or {}
        idx = {}
        for kind, goalie in (('skaters', False), ('goalies', True)):
            body = season_rows.get(kind) if isinstance(season_rows, dict) else None
            rows = body.get('players') if isinstance(body, dict) else body
            if isinstance(rows, dict):
                rows = list(rows.values())
            if not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict):
                    continue
                name = row.get('name')
                if not isinstance(name, str) or not name.strip():
                    continue
                grp = 'G' if goalie else ('D' if str(row.get('position') or '').upper() == 'D' else 'F')
                idx.setdefault((update.norm(name), grp), []).append(row)
        by_season[sid] = idx
    teams = ahl.get('teams') if isinstance(ahl.get('teams'), list) else []
    return seasons, by_season, teams


def _ahl_club_codes(world, teams):
    from .sources import AHL_NAMES
    names = {}
    for n in range(37, 69):
        fn = getattr(world, 'team_name', None)
        if not callable(fn):
            continue
        try:
            nm = fn(n)
        except Exception:
            continue
        if isinstance(nm, str) and nm.strip():
            names[update.norm(nm)] = n
    out = {}
    for t in teams if isinstance(teams, list) else []:
        if not isinstance(t, dict):
            continue
        club = t.get('name')
        code = t.get('code') or t.get('team_code')
        if not isinstance(club, str) or not code:
            continue
        town = next((g for a, g in AHL_NAMES.items() if club.startswith(a)), None)
        n = names.get(update.norm(town)) if town else max(
            ((len(name), n) for name, n in names.items() if update.norm(club).startswith(name)), default=(0, None))[1]
        if n is not None:
            out.setdefault(n, set()).add(str(code).upper())
    return out


def _ahl_match_row(index, name, grp, pos, club, club_codes):
    cands = list(index.get((update.norm(name) if isinstance(name, str) else '', grp), ()))
    if not cands:
        return None, ''
    if len(cands) > 1:
        wanted = club_codes.get(club) or set()
        if wanted:
            same = [r for r in cands if str(r.get('team_code') or '').upper() in wanted]
            if same:
                cands = same
    if len(cands) > 1 and grp == 'F':
        exact = [r for r in cands if str(r.get('position') or '').upper() == str(pos or '').upper()]
        if exact:
            cands = exact
    if len(cands) == 1:
        return cands[0], ''
    return None, 'more than one AHL player has this name'


def plan_estimated(world, placed, data, bases=None, edited=None):
    """Plan the Centre Ice raw-stat engine against `world` without changing it -> FeedPlan shape.  docs/CORE24.md.

    Every rated player on an NHL club (1-32) is rated with the calibrated MoneyPuck.com + NHL Edge + NHL.com model;
    every rated player on an AHL club (37-68) is rated with the AHL hockeytech raw-stat model.  Players outside
    those leagues (ECHL, European, junior, legacy, free agents) stay untouched and are counted as `outside`, not as
    skipped rows.  `placed`: {world player id: (NHL real player dict, team number)} like update.Run.place (or a real
    dict alone).  `data`: sources.gather(...) output with 'nhl', 'stats', 'ratings', 'moneypuck' and 'ahl_stats'.
    `bases`: per-player {start, prior_g, written, ...} or legacy [prior, written] pairs.  No network.
    """
    data = data or {}
    placed = placed or {}
    bases = bases if isinstance(bases, dict) else {}
    edited = set(edited or ())
    years = _mp_years(data)
    ratings = data.get('ratings') if isinstance(data.get('ratings'), dict) else {}
    club_players = ratings.get('players') if isinstance(ratings.get('players'), dict) else {}
    edge_all = ratings.get('edge') if isinstance(ratings.get('edge'), dict) else {}
    club_seasons = list(ratings.get('seasons') or [])
    ahl_seasons, ahl_by_season, ahl_teams = _ahl_stats_index(data)
    ahl_club_codes = _ahl_club_codes(world, ahl_teams)
    codes = getattr(world, 'CODES', CODES)
    rated = getattr(world, 'rated', None)
    rated = rated if isinstance(rated, dict) else {}
    world_ids = sorted(rated) if rated else sorted(placed)
    out_rows, outside, total = [], 0, 0
    for w in world_ids:
        if rated and w not in rated:
            continue
        total += 1
        entry = placed.get(w)
        if isinstance(entry, (tuple, list)) and len(entry) == 2 and isinstance(entry[0], dict):
            p, number = entry
        elif isinstance(entry, dict):
            p, number = entry, None
        else:
            p, number = None, None
        try:
            pos = world.position(w)
        except Exception:
            pos = (p or {}).get('pos') or (p or {}).get('position') or 'C'
        try:
            full_group = world.group(w)
        except Exception:
            full_group = 'G' if pos == 'G' else 'D' if pos in ('LD', 'RD', 'D') else 'F'
        grp = full_group if full_group in ('F', 'D', 'G') else (
            'G' if pos == 'G' else 'D' if pos in ('LD', 'RD', 'D') else 'F')
        club_number = number if number is not None else (world.club(w) if hasattr(world, 'club') else None)
        league = ''
        if isinstance(club_number, int) and not isinstance(club_number, bool):
            if 1 <= club_number <= 32:
                league = 'NHL'
            elif 37 <= club_number <= 68:
                league = 'AHL'
        if not league:
            outside += 1
            continue
        try:
            team_name = world.team_name(club_number) if (club_number is not None and hasattr(world, 'team_name')) else ''
        except Exception:
            team_name = ''
        team = codes.get(club_number, '') if club_number is not None else ''
        try:
            style = _style_code(world, w, full_group) if hasattr(world, 'rating') else ''
        except Exception:
            style = ''
        try:
            overall_now = world.overall(w) if hasattr(world, 'overall') else None
        except Exception:
            overall_now = None
        try:
            player_name = world.name(w) if hasattr(world, 'name') else (p or {}).get('name', '')
        except Exception:
            player_name = (p or {}).get('name', '')
        nhl_id = None
        if league == 'NHL' and isinstance(p, dict):
            for key in ('nhl', 'id', 'nhl_id'):
                if isinstance(p.get(key), int) and not isinstance(p.get(key), bool) and p[key] > 0:
                    nhl_id = p[key]
                    break
        base = {
            'id': w, 'nhl_id': nhl_id, 'name': player_name, 'team': team, 'team_name': team_name,
            'position': pos, 'league': league, 'type': style,
            'overall': overall_now, 'new_overall': overall_now, 'groups': {}, 'weeks': [],
            'status': 'skipped', 'confidence': 'low', 'reason': '', 'attrs': [], 'notes': [],
        }
        # Start rating / stored prior / picked rule.
        start = overall_now if isinstance(overall_now, (int, float)) else 82
        base_entry = bases.get(str(w))
        stored_groups, picked, stored_ovr, gp_override = None, False, None, None
        if isinstance(base_entry, dict):
            entry_ok = True
            if 'written' in base_entry:
                try:
                    entry_ok = int(base_entry['written']) == int(round(_num(overall_now)))
                except (TypeError, ValueError):
                    entry_ok = True
            if entry_ok:
                if isinstance(base_entry.get('start'), (int, float)) and not isinstance(base_entry.get('start'), bool):
                    start = int(round(base_entry['start']))
                if isinstance(base_entry.get('prior_g'), dict):
                    stored_groups = base_entry['prior_g']
                elif isinstance(base_entry.get('groups'), dict):
                    stored_groups = base_entry['groups']
                picked = bool(base_entry.get('picked'))
                if isinstance(base_entry.get('ovr'), (int, float)):
                    stored_ovr = int(round(base_entry['ovr']))
                if isinstance(base_entry.get('gp'), (int, float)) and not isinstance(base_entry.get('gp'), bool):
                    gp_override = base_entry['gp']
        elif isinstance(base_entry, (list, tuple)) and len(base_entry) == 2:
            try:
                if int(base_entry[1]) == int(round(_num(overall_now))):
                    start = int(round(_num(base_entry[0], start)))
            except (TypeError, ValueError):
                pass
        if isinstance(p, dict):
            if isinstance(p.get('start'), (int, float)) and not isinstance(p.get('start'), bool):
                start = int(round(p['start']))
            if isinstance(p.get('picked'), bool):
                picked = p['picked']
            if isinstance(p.get('groups'), dict):
                stored_groups = p['groups']
            if isinstance(p.get('ovr'), (int, float)) and not isinstance(p.get('ovr'), bool):
                stored_ovr = int(round(p['ovr']))
            if isinstance(p.get('gp'), (int, float)) and not isinstance(p.get('gp'), bool):
                gp_override = p['gp']
        base['start'] = start
        if picked:
            groups = stored_groups
            want = GOALIE_GROUPS if grp == 'G' else SKATER_GROUPS
            if isinstance(groups, dict) and set(groups) == set(want):
                groups = {g: max(1, min(99, int(round(_num(groups[g]))))) for g in want}
            else:
                groups = None
            if groups:
                ovr = int(round(_num(stored_ovr if stored_ovr is not None else overall_now,
                                     overall_of(grp, groups))))
                base.update(status='skipped', confidence='low', reason='set by hand; kept as it is',
                            groups=groups, weeks=[ovr], new_overall=ovr, attrs=[],
                            notes=['set by hand; kept as it is'])
            else:
                base.update(status='skipped', confidence='low', reason='set by hand; kept as it is', notes=[])
            out_rows.append(base)
            continue
        notes = []
        if league == 'NHL':
            if nhl_id is None or not isinstance(p, dict):
                base.update(status='skipped', confidence='low', reason='not on an NHL list today; prior rating kept')
                out_rows.append(base)
                continue
            pid = str(nhl_id)
            kind = 'goalies' if grp == 'G' else 'skaters'
            cur_mp = _mp_players(data, years[0] if len(years) > 0 else None, kind).get(pid)
            prev_mp = _mp_players(data, years[1] if len(years) > 1 else None, kind).get(pid)
            prev2_mp = _mp_players(data, years[2] if len(years) > 2 else None, kind).get(pid)
            edge = edge_all.get(pid) if grp != 'G' else None
            by = club_players.get(pid) if isinstance(club_players.get(pid), dict) else {}
            club_rows = []
            for i, yr in enumerate(years[:3]):
                row = None
                if i < len(club_seasons):
                    try:
                        row = by.get(int(club_seasons[i])) or by.get(str(int(club_seasons[i])))
                    except (TypeError, ValueError):
                        row = by.get(club_seasons[i])
                if row is None and yr is not None:
                    try:
                        row = by.get(int(yr) * 10000 + int(yr) + 1)
                    except (TypeError, ValueError):
                        row = None
                club_rows.append(row if isinstance(row, dict) else None)
            while len(club_rows) < 3:
                club_rows.append(None)
            if gp_override is not None:
                gp = _num(gp_override)
            elif cur_mp is not None:
                gp = _num(cur_mp.get('games_played'))
            elif club_rows[0] is not None:
                gp = _num(club_rows[0].get('gamesPlayed'))
            else:
                gp = 0.0
            reason_text = ''
            if grp == 'G':
                if cur_mp is None and prev_mp is None and prev2_mp is None:
                    base.update(status='skipped', confidence='low',
                                reason='no MoneyPuck.com goalie statistics; prior rating kept')
                    out_rows.append(base)
                    continue
                features = goalie_features_from_seasons(cur_mp, prev_mp, prev2_mp, club_rows[0], club_rows[1],
                                                        club_rows[2], gp, start)
                groups, ovr, why, _picked = _predict_goalie(features, start, gp)
                if groups is None:
                    base.update(status='skipped', confidence='low',
                                reason=(why or 'no usable MoneyPuck.com goalie statistics; prior rating kept'))
                    out_rows.append(base)
                    continue
                confidence = 'low' if gp < GOALIE_GP_GATE or cur_mp is None else 'high'
                if gp < GOALIE_GP_GATE:
                    notes.append(f'few games played ({int(gp)}); low confidence')
                if why and why not in notes:
                    notes.append(why)
                if cur_mp is None:
                    notes.append('no current-season MoneyPuck.com goalie statistics')
                if prev_mp is None and cur_mp is not None:
                    notes.append('no prior-season MoneyPuck.com goalie statistics')
                reason_text = '; '.join(notes)
            else:
                if cur_mp is None and prev_mp is None and prev2_mp is None:
                    base.update(status='skipped', confidence='low',
                                reason='no MoneyPuck.com skater statistics; prior rating kept')
                    out_rows.append(base)
                    continue
                cur_feat = skater_season_features(cur_mp, edge, club_rows[0], True)
                prev_feat = skater_season_features(prev_mp, None, club_rows[1], False) if prev_mp is not None else None
                prev2_feat = skater_season_features(prev2_mp, None, club_rows[2], False) if prev2_mp is not None else None
                card = {key: world.rating(w, tag) for key, tag in players.tags(full_group).items()}
                groups, ovr, _formula = _predict_skater(
                    {'role': grp, 'gp': gp, 'start': start, 'cur': cur_feat, 'prev': prev_feat, 'prev2': prev2_feat,
                     'card_skate': card_groups(full_group, card, pos).get('skate')})
                missing_edge = not isinstance(edge, dict) or edge.get('speed') is None
                confidence = 'low' if (gp <= SKATER_PRIOR_GP or missing_edge or cur_mp is None) else 'high'
                if gp <= SKATER_PRIOR_GP:
                    notes.append(f'few games played ({int(gp)}); previous-season/start kept')
                if missing_edge:
                    notes.append('no NHL Edge numbers; skating kept from the card')
                if cur_mp is None:
                    notes.append('no current-season MoneyPuck.com statistics; prior season used')
                if prev_mp is None and cur_mp is not None:
                    notes.append('no prior-season MoneyPuck.com statistics')
                reason_text = '; '.join(notes)
        else:
            # AHL: match the game player to the AHL hockeytech stats by normalised name + position, team when needed.
            rows = []
            ambiguous = ''
            for sid in ahl_seasons[:3]:
                row, why = _ahl_match_row(ahl_by_season.get(sid) or {}, player_name, grp, pos, club_number,
                                          ahl_club_codes)
                rows.append(row)
                if why and not ambiguous:
                    ambiguous = why
            if not ahl_seasons:
                base.update(status='skipped', confidence='low',
                            reason='no AHL statistics were loaded; prior rating kept')
                out_rows.append(base)
                continue
            if not any(isinstance(r, dict) for r in rows):
                base.update(status='skipped', confidence='low',
                            reason=(ambiguous + '; prior rating kept' if ambiguous
                                    else 'no AHL statistics found for this player; prior rating kept'))
                out_rows.append(base)
                continue
            selected, weights = _ahl_pick_rows(rows)
            if selected is None:
                base.update(status='skipped', confidence='low',
                            reason='few AHL games or no usable AHL statistics; prior rating kept')
                out_rows.append(base)
                continue
            if grp == 'G':
                predicted = _predict_ahl_goalie(start, selected, weights)
                if predicted is None:
                    base.update(status='skipped', confidence='low',
                                reason='no usable AHL goalie statistics; prior rating kept')
                    out_rows.append(base)
                    continue
                groups, ovr, info = predicted
                confidence = 'high' if info['gp'] >= GOALIE_GP_GATE and rows[0] is not None else 'low'
                if rows[0] is None:
                    notes.append('no or too few current-season AHL games; previous season used')
                if info['gp'] < GOALIE_GP_GATE:
                    notes.append(f"few AHL games played ({int(round(info['gp']))}); anchored to prior rating")
            else:
                predicted = _predict_ahl_skater(grp, start, selected, weights)
                if predicted is None:
                    base.update(status='skipped', confidence='low',
                                reason='no usable AHL skater statistics; prior rating kept')
                    out_rows.append(base)
                    continue
                groups, ovr, info = predicted
                confidence = 'high' if rows[0] is not None and _num((rows[0] or {}).get('games_played')) > 3 \
                    and info['gp'] >= 8 else 'low'
                if rows[0] is None:
                    notes.append('no or too few current-season AHL games; previous season used')
                if info['gp'] < 8:
                    notes.append(f"few AHL games played ({int(round(info['gp']))}); anchored to prior rating")
            reason_text = '; '.join(notes)
        base['groups'] = groups
        base['new_overall'] = int(ovr)
        base['weeks'] = [int(ovr)]
        base['confidence'] = confidence
        reason = reason_text
        tags = players.tags(full_group)
        current_attrs = {key: world.rating(w, tag) for key, tag in tags.items()}
        target_attrs, labels = attribute_targets(full_group, pos, groups, current_attrs)
        changed = []
        for key, value in target_attrs.items():
            old = current_attrs[key]
            if old != value:
                changed.append({'key': key, 'label': labels[key], 'old': old, 'new': value})
        if changed or overall_now != int(ovr):
            base['status'] = 'change'
            base['reason'] = reason if confidence == 'low' else ''
            base['attrs'] = changed
        else:
            base['status'] = 'same'
            base['reason'] = 'the roster matches these ratings already'
            base['attrs'] = []
        if reason:
            notes = [reason] + [n for n in notes if n != reason]
        if w in edited:
            notes.append('you changed this player by hand in this roster; tick him off to leave him alone')
        base['notes'] = notes
        out_rows.append(base)
    counts = {'change': 0, 'same': 0, 'skipped': 0, 'unmatched': 0,
              'outside': outside, 'total': total, 'nhl_ahl': len(out_rows)}
    for row in out_rows:
        if row['status'] in counts:
            counts[row['status']] += 1
    unmatched = [r for r in out_rows if r['status'] == 'unmatched']
    plan_notes = []
    if counts['skipped']:
        plan_notes.append(f"{counts['skipped']} NHL/AHL player{'s' if counts['skipped'] != 1 else ''} left "
                          'unchanged (low confidence).')
    if outside:
        plan_notes.append(f"{outside} player{'s' if outside != 1 else ''} outside the model scope (ECHL, European, "
                          'junior, legacy, free agents) left unchanged.')
    plan_notes.append('Estimated from MoneyPuck.com, NHL Edge, NHL.com and AHL stats; '
                      'an approximation, not an exact reproduction.')
    return {
        'rows': out_rows, 'counts': counts, 'unmatched': unmatched, 'notes': plan_notes,
        'feed': {'season': _season_label(years[0] if years else None), 'weeks': [],
                 'source': 'MoneyPuck.com, NHL Edge, NHL.com, AHL', 'row_count': len(out_rows),
                 'total_rows': total, 'outside': outside, 'warning_count': 0, 'warnings': []},
    }


def _profile_gaps(current, keys, offsets, group_of, keep):
    """{attr: kept gap} from the card values in `current` for `keys`, each gap measured from its group's mean."""
    if not keep or not isinstance(current, dict):
        return {}
    base = {}
    for key in keys:
        value = current.get(key)
        if _is_int(value) and 1 <= value <= 99:
            base[key] = value - offsets[key]
    by_group = {}
    for key, value in base.items():
        by_group.setdefault(group_of[key], []).append(value)
    gaps = {}
    for name, values in by_group.items():
        keys_in = [key for key in base if group_of[key] == name]
        if len(keys_in) < 2:
            continue
        mean = sum(values) / len(values)
        g = {key: base[key] - mean for key in keys_in}
        # Cap each gap, then re-centre so the gaps still add up to zero (the group mean must not move); a few
        # rounds settle it, and the settled gaps are inside the cap, so a second pass reads back the same gaps.
        for _ in range(20):
            g = {key: max(-PROFILE_MAX_GAP, min(PROFILE_MAX_GAP, v)) for key, v in g.items()}
            shift = sum(g.values()) / len(g)
            if abs(shift) < 1e-9:
                break
            g = {key: v - shift for key, v in g.items()}
        for key, v in g.items():
            gaps[key] = keep * v
    return gaps


def attribute_targets(group, pos, groups, current=None, keep=None):
    """{card attribute: target value} for a player of `group` at `pos` from the row's groups (ESTIMATED).

    `current`: the player's card attributes before the change ({key: value}); with it, each attribute keeps
    `keep` (default PROFILE_KEEP) of its gap from its group's mean, so the player's profile survives the update.
    Without it (or with keep 0) the mapping is the flat group + offset of 0.1.24."""
    keep = PROFILE_KEEP if keep is None else keep
    raw = {}
    if group == 'G':
        keys = [key for key in GOALIE_ATTR_OFFSET if key != 'vision']
        gaps = _profile_gaps(current, keys, GOALIE_ATTR_OFFSET, _GOALIE_ATTR_GROUP, keep)
        for key in keys:
            raw[key] = _clip_attr(_round_half_up(groups[_GOALIE_ATTR_GROUP[key]] + GOALIE_ATTR_OFFSET[key]
                                                 + gaps.get(key, 0.0)))
        vision = VISION_MIX * groups['reflex'] + (1 - VISION_MIX) * groups['control']
        vision_gap = 0.0
        if keep and isinstance(current, dict) and _whole(current.get('vision'), 1, 99):
            card = {}
            for key in keys:
                if _whole(current.get(key), 1, 99):
                    card.setdefault(_GOALIE_ATTR_GROUP[key], []).append(current[key] - GOALIE_ATTR_OFFSET[key])
            if card.get('reflex') and card.get('control'):
                mix = (VISION_MIX * sum(card['reflex']) / len(card['reflex'])
                       + (1 - VISION_MIX) * sum(card['control']) / len(card['control']))
                vision_gap = keep * max(-PROFILE_MAX_GAP, min(PROFILE_MAX_GAP, current['vision'] - mix))
        raw['vision'] = _clip_attr(_round_half_up(vision + vision_gap))
    else:
        keys = [key for key in SKATER_ATTR_OFFSET if not (key == 'faceoffs' and pos != 'C')]
        gaps = _profile_gaps(current, keys, SKATER_ATTR_OFFSET, _SKATER_ATTR_GROUP, keep)
        for key in keys:
            raw[key] = _clip_attr(_round_half_up(groups[_SKATER_ATTR_GROUP[key]] + SKATER_ATTR_OFFSET[key]
                                                 + gaps.get(key, 0.0)))
    labels = {key: label for _title, names in players.card(group) for key, label in names}
    order = [key for _title, names in players.card(group) for key, _label in names]
    return {key: raw[key] for key in order if key in raw}, labels


def _style_code(world, w, group):
    styles = players.GOALIE_TYPES if group == 'G' else players.TYPES
    return styles.get(world.rating(w, 'QgFs'), ('', ''))[0]


