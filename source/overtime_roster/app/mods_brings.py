"""Which scorebug and gameplay tuner values a package brings, so the player can be asked which ones to keep.
Reads bytes it is given; the package is not trusted.
"""
import re
import xml.etree.ElementTree as ET

from . import suite_scorebug
from .suite_common import SuiteError

TUNER_MAX = 4 * 1024 * 1024         # a real patch file is about 60 KB


def tuner(data):
    """The patches of the package's user\\patches\\nhl24.xml:
    {'patches': [{name, enabled, author, app_ver}], 'values': [{name, value, app_ver}], 'problem': ''}.
    'values' are the single tuner settings ("Tuning: <name> = <value>"); 'patches' are all of them."""
    out = {'patches': [], 'values': [], 'problem': ''}
    bad = 'The gameplay settings in this package could not be read.'
    if len(data) > TUNER_MAX or b'<!DOCTYPE' in data or b'<!ENTITY' in data:
        return {**out, 'problem': bad}
    try:
        found = ET.fromstring(bytes(data)).iter('Metadata')
        for meta in found:
            name, app_ver = str(meta.get('Name') or ''), str(meta.get('AppVer') or '')
            on = str(meta.get('isEnabled') or 'true').lower() == 'true'
            out['patches'].append({'name': name, 'enabled': on, 'author': str(meta.get('Author') or ''),
                                   'app_ver': app_ver})
            m = re.fullmatch(r'Tuning: (.+) = (\S+)', name)
            if m and on:
                out['values'].append({'name': m[1], 'value': m[2], 'app_ver': app_ver})
    except (ET.ParseError, ValueError):
        return {**out, 'problem': bad}
    return out


def scorebug(movie):
    """{style, values, team_colours, text} of a scorebug movie of the package; None when it has no settings block
    (then it is a movie without settings, such as EA's own)."""
    try:
        text = suite_scorebug.read_settings(movie)
        print_ = suite_scorebug.fingerprint(movie)
    except SuiteError:
        return None
    text = text.replace('#NHL24KIT_CFG#', '')
    for info in suite_scorebug.styles():
        bundled = suite_scorebug._bundled_movie(info['id']) if info['id'] in ('espn', 'prime') else None
        if bundled is not None and suite_scorebug.fingerprint(bundled) == print_:
            got = suite_scorebug.from_settings_string(info['id'], text)
            return {'style': info['id'], 'values': got.ordered_values(),
                    'team_colours': [list(c) for c in got.team_colours], 'text': text}
    return {'style': '', 'values': {}, 'team_colours': [], 'text': text}
