"""The Franchise save reader and packer, on made-up saves only.

Every byte here is invented: the club names, people, dates, database tags and numbers have no
relation to a real NHL 24 save.
"""
import datetime
import importlib.util
import json
import pathlib
import struct
import sys

import pytest
import xxhash

from nhl24_core import codec
from nhl24_core import franchise
from nhl24_core.errors import CoreError

TOOL = pathlib.Path(__file__).resolve().parents[2] / 'tools' / 'franchise_outline.py'


# --- invented LZ4 frames and database ---------------------------------------------------------------
LZ4_MAGIC = b'\x04\x22\x4d\x18'


def stored_frame(data, block_size=65536):
    """A standard independent LZ4 frame with uncompressed blocks and a content checksum."""
    flg, bd = 0x64, 0x40
    descriptor = bytes((flg, bd))
    out = bytearray(LZ4_MAGIC + descriptor + bytes(((xxhash.xxh32(descriptor).intdigest() >> 8) & 0xFF,)))
    for start in range(0, len(data), block_size):
        block = data[start:start + block_size]
        out += struct.pack('<I', len(block) | 0x80000000) + block
    out += b'\0\0\0\0' + struct.pack('<I', xxhash.xxh32(data).intdigest())
    return bytes(out)


def _text(value, size):
    raw = value.encode('utf-8')
    assert len(raw) < size
    return raw + b'\0' + bytes(size - len(raw) - 1)


def _table_bytes(tag, row_size, cap, rows, fields, pad=0, high_count_bytes=False):
    directory = bytearray()
    body = bytearray()
    nf = len(fields)
    assert 0 < nf <= 255
    head = struct.pack('<4I', 0, 6, row_size, row_size * 8 - 1)
    head += struct.pack('<IHHIIII', 0, cap, len(rows), 0, nf, 0, 0)
    if high_count_bytes:
        head = bytearray(head)
        head[28:32] = bytes((nf, 0x02, 0, 0))        # upper bytes are not a field count
        head = bytes(head)
    desc = b''.join(struct.pack('<II4sI', kind, bit, name.encode('ascii'), bits)
                    for name, kind, bit, bits in fields)
    padded = b''.join(rows).ljust(cap * row_size, b'\0')
    block = head + desc + padded + bytes(pad)
    assert len(block) == 40 + 16 * nf + cap * row_size + pad
    return block


def make_db(tables, *, corrupt_crc=False):
    """{tag: (row_size, cap, rows, fields, pad, high_count_bytes)} -> DB08 bytes."""
    n = len(tables)
    directory = bytearray()
    body = bytearray()
    for tag, (row_size, cap, rows, fields, pad, high) in tables.items():
        directory += struct.pack('<4sI', tag.encode('ascii'), len(body))
        body += _table_bytes(tag, row_size, cap, rows, fields, pad, high)
    body += bytes(4)                                 # the last table's data CRC slot
    db = bytearray(b'DB\0\x08' + struct.pack('<IIII', 0, 0, 0, n) + bytes(4) + directory + body)
    struct.pack_into('<I', db, 8, len(db))
    for _name, at, (a, b) in codec._crc_places(db):
        struct.pack_into('<I', db, at, codec.crc(db[a:b]))
    if corrupt_crc:
        db[codec._crc_places(db)[0][1]] ^= 1          # the database header CRC
    return bytes(db)


def make_club_table():
    # Row 0 has vfEq 0, row i has vfEq i; the row field starts at bit 2568 (byte 321).
    rows = []
    for i in range(128):
        rec = bytearray(500)
        rec[0:40] = _text(f'Fake City {i}', 40)
        rec[266:306] = _text(f'Fake Club {i}', 40)
        rec[306:318] = _text(f'F{i}', 12)
        rec[320:328] = struct.pack('<Q', i << 8)
        rows.append(bytes(rec))
    fields = [('bhQD', 0, 0, 320), ('cXHn', 0, 2128, 320), ('xsnn', 0, 2448, 96), ('vfEq', 3, 2568, 8)]
    return (500, 128, rows, fields, 0, False)


def make_roster_table(rows, deleted=()):
    fields = [('XSWT', 3, 0, 16), ('dXSB', 3, 16, 8), ('sVRt', 3, 24, 4), ('QgFs', 3, 28, 4),
              ('toWX', 3, 32, 18)]
    packed = []
    for record_index, club_code in rows:
        value = record_index | (club_code << 16) | (1 << 24) | (1 << 28) | (index_club_order(record_index) << 32)
        packed.append(struct.pack('<Q', value)[:20].ljust(20, b'\0'))
    for record_index, club_code in deleted:
        value = record_index | (club_code << 16) | (1 << 24) | (1 << 28) | (index_club_order(record_index) << 32)
        row = bytearray(struct.pack('<Q', value)[:20].ljust(20, b'\0'))
        row[19] |= 0x80                     # deletion marker is bit row_size*8 - 1
        packed.append(bytes(row))
    return (20, max(4, len(packed) + 2), packed, fields, 0, True)


def index_club_order(i):
    return i


PLAYERS = [
    dict(first='Alpha', last='One', city='Fake Town', id=1001, born=(2002, 5, 10), overall=84,
         salary=800, years=3, pick=5, round=1, draft_club=3, draft_year=120, rights=2),
    dict(first='Beta', last='Two', city='Fake Town', id=1002, born=(2000, 1, 2), overall=77,
         salary=500, years=2, pick=40, round=2, draft_club=0, draft_year=119, rights=0),
    dict(first='Gamma', last='Three', city='Fake Town', id=1003, born=(2004, 12, 31), overall=62,
         salary=160, years=1, pick=0, round=0, draft_club=255, draft_year=124, rights=-1),
    dict(first='Delta', last='Four', city='Fake Town', id=-1, k1=-1, k3=0, born=None, overall=0,
         salary=155, years=0, pick=0, round=0, draft_club=255, draft_year=255, rights=-1),
    dict(first='Echo', last='Five', city='Fake Town', id=1004, born=(2003, 9, 15), overall=71,
         salary=700, years=2, pick=101, round=4, draft_club=255, draft_year=121, rights=127),
]


def make_record_stream(players=None):
    players = PLAYERS if players is None else players
    rec_size = 512
    records = []
    for spec in players:
        rec = bytearray(rec_size)
        rec[0:40] = _text(spec.get('city', ''), 40)
        rec[0x28:0x41] = _text(spec['first'], 25)
        rec[0x41:0x5A] = _text(spec['last'], 25)
        rec[0x5A:0x73] = _text(spec.get('nickname', ''), 25)
        struct.pack_into('<iii', rec, 0x74, spec.get('k1', -1), spec.get('id', -1), spec.get('k3', -1))
        rec[0x15F] = spec.get('flag', 0)
        born = spec.get('born')
        if born:
            year, month, day = born
            rec[298] = day - 1
            rec[299] = month - 1
            rec[301] = year - 1900
        else:
            rec[298] = 40                       # invalid day -> unknown age
            rec[299] = 20
            rec[301] = 20
        struct.pack_into('<H', rec, 156, spec.get('pick', 0))
        rec[308] = spec.get('round', 0)
        rec[309] = spec.get('draft_club', 255)
        rec[310] = spec.get('draft_year', 255)
        struct.pack_into('<H', rec, 152, spec.get('salary', 155))
        rec[303] = spec.get('years', 0)
        struct.pack_into('<b', rec, 401, spec.get('rights', -1))
        overall = spec.get('overall', 50)
        rec[423] = overall
        rec[465] = overall
        rec[502] = overall
        records.append(bytes(rec))
    header = bytearray(8)
    body = b''.join(records)
    struct.pack_into('<II', header, 0, 8 + len(body) - 4, len(players))
    return bytes(header) + body


def make_db_for_test(*, corrupt_crc=False, include_roles=True, include_clubs=True,
                     include_roster=True, duplicate_clubs=False, duplicate_roster=False):
    tables = {}
    tables['ZZZZ'] = (4, 2, [struct.pack('<I', 7)], [('vfEq', 3, 0, 8), ('othr', 3, 8, 8)], 16, True)
    if include_roles:
        if include_clubs:
            tables['CLUB'] = make_club_table()
        if include_roster:
            tables['ROWS'] = make_roster_table([(0, 5), (1, 0)])
        if include_clubs and duplicate_clubs:
            tables['CLU2'] = make_club_table()
        if include_roster and duplicate_roster:
            tables['ROW2'] = make_roster_table([(0, 5), (1, 0)])
    return make_db(tables, corrupt_crc=corrupt_crc)


def make_metadata(season=20240115):
    return json.dumps({
        'TeamFullName': 'Secret Club Name',
        'PlayerLastName': 'Secret Meta Person',
        'CurrentSaveId': -1,
        'IsBackup': False,
        'SeasonYear': season,
        'UserName': 'Secret User',
    }, separators=(',', ':')).encode('utf-8')


def build_save(folder, *, slot='BeAGM7', db=None, record_stream=None, metadata=None,
               extra_entries=True, beagm_first=False, duplicate_db=False, duplicate_records=False,
               corrupt_outer=False, corrupt_index=False, include_db=True, include_records=True,
               include_metadata=True, gaps=True, junk_frames=True, bad_inner=False):
    folder = pathlib.Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    db = make_db_for_test() if db is None else db
    record_stream = make_record_stream() if record_stream is None else record_stream
    metadata = make_metadata() if metadata is None else metadata
    frames = []
    if junk_frames:
        frames.append(b'\x11\x22\x33\x44' * 8)
    if include_records:
        frames.append(record_stream)
    if include_db:
        frames.append(db)
    if duplicate_records:
        frames.append(record_stream)
    if duplicate_db:
        frames.append(db)
    if junk_frames:
        frames.append(b'\x55\x66\x77\x88' * 3)
    chunks = [b'\xCC']
    for i, frame in enumerate(frames):
        if i and gaps:
            chunks.append(b'\x7F' * i)
        chunks.append(stored_frame(frame))
    if bad_inner:
        chunks.append(LZ4_MAGIC + b'\x00\x00\x00\x00')
    chunks.append(b'\xFE\xED\xFA\xCE\x00')
    outer_decoded = b''.join(chunks)
    outer_raw = stored_frame(outer_decoded)
    if corrupt_outer:
        b = bytearray(outer_raw)
        b[12] ^= 0xFF
        outer_raw = bytes(b)
    payload = b'\x01' + outer_raw + struct.pack('<I', len(outer_decoded))
    entries = []
    if extra_entries:
        entries.append(codec.Entry('__SaveLoadFileInfo', bytes(4), b'fake1234', b'{"IsBackup":false}', bytes(16), 0))
        if include_metadata:
            entries.append(codec.Entry('__SaveLoadMetaData', bytes(4), b'fake1234', metadata, bytes(16), 10))
        entries.append(codec.Entry('__SaveloadVer', bytes(4), b'fake1234', b'\0' * 8 + b'9.99' + b'\0' * 60, bytes(16), 20))
    beagm = codec.Entry(slot, bytes(4), b'fake1234', payload, bytes(16), 30)
    if beagm_first:
        entries.insert(0, beagm)
    else:
        entries.append(beagm)
    index, data = codec.build(entries)
    if corrupt_index:
        index = bytearray(index)
        index[32:40] = struct.pack('<QQ', 0, 0)      # a file with zero pieces
        index = bytes(index)
    (folder / 'DATA').write_bytes(data)
    (folder / 'INDEX').write_bytes(index)
    (folder / 'NAME').write_text(slot)
    return folder


def assert_one_sentence(exc):
    text = str(exc)
    assert isinstance(exc, CoreError) and isinstance(exc, franchise.FranchiseError)
    assert text.endswith('.')
    assert text.count('.') == 1, text
    assert '\n' not in text


# --- tests -------------------------------------------------------------------------------------------
def test_reads_clubs_players_and_season_date(tmp_path):
    folder = build_save(tmp_path / 'save')
    fr = franchise.open_folder(folder)
    assert fr.season_date == datetime.date(2024, 1, 15)
    assert fr.slot == 'BeAGM7'
    assert len(fr.clubs) == 128
    assert fr.clubs[0].number == 1 and fr.clubs[0].name == 'Fake Club 0'
    assert fr.clubs[0].city == 'Fake City 0' and fr.clubs[0].short == 'F0'
    assert fr.clubs[5].number == 6 and fr.clubs[5].name == 'Fake Club 5'
    assert len(fr.players) == len(PLAYERS)

    p = fr.players[0]
    assert p.first_name == 'Alpha' and p.last_name == 'One'
    assert p.name == franchise.Fact('Alpha One', 'sure')
    assert fr.date == fr.season_date and fr.clubs[3].code == 3
    assert p.club.value is fr.clubs[5] and p.club.how == 'sure'
    assert p.age == franchise.Fact(21, 'sure')
    assert p.overall == franchise.Fact(84, 'likely')
    assert p.contract_years == franchise.Fact(3, 'likely')
    assert p.contract_amount == franchise.Fact(4_000_000, 'likely')
    assert p.draft_year == franchise.Fact(2020, 'sure')
    assert p.draft_round == franchise.Fact(1, 'sure')
    assert p.draft_pick == franchise.Fact(5, 'sure')
    assert p.draft_club.value is fr.clubs[3] and p.draft_club.how == 'sure'
    assert p.rights.value is fr.clubs[2] and p.rights.how == 'likely'
    assert p.id == franchise.Fact(1001, 'sure')

    p = fr.players[1]
    assert p.club.value is fr.clubs[0]
    assert p.rights.value is fr.clubs[0]
    assert p.age == franchise.Fact(24, 'sure')
    assert p.draft_club.value is fr.clubs[0]
    assert p.name == franchise.Fact('Beta Two', 'sure')


def test_every_fact_carries_how_it_is_known(tmp_path):
    fr = franchise.open_folder(build_save(tmp_path / 'save'))
    for p in fr.players:
        for attr in ('name', 'club', 'age', 'overall', 'contract_years', 'contract_amount', 'draft_year',
                     'draft_round', 'draft_pick', 'draft_club', 'rights', 'id'):
            fact = getattr(p, attr)
            assert isinstance(fact, franchise.Fact)
            assert fact.how in ('sure', 'likely', 'unknown')
            if fact.how == 'unknown':
                assert fact.value is None
            else:
                assert fact.value is not None

    unknown_club = fr.players[2]
    assert unknown_club.club == franchise.Fact(None, 'unknown')
    assert unknown_club.rights == franchise.Fact(None, 'unknown')
    assert unknown_club.draft_year.how == unknown_club.draft_round.how == 'unknown'
    assert unknown_club.draft_pick.how == unknown_club.draft_club.how == 'unknown'
    assert unknown_club.draft_year.value is None
    assert unknown_club.age == franchise.Fact(19, 'sure')       # born 2004-12-31, season date 2024-01-15

    no_id = fr.players[3]
    assert no_id.id == franchise.Fact(None, 'unknown')
    assert no_id.age == franchise.Fact(None, 'unknown')
    assert no_id.overall == franchise.Fact(None, 'unknown')
    assert no_id.club.how == 'unknown'

    unknown_draft_club = fr.players[4]
    assert unknown_draft_club.draft_club == franchise.Fact(None, 'unknown')
    assert unknown_draft_club.draft_year == franchise.Fact(2021, 'sure')
    assert unknown_draft_club.draft_round == franchise.Fact(4, 'sure')
    assert unknown_draft_club.draft_pick == franchise.Fact(101, 'sure')
    assert unknown_draft_club.rights == franchise.Fact(None, 'unknown')


def test_tables_are_found_by_structure_though_names_tags_and_order_change(tmp_path):
    # Table order and tags differ, fields' upper count bytes are garbage, a table has trailing
    # padding before the next table, the INDEX has the Franchise record first, and the outer
    # stream has junk frames, gaps between every frame and a tail.
    folder = build_save(tmp_path / 'save', beagm_first=True)
    fr = franchise.open_folder(folder)
    assert len(fr.players) == len(PLAYERS)
    assert fr.players[0].club.value.name == 'Fake Club 5'
    assert fr.players[0].draft_club.value.name == 'Fake Club 3'
    # trailing padding after ZZZZ is covered by its data CRC (codec.tables finds the next table's
    # start, not rows + capacity * row size)
    db = fr.packed.inner[fr.packed.inner.index(next(f for f in fr.packed.inner if f.decoded.startswith(b'DB\0\x08')))].decoded
    tabs = codec.tables(db)
    assert codec.bad_crcs(db) == []
    assert tabs['ZZZZ'].fields == (('vfEq', 3, 0, 8), ('othr', 3, 8, 8))


def test_deleted_rows_are_skipped(tmp_path):
    # Real saves leave tombstones in the roster table; they must not become a player's club or
    # a duplicate. The header's last_bit marks a deleted row.
    db = make_db({
        'CLUB': make_club_table(),
        'ZZZZ': (4, 2, [struct.pack('<I', 7)], [('vfEq', 3, 0, 8), ('othr', 3, 8, 8)], 16, True),
        'ROWS': make_roster_table([(0, 5), (1, 0)], deleted=[(0, 7)]),
    })
    fr = franchise.open_folder(build_save(tmp_path / 'save', db=db))
    assert fr.players[0].club.value.name == 'Fake Club 5'
    assert fr.players[1].club.value.name == 'Fake Club 0'
    assert len([p for p in fr.players if p.club.how == 'sure']) == 2


def test_a_table_with_an_all_ones_deletion_flag_is_read_normally(tmp_path):
    db = bytearray(make_db_for_test())
    t = codec.tables(db)['ROWS']
    struct.pack_into('<I', db, t.start + 12, 0xFFFFFFFF)
    for _name, at, (a, b) in codec._crc_places(db):
        struct.pack_into('<I', db, at, codec.crc(db[a:b]))
    fr = franchise.open_folder(build_save(tmp_path / 'save', db=bytes(db)))
    assert fr.players[0].club.value.name == 'Fake Club 5'
    assert fr.players[1].club.value.name == 'Fake Club 0'


def test_a_future_birth_date_gives_unknown_age(tmp_path):
    players = [dict(p) for p in PLAYERS]
    players.append(dict(first='Future', last='Six', city='Fake Town', id=1005, born=(2030, 1, 1),
                        overall=60, salary=500, years=1, pick=0, round=0, draft_club=255,
                        draft_year=255, rights=-1))
    fr = franchise.open_folder(build_save(tmp_path / 'save', record_stream=make_record_stream(players)))
    assert len(fr.players) == 6
    assert fr.players[5].age == franchise.Fact(None, 'unknown')


def test_a_drafted_player_with_an_invalid_draft_year_keeps_round_pick_and_club(tmp_path):
    players = [dict(PLAYERS[0], draft_year=255)]
    db = make_db({'ZZZZ': (4, 2, [struct.pack('<I', 7)], [('vfEq', 3, 0, 8), ('othr', 3, 8, 8)], 16, True),
                  'CLUB': make_club_table(), 'ROWS': make_roster_table([(0, 3)])})
    fr = franchise.open_folder(build_save(tmp_path / 'save', db=db,
                                          record_stream=make_record_stream(players)))
    p = fr.players[0]
    assert p.draft_year == franchise.Fact(None, 'unknown')
    assert p.draft_round == franchise.Fact(1, 'sure')
    assert p.draft_pick == franchise.Fact(5, 'sure')
    assert p.draft_club.value is fr.clubs[3]


def test_round_trip_keeps_every_byte(tmp_path):
    folder = build_save(tmp_path / 'save')
    index = (folder / 'INDEX').read_bytes()
    data = (folder / 'DATA').read_bytes()
    fr = franchise.open_folder(folder)
    got_index, got_data = fr.pack()
    assert got_index == index
    assert got_data == data
    packed = franchise.unpack(data, index)
    assert franchise.pack(packed) == (index, data)
    # unpack and pack directly from the copied bytes twice
    assert franchise.unpack(*reversed(franchise.pack(packed))) is not packed


def test_pack_rebuilds_a_changed_stream_and_keeps_gaps(tmp_path):
    folder = build_save(tmp_path / 'save')
    fr = franchise.open_folder(folder)
    rec_frame = next(f for f in fr.packed.inner if not f.decoded.startswith(b'DB\0\x08') and b'Alpha' in f.decoded)
    changed = bytearray(rec_frame.decoded)
    old = b'Alpha'
    new = b'Omega'
    pos = changed.index(old)
    changed[pos:pos + len(old)] = new
    rec_frame.decoded = bytes(changed)
    index, data = fr.pack()
    assert data != (folder / 'DATA').read_bytes()
    other = tmp_path / 'changed'
    other.mkdir()
    (other / 'DATA').write_bytes(data)
    (other / 'INDEX').write_bytes(index)
    fr2 = franchise.open_folder(other)
    assert fr2.players[0].first_name == 'Omega'
    # the gaps and the tail of the outer stream are still there, around the new frame
    outer_before = fr.packed.outer.decoded
    outer_after = franchise.unpack(data, index).outer.decoded
    assert outer_after.startswith(b'\xCC')
    assert outer_after.endswith(b'\xFE\xED\xFA\xCE\x00')
    assert b'\x7F' in outer_after and b'\x11\x22\x33\x44' * 8 in outer_after


def test_outline_has_no_names_and_reports_roles(tmp_path, capsys):
    folder = build_save(tmp_path / 'save')
    spec = importlib.util.spec_from_file_location('franchise_outline', TOOL)
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    code = tool.main([str(folder)])
    out = capsys.readouterr().out
    assert code == 0
    assert '2024-01-15' in out
    assert 'DB08' in out and 'CRC' in out
    assert '128' in out and '5' in out
    for secret in ('Alpha', 'Omega', 'Secret', 'Fake Club', 'Fake City', 'One', 'Two'):
        assert secret not in out
    # damaged save: one sentence, no names, exit 1
    bad = build_save(tmp_path / 'bad', db=make_db_for_test(corrupt_crc=True))
    code = tool.main([str(bad)])
    out = capsys.readouterr().out.strip()
    assert code == 1 and out.endswith('.') and out.count('.') == 1
    assert 'Alpha' not in out and 'Secret' not in out


@pytest.mark.parametrize('case', [
    'missing_folder', 'missing_data', 'wrong_kind', 'no_metadata', 'bad_metadata_json',
    'bad_metadata_date', 'metadata_not_object', 'metadata_bool', 'metadata_text',
    'metadata_short', 'metadata_empty', 'no_beagm', 'two_beagm', 'bad_db_crc', 'no_db',
    'two_db', 'no_clubs', 'duplicate_clubs', 'no_roster', 'duplicate_roster',
    'no_records', 'two_records', 'record_count_mismatch', 'record_length_mismatch',
    'bad_inner_frame', 'bad_outer_frame', 'bad_index', 'missing_name_inside',
    'bad_db_structure', 'record_blank_name', 'record_bad_flag', 'record_bad_key',
])
def test_damaged_or_unknown_save_gives_one_plain_sentence(tmp_path, case):
    root = tmp_path / 'case'
    if case == 'missing_folder':
        folder = root
    elif case == 'missing_data':
        folder = build_save(root)
        (folder / 'DATA').unlink()
    elif case == 'wrong_kind':
        folder = build_save(root, slot='RosterCustom0')
    elif case == 'no_metadata':
        folder = build_save(root, include_metadata=False)
    elif case == 'bad_metadata_json':
        folder = build_save(root, metadata=b'{not json')
    elif case == 'bad_metadata_date':
        folder = build_save(root, metadata=make_metadata(20241340))
    elif case == 'metadata_not_object':
        folder = build_save(root, metadata=b'[]')
    elif case == 'metadata_bool':
        folder = build_save(root, metadata=json.dumps({'SeasonYear': True}).encode())
    elif case == 'metadata_text':
        folder = build_save(root, metadata=json.dumps({'SeasonYear': '20240115'}).encode())
    elif case == 'metadata_short':
        folder = build_save(root, metadata=json.dumps({'SeasonYear': 2024011}).encode())
    elif case == 'metadata_empty':
        folder = build_save(root, metadata=b'{}')
    elif case == 'no_beagm':
        folder = build_save(root, slot='RosterCustom4')
    elif case == 'two_beagm':
        folder = build_save(root)
        # add a second BeAGM file (valid length) by rebuilding INDEX/DATA with codec
        index = (folder / 'INDEX').read_bytes()
        data = (folder / 'DATA').read_bytes()
        entries = codec.parse(index, data)
        entries.append(codec.Entry('BeAGM8', entries[-1].extra, entries[-1].stamp, entries[-1].payload,
                                   entries[-1].unset, entries[-1].start + 1))
        index, data = codec.build(entries)
        (folder / 'INDEX').write_bytes(index)
        (folder / 'DATA').write_bytes(data)
    elif case == 'bad_db_crc':
        folder = build_save(root, db=make_db_for_test(corrupt_crc=True))
    elif case == 'no_db':
        folder = build_save(root, include_db=False)
    elif case == 'two_db':
        folder = build_save(root, duplicate_db=True)
    elif case == 'no_clubs':
        folder = build_save(root, db=make_db_for_test(include_clubs=False))
    elif case == 'duplicate_clubs':
        folder = build_save(root, db=make_db_for_test(duplicate_clubs=True))
    elif case == 'no_roster':
        folder = build_save(root, db=make_db_for_test(include_roster=False))
    elif case == 'duplicate_roster':
        folder = build_save(root, db=make_db_for_test(duplicate_roster=True))
    elif case == 'no_records':
        folder = build_save(root, include_records=False)
    elif case == 'two_records':
        folder = build_save(root, duplicate_records=True)
    elif case == 'record_count_mismatch':
        stream = bytearray(make_record_stream())
        struct.pack_into('<I', stream, 4, len(PLAYERS) + 1)
        folder = build_save(root, record_stream=bytes(stream))
    elif case == 'record_length_mismatch':
        stream = bytearray(make_record_stream())
        struct.pack_into('<I', stream, 0, struct.unpack_from('<I', stream, 0)[0] + 1)
        folder = build_save(root, record_stream=bytes(stream))
    elif case == 'bad_inner_frame':
        folder = build_save(root, bad_inner=True)
    elif case == 'bad_db_structure':
        db = bytearray(make_db_for_test())
        struct.pack_into('<I', db, 0x10, 1000)
        folder = build_save(root, db=bytes(db))
    elif case == 'record_blank_name':
        players = [dict(p) for p in PLAYERS]
        players[2]['first'] = ''
        folder = build_save(root, record_stream=make_record_stream(players))
    elif case == 'record_bad_flag':
        stream = bytearray(make_record_stream())
        stream[8 + 0x15F] = 2
        folder = build_save(root, record_stream=bytes(stream))
    elif case == 'record_bad_key':
        stream = bytearray(make_record_stream())
        struct.pack_into('<i', stream, 8 + 0x74, 99_000_000)
        folder = build_save(root, record_stream=bytes(stream))
    elif case == 'bad_outer_frame':
        folder = build_save(root, corrupt_outer=True)
    elif case == 'bad_index':
        folder = build_save(root, corrupt_index=True)
    elif case == 'missing_name_inside':
        folder = build_save(root, include_records=False, include_db=False)
    with pytest.raises(franchise.FranchiseError) as err:
        franchise.open_folder(folder)
    assert_one_sentence(err.value)


def test_codec_field_count_uses_only_the_low_byte_and_next_table_crc_slot(tmp_path):
    folder = build_save(tmp_path / 'save')
    fr = franchise.open_folder(folder)
    stream = next(f.decoded for f in fr.packed.inner if f.decoded.startswith(b'DB\0\x08'))
    tabs = codec.tables(stream)
    assert len(tabs['ZZZZ'].fields) == 2            # upper count bytes are 0x02 0x00 0x00
    assert codec.bad_crcs(stream) == []
    # every table's data CRC lives at the next table's start (or len - 4 for the last)
    spans = []
    n = struct.unpack_from('<I', stream, 16)[0]
    base = 24 + 8 * n
    entries = sorted((struct.unpack_from('<4sI', stream, 24 + 8 * i) for i in range(n)), key=lambda e: e[1])
    ends = [base + offset for _tag, offset in entries][1:] + [len(stream) - 4]
    for (_tag, offset), end in zip(entries, ends):
        t = base + offset
        assert tabs[_tag.decode()].end == end
        assert struct.unpack_from('<I', stream, end)[0] == codec.crc(stream[t + 40:end])
