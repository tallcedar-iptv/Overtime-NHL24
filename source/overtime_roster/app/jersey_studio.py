"""The Jersey Studio without its page: what a jersey is drawn from, the designs the player keeps, and a finished design as an
ordinary draft with pictures (design_folder.py), which goes into the game only through Tools, Drafts. docs/JERSEY-DESIGN.md.

Reads the game, and writes only under Overtime's drafts folder. The pictures themselves are painted by web/js/jersey-paint.js.
How a jersey is put together (a sheet without logos, places for the logos, logo pictures) was found by Sonku for Hockey Modding Suite.
"""
import json
import os
import re
import shutil

from . import design_ctl, design_folder, paths, suite_bc, suite_common, suite_image, suite_jersey3d, suite_placesread, suite_stamp, suite_texture
from .suite_common import SuiteError

FORMAT, VERSION, FILE = 'overtime-nhl24-jersey', 1, 'jersey.json'
MAKES = ('adidas', 'rbk', 'nineties')
NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9 _-]{0,49}')
PICTURE = re.compile(r'[A-Za-z0-9 _-]{1,60}\.png')
LARGEST, MOST, MOST_PICTURES = 200_000, 200, 12     # bytes of one design, designs, pictures of one design
LARGEST_PICTURE = 8 << 20   # bytes of one picture: Overtime keeps them at most 1024 on a side, 4 MB of pixels before packing
SIDES = (512, 1024, 2048)
LOGO_SIDE = 256
MSG_OLD = 'This jersey has no sheet without logos, so the Studio cannot use it. Pick a newer one: most Adidas jerseys work.'
MSG_BAD = 'This jersey design is damaged.'
MSG_GONE = 'That jersey design is not there any more.'
MSG_NAME = 'Give the design a name of letters and numbers, 50 at most.'
MSG_FINAL = 'The finished pictures did not arrive whole. Try again.'


# --- what a jersey is drawn from ------------------------------------------------------------------------------------------
def make_of(slot):
    parts = str(slot).split('/')
    return parts[-3] if len(parts) > 3 and parts[-3] in MAKES else ''


def slots_of(index, slot):
    """{'colour', 'base', 'font', 'array', 'stem'}: names of a jersey's sheets, '' for one it does not have."""
    folder, _, leaf = str(slot).rpartition('/')
    res = index.get('res') or {}
    if not (leaf.startswith('jersey_') and leaf.endswith('_color')) or not make_of(slot):
        raise SuiteError(suite_jersey3d.MSG_NONE, 'jersey')
    name = leaf[len('jersey_'):-len('_color')]
    has = {'colour': slot, 'base': f'{folder}/jersey_{name}_base_color', 'font': f'{folder}/font_{name}_color',
           'array': f'{folder}/branding_jersey_{name}_color_array'}
    return {**{k: (v if v in res else '') for k, v in has.items()}, 'stem': f'{folder}/branding_jersey_{name}_'}


def picture(root, index, slot, side, layer=0):
    """(w, h, rgba) of a slot at the first size that is at most `side`."""
    data = suite_texture.read_slot(root, index, slot)
    res, m = data['res'], 0
    while max(res.width >> m, res.height >> m) > side and m + 1 < len(res.mip_sizes):
        m += 1
    w, h, at = max(1, res.width >> m), max(1, res.height >> m), suite_texture.texture_offset(res, layer, m)
    return w, h, suite_bc.decode_image(data['fmt'], data['chunk'][at:at + res.mip_sizes[m]], w, h)


def layers_of(index, root, names):
    """{branding layer: (slot, layer in it)}: the pictures of their own first, then the ones only the array has."""
    out, res = {}, index.get('res') or {}
    for n in range(16):
        one = f"{names['stem']}{n}_color"
        if one in res:
            out[n] = (one, 0)
    if names['array']:
        for n in range(suite_texture.read_slot(root, index, names['array'])['res'].slices):
            out.setdefault(n, (names['array'], n))
    return out


def gear_of(index, slot):
    """The rest of the outfit a jersey is in: {'pant_base', 'pant_colour', 'sock_base', 'sock_colour', 'helmet', 'pant_array'} names, ''
    for one the game does not have, and {'pant_logos': {branding layer: name}}."""
    names, res = slots_of(index, slot), index.get('res') or {}
    folder, _, leaf = str(slot).rpartition('/')
    name = leaf[len('jersey_'):-len('_color')]
    has = {'pant_base': f'pant_{name}_base_color', 'pant_colour': f'pant_{name}_color', 'sock_base': f'sock_{name}_base_color',
           'sock_colour': f'sock_{name}_color', 'helmet': f'helmetlogo_{name}_0_color', 'pant_array': f'branding_pant_{name}_color_array'}
    out = {k: (f'{folder}/{v}' if f'{folder}/{v}' in res else '') for k, v in has.items()}
    out['pant_logos'] = {n: f'{folder}/branding_pant_{name}_{n}_color' for n in range(16) if f'{folder}/branding_pant_{name}_{n}_color' in res}
    return out


def _pant_spot(index, gear):
    """The place for the team's logo on the pants, or None."""
    slot = gear['pant_colour'] or gear['pant_base']
    spots = suite_stamp.read_spots(index, slot) if slot else None
    for spot, layer in suite_stamp.brands(spots or ()):
        if spot.name == 'team_logo':
            return spot, layer
    return None


def _gear_head(root, index, slot):
    gear, head = gear_of(index, slot), {}
    for piece in ('pant', 'sock'):
        one = gear[f'{piece}_colour'] or gear[f'{piece}_base']
        head[piece] = suite_texture.slot_row(root, index, one, '')['w'] if one else 0
    found = _pant_spot(index, gear)
    head['spot'] = found and {'turn': found[0].r, 'w': found[0].sx, 'h': found[0].sy, 'x': found[0].tx, 'y': 1 - found[0].ty}
    return head


def _other_letters(root, index, shapes, own):
    """(w, h, rgba) of another outfit's lettering sheet, at the size of this outfit's own one (`own`: (w, h))."""
    leaf = str(shapes).rpartition('/')[2]
    if not (leaf.startswith('font_') and leaf.endswith('_color')) or shapes not in (index.get('res') or {}):
        raise SuiteError(MSG_SHAPES.format(slot=str(shapes)[:160]), 'jersey_shapes')
    w, h, rgba = picture(root, index, shapes, max(own))
    if (w, h) != own:
        rgba = suite_image.resize_smooth(rgba, w, h, *own)
    return own[0], own[1], bytes(rgba)


def _per_cm(index, slot, spots):
    """{spot: the sheet's height for one cm up} of name and back number, {} when the model does not say."""
    places = {s.name: {'tx': s.tx, 'ty': s.ty} for s in spots if s.type == 'font' and s.name in suite_placesread.SPOTS}
    try:
        return suite_placesread.per_cm(index, slot, places) if places else {}
    except SuiteError:
        return {}


def source(root, index, slot, side=1024, *, shapes=''):
    """One block of bytes for the painter (suite_jersey3d.pack): head {side, make, start, font, spots, logos} with the blobs' numbers.
    start is the sheet without logos; its see-through part says which part of the cloth a pixel is."""
    names = slots_of(index, slot)
    spots = suite_stamp.read_spots(index, slot)
    if not names['base'] or spots is None:
        raise SuiteError(MSG_OLD, 'jersey_old')
    w, h, base = picture(root, index, names['base'], side)
    if (w, h) != (side, side):
        raise SuiteError(MSG_OLD, 'jersey_old')
    blobs = [base]
    head = {'side': side, 'make': make_of(slot), 'start': 0, 'font': None, 'spots': [], 'logos': []}
    if names['font']:
        fw, fh, font = picture(root, index, names['font'], 1024)
        if shapes:
            fw, fh, font = _other_letters(root, index, shapes, (fw, fh))
        head['font'] = {'w': fw, 'h': fh, 'at': len(blobs)}
        blobs.append(font)
    have, wanted = layers_of(index, root, names), set()
    for spot, layer in suite_stamp.brands(spots):
        head['spots'].append({'name': spot.name, 'layer': layer, 'enabled': spot.enabled, 'turn': spot.r, 'w': spot.sx, 'h': spot.sy,
                              'x': spot.tx, 'y': 1 - spot.ty})
        if spot.enabled and layer in have:
            wanted.add(layer)
    for layer in sorted(wanted):
        lw, lh, logo = picture(root, index, have[layer][0], LOGO_SIDE, have[layer][1])
        head['logos'].append({'layer': layer, 'w': lw, 'h': lh, 'at': len(blobs)})
        blobs.append(logo)
    head['perCm'] = _per_cm(index, slot, spots)
    try:
        head['gear'] = _gear_head(root, index, slot)
    except (SuiteError, OSError, ValueError, KeyError):        # the jersey can still be designed
        head['gear'] = None
    return suite_jersey3d.pack(head, blobs)


def recolour(rgba, pairs):
    """A logo with other colours. pairs: [((r, g, b) as it is, (r, g, b) wanted)]. A pixel between two of the logo's colours (a soft
    edge) ends up as far between the two new ones; colours that are not named stay. The see-through part is left as it is."""
    seen = {}
    for i in range(0, len(rgba), 4):                    # the logo's own large colours, so that an edge against one of them is known
        if rgba[i + 3] == 255:
            key = (rgba[i] >> 4, rgba[i + 1] >> 4, rgba[i + 2] >> 4)
            seen.setdefault(key, [0, 0, 0, 0])
            one = seen[key]
            one[0], one[1], one[2], one[3] = one[0] + rgba[i], one[1] + rgba[i + 1], one[2] + rgba[i + 2], one[3] + 1
    total = sum(v[3] for v in seen.values())
    anchors = [(tuple(a), tuple(t - f for f, t in zip(a, b))) for a, b in pairs]
    for one in sorted(seen.values(), key=lambda v: -v[3]):
        colour = tuple(c / one[3] for c in one[:3])
        if one[3] >= total * 0.04 and all(sum((x - y) ** 2 for x, y in zip(colour, a)) > 70 ** 2 for a, _d in anchors):
            anchors.append((colour, (0, 0, 0)))
    lines = [(a, da, b, db) for n, (a, da) in enumerate(anchors) for b, db in anchors[n:] if any(da) or any(db)]
    out, done = bytearray(rgba), {}
    for i in range(0, len(out), 4):
        if not out[i + 3]:
            continue
        pixel = (out[i], out[i + 1], out[i + 2])
        new = done.get(pixel)
        if new is None:
            best = None
            for a, da, b, db in lines:
                way = [y - x for x, y in zip(a, b)]
                length = sum(w * w for w in way)
                t = min(1, max(0, sum((p - x) * w for p, x, w in zip(pixel, a, way)) / length)) if length else 0
                off = sum((p - x - t * w) ** 2 for p, x, w in zip(pixel, a, way))
                if best is None or off < best[0]:
                    best = off, t, da, db
            off, t, da, db = best
            weight = min(1, max(0, (90 - off ** 0.5) / 50))
            new = done[pixel] = tuple(min(255, max(0, round(p + weight * (x + t * (y - x))))) for p, x, y in zip(pixel, da, db))
        out[i:i + 3] = bytes(new)
    return bytes(out)


# --- the player's designs ---------------------------------------------------------------------------------------------------
def home(make=False):
    folder = paths.app_dir('drafts', 'jerseys') if make else paths.app_path('drafts', 'jerseys')
    if os.path.isdir(folder) and (design_folder.is_link(folder) or design_folder.is_link(os.path.dirname(folder))):
        raise SuiteError('The designs folder is a link to another place, so nothing was read or written.', 'design_link')
    return folder


def folder_of(name, make=False):
    if not isinstance(name, str) or not NAME.fullmatch(name) or name != name.strip():
        raise SuiteError(MSG_NAME, 'jersey_name')
    if design_folder.DEVICE.fullmatch(name):                    # NUL or COM1 is a device on Windows, not a folder (REVIEW-B B09)
        raise SuiteError('Windows keeps this name for itself. Pick another one.', 'jersey_name')
    path = os.path.join(home(make), name)
    if make:
        os.makedirs(path, exist_ok=True)
    if not os.path.isdir(path) or design_folder.is_link(path):
        raise SuiteError(MSG_GONE, 'jersey_gone')
    return path


def plain(design):
    """The design when it has the outer shape; the painter's checkDesign looks at every layer. SuiteError otherwise."""
    if not isinstance(design, dict) or design.get('format') != FORMAT or design.get('version') != VERSION or design.get('make') not in MAKES \
            or not isinstance(design.get('layers'), list) or not isinstance(design.get('colours'), dict):
        raise SuiteError(MSG_BAD, 'jersey_bad')
    return design


def names():
    """[(name, make, when)] of the kept designs, the newest first."""
    out = []
    try:
        for name in os.listdir(home())[:MOST * 2]:
            path = os.path.join(home(), name, FILE)
            if NAME.fullmatch(name) and os.path.isfile(path):
                try:
                    out.append((os.path.getmtime(path), name, load(name)['make']))
                except SuiteError:
                    out.append((os.path.getmtime(path), name, ''))
    except (OSError, SuiteError):
        pass
    return [(name, make, when) for when, name, make in sorted(out, reverse=True)[:MOST]]


def load(name):
    path = os.path.join(folder_of(name), FILE)
    try:
        if os.path.getsize(path) > LARGEST:
            raise ValueError
        with open(path, encoding='utf-8') as f:
            return {**plain(json.load(f)), 'name': name}        # the folder's name wins: a copied folder keeps the old one inside
    except FileNotFoundError:
        raise SuiteError(MSG_GONE, 'jersey_gone') from None
    except (OSError, ValueError, RecursionError):
        raise SuiteError(MSG_BAD, 'jersey_bad') from None


def save(name, design):
    plain(design)
    try:
        text = json.dumps({**design, 'name': name}, indent=1, allow_nan=False)
    except (TypeError, ValueError, RecursionError):
        raise SuiteError(MSG_BAD, 'jersey_bad') from None
    if len(text) > LARGEST:
        raise SuiteError('This jersey design has too much in it.', 'jersey_large')
    known = {n for n, _make, _when in names()}
    if name not in known and len(known) >= MOST:
        raise SuiteError(f'There are {MOST} jersey designs already. Delete one first.', 'jersey_many')
    _write(os.path.join(folder_of(name, make=True), FILE), text.encode('utf-8'))


def _write(path, data):
    """write_atomic, refused where its temp name is a link: the bytes would go into the link's target (REVIEW-B B04)."""
    if design_folder.is_link(path + suite_common.TMP_SUFFIX):
        raise SuiteError('A file of this design is a link to another place, so it was not written.', 'design_link')
    suite_common.write_atomic(path, data)


def delete(name):
    shutil.rmtree(folder_of(name))


def pictures(name):
    folder = folder_of(name)
    return sorted(n for n in os.listdir(folder) if PICTURE.fullmatch(n) and os.path.isfile(os.path.join(folder, n)) and not design_folder.is_link(os.path.join(folder, n))
                  and os.path.getsize(os.path.join(folder, n)) <= LARGEST_PICTURE)[:MOST_PICTURES]    # a folder filled by hand


def add_picture(name, path):
    """Copy a picture (PNG, JPG, BMP, TGA, DDS) into the design, at most 1024 on its long side. Its file name there."""
    image = suite_image.read_replacement(path)
    w, h, rgba = image['w'], image['h'], image['rgba']
    if max(w, h) > 1024:
        k = 1024 / max(w, h)
        nw, nh = max(1, round(w * k)), max(1, round(h * k))
        rgba = suite_image.resize_smooth(rgba, w, h, nw, nh)
        w, h = nw, nh
    folder, have = folder_of(name), pictures(name)
    stem = re.sub(r'[^A-Za-z0-9 _-]+', ' ', os.path.splitext(os.path.basename(str(path)))[0]).strip()[:50] or 'picture'
    if design_folder.DEVICE.fullmatch(stem):
        stem += ' picture'                              # con.png is a device on Windows, and jersey_picture refuses it
    file, n = stem + '.png', 1
    while file in have or os.path.lexists(os.path.join(folder, file)):     # a file not listed is not written over
        n += 1
        file = f'{stem} {n}.png'
    if len(have) >= MOST_PICTURES:
        raise SuiteError(f'A design holds at most {MOST_PICTURES} pictures.', 'jersey_pictures')
    _write(os.path.join(folder, file), suite_image.write_png(w, h, bytes(rgba)))
    return file


def picture_bytes(name, file):
    if not isinstance(file, str) or file not in pictures(name):
        raise SuiteError(MSG_GONE, 'jersey_gone')
    with open(os.path.join(folder_of(name), file), 'rb') as f:
        data = f.read(LARGEST_PICTURE + 1)
    if len(data) > LARGEST_PICTURE:                     # it grew since it was listed
        raise SuiteError(MSG_GONE, 'jersey_gone')
    return data


# --- into a draft ---------------------------------------------------------------------------------------------------------
def _fit(picture, w, h):
    """A picture in the middle of a see-through w x h one, as large as nine tenths of it, keeping its shape."""
    k = min(0.9 * w / picture['w'], 0.9 * h / picture['h'])
    nw, nh = max(1, round(picture['w'] * k)), max(1, round(picture['h'] * k))
    small, out = suite_image.resize_smooth(picture['rgba'], picture['w'], picture['h'], nw, nh), bytearray(w * h * 4)
    x, y = (w - nw) // 2, (h - nh) // 2
    for row in range(nh):
        out[((y + row) * w + x) * 4:((y + row) * w + x + nw) * 4] = small[row * nw * 4:(row + 1) * nw * 4]
    return bytes(out)


def _game_logos(rgba, base, colour, w, h, skip):
    """Onto `rgba` what the game has painted into its sheet with logos and not into the one without. skip: (x0, y0, x1, y1) or None."""
    for y in range(h):
        a, b = y * w * 4, (y + 1) * w * 4
        if base[a:b] == colour[a:b]:
            continue
        for i in range(a, b, 4):
            if abs(base[i] - colour[i]) + abs(base[i + 1] - colour[i + 1]) + abs(base[i + 2] - colour[i + 2]) > 60:
                x = (i - a) // 4
                if not (skip and skip[0] <= x < skip[2] and skip[1] <= y < skip[3]):
                    rgba[i:i + 3] = colour[i:i + 3]


GEAR_WORDS = {'pant_base': 'pants sheet without logos', 'pant_colour': 'pants sheet with logos', 'sock_base': 'sock sheet without logos',
              'sock_colour': 'sock sheet with logos', 'helmet': 'helmet logo picture'}
KIT = 'kit.json'
MSG_KIT = ('Where name and numbers go and the glove and helmet colours are kept beside the pictures: they go in when the outfit is '
           'swapped in. "Use these" puts in the pictures only.')
MSG_SHAPES = 'This game has no lettering sheet called {slot}.'
MSG_HELMET = "The helmet's own logo picture (on many newer jerseys a sponsor's, or empty) is replaced by the crest."


def _gear_plan(root, index, key, slot, name, design, painted, left):
    """What the design's `gear` puts in the draft: ([rows], {slot: ('cloth', what) | ('logo', None) | ('empty', None) | ('helmet', picture)},
    the pants' logo place). Anything the game does not have or Overtime cannot write is said in `left`, never a failure."""
    gear, rows, plan = (design or {}).get('gear') or {}, [], {}
    if not gear:
        return rows, plan, None
    have = gear_of(index, slot)

    def take(one, how, words):
        if not one:
            left.append(f'The game has no {words} for this outfit.')
            return
        try:
            row = suite_texture.slot_row(root, index, one, key)
        except (SuiteError, OSError, ValueError, KeyError):
            left.append(f'Overtime could not read the {words}, so it is not in the draft.')
            return
        if not suite_texture.can_write(one, row['fmt']):
            left.append(f'Overtime cannot write {design_folder.leaf(one)}, so it is not in the draft.')
            return
        rows.append(row)
        plan[one] = how

    spot = _pant_spot(index, have)
    crest = next((l['file'] for l in design.get('layers') or () if l.get('kind') == 'picture' and l.get('spot') == 'crest'), None)
    for piece, part, many in (('pant', 'pants', 'pants'), ('sock', 'socks', 'socks')):
        if part not in gear:
            continue
        if painted.get(piece) is None:
            left.append(f'The {many} could not be painted: the game has no 3D {many} or no sheet for them here.')
            continue
        for kind in ('base', 'colour'):
            one = f'{piece}_{kind}'
            take(have[one], ('cloth', piece, kind), GEAR_WORDS[one])
    if 'pants' in gear and painted.get('pant') is not None:
        logos = gear['pants'].get('logos', 'keep')
        if logos == 'crest' and not (spot and crest):
            left.append('The crest is not on the pants: ' + ('the design has no crest picture.' if spot else 'these pants have no place for a team logo.'))
            logos = 'keep'
        every = list(have['pant_logos'].items()) + ([(None, have['pant_array'])] if have['pant_array'] else [])
        if not every:
            left.append('The game has no pants logo pictures for this outfit.')
        for n, one in every:
            empty = logos == 'clear' or logos == 'crest' and spot and n == spot[1] and spot[0].enabled
            take(one, ('empty',) if empty else ('layers', spot[1]) if n is None and logos == 'crest' and spot[0].enabled else ('logo',),
                 'pants logo picture')
    helmet = (gear.get('helmet') or {}).get('logo', 'keep')
    if helmet != 'keep':
        file = crest if helmet == 'crest' else helmet
        if file not in pictures(name):
            left.append('The helmet logo is not changed: the design has no crest picture.' if not file else
                        f'The helmet logo is not changed: {file} is not in the design.')
        else:
            take(have['helmet'], ('helmet', file), GEAR_WORDS['helmet'])
    return rows, plan, spot if gear.get('pants', {}).get('logos') == 'crest' and crest else None


def kit_of(design, look, places, sheet):
    """kit.json of a draft: what of the design is not a picture, for the swap. {} when the design has none of it."""
    out, design = {}, design or {}
    moved = {k: round(float(v), 3) for k, v in (places or {}).items()
             if k in suite_placesread.LIMITS and isinstance(v, (int, float)) and not isinstance(v, bool) and v
             and suite_placesread.LIMITS[k][0] <= v <= suite_placesread.LIMITS[k][1]}
    if not sheet:
        moved.pop('closer', None), moved.pop('nameCloser', None)       # without the wider letters they would look squeezed
    elif moved.get('closer') or moved.get('nameCloser'):
        moved['sheet'] = suite_placesread.LETTERING
    if moved:
        out['places'] = moved
    colours = design.get('colours') or {}
    tones = colours.get(look) or next(iter(colours.values()), {})
    for part, keys in (('gloves', ('main', 'second', 'trim', 'lettering')), ('helmet', ('shell', 'second', 'lettering'))):
        asked = (design.get('gear') or {}).get(part) or {}
        got = {k: str(tones.get(asked[k], asked[k])).upper() for k in keys if k in asked}
        if got:
            out[part] = got
    return {'format': 1, **out} if out else {}


def finish(root, index, key, slot, name, look, painted, replaced, game_version, design=None, report=None, places=None):
    """A new draft with pictures for one jersey: both sheets, the lettering, and every logo, empty where the design replaces it. painted: {'base',
    'colour', 'font' or None}, and with the design's `gear` also 'pant' and 'sock', PNG bytes. report: a dict that gets 'made' (names of the
    textures in the draft) and 'left_out' (sentences). Returns the draft's name. The cloth map in the base sheet's see-through part stays the game's own."""
    names_, made = slots_of(index, slot), {}
    if not names_['base']:
        raise SuiteError(MSG_OLD, 'jersey_old')
    for what in ('base', 'colour', 'font'):
        if painted.get(what) is None:
            if what == 'font':
                continue
            raise SuiteError(MSG_FINAL, 'jersey_final')
        made[what] = suite_image.read_image(painted[what])
    wanted = [names_['colour'], names_['base']] + ([names_['font']] if 'font' in made and names_['font'] else [])
    res = index.get('res') or {}
    empty = sorted({n for n in replaced if isinstance(n, int) and not isinstance(n, bool) and 0 <= n < 64})
    singles = {f"{names_['stem']}{n}_color" for n in empty} & set(res)
    logos = {f"{names_['stem']}{n}_color" for n in range(64)} & set(res)     # every logo, so another jersey gets what was looked at
    wanted += sorted(logos) + ([names_['array']] if names_['array'] else [])
    kept = (logos - singles) | ({names_['array']} if names_['array'] and not empty else set())       # the game's own, as they are

    def row(slot):                                     # a kept logo that cannot be read is left out, as one that cannot be written
        try:
            return suite_texture.slot_row(root, index, slot, key)
        except (SuiteError, OSError, ValueError, KeyError):
            if slot in kept and slot in logos:
                return None
            raise
    rows = [r for r in map(row, wanted) if r is not None]
    left = []
    for piece in ('pant', 'sock'):
        if painted.get(piece) is not None:
            made[piece] = suite_image.read_image(painted[piece])
    rows = [r for r in rows if r['slot'] not in kept or suite_texture.can_write(r['slot'], r['fmt'])]
    bad = next((r['slot'] for r in rows if not suite_texture.can_write(r['slot'], r['fmt'])), None)
    if bad:
        raise SuiteError(f'Overtime cannot write {design_folder.leaf(bad)}.', 'jersey_format')
    more, plan, pant_spot = _gear_plan(root, index, key, slot, name, design, made, left)
    more = [r for r in more if r['slot'] not in {one['slot'] for one in rows}]
    top, stem, n = design_ctl.home(make=True), f'{name[:49 - len(look)].rstrip()} {look}', 1     # the look stays (REVIEW-B B12)
    draft = stem
    while os.path.lexists(os.path.join(top, draft)):
        n += 1
        draft = f'{stem}-{n}'
    folder = os.path.join(top, draft)
    try:
        kept_as = design_folder.save_folder(root, index, rows + more, folder, game_version)
        own = {}                                            # the game's own pants and socks sheets, before they are written over
        for item in kept_as['items']:
            how = plan.get(item['slot'])
            if how and how[0] == 'cloth':
                own[how[1], how[2]] = suite_image.read_image(os.path.join(folder, item['file']))
        wider = painted.get('fontCloser') if 'font' in made and names_['font'] else None
        kit = kit_of(design, look, places, wider)
        if kit.get('places', {}).get('sheet'):
            font = next(i for i in kept_as['items'] if i['slot'] == names_['font'])
            image = suite_image.read_image(wider)
            if (image['w'], image['h']) != (font['w'], font['h']):
                raise SuiteError(MSG_FINAL, 'jersey_final')
            rgba = bytearray(image['rgba'])                 # the see-through part is the letters' own shape, drawn wider
            suite_common.write_atomic(os.path.join(folder, suite_placesread.LETTERING), suite_image.write_png(font['w'], font['h'], bytes(rgba)))
        if kit:
            suite_common.write_atomic(os.path.join(folder, KIT), json.dumps(kit, indent=1).encode('utf-8'))
        for item in kept_as['items']:
            path, w, h = os.path.join(folder, item['file']), item['w'], item['h']
            what = next((k for k in ('colour', 'base', 'font') if names_[k] == item['slot']), None)
            how = plan.get(item['slot'])
            if how and how[0] == 'cloth':
                image = made[how[1]]
                if (image['w'], image['h']) != (w, h):
                    raise SuiteError(MSG_FINAL, 'jersey_final')
                rgba = bytearray(image['rgba'])
                if how[2] == 'base':
                    rgba[3::4] = own[how[1], 'base']['rgba'][3::4]
                elif (how[1], 'base') in own and (design['gear'].get('pants', {}).get('logos') != 'clear' or how[1] != 'pant'):
                    skip = None
                    if how[1] == 'pant' and pant_spot and pant_spot[0].enabled:
                        s = pant_spot[0]
                        skip = (int((s.tx - s.sx) * w), int((1 - s.ty - s.sy) * h), int((s.tx + s.sx) * w) + 1, int((1 - s.ty + s.sy) * h) + 1)
                    _game_logos(rgba, own[how[1], 'base']['rgba'], own[how[1], 'colour']['rgba'], w, h, skip)
                suite_common.write_atomic(path, suite_image.write_png(w, h, bytes(rgba)))
            elif how and (how[0] == 'empty' or how[0] == 'layers' and item['layer'] == how[1]):
                suite_common.write_atomic(path, suite_image.write_png(w, h, bytes(w * h * 4)))
            elif how and how[0] == 'helmet':
                picture_ = suite_image.read_image(picture_bytes(name, how[1]))
                suite_common.write_atomic(path, suite_image.write_png(w, h, _fit(picture_, w, h)))
            elif what:
                image = made[what]
                if (image['w'], image['h']) != (w, h):
                    raise SuiteError(MSG_FINAL, 'jersey_final')
                rgba = bytearray(image['rgba'])
                if what != 'colour':
                    rgba[3::4] = suite_image.read_image(path)['rgba'][3::4]
                suite_common.write_atomic(path, suite_image.write_png(w, h, bytes(rgba)))
            elif item['slot'] in singles or item['slot'] == names_['array'] and item['layer'] in empty:
                suite_common.write_atomic(path, suite_image.write_png(w, h, bytes(w * h * 4)))
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    if report is not None:
        report['made'] = [design_folder.leaf(r['slot']) for r in rows + more]
        report['left_out'] = list(dict.fromkeys(left))
        if kit:
            report['kit'] = MSG_KIT
        if any(how[0] == 'helmet' for how in plan.values()):
            report['helmet'] = MSG_HELMET
    return draft
