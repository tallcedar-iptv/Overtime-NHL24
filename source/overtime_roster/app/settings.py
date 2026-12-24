"""The app's remembered choices (settings.json in the app's folder). Use ctl.prefs to read and ctl.remember to write."""
import json

from . import durable, paths


FILE = 'settings.json'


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
    """Write already-serialised text whole or not at all, even on a power cut. False when it could not be written."""
    path = path or paths.app_dir(FILE)
    try:
        with open(path + '.tmp', 'w', encoding='utf-8') as f:
            f.write(text)
        durable.replace(path + '.tmp', path)
        return True
    except OSError:
        return False


def save(values):
    """False when the file could not be written."""
    return save_text(dumps(values))
