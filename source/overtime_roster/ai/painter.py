"""The player's own picture service: its address and model in a file, its key with Windows (secret.py), and how many pictures today.
Used by the Assistant window and by makers.paint. No network code here."""
import datetime
import json
import os
import re
import urllib.parse

from ..app import paths, suite_common
from . import secret

A_DAY = 20
CONFIG = 'picture_ai.json'


def painter():
    """{'url', 'model', 'day', 'used'} the player set, or {}."""
    try:
        with open(paths.app_path(CONFIG), encoding='utf-8') as f:
            c = json.load(f)
        return c if isinstance(c, dict) and isinstance(c.get('url'), str) and isinstance(c.get('model'), str) else {}
    except (OSError, ValueError):
        return {}


def check_address(url):
    u = urllib.parse.urlsplit(url)
    if u.username or u.password or not u.hostname or not (u.scheme == 'https' or u.scheme == 'http' and u.hostname in ('localhost', '127.0.0.1')):
        raise ValueError('Give the full address of the picture service. It starts with https://')
    return url


def set_painter(url, model, key):
    check_address(url)
    if not re.fullmatch(r'[\w./:@-]{1,120}', model):
        raise ValueError('Give the name of the model as the service writes it.')
    if key and not re.fullmatch(r'[\x21-\x7e]{8,%d}' % secret.LONGEST, key):
        raise ValueError('That does not look like a key.')
    old = painter()
    if not key and (not secret.load() or old.get('url') != url):       # a kept key never goes to another address
        raise ValueError('Give the key the service gave you.')
    if key:
        secret.save(key)
    _write_painter({**old, 'url': url, 'model': model})


def _write_painter(config):
    paths.app_home()
    suite_common.write_atomic(paths.app_path(CONFIG), json.dumps(config, indent=1).encode())


def forget_painter():
    secret.forget()
    try:
        os.remove(paths.app_path(CONFIG))
    except FileNotFoundError:
        pass


def _used(config):
    return config.get('used', 0) if config.get('day') == datetime.date.today().isoformat() and isinstance(config.get('used'), int) else 0
