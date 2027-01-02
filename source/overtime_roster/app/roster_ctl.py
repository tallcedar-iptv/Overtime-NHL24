"""The Roster tab: the players of the rail's team (or of its league, or everybody), and the picked player's card.

The slice `roster` has the tab's state and the card; the players themselves are fetched with the call roster_rows when
`rows_key` changes, so a pick does not send a long list again. What is typed on the card lives in the page and is sent here
shortly after each key (roster_typed): kept for each player until it is applied or dropped, so picking another player loses
nothing, and Save asks about it. Every change of the roster goes through ctl.edit.

The windows are trade_ctl, newplayer_ctl and sheets_ctl; checks of typed values are in roster_check.
"""
import threading
import unicodedata

import nhl24_core as core
from nhl24_core import players as core_players
from nhl24_core.world import ROW_LIMIT      # how many players fit on a team

from . import paths, player_faces, roster_check as check, roster_jersey, suite_engine, suite_gen4b, suite_image, teamlook
from .ages_ctl import reword
from .registry import Part

SCOPES = ('team', 'league', 'all')
POSITIONS = {p: i for i, p in enumerate(('C', 'LW', 'RW', 'LD', 'RD', 'G'))}
LETTERS = {'C': 'Captain', 'A': 'Alternate'}
NO_LETTER_GOALIE = 'A goalie wears no letter.'
NO_LETTER_FREE = 'A free agent wears no letter. Move the player to a club first.'
BAR_NAMES = {'Puck Skills': 'Hands', 'Rebound Control': 'Rebounds', 'Puck Handling': 'Handling'}
EVERYBODY = 10 ** 6

# the Check roster window: each rule of nhl24_core's problems() in plain words
RULES = {
    'lines': ('Lines', 'Open the Lines tab for this team and repair them there.'),
    'number': ('Two players with one number', 'The game accepts it. To fix it, give one of them a free number on the card.'),
    'letters': ('Letters', 'A team has one captain and two alternates. Set them on the cards.'),
    'too_many': ('Too many players', f'Move or release players until {ROW_LIMIT} are left.'),
    'empty_row': ('Empty places', 'A place on the roster holds nobody.'),
    'two_clubs': ('On two clubs', 'Use Move / trade to put the player on the right club.'),
    'wrong_club': ('On the wrong club', 'Use Move / trade to put the player on the right club.'),
    'no_ratings': ('No ratings', 'A player without ratings cannot play.'),
    'strategy': ('Strategy', 'Set it again on the Strategy tab.'),
    'capacity': ('Roster file full', 'Take back the last edits in My edits.'),
    'row_keys': ('Damaged places', 'Take back the last edits in My edits.'),
    'franchise_overall': ('Overall differs in Franchise', 'Franchise works the overall out from the attributes. '
                          'Make Franchise-ready keeps the overall shown here and moves the attributes to match. One Undo takes it back.'),
}


# letters Unicode does not take apart into a plain one and an accent
WHOLE_LETTERS = str.maketrans({'ø': 'o', 'Ø': 'O', 'ł': 'l', 'Ł': 'L', 'đ': 'd', 'Đ': 'D', 'æ': 'ae', 'Æ': 'AE', 'ı': 'i'})


def norm(text):
    """Letters without accents and case: what a search compares."""
    text = unicodedata.normalize('NFKD', str(text or '').translate(WHOLE_LETTERS))
    return ' '.join(''.join(c for c in text if not unicodedata.combining(c)).casefold().split())


def named(rows, text):
    """The rows whose name has every word of a search in it."""
    words = norm(text).split()
    if not words:
        return rows
    return [p for p in rows if all(w in name for name in (norm(p['name']),) for w in words)]


def order(p):
    return POSITIONS.get(p['position'], 9), -(p['overall'] or 0), p['last'], p['id']


class RosterCtl(Part):
    SLICES = {'roster': 'view'}
    CALLS = {'roster_rows': 'rows', 'roster_search': 'search', 'roster_pick': 'pick', 'roster_typed': 'keep_typed',
             'roster_apply': 'apply', 'roster_undo': 'undo', 'roster_check': 'problems', 'roster_show': 'show',
             'roster_warm': 'warm', 'roster_chips': 'chips', 'roster_franchise_fix': 'franchise_fix',
             'roster_utah_colours': 'utah_colours', 'roster_face': 'face', 'roster_photos': 'photos'}
    TAB = 'roster'

    def __init__(self, ctl):
        super().__init__(ctl)
        self.reset = 0          # counts up when the page must drop what it holds
        self.photo_scans = 0    # counts up after a photo scan: the page asks for the shown face again
        self.seq = 0            # the newest message of the page: one that was overtaken on the way is left out
        oodle = lambda: ctl.parts['suite']._ensure_oodle_job()
        self.faces = player_faces.Faces(self._face_index, oodle)
        self.jerseys = roster_jersey.Jerseys(self._face_index, oodle)
        self._index_lock, self._index = threading.Lock(), (None, None)
        self._fresh()

    def _fresh(self):
        self.query, self.scope = '', 'team'
        self.typed = {}         # {player id: {field: what was typed}}, not applied yet
        self.mine = {}          # {player id: [(edit id, {field: value before})]}: the edits made on his card
        self.gone = {}          # {edit id: the edit that put it back}
        self.seen = None        # the rail team the list last followed
        self._listed = (None, None)
        self._all = (None, [])
        self.reset += 1

    # --- the open roster (under ctl.lock) ------------------------------------------------------------------------------
    def version(self):
        """The newest edit's id: another one after every edit, undo and redo."""
        s = self.ctl.session
        edits = s.roster.edits() if s else []
        return edits[0]['id'] if edits else 0

    def chip(self, team, name=''):
        if team == 0:
            return {'id': 0, 'code': 'FA', 'name': 'Free agents', 'colours': list(teamlook.GREY)}
        look = teamlook.read(self.ctl.session.roster)
        return {'id': team, 'code': look.code(team), 'name': look.name(team) or name, 'colours': look.colours(team)}

    def rows_key(self):
        c = self.ctl
        return f'{self.version()}|{self.scope}|{c.league}|{c.team}|{self.query}' if c.session and c.team is not None else ''

    def players(self):
        """The PlayerRows the list shows, in its first order: a team by position, more than one team by overall."""
        c = self.ctl
        key = self.rows_key()
        if self._listed[0] == key:
            return self._listed[1]
        r, text = c.session.roster, self.query
        if self.scope == 'all':
            found = named(self.everybody(), text)
        else:
            teams = [c.team] if self.scope == 'team' else [t['id'] for t in c.rail.listed(c.league)]
            rows = {}
            for team in teams:
                for p in r.team(team)['players']:
                    rows.setdefault(p['id'], p)
            found = named(list(rows.values()), text)
        found = sorted(found, key=order if self.scope == 'team' else
                       lambda p: (-(p['overall'] or 0), p['last'], p['id']))
        self._listed = (key, found)
        return found

    def everybody(self):
        """Every PlayerRow, kept until the next edit: reading them takes a moment."""
        if self._all[0] != self.version():
            self._all = (self.version(), self.ctl.session.roster.search('', limit=EVERYBODY)['players'])
        return self._all[1]

    def warm(self):
        """The player is about to search: read everybody now, so the first letter is answered at once."""
        with self.ctl.lock:
            if not self.ctl.rail.why():
                self.everybody()

    def rows(self):
        """The list: {key, teams: {number: chip, or its name alone when its chip is not read yet (chips())}, rows: [[id, position, number, name, letter, age, type, type name, overall,
        team number, '' or [code, name] of the NHL club that holds his rights while he plays outside the NHL and the AHL]]}."""
        with self.ctl.lock:
            if self.ctl.rail.why():
                return {'key': '', 'teams': {}, 'rows': []}
            found = self.players()
            cal = self.ctl.parts['ages'].calendar()
            if cal.converts:                    # the real age: the years the birth date was moved come off again
                found = [{**x, 'age': x['age'] - cal.years(x['id'])} for x in found]
            teams, look = {p['team']: p['team_name'] for p in found}, teamlook.read(self.ctl.session.roster)
            return {'key': self.rows_key(), 'teams': {n: self.chip(n, name) if n == 0 or look.knows(n) else name for n, name in teams.items()},
                    'rows': [[p['id'], p['position'], p['number'], p['name'], p['letter'], p['age'], p['type'],
                              p['type_name'], p['overall'], p['team'], [p['parent'], p['rights']] if p.get('rights') else ''] for p in found]}

    def chips(self, teams):
        """{teams: {number: chip}} of the teams in view."""
        with self.ctl.lock:
            if self.ctl.session is None:
                return {'teams': {}}
            return {'teams': {n: self.chip(n) for n in teams[:100]}}

    # --- the rail ------------------------------------------------------------------------------------------------------
    def follow(self, team):
        """The rail picked a team: the list shows it and its first player is picked. The same team again (the tab is
        shown again) keeps the pick."""
        c = self.ctl
        with c.lock:
            if c.session is not None and team is not None and (team != self.seen or c.player is None):
                self.seen, self.query, self.scope = team, '', 'team'
                found = self.players()
                c.player = found[0]['id'] if found else None
        c.changed('roster')

    def roster_changed(self):
        self._fresh()

    def _player(self, pid):
        """The Player with real age and birth date, or None when he is not in the roster (his making was taken back)."""
        try:
            return self.ctl.parts['ages'].player(self.ctl.session.roster.player(pid))
        except core.CoreError:
            return None

    def _drafts(self):
        """[Player] with typed values; a draft whose player or difference is gone is dropped."""
        out = []
        for pid in list(self.typed) if self.ctl.session is not None else ():
            p = self._player(pid)
            kept = self._differs(p, self.typed[pid]) if p else {}
            if kept:
                self.typed[pid] = kept
                out.append(p)
            else:
                del self.typed[pid]
        return out

    def dirty(self, team):
        return bool(self.typed) and any(p['team'] == team for p in self._drafts())

    def drafts(self):
        with self.ctl.lock:
            who = [p['name'] for p in self._drafts()]
        more = f' and {len(who) - 4} more' if len(who) > 4 else ''
        return f"Typed on the Roster tab and not applied: {', '.join(who[:4])}{more}." if who else ''

    # --- the slice -----------------------------------------------------------------------------------------------------
    def view(self):
        c = self.ctl
        with c.lock:
            why = c.rail.why()
            if why:
                return {'why': why, 'loaded': c.session is not None, 'team': None, 'card': None, 'busy': bool(c.busy)}
            r = c.session.roster
            found, team, league = self.players(), self.chip(c.team), dict(c.rail.leagues()).get(c.league, '')
            pending = {e['id'] for e in c.session.pending() if not e['undone']}
            info = r.team(c.team)['team'] if self.scope == 'team' else {}
            if c.player is not None and self._player(c.player) is None:
                c.player = found[0]['id'] if found else None        # his making was taken back
            return {'why': '', 'loaded': True, 'busy': bool(c.busy), 'team': team, 'scope': self.scope, 'league': league,
                    'title': {'team': team['name'], 'all': 'All players', 'league': league}[self.scope],
                    'query': self.query, 'photos': self.photo_scans, 'count': len(found), 'rows_key': self.rows_key(), 'selected': c.player,
                    'edited': sorted({p for e in r.edits() if e['id'] in pending for p in e['players']}),
                    'drafts': [p['id'] for p in self._drafts()], 'trouble': info.get('problems', []), 'card': self.card()}

    def card(self):
        """The picked player's card, or None."""
        c = self.ctl
        if c.player is None:
            return None
        try:
            p = c.parts['ages'].player(c.session.roster.player(c.player))
        except core.CoreError as err:
            return {'id': c.player, 'why': str(err)}
        values = self.values(p)
        groups = {}
        for f in p['fields']:
            if f['section'] == 'attributes':
                groups.setdefault(f['group'], []).append({k: f[k] for k in ('key', 'label', 'low', 'high')})
        bars = [{'label': BAR_NAMES.get(title, title), 'value': round(sum(values[f['key']] for f in fs) / len(fs))}
                for title, fs in groups.items()]
        back, typed = self._to_undo(p['id']), self.typed.get(p['id'])
        return {'id': p['id'], 'why': '', 'reset': self.reset, 'version': self.version(), 'title': p['name'],
                'goalie': p['group'] == 'G',
                'note': ' \u00b7 '.join(x for x in (p['position'], f"#{p['number']}", LETTERS.get(p['letter'], '')) if x),
                'sub': ' \u00b7 '.join(x for x in (f"{p['age']} years", p['role_name']) if x),
                'team': self.chip(p['team'], p['team_name']), 'free': p['team'] == 0, 'rights': p.get('rights', ''),
                'status': '' if p['team'] == 0 else 'Dressed' if p['dressed'] else 'Scratch',
                'values': values, 'fields': [f for f in p['fields'] if f['section'] != 'attributes'],
                'groups': [{'title': title, 'fields': fs} for title, fs in groups.items()], 'bars': bars,
                'abilities': p['abilities'], 'overall_check': p['overall_check'] or '',
                'locked': {'letter': NO_LETTER_GOALIE if p['group'] == 'G' else NO_LETTER_FREE if p['team'] == 0 else ''},
                'edited': p['edited'], 'can_undo': back is not None,
                'undo_label': f"Take back: {back['message']}" if back else '',
                'typed': typed, 'check': self._check(p, typed) if typed else None}

    @staticmethod
    def values(p):
        return {**{f['key']: f['value'] for f in p['fields']}, 'gold': p['gold'], 'silver': list(p['silver'])}

    # --- faces ---------------------------------------------------------------------------------------------------------
    def _face_index(self, root):
        """The suite's index when it holds this state of the game, else the one kept on disk (built when there is none). The
        face and the jersey threads share it."""
        with self._index_lock:
            known = self.ctl.parts['suite']._known_index(root)
            key = suite_gen4b.index_key(root)
            if known and known[1] == key:
                return known[0]
            if self._index[0] != (root, key):
                self._index = (root, key), suite_gen4b.load_or_build_index(
                    root, cache_dir=paths.app_path(paths.CACHE, 'suite', 'index'))
            return self._index[1]

    def face(self, pid):
        """{state: 'ready', url} | {state: 'none', why, jersey: {key, name, number} or None} | {state: 'loading'}: ask again.
        It never waits for the game files. Without a face the page draws the back of the team's jersey: `key` is what
        jersey-3d/<key>.bin answers."""
        c = self.ctl
        with c.lock:
            world = getattr(c.session.roster, '_world', None) if c.session is not None else None      # a made-up roster has none
            if world is None or pid not in world.at:
                return {'state': 'none', 'why': player_faces.NO_PORTRAIT, 'jersey': None}
            player = {'id': pid, 'name': world.name(pid), 'number': world.bio(pid, 'lOnr'), 'flag': world.bio(pid, 'SvcL')}
            root = (c.parts['suite'].facts or {}).get('root', '')
            busy = bool(c.busy)                 # a job may be writing the game files: nothing new is read meanwhile
        why = player_faces.NO_PORTRAIT if not player['flag'] else player_faces.NOT_IN_GAME
        if player['flag'] and root:
            answer = self.faces.ask(root, player, read=not busy)
            if answer is None:
                return {'state': 'loading'}
            if answer['png'] is not None:
                return {'state': 'ready', 'url': suite_image.png_data_url(answer['png'])}
            why = answer['why']
        jersey = self._jersey_back(root, pid, read=not busy) if root else ''
        return {'state': 'loading'} if jersey is None else {'state': 'none', 'why': why, 'jersey': jersey or None}

    def _jersey_back(self, root, pid, read=True):
        """{key, name, number} of the player's team jersey; '' when there is none; None while it is looked up."""
        c = self.ctl
        with c.lock:
            p = self._player(pid) if c.session is not None else None
            if p is None or not p['team']:
                return ''                       # a free agent has no team jersey
            chip = c.rail.chip(p['team'])
            team = (p['team'], chip['name'] if chip else p['team_name'], c.rail.league_of(p['team']))
            values = self.values(p)
        key = self.jerseys.ask(root, *team, read=read)
        return key and {'key': key, 'name': values.get('last') or p['name'], 'number': values.get('number', p['number'])}

    # --- typed values --------------------------------------------------------------------------------------------------
    def _differs(self, p, typed):
        """What was typed and is not what his card has. An overall typed along with attributes counts in any case: without
        it the overall moves with them."""
        now = self.values(p)
        if not isinstance(typed, dict):
            return {}

        def same(k):
            if k == 'silver':
                return [str(x) for x in typed[k] or [] if str(x or 0) != '0'] == [str(x) for x in now[k]]
            return str('' if typed[k] is None else typed[k]).strip() == str(now[k])
        kept = {k: v for k, v in typed.items() if k in now and not same(k)}
        if 'overall' in typed and self._attributes(p) & set(kept):
            kept['overall'] = typed['overall']
        return kept

    @staticmethod
    def _attributes(p):
        return {f['key'] for f in p['fields'] if f['section'] == 'attributes'}

    def _parse(self, p, typed):
        """(changes for edit_player, [{key, text}] of what is wrong)."""
        known, changes, wrong = {f['key']: f for f in p['fields']}, {}, []
        for k in known:         # in the card's order: the first one wrong is the one told
            if k in typed:
                raw = typed[k]
                got, text = check.value(known[k], raw)
                if not text and k == 'number' and got not in p['free_numbers']:
                    text = check.number_taken(got, p['free_numbers'], self._wearer(p, got))
                if not text and k == 'letter' and got and p['team']:
                    text = self._letters_full(p, got)
                if text:
                    wrong.append({'key': k, 'text': text})
                else:
                    changes[k] = got
        if 'gold' in typed or 'silver' in typed:
            gold = check.whole(typed.get('gold', p['gold'])) or 0
            silver = [x for x in map(check.whole, typed.get('silver', p['silver']) or []) if x]
            if len({gold, *silver} - {0}) != len(silver) + bool(gold):
                wrong.append({'key': 'silver', 'text': 'The same X-Factor is picked twice.'})
            else:
                changes.update(gold=gold, silver=silver)
        return changes, wrong

    def _letters_full(self, p, letter):
        """Why he cannot have a letter: a club has three, and a new C takes the captain's."""
        worn = [x for x in self.ctl.session.roster.team(p['team'])['players'] if x['letter'] and x['id'] != p['id']]
        if letter == 'C':
            captain = next((x for x in worn if x['letter'] == 'C'), None)
            worn = [x for x in worn if x is not captain]
        if len(worn) < 3:
            return ''
        return f"Three others wear a letter already: {', '.join(x['name'] for x in worn)}. Take one off first."

    def _wearer(self, p, number):
        return next((x['name'] for x in self.ctl.session.roster.team(p['team'])['players']
                     if x['number'] == number and x['id'] != p['id']), '') if p['team'] else ''

    def _check(self, p, typed):
        """{problems, overall, warning} of typed values: what is wrong with them and the overall they would make."""
        changes, wrong = self._parse(p, typed)
        attributes = {k: v for k, v in changes.items() if k in self._attributes(p)}
        overall, warning = changes.get('overall', p['overall']), ''
        if attributes:
            seen = self.ctl.session.roster.preview_overall(p['id'], attributes)
            typed_overall = changes.get('overall')
            if typed_overall is not None and typed_overall != seen['overall']:
                warning = f"These ratings give {seen['overall']} in Franchise; that is the overall that will be saved."
            else:
                warning = seen['warning'] or ''
            overall = seen['overall']
        elif changes.get('overall') not in (None, p['overall']):
            warning = 'The ratings will move to give this overall.'
        return {'problems': wrong, 'overall': overall, 'warning': warning}

    def _edit_card(self, pid, changes, team):
        """edit_player through ctl.edit. A birth date is the real one here: it is stored on the roster's calendar, and the
        edit says the real dates."""
        ages = self.ctl.parts['ages']
        if set(changes) & {'birth', 'first', 'last'}:
            ages.remember(pid)
        if 'birth' not in changes or not ages.calendar().years(pid):
            return self.ctl.edit(lambda r: r.edit_player(pid, changes), team=team, tab='roster')
        cal = ages.calendar()
        stored = {**changes, 'birth': cal.stored(pid, changes['birth'])}

        def work(roster):
            was = core_players.birth(roster._world, pid)
            made = roster.edit_player(pid, stored)
            if not made['changed']:
                return made
            said = f"{was} -> {stored['birth']}"
            real = f"{cal.real(pid, was)} -> {changes['birth']}"
            return reword(roster, made, made['message'].replace(said, real),
                          [line.replace(said, real) for line in made['changes']])
        return self.ctl.edit(work, team=team, tab='roster')

    def _newer(self, seq):
        """False for a message of the page that a newer one overtook."""
        if not isinstance(seq, (int, float)):
            return True
        if seq < self.seq:
            return False
        self.seq = seq
        return True

    def _keep(self, pid, values):
        """Keep what was typed for a player; True when the marks of the list and the rail change."""
        before, p = set(self.typed), self._player(pid)
        kept = self._differs(p, values) if p else {}
        if kept:
            self.typed[pid] = kept
        else:
            self.typed.pop(pid, None)
        return set(self.typed) != before

    def keep_typed(self, pid, values, seq=None):
        """The page's typed values of a player, a moment after the last key: {problems, overall, warning}."""
        c = self.ctl
        with c.lock:
            if c.session is None or not self._newer(seq):
                return None
            marks = self._keep(pid, values)
            typed = self.typed.get(pid)
            reply = self._check(self._player(pid), typed) if typed else {'problems': [], 'overall': None, 'warning': ''}
        if marks:
            c.changed('roster', 'rail')
        return reply

    # --- what the page does --------------------------------------------------------------------------------------------
    def search(self, text='', scope=None):
        c = self.ctl
        with c.lock:
            self.query = ' '.join(str(text or '').split())[:60]
            if scope in SCOPES:
                self.scope = scope
        c.changed('roster')

    def pick(self, pid, draft=None, seq=None):
        """Pick a player. draft {id, values}: what is typed for the one before, which is kept."""
        c = self.ctl
        left = ''
        with c.lock:
            if c.session is None or not self._newer(seq):
                return
            if draft:
                self._keep(draft['id'], draft['values'])
                if draft['id'] in self.typed and draft['id'] != pid:
                    left = self._player(draft['id'])['name']
            c.player = pid
        if left:
            c.say(f'The changes typed for {left} are kept but not applied. Go back to that card and press Apply.', 'caution')
            c.changed('rail')
        c.changed('roster')

    def show(self, team, pid=None):
        """Go to a team, and to a player of it."""
        c = self.ctl
        with c.lock:
            if c.session is None:
                return
            p = self._player(pid) if pid is not None else None
            team = p['team'] if p else team
            self.seen = None                # the list shows the team, whatever was searched
        c.rail.pick_team(team)
        if p:
            with c.lock:
                c.player = pid
            c.changed('roster')

    def apply(self, pid, values, seq=None):
        """Write a card's typed values into the open roster, as one edit: {applied}, or {problems} with nothing changed."""
        c = self.ctl
        with c.lock:
            if c.session is None:
                return None
            self._newer(seq)
            self._keep(pid, values)
            typed, p = self.typed.get(pid), self._player(pid)
            if not typed or p is None:
                return {'applied': False, 'problems': []}
            changes, wrong = self._parse(p, typed)
            if wrong:
                c.say(f"Not applied. {wrong[0]['text']}", 'caution')
                c.changed('roster')
                return {'applied': False, 'problems': wrong}
            before = self.values(p)
            made = self._edit_card(pid, changes, p['team'])
            if 'error' in made:
                return {'applied': False, 'problems': [{'key': '', 'text': made['error']}]}
            self.typed.pop(pid, None)
            self.reset += 1
            if made['changed']:
                keys = {*changes, 'overall'}
                if 'overall' in changes:        # a typed overall moves the attributes: Undo puts those back as well
                    keys |= {f['key'] for f in p['fields'] if f['section'] == 'attributes'}
                self.mine.setdefault(pid, []).append((made['edit_id'], {k: before[k] for k in keys}))
        c.changed('roster', 'rail')
        return {'applied': True, 'problems': []}

    def apply_draft(self, draft):
        """Save was pressed with values typed on the card: apply them first. {'error'} stops the save."""
        got = self.apply(draft['id'], draft['values'])
        return {'error': got['problems'][0]['text']} if got and got['problems'] else None

    def _to_undo(self, pid):
        """The newest edit made on a player's card that still counts: {id, message, before}, or None."""
        edits = {e['id']: e for e in self.ctl.session.roster.edits()}
        for ident, before in reversed(self.mine.get(pid, [])):
            if ident in edits and self.gone.get(ident) not in edits:
                return {'id': ident, 'message': edits[ident]['message'], 'before': before}
        return None

    def undo(self, pid, what='applied', seq=None):
        """The card's Undo my edit: forget what is typed ('typed'), or take back the newest edit made on his card. When
        other edits came after it they stay: his values are set back, as an edit of its own."""
        c = self.ctl
        with c.lock:
            if c.session is None:
                return None
            self._newer(seq)
            if what == 'typed':
                self.typed.pop(pid, None)
                self.reset += 1
                c.say('What you typed is dropped.')
                c.changed('roster', 'rail')
                return None
            back, p = self._to_undo(pid), self._player(pid)
            if back is None or p is None:
                return {'problems': [{'key': '', 'text': 'There is no edit of this card to take back.'}]}
            self.typed.pop(pid, None)
            self.reset += 1
            waiting = [e['id'] for e in c.session.pending() if not e['undone']]
            if waiting and waiting[-1] == back['id']:
                return c.parts['save'].undo()
            now = self.values(p)
            changes = {k: v for k, v in back['before'].items() if now[k] != v}
            if p['team'] == 0 or p['group'] == 'G':
                changes.pop('letter', None)         # he left the club he wore it for
            if changes:
                made = self._edit_card(pid, changes, p['team'])
                if 'error' in made:
                    return {'problems': [{'key': '', 'text': made['error']}]}
                self.gone[back['id']] = made['edit_id']
            else:
                self.gone[back['id']] = back['id']
        c.changed('roster', 'rail')
        return None

    def franchise_fix(self):
        """Make Franchise-ready: every player whose overall Franchise would work out differently keeps the overall shown
        and gets attributes that give it. One undo step. Returns {changed} or {error}."""
        made = self.ctl.edit(lambda r: r.franchise_fix(), tab='roster')
        if 'error' in made:
            return {'error': made['error']}
        return {'changed': made['changed'], 'message': made['message']}

    def utah_colours(self):
        """Write the Utah Mammoth colours into the open roster as one undoable edit, never by itself."""
        from . import utah_colours
        from .suite_common import SuiteError
        try:
            made = self.ctl.edit(lambda r: utah_colours.apply_to_roster(r), tab='roster')
        except SuiteError as err:
            self.ctl.say(str(err), 'bad')
            return {'error': str(err)}
        if 'error' in made:
            return {'error': made['error']}
        return {'changed': made['changed'], 'message': made['message']}

    def photos(self):
        """Scan player photos: read only what this tab needs of the game (its index and the player databases, and those of
        an installed mod package whose rosters were left out), then give players without a photo theirs as one undoable
        edit. A job; the Suite tab is not needed for it."""
        c = self.ctl
        with c.lock:
            root = (c.parts['suite'].facts or {}).get('root', '')
            session = c.session
        if session is None:
            return c.say('Pick a roster in Settings first.', 'bad')
        if not root:
            return c.say(suite_engine.MSG_NO_GAME, 'bad')
        suite = c.parts['suite']

        def work():
            suite._ensure_oodle_job()

            def prog(_text, n=None, total=None):
                if n is not None:
                    c.say('Reading the list of game pictures...', 'info', .5 * n / total if total else -1)
            index = suite._index_for_job(root, progress=prog)
            note = ''
            c.say("Reading the mod's player photos...", 'info', .5)
            try:
                player_faces.package_people(root)
            except Exception as err:  # noqa: BLE001  the game's own databases still name most of them
                c.host.log(f"The mod package's player list could not be read: {err}")
                note = " The mod package's own player list could not be read, so some new players may be missing."
            c.say('Matching the photos to the players...', 'info', .9)
            lists = player_faces.owners(root, index, suite_gen4b.index_key(root), lists=True)
            return lists, set(index.get('res') or {}), note

        def done(result):
            lists, pictures, note = result
            self.faces.forget()
            with c.lock:
                self.photo_scans += 1
                same = c.session is session
            if not same:
                return c.say('The photos are read. Another roster was opened meanwhile: scan again for it.', 'info')
            made = c.edit(lambda r: player_faces.link_photos(r, lists, pictures), tab='roster')
            c.changed('roster')
            if 'error' in made:
                return None
            if made['changed']:
                c.say(f"{made['message']} Press Save to keep it; Undo takes it back.{note}", 'caution' if note else 'good')
            else:
                c.say(f'The player photos are read. No player needs another one.{note}', 'caution' if note else 'good')
            return None
        if c.busy:
            return c.say(f'Wait for this to finish first: {c.busy}', 'bad')
        c.job('Scanning the player photos...', work, done)
        return None

    def problems(self):
        """The Check roster window: {blocking, warnings}, each [{title, help, rows: [{text, team, player}]}]."""
        c = self.ctl
        with c.lock:
            if c.session is None:
                return None
            got = c.session.roster.problems()

        def grouped(rows):
            out = {}
            for p in rows:
                title, words = RULES.get(p['rule'], (p['rule'], ''))
                out.setdefault(p['rule'], {'rule': p['rule'], 'title': title, 'help': words, 'rows': []})['rows'].append(
                    {'text': p['message'], 'team': p['team'], 'player': p['player']})
            return list(out.values())
        return {'blocking': grouped(got['blocking']), 'warnings': grouped(got['warnings'])}
