"""Arizona leftover scan (utah_scan, tools/find_arizona_leftovers.py): read-only, skips cells the edits cover."""
import json
import os
import struct
import sys

from overtime_roster.app import utah_scan
from test_suite_t3db import _db_bytes, _field, _table

ARIZONA_RED = 0x97002E
DETROIT_RED = 0xC8102E


def _colour_rows(values_by_row, cap, fields=3, size=4):
    rows = []
    for r in range(cap):
        vals = values_by_row.get(r, (0,) * fields)
        rows.append(b''.join(struct.pack('<I', v)[:size] for v in vals))
    return rows


def _fixture(trailer=False):
    # kOtt: XooE (covered by the bundled edits at row 22), wXyZ and grAy (not covered), 24-bit each.
    kott_fields = [_field('XooE', 3, 0, 24), _field('wXyZ', 3, 24, 24), _field('grAy', 3, 48, 24)]
    kott = _colour_rows({22: (ARIZONA_RED, ARIZONA_RED, 0x202020), 5: (DETROIT_RED, DETROIT_RED, 0)},
                        cap=24, size=3)
    # uiCo: 32-bit colours, ARGB and BGR forms.
    ui_fields = [_field('argb', 3, 0, 32), _field('bgrc', 3, 32, 32)]
    ui = [struct.pack('<II', 0xFF97002E, 0x2E0097), struct.pack('<II', 0xFF000000, 0)]
    # tEam: names.
    text_fields = [_field('name', 0, 0, 128)]
    text = [b'Arizona Coyotes'.ljust(16, b'\0'), b'Boston Bruins'.ljust(16, b'\0')]
    raw = _db_bytes([
        _table('kOtt', kott_fields, kott, cap=24, row_size=9, used=24),
        _table('uiCo', ui_fields, ui, cap=2, row_size=8, used=2),
        _table('tEam', text_fields, text, cap=2, row_size=16, used=2),
    ])
    return raw + (b'\x01' * 18 if trailer else b'')


def _keys(findings):
    return {(f['tag'], f['row'], f['field'], f['kind'], f['form']) for f in findings}


def test_palette_is_the_distinctive_arizona_colours():
    palette = utah_scan.arizona_palette()
    assert ARIZONA_RED in palette and 0x862633 in palette and 0x5F259F in palette
    assert 0x202020 not in palette and 0xE7E7E7 not in palette      # greys many teams share
    assert ('kOtt', 22, 'XooE') in utah_scan.covered_cells()


def test_scan_reports_only_uncovered_arizona_cells():
    found = utah_scan.scan_db(_fixture(), label='nhl_game')
    assert _keys(found) == {
        ('kOtt', 22, 'wXyZ', 'colour', 'rgb'),
        ('uiCo', 0, 'argb', 'colour', 'argb'),
        ('uiCo', 0, 'bgrc', 'colour', 'bgr'),
        ('tEam', 0, 'name', 'text', ''),
    }
    text = [f for f in found if f['kind'] == 'text'][0]
    assert text['value'] == 'Arizona Coyotes' and text['db'] == 'nhl_game'


def test_scan_handles_the_save_trailer_and_changes_nothing():
    raw = _fixture(trailer=True)
    before = bytes(raw)
    assert _keys(utah_scan.scan_db(raw)) == _keys(utah_scan.scan_db(_fixture()))
    assert raw == before


def test_summary_text():
    assert 'No Arizona colours' in utah_scan.summary([])
    out = utah_scan.summary(utah_scan.scan_db(_fixture(), label='nhl_game'))
    assert out.startswith('4 Arizona leftovers') and 'kOtt' in out and 'row 22' in out


def test_cli_exit_codes_and_json(tmp_path):
    tools = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools')
    sys.path.insert(0, tools)
    try:
        import find_arizona_leftovers as cli
    finally:
        sys.path.remove(tools)
    bad = tmp_path / 'nhl_game.db'
    bad.write_bytes(_fixture())
    out = tmp_path / 'found.json'
    assert cli.main(['--db', str(bad), '--json', str(out)]) == 1
    assert len(json.loads(out.read_text())) == 4
    clean = tmp_path / 'clean.db'
    clean.write_bytes(_db_bytes([_table('tEam', [_field('name', 0, 0, 128)], [b'Boston'.ljust(16, b'\0')],
                                        cap=1, row_size=16, used=1)]))
    assert cli.main(['--db', str(clean)]) == 0
    assert cli.main(['--db', str(tmp_path / 'missing.db')]) == 2
