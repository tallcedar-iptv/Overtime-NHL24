"""The Jersey Studio without its page: jersey_studio.py, its calls and its route. Made-up data only."""
import json
import os

import fake_gen4b
import pytest

from overtime_roster.app import design_folder, jersey_studio as studio, paths, studio_ctl, suite_bc, suite_gen4b, suite_image, suite_jersey3d, suite_texture
from overtime_roster.app.suite_common import TMP_SUFFIX, SuiteError
from overtime_roster.window import server
from test_suite_jersey3d import FOLDER, KEY, NAME, SLOT, Game, unpack

STAMP = '''<jersey><hotspot id="0" type="brand" name="branding0" enable="1" r="180" sx="0.14" sy="0.16" tx="0.5" ty="0.27"/>
<hotspot id="1" type="brand" name="branding1" enable="0" r="0" sx="0.05" sy="0.05" tx="0.4" ty="0.5"/>
<hotspot id="2" type="font" name="name" enable="1" r="0" sx="0.2" sy="0.05" tx="0.5" ty="0.6"/></jersey>'''
DESIGN = {'format': studio.FORMAT, 'version': 1, 'make': 'adidas', 'name': 'x', 'start': {'kind': 'blank'}, 'colours': {'home': {}}, 'layers': []}


@pytest.fixture(autouse=True)
def _app(tmp_path, monkeypatch):
    monkeypatch.setenv('OT24_APP_DIR', str(tmp_path / 'app'))
    yield
    suite_jersey3d.set_source(None)
    suite_jersey3d.clear()


@pytest.fixture
def game(tmp_path, monkeypatch):
    g = Game(tmp_path)
    # the made-up game has no toc files: its chunks are found by the list it keeps itself
    monkeypatch.setattr(suite_gen4b, 'read_chunk_all', lambda root, index, guid, **_kw: [
        {'logical_offset': 0, 'raw': suite_gen4b.ChunkBlocks.decode_or_raw(suite_gen4b.read_location(index, loc))} for loc in index['toc_refs'][guid]])
    g.sheet(f'{FOLDER}/jersey_{NAME}_base_color', 'bc3', 64, 64)
    g.sheet(f'{FOLDER}/branding_jersey_{NAME}_0_color', 'bc3', 32, 32)
    g.sheet(f'{FOLDER}/branding_jersey_{NAME}_1_color', 'bc3', 32, 32)
    g.index['ebx'][f'{FOLDER}/stamp_jersey_{NAME}'] = {'loc': g.put(STAMP.encode())}
    return g


def png(w, h, colour):
    return suite_image.write_png(w, h, bytes(colour) * (w * h))


def test_what_a_jersey_is_painted_from(game):
    head, blobs = unpack(studio.source(game.root, game.index, SLOT, side=64))
    assert (head['side'], head['make'], len(blobs[head['start']])) == (64, 'adidas', 64 * 64 * 4)
    assert [(s['layer'], s['enabled'], s['turn'], round(s['y'], 2)) for s in head['spots']] == [(0, True, 180, 0.73), (1, False, 0, 0.5)]
    assert [(p['layer'], p['w']) for p in head['logos']] == [(0, 32)], 'a switched off logo is not read'
    assert len(blobs[head['font']['at']]) == 32 * 32 * 4


def test_a_jersey_without_a_plain_sheet_or_places_is_refused(game):
    stamp = game.index['ebx'].pop(f'{FOLDER}/stamp_jersey_{NAME}')
    with pytest.raises(SuiteError, match='cannot use it'):
        studio.source(game.root, game.index, SLOT, side=64)
    game.index['ebx'][f'{FOLDER}/stamp_jersey_{NAME}'] = stamp
    del game.index['res'][f'{FOLDER}/jersey_{NAME}_base_color']
    with pytest.raises(SuiteError, match='cannot use it'):
        studio.source(game.root, game.index, SLOT, side=64)


def test_designs_are_kept_and_deleted():
    studio.save('Halifax', DESIGN)
    assert studio.load('Halifax')['name'] == 'Halifax' and [n[:2] for n in studio.names()] == [('Halifax', 'adidas')]
    studio.delete('Halifax')
    assert studio.names() == []
    with pytest.raises(SuiteError):
        studio.load('Halifax')


@pytest.mark.parametrize('name', ['', ' x', '../x', 'a/b', 'a\\b', 'x.', 'C:', 'n' * 51, None, 7])
def test_a_name_cannot_leave_the_folder(name):
    with pytest.raises(SuiteError):
        studio.save(name, DESIGN)
    assert not os.path.isdir(paths.app_path('drafts', 'jerseys')) or not os.listdir(paths.app_path('drafts', 'jerseys'))


@pytest.mark.parametrize('bad', [None, [], {}, {**DESIGN, 'format': 'x'}, {**DESIGN, 'version': 2}, {**DESIGN, 'layers': {}}, {**DESIGN, 'make': '..'},
                                 {**DESIGN, 'layers': [float('nan')]}, {**DESIGN, 'layers': ['x' * studio.LARGEST]}])
def test_a_bad_design_is_not_kept(bad):
    with pytest.raises(SuiteError):
        studio.save('Halifax', bad)
    assert studio.names() == []


def test_a_damaged_file_is_said_and_listed():
    studio.save('Halifax', DESIGN)
    with open(os.path.join(studio.home(), 'Halifax', studio.FILE), 'w') as f:
        f.write('{')
    assert [n[:2] for n in studio.names()] == [('Halifax', '')]
    with pytest.raises(SuiteError, match='damaged'):
        studio.load('Halifax')


def test_pictures_come_in_small_and_go_out_by_name_only(tmp_path):
    studio.save('Halifax', DESIGN)
    (tmp_path / 'My crest!.png').write_bytes(png(2000, 500, (1, 2, 3, 255)))
    first, second = (studio.add_picture('Halifax', str(tmp_path / 'My crest!.png')) for _ in range(2))
    assert (first, second) == ('My crest.png', 'My crest 2.png') and studio.pictures('Halifax') == [second, first]
    image = suite_image.read_image(studio.picture_bytes('Halifax', first))
    assert (image['w'], image['h']) == (1024, 256)
    for name in ('../jersey.json', studio.FILE, 'x.png', '', None):
        with pytest.raises(SuiteError):
            studio.picture_bytes('Halifax', name)
    code, body, kind, _ = server.preview_response('jersey-studio/pic/Halifax/My%20crest.png')
    assert (code, kind) == (200, 'image/png') and body[:4] == b'\x89PNG'
    assert server.preview_response('jersey-studio/pic/Halifax/..%2Fjersey.json')[0] == 404
    assert server.preview_response('jersey-studio/pic/..%2F..%2FHalifax/My%20crest.png')[0] == 404


def finish(game, painted, replaced=(0,)):
    key = 'k'
    draft = studio.finish(game.root, game.index, key, SLOT, 'Halifax', 'home', painted, list(replaced), '01.60')
    folder = paths.app_path('drafts', 'designs', draft)
    with open(os.path.join(folder, design_folder.FILE), encoding='utf-8') as f:
        rows = {i['slot']: suite_texture.slot_row(game.root, game.index, i['slot'], key) for i in json.load(f)['items']}
    return folder, design_folder.load_folder(folder, rows, '01.60')


def test_a_finished_design_is_an_ordinary_draft(game):
    before = game.cas.read_bytes()
    folder, read = finish(game, {'base': png(64, 64, (9, 80, 70, 255)), 'colour': png(64, 64, (9, 80, 70, 255)), 'font': png(32, 32, (240, 240, 240, 255))})
    leaf = {design_folder.leaf(slot) for slot, _layer, _path in read['changed']}
    assert read['problems'] == [] and leaf == {f'jersey_{NAME}_color', f'jersey_{NAME}_base_color', f'font_{NAME}_color', f'branding_jersey_{NAME}_0_color'}
    base = suite_image.read_image(os.path.join(folder, f'jersey_{NAME}_base_color.png'))['rgba']
    _w, _h, own = studio.picture(game.root, game.index, f'{FOLDER}/jersey_{NAME}_base_color', 64)
    assert base[:3] == bytes((9, 80, 70)) and base[3::4] == own[3::4], 'which part of the cloth a pixel is stays the game\'s'
    logo = suite_image.read_image(os.path.join(folder, f'branding_jersey_{NAME}_0_color.png'))['rgba']
    assert not any(logo) and game.cas.read_bytes() == before


def test_a_failed_draft_leaves_nothing(game):
    good = png(64, 64, (1, 2, 3, 255))
    for painted in ({'base': good}, {'base': good, 'colour': png(32, 32, (1, 2, 3, 255))}, {'base': good, 'colour': b'no picture'}):
        with pytest.raises(SuiteError):
            finish(game, painted)
    top = paths.app_path('drafts', 'designs')
    assert not os.path.isdir(top) or os.listdir(top) == []
    first, _ = finish(game, {'base': good, 'colour': good})
    second, _ = finish(game, {'base': good, 'colour': good})
    assert os.path.basename(second) == os.path.basename(first) + '-2'


def test_the_route(game, monkeypatch):
    assert server.preview_response(f'jersey-studio/{KEY}-1024.bin')[0] == 404
    game.serve()
    monkeypatch.setattr(studio, 'source', lambda root, index, slot, side: f'{slot} {side}'.encode())
    assert server.preview_response(f'jersey-studio/{KEY}-1024.bin')[:2] == (200, f'{SLOT} 1024'.encode())
    for leaf in (f'{KEY}-4096.bin', f'{KEY}.bin', 'x', ''):
        assert server.preview_response('jersey-studio/' + leaf)[0] == 404

    def broken(*_a):
        raise ValueError('short')
    monkeypatch.setattr(studio, 'source', broken)
    code, body, kind, _ = server.preview_response(f'jersey-studio/{KEY}-1024.bin')
    assert code == 404 and body.decode() == suite_jersey3d.MSG_READ and kind.startswith('text/plain')


class Ctl:
    def __init__(self, found=None, pick=''):
        self.said, self.jobs, self.busy = [], [], ''
        me = self

        class Suite:
            def jersey_model_source(self, _key):
                return found

            def _job(self, _name, _title, work, done):
                me.jobs.append((work, done))

        class Host:
            def pick(self, *_a):
                return pick
        self.parts, self.host = {'suite': Suite()}, Host()

    def changed(self, *names):
        self.said.append(names)


def test_calls_answer_in_words(tmp_path):
    part = studio_ctl.StudioCtl(Ctl(pick=str(tmp_path / 'none.png')))
    assert part.save('Halifax', DESIGN) == {'saved': 'Halifax'} and part.view()['designs'] == [{'name': 'Halifax', 'make': 'adidas'}]
    assert part.load('Halifax')['pictures'] == [] and part.load('nobody')['error'] and part.save('../x', DESIGN)['error']
    assert part.picture('Halifax')['error'] and part.use('Halifax', 'home', KEY, {}, [])['error']
    assert studio_ctl.StudioCtl(Ctl(pick=None)).picture('Halifax') == {'type': True}
    assert studio_ctl.StudioCtl(Ctl()).picture('Halifax') == {'cancelled': True}
    assert part.delete('Halifax') == {} and part.view()['designs'] == []


def test_use_needs_the_same_make_and_whole_pictures(game):
    found = game.root, game.index, SLOT, 'k'
    ctl = Ctl(found)
    part = studio_ctl.StudioCtl(ctl)
    part.save('Halifax', {**DESIGN, 'make': 'rbk'})
    said = part.use('Halifax', 'home', KEY, {'base': '', 'colour': ''}, [])['error']
    assert 'for Reebok jerseys' in said and 'rbk' not in said            # the make by its name, not Overtime's code for it
    part.save('Halifax', DESIGN)
    for painted, replaced, look in (({'base': '%%'}, [], 'home'), (None, [], 'home'), ({}, None, 'home'), ({}, [], 'x')):
        assert part.use('Halifax', look, KEY, painted, replaced)['error']
    assert ctl.jobs == [] and part.use('Halifax', 'home', KEY, {}, []) is None and len(ctl.jobs) == 1


@pytest.mark.parametrize('fmt', ['bc3', 'bc7'])
def test_a_sheet_without_logos_keeps_the_map_of_the_cloth(game, tmp_path, fmt):
    slot = f'{FOLDER}/jersey_{NAME}_base_color'
    levels = [36 * (1 + (x // 16 + y // 16) % 6) for y in range(64) for x in range(64)]
    own = b''.join(bytes((90, 20, 30, a)) for a in levels)
    data = b''.join(suite_bc.encode_image(fmt, bytes(p), w, w) for p, w in _mips(own, 64, 4))
    _replace(game, slot, fmt, data)
    regions = [suite_bc.region(a) for a in levels]

    def written(alpha):
        path = tmp_path / 'new.png'
        path.write_bytes(suite_image.write_png(64, 64, b''.join(bytes((200, 180, 10, a)) for a in alpha)))
        made = suite_texture.build_texture(game.root, game.index, slot, source=str(path))
        out = suite_bc.decode_image(fmt, bytes(made[:len(data)])[:suite_bc.mip_bytes(64, 64, 16)], 64, 64)
        assert abs(out[0] - 200) < 9 and abs(out[1] - 180) < 9
        return [suite_bc.region(a) for a in out[3::4]]
    assert written(levels) == regions, 'the same map'
    assert written([255] * 4096) == regions, 'saved solid by a paint program'
    assert set(written([255] * 2048 + [36] * 2048)) == {7, 1}, 'a map of their own is taken'


def _mips(rgba, side, count):
    for _ in range(count):
        yield rgba, side
        rgba, side, _h = suite_image.halve(rgba, side, side)


def _replace(game, slot, fmt, data):
    game.res(slot, fake_gen4b.texture_res(w=64, h=64, slices=1, mips=4, fmt_byte=60 if fmt == 'bc3' else 66, block_bytes=16, chunk_guid=game.guid()))
    game.index['toc_refs'][game.last] = [game.put(data)]


def test_the_studio_hears_when_a_job_ends(two_builds, monkeypatch):
    """"Use it..." is grey while a job runs: the slice must come again when the job ends, or the button stays grey."""
    from overtime_roster.window import main as app_main
    _host, ctl, _api = app_main.build(reopen=False)
    pushed = []
    monkeypatch.setattr(ctl, 'changed', lambda *names: pushed.append(names))
    ctl._busy_changed()
    assert pushed and all('studio' in names for names in pushed)


def test_a_copied_folder_is_its_own_design():
    """A design folder copied by hand keeps the old name in its jersey.json; the page saves under the name it loaded."""
    import shutil
    studio.save('Halifax', DESIGN)
    shutil.copytree(os.path.join(studio.home(), 'Halifax'), os.path.join(studio.home(), 'Halifax 2'))
    part = studio_ctl.StudioCtl(Ctl())
    loaded = part.load('Halifax 2')['design']
    assert loaded['name'] == 'Halifax 2'
    part.save(loaded['name'], {**loaded, 'layers': [{'kind': 'fill', 'part': 'body', 'colour': 'main'}]})
    assert studio.load('Halifax')['layers'] == [] and studio.load('Halifax 2')['layers'] != []


def test_a_folder_with_too_many_or_too_big_pictures_gives_only_what_a_design_holds(monkeypatch):
    """A folder filled by hand: no more than MOST_PICTURES pictures, and none bigger than LARGEST_PICTURE, are read or served."""
    monkeypatch.setattr(studio, 'LARGEST_PICTURE', 1000, raising=False)
    studio.save('Halifax', DESIGN)
    folder = os.path.join(studio.home(), 'Halifax')
    for n in range(studio.MOST_PICTURES + 3):
        with open(os.path.join(folder, f'p{n:02}.png'), 'wb') as f:
            f.write(png(4, 4, (n, 0, 0, 255)))
    with open(os.path.join(folder, 'a big one.png'), 'wb') as f:
        f.write(b'\x89PNG' + bytes(1000))
    listed = studio.pictures('Halifax')
    assert len(listed) == studio.MOST_PICTURES and 'a big one.png' not in listed
    assert studio_ctl.StudioCtl(Ctl()).load('Halifax')['pictures'] == listed
    for file in ('a big one.png', f'p{studio.MOST_PICTURES + 2:02}.png'):
        with pytest.raises(SuiteError):
            studio.picture_bytes('Halifax', file)
        assert server.preview_response(f'jersey-studio/pic/Halifax/{file.replace(" ", "%20")}')[0] == 404
    assert server.preview_response(f'jersey-studio/pic/Halifax/{listed[0]}')[0] == 200
    for file in listed:
        os.remove(os.path.join(folder, file))
    source = os.path.join(os.path.dirname(folder), 'a big one.png')
    with open(source, 'wb') as f:
        f.write(png(4, 4, (1, 2, 3, 255)))
    assert studio.add_picture('Halifax', source) == 'a big one 2.png', 'a file that is not listed is not written over'


@pytest.mark.parametrize('replaced', [(0,), ()])
def test_a_finished_design_holds_every_logo_of_its_jersey(game, replaced):
    """What was looked at is what goes in, also onto another jersey: each logo is in the draft, the game's own or emptied."""
    folder, read = finish(game, {'base': png(64, 64, (9, 80, 70, 255)), 'colour': png(64, 64, (9, 80, 70, 255))}, replaced)
    with open(os.path.join(folder, design_folder.FILE), encoding='utf-8') as f:
        leaves = {design_folder.leaf(i['slot']) for i in json.load(f)['items']}
    assert {f'branding_jersey_{NAME}_0_color', f'branding_jersey_{NAME}_1_color'} <= leaves and read['problems'] == []
    for n in (0, 1):
        logo = suite_image.read_image(os.path.join(folder, f'branding_jersey_{NAME}_{n}_color.png'))['rgba']
        _w, _h, own = studio.picture(game.root, game.index, f'{FOLDER}/branding_jersey_{NAME}_{n}_color', 32)
        assert (logo == bytes(len(logo))) if n in replaced else (logo == own), n


def test_a_logo_overtime_cannot_write_is_left_out_unless_it_is_emptied(game, monkeypatch):
    one = f'{FOLDER}/branding_jersey_{NAME}_1_color'
    real = suite_texture.can_write
    monkeypatch.setattr(suite_texture, 'can_write', lambda slot, fmt: slot != one and real(slot, fmt))
    sheets = {'base': png(64, 64, (9, 80, 70, 255)), 'colour': png(64, 64, (9, 80, 70, 255))}
    folder, read = finish(game, sheets, (0,))
    assert read['problems'] == [] and not os.path.exists(os.path.join(folder, f'branding_jersey_{NAME}_1_color.png'))
    with pytest.raises(SuiteError, match='cannot write'):
        finish(game, sheets, (1,))


def test_a_logo_that_cannot_be_read_is_left_out_unless_it_is_emptied(game, monkeypatch):
    one = f'{FOLDER}/branding_jersey_{NAME}_1_color'
    real = suite_texture.slot_row

    def row(root, index, slot, key, **kw):
        if slot == one:
            raise SuiteError('This picture cannot be read.')
        return real(root, index, slot, key, **kw)
    monkeypatch.setattr(suite_texture, 'slot_row', row)
    sheets = {'base': png(64, 64, (9, 80, 70, 255)), 'colour': png(64, 64, (9, 80, 70, 255))}
    folder, read = finish(game, sheets, (0,))
    assert read['problems'] == [] and not os.path.exists(os.path.join(folder, f'branding_jersey_{NAME}_1_color.png'))
    with pytest.raises(SuiteError, match='cannot be read'):
        finish(game, sheets, (1,))


def test_nothing_is_written_through_a_link_at_the_temp_name(tmp_path):
    """REVIEW-B B04: jersey.json.ot24-tmp (or a picture's) as a link wrote the design into the link's target, and left jersey.json a link."""
    studio.save('Halifax', DESIGN)
    folder = os.path.join(studio.home(), 'Halifax')
    outside = tmp_path / 'notes.txt'
    outside.write_text('mine')
    try:
        os.symlink(outside, os.path.join(folder, studio.FILE + TMP_SUFFIX))
        os.symlink(outside, os.path.join(folder, 'crest.png' + TMP_SUFFIX))
    except OSError:
        pytest.skip('no symbolic links here')
    with pytest.raises(SuiteError, match='link'):
        studio.save('Halifax', {**DESIGN, 'layers': [{'kind': 'fill', 'part': 'body', 'colour': 'main'}]})
    (tmp_path / 'crest.png').write_bytes(png(4, 4, (1, 2, 3, 255)))
    with pytest.raises(SuiteError, match='link'):
        studio.add_picture('Halifax', str(tmp_path / 'crest.png'))
    assert outside.read_text() == 'mine' and not os.path.islink(os.path.join(folder, studio.FILE)) and studio.load('Halifax')['layers'] == []


@pytest.mark.parametrize('name', ['CON', 'nul', 'Aux', 'COM1', 'lpt9', 'PRN'])
def test_a_device_name_is_no_design_name(name, tmp_path):
    """REVIEW-B B09: on Windows a folder called NUL or COM1 is a device. A picture taken in under such a name is renamed, so a helper can
    draw it again (jersey_picture refuses con.png)."""
    with pytest.raises(SuiteError):
        studio.save(name, DESIGN)
    assert studio.names() == []
    studio.save(f'{name} 2', DESIGN)
    (tmp_path / f'{name}.png').write_bytes(png(4, 4, (1, 2, 3, 255)))
    file = studio.add_picture(f'{name} 2', str(tmp_path / f'{name}.png'))
    assert design_folder.plain_name(file) and studio.pictures(f'{name} 2') == [file]


def test_a_long_design_name_keeps_the_look_in_the_drafts_name(game):
    """REVIEW-B B12: with a name of 50 the look was cut off, and Drafts showed X, X-2 and X-3 for home, away and third."""
    name = 'Halifax Mooseheads Heritage Classic Alternate 1994'
    sheets = {'base': png(64, 64, (9, 80, 70, 255)), 'colour': png(64, 64, (9, 80, 70, 255))}
    made = [studio.finish(game.root, game.index, 'k', SLOT, name, look, sheets, [0], '01.60') for look in ('home', 'away', 'third')]
    assert [m.rsplit(' ', 1)[1] for m in made] == ['home', 'away', 'third'] and all(m.startswith('Halifax Mooseheads') and len(m) <= 50 for m in made)


def test_at_the_most_designs_a_kept_one_still_saves(monkeypatch):
    """The limit stops a new design only: the player's edits of one they have are kept."""
    monkeypatch.setattr(studio, 'MOST', 2)
    studio.save('One', DESIGN)
    studio.save('Two', DESIGN)
    with pytest.raises(SuiteError, match='Delete one first'):
        studio.save('Three', DESIGN)
    studio.save('One', {**DESIGN, 'layers': [{'kind': 'fill', 'part': 'body', 'colour': 'main'}]})
    assert studio.load('One')['layers'] and sorted(n for n, _m, _w in studio.names()) == ['One', 'Two']


@pytest.mark.parametrize('bad', [{**DESIGN, 'layers': ['x' * studio.LARGEST]}, {**DESIGN, 'layers': [float('nan')]}, {**DESIGN, 'version': 2}])
def test_a_refused_save_leaves_the_kept_design_as_it_was(bad):
    studio.save('Halifax', {**DESIGN, 'layers': [{'kind': 'fill', 'part': 'body', 'colour': 'main'}]})
    path = os.path.join(studio.home(), 'Halifax', studio.FILE)
    with open(path, 'rb') as f:
        before = f.read()
    with pytest.raises(SuiteError):
        studio.save('Halifax', bad)
    with open(path, 'rb') as f:
        assert f.read() == before


PANT_STAMP = '''<pant><hotspot id="0" type="brand" name="back_nhl" enable="1" r="180" sx="0.04" sy="0.04" tx="0.4" ty="0.5"/>
<hotspot id="1" type="brand" name="team_logo" enable="0" r="180" sx="0.06" sy="0.06" tx="0.2" ty="0.1"/></pant>'''


def _kit(game, but=()):
    """The rest of the outfit: pants, socks, two pants logos and the helmet logo."""
    for name, fmt, w, h in (('pant_{}_base_color', 'bc3', 64, 64), ('pant_{}_color', 'bc3', 64, 64), ('sock_{}_base_color', 'bc1', 32, 32),
                            ('sock_{}_color', 'bc1', 32, 32), ('branding_pant_{}_0_color', 'bc3', 32, 32), ('branding_pant_{}_1_color', 'bc3', 32, 32),
                            ('helmetlogo_{}_0_color', 'bc3', 64, 32)):
        if name not in but:
            game.sheet(f'{FOLDER}/{name.format(NAME)}', fmt, w, h)
    for piece in ('pant', 'sock'):                # as in the game: the sheet with logos is the one without, plus the logos (none here)
        base, colour = (f'{FOLDER}/{piece}_{NAME}{end}_color' for end in ('_base', ''))
        if base in game.index['res'] and colour in game.index['res']:
            game.index['res'][colour] = game.index['res'][base]
    game.index['ebx'][f'{FOLDER}/stamp_pant_{NAME}'] = {'loc': game.put(PANT_STAMP.encode())}


def _kit_finish(game, gear, painted_extra=None, layers=()):
    studio.save('Halifax', {**DESIGN, 'name': 'Halifax', 'layers': list(layers), 'gear': gear})
    with open(os.path.join(studio.folder_of('Halifax'), 'crest.png'), 'wb') as f:
        f.write(png(16, 16, (200, 0, 0, 255)))
    painted = {'base': png(64, 64, (9, 80, 70, 255)), 'colour': png(64, 64, (9, 80, 70, 255)), 'font': None,
               'pant': png(64, 64, (1, 200, 3, 255)), 'sock': png(32, 32, (3, 2, 200, 255)), **(painted_extra or {})}
    report = {}
    draft = studio.finish(game.root, game.index, 'k', SLOT, 'Halifax', 'home', painted, [], '01.60', studio.load('Halifax'), report)
    folder = paths.app_path('drafts', 'designs', draft)
    return report, {n[:-4]: suite_image.read_image(os.path.join(folder, n)) for n in os.listdir(folder) if n.endswith('.png')}


def _near(rgba, colour):
    return all(abs(a - b) <= 8 for a, b in zip(rgba[:3], colour))


CREST_LAYER = {'kind': 'picture', 'spot': 'crest', 'file': 'crest.png', 'scale': 1}


def test_the_whole_kit_goes_into_one_draft(game):
    _kit(game)
    gear = {'pants': {'colour': 'main', 'logos': 'clear'}, 'socks': {'colour': 'main'}, 'helmet': {'logo': 'crest'}}
    report, got = _kit_finish(game, gear, layers=[CREST_LAYER])
    names = {f'pant_{NAME}_base_color', f'pant_{NAME}_color', f'sock_{NAME}_base_color', f'sock_{NAME}_color',
             f'branding_pant_{NAME}_0_color', f'branding_pant_{NAME}_1_color', f'helmetlogo_{NAME}_0_color'}
    assert names <= set(got) and names <= set(report['made'])
    assert _near(got[f'pant_{NAME}_base_color']['rgba'], (1, 200, 3)) and _near(got[f'sock_{NAME}_color']['rgba'], (3, 2, 200))
    _w, _h, own = studio.picture(game.root, game.index, f'{FOLDER}/pant_{NAME}_base_color', 64)
    assert got[f'pant_{NAME}_base_color']['rgba'][3::4] == own[3::4], 'the cloth map stays the game\'s'
    assert not any(got[f'branding_pant_{NAME}_0_color']['rgba']), 'clear takes the pants logos off'
    helmet = got[f'helmetlogo_{NAME}_0_color']['rgba']
    assert helmet[3] == 0 and helmet[(16 * 64 + 32) * 4 + 3] == 255, 'the crest in the middle, see-through round it'
    assert report['left_out'] == []


def test_the_games_own_logos_stay_on_the_painted_sheet():
    base, colour = bytearray(b'\x10\x10\x10\xff' * 16), bytearray(b'\x10\x10\x10\xff' * 16)
    colour[5 * 4:5 * 4 + 3] = colour[10 * 4:10 * 4 + 3] = b'\xf0\xf0\xf0'
    out = bytearray(b'\x01\x02\x03\xff' * 16)
    studio._game_logos(out, base, colour, 4, 4, (2, 2, 3, 3))
    assert out[20:23] == b'\xf0\xf0\xf0' and out[40:43] == b'\x01\x02\x03', 'a logo is copied, not in the place left out'
    assert out[:3] == b'\x01\x02\x03'


def test_pants_logos_stay_the_games_own_unless_asked(game):
    _kit(game)
    report, got = _kit_finish(game, {'pants': {'colour': 'main'}})
    _w, _h, own = studio.picture(game.root, game.index, f'{FOLDER}/branding_pant_{NAME}_0_color', 32)
    assert got[f'branding_pant_{NAME}_0_color']['rgba'] == own
    assert f'sock_{NAME}_color' not in got and f'helmetlogo_{NAME}_0_color' not in got, 'only what was asked for'
    assert report['left_out'] == []


def test_what_an_outfit_does_not_have_is_said_and_the_rest_is_made(game, monkeypatch):
    _kit(game, but=('sock_{}_base_color', 'helmetlogo_{}_0_color'))
    real = suite_texture.can_write
    monkeypatch.setattr(suite_texture, 'can_write', lambda slot, fmt: not slot.endswith(f'pant_{NAME}_color') and real(slot, fmt))
    report, got = _kit_finish(game, {'pants': {'colour': 'main', 'logos': 'crest'}, 'socks': {'colour': 'main'}, 'helmet': {'logo': 'crest'}})
    assert f'pant_{NAME}_base_color' in got and f'sock_{NAME}_color' in got and f'pant_{NAME}_color' not in got
    said = ' '.join(report['left_out'])
    assert 'no sock sheet without logos' in said and 'no helmet logo picture' not in said and f'cannot write pant_{NAME}_color' in said
    assert 'no crest picture' in said, 'no crest layer: said, not failed'


def test_a_design_without_gear_gives_what_it_gave_before(game):
    painted = {'base': png(64, 64, (9, 80, 70, 255)), 'colour': png(64, 64, (9, 80, 70, 255)), 'font': None}
    first = finish(game, painted)[0]
    _kit(game)
    report, got = _kit_finish(game, {}, {'pant': None, 'sock': None})
    assert set(got) == {n[:-4] for n in os.listdir(first) if n.endswith('.png')}
