"""Overtime's own edits and the Mods tab's Install and Revert: they come off only when the job can go on, and the player
is always told when they did. Synthetic packages and fake builds only."""
import shutil

from overtime_roster.app import mods_engine, mods_own
from test_mods_tab import GI, Usage, app, ask_answer, do_apply, do_apply_ask, do_check, do_import, do_revert_ask  # noqa: F401
from test_mods_tab import view

LOGO = [{'kind': 'centerice', 'note': '', 'when': 0}]


def _check_named_own(ctl):
    """The check found the package's files original under Overtime's own edits and named them."""
    ctl.parts['mods'].check_result['own'] = ['a centre ice logo']


def _fake_take_off(calls):
    def take_off(root, build_roots, say=None, since=0.0):
        calls.append(since)
        return list(LOGO)
    return take_off


def test_install_refused_for_disk_space_leaves_own_edits_on(app, monkeypatch):
    ctl, api = app['ctl'], app['api']
    do_import(app)
    do_check(app)
    _check_named_own(ctl)
    calls = []
    monkeypatch.setattr(mods_own, 'take_off', _fake_take_off(calls))
    qid = do_apply_ask(app)
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(1024))     # the disk filled after the question
    ask_answer(ctl, api, qid, 'install')
    assert 'Not enough disk space' in ctl.status['text']
    assert calls == []                      # nothing could be installed, so nothing of Overtime's was taken off


def test_revert_stopped_after_own_edits_came_off_says_so(app, monkeypatch):
    ctl, api = app['ctl'], app['api']
    do_import(app)
    do_check(app)
    do_apply(app)
    calls = []
    monkeypatch.setattr(mods_own, 'take_off', _fake_take_off(calls))
    real_hash = mods_engine.hash_file
    armed = {'once': True}

    def cancel_on_hash(path, progress=None, cancelled=None):
        if armed['once']:
            armed['once'] = False
            ctl.parts['mods']._stop.set()
        return real_hash(path, progress, cancelled)
    monkeypatch.setattr(mods_engine, 'hash_file', cancel_on_hash)
    qid = do_revert_ask(app)
    ask_answer(ctl, api, qid, 'revert')
    assert calls
    assert 'centre ice logo' in ctl.status['text'], ctl.status['text']


def test_revert_question_names_own_edits_that_will_come_off(app, monkeypatch):
    ctl = app['ctl']
    do_import(app)
    do_check(app)
    do_apply(app)
    monkeypatch.setattr(mods_own, 'look', lambda root, since=0.0: {'entries': list(LOGO), 'tocs': {}, 'cas': {}})
    do_revert_ask(app)
    q = view(ctl, 'question')
    assert any('centre ice logo' in line for line in q['lines']), q['lines']


def test_install_done_names_own_edits_that_came_off(app, monkeypatch):
    ctl = app['ctl']
    do_import(app)
    do_check(app)
    _check_named_own(ctl)
    monkeypatch.setattr(mods_own, 'take_off', _fake_take_off([]))
    do_apply(app)
    assert 'centre ice logo' in ctl.status['text'], ctl.status['text']
