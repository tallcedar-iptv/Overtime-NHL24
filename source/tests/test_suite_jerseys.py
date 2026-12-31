"""Suite, Jerseys: the lists of a made-up game and roster, the choice, the edit and the pictures. No game data here."""
import struct
from types import SimpleNamespace

import pytest

import fake_gen4b
import nhl24_core as core
from nhl24_core import codec, jerseys
from overtime_roster.app import (suite_bc, suite_gen4b, suite_image, suite_jerseys, suite_keep, suite_t3db, suite_texcat, suite_texthumb,
                                 suite_texture)
from test_suite_tab import (G1, _db_bytes, _field, _table, answer, call, make_app, make_build_root, settle, view)  # noqa: F401

COLS = (('mCXg', 10), ('tYnx', 8), ('UuZg', 4), ('cVLR', 2), ('FccT', 7), ('XMjH', 8), ('GDQL', 15), ('Ughr', 1), ('ddOX', 7), ('opkv', 7),
        ('kKYN', 1), ('yFSM', 2))
ROOT = suite_jerseys.ROOT
BOSTON, UTAH, HERSHEY = 3, 23, 48


def row(team, style, kind, folder=0, era=2, order=0, art=None, light=0):
    v = at = 0
    for (_tag, bits), value in zip(COLS, (team - 1, style, kind, era, folder, order, team - 1 if art is None else art, light, folder,
                                          folder, 1, 0)):
        v |= value << at
        at += bits
    return v.to_bytes(12, 'little')


def database(rows, colours=b'\1\0', cap=20):
    at, fields = 0, []
    for tag, bits in COLS:
        fields.append(_field(tag, 3, at, bits))
        at += bits
    names = {BOSTON: 'Boston Bruins', UTAH: 'Arizona Coyotes', HERSHEY: 'Hershey Bears'}
    clubs = [struct.pack('<I', n - 1 << 10 | n - 1) + name.encode().ljust(32, b'\0') for n, name in names.items()]
    return _db_bytes([
        _table('xjgw', fields, rows, cap=cap, row_size=12),
        _table('hHbv', [_field('vfEq', 3, 0, 16)], [colours], cap=4),
        _table('kOtt', [_field('buDa', 3, 0, 10), _field('lOnr', 3, 10, 15), _field('cXHn', 0, 32, 256)], clubs, cap=4, row_size=36)])


MINE = [row(BOSTON, 0, 0), row(BOSTON, 1, 1, 1), row(UTAH, 0, 0), row(UTAH, 1, 1, 1), row(UTAH, 2, 6, 2),
        row(HERSHEY, 0, 0, era=1), row(HERSHEY, 1, 1, 1, era=1)]
NEW = [row(BOSTON, 5, 2, 18), row(BOSTON, 6, 6, 19), row(HERSHEY, 7, 2, 2, era=1)]
GAME = MINE[:4] + MINE[5:] + NEW                                    # Utah's third jersey is gone from the game
SHEETS = ['nhl/boston/adidas/home/jersey_adidas_boston_home_color', 'nhl/boston/adidas/eighteen/jersey_adidas_boston_eighteen_color',
          'nhl/arizona/adidas/home/jersey_adidas_arizona_home_color', 'ahl/hershey/rbk/home/jersey_rbk_hershey_home_color',
          'nhl/boston/adidas/home/jersey_adidas_boston_home_normal', 'nhl/boston/adidas/home/pant_adidas_boston_home_color',
          'nhl/arizona/rbk/five/jersey_rbk_arizona_five_color', 'vanity/special/adidas/two/jersey_adidas_special_two_color']
GUIDS = [G1[:-2] + f'{n:02x}' for n in range(len(SHEETS))]


def game_root(tmp_path):
    """A game folder whose textures are SHEETS, each a red 16 x 16 picture."""
    chunk = suite_bc.encode_image('bc1', bytes((200, 0, 0, 255)) * 256, 16, 16)
    res = [fake_gen4b.texture_res(w=16, h=16, slices=1, mips=1, fmt_byte=0, block_bytes=8, chunk_guid=guid) for guid in GUIDS]
    manifest = fake_gen4b.manifest_bytes(
        ebx=[], res=[{'name': ROOT + name, 'original_size': len(res[0]), 'type': 5} for name in SHEETS],
        chunks=[{'guid': guid, 'logical_offset': 0, 'logical_size': len(chunk)} for guid in GUIDS])
    cas, entries = bytearray(), []
    for part in (manifest, *map(fake_gen4b.stored_blocks, res), *[fake_gen4b.stored_blocks(chunk)] * len(GUIDS)):
        entries.append({'patch': 0, 'catalog': 1, 'cas': 0, 'offset': len(cas), 'size': len(part)})
        cas += part
    return make_build_root(fake_gen4b.build_root(tmp_path / 'root', update=True, patch_layer=True, data_cas=bytes(cas),
                                                 data_toc=fake_gen4b.toc_bytes(bundles=[{'entries': entries}])))


class Roster:
    """What the page needs of an open roster: the real match over a made-up database."""

    def __init__(self, rows, cap=20):
        self._db = bytearray(database(rows, b'\0\0', cap))

    def jersey_lists(self):
        return jerseys.read(self._db)

    def _rewrite(self, tag, rows):
        t = codec.tables(self._db)[tag]
        raw = b''.join(rows).ljust(t.count * t.row_size, b'\0')
        self._db[t.rows:t.rows + len(raw)] = raw
        struct.pack_into('<H', self._db, t.start + 22, len(rows))

    def _edit(self, work, *args, **how):
        message, changes, _ids = work(SimpleNamespace(db=self._db, _rewrite=self._rewrite), *args, **how)
        return {'changed': bool(changes), 'message': message, 'changes': changes}

    def match_jerseys(self, *args, **how):
        return self._edit(jerseys.match, *args, **how)

    def add_jersey(self, *args, **how):
        return self._edit(jerseys.add, *args, **how)

    def remove_jersey(self, *args, **how):
        return self._edit(jerseys.remove, *args, **how)


@pytest.fixture
def page(tmp_path, monkeypatch, make_app):  # noqa: F811
    app = make_app(game_root(tmp_path))
    ctl, part = app['ctl'], app['part']
    edits = []

    def edit(work, team=None, tab=None, slices=(), in_job=False):
        edits.append((team, tab))
        try:
            return work(ctl.session.roster)
        except core.EditError as err:
            return {'error': str(err)}
    monkeypatch.setattr(ctl, 'edit', edit)
    monkeypatch.setattr(part, '_ensure_oodle_job', lambda: {'ok': True})
    monkeypatch.setattr(suite_t3db, 'read_game_db', lambda *a, **k: app['db'])
    app.update(db=database(GAME), edits=edits)
    ctl.session = SimpleNamespace(name='My roster', roster=Roster(MINE))
    yield app
    ctl.session = None
    suite_texthumb.set_source(None)


def read(app, team=BOSTON):
    assert call(app, 'suite_jerseys_read') == {'ok': True}
    settle(app['ctl'])
    call(app, 'suite_jerseys_team', team)
    return view(app, 'suite_jerseys')


def listed(app):
    return [(e['team'], e['style']) for e in jerseys.entries(app['ctl'].session.roster.jersey_lists())]


def tiles(s, status):
    return {j['style']: j for g in s['groups'] for j in g['jerseys'] if j['status'] == status}


def test_nothing_is_read_before_the_player_asks(page, monkeypatch):
    monkeypatch.setattr(suite_t3db, 'read_game_db', lambda *a, **k: pytest.fail('read'))
    call(page, 'suite_page', 'jerseys')
    page['part'].shown()
    s = view(page, 'suite_jerseys')
    assert s['state'] == 'idle' and s['can'] == {'read': True, 'add': False, 'all': False} and s['teams'] == []


def test_a_teams_jerseys_and_what_is_new(page):
    s = read(page)
    assert s['state'] == 'ready' and s['roster'] == 'My roster'
    assert [(t['name'], t['league'], t['new']) for t in s['teams']] == [
        ('Boston Bruins', 'nhl', 2), ('Hershey Bears', 'ahl', 1), ('Utah Mammoth', 'nhl', 0)]
    assert set(tiles(s, 'new')) == {5, 6} and set(tiles(s, 'in')) == {0, 1}
    new = tiles(s, 'new')[5]
    assert (new['title'], new['sub'], new['on'], new['fixed']) == ('Alternate', 'Adidas, style 18', True, False)
    assert new['slot'] == ROOT + SHEETS[1] and new['pic']
    assert tiles(s, 'new')[6]['pic'] == '' == tiles(s, 'new')[6]['slot']          # no such picture in this game
    assert s['total'] == {'new': 3, 'ticked': 3, 'gone': 1} and s['ticked'] == 2
    call(page, 'suite_jerseys_team', UTAH)
    s = view(page, 'suite_jerseys')
    assert set(tiles(s, 'gone')) == {2} and tiles(s, 'in')[0]['pic'] and not s['can']['add'] and s['can']['all']


def test_only_the_ticked_ones_of_the_shown_team_come_in(page):
    read(page)
    call(page, 'suite_jerseys_tick', BOSTON, 6, False)
    s = view(page, 'suite_jerseys')
    assert s['ticked'] == 1 and s['total']['ticked'] == 2 and not tiles(s, 'new')[6]['on']
    assert call(page, 'suite_jerseys_add') == {'ok': True} and page['edits'] == [(BOSTON, 'suite')]
    assert (BOSTON, 5) in listed(page) and not {(BOSTON, 6), (HERSHEY, 7), (UTAH, 2)} & set(listed(page))
    assert page['ctl'].session.roster.jersey_lists()['hHbv'][2] == [b'\1\0']
    s = view(page, 'suite_jerseys')
    assert s['total'] == {'new': 2, 'ticked': 1, 'gone': 0} and not s['can']['add']
    assert call(page, 'suite_jerseys_add') == {'error': 'Nothing is ticked.'}
    assert call(page, 'suite_jerseys_add', True) == {'ok': True}
    assert (HERSHEY, 7) in listed(page) and (BOSTON, 6) not in listed(page)


def test_a_new_home_jersey_cannot_be_unticked(page):
    page['db'] = database(GAME + [row(UTAH, 9, 0, 6)])
    s = read(page)
    assert s['other']['fixed'] == 1
    call(page, 'suite_jerseys_tick', UTAH, 9, False)
    call(page, 'suite_jerseys_team', UTAH)
    s = view(page, 'suite_jerseys')
    assert tiles(s, 'new')[9]['fixed'] and tiles(s, 'new')[9]['on'] and s['ticked'] == 1
    call(page, 'suite_jerseys_team', BOSTON)
    call(page, 'suite_jerseys_add')
    assert (UTAH, 9) in listed(page)


def test_no_new_jerseys(page):
    page['db'] = database(MINE)
    s = read(page)
    assert s['total'] == {'new': 0, 'ticked': 0, 'gone': 0} and not s['can']['add'] and not s['can']['all']
    assert 'no new jersey' in call(page, 'suite_jerseys_add', True)['error'] and page['edits'] == []


def test_without_a_roster_the_games_jerseys_still_show(page):
    page['ctl'].session = None
    s = read(page)
    assert set(tiles(s, 'game')) == {0, 1, 5, 6} and s['roster'] == '' and not s['can']['all']
    assert call(page, 'suite_jerseys_add') == {'error': suite_jerseys.MSG_NO_ROSTER}


def test_another_roster_starts_with_every_tick(page):
    read(page)
    call(page, 'suite_jerseys_tick', BOSTON, 6, False)
    page['part'].roster_changed()
    assert view(page, 'suite_jerseys')['ticked'] == 2


def test_no_game_folder(tmp_path, make_app):  # noqa: F811
    app = make_app(tmp_path / 'nothing')
    assert not view(app, 'suite_jerseys')['game'] and not view(app, 'suite_jerseys')['can']['read']
    call(app, 'suite_jerseys_read')
    settle(app['ctl'])
    s = view(app, 'suite_jerseys')
    assert s['state'] == 'error' and 'Settings' in s['error']


@pytest.mark.parametrize('break_it, why', [
    (lambda part, mp: mp.setattr(part, '_ensure_oodle_job', lambda: {'ok': False, 'problem': 'No Oodle here.'}), 'No Oodle here.'),
    (lambda part, mp: mp.setattr(suite_t3db, 'read_game_db', lambda *a, **k: b'junk'), 'could not be read'),
])
def test_a_game_that_cannot_be_read(page, monkeypatch, break_it, why):
    break_it(page['part'], monkeypatch)
    s = read(page)
    assert s['state'] == 'error' and why in s['error'] and s['can']['read']
    assert call(page, 'suite_jerseys_add') == {'error': suite_jerseys.MSG_READ_FIRST}


def test_changed_game_files_are_read_again_first(page):
    read(page)
    toc = next(p for p in (page['tmp'] / 'root').rglob('*.toc'))
    toc.write_bytes(toc.read_bytes() + b'\0')
    assert call(page, 'suite_jerseys_add') == {'error': suite_jerseys.MSG_CHANGED} and page['edits'] == []
    assert view(page, 'suite_jerseys')['state'] == 'idle'


def test_pictures_come_without_a_texture_scan(page, monkeypatch):
    monkeypatch.setattr(suite_texture, 'scan_slots', lambda *a, **k: pytest.fail('scanned'))
    service = suite_texthumb.Service(str(page['tmp'] / 'thumbs'))
    key = tiles(read(page), 'in')[0]['pic']
    service.set_source(page['part'].texture_thumb_source)
    assert service.get(key).startswith(b'\x89PNG')
    other = suite_texcat.key(ROOT + SHEETS[-3] + 'x')                   # not a jersey: the Textures page's
    assert page['part'].texture_thumb_source(other) is None
    page['part']._clear_texture_caches_locked()
    assert service._source(key) is None


def test_the_row_is_the_scans_own(page):
    read(page)
    game = page['part'].jersey_game
    slot = ROOT + SHEETS[0]
    row_ = next(r for r in suite_texture.scan_slots(game['index'], game['root'], cache_dir='')['rows'] if r['slot'] == slot)
    assert suite_texture.slot_row(game['root'], game['index'], slot, game['key']) == row_


def test_team_folders():
    league = SimpleNamespace
    slots = suite_jerseys.picture_slots(ROOT + name for name in (
        *SHEETS, 'ahl/calgary_wranglers/rbk/home/jersey_rbk_calgary_wranglers_home_color',
        'elite_finnish/tps_turku/nineties/home/jersey_nineties_tps_turku_home_color',
        'champions/tps_turku/nineties/ten/jersey_nineties_tps_turku_ten_color'))
    assert ('nhl', 'boston', 'adidas', 'home') in slots and len(slots) == 9
    teams = {UTAH: ('Utah Mammoth', league(key='nhl')), HERSHEY: ('Hershey Bears', league(key='ahl')),
             40: ('Nowhere Club', league(key='ahl')), 205: ('TPS Turku', league(key='liiga')),
             99: ('Hershey Bears', league(key='echl')), 400: ('Hershey Bears', league(key='national'))}
    found = suite_jerseys.team_folders(teams, slots)
    assert {team: places for team, places in found.items() if places} == {
        UTAH: [('nhl', 'arizona')], HERSHEY: [('ahl', 'hershey')],
        205: [('elite_finnish', 'tps_turku'), ('champions', 'tps_turku')]}


def test_every_nhl_team_has_a_folder():
    from nhl24_core.world import CODES
    folders = {suite_texcat.nhl_folders(code)[0] for code in CODES.values()}
    assert len(folders) == 32 and {'losangeles', 'nyi', 'arizona'} <= folders


# --- jerseys no list shows, and adding one to a team
def unused_ids(s):
    return {j['slot'][len(ROOT):]: j['id'] for g in s['groups'] for j in g['jerseys'] if j['status'] == 'unused'}


def test_unused_jerseys_by_team_and_the_rest_under_other(page):
    read(page)
    call(page, 'suite_jerseys_team', suite_jerseys.UNUSED)
    s = view(page, 'suite_jerseys')
    assert s['unused'] == 1 and [(g['name'], g['league']) for g in s['groups']] == [('Utah Mammoth', 'nhl'), ('Other', 'other')]
    assert set(unused_ids(s)) == {SHEETS[6], SHEETS[7]}
    utah = s['groups'][0]['jerseys'][0]
    assert utah['title'] == 'Reebok, style 5' and s['picked']['id'] == utah['id'] and s['picked']['give']      # the first one is shown
    call(page, 'suite_jerseys_pick', s['groups'][1]['jerseys'][0]['id'])
    other = view(page, 'suite_jerseys')['picked']
    assert not other['give'] and other['why'] == suite_jerseys.MSG_NO_ART and other['files'][0]['label'] == 'Jersey'
    assert call(page, 'suite_jerseys_give', other['id'], BOSTON) == {'error': suite_jerseys.MSG_NO_ART} and page['edits'] == []
    call(page, 'suite_jerseys_team', UTAH)
    assert set(unused_ids(view(page, 'suite_jerseys'))) == {SHEETS[6]}


def test_an_unused_jersey_goes_to_a_team_and_comes_off_again(page):
    read(page, UTAH)
    before = page['ctl'].session.roster.jersey_lists()
    ident = unused_ids(view(page, 'suite_jerseys'))[SHEETS[6]]
    assert call(page, 'suite_jerseys_give', ident, BOSTON, 6, True) == {'ok': True} and page['edits'] == [(BOSTON, 'suite')]
    s = view(page, 'suite_jerseys')
    assert s['team'] == BOSTON and s['unused'] == 0 and list(tiles(s, 'own')) == [7]      # 5 and 6 are the game's new ones
    assert s['picked']['id'] == f'o:{BOSTON}:7' and s['picked']['slot'] == ROOT + SHEETS[6] and s['picked']['light']
    added = next(e for e in jerseys.entries(page['ctl'].session.roster.jersey_lists()) if e['style'] == 7)
    assert added == {'team': BOSTON, 'style': 7, 'kind': 6, 'era': 1, 'folder': 5, 'order': 1, 'art': UTAH - 1, 'light': 1}
    assert listed(page) == sorted(listed(page)) and s['total']['gone'] == 1                    # still only Utah's old one
    assert 'Utah' not in page['ctl'].status['text'] and 'Boston Bruins: a jersey added.' in page['ctl'].status['text']
    assert 'already has this jersey' in call(page, 'suite_jerseys_give', f'o:{BOSTON}:7', BOSTON)['error']
    assert 'Only a jersey that was added' in call(page, 'suite_jerseys_remove', BOSTON, 1)['error']
    assert call(page, 'suite_jerseys_remove', BOSTON, 7) == {'ok': True}
    assert page['ctl'].session.roster.jersey_lists() == before and view(page, 'suite_jerseys')['unused'] == 1


def test_any_teams_jersey_goes_to_any_team(page):
    read(page)
    assert call(page, 'suite_jerseys_give', f'j:{HERSHEY}:0', BOSTON) == {'ok': True}
    s = view(page, 'suite_jerseys')
    assert tiles(s, 'own')[7]['title'] == 'Alternate' and s['picked']['slot'] == ROOT + SHEETS[3]
    assert call(page, 'suite_jerseys_give', f'j:{HERSHEY}:0', 999)['error'] == 'Pick a team first.'
    assert call(page, 'suite_jerseys_give', 'u:nothing', BOSTON) == {'error': suite_jerseys.MSG_NOT_THERE}


def test_added_jerseys_stay_when_the_games_new_ones_come_in(page):
    read(page)
    call(page, 'suite_jerseys_give', f'j:{HERSHEY}:0', BOSTON)
    assert call(page, 'suite_jerseys_add', True) == {'ok': True}
    assert (BOSTON, 7) in listed(page) and (BOSTON, 6) in listed(page) and (UTAH, 2) not in listed(page)
    s = view(page, 'suite_jerseys')
    assert s['total'] == {'new': 0, 'ticked': 0, 'gone': 0} and list(tiles(s, 'own')) == [7]


def test_a_removed_packages_jersey_is_not_taken_for_an_added_one(page):
    left = row(BOSTON, 9, 2, folder=5, era=1, art=UTAH - 1)                       # its picture is still in the game
    page['ctl'].session.roster = Roster(sorted([*MINE, left], key=lambda r: int.from_bytes(r, 'little') & 0x3ffff and (
        int.from_bytes(r, 'little') & 0x3ff, int.from_bytes(r, 'little') >> 10 & 0xff)))
    s = read(page)
    assert list(tiles(s, 'gone')) == [9] and not tiles(s, 'own')
    call(page, 'suite_jerseys_add', True)
    assert (BOSTON, 9) not in listed(page)


def test_a_new_jersey_of_the_game_added_by_hand_is_one_of_the_players(page):
    read(page)
    assert call(page, 'suite_jerseys_give', f'j:{BOSTON}:5', BOSTON) == {'ok': True}
    s = view(page, 'suite_jerseys')
    assert list(tiles(s, 'own')) == [7] and not tiles(s, 'gone')
    call(page, 'suite_jerseys_add', True)                                         # the game's own entry takes its place
    assert (BOSTON, 7) not in listed(page) and (BOSTON, 5) in listed(page)


def test_an_added_jersey_without_a_picture_stays_the_players(page):
    read(page)
    assert not tiles(view(page, 'suite_jerseys'), 'new')[6]['pic']
    assert call(page, 'suite_jerseys_give', f'j:{BOSTON}:6', HERSHEY) == {'ok': True}
    s = view(page, 'suite_jerseys')
    (number, tile), = tiles(s, 'own').items()
    assert not tile['pic'] and not tiles(s, 'gone')
    call(page, 'suite_jerseys_add', True)
    assert (HERSHEY, number) in listed(page)
    assert call(page, 'suite_jerseys_remove', HERSHEY, number) == {'ok': True} and (HERSHEY, number) not in listed(page)


def test_a_new_jersey_with_the_number_of_an_added_one(page):
    read(page)
    call(page, 'suite_jerseys_give', f'j:{HERSHEY}:0', BOSTON)
    game = page['part'].jersey_game
    fields, size, rows = game['lists']['xjgw']
    rows = sorted([*rows, row(BOSTON, 7, 6, folder=3)], key=lambda r: (int.from_bytes(r, 'little') & 0x3ff, int.from_bytes(r, 'little') >> 10 & 0xff))
    game['lists'] = {**game['lists'], 'xjgw': (fields, size, rows)}
    game['entries'], page['part']._jersey_kept = jerseys.entries(game['lists']), (None, None)
    s = view(page, 'suite_jerseys')
    assert 7 in tiles(s, 'new') and 7 in tiles(s, 'own') and s['other']['changed'] == 0
    ids = [j['id'] for g in s['groups'] for j in g['jerseys']]
    assert len(ids) == len(set(ids)) and s['picked']['id'] == f'o:{BOSTON}:7'
    call(page, 'suite_jerseys_add', True)
    s = view(page, 'suite_jerseys')
    assert 7 in tiles(s, 'in') and list(tiles(s, 'own')) == [8] and s['picked'] and s['total'] == {'new': 0, 'ticked': 0, 'gone': 0}


def test_no_second_home_or_away_jersey(page):
    s = read(page)
    assert [n['value'] for n in s['names']] == [2, 6]
    for kind in (0, 1):
        assert 'error' in call(page, 'suite_jerseys_give', f'j:{HERSHEY}:0', BOSTON, kind)
    assert page['edits'] == []


def test_a_full_list_refuses(page):
    page['ctl'].session.roster = Roster(MINE, cap=len(MINE))
    read(page)
    assert 'is full (7)' in call(page, 'suite_jerseys_give', f'j:{HERSHEY}:0', BOSTON)['error']
    assert len(listed(page)) == len(MINE)


def test_nothing_is_added_without_a_roster(page):
    page['ctl'].session = None
    read(page, UTAH)
    ident = unused_ids(view(page, 'suite_jerseys'))[SHEETS[6]]
    assert call(page, 'suite_jerseys_give', ident, UTAH) == {'error': suite_jerseys.MSG_NO_ROSTER}


# --- a jersey's pictures
def picture(app, colour):
    path = app['tmp'] / 'mine.png'
    path.write_bytes(suite_image.write_png(16, 16, bytes((*colour, 255)) * 256))
    return str(path)


def restore(app, slot):
    answer(app, call(app, 'suite_jerseys_restore', slot)['asked'], 'restore')


def in_game(app, slot):
    """(the texture's first pixel, the index) read from the game's files as they are now."""
    index = suite_gen4b.build_index(app['root'])
    chunk = suite_texture.read_slot(app['root'], index, slot)['chunk']
    return tuple(suite_bc.decode_image('bc1', chunk, 16, 16)[:3]), index


def test_a_picture_is_replaced_and_put_back_from_here(page, monkeypatch):
    s = read(page)
    call(page, 'suite_jerseys_pick', f'j:{BOSTON}:0')
    model = page['part'].jersey_model_source(view(page, 'suite_jerseys')['picked']['pic'])
    files = view(page, 'suite_jerseys')['picked']['files']
    assert [(f['label'], f['main'], f['size'], f['changed']) for f in files] == [
        ('Jersey', True, '16 x 16', False), ('Pants', True, '16 x 16', False), ('Jersey (bumps)', False, '16 x 16', False)]
    slot, pants = files[0]['slot'], files[1]['slot']
    old, _index = in_game(page, slot)
    monkeypatch.setattr(suite_gen4b, 'load_or_build_index', lambda *a, **k: pytest.fail('the whole game was read again'))

    def replace(which, colour):
        asked = call(page, 'suite_jerseys_replace', which, picture(page, colour))
        answer(page, asked['asked'], 'replace')
        assert 'your picture is in the game' in page['ctl'].status['text'], page['ctl'].status
    replace(slot, (0, 0, 255))
    now, built = in_game(page, slot)
    assert now[2] > 200 > now[0] and in_game(page, pants)[0] == old
    game, after = page['part'].jersey_game, view(page, 'suite_jerseys')
    assert game['index'] == built and game['key'] == after['key'] == suite_gen4b.index_key(page['root']) != s['key']
    again = page['part'].jersey_model_source(after['picked']['pic'])
    assert again[2] == model[2] == slot and again[3] == after['key'] != model[3]                # the 3D view reads it anew
    assert after['state'] == 'ready' and after['picked']['id'] == f'j:{BOSTON}:0'
    assert [f['changed'] for f in after['picked']['files']] == [True, False, False]
    replace(pants, (0, 255, 0))
    replace(slot, (255, 255, 0))
    restore(page, slot)                                                         # not only the newest change
    assert in_game(page, slot)[0] == old and in_game(page, pants)[0][1] > 200
    s = view(page, 'suite_jerseys')
    assert [f['changed'] for f in s['picked']['files']] == [False, True, False] and s['state'] == 'ready'
    assert 'was not replaced' in call(page, 'suite_jerseys_restore', slot)['error']
    page['part']._run_mods_undo()                                               # Undo takes the last write back: Restore's
    settle(page['ctl'])
    assert in_game(page, slot)[0][0] > 200 and slot in page['part']._replaced_pictures()


def test_the_put_back_recipe_leaves_nothing_to_put_in_again(page):
    read(page)
    call(page, 'suite_jerseys_pick', f'j:{BOSTON}:0')
    slot = view(page, 'suite_jerseys')['picked']['files'][0]['slot']
    answer(page, call(page, 'suite_jerseys_replace', slot, picture(page, (0, 0, 255)))['asked'], 'replace')
    restore(page, slot)
    items = []
    for item in suite_keep.read_items(page['root'], suite_keep.live(page['root'])['entries'], lambda: None):
        items = suite_keep.fold(items, item)
        assert len(items) in (0, 1)
    assert items == []


def test_a_picture_is_not_put_back_over_files_something_else_changed(page):
    read(page)
    call(page, 'suite_jerseys_pick', f'j:{BOSTON}:0')
    slot = view(page, 'suite_jerseys')['picked']['files'][0]['slot']
    answer(page, call(page, 'suite_jerseys_replace', slot, picture(page, (0, 0, 255)))['asked'], 'replace')
    cas = next(p for p in (page['tmp'] / 'root').rglob('*.cas'))
    cas.write_bytes(cas.read_bytes() + b'more')
    assert call(page, 'suite_jerseys_restore', slot) == {'error': suite_jerseys.MSG_CHANGED}
    read(page)
    call(page, 'suite_jerseys_pick', f'j:{BOSTON}:0')
    held = cas.read_bytes()
    restore(page, slot)
    assert page['ctl'].status['text'] == suite_texture.MSG_RESTORE_CHANGED and cas.read_bytes() == held
    assert view(page, 'suite_jerseys')['state'] == 'ready'


def test_export_and_the_refusals(page):
    read(page)
    call(page, 'suite_jerseys_pick', f'j:{BOSTON}:0')
    slot = view(page, 'suite_jerseys')['picked']['files'][0]['slot']
    out = page['tmp'] / 'out'
    out.mkdir()
    assert call(page, 'suite_jerseys_export', slot, str(out)) == {'ok': True}
    settle(page['ctl'])
    assert [p.name for p in out.iterdir()] == [slot.rpartition('/')[2] + '.png']
    assert 'error' in call(page, 'suite_jerseys_export', 'something/else', str(out))
    assert 'is not there' in call(page, 'suite_jerseys_replace', slot, str(out / 'none.png'))['error']
    assert call(page, 'suite_jerseys_replace', slot)['type']                    # no file window here: the page asks for a path


def test_what_the_pictures_are_called():
    def name(leaf):
        return suite_jerseys.file_label(f'{ROOT}nhl/boston/adidas/two/{leaf}')
    assert name('jersey_adidas_boston_two_base_color') == ('Jersey without logos', True)
    assert name('branding_jersey_adidas_boston_two_0_coeff') == ('Jersey logo 1 (shine)', False)
    assert name('branding_pant_adidas_boston_two_color_array') == ('Pants logos, all in one', False)
    assert name('font_adidas_boston_two_normal') == ('Names and numbers (bumps)', False)
    assert name('sock_adidas_boston_two_knee_weave') == ('Sock knee weave', False)
    assert len(suite_jerseys.LOOKS) == 40 and suite_jerseys.LOOKS[39] == 'thirtynine' and suite_jerseys.LOOKS[25] == 'twentyfive'


def test_the_page_says_what_it_must():
    from test_suite_static import JS
    js = (JS / 'suite-jerseys.js').read_text(encoding='utf-8')
    assert 'Add ticked jerseys' in js and "Add all teams' new jerseys" in js and 'Open in Textures' in js
    assert 'start a new one after saving' in js and 'install it on the Mods tab' in js and 'no picture' in js
    for word in ('Replace', 'Export', 'Restore', 'Add to a team', 'Remove from this team', 'JerseyView'):
        assert word in js, word
