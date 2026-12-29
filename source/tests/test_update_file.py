"""Patch update files (.otroster): save the pages a check used, open them on another app folder without internet,
validate a stranger's file, and use the file's date for ages and today."""
import datetime
import json
import os
import pathlib
import types
import zipfile

import pytest

import nhl24_core as core
from nhl24_core import contracts, players, prospect_rights, sources, update
from overtime_roster.app import rosterupdate_ctl, update_file
from overtime_roster.window import main as app_main

URL_ANA = f'{sources.NHL}/roster/ANA/current'
URL_STATS = f'{sources.NHL}/club-stats/ANA/now'


def rec(url, tag, body, at=1798400000.0):
    return {'version': sources.CACHE_VERSION, 'url': url, 'tag': tag, 'at': at, 'check': sources._check(body), 'body': body}


def roster_body(offset=0):
    positions = ['G', 'G'] + ['D'] * 7 + ['C', 'L', 'R'] * 5
    out = []
    for i, pos in enumerate(positions):
        out.append({'nhl': 5000 + offset + i, 'first': f'First{offset}{i}', 'last': f'Last{offset}{i}',
                    'birth': f'199{(i % 9) + 1}-01-{i % 28 + 1:02d}', 'number': i + 1, 'position': pos,
                    'hand': 'L', 'height': 72, 'weight': 190, 'country': 'CAN', 'birthplace': 'Town'})
    return out


def lines_body():
    return {'updated': '2026-12-27', 'source': 'Daily Faceoff',
            'players': [{'name': f'Player {i}', 'spot': 'lw', 'unit': 'f', 'hurt': ''} for i in range(16)]}


def holders_body():
    clubs = list(sources.CLUBS)
    return [[f'Player {i}', clubs[i % len(clubs)], False, str(i)] for i in range(1050)]


def zip_with(path, files):
    with zipfile.ZipFile(path, 'w') as z:
        for name, data in files.items():
            z.writestr(name, data)


def test_a_real_gather_round_trips_through_a_file_in_another_app_folder_without_network(tmp_path, monkeypatch):
    bodies = {}
    for i, club in enumerate(sources.CLUBS):
        body = roster_body(i * 100)
        payload = {'forwards': [], 'defensemen': [], 'goalies': []}
        for p in body:
            group = 'goalies' if p['position'] == 'G' else 'defensemen' if p['position'] == 'D' else 'forwards'
            payload[group].append({'id': p['nhl'], 'firstName': {'default': p['first']}, 'lastName': {'default': p['last']},
                                   'birthDate': p['birth'], 'sweaterNumber': p['number'], 'positionCode': p['position'],
                                   'shootsCatches': p['hand'], 'heightInInches': p['height'], 'weightInPounds': p['weight'],
                                   'birthCountry': p['country'], 'birthCity': {'default': p['birthplace']}})
        bodies[f'{sources.NHL}/roster/{club}/current'] = json.dumps(payload).encode()

    def fake_get(url):
        if url in bodies:
            return bodies[url]
        raise AssertionError(f'a test asked for {url}')

    monkeypatch.setattr(sources, '_get', fake_get)
    cache_a = tmp_path / 'cache-a'
    monkeypatch.setenv('OT24_APP_DIR', str(tmp_path / 'app-a'))
    from nhl24_core import slots
    monkeypatch.setattr(slots, '_cache_dir', None) if hasattr(slots, '_cache_dir') else None
    sources.use_cache_dir(str(cache_a))
    pages = {}
    first = sources.gather({'nhl'}, list(sources.CLUBS), refresh=True, used=pages)
    assert len(pages) == 32 and len(first['nhl']) == 32
    folder = tmp_path / 'out'
    folder.mkdir()
    path = update_file.save(str(folder), pages, '2026-12-27')
    assert path.endswith('Overtime roster 2026-12-27.otroster')
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        assert names[0] == 'about.json' and all(update_file.PLAIN_NAME.fullmatch(n) for n in names)
        about = json.loads(z.read('about.json'))
        assert about['format'] == 1 and about['date'] == '2026-12-27' and about['parts'] == ['nhl']
        assert len([n for n in names if n != 'about.json']) == 32

    # another app folder, network blocked; the normal cache is not touched
    monkeypatch.setenv('OT24_APP_DIR', str(tmp_path / 'app-b'))
    cache_b = tmp_path / 'cache-b'
    sources.use_cache_dir(str(cache_b))

    def no_web(url):
        raise AssertionError(f'network asked for {url}')
    monkeypatch.setattr(sources, '_get', no_web)
    info = update_file.open_file(path)
    assert info['about']['date'] == '2026-12-27' and info['parts'] == ['nhl']
    assert pathlib.Path(info['folder']).is_relative_to(tmp_path / 'app-b' / 'rosterupdate' / 'files')
    pages2 = {}
    second = sources.gather({'nhl'}, list(sources.CLUBS), refresh=False, cache=info['folder'], used=pages2)
    assert second['nhl'] == first['nhl']
    assert second['sources'][0]['as_of'] == first['sources'][0]['as_of']
    assert len(pages2) == 32 and not cache_b.exists()
    sources.use_cache_dir(None)


def test_save_keeps_parts_and_prospects_rights_and_date_text(tmp_path):
    folder = tmp_path / 'out'
    folder.mkdir()
    recs = {('u1', ''): rec(URL_ANA, '', roster_body()),
            ('u2', 'ids'): rec(f'{sources.NHL}/player/1/landing', '', {'nhl': 1, 'first': 'A', 'last': 'B',
                'birth': '2007-01-01', 'position': 'C', 'hand': 'L', 'height_cm': 180, 'weight_kg': 80,
                'country': 'CAN', 'birthplace': 'Town', 'club': 'TOR', 'drafted': [2025, 1], 'in_nhl': False})}
    # use allowed prospect player URL, not a made-up one
    recs = {('roster', ''): rec(URL_ANA, '', roster_body()),
            ('player', 'ids'): rec(f'{sources.NHL}/player/1/landing', '', recs[('u2', 'ids')]['body'])}
    path = update_file.save(str(folder), list(recs.values()), '2026-12-27')
    with zipfile.ZipFile(path) as z:
        about = json.loads(z.read('about.json'))
        assert about['parts'] == ['nhl', 'prospects'] and about['pages'] == 2
    assert update_file.date_text('2026-12-27') == '27 December 2026'
    info = update_file.open_file(path)
    assert info['parts'] == ['nhl', 'prospects']


def test_a_damaged_huge_renamed_or_newer_file_is_refused_and_nothing_changes(tmp_path, monkeypatch):
    folder = tmp_path / 'out'
    folder.mkdir()
    good = update_file.save(str(folder), [rec(URL_ANA, '', roster_body())], '2026-12-27')
    app_dir = tmp_path / 'app'
    monkeypatch.setenv('OT24_APP_DIR', str(app_dir))
    files_root = app_dir / 'rosterupdate' / 'files'
    before = sorted(files_root.iterdir()) if files_root.exists() else []

    damaged = tmp_path / 'bad.otroster'
    damaged.write_bytes(b'not a zip')
    other = tmp_path / 'renamed.zip'
    other.write_bytes(pathlib.Path(good).read_bytes())
    huge_path = tmp_path / 'huge.otroster'
    zip_with(huge_path, {'about.json': json.dumps({'format': 1, 'app': '0.1.40', 'date': '2026-12-27', 'parts': ['nhl'], 'pages': 1}),
                         'page-000001.json': 'x' * (update_file.MAX_PAGE + 1)})
    newer = tmp_path / 'newer.otroster'
    zip_with(newer, {'about.json': json.dumps({'format': 2, 'app': '0.1.40', 'date': '2026-12-27', 'parts': ['nhl'], 'pages': 1}),
                     'page-000001.json': '{}'})
    unsafe = tmp_path / 'unsafe.otroster'
    zip_with(unsafe, {'about.json': json.dumps({'format': 1, 'app': '0.1.40', 'date': '2026-12-27', 'parts': ['nhl'], 'pages': 1}),
                      '../evil.json': '{}'})
    bad_url = tmp_path / 'url.otroster'
    zip_with(bad_url, {'about.json': json.dumps({'format': 1, 'app': '0.1.40', 'date': '2026-12-27', 'parts': ['nhl'], 'pages': 1}),
                       'page-000001.json': json.dumps(rec('https://example.com/evil', '', roster_body()))})
    bad_check = tmp_path / 'check.otroster'
    r = rec(URL_ANA, '', roster_body())
    r['check'] = '0' * 40
    zip_with(bad_check, {'about.json': json.dumps({'format': 1, 'app': '0.1.40', 'date': '2026-12-27', 'parts': ['nhl'], 'pages': 1}),
                         'page-000001.json': json.dumps(r)})
    bad_body = tmp_path / 'body.otroster'
    zip_with(bad_body, {'about.json': json.dumps({'format': 1, 'app': '0.1.40', 'date': '2026-12-27', 'parts': ['nhl'], 'pages': 1}),
                        'page-000001.json': json.dumps(rec(URL_ANA, '', [{'nhl': 1}]))})
    for bad in (damaged, other, huge_path, newer, unsafe, bad_url, bad_check, bad_body):
        with pytest.raises(update_file.UpdateFileError):
            update_file.open_file(str(bad))
        assert sorted(files_root.iterdir()) if files_root.exists() else [] == before


def test_corrupt_compressed_page_data_is_a_plain_refusal(tmp_path):
    folder = tmp_path / 'out'
    folder.mkdir()
    path = pathlib.Path(update_file.save(str(folder), [rec(URL_ANA, '', roster_body())], '2026-12-27'))
    raw = bytearray(path.read_bytes())
    # find the local header of page-000001.json and flip a byte inside its deflated data
    name = b'page-000001.json'
    at = raw.index(name)
    start = at + len(name)
    # local header: 30 bytes + name length + extra length; the name follows offset 30 of the local header
    header = raw.rfind(b'PK\x03\x04', 0, at)
    extra_len = int.from_bytes(raw[header + 28:header + 30], 'little')
    data = header + 30 + len(name) + extra_len
    assert raw[header + 8:header + 10] == b'\x08\x00'      # deflated
    raw[data + 2] ^= 0xFF
    path.write_bytes(bytes(raw))
    with pytest.raises(update_file.UpdateFileError):
        update_file.open_file(str(path))


def test_older_file_date_is_used_for_ages_and_today(tmp_path, monkeypatch):
    # contracts and ratings count ages from the passed day, not the PC's clock
    d_old, d_new = datetime.date(2026, 12, 27), datetime.date(2030, 12, 27)
    assert players.age('2008-01-01', d_old) == 18 and players.age('2008-01-01', d_new) == 22
    a, _ = contracts.estimate('2008-01-01', today=d_old)
    b, _ = contracts.estimate('2008-01-01', today=d_new)
    assert a['IhDG'] > b['IhDG']
    # the Run uses the day it is given for contracts and the Ratings Model
    seen = []

    class FakeRun:
        def __init__(self, w, d, options, clubs, hand, skip=(), take=(), bases=None, today=None):
            seen.append(today)
            self.changes, self.conflicts, self.notes, self.failed, self.ratings, self.rating_counts = [], [], [], [], [], {}
            self.new = set()

        def run(self):
            return self

        def sorted_changes(self):
            return []

        def teams(self):
            return []
    import nhl24_core.roster as rmod
    monkeypatch.setattr(rmod.update, 'Run', FakeRun)
    monkeypatch.setattr(rmod, 'World', lambda db: types.SimpleNamespace())
    monkeypatch.setattr(rmod.sources, 'gather', lambda *a, **k: {'nhl': {c: roster_body(i * 100) for i, c in enumerate(rmod.sources.CLUBS)},
                                                                 'sources': []})
    r = rmod.Roster.__new__(rmod.Roster)
    r._db, r._steps, r._undone, r._next = bytearray(b'RAWDB'), [], [], 1
    r._hand_now = lambda: {'club': set(), 'number': set(), 'letter': set(), 'lines': set()}
    r._bases = None
    on = {k: False for k in update.DEFAULTS}
    on['moves'] = True
    r.preview_update(on, refresh=True, today=d_old)
    assert seen[-1] == d_old


from test_patch_roster import Roster, app, settle, web  # noqa: E402,F401  (fixtures: the Patch tab with a fake roster)


def test_patch_saves_and_uses_a_file_and_check_today_goes_live(tmp_path, app, web, monkeypatch):
    ctl, api, _fake = app
    ru = ctl.parts['rosterupdate']
    rec1 = rec(URL_ANA, '', roster_body())
    ru.pages = {(URL_ANA, ''): rec1}
    ru.checked_date = '2026-12-27'
    out = tmp_path / 'out'
    out.mkdir()
    assert api.rosterupdate_save_file(str(out)) == {'ok': True}
    settle(ctl)
    made = list(out.glob('Overtime roster 2026-12-27.otroster'))
    assert len(made) == 1

    calls = []
    original = Roster.preview_update

    def spy(self, options=None, refresh=True, teams=None, progress=None, bases=None, cache=None, today=None, used=None):
        calls.append({'refresh': refresh, 'cache': cache, 'today': today})
        if used is not None and cache:
            used[(URL_ANA, '')] = rec1
        return original(self, options=options, refresh=refresh, teams=teams, progress=progress, bases=bases,
                        cache=cache, today=today, used=used)
    monkeypatch.setattr(Roster, 'preview_update', spy)

    assert api.rosterupdate_use_file(str(made[0])) == {'ok': True}
    settle(ctl)
    assert calls and not calls[-1]['refresh'] and calls[-1]['cache'] == ru.file['folder']
    assert calls[-1]['today'] == datetime.date(2026, 12, 27)
    s = ru.view()
    assert s['file']['when'] == '27 December 2026' and s['file']['missing']
    assert any('The file has no' in line for line in ru._plan_view()['notes'])
    folder = ru.file['folder']

    calls.clear()
    before = web.downloads
    assert api.rosterupdate_check() == {'ok': True}
    settle(ctl)
    assert web.downloads == before + 1 and any(c['refresh'] and c['cache'] is None for c in calls)
    assert all(c['today'] is None for c in calls) and ru.file is None and ru.view()['file'] is None
    assert not pathlib.Path(folder).exists()


def _all_kind_records():
    ahl = sources.AHL
    mp = 'https://moneypuck.com/moneypuck/playerData/seasonSummary/2026/regular'
    skater_row = {'player_id': 1, 'name': 'A B', 'position': 'F', 'team_code': 'TOR', 'games_played': 10, 'goals': 1,
                  'assists': 2, 'points': 3, 'shots': 4, 'plus_minus': 0, 'penalty_minutes': 0, 'power_play_goals': 0,
                  'short_handed_goals': 0}
    goalie_row = {'player_id': 1, 'name': 'A B', 'position': 'G', 'team_code': 'TOR', 'minutes_played': 60.0,
                  'games_played': 1, 'saves': 20, 'shots_against': 22, 'save_percentage': 0.91, 'goals_against': 2,
                  'goals_against_average': 2.0, 'wins': 1, 'losses': 0, 'ot_losses': 0, 'shutouts': 0}
    mp_sk = {'playerId': 1, 'season': 20262027, 'name': 'A B', 'team': 'TOR', 'position': 'C'}
    mp_g = {'playerId': 2, 'season': 20262027, 'name': 'A B', 'team': 'TOR'}
    for k in sources._MP_SKATERS:
        mp_sk.setdefault(k, 0 if k != 'season' else 20262027)
    for k in sources._MP_GOALIES:
        mp_g.setdefault(k, 0 if k != 'season' else 20262027)
    prospect = {'nhl': 1, 'first': 'A', 'last': 'B', 'birth': '2007-01-01', 'position': 'C', 'hand': 'L',
                'height_cm': 180, 'weight_kg': 80, 'country': 'CAN', 'birthplace': 'Town'}
    return [
        rec(URL_ANA, '', roster_body()),
        rec(URL_STATS, '', {'season': 20262027, 'skaters': {'1': {'gamesPlayed': 10}}, 'goalies': {}}),
        rec(f'{sources.NHL}/club-stats/ANA/20252026/2', '', {'season': 20252026, 'skaters': {}, 'goalies': {}}),
        rec(f'{sources.NHL}/edge/skater-comparison/123/20262027/2', '', {'speed': 30.0, 'bursts': 1, 'shot': 90.0,
                                                                        'avgshot': 80.0, 'dzone': 0.5}),
        rec(f'{sources.NHL}/club-schedule-season/ANA/now', '', [20252026, 2025020001]),
        rec('https://www.nhl.com/scores/htmlreports/20252026/RO020001.HTM', '', [[1, 'SMITH', 'C']]),
        rec(f'https://www.dailyfaceoff.com/teams/{sources.SLUGS["ANA"]}/line-combinations', '', lines_body()),
        rec(ahl + '&view=bootstrap', 'ahl_clubs', {'season': '1', 'clubs': [[str(i), f'Club {i}'] for i in range(20)]}),
        rec(ahl + '&view=bootstrap', 'ahl_stats', {'current_season': '1', 'seasons': [1],
                                                   'teams': [{'id': '1', 'name': 'A', 'code': 'A'},
                                                             {'id': '2', 'name': 'B', 'code': 'B'}]}),
        rec(ahl + '&view=roster&season_id=1&team_id=2', '', [
            {'first': 'A', 'last': f'B{i}', 'birth': '2000-01-01', 'number': i + 1, 'position': 'F', 'hand': 'L',
             'height': 72, 'weight': 190, 'country': '', 'birthplace': ''} for i in range(10)]),
        rec(ahl + '&view=players&season=1&season_id=1&limit=5000&position=skaters', '',
            {'season': 1, 'players': {str(i + 1): dict(skater_row, player_id=i + 1) for i in range(50)}}),
        rec(ahl + '&view=players&season=1&season_id=1&limit=5000&position=goalies&qualified=all', '',
            {'season': 1, 'players': {str(i + 1): dict(goalie_row, player_id=i + 1) for i in range(10)}}),
        rec(f'{mp}/skaters.csv', '', {'season': 20262027, 'players': {str(i + 1): dict(mp_sk, playerId=i + 1) for i in range(50)}}),
        rec(f'{mp}/goalies.csv', '', {'season': 20262027, 'players': {str(i + 1): dict(mp_g, playerId=i + 1) for i in range(10)}}),
        rec(prospect_rights.SEARCH, 'ids', holders_body()),
        rec(prospect_rights.CLUB.format(club='ANA'), '', [dict(prospect)]),
        rec(sources.NHL + '/draft/picks/2025/all', '', [{'first': 'A', 'last': 'B', 'club': 'ANA', 'round': 1, 'pick': 1,
                                                         'overall': 1}]),
        rec(sources.NHL + '/player/123/landing', '', {**prospect, 'club': 'TOR', 'drafted': [2025, 1], 'in_nhl': False}),
    ]


def test_every_page_the_app_asks_for_has_a_validator_and_opens(tmp_path):
    from nhl24_core import prospect_rights
    records = _all_kind_records()
    for r in records:
        update_file._check_record(r)
    folder = tmp_path / 'out'
    folder.mkdir()
    path = update_file.save(str(folder), records, '2026-12-27')
    info = update_file.open_file(path)
    assert set(info['parts']) == {'nhl', 'stats', 'seasons', 'edge', 'letters', 'lines', 'ahl', 'ahl_stats',
                                  'moneypuck', 'prospects'}


def test_two_rosters_updated_from_one_file_match(tmp_path, app, web, monkeypatch):
    ctl, api, fake = app
    ru = ctl.parts['rosterupdate']
    rec1 = rec(URL_ANA, '', roster_body())
    ru.pages = {(URL_ANA, ''): rec1}
    ru.checked_date = '2026-12-27'
    out = tmp_path / 'out'
    out.mkdir()
    api.rosterupdate_save_file(str(out))
    settle(ctl)
    path = next(out.glob('*.otroster'))
    fake.disk['RosterCustom1'] = 1
    plans, values = [], []
    for slot in ('RosterCustom0', 'RosterCustom1'):
        api.rosters_open(slot)
        settle(ctl)
        api.rosterupdate_use_file(str(path))
        settle(ctl)
        p = ru.view()['plan']
        plans.append([(c['code'], c['text']) for c in p['clubs']] if p else None)
        assert ru.view()['chosen'] == 9
        api.rosterupdate_apply()
        settle(ctl)
        values.append(ctl.session.roster.value)
        api.save()
        settle(ctl)
    assert plans[0] == plans[1] and values == [10, 10]
    assert fake.disk['RosterCustom0'] == fake.disk['RosterCustom1']


def test_prospects_check_uses_the_file_part_or_says_it_is_missing(tmp_path, app, web, monkeypatch):
    from overtime_roster.app import prospectupdate_ctl
    ctl, api, fake = app
    ru, pp = ctl.parts['rosterupdate'], ctl.parts['prospectupdate']
    api.prospectupdate_toggle(True)
    monkeypatch.setattr(prospectupdate_ctl.timeshift, 'app_prospects_preview', lambda world, **kw: {
        'counts': {'add': 0, 'update': 0, 'same': 1, 'skip': 0}, 'changes': [], 'skipped': []})
    out = tmp_path / 'out'
    out.mkdir()
    ru.pages = {(URL_ANA, ''): rec(URL_ANA, '', roster_body())}
    ru.checked_date = '2026-12-27'
    api.rosterupdate_save_file(str(out))
    settle(ctl)
    path = next(out.glob('*.otroster'))
    api.rosterupdate_use_file(str(path))
    settle(ctl)
    assert ru.file and 'prospects' not in ru.file['parts']
    api.prospectupdate_check()
    settle(ctl)
    warnings = pp.view()['meta']['warnings']
    assert any("no prospects' rights part" in w for w in warnings)
    # a file that has the prospects part is read from its own folder with refresh=False
    seen = []

    def gather(year, refresh=True, cache=None, used=None, **kw):
        seen.append((refresh, cache))
        if used is not None:
            used[(prospect_rights.SEARCH, 'ids')] = rec(prospect_rights.SEARCH, 'ids', holders_body())
        return {'holders': holders_body(), 'prospects': [], 'picks': {}, 'saved': False, 'notes': []}
    monkeypatch.setattr(prospect_rights, 'gather', gather)
    p2 = out / 'withprospects.otroster'
    withprospects = update_file.save(str(out), [rec(URL_ANA, '', roster_body()),
                                                rec(prospect_rights.SEARCH, 'ids', holders_body())], '2026-12-28')
    api.rosterupdate_use_file(withprospects)
    settle(ctl)
    api.prospectupdate_check()
    settle(ctl)
    assert seen and seen[-1] == (False, ru.file['folder'])
    assert pp.view()['file']['when'] == '28 December 2026'


def test_a_failed_live_download_keeps_the_opened_update_file_and_its_folder(tmp_path, app, web, monkeypatch):
    ctl, api, _fake = app
    ru = ctl.parts['rosterupdate']
    ru.pages = {(URL_ANA, ''): rec(URL_ANA, '', roster_body())}
    ru.checked_date = '2026-12-27'
    out = tmp_path / 'out'
    out.mkdir()
    api.rosterupdate_save_file(str(out))
    settle(ctl)
    path = next(out.glob('*.otroster'))
    api.rosterupdate_use_file(str(path))
    settle(ctl)
    folder = ru.file['folder']
    real = Roster.preview_update
    monkeypatch.setattr(Roster, 'preview_update', lambda *a, **k: (_ for _ in ()).throw(core.SyncError('offline')))
    api.rosterupdate_check()
    settle(ctl)
    assert ru.file and ru.file['folder'] == folder and pathlib.Path(folder).is_dir()
    api.rosterupdate_run()
    settle(ctl)
    assert ru.file and ru.file['folder'] == folder and pathlib.Path(folder).is_dir()
    monkeypatch.setattr(Roster, 'preview_update', real)
    api.rosterupdate_check()
    settle(ctl)
    assert ru.file is None and not pathlib.Path(folder).exists()


def test_a_live_check_from_saved_pages_keeps_the_opened_update_file(tmp_path, app, monkeypatch):
    ctl, api, _fake = app
    ru = ctl.parts['rosterupdate']
    ru.pages = {(URL_ANA, ''): rec(URL_ANA, '', roster_body())}
    ru.checked_date = '2026-12-27'
    out = tmp_path / 'out'
    out.mkdir()
    api.rosterupdate_save_file(str(out))
    settle(ctl)
    path = next(out.glob('*.otroster'))
    api.rosterupdate_use_file(str(path))
    settle(ctl)
    folder = ru.file['folder']
    saved = {'sources': [{'key': 'nhl', 'name': 'NHL.com rosters', 'as_of': '2026-12-27', 'saved': True,
                          'problem': 'NHL.com did not answer.'}]}
    monkeypatch.setattr(Roster, 'preview_update', lambda *a, **k: saved)
    api.rosterupdate_check()
    settle(ctl)
    assert ru.file and ru.file['folder'] == folder and pathlib.Path(folder).is_dir()
    assert ru.problem == ('NHL.com could not be reached. The opened update file was kept. Check the internet connection, '
                          'then try again.')
    api.rosterupdate_run()
    settle(ctl)
    assert ru.file and ru.file['folder'] == folder and pathlib.Path(folder).is_dir()
    assert ru.problem == ('NHL.com could not be reached. The opened update file was kept. Check the internet connection, '
                          'then try again.')
