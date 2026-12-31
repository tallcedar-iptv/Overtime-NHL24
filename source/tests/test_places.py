"""Moving name and numbers of one outfit (app/suite_places.py). Made-up game files only."""
import hashlib
import shutil

import pytest

import fake_gen4b
from overtime_roster.app import paths, suite_engine, suite_gen4b, suite_jersey3d, suite_places, suite_placesread, suite_restore, suite_stamp
from overtime_roster.app.suite_common import SuiteError

FOLDER = 'content/character/skater/league/nhl/nowhere/adidas/home'
SLOT = f'{FOLDER}/jersey_adidas_nowhere_home_color'
STAMP = f'{FOLDER}/stamp_jersey_adidas_nowhere_home'
OTHER = 'content/character/skater/league/nhl/nowhere/adidas/away/stamp_jersey_adidas_nowhere_away'


def spot(n, name, ty, sx, sy):
    return (f'<hotspot enable="1.0" id="{n}" type="font" name="{name}" r="0.0000" sx="{sx:.4f}" sy="{sy:.4f}" tx="0.5000" '
            f'ty="{ty:.4f}" fcurve="0.0000" fshear="0.0000" fsx="1.0000" fsy="1.0000" ftx="0.0000" fty="0.0000"/>')


XML = ('RIFF....EBX.<?xml version="1.0"?>\r\n<hotspots><jersey>' + spot(0, 'name', 0.616, 0.22, 0.05) + spot(1, 'number_back', 0.74, 0.22, 0.18)
       + spot(2, 'number_front', 0.384, 0.06, 0.06) + '</jersey></hotspots>....EFIX').encode()

# the made-up back: one square of the sheet, upside down as the game's (a larger v is higher), 1 m of cloth over the sheet's height
BACK = {'pos': (0, 0, -0.2, 1, 0, -0.2, 0, 1, -0.2, 1, 1, -0.2), 'uv': (0, 0, 1, 0, 0, 1, 1, 1), 'idx': (0, 1, 2, 1, 3, 2)}


def make_game(tmp_path, monkeypatch, shared=False):
    stored = [suite_gen4b.ChunkBlocks.encode_blocks(XML), suite_gen4b.ChunkBlocks.encode_blocks(XML.replace(b'home', b'away'))]
    ebx = [{'name': STAMP, 'sha1': hashlib.sha1(stored[0]).digest()}, {'name': OTHER, 'sha1': hashlib.sha1(stored[1]).digest()}]
    man = fake_gen4b.manifest_bytes(ebx=ebx)
    a, b = len(man), len(man) + len(stored[0])
    second = {'patch': 1, 'catalog': 1, 'cas': 0, 'offset': a, 'size': len(stored[0])} if shared else {'patch': 1, 'catalog': 1, 'cas': 0, 'offset': b, 'size': len(stored[1])}
    toc = fake_gen4b.toc_bytes(bundles=[{'entries': [{'patch': 1, 'catalog': 1, 'cas': 0, 'offset': 0, 'size': len(man)},
                                                     {'patch': 1, 'catalog': 1, 'cas': 0, 'offset': a, 'size': len(stored[0])}, second]}])
    root = fake_gen4b.build_root(tmp_path / 'game', update=True, patch_toc=toc, patch_cas=man + stored[0] + stored[1])
    monkeypatch.setattr(suite_engine, 'game_problem', lambda *a, **k: None)
    monkeypatch.setattr(suite_placesread, 'back_parts', lambda index, slot: [BACK])
    return {'root': str(root), 'index': suite_gen4b.build_index(str(root))}


def files(game):
    import pathlib
    return {p.relative_to(game['root']).as_posix(): p.read_bytes() for p in pathlib.Path(game['root']).rglob('*') if p.is_file()}


def fresh(game):
    return {'root': game['root'], 'index': suite_gen4b.build_index(game['root'])}


def stamp_bytes(game, name=STAMP):
    g = fresh(game)
    return bytes(suite_gen4b.ChunkBlocks.decode_or_raw(suite_gen4b.read_location(g['index'], g['index']['ebx'][name]['loc'])))


def test_read_says_where_name_and_numbers_are(tmp_path, monkeypatch):
    game = make_game(tmp_path, monkeypatch)
    got = suite_places.read(game, SLOT)
    assert got['name']['ty'] == 0.616 and got['number_back']['ty'] == 0.74 and got['name']['fsx'] == 1


def test_apply_changes_only_the_asked_values_and_undo_puts_the_bytes_back(tmp_path, monkeypatch):
    game = make_game(tmp_path, monkeypatch)
    before = files(game)
    planned = suite_places.plan(game, SLOT, {'nameDown': 2, 'closer': 0.2})
    assert files(game) == before, 'planning writes nothing'
    done = suite_places.apply(game, planned)
    now = stamp_bytes(game)
    assert len(now) == len(XML) and stamp_bytes(game, OTHER) == XML.replace(b'home', b'away')
    got = suite_places.read(fresh(game), SLOT)
    # 1 m of cloth over the whole sheet: 2 cm down is 0.02 of it; on the back, down is a larger ty
    assert got['name']['ty'] == 0.636 and got['number_back']['ty'] == 0.74
    assert got['number_back']['fsx'] == 0.8 and got['name']['fsx'] == 1
    changed = [i for i, (x, y) in enumerate(zip(XML, now)) if x != y]
    assert changed and len(changed) <= 12
    suite_places.undo(game['root'], done['dir'])
    assert stamp_bytes(game) == XML


def test_applying_again_does_not_move_it_further(tmp_path, monkeypatch):
    game = make_game(tmp_path, monkeypatch)
    suite_places.apply(game, suite_places.plan(game, SLOT, {'nameDown': 2, 'closer': 0.2}))
    again = suite_places.apply(fresh(game), suite_places.plan(fresh(game), SLOT, {'nameDown': 2, 'closer': 0.2}))
    assert again == {'changed': 0, 'noop': True}
    suite_places.apply(fresh(game), suite_places.plan(fresh(game), SLOT, {'nameDown': 1}))
    got = suite_places.read(fresh(game), SLOT)
    assert got['name']['ty'] == 0.626 and got['number_back']['fsx'] == 1


def test_restore_works_after_a_newer_change_elsewhere(tmp_path, monkeypatch):
    game = make_game(tmp_path, monkeypatch)
    first = suite_places.apply(game, suite_places.plan(game, SLOT, {'nameDown': 2}))
    monkeypatch.setattr(suite_placesread, 'back_parts', lambda index, slot: [BACK])
    other = SLOT.replace('/home/', '/away/').replace('_home_', '_away_')
    suite_places.apply(fresh(game), suite_places.plan(fresh(game), other, {'nameDown': 3}))
    suite_places.undo(game['root'], first['dir'])
    assert suite_places.read(fresh(game), SLOT)['name']['ty'] == 0.616
    assert suite_places.read(fresh(game), other)['name']['ty'] == 0.646


def test_refusals(tmp_path, monkeypatch):
    game = make_game(tmp_path, monkeypatch)
    with pytest.raises(SuiteError, match='no list of places'):
        suite_places.plan(game, SLOT.replace('nowhere', 'elsewhere'), {'nameDown': 1})
    for bad in ({}, {'nameDown': 11}, {'closer': 0.5}, {'numberDown': 'x'}, {'sheet': '../a.png', 'closer': 0.1}):
        with pytest.raises(SuiteError):
            suite_places.plan(game, SLOT, bad)
    with pytest.raises(SuiteError, match='lettering'):
        suite_places.plan(game, SLOT, {'closer': 0.1, 'sheet': 'lettering-with-places.png'})
    planned = suite_places.plan(game, SLOT, {'nameDown': 1})
    monkeypatch.setattr(suite_engine, 'game_problem', lambda *a, **k: suite_engine.MSG_GAME_RUNNING)
    before = files(game)
    with pytest.raises(SuiteError, match='NHL 24 is running'):
        suite_places.apply(game, planned)
    assert files(game) == before


def test_a_file_two_outfits_share_is_refused(tmp_path, monkeypatch):
    game = make_game(tmp_path, monkeypatch, shared=True)
    with pytest.raises(SuiteError, match='shares'):
        suite_places.plan(game, SLOT, {'nameDown': 1})


def test_closer_digits_go_in_with_their_lettering_sheet_and_come_out_together(tmp_path, monkeypatch):
    game = make_game(tmp_path, monkeypatch)
    game['index'].setdefault('res', {})[f'{FOLDER}/font_adidas_nowhere_home_color'] = {}
    (tmp_path / suite_places.LETTERING).write_bytes(b'png')
    wrote, restored = [], []

    def textures(root, backups, index, replacements, **_k):
        wrote.extend(replacements)
        return {'changed': 1, 'dir': str(tmp_path / 'font-backup')}
    monkeypatch.setattr(suite_places.suite_texture, 'apply_textures', textures)
    planned = suite_places.plan(game, SLOT, {'closer': 0.2, 'sheet': suite_places.LETTERING}, folder=str(tmp_path))
    done = suite_places.apply(game, planned)
    assert wrote == [(f'{FOLDER}/font_adidas_nowhere_home_color', str(tmp_path / suite_places.LETTERING))]
    real = suite_restore.restore
    monkeypatch.setattr(suite_restore, 'restore', lambda root, name='', **k: restored.append(name) or (
        real(root, name=name, **k) if name != 'font-backup' else {'left': 0}))
    suite_places.undo(game['root'], done['dir'])
    assert restored[-1] == 'font-backup' and stamp_bytes(game) == XML


def test_places_bring_the_index_along_instead_of_reading_the_game_again(tmp_path, monkeypatch):
    game = make_game(tmp_path, monkeypatch)
    game['key'] = suite_gen4b.index_key(game['root'])
    planned = suite_places.plan(game, SLOT, {'nameDown': 2})
    built, read_again = [], suite_gen4b.build_index
    monkeypatch.setattr(suite_gen4b, 'build_index', lambda *a, **k: built.append(a) or read_again(*a, **k))
    done = suite_places.apply(game, planned)
    assert built == []
    assert done['index_key'] == suite_gen4b.index_key(game['root'])
    assert done['index'] == read_again(game['root'])
