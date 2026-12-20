"""A small stdlib reader and writer for .xlsx workbooks, from Overtime (overtime_core/xlsx.py). No openpyxl: a zip of XML parts, read and written by
hand. Only what the spreadsheet export and import need: sheets of text, numbers and booleans.

Reading is for files people share, so it is strict:
- the file is at most MAX_FILE bytes, each part at most MAX_PART bytes uncompressed (the zip's own sizes are not
  trusted: each part is read with a limit);
- no DOCTYPE and no ENTITY anywhere in a part (no entity expansion, no external references);
- a cell holding a formula (<f>) is refused, with its sheet and cell named ("paste as values");
- at most MAX_ROWS rows, MAX_COLS columns and MAX_CELL characters a cell.

Writing emits inline strings (no shared strings table), so a text cell is never a formula.
"""
import io
import math
import re
import zipfile
from xml.etree import ElementTree as ET

MAX_FILE = 5 * 1024 * 1024
MAX_PART = 20 * 1024 * 1024
MAX_TOTAL = 60 * 1024 * 1024        # all parts together, uncompressed (a zip of many small bombs)
MAX_PARTS = 400
MAX_ROWS = 12000
MAX_COLS = 300
MAX_CELL = 256

NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG_REL = 'http://schemas.openxmlformats.org/package/2006/relationships'


class XlsxError(ValueError):
    """A file that is refused: the message says why, in words the page shows."""


_CELL_REF = re.compile(r'^([A-Z]+)(\d+)$')
_DANGER = (b'<!doctype', b'<!entity')


# --- writing ------------------------------------------------------------------------------------------------
def _col_name(index):
    """0 -> A, 25 -> Z, 26 -> AA."""
    out = ''
    index += 1
    while index:
        index, rem = divmod(index - 1, 26)
        out = chr(65 + rem) + out
    return out


def _escape(text):
    return (text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
            .replace('"', '&quot;').replace("'", '&apos;'))


def _xml_text(text):
    """XML 1.0 has no control characters: they are dropped (a tab and a newline stay)."""
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', text)


def _cell(ref, value):
    if value is None or value == '':
        return ''
    if isinstance(value, bool):
        return f'<c r="{ref}" t="b"><v>{int(value)}</v></c>'
    if isinstance(value, int):
        return f'<c r="{ref}"><v>{value}</v></c>'
    if isinstance(value, float):
        if value != value or value in (float('inf'), float('-inf')):
            raise XlsxError('numbers must be finite')
        return f'<c r="{ref}"><v>{repr(value)}</v></c>'
    text = _xml_text(str(value))
    space = ' xml:space="preserve"' if text != text.strip() or '\n' in text else ''
    return f'<c r="{ref}" t="inlineStr"><is><t{space}>{_escape(text)}</t></is></c>'


def _sheet_xml(rows):
    parts = []
    for r, row in enumerate(rows, start=1):
        cells = ''.join(_cell(f'{_col_name(c)}{r}', v) for c, v in enumerate(row))
        parts.append(f'<row r="{r}">{cells}</row>' if cells else f'<row r="{r}"/>')
    width = max((len(row) for row in rows), default=1)
    dim = f'A1:{_col_name(max(width, 1) - 1)}{max(len(rows), 1)}'
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<worksheet xmlns="{NS}" xmlns:r="{REL}"><dimension ref="{dim}"/>'
            '<sheetViews><sheetView workbookViewId="0"/></sheetViews>'
            '<sheetFormatPr defaultRowHeight="15"/>'
            f'<sheetData>{"".join(parts)}</sheetData></worksheet>')


def write(path_or_file, sheets):
    """Write a workbook. `sheets`: [(name, rows)], rows: lists of str/int/float/bool/None. Names are cut to 31
    characters and made unique; characters Excel refuses in a name are replaced."""
    names, used = [], set()
    for i, (name, _rows) in enumerate(sheets):
        base = re.sub(r'[\[\]\*\?/\\:]', '_', str(name)).strip("'")[:31] or f'Sheet{i + 1}'
        cand, k = base, 2
        while cand.lower() in used:
            cand = f'{base[:28]} {k}'
            k += 1
        used.add(cand.lower())
        names.append(cand)
    if not names:
        raise XlsxError('a workbook needs at least one sheet')
    sheet_tags = ''.join(f'<sheet name="{_escape(n)}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, n in enumerate(names))
    workbook = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                f'<workbook xmlns="{NS}" xmlns:r="{REL}"><sheets>{sheet_tags}</sheets></workbook>')
    rels = ''.join(f'<Relationship Id="rId{i + 1}" Type="{REL}/worksheet" Target="worksheets/sheet{i + 1}.xml"/>'
                   for i in range(len(names)))
    rels += (f'<Relationship Id="rId{len(names) + 1}" Type="{REL}/styles" Target="styles.xml"/>')
    workbook_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                     f'<Relationships xmlns="{PKG_REL}">{rels}</Relationships>')
    overrides = ''.join(f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" '
                        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                        for i in range(len(names)))
    content_types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/>'
                     '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                     'spreadsheetml.sheet.main+xml"/>'
                     '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                     'spreadsheetml.styles+xml"/>'
                     f'{overrides}</Types>')
    root_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 f'<Relationships xmlns="{PKG_REL}">'
                 f'<Relationship Id="rId1" Type="{REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              f'<styleSheet xmlns="{NS}"><fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>'
              '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/>'
              '</fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
              '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              '<cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs>'
              '</styleSheet>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', content_types)
        z.writestr('_rels/.rels', root_rels)
        z.writestr('xl/workbook.xml', workbook)
        z.writestr('xl/_rels/workbook.xml.rels', workbook_rels)
        z.writestr('xl/styles.xml', styles)
        for i, (_name, rows) in enumerate(sheets):
            z.writestr(f'xl/worksheets/sheet{i + 1}.xml', _sheet_xml(rows))
    data = buf.getvalue()
    if hasattr(path_or_file, 'write'):
        path_or_file.write(data)
    else:
        with open(path_or_file, 'wb') as f:
            f.write(data)
    return data


# --- reading ------------------------------------------------------------------------------------------------
def _parts(data):
    """{part name: bytes} of the zip, each read with its own limit. Refuses DOCTYPE and ENTITY."""
    if len(data) > MAX_FILE:
        raise XlsxError('the file is bigger than 5 MB')
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise XlsxError('this is not an .xlsx workbook') from None
    out, total = {}, 0
    with z:
        if len(z.infolist()) > MAX_PARTS:
            raise XlsxError(f'the workbook has more than {MAX_PARTS} parts')
        for info in z.infolist():
            if info.is_dir():
                continue
            with z.open(info) as f:
                blob = f.read(MAX_PART + 1)
            if len(blob) > MAX_PART:
                raise XlsxError(f'the part {info.filename} is bigger than 20 MB')
            total += len(blob)
            if total > MAX_TOTAL:
                raise XlsxError('the workbook unpacks to more than 60 MB')
            low = blob.lower()
            if any(tag in low for tag in _DANGER):
                raise XlsxError('the file holds XML declarations that are not allowed (DOCTYPE or ENTITY)')
            out[info.filename] = blob
    return out


def _resolve(target):
    target = target.lstrip('/')
    return target if target.startswith('xl/') else 'xl/' + target


def _text_of(si):
    return ''.join(t.text or '' for t in si.iter(f'{{{NS}}}t'))


def _col_index(letters):
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def _number(text):
    try:
        f = float(text)
    except ValueError:
        return None
    if not math.isfinite(f):
        return None         # NaN or infinity: kept as its text, which no typed cell takes
    return int(f) if f.is_integer() and abs(f) < 1e15 else f


def read(data):
    """{sheet name: rows} of an .xlsx file (bytes). Rows are lists of str, int, float, bool or None, the blank cells
    None. Sheets come in workbook order."""
    parts = _parts(data)
    if 'xl/workbook.xml' not in parts:
        raise XlsxError('this is not an .xlsx workbook (no workbook part)')
    workbook = ET.fromstring(parts['xl/workbook.xml'])
    rels = {}
    if 'xl/_rels/workbook.xml.rels' in parts:
        for rel in ET.fromstring(parts['xl/_rels/workbook.xml.rels']):
            rels[rel.get('Id')] = rel.get('Target', '')
    shared = []
    if 'xl/sharedStrings.xml' in parts:
        for si in ET.fromstring(parts['xl/sharedStrings.xml']).iter(f'{{{NS}}}si'):
            text = _text_of(si)
            if len(text) > MAX_CELL:
                raise XlsxError('a text cell is longer than 256 characters')
            shared.append(text)
    out = {}
    sheets = workbook.find(f'{{{NS}}}sheets')
    for sheet in (list(sheets) if sheets is not None else []):
        name = sheet.get('name') or f'Sheet{len(out) + 1}'
        target = rels.get(sheet.get(f'{{{REL}}}id'))
        if target is None:
            continue
        part = _resolve(target)
        if part not in parts:
            raise XlsxError(f'the sheet {name} is missing')
        out[name] = _read_sheet(parts[part], name, shared)
    if not out:
        raise XlsxError('the workbook has no sheets')
    return out


def _read_sheet(blob, name, shared):
    root = ET.fromstring(blob)
    rows = []
    data = root.find(f'{{{NS}}}sheetData')
    for row_el in (list(data) if data is not None else []):
        at = row_el.get('r', '')
        while at.isdigit() and len(rows) < min(int(at) - 1, MAX_ROWS):      # Excel leaves empty rows out
            rows.append([])
        if len(rows) >= MAX_ROWS:
            raise XlsxError(f'the sheet {name} has more than 12000 rows')
        values = {}
        for cell in row_el:
            if cell.tag != f'{{{NS}}}c':
                continue
            ref = cell.get('r', '')
            m = _CELL_REF.match(ref)
            if m is None:
                raise XlsxError(f'the sheet {name} has a bad cell reference {ref!r}')
            if cell.find(f'{{{NS}}}f') is not None:
                raise XlsxError(f'the sheet {name}, cell {ref}, holds a formula: paste it as values and try again')
            col = _col_index(m.group(1))
            if col >= MAX_COLS:
                raise XlsxError(f'the sheet {name} has more than 300 columns')
            values[col] = _cell_value(cell, name, ref, shared)
        if values:
            width = max(values) + 1
            rows.append([values.get(c) for c in range(width)])
        else:
            rows.append([])
    while rows and not any(v is not None for v in rows[-1]):
        rows.pop()
    return rows


def _cell_value(cell, name, ref, shared):
    kind = cell.get('t', 'n')
    if kind == 'inlineStr':
        is_el = cell.find(f'{{{NS}}}is')
        text = _text_of(is_el) if is_el is not None else ''
        value = text
    else:
        v = cell.find(f'{{{NS}}}v')
        raw = v.text if v is not None and v.text is not None else None
        if raw is None:
            return None
        if kind == 's':
            try:
                value = shared[int(raw)]
            except (ValueError, IndexError):
                raise XlsxError(f'the sheet {name}, cell {ref}, has a bad text reference') from None
        elif kind == 'b':
            return raw.strip() in ('1', 'true')
        elif kind == 'str':
            value = raw
        elif kind == 'e':
            return None
        else:
            value = _number(raw)
            if value is None:
                value = raw
    if isinstance(value, str):
        if value == '':
            return None
        if len(value) > MAX_CELL:
            raise XlsxError(f'the sheet {name}, cell {ref}, is longer than 256 characters')
    return value


def is_xlsx(data):
    """True when the bytes are a zip holding a workbook part (a cheap check before read)."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            return 'xl/workbook.xml' in z.namelist()
    except zipfile.BadZipFile:
        return False
