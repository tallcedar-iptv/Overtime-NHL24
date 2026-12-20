"""The overlay's thread: reads the figures once a second, keeps the panel on the game's window, and listens for the key while
the game is in front. It ends by itself when the game's process does."""
import collections
import threading
import time

from . import native, panel, sampler, sessionlog

VIEWS = ('off', 'compact', 'detailed')
CORNERS = ('top-right', 'top-left', 'bottom-right', 'bottom-left')
DEFAULTS = {
    'key': 'F9',                # F1 to F12
    'view': 'off',              # what shows at the start
    'corner': 'top-right',
    'size': 1.0,                # 0.5 to 3, times the size that fits the game's window
    'target_fps': 60,           # what FPS is judged against
    'fps': True,                # launch_env() turns the emulator's frame log on
    'log': True,                # the session log
    'log_dir': None,            # None: logs/perf in the app's folder
    'only_in_front': True,      # hide the panel while another window is in front
}
EVERY = 1.0
HOTKEY = 1


def clean(settings):
    """The settings with defaults for what is missing or makes no sense."""
    out = dict(DEFAULTS)
    for key, value in (settings or {}).items():
        if key in out:
            out[key] = value
    out['key'] = str(out['key']).upper().strip()
    if out['key'] not in {f'F{n}' for n in range(1, 13)}:
        out['key'] = DEFAULTS['key']
    if out['view'] not in VIEWS:
        out['view'] = 'off'
    if out['corner'] not in CORNERS:
        out['corner'] = DEFAULTS['corner']
    for key, low, high in (('size', .5, 3), ('target_fps', 20, 500)):
        try:
            out[key] = min(high, max(low, float(out[key])))
        except (TypeError, ValueError):
            out[key] = DEFAULTS[key]
    return out


def place(rect, w, h, corner, gap):
    """Where the panel goes: in a corner of the game's picture (left, top, width, height)."""
    left, top, width, height = rect
    x = left + width - w - gap if 'right' in corner else left + gap
    y = top + height - h - gap if 'bottom' in corner else top + gap
    return int(x), int(y)


def scale_for(rect, dpi, size):
    """1 on a 1080-line picture, larger on a larger one, readable on a small window of a sharp screen, and never so large
    that the detailed view covers more than 45% of the picture's width."""
    scale = max(rect[3] / 1080, dpi / 96 * .8) * size
    return round(max(.6, min(scale, rect[2] * .45 / panel.WIDE)), 2)


class Overlay:
    def __init__(self, pid, build, user_dir, settings=None, on_view=None):
        self.pid, self.build, self.user_dir = int(pid), build, user_dir
        self.settings = clean(settings)
        self.on_view = on_view                      # on_view('compact') after the key changed the view, on the overlay's thread
        self.view = self.settings['view']
        self.error = self.ended = self.key_problem = ''
        self.last, self.log_path = None, None
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._thread = self._tid = None
        self._surface = self._at = self._scale = None
        self._hwnd = 0
        self._front = self._moved = self._key_on = False
        self._history = collections.deque(maxlen=60)

    # ---- from any thread
    def start(self):
        self._thread = threading.Thread(target=self._run, name='perf-overlay', daemon=True)
        self._thread.start()
        self._ready.wait(5)
        return not self.error

    def stop(self, timeout=5):
        self._stop.set()
        if self._tid:
            native.wake(self._tid)
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout)

    @property
    def running(self):
        return bool(self._thread and self._thread.is_alive())

    # ---- the overlay's thread
    def _run(self):
        source = log = events = None
        try:
            native.real_pixels()
            self._tid = native.thread_id()
            source = sampler.Sampler(self.pid, self.user_dir, self.settings['target_fps'])
            if self.settings['log']:
                log = sessionlog.SessionLog(self.build, self.settings['log_dir'])
                self.log_path = log.path
            self._vk = 0x6F + int(self.settings['key'][1:])
            events = native.WindowEvents(self.pid, self._event)
            self._look_front()
            self._ready.set()
            self._loop(source, log)
        except Exception as e:                      # a broken overlay must never take the app or the game with it
            self.error = f'{type(e).__name__}: {e}'
        finally:
            self._ready.set()
            for end in (lambda: self._key(False), events and events.close, self._drop, log and log.close, source and source.close):
                try:
                    if end:
                        end()
                except Exception as e:
                    self.error = self.error or f'{type(e).__name__}: {e}'

    def _event(self, event, _hwnd):
        """Only notes: the work happens once in the loop, however many events came."""
        if event == native.EVENT_FOREGROUND:
            self._front = None
        self._moved = True

    def _loop(self, source, log):
        due = time.monotonic()
        while not self._stop.is_set():
            if native.wait(source.process.handle, due - time.monotonic()):
                self.ended = 'the game ended'
                return
            for _ in native.pump():
                self._next_view()
            now = time.monotonic()
            if now >= due:
                due = max(due + EVERY, now + EVERY / 2)
                self._front = None                  # looked at again, in case an event was missed
                self._look_front()
                self.last = source.sample()
                self._history.append(self.last['fps'])
                if log:
                    log.add(self.last)
                self._show(paint=True)
            elif self._moved:
                self._look_front()
                self._show(paint=False)
            self._moved = False

    def _look_front(self):
        if self._front is None or not self._key_on:
            self._front = native.foreground_pid() == self.pid
            self._key(self._front)

    def _key(self, on):
        """The key is ours only while the game is in front: everywhere else it keeps its usual meaning."""
        if on and not self._key_on:
            self._key_on = native.register_hotkey(HOTKEY, self._vk)
            self.key_problem = '' if self._key_on else f'Another program uses {self.settings["key"]}.'
        elif not on and self._key_on:
            native.unregister_hotkey(HOTKEY)
            self._key_on = False

    def _next_view(self):
        if native.foreground_pid() != self.pid:     # pressed just as the game went to the back
            return
        self.view = VIEWS[(VIEWS.index(self.view) + 1) % len(VIEWS)]
        self._show(paint=True)
        if self.on_view:
            self.on_view(self.view)

    def _drop(self):
        if self._surface:
            self._surface.close()
        self._surface = self._at = None

    def _show(self, paint):
        rect = None
        if self.view != 'off' and self.last and (self._front or not self.settings['only_in_front']):
            rect = native.client_rect(self._hwnd)
            if not rect:
                self._hwnd = native.main_window(self.pid)
                rect = native.client_rect(self._hwnd)
        if not rect:
            if self.view == 'off':
                self._drop()                        # off costs no window and no picture
            elif self._surface:
                self._surface.hide()
            return
        scale = scale_for(rect, native.window_dpi(self._hwnd), self.settings['size'])
        look = panel.Panel(scale, self.settings['key'])
        if scale != self._scale:
            self._drop()                            # the fonts belong to one size
            self._scale = scale
        if not self._surface:
            self._surface = native.Surface(8, 8)    # something to measure text with
        fresh = False
        if paint or self._at is None:
            w, h = look.size(self._surface.gfx, self.last, self.view)
            if (w, h) != (self._surface.w, self._surface.h):
                old, self._surface = self._surface, native.Surface(w, h)
                old.close()
            look.draw(self._surface.gfx, self.last, self.view, w, h, self._history)
            fresh = True
        at = place(rect, self._surface.w, self._surface.h, self.settings['corner'], 16 * scale)
        if fresh or not self._surface.visible:
            self._surface.present(*at)
        elif at != self._at:
            self._surface.move(*at)
        self._at = at
