"""The Suite's Jerseys page: a team's jerseys as pictures, which of them the open roster has, which only the installed game has
(they came with a mod package), and which are in the game's art without being on any team's list. The ticked new ones, or any
one jersey for any team, go into the open roster as one edit each (nhl24_core/jerseys.py); only the player's Save writes it.

A jersey's own pictures are replaced, exported and put back here too, with the Textures page's engine (suite_texture.py) and
the Suite's backups. That is the only thing here that changes the game's files, and it asks first.

What an unused jersey is, and how one gets on a team's list, follows Hockey Modding Suite's Unused page and JerseySlots (Sonku
and its authors).

`JerseysPage` is a piece of SuiteCtl (suite_ctl.py) and uses its job, index and game facts. The game is read by a job the
player starts. Pictures are the Textures page's thumbnails, made only for the tiles the page asks for. A jersey's picture is found
by its name: league folder, team folder, make, look. The list names it by a number of its art (kOtt's artid), a make and a
look; the folder of an art number is that of the team it belongs to. A team whose folder is not certain has no pictures.
"""
import os
import re
import unicodedata

import nhl24_core as core
from nhl24_core import jerseys
from nhl24_core.world import CODES

from . import (paths, suite_engine, suite_gen4b, suite_jersey3d, suite_keep, suite_t3db, suite_texcat, suite_texthumb, suite_texture,
               utah_colours)
from .suite_common import OODLE_NOT_FOUND_MESSAGE, SuiteError

ROOT = 'content/character/skater/league/'
MAKES = ('nineties', 'rbk', 'adidas')                               # by the list's own number
MAKE_NAMES = {'nineties': '90s', 'rbk': 'Reebok', 'adidas': 'Adidas'}
_ONES = 'one two three four five six seven eight nine'.split()
LOOKS = ('home away two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen '
         'eighteen nineteen').split() + [ten + one for ten in ('twenty', 'thirty') for one in ('', *_ONES)]
KINDS = {0: 'Home', 1: 'Away', 2: 'Alternate', 3: 'Older or extra', 4: 'Older or extra', 5: 'Older or extra',
         6: 'Older or extra'}
# What one can be added as. Every team of the game has one home and one away row; which of two it would take is not known.
NAMES = {kind: KINDS[kind] for kind in (jerseys.THIRD, jerseys.EXTRA)}
MAX_ADDED = 400                                                      # marks kept of jerseys the player added
UNUSED = 0                                                           # the page's "Unused" entry in the list of teams
UTAH = 23                                                            # Arizona in the game
# The core's league -> the folders its teams are in. The European clubs keep some looks in the second one.
FOLDERS = {'ahl': ('ahl',), 'echl': ('echl',), 'ohl': ('chl',), 'qmjhl': ('chl',), 'whl': ('chl',),
           'swedish_2nd': ('elite_swedish', 'champions'), 'shl': ('elite_swedish', 'champions'),
           'liiga': ('elite_finnish', 'champions'), 'del': ('elite_german', 'champions'),
           'czech': ('elite_czech', 'champions'), 'swiss_nl': ('elite_swiss', 'champions'), 'national': ('international',)}
# A jersey's pictures the page shows first, by what their file name says besides the jersey's own name.
MAIN = {'jersey_color': 'Jersey', 'jersey_base_color': 'Jersey without logos', 'pant_color': 'Pants',
        'pant_base_color': 'Pants without logos', 'sock_color': 'Socks', 'sock_base_color': 'Socks without logos',
        'font_color': 'Names and numbers', 'helmetlogo_0_color': 'Helmet logo'}
PARTS = {'jersey': 'Jersey', 'pant': 'Pants', 'sock': 'Socks', 'font': 'Names and numbers', 'helmetlogo': 'Helmet logo'}
MAPS = {'normal': 'bumps', 'coeff': 'shine', 'color': 'colors'}

PICTURE_FILES = ('Pictures (*.png;*.dds;*.bmp;*.tga)', 'All files (*.*)')

MSG_READ_FIRST = "Read the game's jerseys first."
MSG_CHANGED = "The game's files changed since its jerseys were read. Read them again."
MSG_NO_ROSTER = 'Pick a roster in Settings first.'
MSG_NOT_THERE = 'That jersey is not on this page any more.'
MSG_NO_ART = "Overtime cannot tell which team's art this is, so it cannot be added to a team."
MSG_LAYERS = 'This file holds several pictures. Replace it on the Textures page.'
MSG_FORMAT = 'Overtime cannot write pictures of this kind.'
MSG_NEXT = ' Press Save on the Roster tab to keep it, or Undo to take it back.'


def _plain(text):
    text = unicodedata.normalize('NFKD', str(text)).encode('ascii', 'ignore').decode().lower()
    return ''.join(c for c in text if c.isalnum())


def picture_slots(names):
    """{(league folder, team folder, make, look): slot} of the jersey colour sheets among the game's texture names."""
    out = {}
    for name in names:
        if not name.startswith(ROOT) or not name.endswith('_color'):
            continue
        parts = name[len(ROOT):].split('/')
        if len(parts) == 5 and parts[4] == f'jersey_{parts[2]}_{parts[1]}_{parts[3]}_color':
            out[tuple(parts[:4])] = name
    return out


def team_folders(teams, slots):
    """{team number: [(league folder, team folder)]}: the NHL by its table, other teams only when their name is the
    folder's, inside their own league."""
    by_name = {}
    for league, folder in {key[:2] for key in slots}:
        label = suite_texcat.team_label(suite_texcat.classify(f'{ROOT}{league}/{folder}/rbk/home/jersey')['team'])
        for name in {_plain(folder), _plain(label)}:
            by_name.setdefault((league, name), set()).add(folder)
    out = {}
    for number, (name, league) in teams.items():
        if number in CODES:
            out[number] = [('nhl', folder) for folder in suite_texcat.nhl_folders(CODES[number])]
            continue
        found = [by_name.get((folder, _plain(name)), set()) for folder in FOLDERS.get(league.key, ())]
        if found and all(len(one) <= 1 for one in found):
            out[number] = [(folder, next(iter(one))) for folder, one in zip(FOLDERS[league.key], found) if one]
    return out


def game_facts(db, index):
    """What the page and the Match button need of the installed game: `db` is its nhl_game database, `index` the bundle index."""
    lists, utah = utah_colours.jersey_lists(db)
    teams, arts, slots = jerseys.teams(db), jerseys.arts(db), picture_slots(index.get('res') or {})
    folders, places, owner = team_folders(teams, slots), {}, {}
    for number, found in sorted(folders.items()):
        if number in arts and found:
            owner.setdefault(arts[number], number)          # the team an art number belongs to
            mine = places.setdefault(arts[number], [])
            mine += [place for place in found if place not in mine]
    return {'lists': lists, 'utah': utah, 'entries': jerseys.entries(lists), 'teams': teams, 'arts': arts, 'slots': slots,
            'folders': folders, 'places': places, 'owner': owner}


def picture_of(game, entry):
    """The colour sheet of a jersey on a list, or ''."""
    if entry['era'] >= len(MAKES) or entry['folder'] >= len(LOOKS):
        return ''
    sheet = MAKES[entry['era']], LOOKS[entry['folder']]
    places = game['places'].get(entry['art'], ()) if 'art' in entry else game['folders'].get(entry['team'], ())
    return next((game['slots'][place + sheet] for place in places if place + sheet in game['slots']), '')


def mark(entry):
    """How settings.json names a jersey the player added (key `jerseys_added`), whatever number it has on the list now."""
    return ':'.join(str(entry.get(k)) for k in ('team', 'art', 'era', 'folder', 'kind'))


def added_here(game, mine, marks):
    """{(team, style)} of the roster's jerseys that the player added here: noted in `marks`, not the game's own entry, and the
    game still has the jersey: its picture is there, or a team lists it (not every listed jersey's picture is found). The note is
    needed: a jersey of a package that was taken out again looks the same otherwise."""
    listed, looks = {(jerseys.key(e), mark(e)) for e in game['entries']}, {jerseys.look(e) for e in game['entries']}
    return {jerseys.key(e) for e in jerseys.entries(mine) if mark(e) in marks and (jerseys.key(e), mark(e)) not in listed
            and (jerseys.look(e) in looks or picture_of(game, e))} if marks else set()


def unused(game, mine=()):
    """The jerseys in the game's art that neither the game's lists nor the roster's (`mine`: its jerseys) show:
    ([(art, make, look, slot)], [slot of a sheet whose team is not known]). The numbers are the list's own."""
    used = {jerseys.look(e) for e in (*game['entries'], *mine)}
    art_of = {place: art for art, places in game['places'].items() for place in places}
    free, other = [], []
    for (league, folder, make, sheet), slot in sorted(game['slots'].items()):
        art = art_of.get((league, folder))
        if art is None:
            other.append(slot)
        elif make in MAKES and sheet in LOOKS and (art, MAKES.index(make), LOOKS.index(sheet)) not in used:
            free.append((art, MAKES.index(make), LOOKS.index(sheet), slot))
    return free, other


def file_label(slot):
    """(plain name, True for one of the main pictures) of a texture in a jersey's folder."""
    _league, team, make, sheet, leaf = slot[len(ROOT):].split('/')
    what = leaf.replace(f'_{make}_{team}_{sheet}', '', 1)
    if what in MAIN:
        return MAIN[what], True
    found = re.fullmatch(r'(branding_)?(jersey|pant|sock|font|helmetlogo)(?:_(base|\d+))?_(normal|coeff|color)(_array)?', what)
    if not found:
        return what.replace('_', ' ').capitalize(), False
    logo, part, which, kind, every = found.groups()
    name = PARTS[part]
    if logo:
        name += ' logos, all in one' if every else f' logo {int(which) + 1}' if which and which.isdigit() else ' logo'
    elif which == 'base':
        name += ' without logos'
    return name + (f' ({MAPS[kind]})' if kind != 'color' else ''), False


class JerseysPage:
    """SuiteCtl's part for the page. Its state is `jersey_*`; everything the game gave is in `jersey_game`."""

    def _init_jerseys(self):
        self.jersey_scan = {'state': 'idle', 'error': ''}
        self.jersey_game = None
        self.jersey_team = None
        self.jersey_picked = ''             # the id of the jersey shown large: 'j:<team>:<style>', 'o:' for one the player added, 'u:<thumbnail key>'
        self.jersey_writing = False         # our own write is running: the page keeps what it shows
        self._jersey_replaced = (None, {})  # the undo list -> the pictures that are replaced in the game now
        self.jersey_off = set()             # (team, style) of new jerseys the player does not want
        self._new_jersey_edits = {}         # change id -> (session, roster edit id) of a new jersey (suite_newjersey.py)
        self._jersey_kept = (None, None)    # the roster's lists -> what they mean, until an edit changes them

    def _clear_jerseys_locked(self):
        """The game's files are other ones now."""
        if self.jersey_writing:
            return
        self.jersey_game = None
        suite_jersey3d.clear()
        if self.jersey_scan['state'] != 'reading':
            self.jersey_scan = {'state': 'idle', 'error': ''}

    # --- reading the game ----------------------------------------------------------------------------------------------
    def jerseys_read(self):
        c = self.ctl

        def progress(text, done_n=None, total=None):
            c.say(f'{text}...', 'info', done_n / total if total and done_n is not None else -1)

        def work():
            root = self._current_root()
            with c.lock:
                self.jersey_scan = {'state': 'reading', 'error': ''}
            c.changed('suite_jerseys')
            status = self._ensure_oodle_job()
            if not status.get('ok'):
                raise SuiteError(status.get('problem') or OODLE_NOT_FOUND_MESSAGE, 'oodle')
            index = self._index_for_job(root, progress=progress)
            c.say("Reading the game's jersey list...")
            db = suite_t3db.read_game_db(root, index, cancelled=self._stop.is_set)
            try:
                game = game_facts(db, index)
            except core.CoreError as err:
                raise SuiteError(str(err), 'jerseys') from err
            files = {}
            for name in index.get('res') or {}:
                if name.startswith(ROOT) and name.count('/') == 8:
                    files.setdefault(name.rpartition('/')[0] + '/', []).append(name)
            game.update(root=root, index=index, key=suite_gen4b.index_key(root), files=files, rows={}, shown={},
                        keys={suite_texcat.key(s): s for s in game['slots'].values()})
            return game

        def done(game):
            with c.lock:
                if game['root'] != (self.facts or {}).get('root', ''):
                    self.jersey_scan = {'state': 'idle', 'error': ''}
                    return
                self.jersey_game = game
                self.jersey_scan = {'state': 'ready', 'error': ''}
                if self.jersey_team != UNUSED and self.jersey_team not in game['teams']:
                    self.jersey_team = c.team if c.team in game['teams'] else min(game['teams'], default=None)
                suite_texthumb.set_source(self.texture_thumb_source)
                suite_jersey3d.set_source(self.jersey_model_source)
            self._pick_first()
            c.say(f"{len(game['entries']):,} jerseys are in the game's list.", 'good')

        def failed(message):
            with c.lock:
                self.jersey_scan = {'state': 'error', 'error': str(message)}
            c.say(message, 'bad')

        return self._job('jerseys', "Reading the game's jerseys…", work, done, failed)

    # --- pictures ------------------------------------------------------------------------------------------------------
    def _jersey_thumb(self, key):
        """What texture_thumb_source answers for a jersey when the textures were not scanned."""
        with self.ctl.lock:
            game = self.jersey_game
            if game is None or game['root'] != (self.facts or {}).get('root', ''):
                return None
        slot = game['keys'].get(key)
        if slot is None:
            return None
        if key not in game['rows']:
            game['rows'][key] = suite_texture.slot_row(game['root'], game['index'], slot, game['key'])
        return game['root'], game['index'], game['rows'][key]

    def jersey_model_source(self, key):
        """(root, index, colour sheet, index key) of a listed jersey, or None: what suite_jersey3d looks a key up with."""
        with self.ctl.lock:
            game = self.jersey_game
            if game is None or game['root'] != (self.facts or {}).get('root', '') or key not in game['keys']:
                return None
        return game['root'], game['index'], game['keys'][key], game['key']

    # --- the choice ----------------------------------------------------------------------------------------------------
    def _jersey_diff(self, game):
        """(the roster's jerseys, what the game has other than it, the unused sheets); the first two None without a roster.
        'own' of the second: the jerseys the player added. Under ctl.lock."""
        session = self.ctl.session
        mine = session.roster.jersey_lists() if session else None
        kept, answer = self._jersey_kept
        if kept is None or kept[0] is not game or kept[1] != mine:
            if mine is None:
                answer = None, None, unused(game)
            else:
                own = added_here(game, mine, self.ctl.prefs.get('jerseys_added') or ())
                diff = jerseys.compare(mine, utah_colours.pick_lists(mine, game['lists'], game['utah']), own)
                diff['own'] = own
                entries = jerseys.entries(mine)
                answer = entries, diff, unused(game, entries)
            self._jersey_kept = (game, mine), answer
        return answer

    @staticmethod
    def _fixed_jerseys(game):
        return {jerseys.key(e) for e in game['entries'] if e['kind'] in jerseys.ALWAYS}

    def _left_out(self, game, new, team=None):
        """The new jerseys that stay out: the unticked ones, and with `team` those of every other team."""
        fixed = self._fixed_jerseys(game)
        return [k for k in new if k not in fixed and (k in self.jersey_off or team not in (None, k[0]))]

    def jerseys_team(self, team):
        c = self.ctl
        with c.lock:
            game = self.jersey_game
            if game is None or isinstance(team, bool) or (team != UNUSED and team not in game['teams']):
                return self._refuse(MSG_READ_FIRST if game is None else 'That team is not in the game.')
            self.jersey_team = team
        self._pick_first()
        c.changed('suite_jerseys')
        return None

    def jerseys_pick(self, ident):
        """Show a jersey large, with its pictures."""
        with self.ctl.lock:
            found = self._jersey_found(str(ident or ''))
            if found is None:
                return self._refuse(MSG_NOT_THERE if self.jersey_game else MSG_READ_FIRST)
            self.jersey_picked = str(ident)
        self._load_files(found['slot'])
        self.ctl.changed('suite_jerseys')
        return None

    def _pick_first(self):
        with self.ctl.lock:
            try:
                tiles = [tile for _group, some in self._jersey_groups(self.jersey_game) for tile in some]
            except core.CoreError:
                tiles = []
            self.jersey_picked = tiles[0]['id'] if tiles else ''
            slot = tiles[0]['slot'] if tiles else ''
        self._load_files(slot)

    def _jersey_found(self, ident):
        """{'team', 'entry' or None, 'art', 'make', 'look', 'slot'} of a jersey's id, or None. Under ctl.lock."""
        game = self.jersey_game
        kind, _colon, rest = ident.partition(':')
        if game is None:
            return None
        try:
            mine, diff, (free, other) = self._jersey_diff(game)
        except core.CoreError:
            return None
        if kind == 'u':
            slot = game['keys'].get(rest)
            art = next(((a, make, look) for a, make, look, s in free if s == slot), (None, None, None))
            if slot is None or (art[0] is None and slot not in other):
                return None
            return {'team': game['owner'].get(art[0]), 'entry': None, 'art': art[0], 'make': art[1], 'look': art[2], 'slot': slot}
        own = diff['own'] if diff else ()
        every = [e for e in mine or () if jerseys.key(e) in own] if kind == 'o' else (*game['entries'], *(mine or ()))
        entry = next((e for e in every if rest == f"{e['team']}:{e['style']}"), None) if kind in ('o', 'j') else None
        if entry is None:
            return None
        return {'team': entry['team'], 'entry': entry, 'art': entry.get('art'), 'make': entry['era'], 'look': entry['folder'],
                'slot': picture_of(game, entry)}

    def _load_files(self, slot):
        """Reads the sizes of a jersey's pictures, once per folder; not under the lock."""
        game, folder = self.jersey_game, slot.rpartition('/')[0] + '/' if slot else ''
        if game is None or not folder or folder in game['shown']:
            return
        out = []
        for name in game['files'].get(folder, ()):
            key = suite_texcat.key(name)
            try:
                row = game['rows'][key] = suite_texture.slot_row(game['root'], game['index'], name, game['key'])
            except (SuiteError, OSError, KeyError, ValueError, TypeError):
                continue                                    # not a texture, or a damaged one: Textures leaves it out as well
            game['keys'][key] = name
            label, main = file_label(name)
            why = (MSG_LAYERS if row['slices'] > 1 else '' if suite_texture.can_write(name, row['fmt']) else MSG_FORMAT)
            out.append({'slot': name, 'pic': key, 'label': label, 'main': main, 'size': f"{row['w']} x {row['h']}", 'why': why})
        order = list(MAIN.values())
        out.sort(key=lambda one: (not one['main'], order.index(one['label']) if one['main'] else 0, one['label'], one['slot']))
        game['shown'][folder] = out

    def jerseys_tick(self, team, style, on):
        c = self.ctl
        with c.lock:
            if on:
                self.jersey_off.discard((team, style))
            elif self.jersey_game and (team, style) in {jerseys.key(e) for e in self.jersey_game['entries']}:
                self.jersey_off.add((team, style))
        c.changed('suite_jerseys')
        return None

    def jerseys_add(self, everything=False):
        """The ticked new jerseys of the shown team, or of all teams, into the open roster: one edit."""
        c = self.ctl
        busy = self._recheck_busy()
        if busy:
            return busy
        if self._sync_if_game_changed():
            c.changed('suite', 'suite_textures', 'suite_jerseys')
            return self._refuse(MSG_CHANGED)
        with c.lock:
            game = self.jersey_game
            if game is None:
                return self._refuse(MSG_READ_FIRST)
            if c.session is None:
                return self._refuse(MSG_NO_ROSTER)
            try:
                diff = self._jersey_diff(game)[1]
                new = diff['new']
            except core.CoreError as err:
                return self._refuse(str(err))
            team = None if everything else self.jersey_team
            out = self._left_out(game, new, team)
            if not [k for k in new if k not in out and team in (None, k[0])]:
                return self._refuse('Nothing is ticked.' if new else 'There is no new jersey to add.')
            lists, own = utah_colours.pick_lists(c.session.roster.jersey_lists(), game['lists'], game['utah']), diff['own']
            made = c.edit(lambda roster: roster.match_jerseys(lists, out, own), team=team, tab='suite', slices=('suite_jerseys',))
        if 'error' in made:
            return made
        if made['changed']:
            with c.lock:
                lost = self._jersey_found(self.jersey_picked) is None       # it left the list, or got another number
            if lost:
                self._pick_first()
                c.changed('suite_jerseys')
            c.say(made['message'] + MSG_NEXT, 'good')
        return None

    def _jersey_ready(self, need_roster=False):
        """(game, None), or (None, the refusal) when nothing can be changed now."""
        busy = self._recheck_busy()
        if busy:
            return None, busy
        if self._sync_if_game_changed():
            self.ctl.changed('suite', 'suite_textures', 'suite_jerseys')
            return None, self._refuse(MSG_CHANGED)
        with self.ctl.lock:
            if self.jersey_game is None:
                return None, self._refuse(MSG_READ_FIRST)
            if need_roster and self.ctl.session is None:
                return None, self._refuse(MSG_NO_ROSTER)
            return self.jersey_game, None

    def jerseys_give(self, ident, team, kind=jerseys.THIRD, light=None):
        """Put the jersey `ident` on a team's list in the open roster: one edit. `kind`: what it is added as (NAMES)."""
        c = self.ctl
        game, refused = self._jersey_ready(need_roster=True)
        if refused:
            return refused
        made = self._give_jersey(game, ident, team, kind, light)
        return made if 'error' in made else None

    def _give_jersey(self, game, ident, team, kind, light, in_job=False):
        """jerseys_give once the page may change things, also from inside a job (in_job). Returns the Edit, or {'error'}."""
        c = self.ctl
        with c.lock:
            found = self._jersey_found(str(ident or ''))
            if found is None:
                return self._refuse(MSG_NOT_THERE)
            if found['art'] is None or found['make'] is None:
                return self._refuse(MSG_NO_ART)
            if isinstance(team, bool) or team not in game['teams'] or kind not in NAMES:
                return self._refuse('Pick a team first.')
            lists = c.session.roster.jersey_lists()
            before = {jerseys.key(e) for e in jerseys.entries(lists)}
            base = utah_colours.pick_lists(lists, game['lists'], game['utah'])
            made = c.edit(lambda roster: roster.add_jersey(
                team, found['art'], found['make'], found['look'], kind=kind, light=None if light is None else bool(light),
                source=found['team'], game=base, name=self._jersey_team_name(game, team)),
                team=team, tab='suite', slices=('suite_jerseys',), in_job=in_job)
            if 'error' in made:
                return made
            new = {jerseys.key(e) for e in jerseys.entries(c.session.roster.jersey_lists())} - before
            marks = [*(c.prefs.get('jerseys_added') or ())][-MAX_ADDED:]
            for entry in jerseys.entries(c.session.roster.jersey_lists()):
                if jerseys.key(entry) in new:
                    marks = [m for m in marks if m != mark(entry)] + [mark(entry)]
                    self.jersey_team, self.jersey_picked = team, 'o:{}:{}'.format(*jerseys.key(entry))     # shown where it is now
            c.prefs['jerseys_added'], self._jersey_kept = marks, (None, None)
        c.remember(jerseys_added=marks)
        self._load_files(found['slot'])
        c.say(made['message'] + MSG_NEXT, 'good')
        c.changed('suite_jerseys')
        return made

    def jerseys_remove(self, team, style):
        """Take a jersey the player added off its team's list: one edit."""
        c = self.ctl
        game, refused = self._jersey_ready(need_roster=True)
        if refused:
            return refused
        with c.lock:
            try:
                if (team, style) not in self._jersey_diff(game)[1]['own']:
                    return self._refuse('Only a jersey that was added to this roster can be removed.')
            except core.CoreError as err:
                return self._refuse(str(err))
            made = c.edit(lambda roster: roster.remove_jersey(team, style, art=game['arts'].get(team),
                                                              name=self._jersey_team_name(game, team)),
                          team=team, tab='suite', slices=('suite_jerseys',))
        if 'error' in made:
            return made
        self._pick_first()
        c.say(made['message'] + MSG_NEXT, 'good')
        c.changed('suite_jerseys')
        return None

    # --- its pictures in the game --------------------------------------------------------------------------------------
    def _jersey_file(self, slot):
        """(game, None) when `slot` is a picture the page shows, else (None, the refusal)."""
        game, refused = self._jersey_ready()
        if refused:
            return None, refused
        folder = str(slot).rpartition('/')[0] + '/'
        if not any(one['slot'] == slot for one in game['shown'].get(folder, ())):
            return None, self._refuse('Pick a jersey first.')
        return game, None

    def jerseys_export(self, slot, folder=''):
        game, refused = self._jersey_file(slot)
        return refused or self._export_picture(slot, None, folder, game['index'])

    def jerseys_replace(self, slot, path=''):
        """Asks for a picture and then whether it may go into the game."""
        c = self.ctl
        game, refused = self._jersey_file(slot)
        if refused:
            return refused
        one = next(f for f in game['shown'][slot.rpartition('/')[0] + '/'] if f['slot'] == slot)
        if one['why']:
            return self._refuse(one['why'])
        if not path:
            path = c.host.pick(False, '', PICTURE_FILES)
            if path is None:
                return {'type': True}
            if not path:
                return {'cancelled': True}
        path = str(path).strip().strip('"')
        problem = self._picture_problem(path)
        if problem:
            return self._refuse(problem)
        path = os.path.abspath(path)

        def write(root, backups_dir, **tx):
            return suite_texture.apply_textures(root, backups_dir, None, [(slot, path)], note=f"Jersey picture: {one['label']}",
                                                mod=suite_keep.for_textures([(slot, {'source': path})]), **tx)

        def go():
            return self._jersey_write(game, slot, 'Putting your picture into the game…', write, f"{one['label']}: your picture is in the game.")
        return {'asked': c.shell.ask(
            f"Replace this picture in the game: {one['label']}?",
            [os.path.basename(path), f"It is made to fit {one['size']}. The game must be closed.",
             'Restore here puts the old picture back, and so does Undo on Mods & restore.'],
            [('Replace', 'replace', 'primary'), ('Cancel', 'cancel', 'plain')], {'replace': go, 'go': go}, tone='caution')}

    def jerseys_restore(self, slot):
        """Puts back the picture that was there before the player's."""
        game, refused = self._jersey_file(slot)
        if refused:
            return refused
        entry = self._replaced_pictures().get(slot)
        if entry is None:
            return self._refuse('This picture was not replaced here.')

        label = file_label(slot)[0]

        def write(root, backups_dir, **tx):
            return suite_texture.restore_textures(root, backups_dir, {slot: entry}, mod=suite_keep.for_restored([slot]), **tx)

        def go():
            return self._jersey_write(game, slot, 'Putting the old picture back…', write, f'{label}: the old picture is back.')
        return {'asked': self.ctl.shell.ask(
            f'Put the old picture back: {label}?', ['The game gets the picture it had before yours. The game must be closed.'],
            [('Restore', 'restore', 'primary'), ('Cancel', 'cancel', 'plain')], {'restore': go, 'go': go}, tone='caution')}

    def _jersey_write(self, game, slot, title, write, said):
        """One write of a jersey's picture. The page keeps its lists over it: the write moves one picture and nothing else, so
        the index follows it and the game is not read again."""
        c = self.ctl
        busy = self._recheck_busy()
        if busy:
            return busy

        def progress(text, done_n=None, total=None):
            c.say(f'{text}...', 'info', done_n / total if total and done_n is not None else -1)

        def work():
            root = self._current_root()
            if root != game['root']:
                raise SuiteError(MSG_CHANGED, 'jerseys')
            self._ensure_oodle_job()
            result = write(root, paths.app_path(paths.BACKUPS, 'suite'), build_roots=[b.root for b in c.builds.all()],
                           cache_dir=paths.app_path(paths.CACHE, 'suite', 'index'), progress=progress, cancelled=self._stop.is_set,
                           known_index=lambda _root: (game['index'], game['key']))
            index = game['index']
            if result.get('changed'):
                try:
                    suite_gen4b.follow_chunks(root, index, [suite_texture.chunk_guid(root, index, slot)])
                except (SuiteError, KeyError):
                    index = suite_gen4b.load_or_build_index(root, cache_dir=paths.app_path(paths.CACHE, 'suite', 'index'), progress=progress)
            return result, index, suite_gen4b.index_key(root)

        def done(made):
            result, index, key = made
            self._refresh_after_write()
            with c.lock:
                self.jersey_writing = False
                game.update(index=index, key=key, rows={}, shown={})
                self._index_mem, self._index_mem_key = index, key
                suite_texthumb.set_source(self.texture_thumb_source)
            self._load_files(slot)
            c.host.log(f'Jersey picture: {slot}: {result.get("note") or "no change"}')
            c.say(said if result.get('changed') else 'The game has this picture already.', 'good')
            c.changed('suite', 'suite_mods', 'suite_textures', 'suite_jerseys')

        def failed(message):
            self._refresh_backups()
            same = suite_gen4b.index_key(game['root']) == game['key']
            with c.lock:
                self.jersey_writing = False
                if not same:
                    self._clear_jerseys_locked()
            c.say(message, 'bad')
            c.changed('suite', 'suite_mods', 'suite_jerseys')
        with c.lock:
            self.jersey_writing = True
        answer = self._job('jersey-picture', title, work, done, failed)
        if answer:                                          # it did not start
            with c.lock:
                self.jersey_writing = False
        return answer

    def _replaced_pictures(self):
        """{slot: undo entry} of the pictures that are replaced in the game now."""
        entries = list((self.undo_info or {}).get('entries') or [])
        stamp = [e.get('dir') for e in entries]
        if self._jersey_replaced[0] != stamp:
            self._jersey_replaced = stamp, suite_keep.replaced(entries)
        return self._jersey_replaced[1]

    # --- the slice -----------------------------------------------------------------------------------------------------
    @staticmethod
    def _jersey_team_name(game, team):
        name, _league = game['teams'].get(team, (f'Team {team}', None))
        return 'Utah Mammoth' if team == UTAH else name

    @staticmethod
    def _style_name(make, look):
        return ', '.join(x for x in (MAKE_NAMES[MAKES[make]] if make < len(MAKES) else '',
                                     LOOKS[look] if look < 2 else f'style {look}') if x)            # as Textures names it

    def _jersey_tile(self, game, entry, status, fixed):
        k, slot = jerseys.key(entry), picture_of(game, entry)
        return {'id': ('o:{}:{}' if status == 'own' else 'j:{}:{}').format(*k), 'style': entry['style'], 'title': KINDS.get(entry['kind'], 'Other'), 'status': status,
                'sub': self._style_name(entry['era'], entry['folder']), 'fixed': k in fixed,
                'on': k in fixed or k not in self.jersey_off, 'pic': suite_texcat.key(slot) if slot else '', 'slot': slot}

    @staticmethod
    def _unused_tile(slot, title, sub):
        key = suite_texcat.key(slot)
        return {'id': 'u:' + key, 'style': -1, 'title': title, 'status': 'unused', 'sub': sub, 'fixed': False, 'on': False,
                'pic': key, 'slot': slot}

    def _jersey_groups(self, game):
        """[(group, tiles)] of what the page shows: the jerseys of the shown team, or the unused ones of every team. A group is
        {'id', 'name', 'league'}. Under ctl.lock."""
        if game is None:
            return []
        team = self.jersey_team
        mine, diff, (free, other) = self._jersey_diff(game)
        if team == UNUSED:
            some = {}
            for art, make, look, slot in free:
                some.setdefault(game['owner'][art], []).append(self._unused_tile(slot, self._style_name(make, look), ''))
            out = []
            for number, tiles in some.items():
                league = game['teams'][number][1]
                out.append(({'id': f't{number}', 'name': self._jersey_team_name(game, number), 'league': league.key}, tiles))
            out.sort(key=lambda one: (one[0]['league'] != 'nhl', _plain(one[0]['name'])))
            if other:
                tiles = []
                for slot in other:
                    league, folder, make, sheet, _leaf = slot[len(ROOT):].split('/')
                    known = make in MAKES and sheet in LOOKS
                    style = self._style_name(MAKES.index(make), LOOKS.index(sheet)) if known else f'{make} {sheet}'
                    tiles.append(self._unused_tile(slot, folder.replace('_', ' ').title(), style))
                out.append(({'id': 'other', 'name': 'Other', 'league': 'other'}, tiles))
            return out
        diff = diff or {'new': [], 'gone': [], 'own': ()}
        fixed, new, gone = self._fixed_jerseys(game), set(diff['new']), set(diff['gone'])
        tiles = [(e, 'new' if jerseys.key(e) in new else 'in' if mine is not None else 'game')
                 for e in game['entries'] if e['team'] == team]
        tiles += [(e, 'gone' if jerseys.key(e) in gone else 'own') for e in mine or ()
                  if e['team'] == team and (jerseys.key(e) in gone or jerseys.key(e) in diff['own'])]
        tiles.sort(key=lambda t: (min(t[0]['kind'], 3), -t[0]['era'], t[0]['order'], t[0]['style']))
        out = [({'id': status, 'name': '', 'league': ''}, [self._jersey_tile(game, e, s, fixed) for e, s in tiles if s == status])
               for status in ('new', 'own', 'in', 'game', 'gone')]
        art = game['arts'].get(team)
        out.append(({'id': 'unused', 'name': '', 'league': ''},
                    [self._unused_tile(slot, self._style_name(make, look), '') for a, make, look, slot in free if a == art]))
        return [one for one in out if one[1]]

    def _jersey_picked_view(self, game, tiles):
        """The jersey shown large: its tile, whose it is, whether it can go to a team, and its pictures. Under ctl.lock."""
        tile = next((t for t in tiles if t['id'] == self.jersey_picked), None)
        found = self._jersey_found(self.jersey_picked) if tile else None
        if found is None:
            return None
        folder, replaced = tile['slot'].rpartition('/')[0] + '/' if tile['slot'] else '', self._replaced_pictures()
        files = [{**one, 'changed': one['slot'] in replaced} for one in game['shown'].get(folder, ())]
        return {**tile, 'team': found['team'] or 0, 'team_name': self._jersey_team_name(game, found['team']) if found['team'] else '',
                'folder': folder, 'files': files, 'light': bool((found['entry'] or {}).get('light', found['look'] == 1)),
                'give': found['art'] is not None, 'why': '' if found['art'] is not None else MSG_NO_ART}

    def jerseys_view(self):
        c = self.ctl
        with c.lock:
            game, team = self.jersey_game, self.jersey_team
            busy = bool(self.run or getattr(c, 'busy', None))
            facts = self.facts or {}
            out = {'state': self.jersey_scan['state'], 'error': self.jersey_scan['error'], 'busy': busy, 'key': '',
                   'game': bool(facts.get('root') and facts.get('shape_ok')), 'problem': '', 'write_problem': self.write_problem,
                   'roster': c.session.name if c.session else '', 'team': team, 'teams': [], 'groups': [], 'picked': None, 'unused': 0,
                   'names': [{'value': kind, 'label': name} for kind, name in NAMES.items()],
                   'total': {'new': 0, 'ticked': 0, 'gone': 0}, 'other': {'fixed': 0, 'changed': 0},
                   'ticked': 0, 'can': {'read': False, 'add': False, 'all': False}}
            out['can']['read'] = out['game'] and not busy
            if game is None:
                return out
            try:
                diff, (free, _other) = self._jersey_diff(game)[1:]
                groups = self._jersey_groups(game)
            except core.CoreError as err:
                out['problem'] = str(err)
                return out
            diff = diff or {'new': [], 'gone': [], 'changed': [], 'own': ()}
            fixed, new, gone = self._fixed_jerseys(game), set(diff['new']), set(diff['gone'])
            ticked = new - set(self._left_out(game, new))
            counts = {}
            for number, _style in new:
                counts[number] = counts.get(number, 0) + 1
            for number in sorted({e['team'] for e in game['entries']} | {k[0] for k in gone}):
                league = game['teams'].get(number, ('', None))[1]
                if (league is None or not league.playable) and number not in counts and number not in {k[0] for k in gone}:
                    continue                    # the game's own unused teams
                out['teams'].append({'id': number, 'name': self._jersey_team_name(game, number),
                                     'league': league.key if league else 'unknown',
                                     'league_name': league.name if league else 'Other', 'new': counts.get(number, 0)})
            out['teams'].sort(key=lambda t: _plain(t['name']))
            out['groups'] = [{**group, 'jerseys': tiles} for group, tiles in groups]
            out['picked'] = self._jersey_picked_view(game, [t for _g, tiles in groups for t in tiles])
            here = {k for k in ticked if k[0] == team}
            out.update(key=game['key'], ticked=len(here), unused=len(free),
                       total={'new': len(new), 'ticked': len(ticked), 'gone': len(gone)},
                       other={'fixed': len([k for k in new & fixed if k[0] != team]), 'changed': len(diff['changed'])})
            out['can'].update(add=bool(here) and not busy, all=bool(ticked) and not busy)
            return out
