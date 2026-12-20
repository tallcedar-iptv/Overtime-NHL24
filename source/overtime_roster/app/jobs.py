"""Work that takes a while runs in a thread of its own; the window stays responsive."""
import datetime
import os
import threading
import traceback

from .. import APP_NAME, VERSION
from . import paths

LOG_MAX = 2 << 20   # bytes: a longer error.log is moved to error.old.log first
_context = None     # () -> [(label, value, is_folder)]: what the Controller adds to every error-log block
_log_lock = threading.Lock()    # two jobs failing at once: one rotates error.log, each block is written whole
_app_lock = threading.Lock()    # the Details log on disk (app_log)


def set_context(fn):
    """The app's state for the error log (the Controller sets it; None in tests and tools)."""
    global _context
    _context = fn


def log_block(err, step=''):
    """One error-log block per failure (Legacy 0.51.1): the time, the version, the step, the roster, the folders it
    uses (each marked missing when it is gone) and the traceback. Returns the log's path."""
    lines = [f'=== {datetime.datetime.now():%Y-%m-%d %H:%M:%S}  {APP_NAME} {VERSION} ===']
    try:
        context = list(_context()) if _context else []
    except Exception as bad:  # noqa: BLE001 (the block is written all the same)
        context = [('Context', f'not read ({bad})', False)]
    if step:
        context.insert(0, ('Step', step, False))
    for label, value, folder in context:
        if folder:
            value = '(not set)' if not value else value if os.path.isdir(value) else f'{value}  (missing)'
        lines.append(f'{label + ":":<10}{value}')
    lines.append(''.join(traceback.format_exception(type(err), err, err.__traceback__)).rstrip())
    path = paths.app_dir('logs', 'error.log')
    with _log_lock:
        _append(path, '\n'.join(lines) + '\n\n')
    return path


def _append(path, text):
    """Add text to a log file; one past LOG_MAX is moved to <name>.old.log first (the older half). Never raises."""
    try:
        if os.path.getsize(path) > LOG_MAX:
            os.replace(path, path[:-4] + '.old.log')
    except OSError:
        pass
    try:
        with open(path, 'a', encoding='utf-8') as f:
            f.write(text)
    except OSError:
        pass


def app_log(lines, start=False):
    """The Details log on disk too (1.01, plan C2): logs/app.log, rotated like error.log, so the Logs window and a
    report still have it after the app restarts. `start` writes a line with the date and version first."""
    path = paths.app_dir('logs', 'app.log')
    head = [f'--- {APP_NAME} {VERSION} started {datetime.datetime.now():%Y-%m-%d %H:%M:%S}'] if start else []
    text = ''.join(line + '\n' for line in head + list(lines))
    if text:
        with _app_lock:
            _append(path, text)
    return path


def log_unexpected(err, step=''):
    """Keep the details of an unexpected error for a bug report; returns what to tell the user."""
    path = log_block(err, step)
    return f'Something went wrong: {err}. The details were saved to {path}'


def run(work, done=None, failed=None, expected=()):
    """work() in a background thread; then done(result), or failed(message) when it raised. `expected` errors
    are told as they are; anything else is logged first. Every failure gets its block in the error log."""
    def body():
        try:
            result = work()
        except expected as err:
            log_block(err)
            if failed:
                failed(str(err))
            return
        except Exception as err:
            message = log_unexpected(err)
            if failed:
                failed(message)
            return
        if done:
            try:
                done(result)
            except Exception as err:    # a broken result view still leaves a block behind for the bug report
                log_block(err, 'Showing the result')
                raise
    t = threading.Thread(target=body, daemon=True, name='job')
    t.start()
    return t
