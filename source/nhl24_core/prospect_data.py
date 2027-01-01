"""Canonical prospects dataset: validation, derived features, model enrichment, CSV merge.

Offline and deterministic.  No network, no import-time I/O.  Canonical facts live in a
versioned JSON document validated against prospects_schema.json; derived features and
model outputs are recomputable and carry a version.  The evaluation feeds are fetched
only by explicit user action elsewhere; this module only merges/recomputes local data.
"""
from __future__ import annotations

import csv
import datetime as _dt
import difflib
import hashlib
import io
import json
import math
import os
import pathlib
import re
import unicodedata

from . import prospect_model

SCHEMA_PATH = pathlib.Path(__file__).with_name('prospects_schema.json')
FEATURES_VERSION = '1.0.0'
SEED_PATH = pathlib.Path(__file__).with_name('prospects_2027.seed.json')

# schema league_id -> prototype model league group (the prototype uses older names)
LEAGUE_ID_TO_MODEL = {
    'nhl': 'NHL', 'ahl': 'AHL', 'khl': 'KHL', 'shl': 'SHL', 'liiga': 'LIIGA', 'nl': 'SWISS_NLA',
    'czech': 'CZE', 'ncaa_big_ten': 'NCAA_BIG10', 'ncaa_nchc': 'NCAA_NCHC',
    'ncaa_hockey_east': 'NCAA_HOCKEY_EAST', 'ncaa_ccha': 'NCAA_CCHA', 'ncaa_ecac': 'NCAA_ECAC',
    'ncaa_wcha': 'NCAA_WCHA', 'ohl': 'OHL', 'whl': 'WHL', 'qmjhl': 'QMJHL',
    'allsvenskan': 'ALLSVENSKAN', 'mhl': 'MHL', 'vhl': 'VHL', 'ushl': 'USHL',
    'usntdp_u18': 'NTDP', 'j20_nationell': 'SWEDEN_J20', 'u20_sm_sarja': 'FINLAND_U20',
    'del': 'DEL', 'icehl': 'ICEHL', 'slovak': 'SLOVAK', 'nahl': 'NAHL', 'bchl': 'BCHL',
    'echl': 'ECHL', 'usports': 'USPORTS', 'ncaa_atlantic': 'NCAA_ATLANTIC', 'czech_u20': 'CZECH_U20',
    'u18_nationell': 'SWEDEN_U18', 'u18_sm_sarja': 'FINLAND_U18', 'mestis': 'MESTIS', 'ajhl': 'AJHL',
}
# Other spellings of a schema league_id (or a league_name) that people and sources use.  Without these a
# hand-filled 'lhjmq' (the QMJHL's French name) or 'Liiga' fell through to the UNKNOWN NHLe factor.
LEAGUE_ID_ALIASES = {
    'lhjmq': 'qmjhl', 'chl_qmjhl': 'qmjhl', 'qmjhl_lhjmq': 'qmjhl',
    'chl_ohl': 'ohl', 'chl_whl': 'whl',
    'sm_liiga': 'liiga', 'finland_liiga': 'liiga',
    'nla': 'nl', 'national_league': 'nl', 'swiss_nla': 'nl', 'swiss_nl': 'nl',
    'extraliga': 'czech', 'czech_extraliga': 'czech', 'tipsport_extraliga': 'czech', 'cze': 'czech',
    'czechia_u20': 'czech_u20', 'cze_u20': 'czech_u20', 'czech_u20_league': 'czech_u20',
    'big_ten': 'ncaa_big_ten', 'ncaa_big10': 'ncaa_big_ten', 'ncaa_big_10': 'ncaa_big_ten',
    'hockey_east': 'ncaa_hockey_east', 'nchc': 'ncaa_nchc', 'ecac': 'ncaa_ecac', 'ccha': 'ncaa_ccha',
    'ncaa_atlantic_hockey': 'ncaa_atlantic', 'ncaa_atlantic_hockey_america': 'ncaa_atlantic',
    'atlantic_hockey': 'ncaa_atlantic', 'ncaa_aha': 'ncaa_atlantic', 'ncaa_ahc': 'ncaa_atlantic',
    'ntdp': 'usntdp_u18', 'usntdp': 'usntdp_u18', 'us_ntdp': 'usntdp_u18', 'ntdp_u18': 'usntdp_u18',
    'j20': 'j20_nationell', 'j20_superelit': 'j20_nationell', 'sweden_j20': 'j20_nationell',
    'u20_sm_liiga': 'u20_sm_sarja', 'finland_u20': 'u20_sm_sarja', 'u20_smsarja': 'u20_sm_sarja',
    'hockeyallsvenskan': 'allsvenskan', 'ice_hockey_league': 'icehl', 'ebel': 'icehl', 'win2day_icehl': 'icehl',
    'slovakia': 'slovak', 'tipos_extraliga': 'slovak',
    'swe_j18_nationell': 'u18_nationell', 'j18_nationell': 'u18_nationell', 'j18': 'u18_nationell',
}
# One NHLe table: the model's.  This used to be a copy with four extra leagues, so the derived features and the
# model disagreed for MHL/VHL/Slovak/ICEHL players.
LEAGUE_FACTORS = prospect_model.LEAGUE_FACTORS

# age -> expected scoring growth to the next age (age_growth_curve.seed.csv provisional/cited values)
AGE_GROWTH = {16: 0.35, 17: 0.30, 18: 0.29, 19: 0.18, 20: 0.10, 21: 0.06,
              22: 0.04, 23: 0.03, 24: 0.01, 25: 0.00}
WJC_EVENT = 'wjc-20-2027'


def _num(value, default=None):
    if value is None or isinstance(value, bool):
        return default
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def _round(value, places=4):
    if value is None:
        return None
    return round(float(value), places)


def load_schema():
    return json.loads(SCHEMA_PATH.read_text(encoding='utf-8'))


def _is_type(value, kind):
    if kind == 'null':
        return value is None
    if kind == 'boolean':
        return isinstance(value, bool)
    if kind == 'integer':
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == 'number':
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind == 'string':
        return isinstance(value, str)
    if kind == 'array':
        return isinstance(value, list)
    if kind == 'object':
        return isinstance(value, dict)
    return True


def _resolve_ref(root, ref):
    if not ref.startswith('#/'):
        raise ValueError('unsupported schema ref ' + ref)
    node = root
    for part in ref[2:].split('/'):
        node = node[part]
    return node


def _date_ok(value, fmt):
    if value is None:
        return True
    text = str(value)
    try:
        if fmt == 'date':
            _dt.date.fromisoformat(text)
        elif fmt == 'date-time':
            if text.endswith('Z'):
                text = text[:-1] + '+00:00'
            _dt.datetime.fromisoformat(text)
        else:
            return True
    except ValueError:
        return False
    return True


def _validate_node(value, schema, root, path, errors):
    if '$ref' in schema:
        return _validate_node(value, _resolve_ref(root, schema['$ref']), root, path, errors)
    if 'anyOf' in schema:
        ok = False
        for option in schema['anyOf']:
            probe = []
            _validate_node(value, option, root, path, probe)
            if not probe:
                ok = True
                break
        if not ok:
            errors.append(f'{path}: does not match any allowed shape')
        return
    if 'const' in schema and value != schema['const']:
        errors.append(f'{path}: must be {schema["const"]!r}')
    if 'enum' in schema and value not in schema['enum']:
        errors.append(f'{path}: value {value!r} not in allowed set')
    kind = schema.get('type')
    if kind is not None:
        kinds = kind if isinstance(kind, list) else [kind]
        if not any(_is_type(value, k) for k in kinds):
            errors.append(f'{path}: expected {" or ".join(kinds)}')
            return
    if value is None:
        return
    if isinstance(value, str):
        if 'minLength' in schema and len(value) < schema['minLength']:
            errors.append(f'{path}: too short')
        if 'maxLength' in schema and len(value) > schema['maxLength']:
            errors.append(f'{path}: too long')
        if 'pattern' in schema and re.fullmatch(schema['pattern'], value) is None:
            errors.append(f'{path}: does not match pattern')
        if 'format' in schema and not _date_ok(value, schema['format']):
            errors.append(f'{path}: invalid {schema["format"]}')
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if 'minimum' in schema and value < schema['minimum']:
            errors.append(f'{path}: below minimum')
        if 'maximum' in schema and value > schema['maximum']:
            errors.append(f'{path}: above maximum')
    if isinstance(value, list):
        if 'minItems' in schema and len(value) < schema['minItems']:
            errors.append(f'{path}: too few items')
        item_schema = schema.get('items')
        if item_schema:
            for i, item in enumerate(value):
                _validate_node(item, item_schema, root, f'{path}[{i}]', errors)
    if isinstance(value, dict):
        for key in schema.get('required', []):
            if key not in value:
                errors.append(f'{path}: missing {key}')
        props = schema.get('properties', {})
        addl = schema.get('additionalProperties', True)
        for key, item in value.items():
            if key in props:
                _validate_node(item, props[key], root, f'{path}.{key}', errors)
            elif addl is False:
                errors.append(f'{path}: unexpected property {key}')
            elif isinstance(addl, dict):
                _validate_node(item, addl, root, f'{path}.{key}', errors)


def validate_dataset(data):
    """Validate a canonical dataset against the bundled schema; returns a list of error strings."""
    errors = []
    if not isinstance(data, dict):
        return ['root: expected object']
    _validate_node(data, load_schema(), load_schema(), 'dataset', errors)
    if isinstance(data.get('prospects'), list):
        ids = set()
        credit_ids = {c.get('source_id') for c in data.get('credits', []) if isinstance(c, dict)}
        for i, item in enumerate(data['prospects']):
            if not isinstance(item, dict):
                continue
            pid = item.get('prospect_id')
            if pid in ids:
                errors.append(f'prospects[{i}].prospect_id: duplicate {pid}')
            ids.add(pid)
            ident = item.get('identity') if isinstance(item.get('identity'), dict) else {}
            born, year = str(ident.get('birth_date') or ''), ident.get('birth_year')
            if born and year is not None and born[:4] != str(year):
                errors.append(f'prospects[{i}].identity.birth_year: {year} does not agree with birth_date {born}')
            for j, prov in enumerate(item.get('provenance') or []):
                sid = prov.get('source_id') if isinstance(prov, dict) else None
                if sid and credit_ids and sid not in credit_ids:
                    errors.append(f'prospects[{i}].provenance[{j}].source_id: unknown credit {sid}')
    return errors


def assert_valid(data):
    errors = validate_dataset(data)
    if errors:
        raise ValueError('invalid prospects dataset: ' + '; '.join(errors[:8]))
    return True


def load_dataset(path=None):
    """Load and validate a canonical dataset from `path` (or the bundled seed)."""
    path = pathlib.Path(path) if path is not None else SEED_PATH
    data = json.loads(path.read_text(encoding='utf-8'))
    assert_valid(data)
    return data


def dataset_hash(data):
    """Stable hash of the canonical dataset facts (without derived/model blocks)."""
    clean = dict(data)
    clean['prospects'] = []
    for item in data.get('prospects', []):
        p = dict(item)
        p.pop('derived', None)
        p.pop('model_outputs', None)
        clean['prospects'].append(p)
    text = json.dumps(clean, sort_keys=True, separators=(',', ':'), ensure_ascii=True)
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


# --- birth facts --------------------------------------------------------------------------------------------------
YEAR_ONLY_DAY = '07-01'         # the middle of the year: an estimate, never stored in a record


def birth_for_game(identity):
    """(date for calculations or the game, estimated) from a record's identity. A record with only `birth_year`
    gives the middle of that year and True; with neither it gives (None, False)."""
    born, year = (identity or {}).get('birth_date'), (identity or {}).get('birth_year')
    if born:
        return born, False
    if year:
        return f'{int(year):04d}-{YEAR_ONLY_DAY}', True
    return None, False


def draft_class_of(born, year):
    """The first NHL draft a player is old enough for (18 by September 15), from his date or only his year."""
    if born:
        return int(born[:4]) + (18 if born[5:] <= '09-15' else 19)
    return int(year) + 18


# --- canonical facts -> model input ------------------------------------------------------------------------------
def _model_position(position):
    p = str(position or 'C').upper().strip()
    if '/' in p:
        p = p.split('/')[0].strip()
    if p in ('D', 'LD', 'RD'):
        return 'D' if p == 'D' else p
    if p in ('C', 'LW', 'RW', 'F'):
        return p
    if p == 'G':
        return 'G'
    return 'C'


def _league_key(text):
    text = unicodedata.normalize('NFKD', str(text or '')).encode('ascii', 'ignore').decode('ascii').lower()
    return re.sub(r'[^a-z0-9]+', '_', text).strip('_')


_MODEL_GROUP_TO_ID = {v: k for k, v in LEAGUE_ID_TO_MODEL.items()}


def canonical_league_id(league_id, league_name=None):
    """The schema league_id for a league_id or league name in any spelling we know; '' when unknown.

    'lhjmq' -> 'qmjhl', 'SM-liiga' -> 'liiga', 'NCAA Atlantic Hockey' -> 'ncaa_atlantic'.  When the id is unknown
    the league_name is tried, so a row with a made-up id but league_name 'QMJHL' still rates as QMJHL.
    """
    for text in (league_id, league_name):
        key = _league_key(text)
        if not key:
            continue
        key = LEAGUE_ID_ALIASES.get(key, key)
        if key in LEAGUE_ID_TO_MODEL:
            return key
        group = key.upper()
        if group in _MODEL_GROUP_TO_ID:
            return _MODEL_GROUP_TO_ID[group]
    return ''


def _model_league(league_id, league_name=None):
    key = canonical_league_id(league_id, league_name)
    if key:
        return LEAGUE_ID_TO_MODEL[key]
    return str(league_id or '').upper() or 'UNKNOWN'


def unknown_leagues(dataset):
    """Sorted (league_id, league_name, count) for regular-season rows whose league has no NHLe factor."""
    seen = {}
    for p in dataset.get('prospects', []):
        for row in p.get('seasons', []):
            if row.get('season_type') != 'regular_season':
                continue
            if _model_league(row.get('league_id'), row.get('league_name')) in LEAGUE_FACTORS:
                continue
            k = (str(row.get('league_id') or ''), str(row.get('league_name') or ''))
            seen[k] = seen.get(k, 0) + 1
    return sorted((a, b, n) for (a, b), n in seen.items())


def _height_in(cm):
    value = _num(cm)
    return int(round(value / 2.54)) if value else None


def _weight_lb(kg):
    value = _num(kg)
    return int(round(value * 2.20462)) if value else None


_SUMMED = ('gp', 'goals', 'assists', 'points', 'pim', 'shots_against', 'goals_against', 'saves', 'minutes', 'wins',
           'losses', 'ot_losses', 'shutouts')
_SCORING = ('goals', 'assists', 'points')


def _row_league(row):
    return canonical_league_id(row.get('league_id'), row.get('league_name')) or str(row.get('league_id') or '').lower()


def _games(row):
    return int(row.get('gp') or 0)


def _total(rows):
    """The sum of several stints in one league; rates are averaged by games."""
    main = max(rows, key=_games)
    if len(rows) == 1:
        return main
    out = dict(main)
    for key in _SUMMED:
        values = [r.get(key) for r in rows]
        if any(v is not None for v in values):
            out[key] = sum(v or 0 for v in values)
    for key in ('sv_pct', 'gaa'):
        known = [(r[key], _games(r)) for r in rows if r.get(key) is not None]
        if known:
            out[key] = round(sum(v * gp for v, gp in known) / sum(gp for _v, gp in known), 4)
    return out


def season_totals(prospect):
    """One regular-season row per season with games, newest first: what the model and the derived features read.

    The same stats listed twice (one league under two spellings, one team) count once; stints with two teams of a
    league add up; a season split between leagues is put on the scale of the one with the most games, so its NHL
    equivalency is the games-weighted one (a goalie keeps that league's games only).
    """
    listed = {}
    for row in prospect.get('seasons', []):
        if row.get('season_type') != 'regular_season' or _games(row) <= 0:
            continue
        row = dict(row)
        if row.get('points') is None and (row.get('goals') is not None or row.get('assists') is not None):
            row['points'] = (row.get('goals') or 0) + (row.get('assists') or 0)
        key = (str(row.get('season') or ''), _row_league(row), _norm_team_name(row.get('team')))
        if key not in listed or _games(row) > _games(listed[key]):
            listed[key] = row
    seasons = {}
    for (season, league, _team), row in listed.items():
        seasons.setdefault(season, {}).setdefault(league, []).append(row)
    goalie = str((prospect.get('identity') or {}).get('position_group')) == 'G'

    def factor(row):
        return LEAGUE_FACTORS.get(_model_league(row.get('league_id'), row.get('league_name')),
                                  LEAGUE_FACTORS['UNKNOWN'])
    out = []
    for season in sorted(seasons, reverse=True):
        leagues = sorted((_total(rows) for rows in seasons[season].values()), key=_games, reverse=True)
        main = leagues[0]
        if len(leagues) > 1 and not goalie:
            main = dict(main)
            for key in _SCORING:
                main[key] = sum((r.get(key) or 0) * factor(r) for r in leagues) / factor(leagues[0])
            main['gp'] = sum(_games(r) for r in leagues)
        out.append(main)
    return out


def _model_seasons(prospect):
    out = []
    goalie = str((prospect.get('identity') or {}).get('position_group')) == 'G'
    for row in season_totals(prospect):
        gp = _games(row)
        goals, assists = row.get('goals'), row.get('assists')
        # points whose goals and assists are not known (a CSV row with points alone) still count as points
        points = row.get('points') or 0
        unsplit = not goalie and points - (goals or 0) - (assists or 0) > 1e-6
        out.append({
            **({'pts': points} if unsplit else {}),
            'season': row.get('season'),
            'league': _model_league(row.get('league_id'), row.get('league_name')),
            'team': row.get('team'),
            'gp': gp,
            'g': goals if goals is not None else (None if str(prospect.get('identity', {}).get('position_group')) == 'G' else 0),
            'a': assists if assists is not None else (None if str(prospect.get('identity', {}).get('position_group')) == 'G' else 0),
            'pim': row.get('pim'),
            'sv_pct': row.get('sv_pct'),
            'shots_against': row.get('shots_against'),
            'goals_against': row.get('goals_against'),
            'saves': row.get('saves'),
            'gaa': row.get('gaa'),
            'minutes': row.get('minutes'),
            'wins': row.get('wins'),
            'losses': row.get('losses'),
            'ot_losses': row.get('ot_losses'),
            'shutouts': row.get('shutouts'),
        })
    return out


JUNIOR_LEAGUES = ('OHL', 'WHL', 'QMJHL', 'CHL_IMPORT')
_JUNIOR_LIST_RE = re.compile(r'^(ohl|whl|qmjhl|lhjmq|chl_import)_draft_([0-9]{4})$')


def junior_draft_list(source_id):
    """(league, year) when a rankings source is really a junior league's own draft, such as whl_draft_2026."""
    m = _JUNIOR_LIST_RE.match(str(source_id or '').strip().lower())
    return ({'lhjmq': 'QMJHL'}.get(m[1], m[1].upper()), int(m[2])) if m else None


def scout_ranks(prospect):
    """{source_id: rank} of the public draft lists he is on; a junior league draft is not one."""
    out = {}
    for r in prospect.get('rankings', []):
        rank = r.get('rank')
        if isinstance(rank, int) and not isinstance(rank, bool) and rank > 0 \
                and not junior_draft_list(r.get('source_id')):
            out[r.get('source_id')] = rank
    return out


def canonical_to_model_player(prospect, derived=None):
    """Map one canonical prospect record to a prospect_model.evaluate_player input."""
    ident = prospect.get('identity') or {}
    status = prospect.get('status') or {}
    draft = status.get('draft') or {}
    roster = status.get('roster_status', 'unknown')
    target_year = prospect.get('draft_class_year', 2027)
    if roster == 'undrafted_amateur':
        model_status = f'eligible_{target_year}'
    elif roster == 'drafted_amateur':
        model_status = 'drafted'
    elif roster in ('nhl_roster', 'ahl_roster'):
        model_status = 'nhl_roster' if roster == 'nhl_roster' else 'ahl_roster'
    else:
        model_status = roster
    pool_default = bool(status.get('include_in_draft_pool_default', False)) or roster == 'drafted_amateur'
    if draft.get('status') != 'drafted' and roster != 'drafted_amateur':
        draft = {'year': target_year, 'round': 0, 'pick': 0, 'team': ''}
    else:
        # Drafted amateurs folded into the target draft pool (owner default) use the target
        # class year for pool placement; the real round/pick and rights team stay as pedigree.
        year_out = target_year if (roster == 'drafted_amateur' and pool_default) else draft.get('year')
        draft = {'year': year_out, 'round': draft.get('round') or 0,
                 'pick': draft.get('overall') or draft.get('pick') or 0, 'team': draft.get('team') or '',
                 'real_year': draft.get('year')}
    flags = {'wjc_gp': 0, 'wjc_pts': 0}
    wjc = [t for t in prospect.get('tournaments', []) if t.get('event_id') == WJC_EVENT]
    if wjc:
        played = [t for t in wjc if t.get('status') == 'played' and int(t.get('gp') or 0) > 0]
        flags['wjc_played'] = bool(played)
        flags['wjc_gp'] = sum(int(t.get('gp') or 0) for t in wjc)
        flags['wjc_pts'] = sum(int(t.get('points') or 0) for t in wjc)
        if played:
            for field in ('goals', 'assists', 'points', 'shots_against', 'goals_against', 'saves',
                          'minutes', 'wins', 'losses', 'ot_losses', 'shutouts'):
                vals = [t.get(field) for t in played if t.get(field) is not None]
                if vals:
                    flags['wjc_' + field] = sum(vals)
            shots = sum(int(t.get('shots_against') or 0) for t in played)
            goals_against = sum(int(t.get('goals_against') or 0) for t in played)
            if shots > 0:
                flags['wjc_sv_pct'] = (shots - goals_against) / shots
            else:
                svs = [(_num(t.get('sv_pct'), None), int(t.get('gp') or 0)) for t in played]
                svs = [(sv / 100.0 if sv > 1.0 else sv, gp) for sv, gp in svs if sv is not None and gp > 0]
                if svs:
                    total_gp = sum(gp for _sv, gp in svs)
                    flags['wjc_sv_pct'] = sum(sv * gp for sv, gp in svs) / total_gp
    # Without a full birth date the age curve uses the estimate (his birth year, else the draft class year);
    # the canonical record stays null and the derived flags say which it is.
    birth = birth_for_game(ident)[0] or f'{int(target_year) - 18}-01-01'
    player = {
        'id': prospect.get('prospect_id'), 'name': ident.get('name'),
        'position': _model_position(ident.get('position')),
        'birth_date': birth,
        'height_in': _height_in(ident.get('height_cm')),
        'weight_lb': _weight_lb(ident.get('weight_kg')),
        'status': model_status,
        'draft': draft,
        'seasons': _model_seasons(prospect),
        'flags': flags,
        'created': True,
        'draftable_override': pool_default,
    }
    cons = (derived or {}).get('consensus_rank')
    if cons is not None:
        player['consensus_rank'] = max(1, int(round(cons)))
    if prospect.get('junior_draft'):
        player['junior_draft'] = dict(prospect['junior_draft'])
    return player


# --- names and duplicate detection -------------------------------------------------------------------------------
NAME_SUFFIXES = ('jr', 'sr', 'ii', 'iii', 'iv', 'v')
SURNAME_PARTICLES = ('van', 'von', 'der', 'den', 'de', 'da', 'di', 'del', 'della', 'des', 'du', 'la', 'le',
                     'st', 'ste', 'af', 'av', 'ter', 'ten', 'dos', 'das', 'el', 'al', 'bin', 'ben')


def _plain(text):
    text = str(text or '')
    for old, new in (('ø', 'o'), ('Ø', 'O'), ('æ', 'ae'), ('Æ', 'AE'), ('ß', 'ss'), ('ł', 'l'), ('Ł', 'L'),
                     ('đ', 'd'), ('Đ', 'D'), ('œ', 'oe'), ('Œ', 'OE')):
        text = text.replace(old, new)
    return unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode('ascii').lower()


def _token_key(token):
    return re.sub(r'[^a-z0-9]', '', _plain(token))


def name_parts(name, first_name=None, last_name=None):
    """(first, last) for the game from a full name, honouring explicit first_name/last_name.

    A generational suffix stays with the surname ('Trevor Daley Jr.' -> 'Trevor', 'Daley Jr.') and lower-case
    style particles join it ('Lucas Van Vliet' -> 'Lucas', 'Van Vliet'; 'Ryan de la Cruz' -> 'Ryan', 'de la Cruz').
    Double surnames without a particle ('Vilmer Salén Forsberg') cannot be told from a middle name: give
    first_name/last_name in the dataset for those.
    """
    full = ' '.join(str(name or '').replace(',', ' ').split())
    first_name = ' '.join(str(first_name or '').split()) or None
    last_name = ' '.join(str(last_name or '').split()) or None
    if first_name and last_name:
        return first_name, last_name
    parts = full.split()
    if last_name and not first_name:
        rest = full[:-len(last_name)].strip() if full.endswith(last_name) else ''
        return (rest or last_name), last_name
    if first_name and not last_name:
        rest = full[len(first_name):].strip() if full.startswith(first_name) else ''
        return first_name, (rest or first_name)
    if not parts:
        return 'Prospect', 'Player'
    if len(parts) == 1:
        return parts[0], parts[0]
    end = len(parts)
    suffix = []
    while end > 2 and _token_key(parts[end - 1]) in NAME_SUFFIXES:
        end -= 1
        suffix.insert(0, parts[end])
    start = end - 1
    while start > 1 and _token_key(parts[start - 1]) in SURNAME_PARTICLES:
        start -= 1
    return ' '.join(parts[:start]), ' '.join(parts[start:end] + suffix)


def surname_key(last):
    """Normalised surname for matching: no suffix, no particles' spacing or punctuation ('Daley Jr.' -> 'daley')."""
    tokens = [t for t in str(last or '').replace(',', ' ').split()]
    while len(tokens) > 1 and _token_key(tokens[-1]) in NAME_SUFFIXES:
        tokens.pop()
    return ''.join(_token_key(t) for t in tokens)


def translit_key(key):
    """A surname spelt the way any transliteration would collapse to (Yegorov/Egorov, Nikolayev/Nikolaev,
    Ryabkin/Rjabkin, Demidov/Demidow).  Only used together with an exact birth date and a matching first name."""
    k = _token_key(key)
    if k.startswith('ye') or k.startswith('je'):
        k = 'e' + k[2:]
    for old, new in (('sch', 'sh'), ('tch', 'ch'), ('kh', 'h'), ('ks', 'x'), ('ck', 'k'), ('ph', 'f'),
                     ('tz', 'c'), ('ts', 'c'), ('w', 'v'), ('y', 'i'), ('j', 'i')):
        k = k.replace(old, new)
    k = re.sub(r'(?<=[aeiou])i(?=[aeiou])', '', k)
    return re.sub(r'(.)\1+', r'\1', k)


def same_person_names(first_a, last_a, first_b, last_b):
    """True when two (first, last) pairs can name one man, assuming the birth dates already agree."""
    from .update import same_first
    la, lb = surname_key(last_a), surname_key(last_b)
    if not la or not lb:
        return False
    if not (la == lb or translit_key(la) == translit_key(lb)
            or (min(len(la), len(lb)) >= 4 and (la.endswith(lb) or lb.endswith(la)))):
        return False
    fa = _token_key(str(first_a or '').split()[0] if str(first_a or '').split() else '')
    fb = _token_key(str(first_b or '').split()[0] if str(first_b or '').split() else '')
    return same_first(fa, fb)


def _norm_team_name(text):
    return re.sub(r'[^a-z0-9]', '', _plain(text))


def _record_weight(p):
    rows = [r for r in p.get('seasons', []) if r.get('season_type') == 'regular_season']
    latest = max((str(r.get('season') or '') for r in rows), default='')
    return (bool((p.get('identity') or {}).get('birth_date')), latest, sum(int(r.get('gp') or 0) for r in rows),
            len(p.get('rankings', [])))


def find_duplicates(dataset):
    """[(kept_id, duplicate_id)] for records that are one player under two prospect_ids.

    Two records are one player when their birth dates are equal and their names can be one man's (accents,
    suffixes, transliterations and first-name nicknames allowed).  The kept record is the one with a birth date,
    the latest season, the most games and the most rankings, then the lowest prospect_id.
    """
    by_birth = {}
    for p in dataset.get('prospects', []):
        ident = p.get('identity') or {}
        born = ident.get('birth_date')
        if born:
            by_birth.setdefault(born, []).append(p)
    out = []
    for group in by_birth.values():
        if len(group) < 2:
            continue
        group = sorted(group, key=lambda p: str(p.get('prospect_id')))
        group.sort(key=_record_weight, reverse=True)
        kept = []
        for p in group:
            ident = p.get('identity') or {}
            first, last = name_parts(ident.get('name'), ident.get('first_name'), ident.get('last_name'))
            owner = None
            for k, (kf, kl) in kept:
                if same_person_names(first, last, kf, kl):
                    owner = k
                    break
            if owner is None:
                kept.append((p.get('prospect_id'), (first, last)))
            else:
                out.append((owner, p.get('prospect_id')))
    # A record with only a birth year is the one of that year with exactly the same name.
    merged = {dup for _kept, dup in out}
    named = {}
    ranked = sorted((p for p in dataset.get('prospects', []) if p.get('prospect_id') not in merged),
                    key=lambda p: str(p.get('prospect_id')))
    ranked.sort(key=_record_weight, reverse=True)           # dated records come first
    for p in ranked:
        ident = p.get('identity') or {}
        born, year = ident.get('birth_date'), ident.get('birth_year')
        year = int(born[:4]) if born else year
        if not year:
            continue
        first, last = name_parts(ident.get('name'), ident.get('first_name'), ident.get('last_name'))
        key = (year, _token_key(first), surname_key(last))
        if key not in named:
            named[key] = p.get('prospect_id')
        elif not born:
            out.append((named[key], p.get('prospect_id')))
    return sorted(out, key=lambda pair: str(pair[1]))


# --- derived features --------------------------------------------------------------------------------------------
def _age_decimal(born, on_year, on_month=9, on_day=15):
    if not born:
        return None
    try:
        b = _dt.date.fromisoformat(str(born))
        on = _dt.date(int(on_year), on_month, on_day)
    except (TypeError, ValueError):
        return None
    return round((on - b).days / 365.2425, 2)


def _season_nhle(row, group):
    league = _model_league(row.get('league_id'), row.get('league_name'))
    factor = LEAGUE_FACTORS.get(league, LEAGUE_FACTORS['UNKNOWN'])
    gp = int(row.get('gp') or 0)
    if gp <= 0 or group == 'G':
        return None, factor
    points = _num(row.get('points'))
    if points is None:
        points = _num(row.get('goals'), 0) + _num(row.get('assists'), 0)
    return _round((points / gp) * factor, 4), factor


def _same_league(a, b):
    ka = canonical_league_id(a.get('league_id'), a.get('league_name')) or str(a.get('league_id') or '')
    kb = canonical_league_id(b.get('league_id'), b.get('league_name')) or str(b.get('league_id') or '')
    return ka == kb


def _transition_type(prior, current):
    if not prior or not current:
        return None
    a, b = prior.get('level'), current.get('level')
    if a == b and _same_league(prior, current):
        return 'same_league'
    pair = (a, b)
    if pair == ('junior', 'ncaa'):
        return 'junior_to_ncaa'
    if b == 'nhl' and a != 'nhl':
        return f'{a}_to_nhl' if a in ('ncaa', 'ahl', 'euro_pro', 'junior') else 'other'
    if b in ('ahl', 'euro_pro') and a in ('junior', 'ncaa', 'euro_junior'):
        return 'junior_to_pro' if a == 'junior' else 'other'
    if a == 'euro_junior' and b == 'euro_pro':
        return 'euro_junior_to_euro_pro'
    if b == 'nhl' and a == 'euro_pro':
        return 'euro_pro_to_nhl'
    return 'other' if not _same_league(prior, current) else 'same_league'


def _median(values):
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    mid = len(values) // 2
    return values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2.0


def derive_features(dataset, computed_at=None):
    """Return a copy of `dataset` with `derived` recomputed for every prospect."""
    out = json.loads(json.dumps(dataset, ensure_ascii=False))
    stamp = computed_at or out.get('generated_at_utc') or '1970-01-01T00:00:00Z'
    as_of = out.get('as_of_date') or stamp[:10]
    primary_nhle_by_league = {}
    for p in out.get('prospects', []):
        rows = season_totals(p)
        if rows:
            nhle, _factor = _season_nhle(rows[0], (p.get('identity') or {}).get('position_group'))
            if nhle is not None:
                primary_nhle_by_league.setdefault(rows[0].get('league_id'), []).append(nhle)
    for p in out.get('prospects', []):
        p['derived'] = _derive_one(p, as_of, stamp, primary_nhle_by_league)
    return out


def _derive_one(prospect, as_of, stamp, cohorts):
    ident = prospect.get('identity') or {}
    status = prospect.get('status') or {}
    group = ident.get('position_group') or 'F'
    rows = season_totals(prospect)
    current = rows[0] if rows else None
    prior = None
    if current:
        for row in rows[1:]:
            if row.get('season') != current.get('season'):
                prior = row
                break
    flags = []
    if ident.get('birth_date') is None:
        flags.append('birth_year_only' if ident.get('birth_year') else 'missing_birth_date')
    if current and sum(1 for r in prospect.get('seasons', []) if r.get('season_type') == 'regular_season'
                       and r.get('season') == current.get('season')) > 1:
        flags.append('multiple_rows_primary_season')
    if current is None:
        flags.append('no_regular_season_stats')
    if prior is None:
        flags.append('prior_season_missing')
    cur_league = current.get('league_id') if current else None
    pri_league = prior.get('league_id') if prior else None
    ppg_cur = _round(_num(current.get('points'), 0) / int(current.get('gp')), 4) if current and group != 'G' else None
    if current and group != 'G' and current.get('points') is None:
        pts = _num(current.get('goals'), 0) + _num(current.get('assists'), 0)
        ppg_cur = _round(pts / int(current.get('gp')), 4)
    ppg_pri = _round(_num(prior.get('points'), 0) / int(prior.get('gp')), 4) if prior and group != 'G' else None
    if prior and group != 'G' and prior.get('points') is None:
        pts = _num(prior.get('goals'), 0) + _num(prior.get('assists'), 0)
        ppg_pri = _round(pts / int(prior.get('gp')), 4)
    nhle_cur, factor_cur = _season_nhle(current, group) if current else (None, None)
    nhle_pri, factor_pri = _season_nhle(prior, group) if prior else (None, None)
    age_cur = None
    if current:
        age_cur = _num(current.get('age'))
        if age_cur is None and ident.get('birth_date'):
            age_cur = _age_decimal(ident.get('birth_date'), str(current.get('season'))[:4])
    age_pri = None
    if prior:
        age_pri = _num(prior.get('age'))
        if age_pri is None and ident.get('birth_date'):
            age_pri = _age_decimal(ident.get('birth_date'), str(prior.get('season'))[:4])
    age_exp = None
    if age_pri is not None and nhle_pri is not None:
        mult = AGE_GROWTH.get(int(round(age_pri)))
        if mult is not None:
            age_exp = _round(nhle_pri * (1.0 + mult), 4)
    adaptation = _round(nhle_cur - age_exp, 4) if (nhle_cur is not None and age_exp is not None) else None
    new_league = None
    first_year = None
    if current and prior:
        new_league = cur_league != pri_league
        first_year = new_league
        if current.get('level') and prior.get('level') and current.get('level') != prior.get('level'):
            flags.append(f'level_change_{prior.get("level")}_to_{current.get("level")}')
        if new_league:
            flags.append(f'league_transition_{_model_league(pri_league).lower()}_to_{_model_league(cur_league).lower()}')
    transition = _transition_type(prior, current) if current else None
    ranks = list(scout_ranks(prospect).values())
    consensus = _round(sum(ranks) / len(ranks), 4) if ranks else None
    log_consensus = _round(math.log(consensus), 4) if consensus and consensus > 0 else None
    wjc = [t for t in prospect.get('tournaments', []) if t.get('event_id') == WJC_EVENT]
    wjc_ppg = None
    wjc_shrunk = None
    played = [t for t in wjc if t.get('status') == 'played' and int(t.get('gp') or 0) > 0]
    if wjc:
        flags.append('wjc_2027_named')
    if played:
        gp = sum(int(t.get('gp') or 0) for t in played)
        pts = sum(int(t.get('points') or 0) for t in played)
        if gp > 0:
            wjc_ppg = _round(pts / gp, 4)
            # Bayesian shrinkage toward an average WJC scoring rate (role/quality bias).
            wjc_shrunk = _round((pts + 2.5 * 0.55) / (gp + 2.5), 4)
    rel_league = None
    cohort = cohorts.get(cur_league) or []
    if nhle_cur is not None and len(cohort) >= 3:
        med = _median(cohort)
        if med:
            rel_league = _round(nhle_cur / med, 4)
        else:
            flags.append('cohort_insufficient')
    elif nhle_cur is not None:
        flags.append('cohort_insufficient')
    rel_age = None
    # age-cohort median is only available when we have at least 3 peers; otherwise null.
    derived = {
        'features_version': FEATURES_VERSION,
        'computed_at_utc': stamp,
        'primary_season': current.get('season') if current else None,
        'prior_season': prior.get('season') if prior else None,
        'two_year_available': bool(current and prior),
        'age_current': _round(age_cur, 2),
        'age_prior': _round(age_pri, 2),
        'age_expected_growth': age_exp,
        'ppg_current': ppg_cur,
        'ppg_prior': ppg_pri,
        'ppg_delta': _round(ppg_cur - ppg_pri, 4) if (ppg_cur is not None and ppg_pri is not None) else None,
        'ppg_ratio': _round(ppg_cur / ppg_pri, 4) if (ppg_cur is not None and ppg_pri) else None,
        'nhle_ppg_current': nhle_cur,
        'nhle_ppg_prior': nhle_pri,
        'nhle_ppg_delta': _round(nhle_cur - nhle_pri, 4) if (nhle_cur is not None and nhle_pri is not None) else None,
        'nhle_ppg_ratio': _round(nhle_cur / nhle_pri, 4) if (nhle_cur is not None and nhle_pri) else None,
        'league_factor_current': factor_cur,
        'league_factor_prior': factor_pri,
        'league_factor_ratio': _round(factor_cur / factor_pri, 4) if (factor_cur is not None and factor_pri) else None,
        'transition_type': transition,
        'new_league': new_league,
        'first_year_in_league': first_year,
        'adaptation_index': adaptation,
        'rel_to_league_avg': rel_league,
        'rel_to_age_cohort_avg': rel_age,
        'consensus_rank': consensus,
        'best_rank': min(ranks) if ranks else None,
        'worst_rank': max(ranks) if ranks else None,
        'rank_count': len(ranks),
        'log_consensus_rank': log_consensus,
        'wjc_ppg': wjc_ppg,
        'wjc_ppg_shrunk': wjc_shrunk,
        'flags': sorted(set(flags)),
    }
    return derived


# --- model enrichment --------------------------------------------------------------------------------------------
def model_output_from_result(result):
    """Map one prospect_model.evaluate_player result to schema model_outputs (nullable)."""
    if not isinstance(result, dict) or result.get('status') != 'ok':
        return None
    tier = result.get('potential_tier') or {}
    letter = result.get('potential_letter') or {}
    conf = result.get('confidence')
    conf_num = {'high': 0.85, 'medium': 0.6, 'low': 0.35}.get(conf)
    notes = list(result.get('notes') or []) + list(result.get('warnings') or [])
    notes.append(f"potential letter {letter.get('value')} ({letter.get('raw_field_value')}); "
                 f"game overall {result.get('game_fields', {}).get('overall')}; "
                 f"draftable {result.get('draftable_pool', {}).get('isdraftable')}")
    return {
        'model_name': 'overtime-prospects-nhle',
        'model_version': str(result.get('model_version') or prospect_model.MODEL_VERSION),
        'computed_at_utc': None,
        'rating_scale': 'NHL24 overall 40-99 (Overtime card formula)',
        'overall': result.get('projected_current_ovr'),
        'potential': result.get('projected_peak_ovr'),
        'nhl_equivalency_ppg': None,
        'star_probability': None,
        'nhler_probability': None,
        'confidence': conf_num,
        'role_projection': tier.get('name'),
        'notes': '; '.join(notes)[:900] if notes else None,
    }


def enrich_dataset(dataset, computed_at=None, include_derived=True):
    """Recompute derived features and model outputs for every prospect; validates the result."""
    out = json.loads(json.dumps(dataset, ensure_ascii=False))
    stamp = computed_at or out.get('generated_at_utc') or '1970-01-01T00:00:00Z'
    if include_derived:
        out = derive_features(out, computed_at=stamp)
    for p in out.get('prospects', []):
        derived = p.get('derived')
        player = canonical_to_model_player(p, derived)
        result = prospect_model.evaluate_player(player, as_of=str(out.get('as_of_date') or stamp[:10]))
        model_out = model_output_from_result(result)
        if model_out is not None:
            model_out['computed_at_utc'] = stamp
            if derived and derived.get('nhle_ppg_current') is not None:
                model_out['nhl_equivalency_ppg'] = derived.get('nhle_ppg_current')
        p['model_outputs'] = model_out
    assert_valid(out)
    return out


# --- merge / CSV import ------------------------------------------------------------------------------------------
def _merge_list(base, incoming, key_fields):
    out = {tuple(str(x.get(k) or '') for k in key_fields): x for x in base if isinstance(x, dict)}
    for item in incoming or []:
        if isinstance(item, dict):
            out[tuple(str(item.get(k) or '') for k in key_fields)] = item
    return sorted(out.values(), key=lambda x: tuple(str(x.get(k) or '') for k in key_fields))


def merge_prospects(low, high):
    """Upsert `high` over `low` by prospect_id; facts nest-merge, stats/rankings/tournaments keyed."""
    out = json.loads(json.dumps(low, ensure_ascii=False))
    out['dataset_id'] = high.get('dataset_id') or out.get('dataset_id')
    out['generated_at_utc'] = high.get('generated_at_utc') or out.get('generated_at_utc')
    out['as_of_date'] = high.get('as_of_date') or out.get('as_of_date')
    out['scope'] = {**(out.get('scope') or {}), **(high.get('scope') or {})}
    credits = {c.get('source_id'): c for c in out.get('credits', []) if isinstance(c, dict)}
    for c in high.get('credits', []):
        if isinstance(c, dict) and c.get('source_id'):
            credits[c['source_id']] = c
    out['credits'] = list(credits.values())
    by_id = {p.get('prospect_id'): p for p in out.get('prospects', []) if isinstance(p, dict)}
    for incoming in high.get('prospects', []):
        if not isinstance(incoming, dict):
            continue
        pid = incoming.get('prospect_id')
        if pid not in by_id:
            by_id[pid] = incoming
            continue
        base = by_id[pid]
        merged = dict(base)
        for field in ('identity', 'status'):
            merged[field] = {**(base.get(field) or {}), **(incoming.get(field) or {})}
            if field == 'identity':
                ext = {**(base.get(field) or {}).get('external_ids', {}),
                       **(incoming.get(field) or {}).get('external_ids', {})}
                if ext:
                    merged[field]['external_ids'] = ext
        merged['draft_class_year'] = incoming.get('draft_class_year', base.get('draft_class_year'))
        for field, keys in (('seasons', ('season', 'season_type', 'league_id', 'team')),
                            ('rankings', ('source_id', 'published_date', 'list_name')),
                            ('tournaments', ('event_id', 'team', 'season')),
                            ('provenance', ('source_id', 'url', 'method'))):
            merged[field] = _merge_list(base.get(field, []), incoming.get(field, []), keys)
        if incoming.get('junior_draft') or base.get('junior_draft'):
            merged['junior_draft'] = incoming.get('junior_draft') or base.get('junior_draft')
        merged['notes'] = incoming.get('notes') or base.get('notes')
        by_id[pid] = merged
    out['prospects'] = sorted(by_id.values(), key=lambda p: str(p.get('prospect_id')))
    return out


CSV_MAX_BYTES = 5 * 1024 * 1024
CSV_MAX_ROWS = 20000
CSV_MAX_REPORTED = 50
CSV_TEMPLATES = ('prospects.csv', 'season_stats.csv', 'rankings.csv', 'tournaments.csv')
CSV_TEMPLATES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'prospect_csv_templates')
# Columns a file must have, besides the optional ones its template lists.
CSV_REQUIRED = {'prospects.csv': ('prospect_id',), 'season_stats.csv': ('prospect_id', 'season', 'league_id'),
                'rankings.csv': ('prospect_id', 'rank'), 'tournaments.csv': ('prospect_id',)}
CSV_DATE_COLUMNS = ('birth_date', 'as_of_date', 'published_date')
# The templates' example rows: ids that start with this, under these names. They are never imported.
EXAMPLE_PREFIX = 'example-'
EXAMPLE_NAMES = ('example forward', 'example goalie')
ROSTER_STATUSES = ('undrafted_amateur', 'drafted_amateur', 'nhl_roster', 'ahl_roster', 'other_pro', 'retired',
                   'unknown')
TEAM_LEVELS = ('junior', 'ncaa', 'euro_pro', 'euro_junior', 'ahl', 'nhl', 'other', 'unknown')
DRAFT_STATUSES = ('not_drafted', 'drafted', 'rights_expired', 'unknown')
POSITIONS = ('C', 'LW', 'RW', 'F', 'D', 'LD', 'RD', 'G')
_ID_RE = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*-[0-9]{4}$')
_SEASON_RE = re.compile(r'^([0-9]{4})-([0-9]{2})$')
_SLASH_DATE_RE = re.compile(r'^([0-9]{1,2})/([0-9]{1,2})/([0-9]{4})$')


def _clean(value):
    if value is None:
        return None
    text = str(value).strip()
    return text if text != '' else None


class CsvImportError(ValueError):
    """Raised with every problem found in the CSV folder, one per line as 'file:line: column: message'."""

    def __init__(self, message, problems=None):
        super().__init__(message)
        self.problems = list(problems or [message])


def _decode(data):
    """The text of a CSV file as Excel and editors save it; ValueError with a plain reason otherwise."""
    if data[:4] in (b'PK\x03\x04', b'\xd0\xcf\x11\xe0'):
        raise ValueError(': this is an Excel workbook, not a CSV file. In Excel use Save As, "CSV UTF-8".')
    if data[:2] in (b'\xff\xfe', b'\xfe\xff'):
        try:
            return data.decode('utf-16')
        except UnicodeDecodeError:
            raise ValueError(': this is not a text file. Save it as "CSV UTF-8".') from None
    if b'\0' in data:
        raise ValueError(': this is not a text file. Save it as "CSV UTF-8".')
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError:
        pass
    try:
        return data.decode('cp1252')            # Excel's plain "CSV (Comma delimited)" on Windows
    except UnicodeDecodeError as err:
        line = data[:err.start].count(b'\n') + 1
        raise ValueError(f':{line}: a character here cannot be read. Save the file as "CSV UTF-8".') from None


def _header_key(text):
    return re.sub(r'\s+', '_', str(text or '').strip().lower())


def _template_columns(name):
    with open(os.path.join(CSV_TEMPLATES_DIR, name), 'r', encoding='utf-8-sig', newline='') as fh:
        return next(csv.reader(fh))


def _csv_rows(path, check):
    """([(line, {column: cell})], delimiter) for one file; blank rows are left out, problems go to `check`."""
    name = path.name
    try:
        if not path.exists():
            return [], ','
        with path.open('rb') as fh:
            data = fh.read(CSV_MAX_BYTES + 1)
    except OSError:
        check.problems.append(f'{name}: could not be read. Close it in Excel or any other program and try again.')
        return [], ','
    if len(data) > CSV_MAX_BYTES:
        check.problems.append(f'{name}: larger than {CSV_MAX_BYTES >> 20} MB, which is not a hand-filled list.')
        return [], ','
    try:
        text = _decode(data)
    except ValueError as err:
        check.problems.append(name + str(err))
        return [], ','
    if not text.strip():
        return [], ','
    skipped = 0
    first, _, rest = text.partition('\n')
    if first.strip().lower().startswith('sep='):      # the line Excel reads to pick a separator
        text, skipped = rest, 1
        first = text.partition('\n')[0]
    delimiter = next((d for d in (',', ';', '\t')
                      if 'prospect_id' in [_header_key(c) for c in next(csv.reader([first], delimiter=d), [])]), None)
    if delimiter is None:
        check.problems.append(f'{name}:{skipped + 1}: prospect_id: this column is missing. The first line must hold '
                              'the column names, as in the templates.')
        return [], ','
    reader = csv.reader(io.StringIO(text, newline=''), delimiter=delimiter, strict=True)
    out, header, line = [], None, skipped + 1
    try:
        for cells in reader:
            at, line = line, skipped + reader.line_num + 1
            if header is None:
                header = [_header_key(c) for c in cells]
                _check_header(name, header, at, check)
                continue
            if not any(c.strip() for c in cells):
                continue
            if any(c.strip() for c in cells[len(header):]):
                check.problems.append(f'{name}:{at}: more cells than column names. Put a value that holds '
                                      f'"{delimiter.strip() or "a tab"}" in double quotes.')
                continue
            if len(out) >= CSV_MAX_ROWS:
                check.problems.append(f'{name}: more than {CSV_MAX_ROWS} rows.')
                break
            out.append((at, {k: v for k, v in zip(header, cells) if k}))
    except csv.Error as err:
        why = ('a double quote is opened and not closed' if 'unexpected end' in str(err)
               else 'this line cannot be read (check its double quotes and length)')
        check.problems.append(f'{name}:{line}: {why}.')
    return out, delimiter


def _check_header(name, header, line, check):
    known = _template_columns(name)
    for column in dict.fromkeys(h for h in header if h and header.count(h) > 1):
        check.problems.append(f'{name}:{line}: {column}: this column is there twice.')
    missing = [c for c in known if c not in header]
    for column in header:
        if column and column not in known:
            close = difflib.get_close_matches(column, missing, 1, 0.8)
            if close:
                check.problems.append(f'{name}:{line}: {column}: not a column of this file; did you mean {close[0]}?')
    for column in CSV_REQUIRED[name]:
        if column not in header and not difflib.get_close_matches(column, header, 1, 0.8):
            check.problems.append(f'{name}:{line}: {column}: this column is missing.')


class _CsvChecker:
    """Parses typed CSV cells and remembers every problem with its file, line and column."""

    def __init__(self):
        self.problems = []
        self.decimal_comma = False
        self.month_first = None             # how this file writes d/m/y dates, when its other dates show it

    def bad(self, where, column, value, message):
        self.problems.append(f'{where}: {column}: {message} (got {value!r})')

    def missing(self, where, column, why='missing'):
        self.problems.append(f'{where}: {column}: {why}')

    def start_file(self, rows, delimiter):
        self.decimal_comma = delimiter != ','
        orders = set()
        for _line, row in rows:
            for column in CSV_DATE_COLUMNS:
                m = _SLASH_DATE_RE.match((row.get(column) or '').strip())
                if m and (int(m[1]) > 12) != (int(m[2]) > 12):
                    orders.add(int(m[2]) > 12)
        self.month_first = orders.pop() if len(orders) == 1 else None

    def _number(self, value):
        if self.decimal_comma and re.match(r'^-?[0-9]+,[0-9]+$', value):
            value = value.replace(',', '.')
        number = float(value)
        if not math.isfinite(number):
            raise ValueError
        return number

    def int_(self, row, column, where, minimum=None, maximum=None):
        value = _clean(row.get(column))
        if value is None:
            return None
        try:
            number = self._number(value)
            if number != int(number):
                raise ValueError
        except ValueError:
            self.bad(where, column, value, 'expected a whole number')
            return None
        return self._within(int(number), value, column, where, minimum, maximum)

    def float_(self, row, column, where, minimum=None, maximum=None):
        value = _clean(row.get(column))
        if value is None:
            return None
        try:
            number = self._number(value)
        except ValueError:
            self.bad(where, column, value, 'expected a number')
            return None
        return self._within(number, value, column, where, minimum, maximum)

    def _within(self, number, value, column, where, minimum, maximum):
        if minimum is not None and number < minimum:
            self.bad(where, column, value, f'must be {minimum} or more')
            return None
        if maximum is not None and number > maximum:
            self.bad(where, column, value, f'must be {maximum} or less')
            return None
        return number

    def date(self, row, column, where, years=(1900, 2100)):
        value = _clean(row.get(column))
        if value is None:
            return None
        parts = None
        iso = re.match(r'^([0-9]{4})[-/]([0-9]{1,2})[-/]([0-9]{1,2})$', value)
        dotted = re.match(r'^([0-9]{1,2})\.([0-9]{1,2})\.([0-9]{4})$', value)
        slash = _SLASH_DATE_RE.match(value)
        if iso:
            parts = int(iso[1]), int(iso[2]), int(iso[3])
        elif dotted:
            parts = int(dotted[3]), int(dotted[2]), int(dotted[1])
        elif slash:
            a, b, year = int(slash[1]), int(slash[2]), int(slash[3])
            month_first = True if b > 12 else False if a > 12 else True if a == b else self.month_first
            if month_first is None:
                self.bad(where, column, value, 'could be day/month or month/day; write it as YYYY-MM-DD')
                return None
            parts = (year, a, b) if month_first else (year, b, a)
        try:
            day = _dt.date(*parts)
        except (TypeError, ValueError):
            self.bad(where, column, value, 'expected a date as YYYY-MM-DD')
            return None
        if not years[0] <= day.year <= years[1]:
            self.bad(where, column, value, f'the year should be {years[0]} to {years[1]}')
            return None
        return day.isoformat()

    def choice(self, row, column, where, allowed):
        value = _clean(row.get(column))
        if value is None:
            return None
        key = re.sub(r'[\s-]+', '_', value).lower()
        for option in allowed:
            if option.lower() == key:
                return option
        self.bad(where, column, value, 'expected one of ' + ', '.join(sorted(allowed)))
        return None

    def bool_(self, row, column, where):
        value = _clean(row.get(column))
        if value is None:
            return None
        if value.lower() in ('1', 'true', 'yes', 'y', '0', 'false', 'no', 'n'):
            return value.lower() in ('1', 'true', 'yes', 'y')
        self.bad(where, column, value, 'expected true or false')
        return None

    def season(self, row, where, required=True):
        value = _clean(row.get('season'))
        if value is None and not required:
            return None
        m = _SEASON_RE.match(value or '')
        if not m or int(m[2]) != (int(m[1]) + 1) % 100:
            hint = '; Excel turned it into a date, so format the column as Text' \
                if re.search('[A-Za-z]{3}', value or '') else ''
            self.bad(where, 'season', value, 'expected a season as YYYY-YY, e.g. 2026-27' + hint)
            return None
        return value

    def sv_pct(self, row, column, where):
        value = _clean(row.get(column))
        if value is None:
            return None
        try:
            number = self._number(value.rstrip('%').strip())
        except ValueError:
            self.bad(where, column, value, 'expected a number')
            return None
        if 1.0 < number <= 100.0:
            number = number / 100.0     # 91.5 -> 0.915
        if not 0.0 <= number <= 1.0:
            self.bad(where, column, value, 'expected a save percentage such as 0.915 or 91.5')
            return None
        return round(number, 4)


def _set_if(target, key, value):
    """Only a filled cell changes a fact: a blank cell keeps what the base dataset already has."""
    if value is not None:
        target[key] = value


def _add_provenance(p, entry):
    """Add one provenance entry, replacing an earlier entry for the same source and method (idempotent re-import)."""
    key = (entry.get('source_id'), entry.get('method'))
    p['provenance'] = [x for x in p.get('provenance', [])
                       if (x.get('source_id'), x.get('method')) != key] + [entry]


def save_csv_templates(folder):
    """Copy the four CSV templates into `folder` -> their paths. Raises FileExistsError, with nothing written, when one
    of the names is already there: a filled-in file is never replaced."""
    paths = [os.path.join(os.fspath(folder), name) for name in CSV_TEMPLATES]
    for path in paths:
        if os.path.lexists(path):
            raise FileExistsError(path)
    for name, path in zip(CSV_TEMPLATES, paths):
        with open(os.path.join(CSV_TEMPLATES_DIR, name), 'rb') as src:
            data = src.read()
        with open(path, 'xb') as out:
            out.write(data)
    return paths


def _is_example_row(row):
    """A template example row left as it came (it is skipped, never imported)."""
    name = (_clean(row.get('name')) or '').lower()
    return (_clean(row.get('prospect_id')) or '').startswith(EXAMPLE_PREFIX) and (not name or name in EXAMPLE_NAMES)


def template_example_rows(folder):
    """['prospects.csv:2 (Example Forward)', ...]: the untouched example rows the import leaves out."""
    rows, _delimiter = _csv_rows(pathlib.Path(folder) / 'prospects.csv', _CsvChecker())
    return [f'prospects.csv:{line} ({_clean(row.get("name")) or _clean(row.get("prospect_id"))})'
            for line, row in rows if _is_example_row(row)]


def _same_row(rows, item, fields):
    """The one row of `rows` that `item` corrects, or None. Every field the item fills must agree; a team may be
    written shorter or longer ('Kitchener' / 'Kitchener Rangers' / 'KIT')."""
    out = [r for r in rows if all(item.get(f) is None or str(r.get(f) or '') == str(item[f]) for f in fields)]
    team = _norm_team_name(item.get('team'))
    if team:
        exact = [r for r in out if _norm_team_name(r.get('team')) == team]
        out = exact or [r for r in out if not r.get('team') or _norm_team_name(r.get('team_abbrev')) == team
                        or (min(len(team), len(_norm_team_name(r.get('team')))) >= 4
                            and (team in _norm_team_name(r.get('team')) or _norm_team_name(r.get('team')) in team))]
    return out[0] if len(out) == 1 else None


def import_csv_folder(folder, base_dataset=None):
    """Upsert the four flat CSV templates into a canonical dataset (in memory).

    Re-importing the same files over the result changes nothing.  A blank cell never erases a value the base
    dataset already has.  Untouched template example rows are left out.  Every problem is reported at once in one
    CsvImportError, as 'file:line: column: ...'.
    """
    folder = pathlib.Path(folder)
    if not folder.is_dir():
        raise CsvImportError(f'Your prospects CSV folder is not there: {folder}')
    books = [f'{name[:-4]}{ext}' for name in CSV_TEMPLATES for ext in ('.xlsx', '.xls')
             if not (folder / name).exists() and (folder / f'{name[:-4]}{ext}').exists()]
    if books:
        raise CsvImportError('\n'.join(f'{b}: save it as CSV (Excel: Save As, "CSV UTF-8").' for b in books))
    if not any((folder / name).exists() for name in CSV_TEMPLATES):
        raise CsvImportError(f'{folder.name} has none of prospects.csv, season_stats.csv, rankings.csv or '
                             'tournaments.csv in it.')
    if base_dataset is None:
        base_dataset = {
            'schema_version': '1.0.0', 'dataset_id': 'overtime-nhl24-prospects-csv',
            'generated_at_utc': '2026-12-23T00:00:00Z', 'as_of_date': '2026-12-23',
            'scope': {'target_draft_year': 2027}, 'credits': [],
            'prospects': [],
        }
    out = json.loads(json.dumps(base_dataset, ensure_ascii=False))
    check = _CsvChecker()
    credits = {c.get('source_id'): c for c in out.get('credits', [])}
    by_id = {p.get('prospect_id'): p for p in out.get('prospects', [])}
    refused = set()                     # ids whose prospects.csv row has a problem of its own
    seen = {}                           # row key -> the line that used it first

    def credit(sid, name=None):
        if sid and sid not in credits:
            credits[sid] = {'source_id': sid, 'name': name or sid, 'credit': sid}

    def rows(name):
        found, delimiter = _csv_rows(folder / name, check)
        check.start_file(found, delimiter)
        for line, row in found:
            yield f'{name}:{line}', line, row

    def owner(where, row):
        pid = _clean(row.get('prospect_id'))
        if not pid:
            check.missing(where, 'prospect_id')
            return None
        if pid not in by_id and pid.startswith(EXAMPLE_PREFIX):
            return None                 # the templates' own example stats
        if pid not in by_id:
            if pid not in refused:
                check.missing(where, 'prospect_id', f'unknown prospect_id {pid!r} (add it to prospects.csv or the '
                                                    'base dataset first)')
            return None
        return by_id[pid]

    def once(key, where, line, column, value, what):
        if key in seen:
            check.bad(where, column, value, f'{what} is already on line {seen[key]}')
            return False
        seen[key] = line
        return True

    for where, line, row in rows('prospects.csv'):
        pid = _clean(row.get('prospect_id'))
        if not pid:
            check.missing(where, 'prospect_id')
            continue
        if _is_example_row(row):
            continue
        if pid.startswith(EXAMPLE_PREFIX):
            check.bad(where, 'prospect_id', pid, "still the example row's id; give this player his own, "
                                                 'such as first-last-2009')
            refused.add(pid)
            continue
        if (_clean(row.get('name')) or '').lower() in EXAMPLE_NAMES:
            check.bad(where, 'name', _clean(row.get('name')), "still the example row's name; delete the row or "
                                                              'fill in the player')
            refused.add(pid)
            continue
        if ('p', pid) in seen:
            check.bad(where, 'prospect_id', pid, f"already on line {seen['p', pid]}")
            continue
        seen['p', pid] = line
        p = by_id.get(pid)
        new = p is None
        if new:
            if not _ID_RE.match(pid):
                check.bad(where, 'prospect_id', pid, 'use lower-case words and the birth year, '
                                                     'such as first-last-2009')
            if not _clean(row.get('name')):
                check.missing(where, 'name', 'missing; a new player needs one')
            p = {'prospect_id': pid, 'identity': {}, 'draft_class_year': 2027,
                 'status': {}, 'seasons': [], 'rankings': [], 'tournaments': [], 'provenance': []}
            by_id[pid] = p
        ident = p.setdefault('identity', {})
        _set_if(ident, 'name', _clean(row.get('name')))
        _set_if(ident, 'first_name', _clean(row.get('first_name')))
        _set_if(ident, 'last_name', _clean(row.get('last_name')))
        year = check.int_(row, 'birth_year', where, 1980, 2020)
        typed = _clean(row.get('birth_date'))
        born = None
        if typed and re.match(r'^(19|20)[0-9]{2}$', typed):
            year = year or int(typed)           # only the year is known
        else:
            born = check.date(row, 'birth_date', where, years=(1980, 2020))
        known = born or ident.get('birth_date')
        if year and known and int(known[:4]) != year:
            check.bad(where, 'birth_year', year, f'does not agree with the birth date {known}')
        if born:
            ident['birth_date'] = born
            ident.pop('birth_year', None)
        elif year and not known:
            ident['birth_year'] = year
        position = _clean(row.get('position'))
        if position is not None:
            position = position.upper()
            if not all(x.strip() in POSITIONS for x in position.split('/')) or len(position) > 12:
                check.bad(where, 'position', row.get('position'), 'expected C, LW, RW, F, D, LD, RD or G')
                position = None
        _set_if(ident, 'position', position)
        group = check.choice(row, 'position_group', where, ('F', 'D', 'G'))
        if position is not None:
            main = position.split('/')[0].strip()
            implied = 'G' if main == 'G' else 'D' if main in ('D', 'LD', 'RD') else 'F'
            if group is not None and group != implied:
                check.bad(where, 'position_group', group, f'does not go with position {position}')
            group = implied
        _set_if(ident, 'position_group', group)
        _set_if(ident, 'shoots', check.choice(row, 'shoots', where, ('L', 'R')))
        _set_if(ident, 'height_cm', check.float_(row, 'height_cm', where, 140, 220))
        _set_if(ident, 'weight_kg', check.float_(row, 'weight_kg', where, 40, 150))
        nationality = _clean(row.get('nationality'))
        if nationality is not None and not re.match(r'^[A-Za-z]{3}$', nationality):
            check.bad(where, 'nationality', nationality, 'expected a 3-letter country code such as CAN')
            nationality = None
        _set_if(ident, 'nationality', nationality.upper() if nationality else None)
        _set_if(ident, 'hometown', _clean(row.get('hometown')))
        ident.setdefault('name', pid)
        ident.setdefault('position', 'C')
        ident.setdefault('position_group', 'F')
        for key in ('birth_date', 'shoots', 'height_cm', 'weight_kg', 'nationality', 'hometown'):
            ident.setdefault(key, None)
        draft_class = check.int_(row, 'draft_class_year', where, 2020, 2035)
        if new and draft_class is None and (ident.get('birth_date') or ident.get('birth_year')):
            draft_class = max(2027, draft_class_of(ident.get('birth_date'), ident.get('birth_year')))
        _set_if(p, 'draft_class_year', draft_class)
        status = p.setdefault('status', {})
        draft = dict(status.get('draft') or {})
        _set_if(draft, 'status', check.choice(row, 'draft_status', where, DRAFT_STATUSES))
        for column, key, low, high in (('draft_year', 'year', 2000, 2035), ('draft_round', 'round', 1, 15),
                                       ('draft_pick', 'pick', 1, 400), ('draft_overall', 'overall', 1, 400)):
            _set_if(draft, key, check.int_(row, column, where, low, high))
        team = _clean(row.get('draft_team'))
        if team is not None and len(team) > 8:
            check.bad(where, 'draft_team', team, 'expected a short team code such as TOR')
            team = None
        _set_if(draft, 'team', team)
        draft.setdefault('status', 'not_drafted')
        for key in ('year', 'round', 'pick', 'overall', 'team'):
            draft.setdefault(key, None)
        status['draft'] = draft
        league = _clean(row.get('junior_draft_league'))
        junior = {'league': None if league is None else check.choice(
                      {'junior_draft_league': {'LHJMQ': 'QMJHL'}.get(league.upper(), league.upper())},
                      'junior_draft_league', where, JUNIOR_LEAGUES),
                  'year': check.int_(row, 'junior_draft_year', where, 2015, 2035),
                  'round': check.int_(row, 'junior_draft_round', where, 1, 20),
                  'overall': check.int_(row, 'junior_draft_overall', where, 1, 400)}
        junior = {**(p.get('junior_draft') or {}), **{k: v for k, v in junior.items() if v is not None}}
        if junior:
            for key in ('league', 'year', 'overall'):
                if junior.get(key) is None and not _clean(row.get(f'junior_draft_{key}')):
                    check.missing(where, f'junior_draft_{key}', 'missing; a junior draft pick needs its league, '
                                                                'year and overall number')
            p['junior_draft'] = {'league': None, 'year': None, 'overall': None, 'round': None, **junior}
        _set_if(status, 'roster_status', check.choice(row, 'roster_status', where, ROSTER_STATUSES))
        _set_if(status, 'include_in_draft_pool_default', check.bool_(row, 'include_in_draft_pool_default', where))
        _set_if(status, 'current_team', _clean(row.get('current_team')))
        _set_if(status, 'current_league_id', _clean(row.get('current_league_id')))
        _set_if(status, 'current_team_level', check.choice(row, 'current_team_level', where, TEAM_LEVELS))
        _set_if(status, 'as_of_date', check.date(row, 'as_of_date', where))
        if new:
            # a player added here is a draft prospect unless the row says otherwise
            status.setdefault('roster_status', 'drafted_amateur' if draft['status'] == 'drafted'
                              else 'undrafted_amateur')
            status.setdefault('include_in_draft_pool_default',
                              status['roster_status'] in ('undrafted_amateur', 'drafted_amateur'))
        status.setdefault('roster_status', 'unknown')
        status.setdefault('include_in_draft_pool_default', False)
        status.setdefault('current_team', None)
        status.setdefault('current_league_id', None)
        status.setdefault('current_team_level', 'unknown')
        status.setdefault('as_of_date', out.get('as_of_date'))
        source_ids = [x.strip() for x in (_clean(row.get('source_ids')) or '').split(';') if x.strip()]
        if source_ids:
            status['status_source'] = source_ids[0]
        elif new:
            source_ids = ['hand_entry']
        status.setdefault('status_source', None)
        _set_if(p, 'notes', _clean(row.get('notes')))
        for sid in source_ids:
            credit(sid)
            _add_provenance(p, {'source_id': sid, 'covers': ['identity', 'status'],
                                'fetched_at_utc': out.get('generated_at_utc'),
                                'as_of_date': out.get('as_of_date'), 'url': '',
                                'credit': credits[sid].get('credit', sid), 'method': 'csv_import'})

    for where, line, row in rows('season_stats.csv'):
        p = owner(where, row)
        if p is None:
            continue
        season = check.season(row, where)
        league_id = _clean(row.get('league_id'))
        if league_id is None:
            check.missing(where, 'league_id')
        if season is None or league_id is None:
            continue
        season_type = check.choice(row, 'season_type', where, ('regular_season', 'playoffs')) or 'regular_season'
        team = _clean(row.get('team'))
        league = canonical_league_id(league_id, row.get('league_name')) or league_id.lower()
        key = ('s', p['prospect_id'], season, season_type, league, _norm_team_name(team))
        if not once(key, where, line, 'season', season, 'this player, season, league and team'):
            continue
        goals = check.int_(row, 'goals', where, 0)
        assists = check.int_(row, 'assists', where, 0)
        points = check.int_(row, 'points', where, 0)
        if None not in (goals, assists, points) and points != goals + assists:
            check.bad(where, 'points', points, f'is not goals plus assists ({goals + assists})')
        skater = str((p.get('identity') or {}).get('position_group')) != 'G'
        if skater and points is not None and (goals is None) != (assists is None):
            # one of the two is blank: the points say what it is
            known = assists if goals is None else goals
            if points < known:
                check.bad(where, 'points', points, f'is less than his {"assists" if goals is None else "goals"} ({known})')
            elif goals is None:
                goals = points - known
            else:
                assists = points - known
        item = {
            'season': season, 'season_type': season_type, 'league_id': league_id,
            'league_name': _clean(row.get('league_name')), 'team': team,
            'team_abbrev': _clean(row.get('team_abbrev')),
            'age': check.float_(row, 'age', where, 13, 45),
            'gp': check.int_(row, 'gp', where, 0, 200), 'goals': goals, 'assists': assists, 'points': points,
            'pim': check.int_(row, 'pim', where, 0), 'plus_minus': check.int_(row, 'plus_minus', where),
            'shots': check.int_(row, 'shots', where, 0), 'ppg': check.float_(row, 'ppg', where, 0),
            'source_id': _clean(row.get('source_id')),
            'as_of_date': check.date(row, 'as_of_date', where),
            # Goalie columns (optional): without them a CSV goalie is rated at his league's baseline save%.
            'sv_pct': check.sv_pct(row, 'sv_pct', where),
            'shots_against': check.int_(row, 'shots_against', where, 0),
            'goals_against': check.int_(row, 'goals_against', where, 0),
            'saves': check.int_(row, 'saves', where, 0),
            'gaa': check.float_(row, 'gaa', where, 0),
            'minutes': check.float_(row, 'minutes', where, 0),
            'wins': check.int_(row, 'wins', where, 0),
            'losses': check.int_(row, 'losses', where, 0),
            'ot_losses': check.int_(row, 'ot_losses', where, 0),
            'shutouts': check.int_(row, 'shutouts', where, 0),
        }
        given = {k: v for k, v in item.items() if v is not None}
        # A row for a season the dataset already has corrects its filled cells; its league may be spelt otherwise.
        same = [r for r in p.get('seasons', []) if r.get('season') == season and r.get('season_type') == season_type
                and (canonical_league_id(r.get('league_id'), r.get('league_name'))
                     or str(r.get('league_id')).lower()) == league]
        copies = [r for r in same if team and _norm_team_name(r.get('team')) == _norm_team_name(team)]
        old = max(copies, key=_games) if copies else _same_row(same, {'team': team}, ())
        if old is None:
            for column, value in (('team', team), ('gp', item['gp'])):
                if value is None and not _clean(row.get(column)):
                    check.missing(where, column, 'missing; a new season row needs it')
            merged = {**item, 'level': None, 'goals': goals or 0, 'assists': assists or 0}
            merged = {k: v for k, v in merged.items() if v is not None or k in (
                'league_name', 'team', 'team_abbrev', 'level', 'age', 'gp', 'pim', 'plus_minus', 'shots', 'ppg',
                'source_id', 'as_of_date')}
        else:
            if skater and points is None and (goals is None) != (assists is None) and not (
                    old.get('goals') or old.get('assists')) and (old.get('points') or 0) >= (goals or assists or 0):
                # the season has points alone so far: they give the one of the two that is still blank
                given['assists' if assists is None else 'goals'] = (old.get('points') or 0) - (goals or assists or 0)
            merged = {**old, **given, 'league_id': old.get('league_id'), 'team': old.get('team')}
            if any(k in given for k in ('gp', 'goals', 'assists', 'points')) and 'ppg' not in given:
                merged['ppg'] = None
        if points is None and (old is None or goals is not None or assists is not None):
            merged['points'] = (merged.get('goals') or 0) + (merged.get('assists') or 0)
        elif skater and old is not None and points is not None and goals is None and assists is None:
            # points alone, for a season already here: they may not contradict its goals and assists. A row without
            # that split (0 goals, 0 assists and points) just gets the new points.
            split = (old.get('goals') or 0) + (old.get('assists') or 0)
            if split and points != split:
                check.bad(where, 'points', points, f'is not the goals plus assists already there ({split}); give those too')
        if 'sv_pct' not in given and merged.get('shots_against'):
            # the counts this row gives win over a stored percentage
            for column, sign in (('saves', 1), ('goals_against', -1)):
                if column in given:
                    share = merged[column] / merged['shots_against']
                    merged['sv_pct'] = round(share if sign > 0 else 1.0 - share, 4)
                    break
        if merged.get('sv_pct') is not None and not 0 <= merged['sv_pct'] <= 1:
            check.bad(where, 'shots_against', row.get('shots_against'), 'is smaller than the saves or goals against')
        gone = copies + [old]
        p['seasons'] = sorted([r for r in p.get('seasons', []) if all(r is not x for x in gone)] + [merged], key=lambda r: tuple(
            str(r.get(k) or '') for k in ('season', 'season_type', 'league_id', 'team')))
        credit(item.get('source_id'))

    for where, line, row in rows('rankings.csv'):
        p = owner(where, row)
        if p is None:
            continue
        rank = check.int_(row, 'rank', where, 1)
        size = check.int_(row, 'list_size', where, 1)
        if rank is None:
            if not _clean(row.get('rank')):
                check.missing(where, 'rank')
            continue
        source = _clean(row.get('source_id'))
        item = {
            'source_id': source, 'source_name': _clean(row.get('source_name')),
            'author': _clean(row.get('author')), 'published_date': check.date(row, 'published_date', where),
            'list_name': _clean(row.get('list_name')), 'rank': rank, 'list_size': size,
            'url': _clean(row.get('url')), 'notes': _clean(row.get('notes')),
        }
        if source is None:
            check.missing(where, 'source_id', 'missing; say whose ranking this is')
            continue
        junior = junior_draft_list(source)
        if junior:                      # older files: a junior league's draft is his junior pick, never a ranking
            p.setdefault('junior_draft', {'league': junior[0], 'year': junior[1], 'overall': rank, 'round': None})
            continue
        key = tuple(str(item[k] or '') for k in ('source_id', 'published_date', 'list_name'))
        if not once(('r', p['prospect_id'], *key), where, line, 'source_id', source, 'this player and ranking list'):
            continue
        fields = ('source_id', 'published_date', 'list_name')
        old = next((r for r in p.get('rankings', []) if tuple(str(r.get(k) or '') for k in fields) == key), None)
        merged = {**item} if old is None else {**old, **{k: v for k, v in item.items() if v is not None}}
        merged['list_size'] = merged.get('list_size') or rank
        if size is not None and rank > size:
            check.bad(where, 'rank', row.get('rank'), f'is larger than list_size {size}')
        merged['list_size'] = max(merged['list_size'], rank)
        p['rankings'] = sorted([r for r in p.get('rankings', []) if r is not old] + [merged],
                               key=lambda r: tuple(str(r.get(k) or '') for k in fields))
        credit(source, item.get('source_name'))

    for where, line, row in rows('tournaments.csv'):
        p = owner(where, row)
        if p is None:
            continue
        item = {
            'event_id': _clean(row.get('event_id')) or WJC_EVENT, 'season': check.season(row, where, required=False),
            'team': _clean(row.get('team')),
            'status': check.choice(row, 'status', where, ('named', 'played', 'unknown')),
            'gp': check.int_(row, 'gp', where, 0), 'goals': check.int_(row, 'goals', where, 0),
            'assists': check.int_(row, 'assists', where, 0),
            'points': check.int_(row, 'points', where, 0),
            'ppg': check.float_(row, 'ppg', where, 0), 'role': _clean(row.get('role')),
            'source_id': _clean(row.get('source_id')), 'as_of_date': check.date(row, 'as_of_date', where),
        }
        key = ('t', p['prospect_id'], item['event_id'], item['season'], _norm_team_name(item['team']))
        if not once(key, where, line, 'event_id', item['event_id'], 'this player and tournament'):
            continue
        old = _same_row([r for r in p.get('tournaments', []) if r.get('event_id') == item['event_id']],
                        item, ('season',))
        merged = {**item, 'status': item['status'] or 'named'} if old is None else \
            {**old, **{k: v for k, v in item.items() if v is not None}, 'team': old.get('team') or item['team']}
        p['tournaments'] = sorted([r for r in p.get('tournaments', []) if r is not old] + [merged], key=lambda r: tuple(
            str(r.get(k) or '') for k in ('event_id', 'team', 'season')))
        credit(item.get('source_id'))

    if not check.problems:
        out['credits'] = list(credits.values())
        out['prospects'] = sorted(by_id.values(), key=lambda p: str(p.get('prospect_id')))
        # The cell checks above cover the schema; anything they miss is still reported, by player.
        for error in validate_dataset(out):
            m = re.match(r'dataset\.prospects\[([0-9]+)\]\.?(.*)', error)
            check.problems.append(f"{out['prospects'][int(m[1])]['prospect_id']}: {m[2]}" if m else error)
    if check.problems:
        shown = check.problems[:CSV_MAX_REPORTED]
        more = len(check.problems) - len(shown)
        text = f'{len(check.problems)} problem(s) in {folder.name}:\n' + '\n'.join(shown)
        if more:
            text += f'\n... and {more} more'
        raise CsvImportError(text, check.problems)
    return out


def clean_csv_folder(folder, dest, base_dataset=None):
    """Copy the four CSV files of `folder` into the empty folder `dest` without the rows import_csv_folder refuses, so
    that one bad row does not stop an update. Returns what was left out, as import_csv_folder words it. CsvImportError
    when the folder cannot be used at all (a file that cannot be read, a column missing)."""
    folder, dest = pathlib.Path(folder), pathlib.Path(dest)
    for name in CSV_TEMPLATES:
        if (folder / name).is_file():
            (dest / name).write_bytes((folder / name).read_bytes())
    if not any(dest.iterdir()):
        import_csv_folder(folder, base_dataset)         # says why
    left = []
    while True:
        try:
            import_csv_folder(dest, base_dataset)
            return left
        except CsvImportError as err:
            lines, ids = {}, set()
            for problem in err.problems:
                if m := re.match(r'([\w]+\.csv):(\d+):', problem):
                    lines.setdefault(m[1], set()).add(int(m[2]))
                elif m := re.match(r'([a-z0-9][a-z0-9-]*): ', problem):
                    ids.add(m[1])
            if not sum([_drop_rows(dest / name, lines.get(name, ()), ids) for name in CSV_TEMPLATES]):
                raise
            left += err.problems


def _drop_rows(path, lines, ids):
    """Take the records that start on `lines`, or are of a prospect in `ids`, out of a CSV file. The header stays.
    Returns how many went."""
    if not path.is_file() or not (lines or ids):
        return 0
    text = _decode(path.read_bytes())
    skipped = 0
    first, _, rest = text.partition('\n')
    if first.strip().lower().startswith('sep='):
        text, skipped = rest, 1
        first = text.partition('\n')[0]
    delimiter = next((d for d in (',', ';', '\t')
                      if 'prospect_id' in [_header_key(c) for c in next(csv.reader([first], delimiter=d), [])]), None)
    if delimiter is None:
        return 0
    reader = csv.reader(io.StringIO(text, newline=''), delimiter=delimiter)
    keep, gone, line, at_id = [], 0, skipped + 1, None
    for cells in reader:
        at, line = line, skipped + reader.line_num + 1
        if at_id is None:
            at_id = [_header_key(c) for c in cells].index('prospect_id')
        elif at in lines or len(cells) > at_id and cells[at_id].strip() in ids:
            gone += 1
            continue
        keep.append(cells)
    with path.open('w', encoding='utf-8', newline='') as fh:
        csv.writer(fh, delimiter=delimiter).writerows(keep)
    return gone


def dataset_summary(dataset):
    counts = {'prospects': len(dataset.get('prospects', []))}
    for p in dataset.get('prospects', []):
        group = (p.get('identity') or {}).get('position_group', '?')
        status = (p.get('status') or {}).get('roster_status', '?')
        counts[f'group_{group}'] = counts.get(f'group_{group}', 0) + 1
        counts[f'status_{status}'] = counts.get(f'status_{status}', 0) + 1
        if (p.get('status') or {}).get('include_in_draft_pool_default'):
            counts['draft_pool_default'] = counts.get('draft_pool_default', 0) + 1
        m = p.get('model_outputs') or {}
        if m:
            counts['modeled'] = counts.get('modeled', 0) + 1
            if m.get('overall') is not None:
                counts.setdefault('overall_min', m['overall'])
                counts['overall_min'] = min(counts['overall_min'], m['overall'])
                counts.setdefault('overall_max', m['overall'])
                counts['overall_max'] = max(counts['overall_max'], m['overall'])
    return counts
