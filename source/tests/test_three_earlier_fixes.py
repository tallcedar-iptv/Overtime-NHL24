"""The three earlier fixes taken from other branches: each reproduction failed before the branch was merged."""
import json
import os
import pathlib
import shutil

import pytest

import fake_gen4b
from overtime_roster.app import paths, suite_engine, suite_gen4b, suite_keep, suite_scorebug as sb, suite_scorehold as hold, suite_update
from test_suite_scorebug import GAME_A, GAME_B, _legacy_root
from test_suite_tab import call, make_app, make_build_root, plain_root, settle, view, answer
from test_suite_teams import app as teams_app, read as teams_read, run as teams_run
from test_mods_tab import ask_answer, run, view as teams_view


def test_older_scorebug_can_be_written_again(tmp_path, make_app):
    bundled = pathlib.Path(sb._bundled_movie_path('espn')).read_bytes()
    first, held, *_older, latest = hold.versions(bundled)
    text = sb.settings_string(sb.Settings('espn'))
    old_movie = sb.write_settings(first, text)
    root = pathlib.Path(_legacy_root(tmp_path, 'older-bug', {GAME_A: old_movie, GAME_B: old_movie}))
    make_build_root(root)
    app = make_app(root)
    call(app, 'suite_scorebug_style', 'espn')
    settle(app['ctl'])
    call(app, 'suite_scorebug_read')
    settle(app['ctl'])
    v = view(app, 'suite_scorebug')
    assert v['in_game']['state'] == 'custom' and v['in_game']['style'] == 'espn'
    assert v['can']['apply'] is True and 'older Overtime' in v['write_note']   # repairs can be written again
    js = (pathlib.Path(__file__).parents[1] / 'overtime_roster/web/js/tabs/suite-scorebug.js').read_text(encoding='utf-8')
    assert "older ? 'Write it again' : 'Write to game'" in js
    # the latest movie with the same settings really is already there: nothing to write
    latest_movie = sb.write_settings(latest, text)
    root2 = pathlib.Path(_legacy_root(tmp_path, 'latest-bug', {GAME_A: latest_movie, GAME_B: latest_movie}))
    make_build_root(root2)
    app2 = make_app(root2)
    call(app2, 'suite_scorebug_style', 'espn')
    settle(app2['ctl'])
    call(app2, 'suite_scorebug_read')
    settle(app2['ctl'])
    v2 = view(app2, 'suite_scorebug')
    assert v2['can']['apply'] is False and 'older Overtime' not in v2['write_note']


def test_update_rollback_keeps_own_suite_edits(tmp_path, make_app):
    root = plain_root(tmp_path, 'upd-own')
    marker = root / 'game-UPDATE' / 'my-suite-edit.bin'
    marker.write_bytes(b'MY-SUITE-EDIT')
    earlier = root / 'game-UPDATE.ot24-backup-old'
    earlier.mkdir()
    (earlier / 'old.txt').write_bytes(b'OLD-UPDATE')
    backups = paths.app_path(paths.BACKUPS, 'suite')
    snap = suite_engine.snapshot(str(root), backups, 'textures', 'my Suite edit')
    os.remove(os.path.join(snap['dir'], suite_engine.PENDING_MARK))
    update_toc = next(t for t in snap['tocs'] if t['rel'].lower().startswith('game-update'))
    entry = {'dir': snap['dir'], 'when': snap['when'], 'kind': 'textures', 'note': 'my Suite edit',
             'toc_after': [{'rel': t['rel'], 'sha256': t['sha256']} for t in snap['tocs']],
             'toc_written': [update_toc['rel']],
             'cas_after': [{'rel': c['rel'], 'length': c['length']} for c in snap['cas']]}
    suite_engine.write_undo(str(root), backups, entry)
    app = make_app(root)
    part = app['part']
    part.update_backup = str(earlier)
    part.update_installed = True
    part._remember_update_state(str(earlier), str(root))
    reply = call(app, 'suite_update_rollback')
    if 'asked' in reply:
        answer(app, reply['asked'], 'rollback')
    settle(app['ctl'])
    assert marker.exists(), 'roll back deleted the player\'s own Suite edit silently'
    assert earlier.is_dir()


def test_saving_team_colours_waits_for_unsaved_database_edits(teams_app):
    a = teams_app
    run(a['ctl'], a['api'].suite_db_open, 'game', '', 'nhl_game')
    assert a['api'].suite_db_table('kOtt') == {'ok': True}
    assert a['api'].suite_db_set(1, 'XooE', '123456') == {'ok': True}
    assert teams_view(a['ctl'], 'suite_teams')['dirty'] is True
    teams_read(a)
    before = teams_view(a['ctl'], 'suite_team')
    colours_before = [(c['field'], c['value']) for g in before['colours'] for c in g['colours']]
    reply = a['api'].suite_team_colours({'XooE': '00ff00'})
    settle(a['ctl'])
    assert 'error' in reply and 'not saved' in reply['error']
    after = [(c['field'], c['value']) for g in teams_view(a['ctl'], 'suite_team')['colours'] for c in g['colours']]
    assert after == colours_before and teams_view(a['ctl'], 'suite_teams')['dirty'] is True
    # the player's edit can still be saved afterwards
    assert 'asked' in a['api'].suite_db_save()
    ask_answer(a['ctl'], a['api'], a['ctl'].shell.asking['id'], 'go')
    assert a['ctl'].status['text'] == 'Saved the database edits.', a['ctl'].status
