"""Bring an open roster up to today's NHL: who plays where, who is new, who is gone, numbers, letters and lines.

`run` works on a World and records every change; the preview runs it on a copy, the real thing on the open roster, so
what is shown is what is done. The rules follow Overtime's rosterupdate.py for NHL 19:
- a real player is matched to the game's by name and birth date, never by name alone when the dates disagree
- a matched player moves with his ratings as they are; nobody's ratings change
- a player on a club here but on no real list leaves, unless he is hurt (Daily Faceoff still lists him with the club)
- a newcomer keeps his real number; whoever wore it gives way

One update is enough: planning again on the result proposes nothing but what was left unticked. So the steps decide
from the roster as it is at that moment, never from what they expect to happen: arrivals and new players come first,
departures and fill-ins after them, and a change that cannot be made is only noted.
"""
import re
import unicodedata
from statistics import median

from . import contracts, lineups, players
from .errors import EditError
from .sources import AHL_NAMES, CLUBS, OUT
from .world import CODES, NUMBERS, ROW_LIMIT, group

SWITCHES = (
    ('moves', 'Player moves', 'Puts every real NHL player the game has on his club.', True, 'NHL.com'),
    ('create', 'New players', "Makes the real NHL players the game does not have. Their overall is an estimate from this "
     "season's numbers.", True, 'NHL.com'),
    ('releases', 'Players who left', 'Takes players off an NHL club they are no longer with: to the AHL club that lists '
     'them, else to the free agents. Hurt players stay.', True, 'NHL.com, Daily Faceoff'),
    ('numbers', 'Jersey numbers', 'The numbers the players wear now.', True, 'NHL.com'),
    ('letters', 'Captains', "The C and the A's of each club's last game.", True, 'NHL.com game reports'),
    ('lines', 'Real lines', 'Lines, pairs, goalies, power play and penalty kill as last announced. What is not known is '
     'dealt.', True, 'Daily Faceoff'),
    ('ahl', 'AHL clubs', 'Puts players the game has on the AHL club that lists them; players on an AHL club that no '
     'AHL list has go to the free agents.', True, 'AHL'),
    ('ahl_create', 'New AHL players', 'Makes the AHL players the game does not have: a few hundred, with estimated '
     'ratings. Needs AHL clubs.', True, 'AHL'),
    ('contracts', 'Contracts', 'Gives NHL players, and young ones in the AHL, who have no contract an estimated one: '
     'entry level at $900,000 for the young, two seasons for the others. Without it Franchise makes them free agents '
     'after a season. Contracts that are there stay.', True, 'Estimated from age'),
    ('ratings', 'Ratings Model',
     'Rewrites every NHL and AHL player in the open roster from real stats using the calibrated ratings model: '
     'MoneyPuck.com + NHL Edge + NHL.com club stats for NHL players, AHL hockeytech stats for AHL players. '
     'Attributes map from the model groups and the overall uses the proven formula. Players outside the '
     'NHL/AHL scope (ECHL, European, junior, legacy, free agents) are left unchanged and counted separately. '
     'A guess from numbers, not EA\'s formula.', False, 'MoneyPuck.com, NHL Edge, NHL.com, AHL'))
SPARE = (*range(40, 99), *range(10, 40), *range(1, 10))     # the order free numbers are handed out in
DATED = 6               # years a prospect's birth date in the game can be off his real one
CAP = 84                # the highest overall given to a player nobody has rated
NEED = {'F': 12, 'D': 6, 'G': 2}        # the least a club has to dress
DEFAULTS = {key: default for key, _l, _n, default, _s in SWITCHES}
# first names that are the same man
ALIASES = [{'alexander', 'alex', 'alexandre', 'aleksander', 'aleksandr', 'sasha'}, {'matthew', 'matt', 'mathew'},
           {'michael', 'mike', 'mikey'}, {'nicholas', 'nick', 'nicolas', 'nik', 'nikolai'}, {'joshua', 'josh'},
           {'joseph', 'joe', 'joey'}, {'benjamin', 'ben'}, {'cameron', 'cam'}, {'jacob', 'jake', 'jakob'},
           {'john', 'jack', 'johnny', 'jon', 'jonathan', 'jonathon'}, {'thomas', 'tom', 'tommy', 'tomas'},
           {'christopher', 'chris'}, {'daniel', 'dan', 'danny'}, {'timothy', 'tim'}, {'zachary', 'zach', 'zack', 'zac'},
           {'mitchell', 'mitch'}, {'samuel', 'sam', 'sammy'}, {'william', 'will', 'billy', 'bill'},
           {'robert', 'rob', 'bob', 'bobby', 'robby'}, {'anthony', 'tony'}, {'charles', 'charlie', 'chuck'},
           {'patrick', 'pat'}, {'phillip', 'philip', 'phil', 'philippe'}, {'gregory', 'greg'}, {'steven', 'steve', 'stephen'},
           {'andrew', 'drew', 'andy'}, {'evgeny', 'evgeni', 'yevgeni', 'evgenii'}, {'maxime', 'max', 'maxim', 'maksim'},
           {'vincent', 'vinny', 'vinnie'}, {'edward', 'eddie', 'ed'}, {'theodore', 'theo', 'teddy'}, {'louis', 'louie'},
           {'janis', 'jj'}, {'gabriel', 'gabe'}, {'frederick', 'fred', 'freddy', 'frederic'}, {'artem', 'artyom'},
           {'egor', 'yegor'}, {'dmitri', 'dmitry', 'dmitriy'}, {'emil', 'emile'}, {'lukas', 'lucas', 'luke'}]
ALIAS = {name: i for i, names in enumerate(ALIASES) for name in names}


def norm(text):
    text = unicodedata.normalize('NFKD', text.replace('ø', 'o').replace('Ø', 'O').replace('æ', 'ae').replace('ß', 'ss')
                                 .replace('ł', 'l').replace('đ', 'd'))
    return re.sub(r'[^a-z0-9]', '', text.encode('ascii', 'ignore').decode().lower())


def _sound(name):
    """A first name by its sound: Russian and Finnish names are spelt in more than one way (Aleksei, Alexei, Alexey)."""
    for a, b in (('ks', 'x'), ('ck', 'k'), ('kh', 'h'), ('ph', 'f'), ('w', 'v'), ('y', 'i'), ('j', 'i')):
        name = name.replace(a, b)
    name = re.sub(r'(.)\1+', r'\1', name)
    return name[1:] if name.startswith('ie') else name


def same_first(a, b):
    """Two normalised first names that can be one man's."""
    if not a or not b:
        return False
    return (a == b or _sound(a) == _sound(b) or (ALIAS.get(a) is not None and ALIAS.get(a) == ALIAS.get(b)) or a.startswith(b) or b.startswith(a)
            or (len(a) > 3 and len(b) > 3 and a[:4] == b[:4]) or (min(len(a), len(b)) <= 2 and a[0] == b[0]))


def swapped(born):
    """A birth date with day and month the other way round, as one source has it for some players."""
    return f'{born[:5]}{born[8:]}-{born[5:7]}'


def one_man(a, b):
    """How well two (first name, surname) of players born on the same day fit one man: 2 when the whole name is the same
    however it is divided, or the surname and one of the given names are (Jozef Viliam and Viliam Kmec); 1 when only the
    surname and the first letter are (Nikke and Niklas Kokko), which two twins can have as well; else 0."""
    (af, al), (bf, bl) = a, b
    if norm(af + al) == norm(bf + bl):
        return 2
    if not norm(al) or norm(al) != norm(bl):
        return 0
    given = [{norm(x) for x in re.split(r'[\s-]+', first) if len(norm(x)) > 2} for first in (af, bf)]
    return 2 if given[0] & given[1] else int(norm(af)[:1] == norm(bf)[:1] != '')


class Matcher:
    """The game's players by name and birth date."""

    def __init__(self, world):
        from . import timeshift         # it imports this module
        self.world = world
        self.by_last, self.by_birth, self.info = {}, {}, {}
        self.twins = set()              # (surname, birth date) of two men on one real list
        self.dated = set()              # prospects the prospects update gave a birth date of the game's calendar
        for w in world.named():
            f, l = norm(world.first(w)), norm(world.last(w))
            birth = players.birth(world, w)
            self.info[w] = (f, l, birth, world.group(w), world.club(w))
            self.by_last.setdefault(l, []).append(w)
            self.by_birth.setdefault(birth, []).append(w)
            if not 1 <= world.club(w) <= 68 and timeshift._update_made(world, w):
                self.dated.add(w)

    def _one_man(self, w, real):
        """Whether a player born the same day is the real one under another spelling. A surname and a first letter are
        enough only when neither the real list nor the game has two of that surname born that day."""
        sure = one_man((self.world.first(w), self.world.last(w)), (real['first'], real['last']))
        key = norm(real['last']), real['birth']
        return sure == 2 or sure == 1 and key not in self.twins and sum(
            self.info[o][1] == key[0] for o in self.by_birth.get(key[1], ())) == 1

    def score(self, w, real, club):
        """How well a game player fits a real one; None when he is another man."""
        f, l, birth, grp, now = self.info[w]
        rf, rl, rb = norm(real['first']), norm(real['last']), real['birth']
        if w not in self.world.rated or (grp == 'G') != (real['position'] == 'G'):
            return None
        exact, full, first = birth == rb, f + l == rf + rl, same_first(f, rf)
        years = abs(int(birth[:4]) - int(rb[:4])) if len(rb) == 10 else 0
        if w in self.dated and full and years <= DATED:
            years = 0
        last = l == rl or (len(l) > 5 and len(rl) > 5 and (l.startswith(rl) or rl.startswith(l)))
        if not ((full and years <= 1) or (exact and first and (last or l[:3] == rl[:3])) or (last and first and years <= 1)
                or (exact and self._one_man(w, real))):
            return None
        real_group = {'D': 'D', 'G': 'G'}.get(real['position'], 'F')
        # being on the club counts: some rosters hold a star twice, and the copy that plays there is the one to keep
        return (8 * exact + 4 * full + 2 * (l == rl) + (grp == real_group) + 6 * (now == club) + (1 <= now <= 68),
                self.world.overall(w), -w)

    def twin(self, p):
        """The game's player with this real player's name and birth date (or day and month swapped, for exactly the same
        name), whoever he was matched to; None: nobody."""
        name = norm(p['first'] + p['last'])
        found = [w for w in self.by_birth.get(p['birth'], ()) if self._one_man(w, p)
                 or self.info[w][1] == norm(p['last']) and same_first(self.info[w][0], norm(p['first']))]
        found += [w for w in self.by_birth.get(swapped(p['birth']), ()) if self.info[w][0] + self.info[w][1] == name]
        return found[0] if found else None

    def add(self, w):
        """A player made meanwhile."""
        world = self.world
        birth = players.birth(world, w)
        self.info[w] = (norm(world.first(w)), norm(world.last(w)), birth, world.group(w), world.club(w))
        self.by_last.setdefault(self.info[w][1], []).append(w)
        self.by_birth.setdefault(birth, []).append(w)

    def mark_twins(self, rows):
        """Remember every surname and birth date two different given names of one real list share (NHL and AHL together)."""
        first = {}
        for real in rows:
            if not isinstance(real, dict):
                continue
            key, name = (norm(real.get('last', '')), real.get('birth', '')), norm(real.get('first', ''))
            if not key[0] or not name:
                continue
            if not same_first(first.setdefault(key, name), name):
                self.twins.add(key)

    def all(self, wanted, taken=()):
        """{index in `wanted`: player id}; `wanted` = [(real player, team number)]. Each player is given out once, to the
        best fit, and nobody in `taken`."""
        pairs = []
        self.mark_twins([real for real, _club in wanted])
        for i, (real, club) in enumerate(wanted):
            cands = set(self.by_last.get(norm(real['last']), ())) | set(self.by_birth.get(real['birth'], ()))
            for w in cands:
                s = self.score(w, real, club)
                if s is not None:
                    pairs.append((s, -i, w))
        out, used = {}, set(taken)
        for _s, i, w in sorted(pairs, reverse=True):
            if -i not in out and w not in used:
                out[-i] = w
                used.add(w)
        return out


class Run:
    def __init__(self, world, data, options, clubs, hand, skip=(), take=(), bases=None, today=None):
        self.world, self.data, self.on, self.clubs = world, data, {**DEFAULTS, **options}, list(clubs)
        self.hand, self.skip, self.take = hand, set(skip), set(take)
        self.bases = bases            # {str(player id): [rating before the first refresh, what it wrote]}
        self.today = today or players.today()   # the day ages count from (a saved update file's date when opened)
        self.changes, self.conflicts, self.notes, self.failed = [], [], [], []
        self.touched = set()            # teams that lost or won a player
        self.unhand = {'club': set(), 'number': set(), 'letter': set(), 'lines': set()}
        self.new = set()                # ids of players made here
        self.stays = set()              # ids of players whose offered move was declined
        self.held = set()               # free agents offered to a club that did not take them: nobody else gets them
        self.blocked = []                # moves into a full club: (player id, team number, change key, why)
        self.missing, self.farm_missing = [], []    # real players not in the game yet
        self.hurt = {}                  # club number -> ids out hurt
        self.warnings = []              # (what was left out, [names]): never a reason to stop
        self.ratings = []               # raw-stat rows the ratings model looked at
        self.rating_counts = {}         # plan_estimated scope counts: change/same/skipped/unmatched/outside/total/nhl_ahl
        self.ahl_team_numbers = set()   # game AHL clubs that a real AHL list was read for

    # --- bookkeeping
    def _go(self, switch, kind, w, team, text, key=None, reason='', by_hand=None, name=None, position=None):
        """Record a change and say whether to make it. `by_hand`: what the user did that it would undo, or ''."""
        key = key or f'{kind}:{w}'
        change = {'key': key, 'switch': switch, 'kind': kind, 'id': w, 'name': name or self.world.name(w),
                  'position': position if position is not None else self.world.position(w), 'team': CODES.get(team, ''),
                  'text': text, 'reason': reason}
        if by_hand:
            self.conflicts.append({**change, 'reason': by_hand})
            if key not in self.take:
                return False
        else:
            self.changes.append(change)
        return key not in self.skip

    def _fail(self, w, e, name=None, key=None):
        """Note what could not be made. It is not a change: the roster would refuse it the next time too."""
        self.failed.append(f'{name or self.world.name(w)}: {e}')
        for found in (self.changes, self.conflicts):
            found[:] = [c for c in found if c['key'] != key]

    def _where(self, number):
        return self.world.where(number)

    def _room(self, number):
        """Make room on a full club: its weakest player who is on no real list goes to the free agents."""
        world = self.world
        if len(world.teams.get(number, ())) < ROW_LIMIT:
            return
        spare = [w for w in world.members(number) if w not in self.place and w not in self.farm and w not in self.new
                 and w not in self.hand['club'] and (number > 32 or CODES[number] in self.data['lines'])]
        for w in sorted(spare, key=lambda w: (world.overall(w), w)):
            if self._go('releases' if number <= 32 else 'ahl', 'release', w, number,
                        f'{self._where(number)} -> Free agents', reason='To make room on a full club'):
                world.leave(w)
                return
        raise EditError(f'{self._where(number)} is full')

    def _send(self, w, number, key):
        """Move him, or keep the move for later when the club is full: others may still be leaving it."""
        try:
            self._move(w, number)
        except EditError as e:
            self.blocked.append((w, number, key, e))

    def _unblock(self, last=False):
        while True:
            waiting, self.blocked = self.blocked, []
            for w, number, key, _why in waiting:
                self._send(w, number, key)
            if len(self.blocked) == len(waiting):
                break
        if last:
            for w, _number, key, why in self.blocked:
                self._fail(w, why, key=key)
            self.blocked = []

    def _move(self, w, number):
        old = self.world.club(w)
        if number:
            self._room(number)
        self.world.leave(w)
        if number:
            self.world.join(w, number)
        self.touched |= {old, number}
        self.unhand['club'].add(w)

    # --- the steps
    def run(self):
        world, real = self.world, self.data['nhl']
        mine = {NUMBERS[c] for c in self.clubs} | (set(range(37, 69)) if self.on['ahl'] else set())
        for w, number in world.drop_strays(mine) if self.on['moves'] or self.on['releases'] else ():
            self.notes.append(f'{world.name(w)} also held a roster row on {self._where(number)}; it is gone.')
            self.touched.add(number)
        self.before = {c: set(world.members(NUMBERS[c])) for c in CLUBS}
        wanted = [(p, NUMBERS[c]) for c in CLUBS for p in real[c]]
        self.ahl_team_numbers = set()
        ahl = self._ahl_players()
        self.matcher = matcher = Matcher(world)
        matcher.mark_twins([p for p, _n in wanted] + [p for p, _n in ahl])
        # the NHL's lists first: a player called up today can be on his AHL club's list too, and is the NHL club's
        found = matcher.all(wanted)
        here = {(norm(p['first'] + p['last']), p['birth']) for p, _n in wanted}
        ahl = [(p, n) for p, n in ahl if (norm(p['first'] + p['last']), p['birth']) not in here]
        found.update({len(wanted) + i: w for i, w in matcher.all(ahl, found.values()).items()})
        self.place = {}                 # player id -> (real player, team number) on an NHL club
        self.farm = {}                  # the same for the AHL's lists
        missing, farm_missing = [], []
        for i, (p, number) in enumerate(wanted + ahl):
            w = found.get(i)
            if i < len(wanted):
                if w is None:
                    missing.append((p, number))
                else:
                    self.place[w] = (p, number)
            elif w is None:
                farm_missing.append((p, number))
            else:
                self.farm[w] = (p, number)
        self._leave_alone(missing, farm_missing)
        self.missing, self.farm_missing = missing, farm_missing
        self._real_dates()
        self._hurt()
        numbers = {NUMBERS[c] for c in self.clubs}
        if self.on['moves']:
            self._moves(numbers)
            self._unblock()
        if self.on['create']:
            self._create(missing, numbers)
        if self.on['releases']:
            self._releases(numbers)
        if self.on['ahl']:
            self._farm_moves(numbers)
            if self.on['ahl_create']:
                self._farm_create(farm_missing)
            self._unblock()
            self._farm_releases()
        self._unblock(last=True)
        # every club the update looks after, so a fill-in or a number left unticked is offered again
        covered = (numbers if self.on['moves'] else set()) | (self.ahl_team_numbers if self.on['ahl'] else set())
        for number in sorted((self.touched | covered) - {0}):
            self._man(number)
        self._settle(numbers | (self.ahl_team_numbers if self.on['ahl'] and self.on['numbers'] else set()))
        if self.on['contracts']:
            self._contracts()
        if self.on['ratings']:
            self._ratings()
        if self.on['letters']:
            self._letters()
        self._lines(numbers)
        return self

    def _leave_alone(self, missing, farm_missing):
        """Players nobody can match for want of a birth date, on the lists or in the roster: they stay where they are,
        none is made a second time, and they are named."""
        world = self.world
        left = self.data.get('left_out') or []
        listed = {norm(first + last) for _club, first, last in left}
        if left:
            self.warnings.append(('NHL.com or theahl.com gives no birth date for these, so they were left as they are',
                                  [f'{first} {last} ({club})' for club, first, last in left]))
        undated = {w for w in world.named() if not players.known_birth(players.birth(world, w))}
        by_name = {norm(world.name(w)) for w in undated}
        twice = []
        for rows in (missing, farm_missing):
            twice += [f"{p['first']} {p['last']}" for p, _n in rows if norm(p['first'] + p['last']) in by_name]
            rows[:] = [(p, n) for p, n in rows if norm(p['first'] + p['last']) not in by_name]
        kept = []
        for w, number in sorted((w, n) for n in (*range(1, 33), *range(37, 69)) for w in world.members(n)):
            if w in self.place or w in self.farm:
                continue
            if w in undated or norm(world.name(w)) in listed:      # as with the hurt: the club's, whatever the list says
                (self.place if number <= 32 else self.farm)[w] = (None, number)
                if w in undated:
                    kept.append(world.name(w))
        if kept:
            self.warnings.append(('These have no birth date in the roster, so their club was not changed', kept))
        if twice:
            self.warnings.append(('Not added: the roster has a player of the same name with no birth date', twice))

    def _real_dates(self):
        """A prospect who has signed: the prospects update gave him the birth date his draft class needs, and he gets
        his real one back with his years, so that he has his real age and is not made a second time."""
        world = self.world
        for w, (p, number) in sorted({**self.farm, **self.place}.items()):
            old = players.birth(world, w)
            if w not in self.matcher.dated or p is None or old == p['birth']:
                continue
            if not self._go('moves' if number <= 32 else 'ahl', 'birth', w, number, f"Birth date {old} -> {p['birth']}",
                            reason='He is no longer a draft prospect'):
                continue
            try:
                year, by = int(p['birth'][:4]), int(p['birth'][:4]) - int(old[:4])
                players.set_birth(world, w, p['birth'])
            except (EditError, ValueError) as e:
                self._fail(w, e, key=f'birth:{w}')
                continue
            if world.bio(w, 'vgWu'):
                for tag in ('YKzW', 'oENT', 'GKKz'):
                    world.set_bio(w, tag, max(0, min(255, world.bio(w, tag) + by)))
            else:
                world.set_bio(w, 'YKzW', 255)
                world.set_bio(w, 'oENT', year - 1881)
                world.set_bio(w, 'GKKz', year - 1900 + (27 if int(p['birth'][5:7]) <= 6 else 28))

    def _ahl_players(self):
        names = {norm(self.world.team_name(n)): n for n in range(37, 69)}
        out = []
        for club, rows in self.data['ahl'].items():
            town = next((g for a, g in AHL_NAMES.items() if club.startswith(a)), None)
            n = names.get(norm(town)) if town else max(
                ((len(name), n) for name, n in names.items() if norm(club).startswith(name)), default=(0, None))[1]
            if n is None:
                self.notes.append(f'The game has no AHL club for {club}.')
                continue
            out += [(p, n) for p in rows]
            self.ahl_team_numbers.add(n)
        return out

    def _page_ids(self, code):
        """{index of a Daily Faceoff player: player id} for a club's page: its own players first, then anybody."""
        page = self.data['lines'].get(code)
        if not page:
            return {}
        number, world = NUMBERS[code], self.world
        if not hasattr(self, '_names'):
            self._names = {}
            for w in world.named():
                if w in world.rated:
                    self._names.setdefault(norm(world.last(w)), []).append(w)
        out = {}
        for i, p in enumerate(page['players']):
            words = p['name'].split()
            cands = []
            for k in range(1, len(words)):
                f, l = norm(' '.join(words[:k])), norm(' '.join(words[k:]))
                cands += [w for w in self._names.get(l, ()) if same_first(norm(world.first(w)), f)]
            goalie = p['unit'] == 'g'
            cands = [w for w in cands if not p['unit'] or p['unit'] == 'ir' or (world.group(w) == 'G') == goalie]
            side = {'f': 'F', 'd': 'D'}.get(p['unit'][:1])      # Vancouver has two Elias Petterssons
            if cands:
                out[i] = max(cands, key=lambda w: (world.club(w) == number, self.place.get(w, (0, 0))[1] == number,
                                                   side in (None, world.group(w)), world.overall(w), -w))
        return out

    def _hurt(self):
        """Players Daily Faceoff lists with a club though NHL.com's roster leaves them out: they are the club's."""
        listed = {norm(p['first'] + p['last']) for rows in self.data['nhl'].values() for p in rows}
        for code in self.clubs:
            number, page = NUMBERS[code], self.data['lines'].get(code)
            for i, w in self._page_ids(code).items():
                p = page['players'][i]
                if p['hurt'] in OUT or (p['unit'] == 'ir' and p['hurt'] != 'dtd'):
                    self.hurt.setdefault(number, set()).add(w)
                if w not in self.place and self.world.club(w) == number and norm(p['name']) not in listed:
                    self.place[w] = (None, number)

    def _release_plan(self, world, cands, base):
        """Which of `cands` may leave while the club keeps NEED per position: those beyond what `base` (the
        players who stay anyway) and the minimum need. The weakest go first."""
        by = {g: [] for g in NEED}
        for w in cands:
            by[world.group(w)].append(w)
        out = set()
        for g, ws in by.items():
            keep = max(0, NEED[g] - base.get(g, 0))
            extra = max(0, len(ws) - keep)
            ws.sort(key=lambda w: (world.overall(w) if w in world.rated else 0, -w))
            out.update(ws[:extra])
        return out

    def _departures(self, number, cands, listed=()):
        """Which of `cands`, the players of a club who are on no list for it, the update takes off it: those in `listed`
        are somewhere else for certain, the others only beyond what the club needs to dress. What was done by hand is
        offered as a conflict and keeps its place. An unticked row sends nobody else in its stead: a player whose move
        away was declined does not count towards what the club needs."""
        world, hand = self.world, self.hand['club']
        base = {g: 0 for g in NEED}
        for w in world.members(number):
            if w in hand or (w not in cands and w not in self.stays):
                base[world.group(w)] += 1
        plan = self._release_plan(world, [w for w in cands if w not in hand and w not in listed], base)
        return [w for w in cands if w in hand or w in listed or w in plan]

    def _releases(self, numbers):
        world = self.world
        for number in sorted(numbers):
            cands = [w for w in world.members(number) if w not in self.place]
            for w in self._departures(number, cands, self.farm):
                farm = self.farm.get(w, (None, 0))[1]
                by_hand = 'You put him on this club.' if w in self.hand['club'] else ''
                if not by_hand and not farm and CODES[number] not in self.data['lines']:
                    by_hand = 'Held back: Daily Faceoff could not be read, so he may only be hurt.'
                if not self._go('releases', 'release', w, number, f'{self._where(number)} -> {self._where(farm)}',
                                reason="On no NHL club's list today", by_hand=by_hand):
                    continue
                self._send(w, farm, f'release:{w}')

    def _moves(self, numbers):
        world = self.world
        todo = [(w, n) for w, (p, n) in self.place.items() if world.club(w) != n
                and (n in numbers or world.club(w) in numbers)]
        todo.sort(key=lambda t: (t[1], -world.overall(t[0]), t[0]))
        for w, n in todo:
            by_hand = 'You moved him.' if w in self.hand['club'] else ''
            if self._go('moves', 'move', w, n, f'{self._where(world.club(w))} -> {self._where(n)}', by_hand=by_hand):
                self._send(w, n, f'move:{w}')
            else:
                self.stays.add(w)

    # --- new players
    def _estimator(self):
        """overall(real player) from the players of this season who are in the game: the middle overall of the ones
        with the most similar season in the same kind of position."""
        world, stats, known = self.world, self.data['stats'], {'F': [], 'D': [], 'G': []}
        for w, (p, _n) in self.place.items():
            if p is None or w in self.new:
                continue
            row = stats.get(str(p['nhl']))
            known[world.group(w)].append((row, world.overall(w)))

        def near(a, b, goalie):
            if goalie:
                return abs(a[2] - b[2]) / 8 + abs(a[1] - b[1]) / 0.02
            return abs(a[2] - b[2]) / 2 + abs(a[1] - b[1]) / 0.2

        def guess(p):
            g = {'D': 'D', 'G': 'G'}.get(p['position'], 'F')
            rows = known[g]
            mine = stats.get(str(p.get('nhl')))
            if mine and mine[0] >= 5:
                close = sorted((r for r in rows if r[0] and r[0][0] >= 5), key=lambda r: near(r[0], mine, g == 'G'))[:15]
                if len(close) >= 5:
                    return max(60, min(CAP, round(median(o for _r, o in close))))
            levels = sorted(o for _r, o in rows) or [70]
            return max(60, min(80, levels[len(levels) // 8]))      # hardly played: like the club's last men
        return guess

    def _make(self, p, number, overall, switch, key):
        position = players.position_of(p)
        name = f"{p['first']} {p['last']}"
        twin = self.matcher.twin(p)
        if twin is not None:
            self.notes.append(f'{name} is not made: {self.world.name(twin)}, born the same day, is in the game already '
                              f'({self._where(self.world.club(twin))}).')
            return
        if not self._go(switch, 'create', None, number, f'New: {position}, overall {overall} (estimated) on '
                        f'{self._where(number)}', key=key, name=name, position=position):
            return
        try:
            self._room(number)
            w = players.create(self.world, {
                'first': p['first'], 'last': p['last'], 'position': position, 'birth': p['birth'], 'overall': overall,
                'hand': 'R' if p['hand'] == 'R' else 'L', 'height': p['height'], 'weight': p['weight'],
                'country': p['country'], 'birthplace': p['birthplace']})
            if p['number'] and 1 <= p['number'] <= 99:
                self.world.set_bio(w, 'sVRt', p['number'])
            self.world.join(w, number)
            self.touched.add(number)
            self.new.add(w)
            self.matcher.add(w)
            if hasattr(self, '_names'):
                self._names.setdefault(norm(p['last']), []).append(w)
            (self.farm if number > 32 else self.place)[w] = (p, number)
        except (EditError, ValueError, KeyError, TypeError) as e:
            self._fail(None, e, name, key)

    def _create(self, missing, numbers):
        guess = self._estimator()
        for p, number in missing:
            if number in numbers:
                self._make(p, number, guess(p), 'create', f"create:{p['nhl']}")

    def _farm_moves(self, numbers):
        world = self.world
        for w, (p, n) in sorted(self.farm.items(), key=lambda t: (t[1][1], t[0])):
            now = world.club(w)
            # leaving an NHL club that is being updated is a departure, decided above
            if now == n or w in self.new or w in self.place or \
                    (1 <= now <= 32 and (not self.on['releases'] or now in numbers)):
                continue
            by_hand = 'You moved him.' if w in self.hand['club'] else ''
            if self._go('ahl', 'move', w, n, f'{self._where(now)} -> {self._where(n)}', by_hand=by_hand):
                self._send(w, n, f'move:{w}')
            else:
                self.stays.add(w)

    def _farm_releases(self):
        """AHL players on no AHL list (and on no NHL list here) leave the AHL club for free agents, except those
        the club still needs to dress its minimum at their position.

        Only when most AHL clubs were listed: a failed or partial feed must never empty the AHL rosters."""
        if len(self.ahl_team_numbers) < 16:
            return
        world = self.world
        for number in sorted(self.ahl_team_numbers):
            members = list(world.members(number))
            cands = [w for w in members if w not in self.farm and w not in self.place and w not in self.new]
            if not cands:
                continue
            for w in self._departures(number, cands):
                by_hand = 'You put him on this club.' if w in self.hand['club'] else ''
                if self._go('ahl', 'release', w, number, f'{self._where(number)} -> Free agents',
                            reason='On no AHL list today', by_hand=by_hand):
                    try:
                        self._move(w, 0)
                    except EditError as e:
                        self._fail(w, e, key=f'release:{w}')

    def _farm_create(self, missing):
        rows = {}
        for w, (_p, n) in self.farm.items():
            rows.setdefault(self.world.group(w), []).append(self.world.overall(w))
        usual = {g: round(median(v)) for g, v in rows.items()}
        for p, number in missing:
            if len(p['birth']) != 10 or not p['last']:
                self.notes.append(f"{p['first']} {p['last']}: the AHL's list has no birth date, so he is not made.")
                continue
            g = {'D': 'D', 'G': 'G'}.get(p['position'], 'F')
            young = int(p['birth'][:4]) >= self.today.year - 21
            self._make(p, number, usual.get(g, 66) - 3 * young, 'ahl_create',
                       f"create:{norm(p['first'] + p['last'])}:{p['birth']}")

    def _man(self, number):
        """A club that gave players away still has to dress 12 forwards, 6 defencemen and 2 goalies: free agents of about
        its level fill up."""
        world = self.world
        if not world.league(number).roster_rules:
            return
        mine = list(world.members(number))
        level = median(world.overall(w) for w in mine) if mine else 60
        for g, need in NEED.items():
            short = need - sum(world.group(w) == g for w in mine)
            if short <= 0:
                continue
            if not hasattr(self, '_spare'):
                self._spare = [w for w in world.named() if world.club(w) == 0 and w in world.rated
                               and w not in self.hand['club'] and players.age(players.birth(world, w), self.today) <= 36]
            pool = [w for w in self._spare if world.group(w) == g and world.club(w) == 0 and w not in self.place
                    and w not in self.farm and w not in self.held]
            junior = world.league(number).key in ('ohl', 'qmjhl', 'whl')
            pool.sort(key=lambda w: (junior and players.age(players.birth(world, w), self.today) > 21, abs(world.overall(w) - level), w))
            for w in pool[:short]:
                if self._go('moves', 'move', w, number, f'Free agents -> {self._where(number)}', key=f'fill:{w}',
                            reason='The club was short of players'):
                    try:
                        self._move(w, number)
                    except EditError as e:
                        self._fail(w, e, key=f'fill:{w}')
                else:
                    self.held.add(w)

    # --- numbers and letters
    def _settle(self, numbers):
        """Real numbers, and no number twice on a club that got somebody."""
        world = self.world
        for number in sorted(numbers | {n for n in self.touched if n}):
            if number > 68 or number in range(33, 37):
                continue
            here = list(world.members(number))
            lists = self.place if number <= 32 else self.farm
            want = {}
            for w in here:
                p, n = lists.get(w, (None, 0))
                if p and n == number and p['number'] and 1 <= p['number'] <= 99 and (self.on['numbers'] or w in self.new):
                    want.setdefault(p['number'], w)
            final = {}
            for w in here:                          # a number the user gave stays his, unless the user says otherwise
                n = world.bio(w, 'sVRt')
                owner = want.get(n)
                if w not in self.hand['number'] or owner in (None, w) or w in want.values():
                    continue
                free = next(x for x in SPARE if x not in want and x not in {world.bio(o, 'sVRt') for o in here})
                if self._go('numbers', 'number', w, number, f'#{n} -> #{free}',
                            by_hand=f'You gave him his number; {world.name(owner)} wears it now.'):
                    final[w] = free
                    self.unhand['number'].add(w)
                else:
                    del want[n]
            for n, w in want.items():
                old = world.bio(w, 'sVRt')
                if old == n or w in self.new:
                    final[w] = n
                elif self._go('numbers', 'number', w, number, f'#{old} -> #{n}',
                              by_hand='You gave him his number.' if w in self.hand['number'] else ''):
                    final[w] = n
                    self.unhand['number'].add(w)
            taken = set(final.values())
            # the others keep theirs, those who were here first
            rest = sorted((w for w in here if w not in final), key=lambda w: (w not in self.hand['number'], w not in self.before.get(CODES.get(number), ())))
            for w in rest:
                n = world.bio(w, 'sVRt')
                if n in taken or not 1 <= n <= 99:
                    if not self.on['numbers'] and number not in self.touched:
                        continue
                    free = next(x for x in SPARE if x not in taken
                                and x not in {world.bio(o, 'sVRt') for o in rest})
                    if self._go('numbers', 'number', w, number, f'#{n} -> #{free}', reason='His number is taken'):
                        final[w] = n = free
                taken.add(n)
            for w, n in final.items():
                if world.bio(w, 'sVRt') != n or world.club_row(w)['sVRt'] != n:
                    world.set_number(w, n)

    def _contracts(self):
        world, mine = self.world, {NUMBERS[c] for c in self.clubs}
        for w in sorted(world.at):
            try:
                if not contracts.needs(world, w, today=self.today):
                    continue
                club = world.club(w) if world.club(w) <= 32 else world.bio(w, 'dbBW')     # in the AHL: whose he is
                if club not in mine:
                    continue
                values, text = contracts.estimate(players.birth(world, w), today=self.today)
                if self._go('contracts', 'contract', w, club, text):
                    contracts.write(world, w, values)
            except (EditError, ValueError, KeyError, TypeError) as e:
                self._fail(w, e, key=f'contract:{w}')

    def _letters(self):
        world = self.world
        for code in self.clubs:
            report, number = self.data['letters'].get(code), NUMBERS[code]
            if not report:
                continue
            members = world.members(number)
            names = {}                              # both clubs of the game are in the report; two men can share a name
            for w in members:
                p = self.place.get(w, (None, 0))[0]
                for name in {norm(world.name(w)), norm(p['first'] + p['last']) if p else ''}:
                    names.setdefault(name, []).append((p['number'] if p else None, w))
            want = {}
            for n, name, letter in report:
                who = names.get(norm(name), ())
                if who:
                    want[next((w for number, w in who if number == n), who[0][1])] = letter
            if not want:
                continue
            if 'C' not in want.values():
                for w, row in members.items():      # the captain missed the game
                    if row['mCcl'] == 1 and w not in want:
                        want[w] = 'C'
            want = dict(sorted(want.items(), key=lambda t: t[1] != 'C')[:3])
            for w, row in members.items():
                old, new = {0: '', 1: 'C', 2: 'A'}.get(row['mCcl'], ''), want.get(w, '')
                if old != new and self._go('letters', 'letter', w, number, f'{old or "no letter"} -> {new or "no letter"}',
                                           by_hand='You gave him his letter.' if w in self.hand['letter'] else ''):
                    row['mCcl'] = {'': 0, 'C': 1, 'A': 2}[new]
                    self.unhand['letter'].add(w)

    # --- lines
    def _page_lines(self, code):
        """A club's page as lines: {unit key: [ids]}, None where nobody was found."""
        page, number, world = self.data['lines'][code], NUMBERS[code], self.world
        members, hurt = world.members(number), self.hurt.get(number, set())
        who = {i: w for i, w in self._page_ids(code).items() if w in members and w not in hurt}
        units = {k: [None] * len(lineups.BY_KEY[k].slots) for k in (*lineups.BASE, 'PP1', 'PP2', 'PK1', 'PK2')}
        spots = {**{(f'f{n}', s): ('F', 3 * n - 3 + i) for n in range(1, 5) for i, s in enumerate(('lw', 'c', 'rw'))},
                 **{(f'd{n}', s): ('D', 2 * n - 2 + i) for n in range(1, 4) for i, s in enumerate(('ld', 'rd'))},
                 ('g', 'g1'): ('G', 0), ('g', 'g2'): ('G', 1)}
        pools = {}
        for i, p in enumerate(page['players']):
            w, at = who.get(i), spots.get((p['unit'], p['spot']))
            if w is None:
                continue
            if at:
                units[at[0]][at[1]] = w
            elif p['unit'].upper() in units and w not in pools.get(p['unit'].upper(), ()):
                pools.setdefault(p['unit'].upper(), []).append(w)
        for key, pool in pools.items():             # the site does not say who plays where in these
            slots = [want for _l, want in lineups.BY_KEY[key].slots]
            for i in sorted(range(len(slots)), key=lambda i: slots[i] not in ('LD', 'RD')):
                fits = [w for w in pool if world.group(w) == group(slots[i])] or \
                    (pool if len(pool) >= sum(x is None for x in units[key]) else [])
                if fits:
                    w = min(fits, key=lambda w: (world.position(w) != slots[i], pool.index(w)))
                    units[key][i] = w
                    pool.remove(w)
        return units

    def _lines(self, numbers):
        world = self.world
        for code in self.clubs if self.on['lines'] else ():
            try:
                self._club_lines(world, code)
            except (EditError, ValueError, KeyError, TypeError, IndexError) as e:
                self._fail(None, e, f'{self._where(NUMBERS[code])} lines', f'lines:{code}')
        for number in sorted(self.touched - {0}):   # whoever lost or won somebody still needs 20 men on the lines
            try:
                lineups.refill(world, number, self.hurt.get(number, ()))
            except (EditError, ValueError, KeyError, TypeError, IndexError) as e:
                self._fail(None, e, f'{self._where(number)} lines')

    def _club_lines(self, world, code):
        number = NUMBERS[code]
        old, bad = lineups.read(world, number)
        hurt = self.hurt.get(number, ())
        page = self.data['lines'].get(code)
        if page:
            units = {**old, **self._page_lines(code)}       # the units the site does not list stay, or are dealt
        else:
            units = old if number not in self.touched else {}
        done = lineups.Dealer(world, number, hurt).complete(units, lineups.heirs_of(old, units) if units else None)
        spots = sum(a != b for k in done for a, b in zip(old[k], done[k])) + len(bad)
        if not spots:
            return
        where = f"as of {page['updated']}" if page else 'dealt: Daily Faceoff has nothing usable'
        if self._go('lines', 'lines', None, number, f'{spots} spots change ({where})', key=f'lines:{code}',
                    name=self._where(number), position='',
                    by_hand='You set the lines of this club.' if number in self.hand['lines'] else ''):
            lineups.write(world, number, done)
            self.unhand['lines'].add(number)
            self.touched.discard(number)

    def _ratings(self):
        """Raw-stat ratings model (centre_ice.plan_estimated). Every NHL and AHL player in the open roster is
        planned; changed players have their card attributes written and the proven overall written straight to hFLF
        as one tickable change. Players outside the model scope were counted separately and not touched; any player
        whose raw data is missing or too thin keeps his prior/start rating with a low-confidence reason."""
        world = self.world
        from . import centre_ice
        try:
            plan = centre_ice.plan_estimated(world, self.place, self.data, bases=self.bases, today=self.today)
        except (KeyError, TypeError, ValueError, AttributeError) as e:  # a roster this does not read: fail closed
            self.notes.append(f'Ratings model skipped: {e}. Nothing in it was changed.')
            return
        self.ratings = plan['rows']
        self.rating_counts = dict(plan.get('counts') or {})
        for note in plan.get('notes') or ():
            if note not in self.notes:
                self.notes.append(note)
        for res in plan['rows']:
            if res.get('status') != 'change' or res.get('id') is None:
                continue
            w = res['id']
            if w not in world.rated:
                continue
            attrs = {a['key']: a['new'] for a in res.get('attrs') or []}
            said = ', '.join(f"{a['label']} {a['old']} -> {a['new']}" for a in res.get('attrs') or [])
            text = f"Overall {res['overall']} -> {res['new_overall']}" + (f" ({said})" if said else '')
            if not self._go('ratings', 'rating', w, world.club(w), text, key=f'rating:{w}'):
                continue
            try:
                if attrs:
                    players.set_attributes(world, w, attrs)
                world.set_rating(w, 'hFLF', res['new_overall'])
            except EditError as e:
                self._fail(w, e, key=f'rating:{w}')

    # --- what it came to
    def sorted_changes(self):
        order = {key: i for i, (key, *_rest) in enumerate(SWITCHES)}
        return sorted(self.changes, key=lambda c: (order[c['switch']], c['kind'], c['team'] or '~', c['name']))

    def teams(self):
        """How each club compares with its real roster, before and after."""
        out = []
        real_of = {}
        for w, (p, n) in self.place.items():
            if p is not None:
                real_of.setdefault(n, set()).add(w)
        for code in self.clubs:
            n = NUMBERS[code]
            mine = real_of.get(n, set())
            out.append({'code': code, 'name': self._where(n), 'game': len(self.before[code]),
                        'real': len(self.data['nhl'][code]), 'matching': len(mine & self.before[code]),
                        'after': len(mine & set(self.world.members(n)))})
        return out
