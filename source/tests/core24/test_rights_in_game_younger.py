"""A junior of the stock roster that the prospects update sends back into the draft (his NHL club has no place for him) is
made younger for the game's class on his own row. Only NHL.com has his real birth date, so without it the time shift has
no measure of him and moves him like one of EA's own juniors: Back made him 14 and put him in the 2027 class, and the
Roster tab showed a real birth date two years off. The Franchise ages card reads the lists the update saved."""
import time

from nhl24_core import players, prospect_rights as pr, prospect_update as pu, sources, timeshift as ts
from overtime_roster.app import ages_ctl
from test_prospect_live import _listed, _live, _pick
from test_prospect_rights import _world

NAMES = [f'P{chr(97 + i)}' for i in range(pr.KEEP + 3)]


def _written():
    w = _world(3)
    for i, first in enumerate(NAMES):
        w.add(100 + i, first, 'Kraken', '2004-05-05', club=120, draft=122)
        w.set_rating(100 + i, 'hFLF', 50 + i)
    live = _live([(f'{n} Kraken', 'SEA', False) for n in NAMES], [_listed(i + 1, n, 'Kraken') for i, n in enumerate(NAMES)],
                 {2025: [_pick(1 + 20 * i, n, 'Kraken') for i, n in enumerate(NAMES)]})
    plan = pu.preview(w, dataset={**pu.load_dataset_with_csv(), 'prospects': []}, rights=True, live=live, calendar=3)
    assert not pu.apply(w, plan)['failed']
    back = [i for i in range(100, 100 + len(NAMES)) if players.birth(w, i) == '2006-05-05']
    assert back and all(w.bio(i, ts.DRAFT_YEAR) == 124 and ts._undrafted(w, i) for i in back)   # made 2 years younger
    return w, back


def test_without_the_lists_back_and_apply_bring_him_back_where_he_was():
    w, back = _written()
    refs = ts.references(pu.load_dataset_with_csv())                    # no NHL.com list at hand: no worse than before
    assert ages_ctl.AgesCtl._refs('') is None
    moved = {c['id'] for c in ts.plan(w, 0, refs=refs)['changes'] if c['id'] >= 100}
    assert moved == set(range(100, 100 + len(NAMES)))
    ts.apply(w, ts.plan(w, 0, refs=refs))
    ts.apply(w, ts.plan(w, 3, refs=refs))
    assert all(players.birth(w, i) == '2006-05-05' for i in back)


def test_with_the_lists_the_update_saved_he_stays_on_back_and_shift_and_shows_his_real_date():
    w, back = _written()
    web = sources.Web(False)
    web._keep(pr.CLUB.format(club='SEA'), time.time(), [_listed(i + 1, n, 'Kraken') for i, n in enumerate(NAMES)])
    assert len(pr.saved_births()) == len(NAMES)
    refs = ages_ctl.AgesCtl._refs('')
    cal = ages_ctl.measure(w, refs)
    assert all(cal.real(i, players.birth(w, i)) == '2007-05-05' for i in range(100, 100 + len(NAMES)))
    assert not [c for c in ts.plan(w, 0, refs=refs)['changes'] if c['id'] in back]
    ts.apply(w, ts.plan(w, 0, refs=refs))
    assert all(players.birth(w, i) == '2006-05-05' for i in back)        # not 2009: 14, in the 2027 class
    ts.apply(w, ts.plan(w, 3, refs=refs))
    assert all(players.birth(w, i) == '2006-05-05' for i in back)
    assert all(players.birth(w, i) == '2004-05-05' for i in range(100, 100 + len(NAMES)) if i not in back)


def test_a_stock_junior_moved_with_the_roster_comes_back_with_it():
    w = _world(0)
    w.add(50, 'Stock', 'Junior', '2006-05-17', club=120, draft=124, pos=4)
    for tag in ('AEHM', 'QOur', 'dCnv', 'ywRO', 'BQVU', 'kKYN'):
        w.set_bio(50, tag, 1)
    w.set_bio(50, 'oENT', 0)
    w.set_bio(50, 'pPaD', players.HEADS['S'])
    refs = ts.references(dataset=False)
    ts.apply(w, ts.plan(w, 3, refs=refs))
    assert players.birth(w, 50) == '2003-05-17' and not ts._update_made(w, 50)
    ts.apply(w, ts.plan(w, 0, refs=refs))
    assert players.birth(w, 50) == '2006-05-17'
