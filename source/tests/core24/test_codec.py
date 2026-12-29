"""The container, the packing, the CRCs, on a made-up database and on real slots."""
import os
import shutil
import struct

import pytest

import nhl24_core as core
from helpers import sound
from nhl24_core import codec
from nhl24_core.vendor.rostertool import edb, nhlsave, verify_crc


def tiny(tables, trailer=b''):
    """An EA database: {tag: (row size, capacity, [row bytes], [(field, bit offset, bits)])}."""
    n = len(tables)
    body, directory = bytearray(), bytearray()
    for tag, (size, cap, rows, fields) in tables.items():
        directory += struct.pack('<4sI', tag.encode(), len(body))
        t = struct.pack('<4I', 0, 6, size, size * 8 - 1) + struct.pack('<IHHIIII', 0, cap, len(rows), 0, len(fields), 0, 0)
        for name, off, bits in fields:
            t += struct.pack('<II4sI', 3, off, name.encode(), bits)
        body += t + b''.join(rows).ljust(cap * size, b'\0')
    body += bytes(4)                    # the last table's data CRC slot
    if trailer:
        body += trailer
    db = bytearray(b'DB\x00\x08' + struct.pack('<IIII', 0, 0, 0, n) + bytes(4) + directory + body)
    for _name, at, (a, b) in codec._crc_places(db):
        struct.pack_into('<I', db, at, codec.crc(db[a:b]))
    return bytes(db)


def two_tables():
    f = [('vfEq', 0, 16), ('ykFq', 16, 15)]
    return tiny({'AAAA': (4, 5, [struct.pack('<I', i) for i in (1, 2, 3)], f), 'BBBB': (4, 2, [struct.pack('<I', 9)], f)})


def test_the_crc_is_the_roster_tools():
    for data in (b'', b'a', b'NHL 24', bytes(range(256)) * 3):
        assert codec.crc(data) == nhlsave.crc32_msb(data)


def test_a_roster_style_trailer_stays_outside_the_last_table_crc():
    f = [('vfEq', 0, 16)]
    data = tiny({'AAAA': (4, 2, [struct.pack('<I', 1)], f)}, trailer=b'x' * 18)
    assert codec.bad_crcs(data) == []
    t = codec.tables(data)['AAAA']
    assert t.end == len(data) - 22
    assert struct.unpack_from('<I', data, t.end)[0] == codec.crc(data[t.start + 40:t.end])
    broken = bytearray(data)
    broken[t.rows] ^= 1
    assert codec.bad_crcs(broken) == ['AAAA rows']


def test_only_changed_tables_get_new_crcs_and_old_ones_in_the_open_roster_do_not_count():
    original = two_tables()
    assert codec.bad_crcs(original) == []
    t = codec.tables(original)['AAAA']
    db = bytearray(original)
    db[t.rows] ^= 1
    out, touched = codec.with_crcs(db, original)
    assert touched == ['AAAA'] and codec.bad_crcs(out) == []
    # after a save the file on the disk (`out`) is the original, and the open roster still carries its first CRCs
    again, touched = codec.with_crcs(db, out)
    assert touched == [] and again == out
    db[codec.tables(original)['BBBB'].rows] ^= 1
    third, touched = codec.with_crcs(db, out)
    assert touched == ['BBBB'] and codec.bad_crcs(third) == []
    back, _ = codec.with_crcs(original, third)
    assert back == original


def test_packing_round_trip():
    data = bytes(70000) + os.urandom(70000)
    assert codec.unpack(codec.pack(data)) == data
    broken = bytearray(codec.pack(data))
    broken[-20] ^= 0xFF
    with pytest.raises(core.SlotError):
        codec.unpack(bytes(broken))


def entry(name, payload, start, extra=bytes(4)):
    return codec.Entry(name, extra, b'stampstm', payload, bytes(16), start)


def test_container_keeps_the_orders_and_the_garbage_the_game_leaves():
    entries = [entry('RosterCustom1', b'roster', 50, b'\7\0\0\0'), entry('__SaveLoadFileInfo', b'{}', 0, b'\7\0\0\0')]
    index, data = codec.build(entries)
    got = codec.parse(index, data)
    assert [(e.name, e.payload, e.extra) for e in got] == [(e.name, e.payload, e.extra) for e in entries]
    assert got[1].start == 0 < got[0].start
    assert codec.build(got) == (index, data)


def test_a_file_in_two_pieces_is_joined():
    one = struct.pack('<I', 6) + bytes(4) + b'stampstm' + b'abcdef'
    data = one[:10] + b'GAP!' + one[10:]
    index = b'RosterCustom0'.ljust(32, b'\0') + struct.pack('<QQ', 2, 22) + struct.pack('<QQ', 0, 10) + bytes(16) \
        + struct.pack('<QQ', 14, 26) + bytes(16)
    assert codec.parse(index, data)[0].payload == b'abcdef'


@pytest.mark.parametrize('cut', [1, 40, 60])
def test_a_cut_index_is_refused(cut):
    index, data = codec.build([entry('RosterCustom1', b'roster', 0)])
    with pytest.raises(core.SlotError):
        codec.parse(index[:cut], data)
    with pytest.raises(core.SlotError):
        codec.parse(index, data[:10])


def test_sfo_texts():
    keys = b'SAVEDATA_DIRECTORY\0'
    raw = struct.pack('<4sIIII', b'\0PSF', 0x101, 36, 36 + len(keys), 1) + struct.pack('<HHIII', 0, 0x204, 14, 32, 0) \
        + keys + b'RosterCustom6\0'.ljust(32, b'\0')
    out = codec.patch_sfo(raw, {'SAVEDATA_DIRECTORY': 'RosterCustom12', 'NOT THERE': 'x'})
    assert len(out) == len(raw) and out[-32:] == b'RosterCustom12'.ljust(32, b'\0')
    assert struct.unpack_from('<I', out, 24)[0] == 15


# --- real slots ------------------------------------------------------------------------------------
def test_save_without_edits_changes_no_byte(every_slot, savedata, backups):
    """B1: open, save without edits into a new folder, open again."""
    slot = os.path.basename(every_slot)
    original = codec.SaveFile(every_slot)
    shutil.copytree(every_slot, savedata / slot)
    r = core.open_slot(str(savedata), slot)
    for target in (slot, 'RosterCustom14'):
        done = r.save(slot=target, backups=backups)
        assert done['changed_tables'] == [] and done['slot'] == target
        db = sound(savedata / target)
        assert db == original.db                        # every table byte for byte, CRCs and trailer too
        for part in ('DATA',) + (('INDEX', 'NAME') if target == slot else ()):
            assert (savedata / target / part).read_bytes() == open(os.path.join(every_slot, part), 'rb').read()
        assert (savedata / target / 'NAME').read_bytes() == target.encode()
        again = core.open_slot(str(savedata), target)
        assert again.slot == target and not again.dirty
    assert b'RosterCustom14\0' in (savedata / 'RosterCustom14' / 'sce_sys' / 'param.sfo').read_bytes()


def test_the_game_s_own_numbers_are_reproduced(every_slot):
    """CRCs, CRCValue's eight table values, and an LZ4 payload the game's reader would take."""
    save = codec.SaveFile(every_slot)
    assert codec.bad_crcs(save.db) == [] == verify_crc.check(save.db)
    assert codec.bad_values(save.db, save.meta) == []
    value = codec.META_CRC.search(save.meta)[2]
    assert [value[6 * i:6 * i + 6] for i in range(1, 9)] == [nhlsave.compute_table_crc_segment(bytearray(save.db), t)
                                                            for t in codec.CRC_TABLES]
    assert nhlsave.lz4_unpack(codec.pack(save.db)) == save.db


def test_rows_past_a_table_s_count_are_nobody(real_slot):
    save = codec.SaveFile(real_slot)
    for tag, t in edb.load_by_tag(save.db).items():
        assert t.n == codec.tables(save.db)[tag].count <= t.cap
