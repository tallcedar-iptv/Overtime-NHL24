"""Trying an edit on a copy of the open roster: what it would do, and whether the game could take the result. The open roster,
its Undo and its Redo stay as they are.

nhl24_core has no public way to copy an open Roster, so copy_of reaches into it. When the core gets one,
only copy_of changes.
"""
import copy

import nhl24_core as core
from nhl24_core.world import World

LINE_LINES = 14     # line changes told for a club; the rest are counted


def copy_of(roster):
    trial = copy.copy(roster)
    trial._db = bytearray(roster._db)
    trial._world = World(trial._db)
    trial._steps, trial._undone, trial._at_save, trial._update = [], [], 0, None
    return trial


def _blocking(roster):
    return {(p['rule'], p['message']) for p in roster.problems(odd=False)['blocking']}


def _spots(roster, team):
    """({spot in words: player id}, {id: name}) of a club's lines; no spots when they cannot be read."""
    got = roster.lines(team)
    spots = {}
    for u in got['units']:
        for slot, who in zip(u['slots'], u['players']):
            spots[slot['label'] if u['tab'] == 'even' else f"{u['label']} {slot['label']}"] = who
    return spots, {p['id']: p['name'] for p in got['players']}


def lines_said(before, after, team):
    """What changes in a club's lines, in words."""
    (old, was), (new, now) = _spots(before, team), _spots(after, team)
    if not new:
        return []
    if not old:
        return ['The lines had a problem and are set again.']
    names = {**was, **now}
    said = [f"{where}: {names.get(old.get(where), 'nobody')} \u2192 {names.get(who, 'nobody')}"
            for where, who in new.items() if old.get(where) != who]
    if len(said) > LINE_LINES:
        said = [*said[:LINE_LINES], f'and {len(said) - LINE_LINES} more spots']
    return said


def run(roster, steps, clubs=()):
    """Do `steps` ([function(roster) -> Edit]) on a copy: {problem, changes, clubs: [{team, before, after, lines}]}. `problem`
    is '' when all of them work and leave nothing new that would stop Save."""
    already = _blocking(roster)     # first: it also reads what was wrong when the roster was opened, which the copy keeps
    trial = copy_of(roster)
    changes = []
    try:
        for step in steps:
            changes += step(trial)['changes']
    except core.CoreError as err:
        return {'problem': str(err), 'changes': [], 'clubs': []}
    worse = sorted(text for _rule, text in _blocking(trial) - already)
    seen = []
    for team in clubs:
        if team:
            seen.append({'team': team, 'before': roster.team(team)['team']['rostered'],
                         'after': trial.team(team)['team']['rostered'], 'lines': lines_said(roster, trial, team)})
    problem = f'The game could not take the roster after this. {worse[0]}' if worse else ''
    return {'problem': problem, 'changes': changes, 'clubs': seen}
