"""Starting the app never applies the Utah update or its colours by itself, with or without a remembered roster."""
import threading

from overtime_roster.app import save_ctl, setup_ctl
from overtime_roster.app.controller import Busy
from overtime_roster.window import main


def _no_utah_jobs(monkeypatch, asked):
    def install(self, *a, **k):
        asked.append((a, k))
        return {'error': 'nothing should start by itself'}
    monkeypatch.setattr(setup_ctl.SetupCtl, 'install_utah', install)


def test_the_last_roster_opens_without_any_utah_job(monkeypatch, tmp_path):
    monkeypatch.setenv('OT24_APP_DIR', str(tmp_path))
    asked, hold = [], threading.Event()
    _no_utah_jobs(monkeypatch, asked)
    monkeypatch.setattr(save_ctl.SaveCtl, 'reopen', lambda self: self.ctl.job('Opening Roster...', hold.wait))
    _host, ctl, _api = main.build(reopen=True)
    monkeypatch.setattr(ctl.parts['setup'].game, 'running', lambda fresh=False: False)
    try:
        assert ctl.busy == 'Opening Roster...' and asked == []
    finally:
        hold.set()


def test_starting_without_a_roster_starts_no_utah_job(monkeypatch, tmp_path):
    monkeypatch.setenv('OT24_APP_DIR', str(tmp_path))
    asked = []
    _no_utah_jobs(monkeypatch, asked)
    monkeypatch.setattr(setup_ctl.launch.Game, 'running', lambda self, fresh=False: False)
    _host, ctl, _api = main.build(reopen=True)
    assert asked == [] and not ctl.busy


def test_a_busy_app_still_starts(monkeypatch, tmp_path):
    monkeypatch.setenv('OT24_APP_DIR', str(tmp_path))

    def busy(self):
        raise Busy('Wait for this to finish first: something')
    monkeypatch.setattr(save_ctl.SaveCtl, 'reopen', busy)
    _host, ctl, _api = main.build(reopen=True)
    assert ctl.parts and not ctl.busy
