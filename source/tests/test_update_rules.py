"""The Patch tab's pure rules: one primary Update button, Apply count, quiet warnings and rating line."""
import pathlib
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
RULES = ROOT / 'overtime_roster' / 'web' / 'js' / 'update-rules.js'
NODE = shutil.which('node')

SCRIPT = r'''
const must = (ok, why) => { if (!ok) throw new Error(why); };
const base = () => ({ roster: { name: 'Made-up' }, busy: false, switches: [{ on: true }, { on: false }],
  plan: null, chosen: 0, chosen_all: 0, done: '', run: null, together: null, file: null,
  can_save_file: false, can_undo: false });
let u = base();
let p = primary(u, null);
must(p.id === 'check' && p.label === 'Update' && p.call[1] === 'all', 'first press checks all');
u.chosen = 3; u.chosen_all = 3; p = primary(u, null);
must(p.id === 'apply' && p.label === 'Apply 3 changes' && p.call[0] === 'rosterupdate_apply', 'apply roster');
u.together = { chosen: 1 }; u.chosen_all = 4; p = primary(u, u.together);
must(p.label === 'Apply 4 changes' && p.call[1] === 'all', 'apply both');
u = base(); u.plan = { old: true }; p = primary(u, null);
must(p.id === 'check' && p.label === 'Check again', 'old check');
u = base(); u.plan = {}; u.done = 'Checked.'; p = primary(u, null);
must(p.id === 'done' && p.disabled === true, 'done disabled');
u = base(); u.run = { can_cancel: true }; p = primary(u, null);
must(p.id === 'cancel' && p.call[0] === 'rosterupdate_cancel', 'cancel');
u = base(); must(primary(u, null) !== null && primary(u, null).label === 'Update', 'update first');
must(primary({ ...u, roster: null }, null) === null, 'no roster no button');
must(checkButton(base()) === null, 'no check side button first');
must(checkButton({ ...base(), plan: {} }).label === 'Check again', 'check again after check');
must(changeTitle({ chosen: 9 }, { chosen: 1 }) === '9 roster changes, 1 prospect', 'title');
must(changeTitle({ chosen: 1 }, { chosen: 0 }) === '1 roster change', 'one');
const q = quietWarnings({ sources: [{ name: 'NHL', problem: 'stale', saved: true }, { name: 'AHL', problem: 'down', saved: false }] });
must(q.length === 1 && q[0].name === 'AHL', 'quiet warnings skip saved');
must(conflictCount({ conflicts: [{ on: true }, { on: false }] }) === 1, 'conflict count');
const line = ratingLine({ changed: 2, total: 700, modeled: 400, nhl: 300, ahl: 100, outside: 300 });
must(line.includes('2 ratings would change') && line.includes('700 roster players evaluated')
  && line.includes('other leagues unchanged'), 'rating line');
must(count(1, 'prospect') === '1 prospect' && count(2, 'prospect') === '2 prospects', 'count words');
must(canChoose(base()) && !canChoose({ ...base(), busy: true }), 'can choose');
console.log('OK');
'''


@pytest.mark.skipif(NODE is None, reason='node is not installed')
def test_update_rules():
    text = RULES.read_text(encoding='utf-8')
    code = '\n'.join(line for line in text.splitlines() if not line.strip().startswith('//')).replace('export ', '')
    done = subprocess.run([NODE, '--input-type=module', '-'], input=code + SCRIPT, capture_output=True, text=True,
                          encoding='utf-8', timeout=60)
    assert done.returncode == 0 and done.stdout.strip() == 'OK', done.stderr or done.stdout
