"""Small samples: a short or weak prior season can only pull a hot start toward the league average."""
from nhl24_core import prospect_model as pm


def _player(seasons):
    return {'id': 'x', 'name': 'Sample Player', 'position': 'C', 'birth_date': '2009-03-01', 'height_in': 72,
            'weight_lb': 180, 'status': 'eligible_2027', 'draft': {}, 'seasons': seasons, 'flags': {},
            'created': True, 'draftable_override': True}


def _run(gp_cur, prior_gp):
    cur = {'season': '2026-27', 'league': 'OHL', 'gp': gp_cur, 'g': round(gp_cur * 0.8), 'a': round(gp_cur * 1.0)}
    seasons = [cur]
    if prior_gp:
        seasons.append({'season': '2025-26', 'league': 'OHL', 'gp': prior_gp,
                        'g': round(prior_gp * 0.2), 'a': round(prior_gp * 0.2)})
    return pm.evaluate_player(_player(seasons), as_of='2026-12-23')


def test_weak_short_prior_no_longer_lifts_a_hot_small_sample():
    none = _run(12, 0)
    five = _run(12, 5)
    # Before: 5 weak prior games switched the shrinkage off: peak 92 against 85 with no prior season.
    assert five['projected_peak_ovr'] <= none['projected_peak_ovr']
    assert five['detail']['base_nhle'] <= none['detail']['base_nhle']


def test_base_estimate_never_rises_above_no_prior_and_is_continuous_at_10_games():
    for gp_cur in (12, 16, 30):
        none = _run(gp_cur, 0)['detail']['base_nhle']
        bases = {k: _run(gp_cur, k)['detail']['base_nhle'] for k in range(1, 61)}
        assert max(bases.values()) <= none + 1e-9, gp_cur
        assert abs(bases[9] - bases[10]) < 0.02, (gp_cur, bases[9], bases[10])


def test_short_prior_season_counts_even_with_a_full_current_season():
    # 30 current games: the 5-game prior used to be ignored completely.
    none = _run(30, 0)['detail']['base_nhle']
    five = _run(30, 5)['detail']['base_nhle']
    assert five < none
