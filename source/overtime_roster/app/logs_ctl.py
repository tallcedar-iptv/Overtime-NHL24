"""The Logs window (Tools menu, every page): the files that help to find out why something went wrong, as one zip in Downloads
or a short summary for the clipboard. Nothing is sent anywhere.

Listed, each only when it is there: the log of each build's last game and its settings, system.txt (made here: the app,
the builds, Windows, the graphics card), and the app's own logs. Text goes into the zip with the player's home folder,
user and computer names, e-mail and IP addresses taken out. Crash dumps stay out: they hold the game's memory.
"""
import datetime
import os
import platform
import re
import threading
import zipfile

from .. import APP_NAME, VERSION
from . import gpuinfo, jobs, paths
from .registry import Part

APP_FILES = ('app.log', 'error.log', 'start.log', 'startup.txt')    # in the app's logs folder, in this order
GAME_FILES = (('shad_log.txt', 'last game'), ('shadps4.log', 'starts'))     # in a build's user\\log
MOST = 8 << 20              # bytes of one log in the zip: the first HEAD and the newest rest of a longer one
HEAD = 1 << 20
EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
IPV4 = re.compile(r'(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.])')
MIN_NAME = 3                # a shorter user or computer name would hit ordinary words


def scrub(text):
    """`text` without what names the player: their home folder, user and computer name, e-mail and IP addresses."""
    text = EMAIL.sub('<email>', text)
    home = os.path.expanduser('~')
    if len(home) > 3:
        parts = re.split(r'[\\/]+', home)
        text = re.sub(r'(?:\\\\|[\\/])'.join(map(re.escape, parts)), '<home>', text, flags=re.I)
    for name, mark in ((os.environ.get('USERNAME') or '', '<user>'), (os.path.basename(home), '<user>'),
                       (platform.node(), '<pc>')):
        if len(name) >= MIN_NAME:
            text = re.sub(rf'(?<!\w){re.escape(name)}(?!\w)', mark, text, flags=re.I)
    return IPV4.sub('<ip>', text)


def read_log(path):
    """A log's text; of a very long one its start and its newest part."""
    size = os.path.getsize(path)
    with open(path, 'rb') as f:
        if size <= MOST:
            raw = f.read()
        else:
            raw = f.read(HEAD)
            f.seek(size - (MOST - HEAD))
            raw += b'\n\n[... left out ...]\n\n' + f.read()
    return raw.decode('utf-8', 'replace')


class LogsCtl(Part):
    SLICES = {'logs': 'view'}
    CALLS = {'logs_open': 'open', 'logs_close': 'close', 'logs_zip': 'zip', 'logs_folder': 'folder',
             'logs_summary': 'summary'}

    def __init__(self, ctl):
        super().__init__(ctl)
        self.lock = threading.Lock()
        self.shown = False
        self.state = {'busy': '', 'note': '', 'error': '', 'zip': ''}
        self.downloads = None       # tests: where the zip goes (None: the player's Downloads)
        self.thread = None          # the zip being written (tests wait for it)

    def files(self):
        """[{id, label, group, name (in the zip), path | text, size, when, pick}]"""
        out = []

        def add(ident, label, group, name, path, pick=True):
            try:
                st = os.stat(path)
            except OSError:
                return
            out.append({'id': ident, 'label': label, 'group': group, 'name': name, 'path': path, 'size': st.st_size,
                        'when': f'{datetime.datetime.fromtimestamp(st.st_mtime):%Y-%m-%d %H:%M}', 'pick': pick})
        now = self.ctl.builds.current
        for b in self.ctl.builds.all():
            mine = now is not None and b.id == now.id
            for name, what in GAME_FILES:
                add(f'{b.id}-{name}', f'{b.name}: {what}', 'game', f'{b.id}-{name}',
                    os.path.join(b.user_dir, 'log', name), mine)
            add(f'{b.id}-config', f'{b.name}: settings', 'game', f'{b.id}-config.json', b.config, mine)
        text = self.system_text()
        out.append({'id': 'system', 'label': 'The app, the builds, Windows and the graphics card', 'group': 'system',
                    'name': 'system.txt', 'text': text, 'size': len(text.encode()), 'when': '', 'pick': True})
        for name in APP_FILES:
            add(name, name, 'app', name, os.path.join(paths.app_home(), paths.LOGS, name))
        return out

    def view(self):
        with self.lock:
            out = {'open': self.shown, **self.state, 'files': []}
        if out['open']:
            out['files'] = [{k: f[k] for k in ('id', 'label', 'group', 'size', 'when', 'pick')} for f in self.files()]
        return out

    def system_text(self):
        cards = ', '.join(gpuinfo.adapter_names()) or 'unknown'
        now = self.ctl.builds.current
        lines = [f'{APP_NAME} {VERSION}', f'Windows: {platform.platform()}', f'CPU: {platform.processor() or "unknown"}',
                 f'Graphics: {cards}']
        for b in self.ctl.builds.all():
            lines.append(f'Build: {b.name}{" (the one in use)" if now and b.id == now.id else ""}'
                         f'{"" if b.playable else ", no game folder"}')
        if not self.ctl.builds.all():
            lines.append('Build: none found')
        return '\n'.join(lines) + '\n'

    # --- calls -------------------------------------------------------------------------------------------------------
    def _set(self, **kv):
        with self.lock:
            self.state.update(kv)
        self.ctl.changed('logs')

    def open(self):
        with self.lock:
            self.shown = True
        self._set(note='', error='')

    def close(self):
        with self.lock:
            self.shown = False
        self.ctl.changed('logs')

    def summary(self):
        return {'text': scrub(self.system_text())}

    def folder(self):
        done = self.state['zip']
        self.ctl.host.open_path(os.path.dirname(done) if done else paths.app_dir(paths.LOGS))

    def zip(self, ids):
        """Save the picked files as one zip in Downloads (in the background; it only reads, so other jobs go on)."""
        with self.lock:
            if self.state['busy']:
                return
            self.state.update(busy='zip', note='', error='')
        self.ctl.changed('logs')
        wanted = set(ids or ())

        def work():
            folder = self.downloads or os.path.join(os.path.expanduser('~'), 'Downloads')
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, f'overtime-nhl24-logs-{datetime.datetime.now():%Y%m%d-%H%M%S}.zip')
            with zipfile.ZipFile(path, 'x', zipfile.ZIP_DEFLATED) as z:
                for f in self.files():
                    if f['id'] in wanted:
                        z.writestr(f['name'], scrub(f['text'] if 'text' in f else read_log(f['path'])))
            return path

        def done(path):
            self._set(busy='', zip=path, note=f'Saved {os.path.basename(path)} in your Downloads folder.')
        self.thread = jobs.run(work, done, lambda message: self._set(busy='', error=message), (OSError,))
