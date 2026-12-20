"""app/emuinput.py: the Controllers and Keyboard windows on copies of the shipped files."""
import copy
import json
import os
import pathlib

import pytest

from overtime_roster.app import builds as B, configfile, emuinput as I, procs
from setup_kit import install, tree


@pytest.fixture
def b(tmp_path, monkeypatch):
    monkeypatch.setattr(procs, 'game_running', lambda: False)
    return B.read(str(install(tmp_path / 'v0.9.5', 'hajdeo')), 'hajdeo')


def text(b, name='default.ini'):
    return pathlib.Path(b.user_dir, 'input_config', name).read_bytes().decode()


def launcher_keys(t):
    """The keyboard bindings as the builds' launchers read them (Launcher.cs, LoadBindings)."""
    out, on = {}, False
    for line in map(str.strip, t.splitlines()):
        if line.startswith('# Keyboard bindings'):
            on = True
        elif line.startswith('# Controller bindings'):
            on = False
        elif on and '=' in line and not line.startswith('#'):
            k, v = line.split('=', 1)
            out[k.strip()] = v.strip()
    return out


@pytest.mark.parametrize('kind', ('pad', 'keys'))
def test_looking_and_saving_the_same_writes_nothing(b, kind):
    before = tree(b.root)
    v = I.view(b, kind)
    assert v['model'] == {**v['defaults'], **({'bindings': v['model']['bindings']} if kind == 'keys' else {})}
    I.save(b, kind, v['model'], v['rev'])
    assert tree(b.root) == before


def test_a_controller_button_changes_one_line_and_leaves_the_keyboard(b):
    start, v = text(b), I.view(b, 'pad')
    m = copy.deepcopy(v['model'])
    m['buttons']['cross'], m['buttons']['circle'] = 'circle', 'cross'
    m['deadzone']['left'] = [12, 120]
    I.save(b, 'pad', m, v['rev'])
    after = text(b)
    assert I.view(b, 'pad')['model'] == m and launcher_keys(after) == launcher_keys(start)
    body = [{x for x in t.splitlines() if '=' in x} for t in (start, after)]
    assert body[1] - body[0] == {'cross = circle', 'circle = cross', 'analog_deadzone = leftjoystick, 12, 120'}
    assert body[0] - body[1] == {'cross = cross', 'circle = circle', 'analog_deadzone = leftjoystick, 5, 127'}
    assert after.startswith(start.splitlines()[0]) and '\r\n' in after and '\n\n' not in after.replace('\r\n', '\r')


def test_keys_are_written_so_that_the_builds_launcher_still_reads_them(b):
    v = I.view(b, 'keys')
    m = copy.deepcopy(v['model'])
    m['bindings']['cross'] = ['g', 'kp2']
    m['bindings']['l2'] = ['lshift,e']
    I.save(b, 'keys', m, v['rev'])
    assert I.view(b, 'keys')['model'] == m and I.pad_model(text(b)) == I.DEFAULT_PAD
    keys = launcher_keys(text(b))
    assert keys['l2'] == 'lshift,e' and keys['cross'] == 'kp2' and keys['axis_left_x_minus'] == 'a' and len(keys) == 25
    assert 'mouse_to_joystick' not in text(b)       # nothing the player did not ask for


def test_lines_of_others_stay(b):
    path = pathlib.Path(b.user_dir, 'input_config', 'default.ini')
    path.write_bytes(path.read_bytes() + b'# my note \xe9\r\nkey_toggle = f, g\r\nl4 = l4\r\nanalog_deadzone = l2, 9, 127\r\n')
    v = I.view(b, 'pad')
    m = copy.deepcopy(v['model'])
    m['color'] = {'on': True, 'rgb': [1, 2, 3]}
    I.save(b, 'pad', m, v['rev'])
    raw = path.read_bytes()
    for line in (b'# my note \xe9', b'key_toggle = f, g', b'l4 = l4', b'analog_deadzone = l2, 9, 127', b'override_controller_color = true, 1, 2, 3'):
        assert line in raw


def test_an_emulator_key_changes_only_its_line_of_global_ini(b):
    start, v = text(b, 'global.ini'), I.view(b, 'keys')
    m = copy.deepcopy(v['model'])
    assert m['hotkeys']['hotkey_pause'] == 'f9' and m['hotkeys']['hotkey_quit'] == 'lctrl,lshift,end'
    m['hotkeys'].update(hotkey_pause='pausebreak', hotkey_show_fps='')
    default = text(b)
    I.save(b, 'keys', m, v['rev'])
    assert text(b) == default
    assert text(b, 'global.ini') == start.replace('hotkey_pause = f9', 'hotkey_pause = pausebreak').replace(
        'hotkey_show_fps = f10', 'hotkey_show_fps = unmapped')
    assert I.view(b, 'keys')['model'] == m


def test_nonsense_is_refused(b):
    v = I.view(b, 'keys')
    before = tree(b.root)
    for change in (lambda m: m['bindings'].update(cross=['notakey']), lambda m: m['bindings'].update(cross=['b']),
                   lambda m: m['bindings'].update(axis_left_x_plus=['mousewheelup']), lambda m: m['hotkeys'].update(hotkey_pause='f10'),
                   lambda m: m['hotkeys'].pop('hotkey_pause'), lambda m: m['bindings'].update(nothing=['b'])):
        m = copy.deepcopy(v['model'])
        change(m)
        with pytest.raises(I.InputError):
            I.save(b, 'keys', m, v['rev'])
    p = I.view(b, 'pad')
    p['model']['deadzone']['left'] = [90, 20]
    with pytest.raises(I.InputError):
        I.save(b, 'pad', p['model'], p['rev'])
    assert tree(b.root) == before


def test_running_or_changed_outside_nothing_is_written(b, monkeypatch):
    v = I.view(b, 'keys')
    m = copy.deepcopy(v['model'])
    m['hotkeys']['hotkey_pause'] = 'pausebreak'
    m['bindings']['cross'] = ['g']
    path = pathlib.Path(b.user_dir, 'input_config', 'global.ini')
    path.write_bytes(path.read_bytes() + b'# theirs\r\n')
    before = tree(b.root)
    with pytest.raises(configfile.ChangedError):
        I.save(b, 'keys', m, v['rev'])
    assert tree(b.root) == before
    monkeypatch.setattr(procs, 'game_running', lambda: True)
    v = I.view(b, 'keys')
    assert v['blocked']
    with pytest.raises(I.InputError, match='Close NHL 24'):
        I.save(b, 'keys', m, v['rev'])
    assert tree(b.root) == before


def test_the_games_own_file_when_the_build_is_set_to_it(b):
    cfg = json.loads(pathlib.Path(b.config).read_text(encoding='utf-8'))
    cfg['Input']['use_unified_input_config'] = False
    pathlib.Path(b.config).write_text(json.dumps(cfg), encoding='utf-8')
    v = I.view(b, 'pad')
    assert os.path.basename(v['path']) == 'CUSA37933.ini' and v['model'] == I.DEFAULT_PAD
    default = text(b)
    v['model']['buttons']['l3'] = 'unmapped'
    I.save(b, 'pad', v['model'], v['rev'])
    assert text(b) == default and launcher_keys(text(b, 'CUSA37933.ini')) == launcher_keys(default)
    assert I.view(b, 'pad')['model']['buttons']['l3'] == 'unmapped'
