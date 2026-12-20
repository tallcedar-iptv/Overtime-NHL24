"""The attribute-based rating refresh (rating_refresh.py): buckets, confidence flags, the 3-point threshold, the
overall following the attributes, and the fail-closed format check. Made-up numbers over real roster copies: no test
uses the network."""
from nhl24_core import players, rating_refresh as rr
from nhl24_core.world import NUMBERS, World

SEASONS = (20262027, 20252026, 20242025)


def members_of(r, pos, code, n=None):
    out = []
    for number in NUMBERS.values():
        for p in r.team(number)['players']:
            if p['position'] == pos and p['type'] == code:
                out.append((p['id'], number))
    return out[:n] if n else out


def rows_for(s, seasons=SEASONS):
    """A season's numbers for a skill s (0 worst .. 1 best) over up to three seasons."""
    rows = {}
    for i, season in enumerate(seasons):
        g = 30 if i == 0 else 82
        goals = round(g * (0.05 + 0.45 * s), 2)
        assists = round(g * (0.08 + 0.55 * s), 2)
        rows[season] = {'gamesPlayed': g, 'goals': goals, 'assists': assists, 'points': goals + assists,
                        'shots': round(g * (0.8 + 2.8 * s), 2), 'powerPlayGoals': round(g * (0.01 + 0.14 * s), 2),
                        'penaltyMinutes': round(g * (0.2 + 0.5 * s), 2), 'plusMinus': round(g * (-0.2 + 0.5 * s), 2),
                        'avgTimeOnIcePerGame': 60 * (10 + 9 * s), 'faceoffWinPctg': 0.35 + 0.25 * s,
                        'shootingPctg': 0.05 + 0.1 * s}
    return rows


def edge_for(s):
    return {'speed': 19.0 + 4.0 * s, 'bursts': 30 * (0.4 + 1.6 * s), 'shot': 78 + 18 * s,
            'avgshot': 42 + 18 * s, 'dzone': 0.50 - 0.15 * s}


def synthetic(members):
    """Skill rises with the index: the last man is the best of the bucket, the first the worst."""
    n = len(members)
    return {'seasons': list(SEASONS),
            'players': {str(9000000 + k): rows_for(k / max(1, n - 1)) for k in range(n)},
            'edge': {str(9000000 + k): edge_for(k / max(1, n - 1)) for k in range(n)}}


def placed_for(members):
    return {w: ({'nhl': 9000000 + k}, number) for k, (w, number) in enumerate(members)}


def test_a_high_confidence_bucket_reports_attributes_and_overall_that_follow_them(roster):
    members = members_of(roster, 'C', 'PLY')
    assert len(members) >= 12
    world = World(bytearray(roster._db))
    before = {w: players.values(world, w) for w, _n in members}
    placed, data = placed_for(members), synthetic(members)
    result = rr.plan(world, placed, data)
    assert len(result) == len(members) and all(x['confidence'] == 'high' for x in result)
    moved = [x for x in result if x['attrs']]
    assert moved and len(moved) < len(result)
    for x in result:
        for a in x['attrs']:
            assert abs(a['new'] - a['old']) >= rr.MIN_CHANGE and 1 <= a['new'] <= 99
            assert a['key'] in rr.F_ATTRS and a['label']
        if x['attrs']:
            said = players.overall_after(world, x['id'], {a['key']: a['new'] for a in x['attrs']})
            assert x['new_overall'] == said
        else:
            assert x['new_overall'] == x['overall']
    # nothing was written: the world is as it was
    for w, _n in members:
        assert players.values(world, w) == before[w]
    # the same world and numbers give the same answer
    again = rr.plan(world, placed, data)
    assert [(x['id'], x['confidence'], [(a['key'], a['new']) for a in x['attrs']]) for x in again] == \
           [(x['id'], x['confidence'], [(a['key'], a['new']) for a in x['attrs']]) for x in result]
    # on a wing bucket there are no face-offs
    wings = members_of(roster, 'LW', 'PLY')[:12]
    res = rr.plan(World(bytearray(roster._db)), placed_for(wings), synthetic(wings))
    assert all(a['key'] != 'faceoffs' for x in res for a in x['attrs'])


def test_identical_numbers_move_nobody(roster):
    """Every player of the bucket with the same ordinary season: no spread, so no attribute moves."""
    members = members_of(roster, 'C', 'PLY')[:12]
    world = World(bytearray(roster._db))
    data = {'seasons': list(SEASONS),
            'players': {str(9000000 + k): rows_for(0.5) for k in range(len(members))},
            'edge': {str(9000000 + k): edge_for(0.5) for k in range(len(members))}}
    out = rr.plan(world, placed_for(members), data)
    assert len(out) == len(members)
    assert all(x['confidence'] == 'high' and x['attrs'] == [] and x['new_overall'] == x['overall'] for x in out)


def test_better_numbers_are_never_rated_below_worse_ones(roster):
    """One player gets the best season of the bucket, the rest one ordinary season; then he gets the worst."""
    members = members_of(roster, 'C', 'PLY')[:12]
    world = World(bytearray(roster._db))
    others = {str(9000000 + k): rows_for(0.5) for k in range(1, len(members))}
    others_edge = {str(9000000 + k): edge_for(0.5) for k in range(1, len(members))}
    placed = placed_for(members)
    hi = rr.plan(world, placed, {'seasons': list(SEASONS), 'players': {**others, '9000000': rows_for(1.0)},
                                 'edge': {**others_edge, '9000000': edge_for(1.0)}})
    lo = rr.plan(world, placed, {'seasons': list(SEASONS), 'players': {**others, '9000000': rows_for(0.0)},
                                 'edge': {**others_edge, '9000000': edge_for(0.0)}})
    w = members[0][0]
    high = next(x for x in hi if x['id'] == w)
    low = next(x for x in lo if x['id'] == w)
    assert high['attrs'] and low['attrs']
    stored = players.values(world, w)
    up = {a['key']: a['new'] for a in high['attrs']}
    down = {a['key']: a['new'] for a in low['attrs']}
    # attributes that the better season's numbers all point up (shooting, hands, skating, offence) are never lower
    offensive = {'wristshotAccuracy', 'wristshotPower', 'slapshotAccuracy', 'slapshotPower', 'deking', 'puckControl',
                 'passing', 'offensiveAwareness', 'speed', 'acceleration', 'agility'}
    keys = (set(up) | set(down)) & offensive
    assert keys and all(up.get(k, stored[k]) >= down.get(k, stored[k]) for k in keys)
    assert high['new_overall'] >= high['overall'] and low['new_overall'] <= low['overall']
    assert high['new_overall'] > low['new_overall']


def test_insufficient_data_and_low_confidence_are_skipped(roster):
    members = members_of(roster, 'C', 'TWF')[:14]
    world = World(bytearray(roster._db))
    data = synthetic(members)
    one = data['players']['9000000']                 # one full season and two that hardly count
    for season in (20252026, 20242025):
        one[season]['gamesPlayed'] = 5
    two = data['players']['9000001']                 # two seasons with enough games, but 40 games in all
    two[20262027]['gamesPlayed'] = 20
    two[20252026]['gamesPlayed'] = 20
    two[20242025]['gamesPlayed'] = 5
    del data['edge']['9000002']                      # no NHL Edge numbers
    data['players'].pop('9000003')                   # no numbers at all
    out = {x['id']: x for x in rr.plan(world, placed_for(members), data)}
    a, b, c, d = (m[0] for m in members[:4])
    assert out[a]['confidence'] == 'skipped' and 'fewer than 2 seasons' in out[a]['reason']
    assert out[b]['confidence'] == 'low' and '40 games' in out[b]['reason']
    assert out[c]['confidence'] == 'low' and 'Edge' in out[c]['reason']
    assert out[d]['confidence'] == 'skipped' and 'seasons' in out[d]['reason']
    for x in out.values():
        if x['confidence'] != 'high':
            assert x['attrs'] == [] and x['new_overall'] == x['overall'] and x['reason']


def test_a_bucket_under_ten_players_is_skipped_whole(roster):
    small = members_of(roster, 'C', 'PLY')[:9]
    world = World(bytearray(roster._db))
    out = rr.plan(world, placed_for(small), synthetic(small))
    assert len(out) == 9
    assert all(x['confidence'] == 'skipped' and 'fewer than 10' in x['reason'] and x['attrs'] == [] for x in out)


def test_a_roster_of_another_format_fails_closed(roster, monkeypatch):
    members = members_of(roster, 'C', 'PLY')[:12]
    world = World(bytearray(roster._db))
    assert rr._format_ok(world)
    assert not rr._format_ok(object())
    monkeypatch.setattr(rr, '_format_ok', lambda w: False)
    out = rr.plan(world, placed_for(members), synthetic(members))
    assert len(out) == len(members)
    assert all(x['confidence'] == 'skipped' and x['attrs'] == [] and x['new_overall'] == x['overall']
               and 'not the format' in x['reason'] for x in out)


def test_a_goalie_bucket_uses_goalie_attributes_only(roster):
    goalies = []
    for number in NUMBERS.values():
        for p in roster.team(number)['players']:
            if p['position'] == 'G':
                goalies.append((p['id'], number))
    goalies = goalies[:14]
    world = World(bytearray(roster._db))

    def goalie_rows(s):
        rows = {}
        for i, season in enumerate(SEASONS):
            g, sa = (15, 400) if i == 0 else (60, 1700)
            saves = round(sa * (0.86 + 0.12 * s))
            rows[season] = {'gamesPlayed': g, 'gamesStarted': g * 0.9, 'shotsAgainst': sa, 'saves': saves,
                            'goalsAgainst': sa - saves, 'timeOnIce': g * 3600 * 0.9,
                            'wins': round(g * (0.2 + 0.6 * s)), 'savePercentage': 0.86 + 0.12 * s}
        return rows

    placed = {w: ({'nhl': 9500000 + k}, number) for k, (w, number) in enumerate(goalies)}
    out = rr.plan(world, placed, {'seasons': list(SEASONS), 'edge': {},
                                  'players': {str(9500000 + k): goalie_rows(k / (len(goalies) - 1))
                                              for k in range(len(goalies))}})
    assert all(x['confidence'] == 'high' for x in out)
    moved = [x for x in out if x['attrs']]
    assert moved and all(a['key'] in rr.G_ATTRS for x in moved for a in x['attrs'])
    for x in moved:
        assert x['new_overall'] == players.overall_after(world, x['id'], {a['key']: a['new'] for a in x['attrs']})
