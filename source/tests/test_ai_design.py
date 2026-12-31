"""The bridge's texture actions (ai/design.py) on made-up game files. Every file they write is watched: all of it is in the
drafts folder, and the modules that write the game are never loaded."""
import base64
import json
import os
import pathlib
import subprocess
import sys

import pytest

import fake_gen4b
from fake_builds import make_build
from overtime_roster.ai import actions, design as A, mcp
from overtime_roster.app import builds, suite_image
from test_suite_textures import G1, G2, G3, _apply_root, _pattern_png, _slot_spec

SOURCE = pathlib.Path(actions.__file__).parents[2]


def made_up_game(tmp_path):
    specs = [_slot_spec('tex/centerice', w=8, h=8, fmt=66, block=16, guid=G1),
             _slot_spec('tex/crest', w=8, h=8, fmt=0, block=8, guid=G2),
             _slot_spec('content/characters/player/jersey_normal', w=8, h=8, fmt=63, block=16, guid=G3)]
    root, _index = _apply_root(tmp_path, specs, name='game-root')
    root = pathlib.Path(root)
    (root / 'game' / 'eboot.bin').write_bytes(b'\x7fELF-stub')
    for folder, version in (('game', '01.00'), ('game-UPDATE', '01.60')):
        (root / folder / 'sce_sys').mkdir(parents=True, exist_ok=True)
        (root / folder / 'sce_sys' / 'param.sfo').write_bytes(
            fake_gen4b._sfo({'TITLE_ID': 'CUSA37933', 'APP_VER': version, 'APP_TYPE': '1'}))
    build = make_build(tmp_path / 'native', 'hajdeo-vram', game=False)
    (build / builds.TALL_NATIVE).write_text('x')
    (build / 'user' / 'game_path.txt').write_text(str(root / 'game' / 'eboot.bin'), encoding='utf-8')
    return root, build


@pytest.fixture
def game(tmp_path, monkeypatch):
    root, build = made_up_game(tmp_path)
    monkeypatch.setenv('OT24_VRAM_ROOT', str(build))
    monkeypatch.setattr(builds, '_file_version', lambda path: '1.1.5')
    return root


def call(bridge, action, **args):
    return actions.BY_NAME[action].run(bridge, **args)


def png64(w, h, shift=3):
    rgba = bytearray(w * h * 4)
    for i in range(w * h):
        rgba[i * 4:i * 4 + 4] = bytes(((i * 31 + shift) % 256, (i * 7) % 256, shift % 256, 255))
    return base64.b64encode(suite_image.write_png(w, h, bytes(rgba))).decode('ascii')


def test_every_texture_action_is_there():
    assert {a.name for a in A.ACTIONS} == {'list_slots', 'slot_info', 'start_design', 'add_picture', 'check_design',
                                           'preview'}
    assert set(actions.BY_NAME) >= {a.name for a in A.ACTIONS}


def test_list_and_describe_slots_without_maps(game):
    bridge = actions.Bridge()
    found = call(bridge, 'list_slots', words='')
    assert [s['slot'] for s in found['slots']] == ['tex/centerice', 'tex/crest']      # the normal map is left out
    assert 'content/characters/player/jersey_normal' in [s['slot'] for s in call(bridge, 'list_slots', maps=True)['slots']]
    info = call(bridge, 'slot_info', slot='tex/crest')
    assert (info['w'], info['h'], info['format']) == (8, 8, 'bc1') and 'exactly 8 by 8' in info['picture']
    with pytest.raises(actions.ActionError):
        call(bridge, 'slot_info', slot='tex/none')


def test_a_whole_design_round_trip_in_the_drafts_folder(game, tmp_path):
    bridge = actions.Bridge()
    before = {p: p.read_bytes() for p in game.rglob('*') if p.is_file()}
    started = call(bridge, 'start_design', name='center ice', slots=['tex/centerice', 'tex/crest'])
    folder = tmp_path / 'app' / 'drafts' / 'designs' / 'center ice'
    assert started['design'] == 'center ice' and (folder / 'design.json').is_file() and (folder / 'guides').is_dir()
    assert call(bridge, 'check_design', design='center ice')['message'] == 'Nothing changed.'
    call(bridge, 'add_picture', design='center ice', file='centerice.png', png_base64=png64(8, 8))
    checked = call(bridge, 'check_design', design='center ice')
    assert checked['message'] == '1 picture changed.' and checked['problems'] == []
    seen = call(bridge, 'preview', design='center ice', file='centerice.png')
    assert base64.b64decode(seen['image_png']).startswith(b'\x89PNG')
    assert {p: p.read_bytes() for p in game.rglob('*') if p.is_file()} == before        # the game is untouched


@pytest.mark.parametrize('data, says', [
    (png64(16, 16), 'is 16 by 16'),
    (base64.b64encode(b'\xff\xd8\xff\xe0' + bytes(64)).decode(), 'JPG'),
    (base64.b64encode(b'GIF89a' + bytes(64)).decode(), 'not a PNG'),
    ('***', 'not base64'),
])
def test_a_wrong_picture_is_refused_with_one_sentence(game, data, says):
    bridge = actions.Bridge()
    call(bridge, 'start_design', name='d', slots=['tex/crest'])
    with pytest.raises(actions.ActionError, match=says):
        call(bridge, 'add_picture', design='d', file='crest.png', png_base64=data)


@pytest.mark.parametrize('name', ['../x', '..', 'a/b', 'a\\b', '', '.hidden'])
def test_design_names_cannot_leave_the_drafts_folder(game, name):
    bridge = actions.Bridge()
    with pytest.raises(actions.ActionError):
        call(bridge, 'start_design', name=name, slots=['tex/crest'])
    for action in ('check_design',):
        with pytest.raises(actions.ActionError):
            call(bridge, action, design=name)


def test_a_file_name_cannot_leave_the_design(game):
    bridge = actions.Bridge()
    call(bridge, 'start_design', name='d', slots=['tex/crest'])
    with pytest.raises(actions.ActionError, match='no picture called'):
        call(bridge, 'add_picture', design='d', file='../../escape.png', png_base64=png64(8, 8))


def test_maps_need_to_be_asked_for(game):
    with pytest.raises(actions.ActionError, match='not a colour picture'):
        call(actions.Bridge(), 'start_design', name='d', slots=['content/characters/player/jersey_normal'])


def test_preview_goes_out_as_an_image_over_mcp(game):
    server = mcp.Server()
    server.handle({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                   'params': {'name': 'start_design', 'arguments': {'name': 'p', 'slots': ['tex/crest']}}})
    reply = server.handle({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call',
                           'params': {'name': 'preview', 'arguments': {'design': 'p', 'file': 'crest.png'}}})
    kinds = [c['type'] for c in reply['result']['content']]
    assert kinds == ['text', 'image'] and 'image_png' not in reply['result']['content'][0]['text']


WATCH = r'''
import json, os, sys
writes = []
FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
def hook(event, args):
    if event == 'open' and args and isinstance(args[0], (str, bytes, os.PathLike)):
        mode, flags = (args[1] if len(args) > 1 else None), (args[2] if len(args) > 2 else 0)
        if (isinstance(mode, str) and set(mode) & set('wax+')) or (isinstance(flags, int) and flags & FLAGS):
            writes.append(('open', os.fsdecode(args[0])))
    elif event in ('os.remove', 'os.rename', 'os.replace', 'os.mkdir', 'os.rmdir', 'os.truncate', 'shutil.rmtree',
                   'shutil.copyfile', 'shutil.move', 'os.symlink', 'os.link', 'os.chmod'):
        for a in args[:2]:
            if isinstance(a, (str, bytes, os.PathLike)):
                writes.append((event, os.fsdecode(a)))
    elif event in ('subprocess.Popen', 'os.system', 'os.startfile', 'os.exec', 'os.spawn'):
        writes.append((event, str(args[:1])))
sys.addaudithook(hook)
from overtime_roster.ai import mcp
from overtime_roster.app import builds
builds._file_version = lambda path: '1.1.5'
server = mcp.Server()
results = []
for name, args in json.loads(sys.argv[1]):
    r = server.handle({'jsonrpc': '2.0', 'id': len(results), 'method': 'tools/call', 'params': {'name': name, 'arguments': args}})
    results.append(r['result']['isError'] if 'result' in r else r)
print(json.dumps({'writes': writes, 'errors': results,
                  'modules': sorted(m for m in sys.modules if m.startswith('overtime_roster'))}))
'''


def test_every_write_of_every_action_is_in_the_drafts_folder(tmp_path):
    root, build = made_up_game(tmp_path)
    app = tmp_path / 'app'
    script = tmp_path / 'scripts' / 'watch.py'
    script.parent.mkdir()
    script.write_text(WATCH, encoding='utf-8')
    calls = [('app_status', {}), ('list_builds', {}), ('last_log', {'which': 'error'}), ('list_presets', {}),
             ('list_drafts', {}), ('list_slots', {'words': 'crest'}), ('list_slots', {'maps': True}),
             ('slot_info', {'slot': 'tex/crest'}), ('start_design', {'name': 'w', 'slots': ['tex/centerice', 'tex/crest']}),
             ('add_picture', {'design': 'w', 'file': 'crest.png', 'png_base64': png64(8, 8)}),
             ('check_design', {'design': 'w'}), ('preview', {'design': 'w', 'file': 'crest.png'})]
    env = {**os.environ, 'OT24_APP_DIR': str(app), 'OT24_VRAM_ROOT': str(build), 'PYTHONDONTWRITEBYTECODE': '1',
           'PYTHONPATH': str(SOURCE)}
    env.pop('OT24_HILALS_ROOT', None)
    done = subprocess.run([sys.executable, '-B', str(script), json.dumps(calls)], cwd=str(tmp_path), env=env,
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout.strip().splitlines()[-1])
    assert out['errors'] == [False] * len(calls), out['errors']
    drafts = os.path.realpath(app / 'drafts')
    above = {os.path.realpath(app), os.path.realpath(app.parent)}       # making the app's own folder on the way is fine

    def inside(event, path):
        real = os.path.realpath(path)
        return real == drafts or real.startswith(drafts + os.sep) or event == 'os.mkdir' and real in above
    outside = [(e, p) for e, p in out['writes'] if not inside(e, p)]
    assert outside == [], outside
    assert out['writes']                                  # the watch saw the design's own files being written
    loaded = set(out['modules'])
    assert not loaded & actions.NEVER
    assert loaded <= actions.ALLOWED | actions.SUITE_READ | actions.MAKERS, sorted(loaded - actions.ALLOWED - actions.SUITE_READ - actions.MAKERS)


def test_the_bridge_code_never_names_a_game_writer():
    """No name, attribute or import in the bridge's code (or the design folder's) reaches a function that writes the game."""
    import ast
    banned = {'apply_textures', 'restore_textures', 'plan_textures', 'build_texture', 'write_transaction', 'suite_engine',
              'suite_keep', 'undo_last', 'restore_stock', 'plan_chunks'}
    for path in [*(SOURCE / 'overtime_roster' / 'ai').glob('*.py'), SOURCE / 'overtime_roster' / 'app' / 'design_folder.py']:
        used = set()
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if isinstance(node, ast.Name):
                used.add(node.id)
            elif isinstance(node, ast.Attribute):
                used.add(node.attr)
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                used |= {a.name.split('.')[-1] for a in node.names} | {(getattr(node, 'module', '') or '').split('.')[-1]}
        assert not used & banned, (path.name, used & banned)


# --- a changed design.json, links: nothing leaves the design's folder ------------------------------------------------

def _start(game, tmp_path, name='d'):
    bridge = actions.Bridge()
    call(bridge, 'start_design', name=name, slots=['tex/crest'])
    return bridge, tmp_path / 'app' / 'drafts' / 'designs' / name


def _rename_in_json(folder, **change):
    path = folder / 'design.json'
    design = json.loads(path.read_text(encoding='utf-8'))
    design['items'][0].update(change)
    path.write_text(json.dumps(design), encoding='utf-8')


BAD_NAMES = ['../../../OUTSIDE.png', '..\\..\\..\\OUTSIDE.png', 'C:\\OUTSIDE.png', 'C:OUTSIDE.png',
             '\\\\server\\share\\x.png', 'crest.png:hidden', 'guides/crest.png', '..', '.', '', 'design.json', 'con.png',
             'crest.png ', 'cre\x00st.png']


def _everything(top):
    return {p: p.read_bytes() for p in top.rglob('*') if p.is_file()}


@pytest.mark.parametrize('bad', BAD_NAMES)
def test_a_changed_design_json_cannot_send_a_picture_or_a_preview_outside(game, tmp_path, bad):
    bridge, folder = _start(game, tmp_path)
    (tmp_path / 'app' / 'OUTSIDE.png').write_bytes(base64.b64decode(png64(8, 8, 9)))
    _rename_in_json(folder, file=bad)
    before = _everything(tmp_path)
    for action, more in (('add_picture', {'png_base64': png64(8, 8)}), ('preview', {}), ):
        with pytest.raises(actions.ActionError, match='damaged'):
            call(bridge, action, design='d', file=bad, **more)
    with pytest.raises(actions.ActionError, match='damaged'):
        call(bridge, 'check_design', design='d')
    assert _everything(tmp_path) == before


@pytest.mark.parametrize('bad', ['../x.png', 'guides/../../x.png', 'guides\\x.png', 'x.png', 'C:\\x.png', 'guides/a.png:b', 7])
def test_a_changed_guide_name_is_refused(game, tmp_path, bad):
    bridge, folder = _start(game, tmp_path)
    _rename_in_json(folder, guide=bad)
    with pytest.raises(actions.ActionError, match='damaged'):
        call(bridge, 'check_design', design='d')


def _junction(link, target):
    if os.name != 'nt':
        pytest.skip('junctions are Windows\' own')
    subprocess.run(['cmd', '/c', 'mklink', '/J', str(link), str(target)], check=True, capture_output=True)


def test_a_design_that_is_a_junction_is_refused(game, tmp_path):
    bridge, folder = _start(game, tmp_path)
    away = tmp_path / 'away'
    folder.rename(away)
    _junction(folder, away)
    before = _everything(away)
    for action, more in (('add_picture', {'file': 'crest.png', 'png_base64': png64(8, 8)}), ('preview', {'file': 'crest.png'}),
                         ('check_design', {})):
        with pytest.raises(actions.ActionError):
            call(bridge, action, design='d', **more)
    assert _everything(away) == before


def test_a_picture_that_is_a_link_is_not_read_or_replaced(game, tmp_path):
    bridge, folder = _start(game, tmp_path)
    secret = tmp_path / 'secret.png'
    secret.write_bytes((folder / 'crest.png').read_bytes())
    (folder / 'crest.png').unlink()
    try:
        os.symlink(secret, folder / 'crest.png')
    except OSError:                     # Windows without developer mode: a junction is the link a player's PC can have
        away = tmp_path / 'away'
        away.mkdir()
        _junction(folder / 'crest.png', away)
    for action, more in (('add_picture', {'png_base64': png64(8, 8)}), ('preview', {})):
        with pytest.raises(actions.ActionError, match='link'):
            call(bridge, action, design='d', file='crest.png', **more)
    assert call(bridge, 'check_design', design='d')['problems']


def test_a_full_size_jersey_picture_fits_in_one_message(game):
    """A 2048 by 2048 picture with much detail is several MB as text: it must not be refused as too long."""
    big = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': 'add_picture', 'arguments': {
        'design': 'none', 'file': 'x.png', 'png_base64': 'A' * (20 << 20)}}})
    import io
    out = io.StringIO()
    mcp.serve(mcp.Server(), io.StringIO(big + '\n'), out)
    assert 'No design called none' in out.getvalue()


def test_a_helper_looks_for_the_unpacking_library_and_says_when_it_is_missing(game, monkeypatch):
    from overtime_roster.app import suite_oodle
    asked = []
    monkeypatch.setattr(suite_oodle, 'discover', lambda: asked.append(1))
    monkeypatch.setattr(suite_oodle, 'status', lambda: {'ok': False, 'problem': 'Put it beside the exe.', 'path': '', 'sha256': ''})
    assert 'Put it beside the exe.' in call(actions.Bridge(), 'list_slots')['note'] and asked


def test_see_through_parts_are_grey_in_a_preview_and_never_hidden_colour():
    seen = A._on_grey(bytes((255, 0, 200, 0, 10, 20, 30, 255, 200, 200, 200, 128)), 3, 1)
    assert seen[0] == seen[1] == seen[2] and seen[3::4] == b'\xff\xff\xff' and seen[4:7] == bytes((10, 20, 30)) and 160 < seen[8] < 180
    assert A.suite_image.solid(bytes((1, 2, 3, 36))) == bytes((1, 2, 3, 255))


def test_only_the_slots_that_match_the_most_words_are_listed(game):
    found = call(actions.Bridge(), 'list_slots', words='tex crest')
    assert (found['found'], [s['slot'] for s in found['slots']]) == (1, ['tex/crest'])
    assert call(actions.Bridge(), 'list_slots', words='nosuchword')['found'] == 0


def test_a_picture_is_not_written_through_a_link_at_its_temp_name(game, tmp_path):
    """Like REVIEW-B B04 for a design folder: crest.png.ot24-tmp as a link made add_picture write into the link's target."""
    bridge, folder = _start(game, tmp_path)
    outside = tmp_path / 'notes.txt'
    outside.write_text('mine')
    try:
        os.symlink(outside, folder / 'crest.png.ot24-tmp')
    except OSError:
        pytest.skip('no symbolic links here')
    before = (folder / 'crest.png').read_bytes()
    with pytest.raises(actions.ActionError, match='link'):
        call(bridge, 'add_picture', design='d', file='crest.png', png_base64=png64(8, 8))
    assert outside.read_text() == 'mine' and (folder / 'crest.png').read_bytes() == before
