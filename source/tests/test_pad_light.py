"""The controller's light that follows its battery: app/emuinput.py's battery line and Setup's three colours."""
import copy
import dataclasses
import pathlib

import pytest

from overtime_roster.app import builds as B, configfile, emuinput as I, padbattery, procs
from setup_kit import install, tree
from test_setup_tab import app  # noqa: F401  (fixture)

OWN = 'battery_controller_color = true, 174, 186, 200, 248, 191, 0, 49, 199, 120'


def build(root, version='1.1.3', source='exe', ident=B.VRAM):
    return dataclasses.replace(B.read(str(root), ident), version=version, version_from=source)


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(procs, 'game_running', lambda: False)
    return install(tmp_path / 'native', B.VRAM)


def ini(b):
    return pathlib.Path(b.user_dir, 'input_config', 'default.ini')


def lines(b):
    return [x for x in ini(b).read_text(encoding='utf-8').splitlines() if 'controller_color' in x]


def follow(b, **more):
    v = I.view(b, 'pad')
    m = copy.deepcopy(v['model'])
    m['color'].update(battery=True, **more)
    I.save(b, 'pad', m, v['rev'])


@pytest.mark.parametrize('version, source, ident, yes', [
    ('1.1.3', 'exe', B.VRAM, True), ('1.2', 'exe', B.VRAM, True), ('1.1.10', 'exe', B.VRAM, True), ('1.1.2', 'exe', B.VRAM, False),
    ('', '', B.VRAM, False), ('1.1.3', 'folder', B.VRAM, False), ('9.0', 'exe', 'hilals', False), ('9.0', 'exe', 'hajdeo', False)])
def test_only_the_native_build_from_1_1_3_on(root, version, source, ident, yes):
    b = build(root, version, source, ident)
    v = I.view(b, 'pad')
    assert I.follows(b) is yes and (v['light'] == 'yes') is yes and ('battery' in v['model']['color']) is yes
    m = copy.deepcopy(v['model'])
    m['color'] = {'on': False, 'rgb': [0, 0, 255], 'battery': True, 'levels': dict(padbattery.COLOURS)}     # sent all the same
    m['buttons']['cross'] = 'circle'
    I.save(b, 'pad', m, v['rev'])
    assert (OWN in lines(b)) is yes and len(lines(b)) == 1 + yes


def test_a_file_without_the_line_stays_without_it(root):
    b, before = build(root), tree(root)
    v = I.view(b, 'pad')
    assert v['model'] == v['defaults'] and v['model']['color']['battery'] is False
    I.save(b, 'pad', v['model'], v['rev'])
    assert tree(root) == before
    m = copy.deepcopy(v['model'])
    m['color'].update(on=True, rgb=[1, 2, 3])
    I.save(b, 'pad', m, v['rev'])
    assert lines(b) == ['override_controller_color = true, 1, 2, 3']


def test_on_then_off_and_never_both(root):
    b = build(root)
    follow(b, on=True, rgb=[1, 2, 3])
    assert lines(b) == ['override_controller_color = false, 1, 2, 3', OWN]
    v = I.view(b, 'pad')
    assert v['model']['color'] == {'on': False, 'rgb': [1, 2, 3], 'battery': True, 'levels': padbattery.COLOURS}
    before = ini(b).read_bytes()
    I.save(b, 'pad', v['model'], v['rev'])
    assert ini(b).read_bytes() == before
    v['model']['color'].update(battery=False, on=True)
    I.save(b, 'pad', v['model'], v['rev'])
    assert lines(b) == ['override_controller_color = true, 1, 2, 3', OWN.replace('true', 'false')]


def test_an_older_build_and_the_keyboard_window_leave_a_line_alone(root):
    ini(build(root)).write_bytes(ini(build(root)).read_bytes() + OWN.encode() + b'\r\n')
    b = build(root, '1.1.2')
    v = I.view(b, 'pad')
    v['model']['buttons']['cross'] = 'circle'
    I.save(b, 'pad', v['model'], v['rev'])
    assert OWN in lines(b) and I.recolour(b, {**padbattery.COLOURS, 'low': '#000000'}) is False
    b = build(root)
    k = I.view(b, 'keys')
    k['model']['bindings']['cross'] = ['g']
    I.save(b, 'keys', k['model'], k['rev'])
    assert lines(b).count(OWN) == 1


@pytest.mark.parametrize('color', [{'battery': 'yes'}, {'levels': {'low': '#ffffff'}}, {'levels': {**padbattery.COLOURS, 'low': 'red'}},
                                   {'levels': {**padbattery.COLOURS, 'low': '#ffffff\n'}}, {'levels': None}])
def test_nonsense_is_refused(root, color):
    b, before = build(root), tree(root)
    v = I.view(b, 'pad')
    v['model']['color'].update(battery=True)
    v['model']['color'].update(color)
    with pytest.raises(configfile.SettingsError):
        I.save(b, 'pad', v['model'], v['rev'])
    assert tree(root) == before


def test_low_is_the_same_for_the_line_and_the_light(app):  # noqa: F811
    ctl, _api = app
    view = ctl.parts['setup'].view()
    assert padbattery.LOW == 20 == view['pad_low'] and view['pad_defaults'] == padbattery.COLOURS


@pytest.fixture
def native(app, root, monkeypatch):  # noqa: F811
    """The app with the native build 1.1.3 in use."""
    ctl, api = app
    b, setup = build(root), ctl.parts['setup']
    monkeypatch.setattr(setup, '_now', lambda: b)
    return ctl, api, b


def test_one_colour_changes_both_ways(native):
    ctl, api, b = native
    v = api.setup_input('pad')
    v['model']['color'].update(battery=True)
    v['model']['color']['levels']['low'] = '#ff0000'
    after = api.setup_input_save('pad', v['model'], v['rev'])
    assert after['model']['color']['battery'] and ctl.parts['setup'].view()['pad_colours'] == {'low': '#ff0000'}
    assert lines(b)[1] == OWN.replace('248, 191, 0', '255, 0, 0')
    api.setup_pad_colour('charging', '#0000ff')                 # the battery line on Setup
    assert lines(b)[1] == OWN.replace('248, 191, 0', '255, 0, 0').replace('49, 199, 120', '0, 0, 255')
    assert api.setup_input('pad')['model']['color']['levels']['charging'] == '#0000ff'
    for k in I.LEVELS:
        api.setup_pad_colour(k, '')
    assert lines(b)[1] == OWN


def test_a_colour_picked_while_the_game_runs_is_written_at_the_next_start(native, monkeypatch):
    ctl, api, b = native
    follow(b)
    before = ini(b).read_bytes()
    monkeypatch.setattr(configfile, 'blocked', lambda: 'NHL 24 is running.')
    assert 'error' not in (api.setup_pad_colour('low', '#ff0000') or {})
    assert ini(b).read_bytes() == before
    monkeypatch.setattr(configfile, 'blocked', lambda: '')
    seen = []
    monkeypatch.setattr(ctl.parts['setup'].game, 'start', lambda _b: seen.append(lines(b)[1]))
    ctl.parts['setup']._go()
    assert seen == [OWN.replace('248, 191, 0', '255, 0, 0')]


def test_a_colour_of_the_line_writes_nothing_where_the_light_does_not_follow(native):
    _ctl, api, b = native
    before = ini(b).read_bytes()
    api.setup_pad_colour('low', '#ff0000')
    assert ini(b).read_bytes() == before
