import json
import pathlib

import pytest

from nhl24_core import prospect_data as pd, prospect_model


def _credit(sid='chl_hockeytech'):
    return {'source_id': sid, 'name': sid, 'credit': sid}


def _prospect(pid='dima-zhilkin-2008', name='Dima Zhilkin', draft_year=2027):
    return {
        'prospect_id': pid,
        'identity': {
            'name': name, 'birth_date': '2008-10-21', 'position': 'LW/C',
            'position_group': 'F', 'shoots': 'R', 'height_cm': 180, 'weight_kg': 88,
            'nationality': 'CAN', 'hometown': 'Toronto, ON',
        },
        'draft_class_year': draft_year,
        'status': {
            'roster_status': 'undrafted_amateur', 'include_in_draft_pool_default': True,
            'draft': {'status': 'not_drafted'},
            'current_team': 'Saginaw Spirit', 'current_league_id': 'ohl',
            'current_team_level': 'junior', 'as_of_date': '2026-12-23',
            'status_source': 'chl_hockeytech',
        },
        'seasons': [
            {'season': '2026-27', 'season_type': 'regular_season', 'league_id': 'ohl',
             'team': 'Saginaw Spirit', 'gp': 30, 'goals': 22, 'assists': 23, 'points': 45,
             'as_of_date': '2026-12-23'},
            {'season': '2025-26', 'season_type': 'regular_season', 'league_id': 'ohl',
             'team': 'Saginaw Spirit', 'gp': 59, 'goals': 36, 'assists': 39, 'points': 75,
             'as_of_date': '2026-05-19'},
        ],
        'rankings': [
            {'source_id': 'dailyfaceoff_rankings', 'rank': 2, 'list_size': 50,
             'source_name': 'Daily Faceoff', 'published_date': '2026-12-23'},
        ],
        'tournaments': [],
        'provenance': [
            {'source_id': 'chl_hockeytech', 'covers': ['identity', 'season:2026-27', 'season:2025-26'],
             'fetched_at_utc': '2026-12-23T23:15:00Z', 'as_of_date': '2026-12-23',
             'url': 'https://example.invalid/feed', 'credit': 'CHL / HockeyTech', 'method': 'user_fetch'},
        ],
    }


def _dataset():
    return {
        'schema_version': '1.0.0', 'dataset_id': 'test-2027',
        'generated_at_utc': '2026-12-23T23:15:00Z', 'as_of_date': '2026-12-23',
        'scope': {'target_draft_year': 2027}, 'credits': [_credit(), _credit('dailyfaceoff_rankings')],
        'prospects': [_prospect()],
    }


def test_validate_accepts_fixture_and_rejects_unknown_field():
    data = _dataset()
    assert pd.validate_dataset(data) == []
    data['prospects'][0]['bogus'] = 1
    errors = pd.validate_dataset(data)
    assert any('unexpected property bogus' in e for e in errors)


def test_validate_rejects_duplicate_ids_and_unknown_credit():
    data = _dataset()
    data['prospects'].append(_prospect())
    errors = pd.validate_dataset(data)
    assert any('duplicate' in e for e in errors)
    data = _dataset()
    data['prospects'][0]['provenance'][0]['source_id'] = 'missing'
    assert any('unknown credit' in e for e in pd.validate_dataset(data))


def test_derive_features_nhle_growth_and_ranking():
    out = pd.derive_features(_dataset())
    derived = out['prospects'][0]['derived']
    assert derived['features_version'] == pd.FEATURES_VERSION
    assert derived['primary_season'] == '2026-27' and derived['prior_season'] == '2025-26'
    assert derived['ppg_current'] == 1.5 and derived['ppg_prior'] == 1.2712
    assert derived['league_factor_current'] == 0.323
    assert derived['nhle_ppg_current'] == round(1.5 * 0.323, 4)
    assert derived['age_expected_growth'] == round(derived['nhle_ppg_prior'] * 1.30, 4)
    assert derived['consensus_rank'] == 2.0 and derived['rank_count'] == 1
    assert derived['two_year_available'] is True
    assert derived['transition_type'] == 'same_league'


def test_derive_missing_prior_flags_and_wjc_shrink():
    data = _dataset()
    p = data['prospects'][0]
    p['seasons'] = p['seasons'][:1]
    p['tournaments'] = [{'event_id': pd.WJC_EVENT, 'status': 'named'}]
    d = pd.derive_features(data)['prospects'][0]['derived']
    assert 'prior_season_missing' in d['flags']
    assert 'wjc_2027_named' in d['flags']
    assert d['two_year_available'] is False and d['adaptation_index'] is None
    p['tournaments'] = [{'event_id': pd.WJC_EVENT, 'status': 'played', 'gp': 7, 'points': 7}]
    d = pd.derive_features(data)['prospects'][0]['derived']
    assert d['wjc_ppg'] == 1.0
    assert 0.55 < d['wjc_ppg_shrunk'] < 1.0


def test_enrich_writes_valid_model_outputs_and_is_deterministic():
    data = _dataset()
    out1 = pd.enrich_dataset(data)
    out2 = pd.enrich_dataset(data)
    assert out1 == out2
    assert pd.validate_dataset(out1) == []
    m = out1['prospects'][0]['model_outputs']
    assert m['model_version'] == prospect_model.MODEL_VERSION
    assert 40 <= m['overall'] <= 99 and 40 <= m['potential'] <= 99
    assert m['potential'] is not None and m['role_projection']
    assert m['nhl_equivalency_ppg'] is not None


def test_zero_nhl_games_caps_current_overall_at_85_but_not_peak():
    player = {
        'id': 'test-zero-nhl', 'name': 'Test Zero NHL', 'position': 'C', 'birth_date': '2008-01-01',
        'height_in': 72, 'weight_lb': 185,
        'draft': {'year': 2027, 'round': 1, 'pick': 1, 'team': 'ANA'},
        'seasons': [
            {'season': '2026-27', 'league': 'OHL', 'gp': 60, 'g': 200, 'a': 200},
            {'season': '2025-26', 'league': 'OHL', 'gp': 60, 'g': 150, 'a': 150},
        ],
        'created': True, 'draftable_override': True,
    }
    res = prospect_model.evaluate_player(player)
    assert res['status'] == 'ok'
    assert res['projected_current_ovr'] == 85
    assert 85 < res['projected_peak_ovr'] <= prospect_model.PROSPECT_PEAK_CAP
    assert res['detail']['nhl_games'] == 0 and res['detail']['zero_nhl_games_ovr_cap'] == 85
    # High-end peaks are capped at Makar's 94, while the mid-80s are still preserved.
    assert res['projected_peak_ovr'] == 94 and res['detail']['prospect_peak_cap'] == 94
    player['position'] = 'D'
    def_res = prospect_model.evaluate_player(player)
    assert def_res['projected_peak_ovr'] == 94
    # Once he has played an NHL game the pre-NHL current-overall cap no longer applies.
    player['seasons'][0]['league'] = 'NHL'
    after = prospect_model.evaluate_player(player)
    assert after['detail']['nhl_games'] == 60
    assert after['projected_current_ovr'] > 85
    player['seasons'][0]['league'] = 'OHL'
    player['seasons'][0]['g'] = player['seasons'][0]['a'] = 20
    player['seasons'][1]['g'] = player['seasons'][1]['a'] = 20
    mid = prospect_model.evaluate_player(player)
    assert 80 <= mid['projected_peak_ovr'] < 94


def test_goalie_schema_fields_and_wjc_goalie_stats_feed_the_model():
    data = _dataset()
    p = data['prospects'][0]
    p['identity'].update(name='Test Goalie', position='G', position_group='G')
    p['seasons'] = [{'season': '2026-27', 'season_type': 'regular_season', 'league_id': 'ohl',
                     'league_name': 'OHL', 'team': 'Team', 'level': 'junior', 'gp': 30,
                     'goals': 0, 'assists': 0, 'points': 0, 'sv_pct': 0.915,
                     'shots_against': 900, 'goals_against': 77, 'saves': 823, 'gaa': 2.55,
                     'minutes': 1800, 'wins': 20, 'losses': 8, 'ot_losses': 2, 'shutouts': 3,
                     'source_id': 'chl_hockeytech', 'as_of_date': '2026-12-24'}]
    p['tournaments'] = [{'event_id': pd.WJC_EVENT, 'season': '2026-27', 'team': 'CAN',
                         'status': 'played', 'gp': 6, 'goals': 0, 'assists': 0, 'points': 0,
                         'sv_pct': 0.939, 'shots_against': 180, 'goals_against': 11, 'saves': 169,
                         'gaa': 1.83, 'minutes': 360, 'wins': 5, 'losses': 1, 'ot_losses': 0,
                         'shutouts': 1, 'source_id': 'hockeycanada_wjc_roster', 'as_of_date': '2027-01-06'}]
    out = pd.enrich_dataset(data)
    assert pd.validate_dataset(out) == []
    assert out['prospects'][0]['model_outputs'] is not None
    player = pd.canonical_to_model_player(out['prospects'][0], out['prospects'][0]['derived'])
    assert player['seasons'][0]['sv_pct'] == 0.915 and player['seasons'][0]['shots_against'] == 900
    assert player['flags']['wjc_played'] is True and player['flags']['wjc_gp'] == 6
    assert abs(player['flags']['wjc_sv_pct'] - 169 / 180) < 1e-9
    res = prospect_model.evaluate_player(player)
    assert res['projected_peak_ovr'] >= 80
    assert res['detail']['wjc_adj'] > 0


def test_goalie_missing_sv_pct_uses_league_baseline_not_zero():
    player = {
        'id': 'test-goalie', 'name': 'Test Goalie', 'position': 'G', 'birth_date': '2008-01-01',
        'height_in': 73, 'weight_lb': 180,
        'draft': {'year': 2027, 'round': 2, 'pick': 45, 'team': 'ANA'},
        'seasons': [{'season': '2026-27', 'league': 'WHL', 'gp': 20, 'g': 0, 'a': 1}],
        'created': True, 'draftable_override': True,
    }
    res = prospect_model.evaluate_player(player)
    assert res['status'] == 'ok'
    assert res['detail']['sv_pct_missing'] is True
    assert res['detail']['sv_z'] == 0.0
    assert res['projected_current_ovr'] >= 56
    assert res['projected_peak_ovr'] >= 80
    assert any('save percentage missing' in w for w in res['warnings'])


def test_canonical_to_model_goalie_and_missing_birthdate():
    data = _dataset()
    p = data['prospects'][0]
    p['identity']['birth_date'] = None
    p['identity']['position'] = 'G'
    p['identity']['position_group'] = 'G'
    p['seasons'] = [{'season': '2026-27', 'season_type': 'regular_season', 'league_id': 'whl',
                     'team': 'Team', 'gp': 28, 'goals': 0, 'assists': 0, 'points': 0}]
    out = pd.enrich_dataset(data)
    assert out['prospects'][0]['identity']['birth_date'] is None
    assert 'missing_birth_date' in out['prospects'][0]['derived']['flags']
    assert out['prospects'][0]['model_outputs'] is not None


def test_merge_prospects_upserts_facts_and_lists():
    low = _dataset()
    high = _dataset()
    p = high['prospects'][0]
    p['rankings'].append({'source_id': 'tsn_craigslist', 'rank': 4, 'list_size': 32,
                          'source_name': 'TSN', 'published_date': '2026-12-01'})
    p['seasons'].append({'season': '2026-27', 'season_type': 'regular_season', 'league_id': 'ohl',
                         'team': 'Saginaw Spirit', 'gp': 1, 'goals': 0, 'assists': 0, 'points': 0})
    high['credits'].append(_credit('tsn_craigslist'))
    merged = pd.merge_prospects(low, high)
    assert len(merged['prospects']) == 1
    assert len(merged['prospects'][0]['rankings']) == 2
    # same merge key replaces rather than duplicates
    high2 = _dataset()
    high2['prospects'][0]['seasons'][0]['goals'] = 23
    merged2 = pd.merge_prospects(merged, high2)
    cur = next(s for s in merged2['prospects'][0]['seasons'] if s['season'] == '2026-27')
    assert cur['goals'] == 23


def test_csv_import_roundtrip(tmp_path):
    d = tmp_path / 'csv'
    d.mkdir()
    (d / 'prospects.csv').write_text(
        'prospect_id,name,birth_date,position,position_group,shoots,height_cm,weight_kg,nationality,'
        'hometown,draft_class_year,roster_status,include_in_draft_pool_default,draft_status,draft_year,'
        'draft_round,draft_pick,draft_overall,draft_team,current_team,current_league_id,'
        'current_team_level,as_of_date,source_ids,notes\n'
        'test-player-2009,Test Player,2009-01-02,RD,D,R,183,86,CAN,"Town, AB",2027,'
        'undrafted_amateur,true,not_drafted,,,,,,Team X,ohl,junior,2026-12-23,seed_src,note\n',
        encoding='utf-8')
    (d / 'season_stats.csv').write_text(
        'prospect_id,season,season_type,league_id,league_name,team,team_abbrev,gp,goals,assists,points,'
        'pim,plus_minus,shots,age,source_id,as_of_date\n'
        'test-player-2009,2026-27,regular_season,ohl,OHL,Team X,TX,30,5,20,25,10,4,50,17.5,seed_src,2026-12-23\n',
        encoding='utf-8')
    (d / 'rankings.csv').write_text(
        'prospect_id,source_id,source_name,author,published_date,list_name,rank,list_size,url,notes\n'
        'test-player-2009,rank_src,Rank List,Author,2026-12-23,Top 50,10,50,,,\n', encoding='utf-8')
    (d / 'tournaments.csv').write_text(
        'prospect_id,event_id,season,team,status,gp,goals,assists,points,role,source_id,as_of_date\n'
        'test-player-2009,wjc-20-2027,2026-27,CAN,named,,,,,hockeycanada_wjc_roster,2026-12-23\n',
        encoding='utf-8')
    dataset = pd.import_csv_folder(d)
    assert pd.validate_dataset(dataset) == []
    p = dataset['prospects'][0]
    assert p['identity']['name'] == 'Test Player'
    assert p['seasons'][0]['points'] == 25
    assert p['rankings'][0]['rank'] == 10
    enriched = pd.enrich_dataset(dataset)
    assert enriched['prospects'][0]['model_outputs'] is not None


def test_csv_import_rejects_unknown_prospect(tmp_path):
    d = tmp_path / 'csv'
    d.mkdir()
    (d / 'season_stats.csv').write_text(
        'prospect_id,season,season_type,league_id,league_name,team,team_abbrev,gp,goals,assists,points,'
        'pim,plus_minus,shots,age,source_id,as_of_date\n'
        'missing-2009,2026-27,regular_season,ohl,OHL,Team,T,30,5,20,25,10,4,50,17.5,seed_src,2026-12-23\n',
        encoding='utf-8')
    with pytest.raises(pd.CsvImportError):
        pd.import_csv_folder(d)


def test_bundled_seed_loads_when_present():
    if not pd.SEED_PATH.exists():
        pytest.skip('bundled 2027 seed not added yet')
    data = pd.load_dataset(pd.SEED_PATH)
    assert pd.validate_dataset(data) == []
    assert data['scope']['target_draft_year'] == 2027
    assert data['prospects']
    enriched = pd.enrich_dataset(data)
    summary = pd.dataset_summary(enriched)
    assert summary['prospects'] == len(data['prospects'])
    assert summary.get('modeled', 0) >= 1
