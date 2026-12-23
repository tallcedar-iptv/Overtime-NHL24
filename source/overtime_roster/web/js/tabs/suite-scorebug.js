// Suite - Scorebug page. ESPN+ / NHL on Prime Video settings, .nhl24bug packs, team colours from the open roster,
// in-game readout, schematic preview and the gated write through both scoreclock legacy movies (needs your own style
// movie). Slice `suite_scorebug`.
import { html, cls, useState, useRef } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { Card, Button, Field, PathText, Why, Empty, Tag, ProgressBar, TextField, Select } from '../ui.js';

function ColourRow({ row }) {
  const onChange = (primary, secondary) => call('suite_scorebug_colour', row.abbr, primary, secondary);
  return html`<div class="cm-setting cm-colourrow">
    <span class="cm-abbr">${row.abbr}</span>
    <div class="cm-colourfields">
      <${TextField} value=${row.primary} placeholder="RRGGBB" onChange=${(v) => onChange(v, row.secondary)}
        ariaLabel=${row.abbr + ' primary colour'}/>
      <span class="cm-swatch" aria-hidden="true" style=${{ background: '#' + row.primary }}/>
      <${TextField} value=${row.secondary} placeholder="RRGGBB" onChange=${(v) => onChange(row.primary, v)}
        ariaLabel=${row.abbr + ' secondary colour'}/>
      <span class="cm-swatch" aria-hidden="true" style=${{ background: '#' + row.secondary }}/>
    </div>
  </div>`;
}

function SettingRow({ item }) {
  const setVal = (v) => call('suite_scorebug_set', item.key, v);
  let control;
  if (item.kind === 'Flag') {
    control = html`<input type="checkbox" checked=${item.value === '1'} aria-label=${item.label}
      onChange=${(e) => setVal(e.target.checked ? '1' : '0')}/>`;
  } else if (item.kind === 'Colour') {
    control = html`<div class="cm-colourfields">
      <${TextField} value=${item.value} placeholder="RRGGBB" onChange=${setVal} ariaLabel=${item.label}/>
      <span class="cm-swatch" aria-hidden="true" style=${{ background: '#' + item.value }}/>
    </div>`;
  } else {
    control = html`<${TextField} value=${item.value} onChange=${setVal} ariaLabel=${item.label}/>`;
  }
  return html`<div class="cm-setting">
    <span class="cm-label" title=${item.tip || ''}>${item.label}</span>
    <div class="cm-control">${control}</div>
    <span class="cm-reset">${item.changed && html`<${Button} small title="Default" onClick=${() => setVal(item.default)}>↺<//>`}</span>
  </div>`;
}

function templateSourceText(source) {
  const text = String(source || '');
  if (text === 'default') return 'EA default (game stock)';
  if (text === 'bundled') return 'Bundled with Overtime';
  if (text === 'suite') return 'CenterIceModdingSuite.exe';
  if (text === 'game') return "Game's own scoreclock movie";
  if (text === 'cache') return 'Local Suite cache';
  if (text === 'style_dir' || text === 'folder') return 'Optional style folder';
  return text;
}

export default function SuiteScorebug({ go, active }) {
  const u = useSlice('suite_scorebug');
  const [packTyping, setPackTyping] = useState(false);
  const [packPath, setPackPath] = useState('');
  const packRef = useRef('');
  const [expTyping, setExpTyping] = useState(false);
  const [expPath, setExpPath] = useState('');
  const expRef = useRef('');
  if (!u) return null;
  const busy = !!u.busy;
  const styleOptions = (u.styles || []).map((s) => ({ value: s.id, label: s.name }));
  const teamOptions = (u.teams && u.teams.list ? u.teams.list : []).map((t) => ({ value: t.abbr, label: t.name && t.name !== t.abbr ? `${t.abbr} — ${t.name}` : t.abbr }));
  const away = u.teams ? u.teams.away : '';
  const home = u.teams ? u.teams.home : '';
  const editRows = [];
  const seen = new Set();
  for (const c of (u.colours || [])) {
    if (!seen.has(c.abbr)) { seen.add(c.abbr); editRows.push({ abbr: c.abbr, primary: c.primary, secondary: c.secondary }); }
  }
  for (const abbr of [away, home]) {
    if (seen.has(abbr)) continue;
    const t = (u.teams && u.teams.list ? u.teams.list : []).find((x) => x.abbr === abbr);
    if (t) { seen.add(abbr); editRows.push({ abbr: t.abbr, primary: t.primary, secondary: t.secondary }); }
  }
  const changePackPath = (t) => { packRef.current = t; setPackPath(t); };
  const changeExpPath = (t) => { expRef.current = t; setExpPath(t); };
  const pickPack = () => call('suite_scorebug_pack_pick').then((r) => { if (r && r.type) { packRef.current = ''; setPackTyping(true); setPackPath(''); } });
  const usePackPath = () => { const v = packRef.current.trim(); if (v) call('suite_scorebug_pack_import', v); };
  const closePack = () => { packRef.current = ''; setPackPath(''); setPackTyping(false); };
  const doExport = () => call('suite_scorebug_pack_export').then((r) => { if (r && r.type) { expRef.current = ''; setExpTyping(true); setExpPath(''); } });
  const useExportPath = () => { const v = expRef.current.trim(); if (v) call('suite_scorebug_pack_export', v); };
  const closeExp = () => { expRef.current = ''; setExpPath(''); setExpTyping(false); };
  const inGame = u.in_game || { state: 'unknown' };
  const isDefault = u.style === 'ea';
  return html`<div class="columns cm">
    <div class="col">
      <${Card} n="1" title="Scorebug settings">
        <div class="card-body cm-body">
          <div class="cm-inline">
            <span class="field-label">Style</span>
            <${Select} value=${u.style} options=${styleOptions} onChange=${(v) => call('suite_scorebug_style', v)}/>
          </div>
          ${isDefault ? html`<div class="cm-note">EA's default scorebug is the game's original scorebug. There are no layout or colour settings to edit; choose ESPN+ or NHL on Prime Video to customise a style, or press Restore EA default to put the original scorebug back.</div>` : html`
          <div class="cm-chips">
            <${Tag}>${u.changed_count} setting(s) changed<//>
          </div>
          <code class="cm-code">${u.settings_string || '(defaults)'}</code>
          <div class="cm-folds">
            ${(u.groups || []).map((group, gi) => html`<details key=${group.group} class="cm-fold" open=${gi === 0}>
              <summary>${group.group}</summary>
              ${(group.items || []).map((item) => html`<${SettingRow} key=${item.key} item=${item}/>`)}
            </details>`)}
          </div>`}
          <div class="cm-buttons">
            <${Button} disabled=${!u.can.reset || busy} onClick=${() => call('suite_scorebug_reset')}>Reset to defaults<//>
            <${Button} disabled=${!u.can.import || busy} onClick=${pickPack}>Import pack…<//>
            <${Button} disabled=${!u.can.export || busy} onClick=${doExport}>Export pack…<//>
            <${Button} disabled=${!u.can.read || busy} onClick=${() => call('suite_scorebug_read')}>Read from game<//>
            <${Button} kind="primary" disabled=${!u.can.apply || busy} onClick=${() => call('suite_scorebug_apply')}
              title=${isDefault ? "Replaces both scoreclock movies with the game's original EA default scorebug that Overtime saved before its first scorebug write. The game must be closed." : "Replaces both scoreclock movies after a backup. The game must be closed; Overtime uses its bundled style movie (or an optional style folder, your own CenterIceModdingSuite.exe or the game's own scoreclock movie)."}>${isDefault ? 'Restore EA default' : 'Write to game'}<//>
          </div>
          ${u.write_note && html`<div class="cm-note" role="status">${u.write_note}</div>`}
          ${packTyping && html`<div class="cm-typed">
            <${TextField} value=${packPath} placeholder="Full path to a .nhl24bug pack"
              onChange=${changePackPath} onEnter=${usePackPath} ariaLabel="Full path to a .nhl24bug pack"/>
            <${Button} small disabled=${!packPath.trim()} onClick=${usePackPath}>Import this pack<//>
            <${Button} small onClick=${closePack}>Close<//>
          </div>`}
          ${expTyping && html`<div class="cm-typed">
            <${TextField} value=${expPath} placeholder="Full path to an existing folder"
              onChange=${changeExpPath} onEnter=${useExportPath} ariaLabel="Full path to an existing folder"/>
            <${Button} small disabled=${!expPath.trim()} onClick=${useExportPath}>Export to this folder<//>
            <${Button} small onClick=${closeExp}>Close<//>
          </div>`}
          <div class="cm-note" role="status">${inGame.text || inGame.problem || (inGame.state === 'none' ? 'Nothing custom is written in the game yet.' : (inGame.state === 'unknown' ? 'Read the scorebug from the game to see what is written now.' : ''))}</div>
          ${u.pack && u.pack.problem && html`<${Why} text=${u.pack.problem}/>`}
          ${u.pack && u.pack.note && html`<div class="cm-note" role="status">${u.pack.note}</div>`}
        </div>
      <//>
    </div>
    <div class="col">
      <${Card} n="2" title="Preview">
        <div class="card-body cm-body">
          ${u.preview && u.preview.url && html`<img class="cm-preview cm-band" alt="Rough scorebug preview" src=${u.preview.url}/>`}
          ${(!u.preview || !u.preview.url) && html`<${Empty} small>${isDefault ? 'No preview for EA default.' : 'No preview yet.'}<//>`}
          ${u.preview && u.preview.note && html`<div class="cm-note">${u.preview.note}</div>`}
        </div>
      <//>

      ${!isDefault && html`
      <${Card} n="3" title="Teams">
        <div class="card-body cm-body">
          <div class="cm-teams">
            <${Field} label="Away">
              <${Select} value=${away} options=${teamOptions} onChange=${(v) => call('suite_scorebug_teams', v, home)}/>
            <//>
            <${Field} label="Home">
              <${Select} value=${home} options=${teamOptions} onChange=${(v) => call('suite_scorebug_teams', away, v)}/>
            <//>
          </div>
          <div class="cm-colours">
            ${editRows.map((row) => html`<${ColourRow} key=${row.abbr} row=${row}/>`)}
          </div>
          <div class="cm-note">Team names and colours come from your open roster. Colours can be changed here.</div>
        </div>
      <//>`}

      <${Card} n="4" title="Style movie">
        <div class="card-body cm-body">
          <${PathText} path=${u.template && !isDefault ? u.template.path : ''} unset=${isDefault ? 'EA default uses no style movie file.' : 'No style movie file needs to be picked: Overtime finds it automatically.'}/>
          ${u.template && html`<div class="cm-chips">
            <${Tag} tone=${u.template.ok ? 'good' : (u.template.exists ? 'caution' : '')}>${isDefault ? 'EA default' : (u.template.ok ? 'Style movie ready' : (u.template.exists ? 'No settings block' : 'Automatic source'))}</${Tag}>
            ${u.template.source && html`<${Tag}>${templateSourceText(u.template.source)}</${Tag}>`}
          </div>`}
          ${u.template && u.template.note && html`<div class="cm-note" role="status">${u.template.note}</div>`}
          ${u.template && u.template.problem && html`<div class="cm-note" role="status">${u.template.problem}</div>`}
          <div class="cm-note">The ESPN+ and NHL on Prime Video style movies are included with Overtime and used automatically;
            no CenterIceModdingSuite.exe or Centre Ice mod package is needed. An optional style folder, your own
            CenterIceModdingSuite.exe or the game's own scoreclock movie can override them. Nothing is downloaded.</div>
        </div>
      <//>
    </div>
  </div>`;
}
