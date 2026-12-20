"""How a team is shown: its full name, short code and colours, from nhl24_core's Team (docs/CORE24.md). Reading one takes the core
a few milliseconds and no edit changes it, so each is kept as long as the roster is open."""
import weakref

import nhl24_core as core

GREY = ('#45484C', '#838E96')       # free agents, a team without colours
_kept = weakref.WeakKeyDictionary()     # open Roster -> its Look


class Look:
    def __init__(self, teams=None, roster=None):
        self.teams = dict(teams or {})      # {team number: (code, name, [primary, secondary])}
        self._roster = weakref.ref(roster) if roster is not None else lambda: None

    def learn(self, teams):
        """Take these from Teams that were read already."""
        for t in teams:
            if 'full_name' in t:
                self.teams[t['number']] = (t['short'], t['full_name'], t['colours'])

    def knows(self, number):
        return number in self.teams

    def _of(self, number):
        roster = self._roster()
        if number not in self.teams and number and roster is not None:
            try:
                self.learn([roster.team(number)['team']])
            except core.CoreError:
                self.teams[number] = ('', '', None)
        return self.teams.get(number) or ('', '', None)

    def code(self, number):
        return 'FA' if number == 0 else self._of(number)[0] or str(number)

    def name(self, number):
        """'Boston Bruins', or '' when the roster has none."""
        return self._of(number)[1]

    def colours(self, number):
        return self._of(number)[2] or list(GREY)


def read(roster):
    """The Look of an open nhl24_core Roster's teams."""
    if roster not in _kept:
        _kept[roster] = Look(roster=roster)
    return _kept[roster]
