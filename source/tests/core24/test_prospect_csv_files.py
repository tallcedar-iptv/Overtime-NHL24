"""The CSV folder against what people actually save: Excel exports, locked and wrong files, typos and the templates'
own example rows. Every refusal names the file, and the line and column when there is one."""
import pathlib
import shutil

import pytest

from nhl24_core import prospect_data as pd

TEMPLATES = pathlib.Path(pd.CSV_TEMPLATES_DIR)
HEAD = 'prospect_id,name,birth_date,position,nationality,hometown\n'
ROW = 'zoe-test-2009,Zoë Bérubé,2009-03-14,C,CAN,Trois-Rivières\n'
STATS = 'prospect_id,season,league_id,team,gp,goals,assists,points\n'


def _folder(tmp_path, **files):
    d = tmp_path / f'csv{len(list(tmp_path.iterdir()))}'
    d.mkdir()
    for name, body in files.items():
        (d / f'{name}.csv').write_bytes(body if isinstance(body, bytes) else body.encode('utf-8'))
    return d


def _problems(tmp_path, base=None, **files):
    with pytest.raises(pd.CsvImportError) as err:
        pd.import_csv_folder(_folder(tmp_path, **files), base_dataset=base)
    return err.value.problems


def _one(out, pid='zoe-test-2009'):
    return next(p for p in out['prospects'] if p['prospect_id'] == pid)


@pytest.mark.parametrize('body', [
    ('\ufeff' + HEAD + ROW).encode('utf-8'),
    (HEAD + ROW).encode('cp1252'),
    (HEAD + ROW).encode('utf-16'),
    (HEAD + ROW).replace(',', '\t').encode('utf-16'),
    (HEAD + ROW).replace(',', ';').encode('cp1252'),
    ('sep=;\n' + (HEAD + ROW).replace(',', ';')).encode('utf-8'),
    (HEAD.replace('prospect_id,name,birth_date', 'Prospect_ID, Name ,Birth Date') + ROW).encode('utf-8'),
    (HEAD + ROW + ',,,,,\n;;;\n\n').replace(';;;', ',,,').encode('utf-8'),
    (HEAD.strip() + ',my notes,,\n' + ROW.strip() + ',watch him,,\n').encode('utf-8'),
])
def test_excel_exports_read_the_same(tmp_path, body):
    ident = _one(pd.import_csv_folder(_folder(tmp_path, prospects=body)))['identity']
    assert (ident['name'], ident['birth_date']) == ('Zoë Bérubé', '2009-03-14')


def test_semicolon_files_may_use_decimal_commas(tmp_path):
    d = _folder(tmp_path, prospects='prospect_id;name;height_cm;weight_kg\nzoe-test-2009;Zoe;183,5;80\n')
    assert _one(pd.import_csv_folder(d))['identity']['height_cm'] == 183.5


@pytest.mark.parametrize('typed,want', [('3/14/2009', '2009-03-14'), ('14/3/2009', '2009-03-14'),
                                        ('14.03.2009', '2009-03-14'), ('2009/03/14', '2009-03-14')])
def test_excel_date_formats(tmp_path, typed, want):
    d = _folder(tmp_path, prospects=HEAD + f'zoe-test-2009,Zoe,{typed},C,CAN,x\n')
    assert _one(pd.import_csv_folder(d))['identity']['birth_date'] == want


def test_an_ambiguous_date_follows_the_rest_of_the_file_or_is_refused(tmp_path):
    alone = _problems(tmp_path, prospects=HEAD + 'zoe-test-2009,Zoe,3/4/2009,C,CAN,x\n')
    assert alone == ["prospects.csv:2: birth_date: could be day/month or month/day; write it as YYYY-MM-DD "
                     "(got '3/4/2009')"]
    d = _folder(tmp_path, prospects=HEAD + 'zoe-test-2009,Zoe,3/4/2009,C,CAN,x\nb-c-2009,B,3/14/2009,C,CAN,x\n')
    assert _one(pd.import_csv_folder(d))['identity']['birth_date'] == '2009-03-04'
    mixed = _problems(tmp_path, prospects=HEAD + 'zoe-test-2009,Zoe,3/4/2009,C,CAN,x\n'
                                                 'b-c-2009,B,3/14/2009,C,CAN,x\nd-e-2009,D,14/3/2009,C,CAN,x\n')
    assert len(mixed) == 1 and mixed[0].startswith('prospects.csv:2: birth_date:')


@pytest.mark.parametrize('body,say', [
    (b'PK\x03\x04\x14\x00' + bytes(range(200)), 'prospects.csv: this is an Excel workbook'),
    (bytes(range(256)) * 4, 'prospects.csv: this is not a text file'),
    (b'x' * (pd.CSV_MAX_BYTES + 1), 'prospects.csv: larger than 5 MB'),
    (b'name,birth_date\nZoe,2009-03-14\n', 'prospects.csv:1: prospect_id: this column is missing'),
    (b'zoe-test-2009,Zoe,2009-03-14\n', 'prospects.csv:1: prospect_id: this column is missing'),
    ((HEAD + 'zoe-test-2009,"Zoe,2009-03-14,C,CAN,x\n' + ROW).encode(), 'prospects.csv:2:'),
    ((HEAD + 'zoe-test-2009,"' + 'x' * 200000 + '",2009-03-14,C,CAN,x\n').encode(), 'prospects.csv:2:'),
    ((HEAD + 'zoe-test-2009,Zoe,2009-03-14,C,CAN,Kitchener, ON\n').encode(), 'prospects.csv:2: more cells than'),
    (b'prospect_id,name,birthdate\nzoe-test-2009,Zoe,2009-03-14\n',
     'prospects.csv:1: birthdate: not a column of this file; did you mean birth_date?'),
    (b'prospect_id,name,name\n', 'prospects.csv:1: name: this column is there twice'),
])
def test_broken_files_are_named_plainly(tmp_path, body, say):
    assert _problems(tmp_path, prospects=body)[0].startswith(say)


def test_a_file_that_cannot_be_opened(tmp_path, monkeypatch):
    d = _folder(tmp_path, prospects=HEAD + ROW)
    base = pd.load_dataset()

    def locked(self, *a, **k):
        raise PermissionError(13, 'Permission denied', str(self))
    monkeypatch.setattr(pathlib.Path, 'open', locked)
    with pytest.raises(pd.CsvImportError, match='prospects.csv: could not be read. Close it in Excel'):
        pd.import_csv_folder(d, base_dataset=base)


def test_a_missing_or_empty_folder_is_not_silently_nothing(tmp_path):
    with pytest.raises(pd.CsvImportError, match='is not there'):
        pd.import_csv_folder(tmp_path / 'gone', base_dataset=pd.load_dataset())
    with pytest.raises(pd.CsvImportError, match='none of prospects.csv'):
        pd.import_csv_folder(tmp_path, base_dataset=pd.load_dataset())
    (tmp_path / 'season_stats.xlsx').write_bytes(b'PK')
    with pytest.raises(pd.CsvImportError, match='season_stats.xlsx: save it as CSV'):
        pd.import_csv_folder(tmp_path, base_dataset=pd.load_dataset())


def test_bad_values_are_cell_errors_not_schema_paths(tmp_path):
    cols = ('prospect_id,name,birth_date,position,height_cm,weight_kg,draft_class_year,roster_status,'
            'current_team_level,draft_status,draft_round,draft_team,include_in_draft_pool_default\n')
    got = _problems(tmp_path, prospects=cols + 'Zoe Test,Zoe,1809-03-14,Center,6,900,27,amateur,CHL,no,99,'
                                               'TORONTO LEAFS,maybe\n')
    columns = [g.split(': ')[1] for g in got]
    assert all(g.startswith('prospects.csv:2: ') for g in got), got
    assert sorted(columns) == sorted(cols.strip().split(',')[:1] + cols.strip().split(',')[2:])


def test_stats_rows_say_what_is_missing(tmp_path):
    got = _problems(tmp_path, prospects=HEAD + ROW,
                    season_stats='prospect_id,season,season_type,league_id,team,gp,goals,assists,points\n'
                                 'zoe-test-2009,26-Jan,,ohl,K,3,1,1,2\n'
                                 'zoe-test-2009,2026-28,,ohl,K,3,1,1,2\n'
                                 'zoe-test-2009,2026-27,Regular,ohl,K,3,1,1,2\n'
                                 'zoe-test-2009,2023-24,,ohl,,3,1,1,2\n'
                                 'zoe-test-2009,2025-26,,ohl,K,,1,1,2\n'
                                 'zoe-test-2009,2024-25,,ohl,K,3,1,1,5\n',
                    rankings='prospect_id,source_id,rank\nzoe-test-2009,,4\n')
    assert [g.split(' (got')[0].split(': ', 2)[:2] for g in got] == [
        ['season_stats.csv:2', 'season'], ['season_stats.csv:3', 'season'], ['season_stats.csv:4', 'season_type'],
        ['season_stats.csv:5', 'team'], ['season_stats.csv:6', 'gp'], ['season_stats.csv:7', 'points'],
        ['rankings.csv:2', 'source_id']]


def test_a_repeated_id_or_row_is_refused(tmp_path):
    got = _problems(tmp_path, prospects=HEAD + ROW + 'zoe-test-2009,Other Two,2008-01-01,D,SWE,y\n',
                    season_stats=STATS + 'zoe-test-2009,2026-27,ohl,K,3,1,1,2\nzoe-test-2009,2026-27,OHL,K,30,10,1,11\n')
    assert got == ["prospects.csv:3: prospect_id: already on line 2 (got 'zoe-test-2009')",
                   "season_stats.csv:3: season: this player, season, league and team is already on line 2 "
                   "(got '2026-27')"]


def test_a_new_player_needs_a_name_but_no_source(tmp_path):
    assert _problems(tmp_path, prospects='prospect_id,birth_date\nzoe-test-2009,2009-03-14\n') == [
        'prospects.csv:2: name: missing; a new player needs one']
    goalie = _one(pd.import_csv_folder(_folder(tmp_path, prospects='prospect_id,name,position\nzoe-test-2009,Zoe,G\n'),
                                       base_dataset=pd.load_dataset()))
    assert goalie['identity']['position_group'] == 'G' and goalie['provenance'][0]['source_id'] == 'hand_entry'


def test_a_partial_stats_row_keeps_the_rest_of_the_bundled_one(tmp_path):
    base = pd.load_dataset()
    p = next(p for p in base['prospects'] if p['identity']['position_group'] != 'G'
             and sum(r['season'] == '2026-27' for r in p['seasons']) == 1)
    old = next(r for r in p['seasons'] if r['season'] == '2026-27')
    short = old['team'].split()[0]
    d = _folder(tmp_path, season_stats='prospect_id,season,league_id,team,gp,goals\n'
                                       f"{p['prospect_id']},2026-27,{old['league_id'].upper()},{short},,99\n")
    got = _one(pd.import_csv_folder(d, base_dataset=base), p['prospect_id'])['seasons']
    assert len(got) == len(p['seasons'])                   # corrected, not counted a second time
    new = next(r for r in got if r['season'] == '2026-27')
    assert (new['gp'], new['goals'], new['assists']) == (old['gp'], 99, old['assists'])
    assert new['points'] == 99 + old['assists']


def test_the_untouched_example_rows_never_reach_the_dataset(tmp_path):
    base = pd.load_dataset()
    d = tmp_path / 'saved'
    d.mkdir()
    pd.save_csv_templates(d)
    out = pd.import_csv_folder(d, base_dataset=base)
    assert out['prospects'] == sorted(base['prospects'], key=lambda p: p['prospect_id'])
    assert pd.template_example_rows(d) == ['prospects.csv:2 (Example Forward)', 'prospects.csv:3 (Example Goalie)']
    with (d / 'prospects.csv').open('a', encoding='utf-8') as f:
        f.write('zoe-test-2009,Zoe Test,,,2009-03-14,,C,F\n')
    assert _one(pd.import_csv_folder(d, base_dataset=base))['identity']['name'] == 'Zoe Test'


def test_a_half_edited_example_row_is_refused(tmp_path):
    body = (TEMPLATES / 'prospects.csv').read_text(encoding='utf-8')
    named = _problems(tmp_path, prospects=body.replace('Example Forward,', 'Zoe Test,'))
    assert named[0].startswith("prospects.csv:2: prospect_id: still the example row's id")
    ided = _problems(tmp_path, prospects=body.replace('example-goalie-2009', 'zoe-test-2009'))
    assert ided[0].startswith("prospects.csv:3: name: still the example row's name")
