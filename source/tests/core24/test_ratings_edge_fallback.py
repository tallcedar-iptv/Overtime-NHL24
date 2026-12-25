"""Skating kept from the card when NHL Edge has no numbers for a skater, through the real plan."""
import nhl24_core.centre_ice as ci
from nhl24_core import overall, players, ratings_model
from test_centre_ice_raw import FakeWorld, _data, _mp_row

SKATE = [k for k, g in ci._SKATER_ATTR_GROUP.items() if g == 'skate']
EDGE = {'9001': {'speed': 23.0, 'bursts': 50, 'shot': 92, 'avgshot': 55, 'dzone': 0.42}}
PLACED = {1: ({'nhl': 9001, 'first': 'Fast', 'last': 'Skater', 'position': 'C', 'birth': '2000-01-01'}, 1)}


def _world(skate=94):
    world = FakeWorld([{'id': 1, 'first': 'Fast', 'last': 'Skater', 'pos': 'C', 'overall': 75}])
    tags = players.tags('F')
    for key in SKATE:
        world._vals[1][tags[key]] = skate + ci.SKATER_ATTR_OFFSET[key]
    return world


def _plan(world, edge=None):
    data = _data({2026: [_mp_row(pid=9001)], 2025: [_mp_row(pid=9001, season=2025)]}, edge=edge)
    return ci.plan_estimated(world, PLACED, data, bases={'1': {'start': 75}})['rows'][0]


def _write(world, row):
    tags = players.tags('F')
    for a in row['attrs']:
        world._vals[1][tags[a['key']]] = a['new']
    world._vals[1]['hFLF'] = row['new_overall']


def test_without_edge_the_skating_attributes_stay_and_the_overall_is_exact():
    world = _world()
    row = _plan(world)
    assert row['groups']['skate'] == 94
    assert row['status'] == 'change' and not [a for a in row['attrs'] if a['key'] in SKATE]
    assert any('no NHL Edge numbers; skating kept from the card' in n for n in row['notes'])
    _write(world, row)
    assert overall.value('F', players.attrs_of(world, 1)) == row['new_overall'] == world.overall(1)
    again = _plan(world)                      # a second Check asks for nothing: the kept skating does not wander
    assert again['status'] == 'same' and again['new_overall'] == row['new_overall']


def test_the_overall_does_not_depend_on_the_card_skating():
    assert _plan(_world(60))['new_overall'] == _plan(_world(94))['new_overall']


def test_with_edge_the_card_skating_is_not_used():
    slow, fast = _plan(_world(60), EDGE), _plan(_world(94), EDGE)
    assert slow['groups'] == fast['groups']
    assert [a for a in fast['attrs'] if a['key'] in SKATE]
    assert not any('skating kept' in n for n in fast['notes'])


def test_shift_groups_leaves_fixed_groups_alone():
    groups = {'shoot': 80, 'puck': 80, 'sense': 80, 'skate': 95, 'physical': 80, 'defense': 80}
    out = ratings_model.shift_groups('F', groups, 80, fixed=('skate',))
    assert out['skate'] == 95 and ratings_model.ci_overall('F', out) == 80
    assert len({v for k, v in out.items() if k != 'skate'}) == 1 and out['shoot'] < 80


def test_card_groups_count_faceoffs_only_for_a_centre():
    card, _ = ci.attribute_targets('F', 'C', {g: 84 for g in ci.SKATER_GROUPS})
    assert ci.card_groups('F', card, 'C') == {g: 84 for g in ci.SKATER_GROUPS}
    card = dict(card, faceoffs=40)
    assert ci.card_groups('F', card, 'LW')['defense'] == 84
    assert ci.card_groups('F', card, 'C')['defense'] < 84


def test_edge_coming_and_going_between_checks_does_not_pile_up():
    """NHL Edge answering on one Check and not on the next may move the card back and forth, never further each time."""
    for skate in (60, 94):
        world = _world(skate)
        cards = []
        for i in range(12):
            row = _plan(world, EDGE if i % 2 == 0 else None)
            _write(world, row)
            cards.append(players.attrs_of(world, 1))
            assert overall.value('F', cards[-1]) == row['new_overall'] == world.overall(1)
        for k in cards[0]:
            early, late = [c[k] for c in cards[2:6]], [c[k] for c in cards[8:12]]
            assert min(late) >= min(early) - 1 and max(late) <= max(early) + 1, (skate, k, early, late)
