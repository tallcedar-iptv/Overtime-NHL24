"""NHL.com's list of who holds whom has the veterans too. A prospect is never given a veteran namesake's club."""
from nhl24_core import prospect_rights as pr
from nhl24_core.world import NUMBERS
from test_prospect_live import _listed, _live, _pick
from test_prospect_rights import _world


def test_a_veterans_club_is_not_a_prospects():
    h = pr.Holders([('Maxim Smith', 'NYR', True), ('Sam Twin', 'BOS', False), ('Sam Twin', 'DET', True),
                    ('Alexander Command', 'WPG', False)])
    assert h.club('Max Smith') == ''            # not on the list; the only like name is a veteran of another club
    assert h.club('Sam Twin') == ''             # he could be either: nobody's word but his own page's
    assert h.club('Sam Twin', own='BOS') == 'BOS'
    assert h.club('Alex Command') == 'WPG'      # a like first name still finds the prospect himself


def test_a_full_name_found_only_among_veterans_still_counts():
    # when the list marks a player as played, but he is the one asked for, his club is still the answer
    assert pr.Holders([('Only Vet', 'NYR', True)]).club('Only Vet') == 'NYR'


def test_the_id_decides_when_both_sides_have_one():
    h = pr.Holders([['Ben Kid', 'PIT', True, '7'], ['Benjamin Kid', 'BOS', False, '8'], ['Lone Man', 'SEA', False, '9']])
    assert h.club('Benjamin Kid', 7) == 'PIT' and h.club('Ben Kid', '8') == 'BOS'
    assert h.club('Lone Man', 10) == '' and h.club('Lone Man', 10, 'UTA') == 'UTA'       # another id: another man
    assert h.club('Lone Man') == 'SEA'


def test_a_pick_who_has_played_under_another_spelling_keeps_his_club():
    h = pr.Holders([('Aleksei Petrov', 'FLA', True), ('Dmitri Old', 'NYR', True), ('Dmitry Old', 'BOS', True)])
    assert h.club('Alexei Petrov') == '' and h.club('Alexei Petrov', pick=True) == 'FLA'
    assert h.club('Dmitriy Old', pick=True) == ''                             # two of them


def test_a_prospect_traded_before_he_played_goes_to_the_club_that_holds_him():
    w = _world(3)
    w.add(50, 'Alexei', 'Petrov', '2002-05-17', club=120, draft=120, drafted=True, pos=4)
    w.set_bio(50, 'dbBW', NUMBERS['PIT'])
    live = _live([('Aleksei Petrov', 'FLA', True)], [_listed(1, 'Alexei', 'Petrov', '2005-05-17')],
                 {2023: [_pick(91, 'Alexei', 'Petrov', 'PIT')], 2024: [], 2025: []})
    p = pr.in_game(w, live, 3)[50]
    assert (p['traded_from'], p['status']['rights_team']) == (NUMBERS['PIT'], 'FLA')
    live['prospects'] = []                                              # no page: his age in the game is that of the pick
    assert pr.in_game(w, live, 3)[50]['status']['rights_team'] == 'FLA'


def test_a_pick_who_has_played_does_not_get_an_unplayed_namesakes_club():
    w = _world(3)
    w.add(50, 'New', 'Man', '2004-05-17', club=120, draft=122, pos=4)
    page = {**_listed(1, born='2007-05-17'), 'club': 'SEA'}
    for rows in ([('New Man', 'SEA', True), ('New Man', 'BOS', False)],
                 [('New Man', 'SEA', True, '1'), ('New Man', 'BOS', False, '2')]):
        live = _live(rows, [page], {2025: [_pick(4, club='SEA')]})
        assert pr.in_game(w, live, 3)[50]['status']['rights_team'] == 'SEA'


def test_a_bundled_prospect_goes_by_his_id_when_a_page_has_his_name_and_birth_date():
    p = {'identity': {'name': 'New Man', 'birth_date': '2007-05-05'}, 'status': {}}
    h = pr.Holders([['New Man', 'BOS', False, '2'], ['Newt Man', 'SEA', True, '1']])
    assert pr.with_holder(p, h)['status']['rights_team'] == 'BOS'
    assert pr.with_holder(p, h, _listed(1))['status']['rights_team'] == 'SEA'
