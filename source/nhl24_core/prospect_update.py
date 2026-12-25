"""Headless game apply for the optional prospects update.

Works on an open roster `World` (in practice a RosterCustom save copy) using the bundled
credited seed or a caller-supplied canonical dataset.  Every prospect in the default
draft pool is created as a normal undrafted prospect row (drafteam/round/pick/proteam = 0)
on a visible team row (matching CHL/European club when known, otherwise a team of the same
league, his country's national teams or leagues, or Top Prospects) so the game's
Franchise/draft roster includes him; one that no team has room for is listed by name.  The
game calendar is fixed at 2024 (Franchise starts 2023-24), so the real classes 2027 to 2031
are written into the game's 2024 to 2028 draft years.  Existing matching players
outside NHL/AHL clubs are updated in place (idempotent re-runs); NHL/AHL roster players
are never touched.  No network, no I/O except loading the requested dataset.  Callers
own saving/undo/backups.
"""
from __future__ import annotations

import collections
import unicodedata

from . import lineups, overall, players, prospect_data, prospect_model, update
from .errors import EditError
from .world import BIO, CODES, GOALIE, ROW_LIMIT, SKATER

SOURCE_LABEL = 'Prospects seed (CHL/NCAA/Hockey Canada/rankings; credited in NOTICE.md)'
# The game's Franchise calendar is fixed at 2024 (2023-24 start). The real class of the dataset's target year (2027)
# is the game's 2024 draft, and every later class follows at the same distance (2028 -> 2025 ... 2031 -> 2028).
GAME_TARGET_DRAFT_YEAR = 2024
DRAFT_CLASSES = 5                   # the target class and the four after it
COUNTRY_TOKENS = {
    'CAN': 'canada', 'USA': 'usa', 'RUS': 'russia', 'SWE': 'sweden', 'CZE': 'czech',
    'FIN': 'finland', 'SUI': 'switzerland', 'SVK': 'slovakia', 'GER': 'germany',
    'AUT': 'austria', 'ITA': 'italy', 'KAZ': 'kazak', 'FRA': 'france', 'LVA': 'latvia',
}
TEAM_ALIASES = {
    'soogreyhounds': 116,
    'bramptonsteelheads': 107,
}
# where the game keeps each league's clubs (team numbers, first and one past the last)
LEAGUE_TEAMS = {'ohl': (99, 119), 'qmjhl': (119, 137), 'whl': (137, 159), 'top': (159, 161),
                'allsvenskan': (163, 177), 'shl': (177, 191), 'liiga': (191, 206), 'del': (207, 221),
                'czech': (221, 235), 'nl': (235, 249), 'other_europe': (250, 269)}
CHL = ('ohl', 'qmjhl', 'whl')
# the game's leagues a dataset league's clubs can be in (a junior side shares its name with the senior club)
CLUB_LEAGUES = {**{k: (k,) for k in CHL}, 'shl': ('shl', 'allsvenskan'), 'allsvenskan': ('allsvenskan', 'shl'),
                'j20_nationell': ('shl', 'allsvenskan'), 'liiga': ('liiga',), 'u20_sm_sarja': ('liiga',),
                'czech': ('czech',), 'czech_u20': ('czech',), 'nl': ('nl',), 'del': ('del',)}
COUNTRY_LEAGUES = {'CAN': CHL, 'SWE': ('shl', 'allsvenskan'), 'FIN': ('liiga',), 'CZE': ('czech',),
                   'SVK': ('czech',), 'GER': ('del',), 'SUI': ('nl',), 'AUT': ('other_europe',),
                   'ITA': ('other_europe',), 'FRA': ('other_europe',)}
PROSPECT_TAGS = ('YKzW', 'vgWu', 'ccjU', 'tTfW', 'VrPQ', 'dbBW', 'AEHM', 'QOur', 'dCnv', 'ywRO',
                 'BQVU', 'kKYN', 'Uyza', 'GKKz', 'oENT', 'kKhd', 'IhDG', 'GowQ', 'LoVD', 'tmHg', 'tUvy',
                 'DECd', 'BXgY', 'SvcL', 'rhhC', 'pPaD', 'CbNl')
POSITION_MAP = {'C': 'C', 'LW': 'LW', 'RW': 'RW', 'LD': 'LD', 'RD': 'RD', 'D': 'LD', 'F': 'C', 'G': 'G'}


def load_dataset_with_csv(dataset=None, dataset_path=None, csv_folder=None):
    """The canonical dataset (bundled seed by default) with a hand-filled CSV folder upserted over it, if given.

    CSV rows win over the seed for the cells they fill; blank cells keep the seed's facts (see
    docs/PROSPECT_CSV_IMPORT.md).  Raises prospect_data.CsvImportError listing every bad cell.
    """
    if dataset is None:
        dataset = prospect_data.load_dataset(dataset_path)
    if csv_folder:
        dataset = prospect_data.import_csv_folder(csv_folder, base_dataset=dataset)
    return dataset


def load_plan(dataset=None, dataset_path=None, as_of=None, csv_folder=None):
    """Load/enrich the canonical dataset and evaluate every default-pool prospect.

    Returns {'dataset_id','as_of','entries','skipped'} where each entry has the canonical
    prospect and the full prospect_model result.  Prospects the dataset leaves out of the draft
    pool, on NHL/AHL rosters, or of a class outside the five from the target year are skipped
    with a reason.
    """
    dataset = load_dataset_with_csv(dataset, dataset_path, csv_folder)
    enriched = prospect_data.enrich_dataset(dataset)
    date = as_of or enriched.get('as_of_date') or enriched.get('generated_at_utc', '')[:10]
    first_class = int((enriched.get('scope') or {}).get('target_draft_year') or 2027)
    last_class = first_class + DRAFT_CLASSES - 1
    entries, skipped = [], []
    duplicate_of = {dup: kept for kept, dup in prospect_data.find_duplicates(enriched)}
    for prospect in enriched.get('prospects', []):
        ident = prospect.get('identity') or {}
        status = prospect.get('status') or {}
        name = ident.get('name') or prospect.get('prospect_id')
        if prospect.get('prospect_id') in duplicate_of:
            skipped.append({'prospect_id': prospect.get('prospect_id'), 'name': name,
                            'reason': f"same player as {duplicate_of[prospect.get('prospect_id')]} "
                                      '(same birth date and name); only that record is used'})
            continue
        if not status.get('include_in_draft_pool_default'):
            skipped.append({'prospect_id': prospect.get('prospect_id'), 'name': name,
                            'reason': 'left out of the draft pool in the data'})
            continue
        if status.get('roster_status') in ('nhl_roster', 'ahl_roster'):
            skipped.append({'prospect_id': prospect.get('prospect_id'), 'name': name,
                            'reason': 'on an NHL/AHL roster (centre_ice scope)'})
            continue
        year = _draft_class_year(prospect, {'target_year': first_class})
        if not first_class <= year <= last_class:
            skipped.append({'prospect_id': prospect.get('prospect_id'), 'name': name,
                            'reason': f'draft class {year} is outside {first_class} to {last_class}'})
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


def _norm_team(text):
    """ASCII, case-folded, alphanumeric team/league key (handles ligatures and accents)."""
    text = str(text or '')
    for old, new in (('œ', 'oe'), ('Œ', 'OE'), ('æ', 'ae'), ('Æ', 'AE'), ('ø', 'o'), ('Ø', 'O'),
                     ('ł', 'l'), ('Ł', 'L'), ('đ', 'd'), ('Đ', 'D'), ('ß', 'ss')):
        text = text.replace(old, new)
    text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode('ascii').lower()
    return ''.join(ch for ch in text if ch.isalnum())


class _Places:
    """Which teams the game has, their league and how many roster rows each will have once the plan is applied."""

    def __init__(self, world):
        self.world = world
        self.keys, self.rows, self.names = {}, {}, {}
        for number in range(1, 400):
            try:
                full, short, _colors = world.look(number)
            except Exception:
                continue
            name = world.team_names.get(number) or ''
            if not (full or short or name):
                continue
            keys = []
            for text in (full, name, short):
                key = _norm_team(text)
                if len(key) >= 4 and key not in keys:
                    keys.append(key)
            self.keys[number] = keys
            self.names[number] = _norm_team(full) + ' ' + _norm_team(name)
            self.rows[number] = len(world.teams.get(number, ()))
        self._countries = {}

    def open(self, number):
        return number in self.rows and self.rows[number] < ROW_LIMIT

    def league(self, *leagues):
        return [n for key in leagues for n in range(*LEAGUE_TEAMS[key]) if n in self.rows]

    def emptiest(self, numbers):
        open_ = [n for n in numbers if self.open(n)]
        return min(open_, key=lambda n: (self.rows[n], n)) if open_ else None

    def country(self, code):
        """National teams of a country, juniors first then worlds then senior (women's teams excluded)."""
        if code not in self._countries:
            token, ranked = COUNTRY_TOKENS.get(code), []
            for number in range(318, 368):
                keys = self.names.get(number, '')
                if token and token in keys and 'women' not in keys:
                    ranked.append((0 if 'mensjuniors' in keys else 1 if 'mensworlds' in keys else 2, number))
            self._countries[code] = [number for _priority, number in sorted(ranked)]
        return self._countries[code]


def _match_team(places, text, numbers, exact=False):
    key = _norm_team(text)
    if not key:
        return None
    if key in TEAM_ALIASES and TEAM_ALIASES[key] in numbers:
        return TEAM_ALIASES[key]
    best = None
    for number in numbers:
        for k in places.keys.get(number, ()):
            if key == k:
                return number
            if not exact and (key.startswith(k) or k in key) and (best is None or len(k) > best[0]):
                best = (len(k), number)
    return best[1] if best else None


def _country_code(prospect):
    ident = prospect.get('identity') or {}
    code = str(ident.get('nationality') or '').upper().strip()
    if code in COUNTRY_TOKENS:
        return code
    status = prospect.get('status') or {}
    league = prospect_data.canonical_league_id(status.get('current_league_id')) or str(status.get('current_league_id') or '').lower()
    team = str(status.get('current_team') or '').lower()
    if 'ushl' in league or 'ntdp' in team or 'usa' in team:
        return 'USA'
    return ''


def _team_for(places, prospect):
    """A visible team for a prospect and take its roster row: (team number, name), (0, '') when no team fits.

    His own club when the game has it and it has room; else the emptiest club of his league; then his country's
    national teams and leagues, Top Prospects, the Canadian junior leagues and the other European leagues. He is never
    put on another country's national team.
    """
    status = prospect.get('status') or {}
    level = str(status.get('current_team_level') or '').lower()
    if level in ('nhl', 'ahl'):
        return 0, ''
    league = prospect_data.canonical_league_id(status.get('current_league_id')) or ''
    own = CLUB_LEAGUES.get(league, ())
    number = None
    if own:
        number = _match_team(places, status.get('current_team'), places.league(*own))
    elif not league and level in ('junior', 'euro_junior', 'euro_pro'):
        number = _match_team(places, status.get('current_team'), places.league(*LEAGUE_TEAMS), exact=True)
    if number is not None and not places.open(number):
        number = None
    code = _country_code(prospect)
    if number is None and own:
        number = places.emptiest(places.league(own[0]))
    if number is None:
        number = next((n for n in places.country(code) if places.open(n)), None)
    for leagues in (COUNTRY_LEAGUES.get(code, ()), ('top',), CHL,
                    ('allsvenskan', 'shl', 'liiga', 'del', 'czech', 'nl', 'other_europe')):
        if number is None and leagues:
            number = places.emptiest(places.league(*leagues))
    if number is None:
        return 0, ''
    places.rows[number] += 1
    return number, places.world.team_name(number)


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


def _split_name(name, first_name=None, last_name=None):
    """(first, last) for the game; suffixes and surname particles stay with the surname (see name_parts)."""
    return prospect_data.name_parts(name, first_name, last_name)


def _ident_names(ident):
    return _split_name(ident.get('name'), ident.get('first_name'), ident.get('last_name'))



def _existing_index(world, by_birth=None):
    """(surname key, birth date) -> game players; also fills `by_birth` (birth date -> players) when given."""
    out = {}
    for w in world.named():
        last = prospect_data.surname_key(world.last(w))
        try:
            birth = players.birth(world, w)
        except Exception:
            birth = ''
        if last and birth:
            out.setdefault((last, birth), []).append(w)
            if by_birth is not None:
                by_birth.setdefault(birth, []).append(w)
    return out


def _match_existing(world, existing, by_birth, first, last, birth):
    """Game players who are this prospect: same surname and birth date first, then (when none) any player born the
    same day whose name is a transliteration/suffix/compound variant of his (Yegorov/Egorov, Daley Jr./Daley)."""
    matches = [w for w in existing.get((prospect_data.surname_key(last), birth), ())
               if update.same_first(_norm(world.first(w)), _norm(first.split()[0] if first.split() else first))]
    if not matches and by_birth:
        matches = [w for w in by_birth.get(birth, ())
                   if prospect_data.same_person_names(first, last, world.first(w), world.last(w))]
    return sorted(matches)


def _draft_class_year(prospect, meta):
    """Canonical draft class for a prospect: unsigned drafted amateurs are folded into the target pool year;
    undrafted amateurs keep their own class (2027, 2028, ...)."""
    status = prospect.get('status') or {}
    if status.get('roster_status') == 'drafted_amateur':
        return int(meta.get('target_year') or 2027)
    try:
        year = int(prospect.get('draft_class_year') or 0)
    except (TypeError, ValueError):
        year = 0
    return year or int(meta.get('target_year') or 2027)


def _game_draft_year(canonical_year, meta):
    """Map a real draft class onto the fixed game calendar (2027 -> 2024, 2028 -> 2025)."""
    target = int(meta.get('target_year') or 2027)
    game_target = int(meta.get('game_target_year') or GAME_TARGET_DRAFT_YEAR)
    return int(canonical_year) + (game_target - target)


def _desired_bio(prospect, result, meta):
    ident = prospect.get('identity') or {}
    first, last = _ident_names(ident)
    birth = ident.get('birth_date')
    birth_year, birth_month = int(birth[:4]), int(birth[5:7])
    free_agent = birth_year + (27 if birth_month <= 6 else 28)     # as on the stock roster
    draft_year = _game_draft_year(_draft_class_year(prospect, meta), meta)
    return {
        'first': first, 'last': last,
        'YKzW': max(0, min(255, draft_year - 1900)),
        'vgWu': 0, 'ccjU': 0, 'tTfW': 0, 'VrPQ': 0, 'dbBW': 0,
        'AEHM': 1, 'QOur': 1, 'dCnv': 1, 'ywRO': 1, 'BQVU': 1, 'kKYN': 1, 'Uyza': 0,
        'rhhC': 0, 'GKKz': max(0, min(255, free_agent - 1900)),
        'oENT': 0, 'kKhd': 0, 'IhDG': 0, 'GowQ': 0, 'LoVD': 0, 'tmHg': 0, 'tUvy': 0,
        'DECd': 0, 'BXgY': 0, 'SvcL': 0,
        'pPaD': players.HEADS['G' if result.get('group') == 'G' else 'S'],
        'CbNl': players.HEADS['G' if result.get('group') == 'G' else 'S'],
    }


def _bio_matches(world, w, desired):
    for tag, value in desired.items():
        if tag in ('first', 'last', 'birth'):
            continue
        if tag not in world.fields['ubPc']:
            continue
        if world.bio(w, tag) != value:
            return False
    return True


def _solved(world, w, result):
    """(attributes, overall) to write: the model's attribute shape, shifted so NHL 24's formula (which Franchise
    uses) gives the projected current overall. Only the model's own attributes move, so it is repeatable."""
    group = world.group(w)       # Franchise decides from the player's own position, not the model's
    known = players.tags(group)
    targets = {k: v for k, v in (result.get('attribute_targets') or {}).items() if k in known}
    kind = overall.kind_of(group)
    # only attributes that carry weight in the formula take the model's shape; fighting, discipline, aggression and
    # faceoffs keep the player's own value (a new prospect's come from his template)
    movable = [k for k in targets if k in overall.default_movable(kind, world.position(w))]
    base = {**players.attrs_of(world, w), **{k: targets[k] for k in movable}}
    return overall.solve(kind, base, int(result['projected_current_ovr']), movable=movable)


def _rating_matches(world, w, result):
    if w not in world.rated:
        return False
    attrs, achieved = _solved(world, w, result)
    if world.overall(w) != achieved:
        return False
    if world.rating(w, 'QoMA') != (result.get('potential_tier') or {}).get('code'):
        return False
    if world.rating(w, 'mBef') != (result.get('potential_letter') or {}).get('raw_field_value'):
        return False
    style = (result.get('player_type') or {}).get('raw_field_value')
    if style is not None and world.rating(w, 'QgFs') != style:
        return False
    for key, tag in players.tags(world.group(w)).items():
        if key in attrs and world.rating(w, tag) != attrs[key]:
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
    world.set_rating(w, 'QoMA', int(result['potential_tier']['code']))
    world.set_rating(w, 'mBef', int(result['potential_letter']['raw_field_value']))
    world.set_rating(w, 'QgFs', int(result['player_type']['raw_field_value']))
    world.set_rating(w, 'wZsE', 3)
    if result.get('attribute_targets'):
        attrs, achieved = _solved(world, w, result)
        players.set_attributes(world, w, {k: v for k, v in attrs.items() if v != world.rating(w, players.tags(world.group(w))[k])})
        world.set_rating(w, 'hFLF', achieved)
    else:
        players.write_overall(world, w, int(result['projected_current_ovr']))
    if desired.get('birth'):
        players.set_birth(world, w, desired['birth'])
    world.set_bio(w, 'dXSB', world.club(w))
    world.set_bio(w, 'dbBW', 0)


def _create(world, prospect, result, desired, team):
    ident = prospect.get('identity') or {}
    first, last = _ident_names(ident)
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
    if team and len(world.teams.get(team, ())) >= ROW_LIMIT:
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


def _plan_meta(preview):
    scope = preview.get('scope') or {}
    return {'target_year': preview.get('target_year') or scope.get('target_draft_year') or 2027,
            'game_target_year': preview.get('game_target_year') or GAME_TARGET_DRAFT_YEAR}


def _plan_entry(world, preview, prospect, result, places, existing, by_birth=None, real_birth=None):
    ident = prospect.get('identity') or {}
    status = prospect.get('status') or {}
    name = ident.get('name') or prospect.get('prospect_id')
    first, last = _ident_names(ident)
    birth = ident.get('birth_date')
    matches = _match_existing(world, existing, by_birth, first, last, birth)
    moved = {}
    if not matches and real_birth and real_birth != birth:
        # on a time-shifted roster, one added with his real birth date: update him and move him with the rest
        matches = _match_existing(world, existing, by_birth, first, last, real_birth)
        moved = {'birth': birth} if matches else {}
    if matches:
        w = matches[0]
        club = world.club(w)
        if 1 <= club <= 68:
            return {'key': f"prospect:{prospect.get('prospect_id')}", 'action': 'skip', 'id': w,
                    'name': name, 'position': world.position(w), 'team': CODES.get(club, ''),
                    'text': f'Already in the game on {world.where(club)}; NHL/AHL player left alone.',
                    'reason': 'NHL/AHL roster player', 'prospect_id': prospect.get('prospect_id')}
        desired = {'first': first, 'last': last, **_desired_bio(
            prospect, result, _plan_meta(preview)), **moved}
        same_bio = not moved and _bio_matches(world, w, {k: v for k, v in desired.items() if k not in ('first', 'last')})
        same_rating = _rating_matches(world, w, result)
        needs_team = world.club(w) == 0 or world.club_row(w) is None
        team_no, team_name = _team_for(places, prospect) if needs_team else (0, '')
        unplaced = needs_team and not team_no
        needs_team = bool(team_no)
        if same_bio and same_rating and not needs_team:
            return {'key': f"prospect:{prospect.get('prospect_id')}", 'action': 'same', 'id': w,
                    'name': name, 'position': world.position(w), 'team': world.team_name(club) if club else '',
                    'text': f'Already up to date ({world.position(w)}, overall {world.overall(w)}).',
                    'reason': '', 'prospect_id': prospect.get('prospect_id'), 'unplaced': unplaced}
        return {'key': f"prospect:{prospect.get('prospect_id')}", 'action': 'update', 'id': w,
                'name': name, 'position': world.position(w),
                'team': team_name if needs_team else (world.team_name(club) if club else ''),
                'text': f"Update: overall {world.overall(w) if w in world.rated else '?'} -> "
                        f"{_solved(world, w, result)[1] if w in world.rated else result['projected_current_ovr']}, {result['potential_tier']['name']} potential"
                        + (f", draft class {1900 + desired['YKzW']}" if desired['YKzW'] != 255 else '')
                        + (f", add to {team_name}" if needs_team and team_name else ''),
                'reason': '', 'prospect_id': prospect.get('prospect_id'), 'unplaced': unplaced,
                'desired': desired, 'result': result, 'prospect': prospect,
                **({'team_no': team_no, 'move_team': True} if needs_team else {})}
    desired = {'first': first, 'last': last, **_desired_bio(
        prospect, result, _plan_meta(preview))}
    if not world.templates(_game_position(prospect)):
        position = _game_position(prospect)
        if not any(world.templates(p) for p in ('C', 'LW', 'RW', 'LD', 'RD', 'G')):
            return {'key': f"prospect:{prospect.get('prospect_id')}", 'action': 'skip', 'id': None,
                    'name': name, 'position': position, 'team': '',
                    'text': 'No player template is available in this roster.', 'reason': 'no templates',
                    'prospect_id': prospect.get('prospect_id')}
    team, team_name = _team_for(places, prospect)
    return {'unplaced': not team, 'key': f"prospect:{prospect.get('prospect_id')}", 'action': 'add', 'id': None,
            'name': name, 'position': _game_position(prospect), 'team': team_name,
            'text': f"New: {result['group']} overall {result['projected_current_ovr']}, "
                    f"{result['potential_tier']['name']} potential ({result['confidence']} confidence)"
                    + (f" on {team_name}" if team_name else ', no team has room: free agent')
                    + f", draft class {1900 + desired['YKzW']}",
            'reason': '', 'prospect_id': prospect.get('prospect_id'), 'team_no': team,
            'desired': desired, 'result': result, 'prospect': prospect}


def preview(world, dataset=None, dataset_path=None, as_of=None, csv_folder=None, birth_shift=0):
    """Plan the prospects update against `world` without changing it (`csv_folder`: your own CSV prospects).

    `birth_shift`: years to move every birth date by after the model has rated the prospect on his real one, for a
    roster on the time-shifted calendar (`timeshift`); matching and new players then use the shifted date."""
    loaded = load_plan(dataset=dataset, dataset_path=dataset_path, as_of=as_of, csv_folder=csv_folder)
    if birth_shift:
        loaded = {**loaded, 'entries': [_shifted_entry(e, birth_shift) for e in loaded['entries']]}
    places = _Places(world)
    by_birth = {}
    existing = _existing_index(world, by_birth)
    room = _room(world)
    changes, skipped = [], list(loaded.get('skipped') or [])
    target_year = (loaded.get('scope') or {}).get('target_draft_year') or 2027
    meta = {'target_year': target_year, 'game_target_year': GAME_TARGET_DRAFT_YEAR}
    for entry in loaded['entries']:
        try:
            row = _plan_entry(world, {'scope': loaded.get('scope'), 'target_year': target_year,
                                      'game_target_year': GAME_TARGET_DRAFT_YEAR},
                              entry['prospect'], entry['result'], places, existing, by_birth,
                              entry.get('real_birth'))
            if row['action'] == 'add' and room is not None:
                table = GOALIE if row['position'] == 'G' else SKATER
                if room[BIO] < 1 or room[table] < 1:
                    reason = 'the roster has no room for more players'
                    row = {**row, 'action': 'skip', 'text': reason, 'reason': reason, 'unplaced': False}
                else:
                    room[BIO] -= 1
                    room[table] -= 1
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
    per_class = collections.Counter(_draft_class_year(entry['prospect'], meta) for entry in loaded['entries'])
    per_class = [{'real': real, 'game': _game_draft_year(real, meta), 'count': n}
                 for real, n in sorted(per_class.items())]
    classes = [c['game'] for c in per_class]
    unplaced = [c['name'] for c in changes if c.get('unplaced') and c['action'] != 'skip']
    notes = [f"Prospects dataset: {len(loaded['entries'])} evaluated, "
             f"{counts['add']} new, {counts['update']} updated, {counts['same']} already up to date, "
             f"{counts['skip']} skipped. Game draft classes: {', '.join(str(c) for c in classes)}."]
    if per_class:
        notes.append('Real class, game draft, players: '
                     + '; '.join(f"{c['real']} -> {c['game']}: {c['count']}" for c in per_class) + '.')
    if unplaced:
        notes.append(f'No team has room for {len(unplaced)}, who are free agents without a team: '
                     + ', '.join(unplaced) + '.')
    return {'dataset_id': loaded.get('dataset_id'), 'dataset_hash': loaded.get('dataset_hash'),
            'as_of': loaded.get('as_of'), 'source': SOURCE_LABEL + (' + your CSV folder' if csv_folder else ''),
            'target_year': target_year, 'game_target_year': GAME_TARGET_DRAFT_YEAR,
            'draft_classes': classes, 'per_class': per_class, 'unplaced': unplaced,
            'counts': counts, 'changes': changes, 'skipped': skipped, 'notes': notes}


def _room(world):
    """Free rows of the player and ratings tables; None on a stand-in without tables."""
    tabs = getattr(world, 'tabs', None)
    return None if tabs is None else {t: tabs[t].cap - tabs[t].rec_cnt for t in (BIO, SKATER, GOALIE)}


def _shifted_entry(entry, years):
    from . import timeshift           # it imports this module
    ident = dict((entry['prospect'].get('identity') or {}))
    real = ident['birth_date']
    ident['birth_date'] = timeshift.shift_date(real, years)
    return {**entry, 'real_birth': real, 'prospect': {**entry['prospect'], 'identity': ident}}


def apply(world, plan_or_dataset, *, skip=(), take=()):
    """Apply a preview plan (or preview a dataset first) to `world`; returns {'changed','ids','counts','notes'}.

    No save is written here; the caller wraps this in its normal backup/undo/save transaction.
    """
    plan = plan_or_dataset if isinstance(plan_or_dataset, dict) and 'changes' in plan_or_dataset else preview(world, plan_or_dataset)
    skip = set(skip)
    added, updated, failed, unplaced, touched_teams = [], [], [], [], set()
    places = None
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
            team = change.get('team_no') or 0
            wants = change['action'] == 'add' or change.get('move_team')
            if wants and team and len(world.teams.get(team, ())) >= ROW_LIMIT:     # filled since the preview
                places = places or _Places(world)
                places.rows.update({n: len(world.teams.get(n, ())) for n in places.rows})
                team = _team_for(places, prospect)[0]
            if change['action'] == 'add':
                w = _create(world, prospect, result, desired, team)
                added.append(w)
                if team:
                    touched_teams.add(team)
                else:
                    unplaced.append(change.get('name'))
                change['id'] = w
            else:
                w = change.get('id')
                if w is None or w not in world.at:
                    failed.append(f"{change.get('name')}: player no longer exists")
                    continue
                if change.get('move_team') and not team:
                    unplaced.append(change.get('name'))
                if change.get('move_team') and team and (world.club(w) == 0 or world.club_row(w) is None):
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
                    touched_teams.add(team)
                _write_prospect(world, w, prospect, result, desired, created=False)
                updated.append(w)
        except EditError as exc:
            failed.append(f"{change.get('name')}: {exc}")
    for team in sorted(touched_teams):
        try:
            lineups.refill(world, team)
        except EditError as exc:
            failed.append(f"{world.team_name(team)} lines: {exc}")
    notes = list(plan.get('notes') or [])
    if unplaced and unplaced != plan.get('unplaced'):
        notes.append('Without a team: ' + ', '.join(unplaced) + '.')
    if failed:
        notes.append(f'{len(failed)} not written: ' + '; '.join(failed))
    return {'changed': bool(added or updated), 'ids': added + updated, 'added': added, 'updated': updated,
            'failed': failed, 'unplaced': unplaced, 'notes': notes}
