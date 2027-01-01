"""The Patch page's pure rules: the one button, where a run is saved, the cards' lines, quiet warnings and the banner."""
import pathlib
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
RULES = ROOT / 'overtime_roster' / 'web' / 'js' / 'update-rules.js'
NODE = shutil.which('node')

SCRIPT = r'''
const must = (ok, why) => { if (!ok) throw new Error(why); };
const step = (id, more = {}) => ({ id, title: id, ticked: true, status: 'waiting', count: 0, rows: [], conflicts: [],
  warnings: [], text: '', ...more });
const pa = (more = {}) => ({ busy: false, running: '', kind: '', failed: null, cancelled: false, saved: null, old: false,
  patched_before: false, can_new: true, steps: STEPS.map((i) => step(i)),
  targets: [{ slot: 'RosterCustom0', name: 'Mine', label: 'Custom Roster 1', open: true }], ...more });

// the one button
let b = mainButton(pa(), {}, null, 'new');
must(b.label === 'Update all' && b.call === 'patchall_run' && !b.disabled, 'update all');
const some = pa({ steps: [step('roster'), step('ages', { ticked: false })] });
must(mainButton(some, {}, null, 'new').label === 'Update selected', 'update selected');
must(mainButton(pa({ steps: [step('roster', { ticked: false })] }), {}, null, 'new').disabled, 'nothing ticked');
must(mainButton(pa(), {}, null, '').disabled, 'waits for a place to save');
must(mainButton(pa({ running: 'run' }), {}, null, '').call === 'patchall_cancel', 'cancel');
must(mainButton(pa(), { run: { can_cancel: true } }, null, '').call === 'rosterupdate_cancel', 'cancel a file check');
must(mainButton(pa(), {}, { can: { cancel: true } }, '').call === 'prospectupdate_cancel', 'cancel prospects');
const failed = pa({ kind: 'run', failed: { step: 'ages', title: 'Ages', why: 'No dates.' } });
must(mainButton(failed, {}, null, 'new').label === 'Try again', 'try again');

// where it is saved: a roster patched before has nothing picked
let c = saveChoice(pa(), '');
must(c.value === 'RosterCustom0' && c.note.startsWith('Replaces Mine'), 'the open one');
c = saveChoice(pa({ patched_before: true }), '');
must(c.value === '' && c.options[0].label === 'Choose...' && c.note === PICK_FIRST, 'ask first');
must(saveChoice(pa({ patched_before: true }), 'new').value === 'new', 'picked');
must(target('new', 'A').new === 'A' && target('RosterCustom0').slot === 'RosterCustom0' && target('') === null, 'target');

// the cards
must(cardLine(step('roster'), pa()).text === WHAT.roster, 'before');
const done = step('roster', { status: 'done', count: 2, rows: [{}, {}] });
must(cardLine(done, pa({ kind: 'run' })).text === 'Done: 2 changes', 'done');
must(cardLine(done, pa({ kind: 'check' })).text === '2 changes to make', 'checked');
must(cardLine(step('ages', { status: 'done', count: 3, rows: [{}] }), pa({ kind: 'run' })).text
  === 'Done: 3 birth dates moved', 'ages');
must(cardLine(step('prospects', { status: 'done', count: 3, rows: [{}], summary: '2 new, 1 updated' }),
  pa({ kind: 'run' })).text === 'Done: 2 new, 1 updated', 'prospects');
must(cardLine(step('roster', { status: 'done' }), failed).text === 'Worked, not saved', 'worked');
must(cardLine(step('ages', { status: 'failed' }), failed).tone === 'bad', 'failed is red');
must(cardLine(step('prospects', { status: 'skipped' }), failed).text === 'Not run', 'not run');

// left-out players are a note, never a failure
const warned = step('ages', { status: 'done', warnings: [{ text: 'No birth date', count: 3, names: ['a', 'b', 'c'] }] });
must(warningLine(warned).text === 'No birth date: 3 names' && warningLine(warned).people === 3, 'warning');
must(cardLine(warned, pa({ kind: 'run' })).tone === 'good', 'warned is not bad');
must(warningLine(step('ages')) === null, 'no warning');

// the banner
must(banner(pa()) === null && banner(pa({ running: 'run', kind: 'run' })) === null, 'none');
must(banner(failed).head === 'Step 3, Ages, failed. Nothing was saved.' && banner(failed).tone === 'bad', 'failed');
must(banner(pa({ kind: 'run', saved: { name: 'New one', backup: null } })).head === 'Saved to a new roster, New one.', 'new');
must(banner(pa({ kind: 'run', saved: { name: 'Mine', backup: 'x' } })).head.includes('backups folder'), 'replaced');
must(banner(pa({ kind: 'check' })).head === 'Checked: nothing to change.', 'check');
must(banner(pa({ cancelled: true })).head === 'Cancelled. Nothing was changed.', 'cancelled');

must(conflictCount([{ on: true }, { on: false }]) === 1, 'conflict count');
must(agesText('2 added since still have real birth dates. Check, then Apply.').endsWith('Tick Ages and update.'), 'ages words');
const line = ratingLine({ changed: 2, total: 700, modeled: 400, nhl: 300, ahl: 100, outside: 300 });
must(line.includes('2 ratings would change') && line.includes('700 roster players evaluated')
  && line.includes('other leagues unchanged'), 'rating line');
must(count(1, 'prospect') === '1 prospect' && count(2, 'prospect') === '2 prospects', 'count words');
console.log('OK');
'''


@pytest.mark.skipif(NODE is None, reason='node is not installed')
def test_update_rules():
    text = RULES.read_text(encoding='utf-8')
    code = '\n'.join(line for line in text.splitlines() if not line.strip().startswith('//')).replace('export ', '')
    done = subprocess.run([NODE, '--input-type=module', '-'], input=code + SCRIPT, capture_output=True, text=True,
                          encoding='utf-8', timeout=60)
    assert done.returncode == 0 and done.stdout.strip() == 'OK', done.stderr or done.stdout
