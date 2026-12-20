"""The Roster tab's Move / trade and Release windows. The window's picks live in the page; these calls list the clubs, try the
picks on a copy of the roster (roster_trial) to say what would happen, and make the change. docs/CORE24.md "Edits"."""
import nhl24_core as core
from nhl24_core.vendor.rostertool.leagues import LEAGUES

from . import roster_trial
from .rail import FREE
from .registry import Part
from .roster_ctl import ROW_LIMIT, order


def own_rosters(key):
    """Can players be moved to this league? National, classic and prospect teams borrow theirs."""
    return key == FREE or (key in LEAGUES and LEAGUES[key].roster_rules is not None)


class TradeCtl(Part):
    CALLS = {'trade_leagues': 'leagues', 'trade_clubs': 'clubs', 'trade_club': 'club', 'trade_try': 'attempt',
             'trade_make': 'make'}

    def leagues(self):
        """{leagues: [{value, label}]} a player can go to, the free agents last."""
        with self.ctl.lock:
            return {'leagues': [{'value': k, 'label': v} for k, v in self.ctl.rail.leagues() if own_rosters(k)]}

    def clubs(self, league):
        with self.ctl.lock:
            return {'clubs': [{'value': t['id'], 'label': t['name']} for t in self.ctl.rail.listed(league)]}

    def club(self, team):
        """A club to pick players of: {team, league, size, limit, free: numbers nobody wears, players: [{id, name, position,
        overall}]}. The free agents are too many to pick from: no players."""
        c = self.ctl
        with c.lock:
            if c.session is None:
                return None
            got = c.session.roster.team(team)
            rows = [] if team == 0 else sorted((p for p in got['players'] if p['rostered']), key=order)
            worn = {p['number'] for p in rows}
            return {'team': c.parts['roster'].chip(team), 'league': c.rail.league_of(team), 'size': len(rows),
                    'limit': ROW_LIMIT, 'free': [n for n in range(1, 100) if n not in worn],
                    'players': [{k: p[k] for k in ('id', 'name', 'position', 'overall')} for p in rows]}

    def _plan(self, spec):
        """(steps, clubs, the club they leave, what is missing) of the window's picks {a: [ids], to, b: [ids]}."""
        r = self.ctl.session.roster
        a, b, to = list(spec.get('a') or []), list(spec.get('b') or []), spec.get('to')
        if not a:
            return [], [], None, 'Pick who goes.'
        homes = {r.player(i)['team'] for i in a}
        if len(homes) != 1:
            return [], [], None, 'Everybody who goes must be on the same club.'
        home = homes.pop()
        if to is None:
            return [], [], home, 'Pick where they go.'
        if to == home:
            return [], [], home, 'They are already there.'
        if b:
            if home == 0 or to == 0:
                return [], [], home, 'A trade is between two clubs.'
            return [lambda x: x.trade(a, b)], [home, to], home, ''
        return [lambda x, i=i: x.move_player(i, to) for i in a], [home, to], home, ''

    def attempt(self, spec):
        """What the picks would do: {can, hint, problem, changes, clubs: [{team, before, after, lines}], limit}."""
        c = self.ctl
        nothing = {'can': False, 'hint': '', 'problem': '', 'changes': [], 'clubs': [], 'limit': ROW_LIMIT}
        with c.lock:
            if c.session is None:
                return nothing
            try:
                steps, clubs, _home, hint = self._plan(spec)
            except core.CoreError as err:
                return {**nothing, 'problem': str(err)}
            if hint:
                return {**nothing, 'hint': hint}
            got = roster_trial.run(c.session.roster, steps, clubs)
            chip = c.parts['roster'].chip
            return {**nothing, 'can': not got['problem'], 'problem': got['problem'], 'changes': got['changes'],
                    'clubs': [{**x, 'team': chip(x['team'])} for x in got['clubs']]}

    def make(self, spec):
        """Do it, when the trial says it works: {made: edits, problem}. Each player moved is one edit, a trade is one."""
        c = self.ctl
        with c.lock:
            tried = self.attempt(spec)
            if not tried['can']:
                return {'made': 0, 'problem': tried['problem'] or tried['hint']}
            steps, _clubs, home, _hint = self._plan(spec)
            made = 0
            for step in steps:
                got = c.edit(step, team=home or spec['to'], tab='roster')
                if 'error' in got:
                    return {'made': made, 'problem': got['error']}
                made += got['changed']
        if made > 1:
            c.say(f'{made} players moved.', 'good')
        return {'made': made, 'problem': ''}
