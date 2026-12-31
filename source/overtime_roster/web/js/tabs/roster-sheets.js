// The Roster tab's spreadsheet buttons, the window with what an import would change (app/sheets_ctl.py, slice `sheets`), and the
// Check roster window (roster_ctl.py problems()).
import { html, cls, useState, useEffect } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { Button, Modal, Field } from '../ui.js';

// Windows' picker; in a browser (no window to show it in) Python answers {type: true} and the path is typed
export function SheetsButtons({ busy }) {
  const [asking, setAsking] = useState(null);       // 'sheets_export' | 'sheets_import'
  const press = (name) => call(name).then((r) => { if (r && r.type) setAsking(name); });
  return html`<${Button} small className="ro-sheet-btn ro-export" disabled=${busy} onClick=${() => press('sheets_export')}
      title="Write every player's ratings to an .xlsx file in a folder you pick">Export to spreadsheet<//>
    <${Button} small className="ro-sheet-btn ro-import-sheet" disabled=${busy} onClick=${() => press('sheets_import')}
      title="Read a spreadsheet you changed. You see what would change first">Import spreadsheet<//>
    ${asking && html`<${PathWindow} name=${asking} onClose=${() => setAsking(null)}/>`}`;
}

export function PathWindow({ name, onClose }) {
  const [text, setText] = useState('');
  const [problem, setProblem] = useState('');
  const out = name === 'sheets_export';
  const run = () => {
    if (!text.trim()) return;
    call(out ? 'sheets_export' : 'sheets_import_path', text.trim()).then((r) => {
      if (r && (r.refused || r.error)) setProblem(r.refused || r.error);
      else onClose();
    });
  };
  return html`<${Modal} className="ro-path" title=${out ? 'Export to spreadsheet' : 'Import spreadsheet'} onClose=${onClose} buttons=${html`
      <${Button} kind="pick" disabled=${!text.trim()} onClick=${run}>${out ? 'Export' : 'Read it'}<//><${Button} onClick=${onClose}>Cancel<//>`}>
    <${Field} label=${out ? 'Full path of a folder' : 'Full path of the spreadsheet (.xlsx or .csv)'}>
      <input class="field ro-path-in" value=${text} autoFocus spellcheck="false" onInput=${(e) => setText(e.target.value)}
        onKeyDown=${(e) => { if (e.key === 'Enter') run(); }}/><//>
    ${problem && html`<div class="note bad" role="alert">${problem}</div>`}
  <//>`;
}

const many = (n, one, more) => `${n.toLocaleString('en-US')} ${n === 1 ? one : more}`;

export function SheetsWindow() {
  const v = useSlice('sheets');
  if (!v) return null;
  const close = () => call('sheets_close');
  return html`<${Modal} wide className="ro-sheets" title=${`Import ${v.name}`} onClose=${close} buttons=${html`
      <span class="ro-mnote">${v.changes_count ? 'One Undo takes the whole import back.' : ''}</span>
      <${Button} kind="pick" className="ro-sheet-apply" disabled=${v.busy || !v.changes_count} onClick=${() => call('sheets_apply')}
        >${v.changes_count ? `Change ${many(v.changes_count, 'player', 'players')}` : 'Nothing to change'}<//>
      <${Button} onClick=${close}>Cancel<//>`}>
    <p class="small-note">${many(v.rows, 'row', 'rows')} read. Nothing is changed yet.</p>
    ${v.notes.map((n) => html`<div class="note caution" key=${n}>${n}</div>`)}
    ${v.refused_count > 0 && html`<h4 class="ro-sheet-h">Left out (${v.refused_count})</h4>
      <div class="ro-sheet-scroll" data-pad-list="refused"><table class="ro-sheet-refused"><thead><tr><th>Where</th><th>Player</th><th>Why</th></tr></thead>
        <tbody>${v.refused.map((r, i) => html`<tr key=${i}><td>${r.where}</td><td>${r.who}</td><td>${r.text}</td></tr>`)}</tbody></table>
      ${v.refused_count > v.refused.length && html`<p class="small-note">and ${v.refused_count - v.refused.length} more</p>`}</div>`}
    <h4 class="ro-sheet-h">Will change (${v.changes_count})</h4>
    ${v.changes.length ? html`<ul class="ro-sheet-list ro-sheet-changes" data-pad-list="sheet-changes">${v.changes.map((x) => html`<li key=${x.id}><b>${x.who}</b>: ${x.text}</li>`)}
        ${v.changes_count > v.changes.length && html`<li>and ${v.changes_count - v.changes.length} more players</li>`}</ul>`
      : html`<p class="small-note">Every player in the file is already like this in the roster.</p>`}
  <//>`;
}

const FIRST = 40;

function Group({ g, onGo, onFix, busy }) {
  const [all, setAll] = useState(false);
  const rows = all ? g.rows : g.rows.slice(0, FIRST);
  return html`<div class="ro-ck-group"><h4 class="ro-sheet-h">${g.title}${g.rule !== 'franchise_overall' && ` (${g.rows.length})`}</h4><p class="small-note">${g.help}</p>
    ${g.rule === 'franchise_overall' && onFix && html`<${Button} kind="pick" className="ro-franchise-fix" disabled=${busy} onClick=${onFix}>${busy ? 'Working...' : 'Make Franchise-ready'}<//>`}
    <ul class="ro-sheet-list">${rows.map((r, i) => html`<li key=${i}>${r.text}${(r.team || r.player) && html` <${Button} kind="link" onClick=${() => onGo(r)}>Go there<//>`}</li>`)}</ul>
    ${!all && g.rows.length > FIRST && html`<${Button} kind="link" onClick=${() => setAll(true)}>Show the other ${g.rows.length - FIRST}<//>`}</div>`;
}

export function CheckWindow({ onClose }) {
  const [got, setGot] = useState(null);
  const load = () => call('roster_check').then((r) => setGot(r && r.blocking ? r : { blocking: [], warnings: [], failed: true }));
  useEffect(() => { load(); }, []);
  const [busy, setBusy] = useState(false);
  const fix = () => { setBusy(true); call('roster_franchise_fix').then(load).finally(() => setBusy(false)); };
  const go = (r) => { call('roster_show', r.team, r.player); onClose(); };
  const fine = got && !got.failed && !got.blocking.length;
  return html`<${Modal} wide className="ro-checks" title="Check roster" onClose=${onClose} buttons=${html`<${Button} kind="pick" onClick=${onClose}>Close<//>`}>
    ${!got && html`<p class="small-note">Looking through every team...</p>`}
    ${got && got.failed && html`<div class="note bad">The check did not work. The Logs say why.</div>`}
    ${fine && html`<div class=${cls('note', 'good')}>Nothing stops Save.</div>`}
    ${got && got.blocking.length > 0 && html`<div class="note bad">Save will not write the roster until these are fixed, because the game could not take it.</div>
      ${got.blocking.map((g) => html`<${Group} key=${g.title} g=${g} onGo=${go}/>`)}`}
    ${got && got.warnings.length > 0 && html`<p class="small-note">The rest does not stop Save. It was in the roster already, or the game accepts it.</p>
      ${got.warnings.map((g) => html`<${Group} key=${g.title} g=${g} onGo=${go} onFix=${fix} busy=${busy}/>`)}`}
  <//>`;
}
