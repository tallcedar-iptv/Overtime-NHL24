"""Team moves + game lineups on top of gui/model.Model (Stage 2.2 / 2.4 building blocks).

Roster-row facts (eGlu): a team's NHL block = rows with dXSB == team0 and toWX > 0 (plus Anaheim's slot 0, row 0, whose toWX is 0: rostermod.is_roster_row). Each row holds a ZBac key (XSWT) that belongs
to one player, a jersey number (sVRt), a row class QgFs (F 5-10, D/G 1-4), a 'dressed' bit and ~94 one-bit slot columns (line, power play,
penalty kill, ...). In every well-formed team each slot column is held by exactly ONE row; a lineup is therefore a re-dealing of the team's
slot bundles over its dressed rows (the way `lines.autolines` does it).
"""
import collections
from . import sync
from . import leagues
from .rostermod import is_roster_row

def group(pos): return 'G' if pos == 'G' else ('D' if pos in ('LD', 'RD') else 'F')

class Team:
    def __init__(self, m, tri):
        self.m = m; self.d = m.d; self.E = m.d.E; self.t = tri if isinstance(tri, int) else sync.TRI_TEAM0[tri]; self.tri = tri     # tri may also be a team0 index (AHL teams)
        self.bits = [f[0] for f in self.E.fields if f[3] == 1]; self.on = self.bits[66]; self.slots = [b for b in self.bits if b != self.on]
    def g(self, r, tag): return self.d.get(self.E, self.d.ef, r, tag)
    def p(self, r, tag, v): self.d.put(self.E, self.d.ef, r, tag, v)
    def rows(self, t=None):
        t = self.t if t is None else t
        return [r for r in range(self.E.n) if self.g(r, 'dXSB') == t and is_roster_row(self.d, r)]
    def row_of(self, i, t=None):
        t = self.t if t is None else t
        rs = [r for r in self.d.roster_row(i, t) if is_roster_row(self.d, r) and self.g(r, 'dXSB') == t]
        return rs[0] if len(rs) == 1 else None
    def flags(self, r): return [b for b in self.slots if self.g(r, b)]
    def set_flags(self, r, fl):
        s = set(fl)
        for b in self.slots: self.p(r, b, 1 if b in s else 0)
    def pos(self, i): return self.m.summary(i)['pos']
    def name(self, i): f, l = self.m.names[i]; return f'{f} {l}'

def swap_rows(tm, a, b):
    """Player a (on `tm`'s NHL block) and player b (on another team's roster row) trade roster rows (and teams)."""
    d = tm.d; E = d.E
    ra = tm.row_of(a); tb = d.player_get(b, 'dXSB') - 1; rb = tm.row_of(b, tb)
    assert ra is not None and rb is not None, (tm.name(a), tm.name(b), ra, rb)
    ka, kb = tm.g(ra, 'XSWT'), tm.g(rb, 'XSWT'); ta = (d.player_get(a, 'dXSB'), d.player_get(a, 'dbBW')); tbb = (d.player_get(b, 'dXSB'), d.player_get(b, 'dbBW'))
    tm.p(ra, 'XSWT', kb); tm.p(rb, 'XSWT', ka)
    tm.p(ra, 'sVRt', d.player_get(b, 'sVRt')); tm.p(rb, 'sVRt', d.player_get(a, 'sVRt'))
    d.player_put(b, 'dXSB', ta[0]); d.player_put(b, 'dbBW', ta[1])
    d.player_put(a, 'dXSB', tbb[0]); d.player_put(a, 'dbBW', tbb[1])
    d._maps = None
    return ra

def remap_in(tm, incoming, victim, parent=None):
    """Free agent `incoming` (no roster record of his own) takes over `victim`'s ZBac key and row; victim is released (free agent)."""
    d = tm.d; L = d.L
    r = tm.row_of(victim); assert r is not None
    k = tm.g(r, 'XSWT')
    zrow = {}
    for zi in range(L.rec_cnt): zrow.setdefault(d.get(L, d.lf, zi, 'vfEq'), zi)
    d.put(L, d.lf, zrow[k], 'ykFq', d.player_get(incoming, 'wBIz'))
    d.player_put(incoming, 'dXSB', tm.t + 1); d.player_put(incoming, 'dbBW', tm.t + 1 if parent is None else parent)
    d.player_put(victim, 'dXSB', 0); d.player_put(victim, 'dbBW', 0)
    tm.p(r, 'sVRt', d.player_get(incoming, 'sVRt'))
    d._maps = None
    return r

def column_stats(m, skip_team0):
    """Per slot column: mean overall and position counts of its holders in all other teams' dressed rows."""
    tm0 = Team(m, 'ANA'); d = m.d; E = d.E
    ovr = collections.defaultdict(list); pc = collections.defaultdict(collections.Counter); holders = collections.Counter()
    w2k, _ = d.maps()
    occ = {}
    for i in range(d.P.n):
        t = d.player_get(i, 'dXSB')
        if 1 <= t <= 32 and t - 1 != skip_team0:
            r = tm0.row_of(i, t - 1)
            if r is not None: occ[r] = i
    for r, i in occ.items():
        s = m.summary(i)
        for b in tm0.flags(r):
            ovr[b].append(s.get('ovr', 0)); pc[b][s['pos']] += 1
    return ovr, pc

from . import slotmap

# Every slot column of the roster, decoded (see slotmap.py). MODES[key] = (label, slot names, column tags in slot order).
MODE = {k: (label, slots, tags) for k, label, slots, tags in slotmap.MODES}
MODE_ORDER = [k for k, _, _, _ in slotmap.MODES]
G_TAGS = slotmap.G_TAGS
F_TAGS = list(MODE['EVF'][2])           # [L1 LW, L1 C, L1 RW, L2 LW, ...] same order as the F list
D_TAGS = list(MODE['EVD'][2])           # [pair 1 LD, pair 1 RD, ...]
ALL_TAGS = [t for k in MODE_ORDER for t in MODE[k][2]] + list(G_TAGS) + list(slotmap.OTHER_TAGS)

def _held(tm):
    """tag -> rows holding it, for every slot column in ALL_TAGS."""
    held = {}
    for r in tm.rows():
        for b in tm.flags(r):
            if b in ALL_TAGS: held.setdefault(b, []).append(r)
    return held

def bad_columns(tm):
    """Slot columns that make the team unreadable: {tag: number of holders}. A visible column (even strength, special teams,
    goalies) must be held by exactly one row. The hidden OTHER_TAGS columns may be held by nobody (a team that never had them,
    e.g. RC5 MTL) but not by several rows. Empty dict = readable."""
    held = _held(tm); hidden = set(slotmap.OTHER_TAGS)
    return {b: len(held.get(b, [])) for b in ALL_TAGS
            if len(held.get(b, [])) != 1 and not (b in hidden and b not in held)}

def _tag_rows(tm):
    """tag -> row for every slot column that is held, or None when a visible column is not held exactly once (see bad_columns).
    Hidden columns nobody holds are left out of the map; set_all leaves them untouched (fix-lines-hidden-columns)."""
    if bad_columns(tm): return None
    return {b: v[0] for b, v in _held(tm).items()}

_POS_NAME = {'C': 'centre', 'LW': 'left wing', 'RW': 'right wing', 'LD': 'left D', 'RD': 'right D'}

def slot_name(tag):
    """Readable name of a slot column (slotmap.py), e.g. 'Line 2 centre', 'Power play, line 1: left wing', 'Starting goalie'."""
    for k, label, slots, tags in slotmap.MODES:
        if tag in tags:
            s = slots[tags.index(tag)]
            if k == 'EVF': return 'Line %s %s' % (s[1], _POS_NAME[s[2:]])            # 'L2C'
            if k == 'EVD': return 'Defence pair %s %s' % (s[1], _POS_NAME[s[2:]])    # 'P1LD'
            if k == 'XA': return 'Extra attacker %s' % s
            if k == 'SO': return 'Shootout shooter %s' % s
            return '%s: %s' % (label, _POS_NAME.get(s, s))
    if tag in slotmap.G_TAGS: return ('Starting goalie', 'Backup goalie')[list(slotmap.G_TAGS).index(tag)]
    return 'hidden slot %s (no game screen shows it)' % tag

def _names(xs, cap=8):
    xs = list(xs)
    s = ', '.join(xs[:cap])
    return s + (' and %d more' % (len(xs) - cap) if len(xs) > cap else '')

def describe_bad(holders, who):
    """Plain-words account of slot columns that make a team unreadable. holders = {tag: [rows holding it]} for the bad tags
    (no row, or two or more rows); who(row) = the name of the player on that row, or None for an empty row.
    -> [(message, [slot names])]: one entry for the spots nobody holds, one for the spots held twice."""
    out = []
    spots = lambda n: '%d line spot%s' % (n, ' is' if n == 1 else 's are')
    order = [t for t in ALL_TAGS if t in holders]
    none = [t for t in order if not holders[t]]
    if none:
        out.append(('%s held by nobody, so the game has no player there' % spots(len(none)), [slot_name(t) for t in none]))
    dup = [t for t in order if len(holders[t]) > 1]
    if dup:
        label = lambda r: who(r) or 'an empty roster row'
        r0, n0 = collections.Counter(r for t in dup for r in set(holders[t])).most_common(1)[0]
        if n0 == len(dup) > 1:
            # one row is in every pair: it holds a second copy of spots the team's other rows hold too
            others = sorted({label(r) for t in dup for r in holders[t] if r != r0})
            row = ("%s's roster row" % who(r0)) if who(r0) else 'An empty roster row'
            out.append(('%s has a copy of %d of this team\'s line spots, so each of them is claimed twice. '
                        'The team\'s own players hold them too: %s' % (row, len(dup), _names(others)), [slot_name(t) for t in dup]))
        else:
            out.append(('%s held by two or more players at once' % spots(len(dup)),
                        ['%s (%s)' % (slot_name(t), ' and '.join(label(r) for r in holders[t])) for t in dup]))
    return out

def _row_players(m, rows):
    """{row: player id or None} for roster rows, by the row's ZBac key (XSWT -> vfEq -> ykFq -> wBIz; the first ZBac row
    of a key wins, as in the lines check). A row can belong to a player of another team (Ottawa's extra row is
    Rasmus Ekstrom's), so this does not look at the player's team."""
    d = m.d; L = d.L
    want = {r: d.get(d.E, d.ef, r, 'XSWT') for r in rows}
    k2w = {}
    for z in range(L.n):
        k = d.get(L, d.lf, z, 'vfEq')
        if k in want.values() and k not in k2w: k2w[k] = d.get(L, d.lf, z, 'ykFq')
    ws = set(k2w.values()); w2p = {}
    for i in range(d.P.n):
        w = d.player_get(i, 'wBIz')
        if w in ws: w2p.setdefault(w, i)
    return {r: w2p.get(k2w.get(k)) for r, k in want.items()}

def explain_unreadable(m, tri):
    """Human-readable reason read_all() would return None for this team, or '' when it is readable."""
    tm = Team(m, tri)
    bad = bad_columns(tm)
    if not bad: return ''
    held = _held(tm)
    who = _row_players(m, {r for b in bad for r in held.get(b, [])})
    parts = describe_bad({b: held.get(b, []) for b in bad}, lambda r: tm.name(who[r]) if who.get(r) is not None else None)
    return '; '.join('%s: %s' % (msg, ', '.join(slots)) for msg, slots in parts)
def _who(m, tm):
    """{row: player id} for the team's rows. Club teams (the leagues with roster rules): the team's own players
    (dXSB = team), each on his one row. Leagues whose rows hold players of other clubs (national, classic, issue 98):
    read from the rows themselves (_row_players), since Team Canada's players belong to NHL clubs and the own-player
    lookup finds none of them. A row whose key resolves to game id 0 (no game id) has no player."""
    lg = leagues.league_of(tm.t + 1)
    if lg is not None and lg.lines_from_rows:
        rows = tm.rows()
        return {r: p for r, p in _row_players(m, rows).items() if p is not None and m.d.player_get(p, 'wBIz') != 0}
    who = {}
    for i in range(m.d.P.n):
        if m.d.player_get(i, 'dXSB') == tm.t + 1:
            r = tm.row_of(i)
            if r is not None: who[r] = i
    return who

def read_all(m, tri):
    """Every lineup of the team as the game shows it: {mode: [player id per slot]} for all modes in MODE_ORDER plus 'G' =
    [starter, backup]; None when the slot columns are not in a readable state."""
    tm = Team(m, tri); tr = _tag_rows(tm)
    if tr is None: return None
    who = _who(m, tm); out = {}
    for k in MODE_ORDER: out[k] = [who.get(tr[t]) for t in MODE[k][2]]
    out['G'] = [who.get(tr[t]) for t in G_TAGS]
    return out

def read_lines(m, tri):
    """{'F': 12 ids [LW1,C1,RW1,...], 'D': 6 ids [L1,R1,L2,R2,L3,R3], 'G': [starter, backup]} or None."""
    a = read_all(m, tri)
    if a is None or None in a['EVF'] + a['EVD'] + a['G']: return None
    return {'F': a['EVF'], 'D': a['EVD'], 'G': a['G']}

def set_all(m, tri, F, D, G, special=None, log=print):
    """Even strength F (12) / D (6) / G (2) plus any other lineup in `special` = {mode: [player id per slot]}.
    Players keep the power-play / penalty-kill / extra roles they already have; a player who stops dressing hands his roles to the
    player who takes his even-strength slot. Everyone not in F + D + G becomes a scratch. Returns None when the team's columns
    are not in a readable state (nothing is changed then)."""
    special = special or {}
    tm = Team(m, tri); tr = _tag_rows(tm)
    if tr is None: return None
    dressed = F + D + G
    if len(dressed) != 20 or len(set(dressed)) != 20: raise ValueError('pick 12 different forwards, 6 defencemen and 2 goalies')
    rowp = {}
    for i in dressed:
        r = tm.row_of(i)
        if r is None: return None
        rowp[i] = r
    who = _who(m, tm); old_row = dict(tr)
    new = {}                                                         # tag -> player id
    for tags, ids in ((F_TAGS, F), (D_TAGS, D), (list(G_TAGS), G)):
        for t, i in zip(tags, ids): new[t] = i
    # who takes over from a player that stops dressing: whoever now holds his old even-strength slot
    heir = {}
    for tags, ids in ((F_TAGS, F), (D_TAGS, D), (list(G_TAGS), G)):
        for t, i in zip(tags, ids):
            old = who.get(old_row[t])
            if old is not None and old not in dressed and old not in heir: heir[old] = i
    for k in MODE_ORDER:
        if k in ('EVF', 'EVD'): continue
        tags = MODE[k][2]; ids = special.get(k)
        if ids is not None:
            if len(ids) != len(tags): raise ValueError('%s needs %d players' % (k, len(tags)))
            for t, i in zip(tags, ids):
                if i is None: continue                                # left to whoever takes over
                if i not in rowp: raise ValueError('%s: a player is not one of the 20 dressed players' % MODE[k][0])
                new[t] = i
    rest = [t for t in ALL_TAGS if t not in new]                      # roles nobody asked to change
    for t in rest:
        if t not in old_row: continue                                 # hidden column nobody holds: stays unheld
        old = who.get(old_row[t])
        if old in rowp: new[t] = old
        elif old in heir: new[t] = heir[old]
        else:                                                         # holder left and had no even-strength slot: best dressed player of the same kind
            g = group(m.summary(old)['pos']) if old is not None else 'F'
            cand = [i for i in dressed if group(m.summary(i)['pos']) == g] or dressed
            new[t] = max(cand, key=lambda i: m.summary(i).get('ovr', 0))
    for r in tm.rows():
        tm.set_flags(r, []); tm.p(r, tm.on, 0)
    byrow = {}
    for t, i in new.items(): byrow.setdefault(rowp[i], []).append(t)
    for r, tags in byrow.items(): tm.set_flags(r, tags)
    for i in dressed: tm.p(rowp[i], tm.on, 1)
    return new

def set_lineup(m, tri, F, D, G, log=print, special=None):
    """F = 12 players [LW1,C1,RW1,LW2,...], D = 6 [L1,R1,L2,R2,L3,R3], G = [starter, backup] (player ids, all must already be on the team's rows).
    Everyone else on the team becomes a spare (not dressed, no slot columns)."""
    tm = Team(m, tri); d = m.d
    assert len(F) == 12 and len(D) == 6 and len(G) == 2 and len(set(F + D + G)) == 20
    exact = set_all(m, tri, F, D, G, special, log)
    if exact is not None: return exact
    if special: raise ValueError("this team's slot columns are not in a readable state, so power-play / penalty-kill lines cannot be edited")
    log('  slot columns not in the expected state: using the statistical line deal instead')
    rowp = {}
    for i in F + D + G:
        r = tm.row_of(i); assert r is not None, f'{tm.name(i)} has no roster row on {tri}'; rowp[i] = r
    ovr, pc = column_stats(m, tm.t)
    # bundles currently in use on this team, by class of their holder
    pool = {'F': [], 'D': [], 'G': []}
    held = set(); NEED = {'F': 12, 'D': 6, 'G': 2}
    for r in tm.rows(): held.update(tm.flags(r))
    # missing columns (held by nobody here, by exactly one row in almost every other team)
    missing = []
    for b in tm.slots:
        if b in held: continue
        n = sum(1 for t in range(32) if t != tm.t and sum(tm.g(r, b) for r in tm.rows(t)) == 1)
        if n >= 30: missing.append(b)
    def cls_of_cols(cols):
        c = collections.Counter()
        for b in cols:
            for pos, n in pc[b].items(): c[group(pos)] += n
        return c.most_common(1)[0][0] if c else 'F'
    def stat(cols):
        mean = sum(sum(ovr[b]) / max(1, len(ovr[b])) for b in cols) / max(1, len(cols))
        tot = collections.Counter()
        for b in cols:
            for pos, n in pc[b].items(): tot[pos] += n
        c = tot['C'] / max(1, sum(tot[p] for p in ('C', 'LW', 'RW')))
        lw = tot['LW'] / max(1, tot['LW'] + tot['RW']); ld = tot['LD'] / max(1, tot['LD'] + tot['RD'])
        return mean, c, lw, ld
    for r in tm.rows():
        fl = tm.flags(r)
        if fl: pool[cls_of_cols(fl)].append(list(fl))
    for c in pool:                                     # more bundles than lineup places (e.g. an injured player still holding slots): merge the least important ones
        while len(pool[c]) > NEED[c]:
            pool[c].sort(key=lambda fl: stat(fl)[0]); a = pool[c].pop(0); pool[c][0].extend(a)
    # unheld columns: by class; a class that is short of a bundle gets a new one, otherwise they join its least important bundle
    bycls = collections.defaultdict(list)
    for b in missing: bycls[cls_of_cols([b])].append(b)
    for c, cols in bycls.items():
        if len(pool[c]) < NEED[c]: pool[c].append(cols); log(f'  new slot bundle for {c}: {len(cols)} columns nobody held')
        else:
            lo = min(pool[c], key=lambda fl: stat(fl)[0]); lo.extend(cols); log(f'  {len(cols)} unheld {c} slot columns added to the least important {c} bundle')
    log(f'  bundles: F {len(pool["F"])} D {len(pool["D"])} G {len(pool["G"])}')
    if tuple(len(pool[k]) for k in 'FDG') != (12, 6, 2): raise ValueError('unexpected bundle counts %s' % [len(pool[k]) for k in 'FDG'])
    assign = {}
    st = [(stat(b), b) for b in pool['F']]
    st.sort(key=lambda x: -x[0][1]); cs = sorted(st[:4], key=lambda x: -x[0][0]); ws = sorted(st[4:], key=lambda x: -x[0][0])
    for k in range(4):
        pair = sorted(ws[2 * k:2 * k + 2], key=lambda x: -x[0][2])      # higher left-wing share = LW
        assign[F[3 * k]] = pair[0][1]; assign[F[3 * k + 1]] = cs[k][1]; assign[F[3 * k + 2]] = pair[1][1]
    ds = sorted([(stat(b), b) for b in pool['D']], key=lambda x: -x[0][0])
    for k in range(3):
        pair = sorted(ds[2 * k:2 * k + 2], key=lambda x: -x[0][3])      # higher left-D share = left D
        assign[D[2 * k]] = pair[0][1]; assign[D[2 * k + 1]] = pair[1][1]
    gs = sorted([(stat(b), b) for b in pool['G']], key=lambda x: -x[0][0])
    assign[G[0]] = gs[0][1]; assign[G[1]] = gs[1][1]
    # write: spares first (clear), then lineup
    for r in tm.rows():
        tm.set_flags(r, []); tm.p(r, tm.on, 0)
    for i, fl in assign.items():
        r = rowp[i]; tm.set_flags(r, fl); tm.p(r, tm.on, 1)
    return assign

def check_team(m, tri):
    """Problems for one team: slot columns not held exactly once, dressed counts."""
    tm = Team(m, tri); d = m.d; bad = []
    rows = tm.rows()
    for b in tm.slots:
        n = sum(tm.g(r, b) for r in rows)
        if n == 0 and b in slotmap.OTHER_TAGS: continue                # hidden column nobody holds: tolerated, same rule as _tag_rows
        if n != 1: bad.append(f'column {b} held {n}x')
    dressed = [r for r in rows if tm.g(r, tm.on)]
    if len(dressed) != 20: bad.append(f'{len(dressed)} dressed rows')
    return bad


def claim_empty_row(tm, incoming, row):
    """A roster row nobody occupies: give its ZBac key to `incoming`."""
    d = tm.d; L = d.L; k = tm.g(row, 'XSWT')
    zrow = {}
    for zi in range(L.rec_cnt): zrow.setdefault(d.get(L, d.lf, zi, 'vfEq'), zi)
    d.put(L, d.lf, zrow[k], 'ykFq', d.player_get(incoming, 'wBIz'))
    d.player_put(incoming, 'dXSB', tm.t + 1); d.player_put(incoming, 'dbBW', tm.t + 1)
    tm.p(row, 'sVRt', d.player_get(incoming, 'sVRt')); d._maps = None
    return row

def consistency(m):
    """[(team0, row, problem)] for NHL blocks: each row must have exactly one occupant whose team is that team."""
    blocks, occ, norow, on, slots = m._roster_index(); out = []
    for t in range(32):
        for r in blocks[t]:
            ps = occ.get(r) or []
            if len(ps) != 1: out.append((t, r, f'{len(ps)} occupants'))
            elif m.d.player_get(ps[0], 'dXSB') != t + 1: out.append((t, r, 'occupant team %d' % m.d.player_get(ps[0], 'dXSB')))
    return out
