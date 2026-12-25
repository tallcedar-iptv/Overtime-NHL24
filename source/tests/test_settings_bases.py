"""settings.json stays small: the rating bases live in rosterupdate/bases.json; writes happen outside ctl.lock."""
import json
import os
import threading

import pytest

import nhl24_core as core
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


def test_an_unwritable_bases_file_keeps_reading_the_anchors_from_settings(two_builds):
    settings.save({'rosterupdate': {'mode': 'roster', 'bases': BIG, 'version': 2}})
    target = paths.app_dir('rosterupdate', 'bases.json')
    os.makedirs(target, exist_ok=True)               # a folder where the file belongs: nothing can be written there
    ctl = app_main.build(reopen=False)[1]
    part = ctl.parts['rosterupdate']
    assert ctl.prefs['rosterupdate']['bases'] == BIG
    s = type('S', (), {'build_id': 'b', 'slot': 'Slot1'})()
    assert len(part._bases(s)) == 3000                # the Check still sees them
    # a later apply (whose write fails too) adds an anchor without losing the old ones
    part._keep_bases(s, [{'status': 'change', 'id': 5000, 'overall': 70, 'new_overall': 72, 'groups': {}, 'league': 'NHL'}])
    assert len(part._bases(s)) == 3001
    # the merge keeps what only one side has, and the file wins per player
    merged = part._merge_bases({'p': {'1': {'start': 1}, '2': {'start': 2}}}, {'p': {'2': {'start': 9}, '3': {'start': 3}}})
    assert merged == {'p': {'1': {'start': 1}, '2': {'start': 9}, '3': {'start': 3}}}


def test_reading_the_bases_file_makes_no_folder(two_builds):
    ctl = app_main.build(reopen=False)[1]
    folder = paths.app_path('rosterupdate')
    if os.path.isdir(folder):
        os.rmdir(folder) if not os.listdir(folder) else None
    if not os.path.isdir(folder):
        ctl.parts['rosterupdate']._load_bases_file()
        assert not os.path.isdir(folder)


def test_bases_keep_the_first_seen_start_the_season_and_who_it_belongs_to(two_builds):
    part = app_main.build(reopen=False)[1].parts['rosterupdate']
    s = type('S', (), {'build_id': 'hilals', 'slot': 'RosterCustom0'})()
    row = {'status': 'change', 'id': 5, 'overall': 70, 'new_overall': 74, 'groups': {}, 'league': 'NHL', 'name': 'A B',
           'nhl_id': 77, 'season': '2026-27', 'grow': False}
    part._keep_bases(s, [row])
    first = part._bases(s)['5']
    assert first['start'] == 70 and first['since'] == '2026-27' and first['grow'] is False and len(first['who']) == 6
    # a later run in another season: the original start, season and growth flag stay
    part._keep_bases(s, [dict(row, overall=74, new_overall=76, season='2027-28', grow=True)])
    again = part._bases(s)['5']
    assert again['start'] == 70 and again['since'] == '2026-27' and again['grow'] is False and again['written'] == 76
    # the id now belongs to somebody else with the same overall as written: he does not inherit the start
    part._keep_bases(s, [dict(row, overall=76, new_overall=79, name='C D', nhl_id=88, season='2027-28')])
    other = part._bases(s)['5']
    assert other['start'] == 76 and other['since'] == '2027-28' and other['who'] != first['who']


def test_bases_of_players_who_left_the_roster_are_dropped_but_only_for_a_whole_plan(two_builds):
    part = app_main.build(reopen=False)[1].parts['rosterupdate']
    s = type('S', (), {'build_id': 'hilals', 'slot': 'RosterCustom0'})()
    rows = [{'status': 'change', 'id': i, 'overall': 70, 'new_overall': 72, 'groups': {}, 'league': 'NHL'} for i in (1, 2, 3)]
    part._keep_bases(s, rows)
    assert set(part._bases(s)) == {'1', '2', '3'}
    part._keep_bases(s, rows[:1])                                   # a partial list never prunes
    assert set(part._bases(s)) == {'1', '2', '3'}
    part._keep_bases(s, [dict(rows[0], status='same'), rows[1]], prune=True)       # 3 is no longer in the plan
    assert set(part._bases(s)) == {'1', '2'}


def test_a_hand_edit_or_a_call_up_keeps_the_first_seen_start(two_builds):
    part = app_main.build(reopen=False)[1].parts['rosterupdate']
    s = type('S', (), {'build_id': 'hilals', 'slot': 'RosterCustom0'})()
    row = {'status': 'change', 'id': 5, 'overall': 70, 'new_overall': 74, 'groups': {}, 'league': 'AHL', 'name': 'A B',
           'nhl_id': None, 'season': '2026-27'}
    part._keep_bases(s, [row])
    # he was lowered by hand to 71, then called up (the NHL.com id is known now): the start of 70 stays
    part._keep_bases(s, [dict(row, overall=71, new_overall=73, league='NHL', nhl_id=77)])
    assert part._bases(s)['5']['start'] == 70 and part._bases(s)['5']['since'] == '2026-27'


def test_bases_of_deleted_slots_are_dropped_only_when_the_slot_list_is_sound(two_builds, monkeypatch):
    part = app_main.build(reopen=False)[1].parts['rosterupdate']
    s = type('S', (), {'build_id': 'hilals', 'slot': 'RosterCustom0'})()
    rows = [{'status': 'change', 'id': 1, 'overall': 70, 'new_overall': 72, 'groups': {}, 'league': 'NHL'}]
    other = type('S', (), {'build_id': 'hilals', 'slot': 'RosterCustom1'})()
    elsewhere = type('S', (), {'build_id': 'hajdeo', 'slot': 'RosterCustom7'})()
    for sess in (s, other, elsewhere):
        part._keep_bases(sess, rows)
    monkeypatch.setattr(core, 'list_slots', lambda folder: [{'slot': 'RosterCustom0'}])
    part._keep_bases(s, rows, prune=True)
    assert set(part._all_bases()) == {'hilals/RosterCustom0', 'hajdeo/RosterCustom7'}     # slot 1 is gone, the other build stays
    monkeypatch.setattr(core, 'list_slots', lambda folder: [])                           # an unreadable list drops nothing
    part._keep_bases(s, rows, prune=True)
    assert set(part._all_bases()) == {'hilals/RosterCustom0', 'hajdeo/RosterCustom7'}
