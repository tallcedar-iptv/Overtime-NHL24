"""The performance overlay: FPS, graphics card, processor and memory over NHL 24, switched with F9. See docs/PERF.md.

    env.update(perf.launch_env(settings))           # before nhl24.exe starts
    perf.start(game.pid, 'hajdeo', user_dir, settings)
    ...
    perf.stop()                                     # or nothing: it ends with the game
    perf.summarise(perf.sessions()[0])['text']

It only reads: it never writes into the game's folders and never touches the game's process. Windows only.
"""
import sys
import threading

from .sessionlog import sessions, summarise

__all__ = ['available', 'launch_env', 'start', 'stop', 'status', 'sessions', 'summarise']

_lock = threading.Lock()
_overlay = None


def available():
    return sys.platform == 'win32'


def launch_env(settings=None):
    """The environment variables to add when nhl24.exe starts: they make the emulator write the frame log the FPS comes from.
    {} when the player turned FPS off (`settings['fps']` false)."""
    if (settings or {}).get('fps', True) is False:
        return {}
    return {'NHLPORT_DIAG': '1',            # the emulator's own log: off in both builds unless asked for
            'NHLPORT_DIAG_FRAMES': '1',     # with a row for each frame
            'NHLPORT_DIAG_INTERVAL': '10',  # and the graphics memory every 10 seconds
            'NHLPORT_DIAG_F1_CS': '0'}      # with the log on, F1 saves pictures for bug hunting: without the large dumps


def start(game_pid, build, user_dir, settings=None, on_view=None):
    """Watch the game with this process number. `build`: the build's id, for the log's name. `user_dir`: the `user` folder
    beside that nhl24.exe. `settings`: see overlay.DEFAULTS. `on_view(view)` is called on the overlay's
    thread after the key changed the view. Returns True, or False when it could not start (`status()['error']`).
    A running overlay is stopped first."""
    global _overlay
    if not available():
        return False
    from .overlay import Overlay
    with _lock:
        if _overlay:
            _overlay.stop()
        _overlay = Overlay(game_pid, build, user_dir, settings, on_view)
        return _overlay.start()


def stop():
    """Take the overlay down and finish the session log. Does nothing when none runs."""
    with _lock:
        if _overlay:
            _overlay.stop()


def status():
    """{running, view, error, ended, key_problem, log, reading}: `reading` is the newest one (sampler.py), or None."""
    o = _overlay
    if not o:
        return {'running': False, 'view': 'off', 'error': '', 'ended': '', 'key_problem': '', 'log': None, 'reading': None}
    return {'running': o.running, 'view': o.view, 'error': o.error, 'ended': o.ended, 'key_problem': o.key_problem,
            'log': o.log_path, 'reading': o.last}
