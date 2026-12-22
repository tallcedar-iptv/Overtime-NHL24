"""The open roster: ctl.session is a RosterSession, or None. It wraps nhl24_core's Roster (docs/CORE24.md), which holds the
data, the edits, Undo and the safe save, and adds what the window needs: the build the roster belongs to, the tab and team
of each edit (My edits' chips, the rail's dots) and which edits are not saved yet.

Not thread safe, as the Roster: every use is under ctl.lock. docs/CONTRACT.md "session".
"""
import nhl24_core as core

from . import builds, paths

GENERIC = 'Custom Roster'       # the name in every roster the game itself saved


def title(name, label):
    """What the player reads for a slot: its own name when it was given one, else the game's 'Custom Roster 2'."""
    return name if name and name.strip() != GENERIC else label


class RosterSession:
    def __init__(self, roster, build_id):
        self.roster = roster        # nhl24_core.Roster: read it directly, change it only through edit / undo / save
        self.build_id = build_id    # 'hilals' | 'hajdeo'
        self.places = {}            # edit id -> (tab id, team number or None)
        self._saved = self._ids()   # the edits that were in the roster when it was opened or last saved

    @classmethod
    def open(cls, build, slot):
        """Read a slot of a build. nhl24_core.SlotError when it cannot be."""
        roster = core.open_slot(build.save_dir, slot)
        if build.id == builds.VRAM and hasattr(roster, 'set_utah_display'):
            # Only the Tallcedar-native build shows the roster's Arizona team as Utah Mammoth here: the game's own
            # UI-string hook does the rename on 01.00/01.60, while the save keeps its packed team names.
            roster.set_utah_display(True)
        return cls(roster, build.id)

    @property
    def slot(self):
        return self.roster.slot

    @property
    def folder(self):
        return self.roster.folder

    @property
    def label(self):
        """The game's word for the slot: 'Custom Roster 2'."""
        return self.roster.info()['label']

    @property
    def name(self):
        return title(self.roster.name, self.label)

    # --- edits ---------------------------------------------------------------------------------------------------------
    def edit(self, work, tab='', team=None):
        """work(roster) calls one of the Roster's editing methods and returns its Edit, which comes back from here.
        EditError (nothing was changed) goes through."""
        made = work(self.roster)
        if made.get('changed') and made.get('edit_id') is not None:
            self.places[made['edit_id']] = (tab, team)
        return made

    def undo(self):
        """Take back the newest edit: {message, players}. EditError when there is none."""
        return self.roster.undo()

    def redo(self):
        return self.roster.redo()

    @property
    def can_undo(self):
        return self.roster.can_undo

    @property
    def can_redo(self):
        return self.roster.can_redo

    # --- what is not saved ---------------------------------------------------------------------------------------------
    def _ids(self):
        return {e['id']: e for e in self.roster.edits()}

    def pending(self):
        """[{id, tab, team, message, undone}] between the saved roster and this one, oldest first: saved edits that were
        taken back since (undone), then the edits made since."""
        if not self.roster.dirty:
            return []
        now = self._ids()
        rows = [(i, e, True) for i, e in self._saved.items() if i not in now]
        rows += [(i, e, False) for i, e in now.items() if i not in self._saved]
        out = []
        for i, e, undone in sorted(rows, key=lambda r: (not r[2], r[0])):
            tab, team = self.places.get(i, ('', None))
            out.append({'id': i, 'tab': tab, 'team': team, 'message': e['message'], 'undone': undone})
        return out

    @property
    def dirty(self):
        return self.roster.dirty

    def save(self, slot=None, name=None, overwrite=False):
        """nhl24_core's safe save (backup, write beside, read back, swap), into the app's backups folder. Returns its
        SaveResult; SaveError or GameRunningError otherwise, with the slot as it was."""
        result = self.roster.save(slot=slot, name=name, backups=paths.app_dir(paths.BACKUPS), overwrite=overwrite)
        self._saved = self._ids()
        return result
