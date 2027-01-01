// Patch: the windows behind the cards, View changes, the left-out names and "Changed by you".
import { html, cls, useState } from '../lib.js';
import { call } from '../bridge.js';
import { Button, Checkbox, Modal, Tag, Empty } from '../ui.js';
import { copyText } from '../logs.js';
import { count, conflictCount } from '../update-rules.js';

const Close = ({ onClose }) => html`<${Button} kind="pick" big onClick=${onClose}>Close<//>`;

const Rows = ({ rows }) => html`<div class="gp-rows">${rows.map((r, k) => html`<div key=${r.key || k} class="gp-change">
  <span class="gp-rname">${r.name}</span><span class="gp-rpos">${r.position || ''}${r.position && r.team ? ' · ' : ''}${r.team || ''}</span>
  <span class="gp-rnote">${r.text || ''}${r.reason ? html`<span class="faint"> · ${r.reason}</span>` : ''}</span>
</div>`)}</div>`;

export function WarningsWindow({ step, onClose }) {
  return html`<${Modal} wide title=${`${step.title}: left out and notes`} className="gp-warnings-modal" onClose=${onClose}
      buttons=${html`<${Close} onClose=${onClose}/>`}>
    <p>These are notes, not failures: everything else is done.</p>
    ${step.warnings.map((w, k) => html`<section key=${k}>
      <h3>${w.text}${w.count ? ` (${w.count.toLocaleString('en')})` : ''}</h3>
      ${w.names.length > 0 && html`<p class="gp-names">${w.names.join(', ')}</p>`}
    </section>`)}
  <//>`;
}

export function ConflictsWindow({ list, busy, ticks, onClose }) {
  return html`<${Modal} wide title="Changed by you" onClose=${onClose} buttons=${html`<${Close} onClose=${onClose}/>`}>
    <p>${conflictCount(list)} of ${list.length} ticked. The real NHL says otherwise: they stay as you made them, unless you tick them.</p>
    ${!ticks && html`<p>Check first (Tools) to tick them.</p>`}
    <div class="gp-conflicts">${list.map((x) => html`<div key=${x.key} class="gp-conflict">
      <div><b>${x.name}</b> ${x.team && html`<${Tag}>${x.team}<//>`}<div>${x.text}${x.reason ? `. ${x.reason}` : ''}</div></div>
      ${ticks && html`<${Checkbox} on=${x.on} disabled=${busy} onChange=${(on) => call('rosterupdate_take', x.key, on)}>Change it<//>`}
    </div>`)}</div>
  <//>`;
}

// the clubs of a check: a tick per club, and the name opens its changes with a tick each (window in patch.js)
function Clubs({ plan, busy }) {
  const rows = plan.clubs.filter((c) => c.total > 0);
  return html`<div class="gp-clubs">
    ${plan.counts.length > 0 && html`<div class="gp-chips">${plan.counts.map((k) => html`<${Tag} key=${k.key}>${k.n} ${k.title.toLowerCase()}<//>`)}</div>`}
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

function AgesReport({ report }) {
  return html`<div class="gp-chips">
      <${Tag} tone=${report.move ? 'good' : ''}>${report.move.toLocaleString('en')} ${report.move === 1 ? 'player moves' : 'players move'}<//>
      <${Tag}>Under 18 in a new Franchise: ${report.young_now.toLocaleString('en')} now, ${report.young_after.toLocaleString('en')} after<//>
    </div>
    ${report.samples.length > 0 && html`<table class="gp-ages-table">
      <thead><tr><th>Player</th><th>Franchise now</th><th>After</th><th>Real age</th></tr></thead>
      <tbody>${report.samples.map((x) => html`<tr key=${x.id}><td>${x.name}</td><td>${x.before}</td><td>${x.after}</td><td>${x.real}</td></tr>`)}</tbody>
    </table>`}
    ${report.warnings.map((w, k) => html`<p key=${k}>${w}</p>`)}`;
}

const classLine = (x) => `${x.year} draft (game ${x.game_year}): ${x.add} new, ${x.update} updated, ${x.same} already up to date, ${x.skip} skipped`;

function Prospects({ step, pr }) {
  const counts = step.counts || (pr && pr.checked && pr.counts) || null;
  const meta = (pr && pr.checked && pr.meta) || {};
  const classes = step.classes && step.classes.length ? step.classes : (pr && pr.checked && pr.classes) || [];
  const skipped = Array.isArray(step.skipped) ? step.skipped : (pr && pr.checked && pr.skipped) || [];
  return html`${counts && html`<div class="gp-chips">
      <${Tag}>${counts.add || 0} new<//><${Tag}>${counts.update || 0} updated<//>
      <${Tag}>${counts.same || 0} already up to date<//><${Tag} tone=${counts.skip ? 'caution' : ''}>${counts.skip || 0} skipped<//>
      ${meta.board && html`<${Tag}>${meta.board.reordered} ordered by public rankings<//>`}
      ${meta.board && meta.board.certainty > 0 && html`<${Tag}>${meta.board.surer} surer first-rounders<//>`}
      ${meta.rights && html`<${Tag}>${meta.rights.kept} kept with their NHL club<//>`}
    </div>`}
    ${(meta.warnings || []).map((t) => html`<p key=${t}>${t}</p>`)}
    ${classes.length > 0 && html`<h3>Draft classes (${classes.length})</h3>${classes.map((x) => html`<p key=${x.year}>${classLine(x)}</p>`)}`}
    ${skipped.length > 0 && html`<h3>Skipped (${skipped.length})</h3>
      <${Rows} rows=${skipped.map((x) => ({ key: x.key, name: x.name || '(unknown)', text: x.reason || x.text }))}/>`}`;
}

// one card's changes. After a check the roster's clubs can still be unticked; after a run it is the list of what was made.
export function ChangesWindow({ step, pa, u, pr, ages, busy, onConflicts, onClose }) {
  const [copied, setCopied] = useState(false);
  const plan = u.plan && !u.plan.old ? u.plan : null;
  const prospects = step.id === 'prospects' && !step.rows.length && pr && pr.checked ? pr.changes : [];
  const rows = step.rows.length ? step.rows : prospects;
  const report = step.id === 'ages' && ages && ages.open ? ages.report : null;
  const conflicts = step.conflicts || [];
  const made = pa.kind === 'run' ? `${count(rows.length, 'change')} made${pa.saved ? ' and saved' : ''}.`
    : `${count(rows.length, 'change')}. Nothing is saved yet.`;
  const copy = () => {
    const text = step.text || rows.map((r) => `${r.name}${r.team ? ` (${r.team})` : ''}: ${r.text}`).join('\n');
    copyText(text).then((ok) => setCopied(ok));
  };
  return html`<${Modal} wide title=${`${step.title}: changes`} className="gp-changes-modal" onClose=${onClose}
      buttons=${html`${rows.length > 0 && html`<${Button} big onClick=${copy}>${copied ? 'Copied' : 'Copy text'}<//>`}<${Close} onClose=${onClose}/>`}>
    <div data-pad-list="patch-changes">
      ${step.id === 'roster' && u.plan && u.plan.old && html`<p>The roster was changed after this check.</p>`}
      ${step.id === 'roster' && plan && pa.kind !== 'run' && html`<${Clubs} plan=${plan} busy=${busy}/>`}
      ${step.id === 'ratings' && u.plan && u.plan.rating_counts && html`<p>
        <${Button} small disabled=${busy} onClick=${() => call('rosterupdate_ratings', true)}>Old and new overall<//></p>`}
      ${report && html`<${AgesReport} report=${report}/>`}
      ${rows.length > 0 && html`<p>${made}</p><${Rows} rows=${rows}/>`}
      ${!rows.length && !report && !(step.id === 'roster' && plan) && html`<${Empty} small>Nothing to change.<//>`}
      ${conflicts.length > 0 && html`<h3>Left as you made them (${conflicts.length})</h3><${Rows} rows=${conflicts}/>
        <${Button} small onClick=${onConflicts}>Changed by you<//>`}
      ${step.id === 'prospects' && html`<${Prospects} step=${step} pr=${pr}/>`}
      ${step.id === 'roster' && u.plan && u.plan.notes.length > 0 && html`<h3>Notes (${u.plan.notes.length})</h3>
        ${u.plan.notes.map((t, k) => html`<p key=${k}>${t}</p>`)}`}
    </div>
  <//>`;
}
