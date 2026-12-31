"""The Suite's Tuner page: gameplay settings read from the player's own eboot.bin (tuner_scan.py), changed, and written as
user\\patches\\nhl24.overtime.xml in the Tallcedar-native build. That one file is all it ever writes into a build; no game file is
touched, and with no changes the file is not there. The emulator applies it at the game's start, from version 1.1.3 on.

What the player changed and has not applied yet is kept in the app's folder, tuner\\<build>.json, in the format players share:
names and values, nothing of the game's.
"""
import dataclasses
import datetime
import json
import math
import mmap
import os
import re
import struct
import threading

from . import builds, configfile, paths, settings, tuner_scan, tuner_presets, tuner_words
from .controller import Busy
from .tuner_scan import TunerError

EMULATOR = (1, 1, 3)        # the first Tallcedar-native build that reads the file
FILE = 'nhl24.overtime.xml'
FEWEST = 1000               # an eboot with fewer readable settings is not a game this page knows
PAGE = 50
FORMAT = 'overtime-nhl24-tuning'
LARGEST = 1 << 20           # bytes of a tuning file

MSG_BUILD = 'The Tuner works only with the Tallcedar-native build. Pick that build in Settings to use it.'
MSG_GAME = 'No game was found for this build. Set the game in Settings first.'
MSG_UNKNOWN = 'The Tuner does not know this game file (eboot.bin), so it cannot change anything in it.'
MSG_MODS = 'A folder beside the game, {}, holds another eboot.bin that the emulator loads instead. The Tuner cannot be used with it.'
MSG_FILE = 'That is not a tuning file saved by Overtime.'
MSG_CLOSED = 'The settings have to be read again first. Open the Tuner page again.'
MSG_STALE = ('The tuning in the build was made for another version of the game file, or was changed outside Overtime. '
             'Apply writes it again; Reset all removes it.')

# The groups are the words in the settings' own names; the first line that fits wins.
GROUPS = (
    ('feedback', 'Grades and coaching hints', 'cf feedback praise'),
    ('show', 'Camera and presentation', 'camera cam replay crowd celebration celeb audio commentary cloth hair hud overlay highlight '
                                        'cutscene broadcast lighting'),
    ('goalies', 'Goalies', 'goalie goalies butterfly save saves crease glove blocker rvh vh fivehole desperation'),
    ('fights', 'Fights', 'fight fights fighting fighter punch punches jab'),
    ('faceoffs', 'Faceoffs', 'faceoff faceoffs fo'),
    ('rules', 'Penalties and rules', 'penalty penalties offside offsides icing ref referee infraction tripping hooking slashing '
                                     'interference boarding'),
    ('shooting', 'Shooting', 'shot shots shoot shooting shooter slap slapshot wrist snapshot onetimer onetimers timer:one'),
    ('passing', 'Passing', 'pass passes passing passer saucer reception receiver receive'),
    ('deking', 'Dekes and stick handling', 'deke dekes deking dangle dangler dangling stickhandle stickhandling'),
    ('checking', 'Checking and body contact', 'check checks checking checker hit hits hitter hitting bodycheck poke jostle '
                                              'stumble shove'),
    ('puck', 'Puck', 'puck pickup pickups deflection deflections rebound bounce'),
    ('boards', 'Boards and battles', 'board boards battle battles'),
    ('energy', 'Energy and line changes', 'energy fatigue tired stamina shifts bench change:line'),
    ('skating', 'Skating and speed', 'skate skates skating skater accel acceleration decel speed stride pivot hop momentum glide '
                                     'velocity vel mph'),
    ('team', 'Team play and computer players', 'ai cpu forecheck backcheck positioning defense defensive defenseman offense '
                                               'offensive zone rush breakout cover coverage strategy gap lane lanes teamplay '
                                               'support pressure cycle trap pinch dump'),
    ('physics', 'Physics', 'physics collision collisions friction gravity mass restitution ragdoll impulse'),
)
ORDER = ('skating', 'shooting', 'passing', 'deking', 'puck', 'checking', 'boards', 'goalies', 'faceoffs', 'team', 'energy', 'rules',
         'fights', 'physics', 'show', 'feedback', 'other')
_NAMES = {**{g[0]: g[1] for g in GROUPS}, 'other': 'Other'}
LABELS = {ident: _NAMES[ident] for ident in ORDER}
KNOWN = 'known'             # the group of the settings with a plain name (tuner_words.py); they are in their own group too
_WORDS = {ident: {w for w in words.split() if ':' not in w} for ident, _label, words in GROUPS}
_PAIRS = {ident: [set(w.split(':')) for w in words.split() if ':' in w] for ident, _label, words in GROUPS}


class Refused(ValueError):
    """The page cannot be used here; the text is for the player."""


@dataclasses.dataclass(frozen=True)
class Place:
    build: object
    eboot: str
    version: str        # the game's, as the emulator compares it ('01.60')
    xml: str
    stamp: tuple        # which eboot this is


@dataclasses.dataclass(frozen=True)
class Entry:
    setting: object
    words: str          # a plain name, or the game's name with its words apart
    find: str
    group: str
    about: str = ''     # what is known of it
    known: bool = False


def words_of(name):
    """gMinSpeedForHop -> 'Min Speed For Hop'. A name already written as words stays as it is."""
    if ' ' in name:
        return name
    parts = re.findall(r'[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+', re.sub(r'^g_?(?=[A-Z])', '', name))
    return ' '.join(parts) or name


def group_of(name):
    have = {w.lower() for w in re.findall(r'[A-Z]+(?![a-z])|[A-Z]?[a-z]+', name)}
    for ident, _label, _words in GROUPS:
        if have & _WORDS[ident] or any(pair <= have for pair in _PAIRS[ident]):
            return ident
    return 'other'


def short(value):
    """The shortest number the game would hold as the same value: 0.8, not 0.800000011920929."""
    if isinstance(value, int) or not math.isfinite(value):
        return value
    for digits in range(6, 10):
        near = float(f'{value:.{digits}g}')
        if struct.pack('<f', near) == struct.pack('<f', value):
            return near
    return value


def played_eboot(eboot):
    """The eboot.bin the emulator runs for this game: the one of <game>-UPDATE (or -patch) goes before the game's own."""
    game = os.path.dirname(eboot)
    if os.path.isfile(os.path.join(game + '-mods', 'eboot.bin')):
        raise Refused(MSG_MODS.format(os.path.basename(game) + '-mods'))
    for tail in ('-UPDATE', '-patch'):
        if os.path.isdir(game + tail):
            path = os.path.join(game + tail, 'eboot.bin')
            return path if os.path.isfile(path) else eboot
    return eboot


def locate(build):
    """Where this build's game and tuning file are. Refused when the page cannot be used with it."""
    if build is None or build.id != builds.VRAM:
        raise Refused(MSG_BUILD)
    if build.version_from != 'exe' or builds.version_key(build.version) < EMULATOR:
        now = f'This one is {build.version}.' if build.version_from == 'exe' else 'The version of this one is not known.'
        raise Refused(f"The Tuner needs the Tallcedar-native build {'.'.join(map(str, EMULATOR))} or newer. {now}")
    if not build.eboot:
        raise Refused(MSG_GAME)
    eboot = played_eboot(build.eboot)
    info = builds.game_info(build.eboot)
    version = info['update'] or info['version']
    if not re.fullmatch(r'\d\d\.\d\d', version):
        raise Refused(MSG_UNKNOWN)
    try:
        stat = os.stat(eboot)
    except OSError:
        raise Refused(MSG_GAME) from None
    return Place(build, eboot, version, os.path.join(build.user_dir, 'patches', FILE),
                 (os.path.normcase(eboot), stat.st_size, stat.st_mtime_ns, version, os.path.normcase(build.root)))


def read(place, progress=None):
    """The settings of this eboot: (Catalog, entries in the game's own order)."""
    try:
        with open(place.eboot, 'rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
            catalog = tuner_scan.scan(data, progress)
    except (TunerError, ValueError):                # ValueError: an empty file
        raise TunerError(MSG_UNKNOWN) from None
    except OSError as err:
        raise TunerError(f'The game file (eboot.bin) could not be read ({err.strerror or err}).') from None
    if len(catalog.settings) < FEWEST:
        raise TunerError(MSG_UNKNOWN)
    entries = []
    for s in catalog.settings:
        code = s.code or s.name
        plain, other, about = tuner_words.NAMES.get(code, ('', '', ''))
        words = words_of(s.name)
        find = ' '.join((s.key, words, code, words_of(code), s.path.replace('/', ' '), plain, other)).lower()
        entries.append(Entry(s, plain or words, find, group_of(s.name), about, bool(plain)))
    return catalog, tuple(entries)


def number(setting, value):
    """What was typed or loaded, as the game would hold it, inside the setting's own range. ValueError when it is no number."""
    if isinstance(value, str):
        text = value.strip().replace(',', '.')
        if not re.fullmatch(r'[+-]?([0-9]+\.?[0-9]*|\.[0-9]+)(e[+-]?[0-9]{1,3})?', text, re.I):
            raise ValueError(f'{setting.name}: type a number.')
        value = float(text)
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value == value:
        value = min(max(value, setting.lo), setting.hi)
    return tuner_scan.check(setting, int(value) if setting.kind == 'bool' and isinstance(value, bool) else value)


def dump(values, version):
    """A tuning as a small file: names and values only."""
    return json.dumps({'format': FORMAT, 'game': version, 'values': {k: short(values[k]) for k in sorted(values)}}, indent=1)


def parse(text, catalog, version):
    """(values, how many were left out, how many were moved into their range) of a tuning file. ValueError: not one."""
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        raise ValueError(MSG_FILE) from None
    if not isinstance(data, dict) or data.get('format') != FORMAT or not isinstance(data.get('values'), dict):
        raise ValueError(MSG_FILE)
    known = catalog.by_key()
    # a name the game uses more than once is told apart by its place in the file, which another version may not share
    unsure = set() if data.get('game') == version else {s.name for s in catalog.settings if s.key != s.name}
    values, left, moved = {}, 0, 0
    for key, given in data['values'].items():
        s = known.get(key)
        try:
            if s is None or s.name in unsure or not isinstance(given, (int, float)):
                raise ValueError
            value = number(s, given)
        except (ValueError, OverflowError):
            left += 1
            continue
        moved += not s.lo <= given <= s.hi and short(value) != given
        if value != s.value:
            values[key] = value
    return values, left, moved


def write_file(place, catalog, values, rev):
    """Put the tuning in the build, or take the file away when nothing is changed. Returns the file's new rev."""
    folder, user = os.path.realpath(os.path.dirname(place.xml)), os.path.realpath(place.build.user_dir)
    if os.path.normcase(os.path.dirname(folder)) != os.path.normcase(user):
        raise configfile.SettingsError("The build's patches folder is a link to another place, so nothing was written.")
    text = tuner_scan.xml(catalog, values, place.version)
    if text is not None and tuner_scan.applied(catalog, text) != values:
        raise configfile.SettingsError('The tuning did not read back as it was meant, so nothing was written.')
    return configfile.write(place.build, place.xml, None if text is None else text.encode('utf-8'), rev)


def many(n, one='change', more='changes'):
    return f'{n:,} {one if n == 1 else more}'


class Tuner:
    """The page's state. `lock` guards it and is never held while the controller's own lock is asked for."""

    def __init__(self, ctl):
        self.ctl = ctl
        self.lock = threading.RLock()
        self.moved = False          # the build changed: everything is looked at again
        self.state, self.text = 'unread', ''        # unread | reading | ready | refused
        self.place = self.catalog = None
        self.entries, self.at = (), {}
        self.codes = None, {}       # (the entries it is of, {name in the game's code: setting}), for the presets
        self.draft = {}             # {key: value}: what the page shows
        self.under = {}             # {preset: the player's own values it replaced}, while the app is open
        self.applied = {}           # what the file in the build holds
        self.rev, self.stale = '', False
        self.gen = 0                # changes when the page must ask for its rows again

    # --- opening -------------------------------------------------------------------------------------------------------------
    def open(self):
        """The page is in view: look at the build, and read the settings when that was not done for this eboot."""
        self.moved = False
        try:
            place = locate(self.ctl.builds.current)
        except Refused as err:
            return self._refused(str(err))
        with self.lock:
            if self.state == 'reading':
                return None
            if self.place and self.place.stamp == place.stamp and self.catalog:
                self.place, self.state, self.text = place, 'ready', ''
                self._look()
                fresh = False
            else:
                self.place, self.catalog, self.entries, self.at = place, None, (), {}
                self.draft, self.applied, self.state, self.text, self.under = {}, {}, 'reading', '', {}
                self.gen += 1
                fresh = True
        self._show()
        if not fresh:
            return None

        def done(result):
            with self.lock:
                self.catalog, self.entries = result
                self.at = {e.setting.key: e for e in self.entries}
                self.state, self.text = 'ready', ''
                self._look()
                self._draft()
            self._show()

        def failed(text):
            with self.lock:
                self.state, self.text, self.place = 'refused', text, None
            self._show()
        try:
            self.ctl.job("Reading the game's settings...", lambda: read(place, self._progress), done, failed, expected=(TunerError,))
        except Busy:
            with self.lock:
                self.state, self.place = 'unread', None     # the page asks again when the other job ends
            self._show()
        return None

    def _progress(self, part):
        self.ctl.say("Reading the game's settings...", 'info', part)

    def _refused(self, text):
        with self.lock:
            self.state, self.text, self.place = 'refused', text, None
        self._show()

    def _show(self):
        self.ctl.changed('suite_tuner')

    def _look(self):
        """What the build's file holds now."""
        self.rev = ''
        try:
            data, self.rev = configfile.load(self.place.xml)
            values = {} if data is None else tuner_scan.applied(self.catalog, data.decode('utf-8'))
        except ValueError:              # it cannot be read, or is no text: not a file this app wrote for this game
            values = None
        now = (values or {}, values is None)
        if now != (self.applied, self.stale):
            self.applied, self.stale = now
            self.gen += 1

    def _kept(self):
        return paths.app_path('tuner', f'{self.place.build.id}.json')

    def _draft(self):
        """The changes the page was left with; without them, the ones in the build."""
        self.draft = dict(self.applied)
        try:
            with open(self._kept(), encoding='utf-8') as f:
                self.draft = parse(f.read(LARGEST), self.catalog, self.place.version)[0]
        except (OSError, ValueError):
            pass

    def _keep(self):
        paths.app_dir('tuner')
        if not settings.save_text(dump(self.draft, self.place.version), self._kept()):
            self.ctl.host.log('The Tuner could not keep the changes for the next start.')

    # --- the page ------------------------------------------------------------------------------------------------------------
    def view(self):
        with self.lock:
            state = 'unread' if self.moved and self.state != 'reading' else self.state
            out = {'state': state, 'text': self.text, 'gen': self.gen}
            if state == 'ready':
                out.update(total=len(self.entries), changed=len(self.draft), applied=len(self.applied), version=self.place.version,
                           pending=self.draft != self.applied, stale=MSG_STALE if self.stale else '',
                           can_apply=self.draft != self.applied or self.stale,
                           can_reset=bool(self.draft or self.applied or self.stale))
                out['presets'] = [self._preset(*p) for p in tuner_presets.PRESETS]
            return out

    def _values(self, wanted):
        """({key: value} of a preset in this game, how many of its settings this game does not have). A name used twice is left out."""
        if self.codes[0] is not self.entries:
            at = {}
            for e in self.entries:
                at.setdefault(e.setting.code or e.setting.name, []).append(e.setting)
            self.codes = self.entries, {c: s[0] for c, s in at.items() if len(s) == 1}
        at = self.codes[1]
        return {at[c].key: number(at[c], v) for c, v in wanted.items() if c in at}, sum(c not in at for c in wanted)

    def _preset(self, ident, name, by, about, wanted):
        values, left = self._values(wanted)
        on = sum(self.draft.get(k, self.at[k].setting.value) == v for k, v in values.items())
        ours = sum(self.at[k].setting.value == v for k, v in values.items())        # the game's own number already
        return {'id': ident, 'name': name, 'by': by, 'about': about, 'count': len(values), 'left': left, 'on': bool(values) and on == len(values), 'part': on - ours if ours < on < len(values) else 0}

    def _row(self, entry):
        s = entry.setting
        value = self.draft.get(s.key, s.value)
        return {'key': s.key, 'name': s.code or s.key, 'words': entry.words, 'about': entry.about, 'kind': {'ref': 'float'}.get(s.kind, s.kind),
                'value': short(value), 'game': short(s.value), 'lo': short(s.lo), 'hi': short(s.hi), 'changed': s.key in self.draft, 'waiting': value != self.applied.get(s.key, s.value)}

    def rows(self, filters=None):
        """One page of the settings that fit {text, group, changed, offset}, and how many fit in each group."""
        f = filters if isinstance(filters, dict) else {}
        words = [tuner_words.spelled(w) for w in str(f.get('text') or '')[:200].lower().split()]
        group = str(f.get('group') or '')
        with self.lock:
            if self.state != 'ready':
                return {'error': MSG_CLOSED}
            fit = [e for e in self.entries if (not f.get('changed') or e.setting.key in self.draft) and all(any(t in e.find for t in w) for w in words)]
            counts = {}
            for e in fit:
                counts[e.group] = counts.get(e.group, 0) + 1
            fit.sort(key=lambda e: not e.known)         # the ones with a plain name first, each part in the game's order
            counts[KNOWN] = sum(e.known for e in fit)
            shown = [e for e in fit if e.known] if group == KNOWN else [e for e in fit if e.group == group] if group else fit
            try:
                offset = max(0, int(f.get('offset') or 0))
            except (TypeError, ValueError, OverflowError):
                offset = 0
            offset = min(offset, max(0, len(shown) - 1)) // PAGE * PAGE
            return {'gen': self.gen, 'total': len(shown), 'offset': offset, 'limit': PAGE,
                    'rows': [self._row(e) for e in shown[offset:offset + PAGE]],
                    'groups': [{'id': i, 'label': label, 'count': counts.get(i, 0)} for i, label in ((KNOWN, 'Best known'), *LABELS.items())], 'all': len(fit)}

    # --- changing ------------------------------------------------------------------------------------------------------------
    def _no(self, text, tone='bad'):
        self.ctl.say(text, tone)
        return {'error': text}

    def set(self, key, value):
        with self.lock:
            entry = self.at.get(key) if self.state == 'ready' and not self.moved and isinstance(key, str) else None
            if entry is None:
                return self._no(MSG_CLOSED)
            try:
                value = number(entry.setting, value)
            except (ValueError, OverflowError) as err:
                return {**self._no(str(err)), 'row': self._row(entry)}
            if value == entry.setting.value:
                self.draft.pop(key, None)
            else:
                self.draft[key] = value
            self._keep()
            row = self._row(entry)
        self._show()
        return {'row': row}

    def reset(self, key):
        entry = self.at.get(key) if isinstance(key, str) else None
        return self.set(key, entry.setting.value if entry else None)

    def preset(self, ident, on=True):
        """Put a preset's values into the page's changes, or take its settings back to the game's own. Other changes stay."""
        found = next((p for p in tuner_presets.PRESETS if p[0] == ident), None)
        with self.lock:
            if found is None or self.state != 'ready' or self.moved:
                return self._no(MSG_CLOSED)
            values, left = self._values(found[4])
            if not values:
                return self._no('This game has none of the settings of that preset.')
            if on:              # the player's own numbers under the preset come back with "off"
                own = {k: self.draft[k] for k, v in values.items() if self.draft.get(k, v) != v}
                self.under[ident] = {**self.under.get(ident, {}), **own}
            back = {} if on else self.under.pop(ident, {})
            for key, value in values.items():
                if not on:
                    value = back.get(key, self.at[key].setting.value)
                if value != self.at[key].setting.value:
                    self.draft[key] = value
                else:
                    self.draft.pop(key, None)
            self.gen += 1
            self._keep()
        self._show()
        more = f' {left} of its settings are not in this game.' if left else ''
        if on and own:
            more += f" {many(len(own), 'number', 'numbers')} of your own {'is' if len(own) == 1 else 'are'} replaced; switching it off brings {'it' if len(own) == 1 else 'them'} back."
        self.ctl.say(f'"{found[1]}" is on this page now.{more} Press Apply to play with it.' if on
                     else f'"{found[1]}" is taken out of this page.{" Your own numbers are back." if back else ""} Press Apply to play without it.', 'good')
        return None

    def use(self, values):
        """Put checked values ({key: value}, from a draft) into the page's changes; the other changes stay. Nothing is applied."""
        with self.lock:
            if self.state != 'ready' or self.moved or not all(k in self.at for k in values):
                raise ValueError(MSG_CLOSED)
            for key, value in values.items():
                if value != self.at[key].setting.value:
                    self.draft[key] = value
                else:
                    self.draft.pop(key, None)
            self.gen += 1
            self._keep()
        self._show()

    def reset_all(self):
        with self.lock:
            if self.state != 'ready' or self.moved:
                return self._no(MSG_CLOSED)
            n, there = len(self.draft), bool(self.rev)
        lines = [f"{many(n)} on this page {'goes' if n == 1 else 'go'} back to the game's own value{'' if n == 1 else 's'}."] if n else []
        if there:
            lines.append('The tuning is taken out of the build, so the next start of the game is without it.')
        self.ctl.shell.ask('Reset all', lines, [('Reset all', 'reset', 'danger'), ('Cancel', 'cancel', 'plain')],
                           {'reset': lambda: self._write({})}, tone='caution')
        return None

    def apply(self):
        with self.lock:
            if self.state != 'ready' or self.moved:
                return self._no(MSG_CLOSED)
            values = dict(self.draft)
        return self._write(values)

    def _write(self, values):
        try:
            place = locate(self.ctl.builds.current)
        except Refused as err:
            self._refused(str(err))
            return self._no(str(err))
        with self.ctl.working('Writing the tuning...'):         # Busy when another job runs: it may be replacing the build
            with self.lock:
                if self.state != 'ready' or self.place.stamp != place.stamp:
                    self.moved = True
                    self._show()
                    return self._no('The game file changed. Its settings are read again; nothing was changed.', 'caution')
                try:
                    if values or os.path.lexists(place.xml):
                        self.rev = write_file(place, self.catalog, values, self.rev)
                    else:
                        self.rev = ''           # the player deleted the file himself
                except ValueError as err:       # SettingsError (NHL 24 runs, the file changed meanwhile...), too many numbers
                    self._look()
                    text = str(err)
                else:
                    text = ''
                    self.draft, self.applied, self.stale = dict(values), dict(values), False
                    if not values:
                        self.under = {}
                    self.gen += 1
                    self._keep()
        self._show()
        if text:
            return self._no(text)
        self.ctl.host.log(f'Tuner: {many(len(values))} in {place.xml}' if values else f'Tuner: {place.xml} is not there any more')
        self.ctl.say(f'{many(len(values))} applied. Start the game to play with {"it" if len(values) == 1 else "them"}.' if values
                     else "Every setting is the game's own again.", 'good')
        return None

    # --- tunings as files ----------------------------------------------------------------------------------------------------
    def save(self, folder=''):
        with self.lock:
            if self.state != 'ready' or not self.draft:
                return self._no('Change a setting first: there is nothing to save yet.')
            text, n = dump(self.draft, self.place.version), len(self.draft)
        folder = str(folder or '').strip().strip('"')
        if not folder:
            folder = self.ctl.host.pick(True, '')
            if folder is None:
                return {'type': True}
            if not folder:
                return {'cancelled': True}
        if not os.path.isdir(folder):
            return self._no('That folder is not there.')
        name, k = f'NHL 24 tuning {datetime.date.today():%Y-%m-%d}', 1
        path = os.path.join(folder, f'{name}.json')
        while os.path.exists(path):
            k += 1
            path = os.path.join(folder, f'{name} ({k}).json')
        if not settings.save_text(text, path):
            return self._no('The tuning could not be saved in that folder.')
        self.ctl.say(f'{many(n)} saved in {os.path.basename(path)}.', 'good')
        return {'path': path}

    def load(self, path=''):
        path = str(path or '').strip().strip('"')
        if not path:
            path = self.ctl.host.pick(False, '', ('Tunings (*.json)', 'All files (*.*)'))
            if path is None:
                return {'type': True}
            if not path:
                return {'cancelled': True}
        try:
            with open(path, encoding='utf-8-sig') as f:
                text = f.read(LARGEST + 1)
        except (OSError, UnicodeDecodeError):
            return self._no(MSG_FILE)
        with self.lock:
            if self.state != 'ready' or self.moved:
                return self._no(MSG_CLOSED)
            try:
                if len(text) > LARGEST:
                    raise ValueError(MSG_FILE)
                values, left, moved = parse(text, self.catalog, self.place.version)
            except ValueError as err:
                return self._no(str(err))
            lose = bool(self.draft) and self.draft != values

        def go():
            with self.lock:
                if self.state != 'ready' or self.moved:
                    return self._no(MSG_CLOSED)
                self.draft, self.under = values, {}
                self.gen += 1
                self._keep()
            self._show()
            more = [f'{left:,} not in this game left out' if left else '', f'{moved:,} moved into range' if moved else '']
            self.ctl.say(', '.join([f'{many(len(values))} loaded', *filter(None, more)]) + '. Press Apply to use the tuning.', 'good')
            return None
        if not lose:
            return go()
        self.ctl.shell.ask('Load a tuning', ['It replaces the changes on this page. Nothing changes in the build until you press Apply.'],
                           [('Load it', 'load', 'primary'), ('Cancel', 'cancel', 'plain')], {'load': go})
        return None
