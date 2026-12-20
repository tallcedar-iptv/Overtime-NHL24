"""Frames per second from the emulator's own frame log.

With NHLPORT_DIAG=1 both NHL 24 builds write `<user>/log/nhl24_frames.csv`: one row for each frame the game shows, added to
the file once a second. This module reads only what was added since the last look. `nhl24_diag.log`, written beside it,
tells every 10 seconds how much graphics memory the emulator may use and how much its picture cache holds.

Nothing is made up: without the file, or when no frame came for a while, the figures are None and `why` says so.
"""
import collections
import math
import os
import re

FRAMES, DIAG = 'nhl24_frames.csv', 'nhl24_diag.log'
QUIET_AFTER = 3.5               # seconds without a new frame until the figures go (the emulator writes once a second)
LOW_OVER = 60.0                 # seconds of frames the 1% low looks at
CATCH_UP = 1 << 20              # read at most this much at a time; older rows are skipped


def log_dir(user_dir):
    return os.path.join(user_dir, 'log')


class Tail:
    """The lines added to a file that another program keeps writing. A file left over from an earlier game is not read:
    it counts only when it was written since `started` (time.time()), or changes while we look."""

    def __init__(self, path, started):
        self.path, self.started = path, started
        self.live, self.header = False, None
        self._seen = self._pos = None
        self._rest = b''

    def poll(self):
        """The new complete lines (str), [] when there are none. The first line of the file goes to `header`."""
        try:
            with open(self.path, 'rb', buffering=0) as f:
                size = f.seek(0, 2)                 # the real size: the folder's own figure lags behind for an open file
                if not self.live:
                    if os.fstat(f.fileno()).st_mtime < self.started and self._seen in (None, size):
                        self._seen = size
                        return []
                    self.live = True
                if self._pos is None or size < self._pos:       # the first look, or the emulator started the file again
                    self._pos, self._rest, self.header = 0, b'', None
                if size == self._pos:
                    return []
                if self.header is None:
                    f.seek(0)
                    first, newline, _ = f.read(8192).partition(b'\n')
                    if not newline:
                        return []
                    self.header = first.decode('utf-8', 'replace').strip()
                    self._pos = len(first) + 1
                skip = size - self._pos > CATCH_UP
                if skip:
                    self._pos, self._rest = size - CATCH_UP, b''
                f.seek(self._pos)
                data = f.read(size - self._pos)
        except OSError:
            return []
        self._pos += len(data)
        lines = (self._rest + data).split(b'\n')
        self._rest = lines.pop()[-8192:]                        # a row still being written: the next look has the rest
        if skip:
            lines = lines[1:]                                   # it starts in the middle of a row
        return [line.decode('utf-8', 'replace').strip() for line in lines]


class Frames:
    """The frame log's figures. `poll(now)` once a second; `now` is any steady clock in seconds."""

    def __init__(self, user_dir, started):
        self._tail = Tail(os.path.join(log_dir(user_dir), FRAMES), started)
        self._times = collections.deque(maxlen=60 * 240)        # ms of each frame in the last LOW_OVER seconds
        self._sum = 0.0
        self._header = self._columns = None
        self._last_new = None
        self.why = ''
        self.bad_rows = 0

    def _read(self):
        """The new frames' times in ms."""
        lines = self._tail.poll()
        if self._tail.header != self._header:                   # a new file: old frames do not belong to it
            self._header = self._tail.header
            self._times.clear()
            self._sum = 0.0
            names = (self._header or '').split(',')
            self._columns = (names.index('dt_ms'), len(names)) if 'dt_ms' in names else None
        if not self._columns:
            return []
        at, count = self._columns
        new = []
        for line in lines:
            cells = line.split(',')
            try:
                ms = float(cells[at]) if len(cells) == count else math.nan
            except ValueError:
                ms = math.nan
            if 0 < ms < 600_000:                                # false for nan and inf too
                new.append(ms)
            elif line:
                self.bad_rows += 1
        return new

    def poll(self, now):
        """{fps, frame_ms, worst_ms, low1, new}. fps and frame_ms: the last second of frames. worst_ms: the longest
        frame since the last look. low1: 1000 / the frame time that 99% of the last minute's frames stay under, as the
        emulator's own log has it. new: the frame times since the last look."""
        new = self._read()
        for ms in new:
            if len(self._times) == self._times.maxlen:
                self._sum -= self._times[0]
            self._times.append(ms)
            self._sum += ms
        while len(self._times) > 1 and self._sum > LOW_OVER * 1000:
            self._sum -= self._times.popleft()
        if new:
            self._last_new = now
        none = dict(fps=None, frame_ms=None, worst_ms=None, low1=None, new=new)
        if self._last_new is None or now - self._last_new > QUIET_AFTER:
            self.why = ('The game is not showing new frames.' if self._last_new is not None else
                        'The frame log is in a form this app does not know.' if self._header and not self._columns else
                        'Waiting for the first frame.' if self._tail.live else
                        'The game writes no frame log.')
            return none
        self.why = ''
        total = count = 0
        for ms in reversed(self._times):
            total += ms
            count += 1
            if total >= 1000:
                break
        low = None
        if len(self._times) >= 100:                             # fewer frames have no slowest 1%
            ordered = sorted(self._times)
            low = 1000 / ordered[min(len(ordered) - 1, int(len(ordered) * .99))]
        return dict(fps=count * 1000 / total, frame_ms=total / count, worst_ms=max(new) if new else None, low1=low, new=new)


_VRAM = re.compile(r'\bmemory: .*?\| vram (\d+) / (\d+) MB')
_CACHE = re.compile(r'\| texture cache (\d+) MB in (\d+) images')


class Diag:
    """What the emulator says about its own graphics memory, in bytes; None until it has said it."""

    def __init__(self, user_dir, started):
        self._tail = Tail(os.path.join(log_dir(user_dir), DIAG), started)
        self.budget = self.cache = None

    def poll(self):
        for line in self._tail.poll():
            if ' memory: ' not in line:
                continue
            vram, cache = _VRAM.search(line), _CACHE.search(line)
            if vram and int(vram.group(2)):
                self.budget = int(vram.group(2)) << 20
            if cache:
                self.cache = int(cache.group(1)) << 20
        return {'budget': self.budget, 'cache': self.cache}
