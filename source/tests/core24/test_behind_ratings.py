"""The summary ratings behind a card must not drift when attributes go back and forth."""
from nhl24_core import players


class World:
    def __init__(self, group):
        t = players.tags(group)
        self.g, self.r = group, {tag: 70 for tag in t.values()}
        self.behind = players.GOALIE_BEHIND if group == 'G' else players.SKATER_BEHIND
        self.r.update({tag: 71 for tag in self.behind})

    def group(self, w):
        return self.g

    def rating(self, w, tag):
        return self.r[tag]

    def set_rating(self, w, tag, v):
        assert type(v) is int
        self.r[tag] = v


def test_back_and_forth_does_not_walk_the_summary_ratings_down():
    for group in ('F', 'D', 'G'):
        world = World(group)
        keys = [k for k, tag in players.tags(group).items() if tag not in world.behind][:3]
        for _ in range(20):
            players.set_attributes(world, 1, dict(zip(keys, (72, 71, 71))))   # mean +4/3
            players.set_attributes(world, 1, dict.fromkeys(keys, 70))
        assert {world.r[t] for t in world.behind} == {71}, group
