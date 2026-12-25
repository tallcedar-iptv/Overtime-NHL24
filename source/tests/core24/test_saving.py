"""B4: backups, refusals and failures part way through a save."""
import json
import os
import shutil
import stat
import subprocess
import sys
import time

import pytest

import nhl24_core as core
from helpers import sound
from nhl24_core import codec, slots

REAL_PROCESSES = slots.process_names


def tree(folder):
    out = {}
    for d, _s, files in os.walk(folder):
        for f in files:
            with open(os.path.join(d, f), 'rb') as fh:
                out[os.path.relpath(os.path.join(d, f), folder)] = fh.read()
    return out


def change(r, overall=66):
    p = next(p for p in r.team('MTL')['players'] if p['overall'] != overall)
    r.edit_player(p['id'], {'overall': overall})
    return p['id']


def leftovers(savedata):
    return [n for n in os.listdir(savedata) if n.startswith('.')]


def test_save_backs_up_first_and_restores(roster, backups):
    r, first = roster, tree(roster.folder)
    pid = change(r)
    was = core.open_slot(r.savedata, r.slot).player(pid)['overall']
    done = r.save(backups=backups, name='Été "26"')
    assert done['backup'] and done['changed_tables'] in (['dSvy'], ['mHuy']) and not leftovers(r.savedata)
    assert r.name == 'Été 26' == core.list_slots(r.savedata)[0]['name']
    listed = core.list_backups(backups, r.savedata)
    assert [(b['id'], b['slot'], b['reason'], b['readable']) for b in listed] == [(done['backup'], r.slot, 'save', True)]
    kept = tree(listed[0]['folder'])
    kept.pop('backup.json')
    assert kept == first
    assert core.list_backups(backups, r.savedata + 'x') == []
    back = core.restore_backup(done['backup'], r.savedata, backups=backups)
    now = tree(r.folder)                        # param.sfo: the slot's own name, which some copied slots have wrong
    assert back['slot'] == r.slot and {k: v for k, v in now.items() if 'param' not in k} == \
        {k: v for k, v in first.items() if 'param' not in k}
    assert sorted(b['reason'] for b in core.list_backups(backups)) == ['restore', 'save']
    assert core.open_slot(r.savedata, r.slot).player(pid)['overall'] == was
    with pytest.raises(core.SlotError):
        core.restore_backup('..', r.savedata, backups=backups)


def test_save_as(roster, backups):
    r = roster
    change(r)
    with pytest.raises(core.SaveError) as e:
        r.save(slot='RosterCustom15', backups=backups)
    assert e.value.code == 'slot'
    old, was = r.folder, tree(r.folder)
    free = core.next_free_slot(r.savedata)
    assert r.save(slot=free, backups=backups)['backup'] is None
    assert r.slot == free and tree(old) == was and os.path.exists(os.path.join(r.folder, 'sce_sys', 'icon0.png'))
    sound(r.folder)
    change(r, 67)                               # and on it goes in the new slot
    r.save(backups=backups)
    sound(r.folder)
    with pytest.raises(core.SaveError) as e:
        r.save(slot=os.path.basename(old), backups=backups)
    assert e.value.code == 'exists'
    assert r.save(slot=os.path.basename(old), backups=backups, overwrite=True)['backup']
    sound(old)


def test_saves_in_a_row(roster, backups):
    """The second save of a session used to fail: the open roster still carried the CRCs from before the first."""
    r = roster
    for i in range(2):
        change(r, 60 + i)
        r.save(backups=backups)
        pressure = r.strategy('MTL')['values']['opressure']
        r.set_strategy('MTL', {'opressure': (pressure + 1) % 5})        # another table than before
        r.save(backups=backups)
        sound(r.folder)
    for step in (r.undo, r.undo, r.redo):
        step()
        r.save(backups=backups)
        sound(r.folder)
    r.redo()
    r.save(slot=core.next_free_slot(r.savedata), name='Again', backups=backups)
    sound(r.folder)
    r.save(backups=backups)                     # nothing to change
    sound(r.folder)
    assert core.open_slot(r.savedata, r.slot).strategy('MTL') == r.strategy('MTL')


def test_the_crcs_in_memory_stand_still_and_decide_nothing(roster, backups):
    """An open roster keeps the CRC bytes it was opened with; the file gets its own. So they never make a roster dirty,
    and no undo step holds a CRC that fits only one save."""
    r = roster
    places = [at for _name, at, _span in codec._crc_places(bytes(r._db))]

    def crcs():
        return [bytes(r._db[at:at + 4]) for at in places]
    first = crcs()
    change(r, 61)
    r.save(backups=backups)
    on_disk = codec.SaveFile(r.folder).db
    differ = [i for i in range(0, len(on_disk), 4) if on_disk[i:i + 4] != r._db[i:i + 4]]
    assert differ and set(differ) <= {at - at % 4 + d for at in places for d in (0, 4)}
    assert not r.dirty and crcs() == first
    r.undo()
    assert r.dirty
    r.redo()
    assert not r.dirty and crcs() == first
    change(r, 62)
    r.undo()
    assert not r.dirty
    r.discard()
    assert not r.dirty and crcs() == first
    change(r, 63)
    r.save(backups=backups)
    assert not r.dirty and crcs() == first
    sound(r.folder)


def test_somebody_else_saved_the_slot(roster, backups):
    r = roster
    other = core.open_slot(r.savedata, r.slot)
    change(other, 70)
    other.save(backups=backups)
    change(r)
    was = tree(r.folder)
    with pytest.raises(core.SaveError) as e:
        r.save(backups=backups)
    assert e.value.code == 'changed' and tree(r.folder) == was
    r.save(backups=backups, overwrite=True)
    sound(r.folder)


@pytest.mark.parametrize('where', ['backup', 'param.sfo', 'DATA', 'INDEX', 'verify', 'rename away', 'rename in'])
def test_a_failure_leaves_the_slot_and_the_backup(roster, backups, monkeypatch, where):
    r, was = roster, tree(roster.folder)
    change(r)
    state = bytes(r._db)
    write, rename, copytree, renames = slots._write, os.rename, shutil.copytree, []

    def bad_write(path, data):
        if os.path.basename(path) == where:
            write(path, data[:len(data) // 2])
            raise OSError(28, 'No space left on device')
        if where == 'verify' and path.endswith('DATA'):             # the disk lies
            data = data[:5000] + bytes([data[5000] ^ 1]) + data[5001:]
        write(path, data)

    def bad_rename(a, b):
        renames.append(a)
        if (where, len(renames)) in (('rename away', 1), ('rename in', 2)):
            raise PermissionError(13, 'in use')
        rename(a, b)

    def bad_copytree(a, b, *rest, **kw):
        if where == 'backup' and backups in str(b):
            raise OSError(5, 'broken disk')
        return copytree(a, b, *rest, **kw)
    with monkeypatch.context() as m:
        m.setattr(slots, '_write', bad_write)
        m.setattr(slots.os, 'rename', bad_rename)
        m.setattr(slots.shutil, 'copytree', bad_copytree)
        with pytest.raises(core.SaveError) as e:
            r.save(backups=backups)
    assert e.value.code == 'write' and tree(r.folder) == was and not leftovers(r.savedata)
    assert 'rrno' not in str(e.value) and e.value.detail
    if where == 'backup':
        assert core.list_backups(backups) == []
    else:
        kept = tree(os.path.join(backups, e.value.backup))
        kept.pop('backup.json')
        assert kept == was
    assert bytes(r._db) == state and r.dirty        # the edits are still there, and the next try works
    r.save(backups=backups)
    sound(r.folder)


def test_a_save_that_died_between_the_renames(roster):
    r, was = roster, tree(roster.folder)
    old = slots.OLD + r.slot + '-0123abcd'
    with open(os.path.join(r.savedata, slots.INTENT + r.slot), 'w') as f:
        json.dump({'old': old}, f)
    os.rename(r.folder, os.path.join(r.savedata, old))
    with open(os.path.join(r.savedata, old, 'DATA'), 'rb'):             # a scanner holds it: not now, and no error
        assert core.list_slots(r.savedata) == [] and leftovers(r.savedata)
    assert [s['slot'] for s in core.list_slots(r.savedata)] == [r.slot] and tree(r.folder) == was
    assert leftovers(r.savedata) == []


def test_only_a_whole_folder_comes_back(roster):
    r, old = roster, slots.OLD + roster.slot + '-0123abcd'
    os.rename(r.folder, os.path.join(r.savedata, old))
    assert core.list_slots(r.savedata) == [] and leftovers(r.savedata) == [old]     # no note: not ours to judge or delete
    with open(os.path.join(r.savedata, slots.INTENT + r.slot), 'w') as f:
        json.dump({'old': old}, f)
    with open(os.path.join(r.savedata, old, 'DATA'), 'r+b') as f:
        f.truncate(1000)
    assert core.list_slots(r.savedata) == [] and old in leftovers(r.savedata)


@pytest.mark.parametrize('part', ['DATA', 'NAME', 'sce_sys/icon0.png', 'sce_sys/param.sfo'])
def test_read_only_files_do_not_jam_saves(roster, backups, part):
    r = roster
    os.chmod(os.path.join(r.folder, part), stat.S_IREAD)
    for i in range(3):
        change(r, 60 + i)
        r.save(backups=backups)
        assert leftovers(r.savedata) == []
    slots._remove_own(r.folder)
    assert core.list_slots(r.savedata) == [] and not os.path.exists(r.folder)


def test_an_old_folder_held_open_goes_later_and_a_deleted_slot_stays_deleted(roster, backups, monkeypatch):
    r, held, remove = roster, [], slots._remove_own

    def scanned(path):
        if slots.OLD in path and os.path.exists(path):
            held.append(open(os.path.join(path, 'DATA'), 'rb'))
        remove(path)
    monkeypatch.setattr(slots, '_remove_own', scanned)
    change(r)
    r.save(backups=backups)
    monkeypatch.setattr(slots, '_remove_own', remove)
    assert leftovers(r.savedata)
    change(r, 61)
    r.save(backups=backups)                     # is in nobody's way
    for f in held:
        f.close()
    shutil.rmtree(r.folder)
    assert core.list_slots(r.savedata) == [] and not os.path.exists(r.folder)


def test_edits_outlive_a_deleted_slot(roster, backups):
    r = roster
    pid = change(r)
    shutil.rmtree(r.folder)
    done = r.save(backups=backups)
    assert done['backup'] is None and core.open_slot(r.savedata, r.slot).player(pid)['overall'] == 66
    assert os.path.exists(os.path.join(r.folder, 'sce_sys', 'icon0.png'))
    sound(r.folder)


def test_saved_by_another_window_meanwhile(roster, backups, monkeypatch):
    """Between reading a slot and knowing it, and between a save's check and its swap."""
    r, other, read = roster, core.open_slot(roster.savedata, roster.slot), slots.read
    change(other, 71)

    def slow(folder):
        save = read(folder)
        monkeypatch.setattr(slots, 'read', read)
        other.save(backups=backups)
        return save
    monkeypatch.setattr(slots, 'read', slow)
    late = core.open_slot(r.savedata, r.slot)
    change(late, 50)
    with pytest.raises(core.SaveError) as e:
        late.save(backups=backups)
    assert e.value.code == 'changed'

    verify, r = slots._verify, core.open_slot(r.savedata, r.slot)
    change(r, 52)

    def game_saves(*a):
        done = verify(*a)
        with open(os.path.join(r.folder, 'DATA'), 'ab') as f:
            f.write(b'!')
        return done
    monkeypatch.setattr(slots, '_verify', game_saves)
    with pytest.raises(core.SaveError) as e:
        r.save(backups=backups, overwrite=True)
    assert e.value.code == 'changed' and e.value.backup and leftovers(r.savedata) == []
    with open(os.path.join(r.folder, 'DATA'), 'rb') as f:
        assert f.read().endswith(b'!')


def test_two_windows_take_turns(roster, backups, monkeypatch):
    r = roster
    change(r)
    with slots.locked(r.savedata):
        monkeypatch.setattr(slots.locked, '__wrapped__', slots.locked.__wrapped__)
        monkeypatch.setattr(slots, 'LOCK_WAIT', .1)
        real = slots.locked
        monkeypatch.setattr(slots, 'locked', lambda s, wait=.1: real(s, wait))
        with pytest.raises(core.SaveError) as e:
            r.save(backups=backups)
        assert e.value.code == 'busy' and not os.path.exists(backups)
        assert core.list_slots(r.savedata)      # looking is free
    r.save(backups=backups)


def test_no_save_while_the_game_runs(roster, backups, monkeypatch):
    r, was = roster, tree(roster.folder)
    change(r)
    monkeypatch.setattr(slots, 'process_names', lambda: ['explorer.exe', 'nhl24.exe'])
    with pytest.raises(core.GameRunningError) as e:
        r.save(backups=backups)
    assert e.value.code == 'game_running' and tree(r.folder) == was and not os.path.exists(backups)
    monkeypatch.setattr(slots, 'process_names', lambda: [])
    verify = slots._verify

    def started_meanwhile(*a):
        done = verify(*a)
        monkeypatch.setattr(slots, 'process_names', lambda: ['nhl24.exe'])
        return done
    monkeypatch.setattr(slots, '_verify', started_meanwhile)
    with pytest.raises(core.GameRunningError) as e:
        r.save(backups=backups)
    assert e.value.backup and tree(r.folder) == was and not leftovers(r.savedata)


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows processes')
def test_the_game_is_found_among_real_processes(tmp_path, monkeypatch):
    """A harmless program of our own under the game's name (a copy of ping.exe)."""
    monkeypatch.setattr(slots, 'process_names', REAL_PROCESSES)
    fake = tmp_path / 'NHL24.exe'
    shutil.copy(os.path.join(os.environ['SystemRoot'], 'System32', 'PING.EXE'), fake)
    p = subprocess.Popen([str(fake), '-n', '30', '127.0.0.1'], stdout=subprocess.DEVNULL)
    try:
        # this test's own process, by its pid: another nhl24.exe on the PC (a parallel run, the player's game) cannot matter
        from overtime_roster.app import procs
        end = time.monotonic() + 10
        while (p.pid, 'nhl24.exe') not in [(i, n.lower()) for i, n in procs.processes()] and time.monotonic() < end:
            time.sleep(.05)
        assert (p.pid, 'nhl24.exe') in [(i, n.lower()) for i, n in procs.processes()]
        assert 'nhl24.exe' in REAL_PROCESSES() and core.game_running()
    finally:
        p.kill()
        p.wait()


def test_unreadable_slots_are_listed_with_the_reason(savedata, tmp_path):
    for name in ('RosterCustom0', 'RosterCustom2', 'RosterCustom10', 'BeAGM0', 'RosterCustom7.bak'):
        (savedata / name).mkdir()
    (savedata / 'RosterCustom2' / 'DATA').write_bytes(b'xx')
    (savedata / 'RosterCustom2' / 'INDEX').write_bytes(b'\0' * 320)
    got = core.list_slots(str(savedata))
    assert [(s['slot'], s['label'], s['readable']) for s in got] == [
        ('RosterCustom0', 'Custom Roster 1', False), ('RosterCustom2', 'Custom Roster 3', False),
        ('RosterCustom10', 'Custom Roster 11', False)]
    assert all(s['problem'].endswith('.') for s in got)
    with pytest.raises(core.SlotError) as e:
        core.open_slot(str(savedata), 'RosterCustom4')
    assert e.value.code == 'missing'
    assert core.list_slots(str(tmp_path / 'nowhere')) == [] and core.next_free_slot(str(savedata)) == 'RosterCustom1'


def test_a_damaged_database_is_not_opened(roster):
    r = roster
    save = codec.SaveFile(r.folder)
    db = bytearray(save.db)
    db[codec.tables(save.db)['ubPc'].rows + 5] ^= 1
    save.roster.payload = codec.pack(bytes(db))
    for part, data in zip(('INDEX', 'DATA'), codec.build(save.entries)):
        with open(os.path.join(r.folder, part), 'wb') as f:
            f.write(data)
    assert core.list_slots(r.savedata)[0]['readable'] is False
    with pytest.raises(core.SlotError):
        core.open_slot(r.savedata, r.slot)


@pytest.mark.skipif(sys.platform != 'win32', reason='junctions')
def test_a_slot_that_is_a_link_is_left_alone(roster, tmp_path, backups):
    r, target = roster, tmp_path / 'elsewhere'
    target.mkdir()
    link = os.path.join(r.savedata, 'RosterCustom9')
    subprocess.run(['cmd', '/c', 'mklink', '/J', link, str(target)], check=True, stdout=subprocess.DEVNULL)
    try:
        with pytest.raises(core.SaveError):
            r.save(slot='RosterCustom9', backups=backups, overwrite=True)
        assert os.listdir(target) == []
    finally:
        os.rmdir(link)                          # the link, not what it points at
