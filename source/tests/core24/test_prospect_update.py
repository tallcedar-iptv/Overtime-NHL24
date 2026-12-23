import pytest

from nhl24_core import prospect_update as pu


def test_seed_plan_loads_offline():
    plan = pu.load_plan()
    assert plan['dataset_id']
    assert len(plan['entries']) + len(plan['skipped']) == 37
    assert len(plan['entries']) == 22  # 18 new + 4 existing stock prospects updated against 0.1.12 save
    assert len(plan['skipped']) == 15
    reasons = [s['reason'] for s in plan['skipped']]
    assert sum('birth date' in r for r in reasons) == 14
    assert sum('not in the default draft pool' in r for r in reasons) == 1
    first = plan['entries'][0]
    assert first['result']['status'] == 'ok'
    assert 40 <= first['result']['projected_current_ovr'] <= 99
    assert first['prospect']['identity']['name']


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
    # idempotent: a second preview/apply plans no changes
    again = pu.preview(r._world)
    assert again['counts']['add'] == 0 and again['counts']['update'] == 0
    assert again['counts']['same'] == len(res['added']) + len(res['updated'])
    # every new key is not on the free-agent list
    for w in res['added']:
        assert not any(k in r._world.free for k in r._world.keys_of.get(w, ()))
        assert r._world.bio(w, 'YKzW') == 127
        assert r._world.bio(w, 'VrPQ') == 0
        assert r._world.bio(w, 'dbBW') == 0
