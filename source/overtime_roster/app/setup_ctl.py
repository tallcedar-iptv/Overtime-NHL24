"""The Setup tab: where each build and its game are, the Boost performance card, the Game settings, Controllers and Keyboard
windows, copying a roster to another build, and the Play button's call. The list of rosters and opening one are save_ctl's.
Setup's builder owns this module, with builds.py, configfile.py, emusettings.py, emuinput.py, launch.py, pcinfo.py and
rostercopy.py. docs/SETUP.md.

Looking writes nothing: a build's files change only through the calls that say so, each after a press of the player's.
"""
import os
import shutil
import tempfile
import time

import nhl24_core as core

from . import builds, configfile, emuinput, emusettings, ghrelease as gh, gpuinfo, launch, paths, pcinfo, rostercopy
from .registry import Part

PERF = {'on': bool, 'fps': bool, 'view': ('off', 'compact', 'detailed')}


class SetupCtl(Part):
    SLICES = {'setup': 'view'}
    CALLS = {'setup_refresh': 'refresh', 'setup_look': 'look', 'setup_build': 'pick', 'setup_find': 'find',
             'setup_find_set': 'find_set', 'setup_auto': 'auto', 'setup_set': 'set_one', 'setup_settings': 'settings',
             'setup_settings_save': 'settings_save', 'setup_input': 'input', 'setup_input_save': 'input_save',
             'setup_perf': 'set_perf', 'setup_vram_gc': 'set_vram_gc', 'setup_vram': 'setup_vram',
             'setup_download': 'download', 'setup_utah': 'install_utah',
             'setup_copy_targets': 'copy_targets', 'setup_copy': 'copy', 'setup_play': 'play'}
    TAB = 'setup'

    def __init__(self, ctl):
        super().__init__(ctl)
        self.game = launch.Game(ctl)
        self._gpu = None
        self._looked = None
        self._utah_auto_tried = False

    def shown(self):
        self.look()

    # --- the slice -----------------------------------------------------------------------------------------------------
    def gpu(self):
        if self._gpu is None:
            self._gpu = gpuinfo.info()
        return self._gpu

    def view(self):
        c = self.ctl
        now, mem = c.builds.current, pcinfo.memory()
        ram, low = launch.memory_note(mem)
        running = self.game.running()
        out = {'builds': [{'value': b.id, 'label': b.label if b.id == builds.VRAM else b.name, 'title': builds.ABOUT[b.id]}
                          for b in c.builds.all()],
               'current': now.id if now else None, 'busy': bool(c.busy), 'running': running, 'ram': ram,
               'ram_low': low and not running, 'gpu': self.gpu()['name'], 'perf': launch.perf_settings(c.prefs),
               'perf_env': [f'{k}={v}' for k, v in launch.perf.launch_env({'fps': True}).items()],
               'build': None, 'card': None, 'problems': [], 'vram': None,
               'get': [{'id': ident, 'name': builds.LABELS[ident], 'about': builds.ABOUT[ident],
                        'have': c.builds.get(ident) is not None} for ident in ('hilals', 'hajdeo')]}
        if now is None:
            return out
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
        targets = [b for b in c.builds.all() if b.id in ('hilals', builds.VRAM)]
        utah = (c.prefs.get('setup') or {}).get('utah') or {}
        out['utah'] = {'have': bool(targets), 'builds': [b.name for b in targets],
                       'installed': bool(utah), 'tag': utah.get('tag', ''), 'when': utah.get('when', ''),
                       'textures': utah.get('textures', 0), 'where': list(utah.get('builds') or [])}
        out['problems'] = launch.problems(now)
        out['card'] = emusettings.card(now, pcinfo.screen(), self.gpu())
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
        self._auto_utah(running)

    def _auto_utah(self, running):
        """A freshly installed Tallcedar-native build gets its Utah textures on its own: once per session when the build
        exists and its user\\texture_override has no .dds files yet (copied from another build, or downloaded from
        hilals' release asset when none is here). Does nothing when the game is running or the app is busy."""
        c = self.ctl
        if self._utah_auto_tried or c.busy or running or configfile.blocked():
            return
        vram = c.builds.get(builds.VRAM)
        if vram is None or not os.path.isdir(vram.user_dir):
            return
        folder = os.path.join(vram.user_dir, 'texture_override')
        try:
            has_textures = any(n.lower().endswith('.dds') for n in os.listdir(folder))
        except OSError:
            has_textures = False
        if has_textures:
            return
        self._utah_auto_tried = True
        self.install_utah(auto=True)

    def build_changed(self):
        self._utah_auto_tried = False

    # --- the build and its folders -------------------------------------------------------------------------------------
    def refresh(self):
        """Look for the builds again. The open roster stays as it is, also when its build is gone."""
        self._utah_auto_tried = False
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

    def set_one(self, ident, value, rev):
        """One choice on the Boost performance card, written at once. `rev`: the card's."""
        try:
            build = self._now()
            emusettings.save(build, {ident: value}, rev)
        except ValueError as err:
            self.ctl.changed('setup')
            return self._refuse(err)
        self._saved(build, f'{ident} = {value}')
        self.ctl.say('Saved. NHL 24 uses it from its next start.', 'good')

    def settings(self):
        try:
            return emusettings.view(self._now())
        except ValueError as err:
            return {'error': str(err)}

    def settings_save(self, changes, rev):
        """The Game settings window's Save and Apply. Answers the window as it is now; {error, changed} when the file was
        changed outside the app."""
        try:
            build = self._now()
            emusettings.save(build, changes, rev)
        except ValueError as err:
            self.ctl.changed('setup')
            return {'error': str(err), 'changed': isinstance(err, configfile.ChangedError)}
        self._saved(build, ', '.join(f'{k} = {v}' for k, v in (changes or {}).items()))
        return self.settings()

    def input(self, kind):
        try:
            return emuinput.view(self._now(), kind)
        except ValueError as err:
            return {'error': str(err)}

    def input_save(self, kind, model, rev):
        try:
            build = self._now()
            emuinput.save(build, kind, model, rev)
        except ValueError as err:
            return {'error': str(err), 'changed': isinstance(err, configfile.ChangedError)}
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

    # --- a build from GitHub (the app is a launcher: the builds can be fetched into its own folder) -----------------------
    @staticmethod
    def _new_build_folder(ident, version):
        """A new folder in this app's own folder for a downloaded build; ReleaseError when both names are taken."""
        home = builds.app_folder()
        if not home or not os.path.isdir(home):
            raise gh.ReleaseError('The app cannot tell which folder it is in, so nothing was downloaded.')
        maker = builds.LABELS[ident]
        for name in (f'NHL24-PC-v{version}-{maker}', f'NHL24-PC-v{version}-{maker}-{ident}'):
            path = os.path.join(home, name)
            if not os.path.exists(path):
                return path
        raise gh.ReleaseError(f'There is already a folder called NHL24-PC-v{version}-{maker} in {home}. Rename or remove it, '
                              'then try again.')

    def download(self, ident):
        """Fetch the newest release of hilals' or HajDEO's build from GitHub and put it in a new folder in this app's
        folder. No game is downloaded: it is pointed at the one game folder, when there is one."""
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

    # --- Utah Mammoth textures: every hilals-based build (hilals and Tallcedar-native), textures only ----------------------
    def install_utah(self, auto=False):
        """Copy hilals' Utah Mammoth jersey/logo textures into every hilals and Tallcedar-native build's
        user\texture_override. Textures only: roster saves are never touched. Uses the textures already present in a
        build when there are some, else downloads hilals' newest Utah pack release from GitHub (checked sha256). The
        Tallcedar-native nhl24.exe has the Utah team rename built in for APP_VER 01.00 and 01.60."""
        c = self.ctl
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        targets = [b for b in c.builds.all() if b.id in ('hilals', builds.VRAM)]
        if not targets:
            return self._refuse('No hilals or Tallcedar-native build is here yet. Get one first, then apply the Utah update.')
        for b in targets:
            if not os.path.isdir(b.user_dir):
                return self._refuse(f'{b.name} has no user folder yet. Start it once, press Check again, then try.')
        if configfile.blocked():
            return self._refuse('NHL 24 is running. Close it first, then apply the Utah update.')
        top = paths.app_dir(paths.CACHE, 'download')
        title = 'Utah Mammoth textures'

        def local_textures():
            order = sorted(targets, key=lambda b: b.id != builds.VRAM)
            for b in order:
                folder = os.path.join(b.user_dir, 'texture_override')
                try:
                    files = [os.path.join(folder, n) for n in sorted(os.listdir(folder)) if n.lower().endswith('.dds')]
                except OSError:
                    files = []
                if files:
                    return files, 'local', 'local'
            return [], '', ''

        def work():
            files, source, tag = local_textures()
            folder = None
            try:
                if not files:
                    found = next(((r, a) for r in gh.releases(gh.REPOS['hilals']) if (a := gh.utah_for(r)) is not None), None)
                    if found is None:
                        raise gh.ReleaseError("hilals' releases have no Utah Mammoth pack yet. Nothing was changed.")
                    release, asset = found
                    if not asset['sha256']:
                        raise gh.ReleaseError(f"GitHub gives no checksum for {asset['name']}, so it cannot be checked. It was "
                                              'not downloaded.')
                    for old in os.listdir(top):
                        shutil.rmtree(os.path.join(top, old), ignore_errors=True)
                    folder = tempfile.mkdtemp(prefix='utah-', dir=top)
                    where = os.path.join(folder, 'download')
                    os.mkdir(where)
                    label = f"hilals' Utah Mammoth pack ({release['version']})"

                    def progress(got, size):
                        c.say(f'Downloading {label}...', 'info', got / max(size, 1), f'{got >> 20} of {size >> 20} MB')
                    path = gh.download(asset, where, progress)
                    c.say(f'Unpacking {label}...', 'info', -1)
                    pack = gh.unpack_utah(path, os.path.join(folder, 'pack'))
                    files, source, tag = pack['textures'], 'download', release['version']
                applied = []
                for b in targets:
                    dest = os.path.join(b.user_dir, 'texture_override')
                    try:
                        os.makedirs(dest, exist_ok=True)
                        for src in files:
                            out = os.path.join(dest, os.path.basename(src))
                            if os.path.normcase(os.path.abspath(src)) != os.path.normcase(os.path.abspath(out)):
                                shutil.copyfile(src, out)
                    except OSError as err:
                        raise gh.file_problem(err, 'the Utah textures') from err
                    applied.append(b.name)
                return {'tag': tag, 'textures': len(files), 'builds': applied, 'source': source}
            except OSError as err:
                raise gh.file_problem(err, 'the Utah Mammoth pack') from err
            finally:
                if folder:
                    shutil.rmtree(folder, ignore_errors=True)

        def done(result):
            state = {**result, 'when': time.strftime('%Y-%m-%d %H:%M')}
            c.remember(setup={**(c.prefs.get('setup') or {}), 'utah': state})
            c.changed('setup')
            c.say(f"Utah Mammoth textures applied to {', '.join(result['builds'])}: {result['textures']} textures each"
                  + (f" (hilals' pack {result['tag']})." if result['source'] == 'download' else '.'), 'good')

        def failed(message):
            c.changed('setup')
            c.say(message, 'bad')
        c.job(f'Applying {title}...', work, done, failed, expected=(gh.ReleaseError,))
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
            return self._go()
        top = [f'{name} ({pcinfo.gb(used)})' for name, used in pcinfo.top_memory(4)]
        lines = [text] + ([f"Using the most now: {', '.join(top)}."] if top else [])
        lines.append('Closing what you do not need helps. This app closes nothing.')
        self.ctl.shell.ask('Little memory is free', lines, [('Play anyway', 'play', 'primary'), ('Look again', 'again', 'plain'),
                                                            ('Cancel', 'cancel', 'plain')],
                           {'play': self._go, 'again': self._memory_first}, tone='caution')
        return None

    def _go(self):
        """Start it. The busy flag is held meanwhile, so no build update, save or copy can run at the same moment, and while one
        runs the game is not started: also when it began while a question was open."""
        c = self.ctl
        try:
            with c.working('Starting NHL 24...'):
                self.game.start(self._now())
        except (launch.LaunchError, ValueError, RuntimeError) as err:       # RuntimeError: controller.Busy
            c.changed('app', 'setup')
            return self._refuse(err, 'bad')
        c.say('NHL 24 is starting. Its first picture takes about half a minute.', 'good')
        c.changed('app', 'setup', 'rosters')
        return None
