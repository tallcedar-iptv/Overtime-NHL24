"""The open roster database as players and clubs.

    ubPc          every player: names, birth date, body, position, number, club (dXSB = team number, 0 a free agent)
    dSvy / mHuy   a skater's / goalie's ratings, by player id          xmja / fMVl   his equipment, by player id
    ZBac          player keys: key -> player id. One player can have several (his club's, his country's)
    eGlu          roster rows: one per player on a team: key, number, letter, playing style, dressed, the line spots
    VoEQ          the keys of the free agents the game lists

In a roster the game itself saved, every one of these tables is sorted by its key, and a team's rows are numbered
40 * (team number - 1) + 0, 1, 2 ... without gaps. Changes here keep that: a move takes the row out of one team and adds
one to the other, as Overtime does for NHL 19 (rosterupdate.py), where the tables and field names are the same.
"""
import bisect
import struct

from .errors import EditError
from .vendor.rostertool import eaattr, leagues, rostermod, sync

BIO, KEYS, ROWS, FREE = 'ubPc', 'ZBac', 'eGlu', 'VoEQ'
SKATER, GOALIE = 'dSvy', 'mHuy'
TEAMS = 'kOtt'
GEAR = {SKATER: 'xmja', GOALIE: 'fMVl'}
ROW_LIMIT = 40
SPECIAL = 56500         # keys from here on are the game's own special players
FIRST_NAME, LAST_NAME, BIRTHPLACE, NAME_BYTES, PLACE_BYTES = 51, 76, 21, 25, 30
POSITIONS = {1: 'C', 2: 'LW', 3: 'RW', 4: 'LD', 5: 'RD', 6: 'G'}
POSITION_CODES = {v: k for k, v in POSITIONS.items()}
OLD_POSITIONS = {'C': 0, 'LW': 1, 'RW': 2, 'LD': 3, 'RD': 3, 'G': 4}     # the field NHL 19 had, kept beside the new one
CODES = {n + 1: code for n, code in sync.TEAM_NAME.items()}
NUMBERS = {code: n for n, code in CODES.items()}


def group(position):
    return 'G' if position == 'G' else 'D' if position in ('LD', 'RD') else 'F'


class Row:
    """One roster row: an integer of the row's bytes, read and written by field."""
    __slots__ = ('v', 'fields', 'at')

    def __init__(self, v, fields, at=None):
        self.v, self.fields, self.at = v, fields, at        # at: its place in the table (None: new)

    def __getitem__(self, tag):
        off, bits = self.fields[tag]
        return self.v >> off & (1 << bits) - 1

    def __setitem__(self, tag, value):
        off, bits = self.fields[tag]
        if not 0 <= value < 1 << bits:
            raise ValueError(f'{tag} cannot hold {value}')
        self.v = self.v & ~((1 << bits) - 1 << off) | value << off


class World:
    def __init__(self, db):
        self.db = db                        # a bytearray, changed in place
        self.d = rostermod.DB(db)
        self.tabs = self.d.tabs
        self.fields = {t: {f[0]: f for f in T.fields} for t, T in self.tabs.items()}
        self._looks = None
        self.utah_display = False           # show team 23 as Utah Mammoth (Tallcedar-native rosters, display only)
        self.team_names = rostermod.team_names(self.d)
        e = self.tabs[ROWS]
        small = {f[0]: (f[2], f[3]) for f in e.fields}
        self.row_fields = small
        self.spots = [f[0] for f in e.fields if f[3] == 1 and f[0] != 'hSZj']      # one bit a line spot
        self.teams = {}                     # team number -> [Row] in order
        for r in range(e.n):
            a = e.rec0 + r * e.rs
            row = Row(int.from_bytes(db[a:a + e.rs], 'little'), small, r)
            self.teams.setdefault(row['dXSB'] + 1, []).append(row)
        for rows in self.teams.values():
            rows.sort(key=lambda row: row['toWX'])
        self.keys = {}                      # key -> (player id, kind); kind 0 a normal key
        for r in range(self.tabs[KEYS].n):
            g = self._getter(KEYS, r)
            self.keys.setdefault(g('vfEq'), (g('ykFq'), g('RREB')))
        self.free = {self._getter(FREE, r)('XSWT') for r in range(self.tabs[FREE].n)}
        self._moved = self._keys_changed = self._free_changed = False
        self._used, self._art, self._id_lists, self._templates = None, 0, {}, {}
        self._index()

    # --- reading and writing one field
    def _getter(self, table, row):
        T, fields = self.tabs[table], self.fields[table]
        return lambda tag: self.d.get(T, fields, row, tag)

    def get(self, table, row, tag):
        return self.d.get(self.tabs[table], self.fields[table], row, tag)

    def put(self, table, row, tag, value):
        bits = self.fields[table][tag][3]
        if not 0 <= value < 1 << bits:
            raise EditError(f'{value} does not fit in the roster')
        self.d.put(self.tabs[table], self.fields[table], row, tag, value)

    # --- players
    def _index(self):
        n = self.tabs[BIO].n
        self.at = {self.get(BIO, i, 'wBIz'): i for i in range(n)}       # player id -> his row
        self.rated = {}
        for table in (SKATER, GOALIE):
            for r in range(self.tabs[table].n):
                self.rated.setdefault(self.get(table, r, 'wBIz'), (table, r))
        self.keys_of = {}
        for key, (w, kind) in self.keys.items():
            if kind == 0:
                self.keys_of.setdefault(w, []).append(key)
        self.row_of_key = {row['XSWT']: row for rows in self.teams.values() for row in rows}
        self._surnames = self._owners = None

    def bio(self, w, tag):
        return self.get(BIO, self.at[w], tag)

    def set_bio(self, w, tag, value):
        self.put(BIO, self.at[w], tag, value)

    def _text(self, w, at, size):
        a = self.tabs[BIO].rec0 + self.at[w] * self.tabs[BIO].rs + at
        raw = bytes(self.db[a:a + size]).split(b'\0')[0]
        try:
            return raw.decode('utf-8')
        except UnicodeDecodeError:
            return raw.decode('latin1')

    def _set_text(self, w, at, size, text):
        raw = text.encode('utf-8')
        while len(raw) > size - 1:
            text = text[:-1]
            raw = text.encode('utf-8')
        a = self.tabs[BIO].rec0 + self.at[w] * self.tabs[BIO].rs + at
        self.db[a:a + size] = raw.ljust(size, b'\0')

    def first(self, w):
        return self._text(w, FIRST_NAME, NAME_BYTES)

    def last(self, w):
        return self._text(w, LAST_NAME, NAME_BYTES)

    def name(self, w):
        return f'{self.first(w)} {self.last(w)}'.strip() or f'Player {w}'

    def set_name(self, w, first=None, last=None):
        if first is not None:
            self._set_text(w, FIRST_NAME, NAME_BYTES, first)
        if last is not None and last != self.last(w):
            spoken = self._spoken(last)     # the announcer's recording of a surname goes by its own number
            self._set_text(w, LAST_NAME, NAME_BYTES, last)
            self.set_bio(w, 'TBmW', spoken)

    def _spoken(self, last):
        if self._surnames is None:
            self._surnames = {}
            for w in self.at:
                if self.bio(w, 'TBmW') > 1:
                    self._surnames.setdefault(self.last(w).casefold(), self.bio(w, 'TBmW'))
        return self._surnames.get(last.casefold(), 1)       # 1: the game's "no recording"

    def set_birthplace(self, w, text):
        self._set_text(w, BIRTHPLACE, PLACE_BYTES, text)

    def position(self, w):
        return POSITIONS.get(self.bio(w, 'gkKW'), '')

    def group(self, w):
        return group(self.position(w))

    def club(self, w):
        return self.bio(w, 'dXSB')

    def named(self):
        """Ids of the real players: a name, not one of the developers' records."""
        out = []
        for w in self.at:
            last = self.last(w)
            if last and not last.startswith('SDB_'):
                out.append(w)
        return out

    # --- ratings
    def rating(self, w, tag):
        table, r = self.rated[w]
        return self.get(table, r, tag)

    def set_rating(self, w, tag, value):
        table, r = self.rated[w]
        self.put(table, r, tag, value)

    def overall(self, w):
        return self.rating(w, 'hFLF') if w in self.rated else None

    def ability_tags(self):
        return ['JGFa', *eaattr.XF_SILVER]

    # --- clubs
    def league(self, number):
        return leagues.league_of(number)

    def team_name(self, number):
        if number == 0:
            return 'Free agents'
        if self.utah_display and number == 23:
            return 'Utah'
        return self.team_names.get(number) or f'Team {number}'

    def look(self, number):
        """(full name, short code, [two '#RRGGBB']) from the teams table; ('', '', None) for a number it does not have."""
        if self.utah_display and number == 23:
            return ('Utah Mammoth', 'UTA', ['#4D88C0', '#18181A'])
        if self._looks is None:
            self._looks = {}
            for r in range(self.tabs[TEAMS].n):
                n = self.get(TEAMS, r, 'buDa') + 1          # an empty record says 0, as Anaheim does: the first counts
                if n not in self._looks:
                    self._looks[n] = (self._team_text(r, 'cXHn'), CODES.get(n) or self._team_text(r, 'xsnn'),
                                      [f"#{self.get(TEAMS, r, tag):06X}" for tag in ('XooE', 'FRXv')])
        return self._looks.get(number, ('', CODES.get(number, ''), None))

    def _team_text(self, r, tag):
        T = self.tabs[TEAMS]
        _t, _k, at, bits = self.fields[TEAMS][tag]
        a = T.rec0 + r * T.rs + at // 8
        return bytes(self.db[a:a + bits // 8]).split(b'\0')[0].decode('utf-8', 'replace').strip()

    def where(self, number):
        """A team's name in a sentence: the AHL has a Calgary too, the WHL a Seattle."""
        name, league = self.team_name(number), self.league(number)
        same = league.roster_rules and number > 32 and name in {self.team_name(n) for n in range(1, 33)}
        return f'{name} ({league.name})' if same or league.key == 'ahl' else name

    def player_of(self, row):
        """The player on a roster row, or None."""
        w = self.keys.get(row['XSWT'], (0, 0))[0]
        return w if w and w in self.at else None

    def club_row(self, w):
        """His row on his own club, or None."""
        n = self.club(w)
        for key in self.keys_of.get(w, ()):
            row = self.row_of_key.get(key)
            if row is not None and row['dXSB'] == n - 1:
                return row
        return None

    def members(self, number):
        """{player id: Row} of a team's roster rows, in order. A row whose player belongs to another club counts only
        where that is normal (national and classic teams)."""
        shared = self.league(number).lines_from_rows
        out = {}
        for row in self.teams.get(number, ()):
            w = self.player_of(row)
            if w is not None and (shared or self.club(w) == number):
                out.setdefault(w, row)
        return out

    def owner(self, number):
        """The NHL club a team belongs to: itself, or the club most of its players are owned by."""
        if 1 <= number <= 32:
            return number
        if self.league(number).key != 'ahl':
            return 0
        if self._owners is None:
            count = {}
            for w in self.at:
                p = self.bio(w, 'dbBW')
                if p:
                    clubs = count.setdefault(self.club(w), {})
                    clubs[p] = clubs.get(p, 0) + 1
            self._owners = {n: max(c, key=lambda p: (c[p], -p)) for n, c in count.items()}
        return self._owners.get(number, 0)

    # --- moving
    def _drop_row(self, row):
        rows = self.teams[row['dXSB'] + 1]
        rows.remove(row)
        del self.row_of_key[row['XSWT']]
        self._moved = True

    def drop_strays(self, numbers):
        """Remove rows of these club teams whose player belongs to another club (left by other editors). [(player, team)]"""
        out = []
        for number, rows in self.teams.items():
            if number in numbers:
                for row in list(rows):
                    w = self.player_of(row)
                    if w is not None and self.club(w) != number:
                        self._drop_row(row)
                        out.append((w, number))
        return out

    def _new_key(self, w):
        key = max(k for k in self.keys if k < SPECIAL) + 1
        if key >= SPECIAL or len(self.keys) >= self.tabs[KEYS].cap:
            raise EditError('The roster has no room for more players.')
        self.keys[key] = (w, 0)
        self.keys_of.setdefault(w, []).append(key)
        self._keys_changed = True
        return key

    def leave(self, w):
        """Take him off his club: his row goes, he is a free agent the game lists."""
        row = self.club_row(w)
        if row is not None and self.league(self.club(w)).roster_rules:
            key = row['XSWT']
            self._drop_row(row)
        else:
            key = None
        self.set_bio(w, 'dXSB', 0)
        self.set_bio(w, 'dbBW', 0)
        self.list_free(w, key)

    def list_free(self, w, key=None):
        """Put him on the game's list of free agents."""
        if key is None:
            if any(k in self.free for k in self.keys_of.get(w, ())):
                return                      # he is on it
            loose = [k for k in self.keys_of.get(w, ()) if k not in self.row_of_key]
            key = loose[0] if loose else self._new_key(w)
        if len(self.free) >= self.tabs[FREE].cap:
            raise EditError('The list of free agents is full.')
        self.free.add(key)
        self._free_changed = True

    def join(self, w, number, owner=None):
        """Put a free agent on a club, as a scratch at the end of its rows."""
        rows = self.teams.setdefault(number, [])
        if len(rows) >= ROW_LIMIT:
            raise EditError(f'{self.team_name(number)} is full: a team has at most {ROW_LIMIT} players.')
        loose = [k for k in self.keys_of.get(w, ()) if k not in self.row_of_key]
        key = next((k for k in loose if k in self.free), None) or (loose[0] if loose else self._new_key(w))
        self.free.difference_update(self.keys_of[w])
        self._free_changed = True
        row = Row(0, self.row_fields)
        row['XSWT'], row['dXSB'] = key, number - 1
        row['sVRt'], row['QgFs'] = self.bio(w, 'sVRt'), self.rating(w, 'QgFs')
        rows.append(row)
        self.row_of_key[key] = row
        self.set_bio(w, 'dXSB', number)
        self.set_bio(w, 'dbBW', self.owner(number) if owner is None else owner)
        self._moved = True

    def swap(self, a, b):
        """Two players of two clubs take each other's row: line spots stay with the row, letters go."""
        ra, rb, ta, tb = self.club_row(a), self.club_row(b), self.club(a), self.club(b)
        oa, ob = self.bio(a, 'dbBW'), self.bio(b, 'dbBW')
        ra['XSWT'], rb['XSWT'] = rb['XSWT'], ra['XSWT']
        self.row_of_key[ra['XSWT']], self.row_of_key[rb['XSWT']] = ra, rb
        for w, row, team, owner in ((a, rb, tb, ob), (b, ra, ta, oa)):
            row['sVRt'], row['QgFs'], row['mCcl'] = self.bio(w, 'sVRt'), self.rating(w, 'QgFs'), 0
            self.set_bio(w, 'dXSB', team)
            self.set_bio(w, 'dbBW', owner)

    def set_number(self, w, n):
        self.set_bio(w, 'sVRt', n)
        row = self.club_row(w)
        if row is not None:
            row['sVRt'] = n

    def set_style(self, w, style):
        self.set_rating(w, 'QgFs', style)
        for key in self.keys_of.get(w, ()):
            if key in self.row_of_key:
                self.row_of_key[key]['QgFs'] = style

    def worn(self, number, but=None):
        """{jersey number: player id} on a club."""
        return {self.bio(w, 'sVRt'): w for w in self.members(number) if w != but}

    def free_number(self, number, w):
        """His number when nobody on the club wears it, else a free one."""
        worn, own = self.worn(number, but=w), self.bio(w, 'sVRt')
        if 1 <= own <= 99 and own not in worn:
            return own
        return next(n for n in (*range(40, 99), *range(10, 40), *range(1, 10)) if n not in worn)

    # --- new players
    def _ids(self, table):
        """The player ids of a table's rows, in order."""
        if table not in self._id_lists:
            self._id_lists[table] = [self.get(table, r, 'wBIz') for r in range(self.tabs[table].n)]
        return self._id_lists[table]

    def gear_row(self, w):
        """(table, row) of his equipment."""
        table = GEAR[self.rated[w][0]]
        return table, self._ids(table).index(w)

    def templates(self, position):
        """[(overall, right-handed, id)] of the club players a new player can be made from."""
        if position not in self._templates:
            self._templates[position] = [
                (self.overall(w), self.bio(w, 'GRkp') == 1, w) for w in self.named()
                if w in self.rated and self.position(w) == position and self.league(self.club(w)).roster_rules]
        return self._templates[position]

    def _insert(self, table, raw, key):
        """Add a row where its player id belongs (at the end of a table that is not sorted)."""
        T = self.tabs[table]
        if T.rec_cnt >= T.cap:
            raise EditError('The roster has no room for more players.')
        ids = self._ids(table)
        at = bisect.bisect(ids, key) if ids == sorted(ids) else len(ids)
        a, end = T.rec0 + at * T.rs, T.rec0 + T.rec_cnt * T.rs
        self.db[a:end + T.rs] = bytes(raw) + self.db[a:end]
        self._count(table, T.rec_cnt + 1)
        self.d.put(T, self.fields[table], at, 'wBIz', key)
        ids.insert(at, key)

    def _count(self, table, n):
        T = self.tabs[table]
        T.rec_cnt = n
        struct.pack_into('<H', self.db, T.t + 22, n)

    def clone(self, template):
        """A new player with `template`'s body, ratings and equipment: a free agent without a key. Returns his id."""
        if self._used is None:
            self._used = {self.get(t, r, 'wBIz') for t, f in self.fields.items() if 'wBIz' in f
                          for r in range(self.tabs[t].n)} | {w for w, _kind in self.keys.values()}
            self._art = max(self.bio(p, 'oazN') for p in self.at)
        w = next((x for x in range(56999, 40000, -1) if x not in self._used), None)
        art = self._art + 1
        if w is None or art > 0xFFFF:
            raise EditError('The roster has no room for more players.')
        table, _r = self.rated[template]
        for t in (BIO, table, GEAR[table]):
            T, ids = self.tabs[t], self._ids(t)
            a = T.rec0 + ids.index(template) * T.rs
            self._insert(t, self.db[a:a + T.rs], w)
        self._used.add(w)
        self._art = art
        self.at = {p: i for i, p in enumerate(self._ids(BIO))}
        for t in (SKATER, GOALIE):
            if t == table:
                self.rated.update({p: (t, i) for i, p in enumerate(self._ids(t))})
        for tag in ('oazN', 'lOnr'):
            self.set_bio(w, tag, art)
        return w

    # --- back into the database
    def _rewrite(self, table, rows):
        T = self.tabs[table]
        if len(rows) > T.cap:
            raise EditError('The roster has no room for more players.')
        old = T.rec_cnt
        raw = b''.join(rows) + bytes(T.rs) * max(0, old - len(rows))
        self.db[T.rec0:T.rec0 + len(raw)] = raw
        self._count(table, len(rows))

    def _packed(self, table, values):
        v = 0
        for tag, x in values.items():
            _t, _k, off, _bits = self.fields[table][tag]
            v |= x << off
        return v.to_bytes(self.tabs[table].rs, 'little')

    def flush(self):
        """Write what changed of the rows, keys and free agents."""
        e = self.tabs[ROWS]
        if self._moved:
            rows = []
            for number in sorted(self.teams):
                for i, row in enumerate(self.teams[number]):
                    row['toWX'] = ROW_LIMIT * (number - 1) + i
                    row.at = len(rows)
                    rows.append(row.v.to_bytes(e.rs, 'little'))
            self._rewrite(ROWS, rows)
        else:
            for rows in self.teams.values():
                for row in rows:
                    a = e.rec0 + row.at * e.rs
                    self.db[a:a + e.rs] = row.v.to_bytes(e.rs, 'little')
        if self._free_changed:
            self._rewrite(FREE, [self._packed(FREE, {'XSWT': k}) for k in sorted(self.free)])
        if self._keys_changed:
            self._rewrite(KEYS, [self._packed(KEYS, {'vfEq': k, 'ykFq': w, 'RREB': kind})
                                 for k, (w, kind) in sorted(self.keys.items())])
        self._moved = self._keys_changed = self._free_changed = False
