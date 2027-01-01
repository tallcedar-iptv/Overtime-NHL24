// Patch: the four cards, Roster, Ratings, Ages and Prospects. Each has its Include tick, one line, a quiet warning and
// its own Settings. The engine behind the tick is patchall (app/patchall_ctl.py).
import { html, cls, useState } from '../lib.js';
import { call } from '../bridge.js';
import { Button, Checkbox, SwitchRow, Info, Fold } from '../ui.js';
import { agesText, cardLine, warningLine, conflictCount, ratingLine } from '../update-rules.js';

export const Note = ({ warn, off, className, children }) => html`<div class=${cls('gp-note', warn && 'warn', off && 'off', className)}>${warn && html`<span class="gp-bang" aria-hidden="true">!</span>`}<span>${children}</span></div>`;

const BOARD_HELP = "Reorders each draft class's own ratings so the players the public rankings put first get the best of them. It adds no potential: the class has the same ratings as before, on other players.";
const SURER_HELP = 'Up to 32 players per class with strong public rankings get one likelihood step. It never changes a role or an overall.';
const RIGHTS_HELP = 'Players an NHL club drafted but has not signed are the prospects of the club that holds them today, trades included, instead of going back into the draft. A club keeps its best 8; the others go into the 2024 draft.';
const RATINGS_HELP = 'NHL and AHL players are rated again from public stats. Other leagues keep their ratings.';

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

// Include off means off; Check prospects switches the prospects part on first
async function checkProspects(pr) {
  if (!pr.enabled) await call('prospectupdate_toggle', true);
  await call('prospectupdate_check');
}

function RosterSettings({ u, busy, conflicts, onConflicts }) {
  return html`<div class="gp-group-rows">${u.switches.map((w) => html`<div key=${w.key} class="gp-row" data-key=${w.key} data-pad-info>
      <${SwitchRow} label=${w.title} on=${w.on} disabled=${busy || w.locked}
        onChange=${(on) => call('rosterupdate_option', w.key, on)}/>
      <${Info} title=${w.title} narrow text=${`${w.sub} Source: ${w.source}.${w.locked ? ' Switch on AHL clubs first.' : ''}`}/>
    </div>`)}</div>
    <div class="gp-buttons">
      <${Button} small disabled=${!conflicts.length} onClick=${onConflicts}>Changed by you (${conflictCount(conflicts)})<//>
      <${Button} small disabled=${busy} onClick=${() => call('patchall_check', ['roster'], 'fresh')}>${u.file ? "Check for today's update" : 'Check again'}<//>
    </div>`;
}

function RatingsSettings({ u, busy }) {
  const rc = u.plan && u.plan.rating_counts;
  const has = !!(rc && (rc.total > 0 || rc.high + rc.medium + rc.low + rc.skipped > 0));
  return html`<div class="gp-row" data-pad-info><span class="gp-row-text">Ratings Model</span>
      <${Info} title="Ratings Model" narrow text=${RATINGS_HELP}/></div>
    <div class="gp-buttons">
      <${Button} small disabled=${busy || !has} onClick=${() => call('rosterupdate_ratings', true)}>Old and new overall<//>
    </div>
    <${Note}>${has ? ratingLine(rc) : 'Check first to see each player.'}<//>`;
}

function AgesSettings({ a, busy }) {
  if (!a || !a.open) return html`<${Note}>Open a roster to see its birth dates.<//>`;
  return html`<div class=${cls('gp-state', a.tone)} role="status">${agesText(a.text)}</div>
    <div class="gp-buttons">
      <${Button} small disabled=${busy || !a.can.check} onClick=${() => call('ages_check')}>Check ages<//>
      <${Button} small disabled=${busy || !a.can.back} onClick=${() => call('ages_back')}>Back to real birth dates<//>
    </div>
    <${Note}>Only a Franchise started after saving uses them.<//>`;
}

function BoardOptions({ u, busy }) {
  const b = u.board || {};
  return html`<div class="gp-prospects-board">
    <div class="gp-row" data-pad-info>
      <${Checkbox} on=${!!b.order} disabled=${busy} onChange=${(on) => call('prospectupdate_board', 'order', on)}>Order real prospects by public rankings<//>
      <${Info} title="Public rankings" narrow text=${BOARD_HELP}/>
    </div>
    <div class="gp-row" data-pad-info>
      <${Checkbox} on=${!!b.certainty} disabled=${busy || !b.order} onChange=${(on) => call('prospectupdate_board', 'certainty', on)}>Make the strongest first-rounders surer<//>
      <${Info} title="Surer first-rounders" narrow text=${SURER_HELP}/>
    </div>
    <div class="gp-row" data-pad-info>
      <${Checkbox} on=${!!b.rights} disabled=${busy} onChange=${(on) => call('prospectupdate_board', 'rights', on)}>Keep drafted players with their NHL club<//>
      <${Info} title="NHL rights" narrow text=${RIGHTS_HELP}/>
    </div>
  </div>`;
}

function ProspectsSettings({ u, busy }) {
  const counts = u.counts || {};
  const applied = u.checked && !((counts.add || 0) + (counts.update || 0)) && counts.same > 0;
  const allIn = applied && Boolean(u.all_in);
  return html`<div class="gp-buttons">
      <${Button} small disabled=${busy || !u.roster_open} onClick=${() => checkProspects(u)}>${u.checked ? 'Check again' : 'Check prospects'}<//>
      ${u.can.cancel && html`<${Button} small onClick=${() => call('prospectupdate_cancel')}>Cancel<//>`}
      <${Button} small disabled=${busy || !u.can.undo} onClick=${() => call('prospectupdate_undo')}>Undo prospects edit<//>
    </div>
    ${allIn && html`<${Note}>Already applied: every prospect is in this roster.<//>`}
    ${u.file && html`<${Note}>From your file, <b>${u.file.when}</b>.<//>`}
    ${u.problem && html`<div class="gp-note bad">${u.problem}</div>`}
    <${BoardOptions} u=${u} busy=${busy}/>
    <${Note}>Your own prospects: ${u.csv_folder ? html`<b>${u.csv_folder}</b>` : 'none'}<//>
    <div class="gp-buttons">
      <${Button} small disabled=${busy} onClick=${pickProspectsCsv}>${u.csv_folder ? 'Change CSV folder' : 'Add a CSV folder'}<//>
      ${u.csv_folder && html`<${Button} small disabled=${busy} onClick=${() => call('prospectupdate_csv', '')}>Stop using it<//>`}
      <${Button} small disabled=${busy} onClick=${saveProspectsTemplates}>Save CSV templates<//>
    </div>`;
}

export function StepCard({ n, step, pa, busy, extra, line2, asideText, children, onChanges, onWarnings }) {
  const line = cardLine(step, pa);
  const warn = warningLine(step);
  const more = line.changes || extra;
  const [open, setOpen] = useState(false);
  return html`<section class=${cls('sec', 'gp-card', !step.ticked && 'off', line.tone)} data-step-card=${step.id}>
    <h2><span class="gp-num">${n}</span><span>${step.title}</span>
      <span class="sec-aside"><${Checkbox} on=${step.ticked} disabled=${busy} title=${`Include ${step.title} in the update`}
        onChange=${(on) => call('patchall_step', step.id, on)}>Include<//></span></h2>
    <div class="gp-line" role="status">
      <span class="gp-line-text">${line.tone === 'bad' && html`<span class="gp-bang bad" aria-hidden="true">!</span>`}${line.tone === 'good' && html`<span class="gp-dot good" aria-hidden="true"></span>`}${line.text}</span>
      ${more && html`<${Button} small className="gp-view" onClick=${onChanges}>View changes<//>`}
    </div>
    ${line2 && html`<${Note} warn>${line2}<//>`}
    ${warn && html`<button type="button" class="gp-warn" onClick=${onWarnings}><span class="gp-bang" aria-hidden="true">!</span><span>${warn.text}</span></button>`}
    <${Fold} label="Settings" aside=${asideText} open=${open} onToggle=${setOpen}>${children}<//>
  </section>`;
}

export function settingsFor(id, { u, pr, ages, busy, conflicts, onConflicts }) {
  if (id === 'roster') return html`<${RosterSettings} u=${u} busy=${busy} conflicts=${conflicts} onConflicts=${onConflicts}/>`;
  if (id === 'ratings') return html`<${RatingsSettings} u=${u} busy=${busy}/>`;
  if (id === 'ages') return html`<${AgesSettings} a=${ages} busy=${busy}/>`;
  return pr ? html`<${ProspectsSettings} u=${pr} busy=${busy}/>` : null;
}

export function summaryFor(id, { u, pr }) {
  if (id === 'roster') return `${u.switches.filter((w) => w.on).length} of ${u.switches.length} on`;
  if (id === 'ratings') return 'Ratings Model';
  if (id === 'ages') return 'Birth dates';
  return pr && pr.board && pr.board.order ? 'Rankings on' : 'Rankings off';
}
