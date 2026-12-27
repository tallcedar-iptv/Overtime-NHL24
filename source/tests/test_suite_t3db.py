"""Suite roster database engine tests (T3DB): header/CRC cross-check with codec, fields, records,
save CRCs, CSV rules, five-DB copy, meta XML discovery, loose-file and in-game sources.
"""
import os
import pathlib
import struct
import uuid

import pytest

import fake_gen4b
from nhl24_core import codec
from overtime_roster.app import paths, suite_common, suite_engine, suite_gen4b, suite_legacy
from overtime_roster.app import suite_t3db as t3
from overtime_roster.app.suite_common import ORIG_SUFFIX, TMP_SUFFIX, SuiteError, guid_le_bytes

IDX_G = '11111111-2222-3333-4444-555555555555'


# --- synthetic fixtures -----------------------------------------------------------------------------------------------
def _field(short, kind, offset, bits):
    return {'short': short, 'type': int(kind), 'offset': int(offset), 'bits': int(bits)}


def _table(tag, fields, rows=(), cap=4, row_size=None, used=None):
    if row_size is None:
        max_end = max([0] + [f['offset'] + f['bits'] for f in fields])
        row_size = max(1, (max_end + 7) // 8)
    padded = []
    for r in rows:
        b = bytearray(row_size)
        b[:min(len(r), row_size)] = bytes(r)[:row_size]
        padded.append(bytes(b))
    if used is None:
        used = len(padded)
    if used > cap or len(padded) > cap:
        raise ValueError('too many fixture rows')
    padded += [b'\x00' * row_size] * (cap - len(padded))
    return {'tag': tag, 'cap': cap, 'row_size': row_size, 'fields': fields,
            'rows': padded, 'used': used}


def _db_bytes(specs):
    """Build a valid T3DB with codec-compatible layout and CRCs."""
    specs = list(specs)
    n = len(specs)
    body = bytearray()
    directory = bytearray()
    for spec in specs:
        if not body:
            body += bytes(4)  # directory CRC stands at base before the first table
        directory += struct.pack('<4sI', spec['tag'].encode('latin1')[:4].ljust(4, b'\0'),
                                 len(body) if spec is not specs[0] else 4)
        row_size = spec['row_size']
        count = spec.get('used', len(spec['rows']))
        t = struct.pack('<4I', 0, 6, row_size, row_size * 8 - 1)
        t += struct.pack('<IHHIIII', 0, spec['cap'], count, 0, len(spec['fields']), 0, 0)
        for f in spec['fields']:
            t += struct.pack('<II4sI', f['type'], f['offset'], f['short'].encode('latin1')[:4].ljust(4, b'\0'),
                             f['bits'])
        rows = b''.join(spec['rows'])[:spec['cap'] * row_size]
        rows = rows.ljust(spec['cap'] * row_size, b'\x00')
        body += t + rows + bytes(4)
    db = bytearray(b'DB\x00\x08' + struct.pack('<IIII', 0, 0, 0, n) + bytes(4) + directory + body)
    struct.pack_into('<I', db, 8, len(db))
    for _name, at, (a, b) in codec._crc_places(db):
        struct.pack_into('<I', db, at, codec.crc(db[a:b]))
    assert codec.bad_crcs(bytes(db)) == []
    return bytes(db)


def _int_row(value, extra=b''):
    return struct.pack('<I', value) + extra


def _sample_db(spec=None):
    """One int table (16-bit int + 8-bit int) and one string table."""
    if spec is not None:
        return _db_bytes(spec)
    int_fields = [_field('vfEq', 3, 0, 16), _field('ykFq', 3, 16, 8)]
    str_fields = [_field('txSt', 0, 0, 64), _field('rxSv', 0, 64, 32)]
    rows_int = [bytes([1, 0, 10, 0, 0, 0]) + b'\x00' * 0, bytes([2, 0, 20, 0, 0, 0])]
    # Build 4-byte row size: int table row_size 4 (16+8 bits = 3 bytes -> row_size 4)
    int_rows = [struct.pack('<I', 1 | (10 << 16)), struct.pack('<I', 2 | (20 << 16))]
    # string table row_size = 12 (64+32 bits)
    def srow(a, b):
        return a.encode('utf-8').ljust(8, b'\0') + b.encode('utf-8').ljust(4, b'\0')
    str_rows = [srow('hello', 'ab'), srow('world', 'cd')]
    return _db_bytes([
        _table('AAAA', int_fields, int_rows, cap=4, row_size=4, used=2),
        _table('BBBB', str_fields, str_rows, cap=4, row_size=12, used=2),
    ])


def _meta_xml():
    return '''<?xml version="1.0" encoding="utf-8"?>
<meta>
  <table shortname="AAAA" name="players">
    <field shortname="vfEq" name="Player Id" rangelow="100"/>
    <field shortname="ykFq" name="Jersey" rangelow="-5"/>
  </table>
  <table shortname="BBBB" name="strings">
    <field shortname="txSt" name="First Name" rangelow="0"/>
    <field shortname="rxSv" name="Last Name" rangelow="0"/>
  </table>
</meta>'''


def _meta_dict():
    return t3.parse_meta(_meta_xml())


def _freeze_all_ui_meta(meta):
    """Meta for editable fields where rangelow is 0 except AAAA ints as pinned."""
    return meta


def _index_raw(records):
    n = len(records)
    base = 56 * n
    names = bytearray()
    offsets = []
    for rec in records:
        offsets.append(base + len(names))
        names += rec['name'].encode('ascii') + b'\0'
    raw = bytearray(base + len(names))
    raw[base:base + len(names)] = names
    for i, rec in enumerate(records):
        off = i * 56
        struct.pack_into('<q', raw, off, offsets[i])
        struct.pack_into('<q', raw, off + 8, 0)
        struct.pack_into('<q', raw, off + 16, 0)
        struct.pack_into('<q', raw, off + 24, 0)
        struct.pack_into('<q', raw, off + 32, len(rec['raw']))
        raw[off + 40:off + 56] = guid_le_bytes(rec['guid'])
    return bytes(raw)


def _legacy_root(tmp_path, name, files):
    records = []
    data_parts = []
    for i, (file_name, raw) in enumerate(files.items()):
        guid = str(uuid.UUID(int=0x2000 + i))
        raw = bytes(raw)
        records.append({'name': file_name, 'guid': guid, 'raw': raw})
        data_parts.append((guid, raw))
    idx_raw = _index_raw(records)
    parts = [(IDX_G, fake_gen4b.stored_blocks(idx_raw))]
    for guid, raw in data_parts:
        parts.append((guid, fake_gen4b.stored_blocks(raw)))
    cas = bytearray()
    chunks = []
    for guid, stored in parts:
        off = len(cas)
        cas.extend(stored)
        chunks.append({'guid': guid, 'patch': 0, 'catalog': 1, 'cas': 0,
                       'offset': off, 'size': len(stored)})
    toc = fake_gen4b.toc_bytes(chunks=chunks)
    root = fake_gen4b.build_root(tmp_path / name, update=True, patch_layer=True,
                                 data_toc=toc, data_cas=bytes(cas))
    return str(root)


def _facts(root):
    return {'root': str(root), 'shape_ok': True, 'title': 'CUSA37933', 'region': 'us',
            'version': '01.00', 'update': '01.60', 'product_code': 'CUSA37933',
            'game_region': 'us', 'has_update': True, 'patch_layer': True}


def _wk():
    return dict(facts_fn=_facts, processes=lambda: [], program_path=lambda pid: '')


# --- header / CRC / layout --------------------------------------------------------------------------------------------
def test_header_crc_and_layout_cross_check_with_codec():
    db = _sample_db()
    opened = t3.open_db(db)
    assert opened['bytes'] == db
    tabs_codec = codec.tables(db)
    tabs = {t['tag']: t for t in opened['tables']}
    assert set(tabs) == {'AAAA', 'BBBB'}
    assert codec.bad_crcs(db) == []
    assert db[:4] == b'DB\x00\x08'
    assert struct.unpack_from('<I', db, 8)[0] == len(db)
    assert struct.unpack_from('<I', db, 16)[0] == 2
    assert struct.unpack_from('<I', db, 20)[0] == codec.crc(db[:20])
    assert struct.unpack_from('<I', db, 24 + 16)[0] == codec.crc(db[24:40])
    for tag, ct in tabs_codec.items():
        t = tabs[tag]
        assert (t['start'], t['row_size'], t['capacity'], t['used'], t['rows'], t['end']) == \
               (ct.start, ct.row_size, ct.capacity, ct.count, ct.rows, ct.end)
        assert [tuple(f) for f in t['raw_fields']] == list(ct.fields)
        assert t['header_crc_at'] == ct.start + 36 and t['rows_crc_at'] == ct.end
    # field layout from meta
    info = t3.field_info(db, 'AAAA', _meta_dict())
    assert info == [
        {'name': 'Player Id', 'short': 'vfEq', 'type': 3, 'offset': 0, 'bits': 16,
         'readonly': False, 'rangelow': 100},
        {'name': 'Jersey', 'short': 'ykFq', 'type': 3, 'offset': 16, 'bits': 8,
         'readonly': False, 'rangelow': -5},
    ]
    # no meta: shortnames and rangelow 0
    info0 = t3.field_info(db, 'BBBB')
    assert [f['name'] for f in info0] == ['txSt', 'rxSv']
    assert all(f['rangelow'] == 0 and not f['readonly'] for f in info0)
    # tables_info helper carries names
    listed = t3.tables_info(db, _meta_dict())
    assert listed == [
        {'tag': 'AAAA', 'name': 'players', 'slots': 4, 'used': 2, 'field_count': 2},
        {'tag': 'BBBB', 'name': 'strings', 'slots': 4, 'used': 2, 'field_count': 2},
    ]


def test_open_db_plain_refusals_and_crc_validation():
    db = _sample_db()
    # Not a DB / short file
    for bad in (b'', b'NOPE', b'XX' + b'\0' * 40, b'DB\x00\x08' + b'\0' * 10):
        with pytest.raises(SuiteError) as err:
            t3.open_db(bad)
        assert str(err.value) == 'This is not a roster database file (no DB header).'
        assert err.value.code == 'db_header'
    # DB other version -> version message even before length/size checks
    with pytest.raises(SuiteError) as err:
        t3.open_db(b'DB\x00\x07' + b'\0' * 40)
    assert str(err.value) == 'This database version is not supported; Overtime reads DB version 8 (00 08).'
    assert err.value.code == 'db_version'
    # length field mismatch
    bad = bytearray(db)
    struct.pack_into('<I', bad, 8, len(db) + 1)
    with pytest.raises(SuiteError) as err:
        t3.open_db(bytes(bad))
    assert str(err.value) == 'This database is damaged (its length does not match the file).'
    # directory too large (N > 500)
    bad = bytearray(db)
    struct.pack_into('<I', bad, 16, 501)
    with pytest.raises(SuiteError) as err:
        t3.open_db(bytes(bad))
    assert str(err.value) == 'This database is damaged (its table directory is too large).'
    # header CRC corruption -> m11 CRC refusal
    bad = bytearray(db)
    bad[0x14] ^= 0xFF
    with pytest.raises(SuiteError) as err:
        t3.open_db(bytes(bad))
    assert str(err.value) == 'This database is damaged: its CRCs do not match.'
    assert err.value.code == 'db_crc'
    # table CRC corruption
    t = codec.tables(db)['AAAA']
    bad = bytearray(db)
    struct.pack_into('<I', bad, t.end, struct.unpack_from('<I', db, t.end)[0] ^ 1)
    with pytest.raises(SuiteError) as err:
        t3.open_db(bytes(bad))
    assert err.value.code == 'db_crc' and codec.bad_crcs(bytes(bad))
    # check_crcs=False still parses the damaged file
    assert t3.open_db(bytes(bad), check_crcs=False)['bytes'] == bytes(bad)
    # codec parser failure wrapped as plain damaged message
    bad = bytearray(db)
    # point table AAAA start far past the end of the file
    struct.pack_into('<I', bad, 24 + 4, len(db) + 1000)
    with pytest.raises(SuiteError) as err:
        t3.open_db(bytes(bad), check_crcs=False)
    assert str(err.value).startswith('This database is damaged: ')


# --- cells ------------------------------------------------------------------------------------------------------------
def test_get_set_int_string_range_alignment_and_readonly():
    db = _sample_db()
    meta = _meta_dict()
    buf = bytearray(db)
    # int with rangelow: stored raw 1 + rangelow 100 = 101
    assert t3.get_cell(db, 'AAAA', 0, 'Player Id', meta) == '101'
    assert t3.get_cell(db, 'AAAA', 0, 'vfEq', meta) == '101'
    assert t3.get_cell(db, 'AAAA', 1, 'Jersey', meta) == '15'   # raw 20 + (-5)
    t3.set_cell(buf, 'AAAA', 0, 'Player Id', '65635', meta)
    assert t3.get_cell(buf, 'AAAA', 0, 'vfEq', meta) == '65635'  # max raw 65535 + 100
    with pytest.raises(SuiteError) as err:
        t3.set_cell(buf, 'AAAA', 0, 'Player Id', '65636', meta)
    assert str(err.value) == 'That value does not fit the field Player Id (100 to 65635).'
    assert err.value.code == 'range'
    with pytest.raises(SuiteError) as err:
        t3.set_cell(buf, 'AAAA', 0, 'Jersey', '251', meta)
    assert str(err.value) == 'That value does not fit the field Jersey (-5 to 250).'
    # commas accepted, parse errors plain
    t3.set_cell(buf, 'AAAA', 0, 'vfEq', ' 1,234 ', meta)
    assert t3.get_cell(buf, 'AAAA', 0, 'vfEq', meta) == '1234'
    with pytest.raises(SuiteError) as err:
        t3.set_cell(buf, 'AAAA', 0, 'vfEq', 'nope', meta)
    assert 'not a whole number' in str(err.value)
    # row >= InUse refused by public set_cell, allowed by _write_cell only < capacity
    with pytest.raises(SuiteError) as err:
        t3.set_cell(buf, 'AAAA', 2, 'vfEq', '1', meta)
    assert str(err.value) == 'That row is not in use in table AAAA.'
    assert err.value.code == 'row'
    with pytest.raises(SuiteError) as err:
        t3.set_cell(buf, 'AAAA', 4, 'vfEq', '1', meta)
    assert err.value.code == 'row'
    t3._write_cell(buf, 'AAAA', 2, 'vfEq', '105', meta)
    assert t3.get_cell(buf, 'AAAA', 2, 'vfEq', meta) == '105'
    # active rows unchanged by writing slot 2 beyond InUse
    assert t3.open_db(bytes(buf), check_crcs=False)['tables'][0]['used'] == 2

    # string get/set and length
    assert t3.get_cell(db, 'BBBB', 0, 'First Name', meta) == 'hello'
    t3.set_cell(buf, 'BBBB', 0, 'First Name', 'abc', meta)
    assert t3.get_cell(buf, 'BBBB', 0, 'First Name', meta) == 'abc'
    with pytest.raises(SuiteError) as err:
        t3.set_cell(buf, 'BBBB', 0, 'First Name', '12345678', meta)
    assert str(err.value) == 'That text is too long for the field First Name (8 bytes at most).'
    assert err.value.code == 'string_long'
    # UTF-8 length counts bytes
    with pytest.raises(SuiteError) as err:
        t3.set_cell(buf, 'BBBB', 0, 'First Name', 'abcdefg\u00e9', meta)
    assert err.value.code == 'string_long'
    t3.set_cell(buf, 'BBBB', 0, 'Last Name', 'xyz', meta)
    assert t3.get_cell(buf, 'BBBB', 0, 'Last Name', meta) == 'xyz'
    # table/field missing
    with pytest.raises(SuiteError) as err:
        t3.get_cell(db, 'ZZZZ', 0, 'vfEq')
    assert str(err.value) == 'Table ZZZZ was not found in this database.'
    assert err.value.code == 'table'
    with pytest.raises(SuiteError) as err:
        t3.get_cell(db, 'AAAA', 0, 'missing')
    assert err.value.code == 'field'

    # unaligned string field and read-only other type
    weird = _db_bytes([_table('CCCC', [_field('unAl', 0, 3, 24)], [b'\x00' * 4], cap=2, row_size=4),
                       _table('DDDD', [_field('roFl', 1, 0, 16)], [b'\x12\x34\x00\x00'], cap=2, row_size=4)])
    wbuf = bytearray(weird)
    with pytest.raises(SuiteError) as err:
        t3.set_cell(wbuf, 'CCCC', 0, 'unAl', 'x')
    assert str(err.value) == 'The text field unAl is not byte-aligned, so Overtime cannot change it.'
    assert err.value.code == 'string_alignment'
    assert t3.get_cell(weird, 'DDDD', 0, 'roFl') == '0x1234'
    with pytest.raises(SuiteError) as err:
        t3.set_cell(wbuf, 'DDDD', 0, 'roFl', '0x1234')
    assert str(err.value) == 'Only integer and text fields can be edited. roFl is shown read-only.'
    assert err.value.code == 'readonly'
    assert t3.field_info(weird, 'DDDD') == [
        {'name': 'roFl', 'short': 'roFl', 'type': 1, 'offset': 0, 'bits': 16,
         'readonly': True, 'rangelow': 0}]


# --- records ----------------------------------------------------------------------------------------------------------
def test_insert_delete_record_and_copy_of_same_table_row_index():
    db = _sample_db()
    meta = _meta_dict()
    buf = bytearray(db)
    # insert copied row 0 at 0 (copy_of >= at): copied bytes read before the shift
    t3.set_cell(buf, 'AAAA', 0, 'vfEq', '1000', meta)
    t3.set_cell(buf, 'AAAA', 1, 'vfEq', '2000', meta)
    t3.insert_record(buf, 'AAAA', 0, copy_of=0)
    assert t3.open_db(bytes(buf), check_crcs=False)['tables'][0]['used'] == 3
    values = [t3.get_cell(buf, 'AAAA', i, 'vfEq', meta) for i in range(3)]
    assert values == ['1000', '1000', '2000']  # copied at 0; old row 0 moved to 1, never duplicated at 1
    # copy_of is a same-table row index, out of range refused
    with pytest.raises(SuiteError) as err:
        t3.insert_record(buf, 'AAAA', 0, copy_of=3)
    assert str(err.value) == 'That row is not in use in table AAAA.'
    # copy_of >= at mid table copies source once at at and shifts old rows
    buf = bytearray(db)
    t3.insert_record(buf, 'AAAA', 1, copy_of=1)   # copy row1 to slot1 (same row); used becomes 3
    # append zero-filled record
    t3.insert_record(buf, 'AAAA', 3)
    assert t3.open_db(bytes(buf), check_crcs=False)['tables'][0]['used'] == 4
    assert t3.get_cell(buf, 'AAAA', 3, 'vfEq', meta) == '100'
    # full
    with pytest.raises(SuiteError) as err:
        t3.insert_record(buf, 'AAAA', 0)
    assert str(err.value) == 'This database has no room for another record in table AAAA.'
    assert err.value.code == 'full'
    # delete mid shifts down and clears last slot
    t3.delete_record(buf, 'AAAA', 1)
    assert t3.open_db(bytes(buf), check_crcs=False)['tables'][0]['used'] == 3
    # last slot bytes are zeroed (set to nothing -> raw 0 + rangelow 0 for a no-meta int)
    raw = codec.tables(bytes(buf))['AAAA']
    last = raw.rows + 3 * raw.row_size
    assert bytes(buf[last:last + raw.row_size]) == b'\x00' * raw.row_size
    with pytest.raises(SuiteError) as err:
        t3.delete_record(buf, 'AAAA', 3)
    assert err.value.code == 'row'


def test_save_db_recomputes_crcs_and_detects_dirty_tables():
    db = _sample_db()
    meta = _meta_dict()
    buf = bytearray(db)
    t3.set_cell(buf, 'AAAA', 0, 'vfEq', '777', meta)
    out, touched = t3.save_db(buf, db)
    assert touched == ['AAAA']
    assert codec.bad_crcs(out) == []
    assert t3.open_db(out)['bytes'] == out
    assert t3.get_cell(out, 'AAAA', 0, 'vfEq', meta) == '777'
    assert t3.get_cell(out, 'AAAA', 1, 'vfEq', meta) == '102'
    # unchanged save touches nothing and equals original
    out2, touched2 = t3.save_db(out, out)
    assert touched2 == [] and out2 == out
    # length change refused
    with pytest.raises(SuiteError) as err:
        t3.save_db(out + b'\0', out)
    assert err.value.code == 'db_size'


# --- CSV --------------------------------------------------------------------------------------------------------------
def test_csv_dump_import_roundtrip_rules_and_trailing_zero(tmp_path):
    db = _sample_db()
    meta = _meta_dict()
    out_dir = tmp_path / 'csv'
    out_dir.mkdir()
    (out_dir / 'keep.txt').write_text('untouched', encoding='utf-8')
    res = t3.dump_csv(db, out_dir, meta)
    assert sorted(res['files']) == ['AAAA.csv', 'BBBB.csv']
    text = (out_dir / 'AAAA.csv').read_text(encoding='utf-8')
    lines = text.splitlines()
    assert lines[0] == '# overtime t3db csv 1'
    assert lines[1] == 'table=AAAA slots=4 valid=2 fields=vfEq,ykFq'
    assert lines[2] == 'Player Id,Jersey'
    assert lines[3] == '101,5'
    assert lines[4] == '102,15'
    assert lines[5] == '' or lines[5] in (',', '""')
    assert (out_dir / 'keep.txt').read_text(encoding='utf-8') == 'untouched'
    assert not list(out_dir.glob('*.ot24-tmp'))
    # dump to a missing folder leaves nothing
    with pytest.raises(SuiteError) as err:
        t3.dump_csv(db, tmp_path / 'missing', meta)
    assert str(err.value) == 'That folder is not there.'

    # roundtrip import after editing cells in CSV
    text2 = text.replace('table=AAAA slots=4 valid=2', 'table=AAAA slots=4 valid=3')
    text2 = text2.replace('101,5\n102,15\n,\n,\n', '101,5\n102,15\n555,20\n,\n')
    (out_dir / 'AAAA.csv').write_text(text2, encoding='utf-8')
    buf = bytearray(db)
    changed = t3.import_csv(buf, db, out_dir, meta)
    assert changed == 2
    assert t3.get_cell(buf, 'AAAA', 2, 'vfEq', meta) == '555'
    assert t3.get_cell(buf, 'AAAA', 2, 'ykFq', meta) == '20'
    assert t3.open_db(bytes(buf), check_crcs=False)['tables'][0]['used'] == 3
    # trailing slots [valid, capacity) zeroed
    tab = codec.tables(bytes(buf))['AAAA']
    zero = b'\x00' * tab.row_size
    for slot in range(3, 4):
        at = tab.rows + slot * tab.row_size
        assert bytes(buf[at:at + tab.row_size]) == zero

    # header valid mismatch: blank row inside valid
    bad = text.replace('table=AAAA slots=4 valid=2', 'table=AAAA slots=4 valid=3')
    (out_dir / 'AAAA.csv').write_text(bad, encoding='utf-8')
    before = bytes(buf)
    with pytest.raises(SuiteError) as err:
        t3.import_csv(buf, db, out_dir, meta)
    assert str(err.value) == ('The CSV folder does not match this database: the valid count for AAAA '
                              'does not match its non-blank rows.')
    assert err.value.code == 'csv_valid'
    assert bytes(buf) == before

    # header valid smaller than actual non-blank count -> same message
    (out_dir / 'AAAA.csv').write_text(
        text.replace('table=AAAA slots=4 valid=2', 'table=AAAA slots=4 valid=1'), encoding='utf-8')
    with pytest.raises(SuiteError) as err:
        t3.import_csv(buf, db, out_dir, meta)
    assert str(err.value) == ('The CSV folder does not match this database: the valid count for AAAA '
                              'does not match its non-blank rows.')

    # rows past valid that are not blank (valid matches leading non-blank rows)
    (out_dir / 'AAAA.csv').write_text(
        text.replace('101,5\n102,15\n,\n,\n', '101,5\n102,15\n,\n9,9\n'), encoding='utf-8')
    with pytest.raises(SuiteError) as err:
        t3.import_csv(buf, db, out_dir, meta)
    assert str(err.value) == 'The CSV folder has rows past its valid count that are not blank: AAAA.'
    assert err.value.code == 'csv_trailing'

    # slot mismatch / row count mismatch / fields mismatch
    (out_dir / 'AAAA.csv').write_text(
        text.replace('slots=4', 'slots=5'), encoding='utf-8')
    with pytest.raises(SuiteError) as err:
        t3.import_csv(buf, db, out_dir, meta)
    assert str(err.value).startswith('The CSV folder does not match this database: ')
    (out_dir / 'AAAA.csv').write_text(
        text.replace('fields=vfEq,ykFq', 'fields=vfEq,zzzz'), encoding='utf-8')
    with pytest.raises(SuiteError) as err:
        t3.import_csv(buf, db, out_dir, meta)
    assert str(err.value).startswith('The CSV folder does not match this database: ')
    (out_dir / 'AAAA.csv').write_text(
        text.replace('101,5\n102,15\n,\n,\n', '101,5\n102,15\n,\n'), encoding='utf-8')
    with pytest.raises(SuiteError) as err:
        t3.import_csv(buf, db, out_dir, meta)
    assert str(err.value).startswith('The CSV folder does not match this database: ')

    # readonly type change refused in CSV
    weird = _db_bytes([_table('DDDD', [_field('roFl', 1, 0, 16)], [b'\x12\x34\x00\x00'], cap=2, row_size=4)])
    wdir = tmp_path / 'wcsv'
    wdir.mkdir()
    t3.dump_csv(weird, wdir)
    assert (wdir / 'DDDD.csv').read_text(encoding='utf-8').splitlines()[3] == '0x1234'
    (wdir / 'DDDD.csv').write_text(
        (wdir / 'DDDD.csv').read_text(encoding='utf-8').replace('0x1234', '0x9999'), encoding='utf-8')
    wbuf = bytearray(weird)
    with pytest.raises(SuiteError) as err:
        t3.import_csv(wbuf, weird, wdir)
    assert str(err.value) == 'Only integer and text fields can be edited. roFl is shown read-only.'


# --- five database copy -----------------------------------------------------------------------------------------------
def _roster_db(meta=None, ids=((1, 'one'), (2, 'two')), cap=4):
    fields = [_field('idFl', 3, 0, 16), _field('name', 0, 32, 32)]
    rows = [struct.pack('<H', i) + b'\x00\x00' + n.encode().ljust(4, b'\x00') for i, n in ids]
    return _db_bytes([
        _table('pBio', fields, rows, cap=cap, row_size=8),
        _table('team', fields, rows[:1], cap=cap, row_size=8),
    ])


def _five_meta():
    return t3.parse_meta('''<meta>
      <table shortname="pBio" name="exhibitionplayerbiotable">
        <field shortname="idFl" name="Id"/>
        <field shortname="name" name="Name"/>
      </table>
      <table shortname="team" name="exhibitionteams">
        <field shortname="idFl" name="Id"/>
        <field shortname="name" name="Name"/>
      </table>
    </meta>''')


def test_copy_table_layout_capacity_in_use_and_roster_tables():
    src = _roster_db(ids=((1, 'one'), (2, 'two'), (3, 'thr'), (4, 'fou')))  # InUse 4
    dst = _roster_db(ids=((9, 'xxx'),), cap=4)                               # capacity 4
    out = t3.copy_table(src, dst, 'pBio')
    assert isinstance(out, bytearray)
    assert t3.open_db(bytes(out), check_crcs=False)['tables'][0]['used'] == 4
    assert t3.get_cell(out, 'pBio', 3, 'name') == 'fou'
    # dst unchanged input
    assert t3.open_db(dst, check_crcs=False)['tables'][0]['used'] == 1
    # capacity too small
    small = _roster_db(ids=((9, 'xxx'),), cap=2)
    with pytest.raises(SuiteError) as err:
        t3.copy_table(src, small, 'pBio')
    assert str(err.value) == 'This database has no room for another record in table pBio.'
    # layout mismatch: same tag, different fields
    other = _db_bytes([_table('pBio', [_field('id  ', 3, 0, 16)], [b'\x01\x00\x00\x00'], cap=4, row_size=4)])
    with pytest.raises(SuiteError) as err:
        t3.copy_table(src, other, 'pBio')
    assert str(err.value) == 'The five databases do not share the same layout for pBio; nothing was copied.'
    # missing tag one side
    with pytest.raises(SuiteError) as err:
        t3.copy_table(src, dst, 'nope')
    assert str(err.value) == 'The five databases do not share the same layout for nope; nothing was copied.'
    # copy_roster_tables resolves meta names
    meta = _five_meta()
    src2 = _roster_db(ids=((1, 'one'), (2, 'two')))
    dst2 = _roster_db(ids=((7, 'sev'),))
    new_dst, touched = t3.copy_roster_tables(src2, dst2, meta=meta)
    assert codec.bad_crcs(new_dst) == []
    t3.open_db(new_dst)
    assert [t3.get_cell(new_dst, tag, 0, 'idFl') for tag in ('pBio', 'team')] == ['1', '1']
    assert touched and set(touched) <= {'pBio', 'team'}


# --- in-game / legacy sources -----------------------------------------------------------------------------------------
def test_in_game_read_all_five_names_and_save_rollback(tmp_path, monkeypatch):
    db = _sample_db()
    meta = _meta_dict()
    meta_xml = _meta_xml().encode('utf-8')
    files = {t3.META_LEGACY: meta_xml}
    for name in t3.DB_NAMES:
        files[t3.DB_LEGACY[name]] = db
    root = _legacy_root(tmp_path, 'game', files)
    idx = suite_gen4b.build_index(root)
    for name in t3.DB_NAMES:
        assert t3.read_game_db(root, idx, name) == db
        opened = t3.open_game_db(root, idx, name, meta=None)
        assert opened['db_name'] == name and opened['bytes'] == db
        # game meta discovered from legacy and cached under app data suite/meta-cache
        assert opened['meta']['AAAA']['name'] == 'players'
    assert pathlib.Path(paths.app_path('suite', 'meta-cache', 'nhl_game-meta.xml')).is_file()
    with pytest.raises(SuiteError) as err:
        t3.read_game_db(root, idx, 'bad_name')
    assert str(err.value) == 'That game database name is not one of the five roster databases.'

    # save same-size edit through legacy replace + readback
    buf = bytearray(db)
    t3.set_cell(buf, 'AAAA', 0, 'vfEq', '999', meta)
    backups = tmp_path / 'backups'
    res = t3.save_game_db(root, idx, bytes(buf), db, 'nhl_game', backups_dir=str(backups), **_wk())
    assert res['changed'] >= 1 and res['noop'] is False and res['touched'] == ['AAAA']
    fresh = suite_gen4b.build_index(root)
    got = t3.read_game_db(root, fresh, 'nhl_game')
    assert got != db
    assert t3.get_cell(got, 'AAAA', 0, 'vfEq', meta) == '999'
    assert codec.bad_crcs(got) == []
    # other four DBs untouched
    assert t3.read_game_db(root, fresh, 'initial_experience') == db

    # unchanged save is refused with the plain no-change message
    with pytest.raises(SuiteError) as err:
        t3.save_game_db(root, fresh, got, got, 'nhl_game', backups_dir=str(backups), **_wk())
    assert str(err.value) == 'The database contents did not change. Nothing was saved.'
    assert err.value.code == 'noop'
    # size change refused before any write
    with pytest.raises(SuiteError) as err:
        t3.save_game_db(root, fresh, got + b'\0', got, 'nhl_game', backups_dir=str(tmp_path / 'nb'), **_wk())
    assert str(err.value) == 'The database changed size; in-game databases must keep their size. Nothing was written.'
    assert not (tmp_path / 'nb').exists()

    # injected failure after CAS append rolls the game DB back
    root_rb = _legacy_root(tmp_path, 'rollback', files)
    idx_rb = suite_gen4b.build_index(root_rb)
    buf_rb = bytearray(db)
    t3.set_cell(buf_rb, 'AAAA', 0, 'vfEq', '555', meta)
    backups_rb = tmp_path / 'backups_rb'
    orig_append = suite_engine.append_cas

    def fail_after(path, data):
        orig_append(path, data)
        raise RuntimeError('injected db append failure')

    monkeypatch.setattr(suite_engine, 'append_cas', fail_after)
    with pytest.raises(SuiteError) as err:
        t3.save_game_db(root_rb, idx_rb, bytes(buf_rb), db, 'nhl_game',
                        backups_dir=str(backups_rb), **_wk())
    monkeypatch.setattr(suite_engine, 'append_cas', orig_append)
    assert str(err.value).endswith('The stock files were put back.')
    assert t3.read_game_db(root_rb, suite_gen4b.build_index(root_rb), 'nhl_game') == db
    folder = next(backups_rb.iterdir())
    assert (folder / 'restored.txt').is_file() and not (folder / 'pending.txt').exists()
    assert suite_engine.read_undo(root_rb, str(backups_rb))['entries'] == []


def test_copy_five_refused_for_wrong_source_and_full_copy(tmp_path):
    assert t3.can_copy_five('game', 'nhl_game') is True
    assert t3.can_copy_five('file', 'nhl_game') is False
    assert t3.can_copy_five('game', 'entry_draft') is False
    assert t3.copy_five_problem('file', 'nhl_game') == 'Open nhl_game to copy the roster tables.'
    db = _roster_db(ids=((1, 'one'), (2, 'two')))
    with pytest.raises(SuiteError) as err:
        t3.copy_five('unused', None, db, db, source_kind='file', db_name='nhl_game')
    assert str(err.value) == 'Open nhl_game to copy the roster tables.'

    # full copy_five on a synthetic five-DB legacy root
    meta = _five_meta()
    files = {}
    for name in t3.DB_NAMES:
        files[t3.DB_LEGACY[name]] = db if name == 'nhl_game' else _roster_db(ids=((9, 'old'),))
    root = _legacy_root(tmp_path, 'five', files)
    idx = suite_gen4b.build_index(root)
    buf = bytearray(db)
    t3.set_cell(buf, 'pBio', 1, 'name', 'TWO')
    backups = tmp_path / 'backups_five'
    res = t3.copy_five(root, idx, bytes(buf), db, 'nhl_game', source_kind='game',
                       backups_dir=str(backups), meta=meta, **_wk())
    assert res['changed'] >= 1 and res['stats']['exhibitionplayerbiotable'] == 2
    fresh = suite_gen4b.build_index(root)
    for name in t3.DB_NAMES[1:]:
        got = t3.read_game_db(root, fresh, name)
        t3.open_db(got)
        assert t3.get_cell(got, 'pBio', 1, 'name') == 'TWO'
        assert t3.get_cell(got, 'team', 0, 'name') == 'one'
        assert t3.open_db(got)['tables'][0]['used'] == 2
    assert t3.get_cell(t3.read_game_db(root, fresh, 'nhl_game'), 'pBio', 1, 'name') == 'TWO'
    assert len(suite_engine.read_undo(root, str(backups))['entries']) == 1


# --- meta XML ---------------------------------------------------------------------------------------------------------
def test_meta_parse_names_rangelow_and_errors(tmp_path, monkeypatch):
    meta = t3.parse_meta(_meta_xml())
    assert set(meta) == {'AAAA', 'BBBB'}
    assert meta['AAAA']['name'] == 'players'
    assert meta['AAAA']['fields']['vfEq'] == {'name': 'Player Id', 'rangelow': 100}
    assert meta['AAAA']['fields']['ykFq'] == {'name': 'Jersey', 'rangelow': -5}
    assert meta['BBBB']['fields']['rxSv'] == {'name': 'Last Name', 'rangelow': 0}
    # malformed XML / bad bytes
    for bad in (b'not xml', b'<meta><table shortname="AAAA"', b'\xff\xfe\x00'):
        with pytest.raises(SuiteError) as err:
            t3.parse_meta(bad)
        assert str(err.value) == 'That meta file could not be read as nhl_game-meta.xml.'
    # too large (monkeypatched cap keeps the test small; actual constant is 16 MiB)
    assert t3.META_MAX == 16 * 1024 * 1024
    monkeypatch.setattr(t3, 'META_MAX', 100)
    with pytest.raises(SuiteError) as err:
        t3.parse_meta(b'<meta>' + b' ' * 200 + b'</meta>')
    assert str(err.value) == 'That meta file is too large (16 MB at most).'
    big = tmp_path / 'big.xml'
    big.write_bytes(b'<meta>' + b' ' * 200 + b'</meta>')
    with pytest.raises(SuiteError) as err:
        t3.load_meta(big)
    assert str(err.value) == 'That meta file is too large (16 MB at most).'
    monkeypatch.setattr(t3, 'META_MAX', 16 * 1024 * 1024)
    # user-picked file parsed and cached under suite/meta and suite/meta-cache
    picked = tmp_path / 'picked.xml'
    picked.write_text(_meta_xml(), encoding='utf-8')
    res = t3.find_meta(picked=str(picked))
    assert res['ok'] is True and res['source'] == 'picked'
    assert res['meta']['AAAA']['fields']['vfEq']['rangelow'] == 100
    assert pathlib.Path(paths.app_path('suite', 'meta', 'nhl_game-meta.xml')).is_file()
    assert pathlib.Path(paths.app_path('suite', 'meta-cache', 'nhl_game-meta.xml')).is_file()
    # invalid picked file gives plain meta error
    badp = tmp_path / 'bad.xml'
    badp.write_text('<not-meta', encoding='utf-8')
    res = t3.find_meta(picked=str(badp))
    assert res['ok'] is False and res['source'] == 'picked'
    assert res['problem'] == 'That meta file could not be read as nhl_game-meta.xml.'


def test_meta_discovery_adjacent_dbwork_legacy_cache_and_missing(tmp_path):
    # 1) adjacent to a loose .db file
    loose_dir = tmp_path / 'loose'
    loose_dir.mkdir()
    dbp = loose_dir / 'nhl_game.db'
    dbp.write_bytes(_sample_db())
    (loose_dir / 'nhl_game-meta.xml').write_text(_meta_xml(), encoding='utf-8')
    res = t3.find_meta(db_path=dbp)
    assert res['ok'] is True and res['source'] == 'adjacent'
    assert res['meta']['AAAA']['name'] == 'players'

    # 2) dbwork stock copy (app data)
    adj2 = tmp_path / 'other'
    adj2.mkdir()
    dbp2 = adj2 / 'x.db'
    dbp2.write_bytes(_sample_db())
    stock = pathlib.Path(paths.app_path('suite', 'dbwork', 'stock', 'gamemodes', 'database', 't3db',
                                        'nhl_game-meta.xml'))
    stock.parent.mkdir(parents=True, exist_ok=True)
    stock.write_text(_meta_xml(), encoding='utf-8')
    res = t3.find_meta(db_path=dbp2)
    assert res['ok'] is True and res['source'] == 'dbwork'
    assert res['path'] == str(stock)
    stock.unlink()

    # 3) game legacy meta cached in app data suite/meta-cache
    files = {t3.META_LEGACY: _meta_xml().encode('utf-8'), t3.DB_LEGACY['nhl_game']: _sample_db()}
    root = _legacy_root(tmp_path, 'meta_game', files)
    idx = suite_gen4b.build_index(root)
    cache = pathlib.Path(t3.meta_cache_path())
    assert not cache.exists()
    res = t3.find_meta(root, idx)
    assert res['ok'] is True and res['source'] == 'game'
    assert res['meta']['AAAA']['name'] == 'players'
    assert cache.is_file() and cache.read_bytes() == _meta_xml().encode('utf-8')
    # second call uses the cache
    res2 = t3.find_meta(root, idx)
    assert res2['ok'] is True and res2['source'] == 'cache'
    # 4) missing everywhere gives the plain missing-input message and empty meta
    cache.unlink()
    empty_root = fake_gen4b.build_root(tmp_path / 'empty_game', update=True, patch_layer=True)
    empty_idx = suite_gen4b.build_index(empty_root)
    res3 = t3.find_meta(empty_root, empty_idx)
    assert res3['ok'] is False and res3['meta'] == {}
    assert res3['problem'] == ('The game database metadata (nhl_game-meta.xml) was not found in your game '
                               'files. Choose a database folder that has it, or open a loose .db file instead.')


# --- loose file source ------------------------------------------------------------------------------------------------
def test_loose_file_source_open_save_backup_once_and_atomic(tmp_path):
    db = _sample_db()
    meta = _meta_dict()
    folder = tmp_path / 'files'
    folder.mkdir()
    path = folder / 'my.db'
    path.write_bytes(db)
    opened = t3.open_file_db(path, meta=meta)
    assert opened['bytes'] == db and opened['path'] == str(path)
    buf = bytearray(db)
    t3.set_cell(buf, 'AAAA', 0, 'vfEq', '321', meta)
    res = t3.save_file_db(path, buf, db)
    assert res['backup_created'] is True
    backup = pathlib.Path(str(path) + ORIG_SUFFIX)
    assert backup.read_bytes() == db
    assert path.read_bytes() != db
    assert not pathlib.Path(str(path) + TMP_SUFFIX).exists()
    saved = path.read_bytes()
    assert codec.bad_crcs(saved) == []
    assert t3.get_cell(saved, 'AAAA', 0, 'vfEq', meta) == '321'
    # second save never overwrites the pristine .ot24-original
    buf2 = bytearray(saved)
    t3.set_cell(buf2, 'AAAA', 0, 'vfEq', '400', meta)
    res2 = t3.save_file_db(path, buf2, saved)
    assert res2['backup_created'] is False
    assert backup.read_bytes() == db
    # unchanged edit refused
    with pytest.raises(SuiteError) as err:
        t3.save_file_db(path, saved, saved)
    assert str(err.value) == 'The database contents did not change. Nothing was saved.'
    # missing file / missing folder
    with pytest.raises(SuiteError) as err:
        t3.read_file_db(folder / 'missing.db')
    assert 'not there' in str(err.value)
    with pytest.raises(SuiteError) as err:
        t3.save_file_db(folder / 'missing.db', buf, db)
    assert 'not there' in str(err.value)


def test_dump_csv_sanitizes_malicious_table_tag_and_stays_in_folder(tmp_path):
    import hashlib
    # Crafted 4-byte table tag that would be a parent-directory traversal as a file name.
    fields = [_field('vfEq', 3, 0, 16)]
    tag = '..\\a'
    assert len(tag.encode('latin1')) == 4
    db = _db_bytes([_table(tag, fields, [struct.pack('<H', 7)], cap=2, row_size=2, used=1)])
    out_dir = tmp_path / 'parent' / 'out'
    out_dir.mkdir(parents=True)
    res = t3.dump_csv(db, str(out_dir))
    expected_name = 'table_' + hashlib.sha256(tag.encode()).hexdigest()[:12] + '.csv'
    assert res['files'] == [expected_name]
    assert (out_dir / expected_name).is_file()
    assert not (tmp_path / 'parent' / 'a.csv').exists()
    assert not (out_dir / '..\\a.csv').exists()
    # Export -> import round trip still works for the sanitized file name.
    buf = bytearray(db)
    buf[0:4] = buf[0:4]  # keep valid db bytes
    changed = t3.import_csv(bytearray(db), db, str(out_dir))
    assert isinstance(changed, int)


def test_meta_fields_inside_a_fields_element():
    """The game's own file wraps a table's fields in one more element."""
    from overtime_roster.app import suite_t3db as t3db
    got = t3db.parse_meta(b'<database><table name="stockteamjerseys" shortname="xjgw"><fields>'
                          b'<field name="teamartid" shortname="GDQL" rangelow="-1"/></fields></table></database>')
    assert got['xjgw'] == {'name': 'stockteamjerseys', 'fields': {'GDQL': {'name': 'teamartid', 'rangelow': -1}}}
