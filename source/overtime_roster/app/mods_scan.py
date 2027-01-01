"""What a `.cimspkg` really contains: a read-only comparison of the package with the user's own stock game files.

Nothing here knows any particular package. The package's `.toc` files are rebuilt in memory (stock bytes plus the
package's ranges) and compared with the game's; everything they point at in the package's own bytes is then listed by
type. The package's data is read once as a stream: only the small pieces the comparison needs are kept, in a temporary
file, so a package that would unpack to tens of gigabytes needs a few hundred megabytes. docs/CONTRACT.md "Mods".
"""
import bisect
import collections
import concurrent.futures
import contextlib
import hashlib
import os
import struct
import tempfile
import threading
import time
import unicodedata
import zlib

from . import mods_brings, mods_slim
from . import suite_gen4b as g4
from . import suite_legacy, suite_t3db, suite_texcat, suite_texture
from .mods_engine import Cancelled
from .mods_pkg import PATCH_FILE, ModsError
from .suite_common import OodleMissing, SuiteError

WORKERS = 4                         # package files unpacked at once (threads: zlib works outside Python's lock)
READ = 4 << 20                      # compressed bytes read at a time
READ_OUT = 16 << 20
TOC_MAX = 256 << 20                  # no chunk table is anywhere near this
HEAD = 512                          # bytes kept of each new asset: enough for a texture's header
TEXTURE = 0x6BDE20BA                # the res type of a texture
SPEED = 330e6                       # unpacked bytes a second, all workers together; only for the expected time
UNPACK_SPEED = 60e6                 # the same for the LZMA part of a format 2 package
KEEP_MAX = 2 << 30                  # bytes the scan may keep of a package in all: a real one needs a few hundred MB


def _norm(rel):
    return str(rel).replace('/', '\\').lower()


def _loc(entry):
    return entry['patch'], entry['catalog'], entry['cas'], entry['offset'], entry['size']


def _damaged(path):
    return ModsError(f'This mod package is damaged: its file data for {path} is not valid.', code='damaged')


def inflate(package_path, entry, cancelled=None):
    """The unpacked bytes of one package file, in order: yields (offset in the finished file, bytes)."""
    ranges, at, done, total = entry['ranges'], 0, 0, 0
    d = zlib.decompressobj(-15)                       # never more than READ_OUT bytes unpacked at once
    left = entry['blob_length']
    with open(package_path, 'rb') as f:
        f.seek(entry['blob_offset'])
        while not d.eof:
            if cancelled and cancelled():
                raise Cancelled('Cancelled.')
            raw = d.unconsumed_tail
            if not raw and left > 0:
                raw = f.read(min(READ, left))
                left -= len(raw)
            try:
                out = d.decompress(raw, READ_OUT)
            except zlib.error:
                raise _damaged(entry['path']) from None
            view, p = memoryview(out), 0
            while p < len(view):
                if at >= len(ranges):
                    raise _damaged(entry['path'])
                off, length = ranges[at]
                take = min(length - done, len(view) - p)
                yield off + done, view[p:p + take]
                p += take
                done += take
                total += take
                if done == length:
                    at, done = at + 1, 0
            if not raw and not out:
                break
    if not d.eof or d.unused_data or left or at != len(ranges) or total != entry['range_bytes']:
        raise _damaged(entry['path'])


class Kept:
    """The pieces of the package kept during the stream, in one temporary file."""

    def __init__(self, folder):
        os.makedirs(folder, exist_ok=True)
        self._f = tempfile.TemporaryFile(dir=folder)
        self._lock = threading.Lock()
        self._at = {}
        self.bytes = 0

    def add(self, cas, offset, data):
        with self._lock:
            self._f.seek(self.bytes)
            self._f.write(data)
            self._at.setdefault((cas, offset), []).append((len(data), self.bytes))
            self.bytes += len(data)

    def get(self, cas, offset, size):
        with self._lock:
            for have, pos in self._at.get((cas, offset), ()):
                if have >= size:
                    self._f.seek(pos)
                    return self._f.read(size)
        return None

    def close(self):
        self._f.close()


def _left_out(ranges, wanted, end):
    """[(from, to)] in order: the places below `end`, outside `ranges`, that the `wanted` [(offset, size)] reach into."""
    spans = []
    for a, size in sorted(wanted):
        b = min(a + size, end)
        if a >= b:
            continue
        if spans and a <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], b)
        else:
            spans.append([a, b])
    starts = [off for off, _n in ranges]
    out = []
    for a, b in spans:
        i = max(0, bisect.bisect_right(starts, a) - 1)
        while i < len(ranges) and ranges[i][0] < b:
            off, n = ranges[i]
            if a < off:
                out.append((a, off))
            a = max(a, off + n)
            i += 1
        if a < b:
            out.append((a, b))
    return out


class Layers:
    """The game as it would be after a full install, read from the stock files plus what was kept of the package."""

    def __init__(self, root, package, kept):
        self.root = os.path.abspath(root)
        self.entries = {_norm(e['path']): e for e in package['entries']}
        self.kept = kept
        self.stock = g4.CasHandles(self.root)
        self._rel = {}
        self.altered = {}                                 # cas -> [(start, end)] stock bytes the package really changes
        self.digests = {}                                 # (cas, offset, size) -> sha1 of new bytes, from the stream
        self.package_path = package['package']['path']
        self.under = None
        self.slim = None                                  # mods_slim.Reader of a format 2 package

    def inflate(self, entry, cancelled=None, wanted=()):
        """The package's bytes of one of its files, as (offset in the finished file, bytes), in order.

        A format 2 package leaves out of its ranges what the game has there already, so a thing may lie across such a
        place: the stock bytes of those places that `wanted` [(offset, size)] reaches into are given too."""
        if self.slim is None:
            return inflate(self.package_path, entry, cancelled)
        parts = self.slim.ranges(entry['id'], mods_slim.Files(self.root, under=self.under), cancelled)
        end = min(entry['stock_size'], entry['mod_size'])
        left = _left_out(entry['ranges'], wanted, end)
        return self._filled(parts, entry['path'], left) if left else parts

    def _filled(self, parts, path, left):
        with contextlib.closing(mods_slim.Files(self.root, under=self.under)) as stock:
            def fill(upto):
                while left and left[0][0] < upto:
                    a, b = left.pop(0)
                    while a < b:
                        data = stock.read(path, a, min(READ, b - a))
                        if not data:
                            raise _damaged(path)
                        yield a, data
                        a += len(data)
            for off, data in parts:
                yield from fill(off)
                yield off, data
            yield from fill(float('inf'))

    def close(self):
        self.kept.close()
        self.stock.close()
        if self.slim is not None:
            self.slim.close()

    def rel(self, loc):
        """The CAS file a location names, once the package's own new files count as present."""
        key = tuple(loc[:3])
        rel = self._rel.get(key)
        if rel is None:
            rel = g4.cas_rel(self.root, *key)
            if key[0]:
                patch = _norm(g4._layers(self.root)[0][1]) if len(g4._layers(self.root)) > 1 else ''
                own = f'{patch}\\gen4b\\superbundlelayout\\nhl_installpackage_{key[1]:02d}\\cas_{key[2]:02d}.cas'
                if own in self.entries:
                    rel = own
            rel = self._rel[key] = _norm(rel)
        return rel

    def is_new(self, loc):
        """True when these bytes come from the package and are not the stock bytes at the same place."""
        cas = self.rel(loc)
        entry = self.entries.get(cas)
        if entry is None:
            return False
        a, b = loc[3], loc[3] + loc[4]
        if b > entry['stock_size']:
            return True
        return any(a < e and s < b for s, e in self.altered.get(cas, ()))

    def read(self, loc, size=None):
        """Bytes at a location after the install, or None when they were not kept."""
        size = loc[4] if size is None else min(size, loc[4])
        if self.is_new(loc):
            return self.kept.get(self.rel(loc), loc[3], size)
        return self.read_stock(loc, size)

    def read_stock(self, loc, size=None):
        path = g4._rel_abs(self.root, g4.cas_rel(self.root, *loc[:3]))
        size = loc[4] if size is None else min(size, loc[4])
        try:
            data = self.stock.read_path(path, loc[3], size)
        except OSError:
            return None
        return data if len(data) == size else None


def _stream(layers, package_path, wants, digests, compare, say, cancelled):
    """Unpack the named files once, keeping the wanted pieces and the sha1 of others; notes stock bytes that change."""
    entries = [layers.entries[c] for c in sorted(set(wants) | set(digests) | set(compare))]
    total = sum(e['range_bytes'] for e in entries) or 1
    lock, done, stop = threading.Lock(), [0], threading.Event()

    def halted():
        return stop.is_set() or bool(cancelled and cancelled())

    def one(entry):
        cas = _norm(entry['path'])
        todo = sorted(wants.get(cas, {}).items())         # (offset, size)
        i, live, changed = 0, [], []                      # live: [offset, size, bytearray]
        sums, j, open_sums = sorted(digests.get(cas, ())), 0, []      # open_sums: [offset, size, sha1, bytes done]
        stock = open(g4._rel_abs(layers.root, entry['path']), 'rb') if cas in compare else None
        try:
            for off, data in layers.inflate(entry, halted, [*todo, *sums]):
                end = off + len(data)
                while i < len(todo) and todo[i][0] < end:
                    live.append([todo[i][0], todo[i][1], bytearray()])
                    i += 1
                rest = []
                for item in live:
                    start = item[0] + len(item[2])
                    stop_at = item[0] + item[1]
                    if start >= off:
                        item[2] += data[start - off:min(stop_at, end) - off]
                    if len(item[2]) >= item[1]:
                        layers.kept.add(cas, item[0], bytes(item[2]))
                    elif end < stop_at and start >= off:
                        rest.append(item)
                live = rest
                while j < len(sums) and sums[j][0] < end:
                    open_sums.append([*sums[j], hashlib.sha1(), 0])
                    j += 1
                rest = []
                for item in open_sums:
                    start, stop_at = item[0] + item[3], item[0] + item[1]
                    if start < off:
                        continue                          # its first bytes are stock ones: read it from the disk instead
                    if start < end:
                        item[2].update(data[start - off:min(stop_at, end) - off])
                        item[3] = min(stop_at, end) - item[0]
                    if item[3] == item[1]:
                        layers.digests[cas, item[0], item[1]] = item[2].hexdigest()
                    else:
                        rest.append(item)
                open_sums = rest
                if stock is not None and off < entry['stock_size']:
                    stock.seek(off)
                    for p in range(0, min(len(data), entry['stock_size'] - off), 1 << 16):
                        n = min(1 << 16, entry['stock_size'] - off - p, len(data) - p)
                        was, now = stock.read(n), bytes(data[p:p + n])
                        if was != now:
                            diff = [k for k in range(0, n, 64) if was[k:k + 64] != now[k:k + 64]]
                            changed.append((off + p + diff[0], off + p + min(n, diff[-1] + 64)))
                with lock:
                    done[0] += len(data)
                    say(min(1.0, done[0] / total))
        except BaseException:
            stop.set()
            raise
        finally:
            if stock is not None:
                stock.close()
        return cas, changed

    order = sorted(entries, key=lambda e: -e['range_bytes'])
    with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
        jobs = [pool.submit(one, e) for e in order]
        errors = []
        for job in jobs:
            try:
                cas, changed = job.result()
                if changed:
                    layers.altered[cas] = changed
            except Exception as err:  # noqa: BLE001 (the first real one is raised below)
                errors.append(err)
    if errors:
        raise next((e for e in errors if not isinstance(e, Cancelled)), errors[0])


def _table(path, rel, under):
    copy, sha = (under or {}).get(_norm(rel), (path, ''))
    with open(copy, 'rb') as f:
        data = f.read()
    if sha and hashlib.sha256(data).hexdigest() != sha:
        raise ModsError("A backup of Overtime's own edits is damaged, so the original game files could not be read.")
    return data


def _tocs(layers, cancelled, under=None):
    """{toc: (stock bytes or None, bytes after the install)} for every chunk table in the game or the package.

    `under`: {path: (copy, sha256)}, the originals of tables Overtime's own edits rewrote (mods_own.look)."""
    out = {}
    for rel, path in g4.list_tocs(layers.root):
        data = _table(path, rel, under)
        out[rel] = (data, data)
    names = {_norm(rel): rel for rel in out}
    for cas, entry in layers.entries.items():
        if not cas.endswith('.toc') or entry['action'] == 'delete':
            continue
        rel = names.get(cas, entry['path'].replace('/', '\\'))
        if entry['mod_size'] > TOC_MAX:
            raise _damaged(entry['path'])
        stock = out.get(rel, (None,))[0]
        buf = bytearray(stock or b'')[:entry['mod_size']]
        buf.extend(bytes(entry['mod_size'] - len(buf)))
        for off, data in layers.inflate(entry, cancelled):
            buf[off:off + len(data)] = data
        if hashlib.sha256(buf).hexdigest() != entry['mod_sha256']:
            raise _damaged(entry['path'])
        out[rel] = (stock, bytes(buf))
    return {rel: pair for rel, pair in out.items()
            if pair[1][1:3] == g4.TOC_MAGIC[1:3] and not g4.is_layout_toc(pair[1])}


def _bundles(data):
    """{record offset: walked entries} for one chunk table; unreadable records are left out."""
    out = {}
    if not data or len(data) < 620:
        return out
    first, count = g4._u32be(data, g4.TOC_HEADER + 4), g4._u32be(data, g4.TOC_HEADER + 8)
    if count > g4.MAX_BUNDLES or g4.TOC_HEADER + first + count * 16 > len(data):
        return out
    view = _Whole(data)
    for j in range(count):
        at = g4._u64be(data, g4.TOC_HEADER + first + j * 16 + 8)
        try:
            out[at] = g4.walk_bundle_record(view, at)
        except SuiteError:
            continue
    return out


class _Whole(bytes):
    """bytes(x) of a plain bytes subclass copies; walk_bundle_record copies its input once per record."""

    def __bytes__(self):
        return self


def _chunks(data):
    try:
        return {(e['guid'], e['loc_pos']): e for e in g4.TocFile.load(data).entries()} if data else {}
    except SuiteError:
        return {}


def _parse(raw):
    try:
        return g4.Manifest.parse(raw) if raw else None
    except SuiteError:
        return None


def _items(walk, man):
    """[(kind, name, manifest item, walked entry, ordinal)] of one bundle; [] when the two do not agree."""
    if man is None or len(walk) != 1 + len(man.ebx) + len(man.res) + len(man.chunks):
        return []
    rows = [('ebx', i['name'], i) for i in man.ebx] + [('res', i['name'], i) for i in man.res] \
        + [('chunk', i['guid'], i) for i in man.chunks]
    return [(kind, name, item, walk[n], n) for n, (kind, name, item) in enumerate(rows, 1)]


def _legacy_index(chunks, read, oodle, only=None):
    """{index chunk guid: {file name: record}} read from the small chunks of every chunk table."""
    allowed = {guid for table in chunks.values() for guid, _p in table}
    out, spent = {}, 0
    order = sorted(chunks, key=lambda r: (os.path.basename(r).lower() != 'globals.toc', r))
    for toc in order:
        for (guid, _pos), e in chunks[toc].items():
            if guid in out or only is not None and guid not in only or not 0 < e['size'] <= suite_legacy.LEGACY_INDEX_MAX:
                continue
            if spent + e['size'] > suite_legacy.MAX_STORED_READ:
                return out
            spent += e['size']
            raw = read(_loc(e))
            try:
                raw = g4.ChunkBlocks.decode_or_raw(raw, oodle) if raw else b''
            except OodleMissing:
                raise
            except SuiteError:
                continue
            records = suite_legacy._parse_records(raw, allowed) if b'/' in raw else []
            if records:
                out[guid] = {r['name']: r for r in records}
    return out


def _strange(new_chunks, there, moved, layers):
    """(small chunks the original does not have and no bundle of the package names, True when there were too many)."""
    new = {guid: e['size'] for table in new_chunks.values() for (guid, _p), e in table.items()
           if guid not in there and 0 < e['size'] <= suite_legacy.LEGACY_INDEX_MAX}
    if new:
        for rows in moved.values():
            for walk in rows.values():
                man = _parse(layers.read(_loc(walk[0])))
                for item in man.chunks if man else ():
                    new.pop(item['guid'], None)
    out, left = set(), suite_legacy.MAX_STORED_READ
    for guid, size in sorted(new.items(), key=lambda x: x[1]):
        left -= size
        if left < 0:
            return out, True
        out.add(guid)
    return out, False


def compare(root, package, folder, *, oodle=None, say=None, cancelled=None, under=None):
    """Everything the package changes, before it is sorted into types. Closes nothing: the caller owns `layers`."""
    say = say or (lambda part, share: None)
    path = package['package']['path']
    kept = Kept(folder)
    layers = Layers(root, package, kept)
    try:
        say('tables', 0)
        if package.get('format') == 2:
            layers.under = under
            layers.slim = mods_slim.Reader(package, folder, cancelled=cancelled)
        tocs = _tocs(layers, cancelled, under)
        before = {rel: _bundles(a) for rel, (a, _b) in tocs.items()}
        after = {rel: before[rel] if a is b else _bundles(b) for rel, (a, b) in tocs.items()}
        old_chunks = {rel: _chunks(a) for rel, (a, _b) in tocs.items()}
        new_chunks = {rel: old_chunks[rel] if a is b else _chunks(b) for rel, (a, b) in tocs.items()}
        same = {rel: {tuple(map(_loc, w)) for w in rows.values()} for rel, rows in before.items()}
        kept_as_is = {rel: collections.defaultdict(list) for rel in after}
        for rel, rows in after.items():
            for at, w in rows.items():
                kept_as_is[rel][tuple(map(_loc, w))].append(at)
        moved = {rel: {at: w for at, w in rows.items() if tuple(map(_loc, w)) not in same[rel]}
                 for rel, rows in after.items()}
        gone = {rel: {at: w for at, w in rows.items() if tuple(map(_loc, w)) not in kept_as_is[rel]}
                for rel, rows in before.items()}
        say('stock', 0)
        old_legacy = _legacy_index(old_chunks, layers.read_stock, oodle)
        legacy_guids = set(old_legacy) | {r['guid'] for files in old_legacy.values() for r in files.values()}

        wants, digests, check, asked = collections.defaultdict(dict), collections.defaultdict(set), set(), set()

        def want(loc, size=None):
            if layers.is_new(loc):
                size = loc[4] if size is None else min(size, loc[4])
                if (loc, size) not in asked:
                    asked.add((loc, size))
                    got = wants[layers.rel(loc)]
                    got[loc[3]] = max(size, got.get(loc[3], 0))
                return True
            return False

        for cas, entry in layers.entries.items():
            if cas.endswith('.cas') and any(off < entry['stock_size'] for off, _n in entry['ranges']):
                check.add(cas)
        # Once is enough for most packages. A second look is needed for what only the first one shows: originals written
        # over in place, and loose files moved to a chunk the original game does not have.
        there = {guid for table in old_chunks.values() for guid, _p in table}
        strange, missed = set(), False                                     # new chunks no bundle explains: maybe another list of loose files
        for turn in range(3):
            wants.clear()
            digests.clear()
            for rows in moved.values():
                for walk in rows.values():
                    if 0 < walk[0]['size'] <= g4.MANIFEST_MAX:     # a larger one is no manifest: its bundle is unread
                        want(_loc(walk[0]))
                    for e in walk[1:]:
                        loc = _loc(e)
                        if want(loc, HEAD) and (layers.rel(loc), loc[3], loc[4]) not in layers.digests:
                            digests[layers.rel(loc)].add((loc[3], loc[4]))
            for table in new_chunks.values():
                for (guid, _p), e in table.items():
                    if guid in legacy_guids or guid in strange:
                        want(_loc(e))
            if turn and not wants:
                break
            if layers.kept.bytes + sum(n for got in wants.values() for n in got.values()) > KEEP_MAX:
                raise ModsError('This mod package points at far more data than any mod needs, so it was not scanned. '
                                'Nothing was changed.', code='damaged')
            _stream(layers, path, wants, digests, () if turn else check,
                    (lambda share: say('package', 1)) if turn else (lambda share: say('package', share)), cancelled)
            if not turn:
                strange, missed = _strange(new_chunks, there, moved, layers)
            new_legacy = _legacy_index(new_chunks, layers.read, oodle, only=old_legacy)
            if strange:                                     # read apart, so they cannot use up the real lists' limit
                new_legacy.update(_legacy_index(new_chunks, layers.read, oodle, only=strange))
            legacy_guids |= {r['guid'] for files in new_legacy.values() for r in files.values()}
        return {'layers': layers, 'tocs': tocs, 'moved': moved, 'gone': gone, 'before': before, 'after': after,
                'old_chunks': old_chunks, 'new_chunks': new_chunks, 'old_legacy': old_legacy, 'new_legacy': new_legacy,
                'as_is': kept_as_is, 'missed': missed}
    except BaseException:
        layers.close()
        raise


# ---------------------------------------------------------------- types

TYPES = (
    ('jerseys', 'Jerseys and team gear'),
    ('fonts', 'Jersey names and numbers'),
    ('masks', 'Goalie masks and gear'),
    ('portraits', 'Player portraits'),
    ('faces', 'Player faces and heads'),
    ('ice', 'Ice and center ice'),
    ('arena', 'Arenas, boards and crowd'),
    ('logos', 'Team logos'),
    ('menus', 'Menu pictures'),
    ('text', 'Menu text'),
    ('scorebug', 'Scorebug'),
    ('sound', 'Commentary and sound'),
    ('movies', 'Movies'),
    ('rosters', 'Rosters and ratings'),
    ('gameplay', 'Gameplay settings'),
    ('other', 'Other'),
)
OFF = ('rosters', 'other')                       # not ticked until the player ticks them
_BY_CAT = {'jerseys': 'jerseys', 'gear': 'jerseys', 'logos': 'logos', 'boards': 'arena', 'crowd': 'arena',
           'arenas': 'arena', 'players': 'faces', 'menus': 'menus', 'hut': 'menus', 'create': 'menus', 'fonts': 'fonts'}
_BY_GROUP = {('gear', 'goalie'): 'masks', ('gear', 'puck'): 'arena', ('arenas', 'ice'): 'ice',
             ('arenas', 'centerice'): 'ice', ('players', 'portraits'): 'portraits', ('boards', 'tv'): 'scorebug',
             ('jerseys', 'menu'): 'jerseys'}
JERSEY_BUNDLES = 'content/common/configs/bundlereftable/player_team_brt'   # which bundle holds which team's jersey


def type_of(name):
    """The type of one named thing in the game's bundles, or 'other'. Goes by the game's folders, not by a package's."""
    low = str(name or '').lower()
    if low.startswith('sound/'):
        return 'sound'
    if low == JERSEY_BUNDLES:
        return 'jerseys'
    spot = suite_texcat.classify(low)
    return _BY_GROUP.get((spot['cat'], spot['group'])) or _BY_CAT.get(spot['cat'], 'other')


def legacy_type(name):
    """The type of one of the game's loose files (databases, text, menu movies)."""
    low = str(name).lower()
    if low.replace('/', '\\') == PATCH_FILE:
        return 'gameplay'
    if low in {v.lower() for v in suite_t3db.DB_LEGACY.values()}:
        return 'rosters'
    if 'scoreclock/' in low or 'score_clock' in low:
        return 'scorebug'
    parts = low.split('/')
    if 'loc' in parts[:-1]:
        return 'text'
    if low.endswith(('.dds', '.png')):
        return type_of(low.rsplit('.', 1)[0])
    return 'other'


# ---------------------------------------------------------------- the databases: art without the rosters

# Whole tables that say which picture a team or an arena wears; none of them holds a player.
ART_TABLES = {'jerseys': ('xjgw', 'hHbv', 'vzos', 'kOtt'), 'arena': ('StEO',)}
TEAMS, F_INDEX = 'kOtt', 'vfEq'
TEAM_RATINGS = (   # team ratings and Franchise settings in the teams table: these stay stock
    'nyxt', 'btsS', 'AUzo', 'UERs', 'pqZR', 'lYww', 'iklQ', 'DSuA', 'yrMl',
    'ddQL', 'cTwT', 'fTTc', 'Ktsu', 'Nirw', 'DCJO', 'Qnst', 'Eogw', 'SXqW')
BIO, GOALIE_GEAR = 'ubPc', 'fMVl'
F_ID, F_ART, F_PORTRAIT, F_FIRST, F_LAST, F_YEAR = 'wBIz', 'lOnr', 'SvcL', 'HdeP', 'QbMR', 'qFnd'


class _Cells:
    """Quick raw cells of one table: the table directory is read once, not once per cell."""

    def __init__(self, db, table):
        self.db, self.t = db, table
        self.at = {short: (kind, off, bits) for short, kind, off, bits in table.fields}

    def get(self, row, field):
        kind, off, bits = self.at[field]
        start = self.t.rows + row * self.t.row_size + off // 8
        if kind == 0:
            return bytes(self.db[start:start + bits // 8]).split(b'\0')[0].decode('utf-8', 'replace')
        raw = int.from_bytes(self.db[start:start + (off % 8 + bits + 7) // 8], 'little')
        return raw >> (off % 8) & ((1 << bits) - 1)

    def column(self, field):
        return [self.get(i, field) for i in range(self.t.count)]


def _people(cells):
    """{(name, birth year): row}, only where that pair is one player."""
    count, rows = collections.Counter(), {}
    for i, (first, last, year) in enumerate(zip(*(cells.column(f) for f in (F_FIRST, F_LAST, F_YEAR)))):
        folded = unicodedata.normalize('NFKD', f'{first} {last}'.lower())
        key = ''.join(ch for ch in folded if ch.isalpha()), year
        count[key] += 1
        rows[key] = i
    return {k: i for k, i in rows.items() if count[k] == 1 and k[0]}


def art_db(stock, mod, types):
    """The stock database with only the chosen types' art taken from the package's. Rosters and ratings stay stock."""
    t3 = suite_t3db
    buf, have, other = bytearray(stock), t3._table_map(stock), t3._table_map(mod)
    for kind, tables in ART_TABLES.items():
        for tag in tables if kind in types else ():
            if tag in have and tag in other:
                buf = bytearray(t3.copy_table(mod, buf, tag))
            if tag == TEAMS and tag in have and tag in other:
                a, b = _Cells(stock, have[tag]), _Cells(mod, other[tag])
                row_of = {who: i for i, who in enumerate(a.column(F_INDEX))} if F_INDEX in a.at else {}
                for i, who in enumerate(b.column(F_INDEX) if row_of else ()):
                    for field in a.t.fields if who in row_of else ():
                        if field[0] in TEAM_RATINGS:
                            t3._copy_field(buf, a.t.rows + i * a.t.row_size, stock,
                                           a.t.rows + row_of[who] * a.t.row_size, field)
    if BIO in have and BIO in other and ('portraits' in types or 'masks' in types):
        a, b = _Cells(stock, have[BIO]), _Cells(mod, other[BIO])
        mine, theirs = _people(a), _people(b)
        both = sorted(mine.keys() & theirs.keys())
        if 'portraits' in types:
            used = set(a.column(F_ART))
            for who in both:
                i, j = mine[who], theirs[who]
                art = b.get(j, F_ART)
                if art and b.get(j, F_PORTRAIT) and not a.get(i, F_PORTRAIT) and art not in used:
                    t3.set_cell(buf, BIO, i, F_ART, art)
                    t3.set_cell(buf, BIO, i, F_PORTRAIT, b.get(j, F_PORTRAIT))
                    used.add(art)
        if 'masks' in types and GOALIE_GEAR in have and GOALIE_GEAR in other:
            ta, tb = have[GOALIE_GEAR], other[GOALIE_GEAR]
            if tuple(ta.fields) != tuple(tb.fields) or ta.row_size != tb.row_size:
                raise SuiteError('The goalie gear tables do not match.', 'layout')
            row_a = {who: i for i, who in enumerate(_Cells(stock, ta).column(F_ID))}
            row_b = {who: i for i, who in enumerate(_Cells(mod, tb).column(F_ID))}
            for who in both:
                one, two = a.get(mine[who], F_ID), b.get(theirs[who], F_ID)
                if one in row_a and two in row_b:
                    at, src = ta.rows + row_a[one] * ta.row_size, tb.rows + row_b[two] * tb.row_size
                    for field in ta.fields:
                        if field[0] != F_ID:
                            t3._copy_field(buf, at, mod, src, field)
    return bytes(t3.save_db(buf, stock)[0])


# ---------------------------------------------------------------- the scan

SCHEMA = 4


def expected_seconds(package):
    """About how long a scan takes: the package's data streamed once, plus reading both sets of tables."""
    return 45 + sum(e['range_bytes'] for e in package['entries']) / SPEED \
        + package.get('totals', {}).get('fresh_bytes', 0) / UNPACK_SPEED


def is_stock_tocs(root, package, under=None):
    """True when the game's chunk tables are the stock ones the package was made for (a scan compares with them)."""
    for e in package['entries']:
        if e['path'].lower().endswith('.toc') and e['action'] == 'patch':
            try:
                raw = _table(g4._rel_abs(root, e['path']), e['path'], under)
                if hashlib.sha256(raw).hexdigest() != e['stock_sha256']:
                    return False
            except OSError:
                return False
    return True


def _texture_chunk(raw, size):
    try:
        head = g4._probe_from_reader(lambda p, n: raw[p:p + n], size, 132)['data']
        return suite_texture.TextureRes.parse(head[:132]).chunk_guid
    except SuiteError:
        return None


def scan(root, package, folder, *, oodle=None, say=None, cancelled=None, under=None):
    """The checklist and everything an install by type needs, as plain JSON. Writes only a temporary file in `folder`."""
    say = say or (lambda part, share: None)
    began = time.time()
    c = compare(root, package, folder, oodle=oodle, say=say, cancelled=cancelled, under=under)
    layers = c['layers']
    try:
        out = _sort(c, package, oodle, say, cancelled)
        out['tuner'] = _tuner(layers, package, cancelled)
        out['scorebug'] = c.get('scorebug', [])
    finally:
        layers.close()
    out['seconds'] = round(time.time() - began, 1)
    return out


def _tuner(layers, package, cancelled):
    """The gameplay values the package brings (mods_brings.tuner), or None."""
    for e in package['entries']:
        if _norm(e['path']) != PATCH_FILE or e['action'] == 'delete':
            continue
        if e['mod_size'] > mods_brings.TUNER_MAX:
            return {'patches': [], 'values': [], 'problem': 'The gameplay settings in this package are too large.'}
        data = bytearray(e['mod_size'])
        for off, part in layers.inflate(e, cancelled):
            data[off:off + len(part)] = part
        return mods_brings.tuner(data)
    return None


def _sort(c, package, oodle, say, cancelled):
    layers = c['layers']
    toc_names = sorted(c['tocs'])
    tables = {_norm(rel) for rel in toc_names}
    toc_at = {rel: i for i, rel in enumerate(toc_names)}
    locked = {}                                             # type -> why it cannot be left out
    loose = collections.defaultdict(set)                    # type -> its pieces that are not pictures

    def stop():
        if cancelled and cancelled():
            raise Cancelled('Cancelled.')

    # the stock side of every bundle the package replaced
    say('sort', 0)
    by_toc, anywhere, metas = {}, collections.defaultdict(dict), {}
    lost = {}                                               # (toc, bundle) -> original things not seen after it yet
    for rel, rows in c['gone'].items():
        here = by_toc[rel] = collections.defaultdict(dict)
        for walk in rows.values():
            stop()
            man = _parse(layers.read_stock(_loc(walk[0])))
            items = _items(walk, man)
            if items:
                metas.setdefault((rel, items[0][0], items[0][1]), set()).add(man.chunk_meta)
                lost.setdefault((rel, *items[0][:2]), set()).update(i[:2] for i in items)
            for kind, name, item, e, _n in items:
                here[kind, name].setdefault(item['sha1'], (item, _loc(e)))
                anywhere[kind, name].setdefault(item['sha1'], (item, _loc(e)))

    def same_bytes(sha1, loc, was):
        """A manifest's own sha1 is only trusted when the package's bytes really have it."""
        if loc == was:
            return True
        now = layers.digests.get((layers.rel(loc), loc[3], loc[4])) if layers.is_new(loc) else None
        if now == sha1.hex():
            return True
        raw = layers.read(loc) if now is None else b''
        old = layers.read_stock(was)
        return None not in (raw, old) and (now or hashlib.sha1(raw).hexdigest()) == hashlib.sha1(old).hexdigest()

    # the package's side
    changed, news, textures = [], {}, {}
    texture_res, chunk_spots = {}, collections.defaultdict(list)
    total, done, unread = sum(map(len, c['moved'].values())) or 1, 0, 0
    for rel, rows in c['moved'].items():
        for at, walk in rows.items():
            stop()
            done += 1
            if not done % 200:
                say('sort', done / total)
            man = _parse(layers.read(_loc(walk[0])))
            items = _items(walk, man)
            unread += not items
            top = items[0][:2] if items else ('', '')
            lost.get((rel, *top), set()).difference_update(i[:2] for i in items)
            for kind, name, item, e, n in items:
                loc = _loc(e)
                if kind == 'res' and item['type'] == TEXTURE and name not in textures:
                    raw = layers.read(loc, HEAD)
                    guid = _texture_chunk(raw, loc[4]) if raw else None
                    textures[name] = guid
                    if guid:
                        texture_res[name] = {'loc': list(loc), 'guid': guid}
                was = anywhere.get((kind, name))
                fresh = changed_now = False
                if was is None:
                    if layers.is_new(loc):
                        news.setdefault((kind, name), top[1])
                        fresh = True
                elif item['sha1'] not in was or not same_bytes(item['sha1'], loc, was[item['sha1']][1]):
                    olds = by_toc[rel].get((kind, name)) or was
                    changed.append({'toc': rel, 'at': at, 'n': n, 'kind': kind, 'name': name, 'top': top, 'item': item,
                                    'loc': loc, 'olds': list(olds.values()),
                                    'meta': man.chunk_meta in metas.get((rel, *top), {man.chunk_meta})})
                    changed_now = True
                if kind == 'chunk' and (fresh or changed_now):
                    chunk_spots[name].append({'toc': toc_at[rel], 'at': at, 'n': n, 'loc': list(loc)})
    owner = {}
    for name, guid in textures.items():
        if guid:
            owner.setdefault(guid, name)
    homes = collections.defaultdict(set)                    # changed data with no name of its own: its bundles' types
    for r in changed:
        if r['kind'] == 'chunk':
            homes[r['name']].add(type_of(r['top'][1]))
    users = _users(c, changed, owner, oodle, stop)

    def kind_of(kind, name):
        if kind != 'chunk':
            return type_of(name)
        if name in users:
            return type_of(sorted(users[name])[0])
        if name in owner or name not in homes:
            return type_of(owner.get(name) or news.get((kind, name)))
        return sorted(homes[name])[0]

    def lock(kind, why):
        locked.setdefault(kind, why)

    def hold(kind, name, why):
        """Something whose original cannot be put back: it is listed, and its type cannot be left out."""
        loose[kind].add(name)
        lock(kind, why)

    whole = ''                                              # why this package cannot be split at all
    for path, e in layers.entries.items():
        there = os.path.isfile(g4._rel_abs(layers.root, e['path']))
        if path.endswith('.cas') and there and (e['action'] in ('delete', 'put') or e['mod_size'] < e['stock_size']) \
                or path.endswith('.toc') and there and e['action'] == 'delete':
            whole = 'the package removes or replaces whole game files, so it can only be installed whole'
            loose['other'].add(path)
        elif path.endswith('.toc') and path not in tables:
            hold('other', path, 'it holds game files Overtime does not know')
    if unread or c['missed']:
        hold('other', 'unreadable', 'parts of it could not be read')
    for names in lost.values():
        for kind, name in names:
            hold(kind_of(kind, name), name, 'the package removes some of the original')
    raw_refs = _overwritten(c, owner, homes, kind_of, lock, stop)

    for guid, kinds in [(g, {type_of(n) for n in names}) for g, names in users.items()] \
            + [(g, kinds) for g, kinds in homes.items() if g not in owner and g not in users]:
        for kind in kinds if len(kinds) > 1 else ():
            lock(kind, 'it shares data with another type')

    # chunk tables: whole pictures and sounds, by guid
    legacy_guids = {g for side in ('old_legacy', 'new_legacy') for g in c[side]} \
        | {r['guid'] for side in ('old_legacy', 'new_legacy') for files in c[side].values() for r in files.values()}
    table_refs, table_new, table_changed = [], set(), set()
    table_spots = collections.defaultdict(list)
    for rel, table in c['new_chunks'].items():
        old = {guid: _loc(e) for (guid, _p), e in c['old_chunks'][rel].items()}
        for guid in old.keys() - {guid for guid, _p in table} - legacy_guids:
            hold(kind_of('chunk', guid), guid, 'the package removes some of the original')
        for (guid, pos), e in table.items():
            loc = _loc(e)
            if guid in legacy_guids or not layers.is_new(loc) and (guid not in old or old[guid] == loc):
                continue
            table_spots[guid].append([toc_at[rel], pos, list(loc)])
            if guid not in old:
                table_new.add(guid)
                continue
            table_changed.add(guid)
            kind = 'movies' if os.path.basename(rel).lower() == 'movies.toc' else kind_of('chunk', guid)
            table_refs.append([toc_at[rel], pos, kind, list(loc), list(old[guid])])
        # two things can share one place in a table; they can only go back to the original together
        spots = collections.defaultdict(set)
        for t, pos, kind, _now, was in table_refs:
            if t == toc_at[rel]:
                spots[pos].add((kind, tuple(was)))
        uses = collections.Counter(pos for _guid, pos in table)
        listed = collections.Counter(pos for t, pos, *_r in table_refs if t == toc_at[rel])
        for pos, who in spots.items():
            if len(who) > 1 or uses[pos] != listed[pos]:
                for kind, _was in who:
                    lock(kind, 'it shares data with another type')

    bundle_refs = []
    for r in changed:
        kind = kind_of(r['kind'], r['name'])
        item, was = r['olds'][0]
        if len(r['olds']) > 1:
            lock(kind, 'the original comes in more than one version')
        elif not r['meta'] or (r['kind'] == 'res' and (item['type'], item['rid'])
                               != (r['item']['type'], r['item']['rid'])):
            lock(kind, 'the package rebuilt how it is stored')
        elif layers.rel(r['loc']) not in layers.entries:
            lock(kind, 'the package keeps it in a file of the game it does not change')
        a, b = ((item['logical_offset'], item['logical_size']) if r['kind'] == 'chunk' else (item['original_size'], 0))
        bundle_refs.append([toc_at[r['toc']], r['at'], r['n'], kind, r['kind'], list(r['loc']), list(was),
                            item['sha1'].hex(), a, b, item['meta'].hex() if r['kind'] == 'res' else ''])

    # The original bytes' own digest: a manifest's sha1 is not always that of the bytes stored, even in the stock game.
    say('originals', 0)
    digests = {}
    for ref, at in [(r, 6) for r in bundle_refs] + [(r, 4) for r in table_refs + raw_refs]:
        was = tuple(ref[at])
        if was not in digests:
            stop()
            raw = layers.read_stock(was)
            digests[was] = hashlib.sha1(raw).hexdigest() if raw is not None else ''
            if raw is None:
                lock(ref[2 if ref in table_refs else 3], 'its originals could not be read')
        ref.append(digests[was])

    portrait_refs = []
    for name, info in sorted(texture_res.items()):
        if type_of(name) != 'portraits':
            continue
        refs = [{'kind': 'bundle', **spot} for spot in chunk_spots.get(info['guid'], ())]
        refs.extend({'kind': 'table', 'toc': t, 'pos': pos, 'loc': loc}
                    for t, pos, loc in table_spots.get(info['guid'], ()))
        if refs:
            portrait_refs.append({'name': name, 'guid': info['guid'], 'res_loc': list(info['loc']), 'refs': refs})
    legacy = _legacy_changes(c, oodle, lock)
    stop()
    # counting: pictures where a type has them, whole files for the rest
    count = {t: {'new': 0, 'changed': 0, 'files': 0} for t, _l in TYPES}
    fresh, touched = table_new | {n for k, n in news if k == 'chunk'}, \
        table_changed | {r['name'] for r in changed if r['kind'] == 'chunk'}
    for ref in raw_refs:
        loose[ref[3]].add(tuple(ref[4]))
    for guid in fresh | touched:
        kind = kind_of('chunk', guid)
        if guid in owner:
            count[kind]['new' if guid in fresh and guid not in touched else 'changed'] += 1
        else:
            loose[kind].add(guid)
    for toc, _pos, kind, *_rest in table_refs:
        if kind == 'movies':
            loose[kind].add((toc, _pos))
    for kind, name in list(news) + [(r['kind'], r['name']) for r in changed]:
        if kind != 'chunk':
            loose[kind_of(kind, name)].add(name)
    for name, row in legacy.items():
        count[row['type']]['files'] += 1
    plain = {}
    for e in package['entries']:
        low = e['path'].lower()
        if not low.endswith(('.toc', '.cas')):
            plain[e['path']] = legacy_type(e['path'].replace('\\', '/'))
            count[plain[e['path']]]['files'] += 1
            if low.endswith(('.sb', '.cat')):
                lock('other', 'it holds game files Overtime does not know')
    rows = []
    if whole:
        locked = {ident: whole for ident, _label in TYPES}
    for ident, label in TYPES:
        n = count[ident]
        pictures = n['new'] + n['changed']
        extra = len(loose[ident])
        if pictures or n['files'] or extra:
            rows.append({'id': ident, 'label': label, 'pictures': pictures, 'new': n['new'], 'files': n['files'],
                         'pieces': extra, 'on': ident not in OFF, 'locked': locked.get(ident, '')})
    return {'schema': SCHEMA, 'package': package['package']['manifest_sha256'], 'types': rows, 'tocs': toc_names,
            'table_refs': table_refs, 'bundle_refs': bundle_refs, 'raw_refs': raw_refs, 'portrait_refs': portrait_refs,
            'altered': layers.altered, 'legacy': legacy, 'plain': plain, 'unreadable': unread}


def _users(c, changed, owner, oodle, stop):
    """{chunk guid: names} for changed data that no picture owns: the changed parts, or bundle mates, that point at it.

    A sound's index and its samples are two pieces; one without the other is broken, so they must get the same type.
    """
    layers = c['layers']
    lost = {r['name'] for r in changed if r['kind'] == 'chunk'}
    for rel, table in c['new_chunks'].items():
        old = {guid: _loc(e) for (guid, _p), e in c['old_chunks'][rel].items()}
        lost |= {guid for (guid, _p), e in table.items() if guid in old and old[guid] != _loc(e)}
    lost -= set(owner)
    marks = {g4.guid_le_bytes(guid): guid for guid in lost}
    if not marks:
        return {}
    out, seen = collections.defaultdict(set), set()

    def look(name, loc):
        if loc in seen or not 0 < loc[4] <= g4.MANIFEST_MAX:
            return
        seen.add(loc)
        stop()
        raw = layers.read_stock(loc)
        try:
            raw = g4.ChunkBlocks.decode_or_raw(raw, oodle) if raw else b''
        except OodleMissing:
            raise
        except SuiteError:
            return
        for mark, guid in marks.items():
            if mark in raw:
                out[guid].add(name)

    for r in changed:
        if r['kind'] != 'chunk':
            for _item, loc in r['olds']:
                look(r['name'], loc)
    left = {r['name'] for r in changed if r['kind'] == 'chunk' and r['name'] in lost} - set(out)
    where = {(r['toc'], r['at']) for r in changed if r['kind'] == 'chunk' and r['name'] in left}
    for rel, at in sorted(where):
        walk = c['moved'][rel][at]
        for kind, name, _item, e, _n in _items(walk, _parse(layers.read(_loc(walk[0])))):
            if kind != 'chunk' and not layers.is_new(_loc(e)):
                look(name, _loc(e))
    return dict(out)


def _overwritten(c, owner, homes, kind_of, lock, stop):
    """[[toc, record, entry number, type, where]] for bundles that stay where they are while their bytes change.

    The originals are then only in the backup; an install by type puts copies of them at the end of the file."""
    layers, found = c['layers'], []
    toc_at = {rel: i for i, rel in enumerate(sorted(c['tocs']))}
    if not layers.altered:
        return []
    for rel, rows in c['before'].items():
        for walk in rows.values():
            hit = [n for n, e in enumerate(walk) if layers.is_new(_loc(e))]
            spots = c['as_is'][rel].get(tuple(map(_loc, walk)), ()) if hit else ()
            if not spots:
                continue
            stop()
            items = _items(walk, _parse(layers.read_stock(_loc(walk[0]))))
            if not items:
                lock('other', 'the package writes over the original')
            for kind, name, item, e, _n in items:
                if kind == 'res' and item['type'] == TEXTURE:
                    raw = layers.read_stock(_loc(e), HEAD)
                    guid = _texture_chunk(raw, e['size']) if raw else None
                    if guid:
                        owner.setdefault(guid, name)
                elif kind == 'chunk':
                    homes[name].add(type_of(items[0][1]))
            found.append((toc_at[rel], spots, hit, walk, items))
    refs = []
    for toc, spots, hit, walk, items in found:
        names = {n: (kind, name) for kind, name, _i, _e, n in items}
        kinds = {n: kind_of(*names[n]) if n in names else 'other' for n in hit if n}
        if 0 in hit:                                         # the bundle's own list goes with everything in it
            every = {kind_of(kind, name) for kind, name, _i, _e, _n in items} or {'other'}
            kinds[0] = sorted(every)[0]
            for kind in every if len(every) > 1 else ():
                lock(kind, 'it shares data with another type')
        refs += [[toc, at, n, kinds[n], list(_loc(walk[n]))] for at in spots for n in hit]
    return refs


def _legacy_changes(c, oodle, lock):
    """{file name: {'type', 'size'}} for every loose file whose bytes the package changes."""
    layers, out = c['layers'], {}

    def table(chunks):
        found = {}
        for rel in sorted(chunks):
            for (guid, _p), e in chunks[rel].items():
                found.setdefault(guid, _loc(e))
        return found
    old, new = table(c['old_chunks']), table(c['new_chunks'])
    new_index = c['new_legacy']
    cache = {}

    def body(side, rec):
        guid = rec['guid']
        if (side, guid) not in cache:
            loc = (old if side == 'old' else new).get(guid)
            raw = (layers.read_stock if side == 'old' else layers.read)(loc) if loc else None
            cache[side, guid] = g4.ChunkBlocks.decode_or_raw(raw, oodle) if raw else None
        raw = cache[side, guid]
        return None if raw is None else raw[rec['raw_offset']:rec['raw_offset'] + rec['raw_size']]

    dbs = {}
    copies = collections.Counter(name for files in c['old_legacy'].values() for name in files)
    for guid, files in c['old_legacy'].items():
        after = new_index.get(guid, {})
        for name, rec in files.items():
            now = after.get(name)
            if name in out:
                continue
            if now is None:
                kind = legacy_type(name)
                out[name] = {'type': kind, 'sha256': ''}
                lock(kind, 'its files could not be read')
                continue
            still = old.get(rec['guid']) == new.get(now['guid']) and rec['guid'] == now['guid'] \
                and not layers.is_new(old.get(rec['guid'], (0, 0, 0, 0, 0)))
            if still and (rec['raw_offset'], rec['raw_size']) == (now['raw_offset'], now['raw_size']):
                continue
            a, b = body('old', rec), body('new', now)
            if a == b and a is not None:
                continue
            kind = legacy_type(name)
            if kind == 'scorebug' and b is not None:
                found = mods_brings.scorebug(b)
                if found:
                    c.setdefault('scorebug', []).append({'file': name, **found})
            if copies[name] > 1:
                lock(kind, 'the game keeps one of its files twice')
            out[name] = {'type': kind, 'sha256': hashlib.sha256(a).hexdigest() if a else ''}
            if a is None or b is None or rec['guid'] not in old:
                lock(kind, 'its files could not be read')
                continue
            out[name].update(loc=list(old[rec['guid']]), at=rec['raw_offset'], size=rec['raw_size'])
            if kind == 'rosters':
                dbs[name] = a, b
    for name, (a, b) in dbs.items():
        try:
            art_db(a, b, {t for t, _l in TYPES})
        except (SuiteError, KeyError, IndexError, struct.error):
            lock('rosters', 'its databases cannot be separated from its art')
    for name in sorted({n for files in new_index.values() for n in files} - set(copies)):
        kind = legacy_type(name)
        out[name] = {'type': kind, 'sha256': ''}
        lock(kind, 'it adds a file the original game does not have')
    for guid in new_index.keys() - c['old_legacy'].keys():
        for name in new_index[guid]:                        # a second list: what it names cannot be put back
            kind = legacy_type(name)
            out.setdefault(name, {'type': kind, 'sha256': ''})
            lock(kind, 'it adds another copy of a file the game has')
    if any(row['type'] == 'rosters' and 'loc' not in row and name in copies for name, row in out.items()):
        for kind in ('jerseys', 'arena', 'masks'):           # their lists are in a database that cannot be rewritten
            lock(kind, 'its lists could not be read')
    return out
