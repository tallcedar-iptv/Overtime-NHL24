"""The movie saved in app data by an older Overtime must not replace a newer bundled one."""
import pathlib

import pytest

from overtime_roster.app import paths, suite_keep
from overtime_roster.app import suite_scorebug as sb
from test_suite_scorebug import _movie


@pytest.fixture
def movies(tmp_path, monkeypatch):
    monkeypatch.setenv('OT24_APP_DIR', str(tmp_path / 'app'))
    for name in sb.ENV_NAMES:
        monkeypatch.delenv(name, raising=False)
    bundled_dir = tmp_path / 'bundled'
    bundled_dir.mkdir()
    monkeypatch.setattr(sb, 'BUNDLED_STYLE_DIR', str(bundled_dir))
    new = _movie('espn', '', cfx=True, tail=b'NEW-BUNDLED')
    old = _movie('espn', '', cfx=True, tail=b'OLD-SAVED')
    (bundled_dir / 'score_clock_espn.gfx').write_bytes(new)
    saved = pathlib.Path(paths.app_path('suite', 'scorebug', 'score_clock_espn.gfx'))
    saved.parent.mkdir(parents=True)
    saved.write_bytes(old)
    return {'new': new, 'old': old, 'saved': saved, 'bundled_dir': bundled_dir}


def _bytes(res):
    return pathlib.Path(res['path']).read_bytes()


def test_the_bundled_movie_wins_over_the_saved_copy(movies):
    res = sb.source_style_movie('espn', dirs=[], env={})
    assert res['source'] == 'bundled' and _bytes(res) == movies['new']
    assert sb.template('espn', dirs=[], env={})['source'] == 'bundled'
    assert movies['saved'].read_bytes() == movies['old']          # not deleted, not rewritten


def test_the_saved_copy_serves_a_style_with_no_bundled_movie(movies):
    (movies['bundled_dir'] / 'score_clock_espn.gfx').unlink()
    res = sb.source_style_movie('espn', dirs=[], env={})
    assert res['source'] == 'cache' and _bytes(res) == movies['old']
    assert sb.template('espn', dirs=[], env={})['source'] == 'cache'


def test_a_chosen_folder_or_path_still_wins(movies, tmp_path):
    mine = _movie('espn', '', cfx=True, tail=b'MINE')
    folder = tmp_path / 'mine'
    folder.mkdir()
    (folder / 'score_clock_espn.gfx').write_bytes(mine)
    res = sb.source_style_movie('espn', style_dir=str(folder), dirs=[], env={})
    assert res['source'] == 'folder' and _bytes(res) == mine
    res = sb.source_style_movie('espn', explicit=str(folder), dirs=[], env={})
    assert _bytes(res) == mine


@pytest.mark.parametrize('kept, written', [('old', 'new'), ('mine', 'mine')])
def test_making_an_edit_again_drops_the_saved_copy_only(movies, tmp_path, monkeypatch, kept, written):
    mine = _movie('espn', '', cfx=True, tail=b'MINE')
    content = {'old': movies['old'], 'new': movies['new'], 'mine': mine}
    recipe = suite_keep.for_scorebug('espn', sb.from_settings_string('espn', ''), 'cache', content[kept])
    got = []
    monkeypatch.setattr(sb, 'apply', lambda root, index, style, settings, movie, **kw: got.append(movie))
    suite_keep.again(str(tmp_path / 'game'), recipe, get_index=lambda: None)
    assert got == [content[written]]
