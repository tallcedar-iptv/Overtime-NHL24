"""D8: the Tallcedar-native build gets the Utah update by itself; hilals and HajDEO only through the button (11.x)."""
import pathlib

import pytest

from overtime_roster.app import builds as B, setup_ctl, suite_engine
from test_setup_download import (STOCK_EXE, add_hilals, add_vram, dds_names, fresh, pin_exe, set_textures, settle,  # noqa: F401
                                 stock_hash, web)


def _roots_by_build(monkeypatch):
    """Every build plays its own game folder; the colour step records which folder it was asked for."""
    monkeypatch.setattr(setup_ctl.SetupCtl, '_utah_game_root',
                        lambda self, build=None: '/games/' + (build or self.ctl.builds.current).id)
    monkeypatch.setattr(suite_engine, 'game_facts',
                        lambda r: {'shape_ok': True, 'update_present': True, 'writable': True})
    asked = []

    def fake(self, root=None):
        asked.append(root)
        return {'state': 'applied', 'root': root, 'result': {'counts': {'nhl_game': 1}, 'dir': 'd'}}
    monkeypatch.setattr(setup_ctl.SetupCtl, '_apply_utah_colours', fake)
    return asked


@pytest.mark.colours
def test_only_the_tallcedar_native_build_is_touched_by_look_start_and_refresh(fresh, web, monkeypatch):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    hilals, hroot = add_hilals(home, ctl, textures=False)
    vram, vroot = add_vram(home, ctl)
    set_textures(vram, ())
    set_textures(hajdeo_build := ctl.builds.get('hajdeo'), ())
    asked = _roots_by_build(monkeypatch)
    for _ in range(3):
        api.setup_look()
        settle(ctl)
    ctl.parts['setup'].started()
    settle(ctl)
    api.setup_refresh()
    settle(ctl)
    api.setup_look()
    settle(ctl)
    assert dds_names(vram) == ['a.dds', 'b.dds']
    assert dds_names(hilals) == [] and dds_names(hajdeo_build) == []
    assert (hroot / 'nhl24.exe').read_bytes() == STOCK_EXE
    assert not (hroot / 'nhl24.exe.hilals-1.0.2.stock').exists()
    assert set(asked) == {'/games/' + B.VRAM}                    # never the hilals or HajDEO game
    assert ctl.prefs['setup']['utah']['builds'] == [vram.name]


def test_a_hilals_only_pc_is_never_updated_by_a_look(fresh, web, monkeypatch):
    home, hajdeo, ctl, api = fresh
    stock_hash(monkeypatch)
    pin_exe(monkeypatch, web)
    hilals, hroot = add_hilals(home, ctl, textures=False)
    assert ctl.parts['setup']._utah_need() is None
    api.setup_look()
    settle(ctl)
    assert dds_names(hilals) == [] and not ctl.busy and 'setup' not in ctl.prefs or 'utah' not in ctl.prefs.get('setup', {})


def test_the_result_keeps_added_repaired_and_unchanged_apart(fresh, web, monkeypatch):
    home, hajdeo, ctl, api = fresh
    hilals, hroot = add_hilals(home, ctl, textures=False)
    set_textures(hilals, ('a.dds',))                       # a is right, b is missing
    vram, vroot = add_vram(home, ctl)
    set_textures(vram, ('a.dds', 'b.dds'))                 # both right
    pathlib.Path(vram.user_dir, 'texture_override', 'b.dds').write_bytes(b'someone else')   # b differs: repaired
    api.setup_utah()
    settle(ctl)
    state = ctl.prefs['setup']['utah']
    assert state['added'] == ['b.dds']
    assert state['repaired'] == ['b.dds']
    assert state['unchanged'] == ['a.dds']
    assert state['backed_up'] and all(isinstance(x, str) for x in state['backed_up'])
