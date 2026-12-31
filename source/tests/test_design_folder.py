"""Design folders (app/design_folder.py) on made-up game files: save, load, check, and the Suite's own apply and undo."""
import json
import os
import struct
import zlib

import pytest

from overtime_roster.app import design_folder as D, suite_engine, suite_gen4b, suite_image, suite_texture
from overtime_roster.app.suite_common import SuiteError
from test_suite_textures import G1, G2, G3, _apply_root, _pattern_png, _slot_spec, _tx_kw

GAME = '01.60'


def game(tmp_path, specs=None):
    specs = specs or [_slot_spec('tex/one', w=8, h=8, fmt=66, block=16, guid=G1),
                      _slot_spec('tex/two', w=8, h=8, fmt=0, block=8, guid=G2)]
    root, index = _apply_root(tmp_path, specs)
    rows = {r['slot']: r for r in suite_texture.scan_slots(index, root, cache_dir='')['rows']}
    return root, index, rows


def files(root):
    out = {}
    for top, _dirs, names in os.walk(root):
        for name in names:
            with open(os.path.join(top, name), 'rb') as f:
                out[os.path.join(top, name)] = f.read()
    return out


def test_save_writes_pictures_guides_and_design_json(tmp_path):
    root, index, rows = game(tmp_path)
    folder = tmp_path / 'design'
    design = D.save_folder(root, index, rows.values(), folder, GAME)
    assert design['format'] == D.FORMAT and design['game'] == GAME
    assert sorted(i['file'] for i in design['items']) == ['one.png', 'two.png']
    one = next(i for i in design['items'] if i['slot'] == 'tex/one')
    assert (one['w'], one['h'], one['fmt'], one['layer']) == (8, 8, 'bc7', 0)
    assert one['see_through'] in (D.ALPHA_NONE, D.ALPHA_USED) and one['see_through_means']
    picture = suite_image.read_image(str(folder / 'one.png'))
    assert D.fingerprint(8, 8, picture['rgba']) == one['original']
    assert (folder / 'guides' / 'one.png').is_file()            # the guide is its own picture
    assert picture['rgba'] != suite_image.read_image(str(folder / 'guides' / 'one.png'))['rgba']
    readme = (folder / D.README).read_text(encoding='utf-8')
    assert 'Keep them on your PC' in readme and 'one.png' in readme
    assert 'Tools, Drafts' in readme and 'Load my design' not in readme       # the page that reads it back, by the name it has
    assert json.loads((folder / D.FILE).read_text(encoding='utf-8')) == design


def test_saved_and_loaded_without_a_change_says_nothing_changed_and_applies_nothing(tmp_path):
    root, index, rows = game(tmp_path)
    folder = tmp_path / 'design'
    D.save_folder(root, index, rows.values(), folder, GAME)
    before = files(root)
    result = D.load_folder(folder, rows, GAME)
    assert result['message'] == 'Nothing changed.' and result['problems'] == [] and result['changed'] == []
    assert D.replacements(result) == []
    assert {i['status'] for i in result['items']} == {'same'}
    assert files(root) == before


def test_one_changed_picture_comes_back_in_its_slot_and_undo_returns_the_original(tmp_path):
    root, index, rows = game(tmp_path)
    folder = tmp_path / 'design'
    D.save_folder(root, index, rows.values(), folder, GAME)
    _pattern_png(folder / 'one.png', 8, 8, 5)                    # the player paints one picture
    stock_one = suite_texture.read_slot(root, index, 'tex/one')['chunk']
    stock_two = suite_texture.read_slot(root, index, 'tex/two')['chunk']
    result = D.load_folder(folder, rows, GAME)
    assert result['message'] == '1 picture changed.'
    assert [(s, l) for s, l, _p in result['changed']] == [('tex/one', 0)]
    swaps = D.replacements(result)
    assert swaps == [('tex/one', str(folder / 'one.png'))]
    expected = suite_texture.build_texture(root, index, 'tex/one', source=swaps[0][1])
    backups = tmp_path / 'backups'
    suite_texture.apply_textures(root, str(backups), index, swaps, oodle=None, **_tx_kw())
    fresh = suite_gen4b.build_index(root)
    assert suite_texture.read_slot(root, fresh, 'tex/one')['chunk'] == expected != stock_one
    assert suite_texture.read_slot(root, fresh, 'tex/two')['chunk'] == stock_two
    assert suite_engine.undo_last(root, str(backups), **_tx_kw())['ok'] is True
    fresh = suite_gen4b.build_index(root)
    assert suite_texture.read_slot(root, fresh, 'tex/one')['chunk'] == stock_one
    assert suite_texture.read_slot(root, fresh, 'tex/two')['chunk'] == stock_two


def _header_png(w, h):
    """A PNG with only a real header and one tiny row: enough for the size check, no 64 MB picture in memory."""
    ihdr = struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0)
    chunk = lambda kind, data: struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    return D.PNG_SIG + chunk(b'IHDR', ihdr) + chunk(b'IDAT', zlib.compress(b'\0')) + chunk(b'IEND', b'')


def _hand_made(folder, item, game=GAME):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / D.FILE).write_text(json.dumps({'format': D.FORMAT, 'version': 1, 'game': game, 'items': [item]}),
                                 encoding='utf-8')


def test_a_4096_picture_for_a_2048_slot_gets_one_sentence(tmp_path):
    folder = tmp_path / 'design'
    _hand_made(folder, {'slot': 'tex/big', 'layer': 0, 'file': 'big.png', 'w': 2048, 'h': 2048, 'original': 'x'})
    (folder / 'big.png').write_bytes(_header_png(4096, 4096))
    result = D.load_folder(folder, {'tex/big': {'slot': 'tex/big', 'w': 2048, 'h': 2048, 'fmt': 'bc1'}}, GAME)
    assert result['problems'] == ['big.png is 4096 by 4096, but this texture needs 2048 by 2048. Make it that size: '
                                  'Overtime never stretches a picture by itself.']
    assert result['changed'] == [] and D.replacements(result) == []


def test_a_jpg_named_png_gets_one_sentence(tmp_path):
    root, index, rows = game(tmp_path)
    folder = tmp_path / 'design'
    D.save_folder(root, index, [rows['tex/one']], folder, GAME)
    (folder / 'one.png').write_bytes(b'\xff\xd8\xff\xe0' + b'\0' * 64)
    result = D.load_folder(folder, rows, GAME)
    assert result['problems'] == ['one.png is a JPG picture with a .png name. Save it as a real PNG and load it again.']
    assert result['changed'] == []


def test_a_missing_file_gets_one_sentence(tmp_path):
    root, index, rows = game(tmp_path)
    folder = tmp_path / 'design'
    D.save_folder(root, index, [rows['tex/one']], folder, GAME)
    os.remove(folder / 'one.png')
    result = D.load_folder(folder, rows, GAME)
    assert result['problems'] == ['one.png is not in the folder any more. Put it back, or save a new design folder.']


def test_a_folder_from_another_game_version_gets_one_sentence(tmp_path):
    root, index, rows = game(tmp_path)
    folder = tmp_path / 'design'
    D.save_folder(root, index, rows.values(), folder, '01.00')
    _pattern_png(folder / 'one.png', 8, 8, 5)
    result = D.load_folder(folder, rows, GAME)
    assert result['problems'] == ['This design was made for game version 01.00, and this game is 01.60. Save a new '
                                  'design folder for this game.']
    assert result['changed'] == []


def test_no_design_json_or_a_damaged_one_is_refused_plainly(tmp_path):
    (tmp_path / 'empty').mkdir()
    with pytest.raises(SuiteError, match='has no design.json'):
        D.load_folder(tmp_path / 'empty', {}, GAME)
    (tmp_path / 'bad').mkdir()
    (tmp_path / 'bad' / D.FILE).write_text('{"format": "something else"}', encoding='utf-8')
    with pytest.raises(SuiteError, match='damaged or not one Overtime made'):
        D.load_folder(tmp_path / 'bad', {}, GAME)


def test_a_picture_is_matched_by_name_when_design_json_names_another_file(tmp_path):
    root, index, rows = game(tmp_path)
    folder = tmp_path / 'design'
    D.save_folder(root, index, [rows['tex/one']], folder, GAME)
    design = json.loads((folder / D.FILE).read_text(encoding='utf-8'))
    design['items'][0]['file'] = 'renamed in an art program.png'
    (folder / D.FILE).write_text(json.dumps(design), encoding='utf-8')
    _pattern_png(folder / 'one.png', 8, 8, 9)
    result = D.load_folder(folder, rows, GAME)
    assert [(s, os.path.basename(p)) for s, _l, p in result['changed']] == [('tex/one', 'one.png')]


def test_a_file_name_cannot_leave_the_folder(tmp_path):
    root, index, rows = game(tmp_path)
    (tmp_path / 'one.png').write_bytes(b'outside')
    folder = tmp_path / 'design'
    _hand_made(folder, {'slot': 'tex/zzz', 'layer': 0, 'file': '../one.png', 'w': 8, 'h': 8, 'original': 'x'})
    with pytest.raises(SuiteError, match='damaged'):        # refused whole: before, only this picture was passed over
        D.load_folder(folder, {'tex/zzz': rows['tex/one'] | {'slot': 'tex/zzz'}}, GAME)


def test_maps_are_left_out_unless_asked(tmp_path):
    spec = _slot_spec('content/characters/player/jersey_normal', w=8, h=8, fmt=63, block=16, guid=G3)
    root, index, rows = game(tmp_path, [spec])
    with pytest.raises(SuiteError, match='not a colour picture'):
        D.save_folder(root, index, rows.values(), tmp_path / 'design', GAME)


def test_a_layered_texture_gives_one_picture_per_layer(tmp_path):
    spec = _slot_spec('tex/array', w=8, h=8, slices=2, fmt=66, block=16, guid=G1)
    root, index, rows = game(tmp_path, [spec])
    folder = tmp_path / 'design'
    design = D.save_folder(root, index, rows.values(), folder, GAME)
    assert [i['file'] for i in design['items']] == ['array_layer0.png', 'array_layer1.png']
    _pattern_png(folder / 'array_layer1.png', 8, 8, 3)
    result = D.load_folder(folder, rows, GAME)
    assert D.replacements(result) == [('tex/array', {'layers': {1: str(folder / 'array_layer1.png')}})]
    suite_texture.plan_textures(root, index, D.replacements(result))       # the Suite accepts it as it is


def test_see_through_parts_in_a_solid_texture_are_noted(tmp_path):
    root, index, rows = game(tmp_path)
    folder = tmp_path / 'design'
    design = D.save_folder(root, index, [rows['tex/one']], folder, GAME)
    assert design['items'][0]['see_through'] == D.ALPHA_NONE or pytest.skip('this made-up texture is see-through')
    rgba = bytearray(suite_image.read_image(str(folder / 'one.png'))['rgba'])
    rgba[3] = 0
    (folder / 'one.png').write_bytes(suite_image.write_png(8, 8, bytes(rgba)))
    result = D.load_folder(folder, rows, GAME)
    assert result['notes'] == ['one.png has see-through parts, but this texture does not use them: they will show as solid.']


def test_pictures_of_the_same_name_say_which_they_are(monkeypatch, tmp_path):
    rows = [{'slot': f'ui/teamlogos/{size}/t9', 'fmt': 'bc7'} for size in ('small', 'large')] + [{'slot': 'ui/other', 'fmt': 'bc7'}]

    class Res:
        width = height = 4
        slices = 1
    monkeypatch.setattr(D, '_decoded_layers', lambda *_a, **_k: (Res, [bytes((1, 2, 3, 255)) * 16]))
    design = D.save_folder('', {}, rows, tmp_path / 'd', '01.60')
    assert [i['file'] for i in design['items']] == ['small_t9.png', 'large_t9.png', 'other.png']


def test_a_folder_that_holds_something_is_never_written_into(tmp_path):
    """The player's own painting in a folder of the same name is not written over: save_folder takes an empty folder only."""
    root, index, rows = game(tmp_path)
    folder = tmp_path / 'design'
    folder.mkdir()
    (folder / 'one.png').write_bytes(b'my painting')
    with pytest.raises(SuiteError, match='empty folder'):
        D.save_folder(root, index, rows.values(), folder, GAME)
    assert files(folder) == {str(folder / 'one.png'): b'my painting'}
