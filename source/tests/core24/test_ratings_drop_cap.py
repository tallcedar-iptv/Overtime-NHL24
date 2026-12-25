"""Drop cap lifts the groups with the overall (centre_ice._predict_skater / _predict_goalie)."""
import nhl24_core.centre_ice as ci
from test_centre_ice_raw import _mp_row


def test_drop_cap_lifts_the_groups_with_the_overall():
    # A poor current season under a high start: the overall is held at start - drop_cap, and the groups that the
    # card attributes come from must be worth that overall too.
    cur = ci.skater_season_features(_mp_row(goals=1, xg=2.0), {'speed': 21.0, 'bursts': 5, 'shot': 80,
                                                               'avgshot': 48, 'dzone': 0.40}, None)
    groups, ovr, formula = ci._predict_skater({'role': 'F', 'gp': 40, 'start': 95, 'cur': cur, 'prev': None})
    assert ovr >= 95 - ci._MODEL['skater']['global']['drop_cap']
    assert ci.overall_of('F', groups) == ovr
    assert formula <= ovr
    lifted = ci._lift_groups('F', {g: 70 for g in ci.SKATER_GROUPS}, 80)
    assert ci.overall_of('F', lifted) == 80 and len(set(lifted.values())) == 1
    top = ci._lift_groups('F', {g: 98 for g in ci.SKATER_GROUPS}, 120)
    assert all(v == 99 for v in top.values())
