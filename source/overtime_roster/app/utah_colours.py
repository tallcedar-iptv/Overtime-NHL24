"""Apply the bundled Utah Mammoth team-colour edits to the game's roster databases (reversibly).

The bundled assets/utah/colours.json lists exact stock-value -> target-value edits for nhl_game and
initial_experience (team 22; #4D88C0 / #18181A palette). Existing stock values are required before
any edit, both databases are saved in one Suite write transaction, and the existing Suite undo/restore
puts the stock bytes back.
"""
import hashlib
import json
import os

from . import paths, suite_common
from .suite_common import SuiteError

PACKAGE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATCH_PATH = os.path.join(PACKAGE_DIR, 'assets', 'utah', 'colours.json')
GAME_DBS = ('nhl_game', 'initial_experience')
MSG_MISSING = ("Overtime's bundled Utah colour data is missing or damaged. Reinstall Overtime. "
               'Nothing was changed.')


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


def plan_db(raw, edits):
    """Apply edits to one DB's bytes in memory; returns (new_bytes, changed_count, touched_tags)."""
    from . import suite_t3db
    original = bytes(raw)
    suite_t3db.open_db(original)
    buf = bytearray(original)
    changed = 0
    for item in edits:
        tag = item.get('tag')
        row = item.get('row')
        field = item.get('field')
        was = item.get('was')
        want = item.get('value')
        if not isinstance(tag, str) or not isinstance(row, int) or not isinstance(field, str):
            raise SuiteError(MSG_MISSING, 'utah_colours_asset')
        try:
            current = int(str(suite_t3db.get_cell(buf, tag, row, field)).strip())
        except (SuiteError, ValueError) as exc:
            raise SuiteError(f"Utah team colours: {item.get('table', tag)} row {row} field {field} "
                             f'could not be read. Nothing was changed.', 'utah_colours_conflict') from exc
        if current == want:
            continue
        if current != was:
            raise SuiteError(
                f"Utah team colours: {item.get('table', tag)} row {row} field {item.get('name', field)} "
                f'has a value Overtime does not expect ({current}). Restore stock game files or undo the '
                'other change first; nothing was changed.', 'utah_colours_conflict')
        suite_t3db.set_cell(buf, tag, row, field, want)
        changed += 1
    if not changed:
        return original, 0, []
    try:
        saved, touched = suite_t3db.save_db(buf, original)
    except SuiteError as exc:
        raise SuiteError(f'Utah team colours could not be saved: {exc}. Nothing was changed.',
                         'utah_colours_save') from exc
    return bytes(saved), changed, list(touched)


def apply_to_game(root, index, *, oodle=None, backups_dir=None, progress=None, cancelled=None, **tx):
    """Read both DBs, apply the bundled colour edits, and write them in one Suite transaction."""
    from . import suite_legacy, suite_t3db
    root = os.path.abspath(str(root))
    if suite_common.is_s_path(root):
        raise SuiteError(suite_common.MSG_S_DRIVE, 's_drive')
    patch = load_patch()
    originals = {}
    patched = {}
    counts = {}
    touched = []
    for db_name in GAME_DBS:
        raw = suite_t3db.read_game_db(root, index, db_name, oodle=oodle,
                                      progress=progress, cancelled=cancelled)
        originals[db_name] = raw
        saved, changed, tags = plan_db(raw, patch[db_name]['edits'])
        patched[db_name] = saved
        counts[db_name] = changed
        touched.extend(tags)
    changed_total = sum(counts.values())
    if not changed_total:
        return {'changed': 0, 'noop': True, 'already': True, 'style': 'utah-colours',
                'counts': counts, 'touched': sorted(set(touched))}
    files = {}
    for db_name in GAME_DBS:
        rel = patch[db_name]['legacy_path'] or suite_t3db.legacy_db_name(db_name)
        files[rel] = patched[db_name]
    if backups_dir is None:
        backups_dir = paths.app_path(paths.BACKUPS, 'suite')
    res = suite_legacy.replace_legacy(
        root, index, files, backups_dir=backups_dir, oodle=oodle, progress=progress,
        cancelled=cancelled, kind='utah-colours', note='Utah Mammoth team colours', **tx)
    if res.get('noop') or not res.get('changed'):
        return {'changed': 0, 'noop': True, 'already': True, 'style': 'utah-colours',
                'counts': counts, 'touched': sorted(set(touched))}
    out = dict(res)
    out.update({'style': 'utah-colours', 'counts': counts, 'touched': sorted(set(touched)),
                'changed_cells': changed_total,
                'sha256': {name: hashlib.sha256(patched[name]).hexdigest() for name in GAME_DBS}})
    return out
