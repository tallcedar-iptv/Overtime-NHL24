"""app/emusettings.py and app/configfile.py: every control round-trips on copies of real settings files, what it writes is what
the build's own launcher writes, and nothing is written when it must not be."""
import json
import os

import pytest

from overtime_roster.app import builds as B, configfile, emusettings as E, procs
from setup_kit import DATA, install

KINDS = ('hilals', 'hajdeo', B.VRAM)
# launcher_writes.json: what each launcher's own SaveConfig() changed in these two files for one choice. Made by compiling the
# forks' launcher/Launcher.cs with a small host that set the launcher's controls and called SaveConfig (hilals 1.0.2, HajDEO 0.9.5).
LAUNCHER = json.loads((DATA / 'launcher_writes.json').read_text(encoding='utf-8'))
CHOICES = {
    'size': {'size': '2560x1440'}, 'borderless': {'mode': 'borderless'}, 'exclusive': {'mode': 'exclusive'}, 'window': {'mode': 'window'},
    'vsync_on': {'vsync': True}, 'vsync_off': {'vsync': False}, 'up_off': {'upscaler': 'off'}, 'up_fsr': {'upscaler': 'fsr'},
    'up_fsr_sharp': {'upscaler': 'fsr_sharp'}, 'sharp_fsr': {'upscaler': 'fsr_sharp', 'GPU.rcas_attenuation': 400},
    'merge_on': {'Input.merge_controllers': True}, 'merge_off': {'Input.merge_controllers': False},
    **{name: {'upscaler': 'dlss', 'GPU.dlss_quality': q} for q, name in enumerate(('dlaa', 'quality', 'balanced', 'performance', 'ultra'))},
    'sharp_dlss': {'upscaler': 'dlss', 'GPU.dlss_quality': 1, 'GPU.dlss_sharpness': 650},
    'reshade': {'Launcher.sharpen_mode': 1}, 'reshade_back': {'Launcher.sharpen_mode': 0},
    'fps120': {'GPU.vblank_frequency': 120}, 'fps_low': {'GPU.vblank_frequency': 30},
    'stretch_on': {'GPU.stretch_to_fill': True}, 'stretch_off': {'GPU.stretch_to_fill': False},
    'aniso_on': {'GPU.anisotropic_filtering': True}, 'aniso_off': {'GPU.anisotropic_filtering': False},
    'lod0': {'GPU.mip_lod_bias': 0}, 'lod1': {'GPU.mip_lod_bias': -0.1}, 'lod2': {'GPU.mip_lod_bias': -0.25},
    'pro_on': {'General.neo_mode': True}, 'pro_off': {'General.neo_mode': False}, 'same': {}}
KEYS = {'size': {'GPU.window_width', 'GPU.window_height'}, 'mode': {'GPU.full_screen', 'GPU.full_screen_mode'},
        'vsync': {'GPU.present_mode'}, 'upscaler': {'GPU.fsr_enabled', 'GPU.rcas_enabled', 'GPU.dlss_enabled'},
        'GPU.dlss_sharpness': {'GPU.dlss_sharpness', 'Launcher.builtin_sharpness'},
        'Launcher.sharpen_mode': {'Launcher.sharpen_mode', 'GPU.dlss_sharpness', 'Launcher.builtin_sharpness'},
        'GPU.mip_lod_bias': {'GPU.mip_lod_bias', 'Launcher.mip_lod_bias'},
        'GPU.anisotropic_filtering': {'GPU.anisotropic_filtering', 'Launcher.anisotropic_filtering'}}


@pytest.fixture(autouse=True)
def no_game(monkeypatch):
    monkeypatch.setattr(procs, 'game_running', lambda: False)


def build(tmp_path, ident):
    return B.read(str(install(tmp_path / 'b' / 'v1.0.2', ident)), ident)


def flat(cfg):
    return {f'{s}.{k}': v for s, part in cfg.items() for k, v in part.items()}


def rev(b):
    return configfile.load(b.config)[1]


def other_values(f, now):
    """A few values of a field besides the one it has."""
    if f['kind'] == 'check':
        return [not now]
    if f['kind'] == 'select':
        return [o['value'] for o in f['options'] if o['value'] != now]
    if f['kind'] in ('number', 'slider'):
        return [v for v in (f['min'], f['max'], (f['min'] + f['max']) // 2) if v != now]
    return [2] if f['kind'] == 'gpu' else ['Loudspeaker é (USB)']


@pytest.mark.parametrize('ident', KINDS)
def test_every_control_round_trips_and_every_other_key_stays(tmp_path, ident):
    b = build(tmp_path, ident)
    start = open(b.config, 'rb').read()
    tried = 0
    card = {'size': ['2560x1440', '640x360'], 'vsync': [True]}
    todo = [(E.field(b, i), v) for i, vs in card.items() for v in vs]
    todo += [(f, v) for f in E.fields(b) for v in other_values(f, f['read'](json.loads(start)))]
    for f, value in todo:
        with open(b.config, 'wb') as out:
            out.write(start)
        before = json.loads(start)
        E.save(b, {f['id']: value}, rev(b))
        after = json.loads(open(b.config, 'rb').read())
        if 'read' in f:
            assert f['read'](after) == value, f['id']
        changed = {k for k in {*flat(before), *flat(after)} if flat(before).get(k) != flat(after).get(k)}
        assert changed and changed <= KEYS.get(f['id'], {f['id']}), f['id']
        assert [(s, list(d)) for s, d in before.items()] == [(s, [k for k in after[s] if k in d]) for s, d in before.items()]
        for k, v in flat(before).items():       # a number stays a number of its kind, a switch a switch
            assert type(flat(after)[k]) is type(v), k
        tried += 1
    assert tried > 80


@pytest.mark.parametrize('ident', ('hilals', 'hajdeo'))
def test_a_choice_writes_what_the_builds_own_launcher_writes(tmp_path, ident):
    b = build(tmp_path, ident)
    before = E.read(b)
    assert len(LAUNCHER[ident]) == (32 if ident == 'hilals' else 13)
    for name, wrote in LAUNCHER[ident].items():
        after = flat(E.change(b, before, CHOICES[name]))
        assert {k: v for k, v in after.items() if v != flat(before).get(k)} == wrote, name


def test_no_control_for_what_a_build_lacks(tmp_path):
    only = {'GPU.vblank_frequency', 'GPU.dlss_quality', 'Launcher.sharpen_mode', 'GPU.dlss_sharpness', 'GPU.stretch_to_fill',
            'GPU.mip_lod_bias', 'GPU.anisotropic_filtering', 'General.neo_mode'}
    for ident in KINDS:
        b = build(tmp_path / ident, ident)
        ids = {f['id'] for f in E.view(b)['fields']}
        card = E.card(b, None, {'name': 'RTX', 'rtx': 50, 'dlss': True})
        ups = {u['value'] for u in card['upscalers']}
        if ident in ('hilals', B.VRAM):
            assert only <= ids and 'dlss' in ups and {'fps', 'stretch', 'pro', 'lod', 'aniso', 'quality'} <= set(card)
            continue
        assert not only & ids and 'dlss' not in ups and not {'fps', 'stretch', 'pro', 'lod', 'aniso', 'quality'} & set(card)
        start = open(b.config, 'rb').read()
        for ident_ in only:
            with pytest.raises(E.SettingsError, match='does not have'):
                E.save(b, {ident_: True}, rev(b))
        with pytest.raises(E.SettingsError):
            E.save(b, {'upscaler': 'dlss'}, rev(b))
        assert open(b.config, 'rb').read() == start


def test_no_page_for_playing_online(tmp_path):
    v = E.view(build(tmp_path, 'hilals'))
    assert v['tabs'] == ['General', 'Graphics', 'Input', 'Log', 'Debug']
    assert not any(f['id'].startswith('Network.') for f in v['fields'])


def test_dlss_needs_the_card_and_its_file(tmp_path):
    b = build(tmp_path, 'hilals')
    no_card = E.card(b, None, {'name': 'Radeon', 'rtx': 0, 'dlss': False})
    assert no_card['upscalers'][-1]['disabled'] and 'RTX' in no_card['dlss_why']
    os.remove(os.path.join(b.root, B.DLSS_FILE))
    assert 'nvngx_dlss.dll is missing' in E.card(b, None, {'name': 'RTX', 'rtx': 50, 'dlss': True})['dlss_why']


def test_sizes_against_the_screen(tmp_path):
    b = build(tmp_path, 'hilals')       # its file says a window of 3840 x 2160
    small = {'w': 1920, 'h': 1080, 'work_w': 1920, 'work_h': 1010}
    c = E.card(b, small, {'name': '', 'rtx': 0, 'dlss': False})
    assert c['size_tone'] == 'caution' and 'larger than your screen' in c['size_note'] and c['size'] == '3840x2160'
    assert {o['value'] for o in c['sizes'] if o['disabled']} == {'2560x1440', '3840x2160'}
    E.save(b, {'size': '1920x1080'}, c['rev'])
    assert 'title bar' in E.card(b, small)['size_note']
    E.save(b, {'mode': 'borderless'}, rev(b))
    c = E.card(b, small)
    assert 'whole screen (1920 x 1080)' in c['size_note'] and not any(o['disabled'] for o in c['sizes'])
    E.save(b, {'GPU.window_width': 1700, 'mode': 'window'}, rev(b))
    assert E.card(b, small)['sizes'][-1]['value'] == '1700x1080'
    tall = E.card(b, {'w': 3840, 'h': 2400, 'work_w': 3840, 'work_h': 2202})
    assert any(o['label'] == 'Your screen' and o['value'] == '3840x2400' for o in tall['sizes'])


def test_the_first_file_and_the_last_few_are_kept(tmp_path):
    b = build(tmp_path, 'hajdeo')
    start = open(b.config, 'rb').read()
    for n in range(9):
        E.save(b, {'General.volume_slider': n}, rev(b))
    kept = sorted(os.listdir(configfile.backups('hajdeo')))
    assert len(kept) == 1 + configfile.KEPT and kept[-1] == 'first-config.json'
    assert open(os.path.join(configfile.backups('hajdeo'), 'first-config.json'), 'rb').read() == start
    volumes = [json.load(open(os.path.join(configfile.backups('hajdeo'), n), encoding='utf-8'))['General']['volume_slider'] for n in kept[:-1]]
    assert volumes == [3, 4, 5, 6, 7]
    assert not [n for n in os.listdir(b.user_dir) if n.endswith(configfile.TEMP)]


def test_nothing_is_written_while_the_game_runs_or_windows_does_not_say(tmp_path, monkeypatch):
    b = build(tmp_path, 'hilals')
    start = open(b.config, 'rb').read()
    monkeypatch.setattr(procs, 'game_running', lambda: True)
    assert 'Close NHL 24' in E.view(b)['blocked']
    with pytest.raises(E.SettingsError, match='Close NHL 24'):
        E.save(b, {'vsync': True}, rev(b))

    def silent():
        raise OSError
    monkeypatch.setattr(procs, 'game_running', silent)
    with pytest.raises(E.SettingsError, match='did not say'):
        E.save(b, {'vsync': True}, rev(b))
    assert open(b.config, 'rb').read() == start


def test_a_change_from_outside_is_never_written_over(tmp_path):
    b = build(tmp_path, 'hilals')
    seen = rev(b)
    theirs = open(b.config, 'rb').read().replace(b'"volume_slider": 100', b'"volume_slider": 42')
    with open(b.config, 'wb') as f:
        f.write(theirs)
    with pytest.raises(configfile.ChangedError, match='outside this app'):
        E.save(b, {'vsync': True}, seen)
    assert open(b.config, 'rb').read() == theirs


def test_a_write_that_fails_leaves_the_file(tmp_path, monkeypatch):
    b = build(tmp_path, 'hilals')
    start = open(b.config, 'rb').read()

    def full(*_a):
        raise OSError(28, 'No space left on device')
    monkeypatch.setattr(configfile.durable, 'replace', full)
    with pytest.raises(E.SettingsError, match='as it was'):
        E.save(b, {'vsync': True}, rev(b))
    assert open(b.config, 'rb').read() == start and not [n for n in os.listdir(b.user_dir) if n.endswith(configfile.TEMP)]


def test_a_damaged_file_is_reported_and_left(tmp_path):
    b = build(tmp_path, 'hajdeo')
    with open(b.config, 'w') as f:
        f.write('{"GPU": ')
    assert 'cannot be read' in E.card(b)['error']
    with pytest.raises(E.SettingsError):
        E.save(b, {'vsync': True}, rev(b))
    assert open(b.config).read() == '{"GPU": '


def test_a_build_that_never_ran_gets_the_games_own_resolution(tmp_path):
    b = build(tmp_path, 'hilals')
    os.remove(b.config)
    E.save(b, {'upscaler': 'dlss'}, '')
    gpu = E.read(b)['GPU']
    assert (gpu['internal_screen_width'], gpu['internal_screen_height'], gpu['dlss_enabled']) == (1920, 1080, True)


def test_values_that_make_no_sense_are_refused(tmp_path):
    b = build(tmp_path, 'hilals')
    for ident, value in (('GPU.vblank_frequency', 500), ('GPU.window_width', 10), ('GPU.window_width', True), ('mode', 'tv'),
                         ('size', 'big'), ('vsync', 1), ('Log.filter', 'a\nb'), ('Vulkan.gpu_id', 1.5), ('General.volume_slider', float('nan')),
                         ('Network.p2p_port', 1)):
        with pytest.raises(E.SettingsError):
            E.save(b, {ident: value}, rev(b))


def test_a_settings_write_retries_when_another_program_holds_the_file(tmp_path, monkeypatch):
    from overtime_roster.app import durable, settings
    target = tmp_path / 'settings.json'
    real = durable.replace
    tries = []

    def held(src, dst):
        tries.append(1)
        if len(tries) < 3:
            raise PermissionError(13, 'in use')
        return real(src, dst)
    monkeypatch.setattr(durable, 'replace', held)
    monkeypatch.setattr(settings, 'RETRY_PAUSE', 0)
    assert settings.save_text('{"a":1}', str(target)) is True
    assert len(tries) == 3 and target.read_text() == '{"a":1}'
    tries.clear()
    monkeypatch.setattr(durable, 'replace', lambda s, d: tries.append(1) or (_ for _ in ()).throw(PermissionError(13, 'x')))
    assert settings.save_text('{"b":2}', str(target)) is False and len(tries) == 3


FRAME_GEN_DLLS = ('sl.interposer.dll', 'sl.common.dll', 'sl.dlss_g.dll', 'nvngx_dlssg.dll', 'sl.reflex.dll', 'sl.pcl.dll')


def test_frame_gen_card_only_for_a_1_1_6_exe_and_rtx_40_or_50(tmp_path, monkeypatch):
    folder = B.read(str(install(tmp_path / 'v1.1.6', 'hilals')), 'hilals')   # its folder says 1.1.6, its exe does not
    assert folder.version == '1.1.6' and folder.version_from == 'folder'
    assert 'framegen' not in E.needs(folder)
    right = {'name': 'NVIDIA GeForce RTX 5070', 'rtx': 50, 'dlss': True}
    assert 'frame_gen' not in E.card(folder, None, right)
    monkeypatch.setattr(B, '_file_version', lambda path: '1.1.5')
    old = build(tmp_path / 'old', 'hilals')
    assert old.version == '1.1.5' and old.version_from == 'exe'
    assert 'framegen' not in E.needs(old)
    assert 'frame_gen' not in E.card(old, None, right)
    with pytest.raises(E.SettingsError, match='does not have'):
        E.save(old, {'frame_gen': True}, rev(old))
    monkeypatch.setattr(B, '_file_version', lambda path: '1.1.6')
    newer = build(tmp_path / 'new', B.VRAM)
    assert newer.version == '1.1.6' and newer.version_from == 'exe' and 'framegen' in E.needs(newer)
    for card in ({'name': 'AMD Radeon RX 7900', 'rtx': 0, 'dlss': False},
                 {'name': 'NVIDIA GeForce RTX 3060', 'rtx': 30, 'dlss': True}):
        assert 'frame_gen' not in E.card(newer, None, card)
    for rtx, name in ((40, 'NVIDIA GeForce RTX 4070'), (50, 'NVIDIA GeForce RTX 5080')):
        c = E.card(newer, None, {'name': name, 'rtx': rtx, 'dlss': True})
        assert c['frame_gen'] is False and c['frame_gen_why'].startswith('Missing beside nhl24.exe:')
        assert all(n in c['frame_gen_why'] for n in FRAME_GEN_DLLS)
        assert c['frame_gen_why'] in c['frame_gen_note'] and 'Experimental' in c['frame_gen_note']
        assert 'six files do not come with Overtime' in c['frame_gen_note']
    for name in FRAME_GEN_DLLS:
        with open(os.path.join(newer.root, name), 'wb') as f:
            f.write(b'MZ')
    ready = E.card(newer, None, right)
    assert ready['frame_gen'] is False and ready['frame_gen_why'] == ''
    assert 'Experimental' in ready['frame_gen_note'] and 'six files do not come with Overtime' in ready['frame_gen_note']
    os.remove(os.path.join(newer.root, 'sl.common.dll'))
    one = E.card(newer, None, right)
    assert one['frame_gen_why'] == 'Missing beside nhl24.exe: sl.common.dll'
    with open(os.path.join(newer.root, 'sl.common.dll'), 'wb') as f:
        f.write(b'MZ')
    E.save(newer, {'frame_gen': True}, rev(newer))
    on = E.card(newer, None, right)
    assert on['frame_gen'] is True and 'V-Sync goes off' in on['frame_gen_note']
    E.save(newer, {'frame_gen': False}, rev(newer))
    assert E.card(newer, None, right)['frame_gen'] is False


@pytest.mark.parametrize('ident', ('hilals', 'hajdeo'))
@pytest.mark.parametrize('version', ('1.1.6', '9.0'))
def test_frame_gen_is_refused_on_other_builds_but_off_stays_possible(tmp_path, monkeypatch, ident, version):
    monkeypatch.setattr(B, '_file_version', lambda path: version)
    b = build(tmp_path / f'{ident}-{version}', ident)
    right = {'name': 'NVIDIA GeForce RTX 4070', 'rtx': 40, 'dlss': True}
    assert b.version_from == 'exe' and b.version == version
    assert 'framegen' not in E.needs(b)
    assert 'frame_gen' not in E.card(b, None, right)
    with pytest.raises(E.SettingsError, match='does not have'):
        E.save(b, {'frame_gen': True}, rev(b))
    # when an older/copied file says dlss, the row stays only so Off can be chosen
    cfg = E.read(b)
    cfg.setdefault('GPU', {})['frame_gen'] = 'dlss'
    configfile.write(b, b.config, E.dump(cfg), rev(b))
    card = E.card(b, None, right)
    assert card['frame_gen'] is True and 'V-Sync goes off' in card['frame_gen_note']
    with pytest.raises(E.SettingsError, match='does not have'):
        E.save(b, {'frame_gen': True}, rev(b))
    E.save(b, {'frame_gen': False}, rev(b))
    assert E.get(E.read(b), 'GPU', 'frame_gen', '') == 'off'


def test_frame_gen_note_names_missing_files_while_it_is_on(tmp_path, monkeypatch):
    monkeypatch.setattr(B, '_file_version', lambda path: '1.1.6')
    newer = build(tmp_path / 'newer', B.VRAM)
    right = {'name': 'NVIDIA GeForce RTX 4070', 'rtx': 40, 'dlss': True}
    for name in FRAME_GEN_DLLS:
        with open(os.path.join(newer.root, name), 'wb') as f:
            f.write(b'MZ')
    E.save(newer, {'frame_gen': True}, rev(newer))
    os.remove(os.path.join(newer.root, 'sl.pcl.dll'))
    on = E.card(newer, None, right)
    assert on['frame_gen'] is True and on['frame_gen_why'] == 'Missing beside nhl24.exe: sl.pcl.dll'
    assert on['frame_gen_why'] in on['frame_gen_note'] and 'V-Sync goes off' in on['frame_gen_note']


def test_frame_generation_is_called_experimental_and_its_files_do_not_come_with_overtime(tmp_path, monkeypatch):
    import pathlib
    monkeypatch.setattr(B, '_file_version', lambda path: '1.1.6')
    newer = build(tmp_path / 'newer', B.VRAM)
    right = {'name': 'NVIDIA GeForce RTX 4070', 'rtx': 40, 'dlss': True}
    for name in FRAME_GEN_DLLS:
        with open(os.path.join(newer.root, name), 'wb') as f:
            f.write(b'MZ')
    ready = E.card(newer, None, right)
    assert 'Experimental: nobody has seen a generated frame in NHL 24 yet' in ready['frame_gen_note']
    assert "NVIDIA's six files do not come with Overtime" in ready['frame_gen_note']
    E.save(newer, {'frame_gen': True}, rev(newer))
    on = E.card(newer, None, right)
    assert 'Experimental: nobody has seen a generated frame in NHL 24 yet' in on['frame_gen_note']
    assert "NVIDIA's six files do not come with Overtime" in on['frame_gen_note']
    os.remove(os.path.join(newer.root, 'sl.common.dll'))
    missing = E.card(newer, None, right)
    assert 'Missing beside nhl24.exe: sl.common.dll' in missing['frame_gen_note']
    assert 'Experimental: nobody has seen a generated frame in NHL 24 yet' in missing['frame_gen_note']
    js = (pathlib.Path(E.__file__).parents[1] / 'web' / 'js' / 'tabs' / 'setup.js').read_text(encoding='utf-8')
    assert 'label="Experimental frame generation"' in js
    assert "head: 'Experimental frame generation'" in js
    assert 'six files do not come with Overtime' in js
