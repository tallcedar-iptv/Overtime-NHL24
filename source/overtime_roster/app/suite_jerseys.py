"""The Suite's Jerseys page: the jerseys of one team as pictures, which of them the open roster has, and which only the
installed game has (they came with a mod package). The ticked ones go into the open roster as one edit
(nhl24_core/jerseys.py); no game file is changed here and only the player's Save writes the roster.

`JerseysPage` is a piece of SuiteCtl (suite_ctl.py) and uses its job, index and game facts. The game is read by a job the
player starts. Pictures are the Textures page's thumbnails, made only for the tiles the page asks for. A jersey's picture is found
by its name: league folder, team folder, make, look. A team whose folder is not certain has no pictures.
"""
import os
import unicodedata

import nhl24_core as core
from nhl24_core import jerseys
from nhl24_core.world import CODES

from . import suite_gen4b, suite_jersey3d, suite_t3db, suite_texcat, suite_texthumb, suite_texture, utah_colours
from .suite_common import OODLE_NOT_FOUND_MESSAGE, SuiteError

ROOT = 'content/character/skater/league/'
MAKES = ('nineties', 'rbk', 'adidas')                               # by the list's own number
MAKE_NAMES = {'nineties': '90s', 'rbk': 'Reebok', 'adidas': 'Adidas'}
LOOKS = ('home away two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen '
         'eighteen nineteen twenty twentyone twentytwo twentythree twentyfour twentyfive').split()
KINDS = {0: 'Home', 1: 'Away', 2: 'Alternate', 3: 'Older or extra', 4: 'Older or extra', 5: 'Older or extra',
         6: 'Older or extra'}
UTAH = 23                                                            # Arizona in the game
# The core's league -> the folders its teams are in. The European clubs keep some looks in the second one.
FOLDERS = {'ahl': ('ahl',), 'echl': ('echl',), 'ohl': ('chl',), 'qmjhl': ('chl',), 'whl': ('chl',),
           'swedish_2nd': ('elite_swedish', 'champions'), 'shl': ('elite_swedish', 'champions'),
           'liiga': ('elite_finnish', 'champions'), 'del': ('elite_german', 'champions'),
           'czech': ('elite_czech', 'champions'), 'swiss_nl': ('elite_swiss', 'champions')}

MSG_READ_FIRST = "Read the game's jerseys first."
MSG_CHANGED = "The game's files changed since its jerseys were read. Read them again."
MSG_NO_ROSTER = 'Pick a roster in Setup first.'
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


class JerseysPage:
    """SuiteCtl's part for the page. Its state is `jersey_*`; everything the game gave is in `jersey_game`."""

    def _init_jerseys(self):
        self.jersey_scan = {'state': 'idle', 'error': ''}
        self.jersey_game = None
        self.jersey_team = None
        self.jersey_off = set()             # (team, style) of new jerseys the player does not want
        self._jersey_kept = (None, None)    # the roster's lists -> what they mean, until an edit changes them

    def _clear_jerseys_locked(self):
        """The game's files are other ones now."""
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
                (lists, utah), teams = utah_colours.jersey_lists(db), jerseys.teams(db)
            except core.CoreError as err:
                raise SuiteError(str(err), 'jerseys') from err
            slots = picture_slots(index.get('res') or {})
            return {'root': root, 'index': index, 'key': suite_gen4b.index_key(root), 'lists': lists, 'utah': utah,
                    'entries': jerseys.entries(lists), 'teams': teams, 'slots': slots,
                    'folders': team_folders(teams, slots), 'keys': {suite_texcat.key(s): s for s in slots.values()}, 'rows': {}}

        def done(game):
            with c.lock:
                if game['root'] != (self.facts or {}).get('root', ''):
                    self.jersey_scan = {'state': 'idle', 'error': ''}
                    return
                self.jersey_game = game
                self.jersey_scan = {'state': 'ready', 'error': ''}
                if self.jersey_team not in game['teams']:
                    self.jersey_team = c.team if c.team in game['teams'] else min(game['teams'], default=None)
                suite_texthumb.set_source(self.texture_thumb_source)
                suite_jersey3d.set_source(self.jersey_model_source)
            c.say(f"{len(game['entries']):,} jerseys are in the game's list.", 'good')

        def failed(message):
            with c.lock:
                self.jersey_scan = {'state': 'error', 'error': str(message)}
            c.say(message, 'bad')

        return self._job('jerseys', "Reading the game's jerseys…", work, done, failed)

    # --- pictures ------------------------------------------------------------------------------------------------------
    @staticmethod
    def _jersey_slot(game, entry):
        if entry['era'] >= len(MAKES) or entry['folder'] >= len(LOOKS):
            return ''
        look = MAKES[entry['era']], LOOKS[entry['folder']]
        return next((game['slots'][place + look] for place in game['folders'].get(entry['team'], ())
                     if place + look in game['slots']), '')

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
        """(the roster's jerseys, what the game has other than it) or (None, None) without a roster. Under ctl.lock."""
        session = self.ctl.session
        if session is None:
            return None, None
        mine = session.roster.jersey_lists()
        kept, answer = self._jersey_kept
        if kept is None or kept[0] is not game or kept[1] != mine:
            diff = jerseys.compare(mine, utah_colours.pick_lists(mine, game['lists'], game['utah']))
            answer = jerseys.entries(mine), diff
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
            if self.jersey_game is None or isinstance(team, bool) or team not in self.jersey_game['teams']:
                return self._refuse(MSG_READ_FIRST if self.jersey_game is None else 'That team is not in the game.')
            self.jersey_team = team
        c.changed('suite_jerseys')
        return None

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
                new = self._jersey_diff(game)[1]['new']
            except core.CoreError as err:
                return self._refuse(str(err))
            team = None if everything else self.jersey_team
            out = self._left_out(game, new, team)
            if not [k for k in new if k not in out and team in (None, k[0])]:
                return self._refuse('Nothing is ticked.' if new else 'There is no new jersey to add.')
            lists = utah_colours.pick_lists(c.session.roster.jersey_lists(), game['lists'], game['utah'])
            made = c.edit(lambda roster: roster.match_jerseys(lists, out), team=team, tab='suite',
                          slices=('suite_jerseys',))
        if 'error' in made:
            return made
        if made['changed']:
            c.say(made['message'] + MSG_NEXT, 'good')
        return None

    # --- the slice -----------------------------------------------------------------------------------------------------
    def _jersey_tile(self, game, entry, status, fixed):
        k, slot = jerseys.key(entry), self._jersey_slot(game, entry)
        make = MAKE_NAMES[MAKES[entry['era']]] if entry['era'] < len(MAKES) else ''
        look = LOOKS[entry['folder']] if entry['folder'] < 2 else f"style {entry['folder']}"      # as Textures names it
        return {'style': entry['style'], 'title': KINDS.get(entry['kind'], 'Other'), 'status': status,
                'sub': ', '.join(x for x in (make, look) if x), 'fixed': k in fixed,
                'on': k in fixed or k not in self.jersey_off, 'pic': suite_texcat.key(slot) if slot else '',
                'folder': slot.rpartition('/')[0] + '/' if slot else ''}

    def jerseys_view(self):
        c = self.ctl
        with c.lock:
            game, team = self.jersey_game, self.jersey_team
            busy = bool(self.run or getattr(c, 'busy', None))
            facts = self.facts or {}
            out = {'state': self.jersey_scan['state'], 'error': self.jersey_scan['error'], 'busy': busy, 'key': '',
                   'game': bool(facts.get('root') and facts.get('shape_ok')), 'problem': '',
                   'roster': c.session.name if c.session else '', 'team': team, 'teams': [], 'jerseys': [],
                   'total': {'new': 0, 'ticked': 0, 'gone': 0}, 'other': {'fixed': 0, 'changed': 0},
                   'ticked': 0, 'can': {'read': False, 'add': False, 'all': False}}
            out['can']['read'] = out['game'] and not busy
            if game is None:
                return out
            try:
                mine, diff = self._jersey_diff(game)
            except core.CoreError as err:
                mine, diff = None, None
                out['problem'] = str(err)
            has, diff = mine is not None, diff or {'new': [], 'gone': [], 'changed': []}
            fixed, new, gone = self._fixed_jerseys(game), set(diff['new']), set(diff['gone'])
            ticked = new - set(self._left_out(game, new))
            counts = {}
            for number, _style in new:
                counts[number] = counts.get(number, 0) + 1
            listed = {e['team'] for e in game['entries']} | {k[0] for k in gone}
            for number in sorted(listed):
                name, league = game['teams'].get(number, (f'Team {number}', None))
                if (league is None or not league.playable) and number not in counts and number not in {k[0] for k in gone}:
                    continue                    # the game's own unused teams
                out['teams'].append({'id': number, 'name': 'Utah Mammoth' if number == UTAH else name,
                                     'league': league.key if league else 'unknown',
                                     'league_name': league.name if league else 'Other', 'new': counts.get(number, 0)})
            out['teams'].sort(key=lambda t: _plain(t['name']))
            order = {'new': 0, 'game': 1, 'in': 1, 'gone': 2}
            tiles = [(e, 'new' if jerseys.key(e) in new else 'in' if has else 'game')
                     for e in game['entries'] if e['team'] == team]
            tiles += [(e, 'gone') for e in mine or () if e['team'] == team and jerseys.key(e) in gone]
            tiles.sort(key=lambda t: (order[t[1]], min(t[0]['kind'], 3), -t[0]['era'], t[0]['order'], t[0]['style']))
            out['jerseys'] = [self._jersey_tile(game, e, status, fixed) for e, status in tiles]
            here = {k for k in ticked if k[0] == team}
            out.update(key=game['key'], ticked=len(here),
                       total={'new': len(new), 'ticked': len(ticked), 'gone': len(gone)},
                       other={'fixed': len([k for k in new & fixed if k[0] != team]), 'changed': len(diff['changed'])})
            out['can'].update(add=bool(here) and not busy, all=bool(ticked) and not busy)
            return out
