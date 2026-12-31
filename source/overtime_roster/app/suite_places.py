"""Where the name and the back numbers sit on one outfit's jersey (its stamp_jersey_ file): a little lower or higher, and the
digits or letters closer together. Not proven in the game.

The stamp is an EBX file of one outfit with the XML list of places inside (suite_stamp reads it). Only digits of ty and fsx are
written over, so its length stays; it is stored again as a block, added to the .cas file, and the outfit's one bundle entry and
its SHA-1 in the bundle's list are pointed at it. Writing, backup and undo are the Suite's (suite_engine, suite_restore).
A copy of the same file in the base game, under an update's, is never used by the game and is left as it is.

ty counts from the sheet's bottom. The back lies upside down on the sheet, so which way is "down" on the player, and how much
of the sheet one centimetre is, comes from the jersey's 3D model (per_cm). Narrower places need letter shapes that are drawn
wider (the Studio's painter does that): the draft holds that sheet as LETTERING, and apply() writes it together with the places.
"""
import hashlib
import json
import os
import re
import struct

from . import paths, suite_engine, suite_gen4b, suite_restore, suite_stamp, suite_texture
from .suite_common import SuiteError
from .suite_placesread import LETTERING, LIMITS, SPOTS, per_cm  # noqa: F401 (callers take them from here)

KIND = 'places'
CLOSER = {'name': 'nameCloser', 'number_back': 'closer'}
DOWN = {'name': 'nameDown', 'number_back': 'numberDown'}
MSG_NONE = 'This outfit has no list of places for name and numbers, so they cannot be moved. Untick that box, or pick another outfit.'
MSG_SHARED = 'This outfit shares its places with another one, so nothing was changed.'
MSG_ASK = 'Say how far down (-6 to 10 cm) or how much closer (0 to 0.4) name and numbers go.'
MSG_SHEET = 'The closer digits need the lettering picture from the draft, and it was not there. Nothing was changed.'
MSG_FORM = 'The list of places of this outfit is written in a way Overtime does not change. Nothing was changed.'
MSG_OLD = 'Something changed since this was looked at, so nothing was written. Look at it again.'
MSG_NEWER = 'The places were changed again later. Put that change back first.'
SAY = ['Only this outfit changes.', 'This has not been tried in the game yet: look at the back of a player in this outfit.']


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _stamp(game, slot):
    """(stamp's name, index entry, stored bytes, decoded bytes)."""
    index = game['index']
    name = suite_stamp.stamp_name(index, slot)
    if name is None:
        raise SuiteError(MSG_NONE, 'places_none')
    entry = index['ebx'][name]
    try:
        stored = bytes(suite_gen4b.read_location(index, entry['loc']))
        data = bytes(suite_gen4b.ChunkBlocks.decode_or_raw(stored, game.get('oodle')))
    except (OSError, KeyError, TypeError, ValueError) as exc:
        raise SuiteError(suite_stamp.MSG_STAMP, 'stamp') from exc
    return name, entry, stored, data


def _values(data):
    """{spot: {field: (value, start, end)}} of the jersey's name and back number."""
    block = re.search(rb'<jersey>(.*?)</jersey>', data, re.S)
    out = {}
    for one in re.finditer(rb'<hotspot\s[^<>]*/>', block.group(1) if block else b''):
        attrs = {m.group(1).decode('latin-1'): m for m in re.finditer(rb'(?<!\w)(\w+)="([^"]*)"', one.group(0))}
        name = attrs['name'].group(2).decode('latin-1') if 'name' in attrs else ''
        if name not in SPOTS or name in out:
            continue
        at = block.start(1) + one.start()
        got = {}
        for field in ('tx', 'ty', 'sx', 'sy', 'fsx', 'fsy', 'ftx', 'fty'):
            m = attrs.get(field)
            if m:
                try:
                    got[field] = (float(m.group(2)), at + m.start(2), at + m.end(2))
                except ValueError:
                    raise SuiteError(suite_stamp.MSG_STAMP, 'stamp') from None
        out[name] = got
    if not out:
        raise SuiteError(MSG_NONE, 'places_none')
    return out


def read(game, slot):
    """{'name': {tx, ty, sx, sy, fsx, fsy, ftx, fty}, 'number_back': {...}} of the outfit's jersey, as in the game now."""
    return {spot: {k: v[0] for k, v in got.items()} for spot, got in _values(_stamp(game, slot)[3]).items()}


def _asked(letters):
    out = {}
    if not isinstance(letters, dict):
        raise SuiteError(MSG_ASK, 'places')
    for key, (low, high) in LIMITS.items():
        value = letters.get(key)
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
            raise SuiteError(MSG_ASK, 'places')
        out[key] = float(value)
    sheet = letters.get('sheet')
    if sheet is not None and sheet != LETTERING:
        raise SuiteError(MSG_ASK, 'places')
    if not out:
        raise SuiteError(MSG_ASK, 'places')
    return out, sheet


def _record(entry):
    """The recipe of one of our edits."""
    from . import suite_keep
    return suite_keep.recipe_of(entry) or {}


def _ours(root, name):
    """The recipe of the newest of our edits of this stamp that is still in the game, or {}."""
    from . import suite_keep
    try:
        entries = suite_keep.in_place(suite_keep.live(root)['entries'])
    except (SuiteError, OSError, KeyError, TypeError, ValueError):
        return {}
    for _entry, recipe in reversed(list(entries)):
        if recipe and recipe.get('kind') == KIND and recipe.get('stamp') == name:
            return recipe
    return {}


def _text(value, old):
    """`value` written in as many characters as `old` has."""
    text = old.decode('latin-1')
    digits = len(text) - text.index('.') - 1 if '.' in text else 0
    new = f'{value:.{digits}f}'
    if not digits or len(new) != len(text):
        raise SuiteError(MSG_FORM, 'places_form')
    return new.encode('latin-1')


def _written(data, wanted):
    """`data` with {spot: {field: value}} written over the old digits."""
    found, out = _values(data), bytearray(data)
    for spot, fields in wanted.items():
        for field, value in fields.items():
            if spot not in found or field not in found[spot]:
                raise SuiteError(MSG_FORM, 'places_form')
            _v, a, b = found[spot][field]
            out[a:b] = _text(value, data[a:b])
    return bytes(out)


def plan(game, slot, letters, *, folder=None):
    """What apply() will do; nothing is written. `game`: {'root', 'index'}; `slot`: the jersey's _color texture; `letters`:
    kit.json's 'places' {nameDown, numberDown (cm), closer, nameCloser, sheet}; `folder`: the draft's, when there is a sheet."""
    asked, sheet = _asked(letters)
    name, entry, stored, data = _stamp(game, slot)
    if any(n != name and e.get('loc') == entry['loc'] for n, e in game['index']['ebx'].items()):
        raise SuiteError(MSG_SHARED, 'places_shared')
    found = _values(data)
    now = {spot: {f: found[spot][f][0] for f in ('ty', 'fsx') if f in found[spot]} for spot in found}
    mine = _ours(game['root'], name)
    base = mine['base'] if mine.get('wrote') == now else now           # ours already: move from the game's own, not further
    places = {spot: {k: v[0] for k, v in got.items()} for spot, got in found.items()}
    scale = per_cm(game['index'], slot, places) if any(asked.get(DOWN[s]) for s in found) else {}
    wanted = {}
    for spot in found:
        down, closer = asked.get(DOWN[spot], 0), asked.get(CLOSER[spot], 0)
        wanted[spot] = {}
        if 'ty' in base[spot]:
            wanted[spot]['ty'] = round(base[spot]['ty'] + down * scale.get(spot, 0), 4)
        if 'fsx' in base[spot]:
            wanted[spot]['fsx'] = round(base[spot]['fsx'] * (1 - closer), 4)
    new = _written(data, wanted)
    font = None
    if sheet:
        picture = os.path.join(folder, sheet) if folder else ''
        leaf = str(slot).rpartition('/')[2][len('jersey_'):]
        one = f"{str(slot).rpartition('/')[0]}/font_{leaf}"
        if not os.path.isfile(picture) or one not in (game['index'].get('res') or {}):
            raise SuiteError(MSG_SHEET, 'places_sheet')
        with open(picture, 'rb') as f:
            font = {'slot': one, 'path': picture, 'sha256': _sha(f.read())}
    return {'slot': slot, 'stamp': name, 'letters': dict(letters), 'folder': folder, 'base': base, 'wrote': wanted,
            'changed': new != data, 'font': font, 'file': _sha(data), 'says': list(SAY)}


def plan_stamp(root, index, name, new, *, oodle=None):
    """The Suite write plan that puts `new` (as long as the old) in place of one EBX file; no write here."""
    root_abs = os.path.abspath(str(root))
    fresh, raw_tocs = suite_gen4b._parse_fresh_tocs(root_abs)
    entry = index['ebx'][name]
    bundle = index['bundles'][entry['bundle_id']]
    toc_rel = bundle['toc']
    if toc_rel not in fresh:
        raise SuiteError(suite_gen4b.TOC_CHANGED_MESSAGE, 'toc_changed')
    walk = suite_gen4b.walk_bundle_record(fresh[toc_rel].data, bundle['record_at'])
    head, mine = walk[0], walk[1 + entry['index']]
    loc = entry['loc']
    if any(mine[k] != loc[k] for k in ('patch', 'catalog', 'cas', 'offset', 'size')) or mine['pair_pos'] != entry['pair_pos']:
        raise SuiteError(suite_gen4b.TOC_CHANGED_MESSAGE, 'toc_changed')
    man_cas = suite_gen4b.cas_rel(root_abs, head['patch'], head['catalog'], head['cas'])
    cas = suite_gen4b.cas_rel(root_abs, mine['patch'], mine['catalog'], mine['cas'])
    manifest = bytearray(suite_gen4b._read_cas_strict(root_abs, man_cas, head['offset'], head['size']))
    stored = suite_gen4b._read_cas_strict(root_abs, cas, mine['offset'], mine['size'])
    if len(suite_gen4b.ChunkBlocks.decode_or_raw(stored, oodle)) != len(new):
        raise SuiteError(suite_gen4b.SIZE_MESSAGE, 'size')
    packed = suite_gen4b._encode_replacement(stored, new, oodle)
    ends = {}

    def alloc(rel, data):
        at = ends.setdefault(rel, suite_gen4b._cas_len_required(root_abs, rel))
        ends[rel] = at + len(data)
        return at
    at = alloc(cas, packed)
    sha_at = entry['sha1_rel']
    manifest[sha_at:sha_at + 20] = hashlib.sha1(packed).digest()
    man_at = alloc(man_cas, manifest)
    raw = raw_tocs[toc_rel]
    toc = bytearray(raw)
    struct.pack_into('>II', toc, mine['pair_pos'], at, len(packed))
    struct.pack_into('>II', toc, head['pair_pos'], man_at, len(manifest))
    appended = [(cas, packed), (man_cas, bytes(manifest))]
    appends = {}
    for rel, data in appended:
        appends[rel] = appends.get(rel, 0) + len(data)
    after = {'toc_written': [toc_rel],
             'toc_after': [{'rel': rel, 'sha256': suite_engine._sha256_bytes(bytes(toc) if rel == toc_rel else raw_tocs.get(rel, b''))}
                           for rel, _p in suite_gen4b.list_tocs(root_abs)],
             'cas_after': [{'rel': rel, 'length': suite_gen4b._cas_len_required(root_abs, rel) + appends.get(rel, 0)}
                           for rel, _p in suite_gen4b.list_cas(root_abs)]}

    def readback():
        with open(suite_engine.safe_rel(root_abs, toc_rel), 'rb') as f:
            now = suite_gen4b.walk_bundle_record(f.read(), bundle['record_at'])[1 + entry['index']]
        got = suite_gen4b._read_cas_strict(root_abs, cas, now['offset'], now['size'])
        if bytes(suite_gen4b.ChunkBlocks.decode_or_raw(got, oodle)) != new:
            raise SuiteError(suite_gen4b.READBACK_MESSAGE, 'readback')

    return {'items': [name], 'appends': appends, 'appended': appended, 'toc_writes': {toc_rel: bytes(toc)},
            'toc_before': {toc_rel: suite_engine._sha256_bytes(raw)}, 'toc_bytes': sum(map(len, raw_tocs.values())),
            'after_state': after, 'readback': readback, 'changed': True}


def apply(game, planned, *, oodle=None, backups_dir=None, build_roots=None, progress=None, cancelled=None):
    """Writes a plan(): the lettering sheet first when it has one, then the places, each with its backup. Returns {'changed',
    'dir'} ('dir' is what undo() takes), or {'changed': 0, 'noop': True} when the game is like this already."""
    root = game['root']
    problem = suite_engine.game_problem(root, build_roots=build_roots)
    if problem:
        raise SuiteError(problem, 'process')
    fresh = plan(game, planned['slot'], planned['letters'], folder=planned['folder'])
    if fresh['file'] != planned['file'] or fresh['font'] != planned['font']:
        raise SuiteError(MSG_OLD, 'plan')
    font = fresh['font']
    mine = _ours(root, fresh['stamp'])
    sheet_there = not font or mine.get('sheet_sha256') == font['sha256']
    if not fresh['changed'] and sheet_there:
        return {'changed': 0, 'noop': True}
    backups = backups_dir or paths.app_path(paths.BACKUPS, 'suite')
    cache = paths.app_path(paths.CACHE, 'suite', 'index')
    done = None
    held = game['index'], game.get('key')           # the index of the files; each write here brings it up to date
    if font and not sheet_there:
        done = suite_texture.apply_textures(root, backups, game['index'], [(font['slot'], font['path'])], oodle=oodle,
                                            build_roots=build_roots, cache_dir=cache, progress=progress, cancelled=cancelled,
                                            note='Lettering for name and numbers', known_index=lambda _root: held, follow=True)
        if done.get('index'):
            held = done['index'], done['index_key']
    if not fresh['changed']:
        return done or {'changed': 0, 'noop': True}
    name = fresh['stamp']
    recipe = {'kind': KIND, 'what': 'Name and numbers moved', 'slot': fresh['slot'], 'stamp': name, 'base': fresh['base'],
              'wrote': fresh['wrote'], 'sheet_sha256': font['sha256'] if font else None,
              'font_backup': os.path.basename(done['dir']) if done and done.get('dir') else None}

    def planner(ctx):
        now = _stamp({'root': root, 'index': ctx['index'], 'oodle': oodle}, fresh['slot'])[3]
        if _sha(now) != fresh['file']:
            raise SuiteError(MSG_OLD, 'plan')
        return plan_stamp(root, ctx['index'], name, _written(now, fresh['wrote']), oodle=oodle)
    try:
        return suite_engine.write_transaction(root, backups, KIND, f'Name and numbers: {name.rpartition("/")[2]}', planner,
                                              mod=recipe, build_roots=build_roots, oodle=oodle, cache_dir=cache,
                                              progress=progress, cancelled=cancelled, known_index=lambda _root: held,
                                              follow=True)
    except Exception:
        if done and done.get('dir'):
            suite_restore.restore(root, name=os.path.basename(done['dir']), build_roots=build_roots)
        raise


def plan_back(root, index, recipe, *, oodle=None):
    """For suite_restore: the write plan that puts one edit's old values back, when they are still the ones it wrote."""
    name = recipe['stamp']
    data = _stamp({'root': root, 'index': index, 'oodle': oodle}, recipe['slot'])[3]
    found = _values(data)
    if any(found[s][f][0] != v for s, fields in recipe['wrote'].items() for f, v in fields.items()):
        raise SuiteError(MSG_NEWER, 'undo_conflict')
    return plan_stamp(root, index, name, _written(data, recipe['base']), oodle=oodle)


def undo(root, ident, *, build_roots=None, progress=None, cancelled=None, known_index=None, follow=False):
    """Takes one apply() back, by its result's 'dir': the places, and the lettering sheet that went in with them."""
    wanted = os.path.basename(str(ident))
    entry = next((e for e in suite_restore.history(root) if os.path.basename(str(e['dir'])) == wanted), None)
    font = _record(entry).get('font_backup') if entry else None
    out = suite_restore.restore(root, name=wanted, build_roots=build_roots, progress=progress, cancelled=cancelled,
                                known_index=known_index, follow=follow)
    if font:
        held = (out['index'], out['index_key']) if out.get('index') else None
        after = suite_restore.restore(root, name=font, build_roots=build_roots, progress=progress, cancelled=cancelled,
                                      known_index=(lambda _root: held) if held else known_index, follow=follow)
        out = {**out, 'index': after.get('index'), 'index_key': after.get('index_key')}
    return out
