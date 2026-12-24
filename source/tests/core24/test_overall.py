"""NHL 24's overall formula (nhl24_core.overall): no save needed."""
import pytest

from nhl24_core import overall, players

CARDS = {'F': players.SKATER_TAGS, 'D': players.SKATER_TAGS, 'G': players.GOALIE_TAGS}


def flat(kind, v):
    return {k: v for k in CARDS[kind]}


def test_weights_shape():
    assert set(overall.WEIGHTS) == {'F', 'D', 'G'}
    for kind, (_b, w) in overall.WEIGHTS.items():
        assert set(w) <= set(CARDS[kind])
        assert 1.60 <= sum(x for x in w.values() if x > 0) <= 1.72
        assert sum(x for x in w.values() if x < 0) > -0.01      # the fitted numbers are kept, a few are slightly negative
    assert overall.WEIGHTS['F'][1]['endurance'] < 0 and overall.WEIGHTS['G'][1]['pokeCheck'] < 0
    assert all(x > 0 for w in overall.POSITIVE.values() for x in w.values())


# Skaters and goalies from a stock roster whose stored overall (what Franchise shows for an untouched player) is the
# real weights' answer; the same weights with the negative ones set to 0 are one too high.
REAL = [
    ('F', {'acceleration': 85, 'agility': 85, 'strength': 89, 'aggression': 80, 'balance': 88, 'bodyChecking': 75,
           'defensiveAwareness': 82, 'handeye': 85, 'deking': 86, 'discipline': 90, 'durability': 93, 'endurance': 80,
           'faceoffs': 65, 'offensiveAwareness': 84, 'passing': 85, 'poise': 85, 'puckControl': 85, 'shotBlocking': 70,
           'slapshotAccuracy': 85, 'slapshotPower': 90, 'speed': 86, 'fightingSkill': 65, 'stickChecking': 85,
           'wristshotAccuracy': 85, 'wristshotPower': 89}, 80),
    ('F', {'acceleration': 83, 'agility': 83, 'strength': 88, 'aggression': 88, 'balance': 88, 'bodyChecking': 88,
           'defensiveAwareness': 79, 'handeye': 80, 'deking': 80, 'discipline': 75, 'durability': 75, 'endurance': 84,
           'faceoffs': 70, 'offensiveAwareness': 76, 'passing': 79, 'poise': 80, 'puckControl': 80, 'shotBlocking': 83,
           'slapshotAccuracy': 80, 'slapshotPower': 87, 'speed': 83, 'fightingSkill': 85, 'stickChecking': 85,
           'wristshotAccuracy': 80, 'wristshotPower': 87}, 75),
    ('D', {'acceleration': 76, 'agility': 76, 'strength': 74, 'aggression': 74, 'balance': 75, 'bodyChecking': 72,
           'defensiveAwareness': 70, 'handeye': 75, 'deking': 73, 'discipline': 72, 'durability': 77, 'endurance': 76,
           'faceoffs': 69, 'offensiveAwareness': 76, 'passing': 77, 'poise': 74, 'puckControl': 75, 'shotBlocking': 66,
           'slapshotAccuracy': 72, 'slapshotPower': 76, 'speed': 76, 'fightingSkill': 68, 'stickChecking': 73,
           'wristshotAccuracy': 73, 'wristshotPower': 75}, 60),
    ('G', {'glovesideHigh': 86, 'pokeCheck': 86, 'puckplayingFrequency': 80, 'sticksideLow': 88, 'sticksideHigh': 87,
           'speed': 90, 'agility': 90, 'poise': 80, 'endurance': 87, 'passing': 85, 'aggressiveness': 88,
           'durability': 85, 'angles': 88, 'vision': 88, 'breakaway': 88, 'shotRecover': 89, 'fiveHole': 86,
           'glovesideLow': 88, 'reboundControl': 88}, 85),
]


def clipped_value(kind, attrs):
    """The formula with the negative weights set to 0 (the bug this guards against)."""
    b, w = overall.WEIGHTS[kind]
    return overall._clamp(overall._round(b + sum(max(0.0, x) * attrs[k] for k, x in w.items())))


@pytest.mark.parametrize('kind,attrs,stored', REAL)
def test_value_matches_real_cards(kind, attrs, stored):
    assert overall.value(kind, attrs) == stored
    assert clipped_value(kind, attrs) == stored + 1


def test_value_matches_most_stock_rows(real_slot):
    from nhl24_core import codec
    from nhl24_core.world import World
    w = World(bytearray(codec.SaveFile(real_slot).db))
    rows = [(overall.kind_of(w.group(p)), players.attrs_of(w, p), w.overall(p)) for p in w.rated]
    exact = sum(overall.value(k, a) == h for k, a, h in rows)
    # 96.7% on the stock roster (89.2% with the negative weights clipped); a drifted roster has players edited by hand
    assert exact >= 0.93 * len(rows)
    assert exact > sum(clipped_value(k, a) == h for k, a, h in rows)


def test_weights_file_is_next_to_the_module():
    assert overall.WEIGHTS_PATH.is_file()


def test_value_scale():
    assert 74 <= overall.value('F', flat('F', 81)) <= 76
    assert overall.value('F', flat('F', 60)) == 40


@pytest.mark.parametrize('kind', 'FDG')
def test_solve_hits_target(kind):
    base = flat(kind, 70)
    for target in range(45, 96, 5):
        attrs, achieved = overall.solve(kind, base, target)
        assert achieved == target
        assert overall.value(kind, attrs) == achieved
        assert all(1 <= v <= 99 for v in attrs.values())


def test_solve_keeps_shape():
    base = flat('F', 60)
    base['wristshotAccuracy'] = 70
    attrs, achieved = overall.solve('F', base, 80)
    assert achieved == 80
    rest = [v for k, v in attrs.items() if k not in ('wristshotAccuracy',) and overall.WEIGHTS['F'][1].get(k, 0) > 0]
    assert attrs['wristshotAccuracy'] >= min(rest) + 8


def test_solve_respects_movable():
    base = flat('F', 70)
    movable = [k for k in base if k != 'faceoffs']
    attrs, _ = overall.solve('F', base, 85, movable=movable)
    assert attrs['faceoffs'] == 70


def test_solve_clamps():
    attrs, achieved = overall.solve('F', flat('F', 99), 120)       # a target above the top is the top
    assert achieved == 99 == overall.value('F', attrs) and all(1 <= v <= 99 for v in attrs.values())
    attrs, achieved = overall.solve('F', flat('F', 80), 99)
    assert achieved == 99 == overall.value('F', attrs)
    attrs, achieved = overall.solve('F', flat('F', 30), 40)         # the bottom: no attribute leaves 1..99
    assert achieved == 40 == overall.value('F', attrs) and all(1 <= v <= 99 for v in attrs.values())
    attrs, achieved = overall.solve('F', flat('F', 70), 10)         # a target below the bottom is the bottom
    assert achieved == 40 == overall.value('F', attrs)
