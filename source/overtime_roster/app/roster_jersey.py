"""Which jersey of the game the Roster card shows the back of, for a player without a face picture: the team's home jersey.

Only the game's texture index is read (the folder names say whose jersey is which), not its databases. The model itself is
what the preview server answers for the key (suite_jersey3d.py). Reading only, and never in the caller's thread.
"""
import threading
import time
from types import SimpleNamespace

from . import suite_gen4b, suite_jersey3d, suite_jerseys

NEWEST = ('adidas', 'rbk', 'nineties')
RETRY_AFTER = 30            # seconds until a failed read is tried again


def home_slot(slots, teams, number):
    """The colour sheet of a team's home jersey, newest make first; ''. slots: suite_jerseys.picture_slots of the index;
    teams: {number: (name, league)} as suite_jerseys.team_folders takes it."""
    places = suite_jerseys.team_folders(teams, slots).get(number, ())
    return next((slots[place + (make, 'home')] for make in NEWEST for place in places if place + (make, 'home') in slots), '')


class Jerseys:
    """ask() answers from what it read before; one thread reads the rest. index_for(root) -> the game's texture index;
    prepare() runs before a read (it finds the Oodle library)."""

    def __init__(self, index_for, prepare=None):
        self.index_for, self.prepare = index_for, prepare
        self.lock = threading.Lock()
        self.found = {}                 # request -> what suite_jersey3d.offer takes, '' for no jersey
        self.failed = {}                # request -> when it may be tried again
        self.waiting = []               # requests, newest last
        self.thread = self.reading = None
        self._slots = (None, None, None)        # (root, index key), index, slots

    def ask(self, root, number, name, league, *, read=True):
        """The key of the team's jersey, '' when it has none, None while it is looked up."""
        try:
            key = suite_gen4b.index_key(root)
        except Exception:  # noqa: BLE001
            return ''
        request = (root, key, number, name, league)
        with self.lock:
            found = self.found.get(request)
            if found is None and self.failed.get(request, 0) > _now():
                return ''
            if found is None:
                if read and request != self.reading:
                    if request in self.waiting:
                        self.waiting.remove(request)
                    self.waiting = (self.waiting + [request])[-4:]
                    if self.thread is None:
                        self.thread = threading.Thread(target=self._work, daemon=True, name='roster-jersey')
                        self.thread.start()
                return None
        return suite_jersey3d.SERVICE.offer(found) if found else ''

    def _read(self, request):
        root, key, number, name, league = request
        if self.prepare:
            self.prepare()
        if self._slots[0] != (root, key):
            index = self.index_for(root)
            self._slots = (root, key), index, suite_jerseys.picture_slots(index.get('res') or {})
        _key, index, slots = self._slots
        slot = home_slot(slots, {number: (name, SimpleNamespace(key=league))}, number)
        return (root, index, slot, key) if slot else ''

    def _work(self):
        while True:
            with self.lock:
                if not self.waiting:
                    self.thread = self.reading = None
                    return
                request = self.reading = self.waiting.pop()
            try:
                found = self._read(request)
            except Exception:  # noqa: BLE001  a missing or damaged file is "no jersey", never an error on the page
                with self.lock:
                    self.failed[request] = _now() + RETRY_AFTER
            else:
                with self.lock:
                    self.found[request] = found
            with self.lock:
                self.reading = None


def _now():
    return time.monotonic()
