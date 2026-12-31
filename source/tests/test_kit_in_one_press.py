"""A whole kit in one press (newjersey_kit.py): the pictures of a draft and its glove and helmet colours. Made-up game with
textures and the two databases, made-up draft, made-up roster."""
import json

import pytest

import fake_gen4b
import test_new_jersey as nj
import test_suite_gearcolours as tg
import test_suite_jerseys as tj
from nhl24_core import codec
from overtime_roster.app import (newjersey_kit as kit, suite_gearcolours as gear, suite_gen4b, suite_legacy,
                                 suite_newjersey as E, suite_t3db)
from test_new_jersey import (BOSTON, SOURCE, TARGET, add, call, changes, design, make_app, read, settle, slot,  # noqa: F401
                             tree_hashes, view)
from test_suite_t3db import _db_bytes, _field, _table
from test_suite_tab import _index_raw

REAL_READ = suite_t3db.read_game_db
GREEN, BLUE = '#00A040', '#1040C0'
ART = BOSTON - 1                                    # what the made-up jersey list gives Boston


def gear_rows():
    rows = [(BOSTON, 5, tg.fifteen(tg.RED, tg.WHITE), {'era': 3, 'art': ART}),
            (BOSTON, 8, tg.helmet(tg.RED), {'era': 3, 'art': ART})]
    return [tg.gear_row(t, p, z, index=i, **kw) for i, (t, p, z, kw) in enumerate(rows)]


def database(rows):
    """The jersey list, the teams and the gear colours in one database."""
    lists = tj.database(rows)
    jersey = codec.tables(lists)
    fields, at = [], 0
    for tag, bits in tj.COLS:
        fields.append(_field(tag, 3, at, bits))
        at += bits
    colours = [_field(tag, 3, at_, bits) for tag, (at_, bits) in tg.COLUMNS.items()]
    club = jersey['kOtt']
    clubs = [lists[club.rows + i * 36:club.rows + (i + 1) * 36] for i in range(club.count)]
    return _db_bytes([_table('xjgw', fields, rows, cap=20, row_size=12),
                      _table('hHbv', colours, gear_rows(), cap=8, row_size=56),
                      _table('kOtt', [_field('buDa', 3, 0, 10), _field('lOnr', 3, 10, 15), _field('cXHn', 0, 32, 256)], clubs,
                             cap=4, row_size=36)])


def game_root(tmp_path, monkeypatch, folders, **kw):
    """nj.game_root with the two databases as legacy files beside the textures."""
    files = {name: database(tj.MINE) for name in (tg.NHL, tg.INIT)}
    records = [{'name': n, 'guid': f'00000000-0000-0000-0000-{0x5000 + i:012x}', 'raw': raw}
               for i, (n, raw) in enumerate(files.items())]
    parts = [('11111111-2222-3333-4444-555555555555', fake_gen4b.stored_blocks(_index_raw(records))),
             *((r['guid'], fake_gen4b.stored_blocks(r['raw'])) for r in records)]
    toc, build = fake_gen4b.toc_bytes, fake_gen4b.build_root
    extra = bytearray()

    def toc_bytes(**more):
        if more.get('bundles'):
            end = max(e['offset'] + e['size'] for e in more['bundles'][0]['entries'])
            chunks = []
            for guid, stored in parts:
                chunks.append({'guid': guid, 'patch': 0, 'catalog': 1, 'cas': 0, 'offset': end + len(extra), 'size': len(stored)})
                extra.extend(stored)
            more['chunks'] = chunks
        return toc(**more)

    def build_root(*args, **more):
        if more.get('data_cas') is not None:
            more['data_cas'] += bytes(extra)
        return build(*args, **more)
    with monkeypatch.context() as m:
        m.setattr(fake_gen4b, 'toc_bytes', toc_bytes)
        m.setattr(fake_gen4b, 'build_root', build_root)
        return nj.game_root(tmp_path, folders, **kw)


class World:
    def __init__(self, db, rewrite=None):
        self.db, self._rewrite = db, rewrite


class KitRoster(nj.UndoRoster):
    def __init__(self, rows):
        super().__init__(rows)
        self._db = bytearray(database(rows))

    def _edit(self, work, *args, **how):
        if not isinstance(work, str):
            return super()._edit(work, *args, **how)
        before = bytes(self._db)                            # the real signature: (kind, work)
        message, lines, _ids = args[0](World(self._db))
        made = {'changed': bool(lines), 'message': message, 'changes': lines}
        if lines:
            made['edit_id'] = self.next
            self.steps.append((self.next, before, bytes(self._db)))
            self.redone, self.next = [], self.next + 1
        return made


@pytest.fixture
def world(tmp_path, monkeypatch, make_app):  # noqa: F811
    monkeypatch.setattr(nj, 'game_root', lambda p, f, **kw: game_root_(p, monkeypatch, f, **kw))
    app = nj.make(tmp_path, monkeypatch, make_app)
    monkeypatch.setattr(suite_t3db, 'read_game_db', REAL_READ)
    session = app['session']
    session.roster = KitRoster(tj.MINE)
    session.saved = bytes(session.roster._db)
    read(app)
    yield app
    app['ctl'].session = None
    nj.suite_texthumb.set_source(None)


ORIGINAL_ROOT = nj.game_root


def game_root_(tmp_path, monkeypatch, folders, **kw):
    with monkeypatch.context() as m:
        m.setattr(nj, 'game_root', ORIGINAL_ROOT)
        return game_root(tmp_path, m, folders, **kw)


def game(app):
    return {'root': str(app['root']), 'index': suite_gen4b.build_index(app['root'])}


def colours_now(app, name=tg.NHL):
    raw = suite_legacy.read_legacy(str(app['root']), game(app)['index'], name, oodle=None)
    return gear.read_db(raw, BOSTON, 'adidas', 'home')


def target(app, folder=''):
    return next(o for o in E.list_outfits(app['part'], BOSTON, folder) if o['slot'] == slot(SOURCE, 'jersey_color'))


def swap(app, colours, folder=None, places=False):
    got = E.swap_plan(app['part'], folder or design(app), target(app)['id'], BOSTON, colours=colours, places=places)
    assert 'error' not in got, got
    return got


def restore(app):
    asked = app['api'].suite_change_restore(changes(app)[0]['id'])
    assert 'asked' in asked, asked
    app['api'].answer(asked['asked'], 'go')
    settle(app['ctl'])


COLOURS = {'gloves': {'main': GREEN}, 'helmet': {'shell': BLUE}}


def test_pictures_and_colours_are_written_as_one_line_and_restore_puts_both_back(world):
    before, roster = tree_hashes(world['root']), bytes(world['session'].roster._db)
    plan = swap(world, COLOURS)
    assert [one['step'] for one in plan['more']] == ['gear'] and len(plan['says']) == 3
    add(world, plan)
    assert world['ctl'].status['tone'] == 'good', world['ctl'].status
    assert 'Press Save' in world['ctl'].status['text']
    for name in (tg.NHL, tg.INIT):
        now = colours_now(world, name)
        assert now['gloves']['main'] == GREEN and now['helmet']['shell'] == BLUE
    assert gear.read_db(bytes(world['session'].roster._db), BOSTON, 'adidas', 'home')['gloves']['main'] == GREEN
    rows = changes(world)
    assert [r['label'] for r in rows] == [plan['label']] and rows[0]['can'], rows
    restore(world)
    assert tree_hashes(world['root']) == before
    assert bytes(world['session'].roster._db) == roster
    assert changes(world) == []


def test_without_a_roster_the_check_says_so_and_the_game_still_gets_them(world):
    world['ctl'].session = None
    before = tree_hashes(world['root'])
    plan = swap(world, COLOURS)
    assert gear.SAY_ROSTER in plan['says']
    add(world, plan)
    assert colours_now(world)['gloves']['main'] == GREEN
    assert 'Press Save' not in world['ctl'].status['text']
    restore(world)
    assert tree_hashes(world['root']) == before


def test_the_box_off_writes_no_colours(world):
    roster = bytes(world['session'].roster._db)
    plan = swap(world, None)
    assert plan['more'] == [] and plan['says'] == []
    add(world, plan)
    assert colours_now(world)['gloves']['main'] == '#6B141A' and bytes(world['session'].roster._db) == roster


def test_colours_the_game_has_are_not_written(world):
    now = colours_now(world)
    plan = swap(world, {what: now[what] for what in ('gloves', 'helmet')})
    assert plan['more'] == [] and plan['says'] == [kit.SAY_SAME]


def test_only_the_part_that_differs_is_written(world):
    now = colours_now(world)
    plan = swap(world, {'gloves': {**now['gloves'], 'trim': GREEN}, 'helmet': now['helmet']})
    assert plan['more'][0]['planned']['colours'] == {'gloves': {'trim': GREEN}}


@pytest.mark.parametrize('how', ['gear', 'roster'])
def test_the_second_step_failing_takes_the_first_back(world, monkeypatch, how):
    before, roster = tree_hashes(world['root']), bytes(world['session'].roster._db)
    plan = swap(world, COLOURS)

    def broken(*_a, **_k):
        raise gear.SuiteError('The colours did not go in.', 'test')
    monkeypatch.setattr(gear, 'apply' if how == 'gear' else 'apply_to_roster', broken)
    add(world, plan)
    assert world['ctl'].status['tone'] == 'bad' and 'did not go in' in world['ctl'].status['text']
    assert tree_hashes(world['root']) == before
    assert bytes(world['session'].roster._db) == roster
    assert changes(world) == []


def test_a_third_step_runs_after_the_colours_and_is_taken_back_first(world, monkeypatch):
    order = []

    class Places:
        @staticmethod
        def plan(_game, where, letters, folder=None):
            return {'says': [], 'slot': where, 'letters': letters}

        @staticmethod
        def apply(_game, planned, **_how):
            order.append(('apply', planned['letters']))
            raise gear.SuiteError('Not there.', 'test')
    monkeypatch.setitem(kit.STEPS, 'places', lambda: Places)
    monkeypatch.setattr(kit, '_places', lambda: Places)
    folder = design(world)
    write_kit(folder, {'format': 1, 'places': {'nameDown': 4}})
    before = tree_hashes(world['root'])
    add(world, swap(world, COLOURS, folder, places=True))
    assert order == [('apply', {'nameDown': 4})] and world['ctl'].status['tone'] == 'bad'
    assert tree_hashes(world['root']) == before


def test_the_same_pictures_again_still_change_the_colours(world):
    folder = design(world)
    add(world, swap(world, None, folder))
    between = tree_hashes(world['root'])
    add(world, swap(world, COLOURS, folder))
    assert world['ctl'].status['tone'] == 'good', world['ctl'].status
    assert colours_now(world)['gloves']['main'] == GREEN and len(changes(world)) == 2
    restore(world)
    assert tree_hashes(world['root']) == between


def new_jersey(app, colours):
    free = next(one for one in E.list_free(app['part']) if one['slot'] == slot(TARGET, 'jersey_color'))
    plan = E.plan(app['part'], design(app), free['id'], BOSTON, 'Winter Classic', colours=colours)
    assert 'error' not in plan, plan
    return plan


def test_a_new_jersey_with_colours_is_one_line_and_comes_back_whole(world):
    before, roster = tree_hashes(world['root']), bytes(world['session'].roster._db)
    add(world, new_jersey(world, COLOURS))
    assert world['ctl'].status['tone'] == 'good', world['ctl'].status
    rows = changes(world)
    assert len(rows) == 1 and rows[0]['label'].startswith('New jersey:'), rows
    restore(world)
    assert tree_hashes(world['root']) == before, world['ctl'].status
    assert bytes(world['session'].roster._db) == roster


def test_a_new_jersey_whose_colours_fail_is_not_added(world, monkeypatch):
    before, roster = tree_hashes(world['root']), bytes(world['session'].roster._db)
    plan = new_jersey(world, COLOURS)

    def broken(*_a, **_k):
        raise gear.SuiteError('The colours did not go in.', 'test')
    monkeypatch.setattr(gear, 'apply_to_roster', broken)
    add(world, plan)
    assert world['ctl'].status['tone'] == 'bad', world['ctl'].status
    assert tree_hashes(world['root']) == before
    assert bytes(world['session'].roster._db) == roster


def test_after_a_restart_restore_still_takes_both_off_the_game(world):
    before = tree_hashes(world['root'])
    add(world, swap(world, COLOURS))
    world['session'].roster.steps.clear()                   # the roster was saved and opened again
    world['part']._new_jersey_edits.clear()
    restore(world)
    assert tree_hashes(world['root']) == before, world['ctl'].status
    assert gear.read_db(bytes(world['session'].roster._db), BOSTON, 'adidas', 'home')['gloves']['main'] == '#6B141A'


# --- kit.json ---------------------------------------------------------------------------------------------------------
def write_kit(folder, data):
    with open(folder + '/' + kit.FILE, 'w', encoding='utf-8') as f:
        f.write(data if isinstance(data, str) else json.dumps(data))


def test_a_good_kit_file(tmp_path):
    write_kit(str(tmp_path), {'format': 1, 'places': {'closer': 2.5}, 'gloves': {'main': '#00a040'}})
    assert kit.read(tmp_path) == ({'places': {'closer': 2.5}, 'colours': {'gloves': {'main': GREEN}}}, '')
    assert kit.read(tmp_path / 'nothing') == ({'places': {}, 'colours': {}}, '')


@pytest.mark.parametrize('data', [
    'not json', '[1]', {'format': 2}, {'format': True}, {'gloves': {'main': GREEN}}, {'format': 1, 'skates': {}},
    {'format': 1, 'gloves': {'cuff': GREEN}}, {'format': 1, 'gloves': {'main': 'green'}}, {'format': 1, 'helmet': []},
    {'format': 1, 'places': {'up': 1}}, {'format': 1, 'places': {'sheet': '../x.png'}},
    {'format': 1, 'places': {'sheet': 'other.png'}}, {'format': 1, 'places': {'nameCloser': 'a'}}, {'format': 1, 'places': {'closer': 'a'}}, '{"format":1,"places":{"closer":NaN}}',
    {'format': 1, 'gloves': {'main': GREEN}, 'helmet': {'shell': GREEN + '00'}}, '[' * 3000, ' ' * 5000])
def test_a_bad_kit_file_is_ignored_with_one_sentence(tmp_path, data):
    write_kit(str(tmp_path), data)
    assert kit.read(tmp_path) == ({'places': {}, 'colours': {}}, kit.MSG_KIT)


def test_the_window_gets_the_kit_colours_and_the_outfits_own(world, tmp_path, monkeypatch):
    drafts = tmp_path / 'drafts'
    folder = design(world)
    write_kit(folder, {'format': 1, 'helmet': {'shell': BLUE}})
    monkeypatch.setattr('overtime_roster.app.design_ctl.folder_of', lambda name: folder)
    assert call(world, 'newjersey_open', 'design') == {'ok': True}
    wait(world, lambda v: v['state'] == 'pick')
    assert view(world, 'newjersey')['kit'] == {'colours': {'helmet': {'shell': BLUE}}, 'places': False, 'note': ''}
    ident = target(world)['id']
    call(world, 'newjersey_gear', 'swap', ident, BOSTON)
    got = wait(world, lambda v: (v['gear'] or {}).get('now'))
    assert got['gear']['now']['gloves']['main'] == '#6B141A'
    call(world, 'newjersey_swap_check', ident, BOSTON, {'helmet': {'shell': BLUE}})
    ready = wait(world, lambda v: v['state'] == 'ready')
    assert ready['plan']['more'] == ['Gloves and helmet colours'] and len(ready['plan']['says']) == 3
    assert not drafts.exists()


def wait(app, when):
    import time
    for _try in range(400):
        got = view(app, 'newjersey')
        if when(got):
            return got
        time.sleep(.02)
    raise AssertionError(view(app, 'newjersey'))


# --- a helmet logo of another size --------------------------------------------------------------------------------------
def test_a_helmet_logo_of_another_size_is_left_out_of_a_swap(monkeypatch):
    rows = {'a/helmet': (8, 8), 'a/jersey': (16, 16), 'a/font': (8, 8), 'a/pant': (16, 16)}
    monkeypatch.setattr(E.suite_texture, 'slot_row', lambda _r, _i, slot_, _k: dict(zip(('w', 'h'), rows[slot_]), slices=1, fmt='bc7'))
    monkeypatch.setattr(E.suite_texture, 'can_write', lambda *a: True)
    monkeypatch.setattr(E, '_label', lambda slot_: slot_[2:])
    items = {what: {'slot': slot_, 'row': {'w': 16, 'h': 16, 'slices': 1}, 'layers': {0: 'x'}, 'changed': True}
             for what, slot_ in (('helmetlogo_0_color', 'a/helmet'), ('jersey_color', 'a/jersey'), ('font_color', 'a/font'))}
    have = {'helmetlogo_0_color': 'a/helmet', 'jersey_color': 'a/jersey', 'font_color': 'a/font'}
    game_, odd = {'root': '', 'index': None, 'key': ''}, []
    writes = E._writes(game_, {'items': items}, have, set(), odd)[0]
    assert [w['slot'] for w in writes] == ['a/jersey'] and odd == ['font', 'helmet']
    with pytest.raises(E.SuiteError, match='another size'):              # a new jersey keeps the rule
        E._writes(game_, {'items': items}, have, set())
    items['pant_color'] = {**items['jersey_color'], 'slot': 'a/pant', 'row': {'w': 8, 'h': 8, 'slices': 1}}
    have['pant_color'] = 'a/pant'
    with pytest.raises(E.SuiteError, match='another size'):              # pants still must fit
        E._writes(game_, {'items': items}, have, set(), [])


# --- the real places step on a made-up stamp ------------------------------------------------------------------------------
def test_the_places_box_off_and_no_places_in_the_kit_add_no_step(world):
    folder = design(world)
    write_kit(folder, {'format': 1, 'places': {'nameDown': 4}})
    assert swap(world, None, folder, places=False)['more'] == []
    write_kit(folder, {'format': 1})
    assert swap(world, None, folder, places=True)['more'] == []


def test_a_kit_with_the_closer_keys_and_its_sheet(tmp_path):
    write_kit(str(tmp_path), {'format': 1, 'places': {'nameCloser': 0.1, 'sheet': kit.SHEET}})
    assert kit.read(tmp_path)[1] == ''


def test_the_two_backups_of_the_places_fold_into_the_one_line(tmp_path):
    kit.save(str(tmp_path), {'steps': [{'step': 'places', 'dir': 'places', 'also': 'sheet'}], 'roster': '', 'back': None})
    rows = [{'id': name, 'why': '', 'problem': '', 'can': True} for name in ('places', 'sheet', 'pictures', 'other')]
    got = kit.one_line(rows, {'pictures': str(tmp_path)})
    assert [r['id'] for r in got] == ['pictures', 'other'] and got[0]['kit']


def test_the_lettering_sheet_of_the_places_is_not_written_twice():
    more = {'more': [{'step': 'places', 'planned': {'font': {'slot': 'a/font'}}}]}
    assert E._without_sheet([{'slot': 'a/font'}, {'slot': 'a/jersey'}], more) == [{'slot': 'a/jersey'}]


def test_a_swap_with_colours_and_its_restore_do_not_read_the_game_again(world, monkeypatch):
    """Reading the game takes about half a minute; a swap knows what it moved. The index it keeps is the one a new read
    would give."""
    plan = swap(world, COLOURS)
    built, read_again = [], suite_gen4b.build_index
    monkeypatch.setattr(suite_gen4b, 'build_index', lambda *a, **k: built.append(a) or read_again(*a, **k))

    def held_is_fresh():
        held, key = world['part']._index_mem, world['part']._index_mem_key
        assert key == suite_gen4b.index_key(world['root'])
        assert held == read_again(world['root'])
    add(world, plan)
    assert world['ctl'].status['tone'] == 'good', world['ctl'].status
    assert built == []
    held_is_fresh()
    restore(world)
    assert world['ctl'].status['tone'] == 'good', world['ctl'].status
    assert built == []
    held_is_fresh()
