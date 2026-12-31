"""The Roster tab's Export to spreadsheet and Import spreadsheet.

Export writes every player with ratings to an .xlsx with a sheet for skaters and one for goalies. Import reads such a file back
(or a .csv, also the one of hilals' roster tool), finds each player by his ID and name, and shows what would change and what was
refused and why; Apply makes it one edit. The change itself is nhl24_core's import_csv (docs/CORE24.md "CSV"): what is read here
is checked cell by cell and handed on in its columns. Only ratings, role, potential and X-Factors are taken.
"""
import csv
import datetime
import io
import os

import nhl24_core as core
from nhl24_core import players

from . import durable, roster_check as check, sheets_xlsx as xlsx
from .registry import Part
from .roster_ctl import norm

KINDS = ('Spreadsheets (*.xlsx;*.csv)',)
ABILITIES = ('gold', *(f'silver{n}' for n in range(1, 6)))
WHO = {'id': 'ID', 'first': 'First name', 'last': 'Last name'}
READ_ONLY = {'club': 'Club', 'level': 'League', 'pos': 'Position', 'age': 'Age', 'birth': 'Born'}        # there to read, not taken back
CARD = {'ovr': 'Overall', 'role': 'Role', 'pot': 'Potential', 'gold': 'Gold X-Factor',
        **{f'silver{n}': f'Silver X-Factor {n}' for n in range(1, 6)}}
ENCODINGS = ('utf-8-sig', 'cp1252')
SHOWN = 400         # lines of each list in the window; the counts are whole
HELP = [['How to use this file'],
        ['Change ratings on the sheets Skaters and Goalies, save the file, then press Import spreadsheet on the Roster tab.'],
        ['Taken: Overall, Role, Potential, the X-Factors and every rating. Ratings go from 1 to 99, Overall from 40 to 99.'],
        ['Not taken: names, club, league, position, age and birth date. Players are found by ID and name, so leave those as they are.'],
        ['An empty rating stays as it is. An empty X-Factor means none.'],
        ['Rows you do not need can be deleted: their players stay as they are.']]


class SheetError(ValueError):
    """A file that cannot be read: the message says why."""


def attributes(group):
    """{key: field} of a kind of player's ratings ('F' for skaters, 'G')."""
    return {f['key']: f for f in core.player_fields(group) if f['section'] == 'attributes'}


def base_rows(roster, born):
    """[{core column: text}] of every player with ratings, as the roster has them, with the real birth date `born(id)`
    and the real age."""
    rows = list(csv.DictReader(io.StringIO(roster.export_csv())))
    for r in rows:
        r['birth'] = born(int(r['id']))
        r['age'] = str(players.age(r['birth']))
    return rows


def club(row):
    return row['team'] or row['club'] or 'Free agent'


def number(text):
    return int(text) if text.lstrip('-').isdigit() else text


def book(rows):
    """[(sheet name, rows)] of the export."""
    out = []
    for name, group, prefix in (('Skaters', 'F', 'attr:'), ('Goalies', 'G', 'gattr:')):
        rated = attributes(group)
        sheet = [[*WHO.values(), *READ_ONLY.values(), *CARD.values(), *(f['label'] for f in rated.values())]]
        for r in rows:
            if (r['pos'] == 'G') == (group == 'G'):
                sheet.append([int(r['id']), r['first'], r['last'], club(r), r['level'], r['pos'], number(r['age']), r['birth'],
                              number(r['ovr']), r['role_name'], r['pot'].title(), *(r[k] for k in ABILITIES),
                              *(number(r[prefix + k]) for k in rated)])
        out.append((name, sheet))
    return [*out, ('Help', HELP)]


def read_book(data):
    """{sheet name: rows} of a file's bytes. SheetError in words when it is not a spreadsheet."""
    if len(data) > xlsx.MAX_FILE:
        raise SheetError('The file is bigger than 5 MB, so it is not a roster spreadsheet.')
    if data[:2] == b'PK':
        try:
            return xlsx.read(data)
        except (xlsx.XlsxError, xlsx.ET.ParseError, xlsx.zipfile.BadZipFile, KeyError, RuntimeError) as err:
            why = str(err) if isinstance(err, xlsx.XlsxError) else 'the file is damaged'
            raise SheetError(f'The spreadsheet cannot be read: {why}.') from None
    if data[:4] == b'\xd0\xcf\x11\xe0':
        raise SheetError('This is an old .xls file. Save it as .xlsx in your spreadsheet program, then import that.')
    if not data.strip() or b'\0' in data:
        raise SheetError('This is not a spreadsheet. Pick the .xlsx you exported here, or a .csv.')
    for encoding in ENCODINGS:
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise SheetError('The letters of this .csv cannot be read. Save it as .xlsx, then import that.')
    head = next((line for line in text.splitlines() if line.strip()), '')
    sep = max(',;\t', key=head.count)
    try:
        rows = list(csv.reader(io.StringIO(text), delimiter=sep))
    except csv.Error:
        raise SheetError('This .csv cannot be read. Save it as .xlsx, then import that.') from None
    if len(rows) > xlsx.MAX_ROWS:
        raise SheetError('The file has more than 12,000 rows, so it is not a roster spreadsheet.')
    return {'': rows}


def columns(head):
    """{column of the core: index} of a header row; ratings come as 'rating:<name>' and, when the header names the kind,
    'attr:' or 'gattr:'. None when the sheet has no players."""
    known = {norm(label): key for key, label in {**WHO, **READ_ONLY, **CARD}.items()}
    labels = {norm(f['label']): f"rating:{norm(f['label'])}" for g in 'FG' for f in attributes(g).values()}
    mine = {'id', 'first', 'last', 'club', 'team', 'level', 'pos', 'age', 'birth', 'ovr', 'role', 'role_name', 'pot', *ABILITIES}
    out = {}
    for i, cell in enumerate(head):
        text = str(cell or '').strip()
        key = known.get(norm(text)) or labels.get(norm(text)) or (text if text in mine or ':' in text else None)
        if key and key not in out:
            out[key] = i
    return out if {'id', 'first', 'last'} <= set(out) else None


def text_of(cell):
    n = check.whole(cell)
    return str(n) if n is not None else '' if cell is None else str(cell).strip()


def read(sheets, rows):
    """What a file would change: {csv (for import_csv), rows (read), refused: [{where, who, text}], notes: [str],
    at: {player name: where}}. `rows`: base_rows of the open roster."""
    base = {r['id']: r for r in rows}
    rated = {g: attributes(g) for g in 'FG'}
    names = {g: _ability_names(g) for g in 'FG'}
    fields = {g: {f['key']: f for f in core.player_fields(g)} for g in 'FDG'}
    refused, notes, changed, seen, read_rows, at = [], [], [], {}, 0, {}
    moved = dated = 0
    found = False
    for sheet, table in sheets.items():
        if not table:
            continue
        where = columns(table[0])
        if where is None:
            continue
        found = True
        whole_set = [k for k in ABILITIES if k in where]
        if whole_set and len(whole_set) < len(ABILITIES):
            notes.append('X-Factors are left as they are: the file does not have all six of their columns.')
            for k in whole_set:
                del where[k]
        for line, cells in enumerate(table[1:], 2):
            def cell(key, cells=cells, where=where):
                i = where.get(key)
                return cells[i] if i is not None and i < len(cells) else None
            if all(x is None or str(x).strip() == '' for x in cells):
                continue
            read_rows += 1
            spot = f'{sheet}, row {line}' if sheet else f'Row {line}'
            ident, who = text_of(cell('id')), f"{text_of(cell('first'))} {text_of(cell('last'))}".strip()

            def refuse(text, spot=spot, who=who):
                refused.append({'where': spot, 'who': who, 'text': text})
            now = base.get(ident)
            if now is None or (norm(now['first']), norm(now['last'])) != (norm(cell('first')), norm(cell('last'))):
                refuse(f"ID {ident or '(empty)'} is {now['first']} {now['last']} in this roster. Leave IDs and names as they "
                       'were exported; change a name on the card.' if now else
                       f"This roster has no player with the ID {ident or '(empty)'}.")
                continue
            if ident in seen:
                refuse(f'This player is in the file twice. {seen[ident]} counts.')
                continue
            seen[ident] = spot
            group = 'G' if now['pos'] == 'G' else 'D' if now['pos'] in ('LD', 'RD') else 'F'
            kind = 'G' if group == 'G' else 'F'
            new, wrong = dict(now), []
            for key, col in (('overall', 'ovr'), *((k, None) for k in rated[kind])):
                f = fields[group][key]
                if col is None:
                    col = ('gattr:' if kind == 'G' else 'attr:') + key
                    raw = cell(col) if col in where else cell(f"rating:{norm(f['label'])}")
                else:
                    raw = cell(col)
                if raw is None or str(raw).strip() == '' or text_of(raw) == now[col]:
                    continue        # empty, or as it is
                got, text = check.value(f, raw)
                if text:
                    wrong.append(f'{text} The file has "{text_of(raw)}".')
                else:
                    new[col] = str(got)
            raw = text_of(cell('role'))
            if raw:
                got = next((o for o in fields[group]['role']['options']
                            if raw == str(o['value']) or norm(raw) == norm(o['label'])), None)
                if got is None and raw != now['role'] and norm(raw) != norm(now['role_name']):
                    words = ', '.join(o['label'] for o in fields[group]['role']['options'])
                    wrong.append(f'There is no role "{raw}". The roles are {words}.')
                elif got is not None:
                    new['role'] = str(got['value'])
            raw = text_of(cell('pot'))
            if raw:
                if raw.upper() in ('HIGH', 'MED', 'LOW'):
                    new['pot'] = raw.upper()
                else:
                    wrong.append(f'There is no potential "{raw}". Write High, Med or Low.')
            if 'gold' in where:
                for k in ABILITIES:
                    raw = text_of(cell(k))
                    if raw in ('', '0'):
                        new[k] = ''
                    elif norm(raw) in names[kind]:
                        new[k] = names[kind][norm(raw)]
                    elif norm(raw) == norm(now[k]):
                        new[k] = now[k]
                    else:
                        wrong.append(f'There is no X-Factor "{raw}" for {"goalies" if kind == "G" else "skaters"}.')
                given = [new[k] for k in ABILITIES if new[k]]
                if len(set(given)) != len(given) and any(new[k] != now[k] for k in ABILITIES):    # the game's own file has one
                    wrong.append('The same X-Factor is there twice.')
                if not wrong:       # no gaps between the silver ones, as the game has them
                    silver = [new[k] for k in ABILITIES[1:] if new[k]]
                    new.update(zip(ABILITIES[1:], [*silver, *[''] * 5]))
            if any(k in where and text_of(cell(k)) and norm(cell(k)) != norm(has)
                   for k, has in (('club', club(now)), ('pos', now['pos'])) if not (k == 'club' and 'team' in where)):
                moved += 1
            born = text_of(cell('birth'))
            if len(born) == 10 and born[4] == born[7] == '-' and born != now['birth']:
                dated += 1
            if wrong:
                refuse(' '.join(wrong))
            elif new != now:
                changed.append(new)
                at[f"{now['first']} {now['last']}".strip()] = spot
    if not found:
        raise SheetError('This file has no players: it needs the columns ID, First name and Last name. Export one here first '
                         'and change that.')
    if moved:
        notes.append(f"{moved} {'row has' if moved == 1 else 'rows have'} another club or position than this roster. Those are "
                     'not taken from a spreadsheet: use Move / trade, or the card.')
    if dated:
        notes.append(f"{dated} {'row has' if dated == 1 else 'rows have'} another birth date than this roster. Birth dates "
                     'are not taken from a spreadsheet: change them on the card.')
    out = io.StringIO()
    w = csv.DictWriter(out, list(rows[0]) if rows else ['id', 'first', 'last'], lineterminator='\n')
    w.writeheader()
    w.writerows(changed)
    return {'csv': out.getvalue(), 'rows': read_rows, 'refused': refused, 'notes': notes, 'at': at}


def _ability_names(group):
    """{compared name: the name nhl24_core's CSV uses} of the X-Factors a kind of player can have."""
    return {norm(a['name']): a['name'] for a in players.abilities(group)}


def free_path(folder, name, end):
    """A file name nothing has yet: 'name.xlsx', 'name (2).xlsx' ..."""
    path, n = os.path.join(folder, name + end), 1
    while os.path.exists(path):
        n += 1
        path = os.path.join(folder, f'{name} ({n}){end}')
    return path


def inside(path, folder):
    try:
        return bool(folder) and os.path.commonpath([os.path.realpath(path), os.path.realpath(folder)]) == os.path.realpath(folder)
    except ValueError:      # another drive
        return False


class SheetsCtl(Part):
    SLICES = {'sheets': 'view'}
    CALLS = {'sheets_export': 'export', 'sheets_import': 'pick_file', 'sheets_import_path': 'import_path',
             'sheets_apply': 'apply', 'sheets_close': 'close'}

    def __init__(self, ctl):
        super().__init__(ctl)
        self.found = None       # what the read file would change: {name, csv, version, rows, changes, refused, notes}

    def view(self):
        f = self.found
        if f is None:
            return None
        return {'name': f['name'], 'rows': f['rows'], 'notes': f['notes'], 'busy': bool(self.ctl.busy),
                'changes': f['changes'][:SHOWN], 'changes_count': len(f['changes']),
                'refused': f['refused'][:SHOWN], 'refused_count': len(f['refused'])}

    def roster_changed(self):
        self.found = None

    def close(self):
        self.found = None
        self.ctl.changed('sheets')

    def _refuse(self, text):
        self.ctl.say(text, 'caution')
        return {'refused': text}

    # --- export --------------------------------------------------------------------------------------------------------
    def export(self, folder=None):
        """Write the open roster to a folder the player picks: {cancelled}, or {type: true} in browser mode (the page then
        asks for the folder)."""
        c = self.ctl
        if c.session is None:
            return self._refuse('Pick a roster in Settings first.')
        if folder is None:
            folder = c.host.pick(True)
            if folder is None:
                return {'type': True}
            if not folder:
                return {'cancelled': True}
        folder = str(folder).strip().strip('"')
        if not os.path.isabs(folder) or not os.path.isdir(folder):
            return self._refuse('That folder is not there. Pick another one.')
        if any(inside(folder, b.root) for b in c.builds.all()):
            return self._refuse("That folder is inside a game build. Pick one of your own, like Documents.")

        def work():
            with c.lock:
                name, rows = c.session.name, base_rows(c.session.roster, c.parts['ages'].births())
            data = xlsx.write(io.BytesIO(), book(rows))
            safe = ''.join(ch if ch.isalnum() or ch in ' -_()' else ' ' for ch in name).strip() or 'Roster'
            path = free_path(folder, f'{safe} {datetime.date.today().isoformat()}', '.xlsx')
            try:
                with open(path + '.tmp', 'wb') as f:
                    f.write(data)
                durable.replace(path + '.tmp', path)
            except OSError as err:
                try:
                    os.remove(path + '.tmp')
                except OSError:
                    pass
                raise SheetError(f'The spreadsheet could not be written there: {err.strerror or err}.') from err
            return path, len(rows)

        def done(made):
            c.host.log(f'Exported {made[1]} players to {made[0]}.')
            c.say(f'{made[1]} players written to {os.path.basename(made[0])}.', 'good')
        c.job('Writing the spreadsheet...', work, done, expected=(SheetError, core.CoreError))
        return None

    # --- import --------------------------------------------------------------------------------------------------------
    def pick_file(self):
        """Windows' file picker, then import_path. {type: true} in browser mode (the page then asks for the file)."""
        if self.ctl.session is None:
            return self._refuse('Pick a roster in Settings first.')
        path = self.ctl.host.pick(False, '', KINDS)
        if path is None:
            return {'type': True}
        return self.import_path(path) if path else {'cancelled': True}

    def import_path(self, path):
        """Read a file and show what it would change (a job). Nothing in the roster changes."""
        c = self.ctl
        if c.session is None:
            return self._refuse('Pick a roster in Settings first.')
        path = str(path).strip().strip('"')
        try:
            with open(path, 'rb') as f:
                data = f.read(xlsx.MAX_FILE + 1)
        except OSError as err:
            why = 'it is open in another program; close it there first' if isinstance(err, PermissionError) else 'it is not there'
            return self._refuse(f'That file cannot be read: {why}.')
        name = os.path.basename(path)
        c.job(f'Reading {name}...', lambda: self._look(name, data), self._looked, expected=(SheetError, core.CoreError))
        return None

    def _look(self, name, data):
        c = self.ctl
        sheets = read_book(data)
        with c.lock:
            r = c.session.roster
            got = read(sheets, base_rows(r, c.parts['ages'].births()))
            seen, version = r.preview_csv(got['csv']), c.parts['roster'].version()
        for text in seen['errors']:
            who = text.split(':')[0]
            got['refused'].append({'where': got['at'].get(who, ''), 'who': who, 'text': text.partition(': ')[2] or text})
        return {'name': name, 'csv': got['csv'], 'version': version, 'rows': got['rows'], 'notes': got['notes'],
                'refused': got['refused'], 'changes': [{'id': x['id'], 'who': x['name'], 'text': ', '.join(x['changes'])}
                                                       for x in seen['changes']]}

    def _looked(self, found):
        self.found = found
        n, bad = len(found['changes']), len(found['refused'])
        self.ctl.say(f"{found['name']}: {n} {'player changes' if n == 1 else 'players change'}, {bad} "
                     f"{'row is' if bad == 1 else 'rows are'} left out. Nothing is changed yet.")
        self.ctl.changed('sheets')

    def apply(self):
        """Make what the window shows, as one edit (a job)."""
        c, found = self.ctl, self.found
        if found is None or not found['changes']:
            return None

        def work():
            with c.lock:
                if c.parts['roster'].version() != found['version']:
                    raise SheetError('The roster changed since the file was read. Import it again.')
                return c.edit(lambda r: r.import_csv(found['csv']), tab='roster', in_job=True)

        def done(made):
            if 'error' in made:
                return
            self.found = None
            n = len(made['changes'])
            c.say(f"{n} {'player' if n == 1 else 'players'} changed from {found['name']}. One Undo in My edits takes it back.",
                  'good')
            c.changed('sheets', 'roster')
        c.job('Changing the players...', work, done, expected=(SheetError, core.CoreError))
        return None
