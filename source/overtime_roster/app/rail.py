"""The rail: one league and one team for the three team tabs (Roster, Lines, Strategy). docs/CONTRACT.md "The rail".

The pick is the Controller's `league` (nhl24_core's league key, or FREE) and `team` (its team number: 1-32 the NHL clubs,
0 the free agents). A pick tells the tab in view (`follow(team)`); the others catch up when they are shown (Shell.tab).
"""
from . import teamlook
from .registry import Part
from .shell import TEAM_TABS

NHL = 'nhl'
FREE, FREE_AGENTS = 'free', 0
TIP = 'Alt+Up / Alt+Down: the next team'
NO_ROSTER = 'Pick a roster in Settings first.'


class Rail(Part):
    SLICES = {'rail': 'view'}
    CALLS = {'rail_league': 'pick_league', 'rail_team': 'pick_team', 'rail_step': 'step'}

    def __init__(self, ctl):
        super().__init__(ctl)
        self.picks = {}             # league -> the team last picked in it
        self._rows = {}             # league -> its rows, until the roster changes (edited)
        self._leagues = None

    # --- the open roster's teams (under ctl.lock) ----------------------------------------------------------------------
    def leagues(self):
        """[(key, name)]: the leagues whose teams can be edited, then the free agents."""
        if self._leagues is None and self.ctl.session is not None:
            self._leagues = [(x['key'], x['name']) for x in self.ctl.session.roster.leagues() if x['playable']]
            self._leagues.append((FREE, 'Free agents'))
        return self._leagues or []

    def listed(self, league):
        """[{id, code, name, colours, count}] of a league, by name."""
        s = self.ctl.session
        if s is None or league is None:
            return []
        if league not in self._rows:
            teams = [s.roster.team(FREE_AGENTS)['team']] if league == FREE else s.roster.teams(league)
            look = teamlook.read(s.roster)
            look.learn(teams)
            self._rows[league] = sorted(
                ({'id': t['number'], 'name': look.name(t['number']) or t['name'], 'count': t['players'],
                  'code': t['code'] or look.code(t['number']), 'colours': look.colours(t['number'])} for t in teams),
                key=lambda t: t['name'].lower())
        return self._rows[league]

    def league_of(self, team):
        """The league key of a team number; None when the roster has no such team."""
        if team == FREE_AGENTS:
            return FREE
        at = self.ctl.league
        for league, _name in sorted(self.leagues(), key=lambda x: x[0] != at):      # the one shown first
            if any(t['id'] == team for t in self.listed(league)):
                return league
        return None

    def chip(self, team):
        """{id, code, name, colours} of a team number, for a team chip; None without a roster or a team."""
        if self.ctl.session is None or team is None:
            return None
        row = next((t for t in self.listed(self.league_of(team)) if t['id'] == team), None)
        return {k: row[k] for k in ('id', 'code', 'name', 'colours')} if row else None

    def why(self):
        """What a team tab says in place of its content: no roster, or no team picked. '' when there is both."""
        c = self.ctl
        if c.session is None:
            return c.busy or NO_ROSTER
        return '' if c.team is not None else 'Pick a team in the list.'

    # --- the slice ---------------------------------------------------------------------------------------------------
    def follower(self):
        """The part of the team tab in view, else None."""
        c = self.ctl
        return c.tab_parts.get(c.tab_name) if c.tab_name in TEAM_TABS else None

    def view(self):
        c = self.ctl
        with c.lock:
            s, part = c.session, self.follower()
            out = {'leagues': [], 'league': c.league, 'team': c.team, 'loaded': False, 'status': '',
                   'unit': getattr(part, 'rail_unit', 'players'), 'tip': TIP, 'rows': []}
            if s is None:
                return dict(out, status=c.busy or NO_ROSTER)
            edited = {e['team'] for e in s.pending()}
            for t in self.listed(c.league):
                number = part.rail_number(t) if part else None
                out['rows'].append({
                    **{k: t[k] for k in ('id', 'code', 'name', 'colours')}, 'sel': t['id'] == c.team,
                    'dirty': t['id'] in edited or any(p.dirty(t['id']) for p in c.tab_parts.values()),
                    'number': number or {'text': str(t['count']), 'tip': 'players'}})
            return dict(out, loaded=True, leagues=[{'value': k, 'label': v} for k, v in self.leagues()])

    # --- picks -------------------------------------------------------------------------------------------------------
    def pick_league(self, league):
        c = self.ctl
        with c.lock:
            if league not in dict(self.leagues()):
                return
            self.picks[c.league] = c.team
            c.league = league
            ids = [t['id'] for t in self.listed(league)]
            kept = self.picks.get(league)
            c.team = kept if kept in ids else (ids[0] if ids else None)
        self.moved()

    def pick_team(self, team):
        """Pick a team (another league's too: the rail turns to it)."""
        c = self.ctl
        with c.lock:
            league = self.league_of(int(team)) if c.session is not None else None
            if league is None:
                return
            if league != c.league:
                self.picks[c.league] = c.team
                c.league = league
            c.team = int(team)
        self.moved()

    def step(self, by):
        """The next (+1) or the one before (-1) team of the league; it stops at the ends."""
        c = self.ctl
        with c.lock:
            ids = [t['id'] for t in self.listed(c.league)]
            if not ids:
                return
            at = ids.index(c.team) if c.team in ids else -1
            to = min(len(ids) - 1, max(0, at + (1 if int(by) > 0 else -1)))
            if ids[to] == c.team:
                return
            c.team = ids[to]
        self.moved()

    def moved(self):
        part = self.follower()
        if part is not None:
            part.follow(self.ctl.team)
        self.ctl.changed('rail')

    def shown(self, _tab=None):
        """Another tab shows (Shell.tab): a team tab catches up with the rail; the numbers may change."""
        self.moved()

    def edited(self):
        """The open roster was edited: the counts may be others."""
        self._rows = {}

    def roster_changed(self):
        """Another roster is open: the rail starts on the NHL's first club."""
        c = self.ctl
        self.picks, self._rows, self._leagues = {}, {}, None
        c.league = c.team = None
        if c.session is not None:
            c.league = NHL
            rows = self.listed(NHL)
            c.team = rows[0]['id'] if rows else None
