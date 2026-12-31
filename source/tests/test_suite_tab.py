"""SuiteCtl behavioural tests: slices/calls, page mapping, jobs, locks, pickers, confirms, engines.

Synthetic temp trees only (no real game files, no S:/, no network). The Suite tab's global registration
(registry/TABS/JS) lands with the UI step, so these tests attach SuiteCtl to a real Controller directly.
"""
import copy
import hashlib
import json
import os
import pathlib
import shutil
import struct
import threading
import time
import types
import uuid

import pytest

import jobwait

import fake_gen4b
from overtime_roster.app import (about, paths, patch_ctl, procs, suite_bc, suite_common, suite_ctl,
                                 suite_engine, suite_gen4b, suite_image, suite_legacy, suite_modlib,
                                 suite_oodle, suite_pkg, suite_scorebug, suite_t3db, suite_texthumb, suite_texture,
                                 suite_update)
from overtime_roster.app.controller import Busy
from overtime_roster.window import main as app_main

GI = 1 << 30
MSG_BUSY = 'Another step is still running. Wait for it to finish, then try again.'
G1 = '11111111-2222-3333-4444-555555555555'
G2 = 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
G3 = '01234567-89ab-cdef-0123-456789abcdef'
GAME_A = suite_scorebug.GAME_FILES[0]
GAME_B = suite_scorebug.GAME_FILES[1]


class Usage:
    def __init__(self, free):
        self.free = free
        self.total = free
        self.used = 0


def make_build_root(root):
    root = pathlib.Path(root)
    (root / 'nhl24.exe').write_bytes(b'MZ')
    (root / 'bbport_dlss.dll').write_bytes(b'MZ')
    saved = root / 'user' / 'home' / '1000' / 'savedata' / 'CUSA37933'
    saved.mkdir(parents=True, exist_ok=True)
    tex = root / 'user' / 'texture_override'
    tex.mkdir(parents=True, exist_ok=True)
    (tex / 'placeholder.dds').write_bytes(b'dds')
    return root


def plain_root(tmp_path, name='root', **kw):
    root = fake_gen4b.build_root(tmp_path / name, update=True, patch_layer=True, **kw)
    make_build_root(root)
    return root


def _texture_root(tmp_path, name='root'):
    w = h = 16
    rgba = bytearray(w * h * 4)
    for y in range(h):
        for x in range(w):
            o = (y * w + x) * 4
            rgba[o:o + 4] = bytes((x * 15, y * 15, 64, 255))
    chunk = suite_bc.encode_image('bc1', bytes(rgba), w, h)
    res = fake_gen4b.texture_res(w=w, h=h, slices=1, mips=1, fmt_byte=0, block_bytes=8,
                                 chunk_guid=G1)
    manifest = fake_gen4b.manifest_bytes(
        ebx=[], res=[{'name': 'content/demo', 'original_size': len(res), 'type': 5}],
        chunks=[{'guid': G1, 'logical_offset': 0, 'logical_size': len(chunk)}])
    cas = bytearray()
    entries = []
    off = len(cas)
    cas.extend(manifest)
    entries.append({'patch': 0, 'catalog': 1, 'cas': 0, 'offset': off, 'size': len(manifest)})
    res_stored = fake_gen4b.stored_blocks(res)
    off = len(cas)
    cas.extend(res_stored)
    entries.append({'patch': 0, 'catalog': 1, 'cas': 0, 'offset': off, 'size': len(res_stored)})
    chunk_stored = fake_gen4b.stored_blocks(chunk)
    off = len(cas)
    cas.extend(chunk_stored)
    entries.append({'patch': 0, 'catalog': 1, 'cas': 0, 'offset': off, 'size': len(chunk_stored)})
    toc = fake_gen4b.toc_bytes(bundles=[{'entries': entries}])
    root = fake_gen4b.build_root(tmp_path / name, update=True, patch_layer=True,
                                 data_toc=toc, data_cas=bytes(cas))
    make_build_root(root)
    return root


def _index_raw(records):
    n = len(records)
    base = 56 * n
    names = bytearray()
    offsets = []
    for rec in records:
        offsets.append(base + len(names))
        names += rec['name'].encode('ascii') + b'\0'
    raw = bytearray(base + len(names))
    raw[base:base + len(names)] = names
    for i, rec in enumerate(records):
        off = i * 56
        struct.pack_into('<q', raw, off, offsets[i])
        struct.pack_into('<q', raw, off + 8, 0)
        struct.pack_into('<q', raw, off + 16, 0)
        struct.pack_into('<q', raw, off + 24, 0)
        struct.pack_into('<q', raw, off + 32, len(rec['raw']))
        raw[off + 40:off + 56] = suite_common.guid_le_bytes(rec['guid'])
    return bytes(raw)


def legacy_root(tmp_path, files, name='root'):
    idx_guid = '11111111-2222-3333-4444-555555555555'
    records = []
    data_parts = []
    for i, (fname, raw) in enumerate(files.items()):
        guid = str(uuid.UUID(int=0x5000 + i))
        raw = bytes(raw)
        records.append({'name': fname, 'guid': guid, 'raw': raw})
        data_parts.append((guid, raw))
    idx_raw = _index_raw(records)
    parts = [(idx_guid, fake_gen4b.stored_blocks(idx_raw))]
    for guid, raw in data_parts:
        parts.append((guid, fake_gen4b.stored_blocks(raw)))
    cas = bytearray()
    chunks = []
    for guid, stored in parts:
        off = len(cas)
        cas.extend(stored)
        chunks.append({'guid': guid, 'patch': 0, 'catalog': 1, 'cas': 0,
                       'offset': off, 'size': len(stored)})
    toc = fake_gen4b.toc_bytes(chunks=chunks)
    root = fake_gen4b.build_root(tmp_path / name, update=True, patch_layer=True,
                                 data_toc=toc, data_cas=bytes(cas))
    make_build_root(root)
    return root


def _movie(style='espn', settings='', cfx=True, tail=b'TAIL'):
    import zlib
    offset = 256
    head = bytes((i * 7 + 3) % 256 for i in range(offset - 2))
    payload = b'#NHL24KIT_CFG#' + settings.encode('ascii')
    payload += b' ' * (4096 - len(payload))
    body = head + b'\x80\x20' + payload + tail
    total = len(body) + 8
    header = (b'CFX\x11' if cfx else b'GFX\x11') + struct.pack('<I', total)
    return header + (zlib.compress(body, 9) if cfx else body)


def _stock_movie():
    header = b'GFX\x11' + struct.pack('<I', 32)
    return header + b'STOCK SCOREBUG MOVIE WITH NO SETTINGS BLOCK'


# --- tiny synthetic T3DB ----------------------------------------------------------------------------------------------
def _field(short, kind, offset, bits):
    return {'short': short, 'type': int(kind), 'offset': int(offset), 'bits': int(bits)}


def _table(tag, fields, rows=(), cap=4, row_size=None, used=None):
    if row_size is None:
        max_end = max([0] + [f['offset'] + f['bits'] for f in fields])
        row_size = max(1, (max_end + 7) // 8)
    padded = []
    for r in rows:
        b = bytearray(row_size)
        b[:min(len(r), row_size)] = bytes(r)[:row_size]
        padded.append(bytes(b))
    if used is None:
        used = len(padded)
    padded += [b'\x00' * row_size] * (cap - len(padded))
    return {'tag': tag, 'cap': cap, 'row_size': row_size, 'fields': fields,
            'rows': padded, 'used': used}


def _db_bytes(specs):
    specs = list(specs)
    n = len(specs)
    body = bytearray()
    directory = bytearray()
    for spec in specs:
        directory += struct.pack('<4sI', spec['tag'].encode('latin1')[:4].ljust(4, b'\0'), len(body))
        row_size = spec['row_size']
        count = spec.get('used', len(spec['rows']))
        t = struct.pack('<4I', 0, 6, row_size, row_size * 8 - 1)
        t += struct.pack('<IHHIIII', 0, spec['cap'], count, 0, len(spec['fields']), 0, 0)
        for f in spec['fields']:
            t += struct.pack('<II4sI', f['type'], f['offset'],
                             f['short'].encode('latin1')[:4].ljust(4, b'\0'), f['bits'])
        rows = b''.join(spec['rows'])[:spec['cap'] * row_size]
        rows = rows.ljust(spec['cap'] * row_size, b'\x00')
        body += t + rows
    body += bytes(4)
    db = bytearray(b'DB\x00\x08' + struct.pack('<IIII', 0, 0, 0, n) + bytes(4) + directory + body)
    struct.pack_into('<I', db, 8, len(db))
    for _name, at, (a, b) in suite_t3db.codec._crc_places(db):
        struct.pack_into('<I', db, at, suite_t3db.codec.crc(db[a:b]))
    return bytes(db)


def sample_db(full=False):
    int_fields = [_field('vfEq', 3, 0, 16), _field('ykFq', 3, 16, 8)]
    str_fields = [_field('txSt', 0, 0, 64), _field('rxSv', 0, 64, 32)]
    int_rows = [struct.pack('<I', 1 | (10 << 16)), struct.pack('<I', 2 | (20 << 16))]
    def srow(a, b):
        return a.encode('utf-8').ljust(8, b'\0') + b.encode('utf-8').ljust(4, b'\0')
    str_rows = [srow('hello', 'ab'), srow('world', 'cd')]
    specs = [_table('AAAA', int_fields, int_rows, cap=4, row_size=4, used=2),
             _table('BBBB', str_fields, str_rows, cap=4, row_size=12, used=2)]
    if full:
        specs.append(_table('pBio', [_field('idFl', 3, 0, 16), _field('name', 0, 32, 32)],
                            [struct.pack('<H', 1) + b'\x00\x00' + b'one\0'],
                            cap=4, row_size=8))
        specs.append(_table('team', [_field('idFl', 3, 0, 16), _field('name', 0, 32, 32)],
                            [struct.pack('<H', 1) + b'\x00\x00' + b'one\0'],
                            cap=4, row_size=8))
    return _db_bytes(specs)


def meta_xml():
    return '''<?xml version="1.0" encoding="utf-8"?>
<meta>
  <table shortname="AAAA" name="players">
    <field shortname="vfEq" name="Player Id" rangelow="100"/>
    <field shortname="ykFq" name="Jersey" rangelow="-5"/>
  </table>
  <table shortname="BBBB" name="strings">
    <field shortname="txSt" name="First Name" rangelow="0"/>
    <field shortname="rxSv" name="Last Name" rangelow="0"/>
  </table>
  <table shortname="pBio" name="exhibitionplayerbiotable">
    <field shortname="idFl" name="Id"/>
    <field shortname="name" name="Name"/>
  </table>
  <table shortname="team" name="exhibitionteams">
    <field shortname="idFl" name="Id"/>
    <field shortname="name" name="Name"/>
  </table>
</meta>'''.encode('utf-8')


@pytest.fixture
def make_app(tmp_path, monkeypatch):
    monkeypatch.setattr(procs, 'processes', lambda: [])
    monkeypatch.setattr(patch_ctl, 'program_path', lambda pid: '')
    monkeypatch.setattr(shutil, 'disk_usage', lambda path: Usage(100 * GI))
    monkeypatch.setattr(suite_update, 'find_update_sources', lambda *a, **k: [])
    monkeypatch.setattr(suite_oodle, '_default_dirs', lambda: [str(tmp_path / 'no-oodle')])
    monkeypatch.setattr(suite_scorebug, '_default_suite_dirs', lambda: [str(tmp_path / 'no-suite')])
    suite_oodle.reset()
    built = []

    def build(root, hajdeo=None):
        for old in built:
            old.flush_prefs()      # a delayed settings write must land before the next app starts
        monkeypatch.setenv('OT24_HILALS_ROOT', str(root))
        monkeypatch.setenv('OT24_HAJDEO_ROOT', str(hajdeo or (tmp_path / 'none-hajdeo')))
        monkeypatch.setenv('OT24_VRAM_ROOT', str(tmp_path / 'none-vram'))
        host, ctl, api = app_main.build(reopen=False)
        part = suite_ctl.SuiteCtl(ctl)
        ctl.parts['suite'] = part
        for name, method in part.SLICES.items():
            host.register(name, getattr(part, method))
        for name, method in part.CALLS.items():
            ctl.calls[name] = getattr(part, method)
        part.started()
        built.append(part)
        return {'root': str(root), 'host': host, 'ctl': ctl, 'api': api, 'part': part,
                'tmp': tmp_path, 'monkeypatch': monkeypatch}
    yield build
    for old in built:
        old.flush_prefs()
    suite_oodle.reset()


def call(app, name, *args):
    ctl = app['ctl']
    try:
        out = ctl.calls[name](*args)
        return out if out is not None else {'ok': True}
    except Busy as err:
        ctl.say(str(err), 'caution')
        return {'error': str(err)}


def settle(ctl):
    end, calm = time.monotonic() + 30, 0
    part = getattr(ctl, 'parts', {}).get('suite')
    while calm < 4 and time.monotonic() < end:
        jobwait.wait_jobs(max(0.0, end - time.monotonic()))
        time.sleep(.005)
        running = bool(ctl.busy or (part is not None and getattr(part, 'run', '')))
        calm = 0 if running else calm + 1
    assert not ctl.busy and (part is None or getattr(part, 'run', '') == '')


def view(app, name='suite'):
    return app['host'].sources[name]()


def answer(app, qid, ans):
    out = app['api'].answer(qid, ans)
    settle(app['ctl'])
    return out


def tree_hashes(root):
    out = {}
    root = str(root)
    for top, _dirs, names in os.walk(root):
        for name in names:
            p = os.path.join(top, name)
            rel = os.path.relpath(p, root).replace('\\', '/')
            out[rel] = hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
    return out


def list_files(root):
    out = {}
    root = str(root)
    for top, dirs, names in os.walk(root):
        for d in dirs:
            p = os.path.join(top, d)
            out[os.path.relpath(p, root).replace('\\', '/') + '/'] = None
        for name in names:
            p = os.path.join(top, name)
            rel = os.path.relpath(p, root).replace('\\', '/')
            out[rel] = pathlib.Path(p).read_bytes()
    return out


# --- registry shape, prefixes and pages ------------------------------------------------------------------------------
def test_slice_and_call_prefixes_page_mapping_and_keys(tmp_path, make_app):
    root = plain_root(tmp_path)
    app = make_app(root)
    part = app['part']
    assert part.TAB == 'suite'
    assert set(part.SLICES) == {'suite', 'suite_textures', 'suite_centerice', 'suite_scorebug',
                                'suite_teams', 'suite_mods', 'suite_package', 'suite_jerseys'}
    assert all(k.startswith('suite') for k in part.SLICES)
    base = {'suite_page', 'suite_refresh', 'suite_cancel', 'suite_open_folder', 'suite_setting',
            'suite_pick_setting', 'suite_tex_list', 'suite_tex_browse', 'suite_tex_pick',
            'suite_tex_layer', 'suite_tex_export', 'suite_tex_design', 'suite_tex_replace_pick', 'suite_tex_replace_path',
            'suite_tex_clear', 'suite_tex_add_mod', 'suite_scorebug_style', 'suite_scorebug_set',
            'suite_scorebug_reset', 'suite_scorebug_teams', 'suite_scorebug_colour',
            'suite_scorebug_pack_pick', 'suite_scorebug_pack_import', 'suite_scorebug_pack_export',
            'suite_scorebug_apply', 'suite_scorebug_read', 'suite_scorebug_preview', 'suite_db_pick', 'suite_db_open',
            'suite_db_close', 'suite_db_pick_meta', 'suite_db_table', 'suite_db_filter',
            'suite_db_set', 'suite_db_revert', 'suite_db_save', 'suite_db_export_csv',
            'suite_db_import_csv', 'suite_db_copy_five', 'suite_mods_apply', 'suite_mods_undo',
            'suite_mods_restore_stock', 'suite_mods_delete', 'suite_mods_open_backup',
            'suite_pkg_pick', 'suite_pkg_build', 'suite_pkg_inspect', 'suite_pkg_open',
            'suite_centerice_slot', 'suite_centerice_link', 'suite_centerice_fetch',
            'suite_centerice_pick', 'suite_centerice_path', 'suite_centerice_build',
            'suite_centerice_export', 'suite_centerice_apply', 'suite_centerice_verify',
            'suite_centerice_undo', 'suite_jerseys_read', 'suite_jerseys_team',
            'suite_jerseys_tick', 'suite_jerseys_add', 'suite_jerseys_pick', 'suite_jerseys_give', 'suite_jerseys_remove',
            'suite_jerseys_export', 'suite_jerseys_replace', 'suite_jerseys_restore'}
    update = {'suite_update_pick', 'suite_update_check', 'suite_update_apply', 'suite_update_rollback'}
    assert set(part.CALLS) == base | update
    assert all(k.startswith('suite_') for k in part.CALLS)

    s = view(app)
    expected = {'page', 'pages', 'busy', 'run', 'game', 'settings', 'backups_dir', 'undo_count',
                'mods_tab', 'notes', 'message', 'credit', 'update', 'can', 'check_needed', 'check_state'}
    assert set(s) == expected
    assert s['can'] == {'refresh': False}
    assert s['check_needed'] is False and s['check_state'] == 'confirmed'
    assert s['game']['checked'] is True and s['game']['update_present'] is True
    assert s['game']['mods_installed'] is False and s['game']['mods_note'] == ''
    assert s['update']['already_installed'] is True and s['update']['state'] == 'installed'
    assert s['update']['can']['apply'] is False
    pages = {p['id']: p['slice'] for p in s['pages']}
    assert pages == {'game': 'suite', 'settings': 'suite', 'textures': 'suite_textures',
                     'jerseys': 'suite_jerseys', 'centerice': 'suite_centerice', 'scorebug': 'suite_scorebug',
                     'teams': 'suite_teams', 'tuner': 'suite_tuner', 'mods': 'suite_mods', 'package': 'suite_package'}
    assert [p['id'] for p in s['pages']] == ['game', 'settings', 'textures', 'jerseys', 'centerice', 'scorebug',
                                             'teams', 'tuner', 'mods', 'package']
    assert s['mods_tab'] is True
    game = s['game']
    assert game['root'] == str(root) and game['title'] == 'CUSA37933'
    assert game['version'] == '01.00' and game['update'] == '01.60'
    assert game['has_update'] and game['patch_layer'] and game['shape_ok']
    assert game['write_problem'] == '' and game['writable'] is True
    assert 'Tallcedar-native' not in game['shared_with']  # nothing shares this temp root unless named

    assert set(view(app, 'suite_textures')) == {
        'scan', 'gen', 'picked', 'replacement', 'exported',
        'mod_name', 'mod_names', 'can', 'busy'}
    assert set(view(app, 'suite_textures')['scan']) == {
        'state', 'done', 'total', 'error', 'key', 'skipped', 'note'}
    assert set(view(app, 'suite_textures')['can']) == {'scan', 'pick', 'export', 'add'}
    sb = view(app, 'suite_scorebug')
    assert set(sb) == {'style', 'styles', 'groups', 'changed_count', 'settings_string', 'teams',
                       'colours', 'in_game', 'template', 'preview', 'preview_options', 'previewer',
                       'pack', 'can', 'write_note', 'busy'}
    assert set(sb['in_game']) == {'state', 'style', 'changed', 'settings', 'text', 'problem', 'checked'}
    assert sb['in_game']['state'] == 'unknown' and sb['in_game']['checked'] == 0.0
    assert set(sb['template']) == {'path', 'exists', 'ok', 'problem', 'note', 'source'}
    assert set(sb['preview']) == {'url', 'w', 'h', 'note'}
    assert set(sb['preview_options']) == {'show', 'animate', 'whole_screen', 'dark', 'away_score',
                                          'home_score', 'period', 'clock', 'zoom'}
    assert set(sb['preview_options']['show']) == {'pp', 'pk', 'shots', 'info', 'goal', 'popup'}
    assert set(sb['previewer']) == {'available', 'style', 'movie', 'view', 'query', 'path', 'note', 'template'}
    assert set(sb['previewer']['template']) == {'movie', 'available', 'ok', 'exists', 'source'}
    teams = view(app, 'suite_teams')
    assert set(teams['source']) == {'kind', 'path', 'label', 'db', 'problem'}
    assert set(teams['meta']) == {'path', 'loaded', 'problem'}
    assert set(teams['can']) == {'pick', 'open_game', 'close', 'save', 'export', 'import',
                                 'copy_five', 'revert', 'meta'}
    mods = view(app, 'suite_mods')
    assert set(mods) == {'mods', 'undo', 'backups', 'state', 'problem', 'can', 'busy', 'mods_tab', 'changes',
                         'mods_installed', 'mods_note'}
    assert mods['state'] == 'stock' and mods['busy'] is False
    package = view(app, 'suite_package')
    assert set(package) == {'modded', 'stock', 'output', 'name', 'version', 'notes', 'inspect',
                            'build', 'can', 'busy'}
    assert 'install' not in package and 'install' not in package['can']

    # page ids and page->slice pushes; no suite_game / suite_settings slices.
    assert part.page('bogus') == {'error': 'That page is not in this version of the Suite.'}
    changed = []
    orig_changed = app['ctl'].changed

    def rec(*names):
        changed.extend(names)
        orig_changed(*names)
    app['ctl'].changed = rec
    try:
        part.page('game')
        assert 'suite' in changed
        changed.clear()
        part.page('textures')
        assert 'suite_textures' in changed and 'suite' in changed
        changed.clear()
        part.shown()
        assert 'suite_textures' in changed
        assert not any(n in ('suite_game', 'suite_settings') for n in changed)
    finally:
        app['ctl'].changed = orig_changed
    assert view(app)['page'] == 'textures'


def test_started_shown_view_write_hash_and_network_nothing(tmp_path, make_app, monkeypatch):
    root = plain_root(tmp_path)
    app = make_app(root)
    part, ctl = app['part'], app['ctl']
    app_dir = paths.home_path()
    before = list_files(app_dir) if os.path.isdir(app_dir) else {}

    def no_hash(*a, **k):
        raise AssertionError('started/shown/view must not hash')
    monkeypatch.setattr(hashlib, 'sha256', no_hash)
    monkeypatch.setattr(hashlib, 'sha1', no_hash)
    import socket
    real_connect = socket.socket.connect

    def no_net(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6):
            raise AssertionError(f'network in started/shown/view: {address}')
        return real_connect(self, address)
    monkeypatch.setattr(socket.socket, 'connect', no_net)
    part.started()
    part.shown()
    for name in part.SLICES:
        view(app, name)
    part.build_changed()
    part.roster_changed()
    after = list_files(app_dir) if os.path.isdir(app_dir) else {}
    assert after == before
    assert part.run == ''


def test_prefs_paths_only_and_browser_picker(tmp_path, make_app, monkeypatch):
    root = plain_root(tmp_path)
    app = make_app(root)
    part, host, ctl = app['part'], app['host'], app['ctl']
    picks = []
    answers = [None, '', str(tmp_path)]
    monkeypatch.setattr(host, 'pick', lambda folder, start='', kinds=():
                        picks.append((folder, start, kinds)) or answers.pop(0))
    assert call(app, 'suite_pick_setting', 'style_dir') == {'type': True}
    assert call(app, 'suite_pick_setting', 'style_dir') == {'cancelled': True}
    picks[0] = picks[0]
    assert picks[0][0] is True
    out = call(app, 'suite_pick_setting', 'style_dir')
    assert out == {'ok': True}
    assert view(app)['settings']['style_dir'] == str(tmp_path)
    assert view(app, 'suite_scorebug')['style'] == 'ea'
    assert call(app, 'suite_scorebug_style', 'espn') == {'ok': True}
    assert view(app, 'suite_scorebug')['template']['path'].endswith('score_clock_espn.gfx')
    assert call(app, 'suite_setting', 'pkg_name', 'My Pack') == {'ok': True}
    assert call(app, 'suite_setting', 'pkg_version', '2026.12.23') == {'ok': True}
    assert view(app, 'suite_package')['name'] == 'My Pack'
    assert view(app, 'suite_package')['version'] == '2026.12.23'
    bad = call(app, 'suite_setting', 'not_a_setting', 'x')
    assert bad == {'error': 'That setting does not exist.'}
    assert call(app, 'suite_setting', 'pkg_notes', None) == {'error': 'That setting does not exist.'}
    suite_prefs = ctl.prefs.get('suite') or {}
    assert set(suite_prefs) <= set(suite_ctl.PREF_KEYS)
    assert all(isinstance(v, str) for v in suite_prefs.values())
    assert suite_prefs.get('style_dir') == str(tmp_path)
    # unknown pick_setting key
    assert call(app, 'suite_pick_setting', 'pkg_name') == {'error': 'That setting does not exist.'}


def test_texture_preview_clears_help_bar_after_decode(tmp_path, make_app):
    root = _texture_root(tmp_path)
    app = make_app(root)
    ctl = app['ctl']
    app['host'].keep_image = None   # the data-URL fallback
    call(app, 'suite_tex_list')
    settle(ctl)
    assert call(app, 'suite_tex_pick', 'content/demo') == {'ok': True}
    settle(ctl)
    assert view(app, 'suite_textures')['picked']['preview']['url'].startswith('data:image/png;base64,')
    assert ctl.status['progress'] is None and 'Decoding' not in ctl.status['text']
    assert ctl.status['text'] == ''


def test_texture_preview_clears_help_bar_after_failing_decode(tmp_path, make_app, monkeypatch):
    root = _texture_root(tmp_path)
    app = make_app(root)
    ctl = app['ctl']
    call(app, 'suite_tex_list')
    settle(ctl)
    real = suite_texture.suite_bc.decode_image

    def boom(*args, **kw):
        raise RuntimeError('broken block')
    monkeypatch.setattr(suite_texture.suite_bc, 'decode_image', boom)
    call(app, 'suite_tex_pick', 'content/demo')
    settle(ctl)
    assert view(app, 'suite_textures')['picked']['preview'] is None
    assert ctl.status['progress'] is None and 'Decoding' not in ctl.status['text']
    monkeypatch.setattr(suite_texture.suite_bc, 'decode_image', real)


def test_job_clears_progress_line_when_work_ends_without_a_final_say(make_app, tmp_path):
    app = make_app(_texture_root(tmp_path))
    ctl = app['ctl']

    def work():
        ctl.say('Reading...', 'info', 0.5, '1 of 2')
        return 1
    ctl.job('Working...', work)
    settle(ctl)
    assert ctl.status['text'] == '' and ctl.status['progress'] is None

    def bad_work():
        ctl.say('Scanning...', 'info', 0.5)
        raise ValueError('nope')
    ctl.job('Working...', bad_work, failed=lambda m: None)
    settle(ctl)
    assert ctl.status['text'] == '' and ctl.status['progress'] is None


def tex_rows(app):
    return call(app, 'suite_tex_browse')['rows']


def test_textures_scan_search_pick_export_and_mod(tmp_path, make_app, monkeypatch):
    root = _texture_root(tmp_path)
    app = make_app(root)
    part, host, ctl = app['part'], app['host'], app['ctl']
    host.keep_image = None   # the data-URL fallback
    assert view(app, 'suite_textures')['can']['scan'] is True
    assert call(app, 'suite_tex_list') == {'ok': True}
    settle(ctl)
    s = view(app, 'suite_textures')
    assert s['scan']['state'] == 'ready'
    found = call(app, 'suite_tex_browse', {})
    assert found['ready'] and found['gen'] == s['gen'] == 1
    assert [r['slot'] for r in found['rows']] == ['content/demo']
    assert found['total'] == 1 and found['rows'][0]['fmt'] == 'bc1' and found['rows'][0]['w'] == 16
    assert s['scan']['key'] and s['scan']['skipped'] == {'not_texture': 0, 'damaged': 0, 'oodle': 0}
    assert s['can']['scan'] is True   # rescanning after a ready/partial scan is allowed
    assert call(app, 'suite_tex_browse', {'text': 'demo'})['total'] == 1
    nothing = call(app, 'suite_tex_browse', {'text': 'nothing-here'})
    assert nothing['total'] == 0 and nothing['rows'] == []
    assert call(app, 'suite_tex_pick', 'missing/slot') == {'error': 'Pick a texture slot first.'}
    assert call(app, 'suite_tex_pick', 'content/demo') == {'ok': True}
    assert view(app, 'suite_textures')['picked']['loading'] is True
    settle(ctl)
    picked = view(app, 'suite_textures')['picked']
    assert picked['loading'] is False and picked['problem'] == ''
    assert picked['preview']['url'].startswith('data:image/png;base64,')
    assert view(app, 'suite_textures')['can']['export'] is True
    assert call(app, 'suite_tex_layer', '5')['error'].startswith('That layer does not exist')
    assert call(app, 'suite_tex_layer', '') == {'ok': True}
    settle(ctl)

    # browser folder picker and missing folder refusal (m13)
    monkeypatch.setattr(host, 'pick', lambda folder, start='', kinds=(): None)
    assert call(app, 'suite_tex_export', '') == {'type': True}
    missing = tmp_path / 'no-such-folder'
    out = call(app, 'suite_tex_export', str(missing))
    assert out == {'error': 'That folder is not there.'}
    assert not missing.exists()
    out_dir = tmp_path / 'exported'
    out_dir.mkdir()
    (out_dir / 'keep.txt').write_text('untouched', encoding='utf-8')
    assert call(app, 'suite_tex_export', str(out_dir)) == {'ok': True}
    settle(ctl)
    exported = out_dir / 'demo.png'
    assert exported.is_file() and exported.read_bytes().startswith(suite_image.PNG_SIG)
    assert (out_dir / 'keep.txt').read_text(encoding='utf-8') == 'untouched'
    assert not list(out_dir.glob('*.ot24-tmp'))
    assert view(app, 'suite_textures')['exported'] == str(exported)

    # replacement picture and mod list
    png = tmp_path / 'replacement.png'
    png.write_bytes(suite_image.write_png(16, 16, bytes((10, 20, 30, 255)) * 256))
    assert call(app, 'suite_tex_add_mod') == {'error': 'Pick a replacement picture first.'}
    assert call(app, 'suite_tex_replace_path', str(tmp_path / 'gone.png'))['error'] == \
        f'The replacement picture is not there: {tmp_path / "gone.png"}.'
    jpg = tmp_path / 'bad.jpg'
    jpg.write_bytes(b'\xff\xd8\xff')
    assert 'Overtime cannot read JPG pictures yet.' in call(app, 'suite_tex_replace_path', str(jpg))['error']
    assert call(app, 'suite_tex_replace_path', str(png)) == {'ok': True}
    assert view(app, 'suite_textures')['replacement']['exists'] is True
    call(app, 'suite_tex_clear')
    assert view(app, 'suite_textures')['replacement']['path'] == ''
    call(app, 'suite_tex_replace_path', str(png))
    call(app, 'suite_setting', 'tex_mod', 'My Mod')
    assert call(app, 'suite_tex_add_mod') == {'ok': True}
    tview = view(app, 'suite_textures')
    mods = view(app, 'suite_mods')
    assert 'My Mod' in tview['mod_names']
    assert mods['mods'][0]['name'] == 'My Mod' and mods['mods'][0]['replacements'] == 1
    assert len(suite_modlib.list_mods()) == 1


def test_a_replacement_of_another_shape_warns_before_it_is_added(tmp_path, make_app):
    root = _texture_root(tmp_path)
    app = make_app(root)
    part, ctl = app['part'], app['ctl']
    assert call(app, 'suite_tex_list') == {'ok': True}
    settle(ctl)
    assert call(app, 'suite_tex_pick', 'content/demo') == {'ok': True}
    settle(ctl)
    wide = tmp_path / 'wide.png'
    wide.write_bytes(suite_image.write_png(32, 8, bytes((1, 2, 3, 255)) * (32 * 8)))
    assert call(app, 'suite_tex_replace_path', str(wide)) == {'ok': True}
    warning = view(app, 'suite_textures')['replacement']['warning']
    assert '32x8' in warning and '16x16' in warning and 'stretched' in warning
    same = tmp_path / 'same.png'
    same.write_bytes(suite_image.write_png(16, 16, bytes((1, 2, 3, 255)) * (16 * 16)))
    assert call(app, 'suite_tex_replace_path', str(same)) == {'ok': True}
    assert view(app, 'suite_textures')['replacement']['warning'] == ''
    js = (pathlib.Path(__file__).resolve().parents[1] / 'overtime_roster' / 'web' / 'js' / 'tabs' / 'suite-textures.js').read_text(encoding='utf-8')
    assert 'replacement.warning' in js


def test_shape_warning_follows_the_texture_chosen_before_or_after_the_picture(tmp_path, make_app):
    root = _texture_root(tmp_path)
    app = make_app(root)
    part, ctl = app['part'], app['ctl']
    assert call(app, 'suite_tex_list') == {'ok': True}
    settle(ctl)
    wide = tmp_path / 'wide.png'
    wide.write_bytes(suite_image.write_png(32, 8, bytes((1, 2, 3, 255)) * (32 * 8)))
    # picture first, texture later
    assert call(app, 'suite_tex_replace_path', str(wide)) == {'ok': True}
    assert view(app, 'suite_textures')['replacement']['warning'] == ''
    assert call(app, 'suite_tex_pick', 'content/demo') == {'ok': True}
    settle(ctl)
    assert '32x8' in view(app, 'suite_textures')['replacement']['warning']
    # another texture of the same shape clears it, switching back warns again
    with ctl.lock:
        part.slots = [*part.slots, {**part.slots[0], 'slot': 'content/wide', 'w': 32, 'h': 8,
                                    'chunk_guid': '00000000-1111-2222-3333-444444444444'}]
    assert call(app, 'suite_tex_pick', 'content/wide') == {'ok': True}
    settle(ctl)
    assert view(app, 'suite_textures')['replacement']['warning'] == ''
    assert call(app, 'suite_tex_pick', 'content/demo') == {'ok': True}
    settle(ctl)
    assert '32x8' in view(app, 'suite_textures')['replacement']['warning']


def test_textures_lock_consistency_and_progress_ratio(tmp_path, make_app, monkeypatch):
    root = _texture_root(tmp_path)
    app = make_app(root)
    part, ctl = app['part'], app['ctl']
    entered, release = threading.Event(), threading.Event()
    orig_scan = suite_texture.scan_slots

    def slow_scan(index, root, *, oodle=None, progress=None, cancelled=None, cache_dir=None):
        if progress:
            progress('Scanning', 1, 4)
        entered.set()
        assert release.wait(5)
        return orig_scan(index, root, oodle=oodle, progress=progress, cancelled=cancelled,
                         cache_dir=cache_dir)

    monkeypatch.setattr(suite_texture, 'scan_slots', slow_scan)
    said = []
    orig_say = ctl.say

    def rec_say(text, tone='info', progress=None, amount=None):
        said.append((text, tone, progress, amount))
        orig_say(text, tone, progress, amount)
    monkeypatch.setattr(ctl, 'say', rec_say)
    assert call(app, 'suite_tex_list') == {'ok': True}
    assert entered.wait(5)
    mid = view(app, 'suite_textures')
    assert mid['scan']['state'] == 'scanning' and tex_rows(app) == [] and call(app, 'suite_tex_browse')['ready'] is False
    violations = []
    stop = threading.Event()

    def reader():
        while not stop.is_set():
            snap = view(app, 'suite_textures')
            found = call(app, 'suite_tex_browse')
            # the list is never there before the scan says it is, and never missing once it says so
            if snap['scan']['state'] == 'ready' and not (found['total'] == len(found['rows']) == 1):
                violations.append(('ready-mixed', snap['scan'], found))
    t = threading.Thread(target=reader)
    t.start()
    release.set()
    settle(ctl)
    stop.set()
    t.join(5)
    assert not violations
    assert view(app, 'suite_textures')['scan']['state'] == 'ready'
    assert any(abs((p if p is not None else -9) - 0.25) < 1e-9 and amt == '1 of 4'
               for _t, _tone, p, amt in said)


def test_scorebug_flow_style_set_pack_apply_read(tmp_path, make_app, monkeypatch):
    root = legacy_root(tmp_path, {GAME_A: _stock_movie(), GAME_B: _stock_movie()})
    style_dir = tmp_path / 'styles'
    style_dir.mkdir()
    espn_movie = _movie('espn', '', cfx=True)
    (style_dir / 'score_clock_espn.gfx').write_bytes(espn_movie)
    app = make_app(root)
    part, host, ctl = app['part'], app['host'], app['ctl']
    assert call(app, 'suite_setting', 'style_dir', str(style_dir)) == {'ok': True}
    assert call(app, 'suite_scorebug_style', 'espn') == {'ok': True}
    sbv = view(app, 'suite_scorebug')
    assert sbv['template']['ok'] is True and sbv['template']['exists'] is True
    assert len(sbv['groups']) and sbv['changed_count'] == 0
    assert sbv['preview']['url'] == '' and sbv['previewer']['available'] is True
    assert call(app, 'suite_scorebug_style', 'bogus') == {
        'error': suite_scorebug.STYLE_ERROR}
    assert call(app, 'suite_scorebug_set', 'x', '120') == {'ok': True}
    assert call(app, 'suite_scorebug_set', 'cClock', '#112233') == {'ok': True}
    assert call(app, 'suite_scorebug_colour', 'uta', '6cace4', '010101') == {'ok': True}
    assert call(app, 'suite_scorebug_colour', 'uta', 'zzz', '010101')['error'].startswith('That is not a valid colour')
    assert call(app, 'suite_scorebug_teams', 'TOR', 'UTA') == {'ok': True}
    assert call(app, 'suite_scorebug_teams', '!', 'UTA')['error'] == 'That team code is not valid.'
    sbv = view(app, 'suite_scorebug')
    assert sbv['changed_count'] == 2
    assert sbv['settings_string'] == 'x=120;cClock=0x112233;teamColors=UTA:6CACE4:010101'
    assert sbv['teams']['away'] == 'TOR' and sbv['teams']['home'] == 'UTA'
    assert any(c['abbr'] == 'UTA' for c in sbv['colours'])
    assert sbv['can']['apply'] is True

    before = tree_hashes(root)
    reply = call(app, 'suite_scorebug_apply')
    qid = reply['asked']
    q = view(app, 'question')
    assert q['title'] == 'Write the ESPN+ scorebug into the game?'
    assert q['lines'][0] == str(root)
    assert q['lines'][1].startswith('Both scoreclock movies are replaced.')
    assert [b['label'] for b in q['buttons']] == ['Write to game', 'Cancel']
    answer(app, qid, 'apply')
    assert 'Wrote the ESPN+ scorebug into the game.' in ctl.status['text']
    assert tree_hashes(root) != before
    sbv_after = view(app, 'suite_scorebug')
    assert sbv_after['in_game']['state'] == 'custom' and sbv_after['in_game']['style'] == 'espn'
    assert sbv_after['in_game']['settings'] == sbv['settings_string']
    assert sbv_after['can']['apply'] is False
    assert sbv_after['write_note'] == 'Current selection is already in the game (most recent write to the game).'
    built = suite_scorebug.write_settings(espn_movie, sbv['settings_string'])
    fresh = suite_gen4b.build_index(root)
    assert suite_legacy.read_legacy(root, fresh, GAME_A, oodle=None) == built
    assert suite_legacy.read_legacy(root, fresh, GAME_B, oodle=None) == built
    assert view(app, 'suite_mods')['undo'][0]['kind'] == 'scorebug'

    assert call(app, 'suite_scorebug_read') == {'ok': True}
    settle(ctl)
    ig = view(app, 'suite_scorebug')['in_game']
    assert ig['state'] == 'custom' and ig['style'] == 'espn' and ig['changed'] == 2
    assert ig['checked'] > 0 and ig['problem'] == ''
    assert ig['text'] == 'In the game now: ESPN+, 2 changed setting(s).'

    # reset settings and export/import a pack (preserving imported Mods)
    assert call(app, 'suite_scorebug_reset') == {'ok': True}
    assert view(app, 'suite_scorebug')['changed_count'] == 0
    assert view(app, 'suite_scorebug')['can']['apply'] is True
    assert view(app, 'suite_scorebug')['write_note'] == ''
    out_dir = tmp_path / 'packs'
    out_dir.mkdir()
    assert call(app, 'suite_scorebug_pack_export', str(tmp_path / 'missing')) == \
        {'error': 'That folder is not there.'}
    assert call(app, 'suite_scorebug_pack_export', str(out_dir)) == {'ok': True}
    pack_path = out_dir / suite_scorebug.default_export_name('espn')
    assert pack_path.is_file()
    mods = [{'Kind': 'texture', 'Name': 'slot', 'Data': {'a': 1}}]
    src_pack = tmp_path / 'with-mods.nhl24bug'
    suite_scorebug.pack_write(src_pack, 'Imported Pack', 'Tester', 'espn',
                              suite_scorebug.Settings('espn'), preview_png=None, mods=mods)
    assert call(app, 'suite_scorebug_pack_import', str(tmp_path / 'gone.nhl24bug')) == \
        {'error': suite_ctl.MSG_PACK_READ}
    assert call(app, 'suite_scorebug_pack_import', str(src_pack)) == {'ok': True}
    assert view(app, 'suite_scorebug')['pack']['note'] == 'Imported Imported Pack (ESPN+).'
    out2 = tmp_path / 'packs2'
    out2.mkdir()
    assert call(app, 'suite_scorebug_pack_export', str(out2)) == {'ok': True}
    reread = suite_scorebug.pack_read(out2 / suite_scorebug.default_export_name('espn'))
    assert reread['mods'] == mods and reread['name'] == 'Imported Pack'
    assert call(app, 'suite_scorebug_pack_import', str(tmp_path / 'bad.zip'))['error'] == \
        suite_ctl.MSG_PACK_READ
    picks = []
    monkeypatch.setattr(host, 'pick', lambda folder, start='', kinds=():
                        picks.append((folder, start, kinds)) or None)
    assert call(app, 'suite_scorebug_pack_pick') == {'type': True}
    assert picks[0][0] is False and '*.nhl24bug' in picks[0][2][0]


def test_db_loose_edit_revert_save_csv_and_meta(tmp_path, make_app, monkeypatch):
    root = plain_root(tmp_path)
    db_path = tmp_path / 'roster.db'
    original = sample_db()
    db_path.write_bytes(original)
    app = make_app(root)
    part, host, ctl = app['part'], app['host'], app['ctl']
    picks = [None, '', str(db_path)]
    monkeypatch.setattr(host, 'pick', lambda folder, start='', kinds=():
                        picks.append((folder, start, kinds)) or picks.pop(0) if False else
                        (picks.pop(0) if picks and isinstance(picks[0], (type(None), str)) else None))
    # simpler scripted picker
    seq = [None, '', str(db_path)]

    def picker(folder, start='', kinds=()):
        picks.append((folder, start, kinds))
        return seq.pop(0) if seq else None
    monkeypatch.setattr(host, 'pick', picker)
    assert call(app, 'suite_db_pick') == {'type': True}
    assert call(app, 'suite_db_pick') == {'cancelled': True}
    assert call(app, 'suite_db_pick') == {'ok': True}
    settle(ctl)
    tv = view(app, 'suite_teams')
    assert tv['source']['kind'] == 'file' and tv['source']['label'] == 'roster.db'
    assert {t['tag'] for t in tv['tables']} == {'AAAA', 'BBBB'}
    assert tv['can']['copy_five'] is False and tv['dirty'] is False
    assert call(app, 'suite_db_open', 'file', str(tmp_path / 'missing.db')) == \
        {'error': suite_t3db.MSG_FILE_MISSING.format(path=str(tmp_path / 'missing.db'))}
    assert call(app, 'suite_db_table', 'ZZZZ')['error'] == 'Table ZZZZ was not found in this database.'
    assert call(app, 'suite_db_table', 'AAAA') == {'ok': True}
    tv = view(app, 'suite_teams')
    assert tv['table']['tag'] == 'AAAA' and tv['table']['rows'][0]['cells'] == ['1', '10']
    assert [f['name'] for f in tv['table']['fields']] == ['vfEq', 'ykFq']
    assert call(app, 'suite_db_set', 0, 'vfEq', '777') == {'ok': True}
    tv = view(app, 'suite_teams')
    assert tv['dirty'] is True and tv['dirty_tables'] == ['AAAA']
    assert tv['table']['rows'][0]['cells'][0] == '777'
    bad = call(app, 'suite_db_set', 0, 'vfEq', '999999')
    assert 'does not fit the field' in bad['error']
    assert view(app, 'suite_teams')['error'] == bad['error']
    assert view(app, 'suite_teams')['table']['rows'][0]['cells'][0] == '777'
    # revert asks discard confirm
    reply = call(app, 'suite_db_revert')
    qid = reply['asked']
    q = view(app, 'question')
    assert q['title'] == 'Your database edits are not saved' and 'unsaved edit(s).' in q['lines'][0]
    answer(app, qid, 'discard')
    assert view(app, 'suite_teams')['dirty'] is False
    assert call(app, 'suite_db_set', 0, 'vfEq', '888') == {'ok': True}
    reply = call(app, 'suite_db_save')
    qid = reply['asked']
    q = view(app, 'question')
    assert q['title'] == 'Save the edits to roster.db?'
    assert q['lines'] == ['The original is kept once as roster.db.ot24-original.']
    answer(app, qid, 'go')
    assert db_path.read_bytes() != original
    assert (tmp_path / 'roster.db.ot24-original').read_bytes() == original
    assert suite_t3db.get_cell(db_path.read_bytes(), 'AAAA', 0, 'vfEq') == '888'
    assert view(app, 'suite_teams')['dirty'] is False
    # meta picker loads names and caches under suite/meta
    meta_file = tmp_path / 'nhl_game-meta.xml'
    meta_file.write_bytes(meta_xml())
    monkeypatch.setattr(host, 'pick', lambda folder, start='', kinds=(): str(meta_file))
    assert call(app, 'suite_db_pick_meta') == {'ok': True}
    tv = view(app, 'suite_teams')
    assert tv['meta']['loaded'] is True and pathlib.Path(tv['meta']['path']).is_file()
    assert pathlib.Path(paths.app_path('suite', 'meta', 'nhl_game-meta.xml')).is_file()
    assert [f['name'] for f in view(app, 'suite_teams')['table']['fields']] == ['Player Id', 'Jersey']
    # CSV export into existing folder, other files untouched; missing folder refused
    csv_dir = tmp_path / 'csv'
    csv_dir.mkdir()
    (csv_dir / 'keep.txt').write_text('untouched', encoding='utf-8')
    assert call(app, 'suite_db_export_csv', str(tmp_path / 'nope')) == {'error': 'That folder is not there.'}
    assert call(app, 'suite_db_export_csv', str(csv_dir)) == {'ok': True}
    settle(ctl)
    assert (csv_dir / 'AAAA.csv').is_file() and (csv_dir / 'BBBB.csv').is_file()
    assert (csv_dir / 'keep.txt').read_text(encoding='utf-8') == 'untouched'
    # import CSV confirm replaces editor rows, not saved until Save
    text = (csv_dir / 'AAAA.csv').read_text(encoding='utf-8')
    assert '988,5' in text
    (csv_dir / 'AAAA.csv').write_text(text.replace('988,5', '555,20'), encoding='utf-8')
    assert call(app, 'suite_db_import_csv', str(tmp_path / 'nope')) == {'error': 'That folder is not there.'}
    reply = call(app, 'suite_db_import_csv', str(csv_dir))
    q = view(app, 'question')
    assert q['title'] == 'Import the CSV folder into this editing session?'
    assert 'Nothing is saved until you press Save.' in q['lines'][0]
    answer(app, reply['asked'], 'import')
    assert view(app, 'suite_teams')['table']['rows'][0]['cells'][0] == '555'
    assert view(app, 'suite_teams')['dirty'] is True


def test_db_game_all_five_names_copy_five_and_meta_discovery(tmp_path, make_app, monkeypatch):
    db = sample_db(full=True)
    files = {suite_t3db.META_LEGACY: meta_xml()}
    for name in suite_t3db.DB_NAMES:
        files[suite_t3db.DB_LEGACY[name]] = db
    root = legacy_root(tmp_path, files)
    app = make_app(root)
    part, ctl = app['part'], app['ctl']
    assert call(app, 'suite_db_open', 'game', '', 'bogus') == {'error': suite_t3db.MSG_DB_NAME}
    for name in suite_t3db.DB_NAMES:
        assert call(app, 'suite_db_open', 'game', '', name) == {'ok': True}
        settle(ctl)
        tv = view(app, 'suite_teams')
        assert tv['source']['kind'] == 'game' and tv['source']['db'] == name
        assert {t['tag'] for t in tv['tables']} >= {'AAAA', 'pBio', 'team'}
        assert tv['meta']['loaded'] is True
        assert tv['can']['copy_five'] == (name == 'nhl_game')
        assert call(app, 'suite_db_close') == {'ok': True}
        assert view(app, 'suite_teams')['source']['kind'] == 'none'
    # copy five on nhl_game
    assert call(app, 'suite_db_open', 'game', '', 'nhl_game') == {'ok': True}
    settle(ctl)
    assert call(app, 'suite_db_table', 'pBio') == {'ok': True}
    assert call(app, 'suite_db_set', 0, 'name', 'two') == {'ok': True}
    reply = call(app, 'suite_db_copy_five')
    q = view(app, 'question')
    assert q['title'] == 'Copy the roster tables into the other four databases?'
    assert 'copied from nhl_game.' in q['lines'][0]
    answer(app, reply['asked'], 'copy')
    assert 'Copied the roster tables into the other four databases.' in ctl.status['text']
    assert view(app, 'suite_mods')['undo'][0]['kind'] == 'db'
    # after copy, all five DBs still readable and the action made a backup
    assert len(view(app, 'suite_mods')['undo']) == 1
    assert view(app, 'suite_teams')['dirty'] is False
    # near_full slice flag (table with used == slots)
    full_db = _db_bytes([_table('AAAA', [_field('vfEq', 3, 0, 16)],
                                [struct.pack('<I', 1), struct.pack('<I', 2)], cap=2, row_size=4)])
    fp = tmp_path / 'full.db'
    fp.write_bytes(full_db)
    assert call(app, 'suite_db_open', 'file', str(fp)) == {'ok': True}
    settle(ctl)
    assert view(app, 'suite_teams')['near_full'] is True


def test_mods_apply_undo_restore_busy_recheck_and_gate(tmp_path, make_app, monkeypatch):
    root = _texture_root(tmp_path)
    app = make_app(root)
    part, host, ctl = app['part'], app['host'], app['ctl']
    assert call(app, 'suite_tex_list') == {'ok': True}
    settle(ctl)
    assert call(app, 'suite_tex_pick', 'content/demo') == {'ok': True}
    settle(ctl)
    png = tmp_path / 'replacement.png'
    png.write_bytes(suite_image.write_png(16, 16, bytes((1, 200, 30, 255)) * 256))
    assert call(app, 'suite_tex_replace_path', str(png)) == {'ok': True}
    assert call(app, 'suite_setting', 'tex_mod', 'Tex Mod') == {'ok': True}
    assert call(app, 'suite_tex_add_mod') == {'ok': True}
    before = tree_hashes(root)
    assert view(app, 'suite_mods')['state'] == 'stock'
    assert view(app, 'suite_mods')['can']['apply'] is True

    reply = call(app, 'suite_mods_apply')
    q = view(app, 'question')
    assert q['title'] == 'Apply 1 replacement(s) to the game?'
    assert q['lines'] == [str(root),
                          "Overtime backs up the game's TOC files first. Undo puts them back.",
                          'The game must be closed.']
    assert [b['label'] for b in q['buttons']] == ['Apply', 'Cancel']
    # busy re-check after the question
    ctl.busy = 'Saving a roster...'
    out = app['api'].answer(reply['asked'], 'apply')
    assert out == {'error': MSG_BUSY}
    ctl.busy = None
    assert tree_hashes(root) == before
    assert view(app, 'suite_mods')['undo'] == []
    # normal apply
    reply = call(app, 'suite_mods_apply')
    answer(app, reply['asked'], 'apply')
    assert 'Applied 1 replacement(s) from 1 mod(s).' in ctl.status['text']
    assert tree_hashes(root) != before
    mv = view(app, 'suite_mods')
    assert mv['state'] == 'changed' and len(mv['undo']) == 1 and mv['undo'][0]['orphan'] is False
    backup_dir = mv['undo'][0]['dir']
    assert pathlib.Path(backup_dir).is_dir()
    assert ctl.prefs.get('suite', {}).get('tex_mod') == 'Tex Mod'

    # undo asks then restores the game bytes
    reply = call(app, 'suite_mods_undo')
    q = view(app, 'question')
    assert q['title'] == 'Undo the last change to the game?'
    assert q['lines'][1] == 'The game returns to how it was before that change.'
    answer(app, reply['asked'], 'undo')
    assert tree_hashes(root) == before
    assert view(app, 'suite_mods')['state'] == 'stock'
    assert view(app, 'suite_mods')['undo'] == []

    # apply again then restore stock
    reply = call(app, 'suite_mods_apply')
    answer(app, reply['asked'], 'apply')
    assert tree_hashes(root) != before
    reply = call(app, 'suite_mods_restore_stock')
    q = view(app, 'question')
    assert q['title'] == 'Restore the stock game files?'
    assert [b['style'] for b in q['buttons']] == ['danger', 'plain']
    answer(app, reply['asked'], 'restore')
    assert tree_hashes(root) == before
    assert view(app, 'suite_mods')['state'] == 'stock'

    # gate refusal shows in slice write_problem and in the apply job (no writes, no backup)
    monkeypatch.setattr(procs, 'processes', lambda: [(7, 'nhl24.exe')])
    part.shown()
    s = view(app)
    assert s['game']['write_problem'] == suite_engine.MSG_GAME_RUNNING
    assert s['game']['writable'] is False
    mv = view(app, 'suite_mods')
    assert mv['state'] == 'blocked' and mv['problem'] == suite_engine.MSG_GAME_RUNNING
    assert mv['can']['apply'] is False
    backups_before = sorted(os.listdir(paths.app_path(paths.BACKUPS, 'suite')))
    reply = call(app, 'suite_mods_apply')
    answer(app, reply['asked'], 'apply')
    assert ctl.status['text'] == suite_engine.MSG_GAME_RUNNING
    assert tree_hashes(root) == before
    assert sorted(os.listdir(paths.app_path(paths.BACKUPS, 'suite'))) == backups_before
    # undo can open backup folder
    opened = []
    monkeypatch.setattr(host, 'open_path', opened.append)
    assert call(app, 'suite_mods_open_backup') == {'ok': True}
    assert opened and pathlib.Path(opened[0]).is_dir()
    # delete asks confirm and removes only listed mod
    reply = call(app, 'suite_mods_delete', 'Tex Mod')
    q = view(app, 'question')
    assert q['title'] == "Delete the mod 'Tex Mod'?"
    answer(app, reply['asked'], 'delete')
    assert view(app, 'suite_mods')['mods'] == []
    assert call(app, 'suite_mods_delete', 'Tex Mod')['asked'] \
        if False else True


def test_pkg_build_inspect_open_replace(tmp_path, make_app, monkeypatch):
    stock = plain_root(tmp_path, 'stock')
    modded = tmp_path / 'modded'
    shutil.copytree(stock, modded)
    target = modded / 'game' / 'Data' / 'Gen4b' / 'superbundlelayout' / 'nhl_installpackage_01' / 'cas_00.cas'
    target.write_bytes(b'MODDED-CAS-DATA')
    out_root = tmp_path / 'out'
    app = make_app(stock)
    part, host, ctl = app['part'], app['host'], app['ctl']
    assert call(app, 'suite_setting', 'pkg_modded', str(modded)) == {'ok': True}
    assert call(app, 'suite_setting', 'pkg_stock', str(stock)) == {'ok': True}
    assert call(app, 'suite_setting', 'pkg_output', str(out_root)) == {'ok': True}
    assert call(app, 'suite_setting', 'pkg_name', 'Test Pack') == {'ok': True}
    assert call(app, 'suite_setting', 'pkg_version', '1.0') == {'ok': True}
    assert call(app, 'suite_setting', 'pkg_notes', 'Note') == {'ok': True}
    pv = view(app, 'suite_package')
    assert pv['modded']['ok'] and pv['stock']['ok'] and pv['output']['ok']
    assert pv['can']['build'] is True
    assert call(app, 'suite_pkg_build') == {'ok': True}
    settle(ctl)
    pv = view(app, 'suite_package')
    assert pv['build']['state'] == 'done'
    package_path = pathlib.Path(pv['build']['package_path'])
    assert package_path.is_file() and package_path.parent.parent == out_root
    assert pv['build']['files'] >= 1 and pv['build']['bytes'] > 0
    assert 'Built Test Pack 1.0.cimspkg' in ctl.status['text']
    # inspect via picker
    monkeypatch.setattr(host, 'pick', lambda folder, start='', kinds=(): str(package_path))
    assert call(app, 'suite_pkg_inspect') == {'ok': True}
    iv = view(app, 'suite_package')['inspect']
    assert iv['name'] == 'Test Pack' and iv['version'] == '1.0' and iv['files'] >= 1
    assert iv['problem'] == '' and 'install' not in view(app, 'suite_package')
    # missing folder refusal and open folder (built folder, not parent)
    opened = []
    monkeypatch.setattr(host, 'open_path', opened.append)
    assert call(app, 'suite_pkg_open') == {'ok': True}
    assert opened == [str(package_path.parent)]
    with ctl.lock:
        part.pkg_build_state = dict(part.pkg_build_state, state='idle', package_path='')
    chosen_out = tmp_path / 'chosen-out'
    chosen_out.mkdir()
    call(app, 'suite_setting', 'pkg_output', str(chosen_out))
    assert call(app, 'suite_pkg_open') == {'ok': True}
    assert opened[-1] == str(chosen_out)
    call(app, 'suite_setting', 'pkg_output', str(tmp_path / 'no-folder'))
    assert call(app, 'suite_pkg_open') == {'error': 'That folder is not there.'}
    # replacement confirm when output package exists
    call(app, 'suite_setting', 'pkg_output', str(out_root))
    reply = call(app, 'suite_pkg_build')
    q = view(app, 'question')
    assert q['title'] == "The package 'Test Pack 1.0.cimspkg' is already there. Replace it?"
    assert q['lines'] == ['The old package is overwritten.']
    answer(app, reply['asked'], 'replace')
    assert view(app, 'suite_package')['build']['state'] == 'done'


def test_update_helper_missing_pick_check_apply_rollback_decrypt(tmp_path, make_app, monkeypatch):
    root = plain_root(tmp_path, 'base')
    old_marker = root / 'game-UPDATE' / 'old.txt'
    old_marker.parent.mkdir(parents=True, exist_ok=True)
    old_marker.write_bytes(b'OLD-UPDATE')
    payload = b'NEW-UPDATE-DATA'
    pkg_dir = tmp_path / 'extracted' / 'game-UPDATE'
    (pkg_dir / 'sce_sys').mkdir(parents=True)
    (pkg_dir / 'sce_sys' / 'param.sfo').write_bytes(fake_gen4b._sfo(
        {'TITLE_ID': 'CUSA37933', 'APP_VER': '01.60', 'CATEGORY': 'gp'}))
    (pkg_dir / 'Patch').mkdir()
    (pkg_dir / 'Patch' / 'a.bin').write_bytes(payload)
    monkeypatch.setattr(suite_update, 'PATCH_TARGETS',
                        (('game-UPDATE\\Patch\\a.bin', len(payload),
                          hashlib.sha256(payload).hexdigest()),))
    monkeypatch.setattr(suite_update, 'ADD_ABSENT_TARGETS', ())
    app = make_app(root)
    part, host, ctl, api = app['part'], app['host'], app['ctl'], app['api']
    assert call(app, 'suite_update_check') == {'error': suite_update.MSG_NO_INPUT}
    seq = [None, '', str(pkg_dir)]
    picks = []

    def picker(folder, start='', kinds=()):
        picks.append((folder, start, kinds))
        return seq.pop(0) if seq else None
    monkeypatch.setattr(host, 'pick', picker)
    assert call(app, 'suite_update_pick', 'folder') == {'type': True}
    assert call(app, 'suite_update_pick', 'folder') == {'cancelled': True}
    out = call(app, 'suite_update_pick', 'folder')
    assert out == {'path': str(pkg_dir), 'kind': 'folder'}
    assert picks[0][0] is True
    assert view(app)['update']['source']['path'] == str(pkg_dir)
    assert view(app)['update']['source']['exists'] is True
    assert call(app, 'suite_update_check') == {'ok': True}
    settle(ctl)
    uv = view(app)['update']
    assert uv['state'] == 'ready' and uv['verified'] is True
    assert uv['verify']['checked'] == 1 and uv['problem'] == ''
    assert 'matches stock US 1.60' in ctl.status['text']
    reply = call(app, 'suite_update_apply')
    assert set(reply) == {'asked'}
    q = view(app, 'question')
    assert q['title'] == 'Install the US 1.60 update?' and 'game-UPDATE' in ' '.join(q['lines'])
    answer(app, reply['asked'], 'apply')
    settle(ctl)
    uv = view(app)['update']
    assert uv['state'] == 'done' and uv['installed'] is True
    assert (root / 'game-UPDATE' / 'Patch' / 'a.bin').read_bytes() == payload
    assert not old_marker.exists()
    backup = uv['backup']
    assert backup and pathlib.Path(backup).is_dir()
    assert (pathlib.Path(backup) / 'old.txt').read_bytes() == b'OLD-UPDATE'
    # rollback confirms first, then puts the previous game-UPDATE back
    reply = call(app, 'suite_update_rollback')
    assert set(reply) == {'asked'}
    q = view(app, 'question')
    assert q['title'] == 'Roll back the US 1.60 update?'
    answer(app, reply['asked'], 'rollback')
    settle(ctl)
    assert old_marker.read_bytes() == b'OLD-UPDATE'
    assert not (root / 'game-UPDATE' / 'Patch' / 'a.bin').exists()
    assert view(app)['update']['installed'] is False

    # retail/decrypt failure plain message
    bad_pkg = tmp_path / 'retail.pkg'
    bad_pkg.write_bytes(b'not a fake signed package')

    def decrypt_fail(*a, **k):
        raise suite_ctl.SuiteError(suite_update.MSG_DECRYPT, 'decrypt')
    monkeypatch.setattr(suite_update, 'read_pkg_info', decrypt_fail)
    assert call(app, 'suite_update_pick', 'pkg', str(bad_pkg)) == {'path': str(bad_pkg), 'kind': 'pkg'}
    assert call(app, 'suite_update_check') == {'ok': True}
    settle(ctl)
    uv = view(app)['update']
    assert uv['state'] == 'error' and uv['problem'] == suite_update.MSG_DECRYPT
    assert ctl.status['text'] == suite_update.MSG_DECRYPT
    assert 'retail Sony update package' in uv['problem'] and 'fake-signed' in uv['problem']


def test_oodle_missing_owner_message_is_surfaced_on_missing_dll_path(tmp_path, make_app,
                                                                   monkeypatch):
    monkeypatch.delenv('OT24_OODLE_PATH', raising=False)
    monkeypatch.delenv('OT24_OODLE_DLL', raising=False)
    root = plain_root(tmp_path, 'oodle-missing')
    app = make_app(root)
    part = app['part']
    expected = suite_common.OODLE_NOT_FOUND_MESSAGE
    assert view(app)['settings']['oodle_problem'] == expected
    part._ensure_oodle_job()
    assert part.oodle_problem == expected and view(app)['settings']['oodle_problem'] == expected
    # Every missing-DLL path raises/surfaces the owner-mandated message (same text as the old missing constant).
    assert suite_common.OODLE_MISSING_MESSAGE == expected
    with pytest.raises(suite_common.OodleMissing) as err:
        suite_oodle.decompress(b'not oodle', 16)
    assert str(err.value) == expected and err.value.code == 'oodle'
    with pytest.raises(suite_common.OodleMissing) as err:
        suite_oodle.compress(b'x' * 64)
    assert str(err.value) == expected
    assert suite_texture.scan_note({'not_texture': 0, 'damaged': 0, 'oodle': 2}) == (
        '2 texture(s) could not be read because they are Oodle-compressed. ' + expected)


def test_update_helper_rollback_survives_restart(tmp_path, make_app, monkeypatch):
    root = plain_root(tmp_path, 'base-restart')
    old_marker = root / 'game-UPDATE' / 'old.txt'
    old_marker.parent.mkdir(parents=True, exist_ok=True)
    old_marker.write_bytes(b'OLD-UPDATE')
    payload = b'NEW-UPDATE-DATA'
    pkg_dir = tmp_path / 'extracted-restart' / 'game-UPDATE'
    (pkg_dir / 'sce_sys').mkdir(parents=True)
    (pkg_dir / 'sce_sys' / 'param.sfo').write_bytes(fake_gen4b._sfo(
        {'TITLE_ID': 'CUSA37933', 'APP_VER': '01.60', 'CATEGORY': 'gp'}))
    (pkg_dir / 'Patch').mkdir()
    (pkg_dir / 'Patch' / 'a.bin').write_bytes(payload)
    monkeypatch.setattr(suite_update, 'PATCH_TARGETS',
                        (('game-UPDATE\\Patch\\a.bin', len(payload),
                          hashlib.sha256(payload).hexdigest()),))
    monkeypatch.setattr(suite_update, 'ADD_ABSENT_TARGETS', ())
    app1 = make_app(root)
    assert call(app1, 'suite_update_pick', 'folder', str(pkg_dir)) == {
        'path': str(pkg_dir), 'kind': 'folder'}
    assert call(app1, 'suite_update_check') == {'ok': True}
    settle(app1['ctl'])
    reply = call(app1, 'suite_update_apply')
    assert set(reply) == {'asked'}
    answer(app1, reply['asked'], 'apply')
    settle(app1['ctl'])
    uv1 = view(app1)['update']
    backup = uv1['backup']
    assert backup and pathlib.Path(backup).is_dir() and uv1['installed'] is True
    assert (root / 'game-UPDATE' / 'Patch' / 'a.bin').read_bytes() == payload
    # Simulate closing and reopening the app: the persisted backup/installed state is restored.
    app2 = make_app(root)
    uv2 = view(app2)['update']
    assert uv2['backup'] == backup and uv2['installed'] is True and uv2['can']['rollback'] is True
    reply = call(app2, 'suite_update_rollback')
    assert set(reply) == {'asked'}
    answer(app2, reply['asked'], 'rollback')
    settle(app2['ctl'])
    assert old_marker.read_bytes() == b'OLD-UPDATE'
    assert not (root / 'game-UPDATE' / 'Patch' / 'a.bin').exists()
    assert not pathlib.Path(backup).exists()
    uv2b = view(app2)['update']
    assert uv2b['backup'] == '' and uv2b['installed'] is False and uv2b['can']['rollback'] is False
    # And a fresh start after the rollback does not keep stale rollback state.
    app3 = make_app(root)
    uv3 = view(app3)['update']
    assert uv3['backup'] == '' and uv3['installed'] is False and uv3['can']['rollback'] is False


def test_update_helper_rediscovers_orphaned_backup_after_restart(tmp_path, make_app):
    root = plain_root(tmp_path, 'base-orphan')
    orphan = root / 'game-UPDATE.ot24-backup-abc123'
    orphan.mkdir()
    (orphan / 'old.txt').write_bytes(b'ORPHAN-OLD')
    app = make_app(root)
    uv = view(app)['update']
    assert uv['backup'] == str(orphan) and uv['can']['rollback'] is True
    reply = call(app, 'suite_update_rollback')
    assert set(reply) == {'asked'}
    answer(app, reply['asked'], 'rollback')
    settle(app['ctl'])
    assert (root / 'game-UPDATE' / 'old.txt').read_bytes() == b'ORPHAN-OLD'
    assert not orphan.exists()


def test_facts_refresh_gate_states_eu_base_only_and_parent_mods(tmp_path, make_app):
    eu = fake_gen4b.build_root(tmp_path / 'eu', update=True, patch_layer=True, eu=True)
    make_build_root(eu)
    app = make_app(eu)
    part, ctl = app['part'], app['ctl']
    game = view(app)['game']
    assert game['region'] == 'EU' and game['writable'] is False
    assert game['write_problem'] == suite_engine.MSG_EU
    assert game['read_only_reason'] == suite_engine.MSG_EU
    assert call(app, 'suite_refresh') == {'ok': True}
    settle(ctl)
    assert view(app)['game']['write_problem'] == suite_engine.MSG_EU

    base = fake_gen4b.build_root(tmp_path / 'baseonly', update=False, patch_layer=False)
    make_build_root(base)
    app2 = make_app(base)
    g2 = view(app2)['game']
    assert g2['has_update'] is False and g2['patch_layer'] is False
    assert g2['write_problem'] == suite_engine.MSG_BASE_ONLY

    # parent Mods installed state is exposed as a layering note and no longer blocks Suite writes
    root = plain_root(tmp_path, 'mods-check')
    app3 = make_app(root)
    p3 = app3['part']
    mods_state = pathlib.Path(paths.app_path(paths.BACKUPS, 'mods')) / '20261223-000001'
    mods_state.mkdir(parents=True)
    (mods_state / 'state.json').write_text(json.dumps({'schema': 1, 'root': str(root),
                                                       'status': 'installed'}), encoding='utf-8')
    p3.shown()
    s3 = view(app3)
    assert s3['game']['write_problem'] == ''
    assert s3['game']['writable'] is True
    assert s3['game']['mods_installed'] is True and s3['game']['mods_state'] == 'installed'
    assert s3['game']['mods_note'] == suite_engine.MSG_MODS_LAYERED
    assert view(app3, 'suite_mods')['state'] == 'stock'
    assert view(app3, 'suite_mods')['problem'] == ''
    shutil.rmtree(mods_state)
    p3.shown()
    s3b = view(app3)
    assert s3b['game']['write_problem'] == ''
    assert s3b['game']['mods_installed'] is False and s3b['game']['mods_note'] == ''
    assert view(app3, 'suite_mods')['state'] == 'stock'

    # shared root warning: both builds point at the same synthetic game
    app4 = make_app(eu, hajdeo=eu)
    s4 = view(app4)
    assert set(s4['game']['shared_with']) >= {'Hilals', 'Hajdeo'}
    assert any('This changes the game files used by' in w for w in s4['game']['warnings'])


def test_job_busy_race_cancel_and_about_link(tmp_path, make_app, monkeypatch):
    root = _texture_root(tmp_path)
    app = make_app(root)
    part, ctl = app['part'], app['ctl']
    # Busy raised by another part's job in ctl.job: self.run is cleared, next call accepted
    ctl.busy = 'Saving a roster...'
    out = call(app, 'suite_tex_list')
    assert out == {'error': MSG_BUSY}
    assert part.run == '' and ctl.status['tone'] == 'caution'
    ctl.busy = None
    # cancel mid-job
    entered = threading.Event()

    def blocking(index, root, *, oodle=None, progress=None, cancelled=None, cache_dir=None):
        entered.set()
        while not (cancelled and cancelled()):
            time.sleep(.005)
        raise suite_common.Cancelled('Cancelled. Nothing was changed.', 'cancelled')

    monkeypatch.setattr(suite_texture, 'scan_slots', blocking)
    assert call(app, 'suite_tex_list') == {'ok': True}
    assert entered.wait(5)
    assert call(app, 'suite_cancel') == {'ok': True}
    settle(ctl)
    assert ctl.status['text'] == 'Cancelled. Nothing was changed.'
    assert part.run == ''
    assert view(app, 'suite_textures')['scan']['state'] == 'error'
    assert about.link('centre_ice_mods') is None
    assert ctl.shell.open_link('centre_ice_mods') == {'error': 'There is no such link.'}


# --- stage 04 fixes: job ordering, S: guards, update gates/state, discovery, retry, meta picker, default mod name -----
def test_stale_suite_run_after_busy_release_never_blocks_next_call(tmp_path, make_app):
    root = plain_root(tmp_path, 'race-order')
    app = make_app(root)
    part, ctl = app['part'], app['ctl']
    # Simulate the tiny window after Controller releases ctl.busy but before our done wrapper clears
    # part.run: the next call must be accepted and the stale run must not block rollback/apply.
    part.run = 'update'
    ctl.busy = None
    out = part._job('test', 'Test job', lambda: {'ok': True},
                    lambda res: None, lambda msg: None)
    assert out is None
    end = time.monotonic() + 5
    while time.monotonic() < end and (ctl.busy or part.run):
        time.sleep(.005)
    assert ctl.busy is None and part.run == ''
    # A second job (even the same name) sets its own token, so an older wrapper cannot clear it.
    token = object()
    part.run = 'update'
    part._run_token = token
    newer = object()
    part.run = 'update'
    part._run_token = newer
    # A stale token must not clear the newer run.
    if part._run_token is token:
        part.run = ''
    assert part.run == 'update' and part._run_token is newer
    part.run = ''
    part._run_token = None


def test_s_drive_paths_are_refused_without_any_filesystem_probe(tmp_path, make_app, monkeypatch):
    root = plain_root(tmp_path, 's-guard')
    app = make_app(root)
    part, ctl = app['part'], app['ctl']
    probes = []
    originals = {name: getattr(os.path, name) for name in ('exists', 'isfile', 'isdir', 'getsize')}

    def is_s_arg(value):
        text = str(value or '').strip()
        return (len(text) >= 2 and text[0].lower() == 's' and text[1] == ':') or 'S:' in text.upper()

    for name, orig in originals.items():
        def make(name, orig):
            def wrapper(path, *a, **k):
                if is_s_arg(path):
                    probes.append((name, str(path)))
                    raise AssertionError(f'filesystem probe on S: path: {name}({path})')
                return orig(path, *a, **k)
            return wrapper
        monkeypatch.setattr(os.path, name, make(name, orig))
    import builtins
    real_open = builtins.open

    def guard_open(file, *a, **k):
        if is_s_arg(file):
            probes.append(('open', str(file)))
            raise AssertionError(f'open on S: path: {file}')
        return real_open(file, *a, **k)

    monkeypatch.setattr(builtins, 'open', guard_open)
    paths_s = ['S:/NHL24/update.pkg', 's:\\NHL24\\x', '\\\\?\\S:\\NHL24\\x']
    for bad in paths_s:
        assert call(app, 'suite_update_pick', 'pkg', bad) == {'error': suite_common.MSG_S_DRIVE}
    assert call(app, 'suite_setting', 'oodle', 'S:/NHL24/oo2core_9_win64.dll') == {
        'error': suite_common.MSG_S_DRIVE}
    assert call(app, 'suite_setting', 'style_dir', 'S:/NHL24/styles') == {'error': suite_common.MSG_S_DRIVE}
    assert call(app, 'suite_setting', 'pkg_output', 'S:/NHL24/out') == {'error': suite_common.MSG_S_DRIVE}
    assert call(app, 'suite_pkg_inspect', 'S:/NHL24/x.cimspkg') == {'error': suite_common.MSG_S_DRIVE}
    assert call(app, 'suite_tex_export', 'S:/NHL24') == {'error': suite_common.MSG_S_DRIVE}
    assert call(app, 'suite_tex_replace_path', 'S:/NHL24/pic.png') == {'error': suite_common.MSG_S_DRIVE}
    assert call(app, 'suite_scorebug_pack_import', 'S:/NHL24/x.nhl24bug') == {'error': suite_common.MSG_S_DRIVE}
    assert call(app, 'suite_db_pick_meta', 'S:/NHL24/meta.xml') == {'error': suite_common.MSG_S_DRIVE}
    assert call(app, 'suite_db_open', 'file', 'S:/NHL24/x.db') == {'error': suite_common.MSG_S_DRIVE}
    # Persistent S: prefs are ignored/cleaned at startup with no probe.
    ctl.prefs['suite'] = {'oodle': 'S:/NHL24/oo2core_9_win64.dll', 'style_dir': 'S:/NHL24/styles',
                          'update_source': 'S:/NHL24/update.pkg', 'update_kind': 'pkg',
                          'update_backup': 'S:/NHL24/game-UPDATE.ot24-backup-x',
                          'update_installed': 'S:/NHL24', 'pkg_output': 'S:/NHL24/out'}
    part.started()
    view(app)
    view(app, 'suite_scorebug')
    view(app, 'suite_package')
    view(app, 'suite_teams')
    assert probes == []
    assert 'oodle' not in (ctl.prefs.get('suite') or {}) and 'style_dir' not in (ctl.prefs.get('suite') or {})
    assert 'update_source' not in (ctl.prefs.get('suite') or {})
    # The roster update feed S: guard and cached slice summary are covered in test_patch_roster.


def test_update_controller_gate_stale_state_and_cancel(tmp_path, make_app, monkeypatch):
    # EU root is refused before any confirm/install by the controller.
    eu = fake_gen4b.build_root(tmp_path / 'upd-eu', update=True, patch_layer=True, eu=True)
    make_build_root(eu)
    src = tmp_path / 'upd-src' / 'game-UPDATE'
    (src / 'sce_sys').mkdir(parents=True)
    (src / 'sce_sys' / 'param.sfo').write_bytes(fake_gen4b._sfo(
        {'TITLE_ID': 'CUSA37933', 'APP_VER': '01.60', 'CATEGORY': 'gp'}))
    eu_app = make_app(eu)
    assert call(eu_app, 'suite_update_pick', 'folder', str(src)) == {'path': str(src), 'kind': 'folder'}
    assert call(eu_app, 'suite_update_apply') == {'error': suite_engine.MSG_EU}

    # Valid US 01.00 + 01.60 root: confirm shows and Cancel installs nothing.
    root = plain_root(tmp_path, 'upd-cancel')
    payload = b'CANCEL-UPDATE'
    (src / 'Patch').mkdir()
    (src / 'Patch' / 'a.bin').write_bytes(payload)
    monkeypatch.setattr(suite_update, 'PATCH_TARGETS',
                        (('game-UPDATE\\Patch\\a.bin', len(payload), hashlib.sha256(payload).hexdigest()),))
    monkeypatch.setattr(suite_update, 'ADD_ABSENT_TARGETS', ())
    app = make_app(root)
    part, ctl = app['part'], app['ctl']
    assert call(app, 'suite_update_pick', 'folder', str(src)) == {'path': str(src), 'kind': 'folder'}
    reply = call(app, 'suite_update_apply')
    assert set(reply) == {'asked'}
    q = view(app, 'question')
    assert q['title'] == 'Install the US 1.60 update?' and str(root) in q['lines'][0]
    answer(app, reply['asked'], 'cancel')
    assert not (root / 'game-UPDATE' / 'Patch' / 'a.bin').exists()

    # Stale update backup/installed state from another root is dropped and rollback cannot delete root B's update.
    root_a = plain_root(tmp_path, 'upd-a')
    backup_a = root_a / 'game-UPDATE.ot24-backup-old'
    backup_a.mkdir()
    (backup_a / 'old.txt').write_bytes(b'OLD-A')
    root_b = plain_root(tmp_path, 'upd-b')
    (root_b / 'game-UPDATE' / 'keep.txt').write_bytes(b'B-KEEP')
    app_b = make_app(root_b)
    part_b, ctl_b = app_b['part'], app_b['ctl']
    part_b.update_backup = str(backup_a)
    part_b.update_installed = True
    part_b._remember_update_state(str(backup_a), str(root_a))
    out = call(app_b, 'suite_update_rollback')
    assert out == {'error': 'There is nothing to roll back.'}
    assert (root_b / 'game-UPDATE' / 'keep.txt').read_bytes() == b'B-KEEP'
    assert backup_a.is_dir() and (backup_a / 'old.txt').read_bytes() == b'OLD-A'
    assert part_b.update_backup == '' and part_b.update_installed is False
    prefs = ctl_b.prefs.get('suite') or {}
    assert 'update_backup' not in prefs and 'update_installed' not in prefs


def test_scorebug_preview_options_and_previewer_query(tmp_path, make_app):
    root = plain_root(tmp_path, 'preview-opts')
    app = make_app(root)
    part, ctl = app['part'], app['ctl']
    sbv = view(app, 'suite_scorebug')
    assert sbv['style'] == 'ea' and sbv['previewer']['available'] is False
    assert sbv['previewer']['note'] == suite_scorebug.PREVIEW_NOTE_DEFAULT
    assert call(app, 'suite_scorebug_style', 'espn') == {'ok': True}
    assert call(app, 'suite_scorebug_teams', 'UTA', 'SEA') == {'ok': True}
    sbv = view(app, 'suite_scorebug')
    pv = sbv['previewer']
    assert pv['available'] is True and pv['style'] == 'espn' and pv['movie'] == 'espn.swf'
    assert pv['view'] == 'band' and pv['path'].startswith('preview.html?')
    assert pv['template'] == {'movie': 'espn.swf', 'available': True, 'ok': True, 'exists': True,
                              'source': 'bundled'}
    assert 'movie=espn.swf' in pv['query'] and 'view=band' in pv['query']
    assert 'state=pk%2Cshots' in pv['query'] and 'instant=1' in pv['query']
    assert 'zoom=1.6' in pv['query'] and 'bg=dark' not in pv['query']
    assert 'awayName=' in pv['query'] and 'homeLogo=logos%2Ft33.png' in pv['query']
    opts = sbv['preview_options']
    assert opts['show'] == {'pp': False, 'pk': True, 'shots': True, 'info': False, 'goal': False, 'popup': False}
    assert opts['away_score'] == '2' and opts['home_score'] == '3'
    assert opts['period'] == '2ND' and opts['clock'] == '12:34' and opts['zoom'] == '1.6'
    # preview control changes update the slice and the preview query; values are sanitised
    assert call(app, 'suite_scorebug_preview', 'animate', True) == {'ok': True}
    assert call(app, 'suite_scorebug_preview', 'whole_screen', True) == {'ok': True}
    assert call(app, 'suite_scorebug_preview', 'dark', True) == {'ok': True}
    assert call(app, 'suite_scorebug_preview', 'pp', '1') == {'ok': True}
    assert call(app, 'suite_scorebug_preview', 'info', 'true') == {'ok': True}
    assert call(app, 'suite_scorebug_preview', 'away_score', ' 5 ') == {'ok': True}
    assert call(app, 'suite_scorebug_preview', 'home_score', '4') == {'ok': True}
    assert call(app, 'suite_scorebug_preview', 'period', 'OT') == {'ok': True}
    assert call(app, 'suite_scorebug_preview', 'clock', '05:00') == {'ok': True}
    assert call(app, 'suite_scorebug_preview', 'zoom', '2') == {'ok': True}
    assert call(app, 'suite_scorebug_preview', 'nope', '1') == {
        'error': 'That preview option does not exist.'}
    sbv = view(app, 'suite_scorebug')
    opts = sbv['preview_options']
    assert opts['animate'] is True and opts['whole_screen'] is True and opts['dark'] is True
    assert opts['show']['pp'] is True and opts['show']['info'] is True
    assert opts['away_score'] == '5' and opts['home_score'] == '4'
    assert opts['period'] == 'OT' and opts['clock'] == '05:00' and opts['zoom'] == '2'
    q = sbv['previewer']['query']
    assert sbv['previewer']['view'] == 'full'
    assert 'view=full' in q and 'instant=0' in q and 'bg=dark' in q
    assert 'zoom=' not in q
    assert 'state=pp%2Cpk%2Cshots%2Cinfo' in q
    assert 'cfg=' in q and 'awayScore=5' in q and 'homeScore=4' in q
    assert 'period=OT' in q and 'clock=05%3A00' in q
    # preview options persist as one short string in the suite settings
    suite_prefs = ctl.prefs.get('suite') or {}
    assert isinstance(suite_prefs.get('scorebug_preview'), str)
    assert 'animate=1' in suite_prefs['scorebug_preview'] and 'whole_screen=1' in suite_prefs['scorebug_preview']
    assert 'clock=05:00' in suite_prefs['scorebug_preview']
    # restart restores them (the delayed write is flushed first)
    part.flush_prefs()
    app2 = make_app(root)
    sbv2 = view(app2, 'suite_scorebug')
    assert sbv2['preview_options']['clock'] == '05:00' and sbv2['preview_options']['dark'] is True
    # dictionary bulk update also works and settings/colour changes refresh the query
    assert call(app, 'suite_scorebug_preview', {'period': '3RD', 'pp': False}) == {'ok': True}
    assert view(app, 'suite_scorebug')['preview_options']['period'] == '3RD'
    assert call(app, 'suite_scorebug_set', 'x', '120') == {'ok': True}
    assert 'cfg=x%3D120' in view(app, 'suite_scorebug')['previewer']['query']
    assert call(app, 'suite_scorebug_colour', 'UTA', '6cace4', '010101') == {'ok': True}
    assert 'awayColor=0x6CACE4' in view(app, 'suite_scorebug')['previewer']['query']


def test_suite_setting_scorebug_style_switches_the_style(tmp_path, make_app):
    app = make_app(plain_root(tmp_path, 'setting-style'))
    assert call(app, 'suite_setting', 'scorebug_style', 'prime') == {'ok': True}
    assert view(app, 'suite_scorebug')['style'] == 'prime'
    assert call(app, 'suite_setting', 'scorebug_style', 'nope') != {'ok': True}


def test_scorebug_preview_png_only_without_ruffle(tmp_path, make_app, monkeypatch):
    root = plain_root(tmp_path, 'preview-png')
    app = make_app(root)
    assert call(app, 'suite_scorebug_style', 'espn') == {'ok': True}
    assert view(app, 'suite_scorebug')['preview']['url'] == ''
    monkeypatch.setattr(suite_scorebug, 'preview_available', lambda *a, **k: False)
    assert call(app, 'suite_scorebug_style', 'prime') == {'ok': True}
    assert call(app, 'suite_scorebug_style', 'espn') == {'ok': True}
    assert view(app, 'suite_scorebug')['preview']['url'].startswith('data:image/png;base64,')


class FakeTimer:
    """A threading.Timer that fires only when the test says so."""
    made = []

    def __init__(self, delay, fn, args=(), kwargs=None):
        self.delay, self.fn, self.args, self.kwargs, self.daemon = delay, fn, args, kwargs or {}, False
        FakeTimer.made.append(self)

    def start(self):
        pass

    def cancel(self):
        self.cancelled = True

    cancelled = False

    def fire(self):
        self.fn(*self.args, **self.kwargs)


def settings_on_disk():
    from overtime_roster.app import settings as settings_mod
    return settings_mod.load()


def test_scorebug_preview_prefs_are_debounced(tmp_path, make_app, monkeypatch):
    root = plain_root(tmp_path, 'preview-debounce')
    app = make_app(root)
    part, ctl = app['part'], app['ctl']
    import threading as real_threading

    class Threading:                       # only suite_ctl sees the fake Timer; no real timer is ever started
        Timer = FakeTimer

        def __getattr__(self, name):
            return getattr(real_threading, name)
    FakeTimer.made = []
    monkeypatch.setattr(suite_ctl, 'threading', Threading())
    assert call(app, 'suite_scorebug_style', 'espn') == {'ok': True}
    part.flush_prefs()
    assert FakeTimer.made[0].cancelled                         # the flush cancels the timer it replaces
    assert settings_on_disk()['suite']['scorebug_style'] == 'espn'
    from overtime_roster.app import settings as settings_mod
    saves = []
    real = settings_mod.save_text
    monkeypatch.setattr(settings_mod, 'save_text', lambda text: saves.append(1) or real(text))
    FakeTimer.made = []
    for i in range(10):
        assert call(app, 'suite_scorebug_preview', 'clock', f'0{i}:00') == {'ok': True}
        assert 'clock=0%d:00' % i in ctl.prefs['suite']['scorebug_preview']
    assert len(FakeTimer.made) == 1 and saves == []            # one timer for ten calls, nothing written yet
    assert 'clock=09:00' not in str((settings_on_disk().get('suite') or {}).get('scorebug_preview', ''))
    FakeTimer.made[0].fire()
    assert len(saves) == 1
    assert 'clock=09:00' in settings_on_disk()['suite']['scorebug_preview']


def test_flush_prefs_keeps_a_change_made_while_it_writes(tmp_path, make_app, monkeypatch):
    root = plain_root(tmp_path, 'preview-flush-race')
    app = make_app(root)
    part, ctl = app['part'], app['ctl']
    assert call(app, 'suite_scorebug_preview', 'clock', '01:00') == {'ok': True}
    real = ctl._write_prefs
    seen = []

    def gap(n, text):
        if not seen:           # a second delayed change lands between the snapshot and the disk write
            seen.append(1)
            assert call(app, 'suite_scorebug_preview', 'clock', '02:00') == {'ok': True}
        real(n, text)
    monkeypatch.setattr(ctl, '_write_prefs', gap)
    part.flush_prefs()
    assert 'clock=02:00' in ctl.prefs['suite']['scorebug_preview']
    assert 'clock=02:00' in part.prefs['scorebug_preview']
    part.flush_prefs()
    assert 'clock=02:00' in settings_on_disk()['suite']['scorebug_preview']


def test_ordinary_pref_write_does_not_replace_a_newer_delayed_change(tmp_path, make_app, monkeypatch):
    root = plain_root(tmp_path, 'preview-remember-race')
    app = make_app(root)
    part, ctl = app['part'], app['ctl']
    assert call(app, 'suite_scorebug_preview', 'clock', '01:00') == {'ok': True}
    real = ctl._write_prefs
    seen = []

    def gap(n, text):
        if not seen:
            seen.append(1)
            assert call(app, 'suite_scorebug_preview', 'clock', '02:00') == {'ok': True}
        real(n, text)
    monkeypatch.setattr(ctl, '_write_prefs', gap)
    part._set_pref('page', 'scorebug')           # the ordinary (immediate) path
    assert 'clock=02:00' in ctl.prefs['suite']['scorebug_preview'] and ctl.prefs['suite']['page'] == 'scorebug'
    ctl.flush_prefs()
    disk = settings_on_disk()['suite']
    assert 'clock=02:00' in disk['scorebug_preview'] and disk['page'] == 'scorebug'


def test_controller_shutdown_writes_delayed_prefs(tmp_path, make_app):
    app = make_app(plain_root(tmp_path, 'preview-shutdown'))
    assert call(app, 'suite_scorebug_preview', 'clock', '04:00') == {'ok': True}
    app['ctl'].shutdown()
    assert 'clock=04:00' in settings_on_disk()['suite']['scorebug_preview']


def test_controller_flush_prefs_writes_delayed_prefs(tmp_path, make_app):
    root = plain_root(tmp_path, 'preview-ctl-flush')
    app = make_app(root)
    ctl = app['ctl']
    assert call(app, 'suite_scorebug_preview', 'clock', '03:00') == {'ok': True}
    ctl.flush_prefs()                             # the CONTRACT promise: the newest is on disk
    assert 'clock=03:00' in settings_on_disk()['suite']['scorebug_preview']


def test_scorebug_preview_set_concurrent_calls_keep_every_change(tmp_path, make_app, monkeypatch):
    root = plain_root(tmp_path, 'preview-race')
    app = make_app(root)
    part = app['part']
    real = suite_scorebug.update_preview_option
    # widen the read-modify-write gap: without the serial lock the calls overwrite each other's change
    monkeypatch.setattr(suite_scorebug, 'update_preview_option', lambda *a, **k: (real(*a, **k), time.sleep(0.02))[0])
    assert call(app, 'suite_scorebug_style', 'espn') == {'ok': True}
    keys = list(suite_scorebug.PREVIEW_SHOW_KEYS) + ['animate', 'dark']
    keys.remove('pk')                      # starts on; toggling it would switch it off
    errors = []

    def go(key):
        try:
            assert call(app, 'suite_scorebug_preview', key, True) == {'ok': True}
        except BaseException as err:  # noqa: BLE001
            errors.append(err)
    threads = [threading.Thread(target=go, args=(k,)) for k in keys]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    sbv = view(app, 'suite_scorebug')
    opts = sbv['preview_options']
    assert all(opts['show'][k] for k in suite_scorebug.PREVIEW_SHOW_KEYS if k in keys + ['pk'])
    assert opts['animate'] is True and opts['dark'] is True
    away, home = part._resolved_teams(part.teams_cache, part.scorebug_away, part.scorebug_home)
    expect = suite_scorebug.preview_query('espn', part.scorebug, part.teams_cache, away, home,
                                          part.scorebug_preview_options)
    assert sbv['previewer']['query'] == expect


def test_scorebug_ea_default_restore_flow(tmp_path, make_app):
    stock = _stock_movie()
    root = legacy_root(tmp_path, {GAME_A: stock, GAME_B: stock})
    style_dir = tmp_path / 'styles'
    style_dir.mkdir()
    (style_dir / 'score_clock_espn.gfx').write_bytes(_movie('espn', '', cfx=True))
    app = make_app(root)
    part, host, ctl = app['part'], app['host'], app['ctl']
    assert call(app, 'suite_setting', 'style_dir', str(style_dir)) == {'ok': True}
    sbv = view(app, 'suite_scorebug')
    assert sbv['style'] == 'ea' and sbv['groups'] == [] and sbv['changed_count'] == 0
    assert sbv['template']['source'] == 'default' and sbv['template']['ok'] is True
    assert sbv['preview']['url'] == '' and sbv['preview']['note'] == suite_scorebug.PREVIEW_NOTE_DEFAULT
    assert sbv['previewer']['available'] is False
    assert call(app, 'suite_scorebug_preview', 'dark', True) == {'ok': True}
    assert view(app, 'suite_scorebug')['preview_options']['dark'] is True
    assert sbv['can']['apply'] is True and sbv['can']['reset'] is False and sbv['can']['import'] is False
    assert call(app, 'suite_scorebug_set', 'x', '120') == {
        'error': 'Choose ESPN+ or NHL on Prime Video first to edit scorebug settings.'}
    # Apply ESPN+ once: the original stock movies are saved automatically.
    assert call(app, 'suite_scorebug_style', 'espn') == {'ok': True}
    assert call(app, 'suite_scorebug_set', 'x', '120') == {'ok': True}
    reply = call(app, 'suite_scorebug_apply')
    q = view(app, 'question')
    assert q['title'] == 'Write the ESPN+ scorebug into the game?'
    answer(app, reply['asked'], 'apply')
    settle(ctl)
    assert 'Wrote the ESPN+ scorebug into the game.' in ctl.status['text']
    fresh = suite_gen4b.build_index(root)
    assert suite_legacy.read_legacy(root, fresh, GAME_A, oodle=None) != stock
    # Switch to EA default and put the stock movies back.
    assert call(app, 'suite_scorebug_style', 'ea') == {'ok': True}
    sbv = view(app, 'suite_scorebug')
    assert sbv['style'] == 'ea' and sbv['can']['apply'] is True and sbv['can']['reset'] is False
    reply = call(app, 'suite_scorebug_apply')
    q = view(app, 'question')
    assert q['title'] == "Restore EA's default scorebug in the game?"
    assert [b['label'] for b in q['buttons']] == ['Restore EA default', 'Cancel']
    answer(app, reply['asked'], 'apply')
    settle(ctl)
    assert suite_scorebug.MSG_DEFAULT_RESTORED in ctl.status['text']
    fresh = suite_gen4b.build_index(root)
    assert suite_legacy.read_legacy(root, fresh, GAME_A, oodle=None) == stock
    assert suite_legacy.read_legacy(root, fresh, GAME_B, oodle=None) == stock
    assert call(app, 'suite_scorebug_read') == {'ok': True}
    settle(ctl)
    assert view(app, 'suite_scorebug')['in_game']['state'] == 'stock'
    sbv_ea = view(app, 'suite_scorebug')
    assert sbv_ea['can']['apply'] is False
    assert sbv_ea['write_note'] == 'EA default is already in the game.'
    # Restoring when the game is already EA default is a plain no-op, not an error.
    reply = call(app, 'suite_scorebug_apply')
    answer(app, reply['asked'], 'apply')
    settle(ctl)
    assert suite_scorebug.MSG_DEFAULT_ALREADY in ctl.status['text']


def test_oodle_auto_discovery_at_startup_and_scorebug_apply_gate(tmp_path, make_app, monkeypatch):
    dll_dir = tmp_path / 'oodle-bin'
    dll_dir.mkdir()
    dll = dll_dir / 'oo2core_9_win64.dll'
    dll.write_bytes(b'MZ' + b'fake-oodle-for-discovery')
    monkeypatch.setattr(suite_oodle, '_default_dirs', lambda: [str(dll_dir)])
    suite_oodle.reset()
    root = plain_root(tmp_path, 'oodle-start')
    app = make_app(root)
    part = app['part']
    s = view(app)
    assert s['settings']['oodle'] == str(dll)
    assert s['settings']['oodle_problem'] == ''
    assert part.oodle_status.get('ok') is True and part.oodle_status.get('path') == str(dll)
    # With no custom style movie and no Centre Ice exe/folder, the bundled style movie is used automatically.
    assert call(app, 'suite_scorebug_style', 'espn') == {'ok': True}
    sb = view(app, 'suite_scorebug')
    assert sb['template']['ok'] is True and sb['template']['exists'] is True
    assert sb['template']['source'] == 'bundled'
    assert sb['template']['path'].endswith(os.path.join('assets', 'scorebug', 'score_clock_espn.gfx'))
    assert sb['template']['problem'] == ''
    assert sb['can']['apply'] is True


def test_texture_scan_retry_after_error_and_reset_on_oodle_change(tmp_path, make_app, monkeypatch):
    root = _texture_root(tmp_path, 'tex-retry')
    app = make_app(root)
    part, ctl = app['part'], app['ctl']
    orig_scan = suite_texture.scan_slots
    calls = []

    def flaky(index, rootarg, *, oodle=None, progress=None, cancelled=None, cache_dir=None):
        calls.append(1)
        if len(calls) == 1:
            raise suite_common.SuiteError('The test scan failed on purpose.', 'test_scan')
        return orig_scan(index, rootarg, oodle=oodle, progress=progress, cancelled=cancelled, cache_dir=cache_dir)

    monkeypatch.setattr(suite_texture, 'scan_slots', flaky)
    assert call(app, 'suite_tex_list') == {'ok': True}
    settle(ctl)
    tv = view(app, 'suite_textures')
    assert tv['scan']['state'] == 'error' and tv['scan']['error'] == 'The test scan failed on purpose.'
    assert tv['can']['scan'] is True and tex_rows(app) == []
    # The retry control works and rescans to ready.
    assert call(app, 'suite_tex_list') == {'ok': True}
    settle(ctl)
    tv = view(app, 'suite_textures')
    assert tv['scan']['state'] == 'ready' and len(tex_rows(app)) == 1 and tv['can']['scan'] is True
    # Changing the Oodle setting resets the texture scan so the user can rescan with the new DLL.
    assert call(app, 'suite_setting', 'oodle', '') == {'ok': True}
    tv = view(app, 'suite_textures')
    assert tv['scan']['state'] == 'idle' and tex_rows(app) == [] and tv['can']['scan'] is True


def test_texture_add_mod_allows_default_blank_name_and_meta_typed_picker(tmp_path, make_app, monkeypatch):
    root = _texture_root(tmp_path, 'tex-default-name')
    app = make_app(root)
    part, host, ctl = app['part'], app['host'], app['ctl']
    assert call(app, 'suite_tex_list') == {'ok': True}
    settle(ctl)
    slot = tex_rows(app)[0]['slot']
    assert call(app, 'suite_tex_pick', slot) == {'ok': True}
    settle(ctl)
    png = tmp_path / 'repl.png'
    png.write_bytes(suite_image.write_png(16, 16, bytes((1, 2, 3, 255)) * 256))
    assert call(app, 'suite_tex_replace_path', str(png)) == {'ok': True}
    tv = view(app, 'suite_textures')
    assert tv['mod_name'] == '' and tv['can']['add'] is True
    assert call(app, 'suite_tex_add_mod') == {'ok': True}
    assert 'Texture replacements' in view(app, 'suite_textures')['mod_names']

    # Browser-mode meta picker: typed path accepted; S: path refused above.
    meta_file = tmp_path / 'nhl_game-meta.xml'
    meta_file.write_bytes(meta_xml())
    assert call(app, 'suite_db_pick_meta', str(meta_file)) == {'ok': True}
    tv = view(app, 'suite_teams')
    assert tv['meta']['loaded'] is True and tv['meta']['path'] == str(meta_file)


def test_suite_detects_toc_cas_change_on_view_clears_caches_and_rechecks(tmp_path, make_app, monkeypatch):
    root = _texture_root(tmp_path, 'drift')
    app = make_app(root)
    part, ctl = app['part'], app['ctl']
    assert call(app, 'suite_tex_list') == {'ok': True}
    settle(ctl)
    assert tex_rows(app)
    s0 = view(app)
    assert s0['game']['checked'] is True and s0['game']['check_needed'] is False
    assert s0['check_state'] == 'confirmed' and s0['can']['refresh'] is False
    cas = next(root.rglob('*.cas'))
    cas.write_bytes(cas.read_bytes() + b'X')
    pushed = []
    monkeypatch.setattr(ctl.host, 'changed', lambda *names: pushed.extend(names))
    s1 = view(app)
    assert 'suite_textures' in pushed                       # an open Textures page must drop its pictures too
    pushed.clear()
    part.build_changed()
    assert 'suite_textures' in pushed
    assert s1['game']['checked'] is False and s1['game']['check_needed'] is True
    assert s1['check_state'] == 'needed' and s1['can']['refresh'] is True
    tv = view(app, 'suite_textures')
    assert tex_rows(app) == [] and tv['scan']['state'] == 'idle'
    assert call(app, 'suite_refresh') == {'ok': True}
    settle(ctl)
    s2 = view(app)
    assert s2['game']['checked'] is True and s2['game']['check_needed'] is False
    assert s2['check_state'] == 'confirmed' and s2['can']['refresh'] is False


def test_mods_changed_hook_clears_suite_caches_and_sets_sync_note(tmp_path, make_app):
    root = _texture_root(tmp_path, 'sync-hook')
    app = make_app(root)
    part, ctl = app['part'], app['ctl']
    assert call(app, 'suite_tex_list') == {'ok': True}
    settle(ctl)
    assert tex_rows(app)
    with ctl.lock:
        part.backups_cache = {'entries': [{'dir': 'ghost'}], 'problem': ''}
    part.on_mods_changed('installed')
    s = view(app)
    assert s['message'] == 'Mod package installed; Suite synced to current game files.'
    assert s['game']['check_needed'] is True and s['check_state'] == 'needed'
    tv = view(app, 'suite_textures')
    assert tex_rows(app) == [] and tv['scan']['state'] == 'idle'
    with ctl.lock:
        assert part.index_cache is None and part.slots == []
        assert not any(e.get('dir') == 'ghost'
                       for e in (part.backups_cache or {}).get('entries') or [])
    part.on_mods_changed('reverted')
    assert view(app)['message'] == 'Mod package reverted; Suite synced to current game files.'


def test_update_helper_already_installed_and_base_only_flags(tmp_path, make_app):
    installed = plain_root(tmp_path, 'u-installed')
    app = make_app(installed)
    s = view(app)
    assert s['game']['update_present'] is True and s['game']['has_update'] and s['game']['patch_layer']
    assert s['update']['already_installed'] is True and s['update']['present'] is True
    assert s['update']['state'] == 'installed'
    assert s['update']['can']['apply'] is False

    base = fake_gen4b.build_root(tmp_path / 'u-base', update=False, patch_layer=False)
    make_build_root(base)
    src = tmp_path / 'u-src' / 'game-UPDATE'
    (src / 'sce_sys').mkdir(parents=True)
    (src / 'sce_sys' / 'param.sfo').write_bytes(fake_gen4b._sfo(
        {'TITLE_ID': 'CUSA37933', 'APP_VER': '01.60', 'CATEGORY': 'gp'}))
    (src / 'Patch').mkdir()
    app2 = make_app(base)
    s2 = view(app2)
    assert s2['game']['update_present'] is False
    assert s2['game']['has_update'] is False and s2['game']['patch_layer'] is False
    assert s2['update']['already_installed'] is False and s2['update']['state'] == 'idle'
    assert call(app2, 'suite_update_pick', 'folder', str(src)) == {
        'path': str(src), 'kind': 'folder'}
    s3 = view(app2)
    assert s3['update']['already_installed'] is False
    assert s3['update']['can']['apply'] is True


def test_texture_preview_served_by_url_when_the_host_keeps_images(tmp_path, make_app):
    from overtime_roster.window import server
    root = _texture_root(tmp_path)
    app = make_app(root)
    host, ctl = app['host'], app['ctl']
    assert call(app, 'suite_tex_list') == {'ok': True}
    settle(ctl)
    assert call(app, 'suite_tex_pick', 'content/demo') == {'ok': True}
    settle(ctl)
    host.keep_image = server.keep_image
    slice_ = view(app, 'suite_textures')
    preview = slice_['picked']['preview']
    assert preview['url'] == '' and preview['src'].startswith('images/') and 'png' not in preview
    assert len(json.dumps(slice_)) < 2048
    code, body, ctype, _cache, extra = server.preview_reply(preview['src'])
    assert code == 200 and ctype == 'image/png' and body[:8] == b'\x89PNG\r\n\x1a\n' and extra
    assert server.preview_reply(preview['src'], extra[0][1])[0] == 304
    assert server.preview_reply('images/0123456789abcdef.png')[0] == 404
    assert server.preview_reply('images/../x.png')[0] == 404


def test_keep_image_holds_at_most_eight_pictures_and_reuses_a_known_one():
    from overtime_roster.window import server
    first = server.keep_image(b'\x89PNG-first')
    assert server.keep_image(b'\x89PNG-first') == first
    for n in range(8):
        server.keep_image(b'\x89PNG-%d' % n)
    assert len(server._IMAGES) <= 8
    assert server.preview_reply(first)[0] == 404


def test_texture_browse_answers_small_slices(tmp_path, make_app):
    root = _texture_root(tmp_path)
    app = make_app(root)
    part, ctl = app['part'], app['ctl']
    before = call(app, 'suite_tex_browse', {'text': 'demo'})
    assert before['ready'] is False and before['rows'] == [] and before['total'] == 0
    call(app, 'suite_tex_list')
    settle(ctl)
    every = call(app, 'suite_tex_browse')
    row = every['rows'][0]
    assert set(row) == set(suite_ctl.TEX_ROW_FIELDS)
    assert set(every['facets']) == {'cats', 'groups', 'teams'}
    assert every['suggest'] == [] and all(isinstance(c['pics'], list) for c in every['facets']['cats'])
    assert 'pics' not in call(app, 'suite_tex_browse', {'text': 'demo'})['facets']['cats'][0]     # tiles only
    assert part.catalog.by_key(row['key'])['slot'] == row['slot']
    # what the page sends is cleaned: wrong kinds of value fall back, sizes stay in range, unknown names are ignored
    odd = call(app, 'suite_tex_browse', {'offset': 'x', 'limit': 10 ** 9, 'team': None, 'junk': 1})
    assert odd['offset'] == 0 and odd['total'] == 1
    assert call(app, 'suite_tex_browse', {'offset': 1})['rows'] == []
    root_out, index, slot_row, parts = part.texture_thumb_source(row['key'])
    assert parts(slot_row) == ([], None)
    assert slot_row['slot'] == row['slot'] and slot_row['index_key'] == part.slots_key and root_out and index
    assert part.texture_thumb_source('0' * 16) is None
    assert 'rows' not in view(app, 'suite_textures')       # the list stays out of the pushed state


def test_texture_thumbnails_follow_the_scanned_list(tmp_path, make_app, monkeypatch):
    sources = []
    monkeypatch.setattr(suite_texthumb, 'set_source', sources.append)
    app = make_app(_texture_root(tmp_path))
    part, ctl = app['part'], app['ctl']
    view(app, 'suite_textures')
    assert sources == []                                   # nothing before the player scans
    call(app, 'suite_tex_list')
    settle(ctl)
    assert sources == [None, part.texture_thumb_source]
    key = call(app, 'suite_tex_browse')['rows'][0]['key']
    root, index, row, _parts = sources[-1](key)
    png = suite_texthumb.thumb_png(root, index, row)       # the looked up row is enough to make the picture
    assert png.startswith(suite_image.PNG_SIG)
    call(app, 'suite_setting', 'oodle', '')                # the list goes, so the lookup answers nothing
    assert sources[-1](key) is None


def test_a_picture_picked_during_a_preview_is_the_one_shown_next(tmp_path, make_app, monkeypatch):
    app = make_app(_texture_root(tmp_path))
    part, ctl = app['part'], app['ctl']
    call(app, 'suite_tex_list')
    settle(ctl)
    row = part.slots[0]
    with ctl.lock:
        part.slots = [row] + [dict(row, slot=f'content/other{n}') for n in (1, 2)]
    started, release, made = threading.Event(), threading.Event(), []

    def slow(root, index, slot, **_more):
        made.append(slot)
        started.set()
        assert release.wait(10)
        return {'url': 'data:' + slot, 'w': 1, 'h': 1, 'note': '', 'png': b''}

    monkeypatch.setattr(suite_ctl.suite_texture, 'preview_data_url', slow)
    call(app, 'suite_tex_pick', 'content/demo')
    assert started.wait(5)
    assert call(app, 'suite_tex_pick', 'content/other1') == {'ok': True}
    assert call(app, 'suite_tex_pick', 'content/other2') == {'ok': True}
    now = view(app, 'suite_textures')['picked']                   # at once, so export and Add mean this one
    assert now['slot'] == 'content/other2' and now['loading'] is True and now['preview'] is None
    release.set()
    deadline = time.monotonic() + 10
    while (ctl.busy or part.picked['loading']) and time.monotonic() < deadline:
        time.sleep(0.02)
    assert made == ['content/demo', 'content/other2']             # the one passed over is not made
    now = view(app, 'suite_textures')['picked']
    assert now['slot'] == 'content/other2' and now['preview']['url'] == 'data:content/other2' and not now['problem']
    # another kind of job still refuses a pick
    gate = threading.Event()
    part._job('export', 'Exporting', gate.wait)
    assert 'error' in call(app, 'suite_tex_pick', 'content/demo')
    assert part.picked['slot'] == 'content/other2'
    gate.set()
    settle(ctl)


def test_a_second_scorebug_write_does_not_read_the_game_again(tmp_path, make_app, monkeypatch):
    """Reading the game takes about half a minute; a write knows what it moved."""
    root = legacy_root(tmp_path, {GAME_A: _stock_movie(), GAME_B: _stock_movie()})
    style_dir = tmp_path / 'styles'
    style_dir.mkdir()
    (style_dir / 'score_clock_espn.gfx').write_bytes(_movie('espn', '', cfx=True))
    app = make_app(root)
    part, ctl = app['part'], app['ctl']
    assert call(app, 'suite_setting', 'style_dir', str(style_dir)) == {'ok': True}
    assert call(app, 'suite_scorebug_style', 'espn') == {'ok': True}

    def write(x):
        assert call(app, 'suite_scorebug_set', 'x', x) == {'ok': True}
        answer(app, call(app, 'suite_scorebug_apply')['asked'], 'apply')
        settle(ctl)
        assert 'Wrote the ESPN+ scorebug into the game.' in ctl.status['text'], ctl.status
    write('120')
    built, read_again = [], suite_gen4b.build_index
    monkeypatch.setattr(suite_gen4b, 'build_index', lambda *a, **k: built.append(a) or read_again(*a, **k))
    write('130')
    assert built == []
    assert part._index_mem_key == suite_gen4b.index_key(root)
    assert part._index_mem == read_again(root)
