"""Who holds a prospect's rights today, from NHL.com, and the drafted players the bundled list does not have.

The bundled list knows the club that drafted a player. Rights are traded: Will Zellers (drafted by Colorado) is
Boston's, Michael Hage (Montreal) is Detroit's. NHL.com's player search lists every player an NHL club holds, with
that club, in one page, so nothing has to be kept up by hand. Its club prospect lists and draft pages give the birth
date and the pick of drafted players nobody here has stats for; they are rated on their pick and age only.

`gather` reads the pages (sources.Web: cached, HTTPS, the hosts sources.HOSTS names). The rest is pure.
"""
import collections
import json

from . import sources, update
from .errors import SyncError
from .world import NUMBERS

SEARCH = 'https://search.d3.nhle.com/api/v1/search/player?culture=en-us&limit=25000&q=*&active=true'
CLUB = sources.NHL + '/prospects/{club}'
PICKS = sources.NHL + '/draft/picks/{year}/all'
YEARS = 4                       # drafts looked at for missing players: the last four before the target class
KEEP = 8                        # unsigned prospects a club keeps; its others go back into the draft (see `overflow`)
LEAST_PLAYERS, LEAST_CLUBS = 1000, 30


def parse_holders(raw):
    out = [[str(p['name']).strip(), str(p['teamAbbrev']).strip().upper(), bool(p.get('lastSeasonId'))] for p in json.loads(raw)
           if p.get('name') and p.get('teamAbbrev')]
    if len(out) < LEAST_PLAYERS or len({club for _n, club, _played in out if club in NUMBERS}) < LEAST_CLUBS:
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
            out.append({'first': first, 'last': last, 'club': p['teamAbbrev'], 'round': int(p['round']),
                        'pick': int(p['pickInRound']), 'overall': int(p['overallPick'])})
    if not out:
        raise sources.FormatError("NHL.com's draft page has no players")
    return out


def gather(target_year, refresh=True):
    """{'holders', 'prospects', 'picks', 'saved', 'notes'}. SyncError when the list of who holds whom cannot be read."""
    web = sources.Web(refresh)
    try:
        holders = web.read(SEARCH, parse_holders)
    except (OSError, sources.FormatError) as e:
        raise SyncError(f"NHL.com's list of who holds which player could not be read. {sources._why(e)}") from e
    years = range(int(target_year) - YEARS, int(target_year))
    jobs = {('club', c): lambda c=c: web.read(CLUB.format(club=c), parse_prospects) for c in sources.CLUBS}
    jobs.update({('year', y): lambda y=y: web.read(PICKS.format(year=y), parse_picks) for y in years})
    pages = web.each(jobs, lambda: None)
    lost = [k for k, v in pages.items() if isinstance(v, Exception)]
    notes = []
    if lost:
        notes.append(f"{len(lost)} of NHL.com's {len(jobs)} prospect and draft pages could not be read, so some drafted "
                     'players may be missing. Check again later.')
    good = {k: v for k, v in pages.items() if k not in lost}
    return {'holders': holders, 'prospects': [p for k, v in good.items() if k[0] == 'club' for p in v],
            'picks': {k[1]: v for k, v in good.items() if k[0] == 'year'}, 'saved': web.saved, 'notes': notes}


def target_year():
    """The real draft class the bundled list puts into the game's first draft."""
    from . import prospect_data
    return int((prospect_data.load_dataset().get('scope') or {}).get('target_draft_year') or 2027)


def _names(name):
    first, _space, last = name.partition(' ')
    return update.norm(first), update.norm(last)


class Holders:
    """club(name) -> the one NHL club that holds a player of that name today, or ''."""

    def __init__(self, rows):
        self.whole, self.last = collections.defaultdict(set), collections.defaultdict(list)
        self.played = set()                     # who has been in the NHL: the roster update's, not a prospect
        for name, club, played in rows:
            if club in NUMBERS:
                self.whole[update.norm(name)].add(club)
                if played:
                    self.played.add(update.norm(name))
                first, last = _names(name)
                self.last[last].append((first, club))

    def club(self, name):
        clubs = self.whole.get(update.norm(name))
        if not clubs:                           # Alex and Alexander
            first, last = _names(name)
            clubs = {club for f, club in self.last.get(last, ()) if update.same_first(f, first)}
        return next(iter(clubs)) if len(clubs) == 1 else ''


def with_holder(prospect, holders):
    """The drafted prospect with `status.rights_team`, the club that holds him today, when NHL.com names one."""
    club = holders.club((prospect.get('identity') or {}).get('name') or '')
    return {**prospect, 'status': {**prospect['status'], 'rights_team': club}} if club else prospect


def missing(live, holders, known):
    """Canonical records of the drafted players a club holds who are not among `known` ({normal name})."""
    picks = {}
    for year, rows in live['picks'].items():
        for p in rows:
            picks.setdefault(update.norm(p['first'] + p['last']), []).append((int(year), p))
    out, seen = [], set()
    for p in live['prospects']:
        name, key = f"{p['first']} {p['last']}", update.norm(p['first'] + p['last'])
        mine, club = picks.get(key, ()), holders.club(name)
        if key in known or key in seen or key in holders.played or len(mine) != 1 or not club:
            continue
        seen.add(key)
        year, pick = mine[0]
        side = {'C': 'C', 'L': 'LW', 'R': 'RW', 'G': 'G', 'D': 'RD' if p['hand'] == 'R' else 'LD'}[p['position']]
        out.append({'prospect_id': f"nhl-{p['nhl']}", 'draft_class_year': year,
                    'identity': {'name': name, 'first_name': p['first'], 'last_name': p['last'],
                                 'birth_date': p['birth'], 'position': side,
                                 'position_group': {'G': 'G', 'D': 'D'}.get(p['position'], 'F'),
                                 'shoots': p['hand'] or None, 'height_cm': p['height_cm'], 'weight_kg': p['weight_kg'],
                                 'nationality': p['country'], 'hometown': p['birthplace'], 'external_ids': {}},
                    'status': {'roster_status': 'drafted_amateur', 'include_in_draft_pool_default': True,
                               'rights_team': club, 'listed_only': True,
                               'draft': {'status': 'drafted', 'year': year, 'round': pick['round'], 'pick': pick['pick'],
                                         'overall': pick['overall'], 'team': pick['club']}},
                    'seasons': [], 'rankings': [], 'tournaments': []})
    return out


def overflow(entries, keep=KEEP):
    """Ids of the entries beyond the best `keep` of each club: Franchise gives a club about 50 places, its NHL and AHL
    players included, and lets go of the rest itself, so these go back into the draft by name instead."""
    clubs = collections.defaultdict(list)
    for e in entries:
        status = e['prospect']['status']
        clubs[status.get('rights_team') or (status.get('draft') or {}).get('team')].append(e)
    out = set()
    for rows in clubs.values():
        rows.sort(key=lambda e: (-int(e['result']['projected_current_ovr']),
                                 int((e['prospect']['status'].get('draft') or {}).get('overall') or 999),
                                 str(e['prospect'].get('prospect_id'))))
        out.update(id(e) for e in rows[keep:])
    return out
