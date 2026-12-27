"""Two ways to put a picture back, in one history: Restore on Jerseys (suite_texture.restore_textures) and Restore in "Your
changes" or on Teams (suite_restore.py). Each must see what the other did. Made-up game files."""
import pytest

from overtime_roster.app import mods_own, suite_gen4b, suite_jerseys, suite_keep, suite_restore
from test_suite_changes import changes
from test_suite_jerseys import BOSTON, in_game, page, picture, read, restore  # noqa: F401
from test_suite_tab import answer, call, make_app, settle, view  # noqa: F401

BLUE, GREEN, YELLOW, RED = (0, 0, 255), (0, 255, 0), (255, 255, 0), (200, 0, 0)


@pytest.fixture
def app(page):  # noqa: F811
    look(page)
    files = view(page, 'suite_jerseys')['picked']['files']
    return {**page, 'jersey': files[0]['slot'], 'pants': files[1]['slot']}


def look(a):
    """The Jerseys page, read again when the files are other ones."""
    if view(a, 'suite_jerseys')['state'] != 'ready':
        read(a)
    call(a, 'suite_jerseys_pick', f'j:{BOSTON}:0')


def replace(a, slot, colour):
    look(a)
    answer(a, call(a, 'suite_jerseys_replace', slot, picture(a, colour))['asked'], 'replace')
    assert 'your picture is in the game' in a['ctl'].status['text'], a['ctl'].status


def jerseys_restore(a, slot):
    look(a)
    restore(a, slot)
    assert 'the old picture is back' in a['ctl'].status['text'], a['ctl'].status


def list_restore(a, n):
    answer(a, call(a, 'suite_change_restore', changes(a)[n]['id'])['asked'], 'go')
    assert a['ctl'].status['tone'] == 'good', a['ctl'].status


def teams_restore(a, slot):
    a['ctl'].parts['changes'].run_restore('x', slot=slot)       # what Restore on Teams does after its question
    settle(a['ctl'])
    assert a['ctl'].status['tone'] == 'good', a['ctl'].status


def undo(a):
    a['part']._run_mods_undo()
    settle(a['ctl'])


def tags(a):
    """What Jerseys calls replaced: (the jersey, the pants)."""
    look(a)
    files = {f['slot']: f['changed'] for f in view(a, 'suite_jerseys')['picked']['files']}
    return files[a['jersey']], files[a['pants']]


def colour(a, slot):
    got = in_game(a, slot)[0]
    return next(c for c in (BLUE, GREEN, YELLOW, RED) if all(abs(x - y) < 12 for x, y in zip(c, got)))


def package(a):
    """What an install does with the edits: they are remembered for the notice and come off."""
    keep, root = a['ctl'].parts['putback'], a['root']
    keep.before(root, mods_own.look(root)['entries'])
    mods_own.take_off(root, [])
    keep.after(root)
    a['part']._refresh_after_write()


def offered(a):
    """The pictures "Put my edits back" would put in."""
    return {s for i in a['ctl'].parts['putback']._items(a['root']) for s in i['recipe'].get('pictures') or ()}


def test_restored_on_jerseys_is_no_change_any_more(app):
    replace(app, app['jersey'], BLUE)
    replace(app, app['pants'], GREEN)
    jerseys_restore(app, app['jersey'])
    (row,) = changes(app)
    assert row['kind'] == 'textures' and 'ants' in row['label'] and row['can'] and tags(app) == (False, True)
    list_restore(app, 0)                                        # the other one, under the write that put the first back
    assert changes(app) == [] and tags(app) == (False, False)
    assert colour(app, app['jersey']) == colour(app, app['pants']) == RED


def test_restored_in_the_list_loses_its_tag_on_jerseys(app):
    replace(app, app['jersey'], BLUE)
    replace(app, app['pants'], GREEN)
    list_restore(app, 1)
    assert colour(app, app['jersey']) == RED and tags(app) == (False, True)
    assert 'was not replaced' in call(app, 'suite_jerseys_restore', app['jersey'])['error']
    undo(app)                                                   # of that Restore
    assert colour(app, app['jersey']) == BLUE and tags(app) == (True, True) and len(changes(app)) == 2
    teams_restore(app, app['jersey'])
    assert colour(app, app['jersey']) == RED and tags(app) == (False, True) and len(changes(app)) == 1


def test_undo_of_a_restore_on_jerseys_brings_the_change_back_to_the_list(app):
    replace(app, app['jersey'], BLUE)
    replace(app, app['pants'], GREEN)
    jerseys_restore(app, app['jersey'])
    assert len(changes(app)) == 1
    undo(app)
    assert len(changes(app)) == 2 and tags(app) == (True, True) and colour(app, app['jersey']) == BLUE
    list_restore(app, 1)
    assert colour(app, app['jersey']) == RED and colour(app, app['pants']) == GREEN


@pytest.mark.parametrize('first', ['jerseys', 'list', 'teams'])
@pytest.mark.parametrize('second', ['jerseys', 'list', 'teams'])
def test_replaced_again_after_a_restore(app, first, second):
    def back(how, n):
        {'jerseys': lambda: jerseys_restore(app, app['jersey']), 'list': lambda: list_restore(app, n),
         'teams': lambda: teams_restore(app, app['jersey'])}[how]()
    replace(app, app['jersey'], BLUE)
    replace(app, app['pants'], GREEN)
    back(first, 1)
    replace(app, app['jersey'], YELLOW)
    assert len(changes(app)) == 2 and all(r['can'] for r in changes(app)) and tags(app) == (True, True)
    replace(app, app['pants'], BLUE)
    back(second, 1)
    assert colour(app, app['jersey']) == RED and colour(app, app['pants']) == BLUE
    assert tags(app) == (False, True) and len(changes(app)) == 2


def test_the_newer_of_two_taken_out_in_the_list_leaves_the_older_one_to_jerseys(app):
    replace(app, app['jersey'], BLUE)
    replace(app, app['jersey'], YELLOW)
    replace(app, app['pants'], GREEN)
    list_restore(app, 1)
    assert colour(app, app['jersey']) == BLUE and tags(app) == (True, True)
    jerseys_restore(app, app['jersey'])
    assert colour(app, app['jersey']) == RED and tags(app) == (False, True) and len(changes(app)) == 1


@pytest.mark.parametrize('how', ['jerseys', 'list', 'teams'])
def test_put_my_edits_back_leaves_out_what_was_restored(app, how):
    """Also when an older notice still has that picture."""
    replace(app, app['jersey'], BLUE)
    package(app)
    assert offered(app) == {app['jersey']}
    replace(app, app['jersey'], YELLOW)
    replace(app, app['pants'], GREEN)
    {'jerseys': lambda: jerseys_restore(app, app['jersey']), 'list': lambda: list_restore(app, 1),
     'teams': lambda: teams_restore(app, app['jersey'])}[how]()
    assert offered(app) == set()                                # newer than the notice: the player decided
    package(app)
    assert offered(app) == {app['pants']}
    assert colour(app, app['jersey']) == colour(app, app['pants']) == RED


def test_a_picture_with_a_change_left_is_still_put_back(app):
    replace(app, app['jersey'], BLUE)
    replace(app, app['jersey'], YELLOW)
    replace(app, app['pants'], GREEN)
    list_restore(app, 1)
    package(app)
    assert offered(app) == {app['jersey'], app['pants']}
    (item,) = app['ctl'].parts['putback']._items(app['root'])
    path = suite_keep._kept(item['recipe']['pictures'][app['jersey']]['source'])
    assert suite_jerseys.suite_texture.suite_image.read_image_any(suite_keep._read(path))['rgba'][:3] == bytes(BLUE)


def test_the_index_follows_a_restore_from_the_list(app, monkeypatch):
    """The next read on Jerseys does not build it again."""
    replace(app, app['jersey'], BLUE)
    replace(app, app['pants'], GREEN)
    monkeypatch.setattr(suite_gen4b, 'load_or_build_index', lambda *a, **k: pytest.fail('the whole game was read again'))
    list_restore(app, 1)
    assert view(app, 'suite_jerseys')['state'] == 'idle'
    look(app)
    assert app['part']._index_mem == in_game(app, app['pants'])[1]
    list_restore(app, 0)
    look(app)
    assert app['part']._index_mem == in_game(app, app['pants'])[1] and tags(app) == (False, False)


def test_an_index_of_older_files_is_not_followed(app):
    """An undo brings only an index of the files as they were up to date, else it would pass for a true one."""
    replace(app, app['jersey'], BLUE)
    replace(app, app['pants'], GREEN)
    (_first, newest) = suite_keep.live(app['root'])['entries']
    index = suite_gen4b.build_index(app['root'])
    done = suite_restore.restore(app['root'], name=suite_restore._name(newest), known_index=lambda _root: (index, 'older'), follow=True)
    assert done == {'left': 0}
