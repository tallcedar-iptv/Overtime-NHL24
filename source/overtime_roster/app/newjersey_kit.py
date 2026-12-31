"""The rest of a kit that goes in with the pictures of "Put it in the game" (suite_newjersey.py): gloves and helmet colours
(suite_gearcolours.py), and the place of name and numbers when suite_places.py is there. For the player it is one thing: a
step that fails takes the steps before it back, "Your changes" shows one line and Restore puts all of it back, newest first.

A draft folder may hold kit.json. The painter writes it, so it is read as a stranger's file: small, exact keys, colours
checked, and a file that is not so is left aside as a whole. What Restore needs to find the steps again is kept beside the
first write's backup (RECORD)."""
import importlib
import json
import math
import os
import re

from . import design_folder, suite_gearcolours, suite_gearread, suite_keep, suite_t3db
from .suite_common import SuiteError

FILE, MOST = 'kit.json', 4096
RECORD = 'kit-steps.json'
PLACES = ('nameDown', 'numberDown', 'closer', 'nameCloser')
SHEET = 'lettering-with-places.png'          # suite_places' wider lettering sheet, a plain file of the draft's folder

MSG_KIT = "This draft's kit.json could not be read, so it is left aside."
SAY_IN_ROSTER = 'The colours also go into the roster {name}. Press Save to keep them.'
SAY_SAME = 'Gloves and helmet have these colours already.'
WORDS = {'gear': 'Gloves and helmet colours', 'places': 'Place of name and numbers'}


def _places():
    """suite_places, or None while the app does not have it."""
    try:
        return importlib.import_module('.suite_places', __package__)
    except ModuleNotFoundError as err:
        if str(err.name).endswith('suite_places'):
            return None
        raise


# a step's module: apply(game, planned, build_roots=, progress=, cancelled=) and undo(root, dir, ...)
STEPS = {'gear': lambda: suite_gearcolours, 'places': _places}


# --- the draft's file -------------------------------------------------------------------------------------------------
def _checked(data, folder):
    if not isinstance(data, dict) or type(data.get('format')) is not int or data['format'] != 1 \
            or set(data) - {'format', 'places', *suite_gearread.PARTS}:
        raise ValueError
    places = data.get('places', {})
    if not isinstance(places, dict) or set(places) - {*PLACES, 'sheet'} \
            or any(type(v) not in (int, float) or not math.isfinite(v) for k, v in places.items() if k != 'sheet'):
        raise ValueError
    if 'sheet' in places and (places['sheet'] != SHEET or design_folder.is_link(os.path.join(folder, SHEET))):
        raise ValueError
    colours = {}
    for what, parts in suite_gearread.PARTS.items():
        got = data.get(what, {})
        if not isinstance(got, dict) or set(got) - set(parts) \
                or any(not isinstance(v, str) or not re.fullmatch(r'#[0-9A-Fa-f]{6}', v) for v in got.values()):
            raise ValueError
        if got:
            colours[what] = {part: v.upper() for part, v in got.items()}
    return {'places': places, 'colours': colours}


def read(folder):
    """(the kit of a draft folder {'places', 'colours'}, the sentence when its kit.json was left aside, else '')."""
    empty = {'places': {}, 'colours': {}}
    path = os.path.join(str(folder), FILE)
    if not os.path.lexists(path):
        return empty, ''
    try:
        if design_folder.is_link(path) or not os.path.isfile(path):
            raise ValueError
        with open(path, 'rb') as f:
            raw = f.read(MOST + 1)
        if len(raw) > MOST:
            raise ValueError
        return _checked(json.loads(raw.decode('utf-8-sig')), str(folder)), ''
    except (OSError, ValueError, RecursionError):
        return empty, MSG_KIT


# --- what will be done ------------------------------------------------------------------------------------------------
def present(game, outfit):
    """The colours the game has now for an outfit {'team', 'make', 'look', 'art'}; a piece without a row is {}."""
    db = suite_t3db.read_game_db(game['root'], game['index'], 'nhl_game')
    return suite_gearread.read_db(db, outfit['team'], outfit['make'], outfit['look'], art=outfit['art'])


def has_places(kit):
    """Whether the box "Place of name and numbers" has something to do."""
    return any(key in kit['places'] for key in PLACES) and _places() is not None


def plan(game, kit, colours, places_on, outfit, roster, folder):
    """(steps, sentences for the check). `colours`: what the window's box holds, None when it is off; only what differs from
    now is written. `places_on`: the other box. `outfit`: {'team', 'make', 'look', 'art', 'slot'}; `roster`: the open
    roster's name or ''; `folder`: the draft's. SuiteError."""
    steps, says = [], []
    if colours is not None:
        now = present(game, outfit)
        if not isinstance(colours, dict):
            raise SuiteError(suite_gearcolours.MSG_ASK, 'colours')
        differ = {}
        for what, parts in colours.items():
            if what not in suite_gearread.PARTS or not isinstance(parts, dict):
                raise SuiteError(suite_gearcolours.MSG_ASK, 'colours')
            got = {part: v for part, v in parts.items() if str(v).upper() != now[what].get(part)}
            if got:
                differ[what] = got
        if differ:
            planned = suite_gearcolours.plan(game, outfit['team'], outfit['make'], outfit['look'], differ, art=outfit['art'])
            if planned['changes']:
                steps.append({'step': 'gear', 'planned': planned})
                says += [suite_gearcolours.SAY_ONLY, suite_gearcolours.SAY_GOALIE,
                         SAY_IN_ROSTER.format(name=roster) if roster else suite_gearcolours.SAY_ROSTER]
        if not steps:
            says.append(SAY_SAME)
    if places_on and has_places(kit):
        planned = _places().plan(game, outfit['slot'], kit['places'], folder=str(folder))
        steps.append({'step': 'places', 'planned': planned})
        more = planned.get('says', [])
        # three at most: with colours too, the last one says that moving the numbers was not tried
        says = says[::2][:2] + more[-1:] if len(says) > 1 else says + more
    return steps, says[:3]


# --- the record -------------------------------------------------------------------------------------------------------
def save(head, record):
    with open(os.path.join(head, RECORD), 'w', encoding='utf-8') as f:
        json.dump(record, f)


def load(head):
    """The record beside a write's backup, or None."""
    try:
        with open(os.path.join(head, RECORD), encoding='utf-8') as f:
            record = json.load(f)
        ok = all(one['step'] in STEPS and isinstance(one['dir'], str) for one in record['steps'])
        return record if ok else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def step_of(key, done):
    """What the record keeps of one step's result. suite_places makes a second backup, of the lettering sheet."""
    one = {'step': key, 'dir': os.path.basename(done['dir'])}
    recipe = suite_keep.recipe_of({'dir': done['dir'], 'kind': key}) if key == 'places' else None
    if recipe and recipe.get('font_backup'):
        one['also'] = recipe['font_backup']
    return one


def back_of(steps):
    """What the open roster needs to get the colours of before again, or None."""
    for one in steps:
        if one['step'] == 'gear':
            planned = one['planned']
            return {**{k: planned[k] for k in ('team', 'make', 'look', 'art')},
                    'colours': {what: {part: planned['now'][what][part] for part in parts}
                                for what, parts in planned['colours'].items()}}
    return None


# --- the open roster --------------------------------------------------------------------------------------------------
def into_roster(c, planned):
    """The gear rows into the open roster, as one of the player's unsaved edits. Returns its edit id, or None when the roster
    had these colours. SuiteError."""
    made = c.edit(lambda roster: suite_gearcolours.apply_to_roster(roster, planned), team=planned['team'], tab='suite',
                  slices=('suite_jerseys',), in_job=True)
    if 'error' in made:
        raise SuiteError(made['error'], 'roster')
    return made.get('edit_id') if made['changed'] else None


def off_roster(part, record, ident):
    """Takes the colours out of the open roster again when it is the one they went into. Returns what puts them back, or
    None when there is nothing to take."""
    c = part.ctl
    session, back = c.session, record.get('back')
    if session is None or not back or os.path.abspath(session.folder) != record.get('roster'):
        return None
    mine, edit_id = part._new_jersey_edits.get(f'{ident}:kit', (None, None))
    newest = session.roster.edits()
    if mine is session and newest and newest[0]['id'] == edit_id:     # nothing since: every byte as before
        session.undo()
        c.edited('suite_jerseys')
        return session.redo
    return session.undo if into_roster(c, back) is not None else None


# --- taking the steps back --------------------------------------------------------------------------------------------
def undo_steps(root, steps, after=None, **how):
    """Newest first; a step that is not in the game any more is passed over. `after`: given each result."""
    live = {os.path.basename(e['dir']) for e, _recipe in suite_keep.in_place(suite_keep.live(root)['entries'])}
    for one in reversed(steps):
        if one['dir'] in live:
            done = STEPS[one['step']]().undo(root, one['dir'], **how)
            if after is not None:
                after(done)


# --- "Your changes" ---------------------------------------------------------------------------------------------------
def one_line(rows, dirs):
    """The rows of "Your changes" with each kit's steps folded into its first write's row. `dirs`: {row id: backup folder}."""
    by_id, gone = {r['id']: r for r in rows}, set()
    for row in rows:
        record = load(dirs[row['id']]) if row['id'] in dirs else None
        if record is None:
            continue
        row['kit'] = True
        for ident in [name for one in record['steps'] for name in (one['dir'], one.get('also'))]:
            other = by_id.get(ident)
            if other is None or other is row:
                continue
            gone.add(ident)
            row['why'] = row['why'] or other['why']
            row['problem'] = row['problem'] or other['problem']
            row['can'] = row['can'] and not other['why']
    return [r for r in rows if r['id'] not in gone]
