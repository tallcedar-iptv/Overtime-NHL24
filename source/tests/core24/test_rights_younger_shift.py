"""A prospect made more than three years younger for his draft class is not found by the measure (his date is later than
his real one), so he was moved by a shift or its undo: on undo a 2023 draftee became 14 and fell into the 2027 class."""
import pytest

from nhl24_core import players, prospect_update as pu, timeshift as ts
from test_prospect_rights import _world


@pytest.mark.parametrize('first, last, real, stored', [
    ('Michael', 'Hage', '2006-04-14', '2006-04-14'),        # made 3 years younger: his real date again
    ('Danny', 'Nelson', '2005-08-03', '2006-08-03'),        # 2023 draft: made 4 years younger
])
def test_a_player_made_younger_stays_put_on_shift_and_undo(monkeypatch, first, last, real, stored):
    assert pu._class_date(ts.shift_date(real, -3), 2024) == stored
    w = _world(3)
    w.add(50, first, last, stored, club=120, draft=124)
    monkeypatch.setattr(ts, '_update_made', lambda world, i: i == 50)
    refs = ts.references()
    assert not [c for c in ts.plan(w, 3, refs=refs)['changes'] if c['id'] == 50]
    assert not [c for c in ts.plan(w, 0, refs=refs)['changes'] if c['id'] == 50]
    ts.run_on_real_calendar(w, lambda world: None, refs=refs)
    assert players.birth(w, 50) == stored


def test_a_player_made_four_years_younger_is_not_moved_by_the_shift(monkeypatch):
    w = _world(0)                       # real dates; the prospects update wrote him on the game's calendar
    w.add(50, 'Danny', 'Nelson', '2006-08-03', club=120, draft=124)
    monkeypatch.setattr(ts, '_update_made', lambda world, i: i == 50)
    assert not [c for c in ts.plan(w, 3, refs=ts.references())['changes'] if c['id'] == 50]


def test_one_whose_date_does_not_give_his_class_is_still_moved(monkeypatch):
    w = _world(0)
    w.add(50, 'Danny', 'Nelson', '2007-08-03', club=120, draft=124)     # 16 at the 2024 draft: not where the game needs him
    monkeypatch.setattr(ts, '_update_made', lambda world, i: i == 50)
    assert [c for c in ts.plan(w, 3, refs=ts.references())['changes'] if c['id'] == 50]


def _stock_junior(born='2006-05-17'):
    """One of EA's own undrafted juniors: the fields the prospects update leaves are his by chance."""
    w = _world(0)
    w.add(50, 'Stock', 'Junior', born, club=120, draft=124, pos=4)
    for tag in ('AEHM', 'QOur', 'dCnv', 'ywRO', 'BQVU', 'kKYN'):
        w.set_bio(50, tag, 1)
    w.set_bio(50, 'oENT', 0)
    w.set_bio(50, 'pPaD', players.HEADS['S'])
    assert ts._update_made(w, 50)
    return w


def _ref(first, born):
    return {'first': first, 'last': 'Junior', 'birth': born, 'source': 'prospect'}


@pytest.mark.parametrize('more', [[], [('Stock', '2002-05-18')], [('Peter', '2002-05-17')]])
def test_an_untouched_stock_junior_moves_with_the_ages(more):
    w = _stock_junior()                 # nobody knows a real birth date for him; another day or first name is another man
    ts.apply(w, ts.plan(w, 3, refs=ts.references(dataset=False) + [_ref(*x) for x in more]))
    assert players.birth(w, 50) == '2003-05-17'


def test_with_a_known_earlier_birth_date_he_was_made_younger_and_stays():
    w = _stock_junior()
    refs = ts.references(dataset=False) + [_ref('Stock', '2002-05-17')]
    assert not [c for c in ts.plan(w, 3, refs=refs)['changes'] if c['id'] == 50]
