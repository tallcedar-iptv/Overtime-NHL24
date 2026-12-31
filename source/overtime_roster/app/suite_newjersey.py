"""Add as a new jersey: a design goes into a jersey the game has but no team uses, and that jersey onto a team in the open
roster. No team's real jersey changes. The page calls list_free, plan and apply; `part` is SuiteCtl with its jerseys read
(suite_jerseys.py). Restore in "Your changes" calls undo.

The two halves are saved differently, as they always are. The pictures are written into the game at once, by the Suite's
writer with its backup (suite_texture.apply_textures). The jersey goes onto the team in the open roster only, by the Jerseys
page's own path (JerseysPage._give_jersey), and the player's Save keeps it. What Restore needs to find it again is kept
with the write's recipe (`new_jersey`).

A design is mapped picture by picture, by what each file is called besides its jersey's name. Two makes are cut
differently and are never mixed, nor is a kit that has pictures without logos with one that has none. Of a picture without
logos only the colours are taken: its alpha is a map of the cloth and stays the target's (suite_bc.encode_keeping_alpha).

Swap one that is in the game (list_outfits, swap_plan, then apply): the same mapping and the same write, onto an outfit a
team has. No roster is read or changed. An outfit may have one sheet for jersey, pants and socks each (many of the game's
do): then the sheet with the logos goes in alone. Those sheets are BC1: they hold no map of the cloth to keep.
"""
import hashlib
import os

import nhl24_core as core
from nhl24_core import jerseys

from . import (design_folder, newjersey_kit, paths, suite_engine, suite_gen4b, suite_jerseys, suite_keep, suite_restore, suite_stamp,
               suite_texcat, suite_texture)
from .suite_common import SuiteError

MOST_NAME = 60
GARMENTS = ('jersey', 'pant', 'sock')

MSG_OWN_LIST = 'Every roster keeps its own list of jerseys, so the new one shows only in rosters it was added to.'
MSG_SAVE_KIT = 'Press Save on the Roster tab to keep the colours in your roster.'
MSG_SAVE = 'Press Save on the Roster tab to keep it on the team.'
MSG_FRANCHISE = 'A Franchise you already started keeps its own list: start a new one.'
MSG_NAME_ONLY = 'The name is only for your list in "Your changes". The game does not show it.'
MSG_OTHER_ROSTERS = 'A roster that already shows this jersey will show your pictures too.'
MSG_NOT_FREE = 'That jersey is not free any more. Pick another one.'
MSG_FILLED = 'You already put your own pictures on this jersey.'
MSG_TWO = 'The game has this jersey in two folders, and Overtime cannot tell which one it shows.'
MSG_NO_PICTURE = 'This jersey has no "{what}" picture, so this design cannot go on it.'
MSG_MAKES = 'This design is for a {a} jersey and this one is {b}: they are cut differently, so they cannot be mixed.'
MSG_KINDS = 'This design and this jersey are an older and a newer kind of kit, so they cannot be mixed.'
MSG_ONE_SHEET = ('This jersey has one sheet with the logos on it, and no sheet without them. Only the one with logos goes in. '
                 'Not tried in the game yet.')
MSG_SIZES = 'The "{what}" picture of this jersey has another size than the design, so they cannot be mixed.'
MSG_WRITE = 'Overtime cannot write the "{what}" picture of this jersey.'
MSG_SHARED = 'This jersey shares a picture with another jersey, so changing it would change that one too.'
MSG_ONE_JERSEY = 'This design has pictures of more than one jersey. Make a design folder of one jersey.'
MSG_NO_JERSEY = 'This design has no jersey pictures.'
MSG_NO_CHANGE = 'Change a picture in the design first.'
MSG_NAME = 'Give the jersey a name.'
MSG_PLAN_OLD = 'Something changed since this was looked at, so nothing was written. Look at it again.'
MSG_SAME = 'This jersey has these pictures already, so nothing was changed.'
MSG_NO_RECIPE = 'Overtime could not keep a copy of your pictures, so nothing was changed.'
MSG_HALF = ('The pictures are in the game but the jersey is not on the team, and the pictures could not be taken back: {why} '
            'Restore "{label}" on Mods & restore.')
MSG_HALF_KIT = ('Part of the kit went in and could not be taken back: {why} Restore "{label}" on Mods & restore.')
MSG_OPEN = 'Open the roster {roster} first, so the jersey comes off it too.'
MSG_LOGOS_STAY = 'These logos stay as this jersey has them: {what}.'
MSG_SHINE_STAYS = 'The shine and bumps of the old logos stay, so a new logo of another shape may show them.'
MSG_LOGOS_OUT = 'This jersey has no place for these logos of the design, so they are left out: {what}.'
MSG_PLACES = 'This jersey puts its logos in other places than the jersey the design was drawn on, so they may sit elsewhere.'
MSG_ONE_SHEET_OUTFIT = 'This outfit has one sheet with the logos on it for the {what}. Only that one goes in. Not tried in the game yet.'
MSG_ODD_SIZE = 'These have another size on this outfit, so they are left out: {what}.'
MSG_LEFT_OUT = 'This outfit has no picture for these, so they are left out: {what}.'
MSG_ALREADY = 'You already changed this outfit. Restore of this swap puts back what is there now.'
MSG_NO_OUTFIT = 'That outfit is not there any more. Pick another one.'
MSG_NONE_FITS = 'This outfit has none of the pictures of this draft.'
MSG_SWAP_SHARED = 'A roster or a team that shows this outfit will show your pictures.'
WORDS = {'jersey': 'jersey', 'pant': 'pants', 'sock': 'socks'}


def said(record, part=None, ident=''):
    """What Restore also does, for the question it asks."""
    name = _where(part, record, ident)[2] if part is not None else record['roster_name']
    return f"The jersey is also taken off the {record['team_name']} in the roster {name}."


def _entry(session, record):
    """The jersey in the session's roster, or None (also when its jerseys cannot be read)."""
    want = record['art'], record['make'], record['look']
    try:
        lists = session.roster.jersey_lists()
    except core.CoreError:
        return None
    return next((e for e in jerseys.entries(lists) if e['team'] == record['team'] and jerseys.look(e) == want), None)


def _where(part, record, ident):
    """(open session, folder, name) of the roster the jersey comes off: the open one when it has the jersey, whatever its
    folder; else the one it was added to, which a "Save as a new roster" moved to its new folder."""
    c = part.ctl
    with c.lock:
        session = c.session
        if session is not None and _entry(session, record) is not None:
            return session, os.path.abspath(session.folder), session.name
        mine = part._new_jersey_edits.get(ident, (None, None))[0]
        if mine is not None:
            return session, os.path.abspath(mine.folder), mine.name
    return session, record['roster'], record['roster_name']


def _parts(slot):
    """(folder ending in '/', make, what the picture is) of a jersey's picture, or None."""
    if not slot.startswith(suite_jerseys.ROOT) or slot.count('/') != 8:
        return None
    folder, _, leaf = slot.rpartition('/')
    _league, team, make, look = folder[len(suite_jerseys.ROOT):].split('/')
    return folder + '/', make, leaf.replace(f'_{make}_{team}_{look}', '', 1)


def _pictures(game, folder):
    """{what: slot} of a jersey's folder."""
    return {_parts(name)[2]: name for name in game['files'].get(folder, ())}


def _label(slot):
    return suite_jerseys.file_label(slot)[0]


def _folder_of(slot):
    return slot.rpartition('/')[0] + '/'


def _sha(path):
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


# --- the design -------------------------------------------------------------------------------------------------------
def _read_design(part, game, folder):
    """{'folder', 'make', 'items': {what: {'slot', 'row', 'layers': {n: path}, 'changed'}}, 'left_out': [file]} of a design
    folder's one jersey. SuiteError in plain words. Every colour picture of the jersey is taken, changed or not, so the new
    jersey looks as the folder does; a map only when it was changed."""
    folder = os.path.abspath(str(folder))
    design = design_folder._read_design(folder)
    rows = {}
    for slot in {item['slot'] for item in design['items']}:
        try:
            rows[slot] = suite_texture.slot_row(game['root'], game['index'], slot, game['key'])
        except SuiteError:
            continue                                            # load_folder says it in words
    got = design_folder.load_folder(folder, rows, part.ctl.parts['design']._version())
    if got['problems']:
        raise SuiteError(got['problems'][0], 'design')
    if not got['changed']:
        raise SuiteError(MSG_NO_CHANGE, 'design')
    by_slot, left_out = {}, []
    for item in got['items']:
        if _parts(item['slot']) is None:
            left_out.append(item['file'])
            continue
        one = by_slot.setdefault(item['slot'], {'layers': {}, 'changed': False})
        one['layers'][int(item['layer'])] = design_folder.inside(folder, item['file'])
        one['changed'] |= item['status'] == 'changed'
    if not by_slot:
        raise SuiteError(MSG_NO_JERSEY, 'design')
    if len({_folder_of(slot) for slot in by_slot}) > 1:
        raise SuiteError(MSG_ONE_JERSEY, 'design')
    items = {}
    for slot, one in by_slot.items():
        if not one['changed'] and not design_folder.is_colour(rows[slot]):
            continue
        items[_parts(slot)[2]] = {'slot': slot, 'row': rows[slot], **one}
    source, make, _what = _parts(next(iter(by_slot)))
    return {'folder': folder, 'source': source, 'make': make, 'items': items, 'left_out': left_out}


def _loose(what, item):
    """A logo of the design's own jersey that the design did not change: it goes in where it fits, else the jersey keeps its own."""
    return what.startswith('branding_') and not item['changed']


def _places(game, folder):
    """The logo places in the stamp of a jersey, to be compared; None when it has no stamp."""
    colour = _pictures(game, folder).get('jersey_color')
    try:
        spots = suite_stamp.read_spots(game['index'], colour) if colour else None
    except SuiteError:
        return ('unread', folder)                            # never the same as another jersey's
    return None if spots is None else [(n, s.enabled, s.r, s.sx, s.sy, s.tx, s.ty) for s, n in suite_stamp.brands(spots)]


def _spare(items, have):
    """The design's pictures an older jersey has no use for: with one sheet, logos and all, that sheet is the whole jersey."""
    out = set()
    for garment in GARMENTS:
        if f'{garment}_base_color' in items and f'{garment}_color' in items and f'{garment}_base_color' not in have:
            out |= {f'{garment}_base_color'} | {what for what in items if what.startswith(f'branding_{garment}_') and what not in have}
    return out


def _fit(game, design, folder, make, swap=False):
    """Why the design cannot go on the jersey in `folder`, as far as the file names tell, or ''. A swap leaves out what the
    outfit has no picture for, so that is no reason there."""
    if design['make'] != make:
        name = suite_jerseys.MAKE_NAMES.get
        return MSG_MAKES.format(a=name(design['make'], design['make']), b=name(make, make))
    have, source = _pictures(game, folder), _pictures(game, design['source'])
    spare = _spare(design['items'], have)
    for what, item in () if swap else design['items'].items():
        if what not in have and what not in spare and not _loose(what, item):
            return MSG_NO_PICTURE.format(what=_label(item['slot']))
    for garment in GARMENTS:
        if {f'{garment}_color', f'{garment}_base_color'} & set(design['items']):
            if f'{garment}_base_color' not in source and f'{garment}_base_color' in have:
                return MSG_KINDS
    return ''


# --- which jerseys ----------------------------------------------------------------------------------------------------
def _free(part, game, design=None):
    """The unused jerseys of the Jerseys page (suite_jerseys.unused), one row for each, with why it cannot be used."""
    with part.ctl.lock:
        free = part._jersey_diff(game)[2][0]
        replaced = {_folder_of(slot) for slot in part._replaced_pictures()}
    found = {}
    for art, make, look, slot in free:
        found.setdefault((art, make, look), []).append(slot)
    out = []
    for (art, make, look), slots in found.items():
        team, folder = game['owner'][art], _folder_of(slots[0])
        why = (MSG_TWO if len(slots) > 1 else MSG_FILLED if folder in replaced
               else _fit(game, design, folder, suite_jerseys.MAKES[make]) if design else '')
        out.append({'id': 'u:' + suite_texcat.key(slots[0]), 'team': team, 'team_name': part._jersey_team_name(game, team),
                    'art': art, 'make': make, 'look': look, 'style': part._style_name(make, look), 'slot': slots[0],
                    'pic': suite_texcat.key(slots[0]), 'why': why})
    return out


def list_free(part, design=''):
    """The jerseys no team in the open roster shows (nor any in the game's own list), also with a mod package installed:
    [{'id', 'team', 'team_name', 'art', 'make', 'look', 'style', 'slot', 'pic', 'why'}], `team` being whose art it is. A
    jersey with `why` cannot be used; with `design` (a design folder) that also says whether the design fits. Or {'error'}."""
    game, refused = part._jersey_ready(need_roster=True)
    if refused:
        return refused
    try:
        return _free(part, game, _read_design(part, game, design) if design else None)
    except (SuiteError, core.CoreError, OSError) as err:
        return part._refuse(str(err))


# --- the plan ---------------------------------------------------------------------------------------------------------
def _shares_a_picture(game, targets):
    """True when a chunk to be written also holds a picture of another jersey: every jersey's main sheet, and every file of
    the same team's other jerseys, is looked at."""
    folder = _folder_of(targets[0])
    team = folder.rsplit('/', 3)[0] + '/'
    others = {name for name in game['slots'].values()} | {n for f, names in game['files'].items() if f.startswith(team)
                                                          for n in names}
    known = game.setdefault('chunk_of', {})

    def chunk(slot):
        if slot not in known:
            try:
                known[slot] = suite_texture.chunk_guid(game['root'], game['index'], slot)
            except (SuiteError, OSError, KeyError, ValueError):
                known[slot] = ''                                 # not a texture
        return known[slot]
    mine = {chunk(slot) for slot in targets}
    return any(chunk(slot) in mine for slot in others if _folder_of(slot) != folder)


def _writes(game, read, have, spare, odd=None):
    """(writes, logos that stay as they are, logos left out, other pictures left out) of a design onto the pictures `have`
    of one jersey. SuiteError for a picture that cannot go in; with a list `odd` (a swap) a helmet logo or lettering of
    another size is named there and left out instead."""
    writes, stay, out, left = [], [], [], []
    for what, item in sorted(read['items'].items()):
        if what in spare:
            continue
        loose = _loose(what, item)
        if what not in have:
            (out if loose else left).append(_label(item['slot']))
            continue
        slot, src = have[what], item['row']
        row = suite_texture.slot_row(game['root'], game['index'], slot, game['key'])
        if (row['w'], row['h'], row['slices']) != (src['w'], src['h'], src['slices']) \
                or set(item['layers']) != set(range(row['slices'])):
            if loose:
                stay.append(_label(slot))
                continue
            if odd is not None and what.startswith(('helmetlogo_', 'font_')):
                odd.append(_label(slot))
                continue
            raise SuiteError(MSG_SIZES.format(what=_label(slot)), 'design')
        keeps = what.endswith('_base_color')
        if not suite_texture.can_write(slot, row['fmt']) or keeps and row['fmt'] not in ('bc1', 'bc3', 'bc7'):
            if loose:
                stay.append(_label(slot))
                continue
            raise SuiteError(MSG_WRITE.format(what=_label(slot)), 'design')
        writes.append({'slot': slot, 'label': _label(slot), 'layers': dict(item['layers']), 'changed': item['changed'],
                       'keeps_alpha': keeps})
    return writes, stay, out, left


def _pairs(read, have):
    """The warning for a sheet with logos, or without, that the design lacks: the old one stays."""
    out = []
    for garment in GARMENTS:
        pair = [f'{garment}_color', f'{garment}_base_color']
        got = [p for p in pair if p in read['items']]
        if len(got) == 1 and all(p in have for p in pair):
            other = next(p for p in pair if p != got[0])
            out.append(f'The design has no "{_label(have[other])}" picture, so the old one stays. The game may show it.')
    return out


def _said_to_stay(stay):
    """The warnings for logos that stay: by name, and one sentence for all their shine and bumps."""
    named = [label for label in stay if not label.endswith(('(shine)', '(bumps)'))]
    return ([MSG_LOGOS_STAY.format(what=', '.join(named))] if named else []) + ([MSG_SHINE_STAYS] if len(named) < len(stay) else [])


def _stays(read, have, writes):
    """(logos of a kind the design has that it does not replace, main pictures that stay as they are)."""
    logos = {what.split('_')[1] for what in read['items'] if what.startswith('branding_')}     # a Studio draft has them all
    kept = [_label(s) for what, s in sorted(have.items())
            if what.startswith('branding_') and what.split('_')[1] in logos and what not in read['items']]
    written = {w['slot'] for w in writes}
    return kept, [_label(slot) for what, slot in sorted(have.items()) if what in suite_jerseys.MAIN and slot not in written]


def plan(part, design, free_jersey, team, name, kind=jerseys.THIRD, light=None, colours=None, places=False):
    """What apply() will do; nothing is changed. `design`: a design folder; `free_jersey`: an id of list_free. Returns
    {'design', 'jersey', 'team', 'team_name', 'name', 'kind', 'light', 'roster', 'roster_name', 'key',
     'writes': [{'slot', 'label', 'layers': {n: file}, 'changed', 'keeps_alpha'}], 'stays': [label] of the jersey's main
     pictures that stay as they are, 'left_out': [file] of the design that is not the jersey's, 'warnings', 'notes',
     'files': {file: sha256}} or {'error'}."""
    game, refused = part._jersey_ready(need_roster=True)
    if refused:
        return refused
    c = part.ctl
    name = ' '.join(str(name or '').split())[:MOST_NAME]
    if not name:
        return part._refuse(MSG_NAME)
    if isinstance(team, bool) or team not in game['teams'] or kind not in suite_jerseys.NAMES:
        return part._refuse('Pick a team first.')
    try:
        read = _read_design(part, game, design)
        one = next((r for r in _free(part, game) if r['id'] == free_jersey), None)
        if one is None:
            return part._refuse(MSG_NOT_FREE)
        folder = _folder_of(one['slot'])
        why = one['why'] or _fit(game, read, folder, suite_jerseys.MAKES[one['make']])
        if why:
            return part._refuse(why)
        have, spare = _pictures(game, folder), _spare(read['items'], _pictures(game, folder))
        writes, stay, out, _left = _writes(game, read, have, spare)
        if _shares_a_picture(game, [w['slot'] for w in writes]):
            return part._refuse(MSG_SHARED)
        with c.lock:
            lists = c.session.roster.jersey_lists()
            session = c.session
        look = one['art'], one['make'], one['look']
        if not any(e['team'] == team for e in jerseys.entries(lists)):
            return part._refuse(f'{part._jersey_team_name(game, team)} has no jerseys in this roster, so none can be added to it.')
        if any(e['team'] == team and jerseys.look(e) == look for e in jerseys.entries(lists)):
            return part._refuse(MSG_NOT_FREE)
        files = {p: _sha(p) for w in writes for p in w['layers'].values()}
        kept, stays = _stays(read, have, writes)
        stay += kept
        moved = any(what.startswith('branding_') for what in read['items']) and _places(game, read['source']) != _places(game, folder)
        more = _kit_of(part, game, read['folder'], 'new', free_jersey, team, colours, places)
        writes = _without_sheet(writes, more)
    except (SuiteError, core.CoreError, OSError) as err:
        return part._refuse(str(err))
    warnings = [MSG_ONE_SHEET] if spare else []
    warnings += _said_to_stay(stay)
    warnings += [MSG_LOGOS_OUT.format(what=', '.join(out))] if out else []
    warnings += [MSG_PLACES] if moved else []
    warnings += _pairs(read, have)
    return {'design': read['folder'], 'jersey': free_jersey, 'team': team, 'team_name': part._jersey_team_name(game, team),
            'name': name, 'kind': kind, 'light': light, 'roster': os.path.abspath(session.folder), 'roster_name': session.name,
            'key': game['key'], 'writes': writes, 'stays': stays, 'left_out': read['left_out'], 'warnings': warnings,
            'notes': [MSG_OWN_LIST, MSG_SAVE, MSG_OTHER_ROSTERS, MSG_FRANCHISE, MSG_NAME_ONLY], 'files': files, **more}


# --- swap one that is in the game -------------------------------------------------------------------------------------
def _sheets_of(game, team):
    """{colour sheet: (make, look)} of the outfits a team has in the game: its folders, and what its jersey list shows."""
    places = set(game['folders'].get(team, ()))
    found = {slot: (key[2], key[3]) for key, slot in game['slots'].items() if key[:2] in places}
    for entry in game['entries']:
        slot = suite_jerseys.picture_of(game, entry) if entry['team'] == team else ''
        if slot:
            found.setdefault(slot, tuple(slot[len(suite_jerseys.ROOT):].split('/')[2:4]))
    return found


def teams_with_outfits(part, game):
    return sorted(({'value': n, 'label': part._jersey_team_name(game, n)} for n in game['teams'] if _sheets_of(game, n)),
                  key=lambda t: t['label'])


def _outfits(part, game, team, design=None):
    listed = {suite_jerseys.picture_of(game, e): e['kind'] for e in game['entries'] if e['team'] == team}
    out = []
    for slot, (make, look) in _sheets_of(game, team).items():
        known = make in suite_jerseys.MAKES and look in suite_jerseys.LOOKS
        kind = listed.get(slot)
        out.append({'id': suite_texcat.key(slot), 'slot': slot, 'pic': suite_texcat.key(slot), 'make': make,
                    'style': part._style_name(suite_jerseys.MAKES.index(make), suite_jerseys.LOOKS.index(look))
                    if known else f'{make} {look}',
                    'title': 'Unused' if kind is None else suite_jerseys.KINDS.get(kind, 'Other'),
                    'order': (9 if kind is None else kind, suite_jerseys.LOOKS.index(look) if known else 99, make),
                    'why': _fit(game, design, _folder_of(slot), make, swap=True) if design else ''})
    return sorted(out, key=lambda one: one['order'])


def list_outfits(part, team, design=''):
    """A team's outfits: [{'id', 'slot', 'pic', 'style', 'title', 'why'}], or {'error'}. No roster is needed."""
    game, refused = part._jersey_ready()
    if refused:
        return refused
    if isinstance(team, bool) or team not in game['teams']:
        return part._refuse('Pick a team first.')
    try:
        return _outfits(part, game, team, _read_design(part, game, design) if design else None)
    except (SuiteError, core.CoreError, OSError) as err:
        return part._refuse(str(err))


def gear_outfit(part, game, way, ident, team):
    """{'team', 'make', 'look', 'art', 'slot'} of the outfit a swap ('swap', an id of list_outfits) or a new jersey ('new', an
    id of list_free) is about."""
    if isinstance(team, bool) or team not in game['teams']:
        raise SuiteError('Pick a team first.', 'team')
    if way == 'swap':
        one = next((r for r in _outfits(part, game, team) if r['id'] == ident), None)
        if one is None:
            raise SuiteError(MSG_NO_OUTFIT, 'outfit')
        make, look = one['slot'][len(suite_jerseys.ROOT):].split('/')[2:4]
        return {'team': team, 'make': make, 'look': look, 'art': None, 'slot': one['slot']}
    one = next((r for r in _free(part, game) if r['id'] == ident), None)
    if one is None:
        raise SuiteError(MSG_NOT_FREE, 'free')
    return {'team': team, 'make': suite_jerseys.MAKES[one['make']], 'look': suite_jerseys.LOOKS[one['look']], 'art': one['art'],
            'slot': one['slot']}


def _kit_of(part, game, folder, way, ident, team, colours, places):
    """The rest of the kit for a plan: {'more': steps, 'says', 'kit_roster'}."""
    kit, _note = newjersey_kit.read(folder)
    with part.ctl.lock:
        session = part.ctl.session
    part._ensure_oodle_job()
    steps, says = newjersey_kit.plan(game, kit, colours, places, gear_outfit(part, game, way, ident, team),
                                     session.name if session else '', folder)
    return {'more': steps, 'says': says, 'kit_roster': os.path.abspath(session.folder) if session else ''}


def _without_sheet(writes, more):
    """The pictures to write: the places' wider lettering sheet goes in with its step, so the normal one does not."""
    sheets = {one['planned']['font']['slot'] for one in more['more'] if one['planned'].get('font')}
    return [w for w in writes if w['slot'] not in sheets]


def swap_plan(part, design, outfit, team, colours=None, places=False):
    """What a swap will do; nothing is changed. `outfit`: an id of list_outfits; `colours`: the window's gloves and helmet
    colours, None to leave them; `places`: move name and numbers as kit.json says. Returns {'swap', 'design', 'team',
    'team_name', 'name', 'label', 'key', 'writes', 'stays', 'left_out', 'warnings', 'notes', 'files'} or {'error'}."""
    game, refused = part._jersey_ready()
    if refused:
        return refused
    if isinstance(team, bool) or team not in game['teams']:
        return part._refuse('Pick a team first.')
    try:
        read = _read_design(part, game, design)
        one = next((r for r in _outfits(part, game, team) if r['id'] == outfit), None)
        if one is None:
            return part._refuse(MSG_NO_OUTFIT)
        folder = _folder_of(one['slot'])
        why = _fit(game, read, folder, one['make'], swap=True)
        if why:
            return part._refuse(why)
        have = _pictures(game, folder)
        spare = _spare(read['items'], have)
        odd = []
        writes, stay, out, left = _writes(game, read, have, spare, odd)
        if not writes:
            return part._refuse(MSG_NONE_FITS)
        if _shares_a_picture(game, [w['slot'] for w in writes]):
            return part._refuse(MSG_SHARED)
        files = {p: _sha(p) for w in writes for p in w['layers'].values()}
        kept, stays = _stays(read, have, writes)
        moved = ('jersey_base_color' not in spare and any(what.startswith('branding_') and what not in spare for what in read['items'])
                 and _places(game, read['source']) != _places(game, folder))
        with part.ctl.lock:
            replaced = set(part._replaced_pictures())
        places = places and not any(w == _label(slot) for w in odd for k, slot in have.items() if k == 'font_color')
        more = _kit_of(part, game, read['folder'], 'swap', outfit, team, colours, places)
        writes = _without_sheet(writes, more)
    except (SuiteError, core.CoreError, OSError) as err:
        return part._refuse(str(err))
    one_sheet = [WORDS[g] for g in GARMENTS if f'{g}_base_color' in spare]
    stay += kept
    warnings = [MSG_ALREADY] if replaced & {w['slot'] for w in writes} else []
    if one_sheet:
        warnings.append(MSG_ONE_SHEET_OUTFIT.format(what=' and '.join(filter(None, [', '.join(one_sheet[:-1]), one_sheet[-1]]))))
    warnings += [MSG_LEFT_OUT.format(what=', '.join(left))] if left else []
    warnings += [MSG_ODD_SIZE.format(what=', '.join(odd))] if odd else []
    warnings += _said_to_stay(stay)
    warnings += [MSG_LOGOS_OUT.format(what=', '.join(out))] if out else []
    warnings += [MSG_PLACES] if moved else []
    warnings += _pairs(read, have)
    team_name = part._jersey_team_name(game, team)
    return {'swap': outfit, 'design': read['folder'], 'team': team, 'team_name': team_name, 'name': one['style'],
            'label': f"Swapped outfit: {team_name}, {one['style']}", 'key': game['key'], 'writes': writes, 'stays': stays,
            'left_out': read['left_out'], 'warnings': warnings, 'notes': [MSG_SWAP_SHARED], 'files': files, **more}


def _save_said(plan):
    in_roster = plan.get('kit_roster') and any(one['step'] == 'gear' for one in plan.get('more', ()))
    return f' {MSG_SAVE_KIT}' if in_roster else ''


def _swap(part, game, plan, roots):
    """apply() of a swap: the pictures into the outfit, as one job."""
    c, label = part.ctl, plan['label']
    try:
        same = (game['key'] == plan['key'] and all(_sha(path) == sha for path, sha in plan['files'].items())
                and any(r['id'] == plan['swap'] for r in _outfits(part, game, plan['team'])))
    except (SuiteError, core.CoreError, OSError):
        same = False
    if not same:
        return part._refuse(MSG_PLAN_OLD)

    def work():
        root = part._current_root()
        if root != game['root']:
            raise SuiteError(suite_jerseys.MSG_CHANGED, 'jerseys')
        try:
            done = _write(part, game, root, plan['writes'], label, {}, roots)
        except SuiteError as err:
            if err.code != 'noop' or not plan.get('more'):
                raise
            done = None                             # the pictures are there already: the rest may still differ
        if done is not None:
            if done.get('index') is None:
                _reload(part, game, root)
            else:
                _follow_game(part, game, done)
        if plan.get('more'):
            _more(part, game, root, plan, done and done['dir'], label, roots)

    def end(text, tone):
        part._refresh_after_write()
        _keep_index(part)
        with c.lock:
            part.jersey_writing = False
        c.host.log(text)
        c.say(text, tone)
        c.changed('suite', 'suite_mods', 'suite_textures', 'suite_jerseys')
    return _start(part, 'swap-outfit', 'Swapping the outfit…', work,
                  lambda _nothing: end(f'{label}. Restore in Mods & restore puts the old pictures back.{_save_said(plan)}', 'good'),
                  lambda message: end(f'Not swapped: {label}: {message}', 'bad'))


# --- doing it ---------------------------------------------------------------------------------------------------------
def _progress(c):
    def progress(text, done_n=None, total=None):
        c.say(f'{text}...', 'info', done_n / total if total and done_n is not None else -1)
    return progress


def _specs(writes):
    for w in writes:
        layers = w['layers']
        spec = {'source': layers[0]} if list(layers) == [0] else {'layers': dict(layers)}
        if w['keeps_alpha']:
            spec['keep_alpha'] = True
        yield w['slot'], spec


def _follow_game(part, game, done):
    """After a write: the jerseys that were read stay, on the files as they are now."""
    with part.ctl.lock:
        if done.get('index') is None:
            part.jersey_writing = False
            part._clear_jerseys_locked()
            return
        game.update(index=done['index'], key=done['index_key'], rows={}, shown={}, chunk_of={})
        part._index_mem, part._index_mem_key = done['index'], done['index_key']


def _keep_index(part):
    """The index of the jerseys that were read stays the Suite's after a write, so the next one does not read the game
    again. Whoever uses it compares its key with the files first (SuiteCtl._index_for_job, write_transaction)."""
    with part.ctl.lock:
        game = part.jersey_game
        if game and game.get('key'):
            part._index_mem, part._index_mem_key = game['index'], game['key']


def _reload(part, game, root):
    """The same after a write that did not say what moved: the index of the files is read again."""
    try:
        index = suite_gen4b.load_or_build_index(root, cache_dir=paths.app_path(paths.CACHE, 'suite', 'index'))
        done = {'index': index, 'index_key': suite_gen4b.index_key(root)}
    except (SuiteError, OSError, KeyError, ValueError):
        done = {'index': None}                              # the player reads the jerseys again
    _follow_game(part, game, done)


def _write(part, game, root, writes, label, more, roots):
    """The pictures into the game, with a backup and a recipe (`more`: what else it keeps). SuiteError: nothing changed."""
    part._ensure_oodle_job()
    specs = list(_specs(writes))
    recipe = suite_keep.for_textures(specs)
    if recipe is None:
        raise SuiteError(MSG_NO_RECIPE, 'kept')
    recipe.update(what=label, **more)
    done = suite_texture.apply_textures(
        root, paths.app_path(paths.BACKUPS, 'suite'), None, specs, note=label, mod=recipe, build_roots=roots,
        cache_dir=paths.app_path(paths.CACHE, 'suite', 'index'), progress=_progress(part.ctl), cancelled=part._stop.is_set,
        known_index=lambda _root: (game['index'], game['key']), follow=True)
    if not done.get('changed'):
        raise SuiteError(MSG_SAME, 'noop')
    return done


def _current(part, game, root):
    """The game as it is now, for the next step's write."""
    now = part.jersey_game
    if now is None:
        now = {'root': root, 'index': suite_gen4b.load_or_build_index(root, cache_dir=paths.app_path(paths.CACHE, 'suite', 'index'))}
    return now


def _more(part, game, root, plan, head, label, roots):
    """The steps of the kit after the pictures, and the gear rows into the open roster. `head`: the pictures' backup folder,
    or None when the game had them already. A step that fails takes back the ones before it, and the pictures. Returns the
    first write's backup folder; SuiteError('noop') when nothing was written at all."""
    c, done_steps, edit = part.ctl, [], None
    try:
        for one in plan['more']:
            done = newjersey_kit.STEPS[one['step']]().apply(
                _current(part, game, root), one['planned'], build_roots=roots, progress=_progress(c),
                cancelled=part._stop.is_set)
            if done.get('dir'):
                done_steps.append({'step': one['step'], 'dir': done['dir'], 'kept': newjersey_kit.step_of(one['step'], done)})
                if done.get('index') is None:
                    _reload(part, game, root)
                else:
                    _follow_game(part, game, done)
        with c.lock:
            session = c.session
        if (os.path.abspath(session.folder) if session else '') != plan['kit_roster']:
            raise SuiteError(MSG_PLAN_OLD, 'plan')
        gear = next((one['planned'] for one in plan['more'] if one['step'] == 'gear'), None)
        if gear is not None and session is not None:
            edit = newjersey_kit.into_roster(c, gear)
        if head is None:                    # the first step's backup keeps the record then, and is among the steps
            if not done_steps:
                raise SuiteError(MSG_SAME, 'noop')
            head = done_steps[0]['dir']
        if done_steps:
            steps = [one['kept'] for one in done_steps]
            newjersey_kit.save(head, {'steps': steps, 'roster': plan['kit_roster'] if edit is not None else '',
                                      'back': newjersey_kit.back_of(plan['more']) if edit is not None else None})
            if edit is not None:
                with c.lock:
                    part._new_jersey_edits[f'{os.path.basename(head)}:kit'] = (session, edit)
        return head
    except Exception as err:
        why = str(err) if isinstance(err, SuiteError) else 'The colours could not be put in.'
        noop = getattr(err, 'code', '') == 'noop'
        if edit is not None:
            c.session.undo()
            c.edited('suite_jerseys')
        written = [name for one in reversed(done_steps) for name in (one['dir'], one['kept'].get('also')) if name]
        if head and head not in [one['dir'] for one in done_steps]:
            written.append(head)
        try:
            for folder in written:
                suite_restore._undo_newest(root, {'dir': folder}, build_roots=roots)
        except Exception as again:
            raise SuiteError(MSG_HALF_KIT.format(why=again, label=label), 'half') from err
        if written:
            _reload(part, game, root)
        if noop:
            raise
        raise SuiteError(f'{why} Nothing of this was kept.' if written else why, 'kit') from err


def _start(part, kind, title, work, done, failed):
    with part.ctl.lock:
        part.jersey_writing = True
    answer = part._job(kind, title, work, done, failed)
    if answer:                                          # it did not start
        with part.ctl.lock:
            part.jersey_writing = False
    return answer


def apply(part, plan):
    """Does what plan() or swap_plan() said, as one job. For a new jersey: the pictures into the game, then the jersey onto
    the team in the open roster; when the second fails, the first is taken back. None when it started, else {'error'}."""
    swap = isinstance(plan, dict) and 'swap' in plan
    game, refused = part._jersey_ready(need_roster=not swap)
    if refused:
        return refused
    c = part.ctl
    if not isinstance(plan, dict) or 'writes' not in plan:
        return part._refuse(MSG_PLAN_OLD)
    roots = [b.root for b in c.builds.all()]
    problem = suite_engine.game_problem(game['root'], build_roots=roots)
    if problem:
        return part._refuse(problem)
    if swap:
        return _swap(part, game, plan, roots)
    with c.lock:
        session = c.session
    try:
        same = (game['key'] == plan['key'] and os.path.abspath(session.folder) == plan['roster']
                and all(_sha(path) == sha for path, sha in plan['files'].items()))
        one = next((r for r in _free(part, game) if r['id'] == plan['jersey'] and not r['why']), None)
    except (SuiteError, core.CoreError, OSError):
        same, one = False, None
    if not same or one is None:
        return part._refuse(MSG_PLAN_OLD)
    label = f"New jersey: {plan['name']} ({plan['team_name']})"
    record = {'team': plan['team'], 'art': one['art'], 'make': one['make'], 'look': one['look'],
              'own_art': game['arts'].get(plan['team']), 'team_name': plan['team_name'], 'name': plan['name'],
              'roster': plan['roster'], 'roster_name': plan['roster_name']}

    def work():
        root = part._current_root()
        if root != game['root']:
            raise SuiteError(suite_jerseys.MSG_CHANGED, 'jerseys')
        done = _write(part, game, root, plan['writes'], label, {'new_jersey': record}, roots)
        before = [edit['id'] for edit in session.roster.edits()]
        try:
            if done.get('index') is None:
                _reload(part, game, root)
            else:
                _follow_game(part, game, done)
            with c.lock:
                if c.session is not session or part.jersey_game is not game:
                    raise SuiteError(MSG_PLAN_OLD, 'plan')
                made = part._give_jersey(game, plan['jersey'], plan['team'], plan['kind'], plan['light'], in_job=True)
            if 'error' in made:
                raise SuiteError(made['error'], 'roster')
        except Exception as err:
            if [edit['id'] for edit in session.roster.edits()] != before:    # it had got onto the team after all
                session.undo()
                c.edited('suite_jerseys')
            why = str(err) if isinstance(err, SuiteError) else 'The jersey could not be put on the team.'
            try:
                suite_restore._undo_newest(root, {'dir': done['dir']}, build_roots=roots)
            except Exception as again:
                raise SuiteError(MSG_HALF.format(why=again, label=label), 'half') from err
            _reload(part, game, root)
            raise SuiteError(f'{why} The pictures were taken back.', 'roster') from err
        with c.lock:
            part._new_jersey_edits[os.path.basename(done['dir'])] = (session, made['edit_id'])
        if plan.get('more'):
            try:
                _more(part, game, root, plan, done['dir'], label, roots)    # takes the pictures back itself
            except SuiteError as err:
                if err.code != 'half' and [edit['id'] for edit in session.roster.edits()] != before:
                    session.undo()
                    c.edited('suite_jerseys')
                raise

    def done(_nothing):
        part._refresh_after_write()
        _keep_index(part)
        with c.lock:
            part.jersey_writing = False
        c.host.log(label)
        c.say(f'{label} is added. {MSG_SAVE} {MSG_OWN_LIST}', 'good')
        c.changed('suite', 'suite_mods', 'suite_textures', 'suite_jerseys')

    def failed(message):
        part._refresh_after_write()
        _keep_index(part)
        with c.lock:
            part.jersey_writing = False
        c.host.log(f'Not added: {label}: {message}')
        c.say(message, 'bad')
        c.changed('suite', 'suite_mods', 'suite_textures', 'suite_jerseys')
    return _start(part, 'new-jersey', 'Adding your jersey…', work, done, failed)


# --- taking it back ---------------------------------------------------------------------------------------------------
def _take_off(part, record, ident):
    """Takes the jersey off its team in the open roster. Returns what puts it back, or None when it is not there."""
    c = part.ctl
    session = c.session
    entry = _entry(session, record)
    if entry is None:
        return None
    newest = session.roster.edits()
    mine, edit_id = part._new_jersey_edits.get(ident, (None, None))
    if mine is session and newest and newest[0]['id'] == edit_id:       # nothing since: every byte as before
        session.undo()
        c.edited('suite_jerseys')
        return session.redo
    made = c.edit(lambda roster: roster.remove_jersey(entry['team'], entry['style'], art=record['own_art'],
                                                      name=record['team_name']),
                  team=record['team'], tab='suite', slices=('suite_jerseys',), in_job=True)
    if 'error' in made:
        raise SuiteError(made['error'], 'roster')
    return session.undo


def undo(part, ident):
    """Takes a new jersey back, as one job: off its team in the open roster, and the game's own pictures back where the
    player's were (suite_restore.restore, with its rules: a newer change of the same picture stays). `ident`: the change's
    id in "Your changes". The open roster that has the jersey is the one it comes off, whatever its folder (_where); else
    refused while another roster is open than the one it was added to (or saved as), unless that one is gone. A
    jersey that is not on the team any more leaves only the pictures. None when it started, else {'error'}."""
    c = part.ctl
    busy = part._recheck_busy()
    if busy:
        return busy
    try:
        root = part._current_root()
        entry = next((e for e in suite_keep.live(root)['entries'] if os.path.basename(e['dir']) == ident), None)
        record = ((suite_keep.recipe_of(entry) if entry else None) or {}).get('new_jersey')
        kit = newjersey_kit.load(entry['dir']) if entry else None
    except (SuiteError, OSError) as err:
        return part._refuse(str(err))
    if not record and not kit:
        return part._refuse(suite_restore.MSG_GONE)
    roots = [b.root for b in c.builds.all()]
    problem = suite_engine.game_problem(root, build_roots=roots)
    if problem:
        return part._refuse(problem)
    session, folder, roster_name, here = None, '', '', False
    if record:
        session, folder, roster_name = _where(part, record, ident)
        here = session is not None and os.path.normcase(os.path.abspath(session.folder)) == os.path.normcase(folder)
        if not here and os.path.isdir(folder):
            return part._refuse(MSG_OPEN.format(roster=roster_name))
    label = suite_keep.label_of(entry)
    game = part.jersey_game

    def work():
        part._ensure_oodle_job()
        if here and c.session is not session:
            raise SuiteError(MSG_OPEN.format(roster=roster_name), 'roster')
        colours_back = newjersey_kit.off_roster(part, kit, ident) if kit else None
        put_back = _take_off(part, record, ident) if here else None     # the half that can always be put back goes first
        held = [(game['index'], game.get('key')) if game is not None else None]

        def took(result):                       # each restore brings the index up to date, when it can
            if result.get('index') is not None:
                held[0] = result['index'], result['index_key']
        keep = {'known_index': lambda _root: held[0], 'follow': game is not None}
        try:
            if kit:
                newjersey_kit.undo_steps(root, kit['steps'], after=took, build_roots=roots, progress=_progress(c),
                                         cancelled=part._stop.is_set, **keep)
            if kit and ident in [one['dir'] for one in kit['steps']]:     # the first write was a step: it is back already
                done = {'left': 0}
            else:
                done = suite_restore.restore(root, name=ident, build_roots=roots, progress=_progress(c),
                                             cancelled=part._stop.is_set, **keep)
                took(done)
        except BaseException:
            for again in filter(None, (put_back, colours_back)):
                again()
                c.edited('suite_jerseys')
            raise
        if game is not None:
            if held[0][1] == suite_gen4b.index_key(root):       # it is of the files as they are: nothing to read again
                _follow_game(part, game, {'index': held[0][0], 'index_key': held[0][1]})
            else:
                _reload(part, game, root)
        return done, put_back is not None, colours_back is not None

    def end():
        part._refresh_after_write()
        _keep_index(part)
        with c.lock:
            part.jersey_writing = False
        c.changed('suite', 'suite_mods', 'suite_textures', 'suite_jerseys')

    def done(result):
        restored, removed, recoloured = result
        changes = c.parts.get('changes')
        if changes:
            changes._why.pop(ident, None)
        end()
        text = f'Restored: {label}.'
        if removed:
            text += ' The jersey is off the team.' + (' Press Save on the Roster tab to keep that.' if session.dirty else '')
        if recoloured:
            text += ' The open roster has its old colours again. Press Save on the Roster tab to keep that.'
        if restored['left']:
            text += ' Pictures under a newer change stay as they are, and stay in the list.'
        c.host.log(text)
        c.say(text, 'good')

    def failed(message):
        changes = c.parts.get('changes')
        if changes:
            changes._why[ident] = str(message)
        end()
        c.host.log(f'Not restored: {label}: {message}')
        c.say(message, 'bad')
    with c.lock:
        part.jersey_writing = True                          # the jerseys that were read stay over our own write
    answer = part._job('restore', f'Restoring: {label}…', work, done, failed)
    if answer:                                              # it did not start
        with c.lock:
            part.jersey_writing = False
    return answer
