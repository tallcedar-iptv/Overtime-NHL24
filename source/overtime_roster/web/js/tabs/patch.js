// Patch (0.2.0): one Update page. The primary button runs the roster and prospects checks together; choices live
// behind Choose what, and more actions behind its closed panel.
import { html, cls, useState } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { Card, Button, Switch, Checkbox, Segmented, TextField, Tag, Modal, Empty, Dropdown } from '../ui.js';
import { saveRoster } from '../savebar.js';
import { STEPS, count, primary, checkButton, changeTitle, quietWarnings, conflictCount, ratingLine,
         canChoose } from '../update-rules.js';
import { useRegisterMore, useRegisterBar } from '../pagemore.js';

export const tip = 'Press Update: it checks today\'s NHL and lists every change before Apply.';

const MODES = [
  { value: 'roster', label: 'Roster update', title: "Today's NHL rosters and lines only. Existing ratings stay as they are." },
  { value: 'ratings', label: 'Roster + ratings', title: "Today's NHL rosters and lines plus ratings for every NHL and AHL player from raw stats." },
];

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

async function pickProspectsCsv() {
  const reply = await call('pick_folder', '');
  const path = reply && reply.type ? window.prompt('The full path of your prospects CSV folder (with prospects.csv):', '') : reply && reply.path;
  if (path && path.trim()) await call('prospectupdate_csv', path.trim());
}

async function saveProspectsTemplates() {
  const reply = await call('pick_folder', '');
  const path = reply && reply.type ? window.prompt('The full path of an empty folder for the templates:', '') : reply && reply.path;
  if (path && path.trim()) await call('prospectupdate_templates', path.trim());
}

const n0 = (v) => (Number(v) || 0).toLocaleString('en');
const scopeText = (c) => `${n0(c && c.total)} roster players evaluated: ${n0(c && c.modeled)} NHL/AHL modelled ` +
  `(${n0(c && c.nhl)} NHL, ${n0(c && c.ahl)} AHL), ${n0(c && c.outside)} other leagues unchanged`;
const groupsText = (g) => {
  const parts = Object.entries(g || {}).map(([k, v]) => `${k} ${v}`);
  return parts.length ? `Groups: ${parts.join(' · ')}` : 'Groups: not computed (prior rating kept)';
};

const Note = ({ warn, off, className, children }) => html`<div class=${cls('gp-note', warn && 'warn', off && 'off', className)}>${warn && html`<span class="gp-bang caution" aria-hidden="true">!</span>`}<span>${children}</span></div>`;
const Mark = ({ tone }) => tone === 'caution' || tone === 'bad'
  ? html`<span class=${cls('gp-bang', tone)} aria-hidden="true">!</span>`
  : tone === 'good' ? html`<span class="gp-dot good"></span>` : null;

const Order = ({ at }) => html`<ol class="gp-order">${STEPS.map((t, i) => html`<li key=${t}
  class=${cls(i === at && 'now', i < at && 'done')}><b>${i + 1}.</b><span>${t}</span></li>`)}</ol>`;

function SaveRow({ u, save }) {
  if (!save || !save.roster || !u.unsaved) return null;
  return html`<div class="gp-save">
    <span class="field-label">Save to</span>
    <${Segmented} options=${save.modes} value=${save.mode} disabled=${save.busy} onChange=${(v) => call('save_mode', v)}/>
    ${save.mode === 'new' && html`<${TextField} className="gp-save-name" value=${save.name} disabled=${save.busy}
      placeholder="Name of the new roster" onChange=${(t) => call('save_name', t)}/>`}
    <span class="sp"></span>
    <${Button} kind="primary" className="gp-save-go" data-pad-square disabled=${!save.button.enabled} onClick=${saveRoster}
      title="Writes the roster, after a backup">${save.button.text}<//>
  </div>`;
}

function Clubs({ p, busy }) {
  const rows = p.clubs.filter((c) => c.total > 0);
  return html`<div class="gp-clubs">
    ${p.counts.length > 0 && html`<div class="gp-chips gp-kinds">${p.counts.map((k) => html`<${Tag} key=${k.key}>${k.n} ${k.title.toLowerCase()}<//>`)}</div>`}
    <div class="gp-club-grid">${rows.map((c) => html`<div key=${c.code} class=${cls('gp-club', c.on > 0 && 'on')} data-club=${c.code}>
      <${Checkbox} on=${c.on > 0} disabled=${busy} title=${c.on ? `Leave ${c.name} as it is` : `Update ${c.name}`}
        onChange=${(on) => call('rosterupdate_club', c.code, on)}/>
      <button type="button" class="gp-club-open" title=${`${c.name}: ${c.text}. Show each change`}
          onClick=${() => call('rosterupdate_list', c.code)}>
        <span class="gp-club-name">${c.name}<span class="gp-group-count">${c.on === c.total ? c.total : `${c.on} of ${c.total}`}</span></span>
        <span class="gp-club-sub">${c.text}</span>
      </button>
    </div>`)}</div>
  </div>`;
}

function Conflicts({ p, busy }) {
  return html`<div class="gp-group-rows gp-conflicts">${p.conflicts.map((x) => html`<div key=${x.key} class=${cls('gp-layer', x.on && 'on')}>
    <div class="gp-layer-main">
      <div class="gp-layer-title"><span>${x.name}</span>${x.team && html`<${Tag}>${x.team}<//>`}</div>
      <div class="gp-layer-sub" title=${`${x.text}. ${x.reason}`}>${x.text}${x.reason ? `. ${x.reason}` : ''}</div>
    </div>
    <${Checkbox} on=${x.on} disabled=${busy} onChange=${(on) => call('rosterupdate_take', x.key, on)}>Change it<//>
  </div>`)}</div>`;
}

function Parts({ u, busy }) {
  return html`<div class="gp-group-rows">${u.switches.map((w) => html`<div key=${w.key}
      class=${cls('gp-layer', w.on && 'on')} data-key=${w.key}>
    <div class="gp-layer-main">
      <div class="gp-layer-title"><span>${w.title}</span></div>
      ${w.locked && html`<div class="gp-layer-sub">Switch on AHL clubs first.</div>`}
    </div>
    <span class=${cls('gp-sw-word', w.on && 'on')}>${w.on ? 'On' : 'Off'}</span>
    <${Switch} on=${w.on} disabled=${busy || w.locked} label=${w.title}
      onChange=${(on) => call('rosterupdate_option', w.key, on)}/>
  </div>`)}</div>
  <details class="gp-prospect-fold gp-parts-help"><summary>What each part does</summary>
    <ul class="gp-notes">${u.switches.map((w) => html`<li key=${w.key}><b>${w.title}:</b> ${w.sub} Source: ${w.source}.</li>`)}</ul>
  </details>`;
}

const BOARD_HELP = "Reorders each draft class's own ratings so the players the public rankings put first get the best of them. It adds no potential: the class has the same ratings as before, on other players.";
const SURER_HELP = 'Up to 32 players per class with strong public rankings get one likelihood step. It never changes a role or an overall.';
const RIGHTS_HELP = 'Players an NHL club drafted but has not signed are the prospects of the club that holds them today, trades included, instead of going back into the draft. A club keeps its best 8; the others go into the 2024 draft.';

function BoardOptions({ u, busy }) {
  const b = u.board || {};
  return html`<div class="gp-prospects-board">
    <div class="gp-prospects-opt">
      <${Checkbox} on=${!!b.order} disabled=${busy} onChange=${(on) => call('prospectupdate_board', 'order', on)}>Order real prospects by public rankings<//>
    </div>
    <div class="gp-prospects-opt">
      <${Checkbox} on=${!!b.certainty} disabled=${busy || !b.order} onChange=${(on) => call('prospectupdate_board', 'certainty', on)}>Make the strongest first-rounders surer<//>
    </div>
    <div class="gp-prospects-opt">
      <${Checkbox} on=${!!b.rights} disabled=${busy} onChange=${(on) => call('prospectupdate_board', 'rights', on)}>Keep drafted players with their NHL club<//>
    </div>
    <p class="small-note">${BOARD_HELP} ${SURER_HELP} ${RIGHTS_HELP}</p>
  </div>`;
}

function ProspectsChooser({ u, busy }) {
  const meta = u.meta || {};
  const counts = u.counts || {};
  const todo = (counts.add || 0) + (counts.update || 0);
  const applied = u.checked && !todo && counts.same > 0;
  const allIn = applied && Boolean(u.all_in);
  return html`<section class="gp-choose-part gp-prospects">
    <div class="gp-choose-head">
      <span class="field-label">Prospects</span>
      <span class="sp"></span>
      <span class="switch-label">Enable prospects update</span>
      <${Switch} on=${!!u.enabled} disabled=${busy} label="Enable prospects update"
        onChange=${(on) => call('prospectupdate_toggle', on)}/>
    </div>
    ${u.enabled && html`
      ${allIn && html`<div class="gp-now-state good" role="status"><span class="gp-dot good"></span><span>Already applied: every prospect is in this roster. No need to run it again.</span></div>`}
      <div class="gp-buttons">
        <${Button} kind=${applied ? 'ghost' : 'featured'} disabled=${!u.can.check} onClick=${() => call('prospectupdate_check')}>${u.checked ? 'Check again' : 'Check prospects'}<//>
        ${u.can.cancel && html`<${Button} kind="gold-line" onClick=${() => call('prospectupdate_cancel')}>Cancel<//>`}
        <${Button} kind="primary" disabled=${!u.can.apply} onClick=${() => call('prospectupdate_apply')}>
          Apply ${todo} ${todo === 1 ? 'change' : 'changes'}<//>
        <${Button} kind="gold-line" disabled=${!u.can.undo} onClick=${() => call('prospectupdate_undo')}>Undo prospects edit<//>
      </div>
      ${u.file && html`<div class="small-note gp-from-file">From your file, <b>${u.file.when}</b>.</div>`}
      ${u.roster && html`<span class="small-note">Roster: <b>${u.roster}</b></span>`}
      <${BoardOptions} u=${u} busy=${busy}/>
      <div class="gp-prospects-csv">
        <span class="small-note">Your own prospects: ${u.csv_folder ? html`<b>${u.csv_folder}</b>` : 'none (bundled prospects only)'}</span>
        <${Button} kind="gold-line" disabled=${busy} onClick=${pickProspectsCsv}>${u.csv_folder ? 'Change CSV folder' : 'Add a CSV folder'}<//>
        ${u.csv_folder && html`<${Button} kind="gold-line" disabled=${busy} onClick=${() => call('prospectupdate_csv', '')}>Stop using it<//>`}
        <${Button} kind="gold-line" disabled=${busy} onClick=${saveProspectsTemplates}>Save CSV templates<//>
      </div>
      ${!u.roster_open && html`<${Note}>Open a roster in Settings first.<//>`}
      ${u.problem && html`<div class="gp-note bad">${u.problem}</div>`}
      ${u.running && html`<div class="gp-note" role="status">${u.running === 'apply' ? 'Applying prospects…' : 'Checking prospects…'}</div>`}
      ${u.checked && html`<div class="gp-prospects-summary">
        <${Tag} tone=${todo ? 'good' : ''}>${counts.add || 0} new<//>
        <${Tag}>${counts.update || 0} updated<//>
        <${Tag}>${counts.same || 0} already up to date<//>
        <${Tag} tone=${counts.skip ? 'caution' : ''}>${counts.skip || 0} skipped<//>
        ${meta.board && html`<${Tag}>${meta.board.reordered} ordered by public rankings<//>`}
        ${meta.board && meta.board.certainty > 0 && html`<${Tag}>${meta.board.surer} surer first-rounders<//>`}
        ${meta.rights && html`<${Tag}>${meta.rights.kept} kept with their NHL club<//>`}
      </div>`}
      ${u.checked && (meta.warnings || []).map((text) => html`<${Note} key=${text}>${text}<//>`)}
      ${u.checked && (u.classes || []).length > 0 && html`<details class="gp-prospect-fold gp-classes">
        <summary>Draft classes (${u.classes.length})</summary>
        <div class="gp-prospects-classes">${u.classes.map((x) => html`<div key=${x.year} class="small-note"><b>${x.year} draft</b> (game ${x.game_year}): ${x.add} new, ${x.update} updated, ${x.same} already up to date, ${x.skip} skipped</div>`)}</div>
      </details>`}
      ${(u.changes || []).length > 0 && html`<div class="gp-prospect-list">${u.changes.map((x) => html`<div key=${x.key} class="gp-prospect-row">
        <span class=${cls('gp-rtag', x.action === 'add' ? 'high' : 'low')}>${x.action}</span>
        <span class="gp-rname">${x.name}</span><span class="gp-rpos">${x.position || ''}${x.team ? ` · ${x.team}` : ''}</span>
        <span class="gp-rnote">${x.text || x.reason || ''}</span>
      </div>`)}</div>`}
      ${(u.skipped || []).length > 0 && html`<details class="gp-prospect-fold">
        <summary>Skipped (${u.skipped.length})</summary>
        <div class="gp-prospect-list">${u.skipped.map((x) => html`<div key=${x.key} class="gp-prospect-row skipped">
          <span class="gp-rname">${x.name || '(unknown)'}</span><span class="gp-rnote">${x.reason || x.text || ''}</span>
        </div>`)}</div>
      </details>`}
    `}
  </section>`;
}

function Choose({ u, busy, open, onOpen }) {
  const p = u.plan;
  return html`<section class="gp-choose">
    <button type="button" class="gp-choose-toggle" aria-expanded=${open ? 'true' : 'false'} disabled=${!canChoose(u)}
        onClick=${() => onOpen(!open)}>Choose what</button>
    ${open && html`<div class="gp-choose-body">
      <section class="gp-choose-part"><div class="gp-part-head"><span class="field-label">Parts of the update</span>
        <span class="small-note">${u.switches.filter((w) => w.on).length} of ${u.switches.length} on</span></div>
        <${Parts} u=${u} busy=${busy}/></section>
      <section class="gp-choose-part">
        <div class="gp-part-head"><span class="field-label">Roster update alone</span></div>
        <div class="gp-buttons">
          <${Button} small disabled=${busy} onClick=${() => call('rosterupdate_check')}>${p ? (u.file ? "Check for today's update" : 'Check again') : 'Check'}<//>
          <${Button} small kind="featured" disabled=${busy || !u.chosen} onClick=${() => call('rosterupdate_apply')}>${u.chosen ? `Apply ${count(u.chosen, 'roster change')}` : 'Apply'}<//>
        </div>
      </section>
    </div>`}
  </section>`;
}

function ChangeList({ u, together, busy }) {
  const p = u.plan;
  const clubRows = p ? p.clubs.filter((c) => c.total > 0) : [];
  const pchanges = (together && together.changes) || [];
  const warnings = quietWarnings(p);
  const twarnings = (together && together.warnings) || [];
  const tclasses = (together && together.classes) || [];
  if (!p && !together) return null;
  return html`<section class="gp-changes" data-pad-list="patch-changes">
    <div class="gp-changes-head">
      <span class="field-label">What will change</span>
      <span class="small-note">${changeTitle(u, together) || (p && p.when ? `Compared ${p.when}` : 'Nothing to change.')}</span>
    </div>
    ${p && p.old && !busy && html`<${Note} warn>The roster was changed after this comparison. Check again.<//>`}
    ${warnings.map((x) => html`<${Note} warn key=${x.name}><b>${x.name}:</b> ${x.problem}<//>`)}
    ${together && together.problem && html`<${Note} warn>Prospects: ${together.problem}<//>`}
    ${twarnings.map((text) => html`<${Note} key=${text}>${text}<//>`)}
    ${(clubRows.length > 0 || pchanges.length > 0) && html`<div class="gp-changes-list">
      ${p && clubRows.length > 0 && html`<${Clubs} p=${p} busy=${busy}/>`}
      ${pchanges.length > 0 && html`<div class="gp-prospect-list">${pchanges.map((x) => html`<div key=${x.key} class="gp-prospect-row">
        <span class=${cls('gp-rtag', x.action === 'add' ? 'high' : 'low')}>${x.action}</span>
        <span class="gp-rname">${x.name}</span><span class="gp-rpos">${x.position || ''}${x.team ? ` · ${x.team}` : ''}</span>
        <span class="gp-rnote">${x.text || x.reason || ''}</span>
      </div>`)}</div>`}
    </div>`}
    ${p && p.notes.length > 0 && html`<details class="gp-notes-fold"><summary>Notes (${p.notes.length})</summary>
      <ul class="gp-notes">${p.notes.map((t, k) => html`<li key=${k}>${t}</li>`)}</ul></details>`}
    ${u.failed.length > 0 && html`<ul class="gp-notes">${u.failed.map((t, k) => html`<li key=${k}>${t}</li>`)}</ul>`}
    ${tclasses.length > 0 && html`<details class="gp-prospect-fold gp-classes"><summary>Draft classes (${tclasses.length})</summary>
      <div class="gp-prospects-classes">${tclasses.map((x) => html`<div key=${x.year} class="small-note"><b>${x.year} draft</b> (game ${x.game_year}): ${x.add} new, ${x.update} updated, ${x.same} already up to date, ${x.skip} skipped</div>`)}</div>
    </details>`}
    ${together && (together.skipped || []).length > 0 && html`<details class="gp-prospect-fold"><summary>Skipped (${together.skipped.length})</summary>
      <div class="gp-prospect-list">${together.skipped.map((x, k) => html`<div key=${k} class="gp-prospect-row skipped">
        <span class="gp-rname">${x.name || '(unknown)'}</span><span class="gp-rnote">${x.reason || ''}</span>
      </div>`)}</div></details>`}
  </section>`;
}

function UpdateCard({ u, pr, save }) {
  const [chooseOpen, setChooseOpen] = useState(false);
  const busy = u.busy;
  const p = u.plan;
  const together = u.together;
  const action = primary(u, together);
  const at = u.waiting || u.unsaved ? 2 : (u.chosen_all || 0) > 0 ? 1 : 0;
  return html`<${Card} title="Update" grow className="gp-main"
      aside=${html`<span class="gp-aside"><${Tag} tone=${u.unsaved ? 'caution' : 'good'}>${u.unsaved ? 'Not saved yet' : 'Saved'}<//></span>`}>
    <div class="card-body gp-top">
      <div class=${cls('gp-state', u.state.tone)} role="status"><${Mark} tone=${u.state.tone}/><span>${u.state.text}</span></div>
      ${u.file && html`<${Note} className="gp-from-file">From your file, <b>${u.file.when}</b>.${u.file.missing && u.file.missing.length ? ` The file has no ${u.file.missing.join(', ')} part; those changes are left out.` : ''}<//>`}
      <${Order} at=${at}/>
      <div class="gp-buttons">
        ${action && action.call && html`<${Button} big kind=${action.id === 'cancel' ? 'ghost' : 'primary'}
            className="gp-patch" disabled=${action.disabled}
            onClick=${action.id === 'cancel' ? () => call('rosterupdate_cancel') : () => call(...action.call)}>${action.label}<//>`}
        ${action && !action.call && html`<${Button} big kind="primary" className="gp-patch" disabled=${true}>${action.label}<//>`}
        <${Button} disabled=${busy || Boolean(u.done)} onClick=${() => call('rosterupdate_run')}
          title="One step for the roster alone: check today's NHL, apply the ticked changes and save (a backup is made).">Update & save<//>
      </div>
      ${u.done && html`<div class="small-note gp-done">${u.done}</div>`}
      <${SaveRow} u=${u} save=${save}/>
      <${Note} off=${Boolean(u.done) && !u.unsaved}>Then load it in NHL 24: Customize Rosters.<//>
      <${ChangeList} u=${u} together=${together} busy=${busy}/>
      ${pr && html`<${ProspectsChooser} u=${pr} busy=${busy}/>`}
      <${Choose} u=${u} busy=${busy} open=${chooseOpen} onOpen=${setChooseOpen}/>
    </div>
  <//>`;
}

function NowCard({ u }) {
  const w = u.now;
  const left = w.left;
  const tone = w.waiting ? 'caution' : w.updated ? 'good' : 'caution';
  return html`<${Card} title="What's in your roster now" className="gp-now">
    <div class="card-body gp-now-body">
      <div class=${cls('gp-now-state', tone)}><${Mark} tone=${tone}/><span>${
        w.waiting ? 'Updated here, not saved yet.'
        : w.updated ? `Updated ${w.updated}, ${w.updated_count.toLocaleString('en')} changes.` : 'Not updated with this app yet.'}</span></div>
      <dl class="gp-facts">
        <div><dt>Players</dt><dd>${w.nhl.toLocaleString('en')} on ${w.clubs} NHL clubs, ${w.free.toLocaleString('en')} free agents</dd></div>
        ${left && left.real > 0 && html`<div><dt>Real NHL</dt><dd>${left.matching.toLocaleString('en')} of ${left.real.toLocaleString('en')} players are on their club</dd></div>`}
        <div><dt>Left</dt><dd>${!left ? html`<span class="faint">—</span>`
          : html`<span class=${left.total ? '' : 'good-text'}>${left.total ? `${left.total.toLocaleString('en')} ${left.total === 1 ? 'difference' : 'differences'}` : 'No differences'}</span>
            <span class="faint"> · ${left.old ? 'before your last edit' : left.when}</span>`}</dd></div>
      </dl>
      ${!left && html`<div class="small-note">Press Update to compare.</div>`}
    </div>
  <//>`;
}

function BuildRow({ b, s }) {
  const running = s.run && s.run.id === b.id;
  return html`<div class=${cls('gp-build', b.can_update && 'new')} data-build=${b.id}>
    <div class="gp-build-head">
      <span class="gp-build-name">${b.name}</span>
      <span class="gp-build-v" title=${b.folder}>${b.installed || 'version unknown'}</span>
    </div>
    <div class=${cls('gp-build-sub', b.tone)}>${b.state}${b.newest && !b.can_update ? ` Newest: ${b.newest}${b.date ? ` (${b.date})` : ''}.` : ''}${
      b.can_update && b.date ? ` Released ${b.date}.` : ''}</div>
    ${(b.can_update || b.broken || running) && html`<div class="gp-build-acts">
      ${running && s.run.can_cancel && html`<${Button} small onClick=${() => call('patch_cancel')}>Cancel<//>`}
      ${b.broken && html`<${Button} small kind="primary" disabled=${s.busy} onClick=${() => call('patch_repair', b.id)}>Put the files back<//>`}
      ${b.can_update && !running && html`<${Button} small kind="primary" disabled=${s.busy} onClick=${() => call('patch_update', b.id)}>Update to ${b.newest}<//>`}
    </div>`}
  </div>`;
}

function BuildsCard({ s }) {
  const plain = "Press Check to see what is the newest.";
  const plainWords = "Press Check builds to see the newest.";
  const once = s.builds.some((b) => b.state === plain);
  return html`<${Card} title="Game builds" className="gp-builds-card">
    <div class="card-body gp-builds">
      ${s.builds.length === 0 ? html`<${Empty} small>No NHL 24 build was found.<//>` : s.builds.map((b) => html`<${BuildRow} key=${b.id} b=${once && b.state === plain ? { ...b, state: '' } : b} s=${s}/>`)}
      <div class="gp-build-acts"><${Button} small disabled=${s.busy} onClick=${() => call('patch_check')}>Check builds<//></div>
      <div class="gp-auto">
        <span class="small-note">${once ? plainWords : s.checked ? `Checked ${s.checked}` : 'Not checked yet'}</span>
      </div>
    </div>
  <//>`;
}

export default function Patch({ go }) {
  const s = useSlice('patch');
  const u = useSlice('rosterupdate');
  const pr = useSlice('prospectupdate');
  const save = useSlice('save');
  const r = useSlice('rosters');
  const ages = useSlice('ages');
  const [conflicts, setConflicts] = useState(false);
  const busy = !!(u && u.busy);
  const p = u && u.plan;
  const again = u ? checkButton(u) : null;
  const items = [];
  if (u) {
    const any = again || u.can_undo || u.can_save_file || p;
    if (again) items.push({ id: 'check-again', label: again.label, disabled: busy, run: () => call(...again.call) });
    if (p || u.can_save_file) items.push({ id: 'save-file', label: 'Save this update as a file', disabled: busy, run: saveUpdateFile });
    items.push({ id: 'use-file', label: 'Use an update file', disabled: busy, run: useUpdateFile });
    if (u.can_undo) items.push({ id: 'undo', label: 'Undo the update', disabled: busy, run: () => call('rosterupdate_undo') });
    const rc = p && p.rating_counts;
    const hasRatings = rc && (rc.total > 0 || rc.high + rc.medium + rc.low + rc.skipped > 0);
    if (hasRatings) {
      items.push({ head: 'Ratings Model' });
      items.push({ id: 'ratings', label: "See every NHL/AHL player's old and new overall", disabled: busy,
        title: `${ratingLine(rc)}. ${scopeText(rc)}`, run: () => call('rosterupdate_ratings', true) });
    }
    if (p && p.conflicts.length > 0) {
      items.push({ head: 'Changed by you' });
      items.push({ id: 'conflicts', label: `Changed by you (${conflictCount(p)} of ${p.conflicts.length} ticked)`, disabled: busy,
        run: () => setConflicts(true) });
    }
    if (s) {
      const run = s.run && s.run.id;
      const builds = s.builds.filter((b) => b.notes || b.rollback);
      if (builds.length || s.tool) {
        items.push({ head: 'Game builds' });
        builds.forEach((b) => {
          const isRun = run === b.id;
          if (b.notes) items.push({ id: `notes-${b.id}`, label: `What is new in ${b.name}`, disabled: busy, run: () => call('patch_notes', b.id) });
          if (b.notes) items.push({ id: `versions-${b.id}`, label: `Versions for ${b.name}...`, disabled: busy || isRun, run: () => call('patch_versions', b.id) });
          if (b.rollback && !isRun) items.push({ id: `rollback-${b.id}`, label: `Roll back ${b.name} to ${b.rollback.version || 'the one before'}`,
            disabled: busy, title: `Replaced ${b.rollback.when || ''}`, run: () => call('patch_rollback', b.id) });
        });
        if (s.tool) items.push({ id: 'tool', note: `hilals' roster tool ${s.tool.version} (${s.tool.date})${
          s.tool.newer === true ? ' is newer than the one this app reads saves with. Only to know: the app works without it.'
          : s.tool.newer === false ? ': nothing newer than what this app is built on.' : ' is the newest.'}` });
      }
      items.push({ head: 'Automatic check' });
      items.push({ id: 'auto', label: 'Check once a day', switch: true, on: s.auto, run: (on) => call('patch_auto', on) });
    }
  }
  const modeValue = u && u.mode && u.mode.ratings ? 'ratings' : 'roster';
  const rosterValue = u && u.roster ? u.roster.id : null;
  const rosterOpts = ((r && r.rows) || []).map((x) => ({ value: x.id, label: x.name }));
  if (u && u.roster && !rosterOpts.some((x) => String(x.value) === String(u.roster.id))) {
    rosterOpts.unshift({ value: u.roster.id, label: u.roster.name });
  }
  rosterOpts.push({ value: '__settings', label: 'Change in Settings' });
  useRegisterBar('patch', {
    main: html`<${Dropdown} which="main" glyph="L2" label="What to patch" value=${u ? modeValue : null}
      options=${MODES.map((m) => ({ value: m.value, label: m.label, title: m.title }))}
      onChange=${(v) => call('rosterupdate_mode', v)} />`,
    second: html`<${Dropdown} which="second" glyph="R2" label="Roster" value=${rosterValue} options=${rosterOpts}
      onChange=${(v) => v === '__settings' ? go('setup') : call('rosters_open', v)} />`,
  });
  useRegisterMore('patch', items);
  if (!s || !u) return null;
  return html`<div class="gp-page">
    ${conflicts && u.plan && p && p.conflicts.length > 0 && html`<${ConflictsWindow} p=${p} busy=${busy} onClose=${() => setConflicts(false)}/>`}
    <div class="columns gp" data-pad-group="patch">
      <div class="col gp-main-col" data-pad-group="patch-main" data-pad-list="patch-main">
        ${u.roster ? html`<${UpdateCard} u=${u} pr=${pr} save=${save}/>`
      : html`<${Card} title="Update" grow className="gp-main">
          <div class="card-body fill gp-empty">
            <p>No roster is open. Pick a saved roster of this build to update, or open one in Settings:</p>
            ${r && r.rows && r.rows.length > 0 && html`<div class="list gp-roster-pick" data-pad-list="roster-pick">${r.rows.map((x) => html`<div key=${x.id} class="item" role="button" tabindex="0"
                onClick=${() => call('rosters_open', x.id)}>
              <div class="main"><div class="title">${x.name}</div>${x.problem && html`<div class="sub su-problem">${x.problem}</div>`}${x.saved && html`<div class="sub">Saved ${x.saved}</div>`}</div>
              <${Button} small disabled=${r.busy} onClick=${(e) => { e.stopPropagation(); call('rosters_open', x.id); }}>Open<//>
            </div>`)}</div>`}
            ${(!r || !r.rows || !r.rows.length) && html`<p>${(r && r.empty) || 'No saved rosters in this build yet.'}</p>`}
            <${Button} kind="primary" onClick=${() => go('setup')}>Go to Settings<//>
          </div><//>`}
      </div>
      <div class="col gp-side" data-pad-group="patch-side" data-pad-list="patch-side">
        <${BuildsCard} s=${s}/>
        ${ages && ages.open && html`<${AgesCard} u=${ages}/>`}
        ${u.roster && html`<${NowCard} u=${u}/>`}
      </div>
    </div>
  </div>`;
}

function ConflictsWindow({ p, busy, onClose }) {
  return html`<${Modal} wide title="Changed by you" onClose=${onClose}
      buttons=${html`<${Button} kind="pick" big onClick=${onClose}>Close<//>`}>
    <p>${conflictCount(p)} of ${p.conflicts.length} ticked. The real NHL says otherwise: they stay as you made them, unless you tick them.</p>
    <${Conflicts} p=${p} busy=${busy}/>
  <//>`;
}

// birth dates moved to the calendar NHL 24's Franchise starts on
function AgesCard({ u }) {
  const busy = !!u.busy;
  const r = u.report;
  const applied = u.tone === 'good';
  return html`<${Card} title="Franchise ages" className="gp-ages">
    <div class="card-body gp-layers">
      <div class=${cls('gp-now-state', u.tone)} role="status"><${Mark} tone=${u.tone}/><span>${u.text}</span></div>
      <div class="gp-buttons">
        <${Button} kind="ghost" disabled=${!u.can.check} onClick=${() => call('ages_check')}>Check ages<//>
        <${Button} kind="primary" disabled=${!u.can.apply} onClick=${() => call('ages_apply')}>Apply...<//>
        <${Button} kind="gold-line" disabled=${!u.can.back} onClick=${() => call('ages_back')}>Back to real birth dates<//>
      </div>
      ${r && html`<div class="gp-prospects-summary">
        <${Tag} tone=${r.move ? 'good' : ''}>${r.move.toLocaleString('en')} ${r.move === 1 ? 'player moves' : 'players move'}<//>
        <${Tag}>Under 18 in a new Franchise: ${r.young_now.toLocaleString('en')} now, ${r.young_after.toLocaleString('en')} after<//>
      </div>`}
      ${r && r.samples.length > 0 && html`<table class="gp-ages-table">
        <thead><tr><th>Player</th><th>Franchise now</th><th>After</th><th>Real age</th></tr></thead>
        <tbody>${r.samples.map((x) => html`<tr key=${x.id}><td>${x.name}</td><td>${x.before}</td><td>${x.after}</td><td>${x.real}</td></tr>`)}</tbody>
      </table>`}
      ${r && r.warnings.map((w, i) => html`<${Note} key=${i} warn=${r.blocked > 0 && i === 0}>${w}<//>`)}
      ${applied && u.unsaved ? html`<${Note}>Press <b>Save</b> to keep it, then start a new Franchise.<//>`
        : html`<${Note} off=${applied}>Only a Franchise started after saving uses them.<//>`}
    </div>
  <//>`;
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
