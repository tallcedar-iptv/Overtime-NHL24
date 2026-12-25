"""The Roster tab's New player window. What is typed lives in the page; these calls give the choices, check the values and make
the player, as one edit. docs/CORE24.md "Create"."""
import nhl24_core as core
from nhl24_core import players
from nhl24_core.update import CAP        # the highest overall the roster update estimates

from . import roster_check as check, roster_trial
from .registry import Part
from .roster_ctl import ROW_LIMIT

NEEDED = ('first', 'last', 'position', 'birth', 'overall')
OPTIONAL = ('hand', 'number', 'height', 'weight', 'type', 'role', 'potential')


def group_of(position):
    return 'G' if position == 'G' else 'D' if position in ('LD', 'RD') else 'F'


def fields(position):
    """{key: field} of a new player of that position."""
    out = {f['key']: f for f in core.player_fields(group_of(position))}
    out['position'] = {'key': 'position', 'label': 'Position', 'kind': 'choice',
                       'options': [{'value': p, 'label': p} for p in core.create_options()['positions']]}
    return out


class NewPlayerCtl(Part):
    CALLS = {'newplayer_options': 'options', 'newplayer_try': 'attempt', 'newplayer_make': 'make'}

    def options(self):
        out = core.create_options()
        with self.ctl.lock:
            low, high = self.ctl.parts['ages'].calendar().span()
        return {**out, 'birth': {**out['birth'], 'low': low, 'high': high}, 'estimate_cap': CAP}

    def _parse(self, values):
        """(spec for create_player, [{key, text}] of what is wrong)."""
        known = fields(str(values.get('position') or 'C'))
        cal = self.ctl.parts['ages'].calendar()
        low, high = cal.span()
        known['birth'] = {**known['birth'], 'low': low, 'high': high}
        spec, wrong = {}, []
        for k in (*NEEDED, *OPTIONAL):
            raw = values.get(k)
            if k in OPTIONAL and str('' if raw is None else raw).strip() == '':
                continue
            got, text = check.value(known[k], raw)
            if text:
                wrong.append({'key': k, 'text': text})
            else:
                spec[k] = got
        if 'birth' in spec and cal.years():     # typed as the real date, stored on the roster's calendar
            # the core would pick the potential from the age the roster stores
            spec.setdefault('potential', players.usual_potential(players.age(spec['birth'])))
            spec['birth'] = cal.stored(None, spec['birth'])
        team = values.get('team')
        if isinstance(team, bool) or not isinstance(team, int):
            return spec, [*wrong, {'key': 'team', 'text': 'Pick a club, or the free agents.'}]
        spec['team'] = team
        if team == 0:
            spec.pop('number', None)        # the club that signs him gives him one
            return spec, wrong
        got = self.ctl.session.roster.team(team)
        worn = {p['number']: p['name'] for p in got['players'] if p['rostered']}
        if got['team']['rostered'] >= ROW_LIMIT:
            wrong.append({'key': 'team', 'text': f"{got['team']['name']} is full: {ROW_LIMIT} players fit. Move or release "
                                                 'somebody first.'})
        if spec.get('number') in worn:
            wrong.append({'key': 'number', 'text': check.number_taken(
                spec['number'], [n for n in range(1, 100) if n not in worn], worn[spec['number']])})
        return spec, wrong

    def attempt(self, values):
        with self.ctl.lock:
            return {'problems': self._parse(values or {})[1] if self.ctl.session is not None else []}

    def make(self, values):
        """{id} of the new player, or {problems} with nothing changed."""
        c = self.ctl
        with c.lock:
            if c.session is None:
                return None
            spec, wrong = self._parse(values or {})
            if wrong:
                return {'problems': wrong}
            tried = roster_trial.run(c.session.roster, [lambda r: r.create_player(spec)])
            if tried['problem']:
                return {'problems': [{'key': '', 'text': tried['problem']}]}
            made = c.edit(lambda r: r.create_player(spec), team=spec['team'], tab='roster')
            if 'error' in made:
                return {'problems': [{'key': '', 'text': made['error']}]}
        c.parts['roster'].show(spec['team'], made['id'])
        return {'id': made['id'], 'problems': []}
