"""Centre Ice ratings in Overtime: the proven overall formula, the ratings model's plan and the attribute mapping.

The overall formula and its role weights are PROVEN against the 799-row Centre Ice snapshot (791 exact,
799 within +/-1).  `plan_estimated` rates every NHL and AHL player of a roster from raw statistics with
`ratings_model` (constants fitted offline; MoneyPuck.com + NHL Edge + NHL.com for NHL players, the AHL hockeytech
feed for AHL players), then maps the groups to NHL 24 card attributes with ESTIMATED offsets (see
SKATER_ATTR_OFFSET and VISION_MIX) and solves them so NHL 24's own overall formula gives the planned overall
(the Franchise invariant).  No rating list is read or imported: not Centre Ice's, not any other.  No network, no UI,
no import-time I/O.  docs/CORE24.md.
"""
import hashlib
import math
import unicodedata

from . import overall, players, ratings_model, update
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
# A card whose overall already matches and whose group means are each within this many points of the model's is left
# alone: the overall solve nudges single attributes by 1 to land the exact overall, which moves a group's mean by up to
# 2.0 on a second pass (measured on 4,500 made-up cards: about 2% of forwards move more than 1.5, nobody more than 2.0).
# A smaller tolerance would rewrite those players on every Check. The cost: a change of 2 or less in the groups with the
# same overall is not written.
PROFILE_SAME_TOLERANCE = 2.0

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



def _num(value, default=0.0):
    if value is None or isinstance(value, bool):
        return default
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default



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


def _years_between(first, now):
    """Whole seasons from the label `first` ('2026-27') to the label `now`; 0 when either is missing."""
    try:
        return max(0, int(str(now)[:4]) - int(str(first)[:4]))
    except (TypeError, ValueError):
        return 0


def base_tag(nhl_id, name):
    """A short stable tag of who a stored base belongs to (his name): a world id the roster update freed and gave to
    another player must not hand him the first player's start.  The NHL.com id is left out on purpose: it is missing
    while a player is in the AHL, and a call-up or demotion must keep his stored start.  Six characters, no personal
    data."""
    text = unicodedata.normalize('NFKD', str(name or ''))
    text = ''.join(ch.lower() for ch in text if ch.isalnum() and not unicodedata.combining(ch))
    return hashlib.sha1(text.encode('utf-8')).hexdigest()[:6]


def _season_label(year):
    if year is None:
        return ''
    try:
        y = int(year)
    except (TypeError, ValueError):
        return ''
    return f'{y}-{str(y + 1)[-2:]}'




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



def _ahl_rows(world, w, name, grp, pos, club, seasons, by_season, club_codes):
    """The player's AHL season rows (newest first, None where he has none) and a reason when a name is ambiguous."""
    rows, ambiguous = [], ''
    for sid in seasons[:3]:
        row, why = _ahl_match_row(by_season.get(sid) or {}, name, grp, pos, club, club_codes)
        rows.append(row)
        if why and not ambiguous:
            ambiguous = why
    return rows, ambiguous


def _bio_of(world, w, p):
    """{birth, height, weight} of a player: the real roster's numbers when there are some, else the game's own."""
    bio = {}
    if isinstance(p, dict):
        for key in ('birth', 'height', 'weight'):
            if p.get(key):
                bio[key] = p[key]
    if len(bio) < 3:
        try:
            for key, value in (('birth', players.birth(world, w)), ('height', world.bio(w, 'ypBQ') + 54),
                               ('weight', world.bio(w, 'sNZW') + 120)):
                if key != 'birth' or players.known_birth(value):     # a blank date is no age at all
                    bio.setdefault(key, value)
        except (AttributeError, KeyError, TypeError, ValueError):
            pass
    return bio


def estimate_groups(record, today=None):
    """The ratings model's groups from one offline player record -> (groups | None, reason).

    `record` is what `ratings_model.rate` takes (role or pos, gp, mp, club, edge, bio, ahl, start).  No network.
    `(None, reason)` when the statistics are missing or only an overall (no groups) could be worked out."""
    if not isinstance(record, dict):
        return None, 'no player record was given'
    rec = dict(record)
    role = rec.get('role')
    if role not in ('F', 'D', 'G'):
        pos = rec.get('pos') or rec.get('position')
        role = ROLE_OF_POS.get(pos) if isinstance(pos, str) else None
    if role not in ('F', 'D', 'G'):
        return None, 'the player kind must be F, D or G'
    rec['role'] = role
    try:
        rating = ratings_model.rate(rec, today or players.today())
    except (KeyError, TypeError, ValueError, ZeroDivisionError) as err:
        return None, f'raw statistics could not be used ({err})'
    if not rating.groups:
        return None, (rating.reasons[0] if rating.reasons else 'no group ratings could be worked out')
    return dict(rating.groups), ''


def plan_estimated(world, placed, data, bases=None, edited=None, today=None):
    """Plan the ratings model against `world` without changing it -> FeedPlan shape.  docs/CORE24.md.

    Every player on an NHL club (1-32) is rated from raw statistics by `ratings_model.rate` (MoneyPuck.com + NHL Edge
    + NHL.com + the roster's own bio); every player on an AHL club (37-68) by `ratings_model.rate_ahl` (AHL hockeytech
    numbers).  Players outside those leagues (ECHL, European, junior, legacy, free agents) stay untouched and are
    counted as `outside`, not as skipped rows.  `placed`: {world player id: (NHL real player dict, team number)}
    like update.Run.place (or a real dict alone).  `data`: sources.gather(...) output with 'nhl', 'stats',
    'ratings', 'moneypuck' and 'ahl_stats'.  `bases`: per-player {start, S, season, written, ...} (the roster's
    first-seen rating, the season's frozen reference, ...) or legacy [prior, written] pairs.  `today`: the date ages
    count from (default: today).  No network.

    Growth (ratings today run above a 2023 roster) is added once, to the roster's first-seen rating, and it is decided
    per player.  A player the stored `bases` know keeps his first-seen rating and the growth decision stored with it,
    whatever his rating is now (a hand edit, Franchise progression and a restored save add nothing).  A player they do
    not know starts from the rating in the roster, which is taken to be from `ratings_model.STOCK_SEASON` (the app's
    stock rosters): growth is added, unless the roster is shown to be a current one.  That is decided from the model's
    three-season numbers for at least `ROSTER_MIN` such players, or inherited from a slot whose stored bases already
    say so; too few players or a doubtful median never switch growth off.
    """
    grow_default = _season_year(data) > ratings_model.STOCK_SEASON
    if _slot_is_current(bases):
        return _plan_estimated(world, placed, data, bases, edited, today, False)[0]
    plan, probe = _plan_estimated(world, placed, data, bases, edited, today, grow_default)
    if grow_default and ratings_model.roster_is_current(probe):
        plan, _probe = _plan_estimated(world, placed, data, bases, edited, today, False)
    return plan


def _season_year(data):
    years = _mp_years(data or {})
    try:
        return int(years[0]) if years else 0
    except (TypeError, ValueError):
        return 0


def _slot_is_current(bases):
    """True when the bases this slot stored say its roster was judged a current one (growth was not added)."""
    if not isinstance(bases, dict):
        return False
    starts = [v for v in bases.values() if isinstance(v, dict) and 'start' in v]
    off = sum(1 for v in starts if v.get('grow') is False)
    return off >= ratings_model.ROSTER_MIN and 2 * off >= len(starts)


def _plan_estimated(world, placed, data, bases, edited, today, grow_default):
    """plan_estimated's work -> (plan, probe).  `grow_default`: add growth to ratings no stored base vouches for;
    `probe`: model minus roster rating for the NHL skaters with no stored base and three seasons of ice time (see
    ratings_model.roster_is_current)."""
    data = data or {}
    placed = placed or {}
    bases = bases if isinstance(bases, dict) else {}
    edited = set(edited or ())
    ref = today or players.today()
    years = _mp_years(data)
    season = _season_label(years[0] if years else None)
    mp_down = not any(_mp_players(data, y, kind) for y in years for kind in ('skaters', 'goalies'))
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
    probe = []
    for w in world_ids:
        try:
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
                'tier': '', 'S': None, 'season': season,
            }
            # Start rating / stored prior / picked rule.
            start = overall_now if isinstance(overall_now, (int, float)) else 82
            base_entry = bases.get(str(w))
            stored_groups, picked, stored_ovr, gp_override, frozen_S = None, False, None, None, None
            start_known = overall_now if isinstance(overall_now, (int, float)) and not isinstance(overall_now, bool) else None
            start_grow, start_since, own_start, moved, held = grow_default, season, False, False, False
            if isinstance(base_entry, dict):
                who_ok = base_entry.get('who', base_tag(nhl_id, player_name)) == base_tag(nhl_id, player_name)
                # the first-seen start and its growth decision belong to the player, not to the rating he has now
                if who_ok and isinstance(base_entry.get('start'), (int, float)) and not isinstance(base_entry.get('start'), bool):
                    start = int(round(base_entry['start']))
                    start_known = start
                    start_grow, own_start = bool(base_entry.get('grow', True)), True
                    start_since = base_entry.get('since') or season
                    try:        # his rating is not what was written: a hand edit, Franchise progression, a restored save
                        moved = 'written' in base_entry and int(base_entry['written']) != int(round(_num(overall_now)))
                    except (TypeError, ValueError):
                        moved = False
                entry_ok = who_ok
                if entry_ok and 'written' in base_entry:
                    try:
                        entry_ok = int(base_entry['written']) == int(round(_num(overall_now)))
                    except (TypeError, ValueError):
                        entry_ok = True
                if entry_ok:
                    if isinstance(base_entry.get('S'), (int, float)) and not isinstance(base_entry.get('S'), bool) \
                            and base_entry.get('season') == season and season:
                        frozen_S = float(base_entry['S'])
                    if isinstance(base_entry.get('prior_g'), dict):
                        stored_groups = base_entry['prior_g']
                    elif isinstance(base_entry.get('groups'), dict):
                        stored_groups = base_entry['groups']
                    picked = bool(base_entry.get('picked'))
                    held = bool(base_entry.get('held'))        # the last update kept his own rating: so does the next one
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
                    start_known = start
                    start_grow, own_start = True, True
                if isinstance(p.get('picked'), bool):
                    picked = p['picked']
                if isinstance(p.get('groups'), dict):
                    stored_groups = p['groups']
                if isinstance(p.get('ovr'), (int, float)) and not isinstance(p.get('ovr'), bool):
                    stored_ovr = int(round(p['ovr']))
                if isinstance(p.get('gp'), (int, float)) and not isinstance(p.get('gp'), bool):
                    gp_override = p['gp']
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
            keep_skate = False       # True: no NHL Edge row, so the skating attributes on the card are left as they are
            bio = _bio_of(world, w, p)
            if league == 'NHL':
                if nhl_id is None or not isinstance(p, dict):
                    base.update(status='skipped', confidence='low', reason='not on an NHL list today; prior rating kept')
                    out_rows.append(base)
                    continue
                pid = str(nhl_id)
                kind = 'goalies' if grp == 'G' else 'skaters'
                mp_rows = [_mp_players(data, years[i] if len(years) > i else None, kind).get(pid) for i in range(3)]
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
                elif mp_rows[0] is not None:
                    gp = _num(mp_rows[0].get('games_played'))
                elif club_rows[0] is not None:
                    gp = _num(club_rows[0].get('gamesPlayed'))
                else:
                    gp = 0.0
                edge = edge_all.get(pid) if grp != 'G' else None
                rec = {'role': grp, 'pos': pos, 'gp': gp, 'mp': mp_rows, 'club': club_rows, 'edge': edge, 'bio': bio,
                       'ahl': _ahl_rows(world, w, player_name, grp, pos, club_number, ahl_seasons, ahl_by_season,
                                        ahl_club_codes)[0] if grp == 'G' else [],
                       'start': start_known, 'start_grow': start_grow, 'start_shift': _years_between(start_since, season),
                       'mp_down': mp_down,
                       'hold': overall_now if (moved or held or (not own_start and not start_grow)) else None}
                rating = ratings_model.rate(rec, ref, S=frozen_S)
                base['held'] = rec['hold'] is not None and rating.groups is None and rating.ovr == overall_now
                keep_skate = grp != 'G' and bool(rating.groups) and not ratings_model.has_edge(rec)
                if grp != 'G' and not own_start and rating.model_ovr is not None and start_known is not None \
                        and (rating.hours or 0) >= ratings_model.ROSTER_MIN_HOURS:
                    probe.append(rating.model_ovr - start_known)
            else:
                if not ahl_seasons:
                    base.update(status='skipped', confidence='low',
                                reason='no AHL statistics were loaded; prior rating kept')
                    out_rows.append(base)
                    continue
                rows, ambiguous = _ahl_rows(world, w, player_name, grp, pos, club_number, ahl_seasons, ahl_by_season,
                                            ahl_club_codes)
                if not any(isinstance(r, dict) for r in rows):
                    base.update(status='skipped', confidence='low',
                                reason=(ambiguous + '; prior rating kept' if ambiguous
                                        else 'no AHL statistics found for this player; prior rating kept'))
                    out_rows.append(base)
                    continue
                rec = {'role': grp, 'pos': pos, 'ahl': rows, 'bio': bio, 'start': overall_now if (moved and start_known is not None) else start_known,
                       'start_grow': start_grow and not moved}
                rating = ratings_model.rate_ahl(rec, ref)
                base['restart'] = moved and start_known is not None      # rated from the rating he has now, not from his first
            if rating.ovr is None:
                base.update(status='skipped', confidence='low',
                            reason=((rating.reasons[0] if rating.reasons else 'no usable statistics') + '; prior rating kept'))
                out_rows.append(base)
                continue
            ovr, groups, confidence = rating.ovr, rating.groups, rating.confidence
            notes.extend(rating.reasons)
            reason_text = '; '.join(notes)
            base['tier'] = rating.tier
            base['S'] = rating.S
            base['grow'] = start_grow     # growth was added to the start (False: it was already a current rating)
            if keep_skate:
                skate = card_groups(full_group, players.attrs_of(world, w), pos).get('skate')
                if skate is not None:
                    groups = ratings_model.shift_groups(grp, dict(groups, skate=skate), ovr, fixed=('skate',))
                    notes = [n + '; skating kept from the card' if n == 'no NHL Edge numbers' else n for n in notes]
                    reason_text = '; '.join(notes)
                else:
                    keep_skate = False
            base['groups'] = groups or {}
            base['confidence'] = confidence
            reason = reason_text
            tags = players.tags(full_group)
            if groups:
                # the player's own shape, read only from the attributes the overall solve may write (the others keep
                # their card values anyway), so a second Check on the written card asks for no change
                writable = overall.default_movable(overall.kind_of(full_group), world.position(w))
                current = {k: v for k, v in players.attrs_of(world, w).items() if k in writable}
                target_attrs, labels = attribute_targets(full_group, pos, groups, current)
                if keep_skate:     # not even the overall solve moves them: a second Check would read the moved card back
                    target_attrs = {k: v for k, v in target_attrs.items() if _SKATER_ATTR_GROUP.get(k) != 'skate'}
            else:      # only an overall could be worked out: move the player's own attributes, keep their shape
                target_attrs = {}
                labels = {key: label for _title, names in players.card(full_group) for key, label in names}
            # the model's attribute shape, shifted so NHL 24's own formula (Franchise recomputes from attributes) gives ovr
            target_attrs = {k: v for k, v in target_attrs.items() if k in tags}
            kind = overall.kind_of(full_group)
            if groups:
                movable = [k for k in target_attrs if k in overall.default_movable(kind, world.position(w))]
            else:
                movable = list(overall.default_movable(kind, world.position(w)))
            target_attrs, achieved = overall.solve(kind, {**players.attrs_of(world, w), **{k: target_attrs[k] for k in movable if k in target_attrs}},
                                                   int(ovr), movable=movable)
            target_attrs = {k: v for k, v in target_attrs.items() if k in labels}
            ovr = achieved
            if (groups and PROFILE_KEEP and overall_now == int(ovr) == overall.value(kind, players.attrs_of(world, w))
                    and groups_already_on_card(full_group, current, target_attrs)):
                target_attrs = {}      # same overall, same group levels: the difference is only his own profile
            base['new_overall'] = int(ovr)
            base['weeks'] = [int(ovr)]
            changed = []
            for key, value in target_attrs.items():
                old = world.rating(w, tags[key])
                if old != value:
                    changed.append({'key': key, 'label': labels[key], 'old': old, 'new': value})
            if changed or overall_now != int(ovr):
                base['status'] = 'change'
                base['reason'] = reason if confidence != 'high' else ''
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
        except (ArithmeticError, AttributeError, IndexError, KeyError, TypeError, ValueError) as e:
            out_rows.append(_unread(world, w, e))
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
    plan_notes.append('Worked out from MoneyPuck.com, NHL Edge, NHL.com and AHL stats with a fitted model; '
                      'an approximation, not an exact reproduction.')
    if mp_down:
        plan_notes.append('MoneyPuck.com was not available: NHL skaters were rated from NHL.com club stats only '
                          'and goalies kept their roster rating.')
    return {
        'rows': out_rows, 'counts': counts, 'unmatched': unmatched, 'notes': plan_notes,
        'feed': {'season': season, 'weeks': [],
                 'source': 'MoneyPuck.com, NHL Edge, NHL.com, AHL', 'row_count': len(out_rows),
                 'total_rows': total, 'outside': outside, 'warning_count': 0, 'warnings': []},
    }, probe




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


def groups_already_on_card(group, current, target, tolerance=PROFILE_SAME_TOLERANCE):
    """True when the card in `current` already carries the group levels of `target`: for every group, the mean of the
    attributes both name (offsets removed) is within `tolerance`. Used with an unchanged overall to leave a card alone
    whose only difference from the model is the player's own attribute profile, so repeat Checks are stable."""
    offsets, group_of = ((GOALIE_ATTR_OFFSET, _GOALIE_ATTR_GROUP) if group == 'G'
                         else (SKATER_ATTR_OFFSET, _SKATER_ATTR_GROUP))
    sums = {}
    for key, new in target.items():
        old = current.get(key)
        if key not in group_of or not (_is_int(old) and _is_int(new)):
            continue
        acc = sums.setdefault(group_of[key], [0.0, 0.0, 0])
        acc[0] += old
        acc[1] += new
        acc[2] += 1
    return all(abs(a - b) / n <= tolerance for a, b, n in sums.values())


def card_groups(group, current, pos=None):
    """Group ratings read back from a player's card ({key: value}): the mean of each group's attributes with the
    mapping offsets removed (the inverse of attribute_targets). Groups with no readable attribute are left out.
    Faceoffs count toward defense only for a centre, as in attribute_targets: wingers and defencemen carry low faceoff
    values that would pull their defense group down."""
    offsets, group_of = ((GOALIE_ATTR_OFFSET, _GOALIE_ATTR_GROUP) if group == 'G'
                         else (SKATER_ATTR_OFFSET, _SKATER_ATTR_GROUP))
    found = {}
    for key, name in group_of.items():
        if key == 'faceoffs' and pos != 'C':
            continue
        value = (current or {}).get(key)
        if _whole(value, 1, 99):
            found.setdefault(name, []).append(value - offsets[key])
    return {name: max(1, min(99, _round_half_up(sum(v) / len(v)))) for name, v in found.items()}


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


def _unread(world, w, why):
    """The row of a player whose record could not be read: he keeps his rating, the others are rated."""
    def of(get, other):
        try:
            return get()
        except Exception:  # noqa: BLE001 (this is what could not be read)
            return other
    club, overall_now = of(lambda: world.club(w), 0), of(lambda: world.overall(w), None)
    return {'id': w, 'nhl_id': None, 'name': of(lambda: world.name(w), str(w)), 'team': CODES.get(club, ''),
            'team_name': '', 'position': of(lambda: world.position(w), ''), 'league': 'AHL' if club >= 37 else 'NHL',
            'type': '', 'overall': overall_now, 'new_overall': overall_now, 'groups': {}, 'weeks': [],
            'status': 'skipped', 'confidence': 'low', 'reason': f'his record could not be read ({type(why).__name__}); '
            'prior rating kept', 'attrs': [], 'notes': [], 'tier': '', 'S': None, 'season': ''}


def _style_code(world, w, group):
    styles = players.GOALIE_TYPES if group == 'G' else players.TYPES
    return styles.get(world.rating(w, 'QgFs'), ('', ''))[0]


