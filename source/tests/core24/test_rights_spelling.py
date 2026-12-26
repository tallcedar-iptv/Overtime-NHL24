"""A bundled prospect whose name NHL.com spells another way is the same man: he is not added a second time from NHL.com."""
from nhl24_core import prospect_rights as pr, prospect_update as pu
from test_prospect_live import _listed, _live


def _runtso(first='Timofey', born='2007-07-06'):
    # the bundled list has Timofei Runtso, born 6 July 2007, Montreal's 57th pick of 2026
    return _live([(f'{first} Runtso', 'MTL', False)], [_listed(9, first, 'Runtso', born)],
                 {2026: [{'first': first, 'last': 'Runtso', 'club': 'MTL', 'round': 2, 'pick': 25, 'overall': 57}]})


def _runtsos(plan):
    return [e for e in plan['entries'] if e['prospect']['identity']['name'].endswith('Runtso')]


def test_a_seed_prospect_spelt_another_way_on_nhl_com_is_not_added_twice():
    for rights in (True, False):
        same = _runtsos(pu.load_plan(rights=rights, live=_runtso()))
        assert [e['prospect']['prospect_id'] for e in same] == ['timofei-runtso-2007']
        assert same[0]['prospect']['status'].get('rights_team') == 'MTL'


def test_another_man_of_that_surname_is_still_added():
    same = _runtsos(pu.load_plan(rights=True, live=_runtso(born='2006-01-02')))        # another birthday
    assert len(same) == 2
    same = _runtsos(pu.load_plan(rights=True, live=_runtso(first='Pavel')))               # another first name
    assert len(same) == 2


def test_missing_without_alike_is_as_before():
    live = _runtso()
    assert [p['prospect_id'] for p in pr.missing(live, pr.Holders(live['holders']), set())] == ['nhl-9']
