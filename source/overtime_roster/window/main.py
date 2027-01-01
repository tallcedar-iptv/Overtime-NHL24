"""Starts the app: a pywebview window when pywebview and Microsoft's WebView2 are there, else (or with --browser) the
local web server opened in the default browser.

The exe (packaging/launcher.py) enters through `entry`, which also answers --selftest and --selftest-window. Nothing at
the start reaches the internet: the only connections are the page's own, to 127.0.0.1."""
import os
import sys
import threading
import webbrowser

from .. import APP_NAME, BRAND, REPO, SUBTITLE, VERSION
from . import startlog, startup, watchdog, webview2
from .server import PREVIEW_PREFIX, QUEUE, WEB, keep_image, start_preview_server

PACKAGE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(PACKAGE, 'assets')
ICON = os.path.join(ASSETS, 'app.ico')
TABS = ('home', 'setup', 'patch', 'roster', 'lines', 'strategy', 'mods', 'suite')   # web/js/main.js
NEEDED = [os.path.join(WEB, *p) for p in (
    ('index.html',), ('css', 'app.css'), ('css', 'tokens.css'), ('css', 'look.css'),
    *(('js', f'{name}.js') for name in ('boot', 'main', 'bridge', 'store', 'lib', 'ui', 'shell', 'home-rules', 'pagemore', 'setup-rules', 'update-rules', 'pad', 'rail', 'savebar', 'logs', 'drafts', 'newjersey', 'jersey-paint', 'jersey-make', 'assistant', 'echo', 'putback', 'terminal')),
    *(('js', 'tabs', f'{name}.js') for name in TABS + ('emusettings', 'setup-builds', 'patch-cards', 'patch-windows', 'roster-dialogs', 'roster-card', 'roster-table',
                                                        'roster-sheets', 'roster-franchise', 'suite-textures', 'suite-texbrowse',
                                                        'suite-centerice',
                                                        'suite-scorebug', 'suite-teams', 'suite-team', 'suite-tuner', 'suite-mods',
                                                        'suite-package', 'suite-jerseys', 'suite-picture', 'jersey-view', 'jersey-studio')),
    *(('css', 'tabs', f'{name}.css') for name in TABS),
    ('vendor', 'react.production.min.js'), ('vendor', 'react-dom.production.min.js'), ('vendor', 'htm.module.js'))]
NEEDED += [os.path.join(ASSETS, 'scorebug', name) for name in (
    'score_clock_espn.gfx', 'score_clock_prime.gfx')]
NEEDED += [os.path.join(ASSETS, 'scorebug', 'preview', *p) for p in (
    ('preview.html',), ('espn.swf',), ('prime.swf',), ('ruffle', 'ruffle.js'),
    ('ruffle', 'core.ruffle.c80159b526e567babaf5.js'),
    ('ruffle', 'core.ruffle.f000070ea72f8ae4fe3a.js'),
    ('ruffle', '72a20ef1c0b8ceb37720.wasm'), ('ruffle', '826bb0938097485a2c9d.wasm'))]
NEEDED.append(os.path.join(ASSETS, 'utah', 'manifest.json'))
BACKGROUND = '#111116'
TITLE_BAR = 0x161111        # the title bar's colour on Windows 11 (#111116 as Windows writes it: blue, green, red)
LARGEST, SHARE, MIN_SIZE = (1760, 1100), (0.9, 0.94), (940, 640)   # the window: most of the screen
WIDTH, HEIGHT = 1080, 780   # at least this where the screen has room
HEADLESS = False            # the windowed exe has no console: browser mode then shows a box to stop it (launcher.py)


TOOLKIT_ERROR = []      # why have_pywebview() last said no (the self-test's report names it)


def have_pywebview():
    """Can the app draw its own window?"""
    try:
        import webview  # noqa: F401
    except Exception as err:  # noqa: BLE001 (an ImportError, or a library that does not load)
        TOOLKIT_ERROR[:] = [repr(err)]
        return False
    return True


def window_icon():
    return ICON if os.path.exists(ICON) else None


def missing_files():
    """The app's own files that are not there (an antivirus or a cleaner removed them from the temporary folder the
    exe unpacks into)."""
    return [p for p in NEEDED if not os.path.exists(p)]


def meta():
    """What the header and the About window show (the page's `meta`)."""
    from ..app import about
    return {'app_name': APP_NAME, 'version': VERSION, 'title': [BRAND, SUBTITLE, VERSION],
            'repo': f'https://github.com/{REPO}', 'credits': [dict(c) for c in about.CREDITS], 'note': about.NOTE,
            'preview_base': PREVIEW_PREFIX, 'gpu': os.environ.get('OT24_GPU') == '1'}


def build(reopen=True):
    """The host, the controller and the page's api. reopen: open the roster opened last time (a job)."""
    from ..app.controller import Controller
    from .api import Api
    from .host import WebHost
    host = WebHost(meta())
    host.keep_image = keep_image
    controller = Controller(host, reopen=reopen)
    return host, controller, Api(controller, host)


def unsaved_edits(ctl):
    """How many applied edits the open roster has that Save has not written, or on how many tabs something is
    typed and not applied (0 without a Controller)."""
    parts = getattr(ctl, 'parts', None) or {}
    save = parts.get('save')
    try:
        return (save.unsaved() or len([p for p in parts.values() if p.drafts()])) if save is not None else 0
    except Exception:  # noqa: BLE001 (a question that cannot be asked must not keep the window open)
        return 0


def closing_guard(ctl, destroy):
    """The window's close button: while a job runs the page asks whether to cut it short, and with unsaved edits it asks
    about them (Shell.ask_unsaved 'close the program'). Save first (after a good save) and Lose them close the window; Cancel keeps it open. Returns the handler for
    pywebview's `closing` event (False keeps the window open)."""
    state = {'go': False}

    def flush():
        try:
            getattr(ctl, 'flush_prefs', lambda: None)()    # the newest settings are on disk before the window goes
        except Exception:  # noqa: BLE001 (closing never fails on this)
            pass

    def go():
        state['go'] = True
        flush()
        threading.Thread(target=destroy, daemon=True, name='close').start()   # not inside the closing event

    def closing():
        if state['go']:
            return True
        busy = getattr(ctl, 'busy', None)
        if busy:
            ctl.shell.ask('Still working', [busy, 'Closing now cuts it short.'],
                          [('Keep it open', 'cancel', 'primary'), ('Close anyway', 'close', 'danger')], {'close': go},
                          tone='caution')
            return False
        if not unsaved_edits(ctl):
            flush()
            return True
        ctl.shell.ask_unsaved('close the program', go=go)
        return False
    closing.go = go        # closes the app at once, without asking again (for a part that already asked)
    return closing


class Quit:
    """How to close the app: the window's destroy, or (browser mode) the process. Set by the mode that is showing the
    app, so a window that failed to start is not the one that gets closed."""

    def __init__(self):
        self.fn = lambda: os._exit(0)
        self.before = None          # called first: the app's ctl.shutdown (os._exit runs no atexit handlers)

    def __call__(self):
        if self.before:
            try:
                self.before()
            except Exception:  # noqa: BLE001 (closing must go on)
                pass
        self.fn()


# --- the two ways to show the app -------------------------------------------------------------------
def browser_because(why):
    """Why the app opens in the browser, where a player finds it: start.log (the windowed exe has no console; players
    send that file), in a start of its own when the window's never began, and the console of a source run. run_browser
    shows it in its box too."""
    print(f'Opening the app in your browser instead: {why}', file=sys.stderr)
    startlog.begin_once(VERSION)
    startlog.note(f'browser: {why}')


def run_browser(host, api, port=0, open_browser=True, ready=None, quit=None, why=None):
    from .server import AppServer
    startup.close_splash()
    server = AppServer(api, host, port)
    host.meta['preview_base'] = PREVIEW_PREFIX
    url = server.url
    print(f'{APP_NAME} {VERSION} is running at {url}'.encode('ascii', 'replace').decode(), flush=True)
    if ready:
        ready(server)
    if open_browser:
        threading.Timer(0.3, webbrowser.open, (url,)).start()
    ctl = getattr(api, '_c', None)
    if quit is not None:
        quit.fn = lambda: os._exit(0)
        quit.before = ctl.shutdown if ctl is not None else None
    if ctl is not None:
        ctl.hide_app = lambda: None
        ctl.show_app = lambda: None
        ctl.windowed = False
    if ctl is not None and quit is not None:
        ctl.close_app = quit
    if HEADLESS:        # no console to press Ctrl+C in: a box is the way to stop
        server.serve_background()
        webview2.message(APP_NAME, f'{APP_NAME} is open in your browser:\n{url}\n\n'
                                   + (f'Why not a window of its own: {why}\n\n' if why else '')
                                   + 'Keep this box open while you use it. Press OK to close the app.', info=True)
        server.shutdown()
        server.server_close()
        if ctl is not None:
            ctl.shutdown()
        return 0
    print('Keep this window open while you use the app; press Ctrl+C to stop.', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if ctl is not None:
            ctl.shutdown()
    return 0


def dark_title_bar(window):
    """Windows: a dark title bar in the colour of the page (Windows 10 takes the dark mode only)."""
    if os.name != 'nt':
        return
    try:
        import ctypes
        hwnd = window.native.Handle.ToInt64()
        dwm = ctypes.windll.dwmapi
        on = ctypes.c_int(1)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(on), ctypes.sizeof(on))          # dark mode
        colour = ctypes.c_int(TITLE_BAR)
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(colour), ctypes.sizeof(colour))  # caption colour (Windows 11)
    except Exception:  # noqa: BLE001
        pass


def fit(area):
    """(x, y, width, height) of the screen's free area (no taskbar) -> the window's (width, height, x, y): 90 % x
    94 % of it, centred, at most 1760 x 1100, at least 1080 x 780 where that fits and never under 940 x 640
    (a 1366 x 768 screen gets 1229 x 720)."""
    ax, ay, aw, ah = area
    w = min(LARGEST[0], max(min(WIDTH, aw), int(aw * SHARE[0])))
    h = min(LARGEST[1], max(min(HEIGHT, ah), int(ah * SHARE[1])))
    w, h = max(w, MIN_SIZE[0]), max(h, MIN_SIZE[1])
    return w, h, ax + max(0, (aw - w) // 2), ay + max(0, (ah - h) // 2)


def work_area(webview):
    """The main screen's free area in the window's units (Windows: its WorkingArea; elsewhere the screen less 80)."""
    screens = list(webview.screens)
    screen = next((s for s in screens if s.x == 0 and s.y == 0), screens[0])
    frame = getattr(screen, 'frame', None)
    try:
        return int(frame.X), int(frame.Y), int(frame.Width), int(frame.Height)
    except AttributeError:
        return int(screen.x), int(screen.y), int(screen.width), int(screen.height) - 80


def window_box(webview):
    try:
        return fit(work_area(webview))
    except Exception:  # noqa: BLE001 (no screen to measure: the old size)
        return 1400, 880, None, None


def picker(window):
    """host.picker for the window: Windows' folder or file picker."""
    def pick(folder, start, kinds):
        import webview
        mode = webview.FileDialog.FOLDER if folder else webview.FileDialog.OPEN
        start = start if start and os.path.isdir(start) else os.path.expanduser('~')
        try:
            picked = window.create_file_dialog(mode, directory=start, file_types=tuple(kinds or ()))
        except ValueError:      # a file type pywebview does not take: ask without
            picked = window.create_file_dialog(mode, directory=start)
        if not picked:
            return ''
        return picked if isinstance(picked, str) else picked[0]
    return pick


def roomy_server():
    """pywebview's local server (wsgiref's WSGIServer) listens with Python's queue of 5 connections; the page asks for
    more files at once, Windows refuses what does not fit and the window stays blank."""
    from wsgiref.simple_server import WSGIServer
    WSGIServer.request_queue_size = QUEUE


WEB_TYPES = {'.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css',
             '.png': 'image/png', '.svg': 'image/svg+xml', '.woff2': 'font/woff2', '.json': 'application/json',
             '.wasm': 'application/wasm', '.swf': 'application/x-shockwave-flash'}


def web_types():
    """pywebview's server names each file's type from `mimetypes`, which reads the Windows registry, where another
    program can have changed it. A browser refuses a module of another type and the window stays empty."""
    import mimetypes
    for ending, kind in WEB_TYPES.items():
        said = mimetypes.guess_type('file' + ending)[0]
        if said != kind:
            if said:
                startlog.note(f'this PC says {ending} files are {said}: using {kind}')
            mimetypes.add_type(kind, ending)


def run_window(host, api, quit=None, ctl=None):
    import webview
    startlog.begin(VERSION)
    roomy_server()
    web_types()
    # The page is flat UI: software drawing keeps it alive when a screen grabber (Snipping Tool, Win+Shift+S, OBS) or a
    # GPU reset takes the window's GPU surface away, which left it black or empty until a restart. OT24_GPU=1 undoes it.
    if os.environ.get('OT24_GPU') != '1':
        flags = os.environ.get('WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS', '')
        if '--disable-gpu' not in flags:
            os.environ['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] = (flags + ' --disable-gpu').strip()
    preview_server = start_preview_server()
    host.meta['preview_base'] = preview_server.url
    width, height, x, y = window_box(webview)
    window = webview.create_window(f'{APP_NAME} {VERSION}', os.path.join(WEB, 'index.html'), js_api=api,
                                   width=width, height=height, x=x, y=y, min_size=MIN_SIZE,
                                   background_color=BACKGROUND, text_select=False)
    host.picker = picker(window)

    def send(text):
        window.evaluate_js(f'window.OT && window.OT.receive({text})')
    host.add_transport(send)
    dog = watchdog.Watchdog(window)
    api.way_out = dog.to_browser

    def shown():
        startup.mark('window shown')
        startup.close_splash()
        dark_title_bar(window)

    def loaded():
        startup.mark('page loaded')
        startup.write()
        startlog.note('page loaded')
    window.events.shown += shown
    window.events.loaded += loaded
    closing = closing_guard(ctl, window.destroy)
    window.events.closing += closing
    if ctl is not None:
        ctl.close_app = closing.go
        ctl.hide_app = window.hide
        ctl.show_app = window.show
        ctl.windowed = True
    if quit is not None:
        quit.fn = window.destroy
    dog.start()
    webview.start(http_server=True, private_mode=True, storage_path=watchdog.browser_folder(),
                  debug=os.environ.get('OT24_DEVTOOLS') == '1', icon=window_icon())
    if ctl is not None:
        ctl.shutdown()
    if dog.outcome == 'browser':
        host.remove_transport(send)
        return run_browser(host, api, quit=quit, why=dog.reason)
    return 0


def main(browser=False, port=0, open_browser=True):
    if missing_files():
        startup.close_splash()
        webview2.message(APP_NAME, 'Some of the app\'s own files are missing (an antivirus or a cleaner may have '
                                   'removed them). Download the app again.')
        return 1
    host, controller, api = build()
    startup.mark('app built')
    quit = Quit()
    why = None
    if not browser:
        why = ('pywebview is not installed (install it with "pip install pywebview" for a window of its own)'
               if not have_pywebview() else webview2.why_not())
    if browser or why:
        if why:
            browser_because(why)
        return run_browser(host, api, port, open_browser, quit=quit, why=why)
    try:
        return run_window(host, api, quit=quit, ctl=controller)
    except Exception as err:  # noqa: BLE001 (a broken WebView2: the browser still works)
        from ..app import jobs
        jobs.log_unexpected(err)
        why = f'the window could not start ({err})'
        browser_because(why)
        return run_browser(host, api, port, open_browser, quit=quit, why=why)


def leave(code):
    """End the exe's process now. The app has written everything by then (ctl.shutdown). Python's own way out also unloads
    .NET (pythonnet's atexit handler), which can hang: the window was gone, but the process stayed and kept the exe locked, so
    an update could not replace it."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.flush()
        except (AttributeError, OSError, ValueError):
            pass
    os._exit(code or 0)


# --- the exe's own switches -------------------------------------------------------------------------
def _report(lines, name):
    """Print, or (the windowed exe has nowhere to print) write to %LOCALAPPDATA%\\OvertimeNHL24\\logs\\<name>."""
    text = '\n'.join(lines) + '\n'
    if not HEADLESS and sys.stdout is not None:
        sys.stdout.write(text)
        sys.stdout.flush()
    try:
        from ..app import paths
        with open(paths.app_dir('logs', name), 'w', encoding='utf-8') as f:
            f.write(text)
    except OSError:
        pass


def _short(path):
    try:
        return os.path.relpath(path, PACKAGE)
    except ValueError:      # another drive
        return path


def selftest():
    """--selftest: the modules import and the page's files are there. 0 when all is well, 1 otherwise."""
    import importlib
    lines, bad = [f'{APP_NAME} {VERSION} selftest  frozen={bool(getattr(sys, "frozen", False))}'], 0
    modules = ['overtime_roster.app.controller', 'overtime_roster.window.api', 'overtime_roster.window.host',
               'overtime_roster.window.server', 'nhl24_core', 'nhl24_core.overall',
               'overtime_roster.app.tuner']      # imported only when its page is opened
    if getattr(sys, 'frozen', False) or have_pywebview():
        modules.append('webview')
    for name in modules:
        try:
            importlib.import_module(name)
            lines.append(f'ok    import {name}')
        except Exception as err:  # noqa: BLE001
            bad += 1
            lines.append(f'FAIL  import {name}: {err}')
    try:    # every tab's part (app/registry.py imports them when the controller starts)
        from ..app import registry
        lines.append(f'ok    parts {len(registry.part_classes())}, calls {len(registry.calls())}')
    except Exception as err:  # noqa: BLE001
        bad += 1
        lines.append(f'FAIL  parts: {err}')
    for path in NEEDED:
        ok = os.path.isfile(path)
        bad += not ok
        lines.append(f'{"ok  " if ok else "FAIL"}  file {_short(path)}')
    try:
        from ..app import utah_bundle
        got = utah_bundle.entries(verify_hashes=False)
        lines.append(f'ok    Utah bundle: {len(got)} textures')
    except Exception as err:  # noqa: BLE001
        bad += 1
        lines.append(f'FAIL  Utah bundle: {err}')
    lines.append(f'info  icon {"present" if os.path.isfile(ICON) else "missing"}; '
                 f'window: {webview2.why_not() or "can be drawn"}')
    try:    # Mozilla's list of certificates is in the exe: a PC without the newest roots still reaches GitHub
        from ..app import net
        ok = net.certifi_loaded() or not getattr(sys, 'frozen', False)
        bad += not ok
        lines.append(f'{"ok  " if ok else "FAIL"}  certificates: Windows' + (' + certifi' if net.certifi_loaded() else ' only'))
    except Exception as err:  # noqa: BLE001
        bad += 1
        lines.append(f'FAIL  certificates: {err}')
    lines.append('PASS' if not bad else f'FAIL ({bad})')
    _report(lines, 'selftest.txt')
    return 0 if not bad else 1


def selftest_window(timeout=120.0):
    """--selftest-window: the app's real window starts, hidden, and the page loads and draws its data, as at a
    player's start. 0 then; 1 when the toolkit is not there, the window did not start, or the page was not up within
    `timeout` seconds. For a build's smoke run."""
    lines = [f'{APP_NAME} {VERSION} selftest-window  frozen={bool(getattr(sys, "frozen", False))}']
    ok = False
    if not have_pywebview():
        lines.append('FAIL  the window toolkit is not there (pywebview)'
                     + (f': {TOOLKIT_ERROR[0]}' if TOOLKIT_ERROR else ''))
    else:
        try:
            import webview
            roomy_server()
            web_types()
            host, _controller, api = build(reopen=False)
            preview_server = start_preview_server()
            host.meta['preview_base'] = preview_server.url
            window = webview.create_window(f'{APP_NAME} {VERSION}', os.path.join(WEB, 'index.html'), js_api=api,
                                           width=WIDTH, height=HEIGHT, hidden=True, background_color=BACKGROUND)
            host.add_transport(lambda text: window.evaluate_js(f'window.OT && window.OT.receive({text})'))
            seen = {}

            def watch():
                seen['up'] = startlog.page_up.wait(timeout)
                window.destroy()
            webview.start(watch, http_server=True, private_mode=True, storage_path=watchdog.browser_folder())
            ok = bool(seen.get('up'))
            lines.append('ok    the window started and the page drew its data' if ok else
                         f'FAIL  the page was not up within {timeout:.0f} s'
                         + (' (it asked for its data)' if startlog.ready_called.is_set() else ' (it never asked)'))
        except Exception as err:  # noqa: BLE001
            lines.append(f'FAIL  the window did not start: {err!r}')
    left = sorted(t.name for t in threading.enumerate() if t is not threading.current_thread() and not t.daemon)
    if left:        # Python waits for these before the process ends
        lines.append('info  threads still running: ' + ', '.join(left))
    lines.append('PASS' if ok else 'FAIL')
    _report(lines, 'selftest-window.txt')
    return 0 if ok else 1


def entry(argv=None):
    """The exe's entry: --selftest, --selftest-window, --bridge, or the app (`python -m overtime_roster` arguments)."""
    argv = sys.argv[1:] if argv is None else list(argv)
    if any(a in argv for a in ('--selftest', '--selftest-window', '--bridge')):
        startup.close_splash()          # no window comes: the splash goes now
    if '--bridge' in argv:              # an agent's helper over standard input and output: ai/mcp.py, docs/DRAFTS.md
        from ..ai import mcp
        return mcp.main()
    if '--selftest-window' in argv:
        return selftest_window()
    if '--selftest' in argv:
        return selftest()
    from ..__main__ import main as app
    return app(argv)
