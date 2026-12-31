"""Design it yourself, from the Teams page to the game and back, on a made-up game: folder out, painted, Drafts, Use these, Apply, undo."""
import os

import pytest

from overtime_roster.app import design_ctl, draft_design, paths, suite_image, suite_modlib
from test_mods_tab import ask_answer, run, settle, view
from test_suite_teams import BLUE, GREEN, LARGE, RED, SMALL, app, colour, read, replace, restore, tile, tp  # noqa: F401 (fixtures)


def solid(path, shade, size=None):
    n = size or tp.SIZE
    with open(path, 'wb') as f:
        f.write(suite_image.write_png(n, n, bytes((*shade, 255)) * (n * n)))


@pytest.fixture
def made(app, monkeypatch):
    opened = []
    app['ctl'].host.open_path = opened.append
    read(app)
    run(app['ctl'], app['api'].suite_team_design, tile(app, LARGE)['key'])
    assert len(opened) == 1, app['ctl'].status
    return {**app, 'folder': opened[0], 'png': os.path.join(opened[0], 't1.png'), 'opened': opened}


def draft(a, name='Winnipeg Jets'):
    a['api'].drafts_open()
    settle(a['ctl'])
    return a['api'].drafts_rows('design:' + name)


def test_from_the_page_to_the_game_and_back(made):
    a = made
    before = colour(a, LARGE)
    assert os.path.dirname(a['folder']) == paths.app_path('drafts', 'designs')
    assert view(a['ctl'], 'drafts')['count'] == 1
    r = draft(a)
    assert r == {'state': 'refused', 'text': 'Nothing changed.'}
    solid(a['png'], GREEN)
    r = draft(a)
    assert r['state'] == 'ready' and len(r['rows']) == 1, r
    row = r['rows'][0]
    assert row['tick'] and row['before'].startswith('data:image/png') and row['after'] != row['before'] and 'path' not in row
    a['api'].drafts_use('design:Winnipeg Jets', [row['key']], r['rev'])
    assert colour(a, LARGE) == before                      # only listed so far
    (mod,) = suite_modlib.list_mods()
    assert mod['name'] == 'Winnipeg Jets'
    solid(a['png'], RED)                                   # painting on does not change what was looked through
    asked = a['api'].suite_mods_apply()
    ask_answer(a['ctl'], a['api'], asked['asked'], 'go')
    settle(a['ctl'])
    assert colour(a, LARGE) == tuple(round(c / 10) * 10 for c in GREEN), a['ctl'].status
    read(a)
    restore(a, LARGE)
    assert colour(a, LARGE) == before


def test_a_picture_changed_while_it_is_looked_at_is_not_used(made):
    solid(made['png'], GREEN)
    r = draft(made)
    solid(made['png'], RED)
    assert 'changed on the disk' in made['api'].drafts_use('design:Winnipeg Jets', [r['rows'][0]['key']], r['rev'])['error']
    assert suite_modlib.list_mods() == []
    assert made['api'].drafts_rows('design:Winnipeg Jets')['state'] == 'waiting'       # and it is read again
    settle(made['ctl'])
    assert made['api'].drafts_rows('design:Winnipeg Jets')['state'] == 'ready'


def test_each_thing_that_is_wrong_gets_one_sentence(made):
    solid(made['png'], GREEN, tp.SIZE * 2)
    assert 'needs' in draft(made)['text'] or 'by' in draft(made)['text']
    with open(made['png'], 'wb') as f:
        f.write(b'\xff\xd8\xff' + b'x' * 50)
    assert 'JPG' in draft(made)['text']
    os.remove(made['png'])
    assert 'not in the folder any more' in draft(made)['text']


def test_all_pictures_of_a_team_and_names_that_are_taken(made):
    run(made['ctl'], made['api'].suite_team_design)
    assert made['opened'][1].endswith('Winnipeg Jets-2')
    assert len([n for n in os.listdir(made['opened'][1]) if n.endswith('.png')]) >= 3
    assert made['api'].design_open_folder('design:..')['error'] and made['api'].design_open_folder('tuning:x')['error']
    assert 'error' not in made['api'].design_open_folder('design:Winnipeg Jets') and len(made['opened']) == 3
    draft_design.remove('Winnipeg Jets-2')
    assert os.listdir(design_ctl.home()) == ['Winnipeg Jets']


@pytest.mark.skipif(os.name != 'nt', reason='Windows')
def test_a_linked_design_is_not_used(made, tmp_path):
    import subprocess
    subprocess.run(['cmd', '/c', 'mklink', '/J', os.path.join(design_ctl.home(), 'Linked'), made['folder']], check=True, capture_output=True)
    assert draft_design.names() == ['Winnipeg Jets']


def test_a_sheet_without_logos_is_shown_solid(monkeypatch):
    from overtime_roster.app import suite_image
    assert suite_image.solid(bytes((1, 2, 3, 0, 4, 5, 6, 90))) == bytes((1, 2, 3, 255, 4, 5, 6, 255))


def test_a_picture_repaired_beside_the_open_window_is_read_again(made):
    a = made
    assert draft(a)['text'] == 'Nothing changed.'
    before = view(a['ctl'], 'drafts')['gen']
    a['api'].drafts_look()
    assert view(a['ctl'], 'drafts')['gen'] == before                    # nothing new: the page is left alone
    solid(a['png'], GREEN)
    a['api'].drafts_look()                                              # the player comes back to Overtime
    assert view(a['ctl'], 'drafts')['gen'] > before
    assert a['api'].drafts_rows('design:Winnipeg Jets')['state'] == 'waiting'
    settle(a['ctl'])
    assert a['api'].drafts_rows('design:Winnipeg Jets')['state'] == 'ready'


def test_a_mod_of_the_players_with_the_same_name_stays(made):
    a = made
    suite_modlib.save_mod({'format': 1, 'name': 'Winnipeg Jets', 'kind': 'textures', 'comment': 'mine', 'legacy': [],
                           'replacements': [{'slot': 'my/own/slot', 'source': a['png']}]})
    for _twice in range(2):
        solid(a['png'], GREEN if not _twice else RED)
        r = draft(a)
        a['api'].drafts_use('design:Winnipeg Jets', [r['rows'][0]['key']], r['rev'])
        assert {m['name'] for m in suite_modlib.list_mods()} == {'Winnipeg Jets', 'Winnipeg Jets-2'}       # its own is replaced, the player's is not
    (own,) = [d for _e, _p, d in suite_modlib._scan_mod_files() if d['name'] == 'Winnipeg Jets']
    assert own['comment'] == 'mine'
