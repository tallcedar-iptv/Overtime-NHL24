"""Design it yourself: a design folder made from the Teams or Textures page, and one read again for the Drafts window
(draft_design.py). Both only read the game. docs/DESIGN-FOLDER.md."""
import hashlib
import os
import re

from . import builds, design_folder, paths, suite_image, suite_texcat, suite_texture
from .registry import Part
from .suite_common import SuiteError

SIDE = 220                      # the small pictures of the Drafts window
MSG_OPENED = 'The folder is open. Paint on the pictures and save them, then open Tools, Drafts here.'


def home(make=False):
    folder = paths.app_dir('drafts', 'designs') if make else paths.app_path('drafts', 'designs')
    if os.path.isdir(folder) and (design_folder.is_link(folder) or design_folder.is_link(os.path.dirname(folder))):
        raise SuiteError('The designs folder is a link to another place, so nothing was read or written.', 'design_link')
    return folder


def folder_of(name):
    path = os.path.join(home(), name)
    if not os.path.isdir(path) or design_folder.is_link(path):
        raise SuiteError(design_folder.MSG_NO_FILE, 'design_none')
    return path


def stamp(folder):
    """What the folder's pictures look like from outside; another stamp means it is read again."""
    try:
        with os.scandir(folder) as found:
            return tuple(sorted((e.name, e.stat().st_size, e.stat().st_mtime_ns) for e in found if e.is_file()))
    except OSError:
        return ()


def sha(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


class DesignCtl(Part):
    CALLS = {'design_open_folder': 'open_folder'}

    def __init__(self, ctl):
        super().__init__(ctl)
        self.read = {}                          # the design read last: name, stamp, state, text, rows, changed

    def build_changed(self):
        self.read = {}

    def _version(self):
        build = self.ctl.builds.current
        info = builds.game_info(build.eboot) if build and build.eboot else {}
        return info.get('update') or info.get('version') or ''

    def _open_game(self):
        """(root, index, key) inside a job. SuiteError in plain words."""
        suite = self.ctl.parts['suite']
        root = suite._current_root()
        status = suite._ensure_oodle_job()
        if not status.get('ok'):
            raise SuiteError(status.get('problem') or 'The game\'s own unpacking library was not found.', 'oodle')
        index = suite._index_for_job(root, progress=lambda text, a=None, b=None: self.ctl.say(f'{text}...', 'info', a / b if b and a is not None else -1))
        from . import suite_gen4b
        return root, index, suite_gen4b.index_key(root)

    # --- out -----------------------------------------------------------------------------------------------------------
    def start(self, slots, name):
        """Hand out these textures as pictures in a new folder and open it."""
        c = self.ctl
        name = re.sub(r'[^A-Za-z0-9 _-]+', ' ', name).strip(' _-')[:50] or 'Design'

        def work():
            root, index, key = self._open_game()
            rows = [suite_texture.slot_row(root, index, s, key) for s in dict.fromkeys(slots)]
            rows = [r for r in rows if design_folder.is_colour(r) and suite_texture.can_write(r['slot'], r['fmt'])]
            if not rows:
                raise SuiteError('This picture cannot be changed as a design.', 'design_map')
            top, n = home(make=True), 1
            stem = name
            while os.path.lexists(os.path.join(top, stem)):
                n += 1
                stem = f'{name}-{n}'
            c.say('Saving the pictures...')
            design_folder.save_folder(root, index, rows, os.path.join(top, stem), self._version())
            return os.path.join(top, stem)

        def done(folder):
            c.host.open_path(folder)
            c.parts['drafts'].look()
            c.say(MSG_OPENED, 'good')
        return c.parts['suite']._job('design', 'Making the design folder…', work, done)

    def open_folder(self, ident):
        """Show a design's folder. Answers nothing for another kind of draft."""
        try:
            kind, _, name = str(ident).partition(':')
            if kind != 'design' or name not in os.listdir(home()):
                raise SuiteError('That draft is not there any more.', 'design_none')
            self.ctl.host.open_path(folder_of(name))
        except (SuiteError, OSError) as err:
            return {'error': str(err)}
        return None

    # --- back ----------------------------------------------------------------------------------------------------------
    def load(self, name):
        """Read a design beside the game, for the Drafts window. A second call while it is right does nothing."""
        try:
            now = stamp(folder_of(name))
        except SuiteError as err:
            self.read = {'name': name, 'stamp': (), 'state': 'refused', 'text': str(err)}
            return None
        if self.read.get('name') == name and self.read.get('stamp') == now and self.read['state'] in ('ready', 'refused'):
            return None
        if self.ctl.busy:
            self.read = {'name': name, 'stamp': None, 'state': 'waiting', 'text': ''}
            return None
        self.read = {'name': name, 'stamp': now, 'state': 'waiting', 'text': ''}

        def done(got):
            self.read = {'name': name, 'stamp': now, 'text': '', **got}
            self.ctl.changed('drafts')

        def failed(message):
            done({'state': 'refused', 'text': str(message)})
        return self.ctl.parts['suite']._job('design', 'Reading the design…', lambda: self._look(name), done, failed)

    def _look(self, name):
        folder = folder_of(name)
        design = design_folder._read_design(folder)
        root, index, key = self._open_game()
        rows = {}
        for slot in {i['slot'] for i in design['items']}:
            try:
                rows[slot] = suite_texture.slot_row(root, index, slot, key)
            except SuiteError:
                pass                            # load_folder says it in words
        got = design_folder.load_folder(folder, rows, self._version())
        if got['problems'] or not got['changed']:
            return {'state': 'refused', 'text': ' '.join(got['problems'][:4]) or got['message']}
        out = []
        for slot, layer, path in got['changed']:
            file = os.path.basename(path)
            image = suite_image.read_image(path)
            cloth = slot.endswith('_base_color')            # its fourth channel is a map of the cloth, not see-through
            small, w, h = suite_image.schematic_scale(suite_image.solid(image['rgba']) if cloth else image['rgba'], image['w'], image['h'], SIDE)
            before = suite_texture.preview_png(root, index, slot, layer=layer, solid=cloth)['png']
            out.append({'key': file, 'slot': slot, 'layer': layer, 'path': path, 'sha': sha(path),
                        'words': suite_texcat.classify(slot)['label'] or file, 'size': f"{image['w']} × {image['h']}",
                        'note': ' '.join(n for n in got['notes'] if file in n),
                        'before': before, 'after': suite_image.write_png(w, h, small)})
        return {'state': 'ready', 'rows': out, 'game': (root, index, key)}      # `game`: for the 3D view (draft_design.py)
