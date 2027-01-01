"""The Suite's Tuner page, as the app sees it at its start: names only. tuner.py does the work and is imported when the page is
first opened, so nothing of it can slow or break the app's start or another tab. docs/CONTRACT.md "Tuner"."""
import threading

from .registry import Part


class TunerCtl(Part):
    SLICES = {'suite_tuner': 'view'}
    CALLS = {'suite_tuner_open': 'open', 'suite_tuner_list': 'rows', 'suite_tuner_set': 'set', 'suite_tuner_reset': 'reset',
             'suite_tuner_reset_all': 'reset_all', 'suite_tuner_apply': 'apply', 'suite_tuner_save': 'save',
             'suite_tuner_load': 'load', 'suite_tuner_preset': 'preset'}

    def __init__(self, ctl):
        super().__init__(ctl)
        self._making = threading.Lock()
        self.tuner = None
        self.kept_path = ''
        self.last_before = ''
        self.last_had = False

    def page(self):
        with self._making:
            if self.tuner is None:
                from . import tuner
                self.tuner = tuner.Tuner(self.ctl)
            return self.tuner

    def view(self):
        return self.tuner.view() if self.tuner else {'state': 'unread'}

    def build_changed(self):
        if self.tuner:
            self.tuner.moved = True         # the page asks again; nothing is read here

    def _meta_path(self, path):
        return path[:-len('.json')] + '.meta.json' if path.endswith('.json') else path + '.meta.json'

    def _write_meta(self, path, data):
        import json

        from . import settings
        settings.save_text(json.dumps(data), self._meta_path(path))

    def _read_meta(self, path):
        import json
        try:
            with open(self._meta_path(path), encoding='utf-8') as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError, RecursionError):
            return {}

    def _xml_sha(self, xml):
        import hashlib
        try:
            with open(xml, 'rb') as f:
                return hashlib.sha256(f.read()).hexdigest()
        except OSError:
            return ''

    def take(self, values, progress=None, install=''):
        """A mod package's single tuner values ([{'name', 'value'}]) go into the current build, in place of the tuning there.
        Returns (how many, the names this game's Tuner cannot take, the file the earlier tuning was kept in or '').
        Call it inside a job: it reads the game file. ValueError or TunerError with a plain sentence when it cannot."""
        import os

        from . import configfile, settings, tuner
        self.last_before, self.last_had = '', False
        page = self.page()
        place = tuner.locate(self.ctl.builds.current)
        catalog, entries = tuner.read(place, progress)
        by = {}
        for e in entries:
            by.setdefault(e.setting.code or e.setting.name, []).append(e.setting)
        taken, left = {}, []
        for row in values:
            name = str(row.get('name') or '')
            found = by.get(name) or []
            if len(found) != 1:                 # not in this game, or a name the game uses twice
                left.append(name)
                continue
            try:
                value = tuner.number(found[0], str(row.get('value')))
            except (ValueError, OverflowError):
                left.append(name)
                continue
            if value != found[0].value:
                taken[found[0].key] = value
        if not taken:
            return 0, left, ''
        with page.lock:
            data, rev = configfile.load(place.xml)
            kept, before = tuner.paths.app_path('tuner', f'{place.build.id}.json'), ''
            mine = tuner.tuner_scan.applied(catalog, data.decode('utf-8', 'replace')) if data is not None else None
            try:
                if os.path.isfile(kept):
                    with open(kept, encoding='utf-8') as f:
                        mine = tuner.parse(f.read(tuner.LARGEST), catalog, place.version)[0]
            except (OSError, ValueError):
                pass
            had, mine = bool(mine), mine or {}
            tuner.paths.app_dir('tuner')
            path = tuner.paths.app_path('tuner', f'{place.build.id}-before-mod.json')
            saved = settings.save_text(tuner.dump(mine, place.version), path)
            if saved:
                if had:
                    before = path
                self._write_meta(path, {'install': str(install or ''), 'build': place.build.id, 'had': had,
                                        'applied': {k: tuner.short(v) for k, v in taken.items()}, 'xml_sha': ''})
            tuner.write_file(place, catalog, taken, rev)
            tuner.paths.app_dir('tuner')
            settings.save_text(tuner.dump(taken, place.version), kept)
            if saved:
                meta = self._read_meta(path)
                meta['xml_sha'] = self._xml_sha(place.xml)
                self._write_meta(path, meta)
                self.last_before, self.last_had = path, had
            page.state, page.place, page.catalog, page.under = 'unread', None, None, {}     # read again when shown
            page.draft, page.applied = {}, {}
            page.gen += 1
        page._show()
        return len(taken), left, before

    def put_back(self, path, progress=None):
        """Put the earlier tuning kept in `path` back into the build it came from (after a mod is reverted).
        Returns how many values. ValueError, TunerError or SettingsError with a plain sentence when it cannot."""
        import os
        import time

        from . import configfile, settings, tuner
        self.kept_path = ''
        try:
            with open(path, encoding='utf-8-sig') as f:
                text = f.read(tuner.LARGEST + 1)
        except (OSError, UnicodeDecodeError) as err:
            raise ValueError(f'The earlier tuning file could not be read ({err}).') from None
        if len(text) > tuner.LARGEST:
            raise ValueError(tuner.MSG_FILE)
        meta = self._read_meta(path)
        build = None
        bid = str(meta.get('build') or '')
        if not bid:
            base = os.path.basename(path)
            if base.endswith('-before-mod.json'):
                bid = base[:-len('-before-mod.json')]
        if bid:
            try:
                build = self.ctl.builds.get(bid)
            except Exception:  # noqa: BLE001
                build = None
        if build is None:
            build = self.ctl.builds.current
        page = self.page()
        place = tuner.locate(build)
        catalog, entries = tuner.read(place, progress)
        values, left, moved = tuner.parse(text, catalog, place.version)
        with page.lock:
            data, rev = configfile.load(place.xml)
            current = tuner.tuner_scan.applied(catalog, data.decode('utf-8', 'replace')) if data is not None else {}
            current = current or {}
            tuner.paths.app_dir('tuner')
            keep_path = tuner.paths.app_path('tuner', f'{place.build.id}-before-put-back-{time.time_ns()}.json')
            if not settings.save_text(tuner.dump(current, place.version), keep_path):
                raise ValueError('The tuning in the build could not be kept, so nothing was changed.')
            self.kept_path = keep_path
            tuner.write_file(place, catalog, values, rev)
            tuner.paths.app_dir('tuner')
            kept = tuner.paths.app_path('tuner', f'{place.build.id}.json')
            if not settings.save_text(tuner.dump(values, place.version), kept):
                page.ctl.host.log('The Tuner could not keep the changes for the next start.')
            for old in (path, self._meta_path(path)):
                try:
                    os.remove(old)
                except OSError:
                    pass
            page.state, page.place, page.catalog, page.under = 'unread', None, None, {}
            page.draft, page.applied = {}, {}
            page.gen += 1
        page._show()
        return len(values)

    def open(self):
        return self.page().open()

    def rows(self, filters=None):
        return self.page().rows(filters)

    def set(self, key, value):
        return self.page().set(key, value)

    def reset(self, key):
        return self.page().reset(key)

    def preset(self, ident, on=True):
        return self.page().preset(ident, on)

    def reset_all(self):
        return self.page().reset_all()

    def apply(self):
        return self.page().apply()

    def save(self, folder=''):
        return self.page().save(folder)

    def load(self, path=''):
        return self.page().load(path)
