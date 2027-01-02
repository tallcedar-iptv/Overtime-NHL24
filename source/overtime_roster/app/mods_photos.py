"""Who the pictures of an installed mod package belong to, when its rosters were left out. Reading only.

A package puts a new player's picture at a free number and names him in its own player databases. Installed without
Rosters, the game keeps its original databases, which do not know players that came later. The package's databases are
still there: an install writes all of a package's bytes into the game and then points the tables back at the originals.
So they are found through the package's own tables: the original ones (from the backup) with the package's changes.
"""
import contextlib
import hashlib
import json
import os

from . import mods_engine, mods_pkg, mods_scan, mods_slim, paths, suite_t3db
from . import suite_gen4b as g4
from .suite_common import SuiteError, write_atomic

SCHEMA = 1


def installed(root):
    """The newest install in this game that brought pictures but not its rosters, or None."""
    for state in mods_engine.find_states(root, paths.app_path(paths.BACKUPS, 'mods'))['states']:
        types = state.get('types')
        if state.get('status') == 'installed' and state.get('split') and isinstance(types, list) \
                and 'portraits' in types and 'rosters' not in types:
            return state
    return None


def databases(root, state, folder, *, oodle=None, cancelled=None):
    """The package's own player databases as bytes, the main one first. Raises when they cannot be read."""
    path = state['package']['path']
    package = mods_pkg.read_package(path)
    if package['package']['manifest_sha256'] != state['package']['manifest_sha256']:
        raise SuiteError('The package file is another one than the installed one.', 'package')
    with contextlib.ExitStack() as stack:
        stock = stack.enter_context(contextlib.closing(
            mods_slim.Files(root, records=state['entries'], data_path=os.path.join(state['dir'], 'data.bin'))))
        layers = mods_scan.Layers(root, package, mods_scan.Kept(folder))
        stack.callback(layers.close)
        if package.get('format') == 2:
            layers.slim = mods_slim.Reader(package, folder, cancelled=cancelled)
        chunks = {}
        for entry in package['entries']:
            rel = mods_scan._norm(entry['path'])
            if os.path.basename(rel) in ('globals.toc', 'globalsfull.toc') and entry['action'] != 'delete':
                chunks[rel] = mods_scan._chunks(_table(layers, stock, entry, cancelled))
        handles = stack.enter_context(contextlib.closing(g4.CasHandles(root)))

        def read(loc):
            data = handles.read_path(g4._rel_abs(root, handles.resolve(*loc[:3])), loc[3], loc[4])
            return data if len(data) == loc[4] else None
        where = {}
        for table in chunks.values():
            for (guid, _pos), e in table.items():
                where.setdefault(guid, mods_scan._loc(e))
        files = {}
        for named in mods_scan._legacy_index(chunks, read, oodle).values():
            for name, rec in named.items():
                files.setdefault(name.lower(), rec)
        out = []
        for name in suite_t3db.DB_LEGACY.values():
            rec = files.get(name.lower())
            raw = read(where[rec['guid']]) if rec and rec['guid'] in where else None
            if raw:
                raw = g4.ChunkBlocks.decode_or_raw(raw, oodle)
                out.append(bytes(raw[rec['raw_offset']:rec['raw_offset'] + rec['raw_size']]))
    return out


def _table(layers, stock, entry, cancelled):
    """One chunk table as the package made it, checked against the package's own checksum."""
    size, buf = min(entry['stock_size'], entry['mod_size']), bytearray()
    while len(buf) < size:
        part = stock.read(entry['path'], len(buf), size - len(buf))
        if not part:
            break
        buf += part
    buf += bytes(entry['mod_size'] - len(buf))
    parts = (layers.slim.ranges(entry['id'], stock, cancelled) if layers.slim
             else mods_scan.inflate(layers.package_path, entry, cancelled))
    for off, data in parts:
        buf[off:off + len(data)] = data
    if hashlib.sha256(buf).hexdigest() != entry['mod_sha256']:
        raise SuiteError('The backup of the mod does not fit its package.', 'package')
    return bytes(buf)
