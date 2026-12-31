"""Add as a new jersey (suite_newjersey.py): a made-up game, roster and design. No game data here."""
import json
import os
import shutil
import time
from types import SimpleNamespace

import pytest

import fake_gen4b
import nhl24_core as core
from nhl24_core import jerseys
from overtime_roster.app import (design_folder, paths, procs, suite_bc, suite_engine, suite_gen4b, suite_image, suite_jerseys,
                                 suite_keep, suite_newjersey, suite_t3db, suite_texthumb, suite_texture)
from test_suite_jerseys import BOSTON, MINE, ROOT, UTAH, Roster, database, row
from test_suite_tab import G1, call, make_app, make_build_root, settle, tree_hashes, view  # noqa: F401

SIDE = 16
SOURCE, TARGET, OTHER_MAKE = 'nhl/boston/adidas/home', 'nhl/boston/adidas/eighteen', 'nhl/arizona/rbk/five'
NINETEEN = 'nhl/boston/adidas/nineteen'
FORMATS = {'jersey_color': ('bc7', 66, 16), 'jersey_base_color': ('bc7', 66, 16), 'pant_color': ('bc1', 0, 8),
           'jersey_normal': ('bc1', 0, 8)}
LOOK = 18                                                                                   # "eighteen" in the list


def slot(folder, what):
    _league, team, make, look = folder.split('/')
    garment, _, rest = what.partition('_')
    return f'{ROOT}{folder}/{garment}_{make}_{team}_{look}_{rest}'


def cloth(x, y, shift):
    """Regions that change inside blocks, under colours that change another way: the hard case for a shared block."""
    region = (0, 3, 5, 7)[(x // 3 + y // 5 + shift) % 4]
    return ((x * 37 + shift * 60) % 256, (y * 53) % 256, ((x + y) * 19) % 256, round(region * 255 / 7))


def picture(shift, alpha=None):
    out = bytearray()
    for y in range(SIDE):
        for x in range(SIDE):
            r, g, b, a = cloth(x, y, shift)
            out += bytes((r, g, b, a if alpha is None else alpha))
    return bytes(out)


def chunk_of(fmt, rgba, mips):
    out, w, h = b'', SIDE, SIDE
    for _mip in range(mips):
        out += suite_bc.encode_image(fmt, rgba, w, h)
        rgba, w, h = suite_image.halve(rgba, w, h)
    return out


def logo(folder, n):
    _league, team, make, look = folder.split('/')
    return f'{ROOT}{folder}/branding_jersey_{make}_{team}_{look}_{n}_color'


def game_root(tmp_path, folders, base_fmt='bc7', shared=None, logos=None):
    """A game folder with these jerseys, each the four pictures of FORMATS with three mips. `shared`: (slot, slot) whose
    pictures are one chunk. `logos`: {folder: [(n, side)]}, logo pictures of one mip."""
    formats = {**FORMATS, 'jersey_base_color': (base_fmt, 66 if base_fmt == 'bc7' else 0, 16)}
    names, res, chunks, guids = [], [], [], {}
    for folder, sides in (logos or {}).items():
        for n, side in sides:
            guid = G1[:-2] + f'{len(names) + 0x80:02x}'
            names.append(logo(folder, n))
            res.append(fake_gen4b.texture_res(w=side, h=side, slices=1, mips=1, fmt_byte=0, block_bytes=8, chunk_guid=guid))
            chunks.append((guid, suite_bc.encode_image('bc1', bytes((40 * n, 90, 20 + side, 255)) * (side * side), side, side)))
    for n, (folder, shift) in enumerate(folders):
        for what, (fmt, byte, block) in formats.items():
            name = slot(folder, what)
            guid = guids[name] = G1[:-2] + f'{len(names):02x}'
            if shared and name == shared[0]:
                guid = guids[shared[1]]
            data = chunk_of(fmt, picture(shift, None if what == 'jersey_base_color' else 255), 3)
            names.append(name)
            res.append(fake_gen4b.texture_res(w=SIDE, h=SIDE, slices=1, mips=3, fmt_byte=byte, block_bytes=block, chunk_guid=guid))
            chunks.append((guid, data))
    unique = dict(chunks)
    manifest = fake_gen4b.manifest_bytes(
        ebx=[], res=[{'name': name, 'original_size': len(one), 'type': 5} for name, one in zip(names, res)],
        chunks=[{'guid': guid, 'logical_offset': 0, 'logical_size': len(data)} for guid, data in unique.items()])
    cas, entries = bytearray(), []
    for part in (manifest, *map(fake_gen4b.stored_blocks, res), *map(fake_gen4b.stored_blocks, unique.values())):
        entries.append({'patch': 0, 'catalog': 1, 'cas': 0, 'offset': len(cas), 'size': len(part)})
        cas += part
    return make_build_root(fake_gen4b.build_root(tmp_path / 'root', update=True, patch_layer=True, data_cas=bytes(cas),
                                                 data_toc=fake_gen4b.toc_bytes(bundles=[{'entries': entries}])))


class UndoRoster(Roster):
    """Roster with the real one's edit ids, Undo and Redo."""

    def __init__(self, rows):
        super().__init__(rows)
        self.steps, self.redone, self.next = [], [], 1

    def _edit(self, work, *args, **how):
        before = bytes(self._db)
        made = super()._edit(work, *args, **how)
        if made['changed']:
            made['edit_id'] = self.next
            self.steps.append((self.next, before, bytes(self._db)))
            self.redone, self.next = [], self.next + 1
        return made

    def edits(self):
        return [{'id': step[0]} for step in reversed(self.steps)]

    def undo(self):
        step = self.steps.pop()
        self._db[:] = step[1]
        self.redone.append(step)

    def redo(self):
        step = self.redone.pop()
        self._db[:] = step[2]
        self.steps.append(step)


class Session:
    def __init__(self, folder, rows=MINE, name='My roster'):
        os.makedirs(folder, exist_ok=True)
        self.folder, self.name, self.roster = str(folder), name, UndoRoster(rows)
        self.saved = bytes(self.roster._db)

    def edit(self, work, tab='', team=None):
        return work(self.roster)

    def undo(self):
        self.roster.undo()

    def redo(self):
        self.roster.redo()

    @property
    def dirty(self):
        return bytes(self.roster._db) != self.saved


def make(tmp_path, monkeypatch, make_app, *, folders=None, rows=MINE, game=None, **kw):  # noqa: F811
    folders = folders or [(SOURCE, 0), (TARGET, 1), (OTHER_MAKE, 2)]
    app = make_app(game_root(tmp_path, folders, **kw))
    ctl, part = app['ctl'], app['part']

    def edit(work, team=None, tab=None, slices=(), in_job=False):
        if ctl.busy and not in_job:
            return {'error': 'busy'}
        try:
            return ctl.session.edit(work, tab, team)
        except core.EditError as err:
            return {'error': str(err)}
    monkeypatch.setattr(ctl, 'edit', edit)
    monkeypatch.setattr(ctl, 'edited', lambda *a: None)
    monkeypatch.setattr(part, '_ensure_oodle_job', lambda: {'ok': True})
    db = database(game or rows)
    monkeypatch.setattr(suite_t3db, 'read_game_db', lambda *a, **k: db)
    ctl.session = Session(tmp_path / 'RosterCustom1', rows)
    app['session'] = ctl.session
    return app


@pytest.fixture
def app(tmp_path, monkeypatch, make_app):  # noqa: F811
    app = make(tmp_path, monkeypatch, make_app)
    yield app
    app['ctl'].session = None
    suite_texthumb.set_source(None)


def read(app):
    assert call(app, 'suite_jerseys_read') == {'ok': True}
    settle(app['ctl'])


def design(app, *, source=SOURCE, whats=('jersey_color', 'jersey_base_color', 'pant_color'), paint=('jersey_color', 'jersey_base_color')):
    """A design folder of `source`, with the pictures of `paint` repainted (their alpha solid)."""
    game = app['part'].jersey_game
    rows = [suite_texture.slot_row(game['root'], game['index'], slot(source, what), game['key']) for what in whats]
    folder = app['tmp'] / 'design'
    design_folder.save_folder(game['root'], game['index'], rows, str(folder), app['part'].ctl.parts['design']._version(),
                              include_maps=True)
    for what in paint:
        name = slot(source, what).rsplit('/', 1)[1] + '.png'
        (folder / name).write_bytes(suite_image.write_png(SIDE, SIDE, picture(3, 255)))
    return str(folder)


def free(app, **kw):
    return suite_newjersey.list_free(app['part'], **kw)


def pick(app, folder=TARGET):
    return next(one for one in free(app) if one['slot'] == slot(folder, 'jersey_color'))


def planned(app, team=BOSTON, **kw):
    got = suite_newjersey.plan(app['part'], design(app, **kw), pick(app)['id'], team, 'Winter Classic')
    assert 'error' not in got, got
    return got


def add(app, plan):
    assert suite_newjersey.apply(app['part'], plan) is None
    settle(app['ctl'])


def take_back(app):
    ident = changes(app)[0]['id']
    assert suite_newjersey.undo(app['part'], ident) is None, app['ctl'].status
    settle(app['ctl'])


def changes(app):
    for _try in range(200):
        rows = view(app, 'suite_mods')['changes']
        if not any(r['checking'] for r in rows):
            return rows
        time.sleep(.02)
    raise AssertionError('the look at the files did not end')


def entry_of(app, team=BOSTON):
    return next((e for e in jerseys.entries(app['session'].roster.jersey_lists())
                 if e['team'] == team and (e['era'], e['folder']) == (2, LOOK)), None)


def mips(app, name):
    """(format, [(width, rgba, stored mip)]) of a picture as the game has it now."""
    root = app['root']
    data = suite_texture.read_slot(root, suite_gen4b.build_index(root), name)
    res, out, at = data['res'], [], 0
    for i, size in enumerate(res.mip_sizes):
        w = res.width >> i
        raw = data['chunk'][at:at + size]
        out.append((w, suite_bc.decode_image(data['fmt'], raw, w, w), raw))
        at += size
    return data['fmt'], out


def regions(rgba):
    return [suite_bc.region(a) for a in rgba[3::4]]


def test_the_free_jerseys(app):
    read(app)
    got = {one['slot']: one for one in free(app)}
    assert set(got) == {slot(TARGET, 'jersey_color'), slot(OTHER_MAKE, 'jersey_color')}      # home is on the team's list
    one = got[slot(TARGET, 'jersey_color')]
    assert one['team_name'] == 'Boston Bruins' and one['why'] == ''
    why = {o['slot']: o['why'] for o in free(app, design=design(app))}
    assert why[slot(TARGET, 'jersey_color')] == '' and 'cut differently' in why[slot(OTHER_MAKE, 'jersey_color')]


def test_the_plan_changes_nothing_and_says_what_will(app):
    read(app)
    folder, one = design(app), pick(app)
    before, mine = tree_hashes(app['root']), bytes(app['session'].roster._db)
    got = suite_newjersey.plan(app['part'], folder, one['id'], BOSTON, '  Winter   Classic ')
    assert tree_hashes(app['root']) == before and bytes(app['session'].roster._db) == mine
    assert got['name'] == 'Winter Classic' and got['team_name'] == 'Boston Bruins'
    assert [(w['slot'], w['keeps_alpha'], w['changed']) for w in got['writes']] == [
        (slot(TARGET, 'jersey_base_color'), True, True), (slot(TARGET, 'jersey_color'), False, True),
        (slot(TARGET, 'pant_color'), False, False)]
    assert suite_newjersey.MSG_OWN_LIST in got['notes']


def test_added_seen_in_the_roster_and_listed_once(app):
    read(app)
    target = slot(TARGET, 'jersey_color')
    old = mips(app, target)[1][0][1]
    add(app, planned(app))
    assert app['ctl'].status['tone'] == 'good' and suite_newjersey.MSG_OWN_LIST in app['ctl'].status['text']
    assert entry_of(app) and app['session'].dirty
    assert mips(app, target)[1][0][1] != old
    assert [r['label'] for r in changes(app)] == ['New jersey: Winter Classic (Boston Bruins)']
    assert 'off the Boston Bruins in the roster My roster' in changes(app)[0]['new_jersey']
    assert slot(TARGET, 'jersey_color') not in {o['slot'] for o in free(app)}                # it is on the list now
    tiles = [j for g in view(app, 'suite_jerseys')['groups'] for j in g['jerseys'] if j['status'] == 'own']
    assert [j['slot'] for j in tiles] == [target]


def test_taken_back_every_byte_as_before(app):
    read(app)
    before, mine = tree_hashes(app['root']), bytes(app['session'].roster._db)
    add(app, planned(app))
    assert tree_hashes(app['root']) != before
    take_back(app)
    assert app['ctl'].status['tone'] == 'good', app['ctl'].status
    assert tree_hashes(app['root']) == before and bytes(app['session'].roster._db) == mine and changes(app) == []
    assert [o['why'] for o in free(app) if o['slot'] == slot(TARGET, 'jersey_color')] == ['']      # free again


def test_restore_in_your_changes_does_both_halves(app):
    read(app)
    before, mine = tree_hashes(app['root']), bytes(app['session'].roster._db)
    add(app, planned(app))
    asked = app['api'].suite_change_restore(changes(app)[0]['id'])
    assert 'asked' in asked, asked
    app['api'].answer(asked['asked'], 'go')
    settle(app['ctl'])
    assert tree_hashes(app['root']) == before and bytes(app['session'].roster._db) == mine


def test_after_another_roster_edit_only_its_own_jersey_goes(app):
    read(app)
    before = tree_hashes(app['root'])
    add(app, planned(app))
    roster = app['session'].roster
    roster.add_jersey(UTAH, 2, 2, LOOK)                                  # the player goes on editing
    take_back(app)
    assert tree_hashes(app['root']) == before and entry_of(app) is None and entry_of(app, UTAH)


def test_after_a_save_and_a_restart_the_jersey_still_comes_off(app):
    read(app)
    mine = bytes(app['session'].roster._db)
    add(app, planned(app))
    app['session'].saved = bytes(app['session'].roster._db)              # the player pressed Save
    app['part']._new_jersey_edits.clear()                                # no edit to step back to
    take_back(app)
    assert bytes(app['session'].roster._db) == mine and 'Press Save' in app['ctl'].status['text']


def test_another_roster_open_is_refused(app, tmp_path):
    read(app)
    add(app, planned(app))
    after, ident = tree_hashes(app['root']), changes(app)[0]['id']
    app['ctl'].session = Session(tmp_path / 'RosterCustom2')
    assert 'Open the roster My roster first' in suite_newjersey.undo(app['part'], ident)['error']
    assert tree_hashes(app['root']) == after
    os.rmdir(app['session'].folder)                                      # that roster is gone: the pictures still come back
    take_back(app)
    assert tree_hashes(app['root']) != after and changes(app) == []


def test_a_restore_that_cannot_happen_leaves_both_halves(app, monkeypatch):
    read(app)
    add(app, planned(app))
    after, mine = tree_hashes(app['root']), bytes(app['session'].roster._db)

    def no(*a, **k):
        raise suite_newjersey.SuiteError('Not now.', 'undo_conflict')
    monkeypatch.setattr(suite_newjersey.suite_restore, 'restore', no)
    for forget in (False, True):
        if forget:
            app['part']._new_jersey_edits.clear()
        assert suite_newjersey.undo(app['part'], changes(app)[0]['id']) is None
        settle(app['ctl'])
        assert app['ctl'].status['text'] == 'Not now.'
        assert tree_hashes(app['root']) == after and bytes(app['session'].roster._db) == mine


def test_the_game_running_refuses_both_ways(app, monkeypatch):
    read(app)
    plan, before, mine = planned(app), tree_hashes(app['root']), bytes(app['session'].roster._db)
    monkeypatch.setattr(procs, 'processes', lambda: [(1, 'nhl24.exe')])
    assert suite_newjersey.apply(app['part'], plan) == {'error': suite_engine.MSG_GAME_RUNNING}
    assert tree_hashes(app['root']) == before and bytes(app['session'].roster._db) == mine
    monkeypatch.setattr(procs, 'processes', lambda: [])
    add(app, plan)
    after, ident = tree_hashes(app['root']), changes(app)[0]['id']
    monkeypatch.setattr(procs, 'processes', lambda: [(1, 'nhl24.exe')])
    assert suite_newjersey.undo(app['part'], ident) == {'error': suite_engine.MSG_GAME_RUNNING}
    assert tree_hashes(app['root']) == after and entry_of(app)


def test_a_jersey_with_one_sheet_takes_the_sheet_with_logos_only(app):
    read(app)
    files, folder = app['part'].jersey_game['files'], f'{ROOT}{TARGET}/'
    files[folder] = [n for n in files[folder] if not n.endswith('_base_color')]             # an older kind of jersey
    base = slot(TARGET, 'jersey_base_color')
    before = mips(app, base)
    assert {o['slot']: o['why'] for o in free(app, design=design(app))}[slot(TARGET, 'jersey_color')] == ''
    shutil.rmtree(app['tmp'] / 'design')
    plan = planned(app)
    assert [w['slot'] for w in plan['writes']] == [slot(TARGET, 'jersey_color'), slot(TARGET, 'pant_color')]
    assert suite_newjersey.MSG_ONE_SHEET in plan['warnings']
    add(app, plan)
    assert entry_of(app) and mips(app, base) == before


def test_another_make_is_refused(app):
    read(app)
    before = tree_hashes(app['root'])
    got = suite_newjersey.plan(app['part'], design(app), pick(app, OTHER_MAKE)['id'], BOSTON, 'Mine')
    assert got == {'error': suite_newjersey.MSG_MAKES.format(a='Adidas', b='Reebok')}
    assert tree_hashes(app['root']) == before


def test_a_design_with_nothing_changed_and_a_nameless_one_are_refused(app):
    read(app)
    folder = design(app, paint=())
    assert suite_newjersey.plan(app['part'], folder, pick(app)['id'], BOSTON, 'Mine') == {'error': suite_newjersey.MSG_NO_CHANGE}
    assert suite_newjersey.plan(app['part'], folder, pick(app)['id'], BOSTON, '  ') == {'error': suite_newjersey.MSG_NAME}


def test_a_design_changed_after_the_plan_writes_nothing(app):
    read(app)
    plan, before = planned(app), tree_hashes(app['root'])
    with open(plan['writes'][0]['layers'][0], 'wb') as f:
        f.write(suite_image.write_png(SIDE, SIDE, picture(1, 255)))
    assert suite_newjersey.apply(app['part'], plan) == {'error': suite_newjersey.MSG_PLAN_OLD}
    assert tree_hashes(app['root']) == before


def test_a_shared_picture_is_refused(tmp_path, monkeypatch, make_app):  # noqa: F811
    app = make(tmp_path, monkeypatch, make_app, shared=(slot(TARGET, 'jersey_color'), slot(SOURCE, 'jersey_color')))
    read(app)
    got = suite_newjersey.plan(app['part'], design(app), pick(app)['id'], BOSTON, 'Mine')
    assert got == {'error': suite_newjersey.MSG_SHARED}


@pytest.mark.parametrize('base_fmt', ['bc7', 'bc3'])
def test_the_cloth_map_stays_the_targets_own(tmp_path, monkeypatch, make_app, base_fmt):  # noqa: F811
    app = make(tmp_path, monkeypatch, make_app, base_fmt=base_fmt)
    read(app)
    base, plain = slot(TARGET, 'jersey_base_color'), slot(TARGET, 'jersey_color')
    before = mips(app, base)[1]
    add(app, planned(app))
    after = mips(app, base)[1]
    assert len(after) == 3
    for (w, old, raw_old), (_w, new, raw_new) in zip(before, after):
        assert old[0::4] != new[0::4], w                                  # the colours are the design's
        assert regions(new) == regions(old), w                            # every pixel keeps its region
        if base_fmt == 'bc3':                                             # and here the very bytes
            assert [raw_new[i:i + 8] for i in range(0, len(raw_new), 16)] == [raw_old[i:i + 8] for i in range(0, len(raw_old), 16)]
    assert min(mips(app, plain)[1][0][1][3::4]) >= 254                    # a picture with logos is written as it is


def test_putting_it_in_again_keeps_the_cloth_map(app):
    read(app)
    base = slot(TARGET, 'jersey_base_color')
    before = regions(mips(app, base)[1][0][1])
    add(app, planned(app))
    recipe = suite_keep.recipe_of(suite_keep.live(app['root'])['entries'][-1])
    assert recipe['pictures'][base]['keep_alpha'] and recipe['new_jersey']['look'] == LOOK
    take_back(app)
    assert suite_keep.again(app['root'], recipe, get_index=lambda: suite_gen4b.build_index(app['root']))
    assert regions(mips(app, base)[1][0][1]) == before


def test_a_block_the_plain_encoder_gets_wrong_still_keeps_its_regions():
    """One block with all eight regions and unrelated colours."""
    old_pixels = bytes(v for i in range(16) for v in (10, 20, 30, suite_bc.region(0) + round((i % 8) * 255 / 7)))
    old = suite_bc._encode_bc7_mode4([(10, 20, 30, 0)] * 16, [i % 8 for i in range(16)])
    assert regions(suite_bc.decode_block('bc7', old)) == regions(old_pixels) == [i % 8 for i in range(16)]
    rgba = bytes(v for i in range(16) for v in ((i * 97) % 256, 255 - i * 16, (i * 41) % 256, 255))
    new = suite_bc.encode_keeping_alpha('bc7', rgba, old, 4, 4)
    offset = suite_bc.tiled_block_offset(0, 0, 4, 4, 16)
    assert regions(suite_bc.decode_block('bc7', new[offset:offset + 16])) == [i % 8 for i in range(16)]


@pytest.mark.parametrize('how', ['refused', 'broke'])
def test_the_second_half_failing_takes_the_first_back(app, monkeypatch, how):
    read(app)
    plan, before, mine = planned(app), tree_hashes(app['root']), bytes(app['session'].roster._db)

    def fail(*a, **k):
        if how == 'broke':
            raise KeyError('boom')
        return {'error': 'The list is full.'}
    monkeypatch.setattr(app['part'], '_give_jersey', fail)
    assert suite_newjersey.apply(app['part'], plan) is None
    settle(app['ctl'])
    assert app['ctl'].status['tone'] == 'bad' and 'taken back' in app['ctl'].status['text']
    assert tree_hashes(app['root']) == before and bytes(app['session'].roster._db) == mine
    assert changes(app) == [] and not app['part'].jersey_writing


def test_a_step_after_the_roster_edit_failing_takes_both_back(app, monkeypatch):
    read(app)
    plan, before, mine = planned(app), tree_hashes(app['root']), bytes(app['session'].roster._db)

    def fail(*a, **k):
        raise OSError('settings.json is held')
    monkeypatch.setattr(app['ctl'], 'remember', fail)                    # after the jersey is on the team
    assert suite_newjersey.apply(app['part'], plan) is None
    settle(app['ctl'])
    assert app['ctl'].status['text'] == 'The jersey could not be put on the team. The pictures were taken back.'
    assert tree_hashes(app['root']) == before and bytes(app['session'].roster._db) == mine


def another_picture(app, name, shift):
    """A change of another picture after the jersey, as the Textures page makes one."""
    path = app['tmp'] / f'other{shift}.png'
    path.write_bytes(suite_image.write_png(SIDE, SIDE, picture(shift, 255)))
    suite_texture.apply_textures(app['root'], paths.app_path(paths.BACKUPS, 'suite'), None, [(name, str(path))],
                                 mod=suite_keep.for_textures([(name, {'source': str(path)})]))
    app['part']._refresh_after_write()


def test_with_a_newer_change_of_another_picture_that_one_stays(app):
    read(app)
    target, other = slot(TARGET, 'jersey_color'), slot(OTHER_MAKE, 'jersey_color')
    old, mine = mips(app, target)[1][0][2], bytes(app['session'].roster._db)
    add(app, planned(app))
    another_picture(app, other, 5)
    newer = mips(app, other)[1][0][2]
    ident = changes(app)[1]['id']
    assert suite_newjersey.undo(app['part'], ident) is None
    settle(app['ctl'])
    assert app['ctl'].status['tone'] == 'good', app['ctl'].status
    assert mips(app, target)[1][0][2] == old and mips(app, other)[1][0][2] == newer
    assert bytes(app['session'].roster._db) == mine and len(changes(app)) == 1


def test_a_newer_change_of_all_its_pictures_refuses_and_keeps_the_jersey(app):
    read(app)
    add(app, planned(app))
    ident = changes(app)[0]['id']
    for n, what in enumerate(('jersey_color', 'jersey_base_color', 'pant_color')):
        another_picture(app, slot(TARGET, what), 5 + n)
    after, mine = tree_hashes(app['root']), bytes(app['session'].roster._db)
    assert suite_newjersey.undo(app['part'], ident) is None
    settle(app['ctl'])
    assert app['ctl'].status['tone'] == 'bad' and 'newer change' in app['ctl'].status['text'], app['ctl'].status
    assert tree_hashes(app['root']) == after and bytes(app['session'].roster._db) == mine


def test_with_a_mod_package_installed(tmp_path, monkeypatch, make_app):  # noqa: F811
    # the package brought the "nineteen" jersey and put it on the team: its list, not the roster's, has it
    app = make(tmp_path, monkeypatch, make_app, folders=[(SOURCE, 0), (TARGET, 1), (NINETEEN, 2)],
               game=MINE + [row(BOSTON, 5, 2, 19)])
    state = paths.app_path(paths.BACKUPS, 'mods')
    os.makedirs(os.path.join(state, 'one'), exist_ok=True)
    with open(os.path.join(state, 'one', 'state.json'), 'w', encoding='utf-8') as f:
        json.dump({'root': str(app['root']), 'status': 'installed', 'started': time.time() - 60}, f)
    assert suite_engine.mods_installed_state(app['root']) == 'installed'
    read(app)
    assert [o['slot'] for o in free(app)] == [slot(TARGET, 'jersey_color')]
    before = tree_hashes(app['root'])
    add(app, planned(app))
    assert app['ctl'].status['tone'] == 'good' and entry_of(app)
    take_back(app)
    assert tree_hashes(app['root']) == before and entry_of(app) is None


def test_a_jersey_with_your_pictures_is_not_free(app):
    read(app)
    add(app, planned(app))
    app['ctl'].session = Session(app['tmp'] / 'RosterCustom2')            # a roster that was never given it
    assert [o['why'] for o in free(app) if o['slot'] == slot(TARGET, 'jersey_color')] == [suite_newjersey.MSG_FILLED]


def save_as_new(app, tmp_path, name='My new roster'):
    """The player saves the open roster as a new one: the session goes on in the new folder, the old one stays without the jersey."""
    session = app['session']
    session.folder, session.name = str(tmp_path / 'RosterCustom3'), name
    os.makedirs(session.folder, exist_ok=True)
    session.saved = bytes(session.roster._db)


def test_after_save_as_a_new_roster_the_jersey_comes_off_the_new_one(app, tmp_path):
    read(app)
    before, mine = tree_hashes(app['root']), bytes(app['session'].roster._db)
    add(app, planned(app))
    save_as_new(app, tmp_path)
    assert 'off the Boston Bruins in the roster My new roster' in changes(app)[0]['new_jersey']
    take_back(app)
    assert app['ctl'].status['tone'] == 'good', app['ctl'].status
    assert tree_hashes(app['root']) == before and bytes(app['session'].roster._db) == mine and entry_of(app) is None


def test_after_save_as_and_a_restart_the_open_roster_with_the_jersey_is_used(app, tmp_path):
    read(app)
    before, mine = tree_hashes(app['root']), bytes(app['session'].roster._db)
    add(app, planned(app))
    save_as_new(app, tmp_path)
    app['part']._new_jersey_edits.clear()                                # a restart: only the open roster tells
    assert 'in the roster My new roster' in changes(app)[0]['new_jersey']
    take_back(app)
    assert tree_hashes(app['root']) == before and bytes(app['session'].roster._db) == mine and entry_of(app) is None


def test_after_save_as_the_old_roster_open_is_refused_and_names_the_new_one(app, tmp_path):
    read(app)
    add(app, planned(app))
    old = app['session'].folder
    save_as_new(app, tmp_path)
    after, ident = tree_hashes(app['root']), changes(app)[0]['id']
    app['ctl'].session = Session(old)                                     # the old roster, opened again: it never had the jersey
    assert 'Open the roster My new roster first' in suite_newjersey.undo(app['part'], ident)['error']
    assert tree_hashes(app['root']) == after


def test_after_save_as_a_restore_that_cannot_happen_leaves_both_halves(app, tmp_path, monkeypatch):
    read(app)
    add(app, planned(app))
    save_as_new(app, tmp_path)
    after, mine = tree_hashes(app['root']), bytes(app['session'].roster._db)

    def no(*a, **k):
        raise suite_newjersey.SuiteError('Not now.', 'undo_conflict')
    monkeypatch.setattr(suite_newjersey.suite_restore, 'restore', no)
    for forget in (False, True):
        if forget:
            app['part']._new_jersey_edits.clear()
        assert suite_newjersey.undo(app['part'], changes(app)[0]['id']) is None
        settle(app['ctl'])
        assert app['ctl'].status['text'] == 'Not now.'
        assert tree_hashes(app['root']) == after and bytes(app['session'].roster._db) == mine and entry_of(app)


def logo_design(app, empty=(0,)):
    """A design folder as the Jersey Studio makes one: the jersey repainted, and every logo of its jersey, emptied or the game's own."""
    game, part = app['part'].jersey_game, app['part']
    slots = [slot(SOURCE, 'jersey_color'), slot(SOURCE, 'jersey_base_color')] + sorted(
        s for s in game['files'][f'{ROOT}{SOURCE}/'] if '/branding_' in s)
    rows = [suite_texture.slot_row(game['root'], game['index'], s, game['key']) for s in slots]
    folder = app['tmp'] / 'studio-draft'
    design_folder.save_folder(game['root'], game['index'], rows, str(folder), part.ctl.parts['design']._version())
    for what in ('jersey_color', 'jersey_base_color'):
        (folder / (slot(SOURCE, what).rsplit('/', 1)[1] + '.png')).write_bytes(suite_image.write_png(SIDE, SIDE, picture(3, 255)))
    for n in empty:
        side = next(r['w'] for r in rows if r['slot'] == logo(SOURCE, n))
        (folder / (logo(SOURCE, n).rsplit('/', 1)[1] + '.png')).write_bytes(suite_image.write_png(side, side, bytes(side * side * 4)))
    return str(folder)


def logo_plan(app, folder):
    return suite_newjersey.plan(app['part'], folder, pick(app)['id'], BOSTON, 'Winter Classic')


def test_every_logo_of_the_design_goes_onto_the_new_jersey(tmp_path, monkeypatch, make_app):  # noqa: F811
    app = make(tmp_path, monkeypatch, make_app, logos={SOURCE: [(0, 8), (1, 8)], TARGET: [(0, 8), (1, 8)]})
    read(app)
    plan = logo_plan(app, logo_design(app))
    assert 'error' not in plan, plan
    assert {w['slot'] for w in plan['writes']} >= {logo(TARGET, 0), logo(TARGET, 1)} and plan['warnings'] == []
    add(app, plan)
    assert mips(app, logo(TARGET, 1))[1][0][2] == mips(app, logo(SOURCE, 1))[1][0][2], 'the logo that was looked at'
    emptied = bytearray(mips(app, logo(TARGET, 0))[1][0][1])
    del emptied[3::4]
    assert not any(emptied), 'the logo the design took off'


def test_logos_of_another_size_or_place_are_said_and_do_not_stop_it(tmp_path, monkeypatch, make_app):  # noqa: F811
    app = make(tmp_path, monkeypatch, make_app, logos={SOURCE: [(0, 8), (1, 8), (2, 8)], TARGET: [(0, 8), (1, 4), (3, 8)]})
    read(app)
    folder = logo_design(app)
    assert [o['why'] for o in free(app, design=folder) if o['slot'] == slot(TARGET, 'jersey_color')] == ['']
    plan = logo_plan(app, folder)
    assert 'error' not in plan, plan
    assert logo(TARGET, 0) in {w['slot'] for w in plan['writes']} and logo(TARGET, 1) not in {w['slot'] for w in plan['writes']}
    said = ' '.join(plan['warnings'])
    assert 'Jersey logo 2' in said and 'Jersey logo 3' in said and 'Jersey logo 4' in said, plan['warnings']


def test_logos_in_other_places_are_said(tmp_path, monkeypatch, make_app):  # noqa: F811
    from overtime_roster.app import suite_stamp
    app = make(tmp_path, monkeypatch, make_app, logos={SOURCE: [(0, 8)], TARGET: [(0, 8)]})
    read(app)
    stamps = {SOURCE: '<jersey><hotspot id="0" type="brand" name="branding0" enable="1" r="0" sx="0.1" sy="0.1" tx="0.5" ty="0.3"/></jersey>',
              TARGET: '<jersey><hotspot id="0" type="brand" name="branding0" enable="1" r="0" sx="0.1" sy="0.1" tx="0.2" ty="0.6"/></jersey>'}
    monkeypatch.setattr(suite_stamp, 'read_spots', lambda index, name, **_k: suite_stamp.parse(
        next(s for f, s in stamps.items() if f'/{f}/' in name).encode()))
    folder = logo_design(app)
    plan = logo_plan(app, folder)
    assert 'error' not in plan and suite_newjersey.MSG_PLACES in plan['warnings'], plan
    stamps[TARGET] = stamps[SOURCE]
    assert suite_newjersey.MSG_PLACES not in logo_plan(app, folder)['warnings']


def test_a_roster_whose_jersey_list_cannot_be_read_does_not_stop_the_list_or_restore(app, monkeypatch):
    """The list of changes and Restore go on when the open roster's jerseys cannot be read: the jersey is taken as not there."""
    read(app)
    add(app, planned(app))
    ident = changes(app)[0]['id']

    def broken():
        raise core.EditError('The jersey list of this roster cannot be read.')
    monkeypatch.setattr(app['session'].roster, 'jersey_lists', broken)
    assert changes(app)[0]['id'] == ident
    suite_newjersey.undo(app['part'], ident)
    settle(app['ctl'])


def test_another_roster_opened_after_the_check_gets_nothing(app, tmp_path):
    """The plan named one roster. With another one open at "Add it to the game", nothing goes into the game or onto either roster."""
    read(app)
    plan, mine = planned(app), app['session']
    other = Session(tmp_path / 'RosterCustom2', name='Other roster')
    app['ctl'].session = other
    before, theirs, ours = tree_hashes(app['root']), bytes(other.roster._db), bytes(mine.roster._db)
    assert suite_newjersey.apply(app['part'], plan) == {'error': suite_newjersey.MSG_PLAN_OLD}
    settle(app['ctl'])
    assert tree_hashes(app['root']) == before and bytes(other.roster._db) == theirs and bytes(mine.roster._db) == ours
