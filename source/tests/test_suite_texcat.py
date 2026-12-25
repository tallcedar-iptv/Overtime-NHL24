"""The Textures page's catalogue: categories, teams and names from real slot names."""
import time

import pytest

from overtime_roster.app import suite_texcat as texcat
from overtime_roster.app.suite_scorebug import TEAM_LOGO_INDEX, logo_id_for
from overtime_roster.app.suite_texture import search_slots

UI = 'ui/textures/common/'
SK = 'content/character/skater/'

# slot, category, group, team, part, label
REAL = [
    (UI + 'teamlogos/large/t2', 'logos', 'team', 'BOS', 'main', 'Boston logo, large'),
    (UI + 'teamlogos/medium/t22', 'logos', 'team', 'UTA', 'main', 'Utah (Arizona) logo, medium'),
    (UI + 'teamlogos/large/t32', 'logos', 'team', 'VGK', 'main', 'Vegas logo, large'),
    (UI + 'teamlogos/largestylized/left/t33', 'logos', 'styled', 'SEA', 'main', 'Seattle logo, large, styled, left half'),
    (UI + 'teamlogos/hutcardrare/t_gold_163', 'logos', 'card', 'bakersfield', 'main', 'Bakersfield Condors logo, card, gold'),
    (UI + 'teamlogos/large/t706', 'logos', 'team', '', 'main', 'Team logo 706, large'),
    (UI + 'leaguelogos/size256/l1_fr', 'logos', 'league', '', 'main', 'AHL league logo, medium, French'),
    (UI + 'countryflags/flagssmall/f93', 'logos', 'misc', '', 'main', 'Country flag 93'),
    ('content/common/logo/boston/logo_boston_color', 'logos', 'jerseylogo', 'BOS', 'main', 'Boston crest'),
    ('content/common/logo/boston/logo_boston_normal', 'logos', 'jerseylogo', 'BOS', 'map', 'Boston crest, normal map'),
    ('content/common/logo/echl/toledo_walleye/logo_toledo_walleye_recolor2', 'logos', 'jerseylogo', 'toledo_walleye',
     'map', 'Toledo Walleye crest, colour layer 2'),
    ('content/common/logo/owl/logo_owl_color', 'create', 'logotex', '', 'main', 'Owl'),
    (SK + 'league/nhl/boston/adidas/home/jersey_adidas_boston_home_color', 'jerseys', 'uniform', 'BOS', 'main',
     'Boston jersey, home, Adidas'),
    (SK + 'league/nhl/arizona/adidas/three/jersey_adidas_arizona_three_coeff', 'jerseys', 'uniform', 'UTA', 'map',
     'Utah (Arizona) jersey, style 3, Adidas, shine map'),
    (SK + 'league/nhl/boston/adidas/nineteen/sock_adidas_boston_nineteen_color', 'jerseys', 'pants', 'BOS', 'main',
     'Boston socks, style 19, Adidas'),
    (SK + 'league/international/canada/nineties/two/jersey_nineties_canada_two_color', 'jerseys', 'uniform', 'canada',
     'main', 'Canada jersey, style 2, 90s'),
    (SK + 'league/nhl/toronto/adidas/away/font_adidas_toronto_away_color', 'fonts', 'uniform', 'TOR', 'main',
     'Toronto names and numbers, away, Adidas'),
    (SK + 'league/custom/jersey/adidas/custom_12/jersey_adidas_custom_12_color', 'create', 'uniform', '', 'main',
     'Custom jersey 12, Adidas'),
    (SK + 'league/nhl/toronto/adidas/home/jersey_adidas_toronto_home_base_color', 'jerseys', 'uniform', 'TOR', 'main',
     'Toronto jersey, home, Adidas, without logos'),
    (UI + 'creationzone/nhl_logos/t22', 'logos', 'styled', 'UTA', 'main', 'Utah (Arizona) logo, Create zone'),
    ('content/worlds/textures/logos/logos_conference_boston_color', 'arenas', 'building', 'BOS', 'main',
     'Boston press conference wall'),
    (UI + 'icons/xp/large/xp_event_large', 'menus', 'icons', '', 'main', 'XP event large'),
    (UI + 'teamjerseysxl/jersey_2_22_0_1', 'jerseys', 'menu', 'UTA', 'main',
     'Utah (Arizona) jersey, away, set 3, large'),
    (UI + 'teamjerseys/jersey_0_0_1_0', 'jerseys', 'menu', 'ANA', 'main',
     'Anaheim jersey, home, back with name 1, set 1'),
    (UI + 'teamjerseys/jersey_1_342_0_7', 'jerseys', 'menu', '', 'main', 'Jersey 342, look 7, set 2'),
    (SK + 'player/stick/bauer/nexus/textures/player_stick_bauer_nexus_adv_color', 'gear', 'stick', '', 'main',
     'Stick Bauer nexus adv'),
    (SK + 'player/glove/ccm/textures/player_glove_ccm_left_recolor1', 'gear', 'gloves', '', 'map',
     'Glove CCM left colour layer 1'),
    (SK + 'goalie/pads/nhl/edmonton/textures/goalie_pads_nhl_edmonton_original_color', 'gear', 'goalie', 'EDM', 'main',
     None),
    ('content/worlds/puck/textures/licensed/puck_tricityamericans_color', 'gear', 'puck', 'tricity_americans', 'main',
     'Tri-City Americans puck'),
    (SK + 'referee/jersey/textures/international/jersey_referee_international_1_color', 'gear', 'referee', '', 'main',
     None),
    ('content/worlds/rink/textures/centerlogo/ice_centerlogo_22_color', 'arenas', 'centerice', 'UTA', 'main',
     'Utah (Arizona) center ice logo'),
    ('content/worlds/rink/textures/hotspot/ice_hotspot_0_138_color', 'arenas', 'ice', 'hershey', 'main',
     'Hershey Bears ice marking, spot 0'),
    (UI + 'arenas/a0', 'arenas', 'pictures', 'ANA', 'main', 'Anaheim arena picture'),
    ('content/worlds/stadiums/boston_2/lighting/en_medium_boston_2_authentic_radiositynormaltexture', 'arenas',
     'lighting', 'BOS', 'map', None),
    ('content/worlds/textures/concrete/concrete_forms_light_coeff', 'arenas', 'building', '', 'map', None),
    ('content/worlds/dashers/graphics/intros/nhl_dasher_intro_29', 'boards', 'dashers', 'WSH', 'main',
     'Washington rink board intro'),
    ('content/worlds/powerring/textures/arizona/powerring_arizona_goal_color', 'boards', 'ribbon', 'UTA', 'main',
     'Utah (Arizona) ribbon board, goal'),
    ('content/worlds/scoreboard/textures/washington/scoreboard_washington_clap_color', 'boards', 'scoreboard', 'WSH',
     'main', 'Washington scoreboard, clap'),
    (UI + 'widgets/scoreclock/anglefade', 'boards', 'tv', '', 'main', 'Anglefade'),
    (UI + 'playerportraits/p1076', 'players', 'portraits', '', 'main', 'Player portrait 1076'),
    (UI + 'coachportraits/coach30014', 'players', 'coaches', '', 'main', 'Coach portrait 30014'),
    (SK + 'shared/head/licensed/connor_hellebuyck/textures/head_connor_hellebuyck_color', 'players', 'faces', '',
     'main', 'Connor Hellebuyck face'),
    (SK + 'shared/head/generic/male_60062/textures/head_male_60062_normal', 'players', 'generic', '', 'map', None),
    ('content/character/common/textures/eye_common_lightbrown_color', 'players', 'misc', '', 'main', None),
    ('content/character/mascot/flag/textures/licensed/boston/mascot_flag_boston_color', 'crowd', 'flags', 'BOS', 'main',
     'Boston mascot flag'),
    ('content/character/mascot/head/licensed/boston/textures/mascot_head_boston_color', 'crowd', 'mascots', 'BOS',
     'main', 'Boston mascot head'),
    ('content/character/crowd/outfit/male/textures/licensed/nhl/chicago/crowd_outfit_male_hoody_chicago_playoff_color',
     'crowd', 'fans', 'CHI', 'main', 'Chicago fan hoodie, male, playoff'),
    ('content/character/crowd/chair/licensed/detroit/textures/crowd_chair_detroit_0_color', 'arenas', 'seats', 'DET',
     'main', None),
    ('content/character/slc/usher/head/textures/usher_head_0_color', 'crowd', 'staff', '', 'main', None),
    (UI + 'bgs/homepage/anything_1', 'menus', 'backgrounds', '', 'main', None),
    (UI + 'playerbanners/emblem/large/player_banner_emblem_large_41', 'menus', 'banners', '', 'main', None),
    (UI + 'icons/badges/large/eashl_skill_badge_2109', 'menus', 'icons', '', 'main', 'EASHL skill badge 2109, large'),
    ('ui/textures/ps4/buttons/l3_alternate', 'menus', 'buttons', '', 'main', None),
    (UI + 'cards/backs/hut_po_card_back_3', 'hut', 'cards', '', 'main', 'HUT po card back 3'),
    (UI + 'ultimateteam/packopen/reveals/reveal_1_19', 'hut', 'packs', '', 'main', None),
    (UI + 'creationzone_xl/equipment/casualpants/casualpants31', 'create', 'equipment', '', 'main',
     'Casual pants 31, large'),
    (UI + 'creationzone/logos/856', 'create', 'logopics', '', 'main', None),
    ('content/common/logo/font_modern/font_modern_a/logo_font_modern_a_alpha', 'fonts', 'logo', '', 'map', None),
    ('content/effects/textures/glares/fx_freshbeam', 'other', 'effects', '', 'main', None),
    ('content/nis/nhl_nis_stanleycup_winners_engrave/content/textures/lrv/nhl_nis_stanleycup_winners_lrv', 'other',
     'cutscenes', '', 'map', None),
]

# names that fit no rule, and junk: they must land somewhere and never raise
ODD = ['', 'x', 'systems/decal/x', 'levels/autotest/y_normal', 'ui/assets/test/z', 'content/', 'a/b/c/d/e/f/g',
       'content/character/skater/league', UI + 'teamlogos/large/t99999999', UI + 'teamjerseys/jersey']


@pytest.mark.parametrize('slot,cat,group,team,part,label', REAL, ids=[r[0].rsplit('/', 1)[-1] for r in REAL])
def test_real_names(slot, cat, group, team, part, label):
    got = texcat.classify(slot)
    assert (got['cat'], got['group'], got['team'], got['part']) == (cat, group, team, part), got
    assert got['label'] and '\u2014' not in got['label']
    if label is not None:
        assert got['label'] == label


def test_odd_names_are_placed():
    groups = {(c, g) for c, gs in texcat.GROUPS.items() for g, _l in gs}
    for slot in ODD:
        got = texcat.classify(slot)
        assert (got['cat'], got['group']) in groups, slot
    assert [c for c, _l in texcat.CATEGORIES] == list(texcat.GROUPS)


def test_team_numbers_are_the_logo_ids():
    assert set(TEAM_LOGO_INDEX) == set(texcat._NHL)
    for abbr in TEAM_LOGO_INDEX:
        assert texcat.classify(f'{UI}teamlogos/large/t{logo_id_for(abbr)}')['team'] == abbr
    assert texcat.classify(UI + 'teamlogos/large/t30')['team'] == 'east'      # not Vegas
    assert texcat.team_label('UTA').startswith('Utah Mammoth (Arizona')


def _rows(slots):
    return [{'slot': s, 'kind': 'Texture', 'w': 512, 'h': 512, 'fmt': 'bc3'} for s in slots]


def test_query_facets_and_keys():
    rows = _rows([r[0] for r in REAL])
    cat = texcat.Catalog(rows)
    shown = cat.query(limit=999)
    assert shown['total'] == sum(1 for r in REAL if r[4] == 'main')
    assert cat.query(maps=True, limit=999)['total'] == len(REAL)
    first = shown['rows'][0]
    assert first['cat'] == 'logos' and first['team'] in TEAM_LOGO_INDEX and first['w'] == 512
    assert first['key'] == texcat.key(first['slot']) and len(first['key']) == 16
    assert cat.by_key(first['key'])['slot'] == first['slot']
    assert cat.by_key('nothing') is None and cat.by_key('') is None
    assert 'label' not in rows[0]
    for row in cat.query(maps=True, limit=999)['rows']:
        assert {k: row[k] for k in ('cat', 'group', 'team', 'label', 'part')} == texcat.classify(row['slot'])
    paged = [r['slot'] for off in range(0, shown['total'], 7) for r in cat.query(offset=off, limit=7)['rows']]
    assert paged == [r['slot'] for r in shown['rows']]

    boston = cat.query(cat='jerseys', team='BOS')
    assert boston['total'] == 2 and {r['group'] for r in boston['rows']} == {'uniform', 'pants'}
    facets = cat.facets(cat='jerseys', team='BOS')
    assert {g['id']: g['count'] for g in facets['groups']} == {'uniform': 1, 'pants': 1}
    # each list ignores its own choice
    for entry in facets['cats']:
        assert entry['count'] == cat.query(cat=entry['id'], team='BOS')['total']
    for entry in facets['teams']:
        assert entry['count'] == cat.query(cat='jerseys', team=entry['id'])['total']
    assert cat.facets()['groups'] == []
    teams = [t['id'] for t in cat.facets()['teams']]
    assert teams.index('WSH') < teams.index('bakersfield')


def test_search_matches_the_old_search():
    slots = [r[0] for r in REAL] + ODD
    rows = _rows(slots)
    rows[0]['kind'] = 'TextureArray'
    cat = texcat.Catalog(rows)
    for text in ('boston', 'BOS*', 'jersey col*', 'ice_center*', 'content/worlds*', 'kind:texturearray', 'logo t2',
                 'kind:texture boston', 'nothing here', '*', 'large/t*'):
        want = sorted(r['slot'] for r in search_slots(rows, text, limit=9999)['rows'])
        got = cat.query(text=text, maps=True, limit=9999)
        assert sorted(r['slot'] for r in got['rows']) == want, text
        assert got['total'] == len(want)
        assert sum(c['count'] for c in cat.facets(text=text, maps=True)['cats']) == len(want)


def test_quick_enough_for_the_whole_game():
    # limits on the player's PC: build 1.5 s, query and facets 50 ms; the margins here are for a busy test machine
    base = [r[0] for r in REAL]
    rows = _rows(f'{base[i % len(base)]}_{i}' if i % 3 else f'{UI}teamlogos/large/t{i}' for i in range(170000))
    start = time.perf_counter()
    cat = texcat.Catalog(rows)
    assert time.perf_counter() - start < 6.0
    for filters in ({}, {'team': 'BOS'}, {'cat': 'jerseys'}, {'text': 'boston col*'}):
        start = time.perf_counter()
        cat.query(**filters)
        cat.facets(**filters)
        assert time.perf_counter() - start < 0.4, filters


def _row(slot, w=64, h=64):
    return {'slot': slot, 'kind': 'Texture', 'w': w, 'h': h}


def test_tile_pictures_follow_the_team():
    rows = [_row(UI + f'teamlogos/{size}/t{n}') for size in ('large', 'small') for n in (0, 2)]
    rows += [_row(UI + f'teamjerseysxl/jersey_2_2_0_{look}') for look in (0, 1)]
    rows.append(_row('content/common/logo/boston/logo_boston_normal'))
    catalog = texcat.Catalog(rows)

    def slots(cat, team=''):
        return [catalog.by_key(k)['slot'].rsplit('/', 2)[-2:] for k in catalog.tile_pics(cat, team)]

    assert slots('logos') == [['large', 't0'], ['large', 't2']]
    assert slots('logos', 'BOS') == [['large', 't2']]                    # the small one is the same picture
    assert slots('jerseys', 'BOS') == [['teamjerseysxl', 'jersey_2_2_0_0'], ['teamjerseysxl', 'jersey_2_2_0_1']]
    assert slots('jerseys', 'ANA') == slots('arenas') == slots('nothing') == []
    assert set(texcat.TILE_PICS) == {c for c, _label in texcat.CATEGORIES}
    assert all(g in dict(texcat.GROUPS[c]) and at < 3 for c, picks in texcat.TILE_PICS.items() for g, at in picks)


def test_paint_layers_beside_a_colour_file():
    base = 'content/common/logo/Arizona/logo_arizona_'
    catalog = texcat.Catalog([_row(base + end) for end in ('color', 'alpha', 'recolor1', 'recolor3', 'normal')])
    layers, cut = catalog.paint_parts({'slot': base + 'color'})
    assert [r['slot'] for r in layers] == [base + 'recolor1', base + 'recolor3'] and cut['slot'] == base + 'alpha'
    assert catalog.paint_parts({'slot': base + 'normal'}) == ([], None)
    assert catalog.paint_parts({'slot': 'x_color'}) == ([], None)


def test_team_names_in_the_search_box_offer_the_team():
    catalog = texcat.Catalog([_row(UI + f'teamlogos/large/t{n}') for n in (2, 4, 10, 22, 466, 361)])

    def offer(text):
        return [(t['id'], t['text']) for t in catalog.suggest_teams(text)]

    assert offer('bruins') == offer('Boston') == [('BOS', '')]
    assert offer('Bruins jersey') == [('BOS', 'jersey')]
    assert offer('mammoth') == [('UTA', '')]
    assert offer('calgary') == [('CGY', ''), ('calgary_hitmen', '')]     # NHL first
    assert offer('red wings logo') == [('DET', 'logo')]
    for text in ('', 'the', 'kind:boston', 'bost*', 'zzzz'):
        assert offer(text) == []
    assert catalog.query(text='bruins')['total'] == 0                    # the search itself still means file names
