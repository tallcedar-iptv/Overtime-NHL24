"""What Suite edits need to be made again: kept when an edit is written, and used when a mod package made Overtime take the
edit off (putback_ctl.py). docs/CONTRACT.md "Suite".

Each write keeps a small recipe in its own snapshot.json (`mod`), and the pictures and movies it used in suite/edits, named
after their SHA-256. An edit goes back only by being made again from its recipe through suite_engine.write_transaction: the
game files under it have changed, so no old game byte is ever copied over them. Edits written by an Overtime that kept no
recipe are read back from the game while they are still in it; what cannot be read for certain is only named.
"""
import hashlib
import json
import os
import re
import time

from . import paths, suite_bc, suite_centerice, suite_common, suite_engine, suite_gen4b, suite_legacy, suite_scorebug, suite_texture
from .suite_common import SuiteError

UTAH = 'utah-colours'
TEXTURES = 'textures'
RESTORED = 'restored'               # one edit taken out by itself (suite_restore.py)
BLOB_DAYS = 30                      # a kept file nothing names any more is deleted after this many days
BLOB = re.compile(r'[0-9a-f]{64}(\.[a-z0-9]{1,5})?')
ICE_NOTE = re.compile(r'Center ice slot (\d+)')

WHY_ICE = 'The picture could not be read back from the game. Put it in again on Suite, Center Ice.'
WHY_BUG = 'Its settings could not be read back from the game. Write it again on Suite, Scorebug.'
WHY_TEXTURES = ('An older Overtime put these in and did not keep the pictures. Your mod list is still there: press Apply on '
                'Suite, Mods & restore.')
WHY_DB = 'Make these changes again on Suite, Teams & DB.'
WHY_OTHER = 'Overtime does not know how to make this change again.'
WHY_GEAR = 'Set these glove and helmet colours again.'
MSG_GONE = 'The picture or movie Overtime kept for this is missing or damaged.'


# --- the kept files ---------------------------------------------------------------------------------------------------
def _folder():
    return paths.app_path('suite', 'edits')


_tidied = False


def _keep(data, ext=''):
    global _tidied
    if not _tidied:                     # once per run: not everyone installs a package and answers its note
        _tidied = True
        tidy()
    data, ext = bytes(data), ext.lower()
    name = hashlib.sha256(data).hexdigest() + (ext if re.fullmatch(r'\.[a-z0-9]{1,5}', ext) else '')
    path = os.path.join(_folder(), name)
    if not os.path.isfile(path) or os.path.getsize(path) != len(data):
        os.makedirs(_folder(), exist_ok=True)
        suite_common.write_atomic(path, data)
    return name


def _kept(name):
    """The path of a kept file that is there and whole."""
    path = os.path.join(_folder(), name) if isinstance(name, str) and BLOB.fullmatch(name) else ''
    try:
        with open(path, 'rb') as f:
            if hashlib.sha256(f.read()).hexdigest() == name[:64]:
                return path
    except OSError:
        pass
    raise SuiteError(MSG_GONE, 'kept')


def shown_as(name):
    """The type a browser shows a kept picture as, or '' for one it cannot show."""
    return {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.bmp': 'image/bmp'}.get(
        os.path.splitext(name)[1]) if isinstance(name, str) and BLOB.fullmatch(name) else ''


def picture(name):
    """(bytes, type) of a kept picture for the page's list, or None."""
    try:
        return (_read(_kept(name)), shown_as(name)) if shown_as(name) else None
    except (SuiteError, OSError):
        return None


def _read(path):
    with open(path, 'rb') as f:
        return f.read()


def _names_in(value):
    """Every kept file a recipe or a list of recipes names."""
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        return set().union(*map(_names_in, value))
    return {value} if isinstance(value, str) and BLOB.fullmatch(value) else set()


def tidy():
    """Deletes kept files that no edit in a game and no open notice names any more."""
    try:
        used, folder = set(), _folder()
        names = os.listdir(folder)
        for name in names:
            if name.startswith('off-') and name.endswith('.json'):
                with open(os.path.join(folder, name), encoding='utf-8') as f:
                    used |= _names_in(json.load(f))
        backups = paths.app_path(paths.BACKUPS, 'suite')
        for name in os.listdir(backups) if os.path.isdir(backups) else ():
            if name.startswith('undo-') and name.endswith('.json'):
                with open(os.path.join(backups, name), encoding='utf-8') as f:
                    for entry in json.load(f)['entries']:
                        used |= _names_in(recipe_of(entry) or {})
        for name in names:
            path = os.path.join(folder, name)
            if BLOB.fullmatch(name) and name not in used and os.path.getmtime(path) < time.time() - BLOB_DAYS * 86400:
                os.remove(path)
    except (OSError, ValueError, KeyError, TypeError):
        pass                            # one record that cannot be read: nothing is thrown away


# --- recipes, kept with each write ------------------------------------------------------------------------------------
def _recipe(make):
    """A write never fails because its recipe could not be kept: then the edit is read back from the game later."""
    try:
        return make()
    except (SuiteError, OSError, KeyError, TypeError, ValueError):
        return None


def for_centerice(slot, image):
    return _recipe(lambda: {'kind': 'centerice', 'slot': int(slot),
                            'image': _keep(suite_centerice.image_png(image), '.png')})


def for_scorebug(style, settings, source, movie):
    """`source`: where the style movie came from; the bundled one is not kept, any other is."""
    return _recipe(lambda: {'kind': 'scorebug', 'style': style, 'settings': suite_scorebug.settings_string(settings),
                            **({} if source == 'bundled' else {'movie': _keep(movie, '.gfx')})})


def for_textures(replacements):
    def keep(path):
        with open(path, 'rb') as f:
            return _keep(f.read(), os.path.splitext(path)[1])

    def make():
        out = {}
        for slot, spec in replacements:
            out[slot] = {'source': keep(spec['source']) if spec.get('source') else '',
                         'layers': {str(k): keep(p) for k, p in (spec.get('layers') or {}).items()},
                         **({'keep_alpha': True} if spec.get('keep_alpha') else {})}
        return {'kind': TEXTURES, 'pictures': out}
    return _recipe(make)


def note_same(recipe, plan):
    """Once suite_texture.plan_textures has planned a write: its recipe also names the pictures the game had already. Those are
    in the game because of an older edit."""
    if recipe and recipe.get('kind') == TEXTURES and recipe.get('pictures'):
        moved = {item['guid'] for item in plan.get('items') or () if item.get('changed')}
        recipe['same'] = sorted(s for s, guid in plan['slots'].items() if s in recipe['pictures'] and suite_gen4b._canon_guid(guid) not in moved)


def for_db(name, what='', cells=()):
    """`what`: the change in plain words, for the list on Mods & restore. `cells`: [[table, row, field, value]] it wrote."""
    return {'kind': 'db', 'db': name, 'what': what, 'cells': [list(c) for c in cells]}


def own_cells(root):
    """{(table, row, field): value} the player set on the Teams page in nhl_game and that is in the game, by the undo list."""
    return {tuple(c[:3]): c[3] for entry, recipe in in_place(live(root)['entries'])
            if entry['kind'] == 'db' and (recipe or {}).get('db') == 'nhl_game' for c in recipe.get('cells') or ()}


def for_restored(slots):
    """The recipe of a write that put pictures back (suite_texture.restore_textures): it leaves nothing to put in again."""
    return {'kind': TEXTURES, 'pictures': {}, 'restored': list(slots)}


def replaced(entries):
    """{slot: the undo entry of its first replacement} of the pictures that are replaced in the game now (entries: oldest
    first)."""
    out = {}
    for entry, recipe in in_place(entries):
        for slot in (recipe or {}).get('pictures') or () if entry.get('kind') == TEXTURES else ():
            out.setdefault(slot, entry)
    return out


def recipe_of(entry):
    """The recipe kept with an undo entry, or None."""
    try:
        with open(os.path.join(entry['dir'], 'snapshot.json'), encoding='utf-8') as f:
            recipe = json.load(f).get('mod')
        return recipe if isinstance(recipe, dict) and recipe.get('kind') == entry['kind'] else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def _walk(entries):
    """(the edits that are in the game, what was put back) for undo entries, oldest first. Two kinds of write put something back:
    a jersey's old picture (for_restored) takes that picture out of every edit before it, and suite_restore.py's names the
    edits, or their pictures, that it took out. Their own Undo takes the entry away, and with it all it says here."""
    gone, seen, back = {}, {}, []           # folder name -> None (all of it) or the pictures that are out
    for entry in entries:
        name, recipe = os.path.basename(entry.get('dir') or ''), recipe_of(entry)
        slots, keys = set(), set()
        if entry.get('kind') == RESTORED:
            for which, out in ((recipe or {}).get('off') or {}).items():
                old, old_recipe = seen.get(which, ({}, None))
                gone[which] = None if out is None or gone.get(which, ()) is None else {*gone.get(which, ()), *out}
                if old.get('kind') == TEXTURES:
                    slots |= set((old_recipe or {}).get('pictures') or () if out is None else out)
                elif old:
                    keys.add(key_of(old))
        elif entry.get('kind') == TEXTURES and (recipe or {}).get('restored'):
            slots = set(recipe['restored'])
            for which, (old, old_recipe) in seen.items():
                here = slots & set((old_recipe or {}).get('pictures') or ()) if old.get('kind') == TEXTURES else ()
                if here and gone.get(which, ()) is not None:
                    gone[which] = {*gone.get(which, ()), *here}
        else:
            seen[name] = entry, recipe
            continue
        back.append((entry, slots, keys))
    out = []
    for name, (entry, recipe) in seen.items():
        off = gone.get(name, ())
        if off is None:
            continue
        if off and recipe:
            recipe = {**recipe, 'pictures': {k: v for k, v in recipe['pictures'].items() if k not in off}}
            if not set(recipe['pictures']) - set(recipe.get('same') or ()):
                continue                    # only pictures it never changed are left of it
        out.append((entry, recipe))
    return out, back


def in_place(entries):
    """[(undo entry, its recipe)] of the edits that are really in the game: not the ones that were taken out by themselves,
    nor the entries that did it. A recipe of pictures names only the ones still in."""
    return _walk(entries)[0]


# --- edits as the player knows them -----------------------------------------------------------------------------------
def key_of(entry):
    """What an edit changes. A later edit with the same key replaces an earlier one."""
    kind = entry.get('kind')
    if kind == 'centerice':
        slot = ICE_NOTE.search(entry.get('note') or '')
        return f'ice:{int(slot[1])}' if slot else 'ice:?'
    return kind if kind in ('scorebug', UTAH, TEXTURES) else f"other:{os.path.basename(entry.get('dir') or '')}"


def _item(entry, recipe):
    key, kind = key_of(entry), entry.get('kind')
    item = {'key': key, 'when': float(entry.get('when') or 0), 'dir': entry.get('dir', ''), 'recipe': recipe, 'cannot': ''}
    if kind == TEXTURES and recipe is None:
        n = re.search(r'\d+', entry.get('note') or '')
        item.update(key='old:' + os.path.basename(item['dir']), label=_pictures(int(n[0]) if n else 0), cannot=WHY_TEXTURES)
    elif kind == TEXTURES:
        item['label'] = _pictures(len(recipe['pictures']))
    elif kind == 'centerice':
        slot = key[4:]
        item['label'] = f'Center ice logo: {suite_centerice.slot_label(int(slot))}' if slot != '?' else 'A center ice logo'
        item['cannot'] = '' if recipe else WHY_ICE
    elif kind == 'scorebug':
        item['label'] = f"Scorebug: {suite_scorebug.style_name(recipe['style'])}" if recipe else 'Your scorebug'
        item['cannot'] = '' if recipe else WHY_BUG
    elif kind == UTAH:
        item.update(label='Utah team colours', recipe={'kind': UTAH})
    else:
        item.update(label=entry.get('note') or 'Another Suite change',
                    cannot=WHY_DB if kind == 'db' else WHY_GEAR if kind == 'gear-colours' else WHY_OTHER)
    return item


def label_of(entry, recipe=None):
    """One edit in plain words."""
    recipe = recipe or recipe_of(entry)
    if _took_out(entry, recipe):
        return "The game's own scorebug"
    return (recipe or {}).get('what') or _item(entry, recipe)['label']


def _pictures(n):
    return f'{n} replaced pictures' if n != 1 else '1 replaced picture'


def _took_out(entry, recipe):
    """True for a write that put the game's own scorebug back: it leaves nothing to put back."""
    return entry.get('kind') == 'scorebug' and (recipe or {}).get('style', '') == 'ea' \
        or entry.get('note') == 'Restore the EA default scorebug'


def read_items(root, entries, get_index):
    """The items for undo entries that are still in the game (oldest first). `get_index()` gives the bundle index; it is
    asked for only when an edit has no recipe."""
    out, seen = [], set()
    edits, back = _walk(entries)
    for entry, recipe in reversed(edits):
        key = key_of(entry)
        if key in seen and key != TEXTURES:
            continue                                    # a later edit replaced it
        seen.add(key)
        if _took_out(entry, recipe):
            out.append({'key': key, 'when': entry['when'], 'dir': entry['dir'], 'nothing': True})
            continue
        if recipe is None and entry.get('kind') in ('centerice', 'scorebug'):
            try:
                read = _old_logo if entry['kind'] == 'centerice' else _old_scorebug
                recipe = read(root, entry, get_index())
            except Exception:  # noqa: BLE001 (an edit that cannot be read back never costs the others their place)
                recipe = None
        out.append(_item(entry, recipe))
    # what was put back and not changed again must not come back out of an older notice either
    still = {slot for entry, recipe in edits if entry.get('kind') == TEXTURES for slot in (recipe or {}).get('pictures') or ()}
    first = []
    for entry, slots, keys in back:
        said = {'when': entry['when'], 'dir': entry['dir'], 'nothing': True}
        if slots - still:
            first.append({**said, 'key': TEXTURES, 'recipe': {'kind': TEXTURES, 'pictures': {}, 'restored': sorted(slots - still)}})
        first += [{**said, 'key': key} for key in sorted(keys - seen)]
    return first + out[::-1]


def fold(items, new):
    """The notice's list after one more edit came off: what the game last showed wins."""
    if new.get('key') == TEXTURES and new['recipe'].get('restored'):
        for slot in new['recipe']['restored']:
            items = [i and _without(i, slot) if i and i['key'] == TEXTURES else i for i in items]
        return [i for i in items if i and not (i['key'].startswith('ice:') and _slot_name(i) in new['recipe']['restored'])]
    if new.get('key') == TEXTURES:
        old = next((i for i in items if i['key'] == TEXTURES), None)
        pictures = {k: dict(v) for k, v in old['recipe']['pictures'].items()} if old else {}
        for slot, spec in new['recipe']['pictures'].items():
            under = pictures.get(slot) if not spec['source'] else None
            pictures[slot] = {'source': under['source'], 'layers': {**under['layers'], **spec['layers']}} if under else spec
        new = {**new, 'recipe': {'kind': TEXTURES, 'pictures': pictures}, 'label': _pictures(len(pictures))}
        items = [i for i in items if not (i['key'].startswith('ice:') and _slot_name(i) in pictures)]
    elif new['key'].startswith('ice:'):
        items = [_without(i, _slot_name(new)) if i['key'] == TEXTURES else i for i in items]
    return [i for i in items if i and i['key'] != new['key']] + ([] if new.get('nothing') else [new])


def _slot_name(item):
    return suite_centerice.slot_name(int(item['key'][4:])) if item['key'][4:].isdigit() else ''


def _without(item, slot):
    if slot not in item['recipe']['pictures']:
        return item
    pictures = {k: v for k, v in item['recipe']['pictures'].items() if k != slot}
    return {**item, 'recipe': {'kind': TEXTURES, 'pictures': pictures}, 'label': _pictures(len(pictures))} if pictures else None


def replaced_since(item, live):
    """True when an edit that is in the game now was made after this one and changes the same thing."""
    edits, back = _walk(live)
    changed = [(entry, set((recipe or {}).get('pictures') or ()) if entry.get('kind') == TEXTURES else (), {key_of(entry)})
               for entry, recipe in edits]
    for entry, slots, keys in changed + back:
        if float(entry.get('when') or 0) <= item['when']:
            continue
        if item['key'] in keys and item['key'] != TEXTURES or item['key'] == TEXTURES and set(item['recipe']['pictures']) <= set(slots):
            return True
    return False


# --- edits of an Overtime that kept no recipe --------------------------------------------------------------------------
def _old_logo(root, entry, index):
    """The picture from the bytes this very edit added to a `.cas` file, whichever copy of the logo it wrote (older versions
    could write one that the game does not show). Certain or nothing: the size must be the slot's and the red line cut out."""
    slot = int(key_of(entry)[4:])
    res, _raw, name = suite_centerice._read_slot_res(root, index, slot)
    with open(os.path.join(entry['dir'], 'snapshot.json'), encoding='utf-8') as f:
        before = {c['rel']: c['length'] for c in json.load(f)['cas']}
    for cas in entry['cas_after']:
        start = before.get(cas['rel'], cas['length'])
        size = min(cas['length'] - start, res.payload_size * 2 + 65536)
        if size <= 0:
            continue
        with open(suite_engine.safe_rel(root, cas['rel']), 'rb') as f:
            f.seek(start)
            data = f.read(size)
        chunk, at = b'', 0
        while len(chunk) < res.payload_size and at < len(data):
            try:
                _raw_size, _type, stored, raw = suite_gen4b._decode_block_at(data, at, None)
            except SuiteError:
                break
            chunk, at = chunk + raw, at + 8 + stored
        if len(chunk) != res.payload_size:
            continue
        rgba = suite_bc.decode_image('bc7', chunk[:res.mip_sizes[0]], res.width, res.height)
        x0, x1 = round(494 * res.width / 1024) + 4, round(529 * res.width / 1024) - 4
        if any(rgba[(y * res.width + x) * 4 + 3] > 32 for y in range(0, res.height, 8) for x in range(x0, x1)):
            continue
        return {'kind': 'centerice', 'slot': slot,
                'image': _keep(suite_centerice.image_png({'w': res.width, 'h': res.height, 'rgba': rgba}), '.png')}
    raise SuiteError(MSG_GONE, name)


def _old_scorebug(root, entry, index):
    del entry                                           # the newest one: it is what the game shows now
    found = suite_scorebug.read_game(root, index)
    if found.get('state') != 'custom' or not found.get('style'):
        return None
    movie = suite_legacy.read_legacy(root, index, suite_scorebug.GAME_FILES[0])
    return {'kind': 'scorebug', 'style': found['style'], 'settings': found['settings'], 'movie': _keep(movie, '.gfx')}


# --- making an edit again ---------------------------------------------------------------------------------------------
def again(root, recipe, *, get_index, style_dir=None, progress=None, cancelled=None, **tx):
    """Makes one edit again on the game files as they are now. False: the game has it already."""
    backups = paths.app_path(paths.BACKUPS, 'suite')
    tx = {'progress': progress, 'cancelled': cancelled, 'mod': recipe,
          'cache_dir': paths.app_path(paths.CACHE, 'suite', 'index'), **tx}
    if recipe['kind'] == 'centerice':
        image = suite_centerice.load_image_file(_kept(recipe['image']))
        return bool(suite_centerice.apply_centerice(root, backups, recipe['slot'], image, **tx).get('changed'))
    if recipe['kind'] == TEXTURES:
        specs = [(slot, {'source': _kept(spec['source']) if spec['source'] else None, 'keep_alpha': spec.get('keep_alpha'),
                         'layers': {int(k): _kept(name) for k, name in spec['layers'].items()}})
                 for slot, spec in recipe['pictures'].items()]
        return bool(suite_texture.apply_textures(root, backups, None, specs, note=f'Apply {len(specs)} replacement(s)', **tx)
                    .get('changed'))
    if recipe['kind'] != 'scorebug':
        raise SuiteError(WHY_OTHER, 'kept')
    settings = suite_scorebug.from_settings_string(recipe['style'], recipe['settings'])
    if suite_scorebug.settings_string(settings) != recipe['settings']:
        raise SuiteError(WHY_BUG, 'kept')
    index = get_index()
    path = _kept(recipe['movie']) if recipe.get('movie') else ''
    if path:                                                     # an older Overtime could keep its saved copy here
        with open(path, 'rb') as f:
            if suite_scorebug.is_saved_copy(recipe['style'], f.read(), paths.app_path('suite', 'scorebug')):
                path = ''
    if not path:
        found = suite_scorebug.source_style_movie(recipe['style'], style_dir=style_dir or None, game_root=root, index=index,
                                                  cache_dir=paths.app_path('suite', 'scorebug'))
        if not found.get('ok'):
            raise SuiteError(found.get('problem') or suite_scorebug.STYLE_MOVIE_MISSING, 'scorebug_movie')
        path = found['path']
    with open(path, 'rb') as f:
        movie = f.read()
    try:
        suite_scorebug.apply(root, index, recipe['style'], settings, movie, backups_dir=backups,
                             legacy_cache_dir=paths.app_path(paths.CACHE, 'suite', 'legacy'), **tx)
    except SuiteError as err:
        if getattr(err, 'code', '') == 'noop':
            return False
        raise
    return True


# --- the open notice of one game folder -------------------------------------------------------------------------------
def _notice_path(root):
    key = hashlib.sha1(os.path.normcase(os.path.abspath(str(root))).encode('utf-8')).hexdigest()[:12]
    return os.path.join(_folder(), f'off-{key}.json')


def load_notice(root):
    """{'items': what is off, 'next': what is about to come off}; empty lists when nothing is open."""
    try:
        with open(_notice_path(root), encoding='utf-8') as f:
            data = json.load(f)
        if data['schema'] == 1 and all(isinstance(i['key'], str) and isinstance(i['when'], (int, float)) for i in
                                       data['items'] + data['next']):
            return {'items': data['items'], 'next': data['next']}
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {'items': [], 'next': []}


def save_notice(root, items, coming=()):
    if not items and not coming:
        suite_engine._remove_quiet(_notice_path(root))
        return
    os.makedirs(_folder(), exist_ok=True)
    data = {'schema': 1, 'root': os.path.abspath(str(root)), 'items': list(items), 'next': list(coming)}
    suite_common.write_atomic(_notice_path(root), json.dumps(data).encode('utf-8'))


def live(root):
    """The edits the undo list says are in the game."""
    return suite_engine.read_undo(root, paths.app_path(paths.BACKUPS, 'suite'))


def settle_notice(root):
    """After a take-off (or an app that stopped in the middle of one): what really came off joins the notice."""
    data, now = load_notice(root), live(root)
    if data['next'] and not now['problem']:
        here = {os.path.normcase(e['dir']) for e in now['entries']}
        items = data['items']
        for new in data['next']:
            if os.path.normcase(new['dir']) not in here:
                items = fold(items, new)
        save_notice(root, items)
        data = {'items': items, 'next': []}
    return data['items']
