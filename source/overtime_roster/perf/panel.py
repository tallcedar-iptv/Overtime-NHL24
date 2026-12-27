"""What the two views look like: Overtime's dark panel and colours (web/css/tokens.css), drawn with GDI+. Sizes are in
design pixels of a 1080-line picture; `scale` makes them real ones. A figure at a problem level changes colour and gets
a mark beside it, so it does not depend on seeing the colour."""
import math

from .native import color

FONT, STRONG = 'Segoe UI', 'Segoe UI Semibold'      # Titillium Web is a web font here; GDI+ cannot read it
PANEL, STRIP = color('#0B0E14', 222), color('#3A3F47', 150)
ACCENT = color('#FF5D54')
TEXT, SOFT, FAINT = color('#F3F6FA'), color('#AEBAC8'), color('#9FABBA')
LEVEL = {0: TEXT, 1: color('#F8BF00'), 2: color('#FF5A7D')}     # --caution; --bad, lightened to read on the dark panel
TRACK, LINE = color('#BED2EB', 38), color('#BED2EB', 30)
FILL = {0: color('#A3ADB8'), 1: LEVEL[1], 2: LEVEL[2]}
GB = 1 << 30
NONE = 'n/a'

WIDE = 324                                          # the detailed view
COMPACT_H = 34


def num(value, form='{:.0f}', none=NONE):
    return none if value is None else form.format(value)


def share(used, total):
    return None if used is None or not total else used * 100 / total


def gb(value, none=NONE):
    return none if value is None else f'{value / GB:.1f}'


def grew(value):
    """'+0.4' GB; a change under 50 MB is none."""
    if value is None:
        return NONE
    value /= GB
    return '0.0' if abs(value) < .05 else f'{value:+.1f}'


def clock(seconds):
    s = int(seconds)
    return f'{s // 3600}:{s // 60 % 60:02}:{s % 60:02}'


def compact_cells(s):
    """[(label, value, level)] of the strip."""
    levels = s['levels']
    cells = [('FPS', num(s['fps']), levels.get('fps', 0)),
             ('1% LOW', num(s['low1']), levels.get('low1', 0)),
             ('GPU', num(s['gpu'], '{:.0f}%'), levels.get('gpu', 0)),
             ('VRAM', num(share(s['vram_used'], s['vram_total']), '{:.0f}%'), levels.get('vram', 0)),
             ('RAM', num(share(s['ram_used'], s['ram_total']), '{:.0f}%'), levels.get('ram', 0))]
    if levels.get('spill'):
        cells.append(('SPILL', f'{gb(s["game_shared"])} GB', levels['spill']))
    return cells


def rows(s):
    """[(label, value, the smaller words after it, level, a bar's % or None)] of the detailed view, None for a line."""
    lv = s['levels'].get
    vram, ram = share(s['vram_used'], s['vram_total']), share(s['ram_used'], s['ram_total'])
    start, late = s['since_start'], s['lately']
    temp = '' if s['gpu_temp'] is None else f'{s["gpu_temp"]:.0f} °C'
    if s['gpu_clock'] is not None:
        temp = f'{temp}  {s["gpu_clock"]:.0f} MHz'.strip()
    out = [
        ('Frame time', num(s['frame_ms'], '{:.1f} ms'), '' if s['worst_ms'] is None else f'worst {s["worst_ms"]:.0f}', 0, None),
        ('1% low', num(s['low1'], '{:.0f} FPS'), 'last minute', lv('low1', 0), None),
        None,
        ('Graphics card', num(s['gpu'], '{:.0f}%'), temp, max(lv('gpu', 0), lv('gpu_temp', 0)), None),
        ('VRAM', num(vram, '{:.0f}%'), '' if vram is None else f'{gb(s["vram_used"])} of {gb(s["vram_total"])} GB',
         lv('vram', 0), vram),
        ('VRAM data in RAM', num(s['game_shared'] and s['game_shared'] / GB, '{:.1f} GB'),
         f'{grew(late["shared"])} in {minutes(s)}' if late.get('shared') is not None else '', lv('spill', 0), None),
        None,
        ('Processor', num(s['cpu'], '{:.0f}%'), '' if s['cpu_game'] is None else f'game {s["cpu_game"]:.0f}%', lv('cpu', 0), None),
        ('RAM', num(ram, '{:.0f}%'), '' if ram is None else f'{gb(s["ram_used"])} of {gb(s["ram_total"])} GB', lv('ram', 0), ram),
        ("Game's own", num(s['game_private'] and s['game_private'] / GB, '{:.1f} GB'),
         '' if s['game_ws'] is None else f'{gb(s["game_ws"])} in RAM', 0, None),
        ('Disk as memory', num(s['paging'], '{:.0f}/s'), '', lv('paging', 0), None),
        None,
    ]
    for label, part in (('Since start', start), (f'Last {minutes(s)}', late)):
        if part:
            out.append((label, f'RAM {grew(part.get("ram"))}', f'VRAM {grew(part.get("vram"))} GB', 0, None))
    return out if out[-1] else out[:-1]


def minutes(s):
    return f'{max(1, round(s["lately_s"] / 60))} min'


def wrap(gfx, text, font, width):
    lines = ['']
    for word in text.split():
        longer = f'{lines[-1]} {word}'.strip()
        if lines[-1] and gfx.width(longer, font) > width:
            lines.append(word)
        else:
            lines[-1] = longer
    return [line for line in lines if line]


class Panel:
    """Lays a reading out. `size(gfx, reading, view)` -> (w, h) in pixels, then `draw` on a surface of that size."""

    def __init__(self, scale, key='F9'):
        self.s, self.key = scale, key

    def _fonts(self, gfx):
        k = self.s
        return (gfx.font(FONT, 13.5 * k), gfx.font(STRONG, 14.5 * k), gfx.font(STRONG, 12 * k), gfx.font(STRONG, 38 * k),
                gfx.font(FONT, 12.5 * k))

    # ---- the strip
    def _cells(self, gfx, s):
        label, value = gfx.font(FONT, 12.5 * self.s), gfx.font(STRONG, 16 * self.s)
        for name, text, lev in compact_cells(s):
            # room for the widest number, so the strip does not jump about
            room = max(gfx.width(text, value), gfx.width('000' if name == 'FPS' else '100%', value))
            yield name, text, lev, gfx.width(name, label), room, label, value

    def size(self, gfx, s, view):
        k = self.s
        if view == 'compact':
            return int(sum(a + b + 22 * k for _, _, _, a, b, _, _ in self._cells(gfx, s)) + 16 * k), int(COMPACT_H * k)
        small = self._fonts(gfx)[4]
        height = 98 + 48 + sum(9 if r is None else 25 if r[4] is not None else 20 for r in rows(s)) + 12
        notes = wrap(gfx, s['hint'] or s['fps_why'], small, (WIDE - 46) * k)
        return int(WIDE * k), int((height + (len(notes) * 17 + 12 if notes else 0)) * k)

    def draw(self, gfx, s, view, w, h, history=()):
        gfx.clear()
        gfx.fill_rect(0, 0, w, h, PANEL)
        gfx.fill_rect(0, 0, 3 * self.s, h, ACCENT)
        (self._compact if view == 'compact' else self._detailed)(gfx, s, w, h, history)

    def _mark(self, gfx, x, y, lev):
        """The sign beside a figure that is a problem: a triangle, filled for 2 and open for 1."""
        k = self.s
        points = [(x + 4.5 * k, y), (x + 9 * k, y + 8.5 * k), (x, y + 8.5 * k)]
        if lev == 2:
            gfx.fill_polygon(points, LEVEL[2])
        elif lev:
            gfx.lines(points + points[:2], 1.5 * k, LEVEL[1])

    def _compact(self, gfx, s, w, h, _history):
        k, x = self.s, 14 * self.s
        for name, text, lev, label_w, value_w, label, value in self._cells(gfx, s):
            gfx.text(name, x, 9.5 * k, label, SOFT)
            x += label_w + 6 * k
            gfx.text(text, x, 5.5 * k, value, FAINT if text == NONE else LEVEL[lev])
            if lev:
                self._mark(gfx, x + gfx.width(text, value) + 2 * k, 13 * k, lev)
            x += value_w + 16 * k

    # ---- the full view
    def _detailed(self, gfx, s, w, h, history):
        k = self.s
        body, strong, head, big, small = self._fonts(gfx)
        left, right = 16 * k, w - 14 * k
        gfx.fill_rect(3 * k, 0, w - 3 * k, 26 * k, STRIP)
        gfx.text('PERFORMANCE', left, 5 * k, head, TEXT)
        gfx.text(f'{clock(s["session"])}   {self.key}', left, 5 * k, head, SOFT, right - left, 2)

        lev = s['levels'].get('fps', 0)
        fps = num(s['fps'])
        gfx.text(fps, left, 26 * k, big, LEVEL[lev] if s['fps'] is not None else FAINT)
        x = left + gfx.width(fps, big) + 8 * k
        gfx.text('FPS', x, 52 * k, strong, SOFT)
        if lev:
            self._mark(gfx, x, 42 * k, lev)
        self._graph(gfx, history, left, 82 * k, right - left, 52 * k, small)

        y = 146 * k
        for row in rows(s):
            if row is None:
                gfx.fill_rect(left, y + 4 * k, right - left, max(1, k), LINE)
                y += 9 * k
                continue
            label, value, more, lev, bar = row
            gfx.text(label, left, y, body, SOFT)
            at = left + 134 * k
            gfx.text(value, at, y - 1 * k, strong, FAINT if value == NONE else LEVEL[lev])
            if lev:
                self._mark(gfx, at - 13 * k, y + 5 * k, lev)
            if more:
                gfx.text(more, left, y + .5 * k, small, SOFT, right - left, 2)
            y += 20 * k
            if bar is not None:
                gfx.fill_rect(left, y, right - left, 2 * k, TRACK)
                gfx.fill_rect(left, y, (right - left) * min(100, bar) / 100, 2 * k, FILL[lev])
                y += 5 * k
        notes = wrap(gfx, s['hint'] or s['fps_why'], small, (WIDE - 46) * k)
        if notes:
            y += 8 * k
            worst = max(s['levels'].values(), default=0) if s['hint'] else 0
            gfx.fill_rect(left, y + 2 * k, 2 * k, (len(notes) * 17 - 2) * k, FILL[worst])
            for line in notes:
                gfx.text(line, left + 10 * k, y, small, TEXT)
                y += 17 * k

    def _graph(self, gfx, history, x, y, w, h, font):
        """FPS over the last minute, one point a second, from 0 to 60 or what is needed; a second without a figure is
        a gap."""
        k = self.s
        highest = max((v for v in history if v is not None), default=0)
        top = 60 if highest <= 66 else math.ceil(highest / 30) * 30         # 60 FPS swings a little over 60
        plot = w - 26 * k
        for value in (top, top / 2):
            at = y + h * (1 - value / top)
            gfx.fill_rect(x, at, plot, max(1, k), LINE)
            gfx.text(f'{value:.0f}', x, at - 8 * k if value < top else at - 3 * k, font, FAINT, w, 2)
        gfx.fill_rect(x, y + h, plot, max(1, k), TRACK)
        part, n = [], 60
        for i, value in enumerate(list(history)[-n:] + [None]):
            if value is not None:
                part.append((x + plot * (i + n - min(n, len(history))) / (n - 1), y + h * (1 - min(1, value / top))))
                continue
            if len(part) > 1:
                gfx.lines(part, 2 * k, TEXT)
            part = []
