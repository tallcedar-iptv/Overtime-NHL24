"""What Lines and Strategy share: the edits a tab applied that are not saved yet, with the values each one changed, and
taking them back ("Take back my lines", "Take back my strategies").

When this tab's edits of the team are the newest ones, they are undone, as My edits would do it. When other edits were made
after them, Undo would take those back too: the values they changed are then put back as one new edit.
"""


class Applied:
    def __init__(self, ctl):
        self.ctl = ctl
        self.values = {}        # edit id -> {key: (old, new)}, the key as the tab knows a value

    def reset(self):
        self.values = {}

    def note(self, made, before, after):
        """Remember what an Edit of this tab changed: {key: value} of the team before and after it."""
        if made.get('edit_id') is not None:
            self.values[made['edit_id']] = {k: (before.get(k), after.get(k)) for k in {**before, **after}
                                            if before.get(k) != after.get(k)}

    def _live(self):
        return [e for e in self.ctl.session.pending() if not e['undone']] if self.ctl.session else []

    def _mine(self, team):
        return [e['id'] for e in self._live() if e['id'] in self.values and e['team'] == team]

    def net(self, team):
        """{key: (old, new)}: what this tab's unsaved edits came to for a team; {} when they cancel out. Under ctl.lock."""
        out = {}
        for i in self._mine(team):
            for k, (old, new) in self.values[i].items():
                out[k] = (out[k][0] if k in out else old, new)
        return {k: v for k, v in out.items() if v[0] != v[1]}

    def take_back(self, team, restore):
        """Take this tab's unsaved edits of a team back; `restore(net)` does it as a new edit and returns None or
        {'error': text}. Returns None, 'nothing' or {'error': text}. Under ctl.lock."""
        net = self.net(team)
        if not net:
            return 'nothing'
        mine = self._mine(team)
        if [e['id'] for e in self._live()][-len(mine):] != mine:
            return restore(net)
        for _ in mine:
            reply = self.ctl.parts['save'].undo()
            if reply.get('error'):
                return reply
        return None
