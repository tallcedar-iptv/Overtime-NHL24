"""The overlay's drawing (overtime_roster/hud): the timeline maths is pure; the Windows drawing runs with nothing shown."""
import sys

import pytest

from overtime_roster import hud
from overtime_roster.hud import anim


def test_easing_is_bounded_and_hits_its_ends():
    for f in (anim.out_cubic, anim.in_cubic, anim.in_out_cubic):
        assert f(0) == 0 and f(1) == 1
    assert anim.out_back(1) == pytest.approx(1) and max(anim.out_back(k / 100) for k in range(101)) > 1   # overshoots
    assert anim.span(5, 2, 4) == 1 and anim.span(1, 2, 4) == 0 and anim.span(3, 2, 4) == .5


def test_a_line_slides_in_waits_and_leaves():
    t = anim.Toast('FPS', '60', 10.0, hold=2.0)
    assert t.shown(10.0) == 0 and t.shown(10.0 + anim.Toast.IN) == pytest.approx(1)
    assert t.shown(11.5) == 1 and not t.done(11.5)
    assert t.done(10 + anim.Toast.IN + 2.0 + anim.Toast.OUT + .01)


@pytest.mark.skipif(sys.platform != 'win32', reason='GDI+ and layered windows are Windows only')
def test_a_panel_draws_without_errors(monkeypatch):
    from overtime_roster.hud import cards, native
    monkeypatch.setattr(native, 'QUIET', True)
    surface = native.Surface(300, 60)
    try:
        surface.gfx.clear()
        surface.gfx.fill_round(0, 0, 300, 60, 6, cards.PANEL)
        font = surface.gfx.font(cards.HEAD, 20, True)
        assert cards.fit(surface.gfx, 'a long text ' * 20, font, 200).endswith('\u2026')
        surface.gfx.text('60 FPS', 10, 10, font, cards.TONE['good'])
        surface.present(0, 0)
        surface.hide()
    finally:
        surface.close()
    assert native.pump() == []


def test_the_games_window_is_found_by_its_program_name(monkeypatch):
    monkeypatch.setattr(hud, 'GAME_EXE', 'no such program.exe')
    assert hud.game_rect() is None
