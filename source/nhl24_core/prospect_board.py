"""Real prospects in public-ranking order on the game's draft board, without raising anybody's ratings.

The prospects update writes each real prospect's role (QoMA), likelihood (mBef, 1..6) and the attributes behind his
current overall. The model derives all three from one number, his place (where he would go in an ordinary NHL draft),
plus a few hand-set extras that are not monotone in that place (+1 overall a year past 19, +1 likelihood for thin
stats). So two players of one class can end up in the opposite order on the board to the public lists.

`calibrate` hands the class's OWN set of (role, likelihood, overall) values out again, per draft class and position
group (F, D, G), in real-board order: the public consensus rank where a player is on public lists, else the model's
place (both are on the scale of an NHL draft position). It is a permutation: every value the model produced is used
exactly once, so each class's distribution of overall, role, likelihood and peak is unchanged. Nobody's potential is
raised; only who carries which value changes.

The optional certainty step (`certainty=N`) then gives the first N of each class's real board who have strong public
evidence one likelihood step (never a role, never the overall). It is the only step that can raise a peak.

How NHL 24 sorts its draft board is not published. `BOARD_KEY` below is the one assumption this module makes about the
game; `probe` checks it against board positions a player read in a new Franchise (`tools/draft_board_probe.py`).

Pure functions, stdlib only. Input: `prospect_update.load_plan()['entries']`; output: new entries (copies).
See docs/PROSPECTS.md "Draft-board order".
"""
from __future__ import annotations

import copy
import datetime as _dt
import math

from . import prospect_model as pm

# --- the game's board order: THE assumption ---------------------------------------------------------------------------
# A sort key over (role, likelihood, overall), best first. 'tier' is what prospect_model's own comment says (role
# first, then likelihood, then overall); 'overall' is what CHANGELOG 0.1.23 says ("the game's draft ranking follows
# current overall"). Neither has a source. Change BOARD_KEY to what tools/draft_board_probe.py reports; nothing else
# has to change.
BOARD_KEYS = {
    'tier': lambda role, lik, ovr: (role, lik, -ovr),
    'overall': lambda role, lik, ovr: (-ovr, role, lik),
}
BOARD_KEY = 'tier'

PREFER = 'consensus'               # public consensus rank where there is one, else the model's place
CERTAINTY = 32                     # players per class the certainty step looks at (one NHL first round)
GAME_DRAFT_DAY = {2024: '2024-06-28', 2025: '2025-06-27', 2026: '2026-06-26', 2027: '2027-06-25', 2028: '2028-06-23'}
SHIFT = 3                          # timeshift.default_offset(): the real 2027 class is the game's 2024 draft


def board_key(triple, key=None):
    """The game's board key of a (role, likelihood, overall) triple, under BOARD_KEY (or `key`): lower is higher."""
    return BOARD_KEYS[key or BOARD_KEY](*triple)


# --- reading entries --------------------------------------------------------------------------------------------------
def real_class(entry, target=2027):
    from . import prospect_update     # it imports this module when the board order is on
    return prospect_update._draft_class_year(entry['prospect'], {'target_year': target})


def consensus(entry):
    return (entry['prospect'].get('derived') or {}).get('consensus_rank')


def rank_count(entry):
    return int((entry['prospect'].get('derived') or {}).get('rank_count') or 0)


def nhl_pick(entry):
    d = (entry['prospect'].get('status') or {}).get('draft') or {}
    pick = d.get('overall') or d.get('pick')
    return pick if isinstance(pick, int) and pick > 0 else None


def place(entry):
    return float(entry['result']['detail'].get('place') or pm.NO_PLACE)


def key_of(result):
    """(role, likelihood, overall) of a model result."""
    return (int(result['potential_tier']['code']), int(result['potential_letter']['raw_field_value']),
            int(result['projected_current_ovr']))


def game_age(entry, target=2027):
    """Age on the game's draft day, on the shifted calendar (= real age at the real draft)."""
    born = entry['prospect']['identity']['birth_date']
    cls = real_class(entry, target)
    day = _dt.date.fromisoformat(GAME_DRAFT_DAY.get(cls - SHIFT, f'{cls - SHIFT}-06-27'))
    y, m, d = (int(x) for x in born.split('-'))
    return (day - _dt.date(y - SHIFT, m, 28 if (m, d) == (2, 29) else d)).days / 365.25


# --- the real board ---------------------------------------------------------------------------------------------------
def real_order(entries, prefer=PREFER):
    """Entries sorted best first: by public consensus rank where there is one (prefer='consensus'), else by the model's
    place; prefer='place' uses the model's place for everybody. Ties go by place, then name, so the order is stable."""
    def k(e):
        c = consensus(e)
        p = c if (prefer == 'consensus' and c) else place(e)
        return (p, place(e), e['result']['name'])
    return sorted(entries, key=k)


def _rewrite(result, role, lik, ovr):
    """A copy of a model result with another role, likelihood and overall; peak, groups and attribute targets follow the
    model's own rules (peak = the game's peak for the role and likelihood, never under the overall)."""
    out = copy.deepcopy(result)
    group = out['group']
    role = min(role, max(pm.ROLE_WORDS[group]))
    out['potential_tier']['code'] = role
    out['potential_tier']['name'] = pm.ROLE_WORDS[group].get(role, f'Role {role}')
    out['potential_letter'] = pm._likelihood_block(lik)
    out['projected_current_ovr'] = ovr
    out['projected_peak_ovr'] = max(ovr, pm.GAME_PEAK[role][lik - 1])
    groups = pm.groups_for_projection(group, out['position'], ovr, out['player_type']['code'], out.get('confidence'))
    out['groups'] = groups
    out['attribute_targets'] = pm.attribute_targets(group, out['position'], groups)
    out['game_fields'].update({'overall': ovr, 'role': role, 'potential': out['potential_letter']['value']})
    return out


def strong_evidence(entry):
    """Public evidence that a player belongs high: two or more public lists, or an NHL first- or second-round pick whose
    scoring the model could read (high or medium confidence)."""
    if rank_count(entry) >= 2:
        return True
    pick = nhl_pick(entry)
    return bool(pick and pick <= 64 and entry['result'].get('confidence') in ('high', 'medium'))


def calibrate(entries, *, prefer=PREFER, certainty=0, target=2027, key=None):
    """(new entries, log): each class's own (role, likelihood, overall) values handed out again in real-board order.

    Per real draft class and position group the class's triples are sorted best first by `board_key` and given to the
    players in `real_order(prefer)`: a permutation, so each class's distributions are unchanged.
    `certainty` = N > 0: afterwards the first N of each class's real board (all groups together) with
    `strong_evidence` get one likelihood step (never below 1; never a role or the overall).
    The log has one row per change: name, prospect_id, class, group, step ('order' or 'certainty'), before, after.
    """
    out = [dict(e) for e in entries]
    log = []
    buckets = {}
    for e in out:
        buckets.setdefault((real_class(e, target), e['result']['group']), []).append(e)
    for (cls, group), members in sorted(buckets.items()):
        triples = sorted((key_of(e['result']) for e in members), key=lambda t: board_key(t, key))
        for e, t in zip(real_order(members, prefer), triples):
            before = key_of(e['result'])
            if t != before:
                e['result'] = _rewrite(e['result'], *t)
                log.append({'name': e['result']['name'], 'prospect_id': e['prospect'].get('prospect_id'),
                            'class': cls, 'group': group, 'step': 'order', 'before': before, 'after': t})
    if certainty:
        classes = {}
        for e in out:
            classes.setdefault(real_class(e, target), []).append(e)
        for cls, members in sorted(classes.items()):
            for e in real_order(members, prefer)[:certainty]:
                role, lik, ovr = key_of(e['result'])
                if lik > 1 and strong_evidence(e):
                    e['result'] = _rewrite(e['result'], role, lik - 1, ovr)
                    log.append({'name': e['result']['name'], 'prospect_id': e['prospect'].get('prospect_id'),
                                'class': cls, 'group': e['result']['group'], 'step': 'certainty',
                                'before': (role, lik, ovr), 'after': (role, lik - 1, ovr)})
    return out, log


# --- what the game might sort by (for the probe) ----------------------------------------------------------------------
# Each returns a sort key over a board row, best first. None of these is confirmed for NHL 24. H1 and H2 are the two
# BOARD_KEYS; H3 and H4 are there so that a board neither of them explains is noticed.
HYPOTHESES = {
    'H1 tier>likelihood>overall': lambda r: board_key((r['tier'], r['lik'], r['ovr']), 'tier'),
    'H2 overall': lambda r: board_key((r['tier'], r['lik'], r['ovr']), 'overall'),
    'H3 shown peak>overall': lambda r: (-r['peak'], -r['ovr']),
    'H4 age-discounted': lambda r: (r['tier'] + max(0.0, r['age'] - 18.5) / 1.5, r['lik'], -r['ovr']),
}
KEY_OF_HYPOTHESIS = {'H1 tier>likelihood>overall': 'tier', 'H2 overall': 'overall'}


def board_rows(entries, target=2027):
    rows = []
    for e in entries:
        t, lik, ovr = key_of(e['result'])
        rows.append({'name': e['result']['name'], 'pos': e['result']['position'], 'group': e['result']['group'],
                     'class': real_class(e, target), 'tier': t, 'lik': lik, 'ovr': ovr,
                     'peak': int(e['result']['projected_peak_ovr']), 'age': round(game_age(e, target), 2),
                     'place': place(e), 'consensus': consensus(e), 'pick': nhl_pick(e)})
    return rows


def _avg_ranks(values):
    """1-based ranks; equal values share their average rank."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    n = 0
    while n < len(order):
        m = n
        while m + 1 < len(order) and values[order[m + 1]] == values[order[n]]:
            m += 1
        for j in range(n, m + 1):
            ranks[order[j]] = (n + m) / 2 + 1
        n = m + 1
    return ranks


def expected_ranks(rows, hypothesis):
    """Board position (1 best) of each row under a hypothesis; tied rows share their average position (the game's
    tie-break is unknown)."""
    return _avg_ranks([HYPOTHESES[hypothesis](r) for r in rows])


def spearman(a, b):
    if len(a) < 3:
        return float('nan')
    ra, rb = _avg_ranks(a), _avg_ranks(b)
    ma, mb = sum(ra) / len(ra), sum(rb) / len(rb)
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    va = math.sqrt(sum((x - ma) ** 2 for x in ra))
    vb = math.sqrt(sum((y - mb) ** 2 for y in rb))
    return cov / (va * vb) if va and vb else float('nan')


def kendall_tau_b(a, b):
    conc = disc = ta = tb = 0
    for i in range(len(a)):
        for j in range(i + 1, len(a)):
            da, db = a[i] - a[j], b[i] - b[j]
            if da == 0 and db == 0:
                continue
            if da == 0:
                ta += 1
            elif db == 0:
                tb += 1
            elif (da > 0) == (db > 0):
                conc += 1
            else:
                disc += 1
    denom = math.sqrt((conc + disc + ta) * (conc + disc + tb))
    return (conc - disc) / denom if denom else float('nan')


def distribution(rows):
    """Mean and spread of overall, peak, role and likelihood over board rows (to show nothing was inflated)."""
    def stats(vals):
        vals = sorted(vals)
        n = len(vals)
        q = lambda p: vals[min(n - 1, int(p * (n - 1) + 0.5))]  # noqa: E731
        return {'n': n, 'mean': round(sum(vals) / n, 3), 'p10': q(0.1), 'p50': q(0.5), 'p90': q(0.9),
                'max': vals[-1]}
    return {f: stats([r[k] for r in rows])
            for f, k in (('overall', 'ovr'), ('peak', 'peak'), ('tier', 'tier'), ('likelihood', 'lik'))}


# --- the in-game probe ------------------------------------------------------------------------------------------------
PROBE_ANCHORS = ('Landon DuPont', 'Michael Hage', 'Dean Letourneau')


def probe_players(rows, k=12, within=80):
    """Names worth looking up on the board: the anchors, then (greedily) the players that add the most pairs the two
    BOARD_KEYS put in opposite order (then the ones the keys place furthest apart), among those either key puts in
    its first `within`. Players tied with one already
    chosen under either key are skipped, since a tie tells nothing."""
    ranks = [expected_ranks(rows, h) for h in KEY_OF_HYPOTHESIS]
    names = [r['name'] for r in rows]
    chosen = [names.index(n) for n in PROBE_ANCHORS if n in names]
    pool = [i for i in range(len(rows)) if min(r[i] for r in ranks) <= within and i not in chosen]

    def gain(i):
        n = 0
        for j in chosen:
            a, b = (r[i] - r[j] for r in ranks)
            if a == 0 or b == 0:
                return -1
            n += (a > 0) != (b > 0)
        return n
    while len(chosen) < k and pool:
        best = max(pool, key=lambda i: (gain(i), abs(ranks[0][i] - ranks[1][i]), -min(r[i] for r in ranks)))
        if gain(best) < 0:
            break
        chosen.append(best)
        pool.remove(best)
    return [names[i] for i in chosen]


def probe(rows, observed):
    """Which hypothesis explains the board a player saw.

    observed: {name: board position seen in a new Franchise} for a handful of real prospects. Generated players in
    between do not matter: only the ORDER of the named real players is compared. Returns [(hypothesis, Kendall tau-b),
    ...] best first; a hypothesis with no comparable pair scores nan and comes last.
    """
    by_name = {r['name']: i for i, r in enumerate(rows)}
    names = [n for n in observed if n in by_name]
    seen = [observed[n] for n in names]
    out = []
    for h in HYPOTHESES:
        ranks = expected_ranks(rows, h)
        out.append((h, kendall_tau_b(seen, [ranks[by_name[n]] for n in names])))
    return sorted(out, key=lambda t: -(t[1] if t[1] == t[1] else -9))


def decisive_pairs(rows, observed):
    """Pairs of seen players that the two BOARD_KEYS put in opposite order, and which key the board agreed with:
    {'tier': n, 'overall': n}. Ties on either side are left out (the game's tie-break is unknown)."""
    by_name = {r['name']: i for i, r in enumerate(rows)}
    names = [n for n in observed if n in by_name]
    ranks = {k: expected_ranks(rows, h) for h, k in KEY_OF_HYPOTHESIS.items()}
    votes = {k: 0 for k in ranks}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            seen = observed[a] - observed[b]
            pred = {k: r[by_name[a]] - r[by_name[b]] for k, r in ranks.items()}
            if seen == 0 or any(v == 0 for v in pred.values()) or (pred['tier'] > 0) == (pred['overall'] > 0):
                continue
            for k, v in pred.items():
                votes[k] += (v > 0) == (seen > 0)
    return votes


def verdict(rows, observed, need=3, share=0.75):
    """The BOARD_KEY the board supports, or None when it did not tell them apart: at least `need` decisive pairs, and
    `share` of them for one key. None as well when the age-discounted hypothesis fits the whole order better than both
    keys (then reordering would not help; see docs/PROSPECTS.md)."""
    votes = decisive_pairs(rows, observed)
    total = sum(votes.values())
    if total < need:
        return None
    key = max(votes, key=votes.get)
    if votes[key] < share * total:
        return None
    scores = dict(probe(rows, observed))
    age = scores.get('H4 age-discounted', float('nan'))
    if age == age and all(age > scores[h] for h in KEY_OF_HYPOTHESIS):
        return None
    return key
