"""The Textures page's catalogue: sorts the game's texture slots into plain categories, teams and readable names.

Pure: no file, game or network access. It works from slot names (and, in ``Catalog``, the scan's width and height).
Team numbers in slot names are the game's logo ids (``suite_scorebug.TEAM_LOGO_INDEX``). The names of the other
teams' numbers were read off the game's own logos; a number whose logo carries no readable name stays without a team.
"""
import hashlib
import re
from collections import Counter

from .suite_scorebug import TEAM_LOGO_INDEX

# ---------------------------------------------------------------- categories

CATEGORIES = (
    ('logos', 'Team logos'),
    ('jerseys', 'Jerseys'),
    ('gear', 'Sticks, helmets and gear'),
    ('arenas', 'Arenas and ice'),
    ('boards', 'Scoreboards and boards'),
    ('players', 'Players and coaches'),
    ('crowd', 'Crowd and mascots'),
    ('menus', 'Menus and backgrounds'),
    ('hut', 'Ultimate Team and cards'),
    ('create', 'Create zone'),
    ('fonts', 'Fonts and numbers'),
    ('other', 'Other'),
)

# (category, group) -> label; the order here is the order the groups are shown in.
GROUPS = {
    'logos': (('team', 'Team logos'), ('jerseylogo', 'Crests for jerseys and ice'), ('styled', 'Styled and one colour'),
              ('card', 'Card logos'), ('league', 'League logos'), ('misc', 'Flags, sponsors and events')),
    'jerseys': (('uniform', 'On-ice jerseys'), ('menu', 'Jersey pictures in menus'), ('pants', 'Pants and socks')),
    'gear': (('stick', 'Sticks'), ('helmet', 'Helmets and masks'), ('gloves', 'Gloves'), ('skate', 'Skates'),
             ('goalie', 'Goalie gear'), ('pants', 'Pants'), ('casual', 'Street clothes'), ('puck', 'Pucks'),
             ('referee', 'Referees'), ('misc', 'Other gear')),
    'arenas': (('centerice', 'Center ice'), ('ice', 'Ice surface'), ('pictures', 'Arena pictures'),
               ('entrance', 'Player entrances'), ('seats', 'Seats'), ('building', 'Building materials and objects'),
               ('lighting', 'Arena lighting')),
    'boards': (('dashers', 'Rink boards and ads'), ('ribbon', 'Ribbon boards'), ('scoreboard', 'Scoreboard screens'),
               ('tv', 'TV graphics and scorebug')),
    'players': (('portraits', 'Player portraits'), ('faces', 'Real player faces'), ('generic', 'Generic heads and hair'),
                ('coaches', 'Coaches and staff'), ('misc', 'Eyes, skin and extras')),
    'crowd': (('mascots', 'Mascots'), ('flags', 'Mascot flags'), ('signs', 'Fan signs and props'),
              ('fans', 'Fan clothes'), ('heads', 'Fan faces'), ('staff', 'Rink-side staff')),
    'menus': (('backgrounds', 'Backgrounds and tiles'), ('banners', 'Player banners'), ('icons', 'Icons and badges'),
              ('career', 'Be a Pro and awards'), ('help', 'Tutorials and loading'), ('buttons', 'Buttons and controllers'),
              ('misc', 'Other menu art')),
    'hut': (('cards', 'Cards'), ('packs', 'Packs and rewards'), ('rivals', 'Modes and events'),
            ('misc', 'Other Ultimate Team art')),
    'create': (('equipment', 'Equipment pictures'), ('arena', 'Arena and presentation pictures'),
               ('appearance', 'Appearance pictures'), ('logopics', 'Logo pictures'), ('logotex', 'Custom logo textures'),
               ('uniform', 'Custom team uniforms'), ('misc', 'Other Create zone art')),
    'fonts': (('uniform', 'Jersey names and numbers'), ('logo', 'Custom logo letters'), ('misc', 'Other lettering')),
    'other': (('effects', 'Effects'), ('cutscenes', 'Cutscenes'), ('misc', 'Everything else')),
}

# The pictures on a category's tile: (group, how far down its list), the first two that are there.
TILE_PICS = {
    'logos': (('team', 0), ('team', 1)),
    'jerseys': (('menu', 0), ('menu', 1), ('uniform', 0)),
    'gear': (('goalie', 0), ('puck', 0), ('stick', 0)),
    'arenas': (('pictures', 0), ('centerice', 0), ('building', 0)),
    'boards': (('scoreboard', 0), ('dashers', 0), ('ribbon', 0)),
    'players': (('portraits', 1), ('portraits', 2), ('faces', 1)),
    'crowd': (('flags', 0), ('mascots', 0), ('fans', 0), ('signs', 0)),
    'menus': (('icons', 0), ('backgrounds', 0)),
    'hut': (('rivals', 0), ('misc', 1)),
    'create': (('equipment', 0), ('arena', 1), ('uniform', 0)),
    'fonts': (('uniform', 0), ('logo', 0), ('uniform', 1)),
    'other': (('effects', 1), ('effects', 2), ('misc', 0)),
}

_CAT_RANK = {c: i for i, (c, _l) in enumerate(CATEGORIES)}
_GROUP_RANK = {(c, g): i for c, groups in GROUPS.items() for i, (g, _l) in enumerate(groups)}
_GROUP_LABEL = {(c, g): label for c, groups in GROUPS.items() for g, label in groups}

# ---------------------------------------------------------------- teams

# abbreviation: (short name used in labels, name in the team list, folder names the game uses)
_NHL = {
    'ANA': ('Anaheim', 'Anaheim Ducks', ('anaheim',)),
    'BOS': ('Boston', 'Boston Bruins', ('boston',)),
    'BUF': ('Buffalo', 'Buffalo Sabres', ('buffalo',)),
    'CGY': ('Calgary', 'Calgary Flames', ('calgary',)),
    'CAR': ('Carolina', 'Carolina Hurricanes', ('carolina',)),
    'CHI': ('Chicago', 'Chicago Blackhawks', ('chicago',)),
    'COL': ('Colorado', 'Colorado Avalanche', ('colorado',)),
    'CBJ': ('Columbus', 'Columbus Blue Jackets', ('columbus', 'ohiobluejackets')),
    'DAL': ('Dallas', 'Dallas Stars', ('dallas',)),
    'DET': ('Detroit', 'Detroit Red Wings', ('detroit',)),
    'EDM': ('Edmonton', 'Edmonton Oilers', ('edmonton',)),
    'FLA': ('Florida', 'Florida Panthers', ('florida',)),
    'LAK': ('Los Angeles', 'Los Angeles Kings', ('losangeles',)),
    'MIN': ('Minnesota', 'Minnesota Wild', ('minnesota',)),
    'MTL': ('Montreal', 'Montreal Canadiens', ('montreal',)),
    'NSH': ('Nashville', 'Nashville Predators', ('nashville',)),
    'NJD': ('New Jersey', 'New Jersey Devils', ('newjersey',)),
    'NYI': ('NY Islanders', 'New York Islanders', ('nyi', 'nyislanders')),
    'NYR': ('NY Rangers', 'New York Rangers', ('nyr', 'nyrangers')),
    'OTT': ('Ottawa', 'Ottawa Senators', ('ottawa',)),
    'PHI': ('Philadelphia', 'Philadelphia Flyers', ('philadelphia',)),
    'PIT': ('Pittsburgh', 'Pittsburgh Penguins', ('pittsburgh',)),
    'SJS': ('San Jose', 'San Jose Sharks', ('sanjose',)),
    'SEA': ('Seattle', 'Seattle Kraken', ('seattle',)),
    'STL': ('St. Louis', 'St. Louis Blues', ('stlouis',)),
    'TBL': ('Tampa Bay', 'Tampa Bay Lightning', ('tampabay', 'tampa')),
    'TOR': ('Toronto', 'Toronto Maple Leafs', ('toronto',)),
    'UTA': ('Utah (Arizona)', 'Utah Mammoth (Arizona in the game)', ('arizona',)),
    'VAN': ('Vancouver', 'Vancouver Canucks', ('vancouver',)),
    'VGK': ('Vegas', 'Vegas Golden Knights', ('vegas',)),
    'WSH': ('Washington', 'Washington Capitals', ('washington',)),
    'WPG': ('Winnipeg', 'Winnipeg Jets', ('winnipeg',)),
}
_NHL_BY_FOLDER = {folder: abbr for abbr, (_s, _f, folders) in _NHL.items() for folder in folders}

# Other teams: "number slug name" per line, by league block. The slug is the folder name where the game has one.
_OTHER_TABLE = {
    'ahl': '''146 abbotsford Abbotsford Canucks|163 bakersfield Bakersfield Condors|147 barracuda San Jose Barracuda
        |131 belleville Belleville Senators|132 bridgeport Bridgeport Islanders|161 calgary_wranglers Calgary Wranglers
        |162 charlotte_checkers Charlotte Checkers|133 chicagowolves Chicago Wolves|134 cleveland Cleveland Monsters
        |167 coachella_valley Coachella Valley Firebirds|456 colorado_eagles Colorado Eagles
        |135 grand_rapid Grand Rapids Griffins|137 hartford Hartford Wolf Pack|166 henderson_silverknights Henderson Silver Knights
        |138 hershey Hershey Bears|139 iowa Iowa Wild|165 laval Laval Rocket|148 lehigh_valley Lehigh Valley Phantoms
        |143 manitoba Manitoba Moose|144 milwaukee Milwaukee Admirals|142 ontario Ontario Reign
        |150 providence Providence Bruins|151 rochester Rochester Americans|158 rockford Rockford IceHogs
        |152 san_antonio San Antonio Rampage|145 sandiego San Diego Gulls|156 scranton Wilkes-Barre/Scranton Penguins
        |153 springfield Springfield Thunderbirds|154 syracuse Syracuse Crunch|159 texas_stars Texas Stars
        |155 torontomarlies Toronto Marlies|149 tucson Tucson Roadrunners|164 utica Utica Comets''',
    'echl': '''450 adirondack_thunder Adirondack Thunder|452 allen_americans Allen Americans|453 atlanta_gladiators Atlanta Gladiators
        |455 cincinnati_cyclones Cincinnati Cyclones|459 florida_everblades Florida Everblades|460 fortwayne_komets Fort Wayne Komets
        |461 greenville_swamprabbits Greenville Swamp Rabbits|462 idaho_steelheads Idaho Steelheads|463 indy_fuel Indy Fuel
        |480 iowa_heartlanders Iowa Heartlanders|458 jacksonville_icemen Jacksonville Icemen|464 kalamazoo_wings Kalamazoo Wings
        |466 kansascity_mavericks Kansas City Mavericks|451 maine_mariners Maine Mariners|465 manchester_monarchs Manchester Monarchs
        |479 newfoundland_growlers Newfoundland Growlers|467 norfolk_admirals Norfolk Admirals|468 orlando_solarbears Orlando Solar Bears
        |481 qc_trois_rivieres_lions Trois-Rivieres Lions|469 quadcity_mallards Quad City Mallards|470 rapidcity_rush Rapid City Rush
        |471 reading_royals Reading Royals|482 savannah Savannah Ghost Pirates|472 southcarolina_stingrays South Carolina Stingrays
        |473 toledo_walleye Toledo Walleye|474 tulsa_oilers Tulsa Oilers|475 utah_grizzlies Utah Grizzlies
        |477 wheeling_nailers Wheeling Nailers|476 wichita_thunder Wichita Thunder|478 worcester_railers Worcester Railers
        |454 brampton_beast Brampton Beast''',
    'chl': '''402 acadie_bathurst_titans Acadie-Bathurst Titan|403 baiecomeau_drakkar Baie-Comeau Drakkar|382 barrie_colts Barrie Colts
        |411 boisbriand_armada Blainville-Boisbriand Armada|384 brampton_battalion Brampton Battalion|360 brandon_wheat_kings Brandon Wheat Kings
        |361 calgary_hitmen Calgary Hitmen|404 capebreton_screaming_eagles Cape Breton Screaming Eagles
        |412 charlottetown_islanders Charlottetown Islanders|417 shawinigan_cataractes Shawinigan Cataractes
        |406 drummondville_voltigeurs Drummondville Voltigeurs|363 edmonton_oil_kings Edmonton Oil Kings|385 erie_oters Erie Otters
        |364 everett_silvertips Everett Silvertips|396 flint_firebirds Flint Firebirds|407 gatineau_olympiques Gatineau Olympiques
        |386 guelph_storm Guelph Storm|408 halifax_mooseheads Halifax Mooseheads|365 kamloops_blazers Kamloops Blazers
        |366 kelowna_rockets Kelowna Rockets|387 kingston_frontenacs Kingston Frontenacs|388 kitchener_rangers Kitchener Rangers
        |368 lethbridge_hurricanes Lethbridge Hurricanes|389 london_knights London Knights|369 medicine_hat_tigers Medicine Hat Tigers
        |390 mississauga_steelheads Mississauga Steelheads|410 moncton_wildcats Moncton Wildcats|370 moose_jaw_warriors Moose Jaw Warriors
        |391 niagara_icedogs Niagara IceDogs|392 oshawa_generals Oshawa Generals|393 ottawa67s Ottawa 67's
        |394 owen_sound_attack Owen Sound Attack|395 peterborough_petes Peterborough Petes|371 portland_winter_hawks Portland Winterhawks
        |372 prince_albert_raiders Prince Albert Raiders|373 prince_george_cougars Prince George Cougars|413 quebec_remparts Quebec Remparts
        |374 red_deer_rebels Red Deer Rebels|375 regina_pats Regina Pats|414 rimouski_oceanic Rimouski Oceanic
        |415 rouyn_noranda_huskies Rouyn-Noranda Huskies|397 saginaw_spirit Saginaw Spirit|416 saintjohn_sea_dogs Saint John Sea Dogs
        |398 sarnia_sting Sarnia Sting|376 saskatoon_blades Saskatoon Blades|399 saultste_marie_greyhounds Soo Greyhounds
        |377 seattle_thunderbirds Seattle Thunderbirds|421 sherbrooke_phoenix Sherbrooke Phoenix|378 spokane_chiefs Spokane Chiefs
        |400 sudbury_wolves Sudbury Wolves|379 swift_current_broncos Swift Current Broncos|380 tricity_americans Tri-City Americans
        |418 valdor_foreurs Val-d'Or Foreurs|381 vancouver_giants Vancouver Giants|420 victoria_royals Victoria Royals
        |419 victoriaville_tigres Victoriaville Tigres|367 wenatchee_wild Wenatchee Wild|401 windsor_spitfires Windsor Spitfires
        |383 belleville_bulls Belleville Bulls''',
    'europe': '''62 almtuna_is Almtuna|63 bjorkloven Bjorkloven|64 ik_oskarshamn Oskarshamn|65 ik_pantern IK Pantern
        |67 leksands_if Leksands|68 orebro_hk Orebro|69 rogle_bk Rogle|70 brynas_if Brynas|71 djurgardens_if Djurgarden
        |72 farjestads_bk Farjestad|73 hv71 HV71|74 skalleftea Skelleftea|75 linkopings_hc Linkoping|76 lulea_hf Lulea
        |77 karlskoga Karlskoga|78 modo MODO|79 sodertalje Sodertalje|80 timra Timra|81 frolunda_indians Frolunda
        |82 porin_assat Assat|83 espoo_blues Espoo Blues|84 helsingin_ifk HIFK|85 hpk_hameenlinna HPK|86 tampereen_ilves Ilves
        |87 jokerit Jokerit|88 jyp_jyvaskyla JYP|89 oulun_karpat Karpat|90 rauman_lukko Lukko|91 pelicans_lahti Pelicans
        |92 saipa_lappeenranta SaiPa|93 tampereen_tappara Tappara|94 tps_turku TPS|95 kalpa_hockey_oy KalPa|96 aik AIK
        |97 vaxjo_lakers Vaxjo Lakers|99 kookoo_kouvala KooKoo|101 tingsryd Tingsryd|102 troja_lungby Troja-Ljungby
        |103 vasteras_hk Vasteras|106 kristianstads_ik Kristianstads|112 hc_bolzano Bolzano|113 dornbirner_ec Dornbirn Bulldogs
        |114 graz_99ers Graz 99ers|115 hc_twk_innsbruck Innsbruck|116 ec_kac_klagenfurt Klagenfurt KAC|117 blackwings_linz Black Wings Linz
        |118 ehc_redbull_salzburg Red Bull Salzburg|119 feherfvar_av19 Fehervar|120 upc_vienna_capitals Vienna Capitals
        |121 ec_vsv Villach VSV|122 medvescak_zagreb Medvescak Zagreb|123 hc_orli_znojmo Orli Znojmo
        |124 iclinic_bratislava_capitals Bratislava Capitals|125 hc_pustertal_wolfe Pustertal|126 hk_sz_olimpija Olimpija Ljubljana
        |127 malmo Malmo Redhawks|180 adler_mannheim Adler Mannheim|181 augsburger_panther Augsburger Panther
        |182 dusseldorfer_eg Dusseldorfer EG|183 eisbaren_berlin Eisbaren Berlin|184 erc_ingolstadt ERC Ingolstadt
        |187 bremerhaven Bremerhaven|189 iserlohn_roosters Iserlohn Roosters|190 kolner_haie Kolner Haie
        |191 krefeld_pinguine Krefeld Pinguine|192 thomas_sabo_ice_tigers Nurnberg Ice Tigers|193 straubing_tigers Straubing Tigers
        |194 wolfsburg_grizzly_adams Grizzlys Wolfsburg|196 ehc_munchen Red Bull Munchen|197 schwenninger Schwenninger Wild Wings
        |199 bietigheim_steelers Bietigheim Steelers|200 lowen_frankfurt Lowen Frankfurt|201 ostersunds_ik Ostersunds
        |202 vorarlberg_pioneers Vorarlberg Pioneers|203 asiago Asiago|204 nybro_if Nybro Vikings|206 hc_kalmar Kalmar
        |279 hc_dukla_jihlava Dukla Jihlava|280 bili_tygri_liberec Liberec|283 hc_skoda_plzen Skoda Plzen|284 hc_litvinov Litvinov
        |285 hc_pojistovna_pardubice Pardubice|286 hk_mountfield Mountfield|287 hc_ocelari_trinec Trinec|290 hc_sparta_praha Sparta Praha
        |291 hc_vitkovice_steel Vitkovice|292 pirati_chomutov Chomutov|293 psg_zlin Zlin|294 bk_mlada_boleslav Mlada Boleslav
        |295 hc_kometa_brno Kometa Brno|296 hc_olomouc Olomouc|298 hc_slovan_bratislava Slovan Bratislava|299 gks_katowice GKS Katowice
        |300 stavangers_oilers Stavanger Oilers|301 valerenga_if Valerenga|305 hc_energie_karlovy_vary Karlovy Vary
        |306 cardiff_devils Cardiff Devils|307 comarch_cracovia Cracovia|308 nottingham_panthers Nottingham Panthers
        |310 yunost_minsk Yunost Minsk|311 rouen_dragons Rouen Dragons|319 hc_davos Davos|320 ehc_biel Biel|321 ev_zug Zug
        |322 fribourg_gotteron Fribourg-Gotteron|323 geneve_servette Geneve-Servette|326 hc_lugano Lugano|327 kloten_flyers Kloten
        |328 rapperswill_jona_lakers Rapperswil-Jona Lakers|329 sc_bern Bern|330 sc_langnau SCL Tigers|331 zsc_lions ZSC Lions
        |333 rungsted_ishockey Rungsted|334 frisk_asker Frisk Asker|337 sonderjyske_vojens SonderjyskE|338 jkh_gks_jastrzebie JKH Jastrzebie
        |339 hc_donbass_donetsk Donbass Donetsk|340 hc_ajoie Ajoie
        |198 bremerhaven Bremerhaven|315 hc_pojistovna_pardubice Pardubice|316 frolunda_indians Frolunda
        |317 kalpa_hockey_oy KalPa|325 hc_davos Davos''',
    'national': '''34 austria Austria|35 belarus Belarus|36 canada Canada|37 czechrepublic Czechia|38 greatbritain Great Britain
        |39 finland Finland|40 france France|41 germany Germany|42 italy Italy|43 japan Japan|44 kazakstan Kazakhstan|45 latvia Latvia
        |46 norway Norway|47 poland Poland|48 russia Russia|49 slovakia Slovakia|50 sweden Sweden|51 switzerland Switzerland
        |52 ukraine Ukraine|53 usa USA|108 denmark Denmark|109 china China|110 southkorea South Korea|128 hungary Hungary''',
    'worldcup': '''54 wc_canada Canada (World Cup)|55 wc_czechrepublic Czechia (World Cup)|56 wc_europe Europe (World Cup)
        |57 wc_finland Finland (World Cup)|58 wc_northamerica North America (World Cup)|59 wc_russia Russia (World Cup)
        |60 wc_sweden Sweden (World Cup)|61 wc_usa USA (World Cup)''',
    'classic': '''30 east East All-Stars|31 west West All-Stars|349 hartford_whalers Hartford Whalers
        |350 minnesota_north_stars Minnesota North Stars|351 quebec_nordiques Quebec Nordiques''',
}
_FOLDER_ONLY = {
    'ahl': 'binghamton Binghamton',
    'chl': 'chicoutimi_sagueeneens Chicoutimi Sagueneens|kootenay_ice Kootenay Ice',
    'europe': '''aalborg_pirates Aalborg Pirates|belfast_giants Belfast Giants|grenoble_bruleurs_de_loups Grenoble
        |hamburg_freezers Hamburg Freezers|hc_ambri_piotta Ambri-Piotta|hc_kosice Kosice
        |hc_motor_ceske_budejovice Ceske Budejovice|ik_rbk IK RBK|jukurit Jukurit|karlskona Karlskrona|lausanne Lausanne
        |mora_ik Mora|rytiri_kladno Kladno|sport_vaasan Vaasan Sport|vasterviks_ik Vastervik|vita_hasten Vita Hasten''',
    'national': 'slovenia Slovenia',
}
_DIVISIONS = {d: d.title() + ' All-Stars' for d in ('atlantic', 'central', 'metropolitan', 'pacific')}
# Folder names that are another spelling of a team above.
_ALIASES = {'elmirajackals': 'elmira_jackals', 'kelownarockets': 'kelowna_rockets', 'saginawspirit': 'saginaw_spirit',
            'skalleftea_aik': 'skalleftea', 'skellefteaaik': 'skalleftea', 'almtuna': 'almtuna_is',
            'ottawasixtyseven': 'ottawa67s'}
_LEAGUES = ('nhl', 'ahl', 'echl', 'chl', 'europe', 'national', 'worldcup', 'classic')


def _other_teams():
    labels, league, numbers = {}, {}, {}
    for key, block in _OTHER_TABLE.items():
        for item in block.split('|'):
            number, slug, name = item.strip().split(' ', 2)
            numbers[int(number)] = slug
            labels[slug] = name.strip()
            league[slug] = key
    for slug, name in _DIVISIONS.items():
        labels[slug], league[slug] = name, 'classic'
    for slug, name in (('elmira_jackals', 'Elmira Jackals'), ('alaska_aces', 'Alaska Aces'),
                       ('hamilton_bulldogs', 'Hamilton Bulldogs'), ('north_american_juniors', 'North American Juniors'),
                       ('world_prospects', 'World Prospects'), ('lake_erie', 'Lake Erie'), ('stjohns', "St. John's"),
                       ('stockton', 'Stockton')):
        labels[slug] = name
        league[slug] = 'chl' if slug in ('hamilton_bulldogs', 'north_american_juniors', 'world_prospects') else (
            'echl' if slug in ('elmira_jackals', 'alaska_aces') else 'ahl')
    # teams the game has folders for and no readable logo number
    for key, block in _FOLDER_ONLY.items():
        for item in block.split('|'):
            slug, name = item.strip().split(' ', 1)
            labels[slug], league[slug] = name, key
    return labels, league, numbers


_OTHER_LABEL, _OTHER_LEAGUE, _OTHER_NUMBER = _other_teams()
_NUMBER_TEAM = dict(_OTHER_NUMBER)
_NUMBER_TEAM.update({(base if base < 30 else base + 2): abbr for abbr, base in TEAM_LOGO_INDEX.items()})

_LEAGUE_FOLDERS = {'ahl': 'ahl', 'echl': 'echl', 'chl': 'chl', 'champions': 'europe', 'ebel': 'europe',
                   'elite_czech': 'europe', 'elite_finnish': 'europe', 'elite_german': 'europe', 'elite_swedish': 'europe',
                   'elite_swiss': 'europe', 'norway': 'europe', 'international': 'national', 'wc': 'worldcup'}
_NOT_TEAMS = frozenset(('common', 'template', 'template_animated', 'shared', 'textile', 'custom', 'legends',
                        'mascots_east', 'mascots_west', 'spengler'))


def nhl_folders(team):
    """The names the game's files use for an NHL team's folder, the usual one first."""
    return _NHL[team][2] if team in _NHL else ()


def team_label(team):
    """The team list's name for an id, or ''."""
    if team in _NHL:
        return _NHL[team][1]
    return _OTHER_LABEL.get(team) or _words(team).title()


def _short_team(team):
    if team in _NHL:
        return _NHL[team][0]
    return team_label(team) if team else ''


def _team_rank(team):
    if not team:
        return (len(_LEAGUES) + 1, '')
    if team in _NHL:
        return (0, _NHL[team][1])
    league = _OTHER_LEAGUE.get(team)
    return (_LEAGUES.index(league) if league else len(_LEAGUES), team_label(team))


def _folder_team(league, folder):
    """The team a league folder stands for, or ''. Teams the table does not know keep their folder name."""
    if folder in _NOT_TEAMS or not folder:
        return ''
    folder = _ALIASES.get(folder, folder)
    if league == 'nhl':
        return _NHL_BY_FOLDER.get(folder) or (folder if folder in ('east', 'west') or folder in _DIVISIONS else '')
    return folder


# team names written as one word ("tricityamericans")
_ALIASES.update({s.replace('_', ''): s for s in _OTHER_LABEL if '_' in s and s.replace('_', '') not in _ALIASES})
_SPELLINGS = frozenset({s for s in _OTHER_LABEL if '_' in s} | set(_ALIASES))
# first word of a spelled-out name -> how many words such names have, longest first
_STARTS = {}
for _name in _SPELLINGS:
    _STARTS.setdefault(_name.split('_')[0], set()).add(_name.count('_') + 1)
_STARTS = {word: tuple(sorted(lengths, reverse=True)) for word, lengths in _STARTS.items()}
del _name
_SINGLE = {s: s for s in _OTHER_LABEL if '_' not in s and s not in ('east', 'west') and _OTHER_LEAGUE.get(s) != 'national'
           and s not in _DIVISIONS and s not in ('canada', 'ontario', 'iowa', 'manitoba', 'providence', 'cleveland', 'malmo')}
_TOKEN = re.compile(r'^([a-z]+?)(\d{4})?$')


def _named_team(path):
    """A team spelled out anywhere in a path (folder or file name), or ''."""
    tokens = path.replace('/', '_').split('_')
    for i, token in enumerate(tokens):
        for length in _STARTS.get(token, ()):
            slug = '_'.join(tokens[i:i + length])
            if slug in _SPELLINGS:
                return _ALIASES.get(slug, slug)
    for token in tokens:
        if not token:
            continue
        if token in _SINGLE:
            return token
        match = _TOKEN.match(token)
        word = match.group(1) if match else token.rstrip('23')
        if word in _NHL_BY_FOLDER:
            return _NHL_BY_FOLDER[word]
    return ''


# ---------------------------------------------------------------- technical maps

_MAP_WORDS = frozenset(('normal', 'coeff', 'mask', 'specmask', 'decalmask', 'macromask', 'ambient', 'ao', 'bentnormal',
                        'alpha', 'breakup', 'animglow', 'weave', 'lrv', 'emissive', 'matte', 'occlusion', 'cavity',
                        'height', 'roughness', 'noise', 'width', 'gloss', 'radiositynormaltexture',
                        'staticdirectiontexture', 'staticirradiancetexture', 'staticskyvisibilitydata', 'tx'))
_RECOLOR = re.compile(r'recolor\d*$')


def _is_map(path, leaf):
    """True for a helper map (normal, mask, lighting...), False for a picture a player sees."""
    if not path.startswith(('content/', 'levels/', 'systems/')):
        return False
    tokens = leaf.split('_')
    while len(tokens) > 1 and (tokens[-1].isdigit() or tokens[-1] in ('array', 'packed')):
        tokens.pop()
    last = tokens[-1]
    if last == 'color':
        return False
    return last in _MAP_WORDS or bool(_RECOLOR.match(last)) or 'normal' in tokens[-3:]


# ---------------------------------------------------------------- where a folder belongs

_SIZE_WORDS = {'extralargemono': ('extra large, one colour', 0), 'large': ('large', 1), 'largemono': ('large, one colour', 1),
               'largestylized': ('large, styled', 1), 'medium': ('medium', 2), 'mediumglossy': ('medium, glossy', 2),
               'mediummono': ('medium, one colour', 2), 'mediumstylized': ('medium, styled', 2), 'small': ('small', 3),
               'smallglossy': ('small, glossy', 3), 'smallstylized': ('small, styled', 3), 'extrasmall': ('extra small', 4),
               'extrasmallmono': ('extra small, one colour', 4), 'bluestylized': ('blue, styled', 3),
               'size512': ('large', 1), 'size256': ('medium', 2), 'size64': ('small', 3)}
_BRANDS = {'adidas': 'Adidas', 'rbk': 'Reebok', 'nineties': '90s'}
_NUMBER_WORDS = {'one': '1', 'two': '2', 'three': '3', 'four': '4', 'five': '5', 'six': '6', 'seven': '7', 'eight': '8',
                 'nine': '9', 'ten': '10', 'eleven': '11', 'twelve': '12', 'thirteen': '13', 'fourteen': '14',
                 'fifteen': '15', 'sixteen': '16', 'seventeen': '17', 'eighteen': '18', 'nineteen': '19', 'twenty': '20',
                 'twentyone': '21', 'twentytwo': '22', 'twentythree': '23', 'twentyfour': '24', 'twentyfive': '25'}
_GEAR = {'stick': 'stick', 'helmet': 'helmet', 'mask': 'helmet', 'glove': 'gloves', 'gloves': 'gloves',
         'skate': 'skate', 'skates': 'skate', 'pant': 'pants', 'casual': 'casual'}


def _ui_folder(parts):
    """(category, group, extra) for a ui/textures/common/... folder; parts start after 'common'."""
    top = parts[0] if parts else ''
    sub = parts[1] if len(parts) > 1 else ''
    if top == 'teamlogos':
        if sub.startswith('hutcard') or sub == 'hutnationsofhockey':
            return 'logos', 'card'
        if 'stylized' in sub or 'mono' in sub or 'glossy' in sub:
            return 'logos', 'styled'
        return 'logos', 'team'
    if top == 'leaguelogos':
        return 'logos', 'league'
    if top in ('logos', 'countryflags', 'sponsors'):
        return 'logos', 'misc'
    if top.startswith('teamjerseys'):
        return 'jerseys', 'menu'
    if top in ('playerportraits', 'playerportraitstoast', 'guestportraits'):
        return 'players', 'portraits'
    if top == 'coachportraits':
        return 'players', 'coaches'
    if top == 'arenas':
        return 'arenas', 'pictures'
    if top.startswith('creationzone'):
        if sub == 'nhl_logos':
            return 'logos', 'styled'
        if sub == 'equipment':
            return 'create', 'equipment'
        if sub == 'arena':
            return 'create', 'arena'
        if sub == 'appearance':
            return 'create', 'appearance'
        if sub == 'logos':
            return 'create', 'logopics'
        return 'create', 'misc'
    if top == 'chyron':
        if sub.startswith('portraits'):
            return 'players', 'portraits'
        if sub == 'album_covers':
            return 'menus', 'misc'
        return 'boards', 'tv'
    if top in ('overlays', 'scoreclock', 'ticker', 'sponsoroverlay'):
        return 'boards', 'tv'
    if top == 'widgets' and sub in ('scoreclock', 'lowerthird', 'powerplay', 'endofperiod'):
        return 'boards', 'tv'
    if top == 'cards':
        return 'hut', 'cards'
    if top == 'ultimateteam':
        if sub in ('packopen', 'rewarddescription', 'wochutrewardpacks'):
            return 'hut', 'packs'
        if sub in ('rivals', 'rush', 'squadbattles', 'livemoments', 'objectives'):
            return 'hut', 'rivals'
        return 'hut', 'misc'
    if top == 'resort':
        return 'hut', 'packs' if sub.startswith('lootbags') else 'rivals'
    if top in ('battlepass', 'seasonal', 'competitiveseasons', 'draftmode', 'livemoments'):
        return 'hut', 'rivals'
    if top in ('marketplace', 'vanitymarketplace', 'specialcharacter', 'playercard'):
        return 'hut', 'misc'
    if top in ('bgs', 'tiles', 'homepage', 'mainmenu', 'teamselect', 'playnow', 'highlights'):
        return 'menus', 'backgrounds'
    if top == 'playerbanners':
        return 'menus', 'banners'
    if top in ('icons', 'xfactors', 'arrows', 'logo'):
        return 'menus', 'icons'
    if top in ('beapro', 'awards', 'playoffsmode', 'playofftrees', 'scouting', 'morale'):
        return 'menus', 'career'
    if top in ('tutorial', 'ftue', 'loading', 'loadingcog', 'videos'):
        return 'menus', 'help'
    return 'menus', 'misc'


def _folder(folder):
    """(category, group, team) from a slot's folder. Numbered and per-file rules are applied on top of this."""
    p = folder.split('/')
    p += [''] * (6 - len(p))
    if folder.startswith('ui/textures/common'):
        cat, group = _ui_folder(folder.split('/')[3:])
        return cat, group, ''
    if folder.startswith('ui/'):
        return ('menus', 'buttons', '') if folder.startswith('ui/textures/ps4/') else ('menus', 'misc', '')
    if p[:2] == ['content', 'character']:
        kind = p[2]
        if kind == 'skater':
            where = p[3]
            if where == 'league':
                league, name = p[4], p[5]
                if league == 'custom':
                    return 'create', 'uniform', ''
                if league == 'nhl':
                    team = _folder_team('nhl', name)
                elif league in _LEAGUE_FOLDERS:
                    team = _folder_team(_LEAGUE_FOLDERS[league], name)
                else:
                    team = ''
                return 'jerseys', 'uniform', team
            if where == 'goalie':
                return 'gear', 'goalie', _named_team(folder) if '/nhl/' in folder + '/' else ''
            if where == 'referee':
                return 'gear', 'referee', ''
            if where == 'player':
                return 'gear', _GEAR.get(p[4], 'misc'), ''
            if where == 'shared':
                if p[4] == 'head':
                    return 'players', 'faces' if p[5] == 'licensed' else 'generic', ''
                return 'players', 'misc', ''
            return 'gear', 'misc', ''
        if kind == 'mascot':
            team = _named_team(folder) if 'licensed' in p else ''
            return 'crowd', 'flags' if p[3] == 'flag' else 'mascots', team
        if kind == 'crowd':
            if p[3] == 'chair':
                return 'arenas', 'seats', _named_team(folder)
            if '/fonts' in folder:
                return 'fonts', 'misc', ''
            group = {'outfit': 'fans', 'prop': 'signs', 'head': 'heads'}.get(p[3], 'signs')
            tail = folder.split('/')[4:]
            if 'licensed' in tail:
                tail = tail[tail.index('licensed') + 1:]
                if len(tail) > 1 and tail[0] in _LEAGUE_FOLDERS:
                    return 'crowd', group, _folder_team(_LEAGUE_FOLDERS[tail[0]], tail[1])
                if len(tail) > 1 and tail[0] == 'nhl':
                    return 'crowd', group, _folder_team('nhl', tail[1])
            return 'crowd', group, _named_team('/'.join(tail))
        if kind == 'bench':
            if p[3] == 'shared' and p[5] == 'licensed':
                return 'players', 'faces', ''
            return 'players', 'coaches', ''
        if kind == 'slc':
            return 'crowd', 'staff', ''
        return 'players', 'misc', ''
    if p[:2] == ['content', 'worlds']:
        area, sub = p[2], p[3]
        team = _named_team(folder)
        if area == 'rink':
            leaf_folder = folder.rsplit('/', 1)[-1]
            return ('arenas', 'centerice', '') if leaf_folder in ('centerlogo', 'centerline') else ('arenas', 'ice', '')
        if area == 'dashers':
            return 'boards', 'dashers', ''
        if area == 'powerring':
            return 'boards', 'ribbon', team
        if area == 'scoreboard':
            return 'boards', 'scoreboard', team
        if area == 'entrance':
            return 'arenas', 'entrance', team
        if area == 'puck':
            return 'gear', 'puck', ''
        if area == 'stadiums':
            return 'arenas', 'lighting', team
        if area == 'textures':
            if sub in ('boards', 'adboard'):
                return 'boards', 'dashers', ''
            if sub == 'scoreboard':
                return 'boards', 'scoreboard', ''
            if sub == 'ice':
                return 'arenas', 'ice', ''
            return 'arenas', 'building', ''
        if area == 'wipes':
            return 'boards', 'tv', ''
        return 'arenas', 'building', team
    if p[:3] == ['content', 'common', 'logo']:
        name = p[3]
        if name.startswith('font_'):
            return 'fonts', 'logo', ''
        if name in ('states', 'provinces', 'sc', 'common', 'chelebrities'):
            return 'create', 'logotex', ''
        if name == 'echl':
            return 'logos', 'jerseylogo', _folder_team('echl', p[4])
        team = _named_team(name)
        return ('logos', 'jerseylogo', team) if team else ('create', 'logotex', '')
    if folder.startswith('content/effects'):
        return 'other', 'effects', ''
    if folder.startswith('content/nis'):
        return 'other', 'cutscenes', ''
    return 'other', 'misc', ''


# Numbered files that carry a team number: (folder prefix, pattern).
_NUMBERED = (
    ('ui/textures/common/teamlogos/', re.compile(r'^t(?:_bronze_|_silver_|_gold_)?(\d+)(?:_alternate)?$')),
    ('ui/textures/common/creationzone', re.compile(r'^t(\d+)$')),
    ('ui/textures/common/teamjerseys', re.compile(r'^jersey_\d+_(\d+)_')),
    ('ui/textures/common/teamselect/', re.compile(r'^t(\d+)$')),
    ('ui/textures/common/arenas', re.compile(r'^a(\d+)$')),
    ('content/worlds/rink/textures/centerl', re.compile(r'^ice_center(?:logo|line)_(\d+)_')),
    ('content/worlds/rink/textures/hotspot', re.compile(r'^ice_hotspot_\d+_(\d+)_')),
    ('content/worlds/dashers/graphics/', re.compile(r'^nhl_dasher_(?:team|intro)_(\d+)$')),
)
# Folders where the file name, not the folder, spells the team.
_NAMED_IN_FILE = ('content/worlds/puck/', 'content/worlds/textures/', 'content/worlds/components/',
                  'content/character/crowd/prop/', 'content/character/skater/goalie/')


def _place(slot):
    """(category, group, team, is_map, folder, leaf) for a lower-cased slot."""
    folder, _, leaf = slot.rpartition('/')
    cat, group, team = _folder(folder)
    return _file_rules(slot, folder, leaf, cat, group, team)


def _file_rules(slot, folder, leaf, cat, group, team):
    if cat == 'jerseys' and group == 'uniform':
        if leaf.startswith('font_'):
            cat, group = 'fonts', 'uniform'
        elif leaf.startswith(('pant_', 'sock_', 'branding_pant', 'branding_sock')):
            group = 'pants'
    for prefix, pattern in _NUMBERED:
        if slot.startswith(prefix):
            match = pattern.match(leaf)
            if match:
                team = _NUMBER_TEAM.get(int(match.group(1)), '')
            break
    if not team and slot.startswith(_NAMED_IN_FILE):
        team = _named_team(leaf)
    return cat, group, team, _is_map(slot, leaf), folder, leaf


# ---------------------------------------------------------------- readable names

def _words(text):
    return ' '.join(t for t in str(text).split('_') if t)


def _cap(text):
    return text[:1].upper() + text[1:]


def _join(*pieces):
    return _cap(', '.join(p for p in pieces if p))


_DROP = frozenset(('color', 'textures', 'texture', 'mascot', 'content', 'crowd', 'player', 'logo', 'licensed', 'unisex',
                   'nohotspot', 'ui'))
_THINGS = {'jersey': 'jersey', 'branding_jersey': 'jersey logos and stripes', 'font': 'names and numbers',
           'pant': 'pants', 'branding_pant': 'pants logos and stripes', 'sock': 'socks', 'branding_sock': 'sock logos',
           'helmetlogo': 'helmet logo'}
_MAP_NAMES = {'coeff': 'shine map', 'normal': 'normal map', 'bentnormal': 'bent normal map', 'ambient': 'shadow map',
              'ao': 'shadow map', 'mask': 'mask', 'specmask': 'shine mask', 'alpha': 'cut-out map'}
# words the game writes run together or short
_SPELL = {'casualhats': 'casual hat', 'casualtops': 'casual top', 'casualpants': 'casual pants', 'goaliestick': 'goalie stick',
          'goaliepants': 'goalie pants', 'casualhatsgoalie': 'goalie casual hat', 'facemask': 'face mask',
          'facemasks': 'face mask', 'sticktape': 'stick tape', 'stickshafttape': 'stick shaft tape',
          'skaterintroanim': 'skater intro', 'goalieintroanim': 'goalie intro', 'beardstyle': 'beard style',
          'beardcolour': 'beard colour', 'eyecolour': 'eye colour', 'skateguards': 'skate guards',
          'visortint': 'visor tint', 'faceprotector': 'face protector', 'socktuck': 'sock tuck',
          'specialcharacter': 'special character', 'trophybig': 'large trophy', 'goalhorn': 'goal horn',
          'goalhorncustom': 'custom goal horn', 'goalsong': 'goal song', 'goalcelebration': 'goal celebration',
          'nationalanthems': 'national anthem', 'haircolor': 'hair colour', 'heads': 'head', 'logos': 'logo',
          'centericeline': 'center ice line', 'attributes': 'attribute', 'clubbanners': 'club banner',
          'trophybearer': 'trophy bearer', 'cameraman': 'camera operator', 'boothofficial': 'booth official',
          'groundcrew': 'ground crew', 'outdoorgroundcrew': 'outdoor ground crew', 'ccm': 'CCM', 'stx': 'STX',
          'bauer': 'Bauer', 'warrior': 'Warrior', 'vaughn': 'Vaughn', 'reebok': 'Reebok', 'easton': 'Easton',
          'sherwood': 'Sher-Wood', 'graf': 'Graf', 'nhl': 'NHL', 'ahl': 'AHL', 'chl': 'CHL', 'echl': 'ECHL', 'eashl': 'EASHL',
          'hut': 'HUT', 'bap': 'Be a Pro', 'fr': 'French', 'de': 'German', 'fi': 'Finnish', 'se': 'Swedish',
          'ru': 'Russian', 'cz': 'Czech', 'xp': 'XP', 'esrb': 'ESRB', 'jofa': 'Jofa', 'bg': 'background',
          'intl': 'international', 'colorable': 'colourable', 'inuse': 'in use', 'lockerroom': 'locker room',
          'topscorer': 'top scorer', 'lootbag': 'loot bag', 'livemoments': 'live moments', 'tilebackground': 'tile background',
          'uniformstyle': 'uniform style', 'halfmask': 'half mask', 'facegear': 'face gear',
          'toquepompom': 'pom-pom toque', 'toqueslouchy': 'slouchy toque', 'capcurved': 'curved cap', 'capflat': 'flat cap',
          'truckercurved': 'curved trucker cap', 'cadetcurved': 'curved cadet cap', 'trackpants': 'track pants',
          'cargopants': 'cargo pants', 'dresspants': 'dress pants', 'trainingjacket': 'training jacket',
          'winterparka': 'winter parka', 'jerseyhood': 'jersey hoodie', 'jerseycasual': 'casual jersey',
          'arenaeffectsoniceprojections': 'on-ice projection'}
# team pictures whose file name says little; what they are was seen in the pictures themselves
_TEAM_THINGS = (('logos_conference_', 'press conference wall'), ('bap_logos_lockerroom_', 'locker room logos, Be a Pro'),
                ('crowd_prop_team_', 'fan cap and foam finger'))
_PIXELS = re.compile(r'^\d+x\d+$')
_GLUED = re.compile(r'^([a-z]{3,}?)(\d+)$')


def _team_words(team):
    if not team:
        return frozenset()
    if team in _NHL:
        return set(_NHL[team][2])
    return set(team.split('_')) | {team.replace('_', ''), team}


def _spell(token):
    match = _GLUED.match(token)
    if match:
        return _SPELL.get(match.group(1), match.group(1)) + ' ' + match.group(2)
    return _SPELL.get(token) or _NUMBER_WORDS.get(token) or token


def _rest(leaf, drop):
    """A file name's words without the ones already said, map endings spelled out."""
    out = []
    for token in leaf.split('_'):
        if not token or token in drop or token in _DROP:
            continue
        if _RECOLOR.match(token):
            token = 'colour layer ' + token[7:] if token[7:] else 'colour layer'
        out.append(_MAP_NAMES.get(token) or _spell(token))
    return ' '.join(out)


def _sheet(text):
    """A trailing sheet number reads as "part N"; "array" says nothing to a player."""
    words = [w for w in text.split() if w != 'array']
    if words and words[-1].isdigit():
        words[-1:] = ['part ' + words[-1]]
    elif len(words) > 1 and words[0].isdigit():
        words[0] = 'part ' + words[0]
    return ' '.join(words)


def _uniform_label(short, folder, leaf, team):
    parts = folder.split('/')[5:]
    brand = next((_BRANDS[x] for x in parts if x in _BRANDS), '')
    version = next((x for x in reversed(parts) if x in _NUMBER_WORDS or x in ('home', 'away')), '')
    if version in ('home', 'away'):
        version_name = version
    else:
        version_name = ('style ' + _NUMBER_WORDS[version]) if version else ''
    if leaf.startswith('branding_'):
        kind = '_'.join(leaf.split('_')[:2])
    else:
        kind = leaf.split('_', 1)[0]
    used = set(kind.split('_')) | set(folder.split('/')[3:]) | _team_words(team) | set(_BRANDS)
    thing = _THINGS.get(kind, _words(kind))
    who = short or _words(folder.split('/')[5] if len(folder.split('/')) > 5 else '').title()
    if kind in ('jersey', 'pant') and leaf.endswith('_base_color'):
        return _join(f'{who} {thing}'.strip(), version_name, brand, 'without logos')
    return _join(f'{who} {thing}'.strip(), version_name, brand, _sheet(_rest(leaf, used)))


def _jersey_picture_label(short, folder, leaf):
    size = {'teamjerseysxl': 'large', 'teamjerseysxs': 'small'}.get(folder.rsplit('/', 1)[-1], '')
    match = re.match(r'^jersey1?_(\d+)_(\d+)_(\d+)(?:_(\d+))?$', leaf)
    if not match:
        return _join(f'{short} jersey picture'.strip(), size, _rest(leaf, set()))
    kit, number, third, fourth = match.groups()
    look = fourth if fourth is not None else third
    view = '' if fourth is None or third == '0' else 'back with name ' + third
    look_name = {'0': 'home', '1': 'away'}.get(look, 'look ' + look)
    who = f'{short} jersey' if short else f'Jersey {number}'
    return _join(who, look_name, view, 'set ' + str(int(kit) + 1), 'second copy' if fourth is None else '', size)


def _crowd_label(short, folder, leaf, group, team):
    parts = folder.split('/')
    sex = next((x for x in ('female', 'male') if x in parts or x in leaf.split('_')), '')
    used = _team_words(team) | {'female', 'male', 'prop', 'outfit', 'head'}
    if group == 'fans':
        kind = next((x for x in ('jersey', 'tshirt', 'hoody', 'casualjacket') if x in leaf.split('_')), '')
        kind_name = {'tshirt': 'T-shirt', 'hoody': 'hoodie', 'casualjacket': 'jacket'}.get(kind, kind or 'clothes')
        return _join(f'{short} fan {kind_name}'.strip(), sex, _rest(leaf, used | {kind}))
    if group == 'heads':
        return _join(f'{short} fan face {_rest(leaf, used)}'.strip(), sex)
    if group == 'signs' and '/sign/' in folder + '/':
        return _join(f'{short} fan sign'.strip(), _rest(leaf, used | {'sign'}))
    return ''


def _generic_label(short, folder, leaf, team):
    """Any other file: its own words, plus the folder words needed to tell it from its neighbours."""
    parts = folder.split('/')
    top = parts[-1]
    if short:
        if top == 'nhl_logos':
            return _join(f'{short} logo', 'Create zone', 'large' if '/creationzone_xl/' in folder else '')
        for start, thing in _TEAM_THINGS:
            if leaf.startswith(start) and leaf.endswith('_color'):
                return f'{short} {thing}'
    used = set(_team_words(team))
    rest = _rest(leaf, used)
    extra = []
    for part in parts[-3:]:
        if part in _SIZE_WORDS:
            if _SIZE_WORDS[part][0] not in leaf.split('_'):
                extra.append(_SIZE_WORDS[part][0])
        elif part in ('left', 'right', 'home', 'away') and part not in leaf.split('_'):
            extra.append(part)
        elif part == 'female' and 'female' not in leaf.split('_'):
            extra.append(part)
        elif part.endswith('_xl') and not part.startswith('creationzone'):
            extra.append('extra large')
        elif part.endswith('_thumbnail'):
            extra.append('thumbnail')
        elif _PIXELS.match(part):
            extra.append(part)
        elif part.startswith('bap_'):
            extra.append('Be a Pro')
    if folder.startswith('ui/textures/common/creationzone_xl'):
        extra.append('large')
    numbers = [part for part in parts[-2:] if part.isdigit() and part not in leaf.split('_')]
    if numbers:
        extra.append('set ' + ' '.join(numbers))
    short_name = not rest or len(rest) < 4 or rest.split()[0].isdigit()
    if short_name and top not in _SIZE_WORDS:
        where = next((x for x in reversed(parts) if x not in ('textures', 'common') and not x.isdigit()), top)
        where = _spell(where) if '_' not in where else _words(where)
        if where != rest:
            rest = f'{where} {rest}'.strip()
    return _join(f'{short} {rest}'.strip(), ', '.join(extra))


def _label(slot, cat, group, team, is_map, folder, leaf):
    short = _short_team(team)
    parts = folder.split('/')
    top = parts[-1]
    number = re.search(r'\d+', leaf)
    if cat == 'jerseys' and group == 'menu':
        return _jersey_picture_label(short, folder, leaf)
    if folder.startswith('content/character/skater/league/custom/'):
        number = re.search(r'custom_(\d+)', folder)
        brand = next((_BRANDS[x] for x in parts if x in _BRANDS), '')
        kind = parts[5] if len(parts) > 5 else 'jersey'
        used = set(parts) | {'custom', number.group(1) if number else ''} | set(_BRANDS) | set(kind.split('_'))
        return _join(f'Custom {_words(kind)} {number.group(1) if number else ""}'.strip(), brand,
                     _sheet(_rest(leaf, used)))
    if folder.startswith('content/character/skater/league/'):
        return _uniform_label(short, folder, leaf, team)
    if folder.startswith('ui/textures/common/teamlogos'):
        variant = parts[4] if len(parts) > 4 else ''
        side = parts[5] if len(parts) > 5 else ''
        size = _SIZE_WORDS.get(variant, ('', 0))[0]
        if not size:
            style = variant.replace('hutcard', '') or 'medium'
            size = {'bw': 'card, black and white', 'smalllogo': 'card, small', 'medium': 'card, medium',
                    'rare': 'card', 'croppedteamlogo': 'card, cropped', 'freeagency': 'card, free agency',
                    'heritage': 'card, heritage', 'playoffs': 'card, playoffs', 'stadium': 'card, arena',
                    'winternational': 'card, international', 'hutnationsofhockey': 'card, nations'}.get(style, _words(style))
        card = re.match(r'^t_(bronze|silver|gold)_', leaf)
        who = f'{short} logo' if short else f'Team logo {number.group() if number else leaf}'
        return _join(who, size, card.group(1) if card else '', side and side + ' half',
                     'alternate' if leaf.endswith('_alternate') else '', 'Spengler Cup' if leaf.startswith('spengler') else '')
    if folder.startswith('ui/textures/common/leaguelogos'):
        name = leaf.split('_')[0]
        league = {'l0': 'NHL', 'l1': 'AHL'}.get(name, '')
        variant = parts[4] if len(parts) > 4 else ''
        size = _SIZE_WORDS.get(variant, (variant, 0))[0]
        side = parts[5] if len(parts) > 5 else ''
        return _join(f'{league} league logo' if league else f'League logo {number.group() if number else leaf}',
                     size, side and side + ' half', 'French' if leaf.endswith('_fr') else '')
    if folder.startswith('ui/textures/common/countryflags'):
        return _join(f'Country flag {number.group() if number else leaf}')
    if folder.startswith('ui/textures/common/arenas'):
        return f'{short} arena picture' if short else f'Arena picture {number.group() if number else leaf}'
    if group == 'portraits':
        where = {'playerportraits': '', 'playerportraitstoast': 'pop-up', 'guestportraits': 'guest',
                 'portraits_fe': 'TV, menus', 'portraits_ingame': 'TV, in game'}.get(top, _words(top))
        if re.match(r'^p\d+$', leaf):
            name = leaf[1:]
        else:
            name, where = _words(leaf), where or ('second set' if leaf.isdigit() else '')
        return _join(f'Player portrait {name}', where)
    if top == 'coachportraits':
        return f'Coach portrait {leaf[5:] if leaf.startswith("coach") else leaf}'
    if folder.startswith('content/common/logo/') and cat == 'logos':
        used = _team_words(team) | {'logo', parts[3], 'echl'} | (set(parts[4].split('_')) if len(parts) > 4 else set())
        old = re.search(r'\d{4}$|(?<=[a-z])\d$', parts[3])
        return _join(f'{short} crest', old.group() if old else '', _rest(leaf, used))
    if folder.startswith('content/worlds/puck/') and short:
        return _join(f'{short} puck', 'promo' if top == 'promo' else '')
    if folder.startswith('content/worlds/rink/textures/center'):
        thing = 'center ice logo' if top == 'centerlogo' else 'center line'
        who = f'{short} {thing}' if short else f'{_cap(thing)} {number.group() if number else ""}'
        used = {'ice', 'centerlogo', 'centerline', number.group() if number else ''}
        return _join(who.strip(), _rest(leaf, used))
    if folder.startswith('content/worlds/rink/textures/hotspot'):
        match = re.match(r'^ice_hotspot_(\d+)_(\d+)', leaf)
        if match:
            who = f'{short} ice marking' if short else f'Ice marking for team {match.group(2)}'
            return _join(who, 'spot ' + match.group(1))
    if folder.startswith('content/worlds/dashers/graphics/') and short:
        kind = {'intros': 'intro', 'wraps': 'wrap', 'logos': 'logo'}.get(top, '')
        used = _team_words(team) | {'nhl', 'dasher', 'intro', 'wrap', 'team', number.group() if number else ''}
        return _join(f'{short} rink board {kind}'.strip(), _rest(leaf, used))
    if folder.startswith('ui/textures/common/teamselect/') and short:
        return f'{short} city picture' if top == 'cities' else f'{short} team picture'
    if '/head/licensed/' in folder and '/mascot/' not in folder and len(parts) >= 2:
        who = _words(parts[-2]).title()
        thing = 'hair' if leaf.startswith('hair_') else 'face'
        bench = 'on the bench' if '/bench/' in folder else ''
        return _join(f'{who} {thing}', bench, _rest(leaf, set(parts[-2].split('_')) | {'head', 'hair'}))
    if folder.startswith('content/character/mascot/'):
        used = _team_words(team) | {'mascot', 'body', 'head', 'flag'}
        kind = parts[3] if len(parts) > 3 else ''
        thing = {'body': 'mascot body', 'head': 'mascot head', 'flag': 'mascot flag', 'drum': 'mascot drum',
                 'skate': 'mascot skate'}.get(kind, 'mascot')
        side = next((x for x in ('home', 'away') if x in parts), '')
        return _join(f'{short} {thing}'.strip(), side, _rest(leaf, used | {side}))
    if folder.startswith('content/character/crowd/'):
        made = _crowd_label(short, folder, leaf, group, team)
        if made:
            return made
    if folder.startswith(('content/worlds/powerring/', 'content/worlds/scoreboard/')):
        thing = 'ribbon board' if group == 'ribbon' else 'scoreboard'
        used = set(leaf.split('_')[:2]) | {parts[-1]} | _team_words(team)
        who = short or _words(parts[-1]).title()
        return _join(f'{who} {thing}'.strip(), _rest(leaf, used))
    return _generic_label(short, folder, leaf, team)


def classify(slot):
    """Where one texture slot belongs: {'cat', 'group', 'team', 'label', 'part'} ('part' is 'main' or 'map')."""
    low = str(slot or '').strip().lower()
    cat, group, team, is_map, folder, leaf = _place(low)
    return {'cat': cat, 'group': group, 'team': team, 'label': _label(low, cat, group, team, is_map, folder, leaf),
            'part': 'map' if is_map else 'main'}


def key(slot):
    """The short id a thumbnail address uses for a slot."""
    return hashlib.sha1(str(slot).encode('utf-8')).hexdigest()[:16]


# ---------------------------------------------------------------- the catalogue

_DIGITS = re.compile(r'\d+')


def _natural(text):
    return _DIGITS.sub(lambda m: m.group().zfill(8), text)


def _order_hint(folder, leaf):
    """Puts the main sizes and looks first inside a group and team."""
    top = folder.rsplit('/', 1)[-1]
    if folder.startswith('ui/textures/common/teamjerseys'):
        match = re.match(r'^jersey_(\d+)_\d+_(\d+)(?:_(\d+))?$', leaf)
        if match:
            kit, third, fourth = match.groups()
            view, look = (int(third), int(fourth)) if fourth is not None else (0, int(third))
            return (0 if top.endswith('xl') else 1 if top == 'teamjerseys' else 2, view, 9 - int(kit), look)
        return (3, 0, 0, 0)
    if folder.startswith('content/character/skater/league/'):
        parts = folder.split('/')
        version = parts[-1]
        brand = 0 if 'adidas' in parts else 1 if 'rbk' in parts else 2
        look = 0 if version == 'home' else 1 if version == 'away' else 2
        base = 1 if '_base_' in leaf else 0         # a base sheet stays as it is in the game: after the colour one
        return (0 if leaf.startswith(('jersey_', 'pant_', 'font_')) else 1, base, brand, look)
    if folder.startswith('content/character/skater/player/'):
        return (2, 1 if '/casual/' in folder else 0, 0, 0)     # named makes before the game's own plain designs
    second = 1 if leaf.endswith('_fr') or top == 'centerline' or top == 'guestportraits' or (top == 'playerportraits' and leaf.isdigit()) else 0
    return (_SIZE_WORDS.get(top, ('', 2))[1], second, 0, 0)


class Catalog:
    """Every scanned slot, placed once and sorted once, so that asking again is quick.

    ``rows`` are the scan's dicts; they are not copied or changed. Names are written only for the rows a query returns.
    """

    def __init__(self, rows):
        folders = {}
        placed = []
        team_ranks = {}
        for row in rows or []:
            slot = str(row.get('slot', ''))
            low = slot.lower()
            folder, _, leaf = low.rpartition('/')
            base = folders.get(folder)
            if base is None:
                base = folders[folder] = _folder(folder)
            cat, group, team, is_map, _f, _l = _file_rules(low, folder, leaf, *base)
            rank = team_ranks.get(team)
            if rank is None:
                rank = team_ranks[team] = _team_rank(team)
            area = (row.get('w', 0) or 0) * (row.get('h', 0) or 0)
            # NHL teams, then other teams, then the rest; inside each, the main look of every team comes first
            tier = 0 if rank[0] == 0 else 1 if team else 2
            sort = (is_map, _CAT_RANK[cat], _GROUP_RANK[(cat, group)], tier, _order_hint(folder, leaf), rank, -area,
                    _natural(low))
            placed.append((sort, (cat, group, team, is_map), low, row))
        placed.sort(key=lambda item: item[0])
        combos = {}
        self._combo = [combos.setdefault(item[1], len(combos)) for item in placed]
        self._combos = list(combos)
        self._low = [item[2] for item in placed]
        self._rows = [item[3] for item in placed]
        self._norm = ['_' + low.replace('/', '_') for low in self._low]
        self._kind = [str(row.get('kind', '')).lower() for row in self._rows]
        self._first = {}                 # (category, group, team) -> its first positions; team None is every team
        for i, index in enumerate(self._combo):
            c, g, t, is_map = self._combos[index]
            if is_map:
                break                    # sorted: every map comes after every main picture
            for place in ((c, g, None), (c, g, t)):
                first = self._first.setdefault(place, [])
                if len(first) < 3:
                    first.append(i)
        self._keys = None
        self._last_text = None

    def __len__(self):
        return len(self._rows)

    def _matching(self, text):
        """Positions that match the search words (None when there are none): suite_texture.search_slots' rules."""
        tokens = str(text or '').lower().split()
        if not tokens:
            return None
        cached = self._last_text
        if cached is not None and cached[0] == tokens:
            return cached[1]
        hits = range(len(self._rows))
        low, norm, kind = self._low, self._norm, self._kind
        for token in tokens:
            if token.startswith('kind:'):
                want = token[5:]
                hits = [i for i in hits if kind[i] == want]
            elif token.endswith('*'):
                stem = token[:-1]
                if '_' in stem or '/' in stem:
                    hits = [i for i in hits if low[i].startswith(stem)]
                else:
                    mark = '_' + stem
                    hits = [i for i in hits if mark in norm[i]]
            else:
                hits = [i for i in hits if token in low[i]]
        self._last_text = (tokens, hits)
        return hits

    def _wanted(self, cat, group, team, maps):
        """Which (category, group, team, is_map) combinations pass the filters."""
        return [(not cat or c == cat) and (not group or g == group) and (not team or t == team) and (maps or not m)
                for c, g, t, m in self._combos]

    def query(self, cat='', group='', team='', text='', maps=False, offset=0, limit=60):
        ok = self._wanted(cat, group, team, maps)
        combo = self._combo
        hits = self._matching(text)
        if hits is None:
            found = [i for i, c in enumerate(combo) if ok[c]]
        else:
            found = [i for i in hits if ok[combo[i]]]
        start = max(0, int(offset or 0))
        page = found[start:start + max(0, int(limit))]
        return {'rows': [self._public(i) for i in page], 'total': len(found)}

    def _public(self, i):
        row, low = self._rows[i], self._low[i]
        cat, group, team, is_map = self._combos[self._combo[i]]
        folder, _, leaf = low.rpartition('/')
        out = dict(row)
        out.update(label=_label(low, cat, group, team, is_map, folder, leaf), team=team, cat=cat, group=group,
                   part='map' if is_map else 'main', key=key(row.get('slot', '')))
        return out

    def facets(self, cat='', group='', team='', text='', maps=False, offset=0, limit=60):
        """Counts for the tiles and lists. Each list ignores its own choice, so the player can switch.

        Categories ignore ``cat`` and ``group``; groups (empty without ``cat``) ignore ``group``; teams ignore ``team``.
        """
        hits = self._matching(text)
        counts = Counter(self._combo if hits is None else map(self._combo.__getitem__, hits))
        cats, groups, teams = Counter(), Counter(), Counter()
        for index, count in counts.items():
            c, g, t, is_map = self._combos[index]
            if is_map and not maps:
                continue
            if not team or t == team:
                cats[c] += count
                if cat and c == cat:
                    groups[g] += count
            if t and (not cat or c == cat) and (not group or g == group):
                teams[t] += count
        return {
            'cats': [{'id': c, 'label': label, 'count': cats[c]} for c, label in CATEGORIES if cats[c]],
            'groups': [{'id': g, 'label': _GROUP_LABEL[(cat, g)], 'count': groups[g]}
                       for g, _label_ in GROUPS.get(cat, ()) if groups[g]],
            'teams': [{'id': t, 'label': team_label(t), 'count': teams[t]} for t in sorted(teams, key=_team_rank)],
        }

    def suggest_teams(self, text):
        """Up to three teams that search words name, best first: [{'id', 'label', 'text'}], text being the words left
        over. File names say "boston", a player says "Bruins", and the search itself only knows file names."""
        tokens = [t for t in str(text or '').lower().split() if ':' not in t and '*' not in t]
        found = []
        for team in sorted({combo[2] for combo in self._combos if combo[2]}, key=_team_rank):
            label = team_label(team)
            words = [w.strip('()') for w in label.lower().split()]
            hit = [t for t in tokens if len(t) > 3 and any(w.startswith(t) for w in words)]
            if hit:
                rest = [t for t in tokens if t not in hit and t not in words]
                found.append((-len(hit), len(found), {'id': team, 'label': label, 'text': ' '.join(rest)}))
        return [item[2] for item in sorted(found, key=lambda item: item[:2])[:3]]

    def tile_pics(self, cat, team=''):
        """Keys of up to two pictures that stand for a category (of one team). The same file name twice is the same
        picture in another size, so only one of those is used."""
        keys, names = [], set()
        for group, at in TILE_PICS.get(cat, ()):
            first = self._first.get((cat, group, team or None), ())
            if at >= len(first):
                continue
            name = self._low[first[at]].rsplit('/', 1)[-1]
            if name not in names and len(keys) < 2:
                names.add(name)
                keys.append(key(self._rows[first[at]].get('slot', '')))
        return keys

    def by_key(self, wanted):
        """The scan row for a key, or None."""
        keys = self._keys
        if keys is None:
            keys = self._keys = {key(row.get('slot', '')): row for row in self._rows}
        return keys.get(str(wanted or ''))

    def paint_parts(self, row):
        """([paint layer rows], cut-out row or None) that sit beside a `..._color` slot; ([], None) for any other."""
        slot = str(row.get('slot', ''))
        if not slot.lower().endswith('_color'):
            return [], None
        stem = slot[:-len('color')]
        layers = [self.by_key(key(f'{stem}recolor{n}')) for n in range(1, 6)]
        return [one for one in layers if one is not None], self.by_key(key(stem + 'alpha'))
