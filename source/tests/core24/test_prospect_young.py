"""Several draft classes (2027 to 2031): every class is draft eligible, the youngest are rated cautiously instead of
skipped or wildly, and a player with only a published birth year is carried as exactly that."""
import json
import time

import pytest

from nhl24_core import prospect_data as pd, prospect_model as pm


def _player(born, seasons=(), cls=2029, group='F', rank=None, **ident):
    identity = {'name': 'Kid Test', 'position': {'F': 'C', 'D': 'LD', 'G': 'G'}[group], 'position_group': group,
                'birth_date': born, **ident}
    p = {'prospect_id': 'kid-test-2012', 'identity': identity, 'draft_class_year': cls,
         'status': {'roster_status': 'undrafted_amateur', 'include_in_draft_pool_default': True,
                    'current_team_level': 'junior', 'as_of_date': '2026-12-23'},
         'seasons': list(seasons), 'rankings': [], 'tournaments': [],
         'provenance': [{'source_id': 's', 'covers': ['identity'], 'fetched_at_utc': '2026-12-23T00:00:00Z',
                         'url': '', 'credit': 's', 'method': 'manual_entry'}]}
    if rank:
        p['rankings'] = [{'source_id': 's', 'rank': rank, 'list_size': 100}]
    return p


def _dataset(*players):
    return {'schema_version': '1.0.0', 'dataset_id': 't', 'generated_at_utc': '2026-12-23T00:00:00Z',
            'as_of_date': '2026-12-23', 'scope': {'target_draft_year': 2027},
            'credits': [{'source_id': 's', 'name': 's', 'credit': 's'}], 'prospects': list(players)}


def _rate(player):
    derived = pd.derive_features(_dataset(player))['prospects'][0]['derived']
    return pm.evaluate_player(pd.canonical_to_model_player(player, derived), as_of='2026-12-23')


def _row(league, gp, goals, assists, season='2026-27'):
    return {'season': season, 'season_type': 'regular_season', 'league_id': league, 'team': 'T', 'gp': gp,
            'goals': goals, 'assists': assists, 'points': goals + assists}


@pytest.mark.parametrize('cls', [2027, 2028, 2029, 2030, 2031])
def test_every_class_is_draft_eligible_under_its_own_year(cls):
    got = _rate(_player(f'{cls - 18}-03-01', [_row('ohl', 30, 10, 15)], cls=cls))
    assert got['status'] == 'ok'
    assert got['draftable_pool']['isdraftable'] and got['draftable_pool']['draft_year_field'] == cls - 1900


@pytest.mark.parametrize('born', ['2010-03-01', '2011-03-01', '2012-03-01'])
@pytest.mark.parametrize('seasons', [(), (_row('ohl', 4, 3, 3),), (_row('u16_aaa', 40, 60, 80),)],
                         ids=['no games', 'four games', 'youth league'])
@pytest.mark.parametrize('group', ['F', 'D', 'G'])
def test_the_youngest_get_a_cautious_rating(born, seasons, group):
    got = _rate(_player(born, seasons, group=group))
    assert (got['status'], got['confidence'], got['potential_letter']['value']) == ('ok', 'low', 'LOW')
    assert 40 <= got['projected_current_ovr'] <= 52 and 60 <= got['projected_peak_ovr'] <= 70
    assert got['attribute_targets'] and got['player_type']['code']


def test_a_ranking_lifts_a_young_player_with_a_low_likelihood():
    plain, ranked = _rate(_player('2011-03-01')), _rate(_player('2011-03-01', rank=1))
    assert plain['projected_peak_ovr'] < ranked['projected_peak_ovr'] < 90
    assert plain['potential_tier']['code'] == 6 and ranked['potential_tier']['code'] == 2
    assert ranked['potential_letter']['raw_field_value'] >= 3 and ranked['projected_current_ovr'] <= 68


def test_a_youth_league_last_season_does_not_inflate_a_16_year_old():
    now = _row('ohl', 30, 8, 10)
    without = _rate(_player('2010-03-01', [now], cls=2028))
    youth = _rate(_player('2010-03-01', [now, _row('u16_aaa', 40, 70, 70, season='2025-26')], cls=2028))
    assert youth['projected_peak_ovr'] == without['projected_peak_ovr']


def test_an_older_player_with_too_few_games_is_still_skipped():
    assert _rate(_player('2007-03-01', [_row('ohl', 4, 1, 1)], cls=2027))['status'] == 'skipped'


def test_a_birth_year_alone_is_kept_and_shown_as_that():
    p = _player(None, cls=2030, birth_year=2012)
    ds = pd.derive_features(_dataset(p))
    assert pd.validate_dataset(ds) == []
    out = ds['prospects'][0]
    assert out['identity']['birth_date'] is None
    assert 'birth_year_only' in out['derived']['flags'] and 'missing_birth_date' not in out['derived']['flags']
    assert _rate(p)['age'] == 14
    assert pd.birth_for_game(out['identity']) == ('2012-07-01', True)
    assert pd.birth_for_game({'birth_date': '2012-02-03'}) == ('2012-02-03', False)
    assert pd.birth_for_game({}) == (None, False)


def test_a_birth_year_must_agree_with_the_date():
    errors = pd.validate_dataset(_dataset(_player('2011-03-01', birth_year=2012)))
    assert len(errors) == 1 and 'birth_year' in errors[0]


def test_a_year_only_record_is_the_dated_player_of_the_same_name():
    dated = _player('2012-02-03', cls=2030)
    loose = _player(None, cls=2030, birth_year=2012)
    loose['prospect_id'] = 'kid-test-2-2012'
    other = _player(None, cls=2030, birth_year=2012, name='Kit Test')
    other['prospect_id'] = 'kit-test-2012'
    assert pd.find_duplicates(_dataset(dated, loose, other)) == [('kid-test-2012', 'kid-test-2-2012')]


def test_csv_accepts_a_birth_year_and_picks_the_class(tmp_path):
    (tmp_path / 'prospects.csv').write_text('prospect_id,name,birth_date\n'
                                            'a-b-2012,A B,2012\n'
                                            'c-d-2011,C D,2011-09-15\n'
                                            'e-f-2011,E F,2011-09-16\n', encoding='utf-8')
    got = {p['prospect_id']: p for p in pd.import_csv_folder(tmp_path, base_dataset=pd.load_dataset())['prospects']}
    a = got['a-b-2012']
    assert (a['identity']['birth_date'], a['identity']['birth_year'], a['draft_class_year']) == (None, 2012, 2030)
    assert (got['c-d-2011']['draft_class_year'], got['e-f-2011']['draft_class_year']) == (2029, 2030)
    assert a['status']['roster_status'] == 'undrafted_amateur' and a['status']['include_in_draft_pool_default']


def test_seven_hundred_prospects_load_and_check_quickly(tmp_path):
    seed = pd.load_dataset()
    many = dict(seed, prospects=[dict(p, prospect_id=f"x{i}-{p['prospect_id']}") for i in range(3)
                                 for p in seed['prospects']])
    path = tmp_path / 'many.json'
    path.write_text(json.dumps(many), encoding='utf-8')
    assert len(many['prospects']) >= 700
    start = time.perf_counter()
    pd.load_dataset(path)
    assert time.perf_counter() - start < 2.0


@pytest.mark.parametrize('value,letter', [(1, 'HIGH'), (2, 'MED'), (3, 'MED'), (4, 'MED'), (5, 'LOW'), (6, 'LOW')])
def test_the_potential_functions_are_the_one_place_and_take_every_likelihood(monkeypatch, value, letter):
    monkeypatch.setattr(pm, 'potential_tier', lambda place, to_draft: 3)
    monkeypatch.setattr(pm, 'potential_likelihood', lambda tier, place, to_draft, sure: value)
    got = _rate(_player('2009-03-01', [_row('ohl', 30, 10, 15)], cls=2027))
    assert got['potential_tier']['code'] == 3 and got['game_fields']['role'] == 3
    assert (got['potential_letter']['raw_field_value'], got['potential_letter']['value']) == (value, letter)
