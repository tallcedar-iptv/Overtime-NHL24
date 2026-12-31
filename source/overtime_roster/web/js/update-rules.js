// The Patch tab's pure rules: one primary Update button, a combined change count, and quiet notes.
export const STEPS = ['Check', 'Apply', 'Save'];

export function count(n, one, many) {
  return `${Number(n || 0).toLocaleString('en')} ${Number(n || 0) === 1 ? one : (many || one + 's')}`;
}

export function hasChanges(u, together) {
  return Number(u && u.chosen_all) > 0 || Number(together && together.chosen) > 0;
}

export function primary(u, together) {
  if (!u || !u.roster) return null;
  if (u.run && u.run.can_cancel) {
    return { id: 'cancel', call: ['rosterupdate_cancel'], label: 'Cancel', kind: 'secondary', disabled: false };
  }
  const n = Number(u.chosen_all != null ? u.chosen_all : (u.chosen || 0) + Number((together || {}).chosen || 0));
  if (hasChanges(u, together)) {
    const args = together ? ['rosterupdate_apply', 'all'] : ['rosterupdate_apply'];
    return { id: 'apply', call: args, label: `Apply ${count(n, 'change')}`, kind: 'primary', disabled: !!u.busy };
  }
  if (u.plan && u.plan.old) {
    return { id: 'check', call: ['rosterupdate_check', 'all'], label: 'Check again', kind: 'primary',
             disabled: !!u.busy };
  }
  if (u.plan && u.done) {
    return { id: 'done', call: null, label: 'Up to date', kind: 'primary', disabled: true };
  }
  return { id: 'check', call: ['rosterupdate_check', 'all'], label: 'Update', kind: 'primary', disabled: !!u.busy };
}

export function checkButton(u) {
  if (!u || !u.roster || u.busy) return null;
  if (u.run && u.run.can_cancel) return null;
  if (u.plan) return { call: ['rosterupdate_check', 'all'], label: u.file ? "Check for today's update" : 'Check again' };
  return null;
}

export function changeTitle(u, together) {
  const roster = Number((u && u.chosen) || 0);
  const prospects = Number((together && together.chosen) || 0);
  const bits = [];
  if (roster) bits.push(count(roster, 'roster change'));
  if (prospects) bits.push(count(prospects, 'prospect'));
  return bits.join(', ');
}

export function quietWarnings(plan) {
  return ((plan && plan.sources) || []).filter((x) => x && x.problem && !x.saved);
}

export function conflictCount(plan) {
  return ((plan && plan.conflicts) || []).filter((x) => x.on).length;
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

export function canChoose(u) {
  return !!(u && u.roster && !u.busy);
}

export function moreBadge(u, together, pr) {
  const n = ((u && u.switches) || []).filter((w) => w.on).length;
  const prospects = pr && pr.enabled ? 1 : 0;
  return `${n + prospects} on`;
}
