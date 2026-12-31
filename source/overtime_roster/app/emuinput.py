"""A build's controller and keyboard bindings (user\\input_config): the Controllers and Keyboard windows in Settings. Overtime's
module for NHL 19, changed for the NHL 24 builds. The Settings builder owns it.

The emulator reads `default.ini` for every game while config.json's Input.use_unified_input_config is on (as it is in both
builds), else `<title>.ini`; `global.ini` holds its own keys (hotkeys). A line is `output = input` (up to three inputs joined
by commas, all held), `#` starts a comment, and headings are only comments to the emulator: a line belongs to the controller
or the keyboard by its inputs. The builds' launchers do go by the two stock headings, so those are kept as they are.

A save rewrites only its own kind of line (the controller's or the keyboard's, for what the window shows) and keeps every
other line where it was: comments, key toggles, the other window's lines. Nothing is written when nothing changed.

`battery_controller_color = true|false, <on battery>, <low>, <charging or full>` (three numbers a colour) lets the light on
the controller follow its battery. Only the Tallcedar-native build from 1.1.3 on knows it (follows()): for every other build
it is not offered, not written, and a line that is there is somebody else's and stays.
"""

import json
import os
import re

from . import builds, configfile, padbattery
from .configfile import SettingsError as InputError

LIGHT_LINE, LIGHT_FROM = 'battery_controller_color', (1, 1, 3)
LEVELS = ('battery', 'low', 'charging')          # the order of its colours

# --- names the emulator knows (src/input/input_handler.h, the same file in both builds) ---
PAD_BUTTONS = ('cross', 'circle', 'square', 'triangle', 'l1', 'r1', 'l2', 'r2', 'l3', 'r3', 'options', 'back',
               'pad_up', 'pad_down', 'pad_left', 'pad_right')
PAD_OTHER = ('share', 'touchpad_left', 'touchpad_center', 'touchpad_right', 'lpaddle_high', 'lpaddle_low',
             'rpaddle_high', 'rpaddle_low', 'qam', 'l4', 'r4', 'l5', 'r5', 'axis_left_x', 'axis_left_y',
             'axis_right_x', 'axis_right_y') + tuple(f'axis_{s}_{a}_{d}' for s in ('left', 'right')
                                                     for a in ('x', 'y') for d in ('plus', 'minus'))
PAD_INPUTS = frozenset(PAD_BUTTONS + PAD_OTHER)
_PUNCT = ('grave', 'tilde', 'exclamation', 'at', 'hash', 'dollar', 'percent', 'caret', 'ampersand', 'asterisk',
          'lparen', 'rparen', 'minus', 'underscore', 'equals', 'plus', 'lbracket', 'rbracket', 'lbrace', 'rbrace',
          'backslash', 'pipe', 'semicolon', 'colon', 'apostrophe', 'quote', 'comma', 'less', 'period', 'greater',
          'slash', 'question')
_SPECIAL = ('escape', 'printscreen', 'scrolllock', 'pausebreak', 'backspace', 'delete', 'insert', 'home', 'end',
            'pgup', 'pgdown', 'tab', 'capslock', 'enter', 'lshift', 'rshift', 'lctrl', 'rctrl', 'lalt', 'ralt',
            'lmeta', 'rmeta', 'lwin', 'rwin', 'space', 'up', 'down', 'left', 'right')
_KEYPAD = tuple(f'kp{i}' for i in range(10)) + ('kpperiod', 'kpcomma', 'kpslash', 'kpasterisk', 'kpminus', 'kpplus',
                                                 'kpequals', 'kpenter')
KEYS = frozenset(tuple('abcdefghijklmnopqrstuvwxyz0123456789') + tuple(f'f{i}' for i in range(1, 13))
                 + _PUNCT + _SPECIAL + _KEYPAD)
WHEEL = frozenset(('mousewheelup', 'mousewheeldown', 'mousewheelleft', 'mousewheelright'))
MOUSE = frozenset(('leftbutton', 'rightbutton', 'middlebutton', 'sidebuttonback', 'sidebuttonforward')) | WHEEL
KB_INPUTS = KEYS | MOUSE | {'unmapped'}

# --- what the views show ---
PAD_OUTPUTS = (('cross', 'Cross'), ('circle', 'Circle'), ('square', 'Square'), ('triangle', 'Triangle'),
               ('l1', 'L1'), ('r1', 'R1'), ('l2', 'L2'), ('r2', 'R2'), ('l3', 'L3'), ('r3', 'R3'),
               ('options', 'Options'), ('touchpad_center', 'Touchpad click'), ('pad_up', 'D-pad up'),
               ('pad_down', 'D-pad down'), ('pad_left', 'D-pad left'), ('pad_right', 'D-pad right'))
PAD_CHOICES = (('cross', 'Cross / A'), ('circle', 'Circle / B'), ('square', 'Square / X'), ('triangle', 'Triangle / Y'),
               ('l1', 'L1 / LB'), ('r1', 'R1 / RB'), ('l2', 'L2 / LT'), ('r2', 'R2 / RT'), ('l3', 'L3 (left stick)'),
               ('r3', 'R3 (right stick)'), ('options', 'Options / Start'), ('back', 'Touchpad / Back'),
               ('pad_up', 'D-pad up'), ('pad_down', 'D-pad down'), ('pad_left', 'D-pad left'),
               ('pad_right', 'D-pad right'), ('unmapped', 'Nothing'))
STICKS = ('left', 'right')
KEY_OUTPUTS = (('cross', 'Cross'), ('circle', 'Circle'), ('square', 'Square'), ('triangle', 'Triangle'),
               ('l1', 'L1'), ('r1', 'R1'), ('l2', 'L2'), ('r2', 'R2'), ('l3', 'L3'), ('r3', 'R3'),
               ('options', 'Options'), ('back', 'Share'), ('touchpad_left', 'Touchpad left'), ('touchpad_center', 'Touchpad click'),
               ('touchpad_right', 'Touchpad right'), ('pad_up', 'D-pad up'), ('pad_down', 'D-pad down'),
               ('pad_left', 'D-pad left'), ('pad_right', 'D-pad right'),
               ('axis_left_y_minus', 'Left stick up'), ('axis_left_y_plus', 'Left stick down'),
               ('axis_left_x_minus', 'Left stick left'), ('axis_left_x_plus', 'Left stick right'),
               ('axis_right_y_minus', 'Right stick up'), ('axis_right_y_plus', 'Right stick down'),
               ('axis_right_x_minus', 'Right stick left'), ('axis_right_x_plus', 'Right stick right'),
               ('leftjoystick_halfmode', 'Left stick half speed'),
               ('rightjoystick_halfmode', 'Right stick half speed'))
KEY_SLOTS, MAX_COMBO = 3, 3
# global.ini; the friends list is left out: it is for playing online
HOTKEYS = (('hotkey_fullscreen', 'Fullscreen on / off', 'f11'), ('hotkey_show_fps', "The emulator's FPS counter", 'f10'),
           ('hotkey_pause', 'Pause the emulator', 'f9'), ('hotkey_reload_inputs', 'Reload these bindings', 'f8'),
           ('hotkey_quit', 'Quit the game', 'lctrl,lshift,end'),
           ('hotkey_toggle_mouse_to_joystick', 'Mouse as a stick on / off', 'f7'),
           ('hotkey_toggle_mouse_to_gyro', 'Mouse as motion on / off', 'f6'),
           ('hotkey_toggle_mouse_to_touchpad', 'Mouse as touchpad on / off', 'delete'),
           ('hotkey_volume_up', 'Volume up', 'kpplus'), ('hotkey_volume_down', 'Volume down', 'kpminus'),
           ('hotkey_capture_frame', 'Screenshot', 'f12'), ('hotkey_screenshot_with_overlays', 'Screenshot with overlays', 'lalt,f12'),
           ('hotkey_emulator_settings', 'Emulator settings', 'f3'), ('hotkey_add_virtual_user', 'Add a player', 'f5'),
           ('hotkey_remove_virtual_user', 'Remove a player', 'f4'), ('hotkey_diag_mark', 'Mark a glitch in the log', 'f1'))
MOUSE_PARAMS = (('deadzone', 0.0, 1.0, 0.5), ('speed', 0.1, 5.0, 1.0), ('offset', 0.0, 1.0, 0.125))

# the maps the builds ship (release/user/input_config/default.ini; their launchers' Default keys)
DEFAULT_PAD = {'buttons': {o: ('back' if o == 'touchpad_center' else o) for o, _ in PAD_OUTPUTS},
               'sticks': {'left': 'left', 'right': 'right'},
               'deadzone': {'left': [5, 127], 'right': [5, 127]},
               'color': {'on': False, 'rgb': [0, 0, 255]}}
DEFAULT_KEYS = {'bindings': {
    'triangle': ['c'], 'circle': ['b'], 'cross': ['n'], 'square': ['v'], 'l1': ['q'], 'r1': ['u'], 'l2': ['e'], 'r2': ['o'],
    'l3': ['x'], 'r3': ['m'], 'options': ['enter'], 'back': ['backspace'], 'touchpad_center': ['space'],
    'pad_up': ['up'], 'pad_down': ['down'], 'pad_left': ['left'], 'pad_right': ['right'],
    'axis_left_x_minus': ['a'], 'axis_left_x_plus': ['d'], 'axis_left_y_minus': ['w'], 'axis_left_y_plus': ['s'],
    'axis_right_x_minus': ['j'], 'axis_right_x_plus': ['l'], 'axis_right_y_minus': ['i'], 'axis_right_y_plus': ['k']},
    'mouse': {'stick': 'none', 'params': [0.5, 1.0, 0.125]},
    'hotkeys': {name: combo for name, _label, combo in HOTKEYS}}

# the block headings: dropped with the block they head when a window rewrites it, then written again
PAD_HEAD, KEYS_HEAD = '# Controller bindings', '# Keyboard bindings'
DEADZONE_NOTE = '# Range of deadzones: 1 (almost none) to 127 (max)'
HEADINGS = {'pad': (PAD_HEAD.lower(), '# range of deadzones'),
            'keys': (KEYS_HEAD.lower(), '# alternatives for users without a keypad')}


# ---- files ---------------------------------------------------------------------------------------------------------
def unified(user_dir):
    """config.json's Input.use_unified_input_config (shadPS4's default: on)."""
    try:
        with open(os.path.join(user_dir, 'config.json'), encoding='utf-8-sig') as f:
            value = (json.load(f).get('Input') or {}).get('use_unified_input_config', True)
        return value is not False
    except (OSError, ValueError, AttributeError):
        return True


def input_file(user_dir):
    """The input file the emulator reads for NHL 24."""
    return os.path.join(user_dir, 'input_config', ('default' if unified(user_dir) else builds.TITLE_ID) + '.ini')


def global_file(user_dir):
    return os.path.join(user_dir, 'input_config', 'global.ini')


def _text(user_dir):
    """The input file's text as the emulator would read it: the game's file, else default.ini (which it copies), else the
    shipped defaults."""
    for path in (input_file(user_dir), os.path.join(user_dir, 'input_config', 'default.ini')):
        data, _rev = configfile.load(path)
        if data is not None:
            return decode(data)
    return default_text()


def decode(data):
    """Text that goes back to the same bytes: the file's own comments may be in any encoding."""
    return (data or b'').decode('utf-8', errors='surrogateescape')


def default_text():
    return '\r\n'.join(_keys_block(DEFAULT_KEYS, False) + [''] + _pad_block(DEFAULT_PAD)) + '\r\n'


# ---- lines ---------------------------------------------------------------------------------------------------------
def parse(line):
    """(output, [inputs]) for a binding line, ('#', []) for a comment or blank line. Inputs lose their ':N' pad id."""
    body = line.split('#', 1)[0]
    body = ''.join(body.split())
    if '=' not in body:
        return '#', []
    out, _, inp = body.partition('=')
    return out.lower(), [t.split(':', 1)[0].lower() for t in inp.split(',') if t]


def kind_of(line):
    """'pad', 'keys' or '' (anything a view leaves alone: comments, hotkeys, key toggles, other special lines)."""
    out, inputs = parse(line)
    if out == '#' or not inputs or out.startswith('hotkey_'):
        return ''
    if out in ('analog_deadzone', 'override_controller_color'):
        return 'pad'
    if out in ('mouse_to_joystick', 'mouse_movement_params'):
        return 'keys'
    if all(t in PAD_INPUTS for t in inputs):
        return 'pad'
    if all(t in KB_INPUTS for t in inputs):
        return 'keys'
    return ''


def _raw_value(line):
    return line.split('#', 1)[0].partition('=')[2]


def _numbers(line, count, cast=int):
    parts = [p.strip() for p in _raw_value(line).split(',')]
    try:
        return [cast(p) for p in parts[1:1 + count]] if len(parts) > count else None
    except ValueError:
        return None


# ---- the light that follows the battery ----------------------------------------------------------------------------
def follows(build):
    """Can this build's emulator let the controller's light follow the battery? By the version in the program itself."""
    return build.id == builds.VRAM and build.version_from == 'exe' and builds.version_key(build.version) >= LIGHT_FROM


def light(text):
    """(on, [nine numbers] or None) of the file's battery light line, or None when it has none. The last line counts."""
    found = None
    for line in text.splitlines():
        if parse(line)[0] == LIGHT_LINE:
            found = _raw_value(line).split(',')[0].strip().lower() == 'true', _numbers(line, 9)
    return found


def _nine(levels):
    return [int(levels[k][i:i + 2], 16) for k in LEVELS for i in (1, 3, 5)]


def _light_line(on, levels):
    return f'{LIGHT_LINE} = {"true" if on else "false"}, ' + ', '.join(map(str, _nine(levels)))


def recolour(build, levels):
    """Give the light the battery line's colours of now, when this build's light follows the battery. True: written."""
    path = input_file(build.user_dir)
    data, rev = configfile.load(path)
    if data is None or not follows(build):
        return False
    text = decode(data)
    now = light(text)
    if not now or not now[0] or now[1] == _nine(levels):
        return False
    line = _light_line(True, levels)
    rows = [line + row[len(row.rstrip('\r\n')):] if parse(row)[0] == LIGHT_LINE else row for row in text.splitlines(True)]
    configfile.write(build, path, _bytes(''.join(rows)), rev)
    return True


# ---- read ----------------------------------------------------------------------------------------------------------
def pad_model(text):
    m = json.loads(json.dumps(DEFAULT_PAD))
    m['buttons'] = {o: 'unmapped' for o, _ in PAD_OUTPUTS}
    seen = set()
    for line in text.splitlines():
        if kind_of(line) != 'pad':
            continue
        out, inputs = parse(line)
        if out == 'analog_deadzone':
            which = _raw_value(line).split(',')[0].strip().lower()
            nums = _numbers(line, 2)
            side = {'leftjoystick': 'left', 'rightjoystick': 'right'}.get(which)
            if side and nums:
                m['deadzone'][side] = [max(1, min(127, n)) for n in nums]
        elif out == 'override_controller_color':
            on = _raw_value(line).split(',')[0].strip().lower() == 'true'
            rgb = _numbers(line, 3)
            m['color'] = {'on': on, 'rgb': [max(0, min(255, n)) for n in rgb] if rgb else [0, 0, 255]}
        elif out in ('axis_left_x', 'axis_right_x') and len(inputs) == 1 and inputs[0] in ('axis_left_x', 'axis_right_x'):
            m['sticks'][out.split('_')[1]] = inputs[0].split('_')[1]
        elif out in m['buttons'] and out not in seen and len(inputs) == 1 and inputs[0] in dict(PAD_CHOICES):
            m['buttons'][out] = inputs[0]
            seen.add(out)
    return m


def keys_model(text):
    m = {'bindings': {o: [] for o, _ in KEY_OUTPUTS}, 'mouse': json.loads(json.dumps(DEFAULT_KEYS['mouse']))}
    for line in text.splitlines():
        if kind_of(line) != 'keys':
            continue
        out, inputs = parse(line)
        if out == 'mouse_to_joystick':
            m['mouse']['stick'] = inputs[0] if inputs and inputs[0] in ('left', 'right') else 'none'
        elif out == 'mouse_movement_params':
            nums = [p.strip() for p in _raw_value(line).split(',')]
            try:
                m['mouse']['params'] = [min(hi, max(lo, float(n))) for n, (_, lo, hi, _) in zip(nums, MOUSE_PARAMS)]
            except ValueError:
                pass
            if len(m['mouse']['params']) != len(MOUSE_PARAMS):
                m['mouse']['params'] = list(DEFAULT_KEYS['mouse']['params'])
        elif out in m['bindings'] and 'unmapped' not in inputs:
            m['bindings'][out].append(','.join(inputs))
    return m


def hotkeys(text):
    """{name: combo} of the emulator's own keys; '' for one set to nothing. It adds a missing one with its default at the next
    start, so a missing one is shown with it."""
    found = {}
    for line in text.splitlines():
        out, inputs = parse(line)
        if out.startswith('hotkey_') and inputs:
            found[out] = '' if 'unmapped' in inputs else ','.join(inputs)      # with two lines the last one is shown
    return {name: found.get(name, combo) for name, _label, combo in HOTKEYS}


def view(build, kind, levels=None):
    """What the Controllers ('pad') or Keyboard ('keys') window shows. `levels`: the battery line's three colours."""
    if kind not in ('pad', 'keys'):
        raise InputError('Unknown view.')
    user_dir = build.user_dir
    text, rev = _text(user_dir), configfile.load(input_file(user_dir))[1]
    base = {'kind': kind, 'path': input_file(user_dir), 'blocked': configfile.blocked(), 'rev': rev, 'build': build.name}
    if kind == 'pad':
        model, defaults = pad_model(text), DEFAULT_PAD
        if follows(build):
            levels, now = {**padbattery.COLOURS, **(levels or {})}, light(text)
            model['color'].update(battery=bool(now and now[0]), levels=levels)
            defaults = {**DEFAULT_PAD, 'color': {**DEFAULT_PAD['color'], 'battery': False, 'levels': levels}}
        return {**base, 'model': model, 'defaults': defaults, 'low': padbattery.LOW,
                'light': 'yes' if follows(build) else 'later' if build.id == builds.VRAM else '',
                'outputs': [list(o) for o in PAD_OUTPUTS], 'choices': [list(c) for c in PAD_CHOICES]}
    data, keys_rev = configfile.load(global_file(user_dir))
    return {**base, 'rev': [rev, keys_rev], 'model': {**keys_model(text), 'hotkeys': hotkeys(decode(data))},
            'defaults': DEFAULT_KEYS, 'outputs': [list(o) for o in KEY_OUTPUTS], 'slots': KEY_SLOTS,
            'hotkeys': [[name, label] for name, label, _combo in HOTKEYS], 'mouse_params': [list(p) for p in MOUSE_PARAMS]}


# ---- write ---------------------------------------------------------------------------------------------------------
def _pad_block(m, light_line=''):
    lines = [PAD_HEAD]
    lines += [f'{o} = {m["buttons"][o]}' for o, _ in PAD_OUTPUTS if m['buttons'][o] != 'unmapped']
    for side in STICKS:
        src = m['sticks'][side]
        lines += [f'axis_{side}_x = axis_{src}_x', f'axis_{side}_y = axis_{src}_y']
    lines.append(DEADZONE_NOTE)
    lines += [f'analog_deadzone = {side}joystick, {m["deadzone"][side][0]}, {m["deadzone"][side][1]}'
              for side in STICKS]
    c = m['color']
    lines.append(f'override_controller_color = {"true" if c["on"] else "false"}, {c["rgb"][0]}, {c["rgb"][1]}, '
                 f'{c["rgb"][2]}')
    if light_line:
        lines.append(light_line)
    return lines


def _keys_block(m, mouse=True):
    lines = [KEYS_HEAD]
    for o, _ in KEY_OUTPUTS:
        lines += [f'{o} = {combo}' for combo in m['bindings'].get(o, [])]
    if mouse:
        lines.append(f'mouse_to_joystick = {m["mouse"]["stick"]}')
        lines.append('mouse_movement_params = ' + ', '.join(f'{v:g}' for v in m['mouse']['params']))
    return lines


def _check_pad(m):
    if not isinstance(m, dict):
        raise InputError('Nothing to save.')
    choices = dict(PAD_CHOICES)
    b = m.get('buttons')
    if not isinstance(b, dict) or set(b) != {o for o, _ in PAD_OUTPUTS} or any(v not in choices for v in b.values()):
        raise InputError('A button is set to something the controller does not have.')
    s = m.get('sticks')
    if not isinstance(s, dict) or set(s) != set(STICKS) or any(v not in STICKS for v in s.values()):
        raise InputError('Each stick takes the left or the right stick.')
    d = m.get('deadzone')
    if not isinstance(d, dict) or set(d) != set(STICKS):
        raise InputError('Deadzones: two numbers per stick.')
    for side in STICKS:
        v = d[side]
        if (not isinstance(v, list) or len(v) != 2 or any(isinstance(n, bool) or not isinstance(n, int) for n in v)
                or not 1 <= v[0] <= v[1] <= 127):
            raise InputError(f'The {side} stick deadzone: from 1 to 127, the inner one not above the outer one.')
    c = m.get('color')
    if (not isinstance(c, dict) or not isinstance(c.get('on'), bool) or not isinstance(c.get('rgb'), list)
            or len(c['rgb']) != 3 or any(isinstance(n, bool) or not isinstance(n, int) or not 0 <= n <= 255
                                         for n in c['rgb'])):
        raise InputError('Lightbar colour: on or off and three numbers from 0 to 255.')
    color = {'on': c['on'], 'rgb': list(c['rgb'])}
    if 'battery' in c or 'levels' in c:
        levels = c.get('levels')
        if (not isinstance(c.get('battery'), bool) or not isinstance(levels, dict) or set(levels) != set(LEVELS)
                or any(not isinstance(v, str) or not re.fullmatch('#[0-9a-fA-F]{6}', v) for v in levels.values())):
            raise InputError('The light that follows the battery: on or off and three colours.')
        color.update(on=c['on'] and not c['battery'], battery=c['battery'], levels=dict(levels))    # one of the two, not both
    return {'buttons': dict(b), 'sticks': dict(s), 'deadzone': {k: list(v) for k, v in d.items()}, 'color': color}


def _check_keys(m):
    if not isinstance(m, dict) or not isinstance(m.get('bindings'), dict):
        raise InputError('Nothing to save.')
    labels = dict(KEY_OUTPUTS)
    clean, used = {}, {}
    for o, combos in m['bindings'].items():
        if o not in labels or not isinstance(combos, list) or len(combos) > max(KEY_SLOTS, 8):
            raise InputError('A binding is for something the game does not have.')
        clean[o] = []
        for combo in combos:
            names = [t.strip().lower() for t in combo.split(',')] if isinstance(combo, str) else []
            if not 1 <= len(names) <= MAX_COMBO or any(t not in KEYS | MOUSE for t in names) or len(set(names)) != len(names):
                raise InputError(f'{labels[o]}: "{combo}" is not a key the emulator knows.')
            if o.startswith('axis_') and any(t in WHEEL for t in names):
                raise InputError(f'{labels[o]}: the mouse wheel cannot move a stick.')
            key = ','.join(names)
            if key in used:
                raise InputError(f'{key.replace(",", " + ")} is on both {used[key]} and {labels[o]}.')
            used[key] = labels[o]
            clean[o].append(key)
    mouse = m.get('mouse') or {}
    stick = mouse.get('stick', 'none')
    params = mouse.get('params', DEFAULT_KEYS['mouse']['params'])
    if stick not in ('none', 'left', 'right'):
        raise InputError('Mouse as a stick: none, left or right.')
    if (not isinstance(params, list) or len(params) != len(MOUSE_PARAMS)
            or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi
                   for v, (_, lo, hi, _) in zip(params, MOUSE_PARAMS))):
        raise InputError('Mouse settings out of range.')
    return {'bindings': {o: clean.get(o, []) for o, _ in KEY_OUTPUTS},
            'mouse': {'stick': stick, 'params': [float(v) for v in params]}, 'hotkeys': _check_hotkeys(m.get('hotkeys'))}


def _check_hotkeys(wanted):
    names = {name: label for name, label, _combo in HOTKEYS}
    if not isinstance(wanted, dict) or set(wanted) != set(names):
        raise InputError("The emulator's own keys are not complete.")
    out, used = {}, {}
    for name, combo in wanted.items():
        keys = [t.strip().lower() for t in combo.split(',')] if isinstance(combo, str) and combo.strip() else []
        if len(keys) > MAX_COMBO or any(t not in KEYS | MOUSE for t in keys) or len(set(keys)) != len(keys):
            raise InputError(f'{names[name]}: "{combo}" is not a key the emulator knows.')
        combo = ','.join(keys)
        if combo and combo in used:
            raise InputError(f'{combo.replace(",", " + ")} is on both {used[combo]} and {names[name]}.')
        used[combo] = names[name]
        out[name] = combo
    return out


def _managed(kind, line):
    """True for a line the `kind` view rewrites: its kind of binding for an output it shows, or its special lines."""
    if kind_of(line) != kind:
        stripped = line.strip().lower()
        return stripped.startswith(HEADINGS[kind])
    out, _ = parse(line)
    if kind == 'pad':
        if out == 'analog_deadzone':
            return _raw_value(line).split(',')[0].strip().lower() in ('leftjoystick', 'rightjoystick')
        return out == 'override_controller_color' or out in dict(PAD_OUTPUTS) or out in (
            'axis_left_x', 'axis_left_y', 'axis_right_x', 'axis_right_y')
    return out in ('mouse_to_joystick', 'mouse_movement_params') or out in dict(KEY_OUTPUTS)


def rewrite(text, kind, model, light_line=''):
    """`text` with the `kind` window's lines replaced by `model`'s, placed where the first of them was (else at the end);
    every other line stays in order. `light_line`: the new battery light line, in place of the file's own ('': that stays)."""
    nl = '\r\n' if '\r\n' in text else '\n'
    lines = text.splitlines()
    if kind == 'pad':
        block = _pad_block(model, light_line)
    else:           # the mouse lines only when the file has them or the mouse is used: the shipped files have none
        had = any(parse(line)[0] in ('mouse_to_joystick', 'mouse_movement_params') for line in lines)
        block = _keys_block(model, had or model['mouse'] != DEFAULT_KEYS['mouse'])
    out, at = [], None
    for line in lines:
        if _managed(kind, line) or (light_line and parse(line)[0] == LIGHT_LINE):
            if at is None:
                at = len(out)
            continue
        out.append(line)
    if at is None:
        while out and not out[-1].strip():
            out.pop()
        at = len(out) + 1 if out else 0
        if out:
            out.append('')
    out[at:at] = block + ([''] if at < len(out) and out[at].strip() else [])
    tidy = []
    for line in out:                    # no runs of blank lines where removed lines were
        if not line.strip() and (not tidy or not tidy[-1].strip()):
            continue
        tidy.append(line)
    while tidy and not tidy[-1].strip():
        tidy.pop()
    return nl.join(tidy) + nl


def rewrite_hotkeys(text, wanted):
    """global.ini with the keys that changed set anew; every other line stays. A key taken away becomes `unmapped`: the
    emulator would bring a missing line back with its default."""
    nl = '\r\n' if '\r\n' in text else '\n'
    now = hotkeys(text)
    todo = {name: (', '.join(combo.split(',')) or 'unmapped') for name, combo in wanted.items() if combo != now[name]}
    if not todo:
        return text
    out, done = [], set()
    for line in text.splitlines():
        name = parse(line)[0]
        if name in todo:
            if name not in done:
                out.append(f'{name} = {todo[name]}')
                done.add(name)
            continue
        out.append(line)
    out += [f'{name} = {combo}' for name, combo in todo.items() if name not in done]
    return nl.join(out) + nl


def save(build, kind, model, rev):
    """Write the Controllers ('pad') or Keyboard ('keys') window into the files the emulator reads. `rev`: view's."""
    if kind not in ('pad', 'keys'):
        raise InputError('Unknown view.')
    user_dir, path = build.user_dir, input_file(build.user_dir)
    model = _check_pad(model) if kind == 'pad' else _check_keys(model)
    text = _text(user_dir)
    if kind == 'pad':
        color, now, line, moved = model['color'], light(text), '', False
        on, levels = color.pop('battery', False), color.pop('levels', None)
        if levels and follows(build) and (on or now):       # off and never used: the file stays without the line
            line = _light_line(on, levels)
            moved = not now or on != now[0] or on and now[1] != _nine(levels)
        if moved or model != pad_model(text):
            configfile.write(build, path, _bytes(rewrite(text, kind, model, line)), rev)
        return
    if not isinstance(rev, (list, tuple)) or len(rev) != 2:
        raise InputError('Nothing to save.')
    keys = model.pop('hotkeys')
    data, now = configfile.load(global_file(user_dir))
    if now != rev[1]:
        raise configfile.ChangedError('global.ini was changed outside this app meanwhile. It is loaded again: look at it, then '
                                      'change it once more.')
    if model != keys_model(text):
        configfile.write(build, path, _bytes(rewrite(text, kind, model)), rev[0])
    own = decode(data)
    new = rewrite_hotkeys(own, keys)
    if new != own:
        configfile.write(build, global_file(user_dir), _bytes(new), rev[1])


def _bytes(text):
    return text.encode('utf-8', errors='surrogateescape')
