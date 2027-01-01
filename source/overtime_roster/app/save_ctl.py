"""The roster being worked on: the list of rosters (Settings card), opening one, and the Save bar under the team tabs.
Roster's builder owns this module, with session.py and myedits.py. docs/CONTRACT.md "rosters", "save".

Edits wait in the open roster (session.RosterSession) until Save writes it. Only the player's Save changes a save;
nhl24_core makes the backup, checks what it wrote and refuses while NHL 24 runs.
"""
import nhl24_core as core

from . import myedits
from .registry import Part
from .session import RosterSession, title
from .shell import age_days, friendly_date

MODES = ('update', 'new')


class SaveCtl(Part):
    SLICES = {'save': 'view', 'rosters': 'rosters'}
    CALLS = {'save': 'save', 'save_mode': 'set_mode', 'save_name': 'set_name', 'edits_open': 'edits_open',
             'edits_undo': 'undo', 'edits_undo_to': 'undo_to', 'edits_redo': 'redo', 'rosters_open': 'open', 'rosters_refresh': 'refresh'}

    def __init__(self, ctl):
        super().__init__(ctl)
        self.mode = 'update'
        self.name = ''          # typed for a new roster
        self.listing = False    # My edits is open

    # --- the rosters (Settings card) ------------------------------------------------------------------------------------
    def rosters(self):
        c = self.ctl
        with c.lock:
            build, s = c.builds.current, c.session
            rows = [{'id': x['slot'], 'name': title(x['name'], x['label']), 'place': x['label'],
                     'saved': friendly_date(x['modified']), 'modified': x['modified'],
                     'age_days': age_days(x['modified']), 'folder': x['folder'], 'problem': x['problem'],
                     'open': s is not None and s.slot == x['slot'] and s.build_id == build.id}
                    for x in (core.list_slots(build.save_dir) if build else [])]
            empty = ('No NHL 24 build was found, so there are no rosters to show.' if build is None else
                     f'{build.label} has no saved rosters yet. Save one in NHL 24 under Customize Rosters, then come back.')
            return {'rows': rows, 'empty': '' if rows else empty, 'busy': bool(c.busy)}

    def refresh(self):
        self.ctl.changed('rosters')

    def _slot(self, build, slot):
        return next((x for x in core.list_slots(build.save_dir) if x['slot'] == slot), None) if build else None

    def reopen(self):
        """Open the roster of the current build that was open last time, when it is still there."""
        build = self.ctl.builds.current
        slot = (self.ctl.prefs.get('rosters') or {}).get(build.id) if build else None
        if slot and self._slot(build, slot):
            self.load(build, slot)

    def open(self, slot):
        """Open a roster of the current build (a job); unsaved edits in the open one are asked about first."""
        c = self.ctl
        build = c.builds.current
        if self._slot(build, slot) is None:
            self.refresh()
            c.say('That roster is not there any more.', 'bad')
            return {'error': 'That roster is not there any more.'}
        return c.shell.ask_unsaved('open the other roster', go=lambda: self.load(build, slot))

    def load(self, build, slot):
        """Read a slot and make it the open roster, as a job. Unsaved edits in the open one are gone after it."""
        c = self.ctl
        found = self._slot(build, slot) or {'name': '', 'label': slot}
        name = title(found['name'], found['label'])

        def done(session):
            with c.lock:
                now = c.builds.current
                if now is None or now.id != build.id:
                    return                              # another build was picked meanwhile
                c.session = session
                self.mode = 'update'
            c.remember(rosters={**(c.prefs.get('rosters') or {}), build.id: slot})
            c.open_changed()
            c.say(f'{name} is open.', 'good')
            c.host.log(f'Opened {slot} of {build.name}.')
        c.job(f'Opening {name}...', lambda: RosterSession.open(build, slot), done, expected=(core.CoreError,))

    def close(self):
        """Close the open roster; its unsaved edits are gone."""
        with self.ctl.lock:
            if self.ctl.session is None:
                return
            self.ctl.session = None
        self.ctl.open_changed()

    # --- edits ---------------------------------------------------------------------------------------------------------
    def undo(self):
        """Take back the newest edit that is not saved yet."""
        return self._step('undo', self._can_undo, 'Taken back')

    def undo_to(self, ident):
        """Take back one edit that is not saved yet, and every edit made after it."""
        c, n = self.ctl, 0
        with c.lock:
            waiting = [e['id'] for e in c.session.pending() if not e['undone']] if c.session is not None else []
            if c.busy or ident not in waiting:
                return {'error': 'That edit cannot be taken back any more.'}
            try:
                while ident in [e['id'] for e in c.session.roster.edits()]:
                    did = c.session.undo()
                    n += 1
            except core.CoreError as err:
                c.say(str(err), 'bad')
                return {'error': str(err)}
        c.say(f"Taken back: {did['message']}" if n == 1 else f'{n} edits taken back.', 'good')
        c.edited()
        return {'ok': True}

    def redo(self):
        return self._step('redo', lambda: self.ctl.session is not None and self.ctl.session.can_redo, 'Done again')

    def _step(self, which, allowed, word):
        c = self.ctl
        with c.lock:
            if c.busy or not allowed():
                return {'error': f'There is nothing to {which}.'}
            try:
                did = getattr(c.session, which)()
            except core.CoreError as err:
                c.say(str(err), 'bad')
                return {'error': str(err)}
        c.say(f"{word}: {did['message']}", 'good')
        c.edited()
        return {'ok': True}

    def _can_undo(self):
        s = self.ctl.session
        return s is not None and s.can_undo and any(not e['undone'] for e in s.pending())

    def unsaved(self):
        """How many edits the next Save writes."""
        with self.ctl.lock:
            return len(self.ctl.session.pending()) if self.ctl.session is not None else 0

    # --- the Save bar ------------------------------------------------------------------------------------------------
    def view(self):
        c = self.ctl
        with c.lock:
            s, n, new = c.session, self.unsaved(), self.mode == 'new'
            return {'roster': {'id': s.slot, 'name': s.name} if s else None, 'edits_count': n,
                    'edits': myedits.rows(c) if self.listing else [],
                    'edits_open': self.listing and s is not None, 'can_undo': self._can_undo(),
                    'can_redo': s is not None and s.can_redo, 'mode': self.mode,
                    'modes': [{'value': 'update', 'label': 'Update this roster', 'title': 'Write over the open roster'},
                              {'value': 'new', 'label': 'Save as a new roster',
                               'title': 'The open roster stays as it was; a new one is made'}],
                    'name': self.name,
                    'button': {'text': 'Save as new' if new else 'Save', 'enabled': bool(s) and not c.busy and (new or n > 0)},
                    'busy': bool(c.busy)}

    def set_mode(self, mode):
        if mode in MODES:
            self.mode = mode
        self.ctl.changed('save')

    def set_name(self, text):
        self.name = str(text or '')[:40]
        self.ctl.changed('save')

    def edits_open(self, on):
        self.listing = bool(on)
        self.ctl.changed('save')

    def save(self, draft=None, then=None):
        """Save (the Save bar, Ctrl+S): the Roster card's typed values (`draft`) are applied first
        (RosterCtl.apply_draft), changes typed on other tabs and not applied yet are asked about, then the roster is
        written. then() runs after a good save."""
        c = self.ctl
        if c.session is None:
            return self._refuse('Pick a roster in Settings first.')
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        if draft is not None and hasattr(c.parts['roster'], 'apply_draft'):
            reply = c.parts['roster'].apply_draft(draft)
            if reply and reply.get('error'):
                return reply
        with c.lock:
            waiting = [text for text in (part.drafts() for part in c.parts.values()) if text]
            new, name = self.mode == 'new', ' '.join(self.name.split())
            nothing = not new and not self.unsaved()
        if new and not name:
            return self._refuse('Type a name for the new roster first.')
        if nothing:
            return self._refuse('Apply your changes first, then save.' if waiting else 'Nothing to save yet.')

        def go():
            return self.write(name if new else None, then)
        if waiting:
            c.shell.ask('Apply your changes first?', [*waiting, 'Save writes only what was applied.'],
                        [('Save without them', 'save', 'primary'), ('Go back', 'back', 'plain')], {'save': go})
            return None
        return go()

    def _refuse(self, text):
        self.ctl.say(text, 'caution')
        return {'error': text}

    def write(self, name=None, then=None, overwrite=False):
        """Write the open roster as a job: over its own slot, or (name) as a new roster in the first free slot."""
        c = self.ctl
        session = c.session
        build = c.builds.get(session.build_id) if session else None
        if build is None:
            return self._refuse('The build this roster belongs to is not there any more.')
        slot = core.next_free_slot(build.save_dir) if name else None
        if name and slot is None:
            return self._refuse('Every roster slot is taken. Delete a roster in NHL 24, or update this one.')
        trouble = []

        def work():
            try:
                with c.lock:        # no edit slips in while it is written and checked
                    return session.save(slot=slot, name=name, overwrite=overwrite)
            except core.SaveError as err:
                trouble.append(err)
                return None

        def done(result):
            if trouble:
                self._not_saved(trouble[0], session, build, then)
                return
            if name:
                self.mode, self.name = 'update', ''
                c.remember(rosters={**(c.prefs.get('rosters') or {}), build.id: result['slot']})
            c.host.log(f"Saved {result['slot']} of {build.name}."
                       + (f" The one before it is in the backups folder: {result['backup']}." if result['backup'] else ''))
            c.say(f"Saved {name} as {result['label']}." if name else f'Saved {session.name}.', 'good')
            c.edited('rosters')
            c.parts['rosterupdate'].roster_saved()      # before then(), which may close the window
            c.parts['patchall'].roster_saved()
            if then:
                then()
        c.job('Saving...', work, done)
        return None

    def _not_saved(self, err, session, build, then):
        """Nothing was written: say why, and for what the player can decide, ask."""
        c = self.ctl
        c.host.log(f'Not saved: {err}')
        if err.code == 'changed':       # the game saved this roster after it was opened here
            c.say('')
            c.shell.ask('NHL 24 changed this roster', [
                f'{session.name} was saved in NHL 24 after you opened it here.',
                "Open the game's version reads it again; your edits here that are not saved are lost.",
                "Save over it keeps yours. The game's version stays in the backups folder."],
                [("Open the game's version", 'game', 'primary'), ('Save over it', 'save', 'danger'),
                 ('Go back', 'back', 'plain')],
                {'game': lambda: self.load(build, session.slot),
                 'save': lambda: self.write(None, then, overwrite=True)}, tone='caution')
            return
        c.say(str(err), 'bad')
        lines = [str(err), *(p['message'] for p in (getattr(err, 'problems', None) or [])[:8])]
        c.shell.ask('The roster was not saved', lines, [('OK', 'ok', 'plain')], tone='bad')
