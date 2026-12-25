"""Find Arizona Coyotes leftovers in NHL 24 roster databases (read-only).

The bundled Utah colour edits (assets/utah/colours.json) change team 22's colour cells in the tables
Overtime knows about, yet the team-select, favourite-team and menu backgrounds still show Arizona red.
This scans every table of a database for the places those edits do not cover:

- colour cells that still hold one of Arizona's stock colours (the `was` values of the bundled edits,
  greys and near-whites left out because many unrelated cells use them), read as RGB, as ARGB with a
  full alpha byte, or with the bytes in BGR order;
- text cells that still say Arizona, Coyotes or Tempe.

Nothing is written. Cells the bundled edits already change are not reported.
"""
import json

from . import utah_colours
from .suite_common import SuiteError

TEXT_WORDS = ('arizona', 'coyote', 'tempe')
MAX_FINDINGS = 2000


def _is_grey(rgb):
    r, g, b = (rgb >> 16) & 0xFF, (rgb >> 8) & 0xFF, rgb & 0xFF
    return max(r, g, b) - min(r, g, b) < 12


def _bgr(rgb):
    return ((rgb & 0xFF) << 16) | (rgb & 0xFF00) | ((rgb >> 16) & 0xFF)


def arizona_palette(path=None):
    """{rgb int: count} of the distinctive Arizona colours the bundled edits replace."""
    data = _load(path)
    out = {}
    for target in data.get('targets') or []:
        for item in target.get('edits') or []:
            was, value = item.get('was'), item.get('value')
            if isinstance(was, int) and was != value and not _is_grey(was):
                out[was] = out.get(was, 0) + 1
    return out


def covered_cells(path=None):
    """{(tag, row, field)} the bundled edits change in any target."""
    data = _load(path)
    out = set()
    for target in data.get('targets') or []:
        for item in target.get('edits') or []:
            out.add((item.get('tag'), item.get('row'), item.get('field')))
    return out


def _load(path):
    try:
        with open(path or utah_colours.PATCH_PATH, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError) as exc:
        raise SuiteError(utah_colours.MSG_MISSING, 'utah_colours_asset') from exc


def _colour_form(value, bits, palette):
    """'rgb' / 'argb' / 'bgr' when `value` is one of the palette colours in that form, else ''."""
    if value in palette:
        return 'rgb'
    if bits >= 32 and (value >> 24) & 0xFF == 0xFF and (value & 0xFFFFFF) in palette:
        return 'argb'
    low = value & 0xFFFFFF
    if (value >> 24) in (0, 0xFF) and _bgr(low) in palette:
        return 'bgr'
    return ''


def _field_value(rec, offset, bits):
    """Little-endian bit field, the order suite_t3db._read_bits uses."""
    start = offset >> 3
    end = (offset + bits + 7) >> 3
    return (int.from_bytes(rec[start:end], 'little') >> (offset & 7)) & ((1 << bits) - 1)


def scan_db(raw, *, palette=None, covered=None, meta=None, label=''):
    """Findings for one database's bytes: [{db, table, tag, row, field, name, kind, value, form}]."""
    from . import suite_t3db
    palette = arizona_palette() if palette is None else palette
    covered = covered_cells() if covered is None else covered
    original, _trailer = utah_colours._split_db(raw)
    suite_t3db.open_db(original, check_crcs=False)
    tables = suite_t3db._table_map(original)
    findings = []
    for t in sorted(tables.values(), key=lambda x: x.start):
        name = suite_t3db.table_name(t.tag, meta)
        fields = suite_t3db._field_info_for(t, meta)
        colour_fields = [f for f in fields if f['type'] == 3 and 24 <= f['bits'] <= 32
                         and f['offset'] + f['bits'] <= t.row_size * 8]
        text_fields = [f for f in fields if f['type'] == 0 and f['bits'] >= 32
                       and f['offset'] % 8 == 0 and f['offset'] + f['bits'] <= t.row_size * 8]
        if not colour_fields and not text_fields:
            continue
        for row in range(min(t.count, t.capacity)):
            at = t.rows + row * t.row_size
            rec = bytes(original[at:at + t.row_size])
            for f in colour_fields:
                if (t.tag, row, f['short']) in covered:
                    continue
                value = _field_value(rec, f['offset'], f['bits']) + f['rangelow']
                if value < 0:
                    continue
                form = _colour_form(value, f['bits'], palette)
                if form:
                    findings.append({'db': label, 'table': name, 'tag': t.tag, 'row': row, 'field': f['short'],
                                     'name': f['name'], 'kind': 'colour', 'value': f'{value:06X}', 'form': form})
            for f in text_fields:
                chunk = rec[f['offset'] // 8:(f['offset'] + f['bits']) // 8].split(b'\0')[0]
                low = chunk.lower()
                if any(word.encode() in low for word in TEXT_WORDS):
                    findings.append({'db': label, 'table': name, 'tag': t.tag, 'row': row, 'field': f['short'],
                                     'name': f['name'], 'kind': 'text',
                                     'value': chunk.decode('utf-8', 'replace'), 'form': ''})
            if len(findings) >= MAX_FINDINGS:
                return findings
    return findings


def summary(findings):
    """Plain text: one line per table, then each finding."""
    if not findings:
        return 'No Arizona colours or names were found outside the cells Overtime already changes.'
    lines = [f'{len(findings)} Arizona leftovers found outside the cells Overtime already changes:']
    by_table = {}
    for item in findings:
        by_table.setdefault((item['db'], item['table'], item['tag']), []).append(item)
    for (db, table, tag), items in sorted(by_table.items()):
        lines.append(f'- {db or "database"}: {table} ({tag}), {len(items)} cells')
        for item in items[:40]:
            extra = f' [{item["form"]}]' if item['form'] else ''
            lines.append(f'    row {item["row"]} {item["name"]} ({item["field"]}): {item["value"]}{extra}')
        if len(items) > 40:
            lines.append(f'    ... and {len(items) - 40} more')
    return '\n'.join(lines)
