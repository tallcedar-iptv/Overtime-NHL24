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


# --- photos for players who have none ------------------------------------------------------------------------------------
def rows(*who):
    """(name, year, id, number) as player_faces.people gives them."""
    return [(pf.folded(n), y, i, a, sum(m == n and z == y for m, z, _i, _a in who) == 1) for n, y, i, a in who]


CROWD = [(f'Crowd {chr(97 + n)}', 90, 100 + n, 0) for n in range(25)]           # shows how far the years are apart
PICTURES = {SLOT(n) for n in (36, 39, 73, 500)}


def roster_crowd():
    return [(i, n, y - 3, 0, 0) for n, y, i, _a in CROWD]


def test_new_players_get_their_photo_by_id_and_name_or_by_one_name_and_birth_year():
    db = rows(*CROWD, ('Cutter Gauthier', 104, 26280, 39), ('James Hagens', 106, 27899, 73), ('No Picture', 100, 9, 77))
    mine = roster_crowd() + [(26280, 'Cutter GAUTHIER', 101, 25537, 0), (56996, 'James Hagens', 103, 0, 0), (9, 'No Picture', 97, 0, 0)]
    assert pf.find_photos(mine, [db], PICTURES) == {26280: 39, 56996: 73}       # 77 is not in the game


def test_a_photo_never_goes_to_somebody_else():
    db = rows(*CROWD, ('Sebastian Aho', 97, 1, 36), ('Twin Name', 100, 2, 39), ('Twin Name', 100, 3, 73), ('Has One', 99, 4, 500))
    other_year = (50001, 'Sebastian Aho', 99, 0, 0)
    same_id = (1, 'Somebody Else', 94, 0, 0)
    twins = (50002, 'Twin Name', 97, 0, 0)
    assert pf.find_photos(roster_crowd() + [other_year, same_id, twins], [db], PICTURES) == {}
    two = [(50003, 'Has One', 96, 0, 0), (50004, 'Has One', 96, 0, 0)]
    assert pf.find_photos(roster_crowd() + two, [db], PICTURES) == {}
    taken = [(50003, 'Has One', 96, 0, 0), (7, 'Old Timer', 60, 500, 1)]
    assert pf.find_photos(roster_crowd() + taken, [db], PICTURES) == {}
    assert pf.find_photos([(4, 'Has One', 96, 12, 1)], [db], PICTURES) == {}        # a photo of his own stays


def test_the_packages_list_comes_first_and_says_whose_picture_it_is(monkeypatch, tmp_path):
    monkeypatch.setattr(pf.paths, 'app_path', lambda *p: str(tmp_path.joinpath(*p[1:])))
    game, mod = rows(('Shayne Corson', 66, 5, 39)), rows(('Macklin Celebrini', 106, 27896, 39))
    monkeypatch.setattr(pf, '_read_known', lambda *a: [game])
    state = {'package': {'manifest_sha256': 'a' * 64, 'path': 'x'}}
    monkeypatch.setattr(pf.mods_photos, 'installed', lambda root: state)
    monkeypatch.setattr(pf.mods_photos, 'databases', lambda *a, **k: [b''])
    monkeypatch.setattr(pf.paths, 'app_dir', lambda *p: str(tmp_path))
    monkeypatch.setattr(pf, 'people', lambda raw: mod)
    assert pf.trusted(pf.owners('g', {}, 'k'), 39, 5, 'Shayne Corson')               # the package is not read by itself
    assert pf.package_people('g') == [mod]
    known = pf.owners('g', {}, 'k')
    assert pf.trusted(known, 39, 27896, 'Macklin Celebrini') and not pf.trusted(known, 39, 5, 'Shayne Corson')
    monkeypatch.setattr(pf.mods_photos, 'databases', lambda *a, **k: 1 / 0)
    assert pf.owners('g', {}, 'k', lists=True) == [mod, game]                        # both from the disk now
    monkeypatch.setattr(pf.mods_photos, 'installed', lambda root: None)              # the mod was taken out
    assert pf.trusted(pf.owners('g', {}, 'k'), 39, 5, 'Shayne Corson')
