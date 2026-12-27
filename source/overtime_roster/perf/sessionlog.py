"""The session log: a CSV with one row every few seconds while NHL 24 runs, in the app's own folder, and a summary of one in
plain words. The newest 10 sessions are kept; a file stops growing at 2 MB (about 20 hours)."""
import csv
import datetime
import os
import re
import statistics

KEEP = 10
MAX_BYTES = 2 << 20
EVERY = 5.0                         # seconds a row covers
SETTLE = 180                        # seconds of loading at the start, left out of the lows and freezes
FREEZE = 400                        # ms; a single frame this long is seen as a freeze
MB, GB = 1 << 20, 1 << 30

NAME = re.compile(r'session-\d{8}-\d{6}-[a-z0-9.-]+\.csv')
COLUMNS = ('time', 't_s', 'fps', 'low1_fps', 'worst_ms', 'gpu_pct', 'gpu_temp_c', 'gpu_mhz', 'gpu_hot', 'vram_used_mb',
           'vram_total_mb', 'vram_budget_mb', 'game_vram_mb', 'game_shared_mb', 'picture_cache_mb', 'cpu_pct', 'cpu_game_pct',
           'ram_used_mb', 'ram_total_mb', 'game_private_mb', 'game_in_ram_mb', 'paging_per_s')
AVERAGED = {'gpu_pct': 'gpu', 'cpu_pct': 'cpu', 'cpu_game_pct': 'cpu_game', 'paging_per_s': 'paging'}
BYTES = {'vram_used_mb': 'vram_used', 'vram_total_mb': 'vram_total', 'vram_budget_mb': 'budget', 'game_vram_mb': 'game_vram',
         'game_shared_mb': 'game_shared', 'picture_cache_mb': 'cache', 'ram_used_mb': 'ram_used', 'ram_total_mb': 'ram_total',
         'game_private_mb': 'game_private', 'game_in_ram_mb': 'game_ws'}


def default_dir():
    """logs/perf in the app's folder (the same folder as app/paths.py, worked out here so that perf/ stands alone)."""
    home = os.environ.get('OT24_APP_DIR')
    if not home:
        base = os.environ.get('LOCALAPPDATA') or os.path.join(os.path.expanduser('~'), 'AppData', 'Local')
        home = os.path.join(base, 'OvertimeNHL24')
    return os.path.join(home, 'logs', 'perf')


def sessions(folder=None):
    """The session logs, newest first."""
    folder = folder or default_dir()
    try:
        names = [n for n in os.listdir(folder) if NAME.fullmatch(n)]
    except OSError:
        return []
    return [os.path.join(folder, n) for n in sorted(names, reverse=True)]


class SessionLog:
    """`add(reading)` with every reading of the sampler. A disk that does not take it ends the log, never the overlay."""

    def __init__(self, build, folder=None, every=EVERY, now=None):
        folder = folder or default_dir()
        self.every, self.error, self._file = every, '', None
        self._batch, self._from = [], None
        build = re.sub(r'[^a-z0-9.-]+', '-', str(build).lower()) or 'nhl24'
        stamp = (now or datetime.datetime.now()).strftime('%Y%m%d-%H%M%S')
        self.path = os.path.join(folder, f'session-{stamp}-{build}.csv')
        try:
            os.makedirs(folder, exist_ok=True)
            for again in ('', *(f'-{n}' for n in range(2, 100))):       # two starts within a second: two files
                try:
                    self.path = os.path.join(folder, f'session-{stamp}-{build}{again}.csv')
                    self._file = open(self.path, 'x', encoding='utf-8', newline='\n')
                    break
                except FileExistsError:
                    continue
            else:
                raise OSError(f'too many logs named {self.path}')
            self._write(COLUMNS)
            for old in sessions(folder)[KEEP:]:
                os.remove(old)
        except OSError as e:
            self.error = str(e)

    def _write(self, cells):
        self._file.write(','.join(cells) + '\n')
        self._file.flush()                                  # a crash of the app loses nothing

    def add(self, s):
        if self._from is None:
            self._from = s['t']
        self._batch.append(s)
        if s['t'] - self._from >= self.every:
            self.flush()

    def flush(self):
        batch, self._batch, self._from = self._batch, [], None
        if not batch or not self._file:
            return
        last, row = batch[-1], dict.fromkeys(COLUMNS, '')

        def put(name, value, digits=0):
            if value is not None:
                row[name] = f'{value:.{digits}f}'
        row['time'] = datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        put('t_s', last['session'])
        times = [ms for s in batch for ms in s.get('new') or ()]
        if times:
            put('fps', len(times) * 1000 / sum(times), 1)
            put('worst_ms', max(times), 1)
        put('low1_fps', last.get('low1'), 1)
        put('gpu_temp_c', last.get('gpu_temp'))
        put('gpu_mhz', last.get('gpu_clock'))
        if last.get('gpu_hot') is not None:
            row['gpu_hot'] = '1' if any(s.get('gpu_hot') for s in batch) else '0'
        for name, key in AVERAGED.items():
            values = [s[key] for s in batch if s.get(key) is not None]
            put(name, sum(values) / len(values) if values else None, 1)
        for name, key in BYTES.items():
            put(name, None if last.get(key) is None else last[key] / MB)
        try:
            self._write([row[name] for name in COLUMNS])
            if self._file.tell() >= MAX_BYTES:
                self._end()
        except OSError as e:
            self.error = str(e)
            self._end()

    def _end(self):
        file, self._file = self._file, None
        if file:
            try:
                file.close()
            except OSError as e:
                self.error = self.error or str(e)

    def close(self):
        self.flush()
        self._end()


# ---- in plain words

def read(path):
    """The rows as numbers (None where nothing was read); a row cut short by a crash is left out."""
    rows = []
    with open(path, encoding='utf-8', errors='replace', newline='') as f:
        for cells in csv.DictReader(f):
            if None in cells or None in cells.values():
                continue
            row = {'time': cells.get('time', '')}
            for name in COLUMNS[1:]:
                try:
                    row[name] = float(cells.get(name) or '')
                except ValueError:
                    row[name] = None
            if row['t_s'] is not None:
                rows.append(row)
    return rows


def _share(row, used, total):
    return row[used] * 100 / row[total] if row[used] is not None and row[total] else None


def _length(seconds):
    minutes, seconds = divmod(int(round(seconds)), 60)
    hours, minutes = divmod(minutes, 60)
    parts = [(hours, 'h'), (minutes, 'min'), (0 if hours or minutes >= 10 else seconds, 's')]
    return ' '.join(f'{n} {unit}' for n, unit in parts if n) or '0 s'


def _size(mb):
    return f'{mb / 1024:.1f} GB' if abs(mb) >= 100 else f'{mb:.0f} MB'


def _median(values):
    values = [v for v in values if v is not None]
    return statistics.median(values) if values else None


def _before(rows, at, seconds):
    """The row `seconds` before row `at`, or the first one."""
    want = rows[at]['t_s'] - seconds
    return next((rows[i] for i in range(at, -1, -1) if rows[i]['t_s'] <= want), rows[0])


def summarise(path):
    """What happened in a session: {text, minutes, typical_fps, low1, freezes: [{time, ms}], drops: [{at, time, seconds, fps, ram, vram, shared_mb,
    shared_grew_mb}], cause}. `text` is for the player. A drop: at least 10 seconds under 80% of the session's usual
    FPS; its figures are the lowest FPS and the highest memory of that time. `cause` is the state that held in most of the slow time and much less in the rest, or None."""
    rows = read(path)
    out = {'path': path, 'minutes': 0, 'typical_fps': None, 'low1': None, 'freezes': [], 'drops': [], 'cause': None}
    if len(rows) < 2:
        return dict(out, text='This session was too short to say anything.')
    step = max(1.0, _median(b['t_s'] - a['t_s'] for a, b in zip(rows, rows[1:])))
    length = rows[-1]['t_s'] - rows[0]['t_s'] + step
    out['minutes'] = round(length / 60, 1)
    typical = out['typical_fps'] = _median(r['fps'] for r in rows)
    text = [f'Watched for {_length(length)}.']

    runs = []                                               # [first row, last row] of each slow stretch
    if typical is not None:
        for i, r in enumerate(rows):
            if r['fps'] is not None and r['fps'] < typical * .8:
                if runs and r['t_s'] - rows[runs[-1][1]]['t_s'] <= 3 * step + 1:
                    runs[-1][1] = i
                else:
                    runs.append([i, i])
    runs = [run for run in runs if run[1] > run[0]]
    for first, last in runs:
        part = rows[first:last + 1]

        def highest(values):
            return max((v for v in values if v is not None), default=None)
        shared = highest(r['game_shared_mb'] for r in part)
        earlier = _before(rows, first, 300)['game_shared_mb']
        out['drops'].append({
            'at': rows[first]['t_s'], 'time': rows[first]['time'][11:16],
            'seconds': rows[last]['t_s'] - rows[first]['t_s'] + step,
            'fps': min(r['fps'] for r in part if r['fps'] is not None),
            'ram': highest(_share(r, 'ram_used_mb', 'ram_total_mb') for r in part),
            'vram': highest(_share(r, 'vram_used_mb', 'vram_total_mb') for r in part),
            'shared_mb': shared, 'shared_grew_mb': None if None in (shared, earlier) else shared - earlier})

    if typical is None:
        text.append('FPS was not recorded in this session.')
    else:
        text.append(f'FPS was usually {typical:.0f}.')
        play = [r for r in rows if r['t_s'] >= rows[0]['t_s'] + SETTLE]
        lows = [r for r in play if r['low1_fps'] is not None]
        if lows:
            least = min(lows, key=lambda r: r['low1_fps'])
            out['low1'] = _median(r['low1_fps'] for r in lows)
            text.append(f'1% lows were usually {out["low1"]:.0f} FPS, and {least["low1_fps"]:.0f} at the lowest ({least["time"][11:16]}).')
        out['freezes'] = [{'time': r['time'][11:16], 'ms': r['worst_ms']} for r in play if (r['worst_ms'] or 0) >= FREEZE]
        if out['freezes']:
            count, longest = len(out['freezes']), sorted(out['freezes'], key=lambda x: -x['ms'])[:5]
            text.append(f'The picture froze for {FREEZE / 1000:.1f} s or more at {count} moment{"s" if count > 1 else ""}, loading screens included'
                        f'{"; the longest" if count > len(longest) else ""}: '
                        + ', '.join(f'{x["ms"] / 1000:.1f} s at {x["time"]}' for x in longest) + '.')
        if not out['drops']:
            text.append('It never stayed low for 10 seconds or more.')
        else:
            slow = sum(d['seconds'] for d in out['drops'])
            count = len(out['drops'])
            text.append(f'It dropped {count} time{"s" if count > 1 else ""}, {_length(slow)} in all.')
            worst = sorted(sorted(out['drops'], key=lambda d: -d['seconds'])[:5], key=lambda d: d['at'])
            if count > len(worst):
                text.append('The 5 longest:')
            for d in worst:
                facts = []
                if d['ram'] is not None:
                    facts.append(f'RAM {d["ram"]:.0f}%')
                if d['vram'] is not None:
                    facts.append(f'graphics memory {d["vram"]:.0f}%')
                if d['shared_mb'] is not None:
                    grew = d['shared_grew_mb']
                    more = f' ({_size(grew)} more than 5 minutes before it)' if grew is not None and grew >= 50 else ''
                    facts.append(f'{_size(d["shared_mb"])} of graphics data in RAM{more}')
                text.append(f'- At {d["time"]}, {_length(d["at"])} into the game: down to {d["fps"]:.0f} FPS, for '
                            f'{_length(d["seconds"])}.' + (f' Highest then: {", ".join(facts)}.' if facts else ''))

    settled = next((r for r in rows if r['t_s'] >= rows[0]['t_s'] + 180), None)
    if settled and length >= 600:                           # the first 3 minutes are loading
        grew = []
        for name, words in (('vram_used_mb', 'graphics memory'), ('game_shared_mb', 'graphics data in RAM'),
                            ('ram_used_mb', 'RAM in use'), ('game_private_mb', "the game's own memory")):
            if None not in (settled[name], rows[-1][name]) and abs(rows[-1][name] - settled[name]) >= 100:
                change = rows[-1][name] - settled[name]
                grew.append(f'{words} {"+" if change > 0 else "-"}{_size(abs(change))}')
        text.append('From the 3rd minute to the end: ' + ', '.join(grew) + '.' if grew else
                    'Memory stayed about the same from the 3rd minute to the end.')

    out['cause'] = _cause(rows, runs)
    if out['cause']:
        text.append(CAUSES[out['cause']])
    elif out['drops']:
        text.append('No figure here was clearly different while it was slow, so this log does not show why.')
    return dict(out, text='\n'.join(text))


CAUSES = {
    'spill': 'It was slow mostly while graphics memory was full and data had moved into RAM. That points to graphics '
             'memory; restarting the game clears it.',
    'paging': 'It was slow mostly while RAM was full and Windows was reading memory back from the disk. That points to RAM; '
              'closing other programs helps.',
    'hot': 'It was slow mostly while the graphics card was slowing itself down because of heat.',
    'gpu': 'It was slow mostly while the graphics card was fully busy. Lower graphics settings help.',
    'cpu': 'It was slow mostly while the processor was fully busy.',
}


def _cause(rows, runs):
    """The state (a key of CAUSES) that held in at least half of the slow rows and 30 points less often in the others."""
    slow = {i for first, last in runs for i in range(first, last + 1)}
    if not slow:
        return None
    least = min((r['game_shared_mb'] for r in rows if r['game_shared_mb'] is not None and r['t_s'] >= rows[0]['t_s'] + 180),
                default=None)                               # what is always in RAM once the game has loaded

    def over(value, limit):
        return value is not None and value >= limit
    tests = {
        'spill': lambda r: over(_share(r, 'vram_used_mb', 'vram_total_mb'), 90) and least is not None
        and over(r['game_shared_mb'], least + 256),
        'paging': lambda r: over(_share(r, 'ram_used_mb', 'ram_total_mb'), 90) and over(r['paging_per_s'], 1000),
        'hot': lambda r: over(r['gpu_hot'], 1), 'gpu': lambda r: over(r['gpu_pct'], 97), 'cpu': lambda r: over(r['cpu_pct'], 90)}
    for name, test in tests.items():                        # the most telling first
        during = sum(test(rows[i]) for i in slow) / len(slow)
        others = [test(r) for i, r in enumerate(rows) if i not in slow]
        if during >= .5 and during - (sum(others) / len(others) if others else 0) >= .3:
            return name
    return None
