"""0.1.31: who holds a prospect today (NHL.com), contracts for players without one, the draft class by birth date and the
draft-round bump. No page is read: the live data is made up."""
import datetime
import json

import pytest

from nhl24_core import contracts, players, prospect_board as pb, prospect_rights as pr, prospect_update as pu
from nhl24_core import sources, timeshift as ts
from nhl24_core.errors import Cancelled, SyncError
from nhl24_core.world import NUMBERS
from test_prospect_rights import META, _world


def _live(holders=(), prospects=(), picks=None):
    return {'holders': [list(h) for h in holders], 'prospects': list(prospects), 'picks': picks or {}, 'saved': None,
            'notes': []}


def _listed(n, first='New', last='Man', born='2007-05-05'):
    return {'nhl': n, 'first': first, 'last': last, 'birth': born, 'position': 'D', 'hand': 'R', 'height_cm': 185,
            'weight_kg': 85, 'country': 'CAN', 'birthplace': 'Guelph'}


def _pick(n, first='New', last='Man', club='UTA'):
    return {'first': first, 'last': last, 'club': club, 'round': (n - 1) // 32 + 1, 'pick': (n - 1) % 32 + 1, 'overall': n}


def _of(plan, name):
    return [e for e in plan['entries'] if e['prospect']['identity']['name'] == name]


# --- who holds him today -------------------------------------------------------------------------------------------------
def test_a_traded_prospect_is_with_the_club_that_holds_him():
    live = _live([('Michael Hage', 'DET', False), ('Will Zellers', 'BOS', False)])
    plan = pu.load_plan(rights=True, live=live)
    e = _of(plan, 'Michael Hage')[0]
    bio = pu._desired_bio(e['prospect'], e['result'], META)
    assert (bio['dbBW'], bio['vgWu'], bio['tTfW']) == (NUMBERS['DET'], NUMBERS['MTL'], 21)       # held, drafted by, pick
    e = _of(plan, 'Dean Letourneau')[0]                     # not on the list: the club that drafted him
    assert pu._desired_bio(e['prospect'], e['result'], META)['dbBW'] == NUMBERS['BOS']


def test_holders_by_name():
    h = pr.Holders([('Alexander Command', 'WPG', False), ('Sam Twin', 'BOS', False), ('Sam Twin', 'DET', False),
                    ('Matthew Vet', 'NYR', True), ('No Club', 'ZZZ', False)])
    assert h.club('Alex Command') == 'WPG'
    assert h.club('Sam Twin') == '' and h.club('No Club') == '' and h.club('Nobody Here') == ''
    assert len(h.played) == 1


def test_missing_players_are_added_only_when_they_are_sure():
    live = _live([('New Man', 'SEA', False), ('Old Hand', 'SEA', True), ('Two Drafts', 'SEA', False)],
                 [_listed(1), _listed(1), _listed(2, 'Old', 'Hand'), _listed(3, 'Two', 'Drafts'), _listed(4, 'Un', 'Picked')],
                 {2025: [_pick(40), _pick(41, 'Old', 'Hand'), _pick(42, 'Two', 'Drafts')], 2024: [_pick(9, 'Two', 'Drafts')]})
    out = pr.missing(live, pr.Holders(live['holders']), set())
    assert [p['prospect_id'] for p in out] == ['nhl-1']                     # once; no NHL player, no unsure one
    assert out[0]['status']['rights_team'] == 'SEA' and out[0]['identity']['position'] == 'RD'
    assert pr.missing(live, pr.Holders(live['holders']), {'newman'}) == []
    plan = pu.load_plan(rights=True, live=live)
    e = _of(plan, 'New Man')[0]
    bio = pu._desired_bio(e['prospect'], e['result'], META)
    assert (bio['dbBW'], bio['vgWu'], bio['ccjU'], bio['tTfW']) == (NUMBERS['SEA'], NUMBERS['UTA'], 2, 40)
    assert not _of(pu.load_plan(rights=True, live=live, clubs={'newman': 'game'}), 'New Man')


def test_a_player_the_search_leaves_out_is_with_the_club_that_lists_him():
    live = _live((), [{**_listed(1), 'club': 'SEA'}, _listed(2, 'No', 'Club')], {2026: [_pick(38), _pick(39, 'No', 'Club')]})
    assert [(p['identity']['name'], p['status']['rights_team']) for p in pr.missing(live, pr.Holders(()), set())] == [
        ('New Man', 'SEA')]


def test_a_younger_namesake_in_the_bundled_list_does_not_hide_a_pick():
    seed = pu.load_dataset_with_csv()['prospects']
    west = [p['identity']['birth_date'] for p in seed if p['identity']['name'] == 'Mason West']
    assert west == ['2011-10-22']                                           # Chicago's first-rounder of 2025 is another one
    live = _live([('Mason West', 'CHI', False)], [_listed(1, 'Mason', 'West', '2007-08-03')], {2025: [_pick(29, 'Mason', 'West', 'CHI')]})
    found = _of(pu.load_plan(rights=True, live=live), 'Mason West')
    assert sorted(e['prospect']['identity']['birth_date'] for e in found) == ['2007-08-03', *west]
    drafted = {'identity': {'name': 'A B', 'birth_date': '2009-01-01'}, 'status': {'roster_status': 'drafted_amateur'}}
    unknown = {'identity': {'name': 'C D'}, 'status': {}}
    assert pr.known_names([drafted, unknown], 2025) == {'ab', 'cd'}


def test_a_club_keeps_its_best_and_the_others_go_into_the_draft():
    n = pr.KEEP + 3
    names = [f'P{chr(97 + i)}' for i in range(n)]
    live = _live([(f'{x} Kraken', 'SEA', False) for x in names], [_listed(i + 1, x, 'Kraken') for i, x in enumerate(names)],
                 {2025: [_pick(1 + 20 * i, x, 'Kraken') for i, x in enumerate(names)]})
    rows = [e for e in pu.load_plan(rights=True, live=live)['entries'] if e['prospect']['identity']['name'].endswith(' Kraken')]
    seattle = [e for e in pu.load_plan(rights=True, live=live)['entries'] if pu._is_drafted(e['prospect'])
               and (e['prospect']['status'].get('rights_team') or e['prospect']['status']['draft']['team']) == 'SEA']
    kept = [e for e in seattle if pu._keeps_club(e['prospect'], True)]
    back = [e for e in seattle if not pu._keeps_club(e['prospect'], True)]
    assert len(rows) == n and len(kept) == pr.KEEP and back
    assert min(e['result']['projected_current_ovr'] for e in kept) >= max(
        e['result']['projected_current_ovr'] - e.get('draft_bump', 0) for e in back)
    bio = pu._desired_bio(back[0]['prospect'], back[0]['result'], META)
    assert (bio['YKzW'], bio['dbBW'], bio['vgWu']) == (124, 0, 0)
    assert pu._draft_text(_world(), back[0]['prospect'], bio, META) == (
        'draft class 2024 (his NHL club has no place for him)')


def test_pages_are_checked():
    good = [{'name': f'A B{i}', 'teamAbbrev': c, 'lastSeasonId': None} for c in sources.CLUBS for i in range(40)]
    assert len(pr.parse_holders(json.dumps(good))) == len(good)
    with pytest.raises(sources.FormatError):
        pr.parse_holders(json.dumps(good[:500]))
    with pytest.raises(sources.FormatError):
        pr.parse_picks(json.dumps({'picks': []}))


def _page(n, first, last, overall, league, club='BUF', born='2007-06-09'):
    return {'playerId': n, 'firstName': {'default': first}, 'lastName': {'default': last}, 'birthDate': born, 'position': 'D',
            'shootsCatches': 'R', 'heightInCentimeters': 198, 'weightInKilograms': 99, 'birthCountry': 'CZE',
            'birthCity': {'default': 'Brno'}, 'currentTeamAbbrev': club,
            'draftDetails': {'year': 2025, 'overallPick': overall}, 'seasonTotals': [{'leagueAbbrev': 'WHL'}, {'leagueAbbrev': league}]}


def test_early_picks_on_no_club_list_are_read_from_their_own_page(monkeypatch):
    people = [('Early', 'Pick', 9, 'AHL'), ('Is', 'There', 1, 'NHL'), ('Other', 'Draft', 40, 'WHL'), ('Late', 'Pick', 70, 'WHL')]
    search = [{'name': f'A B{i}', 'teamAbbrev': c, 'lastSeasonId': None, 'playerId': str(9000 + 40 * k + i)}
              for k, c in enumerate(sources.CLUBS) for i in range(40)]
    search += [{'name': f'{f} {l}', 'teamAbbrev': 'BUF', 'lastSeasonId': '20262027', 'playerId': str(100 + i)}
               for i, (f, l, _o, _g) in enumerate(people)]
    draft = [{'firstName': {'default': f}, 'lastName': {'default': l}, 'teamAbbrev': 'BUF', 'round': (o - 1) // 32 + 1,
              'pickInRound': (o - 1) % 32 + 1, 'overallPick': o} for f, l, o, _g in people]
    asked = []

    def get(url):
        asked.append(url)
        if url == pr.SEARCH:
            return json.dumps(search).encode()
        if '/draft/picks/' in url:
            return json.dumps({'picks': draft if '/2025/' in url else [{**draft[0], 'firstName': {'default': 'Some'}}]}).encode()
        if '/player/' in url:
            i = int(url.split('/')[-2]) - 100
            f, l, o, league = people[i]
            return json.dumps(_page(100 + i, f, l, o + (f == 'Other'), league)).encode()      # another pick: not he
        return b'{}'
    monkeypatch.setattr(sources, '_get', get)
    live = pr.gather(2027)
    assert sorted(u.split('/')[-2] for u in asked if '/player/' in u) == ['100', '101', '102']        # two rounds only
    assert [p['last'] for p in live['prospects']] == ['Pick', 'There'] and not live['notes']
    out = pr.missing(live, pr.Holders(live['holders']), set())              # an NHL player is the roster update's
    assert [(p['identity']['name'], p['identity']['birth_date'], p['status']['rights_team']) for p in out] == [
        ('Early Pick', '2007-06-09', 'BUF')]
    asked.clear()
    assert pr.gather(2027, refresh=False) == live and not asked             # the saved pages do without a connection


def test_the_player_search_is_kept_apart_from_an_older_versions(monkeypatch):
    old = [[f'A B{i}', c, False] for c in sources.CLUBS for i in range(40)]
    sources.Web()._keep(pr.SEARCH, 0, old)                                  # as 0.1.31 saved it
    monkeypatch.setattr(sources, '_get', lambda url: (_ for _ in ()).throw(OSError('down')))
    live = pr.gather(2027)
    assert live['holders'] == old and live['saved']                         # without a connection it still does
    page = [{'name': n, 'teamAbbrev': c, 'playerId': '1'} for n, c, _p in old]
    monkeypatch.setattr(sources, '_get', lambda url: json.dumps(page).encode() if url == pr.SEARCH else b'{}')
    assert len(pr.gather(2027)['holders'][0]) == 4
    assert sources.Web(False).read(pr.SEARCH, pr.parse_holders) == old      # and 0.1.31 can read its own


def test_a_player_search_saved_by_an_older_version_still_reads():
    assert pr._unlisted([['Early Pick', 'BUF', True]], [], {2025: [_pick(9, 'Early', 'Pick')]}) == {}
    assert pr._unlisted([['Early Pick', 'BUF', True, '100']], [], {2025: [_pick(9, 'Early', 'Pick')]}) == {'100': [2025, 9]}
    assert pr.Holders([['Early Pick', 'BUF', True, '100']]).club('Early Pick') == 'BUF'
    assert pr.parse_player(json.dumps({'playerId': 1})) is None


def test_without_nhl_com_it_is_a_plain_error(monkeypatch):
    monkeypatch.setattr(sources.Web, 'read', lambda self, *a, **k: (_ for _ in ()).throw(OSError('down')))
    with pytest.raises(SyncError, match='who holds which player'):
        pr.gather(2027)


# --- the draft class and the bump ------------------------------------------------------------------------------------------
@pytest.mark.parametrize('born, year, out', [
    ('2003-04-14', 2024, '2006-04-14'), ('2006-04-14', 2024, '2006-04-14'), ('2003-09-15', 2024, '2006-09-15'),
    ('2003-09-16', 2024, '2005-09-16'), ('2004-02-29', 2024, '2006-02-28'), ('2008-01-01', 2024, '2008-01-01')])
def test_the_birth_date_gives_the_class(born, year, out):
    assert pu._class_date(born, year) == out


def test_the_round_he_went_in_counts_only_in_the_draft():
    with pytest.MonkeyPatch.context() as m:
        m.setattr(pu, 'DRAFT_BUMP', {})
        plain = {e['prospect']['prospect_id']: e for e in pu.load_plan()['entries']}
    bumped = 0
    for e in pu.load_plan()['entries']:
        was, now = (pb.key_of(x['result']) for x in (plain[e['prospect']['prospect_id']], e))
        d = e['prospect']['status'].get('draft') or {}
        up = pu.DRAFT_BUMP.get(d.get('round'), 0) if pu._is_drafted(e['prospect']) else 0
        assert now[0] == was[0] and was[2] <= now[2] <= was[2] + up
        assert was[1] - now[1] in ((0, 1) if up and d['round'] == 1 else (0,))
        assert pb.pm.overall_of(e['result']['group'], e['result']['groups']) == now[2]      # the attributes give it too
        bumped += now[2] > was[2]
    assert bumped > 20


def test_a_player_made_younger_is_not_shifted_again(monkeypatch):
    w = _world(3)
    w.add(50, 'Michael', 'Hage', '2006-04-14', club=120, draft=124)         # his real date again, on a shifted roster
    monkeypatch.setattr(ts, '_update_made', lambda world, i: i == 50)
    refs = ts.references()
    assert not [c for c in ts.plan(w, 3, refs=refs)['changes'] if c['id'] == 50]
    ts.run_on_real_calendar(w, lambda world: None, refs=refs)
    assert players.birth(w, 50) == '2006-04-14'
    ts.run_on_real_calendar(w, lambda world: world.set_bio(50, 'dXSB', 3), refs=refs)       # he signs: his real age
    assert players.birth(w, 50) == '2003-04-14'


# --- contracts -------------------------------------------------------------------------------------------------------------
DAY = datetime.date(2026, 12, 26)


@pytest.mark.parametrize('born, seasons, entry', [
    ('2007-12-20', 3, 1), ('2006-11-03', 2, 1), ('2006-06-13', 1, 1), ('2002-01-01', 1, 1), ('2001-09-15', 2, 0),
    ('1990-01-01', 2, 0)])
def test_the_length_follows_the_age(born, seasons, entry):
    values, text = contracts.estimate(born, DAY)
    assert (values['IhDG'], values['LoVD'], values['kKhd'] * contracts.STEP) == (seasons, entry, 900_000)
    assert text.startswith('Entry-level' if entry else 'Contract:') and text.endswith('(estimated)')


def test_only_who_has_none_and_an_nhl_club_gets_one():
    w = _world()
    for tag in (*contracts.FIELDS, 'dbBW'):
        w.fields['ubPc'].setdefault(tag, (tag, 0, 0, 16))
    old, young = '1994-01-01', f'{contracts.season_start().year - 20}-01-01'
    for i, born, club, held in ((60, old, 3, 0), (61, old, 40, 3), (62, young, 40, 3), (63, young, 40, 0),
                                (64, young, 120, 3), (65, young, 0, 0), (66, young, 34, 0)):
        w.add(i, 'A', f'B{i}', born, club=club)
        w.set_bio(i, 'dbBW', held)
    assert [i for i in range(60, 67) if contracts.needs(w, i)] == [60, 62]
    contracts.write(w, 60, contracts.estimate(old)[0])
    assert not contracts.needs(w, 60) and w.bio(60, 'kKhd') == 180
    assert w.bio(60, 'GKKz') == 94 + 27


def test_bad_numbers_from_nhl_com_are_a_plain_format_error(monkeypatch):
    bad = json.dumps({'picks': [{'firstName': {'default': 'A'}, 'lastName': {'default': 'B'},
                                 'teamAbbrev': 'BOS', 'round': 'x', 'pickInRound': 1, 'overallPick': 1}]}).encode()
    monkeypatch.setattr(sources, '_get', lambda url: bad)
    with pytest.raises(sources.FormatError):
        sources.Web(True).read(pr.PICKS.format(year=2025), pr.parse_picks)


def test_gather_stops_when_cancelled(monkeypatch):
    seen = []

    def get(url, cancelled=None):
        seen.append(url)
        return b'[]'
    monkeypatch.setattr(sources, '_get', get)
    with pytest.raises(Cancelled):
        pr.gather(2027, cancelled=lambda: len(seen) >= 1)
    assert len(seen) == 1
