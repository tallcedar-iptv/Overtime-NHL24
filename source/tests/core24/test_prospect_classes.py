"""Five draft classes (real 2027 to 2031 on the game's 2024 to 2028) and a big import, with made-up players."""
import collections
import copy
import datetime
import itertools
import os
import shutil

import pytest

from nhl24_core import players, prospect_data, prospect_update as pu, timeshift as ts

FIRST = ('Aldo', 'Brann', 'Corvin', 'Dacre', 'Edvar', 'Fenwick', 'Garrik', 'Holt', 'Ivo', 'Jarle', 'Kester', 'Lorcan',
         'Merrick', 'Norvin', 'Osric', 'Piet', 'Quill', 'Roald', 'Stellan', 'Torben')
LAST = [a + b for a, b in itertools.product(
    ('Vask', 'Drem', 'Kolv', 'Sarn', 'Treb', 'Mund', 'Pellin', 'Grav', 'Holm', 'Zar'),
    ('erby', 'quist', 'ovec', 'dahl', 'inen', 'mont', 'eau', 'sson'))]


def made_up(count, classes=(2027, 2028, 2029, 2030, 2031)):
    """A dataset of `count` invented prospects: the seed's records with other names, ids, births and classes."""
    seed = prospect_data.load_dataset()
    rated = {e['prospect']['prospect_id'] for e in pu.load_plan(seed)['entries']}
    pool = [p for p in seed['prospects'] if p['prospect_id'] in rated
            and p['status']['roster_status'] == 'undrafted_amateur' and p['draft_class_year'] == 2027]
    out = []
    for i in range(count):
        p = copy.deepcopy(pool[i % len(pool)])
        year = classes[i % len(classes)]
        born = datetime.date(year - 18, 1, 1) + datetime.timedelta(days=i % 250)
        first, last = FIRST[i % len(FIRST)], LAST[(i // len(FIRST)) % len(LAST)]
        p.update(prospect_id=f'made-up-{i}-{born.year}', draft_class_year=year)
        p['identity'].update(name=f'{first} {last}', first_name=first, last_name=last, birth_date=born.isoformat())
        p['rankings'], p['tournaments'] = [], []
        out.append(p)
    return {**seed, 'prospects': out}


def test_five_classes_land_on_game_2024_to_2028():
    loaded = pu.load_plan(made_up(10))
    assert len(loaded['entries']) == 10, loaded['skipped'][:3]
    meta = {'target_year': 2027}
    games = {pu._game_draft_year(pu._draft_class_year(e['prospect'], meta), meta) for e in loaded['entries']}
    assert games == {2024, 2025, 2026, 2027, 2028}


def test_a_class_outside_the_five_is_skipped_by_name():
    loaded = pu.load_plan(made_up(2, classes=(2027, 2032)))
    assert len(loaded['entries']) == 1
    assert 'draft class 2032 is outside 2027 to 2031' in loaded['skipped'][0]['reason']


class Crowded:
    """Stand-in for the placement: every team full except those named."""
    team_names = {}
    names = {99: 'Barrie Colts', 100: 'Erie Otters', 159: 'Top Prospects Red', 343: 'Canada - Mens Juniors',
             349: 'Sweden - Mens Juniors'}

    def __init__(self, sizes):
        self.teams = {n: [None] * sizes.get(n, 40) for n in self.names}

    def look(self, number):
        return self.names[number], self.names[number], None

    def team_name(self, number):
        return self.names[number]


def _junior(team='Barrie Colts', nation='CAN'):
    return {'identity': {'nationality': nation},
            'status': {'current_team': team, 'current_team_level': 'junior', 'current_league_id': 'ohl'}}


@pytest.mark.parametrize('sizes, expected', [
    ({99: 10, 100: 5}, 99),                        # his own club
    ({100: 30, 343: 5}, 100),                      # it is full: another of his league
    ({343: 39, 159: 1}, 343),                      # the league is full: his country's national team
    ({159: 39, 349: 1}, 159),                      # then Top Prospects, never another country's team
    ({349: 1}, 0),                                 # nothing that fits: no team, and the caller lists him
])
def test_placement_when_clubs_are_full(sizes, expected):
    places = pu._Places(Crowded(sizes))
    assert pu._team_for(places, _junior())[0] == expected


def test_700_prospects_on_a_real_slot(real_slot, savedata):
    from nhl24_core import open_slot
    dst = savedata / os.path.basename(real_slot)
    shutil.copytree(real_slot, dst)
    r = open_slot(str(savedata), dst.name)
    original = bytes(r._db)
    data = made_up(700)
    before = len(r._world.named())
    plan = pu.preview(r._world, dataset=data)
    assert bytes(r._db) == original
    assert plan['counts'] == {'add': 700, 'update': 0, 'same': 0, 'skip': 0}, plan['skipped'][:5]
    assert [c['count'] for c in plan['per_class']] == [140] * 5 and not plan['unplaced']
    seen = {}

    def work(world):
        seen.update(pu.apply(world, plan))
        return 'Prospects.', [], seen['ids']
    r._edit('prospects', work)
    w = r._world
    assert not seen['failed'] and not seen['unplaced'] and len(seen['added']) == 700
    assert len(w.named()) == before + 700
    assert max(len(rows) for rows in w.teams.values()) <= 40
    assert collections.Counter(1900 + w.bio(i, 'YKzW') for i in seen['added']) == {y: 140 for y in range(2024, 2029)}
    assert all(w.club(i) and w.club_row(i) is not None for i in seen['added'])
    again = pu.preview(w, dataset=data)
    assert again['counts'] == {'add': 0, 'update': 0, 'same': 700, 'skip': 0}, [
        c['text'] for c in again['changes'] if c['action'] != 'same'][:5]
    # on the shifted calendar the same 700 are recognised, not added twice, and arrive at their draft age
    ts.apply_to_roster(r, 3, dataset=data)
    w = r._world
    ages = collections.defaultdict(list)
    for i in seen['added']:
        born = datetime.date.fromisoformat(players.birth(w, i))
        ages[1900 + w.bio(i, 'YKzW')].append(1900 + w.bio(i, 'YKzW') - born.year)
    assert all(set(v) == {18 + 0} for v in ages.values()), ages
    assert ts.prospects_preview(w, data, refs=ts.references(data))['counts']['add'] == 0
    r.undo()
    r.undo()
    assert bytes(r._db) == original
    path = str(dst / 'DATA')
    assert os.path.isfile(path)
