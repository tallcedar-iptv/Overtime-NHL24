// Suite - Center Ice page. Stock/result previews for one arena slot (0-33), From file (PNG/JPG/JPEG/DDS/TGA/BMP),
// user-triggered Fetch from TheFaceoff.net (never on open/start), template check, Apply to game, Verify and Undo.
// Slice `suite_centerice`.
import { html, cls, useState, useRef } from '../lib.js';
import { useSlice, useMeta } from '../store.js';
import { call } from '../bridge.js';
import { Card, Button, Field, PathText, Why, Empty, Tag, ProgressBar, TextField, Select } from '../ui.js';

export default function SuiteCenterIce({ go, active }) {
  const u = useSlice('suite_centerice');
  const meta = useMeta();
  const previewBase = String((meta && meta.preview_base) || '/scorebug-preview/');
  const [fileTyping, setFileTyping] = useState(false);
  const [filePath, setFilePath] = useState('');
  const fileRef = useRef('');
  if (!u) return null;
  const busy = !!u.busy;
  const stock = u.stock || { loaded: false };
  const result = u.result || { ready: false };
  const verify = u.verify || { state: 'idle', message: '', lines: [] };
  const slotOptions = (u.slots || []).map((s) => ({ value: s.slot, label: s.label }));
  const changeFile = (t) => { fileRef.current = t; setFilePath(t); };
  const pickFile = () => call('suite_centerice_pick').then((r) => {
    if (r && r.type) { fileRef.current = ''; setFileTyping(true); setFilePath(''); }
  });
  const useFilePath = () => { const v = fileRef.current.trim(); if (v) call('suite_centerice_path', v); };
  const closeFile = () => { fileRef.current = ''; setFilePath(''); setFileTyping(false); };
  const doFetch = () => call('suite_centerice_fetch', u.link);
  const tpl = result.template || {};
  return html`<div class="columns cm cm-ice">
    <div class="col">
      <${Card} n="1" title="Center ice">
        <div class="card-body cm-body">
          <div class="cm-inline">
            <span class="field-label">Slot</span>
            <${Select} value=${u.slot} options=${slotOptions} disabled=${busy}
              onChange=${(v) => call('suite_centerice_slot', v)}/>
          </div>
          <div class="cm-note" role="status">${u.slot_label || ''}</div>

          <${Field} label="Link">
            <${TextField} value=${u.link} placeholder=${u.link_placeholder || "Paste the arena's TheFaceoff.net link"}
              onChange=${(text) => call('suite_centerice_link', text)}
              ariaLabel="TheFaceoff.net link"/>
          <//>
          <div class="cm-buttons">
            <${Button} kind="primary" disabled=${!u.can.fetch || busy || !(u.link || '').trim()}
              onClick=${doFetch} title=${busy ? 'Wait for the current step to finish.' : 'Fetches one picture from TheFaceoff.net into the local cache (personal use only).'}>Fetch from TheFaceoff.net<//>
            <${Button} disabled=${!u.can.pick || busy} onClick=${pickFile}>From file…<//>
            ${u.can.build && html`<${Button} disabled=${busy} onClick=${() => call('suite_centerice_build')}>Rebuild result<//>`}
          </div>
          ${fileTyping && html`<div class="cm-typed">
            <${TextField} value=${filePath} placeholder="Full path to a PNG, JPG, JPEG, DDS, TGA or BMP picture"
              onChange=${changeFile} onEnter=${useFilePath} ariaLabel="Full path to a center ice picture"/>
            <${Button} small disabled=${!filePath.trim()} onClick=${useFilePath}>Use this picture<//>
            <${Button} small onClick=${closeFile}>Close<//>
          </div>`}
          <div class="cm-note">From file accepts PNG, JPG, JPEG, BMP, TGA and DDS. A transparent picture is used as a decal; a full rink picture is keyed and laid out into the slot. Network is used only when you press Fetch, one request at a time.</div>
          ${u.status && html`<div class="cm-status" role="status">${u.status}</div>`}
          ${u.problem && html`<${Why} text=${u.problem}/>`}
          ${busy && html`<div class="cm-busy" role="status">
            <${ProgressBar} active=${true} indeterminate=${true} label="Working on the center ice slot"/> Working…
          </div>`}
        </div>
      <//>

      <${Card} n="4" title="Slot guide & credit">
        <div class="card-body cm-body">
          <div class="cm-note">${u.slot_note || ''}</div>
          <div class="cm-note" role="status">${u.credit || 'Center ice art from TheFaceoff.net (thefaceoff.net), personal use only.'}</div>
          <div class="cm-note">Overtime keeps its own backups in the Suite backups folder and never touches Centre Ice's backups.</div>
        </div>
      <//>
    </div>
    <div class="col">
      <div class="cm-pair">
      <${Card} n="2" title="In the game now">
        <div class="card-body cm-body">
          ${stock.loaded
            ? html`<img class="cm-preview" alt="Stock center ice preview" src=${stock.preview.src ? previewBase + stock.preview.src : stock.preview.url}/>
              <div class="cm-chips">
                <${Tag}>${stock.w}×${stock.h}<//>
                <${Tag}>${stock.mips} mip(s)<//>
                <${Tag}>BC7<//>
              </div>
              <div class="cm-note" role="status">${stock.size_text}</div>`
            : html`<${Empty} small>Read the slot to see what is in the game now.<//>
              <div class="cm-buttons">
                <${Button} disabled=${busy || !u.can.pick} onClick=${() => call('suite_centerice_slot', u.slot)}>Read stock slot<//>
              </div>`}
        </div>
      <//>

      <${Card} n="3" title="New logo">
        <div class="card-body cm-body">
          ${result.ready
            ? html`<img class="cm-preview" alt="Center ice result preview" src=${result.preview.src ? previewBase + result.preview.src : result.preview.url}/>
              <div class="cm-chips">
                <${Tag}>${result.w}×${result.h}<//>
                <${Tag}>BC7<//>
                ${result.kind && html`<${Tag} tone="info">${result.kind}<//>`}
              </div>
              <div class="cm-note" role="status">${tpl.summary || ''}</div>
              ${tpl.issues && tpl.issues.length > 0 && html`<${Why} text=${tpl.issues.join(' ')}/>`}
              ${result.mode_text && html`<div class="cm-note">${result.mode_text}</div>`}`
            : html`<${Empty} small>No result yet. Fetch from TheFaceoff.net or choose a file.<//>`}
          <div class="cm-buttons">
            <${Button} kind="primary" disabled=${!u.can.apply || busy} onClick=${() => call('suite_centerice_apply')}
              title=${u.write_problem || 'Writes the result into the game after a backup and reads it back. The game must be closed.'}>Apply to this game<//>
            <${Button} disabled=${!u.can.verify || busy} onClick=${() => call('suite_centerice_verify')}
              title="Reads every center ice slot in the game and checks it against the template guides. Nothing is written.">Verify all vs template<//>
            <${Button} disabled=${!u.can.export || busy} onClick=${() => call('suite_centerice_export')}>Export PNG…<//>
            <${Button} disabled=${!u.can.undo || busy} onClick=${() => call('suite_centerice_undo')}
              title="Puts the game files back from Overtime's backup">Undo last apply<//>
          </div>
          ${u.exported && html`<div class="cm-note" role="status">Saved ${u.exported}</div>`}
          ${verify.state !== 'idle' && html`<div class="cm-detail">
            <div class="cm-note" role="status">${verify.message || ''}</div>
            ${(verify.lines || []).length > 0 && html`<div class="cm-log">
              ${(verify.lines || []).map((line, i) => html`<div key=${i}>${line}</div>`)}
            </div>`}
          </div>`}
        </div>
      <//>
      </div>
    </div>
  </div>`;
}
