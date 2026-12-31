"""Start the TallCedar terminal: pi with only Overtime's actions and skills.

The protection is in the command line, so a test reads it word for word:
- `--no-builtin-tools`: no read, bash, edit or write. The model has no shell and cannot open or change files.
- `--no-extensions` then `-e builtin:mcp -e <ours>`: no extension of the player's, only MCP and our own.
- `--no-skills` then `--skill <ours>` (and the extension's `guide` tool, which reads only those guides), `--no-prompt-templates`, `--no-themes` then `--theme <ours>`,
  `--no-context-files` (no AGENTS.md or CLAUDE.md), `--no-approve` (no project files of the folder it starts in).
- `--agent-dir` and `--session-dir` in Overtime's own folder, so the player's own pi stays as it is.
  pi's sign-in (`/login`) is kept there too. Nothing is copied from the player's own pi.

The terminal's own files and the guides are not part of Overtime either: fetch.py gets them when the player asks.
pi is not part of Overtime. `check_pi()` says how to get it, or that it is too old, in a plain sentence; `install_pi()` gets it from npm
into Overtime's own folder, only after the player pressed Get pi.

The key: the player types it in pi's own /login, inside the terminal, and pi keeps it in agent/auth.json. Overtime never opens that
file. It reads only ready.json, which the terminal writes after its first good answer: the service, the model and whether it sees
pictures. `sign_out()` deletes the key file without opening it.
"""
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from ...app import assistant_ctl, paths, procs
from . import fetch

THEME_NAME = 'tallcedar'
TITLE = 'TallCedar Terminal'
FOLDER = fetch.FOLDER         # in the app's own folder: pack/ (downloaded), agent/ and sessions/
SERVER = 'overtime'          # tools are named mcp__overtime__<action>

MIN_PI = (1, 11, 0)          # tried with 1.11.0 on Windows and 1.12.0 on Linux
TRIED = ((1, 11, 0), (1, 12, 0))
PACKAGE = '@earendil-works/pi-coding-agent'
GET_PI = f'npm install -g {PACKAGE}'
INSTALL = '1.11.0'           # what Get pi installs: the version tried on Windows
PI_PAGE = 'https://pi.dev'   # pi's own page, as the terminal's /help names it
READY = 'ready.json'         # written by the terminal (extension/tallcedar.ts), never a key
ASK = 'ask.txt'              # a prepared question for the terminal's input line, read once by the terminal
KEYS = 'auth.json'           # pi's own key file in agent/: deleted by sign_out(), never opened by Overtime

MSG_NO_NODE = 'pi needs Node.js, a free program, and it is not on this PC. Install Node.js, then press Check again.'
MSG_OFFLINE = 'pi could not be downloaded. Check the internet connection, then try again.'
MSG_NOT_INSTALLED = 'pi could not be installed. Nothing else was changed. Try again, or open pi\'s page.'


KEPT = ('defaultProvider', 'defaultModel', 'defaultThinkingLevel')


class TerminalError(ValueError):
    """A plain sentence for the player."""


def folders(app_dir=None):
    root = Path(app_dir or paths.home_path()) / FOLDER
    return {'root': root, 'pack': root / 'pack', 'agent': root / 'agent', 'sessions': root / 'sessions',
            'photos': root / 'photos', 'pi': root / 'pi'}


def mcp_config(bridge=None):
    cmd = bridge or assistant_ctl.command()
    return {'mcpServers': {SERVER: {
        'command': cmd[0], 'args': cmd[1:],
        'exposure': 'direct',      # declared to the model as tools; no codemode, no tool search
        'description': "Overtime's read and draft actions for NHL 24",
    }}}


def settings():
    """The terminal's own pi settings. defaultTools empty: no built-in tools even if a flag were lost."""
    return {'defaultTools': [], 'quietStartup': 'header', 'defaultProjectTrust': 'never', 'theme': THEME_NAME,
            'terminal': {'trueColor': True}}


def prepare(app_dir=None, bridge=None):
    """Write the terminal's own pi folder. Only these two files are written; auth.json is pi's own."""
    f = folders(app_dir)
    f['agent'].mkdir(parents=True, exist_ok=True)
    f['sessions'].mkdir(parents=True, exist_ok=True)
    (f['agent'] / 'mcp.json').write_text(json.dumps(mcp_config(bridge), indent=1), encoding='utf-8')
    path = f['agent'] / 'settings.json'
    try:
        kept = json.loads(path.read_text(encoding='utf-8'))
        kept = {k: kept[k] for k in KEPT if isinstance(kept.get(k), str)}      # the AI the player picked with /model
    except (OSError, ValueError, AttributeError):
        kept = {}
    path.write_text(json.dumps({**kept, **settings()}, indent=1), encoding='utf-8')
    return f


def command(app_dir=None):
    """pi's exact arguments. Every option name is checked against pi's own --help in a test.

    pi lists skills only for a model that can read files, so the extension also gives a `guide` tool that reads the pack's
    .md files and nothing else.
    """
    f = folders(app_dir)
    code = f['pack'] / 'terminal'
    return ['--agent-dir', str(f['agent']), '--session-dir', str(f['sessions']),
            '--no-builtin-tools',
            '--no-extensions', '-e', 'builtin:mcp', '-e', str(code / 'extension' / 'tallcedar.ts'),
            '--no-skills', '--skill', str(f['pack'] / 'skills'),
            '--no-prompt-templates',
            '--no-themes', '--theme', str(code / 'theme' / 'tallcedar.json'), '--use-theme', THEME_NAME,
            '--no-context-files', '--no-approve',
            '--append-system-prompt', str(code / 'system.md')]


def environment(app_dir=None, game='', roster=''):
    """What the terminal gets on top of the player's own environment."""
    f = folders(app_dir)
    return {'TALLCEDAR_GUIDES': str(f['pack']), 'TALLCEDAR_PHOTOS': str(f['photos']),
            'TALLCEDAR_SEES': json.dumps({'game': game, 'roster': roster}), 'OT24_APP_DIR': str(f['root'].parent), 'PI_SKIP_VERSION_CHECK': '1'}


def version(text):
    m = re.search(r'(\d+)\.(\d+)\.(\d+)', text or '')
    return tuple(int(x) for x in m.groups()) if m else None


def _cli(top):
    return top / 'node_modules' / '@earendil-works' / 'pi-coding-agent' / 'dist' / 'cli.js'


def find_pi(app_dir=None):
    """[node, pi's own script], or None. The script and not pi.cmd: a .cmd reads its arguments a second time.
    The pi that Get pi put in Overtime's folder comes first: it was got because the player's own was missing or too old."""
    node = shutil.which('node')
    home = Path.home()
    places = [_cli(folders(app_dir)['pi']), home / '.pi' / 'agent' / 'bin' / 'pi-launcher.js']
    found = shutil.which('pi')
    if found:
        beside = Path(found).parent
        places[1:1] = [beside / 'pi-launcher.js', _cli(beside)]
    script = next((p for p in places if p.is_file()), None)
    return [node, str(script)] if node and script else None


def check_pi(pi=None, run=subprocess.run):
    """The pi to use and its version, or a TerminalError with one plain sentence. Only None means "look for it"."""
    pi = find_pi() if pi is None else pi
    if not pi:
        raise TerminalError(f'The TallCedar terminal needs pi, a free program. Install Node.js, then run: {GET_PI}')
    try:
        out = run([*pi, '--version'], capture_output=True, text=True, timeout=30,
                  env={**procs.clean_environment(), 'PI_SKIP_VERSION_CHECK': '1'},       # as the terminal itself starts: no look online
                  creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except (OSError, subprocess.TimeoutExpired):
        raise TerminalError('pi did not start. Run "pi --version" in a terminal to see why.') from None
    v = version(out.stdout + out.stderr)
    if not v:
        raise TerminalError('pi did not say which version it is. Update it with: ' + GET_PI)
    if v < MIN_PI:
        need = '.'.join(map(str, MIN_PI))
        raise TerminalError(f'pi {".".join(map(str, v))} is too old for the TallCedar terminal. It needs {need} or newer. '
                            f'Update it with: {GET_PI}')
    return pi, v


def tried(v):
    """'' for a version that was tried or is older than one that was; a quiet note for a newer one."""
    if not v or v in TRIED or v < max(TRIED):
        return ''
    names = ' and '.join('.'.join(map(str, t)) for t in TRIED)
    return f'pi {".".join(map(str, v))} is newer than the ones the TallCedar terminal was tried with ({names}).'


def _npm(node):
    """npm's own script beside this Node.js, or None. Run with node, not as npm.cmd (a .cmd reads its arguments a second time)."""
    at = Path(node).resolve().parent
    for p in (at / 'node_modules' / 'npm' / 'bin' / 'npm-cli.js', at.parent / 'lib' / 'node_modules' / 'npm' / 'bin' / 'npm-cli.js'):
        if p.is_file():
            return p
    return None


def can_install():
    """True when Node.js and its npm are on this PC, so Get pi can work."""
    node = shutil.which('node')
    return bool(node and _npm(node))


OFFLINE = re.compile(r'ENOTFOUND|EAI_AGAIN|ECONNREFUSED|ECONNRESET|ETIMEDOUT|ENETUNREACH|network|getaddrinfo', re.I)


def install_pi(app_dir=None, run=subprocess.run):
    """Get pi from npm, its official source, into Overtime's own folder (terminal/pi). Only ever after the player pressed Get pi.
    The version is the one tried on Windows. TerminalError in plain words."""
    node = shutil.which('node')
    npm = _npm(node) if node else None
    if not npm:
        raise TerminalError(MSG_NO_NODE)
    at = folders(app_dir)['pi']
    at.mkdir(parents=True, exist_ok=True)
    cmd = [node, str(npm), 'install', '--prefix', str(at), '--no-audit', '--no-fund', '--loglevel=error', f'{PACKAGE}@{INSTALL}']
    try:
        done = run(cmd, capture_output=True, text=True, timeout=900, env=procs.clean_environment(),
                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired:
        raise TerminalError(MSG_OFFLINE) from None
    except OSError:
        raise TerminalError(MSG_NOT_INSTALLED) from None
    if done.returncode:
        raise TerminalError(MSG_OFFLINE if OFFLINE.search((done.stderr or '') + (done.stdout or '')) else MSG_NOT_INSTALLED)
    if not _cli(at).is_file():
        raise TerminalError(MSG_NOT_INSTALLED)
    return at


def ready(app_dir=None):
    """{service, model, images} that the terminal wrote after its first good answer, or None: not set up. Never a key."""
    if not fetch.installed(app_dir):
        return None
    try:
        with open(folders(app_dir)['root'] / READY, encoding='utf-8') as f:
            data = json.loads(f.read(4096))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    out = {k: data[k].strip()[:80] for k in ('service', 'model') if isinstance(data.get(k), str) and data[k].strip()}
    if 'service' not in out:
        return None
    return {'model': '', **out, 'images': data.get('images') is True}


def has_key(app_dir=None):
    """True while pi's key file of the terminal holds something. Only its size is looked at, never what is in it:
    pi writes an empty one ("{}") by itself, at its first start and after /account remove."""
    try:
        return (folders(app_dir)['agent'] / KEYS).stat().st_size > 2
    except OSError:
        return False


def sign_out(app_dir=None):
    """Delete pi's key file of the terminal and the set-up note, without opening either. The player's own pi is not touched."""
    f = folders(app_dir)
    for path in (f['agent'] / KEYS, f['root'] / READY):
        try:
            path.unlink()
        except FileNotFoundError:
            pass


LINK = r"""$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:TC_LINK)
$s.TargetPath = $env:TC_CONHOST; $s.Arguments = $env:TC_ARGS; $s.IconLocation = $env:TC_ICON; $s.WorkingDirectory = $env:TC_DIR
$s.Save()"""


def make_link(pi, app_dir=None, run=subprocess.run):
    """The shortcut that opens the terminal. A shortcut gives the plain console our own title and icon on the taskbar; in
    Windows Terminal the icon would be Windows Terminal's. Everything long or with accents is in start.json."""
    f = folders(app_dir)
    link = f['root'] / f'{TITLE}.lnk'
    code = f['pack'] / 'terminal'
    env = {**os.environ, 'TC_LINK': str(link), 'TC_DIR': str(f['root']), 'TC_ICON': f'{code / "tallcedar.ico"},0',
           'TC_CONHOST': os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'conhost.exe'),
           'TC_ARGS': f'"{pi[0]}" "{code / "start.mjs"}" "{f["root"] / "start.json"}"'}
    done = run(['powershell', '-NoProfile', '-NonInteractive', '-Command', LINK], env=env, capture_output=True, timeout=60,
               creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if done.returncode or not link.is_file():
        raise TerminalError('Windows did not let Overtime make the shortcut that opens the terminal.')
    return link


def plain_command(pi, app_dir=None):
    """What the shortcut starts, for a console of its own."""
    f = folders(app_dir)
    return [pi[0], str(f['pack'] / 'terminal' / 'start.mjs'), str(f['root'] / 'start.json')]


def start(app_dir=None, game='', roster='', opener=None, ask=''):
    """Check the pack and pi, write the set-up, open the window. TerminalError in plain words.
    `ask`: a question put in the terminal's input line, not sent; the player reads it and presses Enter."""
    if not fetch.installed(app_dir):
        raise TerminalError('The terminal is not here yet, or its files were changed. Press Download.')
    pi, _v = check_pi()
    f = prepare(app_dir)
    if ask:
        (f['root'] / ASK).write_text(ask, encoding='utf-8')
    else:
        try:
            (f['root'] / ASK).unlink()       # an old one that was never read
        except FileNotFoundError:
            pass
    (f['root'] / 'start.json').write_text(json.dumps({
        'args': [pi[1], *command(app_dir)], 'env': environment(app_dir, game, roster), 'cwd': str(f['root'])}), encoding='utf-8')
    try:
        link = make_link(pi, app_dir)
    except TerminalError:                   # Windows cannot save a shortcut in a folder with letters it has no code for (a user name)
        link = None
    if opener:
        return opener(link)
    if link is None:                        # the same window, without our title and icon on the taskbar
        subprocess.Popen(plain_command(pi, app_dir), env=procs.clean_environment(), cwd=str(f['root']),
                         creationflags=getattr(subprocess, 'CREATE_NEW_CONSOLE', 0))
        return
    # "start" and not os.startfile: the window must get an environment without the packed exe's unpacked folder
    subprocess.Popen(['cmd', '/d', '/c', 'start', '', str(link)], env=procs.clean_environment(), cwd=str(f['root']),
                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
