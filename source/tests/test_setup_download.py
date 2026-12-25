"""Setup's download of a build from GitHub: the app as a launcher. GitHub is FakeGitHub: no test reaches the
internet, and every folder is made up."""
import hashlib
import os
import pathlib
import shutil
import struct
import threading
import time
import urllib.error

import pytest

from nhl24_core import slots
from overtime_roster.app import builds as B, ghrelease as gh, paths, procs, setup_ctl, utah_bundle
from overtime_roster.window import main as app_main
from setup_kit import install
from test_patch_builds import FakeGitHub, make_zip

RUNTIME = {'msvcp140.dll': b'MZ r1', 'msvcp140_atomic_wait.dll': b'MZ r2', 'vcruntime140.dll': b'MZ r3',
           'vcruntime140_1.dll': b'MZ r4'}
HILALS = {**RUNTIME, 'nhl24.exe': b'MZ hilals', 'launcher.exe': b'MZ l', 'bbport_dlss.dll': b'MZ b',
          'nvngx_dlss.dll': b'MZ n', 'background.png': b'p', 'README.txt': b'read',
          'user/config.json': b'{"default": 1}', 'user/input_config/default.ini': b'',
          'user/patches/nhl24.xml': b'<patch/>'}
HAJDEO = {k: v for k, v in HILALS.items() if k not in ('bbport_dlss.dll', 'nvngx_dlss.dll')}


def settle(ctl):
    end, calm = time.monotonic() + 10, 0
    while calm < 4 and time.monotonic() < end:
        time.sleep(.005)
        calm = 0 if ctl.busy else calm + 1
    for t in threading.enumerate():
        if t.name == 'job':
            t.join(30)
    assert not ctl.busy


@pytest.fixture
def web(monkeypatch):
    return FakeGitHub(monkeypatch)


def no_utah_colours(monkeypatch):
    """Most tests here are about textures and the exe; their made-up game folders carry no real game, so the colour
    step has nothing to find. A test that wants the real colour step says so with @pytest.mark.colours."""
    monkeypatch.setattr(setup_ctl.SetupCtl, '_utah_game_root', lambda self, build=None: '')


@pytest.fixture
def fresh(request, tmp_path, monkeypatch, web):
    """An app folder with one build in it (HajDEO, whose game is the one game folder) and none of hilals."""
    if not request.node.get_closest_marker('colours'):
        no_utah_colours(monkeypatch)
    home = tmp_path / 'Overtime-NHL24'
    home.mkdir()
    hajdeo = install(home / 'NHL24-PC-v0.9.5', 'hajdeo')
    for ident in B.IDS:
        monkeypatch.delenv(B.ENV[ident], raising=False)         # the app looks only in its own folder (here: home)
    monkeypatch.setattr(B, '_parents', lambda: [str(home)])
    monkeypatch.setattr(procs, 'game_running', lambda: False)
    web.add(gh.REPOS['hilals'], 'v1.0.2', {'NHL24-PC-v1.0.2-ready-to-run.zip': make_zip(HILALS)})
    web.add(gh.REPOS['hilals'], 'v1.0.1', {'NHL24-PC-v1.0.1-ready-to-run.zip': make_zip(HILALS)})
    web.add(gh.REPOS['hajdeo'], 'v0.9.5', {'NHL24-PC-v0.9.5.zip': make_zip(HAJDEO)})
    assets = tmp_path / 'bundled-utah'
    assets.mkdir()
    files = []
    import json
    for name, data in (('a.dds', b'dds a'), ('b.dds', b'dds b')):
        (assets / name).write_bytes(data)
        files.append({'name': name, 'size': len(data),
                      'sha256': hashlib.sha256(data).hexdigest()})
    manifest = (json.dumps({'bundle': utah_bundle.BUNDLE_ID, 'files': files}, indent=2) + '\n').encode()
    (assets / 'manifest.json').write_bytes(manifest)
    monkeypatch.setattr(utah_bundle, 'DIR', str(assets))
    monkeypatch.setattr(utah_bundle, 'MANIFEST_SHA256', hashlib.sha256(manifest).hexdigest())
    _host, ctl, api = app_main.build(reopen=False)
    return home, hajdeo, ctl, api


def test_a_missing_build_is_downloaded_into_the_app_folder(fresh):
    home, hajdeo, ctl, api = fresh
    view = ctl.parts['setup'].view()
    assert {g['id']: g['have'] for g in view['get']} == {'hilals': False, 'hajdeo': True}
    api.setup_download('hilals')
    settle(ctl)
    assert ctl.status['tone'] == 'good', ctl.status
    made = home / 'NHL24-PC-v1.0.2-Hilals'
    assert made.is_dir() and (made / 'nhl24.exe').read_bytes() == b'MZ hilals'
    assert (made / 'bbport_dlss.dll').exists() and (made / 'user' / 'config.json').read_bytes() == b'{"default": 1}'
    build = ctl.builds.get('hilals')
    assert build is not None and build.root == str(made) and build.version == '1.0.2'
    # the new build plays the same game as the other: nothing large was copied into its folder
    assert build.eboot == str(hajdeo / 'game' / 'eboot.bin')
    assert (made / 'user' / 'game_path.txt').read_bytes() == f"{hajdeo / 'game' / 'eboot.bin'}\r\n".encode('ascii')
    assert not (made / 'game').exists()
    assert {g['id']: g['have'] for g in ctl.parts['setup'].view()['get']} == {'hilals': True, 'hajdeo': True}


def test_a_build_that_is_already_there_is_not_downloaded_again(fresh):
    home, hajdeo, ctl, api = fresh
    reply = api.setup_download('hajdeo')
    assert 'already here' in reply['error'] and not ctl.busy


def test_a_zip_with_an_unsafe_name_leaves_nothing_behind(fresh, web):
    home, hajdeo, ctl, api = fresh
    web.releases[gh.REPOS['hilals']] = []
    web.latest.pop(gh.REPOS['hilals'], None)
    web.add(gh.REPOS['hilals'], 'v1.0.4', {'NHL24-PC-v1.0.4-ready-to-run.zip': make_zip(
        {'nhl24.exe': b'MZ', 'bbport_dlss.dll': b'MZ', '../evil.dll': b'x'})})
    api.setup_download('hilals')
    settle(ctl)
    assert ctl.status['tone'] == 'bad' and 'unsafe name' in ctl.status['text']
    assert not (home / 'NHL24-PC-v1.0.4').exists() and not (home.parent / 'evil.dll').exists()
    assert ctl.builds.get('hilals') is None


def test_a_zip_with_an_unsafe_name_is_refused_whole(tmp_path):
    out = tmp_path / 'bad.zip'
    import zipfile
    with zipfile.ZipFile(out, 'w') as z:
        z.writestr('nhl24.exe', b'MZ')
        z.writestr('../evil.dll', b'x')
    with pytest.raises(gh.ReleaseError, match='unsafe name'):
        gh.unpack_all(str(out), str(tmp_path / 'files'))
    assert not (tmp_path / 'evil.dll').exists()


def test_unpack_all_keeps_every_file_and_the_top_folder(tmp_path):
    z = tmp_path / 'ok.zip'
    z.write_bytes(make_zip({'NHL24-PC-v1.0.2/nhl24.exe': b'MZ', 'NHL24-PC-v1.0.2/tex.dll': b'MZ t',
                            'NHL24-PC-v1.0.2/user/config.json': b'{}'}))
    root = gh.unpack_all(str(z), str(tmp_path / 'files'))
    assert pathlib.Path(root) == tmp_path / 'files' / 'NHL24-PC-v1.0.2'
    got = sorted(p.relative_to(root).as_posix() for p in pathlib.Path(root).rglob('*') if p.is_file())
    assert got == ['nhl24.exe', 'tex.dll', 'user/config.json']


def test_a_release_without_a_zip_is_not_taken_for_a_new_build(fresh, web):
    home, hajdeo, ctl, api = fresh
    web.releases[gh.REPOS['hilals']] = []
    web.latest.pop(gh.REPOS['hilals'], None)
    web.add(gh.REPOS['hilals'], 'v1.0.3', {'nhl24.exe': b'MZ h', 'launcher.exe': b'MZ l'})
    api.setup_download('hilals')
    settle(ctl)
    assert ctl.status['tone'] == 'bad' and 'zip' in ctl.status['text']
    assert not (home / 'NHL24-PC-v1.0.3').exists()


# --- hilals' Utah Mammoth textures, applied to every hilals-based build (textures only)
UTAH_FILES = {'slot/DATA': b'data', 'slot/INDEX': b'idx', 'slot/NAME': b'RosterCustom6',
              'slot/sce_sys/param.sfo': b'sfo', 'user/texture_override/a.dds': b'dds a',
              'user/texture_override/b.dds': b'dds b', 'install.bat': b'@echo off'}


def add_utah(web, data, tag='v1.0.2', name='NHL24-Utah-Roster-2026-10-30.zip'):
    repo = gh.REPOS['hilals']
    rel = next(r for r in web.releases[repo] if r['tag_name'] == tag)
    url = f'https://github.com/{repo}/releases/download/{tag}/{name}'
    web.files[url] = data
    rel['assets'].append({'name': name, 'size': len(data), 'state': 'uploaded', 'browser_download_url': url,
                          'digest': 'sha256:' + hashlib.sha256(data).hexdigest()})


def test_bundled_utah_assets_are_present():
    import json
    folder = pathlib.Path(setup_ctl.UTAH_ASSET_DIR_DEFAULT)
    manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
    assert manifest['bundle'] == utah_bundle.BUNDLE_ID
    listed = {item['name']: item for item in manifest['files']}
    assert len(listed) >= 32
    files = sorted(folder.glob('*.dds'))
    assert sorted(p.name for p in files) == sorted(listed)
    for p in files:
        raw = p.read_bytes()
        item = listed[p.name]
        assert raw[:4] == b'DDS ' and len(raw) == item['size']
        assert hashlib.sha256(raw).hexdigest() == item['sha256']


def test_utah_for_finds_only_the_pack_asset():
    rel = {'assets': [{'name': 'NHL24-PC-v1.0.2-ready-to-run.zip'}, {'name': 'nhl24.exe'},
                      {'name': 'NHL24-Utah-Roster-2026-10-30.zip'}]}
    assert gh.utah_for(rel)['name'] == 'NHL24-Utah-Roster-2026-10-30.zip'
    assert gh.utah_for({'assets': [{'name': 'NHL24-PC-v1.0.2-ready-to-run.zip'}]}) is None


def test_unpack_utah_extracts_textures_and_names_the_slot(tmp_path):
    z = tmp_path / 'utah.zip'
    z.write_bytes(make_zip(UTAH_FILES))
    pack = gh.unpack_utah(str(z), str(tmp_path / 'pack'))
    assert pathlib.Path(pack['slot']).name == 'RosterCustom6' and pack['name'] == 'RosterCustom6'
    assert sorted(pathlib.Path(p).name for p in pack['textures']) == ['a.dds', 'b.dds']
    assert (pathlib.Path(pack['slot']) / 'DATA').read_bytes() == b'data'
    assert not (tmp_path / 'install.bat').exists()          # its scripts are never run


def test_unpack_utah_refuses_unsafe_or_incomplete_zips(tmp_path):
    bad = tmp_path / 'bad.zip'
    bad.write_bytes(make_zip({**UTAH_FILES, '../evil.dll': b'x'}))
    with pytest.raises(gh.ReleaseError, match='unsafe name'):
        gh.unpack_utah(str(bad), str(tmp_path / 'a'))
    assert not (tmp_path / 'evil.dll').exists()
    note = tmp_path / 'note.zip'
    note.write_bytes(make_zip({'slot/DATA': b'd', 'slot/INDEX': b'i', 'slot/NAME': b'RosterCustom6'}))
    with pytest.raises(gh.ReleaseError, match='no textures'):
        gh.unpack_utah(str(note), str(tmp_path / 'b'))
    empty = tmp_path / 'empty.zip'
    empty.write_bytes(make_zip({'user/texture_override/a.dds': b'd'}))
    with pytest.raises(gh.ReleaseError, match='no roster slot'):
        gh.unpack_utah(str(empty), str(tmp_path / 'c'))


def test_the_utah_update_copies_local_textures_to_all_builds(fresh, web):
    home, hajdeo, ctl, api = fresh
    install(home / 'emulator' / 'dist', B.VRAM)
    ctl.builds.refresh()
    api.setup_download('hilals')
    settle(ctl)
    hilals, vram, hajdeo_b = ctl.builds.get('hilals'), ctl.builds.get(B.VRAM), ctl.builds.get('hajdeo')
    tex = pathlib.Path(vram.user_dir) / 'texture_override'
    shutil.rmtree(tex, ignore_errors=True)
    tex.mkdir(parents=True, exist_ok=True)
    (tex / 'a.dds').write_bytes(b'dds a')
    (tex / 'b.dds').write_bytes(b'dds b')
    asked = len(web.asked)
    view = ctl.parts['setup'].view()['utah']
    assert view['have'] and set(view['builds']) == {hilals.name, vram.name, hajdeo_b.name}
    api.setup_utah()
    settle(ctl)
    assert ctl.status['tone'] == 'good', ctl.status
    assert len(web.asked) == asked                       # local textures: no download
    for b in (hilals, vram, hajdeo_b):
        p = pathlib.Path(b.user_dir) / 'texture_override'
        assert sorted(x.name for x in p.glob('*.dds')) == ['a.dds', 'b.dds']
        assert (p / 'a.dds').read_bytes() == b'dds a'
    # textures only: no roster slots are created or touched
    assert not pathlib.Path(hilals.save_dir).exists() or not list(pathlib.Path(hilals.save_dir).glob('RosterCustom*'))
    v = ctl.parts['setup'].view()['utah']
    assert v['installed'] and v['textures'] == 2 and set(v['where']) == {hilals.name, vram.name, hajdeo_b.name}


def test_the_utah_update_fills_a_build_that_is_missing_its_textures(fresh, web):
    home, hajdeo, ctl, api = fresh
    install(home / 'emulator' / 'dist', B.VRAM)
    ctl.builds.refresh()
    api.setup_download('hilals')
    settle(ctl)
    hilals, vram = ctl.builds.get('hilals'), ctl.builds.get(B.VRAM)
    shutil.rmtree(pathlib.Path(vram.user_dir) / 'texture_override', ignore_errors=True)
    tex = pathlib.Path(hilals.user_dir) / 'texture_override'
    tex.mkdir(parents=True, exist_ok=True)
    (tex / 'a.dds').write_bytes(b'dds a')
    (tex / 'b.dds').write_bytes(b'dds b')
    asked = len(web.asked)
    api.setup_utah()
    settle(ctl)
    assert ctl.status['tone'] == 'good', ctl.status
    assert len(web.asked) == asked                       # copied from the other build, no download
    for b in (hilals, vram):
        p = pathlib.Path(b.user_dir) / 'texture_override'
        assert sorted(x.name for x in p.glob('*.dds')) == ['a.dds', 'b.dds']


def test_the_utah_update_uses_bundled_textures_when_no_textures_are_here(fresh, web):
    home, hajdeo, ctl, api = fresh
    install(home / 'emulator' / 'dist', B.VRAM)
    ctl.builds.refresh()
    shutil.rmtree(pathlib.Path(ctl.builds.get(B.VRAM).user_dir) / 'texture_override', ignore_errors=True)
    api.setup_download('hilals')
    settle(ctl)
    add_utah(web, make_zip(UTAH_FILES))
    api.setup_utah()
    settle(ctl)
    assert ctl.status['tone'] == 'good', ctl.status
    for ident in ('hilals', B.VRAM):
        p = pathlib.Path(ctl.builds.get(ident).user_dir) / 'texture_override'
        assert sorted(x.name for x in p.glob('*.dds')) == ['a.dds', 'b.dds']
        assert (p / 'a.dds').read_bytes() == b'dds a'
    v = ctl.parts['setup'].view()['utah']
    assert v['installed'] and v['tag'] == 'bundled' and v['textures'] == 2
    assert v['where']
    hilals = ctl.builds.get('hilals')
    assert not pathlib.Path(hilals.save_dir).exists() or not list(pathlib.Path(hilals.save_dir).glob('RosterCustom*'))


def test_the_utah_update_works_on_hajdeo_alone_and_refuses_without_any_build(fresh, monkeypatch):
    home, hajdeo, ctl, api = fresh
    view = ctl.parts['setup'].view()['utah']
    assert view['have'] is True and view['builds'] == [ctl.builds.get('hajdeo').name]
    monkeypatch.setattr(ctl.builds, 'all', lambda: [])
    reply = api.setup_utah()
    assert 'No hilals, HajDEO or Tallcedar-native build' in reply['error'] and not ctl.busy


def test_the_utah_update_is_refused_while_nhl24_runs(fresh, web, monkeypatch):
    home, hajdeo, ctl, api = fresh
    api.setup_download('hilals')
    settle(ctl)
    add_utah(web, make_zip(UTAH_FILES))
    asked = len(web.asked)
    monkeypatch.setattr(setup_ctl.configfile, 'blocked', lambda: True)
    reply = api.setup_utah()
    assert 'NHL 24 is running' in reply['error'] and len(web.asked) == asked


def test_setup_look_fetches_utah_textures_for_a_fresh_tallcedar_build(fresh, web):
    home, hajdeo, ctl, api = fresh
    install(home / 'emulator' / 'dist', B.VRAM)
    ctl.builds.refresh()
    vram = ctl.builds.get(B.VRAM)
    shutil.rmtree(pathlib.Path(vram.user_dir) / 'texture_override', ignore_errors=True)
    add_utah(web, make_zip(UTAH_FILES))
    api.setup_look()
    settle(ctl)
    assert ctl.status['tone'] == 'good', ctl.status
    tex = pathlib.Path(vram.user_dir) / 'texture_override'
    assert sorted(x.name for x in tex.glob('*.dds')) == ['a.dds', 'b.dds']
    assert (tex / 'a.dds').read_bytes() == b'dds a'
    asked = len(web.asked)
    api.setup_look()
    settle(ctl)
    assert len(web.asked) == asked                       # already there: no second lookup
    assert ctl.parts['setup'].view()['utah']['installed']


# --- the rebuilt hilals v1.0.2 nhl24.exe (APP_VER 01.00 + 01.60 hook), pinned to release v0.1.7 -----------------------------
STOCK_EXE = b'MZ hilals-v1.0.2-shipped' + bytes(range(64))
REBUILT_EXE = b'MZ hilals-v1.0.2-rebuilt-utah' + bytes(reversed(range(64)))
PIN_URL = 'https://github.com/tallcedar-iptv/Overtime-NHL24/releases/download/v0.1.7/hilals-nhl24-1.0.2-utah.exe'


def stock_hash(monkeypatch):
    monkeypatch.setattr(gh, 'HILALS_102', hashlib.sha256(STOCK_EXE).hexdigest())


def pin_exe(monkeypatch, web, data=REBUILT_EXE):
    asset = {'name': 'hilals-nhl24-1.0.2-utah.exe', 'url': PIN_URL, 'size': len(data),
             'sha256': hashlib.sha256(data).hexdigest()}
    monkeypatch.setattr(gh, 'UTAH_EXE', asset)
    web.files[PIN_URL] = data
    return asset


def make_sfo(app_ver, title='CUSA37933'):
    """A minimal param.sfo that builds._sfo reads."""
    entries = [('APP_VER', app_ver), ('TITLE_ID', title)]
    keys_at = 20 + 16 * len(entries)
    keys, offsets = b'', []
    for name, value in entries:
        offsets.append((len(keys), len(value.encode()) + 1))
        keys += name.encode() + b'\0'
    data_at = keys_at + len(keys)
    rows, data = [], b''
    for (name, value), (key_at, size) in zip(entries, offsets):
        rows.append(struct.pack('<HHIII', key_at, 0x0204, size, size, len(data)))
        data += value.encode() + b'\0'
    return struct.pack('<4s4I', b'\0PSF', 0x101, keys_at, data_at, len(entries)) + b''.join(rows) + keys + data


def write_version(root, app_ver, update=''):
    """Write the game's own param.sfo (APP_VER) and optionally <game>-UPDATE's overlay; returns builds.game_info."""
    root = pathlib.Path(root)
    game = root / 'game'
    game.mkdir(parents=True, exist_ok=True)
    eboot = game / 'eboot.bin'
    if not eboot.exists():
        eboot.write_bytes(b'x')
    sce = game / 'sce_sys'
    sce.mkdir(parents=True, exist_ok=True)
    if app_ver is not None:
        (sce / 'param.sfo').write_bytes(make_sfo(app_ver))
    if update:
        up = root / 'game-UPDATE' / 'sce_sys'
        up.mkdir(parents=True, exist_ok=True)
        (up / 'param.sfo').write_bytes(make_sfo(update))
    return B.game_info(str(eboot))


def set_textures(build, names=('a.dds', 'b.dds')):
    tex = pathlib.Path(build.user_dir) / 'texture_override'
    shutil.rmtree(tex, ignore_errors=True)
    if names:
        tex.mkdir(parents=True, exist_ok=True)
        for n in names:
            (tex / n).write_bytes({b'a.dds': b'dds a', b'b.dds': b'dds b'}.get(n.encode(), b'dds ' + n.encode()))
    return tex


def add_hilals(home, ctl, exe=STOCK_EXE, app_ver='01.00', update='', textures=True):
    root = install(home / 'NHL24-PC-v1.0.2-Hilals', 'hilals')
    (root / 'nhl24.exe').write_bytes(exe)
    write_version(root, app_ver, update)
    build = B.read(str(root))
    assert build is not None and build.id == 'hilals'
    set_textures(build, ('placeholder.dds',) if textures else ())
    ctl.builds.refresh()
    ctl.builds_changed()
    return ctl.builds.get('hilals'), root


def add_vram(home, ctl):
    root = install(home / 'emulator' / 'dist', B.VRAM)
    ctl.builds.refresh()
    ctl.builds_changed()
    return ctl.builds.get(B.VRAM), root


def no_temp(root):
    assert not [p for p in pathlib.Path(root).rglob('*.ot24-*')]


def cache_download_empty():
    return list(pathlib.Path(paths.app_dir(paths.CACHE, 'download')).iterdir()) == []


def dds_names(build):
    tex = pathlib.Path(build.user_dir) / 'texture_override'
    return sorted(p.name for p in tex.glob('*.dds'))


def test_the_pinned_hilals_exe_constants():
    assert gh.HILALS_102 == 'a527ce47ab7d365bc936faf46c52416952b1b5da7eb0923cc6e72628150f09a3'
    asset = gh.UTAH_EXE
    assert asset['name'] == 'hilals-nhl24-1.0.2-utah.exe'
    assert asset['url'] == PIN_URL
    assert asset['url'].startswith('https://github.com/tallcedar-iptv/Overtime-NHL24/releases/download/v0.1.7/')
    assert asset['sha256'] == 'b9e6488ae22704b87de3ff9cbbe68f2d9f5455b0d9e1af4324f943e3da960bed'
    assert asset['size'] == 59892224 and asset['size'] > 40 << 20


def test_the_utah_update_replaces_the_stock_hilals_exe_on_0100(fresh, web, monkeypatch):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    hilals, root = add_hilals(home, ctl, textures=False)
    vram, vroot = add_vram(home, ctl)
    set_textures(hilals, ('a.dds', 'b.dds'))
    set_textures(vram, ())
    vram_exe = (vroot / 'nhl24.exe').read_bytes()
    api.setup_utah()
    settle(ctl)
    assert ctl.status['tone'] == 'good', ctl.status
    assert 'replaced' in ctl.status['text'] and 'nhl24.exe.hilals-1.0.2.stock' in ctl.status['text']
    assert (root / 'nhl24.exe').read_bytes() == REBUILT_EXE
    assert (root / 'nhl24.exe.hilals-1.0.2.stock').read_bytes() == STOCK_EXE
    assert (vroot / 'nhl24.exe').read_bytes() == vram_exe
    assert not list(vroot.glob('*.stock'))
    no_temp(root)
    no_temp(vroot)
    assert cache_download_empty()
    assert web.asked.count(PIN_URL) == 1
    for b in (hilals, vram):
        assert dds_names(b) == ['a.dds', 'b.dds']
    view = ctl.parts['setup'].view()['utah']
    assert view['exe'] == {'build': hilals.name, 'state': 'updated', 'version': '01.00', 'needs': False}
    # a second Apply does nothing and does not fetch the exe again
    asked = len(web.asked)
    api.setup_utah()
    settle(ctl)
    assert ctl.status['tone'] == 'good' and 'already' in ctl.status['text']
    assert len(web.asked) == asked and (root / 'nhl24.exe').read_bytes() == REBUILT_EXE


@pytest.mark.parametrize('payload', ['wrong', 'truncated', 'oversized'])
def test_a_wrong_payload_leaves_the_exe_and_backup_untouched(fresh, web, monkeypatch, payload):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    web.files[PIN_URL] = {'wrong': b'evil', 'truncated': REBUILT_EXE[:-1], 'oversized': REBUILT_EXE + b'x'}[payload]
    hilals, root = add_hilals(home, ctl, textures=False)
    vram, vroot = add_vram(home, ctl)
    set_textures(hilals, ('a.dds', 'b.dds'))
    set_textures(vram, ())
    api.setup_utah()
    settle(ctl)
    assert ctl.status['tone'] == 'caution', ctl.status
    assert "Hilals' nhl24.exe was not changed" in ctl.status['text']
    assert 'Utah Mammoth textures applied' in ctl.status['text']
    assert (root / 'nhl24.exe').read_bytes() == STOCK_EXE
    assert not (root / 'nhl24.exe.hilals-1.0.2.stock').exists()
    no_temp(root)
    assert cache_download_empty()
    for b in (hilals, vram):
        assert dds_names(b) == ['a.dds', 'b.dds']


@pytest.mark.parametrize('kind', ['404', 'offline'])
def test_a_failed_exe_download_keeps_textures_and_reports_caution(fresh, web, monkeypatch, kind):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    web.error = (urllib.error.HTTPError(PIN_URL, 404, 'Not Found', {}, None) if kind == '404'
                 else urllib.error.URLError('offline'))
    hilals, root = add_hilals(home, ctl, textures=False)
    vram, vroot = add_vram(home, ctl)
    set_textures(hilals, ('a.dds', 'b.dds'))
    set_textures(vram, ())
    api.setup_utah()
    settle(ctl)
    assert ctl.status['tone'] == 'caution', ctl.status
    assert 'Utah Mammoth textures applied' in ctl.status['text']
    assert "Hilals' nhl24.exe was not changed" in ctl.status['text']
    assert (root / 'nhl24.exe').read_bytes() == STOCK_EXE
    assert not (root / 'nhl24.exe.hilals-1.0.2.stock').exists()
    no_temp(root)
    assert cache_download_empty()
    for b in (hilals, vram):
        assert dds_names(b) == ['a.dds', 'b.dds']


def test_a_missing_bundled_utah_asset_ends_bad(fresh, web, monkeypatch, tmp_path):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    hilals, root = add_hilals(home, ctl, textures=False)
    _vram, vroot = add_vram(home, ctl)
    set_textures(ctl.builds.get(B.VRAM), ())
    monkeypatch.setattr(utah_bundle, 'DIR', str(tmp_path / 'missing-utah'))
    api.setup_utah()
    settle(ctl)
    assert ctl.status['tone'] == 'bad'
    assert 'bundled Utah textures are missing' in ctl.status['text']
    assert (root / 'nhl24.exe').read_bytes() == STOCK_EXE
    assert web.asked.count(PIN_URL) == 0


def test_an_already_updated_hilals_exe_is_not_downloaded_again(fresh, web, monkeypatch):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    hilals, root = add_hilals(home, ctl, exe=REBUILT_EXE)
    (root / 'nhl24.exe.hilals-1.0.2.stock').write_bytes(STOCK_EXE)
    set_textures(hilals, ('a.dds', 'b.dds'))
    asked = len(web.asked)
    api.setup_utah()
    settle(ctl)
    assert ctl.status['tone'] == 'good' and 'already' in ctl.status['text']
    assert len(web.asked) == asked and web.asked.count(PIN_URL) == 0
    assert (root / 'nhl24.exe').read_bytes() == REBUILT_EXE
    assert (root / 'nhl24.exe.hilals-1.0.2.stock').read_bytes() == STOCK_EXE


@pytest.mark.parametrize('base,update', [('01.60', ''), ('01.00', '01.60')])
def test_0160_keeps_hilals_own_exe_and_copies_textures(fresh, web, monkeypatch, base, update):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    hilals, root = add_hilals(home, ctl, app_ver=base, update=update)
    vram, vroot = add_vram(home, ctl)
    set_textures(hilals, ('a.dds', 'b.dds'))
    set_textures(vram, ())
    info = B.game_info(hilals.eboot)
    assert (info['version'], info['update']) == (base, update)
    asked = len(web.asked)
    api.setup_utah()
    settle(ctl)
    assert ctl.status['tone'] == 'good' and '01.60' in ctl.status['text']
    assert (root / 'nhl24.exe').read_bytes() == STOCK_EXE
    assert not (root / 'nhl24.exe.hilals-1.0.2.stock').exists()
    assert len(web.asked) == asked and PIN_URL not in web.asked
    for b in (hilals, vram):
        assert dds_names(b) == ['a.dds', 'b.dds']


@pytest.mark.parametrize('base,update,replaced', [('01.60', '01.00', True), ('01.00', '01.60', False)])
def test_update_param_sfo_decides_the_version(fresh, web, monkeypatch, base, update, replaced):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    hilals, root = add_hilals(home, ctl, app_ver=base, update=update)
    set_textures(hilals, ('a.dds', 'b.dds'))
    info = B.game_info(hilals.eboot)
    assert (info['version'], info['update']) == (base, update)
    api.setup_utah()
    settle(ctl)
    assert ctl.status['tone'] == 'good'
    if replaced:
        assert (root / 'nhl24.exe').read_bytes() == REBUILT_EXE
        assert (root / 'nhl24.exe.hilals-1.0.2.stock').read_bytes() == STOCK_EXE
        assert web.asked.count(PIN_URL) == 1
    else:
        assert (root / 'nhl24.exe').read_bytes() == STOCK_EXE
        assert not (root / 'nhl24.exe.hilals-1.0.2.stock').exists()
        assert PIN_URL not in web.asked


@pytest.mark.parametrize('case', ['missing', 'other'])
def test_unknown_version_or_other_exe_hash_is_left_alone(fresh, web, monkeypatch, case):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    if case == 'missing':
        hilals, root = add_hilals(home, ctl, exe=STOCK_EXE, app_ver='01.00')
        (root / 'game' / 'sce_sys' / 'param.sfo').unlink(missing_ok=True)
        expected = STOCK_EXE
    else:
        hilals, root = add_hilals(home, ctl, exe=b'MZ someone else', app_ver='01.00')
        expected = b'MZ someone else'
    set_textures(hilals, ('a.dds', 'b.dds'))
    asked = len(web.asked)
    api.setup_utah()
    settle(ctl)
    assert ctl.status['tone'] == 'good'
    assert (root / 'nhl24.exe').read_bytes() == expected
    assert not (root / 'nhl24.exe.hilals-1.0.2.stock').exists()
    assert len(web.asked) == asked and PIN_URL not in web.asked
    if case == 'missing':
        assert 'not known' in ctl.status['text'] and 'not 01.00' in ctl.status['text']
    else:
        assert "not hilals' shipped v1.0.2" in ctl.status['text']


def test_a_pre_existing_wrong_stock_backup_refuses_the_replace(fresh, web, monkeypatch):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    hilals, root = add_hilals(home, ctl)
    set_textures(hilals, ('a.dds', 'b.dds'))
    backup = root / 'nhl24.exe.hilals-1.0.2.stock'
    backup.write_bytes(b'not the stock exe')
    api.setup_utah()
    settle(ctl)
    assert ctl.status['tone'] == 'caution'
    assert 'nhl24.exe.hilals-1.0.2.stock' in ctl.status['text']
    assert (root / 'nhl24.exe').read_bytes() == STOCK_EXE
    assert backup.read_bytes() == b'not the stock exe'
    no_temp(root)
    assert cache_download_empty()


def test_a_game_started_during_the_download_stops_the_replace(fresh, web, monkeypatch):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    hilals, root = add_hilals(home, ctl, textures=False)
    vram, vroot = add_vram(home, ctl)
    set_textures(hilals, ('a.dds', 'b.dds'))
    set_textures(vram, ())
    fired = []

    def on_read(_answer):
        if not fired:
            fired.append(1)
            monkeypatch.setattr(procs, 'game_running', lambda: True)
    web.on_read = on_read
    api.setup_utah()
    settle(ctl)
    assert fired and ctl.status['tone'] == 'caution', ctl.status
    assert 'Close NHL 24 first' in ctl.status['text'] or 'NHL 24 is running' in ctl.status['text']
    assert (root / 'nhl24.exe').read_bytes() == STOCK_EXE
    assert not (root / 'nhl24.exe.hilals-1.0.2.stock').exists()
    no_temp(root)
    assert cache_download_empty()
    for b in (hilals, vram):
        assert dds_names(b) == ['a.dds', 'b.dds']


@pytest.mark.parametrize('change', ['version', 'hash'])
def test_a_version_or_exe_change_during_the_download_stops_the_replace(fresh, web, monkeypatch, change):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    hilals, root = add_hilals(home, ctl)
    set_textures(hilals, ('a.dds', 'b.dds'))
    part = ctl.parts['setup']
    fired = []

    def on_read(_answer):
        if fired:
            return
        fired.append(1)
        if change == 'version':
            monkeypatch.setattr(part, '_effective_version', lambda build: '01.60')
        else:
            (root / 'nhl24.exe').write_bytes(b'MZ changed by hand')
    web.on_read = on_read
    api.setup_utah()
    settle(ctl)
    assert fired and ctl.status['tone'] == 'caution', ctl.status
    assert not (root / 'nhl24.exe.hilals-1.0.2.stock').exists()
    no_temp(root)
    assert cache_download_empty()
    if change == 'version':
        assert '01.60' in ctl.status['text'] and 'not 01.00' in ctl.status['text']
        assert (root / 'nhl24.exe').read_bytes() == STOCK_EXE
    else:
        assert 'changed while the download ran' in ctl.status['text']
        assert (root / 'nhl24.exe').read_bytes() == b'MZ changed by hand'


def test_a_replace_permission_error_leaves_the_original_exe(fresh, web, monkeypatch):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    hilals, root = add_hilals(home, ctl)
    vram, vroot = add_vram(home, ctl)
    set_textures(hilals, ('a.dds', 'b.dds'))
    set_textures(vram, ())
    real_replace = setup_ctl.durable.replace

    def bad_replace(src, dst):
        if os.path.normcase(os.path.abspath(dst)) == os.path.normcase(str(root / 'nhl24.exe')):
            raise PermissionError(13, 'Permission denied', str(root / 'nhl24.exe'))
        return real_replace(src, dst)
    monkeypatch.setattr(setup_ctl.durable, 'replace', bad_replace)
    api.setup_utah()
    settle(ctl)
    assert ctl.status['tone'] == 'caution', ctl.status
    assert 'in use' in ctl.status['text'] or 'does not let it be changed' in ctl.status['text']
    assert (root / 'nhl24.exe').read_bytes() == STOCK_EXE
    no_temp(root)
    for b in (hilals, vram):
        assert dds_names(b) == ['a.dds', 'b.dds']


def test_tallcedar_native_exe_is_never_replaced(fresh, web, monkeypatch):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    hilals, root = add_hilals(home, ctl)
    _vram, vroot = add_vram(home, ctl)
    (vroot / 'nhl24.exe').write_bytes(STOCK_EXE)     # even stock-looking on 01.00, the Tallcedar-native exe is never touched
    write_version(vroot, '01.00')
    ctl.builds.refresh()
    ctl.builds_changed()
    vram = ctl.builds.get(B.VRAM)
    set_textures(hilals, ('a.dds', 'b.dds'))
    set_textures(vram, ())
    api.setup_utah()
    settle(ctl)
    assert ctl.status['tone'] == 'good', ctl.status
    assert (root / 'nhl24.exe').read_bytes() == REBUILT_EXE
    assert (root / 'nhl24.exe.hilals-1.0.2.stock').read_bytes() == STOCK_EXE
    assert (vroot / 'nhl24.exe').read_bytes() == STOCK_EXE
    assert not (vroot / 'nhl24.exe.hilals-1.0.2.stock').exists()
    for b in (hilals, vram):
        assert dds_names(b) == ['a.dds', 'b.dds']


def test_only_tallcedar_native_never_fetches_or_replaces_the_exe(fresh, web, monkeypatch):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    add_utah(web, make_zip(UTAH_FILES))
    vram, vroot = add_vram(home, ctl)
    (vroot / 'nhl24.exe').write_bytes(STOCK_EXE)
    write_version(vroot, '01.00')
    ctl.builds.refresh()
    ctl.builds_changed()
    vram = ctl.builds.get(B.VRAM)
    set_textures(vram, ())
    api.setup_utah()
    settle(ctl)
    assert ctl.status['tone'] == 'good'
    assert (vroot / 'nhl24.exe').read_bytes() == STOCK_EXE
    assert not (vroot / 'nhl24.exe.hilals-1.0.2.stock').exists()
    assert PIN_URL not in web.asked
    assert dds_names(vram) == ['a.dds', 'b.dds']


def test_setup_look_leaves_a_hilals_build_alone_and_the_button_updates_it(fresh, web, monkeypatch):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    add_utah(web, make_zip(UTAH_FILES))
    hilals, root = add_hilals(home, ctl, textures=False)
    for _ in range(3):
        api.setup_look()
        settle(ctl)
    assert (root / 'nhl24.exe').read_bytes() == STOCK_EXE
    assert not (root / 'nhl24.exe.hilals-1.0.2.stock').exists()
    assert dds_names(hilals) == []
    assert web.asked.count(PIN_URL) == 0 and ctl.parts['setup']._utah_auto_tried is False
    api.setup_utah()
    settle(ctl)
    assert ctl.status['tone'] == 'good', ctl.status
    assert (root / 'nhl24.exe').read_bytes() == REBUILT_EXE
    assert (root / 'nhl24.exe.hilals-1.0.2.stock').read_bytes() == STOCK_EXE
    assert dds_names(hilals) == ['a.dds', 'b.dds']
    assert ctl.parts['setup'].view()['utah']['exe']['state'] == 'updated'
    assert web.asked.count(PIN_URL) == 1


def test_setup_look_does_not_download_the_exe_on_0160(fresh, web, monkeypatch):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    hilals, root = add_hilals(home, ctl, app_ver='01.60', textures=True)
    set_textures(hilals, ('a.dds', 'b.dds'))
    asked = len(web.asked)
    api.setup_look()
    settle(ctl)
    assert len(web.asked) == asked and not ctl.busy
    assert (root / 'nhl24.exe').read_bytes() == STOCK_EXE
    assert not (root / 'nhl24.exe.hilals-1.0.2.stock').exists()
    assert ctl.parts['setup']._utah_auto_tried is False


def test_the_button_on_0160_copies_only_textures_to_hilals(fresh, web, monkeypatch):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    add_utah(web, make_zip(UTAH_FILES))
    hilals, root = add_hilals(home, ctl, app_ver='01.60', textures=False)
    api.setup_look()
    settle(ctl)
    assert dds_names(hilals) == []                         # a look does not touch hilals
    api.setup_utah()
    settle(ctl)
    assert ctl.status['tone'] == 'good', ctl.status
    assert '01.60' in ctl.status['text']
    assert dds_names(hilals) == ['a.dds', 'b.dds']
    assert (root / 'nhl24.exe').read_bytes() == STOCK_EXE
    assert not (root / 'nhl24.exe.hilals-1.0.2.stock').exists()
    assert PIN_URL not in web.asked


def test_auto_utah_retriggers_after_refresh_and_build_changed(fresh, web, monkeypatch):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    add_utah(web, make_zip(UTAH_FILES))
    vram, vroot = add_vram(home, ctl)
    set_textures(vram, ())
    api.setup_look()
    settle(ctl)
    assert ctl.status['tone'] == 'good'
    assert dds_names(vram) == ['a.dds', 'b.dds']
    assert ctl.parts['setup']._utah_auto_tried is True
    hilals, root = add_hilals(home, ctl, textures=False)    # a new hilals build: the automatic update still leaves it alone
    ctl.parts['setup']._utah_auto_tried = True              # prove refresh/build_changed resets the once-per-session flag
    api.setup_refresh()
    settle(ctl)
    assert ctl.parts['setup']._utah_auto_tried is False
    set_textures(vram, ())
    api.setup_look()
    settle(ctl)
    assert dds_names(vram) == ['a.dds', 'b.dds']            # the Tallcedar-native build is filled again
    assert dds_names(hilals) == []
    assert (root / 'nhl24.exe').read_bytes() == STOCK_EXE
    assert not (root / 'nhl24.exe.hilals-1.0.2.stock').exists()


def test_a_downloaded_hilals_build_is_not_updated_by_a_look(fresh, web, monkeypatch):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    write_version(hajdeo, '01.00')
    web.releases[gh.REPOS['hilals']] = []
    web.latest.pop(gh.REPOS['hilals'], None)
    web.add(gh.REPOS['hilals'], 'v1.0.2', {'NHL24-PC-v1.0.2-ready-to-run.zip': make_zip({**HILALS, 'nhl24.exe': STOCK_EXE})})
    add_utah(web, make_zip(UTAH_FILES), tag='v1.0.2')
    api.setup_look()
    settle(ctl)
    assert ctl.parts['setup']._utah_auto_tried is False
    api.setup_download('hilals')
    settle(ctl)
    assert ctl.status['tone'] == 'good', ctl.status
    made = home / 'NHL24-PC-v1.0.2-Hilals'
    assert (made / 'nhl24.exe').read_bytes() == STOCK_EXE
    api.setup_look()
    settle(ctl)
    assert (made / 'nhl24.exe').read_bytes() == STOCK_EXE
    assert not (made / 'nhl24.exe.hilals-1.0.2.stock').exists()
    assert PIN_URL not in web.asked
    assert ctl.parts['setup']._utah_auto_tried is False


def test_no_auto_utah_while_game_runs_or_app_busy(fresh, web, monkeypatch):
    home, hajdeo, ctl, api = fresh
    add_utah(web, make_zip(UTAH_FILES))
    vram, root = add_vram(home, ctl)
    set_textures(vram, ())
    part = ctl.parts['setup']

    monkeypatch.setattr(procs, 'game_running', lambda: True)
    api.setup_look()
    settle(ctl)
    assert part._utah_auto_tried is False and dds_names(vram) == []
    monkeypatch.setattr(procs, 'game_running', lambda: False)

    real_blocked = setup_ctl.configfile.blocked
    monkeypatch.setattr(setup_ctl.configfile, 'blocked', lambda: 'NHL 24 is running. Close it first.')
    api.setup_look()
    settle(ctl)
    assert part._utah_auto_tried is False and dds_names(vram) == []
    monkeypatch.setattr(setup_ctl.configfile, 'blocked', real_blocked)

    ctl.busy = 'another job'
    api.setup_look()
    assert part._utah_auto_tried is False and dds_names(vram) == []
    ctl.busy = None

    api.setup_look()
    settle(ctl)
    assert dds_names(vram) == ['a.dds', 'b.dds']
    assert part._utah_auto_tried is True


def test_a_hilals_build_without_a_user_folder_gets_its_own_line_and_the_rest_are_done(fresh, web, monkeypatch):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    hilals, root = add_hilals(home, ctl, textures=False)
    shutil.rmtree(root / 'user')
    ctl.builds.refresh()
    ctl.builds_changed()
    asked = len(web.asked)
    api.setup_look()
    settle(ctl)
    assert len(web.asked) == asked and not ctl.busy
    assert (root / 'nhl24.exe').read_bytes() == STOCK_EXE
    assert not (root / 'nhl24.exe.hilals-1.0.2.stock').exists()
    assert ctl.parts['setup']._utah_auto_tried is False
    reply = api.setup_utah()
    assert 'error' not in reply
    settle(ctl)
    assert ctl.status['tone'] == 'caution'
    assert 'Hilals has no user folder yet, so it was left out' in ctl.status['text']
    assert dds_names(ctl.builds.get('hajdeo')) == ['a.dds', 'b.dds']
    assert (root / 'nhl24.exe').read_bytes() == STOCK_EXE and web.asked.count(PIN_URL) == 0
    assert ctl.prefs['setup']['utah']['builds'] == [ctl.builds.get('hajdeo').name]


def test_utah_restore_removes_bundle_and_restores_previous_files(fresh, web):
    home, hajdeo, ctl, api = fresh
    vram, vroot = add_vram(home, ctl)
    tex = pathlib.Path(vram.user_dir) / 'texture_override'
    shutil.rmtree(tex, ignore_errors=True)
    tex.mkdir(parents=True)
    (tex / 'a.dds').write_bytes(b'previous custom a')
    (tex / 'extra.dds').write_bytes(b'unrelated')
    api.setup_utah()
    settle(ctl)
    assert ctl.status['tone'] == 'good', ctl.status
    assert (tex / 'a.dds').read_bytes() == b'dds a'
    assert (tex / 'b.dds').read_bytes() == b'dds b'
    part = ctl.parts['setup']
    part._run_utah_restore()
    settle(ctl)
    assert ctl.status['tone'] == 'good', ctl.status
    assert (tex / 'a.dds').read_bytes() == b'previous custom a'
    assert not (tex / 'b.dds').exists()
    assert (tex / 'extra.dds').read_bytes() == b'unrelated'
    assert ctl.parts['setup'].view()['utah']['installed'] is False


def test_setup_view_reports_the_hilals_exe_state(fresh, web, monkeypatch):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    assert ctl.parts['setup'].view()['utah']['exe'] is None
    hilals, root = add_hilals(home, ctl, app_ver='01.00')
    view = ctl.parts['setup'].view()['utah']['exe']
    assert view == {'build': hilals.name, 'state': 'stock', 'version': '01.00', 'needs': True}
    (root / 'nhl24.exe').write_bytes(REBUILT_EXE)
    ctl.parts['setup']._clear_utah_caches()
    view = ctl.parts['setup'].view()['utah']['exe']
    assert view['state'] == 'updated' and view['needs'] is False
    (root / 'nhl24.exe').write_bytes(STOCK_EXE)
    write_version(root, '01.60')
    ctl.parts['setup']._clear_utah_caches()
    view = ctl.parts['setup'].view()['utah']['exe']
    assert view == {'build': hilals.name, 'state': 'stock', 'version': '01.60', 'needs': False}


# --- the Utah colour step through install_utah / restore (the real colour step, a made-up game folder)
def _bad_layout_root(tmp_path, monkeypatch, name='gameA'):
    root = tmp_path / name
    (root / 'game').mkdir(parents=True)
    (root / 'game' / 'eboot.bin').write_bytes(b'')          # no Data folder: not a game layout
    monkeypatch.setattr(setup_ctl.SetupCtl, '_utah_game_root', lambda self, build=None: str(root))
    return root


@pytest.mark.colours
def test_a_problem_on_another_game_does_not_replace_the_applied_root(fresh, web, monkeypatch, tmp_path):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    hilals, root = add_hilals(home, ctl, app_ver='01.60', textures=True)
    set_textures(hilals, ('a.dds', 'b.dds'))
    other = _bad_layout_root(tmp_path, monkeypatch, 'gameB')
    ctl.remember(setup={'utah_colours': {'applied': True, 'root': str(tmp_path / 'gameA'), 'when': 'then'}})
    api.setup_utah()
    settle(ctl)
    pref = ctl.prefs['setup']['utah_colours']
    assert pref['applied'] is True and pref['root'] == str(tmp_path / 'gameA')   # A stays A
    assert pref['state'] == 'problem' and pref['problem_root'] == str(other)
    # restore acts on the recorded game, not the one pointed at now
    seen = []
    from overtime_roster.app import suite_engine
    monkeypatch.setattr(suite_engine, 'read_undo', lambda r, b: seen.append(r) or {'entries': []})
    ctl.parts['setup']._run_utah_restore()
    settle(ctl)
    assert seen == [str(tmp_path / 'gameA')]


@pytest.mark.colours
def test_setup_shows_the_colour_problem(fresh, web, monkeypatch, tmp_path):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    hilals, root = add_hilals(home, ctl, app_ver='01.60', textures=True)
    set_textures(hilals, ('a.dds', 'b.dds'))
    other = _bad_layout_root(tmp_path, monkeypatch)
    assert ctl.parts['setup'].view()['utah']['colours']['problem'] == ''
    api.setup_utah()
    settle(ctl)
    colours = ctl.parts['setup'].view()['utah']['colours']
    assert 'layout was not recognised' in colours['problem']
    assert ctl.status['tone'] == 'caution' and 'Utah team colours were not changed' in ctl.status['text']
    assert ctl.prefs['setup']['utah_colours']['problem_root'] == str(other)


@pytest.mark.colours
def test_a_game_without_the_update_gets_a_plain_note_not_a_warning(fresh, web, monkeypatch, tmp_path):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    hilals, root = add_hilals(home, ctl, app_ver='01.60', textures=True)
    set_textures(hilals, ('a.dds', 'b.dds'))
    game = tmp_path / 'baseonly'
    (game / 'game' / 'Data').mkdir(parents=True)
    (game / 'game' / 'eboot.bin').write_bytes(b'')          # a real layout with no game-UPDATE folder
    monkeypatch.setattr(setup_ctl.SetupCtl, '_utah_game_root', lambda self, build=None: str(game))
    api.setup_utah()
    settle(ctl)
    assert ctl.status['tone'] == 'good', ctl.status
    assert 'need the 01.60 update' in ctl.status['text']
    assert ctl.parts['setup'].view()['utah']['colours']['problem'] == ''
    assert 'state' not in (ctl.prefs['setup'].get('utah_colours') or {})
