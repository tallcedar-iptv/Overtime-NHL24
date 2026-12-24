"""The attribute-based rating refresh (rating_refresh.py): per-60 production with sample-size shrinkage, the age
curve, confidence flags, attribute-only writes whose overall follows, and the fail-closed format check.
Made-up numbers over real roster copies: no test uses the network."""
import statistics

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


def skater_row(gp=82, toi=15.0, p60=2.0, shpct=0.10, fopct=0.50, plusp=0.0, pp60=0.10, pim_pg=0.4):
    mins = gp * toi
    points = p60 * mins / 60.0
    goals = points * 0.4
    return {'gamesPlayed': gp, 'points': points, 'goals': goals, 'assists': points - goals,
            'shots': goals / shpct if shpct else 0.0, 'powerPlayGoals': pp60 * mins / 60.0,
            'penaltyMinutes': gp * pim_pg, 'plusMinus': gp * plusp, 'avgTimeOnIcePerGame': toi * 60.0,
            'faceoffWinPctg': fopct}


def edge_row(speed=22.0, bursts=150, shot=85.0, avgshot=50.0, dzone=0.40):
    return {'speed': speed, 'bursts': bursts, 'shot': shot, 'avgshot': avgshot, 'dzone': dzone}


def flat_data(members, row=None, edge=None, gps=(30, 82, 82)):
    data = {'seasons': list(SEASONS), 'players': {}, 'edge': {}}
    for k in range(len(members)):
        data['players'][str(9000000 + k)] = {s: dict(row or skater_row(gp=gps[i])) for i, s in enumerate(SEASONS)}
        data['edge'][str(9000000 + k)] = dict(edge or edge_row())
    return data


def placed_for(members):
    return {w: ({'nhl': 9000000 + k}, number) for k, (w, number) in enumerate(members)}


def test_points_per_60_lift_a_player_not_just_his_totals(roster, monkeypatch):
    """The same ice time and games, one player scoring twice as much per 60: his rating goes up a lot."""
    members = members_of(roster, 'C', 'PLY')[:14]
    world = World(bytearray(roster._db))
    monkeypatch.setattr(rr.players, 'age', lambda born: 27)
    placed = placed_for(members)
    low = flat_data(members)
    high = flat_data(members)
    for s in SEASONS:
        low['players']['9000000'][s] = skater_row(p60=1.2)
        high['players']['9000000'][s] = skater_row(p60=3.0)
    a = rr.plan(world, placed, low)[0]
    b = rr.plan(world, placed, high)[0]
    assert a['confidence'] == b['confidence'] == 'high'
    assert b['new_overall'] > a['new_overall'] + 6
    # whichever of them differs from his stored rating changes by attributes only, every move at least the minimum; a
    # player whose rating already matches his numbers is left alone
    assert a['attrs'] or b['attrs']
    for x in (a, b):
        if not x['attrs']:
            assert x['new_overall'] == x['overall']
            continue
        assert all(abs(d['new'] - d['old']) >= rr.MIN_CHANGE for d in x['attrs'])
        said = players.legacy_overall_after(world, x['id'], {d['key']: d['new'] for d in x['attrs']})
        assert x['new_overall'] == said


def test_a_hot_streak_in_few_minutes_is_shrunk_toward_the_league_rate(roster, monkeypatch):
    """Same 4 points per 60: 20 games is pulled toward the average, 3 full seasons barely."""
    members = members_of(roster, 'C', 'PLY')[:14]
    world = World(bytearray(roster._db))
    monkeypatch.setattr(rr.players, 'age', lambda born: 27)
    data = flat_data(members)
    small = data['players']['9000000']         # 20 games this season, nothing else enough
    for i, s in enumerate(SEASONS):
        small[s] = skater_row(gp=[20, 5, 5][i], p60=4.0)
    big = data['players']['9000001']           # 3 seasons at the same rate
    for s in SEASONS:
        big[s] = skater_row(gp=[30, 82, 82][SEASONS.index(s)], p60=4.0)
    out = {x['id']: x for x in rr.plan(world, placed_for(members), data)}
    poor, rich = out[members[0][0]], out[members[1][0]]
    assert rich['confidence'] == 'high' and poor['confidence'] == 'low'
    assert rich['new_overall'] > poor['new_overall']
    assert poor['reason'] and 'games' in poor['reason']


def test_age_lifts_a_young_player_and_trims_an_old_one(roster, monkeypatch):
    """Everyone with the same ordinary numbers: the 21-year-old rates well above the 32-year-old."""
    members = members_of(roster, 'C', 'PLY')[:14]
    world = World(bytearray(roster._db))
    birth = {w: players.birth(world, w) for w, _n in members}
    young, old = members[0][0], members[1][0]
    by_born = {birth[young]: 21, birth[old]: 32}
    monkeypatch.setattr(rr.players, 'age', lambda born: by_born.get(born, 27))
    out = {x['id']: x for x in rr.plan(world, placed_for(members), flat_data(members))}
    assert out[young]['new_overall'] >= out[old]['new_overall'] + 5
    # with every number identical the target is the base plus the age curve (around 82 at 27)
    for w, row in out.items():
        assert 79 <= row['new_overall'] <= 87
        assert row['confidence'] == 'high'
        if row['attrs']:
            assert row['new_overall'] == players.legacy_overall_after(world, w, {d['key']: d['new'] for d in row['attrs']})


def test_the_plan_writes_nothing_and_is_the_same_twice(roster, monkeypatch):
    members = members_of(roster, 'C', 'PLY')[:14]
    world = World(bytearray(roster._db))
    monkeypatch.setattr(rr.players, 'age', lambda born: 27)
    data = flat_data(members)
    for k in range(len(members)):
        for i, s in enumerate(SEASONS):
            data['players'][str(9000000 + k)][s] = skater_row(p60=1.2 + 0.15 * k, plusp=-0.1 + 0.02 * k)
    before = {w: players.values(world, w) for w, _n in members}
    first = rr.plan(world, placed_for(members), data)
    second = rr.plan(world, placed_for(members), data)
    assert [(x['id'], x['confidence'], x['new_overall'], [(d['key'], d['new']) for d in x['attrs']]) for x in first] == \
           [(x['id'], x['confidence'], x['new_overall'], [(d['key'], d['new']) for d in x['attrs']]) for x in second]
    for w, _n in members:
        assert players.values(world, w) == before[w]
    # playing type, role, position, potential and X-Factors are never part of the change
    moved = [x for x in first if x['attrs']]
    assert moved
    keys = {d['key'] for x in moved for d in x['attrs']}
    assert not keys & {'type', 'role', 'position', 'potential', 'gold', 'silver'} and keys <= set(players.SKATER_TAGS)


def test_a_winger_gets_no_faceoff_change(roster, monkeypatch):
    wings = members_of(roster, 'LW', 'PLY')[:12] or members_of(roster, 'RW', 'SNP')[:12]
    world = World(bytearray(roster._db))
    monkeypatch.setattr(rr.players, 'age', lambda born: 27)
    data = flat_data(wings)
    for k in range(len(wings)):
        for s in SEASONS:
            data['players'][str(9000000 + k)][s] = skater_row(p60=1.0 + 0.2 * k, fopct=0.3 + 0.05 * k)
    out = rr.plan(world, placed_for(wings), data)
    assert any(x['attrs'] for x in out)
    assert all(d['key'] != 'faceoffs' for x in out for d in x['attrs'])


def test_too_few_nhl_games_is_skipped_and_said_so(roster, monkeypatch):
    members = members_of(roster, 'C', 'TWF')[:14]
    world = World(bytearray(roster._db))
    monkeypatch.setattr(rr.players, 'age', lambda born: 27)
    data = flat_data(members)
    for i, s in enumerate(SEASONS):
        data['players']['9000000'][s] = skater_row(gp=10, p60=2.0)     # no season of 20 games
    data['players']['9000001'][SEASONS[0]]['gamesPlayed'] = 5          # only a cup of coffee this year
    out = {x['id']: x for x in rr.plan(world, placed_for(members), data)}
    a, b = members[0][0], members[1][0]
    assert out[a]['confidence'] == 'skipped' and out[a]['attrs'] == [] and out[a]['new_overall'] == out[a]['overall']
    assert 'fewer than 20 NHL games' in out[a]['reason']
    # 9000001 still has two full past seasons, so he is rated (low: he has not played enough lately)
    assert out[b]['confidence'] in ('high', 'low') and (out[b]['attrs'] or out[b]['reason'])


def test_a_group_under_ten_players_is_skipped_whole(roster, monkeypatch):
    small = members_of(roster, 'C', 'PLY')[:9]
    world = World(bytearray(roster._db))
    monkeypatch.setattr(rr.players, 'age', lambda born: 27)
    out = rr.plan(world, placed_for(small), flat_data(small))
    assert len(out) == 9
    assert all('fewer than 10' in x['reason'] for x in out)       # not rated as a group
    for x in out:
        if x['overall'] >= rr.FLOOR:
            assert x['confidence'] == 'skipped' and x['attrs'] == [] and x['new_overall'] == x['overall']
        else:                                                      # the roster floor still lifts him to 75
            assert x['confidence'] == 'low' and x['attrs'] and x['new_overall'] >= rr.FLOOR


def test_a_roster_of_another_format_fails_closed(roster, monkeypatch):
    members = members_of(roster, 'C', 'PLY')[:12]
    world = World(bytearray(roster._db))
    assert rr._format_ok(world)
    assert not rr._format_ok(object())
    monkeypatch.setattr(rr, '_format_ok', lambda w: False)
    out = rr.plan(world, placed_for(members), flat_data(members))
    assert len(out) == len(members)
    assert all(x['confidence'] == 'skipped' and x['attrs'] == [] and x['new_overall'] == x['overall']
               and 'not the format' in x['reason'] for x in out)


def test_a_goalie_bucket_uses_goalie_attributes_only(roster, monkeypatch):
    goalies = []
    for number in NUMBERS.values():
        for p in roster.team(number)['players']:
            if p['position'] == 'G':
                goalies.append((p['id'], number))
    goalies = goalies[:14]
    world = World(bytearray(roster._db))
    monkeypatch.setattr(rr.players, 'age', lambda born: 27)

    def goalie_rows(s):
        return {SEASONS[0]: {'gamesPlayed': 20, 'gamesStarted': 18, 'wins': 10, 'shotsAgainst': 540,
                             'saves': round(540 * s), 'goalsAgainst': 540 - round(540 * s), 'timeOnIce': 20 * 3400},
                SEASONS[1]: {'gamesPlayed': 55, 'gamesStarted': 50, 'wins': 28, 'shotsAgainst': 1600,
                             'saves': round(1600 * s), 'goalsAgainst': 1600 - round(1600 * s), 'timeOnIce': 55 * 3400},
                SEASONS[2]: {'gamesPlayed': 55, 'gamesStarted': 50, 'wins': 26, 'shotsAgainst': 1600,
                             'saves': round(1600 * s), 'goalsAgainst': 1600 - round(1600 * s), 'timeOnIce': 55 * 3400}}

    placed = {w: ({'nhl': 9500000 + k}, number) for k, (w, number) in enumerate(goalies)}
    data = {'seasons': list(SEASONS), 'edge': {},
            'players': {str(9500000 + k): goalie_rows(0.880 + 0.003 * k) for k in range(len(goalies))}}
    out = rr.plan(world, placed, data)
    assert all(x['confidence'] in ('high', 'low') for x in out)
    moved = [x for x in out if x['attrs']]
    assert moved and all(d['key'] in players.GOALIE_TAGS for x in moved for d in x['attrs'])
    # save percentage alone cannot judge a goalie: his stored rating keeps most of the weight, at most 4 points either
    # way; a goalie under the roster floor is lifted to 75
    assert all(abs(x['new_overall'] - x['overall']) <= rr.GOALIE_MAX_MOVE or (x['overall'] < rr.FLOOR <= x['new_overall'])
               for x in out)
    assert any(x['new_overall'] != x['overall'] for x in out)


def test_a_defenceman_keeps_much_of_his_stored_rating(roster, monkeypatch):
    """A defenceman's defensive play is not in these numbers: a big offensive season cannot lift him past the cap, and
    an established one does not sink far on a poor year."""
    members = [m for m in members_of(roster, 'LD', 'OFD')[:14] or members_of(roster, 'RD', 'TWD')[:14]]
    world = World(bytearray(roster._db))
    monkeypatch.setattr(rr.players, 'age', lambda born: 27)
    data = flat_data(members)
    for k in range(len(members)):
        for s in SEASONS:
            data['players'][str(9000000 + k)][s] = skater_row(p60=1.0 + 0.35 * k)
    out = rr.plan(world, placed_for(members), data)
    for x in out:
        assert x['confidence'] in ('high', 'low')
        assert abs(x['new_overall'] - x['overall']) <= 10 + rr.MIN_CHANGE      # trust 60% / cap 10 at 27
    moves = [x['new_overall'] - x['overall'] for x in out]
    assert moves and max(abs(m) for m in moves) > 0


def test_nobody_on_an_nhl_roster_ends_under_75(roster, monkeypatch):
    """Even a player the numbers cannot rate (too few games) is lifted to 75 when he is on an NHL club's roster."""
    low, high = [], []
    for number in list(NUMBERS.values()) + [0]:
        for p in roster.team(number)['players']:
            (low if p['overall'] < rr.FLOOR else high).append((p['id'], number))
    assert low and high
    members = (low[:8] + high[:6])
    world = World(bytearray(roster._db))
    monkeypatch.setattr(rr.players, 'age', lambda born: 27)
    data = flat_data(members)
    for k in range(len(members)):
        for s in SEASONS:
            data['players'][str(9000000 + k)][s] = skater_row(gp=10)       # never enough games: skipped
    out = {x['id']: x for x in rr.plan(world, placed_for(members), data)}
    for w, _n in members:
        x = out[w]
        assert x['new_overall'] >= rr.FLOOR
        if x['overall'] < rr.FLOOR:
            assert x['confidence'] == 'low' and x['attrs'] and 'roster minimum' in x['reason']
            assert x['new_overall'] == players.legacy_overall_after(world, w, {d['key']: d['new'] for d in x['attrs']})
        else:
            assert x['confidence'] == 'skipped' and x['attrs'] == [] and x['new_overall'] == x['overall']


def test_a_refreshed_defenceman_asks_for_no_change_again(roster, monkeypatch):
    """With the app's base map (`bases`) an anchored defenceman the refresh already changed is left alone."""
    members = members_of(roster, 'LD', 'TWD')[:14] or members_of(roster, 'RD', 'TWD')[:14]
    world = World(bytearray(roster._db))
    monkeypatch.setattr(rr.players, 'age', lambda born: 27)
    data = flat_data(members)
    for k in range(len(members)):
        for s in SEASONS:
            data['players'][str(9000000 + k)][s] = skater_row(p60=1.0 + 0.35 * k)
    first = rr.plan(world, placed_for(members), data)
    bases = {}
    for x in first:
        if x['attrs']:
            players.set_attributes(world, x['id'], {a['key']: a['new'] for a in x['attrs']})
            world.set_rating(x['id'], 'hFLF', x['new_overall'])
            bases[str(x['id'])] = [x['overall'], x['new_overall']]
    assert bases
    again = rr.plan(world, placed_for(members), data, bases)
    assert all(x['attrs'] == [] and x['new_overall'] == x['overall'] for x in again)


def test_goalies_have_their_own_age_curve():
    assert rr._age_bonus(38, True) < rr._age_bonus(28, True) - 5
    assert rr._age_bonus(38, True) < rr._age_bonus(38, False)
    assert rr._age_bonus(22, True) > rr._age_bonus(30, True)
