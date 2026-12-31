"""The Patch tab's one Update button: the roster update runs first, then prospects, on a twin copy of the open roster;
applying does the same edits in the same order. Each part still runs alone."""
import pathlib
from types import SimpleNamespace

import nhl24_core as core
import pytest

import fake_core
from overtime_roster.app import prospectupdate_ctl, roster_trial, rosterupdate_ctl
from test_patch_roster import Roster, app, offline, settle, view, web  # noqa: F401  (fixtures)


@pytest.fixture
def patch_app(app, monkeypatch):
    ctl, api, fake = app
    api.prospectupdate_toggle(True)
    plan = {'dataset_id': 'x', 'as_of': '2026-12-23', 'source': 'seed', 'target_year': 2027,
            'counts': {'add': 1, 'update': 0, 'same': 0, 'skip': 0},
            'changes': [{'key': 'prospect:new-2009', 'action': 'add', 'name': 'New Prospect', 'position': 'C',
                         'team': 'Saginaw', 'text': 'New: F overall 62'}], 'skipped': []}
    monkeypatch.setattr(prospectupdate_ctl.timeshift, 'app_prospects_preview', lambda world, **_k: plan)
    return ctl, api, fake, plan


def test_one_update_plans_prospects_after_the_roster_edit_on_a_copy(patch_app, monkeypatch):
    ctl, api, fake, plan = patch_app
    seen = []

    def twin(roster, skip=(), take=()):
        seen.append(('roster-on-copy', tuple(skip), tuple(take)))
        return SimpleNamespace(_world='twin-world'), {'changed': True}

    monkeypatch.setattr(rosterupdate_ctl.update_together, 'twin_after_roster', twin)
    monkeypatch.setattr(prospectupdate_ctl.timeshift, 'app_prospects_preview',
                        lambda world, **_k: seen.append(('prospects-preview', world)) or dict(plan))
    assert api.rosterupdate_check('all') == {'ok': True}
    settle(ctl)
    assert seen == [('roster-on-copy', (), ()), ('prospects-preview', 'twin-world')]
    s = view(ctl)
    assert s['together']['chosen'] == 1 and s['together']['changes'][0]['name'] == 'New Prospect'
    assert s['chosen_all'] == 10
    assert ctl.session.roster.value == 1                    # Check changed nothing


def test_one_update_applies_roster_first_then_prospects(patch_app, monkeypatch):
    ctl, api, fake, _plan = patch_app
    order = []
    monkeypatch.setattr(rosterupdate_ctl.update_together, 'twin_after_roster',
                        lambda roster, skip=(), take=(): (SimpleNamespace(_world='twin-world'), {'changed': True}))
    monkeypatch.setattr(prospectupdate_ctl.prospect_update, 'apply',
                        lambda world, p: order.append(('prospects', world)) or
                        {'added': [123], 'updated': [], 'failed': [], 'ids': [123]})
    original_edit = Roster._edit
    original_apply = Roster.apply_update

    def watched_apply(self, skip=(), take=(), progress=None):
        order.append(('roster-apply', self.value))
        return original_apply(self, skip=skip, take=take, progress=progress)

    def watched_edit(self, kind, work, hand=None):
        order.append(('prospects-edit', kind, self.value))
        return original_edit(self, kind, work, hand)

    monkeypatch.setattr(Roster, 'apply_update', watched_apply)
    monkeypatch.setattr(Roster, '_edit', watched_edit)
    assert api.rosterupdate_check('all') == {'ok': True}
    settle(ctl)
    assert api.rosterupdate_apply('all') == {'ok': True}
    settle(ctl)
    # the roster edit is made before prospects are applied, and the prospects engine sees the same open roster
    assert [x[0] for x in order] == ['roster-apply', 'prospects-edit', 'prospects']
    assert order[0][1] == 1 and order[1][2] == 10
    assert ctl.session.roster.value == 11 and ctl.session.dirty
    assert view(ctl)['together'] is None
    assert '10 changes made' in ctl.status['text'] and 'Save' in ctl.status['text']


def test_each_part_still_runs_alone(patch_app, monkeypatch):
    ctl, api, fake, _plan = patch_app
    seen = []
    monkeypatch.setattr(rosterupdate_ctl.update_together, 'twin_after_roster',
                        lambda *a, **k: seen.append('twin') or (SimpleNamespace(_world='twin'), {'changed': True}))
    monkeypatch.setattr(prospectupdate_ctl.prospect_update, 'apply',
                        lambda world, p: seen.append('prospects-apply') or
                        {'added': [123], 'updated': [], 'failed': [], 'ids': []})
    assert api.rosterupdate_check() == {'ok': True}
    settle(ctl)
    assert view(ctl)['together'] is None and seen == []
    assert api.rosterupdate_apply() == {'ok': True}
    settle(ctl)
    assert seen == [] and ctl.session.roster.value == 10
    assert api.prospectupdate_check() == {'ok': True}
    settle(ctl)
    assert view(ctl, 'prospectupdate')['checked'] is True and seen == []
    assert api.prospectupdate_apply() == {'ok': True}
    settle(ctl)
    assert seen == ['prospects-apply']
    assert ctl.host.sources['prospectupdate']()['can']['undo'] is True


def test_if_the_roster_edit_fails_prospects_are_not_applied(patch_app, monkeypatch):
    ctl, api, fake, _plan = patch_app
    seen = []
    monkeypatch.setattr(rosterupdate_ctl.update_together, 'twin_after_roster',
                        lambda *a, **k: (SimpleNamespace(_world='twin'), {'changed': True}))

    def boom(self, skip=(), take=(), progress=None):
        raise core.CoreError('The roster cannot take this update.')
    monkeypatch.setattr(Roster, 'apply_update', boom)
    monkeypatch.setattr(prospectupdate_ctl.prospect_update, 'apply',
                        lambda world, p: seen.append('prospects') or
                        {'added': [123], 'updated': [], 'failed': [], 'ids': [123]})
    assert api.rosterupdate_check('all') == {'ok': True}
    settle(ctl)
    assert api.rosterupdate_apply('all') == {'ok': True}
    settle(ctl)
    assert seen == [] and ctl.session.roster.value == 1
    assert 'cannot take' in ctl.status['text']


def test_if_the_prospects_edit_fails_the_roster_edit_is_taken_back(patch_app, monkeypatch):
    ctl, api, fake, _plan = patch_app
    monkeypatch.setattr(rosterupdate_ctl.update_together, 'twin_after_roster',
                        lambda *a, **k: (SimpleNamespace(_world='twin'), {'changed': True}))

    def boom(world, p):
        raise core.CoreError('The prospects engine could not add him.')
    monkeypatch.setattr(prospectupdate_ctl.prospect_update, 'apply', boom)
    assert api.rosterupdate_check('all') == {'ok': True}
    settle(ctl)
    before = view(ctl)
    assert before['together'] is not None and before['chosen'] == 9
    assert api.rosterupdate_apply('all') == {'ok': True}
    settle(ctl)
    s = view(ctl)
    assert 'could not add him' in ctl.status['text']
    assert ctl.session.roster.value == 1 and not ctl.session.dirty
    assert view(ctl, 'save')['edits_count'] == 0 and not ctl.session.roster.can_redo
    # the old comparison still stands, so Apply can be pressed again once the problem is gone
    assert s['plan'] is not None and s['chosen'] == 9 and s['together'] is not None
    assert s['plan']['old'] is False


def test_a_prospect_edit_that_raises_also_takes_the_roster_edit_back(patch_app, monkeypatch):
    ctl, api, fake, _plan = patch_app
    monkeypatch.setattr(rosterupdate_ctl.update_together, 'twin_after_roster',
                        lambda *a, **k: (SimpleNamespace(_world='twin'), {'changed': True}))

    def boom(world, p):
        raise RuntimeError('engine bug')
    monkeypatch.setattr(prospectupdate_ctl.prospect_update, 'apply', boom)
    assert api.rosterupdate_check('all') == {'ok': True}
    settle(ctl)
    assert api.rosterupdate_apply('all') == {'ok': True}
    settle(ctl)
    assert ctl.session.roster.value == 1 and not ctl.session.dirty
    assert view(ctl, 'save')['edits_count'] == 0 and view(ctl)['together'] is not None


def test_a_prospect_that_could_not_be_written_is_reported(patch_app, monkeypatch):
    ctl, api, fake, _plan = patch_app
    monkeypatch.setattr(rosterupdate_ctl.update_together, 'twin_after_roster',
                        lambda *a, **k: (SimpleNamespace(_world='twin'), {'changed': True}))
    monkeypatch.setattr(prospectupdate_ctl.prospect_update, 'apply',
                        lambda world, p: {'added': [123], 'updated': [], 'failed': ['New Prospect: no club room'],
                                          'ids': [123]})
    assert api.rosterupdate_check('all') == {'ok': True}
    settle(ctl)
    assert api.rosterupdate_apply('all') == {'ok': True}
    settle(ctl)
    assert 'could not be made' in ctl.status['text']


def test_choices_clear_a_combined_plan_so_it_cannot_be_applied_stale(patch_app, monkeypatch):
    ctl, api, fake, _plan = patch_app
    monkeypatch.setattr(rosterupdate_ctl.update_together, 'twin_after_roster',
                        lambda *a, **k: (SimpleNamespace(_world='twin'), {'changed': True}))
    api.rosterupdate_check('all')
    settle(ctl)
    assert view(ctl)['together'] is not None
    api.rosterupdate_club('ANA', False)
    assert view(ctl)['together'] is None
    assert api.rosterupdate_apply('all') == {'ok': True}
    settle(ctl)
    assert ctl.session.roster.value == 5            # only the roster rows still ticked; no stale prospect plan


def test_changing_a_choice_after_a_combined_check_clears_the_combined_plan(patch_app, monkeypatch, tmp_path):
    ctl, api, fake, _plan = patch_app
    monkeypatch.setattr(rosterupdate_ctl.update_together, 'twin_after_roster',
                        lambda *a, **k: (SimpleNamespace(_world='twin'), {'changed': True}))
    api.rosterupdate_check('all')
    settle(ctl)
    assert view(ctl)['together'] is not None
    # switching What to patch drops the roster comparison, so the combined prospects plan must go too
    api.rosterupdate_mode('ratings')
    assert view(ctl)['together'] is None
    assert ctl.parts['rosterupdate'].together is None
    assert api.rosterupdate_apply('all') == {'error': 'There is nothing to apply. Press Check first.'}
    assert ctl.session.roster.value == 1

    # a board option changes the prospects plan; the combined plan cannot be applied with the old one
    api.rosterupdate_mode('roster')
    api.rosterupdate_check('all')
    settle(ctl)
    assert view(ctl)['together'] is not None
    api.prospectupdate_board('order', True)
    assert view(ctl)['together'] is None and view(ctl, 'prospectupdate')['checked'] is False
    assert api.rosterupdate_apply('all') == {'ok': True}
    settle(ctl)
    assert ctl.session.roster.value == 10          # the roster update alone, never the stale prospects plan

    # a CSV folder changes the prospects plan too
    folder = tmp_path / 'mine'
    folder.mkdir()
    (folder / 'prospects.csv').write_text('name,position\n', encoding='utf-8')
    api.prospectupdate_board('order', False)
    api.rosterupdate_check('all')
    settle(ctl)
    assert view(ctl)['together'] is not None
    api.prospectupdate_csv(str(folder))
    assert view(ctl)['together'] is None


def test_bad_prospects_csv_in_a_combined_check_keeps_the_roster_plan_and_plain_words(patch_app, monkeypatch):
    ctl, api, fake, _plan = patch_app
    monkeypatch.setattr(rosterupdate_ctl.update_together, 'twin_after_roster',
                        lambda *a, **k: (SimpleNamespace(_world='twin'), {'changed': True}))

    def bad_csv(world, **_k):
        raise prospectupdate_ctl.prospect_data.CsvImportError('prospects.csv:2: name: bad')
    monkeypatch.setattr(prospectupdate_ctl.timeshift, 'app_prospects_preview', bad_csv)
    assert api.rosterupdate_check('all') == {'ok': True}
    settle(ctl)
    s = view(ctl)
    assert s['plan'] is not None and s['chosen'] == 9        # the roster plan still shows
    assert s['together'] is not None and 'prospects.csv:2: name: bad' in s['together']['problem']
    assert 'went wrong' not in s['state']['text'] and s['state']['tone'] != 'bad'
    assert 'prospects.csv:2: name: bad' not in ctl.status['text']


def test_combined_view_keeps_the_prospects_warnings_and_classes(patch_app, monkeypatch):
    ctl, api, fake, plan = patch_app
    monkeypatch.setattr(rosterupdate_ctl.update_together, 'twin_after_roster',
                        lambda *a, **k: (SimpleNamespace(_world='twin'), {'changed': True}))
    classes = [{'year': 2009, 'game_year': 2009, 'add': 1, 'update': 0, 'same': 2, 'skip': 0}]
    monkeypatch.setattr(prospectupdate_ctl, '_class_counts', lambda p, folder: classes)
    api.rosterupdate_check('all')
    settle(ctl)
    t = view(ctl)['together']
    assert t['classes'] == classes
    assert t['warnings'] and 'Drafted players' in t['warnings'][0]


def test_the_twin_roster_keeps_the_utah_display(monkeypatch):
    trial = SimpleNamespace(_world=SimpleNamespace(utah_display=False), _steps=[], _undone=[],
                            apply_update=lambda **k: {'changed': False})
    roster = SimpleNamespace(_world=SimpleNamespace(utah_display=True), _steps=[], _undone=[])
    monkeypatch.setattr(roster_trial, 'copy_of', lambda r: trial)
    twin, made = rosterupdate_ctl.update_together.twin_after_roster(roster)
    assert twin._world.utah_display is True
