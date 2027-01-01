"""Patch tab: the prospects card's third option, "Keep drafted players with their NHL club" (rights mode)."""
import pathlib

from test_patch_roster import app, settle, web  # noqa: F401  (fixtures)
from test_prospect_board_app import _plan

PATCH_JS = pathlib.Path(__file__).resolve().parents[1] / 'overtime_roster' / 'web' / 'js' / 'tabs' / 'patch.js'


def _watch(monkeypatch):
    from overtime_roster.app import prospectupdate_ctl
    seen = []

    def preview(world, **kw):
        seen.append(kw)
        return _plan(**({'rights': {'kept': 5}} if kw.get('rights') else {}))
    monkeypatch.setattr(prospectupdate_ctl.timeshift, 'app_prospects_preview', preview)
    return seen


def test_it_is_on_until_unticked_then_kept_passed_on_and_shown(app, monkeypatch):
    ctl, api, _fake = app
    seen = _watch(monkeypatch)
    view = lambda: ctl.host.sources['prospectupdate']()  # noqa: E731
    api.prospectupdate_toggle(True)
    assert view()['board'] == {'order': False, 'certainty': False, 'rights': True}
    api.prospectupdate_check()
    settle(ctl)
    assert seen == [{'csv_folder': None, 'rights': True}] and view()['meta']['rights'] == {'kept': 5}
    assert api.prospectupdate_board('rights', False) == {'ok': True}
    assert ctl.prefs['prospectupdate']['board_rights'] is False and view()['board']['rights'] is False
    assert view()['checked'] is False and view()['can']['apply'] is False       # the old Check does not count any more
    api.prospectupdate_check()
    settle(ctl)
    assert seen[-1] == {'csv_folder': None} and view()['meta']['rights'] is None
    api.prospectupdate_board('rights', True)
    api.prospectupdate_board('order', True)
    api.prospectupdate_check()
    settle(ctl)
    assert seen[-1] == {'csv_folder': None, 'board': {'certainty': 0}, 'rights': True}


def test_who_holds_whom_today_reaches_the_plan_and_offline_is_said(app, monkeypatch):
    from overtime_roster.app import prospectupdate_ctl
    ctl, api, _fake = app
    seen = _watch(monkeypatch)
    view = lambda: ctl.host.sources['prospectupdate']()  # noqa: E731
    api.prospectupdate_toggle(True)
    api.prospectupdate_check()                                                  # the app fixture has no NHL.com
    settle(ctl)
    assert 'live' not in seen[-1] and view()['checked'] and view()['meta']['live'] is False
    assert 'with the club that drafted them' in view()['meta']['warnings'][0]
    live = {'holders': [], 'prospects': [], 'picks': {}, 'saved': None, 'notes': ['1 page was missing.']}
    monkeypatch.setattr(prospectupdate_ctl.prospect_rights, 'gather', lambda year, **kw: live)
    api.prospectupdate_check()
    settle(ctl)
    assert seen[-1]['live'] is live and view()['meta']['live'] is True
    assert view()['meta']['warnings'] == ['1 page was missing.']


def test_players_kept_with_their_club_are_in_no_class_row():
    from nhl24_core import prospect_data
    from overtime_roster.app.prospectupdate_ctl import _class_counts
    data = prospect_data.load_dataset()['prospects']
    drafted = sum(p['status']['roster_status'] == 'drafted_amateur' for p in data)
    changes = [{'prospect_id': p['prospect_id'], 'action': 'add'} for p in data]
    total = lambda plan: sum(row['add'] for row in _class_counts(plan, ''))  # noqa: E731
    assert drafted and total({'changes': changes}) == len(changes)
    assert total({'changes': changes, 'rights': {'kept': drafted}}) == len(changes) - drafted


def test_it_waits_while_something_runs(app):
    ctl, api, _fake = app
    ctl.busy = 'Saving'
    try:
        assert 'Wait for this to finish first' in api.prospectupdate_board('rights', False)['error']
    finally:
        ctl.busy = None
    assert ctl.host.sources['prospectupdate']()['board']['rights'] is True


def test_the_card_says_what_it_does_in_plain_words():
    js = ''.join(p.read_text(encoding='utf-8') for p in sorted(PATCH_JS.parent.glob('patch*.js')))
    assert 'Keep drafted players with their NHL club' in js and "call('prospectupdate_board', 'rights', on)" in js
    assert 'instead of going back into the draft' in js and 'kept with their NHL club' in js


def test_the_prospects_check_can_be_cancelled(app, monkeypatch):
    import threading
    import time
    from nhl24_core.errors import Cancelled
    from overtime_roster.app import prospectupdate_ctl
    ctl, api, _fake = app
    api.prospectupdate_toggle(True)
    started = threading.Event()

    def slow(year, cancelled=None, **kw):
        started.set()
        while not (cancelled and cancelled()):
            time.sleep(0.01)
        raise Cancelled('Cancelled.')
    monkeypatch.setattr(prospectupdate_ctl.prospect_rights, 'gather', slow)
    api.prospectupdate_check()
    assert started.wait(2)
    view = ctl.host.sources['prospectupdate']()
    assert view['can']['cancel'] is True and view['running'] == 'check'
    api.prospectupdate_cancel()
    from test_patch_roster import settle
    settle(ctl)
    view = ctl.host.sources['prospectupdate']()
    assert ctl.status['text'] == 'Cancelled. Nothing was changed.'
    assert view['running'] == '' and view['can']['cancel'] is False
    assert "call('prospectupdate_cancel')" in ''.join(p.read_text(encoding='utf-8') for p in sorted(PATCH_JS.parent.glob('patch*.js')))
