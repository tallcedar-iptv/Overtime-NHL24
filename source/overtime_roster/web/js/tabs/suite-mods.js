// Suite - Mods & restore page. The Suite mod list (authored on Textures), apply with snapshot/readback, undo last,
// restore stock and the Overtime backup folder. Reads only the `suite_mods` slice.
import { html, cls, useState } from '../lib.js';
import { useSlice } from '../store.js';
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

export default function SuiteMods({ go, active }) {
  const u = useSlice('suite_mods');
  if (!u) return null;
  const busy = !!u.busy;
  const mods = u.mods || [];
  const undo = u.undo || [];
  const state = u.state || 'unknown';
  const status = state === 'blocked' ? (u.problem || STATE_TEXT.blocked)
    : state === 'unknown' ? (u.problem || STATE_TEXT.unknown)
    : (u.problem || STATE_TEXT[state] || STATE_TEXT.unknown);
  return html`<div class="columns cm">
    <div class="col">
      <${Card} n="1" title="Mod list">
        <div class="card-body cm-body">
          ${u.mods_installed && html`<div class="cm-note" role="status">${u.mods_note || 'A Mods package is installed by the Mods tab. Suite changes are layered on top of it.'}</div>
            <div class="cm-note">That package is applied by the Mods tab and is already in the game files. This list is the separate Suite mod list for texture replacements you add on Textures.</div>`}
          ${!u.mods_installed && html`<div class="cm-note">Centre Ice packages (for example Center Ice mod 2026.12.15.cimspkg) install on the Mods tab. The Suite tab is a toolkit (textures, scorebug styles, database editor, package builder), not a catalogue of mods; this list holds only texture replacements you add on Textures.</div>`}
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
    <div class="col">
      <${Card} n="2" title="Undo & backups">
        <div class="card-body cm-body">
          <div class="cm-status" role="status">${status}</div>
          <div class="cm-undo-list">
            ${undo.length === 0 && html`<${Empty} small>No Overtime backups for this game folder yet.<//>`}
            ${undo.map((e, i) => html`<div key=${`${e.dir}-${i}`} class="cm-undo">
              <b>${e.note || 'Change'}</b>
              ${e.kind && html`<${Tag}>${e.kind}<//>`}
              ${e.orphan && html`<${Tag} tone="caution">unfinished<//>`}
              <span class="cm-note">${whenText(e.when)}</span>
            </div>`)}
          </div>
          <div class="cm-buttons">
            <${Button} kind="ghost" disabled=${!u.can.undo || busy} onClick=${() => call('suite_mods_undo')}
              title="Puts the game files back from Overtime's backup">Undo last apply<//>
            <${Button} kind="danger" disabled=${!u.can.restore || busy} onClick=${() => call('suite_mods_restore_stock')}
              title="Puts the game's TOC files and CAS lengths back to before Overtime changed them. The backups are kept.">Restore stock game…<//>
            <${Button} small disabled=${busy} onClick=${() => call('suite_mods_open_backup')}>Open backup folder<//>
          </div>
          <div class="cm-note">Backups live in Overtime's own backups folder. Centre Ice's own backups are never touched.</div>
          ${u.mods_tab && html`<div class="cm-note">Installing a .cimspkg package is on the Mods tab; the Suite mod list here is only for texture replacements added on Textures.</div>`}
          ${u.problem && state !== 'blocked' && html`<${Why} text=${u.problem}/>`}
          ${busy && html`<${ProgressBar} active=${true} indeterminate=${true}/>`}
        </div>
      <//>
    </div>
  </div>`;
}
