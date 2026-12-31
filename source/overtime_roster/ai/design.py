"""The bridge's texture actions: find texture slots, start a design folder, add a picture, check it, preview it.

They read the game through the Suite's read side (suite_texture.read_slot and scan_slots, with every cache turned off) and
write only into Overtime's drafts folder, under drafts\\designs\\<name>. Applying a design is the player's, on the page.
tests/test_ai_design.py runs every action with an audit hook that records each file opened for writing, removed or
renamed, and fails if one is outside the drafts folder.
"""
import base64
import binascii
import os
import re

from ..app import builds, design_folder, suite_common, suite_gen4b, suite_image, suite_oodle, suite_texcat, suite_texture
from ..app.suite_common import SuiteError
from . import actions

DESIGNS = 'designs'                     # in the drafts folder
MOST_SLOTS = 40                         # in one design started by an AI
LARGEST_PICTURE = 32 << 20              # bytes of one picture an AI hands in
PREVIEW_SIDE = 512
NAME = actions.NAME


def _game_root(build):
    folder = os.path.dirname(build.eboot)
    for p in (folder, os.path.dirname(folder)):
        if os.path.isfile(os.path.join(p, 'game', 'eboot.bin')) and os.path.isdir(os.path.join(p, 'game', 'Data')):
            return p
    return ''


class Game:
    """The game's texture slots, read once for each version of its layout files. Nothing is cached on disk."""

    def __init__(self):
        self._stamp, self._data = None, None

    def get(self):
        found = actions._builds()
        build = next((found[i] for i in (builds.VRAM, 'hilals', 'hajdeo') if i in found and found[i].eboot), None)
        if build is None:
            raise actions.ActionError('No game was found. Set the game in Overtime\'s Settings first.')
        root = _game_root(build)
        if not root:
            raise actions.ActionError('The game folder does not have the shape Overtime knows, so its textures cannot be read.')
        version = actions._game_version(build)
        try:
            tocs = suite_gen4b.list_tocs(root)
        except (SuiteError, OSError):
            raise actions.ActionError('The game\'s files could not be read.') from None
        stamp = (os.path.normcase(root), version, tuple(sorted((rel, _mtime(path)) for rel, path in tocs)))
        if stamp != self._stamp:
            try:
                if not suite_oodle.status()['ok']:
                    suite_oodle.discover()      # most of the 1.60 update is packed with it; without it those slots are missing
                index = suite_gen4b.build_index(root)
                rows = suite_texture.scan_slots(index, root, cache_dir='')['rows']
            except SuiteError as err:
                raise actions.ActionError(str(err)) from None
            self._data, self._stamp = (root, version, index, {r['slot']: r for r in rows}), stamp
        return self._data


def _mtime(path):
    try:
        return os.stat(path if isinstance(path, str) else str(path)).st_mtime_ns
    except (OSError, TypeError):
        return None


def _game(bridge):
    if not hasattr(bridge, 'textures'):
        bridge.textures = Game()
    return bridge.textures.get()


def _designs_dir(make=False):
    drafts = actions._drafts_dir(make=make)
    folder = os.path.join(drafts, DESIGNS)
    if make:
        os.makedirs(folder, exist_ok=True)
    if os.path.isdir(folder) and os.path.normcase(os.path.realpath(folder)) != os.path.normcase(
            os.path.join(os.path.realpath(drafts), DESIGNS)):
        raise actions.ActionError('The designs folder is a link to another place, so nothing was read or written.')
    return folder


def _design_dir(name):
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise actions.ActionError('That is not a design name.')
    folder = os.path.join(_designs_dir(), name)
    if not os.path.isdir(folder) or design_folder.is_link(folder):
        raise actions.ActionError(f'No design called {name} was found.')
    return folder


def _items(folder):
    try:
        return {i['file']: i for i in design_folder._read_design(folder)['items']}
    except SuiteError as err:
        raise actions.ActionError(str(err)) from None


def _picture_path(folder, file):
    path = design_folder.inside(folder, file)
    if not path or design_folder.is_link(path + suite_common.TMP_SUFFIX):    # a write there would go into the link's target
        raise actions.ActionError(f'{str(file)[:80]} is a link to another place, so it was not read or written.')
    return path


def _row_out(row):
    about = suite_texcat.classify(row['slot'])
    return {'slot': row['slot'], 'name': about['label'], 'team': about['team'], 'category': about['cat'],
            'w': row['w'], 'h': row['h'], 'layers': row['slices'], 'format': row['fmt'],
            'colour_picture': design_folder.is_colour(row), 'can_be_replaced': suite_texture.can_write(row['slot'], row['fmt'])}


def list_slots(bridge, words='', limit=30, maps=False):
    _root, version, _index, rows = _game(bridge)
    wanted = [w for w in re.findall(r'[a-z0-9]+', words.lower()) if len(w) > 1][:8]
    hits = []
    for row in rows.values():
        if not maps and not design_folder.is_colour(row):
            continue
        about = suite_texcat.classify(row['slot'])
        text = ' '.join((row['slot'], about['label'], about['team'], about['cat'], about['group'])).lower()
        score = sum(w in text for w in wanted)
        if not wanted or score:
            hits.append((-score, row['slot']))
    hits.sort()
    hits = [h for h in hits if h[0] == hits[0][0]]            # only those that match the most words
    limit = max(1, min(int(limit), 100))
    notes = [] if maps else ['Normal, mask and light maps are left out; ask with maps to see them.']
    if not suite_oodle.status()['ok']:
        notes.append('Most textures are missing from this list: Overtime has no oo2core_9_win64.dll. ' + suite_oodle.status()['problem'])
    return {'game_version': version, 'found': len(hits), 'slots': [_row_out(rows[s]) for _sc, s in hits[:limit]],
            'note': ' '.join(notes)}


def slot_info(bridge, slot):
    _root, version, _index, rows = _game(bridge)
    row = rows.get(slot)
    if row is None:
        raise actions.ActionError(f'This game has no texture called {slot[:120]}.')
    return {'game_version': version, **_row_out(row),
            'picture': f"A PNG of exactly {row['w']} by {row['h']} pixels" +
                       (f", one for each of its {row['slices']} layers" if row['slices'] > 1 else '') + '.'}


def start_design(bridge, name, slots, maps=False):
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise actions.ActionError('A design name is 1 to 60 letters, digits, spaces, - or _, and starts with a letter or digit.')
    if not isinstance(slots, list) or not 1 <= len(slots) <= MOST_SLOTS or not all(isinstance(s, str) for s in slots):
        raise actions.ActionError(f'Give 1 to {MOST_SLOTS} texture names.')
    root, version, index, rows = _game(bridge)
    missing = [s for s in slots if s not in rows]
    if missing:
        raise actions.ActionError('This game has no texture called ' + ', '.join(m[:120] for m in missing[:5]) + '.')
    folder_root = _designs_dir(make=True)
    stem, n = name, 1
    while os.path.exists(os.path.join(folder_root, stem)):
        n += 1
        stem = f'{name[:55]}-{n}'
    folder = os.path.join(folder_root, stem)
    try:
        design = design_folder.save_folder(root, index, [rows[s] for s in dict.fromkeys(slots)], folder, version,
                                           include_maps=bool(maps))
    except SuiteError as err:
        raise actions.ActionError(str(err)) from None
    return {'design': stem, 'pictures': [{'file': i['file'], 'slot': i['slot'], 'layer': i['layer'], 'w': i['w'],
                                          'h': i['h'], 'see_through': i['see_through_means']} for i in design['items']],
            'note': 'The pictures are the game\'s own and stay on this PC. Nothing in the game has changed.'}


def add_picture(bridge, design, file, png_base64):
    folder = _design_dir(design)
    try:
        data = base64.b64decode(png_base64, validate=True)
    except (binascii.Error, ValueError):
        raise actions.ActionError('png_base64 is not base64.') from None
    if len(data) > LARGEST_PICTURE:
        raise actions.ActionError('That picture is too large.')
    items = _items(folder)
    if file not in items:
        raise actions.ActionError(f'This design has no picture called {file[:80]}. Its pictures: ' +
                                  ', '.join(sorted(items)[:20]) + '.')
    item = items[file]
    if data.startswith(b'\xff\xd8\xff'):
        raise actions.ActionError('That is a JPG picture. Send a PNG.')
    if not data.startswith(design_folder.PNG_SIG) or design_folder._png_size(data[:32]) is None:
        raise actions.ActionError('That is not a PNG picture.')
    w, h = design_folder._png_size(data[:32])
    if (w, h) != (item['w'], item['h']):
        raise actions.ActionError(f"That picture is {w} by {h}, and {file} needs {item['w']} by {item['h']}. "
                                  'Overtime does not stretch pictures.')
    try:
        suite_image.read_image(data)
    except SuiteError:
        raise actions.ActionError('That PNG could not be read.') from None
    suite_common.write_atomic(_picture_path(folder, file), data)
    return {'design': design, 'file': file, 'note': 'Saved in the draft only. Nothing in the game has changed.'}


def check_design(bridge, design):
    folder = _design_dir(design)
    _root, version, _index, rows = _game(bridge)
    try:
        result = design_folder.load_folder(folder, rows, version)
    except SuiteError as err:
        raise actions.ActionError(str(err)) from None
    return {'design': design, 'message': result['message'], 'problems': result['problems'], 'notes': result['notes'],
            'pictures': result['items']}


def _on_grey(rgba, w, h):
    """A picture as it looks where it is see-through: over a grey checkerboard, on which white and black art both show."""
    out = bytearray(rgba)
    for i in range(0, w * h * 4, 4):
        a = out[i + 3]
        if a < 255:
            y, x = divmod(i // 4, w)
            back = (120 if (x // 16 + y // 16) % 2 else 140) * (255 - a)
            out[i], out[i + 1], out[i + 2], out[i + 3] = ((out[i] * a + back) // 255, (out[i + 1] * a + back) // 255, (out[i + 2] * a + back) // 255, 255)
    return bytes(out)


def preview(bridge, design, file):
    """The original and the new picture side by side, small. See-through parts are grey checks; in a jersey's sheet without logos
    the fourth channel is a map of the cloth, so there it is not looked at."""
    folder = _design_dir(design)
    root, _version, index, rows = _game(bridge)
    items = _items(folder)
    item = items.get(file)
    if item is None or item['slot'] not in rows:
        raise actions.ActionError(f'This design has no picture called {str(file)[:80]}.')
    res, layers = design_folder._decoded_layers(root, index, item['slot'])
    old = layers[min(item.get('layer', 0), len(layers) - 1)]
    try:
        new = suite_image.read_image(_picture_path(folder, file))
    except SuiteError:
        raise actions.ActionError(f'{file} could not be read as a picture.') from None
    if (new['w'], new['h']) != (res.width, res.height):
        raise actions.ActionError(f'{file} is not the size of its texture, so there is no preview.')
    a, w, h = suite_image.schematic_scale(old, res.width, res.height, PREVIEW_SIDE)
    b, _w, _h = suite_image.schematic_scale(new['rgba'], res.width, res.height, PREVIEW_SIDE)
    a, b = (suite_image.solid(p) if item['slot'].endswith('_base_color') else _on_grey(p, w, h) for p in (a, b))
    gap = 8
    width = w * 2 + gap
    out = bytearray(width * h * 4)
    for y in range(h):
        out[(y * width) * 4:(y * width + w) * 4] = a[y * w * 4:(y + 1) * w * 4]
        out[(y * width + w + gap) * 4:(y * width + w + gap + w) * 4] = b[y * w * 4:(y + 1) * w * 4]
    png = suite_image.write_png(width, h, bytes(out))
    return {'design': design, 'file': file, 'left': 'the original', 'right': 'the new picture',
            'note': 'Grey checks are see-through.', 'image_png': base64.b64encode(png).decode('ascii')}


_S = actions._schema
_NAME = {'type': 'string', 'pattern': NAME.pattern}
ACTIONS = (
    actions.Action('list_slots', 'Texture slots of the player\'s own game whose names match words (team, "center ice", '
                   '"home jersey"...). Colour pictures only unless maps is true. Reads only.',
                   _S({'words': {'type': 'string', 'maxLength': 200}, 'limit': {'type': 'integer', 'minimum': 1,
                       'maximum': 100}, 'maps': {'type': 'boolean'}}), list_slots),
    actions.Action('slot_info', 'One texture slot: what it is, its size and layers, and the exact picture it needs. Reads only.',
                   _S({'slot': {'type': 'string', 'maxLength': 400}}, ('slot',)), slot_info),
    actions.Action('start_design', f'Start a design folder for 1 to {MOST_SLOTS} textures: their pictures at the right '
                   'size, faint guides as separate pictures and a design.json. Written only in Overtime\'s drafts '
                   'folder; nothing in the game changes.',
                   _S({'name': _NAME, 'slots': {'type': 'array', 'maxItems': MOST_SLOTS, 'items': {'type': 'string'}},
                       'maps': {'type': 'boolean'}}, ('name', 'slots')), start_design),
    actions.Action('add_picture', 'Put a new PNG (base64) into a design in place of one of its pictures. It must be '
                   'exactly the picture\'s size: Overtime never stretches it. Written only in the draft.',
                   _S({'design': _NAME, 'file': {'type': 'string', 'maxLength': 200},
                       'png_base64': {'type': 'string', 'maxLength': 48 << 20}}, ('design', 'file', 'png_base64')),
                   add_picture, most=2000),
    actions.Action('check_design', 'Check a design against the game: what changed, and a plain sentence for each '
                   'problem (wrong size, not a PNG, missing, another game version). Reads only.',
                   _S({'design': _NAME}, ('design',)), check_design),
    actions.Action('preview', 'A small picture of the original and the new one side by side; grey checks are see-through. Reads only.',
                   _S({'design': _NAME, 'file': {'type': 'string', 'maxLength': 200}}, ('design', 'file')), preview,
                   most=4 << 20),
)
