"""A scorebug style movie stays hidden until the game has sent the teams (suite_scorehold.py)."""
import pathlib

import pytest

from overtime_roster.app import suite_scorebug as sb
from overtime_roster.app import suite_scorehold as hold

STYLES = ('espn', 'prime')


def _movie(style):
    return pathlib.Path(sb._bundled_movie_path(style)).read_bytes()


def _class(movie):
    """{method name: its instructions} of the movie's ScoreClock."""
    _header, body = sb.unpack_movie(movie)
    seen = {}

    def look(abc):
        names, methods, bodies = hold._parse(abc)
        for name, number in methods.items():
            seen[name] = [(op, names[n] if op in (hold.GETLEX, hold.SETPROPERTY, hold.GETPROPERTY, hold.FINDPROPSTRICT,
                                                    hold.FINDPROPERTY, hold.CALLPROPERTY, hold.CALLPROPVOID) else n)
                          for _at, op, n in hold._code(abc, bodies[number])]
    real, hold._change = hold._change, look
    try:
        hold._hold_body(body)
    finally:
        hold._change = real
    return seen


def _layer(on):
    return [(hold.GETLEX, '_anchor'), (hold.PUSHTRUE if on else hold.PUSHFALSE, None), (hold.SETPROPERTY, 'visible')]


@pytest.mark.parametrize('style', STYLES)
def test_the_scorebug_starts_hidden_and_the_teams_show_it(style):
    old, new = _class(_movie(style)), _class(hold.hold(_movie(style)))
    assert new[''] == old[''][:-1] + _layer(False) + old[''][-1:]
    for name in hold.SHOW_AT_END:
        assert new[name] == old[name][:-1] + _layer(True) + old[name][-1:]
    at = next(i for i, (op, _n) in enumerate(old['init']) if op == hold.RETURNVOID) + 1
    asks = [(hold.GETLOCAL_1, None), (hold.GETPROPERTY, hold.COLOUR), (hold.PUSHNULL, None), (hold.IFEQ, None)]
    assert new['init'] == old['init'][:at] + asks + _layer(True) + old['init'][at:]
    changed = {'', 'init', *hold.SHOW_AT_END}
    assert all(new[name] == old[name] for name in old if name not in changed) and set(new) == set(old)


def test_the_prime_circle_draws_its_power_play_again_after_the_turn():
    old, new = _class(_movie('prime')), _class(hold.redraw(_movie('prime')))
    assert {name for name in old if new[name] != old[name]} == {'flipMid', 'runAction', 'setFace'} and set(new) == set(old)
    at = next(i for i, (a, b) in enumerate(zip(old['flipMid'], new['flipMid'])) if a != b)
    assert old['flipMid'][at] == (hold.PUSHNULL, None) and new['flipMid'][at][0] == hold.PUSHSTRING
    assert old['flipMid'][at + 1:] == new['flipMid'][at + 1:]
    action = new['flipMid'][at]
    more = new['runAction'][len(old['runAction']) - 1:-1]
    assert new['runAction'][:len(old['runAction']) - 1] == old['runAction'][:-1]
    assert more[:3] == [(hold.GETLOCAL_1, None), action, (hold.IFNE, None)]
    calls = [op for op, _n in more]
    assert calls[-2:] == [hold.FINDPROPSTRICT, hold.CALLPROPVOID] and calls.count(hold.IFFALSE) == 1
    label = [x for x in more if x == (hold.GETLEX, '_ppLabel')]
    assert len(label) == 3                              # the old one hidden, the new one placed and shown
    face = new['setFace'][len(old['setFace']) - 1:-1]
    assert new['setFace'][:len(old['setFace']) - 1] == old['setFace'][:-1]
    assert new['setFace'][-1] == old['setFace'][-1]
    assert face[0] == (hold.GETLOCAL_1, None) and face[1][0] == hold.PUSHSTRING
    assert face[2][0] == hold.EQUALS
    fops = [op for op, _n in face]
    assert fops.count(hold.IFFALSE) == 2 and (hold.FINDPROPSTRICT, 'isPowerPlay') in face
    assert (hold.CALLPROPVOID, 'drawPP') in face
    assert [x for x in face if x == (hold.GETLEX, '_ppLabel')].count((hold.GETLEX, '_ppLabel')) == 3


def test_the_prime_circle_draws_its_power_play_again_when_the_face_shows_without_a_turn():
    old, new = _class(_movie('prime')), _class(hold.redraw(_movie('prime')))
    face_old, face_new = old['setFace'], new['setFace']
    added = face_new[:len(face_old) - 1]
    assert added == face_old[:-1]
    extra = face_new[len(face_old) - 1:-1]
    assert extra[0] == (hold.GETLOCAL_1, None) and extra[1][0] == hold.PUSHSTRING
    assert extra[2][0] == hold.EQUALS
    assert any(x == (hold.FINDPROPSTRICT, 'isPowerPlay') for x in extra)
    assert any(x == (hold.CALLPROPVOID, 'drawPP') for x in extra)


def test_every_version_of_a_movie_is_known_and_the_other_style_has_no_circle():
    first, held, turned, both, newest = hold.versions(_movie('prime'))
    assert len({sb.fingerprint(m) for m in (first, held, turned, both, newest)}) == 5
    assert hold.versions(newest) == (newest,) * 5 and hold.redraw(first) != first
    assert hold.redraw(turned) == both                     # the 0.1.36 movie is offered Write it again
    assert hold.redraw(turned) == hold.versions(first)[3] != turned
    assert hold.redraw(_movie('espn')) == _movie('espn')


@pytest.mark.parametrize('style', STYLES)
def test_a_movie_is_changed_once_and_keeps_its_settings(style):
    movie = sb.write_settings(_movie(style), 'x=200;cClock=0x112233')
    new = hold.hold(movie)
    assert new != movie and hold.hold(new) == new
    assert sb.read_settings(new) == 'x=200;cClock=0x112233'
    header, body = sb.unpack_movie(new)
    assert int.from_bytes(header[4:8], 'little') == 8 + len(body)
    assert sb.fingerprint(hold.hold(_movie(style))) == sb.fingerprint(new)


@pytest.mark.parametrize('movie', [b'', b'not a movie', b'GFX\x11' + bytes(40)])
def test_anything_else_is_given_back_unchanged(movie):
    assert hold.hold(movie) == movie


@pytest.mark.parametrize('style', STYLES)
def test_a_damaged_movie_is_given_back_unchanged(style):
    header, body = sb.unpack_movie(_movie(style))
    for cut in (len(body) // 2, len(body) - 900):
        movie = b'GFX' + header[3:] + body[:cut]
        assert hold.hold(movie) == movie
