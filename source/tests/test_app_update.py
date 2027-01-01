"""The app's own update button (app/update_ctl.py): reads only published GitHub Releases, compares versions, downloads
only the app exe, checks size and sha256, and leaves a helper script that replaces the exe and restarts.
No test reaches GitHub; the helper script is never run."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import pathlib
import time

import pytest

from overtime_roster.app import ghrelease as gh, update_ctl as U
from overtime_roster.window import main as app_main

NEW_EXE = b'MZ' + b'\x90' * 4096 + b'new version'
URL = 'https://github.com/tallcedar-iptv/Overtime-NHL24/releases/download/v9.9.9/OvertimeNHL24.exe'


from jobwait import settle  # noqa: E402,F401  (waits for the job threads, not only for busy)


def release(version='9.9.9', exe=NEW_EXE, name='OvertimeNHL24.exe', sha=None, size=None):
    return {'tag': 'v' + version, 'version': version, 'date': '2026-12-20T00:00:00Z', 'notes': '',
            'assets': [{'name': name, 'size': len(exe) if size is None else size,
                        'sha256': hashlib.sha256(exe).hexdigest() if sha is None else sha, 'url': URL}]}


def publish(monkeypatch, *releases, exe=NEW_EXE):
    """GitHub's releases list, newest first, and a _read that serves `exe` at URL."""
    monkeypatch.setattr(U, '_published', lambda: list(releases))
    files = {URL: exe}

    def read(url, limit, progress=None):
        if url not in files:
            raise AssertionError(url)
        data = files[url]
        if len(data) > limit:
            raise gh.ReleaseError('too big')
        if progress:
            progress(len(data), len(data))
        return data, len(data)
    monkeypatch.setattr(U, '_read', read)


@pytest.fixture
def app(monkeypatch):
    _host, ctl, api = app_main.build(reopen=False)
    return ctl, api


def test_the_about_window_can_check_for_a_newer_release(app, monkeypatch):
    ctl, api = app
    u = ctl.parts['appupdate']
    assert u.view()['text'].startswith('Check whether a newer version')
    publish(monkeypatch, release('9.9.9'))
    api.appupdate_check()
    settle(ctl)
    v = ctl.host.sources['appupdate']()
    assert v['latest'] == '9.9.9' and v['newer'] and v['checked']
    assert v['text'].startswith(f'Version 9.9.9 is out. You have {U.VERSION}.')
    assert v['can_install'] is False              # a run from source cannot replace itself
    assert 'run from source' in v['text'] and 'git pull' in v['text']
    # not newer: the same or an older release
    publish(monkeypatch, release('0.0.1'))
    api.appupdate_check()
    settle(ctl)
    v = ctl.host.sources['appupdate']()
    assert not v['newer'] and v['can_install'] is False and 'newest version' in v['text']


def test_only_published_releases_with_the_exe_count(app, monkeypatch):
    ctl, api = app
    publish(monkeypatch)                          # no release at all
    api.appupdate_check()
    settle(ctl)
    assert 'no published release yet' in ctl.host.sources['appupdate']()['text']
    publish(monkeypatch, release('9.9.9', name='something-else.zip'))
    api.appupdate_check()
    settle(ctl)
    v = ctl.host.sources['appupdate']()
    assert 'no OvertimeNHL24.exe attached' in v['text'] and not v['newer']
    # a release without a checksum is seen as newer, but never installed
    publish(monkeypatch, release('9.9.9', sha=''))
    api.appupdate_check()
    settle(ctl)
    assert ctl.host.sources['appupdate']()['newer']
    reply = api.appupdate_install()
    assert 'no checksum' in reply['error']


def test_install_from_source_is_refused_in_words(app, monkeypatch):
    ctl, api = app
    publish(monkeypatch, release('9.9.9'))
    api.appupdate_check()
    settle(ctl)
    reply = api.appupdate_install()
    assert 'run from source' in reply['error'] and 'git pull' in reply['error']


def test_a_failed_check_says_why(app, monkeypatch):
    ctl, api = app

    def broken():
        raise gh.ReleaseError('GitHub did not answer. Check the internet connection, then try again.')
    monkeypatch.setattr(U, '_published', broken)
    api.appupdate_check()
    settle(ctl)
    v = ctl.host.sources['appupdate']()
    assert v['latest'] == '' and 'GitHub did not answer' in v['text'] and not v['newer']


def frozen_app(app, monkeypatch, tmp_path):
    """The app as the built exe: sys.frozen, its exe in a temp folder, and helpers that record instead of acting."""
    ctl, api = app
    folder = tmp_path / 'app folder'
    folder.mkdir()
    exe = folder / U.EXE_NAME
    exe.write_bytes(b'MZ old version')
    (folder / 'other.txt').write_text('keep me')
    monkeypatch.setattr(U.sys, 'frozen', True, raising=False)
    monkeypatch.setattr(U.sys, 'executable', str(exe))
    monkeypatch.setattr(U, 'CLOSE_DELAY', 0)
    events = {'closed': 0, 'scripts': []}
    ctl.close_app = lambda: events.__setitem__('closed', events['closed'] + 1)
    monkeypatch.setattr(U, '_launch_helper', lambda script: events['scripts'].append(script))
    return ctl, api, exe, folder, events


def test_a_newer_release_downloads_checks_and_writes_the_new_exe_beside_it(app, monkeypatch, tmp_path):
    ctl, api, exe, folder, events = frozen_app(app, monkeypatch, tmp_path)
    publish(monkeypatch, release('9.9.9'))
    api.appupdate_check()
    settle(ctl)
    v = ctl.host.sources['appupdate']()
    assert v['newer'] and v['can_install'] and v['latest'] == '9.9.9'
    api.appupdate_install()
    settle(ctl)
    for _ in range(200):
        if events['closed']:
            break
        time.sleep(.01)
    assert events['closed'] == 1 and len(events['scripts']) == 1
    new = exe.with_name(exe.name + '.ot24-new')
    assert new.read_bytes() == NEW_EXE                     # written beside the running exe, not over it
    assert exe.read_bytes() == b'MZ old version'           # the running file is only touched by the helper, after exit
    assert (folder / 'other.txt').read_text() == 'keep me'
    script = events['scripts'][0]
    assert os.path.isfile(script)
    text = open(script, encoding='utf-8-sig').read()
    assert str(exe) in text and str(new) in text and 'Start-Process' in text
    assert 'The app closes and starts the new version' in ctl.status['text']
    assert ctl.status['text'].endswith('If it does not open, start OvertimeNHL24.exe again.')


def test_another_running_copy_is_named_before_anything_is_downloaded(app, monkeypatch, tmp_path):
    ctl, api, exe, folder, events = frozen_app(app, monkeypatch, tmp_path)
    publish(monkeypatch, release('9.9.9'))
    api.appupdate_check()
    settle(ctl)
    where = {os.getpid(): str(exe), os.getppid(): str(exe), 990001: str(tmp_path / 'elsewhere' / exe.name)}
    monkeypatch.setattr(U, 'program_path', lambda pid: where.get(pid, ''))
    monkeypatch.setattr(U.procs, 'processes', lambda: [(pid, exe.name) for pid in [*where, 990003]])
    assert U.other_copies() == []           # its own two, one in another folder, one Windows says nothing about
    where[990002] = str(exe).upper()
    assert U.other_copies() == [990002]
    api.appupdate_install()
    settle(ctl)
    assert 'Another Overtime' in ctl.status['text'] and 'Task Manager' in ctl.status['text']
    assert not events['closed'] and not events['scripts'] and not exe.with_name(exe.name + '.ot24-new').exists()


def test_the_exe_ends_even_when_an_exit_handler_hangs(tmp_path):
    """pythonnet's exit handler hung: the window was closed, the process stayed and kept the exe locked."""
    code = ('import atexit, time\nfrom overtime_roster.window import main\natexit.register(time.sleep, 60)\n'
            'print("said", end="")\nmain.leave(3)')
    r = subprocess.run([sys.executable, '-c', code], cwd=Path(U.__file__).parents[2], capture_output=True, text=True, timeout=30)
    assert (r.returncode, r.stdout) == (3, 'said')
    launcher = (Path(U.__file__).parents[2] / 'packaging' / 'launcher.py').read_text(encoding='utf-8')
    assert 'window.leave(window.entry())' in launcher and 'sys.exit' not in launcher


def test_launch_helper_actually_runs_the_script(tmp_path):
    """The helper must really execute (DETACHED_PROCESS made PowerShell exit silently and left .ot24-new behind)."""
    if os.name != 'nt':
        pytest.skip('Windows PowerShell helper')
    marker = tmp_path / 'ran.txt'
    script = tmp_path / 'helper.ps1'
    script.write_text("Set-Content -LiteralPath '" + str(marker) + "' -Value 'ok' -Encoding UTF8\n",
                      encoding='utf-8-sig', newline='\r\n')
    U._launch_helper(str(script))
    deadline = time.time() + 15
    text = ''
    while time.time() < deadline:
        if marker.exists():
            try:
                text = marker.read_text(encoding='utf-8-sig').strip()
                break
            except PermissionError:
                pass                    # PowerShell still holds the new file for a moment
        time.sleep(.05)
    assert marker.exists(), 'the update helper did not run'
    assert text == 'ok'
    assert "Move-Item -LiteralPath $staged -Destination $target -Force" in U.SCRIPT
    assert 'DETACHED_PROCESS' not in U._launch_helper.__doc__.split('Do not use DETACHED_PROCESS')[0]


def test_helper_script_swaps_the_existing_exe_and_cleans_up(tmp_path):
    if os.name != 'nt':
        pytest.skip('Windows PowerShell helper')
    target = tmp_path / 'OvertimeNHL24.exe'
    new = tmp_path / 'OvertimeNHL24.exe.ot24-new'
    log = tmp_path / 'update.log'
    target.write_bytes(b'MZold')
    new.write_bytes(b'MZnew')
    script = tmp_path / 'finish-update.ps1'
    text = (U.SCRIPT.replace('@TARGET@', U._ps(str(target))).replace('@NEW@', U._ps(str(new)))
            .replace('@LOG@', U._ps(str(log))).replace('@MARKER@', U._ps(str(tmp_path / 'restarted.txt'))))
    # Do not start the fake exe in this test; keep the real swap logic.
    text = '\n'.join(ln for ln in text.splitlines() if 'Start-Process -FilePath $target' not in ln)
    script.write_text(text + '\n', encoding='utf-8-sig', newline='\r\n')
    U._launch_helper(str(script))
    deadline = time.time() + 15
    while time.time() < deadline and (new.exists() or target.read_bytes() != b'MZnew'):
        time.sleep(.05)
    assert target.read_bytes() == b'MZnew'
    assert not new.exists() and not log.exists()
    assert not (tmp_path / 'OvertimeNHL24.exe.ot24-replace').exists()


def test_helper_clears_pyinstaller_environment_before_starting_new_app(tmp_path, monkeypatch):
    """The helper runs inside the old PyInstaller app's environment. Its _PYI_APPLICATION_HOME_DIR points at the
    old _MEI folder; the new app must not inherit it or it fails to load python312.dll and never opens."""
    if os.name != 'nt':
        pytest.skip('Windows PowerShell helper')
    target = tmp_path / 'OvertimeNHL24.cmd'
    new = tmp_path / 'OvertimeNHL24.cmd.ot24-new'
    log = tmp_path / 'update.log'
    out = tmp_path / 'child-env.txt'
    target.write_text('@echo off\r\n', encoding='ascii')
    new.write_text('@echo off\r\necho [%_PYI_APPLICATION_HOME_DIR%] [%_PYI_ARCHIVE_FILE%] > "' + str(out) + '"\r\n',
                   encoding='ascii')
    monkeypatch.setenv('_PYI_APPLICATION_HOME_DIR', r'C:\Users\x\AppData\Local\Temp\_MEI000055302')
    monkeypatch.setenv('_PYI_ARCHIVE_FILE', r'C:\old\archive.pyz')
    script = U.write_helper(str(tmp_path), str(target), str(new), str(log), str(tmp_path / 'restarted.txt'))
    U._launch_helper(script)
    deadline = time.time() + 15
    while time.time() < deadline and not out.exists():
        time.sleep(.05)
    assert out.exists(), 'the restarted program did not run'
    text = out.read_text(encoding='ascii', errors='replace').strip()
    assert text == '[] []'


def test_a_tampered_or_incomplete_download_is_refused_and_leaves_nothing(app, monkeypatch, tmp_path):
    ctl, api, exe, folder, events = frozen_app(app, monkeypatch, tmp_path)
    # the release describes NEW_EXE (size and sha256), but the download delivers other bytes
    publish(monkeypatch, release('9.9.9'), exe=b'MZ tampered!')
    api.appupdate_check()
    settle(ctl)
    api.appupdate_install()
    settle(ctl)
    assert ctl.status['tone'] == 'bad' and 'checksum' in ctl.status['text']
    assert events['closed'] == 0 and events['scripts'] == []
    assert not exe.with_name(exe.name + '.ot24-new').exists()
    # a matching file that is not a program
    other = b'PK' + b'\x00' * 50
    publish(monkeypatch, release('9.9.9', exe=other), exe=other)
    api.appupdate_check()
    settle(ctl)
    api.appupdate_install()
    settle(ctl)
    assert ctl.status['tone'] == 'bad' and 'not a program' in ctl.status['text'] and events['closed'] == 0
    assert not exe.with_name(exe.name + '.ot24-new').exists()


def test_install_before_a_check_is_refused(app, monkeypatch, tmp_path):
    ctl, api, exe, folder, events = frozen_app(app, monkeypatch, tmp_path)
    reply = api.appupdate_install()
    assert 'Press Check' in reply['error'] and events['closed'] == 0


def test_drafts_and_pre_releases_are_not_offered(app, monkeypatch):
    """ghrelease.releases leaves them out; the updater only ever looks at finished releases."""
    ctl, api = app
    raw = [
        {'tag_name': 'v9.9.9', 'draft': True, 'prerelease': False, 'published_at': '2026-12-20T00:00:00Z',
         'assets': [{'name': 'OvertimeNHL24.exe', 'size': len(NEW_EXE), 'state': 'uploaded',
                     'browser_download_url': URL, 'digest': 'sha256:' + hashlib.sha256(NEW_EXE).hexdigest()}]},
        {'tag_name': 'v9.9.8', 'draft': False, 'prerelease': True, 'published_at': '2026-12-20T00:00:00Z',
         'assets': [{'name': 'OvertimeNHL24.exe', 'size': len(NEW_EXE), 'state': 'uploaded',
                     'browser_download_url': URL, 'digest': 'sha256:' + hashlib.sha256(NEW_EXE).hexdigest()}]},
    ]
    import json

    def ask(path, missing_ok=False):
        if path.endswith('/releases?per_page=100'):
            return raw
        if missing_ok:
            return None
        raise AssertionError(path)
    monkeypatch.setattr(gh, '_ask', ask)
    assert U._published() == []
    with pytest.raises(gh.ReleaseError, match='no published release'):
        U.latest()


def test_helper_text_sets_reset_and_clears_the_pyinstaller_variables():
    text = U.SCRIPT
    assert "$env:PYINSTALLER_RESET_ENVIRONMENT = '1'" in text
    for name in ('_PYI_APPLICATION_HOME_DIR', '_PYI_ARCHIVE_FILE', '_PYI_PARENT_PROCESS_LEVEL', '_PYI_SPLASH_IPC',
                 '_MEIPASS', '_MEIPASS2'):
        assert f"'{name}'" in text
    clears = text.split('foreach ($name in @(')[1].split(')) {')[0]
    assert 'PYINSTALLER_RESET_ENVIRONMENT' not in clears        # set, never removed
    assert '_MEI[0-9A-Fa-f]+' in text and '$marker' in text


def test_launch_helper_hands_powershell_an_environment_without_pyinstaller_variables(monkeypatch):
    seen = {}
    monkeypatch.setattr(U.subprocess, 'Popen', lambda cmd, **kw: seen.update(cmd=cmd, **kw))
    for name in ('_PYI_APPLICATION_HOME_DIR', '_PYI_ARCHIVE_FILE', '_PYI_PARENT_PROCESS_LEVEL', '_PYI_SPLASH_IPC',
                 '_MEIPASS', '_MEIPASS2'):
        monkeypatch.setenv(name, 'x')
    U._launch_helper('finish-update.ps1')
    env = seen['env']
    assert not [k for k in env if k.startswith(('_PYI_', '_MEI'))]
    assert env['PYINSTALLER_RESET_ENVIRONMENT'] == '1'


def test_the_restart_marker_is_reported_once_and_deleted(app, monkeypatch, tmp_path):
    ctl, api = app
    marker = tmp_path / 'restarted.txt'
    monkeypatch.setattr(U, 'marker_path', lambda: str(marker))
    u = ctl.parts['appupdate']
    u.started()                                   # no marker: nothing to say
    assert not u.restarted
    marker.write_text('C:/x/OvertimeNHL24.exe', encoding='utf-8')
    u.started()
    assert u.restarted and not marker.exists()
    assert ctl.status['text'] == f'Updated. You have version {U.VERSION}.'
    assert u.view()['text'].startswith('The app was updated and restarted')
    ctl.say('something else', 'info')
    u2 = U.UpdateCtl(ctl)
    u2.started()                                  # a second start finds nothing
    assert not u2.restarted and ctl.status['text'] == 'something else'


def test_the_helper_script_leaves_the_marker_after_starting_the_new_exe(tmp_path):
    if os.name != 'nt':
        pytest.skip('Windows PowerShell helper')
    target, new = tmp_path / 'OvertimeNHL24.cmd', tmp_path / 'OvertimeNHL24.cmd.ot24-new'
    marker = tmp_path / 'restarted.txt'
    target.write_text('@echo off\r\n', encoding='ascii')
    new.write_text('@echo off\r\n', encoding='ascii')
    script = U.write_helper(str(tmp_path), str(target), str(new), str(tmp_path / 'update.log'), str(marker))
    U._launch_helper(script)
    deadline = time.time() + 15
    while time.time() < deadline and not marker.exists():
        time.sleep(.05)
    assert marker.exists()


def test_the_helper_writes_update_log_and_no_marker_when_the_new_exe_does_not_start(tmp_path):
    if os.name != 'nt':
        pytest.skip('Windows PowerShell helper')
    target, new = tmp_path / 'OvertimeNHL24.exe', tmp_path / 'OvertimeNHL24.exe.ot24-new'
    marker, log = tmp_path / 'restarted.txt', tmp_path / 'update.log'
    target.write_bytes(b'MZold')
    new.write_bytes(b'this is not a program')           # replaced fine, but Windows cannot start it
    script = U.write_helper(str(tmp_path), str(target), str(new), str(log), str(marker))
    U._launch_helper(script)
    deadline = time.time() + 20
    while time.time() < deadline and (not log.exists() or os.path.exists(script)):
        time.sleep(.05)
    assert target.read_bytes() == b'this is not a program' and not new.exists()
    assert log.read_text(encoding='utf-8-sig').startswith('The new version is in place but did not start:')
    assert not marker.exists()


def test_a_helper_failure_is_told_once_at_the_next_start_and_deleted(app, monkeypatch, tmp_path):
    ctl, _api = app
    log = pathlib.Path(U.paths.app_dir(U.paths.CACHE, 'app-update', 'update.log'))
    log.write_text('Could not replace C:\\x\\OvertimeNHL24.exe. Is its folder writable?', encoding='utf-8')
    u = ctl.parts['appupdate']
    u.started()
    text = ctl.status['text']
    assert text.startswith('The last update did not finish: Could not replace') and 'press Update again' in text
    assert ctl.status['tone'] == 'bad' and not log.exists() and not u.restarted
    ctl.say('something else', 'info')
    U.UpdateCtl(ctl).started()
    assert ctl.status['text'] == 'something else'
    log.write_text('', encoding='utf-8')                  # an empty log says nothing and is deleted
    u.started()
    assert ctl.status['text'] == 'something else' and not log.exists()


def test_an_old_leftover_new_exe_is_removed_with_a_plain_note(app, monkeypatch, tmp_path):
    ctl, _api = app
    exe = tmp_path / 'OvertimeNHL24.exe'
    exe.write_bytes(b'MZ')
    left = tmp_path / 'OvertimeNHL24.exe.ot24-new'
    left.write_bytes(b'MZ')
    monkeypatch.setattr(U.sys, 'executable', str(exe))
    monkeypatch.setattr(U.sys, 'frozen', True, raising=False)
    u = ctl.parts['appupdate']
    u.started()
    assert left.exists() and ctl.status['text'] != 'A file left by an earlier update (OvertimeNHL24.exe.ot24-new) was removed.'
    old = time.time() - 3600
    os.utime(left, (old, old))
    u.started()
    assert not left.exists() and 'earlier update' in ctl.status['text'] and exe.exists()
