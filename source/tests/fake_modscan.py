"""A tiny game with bundles, chunk tables and loose files, and a made-up package for it: no real game or mod bytes."""
import hashlib
import json
import pathlib
import struct

import fake_gen4b as fg
import fake_mods
from overtime_roster.app import suite_legacy, suite_t3db
from overtime_roster.app.mods_scan import TEXTURE
from overtime_roster.app.suite_common import guid_le_bytes
from test_suite_legacy import _index_raw, _record
from test_suite_t3db import _db_bytes, _field, _table

PORTRAIT = 'ui/textures/common/playerportraits/123'
JERSEY = 'content/character/skater/league/nhl/boston/adidas/home/jersey_boston_home_color'
NEW_JERSEY = 'content/character/skater/league/nhl/boston/adidas/third/jersey_boston_third_color'
SOUND = 'sound/speech/maincommentary/soundwaves/eng_test'
THING = 'content/common/things/thing'
DB = suite_t3db.DB_LEGACY['nhl_game']
TEXT = 'loc/eng_us.db'
G = {name: f'{i:08x}-1111-2222-3333-444444444444' for i, name in enumerate(
    (PORTRAIT, JERSEY, NEW_JERSEY, SOUND, THING, 'index', DB, TEXT), 1)}
TOC = 'game\\Data\\Gen4b\\contentsb.toc'
CAS = 'game\\Data\\Gen4b\\superbundlelayout\\nhl_installpackage_01\\cas_00.cas'
CAS2 = 'game\\Data\\Gen4b\\superbundlelayout\\nhl_installpackage_01\\cas_01.cas'


def database(people, goalies, jerseys, rating=0):
    """nhl_game with players (id, first, last, year, art, has portrait, rating), goalie gear (id, mask) and jerseys."""
    bio = [_field('wBIz', 3, 0, 16), _field('lOnr', 3, 16, 16), _field('SvcL', 3, 32, 8), _field('qFnd', 3, 40, 8),
           _field('rATE', 3, 48, 16), _field('HdeP', 0, 64, 64), _field('QbMR', 0, 128, 64)]
    rows = [struct.pack('<HHBBH8s8s', i, art, has, year, rate, first.encode(), last.encode())
            for i, first, last, year, art, has, rate in people]
    pair = [_field('wBIz', 3, 0, 16), _field('JOlt', 3, 16, 16)]
    teams = [_field('vfEq', 3, 0, 16), _field('UERs', 3, 16, 8), _field('cOLR', 3, 24, 8)]
    return _db_bytes([
        _table('ubPc', bio, rows, cap=6, row_size=24),
        _table('fMVl', pair, [struct.pack('<HH', *g) for g in goalies], cap=6, row_size=4),
        _table('xjgw', [_field('GDQL', 3, 0, 32)], [struct.pack('<I', j) for j in jerseys], cap=6, row_size=4),
        _table('kOtt', teams, [struct.pack('<HBB', 1, 80 + rating, 7 + rating)], cap=2, row_size=4)])


STOCK_DB = database([(1, 'Ann', 'Ace', 90, 5, 1, 70), (2, 'Bo', 'Net', 91, 0, 0, 71)], [(2, 40)], [100])
MOD_DB = database([(8, 'Bo', 'Net', 91, 77, 1, 99), (1, 'Ann', 'Ace', 90, 5, 1, 98)], [(8, 41)], [100, 200], rating=9)


def content(mod=False):
    """{name: bytes} of everything in the game: the stock, or the package's version."""
    m = b'M' if mod else b'S'
    out = {PORTRAIT: m * 1024, JERSEY: m * 1023 + b'j', SOUND: m * 700, THING: m * 300,
           DB: MOD_DB if mod else STOCK_DB, TEXT: b'text of ' + m * 40}
    if mod:
        out[NEW_JERSEY] = b'N' * 1024
    return out


class Build:
    """Lays one version of the game out: bytes go to the end of a CAS, tables point at them."""

    def __init__(self, cas=b'', cas2=b'', reuse=None, same_cas=True):
        self.cas = {0: bytearray(cas), 1: bytearray(cas2)}
        self.reuse = dict(reuse or {})
        self.known = {}
        self.odd = b''
        self.home = 0 if same_cas else 1

    def put(self, data, cas=None):
        if data in self.reuse:
            self.known[data] = self.reuse[data]
        if data not in self.known:
            n = self.home if cas is None else cas
            self.known[data] = {'patch': 0, 'catalog': 1, 'cas': n, 'offset': len(self.cas[n]), 'size': len(data)}
            self.cas[n] += data
        return self.known[data]

    def make(self, parts, meta=b'meta'):
        bundles, chunks = [], []

        def bundle(ebx=(), res=(), pictures=()):
            stored = [fg.stored_blocks(parts[p]) for p in pictures]
            man = fg.manifest_bytes(
                [{'name': n, 'original_size': len(d), 'sha1': fg.sha1(d)} for n, d in ebx],
                [{'name': n, 'original_size': len(d), 'sha1': fg.sha1(d), 'type': t} for n, d, t in res],
                [{'guid': G[p], 'logical_offset': 0, 'logical_size': len(parts[p]), 'sha1': self.odd or fg.sha1(s)}
                 for p, s in zip(pictures, stored)], chunk_meta=meta if pictures else b'')
            entries = [self.put(d) for d in [man] + [d for _n, d in ebx] + [d for _n, d, _t in res] + stored]
            bundles.append({'entries': entries})

        def texture(name):
            return name, fg.texture_res(chunk_guid=G[name])[:132], TEXTURE
        bundle([(PORTRAIT + '_b', b'ebx of portrait')], [texture(PORTRAIT)], [PORTRAIT])
        bundle([(JERSEY + '_b', b'ebx of jersey')], [texture(JERSEY)], [JERSEY])
        if NEW_JERSEY in parts:
            bundle([(NEW_JERSEY + '_b', b'ebx of new jersey')], [texture(NEW_JERSEY)], [NEW_JERSEY])
        tail = hashlib.sha1(parts[SOUND]).digest()
        bundle([(SOUND, b'sound index ' + guid_le_bytes(G[SOUND]) + tail)])
        for name in (PORTRAIT, JERSEY, NEW_JERSEY, SOUND, THING):
            if name in parts:
                chunks.append({'guid': G[name], 'loc': self.put(fg.stored_blocks(parts[name]))})
        for name in (DB, TEXT):
            chunks.append({'guid': G[name], 'loc': self.put(fg.stored_blocks(parts[name]))})
        index = _index_raw([_record(n, G[n], 0, len(parts[n])) for n in (DB, TEXT)])
        for n in (DB, TEXT):
            index += suite_legacy.marker_bytes(G[n], len(parts[n]))
        chunks.append({'guid': G['index'], 'loc': self.put(fg.stored_blocks(index))})
        return fg.toc_bytes(bundles, chunks)


def make(tmp, same_cas=True, plain=(), meta=b'meta', mod_parts=None, odd=b''):
    """{'root', 'package' path, 'stock', 'mod'}: the game folder holds the stock files."""
    tmp = pathlib.Path(tmp)
    root = fake_mods.make_game(tmp / 'NHL24-PC-v1.0.2', update='01.60')
    old = Build()
    old.odd = odd
    toc = old.make(content())
    new = Build(bytes(old.cas[0]), b'', old.known, same_cas)
    mod_toc = new.make(content(True) if mod_parts is None else mod_parts, meta)
    files = [{'path': TOC, 'stock_bytes': toc, 'mod_bytes': mod_toc, 'ranges': [[0, len(mod_toc)]]}]
    if same_cas:
        files.append({'path': CAS, 'stock_bytes': bytes(old.cas[0]), 'mod_bytes': bytes(new.cas[0]),
                      'ranges': [[len(old.cas[0]), len(new.cas[0]) - len(old.cas[0])]]})
    else:
        target = root.joinpath(*CAS.split('\\'))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(bytes(old.cas[0]))
        files.append({'path': CAS2, 'action': 'add', 'mod_bytes': bytes(new.cas[1])})
    path = fake_mods.make_package(tmp / 'any.cimspkg', files + list(plain), name='Any mod', version='1')
    fake_mods.set_stock(root, path)
    return {'root': root, 'p': pathlib.Path(path), 'stock': content(), 'mod': content(True)}


def plain_json(value):
    return json.loads(json.dumps(value))
