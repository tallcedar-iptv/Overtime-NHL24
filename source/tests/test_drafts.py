"""The Drafts window (drafts_ctl.py, draft_tuning.py): a stranger's file is looked through, and only a press puts part of it on a page."""
import json
import os

import pytest

import jobwait
from overtime_roster.app import draft_tuning, paths, tuner
from test_tuner import answer, app, build, page, tree, view, xml_of  # noqa: F401 (fixtures)


def put(name='one', values=None, changes=None, game='01.60', **draft):
    folder = paths.app_dir('drafts')
    values = {'gSkateSpeedNarrow': 40, 'gPuckFrames': 3} if values is None else values
    data = {'format': 'overtime-nhl24-tuning', 'game': game, 'values': values,
            'draft': {'version': 1, 'name': name, 'why': 'too fast', 'by': 'ai', 'made': '2026-12-30T10:00:00+00:00',
                      'changes': [{'setting': k, 'reason': f'because {k}', 'sure': 'seen'} for k in values] if changes is None else changes, **draft}}
    os.makedirs(paths.app_path('drafts'), exist_ok=True)
    with open(paths.app_path('drafts', name + '.json'), 'w', encoding='utf-8') as f:
        json.dump(data, f)
    return folder


def shown(ctl):
    return ctl.host.sources['drafts']()


def rows(api, ident='tuning:one'):
    r = api.drafts_rows(ident)
    assert r['state'] == 'ready', r
    return {x['key']: x for x in r['rows']}, r


def test_nothing_in_the_menu_until_a_helper_saves_one(page):
    ctl, api = page
    assert shown(ctl)['count'] == 0
    put()
    api.drafts_look()
    assert shown(ctl)['count'] == 1 and shown(ctl)['open'] is False
    from overtime_roster.app.shell import friendly_date
    assert ctl.parts['drafts']._list()[0]['made'] == friendly_date('2026-12-30T10:00:00+00:00'), 'the time on the player\'s own clock'


def test_an_only_draft_opens_at_once_and_reads_the_game_itself(build):
    put()
    ctl, api = app()
    api.drafts_open()
    jobwait.settle(ctl)
    s = shown(ctl)
    assert s['picked'] == 'tuning:one' and s['list'][0]['by'] == 'An AI helper' and s['list'][0]['why'] == 'too fast'
    got, _r = rows(api)
    assert got['gSkateSpeedNarrow']['now'] == '5.0' and got['gSkateSpeedNarrow']['then'] == '40.0'
    assert got['gSkateSpeedNarrow']['why'] == 'because gSkateSpeedNarrow' and got['gSkateSpeedNarrow']['sure'] == 'seen'
    assert all(r['tick'] for r in got.values())


def test_wrong_ones_are_shown_as_such_and_never_ticked(page):
    ctl, api = page
    put(values={'gSkateSpeedNarrow': 4000, 'gNotThere': 1, 'gPuckFrames': 'x', 'gGoalieSaveWide': float('nan'), 'gCF_Switch': 0})
    got, r = rows(api)
    assert 'Outside its range' in got['gSkateSpeedNarrow']['problem'] and got['gNotThere']['problem'] == 'Not in your game'
    assert got['gPuckFrames']['problem'] == 'Not a number' and got['gGoalieSaveWide']['problem'] == 'Not a number'
    assert [k for k, x in got.items() if x['tick']] == ['gCF_Switch'] and got['gCF_Switch']['then'] == 'off'
    before = ctl.parts['tuner'].tuner.draft
    assert 'error' in api.drafts_use('tuning:one', ['gSkateSpeedNarrow', 'gNotThere', 'gPuckFrames'], r['rev'])
    assert ctl.parts['tuner'].tuner.draft == before == {}


def test_a_draft_for_another_game_version_is_said_and_not_ticked(page):
    _ctl, api = page
    put(game='01.00')
    got, r = rows(api)
    assert '01.00' in r['other'] and '01.60' in r['other'] and not any(x['tick'] for x in got.values())


def test_the_largest_change_comes_first(page):
    _ctl, api = page
    put(values={'gPuckFrames': 3, 'gSkateSpeedNarrow': 90, 'gGoalieSaveWide': 10})
    assert [x['key'] for x in api.drafts_rows('tuning:one')['rows']] == ['gSkateSpeedNarrow', 'gGoalieSaveWide', 'gPuckFrames']


def test_part_of_a_draft_goes_to_the_tuner_unapplied_and_reset_all_leaves_nothing(page, build):
    ctl, api = page
    before = tree(build)
    put()
    _got, r = rows(api)
    api.drafts_open()
    assert api.drafts_use('tuning:one', ['gSkateSpeedNarrow'], r['rev']) == {'ok': True}
    assert ctl.parts['tuner'].tuner.draft == {'gSkateSpeedNarrow': 40.0} and view(ctl)['pending']
    assert shown(ctl)['open'] is False and tree(build) == before                      # nothing is in the build
    api.suite_tuner_apply()
    jobwait.settle(ctl)
    assert xml_of(build).is_file()
    api.suite_tuner_reset_all()
    answer(ctl, 'reset')
    jobwait.settle(ctl)
    assert not xml_of(build).exists() and view(ctl)['changed'] == 0 and view(ctl)['pending'] is False


def test_a_draft_changed_behind_the_window_is_not_used(page):
    ctl, api = page
    put()
    _got, r = rows(api)
    put(values={'gSkateSpeedNarrow': 90})
    assert api.drafts_use('tuning:one', ['gSkateSpeedNarrow'], r['rev'])['error'] == draft_tuning.MSG_CHANGED
    assert ctl.parts['tuner'].tuner.draft == {}


def test_deleting_asks_once(page):
    ctl, api = page
    folder = put()
    api.drafts_open()
    api.drafts_delete('tuning:one')
    assert os.path.isfile(os.path.join(paths.app_path('drafts'), 'one.json')) and ctl.shell.asking['title'] == 'Delete this draft?'
    answer(ctl, 'cancel')
    assert os.path.isfile(os.path.join(paths.app_path('drafts'), 'one.json'))
    api.drafts_delete('tuning:one')
    answer(ctl, 'delete')
    assert not os.path.exists(os.path.join(paths.app_path('drafts'), 'one.json')) and shown(ctl)['count'] == 0 and folder


@pytest.mark.parametrize('ident', ['tuning:../settings', 'tuning:..\\settings', 'other:one', '', 'tuning:', 'tuning:C:one', None, 7])
def test_a_strange_name_opens_and_deletes_nothing(page, ident):
    ctl, api = page
    put()
    before = tree(__import__('pathlib').Path(paths.app_home()))
    assert api.drafts_rows(ident)['state'] == 'refused'
    api.drafts_delete(ident)
    assert ctl.shell.asking is None and 'error' in api.drafts_use(ident, ['gPuckFrames'], '')
    assert tree(__import__('pathlib').Path(paths.app_home())) == before


@pytest.mark.parametrize('text', ['', 'no json', '[]', '{"format": "x"}', '{"format": "overtime-nhl24-tuning", "values": []}', '[' * 90000,
                                  '{"format": "overtime-nhl24-tuning", "values": {}, "draft": {"changes": 7, "why": [], "name": {}}}'])
def test_a_damaged_file_is_said_and_harms_nothing(page, text):
    ctl, api = page
    os.makedirs(paths.app_path('drafts'), exist_ok=True)
    with open(paths.app_path('drafts', 'one.json'), 'w') as f:
        f.write(text)
    api.drafts_open()
    assert shown(ctl)['list'][0]['id'] == 'tuning:one'
    assert api.drafts_rows('tuning:one')['state'] in ('refused', 'ready')


def test_starting_the_app_reads_no_tuner_for_the_menu(build):
    put()
    ctl, _api = app()
    assert shown(ctl)['count'] == 1 and ctl.parts['tuner'].tuner is None and tuner


def test_use_these_keeps_the_players_own_changes_on_the_tuner_page(page):
    """What the player set on the Tuner page and did not apply yet stays there when a draft's change comes in."""
    ctl, api = page
    api.suite_tuner_set('gPuckFrames', 9)
    put(values={'gSkateSpeedNarrow': 40})
    _got, r = rows(api)
    assert api.drafts_use('tuning:one', ['gSkateSpeedNarrow'], r['rev']) == {'ok': True}
    assert ctl.parts['tuner'].tuner.draft == {'gPuckFrames': 9, 'gSkateSpeedNarrow': 40.0}
