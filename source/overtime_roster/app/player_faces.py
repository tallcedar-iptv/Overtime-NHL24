"""A player's face picture from the game's own files, or a clear "no face". Reading only.

The picture is ui/textures/common/playerportraits/p<number>; the number is the roster's lOnr, and SvcL says there is one.
A number alone is not proof: a mod can put a new player's picture at an old player's number (Center Ice puts Celebrini's
over Shayne Corson's). A roster made with that mod, shown on a game without it, then names a picture of somebody else.
So a face is shown only when the databases of THIS game give that number to this player (by name, or by player id).
That holds with the mod installed too: its databases name the numbers its pictures sit at.

Reading the game takes seconds, so Faces.ask never waits: a thread does the reading and the page asks again.
"""
import collections
import json
import os
import threading
import time
import unicodedata

from . import mods_photos, paths, suite_gen4b, suite_legacy, suite_t3db, suite_texture
from .suite_common import write_atomic

SLOT = 'ui/textures/common/playerportraits/p{}'
NO_PORTRAIT = 'The roster has no face picture for this player.'
NOT_IN_GAME = 'The game files have no face picture with this number.'
NOT_HIS = "The game's face picture with this number belongs to somebody else, or cannot be checked."
UNREADABLE = 'The face picture could not be read from the game files.'
KEEP = 200                  # pictures held in memory
WAITING = 12                # requests held: the newest, older ones are asked again when they still matter
RETRY_AFTER = 30            # seconds until a failed read is tried again
SCHEMA = 2


def folded(name):
    """A name as compared: without case, accents, spaces and punctuation."""
    text = unicodedata.normalize('NFKD', str(name or '')).casefold()
    return ''.join(c for c in text if c.isalnum())


def people(raw):
    """[(folded name, birth year, player id, picture number or 0, True when nobody else has this name and year)]."""
    table = suite_t3db._table_map(raw)['ubPc']
    at = {short: (kind, off, bits) for short, kind, off, bits in table.fields}

    def get(row, field):
        kind, off, bits = at[field]
        start = table.rows + row * table.row_size + off // 8
        if kind == 0:
            return raw[start:start + bits // 8].split(b'\0')[0].decode('utf-8', 'replace')
        value = int.from_bytes(raw[start:start + (off % 8 + bits + 7) // 8], 'little')
        return value >> (off % 8) & ((1 << bits) - 1)

    rows = [(folded(get(r, 'HdeP') + get(r, 'QbMR')), get(r, 'qFnd'), get(r, 'wBIz'),
             get(r, 'lOnr') if get(r, 'SvcL') else 0) for r in range(table.count)]
    count = collections.Counter(row[:2] for row in rows)
    return [(*row, count[row[:2]] == 1) for row in rows]


def _read_known(root, index, oodle):
    """The people of each of the game's five databases, the main one first."""
    lists = []
    cache_dir = paths.app_path(paths.CACHE, 'suite', 'legacy')
    for path in suite_t3db.DB_LEGACY.values():
        try:
            lists.append(people(suite_legacy.read_legacy(str(root), index, path, oodle=oodle, cache_dir=cache_dir)))
        except Exception:  # noqa: BLE001
            continue
    if not lists:
        raise ValueError('No game database could be read.')
    return lists


def owners_of(lists):
    """{number: {'names': set, 'ids': set}} of every player with a picture."""
    out = {}
    for name, _year, pid, number, _one in (row for rows in lists for row in rows):
        if number:
            owner = out.setdefault(number, {'names': set(), 'ids': set()})
            owner['names'].add(name)
            owner['ids'].add(pid)
    return out


def _cached(path, key, read):
    """read() as lists of people, kept on disk for `key`."""
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
        if data['schema'] == SCHEMA and data['key'] == key:
            return [[(str(n), int(y), int(i), int(a), bool(o)) for n, y, i, a, o in rows] for rows in data['people']]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    found = read()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        write_atomic(path, json.dumps({'schema': SCHEMA, 'key': key, 'people': found}).encode('utf-8'))
    except OSError:
        pass
    return found


def _package_file(state):
    return paths.app_path(paths.CACHE, 'suite', f"photos-{state['package']['manifest_sha256'][:24]}.json")


def package_people(root, *, oodle=None, read=True, cancelled=None):
    """The people of the installed mod package's own databases when its rosters were left out, else []. They take half a
    minute to read the first time; read=False: only what an earlier read kept."""
    state = mods_photos.installed(root)
    if state is None:
        return []

    def look():
        if not read:
            raise LookupError
        folder = paths.app_dir(paths.CACHE, 'mods')
        return [people(raw) for raw in mods_photos.databases(root, state, folder, oodle=oodle, cancelled=cancelled)]
    try:
        return _cached(_package_file(state), state['package']['manifest_sha256'], look)
    except LookupError:
        return []


def owners(root, index, key, *, oodle=None, lists=False):
    """Who each picture number belongs to, kept on disk for this state of the game files (`key`). Where the installed
    package says whose picture a number holds, that counts: the pictures are its. lists=True: the people instead, the
    package's first."""
    own = _cached(paths.app_path(paths.CACHE, 'suite', 'faces.json'), key, lambda: _read_known(root, index, oodle))
    try:
        mod = package_people(root, read=False)
    except Exception:  # noqa: BLE001  what the game itself says is enough
        mod = []
    return mod + own if lists else {**owners_of(own), **owners_of(mod)}


def _usual_gap(pairs):
    """How many years the databases' birth years are ahead of the roster's (Overtime shifts a roster's years)."""
    gaps = collections.Counter(theirs - mine for mine, theirs in pairs)
    return gaps.most_common(1)[0][0] if sum(gaps.values()) >= 20 else 0


def find_photos(players, lists, pictures):
    """{player id: picture number} for the players without a picture whom the databases give one.

    players: [(id, name, birth year, number, has one)]. The same player is the same id and name, or a name and birth year
    that only one player has on both sides. A number somebody else of the roster uses is left alone."""
    mine = [(pid, folded(name), year, number, flag) for pid, name, year, number, flag in players if folded(name)]
    count = collections.Counter((name, year) for _pid, name, year, _n, _f in mine)
    used = {number for _pid, _name, _year, number, flag in mine if flag}
    out = {}
    for rows in lists:
        by_id = {row[2]: row for row in rows}
        by_name = {row[:2]: row for row in rows if row[4]}
        gap = _usual_gap([(year, by_id[pid][1]) for pid, name, year, _n, _f in mine
                          if pid in by_id and by_id[pid][0] == name])
        for pid, name, year, _number, flag in mine:
            if flag or pid in out:
                continue
            row = by_id.get(pid)
            if row is None or row[0] != name:
                row = by_name.get((name, year + gap)) if count[name, year] == 1 else None
            if row and row[3] and row[3] not in used and SLOT.format(row[3]) in pictures:
                out[pid] = row[3]
                used.add(row[3])
    return out


def link_photos(roster, lists, pictures):
    """Give the players of an open roster their pictures: one undoable edit, not saved. Returns the Edit."""
    def work(world):
        found = find_photos([(pid, world.name(pid), world.bio(pid, 'qFnd'), world.bio(pid, 'lOnr'),
                              world.bio(pid, 'SvcL')) for pid in world.named()], lists, pictures)
        for pid, number in found.items():
            world.set_bio(pid, 'lOnr', number)
            world.set_bio(pid, 'SvcL', 1)
        n = len(found)
        return (f"{n:,} player{'s' if n != 1 else ''} got a photo that is in the game.",
                [f'{world.name(pid)}: photo {number}' for pid, number in found.items()], list(found))
    return roster._edit('photos', work)


def trusted(known, number, pid, name):
    """True when the game's databases give picture `number` to this player."""
    owner = known.get(number)
    return bool(owner) and (folded(name) in owner['names'] or pid in owner['ids'])


def face(root, index, known, player, *, oodle=None):
    """{'png': bytes or None, 'why': ''}. player: {id, name, number (lOnr), flag (SvcL)}. May raise on a damaged game."""
    if not player['flag']:
        return {'png': None, 'why': NO_PORTRAIT}
    slot = SLOT.format(player['number'])
    if slot not in (index.get('res') or {}):
        return {'png': None, 'why': NOT_IN_GAME}
    if not trusted(known, player['number'], player['id'], player['name']):
        return {'png': None, 'why': NOT_HIS}
    return {'png': suite_texture.preview_png(root, index, slot, oodle=oodle)['png'], 'why': ''}


class Faces:
    """Answers at once from a small cache; one thread reads what is missing, the newest request first.

    index_for(root) -> the game's texture index; prepare() runs before a read (it finds the Oodle library)."""

    def __init__(self, index_for, prepare=None):
        self.index_for, self.prepare = index_for, prepare
        self.lock = threading.Lock()
        self.done = collections.OrderedDict()       # request -> (answer, when it may be tried again; 0: for good)
        self.waiting = []                           # requests, newest last
        self.thread = self.reading = None            # reading: the request the thread is on
        self._known = (None, None, None)            # key, index, owners

    def ask(self, root, player, *, read=True):
        """The answer {'png', 'why'}, or None while it is being read. read=False: only what is in the cache."""
        try:
            key = suite_gen4b.index_key(root)
        except Exception:  # noqa: BLE001
            return {'png': None, 'why': UNREADABLE}
        request = (root, key, player['id'], player['number'], player['flag'], player['name'])
        with self.lock:
            answer, again = self.done.get(request, (None, 0))
            if answer and not (again and time.monotonic() >= again):
                self.done.move_to_end(request)
                return answer
            if read and request != self.reading:
                if request in self.waiting:
                    self.waiting.remove(request)
                self.waiting = (self.waiting + [request])[-WAITING:]
                if self.thread is None:
                    self.thread = threading.Thread(target=self._work, daemon=True, name='faces')
                    self.thread.start()
        return None

    def forget(self):
        """Who owns which picture was read anew: every answer is looked up again."""
        with self.lock:
            self.done.clear()
            self._known = (None, None, None)

    def _read(self, request):
        root, key, pid, number, flag, name = request
        if self.prepare:
            self.prepare()
        if self._known[0] != (root, key):
            index = self.index_for(root)
            self._known = (root, key), index, owners(root, index, key)
        _key, index, known = self._known
        return face(root, index, known, {'id': pid, 'number': number, 'flag': flag, 'name': name})

    def _work(self):
        while True:
            with self.lock:
                if not self.waiting:
                    self.thread = None
                    return
                request = self.reading = self.waiting.pop()
            try:
                answer, again = self._read(request), 0
            except Exception:  # noqa: BLE001  a missing or damaged file is "no face", never an error on the page
                answer, again = {'png': None, 'why': UNREADABLE}, time.monotonic() + RETRY_AFTER
            with self.lock:
                self.reading = None
                self.done[request] = answer, again
                self.done.move_to_end(request)
                while len(self.done) > KEEP:
                    self.done.popitem(last=False)
