"""An open roster: everything the app does to one goes through here. Docs: docs/CORE24.md.

Every edit runs against a World and is one undo step. A step keeps the 4 KB pages of the database it changed, as they
were and as they became, so undo puts back the exact bytes whatever the edit did. A refused edit leaves no trace.
"""
import collections
import csv
import hashlib
import io
import json
import os
import time

from . import codec, lineups, players, slots, sources, strategy, timeshift, update
from .errors import EditError, SaveError, SlotError, SyncError
from .vendor.rostertool import eaattr, leagues
from .world import CODES, NUMBERS, ROW_LIMIT, ROWS, World

PAGE = 4096
FREE_AGENTS = 0


def _hand():
    return {'club': set(), 'number': set(), 'letter': set(), 'lines': set()}


class Step:
    def __init__(self, id_, kind, message, changes, ids, pages, hand=None, unhand=None):
        self.id, self.kind, self.message, self.changes, self.players = id_, kind, message, changes, ids
        self.pages, self.hand, self.unhand = pages, hand or _hand(), unhand or _hand()
        self.when = time.time()


class Roster:
    def __init__(self, save, savedata=None):
        self._save = save
        self.folder = save.folder
        self.slot = save.roster.name
        self.savedata = savedata or os.path.dirname(os.path.abspath(save.folder))
        self.name = save.display_name
        self._db = bytearray(save.db)
        self._opened = save.db
        self._saved = save.db                       # the database as it is on the disk (its CRCs aside)
        self._seal = save.seal
        self._world = World(self._db)
        self._steps, self._undone, self._next = [], [], 1
        self._bases = None                          # the app's per-player rating bases for the rating refresh
        self._saved_steps = []                      # the steps that lead to what is on the disk
        self._clubs = {n for n, rows in self._world.teams.items() if rows and self._world.league(n).roster_rules}
        self._start = None                          # problems that were in the file when it was opened
        self._kept_hand = self._read_hand()
        self._update = None                         # (data, options, clubs) of the last preview
        self._update_today = None                   # the date that preview counts ages from (None: today)

    # --- state
    @property
    def label(self):
        return codec.label(self.slot)

    @property
    def dirty(self):
        return self._db != self._saved

    @property
    def can_undo(self):
        return bool(self._steps)

    @property
    def can_redo(self):
        return bool(self._undone)

    def info(self):
        return {'slot': self.slot, 'label': self.label, 'name': self.name, 'folder': self.folder, 'dirty': self.dirty,
                'can_undo': self.can_undo, 'can_redo': self.can_redo, 'edits': len(self._steps),
                'players': len(self._world.at)}

    def set_utah_display(self, on=True):
        """Show team 23 as Utah Mammoth (name Utah, full name Utah Mammoth, short UTA, Utah colours) in the app's
        names and lookups. Display only: the roster database and its packed team names are never changed."""
        self._world.utah_display = bool(on)

    def _team(self, team):
        """A team argument as its number."""
        if isinstance(team, str):
            code = team.strip().upper()
            if code in NUMBERS:
                return NUMBERS[code]
            if not code.isdigit():
                raise EditError(f'There is no team {team}.')
            team = int(code)
        if isinstance(team, bool) or not isinstance(team, int) or not 0 <= team <= 997:
            raise EditError(f'There is no team {team}.')
        return team

    def _who(self, w):
        if isinstance(w, bool) or not isinstance(w, int) or w not in self._world.at:
            raise EditError(f'There is no player {w} in this roster.')
        return w

    # --- reading
    def leagues(self):
        return [{'key': k, 'name': lg.name, 'teams': sum(1 for n in self._numbers(k)), 'playable': lg.playable,
                 'lines_editable': bool(lg.playable and (lg.roster_rules or lg.lines_from_rows)),
                 'note': '' if lg.playable else 'The game does not use the rosters of these teams.'}
                for k, lg in leagues.LEAGUES.items() if k != 'unknown']

    def _numbers(self, key):
        lg = leagues.LEAGUES.get(key)
        if lg is None or key == 'unknown':
            raise EditError(f'There is no league {key}.')
        world = self._world
        return [n for a, b in lg.team_numbers for n in range(a, b + 1)
                if world.teams.get(n) or n in self._clubs]

    def _team_info(self, number, counts=None):
        world = self._world
        if number == FREE_AGENTS:
            return {'number': 0, 'code': '', 'name': 'Free agents', 'full_name': 'Free agents', 'short': 'FA',
                    'colours': None, 'league': '', 'players': len(self._free()),
                    'rostered': 0, 'dressed_skaters': 0, 'dressed_goalies': 0, 'lines_editable': False, 'problems': []}
        members = world.members(number)
        dressed = [w for w, row in members.items() if row[lineups.DRESSED]]
        goalies = sum(world.position(w) == 'G' for w in dressed)
        lg = world.league(number)
        if lg.lines_from_rows:
            n = len(members)
        elif counts is not None:
            n = counts.get(number, 0)
        else:
            n = sum(1 for w in world.at if world.club(w) == number)
        full, short, colours = world.look(number)
        return {'number': number, 'code': CODES.get(number, ''), 'name': world.team_name(number),
                'full_name': full or world.team_name(number), 'short': short or str(number), 'colours': colours, 'league': lg.key,
                'players': n, 'rostered': len(members), 'dressed_skaters': len(dressed) - goalies,
                'dressed_goalies': goalies, 'lines_editable': lineups.editable(world, number),
                'problems': self._team_problems(number)}

    def _team_problems(self, number):
        world, out = self._world, lineups.problems(self._world, number)
        empty = sum(1 for row in world.teams.get(number, ()) if world.player_of(row) is None)
        if empty and world.league(number).playable:
            out.append(f'{empty} roster rows hold no player.')
        return out

    def teams(self, league='nhl'):
        numbers = self._numbers(league)
        counts = None
        if any(not self._world.league(n).lines_from_rows for n in numbers if n != FREE_AGENTS):
            counts = collections.Counter(self._world.club(w) for w in self._world.at)
        return [self._team_info(n, counts) for n in numbers]

    def _free(self):
        world = self._world
        return [w for w in world.named() if world.club(w) == 0]

    def team(self, team):
        number, world = self._team(team), self._world
        if number == FREE_AGENTS:
            rows = [players.row(world, w) for w in self._free()]
        else:
            members = world.members(number)
            rows = [players.row(world, w, row) for w, row in members.items()]
            if not world.league(number).lines_from_rows:
                rows += [players.row(world, w) for w in world.at if world.club(w) == number and w not in members]
        rows.sort(key=lambda p: ('FDG'.index(p['group']), -(p['overall'] or 0), p['last'], p['id']))
        return {'team': self._team_info(number), 'players': rows}

    def search(self, text='', team=None, league=None, position=None, free_agents=False, limit=200):
        world = self._world
        want = update.norm(text or '')
        number = None if team in (None, '') else self._team(team)
        found = []
        for w in world.named():
            club = world.club(w)
            if (free_agents and club != 0) or (number is not None and club != number):
                continue
            if league and world.league(club).key != league:
                continue
            if position and position not in (world.position(w), world.group(w)):
                continue
            if want and want not in update.norm(world.name(w)):
                continue
            found.append(w)
        found.sort(key=lambda w: (-(world.overall(w) or 0), world.last(w), w))
        return {'total': len(found), 'players': [players.row(world, w) for w in found[:limit]]}

    def player(self, w):
        world = self._world
        w = self._who(w)
        d = players.row(world, w)
        if w not in world.rated:
            raise EditError(f"{d['name']} has no ratings in this roster.")
        group, values = d['group'], players.values(world, w)
        club = world.club(w)
        worn = world.worn(club, but=w) if club else {}
        touched = {p for s in self._steps + self._saved_steps if (s in self._steps) != (s in self._saved_steps)
                   for p in s.players}
        return {**d, 'fields': [{**f, 'value': values[f['key']]} for f in players.fields(group)],
                'abilities': {'gold': d['gold'], 'silver': d['silver'], 'slots': len(eaattr.XF_SILVER),
                              'options': players.abilities(group)},
                'overall_check': players.overall_check(world, w)[1],
                'free_numbers': [n for n in range(1, 100) if n not in worn], 'edited': w in touched}

    def preview_overall(self, w, attributes):
        world, w = self._world, self._who(w)
        if w not in world.rated:
            raise EditError(f'{world.name(w)} has no ratings in this roster.')
        known = players.tags(world.group(w))
        new = {}
        for k, v in attributes.items():
            if k not in known:
                raise EditError(f'There is no attribute {k}.')
            new[k] = players._int(v, *players.ATTRIBUTE, k)
        overall = players.overall_after(world, w, new)
        return {'overall': overall, 'derived': overall, 'warning': None}

    def franchise_check(self):
        """The players whose overall Franchise would work out differently from the stored one."""
        rows = players.franchise_check(self._world)
        return {'count': len(rows), 'rows': rows[:500]}

    def franchise_fix(self, ids=None, keep='stored'):
        """Make the attributes and the overall agree for the flagged players (or `ids`), as one undoable step.
        keep='stored': re-solve the attributes so the shown overall stays. keep='attributes': the overall follows."""
        if keep not in ('stored', 'attributes'):
            raise EditError("keep is 'stored' or 'attributes'.")
        wanted = None if ids is None else [self._who(i) for i in ids]

        def work(world):
            rows = players.franchise_check(world, wanted)
            for r in rows:
                if keep == 'stored':
                    players.write_overall(world, r['id'], r['stored'])
                else:
                    world.set_rating(r['id'], 'hFLF', r['franchise'])
            n = len(rows)
            return (f"{n} player{'s' if n != 1 else ''} made Franchise-ready" if n else
                    'Every player already matches Franchise.'), [r['name'] for r in rows[:50]], [r['id'] for r in rows]
        return self._edit('franchise', work)

    # --- edits
    def _edit(self, kind, work, hand=None):
        """Run `work(world)` -> (message, changes, player ids) as one undo step and return the Edit. `hand`: what the
        user decided himself with it, which an update then leaves alone."""
        before = bytes(self._db)
        try:
            message, changes, ids = work(self._world)
            self._world.flush()
        except Exception as e:
            self._db[:] = before
            self._world = World(self._db)
            if isinstance(e, (EditError, SyncError)):
                raise
            if isinstance(e, (AssertionError, ValueError, KeyError, IndexError, StopIteration, OverflowError)):
                raise EditError(f'That change could not be made, so nothing was changed. ({type(e).__name__}: {e})') from e
            raise
        after = bytes(self._db)
        if after == before:
            return {'changed': False, 'message': message, 'changes': [], 'players': [], 'edit_id': None}
        pages = [(a, before[a:a + PAGE], after[a:a + PAGE]) for a in range(0, len(after), PAGE)
                 if before[a:a + PAGE] != after[a:a + PAGE]]
        step = Step(self._next, kind, message, changes, sorted(set(ids)), pages, hand)
        self._next += 1
        self._steps.append(step)
        self._undone = []
        return {'changed': True, 'message': message, 'changes': changes, 'players': step.players, 'edit_id': step.id}

    def edit_player(self, w, changes):
        self._who(w)
        hand = _hand()
        hand['number'] |= {w} if 'number' in changes else set()
        hand['letter'] |= {w} if 'letter' in changes else set()

        def work(world):
            said = players.edit(world, w, changes)
            name = world.name(w)
            return (f'{name}: {"; ".join(said)}' if said else f'{name} is already like that.'), said, [w]
        return self._edit('player', work, hand)

    def create_player(self, spec):
        spec = dict(spec)
        number = self._team(spec.pop('team', 0) or 0)
        unknown = set(spec) - {'first', 'last', 'position', 'birth', 'overall', 'number', 'role', 'potential', 'type', 'hand',
                               'height', 'weight'}
        if unknown:
            raise EditError(f'A new player has no {sorted(unknown)[0]}.')
        hand, made = _hand(), []

        def work(world):
            if number:
                self._may_join(world, number)
            want = spec.pop('number', None) if number else None
            if want is not None and want in world.worn(number):
                raise EditError(f'#{want} is worn by {world.name(world.worn(number)[want])}. Pick a free number.')
            w = players.create(world, spec)
            made.append(w)
            hand['club'].add(w)
            if number:
                if want is not None:
                    world.set_bio(w, 'sVRt', players._int(want, *players.NUMBER, 'Number'))
                world.set_bio(w, 'sVRt', world.free_number(number, w))
                world.join(w, number)
                lineups.refill(world, number)
            row = players.row(world, w)
            text = f"{row['name']} ({row['position']}, {row['overall']}) created, {row['team_name']}"
            return text + '.', [text], [w]
        out = self._edit('create', work, hand)
        return {**out, 'id': made[0]}

    def _may_join(self, world, number):
        lg = world.league(number)
        if not lg.playable or not lg.roster_rules:
            raise EditError(f'Nobody can be moved to {world.team_name(number)}: it has no roster of its own.')
        if len(world.teams.get(number, ())) >= ROW_LIMIT:
            raise EditError(f'{world.team_name(number)} is full: a team has at most {ROW_LIMIT} players.')

    def _movable(self, world, w):
        if w not in world.rated:
            raise EditError(f'{world.name(w)} has no ratings in this roster, so he cannot play.')
        club = world.club(w)
        if club and world.league(club).roster_rules and world.club_row(w) is None:
            raise EditError(f'{world.name(w)} has no roster row on {world.team_name(club)}.')

    @staticmethod
    def _place(world, w, number):
        """Move one player; his number gives way on the new club. Returns the sentence."""
        old = world.club(w)
        if old == number:
            return None
        world.leave(w)
        text = f'{world.name(w)}: {world.where(old)} -> {world.where(number)}'
        if number:
            had = world.bio(w, 'sVRt')
            world.set_bio(w, 'sVRt', world.free_number(number, w))
            world.join(w, number)
            if world.bio(w, 'sVRt') != had:
                text += f", now #{world.bio(w, 'sVRt')} (#{had} is taken)"
        return text

    def move_player(self, w, team):
        self._who(w)
        number, hand = self._team(team), _hand()
        hand['club'].add(w)

        def work(world):
            old = world.club(w)
            if old == number:
                return f'{world.name(w)} is already there.', [], []
            self._movable(world, w)
            if number:
                self._may_join(world, number)
            text = self._place(world, w, number)
            for n in (old, number):
                if n:
                    lineups.refill(world, n)
            return text + '.', [text], [w]
        return self._edit('move' if number else 'release', work, hand)

    def release(self, w):
        return self.move_player(w, FREE_AGENTS)

    def trade(self, ids_a, ids_b):
        side = [[self._who(w) for w in (ids if isinstance(ids, (list, tuple)) else [ids])] for ids in (ids_a, ids_b)]
        hand = _hand()
        hand['club'] |= {*side[0], *side[1]}

        def work(world):
            if not side[0] or not side[1]:
                raise EditError('Pick players on both sides of the trade.')
            if len({*side[0], *side[1]}) != len(side[0]) + len(side[1]):
                raise EditError('The same player is picked twice.')
            clubs = []
            for ids in side:
                if len({world.club(w) for w in ids}) != 1 or world.club(ids[0]) == 0:
                    raise EditError('Everybody on one side of a trade must be on the same club.')
                for w in ids:
                    self._movable(world, w)
                clubs.append(world.club(ids[0]))
            a, b = clubs
            if a == b:
                raise EditError('Both sides are the same club.')
            for n in clubs:
                if not world.league(n).roster_rules:
                    raise EditError(f'{world.team_name(n)} has no roster of its own to trade from.')
            said = []
            if len(side[0]) == len(side[1]) == 1 and world.group(side[0][0]) == world.group(side[1][0]):
                p, q = side[0][0], side[1][0]
                world.swap(p, q)
                for w, n, old in ((p, b, a), (q, a, b)):
                    text = f'{world.name(w)}: {world.where(old)} -> {world.where(n)}'
                    had = world.bio(w, 'sVRt')
                    if world.free_number(n, w) != had:
                        world.set_number(w, world.free_number(n, w))
                        text += f", now #{world.bio(w, 'sVRt')} (#{had} is taken)"
                    said.append(text)
            else:
                for n, gone, come in ((a, side[0], side[1]), (b, side[1], side[0])):
                    if len(world.teams[n]) - len(gone) + len(come) > ROW_LIMIT:
                        raise EditError(f'{world.team_name(n)} would have more than {ROW_LIMIT} players.')
                for w in (*side[0], *side[1]):
                    world.leave(w)
                for ids, n, old in ((side[0], b, a), (side[1], a, b)):
                    for w in ids:
                        text = self._place(world, w, n)
                        said.append(text.replace(f'{world.name(w)}: Free agents', f'{world.name(w)}: {world.where(old)}'))
                for n in clubs:
                    lineups.refill(world, n)
            return 'Trade: ' + '; '.join(said) + '.', said, [*side[0], *side[1]]
        return self._edit('trade', work, hand)

    # --- lines
    def lines(self, team):
        number, world = self._team(team), self._world
        members = world.members(number) if number else {}
        units, bad = lineups.read(world, number)
        editable = lineups.editable(world, number)
        readable = editable and not bad and all(w is not None for row in units.values() for w in row)
        problem = ''
        if not editable:
            problem = f'{world.team_name(number)} has no lines the game uses.'
        elif not readable:
            problem = (lineups.problems(world, number) or [''])[0]
        out = []
        for w, row in members.items():
            p = players.row(world, w, row)
            out.append({**{k: p[k] for k in ('id', 'name', 'number', 'position', 'group', 'type', 'letter', 'hand', 'overall',
                                             'dressed', 'rostered')}, 'club': p['team_code'] or p['team_name']})
        out.sort(key=lambda p: ('FDG'.index(p['group']), -(p['overall'] or 0), p['id']))
        return {'team': self._team_info(number), 'readable': readable, 'problem': problem, 'editable': editable,
                'units': [{**u.layout(), 'players': units[u.key]} for u in lineups.UNITS] if readable else [],
                'players': out}

    def set_lines(self, team, units):
        number, hand = self._team(team), _hand()
        hand['lines'].add(number)

        def work(world):
            old, _bad = lineups.read(world, number)
            lineups.put(world, number, units)
            return self._lines_said(world, number, old)
        return self._edit('lines', work, hand)

    @staticmethod
    def _lines_said(world, number, old):
        new, _bad = lineups.read(world, number)
        said, ids = [], set()
        for u in lineups.UNITS:
            for (label, _p), a, b in zip(u.slots, old[u.key], new[u.key]):
                if a != b:
                    where = label if u.key in ('F', 'D') else f'{u.label} {label}'
                    said.append(f'{where}: {world.name(a) if a else "nobody"} -> {world.name(b) if b else "nobody"}')
                    ids |= {x for x in (a, b) if x}
        name = world.team_name(number)
        return (f'{name}: {len(said)} line spots changed.' if said else f'{name} already has these lines.'), said, ids

    def auto_lines(self, team, units=None):
        number, world = self._team(team), self._world
        if not lineups.editable(world, number):
            raise EditError(f'{world.team_name(number)} has no lines the game uses.')
        for key in units or ():
            if key not in lineups.BY_KEY:
                raise EditError(f'There is no line unit {key}.')
        old, _bad = lineups.read(world, number)
        done = lineups.deal(world, number, units)
        return {'units': done, 'changed': [k for k in done if done[k] != old[k]]}

    def check_lines_health(self, league='nhl'):
        out = []
        for n in self._numbers(league):
            said = self._team_problems(n)
            if said:
                out.append({'number': n, 'code': CODES.get(n, ''), 'name': self._world.team_name(n), 'problems': said,
                            'repair': self.repair_preview(n)['can_repair']})
        return out

    def _repaired(self, world, number):
        if not lineups.editable(world, number) or world.league(number).lines_from_rows:
            raise EditError(f"{world.team_name(number)}'s lines can't be repaired by themselves. Set them by hand.")
        if not lineups.problems(world, number):
            raise EditError(f"{world.team_name(number)}'s lines are fine.")
        old, _bad = lineups.read(world, number)
        done = lineups.Dealer(world, number).complete(old)
        if any(w is None for k in lineups.BASE for w in done[k]):
            raise EditError(f'{world.team_name(number)} has too few players: it takes 18 skaters and 2 goalies.')
        return old, done

    def repair_preview(self, team):
        number, world = self._team(team), self._world
        try:
            old, done = self._repaired(world, number)
        except EditError as e:
            return {'can_repair': False, 'steps': [], 'reason': str(e)}
        steps = []
        for u in lineups.UNITS:
            for (label, _p), a, b in zip(u.slots, old[u.key], done[u.key]):
                if a != b:
                    where = label if u.key in ('F', 'D') else f'{u.label} {label}'
                    steps.append(f'{where}: {world.name(b)}' + (f' instead of {world.name(a)}' if a else ''))
        return {'can_repair': True, 'steps': steps or ['Dresses exactly the 20 players on the lines'], 'reason': ''}

    def repair_lines(self, team):
        number = self._team(team)

        def work(world):
            old, done = self._repaired(world, number)
            lineups.write(world, number, done)
            _msg, said, ids = self._lines_said(world, number, old)
            return f"{world.team_name(number)}'s lines are repaired.", said, ids
        return self._edit('repair', work)

    # --- jerseys
    def match_jerseys(self, game, leave_out=(), keep=()):
        """Take the jersey lists of the installed game: `game` is its nhl_game database, as bytes, or what jerseys.read made
        of it. `leave_out`: the (team, style) of new jerseys that stay out; a home or away jersey always comes in.
        `keep`: those of the roster's own jerseys that stay though the game does not list them."""
        from . import jerseys
        return self._edit('jerseys', lambda world: jerseys.match(world, game, leave_out, keep))

    def add_jersey(self, team, art, era, folder, kind=2, light=None, source=None, game=None, name=''):
        """One more jersey for a team, any team's: see jerseys.add."""
        from . import jerseys
        return self._edit('jerseys', lambda world: jerseys.add(world, team, art, era, folder, kind, light, source, game, name))

    def remove_jersey(self, team, style, art=None, name=''):
        """Take a jersey off a team's list: see jerseys.remove."""
        from . import jerseys
        return self._edit('jerseys', lambda world: jerseys.remove(world, team, style, art, name))

    def jersey_lists(self):
        """The roster's own jersey lists, as jerseys.read returns them (jerseys.entries and jerseys.compare read them)."""
        from . import jerseys
        return jerseys.read(self._db)

    # --- strategy
    def strategy(self, team):
        number = self._team(team)
        got = strategy.Strategies(self._world.d).read(number)
        values, mixed = got or ({f: None for f in strategy.FIELDS}, {})
        return {'team': self._team_info(number), 'available': got is not None, 'values': values, 'mixed': mixed}

    def set_strategy(self, team, values):
        number = self._team(team)
        ok, bad = strategy.clean(values)
        if bad:
            raise EditError(bad[0][:1].upper() + bad[0][1:] + '.')

        def work(world):
            s = strategy.Strategies(world.d)
            got = s.read(number)
            if got is None:
                raise EditError(f'{world.team_name(number)} has no strategies in this roster.')
            old, said = got[0], []
            for name, v in ok.items():
                if old[name] != v:
                    f = strategy.FIELDS[name]
                    was = 'mixed' if old[name] is None else strategy.word(f, old[name])
                    said.append(f'{f.label}: {was} -> {strategy.word(f, v)}')
            s.write(number, ok)
            name = world.team_name(number)
            return (f'{name} strategy: {"; ".join(said)}.' if said else f'{name} already plays like that.'), said, []
        return self._edit('strategy', work)

    # --- CSV (the columns of hilals' roster tool)
    def export_csv(self):
        world, out = self._world, io.StringIO()
        w = csv.writer(out, lineterminator='\n')
        skater, goalie = list(eaattr.SKATER), list(eaattr.GOALIE)
        w.writerow(['id', 'first', 'last', 'team', 'parent', 'club', 'level', 'pos', 'age', 'ovr', 'role', 'role_name', 'pot',
                    'gold', *(f'silver{n}' for n in range(1, 6)), *(f'attr:{a}' for a in skater),
                    *(f'gattr:{a}' for a in goalie)])
        names = {g: {a['code']: a['name'] for a in players.abilities(g)} for g in 'FG'}
        for pid in world.named():
            if pid not in world.rated:
                continue
            p = players.row(world, pid)
            g = p['group'] == 'G'
            words = names['G' if g else 'F']
            got = {k: world.rating(pid, t) for k, t in players.tags(p['group']).items()}
            silver = [words.get(c, str(c)) for c in p['silver']]
            w.writerow([pid, p['first'], p['last'], p['team_code'], p['parent'], '' if p['team_code'] else p['team_name'],
                        world.league(p['team']).key if p['team'] else 'free agent', p['position'], p['age'], p['overall'],
                        p['role'], p['role_name'], p['potential'], words.get(p['gold'], str(p['gold'] or '')),
                        *silver, *[''] * (5 - len(silver)), *('' if g else got[a] for a in skater),
                        *(got[a] if g else '' for a in goalie)])
        return out.getvalue()

    def _read_csv(self, text):
        """[(player id, changes)] and the errors of a CSV."""
        world, rows, errors = self._world, [], []
        table = csv.DictReader(io.StringIO(text.lstrip('\ufeff')))
        if not {'id', 'first', 'last'} <= set(table.fieldnames or ()):
            raise EditError('This is not a roster CSV: it needs the columns id, first and last.')
        codes = {g: {update.norm(a['name']): a['code'] for a in players.abilities(g)} for g in 'FG'}
        seen = set()
        for line, r in enumerate(table, 2):
            try:
                pid = int(r['id'])
                if pid not in world.rated or (world.first(pid), world.last(pid)) != (r['first'], r['last']):
                    raise EditError(f"{r['id']} is not {r['first']} {r['last']} in this roster")
                if pid in seen:
                    raise EditError('the same player twice')
                seen.add(pid)
                group = world.group(pid)
                now = players.values(world, pid)
                change = {}
                for col, key in (('ovr', 'overall'), ('role', 'role')):
                    if (r.get(col) or '').strip():
                        change[key] = int(r[col])
                if (r.get('pot') or '').strip():
                    change['potential'] = r['pot'].strip().upper()
                prefix = 'gattr:' if group == 'G' else 'attr:'
                for key in players.tags(group):
                    if (r.get(prefix + key) or '').strip():
                        change[key] = int(r[prefix + key])
                change = {k: v for k, v in change.items() if v != now[k]}
                if 'gold' in r:
                    def code(word):
                        word = (word or '').strip()
                        if not word or word.isdigit():
                            return int(word or 0)
                        if update.norm(word) not in codes['G' if group == 'G' else 'F']:
                            raise EditError(f'there is no ability {word}')
                        return codes['G' if group == 'G' else 'F'][update.norm(word)]
                    d = players.row(world, pid)
                    gold, silver = code(r['gold']), [c for c in (code(r.get(f'silver{n}')) for n in range(1, 6)) if c]
                    if (gold, silver) != (d['gold'], d['silver']):
                        change.update(gold=gold, silver=silver)
                if change:
                    if 'overall' not in change:         # a row with attributes: the overall follows them; a row without: the file's overall stays
                        change['overall'] = now['overall']
                    rows.append((pid, change))
            except (ValueError, TypeError) as e:
                errors.append(f'Line {line}: {e}')
        return rows, errors

    def preview_csv(self, text):
        rows, errors = self._read_csv(text)
        copy, out = World(bytearray(self._db)), []
        for pid, change in rows:
            try:
                said = players.edit(copy, pid, change)
                if said:
                    out.append({'id': pid, 'name': copy.name(pid), 'changes': said})
            except EditError as e:
                errors.append(f'{self._world.name(pid)}: {e}')
        return {'players': len(out), 'changes': out, 'errors': errors}

    def import_csv(self, text):
        seen = self.preview_csv(text)
        good, rows = {c['id'] for c in seen['changes']}, self._read_csv(text)[0]

        def work(world):
            said = []
            for pid, change in rows:
                if pid in good:
                    said.append(f'{world.name(pid)}: ' + '; '.join(players.edit(world, pid, change)))
            return f'{len(said)} players changed from the CSV.', said, good
        return {**self._edit('csv', work), 'errors': seen['errors']}

    # --- today's NHL
    def _hand_now(self):
        """What the user decided by hand, since ever (kept with the slot) and in this session's steps."""
        out = {k: set(v) for k, v in self._kept_hand.items()}
        for s in self._steps:
            for k in out:
                out[k] = (out[k] - s.unhand[k]) | s.hand[k]
        return out

    def preview_update(self, options=None, refresh=True, teams=None, progress=None, bases=None, cache=None, today=None,
                       used=None):
        on = dict(update.DEFAULTS)
        for k, v in (options or {}).items():
            if k not in on:
                raise EditError(f'The update has no switch {k}.')
            on[k] = bool(v)
        clubs = list(sources.CLUBS)
        if teams is not None:
            clubs = sorted({CODES.get(self._team(t), '') for t in teams})
            if not clubs or '' in clubs:
                raise EditError('Pick NHL clubs to update.')
        parts = {'nhl'} | ({'stats'} if on['create'] or on['ratings'] else set()) | ({'ratings'} if on['ratings'] else set()) \
            | ({'moneypuck', 'ahl_stats'} if on['ratings'] else set()) \
            | ({'lines'} if on['lines'] or on['releases'] else set()) | ({'letters'} if on['letters'] else set()) \
            | ({'ahl'} if on['ahl'] or on['releases'] else set())
        data = sources.gather(parts, clubs, refresh, progress, cache=cache, used=used)
        sources.check_clubs(data['nhl'])
        data['left_out'] = sources.leave_out_undated(data)
        self._update = data, on, clubs
        self._update_today = today
        if bases is not None:
            self._bases = bases
        run = self._plan(World(bytearray(self._db)))
        counts = {k: 0 for k in on}
        for c in run.changes:
            counts[c['switch']] += 1
        if on['ratings']:
            scope = getattr(run, 'rating_counts', None) or {}
            counts['ratings_total'] = int(scope.get('total', 0) or 0)
            counts['ratings_outside'] = int(scope.get('outside', 0) or 0)
        return {'options': on, 'sources': data['sources'], 'changes': run.sorted_changes(), 'conflicts': run.conflicts,
                'notes': run.notes + run.failed + [f"{text}: {', '.join(names)}." for text, names in getattr(run, 'warnings', ())],
                'warnings': [{'text': text, 'names': names} for text, names in getattr(run, 'warnings', ())],
                'teams': run.teams(), 'counts': counts, 'ratings': run.ratings}

    def _plan(self, world, skip=(), take=()):
        data, on, clubs = self._update
        today = getattr(self, '_update_today', None)
        hand = self._hand_now()
        # a time-shifted roster is matched to the real NHL on real dates and put back on its calendar after
        extra = {'today': today} if today is not None else {}
        return timeshift.on_real_dates(world, lambda w: update.Run(
            w, data, on, clubs, hand, skip, take, bases=self._bases, **extra).run(),
             refs=timeshift.default_references() + timeshift.source_references(data))

    def apply_update(self, skip=(), take=(), progress=None):
        if self._update is None:
            raise SyncError('Look at what would change first.', 'preview')
        if progress:
            progress('Changing the roster', 0, 1)
        kept = []

        def work(world):
            run = self._plan(world, skip, take)
            kept.append(run)
            skipped = set(skip)
            done = [c for c in run.changes if c['key'] not in skipped] + [c for c in run.conflicts if c['key'] in set(take)]
            said = [f"{c['name']}: {c['text']}" for c in done]
            ids = {c['id'] for c in done if c['id'] is not None} | run.new
            counts = {}
            for c in done:
                counts[c['switch']] = counts.get(c['switch'], 0) + 1
            run.done = counts
            if progress:
                progress('Changing the roster', 1, 1)
            return f"Updated to today's NHL: {len(done)} changes.", said, ids
        out = self._edit('update', work)
        run = kept[0]
        if out['changed']:
            self._steps[-1].unhand = run.unhand
        return {**out, 'done': run.done, 'failed': run.failed}

    # --- what was done by hand is remembered with the slot
    def _hand_file(self, folder=None):
        key = os.path.normcase(os.path.abspath(folder or self.folder))
        return os.path.join(sources.cache_dir(), 'by_hand', hashlib.sha1(key.encode()).hexdigest()[:20] + '.json')

    def _hand_state(self, hand):
        """`hand` with the values it stands for, so a mark dies when something else changed them."""
        w = self._world
        here = {k: [p for p in hand[k] if p in w.at] for k in ('club', 'number', 'letter')}

        def letter(p):
            row = w.club_row(p)
            return row['mCcl'] if row else 0
        return {'club': {str(p): w.club(p) for p in here['club']},
                'number': {str(p): w.bio(p, 'sVRt') for p in here['number']},
                'letter': {str(p): letter(p) for p in here['letter']},
                'lines': {str(n): [lineups.read(w, n)[0][k] for k in lineups.BASE] for n in hand['lines']}}

    def _read_hand(self):
        out = _hand()
        try:
            with open(self._hand_file(), encoding='utf-8') as f:
                kept = json.load(f)
            marks = {k: {int(p) for p in kept[k]} for k in out}
            now = self._hand_state(marks)
            for k in out:
                out[k] = {int(p) for p, v in now[k].items() if v == kept[k][p]}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return _hand()
        return out

    def _write_hand(self):
        path = self._hand_file()
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + '.tmp', 'w', encoding='utf-8') as f:
                json.dump(self._hand_state(self._hand_now()), f)
            os.replace(path + '.tmp', path)
        except OSError:
            pass                        # only the update's warnings are lost, not the roster

    # --- undo
    def _swap_pages(self, step, i):
        for page in step.pages:
            self._db[page[0]:page[0] + len(page[i])] = page[i]

    def _step_back(self):
        step = self._steps.pop()
        self._swap_pages(step, 1)
        self._undone.append(step)
        return step

    def undo(self):
        if not self._steps:
            raise EditError('There is nothing to undo.')
        step = self._step_back()
        self._world = World(self._db)
        return {'message': step.message, 'players': step.players}

    def redo(self):
        if not self._undone:
            raise EditError('There is nothing to redo.')
        step = self._undone.pop()
        self._swap_pages(step, 2)
        self._steps.append(step)
        self._world = World(self._db)
        return {'message': step.message, 'players': step.players}

    def edits(self):
        return [{'id': s.id, 'kind': s.kind, 'message': s.message, 'changes': s.changes, 'players': s.players,
                 'when': slots.when(s.when)} for s in reversed(self._steps)]

    def discard(self):
        """Back to what is on the disk."""
        self._db[:] = self._saved
        self._steps, self._undone = list(self._saved_steps), []
        self._world = World(self._db)

    # --- problems
    def problems(self, odd=True):
        """{blocking, warnings}. `odd=False` skips the oddities (numbers, letters, the Franchise overall: about half the
        time) for callers that only need `blocking`."""
        if self._start is None:
            self._start = {(p['rule'], p['key']) for p in _problems(World(bytearray(self._opened)), want_odd=False)[0]}
        damage, oddities = _problems(self._world, self._clubs, odd)
        blocking = [p for p in damage if (p['rule'], p['key']) not in self._start]
        old = [p for p in damage if (p['rule'], p['key']) in self._start]

        def clean(rows):
            return [{k: p[k] for k in ('rule', 'message', 'team', 'player')} for p in rows]
        return {'blocking': clean(blocking), 'warnings': clean(old + oddities)}

    # --- saving
    def save(self, slot=None, name=None, backups=None, overwrite=False):
        target = slot or self.slot
        path = slots.slot_path(self.savedata, target)
        slots.refuse_while_playing()
        blocking = self.problems(odd=False)['blocking']
        if blocking:
            raise SaveError(f"The roster has {len(blocking)} problem{'s' if len(blocking) != 1 else ''} the game cannot "
                            f"take, so it was not saved. {blocking[0]['message']}", 'problems', problems=blocking)
        same = slots.same_path(path, self.folder)
        out, self._save = slots.write_and_read(
            self._save, bytes(self._db), self.savedata, target, backups or slots.app_dir('backups'), name,
            expect=self._seal if same else None, overwrite=overwrite)
        self.folder, self.slot, self.name = path, target, self._save.display_name
        self._saved, self._seal, self._saved_steps = bytes(self._db), self._save.seal, list(self._steps)
        self._write_hand()
        return out


def _problems(world, clubs=(), want_odd=True):
    """(damage, oddities): lists of {rule, key, message, team, player}. `clubs`: teams that must be there, also when nobody
    is left on them. `want_odd=False` leaves the oddities empty and does not work them out."""
    damage, odd = [], []

    def add(to, rule, key, message, team=None, player=None):
        to.append({'rule': rule, 'key': key, 'message': message, 'team': team, 'player': player})
    for tag, T in world.tabs.items():
        if T.rec_cnt > T.cap:
            add(damage, 'capacity', tag, f'A table of the roster is over its size ({tag}).')
    on = {}
    for number, rows in sorted({**{n: [] for n in clubs}, **world.teams}.items()):
        lg = world.league(number)
        if len(rows) > ROW_LIMIT:
            add(damage, 'too_many', number, f'{world.team_name(number)} has {len(rows)} players, at most {ROW_LIMIT} fit.',
                number)
        if not lg.roster_rules:
            continue
        for row in rows:
            w = world.player_of(row)
            if w is None:
                add(damage, 'empty_row', (number, row['XSWT']), f'A roster row of {world.team_name(number)} holds no player.',
                    number)
            elif w in on:
                add(damage, 'two_clubs', w, f'{world.name(w)} is on {world.team_name(on[w])} and '
                    f'{world.team_name(number)}.', number, w)
            else:
                on[w] = number
                if world.club(w) != number:
                    add(damage, 'wrong_club', w, f'{world.name(w)} is on a row of {world.team_name(number)} but belongs to '
                        f'{world.team_name(world.club(w))}.', number, w)
                if w not in world.rated:
                    add(damage, 'no_ratings', w, f'{world.name(w)} has no ratings.', number, w)
        for text in lineups.problems(world, number):
            add(damage, 'lines', (number, text.split(':')[0]), f'{world.team_name(number)}: {text}', number)
        if not want_odd:
            continue
        members = world.members(number)
        worn = {}
        for w in members:
            worn.setdefault(world.bio(w, 'sVRt'), []).append(w)
        for n, who in worn.items():
            if len(who) > 1:
                add(odd, 'number', (number, n), f'{world.team_name(number)}: {" and ".join(map(world.name, who))} both wear '
                    f'#{n}.', number, who[0])
        letters = [row['mCcl'] for row in members.values()]
        if letters.count(1) > 1 or sum(x in (1, 2) for x in letters) > 3:
            add(odd, 'letters', number, f'{world.team_name(number)} has {letters.count(1)} captains and {letters.count(2)} '
                'alternates.', number)
    for number, label, value, top in strategy.Strategies(world.d).out_of_range():
        add(damage, 'strategy', (number, label), f'{world.team_name(number)}: {label} is {value}, it goes to {top}.', number)
    rows = [(row['toWX'], number) for number, rs in world.teams.items() for row in rs]
    if len({k for k, _n in rows}) != len(rows):
        add(damage, 'row_keys', ROWS, 'Two roster rows have the same place.')
    off = len(players.franchise_check(world)) if want_odd else 0
    if off:
        add(odd, 'franchise_overall', 'roster', f"{off} player{'s' if off != 1 else ''} will show a different overall in "
            'Franchise (the game works it out from the attributes). Use Make Franchise-ready.')
    return damage, odd


# --- opening ---------------------------------------------------------------------------------------
def open_slot(savedata, slot):
    slots.tidy(savedata)
    return open_folder(os.path.join(savedata, slot or ''), savedata)


def open_folder(folder, savedata=None):
    if not folder:
        raise SlotError('No roster was picked.', 'missing')
    return Roster(slots.read(folder), savedata)


def restore_backup(backup_id, savedata, slot=None, backups=None):
    backups = backups or slots.app_dir('backups')
    folder = slots.backup_folder(backups, backup_id)
    save = slots.read(folder)
    return slots.write(save, save.db, savedata, slot or slots._note(folder)['slot'], backups, reason='restore')
