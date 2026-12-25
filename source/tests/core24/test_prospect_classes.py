"""Five draft classes (real 2027 to 2031 on the game's 2024 to 2028) and a big import, with made-up players."""
import collections
import copy
import datetime
import itertools
import os
import shutil

import pytest

from nhl24_core.errors import EditError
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
            and p['status']['roster_status'] == 'undrafted_amateur' and p['draft_class_year'] == 2027
            and any((s.get('gp') or 0) >= 10 for s in p['seasons'])]       # rated without a ranking too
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


def test_every_bundled_prospect_gets_codes_the_save_can_hold():
    entries = pu.load_plan(prospect_data.load_dataset())['entries']
    assert len(entries) > 600
    for e in entries:
        pu._check_codes(e['result'])
    goalies = [e['result']['potential_tier']['code'] for e in entries if e['result']['group'] == 'G']
    assert goalies and max(goalies) <= max(players.roles('G')) == 5


def test_a_code_the_save_cannot_hold_writes_nothing():
    result = {'group': 'G', 'potential_tier': {'code': 6}, 'potential_letter': {'raw_field_value': 5}}
    with pytest.raises(EditError):
        pu._create(None, {}, result, {}, 99)            # refused before the roster is touched


def test_the_bundled_classes_are_deep_and_from_sources_that_allow_it():
    data = prospect_data.load_dataset()
    count = collections.Counter(max(2027, p['draft_class_year']) for p in data['prospects'])
    assert count[2027] >= 240 and count[2028] >= 240 and count[2029] >= 140 and count[2030] >= 25
    text = prospect_data.SEED_PATH.read_text(encoding='utf-8').lower()
    assert not [s for s in ('tankathon', 'tsn.ca', 'nhle.com', 'dailyfaceoff', 'hockeycanada') if s in text]


def test_five_classes_land_on_game_2024_to_2028():
    loaded = pu.load_plan(made_up(10))
    assert len(loaded['entries']) == 10, loaded['skipped'][:3]
    meta = {'target_year': 2027}
    games = {pu._game_draft_year(pu._draft_class_year(e['prospect'], meta), meta) for e in loaded['entries']}
    assert games == {2024, 2025, 2026, 2027, 2028}


def test_a_class_outside_the_five_is_skipped_by_name():
    loaded = pu.load_plan(made_up(2, classes=(2027, 2032)))
    assert len(loaded['entries']) == 1
    assert 'draft class 2032 is after 2031' in loaded['skipped'][0]['reason']


class Crowded:
    """Stand-in for the placement: every club full except those named."""
    team_names = {}
    names = {99: 'Barrie Colts', 100: 'Erie Otters', 177: 'MODO Hockey', 343: 'Canada - Mens Juniors'}

    def __init__(self, sizes):
        self.teams = {n: [None] * sizes.get(n, 40) for n in self.names}

    def look(self, number):
        return self.names[number], self.names[number], None

    def team_name(self, number):
        return self.names[number]


def _junior(born='2008-05-05', team='Barrie Colts'):
    return {'identity': {'nationality': 'CAN', 'birth_date': born},
            'status': {'current_team': team, 'current_team_level': 'junior', 'current_league_id': 'ohl'}}


@pytest.mark.parametrize('sizes, born, expected', [
    ({99: 10, 100: 5}, '2008-05-05', 99),                    # his own club
    ({99: 32, 100: 20}, '2008-05-05', 100),                  # it has 32: the emptiest CHL club
    ({99: 35, 100: 36, 177: 10}, '2008-05-05', 177),         # the CHL has 32 everywhere: Europe
    ({99: 35, 100: 36, 177: 10}, '2003-05-05', 99),          # born before 2004: never Europe, his club up to 40
    ({343: 1}, '2008-05-05', 0),                             # never a national team, never a free agent
])
def test_placement_when_clubs_are_full(sizes, born, expected):
    places = pu._Places(Crowded(sizes))
    assert pu._team_for(places, _junior(born))[0] == expected


def test_births_move_by_the_draft_mapping():
    entry = pu.load_plan(made_up(1))['entries'][0]
    real = entry['prospect']['identity']['birth_date']
    moved = pu._shifted_entry(entry, -3)['prospect']['identity']['birth_date']
    assert int(moved[:4]) == int(real[:4]) - 3


def test_older_unsigned_and_undrafted_players_are_in_the_2024_draft():
    data = made_up(2, classes=(2025, 2026))
    loaded = pu.load_plan(data)
    assert len(loaded['entries']) == 2, loaded['skipped']
    meta = {'target_year': 2027}
    assert [pu._game_draft_year(pu._draft_class_year(e['prospect'], meta), meta)
            for e in loaded['entries']] == [2024, 2024]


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
    assert max(len(w.teams[w.club(i)]) for i in seen['added']) <= 32      # room for all 700 without filling to 40
    assert collections.Counter(1900 + w.bio(i, 'YKzW') for i in seen['added']) == {y: 140 for y in range(2024, 2029)}
    # only clubs Franchise keeps a prospect on (CHL 99-158, Europe 163-262), each 18 in the year of his draft
    for i in seen['added']:
        assert (99 <= w.club(i) <= 158 or 163 <= w.club(i) <= 262) and w.club_row(i) is not None
        assert 1900 + w.bio(i, 'YKzW') - int(players.birth(w, i)[:4]) == 18
    again = pu.preview(w, dataset=data)
    assert again['counts'] == {'add': 0, 'update': 0, 'same': 700, 'skip': 0}, [
        c['text'] for c in again['changes'] if c['action'] != 'same'][:5]
    # the time shift leaves them alone, also without the dataset they came from (a CSV file not at hand)
    born = {i: players.birth(w, i) for i in seen['added']}
    ts.apply_to_roster(r, 3, prospects=False, message='Ages.')
    w = r._world
    assert {i: players.birth(w, i) for i in seen['added']} == born
    assert collections.Counter(1900 + w.bio(i, 'YKzW') for i in seen['added']) == {y: 140 for y in range(2024, 2029)}
    assert ts.prospects_preview(w, data, refs=ts.references(data))['counts']['add'] == 0
    r.undo()
    r.undo()
    assert bytes(r._db) == original


def test_a_prospect_on_a_lost_team_is_moved_on_the_next_update(real_slot, savedata):
    from nhl24_core import open_slot
    dst = savedata / os.path.basename(real_slot)
    shutil.copytree(real_slot, dst)
    r = open_slot(str(savedata), dst.name)
    data = made_up(5)
    out = pu.apply(r._world, pu.preview(r._world, dataset=data))
    w = r._world
    lost = out['added'][:3]
    for i, team in zip(lost, (343, 265, 0)):        # a national team, a 264-268 club, the free agents
        w._drop_row(w.club_row(i))
        w.set_bio(i, 'dXSB', 0)
        if team:
            w.join(i, team)
    plan = pu.preview(w, dataset=data)
    assert plan['counts'] == {'add': 0, 'update': 3, 'same': 2, 'skip': 0}
    assert not pu.apply(w, plan)['failed']
    for i in lost:
        assert (99 <= w.club(i) <= 158 or 163 <= w.club(i) <= 262) and w.club_row(i) is not None
    for team in (343, 265):
        assert not set(lost) & set(w.members(team))
