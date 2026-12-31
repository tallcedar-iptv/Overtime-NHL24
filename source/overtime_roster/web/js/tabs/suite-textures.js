// Suite - Textures page. Lists the game's texture slots, previews/export them as PNG and adds replacement pictures to
// the Suite mod list (nothing is written to the game here; apply on Mods & restore). Slice `suite_textures`; the
// list itself is browsed in suite-texbrowse.js.
import { html, cls, useState, useRef } from '../lib.js';
import { useSlice, useMeta } from '../store.js';
import { call } from '../bridge.js';
import { Card, Button, Field, PathText, Why, Empty, Tag, ProgressBar, TextField, Select } from '../ui.js';
import TextureBrowser from './suite-texbrowse.js';
import { PictureChange } from './suite-picture.js';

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
  const [exportTyping, setExportTyping] = useState(false);
  const [exportPath, setExportPath] = useState('');
  const exportRef = useRef('');
  const [replTyping, setReplTyping] = useState(false);
  const [replPath, setReplPath] = useState('');
  const replRef = useRef('');
  if (!u) return null;
  const scan = u.scan || { state: 'idle', skipped: {}, note: '' };
  const picked = u.picked;
  const replacement = u.replacement || {};
  const busy = !!u.busy;
  const changeExportPath = (t) => { exportRef.current = t; setExportPath(t); };
  const changeReplPath = (t) => { replRef.current = t; setReplPath(t); };
  const doExportPick = () => call('suite_tex_export').then((r) => { if (r && r.type) { exportRef.current = ''; setExportTyping(true); setExportPath(''); } });
  const doExportPath = () => { const v = exportRef.current.trim(); if (v) call('suite_tex_export', v); };
  const closeExport = () => { exportRef.current = ''; setExportPath(''); setExportTyping(false); };
  const pickReplace = () => call('suite_tex_replace_pick').then((r) => { if (r && r.type) { replRef.current = ''; setReplTyping(true); setReplPath(''); } });
  const useReplacePath = () => { const v = replRef.current.trim(); if (v) call('suite_tex_replace_path', v); };
  const closeRepl = () => { replRef.current = ''; setReplPath(''); setReplTyping(false); };
  const layerValue = picked && picked.layer != null ? String(picked.layer) : '';
  const layerOptions = [{ value: '', label: 'Whole texture (layer 0)' }].concat(
    Array.from({ length: picked ? Math.max(0, picked.slices || 0) : 0 }, (_, i) => ({ value: String(i), label: `Layer ${i}` })));
  return html`<div class="columns cm cm-tex" data-pad-group="textures-page" data-pad-list="textures-page">
    <div class="col" data-pad-group="textures-left">
      <${Card} n="1" title="Textures" grow=${true} aside=${scan.state === 'ready' && html`<${Button} small disabled=${!u.can.scan}
          title="Reads the list of textures from the game again." onClick=${() => call('suite_tex_list')}>Scan again<//>`}>
        <div class="card-body cm-body cm-texbody">
          ${scan.skipped && scan.skipped.oodle > 0 && html`<div class="cm-problem" role="status">
            ${scan.note} <${Button} small onClick=${() => call('suite_page', 'settings')}>Open Suite settings<//>
          </div>`}
          ${scan.state === 'idle' && html`<div class="cm-texstart">
            <p>Read the pictures once. Then browse them by type and team.</p>
            <${Button} kind="primary" disabled=${!u.can.scan} onClick=${() => call('suite_tex_list')}>Scan the game's textures<//>
            <div class="cm-note">Nothing in the game is changed.</div>
          </div>`}
          ${scan.state === 'scanning' && html`<div class="cm-texstart" role="status">
            <p>Reading the game's textures…</p>
            <${ProgressBar} active=${true} indeterminate=${!scan.total} value=${scan.total ? scan.done / scan.total : 0} label="Scanning textures"/>
            <div class="cm-note">This can take a while the first time.</div>
          </div>`}
          ${scan.state === 'error' && html`<div class="cm-texstart">
            <div class="cm-problem" role="status">${scan.error || 'The texture scan failed.'}</div>
            <${Button} disabled=${!u.can.scan} onClick=${() => call('suite_tex_list')}>Try scanning again<//>
          </div>`}
          ${scan.state === 'ready' && (scan.total > 0 || !(scan.skipped && scan.skipped.oodle)) && html`<${TextureBrowser} u=${u} previewBase=${previewBase}/>`}
        </div>
      <//>
    </div>
    <div class="col" data-pad-group="textures-right">
      <${Card} n="2" title="Selected texture">
        <div class="card-body cm-body">
          ${!picked && html`<${Empty} small>Pick a picture on the left.<//>`}
          ${picked && html`<div class="cm-detail">
            <${PathText} path=${picked.slot} unset="No texture slot."/>
            <div class="cm-chips">
              <${Tag}>${picked.w}×${picked.h}<//>
              <${Tag}>${picked.fmt}<//>
              <${Tag}>${picked.mips} mip(s)<//>
              <${Tag}>${picked.slices} slice(s)<//>
              <${Tag}>${fmtBytes(picked.bytes)}<//>
            </div>
            ${picked.loading && html`<div class="cm-busy" role="status">
              <${ProgressBar} active=${true} indeterminate=${true} label="Making the texture preview"/> Making the preview…
            </div>`}
            ${picked.preview && picked.preview.hint && html`<div class="cm-note">${picked.preview.hint}</div>`}
            ${picked.preview && (picked.preview.src || picked.preview.url) && html`<img class=${cls('cm-preview', picked.preview.hint && 'plain')} fetchpriority="high" alt="Texture preview" src=${picked.preview.src ? previewBase + picked.preview.src : picked.preview.url}/>`}
            ${picked.preview && picked.preview.note && html`<div class="cm-note">${picked.preview.note}</div>`}
            ${picked.problem && html`<${Why} text=${picked.problem}/>`}
            ${picked.slices > 1 && html`<${Field} label="Layer">
              <${Select} value=${layerValue} options=${layerOptions} onChange=${(v) => call('suite_tex_layer', v)}/>
            <//>`}
            <div class="cm-buttons">
              <${Button} disabled=${!u.can.export} onClick=${doExportPick}>Export PNG…<//>
              <${Button} disabled=${!u.can.export} onClick=${() => call('suite_tex_design')}
                title="Opens a folder with this picture at the right size. Paint on it, then look at it under Tools, Drafts">Design it yourself<//>
            </div>
            ${exportTyping && html`<div class="cm-typed">
              <${TextField} value=${exportPath} placeholder="Full path to an existing folder"
                onChange=${changeExportPath} onEnter=${doExportPath} ariaLabel="Full path to an existing folder"/>
              <${Button} small disabled=${!exportPath.trim()} onClick=${doExportPath}>Export to this folder<//>
              <${Button} small onClick=${closeExport}>Close<//>
            </div>`}
            ${u.exported && html`<div class="cm-note" role="status">Saved ${u.exported}</div>`}
          </div>`}
        </div>
      <//>

      <${Card} n="3" title="Replacement">
        <div class="card-body cm-body">
          <${PictureChange} title="One picture change"
            before=${picked && picked.preview && (picked.preview.src || picked.preview.url) ? html`<img class=${cls('cm-preview', picked.preview.hint && 'plain')} fetchpriority="high" alt="Texture preview" src=${picked.preview.src ? previewBase + picked.preview.src : picked.preview.url}/>` : null}
            after=${replacement.path ? html`<span class="cm-note"><b>${replacement.name || replacement.path.split(/[\\/]/).pop()}</b>${replacement.w ? html`<br/>${replacement.w} × ${replacement.h}` : ''}</span>` : null}
            beforeLabel="Texture in the game" afterLabel="Your replacement"
            note=${replacement.warning || (replacement.problem ? replacement.problem : '') || 'PNG, DDS, BMP and TGA pictures work.'}
            replace=${html`<${Button} disabled=${busy} onClick=${pickReplace}>Choose replacement…<//>
              <${Button} disabled=${busy || !replacement.path} onClick=${() => call('suite_tex_clear')}>Clear<//>`}
            extra=${html`<${Field} label="Mod name">
              <${TextField} value=${u.mod_name} placeholder="Texture replacements"
                onChange=${(text) => call('suite_setting', 'tex_mod', text)} ariaLabel="Texture mod name (defaults to Texture replacements)"/>
            <//>`}
            apply=${html`<${Button} kind="primary" disabled=${!u.can.add || busy} onClick=${() => call('suite_tex_add_mod')}
              title=${!replacement.path ? 'Pick a replacement picture first.' : (busy ? 'Wait for the current step to finish.' : 'Adds this texture replacement to the Suite mod list (nothing is written to the game yet).')}>Add to mod list<//>`}
            busy=${busy}/>
          <${Field} label="Replacement picture">
            <${PathText} path=${replacement.path} unset="No replacement picked."/>
          <//>
          ${replTyping && html`<div class="cm-typed">
            <${TextField} value=${replPath} placeholder="Full path to a PNG, DDS, BMP or TGA picture"
              onChange=${changeReplPath} onEnter=${useReplacePath} ariaLabel="Full path to a replacement picture"/>
            <${Button} small disabled=${!replPath.trim()} onClick=${useReplacePath}>Use this picture<//>
            <${Button} small onClick=${closeRepl}>Close<//>
          </div>`}
          ${replacement.problem && html`<${Why} text=${replacement.problem}/>`}
          <div class="cm-note">Nothing is written to the game. Apply the mod list on Mods & restore.</div>
        </div>
      <//>
    </div>
  </div>`;
}
