"""Patch tab: the prospects card can use your own hand-filled CSV folder on top of the bundled seed."""
import pathlib

from test_patch_roster import app, settle, web  # noqa: F401  (fixtures)

TEMPLATES = pathlib.Path(__file__).resolve().parents[1] / 'nhl24_core' / 'prospect_csv_templates'


def test_csv_folder_is_remembered_and_passed_to_the_preview(app, monkeypatch, tmp_path):
    from overtime_roster.app import prospectupdate_ctl
    ctl, api, _fake = app
    api.prospectupdate_toggle(True)
    assert ctl.host.sources['prospectupdate']()['csv_folder'] == ''
    empty = tmp_path / 'empty'
    empty.mkdir()
    assert api.prospectupdate_csv(str(empty)) == {'error': 'That folder has no prospects.csv or season_stats.csv in it.'}
    assert api.prospectupdate_csv(str(TEMPLATES)) == {'ok': True}
    assert ctl.host.sources['prospectupdate']()['csv_folder'] == str(TEMPLATES)
    seen = {}

    def fake_preview(world, csv_folder=None):
        seen['csv_folder'] = csv_folder
        return {'dataset_id': 'x', 'counts': {'add': 0, 'update': 0, 'same': 0, 'skip': 0}, 'changes': [],
                'skipped': []}
    monkeypatch.setattr(prospectupdate_ctl.timeshift, 'app_prospects_preview', fake_preview)
    assert api.prospectupdate_check() == {'ok': True}
    settle(ctl)
    assert seen['csv_folder'] == str(TEMPLATES)
    assert api.prospectupdate_csv('') == {'ok': True}
    assert ctl.host.sources['prospectupdate']()['csv_folder'] == ''


def test_bad_csv_cells_show_on_the_card(app, tmp_path):
    ctl, api, _fake = app
    api.prospectupdate_toggle(True)
    bad = tmp_path / 'bad'
    bad.mkdir()
    (bad / 'prospects.csv').write_text((TEMPLATES / 'prospects.csv').read_text(encoding='utf-8')
                                       .replace('2009-03-14', '2009-14-03'), encoding='utf-8')
    assert api.prospectupdate_csv(str(bad)) == {'ok': True}
    assert api.prospectupdate_check() == {'ok': True}
    settle(ctl)
    view = ctl.host.sources['prospectupdate']()
    assert "prospects.csv:2: birth_date: expected a date as YYYY-MM-DD (got '2009-14-03')" in view['problem']
    assert view['checked'] is False


def test_csv_prospects_join_the_seed_in_the_plan():
    from nhl24_core import prospect_update as pu
    plain = pu.load_plan()
    mine = pu.load_plan(csv_folder=TEMPLATES)
    ids = {e['prospect']['prospect_id'] for e in mine['entries']}
    assert {'example-forward-2009', 'example-goalie-2009'} <= ids
    assert len(mine['entries']) == len(plain['entries']) + 2


def test_save_templates_copies_all_four_and_never_replaces_a_file(app, tmp_path):
    _ctl, api, _fake = app
    folder = tmp_path / 'mine'
    folder.mkdir()
    assert api.prospectupdate_templates(str(folder)) == {'ok': True}
    names = {'prospects.csv', 'season_stats.csv', 'rankings.csv', 'tournaments.csv'}
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == {n: (TEMPLATES / n).read_bytes() for n in names}
    assert api.prospectupdate_csv(str(folder)) == {'ok': True}
    half = tmp_path / 'half'
    half.mkdir()
    (half / 'rankings.csv').write_text('my own numbers', encoding='utf-8')
    assert 'rankings.csv is already in that folder' in api.prospectupdate_templates(str(half))['error']
    assert [p.name for p in half.iterdir()] == ['rankings.csv']
    assert (half / 'rankings.csv').read_text(encoding='utf-8') == 'my own numbers'
    assert 'not there' in api.prospectupdate_templates(str(tmp_path / 'nope'))['error']
