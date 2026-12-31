"""Tuning drafts, the first kind of draft on the Drafts window (drafts_ctl.py): values an AI helper suggested, looked through
against this player's own game and put into the Tuner page as changes that are not applied. docs/DRAFTS.md has the format.

A draft is a file anyone can write, so nothing in it is believed: names, numbers, ranges, lengths and the game version are
looked at again here, and its words are only ever shown as text."""
import hashlib
import json
import math
import os

from . import paths

KIND, LABEL = 'tuning', 'Gameplay settings'
FORMAT = 'overtime-nhl24-tuning'        # tuner.FORMAT; the Tuner itself is not imported before it is needed
LARGEST = 1 << 20
MOST_ROWS = 1000
SURE = ('seen', 'reported', 'guess')
MSG_FILE = 'This draft cannot be read. It is damaged, or was not made for Overtime.'
MSG_CHANGED = 'This draft was changed on the disk since you opened it. Look through it again.'


def _text(value, most):
    """A stranger's words, short and on one line."""
    return ' '.join(value.split())[:most] if isinstance(value, str) else ''


def path_of(name):
    return paths.app_path('drafts', name + '.json')


def names():
    try:
        return [n[:-5] for n in os.listdir(paths.app_path('drafts')) if n.lower().endswith('.json')]
    except OSError:
        return []


def read(name):
    """(what the file holds, its fingerprint). ValueError: it cannot be used, in words for the player."""
    try:
        with open(path_of(name), 'rb') as f:
            raw = f.read(LARGEST + 1)
        data = json.loads(raw.decode('utf-8')) if len(raw) <= LARGEST else None
    except (OSError, ValueError, RecursionError):
        raise ValueError(MSG_FILE) from None
    if not isinstance(data, dict) or data.get('format') != FORMAT or not isinstance(data.get('values'), dict):
        raise ValueError(MSG_FILE)
    return data, hashlib.sha256(raw).hexdigest()[:16]


def about(name):
    """What the list says of a draft; it does not need the game."""
    out = {'title': name, 'by': '', 'why': '', 'made': '', 'count': 0, 'problem': ''}
    try:
        data, _rev = read(name)
    except ValueError as err:
        return {**out, 'problem': str(err)}
    d = data.get('draft') if isinstance(data.get('draft'), dict) else {}
    tool = _text(d.get('tool'), 40)
    by = 'An AI helper' + (f' ({tool})' if tool else '') if d.get('by') == 'ai' else _text(d.get('by'), 60)
    return {**out, 'title': _text(d.get('name'), 60) or name, 'by': by, 'why': _text(d.get('why'), 500),
            'made': _text(d.get('made'), 40), 'count': len(data['values'])}


def open_page(ctl, _name):
    """Have the player's game read, as opening the Tuner page does."""
    return ctl.parts['tuner'].open()


def state(ctl, _name):
    """(ready, waiting, why not) of the settings this kind needs."""
    v = ctl.parts['tuner'].view()
    return v['state'] == 'ready', v['state'] in ('unread', 'reading'), v.get('text', '')


def look(ctl, name):
    """Every change of a draft beside the player's own game. `ok`: it can be used; `tick`: it is ticked at first."""
    from . import tuner as T
    from .tuner_scan import check
    data, rev = read(name)
    page = ctl.parts['tuner'].page()
    d = data.get('draft') if isinstance(data.get('draft'), dict) else {}
    notes = {}
    for c in (d.get('changes') if isinstance(d.get('changes'), list) else [])[:MOST_ROWS]:
        if isinstance(c, dict) and isinstance(c.get('setting'), str):
            notes[c['setting']] = c
    rows = []
    with page.lock:
        if page.state != 'ready':
            raise ValueError(T.MSG_CLOSED)
        version = page.place.version
        other = data.get('game') != version
        twice = {e.setting.name for e in page.entries if e.setting.key != e.setting.name} if other else set()
        for key, given in list(data['values'].items())[:MOST_ROWS]:
            c, entry, problem, value = notes.get(key, {}), page.at.get(key), '', None
            row = {'key': key, 'words': _text(key, 120), 'group': 'other', 'then': _text(str(given), 24), 'now': '', 'size': 0,
                   'why': _text(c.get('reason'), 300), 'sure': c.get('sure') if c.get('sure') in SURE else 'guess', 'by': _text(c.get('by'), 80)}
            if entry is None:
                problem = 'Not in your game'
            else:
                s = entry.setting
                now = page.draft.get(key, s.value)
                row.update(words=entry.words, group=entry.group, now=_shown(s, now, T))
                if s.name in twice:
                    problem = 'Cannot be told apart in your game version'
                elif isinstance(given, bool) and s.kind != 'bool' or not isinstance(given, (int, float)) or not math.isfinite(given):
                    problem = 'Not a number'
                elif not s.lo <= given <= s.hi:
                    problem = f'Outside its range, {T.short(s.lo)} to {T.short(s.hi)}'
                else:
                    try:
                        value = check(s, int(given) if s.kind == 'bool' else given)
                    except (ValueError, OverflowError):
                        problem = 'Not a value this setting can have'
                if value is not None:
                    row['then'] = _shown(s, value, T)
                    row['size'] = abs(value - now) / ((s.hi - s.lo) or 1)
                    if value == now:
                        row['same'] = True
            row.update(problem=problem, ok=not problem, tick=not problem and not other and not row.get('same'), value=value)
            rows.append(row)
    rows.sort(key=lambda r: (not r['ok'], -r['size'], r['words']))
    return {'rev': rev, 'rows': rows, 'cut': max(0, len(data['values']) - MOST_ROWS), 'groups': dict(T.LABELS),
            'other': f"Made for game version {_text(str(data.get('game')), 12) or 'unknown'}; yours is {version}. Nothing is ticked: tick only what you know fits." if other else ''}


def _shown(setting, value, T):
    return ('on' if value else 'off') if setting.kind == 'bool' else str(T.short(value))


def use(ctl, name, keys, rev):
    """Put the ticked changes into the Tuner page, not into the game. Returns how many."""
    seen = look(ctl, name)
    if seen['rev'] != rev:
        raise ValueError(MSG_CHANGED)
    wanted = {k for k in keys if isinstance(k, str)} if isinstance(keys, list) else set()
    values = {r['key']: r['value'] for r in seen['rows'] if r['ok'] and r['key'] in wanted}
    if not values:
        raise ValueError('Tick at least one change first.')
    ctl.parts['tuner'].page().use(values)
    return len(values)


def show(ctl):
    """Where the used changes are."""
    ctl.parts['suite'].page('tuner')
    ctl.goto('suite')


def remove(name):
    os.remove(path_of(name))
