"""The app on a real NHL 24 save, through the real nhl24_core: set OT24_TEST_SAVES to a folder that holds RosterCustom0 (a
copy: it is copied again before anything is done to it). Skipped without one: no save is in the repository."""
import os
import pathlib
import shutil
import time

import pytest

from overtime_roster.window import main as app_main

SAVES = os.environ.get('OT24_TEST_SAVES', '')
pytestmark = pytest.mark.skipif(not os.path.isfile(os.path.join(SAVES, 'RosterCustom0', 'DATA')),
                                reason='OT24_TEST_SAVES is not set')


def settle(ctl):
    end, calm = time.monotonic() + 60, 0
    while calm < 4 and time.monotonic() < end:
        time.sleep(.01)
        calm = 0 if ctl.busy else calm + 1
    assert not ctl.busy


def test_open_edit_undo_save_and_open_again(two_builds, monkeypatch):
    import nhl24_core as core
    from nhl24_core import slots
    monkeypatch.setattr(slots, 'game_running', lambda: False)
    savedata = two_builds[0] / 'user' / 'home' / '1000' / 'savedata' / 'CUSA37933'
    shutil.copytree(os.path.join(SAVES, 'RosterCustom0'), savedata / 'RosterCustom0')
    before = (savedata / 'RosterCustom0' / 'DATA').read_bytes()
    host, ctl, api = app_main.build(reopen=False)
    api.rosters_open('RosterCustom0')
    settle(ctl)
    rail = host.sources['rail']()
    assert len(rail['rows']) == 32 and rail['rows'][0]['code'] == 'ANA' and rail['rows'][1]['name'] == 'Boston Bruins'
    assert all(r['colours'][0].startswith('#') and r['code'].isalpha() for r in rail['rows'])
    for league in rail['leagues']:
        api.rail_league(league['value'])
        assert host.sources['rail']()['rows'], league
    api.rail_team(1)
    player = ctl.session.roster.team(1)['players'][0]
    number = next(n for n in range(1, 99) if n in ctl.session.roster.player(player['id'])['free_numbers'])

    def renumber():
        return ctl.edit(lambda r: r.edit_player(player['id'], {'number': number}), team=1)
    assert renumber()['changed'] and host.sources['save']()['edits_count'] == 1
    assert api.edits_undo() == {'ok': True} and not ctl.session.dirty
    renumber()
    assert (savedata / 'RosterCustom0' / 'DATA').read_bytes() == before         # nothing is written before Save
    api.save()
    settle(ctl)
    assert ctl.status['tone'] == 'good', ctl.status
    assert host.sources['save']()['edits_count'] == 0
    again = core.open_slot(str(savedata), 'RosterCustom0')
    assert any(p['number'] == number and p['last'] == player['last'] for p in again.team(1)['players'])
    backups = [p for p in pathlib.Path(os.environ['OT24_APP_DIR'], 'backups').rglob('DATA')]
    assert len(backups) == 1 and backups[0].read_bytes() == before

    api.save_mode('new')
    api.save_name('My season')
    api.save()
    settle(ctl)
    assert ctl.status['tone'] == 'good', (ctl.status, host.sources['question']())
    rows = host.sources['rosters']()['rows']
    assert [(r['id'], r['name'], r['open']) for r in rows] == [('RosterCustom0', 'Custom Roster 1', False),
                                                                ('RosterCustom1', 'My season', True)]
