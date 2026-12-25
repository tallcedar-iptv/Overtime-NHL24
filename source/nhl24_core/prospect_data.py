"""Canonical prospects dataset: validation, derived features, model enrichment, CSV merge.

Offline and deterministic.  No network, no import-time I/O.  Canonical facts live in a
versioned JSON document validated against prospects_schema.json; derived features and
model outputs are recomputable and carry a version.  The evaluation feeds are fetched
only by explicit user action elsewhere; this module only merges/recomputes local data.
"""
from __future__ import annotations

import csv
import datetime as _dt
import hashlib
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


def _model_seasons(prospect):
    out = []
    for row in prospect.get('seasons', []):
        if row.get('season_type') != 'regular_season':
            continue
        gp = int(row.get('gp') or 0)
        if gp <= 0:
            continue
        goals, assists = row.get('goals'), row.get('assists')
        out.append({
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
                 'pick': draft.get('pick') or 0, 'team': draft.get('team') or ''}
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
    # Missing birth dates are estimated from the draft class year for the age curve only;
    # the canonical record stays null and the derived flags mark missing_birth_date.
    birth = ident.get('birth_date') or f'{int(target_year) - 18}-01-01'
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


def _season_rows(prospect):
    rows = [r for r in prospect.get('seasons', []) if r.get('season_type') == 'regular_season'
            and int(r.get('gp') or 0) > 0]
    rows.sort(key=lambda r: (str(r.get('season') or ''), int(r.get('gp') or 0)), reverse=True)
    return rows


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
        rows = _season_rows(p)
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
    rows = _season_rows(prospect)
    current = rows[0] if rows else None
    prior = None
    if current:
        for row in rows[1:]:
            if row.get('season') != current.get('season'):
                prior = row
                break
    flags = []
    if ident.get('birth_date') is None:
        flags.append('missing_birth_date')
    if current and sum(1 for r in rows if r.get('season') == current.get('season')) > 1:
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
    ranks = []
    for r in prospect.get('rankings', []):
        rv = r.get('rank')
        if isinstance(rv, int) and not isinstance(rv, bool) and rv > 0:
            ranks.append(rv)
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
        merged['notes'] = incoming.get('notes') or base.get('notes')
        by_id[pid] = merged
    out['prospects'] = sorted(by_id.values(), key=lambda p: str(p.get('prospect_id')))
    return out


def _csv_rows(path):
    if not path.exists():
        return []
    with path.open('r', encoding='utf-8-sig', newline='') as fh:
        return list(csv.DictReader(fh))


def _clean(value):
    if value is None:
        return None
    text = str(value).strip()
    return text if text != '' else None


def _int_or_none(value):
    value = _clean(value)
    if value is None:
        return None
    try:
        return int(float(value))
    except ValueError:
        return None


def _float_or_none(value):
    value = _clean(value)
    if value is None:
        return None
    try:
        out = float(value)
        return out if math.isfinite(out) else None
    except ValueError:
        return None


def _bool_or_none(value):
    value = _clean(value)
    if value is None:
        return None
    return value.lower() in ('1', 'true', 'yes', 'y')


class CsvImportError(ValueError):
    """Raised with every problem found in the CSV folder, one per line as 'file:line: column: message'."""

    def __init__(self, message, problems=None):
        super().__init__(message)
        self.problems = list(problems or [message])


CSV_MAX_REPORTED = 50
_DATE_RE = re.compile(r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
_SEASON_RE = re.compile(r'^[0-9]{4}-[0-9]{2}$')


class _CsvChecker:
    """Parses typed CSV cells and remembers every problem with its file, line and column."""

    def __init__(self):
        self.problems = []

    def bad(self, where, column, value, message):
        self.problems.append(f'{where}: {column}: {message} (got {value!r})')

    def int_(self, row, column, where, minimum=None):
        value = _clean(row.get(column))
        if value is None:
            return None
        try:
            number = float(value)
        except ValueError:
            self.bad(where, column, value, 'expected a whole number')
            return None
        if not math.isfinite(number) or number != int(number):
            self.bad(where, column, value, 'expected a whole number')
            return None
        if minimum is not None and number < minimum:
            self.bad(where, column, value, f'must be {minimum} or more')
            return None
        return int(number)

    def float_(self, row, column, where):
        value = _clean(row.get(column))
        if value is None:
            return None
        try:
            number = float(value)
        except ValueError:
            self.bad(where, column, value, 'expected a number')
            return None
        if not math.isfinite(number):
            self.bad(where, column, value, 'expected a number')
            return None
        return number

    def date(self, row, column, where):
        value = _clean(row.get(column))
        if value is None:
            return None
        try:
            if not _DATE_RE.match(value):
                raise ValueError
            _dt.date.fromisoformat(value)
        except ValueError:
            self.bad(where, column, value, 'expected a date as YYYY-MM-DD')
            return None
        return value

    def choice(self, row, column, where, allowed):
        value = _clean(row.get(column))
        if value is None:
            return None
        if value.upper() in allowed:
            return value.upper()
        self.bad(where, column, value, 'expected one of ' + ', '.join(sorted(allowed)))
        return None

    def sv_pct(self, row, column, where):
        number = self.float_(row, column, where)
        if number is None:
            return None
        if 1.0 < number <= 100.0:
            number = number / 100.0     # 91.5 -> 0.915
        if not 0.0 <= number <= 1.0:
            self.bad(where, column, row.get(column), 'expected a save percentage such as 0.915 or 91.5')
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


CSV_TEMPLATES = ('prospects.csv', 'season_stats.csv', 'rankings.csv', 'tournaments.csv')
CSV_TEMPLATES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'prospect_csv_templates')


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


def import_csv_folder(folder, base_dataset=None):
    """Upsert the four flat CSV templates into a canonical dataset (in memory).

    Re-importing the same files over the result changes nothing.  A blank cell never erases a value the base
    dataset already has.  Every bad cell is reported at once in one CsvImportError, as 'file:line: column: ...'.
    """
    folder = pathlib.Path(folder)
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

    def credit(sid, name=None):
        if sid and sid not in credits:
            credits[sid] = {'source_id': sid, 'name': name or sid, 'credit': sid}

    def rows(name):
        for line, row in enumerate(_csv_rows(folder / name), start=2):
            yield f'{name}:{line}', row

    def owner(name, where, row):
        pid = _clean(row.get('prospect_id'))
        if not pid:
            check.problems.append(f'{where}: prospect_id: missing')
            return None
        if pid not in by_id:
            check.problems.append(f'{where}: prospect_id: unknown prospect_id {pid!r} '
                                  '(add it to prospects.csv or the base dataset first)')
            return None
        return by_id[pid]

    for where, row in rows('prospects.csv'):
        pid = _clean(row.get('prospect_id'))
        if not pid:
            check.problems.append(f'{where}: prospect_id: missing')
            continue
        p = by_id.get(pid)
        new = p is None
        if new:
            p = {'prospect_id': pid, 'identity': {}, 'draft_class_year': 2027,
                 'status': {}, 'seasons': [], 'rankings': [], 'tournaments': [], 'provenance': []}
            by_id[pid] = p
        ident = p.setdefault('identity', {})
        _set_if(ident, 'name', _clean(row.get('name')))
        _set_if(ident, 'first_name', _clean(row.get('first_name')))
        _set_if(ident, 'last_name', _clean(row.get('last_name')))
        _set_if(ident, 'birth_date', check.date(row, 'birth_date', where))
        _set_if(ident, 'position', _clean(row.get('position')))
        _set_if(ident, 'position_group', check.choice(row, 'position_group', where, {'F', 'D', 'G'}))
        _set_if(ident, 'shoots', check.choice(row, 'shoots', where, {'L', 'R'}))
        _set_if(ident, 'height_cm', check.float_(row, 'height_cm', where))
        _set_if(ident, 'weight_kg', check.float_(row, 'weight_kg', where))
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
        _set_if(p, 'draft_class_year', check.int_(row, 'draft_class_year', where))
        status = p.setdefault('status', {})
        draft = dict(status.get('draft') or {})
        _set_if(draft, 'status', _clean(row.get('draft_status')))
        for column, key in (('draft_year', 'year'), ('draft_round', 'round'), ('draft_pick', 'pick'),
                            ('draft_overall', 'overall')):
            _set_if(draft, key, check.int_(row, column, where, minimum=1))
        _set_if(draft, 'team', _clean(row.get('draft_team')))
        draft.setdefault('status', 'not_drafted')
        for key in ('year', 'round', 'pick', 'overall', 'team'):
            draft.setdefault(key, None)
        status['draft'] = draft
        _set_if(status, 'roster_status', _clean(row.get('roster_status')))
        _set_if(status, 'include_in_draft_pool_default', _bool_or_none(row.get('include_in_draft_pool_default')))
        _set_if(status, 'current_team', _clean(row.get('current_team')))
        _set_if(status, 'current_league_id', _clean(row.get('current_league_id')))
        _set_if(status, 'current_team_level', _clean(row.get('current_team_level')))
        _set_if(status, 'as_of_date', check.date(row, 'as_of_date', where))
        status.setdefault('roster_status', 'unknown')
        status.setdefault('include_in_draft_pool_default', False)
        status.setdefault('current_team', None)
        status.setdefault('current_league_id', None)
        status.setdefault('current_team_level', 'unknown')
        status.setdefault('as_of_date', out.get('as_of_date'))
        source_ids = [x.strip() for x in (_clean(row.get('source_ids')) or '').split(';') if x.strip()]
        if source_ids:
            status['status_source'] = source_ids[0]
        status.setdefault('status_source', None)
        _set_if(p, 'notes', _clean(row.get('notes')))
        for sid in source_ids:
            credit(sid)
            _add_provenance(p, {'source_id': sid, 'covers': ['identity', 'status'],
                                'fetched_at_utc': out.get('generated_at_utc'),
                                'as_of_date': out.get('as_of_date'), 'url': '',
                                'credit': credits[sid].get('credit', sid), 'method': 'csv_import'})

    for where, row in rows('season_stats.csv'):
        p = owner('season_stats.csv', where, row)
        if p is None:
            continue
        season = _clean(row.get('season'))
        if season is None or not _SEASON_RE.match(season):
            check.bad(where, 'season', season, 'expected a season as YYYY-YY, e.g. 2026-27')
            continue
        league_id = _clean(row.get('league_id'))
        if league_id is None:
            check.bad(where, 'league_id', league_id, 'missing')
            continue
        goals = check.int_(row, 'goals', where, minimum=0)
        assists = check.int_(row, 'assists', where, minimum=0)
        points = check.int_(row, 'points', where, minimum=0)
        if points is None and (goals is not None or assists is not None):
            points = (goals or 0) + (assists or 0)       # a blank points cell used to rate the row as 0 points
        goals, assists, points = goals or 0, assists or 0, points or 0
        item = {
            'season': season, 'season_type': _clean(row.get('season_type')) or 'regular_season',
            'league_id': league_id,
            'league_name': _clean(row.get('league_name')), 'team': _clean(row.get('team')),
            'team_abbrev': _clean(row.get('team_abbrev')),
            'level': None,
            'age': check.float_(row, 'age', where),
            'gp': check.int_(row, 'gp', where, minimum=0) or 0, 'goals': goals, 'assists': assists,
            'points': points,
            'pim': check.int_(row, 'pim', where, minimum=0), 'plus_minus': check.int_(row, 'plus_minus', where),
            'shots': check.int_(row, 'shots', where, minimum=0), 'ppg': check.float_(row, 'ppg', where),
            'source_id': _clean(row.get('source_id')),
            'as_of_date': check.date(row, 'as_of_date', where),
        }
        # Goalie columns (optional): without them a CSV goalie was rated at his league's baseline save%.
        goalie = {
            'sv_pct': check.sv_pct(row, 'sv_pct', where),
            'shots_against': check.int_(row, 'shots_against', where, minimum=0),
            'goals_against': check.int_(row, 'goals_against', where, minimum=0),
            'saves': check.int_(row, 'saves', where, minimum=0),
            'gaa': check.float_(row, 'gaa', where),
            'minutes': check.float_(row, 'minutes', where),
            'wins': check.int_(row, 'wins', where, minimum=0),
            'losses': check.int_(row, 'losses', where, minimum=0),
            'ot_losses': check.int_(row, 'ot_losses', where, minimum=0),
            'shutouts': check.int_(row, 'shutouts', where, minimum=0),
        }
        if goalie['sv_pct'] is None and goalie['saves'] is not None and goalie['shots_against']:
            goalie['sv_pct'] = round(goalie['saves'] / goalie['shots_against'], 4)
        if goalie['sv_pct'] is None and goalie['goals_against'] is not None and goalie['shots_against']:
            goalie['sv_pct'] = round(1.0 - goalie['goals_against'] / goalie['shots_against'], 4)
        item.update({k: v for k, v in goalie.items() if v is not None})
        p['seasons'] = _merge_list(p.get('seasons', []), [item], ('season', 'season_type', 'league_id', 'team'))
        credit(item.get('source_id'))

    for where, row in rows('rankings.csv'):
        p = owner('rankings.csv', where, row)
        if p is None:
            continue
        rank = check.int_(row, 'rank', where, minimum=1)
        size = check.int_(row, 'list_size', where, minimum=1)
        if rank is None:
            check.bad(where, 'rank', row.get('rank'), 'missing')
            continue
        if size is not None and rank > size:
            check.bad(where, 'rank', row.get('rank'), f'is larger than list_size {size}')
            continue
        item = {
            'source_id': _clean(row.get('source_id')), 'source_name': _clean(row.get('source_name')),
            'author': _clean(row.get('author')), 'published_date': check.date(row, 'published_date', where),
            'list_name': _clean(row.get('list_name')), 'rank': rank,
            'list_size': size or rank, 'url': _clean(row.get('url')),
            'notes': _clean(row.get('notes')),
        }
        p['rankings'] = _merge_list(p.get('rankings', []), [item], ('source_id', 'published_date', 'list_name'))
        credit(item.get('source_id'), item.get('source_name'))

    for where, row in rows('tournaments.csv'):
        p = owner('tournaments.csv', where, row)
        if p is None:
            continue
        item = {
            'event_id': _clean(row.get('event_id')) or WJC_EVENT, 'season': _clean(row.get('season')),
            'team': _clean(row.get('team')), 'status': _clean(row.get('status')) or 'named',
            'gp': check.int_(row, 'gp', where, minimum=0), 'goals': check.int_(row, 'goals', where, minimum=0),
            'assists': check.int_(row, 'assists', where, minimum=0),
            'points': check.int_(row, 'points', where, minimum=0),
            'ppg': check.float_(row, 'ppg', where), 'role': _clean(row.get('role')),
            'source_id': _clean(row.get('source_id')), 'as_of_date': check.date(row, 'as_of_date', where),
        }
        p['tournaments'] = _merge_list(p.get('tournaments', []), [item], ('event_id', 'team', 'season'))
        credit(item.get('source_id'))

    if check.problems:
        shown = check.problems[:CSV_MAX_REPORTED]
        more = len(check.problems) - len(shown)
        text = f'{len(check.problems)} problem(s) in {folder.name}:\n' + '\n'.join(shown)
        if more:
            text += f'\n... and {more} more'
        raise CsvImportError(text, check.problems)
    out['credits'] = list(credits.values())
    out['prospects'] = sorted(by_id.values(), key=lambda p: str(p.get('prospect_id')))
    assert_valid(out)
    return out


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
