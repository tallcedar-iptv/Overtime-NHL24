"""Setup's download of a build from GitHub: the app as a launcher. GitHub is FakeGitHub: no test reaches the
internet, and every folder is made up."""
import hashlib
import pathlib
import shutil
import threading
import time

import pytest

from nhl24_core import slots
from overtime_roster.app import builds as B, ghrelease as gh, procs, setup_ctl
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


@pytest.fixture
def fresh(tmp_path, monkeypatch, web):
    """An app folder with one build in it (HajDEO, whose game is the one game folder) and none of hilals."""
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
    hilals, vram = ctl.builds.get('hilals'), ctl.builds.get(B.VRAM)
    tex = pathlib.Path(vram.user_dir) / 'texture_override'
    shutil.rmtree(tex, ignore_errors=True)
    tex.mkdir(parents=True, exist_ok=True)
    (tex / 'a.dds').write_bytes(b'dds a')
    (tex / 'b.dds').write_bytes(b'dds b')
    asked = len(web.asked)
    view = ctl.parts['setup'].view()['utah']
    assert view['have'] and set(view['builds']) == {hilals.name, vram.name}
    api.setup_utah()
    settle(ctl)
    assert ctl.status['tone'] == 'good', ctl.status
    assert len(web.asked) == asked                       # local textures: no download
    for b in (hilals, vram):
        p = pathlib.Path(b.user_dir) / 'texture_override'
        assert sorted(x.name for x in p.glob('*.dds')) == ['a.dds', 'b.dds']
        assert (p / 'a.dds').read_bytes() == b'dds a'
    # textures only: no roster slots are created or touched
    assert not pathlib.Path(hilals.save_dir).exists() or not list(pathlib.Path(hilals.save_dir).glob('RosterCustom*'))
    v = ctl.parts['setup'].view()['utah']
    assert v['installed'] and v['textures'] == 2 and v['where'] == [hilals.name, vram.name]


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


def test_the_utah_update_downloads_the_pack_when_no_textures_are_here(fresh, web):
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
    assert v['installed'] and v['tag'] == '1.0.2' and v['textures'] == 2
    hilals = ctl.builds.get('hilals')
    assert not pathlib.Path(hilals.save_dir).exists() or not list(pathlib.Path(hilals.save_dir).glob('RosterCustom*'))


def test_the_utah_update_needs_a_hilals_or_tallcedar_build(fresh):
    home, hajdeo, ctl, api = fresh
    assert ctl.parts['setup'].view()['utah']['have'] is False
    reply = api.setup_utah()
    assert 'No hilals or Tallcedar-native build' in reply['error'] and not ctl.busy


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
