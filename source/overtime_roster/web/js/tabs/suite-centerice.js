// Suite - Center Ice page. The arena slot (0-33) on L2, the game's picture and the new one side by side, one main button
// (choose a picture, then apply it), a user-triggered Fetch from TheFaceoff.net (never on open/start), Export and Undo.
// Template check and Verify are in Tools; size, format, slot guide and credit in Details. Slice `suite_centerice`.
import { html, cls, useState } from '../lib.js';
import { useSlice, useMeta } from '../store.js';
import { call } from '../bridge.js';
import { Button, Dropdown, Why, ProgressBar, TextField } from '../ui.js';
import { Details, PathAsk, PictureChange, useSuiteBar } from './suite-picture.js';

export default function SuiteCenterIce({ go, active }) {
  const u = useSlice('suite_centerice');
  const meta = useMeta();
  const previewBase = String((meta && meta.preview_base) || '/scorebug-preview/');
  const [fileTyping, setFileTyping] = useState(false);
  const [linking, setLinking] = useState(false);
  const page = {};
  useSuiteBar(page);
  if (!u) return null;
  const busy = !!u.busy;
  const stock = u.stock || { loaded: false };
  const result = u.result || { ready: false };
  const verify = u.verify || { state: 'idle', message: '', lines: [] };
  const slots = u.slots || [];
  const tpl = result.template || {};
  const pickFile = () => call('suite_centerice_pick').then((r) => { if (r && r.type) setFileTyping(true); });
  const readStock = () => call('suite_centerice_slot', u.slot);
  page.main = html`<${Dropdown} which="main" glyph="L2" label="Team" value=${u.slot} disabled=${busy}
    options=${slots.map((s) => ({ value: s.slot, label: s.label }))} onChange=${(v) => call('suite_centerice_slot', v)}/>`;
  page.items = [
    { id: 'ci-read', label: 'Read stock slot', disabled: busy || !u.can.pick, run: readStock },
    { id: 'ci-build', label: 'Rebuild result', disabled: busy || !u.can.build, run: () => call('suite_centerice_build') },
    { id: 'ci-verify', label: 'Verify all vs template', disabled: !u.can.verify || busy, run: () => call('suite_centerice_verify') },
  ];
  const shot = (part, alt) => html`<img class="cm-preview" alt=${alt} src=${part.preview.src ? previewBase + part.preview.src : part.preview.url}/>`;
  return html`<div class="cm-view cm-ice-page" data-pad-group="centerice">
    <div class="cm-center" data-pad-list="centerice">
      <${PictureChange} before=${stock.loaded ? shot(stock, 'Stock center ice preview') : null}
        after=${result.ready ? shot(result, 'Center ice result preview') : null}
        beforeLabel="In the game now" afterLabel="New logo" busy=${busy}/>
      ${result.ready
        ? html`<${Button} kind="primary" big className="cm-main" disabled=${!u.can.apply || busy} onClick=${() => call('suite_centerice_apply')}
            title=${u.write_problem || 'Writes the result into the game after a backup and reads it back. The game must be closed.'}>Apply to this game<//>`
        : html`<${Button} kind="primary" big className="cm-main" disabled=${!u.can.pick || busy} onClick=${pickFile}>Choose a picture…<//>`}
      <div class="cm-row-buttons">
        ${result.ready && html`<${Button} small disabled=${!u.can.pick || busy} onClick=${pickFile}>Choose another…<//>`}
        <${Button} small disabled=${busy} onClick=${() => setLinking(!linking)}>From TheFaceoff.net<//>
        <${Button} small disabled=${!u.can.export || busy} onClick=${() => call('suite_centerice_export')}>Export<//>
        <${Button} small disabled=${!u.can.undo || busy} onClick=${() => call('suite_centerice_undo')}
          title="Puts the game files back from Overtime's backup">Undo last change<//>
        ${!stock.loaded && html`<${Button} small disabled=${busy || !u.can.pick} onClick=${readStock}>Read stock slot<//>`}
      </div>
      ${linking && html`<div class="cm-typed">
        <${TextField} value=${u.link} placeholder=${u.link_placeholder || "Paste the arena's TheFaceoff.net link"}
          onChange=${(text) => call('suite_centerice_link', text)} ariaLabel="TheFaceoff.net link"/>
        <${Button} small kind="primary" disabled=${!u.can.fetch || busy || !(u.link || '').trim()} onClick=${() => call('suite_centerice_fetch', u.link)}
          title=${busy ? 'Wait for the current step to finish.' : 'Fetches one picture from TheFaceoff.net into the local cache (personal use only).'}>Fetch from TheFaceoff.net<//>
        <${Button} small onClick=${() => setLinking(false)}>Close<//>
      </div>`}
      ${fileTyping && html`<${PathAsk} label="Full path to a PNG, JPG, JPEG, DDS, TGA or BMP picture" use="Use this picture"
        onUse=${(v) => call('suite_centerice_path', v)} onClose=${() => setFileTyping(false)}/>`}
      ${u.status && html`<div class="cm-status" role="status">${u.status}</div>`}
      ${u.problem && html`<${Why} text=${u.problem}/>`}
      ${busy && html`<div class="cm-busy" role="status"><${ProgressBar} active=${true} indeterminate=${true} label="Working on the center ice slot"/> Working…</div>`}
      ${tpl.issues && tpl.issues.length > 0 && html`<${Why} text=${tpl.issues.join(' ')}/>`}
      ${u.exported && html`<div class="cm-note" role="status">Saved ${u.exported}</div>`}
      ${verify.state !== 'idle' && html`<div class="cm-detail">
        <div class="cm-note" role="status">${verify.message || ''}</div>
        ${(verify.lines || []).length > 0 && html`<div class="cm-log">${(verify.lines || []).map((line, i) => html`<div key=${i}>${line}</div>`)}</div>`}
      </div>`}
      <${Details}>
        <div class="cm-note">${u.slot_label || ''}</div>
        <div class="cm-note">${stock.loaded ? `In the game: ${stock.w}×${stock.h} · ${stock.mips} mip(s) · BC7 · ${stock.size_text}` : 'Read the slot to see it.'}</div>
        <div class="cm-note">${result.ready ? `New: ${result.w}×${result.h} · BC7 ${result.kind ? `· ${result.kind}` : ''} ${tpl.summary || ''} ${result.mode_text || ''}` : 'No result yet. Fetch from TheFaceoff.net or choose a file.'}</div>
        <div class="cm-note">${u.slot_note || ''}</div>
        <div class="cm-note">From file accepts PNG, JPG, JPEG, BMP, TGA and DDS. A transparent picture is used as a decal; a full rink picture is keyed and laid out into the slot. Network is used only when you press Fetch, one request at a time.</div>
        <div class="cm-note" role="status">${u.credit || 'Center ice art from TheFaceoff.net (thefaceoff.net), personal use only.'}</div>
        <div class="cm-note">Overtime keeps its own backups in the Suite backups folder.</div>
      <//>
    </div>
  </div>`;
}
