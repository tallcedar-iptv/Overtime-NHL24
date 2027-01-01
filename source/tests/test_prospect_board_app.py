"""Patch tab: the prospects card's draft-board options (order by public rankings, surer first-rounders)."""
import pathlib

from test_patch_roster import app, settle, web  # noqa: F401  (fixtures)

PATCH_JS = pathlib.Path(__file__).resolve().parents[1] / 'overtime_roster' / 'web' / 'js' / 'tabs' / 'patch.js'


def _plan(**extra):
    return {'dataset_id': 'x', 'as_of': '2026-12-23', 'target_year': 2027,
            'counts': {'add': 1, 'update': 0, 'same': 0, 'skip': 0},
            'changes': [{'key': 'prospect:a', 'action': 'add', 'name': 'A Prospect', 'position': 'C', 'team': 'Erie',
                         'text': 'New: F overall 70'}], 'skipped': [], **extra}


def test_the_order_options_are_off_by_default_and_do_not_reach_the_preview(app, monkeypatch):
    from overtime_roster.app import prospectupdate_ctl
    ctl, api, _fake = app
    api.prospectupdate_toggle(True)
    view = ctl.host.sources['prospectupdate']()
    assert view['board'] == {'order': False, 'certainty': False, 'rights': True}
    seen = []

    def old_preview(world, csv_folder=None, rights=False):      # no board option reaches it
        seen.append(csv_folder)
        return _plan()
    monkeypatch.setattr(prospectupdate_ctl.timeshift, 'app_prospects_preview', old_preview)
    assert api.prospectupdate_check() == {'ok': True}
    settle(ctl)
    assert seen == [None]
    view = ctl.host.sources['prospectupdate']()
    assert view['checked'] and view['meta']['board'] is None


def test_the_order_is_remembered_passed_to_the_preview_and_shown(app, monkeypatch):
    from overtime_roster.app import prospectupdate_ctl
    ctl, api, _fake = app
    api.prospectupdate_toggle(True)
    seen = []

    def preview(world, csv_folder=None, board=None, rights=False):
        seen.append(board)
        return _plan(board={'certainty': (board or {}).get('certainty', 0), 'key': 'tier', 'reordered': 7,
                            'surer': 3 if (board or {}).get('certainty') else 0})
    monkeypatch.setattr(prospectupdate_ctl.timeshift, 'app_prospects_preview', preview)
    assert api.prospectupdate_board('certainty', True) == {'ok': True}   # kept, but used only with the order
    assert api.prospectupdate_check() == {'ok': True}
    settle(ctl)
    assert seen == [None]
    assert api.prospectupdate_board('order', True) == {'ok': True}
    assert ctl.prefs['prospectupdate']['board_order'] is True
    view = ctl.host.sources['prospectupdate']()
    assert view['board'] == {'order': True, 'certainty': True, 'rights': True}
    assert view['checked'] is False                     # a new option asks for a new Check
    api.prospectupdate_check()
    settle(ctl)
    assert seen[-1] == {'certainty': 32}
    meta = ctl.host.sources['prospectupdate']()['meta']
    assert meta['board']['reordered'] == 7 and meta['board']['surer'] == 3
    api.prospectupdate_board('certainty', False)
    api.prospectupdate_check()
    settle(ctl)
    assert seen[-1] == {'certainty': 0}
    assert api.prospectupdate_board('peak', True) == {'error': 'There is no such option.'}


def test_with_the_order_on_apply_and_undo_go_the_usual_way(app, monkeypatch):
    from overtime_roster.app import prospectupdate_ctl
    ctl, api, _fake = app
    api.prospectupdate_toggle(True)
    api.prospectupdate_board('order', True)
    monkeypatch.setattr(prospectupdate_ctl.timeshift, 'app_prospects_preview',
                        lambda world, csv_folder=None, board=None, **_k: _plan(board={'certainty': 0, 'key': 'tier',
                                                                              'reordered': 1, 'surer': 0}))
    applied = []
    monkeypatch.setattr(prospectupdate_ctl.prospect_update, 'apply',
                        lambda world, p: applied.append(p) or {'added': [1], 'updated': [], 'failed': [], 'ids': [1]})
    api.prospectupdate_check()
    settle(ctl)
    assert api.prospectupdate_apply() == {'ok': True}
    settle(ctl)
    assert applied[0]['board']['reordered'] == 1        # the plan the player saw is the one applied
    assert ctl.session.dirty is True                    # an edit in the open roster: nothing saved
    assert ctl.host.sources['prospectupdate']()['can']['undo'] is True
    api.prospectupdate_undo()
    settle(ctl)
    assert ctl.session.dirty is False


def test_the_options_wait_while_something_runs(app):
    ctl, api, _fake = app
    ctl.busy = 'Saving'
    try:
        assert 'Wait for this to finish first' in api.prospectupdate_board('order', True)['error']
    finally:
        ctl.busy = None
    assert ctl.host.sources['prospectupdate']()['board']['order'] is False


def test_the_card_has_both_options_in_plain_words_with_help():
    js = ''.join(p.read_text(encoding='utf-8') for p in sorted(PATCH_JS.parent.glob('patch*.js')))
    assert 'Order real prospects by public rankings' in js and 'Make the strongest first-rounders surer' in js
    assert "call('prospectupdate_board', 'order', on)" in js and "call('prospectupdate_board', 'certainty', on)" in js
    assert 'It adds no potential' in js
    assert 'disabled=${busy || !b.order}' in js        # surer needs the order
