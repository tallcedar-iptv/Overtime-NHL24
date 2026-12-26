"""NHL.com's list of who holds whom has the veterans too. A prospect is never given a veteran namesake's club."""
from nhl24_core import prospect_rights as pr


def test_a_veterans_club_is_not_a_prospects():
    h = pr.Holders([('Maxim Smith', 'NYR', True), ('Sam Twin', 'BOS', False), ('Sam Twin', 'DET', True),
                    ('Alexander Command', 'WPG', False)])
    assert h.club('Max Smith') == ''            # not on the list; the only like name is a veteran of another club
    assert h.club('Sam Twin') == 'BOS'          # the namesake who has played in the NHL is not the prospect
    assert h.club('Alex Command') == 'WPG'      # a like first name still finds the prospect himself


def test_a_full_name_found_only_among_veterans_still_counts():
    # when the list marks a player as played, but he is the one asked for, his club is still the answer
    assert pr.Holders([('Only Vet', 'NYR', True)]).club('Only Vet') == 'NYR'
