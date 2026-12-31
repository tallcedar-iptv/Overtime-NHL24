"""The Suite tab: textures, scorebug, roster databases, mod list, package builder and US 1.60 update helper.

`SuiteCtl(Part)` is the page's Python side. Everything that touches the game tree happens in jobs through the
headless Suite engines (`suite_engine`, `suite_gen4b`, `suite_texture`, `suite_scorebug`, `suite_t3db`,
`suite_modlib`, `suite_pkg`, `suite_update`); the slices are quick snapshots of cached state (no hashing,
scanning, big reads, folder creation or network). Local files only; docs/CONTRACT.md "Suite".
"""
import atexit
import copy
import functools
import os
import re
import threading
import time
import weakref

from nhl24_core import codec

from . import (builds as builds_mod, paths, suite_centerice, suite_engine, suite_gen4b, suite_image, suite_jerseys, suite_keep,
               suite_modlib, suite_oodle, suite_pkg, suite_scorebug, suite_t3db, suite_texcat,
               suite_texthumb, suite_texture, suite_update)
from .controller import Busy
from .registry import Part
from .suite_common import (Cancelled, MSG_S_DRIVE, OODLE_NOT_FOUND_MESSAGE, RestoreConflict, SuiteError,
                            is_s_path)

PAGES = (
    {'id': 'game', 'label': 'Game', 'slice': 'suite'},
    {'id': 'settings', 'label': 'Settings', 'slice': 'suite'},
    {'id': 'textures', 'label': 'Textures', 'slice': 'suite_textures'},
    {'id': 'jerseys', 'label': 'Jerseys', 'slice': 'suite_jerseys'},
    {'id': 'centerice', 'label': 'Center Ice', 'slice': 'suite_centerice'},
    {'id': 'scorebug', 'label': 'Scorebug', 'slice': 'suite_scorebug'},
    {'id': 'teams', 'label': 'Teams & DB', 'slice': 'suite_teams'},
    {'id': 'tuner', 'label': 'Tuner', 'slice': 'suite_tuner'},      # tuner_ctl.py's
    {'id': 'mods', 'label': 'Mods & restore', 'slice': 'suite_mods'},
    {'id': 'package', 'label': 'Package', 'slice': 'suite_package'},
)
PAGE_SLICE = {p['id']: p['slice'] for p in PAGES}
PAGE_LABEL = {p['id']: p['label'] for p in PAGES}

MSG_BUSY = 'Another step is still running. Wait for it to finish, then try again.'
MSG_BAD_PAGE = 'That page is not in this version of the Suite.'
MSG_BAD_SETTING = 'That setting does not exist.'
MSG_BAD_DB_NAME = suite_t3db.MSG_DB_NAME
MSG_FOLDER_MISSING = 'That folder is not there.'
MSG_PACK_READ = 'That scorebug pack could not be read. Choose a .nhl24bug pack or export one first.'
MSG_NO_UNDO = 'There is nothing to undo for this game folder.'

SETTING_KEYS = ('tex_mod', 'scorebug_style', 'scorebug_away', 'scorebug_home', 'oodle', 'style_dir',
                'pkg_modded', 'pkg_stock', 'pkg_output', 'pkg_name', 'pkg_version', 'pkg_notes')
PREF_KEYS = ('page', 'tex_mod', 'scorebug_style', 'scorebug_away', 'scorebug_home', 'scorebug_preview',
             'oodle', 'style_dir', 'pkg_modded', 'pkg_stock', 'pkg_output', 'pkg_name', 'pkg_version',
             'pkg_notes', 'update_source', 'update_kind', 'update_backup', 'update_installed')
PATH_KEYS = ('oodle', 'style_dir', 'pkg_modded', 'pkg_stock', 'pkg_output', 'update_source')

CREDIT = ('Centre Ice Mods: the Suite formats Overtime reimplements come from the Centre Ice Modding Suite '
          '(textures, scorebugs, roster databases and mod packaging). Independent reimplementation; no Centre '
          'Ice binaries, game files or mod payloads are included.')

NOTES = (
    'Convert 27 uniforms, ice hotspots, sounds, UI scripts.',
)

_ABBR_RE = re.compile(r'^[A-Z0-9]{2,4}$')
def _serial(fn):
    """Run a scorebug mutator one at a time (lock order: _scorebug_serial, then ctl.lock; never the reverse)."""
    @functools.wraps(fn)
    def run(self, *args, **kwargs):
        with self._scorebug_serial:
            return fn(self, *args, **kwargs)
    return run


PREF_SAVE_DELAY = 0.6   # seconds: preview/team/style prefs reach settings.json at most this often

_EMPTY_PREVIEW = {'url': '', 'w': 0, 'h': 0, 'note': ''}
_EMPTY_PREVIEWER = {'available': False, 'style': '', 'movie': '', 'view': 'band', 'query': '', 'path': '',
                    'note': '', 'template': {'movie': '', 'available': False, 'ok': False, 'exists': False,
                                             'source': ''}}
_EMPTY_TEMPLATE = {'path': '', 'exists': False, 'ok': False, 'problem': '', 'note': '', 'source': ''}
_EMPTY_IN_GAME = {'state': 'unknown', 'style': '', 'changed': 0, 'settings': '', 'text': '',
                  'problem': '', 'checked': 0.0}
_EMPTY_INSPECT = {'path': '', 'name': '', 'version': '', 'created': '', 'notes': '', 'requires': '',
                  'files': 0, 'patch': 0, 'add': 0, 'put': 0, 'delete': 0, 'size': 0, 'problem': ''}
_EMPTY_BUILD = {'state': 'idle', 'message': '', 'files': 0, 'bytes': 0, 'package_path': '', 'log': []}
MSG_PAINTED = ('This file is one plain colour. The game paints it with its own colours, using the files beside it whose '
               'names end in recolor (Show technical maps lists them).')
TEX_PAGE, TEX_PAGE_MAX = 60, 200         # pictures per answer on the Textures page
TEX_ROW_FIELDS = ('slot', 'key', 'label', 'cat', 'group', 'team', 'w', 'h', 'mips', 'slices', 'fmt', 'bytes')
_EMPTY_SCAN = {'state': 'idle', 'done': 0, 'total': 0, 'error': '', 'key': '',
               'skipped': {'not_texture': 0, 'damaged': 0, 'oodle': 0}, 'note': ''}


def _join_and(names):
    names = list(names)
    if len(names) <= 1:
        return ''.join(names)
    if len(names) == 2:
        return f'{names[0]} and {names[1]}'
    return ', '.join(names[:-1]) + f' and {names[-1]}'


def _fmt_bytes(n):
    try:
        n = int(n)
    except (TypeError, ValueError):
        return '0 bytes'
    if n >= 1024 ** 3:
        return f'{n / (1024 ** 3):.1f} GB'
    if n >= 1024 ** 2:
        return f'{n / (1024 ** 2):.1f} MB'
    if n >= 1024:
        return f'{n / 1024:.1f} kB'
    return f'{n} bytes'


def _clean_text(value, limit=1024):
    if not isinstance(value, str):
        return ''
    return value.replace('\x00', '')[:limit]


def _strip_path(value):
    return _clean_text(value).strip().strip('"').strip()


_QUOTED_DRIVE_RE = re.compile(r"""(['"])([A-Za-z]:[\\/][^'"]*)\1""")
_BARE_DRIVE_RE = re.compile(r"""(?<![A-Za-z0-9])[A-Za-z]:[\\/][^\s'"<>|,;()\[\]]*""")


def _path_name(value):
    """Just the file or folder name (m12 message/log path policy)."""
    text = str(value or '').strip()
    if not text:
        return ''
    name = os.path.basename(text.rstrip('\\/'))
    return name or text


def _app_rel(value):
    """App-relative path when inside the app folder, else the file/folder name (m12)."""
    text = str(value or '').strip()
    if not text:
        return ''
    try:
        home = os.path.abspath(paths.home_path())
        full = os.path.abspath(text)
        rel = os.path.relpath(full, home)
    except (OSError, TypeError, ValueError):
        return _path_name(text)
    if rel and rel != os.curdir and not rel.startswith('..') and not os.path.isabs(rel):
        return rel.replace('/', '\\')
    return _path_name(text)


def _sanitize_log_text(value):
    """Keep drive-absolute paths out of host.log lines (app-relative or file/folder names, m12)."""
    text = str(value)

    def quoted(match):
        return match.group(1) + _app_rel(match.group(2)) + match.group(1)

    text = _QUOTED_DRIVE_RE.sub(quoted, text)

    def bare(match):
        raw = match.group(0)
        tail = ''
        while raw and raw[-1] in '.:':
            tail = raw[-1] + tail
            raw = raw[:-1]
        return _app_rel(raw) + tail

    return _BARE_DRIVE_RE.sub(bare, text)


def _sanitize_prefs(raw):
    out = {}
    if not isinstance(raw, dict):
        return out
    for key in PREF_KEYS:
        value = raw.get(key)
        if isinstance(value, str):
            value = _clean_text(value)
            if key in PATH_KEYS or key in ('update_backup', 'update_installed'):
                if is_s_path(value):
                    continue
            if key in ('update_kind',):
                value = value if value in ('pkg', 'folder') else ''
            if value:
                out[key] = value
            elif key == 'page':
                pass
    return out


def _clone_settings(settings):
    new = suite_scorebug.Settings(settings.style)
    new.values = dict(settings.values)
    new.team_colours = [list(c) for c in settings.team_colours]
    return new


def _skipped_zero():
    return {'not_texture': 0, 'damaged': 0, 'oodle': 0}


class SuiteCtl(suite_jerseys.JerseysPage, Part):
    SLICES = {'suite': 'view', 'suite_textures': 'textures_view', 'suite_centerice': 'centerice_view',
              'suite_scorebug': 'scorebug_view', 'suite_teams': 'teams_view', 'suite_mods': 'mods_view',
              'suite_package': 'package_view', 'suite_jerseys': 'jerseys_view'}
    CALLS = {
        'suite_page': 'page', 'suite_refresh': 'refresh', 'suite_cancel': 'cancel',
        'suite_open_folder': 'open_folder', 'suite_setting': 'setting', 'suite_pick_setting': 'pick_setting',
        'suite_tex_list': 'tex_list', 'suite_tex_browse': 'tex_browse', 'suite_tex_pick': 'tex_pick',
        'suite_tex_layer': 'tex_layer', 'suite_tex_export': 'tex_export', 'suite_tex_design': 'tex_design',
        'suite_tex_replace_pick': 'tex_replace_pick', 'suite_tex_replace_path': 'tex_replace_path',
        'suite_tex_clear': 'tex_clear', 'suite_tex_add_mod': 'tex_add_mod',
        'suite_jerseys_read': 'jerseys_read', 'suite_jerseys_team': 'jerseys_team',
        'suite_jerseys_tick': 'jerseys_tick', 'suite_jerseys_add': 'jerseys_add',
        'suite_jerseys_pick': 'jerseys_pick', 'suite_jerseys_give': 'jerseys_give',
        'suite_jerseys_remove': 'jerseys_remove', 'suite_jerseys_export': 'jerseys_export',
        'suite_jerseys_replace': 'jerseys_replace', 'suite_jerseys_restore': 'jerseys_restore',
        'suite_centerice_slot': 'centerice_slot', 'suite_centerice_link': 'centerice_link',
        'suite_centerice_fetch': 'centerice_fetch', 'suite_centerice_pick': 'centerice_pick',
        'suite_centerice_path': 'centerice_path', 'suite_centerice_build': 'centerice_build',
        'suite_centerice_export': 'centerice_export', 'suite_centerice_apply': 'centerice_apply',
        'suite_centerice_verify': 'centerice_verify', 'suite_centerice_undo': 'centerice_undo',
        'suite_scorebug_style': 'scorebug_style', 'suite_scorebug_set': 'scorebug_set',
        'suite_scorebug_reset': 'scorebug_reset', 'suite_scorebug_teams': 'scorebug_teams',
        'suite_scorebug_colour': 'scorebug_colour', 'suite_scorebug_pack_pick': 'scorebug_pack_pick',
        'suite_scorebug_pack_import': 'scorebug_pack_import',
        'suite_scorebug_pack_export': 'scorebug_pack_export', 'suite_scorebug_apply': 'scorebug_apply',
        'suite_scorebug_read': 'scorebug_read', 'suite_scorebug_preview': 'scorebug_preview_set',
        'suite_db_pick': 'db_pick', 'suite_db_open': 'db_open', 'suite_db_close': 'db_close',
        'suite_db_pick_meta': 'db_pick_meta', 'suite_db_table': 'db_table',
        'suite_db_filter': 'db_filter', 'suite_db_set': 'db_set', 'suite_db_revert': 'db_revert',
        'suite_db_save': 'db_save', 'suite_db_export_csv': 'db_export_csv',
        'suite_db_import_csv': 'db_import_csv', 'suite_db_copy_five': 'db_copy_five',
        'suite_mods_apply': 'mods_apply', 'suite_mods_undo': 'mods_undo',
        'suite_mods_restore_stock': 'mods_restore_stock', 'suite_mods_delete': 'mods_delete',
        'suite_mods_open_backup': 'mods_open_backup',
        'suite_pkg_pick': 'pkg_pick', 'suite_pkg_build': 'pkg_build', 'suite_pkg_inspect': 'pkg_inspect',
        'suite_pkg_open': 'pkg_open',
        'suite_update_pick': 'update_pick', 'suite_update_check': 'update_check',
        'suite_update_apply': 'update_apply', 'suite_update_rollback': 'update_rollback',
    }
    TAB = 'suite'

    def __init__(self, ctl):
        super().__init__(ctl)
        self.prefs = {}
        self.current_page = 'game'
        self.message = ''
        self.run = ''
        self._run_token = None
        self._stop = threading.Event()
        self._logged_oodle = ''
        # game facts cache
        self.facts = {}
        self.write_problem = ''
        self.shared_with = []
        self.warnings = []
        self.backups_dir = paths.app_path(paths.BACKUPS, 'suite')
        self.backups_cache = {'entries': [], 'problem': ''}
        self.undo_info = {'entries': [], 'problem': ''}
        self.root_identity = ''
        self.slots_identity = ''
        self.checked_identity = ''
        self.checked_root = ''
        # textures
        self.slots = []
        self.slots_key = ''
        self.index_cache = None
        self._index_mem = None
        self._index_mem_key = ''
        self.catalog = None             # suite_texcat.Catalog over self.slots, built by the scan
        self.texture_gen = 0            # changes with every finished scan: the page asks for its pictures again
        self.texture_scan = dict(_EMPTY_SCAN, skipped=_skipped_zero())
        self.picked = None
        self._pick_waits = False        # picked while the last preview is still being made: shown next
        self.replacement = {'path': '', 'name': '', 'exists': False, 'problem': '', 'warning': '', 'w': 0, 'h': 0}
        self.layer = None
        self.exported = ''
        self._init_jerseys()
        # center ice
        self.centerice_slot_id = suite_centerice.DEFAULT_SLOT
        self.centerice_link_text = ''
        self.centerice_stock = None
        self.centerice_result = None
        self.centerice_source = None
        self.centerice_status = ''
        self.centerice_problem = ''
        self.centerice_verify_state = {'state': 'idle', 'message': '', 'lines': []}
        self.centerice_exported = ''
        # scorebug
        self.scorebug_style_id = suite_scorebug.DEFAULT_STYLE_ID
        self.scorebug_away = ''
        self.scorebug_home = ''
        self.scorebug = suite_scorebug.Settings('espn')
        self._scorebug_serial = threading.RLock()
        self._pref_timer = None
        ref = weakref.WeakMethod(self.shutdown)      # a backstop only: the app calls ctl.shutdown() itself
        atexit.register(lambda: ref() and ref()())
        self.scorebug_pack_mods = []
        self.scorebug_pack_name = ''
        self.scorebug_pack_author = ''
        self.scorebug_pack_problem = ''
        self.scorebug_pack_note = ''
        self.template_cache = dict(_EMPTY_TEMPLATE)
        self.scorebug_preview = dict(_EMPTY_PREVIEW)
        self.scorebug_preview_options = suite_scorebug.default_preview_options()
        self.scorebug_previewer = dict(_EMPTY_PREVIEWER)
        self.in_game = dict(_EMPTY_IN_GAME)
        self.teams_cache = suite_scorebug.fallback_teams()
        # databases
        self.db = None
        self.db_meta = {'path': '', 'loaded': False, 'problem': '', 'meta': {}, 'picked_path': ''}
        self.db_source_problem = ''
        # mods
        self.mods_cache = []
        self.mods_problem = ''
        # package
        self.pkg_inspect_result = dict(_EMPTY_INSPECT)
        self.pkg_build_state = dict(_EMPTY_BUILD, log=[])
        # update helper
        self.update_source = {'path': '', 'kind': '', 'name': '', 'exists': False}
        self.update_sources = []
        self.update_state = 'idle'
        self.update_info = {}
        self.update_verify = {}
        self.update_message = ''
        self.update_problem = ''
        self.update_backup = ''
        self.update_installed = False
        # oodle status cache
        self.oodle_status = suite_oodle.status()
        self.oodle_problem = ''

    # ------------------------------------------------------------------------------------------------------------------
    # lifecycle
    # ------------------------------------------------------------------------------------------------------------------
    def started(self):
        c = self.ctl
        raw = c.prefs.get('suite') if isinstance(c.prefs.get('suite'), dict) else {}
        prefs = _sanitize_prefs(raw)
        if any(isinstance(raw.get(k), str) and is_s_path(raw.get(k))
               for k in PATH_KEYS + ('update_backup', 'update_installed')):
            c.remember(suite=prefs)
        page = prefs.get('page') if prefs.get('page') in PAGE_SLICE else 'game'
        pref_style = prefs.get('scorebug_style')
        style = pref_style if pref_style in suite_scorebug.ALL_STYLE_IDS else suite_scorebug.DEFAULT_STYLE_ID
        edit_style = style if style in suite_scorebug.STYLE_IDS else 'espn'
        try:
            settings = suite_scorebug.load_settings(edit_style)
        except SuiteError:
            settings = suite_scorebug.Settings(edit_style)
        away = prefs.get('scorebug_away', '')
        home = prefs.get('scorebug_home', '')
        style_dir = prefs.get('style_dir', '')
        template = self._template_for(style, style_dir)
        preview_options = suite_scorebug.parse_preview_options(prefs.get('scorebug_preview', ''))
        teams = self._teams_from_roster()
        away_r, home_r = self._resolved_teams(teams, away, home)
        preview = self._preview_for(style, settings, teams, away_r, home_r)
        previewer = self._previewer_for(style, settings, teams, away_r, home_r, preview_options, template)
        oodle_status = suite_oodle.status()
        oodle_problem = ''
        oodle_pref = prefs.get('oodle', '')
        if oodle_pref and is_s_path(oodle_pref):
            oodle_problem = MSG_S_DRIVE
        elif oodle_pref:
            probe = oodle_pref
            if os.path.isdir(probe):
                probe = os.path.join(probe, suite_oodle.DLL_NAME)
            if not os.path.isfile(probe):
                oodle_problem = f'The Oodle library was not found: {oodle_pref}.'
        elif not oodle_status.get('ok'):
            try:
                discovered = suite_oodle.discover()
            except Exception:  # noqa: BLE001
                discovered = oodle_status
            oodle_status = discovered
            if not discovered.get('ok'):
                oodle_problem = discovered.get('problem') or OODLE_NOT_FOUND_MESSAGE
        data = self._compute_fast()
        undo, scan, backups_dir = self._scan_backups(data['facts'].get('root', ''))
        root_id = self._root_identity(data['facts'].get('root', ''))
        mods, mods_problem, _names = self._load_mods()
        source = self._stat_update_source(prefs.get('update_source', ''), prefs.get('update_kind', ''))
        sources = []
        try:
            found_sources = suite_update.find_update_sources()
        except Exception:  # noqa: BLE001
            found_sources = []
        for found in found_sources:
            entry = self._stat_update_source(found)
            if entry.get('path') and entry.get('exists'):
                sources.append(entry)
        if not source.get('path') and sources:
            source = dict(sources[0])
        root_now = data['facts'].get('root', '')
        backup_restore = ''
        persisted_backup = prefs.get('update_backup', '')
        if suite_update.is_update_backup(persisted_backup, root_now):
            backup_restore = os.path.abspath(persisted_backup)
        if not backup_restore and root_now:
            found_backups = suite_update.find_update_backups(root_now)
            if found_backups:
                backup_restore = found_backups[0]
        installed_restore = bool(
            root_now and prefs.get('update_installed')
            and os.path.normcase(os.path.abspath(prefs.get('update_installed', '')))
            == os.path.normcase(os.path.abspath(root_now)))
        with c.lock:
            self.prefs = prefs
            self.current_page = page
            self.scorebug_style_id = style
            self.scorebug_away = away
            self.scorebug_home = home
            self.scorebug = settings
            self.template_cache = template
            self.scorebug_preview = preview
            self.scorebug_preview_options = preview_options
            self.scorebug_previewer = previewer
            self.teams_cache = teams
            self.oodle_status = oodle_status
            self.oodle_problem = oodle_problem
            self._commit_fast_locked(data, undo, scan, backups_dir, root_id, allow_drop=True)
            self.checked_identity = root_id
            self.checked_root = os.path.normcase(os.path.abspath(root_now)) if root_now else ''
            self.mods_cache = mods
            self.mods_problem = mods_problem
            self.update_source = source
            self.update_sources = [dict(item) for item in sources]
            if source.get('path') and source.get('exists') and not any(
                    item.get('path') == source.get('path') for item in self.update_sources):
                self.update_sources.insert(0, dict(source))
            self.update_backup = backup_restore
            self.update_installed = installed_restore
            self._apply_prefs_to_state_locked(prefs)
            self.message = ''

    def _apply_prefs_to_state_locked(self, prefs):
        self.exported = ''

    def shown(self):
        c = self.ctl
        try:
            data = self._compute_fast()
            root = data['facts'].get('root', '')
            undo, scan, backups_dir = self._scan_backups(root)
            root_id = self._root_identity(root)
            with c.lock:
                old_checked = self.checked_identity
                old_checked_root = self.checked_root
            changed = self._commit_fast_locked(data, undo, scan, backups_dir, root_id, allow_drop=True)
            root_norm = os.path.normcase(os.path.abspath(root)) if root else ''
            if root_id != old_checked or root_norm != old_checked_root:
                with c.lock:
                    self.checked_identity = ''
                    self.checked_root = ''
                    changed = True
            self._reconcile_update_state(root)
            with c.lock:
                source_pref = self.prefs.get('update_source', '')
                source_kind = self.prefs.get('update_kind', '')
            new_source = None
            if source_pref:
                new_source = self._stat_update_source(source_pref, source_kind)
            if new_source is not None:
                with c.lock:
                    self.update_source = new_source
            page_slice = PAGE_SLICE.get(self.current_page, 'suite')
            if changed:
                c.changed('suite')
            c.changed(page_slice)
        except Exception as err:  # noqa: BLE001 (a show never takes the tab down)
            c.host.log(_sanitize_log_text(f'Suite: showing the page failed: {err}'))
            c.changed('suite')

    def build_changed(self):
        c = self.ctl
        try:
            data = self._compute_fast()
            root = data['facts'].get('root', '')
            undo, scan, backups_dir = self._scan_backups(root)
            root_id = self._root_identity(root)
            with c.lock:
                self._clear_texture_caches_locked()
                self.checked_identity = ''
                self.checked_root = ''
                self.slots_identity = root_id
                self._commit_fast_locked(data, undo, scan, backups_dir, root_id, allow_drop=False)
            self._reconcile_update_state(root)
        except Exception as err:  # noqa: BLE001
            c.host.log(_sanitize_log_text(f'Suite: build change failed: {err}'))
        c.changed('suite', 'suite_textures')

    def roster_changed(self):
        c = self.ctl
        teams = self._teams_from_roster()
        with c.lock:
            self.jersey_off = set()
            style = self.scorebug_style_id
            settings = self.scorebug
            away = self.scorebug_away
            home = self.scorebug_home
            options = self.scorebug_preview_options
            template = self.template_cache
        away_r, home_r = self._resolved_teams(teams, away, home)
        preview = self._preview_for(style, settings, teams, away_r, home_r)
        previewer = self._previewer_for(style, settings, teams, away_r, home_r, options, template)
        with c.lock:
            self.teams_cache = teams
            self.scorebug_preview = preview
            self.scorebug_previewer = previewer
        c.changed('suite_scorebug', 'suite_jerseys')

    def hide(self):
        return None

    def drafts(self):
        return ''

    # ------------------------------------------------------------------------------------------------------------------
    # facts and backups (read-only; no hashing / TOC content reads)
    # ------------------------------------------------------------------------------------------------------------------
    @staticmethod
    def _root_identity(root):
        if not root:
            return ''
        try:
            return suite_gen4b.state_identity(root)
        except Exception:  # noqa: BLE001
            try:
                return os.path.normcase(os.path.abspath(root))
            except Exception:  # noqa: BLE001
                return ''

    def _clear_texture_caches_locked(self):
        self.slots = []
        self.catalog = None
        self.slots_key = ''
        self.index_cache = None
        self._index_mem = None
        self._index_mem_key = ''
        self.picked = None
        self.layer = None
        self.exported = ''
        self.texture_scan = dict(_EMPTY_SCAN, skipped=_skipped_zero())
        self.slots_identity = ''
        self._clear_centerice_caches_locked()
        self._clear_jerseys_locked()

    def _clear_centerice_caches_locked(self):
        self.centerice_stock = None
        self.centerice_result = None
        self.centerice_source = None
        self.centerice_status = ''
        self.centerice_problem = ''
        self.centerice_verify_state = {'state': 'idle', 'message': '', 'lines': []}
        self.centerice_exported = ''

    def _sync_if_game_changed(self):
        """Stat-only drift check for fast slices: when TOC/CAS/root state changed, drop stale caches and resync."""
        c = self.ctl
        with c.lock:
            root = (self.facts or {}).get('root', '')
            known = self.root_identity
        if not root:
            return False
        try:
            now = self._root_identity(root)
        except Exception:  # noqa: BLE001
            return False
        if now == known:
            return False
        try:
            data = self._compute_fast()
            new_root = data['facts'].get('root', '')
            undo, scan, backups_dir = self._scan_backups(new_root)
            root_id = self._root_identity(new_root)
            with c.lock:
                self._clear_texture_caches_locked()
                self._commit_fast_locked(data, undo, scan, backups_dir, root_id, allow_drop=True)
                self.checked_identity = ''
                self.checked_root = ''
            return True
        except Exception:  # noqa: BLE001
            return False

    def on_mods_changed(self, action='changed'):
        """ModsCtl hook: clear stale Suite caches, resync facts/backups and note the layering."""
        c = self.ctl
        if action == 'installed':
            note = 'Mod package installed; Suite synced to current game files.'
        elif action == 'reverted':
            note = 'Mod package reverted; Suite synced to current game files.'
        else:
            note = 'Mod package changed; Suite synced to current game files.'
        try:
            data = self._compute_fast()
            root = data['facts'].get('root', '')
            undo, scan, backups_dir = self._scan_backups(root)
            root_id = self._root_identity(root)
            with c.lock:
                self._clear_texture_caches_locked()
                self._commit_fast_locked(data, undo, scan, backups_dir, root_id, allow_drop=True)
                self.in_game = dict(_EMPTY_IN_GAME)
                self.checked_identity = ''
                self.checked_root = ''
                self.message = note
            c.host.log('Suite synced to the game files after the Mods tab changed them.')
        except Exception as err:  # noqa: BLE001 (sync must never break Mods)
            try:
                c.host.log(_sanitize_log_text(f'Suite sync after mods failed: {err}'))
            except Exception:  # noqa: BLE001
                pass
        c.changed('suite', 'suite_textures', 'suite_mods', 'suite_scorebug')

    def _compute_fast(self, full=False):
        c = self.ctl
        raw_builds = list(c.builds.all())
        current = c.builds.current
        ordered = ([b for b in raw_builds if current and b.id == current.id]
                   + [b for b in raw_builds if not current or b.id != current.id])
        plain = [{'name': b.name, 'label': b.label, 'id': b.id, 'root': b.root, 'eboot': b.eboot,
                  'user_dir': b.user_dir} for b in ordered]
        setup_root = ''
        try:
            setup = c.parts.get('setup')
            setup_root = setup.shared_game() if setup else ''
        except Exception:  # noqa: BLE001
            setup_root = ''
        root_info = suite_engine.find_game_root(plain, setup_root)
        root = root_info['root']
        try:
            facts = suite_engine.game_facts(root)
        except Exception as err:  # noqa: BLE001
            facts = {'root': root or '', 'game_dir': os.path.join(root, 'game') if root else '',
                     'title': '', 'region': '', 'version': '', 'update': '', 'product_code': '',
                     'game_region': '', 'has_update': False, 'patch_layer': False,
                     'update_present': False, 'shape_ok': False,
                     'mods_installed': False, 'mods_state': '', 'mods_note': '',
                     'read_only_reason': str(err), 'writable': False, 'write_problem': str(err)}
        try:
            fast = suite_engine.write_gate_fast(root, facts)
        except Exception as err:  # noqa: BLE001
            fast = {'ok': False, 'code': 'gate', 'message': str(err)}
        if full:
            try:
                gate = suite_engine.write_gate(root, facts)
            except Exception as err:  # noqa: BLE001
                gate = {'ok': False, 'code': 'gate', 'message': str(err)}
        else:
            gate = fast
        build_roots = [p['root'] for p in plain if p.get('root')]
        try:
            proc = suite_engine.game_problem(root, build_roots=build_roots) if root else ''
        except OSError:
            proc = suite_engine.MSG_PROCESSES
        except Exception:  # noqa: BLE001
            proc = suite_engine.MSG_PROCESSES
        if not root:
            write_problem = gate['message'] or proc or suite_engine.MSG_NO_GAME
        else:
            write_problem = gate['message'] or proc
        facts = dict(facts)
        facts['write_problem'] = write_problem
        facts['writable'] = write_problem == ''
        facts['read_only_reason'] = gate['message'] if not gate.get('ok') else ''
        shared_with = []
        warnings = list(root_info.get('warnings') or [])
        if root:
            try:
                game_dir = os.path.normcase(os.path.abspath(os.path.join(root, 'game')))
            except Exception:  # noqa: BLE001
                game_dir = ''
            named_point = False
            for b in raw_builds:
                match = False
                if b.eboot:
                    try:
                        match = os.path.normcase(os.path.abspath(os.path.dirname(b.eboot))) == game_dir
                    except Exception:  # noqa: BLE001
                        match = False
                try:
                    ng = builds_mod.named_game(b.user_dir)
                except Exception:  # noqa: BLE001
                    ng = ''
                ng_match = False
                if ng:
                    try:
                        ng_match = os.path.normcase(os.path.abspath(os.path.dirname(ng))) == game_dir
                    except Exception:  # noqa: BLE001
                        ng_match = False
                if ng_match:
                    named_point = True
                if (match or ng_match) and b.name not in shared_with:
                    shared_with.append(b.name)
            shared_with = ([n for n in shared_with if n == 'Tallcedar-native']
                           + [n for n in shared_with if n != 'Tallcedar-native'])
            if len(shared_with) >= 2:
                warnings.append(f'This changes the game files used by {_join_and(shared_with)}.')
            elif len(shared_with) == 1 and named_point:
                warnings.append(f'This changes the game files used by {shared_with[0]}.')
        return {'facts': facts, 'write_problem': write_problem, 'shared_with': shared_with,
                'warnings': warnings, 'root_info': root_info, 'build_roots': build_roots}

    def _scan_backups(self, root):
        backups_dir = paths.app_path(paths.BACKUPS, 'suite')
        if not root:
            return {'entries': [], 'problem': ''}, {'entries': [], 'problem': ''}, backups_dir
        try:
            undo = suite_engine.read_undo(root, backups_dir)
        except Exception as err:  # noqa: BLE001
            undo = {'entries': [], 'problem': str(err) or 'the undo list could not be read'}
        try:
            scan = suite_engine.find_backups(root, backups_dir)
        except Exception as err:  # noqa: BLE001
            scan = {'entries': [], 'problem': str(err) or 'the backup list could not be read'}
        return undo, scan, backups_dir

    def _commit_fast_locked(self, data, undo, scan, backups_dir, root_id, allow_drop=True):
        old = self.facts or {}
        old_state = (old.get('root', ''), old.get('write_problem', ''), old.get('title', ''),
                     old.get('version', ''), old.get('update', ''), bool(old.get('has_update')),
                     bool(old.get('patch_layer')), bool(old.get('update_present')),
                     bool(old.get('mods_installed')), old.get('mods_state', ''), bool(old.get('writable')),
                     tuple(self.shared_with or []), tuple(self.warnings or []),
                     len((self.undo_info or {}).get('entries') or []))
        facts = dict(data['facts'])
        new_state = (facts.get('root', ''), data['write_problem'], facts.get('title', ''),
                     facts.get('version', ''), facts.get('update', ''), bool(facts.get('has_update')),
                     bool(facts.get('patch_layer')), bool(facts.get('update_present')),
                     bool(facts.get('mods_installed')), facts.get('mods_state', ''),
                     bool(data['write_problem'] == ''),
                     tuple(data.get('shared_with') or []), tuple(data.get('warnings') or []),
                     len((undo or {}).get('entries') or []))
        self.facts = facts
        self.write_problem = data['write_problem']
        self.shared_with = list(data.get('shared_with') or [])
        self.warnings = list(data.get('warnings') or [])
        self.undo_info = {'entries': list((undo or {}).get('entries') or []),
                          'problem': str((undo or {}).get('problem') or '')}
        self.backups_cache = {'entries': list((scan or {}).get('entries') or []),
                              'problem': str((scan or {}).get('problem') or '')}
        self.backups_dir = backups_dir
        self.root_identity = root_id
        if allow_drop and root_id != self.slots_identity:
            self._clear_texture_caches_locked()
            self.slots_identity = root_id
        return old_state != new_state

    def _refresh_after_write(self, full=False):
        data = self._compute_fast(full=full)
        root = data['facts'].get('root', '')
        undo, scan, backups_dir = self._scan_backups(root)
        root_id = self._root_identity(root)
        mods, mods_problem, _names = self._load_mods()
        with self.ctl.lock:
            changed = self._commit_fast_locked(data, undo, scan, backups_dir, root_id, allow_drop=True)
            self.mods_cache = mods
            self.mods_problem = mods_problem
        self.ctl.changed('suite_jerseys', 'suite_team')     # what they say is replaced comes from the undo list
        return changed

    def _keep_followed(self, result):
        """After _refresh_after_write: a write that said what it moved leaves the index up to date, so the next job does
        not read the whole game again. Whoever uses it compares its key with the files first."""
        if result.get('index') is not None:
            with self.ctl.lock:
                self._index_mem, self._index_mem_key = result['index'], result['index_key']

    def _refresh_backups(self):
        with self.ctl.lock:
            root = (self.facts or {}).get('root', '')
        undo, scan, backups_dir = self._scan_backups(root)
        with self.ctl.lock:
            self.undo_info = {'entries': list(undo.get('entries') or []),
                              'problem': str(undo.get('problem') or '')}
            self.backups_cache = {'entries': list(scan.get('entries') or []),
                                  'problem': str(scan.get('problem') or '')}
            self.backups_dir = backups_dir

    def _load_mods(self):
        try:
            mods = suite_modlib.list_mods()
            problem = ''
        except Exception as err:  # noqa: BLE001
            return [], str(err) or 'The mod list could not be read.', []
        names = [str(m.get('name', '')) for m in mods]
        return mods, problem, names

    def _teams_from_roster(self):
        c = self.ctl
        raw = []
        try:
            with c.lock:
                sess = c.session
                if sess is not None and getattr(sess, 'roster', None) is not None:
                    raw = sess.roster.teams('nhl')
        except Exception:  # noqa: BLE001
            raw = []
        out = []
        for team in raw or ():
            if not isinstance(team, dict):
                continue
            abbr = str(team.get('code') or team.get('short') or '').strip().upper()
            abbr = ''.join(ch for ch in abbr if ch.isascii() and ch.isalnum())[:4]
            if not abbr:
                continue
            full = str(team.get('full_name') or team.get('short') or abbr)
            cols = team.get('colours') or []
            primary = secondary = None
            if isinstance(cols, (list, tuple)):
                if len(cols) > 0 and cols[0]:
                    primary = suite_scorebug.normalise_colour(str(cols[0]))
                if len(cols) > 1 and cols[1]:
                    secondary = suite_scorebug.normalise_colour(str(cols[1]))
            out.append({'abbr': abbr, 'name': full, 'primary': primary or '333333',
                        'secondary': secondary or '111111'})
        if not out:
            out = suite_scorebug.fallback_teams()
        return out

    @staticmethod
    def _resolved_teams(teams, away, home):
        abbrs = [t['abbr'] for t in (teams or []) if isinstance(t, dict) and t.get('abbr')]
        if not abbrs:
            fallback = suite_scorebug.fallback_teams()
            abbrs = [t['abbr'] for t in fallback]
            teams = fallback
        a = str(away or '').strip().upper()
        h = str(home or '').strip().upper()
        if a not in abbrs:
            a = abbrs[0]
        if h not in abbrs or h == a:
            h = next((x for x in abbrs if x != a), abbrs[0])
        return a, h

    def _teams_with_overrides(self, teams, settings):
        out = []
        for team in teams or ():
            item = dict(team)
            over = settings.colour_for(item.get('abbr', '')) if settings is not None else None
            if over:
                item['primary'], item['secondary'] = over
            out.append(item)
        return out

    def _preview_for(self, style, settings, teams, away, home):
        if suite_scorebug.is_default_style(style):
            return {'url': '', 'w': 0, 'h': 0, 'note': suite_scorebug.PREVIEW_NOTE_DEFAULT}
        if suite_scorebug.preview_available(style):
            return dict(_EMPTY_PREVIEW)  # the Ruffle previewer shows it; no rough PNG needed
        try:
            teams_arg = {'away': away, 'home': home, 'list': teams}
            png = suite_scorebug.render_preview(style, settings, teams_arg)
            return {'url': suite_image.png_data_url(png), 'w': suite_scorebug.PREVIEW_W,
                    'h': suite_scorebug.PREVIEW_H, 'note': suite_scorebug.PREVIEW_NOTE}
        except Exception:  # noqa: BLE001
            return dict(_EMPTY_PREVIEW)

    def _previewer_for(self, style, settings, teams, away, home, options=None, template=None):
        try:
            return dict(suite_scorebug.preview_payload(style, settings, teams, away, home, options,
                                                       template))
        except Exception as err:  # noqa: BLE001
            out = dict(_EMPTY_PREVIEWER)
            out['note'] = str(err)
            return out

    @staticmethod
    def _template_for(style, style_dir):
        try:
            return dict(suite_scorebug.template(style, style_dir or None))
        except Exception as err:  # noqa: BLE001
            return {'path': '', 'exists': False, 'ok': False, 'problem': str(err), 'note': '',
                    'source': ''}

    def _stat_update_source(self, path, kind=''):
        path = _strip_path(path or '')
        if not path:
            return {'path': '', 'kind': '', 'name': '', 'exists': False}
        if is_s_path(path):
            return {'path': path, 'kind': kind if kind in ('pkg', 'folder') else '', 'name': '', 'exists': False}
        try:
            abs_path = os.path.abspath(path)
        except (OSError, ValueError, TypeError):
            abs_path = path
        exists = os.path.exists(abs_path)
        if exists:
            kind = 'folder' if os.path.isdir(abs_path) else 'pkg'
        elif kind not in ('pkg', 'folder'):
            kind = 'folder' if abs_path.lower().endswith('game-update') else 'pkg'
        return {'path': abs_path, 'kind': kind, 'name': os.path.basename(abs_path.rstrip('\\/')), 'exists': exists}

    def _reconcile_update_state(self, root):
        """Drop persisted update rollback state that does not belong to the current game root."""
        with self.ctl.lock:
            backup_now = self.update_backup or ''
            installed_now = bool(self.update_installed)
            prefs = dict(self.prefs or {})
        backup_new = backup_now if suite_update.is_update_backup(backup_now, root) else ''
        installed_pref = prefs.get('update_installed', '') or ''
        installed_new = bool(root and installed_now and installed_pref and not is_s_path(installed_pref)
                             and os.path.normcase(os.path.abspath(installed_pref))
                             == os.path.normcase(os.path.abspath(root)))
        if backup_now and not backup_new:
            self.ctl.host.log('Suite: dropped update rollback state that belongs to another game folder.')
        if backup_new != backup_now or installed_new != installed_now:
            with self.ctl.lock:
                self.update_backup = backup_new
                self.update_installed = installed_new
            self._remember_update_state(backup_new, root if installed_new else '')
            return True
        return False

    # ------------------------------------------------------------------------------------------------------------------
    # job wrapper
    # ------------------------------------------------------------------------------------------------------------------
    def _busy(self):
        c = self.ctl
        with c.lock:
            return bool(self.run or getattr(c, 'busy', None))

    def _page_slice(self):
        with self.ctl.lock:
            page = self.current_page
        return PAGE_SLICE.get(page, 'suite')

    def _push_job_slices(self):
        c = self.ctl
        c.changed('suite')
        slice_name = self._page_slice()
        if slice_name != 'suite':
            c.changed(slice_name)
        c.changed('suite_team')                 # a page of its own beside the ones _page_slice knows

    def _job(self, name, title, work, done=None, failed=None):
        c = self.ctl
        token = object()
        with c.lock:
            # The controller releases its busy flag just before it calls our done/failed wrapper, so
            # `self.run` can be briefly stale while ctl.busy is already free: only a real active job
            # (busy set) refuses another one. A token keeps an old wrapper from clearing a newer run.
            if self.run and getattr(c, 'busy', None):
                msg = MSG_BUSY
                busy = True
            else:
                busy = False
                self._stop.clear()
                self.run = name
                self._run_token = token
                self.message = ''
        if busy:
            c.say(msg, 'caution')
            return {'error': msg}
        self._push_job_slices()

        def progress(text, done_n, total):
            try:
                ratio = (float(done_n) / float(total)) if total else -1
            except (TypeError, ValueError, ZeroDivisionError):
                ratio = -1
            amount = f'{done_n} of {total}' if total else ''
            c.say(f'{text}...', 'info', ratio, amount)

        def end():
            with c.lock:
                if getattr(self, '_run_token', None) is token:
                    self.run = ''
                    self._run_token = None
            self._push_job_slices()

        def _done(result):
            try:
                if done:
                    done(result)
            finally:
                end()

        def _failed(message):
            try:
                if failed:
                    failed(message)
                else:
                    c.say(message, 'bad')
            finally:
                end()

        try:
            c.job(title, work, _done, _failed, expected=(SuiteError,))
        except BaseException as err:
            with c.lock:
                if getattr(self, '_run_token', None) is token:
                    self.run = ''
                    self._run_token = None
            self._push_job_slices()
            if isinstance(err, Busy):
                c.say(MSG_BUSY, 'caution')
                return {'error': MSG_BUSY}
            raise
        return None

    def _recheck_busy(self):
        c = self.ctl
        with c.lock:
            busy = bool(getattr(c, 'busy', None))
        if busy:
            c.say(MSG_BUSY, 'caution')
            return {'error': MSG_BUSY}
        return None

    def _refuse(self, msg, tone='caution'):
        self.ctl.say(msg, tone)
        return {'error': msg}

    def cancel(self):
        self._stop.set()
        return {'ok': True}

    # ------------------------------------------------------------------------------------------------------------------
    # shell calls and the suite slice
    # ------------------------------------------------------------------------------------------------------------------
    def page(self, page):
        c = self.ctl
        page = str(page or '')
        if page not in PAGE_SLICE:
            return self._refuse(MSG_BAD_PAGE)
        with c.lock:
            self.current_page = page
        self._set_pref('page', page)
        c.changed('suite')
        slice_name = PAGE_SLICE[page]
        if slice_name != 'suite':
            c.changed(slice_name)
        return None

    def _set_pref(self, key, value, soon=False):
        if key not in PREF_KEYS:
            return
        value = _clean_text(value) if isinstance(value, str) else ''
        if key in ('update_kind',) and value not in ('', 'pkg', 'folder'):
            value = ''
        c = self.ctl

        def merge(current):
            data = {}
            if isinstance(current, dict):
                for k in PREF_KEYS:
                    v = current.get(k)
                    if isinstance(v, str):
                        data[k] = v
            if value:
                data[key] = value
            else:
                data.pop(key, None)
            self.prefs = dict(data)      # under ctl.lock, with the change
            return data
        if soon:
            # in memory now; settings.json is written once per PREF_SAVE_DELAY (and at exit, or by ctl.flush_prefs)
            with c.lock:
                data = merge(c.prefs.get('suite'))
                c.prefs['suite'] = dict(data)
                c.touch_prefs()
                if self._pref_timer is None:
                    t = threading.Timer(PREF_SAVE_DELAY, self.flush_prefs)
                    t.daemon = True
                    self._pref_timer = t
                    t.start()
            return
        c.remember_update('suite', merge)   # merged under ctl.lock: no older copy can replace a newer change

    def flush_prefs(self):
        """Write the delayed preview/team/style prefs now (the timer, the exit, and tests that restart). The write is
        the controller's own: it takes the newest ctl.prefs, so a change made meanwhile is never lost."""
        c = self.ctl
        with c.lock:
            t, self._pref_timer = self._pref_timer, None
        if t is not None and t is not threading.current_thread():
            t.cancel()                 # a pending timer would only write the same prefs again
        c.flush_prefs()

    def shutdown(self):
        self.flush_prefs()

    def _pref(self, key, default=''):
        with self.ctl.lock:
            value = (self.prefs or {}).get(key, default)
        return value if isinstance(value, str) else default

    def open_folder(self, where):
        c = self.ctl
        where = str(where or '')
        if where == 'backups':
            path = paths.app_path(paths.BACKUPS, 'suite')
        elif where == 'suite':
            path = paths.app_path('suite')
        elif where == 'exports':
            path = paths.app_path('exports', 'suite')
        else:
            return self._refuse(MSG_FOLDER_MISSING)
        if not path or not os.path.isdir(path):
            return self._refuse(MSG_FOLDER_MISSING)
        res = c.shell.open_path(path)
        c.host.log(f'Opened Suite folder: {_app_rel(path)}')
        return res

    def setting(self, key, value):
        c = self.ctl
        key = str(key or '')
        if key not in SETTING_KEYS:
            return {'error': MSG_BAD_SETTING}
        if not isinstance(value, str):
            return {'error': MSG_BAD_SETTING}
        value = _clean_text(value)
        if key == 'oodle':
            path = _strip_path(value)
            if path and is_s_path(path):
                return self._refuse(MSG_S_DRIVE)
            if path:
                status = suite_oodle.set_path(path)
                stored = status.get('path') or path
                problem = status.get('problem') or ''
                if status.get('ok'):
                    sha = status.get('sha256') or ''
                    if sha and self._logged_oodle != sha:
                        self._logged_oodle = sha
                        c.host.log(f'Oodle library loaded: {_path_name(stored)} (SHA-256 {sha[:12]}).')
                else:
                    c.host.log('Oodle library problem: ' + _sanitize_log_text(problem))
            else:
                suite_oodle.reset()
                status = suite_oodle.status()
                stored = ''
                problem = ''
                self._logged_oodle = ''
            with c.lock:
                self.oodle_status = status
                self.oodle_problem = problem
                self.slots = []
                self.catalog = None
                self.slots_key = ''
                self.index_cache = None
                self._index_mem = None
                self._index_mem_key = ''
                self.picked = None
                self.layer = None
                self.texture_scan = dict(_EMPTY_SCAN, skipped=_skipped_zero())
                self._clear_centerice_caches_locked()
            self._set_pref('oodle', stored)
            c.changed('suite', 'suite_textures')
            return None
        if key == 'style_dir':
            path = _strip_path(value)
            if path and is_s_path(path):
                return self._refuse(MSG_S_DRIVE)
            with c.lock:
                style = self.scorebug_style_id
                settings = self.scorebug
            template = self._template_for(style, path)
            self._set_pref('style_dir', path)
            with c.lock:
                self.template_cache = template
            self._scorebug_commit(settings, template=template, suite=True)
            return None
        if key == 'scorebug_style':
            return self.scorebug_style(value)
        if key in ('scorebug_away', 'scorebug_home'):
            code = _clean_text(value).strip().upper()
            if not _ABBR_RE.match(code):
                return self._refuse('That team code is not valid.')
            self._set_pref(key, code)
            with c.lock:
                if key == 'scorebug_away':
                    self.scorebug_away = code
                else:
                    self.scorebug_home = code
                settings = self.scorebug
            self._scorebug_commit(settings, suite=True)
            return None
        if key == 'tex_mod':
            value = _clean_text(value)
            self._set_pref('tex_mod', value)
            c.changed('suite_textures')
            return None
        if key.startswith('pkg_'):
            if key in ('pkg_modded', 'pkg_stock', 'pkg_output'):
                value = _strip_path(value)
                if is_s_path(value):
                    return self._refuse(MSG_S_DRIVE)
            else:
                value = _clean_text(value)
            self._set_pref(key, value)
            c.changed('suite_package')
            return None
        return {'error': MSG_BAD_SETTING}

    def pick_setting(self, key):
        c = self.ctl
        key = str(key or '')
        if key not in SETTING_KEYS:
            return {'error': MSG_BAD_SETTING}
        pref = self._pref(key, '')
        if is_s_path(pref):
            pref = ''
        if key == 'oodle':
            start = os.path.dirname(pref) if pref and os.path.isfile(pref) else ''
            chosen = c.host.pick(False, start, (f'Oodle library ({suite_oodle.DLL_NAME})', 'All files (*.*)'))
        elif key in ('style_dir', 'pkg_modded', 'pkg_stock', 'pkg_output'):
            start = pref if pref and os.path.isdir(pref) else ''
            chosen = c.host.pick(True, start)
        else:
            return {'error': MSG_BAD_SETTING}
        if chosen is None:
            return {'type': True}
        if not chosen:
            return {'cancelled': True}
        return self.setting(key, chosen)

    def refresh(self):
        c = self.ctl

        def work():
            data = self._compute_fast(full=True)
            root = data['facts'].get('root', '')
            undo, scan, backups_dir = self._scan_backups(root)
            root_id = self._root_identity(root)
            key = ''
            if root:
                try:
                    key = suite_gen4b.index_key(root)
                except Exception:  # noqa: BLE001
                    key = ''
            try:
                sources = suite_update.find_update_sources()
            except Exception:  # noqa: BLE001
                sources = []
            mods, mods_problem, _names = self._load_mods()
            oodle_status = suite_oodle.status()
            if not self._pref('oodle', '') and not oodle_status.get('ok'):
                try:
                    oodle_status = suite_oodle.discover()
                except Exception:  # noqa: BLE001
                    pass
            return {'data': data, 'undo': undo, 'scan': scan, 'backups_dir': backups_dir,
                    'root_id': root_id, 'key': key, 'sources': list(sources),
                    'mods': mods, 'mods_problem': mods_problem, 'oodle_status': oodle_status}

        def done(result):
            data = result['data']
            root = data['facts'].get('root', '')
            sources = []
            for path in result['sources']:
                src = self._stat_update_source(path)
                if src['path'] and src['exists']:
                    sources.append(src)
            with c.lock:
                pref_path = (self.update_source or {}).get('path', '')
                pref_kind = (self.update_source or {}).get('kind', '')
            next_source = None
            if pref_path:
                next_source = self._stat_update_source(pref_path, pref_kind)
            with c.lock:
                self._commit_fast_locked(data, result['undo'], result['scan'], result['backups_dir'],
                                         result['root_id'], allow_drop=False)
                self.checked_identity = result['root_id']
                self.checked_root = os.path.normcase(os.path.abspath(root)) if root else ''
                if self.slots and result['key'] and result['key'] != self.slots_key:
                    self.slots = []
                    self.catalog = None
                    self.slots_key = ''
                    self.index_cache = None
                    self.picked = None
                    self.layer = None
                    self.texture_scan = dict(_EMPTY_SCAN, skipped=_skipped_zero())
                if not self.slots:
                    self.slots_identity = result['root_id']
                self.mods_cache = result.get('mods') or []
                self.mods_problem = result.get('mods_problem', '')
                oodle_result = result.get('oodle_status')
                if isinstance(oodle_result, dict) and not (self.prefs or {}).get('oodle', ''):
                    self.oodle_status = dict(oodle_result)
                    self.oodle_problem = '' if oodle_result.get('ok') else (
                        oodle_result.get('problem') or OODLE_NOT_FOUND_MESSAGE)
                self.update_sources = sources
                if next_source is not None:
                    self.update_source = next_source
                elif sources:
                    self.update_source = dict(sources[0])
                write_problem = self.write_problem
            self._reconcile_update_state(root)
            if root and write_problem:
                c.host.log('Suite check refused: ' + _sanitize_log_text(write_problem))
            c.host.log(f'Suite check: {_path_name(root) if root else "(no game folder)"}.')
            c.say('Checked the game folder.', 'good' if not write_problem else 'caution')
            page_slice = self._page_slice()
            c.changed('suite')
            if page_slice != 'suite':
                c.changed(page_slice)

        def failed(message):
            c.host.log(_sanitize_log_text('Suite refresh failed: ' + str(message)))
            c.say(message, 'bad')

        return self._job('refresh', 'Checking the game folder…', work, done, failed)

    def view(self):
        c = self.ctl
        try:
            if self._sync_if_game_changed():
                c.changed('suite_textures', 'suite_jerseys')         # their lists went with the old files
        except Exception:  # noqa: BLE001 (a read never takes the page down)
            pass
        with c.lock:
            page = self.current_page
            facts = dict(self.facts or {})
            write_problem = self.write_problem
            shared_with = list(self.shared_with or [])
            warnings = list(self.warnings or [])
            prefs = dict(self.prefs or {})
            backups_dir = self.backups_dir or paths.app_path(paths.BACKUPS, 'suite')
            undo_count = len((self.undo_info or {}).get('entries') or [])
            busy = bool(self.run or getattr(c, 'busy', None))
            mods_tab = any(getattr(p, 'TAB', None) == 'mods' for p in getattr(c, 'parts', {}).values())
            oodle_status = dict(self.oodle_status or {})
            oodle_problem = self.oodle_problem
            message = self.message
            root_identity = self.root_identity
            checked_identity = self.checked_identity
            checked_root = self.checked_root
            update_source = dict(self.update_source or {'path': '', 'kind': '', 'name': '', 'exists': False})
            update_sources = [dict(x) for x in (self.update_sources or [])]
            update_state = self.update_state
            update_info = dict(self.update_info or {})
            update_verify = dict(self.update_verify or {})
            update_problem = self.update_problem
            update_message = self.update_message
            update_backup = self.update_backup
            update_installed = bool(self.update_installed)
        oodle_path = prefs.get('oodle', '')
        if not oodle_path and oodle_status.get('ok') and oodle_status.get('path') not in ('', 'fake'):
            oodle_path = oodle_status.get('path', '')
        root_now = facts.get('root', '')
        try:
            root_norm = os.path.normcase(os.path.abspath(root_now)) if root_now else ''
        except Exception:  # noqa: BLE001
            root_norm = ''
        facts_valid = bool(root_now and facts.get('shape_ok') and not write_problem)
        game_checked = bool(facts_valid and checked_identity and root_identity == checked_identity
                            and root_norm == checked_root)
        check_needed = not game_checked
        if game_checked:
            check_state = 'confirmed'
        elif busy:
            check_state = 'busy'
        else:
            check_state = 'needed'
        can = {'refresh': bool(not busy and check_needed)}
        already_installed = bool(facts.get('shape_ok') and facts.get('has_update') and facts.get('patch_layer')
                                 and str(facts.get('update') or '').strip() == '01.60')
        mods_state = facts.get('mods_state') or ('installed' if facts.get('mods_installed') else '')
        mods_installed = bool(facts.get('mods_installed') or mods_state)
        mods_note = facts.get('mods_note') or (suite_engine.MSG_MODS_LAYERED if mods_installed else '')
        game = {
            'root': facts.get('root', ''), 'game_dir': facts.get('game_dir', ''),
            'title': facts.get('title', ''), 'region': facts.get('region', ''),
            'version': facts.get('version', ''), 'update': facts.get('update', ''),
            'product_code': facts.get('product_code', ''), 'game_region': facts.get('game_region', ''),
            'has_update': bool(facts.get('has_update')), 'patch_layer': bool(facts.get('patch_layer')),
            'update_present': already_installed,
            'shape_ok': bool(facts.get('shape_ok')), 'writable': write_problem == '',
            'write_problem': write_problem, 'read_only_reason': facts.get('read_only_reason', ''),
            'valid': facts_valid, 'checked': game_checked, 'check_needed': check_needed,
            'check_state': check_state,
            'mods_installed': mods_installed, 'mods_state': mods_state, 'mods_note': mods_note,
            'shared_with': shared_with, 'warnings': warnings,
        }
        display_state = update_state
        if (not display_state or display_state == 'idle') and already_installed:
            display_state = 'installed'
        update = {
            'source': update_source, 'sources': update_sources, 'state': display_state,
            'already_installed': already_installed, 'present': already_installed,
            'verified': bool(update_verify.get('ok')), 'info': update_info,
            'verify': {k: update_verify.get(k) for k in ('ok', 'problem', 'checked', 'patch', 'add')
                       if k in update_verify},
            'problem': update_problem, 'message': update_message, 'backup': update_backup,
            'installed': update_installed,
            'can': {'pick': not busy,
                    'check': bool(update_source.get('exists') and not busy),
                    'apply': bool(update_source.get('exists') and not busy and facts.get('shape_ok')
                                  and not already_installed),
                    'rollback': bool(not busy and (update_backup or update_installed))},
        }
        return {
            'page': page, 'pages': [dict(p) for p in PAGES], 'busy': busy, 'run': self.run,
            'game': game,
            'settings': {'oodle': oodle_path, 'oodle_problem': oodle_problem,
                         'style_dir': prefs.get('style_dir', '')},
            'backups_dir': backups_dir, 'undo_count': undo_count, 'mods_tab': mods_tab,
            'notes': list(NOTES), 'message': message, 'credit': CREDIT, 'update': update,
            'can': can, 'check_needed': check_needed, 'check_state': check_state,
        }

    # ------------------------------------------------------------------------------------------------------------------
    # textures
    # ------------------------------------------------------------------------------------------------------------------
    def _current_root(self):
        with self.ctl.lock:
            facts = dict(self.facts or {})
        root = facts.get('root', '')
        if not root:
            raise SuiteError(suite_engine.MSG_NO_GAME, 'no_root')
        if not facts.get('shape_ok'):
            raise SuiteError(suite_engine.MSG_BAD_SHAPE, 'shape')
        return root

    def _ensure_oodle_job(self):
        c = self.ctl
        pref = self._pref('oodle', '')
        status = suite_oodle.status()
        if pref:
            target = os.path.abspath(pref)
            if (status.get('path') or '') != target or not status.get('ok'):
                status = suite_oodle.set_path(pref)
        elif not suite_oodle.available():
            status = suite_oodle.discover()
        with c.lock:
            self.oodle_status = status
            self.oodle_problem = '' if status.get('ok') else (status.get('problem') or OODLE_NOT_FOUND_MESSAGE)
        if status.get('ok'):
            sha = status.get('sha256') or ''
            if sha and self._logged_oodle != sha:
                self._logged_oodle = sha
                c.host.log(f"Oodle library loaded: {_path_name(status.get('path', ''))} (SHA-256 {sha[:12]}).")
        elif status.get('problem'):
            c.host.log('Oodle library problem: ' + _sanitize_log_text(status.get('problem', '')))
        return status

    def _known_index(self, root):
        """(index, key) of the in-memory index for this game folder, for write_transaction; None when it is not held."""
        with self.ctl.lock:
            if self._index_mem is not None and os.path.normcase(os.path.abspath((self.facts or {}).get('root', '') or '.')) == os.path.normcase(os.path.abspath(root)):
                return self._index_mem, self._index_mem_key
        return None

    def _index_for_job(self, root, progress=None):
        key = suite_gen4b.index_key(root)
        with self.ctl.lock:
            if self._index_mem is not None and self._index_mem_key == key:
                return self._index_mem
        cache_dir = paths.app_path(paths.CACHE, 'suite', 'index')
        idx = suite_gen4b.load_or_build_index(root, cache_dir=cache_dir, progress=progress,
                                              cancelled=self._stop.is_set)
        with self.ctl.lock:
            if (self.facts or {}).get('root', '') == root:
                self._index_mem = idx
                self._index_mem_key = key
        return idx

    def tex_list(self):
        c = self.ctl
        with c.lock:
            root = (self.facts or {}).get('root', '')
        if not root:
            msg = suite_engine.MSG_NO_GAME
            return self._refuse(msg)

        def work():
            root_j = self._current_root()
            self._ensure_oodle_job()
            suite_texthumb.set_source(None)     # no thumbnails from the old list while the new one is read
            with c.lock:
                self.texture_scan = dict(_EMPTY_SCAN, state='scanning', skipped=_skipped_zero())
            c.changed('suite_textures')
            last = {'pct': -1}

            def prog(text, done_n=None, total=None):
                if total:
                    pct = int(100 * (done_n or 0) / total)
                    with c.lock:
                        scan = dict(self.texture_scan)
                        scan['done'] = int(done_n or 0)
                        scan['total'] = int(total)
                        self.texture_scan = scan
                    if pct >= last['pct'] + 5 or pct >= 100:
                        last['pct'] = pct
                        c.changed('suite_textures')
                if done_n is None:
                    return
                try:
                    ratio = (float(done_n) / float(total)) if total else -1
                except Exception:  # noqa: BLE001
                    ratio = -1
                amount = f'{done_n} of {total}' if total else ''
                c.say(f'{text}...', 'info', ratio, amount)

            idx = self._index_for_job(root_j, progress=prog)
            slots_cache = paths.app_path(paths.CACHE, 'suite', 'slots')
            res = suite_texture.scan_slots(idx, root_j, oodle=None, progress=prog,
                                           cancelled=self._stop.is_set, cache_dir=slots_cache)
            key = suite_gen4b.index_key(root_j)
            return {'root': root_j, 'index': idx, 'rows': res['rows'], 'skipped': res['skipped'],
                    'catalog': suite_texcat.Catalog(res['rows']),
                    'key': key, 'slots_identity': self._root_identity(root_j)}

        def done(result):
            rows = result['rows']
            skipped = {k: int((result['skipped'] or {}).get(k, 0)) for k in ('not_texture', 'damaged', 'oodle')}
            note = suite_texture.scan_note(skipped)
            slots_identity = result.get('slots_identity') or self._root_identity(result['root'])
            with c.lock:
                if result['root'] == (self.facts or {}).get('root', ''):
                    self.slots = rows
                    self.slots_key = result['key']
                    self.index_cache = result['index']
                    self.catalog = result['catalog']
                    self.texture_gen += 1
                    suite_texthumb.set_source(self.texture_thumb_source)     # not before: no thumbnails unasked
                    self.texture_scan = {'state': 'ready', 'done': len(rows), 'total': len(rows),
                                         'error': '', 'key': result['key'], 'skipped': skipped,
                                         'note': note}
                    self.slots_identity = slots_identity
            c.host.log(f"Texture scan: {len(rows)} slot(s), skipped {skipped['not_texture']} not-texture, "
                       f"{skipped['damaged']} damaged, {skipped['oodle']} Oodle.")
            if skipped['oodle']:
                c.say(note, 'caution')
            else:
                c.say(f'{len(rows)} texture(s) listed.', 'good')

        def failed(message):
            with c.lock:
                self.slots = []
                self.catalog = None
                self.slots_key = ''
                self.index_cache = None
                self.picked = None
                self.layer = None
                self.texture_scan = dict(_EMPTY_SCAN, state='error', error=str(message),
                                         skipped=_skipped_zero())
                if self.jersey_game is not None:
                    suite_texthumb.set_source(self.texture_thumb_source)     # the Jerseys page's pictures go on
            c.host.log(_sanitize_log_text('Texture scan failed: ' + str(message)))
            c.say(message, 'bad')
            c.changed('suite_textures')

        return self._job('scan', "Scanning the game's textures…", work, done, failed)

    def tex_browse(self, filters=None):
        """One slice of the texture list for the page: {cat, group, team, text, maps, offset, limit} -> rows, total and
        facets. Read only and answered directly (never a job, nothing kept), so the page can drop late answers."""
        f = dict(filters) if isinstance(filters, dict) else {}

        def number(name, default, low, high):
            value = f.get(name)
            return max(low, min(high, value)) if isinstance(value, int) else default

        want = {name: _clean_text(str(f.get(name) or ''), 64) for name in ('cat', 'group', 'team')}
        want['text'] = _clean_text(str(f.get('text') or ''), 256)
        want['maps'] = bool(f.get('maps'))
        offset = number('offset', 0, 0, 10 ** 7)
        limit = number('limit', TEX_PAGE, 1, TEX_PAGE_MAX)
        with self.ctl.lock:
            catalog, gen = self.catalog, self.texture_gen
        if catalog is None:
            return {'gen': gen, 'ready': False, 'total': 0, 'offset': 0, 'rows': [],
                    'facets': {'cats': [], 'groups': [], 'teams': []}, 'suggest': []}
        found = catalog.query(**want, offset=offset, limit=limit)
        rows = [{k: row.get(k) for k in TEX_ROW_FIELDS} for row in found['rows']]
        facets = catalog.facets(**want)
        if not want['cat'] and not want['text'].strip():        # the page shows the categories as tiles
            for tile in facets['cats']:
                tile['pics'] = catalog.tile_pics(tile['id'], want['team'])
        return {'gen': gen, 'ready': True, 'total': int(found['total']), 'offset': offset, 'rows': rows,
                'facets': facets, 'suggest': [] if want['team'] else catalog.suggest_teams(want['text'])}

    def texture_thumb_source(self, key):
        """(root, index, slot row, catalog.paint_parts) for one thumbnail key, or None: what suite_texthumb looks a key
        up with."""
        with self.ctl.lock:
            catalog, index = self.catalog, self.index_cache
            root = (self.facts or {}).get('root', '')
        row = catalog.by_key(str(key or '')) if catalog is not None else None
        if row is None or index is None or not root:
            return self._jersey_thumb(str(key or '')) or self.ctl.parts['teams'].thumb(str(key or ''))
        return root, index, row, catalog.paint_parts

    def _find_row(self, slots, slot):
        for row in slots or []:
            if row.get('slot') == slot:
                return row
        return None

    def tex_pick(self, slot):
        c = self.ctl
        slot = str(slot or '')
        with c.lock:
            waits = bool(getattr(c, 'busy', None)) and self.run == 'preview'
        busy = None if waits else self._recheck_busy()
        if busy:
            return busy
        with c.lock:
            # Going through the pictures quickly: the picked one changes at once, and its preview is made as soon as
            # the running one is done (only the last picked one's).
            waits = bool(getattr(c, 'busy', None)) and self.run == 'preview'
            row = self._find_row(self.slots, slot)
            if row is None:
                return self._refuse('Pick a texture slot first.')
            picked = {'slot': slot, 'w': row.get('w', 0), 'h': row.get('h', 0),
                      'mips': row.get('mips', 0), 'slices': row.get('slices', 0),
                      'fmt': row.get('fmt', ''), 'bytes': row.get('bytes', 0),
                      'chunk_guid': row.get('chunk_guid', ''), 'layer': None,
                      'preview': None, 'loading': True, 'problem': ''}
            self.picked = picked
            self.layer = None
            self.exported = ''
            self._pick_waits = waits
        c.changed('suite_textures')
        return None if waits else self._start_preview(slot, 0)

    def _preview_waiting(self):
        """After a preview: start the one of the picture that was picked meanwhile."""
        with self.ctl.lock:
            picked = self.picked if self._pick_waits else None
            self._pick_waits = False
        if picked:
            self._start_preview(picked['slot'], 0)

    def _start_preview(self, slot, layer):
        c = self.ctl

        def work():
            root = self._current_root()
            self._ensure_oodle_job()
            with c.lock:
                idx = self.index_cache
                catalog = self.catalog
            if idx is None:
                idx = self._index_for_job(root)
            preview = suite_texture.preview_data_url(root, idx, slot, layer=layer or 0, oodle=None,
                                                     progress=progress_cb, cancelled=self._stop.is_set)
            if preview.pop('flat', False) and catalog is not None and catalog.paint_parts({'slot': slot})[0]:
                preview['hint'] = MSG_PAINTED
            return {'slot': slot, 'preview': preview}

        def progress_cb(text, done_n, total):
            try:
                ratio = (float(done_n) / float(total)) if total else -1
            except Exception:  # noqa: BLE001
                ratio = -1
            amount = f'{done_n} of {total}' if total else ''
            c.say(f'{text}...', 'info', ratio, amount)

        def done(result):
            with c.lock:
                picked = self.picked
                if picked and picked.get('slot') == result['slot']:
                    new = dict(picked)
                    new['preview'] = dict(result['preview'])
                    new['loading'] = False
                    new['problem'] = ''
                    self.picked = new
            c.changed('suite_textures')
            self._preview_waiting()

        def failed(message):
            with c.lock:
                picked = self.picked
                mine = bool(picked and picked.get('slot') == slot)
                if mine:
                    new = dict(picked)
                    new['loading'] = False
                    new['preview'] = None
                    new['problem'] = str(message)
                    self.picked = new
            if mine:
                c.say(message, 'bad')
            c.changed('suite_textures')
            self._preview_waiting()

        return self._job('preview', 'Making the texture preview…', work, done, failed)

    def tex_layer(self, layer):
        c = self.ctl
        busy = self._recheck_busy()
        if busy:
            return busy
        with c.lock:
            picked = dict(self.picked) if self.picked else None
        if not picked:
            return self._refuse('Pick a texture slot first.')
        if layer is None or str(layer) == '':
            selected = None
        else:
            try:
                selected = int(layer)
            except (TypeError, ValueError):
                selected = None
            if selected is None or selected < 0 or selected >= int(picked.get('slices', 1)):
                msg = suite_texture.LAYER_MESSAGE.format(slices=int(picked.get('slices', 1)))
                return self._refuse(msg)
        with c.lock:
            current = self.picked
            if not current or current.get('slot') != picked.get('slot'):
                return self._refuse('Pick a texture slot first.')
            new = dict(current)
            new['layer'] = selected
            new['preview'] = None
            new['loading'] = True
            new['problem'] = ''
            self.picked = new
            self.layer = selected
        c.changed('suite_textures')
        return self._start_preview(picked['slot'], selected or 0)

    def tex_design(self):
        """Hand the picked texture out as a design folder (design_ctl.py)."""
        with self.ctl.lock:
            slot = (self.picked or {}).get('slot', '')
        if not slot:
            return self._refuse('Pick a texture slot first.')
        return self.ctl.parts['design'].start([slot], suite_texcat.classify(slot)['label'])

    def tex_export(self, folder=''):
        with self.ctl.lock:
            slot, layer = (self.picked or {}).get('slot', ''), self.layer
        return self._export_picture(slot, layer, folder)

    def _export_picture(self, slot, layer, folder, index=None):
        """One texture as PNG files into a folder: the Textures page's Export, and the Jerseys page's."""
        c = self.ctl
        folder = _strip_path(folder or '')
        if folder and is_s_path(folder):
            return self._refuse(MSG_S_DRIVE)
        if not folder:
            start = self._pref('pkg_output', '')
            if is_s_path(start):
                start = ''
            chosen = c.host.pick(True, start)
            if chosen is None:
                return {'type': True}
            if not chosen:
                return {'cancelled': True}
            folder = _strip_path(chosen)
            if is_s_path(folder):
                return self._refuse(MSG_S_DRIVE)
        if not slot:
            return self._refuse('Pick a texture slot first.')
        folder = os.path.abspath(folder)
        if not os.path.isdir(folder):
            return self._refuse(MSG_FOLDER_MISSING)

        def work():
            root = self._current_root()
            self._ensure_oodle_job()
            with c.lock:
                idx = index or self.index_cache
            if idx is None:
                idx = self._index_for_job(root, progress=progress_cb)
            written = suite_texture.export_png(root, idx, slot, folder, layer=layer,
                                               oodle=None, progress=progress_cb,
                                               cancelled=self._stop.is_set)
            return {'written': written, 'folder': folder}

        def progress_cb(text, done_n, total):
            try:
                ratio = (float(done_n) / float(total)) if total else -1
            except Exception:  # noqa: BLE001
                ratio = -1
            amount = f'{done_n} of {total}' if total else ''
            c.say(f'{text}...', 'info', ratio, amount)

        def done(result):
            written = result['written']
            if len(written) == 1:
                exported = written[0]
                msg = f'Saved {_app_rel(exported)}.'
            else:
                exported = result['folder']
                msg = f'Saved {len(written)} PNG files to {_app_rel(result["folder"])}.'
            with c.lock:
                self.exported = exported
            c.host.log(f'Exported texture PNG: {_app_rel(exported)}')
            c.say(msg, 'good')
            c.changed('suite_textures', 'suite_jerseys')

        def failed(message):
            c.host.log(_sanitize_log_text('Texture export failed: ' + str(message)))
            c.say(message, 'bad')

        return self._job('export', 'Exporting the texture…', work, done, failed)

    @staticmethod
    def _picture_problem(path):
        """Why a file cannot be a replacement picture, or ''."""
        if is_s_path(path):
            return MSG_S_DRIVE
        if not os.path.isfile(path):
            return f'The replacement picture is not there: {path}.'
        ext = os.path.splitext(path)[1].lstrip('.').upper()
        return suite_image._unsupported_ext(ext) if ext in ('JPG', 'JPEG', 'GIF', 'PSD') else ''

    @staticmethod
    def _shape_warning(width, height, picked):
        if width and height and picked and picked.get('w') and picked.get('h') \
                and (int(width), int(height)) != (int(picked['w']), int(picked['h'])):
            return (f"The picture is {width}x{height} but this texture is {picked['w']}x{picked['h']}; "
                    'it will be stretched to fit.')
        return ''

    def _set_replacement(self, path, problem=''):
        c = self.ctl
        path = _strip_path(path or '')
        if path and is_s_path(path):
            with c.lock:
                self.replacement = {'path': path, 'name': '', 'exists': False, 'problem': MSG_S_DRIVE, 'warning': '',
                                    'w': 0, 'h': 0}
            c.say(MSG_S_DRIVE, 'caution')
            c.changed('suite_textures')
            return {'error': MSG_S_DRIVE}
        name = os.path.basename(path.replace('\\', '/')) if path else ''
        exists = bool(path and os.path.isfile(path))
        if not path:
            msg = 'Choose an image file from your own files to use as the replacement.'
            with c.lock:
                self.replacement = {'path': '', 'name': '', 'exists': False, 'problem': '', 'warning': '', 'w': 0, 'h': 0}
            c.say(msg, 'caution')
            c.changed('suite_textures')
            return {'error': msg}
        problem = self._picture_problem(path) or problem
        width = height = 0
        if exists:
            path = os.path.abspath(path)
            name = os.path.basename(path.replace('\\', '/'))
            if not problem:
                try:
                    image = suite_image.read_image(path)
                    width, height = image['w'], image['h']
                except Exception:  # noqa: BLE001 (the apply step reports a damaged picture)
                    width = height = 0
        with c.lock:
            warning = self._shape_warning(width, height, self.picked)
            self.replacement = {'path': path, 'name': name, 'exists': exists, 'problem': problem, 'warning': warning,
                                'w': width, 'h': height}
        if problem:
            c.say(problem, 'caution')
        c.changed('suite_textures')
        return {'error': problem} if problem else None

    def tex_replace_pick(self):
        c = self.ctl
        chosen = c.host.pick(False, '', suite_jerseys.PICTURE_FILES)
        if chosen is None:
            return {'type': True}
        if not chosen:
            return {'cancelled': True}
        return self._set_replacement(chosen)

    def tex_replace_path(self, path):
        return self._set_replacement(path)

    def tex_clear(self):
        c = self.ctl
        with c.lock:
            self.replacement = {'path': '', 'name': '', 'exists': False, 'problem': '', 'warning': '', 'w': 0, 'h': 0}
        c.changed('suite_textures')
        return None

    def tex_add_mod(self):
        c = self.ctl
        with c.lock:
            picked = dict(self.picked) if self.picked else None
            replacement = dict(self.replacement or {})
            mod_name = self._pref('tex_mod', '').strip()
        if not picked or not picked.get('slot'):
            return self._refuse('Pick a texture slot first.')
        path = replacement.get('path', '')
        if not path:
            return self._refuse('Pick a replacement picture first.')
        if replacement.get('problem'):
            return self._refuse(replacement['problem'])
        if not os.path.isfile(path):
            return self._refuse(f'The replacement picture is not there: {path}.')
        slot = picked['slot']
        if slot.lower().endswith('_base_coeff'):
            return self._refuse(suite_modlib.MSG_BASE_COEFF.format(slots=slot))
        name = mod_name or 'Texture replacements'
        try:
            existing = suite_modlib.load_mod(name)
        except SuiteError as err:
            return self._refuse(str(err))
        if existing is None:
            existing = {'format': 1, 'name': name, 'kind': 'textures',
                        'comment': 'Made in the Suite texture browser.', 'replacements': [],
                        'legacy': []}
        else:
            existing = copy.deepcopy(existing)
        reps = []
        replaced = False
        for item in existing.get('replacements') or []:
            if item.get('slot') == slot:
                if not replaced:
                    reps.append({'slot': slot, 'source': path})
                    replaced = True
            else:
                reps.append(item)
        if not replaced:
            reps.append({'slot': slot, 'source': path})
        existing['replacements'] = reps
        existing['legacy'] = existing.get('legacy') or []
        try:
            saved = suite_modlib.save_mod(existing)
        except SuiteError as err:
            return self._refuse(str(err))
        except OSError as err:
            return self._refuse(f'The mod file could not be saved: {err}.')
        mods, mods_problem, _names = self._load_mods()
        with c.lock:
            self.mods_cache = mods
            self.mods_problem = mods_problem
        msg = (f'Saved {len(saved.get("replacements") or [])} replacement(s) to the mod list. '
               f'Nothing is written to the game.')
        c.host.log(f"Texture replacement added to mod '{saved.get('name', name)}': {slot}.")
        c.say(msg, 'good')
        c.changed('suite_textures', 'suite_mods', 'suite')
        return None

    def textures_view(self):
        c = self.ctl
        with c.lock:
            scan_src = self.texture_scan or _EMPTY_SCAN
            scan = {'state': scan_src.get('state', 'idle'), 'done': int(scan_src.get('done', 0)),
                    'total': int(scan_src.get('total', 0)), 'error': scan_src.get('error', ''),
                    'key': scan_src.get('key', ''),
                    'skipped': {k: int((scan_src.get('skipped') or {}).get(k, 0))
                                for k in ('not_texture', 'damaged', 'oodle')},
                    'note': scan_src.get('note', '')}
            gen = self.texture_gen
            picked = None
            if self.picked:
                picked = dict(self.picked)
                picked['preview'] = self._preview_view(picked['preview']) if picked.get('preview') else None
            replacement = dict(self.replacement or {'path': '', 'name': '', 'exists': False, 'problem': '', 'warning': '',
                                                    'w': 0, 'h': 0})
            replacement['warning'] = self._shape_warning(replacement.get('w', 0), replacement.get('h', 0),
                                                         picked or self.picked)
            exported = self.exported
            mod_name = (self.prefs or {}).get('tex_mod', '')
            if not isinstance(mod_name, str):
                mod_name = ''
            mod_names = [str(m.get('name', '')) for m in (self.mods_cache or [])]
            busy = bool(self.run or getattr(c, 'busy', None))
            shape_ok = bool((self.facts or {}).get('shape_ok'))
            scan_state = scan['state']
        can = {
            'scan': bool(shape_ok and not busy and scan_state in ('idle', 'error', 'ready')),
            'pick': bool(picked is not None and not busy),
            'export': bool(picked and picked.get('preview') and not picked.get('loading')
                           and not picked.get('problem') and not busy),
            'add': bool(replacement.get('exists') and not replacement.get('problem') and not busy),
        }
        return {'scan': scan, 'gen': gen,
                'picked': picked, 'replacement': replacement, 'exported': exported,
                'mod_name': mod_name, 'mod_names': mod_names, 'can': can, 'busy': busy}

    # ------------------------------------------------------------------------------------------------------------------
    # center ice
    # ------------------------------------------------------------------------------------------------------------------
    @staticmethod
    def _centerice_template_view(report):
        report = dict(report or {})
        circle = report.get('circle')
        if circle is not None and hasattr(circle, 'x'):
            report['circle'] = {'x': float(circle.x), 'y': float(circle.y), 'r': float(circle.r)}
        for key in ('center_error_px', 'radius_error_pct'):
            value = report.get(key)
            if isinstance(value, float) and (value != value or value in (float('inf'), float('-inf'))):
                report[key] = None
        report['issues'] = list(report.get('issues') or [])
        return report

    def _preview_view(self, preview):
        """A stored preview as the page gets it: with the preview server it is a short `src` (a path under
        meta.preview_base) and no data URL; without one (tests, fixtures) the data URL stays. The PNG never goes out."""
        out = dict(preview or {})
        png = out.pop('png', None)
        keep = getattr(self.ctl.host, 'keep_image', None)
        if png and keep:
            try:
                out['src'] = keep(png)
                out['url'] = ''
            except Exception:  # noqa: BLE001 (the data URL still shows the picture)
                pass
        return out

    def _centerice_stock_view(self, stock):
        if not isinstance(stock, dict) or not stock.get('image'):
            return {'loaded': False, 'slot': None, 'w': 0, 'h': 0, 'mips': 0, 'bytes': 0,
                    'fmt': '', 'preview': None, 'size_text': ''}
        return {'loaded': True, 'slot': int(stock.get('slot', 0)),
                'w': int(stock.get('w', 0)), 'h': int(stock.get('h', 0)),
                'mips': int(stock.get('mips', 0)), 'bytes': int(stock.get('bytes', 0)),
                'fmt': stock.get('fmt', 'bc7'), 'preview': self._preview_view(stock.get('preview')),
                'size_text': f"Slot {stock.get('slot')}: {stock.get('w')}x{stock.get('h')}, "
                             f"{stock.get('mips')} mips, BC7."}

    def _centerice_result_view(self, result):
        if not isinstance(result, dict) or not result.get('image'):
            return {'ready': False}
        return {'ready': True, 'slot': int(result.get('slot', 0)),
                'w': int(result.get('w', 0)), 'h': int(result.get('h', 0)),
                'preview': self._preview_view(result.get('preview')),
                'template': self._centerice_template_view(result.get('template')),
                'kind': result.get('kind', ''), 'mode_text': result.get('mode_text', ''),
                'source': dict(result.get('source') or {})}

    @staticmethod
    def _centerice_result_for_store(slot, conversion, source):
        image = conversion['image']
        return {'slot': int(slot), 'w': int(image['w']), 'h': int(image['h']), 'image': image,
                'preview': suite_centerice.preview_data(image),
                'template': conversion['template'], 'kind': conversion.get('kind', ''),
                'mode_text': conversion.get('mode_text', ''), 'source': dict(source or {})}

    def _centerice_stock_for_job(self, root, slot, progress=None):
        c = self.ctl
        with c.lock:
            cached = self.centerice_stock
            if isinstance(cached, dict) and cached.get('image') and cached.get('slot') == slot:
                return cached
        self._ensure_oodle_job()
        idx = self._index_for_job(root, progress=progress)
        info = suite_centerice.read_stock(root, idx, slot, oodle=None, progress=progress,
                                          cancelled=self._stop.is_set)
        info['preview'] = suite_centerice.preview_data(info['image'])
        return info

    def _centerice_store_stock(self, info):
        if not info:
            return
        with self.ctl.lock:
            self.centerice_stock = info

    def centerice_slot(self, slot):
        c = self.ctl
        try:
            slot = suite_centerice.normalize_slot(slot)
        except SuiteError as err:
            return self._refuse(str(err))
        busy = self._recheck_busy()
        if busy:
            return busy
        with c.lock:
            self.centerice_slot_id = slot
            self.centerice_stock = None
            self.centerice_result = None
            self.centerice_source = None
            self.centerice_status = f'Reading slot {slot}...'
            self.centerice_problem = ''
            self.centerice_verify_state = {'state': 'idle', 'message': '', 'lines': []}
        c.changed('suite_centerice')

        def work():
            root = self._current_root()
            self._ensure_oodle_job()
            idx = self._index_for_job(root, progress=progress)
            info = suite_centerice.read_stock(root, idx, slot, oodle=None, progress=progress,
                                              cancelled=self._stop.is_set)
            info['preview'] = suite_centerice.preview_data(info['image'])
            return {'slot': slot, 'info': info}

        def progress(text, done_n, total):
            try:
                ratio = (float(done_n) / float(total)) if total else -1
            except Exception:  # noqa: BLE001
                ratio = -1
            amount = f'{done_n} of {total}' if total else ''
            c.say(f'{text}...', 'info', ratio, amount)

        def done(result):
            with c.lock:
                if self.centerice_slot_id != result['slot']:
                    return
                info = result['info']
                self.centerice_stock = info
                self.centerice_result = None
                self.centerice_problem = ''
                self.centerice_status = (f"Slot {info['slot']}: {info['w']}x{info['h']}, "
                                         f"{info['mips']} mips, BC7.")
            c.host.log(f"Center ice slot {result['slot']} read ({result['info']['w']}x"
                       f"{result['info']['h']}, {result['info']['mips']} mips).")
            c.say(f"Center ice slot {result['slot']} read.", 'good')
            c.changed('suite_centerice')

        def failed(message):
            with c.lock:
                if self.centerice_slot_id == slot:
                    self.centerice_stock = None
                    self.centerice_result = None
                    self.centerice_problem = str(message)
                    self.centerice_status = f'Slot {slot}: {message}'
            c.host.log(_sanitize_log_text('Center ice stock read failed: ' + str(message)))
            c.say(message, 'bad')
            c.changed('suite_centerice')

        return self._job('centerice-stock', 'Reading the center ice slot…', work, done, failed)

    def centerice_link(self, text):
        c = self.ctl
        text = _clean_text(text, 2048).strip()
        with c.lock:
            self.centerice_link_text = text
        c.changed('suite_centerice')
        return None

    def centerice_fetch(self, link=''):
        c = self.ctl
        link = _clean_text(link, 2048).strip() if link is not None else ''
        if link:
            with c.lock:
                self.centerice_link_text = link
        with c.lock:
            if not link:
                link = self.centerice_link_text
            slot = self.centerice_slot_id
        if not link:
            return self._refuse(suite_centerice.MSG_EMPTY_LINK)
        busy = self._recheck_busy()
        if busy:
            return busy
        with c.lock:
            self.centerice_problem = ''
            self.centerice_status = 'Fetching (one request at a time, credited)...'
        c.changed('suite_centerice')

        def work():
            root = self._current_root()
            self._ensure_oodle_job()
            with c.lock:
                slot_now = self.centerice_slot_id
            stock_info = self._centerice_stock_for_job(root, slot_now, progress=progress)
            fetched = suite_centerice.fetch_image(link, cache_dir=suite_centerice.default_cache_dir(),
                                                  cancelled=self._stop.is_set)
            if self._stop.is_set():
                raise Cancelled('Cancelled. Nothing was changed.', 'cancelled')
            conversion = suite_centerice.convert_fetch(fetched['image'], stock_info['image'],
                                                       progress=progress, cancelled=self._stop.is_set)
            return {'slot': slot_now, 'stock': stock_info, 'fetched': {
                'path': fetched.get('path', ''), 'name': fetched.get('name', ''),
                'url': fetched.get('url', ''), 'source': fetched.get('source', ''),
                'cached': bool(fetched.get('cached'))}, 'conversion': conversion,
                'image_size': (fetched['image']['w'], fetched['image']['h'])}

        def progress(text, done_n, total):
            try:
                ratio = (float(done_n) / float(total)) if total else -1
            except Exception:  # noqa: BLE001
                ratio = -1
            amount = f'{done_n} of {total}' if total else ''
            c.say(f'{text}...', 'info', ratio, amount)

        def done(result):
            fetched = result['fetched']
            conv = result['conversion']
            template = conv['template']
            source = {'kind': 'fetch', 'path': fetched['path'], 'name': fetched['name'],
                      'label': fetched['name'], 'link': link}
            with c.lock:
                if self.centerice_slot_id != result['slot']:
                    return
                self.centerice_stock = result['stock']
                self.centerice_result = self._centerice_result_for_store(result['slot'], conv, source)
                self.centerice_source = {'kind': 'fetch', 'path': fetched['path'],
                                         'name': fetched['name'], 'link': link}
                self.centerice_problem = ''
                iw, ih = result['image_size']
                self.centerice_status = (
                    f"Fetched {fetched['name']} ({iw}x{ih}). Relaid out to {conv['image']['w']}x"
                    f"{conv['image']['h']}. Template check: {template['summary']} "
                    f"Check the preview, then apply.")
            c.host.log(f"Fetched center ice picture for slot {result['slot']}: "
                       f"{_path_name(fetched['path'])} (cached={fetched['cached']}).")
            c.say(f"Fetched {fetched['name']}.", 'good')
            c.changed('suite_centerice')

        def failed(message):
            with c.lock:
                self.centerice_result = None
                self.centerice_problem = str(message)
                self.centerice_status = f'Fetch failed: {message}'
            c.host.log(_sanitize_log_text('Center ice fetch failed: ' + str(message)))
            c.say(f'Fetch failed: {message}', 'bad')
            c.changed('suite_centerice')

        return self._job('centerice-fetch', 'Fetching the center ice picture…', work, done, failed)

    def centerice_pick(self):
        c = self.ctl
        busy = self._recheck_busy()
        if busy:
            return busy
        chosen = c.host.pick(False, '', suite_centerice.FILE_FILTER)
        if chosen is None:
            return {'type': True}
        if not chosen:
            return {'cancelled': True}
        return self.centerice_path(chosen)

    def centerice_path(self, path):
        c = self.ctl
        path = _strip_path(path or '')
        if path and is_s_path(path):
            return self._refuse(MSG_S_DRIVE)
        if not path:
            return self._refuse('Choose a picture file from your own files first.')
        if not os.path.isfile(path):
            return self._refuse(f'The picture is not there: {path}.')
        busy = self._recheck_busy()
        if busy:
            return busy
        path = os.path.abspath(path)
        name = os.path.basename(path.replace('\\', '/'))
        with c.lock:
            self.centerice_source = {'kind': 'file', 'path': path, 'name': name, 'link': ''}
            self.centerice_problem = ''
            self.centerice_status = f'Converting {name}...'
        c.changed('suite_centerice')

        def work():
            root = self._current_root()
            self._ensure_oodle_job()
            with c.lock:
                slot_now = self.centerice_slot_id
            stock_info = self._centerice_stock_for_job(root, slot_now, progress=progress)
            image = suite_centerice.load_image_file(path)
            conversion = suite_centerice.convert_file(image, stock_info['image'], progress=progress,
                                                      cancelled=self._stop.is_set)
            return {'slot': slot_now, 'stock': stock_info, 'conversion': conversion,
                    'path': path, 'name': name, 'image_size': (image['w'], image['h'])}

        def progress(text, done_n, total):
            try:
                ratio = (float(done_n) / float(total)) if total else -1
            except Exception:  # noqa: BLE001
                ratio = -1
            amount = f'{done_n} of {total}' if total else ''
            c.say(f'{text}...', 'info', ratio, amount)

        def done(result):
            conv = result['conversion']
            template = conv['template']
            source = {'kind': 'file', 'path': result['path'], 'name': result['name'], 'label': result['name']}
            with c.lock:
                if self.centerice_slot_id != result['slot']:
                    return
                self.centerice_stock = result['stock']
                self.centerice_result = self._centerice_result_for_store(result['slot'], conv, source)
                self.centerice_problem = ''
                self.centerice_status = (
                    f"{result['name']}: {conv['mode_text']}. Template check: {template['summary']} "
                    f"Check the preview, then apply.")
            c.host.log(f"Center ice picture loaded from file for slot {result['slot']}: {result['name']}.")
            c.say(f"Loaded {result['name']}.", 'good')
            c.changed('suite_centerice')

        def failed(message):
            with c.lock:
                self.centerice_result = None
                self.centerice_problem = str(message)
                self.centerice_status = f'Could not use that file: {message}'
            c.host.log(_sanitize_log_text('Center ice file load failed: ' + str(message)))
            c.say(f'Could not use that file: {message}', 'bad')
            c.changed('suite_centerice')

        return self._job('centerice-file', 'Converting the center ice picture…', work, done, failed)

    def centerice_build(self):
        c = self.ctl
        with c.lock:
            source = dict(self.centerice_source or {})
        if not source.get('path'):
            return self._refuse('Choose a picture from a file or fetch one first.')
        if is_s_path(source.get('path', '')):
            return self._refuse(MSG_S_DRIVE)
        if not os.path.isfile(source['path']):
            return self._refuse(f"The picture is not there: {source['path']}.")
        busy = self._recheck_busy()
        if busy:
            return busy
        kind = source.get('kind', 'file')
        name = source.get('name') or os.path.basename(source['path'].replace('\\', '/'))

        def work():
            root = self._current_root()
            self._ensure_oodle_job()
            with c.lock:
                slot_now = self.centerice_slot_id
            stock_info = self._centerice_stock_for_job(root, slot_now, progress=progress)
            image = suite_centerice.load_image_file(source['path'])
            if kind == 'fetch':
                conversion = suite_centerice.convert_fetch(image, stock_info['image'], progress=progress,
                                                           cancelled=self._stop.is_set)
            else:
                conversion = suite_centerice.convert_file(image, stock_info['image'], progress=progress,
                                                          cancelled=self._stop.is_set)
            return {'slot': slot_now, 'stock': stock_info, 'conversion': conversion,
                    'path': source['path'], 'name': name}

        def progress(text, done_n, total):
            try:
                ratio = (float(done_n) / float(total)) if total else -1
            except Exception:  # noqa: BLE001
                ratio = -1
            amount = f'{done_n} of {total}' if total else ''
            c.say(f'{text}...', 'info', ratio, amount)

        def done(result):
            conv = result['conversion']
            template = conv['template']
            with c.lock:
                if self.centerice_slot_id != result['slot']:
                    return
                src = {'kind': kind, 'path': result['path'], 'name': result['name'], 'label': result['name']}
                if source.get('link'):
                    src['link'] = source['link']
                self.centerice_stock = result['stock']
                self.centerice_result = self._centerice_result_for_store(result['slot'], conv, src)
                self.centerice_problem = ''
                self.centerice_status = (
                    f"Rebuilt {result['name']}: {conv['mode_text']}. Template check: {template['summary']} "
                    f"Check the preview, then apply.")
            c.say(f"Rebuilt {result['name']}.", 'good')
            c.changed('suite_centerice')

        def failed(message):
            with c.lock:
                self.centerice_result = None
                self.centerice_problem = str(message)
                self.centerice_status = f'Conversion failed: {message}'
            c.say(f'Conversion failed: {message}', 'bad')
            c.changed('suite_centerice')

        return self._job('centerice-build', 'Building the center ice result…', work, done, failed)

    def centerice_export(self, folder=''):
        c = self.ctl
        folder = _strip_path(folder or '')
        if folder and is_s_path(folder):
            return self._refuse(MSG_S_DRIVE)
        if not folder:
            chosen = c.host.pick(True, '')
            if chosen is None:
                return {'type': True}
            if not chosen:
                return {'cancelled': True}
            folder = _strip_path(chosen)
            if is_s_path(folder):
                return self._refuse(MSG_S_DRIVE)
        with c.lock:
            result = self.centerice_result
        if not isinstance(result, dict) or not result.get('image'):
            return self._refuse(suite_centerice.MSG_NO_RESULT)
        folder = os.path.abspath(folder)
        if not os.path.isdir(folder):
            return self._refuse(MSG_FOLDER_MISSING)
        busy = self._recheck_busy()
        if busy:
            return busy
        slot = int(result.get('slot', self.centerice_slot_id))
        image = result['image']

        def work():
            path = suite_centerice.export_png(image, slot, folder)
            return {'path': path}

        def done(res):
            with c.lock:
                self.centerice_exported = res['path']
            c.host.log(f'Exported center ice PNG: {_app_rel(res["path"])}')
            c.say(f'Saved {_app_rel(res["path"])}.', 'good')
            c.changed('suite_centerice')

        def failed(message):
            c.host.log(_sanitize_log_text('Center ice export failed: ' + str(message)))
            c.say(message, 'bad')

        return self._job('centerice-export', 'Exporting the center ice PNG…', work, done, failed)

    def centerice_apply(self):
        c = self.ctl
        with c.lock:
            result = self.centerice_result
            slot = self.centerice_slot_id
            facts = dict(self.facts or {})
        if not isinstance(result, dict) or not result.get('image'):
            return self._refuse(suite_centerice.MSG_NO_RESULT)
        root = facts.get('root', '')
        if not root:
            return self._refuse(suite_engine.MSG_NO_GAME)
        if not facts.get('shape_ok'):
            return self._refuse(suite_engine.MSG_BAD_SHAPE)
        image = {'w': int(result['image']['w']), 'h': int(result['image']['h']),
                 'rgba': bytes(result['image']['rgba'])}
        # Apply directly: the write is already gated on the game being closed, backed up,
        # read back and undoable, and the extra confirmation dialog made a click look like
        # it had written when the second dialog was missed.
        return self._run_centerice_apply(slot, image)

    def _run_centerice_apply(self, slot, image):
        c = self.ctl
        recheck = self._recheck_busy()
        if recheck:
            return recheck

        def work():
            root = self._current_root()
            self._ensure_oodle_job()
            backups_dir = paths.app_path(paths.BACKUPS, 'suite')
            cache_dir = paths.app_path(paths.CACHE, 'suite', 'index')
            build_roots = [b.root for b in c.builds.all()]
            res = suite_centerice.apply_centerice(
                root, backups_dir, slot, image, oodle=None, progress=progress,
                cancelled=self._stop.is_set, build_roots=build_roots, cache_dir=cache_dir,
                known_index=self._known_index, follow=True, mod=suite_keep.for_centerice(slot, image))
            return {'result': res, 'slot': slot}

        def progress(text, done_n, total):
            try:
                ratio = (float(done_n) / float(total)) if total else -1
            except Exception:  # noqa: BLE001
                ratio = -1
            amount = f'{done_n} of {total}' if total else ''
            c.say(f'{text}...', 'info', ratio, amount)

        def done(result):
            res = result['result']
            slot = result['slot']
            if res.get('noop') or not res.get('changed'):
                msg = f'Nothing changed: slot {slot} already has this center ice picture.'
                self._refresh_backups()
                c.host.log(f'Center ice slot {slot}: no change (already current).')
                c.say(msg, 'info')
                c.changed('suite', 'suite_centerice', 'suite_mods')
                return
            self._refresh_after_write()
            self._keep_followed(res)
            backup = res.get('backup') or _path_name(res.get('dir', ''))
            with c.lock:
                if self.centerice_slot_id == slot and self.centerice_result:
                    stock = dict(self.centerice_stock or {})
                    stock.update({
                        'slot': slot,
                        'w': int(self.centerice_result['w']),
                        'h': int(self.centerice_result['h']),
                        'image': self.centerice_result['image'],
                        'preview': dict(self.centerice_result.get('preview') or {}),
                        'fmt': 'bc7',
                    })
                    if stock.get('mips'):
                        self.centerice_stock = stock
                self.centerice_verify_state = {'state': 'idle', 'message': '', 'lines': []}
            msg = f'Applied center ice slot {slot}. Backup: {backup}.'
            c.host.log(f'Center ice applied to slot {slot}. Backup: {backup}')
            c.say(msg, 'good')
            c.changed('suite', 'suite_centerice', 'suite_mods')

        def failed(message):
            self._refresh_backups()
            with c.lock:
                self.centerice_problem = str(message)
            c.host.log(_sanitize_log_text('Center ice apply failed: ' + str(message)))
            c.say(message, 'bad')
            c.changed('suite_centerice', 'suite_mods')

        return self._job('centerice-apply', 'Applying the center ice slot…', work, done, failed)

    def centerice_verify(self):
        c = self.ctl
        with c.lock:
            facts = dict(self.facts or {})
        if not facts.get('root'):
            return self._refuse(suite_engine.MSG_NO_GAME)
        if not facts.get('shape_ok'):
            return self._refuse(suite_engine.MSG_BAD_SHAPE)
        busy = self._recheck_busy()
        if busy:
            return busy
        with c.lock:
            self.centerice_verify_state = {'state': 'running', 'message': 'Checking the center ice slots...', 'lines': []}
            self.centerice_problem = ''
        c.changed('suite_centerice')

        def work():
            root = self._current_root()
            self._ensure_oodle_job()
            idx = self._index_for_job(root, progress=progress)
            return suite_centerice.verify_all(root, idx, oodle=None, progress=progress,
                                              cancelled=self._stop.is_set)

        def progress(text, done_n, total):
            try:
                ratio = (float(done_n) / float(total)) if total else -1
            except Exception:  # noqa: BLE001
                ratio = -1
            amount = f'{done_n} of {total}' if total else ''
            c.say(f'{text}...', 'info', ratio, amount)

        def done(report):
            lines = []
            for item in report.get('items') or []:
                slot = item.get('slot')
                if item.get('checked'):
                    lines.append(f"slot {slot} (NHL 27 slot {suite_centerice.nhl27_slot(slot)}): "
                                 f"{item.get('summary', '')}")
                else:
                    lines.append(f"slot {slot}: {item.get('problem') or 'not checked'}")
            with c.lock:
                self.centerice_verify_state = {'state': 'ready', 'message': report.get('message', ''),
                                         'lines': lines[:64], 'passed': int(report.get('passed', 0)),
                                         'total': int(report.get('total', 0))}
                self.centerice_status = report.get('message', '')
                self.centerice_problem = ''
            c.host.log(f"Center ice verify: {report.get('passed', 0)}/{report.get('total', 0)} slots match the template.")
            c.say(report.get('message', ''), 'good' if report.get('passed') else 'caution')
            c.changed('suite_centerice')

        def failed(message):
            with c.lock:
                self.centerice_verify_state = {'state': 'error', 'message': str(message), 'lines': []}
                self.centerice_problem = str(message)
            c.host.log(_sanitize_log_text('Center ice verify failed: ' + str(message)))
            c.say(message, 'bad')
            c.changed('suite_centerice')

        return self._job('centerice-verify', 'Checking the center ice slots…', work, done, failed)

    def centerice_undo(self):
        c = self.ctl
        with c.lock:
            root = (self.facts or {}).get('root', '')
            shape_ok = bool((self.facts or {}).get('shape_ok'))
        if not root or not shape_ok:
            return self._refuse(suite_engine.MSG_NO_GAME if not root else suite_engine.MSG_BAD_SHAPE)
        note, _has_orphan, undo_problem, anything = self._newest_undo_note()
        if not anything and not undo_problem:
            return self._refuse(suite_engine.MSG_NOTHING_UNDO)
        if not note:
            note = 'the last change'
        ident = c.shell.ask(
            'Undo the last change to the game?',
            [note, 'The game returns to how it was before that change.'],
            [('Undo', 'undo', 'primary'), ('Cancel', 'cancel', 'plain')],
            {'undo': lambda: self._run_centerice_undo(), 'go': lambda: self._run_centerice_undo()}, tone='caution')
        return {'asked': ident}

    def _run_centerice_undo(self):
        c = self.ctl
        recheck = self._recheck_busy()
        if recheck:
            return recheck

        def work():
            root = self._current_root()
            self._ensure_oodle_job()
            backups_dir = paths.app_path(paths.BACKUPS, 'suite')
            cache_dir = paths.app_path(paths.CACHE, 'suite', 'index')
            build_roots = [b.root for b in c.builds.all()]
            res = suite_centerice.undo_centerice(root, backups_dir, cache_dir=cache_dir,
                                                 progress=progress, cancelled=self._stop.is_set,
                                                 build_roots=build_roots)
            return res

        def progress(text, done_n, total):
            try:
                ratio = (float(done_n) / float(total)) if total else -1
            except Exception:  # noqa: BLE001
                ratio = -1
            amount = f'{done_n} of {total}' if total else ''
            c.say(f'{text}...', 'info', ratio, amount)

        def done(result):
            self._refresh_after_write()
            with c.lock:
                self.centerice_stock = None
                self.centerice_result = None
                self.centerice_source = None
                self.centerice_status = 'Undid the last change. Read the slot again to see the stock picture.'
                self.centerice_problem = ''
                self.centerice_verify_state = {'state': 'idle', 'message': '', 'lines': []}
            msg = result.get('message') or 'Undid the last change.'
            backup = _path_name(result.get('dir', ''))
            c.host.log(f'Center ice undo: {msg} Backup: {backup}')
            c.say(msg, 'good')
            c.changed('suite', 'suite_centerice', 'suite_mods')

        def failed(message):
            self._refresh_backups()
            c.host.log(_sanitize_log_text('Center ice undo failed: ' + str(message)))
            c.say(message, 'bad')
            c.changed('suite_centerice', 'suite_mods')

        return self._job('centerice-undo', 'Undoing the last change…', work, done, failed)

    def centerice_view(self):
        c = self.ctl
        with c.lock:
            slot = self.centerice_slot_id
            link = self.centerice_link_text
            stock = self._centerice_stock_view(self.centerice_stock)
            result = self._centerice_result_view(self.centerice_result)
            source = dict(self.centerice_source or {})
            status = self.centerice_status
            problem = self.centerice_problem
            verify = dict(self.centerice_verify_state or {'state': 'idle', 'message': '', 'lines': []})
            verify['lines'] = list(verify.get('lines') or [])
            exported = self.centerice_exported
            busy = bool(self.run or getattr(c, 'busy', None))
            facts = dict(self.facts or {})
            root = facts.get('root', '')
            shape_ok = bool(facts.get('shape_ok'))
            write_problem = self.write_problem
            undo_count = len((self.undo_info or {}).get('entries') or [])
        slot_info = next((x for x in suite_centerice.slot_list() if x['slot'] == slot),
                         {'slot': slot, 'label': str(slot), 'name': '', 'nhl27': slot})
        can = {
            'fetch': bool(shape_ok and not busy),
            'pick': bool(shape_ok and not busy),
            'build': bool(source.get('path') and not busy),
            'export': bool(result.get('ready') and not busy),
            'apply': bool(shape_ok and not busy and result.get('ready')),
            'verify': bool(shape_ok and not busy),
            'undo': bool(root and shape_ok and not busy and not write_problem and undo_count),
        }
        return {'slots': suite_centerice.slot_list(), 'slot': slot,
                'slot_label': slot_info.get('label', str(slot)), 'slot_note': suite_centerice.SLOT_NOTE,
                'credit': suite_centerice.CREDIT, 'fetch_label': suite_centerice.FETCH_LABEL,
                'link_placeholder': suite_centerice.LINK_PLACEHOLDER, 'link': link,
                'stock': stock, 'result': result,
                'source': {'kind': source.get('kind', ''), 'path': source.get('path', ''),
                           'name': source.get('name', '')},
                'status': status, 'problem': problem, 'verify': verify, 'exported': exported,
                'can': can, 'busy': busy, 'write_problem': write_problem, 'undo_count': undo_count}

    # ------------------------------------------------------------------------------------------------------------------
    # scorebug
    # ------------------------------------------------------------------------------------------------------------------
    def _scorebug_commit(self, settings, template=None, preview=None, pack_fields=None, style=None,
                         suite=False):
        c = self.ctl
        with c.lock:
            teams = self.teams_cache
            if style is None:
                style = self.scorebug_style_id
                if style not in suite_scorebug.ALL_STYLE_IDS:
                    style = settings.style
            away = self.scorebug_away
            home = self.scorebug_home
            options = self.scorebug_preview_options
            if template is None:
                template = self.template_cache
        away_r, home_r = self._resolved_teams(teams, away, home)
        if preview is None:
            preview = self._preview_for(style, settings, teams, away_r, home_r)
        previewer = self._previewer_for(style, settings, teams, away_r, home_r, options, template)
        with c.lock:
            self.scorebug = settings
            self.scorebug_style_id = style
            self.scorebug_preview = preview
            self.scorebug_previewer = previewer
            self.template_cache = template
            if pack_fields:
                self.scorebug_pack_problem = pack_fields.get('problem', self.scorebug_pack_problem)
                self.scorebug_pack_note = pack_fields.get('note', self.scorebug_pack_note)
        if suite:
            c.changed('suite_scorebug', 'suite')
        else:
            c.changed('suite_scorebug')   # SuiteCtl.view reads no scorebug state; skip the game-folder walk

    def _scorebug_edit_refusal(self):
        with self.ctl.lock:
            style = self.scorebug_style_id
        if style not in suite_scorebug.STYLE_IDS:
            return self._refuse('Choose ESPN+ or NHL on Prime Video first to edit scorebug settings.')
        return None

    @_serial
    def scorebug_style(self, style):
        c = self.ctl
        try:
            sid = suite_scorebug.style_info(str(style or ''))['id']
        except SuiteError as err:
            return self._refuse(str(err))
        with c.lock:
            current = _clone_settings(self.scorebug)
            old = self.scorebug_style_id
        if old in suite_scorebug.STYLE_IDS and old != sid:
            try:
                suite_scorebug.save_settings(current)
            except (SuiteError, OSError) as err:
                return self._refuse(f'The scorebug settings could not be saved: {err}.')
        if sid in suite_scorebug.STYLE_IDS:
            try:
                settings = suite_scorebug.load_settings(sid)
            except SuiteError:
                settings = suite_scorebug.Settings(sid)
        else:
            settings = current
        self._set_pref('scorebug_style', sid, soon=True)
        template = self._template_for(sid, self._pref('style_dir', ''))
        self._scorebug_commit(settings, template=template, style=sid, suite=True)
        c.host.log(f'Scorebug style switched to {suite_scorebug.style_name(sid)}.')
        return None

    @_serial
    def scorebug_set(self, key, value):
        c = self.ctl
        refusal = self._scorebug_edit_refusal()
        if refusal is not None:
            return refusal
        with c.lock:
            current = _clone_settings(self.scorebug)
        if not isinstance(value, str):
            value = '' if value is None else str(value)
        current.set(str(key or ''), value)
        try:
            suite_scorebug.save_settings(current)
        except (SuiteError, OSError) as err:
            return self._refuse(f'The scorebug settings could not be saved: {err}.')
        self._scorebug_commit(current)
        return None

    @_serial
    def scorebug_reset(self):
        c = self.ctl
        refusal = self._scorebug_edit_refusal()
        if refusal is not None:
            return refusal
        with c.lock:
            current = _clone_settings(self.scorebug)
        current.reset()
        try:
            suite_scorebug.save_settings(current)
        except (SuiteError, OSError) as err:
            return self._refuse(f'The scorebug settings could not be saved: {err}.')
        self._scorebug_commit(current)
        c.say('Reset the scorebug settings to their defaults.', 'info')
        return None

    @_serial
    def scorebug_teams(self, away, home):
        c = self.ctl
        refusal = self._scorebug_edit_refusal()
        if refusal is not None:
            return refusal
        a = str(away or '').strip().upper()
        h = str(home or '').strip().upper()
        if not _ABBR_RE.match(a) or not _ABBR_RE.match(h):
            return self._refuse('That team code is not valid.')
        self._set_pref('scorebug_away', a, soon=True)
        self._set_pref('scorebug_home', h, soon=True)
        with c.lock:
            self.scorebug_away = a
            self.scorebug_home = h
            settings = self.scorebug
        self._scorebug_commit(settings)
        return None

    @_serial
    def scorebug_preview_set(self, key, value=None):
        c = self.ctl
        with c.lock:
            current = self.scorebug_preview_options
            settings = self.scorebug
        if isinstance(key, dict):
            new = suite_scorebug.normalise_preview_options(key, base=current)
        else:
            new = suite_scorebug.update_preview_option(current, str(key or ''), value)
            if new is None:
                return self._refuse('That preview option does not exist.')
        self._set_pref('scorebug_preview', suite_scorebug.preview_options_to_string(new), soon=True)
        with c.lock:
            self.scorebug_preview_options = new
        self._scorebug_commit(settings)
        return None

    @_serial
    def scorebug_colour(self, abbr, primary, secondary):
        c = self.ctl
        refusal = self._scorebug_edit_refusal()
        if refusal is not None:
            return refusal
        clean = ''.join(ch for ch in str(abbr or '').upper() if ch.isascii() and ch.isalnum())[:4]
        if not clean:
            return self._refuse('That team code is not valid.')
        ptext = '' if primary is None else str(primary).strip()
        stext = '' if secondary is None else str(secondary).strip()
        with c.lock:
            current = _clone_settings(self.scorebug)
        if not ptext:
            current.team_colour(clean, '', '')
        else:
            if not current.team_colour(clean, ptext, stext):
                return self._refuse('That is not a valid colour (use RRGGBB).')
        try:
            suite_scorebug.save_settings(current)
        except (SuiteError, OSError) as err:
            return self._refuse(f'The scorebug settings could not be saved: {err}.')
        self._scorebug_commit(current)
        return None

    def scorebug_pack_pick(self):
        c = self.ctl
        chosen = c.host.pick(False, '', ('Scorebug packs (*.nhl24bug)', 'All files (*.*)'))
        if chosen is None:
            return {'type': True}
        if not chosen:
            return {'cancelled': True}
        return self.scorebug_pack_import(chosen)

    def scorebug_pack_import(self, path):
        c = self.ctl
        path = _strip_path(path or '')
        if path and is_s_path(path):
            return self._refuse(MSG_S_DRIVE)
        refusal = self._scorebug_edit_refusal()
        if refusal is not None:
            return refusal
        if not path or not os.path.isfile(path):
            problem = MSG_PACK_READ
            with c.lock:
                self.scorebug_pack_problem = problem
                self.scorebug_pack_note = ''
            c.say(problem, 'bad')
            c.changed('suite_scorebug')
            return {'error': problem}
        try:
            if os.path.getsize(path) > suite_scorebug.PACK_READ_CAP:
                raise SuiteError('That scorebug pack is too large (32 MB at most).', 'pack_size')
            data = suite_scorebug.pack_read(path, filename=os.path.basename(path))
        except SuiteError as err:
            problem = str(err)
            with c.lock:
                self.scorebug_pack_problem = problem
                self.scorebug_pack_note = ''
            c.say(problem, 'bad')
            c.host.log('Scorebug pack import failed: ' + _sanitize_log_text(problem))
            c.changed('suite_scorebug')
            return {'error': problem}
        except OSError:
            problem = MSG_PACK_READ
            with c.lock:
                self.scorebug_pack_problem = problem
                self.scorebug_pack_note = ''
            c.say(problem, 'bad')
            c.changed('suite_scorebug')
            return {'error': problem}
        sid = data['style']
        settings = data['settings']
        try:
            suite_scorebug.save_settings(settings)
        except (SuiteError, OSError) as err:
            return self._refuse(f'The scorebug settings could not be saved: {err}.')
        self._set_pref('scorebug_style', sid)
        template = self._template_for(sid, self._pref('style_dir', ''))
        note = f"Imported {data['name']} ({suite_scorebug.style_name(sid)})."
        with c.lock:
            self.scorebug_pack_mods = list(data.get('mods') or [])
            self.scorebug_pack_name = str(data.get('name') or '')
            self.scorebug_pack_author = str(data.get('author') or '')
        self._scorebug_commit(settings, template=template, pack_fields={'problem': '', 'note': note},
                              style=sid, suite=True)
        c.host.log(f"Imported scorebug pack '{data['name']}' ({suite_scorebug.style_name(sid)}).")
        c.say(note, 'good')
        return None

    def scorebug_pack_export(self, folder=''):
        c = self.ctl
        folder = _strip_path(folder or '')
        if folder and is_s_path(folder):
            return self._refuse(MSG_S_DRIVE)
        refusal = self._scorebug_edit_refusal()
        if refusal is not None:
            return refusal
        if not folder:
            start = self._pref('pkg_output', '')
            if is_s_path(start):
                start = ''
            chosen = c.host.pick(True, start)
            if chosen is None:
                return {'type': True}
            if not chosen:
                return {'cancelled': True}
            folder = _strip_path(chosen)
            if is_s_path(folder):
                return self._refuse(MSG_S_DRIVE)
        folder = os.path.abspath(folder)
        if not os.path.isdir(folder):
            return self._refuse(MSG_FOLDER_MISSING)
        with c.lock:
            style = self.scorebug_style_id
            settings = _clone_settings(self.scorebug)
            teams = list(self.teams_cache or [])
            away = self.scorebug_away
            home = self.scorebug_home
            mods = list(self.scorebug_pack_mods or [])
            name = self.scorebug_pack_name or suite_scorebug.style_name(style)
            author = self.scorebug_pack_author or ''
        away_r, home_r = self._resolved_teams(teams, away, home)
        try:
            png = suite_scorebug.render_preview(style, settings, {'away': away_r, 'home': home_r,
                                                                   'list': teams})
            filename = suite_scorebug.default_export_name(style)
            target = os.path.join(folder, filename)
            suite_scorebug.pack_write(target, name, author, style, settings, preview_png=png, mods=mods)
        except SuiteError as err:
            return self._refuse(str(err))
        except OSError as err:
            return self._refuse(f'The scorebug pack could not be saved: {err}.')
        note = f'Saved {_app_rel(target)}.'
        with c.lock:
            self.scorebug_pack_problem = ''
            self.scorebug_pack_note = note
        c.host.log(f'Exported scorebug pack: {_app_rel(target)}')
        c.say(note, 'good')
        c.changed('suite_scorebug')
        return None

    def scorebug_apply(self):
        c = self.ctl
        with c.lock:
            style = self.scorebug_style_id
            root = (self.facts or {}).get('root', '')
        if not root:
            return self._refuse(suite_engine.MSG_NO_GAME)
        if suite_scorebug.is_default_style(style):
            ident = c.shell.ask(
                "Restore EA's default scorebug in the game?",
                [root,
                 "Both scoreclock movies are replaced with the original EA default scorebug Overtime saved before its first scorebug write.",
                 'The game must be closed.'],
                [('Restore EA default', 'apply', 'primary'), ('Cancel', 'cancel', 'plain')],
                {'apply': lambda: self._run_scorebug_apply(), 'go': lambda: self._run_scorebug_apply()}, tone='caution')
            return {'asked': ident}
        name = suite_scorebug.style_name(style)
        ident = c.shell.ask(
            f'Write the {name} scorebug into the game?',
            [root,
             'Both scoreclock movies are replaced. Overtime backs up the TOC files first and reads the result back.',
             'The game must be closed.'],
            [('Write to game', 'apply', 'primary'), ('Cancel', 'cancel', 'plain')],
            {'apply': lambda: self._run_scorebug_apply(), 'go': lambda: self._run_scorebug_apply()}, tone='caution')
        return {'asked': ident}

    def _run_scorebug_apply(self):
        c = self.ctl
        recheck = self._recheck_busy()
        if recheck:
            return recheck
        with c.lock:
            style = self.scorebug_style_id
            settings = _clone_settings(self.scorebug)
            style_dir = self._pref('style_dir', '')

        def work():
            root = self._current_root()
            self._ensure_oodle_job()
            cache_dir = paths.app_path(paths.CACHE, 'suite', 'index')
            idx = self._index_for_job(root)
            backups_dir = paths.app_path(paths.BACKUPS, 'suite')
            build_roots = [b.root for b in c.builds.all()]
            try:
                suite_scorebug.export_team_logos(root, idx, paths.app_path(paths.CACHE, 'suite', 'scorebug-logos'),
                                                 oodle=None, cancelled=self._stop.is_set)
            except Exception:  # noqa: BLE001
                pass
            legacy_cache = paths.app_path(paths.CACHE, 'suite', 'legacy')
            if suite_scorebug.is_default_style(style):
                result = suite_scorebug.restore_default(
                    root, idx, backups_dir=backups_dir, oodle=None, progress=progress,
                    cancelled=self._stop.is_set, legacy_cache_dir=legacy_cache,
                    build_roots=build_roots, cache_dir=cache_dir, known_index=self._known_index, follow=True)
                return {'result': result, 'source': {'source': 'default'}, 'style': style}
            src = suite_scorebug.source_style_movie(
                style, style_dir=style_dir or None, game_root=root, index=idx, oodle=None,
                cache_dir=paths.app_path('suite', 'scorebug'))
            if not src.get('ok'):
                raise SuiteError(src.get('problem') or suite_scorebug.STYLE_MOVIE_MISSING,
                                 'scorebug_movie')
            with open(src['path'], 'rb') as f:
                movie = f.read()
            result = suite_scorebug.apply(root, idx, style, settings, movie, backups_dir=backups_dir,
                                          oodle=None, progress=progress, cancelled=self._stop.is_set,
                                          legacy_cache_dir=legacy_cache,
                                          build_roots=build_roots, cache_dir=cache_dir, known_index=self._known_index, follow=True,
                                          mod=suite_keep.for_scorebug(style, settings, src.get('source'), movie))
            return {'result': result, 'source': src, 'style': style}

        def progress(text, done_n, total):
            try:
                ratio = (float(done_n) / float(total)) if total else -1
            except Exception:  # noqa: BLE001
                ratio = -1
            amount = f'{done_n} of {total}' if total else ''
            c.say(f'{text}...', 'info', ratio, amount)

        def done(result):
            res = result['result']
            src = result['source']
            template = self._template_for(style, style_dir)
            with c.lock:
                self.template_cache = template
            self._refresh_after_write()
            self._keep_followed(res)
            if suite_scorebug.is_default_style(style):
                if res.get('already_default') or res.get('noop'):
                    msg = res.get('message') or suite_scorebug.MSG_DEFAULT_ALREADY
                    c.host.log(f'Scorebug restore: {msg}')
                    c.say(msg, 'info')
                    self._remember_in_game('stock', '', 0, '', suite_scorebug.MSG_STOCK)
                    c.changed('suite', 'suite_scorebug', 'suite_mods')
                    return
                backup = res.get('backup') or _path_name(res.get('dir', ''))
                msg = suite_scorebug.MSG_DEFAULT_RESTORED + (f' Backup: {backup}.' if backup else '')
                c.host.log(f'Scorebug restored EA default; backup {backup}.')
                c.say(msg, 'good')
                self._remember_in_game('stock', '', 0, '', suite_scorebug.MSG_STOCK)
                c.changed('suite', 'suite_scorebug', 'suite_mods')
                return
            backup = res.get('backup') or _path_name(res.get('dir', ''))
            msg = (f'Wrote the {suite_scorebug.style_name(style)} scorebug into the game. '
                   f'Backup: {backup}.')
            settings_text = suite_scorebug.settings_string(settings)
            self._remember_in_game(
                'custom', style, settings.changed_count, settings_text,
                suite_scorebug.MSG_IN_GAME_KNOWN.format(name=suite_scorebug.style_name(style),
                                                          n=settings.changed_count))
            c.host.log(f"Scorebug applied ({res.get('bytes', 0)} bytes per movie), source {src.get('source', '')}; "
                       f"backup {backup}.")
            c.say(msg, 'good')
            c.changed('suite', 'suite_scorebug', 'suite_mods')

        def failed(message):
            c.host.log(_sanitize_log_text('Scorebug write failed: ' + str(message)))
            c.say(message, 'bad')
            c.changed('suite_scorebug')

        return self._job('apply', 'Writing the scorebug into the game…', work, done, failed)

    def _remember_in_game(self, state, style, changed, settings, text):
        with self.ctl.lock:
            self.in_game = {'state': state, 'style': style or '', 'changed': int(changed or 0),
                            'settings': settings or '', 'text': text or '', 'problem': '',
                            'checked': time.time(), 'current': True}          # this Overtime wrote it: the newest movie

    def forget_in_game(self):
        """A scorebug came out of the game files: which one is there now is not known until the page reads it."""
        with self.ctl.lock:
            self.in_game = dict(_EMPTY_IN_GAME)

    @staticmethod
    def _scorebug_matches_game(style, settings, in_game):
        if suite_scorebug.is_default_style(style):
            return (in_game or {}).get('state') == 'stock'
        if (in_game or {}).get('state') != 'custom' or (in_game or {}).get('style') != style:
            return False
        if (in_game or {}).get('current') is False:      # an older Overtime's movie: writing it again is a real change
            return False
        return suite_scorebug.settings_equal(style, settings, (in_game or {}).get('settings', ''))

    def scorebug_read(self):
        c = self.ctl
        with c.lock:
            root = (self.facts or {}).get('root', '')
            style = self.scorebug_style_id
            style_dir = self._pref('style_dir', '')
        if not root:
            return self._refuse(suite_engine.MSG_NO_GAME)

        def work():
            root_j = self._current_root()
            self._ensure_oodle_job()
            idx = self._index_for_job(root_j, progress=progress)
            legacy_cache = paths.app_path(paths.CACHE, 'suite', 'legacy')
            res = suite_scorebug.read_game(root_j, idx, styles=None, style_dir=style_dir or None,
                                           oodle=None, progress=progress, cancelled=self._stop.is_set,
                                           legacy_cache_dir=legacy_cache)
            # Warm the team-logo preview cache after the read finishes; Read itself must not wait for 32 textures.
            def warm_logos():
                try:
                    suite_scorebug.export_team_logos(
                        root_j, idx, paths.app_path(paths.CACHE, 'suite', 'scorebug-logos'), oodle=None)
                except Exception:  # noqa: BLE001
                    pass
            threading.Thread(target=warm_logos, daemon=True, name='scorebug-logos').start()
            return {'read': res, 'root': root_j}

        def progress(text, done_n, total):
            try:
                ratio = (float(done_n) / float(total)) if total else -1
            except Exception:  # noqa: BLE001
                ratio = -1
            amount = f'{done_n} of {total}' if total else ''
            c.say(f'{text}...', 'info', ratio, amount)

        def done(result):
            res = dict(result['read'] or {})
            with c.lock:
                self.in_game = {
                    'state': res.get('state', 'stock'),
                    'style': res.get('style', '') or '',
                    'changed': int(res.get('changed', 0) or 0),
                    'settings': res.get('settings', '') or '',
                    'text': res.get('text', '') or '',
                    'problem': '',
                    'checked': time.time(),
                    'current': res.get('current', True) is not False,
                }
            text = res.get('text') or 'Read the scorebug in the game files.'
            c.say(text, 'info')
            c.changed('suite_scorebug')

        def failed(message):
            with c.lock:
                current = dict(self.in_game or _EMPTY_IN_GAME)
                current['problem'] = str(message)
                self.in_game = current
            c.host.log(_sanitize_log_text('Scorebug read failed: ' + str(message)))
            c.say(message, 'bad')
            c.changed('suite_scorebug')

        return self._job('read', 'Reading the scorebug from the game…', work, done, failed)

    def scorebug_view(self):
        c = self.ctl
        with c.lock:
            style = self.scorebug_style_id
            settings = self.scorebug
            teams = list(self.teams_cache or [])
            away = self.scorebug_away
            home = self.scorebug_home
            in_game = dict(self.in_game or _EMPTY_IN_GAME)
            template = dict(self.template_cache or _EMPTY_TEMPLATE)
            preview = dict(self.scorebug_preview or _EMPTY_PREVIEW)
            preview_options = suite_scorebug.normalise_preview_options(self.scorebug_preview_options)
            previewer = dict(self.scorebug_previewer or _EMPTY_PREVIEWER)
            pack_problem = self.scorebug_pack_problem
            pack_note = self.scorebug_pack_note
            busy = bool(self.run or getattr(c, 'busy', None))
            shape_ok = bool((self.facts or {}).get('shape_ok'))
            write_problem = self.write_problem
        away_r, home_r = self._resolved_teams(teams, away, home)
        is_default = suite_scorebug.is_default_style(style)
        if is_default:
            groups = []
            string = ''
            listed = self._teams_with_overrides(teams, settings)
            colours = []
        else:
            groups = suite_scorebug.setting_groups(style, settings)
            string = suite_scorebug.settings_string(settings)
            listed = self._teams_with_overrides(teams, settings)
            colours = [{'abbr': row[0], 'primary': row[1], 'secondary': row[2]}
                       for row in (settings.team_colours or [])]
        already = self._scorebug_matches_game(style, settings, in_game)
        older = bool(not is_default and (in_game or {}).get('current') is False and (in_game or {}).get('style') == style
                     and suite_scorebug.settings_equal(style, settings, (in_game or {}).get('settings', '')))
        write_note = ''
        if already:
            write_note = ('EA default is already in the game.' if is_default
                          else 'Current selection is already in the game (most recent write to the game).')
        elif older:
            write_note = suite_scorebug.MSG_IN_GAME_OLDER
        can = {
            'apply': bool(shape_ok and not busy and not write_problem and not already
                          and (is_default or template.get('ok') or template.get('exists'))),
            'reset': bool(not is_default and not busy),
            'export': bool(not is_default and not busy),
            'import': bool(not is_default and not busy),
            'read': bool(shape_ok and not busy),
            'pick': bool(not is_default and not busy),
        }
        return {
            'style': style,
            'styles': [{'id': s['id'], 'name': s['name']} for s in suite_scorebug.styles()],
            'groups': groups, 'changed_count': 0 if is_default else settings.changed_count,
            'settings_string': string,
            'teams': {'away': away_r, 'home': home_r, 'list': listed},
            'colours': colours, 'in_game': in_game, 'template': template, 'preview': preview,
            'preview_options': preview_options, 'previewer': previewer,
            'pack': {'problem': pack_problem, 'note': pack_note},
            'can': can, 'write_note': write_note, 'busy': busy,
        }

    # ------------------------------------------------------------------------------------------------------------------
    # roster databases
    # ------------------------------------------------------------------------------------------------------------------
    @staticmethod
    def _db_query(working, meta, table_tag, text):
        tables = suite_t3db.tables_info(working, meta)
        table = None
        if table_tag:
            info = next((t for t in tables if t['tag'] == table_tag), None)
            if info is not None:
                fields = suite_t3db.field_info(working, table_tag, meta)
                short_fields = [{'name': f['name'], 'short': f['short'], 'type': f['type'],
                                 'offset': f['offset'], 'bits': f['bits'],
                                 'readonly': bool(f['readonly'])} for f in fields]
                rows = []
                filt = str(text or '').strip().lower()
                matched = 0
                used = int(info['used'])
                for idx in range(used):
                    try:
                        cells = [suite_t3db.get_cell(working, table_tag, idx, f['short'], meta)
                                 for f in fields]
                    except SuiteError:
                        cells = [''] * len(fields)
                    if filt and not any(filt in str(c).lower() for c in cells):
                        continue
                    matched += 1
                    if len(rows) < 200:
                        rows.append({'index': idx, 'cells': cells})
                table = {'tag': table_tag, 'name': info['name'], 'slots': int(info['slots']),
                         'used': used, 'fields': short_fields, 'rows': rows, 'total': used,
                         'shown': len(rows), 'filter': str(text or ''), 'page': 0}
        return tables, table

    def _db_build_state(self, kind, path='', db_name='', original=b'', working=b'', meta=None,
                        meta_path='', meta_problem='', table_tag='', filt='', error='', edits=0,
                        source_problem=''):
        meta = meta or {}
        working = bytes(working)
        original = bytes(original)
        tables, table = self._db_query(working, meta, table_tag, filt)
        if table_tag and table is None:
            table_tag = ''
        try:
            dirty_tables = codec.changed_tables(original, working) if working != original else []
        except Exception:  # noqa: BLE001
            dirty_tables = []
        near_full = any(t['slots'] == t['used'] for t in tables)
        if kind == 'file':
            label = os.path.basename(path)
        elif kind == 'game':
            label = db_name
        else:
            label = ''
        return {
            'kind': kind, 'path': os.path.abspath(path) if path else '', 'db': db_name,
            'label': label, 'original': original, 'working': working, 'meta': meta,
            'meta_path': meta_path, 'meta_problem': meta_problem, 'table_tag': table_tag,
            'filter': str(filt or ''), 'error': str(error or ''), 'edits': int(edits),
            'tables': tables, 'table': table, 'dirty_tables': dirty_tables, 'near_full': near_full,
            'source_problem': str(source_problem or ''),
        }

    def db_pick(self):
        c = self.ctl

        def action():
            recheck = self._recheck_busy()
            if recheck:
                return recheck
            chosen = c.host.pick(False, '', ('Roster databases (*.db)', 'All files (*.*)'))
            if chosen is None:
                return {'type': True}
            if not chosen:
                return {'cancelled': True}
            return self._start_db_open('file', chosen, '')

        return self._with_discard_confirm(action)

    def _db_refuse_source(self, msg):
        c = self.ctl
        with c.lock:
            db_source_problem = str(msg)
            self.db_source_problem = db_source_problem
        c.say(db_source_problem, 'caution')
        c.changed('suite_teams')
        return {'error': db_source_problem}

    def db_open(self, kind, path='', db='nhl_game'):
        c = self.ctl
        kind = str(kind or '')
        db = str(db or 'nhl_game')
        if kind == 'game':
            try:
                suite_t3db.validate_db_name(db)
            except SuiteError as err:
                return self._db_refuse_source(str(err))
            with c.lock:
                facts = dict(self.facts or {})
            if not facts.get('shape_ok'):
                return self._db_refuse_source(suite_engine.MSG_NO_GAME if not facts.get('root')
                                              else suite_engine.MSG_BAD_SHAPE)

            def action():
                recheck = self._recheck_busy()
                if recheck:
                    return recheck
                return self._start_db_open('game', '', db)

            return self._with_discard_confirm(action)
        if kind == 'file':
            path = _strip_path(path or '')
            if not path:
                return self._db_refuse_source(suite_t3db.MSG_FILE_MISSING.format(path=''))
            if is_s_path(path):
                return self._db_refuse_source(MSG_S_DRIVE)
            full_path = os.path.abspath(path) if os.path.isfile(path) else path
            if not os.path.isfile(full_path):
                return self._db_refuse_source(suite_t3db.MSG_FILE_MISSING.format(path=path))

            def action():
                recheck = self._recheck_busy()
                if recheck:
                    return recheck
                return self._start_db_open('file', full_path, '')

            return self._with_discard_confirm(action)
        return self._db_refuse_source('Open a game database or a .db file.')

    def _start_db_open(self, kind, path, db_name):
        c = self.ctl
        with c.lock:
            meta_pick = (self.db_meta or {}).get('picked_path', '')

        def work():
            root_j = ''
            if kind == 'game':
                root_j = self._current_root()
                self._ensure_oodle_job()
                idx = self._index_for_job(root_j, progress=progress)
                opened = suite_t3db.open_game_db(root_j, idx, db_name, oodle=None,
                                                 meta=meta_pick or None, progress=progress,
                                                 cancelled=self._stop.is_set)
                meta_path = opened.get('meta_path') or ''
                meta_problem = opened.get('meta_problem') or ''
                meta = opened.get('meta') or {}
                orig = bytes(opened['bytes'])
                working = bytes(orig)
                state = self._db_build_state('game', '', db_name, orig, working, meta, meta_path,
                                             meta_problem, edits=0)
            else:
                opened = suite_t3db.open_file_db(path, meta=meta_pick or None)
                meta_path = opened.get('meta_path') or ''
                meta_problem = opened.get('meta_problem') or ''
                meta = opened.get('meta') or {}
                orig = bytes(opened['bytes'])
                working = bytes(orig)
                state = self._db_build_state('file', path, '', orig, working, meta, meta_path,
                                             meta_problem, edits=0)
            return {'state': state}

        def progress(text, done_n, total):
            try:
                ratio = (float(done_n) / float(total)) if total else -1
            except Exception:  # noqa: BLE001
                ratio = -1
            amount = f'{done_n} of {total}' if total else ''
            c.say(f'{text}...', 'info', ratio, amount)

        def done(result):
            state = result['state']
            with c.lock:
                self.db = state
                if state.get('meta'):
                    self.db_meta = {'path': state.get('meta_path', ''), 'loaded': True, 'problem': '',
                                    'meta': state.get('meta') or {},
                                    'picked_path': meta_pick if state.get('meta_path') else
                                    (self.db_meta or {}).get('picked_path', '')}
                else:
                    meta_now = dict(self.db_meta or {'path': '', 'loaded': False, 'problem': '',
                                                     'meta': {}, 'picked_path': ''})
                    meta_now['path'] = state.get('meta_path', '') or meta_now.get('path', '')
                    meta_now['loaded'] = False
                    meta_now['problem'] = state.get('meta_problem', '') or meta_now.get('problem', '')
                    self.db_meta = meta_now
                self.db_source_problem = ''
            c.host.log(f"Opened database: {state.get('label', '')} ({len(state.get('tables') or [])} tables).")
            c.say(f"Opened {state.get('label', 'database')}.", 'good')
            c.changed('suite_teams')

        def failed(message):
            with c.lock:
                self.db_source_problem = str(message)
            c.host.log(_sanitize_log_text('Database open failed: ' + str(message)))
            c.say(message, 'bad')
            c.changed('suite_teams')

        return self._job('db', 'Reading the game database…', work, done, failed)

    def _with_discard_confirm(self, action):
        c = self.ctl
        with c.lock:
            db = self.db
            dirty = bool(db and db.get('working') != db.get('original'))
            n = (int((db or {}).get('edits', 0) or 0) or len((db or {}).get('dirty_tables') or [])) if db else 0
        if not dirty:
            return action()
        ident = c.shell.ask(
            'Your database edits are not saved',
            [f'{max(1, n)} unsaved edit(s).'],
            [('Discard and continue', 'discard', 'danger'), ('Cancel', 'cancel', 'plain')],
            {'discard': lambda: self._guarded(action), 'go': lambda: self._guarded(action)}, tone='caution')
        return {'asked': ident}

    def _guarded(self, action):
        recheck = self._recheck_busy()
        if recheck:
            return recheck
        return action()

    def db_close(self):
        c = self.ctl

        def action():
            recheck = self._recheck_busy()
            if recheck:
                return recheck
            with c.lock:
                self.db = None
                self.db_source_problem = ''
            c.changed('suite_teams')
            return None

        return self._with_discard_confirm(action)

    def db_pick_meta(self, path=''):
        c = self.ctl
        path = _strip_path(path or '')
        if path and is_s_path(path):
            return self._refuse(MSG_S_DRIVE)
        if not path:
            chosen = c.host.pick(False, '', ('nhl_game-meta.xml (*.xml)', 'All files (*.*)'))
            if chosen is None:
                return {'type': True}
            if not chosen:
                return {'cancelled': True}
            path = _strip_path(chosen)
            if is_s_path(path):
                return self._refuse(MSG_S_DRIVE)
        try:
            if os.path.isfile(path) and os.path.getsize(path) > suite_t3db.META_MAX:
                raise SuiteError(suite_t3db.MSG_META_LARGE, 'meta_size')
            found = suite_t3db.find_meta(picked=path, write_cache=True)
        except SuiteError as err:
            found = {'ok': False, 'problem': str(err), 'meta': {}, 'path': path}
        except OSError:
            found = {'ok': False, 'problem': suite_t3db.MSG_META_BAD, 'meta': {}, 'path': path}
        if not found.get('ok'):
            problem = found.get('problem') or suite_t3db.MSG_META_BAD
            with c.lock:
                meta_old = dict(self.db_meta or {'path': '', 'loaded': False, 'problem': '',
                                                 'meta': {}, 'picked_path': ''})
                db_snap = self.db
            meta_now = dict(meta_old)
            meta_now['path'] = path
            meta_now['loaded'] = False
            meta_now['problem'] = problem
            new_db = None
            if db_snap:
                try:
                    new_db = self._db_build_state(
                        db_snap['kind'], db_snap['path'], db_snap['db'], db_snap['original'],
                        db_snap['working'], {}, path, problem, db_snap.get('table_tag', ''),
                        db_snap.get('filter', ''), db_snap.get('error', ''),
                        db_snap.get('edits', 0))
                except Exception:  # noqa: BLE001
                    new_db = None
            with c.lock:
                self.db_meta = meta_now
                if new_db is not None:
                    self.db = new_db
            c.say(problem, 'bad')
            c.changed('suite_teams')
            return {'error': problem}
        meta = found.get('meta') or {}
        with c.lock:
            self.db_meta = {'path': found.get('path') or path, 'loaded': True, 'problem': '',
                            'meta': meta, 'picked_path': path}
            db = self.db
        if db:
            try:
                new_state = self._db_build_state(
                    db['kind'], db['path'], db['db'], db['original'], db['working'], meta,
                    found.get('path') or path, '', db.get('table_tag', ''), db.get('filter', ''),
                    db.get('error', ''), db.get('edits', 0))
            except Exception as err:  # noqa: BLE001
                return self._refuse(str(err))
            with c.lock:
                self.db = new_state
        c.host.log(f'Loaded meta XML: {_path_name(found.get("path") or path)}')
        c.say('Loaded the game database metadata.', 'good')
        c.changed('suite_teams')
        return None

    def db_table(self, tag):
        c = self.ctl
        tag = str(tag or '')
        with c.lock:
            db = self.db
        if not db:
            return self._refuse('Open a database to see its tables.')
        if not any(t['tag'] == tag for t in db.get('tables') or []):
            return self._refuse(suite_t3db.MSG_TABLE_MISSING.format(tag=tag))
        state = self._db_build_state(db['kind'], db['path'], db['db'], db['original'], db['working'],
                                     db.get('meta'), db.get('meta_path', ''),
                                     db.get('meta_problem', ''), tag, db.get('filter', ''),
                                     db.get('error', ''), db.get('edits', 0),
                                     db.get('source_problem', ''))
        with c.lock:
            self.db = state
        c.changed('suite_teams')
        return None

    def db_filter(self, text):
        c = self.ctl
        text = _clean_text(text, 256)
        with c.lock:
            db = self.db
        if not db:
            with c.lock:
                pass
            return None
        state = self._db_build_state(db['kind'], db['path'], db['db'], db['original'], db['working'],
                                     db.get('meta'), db.get('meta_path', ''),
                                     db.get('meta_problem', ''), db.get('table_tag', ''), text,
                                     db.get('error', ''), db.get('edits', 0),
                                     db.get('source_problem', ''))
        with c.lock:
            self.db = state
        c.changed('suite_teams')
        return None

    def db_set(self, row, field, value):
        c = self.ctl
        with c.lock:
            db = self.db
        if not db:
            return self._refuse('Open a database first.')
        tag = db.get('table_tag', '')
        if not tag:
            return self._refuse('Pick a table first.')
        try:
            row_i = int(row)
        except (TypeError, ValueError):
            return self._refuse('That row is not in use in table {}.'.format(tag))
        text = '' if value is None else str(value)
        try:
            buf = bytearray(db['working'])
            suite_t3db.set_cell(buf, tag, row_i, str(field or ''), text, meta=db.get('meta'))
            new_working = bytes(buf)
        except SuiteError as err:
            msg = str(err)
            state = dict(db)
            state['error'] = msg
            with c.lock:
                self.db = state
            c.say(msg, 'bad')
            c.changed('suite_teams')
            return {'error': msg}
        edits = int(db.get('edits', 0)) + (1 if new_working != db.get('working') else 0)
        state = self._db_build_state(db['kind'], db['path'], db['db'], db['original'], new_working,
                                     db.get('meta'), db.get('meta_path', ''),
                                     db.get('meta_problem', ''), tag, db.get('filter', ''), '',
                                     edits, db.get('source_problem', ''))
        with c.lock:
            self.db = state
        c.changed('suite_teams')
        return None

    def db_revert(self):
        c = self.ctl

        def action():
            recheck = self._recheck_busy()
            if recheck:
                return recheck
            with c.lock:
                db = self.db
            if not db:
                return None
            state = self._db_build_state(db['kind'], db['path'], db['db'], db['original'],
                                         db['original'], db.get('meta'), db.get('meta_path', ''),
                                         db.get('meta_problem', ''), db.get('table_tag', ''),
                                         db.get('filter', ''), '', 0, db.get('source_problem', ''))
            with c.lock:
                self.db = state
            c.say('Reverted the database edits.', 'info')
            c.changed('suite_teams')
            return None

        return self._with_discard_confirm(action)

    def db_save(self):
        c = self.ctl
        with c.lock:
            db = self.db
            facts = dict(self.facts or {})
        if not db:
            return self._refuse('Open a database first.')
        if db.get('working') == db.get('original'):
            return self._refuse(suite_t3db.MSG_NO_CHANGE)
        dirty = list(db.get('dirty_tables') or [])
        n = max(1, int(db.get('edits', 0) or 0))
        tables_text = ', '.join(dirty) if dirty else 'the database'
        kind = db['kind']
        if kind == 'game':
            if not facts.get('shape_ok'):
                return self._refuse(suite_engine.MSG_NO_GAME if not facts.get('root')
                                    else suite_engine.MSG_BAD_SHAPE)
            title = f"Write the edits into the game's {db['db']} database?"
            lines = [f'{n} cell(s) changed in {tables_text}.',
                     'Overtime backs up the TOC files first and reads the result back.',
                     'The game must be closed.']
            buttons = [('Save to game', 'go', 'primary'), ('Cancel', 'cancel', 'plain')]
            tone = 'caution'
        else:
            filename = os.path.basename(db['path'])
            title = f'Save the edits to {filename}?'
            lines = [f'The original is kept once as {filename}.ot24-original.']
            buttons = [('Save', 'go', 'primary'), ('Cancel', 'cancel', 'plain')]
            tone = ''
        ident = c.shell.ask(title, lines, buttons, {'go': lambda: self._run_db_save(), 'save': lambda: self._run_db_save()}, tone=tone)
        return {'asked': ident}

    def _run_db_save(self):
        c = self.ctl
        recheck = self._recheck_busy()
        if recheck:
            return recheck
        with c.lock:
            db = dict(self.db or {})
        if not db:
            return self._refuse('Open a database first.')

        def work():
            kind = db['kind']
            original = db['original']
            working = db['working']
            meta = db.get('meta') or {}
            saved_bytes, touched = suite_t3db.save_db(bytearray(working), original)
            if kind == 'file':
                res = suite_t3db.save_file_db(db['path'], bytearray(working), original, meta=meta)
                return {'result': res, 'saved': saved_bytes, 'touched': touched, 'kind': kind}
            root = self._current_root()
            self._ensure_oodle_job()
            idx = self._index_for_job(root, progress=progress)
            backups_dir = paths.app_path(paths.BACKUPS, 'suite')
            cache_dir = paths.app_path(paths.CACHE, 'suite', 'index')
            build_roots = [b.root for b in c.builds.all()]
            res = suite_t3db.save_game_db(root, idx, working, original, db['db'],
                                          backups_dir=backups_dir, oodle=None, progress=progress,
                                          cancelled=self._stop.is_set, cache_dir=cache_dir,
                                          build_roots=build_roots, known_index=self._known_index, follow=True)
            return {'result': res, 'saved': saved_bytes, 'touched': touched, 'kind': kind}

        def progress(text, done_n, total):
            try:
                ratio = (float(done_n) / float(total)) if total else -1
            except Exception:  # noqa: BLE001
                ratio = -1
            amount = f'{done_n} of {total}' if total else ''
            c.say(f'{text}...', 'info', ratio, amount)

        def done(result):
            saved = result['saved']
            touched = result.get('touched') or []
            with c.lock:
                current = dict(self.db or db)
            new_state = self._db_build_state(
                current['kind'], current['path'], current['db'], saved, saved,
                current.get('meta'), current.get('meta_path', ''),
                current.get('meta_problem', ''), current.get('table_tag', ''),
                current.get('filter', ''), '', 0, current.get('source_problem', ''))
            with c.lock:
                self.db = new_state
            if result['kind'] == 'game':
                self._refresh_after_write()
                self._keep_followed(result.get('result') or {})
                backup = _path_name((result.get('result') or {}).get('dir', ''))
                c.host.log(f"Database saved to game ({len(touched)} table(s)); backup {backup}.")
                c.changed('suite', 'suite_teams', 'suite_mods')
            else:
                c.host.log(f"Database saved: {_path_name(db.get('path', ''))} ({len(touched)} table(s)).")
                c.changed('suite_teams')
            c.say('Saved the database edits.', 'good')

        def failed(message):
            with c.lock:
                current = dict(self.db or db)
                current['error'] = str(message)
                self.db = current
            c.host.log(_sanitize_log_text('Database save failed: ' + str(message)))
            c.say(message, 'bad')
            c.changed('suite_teams')

        return self._job('db', 'Saving the database…', work, done, failed)

    def db_export_csv(self, folder=''):
        c = self.ctl
        folder = _strip_path(folder or '')
        if folder and is_s_path(folder):
            return self._refuse(MSG_S_DRIVE)
        if not folder:
            start = self._pref('pkg_output', '')
            if is_s_path(start):
                start = ''
            chosen = c.host.pick(True, start)
            if chosen is None:
                return {'type': True}
            if not chosen:
                return {'cancelled': True}
            folder = _strip_path(chosen)
            if is_s_path(folder):
                return self._refuse(MSG_S_DRIVE)
        with c.lock:
            db = self.db
        if not db:
            return self._refuse('Open a database first.')
        folder = os.path.abspath(folder)
        if not os.path.isdir(folder):
            return self._refuse(MSG_FOLDER_MISSING)

        def work():
            res = suite_t3db.dump_csv(db['working'], folder, meta=db.get('meta'), progress=progress,
                                      cancelled=self._stop.is_set)
            return res

        def progress(text, done_n, total):
            try:
                ratio = (float(done_n) / float(total)) if total else -1
            except Exception:  # noqa: BLE001
                ratio = -1
            amount = f'{done_n} of {total}' if total else ''
            c.say(f'{text}...', 'info', ratio, amount)

        def done(res):
            safe_folder = _app_rel(folder)
            c.host.log(f"Exported database CSVs to {safe_folder} ({len(res.get('files') or [])} files).")
            c.say(f"Saved {len(res.get('files') or [])} CSV files to {safe_folder}.", 'good')

        def failed(message):
            c.host.log(_sanitize_log_text('CSV export failed: ' + str(message)))
            c.say(message, 'bad')

        return self._job('export', 'Exporting the database to CSV…', work, done, failed)

    def db_import_csv(self, folder=''):
        c = self.ctl
        folder = _strip_path(folder or '')
        if folder and is_s_path(folder):
            return self._refuse(MSG_S_DRIVE)
        if not folder:
            start = self._pref('pkg_output', '')
            if is_s_path(start):
                start = ''
            chosen = c.host.pick(True, start)
            if chosen is None:
                return {'type': True}
            if not chosen:
                return {'cancelled': True}
            folder = _strip_path(chosen)
            if is_s_path(folder):
                return self._refuse(MSG_S_DRIVE)
        with c.lock:
            db = self.db
        if not db:
            return self._refuse('Open a database first.')
        folder = os.path.abspath(folder)
        if not os.path.isdir(folder):
            return self._refuse(MSG_FOLDER_MISSING)
        ident = c.shell.ask(
            'Import the CSV folder into this editing session?',
            ['The tables in the folder replace the rows in the editor. Nothing is saved until you press Save.'],
            [('Import', 'import', 'primary'), ('Cancel', 'cancel', 'plain')],
            {'import': lambda: self._run_db_import(folder), 'go': lambda: self._run_db_import(folder)})
        return {'asked': ident}

    def _run_db_import(self, folder):
        c = self.ctl
        recheck = self._recheck_busy()
        if recheck:
            return recheck
        with c.lock:
            db = dict(self.db or {})
        if not db:
            return self._refuse('Open a database first.')

        def work():
            buf = bytearray(db['working'])
            changed = suite_t3db.import_csv(buf, db['original'], folder, meta=db.get('meta'))
            new_working = bytes(buf)
            edits = int(db.get('edits', 0)) + int(changed or 0)
            state = self._db_build_state(db['kind'], db['path'], db['db'], db['original'],
                                         new_working, db.get('meta'), db.get('meta_path', ''),
                                         db.get('meta_problem', ''), db.get('table_tag', ''),
                                         db.get('filter', ''), '', edits,
                                         db.get('source_problem', ''))
            return {'state': state, 'changed': int(changed or 0)}

        def done(result):
            with c.lock:
                self.db = result['state']
            c.host.log(f"Imported database CSVs from {_app_rel(folder)}: {result['changed']} cell(s) changed.")
            c.say(f"Imported {result['changed']} cell(s) into the editor. Nothing is saved yet.", 'good')
            c.changed('suite_teams')

        def failed(message):
            with c.lock:
                current = dict(self.db or db)
                current['error'] = str(message)
                self.db = current
            c.host.log(_sanitize_log_text('CSV import failed: ' + str(message)))
            c.say(message, 'bad')
            c.changed('suite_teams')

        return self._job('db', 'Importing the CSV folder…', work, done, failed)

    def db_copy_five(self):
        c = self.ctl
        with c.lock:
            db = self.db
            facts = dict(self.facts or {})
        if not db:
            return self._refuse('Open a database first.')
        if not suite_t3db.can_copy_five(db.get('kind', ''), db.get('db', '')):
            return self._refuse(suite_t3db.MSG_COPY_FIVE)
        if not facts.get('shape_ok'):
            return self._refuse(suite_engine.MSG_NO_GAME if not facts.get('root')
                                else suite_engine.MSG_BAD_SHAPE)
        try:
            stats = suite_t3db._copy_stats(db['working'], db.get('meta'))
        except Exception:  # noqa: BLE001
            stats = {suite_t3db.ROSTER_TABLES[0]: 0, suite_t3db.ROSTER_TABLES[1]: 0}
        n = int(stats.get(suite_t3db.ROSTER_TABLES[0], 0))
        m = int(stats.get(suite_t3db.ROSTER_TABLES[1], 0))
        ident = c.shell.ask(
            'Copy the roster tables into the other four databases?',
            [f'{n} record(s) of exhibitionplayerbiotable and {m} of exhibitionteams are copied from nhl_game.',
             "The other four databases' roster rows are replaced."],
            [('Copy', 'copy', 'primary'), ('Cancel', 'cancel', 'plain')],
            {'copy': lambda: self._run_db_copy_five(), 'go': lambda: self._run_db_copy_five()}, tone='caution')
        return {'asked': ident}

    def _run_db_copy_five(self):
        c = self.ctl
        recheck = self._recheck_busy()
        if recheck:
            return recheck
        with c.lock:
            db = dict(self.db or {})
        if not db:
            return self._refuse('Open a database first.')

        def work():
            root = self._current_root()
            self._ensure_oodle_job()
            idx = self._index_for_job(root, progress=progress)
            backups_dir = paths.app_path(paths.BACKUPS, 'suite')
            cache_dir = paths.app_path(paths.CACHE, 'suite', 'index')
            build_roots = [b.root for b in c.builds.all()]
            saved_main, touched = suite_t3db.save_db(bytearray(db['working']), db['original'])
            res = suite_t3db.copy_five(root, idx, db['working'], db['original'], 'nhl_game',
                                       source_kind=db['kind'], backups_dir=backups_dir, oodle=None,
                                       progress=progress, cancelled=self._stop.is_set,
                                       meta=db.get('meta'), cache_dir=cache_dir,
                                       build_roots=build_roots, known_index=self._known_index, follow=True)
            return {'result': res, 'saved': saved_main, 'touched': touched}

        def progress(text, done_n, total):
            try:
                ratio = (float(done_n) / float(total)) if total else -1
            except Exception:  # noqa: BLE001
                ratio = -1
            amount = f'{done_n} of {total}' if total else ''
            c.say(f'{text}...', 'info', ratio, amount)

        def done(result):
            res = result.get('result') or {}
            saved = result['saved']
            if res.get('noop') or not res.get('changed'):
                self._refresh_backups()
                c.say(suite_t3db.MSG_NO_CHANGE, 'info')
                c.changed('suite', 'suite_teams', 'suite_mods')
                return
            with c.lock:
                current = dict(self.db or db)
            new_state = self._db_build_state(
                current['kind'], current['path'], current['db'], saved, saved,
                current.get('meta'), current.get('meta_path', ''),
                current.get('meta_problem', ''), current.get('table_tag', ''),
                current.get('filter', ''), '', 0, current.get('source_problem', ''))
            with c.lock:
                self.db = new_state
            self._refresh_after_write()
            self._keep_followed(res)
            backup = _path_name(res.get('dir', ''))
            c.host.log(f"Copied roster tables into the other four databases; backup {backup}.")
            c.say('Copied the roster tables into the other four databases.', 'good')
            c.changed('suite', 'suite_teams', 'suite_mods')

        def failed(message):
            with c.lock:
                current = dict(self.db or db)
                current['error'] = str(message)
                self.db = current
            c.host.log(_sanitize_log_text('Copy roster tables failed: ' + str(message)))
            c.say(message, 'bad')
            c.changed('suite_teams')

        return self._job('db', 'Copying the roster tables…', work, done, failed)

    def teams_view(self):
        c = self.ctl
        with c.lock:
            db = self.db
            meta_state = dict(self.db_meta or {'path': '', 'loaded': False, 'problem': ''})
            busy = bool(self.run or getattr(c, 'busy', None))
            facts = dict(self.facts or {})
            write_problem = self.write_problem
            db_source_problem = self.db_source_problem
        shape_ok = bool(facts.get('shape_ok'))
        if db:
            source = {'kind': db.get('kind', 'none'), 'path': db.get('path', ''),
                      'label': db.get('label', ''), 'db': db.get('db', ''),
                      'problem': db.get('source_problem', '') or db_source_problem}
            tables = [dict(t) for t in (db.get('tables') or [])]
            table_src = db.get('table')
            table = None
            if table_src:
                table = {'tag': table_src.get('tag', ''), 'name': table_src.get('name', ''),
                         'slots': table_src.get('slots', 0), 'used': table_src.get('used', 0),
                         'fields': [dict(f) for f in (table_src.get('fields') or [])],
                         'rows': [{'index': r.get('index', 0), 'cells': list(r.get('cells') or [])}
                                  for r in (table_src.get('rows') or [])],
                         'total': table_src.get('total', 0), 'shown': table_src.get('shown', 0),
                         'filter': table_src.get('filter', ''), 'page': table_src.get('page', 0)}
            dirty = db.get('working') != db.get('original')
            dirty_tables = list(db.get('dirty_tables') or [])
            error = db.get('error', '')
            near_full = bool(db.get('near_full'))
            kind = db.get('kind', '')
            db_name = db.get('db', '')
        else:
            source = {'kind': 'none', 'path': '', 'label': '', 'db': '',
                      'problem': db_source_problem}
            tables, table = [], None
            dirty, dirty_tables, error, near_full, kind, db_name = False, [], '', False, '', ''
        meta = {'path': meta_state.get('path', ''),
                'loaded': bool(meta_state.get('loaded')),
                'problem': meta_state.get('problem', '')}
        can = {
            'pick': not busy,
            'open_game': bool(shape_ok and not busy),
            'close': bool(db is not None and not busy),
            'save': bool(db is not None and dirty and not busy
                         and (kind == 'file' or not write_problem)),
            'export': bool(db is not None and not busy),
            'import': bool(db is not None and not busy),
            'copy_five': bool(db is not None and suite_t3db.can_copy_five(kind, db_name) and not busy),
            'revert': bool(db is not None and dirty and not busy),
            'meta': not busy,
        }
        return {'source': source, 'meta': meta, 'tables': tables, 'table': table,
                'dirty': bool(dirty), 'dirty_tables': dirty_tables, 'error': error,
                'near_full': bool(near_full), 'can': can, 'busy': busy}

    # ------------------------------------------------------------------------------------------------------------------
    # mod list and restore
    # ------------------------------------------------------------------------------------------------------------------
    def mods_view(self):
        c = self.ctl
        with c.lock:
            mods = list(self.mods_cache or [])
            undo_info = dict(self.undo_info or {'entries': [], 'problem': ''})
            scan = dict(self.backups_cache or {'entries': [], 'problem': ''})
            facts = dict(self.facts or {})
            write_problem = self.write_problem
            mods_problem = self.mods_problem
            busy = bool(self.run or getattr(c, 'busy', None))
            backups_dir = self.backups_dir
            mods_tab = any(getattr(p, 'TAB', None) == 'mods' for p in getattr(c, 'parts', {}).values())
        root = facts.get('root', '')
        shape_ok = bool(facts.get('shape_ok'))
        undo_entries = list(undo_info.get('entries') or [])
        undo_problem = str(undo_info.get('problem') or '')
        entries = list(scan.get('entries') or [])
        orphans = [e for e in entries if e.get('orphan')]
        has_orphan = bool(orphans)
        items_mods = [{'name': m.get('name', ''), 'kind': m.get('kind', ''),
                       'comment': m.get('comment', ''), 'saved': m.get('saved', ''),
                       'replacements': len(m.get('replacements') or []),
                       'legacy': len(m.get('legacy') or []),
                       'missing': list(m.get('missing') or [])} for m in mods]
        undo_list = []
        seen = set()
        for entry in reversed(undo_entries):
            d = os.path.normcase(os.path.abspath(str(entry.get('dir', ''))))
            seen.add(d)
            undo_list.append({'dir': entry.get('dir', ''), 'when': entry.get('when', 0.0),
                              'kind': entry.get('kind', ''), 'note': entry.get('note', ''),
                              'orphan': False})
        for entry in entries:
            if not entry.get('orphan'):
                continue
            d = os.path.normcase(os.path.abspath(str(entry.get('dir', ''))))
            if d in seen:
                continue
            seen.add(d)
            undo_list.append({'dir': entry.get('dir', ''), 'when': entry.get('when', 0.0),
                              'kind': entry.get('kind', ''), 'note': entry.get('note', ''),
                              'orphan': True})
        undo_list.sort(key=lambda e: (float(e.get('when') or 0.0),
                                      os.path.basename(str(e.get('dir', '')))), reverse=True)
        if not root or not shape_ok or undo_problem:
            state = 'unknown'
        elif has_orphan:
            state = 'interrupted'
        elif write_problem:
            state = 'blocked'
        elif undo_entries:
            state = 'changed'
        else:
            state = 'stock'
        problem = ''
        if state == 'blocked':
            problem = write_problem
        elif state == 'unknown':
            if undo_problem:
                problem = (f"Overtime's backup for this change is missing or damaged ({undo_problem}). "
                           f"Nothing was changed.")
            else:
                problem = mods_problem
        else:
            problem = mods_problem
        can = {
            'apply': bool(state in ('stock', 'changed') and root and shape_ok and not busy
                          and items_mods and not mods_problem
                          and any(m.get('replacements') for m in mods)
                          and not any(m.get('missing') for m in mods)),
            'undo': bool(root and shape_ok and not busy and not write_problem and not undo_problem
                         and (undo_entries or has_orphan)),
            'restore': bool(root and shape_ok and not busy and not write_problem and not undo_problem
                            and (undo_entries or has_orphan)),
            'delete': bool(items_mods and not busy),
        }
        mods_installed = bool(facts.get('mods_installed') or facts.get('mods_state'))
        mods_note = facts.get('mods_note') or (suite_engine.MSG_MODS_LAYERED if mods_installed else '')
        return {'mods': items_mods, 'undo': undo_list, 'backups': backups_dir, 'state': state,
                'problem': problem, 'can': can, 'busy': busy, 'mods_tab': bool(mods_tab),
                'mods_installed': mods_installed, 'mods_note': mods_note,
                'changes': c.parts['changes'].rows(root, undo_entries) if 'changes' in getattr(c, 'parts', {}) else []}

    def mods_apply(self):
        c = self.ctl
        with c.lock:
            mods = list(self.mods_cache or [])
            facts = dict(self.facts or {})
            mods_problem = self.mods_problem
        if mods_problem:
            return self._refuse(mods_problem)
        if not mods:
            return self._refuse(suite_modlib.MSG_EMPTY_PLAN)
        root = facts.get('root', '')
        if not root:
            return self._refuse(suite_engine.MSG_NO_GAME)
        if not facts.get('shape_ok'):
            return self._refuse(suite_engine.MSG_BAD_SHAPE)
        total = sum(len(m.get('replacements') or []) for m in mods)
        if total == 0:
            return self._refuse(suite_modlib.MSG_EMPTY_PLAN)
        ident = c.shell.ask(
            f'Apply {total} replacement(s) to the game?',
            [root,
             "Overtime backs up the game's TOC files first. Undo puts them back.",
             'The game must be closed.'],
            [('Apply', 'apply', 'primary'), ('Cancel', 'cancel', 'plain')],
            {'apply': lambda: self._run_mods_apply(), 'go': lambda: self._run_mods_apply()}, tone='caution')
        return {'asked': ident}

    def _run_mods_apply(self):
        c = self.ctl
        recheck = self._recheck_busy()
        if recheck:
            return recheck

        def work():
            root = self._current_root()
            self._ensure_oodle_job()
            mods = suite_modlib.list_mods()
            if not mods:
                raise SuiteError(suite_modlib.MSG_EMPTY_PLAN, 'empty_plan')
            # Validate the mod list first and count the deduped replacements for the undo note.
            pre = suite_modlib.plan_apply(mods, root, {}, oodle=None)
            n = len(pre.get('replacements') or [])
            backups_dir = paths.app_path(paths.BACKUPS, 'suite')
            cache_dir = paths.app_path(paths.CACHE, 'suite', 'index')
            build_roots = [b.root for b in c.builds.all()]
            recipe = suite_keep.for_textures(pre.get('replacements') or [])

            def planner(ctx):
                plan = suite_modlib.plan_apply(mods, root, ctx.get('index'), oodle=None)
                out = suite_texture.plan_textures(root, ctx.get('index'), plan['replacements'],
                                                  oodle=None, progress=progress,
                                                  cancelled=self._stop.is_set)
                suite_keep.note_same(recipe, out)
                return out

            result = suite_engine.write_transaction(
                root, backups_dir, 'textures', f'Apply {n} replacement(s)', planner, oodle=None,
                build_roots=build_roots, cache_dir=cache_dir, progress=progress,
                cancelled=self._stop.is_set, known_index=self._known_index, follow=True,
                mod=recipe)
            return {'result': result, 'n': n, 'm': len(mods)}

        def progress(text, done_n, total):
            try:
                ratio = (float(done_n) / float(total)) if total else -1
            except Exception:  # noqa: BLE001
                ratio = -1
            amount = f'{done_n} of {total}' if total else ''
            c.say(f'{text}...', 'info', ratio, amount)

        def done(result):
            res = result['result']
            if res.get('noop') or not res.get('changed'):
                c.say(suite_modlib.MSG_EMPTY_PLAN, 'info')
                self._refresh_backups()
                c.changed('suite', 'suite_mods')
                return
            self._refresh_after_write()
            self._keep_followed(res)
            backup = res.get('backup') or _path_name(res.get('dir', ''))
            msg = (f"Applied {result['n']} replacement(s) from {result['m']} mod(s). "
                   f"Backup: {backup}.")
            c.host.log(f"Applied {result['n']} replacement(s) from {result['m']} mod(s). Backup: {backup}")
            c.say(msg, 'good')
            c.changed('suite', 'suite_mods', 'suite_textures')

        def failed(message):
            self._refresh_backups()
            c.host.log(_sanitize_log_text('Mod list apply failed: ' + str(message)))
            c.say(message, 'bad')
            c.changed('suite', 'suite_mods')

        return self._job('apply', 'Applying the mod list…', work, done, failed)

    def _newest_undo_note(self):
        with self.ctl.lock:
            undo_entries = list((self.undo_info or {}).get('entries') or [])
            scan_entries = list((self.backups_cache or {}).get('entries') or [])
            undo_problem = str((self.undo_info or {}).get('problem') or '')
        orphans = [e for e in scan_entries if e.get('orphan')]
        if orphans:
            orphans.sort(key=lambda e: (float(e.get('when') or 0.0),
                                        os.path.basename(str(e.get('dir', '')))), reverse=True)
            return str(orphans[0].get('note') or 'the unfinished change'), True, undo_problem, bool(undo_entries or orphans)
        if undo_entries:
            return str(undo_entries[-1].get('note') or 'the last change'), False, undo_problem, True
        return '', False, undo_problem, False

    def mods_undo(self):
        c = self.ctl
        with c.lock:
            root = (self.facts or {}).get('root', '')
            shape_ok = bool((self.facts or {}).get('shape_ok'))
        if not root or not shape_ok:
            return self._refuse(suite_engine.MSG_NO_GAME if not root else suite_engine.MSG_BAD_SHAPE)
        note, has_orphan, undo_problem, anything = self._newest_undo_note()
        if not anything and not undo_problem:
            return self._refuse(suite_engine.MSG_NOTHING_UNDO)
        if not note:
            note = 'the last change'
        ident = c.shell.ask(
            'Undo the last change to the game?',
            [note, 'The game returns to how it was before that change.'],
            [('Undo', 'undo', 'primary'), ('Cancel', 'cancel', 'plain')],
            {'undo': lambda: self._run_mods_undo(), 'go': lambda: self._run_mods_undo()}, tone='caution')
        return {'asked': ident}

    def _run_mods_undo(self):
        c = self.ctl
        recheck = self._recheck_busy()
        if recheck:
            return recheck

        def work():
            root = self._current_root()
            self._ensure_oodle_job()
            backups_dir = paths.app_path(paths.BACKUPS, 'suite')
            cache_dir = paths.app_path(paths.CACHE, 'suite', 'index')
            build_roots = [b.root for b in c.builds.all()]
            res = suite_engine.undo_last(root, backups_dir, cache_dir=cache_dir,
                                         progress=progress, cancelled=self._stop.is_set,
                                         build_roots=build_roots)
            return res

        def progress(text, done_n, total):
            try:
                ratio = (float(done_n) / float(total)) if total else -1
            except Exception:  # noqa: BLE001
                ratio = -1
            amount = f'{done_n} of {total}' if total else ''
            c.say(f'{text}...', 'info', ratio, amount)

        def done(result):
            if result.get('kind') in ('scorebug', suite_keep.RESTORED):     # taking a Restore back can bring a scorebug back
                self.forget_in_game()
            self._refresh_after_write()
            msg = result.get('message') or 'Undid the last change.'
            backup = _path_name(result.get('dir', ''))
            c.host.log(f"Undo: {msg} Backup: {backup}")
            c.say(msg, 'good')
            c.changed('suite', 'suite_mods', 'suite_textures', 'suite_scorebug')

        def failed(message):
            self._refresh_backups()
            c.host.log(_sanitize_log_text('Undo failed: ' + str(message)))
            c.say(message, 'bad')
            c.changed('suite', 'suite_mods')

        return self._job('undo', 'Undoing the last change…', work, done, failed)

    def mods_restore_stock(self):
        c = self.ctl
        with c.lock:
            root = (self.facts or {}).get('root', '')
            shape_ok = bool((self.facts or {}).get('shape_ok'))
        if not root or not shape_ok:
            return self._refuse(suite_engine.MSG_NO_GAME if not root else suite_engine.MSG_BAD_SHAPE)
        note, has_orphan, undo_problem, anything = self._newest_undo_note()
        if not anything and not undo_problem:
            return self._refuse(suite_engine.MSG_NOTHING_UNDO)
        ident = c.shell.ask(
            'Restore the stock game files?',
            ["Overtime puts the game's TOC files and CAS lengths back to before it changed them.",
             'Every Overtime change to this game folder is undone. The backups are kept.'],
            [('Restore stock', 'restore', 'danger'), ('Cancel', 'cancel', 'plain')],
            {'restore': lambda: self._run_mods_restore(False), 'go': lambda: self._run_mods_restore(False)}, tone='danger')
        return {'asked': ident}

    def _run_mods_restore(self, override):
        c = self.ctl
        recheck = self._recheck_busy()
        if recheck:
            return recheck

        def work():
            root = self._current_root()
            self._ensure_oodle_job()
            backups_dir = paths.app_path(paths.BACKUPS, 'suite')
            cache_dir = paths.app_path(paths.CACHE, 'suite', 'index')
            build_roots = [b.root for b in c.builds.all()]
            try:
                res = suite_engine.restore_stock(root, backups_dir, override=bool(override),
                                                 cache_dir=cache_dir, progress=progress,
                                                 cancelled=self._stop.is_set,
                                                 build_roots=build_roots)
                return {'ok': True, 'result': res, 'override': bool(override)}
            except RestoreConflict as exc:
                return {'conflict': list(exc.changed or []), 'message': str(exc)}

        def progress(text, done_n, total):
            try:
                ratio = (float(done_n) / float(total)) if total else -1
            except Exception:  # noqa: BLE001
                ratio = -1
            amount = f'{done_n} of {total}' if total else ''
            c.say(f'{text}...', 'info', ratio, amount)

        def done(result):
            if result.get('conflict') is not None:
                changed = list(result.get('conflict') or [])
                lines = [', '.join(changed) if changed else 'The game files changed.',
                         'Putting the stock files back anyway discards those changes. Revert the other '
                         'change first if you want to keep it.']
                c.host.log('Restore stock conflict: ' + (', '.join(changed) or 'changed files'))
                c.shell.ask(
                    "The game files changed since Overtime's change",
                    lines,
                    [('Restore anyway', 'restore', 'danger'), ('Cancel', 'cancel', 'plain')],
                    {'restore': lambda: self._run_mods_restore(True), 'go': lambda: self._run_mods_restore(True)}, tone='danger')
                self._refresh_backups()
                c.changed('suite', 'suite_mods')
                return
            res = result.get('result') or {}
            self.forget_in_game()
            self._refresh_after_write()
            msg = res.get('message') or 'Put the stock game files back.'
            c.host.log(f'Restore stock: {msg}')
            c.say(msg, 'good')
            c.changed('suite', 'suite_mods', 'suite_textures', 'suite_scorebug')

        def failed(message):
            self._refresh_backups()
            c.host.log(_sanitize_log_text('Restore stock failed: ' + str(message)))
            c.say(message, 'bad')
            c.changed('suite', 'suite_mods')

        return self._job('restore', 'Putting the stock game files back…', work, done, failed)

    def mods_delete(self, name):
        c = self.ctl
        name = str(name or '')
        ident = c.shell.ask(
            f"Delete the mod '{name}'?",
            ['It is removed from the mod list. Nothing in the game changes.'],
            [('Delete', 'delete', 'danger'), ('Cancel', 'cancel', 'plain')],
            {'delete': lambda: self._do_mods_delete(name), 'go': lambda: self._do_mods_delete(name)}, tone='danger')
        return {'asked': ident}

    def _do_mods_delete(self, name):
        c = self.ctl
        recheck = self._recheck_busy()
        if recheck:
            return recheck
        try:
            res = suite_modlib.delete_mod(name)
        except SuiteError as err:
            c.say(str(err), 'bad')
            return {'error': str(err)}
        except OSError as err:
            msg = f'The mod file could not be deleted: {err}.'
            c.say(msg, 'bad')
            return {'error': msg}
        mods, mods_problem, _names = self._load_mods()
        with c.lock:
            self.mods_cache = mods
            self.mods_problem = mods_problem
        c.host.log(f"Deleted Suite mod: {res.get('name', name)}")
        c.say(f"Deleted the mod '{res.get('name', name)}'.", 'good')
        c.changed('suite_mods', 'suite_textures')
        return None

    def mods_open_backup(self):
        c = self.ctl
        with c.lock:
            entries = list((self.backups_cache or {}).get('entries') or [])
            backups_dir = self.backups_dir
        folders = [str(e.get('dir', '')) for e in entries if e.get('dir')]
        if not folders and os.path.isdir(backups_dir):
            try:
                names = sorted(os.listdir(backups_dir), reverse=True)
            except OSError:
                names = []
            folders = [os.path.join(backups_dir, n) for n in names
                       if os.path.isdir(os.path.join(backups_dir, n))]
        for folder in folders:
            if folder and os.path.isdir(folder):
                c.host.log(f'Opened backup folder: {_app_rel(folder)}')
                c.host.open_path(folder)
                return None
        return self._refuse(MSG_FOLDER_MISSING)

    # ------------------------------------------------------------------------------------------------------------------
    # package builder and inspect
    # ------------------------------------------------------------------------------------------------------------------
    def _pkg_paths(self):
        return (self._pref('pkg_modded', ''), self._pref('pkg_stock', ''),
                self._pref('pkg_output', ''), self._pref('pkg_name', ''),
                self._pref('pkg_version', ''), self._pref('pkg_notes', ''))

    def _pkg_folder_state(self, path, which):
        path = _strip_path(path or '')
        if not path:
            return {'path': '', 'ok': False, 'problem': ''}
        if is_s_path(path):
            return {'path': path, 'ok': False, 'problem': MSG_S_DRIVE}
        abs_path = os.path.abspath(path)
        try:
            ok = (os.path.isfile(os.path.join(abs_path, 'game', 'eboot.bin'))
                  and os.path.isdir(os.path.join(abs_path, 'game', 'Data')))
        except OSError:
            ok = False
        if which == 'output':
            ok = os.path.isdir(abs_path) or not os.path.exists(abs_path)
            problem = '' if ok else MSG_FOLDER_MISSING
        else:
            problem = '' if ok else (suite_pkg.MSG_BAD_MODDED if which == 'modded'
                                     else suite_pkg.MSG_BAD_STOCK)
        return {'path': abs_path, 'ok': bool(ok), 'problem': problem}

    def pkg_pick(self, which):
        c = self.ctl
        which = str(which or '')
        if which not in ('modded', 'stock', 'output'):
            return {'error': MSG_BAD_SETTING}
        start = self._pref('pkg_' + which, '')
        if is_s_path(start):
            start = ''
        chosen = c.host.pick(True, start)
        if chosen is None:
            return {'type': True}
        if not chosen:
            return {'cancelled': True}
        return self.setting('pkg_' + which, chosen)

    def pkg_build(self):
        c = self.ctl
        modded, stock, output, name, version, notes = self._pkg_paths()
        if any(is_s_path(p) for p in (modded, stock, output)):
            return self._refuse(MSG_S_DRIVE)
        if (output and suite_pkg.valid_name_part(name) and suite_pkg.valid_name_part(version)):
            candidate = os.path.join(os.path.abspath(output), f'{name} {version}',
                                     f'{name} {version}.cimspkg')
            if os.path.isfile(candidate):
                ident = c.shell.ask(
                    f"The package '{os.path.basename(candidate)}' is already there. Replace it?",
                    ['The old package is overwritten.'],
                    [('Replace', 'replace', 'primary'), ('Cancel', 'cancel', 'plain')],
                    {'replace': lambda: self._run_pkg_build(), 'go': lambda: self._run_pkg_build()}, tone='caution')
                return {'asked': ident}
        return self._run_pkg_build()

    def _run_pkg_build(self):
        c = self.ctl
        recheck = self._recheck_busy()
        if recheck:
            return recheck
        modded, stock, output, name, version, notes = self._pkg_paths()
        if any(is_s_path(p) for p in (modded, stock, output)):
            return self._refuse(MSG_S_DRIVE)

        def work():
            log = []

            def prog(text, done_n=None, total=None):
                if done_n is None and total is None:
                    log.append(str(text))
                    return
                try:
                    ratio = (float(done_n) / float(total)) if total else -1
                except Exception:  # noqa: BLE001
                    ratio = -1
                amount = f'{done_n} of {total}' if total else ''
                c.say(f'{text}...', 'info', ratio, amount)

            res = suite_pkg.build(stock, modded, output, name, version, notes, progress=prog,
                                  cancelled=self._stop.is_set)
            return {'result': res, 'log': log[:40]}

        def done(result):
            res = result['result']
            msg = (f"Built {os.path.basename(res['package_path'])}: {res['files']} files "
                   f"({res['patch']} patched, {res['add']} added, {res['put']} replaced, "
                   f"{res['delete']} removed), {_fmt_bytes(res['size'])}.")
            with c.lock:
                self.pkg_build_state = {'state': 'done', 'message': msg, 'files': int(res['files']),
                                  'bytes': int(res['size']), 'package_path': res['package_path'],
                                  'log': list(result.get('log') or [])}
            c.host.log(f"Built package: {_path_name(res['package_path'])} ({res['files']} files, {res['size']} bytes).")
            c.say(msg, 'good')
            c.changed('suite_package')

        def failed(message):
            with c.lock:
                self.pkg_build_state = {'state': 'error', 'message': str(message), 'files': 0, 'bytes': 0,
                                  'package_path': '', 'log': []}
            c.host.log(_sanitize_log_text('Package build failed: ' + str(message)))
            c.say(message, 'bad')
            c.changed('suite_package')

        return self._job('pkg', 'Building the mod package…', work, done, failed)

    def pkg_inspect(self, path=''):
        c = self.ctl
        path = _strip_path(path or '')
        if path and is_s_path(path):
            return self._refuse(MSG_S_DRIVE)
        if not path:
            chosen = c.host.pick(False, '', ('Mod package (*.cimspkg)', 'All files (*.*)'))
            if chosen is None:
                return {'type': True}
            if not chosen:
                return {'cancelled': True}
            path = _strip_path(chosen)
            if is_s_path(path):
                return self._refuse(MSG_S_DRIVE)
        res = suite_pkg.inspect(path)
        with c.lock:
            self.pkg_inspect_result = dict(res)
        if res.get('problem'):
            c.host.log('Package inspect failed: ' + _sanitize_log_text(res['problem']))
            c.say(res['problem'], 'bad')
            c.changed('suite_package')
            return {'error': res['problem']}
        c.host.log(f"Inspected package: {_path_name(res.get('path', ''))} ({res.get('files', 0)} files).")
        c.say(f"Inspected {res.get('name', '')} {res.get('version', '')}: {res.get('files', 0)} files.", 'good')
        c.changed('suite_package')
        return None

    def pkg_open(self):
        c = self.ctl
        with c.lock:
            build = dict(self.pkg_build_state or {})
            pref_output = self._pref('pkg_output', '')
        package_path = build.get('package_path', '')
        folder = os.path.dirname(package_path) if package_path else pref_output
        if is_s_path(folder):
            return self._refuse(MSG_S_DRIVE)
        if not folder or not os.path.isdir(folder):
            return self._refuse(MSG_FOLDER_MISSING)
        c.host.log(f'Opened package folder: {_path_name(folder)}')
        c.host.open_path(folder)
        return None

    def package_view(self):
        c = self.ctl
        with c.lock:
            prefs = dict(self.prefs or {})
            inspect_src = dict(self.pkg_inspect_result or _EMPTY_INSPECT)
            build_src = dict(self.pkg_build_state or _EMPTY_BUILD)
            busy = bool(self.run or getattr(c, 'busy', None))
        inspect = {k: inspect_src.get(k, _EMPTY_INSPECT.get(k, '')) for k in (
            'path', 'name', 'version', 'files', 'patch', 'add', 'put', 'delete', 'size',
            'requires', 'notes', 'problem')}
        build = {'state': build_src.get('state', 'idle'), 'message': build_src.get('message', ''),
                 'files': int(build_src.get('files', 0) or 0),
                 'bytes': int(build_src.get('bytes', 0) or 0),
                 'package_path': build_src.get('package_path', ''),
                 'log': list(build_src.get('log') or [])}
        modded = self._pkg_folder_state(prefs.get('pkg_modded', ''), 'modded')
        stock = self._pkg_folder_state(prefs.get('pkg_stock', ''), 'stock')
        output = self._pkg_folder_state(prefs.get('pkg_output', ''), 'output')
        name = prefs.get('pkg_name', '')
        version = prefs.get('pkg_version', '')
        notes = prefs.get('pkg_notes', '')
        can = {
            'build': bool(modded['ok'] and stock['ok'] and output['ok']
                          and suite_pkg.valid_name_part(name) and suite_pkg.valid_name_part(version)
                          and not busy),
            'inspect': not busy,
        }
        return {'modded': modded, 'stock': stock, 'output': output, 'name': name,
                'version': version, 'notes': notes, 'inspect': inspect, 'build': build,
                'can': can, 'busy': busy}

    # ------------------------------------------------------------------------------------------------------------------
    # US 1.60 update helper
    # ------------------------------------------------------------------------------------------------------------------
    def _update_source_for_job(self):
        with self.ctl.lock:
            pref_path = self._pref('update_source', '')
            pref_kind = self._pref('update_kind', '')
        source = None
        if pref_path:
            source = self._stat_update_source(pref_path, pref_kind)
            if not source.get('exists'):
                source = None
        if source is None:
            try:
                found = suite_update.find_update_sources()
            except Exception:  # noqa: BLE001
                found = []
            if found:
                source = self._stat_update_source(found[0])
                if not source.get('exists'):
                    source = None
        return source

    def _update_pref_s_drive(self):
        with self.ctl.lock:
            pref = self._pref('update_source', '')
        return bool(pref and is_s_path(pref))

    def _update_root_gate(self):
        with self.ctl.lock:
            root = (self.facts or {}).get('root', '')
        if not root:
            return suite_update.MSG_BAD_ROOT
        try:
            facts = suite_engine.game_facts(root)
        except Exception:  # noqa: BLE001
            return suite_update.MSG_BAD_ROOT
        if not facts.get('shape_ok'):
            return suite_update.MSG_BAD_ROOT
        gate = suite_engine.update_write_gate_fast(root, facts)
        if not gate.get('ok'):
            return gate.get('message') or suite_engine.MSG_BAD_SHAPE
        return ''

    def update_pick(self, kind='pkg', path=''):
        c = self.ctl
        kind = str(kind or 'pkg')
        if kind not in ('pkg', 'folder'):
            return self._refuse(MSG_BAD_SETTING)
        path = _strip_path(path or '')
        if path and is_s_path(path):
            return self._update_refuse(MSG_S_DRIVE)
        if not path:
            pref = self._pref('update_source', '')
            if pref and is_s_path(pref):
                pref = ''
            start = os.path.dirname(pref) if pref and os.path.isfile(pref) else (
                pref if pref and os.path.isdir(pref) else '')
            if kind == 'folder':
                chosen = c.host.pick(True, start)
            else:
                chosen = c.host.pick(False, start, ('US 1.60 update package (*.pkg)', 'All files (*.*)'))
            if chosen is None:
                return {'type': True}
            if not chosen:
                return {'cancelled': True}
            path = _strip_path(chosen)
        if not path:
            return self._update_refuse(suite_update.MSG_NO_INPUT)
        if is_s_path(path):
            return self._update_refuse(MSG_S_DRIVE)
        source = self._stat_update_source(path, kind)
        if not source.get('exists'):
            msg = (suite_update.MSG_MISSING_PKG if source.get('kind') == 'pkg'
                   else suite_update.MSG_BAD_FOLDER)
            return self._update_refuse(msg)
        self._set_pref('update_source', source['path'])
        self._set_pref('update_kind', source['kind'])
        with c.lock:
            self.update_source = source
            self.update_sources = [dict(source)]
            self.update_state = 'idle'
            self.update_info = {}
            self.update_verify = {}
            self.update_message = ''
            self.update_problem = ''
        c.host.log(f"Update source chosen: {_path_name(source['path'])} ({source['kind']}).")
        c.changed('suite')
        return {'path': source['path'], 'kind': source['kind']}

    def _remember_update_state(self, backup, installed_root):
        self._set_pref('update_backup', backup or '')
        self._set_pref('update_installed', installed_root or '')

    def _update_refuse(self, msg):
        c = self.ctl
        with c.lock:
            self.update_state = 'error'
            self.update_problem = msg
            self.update_message = msg
        c.say(msg, 'caution')
        c.changed('suite')
        return {'error': msg}

    def update_check(self):
        c = self.ctl
        if self._update_pref_s_drive():
            return self._update_refuse(MSG_S_DRIVE)
        source = self._update_source_for_job()
        if not source:
            return self._update_refuse(suite_update.MSG_NO_INPUT)
        with c.lock:
            root = (self.facts or {}).get('root', '')

        def work():
            kind = source['kind']
            if kind == 'folder':
                verify = suite_update.verify_update_folder(source['path'])
                if not verify.get('ok'):
                    raise SuiteError(verify.get('problem') or suite_update.MSG_BAD_FOLDER, 'verify')
                msg = (f"US 1.60 update folder matches stock US 1.60 "
                       f"({verify.get('checked', 0)} file(s) checked).")
                return {'source': source, 'kind': kind, 'info': {}, 'verify': verify,
                        'message': msg}
            pkg = source['path']
            if not os.path.isfile(pkg):
                raise SuiteError(suite_update.MSG_MISSING_PKG, 'missing_pkg')
            info = suite_update.read_pkg_info(pkg, root or None, progress=progress)
            msg = ('US 1.60 update package is ready: CUSA37933, patch '
                   f"{info.get('app_ver', '01.60')}.")
            return {'source': source, 'kind': kind, 'info': info,
                    'verify': {'ok': True, 'problem': '', 'checked': 0, 'patch': 0, 'add': 0},
                    'message': msg}

        def progress(text, done_n, total):
            try:
                ratio = (float(done_n) / float(total)) if total else -1
            except Exception:  # noqa: BLE001
                ratio = -1
            amount = f'{done_n} of {total}' if total else ''
            c.say(f'{text}...', 'info', ratio, amount)

        def done(result):
            with c.lock:
                self.update_source = dict(result['source'])
                self.update_sources = [dict(result['source'])]
                self.update_state = 'ready'
                self.update_info = dict(result.get('info') or {})
                self.update_verify = dict(result.get('verify') or {})
                self.update_message = result.get('message', '')
                self.update_problem = ''
            c.host.log(f"Update check ok: {_path_name(result['source'].get('path', ''))} "
                       f"({result.get('message', '')})")
            c.say(result.get('message', 'The US 1.60 update is ready.'), 'good')
            c.changed('suite')

        def failed(message):
            with c.lock:
                self.update_state = 'error'
                self.update_problem = str(message)
                self.update_message = str(message)
                self.update_verify = {'ok': False, 'problem': str(message)}
            c.host.log(_sanitize_log_text('Update check failed: ' + str(message)))
            c.say(message, 'bad')
            c.changed('suite')

        return self._job('update', 'Checking the US 1.60 update…', work, done, failed)

    def update_apply(self):
        c = self.ctl
        if self._update_pref_s_drive():
            return self._update_refuse(MSG_S_DRIVE)
        source = self._update_source_for_job()
        if not source:
            return self._update_refuse(suite_update.MSG_NO_INPUT)
        with c.lock:
            root = (self.facts or {}).get('root', '')
            backup = self.update_backup or ''
        problem = self._update_root_gate()
        if problem:
            return self._update_refuse(problem)
        lines = [root,
                 'The extracted US 1.60 update replaces game-UPDATE after Overtime checks every stock file size and '
                 'SHA-256. game/ is never changed.',
                 'The game must be closed and about 6 GB free on the game drive.']
        if backup:
            lines.append(f'The previous game-UPDATE is kept at {os.path.basename(backup.rstrip(chr(92) + "/"))} for rollback.')
        else:
            lines.append('There is no previous game-UPDATE to back up, so Roll back removes the installed update.')
        ident = c.shell.ask(
            'Install the US 1.60 update?',
            lines,
            [('Install update', 'apply', 'primary'), ('Cancel', 'cancel', 'plain')],
            {'apply': lambda: self._run_update_apply(), 'go': lambda: self._run_update_apply()}, tone='caution')
        return {'asked': ident}

    def _run_update_apply(self):
        c = self.ctl
        recheck = self._recheck_busy()
        if recheck:
            return recheck
        if self._update_pref_s_drive():
            return self._update_refuse(MSG_S_DRIVE)
        source = self._update_source_for_job()
        if not source:
            return self._update_refuse(suite_update.MSG_NO_INPUT)
        with c.lock:
            facts = dict(self.facts or {})
        problem = self._update_root_gate()
        if problem:
            return self._update_refuse(problem)
        root_captured = facts.get('root', '')

        def work():
            root = self._current_root()
            if os.path.normcase(os.path.abspath(root)) != os.path.normcase(os.path.abspath(root_captured)):
                raise SuiteError('The game folder changed. Press Install update again.', 'root_changed')
            if source['kind'] == 'folder':
                res = suite_update.install_from_folder(source['path'], root, progress=progress,
                                                       cancelled=self._stop.is_set)
            else:
                res = suite_update.install_from_pkg(source['path'], root, progress=progress,
                                                    cancelled=self._stop.is_set)
            return {'result': res, 'source': source, 'root': root}

        def progress(text, done_n, total):
            try:
                ratio = (float(done_n) / float(total)) if total else -1
            except Exception:  # noqa: BLE001
                ratio = -1
            amount = f'{done_n} of {total}' if total else ''
            c.say(f'{text}...', 'info', ratio, amount)

        def done(result):
            res = result['result']
            already = bool(res.get('already'))
            backup = res.get('backup', '') or ''
            backup_name = _path_name(backup)
            installed = bool(res.get('installed')) and not already
            root_done = res.get('root') or result.get('root') or root_captured
            if already:
                msg = 'The US 1.60 update is already in place.'
            else:
                files = res.get('files', 24)
                msg = f'Installed the US 1.60 update ({files} file(s) checked).'
                if backup:
                    msg += f' Previous game-UPDATE kept at {backup_name}.'
            with c.lock:
                self.update_state = 'done'
                self.update_problem = ''
                self.update_message = msg
                if backup:
                    self.update_backup = backup
                if installed:
                    self.update_installed = True
                backup_now = self.update_backup
                installed_now = root_done if self.update_installed else ''
            self._remember_update_state(backup_now, installed_now)
            self._refresh_after_write(full=True)
            c.host.log(f"US 1.60 update installed: {_path_name(res.get('path', ''))}; "
                       f"backup {backup_name or '(none)'}.")
            c.say(msg, 'good')
            c.changed('suite', 'suite_mods', 'suite_textures', 'suite_teams')

        def failed(message):
            with c.lock:
                self.update_state = 'error'
                self.update_problem = str(message)
                self.update_message = str(message)
            c.host.log(_sanitize_log_text('US 1.60 update failed: ' + str(message)))
            c.say(message, 'bad')
            c.changed('suite')

        return self._job('update', 'Installing the US 1.60 update…', work, done, failed)

    def update_rollback(self):
        c = self.ctl
        with c.lock:
            root = (self.facts or {}).get('root', '')
        if not root:
            return self._refuse(suite_engine.MSG_NO_GAME)
        self._reconcile_update_state(root)
        with c.lock:
            backup = self.update_backup or ''
            installed = bool(self.update_installed)
        if not backup and not installed:
            return self._refuse('There is nothing to roll back.')
        if backup and not suite_update.is_update_backup(backup, root):
            with c.lock:
                self.update_backup = ''
            self._remember_update_state('', root if installed else '')
            backup = ''
            if not installed:
                return self._refuse('There is nothing to roll back.')
        problem = self._update_root_gate()
        if not problem and suite_engine.mods_installed_state(root):
            problem = suite_update.MSG_MODS_PACKAGE
        if not problem:
            try:
                own = suite_update.own_edits_in_update(root)
            except SuiteError as err:
                return self._refuse(str(err))
            if own:
                problem = suite_update.MSG_OWN_EDITS.format(what=', '.join(own))
        if problem:
            return self._refuse(problem)
        lines = [root]
        if backup:
            lines.append(f'The previous game-UPDATE at {os.path.basename(backup.rstrip(chr(92) + "/"))} is put back '
                         'and the current game-UPDATE is removed.')
        else:
            lines.append('The installed game-UPDATE folder is removed (there was no previous one to restore).')
        lines.append('The game must be closed.')
        ident = c.shell.ask(
            'Roll back the US 1.60 update?',
            lines,
            [('Roll back', 'rollback', 'danger'), ('Cancel', 'cancel', 'plain')],
            {'rollback': lambda: self._run_update_rollback(root, backup, installed),
             'go': lambda: self._run_update_rollback(root, backup, installed)}, tone='danger')
        return {'asked': ident}

    def _run_update_rollback(self, root, backup, installed):
        c = self.ctl
        recheck = self._recheck_busy()
        if recheck:
            return recheck
        self._reconcile_update_state(root)
        with c.lock:
            backup_now = self.update_backup or ''
            installed_now = bool(self.update_installed)
        if backup_now != backup or installed_now != installed:
            return self._refuse('The update state changed. Press Roll back again.')
        if not backup and not installed:
            return self._refuse('There is nothing to roll back.')

        def work():
            root_j = self._current_root()
            if os.path.normcase(os.path.abspath(root_j)) != os.path.normcase(os.path.abspath(root)):
                raise SuiteError('The game folder changed. Press Roll back again.', 'root_changed')
            if backup and not suite_update.is_update_backup(backup, root_j):
                raise SuiteError(suite_update.MSG_BACKUP_BAD.format(path=backup), 'backup')
            res = suite_update.rollback_update(root_j, backup)
            return res

        def progress(text, done_n, total):
            try:
                ratio = (float(done_n) / float(total)) if total else -1
            except Exception:  # noqa: BLE001
                ratio = -1
            amount = f'{done_n} of {total}' if total else ''
            c.say(f'{text}...', 'info', ratio, amount)

        def done(res):
            msg = ('Removed the US 1.60 game-UPDATE folder.' if res.get('removed')
                   else 'Put the previous game-UPDATE folder back.')
            with c.lock:
                self.update_state = 'done'
                self.update_problem = ''
                self.update_message = msg
                self.update_installed = False
                self.update_backup = ''
            self._remember_update_state('', '')
            self._refresh_after_write(full=True)
            c.host.log('US 1.60 update rollback: ' + msg)
            c.say(msg, 'good')
            c.changed('suite', 'suite_mods', 'suite_textures', 'suite_teams')

        def failed(message):
            with c.lock:
                self.update_state = 'error'
                self.update_problem = str(message)
                self.update_message = str(message)
            c.host.log(_sanitize_log_text('US 1.60 update rollback failed: ' + str(message)))
            c.say(message, 'bad')
            c.changed('suite')

        return self._job('update', 'Rolling back the US 1.60 update…', work, done, failed)
