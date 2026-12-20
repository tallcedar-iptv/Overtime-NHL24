"""My edits: the list behind the Save bar's "My edits (n)", one line for each edit the next Save writes. Roster's builder
owns this module."""
from .shell import TAB_LABELS

MOST = 300      # lines in the window; the count is always the whole number


def rows(ctl):
    """[{id, tab, code, label, undone, after: how many edits came after it}], oldest first. Under ctl.lock."""
    if ctl.session is None:
        return []
    out = []
    waiting = ctl.session.pending()
    for at, e in list(enumerate(waiting, 1))[-MOST:]:
        chip = ctl.rail.chip(e['team'])
        out.append({'id': e['id'], 'tab': TAB_LABELS.get(e['tab'], 'Roster'), 'code': chip['code'] if chip else '',
                    'undone': e['undone'], 'after': len(waiting) - at,
                    'label': f"Taken back: {e['message']}" if e['undone'] else e['message']})
    return out
