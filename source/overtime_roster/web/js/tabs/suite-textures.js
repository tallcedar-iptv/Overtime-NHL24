// Suite - Textures page. Search and pictures on the left, the picked one large on the right with one main button: Replace,
// then Add to mod list (nothing is written to the game here; apply on Mods & restore). Export, Design it yourself and Clear
// are in Tools; layer, size, format and file in Details. Slice `suite_textures`; the list is browsed in suite-texbrowse.js.
import { html, cls, useState } from '../lib.js';
import { useSlice, useMeta } from '../store.js';
import { call } from '../bridge.js';
import { Button, Field, PathText, Why, Empty, ProgressBar, TextField, Select } from '../ui.js';
import TextureBrowser from './suite-texbrowse.js';
import { Details, PathAsk, PictureChange, SuiteBar, TerminalSlot } from './suite-picture.js';

function fmtBytes(n) {
  const v = Number(n) || 0;
  if (v >= 1024 * 1024) return `${(v / (1024 * 1024)).toFixed(1)} MB`;
  if (v >= 1024) return `${Math.round(v / 1024)} kB`;
  return `${v} B`;
}

export default function SuiteTextures({ go, active }) {
  const u = useSlice('suite_textures');
  const meta = useMeta();
  const previewBase = String((meta && meta.preview_base) || '/scorebug-preview/');
  const [ask, setAsk] = useState('');                   // 'export' | 'replace': no file window, the path is typed
  if (!u) return null;
  const scan = u.scan || { state: 'idle', skipped: {}, note: '' };
  const picked = u.picked;
  const replacement = u.replacement || {};
  const busy = !!u.busy;
  const doExportPick = () => call('suite_tex_export').then((r) => { if (r && r.type) setAsk('export'); });
  const pickReplace = () => call('suite_tex_replace_pick').then((r) => { if (r && r.type) setAsk('replace'); });
  const layerValue = picked && picked.layer != null ? String(picked.layer) : '';
  const layerOptions = [{ value: '', label: 'Whole texture (layer 0)' }].concat(
    Array.from({ length: picked ? Math.max(0, picked.slices || 0) : 0 }, (_, i) => ({ value: String(i), label: `Layer ${i}` })));
  const items = [
    { id: 'tx-export', label: 'Export PNG…', disabled: !u.can.export, run: doExportPick },
    { id: 'tx-design', label: 'Design it yourself', disabled: !u.can.export, run: () => call('suite_tex_design') },
    { id: 'tx-clear', label: 'Clear replacement', disabled: busy || !replacement.path, run: () => call('suite_tex_clear') },
    { id: 'tx-scan', label: 'Scan again', disabled: !u.can.scan, run: () => call('suite_tex_list') },
    { id: 'tx-settings', label: 'Suite settings', run: () => call('suite_page', 'settings') },
  ];
  const browsing = scan.state === 'ready' && (scan.total > 0 || !(scan.skipped && scan.skipped.oodle));
  const preview = picked && picked.preview && (picked.preview.src || picked.preview.url)
    ? html`<img class=${cls('cm-preview', picked.preview.hint && 'plain')} fetchpriority="high" alt="Texture preview" src=${picked.preview.src ? previewBase + picked.preview.src : picked.preview.url}/>` : null;
  const ready = !!replacement.path;
  return html`<div class="cm-view cm-tex" data-pad-group="textures-page" data-pad-list="textures-page">
    ${!browsing && html`<${SuiteBar} page=${{ items }}/>`}
    ${scan.skipped && scan.skipped.oodle > 0 && html`<div class="cm-problem" role="status">
      ${scan.note} <${Button} small onClick=${() => call('suite_page', 'settings')}>Open Suite settings<//>
    </div>`}
    ${scan.state === 'idle' && html`<div class="cm-texstart">
      <p>Read the pictures once. Then browse them by type and team.</p>
      <${Button} kind="primary" disabled=${!u.can.scan} onClick=${() => call('suite_tex_list')}>Scan the game's textures<//>
      <div class="cm-note">Nothing in the game is changed.</div>
      <${TerminalSlot}/>
    </div>`}
    ${scan.state === 'scanning' && html`<div class="cm-texstart" role="status">
      <p>Reading the game's textures…</p>
      <${ProgressBar} active=${true} indeterminate=${!scan.total} value=${scan.total ? scan.done / scan.total : 0} label="Scanning textures"/>
      <div class="cm-note">This can take a while the first time.</div>
      <${TerminalSlot}/>
    </div>`}
    ${scan.state === 'error' && html`<div class="cm-texstart">
      <div class="cm-problem" role="status">${scan.error || 'The texture scan failed.'}</div>
      <${Button} disabled=${!u.can.scan} onClick=${() => call('suite_tex_list')}>Try scanning again<//>
      <${TerminalSlot}/>
    </div>`}
    ${browsing && html`<div class="cm-texcols">
      <${TextureBrowser} u=${u} previewBase=${previewBase} items=${items}/>
      <div class="cm-texside" data-pad-group="textures-right" data-pad-list="textures-right">
        <div class="cm-stagebox">
          ${!picked ? html`<${Empty} small>Pick a picture on the left.<//>` : preview || html`<span class="cm-note">${picked.loading ? 'Making the preview…' : 'No preview.'}</span>`}
        </div>
        ${picked && picked.loading && html`<div class="cm-busy" role="status"><${ProgressBar} active=${true} indeterminate=${true} label="Making the texture preview"/> Making the preview…</div>`}
        ${picked && (ready
          ? html`<${Button} kind="primary" big className="cm-main" disabled=${!u.can.add || busy} onClick=${() => call('suite_tex_add_mod')}
              title=${busy ? 'Wait for the current step to finish.' : 'Adds this texture replacement to the Suite mod list (nothing is written to the game yet).'}>Add to mod list<//>`
          : html`<${Button} kind="primary" big className="cm-main" disabled=${busy} onClick=${pickReplace}>Replace…<//>`)}
        ${ready && html`<div class="cm-inline"><span class="field-label">Mod name</span>
          <${TextField} value=${u.mod_name} placeholder="Texture replacements"
            onChange=${(text) => call('suite_setting', 'tex_mod', text)} ariaLabel="Texture mod name (defaults to Texture replacements)"/></div>
          <div class="cm-row-buttons"><${Button} small disabled=${busy} onClick=${pickReplace}>Choose another…<//>
            <${Button} small disabled=${busy} onClick=${() => call('suite_tex_clear')}>Clear<//></div>`}
        <${TerminalSlot}/>
        ${ask === 'export' && html`<${PathAsk} label="Full path to an existing folder" use="Export to this folder"
          onUse=${(v) => call('suite_tex_export', v)} onClose=${() => setAsk('')}/>`}
        ${ask === 'replace' && html`<${PathAsk} label="Full path to a PNG, DDS, BMP or TGA picture" use="Use this picture"
          onUse=${(v) => call('suite_tex_replace_path', v)} onClose=${() => setAsk('')}/>`}
        ${picked && picked.preview && picked.preview.hint && html`<div class="cm-note">${picked.preview.hint}</div>`}
        ${picked && picked.problem && html`<${Why} text=${picked.problem}/>`}
        ${replacement.warning && html`<div class="cm-problem" role="status">${replacement.warning}</div>`}
        ${replacement.problem && html`<${Why} text=${replacement.problem}/>`}
        ${u.exported && html`<div class="cm-note" role="status">Saved ${u.exported}</div>`}
        ${picked && html`<${Details}>
          ${ready && html`<${PictureChange} before=${preview}
            after=${html`<span class="cm-note"><b>${replacement.name || replacement.path.split(/[\\/]/).pop()}</b>${replacement.w ? html`<br/>${replacement.w} × ${replacement.h}` : ''}</span>`}
            beforeLabel="Texture in the game" afterLabel="Your replacement"/>`}
          <${PathText} path=${picked.slot} unset="No texture slot."/>
          <div class="cm-note">${picked.w}×${picked.h} · ${picked.fmt} · ${picked.mips} mip(s) · ${picked.slices} slice(s) · ${fmtBytes(picked.bytes)}</div>
          ${picked.preview && picked.preview.note && html`<div class="cm-note">${picked.preview.note}</div>`}
          ${picked.slices > 1 && html`<${Field} label="Layer">
            <${Select} value=${layerValue} options=${layerOptions} onChange=${(v) => call('suite_tex_layer', v)}/>
          <//>`}
          ${ready && html`<${Field} label="Replacement picture"><${PathText} path=${replacement.path} unset="No replacement picked."/><//>`}
          <div class="cm-note">PNG, DDS, BMP and TGA pictures work. Nothing is written to the game. Apply the mod list on Mods & restore.</div>
        <//>`}
      </div>
    </div>`}
  </div>`;
}
