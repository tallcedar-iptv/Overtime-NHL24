"""The Drafts window: what an AI helper suggested, for the player to look through. This is the one place where a suggestion can
go further, and only by the player's press: "Use these" puts the ticked parts on the page they belong to as changes that are not
applied. Nothing here writes the game. docs/DRAFTS.md.

Each kind of draft is a small module with KIND, LABEL, names, about, open_page, state, look, use, show and remove (draft_tuning.py,
draft_design.py)."""
import os
import re
import threading

from . import draft_design, draft_tuning, paths
from .registry import Part
from .shell import friendly_date
from .suite_common import SuiteError

KINDS = {m.KIND: m for m in (draft_tuning, draft_design)}
NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9 _-]{0,79}')
MOST = 200
MSG_GONE = 'That draft is not there any more.'
MSG_LINK = 'The drafts folder is a link to another place, so Overtime does not use it.'


class DraftsCtl(Part):
    SLICES = {'drafts': 'view'}
    CALLS = {'drafts_look': 'look', 'drafts_open': 'open', 'drafts_close': 'close', 'drafts_pick': 'pick', 'drafts_rows': 'rows', 'drafts_use': 'use',
             'drafts_delete': 'delete'}

    def __init__(self, ctl):
        super().__init__(ctl)
        self.lock = threading.Lock()
        self.shown, self.picked, self.error, self.list, self.gen = False, '', '', [], 0

    def started(self):
        self.list = self._list()

    # --- what is there -----------------------------------------------------------------------------------------------
    def _linked(self):
        folder = paths.app_path('drafts')
        return os.path.isdir(folder) and (os.path.islink(folder) or os.path.isjunction(folder))

    def _list(self):
        if self._linked():
            return []
        found = [(kind, name) for kind, m in KINDS.items() for name in m.names() if NAME.fullmatch(name)][:MOST]
        out = [{'id': f'{kind}:{name}', 'kind': KINDS[kind].LABEL, **KINDS[kind].about(name)} for kind, name in found]
        out.sort(key=lambda d: d['made'], reverse=True)
        return [{**d, 'made': friendly_date(d['made'])} for d in out]             # the file has UTC, the player a clock

    def _one(self, ident):
        """(module, name) of a draft that is there."""
        if self._linked():
            raise ValueError(MSG_LINK)
        kind, _, name = str(ident).partition(':')
        m = KINDS.get(kind)
        if m is None or not NAME.fullmatch(name) or name not in m.names():
            raise ValueError(MSG_GONE)
        return m, name

    def view(self):
        with self.lock:
            return {'open': self.shown, 'count': len(self.list), 'list': self.list if self.shown else [], 'picked': self.picked,
                    'error': self.error, 'gen': self.gen}

    def _set(self, **kv):
        with self.lock:
            for k, v in kv.items():
                setattr(self, k, v)
            self.gen += 1
        self.ctl.changed('drafts')

    # --- calls -------------------------------------------------------------------------------------------------------
    def look(self):
        """The window came to the front, or the menu opens: has a helper saved something? Files only."""
        now = self._list()
        if now != self.list or self._painted_on():
            self._set(list=now)              # the page asks for the picked draft again

    def _painted_on(self):
        """True when the files of the draft on the page changed since they were read."""
        try:
            m, name = self._one(self.picked)
            return m.state(self.ctl, name)[1]
        except (ValueError, SuiteError):
            return False

    def open(self):
        now = self._list()
        self._set(shown=True, error='', list=now, picked='')
        if len(now) == 1:
            self.pick(now[0]['id'])

    def close(self):
        self._set(shown=False, picked='', error='')

    def pick(self, ident=''):
        """Open one draft ('' goes back to the list) and have what it needs read."""
        if not ident:
            return self._set(picked='', error='')
        try:
            m, name = self._one(ident)
        except ValueError as err:
            return self._set(picked='', error=str(err), list=self._list())
        self._set(picked=str(ident), error='')
        return m.open_page(self.ctl, name)

    def rows(self, ident):
        """The picked draft beside the player's game: {state: 'ready' | 'waiting' | 'refused', text, rows, ...}."""
        try:
            m, name = self._one(ident)
            ready, waiting, text = m.state(self.ctl, name)
            if not ready:
                if waiting:
                    m.open_page(self.ctl, name)       # another job was first: ask again
                return {'state': 'waiting' if waiting else 'refused', 'text': text}
            seen = m.look(self.ctl, name)
        except ValueError as err:
            return {'state': 'refused', 'text': str(err)}
        for row in seen['rows']:
            row.pop('value', None)
        return {'state': 'ready', **seen}

    def use(self, ident, keys, rev):
        try:
            m, name = self._one(ident)
            n = m.use(self.ctl, name, keys, rev)
        except ValueError as err:
            self._set(error=str(err))
            return {'error': str(err)}
        self.close()
        m.show(self.ctl)
        self.ctl.say(f'{n} {"change is" if n == 1 else "changes are"} on the page now. Nothing is in the game before you press Apply.', 'good')
        return None

    def delete(self, ident):
        try:
            m, name = self._one(ident)
        except ValueError as err:
            return self._set(error=str(err), list=self._list())

        def go():
            try:
                self._one(ident)
                m.remove(name)
                error = ''
            except ValueError as err:
                error = str(err)
            except OSError:
                error = 'The draft could not be deleted. Another program may have it open.'
            self._set(picked='' if not error else self.picked, error=error, list=self._list())
        title = next((d['title'] for d in self.list if d['id'] == ident), name)
        self.ctl.shell.ask('Delete this draft?', [f'"{title}" is deleted from this PC. What you already used from it stays.'],
                           [('Delete', 'delete', 'danger'), ('Cancel', 'cancel', 'plain')], {'delete': go}, tone='caution')
        return None
