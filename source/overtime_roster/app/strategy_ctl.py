"""The Strategy tab: the rail's team's strategies. docs/CONTRACT.md, docs/CORE24.md "Strategy", docs/STRATEGY24.md.

The fields, their words and how sure each is come from nhl24_core.strategy_layout(): nothing it does not name is shown. The
page works on a draft, kept per team until Apply (also while another team or tab shows); Apply is one edit. "Take back my
strategies" drops the draft and takes back what was applied and not saved (applied.py).

There is no "Game defaults": NHL 24's own roster could not be read (docs/STRATEGY24.md), so there is nothing true to put back.
"""
import nhl24_core as core
from nhl24_core import strategy

from .applied import Applied
from .registry import Part

TAB = 'strategy'
TITLES = {'Team': 'Team strategies'}             # Overtime's heading for the core's section
NOTE = 'The strategies this team takes into every game. Change any of them, then Apply.'
LEFT_OUT = ('Penalty kill and power play: not editable yet. '
            'Dotted names are likely right, not proven.')
UNNAMED = getattr(strategy, 'NO_WORDS', None)  # the core's note on a value the game keeps but its menu does not show
NO_TEAM = 'Pick a team in the list first.'


def group_of(fields):
    """Which of the page's three groups a section is in, by its fields' names: 'forwards', 'defence' or 'team'."""
    first = fields[0]['field']
    return 'forwards' if first.startswith(('offense', 'forward')) else 'defence' if first.startswith('defense') else 'team'


def layout():
    """[(title, [StrategyField])] as the core offers them, each with `hidden`; and {field: it}."""
    sections = [(TITLES.get(s['title'], s['title']), [{**f, 'hidden': bool(f['note']) and f['note'] == UNNAMED} for f in s['fields']])
                for s in core.strategy_layout() if s['fields']]
    return sections, {f['field']: f for _title, fields in sections for f in fields}


class StrategyCtl(Part):
    SLICES = {'strategy': 'view'}
    CALLS = {'strategy_set': 'set_value', 'strategy_apply': 'apply', 'strategy_undo': 'take_back',
             'strategy_hidden': 'show_hidden'}
    TAB = TAB

    def __init__(self, ctl):
        super().__init__(ctl)
        self.sections, self.fields = layout()
        self.applied = Applied(ctl)
        self.held = {}              # team -> {field: value}: not applied yet
        self._read = (None, {})     # (the roster's state, {team: the core's strategy(team)})

    # --- the rail ------------------------------------------------------------------------------------------------------
    def follow(self, team):
        self.ctl.changed('strategy')

    def roster_changed(self):
        self.held, self._read = {}, (None, {})
        self.applied.reset()

    def dirty(self, team):
        return self.touched(team)

    def drafts(self):
        with self.ctl.lock:
            codes = [self.ctl.rail.chip(t)['code'] for t in list(self.held) if self.touched(t)]
        return f"Strategies not applied yet: {', '.join(codes)}." if codes else ''

    # --- the open roster (under ctl.lock) --------------------------------------------------------------------------------
    def base(self, team):
        """The core's strategy(team), read once for each state of the open roster."""
        s = self.ctl.session
        state = id(s), tuple(e['id'] for e in s.roster.edits())
        if self._read[0] != state:
            self._read = (state, {})
        if team not in self._read[1]:
            self._read[1][team] = s.roster.strategy(team)
        return self._read[1][team]

    def changes(self, team):
        """{field: value}: what is not applied yet."""
        if self.ctl.session is None or team not in self.held:
            return {}
        now = self.base(team)['values']
        return {f: v for f, v in self.held[team].items() if now[f] != v}

    def touched(self, team):
        return bool(self.changes(team))

    def why(self, team):
        """Why the tab cannot show a team's strategies, or ''."""
        why = self.ctl.rail.why()
        if why:
            return why
        if team == 0:
            return 'Free agents have no strategies. Pick a team in the list.'
        return '' if self.base(team)['available'] else 'This team has no strategies in the roster. Pick another team in the list.'

    # --- the slice -----------------------------------------------------------------------------------------------------
    def view(self):
        c = self.ctl
        with c.lock:
            team = c.team
            chip = c.rail.chip(team)
            out = {'team': chip, 'why': self.why(team)}
            if out['why']:
                return out
            d, changes = self.base(team), self.changes(team)
            show = bool((c.prefs.get('strategy') or {}).get('hidden'))
            sections, problems = [], []
            for title, fields in self.sections:
                rows = []
                for f in fields:
                    key = f['field']
                    value = changes.get(key, d['values'][key])
                    bad = value is not None and not 0 <= value <= f['high']
                    if f['hidden'] and not (show or bad or key in changes):
                        continue
                    rows.append(self._row(f, value, (d.get('mixed') or {}).get(key), key in changes, bad))
                    if bad:
                        problems.append(f"{f['label']} ({title}) holds {value}, but the game's values go from 0 to {f['high']}.")
                sections.append({'title': title, 'group': group_of(fields), 'rows': rows})
            mine = bool(self.applied.net(team))
            return {**out, 'busy': bool(c.busy), 'title': f"{chip['name']}: strategies", 'note': NOTE, 'left_out': LEFT_OUT,
                    'sections': sections, 'problems': problems, 'show_hidden': show, 'hidden_count': sum(f['hidden'] for f in self.fields.values()), 'touched': bool(changes),
                    'can_apply': bool(changes), 'mine': mine, 'can_undo': mine or bool(changes)}

    @staticmethod
    def _row(f, value, mixed, changed, bad):
        row = {'field': f['field'], 'label': f['label'], 'kind': f['kind'], 'value': value, 'top': f['high'],
               'changed': changed, 'bad': bad, 'hidden': f['hidden'],
               'likely': f['note'] if f['confidence'] != 'proven' else '', 'mixed': ''}
        words = f.get('options') or ()
        if f['kind'] == 'choice':
            row['options'] = [{'value': i, 'label': w} for i, w in enumerate(words)]
        else:
            row['left'], row['right'] = f['words']
        if value is None:           # a value kept for several units that differ: what each of them holds
            row['mixed'] = ', '.join(words[v] if v < len(words) else str(v) for v in mixed)
            row['middle'] = round(sum(mixed) / len(mixed))
        return row

    # --- the draft -----------------------------------------------------------------------------------------------------
    def refuse(self, text, tone='caution'):
        self.ctl.say(text, tone)
        return {'error': text}

    def _changed(self):
        self.ctl.changed('strategy', 'rail')

    def _ready(self):
        c = self.ctl
        return NO_TEAM if c.session is None or c.team is None else self.why(c.team)

    def set_value(self, field, value, team=None):
        """Put a value in the draft of a team: the one the page showed, or the rail's."""
        c = self.ctl
        with c.lock:
            why = self._ready()
            if why:
                return self.refuse(why)
            team = c.team if team is None else team
            f = self.fields.get(field)
            if f is None or not self.base(team)['available']:
                return self.refuse('There is no such strategy.')
            if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= f['high']:
                return self.refuse(f"{f['label']}: pick a value from 0 to {f['high']}.")
            held = {**self.changes(team), field: value}
            if self.base(team)['values'][field] == value:
                del held[field]
            if held:
                self.held[team] = held
            else:
                self.held.pop(team, None)
        self._changed()
        return None

    def show_hidden(self, on):
        """Show the values the game keeps but its menu does not show (remembered)."""
        self.ctl.remember(strategy={**(self.ctl.prefs.get('strategy') or {}), 'hidden': bool(on)})
        self.ctl.changed('strategy')
        return None

    # --- the roster ----------------------------------------------------------------------------------------------------
    def _write(self, team, values):
        """One edit. None, or {'error': text} with nothing changed."""
        before = self.base(team)['values']
        made = self.ctl.edit(lambda r: r.set_strategy(team, values), team=team, tab=TAB)
        if 'error' in made:
            return {'error': made['error']}
        self.applied.note(made, before, self.base(team)['values'])
        return None

    def apply(self):
        c = self.ctl
        with c.lock:
            why = self._ready()
            if why:
                return self.refuse(why)
            team, changes = c.team, self.changes(c.team)
            if not changes:
                return self.refuse('Nothing to apply: change a strategy first.', 'info')
            reply = self._write(team, changes)
            if reply:
                return reply
            self.held.pop(team, None)
            name = c.rail.chip(team)['name']
        c.say(f'{name}: strategies applied. Save the roster to keep them.', 'good')
        self._changed()
        return None

    def take_back(self):
        """Drop the draft, and take back this team's applied strategies that are not saved yet."""
        c = self.ctl
        with c.lock:
            if c.session is None or c.team is None:
                return self.refuse(NO_TEAM)
            if c.busy:
                return self.refuse(f'Wait for this to finish first: {c.busy}')
            team, touched = c.team, self.touched(c.team)
            back = self.applied.take_back(team, lambda net: self._restore(team, net))
            if isinstance(back, dict):
                return back
            self.held.pop(team, None)
        if back == 'nothing':
            c.say('Your changes are dropped.' if touched else 'Nothing to take back on this team.')
        else:
            c.say("Your strategies are taken back. The team plays the roster's strategies again.")
        self._changed()
        return None

    def _restore(self, team, net):
        """Put the values of {field: (old, new)} back where the roster still holds the new one."""
        now = self.base(team)['values']
        old = {f: a for f, (a, b) in net.items() if now[f] == b}
        if None in old.values():        # units that differed: only Undo knows what each of them held
            return self.refuse('Other edits were made since, so your strategies cannot be taken back alone. Undo in My edits '
                               'takes the edits back one by one.')
        return self._write(team, old)
