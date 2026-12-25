"""Both ratings presets scored against the known truth of a small simulated league (tools/evaluate_presets.py)."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / 'tools'))
import evaluate_presets as ev  # noqa: E402


def test_realistic_ranks_players_at_least_as_well_as_calibrated():
    res = ev.score(7, n_forwards=90, n_defence=50)
    for metric in ('overall', 'shoot', 'puck', 'skate'):
        real = res['realistic'][('all', metric)][0]
        cal = res['calibrated'][('all', metric)][0]
        assert real >= cal - 0.02, (metric, real, cal)
    assert res['realistic'][('all', 'overall')][2] >= 120


def test_simulation_is_deterministic_for_a_seed():
    a = ev.simulate(3, 30, 15)
    b = ev.simulate(3, 30, 15)
    assert a[3] == b[3] and a[2] == b[2]


def test_spearman_handles_ties_and_order():
    assert ev.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == 1.0
    assert ev.spearman([1, 2, 3, 4], [4, 3, 2, 1]) == -1.0
    assert abs(ev.spearman([1, 1, 2, 3], [1, 2, 3, 4]) - 0.9486832980505138) < 1e-9
