"""One reading of everything, about once a second, and what is a problem. No window and no drawing here.

A reading is a dict; a figure that could not be read is None. Bytes, percent, degrees Celsius, milliseconds.

| Key | |
|---|---|
| `t` | seconds since the overlay started watching |
| `session` | seconds since the game started |
| `fps` `frame_ms` `worst_ms` `low1` `fps_why` | the frame log (frames.py) |
| `gpu` `gpu_temp` `gpu_clock` `gpu_hot` `gpu_name` `gpu_built_in` | the graphics card |
| `vram_used` `vram_total` | the card's memory, all programs |
| `game_vram` `game_shared` | the game's graphics memory on the card, and in the PC's RAM |
| `budget` `cache` | what Windows lets the game have on the card, and the emulator's picture cache (its own log) |
| `cpu` `cpu_game` | % of the whole processor |
| `ram_used` `ram_total` `game_private` `game_ws` | memory |
| `paging` | pages a second read back from the disk |
| `since_start` `lately` | {`ram`, `vram`, `shared`, `private`}: growth; `lately_s` is how many seconds `lately` covers |
| `levels` | {figure: 1 (watch) or 2 (problem)} |
| `hint` | one line in plain words, or '' |
"""
import collections
import time

from . import frames, gpu, winperf

MB, GB = 1 << 20, 1 << 30
TREND_STEP, TREND_OVER = 10.0, 600.0        # growth "lately": one look every 10 s, over 10 minutes
GROWTH = {'ram': 'ram_used', 'vram': 'vram_used', 'shared': 'game_shared', 'private': 'game_private'}

# figure -> (watch from, problem from)
LIMITS = {'gpu': (97, None), 'gpu_temp': (83, 87), 'vram': (90, 96), 'ram': (90, 95), 'cpu': (90, 97),
          'paging': (1000, 5000), 'spill': (256 * MB, GB)}
FPS_SHARE = (.9, .75)                       # of the target


def percent(used, total):
    return None if used is None or not total else used * 100 / total


def level(name, value):
    watch, problem = LIMITS[name]
    if value is None:
        return 0
    return 2 if problem is not None and value >= problem else 1 if value >= watch else 0


def rate(s, target=60):
    """(levels, hint) of a reading."""
    vram, ram = percent(s.get('vram_used'), s.get('vram_total')), percent(s.get('ram_used'), s.get('ram_total'))
    out = {'gpu': level('gpu', s.get('gpu')), 'gpu_temp': level('gpu_temp', s.get('gpu_temp')), 'vram': level('vram', vram),
           'ram': level('ram', ram), 'cpu': level('cpu', s.get('cpu')), 'paging': level('paging', s.get('paging'))}
    fps, low = s.get('fps'), s.get('low1')
    for name, value in (('fps', fps), ('low1', low)):
        if value is not None:
            out[name] = 2 if value < target * FPS_SHARE[1] else 1 if value < target * FPS_SHARE[0] else 0
    if s.get('gpu_hot'):
        out['gpu_temp'] = 2
    # graphics data always has a part in RAM (uploads, the copy for a laptop's screen): only growth while the card is
    # nearly full means it no longer fits
    grew = (s.get('lately') or {}).get('shared')
    full = out['vram'] > 0
    out['spill'] = level('spill', grew) if full else 0
    if s.get('gpu_built_in') and s.get('game_shared'):
        hint = 'The game runs on the built-in graphics chip, not on the graphics card.'
    elif out['spill']:
        hint = 'Graphics memory is full and spilling into RAM. Restarting the game clears it.'
    elif out['ram'] and out['paging']:
        hint = 'RAM is full: Windows is using the disk instead.'
    elif s.get('gpu_hot'):
        hint = 'The graphics card is too hot and slows itself down.'
    elif full:
        hint = 'Graphics memory is nearly full.'
    elif out['ram']:
        hint = 'RAM is nearly full.'
    elif out.get('fps') and out['gpu']:
        hint = 'The graphics card is at its limit.'
    elif out.get('fps') and out['cpu']:
        hint = 'The processor is at its limit.'
    else:
        hint = ''
    return {k: v for k, v in out.items() if v}, hint


class Growth:
    """How much the memory figures grew since the start, and over the last 10 minutes."""

    def __init__(self):
        self.first, self.looks, self.next = {}, collections.deque(), 0.0

    def add(self, t, s):
        now = {name: s.get(key) for name, key in GROWTH.items()}
        if s.pop('moved', False):                   # another card: its figures do not continue the old card's
            self.first.pop('vram', None)
            self.first.pop('shared', None)
            self.looks.clear()
        for name, value in now.items():
            if value is not None:
                self.first.setdefault(name, value)
        if t >= self.next or not self.looks:
            self.looks.append((t, now))
            self.next = t + TREND_STEP
            while len(self.looks) > 2 and t - self.looks[1][0] >= TREND_OVER:
                self.looks.popleft()

        def grew(start):
            return {n: None if v is None or start.get(n) is None else v - start[n] for n, v in now.items()}
        began, then = self.looks[0]
        return {'since_start': grew(self.first), 'lately': grew(then) if t - began >= 60 else {}, 'lately_s': t - began}


class Sampler:
    """`sample()` reads everything once. Raises OSError at the start when the game's process cannot be opened."""

    def __init__(self, pid, user_dir, target_fps=60, clock=time.monotonic):
        self.process = winperf.Process(pid)
        self.clock, self.target = clock, target_fps
        self.began = clock()
        self.frames = frames.Frames(user_dir, self.process.started)
        self.diag = frames.Diag(user_dir, self.process.started)
        self.gpu = gpu.Gpu()
        self.growth = Growth()
        self.counters = None
        self._count()
        self.process.cpu()

    def _count(self):
        """The performance counters this card needs (again after the game turned out to use another card)."""
        if self.counters:
            self.counters.close()
        paths = dict(self.gpu.paths(self.process.pid), paging='\\Memory\\Pages Input/sec')
        try:
            self.counters = winperf.Counters(paths)
        except OSError:
            self.counters = None

    def sample(self):
        counted = self.counters.read() if self.counters else {}
        s = {'t': self.clock() - self.began, 'session': max(0.0, time.time() - self.process.started)}
        s.update(self.frames.poll(self.clock()), fps_why=self.frames.why)
        s.update(self.diag.poll())
        s.update(self.gpu.read(counted))
        s['cpu'], s['cpu_game'] = self.process.cpu()
        s['ram_used'], s['ram_total'] = self.process.system_memory()
        s['game_private'], s['game_ws'] = self.process.memory()
        s['paging'] = next(iter(counted.get('paging', {}).values()), None)
        if s['moved']:
            self._count()
        s.update(self.growth.add(s['t'], s))
        s['levels'], s['hint'] = rate(s, self.target)
        return s

    def close(self):
        if self.counters:
            self.counters.close()
        self.gpu.close()
        self.process.close()
