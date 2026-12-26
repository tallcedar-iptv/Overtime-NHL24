"""Install takes Overtime's own edits off only when the question said it would. Synthetic packages and fake builds only."""
from overtime_roster.app import mods_own
from test_mods_tab import app, ask_answer, do_apply_ask, do_check, do_import, view  # noqa: F401


def test_install_takes_off_nothing_the_question_did_not_name(app, monkeypatch):
    ctl, api = app['ctl'], app['api']
    do_import(app)
    do_check(app)                                       # every file is the original: no own edit is in the way
    calls = []

    def take_off(root, build_roots, say=None, since=0.0):
        calls.append(root)
        return [{'kind': 'scorebug', 'note': '', 'when': 0}]
    monkeypatch.setattr(mods_own, 'take_off', take_off)
    qid = do_apply_ask(app)
    lines = view(ctl, 'question')['lines']
    assert not any('own edits' in line for line in lines)
    ask_answer(ctl, api, qid, 'install')
    assert view(ctl)['item']['status'] == 'installed'
    assert calls == [], 'a scorebug the question never named was taken off'
