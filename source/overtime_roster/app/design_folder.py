"""Design folders: a player's textures handed out as plain PNG files with a design.json, and taken back as a draft.

The folder is the whole connection, so any maker can fill it: an AI, an art program or a person. docs/DESIGN-FOLDER.md
describes the format. This module saves a folder, and loads and checks one. It writes only into the design folder it is
given and never into the game: applying a loaded design goes through the Suite's own suite_texture.apply_textures, with
its backup and undo, from the page (`replacements` gives what to pass). The pictures in a folder are the game's own and
stay on the player's PC; the folder says so.

Normal, roughness and mask pictures are not colours: they are left out unless asked for, and their pixels are never
judged as colours here.
"""
import datetime
import hashlib
import json
import os
import re
import struct

from . import suite_bc, suite_common, suite_image, suite_texcat, suite_texture
from .suite_common import SuiteError

FORMAT = 'overtime-nhl24-design'
VERSION = 1
FILE = 'design.json'
GUIDES = 'guides'
README = 'READ ME.txt'
COLOUR_FORMATS = ('bc1', 'bc3', 'bc7')      # bc4, bc5 and bc6 hold one or two channels, normals or light: not colours
MOST_ITEMS = 40
LARGEST_JSON = 1 << 20
LARGEST_PICTURE = 64 << 20
PNG_SIG = b'\x89PNG\r\n\x1a\n'
NOTE = ('These pictures come from your own copy of NHL 24. Keep them on your PC and do not share them. '
        'Only share art you made yourself.')
ALPHA_NONE = 'none'
ALPHA_USED = 'used'
ALPHA_WORDS = {ALPHA_NONE: 'The see-through part is not used: keep the picture solid.',
               ALPHA_USED: 'See-through parts let what is under show: keep them where the original has them.'}

MSG_NO_FILE = 'This folder has no design.json, so Overtime does not know what it is for. Save a new design folder.'
MSG_BAD_FILE = 'The design.json in this folder is damaged or not one Overtime made. Save a new design folder.'
MSG_OTHER_GAME = ('This design was made for game version {made}, and this game is {now}. Save a new design folder for '
                  'this game.')
MSG_NOTHING = 'Nothing changed.'
MSG_MISSING = '{file} is not in the folder any more. Put it back, or save a new design folder.'
MSG_JPEG = '{file} is a JPG picture with a .png name. Save it as a real PNG and load it again.'
MSG_NOT_PNG = '{file} is not a PNG picture. Save it as a PNG and load it again.'
MSG_SIZE = ('{file} is {w} by {h}, but this texture needs {sw} by {sh}. Make it that size: Overtime never stretches a '
            'picture by itself.')
MSG_DAMAGED = '{file} could not be read as a picture. Save it again as a PNG.'
MSG_UNKNOWN_SLOT = '{file} is for a texture this game does not have ({slot}).'
MSG_SEE_THROUGH = '{file} has see-through parts, but this texture does not use them: they will show as solid.'
MSG_TOO_BIG = '{file} is too large to use as a texture.'


PLAIN = re.compile(r'[^\\/:*?"<>|\x00-\x1f]{1,180}\.png', re.I)
DEVICE = re.compile(r'(con|prn|aux|nul|com\d|lpt\d)(\..*)?', re.I)


def plain_name(name):
    """Is this only the name of a PNG, with no folder, drive, stream or device in it? design.json is a file anyone can
    change, so its names are checked before one is used."""
    return isinstance(name, str) and bool(PLAIN.fullmatch(name)) and not DEVICE.fullmatch(name) and name[0] not in ' .'


def is_link(path):
    return os.path.islink(path) or os.path.isjunction(path)


def inside(folder, name):
    """The path of the picture `name` in the design's folder, or '' when it is a link or is really somewhere else."""
    path = os.path.join(folder, name)
    if not plain_name(name) or is_link(folder) or is_link(path):
        return ''
    real, home = os.path.realpath(path), os.path.realpath(folder)
    return path if os.path.normcase(os.path.dirname(real)) == os.path.normcase(home) else ''


def leaf(slot):
    name = str(slot).replace('\\', '/').split('/')[-1]
    return name or 'texture'


def is_colour(row):
    """Is this slot a picture a player sees (not a normal, mask or lighting map)?"""
    slot = str(row.get('slot', ''))
    return (row.get('fmt') in COLOUR_FORMATS and suite_texcat.classify(slot)['part'] == 'main'
            and not slot.lower().endswith('_base_coeff'))


def fingerprint(w, h, rgba):
    return hashlib.sha256(struct.pack('<II', w, h) + bytes(rgba)).hexdigest()


def _alpha_use(rgba):
    return ALPHA_USED if any(b != 255 for b in bytes(rgba)[3::4]) else ALPHA_NONE


def _guide(w, h):
    """A separate faint guide: a border, lines at each eighth, a cross at the centre. Never painted into the design."""
    rgba = bytearray(w * h * 4)
    faint, strong = (31, 227, 223, 70), (31, 227, 223, 140)
    step_x, step_y = max(1, w // 8), max(1, h // 8)

    def put(x, y, c):
        o = (y * w + x) * 4
        rgba[o:o + 4] = bytes(c)
    for y in range(h):
        for x in range(w):
            if x in (0, w - 1) or y in (0, h - 1) or x == w // 2 or y == h // 2:
                put(x, y, strong)
            elif x % step_x == 0 or y % step_y == 0:
                put(x, y, faint)
    return suite_image.write_png(w, h, bytes(rgba))


def _decoded_layers(root, index, slot, oodle=None):
    data = suite_texture.read_slot(root, index, slot, oodle=oodle)
    res, fmt = data['res'], data['fmt']
    out = []
    for s in range(res.slices):
        start = suite_texture.texture_offset(res, s, 0)
        out.append(suite_bc.decode_image(fmt, data['chunk'][start:start + res.mip_sizes[0]], res.width, res.height))
    return res, out


def save_folder(root, index, rows, folder, game_version, *, include_maps=False, oodle=None):
    """Write the pictures of `rows` (slot rows from suite_texture.scan_slots) into the empty folder `folder`, with
    guides, a design.json and a page that says what is what. Returns the design (what design.json holds)."""
    rows = list(rows or [])
    if not rows:
        raise SuiteError('Pick at least one texture for the design.', 'design_empty')
    if len(rows) > MOST_ITEMS:
        raise SuiteError(f'A design holds at most {MOST_ITEMS} textures.', 'design_large')
    for row in rows:
        if not include_maps and not is_colour(row):
            raise SuiteError(f'{row.get("slot")} is not a colour picture (a normal, mask or light map), so it is left out '
                             'unless you ask for it.', 'design_map')
    folder = os.path.abspath(str(folder))
    os.makedirs(folder, exist_ok=True)
    if os.listdir(folder):
        raise SuiteError('Pick an empty folder for the design.', 'design_folder')
    os.makedirs(os.path.join(folder, GUIDES), exist_ok=True)
    items, used = [], set()
    names = [leaf(row['slot']).lower() for row in rows]
    for row in rows:
        slot = row['slot']
        res, layers = _decoded_layers(root, index, slot, oodle=oodle)
        about = suite_texcat.classify(slot)
        stem = leaf(slot)
        if names.count(stem.lower()) > 1:                       # a team's logos are all called t9: say which by their folder
            stem = '_'.join(slot.split('/')[-2:])
        while stem.lower() in used:
            stem += '_'
        used.add(stem.lower())
        for s, rgba in enumerate(layers):
            name = (stem if res.slices == 1 else f'{stem}_layer{s}') + '.png'
            suite_common.write_atomic(os.path.join(folder, name), suite_image.write_png(res.width, res.height, rgba))
            guide = GUIDES + '/' + name
            suite_common.write_atomic(os.path.join(folder, GUIDES, name), _guide(res.width, res.height))
            alpha = _alpha_use(rgba)
            items.append({'slot': slot, 'layer': s, 'file': name, 'guide': guide, 'w': res.width, 'h': res.height,
                          'fmt': row.get('fmt', ''), 'label': about['label'], 'team': about['team'], 'category': about['cat'],
                          'part': about['part'], 'see_through': alpha, 'see_through_means': ALPHA_WORDS[alpha],
                          'original': fingerprint(res.width, res.height, rgba)})
    design = {'format': FORMAT, 'version': VERSION, 'game': str(game_version),
              'made': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'), 'note': NOTE,
              'items': items}
    suite_common.write_atomic(os.path.join(folder, FILE), json.dumps(design, indent=1).encode('utf-8'))
    suite_common.write_atomic(os.path.join(folder, README), _readme(design).encode('utf-8'))
    return design


def _readme(design):
    lines = ['Overtime NHL 24 design folder', '', NOTE, '',
             'Change the pictures in this folder, keep their names and sizes, and save them as PNG.',
             'The guides folder holds faint lines to help you place things. They are separate pictures: do not paint',
             'them into your design. Then open Tools, Drafts in Overtime: you see each changed picture beside the',
             'one in the game and tick the ones to use.', '']
    for item in design['items']:
        lines.append(f"{item['file']}: {item['label'] or item['slot']}, {item['w']} by {item['h']}. "
                     f"{item['see_through_means']}")
    return '\r\n'.join(lines) + '\r\n'


def _png_size(head):
    """(w, h) from a PNG's header, without decoding it."""
    if len(head) < 24 or head[12:16] != b'IHDR':
        return None
    return struct.unpack('>II', head[16:24])


def _find_file(folder, item):
    """The item's picture: its name in design.json, else a PNG named after the slot (match by design.json, then name)."""
    layer = item.get('layer', 0)
    want = [item.get('file', ''), f"{leaf(item['slot'])}_layer{layer}.png"] + ([leaf(item['slot']) + '.png'] if not layer else [])
    try:
        names = {n.lower(): n for n in os.listdir(folder)}
    except OSError:
        names = {}
    for name in want:
        if name and os.path.basename(name) == name and name.lower() in names:
            return inside(folder, names[name.lower()])
    return ''


def _read_design(folder):
    path = os.path.join(folder, FILE)
    try:
        if os.path.getsize(path) > LARGEST_JSON:
            raise ValueError
        with open(path, encoding='utf-8') as f:
            design = json.load(f)
    except FileNotFoundError:
        raise SuiteError(MSG_NO_FILE, 'design_none') from None
    except (OSError, ValueError, RecursionError):
        raise SuiteError(MSG_BAD_FILE, 'design_bad') from None
    if (not isinstance(design, dict) or design.get('format') != FORMAT or not isinstance(design.get('items'), list)
            or len(design['items']) > MOST_ITEMS * 64):
        raise SuiteError(MSG_BAD_FILE, 'design_bad')
    for item in design['items']:
        if (not isinstance(item, dict) or not isinstance(item.get('slot'), str) or not isinstance(item.get('file'), str)
                or not isinstance(item.get('original'), str) or not isinstance(item.get('layer', 0), int)):
            raise SuiteError(MSG_BAD_FILE, 'design_bad')
        guide = item.get('guide', GUIDES + '/x.png')
        if (not plain_name(item['file']) or not isinstance(guide, str) or not guide.startswith(GUIDES + '/')
                or not plain_name(guide[len(GUIDES) + 1:])):
            raise SuiteError(MSG_BAD_FILE, 'design_bad')
    return design


def load_folder(folder, rows_by_slot, game_version):
    """Check a design folder against this game. {'problems': [sentence], 'notes': [sentence], 'items': [...],
    'changed': [(slot, layer, path)], 'message'}. Nothing is written. A problem anywhere means nothing is offered."""
    folder = os.path.abspath(str(folder))
    design = _read_design(folder)
    if str(design.get('game')) != str(game_version):
        return _result([MSG_OTHER_GAME.format(made=design.get('game') or 'unknown', now=game_version)], [], [], [])
    problems, notes, items, changed = [], [], [], []
    for item in design['items']:
        name = os.path.basename(item['file']) or item['file']
        row = rows_by_slot.get(item['slot'])
        if row is None:
            problems.append(MSG_UNKNOWN_SLOT.format(file=name, slot=item['slot']))
            continue
        path = _find_file(folder, item)
        if not path:
            problems.append(MSG_MISSING.format(file=name))
            continue
        name = os.path.basename(path)
        status, sentence, note = _check_picture(path, name, item, row)
        if sentence:
            problems.append(sentence)
        if note:
            notes.append(note)
        items.append({'slot': item['slot'], 'layer': item.get('layer', 0), 'file': name, 'status': status})
        if status == 'changed':
            changed.append((item['slot'], item.get('layer', 0), path))
    return _result(problems, notes, items, [] if problems else changed)


def _result(problems, notes, items, changed):
    message = problems[0] if problems else (MSG_NOTHING if not changed else
                                            f'{len(changed)} picture{"" if len(changed) == 1 else "s"} changed.')
    return {'problems': problems, 'notes': notes, 'items': items, 'changed': changed, 'message': message}


def _check_picture(path, name, item, row):
    try:
        size = os.path.getsize(path)
        with open(path, 'rb') as f:
            head = f.read(32)
    except OSError:
        return 'problem', MSG_MISSING.format(file=name), ''
    if size > LARGEST_PICTURE:
        return 'problem', MSG_TOO_BIG.format(file=name), ''
    if head.startswith(b'\xff\xd8\xff'):
        return 'problem', MSG_JPEG.format(file=name), ''
    if not head.startswith(PNG_SIG):
        return 'problem', MSG_NOT_PNG.format(file=name), ''
    wh = _png_size(head)
    if wh is None:
        return 'problem', MSG_DAMAGED.format(file=name), ''
    if wh != (row['w'], row['h']):
        return 'problem', MSG_SIZE.format(file=name, w=wh[0], h=wh[1], sw=row['w'], sh=row['h']), ''
    try:
        image = suite_image.read_image(path)
    except SuiteError:
        return 'problem', MSG_DAMAGED.format(file=name), ''
    if (image['w'], image['h']) != (row['w'], row['h']):
        return 'problem', MSG_SIZE.format(file=name, w=image['w'], h=image['h'], sw=row['w'], sh=row['h']), ''
    if fingerprint(image['w'], image['h'], image['rgba']) == item['original']:
        return 'same', '', ''
    note = ''
    if item.get('see_through') == ALPHA_NONE and _alpha_use(image['rgba']) == ALPHA_USED:
        note = MSG_SEE_THROUGH.format(file=name)
    return 'changed', '', note


def replacements(result):
    """What to give suite_texture.plan_textures / apply_textures for a loaded design: [(slot, spec)]."""
    by_slot = {}
    for slot, layer, path in result.get('changed') or ():
        by_slot.setdefault(slot, {})[int(layer)] = path
    out = []
    for slot, layers in by_slot.items():
        out.append((slot, layers[0] if list(layers) == [0] else {'layers': layers}))
    return out
