"""The Suite's Teams page: one team's logos in every size and use the game has, its center ice and its colours, each picture with
Replace, Export and Restore. docs/CONTRACT.md "Suite".

Which number a team's logo files carry, where the center ice logo and the center line come from, who shares them and what the
colour fields are for follow Sonku's Hockey Modding Suite, Core/TeamLogos.cs and Core/TeamEditor.cs; the code here is Overtime's own. No engine lives here: pictures go through suite_texture.py, center ice through
suite_centerice.py, colours through suite_t3db.py and Restore through suite_restore.py, each as one Suite change with its own
backup. Overtime's names for the pictures are the Textures page's (suite_texcat.py).
"""
import os
import re
import unicodedata

from nhl24_core import codec
from nhl24_core.errors import SlotError
from nhl24_core.jerseys import leagues

from . import design_folder, paths, suite_centerice, suite_gen4b, suite_keep, suite_t3db, suite_texcat, suite_texthumb, suite_texture
from .registry import Part
from .suite_common import MSG_S_DRIVE, OODLE_NOT_FOUND_MESSAGE, SuiteError, is_s_path

TABLE = 'kOtt'                                  # exhibitionteams
NAME, NUMBER = 'cXHn', 'buDa'
# what the game's own description of the database (nhl_game-meta.xml) calls them: artid, centerline, centericelogo, centericelogotype
ART, LINE, ICE, ICE_TYPE = 'lOnr', 'bEYE', 'KFqt', 'qhxt'
COLOURS = (                                     # (field, group, name)
    ('XooE', 'Menus', 'First'), ('FRXv', 'Menus', 'Second'), ('BOoj', 'Menus', 'Third'),
    ('tBBf', 'TV graphics', 'First'), ('wQkS', 'TV graphics', 'Second'), ('jVAK', 'TV graphics', 'Third'),
    ('dmdk', 'Overlays on the game', 'First'), ('eYeY', 'Overlays on the game', 'Second'), ('Vdyt', 'Overlays on the game', 'Third'),
    ('niVV', 'Rink', 'Goal posts'), ('xDrX', 'Rink', 'Glass posts'), ('onIR', 'Rink', 'Goal spotlight'), ('oYnX', 'Rink', 'Skater spotlight'),
)
GROUPS = (('logo', 'Logo'), ('rink', 'Center ice and rink'), ('crest', 'Crest on the jersey'), ('styled', 'One colour, glossy and styled'),
          ('card', 'Cards'), ('menu', 'Menu pictures'))
UTAH = 23                                       # Arizona in the game
OTHER = 'other'
LOGOS, RINK = 'ui/textures/common/teamlogos/', 'content/worlds/rink/textures/'
CREST = 'content/common/logo/'
NUMBERED = re.compile(r'^(?:ui/textures/common/(?:teamlogos/.+/t(?:_bronze_|_silver_|_gold_)?(?P<logo>\d+)(?:_alternate|_fr)?'
                      r'|creationzone[^/]*/.+/t(?P<zone>\d+)|teamselect/.+/t(?P<city>\d+)|arenas(?:/.*)?/a(?P<arena>\d+))'
                      r'|content/worlds/rink/textures/hotspot.*/ice_hotspot_\d+_(?P<spot>\d+)_color'
                      r'|content/worlds/dashers/graphics/.*nhl_dasher_(?:team|intro)_(?P<board>\d+))$')
PICTURES = ('Pictures (*.png;*.dds;*.bmp;*.tga)', 'All files (*.*)')

MSG_READ_FIRST = "Read the game's teams first."
MSG_CHANGED = "The game's files changed since its teams were read. Read them again. Nothing was changed."
MSG_NO_PICTURE = 'That picture is not one of this team.'
MSG_COLOUR = 'Type a colour as six letters and numbers, for example 1D428A.'
MSG_SAME = 'These are the colours the game has already.'
MSG_NO_TEAMS = "The game's list of teams could not be read."
MSG_DB_DRAFT = ('The Database view has edits of nhl_game that are not saved yet. Save them or put them back first: after these '
                'colours they could not be saved. Nothing was changed.')


def _plain(text):
    return unicodedata.normalize('NFKD', str(text)).encode('ascii', 'ignore').decode().lower()


def read_teams(db):
    """{team number: {name, league, league_name, art, line, ice, colours, row}} of the game database's bytes."""
    try:
        t = codec.tables(db)[TABLE]
        at = {f[0]: (f[2], f[3]) for f in t.fields}
        start, size = at[NAME]
        out = {}
        for row in range(t.count):
            raw = bytes(db[t.rows + row * t.row_size:t.rows + (row + 1) * t.row_size])
            whole = int.from_bytes(raw, 'little')
            have = {f: whole >> at[f][0] & (1 << at[f][1]) - 1 for f in (NUMBER, ART, LINE, ICE, ICE_TYPE, *(c[0] for c in COLOURS)) if f in at}
            number, league = have[NUMBER] + 1, leagues.league_of(have[NUMBER] + 1)
            name = raw[start // 8:(start + size) // 8].split(b'\0')[0].decode('utf-8', 'replace').strip()
            if have[NUMBER] == 0 and row or not name:
                continue                        # an empty record says 0, as the first team does
            playable = league is not None and league.playable
            if not playable and 'All-Stars' not in name:
                continue                        # made-up teams of the online modes
            out.setdefault(number, {
                'name': 'Utah Mammoth' if number == UTAH else name, 'row': row, 'art': have.get(ART, -1), 'line': have.get(LINE, -1),
                # the file counts from -1: both fields have that as their lowest value
                'ice': have[ICE] - 1 if have.get(ICE_TYPE, 0) > 0 and have.get(ICE, 0) > 0 else have.get(ART, -1),
                'league': league.key if playable else OTHER, 'league_name': league.name if playable else 'All-Stars',
                'colours': {f: have[f] for f, _group, _name in COLOURS if f in have}})
        return out
    except (SlotError, KeyError, IndexError, ValueError) as err:
        raise SuiteError(MSG_NO_TEAMS, 'teams') from err


def _title(slot, found):
    """A picture's name without the team in front: 'Logo, extra small'."""
    label, french = found['label'], slot.endswith('_fr')
    if french:
        label = suite_texcat.classify(slot[:-3])['label']
    team = suite_texcat._short_team(found['team'] or suite_texcat.classify(slot[:-3] if french else slot)['team'])
    if team and label.startswith(team + ' '):
        label = label[len(team) + 1:]
    label = re.sub(r'^(Center ice logo|Center line) \d+$', r'\1', re.sub(r'^Team logo \d+', 'Logo', label), flags=re.I)
    return label[:1].upper() + label[1:] + (', French' if french else '')


def pictures(names):
    """{'art': {number: [(group, slot)]}, 'crest': {team of suite_texcat: [slot]}, 'ice'/'line': {number: slot}} from the game's
    texture names."""
    out = {'art': {}, 'crest': {}, 'ice': {}, 'line': {}}
    for slot in names:
        found = re.fullmatch(RINK + r'center(logo|line)/ice_center(?:logo|line)_(\d+)_color', slot)
        if found:
            out['ice' if found[1] == 'logo' else 'line'][int(found[2])] = slot
        elif slot.startswith(CREST):
            if slot.endswith('_color'):
                place = suite_texcat.classify(slot)
                if place['team'] and place['part'] == 'main':
                    out['crest'].setdefault(place['team'], []).append(slot)
        else:
            found = NUMBERED.match(slot)
            if found:
                kind = found.lastgroup
                group = {'zone': 'menu', 'city': 'menu', 'arena': 'menu', 'spot': 'rink', 'board': 'rink'}.get(kind)
                if group is None:
                    group = {'team': 'logo', 'card': 'card'}.get(suite_texcat.classify(slot)['group'], 'styled')
                out['art'].setdefault(int(found[kind]), []).append((group, slot))
    return out


def of_team(game, number):
    """[(group, slot)] of one team, in the page's order."""
    team, found = game['teams'][number], game['pictures']
    out = list(found['art'].get(team['art'], ()))
    out += [('rink', slot) for slot in (found['ice'].get(team['ice']), found['line'].get(team['line'])) if slot]
    label = next((suite_texcat.classify(slot)['team'] for group, slot in out if group in ('logo', 'styled') and
                  suite_texcat.classify(slot)['team']), '')
    out += [('crest', slot) for slot in found['crest'].get(label, ())]
    order = {group: n for n, (group, _name) in enumerate(GROUPS)}
    first = {slot: n for n, slot in enumerate(s for s in (found['ice'].get(team['ice']), found['line'].get(team['line'])) if s)}
    return sorted(out, key=lambda one: (order[one[0]], first.get(one[1], 9), _size_order(one[1]), one[1]))


def _size_order(slot):
    sizes = ('/extralarge', '/large', '/medium', '/small', '/extrasmall')
    return next((n for n, size in enumerate(sizes) if size in slot), len(sizes))


def _hex(value):
    return f'{value:06X}'


class TeamsCtl(Part):
    SLICES = {'suite_team': 'view'}
    CALLS = {'suite_team_read': 'read', 'suite_team_pick': 'pick', 'suite_team_replace': 'replace', 'suite_team_export': 'export',
             'suite_team_restore': 'restore', 'suite_team_colours': 'colours', 'suite_team_design': 'design'}

    def __init__(self, ctl):
        super().__init__(ctl)
        self.scan = {'state': 'idle', 'error': ''}
        self.game = None                        # what was read of the game, with the index it was read by
        self.team = None

    @property
    def suite(self):
        return self.ctl.parts['suite']

    def build_changed(self):
        self.game, self.scan = None, {'state': 'idle', 'error': ''}
        self.ctl.changed('suite_team')

    # --- reading the game ----------------------------------------------------------------------------------------------
    def _say(self, text, done_n=None, total=None):
        self.ctl.say(f'{text}...', 'info', done_n / total if total and done_n is not None else -1)

    def _load(self, root, index, identity=None):
        """`identity`: the state of the files the index was made from; without it, the state now."""
        identity = identity or self.suite._root_identity(root)
        db = suite_t3db.read_game_db(root, index, cancelled=self.suite._stop.is_set)
        found = pictures(index.get('res') or {})
        teams = read_teams(db)
        slots = {slot for ones in found['art'].values() for _group, slot in ones} | set(found['ice'].values()) \
            | set(found['line'].values()) | {s for ones in found['crest'].values() for s in ones}
        return {'root': root, 'index': index, 'key': suite_gen4b.index_key(root), 'identity': identity,
                'teams': teams, 'pictures': found, 'keys': {suite_texcat.key(s): s for s in slots}, 'rows': {}}

    def _take(self, game):
        """The game as it was just read is what the page shows. The Suite keeps the index too: it is of the same files."""
        c, suite = self.ctl, self.suite
        with c.lock:
            if game['root'] != (suite.facts or {}).get('root', ''):
                self.scan = {'state': 'idle', 'error': ''}
                return
            suite._index_mem, suite._index_mem_key = game['index'], game['key']
            self.game, self.scan = game, {'state': 'ready', 'error': ''}
            if self.team not in game['teams']:
                self.team = c.team if c.team in game['teams'] else min(game['teams'], default=None)
        suite_texthumb.set_source(suite.texture_thumb_source)

    def read(self):
        c, suite = self.ctl, self.suite

        def work():
            root = suite._current_root()
            self.scan = {'state': 'reading', 'error': ''}
            c.changed('suite_team')
            status = suite._ensure_oodle_job()
            if not status.get('ok'):
                raise SuiteError(status.get('problem') or OODLE_NOT_FOUND_MESSAGE, 'oodle')
            suite._sync_if_game_changed()               # what is read is held against the files the Suite knows
            identity = suite._root_identity(root)
            index = suite._index_for_job(root, progress=self._say)
            c.say("Reading the game's teams...")
            game = self._load(root, index, identity)
            self._sizes(game, self.team if self.team in game['teams'] else c.team)
            return game

        def done(game):
            self._take(game)
            c.say(f"{len(game['teams'])} teams are in the game.", 'good')
            c.changed('suite_team')

        def failed(message):
            self.scan = {'state': 'error', 'error': str(message)}
            c.say(message, 'bad')
            c.changed('suite_team')
        return suite._job('teams', "Reading the game's teams…", work, done, failed)

    @staticmethod
    def _sizes(game, number):
        """The width and height of one team's pictures: a few short reads each, kept."""
        for _group, slot in of_team(game, number) if number in game['teams'] else ():
            if slot not in game['rows']:
                try:
                    game['rows'][slot] = suite_texture.slot_row(game['root'], game['index'], slot, game['key'])
                except (SuiteError, OSError):
                    game['rows'][slot] = None

    def thumb(self, key):
        """What SuiteCtl.texture_thumb_source answers for a picture of this page."""
        game = self._now()
        slot = game['keys'].get(key) if game else None
        if slot is None:
            return None

        def row_of(name):
            if name not in game['rows']:
                game['rows'][name] = suite_texture.slot_row(game['root'], game['index'], name, game['key'])
            return game['rows'][name]

        def paint(_row):
            """The paint layers beside a crest that is a plain file (suite_texcat.Catalog.paint_parts, without a scan)."""
            stem, have = slot[:-len('color')], game['index']['res']
            layers = [row_of(f'{stem}recolor{n}') for n in range(1, 6) if f'{stem}recolor{n}' in have] if slot.endswith('_color') else []
            return layers, row_of(stem + 'alpha') if layers and stem + 'alpha' in have else None
        return game['root'], game['index'], row_of(slot), paint

    def _now(self):
        """What was read, while the game files are still the same ones."""
        game, suite = self.game, self.suite
        if game is None or game['root'] != (suite.facts or {}).get('root', '') or game['identity'] != suite.root_identity:
            return None
        return game

    # --- choices ---------------------------------------------------------------------------------------------------------
    def pick(self, team):
        game = self._now()
        if game is None or isinstance(team, bool) or team not in game['teams']:
            return self.suite._refuse(MSG_READ_FIRST if game is None else 'That team is not in the game.')
        self._sizes(game, team)
        self.team = team
        self.ctl.changed('suite_team')
        return None

    def _slot(self, key):
        """(the game, the slot) of a picture the shown team has, or a refusal."""
        busy = self.suite._recheck_busy()
        if busy:
            return None, busy
        game = self._now()
        if game is None:
            return None, self.suite._refuse(MSG_READ_FIRST)
        slot = game['keys'].get(key)
        if slot is None or slot not in [s for _group, s in of_team(game, self.team)]:
            return None, self.suite._refuse(MSG_NO_PICTURE)
        return game, slot

    def design(self, key=''):
        """Hand out one picture, or every one of the team, as a design folder (design_ctl.py)."""
        if key:
            game, slot = self._slot(key)
            if game is None:
                return slot
            slots = [slot]
        else:
            busy, game = self.suite._recheck_busy(), self._now()
            if busy or game is None:
                return busy or self.suite._refuse(MSG_READ_FIRST)
            slots = [slot for _group, slot in of_team(game, self.team)][:design_folder.MOST_ITEMS]
        return self.ctl.parts['design'].start(slots, game['teams'][self.team]['name'])

    # --- the changes -----------------------------------------------------------------------------------------------------
    def _same(self, game):
        """True while the game folder and its files are the ones `game` was read from. A file dialog or a question can stay open
        for long."""
        try:
            return self.suite._current_root() == game['root'] and self.suite._root_identity(game['root']) == game['identity']
        except SuiteError:
            return False

    def _write(self, game, title, write, said, name):
        """One Suite write from this page. The index is brought up to date in place, so the page shows the result at once."""
        c, suite = self.ctl, self.suite

        def work():
            root = suite._current_root()
            if not self._same(game):
                raise SuiteError(MSG_CHANGED, 'changed')
            suite._ensure_oodle_job()
            res = write(root, {'progress': self._say, 'cancelled': suite._stop.is_set, 'known_index': suite._known_index, 'follow': True,
                               'build_roots': [b.root for b in c.builds.all()],
                               'cache_dir': paths.app_path(paths.CACHE, 'suite', 'index')})
            if res.get('noop') or not res.get('changed'):
                return res, None
            return res, self._reload(root, res)

        def done(result):
            res, game = result
            suite._refresh_after_write()
            if game is not None:
                self._take(game)
            text = said if game is not None or res.get('changed') else f'{name}: the game has this already.'
            c.host.log(f"{text} Backup: {res.get('backup', '')}" if res.get('backup') else text)
            c.say(text, 'good' if res.get('changed') else 'info')
            self._changed()

        def failed(message):
            suite._sync_if_game_changed()
            suite._refresh_backups()
            c.host.log(f'{title} failed: {message}')
            c.say(message, 'bad')
            self._changed()
        return suite._job('team-write', title, work, done, failed)

    def _reload(self, root, res):
        """The page's data after a write, when its index could be brought up to date. None: the page asks for a new read."""
        if not res.get('index'):
            return None
        try:
            game = self._load(root, res['index'])
            self._sizes(game, self.team)
            return game
        except (SuiteError, OSError):           # the change is written; only the page's look at it failed
            return None

    def _changed(self):
        self.ctl.changed('suite', 'suite_team', 'suite_mods', 'suite_textures', 'suite_centerice', 'suite_teams')

    def replace(self, key, path=''):
        """One picture from a file the player picks. Center ice goes through its own converter, as on its page."""
        c, suite = self.ctl, self.suite
        game, slot = self._slot(key)
        if game is None:
            return slot
        ice = self._ice_slot(slot)
        name = f"{game['teams'][self.team]['name']}: {_title(slot, suite_texcat.classify(slot))}"
        path = str(path or '').strip().strip('"')
        if not path:
            chosen = c.host.pick(False, '', suite_centerice.FILE_FILTER if ice is not None else PICTURES)
            if chosen is None:
                return {'type': True}
            if not chosen:
                return {'cancelled': True}
            path = chosen
        if is_s_path(path):
            return suite._refuse(MSG_S_DRIVE)
        if not os.path.isfile(path):
            return suite._refuse(f'The picture is not there: {path}.')
        path = os.path.abspath(path)

        def write(root, tx):
            backups = paths.app_path(paths.BACKUPS, 'suite')
            if ice is None:
                new = [(slot, {'source': path, 'layers': {}})]
                return suite_texture.apply_textures(root, backups, None, new, note='Apply 1 replacement(s)',
                                                    mod=suite_keep.for_textures(new), **tx)
            stock = suite_centerice.read_stock(root, game['index'], ice, cancelled=tx['cancelled'])
            image = suite_centerice.convert_file(suite_centerice.load_image_file(path), stock['image'], progress=tx['progress'],
                                                 cancelled=tx['cancelled'])['image']
            return suite_centerice.apply_centerice(root, backups, ice, image, mod=suite_keep.for_centerice(ice, image), **tx)
        return self._write(game, f'Replacing {name}…', write, f'Replaced {name}.', name)

    @staticmethod
    def _ice_slot(slot):
        """The Center Ice page's number for a slot, or None."""
        found = re.search(r'/ice_centerlogo_(\d+)_color$', slot)
        return int(found[1]) if found and int(found[1]) < len(suite_centerice.SLOTS) else None

    def export(self, key, folder=''):
        c, suite = self.ctl, self.suite
        game, slot = self._slot(key)
        if game is None:
            return slot
        folder = str(folder or '').strip().strip('"')
        if not folder:
            chosen = c.host.pick(True, '')
            if chosen is None:
                return {'type': True}
            if not chosen:
                return {'cancelled': True}
            folder = chosen
        if is_s_path(folder):
            return suite._refuse(MSG_S_DRIVE)
        if not os.path.isdir(folder):
            return suite._refuse('That folder is not there.')

        def work():
            suite._ensure_oodle_job()
            return suite_texture.export_png(game['root'], game['index'], slot, os.path.abspath(folder), progress=self._say,
                                            cancelled=suite._stop.is_set)

        def done(written):
            c.host.log(f'Exported {slot}')
            c.say(f'Saved {written[0]}.' if len(written) == 1 else f'Saved {len(written)} pictures in {folder}.', 'good')
        return suite._job('team-export', 'Saving the picture…', work, done)

    def restore(self, key):
        """Back to the picture under every change Overtime made to it: the game's own, or the installed package's."""
        c = self.ctl
        game, slot = self._slot(key)
        if game is None:
            return slot
        name = f"{game['teams'][self.team]['name']}: {_title(slot, suite_texcat.classify(slot))}"

        def go():
            if not self._same(game):
                self.suite._sync_if_game_changed()
                self._changed()
                return self.suite._refuse(MSG_CHANGED)
            return c.parts['changes'].run_restore(name, slot=slot)
        return {'asked': c.shell.ask('Restore this picture?', [
            f'{name}.', 'The picture from before your changes comes back. Everything else you changed stays.', 'The game must be closed.'],
            [('Restore', 'go', 'primary'), ('Cancel', 'cancel', 'plain')],
            {'go': go}, tone='caution')}

    def colours(self, wanted):
        """The shown team's colours, {field: 'RRGGBB'}, as one change of the game's database."""
        busy = self.suite._recheck_busy()
        if busy:
            return busy
        game = self._now()
        if game is None:
            return self.suite._refuse(MSG_READ_FIRST)
        if self._db_drafts():
            return self.suite._refuse(MSG_DB_DRAFT)
        number, team = self.team, game['teams'][self.team]
        new = {}
        for field, text in (wanted or {}).items():
            value = str(text).strip().lstrip('#')
            if field not in team['colours'] or not re.fullmatch(r'[0-9a-fA-F]{6}', value):
                return self.suite._refuse(MSG_COLOUR)
            if int(value, 16) != team['colours'][field]:
                new[field] = int(value, 16)
        if not new:
            return self.suite._refuse(MSG_SAME)
        what = f"Team colours: {team['name']}"

        def write(root, tx):
            if self._db_drafts():
                raise SuiteError(MSG_DB_DRAFT, 'db_draft')
            db = suite_t3db.read_game_db(root, game['index'])
            if read_teams(db).get(number, {}).get('row') != team['row']:
                raise SuiteError(suite_t3db.MSG_DB_MOVED, 'db_changed')
            buf = bytearray(db)
            for field, value in new.items():
                suite_t3db.set_cell(buf, TABLE, team['row'], field, value)
            recipe = suite_keep.for_db('nhl_game', what, [(TABLE, team['row'], field, value) for field, value in new.items()])
            return suite_t3db.save_game_db(root, game['index'], buf, db, note=what, mod=recipe, **tx)
        return self._write(game, f'Writing the colours of {team["name"]}…', write, f"The colours of {team['name']} are in the game.", team['name'])

    def _db_drafts(self):
        """True while the Database view holds unsaved edits of the game's nhl_game: its Save refuses a database that changed
        since it was opened (suite_t3db.MSG_DB_MOVED), so a write here would cost the player those edits."""
        with self.ctl.lock:
            db = self.suite.db or {}
        return db.get('kind') == 'game' and db.get('db') == 'nhl_game' and db.get('working') != db.get('original')

    # --- the slice -------------------------------------------------------------------------------------------------------
    def _mine(self):
        """The pictures a change of Overtime's is about."""
        out = set()
        for entry, recipe in suite_keep.in_place(list((self.suite.undo_info or {}).get('entries') or [])):
            if entry['kind'] == suite_keep.TEXTURES:
                out |= set((recipe or {}).get('pictures') or ())
            elif entry['kind'] == 'centerice':
                out.add(suite_keep._slot_name({'key': suite_keep.key_of(entry)}))
        return out

    def view(self):
        c, suite = self.ctl, self.suite
        with c.lock:
            facts, game, scan = suite.facts or {}, self._now(), dict(self.scan)
            busy = bool(suite.run or c.busy)
            if self.game is not None and game is None and scan['state'] == 'ready':
                scan['state'] = 'stale'         # the files changed: the page asks for a new read by itself
            there = bool(facts.get('root') and facts.get('shape_ok'))
            out = {'state': scan['state'], 'error': scan['error'], 'busy': busy, 'game': there, 'key': '', 'team': self.team, 'teams': [],
                   'groups': [], 'colours': [], 'shared': [], 'note': '', 'can': {'read': there and not busy,
                                                                               'write': there and not busy and not suite.write_problem},
                   'why': suite.write_problem or ''}
            if game is None or scan['state'] != 'ready':
                return out
            out['key'] = game['key']
            out['teams'] = sorted(({'id': n, 'name': t['name'], 'league': t['league'], 'league_name': t['league_name']}
                                   for n, t in game['teams'].items()), key=lambda t: _plain(t['name']))
            team = game['teams'].get(self.team)
            if team is None:
                return out
            mine, groups = self._mine(), {}
            for group, slot in of_team(game, self.team):
                row = game['rows'].get(slot)
                ice = self._ice_slot(slot)
                groups.setdefault(group, []).append({
                    'key': suite_texcat.key(slot), 'title': _title(slot, suite_texcat.classify(slot)), 'file': slot, 'ice': ice,
                    'w': row['w'] if row else 0, 'h': row['h'] if row else 0, 'fmt': row['fmt'] if row else '', 'mine': slot in mine})
            out['groups'] = [{'id': group, 'label': label, 'pictures': groups[group]} for group, label in GROUPS if group in groups]
            shown, last = [], ''
            for field, group, name in COLOURS:
                if field in team['colours']:
                    if group != last:
                        shown.append({'label': group, 'colours': []})
                        last = group
                    shown[-1]['colours'].append({'field': field, 'label': name, 'value': _hex(team['colours'][field])})
            out['colours'] = shown
            for what, field in (('logo', 'art'), ('center line', 'line')):
                others = [t['name'] for n, t in game['teams'].items() if n != self.team and t[field] == team[field] >= 0]
                if others:
                    out['shared'].append({'what': what, 'names': sorted(others, key=_plain)[:6], 'more': max(0, len(others) - 6)})
            if self.team == UTAH:
                out['note'] = ("In the game's own files this team is Arizona. The Utah update shows its own pictures over many of these "
                               'while you play.')
            return out
