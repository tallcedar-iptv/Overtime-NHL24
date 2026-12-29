"""Who holds a prospect's rights today, from NHL.com, and the drafted players the bundled list does not have.

The bundled list knows the club that drafted a player. Rights are traded: Will Zellers (drafted by Colorado) is
Boston's, Michael Hage (Montreal) is Detroit's. NHL.com's player search lists every player an NHL club holds, with
that club, in one page, so nothing has to be kept up by hand. Its club prospect lists and draft pages give the birth
date and the pick of drafted players nobody here has stats for; they are rated on their pick and age only. The club lists
leave many out, so a pick of the first two rounds who is on none is read from his own page. The same
pages say who was drafted among the players the game has already (`in_game`).

`gather` reads the pages (sources.Web: cached, HTTPS, the hosts sources.HOSTS names). The rest is pure.
"""
import collections
import json

from . import players, sources, update
from .errors import Cancelled, SyncError
from .world import CODES, NUMBERS

SEARCH = 'https://search.d3.nhle.com/api/v1/search/player?culture=en-us&limit=25000&q=*&active=true'
CLUB = sources.NHL + '/prospects/{club}'
PICKS = sources.NHL + '/draft/picks/{year}/all'
PLAYER = sources.NHL + '/player/{id}/landing'
PAGE_ROUNDS = 2                 # rounds whose picks are looked up one by one when no club list has them
PAGE_FRESH = 7 * 24 * 3600      # seconds: what is read from a player's page hardly changes
YEARS = 4                       # drafts looked at for missing players: the last four before the target class
KEEP = 8                        # unsigned prospects a club keeps; its others go back into the draft (see `overflow`)
LEAST_PLAYERS, LEAST_CLUBS = 1000, 30
MOVED = {'ARI': 'UTA'}          # Arizona's picks (NHL.com's 2023 draft page still says ARI) are Utah's: the game's club 23


def code(club):
    """An NHL club's code as the game knows it: ARI is Utah."""
    club = str(club or '').strip().upper()
    return MOVED.get(club, club)


def parse_holders(raw):
    out = [[str(p['name']).strip(), str(p['teamAbbrev']).strip().upper(), bool(p.get('lastSeasonId')),
            str(p.get('playerId') or '')] for p in json.loads(raw) if p.get('name') and p.get('teamAbbrev')]
    if len(out) < LEAST_PLAYERS or len({row[1] for row in out if row[1] in NUMBERS}) < LEAST_CLUBS:
        raise sources.FormatError("NHL.com's player list is not a whole one")
    return out


def parse_prospects(raw):
    body, out = json.loads(raw), []
    for group in ('forwards', 'defensemen', 'goalies'):
        for p in body.get(group) or []:
            born = p.get('birthDate') or ''
            if len(born) != 10 or p.get('positionCode') not in ('C', 'L', 'R', 'D', 'G'):
                continue
            out.append({'nhl': int(p['id']), 'first': sources._word(p, 'firstName'), 'last': sources._word(p, 'lastName'),
                        'birth': born, 'position': p['positionCode'], 'hand': p.get('shootsCatches') or '',
                        'height_cm': p.get('heightInCentimeters'), 'weight_kg': p.get('weightInKilograms'),
                        'country': p.get('birthCountry') or '', 'birthplace': sources._word(p, 'birthCity')})
    return out


def parse_picks(raw):
    out = []
    for p in json.loads(raw)['picks']:
        first, last = sources._word(p, 'firstName'), sources._word(p, 'lastName')
        if first and last:                      # a forfeited pick has no player
            out.append({'first': first, 'last': last, 'club': code(p['teamAbbrev']), 'round': int(p['round']),
                        'pick': int(p['pickInRound']), 'overall': int(p['overallPick'])})
    if not out:
        raise sources.FormatError("NHL.com's draft page has no players")
    return out


def parse_player(raw):
    """A player's own page as a row of `parse_prospects`, with his club, his draft ('drafted': [year, overall pick]) and
    whether he is an NHL player now ('in_nhl': the last club he played for is an NHL one). None without what is needed."""
    p = json.loads(raw)
    born, draft = p.get('birthDate') or '', p.get('draftDetails') or {}
    if len(born) != 10 or p.get('position') not in ('C', 'L', 'R', 'D', 'G') or not draft.get('overallPick'):
        return None
    seasons = p.get('seasonTotals') or []
    return {'nhl': int(p['playerId']), 'first': sources._word(p, 'firstName'), 'last': sources._word(p, 'lastName'),
            'birth': born, 'position': p['position'], 'hand': p.get('shootsCatches') or '',
            'height_cm': p.get('heightInCentimeters'), 'weight_kg': p.get('weightInKilograms'),
            'country': p.get('birthCountry') or '', 'birthplace': sources._word(p, 'birthCity'),
            'club': p.get('currentTeamAbbrev') or '', 'drafted': [int(draft['year']), int(draft['overallPick'])],
            'in_nhl': bool(seasons) and seasons[-1].get('leagueAbbrev') == 'NHL'}


def known_names(prospects, year):
    """{normal name} of the bundled list's players who can be a pick of `year` or of the drafts before it by that name. One
    who was drafted, or whose birth date is not known, can; a boy too young for that draft is another player."""
    out = set()
    for p in prospects:
        ident, status = p.get('identity') or {}, p.get('status') or {}
        born = ident.get('birth_date') or ''
        if status.get('roster_status') == 'drafted_amateur' or len(born) != 10 or (
                year - int(born[:4]) - (born[5:] > '09-15') >= 18):
            out.add(update.norm(ident.get('name') or ''))
    return out


def _unlisted(holders, prospects, picks):
    """{NHL.com id: (year, overall pick)} of the early picks no club list has whom the player search names once."""
    from . import prospect_data
    listed = {update.norm(p['first'] + p['last']) for p in prospects} | known_names(
        prospect_data.load_dataset()['prospects'], max(map(int, picks), default=0))
    ids = collections.defaultdict(set)
    for name, _club, _played, *number in holders:       # a page saved by an older version has no number
        ids[update.norm(name)].update(x for x in number if x)
    out = {}
    for year, rows in picks.items():
        for p in rows:
            key = update.norm(p['first'] + p['last'])
            if p['round'] <= PAGE_ROUNDS and key not in listed and len(ids[key]) == 1:
                out[next(iter(ids[key]))] = [int(year), p['overall']]
    return out


def gather(target_year, refresh=True, cache=None, used=None, cancelled=None):
    """{'holders', 'prospects', 'picks', 'saved', 'notes'}. SyncError when the list of who holds whom cannot be read."""
    def check():
        if cancelled is not None and cancelled():
            raise Cancelled('Cancelled.')
    check()
    web, older = (sources.Web(refresh, folder=cache) if cache else sources.Web(refresh)), False
    if cancelled is not None:
        web.cancelled = cancelled
    fallback = None
    try:
        try:                        # kept apart from the page of 0.1.31, which cannot read one with ids
            holders = web.read(SEARCH, parse_holders, tag='ids')
        except (OSError, sources.FormatError):
            fallback = sources.Web(False, folder=cache) if cache else sources.Web(False)
            if cancelled is not None:
                fallback.cancelled = cancelled
            holders, older = fallback.read(SEARCH, parse_holders), True
    except (OSError, sources.FormatError) as e:
        raise SyncError(f"NHL.com's list of who holds which player could not be read. {sources._why(e)}") from e
    years = range(int(target_year) - YEARS, int(target_year))
    jobs = {('club', c): lambda c=c: web.read(CLUB.format(club=c), parse_prospects) for c in sources.CLUBS}
    jobs.update({('year', y): lambda y=y: web.read(PICKS.format(year=y), parse_picks) for y in years})
    pages = web.each(jobs, lambda: None, cancelled=cancelled)
    lost = [k for k, v in pages.items() if isinstance(v, Exception)]
    prospects = [{**p, 'club': k[1]} for k in jobs if k not in lost and k[0] == 'club' for p in pages[k]]
    picks = {k[1]: pages[k] for k in jobs if k not in lost and k[0] == 'year'}
    # without every club list nobody can tell who is on none
    early = _unlisted(holders, prospects, picks) if not any(k[0] == 'club' for k in lost) else {}
    check()
    single = web.each({n: lambda n=n: web.read(PLAYER.format(id=n), parse_player, fresh=PAGE_FRESH) for n in early},
                      lambda: None, cancelled=cancelled)
    lost += [n for n, v in single.items() if isinstance(v, Exception)]
    prospects += [single[n] for n in early if n not in lost and single[n] and single[n]['drafted'] == early[n]]
    jobs.update(single)
    notes = []
    if lost:
        notes.append(f"{len(lost)} of NHL.com's {len(jobs)} prospect, player and draft pages could not be read, so some drafted "
                     'players may be missing. Check again later.')
    if used is not None:
        used.update(web.used)
        if fallback is not None:
            used.update(fallback.used)
    return {'holders': holders, 'prospects': prospects, 'picks': picks, 'saved': web.saved or older, 'notes': notes}


def saved_births():
    """[(first, last, birth)] of the players on the NHL.com club prospect lists the last update saved, read from those
    copies only, never the network. A drafted junior of the stock roster that the update wrote (`in_game`) has his real
    birth date there and nowhere else, and the time shift needs it for one it made younger."""
    web, out = sources.Web(False), []
    for club in sources.CLUBS:
        try:
            rows = web.read(CLUB.format(club=club), parse_prospects)
            out += [(p['first'], p['last'], p['birth']) for p in rows if len(str(p.get('birth') or '')) == 10]
        except (OSError, sources.FormatError, KeyError, TypeError, AttributeError):
            continue
    return out


def target_year():
    """The real draft class the bundled list puts into the game's first draft."""
    from . import prospect_data
    return int((prospect_data.load_dataset().get('scope') or {}).get('target_draft_year') or 2027)


def _names(name):
    first, _space, last = name.partition(' ')
    return update.norm(first), update.norm(last)


class Holders:
    """club(...) -> the one NHL club that holds a player today, or ''."""

    def __init__(self, rows):
        self.ids = {}                           # NHL.com id -> club
        self.rows = collections.defaultdict(list)           # normal last name -> [(first, whole name, club, played, id)]
        self.played = set()                     # who has been in the NHL: the roster update's, not a prospect
        for name, club, played, *number in rows:
            if club in NUMBERS:
                number = str(number[0]) if number else ''      # a page saved by an older version has none
                first, last = _names(name)
                self.rows[last].append((first, update.norm(name), club, bool(played), number))
                if number:
                    self.ids[number] = club
                if played:
                    self.played.add(update.norm(name))

    def club(self, name, number='', own='', pick=False):
        """The club of the player with this NHL.com id (`number`). Without one on both sides his name decides: the full name
        among those who have not played in the NHL, then a like first name among them (Alex and Alexander), then the full
        name among those who have. A like first name among those is enough only for a `pick`, one known to be a recent pick
        by his id, birth date or age: for anybody else it could be a veteran namesake. `own`: the club whose page lists him,
        for when this does not say."""
        number, key, (first, last) = str(number or ''), update.norm(name), _names(name)
        if number in self.ids:
            return self.ids[number]
        # one with another id is another man
        rows = [r for r in self.rows.get(last, ()) if not (number and r[4])]
        full = [{r[2] for r in rows if r[1] == key and r[3] == played} for played in (False, True)]
        like = [{r[2] for r in rows if update.same_first(r[0], first) and r[3] == played} for played in (False, True)]
        if full[0] and full[1]:                 # he could be either
            return own
        clubs = full[0] or like[0] or full[1] or (like[1] if pick else ())
        return next(iter(clubs)) if len(clubs) == 1 else own


def with_holder(prospect, holders, page=None):
    """The drafted prospect with `status.rights_team`, the club that holds him today, when NHL.com names one. `page`: his
    row of `live['prospects']`, when there is one with his name and birth date."""
    page = page or {}
    club = holders.club((prospect.get('identity') or {}).get('name') or '', page.get('nhl'), page.get('club') or '', bool(page))
    return {**prospect, 'status': {**prospect['status'], 'rights_team': club}} if club else prospect


def _picks(live):
    """{normal name: [(year, pick)]} of the drafts read."""
    out = collections.defaultdict(list)
    for year, rows in live['picks'].items():
        for p in rows:
            out[update.norm(p['first'] + p['last'])].append((int(year), {**p, 'club': code(p['club'])}))
    return out


def _record(number, p, side, year, pick, club):
    """The canonical record of a drafted player: what a page says of him (`p`), his pick and the club that holds him."""
    return {'prospect_id': number, 'draft_class_year': year,
            'identity': {'name': f"{p['first']} {p['last']}", 'first_name': p['first'], 'last_name': p['last'],
                         'birth_date': p['birth'], 'position': side,
                         'position_group': 'G' if side == 'G' else 'D' if side in ('LD', 'RD') else 'F',
                         'shoots': p.get('hand') or None, 'height_cm': p.get('height_cm'), 'weight_kg': p.get('weight_kg'),
                         'nationality': p.get('country') or '', 'hometown': p.get('birthplace') or '', 'external_ids': {}},
            'status': {'roster_status': 'drafted_amateur', 'include_in_draft_pool_default': True,
                       'rights_team': club, 'listed_only': True,
                       'draft': {'status': 'drafted', 'year': year, 'round': pick['round'], 'pick': pick['pick'],
                                 'overall': pick['overall'], 'team': pick['club']}},
            'seasons': [], 'rankings': [], 'tournaments': []}


def missing(live, holders, known, alike=None):
    """Canonical records of the drafted players a club holds who are not among `known` ({normal name}) nor `alike`
    ({(normal last name, birth date): [normal first names]}: the same man spelt another way, Timofei and Timofey)."""
    alike = alike or {}
    picks, out, seen = _picks(live), [], set()
    for p in live['prospects']:
        name, key = f"{p['first']} {p['last']}", update.norm(p['first'] + p['last'])
        mine = picks.get(key, ())
        pick = len(mine) == 1 and _of_age(p['birth'], mine[0][0])
        club = holders.club(name, p['nhl'], p.get('club') or '', pick)
        # one who has been in the NHL is the roster update's, unless his own page says he is not there now
        if key in known or key in seen or p.get('in_nhl', key in holders.played) or len(mine) != 1 or not club:
            continue
        if any(update.same_first(f, update.norm(p['first'])) for f in alike.get((update.norm(p['last']), p['birth']), ())):
            continue
        seen.add(key)
        year, pick = mine[0]
        side = {'C': 'C', 'L': 'LW', 'R': 'RW', 'G': 'G', 'D': 'RD' if p['hand'] == 'R' else 'LD'}[p['position']]
        out.append(_record(f"nhl-{p['nhl']}", p, side, year, pick, club))
    return out


def _of_age(born, year):
    """Whether one born on `born` could be picked in the draft of `year`: 18 by 15 September, and not long past it."""
    return 18 <= year - int(born[:4]) - (born[5:] > '09-15') <= 22


def in_game(world, live, back):
    """{player id: canonical record, with 'row': player id} of the drafted players who are in the game already, on a
    roster whose birth dates are `back` years before the real ones. Off the NHL and AHL clubs only players of the stock
    roster nobody holds, or whom the update has given their club, and whose rights an NHL club has today; and those the
    stock roster has with another club than NHL.com ('traded_from': that club's number).

    A birth date NHL.com lists decides, whatever way the first name is spelt. Without one it takes the only pick and the
    only player of that name, of an age to be picked in that draft and, on an NHL or AHL club, with the club that drafted
    or holds him. Whoever could be two people is left out."""
    from . import prospect_data, prospect_update, timeshift
    holders, pages, births = Holders(live['holders']), collections.defaultdict(list), {}
    by_name, by_day = collections.defaultdict(list), collections.defaultdict(list)
    for p in live['prospects']:
        pages[update.norm(p['first'] + p['last'])].append(p)
    for w in world.named():
        if w in world.rated:
            births[w] = players.birth(world, w)
            by_name[update.norm(world.first(w) + world.last(w))].append(w)
            by_day[births[w][5:]].append(w)
    on_club = lambda w: 1 <= world.club(w) <= 68
    # one the update put into the game's draft was made younger for it (prospect_update._class_date)
    younger = lambda w: timeshift._undrafted(world, w) and timeshift._update_made(world, w)

    def is_he(w, p, born):
        same = update.norm(world.first(w) + world.last(w)) == update.norm(p['first'] + p['last'])
        if births[w] == update.swapped(born):
            return same
        return (births[w] == born or births[w][5:] == born[5:] and births[w] > born and younger(w)) and (
            same or prospect_data.same_person_names(p['first'], p['last'], world.first(w), world.last(w))
            or update.one_man((p['first'], p['last']), (world.first(w), world.last(w))) == 2)
    out, twice = {}, set()
    for key, mine in _picks(live).items():
        listed = pages.get(key, ())
        if len(mine) != 1 or len({p['birth'] for p in listed}) > 1:
            continue
        (year, pick), p = mine[0], listed[0] if listed else None
        # whoever is found below has the age of this pick
        holder = holders.club(f"{pick['first']} {pick['last']}", (p or {}).get('nhl'), pick=True)
        club = holder or (p or {}).get('club') or (
            pick['club'] if year >= max(map(int, live['picks'])) - 1 else '')      # two drafts back his rights can have lapsed
        if p:
            if not _of_age(p['birth'], year):
                continue
            born = timeshift.shift_date(p['birth'], -back)
            found = [w for day in {born[5:], update.swapped(born)[5:]} for w in by_day.get(day, ()) if is_he(w, p, born)]
            found = [w for w in found if on_club(w)] or found       # in the game twice: the one who plays there is he
        else:
            found = [w for w in by_name.get(key, ())
                     if _of_age(timeshift.shift_date(births[w], back), year) or younger(w)]
        if len(found) != 1:
            continue
        w = found[0]
        if on_club(w):
            of = CODES.get(world.club(w) if world.club(w) <= 32 else world.bio(w, 'dbBW'))
            if not p and of not in (club, pick['club']):
                continue
        elif w > prospect_update.MADE_IDS or not club:
            continue
        held = not on_club(w) and not timeshift._rights_made(world, w) and world.bio(w, 'dbBW')
        if held:                                                    # the stock roster's holder stays, unless he was traded
            if holder in ('', CODES.get(held)):
                continue
        elif not on_club(w) and not timeshift._rights_made(world, w) and not timeshift._undrafted(world, w):
            continue
        real = p['birth'] if p else timeshift.shift_date(births[w], back)
        if not _of_age(real, year):                                 # made younger, and nobody lists his birth date
            real = f"{year - 18 - (real[5:] > '09-15')}{real[4:]}"
        if w in out:
            twice.add(w)
        page = p or {'first': pick['first'], 'last': pick['last']}
        number = f"nhl-{p['nhl']}" if p else f"pick-{year}-{pick['overall']}"
        out[w] = {**_record(number, {**page, 'birth': real}, world.position(w), year, pick, club), 'row': w,
                  **({'traded_from': held} if held else {})}
    return {w: r for w, r in out.items() if w not in twice}


def overflow(entries, keep=KEEP):
    """Ids of the entries beyond the best `keep` of each club: Franchise gives a club about 50 places, its NHL and AHL
    players included, and lets go of the rest itself, so these go back into the draft by name instead."""
    clubs = collections.defaultdict(list)
    for e in entries:
        status = e['prospect']['status']
        clubs[code(status.get('rights_team') or (status.get('draft') or {}).get('team'))].append(e)
    out = set()
    for rows in clubs.values():
        rows.sort(key=lambda e: (-max(int(e['result']['projected_current_ovr']), e.get('own_overall') or 0),
                                 int((e['prospect']['status'].get('draft') or {}).get('overall') or 999),
                                 str(e['prospect'].get('prospect_id'))))
        out.update(id(e) for e in rows[keep:])
    return out
