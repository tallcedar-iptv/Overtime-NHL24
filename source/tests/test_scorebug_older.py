"""A scorebug that an older Overtime wrote is the same style and settings, but not the same movie: 0.1.35 hides it until
the teams are sent and 0.1.36 redraws the Prime power play. The CHANGELOG tells the player to write it again for those,
so the page must not say it is already in the game and keep Write to game off."""
import pathlib

from overtime_roster.app import suite_scorebug as sb, suite_scorehold as hold
from overtime_roster.app import suite_gen4b, suite_legacy
from test_suite_tab import GAME_A, GAME_B, answer, call, legacy_root, make_app, settle, view  # noqa: F401 (make_app: fixture)


def _prime():
    return pathlib.Path(sb._bundled_movie_path('prime')).read_bytes()


def _as_written(movie):
    return sb.write_settings(movie, sb.settings_string(sb.Settings('prime')))


def test_an_older_prime_scorebug_can_be_written_again(tmp_path, make_app):
    old = _as_written(_prime())                         # as 0.1.34 wrote it: neither repair
    app = make_app(legacy_root(tmp_path, {GAME_A: old, GAME_B: old}))
    assert call(app, 'suite_scorebug_style', 'prime') == {'ok': True}
    assert call(app, 'suite_scorebug_read') == {'ok': True}
    settle(app['ctl'])
    sbv = view(app, 'suite_scorebug')
    assert sbv['in_game']['state'] == 'custom' and sbv['in_game']['style'] == 'prime'
    assert sbv['can']['apply'] is True and 'older Overtime' in sbv['write_note']
    assert sbv['in_game']['current'] is False
    answer(app, call(app, 'suite_scorebug_apply')['asked'], 'apply')
    settle(app['ctl'])
    assert 'Wrote the' in app['ctl'].status['text'], app['ctl'].status
    fresh = suite_gen4b.build_index(app['root'])
    assert suite_legacy.read_legacy(app['root'], fresh, GAME_A, oodle=None) == _as_written(hold.versions(_prime())[-1])
    assert view(app, 'suite_scorebug')['can']['apply'] is False         # now it is the newest


def test_the_newest_prime_scorebug_is_already_in_the_game(tmp_path, make_app):
    newest = _as_written(hold.versions(_prime())[-1])
    app = make_app(legacy_root(tmp_path, {GAME_A: newest, GAME_B: newest}))
    call(app, 'suite_scorebug_style', 'prime')
    call(app, 'suite_scorebug_read')
    settle(app['ctl'])
    sbv = view(app, 'suite_scorebug')
    assert sbv['can']['apply'] is False
    assert sbv['write_note'] == 'Current selection is already in the game (most recent write to the game).'
    assert sbv['in_game']['current'] is True
