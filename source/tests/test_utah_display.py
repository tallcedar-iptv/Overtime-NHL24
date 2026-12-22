"""Utah Mammoth display names in the launcher, Tallcedar-native rosters only (docs/CORE24.md 'Roster')."""
import pytest

import nhl24_core as core
from nhl24_core.world import World
from overtime_roster.app import builds as B, session


def bare_world(utah=False):
    w = World.__new__(World)
    w.utah_display = utah
    w.team_names = {1: 'Anaheim', 23: 'Arizona', 22: 'Philadelphia'}
    w._looks = {1: ('Anaheim Ducks', 'ANA', ['#F47A38', '#B9975B']),
                22: ('Philadelphia Flyers', 'PHI', ['#E2621B', '#231F20']),
                23: ('Arizona Coyotes', 'UTA', ['#97002E', '#EEE1C5'])}
    return w


def test_world_shows_utah_only_when_display_is_on():
    w = bare_world(False)
    assert w.team_name(23) == 'Arizona'
    assert w.look(23) == ('Arizona Coyotes', 'UTA', ['#97002E', '#EEE1C5'])
    w.utah_display = True
    assert w.team_name(23) == 'Utah'
    assert w.look(23) == ('Utah Mammoth', 'UTA', ['#4D88C0', '#18181A'])
    assert w.team_name(1) == 'Anaheim' and w.look(22) == ('Philadelphia Flyers', 'PHI', ['#E2621B', '#231F20'])
    assert w.team_name(0) == 'Free agents'


def test_roster_set_utah_display_is_display_only():
    r = core.Roster.__new__(core.Roster)
    r._world = bare_world(False)
    assert r._world.team_name(23) == 'Arizona'
    r.set_utah_display(True)
    assert r._world.team_name(23) == 'Utah' and r._world.look(23)[0] == 'Utah Mammoth'
    r.set_utah_display(False)
    assert r._world.team_name(23) == 'Arizona'


class _Build:
    def __init__(self, ident):
        self.id = ident
        self.save_dir = 'savedata'


class _Spy:
    def __init__(self):
        self.utah = None

    def set_utah_display(self, on=True):
        self.utah = on

    def edits(self):
        return []


def test_session_enables_utah_display_only_for_tallcedar_native(monkeypatch):
    seen = []

    def open_slot(savedata, slot):
        spy = _Spy()
        seen.append(spy)
        return spy

    monkeypatch.setattr(core, 'open_slot', open_slot)
    s = session.RosterSession.open(_Build(B.VRAM), 'RosterCustom0')
    assert s.build_id == B.VRAM and seen[0].utah is True
    seen.clear()
    s = session.RosterSession.open(_Build('hilals'), 'RosterCustom0')
    assert s.build_id == 'hilals' and seen[0].utah is None
    s = session.RosterSession.open(_Build('hajdeo'), 'RosterCustom0')
    assert seen[1].utah is None
