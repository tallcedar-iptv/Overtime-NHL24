"""A face is shown only when the game's own databases give its picture number to that player."""
import time

import pytest

from overtime_roster.app import player_faces as pf

SLOT = pf.SLOT.format


def known(**by_number):
    return {int(k[1:]): {'names': {pf.folded(n)}, 'ids': {i}} for k, (n, i) in by_number.items()}


def player(name, number, pid=1, flag=1):
    return {'id': pid, 'name': name, 'number': number, 'flag': flag}


@pytest.fixture
def pictures(monkeypatch):
    read = []

    def preview(root, index, slot, **_kw):
        read.append(slot)
        return {'png': slot.encode()}
    monkeypatch.setattr(pf.suite_texture, 'preview_png', preview)
    return read


INDEX = {'res': {SLOT(563): {}, SLOT(9857): {}}}


def test_the_games_own_player_has_a_face(pictures):
    got = pf.face('g', INDEX, known(p9857=('Connor McDavid', 7)), player('Connor  McDAVID', 9857))
    assert got == {'png': SLOT(9857).encode(), 'why': ''}
    renamed = pf.face('g', INDEX, known(p9857=('Connor McDavid', 7)), player('Connor M', 9857, pid=7))
    assert renamed['png']


def test_a_number_the_game_gives_to_somebody_else_or_nobody_is_no_face(pictures):
    celebrini = player('Macklin Celebrini', 563, pid=27896)
    for owners in (known(p563=('Shayne Corson', 5)), known()):
        assert pf.face('g', INDEX, owners, celebrini) == {'png': None, 'why': pf.NOT_HIS}
    assert not pictures                                              # the picture is not even read


def test_no_portrait_and_missing_file(pictures):
    owners = known(p563=('A B', 1))
    assert pf.face('g', INDEX, owners, player('A B', 563, flag=0))['why'] == pf.NO_PORTRAIT
    assert pf.face('g', INDEX, owners, player('A B', 5))['why'] == pf.NOT_IN_GAME
    assert not pictures


def _answer(faces, root, who):
    for _ in range(500):
        got = faces.ask(root, who)
        if got is not None:
            return got
        time.sleep(0.01)
    raise AssertionError('no answer')


def test_ask_does_not_wait_caches_and_survives_a_failed_read(monkeypatch, pictures):
    monkeypatch.setattr(pf.suite_gen4b, 'index_key', lambda root: 'k1')
    monkeypatch.setattr(pf, 'owners', lambda root, index, key: known(p9857=('Connor McDavid', 7)))
    faces = pf.Faces(lambda root: INDEX)
    who = player('Connor McDavid', 9857)
    assert faces.ask('g', who) is None                               # read by the thread
    assert _answer(faces, 'g', who)['png']
    _answer(faces, 'g', who)
    assert len(pictures) == 1
    monkeypatch.setattr(pf.suite_gen4b, 'index_key', lambda root: 'k2')      # the game files changed
    _answer(faces, 'g', who)
    assert len(pictures) == 2

    def broken(root):
        raise OSError('gone')
    assert _answer(pf.Faces(broken), 'g', who) == {'png': None, 'why': pf.UNREADABLE}
    assert pf.Faces(broken).ask('g', who, read=False) is None


def test_the_home_jersey_of_a_team_is_picked_and_the_newest_make_first():
    from overtime_roster.app import roster_jersey, suite_jerseys
    names = [f'{suite_jerseys.ROOT}elite_swedish/frolunda/{make}/{look}/jersey_{make}_frolunda_{look}_color'
             for make in ('rbk', 'adidas') for look in ('home', 'away')]
    slots = suite_jerseys.picture_slots(names)
    from types import SimpleNamespace
    teams = {700: ('Frolunda', SimpleNamespace(key='shl'))}
    assert roster_jersey.home_slot(slots, teams, 700).endswith('/adidas/home/jersey_adidas_frolunda_home_color')
    assert roster_jersey.home_slot(slots, {700: ('Nobody', SimpleNamespace(key='shl'))}, 700) == ''


def test_a_jersey_on_no_list_is_answered_by_the_key_it_was_offered_under():
    from overtime_roster.app import suite_jersey3d
    service = suite_jersey3d.Service()
    found = ('root', {}, 'slot', 'state')
    key = service.offer(found)
    assert suite_jersey3d.KEY_NAME.fullmatch(key) and service.offer(found) == key
    assert service.source_of(key) == found and service.source_of('0' * 16) is None
