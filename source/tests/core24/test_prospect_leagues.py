"""League ids: every spelling of a league rates with that league's NHLe factor, and the model and the
derived features use one table."""
import copy

from nhl24_core import prospect_data as pd, prospect_model
from tests.core24.test_prospect_data import _dataset, _prospect


def test_aliases_resolve_to_schema_ids():
    assert pd.canonical_league_id('lhjmq') == 'qmjhl'
    assert pd.canonical_league_id('LHJMQ') == 'qmjhl'
    assert pd.canonical_league_id('SM-liiga') == 'liiga'
    assert pd.canonical_league_id('NCAA Atlantic Hockey') == 'ncaa_atlantic'
    assert pd.canonical_league_id('ncaa_atlantic_hockey') == 'ncaa_atlantic'
    assert pd.canonical_league_id('czech_u20') == 'czech_u20'
    assert pd.canonical_league_id('Big Ten') == 'ncaa_big_ten'
    assert pd.canonical_league_id('NTDP') == 'usntdp_u18'
    # the model group name is accepted too, and the league name is a fallback for an unknown id
    assert pd.canonical_league_id('QMJHL') == 'qmjhl'
    assert pd.canonical_league_id('made-up-id', 'QMJHL') == 'qmjhl'
    assert pd.canonical_league_id('made-up-id', 'Who Knows') == ''
    assert pd._model_league('lhjmq') == 'QMJHL'
    assert pd._model_league('made-up-id') == 'MADE-UP-ID'


def test_every_schema_league_has_a_model_factor():
    missing = sorted(group for group in pd.LEAGUE_ID_TO_MODEL.values() if group not in prospect_model.LEAGUE_FACTORS)
    assert missing == []
    # one table: the derived features cannot disagree with the model any more
    assert pd.LEAGUE_FACTORS is prospect_model.LEAGUE_FACTORS


def _player_in(league_id, league_name=None):
    p = _prospect()
    for row in p['seasons']:
        row['league_id'] = league_id
        if league_name:
            row['league_name'] = league_name
    p['status']['current_league_id'] = league_id
    return p


def test_lhjmq_rates_exactly_like_qmjhl():
    lh = pd.canonical_to_model_player(_player_in('lhjmq'))
    qm = pd.canonical_to_model_player(_player_in('qmjhl'))
    assert [s['league'] for s in lh['seasons']] == ['QMJHL', 'QMJHL']
    a = prospect_model.evaluate_player(lh, as_of='2026-12-23')
    b = prospect_model.evaluate_player(qm, as_of='2026-12-23')
    for key in ('projected_current_ovr', 'projected_peak_ovr', 'confidence'):
        assert a[key] == b[key]


def test_mhl_uses_its_own_factor_in_the_model_not_unknown():
    p = pd.canonical_to_model_player(_player_in('mhl'))
    res = prospect_model.evaluate_player(p, as_of='2026-12-23')
    assert res['detail']['league'] == 'MHL'
    assert prospect_model._factor('MHL')[0] == 0.22 != prospect_model.LEAGUE_FACTORS['UNKNOWN']


def test_derived_nhle_matches_model_factor_for_aliased_league():
    ds = _dataset()
    ds['prospects'] = [_player_in('lhjmq')]
    derived = pd.derive_features(ds)['prospects'][0]['derived']
    assert derived['nhle_ppg_current'] == round(45 / 30 * prospect_model.LEAGUE_FACTORS['QMJHL'], 4)


def test_nhl_season_is_its_own_nhl_equivalent():
    assert prospect_model._factor('NHL') == (1.0, True)


def test_unknown_leagues_lists_only_unrated_rows():
    ds = _dataset()
    ds['prospects'] = [_player_in('lhjmq'), copy.deepcopy(_player_in('mystery', 'Mystery League'))]
    ds['prospects'][1]['prospect_id'] = 'other-player-2008'
    assert pd.unknown_leagues(ds) == [('mystery', 'Mystery League', 2)]


def test_seed_has_no_unrated_regular_season_rows():
    assert pd.unknown_leagues(pd.load_dataset()) == []
