"""Apply the bundled Utah Mammoth team-colour edits to the game's roster databases (reversibly).

The bundled assets/utah/colours.json lists exact stock-value -> target-value edits for nhl_game and
initial_experience (team 22; #4D88C0 / #18181A palette). Existing stock values are required before
any edit, both databases are saved in one Suite write transaction, and the existing Suite undo/restore
puts the stock bytes back.
"""
import hashlib
import json
import os
import struct

from . import paths, suite_common
from .suite_common import SuiteError

PACKAGE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATCH_PATH = os.path.join(PACKAGE_DIR, 'assets', 'utah', 'colours.json')
GAME_DBS = ('nhl_game', 'initial_experience')
# Arena lighting: stadium 22 (Arizona) has three lights at Arizona red, which tint the ice and arena in Utah home games.
# Same-length swap, so the file size does not change.
STADIUM_LEGACY = 'gamedata/stadiumlighting.json'
STADIUM_STOCK = b'"red":1.0, "green":0.2, "blue": 0.2588235294'
STADIUM_UTAH = b'"red":0.302, "green":0.533, "blue": 0.753   '   # #4D88C0, padded to the same 44 bytes
STADIUM_COUNT = 3
MSG_STADIUM = ('Utah arena lighting: the stadium lighting file is not the stock one Overtime expects '
               '(it should hold the Arizona red exactly 3 times). Nothing was changed.')
MSG_MISSING = ("Overtime's bundled Utah colour data is missing or damaged. Reinstall Overtime. "
               'Nothing was changed.')
MSG_OWN = '{n} of this team that you set yourself {stay} as you set them.'


def load_patch(path=None):
    p = os.fspath(path) if path else PATCH_PATH
    try:
        with open(p, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        raise SuiteError(MSG_MISSING, 'utah_colours_asset') from exc
    if not isinstance(data, dict) or data.get('format') != 1 or not isinstance(data.get('targets'), list):
        raise SuiteError(MSG_MISSING, 'utah_colours_asset')
    out = {}
    for target in data['targets']:
        if not isinstance(target, dict) or target.get('db') not in GAME_DBS:
            continue  # optional savedata patch is not applied automatically
        edits = target.get('edits')
        if not isinstance(edits, list) or not edits:
            raise SuiteError(MSG_MISSING, 'utah_colours_asset')
        out[target['db']] = {'legacy_path': target.get('legacy_path', ''),
                             'edits': edits}
    if set(out) != set(GAME_DBS):
        raise SuiteError(MSG_MISSING, 'utah_colours_asset')
    return out


def load_savedata_patch(path=None):
    p = os.fspath(path) if path else PATCH_PATH
    try:
        with open(p, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        raise SuiteError(MSG_MISSING, 'utah_colours_asset') from exc
    for target in data.get('targets') or []:
        if isinstance(target, dict) and target.get('kind') == 'savedata_optional':
            edits = target.get('edits')
            if isinstance(edits, list) and edits:
                return edits
    raise SuiteError(MSG_MISSING, 'utah_colours_asset')


def _split_db(raw):
    """(database bytes, trailing bytes). Save slots carry an 18-byte trailer after the DB header length."""
    raw = bytes(raw)
    if raw[:4] == b'DB\x00\x08' and len(raw) >= 12:
        length = struct.unpack_from('<I', raw, 8)[0]
        if len(raw) == length:
            return raw, b''
        if len(raw) == length + 18:
            return raw[:length], raw[length:]
    return raw, b''


def _cell_reader(db):
    """read(tag, row, field) -> a number field, with the table list parsed once (get_cell parses it for every cell,
    which made the check of 1177 cells take most of its time there)."""
    from . import suite_t3db
    tables = suite_t3db._table_map(db)
    at = _rows_of(db)

    def read(tag, row, field):
        row = at(tag, row)
        table = tables.get(tag)
        info = suite_t3db._resolve_field(table, field, None) if table is not None else None
        if info is None or info['type'] != 3:
            raise SuiteError(f'Field {field} of table {tag} was not found.', 'field')
        _at, record = suite_t3db._record_bytes(db, table, row)
        suite_t3db._check_bit_span(table, info['offset'], info['bits'])
        return suite_t3db._read_bits(record, info['offset'], info['bits']) + info['rangelow']
    return read


def _rows_of(db):
    """at(tag, row) -> where the game's own row `row` is now. Gloves and helmet colours add rows to hHbv in the middle of
    the table (suite_gearcolours.py), each marked in its unused last bit: they are not counted."""
    from . import suite_gearcolours, suite_t3db
    table = suite_t3db._table_map(db).get(suite_gearcolours.TABLE)
    own = None
    if table is not None:
        size, start = table.row_size, table.rows
        own = [i for i in range(table.count) if not db[start + (i + 1) * size - 1] & 0x80]
        if len(own) == table.count:
            own = None

    def at(tag, row):
        return own[row] if own and tag == suite_gearcolours.TABLE and 0 <= row < len(own) else row
    return at


def plan_db(raw, edits, *, reverse=False, count_only=False):
    """Apply edits to one DB's bytes in memory; returns (new_bytes, changed_count, touched_tags).

    `reverse=True` puts the stock (`was`) values back where the current value equals the patched one. Save slots
    carrying their 18-byte trailer are handled transparently. `count_only=True` only reads: new_bytes is the input and
    changed_count what would be changed."""
    from . import suite_t3db
    original, trailer = _split_db(raw)
    suite_t3db.open_db(original)
    buf = bytearray(original)
    changed = 0
    at = _rows_of(original)
    read = _cell_reader(original) if count_only else lambda tag, row, field: suite_t3db.get_cell(buf, tag, at(tag, row), field)
    for item in edits:
        tag = item.get('tag')
        row = item.get('row')
        field = item.get('field')
        was = item.get('was')
        want = item.get('value')
        cur_expected = want if reverse else was
        target_value = was if reverse else want
        if not isinstance(tag, str) or not isinstance(row, int) or not isinstance(field, str):
            raise SuiteError(MSG_MISSING, 'utah_colours_asset')
        try:
            current = int(str(read(tag, row, field)).strip())
        except (SuiteError, ValueError) as exc:
            raise SuiteError(f"Utah team colours: {item.get('table', tag)} row {row} field {field} "
                             f'could not be read. Nothing was changed.', 'utah_colours_conflict') from exc
        if current == target_value:
            continue
        if current != cur_expected:
            raise SuiteError(
                f"Utah team colours: {item.get('table', tag)} row {row} field {item.get('name', field)} "
                f'has a value Overtime does not expect ({current}). Restore stock game files or undo the '
                'other change first; nothing was changed.', 'utah_colours_conflict')
        if not count_only:
            suite_t3db.set_cell(buf, tag, at(tag, row), field, target_value)
        changed += 1
    if count_only:
        return original + trailer, changed, []
    if not changed:
        return original + trailer, 0, []
    try:
        saved, touched = suite_t3db.save_db(buf, original)
    except SuiteError as exc:
        raise SuiteError(f'Utah team colours could not be saved: {exc}. Nothing was changed.',
                         'utah_colours_save') from exc
    return bytes(saved) + trailer, changed, list(touched)


def leave_own(raw, edits, own):
    """(the edits to make, how many are left out): a cell that still has the colour the player set on the Teams page (`own`:
    suite_keep.own_cells) stays as it is. Any other unexpected value still stops the whole update, in plan_db."""
    if not own:
        return edits, 0
    read, todo = _cell_reader(_split_db(raw)[0]), []
    for item in edits:
        cell = item.get('tag'), item.get('row'), item.get('field')
        if cell not in own or int(read(*cell)) != own[cell]:
            todo.append(item)
    return todo, len(edits) - len(todo)


def jersey_lists(db):
    """(the jersey lists of the nhl_game database's bytes, the same lists with the Utah colours on). The second is None when
    they are on already, or when a mod package has set the teams its own way."""
    from nhl24_core import jerseys
    lists = jerseys.read(db)
    try:
        edited, changed, _tags = plan_db(db, load_patch()['nhl_game']['edits'])
    except SuiteError:
        return lists, None
    return lists, jerseys.read(edited) if changed else None


def pick_lists(mine, lists, utah):
    """Which of the two a roster with the lists `mine` gets. Overtime puts the Utah colours back into the game a little after a
    Revert, so without them there now a roster must not go back to Arizona. One that has the Arizona colours keeps them."""
    from nhl24_core.jerseys import COLOURS, own_colours_off
    if utah is None:
        return lists
    stock, new = lists[COLOURS][2], utah[COLOURS][2]
    has = own_colours_off(mine, lists)                  # what a jersey added to a team brought moves the rows after it
    other = [i for i, row in enumerate(stock) if row != new[i]]
    return lists if other and all(i < len(has) and has[i] == stock[i] for i in other) else utah


def plan_stadium(raw, *, reverse=False):
    """(new_bytes, changed). Needs exactly STADIUM_COUNT stock lights; an already patched file is a no-op."""
    raw = bytes(raw)
    src, dst = (STADIUM_UTAH, STADIUM_STOCK) if reverse else (STADIUM_STOCK, STADIUM_UTAH)
    if raw.count(src) == STADIUM_COUNT and raw.count(dst) == 0:
        out = raw.replace(src, dst)
        if len(out) != len(raw):
            raise SuiteError(MSG_STADIUM, 'utah_stadium')
        return out, STADIUM_COUNT
    if raw.count(dst) == STADIUM_COUNT and raw.count(src) == 0:
        return raw, 0
    raise SuiteError(MSG_STADIUM, 'utah_stadium')


def check_game(root, index, *, oodle=None, step=None, own=None):
    """Read-only: are the Utah colours really in this game? Reads both databases and the arena lighting and asks the same
    planner Apply uses what is left to change -> {'state': 'applied' | 'partly' | 'missing' | 'other', 'left', 'total',
    'lighting': 'applied' | 'missing' | 'other', 'problem', 'own'}. 'other': a cell holds neither the stock nor the Utah value.
    `own`: as in apply_to_game; the answer's 'own' counts the cells left out for it.
    `step(done, of)` is called before each of the three files is read."""
    from . import suite_gearcolours, suite_legacy, suite_t3db
    patch = load_patch()
    gear = suite_gearcolours.own_cells(root)
    left = total = kept = 0
    problem = ''
    for number, db_name in enumerate(GAME_DBS):
        if step:
            step(number, len(GAME_DBS) + 1)
        raw = suite_t3db.read_game_db(root, index, db_name, oodle=oodle)
        edits, n = leave_own(raw, patch[db_name]['edits'],
                             {**gear.get(db_name, {}), **((own or {}) if db_name == 'nhl_game' else {})})
        kept += n
        total += sum(e['was'] != e['value'] for e in edits)      # one bundled cell is the same in both
        try:
            left += plan_db(raw, edits, count_only=True)[1]
        except SuiteError as exc:
            if getattr(exc, 'code', '') != 'utah_colours_conflict':
                raise
            problem = problem or str(exc)
    if step:
        step(len(GAME_DBS), len(GAME_DBS) + 1)
    try:
        lighting = 'missing' if plan_stadium(suite_legacy.read_legacy(root, index, STADIUM_LEGACY, oodle=oodle))[1] else 'applied'
    except SuiteError:
        lighting = 'other'
    state = 'other' if problem else 'applied' if not left else 'missing' if left == total else 'partly'
    return {'state': state, 'left': left, 'total': total, 'lighting': lighting, 'problem': problem, 'own': kept}


def apply_to_game(root, index, *, oodle=None, backups_dir=None, progress=None, cancelled=None, own=None, **tx):
    """Read both DBs, apply the bundled colour edits, and write them in one Suite transaction. `own` (suite_keep.own_cells): the
    colours the player set on the Teams page; they stay, and 'notes' says so."""
    from . import suite_gearcolours, suite_legacy, suite_t3db
    root = os.path.abspath(str(root))
    if suite_common.is_s_path(root):
        raise SuiteError(suite_common.MSG_S_DRIVE, 's_drive')
    patch = load_patch()
    gear = suite_gearcolours.own_cells(root)
    originals = {}
    patched = {}
    counts = {}
    touched = []
    kept = 0
    for db_name in GAME_DBS:
        raw = suite_t3db.read_game_db(root, index, db_name, oodle=oodle,
                                      progress=progress, cancelled=cancelled)
        originals[db_name] = raw
        edits, n = leave_own(raw, patch[db_name]['edits'],
                             {**gear.get(db_name, {}), **((own or {}) if db_name == 'nhl_game' else {})})
        kept += n
        saved, changed, tags = plan_db(raw, edits)
        patched[db_name] = saved
        counts[db_name] = changed
        touched.extend(tags)
    changed_total = sum(counts.values())
    notes = [MSG_OWN.format(n='1 colour' if kept == 1 else f'{kept} colours', stay='stays' if kept == 1 else 'stay')] if kept else []
    stadium_new, stadium_changed = None, 0
    try:
        stadium_raw = suite_legacy.read_legacy(root, index, STADIUM_LEGACY, oodle=oodle)
        stadium_new, stadium_changed = plan_stadium(stadium_raw)
    except SuiteError as exc:
        # The arena lighting is a side part: a missing or non-stock file must not stop the database colours.
        if getattr(exc, 'code', '') == 'utah_stadium':
            notes.append('The arena lighting was left as it is: it is not the stock file Overtime expects '
                         '(another mod may have changed it).')
        else:
            notes.append('The arena lighting was left as it is: its file could not be read from the game.')
    counts['stadiumlighting'] = stadium_changed
    changed_total += stadium_changed
    if not changed_total:
        return {'changed': 0, 'noop': True, 'already': True, 'style': 'utah-colours',
                'counts': counts, 'touched': sorted(set(touched)), 'notes': notes}
    files = {}
    for db_name in GAME_DBS:
        if counts[db_name]:
            rel = patch[db_name]['legacy_path'] or suite_t3db.legacy_db_name(db_name)
            files[rel] = patched[db_name]
    if stadium_changed:
        files[STADIUM_LEGACY] = stadium_new
    if backups_dir is None:
        backups_dir = paths.app_path(paths.BACKUPS, 'suite')
    res = suite_legacy.replace_legacy(
        root, index, files, backups_dir=backups_dir, oodle=oodle, progress=progress,
        cancelled=cancelled, kind='utah-colours', note='Utah Mammoth team colours', **tx)
    if res.get('noop') or not res.get('changed'):
        return {'changed': 0, 'noop': True, 'already': True, 'style': 'utah-colours',
                'counts': counts, 'touched': sorted(set(touched)), 'notes': notes}
    out = dict(res)
    out.update({'style': 'utah-colours', 'counts': counts, 'touched': sorted(set(touched)), 'notes': notes,
                'changed_cells': changed_total,
                'sha256': {name: hashlib.sha256(patched[name]).hexdigest() for name in GAME_DBS}})
    return out


def apply_to_saves(savedata_dirs, *, reverse=False, backups_root=None):
    """Patch/revert the Utah colours inside existing RosterCustom* saves (backup kept by slots.write).

    Returns a list of per-save dicts. A save whose values are not the expected stock/patched values is skipped with a
    plain problem instead of failing the whole update."""
    from nhl24_core import slots
    edits = load_savedata_patch()
    backups_root = backups_root or paths.app_path(paths.BACKUPS)
    results = []
    seen = set()
    for savedata_dir in savedata_dirs:
        if not savedata_dir or not os.path.isdir(savedata_dir):
            continue
        key = os.path.normcase(os.path.abspath(savedata_dir))
        if key in seen:
            continue
        seen.add(key)
        for item in slots.list_slots(savedata_dir):
            slot = item.get('slot', '')
            if not item.get('readable'):
                results.append({'slot': slot, 'changed': 0, 'problem': item.get('problem') or 'not readable'})
                continue
            try:
                save = slots.read(item['folder'])
                saved, changed, tags = plan_db(save.db, edits, reverse=reverse)
            except (SuiteError, Exception) as exc:  # noqa: BLE001
                results.append({'slot': slot, 'changed': 0, 'problem': str(exc)})
                continue
            if not changed:
                results.append({'slot': slot, 'changed': 0, 'tags': tags})
                continue
            try:
                slots.write_and_read(save, saved, savedata_dir, slot, backups_root,
                                     reason='utah-colours', expect=save.seal, overwrite=False)
                check = slots.read(slots.slot_path(savedata_dir, slot))
                ok = bytes(check.db) == bytes(saved)
            except Exception as exc:  # noqa: BLE001
                results.append({'slot': slot, 'changed': 0, 'problem': str(exc)})
                continue
            results.append({'slot': slot, 'changed': changed, 'tags': tags, 'ok': ok,
                            'problem': '' if ok else 'the save did not read back the same'})
    return results

def apply_to_roster(roster):
    """Patch the Utah colours into an open roster's database as one undoable edit (not saved)."""
    edits = load_savedata_patch()
    seen = {}

    def work(world):
        raw = bytes(world.db)
        saved, changed, tags = plan_db(raw, edits)
        seen.update(changed_cells=changed, tags=list(tags))
        if not changed:
            return 'Utah colours are already in this roster.', [], []
        utah = getattr(world, 'utah_display', False)
        world.db[:] = saved
        world.__init__(world.db)
        world.utah_display = utah
        return (f'Utah team colours: {changed} colour values written into this roster.',
                [f'{changed} colour values updated'], [])

    made = roster._edit('utah-colours', work)
    return {**made, **seen}
