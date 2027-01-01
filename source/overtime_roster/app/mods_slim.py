"""Format 2 of the `.cimspkg` package (CIMSPKG1): data that is in the player's own game, or earlier in the package,
is copied from there, and only the rest is in the package, packed with LZMA.

Each file has a list of steps that together give the bytes of its ranges, in order. A step takes them from the package
(FRESH), from a file of the game as it was (STOCK) or from a range of the package's own files that comes earlier (DONE).
A DONE step is turned into a place in that same stream of ranges when the list is read, so no step ever needs a file
the install has written: any file can be left out, and reading the package needs no order of writing.

The format is ICEHOUSE's (icehouse/mods.py, used with permission; see NOTICE.md). The package is not trusted: every
step is checked before anything is written, and nothing unpacks to more than the manifest says. Stdlib only.
"""
import array
import bisect
import contextlib
import hashlib
import lzma
import os
import struct
import tempfile
import threading

from .mods_pkg import ModsError

OP = struct.Struct('<BHQI')             # where the next bytes come from, which file, from where in it, how many
FRESH, STOCK, DONE = 0, 1, 2
PIECE = 4 * 1024 * 1024
MEMORY = 512 * 1024 * 1024              # the most unpacking may take; packages use a 256 MiB dictionary


def _damaged():
    return ModsError('This mod package is damaged: its copy list or packed data is not valid.', code='damaged')


def _key(path):
    return path.replace('/', '\\').lower()


def _unxz(f, part, write, cancelled=None):
    """One packed part of the package, to exactly part['size'] bytes."""
    f.seek(part['offset'])
    left, done, size = part['length'], 0, part['size']
    d = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=MEMORY)
    while not d.eof:
        if cancelled and cancelled():
            from .mods_engine import Cancelled
            raise Cancelled('Cancelled.')
        raw = b''
        if d.needs_input:
            raw = f.read(min(1 << 20, left))
            left -= len(raw)
            if not raw:
                raise _damaged()
        try:
            out = d.decompress(raw, min(PIECE, size - done + 1))
        except (lzma.LZMAError, MemoryError):
            raise _damaged() from None
        done += len(out)
        if done > size:
            raise _damaged()
        write(out)
    if d.unused_data or left or done != size:
        raise _damaged()


class Ops:
    """The checked list of steps of a format 2 package."""

    def __init__(self, package, cancelled=None):
        slim, entries = package['slim'], package['entries']
        self.sources = slim['sources']
        self.base, total = [], 0
        for e in entries:
            self.base.append(total)
            total += e['range_bytes']
        # per entry: the ranges' offsets in the file and in the file's own part of the stream
        self.spots = []
        for e in entries:
            offs, along, n = [], [], 0
            for off, length in e['ranges']:
                offs.append(off)
                along.append(n)
                n += length
            self.spots.append((offs, along, e['ranges']))
        part, raw = slim['op_list'], bytearray()
        try:
            with open(package['package']['path'], 'rb') as f:
                _unxz(f, part, raw.extend, cancelled)
        except OSError:
            raise _damaged() from None
        self.start, self.at, self.length = array.array('q'), array.array('q'), array.array('q')
        self.kind, self.which = array.array('b'), array.array('l')
        steps = OP.iter_unpack(bytes(raw))
        now = fresh = 0
        for i, e in enumerate(entries):
            end = now + e['range_bytes']
            for _n in range(e['ops']):
                step = next(steps, None)
                if step is None:
                    raise _damaged()
                kind, which, at, n = step
                if not 0 < n <= end - now:
                    raise _damaged()
                if kind == FRESH:
                    at, which, fresh = fresh, 0, fresh + n
                elif kind == STOCK:
                    if which >= len(self.sources) or at + n > self.sources[which]['size']:
                        raise _damaged()
                elif kind == DONE:
                    at = self._earlier(which, at, n, now)
                    kind, which = DONE, 0
                else:
                    raise _damaged()
                self.start.append(now)
                self.kind.append(kind)
                self.which.append(which)
                self.at.append(at)
                self.length.append(n)
                now += n
            if now != end:
                raise _damaged()
        if next(steps, None) is not None or fresh != sum(s['size'] for s in slim['streams']):
            raise _damaged()

    def _earlier(self, which, at, n, now):
        """The place in the stream of bytes [at, at+n) of entry `which`; they must lie in one range and before `now`."""
        if which >= len(self.spots):
            raise _damaged()
        offs, along, ranges = self.spots[which]
        i = bisect.bisect_right(offs, at) - 1
        if i < 0 or at + n > offs[i] + ranges[i][1]:
            raise _damaged()
        place = self.base[which] + along[i] + (at - offs[i])
        if place + n > now:
            raise _damaged()
        return place

    def used(self, index):
        """[(from, to)] of source number `index` that the package copies from, in order, joined."""
        spans = sorted((self.at[i], self.at[i] + self.length[i]) for i in range(len(self.kind))
                       if self.kind[i] == STOCK and self.which[i] == index)
        out = []
        for a, b in spans:
            if out and a <= out[-1][1]:
                out[-1][1] = max(out[-1][1], b)
            else:
                out.append([a, b])
        return out


class Files:
    """Files of the game as they were before the package. `under`: {path: (copy, sha256)} originals to read instead.
    `records`: the engine's backup entries, whose saved spans in data.bin come before what is on the disk now.
    Close it before a file it read is replaced."""

    def __init__(self, root, under=None, records=(), data_path=None):
        self.root = os.path.abspath(root)
        self.under = under or {}
        self.data_path = data_path
        self.saved = {_key(r['path']): sorted(r.get('saved') or []) for r in records}
        self._open = {}

    def _file(self, path):
        if path not in self._open:
            self._open[path] = open(path, 'rb')
        return self._open[path]

    def read(self, rel, at, n):
        key = _key(rel)
        spans = self.saved.get(key) or []
        i = bisect.bisect_right(spans, [at, float('inf')]) - 1 if spans else -1
        if i >= 0 and at < spans[i][0] + spans[i][1]:
            start, size, where = spans[i]
            f, at, n = self._file(self.data_path), where + at - start, min(n, start + size - at)
        else:
            if i + 1 < len(spans):
                n = min(n, spans[i + 1][0] - at)
            copy = self.under.get(key)
            f = self._file(copy[0] if copy else os.path.join(self.root, *rel.replace('/', '\\').split('\\')))
        f.seek(at)
        return f.read(n)

    def close(self):
        for f in self._open.values():
            f.close()
        self._open = {}


class Reader:
    """The files of a format 2 package: its packed bytes unpacked into one temporary file in `folder`."""

    def __init__(self, package, folder, *, cancelled=None):
        self.ops = Ops(package, cancelled)
        self.entries = package['entries']
        self._lock = threading.Lock()
        os.makedirs(folder, exist_ok=True)
        self._fresh = tempfile.TemporaryFile(dir=folder)
        try:
            with open(package['package']['path'], 'rb') as f:
                for part in package['slim']['streams']:
                    _unxz(f, part, self._fresh.write, cancelled)
            self._fresh.flush()
        except BaseException:
            self.close()
            raise

    def close(self):
        self._fresh.close()

    def _get(self, g, n, stock):
        ops = self.ops
        while True:
            i = bisect.bisect_right(ops.start, g) - 1
            d = g - ops.start[i]
            n = min(n, ops.length[i] - d)
            kind, at = ops.kind[i], ops.at[i] + d
            if kind == DONE:
                g = at
                continue
            if kind == FRESH:
                with self._lock:
                    self._fresh.seek(at)
                    data = self._fresh.read(n)
            else:
                source = ops.sources[ops.which[i]]
                try:
                    data = stock.read(source['path'], at, n)
                except OSError:
                    data = b''
            if not data:
                raise ModsError(f'A game file this package copies from is missing or too short, or the package is '
                                f'damaged: {ops.sources[ops.which[i]]["path"] if kind == STOCK else "packed data"}.',
                                code='damaged')
            return data

    def ranges(self, index, stock, cancelled=None):
        """The bytes of entry number `index`: yields (offset in the finished file, bytes). Closes `stock` at the end."""
        with contextlib.closing(stock):
            g = self.ops.base[index]
            for off, length in self.entries[index]['ranges']:
                while length > 0:
                    if cancelled and cancelled():
                        from .mods_engine import Cancelled
                        raise Cancelled('Cancelled.')
                    data = self._get(g, min(length, PIECE), stock)
                    yield off, data
                    off += len(data)
                    g += len(data)
                    length -= len(data)


def used_hash(path, spans, cancelled=None):
    """SHA-256 of only these places of a file."""
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for a, b in spans:
            f.seek(a)
            while a < b:
                if cancelled and cancelled():
                    from .mods_engine import Cancelled
                    raise Cancelled('Cancelled.')
                data = f.read(min(PIECE, b - a))
                if not data:
                    break
                h.update(data)
                a += len(data)
    return h.hexdigest()
