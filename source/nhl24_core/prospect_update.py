"""Headless game apply for the optional 2027 prospects update.

Works on an open roster `World` (in practice a RosterCustom save copy) using the bundled
credited seed or a caller-supplied canonical dataset.  Every prospect in the default
draft pool is created as a normal undrafted prospect row (draftyear = target class,
draftteam/round/pick/proteam = 0) on a matching CHL/European team row where the game
has one, or team 0 with a ZBac key only (the stock pattern for players without a club
row).  Existing matching players outside NHL/AHL clubs are updated in place
(idempotent re-runs); NHL/AHL roster players are never touched.  No network, no I/O
except loading the requested dataset.  Callers own saving/undo/backups.
"""
from __future__ import annotations

import datetime as _dt

from . import lineups, players, prospect_data, prospect_model, update
from .errors import EditError
from .world import CODES, ROW_LIMIT

SOURCE_LABEL = '2027/2028 prospects seed (CHL/NCAA/Hockey Canada/rankings; credited in NOTICE.md)'
PROSPECT_TAGS = ('YKzW', 'vgWu', 'ccjU', 'tTfW', 'VrPQ', 'dbBW', 'AEHM', 'QOur', 'dCnv', 'ywRO',
                 'BQVU', 'kKYN', 'Uyza', 'GKKz', 'oENT', 'kKhd', 'IhDG', 'GowQ', 'LoVD', 'tmHg', 'tUvy',
                 'DECd', 'BXgY', 'SvcL', 'rhhC', 'pPaD', 'CbNl')
POSITION_MAP = {'C': 'C', 'LW': 'LW', 'RW': 'RW', 'LD': 'LD', 'RD': 'RD', 'D': 'LD', 'F': 'C', 'G': 'G'}


def load_plan(dataset=None, dataset_path=None, as_of=None):
    """Load/enrich the canonical dataset and evaluate every default-pool prospect.

    Returns {'dataset_id','as_of','entries','skipped'} where each entry has the canonical
    prospect and the full prospect_model result.  Prospects outside the default pool
    (e.g. a non-target 2028 context player) are skipped with a reason.
    """
    if dataset is None:
        dataset = prospect_data.load_dataset(dataset_path)
    enriched = prospect_data.enrich_dataset(dataset)
    date = as_of or enriched.get('as_of_date') or enriched.get('generated_at_utc', '')[:10]
    entries, skipped = [], []
    for prospect in enriched.get('prospects', []):
        ident = prospect.get('identity') or {}
        status = prospect.get('status') or {}
        name = ident.get('name') or prospect.get('prospect_id')
        if not status.get('include_in_draft_pool_default'):
            skipped.append({'prospect_id': prospect.get('prospect_id'), 'name': name,
                            'reason': 'not in the default draft pool (non-target class or NHL/AHL)'})
            continue
        if status.get('roster_status') in ('nhl_roster', 'ahl_roster'):
            skipped.append({'prospect_id': prospect.get('prospect_id'), 'name': name,
                            'reason': 'on an NHL/AHL roster (centre_ice scope)'})
            continue
        if not ident.get('birth_date'):
            skipped.append({'prospect_id': prospect.get('prospect_id'), 'name': name,
                            'reason': 'missing exact birth date; add it via a refresh/CSV before creating in game'})
            continue
        model_player = prospect_data.canonical_to_model_player(prospect, prospect.get('derived'))
        result = prospect_model.evaluate_player(model_player, as_of=date)
        if result.get('status') != 'ok':
            skipped.append({'prospect_id': prospect.get('prospect_id'), 'name': name,
                            'reason': result.get('reason') or 'model had no usable season stats'})
            continue
        entries.append({'prospect': prospect, 'result': result})
    return {'dataset_id': enriched.get('dataset_id'), 'as_of': date,
            'scope': enriched.get('scope') or {}, 'entries': entries, 'skipped': skipped,
            'dataset_hash': prospect_data.dataset_hash(enriched)}


def _norm(text):
    return update.norm(str(text or ''))


def _team_lookup(world):
    """normalized full name / city / abbreviation -> team number for teams the game has."""
    out = {}
    for number in range(1, 700):
        try:
            full, short, _colors = world.look(number)
        except Exception:
            break
        name = world.team_names.get(number) or ''
        if not (full or short or name):
            continue
        for text in (full, name, short):
            key = _norm(text)
            if key and key not in out:
                out[key] = number
    return out


def _game_position(prospect):
    ident = prospect.get('identity') or {}
    raw = str(ident.get('position') or 'C').upper().strip()
    if '/' in raw:
        raw = raw.split('/')[0].strip()
    if raw == 'D':
        return 'RD' if ident.get('shoots') == 'R' else 'LD'
    pos = POSITION_MAP.get(raw, 'C')
    if pos == 'D':
        return 'RD' if ident.get('shoots') == 'R' else 'LD'
    return pos


def _split_name(name):
    parts = str(name or '').strip().split()
    if not parts:
        return 'Prospect', 'Player'
    if len(parts) == 1:
        return parts[0], parts[0]
    return ' '.join(parts[:-1]), parts[-1]


def _team_for(world, prospect, lookup=None):
    ident = prospect.get('identity') or {}
    status = prospect.get('status') or {}
    level = status.get('current_team_level')
    if level in ('ncaa', 'nhl', 'ahl'):
        return 0, ''
    team = status.get('current_team')
    key = _norm(team)
    if key:
        lookup = lookup if lookup is not None else _team_lookup(world)
        number = lookup.get(key)
        if number is not None:
            return number, world.team_name(number)
    return 0, ''


def _existing_index(world):
    out = {}
    for w in world.named():
        last = _norm(world.last(w))
        try:
            birth = players.birth(world, w)
        except Exception:
            birth = ''
        if last and birth:
            out.setdefault((last, birth), []).append(w)
    return out


def _draft_class_year(prospect, meta):
    """Game draft class for a prospect: unsigned drafted amateurs are folded into the target pool year;
    undrafted amateurs keep their own class (2027, 2028, ...)."""
    status = prospect.get('status') or {}
    if status.get('roster_status') == 'drafted_amateur':
        return int(meta.get('target_year') or 2027)
    try:
        year = int(prospect.get('draft_class_year') or 0)
    except (TypeError, ValueError):
        year = 0
    return year or int(meta.get('target_year') or 2027)


def _desired_bio(prospect, result, meta):
    ident = prospect.get('identity') or {}
    first, last = _split_name(ident.get('name'))
    birth = ident.get('birth_date')
    birth_year = int(birth[:4])
    draft_year = _draft_class_year(prospect, meta)
    return {
        'first': first, 'last': last,
        'YKzW': max(0, min(255, draft_year - 1900)),
        'vgWu': 0, 'ccjU': 0, 'tTfW': 0, 'VrPQ': 0, 'dbBW': 0,
        'AEHM': 1, 'QOur': 1, 'dCnv': 1, 'ywRO': 1, 'BQVU': 1, 'kKYN': 1, 'Uyza': 0,
        'rhhC': 0, 'GKKz': max(0, min(255, birth_year + 28 - 1900)),
        'oENT': 0, 'kKhd': 0, 'IhDG': 0, 'GowQ': 0, 'LoVD': 0, 'tmHg': 0, 'tUvy': 0,
        'DECd': 0, 'BXgY': 0, 'SvcL': 0,
        'pPaD': players.HEADS['G' if result.get('group') == 'G' else 'S'],
        'CbNl': players.HEADS['G' if result.get('group') == 'G' else 'S'],
    }


def _bio_matches(world, w, desired):
    for tag, value in desired.items():
        if tag in ('first', 'last'):
            continue
        if tag not in world.fields['ubPc']:
            continue
        if world.bio(w, tag) != value:
            return False
    return True


def _rating_matches(world, w, result):
    if w not in world.rated:
        return False
    if world.overall(w) != result.get('projected_current_ovr'):
        return False
    if world.rating(w, 'QoMA') != (result.get('potential_tier') or {}).get('code'):
        return False
    if world.rating(w, 'mBef') != (result.get('potential_letter') or {}).get('raw_field_value'):
        return False
    style = (result.get('player_type') or {}).get('raw_field_value')
    if style is not None and world.rating(w, 'QgFs') != style:
        return False
    for key, value in (result.get('attribute_targets') or {}).items():
        tag = players.tags('G' if result.get('group') == 'G' else ('D' if result.get('group') == 'D' else 'F')).get(key)
        if tag and world.rating(w, tag) != value:
            return False
    return True


def _write_prospect(world, w, prospect, result, desired, created=False):
    """Write the model's ratings/potential and prospect bio fields onto an existing/new player row."""
    group = 'G' if result.get('group') == 'G' else ('D' if result.get('group') == 'D' else 'F')
    # Clear template career/contract/etc. fields and explicitly set the prospect shape.
    for tag in players.BLANK:
        if tag in world.fields['ubPc']:
            world.set_bio(w, tag, 0)
    for tag in PROSPECT_TAGS:
        if tag not in world.fields['ubPc']:
            continue
        if tag in ('pPaD', 'CbNl'):
            world.set_bio(w, tag, players.HEADS['G' if group == 'G' else 'S'])
        else:
            world.set_bio(w, tag, desired.get(tag, 0))
    # Ensure the generic head applies even if the template already had a real head (>60000 check inside create);
    # for a newly created player players.create has already chosen the generic head.
    world.set_rating(w, 'hFLF', int(result['projected_current_ovr']))
    world.set_rating(w, 'QoMA', int(result['potential_tier']['code']))
    world.set_rating(w, 'mBef', int(result['potential_letter']['raw_field_value']))
    world.set_rating(w, 'QgFs', int(result['player_type']['raw_field_value']))
    world.set_rating(w, 'wZsE', 3)
    attrs = result.get('attribute_targets') or {}
    if attrs:
        try:
            players.set_attributes(world, w, attrs)
        except (KeyError, EditError):
            pass
    world.set_rating(w, 'hFLF', int(result['projected_current_ovr']))
    world.set_bio(w, 'dXSB', world.club(w))
    world.set_bio(w, 'dbBW', 0)


def _create(world, prospect, result, desired, team):
    ident = prospect.get('identity') or {}
    first, last = _split_name(ident.get('name'))
    position = _game_position(prospect)
    if position not in ('C', 'LW', 'RW', 'LD', 'RD', 'G'):
        position = 'C'
    if not any(world.templates(p) for p in ('C', 'LW', 'RW', 'LD', 'RD', 'G')):
        raise EditError('This roster has no templates for a new player.')
    if not world.templates(position):
        fallback = {'LD': 'C', 'RD': 'C', 'C': 'LW', 'LW': 'C', 'RW': 'C', 'G': 'C'}.get(position, 'C')
        if world.templates(fallback):
            position = fallback
    spec = {
        'first': first, 'last': last, 'position': position,
        'birth': ident.get('birth_date'),
        'overall': int(result['projected_current_ovr']),
        'hand': 'R' if ident.get('shoots') == 'R' else 'L',
        'height': max(54, min(85, int(round((ident.get('height_cm') or 183) / 2.54)))),
        'weight': max(120, min(375, int(round((ident.get('weight_kg') or 82) * 2.20462)))),
        'type': result['player_type']['code'],
        'role': int(result['potential_tier']['code']),
        'potential': result['potential_letter']['value'],
    }
    country = ident.get('nationality')
    if country in players.COUNTRY:
        spec['country'] = country
    if ident.get('hometown'):
        spec['birthplace'] = ident['hometown']
    w = players.create(world, spec)
    # players.create() adds him to VoEQ; prospects are either on a club row or key-only (team 0).
    world.free.difference_update(world.keys_of.get(w, ()))
    world._free_changed = True
    if team:
        if len(world.teams.get(team, ())) >= ROW_LIMIT:
            team = 0
    if team:
        world.join(w, team)
        world.set_bio(w, 'dbBW', 0)
        number = world.free_number(team, w)
        world.set_number(w, number)
        row = world.club_row(w)
        if row is not None:
            if 'hSZj' in world.row_fields:
                row['hSZj'] = 1
            if 'QgFs' in world.row_fields:
                row['QgFs'] = int(result['player_type']['raw_field_value'])
            if 'mCcl' in world.row_fields:
                row['mCcl'] = 0
    else:
        world.set_bio(w, 'dXSB', 0)
        world.set_bio(w, 'dbBW', 0)
    _write_prospect(world, w, prospect, result, desired, created=True)
    return w


def _plan_entry(world, preview, prospect, result, lookup, existing):
    ident = prospect.get('identity') or {}
    status = prospect.get('status') or {}
    name = ident.get('name') or prospect.get('prospect_id')
    first, last = _split_name(name)
    birth = ident.get('birth_date')
    matches = []
    for w in existing.get((_norm(last), birth), ()):
        if update.same_first(_norm(world.first(w)), _norm(first)):
            matches.append(w)
    matches.sort(key=lambda w: w)
    if matches:
        w = matches[0]
        club = world.club(w)
        if 1 <= club <= 68:
            return {'key': f"prospect:{prospect.get('prospect_id')}", 'action': 'skip', 'id': w,
                    'name': name, 'position': world.position(w), 'team': CODES.get(club, ''),
                    'text': f'Already in the game on {world.where(club)}; NHL/AHL player left alone.',
                    'reason': 'NHL/AHL roster player', 'prospect_id': prospect.get('prospect_id')}
        team, team_name = _team_for(world, prospect, lookup)
        desired = {'first': first, 'last': last, **_desired_bio(
            prospect, result, {'target_year': (preview.get('scope') or {}).get('target_draft_year') or 2027})}
        same_bio = _bio_matches(world, w, {k: v for k, v in desired.items() if k not in ('first', 'last')})
        same_rating = _rating_matches(world, w, result)
        if same_bio and same_rating:
            return {'key': f"prospect:{prospect.get('prospect_id')}", 'action': 'same', 'id': w,
                    'name': name, 'position': world.position(w), 'team': world.team_name(club) if club else '',
                    'text': f'Already up to date ({world.position(w)}, overall {world.overall(w)}).',
                    'reason': '', 'prospect_id': prospect.get('prospect_id')}
        return {'key': f"prospect:{prospect.get('prospect_id')}", 'action': 'update', 'id': w,
                'name': name, 'position': world.position(w), 'team': world.team_name(club) if club else '',
                'text': f"Update: overall {world.overall(w) if w in world.rated else '?'} -> "
                        f"{result['projected_current_ovr']}, {result['potential_tier']['name']} potential"
                        + (f", draft class {1900 + desired['YKzW']}" if desired['YKzW'] != 255 else ''),
                'reason': '', 'prospect_id': prospect.get('prospect_id'),
                'desired': desired, 'result': result, 'prospect': prospect}
    team, team_name = _team_for(world, prospect, lookup)
    desired = {'first': first, 'last': last, **_desired_bio(
        prospect, result, {'target_year': (preview.get('scope') or {}).get('target_draft_year') or 2027})}
    if not world.templates(_game_position(prospect)):
        position = _game_position(prospect)
        if not any(world.templates(p) for p in ('C', 'LW', 'RW', 'LD', 'RD', 'G')):
            return {'key': f"prospect:{prospect.get('prospect_id')}", 'action': 'skip', 'id': None,
                    'name': name, 'position': position, 'team': '',
                    'text': 'No player template is available in this roster.', 'reason': 'no templates',
                    'prospect_id': prospect.get('prospect_id')}
    return {'key': f"prospect:{prospect.get('prospect_id')}", 'action': 'add', 'id': None,
            'name': name, 'position': _game_position(prospect), 'team': team_name,
            'text': f"New: {result['group']} overall {result['projected_current_ovr']}, "
                    f"{result['potential_tier']['name']} potential ({result['confidence']} confidence)"
                    + (f" on {team_name}" if team_name else ', team 0 key only')
                    + f", draft class {1900 + desired['YKzW']}",
            'reason': '', 'prospect_id': prospect.get('prospect_id'), 'team_no': team,
            'desired': desired, 'result': result, 'prospect': prospect}


def preview(world, dataset=None, dataset_path=None, as_of=None):
    """Plan the prospects update against `world` without changing it."""
    loaded = load_plan(dataset=dataset, dataset_path=dataset_path, as_of=as_of)
    lookup = _team_lookup(world)
    existing = _existing_index(world)
    changes, skipped = [], list(loaded.get('skipped') or [])
    for entry in loaded['entries']:
        try:
            row = _plan_entry(world, loaded, entry['prospect'], entry['result'], lookup, existing)
        except EditError as exc:
            row = {'key': f"prospect:{entry['prospect'].get('prospect_id')}", 'action': 'skip', 'id': None,
                   'name': (entry['prospect'].get('identity') or {}).get('name'), 'position': '',
                   'team': '', 'text': str(exc), 'reason': str(exc),
                   'prospect_id': entry['prospect'].get('prospect_id')}
        changes.append(row)
        if row['action'] == 'skip':
            skipped.append({'prospect_id': row.get('prospect_id'), 'name': row.get('name'),
                            'reason': row.get('reason') or row.get('text')})
    counts = {'add': 0, 'update': 0, 'same': 0, 'skip': 0}
    for c in changes:
        counts[c['action']] = counts.get(c['action'], 0) + 1
    target_year = (loaded.get('scope') or {}).get('target_draft_year') or 2027
    classes = sorted({_draft_class_year(entry['prospect'], {'target_year': target_year})
                      for entry in loaded['entries']})
    return {'dataset_id': loaded.get('dataset_id'), 'dataset_hash': loaded.get('dataset_hash'),
            'as_of': loaded.get('as_of'), 'source': SOURCE_LABEL,
            'target_year': target_year, 'draft_classes': classes,
            'counts': counts, 'changes': changes, 'skipped': skipped,
            'notes': [f"Prospects dataset: {len(loaded['entries'])} evaluated, "
                      f"{counts['add']} new, {counts['update']} updated, {counts['same']} already up to date, "
                      f"{counts['skip']} skipped."]}


def apply(world, plan_or_dataset, *, skip=(), take=()):
    """Apply a preview plan (or preview a dataset first) to `world`; returns {'changed','ids','counts','notes'}.

    No save is written here; the caller wraps this in its normal backup/undo/save transaction.
    """
    plan = plan_or_dataset if isinstance(plan_or_dataset, dict) and 'changes' in plan_or_dataset else preview(world, plan_or_dataset)
    skip = set(skip)
    added, updated, failed, touched_teams = [], [], [], set()
    for change in plan.get('changes', []):
        if change.get('action') not in ('add', 'update'):
            continue
        if change.get('key') in skip:
            continue
        result = change.get('result')
        prospect = change.get('prospect')
        desired = change.get('desired') or {}
        if not result or not prospect:
            failed.append(f"{change.get('name')}: missing model result or prospect record")
            continue
        try:
            if change['action'] == 'add':
                team = change.get('team_no') or 0
                w = _create(world, prospect, result, desired, team)
                added.append(w)
                if team:
                    touched_teams.add(team)
                change['id'] = w
            else:
                w = change.get('id')
                if w is None or w not in world.at:
                    failed.append(f"{change.get('name')}: player no longer exists")
                    continue
                _write_prospect(world, w, prospect, result, desired, created=False)
                updated.append(w)
        except EditError as exc:
            failed.append(f"{change.get('name')}: {exc}")
    for team in sorted(touched_teams):
        try:
            lineups.refill(world, team)
        except EditError as exc:
            failed.append(f"{world.team_name(team)} lines: {exc}")
    return {'changed': bool(added or updated), 'ids': added + updated, 'added': added, 'updated': updated,
            'failed': failed, 'notes': list(plan.get('notes') or [])}
