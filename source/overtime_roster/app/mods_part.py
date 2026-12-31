"""Installing only the ticked types of a `.cimspkg`: the second half of an install by type.

The package is installed whole first, by the ordinary engine and with its ordinary backup. This step then points every
changed thing of an unticked type back at the original bytes, which a package leaves in place, and gives each game
database the art of the ticked types only. It adds bytes at the end of `.cas` files the package already changed and
rewrites `.toc` files whose whole original is in the backup, so Revert gives the stock files back exactly. New things of
an unticked type stay in the files, but nothing points at them. docs/CONTRACT.md "Mods".
"""
import collections
import hashlib
import math
import os
import struct

from . import durable, mods_scan, suite_bc, suite_common, suite_legacy, suite_texture
from . import suite_gen4b as g4
from .mods_engine import BUFF, SAFETY, Cancelled, _free_space, _gb, _replace
from .mods_pkg import ModsError
from .mods_scan import _loc, _norm
from .suite_common import SuiteError

MSG_CHANGED = 'The installed files are not the ones that were scanned. Scan the package again.'
MSG_PROOF = 'An unticked part did not come back to the original.'
SWAPPED = {'jerseys', 'arena', 'masks'}                  # art tables that must match the installed art, even with new rosters


def problem(scan, chosen):
    """'' when this choice can be installed, else the plain reason."""
    rows = {r['id']: r for r in scan['types']}
    chosen = set(chosen)
    if not rows:
        return ''                                    # nothing was recognised: the package goes in whole
    if not chosen & set(rows):
        return 'Tick at least one type to install.'
    for ident, row in rows.items():
        if row['locked'] and ident not in chosen:
            return f'{row["label"]} cannot be left out of this package: {row["locked"]}.'
    return ''


def is_whole(scan, chosen):
    return {r['id'] for r in scan['types']} <= set(chosen)


def skipped_files(scan, chosen):
    """Package files that are left out completely: loose files of an unticked type."""
    return {_norm(path) for path, kind in scan['plain'].items() if kind not in chosen}


def _hash_part(path, size, cancelled, digest=None):
    digest = digest or hashlib.sha256()
    with open(path, 'rb') as f:
        left = size
        while left > 0:
            if cancelled():
                raise Cancelled('Cancelled.')
            data = f.read(min(BUFF, left))
            if not data:
                raise ModsError(MSG_CHANGED)
            digest.update(data)
            left -= len(data)
    return digest


def _digest_of(path, size, cancelled, verified):
    """The SHA-256 of the installed file, ready to be continued: the one the install has just read back, while the file is
    as it was then (same size and time), else read now."""
    st = os.stat(path)
    seen = verified.get(os.path.normcase(os.path.abspath(path)))
    if seen and seen[:2] == (st.st_size, st.st_mtime_ns) and st.st_size == size:
        return seen[2].copy()
    return _hash_part(path, size, cancelled)


def _patch_manifest(raw, man, ref):
    """Puts one entry's original description back into a bundle manifest; no table moves."""
    n, kind, sha, a, b, meta = ref[2] - 1, ref[4], bytes.fromhex(ref[7]), ref[8], ref[9], ref[10]
    ebx, res, total = len(man.ebx), len(man.res), len(man.ebx) + len(man.res) + len(man.chunks)
    raw[36 + 20 * n:56 + 20 * n] = sha
    tables = 36 + 20 * total
    if kind == 'ebx':
        struct.pack_into('<I', raw, tables + 8 * n + 4, a)
    elif kind == 'res':
        k = n - ebx
        struct.pack_into('<I', raw, tables + 8 * ebx + 8 * k + 4, a)
        at = tables + 8 * ebx + 12 * res + 16 * k
        raw[at:at + 16] = bytes.fromhex(meta)
    else:
        k = n - ebx - res
        struct.pack_into('<II', raw, tables + 8 * ebx + 36 * res + 24 * k + 16, a, b)


def _same_but(walk, old, new, refs):
    """The rewritten manifest must be the package's in everything except the entries put back."""
    back = {ref[2]: ref for ref in refs}
    a, b = mods_scan._items(walk, old), mods_scan._items(walk, new)
    if len(a) != len(b) or old.chunk_meta != new.chunk_meta:
        raise ModsError(MSG_PROOF)
    for (kind, name, was, _e, n), (_k, name2, now, _e2, _n) in zip(a, b):
        want = dict(was)
        if n in back:
            ref = back[n]
            want['sha1'] = bytes.fromhex(ref[7])
            if kind == 'chunk':
                want.update(logical_offset=ref[8], logical_size=ref[9])
            else:
                want['original_size'] = ref[8]
                if kind == 'res':
                    want['meta'] = bytes.fromhex(ref[10])
        if name != name2 or want != now:
            raise ModsError(MSG_PROOF)


class _Plan:
    """Every byte the step will write, worked out before the first one is written."""

    def __init__(self, root, state, data_path, altered):
        self.root = os.path.abspath(root)
        self.data_path, self.altered = data_path, altered
        self.recs = {_norm(r['path']): r for r in state['entries']}
        self.tocs = {}                                   # rel -> bytearray
        self.adds = collections.defaultdict(list)        # cas -> [bytes or (cas, offset, size)]
        self.pending = collections.defaultdict(list)     # cas -> [(offset, size, bytes)] planned bytes
        self.next = {}
        self.copies = {}
        self.handles = g4.CasHandles(self.root)

    def toc(self, rel):
        if rel not in self.tocs:
            if _norm(rel) not in self.recs:
                raise ModsError(MSG_CHANGED)
            with open(g4._rel_abs(self.root, rel), 'rb') as f:
                self.tocs[rel] = bytearray(f.read())
        return self.tocs[rel]

    def cas(self, loc):
        return _norm(self.handles.resolve(*loc[:3]))

    def add(self, cas, what, size):
        rec = self.recs.get(cas)
        if rec is None or rec['action'] not in ('patch', 'add', 'put') or rec['mod_size'] < rec['stock_size']:
            raise ModsError(MSG_CHANGED)
        at = self.next.get(cas, rec['mod_size'])
        self.next[cas] = at + size
        if self.next[cas] > suite_common.CAS_LIMIT:
            raise ModsError(f'{rec["path"]} would grow past 4 GB, so this choice cannot be installed.')
        self.adds[cas].append(what)
        if isinstance(what, (bytes, bytearray)):
            self.pending[cas].append((at, size, bytes(what)))
        return at

    def original(self, loc):
        """The stock bytes at a stock location, also where the package wrote over them (then from the backup)."""
        data, rec = bytearray(self.read(loc)), self.recs.get(self.cas(loc))
        a, b = loc[3], loc[3] + loc[4]
        for off, length, pos in rec['saved'] if rec else ():
            start, end = max(a, off), min(b, off + length)
            if start < end:
                with open(self.data_path, 'rb') as f:
                    f.seek(pos + start - off)
                    part = f.read(end - start)
                if len(part) != end - start:
                    raise ModsError(MSG_PROOF)
                data[start - a:end - a] = part
        return bytes(data)

    def place(self, cas, was):
        """Where in `cas` the original of `was` is: its old place when it is still there, else a copy at the end."""
        key = self.cas(was)
        if key == cas and not any(was[3] < e and s < was[3] + was[4] for s, e in self.altered.get(key, ())):
            return was[3]
        if (cas, was) not in self.copies:
            self.copies[cas, was] = self.add(cas, was, was[4])
        return self.copies[cas, was]

    def read(self, loc):
        cas = self.cas(loc)
        for start, size, data in reversed(self.pending.get(cas, ())):
            if start <= loc[3] and loc[3] + loc[4] <= start + size:
                at = loc[3] - start
                return data[at:at + loc[4]]
        data = self.handles.read_path(g4._rel_abs(self.root, self.handles.resolve(*loc[:3])), loc[3], loc[4])
        if len(data) != loc[4]:
            raise ModsError(MSG_CHANGED)
        return data


def _databases(root, scan, chosen, oodle, plan, cancelled):
    """{loose file: bytes it must hold} for this choice."""
    out, stock = {}, {}
    for name, row in scan['legacy'].items():
        if cancelled():
            raise Cancelled('Cancelled.')
        db, ticked = row['type'] == 'rosters', row['type'] in chosen
        if 'loc' not in row or ticked and not (db and SWAPPED - chosen):
            continue
        key = tuple(row['loc'])
        if key not in stock:
            stock[key] = g4.ChunkBlocks.decode_or_raw(plan.original(key), oodle)
        old = stock[key][row['at']:row['at'] + row['size']]
        if hashlib.sha256(old).hexdigest() != row['sha256']:
            raise ModsError(MSG_PROOF)
        if db:
            new = suite_legacy.read_legacy(root, {}, name, oodle=oodle)
            old = mods_scan.art_db(new, old, SWAPPED - chosen) if ticked else mods_scan.art_db(old, new, chosen)
        out[name] = old
    return out


PORTRAIT_TOP = 22
PORTRAIT_OVERSIZE_MAX = 9          # owner: rows 1 to 9 are the oversized ones; 10 or more is normal framing
PORTRAIT_FORMATS = ('bc3', 'bc7')


def _first_visible_row(fmt, data, w, h):
    """First row with any alpha above zero in a tiled BC mip; None when fully empty."""
    block_bytes = suite_bc.BLOCK_BYTES[fmt]
    bw, bh = max(1, (w + 3) // 4), max(1, (h + 3) // 4)
    for by in range(bh):
        best = None
        for bx in range(bw):
            if bx * 4 >= w:
                break
            off = suite_bc.tiled_block_offset(bx, by, w, h, block_bytes)
            block = data[off:off + block_bytes]
            if fmt == 'bc3':
                alphas = suite_bc._decode_alpha_block(block[:8])
            else:
                px = suite_bc.decode_block(fmt, block)
                alphas = [px[i * 4 + 3] for i in range(16)]
            limit = min(4, w - bx * 4)
            for py in range(4):
                y = by * 4 + py
                if y >= h:
                    break
                if any(alphas[py * 4 + px_i] > 0 for px_i in range(limit)):
                    if best is None or y < best:
                        best = y
        if best is not None:
            return best
    return None


def _scale_portrait_rgba(rgba, w, h, s):
    """Scale around bottom centre by s with premultiplied-alpha bilinear sampling; outside is transparent."""
    inv = 1.0 / s
    cx = w / 2.0
    xmap = []
    for x in range(w):
        fx = cx + (x + 0.5 - cx) * inv - 0.5
        x0 = math.floor(fx)
        xmap.append((x0, x0 + 1, fx - x0))
    out = bytearray(w * h * 4)
    for y in range(h):
        fy = h + (y + 0.5 - h) * inv - 0.5
        y0 = math.floor(fy)
        wy = fy - y0
        y1 = y0 + 1
        for x, (x0, x1, wx) in enumerate(xmap):
            rpre = gpre = bpre = apre = 0.0
            for px, py, wt in ((x0, y0, (1.0 - wx) * (1.0 - wy)), (x1, y0, wx * (1.0 - wy)),
                               (x0, y1, (1.0 - wx) * wy), (x1, y1, wx * wy)):
                if wt <= 0.0 or px < 0 or px >= w or py < 0 or py >= h:
                    continue
                o = (py * w + px) * 4
                a = rgba[o + 3]
                if a:
                    wa = a * wt
                    rpre += rgba[o] * wa
                    gpre += rgba[o + 1] * wa
                    bpre += rgba[o + 2] * wa
                    apre += wa
            if apre > 0.0:
                o = (y * w + x) * 4
                out[o] = max(0, min(255, int(rpre / apre + 0.5)))
                out[o + 1] = max(0, min(255, int(gpre / apre + 0.5)))
                out[o + 2] = max(0, min(255, int(bpre / apre + 0.5)))
                out[o + 3] = max(0, min(255, int(apre + 0.5)))
    return bytes(out)


def _even_portrait_payload(fmt, payload, res):
    """New texture payload for an oversized uncut portrait, else None (cut-off or already fine)."""
    if fmt not in PORTRAIT_FORMATS or res.slices != 1 or res.height <= PORTRAIT_TOP:
        return None
    w, h = res.width, res.height
    if len(payload) != res.payload_size:
        return None
    first = _first_visible_row(fmt, payload[:res.mip_sizes[0]], w, h)
    if first is None or first <= 0 or first > PORTRAIT_OVERSIZE_MAX:
        return None
    s = (h - PORTRAIT_TOP) / float(h - first)
    out, off = [], 0
    try:
        for i, size in enumerate(res.mip_sizes):
            ww, hh = max(1, w >> i), max(1, h >> i)
            data = payload[off:off + size]
            off += size
            if len(data) != size:
                return None
            rgba = suite_bc.decode_image(fmt, data, ww, hh)
            scaled = _scale_portrait_rgba(rgba, ww, hh, s)
            out.append(suite_bc.encode_image(fmt, scaled, ww, hh))
    except SuiteError:
        return None
    return b''.join(out)


def leave_out(root, state, save, data_path, scan, chosen, *, oodle=None, say=None, cancelled=None, even_portraits=False):
    """Runs inside the engine's install, before the backup is marked installed: any error puts the stock files back."""
    say = say or (lambda text, progress=None, amount='': None)
    cancelled = cancelled or (lambda: False)
    chosen = set(chosen)
    why = problem(scan, chosen)
    if why:
        raise ModsError(why)
    if state['package']['manifest_sha256'] != scan['package']:
        raise ModsError(MSG_CHANGED)
    plan = _Plan(root, state, data_path, scan['altered'])
    try:
        _run(plan, state, save, scan, chosen, oodle, say, cancelled, even_portraits)
    except SuiteError as err:
        raise ModsError(str(err)) from err
    finally:
        plan.handles.close()


def _run(plan, state, save, scan, chosen, oodle, say, cancelled, even_portraits=False):
    root, tocs = plan.root, scan['tocs']
    say('Leaving out the unticked types...', -1)
    whole = is_whole(scan, chosen)
    wanted = {} if whole else _databases(root, scan, chosen, oodle, plan, cancelled)
    loose = suite_legacy.plan_legacy(root, {}, wanted, oodle=oodle, cancelled=cancelled) if wanted else None
    if loose:
        for rel, data in loose['toc_writes'].items():
            plan.toc(rel)[:] = data
        for rel, data in loose['appended']:                  # in the order plan_legacy numbered them
            plan.add(_norm(rel), data, len(data))

    # bundles: one new manifest each, with the original's entry put back
    groups = collections.defaultdict(list)
    for ref in scan['bundle_refs']:
        if ref[3] not in chosen:
            groups[ref[0], ref[1]].append(ref)
    manifests, proof = {}, []
    for (t, at), refs in sorted(groups.items()):
        if cancelled():
            raise Cancelled('Cancelled.')
        toc = plan.toc(tocs[t])
        walk = g4.walk_bundle_record(toc, at)
        raw = bytearray(plan.read(_loc(walk[0])))
        man = g4.Manifest.parse(raw)
        for ref in refs:
            entry, was = walk[ref[2]], tuple(ref[6])
            if _loc(entry) != tuple(ref[5]):
                raise ModsError(MSG_CHANGED)
            where = plan.place(plan.cas(ref[5]), was)
            struct.pack_into('>II', toc, entry['pair_pos'], where, was[4])
            _patch_manifest(raw, man, ref)
        cas, new = plan.cas(_loc(walk[0])), bytes(raw)
        _same_but(walk, man, g4.Manifest.parse(new), refs)
        if (cas, new) not in manifests:
            manifests[cas, new] = plan.add(cas, new, len(new))
        struct.pack_into('>II', toc, walk[0]['pair_pos'], manifests[cas, new], len(new))
        proof.append((tocs[t], at, refs))

    # bundles that stayed in place while the package wrote over them: each entry points at a copy of the original
    groups = collections.defaultdict(list)
    for ref in scan['raw_refs']:
        groups[ref[0], ref[1]].append(ref)
    raws = []
    for (t, at), refs in sorted(groups.items()):
        toc = plan.toc(tocs[t])
        walk = g4.walk_bundle_record(toc, at)
        for ref in refs:
            entry, was = walk[ref[2]], tuple(ref[4])
            if _loc(entry) != was:
                raise ModsError(MSG_CHANGED)
            struct.pack_into('>II', toc, entry['pair_pos'], plan.place(plan.cas(was), was), was[4])
        raws.append((tocs[t], at, refs))

    # chunk tables: the location becomes the stock one again
    raw_locs = {tuple(ref[4]) for ref in scan['raw_refs']}
    def restore_table(kind, now, was):
        return kind not in chosen or tuple(now) in raw_locs or tuple(was) in raw_locs
    tables = collections.defaultdict(dict)
    for t, pos, kind, now, was, sha in scan['table_refs']:
        if restore_table(kind, now, was):
            tables[t][pos] = tuple(now), tuple(was), sha
    for t, spots in tables.items():
        toc = plan.toc(tocs[t])
        view = g4.TocFile(toc, tocs[t])
        entries = view.entries()
        uses = collections.Counter(e['loc_pos'] for e in entries)
        listed = collections.Counter(p for t2, p, kind, now, was, _sha in scan['table_refs']
                                     if t2 == t and restore_table(kind, now, was))
        for pos, (now, was, _sha) in spots.items():
            if uses[pos] != listed[pos]:
                raise ModsError(MSG_CHANGED)              # shared with something that must keep the package's bytes
            view.check_location(pos, *now)
            back = was[:3] + (plan.place(plan.cas(was), was), was[4])
            view.repoint_to(pos, *back)
            spots[pos] = now, back, _sha
        toc[:] = view.data

    if even_portraits and 'portraits' in chosen:
        _even_portraits(plan, scan, tocs, oodle, say, cancelled)

    if plan.adds or plan.tocs:
        _commit(plan, save, say, cancelled)
        _prove(plan, proof, raws, tables, tocs, cancelled)
    if loose:
        loose['readback']()
    state['types'] = sorted(chosen)
    if whole:
        state.pop('split', None)
    else:
        state['split'] = True                            # the databases hold only the ticked types' art


def _even_portraits(plan, scan, tocs, oodle, say, cancelled):
    """Shrink oversized uncut portraits of the ticked type, repointing tables/manifests to planned CAS bytes."""
    descs = scan.get('portrait_refs') or []
    if not descs:
        return
    say('Evening out player portraits...', -1)
    ops = []
    for desc in descs:
        if cancelled():
            raise Cancelled('Cancelled.')
        try:
            res_bytes = g4.ChunkBlocks.decode_or_raw(plan.read(tuple(desc['res_loc'])), oodle)
            res = suite_texture.TextureRes.parse(res_bytes[:132], slot=desc.get('name', ''))
            fmt = suite_texture.format_of(res.format_byte, res.block_bytes)
            if res.slices != 1 or fmt not in PORTRAIT_FORMATS:
                continue
            refs = [(ref, tuple(ref['loc'])) for ref in desc.get('refs') or ()]
            if not refs:
                continue
            stored_by, raw_by = {}, {}
            for _ref, loc in refs:
                if loc in stored_by:
                    continue
                stored = plan.read(loc)
                stored_by[loc] = stored
                raw_by[loc] = g4.ChunkBlocks.decode_or_raw(stored, oodle)
            raw = next((r for r in raw_by.values() if len(r) == res.payload_size), None)
            if raw is None:
                continue
            new_raw = _even_portrait_payload(fmt, raw, res)
            if new_raw is None or new_raw == raw:
                continue
            ops.append((refs, stored_by, raw_by, raw, new_raw, len(new_raw)))
        except (SuiteError, OSError, ValueError, struct.error):
            continue
    if not ops:
        return
    views = {}

    def view_for(t):
        if t not in views:
            toc = plan.toc(tocs[t])
            views[t] = g4.TocFile(toc, tocs[t])
        return views[t]

    applied, loc_map = [], {}
    for refs, stored_by, raw_by, raw, new_raw, raw_len in ops:
        live = []
        for ref, loc in refs:
            try:
                if ref['kind'] == 'table':
                    view = view_for(ref['toc'])
                    view.check_location(ref['pos'], *loc)
                elif ref['kind'] == 'bundle':
                    toc = plan.toc(tocs[ref['toc']])
                    walk = g4.walk_bundle_record(toc, ref['at'])
                    if _loc(walk[ref['n']]) != loc:
                        continue
                else:
                    continue
            except (SuiteError, IndexError):
                continue
            live.append((ref, loc))
        if not live:
            continue
        new_locs, new_shas = {}, {}
        for ref, loc in live:
            if loc in new_locs or raw_by.get(loc) != raw:
                continue
            stored = stored_by[loc]
            try:
                if g4.ChunkBlocks.plausible_block_header(stored, 0):
                    new_stored = g4.ChunkBlocks.reencode_like(stored, new_raw, oodle=oodle)
                else:
                    new_stored = new_raw
            except SuiteError:
                continue
            sha = hashlib.sha1(new_stored).digest()
            key = (loc, sha)
            if key not in loc_map:
                cas = plan.cas(loc)
                off = plan.add(cas, new_stored, len(new_stored))
                loc_map[key] = loc[:3] + (off, len(new_stored))
            new_locs[loc] = loc_map[key]
            new_shas[loc] = sha
        for ref, loc in live:
            if loc in new_locs:
                applied.append((ref, loc, new_locs[loc], raw_len, new_shas[loc]))
    if not applied:
        return

    touched = set()
    for ref, loc, new_loc, _raw_len, _sha in applied:
        if ref['kind'] != 'table':
            continue
        try:
            view = view_for(ref['toc'])
            view.check_location(ref['pos'], *loc)
            view.repoint_to(ref['pos'], *new_loc)
            touched.add(ref['toc'])
        except SuiteError:
            pass
    for t in touched:
        plan.toc(tocs[t])[:] = views[t].data

    hosts = collections.defaultdict(list)
    for ref, loc, new_loc, raw_len, sha in applied:
        if ref['kind'] == 'bundle':
            hosts[ref['toc'], ref['at']].append((ref['n'], loc, new_loc, raw_len, sha))
    for (t, at), items in sorted(hosts.items()):
        if cancelled():
            raise Cancelled('Cancelled.')
        toc = plan.toc(tocs[t])
        walk = g4.walk_bundle_record(toc, at)
        live_items = []
        for n, loc, new_loc, raw_len, sha in items:
            if n < len(walk) and _loc(walk[n]) == loc:
                live_items.append((n, walk[n], new_loc, raw_len, sha))
        if not live_items:
            continue
        man_loc = _loc(walk[0])
        raw_man = bytearray(plan.read(man_loc))
        man = g4.Manifest.parse(raw_man)
        total = len(man.ebx) + len(man.res) + len(man.chunks)
        tables_at = 36 + 20 * total
        for n, _entry, _new_loc, raw_len, sha in live_items:
            raw_man[36 + 20 * (n - 1):56 + 20 * (n - 1)] = sha
            k = n - 1 - len(man.ebx) - len(man.res)
            if 0 <= k < len(man.chunks):
                at_off = tables_at + 8 * len(man.ebx) + 36 * len(man.res) + 24 * k + 16
                struct.pack_into('<II', raw_man, at_off, man.chunks[k]['logical_offset'], raw_len)
        new_man = bytes(raw_man)
        g4.Manifest.parse(new_man)
        cas = plan.cas(man_loc)
        moff = plan.add(cas, new_man, len(new_man))
        for _n, entry, new_loc, _raw_len, _sha in live_items:
            struct.pack_into('>II', toc, entry['pair_pos'], new_loc[3], new_loc[4])
        struct.pack_into('>II', toc, walk[0]['pair_pos'], moff, len(new_man))


def _commit(plan, save, say, cancelled):
    root = plan.root
    grow = sum(plan.next[c] - plan.recs[c]['mod_size'] for c in plan.next)
    free = _free_space(root, None)
    # putting the originals back, now or by Revert, writes the largest file beside itself
    need = grow + SAFETY + max((max(r['stock_size'], r['mod_size']) for r in plan.recs.values()), default=0)
    if free < need:
        raise ModsError(f'Not enough disk space: leaving types out needs {_gb(need)} more; {_gb(free)} free.',
                        code='disk')
    final = {}
    for i, (cas, parts) in enumerate(plan.adds.items()):
        rec = plan.recs[cas]
        say(f'Preparing {os.path.basename(cas)}', i / len(plan.adds), f'{i + 1} of {len(plan.adds)} files')
        digest = _digest_of(g4._rel_abs(root, rec['path']), rec['mod_size'], cancelled, getattr(save, 'verified', {}))
        if digest.hexdigest() != rec['mod_sha256']:
            raise ModsError(MSG_CHANGED)
        for part in parts:
            digest.update(part if isinstance(part, bytes) else plan.original(part))
        final[cas] = plan.next[cas], digest.hexdigest()
    for rel, data in plan.tocs.items():
        final[_norm(rel)] = len(data), hashlib.sha256(data).hexdigest()
    # The backup knows both states before the first byte changes, so Revert works from any point.
    for path, (size, sha) in final.items():
        rec = plan.recs[path]
        rec.update(base_size=rec['mod_size'], base_sha256=rec['mod_sha256'], mod_size=size, mod_sha256=sha)
    save()
    for cas, parts in plan.adds.items():
        rec = plan.recs[cas]
        path = g4._rel_abs(root, rec['path'])
        with open(path, 'r+b') as f:
            f.seek(rec['base_size'])
            for part in parts:
                if cancelled():
                    raise Cancelled('Cancelled.')
                f.write(part if isinstance(part, bytes) else plan.original(part))
            f.truncate(rec['mod_size'])
        durable.flush(path)
    for rel, data in plan.tocs.items():
        path = g4._rel_abs(root, rel)
        temp = path + '.overtime-new'
        try:
            with open(temp, 'wb') as f:
                f.write(data)
            durable.flush(temp)
            _replace(temp, path)
        finally:
            if os.path.exists(temp):
                os.remove(temp)


def _prove(plan, bundles, raws, tables, tocs, cancelled):
    """Reads everything back from the disk: each unticked thing must be the original, byte for byte."""
    plan.handles.close()
    plan.tocs.clear()
    seen = {}

    def digest(loc):
        if loc not in seen:
            if cancelled():
                raise Cancelled('Cancelled.')
            seen[loc] = hashlib.sha1(plan.read(loc)).hexdigest()
        return seen[loc]
    for rel, at, refs in bundles:
        if cancelled():
            raise Cancelled('Cancelled.')
        walk = g4.walk_bundle_record(plan.toc(rel), at)
        raw = plan.read(_loc(walk[0]))
        g4.Manifest.parse(raw)
        for ref in refs:
            if raw[16 + 20 * ref[2]:36 + 20 * ref[2]] != bytes.fromhex(ref[7]) or digest(_loc(walk[ref[2]])) != ref[11]:
                raise ModsError(MSG_PROOF)
    for rel, at, refs in raws:
        walk = g4.walk_bundle_record(plan.toc(rel), at)
        if any(digest(_loc(walk[ref[2]])) != ref[5] for ref in refs):
            raise ModsError(MSG_PROOF)
    for t, spots in tables.items():
        found = {e['loc_pos']: _loc(e) for e in g4.TocFile.load(plan.toc(tocs[t])).entries()}
        if any(found.get(pos) != was for pos, (_now, was, _sha) in spots.items()) \
                or any(digest(was) != sha for _now, was, sha in spots.values()):
            raise ModsError(MSG_PROOF)
