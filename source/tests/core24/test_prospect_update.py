import pytest

from nhl24_core import players, prospect_update as pu


def test_seed_plan_loads_offline():
    plan = pu.load_plan()
    assert plan['dataset_id']
    assert len(plan['entries']) >= 100
    assert len(plan['skipped']) <= 20
    reasons = [s['reason'] for s in plan['skipped']]
    assert all(reasons)
    assert any(e['prospect'].get('draft_class_year') == 2028 for e in plan['entries'])
    assert any((e['prospect'].get('status') or {}).get('roster_status') == 'drafted_amateur' for e in plan['entries'])
    assert any((e['prospect'].get('identity') or {}).get('name') == 'Michael Hage' for e in plan['entries'])
    first = plan['entries'][0]
    assert first['result']['status'] == 'ok'
    assert 40 <= first['result']['projected_current_ovr'] <= 99
    assert first['prospect']['identity']['name']
    # Every seed prospect has zero NHL games: current overall caps in the 80s, potential stays uncapped.
    assert all(e['result']['detail']['nhl_games'] == 0 for e in plan['entries'])
    assert all(e['result']['projected_current_ovr'] <= 85 for e in plan['entries'])
    assert all(e['result']['projected_peak_ovr'] <= 94 for e in plan['entries'])
    assert 1 <= sum(e['result']['projected_peak_ovr'] >= 90 for e in plan['entries']) <= 6
    assert any(e['result']['group'] == 'G' and e['result']['projected_peak_ovr'] >= 78
               for e in plan['entries'])
    assert any(e['result']['detail'].get('zero_nhl_games_ovr_cap') == 85 for e in plan['entries'])


def test_pool_draft_class_years_fold_drafted_and_keep_2028():
    meta = {'target_year': 2027}
    drafted = {'status': {'roster_status': 'drafted_amateur'}, 'draft_class_year': 2024}
    assert pu._draft_class_year(drafted, meta) == 2027
    assert pu._draft_class_year({'status': {'roster_status': 'undrafted_amateur'}, 'draft_class_year': 2027}, meta) == 2027
    assert pu._draft_class_year({'status': {'roster_status': 'undrafted_amateur'}, 'draft_class_year': 2028}, meta) == 2028
    # Fixed game calendar: real 2027 class is the game's 2024 draft, real 2028 class is 2025.
    assert pu._game_draft_year(2027, meta) == 2024
    assert pu._game_draft_year(2028, meta) == 2025
    bio7 = pu._desired_bio({'identity': {'name': 'Test Prospect', 'birth_date': '2009-04-03'},
                            'status': {'roster_status': 'undrafted_amateur'}, 'draft_class_year': 2027},
                           {'group': 'F'}, meta)
    assert bio7['YKzW'] == 124
    bio8 = pu._desired_bio({'identity': {'name': 'Test Prospect', 'birth_date': '2010-01-02'},
                           'status': {'roster_status': 'undrafted_amateur'}, 'draft_class_year': 2028},
                          {'group': 'F'}, meta)
    assert bio8['YKzW'] == 125
    bio_drafted = pu._desired_bio({'identity': {'name': 'Test Prospect', 'birth_date': '2006-01-02'},
                                   'status': {'roster_status': 'drafted_amateur'}, 'draft_class_year': 2024},
                                  {'group': 'F'}, meta)
    assert bio_drafted['YKzW'] == 124
    assert bio7['vgWu'] == bio7['ccjU'] == bio7['tTfW'] == bio7['VrPQ'] == 0


def test_helpers():
    assert pu._game_position({'identity': {'position': 'LW/C'}}) == 'LW'
    assert pu._game_position({'identity': {'position': 'D', 'shoots': 'R'}}) == 'RD'
    assert pu._game_position({'identity': {'position': 'D', 'shoots': 'L'}}) == 'LD'
    assert pu._game_position({'identity': {'position': 'F'}}) == 'C'
    assert pu._split_name('Dean Letourneau') == ('Dean', 'Letourneau')
    assert pu._split_name('Cher') == ('Cher', 'Cher')


def test_preview_and_apply_roundtrip_real_slot(real_slot, savedata):
    import shutil
    import os
    from nhl24_core import open_slot, slots
    dst = savedata / os.path.basename(real_slot)
    shutil.copytree(real_slot, dst)
    r = open_slot(str(savedata), dst.name)
    before = r._world.tabs['ubPc'].n
    plan = pu.preview(r._world)
    assert plan['counts']['add'] >= 1 or plan['counts']['update'] >= 1
    res = pu.apply(r._world, plan)
    r._world.flush()
    assert not res['failed']
    assert len(res['added']) == plan['counts']['add']
    assert len(res['updated']) == plan['counts']['update']
    assert r._world.tabs['ubPc'].n == before + len(res['added'])
    # Franchise recomputes the overall from the attributes, so the stored one must be what they give
    assert not players.franchise_check(r._world, [*res['added'], *res['updated']])
    for w in [*res['added'], *res['updated']]:
        assert players.franchise_overall(r._world, w) == r._world.overall(w)
    # idempotent: a second preview/apply plans no changes
    again = pu.preview(r._world)
    assert again['counts']['add'] == 0 and again['counts']['update'] == 0
    assert again['counts']['same'] == len(res['added']) + len(res['updated'])
    # every new key is not on the free-agent list
    for w in res['added']:
        assert not any(k in r._world.free for k in r._world.keys_of.get(w, ()))
        assert r._world.bio(w, 'YKzW') in (124, 125, 126, 127)
        assert r._world.bio(w, 'VrPQ') == 0
        assert r._world.bio(w, 'dbBW') == 0
        # Every created prospect must have a visible team row (team-0 key-only rows are dropped from BeAGM/roster).
        assert r._world.club(w) > 0 and r._world.club_row(w) is not None


def test_the_prospects_update_never_lowers_a_stock_prospect(real_slot, savedata):
    import os
    import shutil
    from nhl24_core import open_slot
    dst = savedata / os.path.basename(real_slot)
    shutil.copytree(real_slot, dst)
    r = open_slot(str(savedata), dst.name)
    w = r._world
    plan = pu.preview(w)
    before = {c['id']: w.overall(c['id']) for c in plan['changes']
              if c['action'] == 'update' and c.get('id') is not None and 'result' in c}
    pu.apply(w, plan)
    lowered = [(w.name(i), was, w.overall(i)) for i, was in before.items() if w.overall(i) < was]
    assert not lowered, lowered


def test_made_prospects_are_lowered_again_when_board_order_changes(real_slot, savedata):
    import os
    import shutil
    from nhl24_core import open_slot
    dst = savedata / os.path.basename(real_slot)
    shutil.copytree(real_slot, dst)
    w = open_slot(str(savedata), dst.name)._world
    first = pu.apply(w, pu.preview(w))
    made = {i: w.overall(i) for i in first['added']}
    assert made
    pu.apply(w, pu.preview(w, board={'certainty': 2}))
    pu.apply(w, pu.preview(w))
    wrong = [(w.name(i), ovr, w.overall(i)) for i, ovr in made.items() if w.overall(i) != ovr]
    assert not wrong, wrong[:5]
