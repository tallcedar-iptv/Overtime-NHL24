// Patch. Left: 1 Roster update (today's NHL rosters into the open roster: Check, Apply, Save). Right: 2 What's in your
// roster now, then Franchise ages (ages_ctl.py, slice `ages`), 3 Game builds (newer versions of the two builds from GitHub). Patch's builder owns this file.
// Slices: `rosterupdate`, `rosterupdate_list` (rosterupdate_ctl.py), `patch`, `patch_notes` (patch_ctl.py), and `save`
// with its calls for where it is saved (save_ctl.py).
import { html, cls, useState } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { Card, Button, Switch, Checkbox, Segmented, TextField, Info, Tag, Modal, Empty, Why } from '../ui.js';
import { saveRoster } from '../savebar.js';

export const tip = "Press Update & save: it checks today's NHL, applies the ticked changes and saves the roster in one step.";

const ENTER = { check: { label: 'Check', run: () => call('rosterupdate_check') },
                apply: { label: 'Apply', run: () => call('rosterupdate_apply') } };
export const enter = (s) => ENTER[s.next] || null;

const ABOUT = [
  { head: 'How it goes', items: [
    "Check downloads today's rosters and compares the open roster with them. Nothing is changed.",
    'Apply makes the ticked changes in the open roster. Undo takes all of them back.',
    'Save writes the roster, after a backup. Until then NHL 24 does not see the update.',
    'Update & save does Check, Apply and Save in one step (changes you made by hand stay for review).',
    'After saving, in NHL 24 open Customize Rosters and load the custom roster. Start a new Franchise or Season after loading it; existing Franchise saves keep the roster they were created with.',
  ] },
  { head: 'What to patch', items: [
    "Roster update puts in today's NHL only: moves, new players, releases, numbers, captains and real lines. Nobody's existing rating is changed; a new player's overall is an estimate from this season's numbers.",
    'Roster + ratings does all of that and also computes ratings for every NHL and AHL player in the open roster from real stats: MoneyPuck.com public CSVs + NHL Edge + NHL.com club stats for NHL players, and AHL hockeytech feed stats for AHL players. It changes only the card attributes and overall; players outside the NHL/AHL scope (ECHL, European, junior, legacy, free agents) are left unchanged and shown as other leagues unchanged in the counts.',
  ] },
  { head: 'Ratings Model', items: [
    'The model is computed from MoneyPuck.com public CSVs (cached on your PC), NHL Edge, NHL.com club stats and the AHL feed stats. Only pressing Check downloads anything: nothing is fetched at startup or on tab show, and nothing is applied until you press Apply. The ratings are worked out with a model fitted offline to those public numbers (an approximation, not an exact reproduction). Players with few games are rated from earlier seasons and age and marked low confidence; players with no usable numbers keep their rating.',
    "The overall is worked out from the group ratings with the proven formula: forwards 16/16/16/20/10/22, defencemen 9/11/10/11/9/50, goalies 60/20/20, floor((sum + 30) / 100). Turning group ratings into the card's attributes is this app's best estimate, not the original model's code. A player's type, role, potential, position, number and letters are left as they are.",
    'Credit: MoneyPuck.com (non-commercial use, listed public CSVs only), NHL Edge, NHL.com and the AHL hockeytech feed.',
  ] },
  { head: 'What it does not do', items: [
    'What you changed by hand is left alone, unless you tick it.',
    'Contracts, salaries and injuries are not in it.',
  ] },
];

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

const n0 = (v) => (Number(v) || 0).toLocaleString('en');
const scopeText = (c) => `${n0(c.total)} roster players evaluated: ${n0(c.modeled)} NHL/AHL modelled ` +
  `(${n0(c.nhl)} NHL, ${n0(c.ahl)} AHL), ${n0(c.outside)} other leagues unchanged`;
const groupsText = (g) => {
  const parts = Object.entries(g || {}).map(([k, v]) => `${k} ${v}`);
  return parts.length ? `Groups: ${parts.join(' · ')}` : 'Groups: not computed (prior rating kept)';
};

const FOLDS = 'overtime24.patch.open';
function readFold() {
  try { return localStorage.getItem(FOLDS); } catch (e) { return null; }
}

// one short line under a card's buttons: grey, and dimmed once there is nothing left to do; yellow (`warn`) only for a
// real problem
const Note = ({ warn, off, className, children }) => html`<div class=${cls('gp-note', warn && 'warn', off && 'off', className)}>${children}</div>`;

// a group's head: its fold, what is in it, what sits at its right
function Group({ id, title, count, sub, open, onOpen, on, right, children }) {
  return html`<section class=${cls('gp-group', on && 'on', open && 'open')} data-key=${id}>
    <div class="gp-group-head">
      <button type="button" class="gp-group-fold" aria-expanded=${open ? 'true' : 'false'} onClick=${() => onOpen(!open)}
          title=${open ? 'Fold' : 'Show'}>
        <span class="gp-chev" aria-hidden="true"></span>
        <span class="gp-group-text">
          <span class="gp-group-title">${title}${count && html`<span class="gp-group-count">${count}</span>`}</span>
          <span class="gp-group-sub" title=${sub}>${sub}</span>
        </span>
      </button>
      ${right}
    </div>
    ${open && children}
  </section>`;
}

function Parts({ u, busy }) {
  return html`<div class="gp-group-rows">${u.switches.map((w) => html`<div key=${w.key}
      class=${cls('gp-layer', w.on && 'on')} data-key=${w.key}>
    <div class="gp-layer-main">
      <div class="gp-layer-title"><span>${w.title}</span></div>
      <div class="gp-layer-sub" title=${w.sub}>${w.locked ? 'Switch on AHL clubs first.' : w.sub}</div>
    </div>
    <${Info} title=${w.title} text=${`${w.sub} Source: ${w.source}.`}/>
    <${Switch} on=${w.on} disabled=${busy || w.locked} label=${w.title}
      onChange=${(on) => call('rosterupdate_option', w.key, on)}/>
  </div>`)}</div>`;
}

// the changes by club: the tick takes or leaves a whole club, the name opens its list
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

const Order = ({ at }) => html`<ol class="gp-order">${['Check', 'Apply', 'Save'].map((t, i) => html`<li key=${t}
  class=${cls(i === at && 'now', i < at && 'done')}><b>${i + 1}</b><span>${t}</span></li>`)}</ol>`;

// where Save writes: the same choice as the Save bar under the team tabs
function SaveRow({ u, save }) {
  if (!save || !save.roster || !u.unsaved) return null;
  return html`<div class="gp-save">
    <span class="field-label">Save to</span>
    <${Segmented} options=${save.modes} value=${save.mode} disabled=${save.busy} onChange=${(v) => call('save_mode', v)}/>
    ${save.mode === 'new' && html`<${TextField} className="gp-save-name" value=${save.name} disabled=${save.busy}
      placeholder="Name of the new roster" onChange=${(t) => call('save_name', t)}/>`}
    <span class="sp"></span>
    <${Button} kind="primary" className="gp-save-go" disabled=${!save.button.enabled} onClick=${saveRoster}
      title="Writes the roster, after a backup">${save.button.text}<//>
  </div>`;
}

function RosterCard({ u, save, go }) {
  const [fold, setFold] = useState(readFold);
  const p = u.plan;
  const busy = u.busy;
  const checked = Boolean(p);
  const open = fold || (p && p.total ? 'changes' : 'parts');
  const set = (id, on) => {
    const next = on ? id : 'none';
    setFold(next);
    try { localStorage.setItem(FOLDS, next); } catch (e) { /* a private window: not kept */ }
  };
  const on = u.switches.filter((w) => w.on).length;
  const troubled = p ? p.sources.filter((x) => x.problem) : [];
  const at = u.waiting ? 2 : u.chosen ? 1 : 0;
  return html`<${Card} n="1" title="Roster update" grow featured className="gp-main"
      aside=${html`<${Tag} tone=${u.unsaved ? 'caution' : 'good'}>${u.unsaved ? 'Not saved yet' : 'Saved'}<//>
        ${checked && at > 0 && html`<${Button} small className="gp-refresh" disabled=${busy} onClick=${() => call('rosterupdate_check')}
          title="Gets today's rosters and compares again">${u.file ? "Check for today's update" : 'Check again'}<//>`}`}>
    <div class="card-body gp-top">
      <div class=${cls('gp-state', u.state.tone)} role="status"><span class="gp-mark"></span><span>${u.state.text}</span></div>
      ${u.file && html`<${Note} className="gp-from-file">From your file, <b>${u.file.when}</b>.${u.file.missing && u.file.missing.length ? ` The file has no ${u.file.missing.join(', ')} part; those changes are left out.` : ''}<//>`}
      <${Order} at=${at}/>
      <div class="gp-buttons">
        ${u.run && u.run.can_cancel ? html`<${Button} big className="gp-patch" onClick=${() => call('rosterupdate_cancel')}>Cancel<//>`
          : at === 1 ? html`<${Button} kind="featured" big className="gp-patch" disabled=${busy}
            onClick=${() => call('rosterupdate_apply')}>Apply ${u.chosen.toLocaleString('en')} ${(u.chosen === 1 ? 'change' : 'changes')}<//>`
          : html`<${Button} kind=${checked ? 'ghost' : 'featured'} big className="gp-patch" disabled=${busy}
            onClick=${() => call('rosterupdate_check')}>${(p ? (u.file ? "Check for today's update" : 'Check again') : 'Check')}<//>`}
        <${Button} big kind="primary" className="gp-patch-run" disabled=${busy || Boolean(u.done)}
          onClick=${() => call('rosterupdate_run')}
          title="One step: check today's NHL, apply the ticked changes and save the roster (a backup is made). Changes you made by hand stay for review.">
          Update & save<//>
        ${(checked || u.can_save_file) && html`<${Button} small disabled=${busy} onClick=${saveUpdateFile}
          title="Save the pages this check used as a file you can open on another roster, folder or PC">Save this update as a file<//>`}
        <${Button} small disabled=${busy} onClick=${useUpdateFile}
          title="Open an update file saved by a check, also without internet">Use an update file<//>
        <${Info} title="The roster update" sections=${ABOUT} label="What the roster update does"/>
        ${u.can_undo && html`<${Button} kind="gold-line" disabled=${busy} title="Takes the whole update back"
          onClick=${() => call('rosterupdate_undo')}>Undo the update<//>`}
        <span class="sp"></span>
        <span class="gp-from" title=${u.roster.place}><span class="field-label">Roster</span><b>${u.roster.name}</b></span>
        <${Button} small onClick=${() => go('setup')}>Change it in Setup<//>
      </div>
      ${u.done && html`<div class="small-note gp-done">${u.done}</div>`}
      <${SaveRow} u=${u} save=${save}/>
      <${Note} off=${Boolean(u.done) && !u.unsaved} className="gp-load-hint">After saving, load <b>${u.roster.name}</b> in NHL 24 under <b>Customize Rosters</b>.<//>
    </div>
    <div class="card-body gp-layers">
      ${u.mode && html`<div class="gp-mode">
        <span class="field-label">What to patch</span>
        <${Segmented} options=${MODES} value=${u.mode.ratings ? 'ratings' : 'roster'} disabled=${busy}
          onChange=${(v) => call('rosterupdate_mode', v)}/>
        <span class="small-note">${u.mode.ratings
            ? "Today's rosters and lines, and ratings from real stats."
            : "Today's rosters and lines. Ratings stay as they are."}</span>
      </div>`}
      <div class="gp-layers-head">
        <span class="field-label">What the update puts in</span>
        <span class="small-note gp-hint">${p ? `Compared ${p.when}` : 'Looking changes nothing.'}</span>
      </div>
      ${troubled.map((x) => html`<${Note} warn key=${x.name}><b>${x.name}:</b> ${x.problem}${x.saved && x.as_of ? ` The copy of ${x.as_of} is used.` : ''}<//>`)}
      ${p && p.old && !busy && html`<${Note} warn>The roster was changed after this comparison. Press Check again.<//>`}
      ${p && p.conflicts.length > 0 && html`<${Group} id="conflicts" title="Changed by you" on=${p.conflicts.some((x) => x.on)}
          count=${`${p.conflicts.filter((x) => x.on).length} of ${p.conflicts.length} ticked`}
          sub="The real NHL says otherwise. They stay as you made them, unless you tick them."
          open=${open === 'conflicts'} onOpen=${(v) => set('conflicts', v)}><${Conflicts} p=${p} busy=${busy}/><//>`}
      ${p && p.total > 0 && html`<${Group} id="changes" title="Changes by club" on=${u.chosen > 0}
          count=${`${p.total.toLocaleString('en')} in ${p.clubs.filter((c) => c.total && c.code).length} NHL clubs`}
          sub="Untick a club to leave it as it is; press its name to see each change."
          open=${open === 'changes'} onOpen=${(v) => set('changes', v)}><${Clubs} p=${p} busy=${busy}/><//>`}
      ${p && p.rating_counts && (p.rating_counts.total > 0 || p.rating_counts.high + p.rating_counts.medium + p.rating_counts.low + p.rating_counts.skipped > 0) && html`<${Group} id="ratingrefresh"
          title="Ratings Model" on=${p.rating_counts.changed > 0}
          count=${p.rating_counts.changed > 0 ? `${p.rating_counts.changed} would change` : 'already applied'}
          sub=${`${scopeText(p.rating_counts)} · ${p.rating_counts.changed > 0 ? `${p.rating_counts.high} high confidence, ${p.rating_counts.medium} medium confidence, ${p.rating_counts.low} low confidence, ${p.rating_counts.skipped} left unchanged for too little data` : 'no rating changes to make: this roster already has these ratings'}`}
          open=${open === 'ratingrefresh'} onOpen=${(v) => set('ratingrefresh', v)}>
        <div class="gp-rsum">
          <p class="small-note">Ratings Model from real stats (MoneyPuck.com + NHL Edge + NHL.com + AHL stats): MoneyPuck.com public CSVs, NHL Edge and NHL.com club stats for NHL players; AHL hockeytech stats for AHL players. Group ratings map to the card's attributes; the overall uses the proven formula over the groups. Players outside the NHL/AHL scope (ECHL, European, junior, legacy, free agents) are left unchanged and shown above as other leagues unchanged; players with few games are rated from earlier seasons and age with a low-confidence reason, and players with no usable stats keep their rating. Fetched only when you press Check.</p>
          <${Button} small onClick=${() => call('rosterupdate_ratings', true)}>See every NHL/AHL player's old and new overall<//>
        </div>
      <//>`}
      <${Group} id="parts" title="Parts of the update" count=${`${on} of ${u.switches.length} on`} on=${on > 0}
          sub="Clubs, new players, numbers, letters, lines, AHL." open=${open === 'parts'}
          onOpen=${(v) => set('parts', v)}><${Parts} u=${u} busy=${busy}/><//>
      ${(u.failed.length > 0 || (p && p.notes.length > 0)) && html`<${Group} id="notes" title="To know"
          count=${u.failed.length + (p ? p.notes.length : 0)} sub=${u.failed[0] || p.notes[0]} open=${open === 'notes'}
          onOpen=${(v) => set('notes', v)}><ul class="gp-notes">${u.failed.concat(p ? p.notes : []).map((t, k) => html`<li key=${k}>${t}</li>`)}</ul><//>`}
    </div>
  <//>`;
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

const BOARD_HELP = "Reorders each draft class's own ratings so the players the public rankings put first get the best of them. It adds no potential: the class has the same ratings as before, on other players.";
const SURER_HELP = 'Up to 32 players per class with strong public rankings get one likelihood step. It never changes a role or an overall.';
const RIGHTS_HELP = 'Players an NHL club drafted but has not signed are the prospects of the club that holds them today, trades included, instead of going back into the draft. A club keeps its best 8; the others go into the 2024 draft.';

function BoardOptions({ u, busy }) {
  const b = u.board || {};
  return html`<div class="gp-prospects-board">
    <div class="gp-prospects-opt">
      <${Checkbox} on=${!!b.order} disabled=${busy} onChange=${(on) => call('prospectupdate_board', 'order', on)}>Order real prospects by public rankings<//>
      <${Info} text=${BOARD_HELP} label="What ordering by public rankings does"/>
    </div>
    <div class="gp-prospects-opt">
      <${Checkbox} on=${!!b.certainty} disabled=${busy || !b.order} onChange=${(on) => call('prospectupdate_board', 'certainty', on)}>Make the strongest first-rounders surer<//>
      <${Info} text=${SURER_HELP} label="What making first-rounders surer does"/>
    </div>
    <div class="gp-prospects-opt">
      <${Checkbox} on=${!!b.rights} disabled=${busy} onChange=${(on) => call('prospectupdate_board', 'rights', on)}>Keep drafted players with their NHL club<//>
      <${Info} text=${RIGHTS_HELP} label="What keeping drafted players with their club does"/>
    </div>
  </div>`;
}

const PROSPECTS = [
  { head: 'What it adds', items: [
    "Adds the bundled, credited draft prospects to the open roster in the game's fixed calendar: each real draft class is written as the game's draft class three years earlier (2027 as 2024, 2028 as 2025, up to 2030 as 2027), and drafted players no club keeps join the 2027 class.",
    'Every prospect is put on a club Franchise keeps: their own junior or European club when the game has it, otherwise another one with room. A prospect no such club has room for is left out.',
    'When only a birth year is known, the day is set to 1 July and the list says it is an estimate; with no year either, the prospect is skipped.',
  ] },
  { head: 'How it goes', items: [
    'Check reads from NHL.com who holds each drafted player today, so trades are followed. Without a connection it uses the bundled list and says so. Check only compares, Apply makes one edit you can undo, and nothing is written until Save.',
    'Then load this custom roster in NHL 24 under Customize Rosters and start a new Franchise or Season. Existing Franchise saves keep their old draft class.',
    "Run it again on an older prospects save: it moves prospects written under their real year into the game's years and adds team rows to players that were team-0 only.",
  ] },
  { head: 'Draft-board order', items: [
    "Off by default. On, each draft class keeps exactly the ratings the model gave it, but they are handed out again so the players the public rankings put first get the best of them (forwards, defence and goalies each among themselves). Nobody's potential goes up; a player can get a lower overall or role than before.",
    'Surer first-rounders (needs the order): up to 32 players per class whom two or more public lists rank, or whom an NHL club drafted in the first two rounds, get one likelihood step. It never changes a role or an overall, and it is the only part that can raise a peak (by one or two).',
    "Both change only what the next Check plans. Turn them off and press Check again to go back to the model's own ratings.",
  ] },
  { head: 'Drafted players', items: [
    'On by default: a player an NHL club drafted but has not signed is a prospect of the club that holds him today, with his real draft, round and pick. He plays for a junior or European club, no NHL or AHL roster changes, and he is in no draft class.',
    'Each club keeps its best 8. The others go into the game\'s 2024 draft. Drafted players the bundled list does not have are added from NHL.com and rated on their pick and age.',
    'Off, all of them go into the 2024 draft, so any club can take them.',
    'In the draft again, a first-round pick gets 3 overall more and is a step surer, a second-rounder gets 2 and a third-rounder 1, unless the ranking order is on.',
    'Franchise sets the draft class by age. A player who is too old for the 2024 class is made younger, and the list says by how many years.',
    'It changes only what the next Check plans. Tick or untick it, press Check again and Apply.',
  ] },
  { head: 'Your own prospects', items: [
    'A CSV folder adds or corrects prospects on top of the bundled ones. Save the templates into an empty folder, put your own players in place of the example rows (the examples are never added), then add the folder and press Check.',
    'A blank cell keeps the bundled value, and every problem is listed with its file, line and column.',
  ] },
];

function ProspectsCard({ u }) {
  const busy = !!u.busy;
  const meta = u.meta || {};
  const counts = u.counts || {};
  const todo = (counts.add || 0) + (counts.update || 0);
  const applied = u.checked && !todo && counts.same > 0;
  const allIn = applied && Boolean(u.all_in);
  return html`<${Card} title="Prospects update (experimental)" className="gp-prospects">
    <div class="card-body gp-layers">
      <${Note} off=${applied}>Adds real draft prospects for a new Franchise.<//>
      <div class="gp-prospects-head">
        <${Switch} on=${!!u.enabled} disabled=${busy}
          onChange=${(on) => call('prospectupdate_toggle', on)}>Enable prospects update<//>
        <${Info} title="The prospects update" sections=${PROSPECTS} label="What the prospects update does"/>
        ${u.roster && html`<span class="small-note">Roster: <b>${u.roster}</b></span>`}
      </div>
      ${u.enabled && html`
        ${allIn && html`<div class="gp-now-state good" role="status"><span class="gp-dot good"></span><span>Already applied: every prospect is in this roster. No need to run it again.</span></div>`}
        <div class="gp-buttons">
          <${Button} kind=${applied ? 'ghost' : 'featured'} disabled=${!u.can.check} onClick=${() => call('prospectupdate_check')}>${u.checked ? 'Check again' : 'Check prospects'}<//>
          ${u.can.cancel && html`<${Button} kind="gold-line" onClick=${() => call('prospectupdate_cancel')}>Cancel<//>`}
          <${Button} kind="primary" disabled=${!u.can.apply} onClick=${() => call('prospectupdate_apply')}>
            Apply ${(counts.add || 0) + (counts.update || 0)} ${((counts.add || 0) + (counts.update || 0)) === 1 ? 'change' : 'changes'}<//>
          <${Button} kind="gold-line" disabled=${!u.can.undo} onClick=${() => call('prospectupdate_undo')}>Undo prospects edit<//>
          ${u.checked && html`<${Button} kind="gold-line" disabled=${busy} onClick=${saveUpdateFile}>Save this update as a file<//>`}
          <${Button} kind="gold-line" disabled=${busy} onClick=${useUpdateFile}>Use an update file<//>
        </div>
        ${u.file && html`<div class="small-note gp-from-file">From your file, <b>${u.file.when}</b>.</div>`}
        <${BoardOptions} u=${u} busy=${busy}/>
        <div class="gp-prospects-csv">
          <span class="small-note">Your own prospects: ${u.csv_folder ? html`<b>${u.csv_folder}</b>` : 'none (bundled prospects only)'}</span>
          <${Button} kind="gold-line" disabled=${busy} onClick=${pickProspectsCsv}>${u.csv_folder ? 'Change CSV folder' : 'Add a CSV folder'}<//>
          ${u.csv_folder && html`<${Button} kind="gold-line" disabled=${busy} onClick=${() => call('prospectupdate_csv', '')}>Stop using it<//>`}
          <${Button} kind="gold-line" disabled=${busy} onClick=${saveProspectsTemplates}>Save CSV templates<//>
        </div>
        ${!u.roster_open && html`<${Note}>Open a roster in Setup first.<//>`}
        ${u.problem && html`<${Why} text=${u.problem}/>`}
        ${u.running && html`<div class="gp-note" role="status">${u.running === 'apply' ? 'Applying prospects…' : 'Checking prospects…'}</div>`}
        ${u.checked && html`<div class="gp-prospects-summary">
          <${Tag} tone=${(counts.add || 0) + (counts.update || 0) ? 'good' : ''}>${counts.add || 0} new<//>
          <${Tag}>${counts.update || 0} updated<//>
          <${Tag}>${counts.same || 0} already up to date<//>
          <${Tag} tone=${counts.skip ? 'caution' : ''}>${counts.skip || 0} skipped<//>
          ${meta.board && html`<${Tag} title="Players who carry another player's ratings from their own class">${meta.board.reordered} ordered by public rankings<//>`}
          ${meta.board && meta.board.certainty > 0 && html`<${Tag}>${meta.board.surer} surer first-rounders<//>`}
          ${meta.rights && html`<${Tag} title="Drafted but unsigned players, written as prospects of the club that holds them today">${meta.rights.kept} kept with their NHL club<//>`}
          ${meta.dataset_id && html`<span class="small-note">${meta.dataset_id}${meta.as_of ? ` · as of ${meta.as_of}` : ''}</span>`}
        </div>`}
        ${u.checked && (meta.warnings || []).map((text) => html`<${Note} key=${text}>${text}<//>`)}
        ${u.checked && (u.classes || []).length > 0 && html`<div class="gp-prospects-classes">
          ${u.classes.map((x) => html`<div key=${x.year} class="small-note"><b>${x.year} draft</b> (game ${x.game_year}): ${x.add} new, ${x.update} updated, ${x.same} already up to date, ${x.skip} skipped</div>`)}
        </div>`}
        ${(u.changes || []).length > 0 && html`<details class="gp-prospect-fold" open>
          <summary>Prospects to ${counts.add && counts.update ? 'add or update' : counts.add ? 'add' : 'update'} (${u.changes.length})</summary>
          <div class="gp-prospect-list">${u.changes.map((x) => html`<div key=${x.key} class="gp-prospect-row">
            <span class=${cls('gp-rtag', x.action === 'add' ? 'high' : 'low')}>${x.action}</span>
            <span class="gp-rname">${x.name}</span><span class="gp-rpos">${x.position || ''}${x.team ? ` · ${x.team}` : ''}</span>
            <span class="gp-rnote">${x.text || x.reason || ''}</span>
          </div>`)}</div>
        </details>`}
        ${(u.skipped || []).length > 0 && html`<details class="gp-prospect-fold">
          <summary>Skipped (${u.skipped.length})</summary>
          <div class="gp-prospect-list">${u.skipped.map((x) => html`<div key=${x.key} class="gp-prospect-row skipped">
            <span class="gp-rname">${x.name || '(unknown)'}</span><span class="gp-rnote">${x.reason || x.text || ''}</span>
          </div>`)}</div>
        </details>`}
        <${Note} off=${applied && !u.can.undo}>After Apply, press <b>Save</b>, then start a new Franchise.<//>
      `}
    </div>
  <//>`;
}

// birth dates moved to the calendar NHL 24's Franchise starts on
function AgesCard({ u }) {
  const busy = !!u.busy;
  const r = u.report;
  const applied = u.tone === 'good';
  return html`<${Card} title="Franchise ages" className="gp-ages">
    <div class="card-body gp-layers">
      <div class=${cls('gp-now-state', u.tone)} role="status"><span class=${cls('gp-dot', u.tone)}></span><span>${u.text}</span></div>
      <div class="gp-buttons">
        <${Button} kind=${applied ? 'ghost' : 'featured'} disabled=${!u.can.check} onClick=${() => call('ages_check')}>Check ages<//>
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
        : html`<${Note} off=${applied}>Only a Franchise you start after saving uses the new ages.<//>`}
    </div>
  <//>`;
}

// counted from the open roster itself
function NowCard({ u }) {
  const w = u.now;
  const left = w.left;
  const tone = w.waiting ? 'caution' : w.updated ? 'good' : 'caution';
  return html`<${Card} n="2" title="What's in your roster now" className="gp-now">
    <div class="card-body gp-now-body">
      <div class=${cls('gp-now-state', tone)}><span class=${cls('gp-dot', tone)}></span><span>${
        w.waiting ? 'Updated here, not saved yet.'
        : w.updated ? `Updated ${w.updated}, ${w.updated_count.toLocaleString('en')} changes.` : 'Not updated with this app yet.'}</span></div>
      <dl class="gp-facts">
        <div><dt>Players</dt><dd>${w.nhl.toLocaleString('en')} on ${w.clubs} NHL clubs, ${w.free.toLocaleString('en')} free agents</dd></div>
        ${left && left.real > 0 && html`<div><dt>Real NHL</dt><dd>${left.matching.toLocaleString('en')} of ${left.real.toLocaleString('en')} players are on their club</dd></div>`}
        <div><dt>Left</dt><dd>${!left ? html`<span class="faint">Press Check to compare.</span>`
          : html`<span class=${left.total ? '' : 'good-text'}>${left.total ? `${left.total.toLocaleString('en')} ${left.total === 1 ? 'difference' : 'differences'}` : 'No differences'}</span>
            <span class="faint"> · ${left.old ? 'before your last edit' : left.when}</span>`}</dd></div>
      </dl>
    </div>
  <//>`;
}

function BuildRow({ b, s }) {
  const running = s.run && s.run.id === b.id;
  return html`<div class=${cls('gp-build', b.can_update && 'new')} data-build=${b.id}>
    <div class="gp-build-head">
      <span class="gp-build-name">${b.name}</span>
      <span class="gp-build-v" title=${b.folder}>${b.installed || 'version unknown'}</span>
      <span class="sp"></span>
      ${b.notes && html`<${Button} small kind="link" onClick=${() => call('patch_notes', b.id)}>What is new<//>`}
      ${b.notes && html`<${Button} small kind="link" disabled=${running} onClick=${() => call('patch_versions', b.id)}
        title="Every version on GitHub: install an older one if a newer one does not work">Versions...<//>`}
    </div>
    <div class=${cls('gp-build-sub', b.tone)}>${b.state}${b.newest && !b.can_update ? ` Newest: ${b.newest}${b.date ? ` (${b.date})` : ''}.` : ''}${
      b.can_update && b.date ? ` Released ${b.date}.` : ''}</div>
    ${(b.can_update || b.rollback || b.broken || running) && html`<div class="gp-build-acts">
      ${running && s.run.can_cancel && html`<${Button} small onClick=${() => call('patch_cancel')}>Cancel<//>`}
      ${b.broken && html`<${Button} small kind="primary" disabled=${s.busy} onClick=${() => call('patch_repair', b.id)}>Put the files back<//>`}
      ${b.can_update && !running && html`<${Button} small kind="primary" disabled=${s.busy} onClick=${() => call('patch_update', b.id)}
        title="Replaces the program files only. Your game, saves, settings and controls stay.">Update to ${b.newest}<//>`}
      ${b.rollback && !running && html`<${Button} small kind="gold-line" disabled=${s.busy} onClick=${() => call('patch_rollback', b.id)}
        title=${`Replaced ${b.rollback.when}`}>Roll back to ${b.rollback.version || 'the one before'}<//>`}
    </div>`}
  </div>`;
}

function BuildsCard({ s, n }) {
  return html`<${Card} n=${n} title="Game builds" className="gp-builds-card"
      aside=${html`<${Button} small disabled=${s.busy} onClick=${() => call('patch_check')}
        title="Asks GitHub for the newest versions">Check<//>`}>
    <div class="card-body gp-builds">
      ${s.builds.length === 0 ? html`<${Empty} small>No NHL 24 build was found.<//>` : s.builds.map((b) => html`<${BuildRow} key=${b.id} b=${b} s=${s}/>`)}
      <div class="gp-auto">
        <${Switch} on=${s.auto} onChange=${(on) => call('patch_auto', on)}>Check once a day when I open Patch<//>
        <span class="small-note">${s.checked ? `Checked ${s.checked}` : 'Not checked yet'}</span>
      </div>
      ${s.tool && html`<div class="small-note">hilals' roster tool ${s.tool.version} (${s.tool.date})${
        s.tool.newer === true ? ' is newer than the one this app reads saves with. Only to know: the app works without it.'
        : s.tool.newer === false ? ': nothing newer than what this app is built on.' : ' is the newest.'}</div>`}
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
  if (!s || !u) return null;
  return html`<div class="columns gp">
    <div class="col">${u.roster ? html`<${RosterCard} u=${u} save=${save} go=${go}/>`
      : html`<${Card} n="1" title="Roster update" grow featured className="gp-main">
          <div class="card-body fill gp-empty">
            <p>No roster is open. Pick a saved roster of this build to update, or open one in Setup:</p>
            ${r && r.rows && r.rows.length > 0 && html`<div class="list gp-roster-pick">${r.rows.map((x) => html`<div key=${x.id} class="item" role="button" tabindex="0"
                onClick=${() => call('rosters_open', x.id)}>
              <div class="main"><div class="title">${x.name}</div>${x.problem && html`<div class="sub su-problem">${x.problem}</div>`}${x.saved && html`<div class="sub">Saved ${x.saved}</div>`}</div>
              <${Button} small disabled=${r.busy} onClick=${(e) => { e.stopPropagation(); call('rosters_open', x.id); }}>Open<//>
            </div>`)}</div>`}
            ${(!r || !r.rows || !r.rows.length) && html`<p>${(r && r.empty) || 'No saved rosters in this build yet.'}</p>`}
            <${Button} kind="primary" onClick=${() => go('setup')}>Go to Setup<//>
          </div><//>`}
      ${ages && ages.open && html`<${AgesCard} u=${ages}/>`}
      ${pr && html`<${ProspectsCard} u=${pr}/>`}</div>
    <div class="col gp-side">
      ${u.roster && html`<${NowCard} u=${u}/>`}
      <${BuildsCard} s=${s} n=${u.roster ? '3' : '2'}/>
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
