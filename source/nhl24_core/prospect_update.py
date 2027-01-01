"""Headless game apply for the optional prospects update.

Works on an open roster `World` (in practice a RosterCustom save copy) using the bundled
credited seed or a caller-supplied canonical dataset.  Every prospect in the default
draft pool is created as a normal undrafted prospect row (drafteam/round/pick/proteam = 0)
on a club Franchise keeps (his CHL or European club when the game has it, else a CHL or
European club with room), never a national team or a free agent, so the game's draft includes
him; one that no such club has room for is not added and is listed by name.  The game
calendar is fixed at 2024 (Franchise starts 2023-24), so the real classes 2027 to 2031 are
written into the game's 2024 to 2028 draft years and birth dates are moved by the same three
years.  Unsigned and undrafted players of earlier classes are in the 2024 draft; with
`rights` (off by default) the unsigned ones an NHL club drafted stay that club's prospects
instead, with their real draft moved by the same three years.  Existing
matching players
outside NHL/AHL clubs are updated in place (idempotent re-runs); of the players on NHL and
AHL clubs only recent picks in the AHL rated too low for their pick are raised (`_raises`), and those
shown as undrafted get their real draft (`_drafts`).  No network here (`live` is read by prospect_rights.gather), no I/O except loading the dataset.  Callers
own saving/undo/backups.
"""
from __future__ import annotations

import collections
import unicodedata

from . import lineups, overall, players, prospect_data, prospect_model, prospect_rights, update
from .errors import EditError
from .world import BIO, CODES, GEAR, GOALIE, KEYS, NUMBERS, ROW_LIMIT, ROWS, SKATER

SOURCE_LABEL = 'Bundled prospects (junior leagues, NCAA, Europe, drafts and rankings; credited in NOTICE.md)'
# The game's Franchise calendar is fixed at 2024 (2023-24 start). The real class of the dataset's target year (2027)
# is the game's 2024 draft, and every later class follows at the same distance (2028 -> 2025 ... 2031 -> 2028).
GAME_TARGET_DRAFT_YEAR = 2024
DRAFT_BUMP = {1: 3, 2: 2, 3: 1}     # overall added by draft round to a drafted player who is in the game's draft again
MADE_IDS = 40000                    # a new player's id is above this (World.clone)
DRAFT_CLASSES = 5                   # the target class and the four after it
TEAM_ALIASES = {
    'soogreyhounds': 116,
    'bramptonsteelheads': 107,
    'aik': 163,                     # too short a name to be looked for
}
# Where the game keeps each league's clubs (team numbers, first and one past the last). Franchise keeps a prospect only
# on these: it drops those on national teams, teams 264-268 and free agents (and 159/160 are untested).
LEAGUE_TEAMS = {'ohl': (99, 119), 'qmjhl': (119, 137), 'whl': (137, 159),
                'allsvenskan': (163, 177), 'shl': (177, 191), 'liiga': (191, 206), 'del': (207, 221),
                'czech': (221, 235), 'nl': (235, 249), 'other_europe': (250, 263)}
CHL = ('ohl', 'qmjhl', 'whl')
EUROPE = ('allsvenskan', 'shl', 'liiga', 'del', 'czech', 'nl', 'other_europe')
EUROPE_BORN = 2004      # on a European club Franchise drops an undrafted player born before this
SOFT_CAP = 32           # the biggest CHL club seen to lose nobody; up to ROW_LIMIT once every club has that many
# the game's leagues a dataset league's clubs can be in (a junior side shares its name with the senior club)
CLUB_LEAGUES = {**{k: (k,) for k in CHL}, 'shl': ('shl', 'allsvenskan'), 'allsvenskan': ('allsvenskan', 'shl'),
                'j20_nationell': ('shl', 'allsvenskan'), 'liiga': ('liiga',), 'u20_sm_sarja': ('liiga',),
                'czech': ('czech',), 'czech_u20': ('czech',), 'nl': ('nl',), 'del': ('del',)}
PROSPECT_TAGS = ('YKzW', 'vgWu', 'ccjU', 'tTfW', 'VrPQ', 'dbBW', 'AEHM', 'QOur', 'dCnv', 'ywRO',
                 'BQVU', 'kKYN', 'Uyza', 'GKKz', 'oENT', 'kKhd', 'IhDG', 'GowQ', 'LoVD', 'tmHg', 'tUvy',
                 'DECd', 'BXgY', 'SvcL', 'rhhC', 'pPaD', 'CbNl')
# datasets use the Olympic codes for some countries the game lists under others
COUNTRY_CODES = {'SUI': 'CHE', 'DEN': 'DNK', 'GER': 'DEU', 'SLO': 'SVN', 'CRO': 'HRV', 'LAT': 'LVA', 'NED': 'NLD'}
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


def load_plan(dataset=None, dataset_path=None, as_of=None, csv_folder=None, board=None, rights=False, live=None,
              clubs=None, in_game=None):
    """Load/enrich the canonical dataset and evaluate every default-pool prospect.

    Returns {'dataset_id','as_of','entries','skipped'} where each entry has the canonical
    prospect and the full prospect_model result.  Prospects the dataset leaves out of the draft
    pool, on NHL/AHL rosters, or of a class after the five from the target year are skipped
    with a reason.

    `board` (off when None): {'certainty': N} hands each class's own (role, likelihood, overall) values out again in
    public-ranking order (`prospect_board.calibrate`; no value is raised), then gives up to N of each class's first
    players with strong public evidence one likelihood step (0: none). The plan then also has 'board': the options
    and the calibration log.

    `rights` (off by default): drafted, unsigned players keep their real draft year and are in no draft class, so the
    board order leaves them, and the ratings the model gave them, out. The plan then also has 'rights': True.

    `live` (`prospect_rights.gather`, or None to stay with the bundled list): each drafted player's club is the one that
    holds him today, drafted players the list does not have are added, rated on their pick and age, and with `rights` a
    club keeps its best `prospect_rights.KEEP`; its others go into the game's first draft (`status.back_in_draft`). `clubs`
    ({normal name: 'club' or 'game'}): players of the roster who are on an NHL or AHL club, or were in the game without this update. They take none of those places, and one of
    either kind is not added from NHL.com. `in_game` (`prospect_rights.in_game`): drafted players of the stock roster to
    treat like the others; their entries have 'row' and 'own_overall', what they are in the game.
    """
    clubs = clubs or {}
    dataset = load_dataset_with_csv(dataset, dataset_path, csv_folder)
    enriched = prospect_data.enrich_dataset(dataset)
    date = as_of or enriched.get('as_of_date') or enriched.get('generated_at_utc', '')[:10]
    first_class = int((enriched.get('scope') or {}).get('target_draft_year') or 2027)
    last_class = first_class + DRAFT_CLASSES - 1
    entries, skipped = [], []
    duplicate_of = {dup: kept for kept, dup in prospect_data.find_duplicates(enriched)}
    pool = list(enriched.get('prospects', []))
    if live:
        holders = prospect_rights.Holders(live['holders'])
        known = prospect_rights.known_names(pool, max(map(int, live['picks']), default=0))
        pages = {(update.norm(p['first'] + p['last']), p['birth']): p for p in live['prospects']}
        pool = [prospect_rights.with_holder(p, holders, pages.get((update.norm(p['identity']['name']), p['identity'].get('birth_date'))))
                if _is_drafted(p) else p for p in pool]
        alike = collections.defaultdict(list)
        for p in pool:
            ident = p.get('identity') or {}
            if ident.get('birth_date'):
                first, last = _ident_names(ident)
                alike[update.norm(last), ident['birth_date']].append(update.norm(first))
        pool += prospect_rights.missing(live, holders, known | set(clubs), alike)
        pool += [p for p in (in_game or {}).values() if update.norm(p['identity']['name']) not in known]
    for prospect in pool:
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
        year = _draft_class_year(prospect, {'target_year': first_class, 'rights': rights})
        if year > last_class:
            skipped.append({'prospect_id': prospect.get('prospect_id'), 'name': name,
                            'reason': f'draft class {year} is after {last_class}'})
            continue
        born, estimated = prospect_data.birth_for_game(ident)
        if not born:
            skipped.append({'prospect_id': prospect.get('prospect_id'), 'name': name,
                            'reason': 'no birth date or birth year; add one in a CSV folder before creating in game'})
            continue
        try:
            model_player = prospect_data.canonical_to_model_player(prospect, prospect.get('derived'))
            result = prospect_model.evaluate_player(model_player, as_of=date)
        except (ValueError, KeyError, TypeError, IndexError, ArithmeticError) as e:
            result = {'status': 'unread', 'reason': f'his record could not be read ({type(e).__name__})'}
        if result.get('status') != 'ok':
            skipped.append({'prospect_id': prospect.get('prospect_id'), 'name': name,
                            'reason': result.get('reason') or 'model had no usable season stats'})
            continue
        if estimated:           # the model was given the year; the game needs a day
            prospect = {**prospect, 'identity': {**ident, 'birth_date': born}}
        entries.append({'prospect': prospect, 'result': result, 'estimated_birth': estimated,
                        **{k: prospect[k] for k in ('row', 'own_overall') if k in prospect}})
    if rights and live:
        beyond = prospect_rights.overflow([
            e for e in entries if _is_drafted(e['prospect'])
            and clubs.get(update.norm((e['prospect'].get('identity') or {}).get('name') or '')) != 'club'])
        entries = [_back_in_draft(e) if id(e) in beyond else e for e in entries]
    if board is None:                   # with the order on, the public rankings decide who is first
        entries = [_draft_bump(e) if _is_drafted(e['prospect']) and not _keeps_club(e['prospect'], rights)
                   and 'row' not in e else e
                   for e in entries]
    out = {'dataset_id': enriched.get('dataset_id'), 'as_of': date,
           'scope': enriched.get('scope') or {}, 'entries': entries, 'skipped': skipped,
           'dataset_hash': prospect_data.dataset_hash(enriched)}
    if board is not None:
        from . import prospect_board
        certainty = int(board.get('certainty') or 0)
        # the players of the stock roster keep their own ratings
        drafted = [e for e in entries if _keeps_club(e['prospect'], rights) or 'row' in e]
        pool = [e for e in entries if not (_keeps_club(e['prospect'], rights) or 'row' in e)]
        ordered, log = prospect_board.calibrate(pool, certainty=certainty, target=first_class)
        at = {id(e): new for e, new in zip([*pool, *drafted], [*ordered, *drafted])}
        out['entries'] = [at[id(e)] for e in entries]
        out['board'] = {'certainty': certainty, 'key': prospect_board.BOARD_KEY, 'log': log}
    if rights:
        out['rights'] = True
    return out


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
    """The clubs Franchise keeps a prospect on, and how many roster rows each will have once the plan is applied."""

    def __init__(self, world):
        self.world = world
        self.keys, self.rows = {}, {}
        for number in (n for first, end in LEAGUE_TEAMS.values() for n in range(first, end)):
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
            self.rows[number] = len(world.teams.get(number, ()))

    def league(self, *leagues):
        return [n for key in leagues for n in range(*LEAGUE_TEAMS[key]) if n in self.rows]

    def emptiest(self, numbers, cap):
        open_ = [n for n in numbers if self.rows[n] < cap]
        return min(open_, key=lambda n: (self.rows[n], n)) if open_ else None


def _keeps(club, born):
    """Whether Franchise keeps a player born on `born` on this team."""
    if any(club in range(*LEAGUE_TEAMS[key]) for key in CHL):
        return True
    return int(born[:4]) >= EUROPE_BORN and any(club in range(*LEAGUE_TEAMS[key]) for key in EUROPE)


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


def _own_club(places, prospect):
    """(the game's team number of his own CHL or European club or None, whether Franchise keeps him in Europe)."""
    status = prospect.get('status') or {}
    level = str(status.get('current_team_level') or '').lower()
    born = (prospect.get('identity') or {}).get('birth_date') or ''
    europe = not born or int(born[:4]) >= EUROPE_BORN
    league = prospect_data.canonical_league_id(status.get('current_league_id')) or ''
    allowed = CHL + (EUROPE if europe else ())
    if league in CLUB_LEAGUES:
        leagues = [k for k in CLUB_LEAGUES[league] if k in allowed]
        return _match_team(places, status.get('current_team'), places.league(*leagues)), europe
    if not league and level in ('junior', 'euro_junior', 'euro_pro'):
        return _match_team(places, status.get('current_team'), places.league(*allowed), exact=True), europe
    return None, europe


def _team_for(places, prospect):
    """A club for a prospect and take its roster row: (team number, name), (0, '') when none fits.

    His own CHL or European club when the game has it; else (NCAA, USHL, Russia, unmatched) the emptiest CHL club,
    else the emptiest European one. Clubs are filled to SOFT_CAP first, and to ROW_LIMIT only when all have that many.
    """
    status = prospect.get('status') or {}
    level = str(status.get('current_team_level') or '').lower()
    if level in ('nhl', 'ahl'):
        return 0, ''
    own, europe = _own_club(places, prospect)
    for cap in (SOFT_CAP, ROW_LIMIT):
        number = own if own is not None and places.rows[own] < cap else None
        number = number or places.emptiest(places.league(*CHL), cap)
        if number is None and europe:
            number = places.emptiest(places.league(*EUROPE), cap)
        if number is not None:
            places.rows[number] += 1
            return number, places.world.team_name(number)
    return 0, ''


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
                   if prospect_data.same_person_names(first, last, world.first(w), world.last(w))
                   or update.one_man((first, last), (world.first(w), world.last(w))) == 2]
    return sorted(matches)


def _name_index(world):
    """(first name, surname key) -> game players."""
    out = collections.defaultdict(list)
    for w in world.named():
        out[_norm(world.first(w)), prospect_data.surname_key(world.last(w))].append(w)
    return out


def _match_other_date(world, by_name, first, last, birth, group):
    """The one game player with exactly this name and position group whose birth date differs only in its day, month or
    year (by one), or has day and month swapped: the same player with a corrected date. None when there is no such
    player, or a second one of that name."""
    key = (_norm(first), prospect_data.surname_key(last))
    if not all(key):
        return None
    same = by_name.get(key, ())
    if len(same) != 1 or world.group(same[0]) != group:
        return None
    try:
        y, m, d = map(int, players.birth(world, same[0]).split('-'))
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    y2, m2, d2 = map(int, birth.split('-'))
    differ = (y != y2) + (m != m2) + (d != d2)
    close = differ == 1 and abs(y - y2) <= 1 or y == y2 and (m, d) == (d2, m2)
    return same[0] if close else None


def _country(prospect):
    """His country as the game knows it; one that is not known or not in the game's list goes by where he plays."""
    ident, status = prospect.get('identity') or {}, prospect.get('status') or {}
    code = str(ident.get('nationality') or '').upper()
    code = COUNTRY_CODES.get(code, code)
    if code in players.COUNTRY:
        return code
    league = str(status.get('current_league_id') or '')
    if league.startswith('swe') or league in ('shl', 'allsvenskan', 'j20_nationell', 'u18_nationell'):
        return 'SWE'
    return 'USA' if league.startswith(('us', 'ncaa')) else 'CAN'


def _name_problem(first, last):
    """Why the game cannot hold this name, or None."""
    if not prospect_data.surname_key(last):
        return 'write his name in Latin letters'
    for text in (first, last):
        if len(' '.join(text.split()).encode('utf-8')) > 24:
            return f'"{text}" is too long: the game keeps 24 letters, an accented letter counts as two'
    return None


def _is_drafted(prospect):
    """Whether an NHL club drafted him and has not signed him."""
    return (prospect.get('status') or {}).get('roster_status') == 'drafted_amateur'


def _keeps_club(prospect, rights):
    """Whether he is written as his NHL club's prospect: the option is on, he is drafted, and his club has a place."""
    return bool(rights) and _is_drafted(prospect) and not prospect['status'].get('back_in_draft')


def _back_in_draft(entry):
    p = entry['prospect']
    return {**entry, 'prospect': {**p, 'status': {**p['status'], 'back_in_draft': True}}}


def _draft_bump(entry):
    """A drafted player who goes into the game's draft again: NHL clubs have picked him already, so his overall goes up
    by the round he went in and he is found near the top, not among the late picks. First-rounders are also one
    likelihood step surer. A design choice, not fitted to anything."""
    round_ = int((entry['prospect']['status'].get('draft') or {}).get('round') or 9)
    up = DRAFT_BUMP.get(round_, 0)
    if not up:
        return entry
    from . import prospect_board
    role, likely, now = prospect_board.key_of(entry['result'])
    better = max(now, min(prospect_model.ZERO_NHL_GAMES_OVR_CAP, now + up))
    result = prospect_board._rewrite(entry['result'], role, max(1, likely - (round_ == 1)), better)
    result['projected_peak_ovr'] = max(result['projected_peak_ovr'], int(entry['result'].get('projected_peak_ovr') or 0))
    return {**entry, 'result': result, 'draft_bump': up}


def _class_date(born, game_year):
    """`born`, or his birthday in the year that puts him in the game's `game_year` draft. Franchise ignores the class in
    the save for an undrafted player and works it out from his birth date: the year he is 18 by 15 September (checked on
    all 2,573 undrafted players of a new Franchise). An older one would be a free agent nobody sees."""
    year = game_year - 18 - (born[5:] > '09-15')
    if int(born[:4]) >= year:
        return born
    day = '02-28' if born[5:] == '02-29' and year % 4 else born[5:]
    return f'{year}-{day}'


def _draft_class_year(prospect, meta):
    """Canonical draft class for a prospect: unsigned drafted amateurs, and undrafted ones of an earlier class, are
    folded into the target pool year; the others keep their own class (2027, 2028, ...). With `rights` in `meta` a
    drafted one keeps the year he was drafted in."""
    if _is_drafted(prospect):
        draft = (prospect.get('status') or {}).get('draft') or {}
        return int((_keeps_club(prospect, meta.get('rights')) and draft.get('year')) or meta.get('target_year') or 2027)
    try:
        year = int(prospect.get('draft_class_year') or 0)
    except (TypeError, ValueError):
        year = 0
    return max(year, int(meta.get('target_year') or 2027))


def _game_draft_year(canonical_year, meta):
    """Map a real draft class onto the fixed game calendar (2027 -> 2024, 2028 -> 2025)."""
    target = int(meta.get('target_year') or 2027)
    game_target = int(meta.get('game_target_year') or GAME_TARGET_DRAFT_YEAR)
    return int(canonical_year) + (game_target - target)


def _draft_rights(prospect, meta):
    """(drafting club's team number, real draft year, round, overall pick) of a drafted, unsigned player. EditError, which the
    list shows as the reason he is left out, when the data does not say enough to write his draft."""
    draft = (prospect.get('status') or {}).get('draft') or {}
    code = prospect_rights.code(draft.get('team'))
    club = NUMBERS.get(code, 0)
    if not 1 <= club <= 32:
        raise EditError(f'Not added: "{code}" is not an NHL club the game knows, so nobody can hold his rights.' if code
                        else 'Not added: the data does not say which NHL club drafted him.')
    year, round_ = draft.get('year'), draft.get('round')
    # the save holds the overall pick; the pick in the round is the same number in the first round only
    pick = draft.get('overall') or (draft.get('pick') if round_ == 1 else None)
    missing = [word for word, value in (('year', year), ('round', round_), ('overall pick', pick)) if not value]
    if missing:
        raise EditError(f"Not added: the data does not give his draft's {' and '.join(missing)}.")
    target = int(meta.get('target_year') or 2027)
    if int(year) >= target:
        raise EditError(f'Not added: his draft ({year}) is not before the {target} draft, the first one in the game.')
    return club, int(year), int(round_), int(pick)


def _rights_bio(prospect, meta):
    """The fields that make him his NHL club's unsigned prospect instead of a player in a coming draft.

    Known: `vgWu`, `ccjU`, `tTfW` (club, round, overall pick), `YKzW` (draft year) and `dbBW` (the club with his
    rights). The meaning of `GowQ` and `BQVU` is not known. They, and `oENT` (the year after the draft), are written as
    a real roster has them on such players: of 304 off the NHL and AHL clubs with a rights club and nothing in `DECd`,
    all have GowQ 1 (no undrafted player of a coming draft does), 283 have BQVU 0 and 263 of those this oENT. The
    other 21 have BQVU 1 and oENT 0, and players who were unsigned are in both groups. Whether Franchise needs any of
    the three is for the check in the game (docs/PROSPECTS.md)."""
    club, year, round_, pick = _draft_rights(prospect, meta)
    game_year = _game_draft_year(year, meta) - 1900
    holder = NUMBERS.get(prospect_rights.code(prospect['status'].get('rights_team')), 0)
    return {'YKzW': game_year, 'vgWu': club, 'ccjU': round_, 'tTfW': pick, 'dbBW': holder if 1 <= holder <= 32 else club,
            'oENT': game_year + 1, 'GowQ': 1, 'BQVU': 0}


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
        **(_rights_bio(prospect, meta) if _keeps_club(prospect, meta.get('rights')) else {}),
    }


def _draft_text(world, prospect, desired, meta):
    """What the list says of his draft: the class he is in, or the club that has his rights."""
    if _keeps_club(prospect, meta.get('rights')):
        draft = prospect['status']['draft']
        by = f" by {world.team_name(desired['vgWu'])}" if desired['dbBW'] != desired['vgWu'] else ''
        return (f"{world.team_name(desired['dbBW'])} prospect (drafted {draft['year']}{by}, round {desired['ccjU']}, "
                f"pick {desired['tTfW']})")
    back = ' (his NHL club has no place for him)' if meta.get('rights') and _is_drafted(prospect) else ''
    return f"draft class {1900 + desired['YKzW']}{back}"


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


def _lift(world, w, result, write=False):
    """The overall a drafted player of the stock roster is raised to: the model's for his pick and age when his own is
    lower, None when it is not. His own attributes go up together; his role and likelihood change only for better ones."""
    now, target = world.overall(w), int(result['projected_current_ovr'])
    if now >= target:
        return None
    kind = overall.kind_of(world.group(w))
    _attrs, got = overall.solve(kind, players.attrs_of(world, w), target,
                                movable=overall.default_movable(kind, world.position(w)))
    if got <= now:
        return None
    if write:
        _check_codes(result)
        players.write_overall(world, w, target)
        for tag, value in (('QoMA', result['potential_tier']['code']), ('mBef', result['potential_letter']['raw_field_value'])):
            if int(value) < (world.rating(w, tag) or 99):       # 1 is the best, 0 unknown
                world.set_rating(w, tag, int(value))
    return got


def _write_prospect(world, w, prospect, result, desired, created=False):
    """Write the model's ratings/potential and prospect bio fields onto an existing/new player row."""
    _check_codes(result)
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
    if 'row' in prospect:               # the game's own player keeps his ratings, unless they are too low for his pick
        _lift(world, w, result, write=True)
    else:
        world.set_rating(w, 'QoMA', int(result['potential_tier']['code']))
        world.set_rating(w, 'mBef', int(result['potential_letter']['raw_field_value']))
        world.set_style(w, int(result['player_type']['raw_field_value']))
        world.set_rating(w, 'wZsE', 3)
        if result.get('attribute_targets'):
            attrs, achieved = _solved(world, w, result)
            players.set_attributes(world, w, {k: v for k, v in attrs.items()
                                              if v != world.rating(w, players.tags(world.group(w))[k])})
            world.set_rating(w, 'hFLF', achieved)
        else:
            players.write_overall(world, w, int(result['projected_current_ovr']))
    if desired.get('birth'):
        players.set_birth(world, w, desired['birth'])
    world.set_bio(w, 'dXSB', world.club(w))
    world.set_bio(w, 'dbBW', desired.get('dbBW', 0))


def _check_codes(result):
    """Raise EditError, before anything is written, for a role or likelihood the save cannot hold for his position."""
    group = result.get('group') if result.get('group') in ('G', 'D') else 'F'
    role, likely = int(result['potential_tier']['code']), int(result['potential_letter']['raw_field_value'])
    if role not in players.roles(group):
        raise EditError(f'Role: {role} is not one of the choices.')
    if not 1 <= likely <= 6:
        raise EditError(f'Potential: {likely} is not one of the choices.')


def _create(world, prospect, result, desired, team):
    _check_codes(result)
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
    spec['country'] = _country(prospect)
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
            'game_target_year': preview.get('game_target_year') or GAME_TARGET_DRAFT_YEAR,
            'rights': bool(preview.get('rights'))}


def _plan_entry(world, preview, prospect, result, places, existing, by_birth=None, real_birth=None, only=True):
    ident = prospect.get('identity') or {}
    status = prospect.get('status') or {}
    name = ident.get('name') or prospect.get('prospect_id')
    first, last = _ident_names(ident)
    birth = ident.get('birth_date')

    def skipped(reason, text=None, w=None):
        return {'key': f"prospect:{prospect.get('prospect_id')}", 'action': 'skip', 'id': w, 'name': name,
                'position': world.position(w) if w is not None else _game_position(prospect), 'team': '',
                'text': text or f'Not added: {reason}.', 'reason': reason, 'prospect_id': prospect.get('prospect_id')}
    problem = _name_problem(first, last)
    if problem:
        return skipped(problem)
    row = prospect.get('row')           # found already (prospect_rights.in_game)
    matches = [row] if row is not None else _match_existing(world, existing, by_birth, first, last, birth)
    moved = {'birth': birth} if row is not None and players.birth(world, row) != birth else {}
    if not matches and real_birth and real_birth != birth:
        # on a time-shifted roster, one added with his real birth date: update him and move him with the rest
        matches = _match_existing(world, existing, by_birth, first, last, real_birth)
        moved = {'birth': birth} if matches else {}
    for date in (preview.get('other_births') or ()) if not matches else ():
        # added with these options set the other way: older or younger by the years his draft class needs
        matches = matches or _match_existing(world, existing, by_birth, first, last, date)
        moved = {'birth': birth} if matches else {}
    if not matches and birth[5:] != prospect_data.YEAR_ONLY_DAY:
        # added earlier from his birth year alone, and the day is known now: the same player, given the real day
        matches = [w for w in existing.get((prospect_data.surname_key(last), f'{birth[:4]}-{prospect_data.YEAR_ONLY_DAY}'),
                                           ()) if update.same_first(_norm(world.first(w)), _norm(first))]
        moved = {'birth': birth} if matches else {}
    if not matches and only and preview.get('by_name'):
        for date in dict.fromkeys((birth, real_birth or birth, *(preview.get('other_births') or ()))):
            w = _match_other_date(world, preview['by_name'], first, last, date, result.get('group'))
            if w is not None and w not in preview.get('taken', ()):
                matches, moved = [w], {'birth': birth}
                break
    if matches:
        w = matches[0]
        club = world.club(w)
        if 1 <= club <= 68:
            return {'key': f"prospect:{prospect.get('prospect_id')}", 'action': 'skip', 'id': w,
                    'name': name, 'position': world.position(w), 'team': CODES.get(club, ''),
                    'text': f'Already in the game on {world.where(club)}; NHL/AHL player left alone.',
                    'reason': 'NHL/AHL roster player', 'prospect_id': prospect.get('prospect_id')}
        if result.get('group') != world.group(w):
            words = {'F': 'a forward', 'D': 'a defenceman', 'G': 'a goalie'}
            reason = (f"he is {words[world.group(w)]} in the game and {words.get(result.get('group'), 'a forward')} in "
                      'the list; change his position on the Roster tab first')
            return skipped(reason, f'Left alone: {reason}.', w)
        if row is None and w <= MADE_IDS and w in world.rated:
            now = world.overall(w)
            if now > int(result['projected_current_ovr']):
                result = {**result, 'projected_current_ovr': now}
        desired = {'first': first, 'last': last, **_desired_bio(
            prospect, result, _plan_meta(preview)), **moved}
        same_bio = not moved and _bio_matches(world, w, {k: v for k, v in desired.items() if k not in ('first', 'last')})
        same_rating = _rating_matches(world, w, result) if row is None else _lift(world, w, result) is None
        # one whose rights a club has stays in Franchise on every European club, whatever his age
        stays = row is not None and desired['dbBW'] and any(club in range(*ends) for ends in LEAGUE_TEAMS.values())
        needs_team = not (stays or _keeps(club, birth)) or world.club_row(w) is None
        team_no, team_name = _team_for(places, prospect) if needs_team else (0, '')
        unplaced = needs_team and not team_no
        needs_team = bool(team_no)
        if same_bio and same_rating and not needs_team:
            return {'key': f"prospect:{prospect.get('prospect_id')}", 'action': 'same', 'id': w,
                    'name': name, 'position': world.position(w), 'team': world.team_name(club) if club else '',
                    'text': f'Already up to date ({world.position(w)}, overall {world.overall(w)}).',
                    'reason': '', 'prospect_id': prospect.get('prospect_id'), 'unplaced': unplaced}
        if row is not None:
            now = world.overall(w)
            ratings = f'overall {now}' if same_rating else f'overall {now} -> {_lift(world, w, result)}'
        else:
            ratings = (f"overall {world.overall(w) if w in world.rated else '?'} -> "
                       f"{_solved(world, w, result)[1] if w in world.rated else result['projected_current_ovr']}, "
                       f"{result['potential_tier']['name']} potential")
        return {'key': f"prospect:{prospect.get('prospect_id')}", 'action': 'update', 'id': w,
                'name': name, 'position': world.position(w),
                'team': team_name if needs_team else (world.team_name(club) if club else ''),
                'text': f'Update: {ratings}'
                        + (f", {_draft_text(world, prospect, desired, _plan_meta(preview))}" if desired['YKzW'] != 255 else '')
                        + (f", add to {team_name}" if needs_team and team_name else ''),
                'reason': '', 'prospect_id': prospect.get('prospect_id'), 'unplaced': unplaced,
                'desired': desired, 'result': result, 'prospect': prospect,
                **({'team_no': team_no, 'move_team': True} if needs_team else {})}
    if (_norm(first), _norm(last)) in preview.get('undated', ()):     # he may be that player: no second one is made
        return skipped('the roster has a player of this name with no birth date')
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
    if not team:
        reason = 'no club the game keeps has room for him'
        return {'key': f"prospect:{prospect.get('prospect_id')}", 'action': 'skip', 'id': None, 'name': name,
                'position': _game_position(prospect), 'team': '', 'text': f'Not added: {reason}.', 'reason': reason,
                'prospect_id': prospect.get('prospect_id'), 'unplaced': True}
    return {'unplaced': False, 'key': f"prospect:{prospect.get('prospect_id')}", 'action': 'add', 'id': None,
            'name': name, 'position': _game_position(prospect), 'team': team_name,
            'text': f"New: {result['group']} overall {result['projected_current_ovr']}, "
                    f"{result['potential_tier']['name']} potential ({result['confidence']} confidence)"
                    + f" on {team_name}"
                    + f", {_draft_text(world, prospect, desired, _plan_meta(preview))}",
            'reason': '', 'prospect_id': prospect.get('prospect_id'), 'team_no': team,
            'desired': desired, 'result': result, 'prospect': prospect}


def preview(world, dataset=None, dataset_path=None, as_of=None, csv_folder=None, birth_shift=None, board=None,
            rights=False, live=None, calendar=0):
    """Plan the prospects update against `world` without changing it (`csv_folder`: your own CSV prospects).

    `birth_shift`: years every birth date is moved by after the model has rated the prospect on his real one; matching
    and new players then use the moved date (one already in the game on his real date is found and moved). The default
    moves them as far as the draft classes are moved, so each is as old at the game's draft as at the real one; 0
    writes real dates.

    `board`: see `load_plan` (None: the model's own values, as before). With it the plan has 'board' (options and
    counts), each reordered player's text says so, and a note counts them.

    `rights`: see `load_plan` (off: drafted, unsigned players go back into the game's first draft, as before). On, each
    is written as a prospect of the NHL club that drafted him, on the same junior or European club as with it off; the
    plan has 'rights' {'kept': N} and a note says so. One whose draft the data does not give in full is left out.

    `calendar`: the years the roster's own birth dates are moved back (Franchise ages). With `live` and a moved roster,
    drafted players the stock roster has on no NHL or AHL club are planned like the other drafted ones. On real dates
    they are left alone: their drafts would be in the game's future, and Franchise ages would move them a second time."""
    in_game = prospect_rights.in_game(world, live, calendar) if live and calendar else {}
    stock = {w: {**p, 'own_overall': world.overall(w)} for w, p in in_game.items()
             if not 1 <= world.club(w) <= 68 and 'traded_from' not in p}
    loaded = load_plan(dataset=dataset, dataset_path=dataset_path, as_of=as_of, csv_folder=csv_folder, board=board,
                       rights=rights, live=live, clubs=_in_game(world) if live else None, in_game=stock)
    if birth_shift is None:
        birth_shift = GAME_TARGET_DRAFT_YEAR - int((loaded.get('scope') or {}).get('target_draft_year') or 2027)
    if birth_shift:
        year = int((loaded.get('scope') or {}).get('target_draft_year') or 2027)
        loaded = {**loaded, 'entries': [_class_entry(_shifted_entry(e, birth_shift), rights, year)
                                        for e in loaded['entries']]}
    places = _Places(world)
    by_birth = {}
    existing = _existing_index(world, by_birth)
    room = _room(world)
    changes, skipped = [], list(loaded.get('skipped') or [])
    target_year = (loaded.get('scope') or {}).get('target_draft_year') or 2027
    meta = {'target_year': target_year, 'game_target_year': GAME_TARGET_DRAFT_YEAR, 'rights': rights}
    names, taken, by_name = collections.Counter(), set(), _name_index(world)
    for entry in loaded['entries']:
        first, last = _ident_names(entry['prospect'].get('identity') or {})
        names[_norm(first), prospect_data.surname_key(last)] += 1
        taken.update({entry['row']} if 'row' in entry else ())
        for date in {entry['prospect']['identity']['birth_date'], entry.get('real_birth'),
                     *entry.get('other_births', ())} - {None}:
            taken.update(_match_existing(world, existing, by_birth, first, last, date))
    # those whose own club is in the game are placed first, so that nobody else fills it before them
    order = sorted(range(len(loaded['entries'])),
                   key=lambda i: _own_club(places, loaded['entries'][i]['prospect'])[0] is None)
    reordered = {}                  # prospect_id -> the model's own (role, likelihood, overall), board order on
    for x in (loaded.get('board') or {}).get('log') or []:
        reordered.setdefault(x['prospect_id'], tuple(x['before']))
    undated = {(_norm(world.first(w)), _norm(world.last(w))) for w in world.named()
               if not players.known_birth(players.birth(world, w))}
    rows = {}
    for i in order:
        entry = loaded['entries'][i]
        first, last = _ident_names(entry['prospect'].get('identity') or {})
        try:
            row = _plan_entry(world, {'scope': loaded.get('scope'), 'target_year': target_year,
                                      'game_target_year': GAME_TARGET_DRAFT_YEAR, 'rights': rights, 'taken': taken,
                                      'by_name': by_name, 'other_births': entry.get('other_births'), 'undated': undated},
                              entry['prospect'], entry['result'], places, existing, by_birth,
                              entry.get('real_birth'), names[_norm(first), prospect_data.surname_key(last)] == 1)
            if row['action'] == 'add' and room is not None:
                table = GOALIE if row['position'] == 'G' else SKATER
                needs = (BIO, table, GEAR[table], KEYS, ROWS)
                if any(room[t] < 1 for t in needs):
                    reason = 'the roster has no room for more players'
                    row = {**row, 'action': 'skip', 'text': reason, 'reason': reason, 'unplaced': False}
                else:
                    for t in needs:
                        room[t] -= 1
        except (EditError, ValueError, KeyError, TypeError, IndexError) as exc:
            row = {'key': f"prospect:{entry['prospect'].get('prospect_id')}", 'action': 'skip', 'id': None,
                   'name': (entry['prospect'].get('identity') or {}).get('name'), 'position': '',
                   'team': '', 'text': str(exc), 'reason': str(exc),
                   'prospect_id': entry['prospect'].get('prospect_id')}
        if entry.get('estimated_birth') and row['action'] in ('add', 'update'):
            row['estimated_birth'] = True
            row['text'] += '. Birth day is an estimate (1 July): only the year is known'
        if entry.get('younger') and row['action'] in ('add', 'update'):
            years = entry['younger']
            row['text'] += f". Made {years} year{'s' if years != 1 else ''} younger: the game sets the draft class by age"
        was = reordered.get(entry['prospect'].get('prospect_id'))
        if was and row['action'] in ('add', 'update'):
            row['board_before'] = list(was)
            row['text'] += (f'. Ordered by public rankings: the model gave overall {was[2]}, '
                            f"{prospect_model.ROLE_WORDS[entry['result']['group']].get(was[0], was[0])} potential, "
                            f'likelihood {was[1]}')
        rows[i] = row
    for i in sorted(rows):
        row = rows[i]
        changes.append(row)
        if row['action'] == 'skip':
            skipped.append({'prospect_id': row.get('prospect_id'), 'name': row.get('name'),
                            'reason': row.get('reason') or row.get('text')})
    raises = _raises(world, in_game, loaded['as_of'])
    traded = _traded(world, in_game) if rights else []
    drafts = _drafts(world, in_game, calendar)
    changes += raises + traded + drafts
    counts = {'add': 0, 'update': 0, 'same': 0, 'skip': 0}
    for c in changes:
        counts[c['action']] = counts.get(c['action'], 0) + 1
    per_class = collections.Counter(_draft_class_year(entry['prospect'], meta) for entry in loaded['entries']
                                    if not _keeps_club(entry['prospect'], rights))
    per_class = [{'real': real, 'game': _game_draft_year(real, meta), 'count': n}
                 for real, n in sorted(per_class.items())]
    classes = [c['game'] for c in per_class]
    unplaced = [c['name'] for c in changes if c.get('unplaced')]
    notes = [f"Prospects dataset: {len(loaded['entries'])} evaluated, "
             f"{counts['add']} new, {counts['update']} updated, {counts['same']} already up to date, "
             f"{counts['skip']} skipped. Game draft classes: {', '.join(str(c) for c in classes)}."]
    if per_class:
        notes.append('Real class, game draft, players: '
                     + '; '.join(f"{c['real']} -> {c['game']}: {c['count']}" for c in per_class) + '.')
    if unplaced:
        notes.append(f'No club the game keeps has room for {len(unplaced)}, so Franchise would not have them: '
                     + ', '.join(unplaced) + '.')
    kept = 0
    if rights:
        kept = sum(_keeps_club(loaded['entries'][i]['prospect'], rights) and row['action'] != 'skip'
                   for i, row in rows.items())
        back = sum(bool(e['prospect']['status'].get('back_in_draft')) for e in loaded['entries'])
        notes.append(f"{kept} drafted, unsigned player{'s' if kept != 1 else ''} kept with "
                     f"{'their NHL clubs' if kept != 1 else 'his NHL club'}, not in a draft class.")
        if back:
            notes.append(f'{back} more go into the 2024 draft: their clubs have no place for them in Franchise.')
    if raises:
        notes.append(f"{len(raises)} drafted player{'s' if len(raises) != 1 else ''} on AHL clubs rated too low for "
                     f"{'their picks are' if len(raises) != 1 else 'his pick is'} raised, so that Franchise is less likely "
                     'to release them. This goes above the Ratings Model, because AHL numbers say little about NHL level.')
    if drafts:
        notes.append(f"{len(drafts)} player{'s' if len(drafts) != 1 else ''} on NHL and AHL clubs shown as undrafted "
                     f"{'get their' if len(drafts) != 1 else 'gets his'} real draft year, club, round and pick.")
    if traded:
        notes.append(f"{len(traded)} prospect{'s' if len(traded) != 1 else ''} of the game's own roster go to the NHL club "
                     'that holds them today.')
    if stock:
        notes.append(f"{len(stock)} of the drafted players are the game's own. They keep their ratings, or are raised to what "
                     'the model gives a player of their pick and age.')
    elif live and not calendar:
        waiting = sum(not 1 <= world.club(w) <= 68 for w in prospect_rights.in_game(world, live, 0))
        if waiting:
            notes.append(f"{waiting} drafted player{'s' if waiting != 1 else ''} of the game's own roster can get their "
                         'NHL club once Franchise ages is applied: check prospects again after it.')
    info = None
    if loaded.get('board') is not None:
        log = loaded['board']['log']
        info = {'certainty': loaded['board']['certainty'], 'key': loaded['board']['key'],
                'reordered': sum(x['step'] == 'order' for x in log),
                'surer': sum(x['step'] == 'certainty' for x in log)}
        notes.append(f"Ordered by public rankings: {info['reordered']} prospects carry the ratings of another player of "
                     'their own class and position, so each class follows the public lists. '
                     + (f"Apart from {info['surer']} of the first {info['certainty']} in each class being one likelihood "
                        'step surer, no rating was added.' if info['certainty'] else 'No rating was added.'))
    out = {'dataset_id': loaded.get('dataset_id'), 'dataset_hash': loaded.get('dataset_hash'),
           'as_of': loaded.get('as_of'), 'source': SOURCE_LABEL + (' + your CSV folder' if csv_folder else ''),
           'target_year': target_year, 'game_target_year': GAME_TARGET_DRAFT_YEAR,
           'draft_classes': classes, 'per_class': per_class, 'unplaced': unplaced,
           'counts': counts, 'changes': changes, 'skipped': skipped, 'notes': notes}
    if info is not None:
        out['board'] = info
    if rights:
        out['rights'] = {'kept': kept}
    return out


def _room(world):
    """Free rows of the tables a new player needs one in; None on a stand-in without tables."""
    tabs = getattr(world, 'tabs', None)
    if tabs is None:
        return None
    room = {t: tabs[t].cap - tabs[t].rec_cnt for t in (BIO, SKATER, GOALIE, GEAR[SKATER], GEAR[GOALIE])}
    return {**room, KEYS: tabs[KEYS].cap - len(world.keys), ROWS: tabs[ROWS].cap - sum(map(len, world.teams.values()))}


def _savepoint(world):
    """The roster as it is now, for `_restore`; None on a stand-in without tables."""
    if getattr(world, 'tabs', None) is None:
        return None
    world.flush()
    return bytes(world.db)


def _restore(world, point):
    if point is not None:
        utah = world.utah_display
        world.db[:] = point
        world.__init__(world.db)
        world.utah_display = utah


def _raises(world, in_game, as_of):
    """Changes for the drafted players on AHL clubs who are rated below what the model gives one of their pick and age.
    Franchise lets go of the lowest rated players of a club that has too many, first-round picks among them."""
    out = []
    for w, prospect in sorted(in_game.items()):
        if not 37 <= world.club(w) <= 68:
            continue
        result = prospect_model.evaluate_player(prospect_data.canonical_to_model_player(prospect, None), as_of=as_of)
        to = _lift(world, w, result) if result.get('status') == 'ok' and result['group'] == world.group(w) else None
        if to is not None:
            draft = prospect['status']['draft']
            out.append({'key': f'raise:{w}', 'action': 'update', 'id': w, 'name': world.name(w), 'raise': True,
                        'position': world.position(w), 'team': world.team_name(world.club(w)), 'reason': '',
                        'text': f"Update: overall {world.overall(w)} -> {to}, the least for his age and pick (drafted "
                                f"{draft['year']}, {draft['overall']} overall)",
                        'prospect_id': prospect['prospect_id'], 'prospect': prospect, 'result': result, 'desired': {}})
    return out


def _drafts(world, in_game, calendar):
    """Changes for the picks on NHL and AHL clubs whose record says undrafted: the draft only. In a Franchise save these
    fields say nothing of who holds him: 415 NHL players drafted by another club are all with the club they are on."""
    from . import timeshift
    out = []
    for w, p in sorted(in_game.items()):
        if not 1 <= world.club(w) <= 68 or not timeshift._undrafted(world, w):
            continue
        d = p['status']['draft']
        bio = {'YKzW': d['year'] - 1900 - calendar, 'vgWu': NUMBERS[d['team']], 'ccjU': d['round'], 'tTfW': d['overall']}
        out.append({'key': f'draft:{w}', 'action': 'update', 'id': w, 'name': world.name(w), 'bio': bio,
                    'position': world.position(w), 'team': world.team_name(world.club(w)), 'reason': '',
                    'text': f"Update: drafted {d['year']} by {world.team_name(bio['vgWu'])}, round {d['round']}, pick {d['overall']}",
                    'prospect_id': p['prospect_id'], 'prospect': p, 'result': {'status': 'ok'}, 'desired': {}})
    return out


def _traded(world, in_game):
    """Changes for the prospects the stock roster has with a club that has traded their rights since: the holder only."""
    return [{'key': f'traded:{w}', 'action': 'update', 'id': w, 'name': world.name(w), 'traded': True,
             'position': world.position(w), 'team': world.team_name(world.club(w)), 'reason': '',
             'text': f"Update: {world.team_name(p['traded_from'])} prospect -> "
                     f"{world.team_name(NUMBERS[p['status']['rights_team']])} prospect",
             'prospect_id': p['prospect_id'], 'prospect': p, 'result': {'status': 'ok'}, 'desired': {}}
            for w, p in sorted(in_game.items()) if 'traded_from' in p]


def _in_game(world):
    """`load_plan`'s `clubs` of a roster."""
    out = {}
    for w in world.at:
        if 1 <= world.club(w) <= 68:
            out[update.norm(world.first(w) + world.last(w))] = 'club'
        elif w <= MADE_IDS:
            out.setdefault(update.norm(world.first(w) + world.last(w)), 'game')
    return out


def _class_entry(entry, rights, target):
    """The entry with the birth date the game needs for his draft class; `other_births` has the dates the same player
    is written with when the rights option is the other way, so he is found again and never made twice."""
    prospect, born = entry['prospect'], entry['prospect']['identity']['birth_date']
    meta = {'target_year': target, 'rights': rights}
    keeps = _keeps_club(prospect, rights)
    drafts = _class_date(born, _game_draft_year(_draft_class_year(
        prospect, {**meta, 'rights': False} if keeps else meta), meta))
    use = born if keeps else drafts
    out = {**entry, 'other_births': [d for d in (born, drafts) if d != use]}
    if use != born:
        out.update(younger=int(use[:4]) - int(born[:4]),
                   prospect={**prospect, 'identity': {**prospect['identity'], 'birth_date': use}})
    return out


def _shifted_entry(entry, years):
    from . import timeshift           # it imports this module
    ident = dict((entry['prospect'].get('identity') or {}))
    real = ident['birth_date']
    ident['birth_date'] = timeshift.shift_date(real, years)
    return {**entry, 'real_birth': real, 'prospect': {**entry['prospect'], 'identity': ident}}


def apply(world, plan_or_dataset, *, skip=(), take=()):
    """Apply a preview plan (or preview a dataset first) to `world`; returns {'changed','ids','counts','notes'}.

    A player who cannot be written is left exactly as he was (or out). No save is written here; the caller wraps this
    in its normal backup/undo/save transaction.
    """
    plan = plan_or_dataset if isinstance(plan_or_dataset, dict) and 'changes' in plan_or_dataset else preview(world, plan_or_dataset)
    start = _savepoint(world)
    out = _apply(world, plan, set(skip))
    if out['failed'] and start is not None:      # rare: once more, with a way back before each player
        _restore(world, start)
        out = _apply(world, plan, set(skip), careful=True)
    return out


def _apply(world, plan, skip, careful=False):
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
        point = _savepoint(world) if careful else None
        try:
            team = change.get('team_no') or 0
            if team and len(world.teams.get(team, ())) >= ROW_LIMIT:     # filled since the preview
                places = places or _Places(world)
                places.rows.update({n: len(world.teams.get(n, ())) for n in places.rows})
                team = _team_for(places, prospect)[0]
            if change['action'] == 'add':
                if not team:
                    unplaced.append(change.get('name'))
                    continue
                w = _create(world, prospect, result, desired, team)
                added.append(w)
                touched_teams.add(team)
                change['id'] = w
            else:
                w = change.get('id')
                if w is None or w not in world.at:
                    failed.append(f"{change.get('name')}: player no longer exists")
                    continue
                if change.get('move_team') and not team:
                    unplaced.append(change.get('name'))
                if change.get('move_team') and team:
                    row = world.club_row(w)
                    if row is not None:                 # off a team Franchise would drop him from
                        touched_teams.add(world.club(w))
                        world._drop_row(row)
                        world.set_bio(w, 'dXSB', 0)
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
                if change.get('bio'):
                    for tag, value in change['bio'].items():
                        world.set_bio(w, tag, value)
                elif change.get('traded'):
                    world.set_bio(w, 'dbBW', NUMBERS[prospect['status']['rights_team']])
                elif change.get('raise'):
                    _lift(world, w, result, write=True)
                else:
                    _write_prospect(world, w, prospect, result, desired, created=False)
                updated.append(w)
        except (EditError, ValueError, KeyError, TypeError, IndexError, OverflowError) as exc:
            _restore(world, point)
            failed.append(f"{change.get('name')}: {exc}")
    for team in sorted(touched_teams):
        point = _savepoint(world) if careful else None
        try:
            lineups.refill(world, team)
        except EditError as exc:
            _restore(world, point)
            failed.append(f"{world.team_name(team)} lines: {exc}")
    notes = list(plan.get('notes') or [])
    if unplaced and unplaced != plan.get('unplaced'):
        notes.append('No club had room for: ' + ', '.join(unplaced) + '.')
    if failed:
        notes.append(f'{len(failed)} not written: ' + '; '.join(failed))
    return {'changed': bool(added or updated), 'ids': added + updated, 'added': added, 'updated': updated,
            'failed': failed, 'unplaced': unplaced, 'notes': notes}
