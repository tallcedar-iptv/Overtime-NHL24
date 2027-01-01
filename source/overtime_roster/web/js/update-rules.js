// The Patch page's pure rules: what the one main button says, where a run is saved, the line on each of the four cards
// and the banner after a run. No DOM here (tests/test_update_rules.py runs it in node).
export const STEPS = ['roster', 'ratings', 'ages', 'prospects'];
export const WHAT = {
  roster: "Today's NHL clubs, numbers and lines",
  ratings: 'New ratings for NHL and AHL players',
  ages: 'Right ages in a new Franchise',
  prospects: 'Junior, college and European players',
};
export const PICK_FIRST = 'Patched before. Pick a new roster or one to replace.';

export function count(n, one, many) {
  return `${Number(n || 0).toLocaleString('en')} ${Number(n || 0) === 1 ? one : (many || one + 's')}`;
}

export function ticked(pa) {
  return ((pa && pa.steps) || []).filter((s) => s.ticked).map((s) => s.id);
}

// the choices of the Save to row, and the one that stands. `pick`: what the player chose ('' nothing yet). A roster
// patched before has nothing picked until the player picks.
export function saveChoice(pa, pick) {
  const targets = (pa && pa.targets) || [];
  const names = targets.map((t) => t.name);
  const options = targets.map((t) => ({ value: t.slot, label: names.indexOf(t.name) !== names.lastIndexOf(t.name)
    ? `${t.name} (${t.label})` : t.name }));
  if (pa && pa.can_new) options.push({ value: 'new', label: 'New roster' });
  const has = (v) => options.some((o) => o.value === v);
  let value = has(pick) ? pick : '';
  if (!value && pa && !pa.patched_before) {
    const open = targets.find((t) => t.open);
    value = open ? open.slot : has('new') ? 'new' : '';
  }
  if (!value) options.unshift({ value: '', label: 'Choose...' });
  const at = options.find((o) => o.value === value);
  const note = !value ? PICK_FIRST
    : value === 'new' ? 'A new roster. The ones you have are not touched.'
    : `Replaces ${at.label}. A backup is made first.`;
  return { value, options, note };
}

export function target(value, name) {
  if (!value) return null;
  return value === 'new' ? { new: name || '' } : { slot: value };
}

// the one button. `u`: slice rosterupdate, `pr`: slice prospectupdate (their own checks can be cancelled here too)
export function mainButton(pa, u, pr, value) {
  if (!pa) return null;
  if (pa.running) return { id: 'cancel', call: 'patchall_cancel', label: 'Cancel', disabled: false };
  if (u && u.run && u.run.can_cancel) return { id: 'cancel', call: 'rosterupdate_cancel', label: 'Cancel', disabled: false };
  if (pr && pr.can && pr.can.cancel) return { id: 'cancel', call: 'prospectupdate_cancel', label: 'Cancel', disabled: false };
  const n = ticked(pa).length;
  const label = pa.failed ? 'Try again' : n === STEPS.length ? 'Update all' : 'Update selected';
  return { id: 'run', call: 'patchall_run', label, disabled: !!pa.busy || !n || !value };
}

const nothing = (s) => !s.rows.length;

// what one card says: {text, tone: '' | 'good' | 'bad' | 'busy', changes: whether View changes has something to show}
export function cardLine(step, pa) {
  const plain = { text: WHAT[step.id], tone: '', changes: false };
  const bad = pa && pa.failed;
  if (pa && pa.running) {
    if (step.status === 'running') return { text: 'Working...', tone: 'busy', changes: false };
    if (step.status === 'done') return { text: 'Ready, not saved yet', tone: 'busy', changes: false };
    if (step.status === 'waiting') return { text: 'Waiting', tone: '', changes: false };
    return plain;
  }
  if (step.status === 'failed') return { text: `Failed: ${bad ? bad.why : 'it could not be done'}`, tone: 'bad', changes: false };
  if (bad) {
    if (step.status === 'done') return { text: 'Worked, not saved', tone: '', changes: false };
    return step.ticked ? { text: 'Not run', tone: '', changes: false } : plain;
  }
  if (step.status !== 'done') return plain;
  const some = !nothing(step) || (step.conflicts || []).length > 0;
  if (nothing(step)) {
    return { text: step.all_in ? 'Every prospect is already in this roster' : 'Done: nothing to change', tone: 'good',
             changes: some };
  }
  const many = step.id === 'ages' ? count(step.count, 'birth date') : step.summary || count(step.count, 'change');
  if (pa.kind === 'check') {
    const to = step.id === 'ages' ? `${many} to move` : step.summary ? `To make: ${many}` : `${many} to make`;
    return { text: to, tone: 'good', changes: true };
  }
  return { text: `Done: ${many}${step.id === 'ages' ? ' moved' : ''}`, tone: 'good', changes: true };
}

// the words over the cards after a run: {tone: 'good' | 'bad' | '', head, text} or null
export function banner(pa) {
  if (!pa || pa.running) return null;
  if (pa.failed) {
    const n = STEPS.indexOf(pa.failed.step) + 1;
    return { tone: 'bad', head: `${n ? `Step ${n}, ${pa.failed.title},` : pa.failed.title} failed. Nothing was saved.`,
             text: `Why: ${pa.failed.why} Your roster is as it was.` };
  }
  if (pa.cancelled) return { tone: '', head: 'Cancelled. Nothing was changed.', text: '' };
  const n = (pa.steps || []).reduce((a, s) => a + (s.count || 0), 0);
  if (pa.kind === 'check') {
    if (pa.old) return { tone: '', head: 'The roster was changed after this check.', text: 'Update checks again first.' };
    return { tone: '', head: n ? `Checked: ${count(n, 'change')} to make. Nothing is saved yet.` : 'Checked: nothing to change.',
             text: n ? 'Press View changes to see them or untick some.' : '' };
  }
  if (pa.kind !== 'run') return null;
  if (!pa.saved) return { tone: 'good', head: 'Nothing had to be changed.', text: '' };
  const where = pa.saved.backup ? `Saved to ${pa.saved.name}. The one before is in the backups folder.`
    : `Saved to a new roster, ${pa.saved.name}.`;
  return { tone: 'good', head: where, text: 'Load it in NHL 24: Customize Rosters.' };
}

// left-out players and notes of a step, one quiet line: {text, people} or null
export function warningLine(step) {
  const list = (step && step.warnings) || [];
  if (!list.length) return null;
  const people = list.reduce((a, w) => a + (w.count || 0), 0);
  if (list.length === 1) return { text: list[0].count ? `${list[0].text}: ${count(list[0].count, 'name')}` : list[0].text, people };
  return { text: `${count(list.length, 'note')}${people ? `, ${count(people, 'name')}` : ''}. Nothing is wrong: press to read`, people };
}

export function agesText(text) {
  return String(text || '').replace(/Check, then Apply\./, 'Tick Ages and update.')
    .replace(/^Not applied yet:/, 'Not moved yet:');
}

export function conflictCount(list) {
  return (list || []).filter((x) => x.on).length;
}

export function ratingLine(counts) {
  if (!counts) return '';
  const by = Number(counts.changed || 0);
  const scope = `${Number(counts.total || 0).toLocaleString('en')} roster players evaluated: ` +
    `${Number(counts.modeled || 0).toLocaleString('en')} NHL/AHL modelled ` +
    `(${Number(counts.nhl || 0)} NHL, ${Number(counts.ahl || 0)} AHL), ` +
    `${Number(counts.outside || 0).toLocaleString('en')} other leagues unchanged`;
  return by ? `${count(by, 'rating')} would change · ${scope}` : `already applied · ${scope}`;
}
