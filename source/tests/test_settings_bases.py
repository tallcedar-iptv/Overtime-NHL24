"""settings.json stays small: the rating bases live in rosterupdate/bases.json; writes happen outside ctl.lock."""
import json
import os
import threading

import pytest

from overtime_roster.app import paths, settings
from overtime_roster.window import main as app_main

BIG = {'b/Slot1': {str(i): {'start': 70, 'prior_g': {'a': 1}, 'written': 72, 'league': 'NHL'} for i in range(3000)}}



def settings_file():
    return paths.app_dir(settings.FILE)


def test_old_settings_bases_move_to_their_own_file_and_survive_a_restart(two_builds):
    settings.save({'rosterupdate': {'mode': 'roster', 'options': {}, 'bases': BIG, 'version': 2}, 'x': 1})
    ctl = app_main.build(reopen=False)[1]
    ctl.flush_prefs()
    on_disk = json.load(open(settings_file(), encoding='utf-8'))
    assert 'bases' not in on_disk['rosterupdate'] and on_disk['x'] == 1
    assert os.path.getsize(settings_file()) < 20_000
    bases_file = paths.app_path('rosterupdate', 'bases.json')
    assert json.load(open(bases_file, encoding='utf-8')) == BIG
    # second start: nothing to migrate, bases still read from the file
    ctl2 = app_main.build(reopen=False)[1]
    ctl2.flush_prefs()
    assert ctl2.parts['rosterupdate']._all_bases() == BIG
    assert 'bases' not in ctl2.prefs['rosterupdate']


def test_a_failed_bases_write_keeps_them_in_settings(two_builds, monkeypatch):
    settings.save({'rosterupdate': {'mode': 'roster', 'bases': BIG, 'version': 2}})
    real = settings.save_text
    monkeypatch.setattr(settings, 'save_text', lambda text, path=None: False if path else real(text, path))
    ctl = app_main.build(reopen=False)[1]
    assert ctl.prefs['rosterupdate']['bases'] == BIG


def test_bases_are_keyed_by_build_and_slot_so_a_copied_slot_loses_its_anchors(two_builds):
    ctl = app_main.build(reopen=False)[1]
    part = ctl.parts['rosterupdate']
    s1 = type('S', (), {'build_id': 'hilals', 'slot': 'RosterCustom0'})()
    s2 = type('S', (), {'build_id': 'hilals', 'slot': 'RosterCustom1'})()
    part._keep_bases(s1, [{'status': 'change', 'id': 5, 'overall': 70, 'new_overall': 72, 'groups': {}, 'league': 'NHL'}])
    assert part._bases(s1)['5']['start'] == 70
    assert part._bases(s2) == {}                      # a copy saved to another slot starts without anchors


def test_a_pref_change_writes_compact_json_and_the_newer_value_wins(two_builds):
    ctl = app_main.build(reopen=False)[1]
    ctl.remember(a=1)
    text = open(settings_file(), encoding='utf-8').read()
    assert '\n' not in text and ', ' not in text
    # an older snapshot arriving late must not replace a newer one
    ctl.remember(a=2)
    ctl._write_prefs(ctl._prefs_n - 1, '{"a":1}')
    assert json.load(open(settings_file(), encoding='utf-8'))['a'] == 2
    threads = [threading.Thread(target=lambda i=i: ctl.remember(**{f'k{i}': i})) for i in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    ctl.flush_prefs()
    assert json.load(open(settings_file(), encoding='utf-8')) == ctl.prefs


def test_the_disk_write_happens_outside_the_controller_lock(two_builds, monkeypatch):
    ctl = app_main.build(reopen=False)[1]
    held = []
    real = settings.save_text
    monkeypatch.setattr(settings, 'save_text', lambda text, path=None: (held.append(ctl.lock._is_owned()), real(text, path))[1])
    ctl.remember(z=1)
    assert held == [False]
