"""A stand-in for nhl24_core's open Roster with the interface of docs/CORE24.md, for tests of the app around it."""
import nhl24_core as core


class Fake:
    """Slots on a made-up disk: {slot: number}; a Roster edits its own copy of the number."""

    def __init__(self):
        self.disk = {'RosterCustom0': 1, 'RosterCustom1': 5}
        self.names = {}
        self.saves = []         # (slot, name, overwrite)
        self.fail = None        # an error the next save raises

    def list_slots(self, savedata):
        return [{'slot': s, 'label': f'Custom Roster {int(s[12:]) + 1}', 'name': self.names.get(s, 'Custom Roster'),
                 'folder': f'{savedata}\\{s}', 'modified': 1.0, 'modified_text': '', 'readable': True, 'problem': ''}
                for s in sorted(self.disk)]

    def next_free_slot(self, savedata):
        return next((f'RosterCustom{n}' for n in range(15) if f'RosterCustom{n}' not in self.disk), None)

    def open_slot(self, savedata, slot):
        return Roster(self, savedata, slot)

    def install(self, monkeypatch):
        for name in ('list_slots', 'next_free_slot', 'open_slot'):
            monkeypatch.setattr(core, name, getattr(self, name))
        from overtime_roster.app import teamlook
        monkeypatch.setattr(teamlook, 'read', lambda roster: teamlook.Look({1: ('ANA', '', ['#E2621B', '#B39658']),
                                                                             40: ('BEL', '', ['#111111', '#222222'])}))
        return self


COLOURS = {1: ['#E2621B', '#B39658'], 2: ['#111111', '#222222'], 40: ['#111111', '#222222']}


class Roster:
    TEAMS = {'nhl': [(2, 'WPG', 'Winnipeg Jets'), (1, 'ANA', 'Anaheim Ducks')], 'ahl': [(40, '', 'Belleville Senators')]}

    def __init__(self, fake, savedata, slot):
        self.fake, self.savedata, self.slot = fake, savedata, slot
        self.value = self.was = fake.disk[slot]
        self.done, self.undone, self.n = [], [], 0

    folder = property(lambda self: f'{self.savedata}\\{self.slot}')
    name = property(lambda self: self.fake.names.get(self.slot, 'Custom Roster'))
    dirty = property(lambda self: self.value != self.was)
    can_undo = property(lambda self: bool(self.done))
    can_redo = property(lambda self: bool(self.undone))

    def info(self):
        return {'label': f'Custom Roster {int(self.slot[12:]) + 1}'}

    def leagues(self):
        return [{'key': 'nhl', 'name': 'NHL', 'playable': True}, {'key': 'ahl', 'name': 'AHL', 'playable': True},
                {'key': 'chel', 'name': 'World of CHEL', 'playable': False}]

    def teams(self, league='nhl'):
        return [self._team(n, c, name, league, 23) for n, c, name in self.TEAMS[league]]

    @staticmethod
    def _team(number, code, name, league, players):
        """A Team of docs/CORE24.md."""
        plays = bool(number)
        return {'number': number, 'code': code, 'name': name, 'full_name': name, 'short': code or (name[:3].upper() if plays else 'FA'),
                'colours': COLOURS.get(number), 'league': league, 'players': players,
                'rostered': players if plays else 0, 'dressed_skaters': 18 if plays else 0, 'dressed_goalies': 2 if plays else 0,
                'lines_editable': plays, 'problems': []}

    def team(self, team):
        return {'team': self._team(0, '', 'Free agents', '', 7), 'players': []}

    def add(self, by):
        """An edit."""
        if by < 0:
            raise core.EditError('It cannot go down.')
        if not by:
            return {'changed': False, 'message': 'Nothing changed.', 'changes': [], 'players': [], 'edit_id': None}
        self.n += 1
        edit = {'id': self.n, 'kind': 'player', 'message': f'Up by {by}', 'changes': [f'{self.value} to {self.value + by}'],
                'players': [], 'when': '', 'by': by}
        self.value += by
        self.done.append(edit)
        self.undone = []
        return {**edit, 'changed': True, 'edit_id': self.n}

    def undo(self):
        edit = self.done.pop()
        self.value -= edit['by']
        self.undone.append(edit)
        return {'message': edit['message'], 'players': []}

    def redo(self):
        edit = self.undone.pop()
        self.value += edit['by']
        self.done.append(edit)
        return {'message': edit['message'], 'players': []}

    def edits(self):
        return list(reversed(self.done))

    def save(self, slot=None, name=None, backups=None, overwrite=False):
        if self.fake.fail and not overwrite:
            raise self.fake.fail
        self.slot = slot or self.slot
        if name:
            self.fake.names[self.slot] = name
        new = self.slot not in self.fake.disk
        self.fake.disk[self.slot] = self.was = self.value
        self.fake.saves.append((self.slot, name, overwrite))
        return {'slot': self.slot, 'label': self.info()['label'], 'folder': self.folder,
                'backup': None if new else 'a backup', 'size': 1, 'changed_tables': []}
