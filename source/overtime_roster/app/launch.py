"""Playing NHL 24: what the green button in the header says, the checks before the start, starting the current build as its own
launcher does, and what happened when the game closes. The Settings builder owns this module. docs/SETUP.md "Starting the game".

As the builds' launchers do (launcher/Launcher.cs, RunGame): nhl24.exe without arguments, in its own folder. hilals' launcher
adds three environment variables; `build_env` adds the same.

A build without its own `user` folder is never started: on Windows it would use %APPDATA%\\shadPS4, another program's data.
"""
import os
import subprocess
import threading
import time

from .. import hud, perf
from . import builds, emusettings, franchise_backup, pcinfo, procs, render

TEXT = 'Play NHL 24'
EARLY = 20              # seconds: a game that closes sooner did not get to its first picture
HIDE_AFTER = 20         # seconds a living game without a window waits before Overtime hides itself
POLL = 0.2              # seconds between looks at the game while it runs
SEEN = 1.5              # seconds the look at the running programs is good for
FOLLOW = 4              # seconds to wait for the emulator to start itself again
LOG = os.path.join('log', 'shad_log.txt')
CRASHED = {0xC0000005: 'it crashed', 0xC0000409: 'it crashed', 0xC0000374: 'it crashed', 0xC00000FD: 'it crashed',
           0xC000001D: "it uses something this PC's processor does not have", 0xC0000135: 'a DLL it needs is missing',
           0xC000007B: 'one of its DLLs is damaged or the wrong one', 0xC0000142: 'one of its DLLs did not start',
           0xFFFFFFFF: 'it did not find the game files'}


class LaunchError(RuntimeError):
    """The game was not started; the text is for the player."""


def perf_settings(prefs):
    """The overlay's settings as the app keeps them, with its on / off."""
    return {'on': True, 'view': 'off', 'fps': True, **(prefs.get('perf') or {})}


def vram_gc(prefs):
    """The memory fix's switch (hajdeo-vram, the Tallcedar-native build): on unless the player turned it off."""
    return (prefs.get('setup') or {}).get('vram_gc', True) is not False


def hide_while_playing(prefs):
    """Hide Overtime's window while the game runs: on unless the player turned it off."""
    return (prefs.get('setup') or {}).get('hide_play', True) is not False


def build_env(build, cfg, prefs):
    """{variable: text, or None to take it out}: what is added to the environment of this build."""
    out = {}
    if build.id in ('hilals', builds.VRAM):
        if not emusettings.get_reshade(cfg):
            out['DISABLE_VK_LAYER_reshade_1'] = '1'         # ReShade's own switch: never on top of the built-in sharpening
        out['NHLPORT_FORCE_ANISO'] = '16' if emusettings.get_aniso(cfg) else '0'
        out['NHLPORT_LOD_BIAS'] = f'{emusettings.get_lod(cfg):.2f}'
    if build.id == builds.VRAM:
        out['NHLPORT_VRAM_GC'] = '1' if vram_gc(prefs) else '0'
    out.update(render.env(build, prefs))
    settings = perf_settings(prefs)
    if settings['on']:
        out.update(perf.launch_env(settings))
    return out


def problems(build):
    """[{text, tone, stop}]: what is wrong with this build's files, worst first. stop: it must not be started."""
    out = []

    def add(text, stop=False, tone='caution'):
        out.append({'text': text, 'tone': 'bad' if stop else tone, 'stop': stop})
    if not os.path.isfile(build.exe):
        add('nhl24.exe is not there any more.', True)
    if not os.path.isdir(build.user_dir):
        add(f'{build.name} has no "user" folder beside nhl24.exe. Without it the build would use the settings and saves of your '
            'other shadPS4 games, so it is not started. Put the folder back from the download.', True)
    elif not build.eboot:
        add('It has no game yet. Set it up below.' if build.id == builds.VRAM else
            'The game files (eboot.bin) were not found. Press Find game and pick the folder they are in.', True)
    missing = builds.missing_files(build)
    dlls = [n for n in missing if n != builds.DLSS_FILE]
    if dlls:
        add(f"Missing beside nhl24.exe: {', '.join(dlls)}. Unpack the build's download again.", True)
    if builds.DLSS_FILE in missing:
        add(f'{builds.DLSS_FILE} is missing beside nhl24.exe, so DLSS does not work.')
    if build.eboot:
        title = builds.game_info(build.eboot)['title']
        if title and title not in builds.TITLES:
            add(f'The game folder holds {title}, not NHL 24 (CUSA37933 or CUSA37934).', True)
    own = emusettings.own_file(build)
    if own:
        add(f'{os.path.basename(own)} in user\\{emusettings.OWN_FILE} has settings of its own. They win over the ones on this page.')
    return out


def memory_note(mem):
    """(text, is it low) about free RAM, ('', False) when it is not known."""
    if not mem:
        return '', False
    if mem['commit_free'] < pcinfo.GAME_TAKES:
        return (f"Windows can give programs only {pcinfo.gb(mem['commit_free'])} more memory and NHL 24 takes "
                f"{pcinfo.gb(pcinfo.GAME_TAKES)} at its start, so it may not start."), True
    if mem['free'] < pcinfo.LOW:
        return f"Only {pcinfo.gb(mem['free'])} of {pcinfo.gb(mem['total'])} RAM is free. NHL 24 runs better with more.", True
    return f"{pcinfo.gb(mem['free'])} of {pcinfo.gb(mem['total'])} RAM is free.", False


def in_words(code, seconds):
    """Why the game closed, in a sentence, or '' when it closed as it should."""
    code &= 0xFFFFFFFF
    lasted = f'{seconds:.0f} seconds' if seconds < 90 else f'{seconds / 60:.0f} minutes'
    if code:
        why = CRASHED.get(code, 'it stopped with an error')
        shown = f'0x{code:08X}' if code > 0xFFFF else code
        return f'NHL 24 closed after {lasted}: {why} (code {shown}).'
    if seconds < EARLY:
        return f'NHL 24 closed {lasted} after its start, before its first picture, and did not say why.'
    return ''


class Game:
    """The one game this app may have started. The Settings part keeps it (ctl.parts['setup'].game)."""

    def __init__(self, ctl):
        self.ctl = ctl
        self.lock = threading.Lock()
        self.starting = False
        self.proc = None
        self.build = None           # the one this app started
        self.thread = None          # waits for the game's end (tests wait for it)
        self.hidden = False         # we hid the app's window for this game
        self._seen = (0.0, False)

    def ours(self):
        return self.starting or self.build is not None

    def running(self, fresh=False):
        """Is NHL 24 running, whoever started it? Looked up at most every SEEN seconds. Unknown counts as no here; every write
        and every start asks Windows itself."""
        if self.ours():
            return True
        when, was = self._seen
        if fresh or time.monotonic() - when > SEEN:
            try:
                was = procs.game_running()
            except OSError:
                was = False
            self._seen = (time.monotonic(), was)
        return was

    def start(self, build):
        """Start the build. LaunchError when it cannot be, or when a game already runs."""
        with self.lock:
            if self.ours():
                raise LaunchError('NHL 24 is already starting or running.')
            self.starting = True
        try:
            try:
                if procs.game_running():
                    raise LaunchError('NHL 24 is already running.')
            except OSError:
                raise LaunchError('Windows did not say whether NHL 24 is already running, so it was not started.') from None
            stop = next((p['text'] for p in problems(build) if p['stop']), None)
            if stop:
                raise LaunchError(stop)
            try:
                cfg = emusettings.read(build)
            except ValueError as err:
                raise LaunchError(str(err)) from None
            env = procs.clean_environment()
            for name, value in build_env(build, cfg, self.ctl.prefs).items():
                if value is None:
                    env.pop(name, None)
                else:
                    env[name] = value
            copied, problem = [], ''
            try:
                copied, problem = franchise_backup.before_play(build)
            except Exception as err:  # noqa: BLE001 (a copy must never stop the game)
                problem = f'Franchise copies were not made: {err}'
            if copied:
                self.ctl.host.log(f"Franchise copied before the game starts: {', '.join(copied)}.")
            if problem:
                self.ctl.host.log(problem)
                self.ctl.toast(problem, 'caution')
            begun = time.time()
            try:
                proc = subprocess.Popen([build.exe], cwd=build.root, env=env)
            except OSError as err:
                raise LaunchError(f'Windows did not start nhl24.exe: {err.strerror or err}. An antivirus program may be '
                                  'holding it.') from None
            self.proc, self.build = proc, build
        finally:
            self.starting = False
        self.ctl.host.log(f'Started {build.name} (process {proc.pid}).')
        self._watch(proc.pid, build, cfg)
        self.thread = threading.Thread(target=self._wait, args=(proc, build, cfg, begun), daemon=True, name='game')
        self.thread.start()
        return proc.pid

    def _watch(self, pid, build, cfg):
        """The F9 overlay. The game never waits for it, and runs without it."""
        settings = perf_settings(self.ctl.prefs)
        if not settings['on'] or not perf.available():
            return
        settings['target_fps'] = cfg.get('GPU', {}).get('vblank_frequency', 60) if 'fps' in emusettings.needs(build) else 60
        try:
            if not perf.start(pid, build.id, build.user_dir, settings, self._view):
                self.ctl.host.log(f"The F9 overlay did not start: {perf.status()['error']}")
        except Exception as err:  # noqa: BLE001 (a fault in the overlay must not look like one in the game)
            self.ctl.host.log(f'The F9 overlay did not start: {err}')

    def _view(self, view):
        """F9 changed the view: the next game starts with it."""
        kept = self.ctl.prefs.get('perf') or {}
        if kept.get('view') != view:
            self.ctl.remember(perf={**kept, 'view': view})
            self.ctl.changed('setup')

    def _again(self, old):
        """The process number of a game the emulator started in its place, or None."""
        end = time.monotonic() + FOLLOW
        while time.monotonic() < end:
            try:
                pids = [p for p in procs.game_pids() if p != old]
            except OSError:
                return None
            if pids:
                return pids[0]
            time.sleep(.4)
        return None

    def _maybe_hide(self, begun, alive):
        """Hide Overtime once the game's own window is there, or after HIDE_AFTER seconds of a living process."""
        if self.hidden or not alive or not hide_while_playing(self.ctl.prefs):
            return
        try:
            rect = hud.game_rect()
        except Exception:  # noqa: BLE001 (a window check error must not end the wait or lose the end message)
            rect = None
        if rect is None and time.time() - begun < HIDE_AFTER:
            return
        self.hidden = True
        try:
            self.ctl.hide_app()
        except Exception as err:  # noqa: BLE001 (a window that cannot hide must not stop the game)
            self.hidden = False
            self.ctl.host.log(f'Overtime could not hide itself: {err}')

    def _show(self):
        """Show Overtime again after it hid itself. Safe to call more than once."""
        if not self.hidden:
            return
        self.hidden = False
        try:
            self.ctl.show_app()
        except Exception as err:  # noqa: BLE001 (the game is over; the end message still comes)
            self.ctl.host.log(f'Overtime could not come back: {err}')

    def _wait(self, proc, build, cfg, begun):
        try:
            while True:
                code = proc.poll()
                if code is not None:
                    break
                self._maybe_hide(begun, True)
                try:
                    code = proc.wait(timeout=POLL)
                    break
                except subprocess.TimeoutExpired:
                    continue
            seconds = time.time() - begun
            pid = proc.pid
            while (new := self._again(pid)):
                code, pid = 0, new              # a process this app did not start: its exit code is not known
                self._watch(pid, build, cfg)
                while self._alive(pid):
                    self._maybe_hide(begun, True)
                    time.sleep(POLL)
                seconds = time.time() - begun
        except Exception as err:  # noqa: BLE001 (a broken wait must not leave the app hidden or stuck)
            self.ctl.host.log(f'The wait for the game stopped: {err}')
            return
        finally:
            self._show()
            self._seen = (time.monotonic(), False)
            self.proc = self.build = None
        self._ended(build, code, seconds, begun)

    @staticmethod
    def _alive(pid):
        try:
            return pid in procs.game_pids()
        except OSError:
            return True

    def _ended(self, build, code, seconds, begun):
        c = self.ctl
        text = in_words(code, seconds)
        c.host.log(text or f'NHL 24 closed after {seconds / 60:.0f} minutes.')
        if not text:
            c.say('NHL 24 closed.', 'good')
            self._session()
        else:
            path = os.path.join(build.user_dir, LOG)
            try:
                fresh = os.path.getmtime(path) >= begun - 2
            except OSError:
                fresh = False
            c.say(text, 'bad')
            buttons, answers = [('Open the log', 'log', 'primary')] if fresh else [], {'log': lambda: c.host.open_path(path)}
            helper = c.parts.get('assistant')
            if helper is not None and helper.helper_ready():        # only once the TallCedar terminal was set up
                buttons.append(('Ask why', 'why', 'plain'))
                answers['why'] = lambda: helper.ask_crash(build, text, path if fresh else '')
            c.shell.ask('NHL 24 closed by itself', [text, "The end of the game's log usually says why." if fresh else
                                                    'The game wrote no log this time.'],
                        buttons + [('OK', 'ok', 'plain')], answers, tone='bad')
        c.changed('app', 'setup', 'rosters', 'save')

    def _session(self):
        """What the overlay's session log says about the game that just ended, in the Details drawer."""
        try:
            path = perf.status()['log']
            if path and os.path.isfile(path):
                self.ctl.host.log(perf.summarise(path)['text'])
        except Exception:  # noqa: BLE001 (a summary that fails is no summary)
            pass


def play_state(ctl):
    """{can, text, why, running}: the header's button."""
    game, build = ctl.parts['setup'].game, ctl.builds.current
    if game.running():
        starting = game.starting
        return {'can': False, 'text': 'Starting' if starting else 'NHL 24 is running', 'why': 'NHL 24 is running.', 'running': True}
    if build is None:
        why = 'No NHL 24 build was found on this PC.'
    else:
        why = next((p['text'] for p in problems(build) if p['stop']), '')
    if why or ctl.busy:
        return {'can': False, 'text': TEXT, 'why': why or f'Wait for this to finish first: {ctl.busy}', 'running': False}
    return {'can': True, 'text': TEXT, 'why': f'Start NHL 24 with {build.name}', 'running': False}
