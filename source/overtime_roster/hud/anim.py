"""Easing and timeline helpers for the in-game overlay. Pure functions of time: no Windows, no drawing (unit-tested)."""
import math


def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def lerp(a, b, k):
    return a + (b - a) * k


def span(t, start, end):
    """0..1 progress of `t` through [start, end]; 0 before, 1 after."""
    return 0.0 if end <= start else clamp((t - start) / (end - start))


def out_cubic(k):
    return 1 - (1 - k) ** 3


def in_cubic(k):
    return k ** 3


def in_out_cubic(k):
    return 4 * k ** 3 if k < .5 else 1 - (-2 * k + 2) ** 3 / 2


def out_back(k, s=1.9):
    k -= 1
    return 1 + (s + 1) * k ** 3 + s * k ** 2


def out_elastic(k):
    if k <= 0 or k >= 1:
        return clamp(k)
    return 2 ** (-9 * k) * math.sin((k * 10 - .75) * (2 * math.pi) / 3) + 1


def pulse(k):
    """0 -> 1 -> 0 over k in 0..1 (a flash)."""
    return math.sin(clamp(k) * math.pi)


class Toast:
    """A line of text: slides in, waits, slides out. `shown(now)` is 0..1 (how far in), `done(now)` when gone."""
    IN, OUT = .35, .45

    def __init__(self, head, text, now, hold=6.0):
        self.head, self.text, self.t0, self.hold = head, text, now, hold

    def shown(self, now):
        t = now - self.t0
        if t < self.IN:
            return out_cubic(span(t, 0, self.IN))
        out_start = self.IN + self.hold
        return 1 - in_cubic(span(t, out_start, out_start + self.OUT))

    def done(self, now):
        return now - self.t0 > self.IN + self.hold + self.OUT
