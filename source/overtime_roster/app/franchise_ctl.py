"""The Franchise view under Roster: read a copy of a Franchise save, never the save itself.

`FranchiseCtl` lists the `BeAGM<n>` folders of the current build, copies only DATA and INDEX into the
app's cache folder, reads the copy with nhl24_core.franchise.open_folder and keeps it until another save
is picked or the app closes. It shows a club's current players, its drafted players not on its roster
(Prospects) and the players whose rights it holds (Rights), plus a search over every club. It is read
only: the one action that writes a file is Export CSV, into a folder the player picks. While NHL 24 runs
the copy may be old, so the page says so.
"""
from __future__ import annotations

import csv
import datetime
import io
import os
import shutil
import tempfile

from nhl24_core import codec, franchise, slots

from . import durable, paths, procs
from .controller import Busy
from .registry import Part
from .roster_ctl import norm
from .shell import friendly_date
from .sheets_ctl import free_path, inside

SCOPES = ('club', 'prospects', 'rights')
SCOPE_LABELS = {'club': 'Club', 'prospects': 'Prospects', 'rights': 'Rights'}
NO_BUILD = 'No NHL 24 build was found, so there are no Franchise saves to show.'
NO_SAVES = '{label} has no Franchise saves yet; start one in NHL 24 and come back.'
NO_SLOT = 'That Franchise save is not there any more.'
NO_VIEW = 'Open a Franchise save first.'
COPY_FAILED = 'The Franchise save could not be copied to read it; the disk may be full or the save may be in use.'
SAVE_NOTHING = 'Change a player first.'
SAVE_NO_SFO = 'This Franchise save has no sce_sys/param.sfo, so a copy cannot be named.'
SAVE_BAD_SFO = "The save's param.sfo could not be read, so a copy cannot be named."
SAVE_NO_SLOT = 'No free Franchise slot is left. Delete one in NHL 24 first.'
SAVE_BUSY = 'Wait for the current action to finish, then try again.'
SAVE_CHANGED = 'This Franchise was played since you opened it. Open it again first.'
CSV_HEADERS = ['id', 'first', 'last', 'club', 'age', 'overall', 'contract_years', 'contract_amount',
               'draft_year', 'draft_round', 'draft_pick', 'draft_club', 'rights']


def _save_rows(build):
    """[{slot, label, modified, modified_text, backup, backup_of, club, problem}] of the build's Franchise folders.

    Own saves come first, newest first, then the game's backups, newest first, and unreadable saves last.  The
    save itself says whether it is a backup (IsBackup, CurrentSaveId), never its slot number.  An unreadable
    save stays in the list with a one-sentence problem so the player can see why it was not opened.
    """
    if build is None:
        return []
    try:
        names = os.listdir(build.save_dir)
    except OSError:
        return []
    rows = []
    for name in names:
        if not slots.FRANCHISE.fullmatch(name):
            continue
        folder = os.path.join(build.save_dir, name)
        try:
            if not os.path.isdir(folder) or slots.is_link(folder):
                continue
            stamps = []
            for leaf in ('DATA', 'INDEX'):
                leaf_path = os.path.join(folder, leaf)
                if os.path.exists(leaf_path):
                    stamps.append(os.path.getmtime(leaf_path))
            when = max(stamps) if stamps else os.path.getmtime(folder)
        except OSError:
            when = 0
        problem = ''
        try:
            info = franchise.save_info(folder)
        except franchise.FranchiseError as err:
            info = {'is_backup': False, 'backup_of': None, 'club': ''}
            problem = str(err)
        date = friendly_date(when) if when else ''
        if problem:
            label = f'{name} · unreadable'
        elif info['is_backup']:
            label = f'Backup of Franchise Mode {info["backup_of"] + 1} · {date}'
        else:
            club = info.get('club') or ''
            title = slots.franchise_title(name)
            label = f'{title} · {club} · {date}' if club else f'{title} · {date}'
        rows.append({'slot': name, 'modified': when, 'modified_text': slots.when(when) if when else '',
                     'label': label, 'backup': bool(info.get('is_backup')),
                     'backup_of': info.get('backup_of'), 'club': info.get('club') or '', 'problem': problem})
    rows.sort(key=lambda x: (bool(x['problem']), x['backup'], -x['modified'], x['slot']))
    return rows


def _value(fact):
    return {'value': fact.value, 'how': fact.how}


def _club_fact(fact):
    return {'name': fact.value.name if fact.value is not None else None, 'how': fact.how}


def _player_row(player):
    draft_how = player.draft_year.how
    draft_club = player.draft_club.value
    return {
        'i': player.index,
        'name': player.name.value,
        'first': player.first_name,
        'last': player.last_name,
        'position': _value(player.position),
        'club': _club_fact(player.club),
        'age': _value(player.age),
        'overall': _value(player.overall),
        'years': _value(player.contract_years),
        'amount': _value(player.contract_amount),
        'rights': _club_fact(player.rights),
        'draft': {'year': player.draft_year.value, 'round': player.draft_round.value,
                  'pick': player.draft_pick.value, 'club': draft_club.name if draft_club is not None else None,
                  'how': draft_how},
    }


class FranchiseCtl(Part):
    SLICES = {'franchise': 'view'}
    CALLS = {'franchise_view': 'set_view', 'franchise_list': 'refresh_saves', 'franchise_open': 'open',
             'franchise_pick_club': 'pick_club', 'franchise_search': 'search', 'franchise_rows': 'rows',
             'franchise_export': 'export', 'franchise_change': 'change', 'franchise_drop_change': 'drop_change',
             'franchise_save_copy': 'save_copy'}

    def __init__(self, ctl):
        super().__init__(ctl)
        self.view_name = 'roster'
        self.saves = []
        self.fr = None
        self.slot = None
        self.copy_dir = None
        self.load_id = 0
        self.club = None
        self.scope = 'club'
        self.query = ''
        self.warning = ''
        self.problem = ''
        self.changes = {}           # index -> {index, name, old, new, fields} not saved yet
        self.saving = False
        self.saved_slot = ''
        self._cache = (None, [])
        self._pending_open = None

    # --- running game and saves list (under ctl.lock) ----------------------------------------------------------------
    def _note_running(self):
        try:
            running = procs.game_running()
        except OSError:
            self.warning = 'Windows did not say whether NHL 24 is running. This view may be old.'
        else:
            self.warning = 'NHL 24 is running. This view may be old.' if running else ''

    def _refresh_locked(self):
        build = self.ctl.builds.current
        self.saves = _save_rows(build)
        self._note_running()
        if self.fr is None and not self.saves:
            self.problem = NO_BUILD if build is None else NO_SAVES.format(label=build.label)

    def started(self):
        self._clean_cache()

    def _clean_cache(self, keep=()):
        """Remove view-* and copy-* folders left by a killed run (the live view is kept)."""
        root = paths.app_path(paths.CACHE, 'franchise')
        try:
            names = os.listdir(root)
        except OSError:
            return
        for name in names:
            if name in keep or not name.startswith(('view-', 'copy-')):
                continue
            path = os.path.join(root, name)
            try:
                if slots.is_link(path) or not os.path.isdir(path):
                    continue
            except OSError:
                continue
            shutil.rmtree(path, ignore_errors=True)

    # --- the view ---------------------------------------------------------------------------------------------------
    def set_view(self, which='roster'):
        c = self.ctl
        if which not in ('roster', 'franchise'):
            return
        with c.lock:
            self.view_name = which
            if which == 'franchise':
                self._refresh_locked()
                need = self.fr is None
            else:
                self._pending_open = None
                need = False
        c.changed('franchise')
        if need:
            self.open(None)

    def refresh_saves(self):
        with self.ctl.lock:
            self._refresh_locked()
        self.ctl.changed('franchise')

    def _clubs_locked(self):
        if self.fr is None:
            return []
        return sorted(self.fr.clubs, key=lambda x: (x.name.casefold(), x.number))

    def _rows_key_locked(self):
        if self.fr is None:
            return ''
        return f'{self.load_id}|{self.scope}|{self.club}|{self.query}'

    def _filtered_locked(self):
        key = self._rows_key_locked()
        if not key:
            return []
        if self._cache[0] == key:
            return self._cache[1]
        fr = self.fr
        if self.query:
            words = norm(self.query).split()
            found = [p for p in fr.players
                     if all(w in norm(f'{p.first_name} {p.last_name}') for w in words)]
        elif self.scope == 'prospects':
            found = [p for p in fr.players
                     if p.draft_club.value is not None and p.draft_club.value.number == self.club
                     and (p.club.value is None or p.club.value.number != self.club)]
        elif self.scope == 'rights':
            found = [p for p in fr.players
                     if p.rights.value is not None and p.rights.value.number == self.club]
        else:
            found = [p for p in fr.players
                     if p.club.value is not None and p.club.value.number == self.club]
        found.sort(key=lambda p: (p.last_name.casefold(), p.first_name.casefold(), p.index))
        rows = [_player_row(p) for p in found]
        self._cache = (key, rows)
        return rows

    def view(self):
        c = self.ctl
        with c.lock:
            clubs = self._clubs_locked()
            return {
                'view': self.view_name,
                'saves': [{'slot': s['slot'], 'label': s['label'], 'modified_text': s['modified_text'],
                           'backup': s.get('backup', False), 'backup_of': s.get('backup_of'),
                           'club': s.get('club', ''), 'problem': s.get('problem', '')}
                          for s in self.saves],
                'loaded': self.fr is not None,
                'busy': bool(c.busy),
                'slot': self.slot if self.fr is not None else None,
                'season': self.fr.season_date.isoformat() if self.fr is not None else '',
                'clubs': [{'number': x.number, 'name': x.name} for x in clubs],
                'club': self.club if self.fr is not None else None,
                'scope': self.scope,
                'scopes': [{'value': s, 'label': SCOPE_LABELS[s]} for s in SCOPES],
                'query': self.query,
                'count': len(self._filtered_locked()),
                'rows_key': self._rows_key_locked(),
                'warning': self.warning,
                'problem': self.problem,
                'changes': [{'index': c['index'], 'name': c['name'], 'old': c['old'],
                             'new': c['new'], 'fields': c['fields']} for c in self.changes.values()],
                'saving': self.saving,
                'saved_slot': self.saved_slot,
            }

    def rows(self):
        with self.ctl.lock:
            return {'key': self._rows_key_locked(), 'rows': self._filtered_locked()}

    # --- opening a save copy ----------------------------------------------------------------------------------------
    def _refuse(self, text, tone='caution'):
        with self.ctl.lock:
            self.problem = text
        self.ctl.say(text, tone)
        self.ctl.changed('franchise')
        return {'refused': text}

    def open(self, slot=None, _skip_ask=False):
        c = self.ctl
        build = c.builds.current
        if build is None:
            return self._refuse(NO_BUILD)
        with c.lock:
            saves = _save_rows(build)
            self.saves = saves
            self._note_running()
            if slot is None:
                readable = [x for x in saves if not x.get('problem')]
                own = [x for x in readable if not x.get('backup')]
                pick = own[0] if own else (readable[0] if readable else None)
                if pick is not None:
                    chosen, missing = pick['slot'], None
                elif not saves:
                    chosen, missing = None, NO_SAVES.format(label=build.label)
                else:
                    chosen, missing = None, saves[0].get('problem') or NO_SAVES.format(label=build.label)
            else:
                row = next((x for x in saves if x['slot'] == slot), None) \
                    if isinstance(slot, str) and slots.FRANCHISE.fullmatch(slot) else None
                if row is None:
                    chosen, missing = None, NO_SLOT
                elif row.get('problem'):
                    chosen, missing = None, row['problem']
                else:
                    chosen, missing = slot, None
            if chosen is None:
                self.problem = missing
                text = missing
                tone = 'bad' if slot is not None else 'caution'
                self._pending_open = None
            else:
                text, tone = '', 'caution'
                self.problem = ''
            ask = bool(self.changes and self.fr is not None and slot is not None and not _skip_ask)
        c.changed('franchise')
        if chosen is None:
            c.say(text, tone)
            return {'refused': text}
        if ask:
            return c.shell.ask_unsaved('open another Franchise save',
                                       go=lambda: self.open(slot, _skip_ask=True))
        if c.busy:
            with c.lock:
                self._pending_open = chosen
            c.changed('franchise')
            return {'waiting': True}

        data, index = os.path.join(build.save_dir, chosen, 'DATA'), os.path.join(build.save_dir, chosen, 'INDEX')
        with c.lock:
            keep = os.path.basename(self.copy_dir) if self.copy_dir else None

        def work():
            dest = None
            try:
                self._clean_cache((keep,) if keep else ())
                root = paths.app_dir(paths.CACHE, 'franchise')
                dest = tempfile.mkdtemp(prefix='view-', dir=root)
                if slots.is_link(os.path.dirname(data)):
                    raise franchise.FranchiseError('That Franchise save is a link to another folder, so it was not read.')
                for name, source in (('DATA', data), ('INDEX', index)):
                    shutil.copyfile(source, os.path.join(dest, name))
                return franchise.open_folder(dest), dest
            except franchise.FranchiseError:
                if dest:
                    shutil.rmtree(dest, ignore_errors=True)
                raise
            except OSError as err:
                if dest:
                    shutil.rmtree(dest, ignore_errors=True)
                raise franchise.FranchiseError(COPY_FAILED, detail=str(err)) from err

        def done(result):
            fr, dest = result
            old = None
            with c.lock:
                now = c.builds.current
                if now is None or now.id != build.id:
                    shutil.rmtree(dest, ignore_errors=True)
                    return
                old, self.copy_dir = self.copy_dir, dest
                self.fr, self.slot = fr, chosen
                self.load_id += 1
                self.problem = ''
                self.changes, self.saving, self.saved_slot = {}, False, ''
                self.scope, self.query = 'club', ''
                self._cache = (None, [])
                clubs = self._clubs_locked()
                current = {p.club.value.number for p in fr.players if p.club.value is not None}
                self.club = next((x.number for x in clubs if x.number in current), clubs[0].number if clubs else None)
                self._note_running()
            if old and old != dest:
                shutil.rmtree(old, ignore_errors=True)
            c.host.log(f'Read Franchise save {chosen}.')
            c.say(f'{chosen} is open.', 'good')
            c.changed('franchise')

        def failed(message):
            with c.lock:
                self.problem = message
                row = next((x for x in self.saves if x['slot'] == chosen), None)
                if row is not None and not row.get('problem'):
                    row['problem'] = message
                    row['label'] = f'{chosen} · unreadable'
                self._note_running()
            c.say(message, 'bad')
            c.changed('franchise')

        try:
            c.job('Reading the Franchise...', work, done, failed, expected=(franchise.FranchiseError,))
        except Busy:
            with c.lock:
                self._pending_open = chosen
            c.changed('franchise')
            return {'waiting': True}
        with c.lock:
            self._pending_open = None
        c.changed('franchise')
        return {'ok': True}

    def idle(self):
        c = self.ctl
        with c.lock:
            chosen, self._pending_open = self._pending_open, None
        if chosen:
            self.open(chosen)

    def build_changed(self):
        c = self.ctl
        with c.lock:
            old, self.copy_dir = self.copy_dir, None
            self.fr = None
            self.slot = None
            self.load_id += 1
            self.club, self.scope, self.query = None, 'club', ''
            self.saves = []
            self.problem = ''
            self.warning = ''
            self.changes, self.saving, self.saved_slot = {}, False, ''
            self._cache = (None, [])
            self.view_name = 'roster'
            self._pending_open = None
        if old:
            shutil.rmtree(old, ignore_errors=True)

    def shutdown(self):
        with self.ctl.lock:
            old, self.copy_dir = self.copy_dir, None
            self._pending_open = None
        if old:
            shutil.rmtree(old, ignore_errors=True)
        self._clean_cache()

    def drafts(self):
        with self.ctl.lock:
            n = len(self.changes)
        if not n:
            return ''
        return '1 Franchise change not saved yet.' if n == 1 else f'{n} Franchise changes not saved yet.'

    # --- picks and search --------------------------------------------------------------------------------------------
    def pick_club(self, number):
        c = self.ctl
        try:
            wanted = int(number)
        except (TypeError, ValueError):
            return
        changed, move = False, False
        with c.lock:
            if self.fr is None or not any(x.number == wanted for x in self.fr.clubs):
                return
            if self.club != wanted or self.query:
                self.club = wanted
                self.query = ''
                self._cache = (None, [])
                changed = True
            move = c.team != wanted
        if move:
            c.rail.pick_team(wanted)
        if changed:
            c.changed('franchise')

    def search(self, text='', scope=None):
        c = self.ctl
        with c.lock:
            if self.fr is None:
                return
            self.query = ' '.join(str(text or '').split())[:60]
            if scope in SCOPES:
                self.scope = scope
            self._cache = (None, [])
        c.changed('franchise')

    # --- changing a copy ---------------------------------------------------------------------------------------------
    def change(self, index=None, years=None, amount=None, rights=None):
        c = self.ctl
        with c.lock:
            fr = self.fr
            if fr is None:
                return self._refuse(NO_VIEW, 'bad')
            if c.busy or self.saving:
                return self._refuse(SAVE_BUSY, 'bad')
            try:
                checked = franchise.check_edit(fr, index, years, amount, rights)
            except franchise.FranchiseError as err:
                return self._refuse(str(err), 'bad')
            fields = [k for k in ('years', 'amount', 'rights') if checked['old'][k] != checked['new'][k]]
            self.changes[index] = {**checked, 'fields': fields}
            self.problem, self.saved_slot = '', ''
        c.changed('franchise')
        return {'ok': True}

    def drop_change(self, index=None):
        c = self.ctl
        with c.lock:
            if self.fr is None:
                return self._refuse(NO_VIEW, 'bad')
            if c.busy or self.saving:
                return self._refuse(SAVE_BUSY, 'bad')
            try:
                key = int(index)
            except (TypeError, ValueError):
                return {'ok': True}
            if key in self.changes:
                del self.changes[key]
                self.problem, self.saved_slot = '', ''
        c.changed('franchise')
        return {'ok': True}

    def save_copy(self):
        c = self.ctl
        with c.lock:
            if self.fr is None:
                return self._refuse(NO_VIEW, 'bad')
            if not self.changes:
                return self._refuse(SAVE_NOTHING, 'bad')
            if c.busy or self.saving:
                return self._refuse(SAVE_BUSY, 'bad')
            build = c.builds.current
            if build is None:
                return self._refuse(NO_BUILD, 'bad')
            fr, slot, savedata = self.fr, self.slot, build.save_dir
            edits = [{'index': x['index'], 'years': x['new']['years'], 'amount': x['new']['amount'],
                      'rights': x['new']['rights']} for x in self.changes.values()]
            self.problem, self.saved_slot = '', ''
        try:
            slots.refuse_while_playing()
        except slots.SaveError as err:
            return self._refuse(str(err), 'bad')
        try:
            with open(os.path.join(savedata, slot, 'INDEX'), 'rb') as f:
                now_index = f.read()
            with open(os.path.join(savedata, slot, 'DATA'), 'rb') as f:
                now_data = f.read()
        except OSError:
            return self._refuse(NO_SLOT, 'bad')
        if fr.raw is None or fr.raw != (now_index, now_data):
            return self._refuse(SAVE_CHANGED, 'bad')
        name = slots.free_franchise(savedata)
        if name is None:
            return self._refuse(SAVE_NO_SLOT, 'bad')
        with c.lock:
            if c.busy or self.saving:
                return self._refuse(SAVE_BUSY, 'bad')
            self.saving = True
        c.changed('franchise')

        def work():
            stage = None
            try:
                root = paths.app_dir(paths.CACHE, 'franchise')
                stage = tempfile.mkdtemp(prefix='copy-', dir=root)
                source = os.path.join(savedata, slot)
                if slots.is_link(source):
                    raise franchise.FranchiseError('That Franchise save is a link to another folder, so it was not copied.')
                for cur, dirs, files in os.walk(source):
                    rel = os.path.relpath(cur, source)
                    target_dir = stage if rel == os.curdir else os.path.join(stage, rel)
                    os.makedirs(target_dir, exist_ok=True)
                    for d in dirs:
                        if slots.is_link(os.path.join(cur, d)):
                            raise franchise.FranchiseError('That Franchise save holds a link to another folder, so it was not copied.')
                    for leaf in files:
                        src = os.path.join(cur, leaf)
                        if slots.is_link(src):
                            raise franchise.FranchiseError('That Franchise save holds a link to another folder, so it was not copied.')
                        shutil.copyfile(src, os.path.join(target_dir, leaf))
                index_bytes, data_bytes, report = franchise.pack_edits(fr, edits, name)
                for leaf, raw in (('DATA', data_bytes), ('INDEX', index_bytes), ('NAME', name.encode('ascii'))):
                    with open(os.path.join(stage, leaf), 'wb') as f:
                        f.write(raw)
                sfo = os.path.join(stage, 'sce_sys', 'param.sfo')
                if not os.path.isfile(sfo) or slots.is_link(sfo):
                    raise franchise.FranchiseError(SAVE_NO_SFO)
                try:
                    with open(sfo, 'rb') as f:
                        raw = f.read()
                    patched = codec.patch_sfo(raw, {'SAVEDATA_DIRECTORY': name,
                                                    'MAINTITLE': slots.franchise_title(name)})
                except Exception as err:
                    raise franchise.FranchiseError(SAVE_BAD_SFO, detail=str(err)) from err
                with open(sfo, 'wb') as f:
                    f.write(patched)
                    f.flush()
                    os.fsync(f.fileno())

                def verify(folder):
                    franchise.verify_copy(folder, fr, edits, packed=(index_bytes, data_bytes, report))

                target = slots.put_franchise_copy(stage, savedata, name, verify=verify)
                return target, report
            finally:
                if stage:
                    shutil.rmtree(stage, ignore_errors=True)

        def done(result):
            target, report = result
            with c.lock:
                self.saving = False
                self.changes = {}
                self.saved_slot = name
                self.problem = ''
                self._refresh_locked()
            c.host.log(f'Saved Franchise copy {name} with {len(report["edits"])} changed player(s).')
            c.say(f'Saved as {name}.', 'good')
            c.changed('franchise')

        def failed(message):
            with c.lock:
                self.saving = False
                self.problem = message
                self._note_running()
            c.say(message, 'bad')
            c.changed('franchise')

        try:
            c.job('Saving a copy...', work, done, failed,
                  expected=(franchise.FranchiseError, slots.SaveError))
        except Busy:
            with c.lock:
                self.saving = False
            c.changed('franchise')
            return {'busy': True}
        c.changed('franchise')
        return {'ok': True}

    # --- CSV export -------------------------------------------------------------------------------------------------
    def csv_text(self, fr):
        out = io.StringIO()
        w = csv.writer(out, lineterminator='\n')
        w.writerow(CSV_HEADERS)
        for p in fr.players:
            def val(f):
                return '' if f.value is None else f.value
            draft_club = p.draft_club.value
            rights = p.rights.value
            w.writerow([val(p.id), p.first_name, p.last_name, p.club.value.name if p.club.value else '',
                        val(p.age), val(p.overall), val(p.contract_years), val(p.contract_amount),
                        val(p.draft_year), val(p.draft_round), val(p.draft_pick),
                        draft_club.name if draft_club is not None else '',
                        rights.name if rights is not None else ''])
        return out.getvalue()

    def export(self, folder=None):
        c = self.ctl
        with c.lock:
            fr, slot = self.fr, self.slot
        if fr is None or not slot:
            return self._refuse(NO_VIEW)
        if folder is None:
            folder = c.host.pick(True)
            if folder is None:
                return {'type': True}
            if not folder:
                return {'cancelled': True}
        folder = str(folder).strip().strip('"')
        if not os.path.isabs(folder) or not os.path.isdir(folder):
            return self._refuse('That folder is not there. Pick another one.')
        if any(inside(folder, b.root) for b in c.builds.all()):
            return self._refuse('That folder is inside a game build. Pick one of your own, like Documents.')
        text = self.csv_text(fr)
        count = len(fr.players)

        def work():
            safe = ''.join(ch if ch.isalnum() or ch in ' -_()' else ' ' for ch in f'Franchise {slot}').strip() or 'Franchise'
            path = free_path(folder, f'{safe} {datetime.date.today().isoformat()}', '.csv')
            temp = path + '.tmp'
            try:
                with open(temp, 'w', encoding='utf-8', newline='') as f:
                    f.write(text)
                    f.flush()
                    os.fsync(f.fileno())
                durable.replace(temp, path)
            except OSError as err:
                try:
                    os.remove(temp)
                except OSError:
                    pass
                raise franchise.FranchiseError(f'The CSV could not be written there: {err.strerror or err}.',
                                               detail=str(err)) from err
            return path

        def done(path):
            c.host.log(f'Exported {count} players to {path}.')
            c.say(f'{count} players written to {os.path.basename(path)}.', 'good')
            c.changed('franchise')

        def failed(message):
            c.say(message, 'bad')
            c.changed('franchise')

        c.job('Writing the CSV...', work, done, failed, expected=(franchise.FranchiseError,))
        c.changed('franchise')
        return {'ok': True}
