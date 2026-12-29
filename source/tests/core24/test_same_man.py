"""One man under two spellings is found again and not made a second time; twins and namesakes stay two men."""
import copy

import pytest

from nhl24_core import update
from test_prospect_rights import _world


def _real(first, last, born, position='R'):
    return {'first': first, 'last': last, 'birth': born, 'position': position}


def _game(*people):
    w = _world()
    for i, (first, last, born, *club) in enumerate(people):
        w.add(100 + i, first, last, born, club=club[0] if club else 120)
    return w


@pytest.mark.parametrize('game, real', [
    (('Axel Sandin', 'Pellikka'), ('Axel', 'Sandin-Pellikka')), (('Niklas', 'Kokko'), ('Nikke', 'Kokko')),
    (('Fydor', 'Svechkov'), ('Fedor', 'Svechkov')), (('Jozef Viliam', 'Kmec'), ('Viliam', 'Kmec')),
    (('Gerald', 'Mayhew'), ('Gerry', 'Mayhew'))])
def test_another_spelling_with_the_same_birth_date_is_he(game, real):
    w = _game((*game, '2002-03-11'))
    m = update.Matcher(w)
    p = _real(*real, '2002-03-11')
    assert m.all([(p, 40)]) == {0: 100} and m.twin(p) == 100
    late = _real(*real, '2002-04-11')
    assert m.twin(late) is None                                             # another birth date: another man


def test_day_and_month_swapped():
    m = update.Matcher(_game(('Matt', 'Copponi', '2003-06-04')))
    p = _real('Matt', 'Copponi', '2003-04-06')
    assert m.all([(p, 40)]) == {0: 100} and m.twin(p) == 100
    assert m.twin(_real('Mark', 'Copponi', '2003-04-06')) is None


def test_twins_and_namesakes_stay_two_men():
    born = '1995-01-01'
    m = update.Matcher(_game(('Liam', 'Ruck', born), ('Markus', 'Ruck', born)))
    assert m.all([(_real('Markus', 'Ruck', born), 40), (_real('Liam', 'Ruck', born), 41)]) == {0: 101, 1: 100}
    # with the same first letter: both on the real list, one in the game
    m = update.Matcher(_game(('Tylor', 'Spink', born)))
    both = [(_real('Tyson', 'Spink', born), 40), (_real('Tylor', 'Spink', born), 41)]
    assert m.all(both) == {1: 100} and m.twin(both[0][0]) is None
    # both in the game, one on the list; and a third man who could be either
    m = update.Matcher(_game(('Tylor', 'Spink', born), ('Tyson', 'Spink', born)))
    assert m.all([(both[0][0], 40)]) == {0: 101}
    assert m.twin(_real('Tobias', 'Spink', born)) is None
    # one name, two birth dates
    m = update.Matcher(_game(('Adam', 'Nemec', '2007-10-09'), ('Sebastian', 'Aho', '1997-07-26'),
                             ('Sebastian', 'Aho', '1996-02-17')))
    assert m.twin(_real('Adam', 'Nemec', '1985-06-19')) is None
    assert m.all([(_real('Sebastian', 'Aho', '1996-02-17'), 40), (_real('Sebastian', 'Aho', '1997-07-26'), 41)]) == {
        0: 102, 1: 101}


def test_the_whole_name_wins_over_a_first_letter():
    w = _game(('Niklas', 'Kokko', '2004-03-14'), ('Nikke', 'Kokko', '2004-03-14', 40))
    before = copy.deepcopy(w._bio)
    m = update.Matcher(w)
    assert m.all([(_real('Nikke', 'Kokko', '2004-03-14'), 40)]) == {0: 101} and w._bio == before


def test_one_man():
    assert update.one_man(('Jean-Luc', 'Foudy'), ('Jean', 'Foudy')) == 2
    assert update.one_man(('Jack', 'Hughes'), ('Luke', 'Hughes')) == 0


def test_a_prospect_added_on_another_calendar_is_found_when_the_list_has_another_birthday():
    from test_prospect_rights import HAGE, _hage_row, _world
    w = _world(0)
    _hage_row(w, 0, 3)                          # Michael Hage as the prospects update wrote him, 3 years younger
    m = update.Matcher(w)
    assert 50 in m.dated
    real = _real('Michael', 'Hage', '2006-05-20')      # the AHL list has another day and month
    assert m.all([(real, 40)]) == {0: 50}
