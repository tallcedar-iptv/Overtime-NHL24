"""Draft-board order (nhl24_core/prospect_board.py): reorders each class's own ratings, never inflates them."""
import collections
import csv
import json
import pathlib
import sys

import pytest

from nhl24_core import players, prospect_board as pb, prospect_model as pm, prospect_update as pu

TOOLS = pathlib.Path(__file__).resolve().parents[2] / 'tools'
CLASSES = (2027, 2028, 2029, 2030, 2031)


@pytest.fixture(scope='module')
def entries():
    """The model's own ratings: the order starts from them, without the draft-round bump."""
    with pytest.MonkeyPatch.context() as m:
        m.setattr(pu, 'DRAFT_BUMP', {})
        return pu.load_plan()['entries']


@pytest.fixture(autouse=True)
def no_bump(monkeypatch, request):
    if 'probe' not in request.node.name:
        monkeypatch.setattr(pu, 'DRAFT_BUMP', {})


def _multiset(es, cls, group, field=None):
    pick = field or (lambda r: pb.key_of(r))
    return collections.Counter(pick(e['result']) for e in es if pb.real_class(e) == cls and e['result']['group'] == group)


@pytest.mark.parametrize('prefer', ['place', 'consensus'])
def test_the_order_is_a_permutation_per_class_and_group(entries, prefer):
    out, log = pb.calibrate(entries, prefer=prefer)
    assert len(out) == len(entries) and log
    for cls in CLASSES:
        for group in ('F', 'D', 'G'):
            assert _multiset(out, cls, group) == _multiset(entries, cls, group)
            peak = lambda r: r['projected_peak_ovr']  # noqa: E731
            assert _multiset(out, cls, group, peak) == _multiset(entries, cls, group, peak)
    assert all(x['step'] == 'order' for x in log)


def test_the_input_is_not_changed(entries):
    before = json.dumps([e['result'] for e in entries], sort_keys=True, default=str)
    pb.calibrate(entries, certainty=pb.CERTAINTY)
    assert json.dumps([e['result'] for e in entries], sort_keys=True, default=str) == before


@pytest.mark.parametrize('key', sorted(pb.BOARD_KEYS))
def test_each_group_follows_the_real_order(entries, key):
    out, _ = pb.calibrate(entries, key=key)
    for cls in CLASSES:
        for group in ('F', 'D', 'G'):
            members = [e for e in out if pb.real_class(e) == cls and e['result']['group'] == group]
            keys = [pb.board_key(pb.key_of(e['result']), key) for e in pb.real_order(members)]
            assert keys == sorted(keys), (cls, group)     # never a worse key ahead of a better one


def test_certainty_moves_only_likelihood_one_step_for_at_most_32_per_class(entries):
    base, _ = pb.calibrate(entries)
    out, log = pb.calibrate(entries, certainty=pb.CERTAINTY)
    steps = [x for x in log if x['step'] == 'certainty']
    assert steps
    per_class = collections.Counter(x['class'] for x in steps)
    assert max(per_class.values()) <= pb.CERTAINTY
    for x in steps:
        (t0, l0, o0), (t1, l1, o1) = x['before'], x['after']
        assert t0 == t1 and o0 == o1 and l1 == l0 - 1 >= 1
    surer = {x['prospect_id'] for x in steps}
    for a, b in zip(base, out):
        ka, kb = pb.key_of(a['result']), pb.key_of(b['result'])
        if a['prospect']['prospect_id'] in surer:
            assert pb.strong_evidence(b) and kb == (ka[0], ka[1] - 1, ka[2])
            assert 0 <= b['result']['projected_peak_ovr'] - a['result']['projected_peak_ovr'] <= 2
        else:
            assert ka == kb


def test_a_rewritten_card_is_one_the_game_takes(entries):
    out, _ = pb.calibrate(entries, certainty=pb.CERTAINTY)
    for e in out:
        r = e['result']
        assert pm.overall_of(r['group'], r['groups']) == r['projected_current_ovr']
        assert r['projected_peak_ovr'] >= r['projected_current_ovr']
        assert r['potential_tier']['code'] in pm.ROLE_WORDS[r['group']]
        assert r['game_fields']['overall'] == r['projected_current_ovr']
        pu._check_codes(r)                               # what the apply engine checks before writing


def test_the_plan_option_is_off_by_default(entries):
    plain = pu.load_plan()
    assert 'board' not in plain
    assert [pb.key_of(e['result']) for e in plain['entries']] == [pb.key_of(e['result']) for e in entries]
    on = pu.load_plan(board={'certainty': 0})
    assert on['board']['key'] == pb.BOARD_KEY and on['board']['certainty'] == 0 and on['board']['log']
    assert sorted(pb.key_of(e['result']) for e in on['entries']) == sorted(pb.key_of(e['result']) for e in entries)
    assert [pb.key_of(e['result']) for e in on['entries']] != [pb.key_of(e['result']) for e in entries]
    surer = pu.load_plan(board={'certainty': pb.CERTAINTY})
    assert any(x['step'] == 'certainty' for x in surer['board']['log'])


def test_the_first_round_follows_the_public_lists_better(entries):
    out, _ = pb.calibrate(entries)
    def fit(es, key):
        ranked = [e for e in es if pb.real_class(e) == 2027 and pb.consensus(e)]
        return pb.spearman([pb.consensus(e) for e in ranked], [pb.board_key(pb.key_of(e['result']), key) for e in ranked])
    for key in pb.BOARD_KEYS:
        assert fit(out, key) > fit(entries, key)


def test_statistics():
    assert pb.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert pb.spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    assert pb.kendall_tau_b([1, 2, 3], [1, 3, 2]) == pytest.approx(1 / 3)
    assert pb._avg_ranks([5, 1, 5]) == [2.5, 1.0, 2.5]


# --- the probe ------------------------------------------------------------------------------------------------------
@pytest.fixture(scope='module')
def rows():
    """What the game gets with every option off."""
    return [r for r in pb.board_rows(pu.load_plan()['entries']) if r['class'] == 2027]


@pytest.mark.parametrize('truth', sorted(pb.BOARD_KEYS))
def test_the_probe_tells_the_two_keys_apart(rows, truth):
    hyp = next(h for h, k in pb.KEY_OF_HYPOTHESIS.items() if k == truth)
    ranks = pb.expected_ranks(rows, hyp)
    at = {r['name']: ranks[i] for i, r in enumerate(rows)}
    names = pb.probe_players(rows)
    assert set(pb.PROBE_ANCHORS) <= set(names) and len(names) == 12
    # what a player would see: positions on a board that also holds generated players (stretch + offset)
    seen = {n: 3 * at[n] + 7 for n in names}
    assert pb.verdict(rows, seen) == truth
    assert dict(pb.probe(rows, seen))[hyp] == pytest.approx(1.0)
    assert pb.decisive_pairs(rows, seen)[truth] >= 3


def test_the_probe_gives_no_answer_on_too_little(rows):
    assert pb.verdict(rows, {'Landon DuPont': 1, 'Michael Hage': 9}) is None


def _tool():
    sys.path.insert(0, str(TOOLS))
    try:
        import draft_board_probe
    finally:
        sys.path.remove(str(TOOLS))
    return draft_board_probe


def test_the_shipped_probe_sheet_is_current_and_the_tool_reads_it(tmp_path, rows, capsys):
    tool = _tool()
    fresh = tool.write_sheet(tmp_path / 'sheet.csv', rows)
    assert fresh.read_text(encoding='utf-8') == (TOOLS / 'draft_board_probe_sheet.csv').read_text(encoding='utf-8')
    with open(fresh, newline='', encoding='utf-8') as f:
        lines = list(csv.DictReader(f))
    assert [x['name'] for x in lines] == pb.probe_players(rows) and not any(x['seen_position'] for x in lines)
    assert tool.main([str(fresh)]) == 2                          # nothing filled in yet
    for column, key in (('if_tier', 'tier'), ('if_overall', 'overall')):
        filled = tmp_path / f'{key}.csv'
        with open(filled, 'w', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, tool.FIELDS)
            w.writeheader()
            for x in lines:
                w.writerow({**x, 'seen_position': str(2 * float(x[column]) + 5)})
        assert tool.check(filled, rows)['key'] == key
        assert tool.main([str(filled)]) == 0
        assert f"BOARD_KEY = '{key}'" in capsys.readouterr().out


# --- end to end on a real roster (runs where a real slot is present) --------------------------------------------------
def test_board_order_preview_and_apply_on_a_real_slot(real_slot, savedata):
    import os
    import shutil

    from nhl24_core import open_slot
    dst = savedata / os.path.basename(real_slot)
    shutil.copytree(real_slot, dst)
    r = open_slot(str(savedata), dst.name)
    plan = pu.preview(r._world, board={'certainty': pb.CERTAINTY})
    assert plan['board']['reordered'] > 0 and any('Ordered by public rankings' in n for n in plan['notes'])
    assert any('Ordered by public rankings: the model gave' in c['text'] for c in plan['changes'])
    res = pu.apply(r._world, plan)
    r._world.flush()
    assert not res['failed']
    assert not players.franchise_check(r._world, [*res['added'], *res['updated']])
    again = pu.preview(r._world, board={'certainty': pb.CERTAINTY})
    assert again['counts']['add'] == 0 and again['counts']['update'] == 0
    back = pu.preview(r._world)                                  # off again: back to the model's own values
    assert back['counts']['update'] > 0 and back['counts']['add'] == 0
