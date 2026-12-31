"""Start the app against MADE-UP data, for the README screenshots.

    py -3.12 tools/screenshot_app.py PORT WORKDIR

It builds two made-up builds and a made-up roster (invented players, no game files, no real saves) in WORKDIR, points the
app at them with the OT24_* variables, and serves the app in the browser at 127.0.0.1:PORT without opening it. Run it from
`source\\`. Used only to take pictures; nothing here is part of the app.
"""
import os
import pathlib
import random
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / 'tests'))

port, work = int(sys.argv[1]), pathlib.Path(sys.argv[2])
work.mkdir(parents=True, exist_ok=True)

from fake_builds import make_build          # noqa: E402
import fake_mods                            # noqa: E402

import fake_gen4b                           # noqa: E402
from overtime_roster.app import suite_bc       # noqa: E402


def game_with_textures(root, count=8):
    """A made-up game: no EA data, only gradients drawn here, stored in the made-up archive format of the tests."""
    w = h = 16
    cas, entries, res_list, chunk_list = bytearray(), [], [], []
    blobs = []
    for i in range(count):
        guid = f'{0x10000 + i:08x}-2222-3333-4444-555555555555'
        rgba = bytearray(w * h * 4)
        for y in range(h):
            for x in range(w):
                o = (y * w + x) * 4
                rgba[o:o + 4] = bytes(((x * 15 + i * 30) % 256, (y * 15 + i * 50) % 256, (60 + i * 25) % 256, 255))
        chunk = suite_bc.encode_image('bc1', bytes(rgba), w, h)
        res = fake_gen4b.texture_res(w=w, h=h, slices=1, mips=1, fmt_byte=0, block_bytes=8, chunk_guid=guid)
        res_list.append({'name': f'content/demo/texture_{i + 1:02d}', 'original_size': len(res), 'type': 5})
        chunk_list.append({'guid': guid, 'logical_offset': 0, 'logical_size': len(chunk)})
        blobs.append(res)
        blobs.append(chunk)
    manifest = fake_gen4b.manifest_bytes(ebx=[], res=res_list, chunks=chunk_list)
    parts = [manifest] + [fake_gen4b.stored_blocks(b) for b in blobs]
    for part in parts:
        entries.append({'patch': 0, 'catalog': 1, 'cas': 0, 'offset': len(cas), 'size': len(part)})
        cas.extend(part)
    toc = fake_gen4b.toc_bytes(bundles=[{'entries': entries}])
    return fake_gen4b.build_root(root, update=True, patch_layer=True, data_toc=toc, data_cas=bytes(cas))


hilals = game_with_textures(work / 'NHL24-PC-v1.0.2')
(hilals / 'nhl24.exe').write_bytes(b'MZ')
(hilals / 'bbport_dlss.dll').write_bytes(b'MZ')
(hilals / 'nvngx_dlss.dll').write_bytes(b'MZ')
(hilals / 'user' / 'home' / '1000' / 'savedata' / 'CUSA37933').mkdir(parents=True, exist_ok=True)
hajdeo = make_build(work / 'NHL24-PC-v0.9.5', 'hajdeo', game=True)
for b in (hilals, hajdeo):
    (b / 'user' / 'texture_override').mkdir(parents=True, exist_ok=True)
    (b / 'user' / 'texture_override' / 'placeholder.dds').write_bytes(b'dds')
# a made-up Centre Ice package for the Mods page: three small files, stock copies written into the made-up game
(work / 'packages').mkdir(exist_ok=True)
PACKAGE = work / 'packages' / 'Demo roster pack.cimspkg'
fake_mods.make_package(PACKAGE, [
    {'path': 'game\\Data\\Gen4b\\a.bin', 'action': 'patch', 'stock_bytes': b'0123456789' * 20,
     'mod_bytes': b'0123456789' + b'XXXX' + b'23456789' * 19 + b'TAIL'},
    {'path': 'game-UPDATE\\Patch\\Gen4b\\new.bin', 'action': 'add', 'mod_bytes': b'a new file'},
    {'path': 'game\\Data\\Gen4b\\b.bin', 'action': 'patch', 'stock_bytes': b'B' * 40, 'mod_bytes': b'C' * 40}],
    name='Demo roster pack', version='2026.12.15')
fake_mods.set_stock(hilals, PACKAGE)
os.environ['OT24_HILALS_ROOT'] = str(hilals)
os.environ['OT24_HAJDEO_ROOT'] = str(hajdeo)
os.environ['OT24_VRAM_ROOT'] = str(work / 'none-vram')
os.environ['OT24_APP_DIR'] = str(work / 'app')
os.environ['OT24_NO_WEBVIEW2'] = '1'

import nhl24_core as core                    # noqa: E402

rnd = random.Random(24)
FIRST = ['Rowan', 'Elliot', 'Mika', 'Tobias', 'Callum', 'Nikolai', 'Dario', 'Felix', 'Jonas', 'Oskar', 'Theo', 'Anders',
         'Marek', 'Lukas', 'Ivan', 'Pavel', 'Soren', 'Henrik', 'Gabriel', 'Mateo', 'Ryan', 'Evan', 'Dmitri', 'Kasper']
LAST = ['Ashby', 'Brennan', 'Castellan', 'Dunmore', 'Everhart', 'Falkner', 'Granger', 'Holloway', 'Iverson', 'Jessop',
        'Kovalenko', 'Lindqvist', 'Marlowe', 'Nygaard', 'Okafor', 'Pemberton', 'Quill', 'Rasmussen', 'Sandoval', 'Thorne',
        'Ulrich', 'Vance', 'Whitlock', 'Yarrow', 'Zielinski', 'Abernathy', 'Bergstrom', 'Calloway', 'Draper', 'Eklund']
TEAMS = [(1, 'ANA', 'Anaheim Ducks', ['#E2621B', '#B39658']), (2, 'WPG', 'Winnipeg Jets', ['#041E42', '#7B7C80']),
         (3, 'BOS', 'Boston Bruins', ['#FFB81C', '#111111']), (4, 'MTL', 'Montreal Canadiens', ['#AF1E2D', '#192168']),
         (5, 'SEA', 'Seattle Kraken', ['#001628', '#99D9D9'])]
TYPES = {'C': ['PLY', 'TWF', 'SNP'], 'LW': ['SNP', 'GRN', 'PWF'], 'RW': ['SNP', 'PLY', 'PWF'], 'LD': ['DFD', 'OFD', 'TWD'],
         'RD': ['DFD', 'OFD', 'TWD'], 'G': ['BUT', 'HYB', 'STD']}
ROLES = {'F': ['Top 6 F', 'Top 9 F', 'Bottom 6 F'], 'D': ['Top 4 D', 'Top 6 D', '7th D'], 'G': ['Starter', 'Backup']}
ATTRS = {'F': ['Speed', 'Acceleration', 'Agility', 'Balance', 'Endurance', 'Wrist shot power', 'Slap shot power', 'Hand-eye',
               'Passing', 'Puck control', 'Deking', 'Stickhandling', 'Offensive awareness', 'Defensive awareness', 'Body checking',
               'Stick checking', 'Faceoffs', 'Discipline', 'Aggression', 'Strength', 'Fighting'],
         }


def build_players():
    players, pid = [], 1000
    for number, code, name, _c in TEAMS:
        spec = ['C'] * 4 + ['LW'] * 4 + ['RW'] * 4 + ['LD'] * 3 + ['RD'] * 3 + ['G'] * 2
        used = set()
        for i, pos in enumerate(spec):
            pid += 1
            grp = 'G' if pos == 'G' else 'D' if pos in ('LD', 'RD') else 'F'
            ovr = max(58, min(91, int(rnd.gauss(76 if i % 4 < 2 else 70, 6))))
            num = next(n for n in rnd.sample(range(2, 98), 60) if n not in used)
            used.add(num)
            first, last = rnd.choice(FIRST), rnd.choice(LAST)
            players.append({
                'id': pid, 'first': first, 'last': last, 'name': f'{first} {last}', 'number': num, 'position': pos,
                'group': grp, 'age': rnd.randint(19, 36), 'birth_year': 1990 + rnd.randint(0, 14),
                'type': rnd.choice(TYPES[pos]), 'type_name': '', 'role': 3, 'role_name': rnd.choice(ROLES[grp]),
                'potential': rnd.choice(['HIGH', 'MED', 'LOW']), 'overall': ovr, 'letter': 'C' if i == 0 else 'A' if i in (1, 4) else '',
                'hand': rnd.choice('LR'), 'team': number, 'team_code': code, 'team_name': name, 'parent': '',
                'dressed': True, 'rostered': True, 'gold': 0, 'silver': []})
    return players


PLAYERS = build_players()
TYPE_NAMES = {'PLY': 'Playmaker', 'TWF': 'Two-way forward', 'SNP': 'Sniper', 'GRN': 'Grinder', 'PWF': 'Power forward',
              'DFD': 'Defensive defenceman', 'OFD': 'Offensive defenceman', 'TWD': 'Two-way defenceman', 'BUT': 'Butterfly',
              'HYB': 'Hybrid', 'STD': 'Stand-up'}
for p in PLAYERS:
    p['type_name'] = TYPE_NAMES[p['type']]
BY_ID = {p['id']: p for p in PLAYERS}


def team_dict(number, code, name, colours, players):
    return {'number': number, 'code': code, 'name': name.split()[-1] if False else name, 'full_name': name, 'short': code,
            'colours': colours, 'league': 'nhl', 'players': players, 'rostered': players, 'dressed_skaters': 18,
            'dressed_goalies': 2, 'lines_editable': True, 'problems': []}


BIO = {'height': 73, 'weight': 195}


def field_value(f, p):
    k = f['key']
    if k in BIO:
        return BIO[k]
    if k in p:
        return p[k]
    if f['kind'] == 'int':
        return int(rnd.randint(max(f['low'], 60), min(f['high'], 92))) if f['section'] == 'attributes' else f['low']
    if f['kind'] == 'choice':
        return f['options'][0]['value']
    if f['kind'] == 'date':
        return f'{p["birth_year"]}-04-12'
    return ''


class Roster:
    folder = 'Made-up roster'
    slot = 'RosterCustom0'
    name = 'Made-up Custom Roster'
    dirty = False
    can_undo = False
    can_redo = False
    disk = {}

    def info(self):
        return {'slot': self.slot, 'label': 'Custom Roster 1', 'name': self.name, 'folder': self.folder, 'dirty': False,
                'can_undo': False, 'can_redo': False, 'edits': 0, 'players': len(PLAYERS)}

    def set_utah_display(self, on=True):
        return None

    def leagues(self):
        return [{'key': 'nhl', 'name': 'NHL', 'teams': 5, 'playable': True, 'lines_editable': True, 'note': ''}]

    def teams(self, league='nhl'):
        if league != 'nhl':
            return []
        return [team_dict(n, c, name, col, 22) for n, c, name, col in TEAMS]

    def team(self, team):
        if team == 0:
            return {'team': {**team_dict(0, '', 'Free agents', None, 0), 'short': 'FA', 'lines_editable': False}, 'players': []}
        n, c, name, col = next(t for t in TEAMS if t[0] == int(team))
        return {'team': team_dict(n, c, name, col, 22), 'players': [p for p in PLAYERS if p['team'] == n]}

    def search(self, text='', team=None, league=None, position=None, free_agents=False, limit=200):
        rows = sorted(PLAYERS, key=lambda p: -p['overall'])
        return {'total': len(rows), 'players': rows[:limit]}

    def player(self, pid):
        p = BY_ID[pid]
        fields = [{**f, 'value': field_value(f, p)} for f in core.player_fields(p['group'])]
        return {**p, 'fields': fields, 'abilities': {'gold': 0, 'silver': [], 'slots': 3, 'options': []},
                'overall_check': None, 'free_numbers': [n for n in range(1, 99) if n not in {q['number'] for q in PLAYERS}][:12],
                'edited': False}

    def preview_overall(self, pid, attributes):
        return {'overall': BY_ID[pid]['overall'], 'derived': True, 'warning': ''}

    def lines(self, team):
        mine = [p for p in PLAYERS if p['team'] == int(team)]
        pos = lambda *a: [p['id'] for p in mine if p['position'] in a]            # noqa: E731
        c, lw, rw, ld, rd, g = pos('C'), pos('LW'), pos('RW'), pos('LD'), pos('RD'), pos('G')

        def unit(key, tab, label, slots, ids):
            return {'key': key, 'tab': tab, 'label': label, 'slots': [{'label': s, 'position': s} for s in slots], 'players': ids}
        f = [x for i in range(3) for x in (lw[i], c[i], rw[i])] + [lw[3], c[3], rw[3]]
        d = [x for i in range(3) for x in (ld[i], rd[i])]
        units = [unit('F', 'even', 'Forwards', ['LW', 'C', 'RW'] * 4, f), unit('D', 'even', 'Defence', ['LD', 'RD'] * 3, d),
                 unit('G', 'even', 'Goalies', ['G', 'G'], g[:2]),
                 unit('PP1', 'pp', 'Power play 1', ['C', 'LD', 'LW', 'RW', 'RD'], [c[0], ld[0], lw[0], rw[0], rd[0]]),
                 unit('PP2', 'pp', 'Power play 2', ['C', 'LD', 'LW', 'RW', 'RD'], [c[1], ld[1], lw[1], rw[1], rd[1]]),
                 unit('PP4A', 'pp', 'Power play 4-man A', ['C', 'LW', 'RD', 'LD'], [c[0], lw[0], rd[0], ld[0]]),
                 unit('PP4B', 'pp', 'Power play 4-man B', ['C', 'LW', 'RD', 'LD'], [c[1], lw[1], rd[1], ld[1]]),
                 unit('PK1', 'pk', 'Penalty kill 1', ['C', 'LW', 'LD', 'RD'], [c[1], lw[1], ld[1], rd[1]]),
                 unit('PK2', 'pk', 'Penalty kill 2', ['C', 'LW', 'LD', 'RD'], [c[2], lw[2], ld[2], rd[2]]),
                 unit('PK3', 'pk', 'Penalty kill 3', ['C', 'LW', 'LD', 'RD'], [c[3], lw[3], ld[0], rd[0]]),
                 unit('PM1', 'pk', '3-man penalty kill 1', ['C', 'LD', 'RD'], [c[1], ld[1], rd[1]]),
                 unit('PM2', 'pk', '3-man penalty kill 2', ['C', 'LD', 'RD'], [c[2], ld[2], rd[2]]),
                 unit('PM3', 'pk', '3-man penalty kill 3', ['C', 'LD', 'RD'], [c[3], ld[0], rd[0]]),
                 unit('V41', '4v4', '4-on-4 1', ['LW', 'C', 'LD', 'RD'], [lw[0], c[0], ld[0], rd[0]]),
                 unit('V42', '4v4', '4-on-4 2', ['LW', 'C', 'LD', 'RD'], [lw[1], c[1], ld[1], rd[1]]),
                 unit('V43', '4v4', '4-on-4 3', ['LW', 'C', 'LD', 'RD'], [lw[2], c[2], ld[2], rd[2]]),
                 unit('V31', '3v3', '3-on-3 1', ['LW', 'C', 'RD'], [lw[0], c[0], rd[0]]),
                 unit('V32', '3v3', '3-on-3 2', ['LW', 'C', 'RD'], [lw[1], c[1], rd[1]]),
                 unit('V33', '3v3', '3-on-3 3', ['LW', 'C', 'RD'], [lw[2], c[2], rd[2]]),
                 unit('XA', 'extra', 'Extra attackers', ['F', 'F'], [lw[0], rw[0]]),
                 unit('SO', 'shootout', 'Shootout', ['S'] * 5, [c[0], rw[0], lw[0], c[1], rw[1]])]
        lp = [{'id': p['id'], 'name': p['name'], 'number': p['number'], 'position': p['position'], 'group': p['group'],
               'type': p['type'], 'letter': p['letter'], 'hand': p['hand'], 'overall': p['overall'], 'dressed': True,
               'rostered': True, 'club': p['team_code']} for p in mine]
        return {'team': self.team(team)['team'], 'readable': True, 'problem': '', 'editable': True, 'units': units, 'players': lp}

    def strategy(self, team):
        values = {}
        for sec in core.strategy_layout():
            for f in sec['fields']:
                values[f['field']] = rnd.randint(f.get('low', 0), f.get('high', len(f.get('options') or [0, 1, 2]) - 1))
        return {'team': self.team(team)['team'], 'available': True, 'values': values, 'mixed': {}}

    def edits(self):
        return []

    def problems(self, odd=True):
        return {'blocking': [], 'warnings': []}

    def auto_lines(self, team, units=None):
        return {'units': {}, 'changed': []}

    def repair_preview(self, team):
        return {'can_repair': False, 'steps': [], 'reason': ''}

    def franchise_check(self):
        return {'count': 0, 'rows': []}

    def export_csv(self):
        return ''


slots = [{'slot': 'RosterCustom0', 'label': 'Custom Roster 1', 'name': 'Made-up Custom Roster', 'folder': 'RosterCustom0',
          'modified': 1766255400.0, 'modified_text': '2026-12-20 18:30', 'readable': True, 'problem': ''},
         {'slot': 'RosterCustom1', 'label': 'Custom Roster 2', 'name': 'Practice roster', 'folder': 'RosterCustom1',
          'modified': 1765530600.0, 'modified_text': '2026-12-12 09:10', 'readable': True, 'problem': ''}]
core.list_slots = lambda savedata: slots
core.next_free_slot = lambda savedata: 'RosterCustom2'
core.open_slot = lambda savedata, slot: Roster()
core.game_running = lambda: False

from overtime_roster.app import procs, setup_ctl, teamlook     # noqa: E402
procs.processes = lambda: []   # the made-up world has no running programs, whatever runs on this PC

# the made-up exe is not a real hilals file, so the Setup card would say so; show the plain "hilals' own" line instead
GB = 1 << 30
setup_ctl.pcinfo.memory = lambda: {'total': 32 * GB, 'free': 19 * GB, 'commit_free': 40 * GB}     # not this PC's memory
setup_ctl.SetupCtl._hilals_exe_state = lambda self, build: ('stock', self._effective_version(build))
setup_ctl.padbattery.look = lambda switch=False: [{'name': 'DualSense', 'wireless': True, 'percent': 80, 'state': 'battery'}]  # no real pad needed

teamlook.read = lambda roster: teamlook.Look({n: (c, '', col) for n, c, _name, col in TEAMS})

from overtime_roster.__main__ import main    # noqa: E402

main(['--browser', '--no-open', '--port', str(port)])
