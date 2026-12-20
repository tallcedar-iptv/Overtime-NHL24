"""Setup's download of a build from GitHub: the app as a launcher. GitHub is FakeGitHub: no test reaches the
internet, and every folder is made up."""
import pathlib
import threading
import time

import pytest

from overtime_roster.app import builds as B, ghrelease as gh, procs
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
    made = home / 'NHL24-PC-v1.0.2'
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
