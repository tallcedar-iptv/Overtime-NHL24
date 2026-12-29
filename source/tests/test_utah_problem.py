"""A failing Utah colour step from the button leaves a plain problem; looks never retry it by themselves."""
import pytest

from overtime_roster.app import setup_ctl, suite_engine, suite_gen4b, suite_oodle
from test_setup_download import add_vram, fresh, set_textures, settle, web  # noqa: F401 (fixtures)


def _game(tmp_path, monkeypatch):
    root = tmp_path / 'gameX'
    (root / 'game' / 'Data').mkdir(parents=True)
    (root / 'game' / 'eboot.bin').write_bytes(b'')
    (root / 'game-UPDATE' / 'Patch').mkdir(parents=True)
    monkeypatch.setattr(setup_ctl.SetupCtl, '_utah_game_root', lambda self, build=None: str(root))
    monkeypatch.setattr(suite_engine, 'game_facts',
                        lambda r: {'shape_ok': True, 'update_present': True, 'writable': True})
    return root


@pytest.mark.colours
def test_a_colour_step_that_raises_is_tried_once_over_four_looks(fresh, monkeypatch, tmp_path):
    home, hajdeo, ctl, api = fresh
    root = _game(tmp_path, monkeypatch)
    vram, _ = add_vram(home, ctl)
    set_textures(vram, ('a.dds', 'b.dds'))
    calls = []

    def boom(self, root=None):
        calls.append(1)
        raise RuntimeError('disk exploded')
    monkeypatch.setattr(setup_ctl.SetupCtl, '_apply_utah_colours', boom)
    api.setup_utah()
    settle(ctl)
    assert len(calls) == 1
    pref = ctl.prefs['setup']['utah_colours']
    assert pref['state'] == 'problem' and pref['problem_root'] == str(root)
    assert 'disk exploded' in pref['last_problem']
    assert ctl.status['tone'] == 'caution'              # the textures were applied; only the colours were not
    for _ in range(4):
        api.setup_look()
        settle(ctl)
    assert len(calls) == 1


@pytest.mark.colours
def test_an_unexpected_error_inside_the_colour_half_is_a_plain_problem_and_textures_stay(fresh, monkeypatch, tmp_path):
    home, hajdeo, ctl, api = fresh
    root = _game(tmp_path, monkeypatch)
    vram, _ = add_vram(home, ctl)
    set_textures(vram, ())
    monkeypatch.setattr(suite_oodle, 'available', lambda: True)
    calls = []

    def boom(*a, **k):
        calls.append(1)
        raise OSError(13, 'Access is denied')
    monkeypatch.setattr(suite_gen4b, 'load_or_build_index', boom)
    api.setup_utah()
    settle(ctl)
    assert len(calls) == 1
    pref = ctl.prefs['setup']['utah_colours']
    assert pref['state'] == 'problem' and pref['problem_root'] == str(root)
    assert ctl.prefs['setup']['utah']['textures'] == 2                  # the textures half still finished
    assert 'Access is denied' in ctl.parts['setup'].view()['utah']['colours']['problem']
    assert ctl.status['tone'] == 'caution'
    for _ in range(4):
        api.setup_look()
        settle(ctl)
    assert len(calls) == 1


@pytest.mark.colours
def test_the_problem_line_says_what_to_press_and_check_lets_one_more_attempt_run(fresh, monkeypatch, tmp_path):
    home, hajdeo, ctl, api = fresh
    root = _game(tmp_path, monkeypatch)
    vram, _ = add_vram(home, ctl)
    set_textures(vram, ('a.dds', 'b.dds'))
    monkeypatch.setattr(suite_oodle, 'available', lambda: False)
    monkeypatch.setattr(suite_oodle, 'discover', lambda *a, **k: None)
    monkeypatch.setattr(suite_oodle, 'status', lambda: {'problem': 'The Oodle library is needed.'})
    api.setup_utah()
    settle(ctl)
    line = ctl.parts['setup'].view()['utah']['colours']['problem']
    assert line.startswith('The Oodle library is needed.')
    assert line.endswith('When you have fixed this, press Apply Utah update to all builds.')
    assert 'press Apply Utah update' in ctl.status['text']
    for _ in range(3):
        api.setup_look()
        settle(ctl)
    assert ctl.parts['setup'].view()['utah']['colours']['problem'] == line
    # the player adds the DLL and presses Check: the stored problem is gone; the next press of the button tries again
    monkeypatch.setattr(suite_oodle, 'available', lambda: True)
    calls = []

    def boom(*a, **k):
        calls.append(1)
        raise OSError(13, 'Access is denied')
    monkeypatch.setattr(suite_gen4b, 'load_or_build_index', boom)
    api.setup_refresh()
    assert ctl.parts['setup'].view()['utah']['colours']['problem'] == ''
    for _ in range(3):
        api.setup_look()
        settle(ctl)
    assert len(calls) == 0
    api.setup_utah()
    settle(ctl)
    assert len(calls) == 1


@pytest.mark.colours
def test_a_problem_on_another_game_is_not_shown_next_to_applied(fresh, monkeypatch, tmp_path):
    home, hajdeo, ctl, api = fresh
    root = _game(tmp_path, monkeypatch)
    ctl.remember(setup={'utah_colours': {'applied': True, 'root': str(root), 'when': 'then', 'state': 'problem',
                                         'problem_root': str(tmp_path / 'gameB'), 'last_problem': 'Oodle missing'}})
    view = ctl.parts['setup'].view()
    assert view['utah']['colours']['applied'] is True and view['utah']['colours']['problem'] == ''
