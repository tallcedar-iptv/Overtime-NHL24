"""One of Overtime's own edits taken out of the game files by itself, whatever was changed after it. docs/CONTRACT.md "Suite".

Nothing here writes: the newest edit is undone by suite_engine.undo_last, exactly; any other one gets what was there before it
written back through suite_engine.write_transaction, as one more change with its own Undo. What was there is read from that
edit's own backup (the .toc copies in its snapshot still point at the old bytes, because an edit only adds to .cas files).

An edit is taken out only when that is certain: the history must fit the files (mods_own.look, as for a package install), the
part to put back must be exactly as this edit left it, and no later edit may have changed the same part. Databases are compared
cell by cell, so two edits of different cells never stand in each other's way. Everything else is refused with the reason.
"""
import hashlib
import os
import re
import struct

from nhl24_core import codec
from nhl24_core.errors import SlotError

from . import (mods_own, paths, suite_engine, suite_gen4b, suite_keep, suite_legacy, suite_scorebug, suite_t3db, suite_texture,
               utah_colours)
from .suite_common import SuiteError

KIND = suite_keep.RESTORED
CHUNKS = ('textures', 'centerice')

MSG_GONE = 'This edit is not in the game any more.'
MSG_OTHER = ('Something other than Overtime changed the game files after this edit, so taking it out alone is not safe. Nothing '
             'was changed.')
MSG_HALF = 'A change was stopped half way. Press "Undo last change" first; it repairs the files.'
MSG_COVERED = 'A newer change to the same thing is on top of it: {what}. Restore that one first.'
MSG_UNKNOWN = 'Overtime does not know which game files this change is about, so it can only be undone in order, with "Undo last change".'
MSG_COPIES = 'The game kept different copies of this picture before the edit. Only "Undo last change" can put those back.'
MSG_ROWS = ('A newer edit changed the same database, and this one added or removed whole rows. Restore the newer one first.')
MSG_SLOT = 'Overtime has not changed this picture, or the change is not in the game any more.'
MSG_OLD = ('This picture was put in by an Overtime that kept no list of its pictures. Restore that whole edit on Mods & restore.')


def _folder():
    return paths.app_path(paths.BACKUPS, 'suite')


def _name(entry):
    return os.path.basename(entry['dir'])


def history(root):
    """The edits that are in the game and fit its files, oldest first ([]: none). Reads and hashes the .toc files."""
    own = mods_own.look(root, suite_engine._package_since(root, _folder()))
    return own['entries'] if own else []


def unfit(root):
    """Why the history does not fit the files. Hashes the .toc files."""
    if mods_own.interrupted(root, suite_engine._package_since(root, _folder())):
        return MSG_HALF
    if suite_engine.half_stock(root, _folder(), suite_keep.live(root)['entries']):
        return suite_engine.MSG_HALF_STOCK.format(why='')
    return MSG_OTHER


def why_not(root, entry, why=''):
    """Why `entry` is not in history(). `why`: what unfit() said, when the caller asks for several edits."""
    if not any(_name(e) == _name(entry) for e in suite_keep.live(root)['entries']):
        return MSG_GONE
    since = suite_engine._package_since(root, _folder())
    if float(entry.get('when') or 0) < since:
        return suite_engine.MSG_UNDER_PACKAGE
    return why or unfit(root)


# --- the game files as they were at each step -------------------------------------------------------------------------
class _Toc(suite_gen4b.TocFile):
    """A .toc file that is only read: its long list is made once."""
    _list = None

    def entries(self):
        if self._list is None:
            self._list = super().entries()
        return self._list


class _Past:
    """The .toc files before each edit of the history, and as they are now (step len(entries))."""

    def __init__(self, root, index, entries):
        self.root, self.index, self.entries = root, index, entries
        self.steps = []
        for entry in entries:
            snap = suite_engine._snapshot_from_entry(_folder(), entry)
            self.steps.append({t['rel']: (t['sha256'], os.path.join(snap['dir'], *t['copy'].replace('/', '\\').split('\\')))
                               for t in snap['tocs']})
        after = {t['rel']: t['sha256'] for t in entries[-1]['toc_after']}
        self.steps.append({rel: (after.get(rel), path) for rel, path in suite_gen4b.list_tocs(root)})
        self._bytes, self._places, self._touched, self._tocs, self._files = {}, None, {}, {}, {}

    def toc(self, step, rel):
        sha, path = self.steps[step][rel]
        if sha not in self._bytes:
            with open(path, 'rb') as f:
                data = f.read()
            if hashlib.sha256(data).hexdigest() != sha:
                raise SuiteError(MSG_OTHER, 'undo_conflict')
            self._bytes[sha] = data
        return self._bytes[sha]

    def places(self):
        """{chunk: [(.toc, where its offset and size stand, its .cas, the part of the chunk that is there)]}"""
        if self._places is None:
            out, bundles = {}, self.index.get('bundles') or {}
            for guid, refs in (self.index.get('toc_refs') or {}).items():
                out[guid] = [(r['toc'], r['loc_pos'] + 4, r, None) for r in refs]
            for guid, refs in (self.index.get('chunks') or {}).items():
                out.setdefault(guid, []).extend((bundles[r['bundle_id']]['toc'], r['pair_pos'], r['loc'],
                                                 (r['logical_offset'], r['logical_size'])) for r in refs)
            self._places = out
        return self._places

    def touched(self, step):
        """The chunks edit `step` moved."""
        if step not in self._touched:
            a, b = self.steps[step], self.steps[step + 1]
            rels = {rel for rel in a if rel not in b or a[rel][0] != b[rel][0]}
            out, kept = set(), set(self._bytes)
            for rel in rels:
                x, y = (self.toc(step, rel), self.toc(step + 1, rel)) if rel in b else (b'', b' ')
                if len(x) != len(y):
                    raise SuiteError(MSG_OTHER, 'undo_conflict')
                out |= {guid for guid, refs in self.places().items() for where, at, _loc, _part in refs
                        if where == rel and x[at:at + 8] != y[at:at + 8]}
                for sha in set(self._bytes) - kept:         # megabytes, for every edit of the history
                    del self._bytes[sha]
            self._touched[step] = out
        return self._touched[step]

    def copies(self, step, guid):
        """Every copy of a chunk at this step: [(its place, its bytes)]"""
        out, read = [], {}
        for rel, at, loc, part in self.places().get(guid, ()):
            offset, size = struct.unpack_from('>II', self.toc(step, rel), at)
            where = (loc['patch'], loc['catalog'], loc['cas'], offset, size)
            if where not in read:
                stored = suite_gen4b.read_location(self.index, {**{k: loc[k] for k in ('patch', 'catalog', 'cas')},
                                                                'offset': offset, 'size': size})
                read[where] = suite_gen4b.ChunkBlocks.decode_or_raw(stored, None)
            out.append(((rel, at, part), read[where]))
        return out

    def file(self, step, name):
        """A file of the game's own file list (a database, a scoreboard movie) at this step."""
        state = name, tuple(sorted((rel, sha) for rel, (sha, _path) in self.steps[step].items()))
        if state not in self._files:
            tocs = {}
            for rel, (sha, _path) in self.steps[step].items():
                if sha not in self._tocs:
                    data = self.toc(step, rel)
                    self._tocs[sha] = None if suite_gen4b.is_layout_toc(data) else _Toc.load(data, rel)
                if self._tocs[sha] is not None:
                    tocs[rel] = self._tocs[sha]
            self._files[state] = suite_legacy.read_legacy(self.root, self.index, name, fresh_tocs=tocs)
        return self._files[state]


def _whole(copies):
    """The whole chunk out of its copies, when writing it to every copy (suite_gen4b.plan_chunks) gives back exactly these."""
    whole = max((raw for (_rel, _at, part), raw in copies if part is None or part[0] == 0), key=len, default=None)
    for (_rel, _at, part), raw in copies:
        if whole is None or raw != (whole if part is None else suite_gen4b.part_of(whole, *part, len(raw))):
            raise SuiteError(MSG_COPIES, 'copies')
    return whole


# --- what an edit changed ---------------------------------------------------------------------------------------------
def files_of(entry):
    """The names of the files in the game's own file list an edit can have changed; () for pictures and unknown ones."""
    kind = entry.get('kind')
    if kind == 'gear-colours':
        return tuple(suite_t3db.legacy_db_name(name) for name in utah_colours.GAME_DBS)
    if kind == 'scorebug':
        return suite_scorebug.GAME_FILES
    if kind == suite_keep.UTAH:
        patch = utah_colours.load_patch()
        return (*(patch[db]['legacy_path'] or suite_t3db.legacy_db_name(db) for db in utah_colours.GAME_DBS),
                utah_colours.STADIUM_LEGACY)
    if kind == 'db':
        found = re.search(r'Write the (\w+) database', entry.get('note') or '')
        name = (suite_keep.recipe_of(entry) or {}).get('db') or (found[1] if found else '')
        return (suite_t3db.legacy_db_name(name),) if name in suite_t3db.DB_LEGACY else ()
    return ()


def cells(a, b):
    """{(table, row, field)} that differ between two states of a database; None when more than cells differ."""
    try:
        old, new = codec.tables(a), codec.tables(b)
        if len(a) != len(b) or old != new:
            return None
        out = set()
        for tag, t in old.items():
            if a[t.rows:t.end] == b[t.rows:t.end]:
                continue
            for row in range(t.count):
                at = t.rows + row * t.row_size
                x, y = a[at:at + t.row_size], b[at:at + t.row_size]
                if x != y:
                    out |= {(tag, row, f) for f in t.fields if _bits(x, f) != _bits(y, f)}
        return out if with_cells(a, b, out) == b else None
    except (SlotError, struct.error, IndexError, ValueError):
        return None


def _bits(row, field):
    _tag, _kind, at, bits = field
    return int.from_bytes(row[at >> 3:(at + bits + 7) >> 3], 'little') >> (at & 7) & (1 << bits) - 1


def with_cells(db, source, which):
    """`db` with these cells as `source` has them."""
    out, tables = bytearray(db), codec.tables(db)
    for tag, row, field in which:
        t = tables[tag]
        at = t.rows + row * t.row_size
        suite_t3db._copy_field(out, at, source, at, field)
    return bytes(codec.with_crcs(bytes(out), db)[0])


# --- the plan ---------------------------------------------------------------------------------------------------------
def _slot_chunks(root, index, recipe):
    """{chunk: [the pictures of a recipe that are in it]}"""
    names = (recipe or {}).get('pictures') or ()
    out = {}
    for slot in names:
        try:
            out.setdefault(suite_gen4b._canon_guid(suite_texture._slot_header(root, index, slot).chunk_guid), []).append(slot)
        except SuiteError:
            continue                            # not a picture of this game: the edit cannot have changed it
    return out


def _covered(entry):
    return SuiteError(MSG_COVERED.format(what=suite_keep.label_of(entry)), 'covered')


def _chunks_plan(past, live, wanted, slot, progress, cancelled):
    """({chunk: bytes to write}, {edit's folder name: the pictures that go, or None for all of it})"""
    root, index = past.root, past.index
    slots = {n: _slot_chunks(root, index, recipe) for n, recipe in live.items() if past.entries[n]['kind'] in CHUNKS}
    has = {n: set(past.touched(n)) for n in live}           # what it really changed: a mod list names pictures that were in already
    for n in slots:                                         # without the pictures that were taken out before
        whole = suite_keep.recipe_of(past.entries[n])
        if live[n] != whole:
            has[n] -= set(_slot_chunks(root, index, whole)) - set(slots[n])
    if slot is None:
        n = wanted[0]
        chunks = past.touched(n) & has[n]
    else:
        chunks = {suite_gen4b._canon_guid(suite_texture._slot_header(root, index, slot).chunk_guid)}
        wanted = [n for n in live if chunks <= has[n] and past.entries[n]['kind'] in CHUNKS]
        if not wanted:
            raise SuiteError(MSG_SLOT, 'gone')
        for n in wanted:
            if past.entries[n]['kind'] == 'textures' and not live[n] and past.touched(n) != chunks:
                raise SuiteError(MSG_OLD, 'old')
    write, above = {}, None
    for guid in chunks:
        if cancelled and cancelled():
            raise suite_engine.Cancelled('Cancelled. Nothing was changed.', 'cancelled')
        top = next((n for n in live if n > wanted[-1] and guid in has[n]), None)
        if top is not None:
            above = past.entries[top]
            continue
        if dict(past.copies(wanted[-1] + 1, guid)) != dict(past.copies(len(past.entries), guid)):
            raise SuiteError(MSG_OTHER, 'undo_conflict')
        write[guid] = _whole(past.copies(wanted[0], guid))
    if not write:
        raise _covered(above) if above else SuiteError(MSG_GONE, 'gone')
    off = {}
    for n in wanted:
        entry = past.entries[n]
        known = entry['kind'] == 'textures' and live[n]
        if slot is not None:
            off[_name(entry)] = sorted(slots[n][guid]) if known and guid in slots[n] else None
        elif not above:
            off[_name(entry)] = None
        elif known:
            stay = {s for g in chunks - set(write) for s in slots[n].get(g, ())}
            off[_name(entry)] = sorted(set(live[n]['pictures']) - stay)
        else:                                   # which of its pictures stay is not known: all or nothing
            raise _covered(above)
    # A newer edit that found a picture as it already was does not keep it, and one with nothing else left is out as well.
    for n in slots:
        name = _name(past.entries[n])
        if past.entries[n]['kind'] != 'textures' or not live[n] or off.get(name, ()) is None:
            continue
        out = {s for g in write if g not in past.touched(n) for s in slots[n].get(g, ()) if slot is not None or n > wanted[0]}
        out |= set(off.get(name, ()))
        if out:
            stays = any(g in past.touched(n) and set(names) - out for g, names in slots[n].items())
            off[name] = sorted(out) if stays else None
    return write, off


def _files_plan(past, live, n):
    """{file name: bytes to write}"""
    names, out = files_of(past.entries[n]), {}
    if not names:
        raise SuiteError(MSG_UNKNOWN, 'unknown')
    now = len(past.entries)
    for name in names:
        try:
            before, after = past.file(n, name), past.file(n + 1, name)
        except SuiteError as err:
            if getattr(err, 'code', '') == 'legacy_missing':
                continue
            raise
        if before == after:
            continue
        current, newer = past.file(now, name), []
        for k in live:
            if k > n and name in files_of(past.entries[k]):
                a, b = past.file(k, name), past.file(k + 1, name)
                if a != b:
                    newer.append((k, a, b))
        if not newer and current == after:
            out[name] = before
            continue
        mine = cells(before, after) if name.endswith('.db') else None
        if mine is None:
            if newer and name.endswith('.db'):
                raise SuiteError(MSG_ROWS, 'covered')
            raise _covered(past.entries[newer[-1][0]]) if newer else SuiteError(MSG_OTHER, 'undo_conflict')
        for k, a, b in newer:
            theirs = cells(a, b)
            if theirs is None or theirs & mine:
                raise _covered(past.entries[k])
        since = cells(after, current)
        if since is None or since & mine:
            raise SuiteError(MSG_OTHER, 'undo_conflict')
        out[name] = with_cells(current, before, mine)
    if not out:
        raise SuiteError(MSG_GONE, 'gone')
    return out


# --- taking it out ----------------------------------------------------------------------------------------------------
def _undo_newest(root, entry, **tx):
    for _try in range(32):
        done = suite_engine.undo_last(root, _folder(), since=suite_engine._package_since(root, _folder()), **tx)
        if done['outcome'] != 'nothing-written':
            break
    if done['outcome'] != 'undone' or _name(done) != _name(entry):
        raise SuiteError('The undo history changed meanwhile. Look at the list and try again.', 'undo_conflict')


def _follow(root, entry, held, made_from):
    """The caller's index, brought up to date after an undo; None when it holds none of the files as they were."""
    try:
        return held and {'index': held[0], 'index_key': suite_gen4b.follow(held[0], root, entry['toc_written'], made_from)}
    except (SuiteError, OSError, KeyError, struct.error):
        return None


def restore(root, *, name='', slot=None, note='', progress=None, cancelled=None, build_roots=None, known_index=None,
            follow=False, **tx):
    """Takes one edit (`name`: its backup folder's name) out of the game, or every change to one picture (`slot`).
    Returns {'left': pictures of the edit that a newer edit covers and that stay in the list}, with `follow` also the index as
    suite_engine.write_transaction gives it. SuiteError: nothing was changed."""
    problem = suite_engine.game_problem(root, build_roots=build_roots)
    if problem:
        raise SuiteError(problem, 'process')
    entries = history(root)
    if slot is None:
        entry = next((e for e in suite_keep.live(root)['entries'] if _name(e) == name), None)
        if entry is None or not any(_name(e) == name for e, _recipe in suite_keep.in_place(suite_keep.live(root)['entries'])):
            raise SuiteError(MSG_GONE, 'gone')
        if not any(_name(e) == name for e in entries):
            raise SuiteError(why_not(root, entry), 'undo_conflict')
        if entry['kind'] not in (*CHUNKS, 'places') and not files_of(entry) and _name(entries[-1]) != name:
            raise SuiteError(MSG_UNKNOWN, 'unknown')
        note = note or f'Restore: {suite_keep.label_of(entry)}'
        if _name(entries[-1]) == name:                      # exact, and leaves nothing behind
            made_from = suite_gen4b.toc_digests(root)
            held = known_index(root) if follow and known_index else None
            held = held if held and held[1] == suite_gen4b.index_key(root) else None
            _undo_newest(root, entry, build_roots=build_roots, cancelled=cancelled)
            return {'left': 0, **(_follow(root, entry, held, made_from) or {})}
    elif not entries:
        raise SuiteError(MSG_HALF if mods_own.interrupted(root) else MSG_SLOT, 'gone')
    recipe = {'kind': KIND, 'off': {}}
    left = []

    def planner(ctx):
        now = history(root)                                 # again: the files are read from here on
        if [_name(e) for e in now] != [_name(e) for e in entries]:
            raise SuiteError(MSG_OTHER, 'undo_conflict')
        past = _Past(root, ctx['index'], now)
        at = {_name(e): n for n, e in enumerate(now)}
        live = {at[_name(e)]: kept for e, kept in suite_keep.in_place(now)}
        if slot is None and now[at[name]]['kind'] == 'places':          # a few digits in one file of one outfit
            from . import suite_places
            recipe['off'][name] = None
            return suite_places.plan_back(root, ctx['index'], suite_keep.recipe_of(now[at[name]]))
        if slot is None and now[at[name]]['kind'] not in CHUNKS:
            files = _files_plan(past, live, at[name])
            recipe['off'][name] = None
            return suite_legacy.plan_legacy(root, ctx['index'], files, progress=progress, cancelled=cancelled)
        write, off = _chunks_plan(past, live, [at[name]] if slot is None else [], slot, progress, cancelled)
        recipe['off'].update(off)
        if slot is None and off[name] is not None:
            left.extend(set(live[at[name]]['pictures']) - set(off[name]))
        return suite_gen4b.plan_chunks(root, ctx['index'], list(write.items()), progress=progress, cancelled=cancelled)

    done = suite_engine.write_transaction(root, _folder(), KIND, note, planner, mod=recipe, build_roots=build_roots,
                                          cache_dir=paths.app_path(paths.CACHE, 'suite', 'index'), progress=progress,
                                          cancelled=cancelled, known_index=known_index, follow=follow, **tx)
    if not done.get('changed'):
        raise SuiteError(MSG_GONE, 'gone')
    return {'left': len(left), **{k: done[k] for k in ('index', 'index_key') if k in done}}
