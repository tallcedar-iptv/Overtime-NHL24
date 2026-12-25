"""B6: docs/CORE24.md says what the code does: every public name, every signature, the keys of every shape."""
import inspect
import pathlib
import re

import pytest

import nhl24_core as core

DOC = (pathlib.Path(__file__).parents[2] / 'docs' / 'CORE24.md').read_text(encoding='utf-8')


def shape(name):
    """The keys the doc gives a shape: **Name**: `{a, b, c: ...}`."""
    text = re.search(r'\*\*' + name + r'\*\*[^`]*`\{(.*?)\}`', DOC, re.S)[1]
    text = re.sub(r'\[[^\]]*\]|\{[^}]*\}', '', text)
    return {k.split(':')[0].strip() for k in text.split(',')}


def signature(fn):
    """'(slot=None, overwrite=False)' without self, as the doc writes it."""
    out = []
    for p in list(inspect.signature(fn).parameters.values()):
        if p.name != 'self':
            out.append(p.name if p.default is p.empty else f'{p.name}={p.default!r}')
    return '(' + ', '.join(out) + ')'


def documented(name):
    """The parameter lists the doc gives `name`."""
    return [f'({a})' for a in re.findall(r'`' + name + r'\(([^`]*?)\)`', DOC)]


def test_every_function_and_method():
    for name in core.__all__:
        thing = getattr(core, name)
        assert re.search(rf'`(core\.)?{name}\b', DOC), name
        if inspect.isfunction(thing):
            assert documented(name) and signature(thing) in documented(name), (name, signature(thing), documented(name))
    for name, member in inspect.getmembers(core.Roster):
        if name.startswith('_'):
            continue
        assert re.search(rf'`{name}\b', DOC), name
        if inspect.isfunction(member):
            want = re.sub(r'\bw\b', 'id', signature(member))
            assert want in documented(name), (name, want, documented(name))
    for e in (core.SlotError, core.EditError, core.SaveError, core.GameRunningError, core.SyncError):
        assert issubclass(e, core.CoreError) and f'`{e.code}`' in DOC


def test_the_shapes(roster, savedata, backups):
    r = roster
    player = r.team('MTL')['players'][0]
    team = r.team('MTL')['team']
    assert set(team) == shape('Team') == set(r.team(0)['team'])
    assert set(player) == shape('PlayerRow')
    assert set(core.list_slots(str(savedata))[0]) == shape('Slot')
    lines = r.lines('MTL')
    assert set(lines['units'][0]) == shape('Unit') and set(lines['players'][0]) == shape('LinePlayer')
    assert [(u['tab'], u['key']) for u in lines['units']] == [
        (tab, k) for tab, keys in re.findall(r'^\| `(\w+)` \| ((?:`\w+`(?:, )?)+)', DOC, re.M) for k in re.findall(r'`(\w+)`', keys)
        if tab in ('even', 'pp', 'pk', '4v4', '3v3', 'extra', 'shootout')]
    edit = r.edit_player(player['id'], {'overall': 50})
    assert set(edit) == shape('Edit')
    done = r.save(backups=backups)
    assert set(done) == shape('SaveResult') and set(core.list_backups(backups)[0]) == shape('Backup')
    assert set(r.edits()[0]) == {'id', 'kind', 'message', 'changes', 'players', 'when'}
    look = r.player(player['id'])
    assert set(look) - set(player) == {'fields', 'abilities', 'overall_check', 'free_numbers', 'edited'}
    assert set(r.strategy('MTL')) == {'team', 'available', 'values', 'mixed'}
    layout = core.strategy_layout()
    assert [s['title'] for s in layout] == ['Team', *(f'Forward Line {n}' for n in range(1, 5)),
                                            *(f'Defence Pair {n}' for n in range(1, 4))]
    for f in (f for s in layout for f in s['fields']):
        assert set(f) == {'field', 'label', 'kind', 'low', 'high', 'confidence', 'note',
                          'options' if f['kind'] == 'choice' else 'words'}
        assert f['confidence'] == 'proven' or (f['confidence'] == 'likely' and f['note'])


@pytest.mark.parametrize('name', ['Update', 'Change', 'Rating'])
def test_the_update_s_shapes_are_in_the_doc(name):
    assert {'Update': {'options', 'sources', 'changes', 'conflicts', 'notes', 'teams', 'counts', 'ratings'},
            'Change': {'key', 'switch', 'kind', 'id', 'name', 'position', 'team', 'text', 'reason'},
            'Rating': {'id', 'nhl_id', 'name', 'team', 'team_name', 'position', 'league', 'type', 'overall',
                       'new_overall', 'groups', 'weeks', 'status', 'confidence', 'reason', 'attrs', 'notes', 'tier', 'S',
                         'season', 'grow'}}[name] == shape(name)


@pytest.mark.parametrize('name', ['FeedPlan', 'CiRating'])
def test_the_centre_ice_shapes_are_in_the_doc(name):
    assert {'FeedPlan': {'rows', 'counts', 'unmatched', 'notes', 'feed'},
            'CiRating': {'id', 'nhl_id', 'name', 'team', 'team_name', 'position', 'league', 'type', 'overall',
                         'new_overall', 'groups', 'weeks', 'status', 'confidence', 'reason', 'attrs', 'notes', 'tier', 'S',
                         'season', 'grow'}}[name] == shape(name)
