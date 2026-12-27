"""The Roster search box (web/js/echo.js): Python's late answers never change what is being typed."""
import pathlib
import shutil
import subprocess

import pytest

NODE = shutil.which('node')
pytestmark = pytest.mark.skipif(NODE is None, reason='node is not installed')
ECHO = pathlib.Path(__file__).parents[1] / 'overtime_roster' / 'web' / 'js' / 'echo.js'
SCRIPT = r'''
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const seen = [], sent = [];
let box;
const python = (t) => box.python(t.split(/\s+/).filter(Boolean).join(' '));
box = echo({ text: '', show: (t) => seen.push(t), delay: 10, quiet: 60,
  send: (t) => { sent.push(t); return wait(45).then(() => { setTimeout(() => python(t), 5); }); } });
let typed = '';
for (const c of 'connor mcd') { typed += c; box.type(typed); await wait(18); if (seen.at(-1) !== typed) throw new Error('lost: ' + seen.at(-1)); }
await wait(250);
if (seen.join('|') !== [...'connor mcd'].map((_, i) => 'connor mcd'.slice(0, i + 1)).join('|')) throw new Error('flicker: ' + seen.join('|'));
if (sent.at(-1) !== 'connor mcd') throw new Error('not sent: ' + sent.at(-1));
box.type('connor '); await wait(200);
if (seen.at(-1) !== 'connor ') throw new Error('the space went away');
box.python(''); if (seen.at(-1) !== '') throw new Error('a search cleared by Python stays');
box.type('x'); box.python('other'); await wait(5); if (seen.at(-1) !== 'x') throw new Error('overwritten');
box.type('', true); if (sent.at(-1) !== '') throw new Error('Escape is not sent at once');
box.stop();
const slow = [];
const late = echo({ text: '', show: (t) => slow.push(t), delay: 5, quiet: 40, send: (t) => { setTimeout(() => late.python(t), 150); return wait(1); } });
late.type('con'); await wait(300);
if (slow.join('|') !== 'con') throw new Error('went back before the slow answer: ' + slow.join('|'));
late.stop();
const none = [];
box = echo({ text: '', show: (t) => none.push(t), delay: 5, quiet: 40, late: 100, send: () => wait(1) });
box.type('mc'); await wait(300);
if (none.join('|') !== 'mc|') throw new Error('a search Python never took stays: ' + none.join('|'));
box.stop(); console.log('OK');
'''


def test_late_answers_never_change_the_typed_text():
    code = ECHO.read_text(encoding='utf-8').replace('export ', '') + SCRIPT
    done = subprocess.run([NODE, '--input-type=module', '-'], input=code, capture_output=True, text=True, encoding='utf-8', timeout=60)
    assert done.stdout.strip() == 'OK', done.stderr
