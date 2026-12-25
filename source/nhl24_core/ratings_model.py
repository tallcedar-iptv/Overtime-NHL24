"""Ratings presets: the Centre Ice preset (centre_ice.plan_estimated, unchanged) and the configurable `realistic`
model built beside it.  docs/RATINGS_MODEL.md.

Why a second model
------------------
The Centre Ice preset is a regression fitted to reproduce one Centre Ice ratings snapshot: its constants were tuned
so its output matches that snapshot, and every group leans on the player's stored rating (`start`) as one of its
terms.  That makes it a good copy of ratings people like, but it is hard to change on purpose: the weights double
count (goals per game *and* per 60, xG per game *and* per 60, points, assists and primary assists together), there is
no age, centres and wingers are one pool, only one prior season counts, and the league means and spreads are frozen
at the calibration season.

The `realistic` model keeps what was good (the proven overall formula, the group-to-card mapping, the drop cap) and
rebuilds the step from stats to groups so each part is a named, tunable setting:

1. **Seasons, Marcel style.**  Up to three NHL seasons, each weighted by recency x ice time (`seasons.recency`,
   default 1.0 / 0.55 / 0.3), so a full previous season counts more than ten games of this one.
2. **Reliability shrinkage per stat.**  Each rate is pulled toward the position's league average by
   `K / (minutes + K)`, with its own `K` (`reliability`): shooting talent (goals above xG per shot) needs far more
   ice time to trust than hits per 60 does.  Numbers are not double counted: each group uses a short list of
   distinct inputs (`groups`).
3. **League re-fitted every run.**  Means and spreads come from this run's NHL players at the same position
   (centres, wingers, defencemen separately), so the model follows the league as it changes (scoring up or down,
   new Edge tracking) instead of staying at the season it was calibrated on.  With too few peers it falls back to
   the Centre Ice preset's constants.
4. **Age.**  A small, per-group age curve (`age`): skating peaks young and fades first, shooting and hands peak
   mid-20s, hockey sense holds longest.  `age.weight` scales it (0 turns it off).
5. **Same scale as the Centre Ice preset.**  The stat score is turned into a rating on the scale of the Centre Ice
   preset's groups for the same players in the same run (their mean and spread per position and group), so the two
   presets can be compared number for number and the realistic one does not inflate or deflate the league.
6. **Credibility blend with the card.**  The stat rating is blended with the player's current card group by
   `minutes / (minutes + prior.K[group])`.  Skating with Edge numbers is trusted quickly; defence, which the public
   numbers measure worst, keeps most of the card unless a player has several full seasons of evidence.
7. **Caps, then the card.**  The overall moves at most `caps.rise` up / `caps.drop` down from the start rating,
   the groups move with it, and the card is written with each player's attribute profile kept
   (centre_ice.attribute_targets with the card).

Scope: NHL skaters.  Goalies and AHL players keep the Centre Ice preset's rows in this version.  Every row the
realistic model changes carries `baseline_groups` / `baseline_overall` (the Centre Ice preset's answer) so the
preview can show both.  No network, no I/O, stdlib only.
"""
import copy
import math

from . import centre_ice as ci
from . import players

PRESETS = ('centre_ice', 'realistic')
DEFAULT_PRESET = 'centre_ice'
LABELS = {'centre_ice': 'Calibrated', 'realistic': 'Realistic (beta)'}

# Every number below is a setting: plan(..., config=...) takes a dict with the same keys (partial is fine) and
# merges it over these defaults, so a preset can be tuned or saved without code changes.
REALISTIC = {
    'seasons': {'recency': [1.0, 0.55, 0.3], 'min_minutes': 60.0},
    # minutes of ice time at which a rate is trusted half way (league average gets the other half)
    'reliability': {
        'goals60': 900, 'xg60': 350, 'shots60': 250, 'shooting_talent': 2500,
        'primary_assists60': 700, 'secondary_assists60': 1500, 'points60': 650,
        'xgfor60': 500, 'xgagainst60_neg': 800, 'onice_xg_pct': 800, 'corsi_pct': 500,
        'hits60': 150, 'pim60': 400, 'blocks60': 250, 'takeaways60': 600, 'giveaways60_neg': 600,
        'dzone_share_mp': 400, 'faceoff_pct': 400, 'toi_g': 120,
        'speed': 60, 'bursts60': 200, 'shot': 120, 'avgshot': 120,
    },
    # group -> {feature: weight} per position (C centres, W wingers, D defencemen); weights are relative
    'groups': {
        'C': {
            'shoot': {'xg60': 0.30, 'goals60': 0.20, 'shots60': 0.15, 'shooting_talent': 0.15, 'shot': 0.12,
                      'avgshot': 0.08},
            'puck': {'primary_assists60': 0.45, 'secondary_assists60': 0.10, 'xgfor60': 0.15, 'toi_g': 0.15,
                     'giveaways60_neg': 0.15},
            'sense': {'xgfor60': 0.30, 'onice_xg_pct': 0.25, 'points60': 0.20, 'toi_g': 0.15, 'takeaways60': 0.10},
            'skate': {'speed': 0.55, 'bursts60': 0.45},
            'physical': {'hits60': 0.60, 'pim60': 0.20, 'blocks60': 0.20},
            'defense': {'xgagainst60_neg': 0.35, 'onice_xg_pct': 0.15, 'takeaways60': 0.15, 'blocks60': 0.10,
                        'dzone_share_mp': 0.10, 'faceoff_pct': 0.15},
        },
        'W': {
            'shoot': {'xg60': 0.30, 'goals60': 0.20, 'shots60': 0.15, 'shooting_talent': 0.15, 'shot': 0.12,
                      'avgshot': 0.08},
            'puck': {'primary_assists60': 0.45, 'secondary_assists60': 0.10, 'xgfor60': 0.15, 'toi_g': 0.15,
                     'giveaways60_neg': 0.15},
            'sense': {'xgfor60': 0.30, 'onice_xg_pct': 0.25, 'points60': 0.20, 'toi_g': 0.15, 'takeaways60': 0.10},
            'skate': {'speed': 0.55, 'bursts60': 0.45},
            'physical': {'hits60': 0.60, 'pim60': 0.20, 'blocks60': 0.20},
            'defense': {'xgagainst60_neg': 0.40, 'onice_xg_pct': 0.20, 'takeaways60': 0.20, 'blocks60': 0.10,
                        'dzone_share_mp': 0.10},
        },
        'D': {
            'shoot': {'xg60': 0.25, 'shots60': 0.25, 'goals60': 0.10, 'shot': 0.25, 'avgshot': 0.15},
            'puck': {'primary_assists60': 0.40, 'secondary_assists60': 0.10, 'xgfor60': 0.20, 'toi_g': 0.15,
                     'giveaways60_neg': 0.15},
            'sense': {'xgfor60': 0.25, 'onice_xg_pct': 0.25, 'points60': 0.20, 'toi_g': 0.20, 'takeaways60': 0.10},
            'skate': {'speed': 0.55, 'bursts60': 0.45},
            'physical': {'hits60': 0.55, 'blocks60': 0.30, 'pim60': 0.15},
            'defense': {'xgagainst60_neg': 0.40, 'onice_xg_pct': 0.15, 'blocks60': 0.15, 'takeaways60': 0.10,
                        'toi_g': 0.20},
        },
    },
    # per-group shift in league standard deviations by age (age <= first number gets the second); `weight` scales
    'age': {
        'weight': 0.5,
        'curves': {
            'skate': [[22, 0.20], [25, 0.10], [27, 0.0], [29, -0.10], [31, -0.25], [33, -0.40], [99, -0.60]],
            'shoot': [[22, 0.20], [24, 0.10], [28, 0.0], [31, -0.05], [33, -0.15], [99, -0.30]],
            'puck': [[22, 0.20], [25, 0.10], [30, 0.0], [33, -0.05], [99, -0.15]],
            'sense': [[22, 0.15], [25, 0.05], [32, 0.0], [99, -0.10]],
            'physical': [[22, 0.0], [31, 0.0], [99, -0.10]],
            'defense': [[22, -0.05], [31, 0.0], [99, -0.10]],
        },
    },
    # minutes at which the stat rating and the card count equally, by group and position.  Halved from the first
    # guesses (700/800/900/250/500/1800 F, 900/900/1000/250/500/2400 D) after tools/evaluate_presets.py: on the
    # simulated league two to three seasons of stats outweigh a card with EA-sized errors at about half those minutes;
    # every group and the overall rank closer to the truth, on the tuning seeds and on held-out seeds.
    'prior': {
        'K': {
            'F': {'shoot': 350, 'puck': 400, 'sense': 450, 'skate': 125, 'physical': 250, 'defense': 900},
            'D': {'shoot': 450, 'puck': 450, 'sense': 500, 'skate': 125, 'physical': 250, 'defense': 1200},
        },
    },
    'scale': {'soft_cap': 2.2, 'soft_k': 0.5, 'min_peers': 20, 'fallback_sd': 4.5},
    'caps': {'rise': 8, 'drop': 6},
}

_FEATURE_DEFAULT_SD = 1.0
_PCT_FEATURES = {'onice_xg_pct', 'corsi_pct', 'faceoff_pct', 'dzone_share_mp', 'shooting_talent'}
_PER_GAME = {'toi_g'}
_EDGE = {'speed', 'bursts60', 'shot', 'avgshot'}


def config(overrides=None):
    """The realistic defaults with `overrides` merged in (nested dicts merge; other values replace)."""
    out = copy.deepcopy(REALISTIC)

    def merge(dst, src):
        for key, value in (src or {}).items():
            if isinstance(value, dict) and isinstance(dst.get(key), dict):
                merge(dst[key], value)
            else:
                dst[key] = copy.deepcopy(value)
    merge(out, overrides)
    return out


def role_of(position):
    """'C', 'W' or 'D' for a game position."""
    if position in ('D', 'LD', 'RD'):
        return 'D'
    return 'C' if position == 'C' else 'W'


def _soft(z, cap, k):
    if z > cap:
        return cap + (z - cap) * k
    if z < -cap:
        return -cap + (z + cap) * k
    return z


def _age_shift(curve, age):
    if age is None:
        return 0.0
    for limit, shift in curve:
        if age <= limit:
            return float(shift)
    return float(curve[-1][1]) if curve else 0.0


def blend_seasons(seasons, recency):
    """Blend up to three season feature dicts (centre_ice.skater_season_features) into one.

    Rates and shares are weighted by recency x minutes, per-game numbers by recency x games, Edge numbers come from
    the current season only.  Returns (features, exposure minutes)."""
    acc, wsum = {}, {}
    exposure = 0.0
    for i, season in enumerate(seasons[:len(recency)]):
        if not isinstance(season, dict):
            continue
        minutes = ci._num(season.get('_min'))
        gp = ci._num(season.get('_gp'))
        if minutes <= 0:
            continue
        r = float(recency[i])
        exposure += r * minutes
        values = dict(season)
        values['xgagainst60_neg'] = -season['xgagainst60'] if season.get('xgagainst60') is not None else None
        values['giveaways60_neg'] = -season['giveaways60'] if season.get('giveaways60') is not None else None
        for key, value in values.items():
            if key.startswith('_') or value is None or isinstance(value, (tuple, bool)):
                continue
            if key in _EDGE and i != 0:
                continue
            weight = r * (gp if key in _PER_GAME else minutes)
            if weight <= 0:
                continue
            acc[key] = acc.get(key, 0.0) + weight * float(value)
            wsum[key] = wsum.get(key, 0.0) + weight
    return {key: acc[key] / wsum[key] for key in acc if wsum[key] > 0}, exposure


def _league(pool, features):
    """{feature: (mean, sd)} over `pool` (list of (features, exposure)), weighted by exposure."""
    out = {}
    for name in features:
        vals = [(f[name], e) for f, e in pool if name in f]
        tot = sum(e for _v, e in vals)
        if len(vals) < 2 or tot <= 0:
            continue
        mean = sum(v * e for v, e in vals) / tot
        var = sum(e * (v - mean) ** 2 for v, e in vals) / tot
        out[name] = (mean, math.sqrt(var) if var > 0 else _FEATURE_DEFAULT_SD)
    return out


def _fallback_league(role):
    """Centre Ice preset constants for a position when this run has too few peers."""
    stats = ci._MODEL['skater']['roles']['D' if role == 'D' else 'F']['feature_stats']
    return {name: (s['mu'], s['std_sd']) for name, s in stats.items()}


def _shrink(value, exposure, mean, k):
    if k <= 0:
        return value
    return (value * exposure + mean * k) / (exposure + k)


def _group_scores(feats, exposure, league, weights, reliability):
    """{group: weighted mean z-score of its features, or None when none of them is known}."""
    out = {}
    for group, spec in weights.items():
        num = den = 0.0
        for name, w in spec.items():
            if name not in feats or name not in league:
                continue
            mean, sd = league[name]
            value = _shrink(feats[name], exposure, mean, float(reliability.get(name, 0)))
            num += w * (value - mean) / (sd or _FEATURE_DEFAULT_SD)
            den += w
        out[group] = num / den if den > 0 else None
    return out


def _shift_to(role, groups, target):
    """Move every group by the same whole number (inside 1..99) until overall_of equals `target` (or the nearest)."""
    out = dict(groups)
    for _ in range(99):
        ov = ci.overall_of(role, out)
        if ov == target:
            break
        step = 1 if ov < target else -1
        nxt = {g: max(1, min(99, v + step)) for g, v in out.items()}
        if nxt == out:
            break
        out = nxt
    return out


def _player_age(world, w):
    try:
        return players.age(players.birth(world, w))
    except Exception:
        return None


def plan(world, placed, data, bases=None, edited=None, preset=DEFAULT_PRESET, config_overrides=None):
    """Plan the ratings for `preset` -> the same FeedPlan shape as centre_ice.plan_estimated.  No network."""
    base_plan = ci.plan_estimated(world, placed, data, bases=bases, edited=edited)
    if preset != 'realistic':
        return base_plan
    cfg = config(config_overrides)
    recency = cfg['seasons']['recency']
    years = ci._mp_years(data or {})
    ratings = (data or {}).get('ratings') if isinstance((data or {}).get('ratings'), dict) else {}
    edge_all = ratings.get('edge') if isinstance(ratings.get('edge'), dict) else {}
    club_players = ratings.get('players') if isinstance(ratings.get('players'), dict) else {}
    club_seasons = list(ratings.get('seasons') or [])

    # 1. features for every NHL skater the Centre Ice preset rated
    rows = [r for r in base_plan['rows']
            if r.get('league') == 'NHL' and r.get('nhl_id') and r.get('status') in ('change', 'same')
            and r.get('position') != 'G'
            and set(r.get('groups') or {}) == set(ci.SKATER_GROUPS)]
    work = []
    for row in rows:
        pid = str(row['nhl_id'])
        by = club_players.get(pid) if isinstance(club_players.get(pid), dict) else {}
        seasons = []
        for i in range(3):
            mp = ci._mp_players(data, years[i] if i < len(years) else None, 'skaters').get(pid)
            club = None
            if i < len(club_seasons):
                club = by.get(club_seasons[i]) or by.get(str(club_seasons[i]))
            edge = edge_all.get(pid) if i == 0 else None
            seasons.append(ci.skater_season_features(mp, edge, club, i == 0) if mp is not None else None)
        feats, exposure = blend_seasons(seasons, recency)
        if exposure < float(cfg['seasons']['min_minutes']):
            continue
        work.append({'row': row, 'role': role_of(row.get('position')), 'feats': feats, 'exposure': exposure})

    # 2. league means and spreads per position, from this run
    leagues = {}
    for role in ('C', 'W', 'D'):
        names = {n for spec in cfg['groups'][role].values() for n in spec}
        pool = [(x['feats'], x['exposure']) for x in work if x['role'] == role]
        league = _league(pool, names) if len(pool) >= cfg['scale']['min_peers'] else {}
        fallback = _fallback_league(role)
        for name in names:
            if name not in league and name in fallback:
                league[name] = fallback[name]
        leagues[role] = league

    # 3. raw group scores, then their spread per position (to put them on the Centre Ice preset's scale)
    for x in work:
        x['scores'] = _group_scores(x['feats'], x['exposure'], leagues[x['role']], cfg['groups'][x['role']],
                                    cfg['reliability'])
    scale = {}
    for role in ('C', 'W', 'D'):
        kind = 'D' if role == 'D' else 'F'
        mine = [x for x in work if x['role'] == role]
        for group in ci.SKATER_GROUPS:
            s = [x['scores'][group] for x in mine if x['scores'][group] is not None]
            target = [x['row']['groups'][group] for x in mine]
            if len(s) >= cfg['scale']['min_peers'] and len(target) >= cfg['scale']['min_peers']:
                sm = sum(s) / len(s)
                ssd = math.sqrt(sum((v - sm) ** 2 for v in s) / len(s)) or 1.0
                tm = sum(target) / len(target)
                tsd = math.sqrt(sum((v - tm) ** 2 for v in target) / len(target)) or cfg['scale']['fallback_sd']
            else:
                sm, ssd = 0.0, 1.0
                tm = ci._MODEL['skater']['roles'][kind]['groups'][group]['intercept']
                tsd = cfg['scale']['fallback_sd']
            scale[(role, group)] = (sm, ssd, tm, tsd)

    # 4. the card as the prior: each player's groups read back from his card
    for x in work:
        full_group = 'D' if x['role'] == 'D' else 'F'
        tags = players.tags(full_group)
        x['card'] = {key: world.rating(x['row']['id'], tag) for key, tag in tags.items()}
        prior = ci.card_groups(full_group, x['card'], x['row'].get('position'))
        x['card_groups'] = {g: prior.get(g, x['row']['groups'][g]) for g in ci.SKATER_GROUPS}

    # 5. ratings, credibility blend with the card, caps, card attributes
    changed_ids = 0
    for x in work:
        row = x['row']
        w = row['id']
        role, kind = x['role'], ('D' if x['role'] == 'D' else 'F')
        full_group = 'D' if kind == 'D' else 'F'
        card = x['card']
        age = _player_age(world, w)
        groups = {}
        for group in ci.SKATER_GROUPS:
            sm, ssd, tm, tsd = scale[(role, group)]
            score = x['scores'][group]
            p = x['card_groups'][group]
            if score is None:
                groups[group] = p
                continue
            z = _soft((score - sm) / ssd, cfg['scale']['soft_cap'], cfg['scale']['soft_k'])
            z += cfg['age']['weight'] * _age_shift(cfg['age']['curves'].get(group, []), age)
            stat = tm + tsd * z
            k = float(cfg['prior']['K'][kind].get(group, 0))
            c = x['exposure'] / (x['exposure'] + k) if k > 0 else 1.0
            groups[group] = max(1, min(99, ci._round_half_up(p + c * (stat - p))))
        start = row.get('start', row.get('overall') or 82)
        ovr = ci.overall_of(kind, groups)
        capped = max(int(start) - int(cfg['caps']['drop']), min(int(start) + int(cfg['caps']['rise']), ovr))
        if capped != ovr:
            groups = _shift_to(kind, groups, capped)
            ovr = ci.overall_of(kind, groups)
        target_attrs, labels = ci.attribute_targets(full_group, row.get('position'), groups, card)
        attrs = [{'key': k2, 'label': labels[k2], 'old': card[k2], 'new': v}
                 for k2, v in target_attrs.items() if card[k2] != v]
        row['baseline_groups'] = dict(row['groups'])
        row['baseline_overall'] = row.get('new_overall')
        row['model'] = 'realistic'
        row['groups'] = groups
        row['new_overall'] = int(ovr)
        row['weeks'] = [int(ovr)]
        row['attrs'] = attrs
        row['age'] = age
        if attrs or row.get('overall') != int(ovr):
            row['status'] = 'change'
            changed_ids += 1
        else:
            row['status'] = 'same'
            row['reason'] = 'the roster matches these ratings already'
        row['notes'] = list(row.get('notes') or []) + [
            f"Realistic model: overall {int(ovr)} (calibrated preset {row['baseline_overall']})"]

    counts = {'change': 0, 'same': 0, 'skipped': 0, 'unmatched': 0}
    for r in base_plan['rows']:
        if r.get('status') in counts:
            counts[r['status']] += 1
    base_plan['counts'].update(counts)
    base_plan['notes'] = list(base_plan.get('notes') or []) + [
        f'Realistic model (beta) rated {len(work)} NHL skaters; goalies and AHL players use the calibrated preset.']
    base_plan['model'] = 'realistic'
    return base_plan


def compare(plan_rows):
    """Summary of how far the realistic model moved from the Centre Ice preset: for reviewing a preset change."""
    diffs = [r['new_overall'] - r['baseline_overall'] for r in plan_rows
             if r.get('model') == 'realistic' and isinstance(r.get('baseline_overall'), int)]
    if not diffs:
        return {'players': 0}
    absd = sorted(abs(d) for d in diffs)
    return {'players': len(diffs), 'mean_change': sum(diffs) / len(diffs),
            'mean_abs_change': sum(absd) / len(absd), 'median_abs_change': absd[len(absd) // 2],
            'within_2': sum(1 for d in absd if d <= 2) / len(absd), 'max_abs_change': absd[-1]}
