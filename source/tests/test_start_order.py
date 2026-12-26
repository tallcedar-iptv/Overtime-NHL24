"""The app starts with a remembered roster while the Utah colours are missing: the roster opens, then the colours go on."""
import threading

from overtime_roster.app import save_ctl, setup_ctl
from overtime_roster.app.controller import Busy
from overtime_roster.window import main


def _colours_missing(monkeypatch, asked, hold):
    S = setup_ctl.SetupCtl
    monkeypatch.setattr(S, '_utah_need', lambda self: {'colours': True, 'textures': False, 'exe': False})
    monkeypatch.setattr(S, '_utah_restored', lambda self: False)
    monkeypatch.setattr(S, '_auto_root', lambda self: '/game')
    monkeypatch.setattr(setup_ctl.configfile, 'blocked', lambda *a: '')

    def install(self, auto=False):
        asked.append(self.ctl.busy)
        self.ctl.job('Applying Utah Mammoth textures...', hold.wait)
    monkeypatch.setattr(S, 'install_utah', install)


def test_the_last_roster_opens_before_the_colours_go_on(monkeypatch, tmp_path):
    monkeypatch.setenv('OT24_APP_DIR', str(tmp_path))
    asked, hold = [], threading.Event()
    _colours_missing(monkeypatch, asked, hold)
    monkeypatch.setattr(save_ctl.SaveCtl, 'reopen', lambda self: self.ctl.job('Opening Roster...', hold.wait))
    _host, ctl, _api = main.build(reopen=True)
    monkeypatch.setattr(ctl.parts['setup'].game, 'running', lambda fresh=False: False)
    try:
        assert ctl.busy == 'Opening Roster...' and asked == []
    finally:
        hold.set()


def test_the_colours_start_by_themselves_without_a_roster_to_open(monkeypatch, tmp_path):
    monkeypatch.setenv('OT24_APP_DIR', str(tmp_path))
    asked, hold = [], threading.Event()
    _colours_missing(monkeypatch, asked, hold)
    monkeypatch.setattr(setup_ctl.launch.Game, 'running', lambda self, fresh=False: False)
    _host, ctl, _api = main.build(reopen=True)
    try:
        assert asked == [None] and ctl.busy
    finally:
        hold.set()


def test_a_busy_app_still_starts(monkeypatch, tmp_path):
    monkeypatch.setenv('OT24_APP_DIR', str(tmp_path))

    def busy(self):
        raise Busy('Wait for this to finish first: something')
    monkeypatch.setattr(save_ctl.SaveCtl, 'reopen', busy)
    _host, ctl, _api = main.build(reopen=True)
    assert ctl.parts and not ctl.busy
