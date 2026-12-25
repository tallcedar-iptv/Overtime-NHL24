"""One row per season: a trade, a second league or the same stats listed twice must not pose as last year."""
from nhl24_core import prospect_data as pd, prospect_model as pm


def _row(season, league, team, gp, goals, assists):
    return {'season': season, 'season_type': 'regular_season', 'league_id': league, 'league_name': None,
            'team': team, 'gp': gp, 'goals': goals, 'assists': assists, 'points': goals + assists}


def _seasons(*rows, group='F'):
    prospect = {'identity': {'position_group': group}, 'seasons': list(rows)}
    return pd.canonical_to_model_player(prospect)['seasons']


def test_the_same_stats_listed_under_two_league_spellings_count_once():
    got = _seasons(_row('2026-27', 'lhjmq', 'Phoenix', 29, 10, 17), _row('2026-27', 'qmjhl', 'Phœnix', 29, 10, 17),
                   _row('2025-26', 'qmjhl', 'Phœnix', 62, 20, 28))
    assert [(s['season'], s['gp'], s['g'], s['a']) for s in got] == [('2026-27', 29, 10, 17), ('2025-26', 62, 20, 28)]


def test_a_trade_adds_up_and_last_season_stays_last_season():
    got = _seasons(_row('2026-27', 'ohl', 'Bulldogs', 13, 2, 4), _row('2026-27', 'ohl', 'Attack', 16, 6, 8),
                   _row('2025-26', 'ohl', 'Bulldogs', 57, 5, 9))
    assert [(s['season'], s['gp'], s['g'], s['a']) for s in got] == [('2026-27', 29, 8, 12), ('2025-26', 57, 5, 9)]


def test_two_leagues_in_one_season_keep_their_combined_equivalency():
    khl, mhl = _row('2026-27', 'khl', 'Torpedo', 9, 4, 6), _row('2026-27', 'mhl', 'Chaika', 13, 5, 10)
    [got] = _seasons(khl, mhl)
    assert (got['league'], got['gp']) == ('MHL', 22)
    want = (10 * pm.LEAGUE_FACTORS['KHL'] + 15 * pm.LEAGUE_FACTORS['MHL']) / 22
    assert abs((got['g'] + got['a']) / 22 * pm.LEAGUE_FACTORS['MHL'] - want) < 1e-9


def test_every_bundled_prospect_reads_the_same_season_in_the_model_and_the_derived_features():
    ds = pd.derive_features(pd.load_dataset())
    assert pd.unknown_leagues(ds) == []
    for p in ds['prospects']:
        rows = pd.canonical_to_model_player(p, p['derived'])['seasons']
        assert len({r['season'] for r in rows}) == len(rows), p['prospect_id']
        d = p['derived']
        if not rows:
            continue
        latest = max(rows, key=lambda r: r['season'])
        assert latest['season'] == d['primary_season']
        assert pm.LEAGUE_FACTORS[latest['league']] == d['league_factor_current'], p['prospect_id']
