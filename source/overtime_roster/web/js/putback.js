// The notice after an install or a Revert on the Mods tab that took Overtime's own edits off (app/putback_ctl.py): a card
// on the Mods tab, and one line on the other tabs until it is answered. Slice: `putback`.
import { html, useState } from './lib.js';
import { useSlice } from './store.js';
import { call } from './bridge.js';
import { Card, Button, Checkbox } from './ui.js';

export function PutBack() {
  const u = useSlice('putback');
  const [off, setOff] = useState({});          // what the player unticked; everything starts ticked
  if (!u || !u.items.length) return null;
  const able = u.items.filter((i) => !i.cannot);
  const ticked = able.filter((i) => !off[i.id]).map((i) => i.id);
  return html`<${Card} title="Your edits came off" className="pb-card">
    <div class="card-body pb-body">
      <div class="pb-lead" role="status">Overtime took these edits of yours out of the game files so that the originals fit.${able.length
        ? ' Put them back on top of the files that are there now?' : ''}</div>
      <div class="pb-list">${u.items.map((i) => html`<div key=${i.id} class="pb-item">
        ${i.cannot ? html`<b>${i.label}</b><div class="pb-note">${i.cannot}</div>`
          : html`<${Checkbox} on=${!off[i.id]} disabled=${u.busy} onChange=${(on) => setOff((o) => ({ ...o, [i.id]: !on }))}>${i.label}<//>
            ${i.problem && html`<div class="pb-problem" role="alert">Not put back: ${i.problem}</div>`}`}
      </div>`)}</div>
      ${able.length > 0 && html`<div class="pb-note">${u.package ? 'If the installed package changed the same thing, yours replaces the package\'s. ' : ''}What you leave unticked stays off.</div>`}
    </div>
    <div class="card-foot pb-buttons">
      ${able.length > 0 && html`<${Button} kind="primary" disabled=${u.busy || !ticked.length} onClick=${() => call('putback_apply', ticked)}
        title="Makes each ticked edit again, with a backup. The game must be closed. Undo is on Suite, Mods & restore.">Put back<//>`}
      ${u.running
        ? html`<${Button} onClick=${() => call('putback_cancel')}>Cancel<//>`
        : html`<${Button} disabled=${u.busy} onClick=${() => call('putback_drop')}
          title="Closes this note. Overtime will not ask again.">${able.length ? 'Leave them off' : 'OK'}<//>`}
    </div>
  <//>`;
}

export function PutBackBar({ go }) {
  const u = useSlice('putback');
  if (!u || !u.items.length) return null;
  const names = u.items.map((i) => i.label).join(', ');
  return html`<div class="pb-bar" role="status">
    <span class="pb-names" title=${names}><b>Your edits came off the game files:</b> ${names}</span>
    <${Button} small kind="primary" onClick=${() => go('mods')}>${u.items.some((i) => !i.cannot) ? 'Put back…' : 'Show'}<//>
  </div>`;
}
