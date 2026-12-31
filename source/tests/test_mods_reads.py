"""Installing is slow mostly because every file is large. These count the reads, not the seconds: several files are read
at once, and an unchanged file is not read a second time in one job. The checks themselves stay."""
import os
import shutil
import threading

import pytest

import fake_mods
import fake_modscan as fm
from overtime_roster.app import mods_engine, mods_part, patch_ctl, procs
from test_mods_engine import GI, Usage, build
from test_mods_scan import install, scan_of


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setattr(procs, 'processes', lambda: [])
    monkeypatch.setattr(patch_ctl, 'program_path', lambda pid: '')
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(100 * GI))


def counting(monkeypatch):
    seen, real = [], mods_engine.hash_file

    def hash_file(path, progress=None, cancelled=None):
        seen.append(str(path))
        return real(path, progress, cancelled)
    monkeypatch.setattr(mods_engine, 'hash_file', hash_file)
    return seen


def together(monkeypatch):
    """A hash_file that only answers when a second one runs beside it."""
    meet, real = threading.Barrier(2, timeout=10), mods_engine.hash_file

    def hash_file(path, progress=None, cancelled=None):
        meet.wait()
        return real(path, progress, cancelled)
    monkeypatch.setattr(mods_engine, 'hash_file', hash_file)


def test_the_check_reads_two_files_at_once(tmp_path, monkeypatch):
    root, p, pkg, snap, backups = build(tmp_path)
    present = [e for e in snap['entries'] if e['action'] != 'add']
    together(monkeypatch)
    out = mods_engine.check_entries(str(root), present[:2])
    assert out['counts']['stock'] == 2


def test_a_revert_reads_each_file_once_and_once_more_to_verify_it(tmp_path, monkeypatch):
    root, p, pkg, snap, backups = build(tmp_path)
    mods_engine.apply(str(root), pkg, snap, backups)
    state = mods_engine.find_states(str(root), backups)['states'][0]
    seen = counting(monkeypatch)
    mods_engine.revert(str(root), state, state['dir'])
    for path in set(seen):
        assert seen.count(path) <= 2, (path, seen.count(path))       # before the first write, and what was written back


def test_an_install_by_type_does_not_read_again_what_it_has_just_read_back(tmp_path, monkeypatch):
    game = fm.make(tmp_path, True)
    package, scan = scan_of(game, tmp_path)
    again, real = [], mods_part._hash_part
    monkeypatch.setattr(mods_part, '_hash_part', lambda path, *a: again.append(path) or real(path, *a))
    install(game, tmp_path, scan, package, {'portraits'})
    assert again == []


def test_a_file_changed_after_its_read_back_is_read_again(tmp_path):
    root, p, pkg, snap, backups = build(tmp_path)

    def finish(state, save, data):
        rec = next(r for r in state['entries'] if r['action'] == 'patch')
        path = root.joinpath(*rec['path'].split('\\'))
        assert mods_part._digest_of(str(path), rec['mod_size'], lambda: False, save.verified).hexdigest() == rec['mod_sha256']
        st = os.stat(path)
        path.write_bytes(b'?' * rec['mod_size'])
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))
        assert mods_part._digest_of(str(path), rec['mod_size'], lambda: False, save.verified).hexdigest() != rec['mod_sha256']
        raise mods_engine.ModsError('stop here.')
    with pytest.raises(mods_engine.ModsError, match='stop here'):
        mods_engine.apply(str(root), pkg, snap, backups, finish=finish)


def test_cancel_while_a_written_file_is_read_back_puts_the_stock_files_back(tmp_path, monkeypatch):
    root, p, pkg, snap, backups = build(tmp_path)
    before = fake_mods.tree_hashes(root)
    writing, pressed, real = [], [], mods_engine.hash_file

    def hash_file(path, progress=None, cancelled=None):
        if writing:
            pressed.append(1)
        return real(path, progress, cancelled)
    monkeypatch.setattr(mods_engine, 'hash_file', hash_file)
    with pytest.raises(mods_engine.Cancelled):
        mods_engine.apply(str(root), pkg, snap, backups, cancelled=lambda: bool(pressed),
                          report=lambda *a: writing.append(1))
    assert pressed and fake_mods.tree_hashes(root) == before
