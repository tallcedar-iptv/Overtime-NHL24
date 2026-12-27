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
