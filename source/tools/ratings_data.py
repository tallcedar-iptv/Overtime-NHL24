"""Dev-only data loader for the ratings model tools (stdlib only; never imported by the app, never packaged).

It joins a copy of the app's web cache (MoneyPuck.com, NHL.com, NHL Edge, AHL hockeytech) with the targets of an
external ratings.json copy.  The targets are only used to score or to fit; no player data lives in this repository.

  rows = build_rows(cache_dir, ratings_json_path, stock_map=None)    # one dict per rated player
  rec  = record_of(row)                                              # what ratings_model.rate() takes

`stock_map` ({NHL id: the stock NHL 24 roster overall}) is optional: it is the roster rating the app itself reads from
the user's roster.  A joined rows file (OT24_CI_ROWS) can be used instead of the cache copy.
"""
import json
import os
import unicodedata

REF_DATE = (2026, 12, 21)
SEASONS = ('2026', '2025', '2024')
CLUB = {'2026': '20262027', '2025': '20252026', '2024': '20242025'}


def norm(s):
    s = s.replace('\u00f8', 'o').replace('\u00d8', 'O')
    return ''.join(ch for ch in unicodedata.normalize('NFD', s) if unicodedata.category(ch) != 'Mn' and ch.isalpha()).lower()


def load_cache(cache_dir):
    mp, club, edge, roster, ahl = {}, {}, {}, {}, {}
    for name in sorted(os.listdir(cache_dir)):
        try:
            with open(os.path.join(cache_dir, name), encoding='utf-8') as fh:
                d = json.load(fh)
            u, b = d['url'], d['body']
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if 'moneypuck.com' in u:
            yr = int(u.split('seasonSummary/')[1][:4])
            mp[('goalies' if 'goalies' in u else 'skaters', yr)] = b['players']
        elif '/club-stats/' in u:
            s = b['season']
            for kind in ('skaters', 'goalies'):
                for pid, row in b[kind].items():
                    old = club.setdefault(pid, {}).get(s)
                    if old:
                        gp = (old.get('gamesPlayed') or 0) + (row.get('gamesPlayed') or 0)
                        for k in ('goals', 'assists', 'points', 'shots', 'penaltyMinutes', 'plusMinus', 'powerPlayGoals',
                                  'wins', 'saves', 'shotsAgainst', 'goalsAgainst', 'gamesStarted', 'shutouts'):
                            if k in row:
                                old[k] = (old.get(k) or 0) + row[k]
                        for k in ('avgTimeOnIcePerGame', 'avgShiftsPerGame'):
                            if k in row and gp:
                                old[k] = ((old.get(k) or 0) * (old.get('gamesPlayed') or 0)
                                          + row[k] * (row.get('gamesPlayed') or 0)) / gp
                        old['gamesPlayed'] = gp
                    else:
                        club[pid][s] = dict(row, kind=kind)
        elif '/edge/skater-comparison/' in u:
            edge[u.split('skater-comparison/')[1].split('/')[0]] = b
        elif '/roster/' in u:
            for p in b:
                roster[str(p['nhl'])] = p
        elif 'view=players' in u:
            s = b['season']
            for row in b['players'].values():
                ahl.setdefault(s, {}).setdefault((norm(row['name']), row.get('position') == 'G'), []).append(row)
    return mp, club, edge, roster, ahl


def build_rows(cache_dir, ratings_path, stock_map=None):
    mp, club, edge, roster, ahl = load_cache(cache_dir)
    with open(ratings_path, encoding='utf-8') as fh:
        ci = json.load(fh)
    out = []
    for c in ci:
        pid = str(c['id'])
        role = c['role']
        row = {k: c.get(k) for k in ('id', 'name', 'team', 'pos', 'role', 'gp', 'ovr', 'picked', 'groups')}
        row['mp'] = {y: mp.get(('goalies' if role == 'G' else 'skaters', int(y)), {}).get(pid) for y in SEASONS}
        row['club'] = {str(s): v for s, v in club.get(pid, {}).items()}
        row['edge'] = edge.get(pid)
        r = roster.get(pid)
        row['bio'] = {k: r.get(k) for k in ('birth', 'height', 'weight', 'position', 'hand')} if r else None
        row['stock'] = {'hflf': stock_map[pid]} if stock_map and pid in stock_map else None
        row['ahl'] = {}
        for s in sorted(ahl, reverse=True):
            cands = ahl[s].get((norm(c['name']), role == 'G'))
            if cands and len(cands) == 1:
                row['ahl'][str(s)] = cands[0]
        out.append(row)
    return out


def record_of(row):
    """The ratings_model input for a joined row (stock = the roster's first-seen overall when known)."""
    ahl = row.get('ahl') or {}
    return {'role': row['role'], 'pos': row['pos'], 'gp': row['gp'],
            'mp': [row['mp'].get(s) for s in SEASONS],
            'club': [row['club'].get(CLUB[s]) for s in SEASONS],
            'edge': row.get('edge'), 'bio': row.get('bio'),
            'ahl': [ahl[s] for s in sorted(ahl, reverse=True)[:3]],
            'start': (row.get('stock') or {}).get('hflf')}
