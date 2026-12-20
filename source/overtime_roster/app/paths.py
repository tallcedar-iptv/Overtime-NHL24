"""The app's own folder: settings, logs, cache, backups. %LOCALAPPDATA%\\OvertimeNHL24, or OT24_APP_DIR (tests and
development). Nothing is shared with the NHL 19 app, which lives in %APPDATA%\\OvertimeRoster."""
import os

FOLDER = 'OvertimeNHL24'
CACHE = 'cache'         # downloads and pages that can be fetched again
BACKUPS = 'backups'     # roster saves as they were before each Save (save.py)
LOGS = 'logs'


def app_home():
    home = os.environ.get('OT24_APP_DIR')
    if not home:
        base = os.environ.get('LOCALAPPDATA') or os.path.join(os.path.expanduser('~'), 'AppData', 'Local')
        home = os.path.join(base, FOLDER)
    os.makedirs(home, exist_ok=True)
    return home


def app_dir(*parts):
    """A path in the app's folder; its folder is made (a last part with a file ending is a file)."""
    path = os.path.join(app_home(), *parts)
    os.makedirs(os.path.dirname(path) if os.path.splitext(path)[1] else path, exist_ok=True)
    return path
