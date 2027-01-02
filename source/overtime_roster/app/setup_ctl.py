"""The Settings tab: where each build and its game are, the picture and performance choices, the Game settings, Controllers and Keyboard
windows, copying a roster to another build, and the Play button's call. The list of rosters and opening one are save_ctl's.
The Settings builder owns this module, with builds.py, configfile.py, emusettings.py, emuinput.py, launch.py, pcinfo.py and
rostercopy.py. docs/SETUP.md.

Looking writes nothing. Nothing applies the Utah update or its colours by itself: only the player's press of Apply Utah
update to all builds (install_utah) copies the bundled Utah textures (assets/utah, no network) into hilals, HajDEO and
Tallcedar-native and applies the Utah colours to the games they play; it may also replace hilals' nhl24.exe with the
pinned rebuilt hilals 1.0.2 (keeping the stock file as a backup). The old setup.utah_restored setting is left unread.
Every build file changes only through the calls that say so, each after a press of the player's. No roster save is ever
written by the Utah update.
"""
import re
import os
import shutil
import threading
import tempfile
import time

import nhl24_core as core

from . import builds, configfile, durable, emuinput, emusettings, franchise_backup, ghrelease as gh, gpuinfo, launch, padbattery, patch_ctl, paths, pcinfo, render, rostercopy, tallmove, utah_bundle
from .registry import Part
from .suite_common import SuiteError

PERF = {'on': bool, 'fps': bool, 'view': ('off', 'compact', 'detailed')}
_AUTO_KEEP, _AUTO_FORGET = object(), object()      # _with_late_frames: leave/clear setup.auto_before.<build>
BACKUP_SUFFIX = '.hilals-1.0.2.stock'     # nhl24.exe.hilals-1.0.2.stock beside hilals' exe
STAGED_SUFFIX = '.ot24-new'
FIX_THEN_APPLY = ' When you have fixed this, press Apply Utah update to all builds.'
UTAH_ASSET_DIR_DEFAULT = utah_bundle.DIR


def colour_sentence(state, counts):
    """What the colour step changed, in plain words, true for every combination of database and lighting."""
    dbs = sum(int(counts.get(name) or 0) for name in ('nhl_game', 'initial_experience'))
    light = int(counts.get('stadiumlighting') or 0)
    if state != 'applied' or not (dbs or light):
        return 'Utah team colours were already applied; nothing was changed.'
    if dbs and light:
        return 'Utah team colours applied (blue #4D88C0) in the game databases and the arena lighting.'
    if dbs:
        return 'Utah team colours applied (blue #4D88C0) in the game databases.'
    return 'Utah arena lighting applied (blue #4D88C0); the database colours were already Utah.'


def bundled_utah_files():
    """The verified Utah texture files shipped inside Overtime (no network download)."""
    try:
        return [item['path'] for item in utah_bundle.entries(verify_hashes=False)]
    except utah_bundle.BundleError:
        return []


def _stat_sig(path):
    """(mtime_ns, size) for caching, or None when the path is not there."""
    try:
        s = os.stat(path)
    except OSError:
        return None
    return (s.st_mtime_ns, s.st_size)


PAD_STATES = emuinput.LEVELS


def pad_colours(prefs):
    kept = prefs.get('pad_colours')
    return {k: v for k, v in kept.items() if k in PAD_STATES and isinstance(v, str)
            and re.fullmatch('#[0-9a-fA-F]{6}', v)} if isinstance(kept, dict) else {}


def pad_levels(prefs):
    """The three colours of now: the player's, else the app's own."""
    return {**padbattery.COLOURS, **pad_colours(prefs)}


class SetupCtl(Part):
    SLICES = {'setup': 'view'}
    CALLS = {'setup_refresh': 'refresh', 'setup_look': 'look', 'setup_build': 'pick', 'setup_find': 'find',
             'setup_find_set': 'find_set', 'setup_auto': 'auto', 'setup_set': 'set_one', 'setup_settings': 'settings',
             'setup_settings_save': 'settings_save', 'setup_input': 'input', 'setup_input_save': 'input_save',
             'setup_pads': 'pads', 'setup_pad_colour': 'pad_colour',
             'setup_perf': 'set_perf', 'setup_vram_gc': 'set_vram_gc', 'setup_hide_play': 'set_hide_play',
             'setup_render': 'set_render', 'setup_weaker': 'weaker', 'setup_weaker_undo': 'weaker_undo',
             'setup_vram': 'setup_vram', 'setup_move': 'move_tall',
             'setup_download': 'download', 'setup_utah': 'install_utah', 'setup_utah_restore': 'restore_utah',
             'setup_utah_check': 'check_utah',
             'setup_copy_targets': 'copy_targets', 'setup_copy': 'copy', 'setup_play': 'play',
             'setup_franchise_put': 'put_franchise'}
    TAB = 'setup'

    def __init__(self, ctl):
        super().__init__(ctl)
        self.game = launch.Game(ctl)
        self._gpu = None
        self._vram_gb = None
        self._looked = None
        self._light = threading.Lock()  # one write of the controller light's colours at a time: each takes the newest
        self._digests = {}             # nhl24.exe path -> ((mtime_ns, size), sha256)
        self._versions = {}            # eboot path -> (signature, effective APP_VER)

    def _auto_targets(self):
        """The Tallcedar-native build: the one whose game folder the Utah colour record follows. Nothing updates it
        without the player pressing Apply Utah update to all builds."""
        return [b for b in self.ctl.builds.all() if b.id == builds.VRAM]

    def _button_targets(self):
        """The builds Apply Utah update to all builds works on: every hilals, HajDEO and Tallcedar-native build found."""
        return [b for b in self.ctl.builds.all() if b.id in builds.IDS]

    def _auto_root(self):
        """The game folder the Tallcedar-native build plays (used only for the colour record)."""
        auto = self._auto_targets()
        return self._utah_game_root(auto[0]) if auto else ''

    def _set_setup(self, **changes):
        """Change keys of prefs['setup'] (None removes a key) without replacing a newer copy."""
        def merge(old):
            new = dict(old or {})
            for key, value in changes.items():
                if value is None:
                    new.pop(key, None)
                else:
                    new[key] = value
            return new
        self.ctl.remember_update('setup', merge)

    def _clear_utah_caches(self):
        self._digests.clear()
        self._versions.clear()

    def ready(self):
        """Startup hook: nothing is applied to any build by itself; the player presses Apply Utah update."""
        return None

    def shown(self):
        self.look()

    # --- the slice -----------------------------------------------------------------------------------------------------
    def gpu(self):
        if self._gpu is None:
            self._gpu = gpuinfo.info()
        return self._gpu

    def vram_gb(self):
        if self._vram_gb is None:
            self._vram_gb = gpuinfo.game_vram()
        return self._vram_gb

    def view(self):
        c = self.ctl
        now, mem = c.builds.current, pcinfo.memory()
        ram, low = launch.memory_note(mem)
        running = self.game.running()
        out = {'builds': [{'value': b.id, 'label': b.label if b.id == builds.VRAM else b.name, 'title': builds.ABOUT[b.id]}
                          for b in c.builds.all()],
               'current': now.id if now else None, 'busy': bool(c.busy), 'running': running, 'ram': ram,
               'ram_low': low and not running, 'gpu': self.gpu()['name'], 'perf': launch.perf_settings(c.prefs),
               'hide_play': {'on': launch.hide_while_playing(c.prefs), 'shown': bool(getattr(c, 'windowed', False))},
               'pad_colours': pad_colours(c.prefs), 'pad_defaults': padbattery.COLOURS, 'pad_low': padbattery.LOW,
               'perf_env': [f'{k}={v}' for k, v in launch.perf.launch_env({'fps': True}).items()],
               'move': self._move_view(), 'build': None, 'card': None, 'render': render.view(now, c.prefs, self.vram_gb()) if render.available(now) else None, 'problems': [], 'vram': None, 'franchise': {'rows': []},
               'get': [{'id': ident, 'name': builds.LABELS[ident], 'about': builds.ABOUT[ident],
                        'have': c.builds.get(ident) is not None} for ident in ('hilals', 'hajdeo')]}
        if now is None:
            return out
        out['franchise'] = {'rows': franchise_backup.list_copies(now)}
        game = builds.game_info(now.eboot)
        picked = (c.prefs.get('builds') or {}).get(now.id)
        home = builds.app_folder()
        default = os.path.join(home, 'game') if home else ''
        shared = bool(game['folder']) and bool(default) and os.path.normcase(os.path.abspath(game['folder'])) == os.path.normcase(default)
        out['build'] = {**now.as_dict(), 'game': game, 'folders': [
            {'key': 'root', 'label': 'Build', 'path': now.root, 'custom': bool(picked)},
            {'key': 'game', 'label': 'Game', 'path': game['folder'], 'custom': bool(game['folder']) and not shared},
            {'key': '', 'label': 'Settings and controls', 'path': now.user_dir if os.path.isdir(now.user_dir) else ''},
            {'key': '', 'label': 'Rosters', 'path': now.save_dir if os.path.isdir(now.save_dir) else ''},
            {'key': '', 'label': "Overtime's backups", 'path': paths.app_dir(paths.BACKUPS)}]}
        targets = self._button_targets()
        setup_prefs = c.prefs.get('setup') or {}
        utah = setup_prefs.get('utah') or {}
        colours = setup_prefs.get('utah_colours') or {}
        hilals = c.builds.get('hilals')
        in_builds, out_builds = [], []
        if targets:
            try:
                for b in targets:
                    folder = os.path.join(b.user_dir, 'texture_override')
                    ok = os.path.isdir(b.user_dir) and utah_bundle.quick_status(folder)['complete']
                    (in_builds if ok else out_builds).append(b.name)
            except utah_bundle.BundleError:
                in_builds, out_builds = [], [b.name for b in targets]
        out['utah'] = {'have': bool(targets), 'builds': [b.name for b in targets],
                       'in_builds': in_builds, 'out_builds': out_builds,
                       'installed': bool(utah), 'tag': utah.get('tag', ''), 'when': utah.get('when', ''),
                       'textures': utah.get('textures', 0), 'where': list(utah.get('builds') or []),
                       'colours': {'applied': bool(colours.get('applied')), 'root': colours.get('root', ''),
                                   'when': colours.get('when', ''), 'backup': colours.get('backup_dir', ''),
                                   'problem': (colours['last_problem'] + FIX_THEN_APPLY)
                                   if colours.get('state') == 'problem' and colours.get('last_problem')
                                   and self._same_root(colours.get('problem_root')) else ''},
                       'exe': None if hilals is None else self._exe_view(hilals)}
        out['problems'] = launch.problems(now)
        out['card'] = emusettings.card(now, pcinfo.screen(), self.gpu(), self.vram_gb())
        if now.id == builds.VRAM:
            twin = c.builds.get('hajdeo') or c.builds.get('hilals')
            games = {}
            for b in sorted(c.builds.all(), key=lambda b: b.id != 'hajdeo'):
                if b.id != now.id and b.eboot:
                    games.setdefault(os.path.dirname(b.eboot), f'The game of {b.name}')
            out['vram'] = {'gc': launch.vram_gc(c.prefs), 'ready': now.playable,
                'games': [{'path': p, 'label': l} for p, l in games.items()],
                'twin': twin.name if twin else '',
                'rosters': len(self._rosters(twin)) if twin else 0}
        return out

    @staticmethod
    def _rosters(build):
        try:
            return [n for n in os.listdir(build.save_dir) if rostercopy.slots.NAME.fullmatch(n)]
        except OSError:
            return []

    def look(self):
        """What may have changed outside the app: the game started or closed, a settings file, free memory. The page asks every
        few seconds while it is in front; a slice is sent only when something is different."""
        c = self.ctl
        now, mem = c.builds.current, pcinfo.memory()
        files = []
        for path in ([now.config, emuinput.input_file(now.user_dir), now.user_dir, now.exe, now.eboot] if now else ()):
            try:
                s = os.stat(path)
                files.append((s.st_mtime_ns, s.st_size) if os.path.isfile(path) else True)
            except OSError:
                files.append(None)
        running = self.game.running(fresh=True)
        seen = (running, files, round(mem['free'] / pcinfo.GB * 5) if mem else None)
        was, self._looked = self._looked, seen
        if was is None or was[0] != seen[0]:
            c.changed('app', 'setup', 'rosters')
        elif was != seen:
            c.changed('setup', *(('app',) if was[1] != seen[1] else ()))

    def _forget_colour_problem(self):
        """Check (and a changed build) clears a stored colour problem so the card is not stale."""
        state = (self.ctl.prefs.get('setup') or {}).get('utah_colours') or {}
        if state.get('state') != 'problem':
            return

        def merge(old):
            new = dict(old or {})
            col = dict(new.get('utah_colours') or {})
            for key in ('state', 'problem_root', 'last_problem'):
                col.pop(key, None)
            if col:
                new['utah_colours'] = col
            else:
                new.pop('utah_colours', None)
            return new
        self.ctl.remember_update('setup', merge)

    def build_changed(self):
        self._clear_utah_caches()

    # --- the build and its folders -------------------------------------------------------------------------------------
    def refresh(self):
        """Look for the builds again. The open roster stays as it is, also when its build is gone."""
        self._forget_colour_problem()
        self._clear_utah_caches()
        self.ctl.builds.refresh()
        self.ctl.builds_changed()
        build = self.ctl.builds.current
        stop = next((p for p in launch.problems(build) if p['stop']), None) if build else None
        self.ctl.say('No NHL 24 build was found on this PC.' if build is None else stop['text'] if stop
                     else f'{build.name} is ready to play.', 'good' if build and not stop else 'caution')

    def pick(self, ident):
        try:
            return self.ctl.pick_build(ident)
        except (ValueError, RuntimeError) as err:
            return self._refuse(err)

    def _refuse(self, err, tone='caution'):
        self.ctl.say(str(err), tone)
        return {'error': str(err)}

    def _now(self):
        build = self.ctl.builds.current
        if build is None:
            raise configfile.SettingsError('No NHL 24 build was found on this PC.')
        return build

    def find(self):
        """Windows' folder picker for the game or a build. {type: true} in browser mode: the page asks for the path."""
        build = self.ctl.builds.current
        path = self.ctl.host.pick(True, os.path.dirname(build.eboot) if build and build.eboot else build.root if build else '')
        if path is None:
            return {'type': True}
        return self.find_set(path) if path else {'cancelled': True}

    def find_set(self, path):
        """The folder the player picked: a build (it has nhl24.exe), or the game's (it has eboot.bin) for the build in use."""
        c = self.ctl
        path = os.path.normpath(str(path or '').strip().strip('"'))
        if os.path.isfile(path):
            path = os.path.dirname(path)
        try:
            if builds.workshop(path):
                c.builds.set_root('hajdeo', path)       # refuses it in words
            kind = builds.kind_of(path)
            if kind:
                known = c.builds.get(builds.VRAM)
                if known and os.path.normcase(known.root) == os.path.normcase(os.path.abspath(path)):
                    kind = builds.VRAM
                c.builds.set_root(kind, path)
                now = c.builds.current
                if now is not None and now.id == kind and c.session is not None and c.session.folder and not (
                        os.path.normcase(c.session.folder).startswith(os.path.normcase(now.save_dir))):
                    c.shell.ask_unsaved('use the other folder', go=c.parts['save'].close)
                c.builds_changed()
                c.say(f'{c.builds.get(kind).name} is in {path}.', 'good')
                return None
            return self._use_game_all(path)
        except ValueError as err:
            return self._refuse(err)

    @staticmethod
    def _game_folder(folder):
        """The folder with eboot.bin from a picked path (the folder itself or its `game` child); SettingsError otherwise."""
        folder = os.path.normpath(str(folder or '').strip().strip('"'))
        for path in (folder, os.path.join(folder, 'game')):
            if path and os.path.isfile(os.path.join(path, 'eboot.bin')):
                folder = os.path.abspath(path)
                break
        else:
            raise configfile.SettingsError('There is no eboot.bin (the game) and no nhl24.exe (a build) in that folder.')
        if not folder.isascii():
            raise configfile.SettingsError('The builds cannot read a game folder with accents or other special letters in its '
                                           'path. Rename the folder or move the game.')
        return folder

    def _point(self, build, folder):
        """A build's user\\game_path.txt to the game in `folder`; none when that is the build's own `game` folder."""
        own = os.path.normcase(folder) == os.path.normcase(os.path.join(build.root, 'game'))
        self._write_game(build, None if own else (os.path.join(folder, 'eboot.bin') + '\r\n').encode('ascii'))

    def shared_game(self):
        """The one game folder every build plays: the one picked, else the game of a build, else `game` in the app's own
        folder. '' when there is none."""
        c = self.ctl
        places = [(c.prefs.get('setup') or {}).get('game'),
                  *(os.path.dirname(b.eboot) for b in c.builds.all() if b.eboot),
                  os.path.join(builds.app_folder(), 'game') if builds.app_folder() else '']
        return next((p for p in places if p and os.path.isfile(os.path.join(p, 'eboot.bin'))), '')

    def _use_game(self, build, folder):
        """Point one build at a game folder: user\\game_path.txt, as its launcher writes it (none for its own `game` folder)."""
        folder = self._game_folder(folder)
        self._point(build, folder)
        self.ctl.builds.refresh()
        self.ctl.builds_changed()
        self.ctl.say(f'{build.name} plays the game in {folder}.', 'good')
        return None

    def _use_game_all(self, folder):
        """One game for every build: each build's own user\\game_path.txt points at it, and it is remembered for a build
        downloaded later."""
        c = self.ctl
        folder = self._game_folder(folder)
        for build in c.builds.all():
            self._point(build, folder)
        c.remember(setup={**(c.prefs.get('setup') or {}), 'game': folder})
        c.builds.refresh()
        c.builds_changed()
        c.say(f'All builds play the game in {folder}.', 'good')
        return None

    @staticmethod
    def _write_game(build, data):
        path = os.path.join(build.user_dir, 'game_path.txt')
        configfile.write(build, path, data, configfile.load(path)[1])

    def auto(self, key):
        """Find the build (root) or its game again by itself."""
        c = self.ctl
        if key == 'game':
            home = builds.app_folder()
            shared = os.path.join(home, 'game') if home else ''
            if shared and os.path.isfile(os.path.join(shared, 'eboot.bin')):
                return self._use_game_all(shared)
            try:
                for build in c.builds.all():
                    self._write_game(build, None)
                c.remember(setup={k: v for k, v in (c.prefs.get('setup') or {}).items() if k != 'game'})
                c.builds.refresh()
                c.builds_changed()
            except ValueError as err:
                return self._refuse(err)
            return None
        try:
            build = self._now()
            if key == 'root':
                c.remember(builds={k: v for k, v in (c.prefs.get('builds') or {}).items() if k != build.id})
            c.builds.refresh()
            c.builds_changed()
        except ValueError as err:
            return self._refuse(err)

    # --- the settings --------------------------------------------------------------------------------------------------
    def _saved(self, build, what):
        self.ctl.host.log(f'{build.name}: {what}')
        self._looked = None
        self.ctl.changed('setup', 'app')

    def _frame_gen_saved(self, ident):
        """The present mode frame generation switched off for this build, or ''."""
        modes = ((self.ctl.prefs.get('setup') or {}).get('frame_gen_vsync') or {})
        return modes.get(ident, '') if isinstance(modes, dict) else ''

    def _frame_gen_remember(self, ident, mode):
        """Remember the present mode frame generation switched off, or forget it when `mode` is None."""
        self._remember_for('frame_gen_vsync', ident, mode)

    def _remember_for(self, key, ident, value):
        """Keep `value` under prefs['setup'][key][ident]; None forgets it."""
        def merge(old):
            new = dict(old or {})
            kept = dict(new.get(key) or {})
            if value is None:
                kept.pop(ident, None)
            else:
                kept[ident] = value
            if kept:
                new[key] = kept
            else:
                new.pop(key, None)
            return new
        self.ctl.remember_update('setup', merge)

    # --- cutscenes and menus ---
    def _auto_before(self, build):
        """What GPU.flip_rate_auto was before Automatic was picked for this build: {'had': bool, 'value': ...}, or None."""
        kept = (self.ctl.prefs.get('setup') or {}).get('auto_before') or {}
        return kept.get(build.id) if isinstance(kept, dict) else None

    def _with_late_frames(self, build, changes):
        """Cutscenes and menus at the game's own rate needs a second key, or a frame that is a little late waits for the
        next second tick: GPU.flip_when_ready goes on with it, and back to what it was with full speed or Automatic (the
        Tallcedar-native build from 1.1.8). Automatic writes GPU.flip_rate_auto true through GPU.ignore_flip_rate's own
        write, and keeps GPU.flip_when_ready at the player's own choice; leaving Automatic puts the key's earlier value,
        or its absence, back. Returns (changes, whether there is something to keep, what to keep, what to remember of
        GPU.flip_rate_auto)."""
        value = (changes or {}).get('GPU.ignore_flip_rate')
        if not isinstance(value, bool) and value != 'auto':
            return changes, False, None, _AUTO_KEEP
        cfg = emusettings.read(build)
        has_auto = 'auto_rate' in emusettings.needs(build)
        if value == 'auto' and not has_auto:
            return changes, False, None, _AUTO_KEEP
        gpu = cfg.get('GPU', {})
        auto_on = has_auto and emusettings.get(cfg, 'GPU', 'flip_rate_auto', False) is True
        full = bool(emusettings.get(cfg, 'GPU', 'ignore_flip_rate', True))
        kept = (self.ctl.prefs.get('setup') or {}).get('flip_before') or {}
        if value == 'auto':
            remember = {'had': 'flip_rate_auto' in gpu, 'value': gpu.get('flip_rate_auto')}
            if auto_on:
                return changes, False, None, _AUTO_KEEP
            if full:
                return changes, False, None, remember
            return {**changes, 'GPU.flip_when_ready': kept.get(build.id) is True}, True, None, remember
        earlier = self._auto_before(build)
        restore = (earlier.get('value') if earlier.get('had') else None) if isinstance(earlier, dict) else False
        if not value:
            before = bool(emusettings.get(cfg, 'GPU', 'flip_when_ready', False))
            out = {**changes, 'GPU.flip_when_ready': True}
            if auto_on:
                out['GPU.flip_rate_auto'] = restore
            return out, auto_on or full, before, _AUTO_FORGET if auto_on else _AUTO_KEEP
        if auto_on:
            return {**changes, 'GPU.flip_rate_auto': restore}, True, None, _AUTO_FORGET
        if full:
            return changes, False, None, _AUTO_KEEP
        return {**changes, 'GPU.flip_when_ready': kept.get(build.id) is True}, True, None, _AUTO_KEEP

    def set_one(self, ident, value, rev):
        """One choice of the Picture or Performance group, written at once. `rev`: the card's."""
        saved = ''
        try:
            build = self._now()
            changes = {ident: value}
            if ident == 'frame_gen':            # it can only be switched off: V-Sync goes back to what it was
                saved = self._frame_gen_saved(build.id)
                if value is False and saved:
                    changes['GPU.present_mode'] = saved
            elif ident == 'vsync' and value and emusettings.get_frame_gen(emusettings.read(build)):
                raise configfile.SettingsError('Frame generation keeps V-Sync off. Turn frame generation off first.')
            changes, keep, late, auto = self._with_late_frames(build, changes)
            emusettings.save(build, changes, rev)
        except ValueError as err:
            self.ctl.changed('setup')
            return self._refuse(err)
        if keep:
            self._remember_for('flip_before', build.id, late)
        if auto is not _AUTO_KEEP:
            self._remember_for('auto_before', build.id, None if auto is _AUTO_FORGET else auto)
        if saved:
            self._frame_gen_remember(build.id, None)
        self._saved(build, f'{ident} = {value}')
        self.ctl.say('Saved. NHL 24 uses it from its next start.', 'good')

    def settings(self):
        try:
            return emusettings.view(self._now(), pcinfo.screen())
        except ValueError as err:
            return {'error': str(err)}

    def settings_save(self, changes, rev):
        """The Game settings window's Save and Apply. Answers the window as it is now; {error, changed} when the file was
        changed outside the app."""
        try:
            build = self._now()
            written, keep, late, auto = self._with_late_frames(build, changes)
            emusettings.save(build, written, rev)
        except ValueError as err:
            self.ctl.changed('setup')
            return {'error': str(err), 'changed': isinstance(err, configfile.ChangedError)}
        if keep:
            self._remember_for('flip_before', build.id, late)
        if auto is not _AUTO_KEEP:
            self._remember_for('auto_before', build.id, None if auto is _AUTO_FORGET else auto)
        if changes and 'GPU.present_mode' in changes:
            cfg = emusettings.read(build)
            mode = emusettings.get(cfg, 'GPU', 'present_mode', 'Mailbox')
            if emusettings.get_frame_gen(cfg) and mode in ('Mailbox', 'Fifo', 'Immediate'):
                self._frame_gen_remember(build.id, mode)
        self._saved(build, ', '.join(f'{k} = {v}' for k, v in (changes or {}).items()))
        return self.settings()

    def pads(self, switch=False):
        """The connected controllers and their batteries. A controller that cannot be read is no reason for a message."""
        try:
            return padbattery.look(switch is True)
        except OSError:
            return []

    def pad_colour(self, state, colour):
        """The colour of the battery line in one state ('battery', 'low', 'charging'); '' for the app's own. The light on the
        controller takes it too where it follows the battery."""
        if state not in PAD_STATES or not isinstance(colour, str) or not re.fullmatch('(#[0-9a-fA-F]{6})?', colour):
            return {'error': 'There is no such colour.'}
        self.ctl.remember_update('pad_colours', lambda now: {**pad_colours({'pad_colours': now}), state: colour})
        self._recolour()
        self.ctl.changed('setup')

    def _recolour(self):
        """The battery line's colours into the light of the build in use, when that follows the battery. While the game runs
        nothing is written: Play does it again before the next start."""
        try:
            with self._light:
                build = self._now()
                written = emuinput.recolour(build, pad_levels(self.ctl.prefs))
            if written:
                self._saved(build, "the controller light has the battery line's colours")
        except (OSError, ValueError) as err:
            self.ctl.host.log(f'The controller light keeps its colours for now: {err}')

    def input(self, kind):
        try:
            return emuinput.view(self._now(), kind, pad_levels(self.ctl.prefs))
        except ValueError as err:
            return {'error': str(err)}

    def input_save(self, kind, model, rev):
        try:
            build = self._now()
            emuinput.save(build, kind, model, rev)
        except ValueError as err:
            return {'error': str(err), 'changed': isinstance(err, configfile.ChangedError)}
        levels = model['color'].get('levels') if kind == 'pad' else None
        if levels and levels != pad_levels(self.ctl.prefs):         # picked in this window: the battery line has them too
            self.ctl.remember_update('pad_colours', lambda now: {k: v for k, v in levels.items() if v != padbattery.COLOURS[k]})
        self._saved(build, 'controller bindings saved' if kind == 'pad' else 'keyboard bindings saved')
        return self.input(kind)

    def set_perf(self, key, value):
        """The F9 overlay: on, the view the game starts with, FPS (the emulator's diagnostics variables)."""
        want = PERF.get(key)
        if want is None or (not isinstance(value, bool) if want is bool else value not in want):
            return {'error': 'There is no such setting.'}
        self.ctl.remember(perf={**(self.ctl.prefs.get('perf') or {}), key: value})
        self.ctl.changed('setup')

    def set_vram_gc(self, on):
        self.ctl.remember(setup={**(self.ctl.prefs.get('setup') or {}), 'vram_gc': bool(on)})
        self.ctl.changed('setup')

    def set_render(self, value):
        """The size the game draws at: Overtime's own setting, handed to the emulator at the next start."""
        if value != render.AUTO and value not in dict(render.SIZES) or not render.available(self.ctl.builds.current):
            return self._refuse('This build does not have this setting.')
        self._set_setup(render_res=value)
        self._saved(self.ctl.builds.current, f'render resolution = {value}')
        self.ctl.say('Saved. NHL 24 uses it from its next start.', 'good')
        return None

    # --- Settings for a weaker PC ---
    def _keep_weaker(self, ident, value):
        kept = dict(render.weaker_all(self.ctl.prefs))
        if value is None:
            kept.pop(ident, None)
        else:
            kept[ident] = value
        self._set_setup(weaker=kept or None)

    def _weaker_ready(self):
        build = self._now()
        if not render.available(build):
            raise configfile.SettingsError(f'{build.name} does not have this setting.')
        if configfile.blocked():
            raise configfile.SettingsError('NHL 24 is running. Close it first.')
        return build

    def weaker(self):
        """Show what "Settings for a weaker PC" changes; the change itself comes after the player's yes."""
        c = self.ctl
        try:
            build = self._weaker_ready()
            if build.id in render.weaker_all(c.prefs):
                raise configfile.SettingsError('The settings for a weaker PC are on already.')
            lines, _changes, _before = render.weaker_plan(build)
        except ValueError as err:
            return self._refuse(err)
        if not lines:
            c.say('This PC has the settings for a weaker PC already.', 'good')
            return None
        c.shell.ask('Settings for a weaker PC', [*lines, 'One press takes it all back.'],
                    [('Change them', 'go', 'primary'), ('Cancel', 'cancel', 'plain')], {'go': self._weaker_go})
        return None

    def _weaker_go(self):
        c = self.ctl
        try:
            build = self._weaker_ready()
            if build.id in render.weaker_all(c.prefs):
                return None
            rev = render.rev(build)
            _lines, changes, before = render.weaker_plan(build)
            emusettings.save(build, changes, rev)
        except ValueError as err:
            c.changed('setup')
            return self._refuse(err)
        if before:
            self._keep_weaker(build.id, before)
        if {'GPU.ignore_flip_rate', 'GPU.flip_when_ready', 'GPU.flip_rate_auto'} & set(before):     # the row puts them back too
            self._remember_for('flip_before', build.id, before.get('GPU.flip_when_ready', True) is True)     # absent: on already
        self._saved(build, 'settings for a weaker PC')
        c.say('Saved. NHL 24 uses it from its next start.', 'good')
        return None

    def weaker_undo(self):
        """Everything the button changed, as it was. A setting the player changed since stays theirs."""
        c = self.ctl
        try:
            build = self._weaker_ready()
            kept = render.weaker_all(c.prefs).get(build.id)
            if kept is None:
                return None
            render.weaker_put_back(build, kept)
        except ValueError as err:
            c.changed('setup')
            return self._refuse(err)
        # 0.1.43's button also set 720p and kept the size from before it
        if 'render_res' in kept and (c.prefs.get('setup') or {}).get('render_res') == render.LOW:
            self._set_setup(render_res=None if kept['render_res'] == render.LOW else kept['render_res'])
        self._keep_weaker(build.id, None)
        if {'GPU.ignore_flip_rate', 'GPU.flip_when_ready', 'GPU.flip_rate_auto'} & set(kept):
            self._remember_for('flip_before', build.id, None)
        self._saved(build, 'settings for a weaker PC taken back')
        c.say('Your settings are as they were before.', 'good')
        return None

    def set_hide_play(self, on):
        """Hide Overtime's window while the game runs: on for everybody unless the player turned it off."""
        self.ctl.remember(setup={**(self.ctl.prefs.get('setup') or {}), 'hide_play': bool(on)})
        self.ctl.changed('setup')

    # --- the Tallcedar-native build (hajdeo-vram) --------------------------------------------------------------------------
    def setup_vram(self, folder, settings=False, rosters=False):
        """Make it ready: point it at a game that is there, and copy what the player ticked from HajDEO's build (or hilals').
        Everything goes into its own user folder; nothing is moved and the other build is only read."""
        c = self.ctl
        build, twin = c.builds.get(builds.VRAM), c.builds.get('hajdeo') or c.builds.get('hilals')
        try:
            if build is None:
                raise configfile.SettingsError('The Tallcedar-native build is not on this PC.')
            self._use_game_all(folder)
            if settings and twin:
                for source, dest in ((twin.config, build.config),
                                     *((os.path.join(twin.user_dir, 'input_config', n), os.path.join(build.user_dir, 'input_config', n))
                                       for n in ('default.ini', 'global.ini'))):
                    data = configfile.load(source)[0]
                    if data is not None:
                        configfile.write(build, dest, data, configfile.load(dest)[1])
        except ValueError as err:
            return self._refuse(err)
        c.builds_changed()
        if rosters and twin:
            def done(result):
                copied, left = result
                c.changed_all()
                c.say(f'{build.label} is ready. Rosters copied: {len(copied)}.'
                      + (f" Left out, because the slot is taken or cannot be read: {', '.join(left)}." if left else ''), 'good')
            c.job('Copying your rosters...', lambda: rostercopy.copy_all(twin, build), done, expected=(rostercopy.CopyError,))
        else:
            c.say(f'{build.label} is ready.', 'good')
        return None

    def _move_view(self):
        """None, or the offer to bring saves and settings from the old Tallcedar-native folder (`emulator\\dist`)."""
        pair = builds.to_move()
        if pair is None:
            return None
        now = self.ctl.builds.get(builds.VRAM)
        return {'from': pair[0], 'to': pair[1],
                'using_old': bool(now) and os.path.normcase(now.root) == os.path.normcase(pair[0])}

    def move_tall(self):
        """Copy saves and settings from `emulator\\dist` into `emulator\\Tallcedar-native`. The old folder is only read and
        stays; what the new one already had goes to the backups folder."""
        c = self.ctl
        pair = builds.to_move()
        if pair is None:
            return self._refuse('There is nothing to copy over.')
        if configfile.blocked():
            return self._refuse('NHL 24 is running. Close it first, then copy.')
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        old, new = pair

        def done(backup):
            picks = dict(c.prefs.get('builds') or {})
            if os.path.normcase((picks.get(builds.VRAM) or {}).get('root', '')) == os.path.normcase(old):
                del picks[builds.VRAM]
                c.remember(builds=picks)
            current = c.builds.current
            reopen = current is not None and current.id == builds.VRAM
            if reopen:
                c.parts['save'].close()
            c.builds.refresh()
            c.builds_changed()
            if reopen:
                c.parts['save'].reopen()
            c.host.log(f'Copied saves and settings from {old} to {new}. The old folder is as it was.'
                       + (f' What the new one had before is in {backup}.' if backup else ''))
            c.say('Your saves and settings are in Tallcedar-native now. The old folder was not changed.', 'good')

        def go():
            c.job('Copying your saves and settings...', lambda: tallmove.copy_across(old, new), done,
                  expected=(tallmove.MoveError,))

        def ask():
            if not builds.has_saves(os.path.join(new, 'user')):
                return go()
            c.shell.ask('Both folders have saves', [
                f'The saves and settings in {old} will take the place of those with the same name in {new}.',
                'What is in the new folder now goes to the backups folder first.'],
                [('Copy', 'copy', 'primary'), ('Cancel', 'cancel', 'plain')], {'copy': go}, tone='caution')
            return None
        return c.shell.ask_unsaved('copy your saves', go=ask)

    # --- a roster to another build ---------------------------------------------------------------------------------------
    def copy_targets(self, slot):
        c = self.ctl
        source = c.builds.current
        if source is None:
            return {'error': 'No NHL 24 build was found on this PC.'}
        with c.lock:
            unsaved = c.session is not None and c.session.slot == slot and c.parts['save'].unsaved()
        return {'targets': rostercopy.targets(c.builds.all(), source, slot), 'unsaved': unsaved or 0,
                'blocked': configfile.blocked()}

    def copy(self, slot, ident, to):
        """Copy a roster of the build in use to slot `to` of another build. One that is there is asked about first."""
        c = self.ctl
        source, target = c.builds.current, c.builds.get(ident)
        if source is None or target is None:
            return self._refuse('That build is not on this PC.')
        if configfile.blocked():
            return self._refuse('NHL 24 is running. Close it first, then copy.')
        rows = next((t['slots'] for t in rostercopy.targets([target], source, slot)), [])
        there = next((r for r in rows if r['id'] == to), None)
        if there is None:
            return self._refuse('That slot is not there any more. Try again.')

        def go():
            def done(result):
                c.host.log(f"Copied {slot} of {source.name} to {result['slot']} of {target.name}."
                           + (f" The one before it is in the backups folder: {result['backup']}." if result['backup'] else ''))
                c.say(f"Copied to {target.name} as {result['label']}.", 'good')
                c.changed('rosters', 'setup')
            c.job(f'Copying to {target.name}...', lambda: rostercopy.copy(source, slot, target, to, overwrite=there['taken']), done,
                  expected=(rostercopy.CopyError,))
        if not there['taken']:
            return go()
        name = there['name'] if there['name'] and there['name'] != 'Custom Roster' else there['label']
        c.shell.ask('Write over that roster?', [f"{name} ({there['label']}) of {target.name} will be replaced.",
                                                'It goes to the backups folder first.'],
                    [('Write over it', 'copy', 'danger'), ('Go back', 'back', 'plain')], {'copy': go}, tone='caution')
        return None

    # --- Franchise copies -------------------------------------------------------------------------------------------------
    def put_franchise(self, ident):
        """Put a Franchise copy of the build in use back. The Franchise there now is copied first."""
        c = self.ctl
        build = c.builds.current
        if build is None:
            return self._refuse('No NHL 24 build was found on this PC.')
        try:
            if core.game_running():
                return self._refuse('NHL 24 is running. Close it first, then put a Franchise copy back.')
        except OSError:
            return self._refuse('Windows did not say whether NHL 24 is running, so nothing was put back.')
        row = next((x for x in franchise_backup.list_copies(build) if x['id'] == ident), None)
        if row is None:
            return self._refuse('That Franchise copy is not there any more. Try again.')

        def work():
            return franchise_backup.put_back(build, ident)

        def done(result):
            c.host.log(f"Put back {result['slot']} from the Franchise copy made {row['when']}"
                       + (f"; the one before it is {result['backup']}." if result.get('backup') else '.'))
            c.say(f"Put back {result['slot']} from {row['when']}.", 'good')
            c.changed('setup')
        c.job('Putting the Franchise copy back...', work, done, expected=(franchise_backup.CopyError,))
        return None

    # --- a build from GitHub (the app is a launcher: the builds can be fetched into its own folder) -----------------------
    @staticmethod
    def _new_build_folder(ident, version):
        """A new folder in this app's `emulator` folder for a downloaded build; ReleaseError when the names are taken."""
        home = builds.app_folder()
        if not home or not os.path.isdir(home):
            raise gh.ReleaseError('The app cannot tell which folder it is in, so nothing was downloaded.')
        maker = builds.LABELS[ident]
        shop = os.path.join(home, builds.SHOP)
        for tail in ('', '-2', '-3'):
            path = os.path.join(shop, f'{maker}-v{version}{tail}')
            if not os.path.lexists(path):
                return path
        raise gh.ReleaseError(f'There is already a folder called {maker}-v{version} in {shop}. Rename or remove it, '
                              'then try again.')

    def download(self, ident):
        """Fetch the newest release of hilals' or HajDEO's build from GitHub and put it in a new folder in this app's
        `emulator` folder. No game is downloaded: it is pointed at the one game folder, when there is one."""
        c = self.ctl
        if ident not in gh.REPOS:
            return self._refuse('There is no such build to download.')
        have = c.builds.get(ident)
        if have is not None:
            return self._refuse(f'{have.name} is already here: {have.root}')
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        name = builds.LABELS[ident]
        top = paths.app_dir(paths.CACHE, 'download')

        def work():
            usable = next((r for r in gh.releases(gh.REPOS[ident])
                           if len(gh.files_for(r)) == 1 and gh.files_for(r)[0]['name'].lower().endswith('.zip')), None)
            if usable is None:
                raise gh.ReleaseError(f'GitHub has no ready-to-run zip of the {name} build yet.')
            asset, title = gh.files_for(usable)[0], f'{name} {usable["version"]}'
            if not asset['sha256']:
                raise gh.ReleaseError(f"GitHub gives no checksum for {asset['name']}, so it cannot be checked. It was not "
                                      'downloaded.')
            folder = None
            try:
                for old in os.listdir(top):
                    shutil.rmtree(os.path.join(top, old), ignore_errors=True)
                folder = tempfile.mkdtemp(prefix='get-', dir=top)
                where = os.path.join(folder, 'download')
                os.mkdir(where)

                def progress(got, size):
                    c.say(f'Downloading {title}...', 'info', got / max(size, 1), f'{got >> 20} of {size >> 20} MB')
                path = gh.download(asset, where, progress)
                c.say(f'Unpacking {title}...', 'info', -1)
                root = gh.unpack_all(path, os.path.join(folder, 'files'))
                if builds.kind_of(root) != ident:
                    raise gh.ReleaseError(f'The download is not the {name} build. Nothing was changed.')
                os.makedirs(os.path.join(root, 'user'), exist_ok=True)
                dest = self._new_build_folder(ident, usable['version'])
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.move(root, dest)
                made = builds.read(dest, ident)
                missing = builds.missing_files(made) if made else ['nhl24.exe']
                if missing:
                    shutil.rmtree(dest, ignore_errors=True)
                    raise gh.ReleaseError(f"The download is missing {', '.join(missing)}, so it was not installed.")
                shared = self.shared_game()
                if shared:
                    self._point(made, shared)
                return dest
            except OSError as err:
                raise gh.file_problem(err, 'the build') from err
            finally:
                if folder:
                    shutil.rmtree(folder, ignore_errors=True)

        def done(dest):
            c.builds.refresh()
            c.builds_changed()
            c.changed('setup')
            made = c.builds.get(ident)
            c.say(f'{made.name if made else name} is in {dest}, ready to pick above.', 'good')

        def failed(message):
            c.changed('setup')
            c.say(message, 'bad')
        c.job(f'Getting {name} from GitHub...', work, done, failed, expected=(gh.ReleaseError,))
        return None

    # --- Utah Mammoth textures and rebuilt hilals nhl24.exe -----------------------------------------------------------------
    def _effective_version(self, build):
        """The game's effective APP_VER for a build: the UPDATE/patch overlay's when present, else the game's own; ''
        when there is no game or no param.sfo. Cached per eboot and the param.sfo files' mtime/size."""
        eboot = build.eboot if build is not None else ''
        if not eboot:
            return ''
        folder = os.path.dirname(eboot)
        own = os.path.join(folder, 'sce_sys', 'param.sfo')
        ups = [os.path.join(folder + tail, 'sce_sys', 'param.sfo') for tail in ('-UPDATE', '-patch')]
        sig = (eboot, _stat_sig(eboot), _stat_sig(own), *(_stat_sig(p) for p in ups))
        cached = self._versions.get(eboot)
        if cached is not None and cached[0] == sig:
            return cached[1]
        info = builds.game_info(eboot)
        version = (info.get('update') or info.get('version') or '').strip()
        self._versions[eboot] = (sig, version)
        return version

    def _digest(self, path):
        """sha256 of a file, cached by (mtime_ns, size) so a 60 MB exe is not re-read on every look or view."""
        try:
            s = os.stat(path)
        except OSError:
            self._digests.pop(path, None)
            raise
        sig = (s.st_mtime_ns, s.st_size)
        hit = self._digests.get(path)
        if hit is not None and hit[0] == sig:
            return hit[1]
        value = gh.sha256_of(path)
        self._digests[path] = (sig, value)
        return value

    def _hilals_exe_state(self, build):
        """(state, effective APP_VER) of the hilals build's nhl24.exe: 'updated' (our rebuilt pinned file), 'stock'
        (hilals v1.0.2 as shipped), 'other' (another version or modified) or 'missing'."""
        version = self._effective_version(build)
        try:
            if not os.path.isfile(build.exe):
                self._digests.pop(build.exe, None)
                return 'missing', version
            digest = self._digest(build.exe)
        except OSError:
            raise
        if gh.UTAH_EXE.get('sha256') and digest == gh.UTAH_EXE['sha256']:
            return 'updated', version
        if digest == gh.HILALS_102:
            return 'stock', version
        return 'other', version

    def _exe_view(self, hilals):
        """What the Settings card says about the hilals build's nhl24.exe (read-only, cached hashes/versions)."""
        if hilals is None:
            return None
        try:
            state, version = self._hilals_exe_state(hilals)
        except OSError:
            state = 'unknown'
            version = self._effective_version(hilals)
        return {'build': hilals.name, 'state': state, 'version': version,
                'needs': state == 'stock' and version == '01.00'}

    def _install_hilals_utah_exe(self, build):
        """Replace the hilals build's shipped v1.0.2 nhl24.exe with the pinned rebuilt file (Utah rename on APP_VER
        01.00 and 01.60). Only called when its hash is gh.HILALS_102 and the game's effective APP_VER is 01.00.

        Order: download the pinned asset into the cache and re-check size and sha256; copy beside nhl24.exe, flush and
        verify; check once more that NHL 24 is not running and the version/hash are still what was decided on; keep the
        shipped file once as nhl24.exe.hilals-1.0.2.stock (verified); replace atomically; verify the result and put the
        backup back through the same verified path if it does not match. Raises ReleaseError with a plain reason; never
        leaves a staged file behind."""
        c = self.ctl
        asset = gh.UTAH_EXE or {}
        if not asset.get('sha256') or not asset.get('size'):
            raise gh.ReleaseError('The rebuilt hilals nhl24.exe is not pinned in this app build, so it was not downloaded.')
        try:
            plain = patch_ctl._plain_file(build.exe)
        except OSError as err:
            raise gh.file_problem(err, "hilals' nhl24.exe") from err
        if not plain:
            raise gh.ReleaseError("hilals' nhl24.exe is a folder or a link to another file, so it was not replaced.")
        top = paths.app_dir(paths.CACHE, 'download')
        folder = None
        staged = build.exe + STAGED_SUFFIX
        backup = build.exe + BACKUP_SUFFIX
        backup_new = backup + STAGED_SUFFIX
        try:
            for old in os.listdir(top):
                shutil.rmtree(os.path.join(top, old), ignore_errors=True)
            folder = tempfile.mkdtemp(prefix='hilals-exe-', dir=top)
            where = os.path.join(folder, 'download')
            os.mkdir(where)

            def progress(got, size):
                c.say('Downloading the rebuilt hilals nhl24.exe...', 'info', got / max(size, 1),
                      f'{got >> 20} of {size >> 20} MB')
            path = gh.download(asset, where, progress)
            if os.path.getsize(path) != asset['size'] or gh.sha256_of(path) != asset['sha256']:
                raise gh.ReleaseError("The rebuilt hilals nhl24.exe did not arrive as pinned (its size or checksum is wrong), "
                                      'so it was not used.')
            gh.room_for(build.root, asset['size'] * 2)
            shutil.copyfile(path, staged)
            durable.flush(staged)
            if gh.sha256_of(staged) != asset['sha256']:
                raise gh.ReleaseError("The rebuilt hilals nhl24.exe could not be copied without damage, so hilals' "
                                      'nhl24.exe was not changed.')

            # immediately before anything in the build is written: the download took a while
            why = configfile.blocked()
            if not why and self.game.running(fresh=True):
                why = 'NHL 24 is running. Close it first, then apply the Utah update.'
            if why:
                raise gh.ReleaseError(why)
            version = self._effective_version(build)
            if version != '01.00':
                raise gh.ReleaseError(f"The game's APP_VER is {version or 'not known'}, not 01.00, so hilals' nhl24.exe "
                                      'was not changed.')
            if gh.sha256_of(build.exe) != gh.HILALS_102:
                raise gh.ReleaseError("hilals' nhl24.exe changed while the download ran, so it was not replaced.")

            if os.path.lexists(backup):
                try:
                    ok = patch_ctl._plain_file(backup) and gh.sha256_of(backup) == gh.HILALS_102
                except OSError as err:
                    raise gh.file_problem(err, os.path.basename(backup)) from err
                if not ok:
                    raise gh.ReleaseError(f"{os.path.basename(backup)} is there but it is not hilals' shipped v1.0.2 "
                                          'nhl24.exe, so nhl24.exe was not changed. Move it away, then try again.')
            else:
                shutil.copyfile(build.exe, backup_new)
                durable.flush(backup_new)
                if gh.sha256_of(backup_new) != gh.HILALS_102:
                    raise gh.ReleaseError("hilals' own nhl24.exe could not be backed up without damage, so it was not "
                                          'changed.')
                durable.replace(backup_new, backup)

            c.say("Updating hilals' nhl24.exe...", 'info', -1)
            durable.replace(staged, build.exe)
            self._digests.clear()
            try:
                written = gh.sha256_of(build.exe) == asset['sha256']
            except OSError:
                written = False
            if not written:
                try:
                    shutil.copyfile(backup, staged)
                    durable.flush(staged)
                    if gh.sha256_of(staged) != gh.HILALS_102:
                        raise gh.ReleaseError("hilals' own nhl24.exe could not be put back without damage.")
                    durable.replace(staged, build.exe)
                    self._digests.clear()
                except gh.ReleaseError:
                    raise
                except OSError as err:
                    problem = gh.file_problem(err, "hilals' nhl24.exe")
                    raise gh.ReleaseError('The rebuilt hilals nhl24.exe did not match its checksum after it was written, '
                                          f'and hilals\' own file could not be put back: {problem}') from err
                raise gh.ReleaseError("The rebuilt hilals nhl24.exe did not match its checksum after it was written, so "
                                      "hilals' own file was put back.")
            self._digests.clear()
            return {'state': 'updated', 'version': '01.00'}
        except gh.ReleaseError:
            raise
        except OSError as err:
            raise gh.file_problem(err, 'the rebuilt hilals nhl24.exe') from err
        finally:
            for temp in (staged, backup_new):
                try:
                    os.remove(temp)
                except OSError:
                    pass
            if folder:
                shutil.rmtree(folder, ignore_errors=True)
            self._digests.clear()

    def _update_hilals_exe_safe(self, build):
        """The hilals exe half of the Utah update; never raises. Result: {'state': 'updated'|'already'|'kept'|'failed',
        'version': effective APP_VER, optional 'why': 'hash'|'missing'|'0160'|'version' or a plain failure reason}."""
        version = ''
        try:
            state, version = self._hilals_exe_state(build)
            if state == 'updated':
                return {'state': 'already', 'version': version}
            if state == 'other':
                return {'state': 'kept', 'why': 'hash', 'version': version}
            if state == 'missing':
                return {'state': 'kept', 'why': 'missing', 'version': version}
            if version == '01.60':
                return {'state': 'kept', 'why': '0160', 'version': version}
            if version != '01.00':
                return {'state': 'kept', 'why': 'version', 'version': version}
            why = configfile.blocked()
            if not why and self.game.running(fresh=True):
                why = 'NHL 24 is running. Close it first, then apply the Utah update.'
            if why:
                return {'state': 'failed', 'version': version, 'why': why}
            return self._install_hilals_utah_exe(build)
        except gh.ReleaseError as err:
            return {'state': 'failed', 'version': version, 'why': str(err)}
        except OSError as err:
            return {'state': 'failed', 'version': version, 'why': str(gh.file_problem(err, "hilals' nhl24.exe"))}
        except Exception as err:        # never raise from here: textures are already applied
            return {'state': 'failed', 'version': version, 'why': str(err) or type(err).__name__}

    def install_utah(self):
        """Apply the Utah Mammoth update to every hilals, HajDEO and Tallcedar-native build found. Only this player's
        press writes Utah textures or colours: it copies Overtime's bundled Utah jersey/logo/UI textures (assets/utah, no
        network) into each build's user\texture_override (with that build's own backups), applies the Utah team colours to
        the game each build plays (once per game folder) and, for the hilals build only, replaces hilals' shipped v1.0.2
        nhl24.exe with the pinned rebuilt hilals 1.0.2 when the game's effective APP_VER is 01.00 and the exe is the
        shipped file. A build with no user folder, no game, a game that is not laid out right or has no 01.60 update gets
        its own plain line; the other builds are still done. Roster saves are never touched. The Tallcedar-native
        nhl24.exe is never touched. A failure updating the exe never undoes the textures: it is reported with tone
        'caution'."""
        c = self.ctl
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        targets = self._button_targets()
        if not targets:
            return self._refuse('No hilals, HajDEO or Tallcedar-native build is here yet. Get one first, then apply the Utah update.')
        ready = [b for b in targets if os.path.isdir(b.user_dir)]
        missing = [b for b in targets if b not in ready]
        if not ready:
            return self._refuse(f'{missing[0].name} has no user folder yet. Start it once, press Check again, then try.')
        if configfile.blocked():
            return self._refuse('NHL 24 is running. Close it first, then apply the Utah update.')
        title = 'Utah Mammoth textures'
        hilals = next((b for b in ready if b.id == 'hilals'), None)
        self._forget_colour_problem()
        lines = [f'{b.name} has no user folder yet, so it was left out. Start it once, press Check again, then press '
                 'Apply Utah update again.' for b in targets if b not in ready]

        def work():
            try:
                entries_ = utah_bundle.entries(verify_hashes=True)
            except utah_bundle.BundleError as err:
                raise gh.ReleaseError(str(err)) from err
            applied = []
            added, repaired, unchanged, backed_up, extra = [], [], [], [], []
            for b in ready:
                dest = os.path.join(b.user_dir, 'texture_override')
                backup_dir = paths.app_path(paths.BACKUPS, 'utah', b.id or 'build')
                try:
                    stats = utah_bundle.sync_folder(dest, entries_, backup_dir=backup_dir)
                except utah_bundle.BundleError as err:
                    raise gh.ReleaseError(str(err)) from err
                except OSError as err:
                    raise gh.file_problem(err, 'the Utah textures') from err
                added += stats['added']
                repaired += stats['repaired']
                unchanged += stats['unchanged']
                backed_up += stats.get('backed_up') or []
                extra += stats['extra']
                applied.append(b.name)
            exe = self._update_hilals_exe_safe(hilals) if hilals is not None else None
            # the colours live in the game's files: once per game folder, named after the builds that play it
            runs, nogame = [], []
            for b in ready:
                root = self._utah_game_root(b)
                if not root:
                    nogame.append(b.name)
                    continue
                key = os.path.normcase(os.path.abspath(root))
                run = next((r for r in runs if r['key'] == key), None)
                if run is None:
                    run = {'key': key, 'root': root, 'builds': []}
                    runs.append(run)
                run['builds'].append(b.name)
            for run in runs:
                try:
                    run.update(self._apply_utah_colours(run['root']))
                except Exception as err:  # noqa: BLE001 (one game never fails the others)
                    run.update({'state': 'problem', 'problem': f'The team colours could not be applied ({err or type(err).__name__}).'})
                run['root'] = run.get('root') or run['key']
                run.pop('key', None)
            first = runs[0] if runs else {'state': 'skipped', 'root': '', 'problem': ''}
            return {'tag': 'bundled', 'bundle': utah_bundle.BUNDLE_ID,
                    'textures': len(entries_), 'builds': applied, 'source': 'bundled', 'exe': exe,
                    'colours': {k: v for k, v in first.items() if k != 'builds'}, 'colour_runs': runs, 'no_game': nogame,
                    'added': sorted(set(added)), 'repaired': sorted(set(repaired)),
                    'unchanged': sorted(set(unchanged)), 'backed_up': sorted(set(backed_up)),
                    'extra': sorted(set(extra))}

        def done(result):
            exe = result.get('exe') or {}
            state, why, version = exe.get('state', ''), exe.get('why', ''), exe.get('version', '')
            if state == 'updated':
                note = ("Hilals' nhl24.exe was replaced with the rebuilt hilals 1.0.2 (Utah rename on APP_VER 01.00 and "
                        "01.60); hilals' own file is kept beside it as nhl24.exe.hilals-1.0.2.stock.")
            elif state == 'already':
                note = "Hilals' nhl24.exe already is the rebuilt one (Utah rename)."
            elif state == 'kept' and why == '0160':
                note = "Hilals' nhl24.exe was left as hilals ships it: the game's APP_VER is 01.60."
            elif state == 'kept' and why == 'version':
                note = f"Hilals' nhl24.exe was left as it is: the game's APP_VER is {version or 'not known'}, not 01.00."
            elif state == 'kept' and why == 'hash':
                note = ("Hilals' nhl24.exe was left as it is: it is not hilals' shipped v1.0.2 program (another version "
                        'or a modified exe).')
            elif state == 'kept' and why == 'missing':
                note = "Hilals' nhl24.exe was not found, so nothing was replaced."
            elif state == 'failed':
                note = f"Hilals' nhl24.exe was not changed: {why}"
            else:
                note = ''
            runs = result.get('colour_runs') or []
            many = len(runs) > 1 or len(runs) == 1 and set(runs[0]['builds']) != set(result['builds'])
            now = time.strftime('%Y-%m-%d %H:%M')
            old = dict((c.prefs.get('setup') or {}).get('utah_colours') or {})
            roots = [dict(r) for r in old.get('roots') or [] if isinstance(r, dict) and r.get('root')]
            if old.get('applied') and old.get('root') and not any(self._same_path(r['root'], old['root']) for r in roots):
                roots.append({'root': old['root'], 'when': old.get('when', ''), 'backup_dir': old.get('backup_dir', ''),
                              'counts': old.get('counts') or {}})
            cnotes, problem_run, latest, applied_roots = [], None, None, []
            for run in runs:
                cstate = run.get('state', '')
                lead = f"{' and '.join(run['builds'])}: " if many else ''
                if cstate in ('applied', 'already'):
                    res_c = run.get('result') or {}
                    entry = next((r for r in roots if self._same_path(r['root'], run['root'])), None)
                    if entry is None:
                        entry = {'root': run['root']}
                        roots.append(entry)
                    entry.update({'when': now, 'backup_dir': res_c.get('dir', '') or entry.get('backup_dir', ''),
                                  'counts': res_c.get('counts') or entry.get('counts') or {}})
                    latest = entry
                    applied_roots.append(run['root'])
                    text_c = lead + colour_sentence(cstate, res_c.get('counts') or {})
                    if res_c.get('notes'):
                        text_c += ' ' + ' '.join(res_c['notes'])
                    cnotes.append(text_c)
                elif cstate == 'noupdate':
                    cnotes.append(lead + run.get('note', ''))
                elif cstate == 'problem':
                    cnotes.append(f"{lead}Utah team colours were not changed: {run.get('problem', '')}")
                    if problem_run is None or self._same_root(run['root']):
                        problem_run = run
            for name in result.get('no_game') or []:
                cnotes.append(f'{name}: no game folder was found, so its team colours were not changed.')
            cpref = old
            # a successful colour step for the game that had a problem clears that problem (the button path does too)
            if any(self._same_path(r, old.get('problem_root', '')) for r in applied_roots):
                for key in ('state', 'problem_root', 'last_problem'):
                    cpref.pop(key, None)
            if roots:
                top = latest or next((r for r in roots if self._same_path(r['root'], old.get('root', ''))), roots[-1])
                cpref.update({'applied': True, 'root': top['root'], 'when': top.get('when', now),
                              'backup_dir': top.get('backup_dir', ''), 'counts': top.get('counts') or {},
                              'roots': roots})
            if problem_run is not None:
                cpref.update({'last_problem': problem_run.get('problem', ''), 'state': 'problem',
                              'problem_root': problem_run['root']})
            problem = problem_run is not None
            tone = 'caution' if (state == 'failed' or problem or lines) else 'good'
            text = (f"Utah Mammoth textures applied to {', '.join(result['builds'])}: {result['textures']} textures each"
                    + ' (bundled with Overtime).'
                    + ''.join(f' {x}' for x in lines) + (f' {note}' if note else '')
                    + ''.join(f' {x}' for x in cnotes) + (FIX_THEN_APPLY if problem else ''))
            state_obj = {**result, 'when': now}
            setup_new = {**(c.prefs.get('setup') or {}), 'utah': state_obj}
            if cpref:
                setup_new['utah_colours'] = cpref
            c.remember(setup=setup_new)
            self._digests.clear()
            c.changed('setup')
            c.say(text, tone)
            c.host.log(text)

        def failed(message):
            c.changed('setup')
            c.say(message, 'bad')
        c.job(f'Applying {title}...', work, done, failed, expected=(gh.ReleaseError,))
        return None

    @staticmethod
    def _same_path(a, b):
        return bool(a and b) and os.path.normcase(os.path.abspath(str(a))) == os.path.normcase(os.path.abspath(str(b)))

    def _same_root(self, other):
        """True when `other` is the game folder pointed at now (a problem on another game is not shown here)."""
        try:
            now = self._utah_game_root()
        except Exception:  # noqa: BLE001
            return False
        return bool(now and other) and (os.path.normcase(os.path.abspath(str(other)))
                                        == os.path.normcase(os.path.abspath(now)))

    def _utah_game_root(self, build=None):
        """The game folder (the one that holds game\\ and game-UPDATE\\) the given build plays, or the current build's."""
        c = self.ctl
        now = build if build is not None else c.builds.current
        if now is None or not now.eboot:
            return ''
        try:
            folder = (builds.game_info(now.eboot) or {}).get('folder') or ''
        except Exception:  # noqa: BLE001
            folder = ''
        if not folder:
            return ''
        from . import suite_engine
        # game_info gives ...\game; the Suite wants the folder that holds game\ and game-UPDATE\.
        return suite_engine._map_root(folder)

    def _utah_colours_need(self, root=None):
        """True when the pointed game supports the colour patch and it has not been applied for this root yet."""
        root = self._auto_root() if root is None else root
        if not root:
            return False
        state = (self.ctl.prefs.get('setup') or {}).get('utah_colours') or {}
        if (state.get('applied') and state.get('root')
                and os.path.normcase(os.path.abspath(str(state['root']))) == os.path.normcase(root)):
            return False
        if state.get('applied') and any(isinstance(r, dict) and self._same_path(r.get('root'), root)
                                        for r in state.get('roots') or []):
            return False        # the button did this game folder too, whichever one it did last
        # A lasting problem for this same game folder is not retried by itself (it would start a full job on every
        # look); another folder, or the player's own Apply Utah update, tries again.
        if (state.get('state') == 'problem' and state.get('problem_root')
                and os.path.normcase(os.path.abspath(str(state['problem_root']))) == os.path.normcase(root)):
            return False
        from . import mods_engine, suite_engine
        if mods_engine.sets_teams(root):
            return False        # an installed mod package brought its own team colours
        try:
            facts = suite_engine.game_facts(root)
        except Exception:  # noqa: BLE001
            return False
        return bool(facts.get('shape_ok') and facts.get('update_present') and facts.get('writable'))

    def _apply_utah_colours(self, root=None):
        """Apply the bundled Utah team colours to the given game folder (default: the current build's game); returns a
        plain state dict."""
        c = self.ctl
        root = self._utah_game_root() if root is None else root
        if not root:
            return {'state': 'skipped', 'root': '', 'problem': ''}
        from . import mods_engine, suite_engine, suite_gen4b, suite_keep, suite_oodle, utah_colours
        try:
            facts = suite_engine.game_facts(root)
        except SuiteError as err:
            return {'state': 'problem', 'root': root, 'problem': str(err)}
        if not facts.get('shape_ok'):
            why = (f'The game folder layout was not recognised in {root}: expected a game folder (with '
                   'eboot.bin and Data) and a game-UPDATE folder beside it.')
            c.host.log(f'Utah colours: {why}')
            return {'state': 'problem', 'root': root, 'problem': why}
        if not facts.get('update_present'):
            # A game without the 01.60 update has no patch layer to recolour: a plain note, not a warning.
            why = 'Utah team colours need the 01.60 update (game-UPDATE folder), which this game does not have.'
            c.host.log(f'Utah colours: {why}')
            return {'state': 'noupdate', 'root': root, 'note': why}
        if mods_engine.sets_teams(root):
            why = 'A mod package is installed in this game, so the Utah colours were left as it set them.'
            c.host.log(f'Utah colours: {why}')
            return {'state': 'noupdate', 'root': root, 'note': why}
        if not facts.get('writable'):
            return {'state': 'problem', 'root': root,
                    'problem': facts.get('write_problem') or 'The game files are not writable.'}
        if not suite_oodle.available():
            suite_oodle.discover()
        if not suite_oodle.available():
            return {'state': 'problem', 'root': root,
                    'problem': suite_oodle.status().get('problem') or 'The Oodle library is needed for team colours.'}
        try:
            cache_dir = paths.app_path(paths.CACHE, 'suite', 'index')
            backups_dir = paths.app_path(paths.BACKUPS, 'suite')
            idx = suite_gen4b.load_or_build_index(root, cache_dir=cache_dir)
            build_roots = [b.root for b in c.builds.all()]
            res = utah_colours.apply_to_game(root, idx, oodle=None, backups_dir=backups_dir, own=suite_keep.own_cells(root),
                                             cache_dir=cache_dir, build_roots=build_roots)
        except SuiteError as err:
            return {'state': 'problem', 'root': root, 'problem': str(err)}
        except Exception as err:  # noqa: BLE001 (the colour half never fails the texture half)
            c.host.log(f'Utah colours failed: {type(err).__name__}: {err}')
            return {'state': 'problem', 'root': root,
                    'problem': f'The team colours could not be applied ({err or type(err).__name__}).'}
        # Roster saves are never written here (only the player's Save writes one).
        if res.get('noop') or res.get('already'):
            return {'state': 'already', 'root': root, 'result': res}
        self._suite_look_again()
        return {'state': 'applied', 'root': root, 'result': res}

    def _suite_look_again(self):
        """This page's jobs changed the game files: the Suite pages show them as they are now."""
        suite = self.ctl.parts.get('suite')
        if suite is None:
            return
        try:
            suite._refresh_after_write()
        except Exception as err:  # noqa: BLE001 (the files are written; the Suite's own check finds the change later)
            self.ctl.host.log(f'Suite: the game files were not looked at again: {err}')
        self.ctl.changed('suite', 'suite_mods', 'suite_teams', 'suite_team')

    def check_utah(self):
        """Read the games' files and say whether the Utah team colours are really in them. Changes no game file."""
        c = self.ctl
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        games = {}
        for b in self._button_targets():
            root = self._utah_game_root(b)
            if root:
                games.setdefault(os.path.normcase(os.path.abspath(root)), (root, []))[1].append(b.name)
        if not games:
            return self._refuse('No game folder was found for a build here, so there are no Utah colours to check.')

        def work():
            out = []
            for number, (root, names) in enumerate(games.values()):
                def step(done, of, number=number, names=names):
                    c.say(f"Checking the Utah colours: {' and '.join(names)}...", 'info',
                          (number + done / of) / len(games), f'game {number + 1} of {len(games)}')
                step(0, 1)
                out.append((names, *self._check_utah_game(root, step)))
            return out

        def done(lines):
            text = ' '.join(f"{' and '.join(names)}: {line}" for names, _ok, line in lines)
            c.say(text, 'good' if all(ok for _names, ok, _line in lines) else 'caution')
            c.host.log(f'Utah colours check: {text}')
        c.job('Checking the Utah colours...', work, done)
        return None

    def _check_utah_game(self, root, step=None):
        """(True when everything is in place, one plain sentence) for one game folder."""
        from . import suite_engine, suite_gen4b, suite_keep, suite_oodle, utah_colours
        try:
            facts = suite_engine.game_facts(root)
            if not facts.get('shape_ok'):
                return False, 'the game folder layout was not recognised.'
            if not facts.get('update_present'):
                return False, 'this game does not have the 01.60 update, which the Utah colours need.'
            if not suite_oodle.available():
                suite_oodle.discover()
            if not suite_oodle.available():
                return False, suite_oodle.status().get('problem') or 'the Oodle library is needed to read the colours.'
            def listing(_text, done=None, of=None):     # the first time the game's files are listed, half of the work
                if step and of:
                    step(done / 2, of)
            index = suite_gen4b.load_or_build_index(root, cache_dir=paths.app_path(paths.CACHE, 'suite', 'index'),
                                                    progress=listing)
            got = utah_colours.check_game(root, index, step=step, own=suite_keep.own_cells(root))
        except SuiteError as err:
            return False, f'the Utah colours could not be checked: {err}'
        except Exception as err:  # noqa: BLE001 (one game never hides the others' lines)
            self.ctl.host.log(f'Utah colours check failed: {type(err).__name__}: {err}')
            return False, f'the Utah colours could not be checked ({err or type(err).__name__}).'
        light = {'applied': '', 'missing': ' The arena lights are still Arizona red.',
                 'other': ' The arena lighting file is not one Overtime knows, so it was not checked.'}[got['lighting']]
        press = ' Press Apply Utah update to all builds.'
        mine = f" You set {got['own']} of them yourself on Suite, Teams." if got.get('own') else ''
        if got['state'] == 'applied':
            return got['lighting'] == 'applied', ('the Utah team colours are in the game databases'
                                                  + (' and the arena lighting.' if not light else '.' + light)
                                                  + mine + (press if got['lighting'] == 'missing' else ''))
        if got['state'] == 'other':
            return False, 'some team colours are neither the stock ones nor the Utah ones; another mod may have changed them.' + light
        if got['state'] == 'missing':
            return False, 'the Utah team colours are not in the game databases.' + light + press
        return False, f"{got['left']} of {got['total']} Utah team colour values are missing from the game databases." + light + press

    def restore_utah(self):
        """Remove the bundled Utah textures and undo the Utah team-colour DB change (reversible)."""
        c = self.ctl
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        if configfile.blocked():
            return self._refuse('NHL 24 is running. Close it first, then restore the stock files.')
        ident = c.shell.ask(
            'Remove the Utah textures and restore the stock game colours?',
            ["Overtime puts back any texture files it replaced on disk and removes the Utah textures it copied.",
             "The Utah team-colour change in the game's databases and arena lighting is undone through Suite backups. Other mods and your roster saves are not touched."],
            [('Restore stock', 'restore', 'danger'), ('Cancel', 'cancel', 'plain')],
            {'restore': lambda: self._run_utah_restore(), 'go': lambda: self._run_utah_restore()}, tone='danger')
        return {'asked': ident}

    def _colours_still_held(self, col):
        """The colour record after a Restore: only the game folders that still hold a Utah change (None: none left)."""
        old = dict((self.ctl.prefs.get('setup') or {}).get('utah_colours') or {})
        if col.get('unrecorded'):
            return old or None
        held = col.get('held') or []
        if not held:
            return None
        roots = [dict(r) for r in old.get('roots') or [] if isinstance(r, dict) and r.get('root')]
        if old.get('root') and not any(self._same_path(r['root'], old['root']) for r in roots):
            roots.append({'root': old['root'], 'when': old.get('when', ''), 'backup_dir': old.get('backup_dir', ''),
                          'counts': old.get('counts') or {}})
        roots = [r for r in roots if any(self._same_path(r['root'], h) for h in held)]
        if not roots:
            return None
        top = roots[0]
        new = {k: v for k, v in old.items() if k not in ('state', 'problem_root', 'last_problem')}
        new.update({'applied': True, 'root': top['root'], 'when': top.get('when', old.get('when', '')),
                    'backup_dir': top.get('backup_dir', ''), 'counts': top.get('counts') or {}, 'roots': roots})
        return new

    def colours_taken_off(self, root):
        """The Mods tab took the colours off this game folder: forget them, so they go on again when they may."""
        old = (self.ctl.prefs.get('setup') or {}).get('utah_colours') or {}
        others = [r['root'] for r in old.get('roots') or [] if isinstance(r, dict) and r.get('root')] + [old.get('root')]
        self._set_setup(utah_colours=self._colours_still_held(
            {'held': [r for r in others if r and not self._same_path(r, root)]}))
        back = self._auto_root()
        self._set_setup(utah_off=None if back and self._same_path(back, root) else root)
        self.forget_colour_look()

    def colours_restored(self, root):
        """The player took the colours out of this game folder alone (Suite, Mods & restore): nothing puts them on again
        by itself; only Apply Utah update to all builds does."""
        self.colours_taken_off(root)
        self._set_setup(utah_off=None)

    def put_colours_back(self, root):
        """The player put the colours back after the Mods tab took them off: apply them and record the folder again."""
        done = self._apply_utah_colours(root)
        if done.get('state') not in ('applied', 'already'):
            raise SuiteError(done.get('problem') or done.get('note') or 'The team colours could not be applied.', 'utah_colours')
        res = done.get('result') or {}
        now = {'root': root, 'when': time.strftime('%Y-%m-%d %H:%M'), 'backup_dir': res.get('dir', ''),
               'counts': res.get('counts') or {}}
        old = {k: v for k, v in ((self.ctl.prefs.get('setup') or {}).get('utah_colours') or {}).items()
               if k not in ('state', 'problem_root', 'last_problem')}
        others = [r for r in old.get('roots') or [] if isinstance(r, dict) and not self._same_path(r.get('root'), root)]
        self._set_setup(utah_colours={**old, **now, 'applied': True, 'roots': [*others, now]}, utah_off=None)
        self.forget_colour_look()

    def colours_still_off(self, root):
        """True once when the colours came off this folder and do not go on again by themselves (hilals and HajDEO)."""
        setup = self.ctl.prefs.get('setup') or {}
        if not setup.get('utah_off') or not self._same_path(setup['utah_off'], root):
            return False
        self._set_setup(utah_off=None)
        held = setup.get('utah_colours') or {}
        roots = [r.get('root') for r in held.get('roots') or [] if isinstance(r, dict)] + [held.get('root')]
        return not any(r and self._same_path(r, root) for r in roots)

    def forget_colour_look(self):
        """The game files were changed by the Mods tab: clear the cached look at them."""
        self._clear_utah_caches()

    def _run_utah_restore(self):
        c = self.ctl
        recheck = self._recheck_busy() if hasattr(self, '_recheck_busy') else None
        if recheck:
            return recheck

        def work():
            targets = [b for b in self._button_targets() if os.path.isdir(b.user_dir)]
            tex = {'restored': [], 'removed': [], 'skipped': []}
            try:
                entries_ = utah_bundle.entries(verify_hashes=False)
            except utah_bundle.BundleError:
                entries_ = []
            for b in targets:
                dest = os.path.join(b.user_dir, 'texture_override')
                backup_dir = paths.app_path(paths.BACKUPS, 'utah', b.id or 'build')
                stats = utah_bundle.restore_folder(dest, entries_, backup_dir=backup_dir)
                for key in ('restored', 'removed', 'skipped'):
                    tex[key] += stats.get(key) or []
            # the colours: every game folder the Utah update recorded, never the one pointed at now
            state = (c.prefs.get('setup') or {}).get('utah_colours') or {}
            recorded = []
            for root in [r.get('root') for r in state.get('roots') or [] if isinstance(r, dict)] + [state.get('root')]:
                if root and not any(self._same_path(root, r) for r in recorded):
                    recorded.append(root)
            problems, colour_done = [], 0
            held = []       # game folders where a Utah colour change is still in place
            if state.get('applied') and not recorded:
                problems.append('Overtime did not record which game folder the colours were applied to, so they were not '
                                'touched. Undo them in Suite -> Mods & restore.')
            from . import suite_engine, suite_keep
            backups_dir = paths.app_path(paths.BACKUPS, 'suite')
            cache_dir = paths.app_path(paths.CACHE, 'suite', 'index')
            build_roots = [b.root for b in c.builds.all()]
            for root in recorded if state.get('applied') else []:
                lead = f'{root}: ' if len(recorded) > 1 else ''
                try:
                    done_here = 0
                    while True:
                        undo = suite_engine.read_undo(root, backups_dir)
                        entries_u = list(undo.get('entries') or [])
                        if not entries_u or entries_u[-1].get('kind') != 'utah-colours':
                            break
                        suite_engine.undo_last(root, backups_dir, cache_dir=cache_dir, build_roots=build_roots)
                        done_here += 1
                    colour_done += done_here
                    if any(e.get('kind') == 'utah-colours' for e, _recipe in suite_keep.in_place(entries_u)):
                        held.append(root)
                        problems.append(lead + 'A newer Suite change is in the way; undo or restore it in '
                                        'Suite -> Mods & restore first.')
                except SuiteError as err:
                    held.append(root)
                    problems.append(lead + str(err))
            if colour_done:
                self._suite_look_again()
            return {'textures': {k: sorted(set(v)) for k, v in tex.items()},
                    'colours': {'done': colour_done, 'problem': ' '.join(problems), 'held': held,
                                'unrecorded': bool(state.get('applied') and not recorded)}}

        def done(result):
            tex = result['textures']
            col = result['colours']
            # a colour change that could not be undone stays recorded, so pressing Restore again can finish it; the
            # game folders that are undone are dropped, so a later press does not report them and the card does not
            # say "applied" for them
            self._set_setup(utah=None, utah_colours=self._colours_still_held(col))
            self._digests.clear()
            parts = [f"Utah textures removed: {len(tex['removed'])}; previous files put back: {len(tex['restored'])}."]
            if col['done']:
                parts.append(f"Stock game colours restored: {col['done']} Utah colour "
                             f"{'change' if col['done'] == 1 else 'changes'} undone in the game's databases and arena "
                             'lighting. Nothing changes them again until you press Apply Utah update to all builds.')
            if col['problem']:
                parts.append('Team colours not restored: ' + col['problem'])
            if tex['skipped']:
                parts.append(f"Left alone (changed by you): {', '.join(tex['skipped'][:6])}")
            tone = 'caution' if (col['problem'] or tex['skipped']) else 'good'
            text = ' '.join(parts)
            c.host.log(text)
            c.say(text, tone)
            c.changed('setup')

        def failed(message):
            c.say(message, 'bad')
            c.changed('setup')

        c.job('Restoring the stock Utah files...', work, done, failed)
        return None

    # --- Play --------------------------------------------------------------------------------------------------------------
    def play(self, calm=False):
        """The green button. Asks about unsaved edits and about little free memory, then starts the build. `calm`: the memory
        question was answered."""
        c = self.ctl
        build = c.builds.current
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        if build is None:
            return self._refuse('No NHL 24 build was found on this PC.')
        if self.game.running(fresh=True):
            c.changed('app', 'setup')
            return self._refuse('NHL 24 is already running.')
        stop = next((p['text'] for p in launch.problems(build) if p['stop']), None)
        if stop:
            return self._refuse(stop, 'bad')
        n = c.parts['save'].unsaved()
        if n:
            edits = f'{n} edits are' if n != 1 else '1 edit is'
            c.shell.ask('Your edits are not saved', [f'{edits} not saved yet, so the game will not have them.',
                                                     'They stay in this app, but saving is off while the game runs.'],
                        [('Save, then play', 'save', 'primary'), ('Play without them', 'play', 'plain'), ('Cancel', 'cancel', 'plain')],
                        {'save': lambda: c.parts['save'].save(None, then=self._memory_first), 'play': self._memory_first}, tone='caution')
            return None
        return self._memory_first()

    def _memory_first(self):
        text, low = launch.memory_note(pcinfo.memory())
        if not low:
            return self._overlay_first()
        top = [f'{name} ({pcinfo.gb(used)})' for name, used in pcinfo.top_memory(4)]
        lines = [text] + ([f"Using the most now: {', '.join(top)}."] if top else [])
        lines.append('Closing what you do not need helps. This app closes nothing.')
        self.ctl.shell.ask('Little memory is free', lines, [('Play anyway', 'play', 'primary'), ('Look again', 'again', 'plain'),
                                                            ('Cancel', 'cancel', 'plain')],
                           {'play': self._overlay_first, 'again': self._memory_first}, tone='caution')
        return None

    def _overlay_first(self):
        """One word about a program that draws over the game or records it, once for each program. Never a block."""
        c = self.ctl
        told = (c.prefs.get('setup') or {}).get('overlays_told')
        told = told if isinstance(told, list) else []
        new = [name for name in pcinfo.overlays() if name not in told]
        if not new:
            return self._go()
        self._set_setup(overlays_told=[*told, *new])
        c.shell.ask(f"{' and '.join(new)} {'is' if len(new) == 1 else 'are'} running",
                    ['It can draw over NHL 24 or record it, and that can make the game stutter or close.' if len(new) == 1 else
                     'They can draw over NHL 24 or record it, and that can make the game stutter or close.',
                     'If the game has trouble, try once without. You will not be asked about this again.'],
                    [('Play', 'play', 'primary'), ('Cancel', 'cancel', 'plain')], {'play': self._go})
        return None

    def _go(self):
        """Start it. The busy flag is held meanwhile, so no build update, save or copy can run at the same moment, and while one
        runs the game is not started: also when it began while a question was open."""
        c = self.ctl
        try:
            with c.working('Starting NHL 24...'):
                self._recolour()
                self.game.start(self._now())
        except (launch.LaunchError, ValueError, RuntimeError) as err:       # RuntimeError: controller.Busy
            c.changed('app', 'setup')
            return self._refuse(err, 'bad')
        c.say('NHL 24 is starting. Its first picture takes about half a minute.', 'good')
        c.changed('app', 'setup', 'rosters')
        return None
