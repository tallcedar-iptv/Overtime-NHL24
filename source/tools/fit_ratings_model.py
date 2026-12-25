"""Offline fit of the ratings model's constants (dev-only, stdlib only; never imported by the app, never packaged).

The data is NOT in this repository.  Give it your own copies:

  python tools/fit_ratings_model.py --raw CACHE_COPY --snapshot RATINGS_JSON_COPY [--stock STOCK.json] [--cv]
  python tools/fit_ratings_model.py --rows JOINED_ROWS.json [--cv] [--write]

  --raw        a COPY of the app's web cache (%LOCALAPPDATA%/OvertimeNHL24/cache/web)
  --snapshot   a COPY of an external ratings.json: used only as the fit target, never by the app
  --stock      optional {NHL id: roster overall} JSON: the roster rating the app reads from the user's roster
  --rows       a joined rows file instead of --raw/--snapshot (see ratings_data.py)
  --cv         held-out report: 5-fold by player, 3 seeds, every fold refits and runs the shipped `ratings_model.rate`
  --write      write nhl24_core/ratings_constants.py from the full fit

Skaters (F and D separately): season-blended per-hour rates -> six group ratings by ridge (lambda 8) on clipped
z-scores, trained on players with more than 3 games.  The same is done from NHL.com club stats alone (the fallback when
MoneyPuck.com is down).  Goalies: three groups, ridge lambda 15.  AHL: one overall by ridge on AHL per-game numbers.
"""
import argparse
import collections
import contextlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)

from nhl24_core import ratings_constants as K          # noqa: E402
from nhl24_core import ratings_model as M              # noqa: E402
import ratings_data as D                               # noqa: E402
import ratings_fit as F                                # noqa: E402

LAM_SK, LAM_G, LAM_AHL = 8.0, 15.0, 100.0
CONST_NAMES = ('SKATER', 'SKATER_CLUB_ONLY', 'GOALIE', 'AHL')


def _round_const(c):
    return {'features': c['features'], 'mu': F.rounded(c['mu'], 5), 'sd': F.rounded(c['sd'], 5),
            'intercept': F.rounded(c['intercept'], 4), 'coef': F.rounded(c['coef'], 4),
            **({'rate_mu': F.rounded(c['rate_mu'], 5)} if 'rate_mu' in c else {})}


def role_means(recs, kind):
    """Mean unshrunk per-hour rates of a role (the shrink target)."""
    blend = M._blend_mp if kind == 'mp' else M._blend_club
    make = M.season_rates if kind == 'mp' else M.club_season_rates
    key = 'mp' if kind == 'mp' else 'club'
    vs = []
    for rec in recs:
        v, _h = blend([make(m) for m in M._three(rec.get(key))], (1, 1, 1), 0.0, {})
        if v:
            vs.append(v)
    return {k: sum(v[k] for v in vs) / len(vs) for k in vs[0]}


def fit_skater(rows, role, kind, ref, edge=True):
    allr = [r for r in rows if r['role'] == role and not r['picked']]
    recs = [D.record_of(r) for r in allr]
    mu = role_means(recs, kind)
    x, y = [], []
    names = None
    for r, rec in zip(allr, recs):
        if r['gp'] <= M.K.LOW_GP:
            continue
        feat = M.skater_features(rec, ref, kind=kind, mu=mu, use_edge=edge)
        if feat is None:
            continue
        names = names or list(feat[0])
        x.append([feat[0][k] for k in names])
        y.append([r['groups'][g] for g in M.SKATER_GROUPS])
    mod = F.ridge(x, y, LAM_SK, K.Z_CLIP)
    return _round_const({'features': names, 'mu': mod['mu'], 'sd': mod['sd'], 'intercept': mod['intercept'],
                         'coef': mod['coef'], 'rate_mu': mu})


def fit_goalie(rows, ref):
    allr = [r for r in rows if r['role'] == 'G' and not r['picked']]
    x, y, names = [], [], None
    for r in allr:
        f = M.goalie_features(D.record_of(r), ref)[0]
        names = names or list(f)
        x.append([f[k] for k in names])
        y.append([r['groups'][g] for g in M.GOALIE_GROUPS])
    mod = F.ridge(x, y, LAM_G, K.Z_CLIP)
    return {**_round_const({'features': names, 'mu': mod['mu'], 'sd': mod['sd'], 'intercept': mod['intercept'],
                            'coef': mod['coef']}), 'season_w': [0.6, 0.3, 0.1]}


def ahl_sets(rows, ref):
    """AHL training sets: CI-rated players with little NHL ice time who have AHL numbers (call-ups)."""
    out = {}
    for label, roles in (('skater', ('F', 'D')), ('G', ('G',))):
        x, y, names = [], [], None
        for r in rows:
            if r['picked'] or r['role'] not in roles:
                continue
            rec = D.record_of(r)
            if r['role'] == 'G':
                if M.goalie_features(rec, ref)[1] >= 20:
                    continue
            else:
                feat = M.skater_features(rec, ref, mu=K.SKATER[r['role']]['rate_mu'])
                if feat and feat[2] >= 15:
                    continue
            f = M.ahl_features(rec['ahl'], r['role'], rec['start'], rec['bio'], ref)
            if f is None:
                continue
            names = names or list(f)
            x.append([f[k] for k in names])
            y.append([r['ovr']])
        out[label] = (names, x, y)
    return out


def fit_ahl(rows, ref):
    out = {}
    for label, (names, x, y) in ahl_sets(rows, ref).items():
        mod = F.ridge(x, y, LAM_AHL if len(y) >= 40 else 1e9, K.Z_CLIP)     # a handful of goalies: the mean only
        sts = sorted(r[names.index('start')] for r in x if r[names.index('has_start')])
        pick = (lambda v, q: v[min(len(v) - 1, int(q * len(v)))]) if sts else (lambda v, q: 0.0)
        out[label] = {'st_lo': round(pick(sts, 0.05), 2), 'st_hi': round(pick(sts, 0.25), 2), 'features': names, 'mu': F.rounded(mod['mu'], 5), 'sd': F.rounded(mod['sd'], 5),
                      'intercept': round(mod['intercept'][0], 3), 'coef': [round(c[0], 4) for c in mod['coef']]}
    return out


def fit_all(rows, ref):
    consts = {'SKATER': {r: fit_skater(rows, r, 'mp', ref) for r in 'FD'}}
    with use({'SKATER': consts['SKATER']}):
        consts['SKATER_CLUB_ONLY'] = {r: fit_skater(rows, r, 'club', ref) for r in 'FD'}
        consts['SKATER_NO_EDGE'] = {r: fit_skater(rows, r, 'mp', ref, edge=False) for r in 'FD'}   # no NHL Edge row
        consts['GOALIE'] = fit_goalie(rows, ref)
        consts['AHL'] = fit_ahl(rows, ref)
    return consts


@contextlib.contextmanager
def use(consts):
    old = {n: getattr(K, n, None) for n in consts}
    for n, v in consts.items():
        setattr(K, n, v)
    try:
        yield
    finally:
        for n, v in old.items():
            setattr(K, n, v)


def rate_rows(rows, ref, use_club=False, no_stock=False, no_edge=False):
    """[(row, Rating)] for the non-picked rows through the shipped pipeline."""
    out = []
    for r in rows:
        if r['picked']:
            continue
        rec = D.record_of(r)
        if use_club:
            rec['mp'] = [None, None, None]
            rec['mp_down'] = True
        if no_stock:
            rec['start'] = None
        if no_edge:
            rec['edge'] = None
        out.append((r, M.rate(rec, ref)))
    return out


def sc(sel):
    sel = [(r, rt) for r, rt in sel if rt.ovr is not None]
    return F.score([rt.ovr for _r, rt in sel], [r['ovr'] for r, _rt in sel])


def tables(res):
    out = {'all': sc(res)}
    for role in 'FDG':
        out[role] = sc([x for x in res if x[0]['role'] == role])
    for pos in ('C', 'LW', 'RW'):
        out[pos] = sc([x for x in res if x[0]['pos'] == pos])
    for lo, hi in ((0, 3), (4, 9), (10, 19), (20, 999)):
        out[f'gp {lo}-{hi}'] = sc([x for x in res if lo <= x[0]['gp'] <= hi])
    for conf in ('high', 'medium', 'low'):
        out[f'conf {conf}'] = sc([x for x in res if x[1].confidence == conf])
    out['gp>3 F'] = sc([x for x in res if x[0]['gp'] > 3 and x[0]['role'] == 'F'])
    out['gp>3 D'] = sc([x for x in res if x[0]['gp'] > 3 and x[0]['role'] == 'D'])
    out['kept'] = sum(1 for _r, rt in res if rt.ovr is None)
    return out


def cross_validate(rows, ref, seeds=(0, 1, 2), k=5, club=False, no_edge=False):
    """Held-out by player: each fold refits on the other folds and rates its own rows.  Mean of the seeds."""
    usable = [r for r in rows if not r['picked']]
    by_role = collections.defaultdict(list)
    for i, r in enumerate(usable):
        by_role[r['role']].append(i)
    runs = []
    for seed in seeds:
        fold_of = {}
        for ids in by_role.values():
            for f, idx in enumerate(F.folds(len(ids), k, seed)):
                for j in idx:
                    fold_of[ids[j]] = f
        res = []
        for f in range(k):
            train = [r for i, r in enumerate(usable) if fold_of[i] != f]
            test = [r for i, r in enumerate(usable) if fold_of[i] == f]
            with use(fit_all(train, ref)):
                res += rate_rows(test, ref, use_club=club, no_edge=no_edge)
        runs.append(tables(res))
    avg = {}
    for key in runs[0]:
        if isinstance(runs[0][key], dict):
            avg[key] = {m: round(sum(r[key][m] for r in runs if m in r[key]) / len(runs), 3)
                        for m in runs[0][key] if m != 'n'}
            avg[key]['n'] = runs[0][key].get('n')
        else:
            avg[key] = runs[0][key]
    return avg


def show(title, tab):
    print(f'== {title}')
    for key, v in tab.items():
        if isinstance(v, dict):
            print(f'  {key:10s} n={v.get("n")!s:>4} MAE {v.get("mae")}  +-1 {v.get("w1")}%  +-3 {v.get("w3")}%  '
                  f'exact {v.get("exact")}%  bias {v.get("bias")}')
        else:
            print(f'  {key}: {v}')


def load_rows(args):
    if args.rows:
        with open(args.rows, encoding='utf-8') as fh:
            return json.load(fh)
    stock = None
    if args.stock:
        with open(args.stock, encoding='utf-8') as fh:
            stock = {str(k): v for k, v in json.load(fh).items()}
    return D.build_rows(args.raw, args.snapshot, stock)


def ahl_report(rows, ref):
    """Held-out AHL numbers on the call-up population, against a constant guess."""
    lo, hi = K.AHL_CLIP
    print('== AHL (CI-rated call-ups only; deeper AHL players have no target)')
    for label, (_names, x, y) in ahl_sets(rows, ref).items():
        yy = [t[0] for t in y]
        pred = [max(lo, min(hi, p[0])) for p in
                F.cv_predict(x, y, LAM_AHL if len(y) >= 40 else 1e9, seeds=(0, 1, 2, 3, 4))]   # the model alone
        mean = sum(yy) / len(yy)
        print(f'  {label}: n={len(yy)} held-out', F.score(pred, yy), '| constant', F.score([mean] * len(yy), yy))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--rows')
    ap.add_argument('--raw')
    ap.add_argument('--snapshot')
    ap.add_argument('--stock')
    ap.add_argument('--cv', action='store_true')
    ap.add_argument('--write', action='store_true')
    args = ap.parse_args(argv)
    if not args.rows and not (args.raw and args.snapshot):
        ap.error('give --rows, or --raw and --snapshot')
    rows = load_rows(args)
    ref = D.REF_DATE
    consts = fit_all(rows, ref)
    with use(consts):
        show('full fit, in-sample (regression guard)', tables(rate_rows(rows, ref)))
        show('full fit, MoneyPuck.com down (club stats only), in-sample', tables(rate_rows(rows, ref, use_club=True)))
        show('full fit, NHL Edge missing for every player, in-sample', tables(rate_rows(rows, ref, no_edge=True)))
    if args.cv:
        show('held-out (5-fold by player, mean of 3 seeds)', cross_validate(rows, ref))
        show('held-out, MoneyPuck.com down', cross_validate(rows, ref, club=True))
        show('held-out, NHL Edge missing for every player', cross_validate(rows, ref, no_edge=True))
        ahl_report(rows, ref)
    if args.write:
        path = os.path.join(os.path.dirname(HERE), 'nhl24_core', 'ratings_constants.py')
        names = collections.OrderedDict(
            (n, getattr(K, n)) for n in ('SEASON_W', 'K_HOURS', 'Z_CLIP', 'K_SHRINK', 'MIN_HOURS', 'LOW_GP', 'SLUMP',
                                         'DROP_CAP', 'GROWTH', 'GOALIE_SV0', 'GOALIE_KS', 'GOALIE_GP_GATE',
                                         'AHL_CLIP', 'AHL_MIN_GP', 'AHL_MAX_MOVE'))
        names.update(consts)
        F.emit(path, names)
        print('wrote', path)
    return 0


if __name__ == '__main__':
    sys.exit(main())
