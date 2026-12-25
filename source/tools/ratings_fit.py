"""Small least-squares helpers for the offline ratings fit (stdlib only; dev-only, never imported by the app)."""
import math
import pprint
import random

HEADER = '''"""Fitted constants of the ratings model (generated: do not edit by hand).

Aggregate least-squares coefficients only: no player data, no ratings list, no statistics.  They come from one
offline fit of public raw statistics against an external rating list that is not part of this repository.
Regenerate with `python tools/fit_ratings_model.py --write` (needs the developer's own copies of the data; see
docs/CORE24.md, Ratings Model).  `nhl24_core/ratings_model.py` documents what they are used for.
"""

'''


def solve(a, b):
    """Solve a x = b (a: n x n list of lists, b: n x m) by Gaussian elimination with partial pivoting."""
    n = len(a)
    m = len(b[0])
    mat = [list(a[i]) + list(b[i]) for i in range(n)]
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(mat[r][c]))
        mat[c], mat[p] = mat[p], mat[c]
        piv = mat[c][c]
        for j in range(c, n + m):
            mat[c][j] /= piv
        for r in range(n):
            if r != c and mat[r][c]:
                f = mat[r][c]
                row_c = mat[c]
                row_r = mat[r]
                for j in range(c, n + m):
                    row_r[j] -= f * row_c[j]
    return [row[n:] for row in mat]


def column_stats(x):
    n, k = len(x), len(x[0])
    mu = [sum(r[j] for r in x) / n for j in range(k)]
    sd = [math.sqrt(sum((r[j] - mu[j]) ** 2 for r in x) / n) + 1e-9 for j in range(k)]
    return mu, sd


def standardise(x, mu, sd, clip):
    return [[max(-clip, min(clip, (r[j] - mu[j]) / sd[j])) for j in range(len(mu))] for r in x]


def ridge(x, y, lam, clip=3.0):
    """x: n x k, y: n x m.  Returns {'mu','sd','intercept','coef'} (coef: k x m on clipped z-scores)."""
    mu, sd = column_stats(x)
    z = standardise(x, mu, sd, clip)
    n, k, m = len(z), len(mu), len(y[0])
    ym = [sum(r[i] for r in y) / n for i in range(m)]
    a = [[0.0] * k for _ in range(k)]
    for r in z:
        for i in range(k):
            ri = r[i]
            ai = a[i]
            for j in range(i, k):
                ai[j] += ri * r[j]
    for i in range(k):
        for j in range(i):
            a[i][j] = a[j][i]
        a[i][i] += lam
    b = [[sum(z[r][i] * (y[r][c] - ym[c]) for r in range(n)) for c in range(m)] for i in range(k)]
    return {'mu': mu, 'sd': sd, 'intercept': ym, 'coef': solve(a, b), 'clip': clip}


def predict(model, x):
    z = standardise(x, model['mu'], model['sd'], model['clip'])
    k, m = len(model['mu']), len(model['intercept'])
    return [[model['intercept'][c] + sum(r[j] * model['coef'][j][c] for j in range(k)) for c in range(m)] for r in z]


def folds(n, k=5, seed=0):
    idx = list(range(n))
    random.Random(seed).shuffle(idx)
    return [idx[i::k] for i in range(k)]


def cv_predict(x, y, lam, seeds=(0, 1, 2), k=5, clip=3.0):
    """Held-out predictions by row (each row is one player), averaged over the seeds."""
    n, m = len(x), len(y[0])
    out = [[0.0] * m for _ in range(n)]
    for s in seeds:
        for f in folds(n, k, s):
            fs = set(f)
            tr = [i for i in range(n) if i not in fs]
            mod = ridge([x[i] for i in tr], [y[i] for i in tr], lam, clip)
            for i, p in zip(f, predict(mod, [x[i] for i in f])):
                for c in range(m):
                    out[i][c] += p[c] / len(seeds)
    return out


def score(pred, y):
    """MAE, share within 1 / within 3, exact share and bias of integer-rounded predictions."""
    d = [math.floor(p + 0.5) - t for p, t in zip(pred, y)]
    n = len(d)
    if not n:
        return {'n': 0}
    return {'n': n, 'mae': round(sum(abs(e) for e in d) / n, 3),
            'w1': round(100.0 * sum(abs(e) <= 1 for e in d) / n, 1),
            'w3': round(100.0 * sum(abs(e) <= 3 for e in d) / n, 1),
            'exact': round(100.0 * sum(e == 0 for e in d) / n, 1), 'bias': round(sum(d) / n, 2)}


def rounded(obj, nd=4):
    if isinstance(obj, float):
        return round(obj, nd)
    if isinstance(obj, (list, tuple)):
        return [rounded(v, nd) for v in obj]
    if isinstance(obj, dict):
        return {k: rounded(v, nd) for k, v in obj.items()}
    return obj


def emit(path, names):
    """Write the constants module: `names` is an ordered {NAME: value}."""
    lines = [HEADER]
    for name, value in names.items():
        lines.append(f'{name} = ' + pprint.pformat(value, width=116, compact=True, sort_dicts=False) + '\n\n')
    with open(path, 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(''.join(lines).rstrip('\n') + '\n')
