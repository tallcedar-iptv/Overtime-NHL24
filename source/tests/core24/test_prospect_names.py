"""Prospect names: game first/last split, matching to players already in the game, duplicate records."""
import copy

from nhl24_core import prospect_data as pd, prospect_update as pu
from tests.core24.test_prospect_data import _dataset, _prospect


def test_name_parts_keeps_suffixes_and_particles_with_the_surname():
    assert pd.name_parts('Trevor Daley Jr.') == ('Trevor', 'Daley Jr.')
    assert pd.name_parts('John Smith III') == ('John', 'Smith III')
    assert pd.name_parts('Lucas Van Vliet') == ('Lucas', 'Van Vliet')
    assert pd.name_parts('Ryan de la Cruz') == ('Ryan', 'de la Cruz')
    assert pd.name_parts('Martin St. Louis') == ('Martin', 'St. Louis')
    assert pd.name_parts('Jean-Luc Foudy') == ('Jean-Luc', 'Foudy')
    assert pd.name_parts('Dean Letourneau') == ('Dean', 'Letourneau')
    assert pd.name_parts('Cher') == ('Cher', 'Cher')
    # A double surname without a particle needs the explicit fields
    assert pd.name_parts('Vilmer Salén Forsberg') == ('Vilmer Salén', 'Forsberg')
    assert pd.name_parts('Vilmer Salén Forsberg', last_name='Salén Forsberg') == ('Vilmer', 'Salén Forsberg')
    assert pd.name_parts('X', first_name='Vilmer', last_name='Salén Forsberg') == ('Vilmer', 'Salén Forsberg')
    # prospect_update keeps its old helper name and behaviour for plain names
    assert pu._split_name('Trevor Daley Jr.') == ('Trevor', 'Daley Jr.')


def test_seed_names_with_suffix_and_particle_split_correctly():
    by_name = {p['identity']['name']: p for p in pd.load_dataset()['prospects']}
    assert pu._ident_names(by_name['Trevor Daley Jr.']['identity']) == ('Trevor', 'Daley Jr.')
    assert pu._ident_names(by_name['Lucas Van Vliet']['identity']) == ('Lucas', 'Van Vliet')


def test_explicit_name_fields_pass_schema_validation():
    ds = _dataset()
    ds['prospects'][0]['identity'].update({'first_name': 'Dima', 'last_name': 'Zhilkin'})
    assert pd.validate_dataset(ds) == []


def test_surname_and_transliteration_keys():
    assert pd.surname_key('Daley Jr.') == 'daley'
    assert pd.surname_key("L'Italien") == 'litalien'
    assert pd.surname_key('Mareš') == 'mares'
    for a, b in (('Yegorov', 'Egorov'), ('Nikolayev', 'Nikolaev'), ('Ryabkin', 'Rjabkin'),
                 ('Demidov', 'Demidow'), ('Mayorov', 'Maiorov')):
        assert pd.translit_key(a) == pd.translit_key(b), (a, b)
    assert pd.translit_key('Kovalev') != pd.translit_key('Kozlov')


class _FakeWorld:
    """Just enough of World for _existing_index / _match_existing."""

    def __init__(self, rows):
        self.rows = rows      # w -> (first, last, 'YYYY-MM-DD')

    def named(self):
        return list(self.rows)

    def first(self, w):
        return self.rows[w][0]

    def last(self, w):
        return self.rows[w][1]

    def bio(self, w, tag):
        y, m, d = (int(x) for x in self.rows[w][2].split('-'))
        return {'qFnd': y - 1900, 'JKLp': m - 1, 'Kswi': d - 1}[tag]


def _match(world, name, birth):
    by_birth = {}
    existing = pu._existing_index(world, by_birth)
    first, last = pu._split_name(name)
    return pu._match_existing(world, existing, by_birth, first, last, birth)


def test_matching_finds_game_players_spelt_another_way():
    world = _FakeWorld({
        10: ('Ivan', 'Yegorov', '2008-05-01'),
        11: ('Aleksei', 'Nikolaev', '2009-02-03'),
        12: ('Trevor', 'Daley', '2008-07-07'),
        13: ('Vilmer', 'Forsberg', '2009-01-09'),
        14: ('Ivan', 'Yegorov', '2007-05-01'),     # same name, other birthday: never a match
        15: ('Pavel', 'Egorov', '2008-05-01'),     # same birthday, other first name: never a match
    })
    assert _match(world, 'Ivan Egorov', '2008-05-01') == [10]
    assert _match(world, 'Alexei Nikolayev', '2009-02-03') == [11]
    assert _match(world, 'Trevor Daley Jr.', '2008-07-07') == [12]
    assert _match(world, 'Vilmer Salén Forsberg', '2009-01-09') == [13]
    assert _match(world, 'Ivan Egorov', '2006-05-01') == []
    assert _match(world, 'Someone Else', '2008-05-01') == []
    # Before: the exact key (last name as typed, birth date) found none of the first four, so each re-run would
    # have added a second copy of the player.
    old_index = {}
    for w, (f, l, b) in world.rows.items():
        old_index.setdefault((pu._norm(l), b), []).append(w)
    def old_match(first, last, birth):
        return [w for w in old_index.get((pu._norm(last), birth), ()) if pu.update.same_first(pu._norm(world.first(w)), pu._norm(first))]
    assert old_match('Ivan', 'Egorov', '2008-05-01') == []
    assert old_match('Trevor Daley', 'Jr.', '2008-07-07') == []
    assert old_match('Alexei', 'Nikolayev', '2009-02-03') == []


def test_find_duplicates_keeps_the_richer_record():
    ds = _dataset()
    a = ds['prospects'][0]
    b = copy.deepcopy(a)
    b['prospect_id'] = 'dmitry-zhilkin-2008'
    b['identity']['name'] = 'Dmitry Zhilkin'
    a['identity']['name'] = 'Dmitri Zhilkin'
    b['seasons'] = b['seasons'][:1]
    c = copy.deepcopy(a)
    c['prospect_id'] = 'other-player-2008'
    c['identity']['name'] = 'Other Player'
    ds['prospects'] = [b, a, c]
    assert pd.find_duplicates(ds) == [('dima-zhilkin-2008', 'dmitry-zhilkin-2008')]


def test_load_plan_skips_a_duplicate_record_instead_of_creating_two_players():
    ds = _dataset()
    dup = copy.deepcopy(ds['prospects'][0])
    dup['prospect_id'] = 'dima-zhilkin-jr-2008'
    dup['identity']['name'] = 'Dima Zhilkin Jr.'
    dup['seasons'] = dup['seasons'][:1]
    ds['prospects'].append(dup)
    plan = pu.load_plan(dataset=ds)
    assert [e['prospect']['prospect_id'] for e in plan['entries']] == ['dima-zhilkin-2008']
    reasons = {s['prospect_id']: s['reason'] for s in plan['skipped']}
    assert reasons['dima-zhilkin-jr-2008'].startswith('same player as dima-zhilkin-2008')


def test_seed_has_no_duplicate_records():
    assert pd.find_duplicates(pd.load_dataset()) == []
