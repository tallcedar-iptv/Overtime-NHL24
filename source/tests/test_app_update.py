"""The app's own update button (app/update_ctl.py): reads the repository's main branch, compares versions, downloads
only the app exe to a temporary folder, checks it, and leaves a helper script that replaces the exe and restarts.
No test reaches GitHub; the helper script is never run."""
import json
import os
import time

import pytest

from overtime_roster.app import ghrelease as gh, update_ctl as U
from overtime_roster.window import main as app_main

NEW_EXE = b'MZ' + b'\x90' * 4096 + b'new version'


def settle(ctl):
    end, calm = time.monotonic() + 10, 0
    while calm < 4 and time.monotonic() < end:
        time.sleep(.005)
        calm = 0 if ctl.busy else calm + 1
    assert not ctl.busy


def repo(version='9.9.9', exe=NEW_EXE, sha=None, size=None):
    """What update_ctl._read answers for the repository's main branch."""
    files = {
        U.RAW.format(repo=U.REPO) + 'source/overtime_roster/__init__.py':
            f"\"\"\"doc\"\"\"\nAPP_NAME = 'Overtime NHL 24'\nVERSION = '{version}'\n".encode(),
        U.API.format(repo=U.REPO) + f'{U.EXE_NAME}?ref=main':
            json.dumps({'name': U.EXE_NAME, 'sha': sha or U.blob_sha(exe), 'size': len(exe) if size is None else size}).encode(),
        U.RAW.format(repo=U.REPO) + U.EXE_NAME: exe,
    }
    seen = []

    def read(url, limit, progress=None):
        seen.append(url)
        if url not in files:
            raise AssertionError(url)
        data = files[url]
        if len(data) > limit:
            raise gh.ReleaseError('too big')
        if progress:
            progress(len(data), len(data))
        return data, len(data)
    read.seen, read.files = seen, files
    return read


@pytest.fixture
def app(monkeypatch):
    _host, ctl, api = app_main.build(reopen=False)
    return ctl, api


def test_the_about_window_can_check_for_a_newer_version(app, monkeypatch):
    ctl, api = app
    u = ctl.parts['appupdate']
    assert u.view()['text'].startswith('Check whether a newer version')
    fake = repo('0.1.99')
    monkeypatch.setattr(U, '_read', fake)
    api.appupdate_check()
    settle(ctl)
    v = ctl.host.sources['appupdate']()
    assert v['latest'] == '0.1.99' and v['newer'] and v['checked'] and v['text'].startswith('Version 0.1.99 is out. You have 0.1.1.')
    assert v['can_install'] is False              # a run from source cannot replace itself
    assert 'run from source' in v['text'] and 'git pull' in v['text']
    # not newer: the same or an older one
    monkeypatch.setattr(U, '_read', repo('0.0.1'))
    api.appupdate_check()
    settle(ctl)
    v = ctl.host.sources['appupdate']()
    assert not v['newer'] and v['can_install'] is False and 'newest version' in v['text']
    assert u.install()['error'] and 'Check' not in ''


def test_install_from_source_is_refused_in_words(app, monkeypatch):
    ctl, api = app
    monkeypatch.setattr(U, '_read', repo('9.9.9'))
    api.appupdate_check()
    settle(ctl)
    reply = api.appupdate_install()
    assert 'run from source' in reply['error'] and 'git pull' in reply['error']


def test_a_failed_check_says_why(app, monkeypatch):
    ctl, api = app

    def read(url, limit, progress=None):
        raise gh.ReleaseError('GitHub did not answer. Check the internet connection, then try again.')
    monkeypatch.setattr(U, '_read', read)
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


def test_a_newer_version_downloads_checks_and_writes_the_new_exe_beside_it(app, monkeypatch, tmp_path):
    ctl, api, exe, folder, events = frozen_app(app, monkeypatch, tmp_path)
    monkeypatch.setattr(U, '_read', repo('0.2.0'))
    api.appupdate_check()
    settle(ctl)
    v = ctl.host.sources['appupdate']()
    assert v['newer'] and v['can_install'] and v['latest'] == '0.2.0'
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
    # the exe was asked for once, from the repository's main branch
    assert ctl.parts['appupdate'].info['version'] == '0.2.0'


def test_a_tampered_or_incomplete_download_is_refused_and_leaves_nothing(app, monkeypatch, tmp_path):
    ctl, api, exe, folder, events = frozen_app(app, monkeypatch, tmp_path)
    good = repo('0.2.0', exe=NEW_EXE)
    bad_bytes = b'MZ tampered!'
    # GitHub describes NEW_EXE; the raw file delivers something else
    good.files[U.RAW.format(repo=U.REPO) + U.EXE_NAME] = bad_bytes
    monkeypatch.setattr(U, '_read', good)
    api.appupdate_check()
    settle(ctl)
    api.appupdate_install()
    settle(ctl)
    assert ctl.status['tone'] == 'bad' and 'checksum' in ctl.status['text']
    assert events['closed'] == 0 and events['scripts'] == []
    assert not exe.with_name(exe.name + '.ot24-new').exists()
    # not a program at all
    other = b'PK' + b'\x00' * 50
    fake = repo('0.2.0', exe=other)
    fake.files[U.RAW.format(repo=U.REPO) + U.EXE_NAME] = b'\x00' + other[1:]
    monkeypatch.setattr(U, '_read', fake)
    api.appupdate_install()
    settle(ctl)
    assert ctl.status['tone'] == 'bad' and events['closed'] == 0
    assert not exe.with_name(exe.name + '.ot24-new').exists()


def test_install_before_a_check_is_refused(app, monkeypatch, tmp_path):
    ctl, api, exe, folder, events = frozen_app(app, monkeypatch, tmp_path)
    reply = api.appupdate_install()
    assert 'Press Check' in reply['error'] and events['closed'] == 0


def test_the_sha_is_the_git_blob_hash_of_the_bytes():
    assert U.blob_sha(b'hello\n') == 'ce013625030ba8dba906f756967f9e9ca394464a'
