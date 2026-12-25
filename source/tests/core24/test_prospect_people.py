"""Who a prospect is in the game: his country, his club, the player he already is, and what a failed write leaves."""
import copy

import pytest

from nhl24_core import players, prospect_data, prospect_update as pu
from nhl24_core.errors import EditError
from nhl24_core.world import KEYS


def entry(name='Landon DuPont'):
    return next(e for e in pu.load_plan()['entries'] if e['prospect']['identity']['name'] == name)


def dataset(*records):
    return {**prospect_data.load_dataset(), 'prospects': list(records)}


def record(name='Landon DuPont', **identity):
    p = copy.deepcopy(entry(name)['prospect'])
    p['identity'].update(identity)
    return p


def named(world, last):
    return [w for w in world.named() if world.last(w) == last]


def test_every_country_of_the_bundled_list_is_one_of_the_games():
    wrong = {'AUS', 'KOR'}                      # not in the game's list
    for e in pu.load_plan()['entries']:
        code = e['prospect']['identity'].get('nationality')
        assert pu._country(e['prospect']) in players.COUNTRY
        assert not code or code in wrong or pu.COUNTRY_CODES.get(code, code) in players.COUNTRY, code
    assert pu._country({'identity': {'nationality': 'SUI'}}) == 'CHE'
    assert pu._country({'identity': {}, 'status': {'current_league_id': 'swe_tv_pucken'}}) == 'SWE'
    assert pu._country({'identity': {}, 'status': {'current_league_id': 'whl'}}) == 'CAN'


def test_a_name_the_game_cannot_hold_is_refused_with_the_reason():
    assert pu._name_problem('Ivan', 'Петров') and pu._name_problem('Ivan', 'É' * 13)
    assert pu._name_problem('Ivan', 'É' * 12) is None


def test_no_bundled_season_counts_a_traded_players_games_twice():
    for p in prospect_data.load_dataset()['prospects']:
        total = {}
        for s in p['seasons']:
            if s['season_type'] == 'regular_season' and s['league_id'] in ('ohl', 'whl', 'qmjhl'):
                total[s['season']] = total.get(s['season'], 0) + (s['gp'] or 0)
        assert all(gp <= (45 if season == '2026-27' else 72) for season, gp in total.items()), p['identity']['name']


def test_a_corrected_birth_date_updates_the_same_player(roster):
    world = roster._world
    pu.apply(world, pu.preview(world, dataset(record())))
    w, = named(world, 'DuPont')
    born = players.birth(world, w)
    y, m, d = born.split('-')
    for real in (f'{int(y) + 3}-{m}-{(int(d) % 27) + 1:02d}',):
        plan = pu.preview(world, dataset(record(birth_date=real)))
        assert plan['counts'] == {'add': 0, 'update': 1, 'same': 0, 'skip': 0}
        pu.apply(world, plan)
    assert named(world, 'DuPont') == [w] and players.birth(world, w) != born
    other = pu.preview(world, dataset(record(birth_date='2005-11-30')))
    assert other['counts']['add'] == 1                                  # somebody else of that name


def test_a_position_of_another_kind_is_left_alone_and_said(roster):
    world = roster._world
    pu.apply(world, pu.preview(world, dataset(record())))
    w, = named(world, 'DuPont')
    world.flush()
    before = bytes(world.db)
    plan = pu.preview(world, dataset(record(position='C', position_group='F')))
    assert plan['counts']['skip'] == 1 and 'change his position' in plan['skipped'][-1]['reason']
    pu.apply(world, plan)
    world.flush()
    assert bytes(world.db) == before


@pytest.mark.parametrize('created', [True, False], ids=['new', 'known'])
def test_a_player_who_cannot_be_written_is_left_as_he_was(roster, monkeypatch, created):
    world = roster._world
    two = dataset(record(), record('Caleb Malhotra'))
    if not created:
        pu.apply(world, pu.preview(world, two))
        for w in named(world, 'DuPont') + named(world, 'Malhotra'):
            world.set_rating(w, 'mBef', 6)
    world.flush()
    was = {w: world.rating(w, 'mBef') for w in named(world, 'DuPont')}
    count, keys = len(world.at), len(world.keys)
    write = pu._write_prospect

    def fails(world, w, *a, **kw):
        write(world, w, *a, **kw)
        if world.last(w) == 'DuPont':
            raise EditError('no')
    monkeypatch.setattr(pu, '_write_prospect', fails)
    out = pu.apply(world, pu.preview(world, two))
    assert out['failed'] == ['Landon DuPont: no'] and len(out['ids']) == 1
    assert {w: world.rating(w, 'mBef') for w in named(world, 'DuPont')} == was
    assert (len(world.at), len(world.keys)) == (count + created, keys + created)
    world.flush()
    assert type(world)(world.db).overall(out['ids'][0]) == world.overall(out['ids'][0])


def test_a_full_key_table_is_seen_before_anything_is_promised(roster):
    world = roster._world
    world.tabs[KEYS].cap = len(world.keys) + 3
    plan = pu.preview(world)
    assert plan['counts']['add'] == 3
    assert pu.apply(world, plan)['failed'] == []


def test_those_with_a_club_in_the_game_are_placed_before_the_others(roster):
    world = roster._world
    out = pu.apply(world, (plan := pu.preview(world)))
    assert not out['failed']
    places, by_id = pu._Places(world), {c['id']: c['prospect'] for c in plan['changes'] if c.get('prospect')}
    for w in out['added']:
        own = pu._own_club(places, by_id[w])[0]
        assert own is None or own == world.club(w) or places.rows[own] >= pu.SOFT_CAP, world.name(w)
        assert world.club_row(w)['QgFs'] == world.rating(w, 'QgFs')
