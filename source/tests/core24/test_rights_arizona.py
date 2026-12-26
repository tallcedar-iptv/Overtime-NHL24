"""Arizona's draft picks are Utah's: NHL.com's 2023 draft page names them ARI, and the game's club 23 is Utah."""
from nhl24_core import prospect_rights as pr, prospect_update as pu
from nhl24_core.world import NUMBERS
from test_prospect_live import _listed, _live, _of, _pick
from test_prospect_rights import META


def test_an_arizona_pick_held_by_utah_is_kept():
    live = _live([('Desert Kid', 'UTA', False)], [_listed(7, 'Desert', 'Kid', '2005-03-03')],
                 {2023: [_pick(70, 'Desert', 'Kid', club='ARI')]})
    e = _of(pu.load_plan(rights=True, live=live), 'Desert Kid')[0]
    bio = pu._desired_bio(e['prospect'], e['result'], META)
    assert (bio['vgWu'], bio['dbBW'], bio['YKzW']) == (NUMBERS['UTA'], NUMBERS['UTA'], 120)


def test_arizona_in_the_data_is_utah_too():
    p = {'status': {'roster_status': 'drafted_amateur', 'rights_team': 'ari',
                    'draft': {'year': 2023, 'round': 2, 'overall': 40, 'team': 'ARI'}}}
    assert pu._draft_rights(p, META)[0] == NUMBERS['UTA']
    assert pr.code('ari') == 'UTA' and pr.code('BOS') == 'BOS' and pr.code(None) == ''


def test_a_club_is_counted_once_whether_it_is_named_ari_or_uta():
    def entry(i, club, rights=''):
        return {'prospect': {'prospect_id': f'p{i}', 'status': {'rights_team': rights, 'draft': {'team': club, 'overall': i}}},
                'result': {'projected_current_ovr': 70 - i}}
    rows = [entry(i, 'ARI') for i in range(5)] + [entry(i, 'UTA', 'UTA') for i in range(5, 10)]
    assert len(pr.overflow(rows, keep=8)) == 2
