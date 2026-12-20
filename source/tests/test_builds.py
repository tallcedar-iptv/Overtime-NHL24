"""app/builds.py: finding the two builds, telling them apart, and never writing to them."""
import os
import sys

import pytest

from fake_builds import make_build
from overtime_roster.app import builds as B


class Ctl:
    def __init__(self, **prefs):
        self.prefs = prefs

    def remember(self, **kv):
        self.prefs.update(kv)


@pytest.fixture
def no_env(monkeypatch):
    for name in B.ENV.values():
        monkeypatch.delenv(name)


def tree(root):
    return sorted((os.path.join(top, n), os.stat(os.path.join(top, n)).st_mtime_ns)
                  for top, dirs, names in os.walk(root) for n in dirs + names)


def test_both_builds_from_the_environment(two_builds):
    hilals, hajdeo = two_builds
    b = B.Builds(Ctl())
    assert [(x.id, x.label, x.root, x.version, x.version_from) for x in b.all()] == [
        ('hilals', 'hilals', str(hilals), '1.0.2', 'folder'), ('hajdeo', 'HajDEO', str(hajdeo), '0.9.5', 'folder')]
    one = b.get('hilals')
    assert one.exe == str(hilals / 'nhl24.exe') and one.user_dir == str(hilals / 'user')
    assert one.config == str(hilals / 'user' / 'config.json')
    assert one.save_dir == str(hilals / 'user' / 'home' / '1000' / 'savedata' / 'CUSA37933')
    assert one.eboot == str(hilals / 'game' / 'eboot.bin') and one.playable
    assert one.name == 'hilals 1.0.2' and one.as_dict()['name'] == 'hilals 1.0.2'
    assert b.current.id == 'hilals'


def test_one_environment_root_keeps_every_real_install_out(tmp_path, monkeypatch, no_env):
    make_build(tmp_path / 'beside' / 'NHL24-PC-v0.9.5', 'hajdeo')
    monkeypatch.setenv('OT24_HILALS_ROOT', str(tmp_path / 'nothing here'))
    assert B.Builds(Ctl(), parents=[str(tmp_path / 'beside')]).all() == []


def test_the_newest_of_each_kind_beside_the_app_is_found(tmp_path, no_env):
    make_build(tmp_path / 'NHL24-PC-v1.0.1', 'hilals')
    new = make_build(tmp_path / 'NHL24-PC-v1.0.10', 'hilals')
    make_build(tmp_path / 'NHL24-PC-v1.0.9', 'hilals')
    old = make_build(tmp_path / 'NHL24-PC-v0.9.5', 'hajdeo')
    (tmp_path / 'some other folder').mkdir()
    b = B.Builds(Ctl(), parents=[str(tmp_path), str(tmp_path / 'gone')])
    assert b.get('hilals').root == str(new) and b.get('hajdeo').root == str(old)


def test_builds_are_looked_for_only_inside_the_apps_own_folder(tmp_path, monkeypatch, no_env):
    """The app is self-contained: its own folder is searched, a build beside that folder is not."""
    app = tmp_path / 'Overtime-NHL24'
    inside = make_build(app / 'NHL24-PC-v0.9.5', 'hajdeo')
    make_build(tmp_path / 'NHL24-PC-v1.0.1', 'hilals')       # beside the app's folder: never looked at
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, 'executable', str(app / 'OvertimeNHL24.exe'))
    assert B._parents() == [str(app)]
    b = B.Builds(Ctl())
    assert [(x.id, x.root) for x in b.all()] == [('hajdeo', str(inside))] and b.get('hilals') is None


def test_run_from_source_the_app_folder_is_the_one_above_source(tmp_path, monkeypatch, no_env):
    here = tmp_path / 'Overtime-NHL24' / 'source' / 'overtime_roster' / 'app'
    here.mkdir(parents=True)
    monkeypatch.delattr(sys, 'frozen', raising=False)
    monkeypatch.setattr(B, '__file__', str(here / 'builds.py'))
    assert B._parents() == [str(tmp_path / 'Overtime-NHL24')]


def test_a_picked_folder_wins_until_it_is_gone(tmp_path, no_env):
    make_build(tmp_path / 'beside' / 'NHL24-PC-v1.0.2', 'hilals')
    mine = make_build(tmp_path / 'mine' / 'hilals-v1.0.0', 'hilals')
    ctl = Ctl()
    b = B.Builds(ctl, parents=[str(tmp_path / 'beside')])
    assert b.get('hilals').version == '1.0.2'
    assert b.set_root('hilals', str(mine)).version == '1.0.0'
    assert ctl.prefs['builds'] == {'hilals': {'root': str(mine)}}
    os.remove(mine / 'nhl24.exe')
    b.refresh()
    assert b.get('hilals').version == '1.0.2'


def test_a_wrong_folder_is_refused_in_words(tmp_path, no_env):
    other = make_build(tmp_path / 'x', 'hajdeo')
    b = B.Builds(Ctl(), parents=[])
    with pytest.raises(ValueError, match='no nhl24.exe'):
        b.set_root('hilals', str(tmp_path))
    with pytest.raises(ValueError, match='holds the HajDEO build'):
        b.set_root('hilals', str(other))
    assert b.all() == []


def test_the_pick_is_remembered_and_a_missing_one_falls_back(two_builds, monkeypatch):
    ctl = Ctl()
    B.Builds(ctl).pick('hajdeo')
    assert ctl.prefs['build'] == 'hajdeo' and B.Builds(ctl).current.id == 'hajdeo'
    monkeypatch.setenv('OT24_HAJDEO_ROOT', 'gone')
    b = B.Builds(ctl)
    assert b.current.id == 'hilals'
    with pytest.raises(ValueError):
        b.pick('hajdeo')


def test_no_build_at_all():
    b = B.Builds(Ctl())
    assert b.all() == [] and b.current is None and b.get('hilals') is None


def test_the_game_folder_and_the_save_folder(tmp_path):
    root = make_build(tmp_path / 'v1.0.0', 'hilals', game=False)
    assert B.read(str(root)).eboot == '' and not B.read(str(root)).playable
    game = tmp_path / 'Games ©' / 'eboot.bin'
    game.parent.mkdir()
    game.write_bytes(b'x')
    (root / 'user' / 'game_path.txt').write_text(f'{game}\n', encoding='utf-8')
    assert B.read(str(root)).eboot == str(game)
    home = root / 'user' / 'home'
    os.rename(home / '1000', home / '1001')         # another user is the only one with NHL 24 saves
    assert B.read(str(root)).save_dir == str(home / '1001' / 'savedata' / 'CUSA37933')


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows only')
def test_the_version_in_the_program_beats_the_folder_name(tmp_path):
    import shutil
    root = make_build(tmp_path / 'NHL24-PC-v1.0.1', 'hilals')
    shutil.copy(sys.base_prefix + r'\python.exe', root / 'nhl24.exe')
    build = B.read(str(root))
    assert build.version_from == 'exe' and build.version.startswith('3.12')


def test_versions_compare_as_numbers():
    assert B.version_key('v1.0.10') > B.version_key('1.0.9') > B.version_key('NHL24-PC-v0.9.5') > B.version_key('')


def test_looking_changes_nothing(two_builds):
    before = [tree(r) for r in two_builds]
    b = B.Builds(Ctl())
    b.refresh()
    b.pick('hajdeo')
    assert [tree(r) for r in two_builds] == before
