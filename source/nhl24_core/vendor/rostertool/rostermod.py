"""Helpers to edit a decoded NHL 24 DB (bytearray) - players, jerseys, team moves."""
import re
import struct
from .edb import load_by_tag, intfields

#: the first run of these bytes (3 or more) in a kOtt record is the team name: ASCII text plus the UTF-8 high
#: bytes ('Qu\xc3\xa9bec'). Every record starts with a 2-byte value that is not part of the name, hence the minimum.
_NAME_RUN = re.compile(rb'[\x20-\x7e\x80-\xff]{3,}')

class DB:
    def __init__(self, db):
        self.db = db
        self.tabs = load_by_tag(bytes(db))
        self.P = self.tabs['ubPc']; self.L = self.tabs['ZBac']; self.E = self.tabs['eGlu']
        self.pf = {f[0]: f for f in self.P.fields}
        self.lf = {f[0]: f for f in self.L.fields}
        self.ef = {f[0]: f for f in self.E.fields}
        self._maps = None
        self.journal = None     # optional GUI journal observer (issue #23); None in CLI scripts
    # ---- raw field access
    def get(self, T, fmap, i, tag):
        f = fmap[tag]; off = T.rec0 + i * T.rs
        v = int.from_bytes(self.db[off:off+T.rs], 'little')
        return (v >> f[2]) & ((1 << f[3]) - 1)
    def put(self, T, fmap, i, tag, x):
        f = fmap[tag]; off = T.rec0 + i * T.rs
        v = int.from_bytes(self.db[off:off+T.rs], 'little')
        old = (v >> f[2]) & ((1 << f[3]) - 1)
        assert 0 <= x < (1 << f[3]), (tag, x)
        if old != x:
            if self.journal is not None:
                self.journal.note(T.tag, i, tag, old, x)
            m = ((1 << f[3]) - 1) << f[2]
            self.db[off:off+T.rs] = ((v & ~m) | (x << f[2])).to_bytes(T.rs, 'little')
    def player_get(self, i, tag): return self.get(self.P, self.pf, i, tag)
    def player_put(self, i, tag, x): self.put(self.P, self.pf, i, tag, x)
    def pstr(self, i, byte, n=25):
        off = self.P.rec0 + i * self.P.rs
        return bytes(self.db[off+byte:off+byte+n]).split(b'\0')[0].decode('latin1')
    def set_pstr(self, i, byte, n, s, clear_name_ids=True):
        off = self.P.rec0 + i * self.P.rs
        # Names are UTF-8 in the save (EA's "Noren" is b'Nor\xc3\xa9n'; readers decode latin1 and sync.fixm repairs it).
        # Cut whole characters only, so a 2-byte letter is never split at the end of the field.
        new = s.encode('utf-8')
        while len(new) > n - 1:
            s = s[:-1]; new = s.encode('utf-8')
        new = new.ljust(n, b'\0')
        cur = bytes(self.db[off+byte:off+byte+n])
        if new != cur and self.journal is not None:
            self.journal.note('ubPc', i, 'name@%d' % byte, cur, new, raw=True, off=byte, n=n)
        self.db[off+byte:off+byte+n] = new
        if clear_name_ids and byte in (51, 76):
            self.player_put(i, 'TBmW', 1)     # 1 = 'no recorded name / no photo' (the base roster never has 0; 0 makes the player screen draw no portrait at all)
            self.player_put(i, 'dXei', 0)
    def first(self, i): return self.pstr(i, 51)
    def last(self, i): return self.pstr(i, 76)
    def find(self, last, first=None):
        return [i for i in range(self.P.n) if self.last(i) == last and (first is None or self.first(i) == first)]
    # ---- roster rows
    def maps(self):
        if self._maps is None:
            w2k = {}
            for i in range(self.L.n):
                w2k.setdefault(self.get(self.L, self.lf, i, 'ykFq'), []).append(self.get(self.L, self.lf, i, 'vfEq'))
            k2rows = {}
            for i in range(self.E.n):
                k2rows.setdefault(self.get(self.E, self.ef, i, 'XSWT'), []).append(i)
            self._maps = (w2k, k2rows)
        return self._maps
    def roster_row(self, i, team0=None):
        """eGlu row index for player i on NHL-team block team0 (default: current team)."""
        w2k, k2rows = self.maps()
        if team0 is None: team0 = self.player_get(i, 'dXSB') - 1
        w = self.player_get(i, 'wBIz'); out = []
        for k in w2k.get(w, []):
            for r in k2rows.get(k, []):
                if self.get(self.E, self.ef, r, 'dXSB') == team0: out.append(r)
        return out

def team_names(db):
    """{team number: name} read from kOtt by the buDa field, never by record position (issue 98).

    kOtt stores each team's number in buDa (vfEq mirrors it), and the record order disagrees with it from
    team 97 up: position named team 320 "Russia" while buDa says Canada (the national team whose roster rows
    hold Crosby and McDavid). Team number = buDa + 1, the same dXSB = index + 1 rule the rest of the tool
    uses. Records with buDa = 0 are skipped except record 0, which is Anaheim (team 1): the other 46 are
    nameless or shell records. A number without a record (for example 97, 98, 277, 278, 316, 317) is absent,
    and callers show "Team N".

    The name is the first run of 3 or more printable bytes of the record - ASCII 0x20-0x7E plus the UTF-8 high
    bytes 0x80-0xFF - decoded as UTF-8, so accented clubs come out whole (Quebec, Frolunda and Munchen with their accents)
    instead of the fragments the old ASCII-only run left ('bec', 'lunda', 'nchen'). Leading replacement
    characters are trimmed."""
    K = db.tabs['kOtt']
    kf = {f[0]: f for f in K.fields}
    out = {}
    for k in range(K.n):
        num = db.get(K, kf, k, 'buDa') + 1
        if num == 1 and k != 0:
            continue                        # buDa = 0 shells; only record 0 is Anaheim
        m = _NAME_RUN.search(bytes(db.db[K.rec0 + k * K.rs:K.rec0 + (k + 1) * K.rs]))
        if m:
            name = m.group(0).decode('utf-8', 'replace').lstrip('\ufffd')
            if name:
                out.setdefault(num, name)
    return out

def is_roster_row(d, r):
    """True when eGlu row r is a real roster row (issue #97).

    A team's roster slots are numbered toWX = team0 * 40 + slot (tool/check.py
    enforces that range), and 0 marks an unused row. Anaheim is team0 0, so its
    first slot is legitimately toWX 0 and sits at row 0, the first row of the
    table (dressed, with a jersey number and line flags). A plain `toWX > 0`
    test therefore hid that row: its player showed up as "without a roster row"
    and Anaheim always had a warning. Rows of the dXSB == 0 pool further down
    the table also have toWX 0 but are unused, so only row 0 is accepted.
    """
    E = d.E
    if d.get(E, d.ef, r, 'toWX') > 0: return True
    return r == 0 and d.get(E, d.ef, r, 'dXSB') == 0

def swap_players(d, a, b):
    """Trade two players 1-for-1: each takes over the other's NHL roster row (lines, PP/PK slots, role)."""
    ra = d.roster_row(a); rb = d.roster_row(b)
    assert len(ra) == 1 and len(rb) == 1, (ra, rb)
    ra, rb = ra[0], rb[0]
    ta, tb = d.player_get(a, 'dXSB'), d.player_get(b, 'dXSB')
    ka = d.get(d.E, d.ef, ra, 'XSWT'); kb = d.get(d.E, d.ef, rb, 'XSWT')
    d.put(d.E, d.ef, ra, 'XSWT', kb); d.put(d.E, d.ef, rb, 'XSWT', ka)
    d.put(d.E, d.ef, ra, 'sVRt', d.player_get(b, 'sVRt')); d.put(d.E, d.ef, rb, 'sVRt', d.player_get(a, 'sVRt'))
    for p, t in ((a, tb), (b, ta)):
        d.player_put(p, 'dXSB', t); d.player_put(p, 'dbBW', t)
