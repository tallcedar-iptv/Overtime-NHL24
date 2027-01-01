// Suite - Teams & DB page. One team's pictures and colours (suite-team.js), or (Tools, Database) the database editor below: the generic T3DB roster database editor: loose .db files always; any of the five game databases
// read from the game (saves gated to US 01.00 + US 1.60, game closed). CSV export/import and copy from nhl_game into
// the other four. Slice `suite_teams`.
import { html, cls, useState, useEffect, useRef } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { Card, Button, Field, PathText, Why, Empty, Tag, ProgressBar, TextField, Select } from '../ui.js';
import TeamPage from './suite-team.js';
import { useSuiteBar } from './suite-picture.js';

const GAME_DBS = [
  { value: 'nhl_game', label: 'nhl_game' },
  { value: 'initial_experience', label: 'initial_experience' },
  { value: 'entry_draft', label: 'entry_draft' },
  { value: 'expansion_draft', label: 'expansion_draft' },
  { value: 'threes_campaign', label: 'threes_campaign' },
];

let shown = 'team';             // remembered while the app is open

export default function SuiteTeams({ go, active }) {
  const u = useSlice('suite_teams');
  const [view, setView] = useState(shown);
  if (!u) return null;
  const pick = (v) => { shown = v; setView(v); };
  return html`<div class="cm-teamsview" data-pad-group="teams-view">
    ${view === 'db' ? html`<${Database} go=${go} active=${active} onTeams=${() => pick('team')}/>`
      : html`<${TeamPage} go=${go} active=${active} onDatabase=${() => pick('db')}/>`}
  </div>`;
}

function Database({ go, active, onTeams }) {
  const u = useSlice('suite_teams');
  const [gameDb, setGameDb] = useState('nhl_game');
  const [rowSel, setRowSel] = useState(null);
  const [fileTyping, setFileTyping] = useState(false);
  const [filePath, setFilePath] = useState('');
  const fileRef = useRef('');
  const [metaTyping, setMetaTyping] = useState(false);
  const [metaPath, setMetaPath] = useState('');
  const metaRef = useRef('');
  const [csvMode, setCsvMode] = useState('');
  const [csvPath, setCsvPath] = useState('');
  const csvRef = useRef('');
  const table = u ? u.table : null;
  const page = {};
  useSuiteBar(page);
  page.items = [{ id: 't-teams', label: "Back to the team's pictures", run: onTeams }];
  useEffect(() => { setRowSel(null); }, [table && table.tag]);
  if (!u) return null;
  const busy = !!u.busy;
  const source = u.source || { kind: 'none' };
  const tables = u.tables || [];
  const selRow = table && rowSel != null ? (table.rows || []).find((r) => r.index === rowSel) : null;
  const changeFile = (t) => { fileRef.current = t; setFilePath(t); };
  const changeMeta = (t) => { metaRef.current = t; setMetaPath(t); };
  const changeCsv = (t) => { csvRef.current = t; setCsvPath(t); };
  const pickDb = () => call('suite_db_pick').then((r) => { if (r && r.type) { fileRef.current = ''; setFileTyping(true); setFilePath(''); } });
  const useFilePath = () => { const v = fileRef.current.trim(); if (v) call('suite_db_open', 'file', v); };
  const closeFile = () => { fileRef.current = ''; setFilePath(''); setFileTyping(false); };
  const pickMeta = () => call('suite_db_pick_meta').then((r) => { if (r && r.type) { metaRef.current = ''; setMetaTyping(true); setMetaPath(''); } });
  const useMetaPath = () => { const v = metaRef.current.trim(); if (v) call('suite_db_pick_meta', v); };
  const closeMeta = () => { metaRef.current = ''; setMetaPath(''); setMetaTyping(false); };
  const doExport = () => call('suite_db_export_csv').then((r) => { if (r && r.type) { csvRef.current = ''; setCsvMode('export'); setCsvPath(''); } });
  const doImport = () => call('suite_db_import_csv').then((r) => { if (r && r.type) { csvRef.current = ''; setCsvMode('import'); setCsvPath(''); } });
  const useCsvPath = () => {
    const v = csvRef.current.trim();
    if (!v) return;
    if (csvMode === 'export') call('suite_db_export_csv', v);
    else if (csvMode === 'import') call('suite_db_import_csv', v);
  };
  const closeCsv = () => { csvRef.current = ''; setCsvPath(''); setCsvMode(''); };
  const dirtyText = (u.dirty_tables || []).length ? `Editing ${u.dirty_tables.join(', ')} — not saved yet.` : 'No changes yet.';
  return html`<div class="cm-buttons"><${Button} small onClick=${onTeams}>Back to the team's pictures<//></div>
  <div class="columns cm" data-pad-group="teams">
    <div class="col" data-pad-group="teams-db">
      <${Card} n="1" title="Database">
        <div class="card-body cm-body">
          <${PathText} path=${source.path} unset="No database open."/>
          ${source.label && html`<div class="cm-chips"><${Tag}>${source.label}<//>${source.db && html`<${Tag} tone="info">${source.db}<//>`}</div>`}
          <div class="cm-inline">
            <span class="field-label">Game database</span>
            <${Select} value=${gameDb} options=${GAME_DBS} onChange=${setGameDb}/>
          </div>
          <div class="cm-buttons">
            <${Button} disabled=${!u.can.open_game} onClick=${() => call('suite_db_open', 'game', '', gameDb)}
              title="Open one of the five game roster databases from the game files">Open game database<//>
            <${Button} disabled=${!u.can.pick} onClick=${pickDb}>Open .db file…<//>
            ${source.kind !== 'none' && html`<${Button} disabled=${!u.can.close} onClick=${() => call('suite_db_close')}>Close<//>`}
          </div>
          ${fileTyping && html`<div class="cm-typed">
            <${TextField} value=${filePath} placeholder="Full path to a .db file"
              onChange=${changeFile} onEnter=${useFilePath} ariaLabel="Full path to a .db file"/>
            <${Button} small disabled=${!filePath.trim()} onClick=${useFilePath}>Open this file<//>
            <${Button} small onClick=${closeFile}>Close<//>
          </div>`}
          ${source.problem && html`<${Why} text=${source.problem}/>`}

          <div class="cm-meta">
            <span class="field-label">Metadata (nhl_game-meta.xml)</span>
            <${PathText} path=${u.meta ? u.meta.path : ''} unset="No nhl_game-meta.xml picked: fields show their 4-letter names."/>
            <div class="cm-buttons">
              <${Button} small disabled=${!u.can.meta} onClick=${pickMeta}>Pick meta XML…<//>
            </div>
            ${metaTyping && html`<div class="cm-typed">
              <${TextField} value=${metaPath} placeholder="Full path to nhl_game-meta.xml"
                onChange=${changeMeta} onEnter=${useMetaPath} ariaLabel="Full path to nhl_game-meta.xml"/>
              <${Button} small disabled=${!metaPath.trim()} onClick=${useMetaPath}>Use this file<//>
              <${Button} small onClick=${closeMeta}>Close<//>
            </div>`}
            ${u.meta && u.meta.problem && html`<${Why} text=${u.meta.problem}/>`}
          </div>

          <${Field} label="Table filter">
            <${TextField} value=${table ? table.filter : ''} placeholder="Filter tables or rows"
              onChange=${(text) => call('suite_db_filter', text)} ariaLabel="Filter tables or rows"/>
          <//>

          <div class="cm-rows">
            ${tables.map((t) => html`<button key=${t.tag} type="button"
                class=${cls('cm-row', table && table.tag === t.tag && 'on')}
                onClick=${() => call('suite_db_table', t.tag)}>
              <span class="cm-rowpath">${t.tag} · ${t.name}</span>
              <span class="cm-chips"><${Tag}>${t.used}/${t.slots}<//></span>
            </button>`)}
          </div>
          ${tables.length === 0 && html`<${Empty} small>Open a database to see its tables.<//>`}
        </div>
      <//>
    </div>
    <div class="col">
      <${Card} n="2" title="Table">
        <div class="card-body cm-body">
          ${!table && html`<${Empty} small>Pick a table on the left.<//>`}
          ${table && html`<div class="cm-detail">
            <div class="cm-tablehead">
              <b>${table.tag}</b> ${table.name}
              <span class="cm-chips">
                <${Tag}>${table.used} used of ${table.slots} slots<//>
                <${Tag}>${table.total} row(s)<//>
                ${table.filter && html`<${Tag} tone="info">${table.shown} shown<//>`}
              </span>
            </div>
            <div class="cm-scroll">
              ${(table.rows || []).map((r) => html`<button key=${r.index} type="button"
                  class=${cls('cm-row', rowSel === r.index && 'on')}
                  onClick=${() => setRowSel(r.index)}>
                <span class="cm-rowidx">#${r.index}</span>
                <span class="cm-rowcells">${(r.cells || []).slice(0, 2).join(' · ')}</span>
              </button>`)}
              ${(table.rows || []).length === 0 && html`<${Empty} small>No rows match.<//>`}
            </div>
            ${selRow && html`<div class="cm-editor">
              <div class="cm-tablehead">Row #${selRow.index}</div>
              ${(table.fields || []).map((f, fi) => html`<div key=${f.name} class="cm-setting">
                <span class="cm-label">${f.name} (${f.short})</span>
                ${f.readonly ? html`<code class="cm-code">${(selRow.cells || [])[fi]}</code>`
                  : html`<${TextField} value=${(selRow.cells || [])[fi]} onChange=${(v) => call('suite_db_set', selRow.index, f.name, v)}
                      ariaLabel=${f.name}/>`}
              </div>`)}
            </div>`}
            <div class="cm-buttons">
              <${Button} disabled=${!u.can.export || busy} onClick=${doExport}>Export CSV…<//>
              <${Button} disabled=${!u.can.import || busy} onClick=${doImport}>Import CSV…<//>
              <${Button} disabled=${!u.can.revert || busy} onClick=${() => call('suite_db_revert')}>Revert<//>
              <${Button} kind="primary" disabled=${!u.can.save || busy} onClick=${() => call('suite_db_save')}
                title="Writes the edits after a backup; in-game saves keep the same size and need the game closed">Save…<//>
              ${u.can.copy_five && html`<${Button} disabled=${busy} onClick=${() => call('suite_db_copy_five')}>Copy roster tables to the other four<//>`}
            </div>
            ${csvMode && html`<div class="cm-typed">
              <${TextField} value=${csvPath} placeholder="Full path to an existing folder"
                onChange=${changeCsv} onEnter=${useCsvPath} ariaLabel="Full path to an existing folder"/>
              <${Button} small disabled=${!csvPath.trim()} onClick=${useCsvPath}>${csvMode === 'export' ? 'Export to this folder' : 'Import this folder'}<//>
              <${Button} small onClick=${closeCsv}>Close<//>
            </div>`}
            <div class="cm-note" role="status">${dirtyText}</div>
            ${u.error && html`<${Why} text=${u.error}/>`}
            ${u.near_full && html`<div class="cm-note">Some tables are full; you cannot add a record there.</div>`}
            ${source.kind === 'game'
              ? html`<div class="cm-note">Saving the game database needs the US 1.60 update, the game closed, and keeps the same size.</div>`
              : html`<div class="cm-note">The original is kept once as &lt;name&gt;.ot24-original.</div>`}
          </div>`}
          ${!table && html`<div class="cm-note" role="status">${dirtyText}</div>`}
          ${!table && u.error && html`<${Why} text=${u.error}/>`}
        </div>
      <//>
    </div>
  </div>`;
}
