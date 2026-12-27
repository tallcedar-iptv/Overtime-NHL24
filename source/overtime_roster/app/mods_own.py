"""Overtime's own edits in the game files (Utah team colours, Suite pictures and scorebug), seen from the Mods tab.

A `.cimspkg` needs the original files, and Overtime itself changes some of them. These edits only add bytes at the end of
`.cas` files and rewrite `.toc` files, and each keeps the originals in backups/suite. So the Mods tab can look under them
(a check and a scan change nothing) and take them off, newest first, just before an install or a Revert.
"""
import collections
import hashlib
import os

from . import mods_engine, paths, suite_engine, suite_keep
from .mods_pkg import ModsError
from .suite_common import SuiteError, norm_rel

UTAH = 'utah-colours'
NAMES = {UTAH: ('Utah team colours', 'Utah team colours'), 'centerice': ('a centre ice logo', '{n} centre ice logos'),
         'scorebug': ('a scorebug', 'the scorebugs'), 'textures': ('replaced pictures', 'replaced pictures')}


def _folder():
    return paths.app_path(paths.BACKUPS, 'suite')


def _norm(rel):
    return norm_rel(rel).lower()


def names(entries):
    """Plain words for some edits, for example ['Utah team colours', '3 centre ice logos']."""
    # one edit taken out by itself is an entry too, beside the edit it took out: neither is in the game
    count = collections.Counter(e.get('kind') if e.get('kind') in NAMES else '' for e, _recipe in suite_keep.in_place(entries))
    if entries and not count:
        return ['what is left of changes you took out already']         # their bytes are still in the files
    out = []
    for kind, n in count.items():
        one, many = NAMES.get(kind, ('another Suite change', '{n} other Suite changes'))
        out.append(one if n == 1 else many.format(n=n))
    return out


def _joins(entry, snap):
    """True when `snap` (taken before the next edit) shows the game exactly as `entry` left it."""
    tocs = {_norm(t['rel']): t['sha256'] for t in entry.get('toc_after') or []}
    cas = {_norm(c['rel']): c['length'] for c in entry.get('cas_after') or []}
    return tocs == {_norm(t['rel']): t['sha256'] for t in snap['tocs']} \
        and cas == {_norm(c['rel']): c['length'] for c in snap['cas']}


def look(root, since=0.0):
    """The edits that are in the game now, oldest first, and the files as they were under them:
    {'entries': [...], 'tocs': {path: (copy, sha256)}, 'cas': {path: length}}, or None. Writes nothing.

    Edits older than `since` are left out, and so is history that no longer fits the files (a game folder that was
    replaced by hand keeps its old history)."""
    if not root:
        return None
    try:
        undo = suite_engine.read_undo(root, _folder())
        entries = [e for e in undo['entries'] if float(e['when']) >= since]
        if undo['problem'] or not entries or not suite_engine.matches_after(root, entries[-1])[0]:
            return None
        first, snap = len(entries), None
        while first and (snap is None or _joins(entries[first - 1], snap)):
            under = suite_engine._snapshot_from_entry(_folder(), entries[first - 1])
            first, snap = first - 1, under
    except (SuiteError, OSError, KeyError, TypeError, ValueError):
        return None
    return {'entries': entries[first:],
            'tocs': {_norm(t['rel']): (os.path.join(snap['dir'], *norm_rel(t['copy']).split('\\')), t['sha256'])
                     for t in snap['tocs']},
            'cas': {_norm(c['rel']): c['length'] for c in snap['cas']}}


def see_through(root, entries, result, own, cancelled=None):
    """Counts a file as original in a check result when only Overtime's own edits make it differ."""
    for entry, row in zip(entries, result['entries']):
        if not own or row['state'] != 'different' or entry['action'] != 'patch':
            continue
        path = _norm(entry['path'])
        same = own['tocs'].get(path, ('', ''))[1] == entry['stock_sha256']
        if not same and own['cas'].get(path) == entry['stock_size']:
            digest = hashlib.sha256()
            with open(os.path.join(root, *norm_rel(entry['path']).split('\\')), 'rb') as f:
                left = entry['stock_size']
                while left > 0:
                    if cancelled and cancelled():
                        raise mods_engine.Cancelled('Cancelled.')
                    data = f.read(min(mods_engine.BUFF, left))
                    if not data:
                        break
                    digest.update(data)
                    left -= len(data)
            same = digest.hexdigest() == entry['stock_sha256']
        if same:
            row.update(state='stock', own=True, why="the original is under Overtime's own edits")
            result['counts']['different'] -= 1
            result['counts']['stock'] += 1
    result['problems'] = [p for p in result['problems']
                          if any(r['path'] == p['path'] and r['state'] == p['state'] for r in result['entries'])]
    return result


def _half_undone(root, since=0.0):
    """The newest edit when its undo stopped on its way, or None. "Undo last change" finishes it."""
    try:
        undo = suite_engine.read_undo(root, _folder())
        if undo['problem'] or not undo['entries'] or float(undo['entries'][-1]['when']) < since:
            return None
        *under, newest = undo['entries']
        # every file as before the newest edit and as the one under it left them: only the undo list was not written. Without
        # one under it they can as well be a fresh copy of the original files.
        listed = under and suite_engine.matches_after(root, under[-1])[0] \
            and suite_engine.matches_before(root, suite_engine._snapshot_from_entry(_folder(), newest))
        return newest if listed or suite_engine.half_undone(root, _folder(), newest) else None
    except (SuiteError, OSError, KeyError, TypeError, ValueError):
        return None


def interrupted(root, since=0.0):
    """True when one of Overtime's own changes to this game folder, or the undo of one, was stopped half way and not repaired
    yet."""
    try:
        if root and _half_undone(root, since):
            return True
        return any(b.get('orphan') and not b.get('damaged') and float(b.get('when') or 0.0) >= since
                   for b in suite_engine.find_backups(root, _folder())['entries']) if root else False
    except (SuiteError, OSError, TypeError, ValueError):
        return False


def half_done(root):
    """True when the newest unfinished change is in the files now, on top of everything else, so Undo last repairs it. A
    leftover record that no longer describes the files does not count. An undo that stopped on its way is one too."""
    try:
        if root and _half_undone(root):
            return True
        found = [b for b in suite_engine.find_backups(root, _folder())['entries'] if b.get('orphan')] if root else []
        for snap in sorted(found, key=lambda b: float(b.get('when') or 0.0), reverse=True):
            if snap.get('damaged') or snap.get('journal_problem'):
                return False                    # Undo last cannot get past it, so asking for that would block for good
            if suite_engine.matches_before(root, snap):
                continue                        # it wrote nothing: look at the one under it
            journal, now = snap.get('journal') or {}, suite_engine.current_state(root, snap)
            wrote = {_norm(rel) for rel in journal.get('toc_written') or []}
            ends = {_norm(rel): int(rec['after']) for rel, rec in (journal.get('appends') or {}).items()}
            return all(_norm(t['rel']) in wrote or now['toc_sha256'].get(t['rel']) == t['sha256'] for t in snap['tocs']) \
                and all(c['length'] <= (now['cas_len'].get(c['rel']) or 0) <= max(c['length'], ends.get(_norm(c['rel']), 0))
                        for c in snap['cas'])
    except (SuiteError, OSError, KeyError, TypeError, ValueError):
        pass
    return False


def take_off(root, build_roots, say=None, since=0.0):
    """Takes these edits off, newest first. Returns the ones that came off; each step leaves a whole game behind.

    An error carries the edits that did come off before it in `off`."""
    off = []

    def undo():
        return suite_engine.undo_last(root, _folder(), build_roots=build_roots, since=since,
                                      cache_dir=paths.app_path(paths.CACHE, 'suite', 'index'))
    try:
        for _round in range(32):
            own = look(root, since)
            if not own:
                # A change stopped half way hides the edits under it, and can itself lie under the ones just taken off.
                if not interrupted(root, since):
                    break
                stopped = _half_undone(root, since)
                try:
                    if undo()['outcome'] == 'undone' and stopped:
                        off.append(stopped)
                except SuiteError as err:
                    if getattr(err, 'code', '') == 'process':
                        raise                   # the game is running
                    break                       # e.g. fresh files were copied in: the engine's own checks decide
                continue
            for n, entry in enumerate(reversed(own['entries'])):
                if say:
                    say("Taking off Overtime's own edits...", n / len(own['entries']))
                for _try in range(32):
                    done = undo()
                    if done['outcome'] == 'undone':
                        break
                if done['outcome'] != 'undone' or os.path.normcase(os.path.abspath(done['dir'])) \
                        != os.path.normcase(os.path.abspath(entry['dir'])):
                    raise SuiteError('the undo history changed meanwhile. Try again.')
                off.append(entry)
    except SuiteError as err:
        problem = ModsError(f"Overtime's own edits could not be taken off: {err}")
        problem.off = off[::-1]
        raise problem from err
    return off[::-1]


def forget_unfinished(root, entries):
    """An install or a Revert has proven the originals of these package files: unfinished changes to nothing else are void."""
    try:
        suite_engine.retire_unfinished(root, _folder(), {_norm(e['path']) for e in entries if e.get('action') == 'patch'})
    except (SuiteError, OSError, KeyError, TypeError, ValueError):
        pass                                    # they stay listed on the Suite page
