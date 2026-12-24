"""Scorebug settings, movie block edits, .nhl24bug packs, apply/read and schematic preview.

Headless and stdlib only (no Controller/Part/shell/window imports). Reimplements the Centre Ice
Modding Suite's scorebug formats: the ESPN+ (56) and NHL on Prime Video (52) setting tables, the
``#NHL24KIT_CFG#`` settings block inside Scaleform movies, the zip pack format, legacy game-file
apply through the Suite write transaction, and bundled ESPN+/Prime style movies
(``assets/scorebug/score_clock_<id>.gfx``), with optional user style folder, CentreIceModdingSuite.exe
.NET bundle (never executed) and game legacy movie fallbacks.
Credit: Centre Ice Mods for the scorebug formats and bundled style movies.
"""
import hashlib
import io
import json
import math
import os
import struct
import sys
import time
import zipfile
import zlib

from . import paths, suite_image
from .suite_common import MSG_S_DRIVE, SuiteError, TMP_SUFFIX, is_s_path, write_atomic


# --- Styles and descriptor tables (stage 01 formats spec section 7.2; verified 56/52 entries) ---------------------------
# Tuple layout: (group, key, label, kind, default, min, max, step, tip)
DEFAULT_STYLE_ID = 'ea'
DEFAULT_STYLE = {'id': DEFAULT_STYLE_ID, 'name': 'EA default', 'movie': ''}
STYLES = [
    {'id': 'espn', 'name': 'ESPN+', 'movie': 'score_clock_espn.gfx'},
    {'id': 'prime', 'name': 'NHL on Prime Video', 'movie': 'score_clock_prime.gfx'},
]
STYLE_IDS = ('espn', 'prime')
ALL_STYLE_IDS = (DEFAULT_STYLE_ID,) + STYLE_IDS
STYLE_LIST = [('ea', 'EA default'), ('espn', 'ESPN+'), ('prime', 'NHL on Prime Video')]
STYLE_ERROR = 'That scorebug style is not one of the Overtime scorebug options.'
PACKAGE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUNDLED_STYLE_DIR = os.path.join(PACKAGE_DIR, 'assets', 'scorebug')

ESPN_SPECS = [
    ('Position and size', 'x', 'Left edge (px)', 'Number', '56', '0', '1600', '1', 'Distance from the left of a 1920x1080 screen.'),
    ('Position and size', 'y', 'Top edge (px)', 'Number', '40', '0', '900', '1', 'Distance from the top of a 1920x1080 screen.'),
    ('Position and size', 'scale', 'Scale', 'Number', '1', '0.5', '2', '0.05', 'Size of the whole scorebug.'),
    ('Layout', 'rowH', 'Row height', 'Number', '50', '30', '90', '1', ''),
    ('Layout', 'leagueW', 'League block width', 'Number', '76', '40', '160', '1', 'The NHL shield and ESPN+ block.'),
    ('Layout', 'clockW', 'Clock block width', 'Number', '100', '60', '200', '1', ''),
    ('Layout', 'teamW', 'Team row width', 'Number', '232', '150', '400', '1', ''),
    ('Layout', 'shotsW', 'Shots column width', 'Number', '78', '50', '150', '1', ''),
    ('Layout', 'barH', 'Bottom bar height', 'Number', '40', '24', '70', '1', 'The power play / message bar.'),
    ('Layout', 'logoSize', 'Row logo size', 'Number', '96', '40', '180', '1', ''),
    ('Layout', 'scoreInset', 'Score column inset', 'Number', '36', '15', '80', '1', "Distance from the row's right edge to the centre of the score."),
    ('Layout', 'showShield', 'Show NHL shield', 'Flag', '1', '0', '0', '1', ''),
    ('Layout', 'showEspn', 'Show ESPN+ wordmark', 'Flag', '1', '0', '0', '1', ''),
    ('Layout', 'showRowLine', 'Line between the rows', 'Flag', '1', '0', '0', '1', ''),
    ('Colours', 'cLeague', 'League block', 'Colour', '131313', '0', '0', '1', ''),
    ('Colours', 'cClock', 'Clock block', 'Colour', '3A3A3A', '0', '0', '1', ''),
    ('Colours', 'cClockText', 'Period and clock text', 'Colour', 'EDEDED', '0', '0', '1', ''),
    ('Colours', 'cDivider', 'Clock divider', 'Colour', '8E8E8E', '0', '0', '1', ''),
    ('Colours', 'cText', 'Team text', 'Colour', 'FFFFFF', '0', '0', '1', ''),
    ('Colours', 'cHighlight', 'Power play highlight', 'Colour', 'F5CF2D', '0', '0', '1', "The power play team's name and other highlighted text."),
    ('Colours', 'cRowLine', 'Row line', 'Colour', 'DCDCDC', '0', '0', '1', ''),
    ('Colours', 'cBar', 'Bottom bar', 'Colour', '111111', '0', '0', '1', 'Messages, and power plays when the team colour is off.'),
    ('Colours', 'cSide', 'Neutral side panel', 'Colour', '1F3E96', '0', '0', '1', 'Side panel messages that belong to neither team.'),
    ('Text sizes', 'sPeriod', 'Period', 'Number', '29', '12', '60', '1', ''),
    ('Text sizes', 'sPeriodSuffix', 'Period suffix (ST, ND...)', 'Number', '21', '8', '50', '1', ''),
    ('Text sizes', 'sClock', 'Clock', 'Number', '32', '12', '60', '1', ''),
    ('Text sizes', 'sAbbr', 'Team abbreviation', 'Number', '33', '12', '60', '1', ''),
    ('Text sizes', 'sScore', 'Score', 'Number', '50', '16', '80', '1', ''),
    ('Text sizes', 'sBar', 'Bottom bar', 'Number', '27', '12', '50', '1', ''),
    ('Text sizes', 'sSide', 'Side panel', 'Number', '19', '10', '40', '1', ''),
    ('Text sizes', 'sShots', 'Shots numbers', 'Number', '32', '12', '60', '1', ''),
    ('Text sizes', 'sShotsLabel', 'Shots label', 'Number', '14', '8', '30', '1', ''),
    ('Team rows', 'rowGradient', 'Gradient (secondary to primary)', 'Flag', '1', '0', '0', '1', ''),
    ('Team rows', 'gradA', 'Gradient start (0-255)', 'Number', '70', '0', '255', '1', ''),
    ('Team rows', 'gradB', 'Gradient end (0-255)', 'Number', '175', '0', '255', '1', ''),
    ('Team rows', 'darkenLight', 'Darken very light team colours', 'Flag', '1', '0', '0', '1', 'Keeps white text readable on light team colours.'),
    ('Power play', 'ppTeamColour', "Bar in the team's colour", 'Flag', '1', '0', '0', '1', ''),
    ('Power play', 'ppLogo', 'Faded team logo in the bar', 'Flag', '1', '0', '0', '1', ''),
    ('Power play', 'ppLogoSize', 'Logo size', 'Number', '72', '30', '160', '1', ''),
    ('Power play', 'ppLogoAlpha', 'Logo opacity', 'Number', '0.28', '0', '1', '0.01', ''),
    ('Power play', 'ppHighlightName', "Highlight the team's name", 'Flag', '1', '0', '0', '1', ''),
    ('Goal animation', 'goalBanner', 'Goal banner', 'Flag', '1', '0', '0', '1', 'Off: the scoring row flashes instead.'),
    ('Goal animation', 'cGoalText', 'Banner text', 'Colour', 'DDE1E5', '0', '0', '1', ''),
    ('Goal animation', 'sGoal', 'Banner text size', 'Number', '112', '40', '160', '1', ''),
    ('Goal animation', 'goalW', 'Banner width', 'Number', '1010', '500', '1800', '1', ''),
    ('Goal animation', 'goalPanelW', 'Team panel width', 'Number', '330', '150', '600', '1', ''),
    ('Goal animation', 'goalLogo', 'Banner logo size', 'Number', '250', '100', '400', '1', ''),
    ('Goal animation', 'goalLetterX', 'First letter position', 'Number', '432', '200', '1200', '1', ''),
    ('Goal animation', 'goalLetterStep', 'Letter spacing', 'Number', '132', '60', '250', '1', ''),
    ('Goal animation', 'goalMinHold', 'Shortest time on screen (s)', 'Number', '4.5', '1', '15', '0.5', ''),
    ('Goal animation', 'goalMaxHold', 'Longest time on screen (s)', 'Number', '6', '2', '20', '0.5', ''),
    ('Labels', 'lPowerPlay', 'Power play', 'Text', 'POWERPLAY', '0', '0', '1', ''),
    ('Labels', 'lGoal', 'Goal banner', 'Text', 'GOAL', '0', '0', '1', ''),
    ('Labels', 'lShootout', 'Shootout', 'Text', 'SHOOTOUT', '0', '0', '1', ''),
    ('Timers', 'sideHold', 'Side panel (s)', 'Number', '5', '1', '20', '0.5', 'How long goal and player info stays up.'),
    ('Timers', 'shotsHold', 'Shots comparison (s)', 'Number', '4', '1', '20', '0.5', ''),
]

PRIME_SPECS = [
    ('Position and size', 'x', 'Left edge (px)', 'Number', '44', '0', '1600', '1', 'Distance from the left of a 1920x1080 screen.'),
    ('Position and size', 'y', 'Top edge (px)', 'Number', '24', '0', '900', '1', 'Distance from the top of a 1920x1080 screen.'),
    ('Position and size', 'scale', 'Scale', 'Number', '1', '0.5', '2', '0.05', 'Size of the whole scorebug.'),
    ('Position and size', 'showWatermark', 'NHL | prime corner logo', 'Flag', '1', '0', '0', '1', 'The watermark in the top-right corner.'),
    ('Layout', 'rowH', 'Row height', 'Number', '50', '30', '90', '1', ''),
    ('Layout', 'clockW', 'Clock block width', 'Number', '162', '110', '260', '1', 'To the centre of the puck.'),
    ('Layout', 'puckR', 'Puck size', 'Number', '57', '35', '90', '1', ''),
    ('Layout', 'teamW', 'Team row width', 'Number', '215', '150', '360', '1', 'From the centre of the puck to the score.'),
    ('Layout', 'scoreW', 'Score cell width', 'Number', '65', '40', '120', '1', ''),
    ('Layout', 'showShots', 'Shots column', 'Flag', '0', '0', '0', '1', 'The game only sends shots now and then (at stoppages), so the count lags.'),
    ('Layout', 'shotsW', 'Shots column width', 'Number', '63', '40', '120', '1', ''),
    ('Layout', 'logoSize', 'Row logo size', 'Number', '54', '30', '100', '1', ''),
    ('Layout', 'endCurve', 'Curve of the ends', 'Number', '14', '0', '30', '1', ''),
    ('Layout', 'rowGloss', 'Sheen on the team rows', 'Flag', '1', '0', '0', '1', ''),
    ('Layout', 'darkenLight', 'Darken very light team colours', 'Flag', '1', '0', '0', '1', 'Keeps white text readable on light team colours.'),
    ('Colours', 'cClock', 'Clock block', 'Colour', '0D0E11', '0', '0', '1', ''),
    ('Colours', 'cClockText', 'Period and clock text', 'Colour', 'FFFFFF', '0', '0', '1', ''),
    ('Colours', 'cDivider', 'Clock divider', 'Colour', '3A6BEB', '0', '0', '1', ''),
    ('Colours', 'cPuck', 'Puck', 'Colour', '0B0C0F', '0', '0', '1', ''),
    ('Colours', 'cRing', 'Puck ring', 'Colour', '2D67F5', '0', '0', '1', ''),
    ('Colours', 'cRim', 'Puck rim', 'Colour', 'B9C0CB', '0', '0', '1', ''),
    ('Colours', 'cShots', 'Shots column', 'Colour', '2A2B2E', '0', '0', '1', ''),
    ('Colours', 'cText', 'Team text', 'Colour', 'FFFFFF', '0', '0', '1', ''),
    ('Colours', 'cNeutral', 'Neutral side panel', 'Colour', '1C47C9', '0', '0', '1', 'Messages that belong to neither team (empty net...).'),
    ('Text sizes', 'sPeriod', 'Period', 'Number', '23', '12', '50', '1', ''),
    ('Text sizes', 'sClock', 'Clock', 'Number', '31', '12', '60', '1', ''),
    ('Text sizes', 'sAbbr', 'Team abbreviation', 'Number', '30', '12', '60', '1', ''),
    ('Text sizes', 'sScore', 'Score', 'Number', '48', '16', '80', '1', ''),
    ('Text sizes', 'sShots', 'Shots numbers', 'Number', '25', '12', '50', '1', ''),
    ('Text sizes', 'sShotsLabel', 'Shots label', 'Number', '12', '8', '30', '1', ''),
    ('Text sizes', 'sSide', 'Side panel', 'Number', '27', '10', '40', '1', ''),
    ('Power play', 'ppRing', 'Countdown ring on the puck', 'Flag', '1', '0', '0', '1', ''),
    ('Power play', 'greyShorthanded', 'Grey out the shorthanded team', 'Flag', '1', '0', '0', '1', ''),
    ('Power play', 'cShorthanded', 'Shorthanded row', 'Colour', '8E8F92', '0', '0', '1', ''),
    ('Power play', 'sPPLabel', 'Label size', 'Number', '13', '8', '30', '1', ''),
    ('Power play', 'sPPTime', 'Time size', 'Number', '27', '12', '50', '1', ''),
    ('Goal animation', 'goalBanner', 'Goal banner', 'Flag', '1', '0', '0', '1', 'Off: only the puck flips.'),
    ('Goal animation', 'cPrimeBlue', 'Puck colour on a goal', 'Colour', '1A8CFF', '0', '0', '1', ''),
    ('Goal animation', 'sGoal', 'Banner text size', 'Number', '96', '40', '150', '1', ''),
    ('Goal animation', 'goalW', 'Banner width', 'Number', '600', '350', '1200', '1', ''),
    ('Goal animation', 'goalMinHold', 'Shortest time on screen (s)', 'Number', '2.5', '1', '15', '0.5', ''),
    ('Goal animation', 'goalMaxHold', 'Longest time on screen (s)', 'Number', '4', '2', '20', '0.5', ''),
    ('Intro badge', 'introBadge', 'Show the badge when the game starts', 'Flag', '1', '0', '0', '1', ''),
    ('Intro badge', 'lShow1', 'Line 1', 'Text', 'MONDAY', '0', '0', '1', ''),
    ('Intro badge', 'lShow2', 'Line 2', 'Text', 'NIGHT', '0', '0', '1', ''),
    ('Intro badge', 'lShow3', 'Line 3', 'Text', 'HOCKEY', '0', '0', '1', ''),
    ('Intro badge', 'introHold', 'Time on screen (s)', 'Number', '1.4', '0.5', '6', '0.1', ''),
    ('Labels', 'lPowerPlay', 'Power play', 'Text', 'POWER PLAY', '0', '0', '1', ''),
    ('Labels', 'lGoal', 'Goal banner', 'Text', 'GOAL', '0', '0', '1', ''),
    ('Labels', 'lShots', 'Shots', 'Text', 'SHOTS', '0', '0', '1', ''),
    ('Timers', 'sideHold', 'Side panel (s)', 'Number', '5', '1', '20', '0.5', 'How long goal and player info stays up.'),
    ('Timers', 'shotsHold', 'Other stats (s)', 'Number', '4', '1', '20', '0.5', 'How long another stat replaces shots.'),
]

_SPECS = {'espn': ESPN_SPECS, 'prime': PRIME_SPECS}


def style_info(style):
    """{'id', 'name', 'movie'} for a style id (EA default or an editable style); SuiteError for unknown."""
    key = str(style or '').strip().lower()
    if key == DEFAULT_STYLE_ID:
        return dict(DEFAULT_STYLE)
    for item in STYLES:
        if item['id'] == key:
            return dict(item)
    raise SuiteError(STYLE_ERROR, 'style')


def is_default_style(style):
    return str(style or '').strip().lower() == DEFAULT_STYLE_ID


def style_name(style):
    return style_info(style)['name']


def style_movie_name(style):
    info = style_info(style)
    if not info.get('movie'):
        raise SuiteError('EA default has no style movie file.', 'style')
    return info['movie']


def styles():
    """Style options for the UI: EA default first, then ESPN+ and NHL on Prime Video."""
    return [dict(DEFAULT_STYLE)] + [dict(s) for s in STYLES]


def specs(style):
    """Descriptor tuples (group, key, label, kind, default, min, max, step, tip) for an editable style."""
    sid = style_info(style)['id']
    if sid not in _SPECS:
        raise SuiteError('EA default has no editable settings.', 'style')
    return list(_SPECS[sid])


def descriptors(style):
    """Descriptor dicts for a style (no current values)."""
    out = []
    for group, key, label, kind, default, minv, maxv, step, tip in specs(style):
        out.append({'group': group, 'key': key, 'label': label, 'kind': kind, 'default': default,
                    'min': minv, 'max': maxv, 'step': step, 'tip': tip})
    return out


# --- Normalisation ----------------------------------------------------------------------------------------------------
_HEX_DIGITS = '0123456789ABCDEFabcdef'


def _format_number(value):
    text = f'{float(value):.3f}'.rstrip('0').rstrip('.')
    if text in ('', '-0'):
        return '0'
    return text


def _spec_defaults(spec):
    if isinstance(spec, dict):
        return (str(spec.get('default', '')), spec.get('min', '0'), spec.get('max', '0'),
                spec.get('step', '1'))
    if isinstance(spec, (list, tuple)) and len(spec) >= 8:
        return (str(spec[4]), spec[5], spec[6], spec[7])
    raise SuiteError('That scorebug setting is not valid.', 'setting')


def normalise_colour(value):
    """Uppercase 6-hex colour from '#abc', '0x12ab', 'AABBCC', or None when invalid."""
    if not isinstance(value, str):
        return None
    s = value.strip()
    if s.startswith('#'):
        s = s[1:]
    if s[:2].lower() == '0x':
        s = s[2:]
    if not (1 <= len(s) <= 6):
        return None
    if any(ch not in _HEX_DIGITS for ch in s):
        return None
    return s.upper().zfill(6)


def normalise(kind, value, spec, current=None):
    """Normalise one scorebug setting value; invalid input keeps ``current`` (or the default)."""
    default, minv, maxv, step = _spec_defaults(spec)
    keep = default if current is None else str(current)
    kind = str(kind or '')
    if kind == 'Colour':
        got = normalise_colour(value)
        return got if got is not None else keep
    if kind == 'Number':
        try:
            number = float(str(value).strip())
        except (TypeError, ValueError):
            return keep
        if not math.isfinite(number):
            return keep
        try:
            lo = float(minv)
            hi = float(maxv)
            st = float(step)
        except (TypeError, ValueError):
            return keep
        if st <= 0:
            st = 1.0
        snapped = round(max(lo, min(hi, number)) / st) * st
        snapped = max(lo, min(hi, snapped))
        try:
            return _format_number(snapped)
        except (TypeError, ValueError, OverflowError):
            return keep
    if kind == 'Flag':
        if value is True:
            return '1'
        if value is False:
            return '0'
        return '1' if str(value) in ('1', 'true', 'True') else '0'
    if kind == 'Text':
        text = '' if value is None else str(value)
        text = text.upper()
        filtered = ''.join(ch for ch in text if ' ' <= ch <= '~' and ch not in ';=|')
        return filtered if filtered else default
    return keep


normalize = normalise


def _clean_abbr(abbr):
    text = str(abbr or '').upper()
    cleaned = ''.join(ch for ch in text if ch.isascii() and ch.isalnum())
    return cleaned[:4]


class Settings:
    """One scorebug style's edited values and team colour overrides (only non-default stored)."""

    def __init__(self, style='espn'):
        self.style = style_info(style)['id']
        if self.style not in _SPECS:
            raise SuiteError('EA default has no editable settings.', 'style')
        self._tuple = _SPECS[self.style]
        self._map = {}
        for group, key, label, kind, default, minv, maxv, step, tip in self._tuple:
            self._map[key] = {'group': group, 'key': key, 'label': label, 'kind': kind,
                              'default': default, 'min': minv, 'max': maxv, 'step': step,
                              'tip': tip}
        self.values = {}
        self.team_colours = []

    @property
    def changed_count(self):
        return len(self.values)

    def descriptor(self, key):
        return self._map.get(key)

    def keys(self):
        return [row[1] for row in self._tuple]

    def get(self, key):
        desc = self._map.get(key)
        if desc is None:
            return ''
        return self.values.get(key, desc['default'])

    def set(self, key, value):
        desc = self._map.get(str(key)) if isinstance(key, str) else None
        if desc is None:
            return None
        current = self.values.get(desc['key'], desc['default'])
        new = normalise(desc['kind'], value, desc, current)
        if new == desc['default']:
            self.values.pop(desc['key'], None)
        else:
            self.values[desc['key']] = new
        return new

    def reset(self):
        self.values.clear()
        self.team_colours.clear()
        return self

    reset_all = reset

    def team_colour(self, abbr, primary, secondary):
        """Set/clear one team's colours; returns True when stored, False when cleared/invalid."""
        clean = _clean_abbr(abbr)
        if not clean:
            return False
        self.team_colours = [c for c in self.team_colours if c[0] != clean]
        if primary is None or str(primary).strip() == '':
            return False
        p = normalise_colour(str(primary))
        if p is None:
            return False
        s = normalise_colour(str(secondary)) if secondary is not None else None
        if s is None:
            return False
        self.team_colours.append([clean, p, s])
        return True

    set_team_colour = team_colour

    def colour_for(self, abbr):
        clean = _clean_abbr(abbr)
        for row in self.team_colours:
            if row[0] == clean:
                return row[1], row[2]
        return None

    def ordered_values(self):
        out = {}
        for row in self._tuple:
            key = row[1]
            if key in self.values:
                out[key] = self.values[key]
        return out

    def to_dict(self):
        return {'Style': self.style, 'Values': self.ordered_values(),
                'TeamColours': [list(c) for c in self.team_colours]}


def setting_groups(style, settings=None):
    """UI-shaped groups: [{group, items:[{key,label,kind,value,default,min,max,step,tip,changed}]}]."""
    s = settings if isinstance(settings, Settings) else Settings(style)
    out = []
    index = {}
    for group, key, label, kind, default, minv, maxv, step, tip in specs(style):
        value = s.get(key)
        item = {'key': key, 'label': label, 'kind': kind, 'value': value, 'default': default,
                'min': minv, 'max': maxv, 'step': step, 'tip': tip, 'changed': value != default}
        if group not in index:
            index[group] = {'group': group, 'items': []}
            out.append(index[group])
        index[group]['items'].append(item)
    return out


def settings_string(settings):
    """The movie block text: non-default values in descriptor order, then teamColors."""
    if not isinstance(settings, Settings):
        raise SuiteError('That scorebug setting is not valid.', 'setting')
    parts = []
    for row in _SPECS[settings.style]:
        key = row[1]
        kind = row[3]
        if key in settings.values:
            value = settings.values[key]
            if kind == 'Colour':
                parts.append(f'{key}=0x{value}')
            else:
                parts.append(f'{key}={value}')
    if settings.team_colours:
        items = [f'{abbr}:{p}:{s}' for abbr, p, s in settings.team_colours]
        parts.append('teamColors=' + '|'.join(items))
    return ';'.join(parts)


def settings_equal(style, settings, game_text):
    """True when the editable Settings match the settings text stored in the game."""
    if not isinstance(settings, Settings):
        return False
    try:
        sid = style_info(style)['id']
        if settings.style != sid or sid not in STYLE_IDS:
            return False
        other = from_settings_string(sid, game_text)
        if settings.ordered_values() != other.ordered_values():
            return False
        return (sorted(tuple(c) for c in settings.team_colours)
                == sorted(tuple(c) for c in other.team_colours))
    except SuiteError:
        return False


def from_settings_string(style, text):
    """Parse a settings string into a Settings object (unknown keys and malformed parts ignored)."""
    s = Settings(style)
    if text is None:
        return s
    for part in str(text).split(';'):
        if '=' not in part:
            continue
        key, value = part.split('=', 1)
        key = key.strip()
        if not key:
            continue
        if key == 'teamColors':
            if not value.strip():
                s.team_colours.clear()
                continue
            for item in value.split('|'):
                if not item:
                    continue
                bits = item.split(':')
                if len(bits) >= 3:
                    s.team_colour(bits[0], bits[1], bits[2])
            continue
        if s.descriptor(key) is not None:
            s.set(key, value)
    return s


def settings_to_json(settings, *, indent=2):
    """Stored JSON text for a style's settings file."""
    if not isinstance(settings, Settings):
        raise SuiteError('That scorebug setting is not valid.', 'setting')
    return json.dumps(settings.to_dict(), ensure_ascii=False, indent=indent)


def settings_from_json(style, data):
    """Load Settings from stored JSON text/bytes or an already parsed dict."""
    obj = data
    if isinstance(data, (bytes, bytearray)):
        try:
            obj = json.loads(bytes(data).decode('utf-8-sig'))
        except (ValueError, UnicodeDecodeError) as exc:
            raise SuiteError('The scorebug settings file could not be read.', 'settings_json') from exc
    elif isinstance(data, str):
        try:
            obj = json.loads(data)
        except ValueError as exc:
            raise SuiteError('The scorebug settings file could not be read.', 'settings_json') from exc
    if not isinstance(obj, dict):
        raise SuiteError('The scorebug settings file could not be read.', 'settings_json')
    if style is None:
        raw_style = obj.get('Style')
        sid = str(raw_style).lower() if isinstance(raw_style, str) else ''
        style = sid if sid in STYLE_IDS else 'espn'
    s = Settings(style)
    values = obj.get('Values')
    if isinstance(values, dict):
        for key, value in values.items():
            if isinstance(value, str):
                s.set(str(key), value)
            elif value is None:
                continue
            elif isinstance(value, bool):
                s.set(str(key), '1' if value else '0')
            else:
                s.set(str(key), str(value))
    colours = obj.get('TeamColours')
    if isinstance(colours, (list, tuple)):
        for item in colours:
            if isinstance(item, (list, tuple)) and len(item) >= 3:
                s.team_colour(item[0], item[1], item[2])
    return s


def default_settings_path(style):
    return paths.app_path('suite', 'scorebug', style_info(style)['id'] + '.json')


def save_settings(settings, path=None):
    """Write the style's settings JSON atomically (only on an explicit user action)."""
    if not isinstance(settings, Settings):
        raise SuiteError('That scorebug setting is not valid.', 'setting')
    target = os.fspath(path) if path is not None else default_settings_path(settings.style)
    folder = os.path.dirname(os.path.abspath(target))
    os.makedirs(folder, exist_ok=True)
    write_atomic(target, settings_to_json(settings).encode('utf-8'))
    return target


def load_settings(style, path=None):
    """Read a style's saved settings JSON; a missing file gives fresh defaults."""
    sid = style_info(style)['id']
    target = os.fspath(path) if path is not None else default_settings_path(sid)
    try:
        with open(target, 'rb') as f:
            data = f.read()
    except OSError:
        return Settings(sid)
    return settings_from_json(sid, data)


# --- Movie settings block (#NHL24KIT_CFG#) ---------------------------------------------------------------------------
MOVIE_MAGIC = ('CFX', 'CWS', 'GFX', 'FWS')
MAX_MOVIE_EXTRACT = 64 * 1024 * 1024
BLOCK_MARK = b'#NHL24KIT_CFG#'
BLOCK_PREFIX = b'\x80\x20'
BLOCK_LEN = 4096

MSG_NOT_MOVIE = 'Not a Scaleform/Flash movie.'
MSG_MOVIE_DAMAGED = 'This movie could not be unpacked; it may be damaged.'
MSG_NO_BLOCK = 'This movie has no scorebug settings block (it is not one of the custom scorebugs).'
MSG_SETTINGS_ASCII = 'Scorebug settings must be plain ASCII text.'
MSG_SETTINGS_LONG = 'Scorebug settings are too long ({n} of 4096 characters).'


def unpack_movie(movie):
    """Return (8-byte header, body); CFX/CWS bodies are zlib-compressed, GFX/FWS are raw."""
    data = bytes(movie or b'')
    if len(data) < 3:
        raise SuiteError(MSG_NOT_MOVIE, 'movie')
    try:
        magic = data[:3].decode('ascii')
    except UnicodeDecodeError as exc:
        raise SuiteError(MSG_NOT_MOVIE, 'movie') from exc
    if magic not in MOVIE_MAGIC:
        raise SuiteError(MSG_NOT_MOVIE, 'movie')
    if len(data) < 8:
        raise SuiteError(MSG_MOVIE_DAMAGED, 'movie')
    header = data[:8]
    if magic in ('CFX', 'CWS'):
        if len(data) - 8 > MAX_MOVIE_EXTRACT:
            raise SuiteError(MSG_MOVIE_DAMAGED, 'movie')
        try:
            dec = zlib.decompressobj()
            body = dec.decompress(data[8:], MAX_MOVIE_EXTRACT + 1)
            if len(body) > MAX_MOVIE_EXTRACT or dec.unconsumed_tail:
                raise SuiteError(MSG_MOVIE_DAMAGED, 'movie')
            tail = dec.flush()
            if len(body) + len(tail) > MAX_MOVIE_EXTRACT:
                raise SuiteError(MSG_MOVIE_DAMAGED, 'movie')
            body += tail
            if not dec.eof:
                raise SuiteError(MSG_MOVIE_DAMAGED, 'movie')
        except zlib.error as exc:
            raise SuiteError(MSG_MOVIE_DAMAGED, 'movie') from exc
        return header, body
    if len(data) - 8 > MAX_MOVIE_EXTRACT:
        raise SuiteError(MSG_MOVIE_DAMAGED, 'movie')
    return header, data[8:]


def find_block(body):
    """First valid marker position (prefix + room for 4096 bytes); decoy markers are skipped."""
    data = bytes(body or b'')
    start = 0
    while True:
        pos = data.find(BLOCK_MARK, start)
        if pos < 0:
            return -1
        if pos >= 2 and data[pos - 2:pos] == BLOCK_PREFIX and pos + BLOCK_LEN <= len(data):
            return pos
        start = pos + 1


def read_settings(movie):
    """Read the settings text from a movie's marker block."""
    _header, body = unpack_movie(movie)
    pos = find_block(body)
    if pos < 0:
        raise SuiteError(MSG_NO_BLOCK, 'no_block')
    return body[pos + len(BLOCK_MARK):pos + BLOCK_LEN].decode('ascii', errors='replace').rstrip()


def write_settings(movie, settings):
    """Write a settings string into a movie's block and return the rebuilt movie bytes."""
    text = settings if isinstance(settings, str) else str(settings)
    if any(ord(ch) < 0x20 or ord(ch) > 0x7E for ch in text):
        raise SuiteError(MSG_SETTINGS_ASCII, 'settings_ascii')
    full = '#NHL24KIT_CFG#' + text
    if len(full) > BLOCK_LEN:
        raise SuiteError(MSG_SETTINGS_LONG.format(n=len(full)), 'settings_long')
    header, body = unpack_movie(movie)
    pos = find_block(body)
    if pos < 0:
        raise SuiteError(MSG_NO_BLOCK, 'no_block')
    payload = full.encode('ascii')
    payload += b' ' * (BLOCK_LEN - len(payload))
    out = bytearray(body)
    out[pos:pos + BLOCK_LEN] = payload
    if header[0] == 0x43:                     # 'C' = CFX / CWS: recompress the edited body
        return header + zlib.compress(bytes(out), 9)
    return header + bytes(out)


def fingerprint(movie):
    """SHA-256 hex of the movie body with the 4096-byte settings block zeroed."""
    _header, body = unpack_movie(movie)
    data = bytearray(body)
    pos = find_block(data)
    if pos >= 0:
        data[pos:pos + BLOCK_LEN] = b'\x00' * BLOCK_LEN
    return hashlib.sha256(bytes(data)).hexdigest()


# --- .nhl24bug packs --------------------------------------------------------------------------------------------------
PACK_READ_CAP = 32 * 1024 * 1024          # total uncompressed zip reads at most 32 MiB
PREVIEW_READ_CAP = 8_388_608              # preview.png only read when 0 < size < 8 MiB

MSG_PACK_NOT = 'This is not a scorebug pack (no pack.json).'
MSG_PACK_EMPTY = 'pack.json is empty.'
MSG_PACK_JSON = "This scorebug pack's pack.json could not be read."
MSG_PACK_FORMAT = 'This pack has format {n}; Overtime reads format 1.'


def _zip_open(data_or_path):
    if isinstance(data_or_path, (str, os.PathLike)):
        path = os.fspath(data_or_path)
        return zipfile.ZipFile(path, 'r'), os.path.splitext(os.path.basename(path))[0]
    return zipfile.ZipFile(io.BytesIO(bytes(data_or_path)), 'r'), ''


def _zip_read_bounded(zf, info, limit):
    """Read a zip entry, never more than ``limit`` bytes (0 when over limit)."""
    if info.file_size <= 0:
        return b''
    if info.file_size > limit:
        return None
    with zf.open(info, 'r') as fp:
        chunks = []
        total = 0
        while True:
            piece = fp.read(min(65536, limit + 1 - total))
            if not piece:
                break
            total += len(piece)
            if total > limit:
                return None
            chunks.append(piece)
    return b''.join(chunks)


def pack_read(data_or_path, *, filename=None):
    """Read a .nhl24bug pack (path or bytes) into {name, author, style, settings, preview_png, mods, format}."""
    try:
        zf, fallback_name = _zip_open(data_or_path)
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        raise SuiteError(MSG_PACK_NOT, 'pack') from exc
    if filename:
        fallback_name = str(filename)
    try:
        with zf:
            try:
                info = zf.getinfo('pack.json')
            except KeyError as exc:
                raise SuiteError(MSG_PACK_NOT, 'pack') from exc
            if info.file_size == 0:
                raise SuiteError(MSG_PACK_EMPTY, 'pack_empty')
            raw = _zip_read_bounded(zf, info, PACK_READ_CAP)
            if raw is None:
                raise SuiteError(MSG_PACK_JSON, 'pack_json')
            if len(raw) == 0:
                raise SuiteError(MSG_PACK_EMPTY, 'pack_empty')
            try:
                obj = json.loads(raw.decode('utf-8-sig'))
            except (ValueError, UnicodeDecodeError) as exc:
                raise SuiteError(MSG_PACK_JSON, 'pack_json') from exc
            if not isinstance(obj, dict):
                raise SuiteError(MSG_PACK_JSON, 'pack_json')
            fmt = obj.get('Format')
            if isinstance(fmt, bool) or not isinstance(fmt, int):
                raise SuiteError(MSG_PACK_JSON, 'pack_json')
            if fmt > 1:
                raise SuiteError(MSG_PACK_FORMAT.format(n=fmt), 'pack_format')
            name = obj.get('Name')
            if not isinstance(name, str) or not name:
                name = fallback_name
            author = obj.get('Author')
            author = author if isinstance(author, str) else ''
            scorebug = obj.get('Scorebug')
            scorebug = scorebug if isinstance(scorebug, dict) else {}
            raw_style = scorebug.get('Style')
            sid = raw_style.strip().lower() if isinstance(raw_style, str) else ''
            if sid not in STYLE_IDS:
                sid = STYLE_IDS[0]
            settings = Settings(sid)
            values = scorebug.get('Values')
            if isinstance(values, dict):
                for key, value in values.items():
                    if isinstance(value, str):
                        settings.set(str(key), value)
                    elif value is None:
                        continue
                    elif isinstance(value, bool):
                        settings.set(str(key), '1' if value else '0')
                    else:
                        settings.set(str(key), str(value))
            colours = scorebug.get('TeamColours')
            if isinstance(colours, (list, tuple)):
                for item in colours:
                    if isinstance(item, (list, tuple)) and len(item) >= 3:
                        settings.team_colour(item[0], item[1], item[2])
            mods = obj.get('Mods')
            mods = mods if isinstance(mods, list) else []
            preview = None
            remaining = PACK_READ_CAP - len(raw)
            try:
                pinfo = zf.getinfo('preview.png')
            except KeyError:
                pinfo = None
            if (pinfo is not None and 0 < pinfo.file_size < PREVIEW_READ_CAP
                    and pinfo.file_size <= remaining):
                preview = _zip_read_bounded(zf, pinfo, min(PREVIEW_READ_CAP - 1, remaining))
                if preview is not None and len(preview) == 0:
                    preview = None
            return {'name': name, 'author': author, 'style': sid, 'settings': settings,
                    'preview_png': preview, 'mods': mods, 'format': fmt}
    except SuiteError:
        raise
    except (zipfile.BadZipFile, OSError, RuntimeError, zlib.error, EOFError) as exc:
        raise SuiteError(MSG_PACK_JSON, 'pack_json') from exc


def pack_write(path, name, author, style, settings, preview_png=None, mods=None):
    """Write a .nhl24bug pack (format 1) atomically; returns the manifest dict written."""
    info = style_info(style)
    if info['id'] not in STYLE_IDS:
        raise SuiteError(STYLE_ERROR, 'style')
    if not isinstance(settings, Settings):
        raise SuiteError('That scorebug setting is not valid.', 'setting')
    manifest = {
        'Format': 1,
        'Name': str(name or ''),
        'Author': str(author or ''),
        'Created': time.strftime('%Y-%m-%d %H:%M'),
        'Scorebug': {
            'Style': info['id'],
            'Values': settings.ordered_values(),
            'TeamColours': [list(c) for c in settings.team_colours],
        },
        'Mods': list(mods) if isinstance(mods, list) else [],
    }
    payload = json.dumps(manifest, ensure_ascii=False, indent=2).encode('utf-8')
    target = os.fspath(path)
    tmp = target + TMP_SUFFIX
    try:
        with zipfile.ZipFile(tmp, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr('pack.json', payload)
            if preview_png is not None:
                zf.writestr('preview.png', bytes(preview_png), compress_type=zipfile.ZIP_STORED)
        os.replace(tmp, target)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return manifest


def default_export_name(style):
    """Suggested pack filename: '<Name with + -> Plus> scorebug.nhl24bug'."""
    info = style_info(style)
    return info['name'].replace('+', ' Plus') + ' scorebug.nhl24bug'


# --- Style template, user style-movie sourcing, apply and read ------------------------------------------------------
GAME_FILES = (
    'nhl/ui/swf_assets/kettle/overlays/scoreclock/scoreclock.gfx',
    'nhl/ui/swf_assets/kettle/overlays/scoreclock/score_clock.gfx',
)
MSG_TEMPLATE_MISSING = ('The scorebug movie for {name} is missing from Overtime. Reinstall Overtime or put '
                        'score_clock_{id}.gfx in the Suite style folder to write it to the game.')
MSG_TEMPLATE_NO_BLOCK = ('The scorebug movie for {name} has no settings block. Choose '
                         'score_clock_{id}.gfx from a bundled/custom scorebug.')
TEMPLATE_NOTE_OK = 'Your own score_clock_{id}.gfx is used to write the scorebug to the game.'
TEMPLATE_NOTE_BUNDLED = 'The bundled score_clock_{id}.gfx is used to write the scorebug to the game.'
TEMPLATE_NOTE_DEFAULT = ("EA's default scorebug is the game's original scorebug. Overtime restores it from its saved "
                         'copy; no style movie is needed.')
PREVIEW_NOTE_DEFAULT = "EA's default scorebug is drawn by the game; Overtime has no preview for it."
MSG_DEFAULT_UNAVAILABLE = (
    "Overtime has not saved the EA default scorebug for this game yet. Apply ESPN+ or NHL on Prime Video once "
    "first to save it, or use Suite -> Mods & restore -> Restore stock (which undoes all Overtime changes).")
MSG_DEFAULT_ALREADY = "The game already has EA's default scorebug. Nothing was changed."
MSG_DEFAULT_RESTORED = "Restored EA's default scorebug in the game."
MSG_STOCK_DAMAGED = ("Overtime's saved EA default scorebug backup is missing or damaged. Apply ESPN+ or NHL on "
                     "Prime Video once from a stock game to save it again.")
MSG_STOCK = "The game's own scorebug is in the game files."
MSG_ALREADY = 'The game already has this scorebug movie. Nothing was changed.'
MSG_IN_GAME_KNOWN = 'In the game now: {name}, {n} changed setting(s).'
MSG_IN_GAME_UNKNOWN = 'In the game now: a custom scorebug Overtime has no style movie for.'


TEMPLATE_NOTE_SOURCED = ('Your own score_clock_{id}.gfx will be read from your Centre Ice suite files (or the '
                         'game legacy movie) when you write the scorebug to the game.')
TEMPLATE_NOTE_GAME = ('No custom style movie file was found; Overtime will try the game legacy scoreclock movie '
                      'when you write the scorebug to the game.')


def template(style, style_dir=None, *, dirs=None, env=None):
    """{'path', 'exists', 'ok', 'problem', 'note'} for the user's own style movie source.

    Checks the chosen style folder first, then the cache, env paths, the bundled style movie, fixed Centre Ice/app
    source folders and finally the game legacy movie (read-only, nothing is written or hashed here)."""
    info = style_info(style)
    sid = info['id']
    if sid == DEFAULT_STYLE_ID:
        return {'path': '', 'exists': False, 'ok': True, 'problem': '',
                'note': TEMPLATE_NOTE_DEFAULT, 'source': 'default'}
    result = {'path': '', 'exists': False, 'ok': False, 'problem': '', 'note': '', 'source': ''}
    if style_dir and is_s_path(style_dir):
        folder = os.fspath(style_dir)
        result.update(path=os.path.join(folder, info['movie']), problem=MSG_S_DRIVE, source='folder')
        return result
    folder = os.fspath(style_dir) if style_dir else paths.app_path('suite', 'scorebug')
    path = os.path.join(folder, info['movie'])
    result['path'] = path
    if os.path.isfile(path):
        result['exists'] = True
        result['source'] = 'folder'
        try:
            data = _read_movie_file(path)
            _header, body = unpack_movie(data) if data is not None else (b'', b'')
            ok = data is not None and find_block(body) >= 0
        except SuiteError:
            ok = False
        if ok:
            result['ok'] = True
            result['note'] = TEMPLATE_NOTE_OK.format(id=sid)
        else:
            result['problem'] = MSG_TEMPLATE_NO_BLOCK.format(name=info['name'], id=sid)
        return result
    # Not in the chosen folder: report whether the automatic sources will find it (without caching/writing).
    cache_path = _cache_movie_path(sid)
    cache_data = _read_movie_file(cache_path)
    if cache_data is not None and _valid_style_movie(cache_data):
        result.update(path=cache_path, exists=True, ok=True, problem='',
                      note=TEMPLATE_NOTE_OK.format(id=sid), source='cache')
        return result
    environment = os.environ if env is None else env
    explicit_values = [environment.get(name, '') for name in ENV_NAMES if environment.get(name, '')]
    for value in explicit_values:
        if not value or is_s_path(value):
            continue
        data, source, exe = _movie_from_path_value(value, sid)
        if data is not None:
            shown = exe if source == 'suite' else _display_source_path(value, sid)
            result.update(path=shown, exists=True, ok=True, problem='',
                          note=TEMPLATE_NOTE_SOURCED.format(id=sid), source=source)
            return result
    bundled_path = _bundled_movie_path(sid)
    if os.path.isfile(bundled_path):
        if _bundled_movie(sid) is not None:
            result.update(path=bundled_path, exists=True, ok=True, problem='',
                          note=TEMPLATE_NOTE_BUNDLED.format(id=sid), source='bundled')
        else:
            result.update(path=bundled_path, exists=True, ok=False,
                          problem=MSG_TEMPLATE_NO_BLOCK.format(name=info['name'], id=sid), source='bundled')
        return result
    folders = _default_suite_dirs() if dirs is None else list(dirs)
    for value in folders:
        if not value or is_s_path(value):
            continue
        data, source, exe = _movie_from_path_value(value, sid)
        if data is not None:
            shown = exe if source == 'suite' else _display_source_path(value, sid)
            result.update(path=shown, exists=True, ok=True, problem='',
                          note=TEMPLATE_NOTE_SOURCED.format(id=sid), source=source)
            return result
    result['problem'] = TEMPLATE_NOTE_GAME
    return result


def _display_source_path(value, style):
    path = os.path.abspath(os.path.expanduser(str(value)))
    if os.path.isdir(path):
        return os.path.join(path, style_movie_name(style))
    return path


# Style-movie sourcing: the two style movies are bundled in assets/scorebug/score_clock_<id>.gfx.
# Optional overrides: a user style folder, the user's own CenterIceModdingSuite.exe .NET single-file
# bundle (read-only, never executed) and the game's legacy scoreclock movie. User-sourced movies are
# cached in app data.
BUNDLE_SIG = bytes.fromhex(
    '8b1202b96a612038727b930214d7a03213f5b9e6efae3318ee3b2dce24b36aae')
EXE_NAME = 'CenterIceModdingSuite.exe'
ENV_NAMES = ('OT24_CENTRE_ICE_SUITE', 'OT24_CENTRE_ICE_EXE', 'OT24_CENTRE_ICE_DIR',
             'OT24_SUITE_EXE')
BUNDLE_ENTRIES = {
    'espn': 'data/scorebug/score_clock_espn.gfx',
    'prime': 'data/scorebug/score_clock_prime.gfx',
}
STYLE_MOVIE_MISSING = (
    'The scorebug style movie could not be found. Reinstall Overtime or put score_clock_espn.gfx / '
    'score_clock_prime.gfx in the Suite style folder, then try again.')
MAX_BUNDLE_ENTRIES = 100000
MAX_ENTRY_PATH = 4096
_BUNDLE_SCAN_CHUNK = 1 << 20


def _read_7bit_len(f, limit=MAX_ENTRY_PATH):
    value = 0
    shift = 0
    while True:
        raw = f.read(1)
        if not raw:
            raise ValueError('truncated 7-bit length')
        byte = raw[0]
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            break
        shift += 7
        if shift > 35:
            raise ValueError('7-bit length too long')
    if value > limit:
        raise ValueError('7-bit length too large')
    return value


def _parse_bundle_at(f, header_offset, file_size):
    """Parse one .NET single-file bundle header at header_offset; raises ValueError on bad data."""
    f.seek(header_offset)
    fixed = f.read(12)
    if len(fixed) < 12:
        raise ValueError('header truncated')
    major, minor, count = struct.unpack('<III', fixed)
    if not (1 <= major <= 32 and 0 <= minor <= 32 and 1 <= count <= MAX_BUNDLE_ENTRIES):
        raise ValueError('implausible bundle header')
    id_len = _read_7bit_len(f, 4096)
    bundle_id_raw = f.read(id_len)
    if len(bundle_id_raw) < id_len:
        raise ValueError('bundle id truncated')
    try:
        bundle_id = bundle_id_raw.decode('utf-8')
    except UnicodeDecodeError as exc:
        raise ValueError('bundle id not utf-8') from exc
    tail = f.read(40)
    if len(tail) < 40:
        raise ValueError('header tail truncated')
    deps_off, deps_size, rc_off, rc_size, flags = struct.unpack('<QQQQQ', tail)
    for off, size in ((deps_off, deps_size), (rc_off, rc_size)):
        if size and (off < 0 or off + size > file_size):
            raise ValueError('bundle metadata out of bounds')
    entries = []
    for _ in range(count):
        head = f.read(25)
        if len(head) < 25:
            raise ValueError('entry truncated')
        off, size, compressed_size, etype = struct.unpack('<QQQB', head)
        path_len = _read_7bit_len(f, MAX_ENTRY_PATH)
        path_raw = f.read(path_len)
        if len(path_raw) < path_len:
            raise ValueError('entry path truncated')
        try:
            path = path_raw.decode('utf-8')
        except UnicodeDecodeError as exc:
            raise ValueError('entry path not utf-8') from exc
        if not path:
            raise ValueError('empty entry path')
        stored = compressed_size or size
        if off < 0 or size < 0 or compressed_size < 0 or off + stored > file_size:
            raise ValueError('entry out of bounds')
        if size > 1024 * 1024 * 1024:
            raise ValueError('entry too large')
        entries.append({'path': path, 'path_norm': path.replace('\\', '/').lower(),
                        'offset': off, 'size': size, 'compressed_size': compressed_size,
                        'type': etype})
    return {'header_offset': header_offset, 'major': major, 'minor': minor,
            'bundle_id': bundle_id, 'flags': flags, 'entries': entries}


def _bundle_signature_offsets(f, file_size):
    hits = []
    overlap = len(BUNDLE_SIG) - 1
    prev = b''
    pos = 0
    f.seek(0)
    while pos < file_size:
        chunk = f.read(min(_BUNDLE_SCAN_CHUNK, file_size - pos))
        if not chunk:
            break
        data = prev + chunk
        base = pos - len(prev)
        start = 0
        while True:
            idx = data.find(BUNDLE_SIG, start)
            if idx < 0:
                break
            hits.append(base + idx)
            start = idx + 1
        prev = data[-overlap:] if len(data) >= overlap else data
        pos += len(chunk)
    return hits


def _read_bundle_entry_data(f, entry, file_size):
    size = int(entry['size'])
    compressed_size = int(entry['compressed_size'])
    offset = int(entry['offset'])
    if size < 0 or size > MAX_MOVIE_EXTRACT:
        raise ValueError('entry too large')
    if offset < 0 or offset + (compressed_size or size) > file_size:
        raise ValueError('entry out of bounds')
    f.seek(offset)
    if compressed_size == 0:
        data = f.read(size)
        if len(data) != size:
            raise ValueError('short bundle read')
        return data
    dec = zlib.decompressobj(-15)
    out = bytearray()
    remaining = compressed_size
    while remaining > 0:
        chunk = f.read(min(1 << 20, remaining))
        if not chunk:
            raise ValueError('short compressed read')
        remaining -= len(chunk)
        piece = dec.decompress(chunk)
        if piece:
            out.extend(piece)
            if len(out) > size:
                raise ValueError('decompressed entry too large')
    piece = dec.flush()
    if piece:
        out.extend(piece)
    if len(out) != size or not dec.eof or dec.unused_data:
        raise ValueError('bad entry deflate stream')
    return bytes(out)


def parse_bundle_exe(exe_path):
    """Entries of the first valid .NET single-file bundle in an exe, or None."""
    path = os.path.abspath(os.path.expanduser(str(exe_path)))
    try:
        with open(path, 'rb') as f:
            f.seek(0, os.SEEK_END)
            file_size = f.tell()
            if file_size < 8:
                return None
            # Quick reject: the signature must exist somewhere in the file.
            if file_size <= 32 * 1024 * 1024:
                f.seek(0)
                if BUNDLE_SIG not in f.read():
                    return None
            for sig_off in _bundle_signature_offsets(f, file_size):
                if sig_off < 8:
                    continue
                f.seek(sig_off - 8)
                raw = f.read(8)
                if len(raw) < 8:
                    continue
                header_offset = struct.unpack('<Q', raw)[0]
                if header_offset <= 0 or header_offset >= file_size:
                    continue
                try:
                    info = _parse_bundle_at(f, header_offset, file_size)
                except (ValueError, OSError, struct.error):
                    continue
                return info
    except OSError:
        return None
    return None


def bundle_entries(exe_path):
    """Entry list from the user's CenterIceModdingSuite.exe bundle ([] when not a bundle)."""
    info = parse_bundle_exe(exe_path)
    return list(info['entries']) if info else []


def extract_bundle_entry(exe_path, entry_name):
    """Read one bundle entry from the user's CenterIceModdingSuite.exe, or None when absent."""
    wanted = str(entry_name or '').replace('\\', '/').lower()
    path = os.path.abspath(os.path.expanduser(str(exe_path)))
    try:
        with open(path, 'rb') as f:
            f.seek(0, os.SEEK_END)
            file_size = f.tell()
            if file_size < 8:
                return None
            for sig_off in _bundle_signature_offsets(f, file_size):
                if sig_off < 8:
                    continue
                f.seek(sig_off - 8)
                raw = f.read(8)
                if len(raw) < 8:
                    continue
                header_offset = struct.unpack('<Q', raw)[0]
                if header_offset <= 0 or header_offset >= file_size:
                    continue
                try:
                    info = _parse_bundle_at(f, header_offset, file_size)
                except (ValueError, OSError, struct.error):
                    continue
                for entry in info['entries']:
                    if entry['path_norm'] == wanted:
                        try:
                            return _read_bundle_entry_data(f, entry, file_size)
                        except (ValueError, zlib.error, OSError):
                            return None
    except OSError:
        return None
    return None


def _default_suite_dirs():
    """Fixed candidate folders only (no drive scanning)."""
    dirs = []
    if getattr(sys, 'frozen', False):
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        dirs.append(exe_dir)
        dirs.append(os.path.join(os.path.dirname(exe_dir), 'Centre Ice Mods'))
    here = os.path.abspath(__file__)
    app_pkg = os.path.dirname(here)              # overtime_roster/app
    pkg = os.path.dirname(app_pkg)               # overtime_roster
    source = os.path.dirname(pkg)                # source
    repo = os.path.dirname(source)               # repo root (or folder beside exe)
    dirs.append(source)
    dirs.append(repo)
    dirs.append(os.path.join(os.path.dirname(repo), 'Centre Ice Mods'))
    try:
        home = paths.home_path()
    except Exception:
        home = ''
    if home:
        dirs.append(home)
        dirs.append(os.path.join(os.path.dirname(home), 'Centre Ice Mods'))
    return dirs


def _find_exe_in_dir(folder):
    if not folder or not os.path.isdir(folder):
        return ''
    exact = os.path.join(folder, EXE_NAME)
    if os.path.isfile(exact):
        return exact
    try:
        for name in os.listdir(folder):
            if name.lower() == EXE_NAME.lower():
                candidate = os.path.join(folder, name)
                if os.path.isfile(candidate):
                    return candidate
    except OSError:
        pass
    return ''


def candidate_suite_exes(explicit=None, *, dirs=None, env=None):
    """Candidate CenterIceModdingSuite.exe paths: explicit/env, app dirs, app home, sibling folder."""
    out = []
    seen = set()

    def add(path):
        if not path:
            return
        key = os.path.normcase(os.path.abspath(path))
        if key not in seen:
            seen.add(key)
            out.append(os.path.abspath(path))

    def from_value(value):
        if isinstance(value, (list, tuple)):
            for item in value:
                from_value(item)
            return
        if not value:
            return
        p = os.path.abspath(os.path.expanduser(str(value)))
        if os.path.isdir(p):
            add(_find_exe_in_dir(p))
        elif os.path.isfile(p) and p.lower().endswith('.exe'):
            add(p)

    from_value(explicit)
    environment = os.environ if env is None else env
    for name in ENV_NAMES:
        from_value(environment.get(name, ''))
    folders = _default_suite_dirs() if dirs is None else list(dirs)
    for folder in folders:
        if not folder:
            continue
        p = os.path.abspath(os.path.expanduser(str(folder)))
        if os.path.isfile(p) and p.lower().endswith('.exe'):
            add(p)
        else:
            add(_find_exe_in_dir(p))
    return out


def _valid_style_movie(data):
    try:
        _header, body = unpack_movie(data)
        return find_block(body) >= 0
    except SuiteError:
        return False


def _cache_movie_path(style, cache_dir=None):
    folder = os.fspath(cache_dir) if cache_dir else paths.app_path('suite', 'scorebug')
    return os.path.join(folder, style_movie_name(style))


def _cache_movie(style, data, cache_dir=None):
    path = _cache_movie_path(style, cache_dir)
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    write_atomic(path, bytes(data))
    return path


def _read_movie_file(path):
    try:
        if not os.path.isfile(path):
            return None
        if os.path.getsize(path) > MAX_MOVIE_EXTRACT:
            return None
        with open(path, 'rb') as f:
            return f.read()
    except OSError:
        return None


def _bundled_movie_path(style):
    return os.path.join(BUNDLED_STYLE_DIR, style_movie_name(style))


def _bundled_movie(style):
    data = _read_movie_file(_bundled_movie_path(style))
    if data is not None and _valid_style_movie(data):
        return data
    return None


def _movie_from_suite_exe(exe_path, style):
    data = extract_bundle_entry(exe_path, BUNDLE_ENTRIES[style])
    if data and _valid_style_movie(data):
        return data
    return None


def _movie_from_path_value(value, style):
    """Try an explicit/env/default folder or file: direct .gfx movie, then CenterIceModdingSuite.exe.

    Returns (bytes, source, exe_path) or (None, '', '') when nothing valid was found.
    """
    if not value or is_s_path(value):
        return None, '', ''
    path = os.path.abspath(os.path.expanduser(str(value)))
    if os.path.isdir(path):
        direct = _read_movie_file(os.path.join(path, style_movie_name(style)))
        if direct is not None and _valid_style_movie(direct):
            return direct, 'folder', path
        exe = _find_exe_in_dir(path)
        if exe:
            data = _movie_from_suite_exe(exe, style)
            if data is not None:
                return data, 'suite', exe
        return None, '', ''
    if os.path.isfile(path):
        if path.lower().endswith('.gfx'):
            data = _read_movie_file(path)
            if data is not None and _valid_style_movie(data):
                return data, 'folder', path
            return None, '', ''
        data = _movie_from_suite_exe(path, style)
        if data is not None:
            return data, 'suite', path
    return None, '', ''


def _style_ids(value):
    if value is None:
        return list(STYLE_IDS)
    if isinstance(value, str):
        try:
            return [style_info(value)['id']]
        except SuiteError:
            return []
    out = []
    for item in value:
        if isinstance(item, dict):
            raw = item.get('id') or item.get('style') or ''
        elif isinstance(item, (list, tuple)):
            raw = item[0] if item else ''
        else:
            raw = item
        try:
            sid = style_info(raw)['id']
        except SuiteError:
            continue
        if sid not in out:
            out.append(sid)
    return out


def source_style_movie(style, *, explicit=None, dirs=None, env=None, cache_dir=None,
                       style_dir=None, game_root=None, index=None, oodle=None):
    """Source the style movie (bundled by default; user-supplied movies are cached in app data).

    Search order: style folder, cache, explicit path(s), env path(s), bundled ESPN+/Prime movie,
    fixed app dirs/app home/sibling Centre Ice Mods folder, then the game's legacy scoreclock files
    when game_root is given. Returns {ok, style, path, source, problem, exe, entry}; never downloads.
    """
    sid = style_info(style)['id']
    if sid == DEFAULT_STYLE_ID:
        return {'ok': False, 'style': sid, 'path': '', 'source': '', 'problem': STYLE_ERROR,
                'exe': '', 'entry': ''}
    movie_name = style_movie_name(sid)
    entry_name = BUNDLE_ENTRIES[sid]

    def ok(path, source, exe=''):
        return {'ok': True, 'style': sid, 'path': path, 'source': source, 'problem': '',
                'exe': exe, 'entry': entry_name if source == 'suite' else ''}

    if style_dir and not is_s_path(style_dir):
        direct = os.path.join(os.fspath(style_dir), movie_name)
        data = _read_movie_file(direct)
        if data is not None and _valid_style_movie(data):
            return ok(direct, 'folder')

    cached = _cache_movie_path(sid, cache_dir)
    data = _read_movie_file(cached)
    if data is not None and _valid_style_movie(data):
        return ok(cached, 'cache')

    # Explicit paths first, then env paths; each may be an exe, a folder, or a .gfx file.
    explicit_values = explicit if isinstance(explicit, (list, tuple)) else ([explicit] if explicit else [])
    for value in explicit_values:
        if is_s_path(value):
            continue
        data, source, exe = _movie_from_path_value(value, sid)
        if data is not None:
            return ok(_cache_movie(sid, data, cache_dir), source, exe)
    environment = os.environ if env is None else env
    for name in ENV_NAMES:
        value = environment.get(name, '')
        if not value or is_s_path(value):
            continue
        data, source, exe = _movie_from_path_value(value, sid)
        if data is not None:
            return ok(_cache_movie(sid, data, cache_dir), source, exe)

    # Bundled style movies shipped in the app (used without needing CenterIceModdingSuite.exe).
    data = _bundled_movie(sid)
    if data is not None:
        return ok(_bundled_movie_path(sid), 'bundled')

    # Optional fixed folders: app dir, app home, sibling Centre Ice Mods folder (no drive scanning).
    folders = _default_suite_dirs() if dirs is None else list(dirs)
    for folder in folders:
        if not folder or is_s_path(folder):
            continue
        data, source, exe = _movie_from_path_value(folder, sid)
        if data is not None:
            return ok(_cache_movie(sid, data, cache_dir), source, exe)

    # Fallback: the game's own legacy scoreclock movies (only when they carry a settings block).
    if game_root and not is_s_path(game_root):
        try:
            from . import suite_gen4b, suite_legacy
            idx = index
            if idx is None:
                idx = suite_gen4b.build_index(str(game_root), oodle=oodle)
            for name in GAME_FILES:
                try:
                    movie = suite_legacy.read_legacy(str(game_root), idx, name, oodle=oodle)
                except SuiteError:
                    continue
                if movie and _valid_style_movie(movie):
                    return ok(_cache_movie(sid, movie, cache_dir), 'game', str(game_root))
        except SuiteError:
            pass

    return {'ok': False, 'style': sid, 'path': '', 'source': '', 'problem': STYLE_MOVIE_MISSING,
            'exe': '', 'entry': entry_name}


ensure_style_movie = source_style_movie


def load_style_movie(style, **kwargs):
    """Bytes of the user's style movie (sourcing/caching it when needed); plain error when missing."""
    res = source_style_movie(style, **kwargs)
    if not res.get('ok'):
        raise SuiteError(res.get('problem') or STYLE_MOVIE_MISSING, 'scorebug_movie')
    with open(res['path'], 'rb') as f:
        return f.read()


def stock_backup_dir(root, stock_dir=None):
    """Where Overtime keeps the game's original EA default scoreclock movies for this game root."""
    if stock_dir is not None:
        folder = os.fspath(stock_dir)
        if is_s_path(folder):
            raise SuiteError(MSG_S_DRIVE, 's_drive')
        return folder
    if is_s_path(root):
        raise SuiteError(MSG_S_DRIVE, 's_drive')
    abs_root = os.path.abspath(str(root))
    key = hashlib.sha1(os.path.normcase(abs_root).encode('utf-8')).hexdigest()[:12]
    return paths.app_path(paths.BACKUPS, 'scorebug-stock', key)


def _load_stock_backup(root, stock_dir=None):
    folder = stock_backup_dir(root, stock_dir)
    meta_path = os.path.join(folder, 'stock.json')
    if not os.path.isfile(meta_path):
        return None
    try:
        with open(meta_path, 'r', encoding='utf-8') as f:
            meta = json.load(f)
        if not isinstance(meta, dict) or meta.get('schema') != 1:
            raise ValueError('schema')
        files = meta.get('files')
        if not isinstance(files, list) or len(files) != len(GAME_FILES):
            raise ValueError('files')
        by_name = {}
        for item in files:
            if not isinstance(item, dict):
                raise ValueError('file item')
            name = item.get('name')
            fname = item.get('file')
            size = item.get('size')
            sha = item.get('sha256')
            if name not in GAME_FILES or fname not in ('0.gfx', '1.gfx'):
                raise ValueError('file name')
            if not isinstance(size, int) or not isinstance(sha, str) or len(sha) != 64:
                raise ValueError('file size')
            path = os.path.join(folder, fname)
            if not os.path.isfile(path) or os.path.getsize(path) > MAX_MOVIE_EXTRACT:
                raise ValueError('file missing')
            with open(path, 'rb') as fh:
                data = fh.read()
            if len(data) != size or hashlib.sha256(data).hexdigest() != sha:
                raise ValueError('file hash')
            by_name[name] = data
        if set(by_name) != set(GAME_FILES):
            raise ValueError('names')
        return by_name
    except (OSError, ValueError, TypeError, UnicodeDecodeError, RecursionError) as exc:
        raise SuiteError(MSG_STOCK_DAMAGED, 'scorebug_default') from exc


def _save_stock_backup(root, movies, stock_dir=None):
    folder = stock_backup_dir(root, stock_dir)
    try:
        os.makedirs(folder, exist_ok=True)
        entries = []
        for i, name in enumerate(GAME_FILES):
            data = bytes(movies[name])
            fname = f'{i}.gfx'
            write_atomic(os.path.join(folder, fname), data)
            entries.append({'name': name, 'file': fname, 'size': len(data),
                            'sha256': hashlib.sha256(data).hexdigest()})
        meta = {'schema': 1, 'root': os.path.abspath(str(root)), 'when': time.time(), 'files': entries}
        write_atomic(os.path.join(folder, 'stock.json'),
                     json.dumps(meta, ensure_ascii=False, indent=2).encode('utf-8'))
    except (OSError, SuiteError) as exc:
        raise SuiteError(f'Overtime could not save the EA default scorebug backup: {exc}. '
                         'Nothing was changed.', 'scorebug_stock') from exc
    return {name: bytes(movies[name]) for name in GAME_FILES}


def read_game_movies(root, index, *, oodle=None, progress=None, cancelled=None, legacy_cache_dir=None):
    from . import suite_legacy
    out = {}
    for i, name in enumerate(GAME_FILES):
        if cancelled is not None and cancelled():
            from .suite_common import Cancelled
            raise Cancelled('Cancelled. Nothing was changed.', 'cancelled')
        if progress is not None:
            try:
                progress(f'Reading {os.path.basename(name)}…', i, len(GAME_FILES))
            except TypeError:
                progress(f'Reading {os.path.basename(name)}…')
        out[name] = suite_legacy.read_legacy(root, index, name, oodle=oodle, progress=progress,
                                             cancelled=cancelled, cache_dir=legacy_cache_dir)
    return out


def _is_stock_movies(movies):
    if not isinstance(movies, dict) or set(movies) != set(GAME_FILES):
        return False
    return all(not _valid_style_movie(movies[name]) for name in GAME_FILES)


def _recover_stock_from_backups(root, index, *, backups_dir=None, oodle=None, progress=None, cancelled=None,
                               legacy_cache_dir=None):
    """Try the oldest active Overtime snapshot (before Overtime first changed the game) for stock movies."""
    from . import suite_common, suite_engine, suite_gen4b, suite_legacy
    backups_dir = backups_dir or paths.app_path(paths.BACKUPS, 'suite')
    try:
        undo = suite_engine.read_undo(root, backups_dir)
    except SuiteError:
        return None
    if undo.get('problem'):
        return None
    for entry in undo.get('entries') or []:
        try:
            snap = suite_engine._load_snapshot(backups_dir, entry['dir'])
            suite_engine._validate_snapshot_copies(snap)
            fresh = {}
            for toc in snap.get('tocs', []):
                rel = toc.get('rel')
                copy_rel = suite_common.norm_rel(toc.get('copy'))
                copy_abs = os.path.join(snap['dir'], *copy_rel.split('\\'))
                with open(copy_abs, 'rb') as f:
                    data = f.read()
                if suite_gen4b.is_layout_toc(data):
                    continue
                fresh[rel] = suite_gen4b.TocFile.load(data, copy_abs)
            movies = {}
            for name in GAME_FILES:
                if cancelled is not None and cancelled():
                    from .suite_common import Cancelled
                    raise Cancelled('Cancelled. Nothing was changed.', 'cancelled')
                movies[name] = suite_legacy.read_legacy(root, index, name, oodle=oodle, fresh_tocs=fresh,
                                                        progress=progress, cancelled=cancelled,
                                                        cache_dir=legacy_cache_dir)
            if _is_stock_movies(movies):
                return movies
        except (OSError, ValueError, TypeError, KeyError, AttributeError, SuiteError):
            continue
    return None


def capture_default(root, index, *, backups_dir=None, stock_dir=None, oodle=None, progress=None, cancelled=None,
                    legacy_cache_dir=None):
    """Save the game's original EA default scoreclock movies before Overtime overwrites them."""
    try:
        existing = _load_stock_backup(root, stock_dir)
        if existing is not None:
            return existing
    except SuiteError:
        existing = None
    movies = read_game_movies(root, index, oodle=oodle, progress=progress, cancelled=cancelled,
                              legacy_cache_dir=legacy_cache_dir)
    if _is_stock_movies(movies):
        return _save_stock_backup(root, movies, stock_dir)
    recovered = _recover_stock_from_backups(root, index, backups_dir=backups_dir, oodle=oodle,
                                            progress=progress, cancelled=cancelled,
                                            legacy_cache_dir=legacy_cache_dir)
    if recovered is not None:
        try:
            return _save_stock_backup(root, recovered, stock_dir)
        except SuiteError:
            return None
    return None


def restore_default(root, index, *, backups_dir=None, stock_dir=None, oodle=None,
                    progress=None, cancelled=None, legacy_cache_dir=None, **tx):
    """Put the original EA default scoreclock movies back into the game."""
    movies = read_game_movies(root, index, oodle=oodle, progress=progress, cancelled=cancelled,
                              legacy_cache_dir=legacy_cache_dir)
    if _is_stock_movies(movies):
        return {'changed': 0, 'noop': True, 'already_default': True, 'style': DEFAULT_STYLE_ID,
                'kind': 'scorebug', 'message': MSG_DEFAULT_ALREADY}
    problem = ''
    stock = None
    try:
        stock = _load_stock_backup(root, stock_dir)
    except SuiteError as exc:
        problem = str(exc)
    if stock is None:
        recovered = _recover_stock_from_backups(root, index, backups_dir=backups_dir, oodle=oodle,
                                                progress=progress, cancelled=cancelled,
                                                legacy_cache_dir=legacy_cache_dir)
        if recovered is not None:
            try:
                stock = _save_stock_backup(root, recovered, stock_dir)
            except SuiteError:
                stock = None
    if stock is None:
        raise SuiteError(problem or MSG_DEFAULT_UNAVAILABLE, 'scorebug_default')
    from . import suite_legacy
    res = suite_legacy.replace_legacy(
        root, index, {name: stock[name] for name in GAME_FILES}, backups_dir=backups_dir,
        oodle=oodle, progress=progress, cancelled=cancelled, kind='scorebug',
        note='Restore the EA default scorebug', **tx)
    if res.get('noop') or not res.get('changed'):
        return {'changed': 0, 'noop': True, 'already_default': True, 'style': DEFAULT_STYLE_ID,
                'kind': 'scorebug', 'message': MSG_DEFAULT_ALREADY}
    out = dict(res)
    out.update({'style': DEFAULT_STYLE_ID, 'restored_default': True, 'message': MSG_DEFAULT_RESTORED})
    return out


def apply(root, index, style, settings, style_movie_bytes, *, backups_dir=None, stock_dir=None,
          oodle=None, progress=None, cancelled=None, legacy_cache_dir=None, **tx):
    """Write the scorebug settings into a style movie and apply both legacy game files."""
    info = style_info(style)
    if info['id'] not in STYLE_IDS:
        raise SuiteError(STYLE_ERROR, 'style')
    if not isinstance(settings, Settings):
        raise SuiteError('That scorebug setting is not valid.', 'setting')
    text = settings_string(settings)
    built = write_settings(bytes(style_movie_bytes or b''), text)
    if read_settings(built) != text:
        raise SuiteError('The scorebug settings did not read back from the movie.', 'scorebug_write')
    capture_default(root, index, backups_dir=backups_dir, stock_dir=stock_dir, oodle=oodle,
                    progress=progress, cancelled=cancelled, legacy_cache_dir=legacy_cache_dir)
    files = {GAME_FILES[0]: built, GAME_FILES[1]: built}
    from . import suite_legacy
    res = suite_legacy.replace_legacy(
        root, index, files, backups_dir=backups_dir, oodle=oodle, progress=progress,
        cancelled=cancelled, kind='scorebug', note=f'Write the {info["name"]} scorebug', **tx)
    if res.get('noop') or not res.get('changed'):
        raise SuiteError(MSG_ALREADY, 'noop')
    out = dict(res)
    out['bytes'] = len(built)
    out['settings_length'] = len(text)
    out['style'] = info['id']
    return out


def read_game(root, index, styles=None, style_dir=None, oodle=None, progress=None, cancelled=None,
              legacy_cache_dir=None):
    """Read the scoreclock movie in the game: {state: none|stock|custom, ...} (read-only)."""
    from . import suite_legacy
    if cancelled is not None and cancelled():
        from .suite_common import Cancelled
        raise Cancelled('Cancelled. Nothing was changed.', 'cancelled')
    try:
        if progress is not None:
            try:
                progress('Reading the scorebug movie…', 0, 1)
            except TypeError:
                progress('Reading the scorebug movie…')
        movie = suite_legacy.read_legacy(root, index, GAME_FILES[0], oodle=oodle, progress=progress,
                                         cancelled=cancelled, cache_dir=legacy_cache_dir)
    except SuiteError as exc:
        if getattr(exc, 'code', '') == 'legacy_missing':
            return {'state': 'none'}
        raise
    try:
        _header, body = unpack_movie(movie)
    except SuiteError:
        return {'state': 'stock', 'text': MSG_STOCK}
    if find_block(body) < 0:
        return {'state': 'stock', 'text': MSG_STOCK}
    text = read_settings(movie)
    ids = _style_ids(styles)
    try:
        got_fp = fingerprint(movie)
    except SuiteError:
        return {'state': 'stock', 'text': MSG_STOCK}
    _cancel = cancelled is not None and cancelled()
    if _cancel:
        from .suite_common import Cancelled
        raise Cancelled('Cancelled. Nothing was changed.', 'cancelled')
    matched = ''
    for sid in ids:
        if sid not in STYLE_IDS:
            continue
        candidates = []
        if style_dir:
            candidates.append(os.path.join(os.fspath(style_dir), style_movie_name(sid)))
        candidates.append(_cache_movie_path(sid))
        candidates.append(_bundled_movie_path(sid))
        seen = set()
        for path in candidates:
            key = os.path.normcase(os.path.abspath(path))
            if key in seen:
                continue
            seen.add(key)
            data = _read_movie_file(path)
            if data is None:
                continue
            try:
                if fingerprint(data) == got_fp:
                    matched = sid
                    break
            except SuiteError:
                continue
        if matched:
            break
    base_style = matched or (ids[0] if ids else STYLE_IDS[0])
    try:
        parsed = from_settings_string(base_style, text)
        changed = len(parsed.values)
    except SuiteError:
        changed = 0
    if matched:
        msg = MSG_IN_GAME_KNOWN.format(name=style_name(matched), n=changed)
    else:
        msg = MSG_IN_GAME_UNKNOWN
    return {'state': 'custom', 'style': matched, 'changed': changed, 'settings': text,
            'text': msg}


# --- Schematic preview (1920x260 RGBA PNG, transparent outside the drawn bug) ------------------------------------------
PREVIEW_W = 1920
PREVIEW_H = 260
PREVIEW_NOTE = "Rough layout preview drawn by Overtime; the game's own scorebug movie draws the real one."

FALLBACK_TEAMS = [
    {'abbr': 'ANA', 'name': 'Anaheim Ducks', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'BOS', 'name': 'Boston Bruins', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'BUF', 'name': 'Buffalo Sabres', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'CGY', 'name': 'Calgary Flames', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'CAR', 'name': 'Carolina Hurricanes', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'CHI', 'name': 'Chicago Blackhawks', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'COL', 'name': 'Colorado Avalanche', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'CBJ', 'name': 'Columbus Blue Jackets', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'DAL', 'name': 'Dallas Stars', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'DET', 'name': 'Detroit Red Wings', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'EDM', 'name': 'Edmonton Oilers', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'FLA', 'name': 'Florida Panthers', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'LAK', 'name': 'Los Angeles Kings', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'MIN', 'name': 'Minnesota Wild', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'MTL', 'name': 'Montreal Canadiens', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'NSH', 'name': 'Nashville Predators', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'NJD', 'name': 'New Jersey Devils', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'NYI', 'name': 'New York Islanders', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'NYR', 'name': 'New York Rangers', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'OTT', 'name': 'Ottawa Senators', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'PHI', 'name': 'Philadelphia Flyers', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'PIT', 'name': 'Pittsburgh Penguins', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'SJS', 'name': 'San Jose Sharks', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'SEA', 'name': 'Seattle Kraken', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'STL', 'name': 'St. Louis Blues', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'TBL', 'name': 'Tampa Bay Lightning', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'TOR', 'name': 'Toronto Maple Leafs', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'UTA', 'name': 'Utah Mammoth', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'VAN', 'name': 'Vancouver Canucks', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'VGK', 'name': 'Vegas Golden Knights', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'WSH', 'name': 'Washington Capitals', 'primary': '333333', 'secondary': '111111'},
    {'abbr': 'WPG', 'name': 'Winnipeg Jets', 'primary': '333333', 'secondary': '111111'},
]


def fallback_teams():
    """The 32-abbreviation public fallback team list (fallback colours, no bundled TSV)."""
    return [dict(t) for t in FALLBACK_TEAMS]


def _rgb(hex_text, default=(51, 51, 51)):
    got = normalise_colour(hex_text)
    if got is None:
        return default
    return int(got[0:2], 16), int(got[2:4], 16), int(got[4:6], 16)


def _rgba(settings, key, default='FFFFFF', alpha=255):
    r, g, b = _rgb(settings.get(key), _rgb(default))
    return (r, g, b, alpha)


def _num(settings, key, default=0.0):
    try:
        return float(settings.get(key))
    except (TypeError, ValueError):
        try:
            return float(default)
        except (TypeError, ValueError):
            return 0.0


def _team_record(raw, by_abbr, fallback=None):
    if isinstance(raw, dict):
        abbr = str(raw.get('abbr') or raw.get('code') or '').upper()[:4]
        base = by_abbr.get(abbr, fallback or {})
        primary = raw.get('primary') if raw.get('primary') is not None else base.get('primary', '333333')
        secondary = raw.get('secondary') if raw.get('secondary') is not None else base.get('secondary', '111111')
        return {'abbr': abbr or base.get('abbr', 'AWY'), 'name': str(raw.get('name') or base.get('name') or ''),
                'primary': normalise_colour(str(primary)) or '333333',
                'secondary': normalise_colour(str(secondary)) or '111111'}
    key = str(raw or '').upper()[:4]
    base = by_abbr.get(key, fallback or FALLBACK_TEAMS[0])
    return {'abbr': base.get('abbr', 'AWY'), 'name': base.get('name', ''),
            'primary': base.get('primary', '333333'), 'secondary': base.get('secondary', '111111')}


def _preview_teams(teams, settings):
    by_abbr = {t['abbr']: dict(t) for t in FALLBACK_TEAMS}
    listed = []
    away_raw = home_raw = None
    if isinstance(teams, dict):
        raw_list = teams.get('list') or teams.get('teams') or []
        if isinstance(raw_list, (list, tuple)):
            listed = list(raw_list)
        away_raw = teams.get('away')
        home_raw = teams.get('home')
    elif isinstance(teams, (list, tuple)):
        listed = list(teams)
    for item in listed:
        if isinstance(item, dict) and (item.get('abbr') or item.get('code')):
            abbr = str(item.get('abbr') or item.get('code')).upper()[:4]
            by_abbr[abbr] = _team_record(item, by_abbr, by_abbr.get(abbr))
    defaults = list(listed[:2]) if len(listed) >= 2 else [FALLBACK_TEAMS[0], FALLBACK_TEAMS[1]]
    away = _team_record(away_raw if away_raw is not None else defaults[0], by_abbr, FALLBACK_TEAMS[0])
    home = _team_record(home_raw if home_raw is not None else defaults[1], by_abbr, FALLBACK_TEAMS[1])
    if away['abbr'] == home['abbr']:
        away = _team_record(None, by_abbr, FALLBACK_TEAMS[0])
        home = _team_record(None, by_abbr, FALLBACK_TEAMS[1])
    for team in (away, home):
        over = settings.colour_for(team['abbr'])
        if over:
            team['primary'], team['secondary'] = over
    return away, home


PREVIEW_PAD = 10


def _preview_scale(size):
    try:
        return max(1, int(round(float(size) / 8.0)))
    except (TypeError, ValueError):
        return 1


def _fit_scale(text, max_w, max_h, desired=1):
    scale = max(1, int(desired))
    max_w = max(1, int(max_w))
    max_h = max(1, int(max_h))
    while scale > 1 and (_text_width(text, scale) > max_w or 7 * scale > max_h):
        scale -= 1
    return scale


def _text_in_box(canvas, bx, by, bw, bh, text, size, rgba, align='left', valign='middle', pad=2):
    """Draw one line of bitmap text inside a box, shrinking the integer scale until it fits."""
    if not text:
        return 1
    bx, by, bw, bh = float(bx), float(by), float(bw), float(bh)
    if bw <= 0 or bh <= 0:
        return 1
    scale = _fit_scale(text, max(1, int(bw - 2 * pad)), max(1, int(bh - 2 * pad)), _preview_scale(size))
    width = _text_width(text, scale)
    height = 7 * scale
    if align == 'center':
        tx = bx + (bw - width) / 2.0
    elif align == 'right':
        tx = bx + bw - pad - width
    else:
        tx = bx + pad
    if valign == 'top':
        ty = by + pad
    elif valign == 'bottom':
        ty = by + bh - pad - height
    else:
        ty = by + (bh - height) / 2.0
    canvas.text(int(round(tx)), int(round(ty)), text, scale, rgba)
    return scale


def _draw_shield(canvas, x, y, size, fill, inner):
    """Small schematic shield/badge for the league block."""
    x, y, size = float(x), float(y), float(size)
    if size <= 0:
        return
    w = max(2, int(round(size)))
    h = max(2, int(round(size * 0.62)))
    canvas.rect(int(round(x)), int(round(y + size * 0.12)), w, h, fill)
    _circle(canvas, x + size / 2.0, y + size * 0.68, size * 0.48, fill)
    iw = max(1, int(round(size * 0.64)))
    ih = max(1, int(round(size * 0.36)))
    canvas.rect(int(round(x + size * 0.18)), int(round(y + size * 0.24)), iw, ih, inner)
    _circle(canvas, x + size / 2.0, y + size * 0.64, size * 0.30, inner)


def _mix(c1, c2, t):
    t = max(0.0, min(1.0, float(t)))
    return (int(round(c1[0] + (c2[0] - c1[0]) * t)),
            int(round(c1[1] + (c2[1] - c1[1]) * t)),
            int(round(c1[2] + (c2[2] - c1[2]) * t)))


def _brighten(colour, factor):
    f = max(0.0, factor)
    return (max(0, min(255, int(round(colour[0] * f)))),
            max(0, min(255, int(round(colour[1] * f)))),
            max(0, min(255, int(round(colour[2] * f)))))


def _draw_gradient(canvas, x, y, w, h, primary, secondary, *, grad_a=None, grad_b=None,
                   segments=24):
    x, y, w, h = int(round(x)), int(round(y)), int(round(w)), int(round(h))
    if w <= 0 or h <= 0:
        return
    steps = max(1, min(w, int(segments)))
    for i in range(steps):
        t = (i + 0.5) / steps
        colour = _mix(primary, secondary, t)
        if grad_a is not None and grad_b is not None:
            value = grad_a + (grad_b - grad_a) * t
            factor = 0.55 + 0.45 * max(0.0, min(1.0, value / 255.0))
            colour = _brighten(colour, factor)
        x0 = x + (i * w) // steps
        x1 = x + ((i + 1) * w) // steps
        if x1 > x0:
            canvas.rect(x0, y, x1 - x0, h, (colour[0], colour[1], colour[2], 255))


def _circle(canvas, cx, cy, radius, rgba):
    cx, cy, radius = int(round(cx)), int(round(cy)), int(round(radius))
    if radius <= 0:
        return
    for dy in range(-radius, radius + 1):
        span = int(math.isqrt(max(0, radius * radius - dy * dy)))
        if span > 0:
            canvas.rect(cx - span, cy + dy, 2 * span + 1, 1, rgba)


def _text_width(text, scale):
    if not text:
        return 0
    return (len(str(text)) * 6 - 1) * max(1, int(scale))


def _text_right(canvas, right, y, text, scale, rgba):
    canvas.text(int(round(right)) - _text_width(text, scale), int(round(y)), text, scale, rgba)


def _text_centre(canvas, cx, y, text, scale, rgba):
    canvas.text(int(round(cx)) - _text_width(text, scale) // 2, int(round(y)), text, scale, rgba)


def _text_mid(canvas, x, top, height, text, scale, rgba):
    y = int(round(top + (height - 7 * max(1, int(scale))) / 2.0))
    canvas.text(int(round(x)), y, text, scale, rgba)


def _text_mid_right(canvas, right, top, height, text, scale, rgba):
    y = int(round(top + (height - 7 * max(1, int(scale))) / 2.0))
    _text_right(canvas, right, y, text, scale, rgba)


def _draw_logo_badge(canvas, cx, cy, size, primary, secondary):
    _circle(canvas, cx, cy, size / 2.0, (secondary[0], secondary[1], secondary[2], 255))
    _circle(canvas, cx, cy, max(1.0, size * 0.30), (primary[0], primary[1], primary[2], 255))


def _draw_espn(settings, away, home):
    x = max(0.0, _num(settings, 'x', 56))
    y = max(0.0, _num(settings, 'y', 40))
    scale = max(0.25, min(4.0, _num(settings, 'scale', 1)))
    row_h = max(8.0, _num(settings, 'rowH', 50) * scale)
    league_w = max(4.0, _num(settings, 'leagueW', 76) * scale)
    clock_w = max(4.0, _num(settings, 'clockW', 100) * scale)
    team_w = max(4.0, _num(settings, 'teamW', 232) * scale)
    shots_w = max(0.0, _num(settings, 'shotsW', 78) * scale)
    bar_h = max(4.0, _num(settings, 'barH', 40) * scale)
    logo_size = max(4.0, _num(settings, 'logoSize', 96) * scale)
    score_inset = max(0.0, _num(settings, 'scoreInset', 36) * scale)
    show_shield = settings.get('showShield') == '1'
    show_espn = settings.get('showEspn') == '1'
    show_row_line = settings.get('showRowLine') == '1'
    c_league = _rgba(settings, 'cLeague', '131313')
    c_clock = _rgba(settings, 'cClock', '3A3A3A')
    c_clock_text = _rgba(settings, 'cClockText', 'EDEDED')
    c_divider = _rgba(settings, 'cDivider', '8E8E8E')
    c_text = _rgba(settings, 'cText', 'FFFFFF')
    c_highlight = _rgba(settings, 'cHighlight', 'F5CF2D')
    c_row_line = _rgba(settings, 'cRowLine', 'DCDCDC')
    c_bar = _rgba(settings, 'cBar', '111111')
    total_h = row_h * 2.0
    total_w = league_w + clock_w + team_w + shots_w
    canvas = suite_image.Canvas(max(2, int(round(x + total_w + PREVIEW_PAD))),
                                max(2, int(round(y + total_h + bar_h + PREVIEW_PAD))),
                                (0, 0, 0, 0))

    # League block (left, spans both rows).
    canvas.rect(round(x), round(y), round(league_w), round(total_h), c_league)
    if show_shield:
        size = min(league_w * 0.62, total_h * 0.34)
        sx = x + (league_w - size) / 2.0
        sy = y + total_h * 0.10 if show_espn else y + (total_h - size) / 2.0
        _draw_shield(canvas, sx, sy, size, c_text, c_league)
    if show_espn:
        word_top = y + total_h * 0.55 if show_shield else y
        word_h = total_h * 0.36 if show_shield else total_h
        _text_in_box(canvas, x, word_top, league_w, word_h, 'ESPN+', max(12.0, row_h * 0.36),
                     c_text, 'center', 'middle', pad=3)

    # Clock block (spans both rows): period over clock, both centred and fitted.
    clock_x = x + league_w
    canvas.rect(round(clock_x), round(y), round(clock_w), round(total_h), c_clock)
    div_w = max(1, round(scale))
    canvas.rect(round(clock_x + clock_w - div_w), round(y), div_w, round(total_h), c_divider)
    top_h = total_h * 0.40
    _text_in_box(canvas, clock_x, y, max(1.0, clock_w - div_w), top_h, '1ST',
                 settings.get('sPeriod'), c_clock_text, 'center', 'middle', pad=3)
    _text_in_box(canvas, clock_x, y + top_h, max(1.0, clock_w - div_w), total_h - top_h, '12:34',
                 settings.get('sClock'), c_clock_text, 'center', 'middle', pad=3)

    row_x = clock_x + clock_w
    row_gradient = settings.get('rowGradient') == '1'
    grad_a = _num(settings, 'gradA', 70)
    grad_b = _num(settings, 'gradB', 175)
    logo_sz = max(4.0, min(logo_size, row_h * 0.82))
    score_box_w = max(26.0, row_h * 0.78)
    for team, row_y, score in ((away, y, '2'), (home, y + row_h, '3')):
        primary = _rgb(team['primary'])
        secondary = _rgb(team['secondary'])
        if row_gradient:
            _draw_gradient(canvas, row_x, row_y, team_w, row_h, primary, secondary,
                           grad_a=grad_a, grad_b=grad_b)
        else:
            canvas.rect(round(row_x), round(row_y), round(team_w), round(row_h),
                        (primary[0], primary[1], primary[2], 255))
        lx = row_x + max(3.0, row_h * 0.12)
        ly = row_y + (row_h - logo_sz) / 2.0
        _draw_logo_badge(canvas, lx + logo_sz / 2.0, ly + logo_sz / 2.0, logo_sz, primary, secondary)
        score_c = row_x + team_w - score_inset
        score_box_x = score_c - score_box_w / 2.0
        _text_in_box(canvas, score_box_x, row_y, score_box_w, row_h, score,
                     settings.get('sScore'), c_text, 'center', 'middle', pad=2)
        abbr_x = lx + logo_sz + max(4.0, row_h * 0.10)
        abbr_right = score_box_x - max(2.0, row_h * 0.08)
        _text_in_box(canvas, abbr_x, row_y, max(1.0, abbr_right - abbr_x), row_h, team['abbr'],
                     settings.get('sAbbr'), c_text, 'left', 'middle', pad=1)
        shots_x = row_x + team_w
        if shots_w >= 1:
            canvas.rect(round(shots_x), round(row_y), round(shots_w), round(row_h), c_bar)
            _text_in_box(canvas, shots_x, row_y, shots_w, row_h * 0.40, 'SHOTS',
                         settings.get('sShotsLabel'), c_text, 'center', 'middle', pad=2)
            _text_in_box(canvas, shots_x, row_y + row_h * 0.38, shots_w, row_h * 0.58, '12',
                         settings.get('sShots'), c_text, 'center', 'middle', pad=2)
    if show_row_line:
        lw = max(1, round(scale))
        canvas.rect(round(x), round(y + row_h - lw / 2.0), round(total_w), lw, c_row_line)

    # Bottom power-play / message bar.
    bar_y = y + total_h
    canvas.rect(round(x), round(bar_y), round(total_w), round(bar_h), c_bar)
    label_x = x
    if settings.get('ppTeamColour') == '1':
        accent = _rgb(away['primary'])
        aw = max(3.0, bar_h * 0.12)
        canvas.rect(round(x), round(bar_y), round(aw), round(bar_h),
                    (accent[0], accent[1], accent[2], 255))
        label_x = x + aw
    logo_reserve = 0.0
    if settings.get('ppLogo') == '1':
        pls = max(4.0, min(_num(settings, 'ppLogoSize', 72) * scale, bar_h * 0.8))
        alpha = max(0.0, min(1.0, _num(settings, 'ppLogoAlpha', 0.28)))
        _circle(canvas, x + total_w - pls * 0.7, bar_y + bar_h / 2.0, pls / 2.0,
                (255, 255, 255, int(round(alpha * 255))))
        logo_reserve = pls + 6.0
    label = settings.get('lPowerPlay') or 'POWERPLAY'
    label_col = c_highlight if settings.get('ppHighlightName') != '0' else c_text
    _text_in_box(canvas, label_x, bar_y, max(1.0, total_w - (label_x - x) - logo_reserve), bar_h,
                 label, settings.get('sBar'), label_col, 'left', 'middle', pad=max(3.0, bar_h * 0.15))
    return canvas


def _draw_prime(settings, away, home):
    x = max(0.0, _num(settings, 'x', 44))
    y = max(0.0, _num(settings, 'y', 24))
    scale = max(0.25, min(4.0, _num(settings, 'scale', 1)))
    row_h = max(8.0, _num(settings, 'rowH', 50) * scale)
    clock_w = max(4.0, _num(settings, 'clockW', 162) * scale)
    puck_r = max(4.0, _num(settings, 'puckR', 57) * scale)
    team_w = max(4.0, _num(settings, 'teamW', 215) * scale)
    score_w = max(4.0, _num(settings, 'scoreW', 65) * scale)
    shots_w = max(0.0, _num(settings, 'shotsW', 63) * scale)
    logo_size = max(4.0, _num(settings, 'logoSize', 54) * scale)
    show_shots = settings.get('showShots') == '1'
    show_watermark = settings.get('showWatermark') == '1'
    row_gloss = settings.get('rowGloss') == '1'
    c_clock = _rgba(settings, 'cClock', '0D0E11')
    c_clock_text = _rgba(settings, 'cClockText', 'FFFFFF')
    c_divider = _rgba(settings, 'cDivider', '3A6BEB')
    c_puck = _rgba(settings, 'cPuck', '0B0C0F')
    c_ring = _rgba(settings, 'cRing', '2D67F5')
    c_rim = _rgba(settings, 'cRim', 'B9C0CB')
    c_shots = _rgba(settings, 'cShots', '2A2B2E')
    c_text = _rgba(settings, 'cText', 'FFFFFF')
    c_neutral = _rgba(settings, 'cNeutral', '1C47C9')
    total_h = row_h * 2.0
    total_w = clock_w + puck_r + team_w + (shots_w if show_shots else 0.0)
    bar_h = max(8.0, row_h * 0.66)
    canvas = suite_image.Canvas(max(2, int(round(x + total_w + PREVIEW_PAD))),
                                max(2, int(round(y + total_h + bar_h + PREVIEW_PAD))),
                                (0, 0, 0, 0))

    # Clock block on the left, from the left edge to the centre of the puck.
    cx = x + clock_w
    cy = y + row_h
    clock_vis = max(4.0, clock_w - puck_r)
    canvas.rect(round(x), round(y), round(clock_vis), round(total_h), c_clock)
    div_w = max(1, round(scale))
    canvas.rect(round(x + clock_vis - div_w), round(y), div_w, round(total_h), c_divider)
    top_h = total_h * 0.40
    _text_in_box(canvas, x, y, max(1.0, clock_vis - div_w), top_h, '1ST',
                 settings.get('sPeriod'), c_clock_text, 'center', 'middle', pad=3)
    _text_in_box(canvas, x, y + top_h, max(1.0, clock_vis - div_w), total_h - top_h, '12:34',
                 settings.get('sClock'), c_clock_text, 'center', 'middle', pad=3)

    # Puck in the middle; radius from puckR (57 default), ring/rim/centre as in the style.
    _circle(canvas, cx, cy, puck_r + max(2.0, scale * 2), c_rim)
    _circle(canvas, cx, cy, puck_r + max(1.0, scale), c_ring)
    _circle(canvas, cx, cy, max(2.0, puck_r - max(1.0, scale)), c_puck)
    if settings.get('ppRing') == '1':
        _circle(canvas, cx, cy, max(2.0, puck_r * 0.72), c_divider)
        _circle(canvas, cx, cy, max(1.0, puck_r * 0.62), c_puck)
    _text_in_box(canvas, cx - puck_r * 0.72, cy - puck_r * 0.32, puck_r * 1.44, puck_r * 0.64,
                 'PRIME', max(12.0, row_h * 0.42), c_clock_text, 'center', 'middle', pad=1)

    # Both team rows sit to the right of the puck (away top, home bottom).
    team_x = cx + puck_r
    score_cell_w = min(score_w, team_w * 0.55)
    team_block_w = max(4.0, team_w - score_cell_w)
    logo_sz = max(4.0, min(logo_size, row_h * 0.72))
    for team, row_y, score in ((away, y, '2'), (home, y + row_h, '3')):
        primary = _rgb(team['primary'])
        secondary = _rgb(team['secondary'])
        _draw_gradient(canvas, team_x, row_y, team_w, row_h, primary, secondary,
                       grad_a=80, grad_b=210)
        if row_gloss:
            canvas.rect(round(team_x), round(row_y), round(team_w),
                        max(1, int(round(row_h * 0.22))), (255, 255, 255, 36))
        lx = team_x + max(3.0, row_h * 0.12)
        ly = row_y + (row_h - logo_sz) / 2.0
        _draw_logo_badge(canvas, lx + logo_sz / 2.0, ly + logo_sz / 2.0, logo_sz, primary, secondary)
        score_x = team_x + team_block_w
        abbr_x = lx + logo_sz + max(4.0, row_h * 0.10)
        _text_in_box(canvas, abbr_x, row_y, max(1.0, score_x - abbr_x - 2.0), row_h, team['abbr'],
                     settings.get('sAbbr'), c_text, 'left', 'middle', pad=1)
        _text_in_box(canvas, score_x, row_y, score_cell_w, row_h, score,
                     settings.get('sScore'), c_text, 'center', 'middle', pad=2)
        if show_shots:
            sx = team_x + team_w
            canvas.rect(round(sx), round(row_y), round(shots_w), round(row_h), c_shots)
            _text_in_box(canvas, sx, row_y, shots_w, row_h * 0.40, settings.get('lShots') or 'SHOTS',
                         settings.get('sShotsLabel'), c_text, 'center', 'middle', pad=2)
            _text_in_box(canvas, sx, row_y + row_h * 0.38, shots_w, row_h * 0.58,
                         '12' if team is away else '15', settings.get('sShots'), c_text,
                         'center', 'middle', pad=2)

    if show_watermark:
        wm_scale = max(1, int(round(scale)))
        wm = 'NHL | PRIME'
        wx = x + total_w - _text_width(wm, wm_scale)
        wy = max(2.0, y - 7 * wm_scale - 4)
        canvas.text(int(round(wx)), int(round(wy)), wm, wm_scale, c_text)

    # Bottom bar with the power-play label and time.
    bar_y = y + total_h
    right_edge = x + total_w
    canvas.rect(round(x), round(bar_y), round(total_w), round(bar_h), c_clock)
    label = settings.get('lPowerPlay') or 'POWER PLAY'
    split = x + total_w * 0.62
    _text_in_box(canvas, x, bar_y, max(1.0, split - x), bar_h, label,
                 settings.get('sPPLabel'), c_ring, 'left', 'middle', pad=max(3.0, bar_h * 0.18))
    _text_in_box(canvas, split, bar_y, max(1.0, right_edge - split), bar_h, '5:00',
                 settings.get('sPPTime'), c_neutral, 'right', 'middle', pad=max(3.0, bar_h * 0.18))
    return canvas


def render_preview(style, settings, teams=None):
    """Render a deterministic schematic preview PNG, trimmed around the drawn bug (transparent outside)."""
    sid = style_info(style)['id']
    if not isinstance(settings, Settings):
        if isinstance(settings, dict):
            raw = dict(settings)
            if 'Values' not in raw and 'Scorebug' not in raw:
                raw = {'Style': sid, 'Values': raw}
            settings = settings_from_json(sid, raw)
        else:
            settings = Settings(sid)
    away, home = _preview_teams(teams, settings)
    if sid == 'prime':
        canvas = _draw_prime(settings, away, home)
    else:
        canvas = _draw_espn(settings, away, home)
    return canvas.to_png()


# --- Bundled Ruffle previewer, preview options and team logos ---------------------------------------------------------
PREVIEW_ASSET_DIR = os.path.join(PACKAGE_DIR, 'assets', 'scorebug', 'preview')
PREVIEW_MOVIES = {'espn': 'espn.swf', 'prime': 'prime.swf'}
PREVIEW_SHOW_KEYS = ('pp', 'pk', 'shots', 'info', 'goal', 'popup')
PREVIEW_TEXT_LIMIT = 12
PREVIEW_UNAVAILABLE = 'The bundled scorebug preview movie is missing. Reinstall Overtime.'
# nhl24_index from the Suite's team table; LogoId = index if index < 30 else index + 2.
TEAM_LOGO_INDEX = {
    'ANA': 0, 'WPG': 1, 'BOS': 2, 'BUF': 3, 'CGY': 4, 'CAR': 5, 'CHI': 6, 'COL': 7,
    'CBJ': 8, 'DAL': 9, 'DET': 10, 'EDM': 11, 'FLA': 12, 'LAK': 13, 'MIN': 14, 'MTL': 15,
    'NSH': 16, 'NJD': 17, 'NYI': 18, 'NYR': 19, 'OTT': 20, 'PHI': 21, 'UTA': 22, 'PIT': 23,
    'STL': 24, 'SJS': 25, 'TBL': 26, 'TOR': 27, 'VAN': 28, 'WSH': 29, 'VGK': 30, 'SEA': 31,
}
TEAM_LOGO_ALIASES = {'LA': 'LAK', 'SJ': 'SJS', 'ARZ': 'UTA', 'PHX': 'UTA'}
LOGO_PALETTE = (
    (24, 52, 112), (150, 24, 32), (0, 82, 128), (128, 36, 114),
    (16, 104, 72), (154, 84, 18), (84, 60, 132), (32, 92, 116),
)


def logo_id_for(abbr):
    """The game's medium team-logo id for an abbreviation, or None when there is no such team."""
    key = _clean_abbr(abbr)
    key = TEAM_LOGO_ALIASES.get(key, key)
    base = TEAM_LOGO_INDEX.get(key)
    if base is None:
        return None
    return base if base < 30 else base + 2


def team_for_logo_id(logo_id):
    """Team abbreviation for a medium team-logo id, or '' when unknown."""
    try:
        number = int(logo_id)
    except (TypeError, ValueError):
        return ''
    for abbr, base in TEAM_LOGO_INDEX.items():
        if (base if base < 30 else base + 2) == number:
            return abbr
    return ''


def logo_slot(logo_id):
    return f'ui/textures/common/teamlogos/medium/t{int(logo_id)}'


def logo_cache_path(logo_id, folder=None):
    abbr = team_for_logo_id(logo_id)
    if not abbr:
        return ''
    base = folder or paths.app_path(paths.CACHE, 'suite', 'scorebug-logos')
    return os.path.join(str(base), f't{int(logo_id)}.png')


_LOGO_FALLBACK_CACHE = {}


def fallback_logo_png(logo_id):
    """A clean, deterministic badge PNG for a team when the game's logo texture is not cached."""
    abbr = team_for_logo_id(logo_id)
    if not abbr:
        return None
    number = int(logo_id)
    if number in _LOGO_FALLBACK_CACHE:
        return _LOGO_FALLBACK_CACHE[number]
    primary = LOGO_PALETTE[number % len(LOGO_PALETTE)]
    secondary = (232, 238, 246)
    ink = (12, 18, 28)
    # The preview movie draws team logos in 256x256 holder squares; a 128px badge
    # would be displayed at half size and clipped, so draw the fallback at 256 too.
    size = 256
    canvas = suite_image.Canvas(size, size)
    cx = cy = size // 2
    _circle(canvas, cx, cy, 120, (ink[0], ink[1], ink[2], 255))
    _circle(canvas, cx, cy, 112, (secondary[0], secondary[1], secondary[2], 255))
    _circle(canvas, cx, cy, 100, (primary[0], primary[1], primary[2], 255))
    scale = max(4, min(12, 200 // max(1, len(abbr) * 6 - 1)))
    width = _text_width(abbr, scale)
    height = 7 * scale
    canvas.text(cx - width // 2, cy - height // 2, abbr, scale, (255, 255, 255, 255))
    png = canvas.to_png()
    if len(_LOGO_FALLBACK_CACHE) > 64:
        _LOGO_FALLBACK_CACHE.clear()
    _LOGO_FALLBACK_CACHE[number] = png
    return png


_UTAH_LOGO_CACHE = None
UTAH_MEDIUM_LOGO_FILE = 'dc0c3002269e44ef.dds'   # assets/utah: teamlogos/medium/t22 (Utah M logo)


def bundled_utah_logo_png():
    """256x256 PNG of the bundled Utah medium team logo (the stock t22 texture is Arizona)."""
    global _UTAH_LOGO_CACHE
    if _UTAH_LOGO_CACHE is not None:
        return _UTAH_LOGO_CACHE or None
    try:
        from . import utah_bundle
        path = os.path.join(utah_bundle.DIR, UTAH_MEDIUM_LOGO_FILE)
        image = suite_image.read_image(path)
        png = suite_image.write_png(int(image['w']), int(image['h']), bytes(image['rgba']))
    except Exception:  # noqa: BLE001 (missing/invalid bundle falls back to the cached logo or badge)
        png = b''
    _UTAH_LOGO_CACHE = png
    return png or None


def logo_png(logo_id, folder=None):
    """Cached game logo PNG when present, else the bundled Utah logo or clean fallback badge."""
    path = logo_cache_path(logo_id, folder)
    if not path:
        return None
    if int(logo_id) == logo_id_for('UTA'):
        # Team 22's stock game logo texture is the Arizona Coyotes; the game gets the Utah
        # replacement from texture_override, so the previewer must use the bundled Utah logo too.
        utah = bundled_utah_logo_png()
        if utah:
            return utah
    try:
        if os.path.isfile(path) and os.path.getsize(path) <= 4 * 1024 * 1024:
            with open(path, 'rb') as f:
                data = f.read()
            if data[:8] == b'\x89PNG\r\n\x1a\n':
                return data
    except OSError:
        pass
    return fallback_logo_png(logo_id)


def export_team_logos(root, index, folder=None, *, oodle=None, progress=None, cancelled=None):
    """Read the game's medium team logo textures into the local PNG cache (best effort)."""
    res_map = (index or {}).get('res') or {}
    wanted = []
    for abbr, base in sorted(TEAM_LOGO_INDEX.items()):
        logo_id = base if base < 30 else base + 2
        slot = logo_slot(logo_id)
        if slot in res_map:
            wanted.append((abbr, logo_id, slot))
    if not wanted:
        return 0
    out_dir = str(folder) if folder else paths.app_path(paths.CACHE, 'suite', 'scorebug-logos')
    # Missing cache files only: load the TOCs once for all logo chunks instead of once per logo.
    missing = [(abbr, logo_id, slot) for abbr, logo_id, slot in wanted
               if not os.path.isfile(os.path.join(out_dir, f't{logo_id}.png'))]
    if not missing:
        return 0
    from . import suite_bc, suite_texture
    try:
        from . import suite_gen4b
        tocs = suite_gen4b._parse_fresh_tocs(os.path.abspath(str(root)))[0] or None
    except Exception:  # noqa: BLE001
        tocs = None
    made = 0
    for i, (abbr, logo_id, slot) in enumerate(missing):
        if cancelled is not None and cancelled():
            break
        target = os.path.join(out_dir, f't{logo_id}.png')
        if os.path.isfile(target):
            continue
        if progress is not None:
            try:
                progress(f'Reading {abbr} logo…', i, len(missing))
            except TypeError:
                progress(f'Reading {abbr} logo…')
        try:
            data = (suite_texture.read_slot(root, index, slot, oodle=oodle, tocs=tocs) if tocs is not None
                    else suite_texture.read_slot(root, index, slot, oodle=oodle))
            res = data['res']
            fmt = data['fmt']
            start = suite_texture.texture_offset(res, 0, 0)
            mip = data['chunk'][start:start + res.mip_sizes[0]]
            rgba = suite_bc.decode_image(fmt, mip, res.width, res.height)
            png = suite_image.write_png(res.width, res.height, rgba)
            os.makedirs(out_dir, exist_ok=True)
            write_atomic(target, png)
            made += 1
        except Exception:  # noqa: BLE001 (a missing or unreadable logo falls back to the badge)
            continue
    return made


def default_preview_options():
    """The Show controls' starting values (scores, period, clock and zoom as in the Centre Ice preview)."""
    show = {key: False for key in PREVIEW_SHOW_KEYS}
    show['pk'] = True
    show['shots'] = True
    return {'show': show, 'animate': False, 'whole_screen': False, 'dark': False,
            'away_score': '2', 'home_score': '3', 'period': '2ND', 'clock': '12:34', 'zoom': '1.6'}


def _preview_bool(value, default=False):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ('1', 'true', 'on', 'yes'):
        return True
    if text in ('0', 'false', 'off', 'no', ''):
        return False
    return bool(default)


def _preview_text(value, default, limit=PREVIEW_TEXT_LIMIT):
    if value is None:
        return default
    text = str(value).strip()
    filtered = ''.join(ch for ch in text if ' ' <= ch <= '~' and ch not in ';=|')
    filtered = filtered.strip()[:limit].strip()
    return filtered if filtered else default


def _preview_zoom(value, default='1.6'):
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return default
    if not math.isfinite(number):
        return default
    number = max(0.5, min(4.0, number))
    return _format_number(number)


def _preview_key(key):
    text = str(key or '').strip()
    low = text.lower()
    if low in PREVIEW_SHOW_KEYS:
        return low
    aliases = {
        'whole': 'whole_screen', 'whole_screen': 'whole_screen', 'full': 'whole_screen',
        'animate': 'animate', 'dark': 'dark', 'zoom': 'zoom',
        'period': 'period', 'clock': 'clock',
        'away_score': 'away_score', 'awayscore': 'away_score', 'away': 'away_score',
        'home_score': 'home_score', 'homescore': 'home_score', 'home': 'home_score',
    }
    return aliases.get(low)


def _preview_apply(out, key, value):
    canon = _preview_key(key)
    if canon is None:
        return False
    if canon in PREVIEW_SHOW_KEYS:
        out['show'][canon] = _preview_bool(value, out['show'][canon])
    elif canon in ('animate', 'whole_screen', 'dark'):
        out[canon] = _preview_bool(value, out[canon])
    elif canon == 'zoom':
        out['zoom'] = _preview_zoom(value, out['zoom'])
    else:
        out[canon] = _preview_text(value, out[canon])
    return True


def normalise_preview_options(raw=None, base=None):
    """Canonical preview options dict from a dict/string or another options dict."""
    out = default_preview_options()
    if isinstance(base, dict):
        base_opts = normalise_preview_options(base)
        out = {'show': dict(base_opts['show']), **{k: base_opts[k] for k in base_opts if k != 'show'}}
    if isinstance(raw, dict):
        show = raw.get('show')
        if isinstance(show, dict):
            for key, value in show.items():
                _preview_apply(out, key, value)
        for key, value in raw.items():
            if key == 'show':
                continue
            _preview_apply(out, key, value)
    elif isinstance(raw, str):
        for part in raw.split(';'):
            if '=' not in part:
                continue
            key, value = part.split('=', 1)
            _preview_apply(out, key.strip(), value.strip())
    return out


def parse_preview_options(text):
    return normalise_preview_options(text if isinstance(text, str) else '')


def preview_options_to_string(options=None):
    opts = normalise_preview_options(options)
    parts = [f'{key}={1 if opts["show"][key] else 0}' for key in PREVIEW_SHOW_KEYS]
    parts += [f'animate={1 if opts["animate"] else 0}',
              f'whole_screen={1 if opts["whole_screen"] else 0}',
              f'dark={1 if opts["dark"] else 0}',
              f'away_score={opts["away_score"]}', f'home_score={opts["home_score"]}',
              f'period={opts["period"]}', f'clock={opts["clock"]}', f'zoom={opts["zoom"]}']
    return ';'.join(parts)


def update_preview_option(options, key, value):
    """A new options dict with one control changed; None when the key is not a preview option."""
    canon = _preview_key(key)
    if canon is None:
        return None
    out = normalise_preview_options(options)
    _preview_apply(out, canon, value)
    return out


def preview_available(style, preview_dir=None):
    info = style_info(style)
    movie = PREVIEW_MOVIES.get(info['id'], '')
    if not movie:
        return False
    base = preview_dir or PREVIEW_ASSET_DIR
    return (os.path.isfile(os.path.join(base, 'preview.html'))
            and os.path.isfile(os.path.join(base, movie)))


def _preview_quote(value):
    """Percent-encode one query value (spaces as %20, ASCII-safe)."""
    out = []
    for byte in str(value).encode('utf-8'):
        ch = chr(byte)
        if ('A' <= ch <= 'Z') or ('a' <= ch <= 'z') or ('0' <= ch <= '9') or ch in '-._~':
            out.append(ch)
        else:
            out.append(f'%{byte:02X}')
    return ''.join(out)


def _preview_layout_overrides(settings):
    """Clamp logo sizes for the standalone preview movie so logos stay inside their frames.

    The game/preview movie scales logos from 256x256 texture sizes, while the default
    logoSize descriptors (ESPN 96 / Prime 54) are larger than a 50px row and the goal
    banner panel; without a clamp the fallback loader draws them outside the bug.  These
    are preview-only overrides appended to FlashVars cfg; the user's settings are not
    changed.
    """
    def num(key, default):
        raw = settings.get(key) if hasattr(settings, 'get') else None
        try:
            value = float(str(raw).strip())
        except (TypeError, ValueError):
            return default
        return value if math.isfinite(value) else default
    out = []
    row_h = num('rowH', 50.0)
    logo = num('logoSize', 0.0)
    if row_h > 0 and logo > 0:
        cap = max(20.0, row_h * 0.9)
        if logo > cap + 1e-6:
            out.append('logoSize=' + _format_number(cap))
    desc = getattr(settings, 'descriptor', None)
    if callable(desc) and desc('goalLogo') is not None:
        goal = num('goalLogo', 0.0)
        goal_cap = max(40.0, row_h * 1.9)
        if goal > goal_cap + 1e-6:
            out.append('goalLogo=' + _format_number(goal_cap))
    if callable(desc) and desc('ppLogoSize') is not None:
        bar_h = num('barH', 40.0)
        pp = num('ppLogoSize', 0.0)
        pp_cap = max(18.0, bar_h - 4.0)
        if pp > pp_cap + 1e-6:
            out.append('ppLogoSize=' + _format_number(pp_cap))
    return out


def preview_query(style, settings, teams=None, away=None, home=None, options=None, preview_dir=None):
    """The preview.html FlashVars query string for a style, settings, teams and preview options."""
    info = style_info(style)
    sid = info['id']
    if sid not in PREVIEW_MOVIES or not preview_available(sid, preview_dir):
        return ''
    if not isinstance(settings, Settings):
        settings = Settings(sid)
    opts = normalise_preview_options(options)
    away_t, home_t = _preview_teams({'away': away, 'home': home, 'list': teams or []}, settings)
    whole = bool(opts['whole_screen'])
    # Message is applied before Goal: the patched preview movie skips the goal
    # banner when a message/popup is selected so the selected Message is visible.
    order = ('pp', 'pk', 'shots', 'info', 'popup', 'goal')
    keys = [key for key in order if opts['show'][key]]
    if 'popup' in keys:
        # The movie's bottom bar shows one message at a time; a selected Message wins over
        # the power-play/shorthanded warning so the control the player just ticked is visible.
        keys = [key for key in keys if key not in ('pp', 'pk')]
    state = ','.join(keys)
    cfg = settings_string(settings)
    overrides = _preview_layout_overrides(settings)
    if overrides:
        cfg = ';'.join([cfg] + overrides if cfg else overrides)
    params = [
        ('movie', PREVIEW_MOVIES[sid]),
        ('view', 'full' if whole else 'band'),
        ('band', '0.135'),
        ('state', state),
        ('instant', '0' if opts['animate'] else '1'),
        ('cfg', cfg),
        ('awayScore', opts['away_score']),
        ('homeScore', opts['home_score']),
        ('period', opts['period']),
        ('clock', opts['clock']),
    ]
    for side, team in (('away', away_t), ('home', home_t)):
        params.append((side + 'Name', team['abbr']))
        params.append((side + 'Color', '0x' + team['primary']))
        params.append((side + 'Secondary', '0x' + team['secondary']))
        logo_id = logo_id_for(team['abbr'])
        if logo_id is not None:
            params.append((side + 'Logo', f'logos/t{logo_id}.png'))
    if not whole:
        params.append(('zoom', opts['zoom']))
    if opts['dark']:
        params.append(('bg', 'dark'))
    return '&'.join(f'{_preview_quote(k)}={_preview_quote(v)}' for k, v in params)


def preview_payload(style, settings, teams=None, away=None, home=None, options=None,
                    template=None, preview_dir=None):
    """The slice's `previewer` dict: availability, style movie, FlashVars query/path and template info."""
    info = style_info(style)
    sid = info['id']
    opts = normalise_preview_options(options)
    movie = PREVIEW_MOVIES.get(sid, '')
    available = preview_available(sid, preview_dir)
    tpl = template if isinstance(template, dict) else {}
    template_info = {
        'movie': movie, 'available': available,
        'ok': bool(tpl.get('ok')), 'exists': bool(tpl.get('exists')),
        'source': str(tpl.get('source') or ''),
    }
    view = 'full' if opts['whole_screen'] else 'band'
    if sid == DEFAULT_STYLE_ID:
        note = PREVIEW_NOTE_DEFAULT
        query = ''
    elif not available:
        note = PREVIEW_UNAVAILABLE
        query = ''
    else:
        note = ''
        query = preview_query(sid, settings, teams, away, home, opts, preview_dir)
    return {
        'available': bool(available), 'style': sid, 'movie': movie, 'view': view,
        'query': query, 'path': ('preview.html?' + query) if query else '',
        'note': note, 'template': template_info,
    }
