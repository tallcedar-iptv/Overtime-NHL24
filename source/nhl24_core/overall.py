"""NHL 24's overall from card attributes: our own least-squares fit (see docs/CORE24.md "Overall").

Franchise recomputes every player's overall from his attributes, so every write of hFLF must be value() of the
attributes written. Keys are players.SKATER_TAGS / players.GOALIE_TAGS names. Regenerate: tools/fit_overall.py.
Stdlib only, no I/O beyond reading the bundled weights file.
"""
import functools
import json
import math
import pathlib

MIN_OVR, MAX_OVR = 40, 99
CENTRE = 0.3
WEIGHTS_PATH = pathlib.Path(__file__).with_name('overall_weights.json')


def _load(path=WEIGHTS_PATH):
    """The fitted numbers as they are: a few weights are slightly negative (endurance, pokeCheck) and clipping them
    moves every raw value, which shifts where the rounding falls (87.5% exact instead of 95.4%)."""
    data = json.loads(pathlib.Path(path).read_text(encoding='utf-8'))
    return {k: (data[k]['intercept'], dict(data[k]['weights'])) for k in 'FDG'}


WEIGHTS = _load()
# solve() only moves attributes that raise the overall, so raw(make(x)) stays non-decreasing in x
POSITIVE = {k: {a: w for a, w in WEIGHTS[k][1].items() if w > 0} for k in 'FDG'}


def kind_of(group):
    """'F', 'D' or 'G' from a group letter (anything that is not D or G is a forward)."""
    return 'G' if group == 'G' else 'D' if group == 'D' else 'F'


def raw(kind, attrs):
    b, w = WEIGHTS[kind]
    return b + sum(x * attrs[k] for k, x in w.items())


def _round(v):
    return int(math.floor(v + 0.5))


def _clamp(v):
    return max(MIN_OVR, min(MAX_OVR, v))


def value(kind, attrs):
    """The overall NHL 24 shows for these attributes."""
    return _clamp(_round(raw(kind, attrs)))


MIN_MOVE = 0.01          # an attribute with less weight than this barely changes the overall, so it is left alone


def default_movable(kind, position=None):
    """The attributes a typed overall may move: weight >= MIN_MOVE. (`position` is unused: faceoffs weigh 0.004-0.008,
    below MIN_MOVE, so they never move, for a centre either.)"""
    return [k for k, x in POSITIVE[kind].items() if x >= MIN_MOVE]


def solve(kind, base, target, movable=None, profile=None):
    """(attrs, achieved): `base` shifted by one common x along `profile` (default 1.0) on `movable` keys (default:
    every key with weight >= MIN_MOVE) so value() == target, preferring a raw value within CENTRE of the integer."""
    target = _clamp(int(target))
    w = WEIGHTS[kind][1]
    up = POSITIVE[kind]
    if movable is not None:
        keys = [k for k in movable if k in base and k in up]
    else:
        keys = [k for k in default_movable(kind) if k in base]
    moved, v = _search(kind, tuple(base.items()), target, tuple(keys), tuple((profile or {}).get(k, 1.0) for k in keys))
    attrs = dict(base)
    attrs.update(zip(keys, moved))
    return attrs, v


@functools.lru_cache(maxsize=16384)
def _search(kind, items, target, keys, shares):
    """solve()'s work -> (the values of `keys`, the overall). Remembered, because one roster update works out its plan
    several times from the same players; the arguments are everything the answer depends on (WEIGHTS never change)."""
    base = dict(items)
    w = WEIGHTS[kind][1]
    scratch, seen = dict(base), {}

    pairs = tuple((base[k], s) for k, s in zip(keys, shares))

    def make(x, floor=math.floor):          # written out: this line runs millions of times in a roster update
        return tuple([1 if (n := floor(b + x * s + 0.5)) < 1 else 99 if n > 99 else n for b, s in pairs])

    def rate(values):                       # most shifts round to the same values: each set is added up once
        r = seen.get(values)
        if r is None:
            scratch.update(zip(keys, values))
            r = seen[values] = raw(kind, scratch)
        return r

    lo, hi = -99.0, 99.0
    for _ in range(40):                                   # raw(make(x)) is non-decreasing in x
        mid = (lo + hi) / 2
        if rate(make(mid)) < target:
            lo = mid
        else:
            hi = mid
    best = None
    for i in range(-75, 76):
        x = hi + i * 0.02
        a = make(x)
        r = rate(a)
        v = _clamp(_round(r))
        score = (abs(v - target), abs(r - _round(r)) > CENTRE, abs(x))
        if best is None or score < best[0]:
            best = (score, a, v)
    attrs, v = dict(base), best[2]
    attrs.update(zip(keys, best[1]))
    for _ in range(12):                    # a uniform shift rounds every attribute at once: nudge single attributes by 1
        r = raw(kind, attrs)
        if v == target and abs(r - _round(r)) <= CENTRE:
            break
        step = 1 if r < target else -1
        options = [(abs(r + step * w[k] - target), k, attrs[k] + step) for k in keys
                   if 1 <= attrs[k] + step <= 99]
        if not options:
            break
        _d, k, n = min(options)
        if abs(r + step * w[k] - target) >= abs(r - target):
            break
        attrs[k] = n
        v = _clamp(_round(raw(kind, attrs)))
    return tuple(attrs[k] for k in keys), v
