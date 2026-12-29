"""Changing a Franchise copy and putting it into a free slot, on made-up saves only.

The bytes, clubs, people and dates are invented. Real saves are never used here.
"""
import os
import pathlib
import struct

import pytest

from nhl24_core import codec
from nhl24_core import franchise
from nhl24_core import slots
from nhl24_core.errors import SaveError
from tests.core24 import test_franchise as tf


def make_fr(tmp_path, players=None, name='save'):
    folder = tf.build_save(tmp_path / name, record_stream=tf.make_record_stream(players))
    return folder, franchise.open_folder(folder)


def edited_args(index=0, years=5, amount=5_250_000, rights=7):
    return {'index': index, 'years': years, 'amount': amount, 'rights': rights}


def test_edit_fields_offsets_and_only_wanted_bytes_differ(tmp_path):
    folder, fr = make_fr(tmp_path)
    old_data = (folder / 'DATA').read_bytes()
    old_index = (folder / 'INDEX').read_bytes()
    rec_frame = fr.packed.inner[fr.roles['records']]
    positions = franchise._record_positions(rec_frame.decoded)
    p = positions[0]
    base = p + 0x41
    edit = edited_args()

    index, data, report = franchise.pack_edits(fr, [edit])
    assert (old_index, old_data) == fr.raw

    new_packed = franchise.unpack(data, index)
    new_stream = new_packed.inner[fr.roles['records']].decoded
    assert len(new_stream) == len(rec_frame.decoded)
    diffs = [i for i, (a, b) in enumerate(zip(rec_frame.decoded, new_stream)) if a != b]
    expected = {base + 87, base + 88, base + 238, base + 336}
    assert set(diffs) <= expected
    assert struct.unpack_from('<H', new_stream, base + 87)[0] == 1050
    assert new_stream[base + 238] == 5
    assert struct.unpack_from('<b', new_stream, base + 336)[0] == 6

    # Every other inner stream is byte-identical and the DB checks are still right.
    old_inner = fr.packed.inner
    new_inner = new_packed.inner
    assert len(new_inner) == len(old_inner)
    for old, new in zip(old_inner, new_inner):
        assert (old.flg, old.bd, old.block_size) == (new.flg, new.bd, new.block_size)
        if old is rec_frame:
            assert new.decoded == new_stream
        else:
            assert new.decoded == old.decoded
            assert new.raw == old.raw
        if new.decoded.startswith(b'DB\0\x08'):
            assert codec.bad_crcs(new.decoded) == []

    # The only logical record whose payload changed is the Franchise record.
    old_entries = codec.parse(old_index, old_data)
    new_entries = codec.parse(index, data)
    assert [e.name for e in new_entries] == [e.name for e in old_entries]
    for old, new in zip(old_entries, new_entries):
        assert old.extra == new.extra and old.stamp == new.stamp and old.unset == new.unset
        if old.name.startswith('BeAGM'):
            assert new.payload != old.payload
        else:
            assert new.payload == old.payload and new.start == old.start

    # Reading the new copy back gives the changed values and leaves the huge majority alone.
    out = tmp_path / 'copy'
    out.mkdir()
    (out / 'DATA').write_bytes(data)
    (out / 'INDEX').write_bytes(index)
    changed = franchise.open_folder(out)
    assert changed.season_date == fr.season_date and len(changed.players) == len(fr.players)
    assert changed.players[0].contract_years == franchise.Fact(5, 'likely')
    assert changed.players[0].contract_amount == franchise.Fact(5_250_000, 'likely')
    assert changed.players[0].rights.value.number == 7
    for old, new in zip(fr.players[1:], changed.players[1:]):
        assert new == old
    for field in ('first_name', 'last_name', 'name', 'club', 'age', 'overall', 'draft_year',
                  'draft_round', 'draft_pick', 'draft_club', 'id'):
        assert getattr(changed.players[0], field) == getattr(fr.players[0], field)
    assert report['edits'][0]['new'] == {'years': 5, 'amount': 5_250_000, 'rights': 7}
    # The source folder was never written.
    assert (folder / 'DATA').read_bytes() == old_data
    assert (folder / 'INDEX').read_bytes() == old_index


def test_amount_change_with_one_byte_changed_is_accepted(tmp_path):
    folder, fr = make_fr(tmp_path)
    player = fr.players[0]
    old_years = player.contract_years.value
    old_amount = player.contract_amount.value
    old_rights = player.rights.value.number
    for new_amount in (old_amount + 5_000, old_amount + 256 * 5_000):
        edit = {'index': 0, 'years': old_years, 'amount': new_amount, 'rights': old_rights}
        index, data, report = franchise.pack_edits(fr, [edit])
        assert report['bytes'] == 1
        assert report['edits'][0]['new']['amount'] == new_amount
        out = tmp_path / f'copy-{new_amount}'
        out.mkdir()
        (out / 'DATA').write_bytes(data)
        (out / 'INDEX').write_bytes(index)
        got = franchise.open_folder(out)
        assert got.players[0].contract_amount == franchise.Fact(new_amount, 'likely')
        assert got.players[0].contract_years == player.contract_years
        assert got.players[0].rights == player.rights
    assert (folder / 'DATA').read_bytes() == fr.raw[1]


def test_refuses_an_edit_with_the_same_values(tmp_path):
    folder, fr = make_fr(tmp_path)
    player = fr.players[0]
    args = {'index': 0, 'years': player.contract_years.value,
            'amount': player.contract_amount.value, 'rights': player.rights.value.number}
    for fn in (lambda: franchise.check_edit(fr, **args), lambda: franchise.pack_edits(fr, [args])):
        with pytest.raises(franchise.FranchiseError) as err:
            fn()
        assert 'same' in str(err.value).lower() and str(err.value).count('.') == 1


def test_verify_copy_accepts_the_packed_result_and_rejects_an_extra_byte(tmp_path):
    folder, fr = make_fr(tmp_path)
    edit = edited_args()
    packed = franchise.pack_edits(fr, [edit], 'BeAGM4')
    out = tmp_path / 'copy'
    out.mkdir()
    (out / 'DATA').write_bytes(packed[1])
    (out / 'INDEX').write_bytes(packed[0])
    (out / 'sce_sys').mkdir()
    (out / 'sce_sys' / 'param.sfo').write_bytes(tf.make_sfo('BeAGM4'))
    report = franchise.verify_copy(out, fr, [edit], packed)
    assert report['edits'][0]['index'] == 0

    bad = tmp_path / 'bad'
    bad.mkdir()
    data = bytearray(packed[1])
    data[-20] ^= 1
    (bad / 'DATA').write_bytes(bytes(data))
    (bad / 'INDEX').write_bytes(packed[0])
    (bad / 'sce_sys').mkdir()
    (bad / 'sce_sys' / 'param.sfo').write_bytes(tf.make_sfo('BeAGM4'))
    with pytest.raises(franchise.FranchiseError) as err:
        franchise.verify_copy(bad, fr, [edit], packed)
    assert str(err.value).endswith('.') and str(err.value).count('.') == 1

    wrong_sfo = tmp_path / 'wrong-sfo'
    wrong_sfo.mkdir()
    (wrong_sfo / 'DATA').write_bytes(packed[1])
    (wrong_sfo / 'INDEX').write_bytes(packed[0])
    (wrong_sfo / 'sce_sys').mkdir()
    (wrong_sfo / 'sce_sys' / 'param.sfo').write_bytes(tf.make_sfo('BeAGM4', 'Franchise Mode 9'))
    with pytest.raises(franchise.FranchiseError):
        franchise.verify_copy(wrong_sfo, fr, [edit], packed)


def test_refuses_amount_the_game_does_not_use_and_bad_years_or_rights(tmp_path):
    folder, fr = make_fr(tmp_path)
    before = {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()}
    bad_values = [
        dict(edited_args(), amount=1234),
        dict(edited_args(), amount=5001),
        dict(edited_args(), amount=-5000),
        dict(edited_args(), amount=65536 * 5000),
        dict(edited_args(), years=-1),
        dict(edited_args(), years=9),
        dict(edited_args(), years=256),
        dict(edited_args(), rights=0),
        dict(edited_args(), rights=33),
        dict(edited_args(), rights=-2),
    ]
    for edit in bad_values:
        with pytest.raises(franchise.FranchiseError) as err:
            franchise.pack_edits(fr, [edit])
        text = str(err.value)
        assert text.endswith('.') and text.count('.') == 1
    assert {p.name: p.read_bytes() for p in folder.iterdir() if p.is_file()} == before
    assert franchise.pack_edits(fr, [dict(edited_args(), years=0, amount=0, rights=None)])[2]['edits'][0]['new'] == \
        {'years': 0, 'amount': 0, 'rights': None}
    assert franchise.YEARS_MAX == 8
    assert franchise.pack_edits(fr, [dict(edited_args(), years=8)])[2]['edits'][0]['new']['years'] == 8
    with pytest.raises(franchise.FranchiseError) as err:
        franchise.pack_edits(fr, [dict(edited_args(), years=9)])
    assert str(err.value) == 'The contract years must be a whole number from 0 to 8.'


def test_refuses_player_whose_record_is_not_fully_understood(tmp_path):
    folder, fr = make_fr(tmp_path)
    # Delta in the made-up save has id -1: its record is not fully understood.
    delta = next(p for p in fr.players if p.last_name == 'Four')
    assert delta.id.how == 'unknown'
    with pytest.raises(franchise.FranchiseError) as err:
        franchise.pack_edits(fr, [edited_args(index=delta.index, rights=2)])
    assert 'not fully understood' in str(err.value).lower()

    # Echo has a rights byte outside -1..31: also not fully understood.
    echo = next(p for p in fr.players if p.last_name == 'Five')
    assert echo.rights.how == 'unknown'
    with pytest.raises(franchise.FranchiseError) as err:
        franchise.pack_edits(fr, [edited_args(index=echo.index, rights=2)])
    assert 'not fully understood' in str(err.value).lower()


def test_refuses_when_round_trip_gate_is_not_exact(tmp_path):
    folder, fr = make_fr(tmp_path)
    before = (folder / 'DATA').read_bytes(), (folder / 'INDEX').read_bytes()
    fr.raw = (b'not the index', b'not the data')
    with pytest.raises(franchise.FranchiseError) as err:
        franchise.pack_edits(fr, [edited_args()])
    assert 'byte' in str(err.value).lower()
    assert ((folder / 'DATA').read_bytes(), (folder / 'INDEX').read_bytes()) == before


@pytest.mark.parametrize('source_slot,is_backup,current_id', [('BeAGM2', False, -1), ('BeAGM15', True, 6)])
def test_pack_edits_writes_own_save_of_new_slot_keeping_json_layout(tmp_path, source_slot, is_backup, current_id):
    folder = tf.build_save(tmp_path / 'src', slot=source_slot,
                           metadata=tf.make_metadata(is_backup=is_backup, current_save_id=current_id, pretty=True),
                           file_info=tf.make_file_info(is_backup, pretty=True))
    fr = franchise.open_folder(folder)
    index, data, report = franchise.pack_edits(fr, [edited_args()], 'BeAGM4')
    assert report['slot'] == 'BeAGM4'
    out = tmp_path / 'copy'
    out.mkdir()
    (out / 'DATA').write_bytes(data)
    (out / 'INDEX').write_bytes(index)
    copy = franchise.open_folder(out)
    assert copy.slot == 'BeAGM4'
    entries = codec.parse(index, data)
    names = [e.name for e in entries]
    assert 'BeAGM4' in names and source_slot not in names
    info = next(e.payload for e in entries if e.name == '__SaveLoadFileInfo')
    meta = next(e.payload for e in entries if e.name == '__SaveLoadMetaData')
    assert info == b'{\n"IsBackup":false\n}'
    assert meta.decode() == (
        '{\n"TeamFullName":"Secret Club Name",\n"PlayerLastName":"Secret Meta Person",\n'
        '"CurrentSaveId":-1,\n"IsBackup":false,\n"SeasonYear":20240115,\n"UserName":"Secret User"\n}'
    )
    assert copy.players[0].contract_years == franchise.Fact(5, 'likely')


@pytest.mark.parametrize('current_id', [0, 1, 14])
def test_a_save_made_after_loading_is_an_own_save_and_can_be_copied(tmp_path, current_id):
    """NHL 24 writes the slot it loaded from as CurrentSaveId, no longer -1, when a loaded Franchise is saved."""
    folder = tf.build_save(tmp_path / 'src', slot='BeAGM0', metadata=tf.make_metadata(current_save_id=current_id),
                           file_info=tf.make_file_info(False))
    info = franchise.save_info(folder)
    assert (info['slot'], info['is_backup'], info['backup_of']) == ('BeAGM0', False, None)
    index, data, _report = franchise.pack_edits(franchise.open_folder(folder), [edited_args()], 'BeAGM4')
    meta = next(e.payload for e in codec.parse(index, data) if e.name == '__SaveLoadMetaData')
    assert b'"CurrentSaveId":-1' in meta


def loose_layout(folder, gap=0, tail=0, pieces=1):
    """Lay the same files out as NHL 24 does when it saves over a save: a gap, old bytes at the end, a file in pieces."""
    entries = codec.parse((folder / 'INDEX').read_bytes(), (folder / 'DATA').read_bytes())
    index, data = bytearray(), bytearray()
    for e in entries:
        blob = struct.pack('<I', len(e.payload)) + e.extra + e.stamp + e.payload
        cut = [0, len(blob)] if pieces == 1 or not e.name.startswith('BeAGM') else [0, 40, len(blob)]
        index += e.name.encode('ascii').ljust(codec.NAME_LEN, b'\0') + struct.pack('<QQ', len(cut) - 1, len(blob))
        for a, b in zip(cut, cut[1:]):
            data += b'\xee' * gap
            index += struct.pack('<QQ', len(data), len(data) + b - a) + e.unset
            data += blob[a:b]
    (folder / 'INDEX').write_bytes(bytes(index))
    (folder / 'DATA').write_bytes(bytes(data) + b'\xee' * tail)


@pytest.mark.parametrize('layout', [{'gap': 1}, {'tail': 565}, {'pieces': 2}, {'gap': 1, 'tail': 565, 'pieces': 2}])
def test_a_save_with_gaps_or_a_file_in_pieces_can_be_copied(tmp_path, layout):
    folder, tidy = make_fr(tmp_path)
    loose_layout(folder, **layout)
    before = (folder / 'INDEX').read_bytes(), (folder / 'DATA').read_bytes()
    assert before != tidy.raw
    fr = franchise.open_folder(folder)
    index, data, _report = franchise.pack_edits(fr, [edited_args()])
    # The copy is what the same save without gaps gives, and nothing else is lost or added.
    assert (index, data) == franchise.pack_edits(tidy, [edited_args()])[:2]
    assert ((folder / 'INDEX').read_bytes(), (folder / 'DATA').read_bytes()) == before


def make_source(root, slot='BeAGM0'):
    src = root / 'staged'
    (src / 'sce_sys').mkdir(parents=True)
    (src / 'DATA').write_bytes(b'new-data')
    (src / 'INDEX').write_bytes(b'new-index')
    (src / 'NAME').write_bytes(slot.encode())
    (src / 'sce_sys' / 'icon0.png').write_bytes(b'png')
    (src / 'sce_sys' / 'param.sfo').write_bytes(b'sfo')
    return src


def test_free_slot_and_copy_swap_leave_originals_and_refuse_when_full(tmp_path, monkeypatch):
    monkeypatch.setattr(slots, 'game_running', lambda: False)
    savedata = tmp_path / 'savedata'
    savedata.mkdir()
    (savedata / 'BeAGM2').mkdir()
    (savedata / 'BeAGM14').mkdir()
    assert slots.FRANCHISE_SLOTS == 15
    assert slots.free_franchise(savedata) == 'BeAGM0'

    src = make_source(tmp_path)
    seen = []
    target = slots.put_franchise_copy(src, savedata, 'BeAGM0', lambda folder: seen.append(folder))
    assert target == str(savedata / 'BeAGM0')
    assert pathlib.Path(target, 'DATA').read_bytes() == b'new-data'
    assert pathlib.Path(target, 'sce_sys', 'param.sfo').read_bytes() == b'sfo'
    assert len(seen) == 1 and pathlib.Path(seen[0]).name.startswith(slots.NEW + 'BeAGM0-')
    assert not list(savedata.glob(slots.NEW + '*'))
    assert sorted(p.name for p in savedata.iterdir()) == ['BeAGM0', 'BeAGM14', 'BeAGM2']

    # Refuse an occupied place and leave it untouched.
    was = (savedata / 'BeAGM0' / 'DATA').read_bytes()
    with pytest.raises(SaveError):
        slots.put_franchise_copy(src, savedata, 'BeAGM0', lambda folder: None)
    assert (savedata / 'BeAGM0' / 'DATA').read_bytes() == was

    # A failing verify puts nothing in the slot and leaves no temp folder.
    with pytest.raises(RuntimeError):
        slots.put_franchise_copy(src, savedata, 'BeAGM1', lambda folder: (_ for _ in ()).throw(RuntimeError('no')))
    assert not (savedata / 'BeAGM1').exists()
    assert not list(savedata.glob(slots.NEW + '*'))
    assert src.exists() and (src / 'DATA').read_bytes() == b'new-data'

    # Fill every remaining place: no free place and no write.
    for i in range(slots.FRANCHISE_SLOTS):
        p = savedata / f'BeAGM{i}'
        p.mkdir(exist_ok=True)
    assert slots.free_franchise(savedata) is None
    with pytest.raises(SaveError):
        slots.put_franchise_copy(src, savedata, 'BeAGM0', lambda folder: None)
    # Freeing one place gives the lowest free name back.
    os.rmdir(savedata / 'BeAGM3')
    assert slots.free_franchise(savedata) == 'BeAGM3'


def test_backup_slots_15_and_up_are_never_free_or_written(tmp_path, monkeypatch):
    monkeypatch.setattr(slots, 'game_running', lambda: False)
    savedata = tmp_path / 'savedata'
    savedata.mkdir()
    for name in ('BeAGM15', 'BeAGM16', 'BeAGM17'):
        (savedata / name).mkdir()
    assert slots.FRANCHISE_SLOTS == 15
    assert slots.free_franchise(savedata) == 'BeAGM0'
    for i in range(15):
        (savedata / f'BeAGM{i}').mkdir(exist_ok=True)
    assert slots.free_franchise(savedata) is None
    src = make_source(tmp_path)
    for bad in ('BeAGM15', 'BeAGM16'):
        with pytest.raises(SaveError) as err:
            slots.put_franchise_copy(src, savedata, bad, lambda folder: None)
        assert 'BeAGM0 to BeAGM14' in str(err.value)


def test_copy_write_refuses_while_the_game_runs(tmp_path, monkeypatch):
    monkeypatch.setattr(slots, 'game_running', lambda: True)
    savedata = tmp_path / 'savedata'
    savedata.mkdir()
    src = make_source(tmp_path)
    with pytest.raises(SaveError):
        slots.put_franchise_copy(src, savedata, 'BeAGM0', lambda folder: None)
    assert list(savedata.iterdir()) == []
    assert src.exists()
