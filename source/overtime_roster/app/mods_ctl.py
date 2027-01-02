"""The Mods tab: choose the user's local `.cimspkg`, check the game against it, install or revert through Overtime's own
engine and backup (backups/mods, never Centre Ice's user\\cims_mod_backup). The only network use is "add from a link"
(mods_download.py), on a press; no Centre Ice installer. docs/CONTRACT.md "Mods".
"""
import gzip
import json
import hashlib
import math
import os
import re
import threading
import time
import zlib

from . import durable, mods_download, mods_engine, mods_own, mods_part, mods_pkg, mods_scan, patch_ctl, paths, pcinfo, procs, suite_keep, suite_oodle
from .mods_pkg import IDENTITY_MESSAGE, ModsError
from .registry import Part
from .suite_common import SuiteError

MSG_NO_PACKAGE = 'Choose a mod package first.'
MSG_NO_BACKUP = 'There is no backup folder to show yet.'
MSG_SCAN_STOCK = ('The scan compares the package with the original game files, and the ones in this game folder are not original. '
                  'Something other than this Overtime changed them. Copy fresh game and game-UPDATE folders in, then try again.')
HINT_FRESH = ('Something other than this Overtime changed these files, or the folder was copied from a game that was already '
              'changed. Copy fresh game and game-UPDATE folders in, then check again.')
HINT_UNFINISHED = ("One of Overtime's own changes to this game was stopped half way. Open Suite, Mods & restore, and press Undo "
                   'last. Then check again.')


def _conflict_message(check, entries):
    """Two plain sentences for a game folder this mod cannot go on: what is wrong, and what to do."""
    rows = check.get('entries') or []
    modded = sum(1 for r in rows if r['state'] == 'installed')
    other = sum(1 for r in rows if r['state'] in ('missing', 'different'))
    n = modded + other
    if not n:
        return ''
    files = '1 game file' if n == 1 else f'{n} game files'
    if not other:
        wrong = (f'{files} already {"has" if n == 1 else "have"} this mod in {"it" if n == 1 else "them"}, and Overtime '
                 'has no backup for this folder to undo that.')
    else:
        wrong = f'{files} {"is" if n == 1 else "are"} not the original{"" if n == 1 else "s"} this mod needs.'
    if other and check.get('hint') == HINT_UNFINISHED:
        return f'{wrong} {HINT_UNFINISHED}'
    extra = any(r['state'] == 'different' and e['action'] == 'add' for r, e in zip(rows, entries))
    return (f'{wrong} Copy your original game and game-UPDATE folders back in, '
            + ('delete the listed files your originals do not have, ' if extra else '') + 'then press Check game.')
MSG_COLOURS_OFF = ' The Utah team colours are off now. To put them back, press Apply Utah update to all builds in Settings.'
MSG_ROSTERS_IN = (' Custom rosters saved before this do not list the new jerseys yet: open the roster, then on Suite, Jerseys '
                  'press the button that adds or matches them, then Save.')
MSG_ROSTERS_OUT = (' Custom rosters that got the package\'s jerseys still list them: open the roster, then on Suite, Jerseys '
                   'press the button that adds or matches them, then Save.')
TEAM_ART = {'jerseys', 'arena', 'rosters'}      # what puts jersey and team lists in the databases; by type only jerseys and arena (mods_engine.sets_teams)
MAX_SCANS = 8                       # remembered scans
MAX_SNAPSHOTS = 64
NOTE_TOO_MANY = 'Too many saved mod package records to search; pick the package again if it does not load.'


def _own_note(off):
    """The sentence that tells the player which of Overtime's own edits came off, or ''."""
    return f" Overtime's own edits came off first: {off}. See the note on this page." if off else ''


def _team_art(state):
    """True when this install record put the package's jersey or team lists in the game's databases."""
    state = state or {}
    types = state.get('types')
    art = {'jerseys', 'arena'} if state.get('split') is True else TEAM_ART    # by type, Rosters keep the original lists
    return not isinstance(types, list) or not art.isdisjoint(types)


def _types_line(scan, chosen):
    """For app.log: how the package went in."""
    if scan is None or not scan['types']:
        return 'Installed whole (not scanned).'
    ids = [t['id'] for t in scan['types']]
    left = [i for i in ids if i not in chosen]
    return f"Installed types: {', '.join(i for i in ids if i in chosen)}." + (f" Left out: {', '.join(left)}." if left else '')


def _join_and(names):
    names = list(names)
    if len(names) <= 1:
        return ''.join(names)
    if len(names) == 2:
        return f'{names[0]} and {names[1]}'
    return ', '.join(names[:-1]) + f' and {names[-1]}'


def _entries_signature(root, entries):
    """Stat-only signature of the mod's target files (no hashing); used to keep a check result fresh."""
    root_abs = os.path.abspath(str(root)) if root else ''
    out = []
    for entry in entries or ():
        rel = entry.get('path') if isinstance(entry, dict) else ''
        if not isinstance(rel, str) or not rel:
            out.append(['', None, 0, 0])
            continue
        target = os.path.join(root_abs, *rel.replace('/', '\\').split('\\'))
        try:
            st = os.stat(target)
            out.append([rel, True, int(st.st_size), int(st.st_mtime_ns)])
        except OSError:
            out.append([rel, False, 0, 0])
    return out


class ModsCtl(Part):
    SLICES = {'mods': 'view', 'mods_download': 'download_view'}
    CALLS = {'mods_pick': 'pick', 'mods_import': 'import_path', 'mods_check': 'check', 'mods_apply': 'apply',
             'mods_revert': 'revert', 'mods_cancel': 'cancel', 'mods_open_backup': 'open_backup',
             'mods_scan': 'scan', 'mods_choose': 'choose', 'mods_even_portraits': 'even_portraits',
             'mods_download_start': 'download_start', 'mods_download_pause': 'download_pause',
             'mods_download_resume': 'download_resume', 'mods_download_cancel': 'download_cancel',
             'mods_download_add': 'download_add'}
    TAB = 'mods'

    def __init__(self, ctl):
        super().__init__(ctl)
        self.package = None                 # the imported snapshot dict (§3.4), never a Package
        self.package_problem = ''
        self.check_result = None                   # last fresh check result
        self.state = None                   # newest Overtime backup state for this root
        self.facts = {}
        self.problem = ''
        self.run = ''
        self._stop = threading.Event()
        self._pref_path = ''
        self._imported_at = 0.0
        self._current_root = None
        self._logged_root = None
        self._logged_installing = None
        self._logged_unreadable = None
        self._pending_revert = None
        self._scans = {}                    # package hash -> scan result, or None when there is none on disk
        self._ticked = {}                   # package hash -> the ticked types
        self._even_portraits = False        # install option, off by default
        self._sums = {}                     # (path, size, time) of a downloaded file -> its SHA-256, '' while worked out
        # reads only what an earlier run left in the app's folder; nothing is requested until a button is pressed
        self.download = mods_download.Download(paths.app_path('mods', 'downloads'), changed=self._downloading)

    # --- start / show / build change ------------------------------------------------------------------------------------
    @staticmethod
    def _other_overtime_folder(path):
        """The Overtime folder this package file is inside when it is not this one, or ''."""
        from . import builds as builds_mod
        try:
            current = os.path.normcase(os.path.abspath(builds_mod.app_folder() or ''))
            folder = os.path.dirname(os.path.abspath(path))
        except (OSError, ValueError):
            return ''
        markers = ('OvertimeNHL24.exe', os.path.join('emulator', 'dist', 'nhl24.exe'),
                   os.path.join('emulator', 'Tallcedar-native', 'nhl24.exe'),
                   os.path.join('source', 'overtime_roster'))
        while True:
            try:
                marked = any(os.path.exists(os.path.join(folder, m)) for m in markers)
            except OSError:
                marked = False
            if marked:
                return '' if os.path.normcase(folder) == current else folder
            parent = os.path.dirname(folder)
            if parent == folder:
                return ''
            folder = parent

    @classmethod
    def _remembered_package_ok(cls, path):
        if not path:
            return False
        try:
            full = os.path.abspath(path)
        except (OSError, ValueError):
            return False
        return os.path.isfile(full) and not cls._other_overtime_folder(full)

    def started(self):
        try:
            c = self.ctl
            self._pref_path = str((c.prefs.get('mods') or {}).get('package') or '')
            pkg = None
            if self._remembered_package_ok(self._pref_path):
                folder = paths.app_path('mods', 'imports')
                files = []
                try:
                    for name in os.listdir(folder):
                        if not name.lower().endswith('.json'):
                            continue
                        p = os.path.join(folder, name)
                        try:
                            if os.path.isfile(p):
                                files.append((os.path.getmtime(p), name, p))
                        except OSError:
                            pass
                except OSError:
                    files = []
                files.sort(key=lambda x: (x[0], x[1]), reverse=True)
                if len(files) > MAX_SNAPSHOTS:
                    c.host.log(NOTE_TOO_MANY)
                else:
                    want = os.path.normcase(os.path.abspath(self._pref_path))
                    for mtime, _name, p in files[:MAX_SNAPSHOTS]:
                        try:
                            snap = mods_pkg.load_snapshot(p)
                        except ModsError:
                            continue
                        if os.path.normcase(os.path.abspath(snap['package']['path'])) == want:
                            pkg = snap
                            self._imported_at = mtime
                            break
            if pkg is None:
                self._pref_path = ''
            self.package = pkg
            if pkg is None:
                self.package_problem = ''
            data = self._compute_fast()
            self._apply_fast(data, log=True)
        except Exception as err:  # noqa: BLE001 (a start never fails the app)
            self.package_problem = str(err)

    def shown(self):
        try:
            c = self.ctl
            old_root = self._current_root
            self._check_package_stat()
            data = self._compute_fast()
            if (old_root or '') != (data['root'] or ''):
                self.check_result = None
            if not self._fresh_check(self.check_result, data['root'], self.package):
                self.check_result = None
            self._apply_fast(data, log=True)
            c.changed('mods')
        except Exception as err:  # noqa: BLE001
            self.package_problem = str(err)
            self.ctl.changed('mods')

    def build_changed(self):
        try:
            old_root = self._current_root
            data = self._compute_fast()
            if (old_root or '') != (data['root'] or ''):
                self.check_result = None
            self._apply_fast(data, log=True)
        except Exception as err:  # noqa: BLE001
            self.package_problem = str(err)
        self.ctl.changed('mods')

    def hide(self):
        return None

    def _check_package_stat(self):
        if not self.package:
            return
        path = self.package['package']['path']
        want = self.package['package']['size']
        try:
            ok = os.path.getsize(path) == want
        except OSError:
            ok = False
        if not ok:
            self.package_problem = IDENTITY_MESSAGE
            self.check_result = None
        elif self.package_problem == IDENTITY_MESSAGE:
            self.package_problem = ''

    def _apply_fast(self, data, log=False):
        self.facts = data['facts']
        fresh = (self.state or {}).get('status') != (data['state'] or {}).get('status')
        self.state = data['state']
        if fresh:
            self.ctl.changed('putback')         # its note says whether a package is installed
        self._current_root = data['root']
        if not log:
            return
        c = self.ctl
        if self._logged_root is not None and (data['root'] or '') != (self._logged_root or ''):
            c.host.log(f"The game folder Overtime changes is now {data['root'] or '(none)'}.")
        self._logged_root = data['root']
        st = data['state']
        if st and st.get('status') == 'installing':
            key = (st.get('dir'), st.get('status'))
            if key != self._logged_installing:
                c.host.log(mods_engine.MSG_INSTALLING)
                self._logged_installing = key
        un = data['unreadable_current']
        if un:
            key = un.get('dir')
            if key != self._logged_unreadable:
                c.host.log(mods_engine.MSG_BACKUP_UNREADABLE)
                self._logged_unreadable = key

    # --- read-only facts ------------------------------------------------------------------------------------------------
    def _compute_fast(self, check_mode=False):
        from . import builds as builds_mod
        c = self.ctl
        builds = c.builds.all()
        current = c.builds.current
        ordered = ([b for b in builds if current and b.id == current.id]
                   + [b for b in builds if not current or b.id != current.id])
        build_facts = [{'name': b.name, 'label': b.label, 'id': b.id, 'root': b.root, 'eboot': b.eboot,
                        'user_dir': b.user_dir} for b in ordered]
        setup_root = ''
        try:
            setup = c.parts.get('setup')
            setup_root = setup.shared_game() if setup else ''
        except Exception:  # noqa: BLE001
            setup_root = ''
        root_info = mods_engine.find_game_root(build_facts, setup_root)
        root = root_info['root']
        facts = mods_engine.game_facts(root)
        warnings = list(root_info.get('warnings') or [])
        shared_with = []
        named_point = False
        if root:
            game_dir = os.path.normcase(os.path.abspath(os.path.join(root, 'game')))
            for b in builds:
                match = False
                if b.eboot:
                    match = os.path.normcase(os.path.abspath(os.path.dirname(b.eboot))) == game_dir
                ng = builds_mod.named_game(b.user_dir)
                ng_match = False
                if ng:
                    ng_match = os.path.normcase(os.path.abspath(os.path.dirname(ng))) == game_dir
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
        notes = []
        backups_read = paths.app_path(paths.BACKUPS, 'mods')
        try:
            scan = mods_engine.find_states(root, backups_read)
        except Exception:  # noqa: BLE001 (a corrupt backup never takes the tab down)
            scan = {'states': [], 'problems': [{'dir': '', 'root': root or None,
                                                'message': 'A saved mod backup could not be read and was left alone.'}]}
        states, problems = scan.get('states') or [], scan.get('problems') or []
        unreadable_current = None
        if root:
            root_norm = os.path.normcase(os.path.abspath(root))
            for p in problems:
                if p.get('root') and os.path.normcase(os.path.abspath(p['root'])) == root_norm:
                    unreadable_current = p
                    break
        for p in problems:
            if p is unreadable_current:
                continue
            if p.get('message') and p['message'] not in notes:
                notes.append(p['message'])
        state = states[0] if states else None
        if len(states) > 1:
            notes.append('More than one Overtime backup exists for this game folder; using the newest.')
        ci_present = bool(root and os.path.isfile(os.path.join(root, 'user', 'cims_mod_backup', 'state.json')))
        if ci_present and mods_engine.MSG_CENTRE_ICE_BACKUP not in notes:
            notes.append(mods_engine.MSG_CENTRE_ICE_BACKUP)
        if unreadable_current:
            state_info = {'status': 'unreadable', 'name': '', 'version': '',
                          'problem': mods_engine.MSG_BACKUP_UNREADABLE}
        elif state and not check_mode:
            state_info = {'status': state.get('status'), 'name': state.get('name'), 'version': state.get('version'),
                          'problem': ''}
        else:
            state_info = None
        if not root and root_info.get('problem') not in ('', mods_engine.MSG_NO_GAME):
            gate = {'gate': 'refuse', 'code': 'shape', 'message': root_info['problem']}
        else:
            gate = mods_engine.gate(root, facts, state_info)
        try:
            process_problem = mods_engine.game_problem(root, build_roots=[b.root for b in builds]) if root else ''
        except Exception as err:  # noqa: BLE001
            process_problem = str(err) or mods_engine.MSG_PROCESSES
        gate_message = gate['message'] if gate['gate'] == 'refuse' else ''
        return {'root': root, 'facts': facts, 'shared_with': shared_with, 'warnings': warnings, 'notes': notes,
                'states': states, 'problems': problems, 'state': state, 'unreadable_current': unreadable_current,
                'ci_present': ci_present, 'gate': gate, 'gate_message': gate_message,
                'process_problem': process_problem, 'candidates': root_info.get('candidates') or [],
                'root_problem': root_info.get('problem') or ''}

    @staticmethod
    def _fresh_check(check, root, snapshot):
        if not check or not snapshot or not root:
            return False
        croot = check.get('root') or ''
        if os.path.normcase(os.path.abspath(croot)) != os.path.normcase(os.path.abspath(root)):
            return False
        if check.get('package_key') != snapshot['package']['manifest_sha256']:
            return False
        if len(check.get('entries') or []) != len(snapshot.get('entries') or []):
            return False
        signature = check.get('signature')
        if not isinstance(signature, list):
            return False
        if signature != _entries_signature(root, snapshot.get('entries') or []):
            return False
        return True

    @staticmethod
    def _package_differs(state, snapshot):
        try:
            if state.get('name') != snapshot.get('name') or state.get('version') != snapshot.get('version'):
                return True
            if state.get('package', {}).get('manifest_sha256') != snapshot['package']['manifest_sha256']:
                return True
            if len(state.get('entries') or []) + int(state.get('left_out') or 0) != len(snapshot.get('entries') or []):
                return True
            return False
        except Exception:  # noqa: BLE001
            return True

    def _derive(self, data):
        snap = self.package
        root = data['root']
        facts = data['facts']
        state = data['state']
        unreadable = data['unreadable_current']
        gate = data['gate']
        process_problem = data['process_problem']
        check_ok = self._fresh_check(self.check_result, root, snap)
        check = self.check_result if check_ok else None
        outdated = bool(snap and state and self._package_differs(state, snap))
        if snap is None:
            if state and not unreadable:
                status = ('partial' if state.get('status') == 'installing'
                          else 'installed' if state.get('status') == 'installed' else 'blocked')
            else:
                status = 'no-package'
        elif unreadable:
            status = 'blocked'
        elif gate['gate'] == 'refuse' and gate['code'] not in ('installed', 'installing'):
            status = 'blocked'
        elif process_problem:
            status = 'blocked'
        elif state:
            if state.get('status') == 'installing':
                status = 'partial'
            elif outdated:
                status = 'outdated'
            elif state.get('status') == 'installed':
                status = 'installed'
            else:
                status = 'blocked'
        elif check:
            counts = check.get('counts') or {}
            total = len(snap.get('entries') or [])
            if counts.get('stock', 0) == total:
                status = 'stock'
            elif counts.get('missing', 0) or counts.get('different', 0) or counts.get('installed', 0):
                status = 'conflict'
            else:
                status = 'unknown'
        else:
            status = 'unknown'
        problem_text = data['gate_message'] or process_problem
        if unreadable:
            problem_text = mods_engine.MSG_BACKUP_UNREADABLE
        elif outdated:
            problem_text = mods_engine.MSG_OUTDATED
        elif status == 'installed' and gate['code'] == 'installed':
            problem_text = ''           # the package on the page is the one that is in: nothing is wrong
        elif status == 'blocked' and process_problem:
            problem_text = process_problem
        busy = bool(self.ctl.busy)
        game_ok = bool(root and facts.get('shape_ok') and not unreadable and not process_problem
                       and gate['gate'] == 'ok')
        total_entries = len(snap.get('entries') or []) if snap else 0
        counts = (check.get('counts') or {}) if check else {}
        check_all_stock = bool(check is not None and total_entries
                               and counts.get('stock', 0) == total_entries)
        check_all_installed = bool(check is not None and total_entries
                                   and counts.get('installed', 0) == total_entries)
        check_confirmed = bool(
            snap is not None and not busy and not unreadable and not process_problem and not outdated
            and status != 'conflict'
            and (status in ('stock', 'installed')
                 or (check is not None and (check_all_stock or check_all_installed)))
        )
        check_needed = bool(snap is not None and not busy and not check_confirmed)
        if check_confirmed:
            check_state = 'confirmed'
        elif busy:
            check_state = 'busy'
        elif snap is not None:
            check_state = 'needed'
        else:
            check_state = 'none'
        can = {
            'pick': not busy,
            'check': check_needed,
            'apply': bool(snap is not None and not busy and check_ok and status == 'stock' and game_ok
                          and not self.package_problem),
            'revert': bool(state is not None and not busy and root and facts.get('shape_ok')
                           and not unreadable and not process_problem),
            'cancel': bool(busy and self.run in ('scan', 'check', 'apply', 'revert')),
            'scan': bool(snap is not None and not busy and game_ok and not self.package_problem and not state),
        }
        if can['apply'] and self._choice_problem():
            can['apply'] = False
        plan = None
        if snap and root:
            try:
                plan = mods_engine.disk_plan(root, snap['entries'], paths.app_path(paths.BACKUPS, 'mods'),
                                             work=snap['totals'].get('fresh_bytes', 0))
            except Exception:  # noqa: BLE001
                plan = None
        return {'snap': snap, 'root': root, 'facts': facts, 'state': state, 'unreadable': unreadable,
                'gate': gate, 'process_problem': process_problem, 'gate_message': data['gate_message'],
                'check_ok': check_ok, 'check': check, 'check_confirmed': check_confirmed,
                'check_needed': check_needed, 'check_state': check_state,
                'outdated': outdated, 'status': status,
                'problem': problem_text, 'busy': busy, 'can': can, 'plan': plan}

    # --- the slice ------------------------------------------------------------------------------------------------------
    def view(self):
        try:
            data = self._compute_fast()
            d = self._derive(data)
        except Exception as err:  # noqa: BLE001 (the mods slice must always exist)
            data = {'root': '', 'facts': mods_engine.game_facts(''), 'shared_with': [], 'warnings': [],
                    'notes': [mods_engine.MSG_BACKUP_UNREADABLE], 'state': None, 'unreadable_current': None,
                    'gate': {'gate': 'refuse', 'code': 'shape', 'message': mods_engine.MSG_BAD_SHAPE},
                    'gate_message': mods_engine.MSG_BAD_SHAPE, 'process_problem': '', 'ci_present': False}
            d = {'snap': self.package, 'root': '', 'facts': data['facts'], 'state': None,
                 'unreadable': {'dir': '', 'message': mods_engine.MSG_BACKUP_UNREADABLE},
                 'gate': data['gate'], 'process_problem': '', 'gate_message': mods_engine.MSG_BAD_SHAPE,
                 'check_ok': False, 'check': None, 'check_confirmed': False, 'check_needed': False,
                 'check_state': 'none', 'outdated': False, 'status': 'blocked',
                 'problem': mods_engine.MSG_BACKUP_UNREADABLE, 'busy': bool(self.ctl.busy),
                 'can': {'pick': not self.ctl.busy, 'check': False, 'apply': False, 'revert': False, 'cancel': False, 'scan': False},
                 'plan': None}
            self.package_problem = str(err)
        snap = d['snap']
        root = d['root']
        facts = d['facts']
        state = d['state']
        unreadable = d['unreadable']
        check = d['check']
        status = d['status']
        installed_name = state.get('name') or '' if state else ''
        installed_version = state.get('version') or '' if state else ''
        package = {
            'path': snap['package']['path'] if snap else '',
            'name': snap['name'] if snap else installed_name,
            'version': snap['version'] if snap else installed_version,
            'requires': snap['requires'] if snap else '',
            'created': snap['created'] if snap else '',
            'notes': snap['notes'] if snap else '',
            'file_count': len(snap['entries']) if snap else len((state or {}).get('entries') or []),
            'size': snap['package']['size'] if snap else 0,
            'imported_at': float(self._imported_at or 0.0),
            'sha256_manifest': snap['package']['manifest_sha256'] if snap else '',
            'problem': self.package_problem or '',
        }
        name = snap['name'] if snap else installed_name
        version = snap['version'] if snap else installed_version
        item_id = re.sub(r'\s+', '-', f'{name} {version}'.lower()).strip('-') if (snap or state) else ''
        item = {'id': item_id, 'name': name, 'version': version, 'status': status,
                'types': list((state or {}).get('types') or [])}
        game = {'root': root, 'game_dir': os.path.join(root, 'game') if root else '',
                'title': facts.get('title', ''), 'region': facts.get('region', ''),
                'version': facts.get('version', ''), 'update': facts.get('update', ''),
                'product_code': facts.get('product_code', ''), 'game_region': facts.get('game_region', ''),
                'has_update': bool(facts.get('has_update')), 'shape_ok': bool(facts.get('shape_ok')),
                'shared_with': data.get('shared_with') or [], 'warnings': data.get('warnings') or [],
                'problem': d['problem'] or ''}
        entries = snap['entries'] if snap else []
        plan = d['plan']
        game_files = sum(1 for e in entries if e['path'].lower().startswith('game\\'))
        update_files = sum(1 for e in entries if e['path'].lower().startswith('game-update\\'))
        if plan:
            growth, backup_bytes, largest = plan['growth'], plan['backup_bytes'], plan['largest']
            need_game, need_backup, need_total = plan['need_game'], plan['need_backup'], plan['need_total']
            game_free, backup_free, same = plan['free_game'], plan['free_backup'], plan['same_volume']
        else:
            growth = backup_bytes = largest = need_game = need_backup = need_total = 0
            game_free = backup_free = 0
            same = False
        problems = []
        if check:
            for row in check.get('entries') or []:
                st = row.get('state')
                if st in ('missing', 'different') or (st == 'installed' and not state and status == 'conflict'):
                    problems.append({'path': row['path'], 'state': st})
        changes = {
            'hint': (check or {}).get('hint', ''),
            'files': len(entries), 'game_files': game_files, 'update_files': update_files,
            'patch': sum(1 for e in entries if e['action'] == 'patch'),
            'add': sum(1 for e in entries if e['action'] == 'add'),
            'growth': growth, 'backup_bytes': backup_bytes, 'largest': largest,
            'need_game': need_game, 'need_backup': need_backup, 'need_total_same_volume': need_total,
            'need_game_text': pcinfo.gb(need_game) if plan else '0.0 GB',
            'need_backup_text': pcinfo.gb(need_backup) if plan else '0.0 GB',
            'need_total_text': pcinfo.gb(need_total) if plan else '0.0 GB',
            'game_free': game_free, 'backup_free': backup_free, 'same_volume': same,
            'conflict': _conflict_message(check, entries) if check and status == 'conflict' and not state else '',
            'problems': problems, 'own': _join_and((check or {}).get('own') or []),
        }
        backup_dir = state.get('dir') if state else ''
        backup_when = state.get('when', '') if state else ''
        backup_status = state.get('status', '') if state else ''
        backup_bytes = 0
        if unreadable:
            backup_dir = unreadable.get('dir') or backup_dir
            backup_status = 'unreadable'
        if backup_dir:
            try:
                backup_bytes = os.path.getsize(os.path.join(backup_dir, 'data.bin'))
            except OSError:
                backup_bytes = 0
        backup = {'dir': backup_dir, 'when': backup_when, 'bytes': backup_bytes, 'status': backup_status,
                  'problem': mods_engine.MSG_BACKUP_UNREADABLE if unreadable else ''}
        return {
            'game': game, 'package': package, 'item': item, 'scan': self._scan_view(state), 'changes': changes, 'backup': backup,
            'busy': bool(self.ctl.busy), 'run': self.run or '', 'can': d['can'],
            'even_portraits': bool(self._even_portraits),
            'installed': ({'name': installed_name, 'version': installed_version, 'when': state.get('when', '')}
                          if state else None),
            'brings': self._brings(),
            'check_needed': bool(d.get('check_needed')), 'check_confirmed': bool(d.get('check_confirmed')),
            'check_state': d.get('check_state', 'none'),
            'notes': list(data.get('notes') or []), 'message': self.problem or '',
        }

    # --- choices --------------------------------------------------------------------------------------------------------
    def pick(self):
        c = self.ctl
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        start = ''
        saved = self._pref_path or (self.package['package']['path'] if self.package else '')
        if saved and os.path.isfile(saved):
            start = os.path.dirname(saved)
        elif c.builds.current is not None:
            start = os.path.dirname(c.builds.current.root)
        path = c.host.pick(False, start, ('NHL24 mod package (*.cimspkg)',))
        if path is None:
            return {'type': True}
        if not path:
            return {'cancelled': True}
        return self.import_path(path)

    def import_path(self, path):
        c = self.ctl
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        raw = str(path or '').strip().strip('"')
        if not raw:
            return self._refuse(MSG_NO_PACKAGE)
        full = os.path.abspath(raw)
        try:
            package = mods_pkg.read_package(full)
        except ModsError as err:
            c.say(str(err), 'caution')
            return {'error': str(err)}
        snapshot = mods_pkg.snapshot_model(package)
        try:
            mods_pkg.save_snapshot(snapshot, paths.app_dir('mods', 'imports'))
        except OSError as err:
            msg = f'The mod package information could not be saved: {err}'
            c.say(msg, 'bad')
            return {'error': msg}
        c.remember(mods={'package': full})
        self._pref_path = full
        self.package = snapshot
        self._imported_at = time.time()
        self.package_problem = ''
        self.check_result = None
        try:
            self._apply_fast(self._compute_fast())
        except Exception:  # noqa: BLE001
            pass
        c.say(f'Chose {os.path.basename(full)}: {snapshot["name"]} {snapshot["version"]}, '
              f'{len(snapshot["entries"])} files.', 'good')
        c.host.log(f'Chose {full}: {snapshot["name"]} {snapshot["version"]}, {len(snapshot["entries"])} files.')
        c.changed('mods')
        return {'path': full, 'name': snapshot['name'], 'version': snapshot['version']}

    # --- add from a link --------------------------------------------------------------------------------------------------
    def download_view(self):
        known = [{k: p.get(k) for k in ('name', 'version', 'url', 'size', 'need', 'notes')} for p in self.download.known]
        view = {**self.download.view(), 'packages': known, 'sha256': ''}
        if view['status'] == 'done' and view['verified'] == 'not verified':
            view['sha256'] = self._sum(view['path'])
        return view

    def _sum(self, path):
        """The SHA-256 of a finished download that nothing was checked against, so the player can compare it with the
        author's. Worked out in its own thread; '' until it is known."""
        try:
            st = os.stat(path)
        except OSError:
            return ''
        key = (path, st.st_size, st.st_mtime_ns)
        if key not in self._sums:
            self._sums[key] = ''

            def work():
                try:
                    h = hashlib.sha256()
                    with open(path, 'rb') as f:
                        while data := f.read(4 * 1024 * 1024):
                            h.update(data)
                except OSError:
                    return
                self._sums[key] = h.hexdigest()
                self.ctl.changed('mods_download')
            threading.Thread(target=work, daemon=True, name='mods-sha256').start()
        return self._sums[key]

    def download_start(self, url, sha256=''):
        why = self.download.start(url, sha256)
        return self._refuse(why) if why else None

    def download_resume(self):
        why = self.download.resume()
        return self._refuse(why) if why else None

    def download_pause(self):
        self.download.pause()
        return None

    def download_cancel(self):
        self.download.cancel()
        return None

    def download_add(self):
        """Chooses the downloaded package on the Mods tab. It is not installed."""
        d = self.download.view()
        if d['status'] != 'done':
            return self._refuse('There is no finished download yet.')
        return self.import_path(d['path'])

    def _downloading(self):
        """From the download's thread. The Help bar is left alone while another job uses it."""
        c, d = self.ctl, self.download.view()
        c.changed('mods_download')
        if c.busy:
            return
        amount = f"{d['done'] // 1048576:,} of {d['total'] // 1048576:,} MB" if d['total'] else ''
        if d['status'] == 'downloading':
            c.say(f"Downloading {d['name']}...", 'info', d['done'] / d['total'] if d['total'] else -1, amount)
        elif d['status'] == 'paused':
            c.say('Download paused.')
        elif d['status'] == 'done':
            note = '' if d['verified'] != 'not verified' else ' It is not verified: Overtime does not know this package.'
            c.say(f"Downloaded {d['name']}. Nothing is installed yet." + note, 'good')
        elif d['status'] == 'error':
            c.say(d['message'], 'bad')

    # --- what is in the package -----------------------------------------------------------------------------------------
    @staticmethod
    def _scan_file(key):
        return os.path.join('mods', f'scan-{key[:24]}.json.gz')

    def _scan(self):
        """The remembered scan of the picked package, or None. It holds for any game folder: a package names the exact
        stock files it was made for, and both the scan and the install check them."""
        if self.package is None:
            return None
        key = self.package['package']['manifest_sha256']
        if key not in self._scans:
            data = None
            try:
                with gzip.open(paths.app_path(paths.CACHE, self._scan_file(key)), 'rt', encoding='utf-8') as f:
                    data = json.load(f)
                if data.get('schema') != mods_scan.SCHEMA or data.get('package') != key \
                        or data.get('file') != self._package_file():
                    data = None
            except (OSError, ValueError, AttributeError, EOFError, zlib.error):
                data = None
            self._scans[key] = data
        return self._scans[key]

    def _package_file(self):
        """[size, time] of the picked package file: a fresh copy of a damaged download is scanned again."""
        try:
            st = os.stat(self.package['package']['path'])
        except OSError:
            return None
        return [st.st_size, st.st_mtime_ns]

    def _drop_scan(self):
        key = self.package['package']['manifest_sha256']
        self._scans[key] = None
        self._ticked.pop(key, None)
        try:
            os.remove(paths.app_path(paths.CACHE, self._scan_file(key)))
        except OSError:
            pass

    def _chosen(self):
        scan = self._scan()
        if scan is None:
            return None
        return self._ticked.setdefault(scan['package'], {t['id'] for t in scan['types'] if t['on'] or t['locked']})

    def _choice_problem(self):
        scan = self._scan()
        return mods_part.problem(scan, self._chosen()) if scan else ''

    def _scan_view(self, state):
        snap, scan = self.package, self._scan()
        out = {'ready': scan is not None, 'types': [], 'problem': self._choice_problem(), 'all': False, 'expected': '',
               'installed': bool(state and snap
                                 and state['package'].get('manifest_sha256') == snap['package']['manifest_sha256'])}
        if not out['installed']:
            state = None
        if snap is not None:
            minutes = max(1, math.ceil(mods_scan.expected_seconds(snap) / 60))
            out['expected'] = f'about {minutes} minute{"s" if minutes > 1 else ""}'
        if scan is None:
            return out
        chosen = self._chosen()
        installed = (state or {}).get('types')
        for t in scan['types']:
            parts = []
            if t['pictures']:
                parts.append(f"{t['pictures']:,} picture{'s' if t['pictures'] != 1 else ''}" + (f", {t['new']:,} of them new" if t['new'] else ''))
            if t['files']:
                parts.append(f"{t['files']:,} file{'s' if t['files'] != 1 else ''}")
            if not parts:
                parts.append(f"{t['pieces']:,} part{'s' if t['pieces'] != 1 else ''}")
            on = t['id'] in chosen if state is None else installed is None or t['id'] in installed
            out['types'].append({'id': t['id'], 'label': t['label'], 'text': ', '.join(parts), 'on': on,
                                 'locked': t['locked'], 'pictures': t['pictures'], 'new': t['new']})
        out['all'] = mods_part.is_whole(scan, chosen)
        out['brings'] = {'tuner': scan.get('tuner'), 'scorebug': scan.get('scorebug') or []}
        return out

    def _brings(self):
        """What the chosen package brings that the player has their own of: {'scorebug': bool, 'tuner': bool}. Known only
        after a scan."""
        scan = self._scan()
        if scan is None:
            return {'scorebug': False, 'tuner': False}
        chosen = self._chosen()
        tuner = scan.get('tuner') or {}
        return {'scorebug': any(t['id'] == 'scorebug' for t in scan['types']) and 'scorebug' in chosen,
                'tuner': bool(tuner.get('values') or tuner.get('patches'))}

    def _decide(self, scan, chosen, choices):
        """The answer to "keep mine or use the mod's": (the ticked types, what to do about each, lines for the question)."""
        chosen, plan, lines = set(chosen or ()), {}, []
        if scan is None or not isinstance(choices, dict):
            return chosen, plan, lines
        rows = {t['id']: t for t in scan['types']}
        brings = self._brings()
        if brings['scorebug'] and choices.get('scorebug') in ('keep', 'mod'):
            plan['scorebug'] = choices['scorebug']
            if plan['scorebug'] == 'mod':
                lines.append("Scorebug: the mod's is used.")
            elif rows['scorebug']['locked']:
                lines.append(f"Scorebug: the mod's cannot be left out ({rows['scorebug']['locked']}). Yours is written again "
                             'after the install, if you wrote one with Overtime.')
            else:
                chosen.discard('scorebug')
                lines.append("Scorebug: yours stays. The mod's is left out, and one you wrote with Overtime is written again.")
        if brings['tuner'] and choices.get('tuner') in ('keep', 'mod'):
            use = plan['tuner'] = choices['tuner']
            gameplay = rows.get('gameplay')
            if gameplay and not gameplay['locked']:
                (chosen.add if use == 'mod' else chosen.discard)('gameplay')
            if use == 'keep':
                lines.append("Tuner: yours stays; the mod's values are not used.")
            else:
                found = scan.get('tuner') or {}
                single = {f"Tuning: {v['name']} = {v['value']}" for v in found.get('values') or ()}
                other = [r['name'] for r in found.get('patches') or () if r['enabled'] and r['name'] not in single]
                lines.append(f"Tuner: the mod's {len(found.get('values') or ()):,} values replace the ones on your Tuner page "
                             'and go into the build.')
                if other:
                    lines.append(f"Not taken, the Tuner cannot set them: {', '.join(other)}.")
        return chosen, plan, lines

    def choose(self, ident, on):
        scan = self._scan()
        row = next((t for t in (scan or {}).get('types', ()) if t['id'] == ident), None)
        if row is None or self.ctl.busy:
            return None
        chosen = self._chosen()
        if on or row['locked']:
            chosen.add(ident)
        else:
            chosen.discard(ident)
        self.ctl.changed('mods')
        return None

    def even_portraits(self, on):
        if self.ctl.busy:
            return None
        self._even_portraits = bool(on)
        self.ctl.changed('mods')
        return None

    def _take_off(self, root, since=0.0):
        """Overtime's own edits leave the game files (newest first) before a package goes in or comes out."""
        c, keep = self.ctl, self.ctl.parts.get('putback')
        on = mods_own.look(root, since) if keep else None
        if on:
            keep.before(root, on['entries'])
        try:
            off = mods_own.take_off(root, [b.root for b in c.builds.all()], since=since,
                                    say=lambda text, share: c.say(text, 'info', share))
        except ModsError as err:
            off = getattr(err, 'off', [])
            self._came_off(root, off)
            raise self._with_off(err, _join_and(mods_own.names(off))) from err
        finally:
            if on:
                keep.after(root)
        self._came_off(root, off)
        return _join_and(mods_own.names(off))

    def _back_after_failure(self, root):
        """The install failed and its files went back: the scorebug and the Utah colours come back too."""
        putback = self.ctl.parts.get('putback')
        if putback is None:
            return [], []
        try:
            return putback.after_failed_install(root)
        except Exception as err:  # noqa: BLE001  the install's own error is the one to show
            self.ctl.host.log(f'Putting edits back after the failed install stopped: {type(err).__name__}: {err}')
            return [], []

    @staticmethod
    def _with_off(err, off, back=(), lost=()):
        """The same error, saying which of Overtime's own edits are off by now, and which came back."""
        if not off:
            return err
        text = str(err).replace('Nothing was changed.', 'No other game file was changed.')
        text = f"{text} Overtime's own edits were already taken off: {off}."
        if back:
            text += f" Put back: {_join_and(list(back))}."
        if lost:
            text += f" Not put back: {_join_and(list(lost))}; the button is on the Mods tab."
        return type(err)(text, code=getattr(err, 'code', ''))

    @staticmethod
    def _hint(root):
        return HINT_UNFINISHED if mods_own.interrupted(root) else HINT_FRESH

    def _colours_note(self, root):
        """Said once, when the Utah colours came off and nothing puts them back by itself."""
        setup = self.ctl.parts.get('setup')
        if setup is None or mods_engine.sets_teams(root):
            return ''
        return MSG_COLOURS_OFF if setup.colours_still_off(root) else ''

    def _came_off(self, root, off):
        c = self.ctl
        if off:
            c.host.log(f"Took Overtime's own edits off {root}: " + ', '.join(e['note'] or e['kind'] for e in off))
            if any(e['kind'] == mods_own.UTAH for e, _recipe in suite_keep.in_place(off)):
                setup = c.parts.get('setup')
                if setup is not None:
                    setup.colours_taken_off(root)

    def scan(self):
        c = self.ctl
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        if self.package is None:
            return self._refuse(MSG_NO_PACKAGE)
        snapshot = self.package
        shown = {'step': -1}

        def say(part, share):
            start, span, text = {'tables': (0, 0, 'Reading the game tables...'),
                                 'stock': (.03, 0, 'Reading the original files...'),
                                 'package': (.15, .55, 'Reading the package...'),
                                 'sort': (.7, .2, 'Sorting what is in it...'),
                                 'originals': (.9, 0, 'Checking the originals...')}[part]
            at = start + span * share
            if int(at * 200) != shown['step']:
                shown['step'] = int(at * 200)
                c.say(text, 'info', at)

        def work():
            data = self._compute_fast()
            if data['unreadable_current'] or data['gate']['gate'] != 'ok':
                return {'blocked': data['gate_message'] or mods_engine.MSG_BACKUP_UNREADABLE}
            path = snapshot['package']['path']
            mods_pkg.verify_package_identity(path, snapshot)
            package = mods_pkg.read_package(path)
            under = (mods_own.look(data['root']) or {}).get('tocs')
            if not mods_scan.is_stock_tocs(data['root'], package, under):
                return {'blocked': HINT_UNFINISHED if mods_own.interrupted(data['root']) else MSG_SCAN_STOCK}
            if not suite_oodle.available():
                suite_oodle.discover()
            try:
                result = mods_scan.scan(data['root'], package, paths.app_dir(paths.CACHE, 'mods'), say=say,
                                        cancelled=self._stop.is_set, under=under)
            except mods_engine.Cancelled:
                return {'cancelled': True}
            except SuiteError as err:
                raise ModsError(str(err)) from err
            except OSError as err:
                raise ModsError(f'The scan could not read or write a file: {err.strerror or err}. Nothing was changed.') from err
            result['file'] = self._package_file()
            self._save_scan(result)
            return result

        def done(result):
            self._end()
            if result.get('cancelled'):
                c.say('Cancelled. Nothing was changed.')
                return
            if result.get('blocked'):
                self.problem = result['blocked']
                c.say(result['blocked'], 'caution')
                c.host.log('Scan refused: ' + result['blocked'])
                return
            self._scans[result['package']] = result
            self._ticked.pop(result['package'], None)
            n = len(result['types'])
            took = max(1, round(result['seconds']))
            c.say(f'Scanned in {took} second{"s" if took != 1 else ""}: {n} type{"s" if n != 1 else ""} of changes. '
                  'Tick what to install.', 'good')
            c.host.log('Scan: ' + ', '.join(f"{t['label']} {t['pictures'] or t['files'] or t['pieces']}"
                                            for t in result['types']))
            c.changed('mods')
        return self._job('scan', 'Scanning the package...', work, done)

    def _save_scan(self, result):
        try:
            folder = os.path.dirname(os.path.join(paths.app_dir(paths.CACHE, 'mods'), 'x'))
            path = os.path.join(folder, os.path.basename(self._scan_file(result['package'])))
            with gzip.open(path + '.tmp', 'wt', encoding='utf-8') as f:
                json.dump(result, f, separators=(',', ':'))
            durable.replace(path + '.tmp', path)
            old = sorted((os.path.join(folder, n) for n in os.listdir(folder) if n.startswith('scan-')
                          and n.endswith('.json.gz')), key=os.path.getmtime, reverse=True)
            for path in old[MAX_SCANS:]:
                os.remove(path)
        except OSError as err:
            self.ctl.host.log(f'The scan could not be remembered: {err}')

    # --- check ----------------------------------------------------------------------------------------------------------
    def check(self):
        c = self.ctl
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        if self.package is None:
            return self._refuse(MSG_NO_PACKAGE)
        snapshot = self.package
        fast = self._compute_fast(check_mode=True)
        if fast['process_problem']:
            return self._refuse(fast['process_problem'])

        def work():
            data = self._compute_fast(check_mode=True)
            root = data['root']
            if data['unreadable_current']:
                return {'blocked': mods_engine.MSG_BACKUP_UNREADABLE}
            gate = data['gate']
            if gate['gate'] != 'ok':
                return {'blocked': gate['message']}
            pkg_path = snapshot['package']['path']
            mods_pkg.verify_package_identity(pkg_path, snapshot)
            cache = {}
            cache_path = paths.app_path(paths.CACHE, 'mods', 'hashes.json')
            try:
                with open(cache_path, encoding='utf-8') as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    cache = loaded
            except (OSError, ValueError, RecursionError):
                cache = {}
            entries = snapshot['entries']

            def progress(done, total):
                label = 'Checking game files...'
                if entries and total:
                    name = os.path.basename(entries[min(done, total - 1)]['path'].replace('\\', '/'))
                    label = f'Checking {name}...'
                c.say(label, 'info', done / total if total else -1, f'{done} of {total} files')

            try:
                result = mods_engine.check_entries(root, entries, progress=progress, cancelled=self._stop.is_set,
                                                   hash_file=mods_engine.hash_file, hashes=cache)
                own = mods_own.look(root) if result['counts']['different'] else None
                mods_own.see_through(root, entries, result, own, cancelled=self._stop.is_set)
                if snapshot.get('format') == 2:             # the files it only copies from have to be right too
                    c.say('Checking the files the package copies from...', 'info', -1)
                    for row in mods_engine.check_sources(root, mods_pkg.read_package(pkg_path), self._stop.is_set,
                                                         under=(own or {}).get('tocs')):
                        result['counts'][row['state']] += 1
                        result['entries'].append({'id': None, **row})
                        result['problems'].append(row)
            except mods_engine.Cancelled:
                return {'cancelled': True}
            new_cache = {}
            for row, entry in zip(result['entries'], entries):
                if row.get('actual_size') is not None and row.get('sha256'):
                    target = os.path.abspath(os.path.join(root, *entry['path'].split('\\')))
                    try:
                        st = os.stat(target)
                    except OSError:
                        continue
                    new_cache[target] = {'size': st.st_size, 'mtime_ns': st.st_mtime_ns,
                                         'sha256': row['sha256']}
            try:
                folder = paths.app_dir(paths.CACHE, 'mods')
                cache_file = os.path.join(folder, 'hashes.json')
                tmp = cache_file + '.tmp'
                with open(tmp, 'w', encoding='utf-8') as f:
                    json.dump(new_cache, f, indent=1)
                durable.replace(tmp, cache_file)
            except OSError as err:
                c.host.log(f'The mod check cache could not be saved: {err}')
            plan = mods_engine.disk_plan(root, entries, paths.app_path(paths.BACKUPS, 'mods'),
                                         work=snapshot['totals'].get('fresh_bytes', 0))
            counts = result['counts']
            total = len(entries)
            status = 'stock' if counts.get('stock', 0) == total == len(result['entries']) else (
                'conflict' if (counts.get('missing', 0) or counts.get('different', 0) or counts.get('installed', 0))
                else 'unknown')
            return {'root': root, 'package_key': snapshot['package']['manifest_sha256'], 'counts': counts,
                    'entries': result['entries'], 'problems': result['problems'], 'status': status,
                    'signature': _entries_signature(root, entries),
                    'when': time.time(), 'plan': plan,
                    'own': mods_own.names(own['entries']) if own else []}

        def done(result):
            self._end()
            if not isinstance(result, dict):
                return
            if result.get('cancelled'):
                c.say('Cancelled. Nothing was changed.')
                return
            if result.get('blocked'):
                self.problem = result['blocked']
                self.check_result = None
                c.say(result['blocked'], 'caution')
                c.host.log('Check refused: ' + result['blocked'])
                return
            self.problem = ''
            self.check_result = {k: v for k, v in result.items() if k != 'plan'}
            if any(e['state'] in ('missing', 'different') for e in result.get('entries') or []):
                self.check_result['hint'] = self._hint(result['root'])
            counts = result['counts']
            total = sum(counts.values())
            diff = counts.get('missing', 0) + counts.get('different', 0)
            if counts.get('stock', 0) == total:
                c.say('Your game matches the stock version this mod needs. Ready to install.'
                      + (f" {_join_and(result['own'])} will be taken off first." if result.get('own') else ''), 'good')
            elif counts.get('installed', 0) or diff:
                state = self._compute_fast()['state']           # with a backup of this folder, Revert is the way back
                if state and state.get('status') == 'installing':
                    c.say(mods_engine.MSG_INSTALLING, 'caution')
                elif state:
                    c.say(mods_engine.MSG_OUTDATED if self._package_differs(state, snapshot)
                          else f"Check: {total - diff} of {total} files are as this mod leaves them.", 'caution' if diff else 'info')
                else:
                    c.say(_conflict_message(self.check_result, snapshot['entries']), 'caution')
            else:
                c.say(f"Check: {counts.get('stock', 0)} of {total} files match.", 'info')
            extra = []
            if counts.get('installed', 0):
                extra.append(f"{counts['installed']} installed")
            if diff:
                extra.append(f'{diff} differ')
            c.host.log(f"Check: {total} files, {counts.get('stock', 0)} stock" + (', ' + ', '.join(extra) if extra else ''))
        return self._job('check', 'Checking game files...', work, done)

    # --- apply and revert -----------------------------------------------------------------------------------------------
    def _why_cannot_apply(self, d):
        if self.package is None:
            return MSG_NO_PACKAGE
        if self.package_problem:
            return self.package_problem
        if d['unreadable']:
            return mods_engine.MSG_BACKUP_UNREADABLE
        if d['outdated']:
            return mods_engine.MSG_OUTDATED
        gate = d['gate']
        if gate['gate'] == 'refuse':
            if gate['code'] == 'installing':
                return mods_engine.MSG_INSTALLING
            return gate['message']
        if d['process_problem']:
            return d['process_problem']
        if not d['check']:
            return 'Press Check game first.'
        if d['status'] == 'conflict':
            return _conflict_message(d['check'], self.package['entries'])
        if d['status'] == 'installed':
            name = (d['state'] or {}).get('name', '')
            ver = (d['state'] or {}).get('version', '')
            return f'"{name}" {ver} is already installed by Overtime. Revert it first.'
        if self._choice_problem():
            return self._choice_problem()
        return 'Press Check game first.'

    def apply(self, choices=None):
        c = self.ctl
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        data = self._compute_fast()
        d = self._derive(data)
        if not d['can']['apply']:
            return self._refuse(self._why_cannot_apply(d))
        snap = self.package
        root = d['root']
        if not d['check'].get('own') and mods_own.half_done(root):      # with own edits named, taking them off repairs it
            return self._refuse(HINT_UNFINISHED)
        n = len(snap['entries'])
        lines = [f'This installs the mod into {root}. It replaces {n} game files. '
                 f'Original bytes are backed up first.']
        scan = self._scan()
        chosen, plan_keep, keep_lines = self._decide(scan, self._chosen(), choices)
        if scan is not None and scan['types'] and mods_part.problem(scan, chosen):
            if plan_keep and not chosen:
                self._ticked[scan['package']] = set()
                return self._refuse('Nothing to install: you kept every part of this package.')
            return self._refuse(mods_part.problem(scan, chosen))
        if scan is None or not scan['types']:
            lines.append(('The package has not been scanned' if scan is None else 'The scan did not recognise anything in it')
                         + ', so everything in it is installed, rosters and ratings too.')
        else:
            named = {True: [], False: []}
            for t in scan['types']:
                named[t['id'] in chosen].append(t['label'])
            lines.append(f"Installs: {_join_and(named[True])}.")
            if named[False]:
                lines.append(f"Stays original: {_join_and(named[False])}.")
        lines.extend(keep_lines)
        if d['check'].get('own'):
            lines.append(f"Overtime first takes its own edits off: {_join_and(d['check']['own'])}. "
                         'Afterwards this page offers to put them back.')
        lines.extend(data.get('warnings') or [])
        plan = d['plan']
        if plan:
            if plan['same_volume']:
                lines.append(f"Needs about {pcinfo.gb(plan['need_total'])} ({plan['need_total']:,} bytes) on that drive.")
                lines.append(f"Free space: {pcinfo.gb(plan['free_game'])} ({plan['free_game']:,} bytes).")
            else:
                lines.append(f"Needs about {pcinfo.gb(plan['need_game'])} ({plan['need_game']:,} bytes) on the game "
                             f"drive and {pcinfo.gb(plan['need_backup'])} ({plan['need_backup']:,} bytes) on the "
                             f"backup drive.")
                lines.append(f"Free space: {pcinfo.gb(plan['free_game'])} on the game drive and "
                             f"{pcinfo.gb(plan['free_backup'])} on the backup drive.")
        ident = c.shell.ask(f'Install "{snap["name"]}" {snap["version"]}?', lines,
                            [('Install', 'install', 'primary'), ('Cancel', 'cancel', 'plain')],
                            {'install': lambda: self._agreed(scan, set(chosen or ()), bool(d['check'].get('own')), plan_keep)})
        return {'asked': ident}

    def _agreed(self, scan, chosen, own, keep):
        if keep and scan is not None:
            self._ticked[scan['package']] = set(chosen)        # the ticks show what goes in
        return self._run_apply(scan, chosen, own, keep)

    def _run_apply(self, scan=None, chosen=(), own=False, keep=None):
        """`own`: the question said Overtime's own edits come off first; without that none of them is touched.
        `keep`: the player's answer about the scorebug and the tuner values ({'scorebug': 'keep'|'mod', 'tuner': ...})."""
        c = self.ctl
        snapshot = self.package

        def work():
            data = self._compute_fast(check_mode=True)
            root = data['root']
            if data['unreadable_current']:
                raise ModsError(mods_engine.MSG_BACKUP_UNREADABLE)
            if data['gate']['gate'] != 'ok':
                raise ModsError(data['gate']['message'], code=data['gate'].get('code', ''))
            pkg_path = snapshot['package']['path']
            mods_pkg.verify_package_identity(pkg_path, snapshot)
            package = mods_pkg.read_package(pkg_path)
            backups_dir = paths.app_dir(paths.BACKUPS, 'mods')
            build_roots = [b.root for b in c.builds.all()]
            gp = lambda: mods_engine.game_problem(root, build_roots=build_roots, processes=procs.processes,  # noqa: E731
                                                  program_path=patch_ctl.program_path)
            report = lambda text, progress=None, amount='': c.say(text, 'info', progress, amount)  # noqa: E731
            some = {}
            if scan is not None and scan['types']:
                if not suite_oodle.available():
                    suite_oodle.discover()
                skip = set() if mods_part.is_whole(scan, chosen) else mods_part.skipped_files(scan, chosen)
                if keep and keep.get('tuner') == 'keep':
                    patch = mods_scan._norm(mods_scan.PATCH_FILE)
                    skip |= {mods_scan._norm(rel) for rel in (scan.get('plain') or {}) if mods_scan._norm(rel) == patch}
                some = {'skip': skip,
                        'finish': lambda state, save, data: mods_part.leave_out(root, state, save, data, scan, chosen, say=report,
                                                                          cancelled=self._stop.is_set,
                                                                          even_portraits=bool(self._even_portraits))}
            plan = mods_engine.disk_plan(root, package['entries'], backups_dir,
                                         work=package['totals'].get('fresh_bytes', 0))
            if not plan['ok']:
                raise ModsError(plan['message'], code='disk')
            msg = gp()
            if msg:
                raise ModsError(msg, code='process')
            off = self._take_off(root) if own else ''
            try:
                result = mods_engine.apply(root, package, snapshot, backups_dir, report=report,
                                           cancelled=self._stop.is_set, game_problem=gp, **some)
                self._even_portraits = False
                result['root'] = root
                mods_own.forget_unfinished(root, package['entries'])
            except ModsError as err:
                if str(err).startswith((mods_part.MSG_CHANGED, mods_part.MSG_PROOF)):
                    self._drop_scan()               # it does not describe these files: the next try scans again
                back, lost = self._back_after_failure(root) if off else ([], [])
                raise self._with_off(err, off, back, lost) from err
            c.host.log(f"Mod backup: {result['backup_dir']}")
            c.host.log(_types_line(scan, chosen))
            try:
                state = mods_engine.find_states(root, backups_dir)['states'][0]
            except (IndexError, KeyError, OSError):
                state = None
            result['team_art'] = _team_art(state)
            for entry in package['entries']:
                if entry.get('mod_sha256'):
                    c.host.log(f"Installed {entry['path']} {entry['mod_sha256'][:12]}")
            result['own_off'] = off
            result['said'] = self._after_install(root, scan, keep or {}, report, install=state or {})
            return result

        def done(result):
            self.check_result = None
            self.problem = ''
            try:
                self._apply_fast(self._compute_fast(), log=True)
            except Exception:  # noqa: BLE001
                pass
            self._notify_suite('installed')
            scorebug = (result.get('said') or {}).get('recipe')
            if scorebug:
                try:
                    c.parts['putback']._tell_scorebug(c.parts['suite'], scorebug)
                except Exception as err:  # noqa: BLE001 (only what the Scorebug page says about the game)
                    c.host.log(f'The Scorebug page was not told: {err}')
            self._end()
            name = snapshot['name'] if snapshot else ''
            ver = snapshot['version'] if snapshot else ''
            c.say(f'Installed "{name}" {ver}: {result["files"]} files. Original bytes are backed up in '
                  f'{result["backup_dir"]}.' + _own_note(result.get('own_off')) + self._colours_note(result['root'])
                  + (MSG_ROSTERS_IN if result.get('team_art', True) else '') + ''.join(
                      f' {t}' for t in (result.get('said') or {}).get('text', ())),
                  'caution' if (result.get('said') or {}).get('failed') else 'good')
            c.host.log(f'Installed "{name}" {ver}: {result["files"]} files. Backup: {result["backup_dir"]}')
        return self._job('apply', 'Installing the mod...', work, done)

    def _after_install(self, root, scan, keep, report, install=''):
        """In the install's job, after the package is in: the player's own scorebug goes back when they keep theirs, and the
        mod's tuner values go into the Tuner when they take those. A failure here never undoes the install; it is said."""
        c, out = self.ctl, {'text': [], 'recipe': None, 'failed': False}
        if keep.get('scorebug'):
            try:
                self._own_scorebug(root, keep['scorebug'] == 'keep', report, out)
            except Exception as err:  # noqa: BLE001
                out['failed'] = True
                out['text'].append(f'Your own scorebug could not be written again ({err}). It is offered above on this page.')
        if keep.get('tuner') == 'mod':
            values = ((scan or {}).get('tuner') or {}).get('values') or []
            try:
                tuner_part = c.parts['tuner']
                key = self._install_key(install) if isinstance(install, dict) else str(install or '')
                taken, left, before = tuner_part.take(values, lambda part: report("Reading the game's settings...", part),
                                                     install=key)
                out['text'].append(f"{taken:,} of the mod's tuner values are in the build." if taken
                                   else "None of the mod's tuner values differ from what this game has or can take.")
                if left:
                    out['text'].append(f"Not taken: {', '.join(left[:8])}{f' and {len(left) - 8} more' if len(left) > 8 else ''}.")
                saved = str(getattr(tuner_part, 'last_before', '') or before)
                if saved and getattr(tuner_part, 'last_had', True):
                    out['text'].append(f'Your earlier tuning is kept in {saved}; Load on the Tuner page brings it back.')
                elif saved:
                    out['text'].append('There was no tuning before this mod; Revert can take its tuner values out again.')
            except Exception as err:  # noqa: BLE001
                out['failed'] = True
                out['text'].append(f"The mod's tuner values were not used: {err}")
        return out

    def _own_scorebug(self, root, keep, report, out):
        items = suite_keep.load_notice(root)['items']
        item = next((i for i in items if i['key'] == 'scorebug'), None)
        if item is None:
            return
        rest = [i for i in items if i['key'] != 'scorebug']
        if not keep:                                    # the mod's: no offer to write the player's over it
            suite_keep.save_notice(root, rest)
            suite_keep.tidy()
            return
        if item['cannot']:
            raise SuiteError(item['cannot'])
        c = self.ctl
        suite = c.parts['suite']
        suite._stop.clear()
        suite._ensure_oodle_job()
        suite_keep.again(root, item['recipe'], get_index=lambda: suite._index_for_job(root),
                         style_dir=suite._pref('style_dir', ''), progress=lambda *a: report('Writing your scorebug again...'),
                         cancelled=self._stop.is_set, build_roots=[b.root for b in c.builds.all()], known_index=suite._known_index)
        suite_keep.save_notice(root, rest)
        suite_keep.tidy()
        out['recipe'] = item['recipe']
        out['text'].append('Your own scorebug is in the game.')

    def _offer_meta(self, path):
        return path[:-len('.json')] + '.meta.json' if path.endswith('.json') else ''

    @staticmethod
    def _install_key(state):
        if not isinstance(state, dict):
            return str(state or '')
        where = str(state.get('dir') or '')
        if not where:
            return ''
        started = state.get('started')
        return f'{where}|{started}' if started is not None else where

    @staticmethod
    def _norm_install_key(value):
        text = str(value or '')
        if not text:
            return ''
        where, sep, rest = text.partition('|')
        return os.path.normcase(os.path.abspath(where)) + (sep + rest if sep else '')

    def _offer_for(self, state):
        """(before file, meta) of the tuner offer that belongs to this install state, else ('', {})."""
        try:
            folder = paths.app_path('tuner')
            names = os.listdir(folder)
        except OSError:
            folder, names = '', []
        want = self._norm_install_key(self._install_key(state))
        want_dir = want.partition('|')[0]
        for name in names:
            if not name.endswith('-before-mod.meta.json'):
                continue
            try:
                with open(os.path.join(folder, name), encoding='utf-8') as f:
                    meta = json.load(f)
            except (OSError, ValueError, RecursionError):
                continue
            if not isinstance(meta, dict):
                continue
            where = self._norm_install_key(meta.get('install'))
            if not want or not where:
                continue
            if '|' in want:
                if where != want:
                    continue
            elif where.partition('|')[0] != want_dir:
                continue
            before = os.path.join(folder, name[:-len('.meta.json')] + '.json')
            if os.path.isfile(before):
                return before, meta
        try:
            build = self.ctl.builds.current
        except Exception:  # noqa: BLE001
            build = None
        path = paths.app_path('tuner', f'{build.id}-before-mod.json') if build is not None else ''
        if path and os.path.isfile(path) and not os.path.isfile(self._offer_meta(path)):
            return path, {}
        return '', {}

    def _tuning_changed(self, meta):
        if not meta or not meta.get('build') or 'xml_sha' not in meta:
            return False
        try:
            build = self.ctl.builds.get(str(meta.get('build')))
        except Exception:  # noqa: BLE001
            build = None
        if build is None:
            return False
        from . import tuner
        path = os.path.join(build.user_dir, 'patches', tuner.FILE)
        try:
            with open(path, 'rb') as f:
                data = f.read()
        except OSError:
            data = b''
        return hashlib.sha256(data).hexdigest() != str(meta.get('xml_sha') or '')

    def _before_mod(self):
        """The file where TunerCtl.take kept the tuning from before a mod's values, or ''."""
        try:
            state = self._compute_fast().get('state') or ''
            path, _meta = self._offer_for(state)
            if path:
                return path
        except Exception:  # noqa: BLE001
            pass
        try:
            build = self.ctl.builds.current
        except Exception:  # noqa: BLE001
            return ''
        path = paths.app_path('tuner', f'{build.id}-before-mod.json') if build is not None else ''
        return path if path and os.path.isfile(path) else ''

    def revert(self):
        c = self.ctl
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        data = self._compute_fast()
        d = self._derive(data)
        if d['unreadable']:
            return self._refuse(mods_engine.MSG_BACKUP_UNREADABLE)
        state = d['state']
        if not state or not state.get('dir'):
            return self._refuse(mods_engine.MSG_NO_OVERTIME_STATE)
        if not d['root'] or not d['facts'].get('shape_ok'):
            return self._refuse(d['facts'].get('problem') or mods_engine.MSG_BAD_SHAPE)
        if d['process_problem']:
            return self._refuse(d['process_problem'])
        try:
            plan = mods_engine.disk_plan_revert(d['root'], state, state['dir'])
        except Exception as err:  # noqa: BLE001
            return self._refuse(str(err))
        if plan['largest_restore'] > 0 and not plan['ok']:
            return self._refuse(plan['message'])
        before, meta = self._offer_for(state)
        self._pending_revert = {'root': d['root'], 'dir': state['dir'], 'offer': before, 'offer_meta': meta}
        n = len(state.get('entries') or [])
        lines = [f"This restores {n} game files in {d['root']} from Overtime's backup."]
        on_top = mods_own.look(d['root'], float(state.get('started') or 0) or time.time())
        if on_top:
            lines.append(f"Overtime first takes off what it put on top of the mod: {_join_and(mods_own.names(on_top['entries']))}.")
        if before and meta.get('had') is False:
            lines.append("There was no tuning before this mod. Putting it back takes the mod's tuner values out of the "
                         f"build; the empty tuning is kept in {before}.")
        elif before:
            lines.append(f"The mod's tuner values stay unless you put your earlier ones back; they are kept in {before}.")
        if before and self._tuning_changed(meta):
            lines.append("You changed the tuning after this mod was installed; putting your earlier tuning back replaces "
                         'those changes.')
        buttons = [('Revert', 'revert', 'danger')]
        actions = {'revert': lambda: self._run_revert()}
        if before:
            buttons.append(('Revert and put my tuning back', 'revert_tuning', 'primary'))
            actions['revert_tuning'] = lambda: self._run_revert(restore=before)
        buttons.append(('Cancel', 'cancel', 'plain'))
        ident = c.shell.ask('Put the stock game files back?', lines, buttons, actions)
        return {'asked': ident}

    def _run_revert(self, restore=''):
        c = self.ctl
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')
        shown = dict(self._pending_revert or {})
        with c.lock:
            data = self._compute_fast()
            d = self._derive(data)
        if d['unreadable']:
            return self._refuse(mods_engine.MSG_BACKUP_UNREADABLE)
        state, root = d['state'], d['root']
        same_root = bool(root and shown.get('root') and
                         os.path.normcase(os.path.abspath(root))
                         == os.path.normcase(os.path.abspath(shown['root'])))
        if not shown or not state or not state.get('dir') or not same_root \
                or state['dir'] != shown.get('dir'):
            c.say('The mod backup changed. Press Revert again.', 'caution')
            return {'error': 'The mod backup changed. Press Revert again.'}
        captured = state

        def work():
            build_roots = [b.root for b in c.builds.all()]
            gp = lambda: mods_engine.game_problem(root, build_roots=build_roots, processes=procs.processes,  # noqa: E731
                                                  program_path=patch_ctl.program_path)
            report = lambda text, progress=None, amount='': c.say(text, 'info', progress, amount)  # noqa: E731
            msg = gp()
            if msg:
                raise ModsError(msg, code='process')
            off = self._take_off(root, since=float(captured.get('started') or 0) or time.time())
            try:
                result = mods_engine.revert(root, captured, captured['dir'], report=report,
                                            cancelled=self._stop.is_set, game_problem=gp,
                                            hash_file=mods_engine.hash_file)
            except ModsError as err:
                raise self._with_off(err, off) from err
            mods_own.forget_unfinished(root, captured.get('entries') or [])
            result['own_off'] = off
            result['team_art'] = _team_art(captured)
            if restore:
                try:
                    tuner_part = c.parts['tuner']
                    try:
                        tuner_part.kept_path = ''
                    except Exception:  # noqa: BLE001
                        pass
                    n = tuner_part.put_back(restore, lambda part: report('Putting your earlier tuning back...', part))
                    result['tuning'] = {'ok': True, 'n': n, 'kept': str(getattr(tuner_part, 'kept_path', '') or '')}
                except Exception as err:  # noqa: BLE001 (the game files are already back)
                    result['tuning'] = {'ok': False, 'error': str(err)}
            for rec in captured.get('entries') or []:
                c.host.log(f"Restored {rec['path']}")
            c.host.log(f"Put the stock game files back ({result['files']} files).")
            return result

        def done(result):
            self.check_result = None
            self.problem = ''
            try:
                data = self._compute_fast()
                self._apply_fast(data, log=True)
                snap = self.package
                if snap and data['root'] and len(snap['entries']) == len(captured.get('entries') or []) \
                        and [e['path'] for e in snap['entries']] == [e['path'] for e in captured['entries']]:
                    counts = {'stock': len(snap['entries']), 'installed': 0, 'missing': 0, 'different': 0}
                    rows = [{'id': e.get('id', i), 'path': e['path'], 'state': 'stock',
                             'exists': e['action'] != 'add', 'actual_size': e['stock_size'] if e['action'] != 'add' else None,
                             'sha256': e['stock_sha256'] if e['action'] != 'add' else None, 'why': 'stock file matches'}
                            for i, e in enumerate(snap['entries'])]
                    self.check_result = {'root': data['root'], 'package_key': snap['package']['manifest_sha256'],
                                  'counts': counts, 'entries': rows, 'problems': [], 'status': 'stock',
                                  'signature': _entries_signature(data['root'], snap['entries']),
                                  'when': time.time()}
            except Exception:  # noqa: BLE001
                pass
            self._notify_suite('reverted')
            self._end()
            tuning = result.get('tuning')
            before = shown.get('offer') or ''
            if not before or not os.path.isfile(before):
                before = ''             # no offer of this install: an earlier mod's tuning is not this one's
            extra = ''
            if tuning and tuning.get('ok'):
                extra = f" Your earlier tuner values are back ({tuning['n']:,})."
                if tuning.get('kept'):
                    extra += f" The tuning that was in the build is kept in {tuning['kept']}."
            elif tuning:
                extra = f" Your earlier tuner values could not be put back: {tuning['error']}"
            elif before:
                if (shown.get('offer_meta') or {}).get('had') is False:
                    extra = f" The mod's tuner values are still in the build; there was no tuning before it (kept in {before})."
                else:
                    extra = f" The mod's tuner values are still in the build; your earlier ones are kept in {before}."
            c.say(f"Put the stock game files back ({result['files']} files).{_own_note(result.get('own_off'))}{self._colours_note(root)}"
                  + (MSG_ROSTERS_OUT if result.get('team_art', True) else '') + extra,
                  'caution' if tuning and not tuning.get('ok') else 'good')
        return self._job('revert', 'Putting the stock game files back...', work, done)

    # --- shared action plumbing -----------------------------------------------------------------------------------------
    def _notify_suite(self, action):
        """Tell the Suite tab (when present) to drop stale caches and resync after apply/revert."""
        c = self.ctl
        setup = (getattr(c, 'parts', {}) or {}).get('setup')
        if hasattr(setup, 'forget_colour_look'):
            setup.forget_colour_look()
        try:
            suite = (getattr(c, 'parts', {}) or {}).get('suite')
        except Exception:  # noqa: BLE001
            suite = None
        if suite is None or not hasattr(suite, 'on_mods_changed'):
            return
        try:
            suite.on_mods_changed(action)
        except Exception as err:  # noqa: BLE001 (Suite sync must never fail the Mods job)
            try:
                c.host.log(f'Suite sync after mods {action} failed: {err}')
            except Exception:  # noqa: BLE001
                pass

    def cancel(self):
        self._stop.set()
        return None

    def open_backup(self):
        c = self.ctl
        d = self._derive(self._compute_fast())
        folder = ''
        if d['state'] and d['state'].get('dir'):
            folder = d['state']['dir']
        elif d['unreadable'] and d['unreadable'].get('dir'):
            folder = d['unreadable']['dir']
        if folder and os.path.isdir(folder):
            c.host.open_path(folder)
            return None
        return {'error': MSG_NO_BACKUP}

    def _push(self):
        self.ctl.changed('mods')

    def _end(self):
        self.run = ''
        self._push()

    def _refuse(self, why):
        self.ctl.say(why, 'caution')
        self.ctl.host.log(why)
        return {'error': why}

    def _job(self, kind, text, work, done):
        c = self.ctl
        if c.busy:
            return self._refuse(f'Wait for this to finish first: {c.busy}')

        def failed(message):
            self.problem = message
            try:
                self._apply_fast(self._compute_fast(), log=True)
            except Exception:  # noqa: BLE001
                pass
            self._end()
            c.say(message, 'info' if str(message).startswith('Cancelled.') else 'bad')
            c.host.log(message)

        self._stop.clear()
        self.problem = ''
        self.run = kind
        try:
            c.job(text, work, done, failed, expected=(ModsError,))
        except BaseException:
            self.run = ''
            raise
        c.changed('mods')
        return None
