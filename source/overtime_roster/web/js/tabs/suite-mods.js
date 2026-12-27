// Suite - Mods & restore page. Every change the player made with Overtime, each with its own Restore, undo last, restore
// stock and the backup folder; and the Suite mod list (authored on Textures). Reads only the `suite_mods` slice.
import { html, cls } from '../lib.js';
import { useSlice, useMeta } from '../store.js';
import { call } from '../bridge.js';
import { Card, Button, Why, Empty, Tag, ProgressBar } from '../ui.js';

const STATE_TEXT = {
  stock: 'No changes from Overtime yet.',
  changed: 'Overtime has changes for this game folder.',
  interrupted: "A previous change did not finish. Undo will put the files back from Overtime's backup.",
  blocked: 'This game folder cannot be changed right now.',
  unknown: 'The change history for this game folder could not be read.',
};

function whenText(when) {
  if (typeof when === 'number' && when > 0) {
    try { return new Date(when * 1000).toLocaleString(); } catch (e) { return String(when); }
  }
  return when ? String(when) : '';
}

const NAMES = { textures: 'Pictures', centerice: 'Center ice', scorebug: 'Scorebug', db: 'Database', 'utah-colours': 'Colours', tuner: 'Tuner' };

function Change({ r, base, busy }) {
  return html`<div class="cm-change">
    <span class="cm-picbox">${r.pic ? html`<img loading="lazy" decoding="async" alt="" src=${base + r.pic}/>`
      : html`<span class="cm-noimg">${NAMES[r.kind] || 'Other'}</span>`}</span>
    <div class="cm-changemain">
      <b>${r.label}</b>
      <span class="cm-note">${whenText(r.when)}</span>
      ${r.about.length > 0 && html`<div class="cm-note">${r.about.join('; ')}</div>`}
      ${r.note && html`<div class="cm-note">${r.note}</div>`}
      ${r.why && html`<div class="cm-note cm-why">${r.why}</div>`}
      ${r.problem && r.problem !== r.why && html`<div class="cm-note cm-bad" role="status">${r.problem}</div>`}
    </div>
    <${Button} small disabled=${busy || !r.can} onClick=${() => call('suite_change_restore', r.id)}
      title=${r.can ? 'Takes out only this change' : r.why}>${r.checking ? 'Checking…' : 'Restore'}<//>
  </div>`;
}

export default function SuiteMods({ go, active }) {
  const u = useSlice('suite_mods');
  const meta = useMeta();
  if (!u) return null;
  const busy = !!u.busy;
  const mods = u.mods || [];
  const undo = u.undo || [];
  const changes = u.changes || [];
  const base = String((meta && meta.preview_base) || '/scorebug-preview/');
  const state = u.state || 'unknown';
  const status = state === 'blocked' ? (u.problem || STATE_TEXT.blocked)
    : state === 'unknown' ? (u.problem || STATE_TEXT.unknown)
    : (u.problem || STATE_TEXT[state] || STATE_TEXT.unknown);
  return html`<div class="columns cm">
    <div class="col">
      <${Card} n="1" title="Your changes">
        <div class="card-body cm-body">
          <div class="cm-status" role="status">${status}</div>
          <div class="cm-changes">
            ${changes.length === 0 && undo.length === 0 && html`<${Empty} small>You have not changed this game with Overtime yet.<//>`}
            ${undo.filter((e) => e.orphan).map((e) => html`<div key=${e.dir} class="cm-undo">
              <b>${e.note || 'Change'}</b><${Tag} tone="caution">unfinished<//><span class="cm-note">${whenText(e.when)}</span></div>`)}
            ${changes.map((r) => html`<${Change} key=${r.id} r=${r} base=${base} busy=${busy}/>`)}
          </div>
          ${changes.length > 0 && html`<div class="cm-note"><b>Restore</b> takes out one change and leaves the others. It puts back what was there before that change, also when a mod package is installed.</div>`}
          <div class="cm-buttons">
            <${Button} kind="ghost" disabled=${!u.can.undo || busy} onClick=${() => call('suite_mods_undo')}
              title=${undo.length ? `Undoes: ${undo[0].note || 'the last change'}` : "Puts the game files back from Overtime's backup"}>Undo last change<//>
            <${Button} kind="danger" disabled=${!u.can.restore || busy} onClick=${() => call('suite_mods_restore_stock')}
              title="Puts the game's TOC files and CAS lengths back to before Overtime changed them. The backups are kept.">Restore stock game…<//>
            <${Button} small disabled=${busy} onClick=${() => call('suite_mods_open_backup')}>Open backup folder<//>
          </div>
          <div class="cm-note">Backups live in Overtime's own backups folder.</div>
          ${u.mods_tab && html`<div class="cm-note">Installing a .cimspkg package is on the Mods tab; the Suite mod list here is only for texture replacements added on Textures.</div>`}
          ${u.problem && state !== 'blocked' && html`<${Why} text=${u.problem}/>`}
          ${busy && html`<${ProgressBar} active=${true} indeterminate=${true}/>`}
        </div>
      <//>
    </div>
    <div class="col">
      <${Card} n="2" title="Mod list">
        <div class="card-body cm-body">
          ${u.mods_installed && html`<div class="cm-note" role="status">${u.mods_note || 'A Mods package is installed by the Mods tab. Suite changes are layered on top of it.'}</div>
            <div class="cm-note">That package is applied by the Mods tab and is already in the game files. This list is the separate Suite mod list for texture replacements you add on Textures.</div>`}
          ${!u.mods_installed && html`<div class="cm-note">Mod packages (.cimspkg) install on the Mods tab. The Suite tab is a toolkit (textures, scorebug styles, database editor, package builder), not a catalogue of mods; this list holds only texture replacements you add on Textures.</div>`}
          ${mods.length === 0 && html`<${Empty} small>No Suite texture replacements yet. Add one on Textures.<//>`}
          ${mods.map((m) => html`<div key=${m.name} class="cm-modrow">
            <div class="cm-modmain">
              <b>${m.name}</b>
              ${m.kind && html`<${Tag}>${m.kind}<//>`}
              <span class="cm-note">${m.replacements} replacement(s)${m.saved ? ` · ${m.saved}` : ''}</span>
              ${(m.missing || []).length > 0 && html`<div class="cm-note cm-bad">Missing source(s): ${m.missing.join(', ')}</div>`}
            </div>
            <${Button} small kind="danger-quiet" disabled=${!u.can.delete || busy}
              onClick=${() => call('suite_mods_delete', m.name)}>Delete<//>
          </div>`)}
        </div>
        <div class="card-foot cm-buttons">
          <${Button} kind="primary" disabled=${!u.can.apply || busy} onClick=${() => call('suite_mods_apply')}
            title="Backs up the TOC files first, applies the replacements and reads the result back. The game must be closed.">Apply mod list to game<//>
          ${busy && html`<${Button} onClick=${() => call('suite_cancel')}>Cancel<//>`}
        </div>
      <//>
    </div>
  </div>`;
}
