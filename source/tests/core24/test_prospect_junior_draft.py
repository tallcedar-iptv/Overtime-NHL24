"""A junior league's own draft (OHL, WHL, QMJHL, CHL Import) is a separate fact: its own columns, its own weight, never an
NHL ranking.  Also the limits on what a player nobody lists can be rated."""
import csv
import os

import pytest

from nhl24_core import prospect_data as pd, prospect_model as pm
from test_prospect_csv import PROSPECT_COLS, _season, _skater, _write
from test_prospect_young import _dataset, _player, _rate, _row

COLS = PROSPECT_COLS + ['junior_draft_league', 'junior_draft_year', 'junior_draft_round', 'junior_draft_overall']
PICK = {'junior_draft_league': 'WHL', 'junior_draft_year': '2026', 'junior_draft_round': '1', 'junior_draft_overall': '4'}


def _import(folder, row, seasons=(), rankings=None, base=None):
    folder.mkdir(exist_ok=True)
    _write(folder / 'prospects.csv', COLS, [row])
    _write(folder / 'season_stats.csv', list(_season()), seasons)
    if rankings:
        _write(folder / 'rankings.csv', list(rankings[0]), rankings)
    return pd.import_csv_folder(folder, base_dataset=base)


def _junior(league, overall, born='2011-03-01', cls=2029, seasons=(), **kw):
    return dict(_player(born, seasons, cls=cls, **kw),
                junior_draft={'league': league, 'year': 2026, 'round': 1, 'overall': overall})


def test_the_pick_is_imported_kept_by_blank_cells_and_valid(tmp_path):
    first = _import(tmp_path / 'a', _skater(**PICK), [_season()])
    want = {'league': 'WHL', 'year': 2026, 'round': 1, 'overall': 4}
    assert first['prospects'][0]['junior_draft'] == want
    assert pd.validate_dataset(first) == []
    again = _import(tmp_path / 'b', _skater(), [_season()], base=first)
    assert again['prospects'][0]['junior_draft'] == want
    assert pd.merge_prospects(first, _import(tmp_path / 'c', _skater()))['prospects'][0]['junior_draft'] == want


def test_the_template_offers_the_columns_and_an_old_file_still_imports(tmp_path):
    with open(os.path.join(pd.CSV_TEMPLATES_DIR, 'prospects.csv'), encoding='utf-8-sig', newline='') as fh:
        assert set(PICK) <= set(next(csv.reader(fh)))
    _write(tmp_path / 'prospects.csv', PROSPECT_COLS, [_skater()])
    assert 'junior_draft' not in pd.import_csv_folder(tmp_path)['prospects'][0]


@pytest.mark.parametrize('change', [{'junior_draft_league': 'XHL'}, {'junior_draft_overall': '0'},
                                    {'junior_draft_overall': ''}, {'junior_draft_year': ''}])
def test_a_bad_or_half_filled_pick_is_reported(tmp_path, change):
    with pytest.raises(ValueError, match='junior_draft_'):
        _import(tmp_path / 'a', _skater(**{**PICK, **change}))


def test_a_junior_draft_in_the_rankings_file_is_never_a_ranking(tmp_path):
    out = _import(tmp_path / 'a', _skater(), [_season()], [
        {'prospect_id': 'test-player-2009', 'source_id': 'ohl_draft_2026', 'rank': '3'},
        {'prospect_id': 'test-player-2009', 'source_id': 'some_board', 'rank': '40'}])
    p = pd.derive_features(out)['prospects'][0]
    assert p['junior_draft']['league'] == 'OHL' and p['junior_draft']['overall'] == 3
    assert [r['source_id'] for r in p['rankings']] == ['some_board']
    assert p['derived']['consensus_rank'] == 40


def test_a_pick_alone_never_becomes_a_consensus_rank():
    p = pd.derive_features(_dataset(_junior('WHL', 1)))['prospects'][0]
    assert p['derived']['consensus_rank'] is None
    assert 'consensus_rank' not in pd.canonical_to_model_player(p, p['derived'])


def test_the_leagues_are_put_on_one_scale():
    place = {lg: pm.junior_place({'junior_draft': {'league': lg, 'overall': 10}})[0]
             for lg in ('OHL', 'WHL', 'QMJHL', 'CHL_IMPORT')}
    assert 10 < place['OHL'] < place['WHL'] < place['QMJHL'] < place['CHL_IMPORT']


def test_an_earlier_pick_is_never_rated_below_a_later_one():
    got = [_rate(_junior('WHL', n)) for n in (1, 5, 20, 50, 200)] + [_rate(_player('2011-03-01'))]
    for key in ('projected_current_ovr', 'projected_peak_ovr'):
        values = [g[key] for g in got]
        assert values == sorted(values, reverse=True) and values[0] > values[-1]
    roles = [(g['potential_tier']['code'], g['potential_letter']['raw_field_value']) for g in got]
    assert roles == sorted(roles)


def test_an_nhl_ranking_wins_over_the_junior_pick():
    ranked = _rate(_player('2011-03-01', rank=30))
    assert _rate(_junior('WHL', 1, rank=30))['projected_peak_ovr'] == ranked['projected_peak_ovr']


def test_a_pick_counts_less_than_a_ranking_of_the_same_place():
    line = [_row('ohl', 30, 10, 15), _row('ohl', 50, 10, 15, season='2025-26')]
    pick = pm._pedigree({'junior_draft': {'league': 'OHL', 'year': 2026, 'overall': 1}})[0]
    assert 0 < pick < pm._pedigree({'consensus_rank': 3})[0]
    a, b = (_rate(_player('2008-03-01', line, cls=2027, **kw)) for kw in ({'rank': 3}, {}))
    assert a['projected_peak_ovr'] > b['projected_peak_ovr']


@pytest.mark.parametrize('kw', [{'rank': 12}, {'junior': 5}])
def test_a_known_player_of_17_who_missed_the_season_is_still_rated(kw):
    row = [_row('ohl', 4, 1, 1)]
    for seasons in (row, []):
        p = (_junior('OHL', kw['junior'], '2009-03-01', 2027, seasons) if 'junior' in kw
             else _player('2009-03-01', seasons, cls=2027, **kw))
        got = _rate(p)
        assert (got['status'], got['confidence']) == ('ok', 'low')
        assert got['potential_letter']['value'] in ('MED', 'LOW')


@pytest.mark.parametrize('cls', [2027, 2028, 2029, 2030])
@pytest.mark.parametrize('group', ['F', 'D', 'G'])
def test_an_unknown_league_never_gives_a_high_rating(cls, group):
    row = dict(_row('made_up_league', 40, 60, 80), sv_pct=0.99, shots_against=1000)
    got = _rate(_player(f'{cls - 18}-03-01', [row, dict(row, season='2025-26')], cls=cls, group=group))
    assert got['projected_current_ovr'] <= 66 and got['projected_peak_ovr'] <= 78
    assert got['potential_tier']['code'] >= 4


def _ladder(cls, places, seasons=()):
    return [pm.evaluate_player({'name': 'x', 'position': 'C', 'birth_date': f'{cls - 18}-03-01', 'consensus_rank': n,
                                'status': f'eligible_{cls}', 'seasons': list(seasons)}, as_of='2026-12-25')
            for n in places]


@pytest.mark.parametrize('cls,top,last', [(2027, 76, 58), (2028, 71, 55), (2029, 68, 54), (2030, 63, 53)])
def test_a_class_has_the_spread_of_the_games_own(cls, top, last):
    got = _ladder(cls, range(1, 251))
    overall = [g['projected_current_ovr'] for g in got]
    assert overall == sorted(overall, reverse=True) and (overall[0], overall[99]) == (top, last)
    roles = [(g['potential_tier']['code'], g['potential_letter']['raw_field_value']) for g in got]
    assert roles == sorted(roles)
    assert sum(r[0] == 2 for r in roles) <= 6 and roles[-1][0] == 6
    assert all(g['projected_peak_ovr'] >= g['projected_current_ovr'] for g in got)


def test_scoring_moves_a_ranked_player_a_little_and_never_past_the_top():
    def rate(points):
        return pm.evaluate_player({'name': 'x', 'position': 'C', 'birth_date': '2009-03-01', 'consensus_rank': 20,
                                   'status': 'eligible_2027', 'seasons': [
                                       {'season': '2026-27', 'league': 'OHL', 'gp': 30, 'g': 0, 'a': points}]},
                                  as_of='2026-12-25')['detail']['place']
    assert 1 <= rate(80) < rate(30) < rate(5) < 40


def test_scoring_counts_more_the_longer_ago_the_draft_was():
    def place(year, points):
        p = _player('2006-03-01', [_row('ncaa_nchc', 20, 0, points)], cls=year)
        p['status'].update(roster_status='drafted_amateur', draft={'status': 'drafted', 'year': year, 'round': 6,
                                                                   'pick': 20, 'overall': 175, 'team': 'X'})
        return _rate(p)['detail']['place']
    gain = [place(year, 2) / place(year, 24) for year in (2026, 2024)]
    assert 1 < gain[0] < gain[1]


def test_a_class_further_away_starts_lower():
    tops = [_rate(_player(f'{cls - 18}-03-01', cls=cls, rank=1))['projected_current_ovr'] for cls in range(2027, 2031)]
    assert tops == sorted(tops, reverse=True) and len(set(tops)) == 4
