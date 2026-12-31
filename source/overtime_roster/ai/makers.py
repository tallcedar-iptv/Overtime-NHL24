"""What turns an idea into a picture of a design draft (docs/DESIGN-FOLDER.md): SVG drawn by Edge without a window, PhotoCraft when it is
installed, and a picture service when the player gave one. Each only writes into the design's folder.

- SVG is a stranger's file: it is read, only known elements and attributes are written out again, and Edge gets a page that may load
  nothing, with no way to the internet and a time limit.
- PhotoCraft gets a short list of commands, none of which opens or saves a file.
- The picture service costs the player money, so it needs their key (secret.py), and there is a limit for each day.
"""
import base64
import datetime
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.parse
import xml.etree.ElementTree as ET

from ..app import design_folder, paths, suite_common, suite_image
from ..app.suite_common import SuiteError
from . import actions, secret
from .painter import A_DAY, _used, _write_painter, check_address, painter
from . import design as drafts

SVG = 'http://www.w3.org/2000/svg'
LINK = '{http://www.w3.org/1999/xlink}href'
MOST_SVG = 1 << 20
MOST_ELEMENTS = 5000
MOST_DRAWN = 50_000             # with every <use> counted as what it repeats
MOST_ART = 40 << 20
SECONDS = 40
ELEMENTS = frozenset('''svg g defs symbol use title desc path rect circle ellipse line polyline polygon text tspan textPath image clipPath mask
 pattern linearGradient radialGradient stop marker filter feGaussianBlur feOffset feMerge feMergeNode feFlood feComposite feBlend
 feColorMatrix feMorphology feTurbulence feDisplacementMap feDropShadow'''.split())
ATTRIBUTES = frozenset('''id class x y x1 y1 x2 y2 cx cy r rx ry dx dy fx fy width height d points transform viewBox preserveAspectRatio
 fill fill-opacity fill-rule clip-rule stroke stroke-width stroke-opacity stroke-linecap stroke-linejoin stroke-dasharray stroke-dashoffset
 stroke-miterlimit opacity color font-family font-size font-weight font-style font-stretch letter-spacing word-spacing text-anchor
 dominant-baseline textLength lengthAdjust startOffset rotate paint-order offset stop-color stop-opacity gradientUnits gradientTransform
 spreadMethod patternUnits patternContentUnits patternTransform clip-path clipPathUnits mask maskUnits maskContentUnits filter filterUnits
 primitiveUnits in in2 result stdDeviation operator mode type values k1 k2 k3 k4 radius baseFrequency numOctaves seed stitchTiles scale
 xChannelSelector yChannelSelector flood-color flood-opacity color-interpolation-filters marker-start marker-mid marker-end markerWidth markerHeight refX refY orient
 markerUnits visibility display mix-blend-mode style'''.split())
BAD_VALUE = re.compile(r'\\|@|expression|javascript|/\*|image-set|\bsrc\b', re.I)
URL = re.compile(r'url\(\s*(["\']?)#[\w.:-]+\1\s*\)', re.I)
NAME = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_-]{0,59}\.(?:png|jpg|webp)')

COMMANDS = ('edit.fill', 'edit.clear', 'select.all', 'select.deselect', 'select.inverse', 'select.rect', 'layer.new.layer', 'layer.duplicate',
            'layer.select', 'layer.setProps', 'layer.mergeDown', 'layer.flattenImage', 'layer.newFillLayer.solidColor',
            'layer.newFillLayer.gradient', 'layer.newAdjustmentLayer.brightnessContrast', 'layer.newAdjustmentLayer.levels',
            'layer.newAdjustmentLayer.hueSaturation', 'layer.newAdjustmentLayer.colorBalance', 'image.adjustments.brightnessContrast',
            'image.adjustments.levels', 'image.adjustments.hueSaturation', 'image.adjustments.desaturate', 'image.adjustments.invert',
            'paint.gradient', 'paint.stroke', 'shape.create', 'type.create', 'layer.translate', 'filter.blur.gaussianBlur',
            'filter.blur.motionBlur', 'filter.noise.addNoise', 'filter.sharpen.unsharpMask', 'filter.render.clouds', 'filter.gallery.texturizer',
            'filter.gallery.grain', 'filter.other.colorToAlpha')
MOST_IMAGES, MOST_INSIDE = 50, 100 << 20             # pictures in one SVG, and their bytes together
MOST_STEPS = 40
FORBIDDEN = {'path', 'file', 'files', 'folder', 'profile', 'url', 'src', 'source', 'script', 'preset'}
MSG_NO_PAINTER = 'No picture service is set. The player can add one in Overtime: Tools, Assistant, TallCedar terminal. It costs money.'


def _no(text):
    return actions.ActionError(text)


# --- pictures an SVG may use ----------------------------------------------------------------------------------------------
def kind_of(data):
    if data.startswith(design_folder.PNG_SIG):
        return 'png'
    if data.startswith(b'\xff\xd8\xff'):
        return 'jpg'
    return 'webp' if data[:4] == b'RIFF' and data[8:12] == b'WEBP' else ''


def _picture(ref, bridge, folder, item):
    """The bytes behind photo:<name>, art:<name>, now: or original: in an SVG."""
    where, _, name = ref.partition(':')
    if where in ('photo', 'art') and NAME.fullmatch(name):
        top = paths.app_path('terminal', 'photos') if where == 'photo' else os.path.join(folder, 'art')
        path = os.path.join(top, name)
        if os.path.isfile(path) and not design_folder.is_link(top) and not design_folder.is_link(path) and os.path.getsize(path) <= MOST_ART:
            with open(path, 'rb') as f:
                return f.read()
        raise _no(f'There is no picture {ref}.')
    if ref == 'now:':
        with open(drafts._picture_path(folder, item['file']), 'rb') as f:
            return f.read()
    if ref == 'original:':
        w, h, rgba = _original(bridge, item)
        return suite_image.write_png(w, h, rgba)
    raise _no('A picture in the SVG must be photo:<name>, art:<name>, now: or original:. Web addresses and files are not used.')


def _original(bridge, item):
    root, _version, index, rows = drafts._game(bridge)
    if item['slot'] not in rows:
        raise _no('This game has no texture for that picture.')
    res, layers = design_folder._decoded_layers(root, index, item['slot'])
    return res.width, res.height, layers[min(item.get('layer', 0), len(layers) - 1)]


# --- SVG ------------------------------------------------------------------------------------------------------------------
def clean_svg(text, picture):
    """The SVG written out again with only what is known. `picture(ref)` gives the bytes of a picture. ActionError otherwise."""
    if not isinstance(text, str) or len(text) > MOST_SVG:
        raise _no('That SVG is larger than 1 MB.')
    if re.search(r'<!(?!--)', text):
        raise _no('An SVG with a DOCTYPE or an entity is not drawn.')
    try:
        root = ET.fromstring(text)
    except (ET.ParseError, ValueError, RecursionError) as err:
        raise _no(f'That is not a readable SVG: {str(err)[:80]}.') from None
    if root.tag not in ('svg', f'{{{SVG}}}svg'):
        raise _no('That is not an SVG.')
    every = list(root.iter())
    if len(every) > MOST_ELEMENTS:
        raise _no(f'That SVG has more than {MOST_ELEMENTS} parts.')
    ids, seen, inside, images = {}, {}, 0, 0
    for e in every:
        tag = e.tag.replace(f'{{{SVG}}}', '') if isinstance(e.tag, str) else ''
        if tag not in ELEMENTS:
            raise _no(f'<{tag[:30] or "?"}> is not allowed in an SVG here.')
        out = {}
        for key, value in e.attrib.items():
            if key in ('href', LINK):
                if tag == 'image':
                    images += 1
                    if images > MOST_IMAGES:
                        raise _no(f'That SVG has more than {MOST_IMAGES} pictures in it. Use one picture again with <use>.')
                    if value not in seen:
                        data = picture(value)
                        mime = {'png': 'png', 'jpg': 'jpeg', 'webp': 'webp'}.get(kind_of(data))
                        if not mime:
                            raise _no('That picture is not a PNG, JPG or WebP.')
                        seen[value] = f'data:image/{mime};base64,' + base64.b64encode(data).decode()
                    value = seen[value]
                    inside += len(value)
                    if inside > MOST_INSIDE:
                        raise _no('The pictures in that SVG are too large together. Use one picture again with <use>.')
                elif not re.fullmatch(r'#[\w.:-]+', value):
                    raise _no('A link in the SVG may only point to a part of the same SVG.')
                key = 'href'
            elif key not in ATTRIBUTES:
                raise _no(f'The attribute {key[:40]} is not allowed in an SVG here.')
            elif BAD_VALUE.search(value) or 'url' in URL.sub('', value).lower():
                raise _no(f'The value of {key} is not allowed in an SVG here.')
            out[key] = value
        e.attrib.clear()
        e.attrib.update(out)
        e.tag = tag
        if out.get('id'):
            ids[out['id']] = e
    weight, open_ = {}, set()

    def drawn(e, deep=0):
        """How many parts are drawn, with <use> repeated. A picture that uses itself, or millions of parts, ends here."""
        if id(e) in weight:
            return weight[id(e)]
        if id(e) in open_ or deep > 100:
            raise _no('That SVG repeats itself without an end.')
        open_.add(id(e))
        n = 1 + sum(drawn(c, deep + 1) for c in e)
        if e.tag == 'use':
            target = ids.get(e.attrib.get('href', '')[1:])
            n += drawn(target, deep + 1) if target is not None else 0
        open_.discard(id(e))
        if n > MOST_DRAWN:
            raise _no('That SVG draws too many parts.')
        weight[id(e)] = n
        return n
    drawn(root)
    if 'viewBox' not in root.attrib:
        size = [re.fullmatch(r'([\d.]+)(?:px)?', root.attrib.get(k, '')) for k in ('width', 'height')]
        if not all(size):
            raise _no('Give the SVG a viewBox, for example viewBox="0 0 2048 2048".')
        root.set('viewBox', f'0 0 {size[0][1]} {size[1][1]}')
    for k in ('width', 'height', 'x', 'y', 'style', 'transform'):
        root.attrib.pop(k, None)
    root.set('xmlns', SVG)
    root.set('preserveAspectRatio', 'none')
    return ET.tostring(root, encoding='unicode')


def find_edge():
    for var in ('ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA'):
        for tail in (r'Microsoft\Edge\Application\msedge.exe', r'Google\Chrome\Application\chrome.exe'):
            path = os.path.join(os.environ.get(var) or 'C:\\none', tail)
            if os.path.isfile(path):
                return path
    return ''


def _run(argv, seconds=SECONDS, cwd=None):
    """Run a program without a window. It and what it started are stopped when the time is over."""
    proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    try:
        out, err = proc.communicate(timeout=seconds)
        return proc.returncode, out.decode('utf-8', 'replace'), err.decode('utf-8', 'replace')
    except subprocess.TimeoutExpired:
        if os.name == 'nt':
            subprocess.run(['taskkill', '/T', '/F', '/PID', str(proc.pid)], capture_output=True, creationflags=0x08000000)
        proc.kill()
        proc.communicate()
        raise _no(f'It took longer than {seconds} seconds and was stopped. Make it simpler.') from None


def render(svg, w, h, seconds=SECONDS):
    """A cleaned SVG as a PNG of w by h."""
    edge = find_edge()
    if not edge:
        raise _no('Neither Edge nor Chrome was found on this PC, so SVG cannot be drawn.')
    folder = tempfile.mkdtemp(prefix='ot24-draw-')
    try:
        page, out = os.path.join(folder, 'page.html'), os.path.join(folder, 'out.png')
        with open(page, 'w', encoding='utf-8') as f:
            f.write('<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
                    'img-src data:; style-src \'unsafe-inline\'">'
                    f'<style>*{{margin:0}}body>svg{{display:block;width:{w}px;height:{h}px}}</style>{svg}')
        _run([edge, '--headless=new', '--disable-gpu', '--hide-scrollbars', '--force-device-scale-factor=1', '--no-first-run',
              '--disable-extensions', '--disable-background-networking', '--disable-component-update', '--proxy-server=127.0.0.1:9',
              '--default-background-color=00000000', f'--user-data-dir={os.path.join(folder, "user")}', f'--window-size={w},{h}',
              f'--screenshot={out}', 'file:///' + urllib.parse.quote(page.replace('\\', '/'), safe='/:')], seconds)
        try:
            with open(out, 'rb') as f:
                data = f.read()
        except OSError:
            raise _no('The browser did not draw the picture.') from None
        if design_folder._png_size(data[:32]) != (w, h):
            raise _no('The browser drew a picture of another size.')
        return data
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def _item(name, file):
    folder = drafts._design_dir(name)
    items = drafts._items(folder)
    if file not in items:
        raise _no(f'This design has no picture called {str(file)[:80]}. Its pictures: ' + ', '.join(sorted(items)[:20]) + '.')
    return folder, items[file]


def _store(bridge, folder, item, data, keep_see_through):
    """Check a finished picture like any other, take the see-through part of the original when asked, save it in the draft."""
    try:
        image = suite_image.read_image(data)
    except SuiteError:
        raise _no('The picture that was made could not be read.') from None
    if (image['w'], image['h']) != (item['w'], item['h']):
        raise _no(f"The picture came out {image['w']} by {image['h']}, and {item['file']} needs {item['w']} by {item['h']}.")
    if keep_see_through:
        rgba = bytearray(image['rgba'])
        rgba[3::4] = _original(bridge, item)[2][3::4]
        data = suite_image.write_png(image['w'], image['h'], bytes(rgba))
    suite_common.write_atomic(drafts._picture_path(folder, item['file']), data)
    return {'file': item['file'], 'w': item['w'], 'h': item['h'], 'note': 'Saved in the draft only. Look at it with preview, then check_design.'}


def draw_svg(bridge, design, file, svg, keep_see_through=False):
    folder, item = _item(design, file)
    clean = clean_svg(svg, lambda ref: _picture(ref, bridge, folder, item))
    return _store(bridge, folder, item, render(clean, item['w'], item['h']), keep_see_through)


# --- PhotoCraft -----------------------------------------------------------------------------------------------------------
def find_photocraft():
    path = os.path.join(os.environ.get('ProgramFiles') or 'C:\\none', 'ArtCraft', 'PhotoCraft', 'photocraft-cli.exe')
    return path if os.path.isfile(path) else ''


def _plain(value, deep=0):
    """True when parameters hold only numbers and short words, and nothing that names a file."""
    if isinstance(value, dict):
        return deep < 6 and all(isinstance(k, str) and k.lower() not in FORBIDDEN and _plain(v, deep + 1) for k, v in value.items())
    if isinstance(value, list):
        return deep < 6 and len(value) <= 2000 and all(_plain(v, deep + 1) for v in value)
    return not isinstance(value, str) or len(value) <= 300 and not re.search(r'[\\/]|^\w:|\.\w{2,5}$', value)


def photocraft(bridge, design, file, steps, start='now', keep_see_through=False):
    folder, item = _item(design, file)
    exe = find_photocraft()
    if not exe:
        raise _no('PhotoCraft is not installed on this PC. Use draw_svg.')
    if not isinstance(steps, list) or not 1 <= len(steps) <= MOST_STEPS:
        raise _no(f'Give 1 to {MOST_STEPS} steps.')
    argv = []
    for s in steps:
        if not isinstance(s, dict) or s.get('command') not in COMMANDS:
            raise _no(f'{str(s.get("command") if isinstance(s, dict) else s)[:60]} is not one of the commands makers lists.')
        params = s.get('params') or {}
        if not isinstance(params, dict) or not _plain(params):
            raise _no(f'The parameters of {s["command"]} may not name files, folders or scripts.')
        argv += ['--cmd', s['command'], '--params', json.dumps(params)]
    work = tempfile.mkdtemp(prefix='ot24-craft-')
    try:
        out = os.path.join(work, 'out.png')
        if start == 'blank':
            first = ['--new', json.dumps({'width': item['w'], 'height': item['h'], 'background': 'transparent'})]
        else:
            first = [os.path.join(work, 'in.png')]
            shutil.copyfile(drafts._picture_path(folder, item['file']), first[0])
        code, said, err = _run([exe, 'run', *first, *argv, '--out', out, '--no-gpu'], cwd=work)
        if code or not os.path.isfile(out):
            text = ' '.join((err or said).replace(work, '').split())[-300:]
            raise _no(f'PhotoCraft refused: {text}')
        with open(out, 'rb') as f:
            data = f.read()
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return _store(bridge, folder, item, data, keep_see_through)


# --- a picture service ------------------------------------------------------------------------------------------------------
def paint(bridge, design, name, prompt):
    folder = drafts._design_dir(design)
    config, key = painter(), secret.load()
    if not config or not key:
        raise _no(MSG_NO_PAINTER)
    import http.client              # here and nowhere else: the bridge loads no network code until the player set a service
    import urllib.error

    from ..app import net
    if not NAME.fullmatch(name + '.png'):
        raise _no('The name of a painted picture is letters, digits, - and _.')
    used = _used(config)
    if used >= A_DAY:
        raise _no(f'{A_DAY} pictures were painted today. That is the limit for a day, because each one costs money.')
    check_address(config['url'])
    _write_painter({**config, 'day': datetime.date.today().isoformat(), 'used': used + 1})     # counted before: a lost answer costs too
    req = net.request(config['url'], {'Content-Type': 'application/json'})
    req.add_unredirected_header('Authorization', 'Bearer ' + key)
    req.data = json.dumps({'model': config['model'], 'prompt': prompt}).encode()
    try:
        with net.urlopen(req, 180) as answer:
            got = json.loads(answer.read(MOST_ART * 2))
        first = got['data'][0]
        if first.get('b64_json'):
            data = base64.b64decode(first['b64_json'])
        else:                                                           # some services answer with an address of the picture
            if urllib.parse.urlsplit(first['url']).scheme != 'https':
                raise ValueError
            with net.urlopen(net.request(first['url']), 120) as answer:
                data = answer.read(MOST_ART + 1)
    except urllib.error.HTTPError as err:
        words = {401: 'The key was refused.', 402: 'The account has no money left.', 403: 'The key may not do this.', 429: 'Too many requests, or no money left.'}
        raise _no(f'The picture service said no ({err.code}). {words.get(err.code, "Look at the address and the model name.")}') from None
    except (OSError, http.client.HTTPException):
        raise _no('The picture service did not answer.') from None
    except (ValueError, KeyError, IndexError, TypeError, AttributeError):
        raise _no('The picture service answered in a way Overtime does not know.') from None
    kind = kind_of(data)
    if not kind or len(data) > MOST_ART:
        raise _no('The picture service did not send a picture.')
    top = os.path.join(folder, 'art')
    if design_folder.is_link(top):
        raise _no('The art folder is a link to another place, so nothing was written.')
    os.makedirs(top, exist_ok=True)
    suite_common.write_atomic(os.path.join(top, f'{name}.{kind}'), data)
    return {'picture': f'art:{name}.{kind}', 'left_today': A_DAY - used - 1,
            'note': 'Use it in draw_svg as <image href="art:..." .../>, with exact stripes and letters on top.'}


def makers(bridge):
    config, crafts = painter(), bool(find_photocraft())
    ready = bool(config and secret.load())
    try:
        photos = sorted(n for n in os.listdir(paths.app_path('terminal', 'photos')) if NAME.fullmatch(n))[:50]
    except OSError:
        photos = []
    return {'draw_svg': {'ready': bool(find_edge()), 'good_for': 'exact shapes, stripes, letters, logos, laying out photos'},
            'photocraft': {'ready': crafts, 'good_for': 'gradients, blur, grain, colour changes', 'commands': list(COMMANDS) if crafts else []},
            'paint': {'ready': ready, 'good_for': 'painted scenes and materials; weak at letters and stripes', 'model': config.get('model', '') if ready else '',
                      'left_today': A_DAY - _used(config) if ready else 0, 'costs': 'Money of the player, for each picture. Ask before the first one.'},
            'photos': ['photo:' + p for p in photos]}


_S, _N = actions._schema, drafts._NAME
_FILE = {'type': 'string', 'maxLength': 200}
_KEEP = {'type': 'boolean'}
ACTIONS = (
    actions.Action('makers', 'What can make a picture on this PC: SVG drawing, PhotoCraft with its allowed commands, a picture service; and '
                   'the photos the player gave. Reads only.', _S(), makers),
    actions.Action('draw_svg', 'Draw an SVG as one picture of a design, at exactly its size. In <image>, href is photo:<name>, art:<name>, now: '
                   '(the draft so far) or original: (the game\'s). No scripts, web addresses or style sheets. keep_see_through takes the '
                   'see-through part from the original. Written only in the draft.',
                   _S({'design': _N, 'file': _FILE, 'svg': {'type': 'string', 'maxLength': MOST_SVG}, 'keep_see_through': _KEEP},
                      ('design', 'file', 'svg')), draw_svg),
    actions.Action('photocraft', 'Work on one picture of a design in PhotoCraft, when makers says it is there. steps: a list of {command, params}; '
                   'start: now (the draft so far) or blank. Written only in the draft.',
                   _S({'design': _N, 'file': _FILE, 'start': {'type': 'string', 'enum': ['now', 'blank']}, 'keep_see_through': _KEEP,
                       'steps': {'type': 'array', 'maxItems': MOST_STEPS, 'items': {'type': 'object'}}}, ('design', 'file', 'steps')), photocraft),
    actions.Action('paint', 'Have the player\'s own picture service paint something for a design. Costs the player money: ask them first. Sends only '
                   'the prompt. The picture is then art:<name> for draw_svg.',
                   _S({'design': _N, 'name': {'type': 'string', 'maxLength': 60}, 'prompt': {'type': 'string', 'maxLength': 4000}},
                      ('design', 'name', 'prompt')), paint),
)
