"""The TallCedar terminal (overtime_roster/ai/terminal).

The terminal's own files are in the TallCedar-Terminal-Skills repository; these tests look for a copy of it beside this one.
The live tests run pi itself when it is installed. They need no model key: they read pi's own tool list.
"""
import hashlib
import io
import json
import os
import runpy
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from overtime_roster.ai import actions
from overtime_roster.ai.terminal import fetch, launch, pack

SKILLS = next((p for d in Path(__file__).resolve().parents for p in (d / 'overtime-ai-skills', d / 'repos' / 'overtime-ai-skills')
               if (p / 'terminal').is_dir()), None)
HERE = SKILLS / 'terminal' if SKILLS else Path('terminal')
PI = launch.find_pi()
ART = SimpleNamespace(**runpy.run_path(str(HERE / 'art.py'))) if SKILLS else None
PROBE = Path(__file__).resolve().parent / 'terminal_probe.ts'


def _lum(h):
    out = []
    for i in (1, 3, 5):
        s = int(h[i:i + 2], 16) / 255
        out.append(s / 12.92 if s <= .03928 else ((s + .055) / 1.055) ** 2.4)
    return .2126 * out[0] + .7152 * out[1] + .0722 * out[2]


def contrast(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + .05) / (lo + .05)


class CommandLine(unittest.TestCase):
    def setUp(self):
        self.app = tempfile.mkdtemp()
        self.cmd = launch.command(self.app)
        self.pack = Path(self.app) / 'terminal' / 'pack'

    def test_exact_command_line(self):
        t = Path(self.app) / 'terminal'
        self.assertEqual(self.cmd, [
            '--agent-dir', str(t / 'agent'), '--session-dir', str(t / 'sessions'),
            '--no-builtin-tools',
            '--no-extensions', '-e', 'builtin:mcp', '-e', str(self.pack / 'terminal' / 'extension' / 'tallcedar.ts'),
            '--no-skills', '--skill', str(self.pack / 'skills'),
            '--no-prompt-templates',
            '--no-themes', '--theme', str(self.pack / 'terminal' / 'theme' / 'tallcedar.json'), '--use-theme', 'tallcedar',
            '--no-context-files', '--no-approve',
            '--append-system-prompt', str(self.pack / 'terminal' / 'system.md')])

    def test_only_our_extensions_skills_and_theme(self):
        loads = [self.cmd[i + 1] for i, a in enumerate(self.cmd) if a in ('-e', '--extension', '--skill', '--theme')]
        self.assertEqual(loads, ['builtin:mcp', str(self.pack / 'terminal' / 'extension' / 'tallcedar.ts'), str(self.pack / 'skills'),
                                 str(self.pack / 'terminal' / 'theme' / 'tallcedar.json')])
        for a in ('--tools', '-t', '--approve', '-a', '--prompt-template'):
            self.assertNotIn(a, self.cmd)

    def test_own_folders_in_the_app_folder(self):
        f = launch.prepare(self.app, bridge=['OvertimeNHL24.exe', '--bridge'])
        self.assertEqual(sorted(p.name for p in f['agent'].iterdir()), ['mcp.json', 'settings.json'])
        mcp = json.loads((f['agent'] / 'mcp.json').read_text())
        self.assertEqual(mcp, {'mcpServers': {'overtime': {
            'command': 'OvertimeNHL24.exe', 'args': ['--bridge'], 'exposure': 'direct',
            'description': "Overtime's read and draft actions for NHL 24"}}})
        self.assertEqual(json.loads((f['agent'] / 'settings.json').read_text())['defaultTools'], [])

    def test_player_pi_folder_is_never_named(self):
        self.assertNotIn('.pi', ' '.join(self.cmd) + json.dumps(launch.environment(self.app)))

    def test_the_ai_the_player_picked_is_kept_and_nothing_else(self):
        f = launch.prepare(self.app)
        (f['agent'] / 'settings.json').write_text(json.dumps({'defaultModel': 'm', 'defaultTools': ['bash'], 'extensions': ['x']}))
        launch.prepare(self.app)
        now = json.loads((f['agent'] / 'settings.json').read_text())
        self.assertEqual((now['defaultModel'], now['defaultTools'], 'extensions' in now), ('m', [], False))

    @unittest.skipUnless(PI, 'pi is not installed here')
    def test_every_option_is_in_pi_help(self):
        text = subprocess.run([*PI, '--help'], capture_output=True, text=True, timeout=60).stdout
        for a in self.cmd:
            if a.startswith('-'):
                self.assertIn(a, text, a)


class PiVersion(unittest.TestCase):
    def run_with(self, out):
        return lambda *a, **k: subprocess.CompletedProcess(a, 0, out, '')

    def test_missing(self):
        with self.assertRaises(launch.TerminalError) as e:
            launch.check_pi(pi='', run=self.run_with(''))      # '' means not found, and never "look for it"
        self.assertIn('needs pi', str(e.exception))

    def test_too_old(self):
        with self.assertRaises(launch.TerminalError) as e:
            launch.check_pi(pi=['pi'], run=self.run_with('1.10.4\n'))
        self.assertEqual(str(e.exception), 'pi 1.10.4 is too old for the TallCedar terminal. It needs 1.11.0 or '
                                           'newer. Update it with: npm install -g @earendil-works/pi-coding-agent')

    def test_new_enough(self):
        self.assertEqual(launch.check_pi(pi=['pi'], run=self.run_with('1.11.0\n')), (['pi'], (1, 11, 0)))
        self.assertEqual(launch.check_pi(pi=['pi'], run=self.run_with('pi 1.12.0')), (['pi'], (1, 12, 0)))


@unittest.skipUnless(SKILLS, 'the skills repository is not beside this one')
class Look(unittest.TestCase):
    def test_art_file_is_up_to_date(self):
        self.assertEqual(json.loads((HERE / 'art.json').read_text(encoding='utf-8')), json.loads(json.dumps(ART.forms())))

    def test_art_fits(self):
        f = ART.forms()
        self.assertLessEqual(f['wide']['width'] + 2, 80)
        self.assertLessEqual(f['narrow']['width'] + 2, 50)
        self.assertTrue(f['plain'].isascii())
        self.assertNotIn('pi', f['plain'].lower().split())

    def test_text_contrast(self):
        t = json.loads((HERE / 'theme' / 'tallcedar.json').read_text())
        v, c = t['vars'], t['colors']
        col = lambda x: v.get(x, x)
        grounds = {'ground': v['ground'], **{k: col(x) for k, x in c.items() if k.endswith('Bg')}}
        text = [k for k in c if not k.endswith(('Bg', 'Border', 'Hr')) and not k.startswith(('border', 'scrollbar'))]
        for k in text:
            for g, b in grounds.items():
                self.assertGreaterEqual(contrast(col(c[k]), b), 4.5, f'{k} on {g}')
        for a in (ART.TEAL, ART.PURPLE):
            self.assertGreaterEqual(contrast(a, v['ground']), 4.5)
        self.assertEqual(v['teal'], ART.TEAL, 'the teal comes from the design system')
        self.assertEqual(ART.TEAL, '#1FE3DF')

    def test_status_words_for_every_action(self):
        words = json.loads((HERE / 'words.json').read_text())
        for a in actions.ACTIONS:
            self.assertIn(a.name, words)
            self.assertNotIn('_', words[a.name], 'plain words, never an action name')

    def test_nothing_on_screen_says_pi_but_one_credit(self):
        src = (HERE / 'extension' / 'tallcedar.ts').read_text(encoding='utf-8')
        shown = [line for line in src.splitlines() if line.strip().startswith('"') and re.search(r'\bpi\b', line.lower())]
        self.assertEqual(len(shown), 1, shown)
        self.assertIn('Built on pi', shown[0])


@unittest.skipUnless(PI and SKILLS, 'pi or the skills repository is not here')
class Live(unittest.TestCase):
    """pi 1.11.0 (Windows) and 1.12.0 (Linux) were tried. Player files are planted in a fake home; none may load."""

    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.app = self.home / 'Overtime'
        work = self.home / 'work'
        for d in (self.home / '.pi' / 'agent' / 'extensions', self.home / '.pi' / 'agent' / 'skills' / 'player-skill',
                  work / '.pi' / 'extensions', work / '.agents' / 'skills' / 'folder-skill'):
            d.mkdir(parents=True)
        (self.home / '.pi' / 'agent' / 'extensions' / 'player.ts').write_text(
            'export default function (pi: any) { pi.registerCommand("player-cmd", {description: "x", handler: async () => {}}); }')
        for s in (self.home / '.pi' / 'agent' / 'skills' / 'player-skill', work / '.agents' / 'skills' / 'folder-skill'):
            (s / 'SKILL.md').write_text(f'---\nname: {s.name}\ndescription: PLAYER-SKILL-MARK\n---\nx\n')
        (work / '.pi' / 'extensions' / 'folder.ts').write_text((self.home / '.pi' / 'agent' / 'extensions' / 'player.ts').read_text())
        for f in (work / 'AGENTS.md', work / 'CLAUDE.md', self.home / '.pi' / 'agent' / 'AGENTS.md'):
            f.write_text('PLAYER-CONTEXT-MARK')
        self.work = work
        guides = self.app / 'terminal' / 'pack'
        shutil.copytree(HERE, guides / 'terminal')
        (guides / 'skills' / 'tuning-coach').mkdir(parents=True)
        (guides / 'knowledge' / 'tuning').mkdir(parents=True)
        (guides / 'skills' / 'tuning-coach' / 'SKILL.md').write_text('---\nname: tuning-coach\ndescription: OUR-SKILL-MARK\n---\nx\n')
        (guides / 'knowledge' / 'tuning' / 'limits.md').write_text('LIMITS-NOTE-MARK')
        (guides / 'knowledge' / 'tuning' / 'notes.txt').write_text('TXT-MARK')
        (self.home / 'secret.md').write_text('PLAYER-FILE-MARK')
        (self.home / 'private').mkdir()
        (self.home / 'private' / 'secret2.md').write_text('PLAYER-FILE-MARK')
        if os.name == 'nt':         # a junction needs no special right
            subprocess.run(['cmd', '/c', 'mklink', '/J', str(guides / 'knowledge' / 'link'), str(self.home / 'private')],
                           check=True, capture_output=True)
        else:
            os.symlink(self.home / 'private', guides / 'knowledge' / 'link')
        self.guides = guides

    def env(self):
        keep = {k: os.environ[k] for k in ('PATH', 'SystemRoot', 'PATHEXT', 'TEMP', 'TMP', 'ComSpec') if k in os.environ}
        return {**keep, 'HOME': str(self.home), 'USERPROFILE': str(self.home), **launch.environment(self.app, 'g', 'r'),
                'TALLCEDAR_EXT': (self.guides / 'terminal' / 'extension' / 'tallcedar.ts').as_uri()}

    def rpc(self, extra, messages, wait=6):
        launch.prepare(self.app)
        cmd = [*PI, *launch.command(self.app), *extra, '--mode', 'rpc', '--offline']
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             encoding='utf-8', env=self.env(), cwd=self.work)
        out = []
        threading.Thread(target=lambda: out.extend(p.stdout), daemon=True).start()
        time.sleep(wait)
        for i, m in enumerate(messages):
            p.stdin.write(json.dumps({'id': str(i), **m}) + '\n')
            p.stdin.flush()
            time.sleep(2)
        p.stdin.close()
        p.wait(20)                                  # its input closed: it ends by itself, and so must the bridge
        time.sleep(1)
        return [json.loads(line) for line in out if line.startswith('{')], self.left()

    def left(self):
        """Programs still running that were started for this test's own folder."""
        if os.name != 'nt':
            return []
        ask = "Get-CimInstance Win32_Process | Where-Object { $_.Name -ne 'powershell.exe' } | ForEach-Object { $_.CommandLine }"
        text = subprocess.run(['powershell', '-NoProfile', '-Command', ask], capture_output=True, text=True, timeout=60).stdout
        return [line for line in text.splitlines() if self.home.name in line]

    def _probe(self, events):
        for e in events:
            if e.get('method') == 'notify' and e['message'].startswith('PROBE '):
                return json.loads(e['message'][6:])
        self.fail('no probe report')

    def test_only_overtime_tools_and_nothing_of_the_player(self):
        events, left = self.rpc(['-e', str(PROBE)], [{'type': 'get_commands'}, {'type': 'prompt', 'message': '/probe-report'}])
        report = self._probe(events)
        self.assertEqual(sorted(report['active']), sorted(['guide'] + ['mcp__overtime__' + a.name for a in actions.ACTIONS]))
        for name in ('read', 'bash', 'edit', 'write', 'grep', 'find', 'ls', 'powershell', 'codemode', 'tool_search'):
            self.assertNotIn(name, report['active'])
        self.assertNotIn('PLAYER-CONTEXT-MARK', report['prompt'])
        self.assertNotIn('PLAYER-SKILL-MARK', report['prompt'])
        # pi lists skills only for a model with a file tool, so the extension lists ours itself (on each run).
        self.assertNotIn('PLAYER-SKILL-MARK', json.dumps(events))
        names = [c['name'] for e in events if e.get('command') == 'get_commands' for c in e['data']['commands']]
        self.assertNotIn('player-cmd', names)
        for c in ('help', 'drafts', 'tune', 'texture', 'fix', 'check'):
            self.assertIn(c, names)
        self.assertEqual(left, [], 'closing it leaves nothing running')

    def test_guide_reads_only_our_md_files(self):
        asks = ['knowledge/tuning/limits.md', 'limits.md', '../secret.md', str(self.home / 'secret.md'),
                'knowledge/link/secret2.md', 'knowledge/tuning/notes.txt', 'skills/tuning-coach/SKILL.md']
        events, _ = self.rpc(['-e', str(PROBE)], [{'type': 'prompt', 'message': '/probe-guide ' + a} for a in asks])
        got = [e['message'][6:] for e in events if e.get('method') == 'notify' and e['message'].startswith('GUIDE ')]
        self.assertEqual(len(got), len(asks))
        self.assertIn('LIMITS-NOTE-MARK', got[0])
        self.assertIn('LIMITS-NOTE-MARK', got[1])
        for g in got[2:6]:
            self.assertNotIn('PLAYER-FILE-MARK', g)
            self.assertNotIn('TXT-MARK', g)
        self.assertIn('OUR-SKILL-MARK', got[6])

    def test_the_check_is_real(self):
        # The same command line with the lock taken off shows the tools that the lock keeps away.
        launch.prepare(self.app)
        cmd = [*PI, *launch.command(self.app)]
        cmd.remove('--no-builtin-tools')
        (self.app / 'terminal' / 'agent' / 'settings.json').write_text('{}')
        events = []
        p = subprocess.run(cmd + ['-e', str(PROBE), '--mode', 'rpc', '--offline'],
                           input=json.dumps({'id': '1', 'type': 'prompt', 'message': '/probe-report'}) + '\n',
                           capture_output=True, text=True, timeout=60,
                           encoding='utf-8', env=self.env(), cwd=self.work)
        events = [json.loads(line) for line in p.stdout.splitlines() if line.startswith('{')]
        self.assertIn('bash', self._probe(events)['active'])

    def test_a_photo_is_copied_and_only_a_real_picture_is_taken(self):
        code = ("const m = await import(process.env.TALLCEDAR_EXT); const out = [];"
                "for (const a of JSON.parse(process.argv[1])) { try { const p = m.takePhoto(a); out.push([p.name, p.mimeType, p.words]); }"
                " catch (e) { out.push(e.message); } } console.log('OUT' + JSON.stringify(out));")
        png = b'\x89PNG\r\n\x1a\n' + b'x' * 20
        (self.home / 'my r\u00ednk.png').write_bytes(png)
        (self.home / 'fake.png').write_bytes(b'not a picture')
        asks = [f'"{self.home / "my r\u00ednk.png"}" on the ice', f'{self.home / "my r\u00ednk.png"}', f'{self.home / "fake.png"}',
                f'{self.home / "no.png"}', '']
        probe = self.home / 'photo.ts'
        probe.write_text('import { writeFileSync } from "node:fs";\nexport default function (pi: any) { pi.registerCommand("probe-photo", '
                         '{ description: "x", handler: async (args: string, ctx: any) => { const m = await import(process.env.TALLCEDAR_EXT as string);'
                         ' let r; try { const p = m.takePhoto(args); r = [p.name, p.mimeType, p.words]; } catch (e: any) { r = e.message; }'
                         ' ctx.ui.notify("PHOTO " + JSON.stringify(r), "info"); } }); }', encoding='utf-8')
        events, _ = self.rpc(['-e', str(probe)], [{'type': 'prompt', 'message': '/probe-photo ' + a} for a in asks])
        got = [json.loads(e['message'][6:]) for e in events if e.get('method') == 'notify' and e['message'].startswith('PHOTO ')]
        self.assertEqual(got[0], ['my-r-nk.png', 'image/png', 'on the ice'])
        self.assertEqual(got[1], ['my-r-nk.png', 'image/png', ''])
        self.assertIn('not a PNG', got[2])
        self.assertIn('no photo', got[3])
        self.assertIn('path', got[4])
        self.assertEqual((self.app / 'terminal' / 'photos' / 'my-r-nk.png').read_bytes(), png)


# --- fetch.py: only our own code is ever unpacked
CODE = {'terminal/start.mjs': b'code', 'terminal/theme/t.json': b'{}'}


def made_zip(files, top='repo-tag/'):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        for name, data in files.items():
            z.writestr(top + name, data)
    return out.getvalue()


@pytest.fixture
def ours(monkeypatch):
    monkeypatch.setattr(pack, 'FILES', {n: hashlib.sha256(b).hexdigest() for n, b in CODE.items()})
    return {**CODE, 'skills/a/SKILL.md': b'guide', 'knowledge/n.md': b'note', 'skills/a/run.py': b'no', 'README.md': b'x'}


def test_the_pack_is_unpacked_without_other_files(tmp_path, monkeypatch, ours):
    monkeypatch.setattr(fetch, 'read_zip', lambda progress=None: made_zip(ours))
    assert not fetch.installed(str(tmp_path))
    at = Path(fetch.install(app_dir=str(tmp_path)))
    assert sorted(p.relative_to(at).as_posix() for p in at.rglob('*') if p.is_file()) == [
        'knowledge/n.md', 'skills/a/SKILL.md', 'terminal/start.mjs', 'terminal/theme/t.json']
    assert fetch.installed(str(tmp_path))
    fetch.install(app_dir=str(tmp_path))            # again, over itself
    assert sorted(p.name for p in at.parent.iterdir()) == ['pack']
    (at / 'terminal' / 'start.mjs').write_bytes(b'changed')
    assert not fetch.installed(str(tmp_path))
    with pytest.raises(launch.TerminalError, match='Press Download'):
        launch.start(str(tmp_path))


@pytest.mark.parametrize('change', [{'terminal/start.mjs': b'other code'}, {'terminal/extra.ts': b'more'}, {'skills/../../x.md': b'x'},
                                    {'skills/C:x.md': b'x'}, {'skills/A/SKILL.md': b'twice'}, {'terminal/start.mjs': None}])
def test_a_pack_that_is_not_ours_changes_nothing(tmp_path, monkeypatch, ours, change):
    files = {k: v for k, v in {**ours, **change}.items() if v is not None}
    monkeypatch.setattr(fetch, 'read_zip', lambda progress=None: made_zip(files))
    with pytest.raises(fetch.FetchError):
        fetch.install(app_dir=str(tmp_path))
    assert not (tmp_path / 'terminal').exists()


def test_a_damaged_download_is_said(monkeypatch, ours):
    data = made_zip(ours)
    for bad in (b'', b'<html>', data[:len(data) // 2]):
        with pytest.raises(fetch.FetchError, match='damaged'):
            fetch.files_of(bad)


@pytest.mark.skipif(not SKILLS, reason='the skills repository is not beside this one')
def test_the_hashes_are_those_of_the_skills_repository():
    here = {p.relative_to(SKILLS).as_posix(): hashlib.sha256(p.read_bytes().replace(b'\r\n', b'\n') if p.suffix != '.ico' else p.read_bytes()).hexdigest()
            for p in HERE.rglob('*') if p.is_file() and '__pycache__' not in p.parts}
    assert here == pack.FILES


@pytest.mark.skipif(os.name != 'nt', reason='Windows')
def test_the_shortcut_holds_our_icon_and_an_accented_path(tmp_path):
    app = tmp_path / 'Zo\u00eb NHL'
    f = launch.prepare(str(app))
    link = launch.make_link(['C:\\node.exe', 'x'], str(app))
    ask = "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:L);[Console]::OutputEncoding=[Text.Encoding]::UTF8;$s.TargetPath;$s.Arguments;$s.IconLocation"
    out = subprocess.run(['powershell', '-NoProfile', '-Command', ask], env={**os.environ, 'L': str(link)}, capture_output=True).stdout.decode('utf-8')
    assert 'conhost.exe' in out and str(f['root'] / 'start.json') in out and 'tallcedar.ico' in out


def test_without_a_shortcut_the_terminal_still_opens(tmp_path, monkeypatch):
    """Windows' shortcut maker cannot save in a folder named with letters outside its code page, as some user names are."""
    app, begun = tmp_path / '\u0141ukasz', []
    monkeypatch.setattr(launch.fetch, 'installed', lambda _app: True)
    monkeypatch.setattr(launch, 'check_pi', lambda: (['C:\\node.exe', 'C:\\pi.js'], (1, 0, 0)))

    def no_link(*_a, **_k):
        raise launch.TerminalError('no')
    monkeypatch.setattr(launch, 'make_link', no_link)
    monkeypatch.setattr(launch.subprocess, 'Popen', lambda argv, **kw: begun.append((argv, kw)))
    launch.start(str(app))
    (argv, kw), root = begun[0], launch.folders(str(app))['root']
    assert argv[0] == 'C:\\node.exe' and argv[2] == str(root / 'start.json') and (root / 'start.json').is_file() and kw['cwd'] == str(root)
