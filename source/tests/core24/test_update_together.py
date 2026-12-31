"""The Patch tab's one Update button on a real roster copy: the combined roster-then-prospects edits leave the same
players as doing the two parts by hand in the same order. Skipped without OT24_TEST_SAVES; only copies are written."""
import os
import shutil

import nhl24_core as core
from nhl24_core import prospect_update, players, sources, update
from test_update import FakeWeb


def _copy(real_slot, folder):
    folder.mkdir(parents=True)
    dst = folder / os.path.basename(real_slot)
    shutil.copytree(real_slot, dst)
    return core.open_slot(str(folder), dst.name)


def _tags(world):
    return sorted(world.named())


def test_one_update_matches_the_two_parts_by_hand_player_by_player(real_slot, savedata, tmp_path, monkeypatch):
    first = _copy(real_slot, tmp_path / 'one' / 'CUSA37933')
    second = _copy(real_slot, tmp_path / 'two' / 'CUSA37933')
    fake = FakeWeb(first)
    monkeypatch.setattr(sources, '_get', fake.get)
    monkeypatch.setattr(sources.time, 'sleep', lambda s: None)
    options = dict(update.DEFAULTS)

    # The one Update button: preview the roster update, apply it on the twin copy, then plan and apply prospects.
    first.preview_update(options, refresh=True)
    before = len(first.edits())
    from overtime_roster.app import update_together
    twin, made = update_together.twin_after_roster(first)
    assert made['changed'] and made['failed'] == []
    p_plan = prospect_update.preview(twin._world, rights=True)
    assert p_plan['counts']['add'] or p_plan['counts']['update']
    p_res = prospect_update.apply(twin._world, p_plan)
    assert not p_res['failed']
    twin._world.flush()

    # By hand: apply the roster update, then preview and apply prospects on the open roster.
    second.preview_update(options, refresh=True)
    second.apply_update()
    p_hand = prospect_update.preview(second._world, rights=True)
    h_res = prospect_update.apply(second._world, p_hand)
    assert not h_res['failed']
    second._world.flush()

    w1, w2 = twin._world, second._world
    assert _tags(w1) == _tags(w2)

    def letter(world, w):
        row = world.club_row(w)
        return row['mCcl'] if row else 0

    for w in _tags(w1):
        assert (w1.club(w), w1.bio(w, 'sVRt'), letter(w1, w), w1.bio(w, 'YKzW'), w1.bio(w, 'dbBW'),
                w1.overall(w)) == (
            w2.club(w), w2.bio(w, 'sVRt'), letter(w2, w), w2.bio(w, 'YKzW'), w2.bio(w, 'dbBW'),
            w2.overall(w)), w
    assert bytes(twin._db) == bytes(second._db)
    assert not players.franchise_check(w1, list(w1.named()))
    assert made['done'] and p_res['changed'] and before == 0 and len(first.edits()) == 0 and len(twin.edits()) >= 1
