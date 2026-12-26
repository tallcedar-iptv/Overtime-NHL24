"""Drafted players the game's own roster has already (prospect_rights.in_game): matched without doubt, given their NHL club
and never made twice or lowered. No page is read: the live data is made up."""
import collections
import os
import shutil

import pytest

from nhl24_core import players, prospect_rights as pr, prospect_update as pu, timeshift as ts
from nhl24_core.world import CODES, NUMBERS
from test_prospect_live import _listed, _live, _pick
from test_prospect_rights import _world

TEAM = [c for c in NUMBERS if 1 <= NUMBERS[c] <= 32]


def _found(w, live, back=3):
    return {i: p['status'] for i, p in pr.in_game(w, live, back).items()}


def test_a_drafted_junior_of_the_stock_roster_is_found_by_his_birth_date():
    w = _world(3)
    w.add(50, 'New', 'Man', '2004-05-05', club=120, draft=122)
    w.add(51, 'New', 'Man', '2001-01-09', club=121, draft=119)              # another man of that name
    live = _live([('New Man', 'SEA', False)], [_listed(1)], {2025: [_pick(4)]})
    found = pr.in_game(w, live, 3)
    assert list(found) == [50] and found[50]['row'] == 50
    status, ident = found[50]['status'], found[50]['identity']
    assert (status['rights_team'], status['draft']['team'], status['draft']['overall']) == ('SEA', 'UTA', 4)
    assert ident['birth_date'] == '2007-05-05'
    w.set_bio(50, 'Kswi', 29)                                               # neither is he, by the date NHL.com lists
    assert not _found(w, live)


def test_without_a_birth_date_only_one_of_the_right_age_will_do():
    w = _world(3)
    w.add(50, 'New', 'Man', '2004-05-05', club=120, draft=122)
    w.add(51, 'New', 'Man', '1977-07-17', club=345, draft=96)               # too old for that draft
    live = _live([('New Man', 'SEA', False)], (), {2025: [_pick(4)]})
    assert list(_found(w, live)) == [50]
    w.add(52, 'New', 'Man', '2004-02-02', club=122, draft=122)              # two could be him: nobody is
    assert not _found(w, live)
    del w._bio[52]
    assert not _found(w, _live([('New Man', 'SEA', False)], (), {2025: [_pick(4)], 2024: [_pick(50)]}))


def test_whose_rights_he_is():
    w = _world(3)
    w.add(50, 'New', 'Man', '2004-05-05', club=120, draft=122)
    w.add(51, 'Old', 'Pick', '2003-05-05', club=120, draft=121)
    live = _live((), (), {2023: [_pick(9, 'Any', 'Body')], 2024: [_pick(5, 'Old', 'Pick')], 2025: [_pick(4, club='ARI')],
                          2026: [_pick(1, 'Some', 'Body')]})
    found = _found(w, live)                                                 # NHL.com names nobody
    assert list(found) == [50] and found[50]['rights_team'] == found[50]['draft']['team'] == 'UTA'      # of the last two drafts
    page = {**_listed(2, 'Old', 'Pick', '2006-05-05'), 'club': 'BOS'}       # on a club's prospect page
    assert _found(w, {**live, 'prospects': [page]})[51]['rights_team'] == 'BOS'
    w.set_bio(50, 'dbBW', 5)                                                # the stock roster says who has him: left alone
    assert 50 not in _found(w, live)


def _stock_plan(names, **options):
    """A roster on the game's calendar with the stock players `names`, all Seattle's, and the plan for it."""
    w = _world(3)
    for i, (first, own) in enumerate(names):
        w.add(100 + i, first, 'Kraken', '2004-05-05', club=120, draft=122)
        w.set_rating(100 + i, 'hFLF', own)
    live = _live([(f'{n} Kraken', 'SEA', False) for n, _o in names], [_listed(i + 1, n, 'Kraken') for i, (n, _o) in enumerate(names)],
                 {2025: [_pick(1 + 20 * i, n, 'Kraken') for i, (n, _o) in enumerate(names)]})
    stock = {i: {**p, 'own_overall': w.overall(i)} for i, p in pr.in_game(w, live, 3).items()}
    return w, stock, pu.load_plan(rights=True, live=live, in_game=stock, clubs=pu._in_game(w), **options)


@pytest.mark.parametrize('board', [None, {'certainty': 0}])
def test_a_clubs_places_go_to_the_best_and_ratings_stay_the_models(board):
    names = [(f'P{chr(97 + i)}', 50 + i) for i in range(pr.KEEP + 3)]
    _w, stock, plan = _stock_plan(names, board=board)
    rows = {e['row']: e for e in plan['entries'] if 'row' in e}
    assert set(rows) == set(stock) and len(rows) == len(names)              # once each, not a second time as a new player
    assert sum(e['prospect']['identity']['name'].endswith(' Kraken') for e in plan['entries']) == len(names)
    assert not any('draft_bump' in e for e in rows.values())
    assert any(e['prospect']['status'].get('back_in_draft') for e in rows.values())
    seattle = [e for e in plan['entries'] if pu._keeps_club(e['prospect'], True)
               and (e['prospect']['status'].get('rights_team') or e['prospect']['status']['draft']['team']) == 'SEA']
    assert len(seattle) == pr.KEEP


def test_on_real_dates_they_wait_for_the_ages():
    w = _world(0)
    w.add(50, 'New', 'Man', '2007-05-05', club=120, draft=125)
    live = _live([('New Man', 'SEA', False)], [_listed(1)], {2025: [_pick(4)]})
    plan = pu.preview(w, dataset={**pu.load_dataset_with_csv(), 'prospects': []}, rights=True, live=live)
    assert not plan['changes']
    assert any(n.startswith("1 drafted player of the game's own roster can get their NHL club once") for n in plan['notes'])


# --- recent picks on AHL clubs --------------------------------------------------------------------------------------------
def test_a_high_pick_on_an_ahl_club_is_raised_and_nobody_is_lowered():
    w = _world(3)
    people = ((60, 'Ahl', 40, 55), (61, 'Good', 40, 90), (62, 'Nhl', 3, 55))
    for i, first, club, own in people:
        w.add(i, first, 'Kraken', '2004-05-05', club=club, draft=122)
        players.write_overall(w, i, own)
        w.set_rating(i, 'QoMA', 6)
        w.set_rating(i, 'mBef', 1)
    live = _live([(f'{f} Kraken', 'SEA', False) for _i, f, _c, _o in people],
                 [_listed(i, f, 'Kraken') for i, f, _c, _o in people],
                 {2025: [_pick(8 + i, f, 'Kraken') for i, (_n, f, _c, _o) in enumerate(people)]})
    found = pr.in_game(w, live, 3)
    assert set(found) == {60, 61, 62}
    rows = pu._raises(w, found, '2026-12-26')
    assert [r['id'] for r in rows] == [60] and rows[0]['text'].startswith('Update: overall 55 -> ')
    before = {k: dict(v) for k, v in w._ratings.items()}, {k: dict(v) for k, v in w._bio.items()}
    to = pu._lift(w, 60, rows[0]['result'], write=True)
    assert w.overall(60) == to > 60 and w.rating(60, 'QoMA') < 6 and w.rating(60, 'mBef') == 1
    assert w._bio == before[1] and all(w._ratings[i] == before[0][i] for i in (61, 62))
    assert not pu._raises(w, found, '2026-12-26')                           # once is enough


def test_a_stock_prospect_whose_rights_were_traded():
    w = _world(3)
    w.add(50, 'New', 'Man', '2002-05-05', club=120, draft=120, drafted=True)
    w.set_bio(50, 'dbBW', NUMBERS['PIT'])
    live = _live([('New Man', 'FLA', False)], [_listed(1, born='2005-05-05')], {2023: [_pick(91)], 2024: [], 2025: []})
    data = {**pu.load_dataset_with_csv(), 'prospects': []}
    before = dict(w._bio[50])
    plan = pu.preview(w, dataset=data, rights=True, live=live, calendar=3)
    row, = plan['changes']
    assert row['text'] == f"Update: Team {NUMBERS['PIT']} prospect -> Team {NUMBERS['FLA']} prospect"
    assert not pu.apply(w, plan)['failed'] and w._bio[50] == {**before, 'dbBW': NUMBERS['FLA']}       # nothing else
    assert not pu.preview(w, dataset=data, rights=True, live=live, calendar=3)['changes']
    w.set_bio(50, 'dbBW', NUMBERS['PIT'])                                   # NHL.com names nobody, or the option is off
    assert not pu.preview(w, dataset=data, rights=True, live={**live, 'holders': []}, calendar=3)['changes']
    assert not pu.preview(w, dataset=data, live=live, calendar=3)['changes']


def test_one_made_younger_is_still_found_with_a_month_that_differs(monkeypatch):
    seed = pu.load_dataset_with_csv()
    he = next(p for p in seed['prospects'] if p['identity']['name'] == 'Louis-Alex Tremblay')
    born = ts.shift_date(he['identity']['birth_date'], -3)
    assert pu._class_date(born, 2024) != born                               # his class makes him younger
    w = _world(3)
    w.add(50, 'Louis-Alex', 'Tremblay', f'{born[:5]}01{born[7:]}', club=122, draft=122, pos=4)
    plan = pu.preview(w, dataset={**seed, 'prospects': [he]})
    assert [(c['action'], c['id']) for c in plan['changes']] == [('update', 50)]


def test_a_pick_on_a_club_who_is_shown_as_undrafted_gets_his_draft():
    w = _world(3)
    w.add(50, 'New', 'Man', '2004-05-05', club=26)
    w.add(51, 'Has', 'One', '2004-05-05', club=26, draft=120, drafted=True)
    w.add(52, 'New', 'Name', '2004-05-05', club=9)                          # nobody lists his birth date, and he is another club's
    for i in (50, 51, 52):
        w.set_bio(i, 'dbBW', w.club(i))
    live = _live([('New Man', 'SJS', True), ('New Name', 'SEA', False)], [_listed(1), _listed(2, 'Has', 'One')],
                 {2025: [_pick(4), _pick(5, 'Has', 'One'), _pick(6, 'New', 'Name')]})
    data, before = {**pu.load_dataset_with_csv(), 'prospects': []}, {i: dict(w._bio[i]) for i in (50, 51, 52)}
    plan = pu.preview(w, dataset=data, rights=True, live=live, calendar=3)
    assert [(c['id'], c['text']) for c in plan['changes']] == [(50, f"Update: drafted 2025 by Team {NUMBERS['UTA']}, round 1, pick 4")]
    assert not pu.apply(w, plan)['failed']
    assert w._bio[50] == {**before[50], 'YKzW': 122, 'vgWu': NUMBERS['UTA'], 'ccjU': 1, 'tTfW': 4}      # who holds him stays
    assert w._bio[51] == before[51] and w._bio[52] == before[52]
    assert not pu.preview(w, dataset=data, rights=True, live=live, calendar=3)['changes']
    # like everybody else's, his draft moves with the calendar, once
    ts.apply(w, ts.plan(w, 0, refs=ts.references(dataset=False)))
    assert (w.bio(50, 'YKzW'), players.birth(w, 50)) == (125, '2007-05-05') and not ts._rights_made(w, 50)


# --- on a real roster ----------------------------------------------------------------------------------------------------
def test_desnoyers_is_utahs_on_a_real_slot(real_slot, savedata):
    """The fourth pick of 2025 is on his junior club in the stock roster; NHL.com's lists of players leave him out."""
    from nhl24_core import open_slot
    dst = savedata / os.path.basename(real_slot)
    shutil.copytree(real_slot, dst)
    w = open_slot(str(savedata), dst.name)._world
    ts.apply(w, ts.plan(w, 3, refs=ts.default_references(), assume_current=0))
    he = [i for i in w.named() if w.name(i) == 'Caleb Desnoyers']
    if len(he) != 1 or w.club(he[0]) <= 68 or w.bio(he[0], 'dbBW'):
        pytest.skip('this roster has him elsewhere')
    live = _live([('No Body', 'SEA', False)], (), {2025: [_pick(4, 'Caleb', 'Desnoyers', 'UTA')]})
    plan = ts.app_prospects_preview(w, rights=True, live=live)
    row = next(c for c in plan['changes'] if c['id'] == he[0])
    assert row['action'] == 'update' and 'prospect (drafted 2025, round 1, pick 4)' in row['text']
    pu.apply(w, plan)
    assert (CODES[w.bio(he[0], 'dbBW')], w.bio(he[0], 'YKzW')) == ('UTA', 122)
    assert sum(w.name(i) == 'Caleb Desnoyers' for i in w.named()) == 1


def test_stock_juniors_get_their_club_on_a_real_slot(real_slot, savedata):
    from nhl24_core import open_slot
    dst = savedata / os.path.basename(real_slot)
    shutil.copytree(real_slot, dst)
    r = open_slot(str(savedata), dst.name)
    before = bytes(r._world.db)
    refs = ts.default_references()
    ts.apply_to_roster(r, 3, prospects=False, assume_current=0, message=lambda out: 'Ages.')
    w = r._world
    held = {i: w.bio(i, 'dbBW') for i in w.named() if w.bio(i, 'dbBW')}
    known = {pu._norm(x['first'] + x['last']) for x in refs}
    names = collections.Counter(pu._norm(w.name(i)) for i in w.named())
    free = [i for i in sorted(w.rated) if i <= pu.MADE_IDS and 99 <= w.club(i) < 159 and not w.bio(i, 'dbBW')
            and ts._undrafted(w, i) and '2003-09-16' <= players.birth(w, i) <= '2004-09-15'
            and names[pu._norm(w.name(i))] == 1 and pu._norm(w.name(i)) not in known][:40]
    assert len(free) > 20
    overall = {i: w.overall(i) for i in w.rated}
    farm = min((i for i in w.rated if 37 <= w.club(i) <= 68 and w.bio(i, 'dbBW') and names[pu._norm(w.name(i))] == 1
                and pu._norm(w.name(i)) not in known and '2000-09-16' <= players.birth(w, i) <= '2004-09-15'
                and w.overall(i) < 66), key=w.overall)
    top = _pick(1, w.first(farm), w.last(farm), CODES[w.bio(farm, 'dbBW')])
    live = _live([(w.name(i), TEAM[k % 2], False) for k, i in enumerate(free)], (),
                 {2025: [_pick(k + 2, w.first(i), w.last(i), TEAM[k % 2]) for k, i in enumerate(free)] + [top],
                  2026: [_pick(1, 'No', 'Body')]})
    clubs = {i: w.club(i) for i in w.rated if 1 <= w.club(i) <= 68}
    people = len(w.at)

    def work(world):
        res = pu.apply(world, ts.app_prospects_preview(world, rights=True, live=live))
        assert not res['failed']
        return 'Prospects.', [], res['ids']
    r._edit('prospects', work)
    w = r._world
    kept, back = [i for i in free if w.bio(i, 'dbBW')], [i for i in free if not w.bio(i, 'dbBW')]
    assert kept and back and all(w.bio(i, 'dbBW') == NUMBERS[TEAM[k % 2]] for k, i in enumerate(free) if i in kept)
    for i in kept:
        assert (w.bio(i, 'YKzW'), CODES[w.bio(i, 'vgWu')], w.bio(i, 'tTfW')) == (122, TEAM[free.index(i) % 2], free.index(i) + 2)
    for i in back:                                                          # in the 2024 draft by his birth date
        assert w.bio(i, 'YKzW') == 124 and '2005-09-16' <= players.birth(w, i) <= '2006-09-15'
    assert all(w.overall(i) >= overall[i] for i in free) and any(w.overall(i) > overall[i] for i in free)
    assert all(w.bio(i, 'dbBW') == club for i, club in held.items() if pu._norm(w.name(i)) not in known)
    names = collections.Counter(pu._norm(w.name(i)) for i in w.named())
    assert len(w.at) > people and all(names[pu._norm(w.name(i))] == 1 for i in free)            # nobody a second time
    assert w.overall(farm) > overall[farm]                                  # the first pick, on an AHL club
    assert all(w.club(i) == club and (i == farm or w.overall(i) == overall[i]) for i, club in clubs.items())
    assert not players.franchise_check(w, [*free, farm])
    again = ts.app_prospects_preview(w, rights=True, live=live)['counts']
    assert again['add'] == again['update'] == 0
    assert not {c['id'] for c in ts.plan(w, 3, refs=refs)['changes']} & set(free)
    r.undo()
    r.undo()
    r._world.flush()
    assert bytes(r._world.db) == before
