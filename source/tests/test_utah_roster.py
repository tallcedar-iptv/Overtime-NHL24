"""Utah colours in an open custom roster: one undoable edit, never saved or applied by itself."""
import os
import pathlib
import shutil

import pytest

from nhl24_core import open_slot
from overtime_roster.app import utah_colours
from test_roster_tab import App, SAVES, real

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _slot_copy(tmp_path):
    dst = tmp_path / 'CUSA37933' / 'RosterCustom0'
    if not os.path.isfile(os.path.join(SAVES, 'RosterCustom0', 'DATA')):
        pytest.skip('OT24_TEST_SAVES is not set')
    shutil.copytree(os.path.join(SAVES, 'RosterCustom0'), dst)
    return dst


def test_utah_colours_in_the_open_roster_are_one_undoable_edit(tmp_path):
    dst = _slot_copy(tmp_path)
    r = open_slot(str(dst.parent), dst.name)
    disk = (dst / 'DATA').read_bytes()
    before = bytes(r._db)
    edits = utah_colours.load_savedata_patch()
    assert utah_colours.plan_db(before, edits, count_only=True)[1] > 0
    out = utah_colours.apply_to_roster(r)
    assert out['changed'] and out['changed_cells'] > 0 and len(r.edits()) == 1
    assert utah_colours.plan_db(bytes(r._db), edits, count_only=True)[1] == 0
    assert (dst / 'DATA').read_bytes() == disk                    # not saved by the edit
    assert not utah_colours.apply_to_roster(r)['changed']         # already applied: nothing more
    r.undo()
    assert bytes(r._db) == before and not r.edits() and not r.dirty
    assert utah_colours.plan_db(bytes(r._db), edits, count_only=True)[1] > 0


@pytest.fixture
def app(two_builds, monkeypatch):
    from nhl24_core import slots
    monkeypatch.setattr(slots, 'game_running', lambda: False)
    savedata = two_builds[0] / 'user' / 'home' / '1000' / 'savedata' / 'CUSA37933'
    if not os.path.isfile(os.path.join(SAVES, 'RosterCustom0', 'DATA')):
        pytest.skip('OT24_TEST_SAVES is not set')
    shutil.copytree(os.path.join(SAVES, 'RosterCustom0'), savedata / 'RosterCustom0')
    return App(savedata)


@real
def test_the_roster_tab_offers_it_and_undo_takes_it_back(app):
    disk = (app.savedata / 'RosterCustom0' / 'DATA').read_bytes()
    before = app.bytes()
    assert app.edits == 0 and app.view('roster')['edited'] == []
    out = app.api.roster_utah_colours()
    app.settle()
    assert out['changed'] and app.edits == 1 and app.bytes() != before
    assert (app.savedata / 'RosterCustom0' / 'DATA').read_bytes() == disk     # Save is still the player's
    app.api.edits_undo()
    app.settle()
    assert app.bytes() == before and app.edits == 0
    js = (ROOT / 'overtime_roster' / 'web' / 'js' / 'tabs' / 'roster.js').read_text(encoding='utf-8')
    assert "call('roster_utah_colours')" in js and 'Utah colours' in js


@real
def test_a_colour_conflict_on_the_roster_is_shown_plainly(app, monkeypatch):
    from overtime_roster.app import utah_colours
    from overtime_roster.app.suite_common import SuiteError
    def conflict(_roster):
        raise SuiteError('Utah team colours: row 22 has a value Overtime does not expect. Nothing was changed.',
                         'utah_colours_conflict')
    monkeypatch.setattr(utah_colours, 'apply_to_roster', conflict)
    out = app.api.roster_utah_colours()
    app.settle()
    assert 'does not expect' in out['error'] and 'does not expect' in app.ctl.status['text']
    assert app.edits == 0
