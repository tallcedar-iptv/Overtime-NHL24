"""design_views: a design's jersey on the player, so that a helper can look at its own work from the front, the side and the back.

The page's own viewer (web/js/tabs/jersey-view.js, makeViewer) draws it in a browser without a window (browser.py): the game's models,
the design's pictures in place of the game's sheets, and the name and numbers where the game puts them. Read only, apart from the PNGs
it saves in the design's own views folder.
"""
import base64
import json
import os

from ..app import design_folder, procs, suite_common, suite_image, suite_jersey3d
from ..app.suite_common import SuiteError
from . import actions, browser
from . import design as drafts

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'web')    # as window/server.py finds it, exe too
MODULES = tuple(os.path.join(WEB, *p.split('/')) for p in
                ('vendor/react.production.min.js', 'vendor/react-dom.production.min.js', 'js/tabs/jersey-view.js'))
TURNS = {'front': 0.0, 'back': 3.141592653589793, 'right': 1.5707963267948966, 'left': -1.5707963267948966,
         'side': 1.5707963267948966, 'above': 0.0}          # the player's own right and left; side is the page's Side button
SIZES = (256, 1024)
VIEWS = 'views'                                             # in the design's folder
BACKGROUND = (138, 143, 150)                                # a plain grey, so that dark and white jerseys both show
LARGEST_SIDE = 4096
SECONDS = 120
PIECES = ('jersey', 'pant', 'sock')
MSG_GAME = 'NHL 24 is running, so no pictures are drawn now: close the game and try again.'
MSG_UNSURE = 'Windows did not say whether NHL 24 is running, so no pictures were drawn. Try again.'
MSG_NO_JERSEY = ('This design has no jersey picture, so there is nothing to put on the player. Start a design with a jersey sheet '
                 '(its name ends in _color or _base_color).')

# The end of a drawing script: `viewer` has the model and its sheets. One flat picture for each side, over a plain grey.
DRAW = r'''
viewer.letter(job.text);
const gl = canvas.getContext('webgl2'), n = job.size, seen = new Uint8Array(n * n * 4);
for (const [side, turn] of job.sides) {
  viewer.draw({ turn, tilt: side === 'above' ? -0.75 : 0, zoom: 1 });
  gl.readPixels(0, 0, n, n, gl.RGBA, gl.UNSIGNED_BYTE, seen);
  if (gl.getError()) throw new Error('webgl');
  const flat = new Uint8Array(n * n * 4);                   // over the grey (the pixels are times alpha), rows from the top
  for (let y = 0; y < n; y++) {
    for (let x = 0; x < n; x++) {
      const from = ((n - 1 - y) * n + x) * 4, to = (y * n + x) * 4, rest = 255 - seen[from + 3];
      for (let c = 0; c < 3; c++) flat[to + c] = Math.min(255, seen[from + c] + Math.round(job.background[c] * rest / 255));
      flat[to + 3] = 255;
    }
  }
  output(side, flat);
}
'''

SCRIPT = r'''
import { makeViewer, readModel } from 'jersey-view.js';
const job = JSON.parse(new TextDecoder().decode(inputs.job));
const canvas = document.createElement('canvas');
canvas.width = canvas.height = job.size;
const viewer = makeViewer(canvas);
if (!viewer) throw new Error('no WebGL');
viewer.load(readModel(inputs.model.slice().buffer));
for (const [what, p] of Object.entries(job.pictures)) {
  const pic = { w: p.w, h: p.h, rgba: inputs[what] };
  if (what === 'font') viewer.font(pic); else viewer.sheet(what, pic);
}
''' + DRAW


def _no(text):
    return actions.ActionError(text)


def _sheet_of(slot):
    """(piece, game's name, is it the sheet without logos) of a sheet slot the viewer can take, else None."""
    folder, _, leaf = slot.rpartition('/')
    for end, base in (('_base_color', True), ('_color', False)):
        if leaf.endswith(end):
            for piece in (*PIECES, 'font'):
                if leaf.startswith(piece + '_'):
                    return piece, f'{folder}/{leaf[len(piece) + 1:-len(end)]}', base
            return None
    return None


def _picture(folder, item):
    """(w, h, rgba) of one of the design's pictures, at exactly the size its texture has."""
    file = item['file']
    path = drafts._picture_path(folder, file)
    try:
        with open(path, 'rb') as f:
            head = f.read(32)
        size = design_folder._png_size(head) if head.startswith(design_folder.PNG_SIG) else None
        if size is None:
            raise _no(f'{file} is not a PNG picture.')
        if size != (item.get('w'), item.get('h')) or not all(0 < n <= LARGEST_SIDE for n in size):
            raise _no(f"{file} is {size[0]} by {size[1]}, and it needs to be {item.get('w')} by {item.get('h')}.")
        image = suite_image.read_image(path)
    except FileNotFoundError:
        raise _no(f'{file} is not in the design any more.') from None
    except (SuiteError, OSError):
        raise _no(f'{file} could not be read as a picture.') from None
    return image['w'], image['h'], bytes(image['rgba']), design_folder.fingerprint(image['w'], image['h'], image['rgba'])


def _sheets(folder):
    """The design's sheets for one jersey: ((game's name of the jersey), {piece: (item, is base)}, [other jerseys])."""
    found = {}
    for item in drafts._items(folder).values():
        got = None if item.get('layer', 0) else _sheet_of(item['slot'])
        if got:
            piece, name, base = got
            found.setdefault(name, {}).setdefault(piece, {})[base] = item
    jerseys = [name for name, pieces in found.items() if 'jersey' in pieces]
    if not jerseys:
        raise _no(MSG_NO_JERSEY)
    return jerseys[0], found[jerseys[0]], jerseys[1:]


def _gear(folder):
    """The pants, socks and lettering of another design, {piece: (item, is base)}: worn with the first design's jersey."""
    found = {}
    for item in drafts._items(folder).values():
        got = None if item.get('layer', 0) else _sheet_of(item['slot'])
        if got and got[0] != 'jersey':
            found.setdefault(got[0], {}).setdefault(got[2], item)
    if not found:
        raise _no('The gear design has no pants, socks or lettering to show.')
    return found


def _choose(folder, both):
    """The picture to show of a piece: the one with logos, unless only the one without them was changed."""
    read = {base: (item, _picture(folder, item)) for base, item in both.items()}
    changed = [base for base, (item, pic) in read.items() if pic[3] != item['original']]
    base = changed[0] if len(changed) == 1 else False not in read
    return base, read[base][1]


def _check(sides, size, name, number):
    if sides is None:
        sides = ['front', 'side', 'back']
    if not isinstance(sides, list) or not sides or not all(isinstance(s, str) and s in TURNS for s in sides):
        raise _no(f'sides is a list of {", ".join(TURNS)}.')
    if not isinstance(size, int) or not SIZES[0] <= size <= SIZES[1]:
        raise _no(f'size is {SIZES[0]} to {SIZES[1]}.')
    if not isinstance(name, str) or len(name) > 30 or not isinstance(number, int) or not 0 <= number <= 99:
        raise _no('name is at most 30 characters and number 0 to 99.')
    return list(dict.fromkeys(sides))


def _refuse_while_playing():
    try:
        running = procs.game_running()
    except OSError:
        raise _no(MSG_UNSURE) from None
    if running:
        raise _no(MSG_GAME)


def design_views(bridge, design, sides=None, size=512, name='Player', number=24, gear=None):
    sides = _check(sides, size, name, number)
    folder = drafts._design_dir(design)
    _refuse_while_playing()
    jersey, pieces, others = _sheets(folder)
    pieces = {what: (folder, both) for what, both in pieces.items()}
    if gear is not None:
        worn = drafts._design_dir(gear)
        pieces.update({what: (worn, both) for what, both in _gear(worn).items()})
    root, _version, index, _rows = drafts._game(bridge)
    jersey_folder, _, leaf = jersey.rpartition('/')
    try:
        model = suite_jersey3d.build(root, index, f'{jersey_folder}/jersey_{leaf}_color', '')
    except SuiteError as err:
        raise _no(str(err)) from None
    except (OSError, MemoryError, KeyError, TypeError, ValueError, IndexError):
        raise _no(suite_jersey3d.MSG_READ) from None
    head = json.loads(model[8:8 + int.from_bytes(model[4:8], 'little')])
    inputs, pictures, used, notes = {'model': model}, {}, {}, []
    for what, (where, both) in pieces.items():
        if what in head['missing'] or (what == 'font' and not head['letters']):
            continue
        base, (w, h, rgba, _print) = _choose(where, both)
        inputs[what], pictures[what], used[what] = rgba, {'w': w, 'h': h}, both[base]['file']
        if base:
            notes.append(f'Only the {what} sheet without logos is drawn ({used[what]}), so logos are missing on the {what}.')
    notes += [f'The game has no 3D {what} for this jersey.' for what in head['missing']]
    if not head['letters']:
        notes.append('This jersey has no name and numbers in the 3D view.')
    if gear is not None:
        notes.append(f'The pants, socks and lettering in the design {gear} are drawn with this jersey.')
    if others:
        notes.append(f'Only the jersey {leaf} is drawn; the design also has ' + ', '.join(o.rpartition('/')[2] for o in others) + '.')
    inputs['job'] = json.dumps({'size': size, 'sides': [[s, TURNS[s]] for s in sides], 'pictures': pictures,
                                'text': {'name': name, 'number': number}, 'background': BACKGROUND}).encode()
    _refuse_while_playing()                                 # the reading took a while
    out = browser.run(MODULES, SCRIPT, inputs, SECONDS)
    if any(len(out.get(s, b'')) != size * size * 4 for s in sides):
        raise _no(browser.MSG_FAILED)
    pngs = {s: suite_image.write_png(size, size, out[s]) for s in sides}
    _save(folder, pngs)
    return {'design': design, 'pictures': [f'{VIEWS}/{s}.png' for s in sides], 'drawn_with': used,
            'the_games_own': [p for p in PIECES if p not in used and p not in head['missing']],
            'note': ' '.join(notes), 'images_png': [base64.b64encode(pngs[s]).decode('ascii') for s in sides]}


def _save(folder, pngs):
    top = os.path.join(folder, VIEWS)
    if design_folder.is_link(folder) or design_folder.is_link(top):
        raise _no('The views folder is a link to another place, so nothing was written.')
    try:
        os.makedirs(top, exist_ok=True)
        for side, png in pngs.items():
            path = design_folder.inside(top, f'{side}.png')
            if not path or design_folder.is_link(path + suite_common.TMP_SUFFIX):
                raise _no('A picture in the views folder is a link to another place, so it was not written.')
            suite_common.write_atomic(path, png)
    except OSError:
        raise _no('The pictures could not be saved in the design\'s views folder.') from None


_S = actions._schema
ACTIONS = (
    actions.Action('design_views', 'Look at a design on the player in 3D: its jersey sheet (and pants, socks, font when the design '
                   'has them; the rest is the game\'s own) with a name and number, as PNG pictures from front, side and back (also '
                   'left, right: the player\'s own). size 256 to 1024. Takes some seconds; not while NHL 24 runs. Saved only in the '
                   'design\'s views folder. gear: another design whose pants, socks and lettering are worn with this jersey.',
                   _S({'design': drafts._NAME, 'gear': drafts._NAME, 'sides': {'type': 'array', 'maxItems': 5, 'items': {'type': 'string', 'enum': list(TURNS)}},
                       'size': {'type': 'integer', 'minimum': SIZES[0], 'maximum': SIZES[1]},
                       'name': {'type': 'string', 'maxLength': 30}, 'number': {'type': 'integer', 'minimum': 0, 'maximum': 99}},
                      ('design',)), design_views, most=6 << 20),
)
