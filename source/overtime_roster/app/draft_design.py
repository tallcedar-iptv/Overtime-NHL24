"""Picture drafts on the Drafts window (drafts_ctl.py): a design folder, each changed picture beside the one in the game. Use these puts
the ticked ones on the Suite's mod list, where Apply, Undo and Restore are. The pictures are copied, so painting on in the folder
does not change what was looked through.

A draft with a jersey sheet is also shown on the player in 3D: model() is the game's model of that jersey and sheet() one of
the draft's pictures, both for the app's own preview server. Which sheet of a pair is shown: as ai/views.py chooses."""
import base64
import hashlib
import os
import shutil
import struct

from . import design_ctl, design_folder, paths, suite_common, suite_jersey3d, suite_modlib
from .suite_common import SuiteError

KIND, LABEL = 'design', 'Pictures'
FROM_HERE = 'From a design you looked through in Drafts.'
PIECES = ('jersey', 'font', 'pant', 'sock')
GEAR = ('pant', 'sock')
MSG_NO_VIEW = 'This draft cannot be shown in 3D now.'
_MODEL = {}                         # the name of the draft looked at last -> what suite_jersey3d reads its jersey from
MSG_CHANGED = 'A picture was changed on the disk since you opened this draft. Look through it again.'


def names():
    try:
        top = design_ctl.home()
        return [n for n in os.listdir(top) if os.path.isfile(os.path.join(top, n, design_folder.FILE)) and not design_folder.is_link(os.path.join(top, n))]
    except (OSError, SuiteError):
        return []


def about(name):
    out = {'title': name, 'by': '', 'why': '', 'made': '', 'count': 0, 'problem': ''}
    try:
        design = design_folder._read_design(design_ctl.folder_of(name))
    except SuiteError as err:
        return {**out, 'problem': str(err)}
    made = design.get('made')
    return {**out, 'made': made[:40] if isinstance(made, str) else '', 'count': len(design['items']),
            'jersey': any('/character/skater/league/' in f"/{i['slot']}" and design_folder.leaf(i['slot']).startswith('jersey_') for i in design['items'])}


def open_page(ctl, name):
    return ctl.parts['design'].load(name)


def state(ctl, name):
    part = ctl.parts['design']
    if part.read.get('name') != name or part.read['state'] in ('ready', 'refused') and part.read['stamp'] != design_ctl.stamp(design_ctl.folder_of(name)):
        return False, True, ''
    return part.read['state'] == 'ready', part.read['state'] == 'waiting', part.read['text']


def _pieces(name, gear=False):
    """(the jersey's name in the game, {piece: {is it without logos: item}}) of a draft; with `gear` only what goes with
    another draft's jersey. SuiteError when there is nothing to show."""
    from ..ai import actions, views                  # late: they import this package's modules
    folder = design_ctl.folder_of(name)
    try:
        if gear:
            return '', views._gear(folder)
        jersey, pieces, _others = views._sheets(folder)
        return jersey, pieces
    except actions.ActionError as err:
        raise SuiteError(str(err), 'design_view') from None


def _make(slot):
    """'adidas', 'rbk' or 'nineties' of a kit's picture, by its folder."""
    return slot.split('/')[-2 - 1] if slot.count('/') >= 3 else ''


def view(name):
    """What the 3D view of a draft has, or None without a jersey sheet: {'pieces': [the draft's own], 'gear': [{'name',
    'pieces'}] of other drafts that hold pants or socks of the same make}."""
    try:
        jersey, pieces = _pieces(name)
    except (SuiteError, OSError, KeyError, TypeError, ValueError):
        return None
    make, gear = jersey.split('/')[-3], []
    for other in sorted(names(), key=str.lower):
        if other == name:
            continue
        try:
            theirs = _pieces(other, gear=True)[1]
        except (SuiteError, OSError, KeyError, TypeError, ValueError):
            continue
        worn = [p for p in GEAR if p in theirs and next(iter(theirs[p].values()))['slot'].split('/')[-3] == make]
        if worn:
            gear.append({'name': other, 'pieces': worn})
    return {'pieces': [p for p in PIECES if p in pieces], 'gear': gear}


def keep_model(name, game):
    """Note what model() reads for the draft looked at; `game`: (root, index, index key) of DesignCtl's read."""
    _MODEL.clear()
    try:
        folder, _, leaf = _pieces(name)[0].rpartition('/')
    except (SuiteError, OSError, KeyError, TypeError, ValueError):
        return
    root, index, key = game
    _MODEL[name] = root, index, f'{folder}/jersey_{leaf}_color', key


def model(name, gone=None):
    """The packed model of the draft's jersey (suite_jersey3d.pack). SuiteError, Busy, Cancelled as suite_jersey3d.get."""
    found = _MODEL.get(name)
    if not found:
        raise SuiteError(MSG_NO_VIEW, 'design_view')
    return suite_jersey3d.SERVICE.get_found(found, gone)


def sheet(name, piece):
    """One picture of a draft for the page: width and height (4 bytes each), then RGBA rows from the top. Raw, because a
    browser that reads a PNG loses the colours under its see-through parts, and a sheet's fourth channel is often no
    see-through part. The draft's folder and files are checked as every design is: no links, the size the game has."""
    from ..ai import actions, views
    both = _pieces(name, gear=piece in GEAR)[1].get(piece)
    if not both:
        raise SuiteError(MSG_NO_VIEW, 'design_view')
    try:
        _base, (w, h, rgba, _print) = views._choose(design_ctl.folder_of(name), both)
    except actions.ActionError as err:
        raise SuiteError(str(err), 'design_view') from None
    return struct.pack('<II', w, h) + rgba


def _rev(rows):
    return hashlib.sha256(''.join(r['key'] + r['sha'] for r in rows).encode()).hexdigest()[:16]


def look(ctl, name):
    found = ctl.parts['design'].read
    if found.get('name') != name or found.get('state') != 'ready':
        raise ValueError(MSG_CHANGED)
    url = 'data:image/png;base64,'
    if found.get('game'):
        keep_model(name, found['game'])
    return {'rev': _rev(found['rows']), 'cut': 0, 'other': '', 'groups': {}, 'view': view(name) if found.get('game') else None, 'rows': [
        {'key': r['key'], 'words': r['words'], 'then': r['size'], 'why': r['note'], 'ok': True, 'tick': True, 'group': 'other',
         'before': url + base64.b64encode(r['before']).decode(), 'after': url + base64.b64encode(r['after']).decode()}
        for r in found['rows']]}


def _mod_name(name):
    """The name for the mod list: the design's own, unless a mod of the player's has it already."""
    theirs = {os.path.normcase(os.path.splitext(entry)[0]) for entry, _path, data in suite_modlib._scan_mod_files() if data.get('comment') != FROM_HERE}
    n, free = 1, name
    while os.path.normcase(suite_modlib.sanitize_name(free)) in theirs:
        n += 1
        free = f'{name}-{n}'
    return free


def use(ctl, name, keys, rev):
    """Copy the ticked pictures and list them as a mod. The game is not written."""
    if look(ctl, name)['rev'] != rev:
        raise ValueError(MSG_CHANGED)
    wanted = {k for k in keys if isinstance(k, str)} if isinstance(keys, list) else set()
    rows = [r for r in ctl.parts['design'].read['rows'] if r['key'] in wanted]
    if not rows:
        raise ValueError('Tick at least one picture first.')
    taken = []
    try:
        for r in rows:
            with open(r['path'], 'rb') as f:
                data = f.read()
            if hashlib.sha256(data).hexdigest() != r['sha']:
                raise ValueError(MSG_CHANGED)
            taken.append((r, data))
        folder, slots = paths.app_dir('mods', 'pictures', name), {}
        for r, data in taken:
            path = os.path.join(folder, f"{os.path.splitext(r['key'])[0]}-{r['sha'][:8]}.png")
            suite_common.write_atomic(path, data)
            slots.setdefault(r['slot'], {})[r['layer']] = path
        suite_modlib.save_mod({'format': 1, 'name': _mod_name(name), 'kind': 'textures', 'comment': FROM_HERE, 'legacy': [],
                               'replacements': [{'slot': s, 'source': p[0]} if list(p) == [0] else
                                                {'slot': s, 'source': None, 'layers': {str(k): v for k, v in p.items()}} for s, p in slots.items()]})
    except (OSError, SuiteError) as err:
        raise ValueError(f'The pictures could not be saved: {err}') from None
    suite = ctl.parts['suite']
    mods, problem, _names = suite._load_mods()
    with ctl.lock:
        suite.mods_cache, suite.mods_problem = mods, problem
    ctl.changed('suite_mods', 'suite')
    return len(rows)


def show(ctl):
    ctl.parts['suite'].page('mods')
    ctl.goto('suite')


def remove(name):
    shutil.rmtree(design_ctl.folder_of(name))
