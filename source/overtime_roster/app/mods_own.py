"""Overtime's own edits in the game files (Utah team colours, Suite pictures and scorebug), seen from the Mods tab.

A `.cimspkg` needs the original files, and Overtime itself changes some of them. These edits only add bytes at the end of
`.cas` files and rewrite `.toc` files, and each keeps the originals in backups/suite. So the Mods tab can look under them
(a check and a scan change nothing) and take them off, newest first, just before an install or a Revert.
"""
import collections
import hashlib
import os

from . import mods_engine, paths, suite_engine
from .mods_pkg import ModsError
from .suite_common import SuiteError, norm_rel

UTAH = 'utah-colours'
NAMES = {UTAH: ('Utah team colours', 'Utah team colours'), 'centerice': ('a centre ice logo', '{n} centre ice logos'),
         'scorebug': ('a scorebug', 'the scorebugs'), 'texture': ('a replaced picture', '{n} replaced pictures')}


def _folder():
    return paths.app_path(paths.BACKUPS, 'suite')


def _norm(rel):
    return norm_rel(rel).lower()


def names(entries):
    """Plain words for some edits, for example ['Utah team colours', '3 centre ice logos']."""
    count = collections.Counter(e.get('kind') if e.get('kind') in NAMES else '' for e in entries)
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


def take_off(root, build_roots, say=None, since=0.0):
    """Takes these edits off, newest first. Returns the ones that came off; each step leaves a whole game behind."""
    own = look(root, since)
    off = []
    for entry in reversed(own['entries'] if own else []):
        if say:
            say("Taking off Overtime's own edits...", len(off) / len(own['entries']))
        try:
            suite_engine.undo_last(root, _folder(), build_roots=build_roots,
                                   cache_dir=paths.app_path(paths.CACHE, 'suite', 'index'))
        except SuiteError as err:
            raise ModsError(f"Overtime's own edits could not be taken off: {err}") from err
        off.append(entry)
    return off[::-1]
