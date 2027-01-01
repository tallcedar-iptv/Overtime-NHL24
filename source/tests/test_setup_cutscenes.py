"""Cutscenes and menus: Full speed, Steady 30, and Automatic (Tallcedar-native from 1.1.8); both places agree;
switching between choices and back leaves the file as it was; the weaker-PC undo restores all three keys."""
import itertools

import pytest

from overtime_roster.app import builds as B, configfile, emusettings as E, procs, render
from overtime_roster.window import main as app_main
from setup_kit import install

AUTO = 'GPU.flip_rate_auto'


@pytest.fixture
def app(tmp_path, monkeypatch):
    roots = {i: install(tmp_path / 'b' / n, i) for i, n in (('hilals', 'h'), ('hajdeo', 'j'), (B.VRAM, 'emulator/dist'))}
    for i, root in roots.items():
        monkeypatch.setenv(B.ENV[i], str(root))
    monkeypatch.setattr(procs, 'game_running', lambda: False)
    versions = {i: '1.1.8' for i in roots}
    monkeypatch.setattr(B, '_file_version', lambda path: next((versions[i] for i, r in roots.items() if str(path).startswith(str(r))), ''))
    _host, ctl, api = app_main.build(reopen=False)
    ctl.versions = versions
    ctl.parts['setup']._gpu = {'name': 'NVIDIA GeForce RTX 4070', 'rtx': 40, 'dlss': True}
    ctl.parts['setup']._vram_gb = 16
    api.setup_build(B.VRAM)
    return ctl, api


def write(build, **sections):
    """Change the build's own settings file as the emulator or its launcher would; a value of None takes the key out."""
    cfg = E.read(build)
    for sec, keys in sections.items():
        for key, value in keys.items():
            if value is None:
                cfg.get(sec, {}).pop(key, None)
            else:
                cfg.setdefault(sec, {})[key] = value
    old, rev = configfile.load(build.config)
    configfile.write(build, build.config, E.dump(cfg, old), rev)


def card(ctl):
    return ctl.parts['setup'].view()['card']


def field(api):
    return next(f for f in api.setup_settings()['fields'] if f['id'] == 'GPU.ignore_flip_rate')


def choose(api, ctl, value, through='page'):
    if through == 'game settings':
        reply = api.setup_settings_save({'GPU.ignore_flip_rate': value}, api.setup_settings()['rev'])
        assert 'error' not in reply, reply
    else:
        assert api.setup_set('GPU.ignore_flip_rate', value, card(ctl)['rev']) == {'ok': True}


def press(ctl, answer):
    return ctl.shell.answer(ctl.shell.asking['id'], answer)


def test_only_the_tallcedar_native_build_from_1_1_8_offers_automatic(app):
    ctl, api = app
    build = ctl.builds.get(B.VRAM)
    write(build, GPU={'ignore_flip_rate': True, 'flip_when_ready': None, 'flip_rate_auto': None})
    c = card(ctl)
    assert c['cutscenes'] is True
    assert [(o['value'], o['label']) for o in c['cutscene_choices']] == [
        (True, 'Full speed'), (False, 'Steady 30, as on the console'), ('auto', 'Automatic')]
    assert 'Automatic runs menus at full speed and heavy cutscenes at 30.' in c['cutscene_note']
    assert 'Not yet seen in the game.' in c['cutscene_note']
    f = field(api)
    assert f['kind'] == 'select' and f['label'] == 'Cutscenes and menus'
    assert [(o['value'], o['label']) for o in f['options']] == [(o['value'], o['label']) for o in c['cutscene_choices']]
    assert 'Automatic' in f['help'] and 'heavy cutscenes at 30' in f['help']
    # What the player had stays: choosing Full or Steady writes no new key into an old file.
    assert api.setup_set('GPU.ignore_flip_rate', False, card(ctl)['rev']) == {'ok': True}
    assert AUTO not in E.read(build)['GPU']
    assert api.setup_set('GPU.ignore_flip_rate', True, card(ctl)['rev']) == {'ok': True}
    assert AUTO not in E.read(build)['GPU']

    # HajDEO and hilals even when their nhl24.exe says 1.1.8: no Automatic, nothing new written, refused.
    for ident in ('hilals', 'hajdeo'):
        api.setup_build(ident)
        b = ctl.builds.get(ident)
        write(b, GPU={'ignore_flip_rate': True, 'flip_when_ready': False, 'flip_rate_auto': None})
        start = open(b.config, 'rb').read()
        assert [o['label'] for o in card(ctl)['cutscene_choices']] == ['Full speed', 'Steady 30, as on the console']
        assert field(api)['kind'] == 'check' and field(api)['label'] == 'Menus and cutscenes at full speed'
        assert 'error' in api.setup_set('GPU.ignore_flip_rate', 'auto', card(ctl)['rev'])
        assert 'error' in api.setup_settings_save({'GPU.ignore_flip_rate': 'auto'}, api.setup_settings()['rev'])
        assert open(b.config, 'rb').read() == start and AUTO not in E.read(b)['GPU']

    # Older Tallcedar-native 1.1.7: the same two choices, and its file stays as it was.
    api.setup_build(B.VRAM)
    ctl.versions[B.VRAM] = '1.1.7'
    ctl.builds.refresh()
    api.setup_build(B.VRAM)
    b = ctl.builds.get(B.VRAM)
    write(b, GPU={'ignore_flip_rate': True, 'flip_when_ready': False, 'flip_rate_auto': None})
    start = open(b.config, 'rb').read()
    assert [o['label'] for o in card(ctl)['cutscene_choices']] == ['Full speed', 'Steady 30, as on the console']
    assert field(api)['kind'] == 'check'
    assert 'error' in api.setup_set('GPU.ignore_flip_rate', 'auto', card(ctl)['rev'])
    assert open(b.config, 'rb').read() == start and AUTO not in E.read(b)['GPU']


def test_a_version_only_from_the_folder_does_not_offer_automatic(tmp_path, monkeypatch):
    root = install(tmp_path / 'v1.1.8', B.VRAM)
    monkeypatch.setattr(B, '_file_version', lambda path: '')
    b = B.read(str(root), B.VRAM)
    assert b.version == '1.1.8' and b.version_from == 'folder'
    assert 'auto_rate' not in E.needs(b)
    assert E.field(b, 'GPU.ignore_flip_rate')['kind'] == 'check'
    c = E.card(b, None, {'name': 'NVIDIA GeForce RTX 4070', 'rtx': 40, 'dlss': True})
    assert [o['label'] for o in c['cutscene_choices']] == ['Full speed', 'Steady 30, as on the console']


CANON = {
    'full': lambda base: {'ignore_flip_rate': True, 'flip_when_ready': base, 'flip_rate_auto': False},
    'steady': lambda base: {'ignore_flip_rate': False, 'flip_when_ready': True, 'flip_rate_auto': False},
    'auto': lambda base: {'ignore_flip_rate': True, 'flip_when_ready': base, 'flip_rate_auto': True},
}
VALUE = {'full': True, 'steady': False, 'auto': 'auto'}


@pytest.mark.parametrize('start, other, through, base', [
    (a, b, t, base)
    for a, b in itertools.permutations(('full', 'steady', 'auto'), 2)
    for t in ('page', 'game settings')
    for base in (False, True)
])
def test_every_switch_and_back_leaves_the_file_as_it_was(app, start, other, through, base):
    ctl, api = app
    build = ctl.builds.get(B.VRAM)
    # Each made-up config has all three keys explicit for the choice it starts on.
    for key in ('GPU.ignore_flip_rate', 'GPU.flip_when_ready', 'GPU.flip_rate_auto'):
        write(build, GPU={key.partition('.')[2]: CANON[start](base)[key.partition('.')[2]]})
    assert card(ctl)['cutscenes'] == VALUE[start] and field(api)['value'] == VALUE[start]
    before = open(build.config, 'rb').read()
    initial = E.read(build)

    choose(api, ctl, VALUE[other], through)
    assert card(ctl)['cutscenes'] == VALUE[other]            # both places always show the same thing
    assert field(api)['value'] == VALUE[other]
    raw = E.read(build)['GPU']
    if other == 'auto':
        assert raw['flip_rate_auto'] is True and raw['ignore_flip_rate'] is True
    elif other == 'steady':
        assert raw['flip_rate_auto'] is False and raw['ignore_flip_rate'] is False and raw['flip_when_ready'] is True
    else:
        assert raw['flip_rate_auto'] is False and raw['ignore_flip_rate'] is True

    choose(api, ctl, VALUE[start], 'game settings' if through == 'page' else 'page')
    assert card(ctl)['cutscenes'] == VALUE[start] and field(api)['value'] == VALUE[start]
    assert E.read(build) == initial
    assert open(build.config, 'rb').read() == before


@pytest.mark.parametrize('choice', ('full', 'steady'))
@pytest.mark.parametrize('through', ('page', 'game settings'))
def test_automatic_and_back_keeps_an_old_file_without_the_new_key(app, choice, through):
    ctl, api = app
    build = ctl.builds.get(B.VRAM)
    write(build, GPU={'ignore_flip_rate': choice == 'full',
                      'flip_when_ready': choice != 'full' or None, 'flip_rate_auto': None})
    assert 'flip_rate_auto' not in E.read(build)['GPU']
    before = open(build.config, 'rb').read()
    choose(api, ctl, 'auto', through)
    assert E.read(build)['GPU']['flip_rate_auto'] is True
    choose(api, ctl, VALUE[choice], 'game settings' if through == 'page' else 'page')
    assert 'flip_rate_auto' not in E.read(build)['GPU']
    assert open(build.config, 'rb').read() == before


@pytest.mark.parametrize('limit, half', [(60, None), (90, '45'), (144, '72')])
def test_both_places_offer_the_same_choices_at_every_limit(app, limit, half):
    ctl, api = app
    write(ctl.builds.get(B.VRAM), GPU={'vblank_frequency': limit})
    c, f = card(ctl), field(api)
    steady = 'Steady 30, as on the console' if limit == 60 else f'Half the limit ({half})'
    note = card(ctl)['cutscene_note']
    assert ('heavy cutscenes at 30' in note) == (limit == 60)       # the emulator only does it at a limit of 60
    assert ('Automatic needs a limit of 60' in note) == (limit != 60)
    assert [(o['value'], o['label']) for o in c['cutscene_choices']] == [
        (True, 'Full speed'), (False, steady), ('auto', 'Automatic')]
    assert f['options'] == c['cutscene_choices']
    assert 'Not yet seen in the game.' in f['help']


def test_hand_changed_and_unknown_values(app):
    ctl, api = app
    build = ctl.builds.get(B.VRAM)
    # A file changed by hand to Automatic while the old keys still say Steady: both places say Automatic.
    write(build, GPU={'ignore_flip_rate': False, 'flip_when_ready': True, 'flip_rate_auto': True})
    assert card(ctl)['cutscenes'] == 'auto' and field(api)['value'] == 'auto'
    choose(api, ctl, True, 'game settings')
    raw = E.read(build)['GPU']
    assert raw['flip_rate_auto'] is False and raw['ignore_flip_rate'] is True
    assert card(ctl)['cutscenes'] is True and field(api)['value'] is True

    # A hand value the app does not know is not Automatic, shows the old choice, and an unknown API choice is refused.
    for odd in ('sometimes', 1, None):
        write(build, GPU={'ignore_flip_rate': True, 'flip_when_ready': False, 'flip_rate_auto': odd})
        assert card(ctl)['cutscenes'] is True and field(api)['value'] is True
        start = open(build.config, 'rb').read()
        assert 'error' in api.setup_set('GPU.ignore_flip_rate', 'turbo', card(ctl)['rev'])
        assert 'error' in api.setup_settings_save({'GPU.ignore_flip_rate': 'turbo'}, api.setup_settings()['rev'])
        assert open(build.config, 'rb').read() == start
        choose(api, ctl, False)
        raw = E.read(build)['GPU']
        assert raw['ignore_flip_rate'] is False and raw['flip_when_ready'] is True
        if odd is None:                     # a key that was not there stays out when Steady is chosen
            assert 'flip_rate_auto' not in raw
        else:
            assert raw['flip_rate_auto'] is False
        choose(api, ctl, 'auto')
        raw = E.read(build)['GPU']
        assert raw['ignore_flip_rate'] is True and raw['flip_rate_auto'] is True

    # A real null in the file is an unknown value too: it shows the old choice and is cleared by a choice.
    cfg = E.read(build)
    cfg['GPU']['ignore_flip_rate'] = True
    cfg['GPU']['flip_rate_auto'] = None
    configfile.write(build, build.config, E.dump(cfg), configfile.load(build.config)[1])
    assert card(ctl)['cutscenes'] is True and field(api)['value'] is True
    choose(api, ctl, False)
    raw = E.read(build)['GPU']
    assert raw['ignore_flip_rate'] is False and raw['flip_rate_auto'] is False and raw['flip_when_ready'] is True

    # An old ignore_flip_rate value that is not on or off falls back to what the app always read (true), not a crash.
    write(build, GPU={'ignore_flip_rate': 'odd', 'flip_when_ready': False, 'flip_rate_auto': False})
    assert card(ctl)['cutscenes'] is True and field(api)['value'] is True
    choose(api, ctl, 'auto')
    assert E.read(build)['GPU']['flip_rate_auto'] is True


@pytest.mark.parametrize('auto, ignore, ready', [
    (state, ig, rd)
    for state, ig, rd in itertools.product((None, False, True), (None, False, True), (None, False, True))
    if not (state is False and ig is False and rd is True)
])
def test_the_weaker_pc_button_and_undo_restore_all_three_keys(app, auto, ignore, ready):
    ctl, api = app
    build = ctl.builds.get(B.VRAM)
    write(build, General={'neo_mode': None}, GPU={'vblank_frequency': 60, 'ignore_flip_rate': ignore,
                                                 'flip_when_ready': ready, 'flip_rate_auto': auto})
    initial, prefs = E.read(build), dict(ctl.prefs.get('setup') or {})
    api.setup_weaker()
    assert ctl.shell.asking is not None
    press(ctl, 'go')
    raw = E.read(build)['GPU']
    assert raw['ignore_flip_rate'] is False and raw['flip_when_ready'] is True and raw['flip_rate_auto'] is False
    assert card(ctl)['cutscenes'] is False and field(api)['value'] is False
    assert api.setup_weaker_undo() == {'ok': True}
    assert E.read(build) == initial
    assert (ctl.prefs.get('setup') or {}) == prefs


@pytest.mark.parametrize('auto, ignore, ready', [(None, False, True), (True, False, True), (None, None, None)])
def test_put_back_removes_keys_that_were_not_there_before(app, auto, ignore, ready):
    ctl, api = app
    build = ctl.builds.get(B.VRAM)
    write(build, GPU={'vblank_frequency': 60, 'ignore_flip_rate': ignore,
                      'flip_when_ready': ready, 'flip_rate_auto': auto})
    kept = {'GPU.ignore_flip_rate': ignore, 'GPU.flip_when_ready': ready, 'GPU.flip_rate_auto': auto}
    # after the button the three keys hold the weaker-PC values
    write(build, GPU={'ignore_flip_rate': False, 'flip_when_ready': True, 'flip_rate_auto': False})
    render.weaker_put_back(build, kept)
    raw = E.read(build)['GPU']
    for key, value in (('ignore_flip_rate', ignore), ('flip_when_ready', ready), ('flip_rate_auto', auto)):
        assert (key in raw) is (value is not None), key
        if value is not None:
            assert raw[key] is value
