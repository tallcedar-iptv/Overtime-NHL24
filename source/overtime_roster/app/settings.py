"""The app's remembered choices (settings.json in the app's folder). Use ctl.prefs to read and ctl.remember to write."""
import json
import time

from . import durable, paths


FILE = 'settings.json'
RETRIES = 3
RETRY_PAUSE = 0.05


def load():
    try:
        with open(paths.app_dir(FILE), encoding='utf-8') as f:
            values = json.load(f)
            return values if isinstance(values, dict) else {}
    except (OSError, ValueError):
        return {}


def dumps(values):
    """The file's text (compact: no indent)."""
    return json.dumps(values, separators=(',', ':'))


def save_text(text, path=None):
    """Write already-serialised text whole or not at all, even on a power cut. False when it could not be written.
    Another program (an indexer, an antivirus) may hold the file for a moment: the replace is tried 3 times, 50 ms apart."""
    path = path or paths.app_dir(FILE)
    try:
        with open(path + '.tmp', 'w', encoding='utf-8') as f:
            f.write(text)
        for attempt in range(RETRIES):
            try:
                durable.replace(path + '.tmp', path)
                return True
            except PermissionError:
                if attempt == RETRIES - 1:
                    raise
                time.sleep(RETRY_PAUSE)
    except OSError:
        return False


def save(values):
    """False when the file could not be written."""
    return save_text(dumps(values))
