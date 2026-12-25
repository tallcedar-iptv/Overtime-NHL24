"""Time shift: calendar offset, measuring a roster's calendar, plan/apply/undo, limits, draft classes, prospects on the
shifted calendar and the 0.1.23 migration. A small fake roster stands in for a save; a gated test runs the whole thing
on a copy of a real slot."""
import copy
import datetime

import pytest

from nhl24_core import players, prospect_data, prospect_update as pu, timeshift as ts
from nhl24_core.errors import EditError

BITS = {'qFnd': 8, 'JKLp': 4, 'Kswi': 5, 'YKzW': 8, 'GKKz': 8, 'vgWu': 6, 'ccjU': 4, 'tTfW': 8, 'dXSB': 10,
        'gkKW': 3}


class FakeWorld:
    """Enough of nhl24_core.world.World for the time shift and the prospects planner (no templates: no new players)."""

    def __init__(self):
        self._bio, self._names, self.rated, self._ratings = {}, {}, {}, {}
        self.fields = {'ubPc': {tag: (tag, 0, 0, bits) for tag, bits in BITS.items()}}
        self.team_names, self.teams = {}, {}

    def add(self, w, first, last, born, club=1, draft=255, drafted=False, age_year=None, pos=1):
        y, m, d = map(int, born.split('-'))
        self._names[w] = (first, last)
        self.rated[w] = ('dSvy', 0)
        self._ratings[w] = {}
        self._bio[w] = {'qFnd': y - 1900, 'JKLp': m - 1, 'Kswi': d - 1, 'YKzW': draft, 'dXSB': club, 'gkKW': pos,
                        'vgWu': 5 if drafted else 0, 'ccjU': 1 if drafted else 0, 'tTfW': 12 if drafted else 0,
                        'GKKz': age_year if age_year is not None else 0}
        return w

    @property
    def at(self):
        return {w: i for i, w in enumerate(self._bio)}

    def named(self):
        return list(self._bio)

    def first(self, w):
        return self._names[w][0]

    def last(self, w):
        return self._names[w][1]

    def name(self, w):
        return ' '.join(self._names[w])

    def bio(self, w, tag):
        return self._bio[w].get(tag, 0)

    def set_bio(self, w, tag, value):
        if not 0 <= value < 1 << self.fields['ubPc'].get(tag, (tag, 0, 0, 16))[3]:
            raise EditError(f'{value} does not fit in the roster')
        self._bio[w][tag] = value

    def club(self, w):
        return self._bio[w]['dXSB']

    def club_row(self, w):
        return {'mCcl': 0, 'hSZj': 1} if self.club(w) else None

    def position(self, w):
        return {1: 'C', 4: 'LD', 6: 'G'}.get(self._bio[w]['gkKW'], 'C')

    def group(self, w):
        return 'G' if self.position(w) == 'G' else 'S'

    def templates(self, position):
        return []

    def look(self, number):
        raise KeyError(number)

    def team_name(self, number):
        return f'Team {number}'

    def where(self, number):
        return self.team_name(number)

    def rating(self, w, tag):
        return self._ratings[w].get(tag, 50)

    def set_rating(self, w, tag, value):
        self._ratings[w][tag] = value

    def overall(self, w):
        return self.rating(w, 'hFLF')

    def birth(self, w):
        return players.birth(self, w)


def roster(shifted=0):
    """A sample 2026-27 roster with real birth dates moved back `shifted` years."""
    s = lambda born: ts.shift_date(born, -shifted)
    w = FakeWorld()
    w.add(1, 'Connor', 'McDavid', s('1997-01-13'), club=22, draft=115 - shifted, drafted=True)
    w.add(2, 'Sidney', 'Crosby', s('1987-08-07'), club=24, draft=105 - shifted, drafted=True)
    w.add(3, 'Cale', 'Makar', s('1998-10-30'), club=8, draft=117 - shifted, drafted=True)
    w.add(4, 'Quinn', 'Hughes', s('1999-10-14'), club=31, draft=118 - shifted, drafted=True)
    w.add(5, 'Macklin', 'Celebrini', s('2006-06-13'), club=26, draft=124 - shifted, drafted=True)
    # a real 2025 draftee on an AHL club: in the game's future until shifted
    w.add(6, 'Draft', 'Pick', s('2007-03-03'), club=40, draft=125 - shifted, drafted=True,
          age_year=int(s('2007-03-03')[:4]) + 28 - 1900)
    # a stock undrafted 2024 prospect nobody updated (no reference): his draft has passed in reality
    w.add(7, 'Stock', 'Prospect', s('2006-05-05'), club=120, draft=124 - shifted)
    # an undrafted free agent and a goalie with no draft year
    w.add(8, 'Free', 'Agent', s('1995-02-28'), club=0)
    w.add(9, 'Leap', 'Year', s('2000-02-29') if not shifted else ts.shift_date('2000-02-29', -shifted), club=3)
    return w


def snapshot(world):
    return copy.deepcopy((world._bio, world._ratings))


REFS = ts.references(dataset=False)
HAGE = next(p for p in prospect_data.load_dataset()['prospects'] if p['identity']['name'] == 'Michael Hage')


def add_hage(world, years_back=0, draft=124):
    """Michael Hage as 0.1.23 writes him (real birth, game 2024 class) or 0.1.19-0.1.22 (real 2027 class)."""
    born = ts.shift_date(HAGE['identity']['birth_date'], -years_back)
    return world.add(50, 'Michael', 'Hage', born, club=120, draft=draft,
                     age_year=int(born[:4]) + 28 - 1900)


def refs_with(prospect):
    return ts.references(dataset={'prospects': [prospect]})


# --- calendar ------------------------------------------------------------------------------------------------------
def test_offset_follows_the_real_season():
    assert ts.default_offset(datetime.date(2026, 12, 25)) == 3
    assert ts.default_offset(datetime.date(2027, 6, 30)) == 3
    assert ts.default_offset(datetime.date(2027, 7, 1)) == 4
    assert ts.default_offset(datetime.date(2023, 10, 10)) == 0
    # the prospects update maps the real 2027 class to the game's 2024 draft: the same three years
    assert ts.draft_offset(prospect_data.load_dataset()) == 3 == ts.default_offset(datetime.date(2026, 12, 25))


def test_shift_date_and_leap_day():
    assert ts.shift_date('1997-01-13', -3) == '1994-01-13'
    assert ts.shift_date('2000-02-29', -3) == '1997-02-28'
    assert ts.shift_date('2000-02-29', -4) == '1996-02-29'


# --- measuring ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize('back', [0, 3, 4])
def test_detect_measures_the_calendar(back):
    det = ts.detect(roster(back), REFS)
    assert det['offset'] == back
    assert det['matched'] == 5
    assert det['agreement'] == 1.0


def test_detect_fails_closed():
    w = FakeWorld()
    w.add(1, 'Connor', 'McDavid', '1997-01-13')
    det = ts.detect(w, REFS)
    assert det['offset'] is None and 'only 1' in det['reason']
    with pytest.raises(EditError, match='could not be measured'):
        ts.plan(w, 3, refs=REFS)
    # the caller may say which calendar it is on
    assert ts.plan(w, 3, refs=REFS, assume_current=0)['counts']['move'] == 1
    mixed = roster(0)
    for w_ in (1, 2, 3):
        players.set_birth(mixed, w_, ts.shift_date(players.birth(mixed, w_), -3))
    det = ts.detect(mixed, REFS)
    assert det['offset'] is None and 'disagree' in det['reason']


def test_name_must_match_not_just_the_date():
    w = roster(0)
    w._names[1] = ('Someone', 'Else')
    assert 1 not in ts.detect(w, REFS)['rows']


# --- plan and apply -------------------------------------------------------------------------------------------------
def test_shift_makes_game_ages_real_and_moves_draft_years():
    w = roster(0)
    p = ts.plan(w, 3, refs=REFS)
    assert p['current_offset'] == 0 and p['measured'] and not p['blocked']
    by = {c['id']: c for c in p['changes']}
    assert set(by) == set(range(1, 10))
    # McDavid: 26 on the game's opening night before, 29 after = his real age in Dec 2026
    assert by[1]['game_age_before'] == 26 and by[1]['game_age_after'] == 29
    assert by[1]['game_age_after'] == ts.age_on('1997-01-13', datetime.date(2026, 12, 25))
    assert (by[1]['draft_before'], by[1]['draft_after']) == (2015, 2012)
    # a real 2025 draftee is no longer drafted in the game's future (2023-24)
    assert (by[6]['draft_before'], by[6]['draft_after']) == (2025, 2022)
    # the stock 2024 prospect's draft has passed: undrafted, draft year 2021
    assert (by[7]['draft_before'], by[7]['draft_after']) == (2024, 2021)
    assert by[8]['draft_before'] is None and 'YKzW' not in by[8]['bio']
    assert by[9]['birth_after'] == '1997-02-28' and p['feb29'] == ['Leap Year']
    res = ts.apply(w, p)
    assert res['count'] == 9
    assert players.birth(w, 1) == '1994-01-13'
    assert w.bio(6, 'GKKz') == 2004 + 28 - 1900
    assert w.bio(8, 'YKzW') == 255


def test_shift_is_idempotent():
    w = roster(0)
    ts.apply(w, ts.plan(w, 3, refs=REFS))
    after = snapshot(w)
    again = ts.plan(w, 3, refs=REFS)
    assert again['current_offset'] == 3 and again['changes'] == []
    assert ts.apply(w, 3, refs=REFS)['changed'] is False
    assert snapshot(w) == after
    # a roster built on the shifted calendar from the start needs nothing either
    assert ts.plan(roster(3), 3, refs=REFS)['changes'] == []


def test_undo_returns_to_real_dates():
    w = roster(0)
    before = snapshot(w)
    ts.apply(w, ts.plan(w, 3, refs=REFS))
    back = ts.undo_plan(w, refs=REFS)
    assert back['current_offset'] == 3 and back['target_offset'] == 0
    ts.apply(w, back)
    restored = snapshot(w)
    # 29 February cannot come back from 28 February in a common year: everything else is exact
    assert restored[0][9]['Kswi'] == 27 and before[0][9]['Kswi'] == 28
    restored[0][9]['Kswi'] = before[0][9]['Kswi']
    assert restored == before


def test_moving_from_3_to_4_years():
    w = roster(3)
    p = ts.plan(w, 4, refs=REFS)
    assert {c['years'] for c in p['changes']} == {-1}
    ts.apply(w, p)
    assert ts.detect(w, REFS)['offset'] == 4
    assert players.birth(w, 1) == '1993-01-13'


def test_limits_fail_closed_and_write_nothing():
    w = roster(0)
    w.add(20, 'Old', 'Timer', '1901-06-01', club=0)
    before = snapshot(w)
    p = ts.plan(w, 3, refs=REFS)
    assert [b['id'] for b in p['blocked']] == [20]
    assert 'between 1900-01-01 and 2020-12-31' in p['blocked'][0]['reason']
    with pytest.raises(EditError, match='would not fit the save'):
        ts.apply(w, p)
    assert snapshot(w) == before
    # going back to real dates cannot pass 2020-12-31 either
    w2 = roster(3)
    w2.add(21, 'Young', 'Kid', '2019-01-01', club=0)
    blocked = ts.undo_plan(w2, refs=REFS)['blocked']
    assert [b['id'] for b in blocked] == [21]
    # a draft year the 8-bit field cannot hold
    w3 = roster(0)
    w3.add(22, 'Ancient', 'Draft', '1950-01-01', club=0, draft=1, drafted=True)
    assert any(b['field'] == 'YKzW' for b in ts.plan(w3, 3, refs=REFS)['blocked'])


def test_bad_offsets_and_stale_plans():
    w = roster(0)
    for bad in (-1, 11, 2.5, '3'):
        with pytest.raises(EditError, match='whole number'):
            ts.plan(w, bad, refs=REFS)
    p = ts.plan(w, 3, refs=REFS)
    players.set_birth(w, 2, '1987-08-08')
    with pytest.raises(EditError, match='changed since the plan'):
        ts.apply(w, p)
    assert players.birth(w, 1) == '1997-01-13'


# --- prospects and the 0.1.23 draft classes --------------------------------------------------------------------------
def test_0123_prospect_class_is_kept_and_birth_shifted():
    w = roster(0)
    add_hage(w, 0, draft=124)
    refs = REFS + refs_with(HAGE)
    p = ts.plan(w, 3, refs=refs)
    c = next(c for c in p['changes'] if c['id'] == 50)
    assert c['reason'] == 'measured'
    assert (c['draft_before'], c['draft_after']) == (2024, 2024)
    assert p['counts']['kept_draft_class'] == 1
    ts.apply(w, p)
    born = players.birth(w, 50)
    # 18 at the game's 2024 draft, the same age he is at the real 2027 draft
    assert ts.age_on(born, datetime.date(2024, 6, 28)) == ts.age_on(HAGE['identity']['birth_date'],
                                                                      datetime.date(2027, 6, 25))
    assert w.bio(50, 'GKKz') == int(born[:4]) + 28 - 1900


def test_mixed_roster_is_repaired_not_shifted_twice():
    w = roster(3)
    add_hage(w, 0, draft=124)            # added later on real dates by an old-style prospects run
    refs = REFS + refs_with(HAGE)
    p = ts.plan(w, 3, refs=refs)
    assert [(c['id'], c['years']) for c in p['changes']] == [(50, -3)]
    # a second copy already on the shifted calendar: shifting the late one would make two of him
    w.add(51, 'Michael', 'Hage', ts.shift_date(HAGE['identity']['birth_date'], -3), club=121, draft=124)
    p = ts.plan(w, 3, refs=refs)
    assert p['duplicates'] and set(p['duplicates'][0]['ids']) == {50, 51}


def test_prospects_preview_matches_shifted_rows_and_never_duplicates():
    seed = prospect_data.load_dataset()
    w = roster(0)
    add_hage(w, 0, draft=127)             # a 0.1.19-0.1.22 save: real 2027 class, real birth
    refs = REFS + ts.references(dataset=seed, anchors=False)
    ts.apply(w, ts.plan(w, 3, refs=refs))
    assert w.bio(50, 'YKzW') == 127       # the shift leaves the class to the prospects update
    plan = ts.prospects_preview(w, seed, refs=refs)
    assert plan['time_shift'] == 3
    hage = [c for c in plan['changes'] if c['name'] == 'Michael Hage']
    assert len(hage) == 1 and hage[0]['action'] == 'update' and hage[0]['id'] == 50
    assert hage[0]['desired']['YKzW'] == 124                       # 0.1.23 migration, once
    assert hage[0]['desired']['GKKz'] == w.bio(50, 'qFnd') + 28     # matches the shifted birth
    assert hage[0]['prospect']['identity']['birth_date'] == players.birth(w, 50)
    # the model rated him on his real birth date: same result as the unshifted plan
    plain = pu.load_plan(seed)
    real = next(e for e in plain['entries'] if e['prospect']['identity']['name'] == 'Michael Hage')
    assert hage[0]['result']['projected_current_ovr'] == real['result']['projected_current_ovr']
    assert hage[0]['result']['projected_peak_ovr'] == real['result']['projected_peak_ovr']
    # without the shift the planner would not recognise him (and would add a second Hage on a roster with templates)
    unshifted = pu.preview(w, dataset=seed)
    assert not any(c['name'] == 'Michael Hage' and c['id'] == 50 for c in unshifted['changes'])


def test_prospects_preview_refuses_wrong_calendar():
    seed = prospect_data.load_dataset()
    refs = REFS + ts.references(dataset=seed, anchors=False)
    with pytest.raises(EditError, match='Shift the roster to 3 years back'):
        ts.prospects_preview(roster(0), seed, refs=refs)
    with pytest.raises(EditError, match='must be shifted 3 years, not 4'):
        ts.prospects_preview(roster(4), seed, offset=4, refs=refs)


def test_birth_shift_keeps_preview_unchanged_at_zero():
    seed = prospect_data.load_dataset()
    w = roster(0)
    a = pu.preview(w, dataset=seed)
    b = pu.preview(w, dataset=seed, birth_shift=0)
    assert a['counts'] == b['counts'] and [c['key'] for c in a['changes']] == [c['key'] for c in b['changes']]


# --- helpers that wrap the whole thing -----------------------------------------------------------------------------
def test_run_on_real_calendar_shifts_new_players_too():
    w = roster(3)
    seen = {}

    def work(world):
        seen['mcdavid'] = players.birth(world, 1)          # the roster update sees real dates
        world.add(60, 'New', 'Signing', '2004-04-04', club=12)
        return 'done'
    assert ts.run_on_real_calendar(w, work, refs=REFS) == 'done'
    assert seen['mcdavid'] == '1997-01-13'
    assert ts.detect(w, REFS)['offset'] == 3
    assert players.birth(w, 60) == '2001-04-04'
    assert players.birth(w, 1) == '1994-01-13'


def test_dry_run_changes_nothing_and_reports_both_steps():
    seed = prospect_data.load_dataset()
    w = roster(0)
    add_hage(w, 0, draft=124)
    before = snapshot(w)
    report = ts.dry_run(w, 3, dataset=seed)
    assert snapshot(w) == before
    assert report['shift']['counts']['move'] == 10
    assert report['prospects']['time_shift'] == 3
    hage = [c for c in report['prospects']['changes'] if c['name'] == 'Michael Hage']
    assert len(hage) == 1 and hage[0]['id'] == 50


class FakeRoster:
    def __init__(self, world):
        self._world, self.steps = world, []

    def _edit(self, kind, work, hand=None):
        before = snapshot(self._world)
        message, changes, ids = work(self._world)
        if snapshot(self._world) == before:
            return {'changed': False, 'message': message, 'changes': [], 'players': [], 'edit_id': None}
        self.steps.append((kind, before))
        return {'changed': True, 'message': message, 'changes': changes, 'players': ids, 'edit_id': len(self.steps)}

    def undo(self):
        kind, before = self.steps.pop()
        self._world._bio, self._world._ratings = before


def test_apply_to_roster_is_one_undo_step():
    seed = prospect_data.load_dataset()
    w = roster(0)
    add_hage(w, 0, draft=127)
    before = snapshot(w)
    r = FakeRoster(w)
    out = ts.apply_to_roster(r, 3, dataset=seed)
    assert r.steps[0][0] == 'timeshift'
    assert out['message'].startswith('Time shift: 10 players moved')
    assert out['shift']['count'] == 10
    # the prospects step ran through prospect_update.apply on the shifted roster: Hage updated in place, once
    assert out['prospects']['updated'] == [50] and not out['prospects']['added'] and not out['prospects']['failed']
    assert w.bio(50, 'YKzW') == 124
    # running the whole thing again plans nothing: no player moves, Hage is already up to date
    again = ts.dry_run(w, 3, dataset=seed)
    assert again['shift']['changes'] == []
    assert [c['action'] for c in again['prospects']['changes'] if c['name'] == 'Michael Hage'] == ['same']
    r.undo()
    assert snapshot(w) == before


# --- a real slot ---------------------------------------------------------------------------------------------------
def test_real_slot_shift_import_idempotent_and_undo(real_slot, savedata):
    import os
    import shutil
    from nhl24_core import open_slot
    dst = savedata / os.path.basename(real_slot)
    shutil.copytree(real_slot, dst)
    r = open_slot(str(savedata), dst.name)
    original = bytes(r._db)
    report = ts.dry_run(r._world, 3, assume_current=0)
    assert bytes(r._db) == original
    assert not report['shift']['blocked'], report['shift']['blocked'][:5]
    out = ts.apply_to_roster(r, 3, assume_current=0)
    assert out['changed'] and not (out['prospects'] or {}).get('failed')
    again = ts.dry_run(r._world, 3)
    assert again['shift']['changes'] == []
    assert again['prospects']['counts']['add'] == 0
    r.undo()
    assert bytes(r._db) == original


def test_cli_dry_run_apply_and_refusal(monkeypatch, capsys):
    import importlib.util
    import os
    spec = importlib.util.spec_from_file_location(
        'timeshift_cli', os.path.join(os.path.dirname(__file__), '..', '..', 'tools', 'timeshift.py'))
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    w = roster(0)
    add_hage(w, 0, draft=127)
    saved = []

    class R(FakeRoster):
        def save(self, backups=None):
            saved.append(backups)
    r = R(w)
    monkeypatch.setattr(cli, 'open_slot', lambda savedata, slot: r)
    before = snapshot(w)
    assert cli.main(['sd', 'RosterCustom0', '--years', '3']) == 0
    out = capsys.readouterr().out
    assert 'Connor McDavid: born 1997-01-13 -> 1994-01-13, game age 26 -> 29, draft 2015 -> 2012' in out
    assert 'Dry run: nothing was written' in out
    assert snapshot(w) == before and not saved
    assert cli.main(['sd', 'RosterCustom0', '--years', '3', '--apply', '--backups', 'B']) == 0
    assert saved == ['B'] and players.birth(w, 1) == '1994-01-13'
    capsys.readouterr()
    assert cli.main(['sd', 'RosterCustom0', '--years', '3', '--apply']) == 0
    assert 'Nothing to change.' in capsys.readouterr().out and saved == ['B']
    w.add(70, 'Old', 'Timer', '1900-06-01', club=0)
    assert cli.main(['sd', 'RosterCustom0', '--years', '4']) == 1
    assert 'BLOCKED Old Timer' in capsys.readouterr().out


def test_on_real_dates_guards_the_roster_update(monkeypatch):
    seen = []
    work = lambda world: seen.append(players.birth(world, 1)) or 'ran'
    w = roster(3)
    assert ts.on_real_dates(w, work, refs=REFS) == 'ran'
    assert seen == ['1997-01-13'] and players.birth(w, 1) == '1994-01-13'
    assert ts.on_real_dates(roster(0), work, refs=REFS) == 'ran' and seen[-1] == '1997-01-13'
    small = FakeWorld()
    small.add(1, 'Connor', 'McDavid', '1994-01-13')
    assert ts.on_real_dates(small, work, refs=REFS) == 'ran' and seen[-1] == '1994-01-13'
    mixed = roster(0)
    for w_ in (1, 2, 3):
        players.set_birth(mixed, w_, ts.shift_date(players.birth(mixed, w_), -3))
    with pytest.raises(EditError, match='partly time-shifted'):
        ts.on_real_dates(mixed, work, refs=REFS)


def test_roster_update_plans_on_real_dates(monkeypatch):
    """Roster._plan (preview and apply of the NHL update) runs update.Run on real dates on a shifted roster: its
    matcher allows one year between birth dates, so on shifted dates it would make a second copy of everybody."""
    from nhl24_core import roster as R, update
    seen = {}

    class Run:
        def __init__(self, w, *a, **k):
            self.w = w

        def run(self):
            seen['birth'] = players.birth(self.w, 1)
            self.w.add(80, 'New', 'Callup', '2005-05-05', club=40)
            return self

    monkeypatch.setattr(update, 'Run', Run)
    monkeypatch.setattr(ts, '_DEFAULT_REFS', list(REFS))

    class Self:
        _update = ({}, {}, [])
        _bases = None

        def _hand_now(self):
            return {}
    w = roster(3)
    R.Roster._plan(Self(), w)
    assert seen['birth'] == '1997-01-13'
    assert players.birth(w, 1) == '1994-01-13' and players.birth(w, 80) == '2002-05-05'


def test_unmeasurable_roster_goes_ahead_when_told():
    seed = prospect_data.load_dataset()
    w = FakeWorld()
    w.add(1, 'Some', 'Body', '2000-01-01')
    with pytest.raises(EditError, match='could not be measured'):
        ts.dry_run(w, 3, dataset=seed, refs=[])
    report = ts.dry_run(w, 3, dataset=seed, refs=[], assume_current=0)
    assert report['shift']['counts']['move'] == 1 and report['prospects']['time_shift'] == 3
    out = ts.apply_all(w, 3, dataset=seed, refs=[], assume_current=0)
    assert out['shift']['count'] == 1 and players.birth(w, 1) == '1997-01-01'


def test_cli_bulk_csv_prospects_on_the_shifted_calendar(monkeypatch, capsys, tmp_path):
    import importlib.util
    import os
    spec = importlib.util.spec_from_file_location(
        'timeshift_cli', os.path.join(os.path.dirname(__file__), '..', '..', 'tools', 'timeshift.py'))
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    d = tmp_path / 'csv'
    d.mkdir()
    (d / 'prospects.csv').write_text(
        'prospect_id,name,birth_date,position,position_group,shoots,height_cm,weight_kg,nationality,'
        'hometown,draft_class_year,roster_status,include_in_draft_pool_default,draft_status,draft_year,'
        'draft_round,draft_pick,draft_overall,draft_team,current_team,current_league_id,'
        'current_team_level,as_of_date,source_ids,notes\n'
        'bulk-test-2009,Bulky Testman,2009-01-02,RD,D,R,183,86,CAN,"Town, AB",2027,'
        'undrafted_amateur,true,not_drafted,,,,,,Team X,ohl,junior,2026-12-23,seed_src,note\n', encoding='utf-8')
    (d / 'season_stats.csv').write_text(
        'prospect_id,season,season_type,league_id,league_name,team,team_abbrev,gp,goals,assists,points,'
        'pim,plus_minus,shots,age,source_id,as_of_date\n'
        'bulk-test-2009,2026-27,regular_season,ohl,OHL,Team X,TX,30,5,20,25,10,4,50,17.5,seed_src,2026-12-23\n'
        'bulk-test-2009,2025-26,regular_season,ohl,OHL,Team X,TX,60,15,30,45,20,4,90,16.5,seed_src,2026-12-23\n',
        encoding='utf-8')
    w = roster(3)
    # already in the game from an earlier bulk run, on the shifted calendar
    w.add(90, 'Bulky', 'Testman', '2006-01-02', club=120, draft=124, age_year=2006 + 28 - 1900, pos=4)
    r = FakeRoster(w)
    monkeypatch.setattr(cli, 'open_slot', lambda savedata, slot: r)
    payload = tmp_path / 'report.json'
    assert cli.main(['sd', 'RosterCustom0', '--years', '3', '--csv', str(d), '--json', str(payload)]) == 0
    import json
    report = json.loads(payload.read_text(encoding='utf-8'))
    mine = [c for c in report['prospects']['changes'] if c['name'] == 'Bulky Testman']
    assert len(mine) == 1 and mine[0]['action'] == 'update' and mine[0]['id'] == 90
    assert report['shift']['changes'] == []


# --- the Patch tab's prospects Check ---------------------------------------------------------------------------------
def test_app_check_on_a_shifted_roster_matches_and_never_duplicates():
    seed = prospect_data.load_dataset()
    refs = REFS + ts.references(dataset=seed, anchors=False)
    w = roster(0)
    add_hage(w, 0, draft=127)
    ts.apply(w, ts.plan(w, 3, refs=refs))
    plan = ts.app_prospects_preview(w, refs=refs)
    assert plan['time_shift'] == 3
    hage = [c for c in plan['changes'] if c['name'] == 'Michael Hage']
    assert len(hage) == 1 and hage[0]['action'] == 'update' and hage[0]['id'] == 50
    assert hage[0]['prospect']['identity']['birth_date'] == players.birth(w, 50)
    new = [c for c in plan['changes'] if c['action'] == 'add']
    assert all(c['prospect']['identity']['birth_date'][:4] <= '2006' for c in new if c['prospect']['identity'].get('birth_date'))
    # what the card did before: the plain preview misses him on the shifted roster
    assert not any(c['id'] == 50 for c in pu.preview(w, dataset=seed)['changes'] if c['name'] == 'Michael Hage')


def test_app_check_on_real_dates_is_the_plain_preview():
    seed = prospect_data.load_dataset()
    refs = REFS + ts.references(dataset=seed, anchors=False)
    w = roster(0)
    a, b = ts.app_prospects_preview(w, refs=refs), pu.preview(w, dataset=seed)
    assert 'time_shift' not in a
    assert a['counts'] == b['counts'] and [c['key'] for c in a['changes']] == [c['key'] for c in b['changes']]


def test_app_check_refuses_a_partly_shifted_roster():
    w = roster(0)
    for i in (1, 2):                         # two of five anchored players moved back 3 years by hand
        born = players.birth(w, i)
        w.add(i, w.first(i), w.last(i), ts.shift_date(born, -3), club=w.club(i), draft=110, drafted=True)
    with pytest.raises(EditError, match='partly time-shifted'):
        ts.app_prospects_preview(w, refs=REFS)
