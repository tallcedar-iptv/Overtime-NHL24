"""The Patch tab's one Update button: today's roster update first, then the prospects update.

The order is not a choice. Prospects are matched against the roster as it will be, so the roster movement, new players
and releases are made first on a copy; the prospects plan is then made on that copy. Applying runs the roster edit
first and the prospects edit second, which is the same as pressing Apply on each part by hand, in that order.
"""
from . import roster_trial


def twin(roster):
    """A copy of the open roster that edits and saves like it: the same Undo steps, hand state and preview data
    (nhl24_core's private fields, as roster_trial already reaches for the copy). The open roster is not touched."""
    trial = roster_trial.copy_of(roster)
    trial._steps = list(getattr(roster, '_steps', []))
    trial._undone = list(getattr(roster, '_undone', []))
    for name in ('_update', '_update_today', '_bases', '_kept_hand'):
        if hasattr(roster, name):
            setattr(trial, name, getattr(roster, name))
    world = getattr(roster, '_world', None)
    if world is not None and getattr(trial, '_world', None) is not None:
        trial._world.utah_display = bool(getattr(world, 'utah_display', False))
    return trial


def twin_after_roster(roster, skip=(), take=()):
    """A copy of the open roster with the roster update applied, and the Edit it made."""
    trial = twin(roster)
    made = trial.apply_update(skip=skip, take=take)
    return trial, made


def prospect_count(plan):
    """How many prospects a preview plan adds or updates."""
    return sum(1 for c in (plan or {}).get('changes') or () if c.get('action') in ('add', 'update'))


def rows(roster_plan, prospect_plan):
    """One list for the page: the roster rows, then the prospects' add/update rows."""
    out = []
    for c in (roster_plan or {}).get('changes') or ():
        out.append({'part': 'roster', 'key': c.get('key'), 'kind': c.get('kind', ''), 'id': c.get('id'),
                    'name': c.get('name', ''), 'position': c.get('position', ''), 'team': c.get('team', ''),
                    'text': c.get('text', ''), 'reason': c.get('reason', '')})
    for c in (prospect_plan or {}).get('changes') or ():
        if c.get('action') in ('add', 'update'):
            out.append({'part': 'prospects', 'key': c.get('key'), 'kind': c.get('action'), 'id': c.get('id'),
                        'name': c.get('name', ''), 'position': c.get('position', ''), 'team': c.get('team', ''),
                        'text': c.get('text', ''), 'reason': c.get('reason', '')})
    return out
