"""The Patch tab's Game builds card: which release is the newest, the checked download, the swap and Roll back. GitHub is a
stand-in (FakeGitHub): no test reaches the internet, and every install is made up."""
import errno
import hashlib
import io
import json
import os
import pathlib
import time
import urllib.error
import zipfile

import pytest

from overtime_roster.app import ghrelease as gh, net, patch_ctl, paths, procs
from overtime_roster.window import main as app_main

OLD = {'nhl24.exe': b'MZ old game', 'launcher.exe': b'MZ old launcher', 'btn.png': b'same picture', 'README.txt': b'old'}
NEW = {'nhl24.exe': b'MZ new game', 'launcher.exe': b'MZ new launcher', 'btn.png': b'same picture', 'README.txt': b'new',
       'extra.dll': b'MZ a new dll'}
PLAYERS = {'user/config.json': b'{"mine": 1}', 'user/input_config/default.ini': b'mine', 'user/texture_override/a.dds': b'mine',
           'user/cache/shader.bin': b'mine', 'user/home/1000/savedata/CUSA37933/RosterCustom0/DATA': b'a save',
           'user/patches/nhl24.xml': b'<patch/>\r\n', 'game/eboot.bin': b'game', 'texture_override/b.dds': b'mine',
           'dxgi.dll': b"the player's own ReShade"}


def make_zip(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return out.getvalue()


class FakeGitHub:
    """net.urlopen's stand-in: the API's pages and the files of a few releases."""

    def __init__(self, monkeypatch):
        self.releases = {repo: [] for repo in (*gh.REPOS.values(), gh.TOOL)}
        self.latest, self.files, self.asked, self.error, self.headers = {}, {}, [], None, []
        self.on_read = None
        monkeypatch.setattr(net, 'urlopen', self.urlopen)

    def add(self, repo, tag, files, digest=True, listed=True, **more):
        assets = []
        for name, data in files.items():
            url = f'https://github.com/{repo}/releases/download/{tag}/{name}'
            self.files[url] = data
            assets.append({'name': name, 'size': len(data), 'state': 'uploaded', 'browser_download_url': url,
                           'digest': 'sha256:' + hashlib.sha256(data).hexdigest() if digest else None})
        raw = {'tag_name': tag, 'draft': False, 'prerelease': False, 'published_at': '2026-12-01T10:00:00Z',
               'body': '## New\n- **Fast** [link](https://x.y)', 'assets': assets, **more}
        if listed:
            self.releases[repo].append(raw)
        else:
            self.latest[repo] = raw
        return raw

    def urlopen(self, req, timeout):
        url = req.full_url
        self.asked.append(url)
        self.headers.append(dict(req.header_items()))
        if self.error:
            raise self.error
        if url in self.files:
            data = self.files[url]
        else:
            repo, _, what = url.removeprefix(gh.API).partition('/releases')
            if what == '/latest':
                if repo not in self.latest and not self.releases[repo]:
                    raise urllib.error.HTTPError(url, 404, 'Not Found', {}, None)
                data = json.dumps(self.latest.get(repo) or self.releases[repo][0]).encode()
            else:
                data = json.dumps(self.releases[repo]).encode()
        return Answer(data, self.on_read)


class Answer(io.BytesIO):
    def __init__(self, data, on_read):
        super().__init__(data)
        self.on_read = on_read

    def read(self, n=-1):
        if self.on_read:
            self.on_read(self)
        return super().read(n)


from jobwait import settle  # noqa: E402,F401  (waits for the job threads, not only for busy)


def write(root, files):
    for name, data in files.items():
        p = pathlib.Path(root, *name.split('/'))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)


def tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in pathlib.Path(root).rglob('*') if p.is_file()}


@pytest.fixture
def web(monkeypatch):
    return FakeGitHub(monkeypatch)


@pytest.fixture
def app(two_builds, web, monkeypatch):
    """(root of the HajDEO 0.9.5 install, controller, api); 0.9.6 is on GitHub."""
    monkeypatch.setattr(procs, 'processes', lambda: [(4, 'System')])
    root = two_builds[1]
    write(root, {**OLD, **PLAYERS})
    web.add(gh.REPOS['hajdeo'], 'v0.9.6', {'NHL24-PC-v0.9.6.zip': make_zip({**NEW, 'user/config.json': b'theirs',
            'user/input_config/default.ini': b'theirs', 'user/patches/nhl24.xml': b'<patch/>\n'})})
    web.add(gh.REPOS['hilals'], 'v1.0.2', {'NHL24-PC-v1.0.2-ready-to-run.zip': make_zip(NEW)})
    _host, ctl, api = app_main.build(reopen=False)
    return root, ctl, api


def view(ctl, name='patch'):
    return ctl.host.sources[name]()


def row(ctl, ident='hajdeo'):
    return next(b for b in view(ctl)['builds'] if b['id'] == ident)


def checked(ctl, api):
    api.patch_check()
    settle(ctl)


def answer(ctl, api, what):
    q = view(ctl, 'question')
    assert what in [b['answer'] for b in q['buttons']]
    api.answer(q['id'], what)
    settle(ctl)


def nothing_left(root):
    assert not [p for p in pathlib.Path(root).rglob('*.ot24-*')]
    top = pathlib.Path(paths.app_dir(paths.CACHE, 'builds'))
    assert list(top.iterdir()) == []


# --- which is the newest
def test_versions_are_compared_as_numbers_and_letters():
    tags = ['v0.9.10', 'v0.9.4', 'v0.9.3c', 'v0.9.3b', 'v0.9.3', 'v0.9.2']
    assert sorted(reversed(tags), key=gh.version_key, reverse=True) == tags
    assert gh.version_key('1.0.2.0') == gh.version_key('v1.0.2') and gh.version_key('nightly') is None


def test_the_newest_is_found_by_number_also_when_the_list_leaves_it_out(web):
    repo = gh.REPOS['hajdeo']
    zipped = {'NHL24-PC-v0.zip': b'x'}
    for tag in ('v0.9.4', 'v0.9.1', 'v0.9.3c'):
        web.add(repo, tag, zipped)
    web.add(repo, 'v0.9.9', zipped, prerelease=True)
    web.add(repo, 'v1.5.0', zipped, draft=True)
    web.add(repo, 'v1.4.0-rc1', zipped)
    web.add(repo, 'v0.9.5', {'NHL24-PC-Linux-v0.9.5.tar.gz': b'l', 'NHL24-PC-v0.9.5-x86_64.AppImage': b'a',
                             'NHL24-PC-v0.9.5.zip': b'w'}, listed=False)
    found = gh.releases(repo)
    assert [r['tag'] for r in found] == ['v0.9.5', 'v0.9.4', 'v0.9.3c', 'v0.9.1']
    assert [a['name'] for a in gh.files_for(found[0])] == ['NHL24-PC-v0.9.5.zip']
    assert all(h['User-agent'] == 'overtime-nhl24' for h in web.headers)


def test_the_ready_to_run_zip_is_taken_before_the_single_files(web):
    repo = gh.REPOS['hilals']
    web.add(repo, 'v1.0.2', {'launcher.exe': b'l', 'NHL24-PC-v1.0.2-ready-to-run.zip': b'z',
                             'NHL24-Utah-Roster-2026-10-30.zip': b'r', 'nhl24.exe': b'g'})
    web.add(repo, 'v1.0.1', {'launcher.exe': b'l', 'NHL24-Utah-Roster-2026-10-30.zip': b'r', 'nhl24.exe': b'g'})
    web.add(repo, 'v1.0.0', {'NHL24-Utah-Roster-2026-10-30.zip': b'r'})
    names = [[a['name'] for a in gh.files_for(r)] for r in gh.releases(repo)]
    assert names == [['NHL24-PC-v1.0.2-ready-to-run.zip'], ['nhl24.exe', 'launcher.exe'], []]


def test_a_file_from_another_place_is_not_taken(web):
    raw = web.add(gh.REPOS['hajdeo'], 'v2.0', {'NHL24-PC-v2.0.zip': b'x'})
    raw['assets'][0]['browser_download_url'] = 'https://github.com/somebody/else/releases/download/v2.0/NHL24-PC-v2.0.zip'
    assert gh.releases(gh.REPOS['hajdeo'])[0]['assets'] == []


def test_the_card_says_what_is_installed_and_newest_and_remembers_it(app, web):
    _root, ctl, api = app
    assert row(ctl)['state'] == 'Press Check to see what is the newest.' and web.asked == []
    checked(ctl, api)
    r = row(ctl)
    assert (r['installed'], r['newest'], r['can_update'], r['tone']) == ('0.9.5', '0.9.6', True, 'caution')
    assert row(ctl, 'hilals')['state'] == 'Up to date.' and not row(ctl, 'hilals')['can_update']
    api.patch_notes('hajdeo')
    notes = view(ctl, 'patch_notes')
    assert [n['version'] for n in notes['rows']] == ['0.9.6'] and notes['rows'][0]['text'] == 'New\n• Fast link'
    web.asked.clear()
    _host, again, _api = app_main.build(reopen=False)
    assert row(again)['newest'] == '0.9.6' and view(again)['checked'].startswith('today') and web.asked == []


def test_it_looks_by_itself_only_when_switched_on_and_once_a_day(app, web):
    _root, ctl, api = app
    api.tab('patch')
    settle(ctl)
    assert web.asked == []
    api.patch_auto(True)
    for _ in range(3):
        api.tab('setup')
        api.tab('patch')
        settle(ctl)
    assert len(web.asked) == 6      # three repositories, their list and their newest
    ctl.prefs['patch']['tried'] -= 25 * 3600
    api.tab('patch')
    settle(ctl)
    assert len(web.asked) == 12


def test_the_local_build_is_only_shown(app, web, tmp_path, monkeypatch):
    from fake_builds import make_build
    _root, _ctl, _api = app
    monkeypatch.setenv('OT24_VRAM_ROOT', str(make_build(tmp_path / 'vram-v0.9.5', 'hajdeo')))
    _host, ctl, api = app_main.build(reopen=False)
    checked(ctl, api)
    r = row(ctl, 'hajdeo-vram')
    assert r['local'] and not r['can_update'] and r['rollback'] is None and not r['notes']
    assert r['state'].startswith('Built on this PC: Tallcedar-native build (HajDEO 0.9.5') and '0.9.6 is out' in r['state']
    assert 'error' in api.patch_update('hajdeo-vram') and 'error' in api.patch_rollback('hajdeo-vram')



def test_the_local_build_says_a_newer_hajdeo_whatever_its_own_version(app, web, tmp_path, monkeypatch):
    """The Tallcedar-native nhl24.exe carries its own version (1.1.1 in emulator/dist), not HajDEO's: a newer HajDEO
    on GitHub is compared with the HajDEO it was built from."""
    from fake_builds import make_build
    _root, _ctl, _api = app
    vram = make_build(tmp_path / 'dist', 'hajdeo')
    monkeypatch.setenv('OT24_VRAM_ROOT', str(vram))
    real = patch_ctl.product_version
    monkeypatch.setattr(patch_ctl, 'product_version',
                        lambda path: '1.1.1' if os.path.dirname(os.path.abspath(path)) == str(vram) else real(path))
    _host, ctl, api = app_main.build(reopen=False)
    checked(ctl, api)
    r = row(ctl, 'hajdeo-vram')
    assert r['installed'] == '1.1.1'
    assert 'HajDEO 0.9.6 is out' in r['state'], r['state']


# --- update and roll back
def test_update_changes_program_files_only_and_roll_back_restores_them(app, web):
    root, ctl, api = app
    before = tree(root)
    user = os.stat(root / 'user').st_ino
    checked(ctl, api)
    api.patch_update('hajdeo')
    settle(ctl)
    assert ctl.status['tone'] == 'good' and 'shader cache' in ctl.status['text'], ctl.status
    after = tree(root)
    assert after == {**before, **NEW}                  # nothing of the player's, game\ or user\ is different
    assert os.stat(root / 'user').st_ino == user
    r = row(ctl)
    assert (r['installed'], r['can_update'], r['rollback']['version']) == ('0.9.6', False, '0.9.5')
    nothing_left(root)
    api.patch_rollback('hajdeo')
    assert tree(root) == after                          # only a question so far
    answer(ctl, api, 'go')
    assert tree(root) == before and row(ctl)['installed'] == '0.9.5' and row(ctl)['rollback'] is None
    assert os.stat(root / 'user').st_ino == user
    nothing_left(root)


def test_the_last_two_versions_stay_for_roll_back(app, web):
    root, ctl, api = app
    states = [tree(root)]
    for n in (6, 7, 8):
        if n > 6:
            web.add(gh.REPOS['hajdeo'], f'v0.9.{n}', {f'NHL24-PC-v0.9.{n}.zip': make_zip({'nhl24.exe': b'MZ %d' % n})})
        checked(ctl, api)
        api.patch_update('hajdeo')
        settle(ctl)
        states.append(tree(root))
        assert row(ctl)['installed'] == f'0.9.{n}'
    for n in (7, 6):
        api.patch_rollback('hajdeo')
        answer(ctl, api, 'go')
        assert row(ctl)['installed'] == f'0.9.{n}' and tree(root) == states[n - 5]
    assert row(ctl)['rollback'] is None and 'error' in api.patch_rollback('hajdeo')


@pytest.mark.parametrize('choice', ['all', 'program', 'cancel'])
def test_other_game_patches_are_asked_about(app, web, choice):
    root, ctl, api = app
    before = tree(root)
    web.add(gh.REPOS['hajdeo'], 'v0.9.7', {'NHL24-PC-v0.9.7.zip': make_zip({**NEW, 'user/patches/nhl24.xml': b'<other/>'})})
    checked(ctl, api)
    api.patch_update('hajdeo')
    settle(ctl)
    assert tree(root) == before and 'nhl24.xml' in ' '.join(view(ctl, 'question')['lines'])
    answer(ctl, api, choice)
    want = {'all': {**before, **NEW, 'user/patches/nhl24.xml': b'<other/>'}, 'program': {**before, **NEW}, 'cancel': before}
    assert tree(root) == want[choice]
    nothing_left(root)
    if choice == 'all':
        api.patch_rollback('hajdeo')
        answer(ctl, api, 'go')
        assert tree(root) == before


def test_single_program_files_are_enough(app, web):
    root, ctl, api = app
    before = tree(root)
    web.add(gh.REPOS['hajdeo'], 'v0.9.8', {'nhl24.exe': b'MZ 8', 'launcher.exe': b'MZ 8l'})
    checked(ctl, api)
    api.patch_update('hajdeo')
    settle(ctl)
    assert tree(root) == {**before, 'nhl24.exe': b'MZ 8', 'launcher.exe': b'MZ 8l'}


# --- everything that can go wrong
def fails(app, web, *words, go=None):
    """Update must end in red with these words and leave the install as it was."""
    root, ctl, api = app
    before = tree(root)
    (go or (lambda: api.patch_update('hajdeo')))()
    settle(ctl)
    assert ctl.status['tone'] in ('bad', 'caution'), ctl.status
    for w in words:
        assert w in ctl.status['text'], ctl.status
    assert tree(root) == before
    nothing_left(root)
    assert row(ctl)['installed'] == '0.9.5' and row(ctl)['rollback'] is None and not view(ctl)['run']


def serve(web, data, real=None):
    """The zip of 0.9.6 is `data`; GitHub describes `real` (the same when not given)."""
    raw = web.releases[gh.REPOS['hajdeo']][0]['assets'][0]
    web.files[raw['browser_download_url']] = data
    real = data if real is None else real
    raw.update(size=len(real), digest='sha256:' + hashlib.sha256(real).hexdigest())


@pytest.mark.parametrize('data, real, words', [
    (b'x' * 50, b'y' * 50, 'checksum'), (b'x' * 49, b'x' * 50, 'checksum'), (b'x' * 9000, b'x' * 50, 'checksum'),
    (b'not a zip', None, 'damaged'), (make_zip(NEW)[:-40], None, 'damaged'), (make_zip({'nhl24.exe': b'text'}), None, 'not a program'),
    (make_zip({'launcher.exe': b'MZ'}), None, 'ready-to-run')])
def test_a_bad_download_changes_nothing(app, web, data, real, words):
    serve(web, data, real)
    checked(*app[1:])
    fails(app, web, words)


def test_a_zip_with_a_flipped_byte_inside_is_damaged(app, web):
    data = bytearray(make_zip({**NEW, 'nhl24.exe': b'MZ' + os.urandom(4000)}))
    data[2000] ^= 0xFF
    serve(web, bytes(data))
    checked(*app[1:])
    fails(app, web, 'damaged')


@pytest.mark.parametrize('name', ['../evil.dll', '..\\evil.dll', '/evil.dll', 'C:/evil.dll', 'user/../../evil.dll', 'a.dll:evil',
                                  'NUL.dll', 'evil.dll.', 'sub//evil.dll', 'user/patches/..\\..\\..\\evil.xml', 'NHL24.EXE'])
def test_a_zip_with_an_unsafe_name_is_refused_whole(app, web, name, tmp_path):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        for n, data in NEW.items():
            z.writestr(n, data)
        info = zipfile.ZipInfo('placeholder')
        info.filename = name
        z.writestr(info, b'MZ evil')
    serve(web, out.getvalue())
    checked(*app[1:])
    fails(app, web, 'unsafe name')
    assert not [p for p in tmp_path.rglob('*evil*')]


def test_a_link_in_a_zip_is_refused(app, web):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        z.writestr('nhl24.exe', b'MZ')
        link = zipfile.ZipInfo('launcher.exe')
        link.external_attr = 0o120777 << 16
        z.writestr(link, 'C:/Windows')
    serve(web, out.getvalue())
    checked(*app[1:])
    fails(app, web, 'unsafe name')


def test_without_a_checksum_it_is_not_downloaded(app, web):
    web.releases[gh.REPOS['hajdeo']][0]['assets'][0]['digest'] = None
    checked(*app[1:])
    assert 'no checksum' in row(app[1])['state'] and not row(app[1])['can_update']
    web.asked.clear()
    fails(app, web, 'nothing newer')
    assert web.asked == []
    with pytest.raises(gh.ReleaseError, match='no checksum'):
        gh.download({'name': 'a.zip', 'size': 1, 'sha256': '', 'url': 'x'}, str(app[0]))


@pytest.mark.skipif(os.name != 'nt', reason='Windows locks files')
def test_a_file_locked_half_way_puts_everything_back(app, web, monkeypatch):
    """launcher.exe is in use (as a running program holds it): nhl24.exe is already swapped when that is found."""
    root, ctl, api = app
    checked(ctl, api)
    moved = []
    real = os.replace

    def replace(src, dst):
        moved.append(os.path.basename(dst))
        return real(src, dst)
    monkeypatch.setattr(patch_ctl.os, 'replace', replace)
    before = tree(root)
    with open(root / 'launcher.exe', 'rb'):
        api.patch_update('hajdeo')
        settle(ctl)
    assert 'nhl24.exe.ot24-old' in moved and moved.count('nhl24.exe') == 2      # in, and back
    assert 'launcher.exe is in use' in ctl.status['text'] and 'as it was' in ctl.status['text']
    assert tree(root) == before
    nothing_left(root)
    assert patch_ctl.entries('hajdeo') == []
    api.patch_update('hajdeo')      # and once it is free, it works
    settle(ctl)
    assert row(ctl)['installed'] == '0.9.6'


def test_when_putting_back_fails_too_it_says_so_and_can_be_finished(app, web, monkeypatch):
    root, ctl, api = app
    checked(ctl, api)
    before = tree(root)
    real = os.replace

    def replace(src, dst):
        if str(dst).endswith('launcher.exe.ot24-old') or str(src).endswith('nhl24.exe.ot24-old'):
            raise PermissionError(13, 'Access is denied', str(src), 5)
        return real(src, dst)
    monkeypatch.setattr(patch_ctl.os, 'replace', replace)
    api.patch_update('hajdeo')
    settle(ctl)
    assert 'could not all be put back' in ctl.status['text'] and row(ctl)['broken']
    monkeypatch.setattr(patch_ctl.os, 'replace', real)
    api.patch_repair('hajdeo')
    settle(ctl)
    assert tree(root) == before and not row(ctl)['broken']


def test_an_update_the_app_never_finished_is_put_back_at_the_next_start(app, web, monkeypatch):
    root, ctl, api = app
    before = tree(root)
    folder = pathlib.Path(paths.app_dir(paths.BACKUPS, 'builds', 'hajdeo'), '20261219-120000-000000')
    write(folder / 'files', {'nhl24.exe': OLD['nhl24.exe'], 'launcher.exe': OLD['launcher.exe']})

    def sha(b):
        return hashlib.sha256(b).hexdigest()
    entry = {'state': 'swapping', 'root': str(root), 'from': '0.9.5', 'to': '0.9.6', 'when': 1.0, 'files': {
        n: {'old': sha(OLD[n]) if n in OLD else None, 'new': sha(NEW[n])} for n in ('nhl24.exe', 'launcher.exe', 'extra.dll')}}
    (folder / 'entry.json').write_text(json.dumps(entry))
    (root / 'nhl24.exe').rename(root / 'nhl24.exe.ot24-old')            # stopped between the two renames
    write(root, {'nhl24.exe.ot24-new': NEW['nhl24.exe'], 'extra.dll': NEW['extra.dll'], 'launcher.exe': b'half'})
    _host, again, _api = app_main.build(reopen=False)
    assert tree(root) == before and row(again)['installed'] == '0.9.5' and not folder.exists()


@pytest.mark.parametrize('where', ['download', 'unpack', 'room', 'backup'])
def test_a_full_disk_changes_nothing(app, web, monkeypatch, where):
    checked(*app[1:])
    full = OSError(errno.ENOSPC, 'No space left on device')
    if where == 'room':
        monkeypatch.setattr(gh.shutil, 'disk_usage', lambda p: type('U', (), {'free': 1 << 20}))
    elif where == 'download':
        monkeypatch.setattr(gh.os, 'fsync', lambda fd: (_ for _ in ()).throw(full))
    elif where == 'unpack':
        monkeypatch.setattr(gh.shutil, 'copyfileobj', lambda *a: (_ for _ in ()).throw(full))
    else:
        real, n = patch_ctl.shutil.copy2, []

        def copy2(src, dst):
            n.append(dst)
            if len(n) == 3:
                pathlib.Path(dst).write_bytes(b'half')
                raise full
            return real(src, dst)
        monkeypatch.setattr(patch_ctl.shutil, 'copy2', copy2)
    fails(app, web, 'disk is')


@pytest.mark.skipif(os.name != 'nt', reason="Windows' own errors")
def test_a_download_windows_security_blocks_is_told_as_that(app, web, monkeypatch):
    checked(*app[1:])
    monkeypatch.setattr(gh, 'sha256_of', lambda p: (_ for _ in ()).throw(OSError(errno.EINVAL, 'Invalid argument', p)))
    monkeypatch.setattr(gh, '_why_unreadable', lambda p: OSError(0, 'virus', p, 225))
    fails(app, web, 'Windows Security stopped the download', 'NHL24-PC-v0.9.6.zip')


@pytest.mark.skipif(os.name != 'nt', reason="Windows' own errors")
def test_a_file_windows_security_blocks_while_it_is_unpacked_is_told_as_that(app, web, monkeypatch):
    checked(*app[1:])

    def blocked(path, *a, **kw):
        raise OSError(errno.EINVAL, 'Invalid argument', path)
    monkeypatch.setattr(gh.zipfile, 'ZipFile', blocked)
    monkeypatch.setattr(gh, '_why_unreadable', lambda p: OSError(0, 'virus', p, 225))
    fails(app, web, 'Windows Security stopped the download')


def test_a_running_game_or_this_builds_launcher_is_in_the_way(app, web, monkeypatch, two_builds):
    root, ctl, api = app
    checked(ctl, api)
    web.asked.clear()
    monkeypatch.setattr(procs, 'processes', lambda: [(7, 'NHL24.exe')])
    fails(app, web, 'NHL 24 is running')
    monkeypatch.setattr(procs, 'processes', lambda: [(8, 'launcher.exe')])
    monkeypatch.setattr(patch_ctl, 'program_path', lambda pid: str(root / 'Launcher.exe'))
    fails(app, web, "Hajdeo's launcher is open")
    monkeypatch.setattr(patch_ctl, 'program_path', lambda pid: '')
    fails(app, web, 'does not say whose')
    monkeypatch.setattr(procs, 'processes', lambda: (_ for _ in ()).throw(OSError('no')))
    fails(app, web, 'does not say which programs')
    assert web.asked == []
    monkeypatch.setattr(procs, 'processes', lambda: [(8, 'launcher.exe')])
    monkeypatch.setattr(patch_ctl, 'program_path', lambda pid: str(two_builds[0] / 'launcher.exe'))     # another's
    api.patch_update('hajdeo')
    settle(ctl)
    assert row(ctl)['installed'] == '0.9.6'
    monkeypatch.setattr(procs, 'processes', lambda: [(7, 'nhl24.exe')])
    assert 'running' in api.patch_rollback('hajdeo')['error']


@pytest.mark.parametrize('when', [1, 2])
def test_a_game_started_during_the_update_stops_it(app, web, monkeypatch, when):
    root, ctl, api = app
    checked(ctl, api)
    asked = []

    def processes():
        asked.append(1)
        return [(7, 'nhl24.exe')] if len(asked) > when else []      # 1: the click; 2: before the copies; 3: before the swap
    monkeypatch.setattr(procs, 'processes', processes)
    fails(app, web, 'NHL 24 is running')


def test_offline_and_limited_are_told_in_plain_words(app, web):
    root, ctl, api = app
    checked(ctl, api)
    web.error = urllib.error.URLError(OSError(11001, 'getaddrinfo failed'))
    fails(app, web, 'internet connection')
    fails(app, web, 'internet connection', go=api.patch_check)
    assert row(ctl)['newest'] == '0.9.6'                # what was known stays
    reset = int(time.mktime((2026, 12, 19, 16, 40, 0, 0, 0, -1)))
    web.error = urllib.error.HTTPError('u', 403, 'rate limit exceeded',
                                       {'X-RateLimit-Remaining': '0', 'X-RateLimit-Reset': str(reset)}, None)
    web.asked.clear()
    fails(app, web, 'only so many questions an hour', '16:40', go=api.patch_check)
    assert len(web.asked) == 1                          # and it does not go on asking
    web.error = urllib.error.HTTPError('u', 503, 'down', {}, None)
    fails(app, web, '(503)', go=api.patch_check)


def test_a_broken_off_download_and_cancel(app, web):
    root, ctl, api = app
    checked(ctl, api)

    def broken(answer):
        raise ConnectionResetError('gone')
    web.on_read = broken
    fails(app, web, 'broke off')
    web.on_read = lambda answer: api.patch_cancel()
    before = tree(root)
    api.patch_update('hajdeo')
    settle(ctl)
    assert ctl.status['text'].startswith('Cancelled.') and tree(root) == before
    nothing_left(root)


# --- the user folder: a build without one uses another shadPS4's data
def test_an_install_without_its_user_folder_is_left_alone(app, web):
    import shutil
    root, ctl, api = app
    checked(ctl, api)
    shutil.rmtree(root / 'user')
    before = tree(root)
    web.asked.clear()
    assert 'no user folder' in api.patch_update('hajdeo')['error'] and web.asked == []
    with pytest.raises(gh.ReleaseError, match='no user folder'):
        patch_ctl.swap('hajdeo', str(root), {})
    assert tree(root) == before and not (root / 'user').exists()


def test_the_user_folder_is_never_moved_renamed_or_removed(app, web, monkeypatch):
    root, ctl, api = app
    user = os.path.normcase(str(root / 'user'))
    touched = []
    for name in ('replace', 'rename', 'remove', 'rmdir', 'unlink'):
        real = getattr(os, name)

        def spy(*a, _real=real, **kw):
            touched.extend(os.path.normcase(str(x)) for x in a)
            assert os.path.isdir(user)
            return _real(*a, **kw)
        monkeypatch.setattr(os, name, spy)
    checked(ctl, api)
    api.patch_update('hajdeo')
    settle(ctl)
    assert row(ctl)['installed'] == '0.9.6'
    api.patch_rollback('hajdeo')
    answer(ctl, api, 'go')
    assert row(ctl)['installed'] == '0.9.5'
    assert touched and not [p for p in touched if p == user or p.startswith(user + os.sep)]


def test_a_user_folder_that_goes_during_the_swap_fails_it(app, tmp_path, monkeypatch):
    root, _ctl, _api = app
    write(tmp_path / 'new', {'nhl24.exe': b'MZ other'})
    seen = []

    def user_folder(_root):
        seen.append(1)
        return len(seen)            # another folder the second time
    monkeypatch.setattr(patch_ctl, '_user_folder', user_folder)
    before = tree(root)
    with pytest.raises(gh.ReleaseError, match='user folder'):
        patch_ctl.swap('hajdeo', str(root), {'nhl24.exe': str(tmp_path / 'new' / 'nhl24.exe')})
    assert tree(root) == before


@pytest.mark.parametrize('name', ['user/config.json', 'user', 'game/eboot.bin', 'user/patches/../config.xml', 'notes.txt',
                                  'user/input_config/default.ini', 'user/patches/sub/x.xml'])
def test_the_swap_itself_refuses_any_other_name(app, tmp_path, name):
    root, _ctl, _api = app
    write(tmp_path / 'new', {'f': b'x'})
    before = tree(root)
    with pytest.raises(gh.ReleaseError):
        patch_ctl.swap('hajdeo', str(root), {name: str(tmp_path / 'new' / 'f')})
    assert tree(root) == before


def test_any_version_on_github_can_be_installed_from_the_list(app, web):
    """Older releases too: the Versions window lists them and Install puts one in with the same checked swap."""
    root, ctl, api = app
    before = tree(root)
    web.add(gh.REPOS['hajdeo'], 'v0.9.5', {'NHL24-PC-v0.9.5.zip': make_zip({'nhl24.exe': b'MZ 5'})})
    web.add(gh.REPOS['hajdeo'], 'v0.9.4', {'NHL24-PC-v0.9.4.zip': make_zip({'nhl24.exe': b'MZ 4', 'launcher.exe': b'MZ 4l'})})
    checked(ctl, api)
    api.patch_versions('hajdeo')
    v = view(ctl, 'patch_versions')
    assert v['open'] and v['installed'] == '0.9.5' and v['title'] == 'Hajdeo: versions on GitHub'
    assert [(r['version'], r['mine']) for r in v['rows']] == [('0.9.6', False), ('0.9.5', True), ('0.9.4', False)]
    # a version GitHub does not list, or the one already installed, is refused in words
    assert 'does not list' in api.patch_update('hajdeo', '0.1.0')['error']
    assert 'version you have' in api.patch_update('hajdeo', '0.9.5')['error'] and tree(root) == before
    api.patch_update('hajdeo', '0.9.4')
    settle(ctl)
    assert ctl.status['tone'] == 'good' and tree(root) == {**before, 'nhl24.exe': b'MZ 4', 'launcher.exe': b'MZ 4l'}
    r = row(ctl)
    assert (r['installed'], r['can_update'], r['newest'], r['rollback']['version']) == ('0.9.4', True, '0.9.6', '0.9.5')
    assert [(x['version'], x['mine']) for x in view(ctl, 'patch_versions')['rows']] == [('0.9.6', False), ('0.9.5', False), ('0.9.4', True)]
    # back up to the newest again, by version, and after that nothing of 0.9.4 is left over
    api.patch_update('hajdeo', 'v0.9.6')
    settle(ctl)
    assert tree(root) == {**before, **NEW} and row(ctl)['installed'] == '0.9.6'
    nothing_left(root)
    api.patch_versions('')
    assert view(ctl, 'patch_versions') == {'open': False}


def test_an_update_is_one_bar_from_the_download_to_the_files_put_in(app, web, monkeypatch):
    _root, ctl, api = app
    checked(ctl, api)
    shown, say = [], ctl.say

    def record(text, tone='info', progress=None, amount=None):
        if progress is not None and progress >= 0:
            shown.append(progress)
        say(text, tone, progress, amount)
    monkeypatch.setattr(ctl, 'say', record)
    api.patch_update('hajdeo')
    settle(ctl)
    assert ctl.status['tone'] == 'good' and shown == sorted(shown) and max(shown) <= 1
    assert shown[0] <= patch_ctl.GOT < shown[-1]


def test_putting_the_files_in_goes_on_from_where_the_download_stopped(app, web, monkeypatch):
    """Once the bar shows a share, the second job of an update (putting the files in) starts where the download left it,
    not with the "running, no end known" bar."""
    _root, ctl, api = app
    checked(ctl, api)
    shown, say = [], ctl.say

    def record(text, tone='info', progress=None, amount=None):
        if progress is not None:
            shown.append(progress)
        say(text, tone, progress, amount)
    monkeypatch.setattr(ctl, 'say', record)
    api.patch_update('hajdeo')
    settle(ctl)
    assert ctl.status['tone'] == 'good'
    started = next(i for i, x in enumerate(shown) if x >= 0)
    assert all(x >= 0 for x in shown[started:]), shown
