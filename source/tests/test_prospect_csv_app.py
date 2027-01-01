"""Patch tab: the prospects card can use your own hand-filled CSV folder on top of the bundled seed."""
import pathlib

from test_patch_roster import app, offline, settle, web  # noqa: F401  (fixtures)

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

    def fake_preview(world, csv_folder=None, **_k):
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
    (bad / 'prospects.csv').write_text(_mine('prospects.csv').replace('2009-03-14', '2009-14-03'), encoding='utf-8')
    assert api.prospectupdate_csv(str(bad)) == {'ok': True}
    assert api.prospectupdate_check() == {'ok': True}
    settle(ctl)
    view = ctl.host.sources['prospectupdate']()
    assert "prospects.csv:2: birth_date: expected a date as YYYY-MM-DD (got '2009-14-03')" in view['problem']
    assert view['checked'] is False


def _mine(name):
    """A shipped template with the example rows turned into a player's own rows."""
    return (TEMPLATES / name).read_text(encoding='utf-8').replace('example-', 'my-').replace('Example ', 'My ')


def test_csv_prospects_join_the_seed_in_the_plan(tmp_path):
    from nhl24_core import prospect_update as pu
    for name in ('prospects.csv', 'season_stats.csv', 'rankings.csv', 'tournaments.csv'):
        (tmp_path / name).write_text(_mine(name), encoding='utf-8')
    plain = pu.load_plan()
    mine = pu.load_plan(csv_folder=tmp_path)
    ids = {e['prospect']['prospect_id'] for e in mine['entries']}
    assert {'my-forward-2009', 'my-goalie-2009'} <= ids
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


def test_the_card_lists_left_out_example_rows_and_keeps_the_help_bar_short(app, monkeypatch, tmp_path):
    from overtime_roster.app import prospectupdate_ctl
    ctl, api, _fake = app
    api.prospectupdate_toggle(True)
    assert api.prospectupdate_templates(str(tmp_path)) == {'ok': True}
    assert api.prospectupdate_csv(str(tmp_path)) == {'ok': True}
    monkeypatch.setattr(prospectupdate_ctl.timeshift, 'app_prospects_preview', lambda world, csv_folder=None, **_k: {
        'counts': {'add': 0, 'update': 0, 'same': 0, 'skip': 0}, 'changes': [], 'skipped': []})
    assert api.prospectupdate_check() == {'ok': True}
    settle(ctl)
    skipped = ctl.host.sources['prospectupdate']()['skipped']
    assert [(x['name'], x['reason']) for x in skipped] == [
        (f'Example {who}', f'prospects.csv:{line} is still the template\'s example row, so it was left out.')
        for who, line in (('Forward', 2), ('Goalie', 3))]
    monkeypatch.undo()
    monkeypatch.setattr(prospectupdate_ctl.prospect_rights, 'gather', offline)

    def fail(world, csv_folder=None, **_k):
        raise ValueError('3 problem(s) in mine:\nfirst\nsecond\nthird')
    monkeypatch.setattr(prospectupdate_ctl.timeshift, 'app_prospects_preview', fail)
    assert api.prospectupdate_check() == {'ok': True}
    settle(ctl)
    assert ctl.status['text'] == '3 problem(s) in mine: first The card lists the rest.'
    assert ctl.host.sources['prospectupdate']()['problem'].endswith('third')


def test_the_card_counts_each_draft_class_and_lists_a_skip_once(app, monkeypatch):
    from nhl24_core import prospect_update as pu
    from overtime_roster.app import prospectupdate_ctl
    ctl, api, _fake = app
    api.prospectupdate_toggle(True)
    people = [{'prospect_id': i, 'draft_class_year': c, 'status': {}} for i, c in
              (('a', 2027), ('b', 2027), ('c', 2029), ('d', 2031), ('e', 2031))]
    monkeypatch.setattr(pu, 'load_dataset_with_csv', lambda **k: {'prospects': people})
    rows = [{'key': f'prospect:{i}', 'prospect_id': i, 'action': a, 'name': i, 'reason': 'r'} for i, a in
            (('a', 'add'), ('b', 'same'), ('c', 'skip'), ('d', 'add'))]
    monkeypatch.setattr(prospectupdate_ctl.timeshift, 'app_prospects_preview', lambda world, csv_folder=None, **_k: {
        'target_year': 2027, 'game_target_year': 2024, 'changes': rows,
        'counts': {'add': 2, 'update': 0, 'same': 1, 'skip': 1},
        'skipped': [{'prospect_id': 'e', 'name': 'e', 'reason': 'no date'},
                    {'prospect_id': 'c', 'name': 'c', 'reason': 'r'}]})
    assert api.prospectupdate_check() == {'ok': True}
    settle(ctl)
    view = ctl.host.sources['prospectupdate']()
    assert [x['key'] for x in view['skipped']] == ['prospect:c', 'skip:e']
    assert view['classes'] == [
        {'year': 2027, 'game_year': 2024, 'add': 1, 'update': 0, 'same': 1, 'skip': 0},
        {'year': 2029, 'game_year': 2026, 'add': 0, 'update': 0, 'same': 0, 'skip': 1},
        {'year': 2031, 'game_year': 2028, 'add': 1, 'update': 0, 'same': 0, 'skip': 1}]


def test_the_card_does_not_say_every_prospect_is_in_when_some_were_skipped(app, monkeypatch):
    from overtime_roster.app import prospectupdate_ctl
    ctl, api, _fake = app
    api.prospectupdate_toggle(True)
    plan = {'counts': {'add': 0, 'update': 0, 'same': 5, 'skip': 2}, 'changes': [], 'skipped': []}
    monkeypatch.setattr(prospectupdate_ctl.timeshift, 'app_prospects_preview', lambda world, **k: plan)
    api.prospectupdate_check()
    settle(ctl)
    assert ctl.host.sources['prospectupdate']()['all_in'] is False
    plan['counts'] = {'add': 0, 'update': 0, 'same': 5, 'skip': 0}
    api.prospectupdate_check()
    settle(ctl)
    assert ctl.host.sources['prospectupdate']()['all_in'] is True
    js = ''.join(p.read_text(encoding='utf-8') for p in sorted((pathlib.Path(__file__).resolve().parents[1] / 'overtime_roster' / 'web' / 'js' / 'tabs').glob('patch*.js')))
    assert 'u.all_in' in js and 'every prospect is in this roster' in js
