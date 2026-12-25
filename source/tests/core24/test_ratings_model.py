"""The ratings model (nhl24_core/ratings_model.py) on synthetic players only.

No ratings list, no per-player rating from anywhere and no real statistics are used: every record below is made up.
The accuracy against an external rating list is checked only by the gated test at the end (OT24_CI_SNAPSHOT).
"""
import datetime

from nhl24_core import ratings_constants as K
from nhl24_core import ratings_model as M

REF = datetime.date(2026, 12, 21)
BIO = {'birth': '2000-01-01', 'height': 73, 'weight': 200}


def ahl_row(gp=40, goals=10, assists=14, shots=100, pm=2, pim=20, **extra):
    return {'games_played': gp, 'goals': goals, 'assists': assists, 'shots': shots, 'plus_minus': pm,
            'penalty_minutes': pim, **extra}


# --- AHL ------------------------------------------------------------------------------------------------------------
def test_ahl_rating_is_rough_clipped_low_confidence_and_has_no_groups():
    rec = {'role': 'F', 'pos': 'C', 'bio': BIO, 'start': 74, 'ahl': [ahl_row(), ahl_row(gp=50), None]}
    r = M.rate_ahl(rec, REF)
    assert r.tier == 'ahl' and r.confidence == 'low' and r.groups is None
    assert K.AHL_CLIP[0] <= r.ovr <= K.AHL_CLIP[1] and r.reasons
    assert M.rate_ahl(rec, REF) == r                                       # same input, same output
    for start in (30, 99):
        out = M.rate_ahl(dict(rec, start=start), REF).ovr
        assert K.AHL_CLIP[0] <= out <= K.AHL_CLIP[1]


def test_ahl_low_roster_rating_is_not_lifted_to_the_call_up_scale():
    rec = {'role': 'D', 'pos': 'D', 'bio': BIO, 'ahl': [ahl_row(), None, None]}
    deep = M.rate_ahl(dict(rec, start=58), REF).ovr
    regular = M.rate_ahl(dict(rec, start=76), REF).ovr
    assert deep <= 58 + 2.08 + 2.18 + K.AHL['skater']['lift'] + 3          # the roster rating plus a call-up's lift
    assert regular > deep + 5


def test_ahl_needs_numbers_and_enough_games():
    assert M.rate_ahl({'role': 'F', 'start': 70, 'bio': BIO}, REF).ovr is None
    assert M.rate_ahl({'role': 'F', 'start': 70, 'bio': BIO, 'ahl': [ahl_row(gp=2), None, None]}, REF).ovr is None
    assert M.rate_ahl({'role': 'X', 'ahl': [ahl_row()]}, REF).ovr is None


def test_ahl_goalie_and_missing_start():
    g = {'role': 'G', 'bio': BIO, 'start': 70, 'ahl': [{'games_played': 30, 'saves': 800, 'shots': 880}, None, None]}
    r = M.rate_ahl(g, REF)
    assert r.tier == 'ahl' and K.AHL_CLIP[0] <= r.ovr <= K.AHL_CLIP[1] and r.confidence == 'low'
    no_start = M.rate_ahl({'role': 'F', 'bio': BIO, 'ahl': [ahl_row(), None, None]}, REF)
    assert no_start.ovr is not None and no_start.confidence == 'low'
