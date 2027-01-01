"""The NHL 24 PC builds on this PC: where each is, its version, its saves and settings. Read only: nothing here writes
into a build's folder or starts a program.

The kinds, told apart by their files (all are shadPS4-based and call their program nhl24.exe):
    hilals        has NVIDIA's DLSS bridge (bbport_dlss.dll) beside nhl24.exe
    hajdeo        has none
    hajdeo-vram   the Tallcedar-native build: HajDEO v0.9.5 + hilals v1.0.2 + Utah Mammoth textures + this
                  project's memory fix, in ..\\emulator\\Tallcedar-native. It has the DLSS bridge too, so a marker
                  file (tallcedar-native.txt) tells it from hilals' build. It comes without a game: Settings points
                  it at another build's (game_path.txt)

Where they are looked for, first hit wins for each kind:
    1. OT24_HILALS_ROOT / OT24_HAJDEO_ROOT / OT24_VRAM_ROOT. When any is set, only these are used: tests and development
       never reach a real install.
    2. the folder picked in Settings (settings.json: builds.<id>.root)
    3. this app's own folder only: the subfolders beside OvertimeNHL24.exe (or beside `source` when run from
       source) and the downloaded ones in its `emulator` folder (Hajdeo-v*, Hilals-v*), the newest version of each
       kind. For hajdeo-vram: `emulator\\Tallcedar-native`, or `emulator\\dist` where it was up to 0.2.0 (find_vram
       says which). The builds live inside this folder, so the app is self-contained and looks at no other folder on
       the PC by itself.

On Windows a build always uses the folder `user` beside its nhl24.exe, and %APPDATA%\\shadPS4 when there is none
(src/common/path_util.cpp; NHLPORT_USER_DIR is read on Linux only). So a build without it must never be started.

A build's user folder stays its own: the two must not share a shader cache. docs/CONTRACT.md "builds".
"""
import ctypes
import os
import re
import struct
import sys
from dataclasses import asdict, dataclass

from .procs import GAME_EXE

TITLE_ID = 'CUSA37933'
LAUNCHER_EXE = 'launcher.exe'
DLSS_BRIDGE = 'bbport_dlss.dll'
TALL_NATIVE = 'tallcedar-native.txt'   # marks the Tallcedar-native build (HajDEO + hilals + memory fix) beside nhl24.exe
VRAM = 'hajdeo-vram'
SHOP = 'emulator'                      # the folder of the app's own builds
TALL_DIR = 'Tallcedar-native'          # no version in the name: a newer release is unpacked over it, with its saves in it
TALL_OLD = 'dist'                      # its name up to 0.2.0; a player's copy stays there, saves and all
MOVED = 'ot24-moved.json'              # in TALL_DIR\\user: saves and settings were copied over from TALL_OLD
DOWNLOADED = re.compile(r'(hajdeo|hilals)-v\d[^\\/]*', re.IGNORECASE)     # a downloaded build's folder in SHOP
IDS = ('hilals', 'hajdeo', VRAM)
LABELS = {'hilals': 'Hilals', 'hajdeo': 'Hajdeo', VRAM: 'Tallcedar-native'}
ABOUT = {'hilals': 'DLSS, output up to 4K and ultrawide, up to 144 FPS', 'hajdeo': 'FSR, 60 FPS',
         VRAM: 'HajDEO 0.9.5 + hilals 1.0.2 + Utah Mammoth + our memory fix: DLSS, up to 144 FPS, PS4 Pro, texture overrides'}
ENV = {'hilals': 'OT24_HILALS_ROOT', 'hajdeo': 'OT24_HAJDEO_ROOT', VRAM: 'OT24_VRAM_ROOT'}
RUNTIME = ('msvcp140.dll', 'msvcp140_atomic_wait.dll', 'vcruntime140.dll', 'vcruntime140_1.dll')     # both packages bring these
DLSS_FILE = 'nvngx_dlss.dll'
TITLES = {'CUSA37933': 'US', 'CUSA37934': 'EU'}
_VERSION = re.compile(r'v?(\d+\.\d+(?:\.\d+)*)')


@dataclass(frozen=True)
class Build:
    id: str             # 'hilals' | 'hajdeo' | 'hajdeo-vram'
    label: str          # what the player reads
    root: str           # the folder nhl24.exe is in
    exe: str
    version: str        # '1.0.2' ('' when unknown)
    version_from: str   # 'exe' (the program's own file version) | 'folder' (its name) | ''
    user_dir: str       # config.json, saves, textures; never shared between builds
    config: str         # user\\config.json (it may not exist yet)
    save_dir: str       # ...\\savedata\\CUSA37933 (it may not exist yet)
    eboot: str          # the game's eboot.bin ('' when there is none)

    @property
    def name(self):
        return self.label

    @property
    def playable(self):
        return bool(self.eboot)

    def as_dict(self):
        return {**asdict(self), 'name': self.name, 'playable': self.playable, 'about': ABOUT[self.id]}


def _file_version(path):
    """The file version written in an exe (read, never run): '1.0.2', or ''. A fourth part of 0 is dropped."""
    if os.name != 'nt':
        return ''
    try:
        lib = ctypes.WinDLL('version')
        size = lib.GetFileVersionInfoSizeW(ctypes.c_wchar_p(path), None)
        if not size:
            return ''
        data = ctypes.create_string_buffer(size)
        if not lib.GetFileVersionInfoW(ctypes.c_wchar_p(path), 0, size, data):
            return ''
        value, length = ctypes.c_void_p(), ctypes.c_uint()
        if not lib.VerQueryValueW(data, ctypes.c_wchar_p('\\'), ctypes.byref(value), ctypes.byref(length)):
            return ''
        words = ctypes.cast(value, ctypes.POINTER(ctypes.c_uint32))
        if length.value < 16 or words[0] != 0xFEEF04BD:
            return ''
        parts = [words[2] >> 16, words[2] & 0xFFFF, words[3] >> 16, words[3] & 0xFFFF]
    except (OSError, AttributeError, ValueError):
        return ''
    if not any(parts):
        return ''
    return '.'.join(map(str, parts[:3] if parts[3] == 0 else parts))


def version_key(text):
    """A version as numbers, for comparing: version_key('v1.0.2') > version_key('0.9.5'). () for none."""
    m = _VERSION.search(str(text or ''))
    return tuple(int(n) for n in m.group(1).split('.')) if m else ()


def kind_of(root):
    """'hilals', 'hajdeo', 'hajdeo-vram' (the Tallcedar-native build), or None when the folder has no nhl24.exe, or one that must
    not be used (workshop)."""
    if not root or workshop(root) or not os.path.isfile(os.path.join(root, GAME_EXE)):
        return None
    if os.path.isfile(os.path.join(root, TALL_NATIVE)):
        return VRAM
    return 'hilals' if os.path.isfile(os.path.join(root, DLSS_BRIDGE)) else 'hajdeo'


def workshop(root):
    """Is this a folder of the memory fix's workshop (`emulator`) that is not one of the app's builds? Its nhl24.exe files are
    old, unreviewed or unsafe ones (emulator\\records, emulator\\build): never used, not even when picked by hand. The builds:
    Tallcedar-native, dist (its old name) and the downloaded Hajdeo-v* and Hilals-v*."""
    path = os.path.normcase(os.path.realpath(root))
    allowed = {os.path.normcase(TALL_DIR), os.path.normcase(TALL_OLD)}
    for parent in _parents():
        shop = os.path.normcase(os.path.realpath(os.path.join(parent, SHOP)))
        if (path + os.sep).startswith(shop + os.sep):
            rest = path[len(shop) + 1:]
            if rest not in allowed and not DOWNLOADED.fullmatch(rest):
                return True
    return False


def _eboot(root, user_dir):
    """The eboot.bin the build plays, looked up as src/main.cpp does: the first line of user\\game_path.txt, then
    game\\eboot.bin, then GAME_FILE\\uroot beside or above the build. '' for none."""
    for path in (named_game(user_dir), os.path.join('game', 'eboot.bin'),
                 os.path.join('..', 'GAME_FILE', 'uroot', 'eboot.bin'),
                 os.path.join('..', '..', 'GAME_FILE', 'uroot', 'eboot.bin')):
        path = os.path.normpath(os.path.join(root, path)) if path else ''
        if path and os.path.isfile(path):
            return path
    return ''


def named_game(user_dir):
    """What the first line of user\\game_path.txt says, or ''."""
    try:
        with open(os.path.join(user_dir, 'game_path.txt'), encoding='utf-8-sig') as f:
            return f.readline().strip()
    except (OSError, UnicodeDecodeError):
        return ''


def _sfo(path):
    """{key: text} of a param.sfo, {} when it cannot be read."""
    try:
        with open(path, 'rb') as f:
            d = f.read(1 << 16)
        magic, _version, keys, data, count = struct.unpack_from('<4s4I', d)
        if magic != b'\0PSF':
            return {}
        out = {}
        for i in range(count):
            key, kind, size, _room, at = struct.unpack_from('<HHIII', d, 20 + 16 * i)
            if kind == 0x0204:
                name = d[keys + key:d.index(b'\0', keys + key)].decode()
                out[name] = d[data + at:data + at + size].split(b'\0')[0].decode('utf-8', 'replace')
        return out
    except (OSError, ValueError, struct.error):
        return {}


def game_info(eboot):
    """{folder, title, region, version, update} of the game an eboot.bin belongs to. version: its param.sfo's; update: the
    one in <game>-UPDATE or <game>-patch beside it, which the emulator lays over the game ('' for none)."""
    if not eboot:
        return {'folder': '', 'title': '', 'region': '', 'version': '', 'update': ''}
    folder = os.path.dirname(eboot)
    own = _sfo(os.path.join(folder, 'sce_sys', 'param.sfo'))
    update = next((v for tail in ('-UPDATE', '-patch')
                   if (v := _sfo(os.path.join(folder + tail, 'sce_sys', 'param.sfo')).get('APP_VER'))), '')
    title = own.get('TITLE_ID', '')
    return {'folder': folder, 'title': title, 'region': TITLES.get(title, ''), 'version': own.get('APP_VER', ''), 'update': update}


def missing_files(build):
    """The DLLs the build needs and cannot find: neither beside nhl24.exe nor in Windows' own folder."""
    system = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32')
    out = [n for n in RUNTIME if not any(os.path.isfile(os.path.join(d, n)) for d in (build.root, system))]
    if os.path.isfile(os.path.join(build.root, DLSS_BRIDGE)) and not os.path.isfile(os.path.join(build.root, DLSS_FILE)):
        out.append(DLSS_FILE)
    return out


def _save_dir(user_dir):
    """The NHL 24 save folder: user 1000's, or the only other user's that has one."""
    home = os.path.join(user_dir, 'home')
    usual = os.path.join(home, '1000', 'savedata', TITLE_ID)
    if os.path.isdir(usual):
        return usual
    try:
        others = [os.path.join(home, n, 'savedata', TITLE_ID) for n in sorted(os.listdir(home))]
    except OSError:
        return usual
    others = [p for p in others if os.path.isdir(p)]
    return others[0] if len(others) == 1 else usual


def read(root, ident=None):
    """The Build in `root`, or None when there is none. `ident`: the kind asked for; None: whichever it is."""
    root = os.path.abspath(root) if root else ''
    kind = kind_of(root)
    if kind is None:
        return None
    ident = ident or kind
    exe = os.path.join(root, GAME_EXE)
    version, source = _file_version(exe), 'exe'
    if not version:
        m = _VERSION.search(os.path.basename(root))
        version, source = (m.group(1), 'folder') if m else ('', '')
    user = os.path.join(root, 'user')
    return Build(id=ident, label=LABELS[ident], root=root, exe=exe, version=version, version_from=source, user_dir=user,
                 config=os.path.join(user, 'config.json'), save_dir=_save_dir(user), eboot=_eboot(root, user))


def _parents():
    """The one folder whose subfolders may be builds: this app's own folder. The folder of the packed exe
    (Overtime-NHL24\\OvertimeNHL24.exe), or, run from source, the folder that holds `source`. Nothing above it is
    searched: the builds live inside this folder."""
    if getattr(sys, 'frozen', False):
        here = os.path.dirname(os.path.abspath(sys.executable))
    else:
        here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    return [here] if here and os.path.dirname(here) != here else []


def app_folder():
    """The folder this app lives in: the one with OvertimeNHL24.exe, or the one above `source` when run from source."""
    parents = _parents()
    return parents[0] if parents else ''


def scan(parents=None):
    """{id: Build}: the newest build of each kind directly under `parents` and in their `emulator` folders. Of two of the
    same version the one directly under the folder (where 0.2.0 put them) stays."""
    found = {}
    tall = {os.path.normcase(os.path.join(os.sep + SHOP, n)) for n in (TALL_DIR, TALL_OLD)}
    for parent in _parents() if parents is None else parents:
        for folder in (parent, os.path.join(parent, SHOP)):
            try:
                names = sorted(os.listdir(folder))
            except OSError:
                continue
            for name in names:
                build = read(os.path.join(folder, name))
                if build and any(os.path.normcase(build.root).endswith(t) for t in tall):
                    continue                    # the memory fix: find_vram's
                if build and (build.id not in found or version_key(build.version) > version_key(found[build.id].version)):
                    found[build.id] = build
    return found


def _any_file(folder):
    return any(names for _top, _dirs, names in os.walk(folder))


def has_saves(user_dir):
    """Is there a save of NHL 24, any user's, in this user folder?"""
    home = os.path.join(user_dir, 'home')
    try:
        users = os.listdir(home)
    except OSError:
        return False
    return any(_any_file(os.path.join(home, n, 'savedata', TITLE_ID)) for n in users)


def _used(user_dir):
    """Has the player done anything here that a release does not ship: a save, a chosen game, textures?"""
    return (has_saves(user_dir) or os.path.isfile(os.path.join(user_dir, 'game_path.txt'))
            or _any_file(os.path.join(user_dir, 'texture_override')))


def _tall(parent):
    """(Tallcedar-native, dist) of one app folder, '' for one without nhl24.exe."""
    return tuple(root if os.path.isfile(os.path.join(root, GAME_EXE)) else ''
                 for root in (os.path.join(parent, SHOP, TALL_DIR), os.path.join(parent, SHOP, TALL_OLD)))


def find_vram(parents=None):
    """The folder of the build with the memory fix in this app's own folder, or ''.

    A release unpacked over 0.2.0 leaves both `emulator\\dist` (with the player's saves) and `emulator\\Tallcedar-native`.
    The old one is used until its saves were copied over (tallmove), so that nothing ever seems lost."""
    for parent in _parents() if parents is None else parents:
        new, old = _tall(parent)
        if new and old:
            mine, theirs = os.path.join(new, 'user'), os.path.join(old, 'user')
            if os.path.isfile(os.path.join(mine, MOVED)):
                return new
            if has_saves(theirs):
                return old
            return new if has_saves(mine) or not _used(theirs) else old
        if new or old:
            return new or old
    return ''


def to_move(parents=None):
    """(old folder, new folder) while the old Tallcedar-native folder has things of the player's that were not copied into
    the new one; else None."""
    for parent in _parents() if parents is None else parents:
        new, old = _tall(parent)
        if new and old and not os.path.isfile(os.path.join(new, 'user', MOVED)) and _used(os.path.join(old, 'user')):
            return old, new
    return None


class Builds:
    """ctl.builds. The list is read once and again at refresh(); picks are remembered in settings.json."""

    def __init__(self, ctl, parents=None):
        self.ctl = ctl
        self._parents = parents
        self._found = {}
        self.refresh()

    def refresh(self):
        """Look at the disk again. Returns the list."""
        prefs = self.ctl.prefs.get('builds') or {}
        fixed = {i: os.environ.get(ENV[i], '') for i in IDS if ENV[i] in os.environ}
        found, scanned = {}, None
        for ident in IDS:
            if fixed:
                build = read(fixed.get(ident), ident)
            else:
                build = read((prefs.get(ident) or {}).get('root'), ident)
                if build is None and ident == VRAM:
                    build = read(find_vram(self._parents), ident)
                if build is None:
                    scanned = scan(self._parents) if scanned is None else scanned
                    build = scanned.get(ident)
            if build is not None:
                found[ident] = build
        self._found = found
        return self.all()

    def all(self):
        """[Build] found on this PC, hilals first."""
        return [self._found[i] for i in IDS if i in self._found]

    def get(self, ident):
        """The Build, or None."""
        return self._found.get(ident)

    @property
    def current(self):
        """The build Play starts and whose saves are edited: the picked one, else the memory-fix build when it is there,
        else the first found, else None. The memory-fix build is the default one."""
        return self._found.get(self.ctl.prefs.get('build')) or self._found.get(VRAM) or next(iter(self.all()), None)

    def pick(self, ident):
        """Make `ident` the current build (remembered). ValueError when it is not on this PC. Does not ask about
        unsaved edits and does not close the open roster: use ctl.pick_build."""
        if ident not in self._found:
            raise ValueError('That build is not on this PC.')
        self.ctl.remember(build=ident)
        return self._found[ident]

    def set_root(self, ident, root):
        """The player chose a build's folder: checked and remembered. ValueError in plain words otherwise."""
        if ident not in IDS:
            raise ValueError('There is no such build.')
        kind = kind_of(root)
        if root and workshop(root):
            raise ValueError('That folder holds test versions of the memory fix, which are not safe to play. Pick emulator\\Tallcedar-native.')
        if kind is None:
            raise ValueError(f'There is no {GAME_EXE} in that folder.')
        ok = (kind == ident) if ident != VRAM else kind in ('hajdeo', VRAM)
        if not ok:
            raise ValueError(f'That folder holds the {LABELS[kind]} build, not {LABELS[ident]}.')
        self.ctl.remember(builds={**(self.ctl.prefs.get('builds') or {}), ident: {'root': os.path.abspath(root)}})
        self.refresh()
        return self._found[ident]
