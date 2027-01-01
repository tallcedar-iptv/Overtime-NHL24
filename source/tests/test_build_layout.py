"""Where the builds are (0.2.1: all in `emulator\\`), the layout up to 0.2.0, and copying from the old Tallcedar-native
folder to the new one. All folders are made up."""
import os
import pathlib
import shutil
import stat

import pytest

from fake_builds import make_build
from overtime_roster.window import main as app_main
from overtime_roster.app import builds as B
from overtime_roster.app import franchise_backup, paths, procs, tallmove
from nhl24_core import slots


class Ctl:
    def __init__(self, **prefs):
        self.prefs = prefs

    def remember(self, **kv):
        self.prefs.update(kv)


def tree(root):
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in pathlib.Path(root).rglob('*') if p.is_file()}


def tall(home, name, game=False):
    root = make_build(home / 'emulator' / name, 'hilals', game=game)
    (root / B.TALL_NATIVE).write_bytes(b'')
    (root / 'user' / 'config.json').write_bytes(b'{"shipped": 1}')
    (root / 'user' / 'patches').mkdir()
    (root / 'user' / 'patches' / 'nhl24.xml').write_bytes(b'<' + name.encode() + b'/>')
    return root


def played(root):
    """A player's things in an old folder."""
    user = root / 'user'
    save = user / 'home' / '1000' / 'savedata' / 'CUSA37933' / 'BeAGM0'
    save.mkdir(parents=True)
    (save / 'DATA').write_bytes(b'franchise')
    (save / 'INDEX').write_bytes(b'index')
    (user / 'config.json').write_bytes(b'{"mine": 1}')
    (user / 'patches' / 'nhl24.overtime.xml').write_bytes(b'<tuned/>')
    (user / 'log').mkdir()
    (user / 'log' / 'shad_log.txt').write_bytes(b'log')
    return root


@pytest.fixture
def home(tmp_path, monkeypatch):
    home = tmp_path / 'Overtime-NHL24'
    home.mkdir()
    for ident in B.IDS:
        monkeypatch.delenv(B.ENV[ident], raising=False)
    monkeypatch.setattr(B, '_parents', lambda: [str(home)])
    monkeypatch.setattr(procs, 'game_running', lambda: False)
    monkeypatch.setattr(slots, 'game_running', lambda: False)
    return home


def vram(prefs=None):
    return B.Builds(Ctl(**(prefs or {}))).get(B.VRAM)


def test_a_fresh_folder_uses_tallcedar_native(home):
    new = tall(home, 'Tallcedar-native')
    assert vram().root == str(new) and B.to_move() is None


def test_the_old_layout_keeps_working_where_it_is(home):
    old = played(tall(home, 'dist'))
    hajdeo = make_build(home / 'NHL24-PC-v0.9.5', 'hajdeo')
    b = B.Builds(Ctl())
    assert b.get(B.VRAM).root == str(old) and b.get('hajdeo').root == str(hajdeo) and B.to_move() is None


def test_downloaded_builds_in_emulator_are_found_and_the_workshop_is_not(home):
    tall(home, 'Tallcedar-native')
    hilals = make_build(home / 'emulator' / 'Hilals-v1.0.2', 'hilals')
    hajdeo = make_build(home / 'emulator' / 'Hajdeo-v0.9.5-2', 'hajdeo')
    make_build(home / 'emulator' / 'records', 'hajdeo')
    b = B.Builds(Ctl())
    assert b.get('hilals').root == str(hilals) and b.get('hajdeo').root == str(hajdeo)
    assert (b.get('hajdeo').version, b.get('hilals').version) == ('0.9.5', '1.0.2')
    assert B.read(str(home / 'emulator' / 'records')) is None


def test_the_root_folder_of_0_2_0_wins_a_tie_and_a_newer_one_wins(home):
    root = make_build(home / 'NHL24-PC-v1.0.2-Hilals', 'hilals')
    make_build(home / 'emulator' / 'Hilals-v1.0.2', 'hilals')
    assert B.scan()['hilals'].root == str(root)
    newer = make_build(home / 'emulator' / 'Hilals-v1.0.3', 'hilals')
    assert B.scan()['hilals'].root == str(newer)


def test_unpacked_over_an_old_one_the_folder_with_the_saves_stays_in_use(home):
    old, new = played(tall(home, 'dist')), tall(home, 'Tallcedar-native')
    assert vram().root == str(old) and B.to_move() == (str(old), str(new))
    # also when the game was once started from the new folder and made its empty save folders
    assert vram().root == str(old)
    shutil.rmtree(old / 'user' / 'home')
    assert vram().root == str(new) and B.to_move() is None


def test_an_old_folder_with_only_a_chosen_game_stays_in_use(home):
    old, new = tall(home, 'dist'), tall(home, 'Tallcedar-native')
    assert vram().root == str(new)
    (old / 'user' / 'game_path.txt').write_text('x', encoding='ascii')
    assert vram().root == str(old) and B.to_move() == (str(old), str(new))


def test_a_picked_folder_wins(home):
    played(tall(home, 'dist'))
    new = tall(home, 'Tallcedar-native')
    assert vram({'builds': {B.VRAM: {'root': str(new)}}}).root == str(new)


def test_the_copy_carries_everything_backs_up_and_leaves_the_old_folder(home, tmp_path):
    old, new = played(tall(home, 'dist', game=True)), tall(home, 'Tallcedar-native')
    before = tree(old)
    was = B.read(str(old), B.VRAM)
    assert franchise_backup.before_play(was) == (['BeAGM0'], '')
    backup = tallmove.copy_across(str(old), str(new))
    assert tree(old) == before
    user = new / 'user'
    assert (user / 'config.json').read_bytes() == b'{"mine": 1}'
    assert (user / 'patches' / 'nhl24.overtime.xml').read_bytes() == b'<tuned/>'
    assert (user / 'patches' / 'nhl24.xml').read_bytes() == b'<Tallcedar-native/>'      # the new release's
    assert not (user / 'log').exists()
    assert (pathlib.Path(backup) / 'user' / 'config.json').read_bytes() == b'{"shipped": 1}'
    now = vram()
    assert now.root == str(new) and B.to_move() is None
    assert now.eboot == str(old / 'game' / 'eboot.bin')                                 # the game stays where it was
    assert [r['slot'] for r in franchise_backup.list_copies(now)] == ['BeAGM0']
    assert [r['slot'] for r in franchise_backup.list_copies(was)] == ['BeAGM0']


def test_nothing_is_copied_while_the_game_runs(home, monkeypatch):
    old, new = played(tall(home, 'dist')), tall(home, 'Tallcedar-native')
    monkeypatch.setattr(procs, 'game_running', lambda: True)
    before = tree(new)
    with pytest.raises(tallmove.MoveError, match='running'):
        tallmove.copy_across(str(old), str(new))
    assert tree(new) == before and vram().root == str(old)


def test_a_copy_that_stops_half_way_leaves_the_old_folder_in_use(home, monkeypatch):
    old, new = played(tall(home, 'dist')), tall(home, 'Tallcedar-native')
    real = shutil.copy2

    def broken(source, dest, **kw):
        if source.endswith('INDEX'):
            raise OSError('disk gone')
        return real(source, dest, **kw)
    monkeypatch.setattr(shutil, 'copy2', broken)
    with pytest.raises(tallmove.MoveError, match='could not all be copied'):
        tallmove.copy_across(str(old), str(new))
    assert vram().root == str(old) and B.to_move() is not None


def test_two_copies_in_one_second_keep_both_backups(home, monkeypatch):
    old, new = played(tall(home, 'dist')), played(tall(home, 'Tallcedar-native'))
    before = tree(new)
    monkeypatch.setattr(tallmove.time, 'strftime', lambda fmt: '20261231-215327')
    real_copy = shutil.copy2
    failed = [False]

    def broken(source, dest, **kw):
        path = source.replace(os.sep, '/')
        if '/emulator/dist/' in path and path.endswith('/user/home/1000/savedata/CUSA37933/BeAGM0/DATA') and not failed[0]:
            failed[0] = True
            raise OSError('disk gone')
        return real_copy(source, dest, **kw)
    monkeypatch.setattr(shutil, 'copy2', broken)
    with pytest.raises(tallmove.MoveError, match='could not all be copied'):
        tallmove.copy_across(str(old), str(new))
    backup2 = tallmove.copy_across(str(old), str(new))
    stamps = sorted(p.name for p in (pathlib.Path(paths.app_dir(paths.BACKUPS, 'tallcedar-move'))).iterdir())
    assert len(stamps) == 2 and stamps[0] == '20261231-215327' and stamps[1] != stamps[0]
    first = pathlib.Path(paths.app_dir(paths.BACKUPS, 'tallcedar-move')) / stamps[0]
    for rel, data in before.items():
        if rel.startswith('user/') and not rel.startswith('user/log/'):
            assert (first / rel).read_bytes() == data, rel
    assert pathlib.Path(backup2).name == stamps[1]


def test_a_read_only_save_in_the_new_folder_is_replaced(home):
    old, new = played(tall(home, 'dist')), played(tall(home, 'Tallcedar-native'))
    data = new / 'user' / 'home' / '1000' / 'savedata' / 'CUSA37933' / 'BeAGM0' / 'DATA'
    data.write_bytes(b'new-franchise')
    os.chmod(data, stat.S_IREAD)
    backup = tallmove.copy_across(str(old), str(new))
    assert data.read_bytes() == b'franchise'
    assert (pathlib.Path(backup) / 'user' / 'home' / '1000' / 'savedata' / 'CUSA37933' / 'BeAGM0' / 'DATA').read_bytes() == b'new-franchise'


def test_the_call_copies_and_switches_and_drops_the_old_pick(home):
    old, new = played(tall(home, 'dist')), tall(home, 'Tallcedar-native')
    _host, ctl, api = app_main.build(reopen=False)
    ctl.remember(builds={B.VRAM: {'root': str(old)}})
    ctl.builds.refresh()
    assert ctl.parts['setup'].view()['move'] == {'from': str(old), 'to': str(new), 'using_old': True}
    api.setup_move()
    settle(ctl)
    assert ctl.status['tone'] == 'good', ctl.status
    assert ctl.builds.get(B.VRAM).root == str(new) and ctl.parts['setup'].view()['move'] is None
    assert 'already' not in str(ctl.status) and api.setup_move()['error']


def settle(ctl):
    import threading
    for t in threading.enumerate():
        if t.name == 'job':
            t.join(60)
    assert not ctl.busy
