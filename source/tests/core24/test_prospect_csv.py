"""Hand-filled CSV import: idempotent, never erases facts with blank cells, reports every bad cell at once."""
import csv
import time

import pytest

from nhl24_core import prospect_data as pd, prospect_model as pm, prospect_update

PROSPECT_COLS = ('prospect_id,name,first_name,last_name,birth_date,position,position_group,shoots,height_cm,'
                 'weight_kg,nationality,hometown,draft_class_year,roster_status,include_in_draft_pool_default,'
                 'draft_status,draft_year,draft_round,draft_pick,draft_overall,draft_team,current_team,'
                 'current_league_id,current_team_level,as_of_date,source_ids,notes').split(',')
SEASON_COLS = ('prospect_id,season,season_type,league_id,league_name,team,team_abbrev,gp,goals,assists,points,'
               'pim,plus_minus,shots,age,source_id,as_of_date,sv_pct,shots_against,goals_against,saves,gaa,'
               'minutes,wins,losses,ot_losses,shutouts').split(',')


def _write(path, cols, rows):
    with path.open('w', encoding='utf-8', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for row in rows:
            w.writerow(row)


def _skater(pid='test-player-2009', **extra):
    row = {'prospect_id': pid, 'name': 'Test Player', 'birth_date': '2009-01-02', 'position': 'C',
           'position_group': 'F', 'shoots': 'L', 'height_cm': '183', 'weight_kg': '86', 'nationality': 'CAN',
           'draft_class_year': '2027', 'roster_status': 'undrafted_amateur', 'include_in_draft_pool_default': 'true',
           'draft_status': 'not_drafted', 'current_team': 'Team X', 'current_league_id': 'ohl',
           'current_team_level': 'junior', 'as_of_date': '2026-12-23', 'source_ids': 'hand_entry'}
    row.update(extra)
    return row


def _season(pid='test-player-2009', **extra):
    row = {'prospect_id': pid, 'season': '2026-27', 'season_type': 'regular_season', 'league_id': 'ohl',
           'league_name': 'OHL', 'team': 'Team X', 'gp': '30', 'goals': '15', 'assists': '20', 'points': '35',
           'source_id': 'hand_entry', 'as_of_date': '2026-12-23'}
    row.update(extra)
    return row


def _folder(tmp_path, prospects, seasons=()):
    d = tmp_path / 'csv'
    d.mkdir(exist_ok=True)
    _write(d / 'prospects.csv', PROSPECT_COLS, prospects)
    _write(d / 'season_stats.csv', SEASON_COLS, seasons)
    return d


def test_reimport_is_idempotent(tmp_path):
    d = _folder(tmp_path, [_skater()], [_season()])
    first = pd.import_csv_folder(d)
    second = pd.import_csv_folder(d, base_dataset=first)
    third = pd.import_csv_folder(d, base_dataset=second)
    assert second == first == third
    # Before: each re-import appended another provenance entry for the same source.
    assert len(third['prospects'][0]['provenance']) == 1


def test_blank_cells_do_not_erase_existing_facts(tmp_path):
    d = _folder(tmp_path, [_skater()], [_season()])
    base = pd.import_csv_folder(d)
    update = {k: '' for k in PROSPECT_COLS}
    update.update({'prospect_id': 'test-player-2009', 'current_team': 'Team Y'})
    d2 = tmp_path / 'update'
    d2.mkdir()
    _write(d2 / 'prospects.csv', PROSPECT_COLS, [update])
    out = pd.import_csv_folder(d2, base_dataset=base)
    p = out['prospects'][0]
    assert p['status']['current_team'] == 'Team Y'
    # Before: these were overwritten with None/False/'C' by the blank cells.
    assert p['identity']['birth_date'] == '2009-01-02'
    assert p['identity']['height_cm'] == 183
    assert p['identity']['shoots'] == 'L'
    assert p['identity']['name'] == 'Test Player'
    assert p['status']['include_in_draft_pool_default'] is True
    assert p['status']['roster_status'] == 'undrafted_amateur'
    assert p['draft_class_year'] == 2027


def test_every_bad_cell_is_reported_with_file_line_and_column(tmp_path):
    d = _folder(tmp_path,
                [_skater(birth_date='2009-13-02', position_group='X'),
                 _skater('other-player-2009', height_cm='six feet', nationality='Canada')],
                [_season(gp='12a'), _season(season='2026/27'), _season('nobody-2009')])
    with pytest.raises(pd.CsvImportError) as err:
        pd.import_csv_folder(d)
    problems = err.value.problems
    text = str(err.value)
    for expected in ("prospects.csv:2: birth_date: expected a date as YYYY-MM-DD (got '2009-13-02')",
                     "prospects.csv:2: position_group: expected one of D, F, G (got 'X')",
                     "prospects.csv:3: height_cm: expected a number (got 'six feet')",
                     "prospects.csv:3: nationality: expected a 3-letter country code such as CAN (got 'Canada')",
                     "season_stats.csv:2: gp: expected a whole number (got '12a')",
                     "season_stats.csv:3: season: expected a season as YYYY-YY, e.g. 2026-27 (got '2026/27')",
                     "season_stats.csv:4: prospect_id: unknown prospect_id 'nobody-2009'"):
        assert any(p.startswith(expected) for p in problems), expected
        assert expected.split(' (got')[0] in text
    assert len(problems) == 7


def test_blank_points_cell_counts_goals_plus_assists(tmp_path):
    d = _folder(tmp_path, [_skater()], [_season(points='')])
    out = pd.import_csv_folder(d)
    assert out['prospects'][0]['seasons'][0]['points'] == 35
    derived = pd.derive_features(out)['prospects'][0]['derived']
    # Before: points became 0, so the derived NHLe was 0.0.
    assert derived['nhle_ppg_current'] == round(35 / 30 * pm.LEAGUE_FACTORS['OHL'], 4)


def test_goalie_columns_are_imported_and_rate_the_goalie(tmp_path):
    goalie = _skater('test-goalie-2009', name='Test Goalie', position='G', position_group='G')
    base_row = _season('test-goalie-2009', goals='', assists='', points='', gp='25')
    d = _folder(tmp_path, [goalie], [dict(base_row, sv_pct='93.1', shots_against='750', saves='', gaa='2.10')])
    out = pd.import_csv_folder(d)
    row = out['prospects'][0]['seasons'][0]
    assert row['sv_pct'] == 0.931 and row['shots_against'] == 750 and row['gaa'] == 2.1
    good = pm.evaluate_player(pd.canonical_to_model_player(out['prospects'][0], {'consensus_rank': 20}),
                              as_of='2026-12-23')
    assert good['detail']['sv_pct_missing'] is False
    # saves + shots give the save% when sv_pct is blank
    d2 = tmp_path / 'g2'
    d2.mkdir()
    _write(d2 / 'prospects.csv', PROSPECT_COLS, [goalie])
    _write(d2 / 'season_stats.csv', SEASON_COLS, [dict(base_row, saves='690', shots_against='750')])
    assert pd.import_csv_folder(d2)['prospects'][0]['seasons'][0]['sv_pct'] == 0.92
    # Before: the importer dropped all goalie columns, so the model saw a missing save% (league baseline).
    d3 = tmp_path / 'g3'
    d3.mkdir()
    _write(d3 / 'prospects.csv', PROSPECT_COLS, [goalie])
    _write(d3 / 'season_stats.csv', SEASON_COLS, [base_row])
    plain = pm.evaluate_player(pd.canonical_to_model_player(pd.import_csv_folder(d3)['prospects'][0],
                                                            {'consensus_rank': 20}), as_of='2026-12-23')
    assert plain['detail']['sv_pct_missing'] is True
    assert good['projected_peak_ovr'] > plain['projected_peak_ovr']


def test_explicit_name_columns(tmp_path):
    d = _folder(tmp_path, [_skater(name='Vilmer Salén Forsberg', first_name='Vilmer', last_name='Salén Forsberg')])
    ident = pd.import_csv_folder(d)['prospects'][0]['identity']
    assert (ident['first_name'], ident['last_name']) == ('Vilmer', 'Salén Forsberg')
    assert pd.name_parts(ident['name'], ident['first_name'], ident['last_name']) == ('Vilmer', 'Salén Forsberg')


def test_five_hundred_prospects_import_fast_and_idempotently(tmp_path):
    prospects = [_skater(f'bulk-player{i:03d}-2009', name=f'Bulk Player{i:03d}') for i in range(500)]
    seasons = [_season(f'bulk-player{i:03d}-2009', goals=str(i % 30), points=str(i % 30 + 20)) for i in range(500)]
    seasons += [_season(f'bulk-player{i:03d}-2009', season='2025-26', gp='60') for i in range(500)]
    d = _folder(tmp_path, prospects, seasons)
    start = time.perf_counter()
    first = pd.import_csv_folder(d)
    again = pd.import_csv_folder(d, base_dataset=first)
    elapsed = time.perf_counter() - start
    assert len(first['prospects']) == 500 and again == first
    assert all(len(p['seasons']) == 2 for p in first['prospects'])
    assert elapsed < 30


def filled_templates(folder):
    """The shipped templates with the example rows turned into a player's own rows."""
    import pathlib
    for name in pd.CSV_TEMPLATES:
        text = (pathlib.Path(pd.CSV_TEMPLATES_DIR) / name).read_text(encoding='utf-8')
        (folder / name).write_text(text.replace('example-', 'my-').replace('Example ', 'My '), encoding='utf-8')
    return folder


def test_shipped_templates_import_and_rate(tmp_path):
    from nhl24_core import prospect_update as pu
    ds = pd.import_csv_folder(filled_templates(tmp_path))
    plan = pu.load_plan(dataset=ds)
    assert sorted(e['prospect']['prospect_id'] for e in plan['entries']) == ['my-forward-2009', 'my-goalie-2009']
    goalie = next(e for e in plan['entries'] if e['prospect']['prospect_id'] == 'my-goalie-2009')
    assert goalie['result']['detail']['sv_pct_missing'] is False


def _rated(folder):
    data = pd.import_csv_folder(folder)
    result = prospect_update.load_plan(dataset=data)['entries'][0]['result']
    return data['prospects'][0]['seasons'], result


@pytest.mark.parametrize('position, group, code', [('C', 'F', 'TWF'), ('D', 'D', 'TWD')])
def test_a_season_given_as_points_alone_is_rated_on_its_points(tmp_path, position, group, code):
    """35 points in 30 games with no goals and assists was rated as a season without a point (54 against 63)."""
    rated = {}
    for name, cells in (('split', {}), ('alone', {'goals': '', 'assists': ''}),
                        ('none', {'goals': '0', 'assists': '0', 'points': '0'})):
        (tmp_path / name).mkdir()
        rated[name] = _rated(_folder(tmp_path / name, [_skater(position=position, position_group=group)],
                                     [_season(**cells)]))[1]
    for key in ('projected_current_ovr', 'projected_peak_ovr', 'potential_tier', 'potential_letter'):
        assert rated['alone'][key] == rated['split'][key], key
    assert rated['alone']['projected_current_ovr'] > rated['none']['projected_current_ovr']
    assert rated['alone']['player_type']['code'] == code


@pytest.mark.parametrize('cells', [{'goals': ''}, {'assists': ''}])
def test_one_blank_of_goals_and_assists_is_worked_out_from_the_points(tmp_path, cells):
    season = pd.import_csv_folder(_folder(tmp_path, [_skater()], [_season(**cells)]))['prospects'][0]['seasons'][0]
    assert (season['goals'], season['assists'], season['points']) == (15, 20, 35)


def test_fewer_points_than_goals_is_a_problem(tmp_path):
    with pytest.raises(pd.CsvImportError, match='season_stats.csv:2: points: is less than his goals'):
        pd.import_csv_folder(_folder(tmp_path, [_skater()], [_season(goals='20', assists='', points='15')]))


def test_points_alone_correct_a_season_without_a_split_but_never_contradict_one(tmp_path):
    split = pd.import_csv_folder(_folder(tmp_path, [_skater()], [_season()]))
    alone = pd.import_csv_folder(_folder(tmp_path, [_skater()], [_season(goals='', assists='')]))
    fix = tmp_path / 'fix'
    fix.mkdir()

    def correct(base, **cells):
        _write(fix / 'season_stats.csv', SEASON_COLS, [_season(**{'goals': '', 'assists': '', **cells})])
        return pd.import_csv_folder(fix, base_dataset=base)['prospects'][0]['seasons'][0]
    assert correct(split, points='35') == split['prospects'][0]['seasons'][0]
    with pytest.raises(pd.CsvImportError, match='goals plus assists already there'):
        correct(split, points='40')
    assert correct(alone, points='40')['points'] == 40
    for cells in ({'goals': '15', 'assists': '20'}, {'goals': '15'}, {'assists': '20'}):
        filled = correct(alone, points='', **cells)
        assert (filled['goals'], filled['assists'], filled['points']) == (15, 20, 35), cells


def test_points_alone_are_fine_for_playoffs_and_goalies(tmp_path):
    rows = [_season(), _season(season_type='playoffs', goals='', assists='', points='4')]
    seasons = pd.import_csv_folder(_folder(tmp_path, [_skater()], rows))['prospects'][0]['seasons']
    assert sorted(s['points'] for s in seasons) == [4, 35]
    (tmp_path / 'g').mkdir()
    goalie = _folder(tmp_path / 'g', [_skater(position='G', position_group='G')],
                     [_season(goals='', assists='', points='2', sv_pct='0.915')])
    assert pd.import_csv_folder(goalie)['prospects'][0]['seasons'][0]['points'] == 2
