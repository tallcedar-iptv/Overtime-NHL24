"""Regenerate franchise_overall_weights.json from a STOCK NHL 24 roster copy (reference tool for tools/fit_overall.py).

Usage (never on a live save; copy the slot folder first):
  python -I franchise_fit_overall.py <path-to-source-dir> <roster-slot-folder-copy> <out.json>

Fits overall = intercept + sum(w * attribute) by least squares, pooled F (C/LW/RW), D (LD/RD) and G, on every rated,
named player whose stored overall (hFLF) is EA's own (a stock roster: no app ratings edits). Prints 5-fold
cross-validated exact / within-1 shares. Needs numpy (dev only; the app ships only the resulting numbers).
"""
import json
import sys

import numpy as np

sys.path.insert(0, sys.argv[1])
from nhl24_core import codec, players  # noqa: E402
from nhl24_core.world import World  # noqa: E402


def main(slot, out_path):
    w = World(bytearray(codec.SaveFile(slot).db))
    keys = {'F': list(players.SKATER_TAGS), 'D': list(players.SKATER_TAGS), 'G': list(players.GOALIE_TAGS)}
    data = {'F': [], 'D': [], 'G': []}
    for p in w.named():
        if p not in w.rated:
            continue
        g = w.group(p)
        data[g].append(([w.rating(p, players.tags(g)[k]) for k in keys[g]], w.overall(p)))
    out = {'_note': 'Our own least-squares fit of NHL 24 overall on card attributes (stock roster rows).'}
    for g, rows in data.items():
        a = np.array([r[0] + [1] for r in rows], float)
        y = np.array([r[1] for r in rows], float)
        idx = np.arange(len(y))
        exact = within = 0
        for k in range(5):
            te = idx % 5 == k
            c, *_ = np.linalg.lstsq(a[~te], y[~te], rcond=None)
            e = np.round(a[te] @ c) - y[te]
            exact += int((e == 0).sum())
            within += int((abs(e) <= 1).sum())
        c, *_ = np.linalg.lstsq(a, y, rcond=None)
        out[g] = {'intercept': round(float(c[-1]), 5), 'weights': {k: round(float(v), 5) for k, v in zip(keys[g], c[:-1])}}
        print(g, len(y), 'exact', round(exact / len(y), 3), 'within1', round(within / len(y), 4))
    with open(out_path, 'w') as f:
        json.dump(out, f, indent=1)


if __name__ == '__main__':
    main(sys.argv[2], sys.argv[3])
