"""Installing only the ticked types of a `.cimspkg`: the second half of an install by type.

The package is installed whole first, by the ordinary engine and with its ordinary backup. This step then points every
changed thing of an unticked type back at the original bytes, which a package leaves in place, and gives each game
database the art of the ticked types only. It adds bytes at the end of `.cas` files the package already changed and
rewrites `.toc` files whose whole original is in the backup, so Revert gives the stock files back exactly. New things of
an unticked type stay in the files, but nothing points at them. docs/CONTRACT.md "Mods".
"""
import collections
import hashlib
import os
import struct

from . import durable, mods_scan, suite_common, suite_legacy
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


def leave_out(root, state, save, data_path, scan, chosen, *, oodle=None, say=None, cancelled=None):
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
        _run(plan, state, save, scan, chosen, oodle, say, cancelled)
    except SuiteError as err:
        raise ModsError(str(err)) from err
    finally:
        plan.handles.close()


def _run(plan, state, save, scan, chosen, oodle, say, cancelled):
    root, tocs = plan.root, scan['tocs']
    say('Leaving out the unticked types...', -1)
    wanted = _databases(root, scan, chosen, oodle, plan, cancelled)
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
        if ref[3] not in chosen:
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
    tables = collections.defaultdict(dict)
    for t, pos, kind, now, was, sha in scan['table_refs']:
        if kind not in chosen:
            tables[t][pos] = tuple(now), tuple(was), sha
    for t, spots in tables.items():
        toc = plan.toc(tocs[t])
        view = g4.TocFile(toc, tocs[t])
        entries = view.entries()
        uses = collections.Counter(e['loc_pos'] for e in entries)
        listed = collections.Counter(p for t2, p, kind, *_r in scan['table_refs']
                                     if t2 == t and kind not in chosen)
        for pos, (now, was, _sha) in spots.items():
            if uses[pos] != listed[pos]:
                raise ModsError(MSG_CHANGED)              # shared with something that must keep the package's bytes
            view.check_location(pos, *now)
            back = was[:3] + (plan.place(plan.cas(was), was), was[4])
            view.repoint_to(pos, *back)
            spots[pos] = now, back, _sha
        toc[:] = view.data

    _commit(plan, save, say, cancelled)
    _prove(plan, proof, raws, tables, tocs, cancelled)
    if loose:
        loose['readback']()
    state['types'] = sorted(chosen)
    state['split'] = True                                # the databases hold only the ticked types' art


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
        digest = _hash_part(g4._rel_abs(root, rec['path']), rec['mod_size'], cancelled)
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
