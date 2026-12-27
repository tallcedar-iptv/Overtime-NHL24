"""Suite, Jerseys: the lists of a made-up game and roster, the choice, the edit and the pictures. No game data here."""
import struct
from types import SimpleNamespace

import pytest

import fake_gen4b
from nhl24_core import codec, jerseys
from overtime_roster.app import suite_bc, suite_jerseys, suite_t3db, suite_texcat, suite_texthumb, suite_texture
from test_suite_tab import (G1, _db_bytes, _field, _table, call, make_app, make_build_root, settle, view)  # noqa: F401

COLS = ('mCXg', 10), ('tYnx', 8), ('UuZg', 4), ('cVLR', 2), ('FccT', 7), ('XMjH', 8)
ROOT = suite_jerseys.ROOT
BOSTON, UTAH, HERSHEY = 3, 23, 48


def row(team, style, kind, folder=0, era=2, order=0):
    v = at = 0
    for (_tag, bits), value in zip(COLS, (team - 1, style, kind, era, folder, order)):
        v |= value << at
        at += bits
    return v.to_bytes(5, 'little')


def database(rows, colours=b'\1\0'):
    at, fields = 0, []
    for tag, bits in COLS:
        fields.append(_field(tag, 3, at, bits))
        at += bits
    names = {BOSTON: 'Boston Bruins', UTAH: 'Arizona Coyotes', HERSHEY: 'Hershey Bears'}
    clubs = [struct.pack('<I', n - 1) + name.encode().ljust(32, b'\0') for n, name in names.items()]
    return _db_bytes([
        _table('xjgw', fields, rows, cap=20, row_size=5),
        _table('hHbv', [_field('vfEq', 3, 0, 16)], [colours], cap=4),
        _table('kOtt', [_field('buDa', 3, 0, 10), _field('cXHn', 0, 32, 256)], clubs, cap=4, row_size=36)])


MINE = [row(BOSTON, 0, 0), row(BOSTON, 1, 1, 1), row(UTAH, 0, 0), row(UTAH, 1, 1, 1), row(UTAH, 2, 6, 2),
        row(HERSHEY, 0, 0, era=1), row(HERSHEY, 1, 1, 1, era=1)]
NEW = [row(BOSTON, 5, 2, 18), row(BOSTON, 6, 6, 19), row(HERSHEY, 7, 2, 2, era=1)]
GAME = MINE[:4] + MINE[5:] + NEW                                    # Utah's third jersey is gone from the game
SHEETS = ['nhl/boston/adidas/home/jersey_adidas_boston_home_color', 'nhl/boston/adidas/eighteen/jersey_adidas_boston_eighteen_color',
          'nhl/arizona/adidas/home/jersey_adidas_arizona_home_color', 'ahl/hershey/rbk/home/jersey_rbk_hershey_home_color',
          'nhl/boston/adidas/home/jersey_adidas_boston_home_normal', 'nhl/boston/adidas/home/pant_adidas_boston_home_color']


def game_root(tmp_path):
    """A game folder whose textures are SHEETS, each a red 16 x 16 picture."""
    chunk = suite_bc.encode_image('bc1', bytes((200, 0, 0, 255)) * 256, 16, 16)
    res = fake_gen4b.texture_res(w=16, h=16, slices=1, mips=1, fmt_byte=0, block_bytes=8, chunk_guid=G1)
    manifest = fake_gen4b.manifest_bytes(
        ebx=[], res=[{'name': ROOT + name, 'original_size': len(res), 'type': 5} for name in SHEETS],
        chunks=[{'guid': G1, 'logical_offset': 0, 'logical_size': len(chunk)}])
    cas, entries = bytearray(), []
    for part in (manifest, *[fake_gen4b.stored_blocks(res)] * len(SHEETS), fake_gen4b.stored_blocks(chunk)):
        entries.append({'patch': 0, 'catalog': 1, 'cas': 0, 'offset': len(cas), 'size': len(part)})
        cas += part
    return make_build_root(fake_gen4b.build_root(tmp_path / 'root', update=True, patch_layer=True, data_cas=bytes(cas),
                                                 data_toc=fake_gen4b.toc_bytes(bundles=[{'entries': entries}])))


class Roster:
    """What the page needs of an open roster: the real match over a made-up database."""

    def __init__(self, rows):
        self._db = bytearray(database(rows, b'\0\0'))

    def jersey_lists(self):
        return jerseys.read(self._db)

    def match_jerseys(self, game, leave_out=()):
        def rewrite(tag, rows):
            t = codec.tables(self._db)[tag]
            raw = b''.join(rows).ljust(t.count * t.row_size, b'\0')
            self._db[t.rows:t.rows + len(raw)] = raw
            struct.pack_into('<H', self._db, t.start + 22, len(rows))
        message, changes, _ids = jerseys.match(SimpleNamespace(db=self._db, _rewrite=rewrite), game, leave_out)
        return {'changed': bool(changes), 'message': message, 'changes': changes}


@pytest.fixture
def page(tmp_path, monkeypatch, make_app):  # noqa: F811
    app = make_app(game_root(tmp_path))
    ctl, part = app['ctl'], app['part']
    edits = []

    def edit(work, team=None, tab=None, slices=(), in_job=False):
        edits.append((team, tab))
        return work(ctl.session.roster)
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
    return {j['style']: j for j in s['jerseys'] if j['status'] == status}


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
    assert new['folder'] == ROOT + 'nhl/boston/adidas/eighteen/' and new['pic']
    assert tiles(s, 'new')[6]['pic'] == '' == tiles(s, 'new')[6]['folder']          # no such picture in this game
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
    assert s['state'] == 'error' and 'Setup' in s['error']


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
    other = suite_texcat.key(ROOT + SHEETS[-1])                     # not a jersey: the Textures page's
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
    assert ('nhl', 'boston', 'adidas', 'home') in slots and len(slots) == 7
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


def test_the_page_says_what_it_must():
    from test_suite_static import JS
    js = (JS / 'suite-jerseys.js').read_text(encoding='utf-8')
    assert 'Add ticked jerseys' in js and "Add all teams' new jerseys" in js and 'Edit its pictures' in js
    assert 'start a new one after saving' in js and 'install it on the Mods tab' in js and 'no picture' in js
