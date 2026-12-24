"""NHL 24's overall formula (nhl24_core.overall): no save needed."""
import pytest

from nhl24_core import overall, players

CARDS = {'F': players.SKATER_TAGS, 'D': players.SKATER_TAGS, 'G': players.GOALIE_TAGS}


def flat(kind, v):
    return {k: v for k in CARDS[kind]}


def test_weights_shape():
    assert set(overall.WEIGHTS) == {'F', 'D', 'G'}
    for kind, (_b, w) in overall.WEIGHTS.items():
        assert all(x >= 0 for x in w.values())
        assert set(w) <= set(CARDS[kind])
        assert 1.60 <= sum(w.values()) <= 1.72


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
    attrs, achieved = overall.solve('F', flat('F', 99), 99)
    assert achieved <= 99
    attrs, achieved = overall.solve('F', flat('F', 1), 40)
    assert achieved >= 40 or achieved == overall.value('F', attrs)
