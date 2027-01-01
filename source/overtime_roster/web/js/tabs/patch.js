// Patch (0.2.1): four cards, Roster, Ratings, Ages and Prospects, and one button that checks, applies and saves the ticked
// ones (app/patchall_ctl.py). Game builds are in Settings; their notes and versions windows are still drawn here.
import { html, cls, useState, useEffect } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { Button, Checkbox, Segmented, TextField, Tag, Modal, Empty, Dropdown, StepRow } from '../ui.js';
import { saveRoster } from '../savebar.js';
import { copyText } from '../logs.js';
import { saveChoice, target, mainButton, banner, ticked } from '../update-rules.js';
import { useRegisterMore, useRegisterBar } from '../pagemore.js';
import { Note, StepCard, settingsFor, summaryFor } from './patch-cards.js';
import { ChangesWindow, WarningsWindow, ConflictsWindow } from './patch-windows.js';

export const tip = 'Update checks today\'s NHL, applies the ticked cards and saves.';

const n0 = (v) => (Number(v) || 0).toLocaleString('en');
const scopeText = (c) => `${n0(c && c.total)} roster players evaluated: ${n0(c && c.modeled)} NHL/AHL modelled ` +
  `(${n0(c && c.nhl)} NHL, ${n0(c && c.ahl)} AHL), ${n0(c && c.outside)} other leagues unchanged`;
const groupsText = (g) => {
  const parts = Object.entries(g || {}).map(([k, v]) => `${k} ${v}`);
  return parts.length ? `Groups: ${parts.join(' · ')}` : 'Groups: not computed (prior rating kept)';
};

async function saveUpdateFile() {
  const r = await call('rosterupdate_save_file');
  if (r && r.type) {
    const path = window.prompt('The full path of a folder to save the update file:', '');
    if (path && path.trim()) call('rosterupdate_save_file', path.trim());
  }
}

async function useUpdateFile() {
  const r = await call('rosterupdate_use_file');
  if (r && r.type) {
    const path = window.prompt('The full path of the update file (.otroster):', '');
    if (path && path.trim()) call('rosterupdate_use_file', path.trim());
  }
}

// whichever check is at work (mainButton names it)
const cancel = (name) => {
  if (name === 'patchall_cancel') call('patchall_cancel');
  else if (name === 'rosterupdate_cancel') call('rosterupdate_cancel');
  else call('prospectupdate_cancel');
};

// the roster has changes that are not written: an Undo, Back to real birth dates, a prospects undo
function SaveRow({ save }) {
  if (!save || !save.roster) return null;
  return html`<div class="gp-save">
    <span class="gp-save-label">Not saved yet</span>
    <${Segmented} options=${save.modes} value=${save.mode} disabled=${save.busy} onChange=${(v) => call('save_mode', v)}/>
    ${save.mode === 'new' && html`<${TextField} className="gp-save-name" value=${save.name} disabled=${save.busy}
      placeholder="Name of the new roster" onChange=${(t) => call('save_name', t)}/>`}
    <span class="sp"></span>
    <${Button} kind="primary" className="gp-save-go" data-pad-square disabled=${!save.button.enabled} onClick=${saveRoster}
      title="Writes the roster, after a backup">${save.button.text}<//>
  </div>`;
}

function Banner({ pa }) {
  const [copied, setCopied] = useState(false);
  useEffect(() => { setCopied(false); }, [pa.text]);
  const b = banner(pa);
  if (!b) return null;
  return html`<div class=${cls('gp-banner', b.tone)} role="status">
    <div class="gp-banner-words"><b>${b.head}</b>${b.text && html`<span>${b.text}</span>`}</div>
    ${(pa.text || pa.can_undo) && html`<div class="gp-banner-acts">
      ${pa.text && html`<${Button} small onClick=${() => copyText(pa.text).then(setCopied)}>${copied ? 'Copied' : 'Copy'}<//>`}
      ${pa.can_undo && html`<${Button} small disabled=${pa.busy} onClick=${() => call('patchall_undo')}>Undo<//>`}
    </div>`}
  </div>`;
}

function NowCard({ u, pa }) {
  const w = u.now;
  const left = w.left;
  const chip = pa.failed ? ['', 'Unchanged'] : u.unsaved ? ['caution', 'Not saved yet'] : ['good', 'Saved'];
  return html`<section class="sec gp-now">
    <h2><span>In your roster now</span><span class="sec-aside"><${Tag} tone=${chip[0]}>${chip[1]}<//></span></h2>
    <dl class="gp-facts">
      <div><dt>Players</dt><dd>${n0(w.nhl)} on ${w.clubs} NHL clubs, ${n0(w.free)} free agents</dd></div>
      ${left && left.real > 0 && html`<div><dt>Real NHL</dt><dd>${n0(left.matching)} of ${n0(left.real)} players are on their club</dd></div>`}
      <div><dt>Updated</dt><dd>${w.waiting ? 'Here, not saved' : w.updated ? `${w.updated}, ${n0(w.updated_count)} changes` : 'Not yet'}</dd></div>
      <div><dt>Left</dt><dd>${!left ? '—' : html`${left.total ? `${n0(left.total)} ${left.total === 1 ? 'difference' : 'differences'}` : 'No differences'}
        <span class="faint"> · ${left.old ? 'before your last edit' : left.when}</span>`}</dd></div>
    </dl>
  </section>`;
}

function NoRoster({ r, go }) {
  return html`<section class="sec gp-main">
    <h2><span>Update</span></h2>
    <div class="sec-body gp-empty">
      <p>No roster is open. Pick a saved roster of this build to update, or open one in Settings:</p>
      ${r && r.rows && r.rows.length > 0 && html`<div class="list gp-roster-pick" data-pad-list="roster-pick">${r.rows.map((x) => html`<div key=${x.id} class="item" role="button" tabindex="0"
          onClick=${() => call('rosters_open', x.id)}>
        <div class="main"><div class="title">${x.name}</div>${x.problem && html`<div class="sub su-problem">${x.problem}</div>`}${x.saved && html`<div class="sub">Saved ${x.saved}</div>`}</div>
        <${Button} small disabled=${r.busy} onClick=${(e) => { e.stopPropagation(); call('rosters_open', x.id); }}>Open<//>
      </div>`)}</div>`}
      ${(!r || !r.rows || !r.rows.length) && html`<p>${(r && r.empty) || 'No saved rosters in this build yet.'}</p>`}
      <${Button} kind="primary" onClick=${() => go('setup')}>Go to Settings<//>
    </div>
  </section>`;
}

export default function Patch({ go }) {
  const pa = useSlice('patchall');
  const u = useSlice('rosterupdate');
  const pr = useSlice('prospectupdate');
  const save = useSlice('save');
  const r = useSlice('rosters');
  const ages = useSlice('ages');
  const [shown, setShown] = useState(null);          // {what: 'changes' | 'warnings' | 'conflicts', id}
  const [pick, setPick] = useState('');
  const [name, setName] = useState('');
  const rosterId = u && u.roster ? u.roster.id : null;
  useEffect(() => { setPick(''); setName(''); setShown(null); }, [rosterId]);
  const busy = !!((pa && pa.busy) || (u && u.busy));
  const plan = u && u.plan;
  const steps = (pa && pa.steps) || [];
  // "Changed by you": the comparison's own (with ticks), else what the last run left alone
  const conflicts = plan && plan.conflicts.length ? plan.conflicts : steps.flatMap((s) => s.conflicts);
  const canTick = !!(plan && plan.conflicts.length);
  const source = pa && pa.file ? 'file' : 'fresh';
  const items = [];
  if (u && pa && u.roster) {
    items.push({ id: 'check-first', label: 'Check first (nothing is saved)', disabled: busy || !ticked(pa).length,
      run: () => call('patchall_check', null, source) });
    items.push({ id: 'undo', label: 'Undo the update', disabled: busy || !(pa.can_undo || u.can_undo),
      run: () => { if (pa.can_undo) call('patchall_undo'); else call('rosterupdate_undo'); } });
    items.push({ id: 'save-file', label: 'Save this update as a file', disabled: busy || !(plan || u.can_save_file), run: saveUpdateFile });
    items.push({ id: 'use-file', label: 'Use an update file', disabled: busy, run: useUpdateFile });
    items.push({ id: 'conflicts', label: 'Changed by you', disabled: !conflicts.length,
      run: () => setShown({ what: 'conflicts' }) });
  }
  const rosterOpts = ((r && r.rows) || []).map((x) => ({ value: x.id, label: x.name }));
  if (u && u.roster && !rosterOpts.some((x) => String(x.value) === String(u.roster.id))) {
    rosterOpts.unshift({ value: u.roster.id, label: u.roster.name });
  }
  rosterOpts.push({ value: '__settings', label: 'Change in Settings' });
  useRegisterBar('patch', {
    second: html`<${Dropdown} which="second" glyph="R2" label="Roster" value=${rosterId} options=${rosterOpts}
      onChange=${(v) => v === '__settings' ? go('setup') : call('rosters_open', v)} />`,
  });
  useRegisterMore('patch', items);
  if (!u || !pa) return null;
  const choice = saveChoice(pa, pick);
  const action = mainButton(pa, u, pr, choice.value);
  const run = () => call('patchall_run', null, target(choice.value, name), source);
  const step = shown && steps.find((s) => s.id === shown.id);
  const context = { u, pr, ages, busy, conflicts: conflicts.map((x) => ({ ...x, on: !!x.on })),
    onConflicts: () => setShown({ what: 'conflicts' }) };
  const agesOff = steps.some((s) => s.id === 'ages' && !s.ticked) && ages && ages.calendar === 'real';
  return html`<div class="gp-page">
    ${shown && shown.what === 'changes' && step && html`<${ChangesWindow} step=${step} pa=${pa} u=${u} pr=${pr} ages=${ages}
      busy=${busy} onConflicts=${context.onConflicts} onClose=${() => setShown(null)}/>`}
    ${shown && shown.what === 'warnings' && step && html`<${WarningsWindow} step=${step} onClose=${() => setShown(null)}/>`}
    ${shown && shown.what === 'conflicts' && html`<${ConflictsWindow} list=${context.conflicts} busy=${busy} ticks=${canTick}
      onClose=${() => setShown(null)}/>`}
    <div class="columns gp" data-pad-group="patch">
      <div class="col gp-main-col" data-pad-group="patch-main" data-pad-list="patch-main">
        ${!u.roster ? html`<${NoRoster} r=${r} go=${go}/>` : html`
          <${Banner} pa=${pa}/>
          ${u.file && html`<${Note} className="gp-from-file">From your file, <b>${u.file.when}</b>.${u.file.missing && u.file.missing.length ? ` The file has no ${u.file.missing.join(', ')} part; those changes are left out.` : ''}<//>`}
          ${u.state && u.state.tone === 'bad' && html`<div class="gp-note bad">${u.state.text}</div>`}
          ${steps.map((s, k) => {
            const after = s.id === 'roster' ? !!(plan && plan.clubs.some((c) => c.total > 0))
              : s.id === 'ages' ? !!(ages && ages.open && ages.report)
              : s.id === 'prospects' ? !!(pr && pr.checked) : false;
            return html`<${StepCard} key=${s.id} n=${k + 1} step=${s} pa=${pa} busy=${busy} extra=${after}
              asideText=${summaryFor(s.id, context)}
              line2=${s.id === 'prospects' && s.ticked && agesOff ? 'Without Ages, everyone but the new prospects is too young in Franchise.' : ''}
              onChanges=${() => setShown({ what: 'changes', id: s.id })}
              onWarnings=${() => setShown({ what: 'warnings', id: s.id })}>${settingsFor(s.id, context)}<//>`;
          })}
          <div class="gp-go">
            <div class="gp-to">
              <${StepRow} label="Save to" value=${choice.value} options=${choice.options} disabled=${busy} onChange=${setPick}/>
              ${choice.value === 'new' && html`<${TextField} className="gp-to-name" value=${name} disabled=${busy} delay=${0}
                placeholder="Name of the new roster (optional)" ariaLabel="Name of the new roster" onChange=${setName}/>`}
              <${Note}>${choice.note}<//>
            </div>
            <${Button} big block kind="primary" className="gp-patch" disabled=${action.disabled}
              onClick=${action.id === 'run' ? run : () => cancel(action.call)}>${action.label}<//>
            ${u.unsaved ? html`<${SaveRow} save=${save}/>` : null}
          </div>`}
      </div>
      <div class="col gp-side" data-pad-group="patch-side" data-pad-list="patch-side">
        ${u.roster && u.now && html`<${NowCard} u=${u} pa=${pa}/>`}
      </div>
    </div>
  </div>`;
}

// one club's changes, and a build's release notes (plain text, as GitHub gives it)
export function Modals() {
  const l = useSlice('rosterupdate_list');
  const f = useSlice('patch_notes');
  const v = useSlice('patch_versions');
  const rt = useSlice('rosterupdate_ratings');
  const closeList = () => call('rosterupdate_list', null);
  const closeNotes = () => call('patch_notes', '');
  const closeVersions = () => call('patch_versions', '');
  const closeRatings = () => call('rosterupdate_ratings', false);
  return html`<div class="gp-modals">
    ${l && l.open && html`<${Modal} wide title=${`${l.name}: ${l.rows.length} ${l.rows.length === 1 ? 'change' : 'changes'}`} className="gp-list-modal" onClose=${closeList}
        buttons=${html`<${Button} kind="pick" big onClick=${closeList}>Close<//>`}>
      ${l.rows.length === 0 ? html`<${Empty} small>Nothing to change here.<//>` : html`<ul class="gp-list">${l.rows.map((r) => html`<li key=${r.key}>
        <${Checkbox} on=${r.on} disabled=${l.busy} title=${r.on ? 'Leave this one out' : 'Make this change'} onChange=${(on) => call('rosterupdate_pick', r.key, on)}/>
        <span class="gp-list-name">${r.name}</span><span class="gp-list-pos">${r.position}</span>
        <span class="gp-list-text">${r.text}${r.reason && html`<span class="faint"> · ${r.reason}</span>`}</span>
      </li>`)}</ul>`}
    <//>`}
    ${f && f.open && html`<${Modal} wide title=${f.title} className="gp-notes-modal" onClose=${closeNotes}
        buttons=${html`<${Button} big onClick=${() => call('open_link', f.id)} title="Opens GitHub in your browser">GitHub page<//>
          <${Button} kind="pick" big onClick=${closeNotes}>Close<//>`}>
      ${f.rows.map((r) => html`<section key=${r.version}><h3>${r.version}<span class="faint"> · ${r.date}</span></h3><pre>${r.text}</pre></section>`)}
    <//>`}
    ${v && v.open && html`<${Modal} wide title=${v.title} className="gp-notes-modal" onClose=${closeVersions}
        buttons=${html`<${Button} kind="pick" big onClick=${closeVersions}>Close<//>`}>
      <p class="small-note">You have ${v.installed || 'an unknown version'}. Another version replaces only the program files beside nhl24.exe: your game, saves, settings and controls stay. Going back keeps the version you had, so Roll back brings it back.</p>
      <ul class="gp-vlist">${v.rows.map((r) => html`<li key=${r.tag}>
        <b>${r.version}</b><span class="faint">${r.date}</span>
        <span class="sp"></span>
        ${r.mine ? html`<span class="faint">yours</span>`
          : html`<${Button} small kind="gold-line" disabled=${v.busy || (v.run && v.run.id === v.id)}
              onClick=${() => { call('patch_versions', ''); call('patch_update', v.id, r.tag); }}>Install ${r.version}<//>`}
      </li>`)}</ul>
    <//>`}
    ${rt && rt.open && html`<${Modal} wide title="Ratings Model (MoneyPuck.com + NHL Edge + NHL.com + AHL stats)"
        className="gp-notes-modal gp-ratings-modal" onClose=${closeRatings}
        buttons=${html`<${Button} kind="pick" big onClick=${closeRatings}>Close<//>`}>
      <p class="small-note">Ratings Model from real stats: MoneyPuck.com public CSVs, NHL Edge and NHL.com club stats for NHL players; the AHL hockeytech feed for AHL players. The overall uses the proven formula over the groups; group ratings map to the card attributes. Players outside the NHL/AHL scope (ECHL, European, junior, legacy, free agents) are left unchanged and counted as other leagues unchanged; players with few games are rated from earlier seasons and age with a low-confidence reason, and players with no usable stats keep their rating. Fetched only when you press Check (user-triggered); nothing is fetched at startup or on tab show. Credit: MoneyPuck.com (non-commercial use, listed public CSVs only).</p>
      <div class="gp-rlegend"><span class="gp-rcount">${rt.counts.changed} would change</span><span>${scopeText(rt.counts)}</span><span>${rt.counts.high} high confidence</span><span>${rt.counts.medium} medium confidence</span><span>${rt.counts.low} low confidence</span><span>${rt.counts.skipped} left unchanged for too little data</span></div>
      <div class="gp-rlist">${rt.rows.map((r) => html`<div key=${r.key} class=${cls('gp-rrow', 'c-' + r.confidence, r.attrs.length && 'has')}>
        <span class=${cls('gp-rtag', r.confidence)}>${r.confidence}</span>
        <span class="gp-rname">${r.name}</span>
        <span class="gp-rpos">${r.league ? `${r.league} · ` : ''}${r.team}${r.position ? ` · ${r.position}` : ''}${r.type ? ` · ${r.type}` : ''}</span>
        <span class="gp-rover">${r.attrs.length ? `${r.overall} → ${r.new_overall}` : `${r.overall}${r.status === 'skipped' ? ' (kept)' : ', no change'}`}</span>
        <span class="gp-rgroups">${groupsText(r.groups)}</span>
        <span class="gp-rnote">${r.attrs.length ? r.attrs.map((a) => `${a.label} ${a.old} → ${a.new}`).join(', ') : (r.reason || r.groups && Object.keys(r.groups).length ? 'no attribute changes' : '')}</span>
      </div>`)}</div>
    <//>`}
  </div>`;
}
