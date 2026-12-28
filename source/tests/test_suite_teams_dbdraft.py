"""Teams and Database on one page: saving colours never costs the player unsaved database edits (teams_ctl.py)."""
from overtime_roster.app import suite_gen4b as g4, suite_t3db, teams_ctl
from test_mods_tab import ask_answer, run, settle, view
from test_suite_teams import app, read  # noqa: F401 (app is the fixture)


def test_colours_wait_for_the_database_editors_unsaved_edits(app):
    """Saving colours writes nhl_game: the edits typed on Database for the same database could not be saved after it."""
    read(app)
    api, ctl = app['api'], app['ctl']
    assert api.suite_db_open('game', '', 'nhl_game') == {'ok': True}
    settle(ctl)
    assert api.suite_db_table('kOtt') == {'ok': True}
    assert api.suite_db_set(0, 'FRXv', '1') == {'ok': True}
    assert view(ctl, 'suite_teams')['dirty']
    got = api.suite_team_colours({'XooE': '00FF00'})
    settle(ctl)
    ask_answer(ctl, api, api.suite_db_save()['asked'], 'go')
    assert ctl.status['text'] == 'Saved the database edits.', ctl.status            # the player's own edit still goes in
    assert teams_ctl.read_teams(suite_t3db.read_game_db(app['root'], g4.build_index(app['root'])))[1]['colours']['FRXv'] == 1
    assert got['error'] == teams_ctl.MSG_DB_DRAFT
    run(ctl, api.suite_team_read)
    run(ctl, api.suite_team_colours, {'XooE': '00FF00'})                   # nothing typed on Database any more: it goes in
    assert ctl.status['tone'] == 'good', ctl.status
