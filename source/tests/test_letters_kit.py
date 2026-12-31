"""What a design has besides pictures (kit.json), a game logo with other colours, and what a helper is told. Made-up data only."""
import json

import pytest

from overtime_roster.ai import actions
from overtime_roster.app import jersey_studio as studio, paths
from test_ai_jerseys import AWAY, NAME, bridge, do, draft_pictures, game, made  # noqa: F401 (fixtures)
from test_design_views import edge
from test_suite_jersey3d import FOLDER, SLOT


def kit_file(draft):
    with open(paths.app_path('drafts', 'designs', draft, 'kit.json'), encoding='utf-8') as f:
        return json.load(f)


def test_kit_has_only_what_the_design_has_with_colours_worked_out():
    design = {'colours': {'home': {'main': '#102030', 'second': '#405060', 'trim': '#708090'}},
              'gear': {'gloves': {'main': 'main', 'lettering': '#ffffff'}, 'helmet': {'logo': 'keep', 'shell': 'second'}}}
    assert studio.kit_of(design, 'away', None, None) == {
        'format': 1, 'gloves': {'main': '#102030', 'lettering': '#FFFFFF'}, 'helmet': {'shell': '#405060'}}
    places = {'nameDown': 2, 'numberDown': 0, 'closer': 0.15, 'nameCloser': 0}
    assert studio.kit_of({}, 'home', places, b'png') == {'format': 1, 'places': {'nameDown': 2, 'closer': 0.15, 'sheet': 'lettering-with-places.png'}}
    assert studio.kit_of({}, 'home', places, None) == {'format': 1, 'places': {'nameDown': 2}}, 'no wider letters, no closer places'
    assert studio.kit_of({}, 'home', None, None) == {} == studio.kit_of({}, 'home', {'nameDown': 99}, None)


def test_recolour_keeps_soft_edges_and_unnamed_colours():
    red, white, blue, green = (200, 0, 0), (250, 250, 250), (0, 0, 200), (0, 150, 0)
    half = tuple((a + b) // 2 for a, b in zip(red, white))
    pixels = [(*red, 255)] * 40 + [(*white, 255)] * 40 + [(*half, 255), (*red, 90), (9, 9, 9, 0)]
    out = studio.recolour(bytes(v for p in pixels for v in p), [(red, blue)])
    got = [tuple(out[i:i + 4]) for i in range(0, len(out), 4)]
    assert got[0] == (*blue, 255) and got[40] == (*white, 255)
    mixed = tuple((a + b) // 2 for a, b in zip(blue, white))
    assert all(abs(x - y) <= 2 for x, y in zip(got[80], (*mixed, 255))), got[80]
    assert got[81] == (*blue, 90) and got[82] == (9, 9, 9, 0)
    two = studio.recolour(bytes(v for p in pixels for v in p), [(red, blue), (white, green)])
    assert all(abs(x - y) <= 2 for x, y in zip(two[320:323], [(a + b) // 2 for a, b in zip(blue, green)]))


@edge
def test_finish_writes_kit_json_beside_the_pictures_and_needs_no_look_when_there_is_one(bridge, game):
    made(bridge)
    do(bridge, 'change_layers', name='Halifax', colours={'home': {'main': '#102030', 'second': '#405060', 'trim': '#708090'}},
       letters={'fill': 'trim', 'nameDown': 3}, gear={'gloves': {'main': 'main'}, 'helmet': {'shell': 'second'}})
    said = do(bridge, 'finish_jersey_design', name='Halifax')
    assert said['look'] == 'home'
    assert kit_file(said['draft']) == {'format': 1, 'places': {'nameDown': 3}, 'gloves': {'main': '#102030'},
                                       'helmet': {'shell': '#405060'}}
    assert 'Use these' in said['note']
    assert len(draft_pictures(said['draft'])) == 5, 'the pictures are the ones without kit.json'
    do(bridge, 'change_layers', name='Halifax', colours={k: {'main': '#102030', 'second': '#405060', 'trim': '#708090'} for k in ('home', 'away')})
    with pytest.raises(actions.ActionError, match='say which look'):
        do(bridge, 'finish_jersey_design', name='Halifax')


@edge
def test_a_helper_is_told_what_this_jersey_has_no_place_for_and_can_recolour_a_game_logo(bridge, game):
    do(bridge, 'new_jersey_design', name='Halifax', slot=SLOT)
    logo = f'{FOLDER}/branding_jersey_{NAME}_0_color'
    said = do(bridge, 'jersey_logo', name='Halifax', file='badge.png', slot=logo, swap=[{'from': '#000000', 'to': '#FFFFFF'}])
    assert said['file'] == 'badge.png' and studio.pictures('Halifax') == ['badge.png']
    with pytest.raises(actions.ActionError, match='swap'):
        do(bridge, 'jersey_logo', name='Halifax', file='badge.png', slot=logo, swap=[{'from': 'red', 'to': '#FFFFFF'}])
    told = do(bridge, 'change_layers', name='Halifax', layers=[{'kind': 'clear', 'spot': 'sponsor'},
                                                                {'kind': 'picture', 'spot': 'left-shoulder', 'file': 'badge.png'}])
    seen = do(bridge, 'view_jersey_design', name='Halifax', sides=['above'], size=256)
    for text in told['problems']:
        assert text in seen['note']
    assert any('sponsor' in t for t in told['problems'])
