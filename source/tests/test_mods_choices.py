"""Keep mine or use the mod's (mods_ctl._decide and _after_install, tuner_ctl.take), and the SHA-256 of an unchecked
download. Made-up files only."""
import hashlib
import json
import types

from overtime_roster.app import mods_ctl, paths, suite_keep
from overtime_roster.app import tuner_scan as T
from test_tuner import app, build, jobwait, program, xml_of  # noqa: F401  (the made-up build)


def scan(locked=''):
    return {'package': 'p', 'types': [{'id': 'scorebug', 'label': 'Scorebug', 'locked': locked},
                                      {'id': 'gameplay', 'label': 'Gameplay settings', 'locked': ''},
                                      {'id': 'centerice', 'label': 'Center ice', 'locked': ''}],
            'tuner': {'values': [{'name': 'gSkateSpeedNarrow', 'value': '7'}],
                      'patches': [{'name': 'Tuning: gSkateSpeedNarrow = 7', 'enabled': True},
                                  {'name': 'Pressure meter visuals off', 'enabled': True}]}}


def ctl_for(s):
    part = mods_ctl.ModsCtl.__new__(mods_ctl.ModsCtl)
    part._scan = lambda: s
    part._chosen = lambda: {'scorebug', 'gameplay', 'centerice'}
    return part


def test_keep_mine_leaves_the_mods_parts_out_and_says_so():
    s = scan()
    part = ctl_for(s)
    assert part._brings() == {'scorebug': True, 'tuner': True}
    chosen, plan, lines = part._decide(s, part._chosen(), {'scorebug': 'keep', 'tuner': 'keep'})
    assert chosen == {'centerice'} and plan == {'scorebug': 'keep', 'tuner': 'keep'}
    assert any('yours stays' in line for line in lines)


def test_use_the_mods_ticks_them_and_names_what_the_tuner_cannot_take():
    s = scan()
    chosen, plan, lines = ctl_for(s)._decide(s, {'centerice'} | {'scorebug'}, {'scorebug': 'mod', 'tuner': 'mod'})
    assert chosen == {'scorebug', 'gameplay', 'centerice'} and plan == {'scorebug': 'mod', 'tuner': 'mod'}
    assert any('Pressure meter visuals off' in line for line in lines)
    assert not any('Tuning: gSkate' in line for line in lines)


def test_a_scorebug_that_cannot_be_left_out_stays_in():
    s = scan(locked='it shares a file with the menus')
    chosen, _plan, lines = ctl_for(s)._decide(s, {'scorebug', 'centerice'}, {'scorebug': 'keep'})
    assert 'scorebug' in chosen and any('cannot be left out' in line for line in lines)


def test_no_answer_changes_nothing():
    s = scan()
    assert ctl_for(s)._decide(s, {'scorebug'}, None) == ({'scorebug'}, {}, [])


def test_the_mods_values_go_into_the_tuner_and_the_earlier_ones_are_kept(build):  # noqa: F811
    ctl, api = app()
    tuner = ctl.parts['tuner']
    count, left, before = tuner.take([{'name': 'gSkateSpeedNarrow', 'value': '7'}, {'name': 'gNotHere', 'value': '1'},
                                      {'name': 'gPuckFrames', 'value': '2'}])            # the game's own value
    assert (count, left, before) == (1, ['gNotHere'], '')
    assert xml_of(build).is_file()
    count, _left, before = tuner.take([{'name': 'gSkateSpeedNarrow', 'value': '9'}])
    assert count == 1 and before and '7' in json.dumps(json.load(open(before, encoding='utf-8')))
    kept = paths.app_path('tuner', f'{ctl.builds.current.id}.json')
    assert '9' in json.dumps(json.load(open(kept, encoding='utf-8')))
    assert api.suite_tuner_open() == {'ok': True}
    jobwait.settle(ctl)


def test_putting_the_earlier_tuning_back(build):  # noqa: F811
    ctl, api = app()
    tuner = ctl.parts['tuner']
    assert tuner.take([{'name': 'gSkateSpeedNarrow', 'value': '7'}])[:2] == (1, [])
    count, _left, before = tuner.take([{'name': 'gSkateSpeedNarrow', 'value': '9'}])
    assert count == 1 and before.endswith('hajdeo-vram-before-mod.json')
    catalog = T.scan(program())
    assert T.applied(catalog, xml_of(build).read_text(encoding='utf-8')) == {'gSkateSpeedNarrow': 9}
    assert tuner.put_back(before) == 1
    assert T.applied(catalog, xml_of(build).read_text(encoding='utf-8')) == {'gSkateSpeedNarrow': 7}
    kept = paths.app_path('tuner', f'{ctl.builds.current.id}.json')
    assert '7' in json.dumps(json.load(open(kept, encoding='utf-8')))
    assert api.suite_tuner_open() == {'ok': True}
    jobwait.settle(ctl)


def test_keeping_mine_writes_my_scorebug_again_and_drops_the_offer(monkeypatch, tmp_path):
    saved, wrote = [], []
    item = {'key': 'scorebug', 'cannot': '', 'recipe': {'style': 'espn'}}
    monkeypatch.setattr(suite_keep, 'load_notice', lambda root: {'items': [item, {'key': 'textures'}]})
    monkeypatch.setattr(suite_keep, 'save_notice', lambda root, items: saved.append([i['key'] for i in items]))
    monkeypatch.setattr(suite_keep, 'tidy', lambda: None)
    monkeypatch.setattr(suite_keep, 'again', lambda root, recipe, **more: wrote.append(recipe))
    suite = types.SimpleNamespace(_stop=types.SimpleNamespace(clear=lambda: None), _ensure_oodle_job=lambda: None,
                                  _pref=lambda *a: '', _index_for_job=None, _known_index=None)
    part = mods_ctl.ModsCtl.__new__(mods_ctl.ModsCtl)
    part.ctl = types.SimpleNamespace(parts={'suite': suite}, builds=types.SimpleNamespace(all=list))
    part._stop = types.SimpleNamespace(is_set=lambda: False)
    out = part._after_install(tmp_path, scan(), {'scorebug': 'keep'}, lambda *a: None)
    assert wrote == [item['recipe']] and saved == [['textures']] and out['recipe'] == item['recipe'] and not out['failed']
    del wrote[:], saved[:]
    part._after_install(tmp_path, scan(), {'scorebug': 'mod'}, lambda *a: None)
    assert not wrote and saved == [['textures']]


def test_the_sum_of_an_unchecked_file_is_worked_out(tmp_path):
    f = tmp_path / 'x.cimspkg'
    f.write_bytes(b'made up')
    part = mods_ctl.ModsCtl.__new__(mods_ctl.ModsCtl)
    part._sums = {}
    said = []
    part.ctl = types.SimpleNamespace(changed=said.append)
    assert part._sum(str(f)) == ''
    for _ in range(200):
        if said:
            break
        __import__('time').sleep(.02)
    assert part._sum(str(f)) == hashlib.sha256(b'made up').hexdigest()
