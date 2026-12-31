// Suite - Scorebug page. ESPN+ / NHL on Prime Video settings, .nhl24bug packs, team colours from the open roster,
// the bundled Ruffle live preview with Show controls, in-game readout and the gated write through both scoreclock
// legacy movies. Slice `suite_scorebug`.
import { html, cls, useState, useRef, useEffect } from '../lib.js';
import { useSlice, useMeta } from '../store.js';
import { call } from '../bridge.js';
import { Card, Button, Field, PathText, Why, Empty, Tag, ProgressBar, TextField, Select, Info } from '../ui.js';

const SHOW_OPTIONS = [
  ['pp', 'Power play'],
  ['pk', 'Penalty kill'],
  ['shots', 'Shots'],
  ['info', 'Player info'],
  ['goal', 'Goal'],
  ['popup', 'Message'],
];

const PREVIEW_START_MS = 10000;
const LOCAL_HOLD_MS = 2000;     // how long a local value waits for the slice after the reply
const LOCAL_WAIT_MS = 15000;    // ... and for the reply itself
const PREVIEW_FAILED = 'The live preview could not start. Restart Overtime; if it keeps happening, reinstall it.';

const norm = (v) => String(v === undefined || v === null ? '' : v).trim().toUpperCase();

function ShowCheck({ label, on, disabled, onChange }) {
  return html`<label class=${cls('cm-check', disabled && 'disabled')}>
    <input type="checkbox" checked=${!!on} disabled=${!!disabled} onChange=${(e) => onChange(e.target.checked)} />
    <span>${label}</span>
  </label>`;
}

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

function TemplateInfo({ u, isDefault }) {
  return html`
    <${PathText} path=${u.template && !isDefault ? u.template.path : ''} unset=${isDefault ? 'EA default uses no style movie file.' : 'No style movie file needs to be picked: Overtime finds it automatically.'}/>
    ${u.template && html`<div class="cm-chips">
      <${Tag} tone=${u.template.ok ? 'good' : (u.template.exists ? 'caution' : '')}>${isDefault ? 'EA default' : (u.template.ok ? 'Style movie ready' : (u.template.exists ? 'No settings block' : 'Automatic source'))}<//>
      ${u.template.source && html`<${Tag}>${templateSourceText(u.template.source)}<//>`}
      ${u.previewer && u.previewer.available && html`<${Tag} tone="good">Live preview ready<//>`}
    </div>`}
    ${u.template && u.template.note && html`<div class="cm-note" role="status">${u.template.note}</div>`}
    ${u.template && u.template.problem && html`<div class="cm-note" role="status">${u.template.problem}</div>`}
    <div class="cm-note">Style movies come with Overtime.<${Info} title="Style movies" text="The ESPN+ and NHL on Prime Video style movies are included with Overtime and used automatically; no mod package is needed. An optional style folder or the game's own scoreclock movie can override them. Nothing is downloaded."/></div>`;
}

export default function SuiteScorebug({ go, active }) {
  const u = useSlice('suite_scorebug');
  const meta = useMeta();
  const [packTyping, setPackTyping] = useState(false);
  const [packPath, setPackPath] = useState('');
  const packRef = useRef('');
  const [expTyping, setExpTyping] = useState(false);
  const [expPath, setExpPath] = useState('');
  const expRef = useRef('');
  const base = String((meta && meta.preview_base) || '/scorebug-preview/');
  const previewer = (u && u.previewer) || {};
  // One iframe for the whole visit: it boots Ruffle once and the page sends each new query with postMessage.
  const frameRef = useRef(null);
  const [frameReady, setFrameReady] = useState(false);
  const [firstShown, setFirstShown] = useState(false);      // the frame has drawn a picture at least once
  const [failed, setFailed] = useState(false);              // the frame could not start, or the last load failed
  const firstShownRef = useRef(false);
  const [shownView, setShownView] = useState(previewer.view || 'band');
  const seqRef = useRef(0);
  const pendingView = useRef(previewer.view || 'band');
  const root = base.endsWith('/') ? base : base + '/';
  const frameSrc = u && previewer.available
    ? root + 'preview.html?mv=' + encodeURIComponent(String((meta && meta.version) || '1'))
    : '';
  const previewOrigin = (() => {
    try { const o = new URL(root, window.location.href).origin; return o && o !== 'null' ? o : '*'; } catch (err) { return '*'; }
  })();
  useEffect(() => {
    const onMsg = (e) => {
      const win = frameRef.current && frameRef.current.contentWindow;
      if (!win || e.source !== win || !e.data) return;
      if (e.data.type === 'ot24-preview-ready') { setFrameReady(true); setFailed(false); }
      if (e.data.type === 'ot24-preview-shown') {
        firstShownRef.current = true; setFirstShown(true); setFailed(false);
        if (e.data.seq === seqRef.current) setShownView(pendingView.current);
      }
      if (e.data.type === 'ot24-preview-failed') {
        setFailed(true);
        if (!firstShownRef.current) setShownView(pendingView.current);   // no picture yet: follow the Whole screen box anyway
      }
    };
    window.addEventListener('message', onMsg);
    return () => window.removeEventListener('message', onMsg);
  }, []);
  useEffect(() => { setFrameReady(false); setFirstShown(false); setFailed(false); firstShownRef.current = false; }, [frameSrc]);
  useEffect(() => {          // the frame answers 'shown' or 'failed' by itself; this is for a page that never loads
    if (!frameSrc || frameReady || firstShown) return undefined;   // once the frame is up, it reports on its own
    const t = setTimeout(() => setFailed(true), PREVIEW_START_MS);
    return () => clearTimeout(t);
  }, [frameSrc, frameReady, firstShown]);
  const [local, setLocal] = useState({});
  const localTimers = useRef({});
  const confirmed = u && u.preview_options;
  useEffect(() => {
    if (!confirmed) return;
    setLocal((m) => {
      let n = null;
      for (const key of Object.keys(m)) {
        const have = key in (confirmed.show || {}) ? confirmed.show[key] : confirmed[key];
        if (norm(have) === norm(m[key])) { n = n || { ...m }; delete n[key]; clearTimeout(localTimers.current[key]); }
      }
      return n || m;
    });
  }, [confirmed]);
  useEffect(() => () => Object.values(localTimers.current).forEach(clearTimeout), []);
  useEffect(() => {
    const win = frameRef.current && frameRef.current.contentWindow;
    if (!frameReady || !win || !previewer.query) return;
    seqRef.current += 1;
    pendingView.current = previewer.view || 'band';
    win.postMessage({ type: 'ot24-preview', seq: seqRef.current, query: previewer.query }, previewOrigin);
  }, [frameReady, previewer.query]);
  useEffect(() => {
    const win = frameRef.current && frameRef.current.contentWindow;
    if (frameReady && win) win.postMessage({ type: 'ot24-preview-idle', idle: !active }, previewOrigin);
  }, [frameReady, active]);
  if (!u) return null;
  const busy = !!u.busy;
  const styleOptions = (u.styles || []).map((s) => ({ value: s.id, label: s.name }));
  const teamOptions = (u.teams && u.teams.list ? u.teams.list : []).map((t) => ({ value: t.abbr, label: t.name && t.name !== t.abbr ? `${t.abbr} — ${t.name}` : t.abbr }));
  const away = u.teams ? u.teams.away : '';
  const home = u.teams ? u.teams.home : '';
  const options = u.preview_options || { show: {}, animate: false, whole_screen: false, dark: false,
    away_score: '2', home_score: '3', period: '2ND', clock: '12:34', zoom: '1.6' };
  const show = options.show || {};
  // Local-first: a control shows the player's change at once. It drops that value when the slice confirms it, at once
  // when the call is refused, or LOCAL_HOLD_MS after the reply (the clock starts at the reply, not at the click).
  const shown = (key) => (key in local ? local[key] : (key in (options.show || {}) ? show[key] : options[key]));
  const dropLocal = (key) => {
    clearTimeout(localTimers.current[key]);
    setLocal((m) => { if (!(key in m)) return m; const n = { ...m }; delete n[key]; return n; });
  };
  const setOption = (key, value) => {
    setLocal((m) => ({ ...m, [key]: value }));
    clearTimeout(localTimers.current[key]);
    localTimers.current[key] = setTimeout(() => dropLocal(key), LOCAL_WAIT_MS);     // only if no reply ever comes
    return call('suite_scorebug_preview', key, value).then((reply) => {
      if (!reply || reply.error) dropLocal(key);
      else { clearTimeout(localTimers.current[key]); localTimers.current[key] = setTimeout(() => dropLocal(key), LOCAL_HOLD_MS); }
      return reply;
    });
  };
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
  const older = !isDefault && inGame.state === 'custom' && inGame.current === false && inGame.style === u.style
    && inGame.settings === u.settings_string && u.can.apply;
  return html`<div class="cm-scorebug-page" data-pad-group="scorebug" data-pad-list="scorebug">
    <${Card} n="1" title="Scorebug">
      <div class="card-body cm-body">
        <div class="cm-inline cm-topbar">
          <span class="field-label">Style</span>
          <${Select} value=${u.style} options=${styleOptions} onChange=${(v) => call('suite_scorebug_style', v)}/>
          <div class="cm-buttons">
            <${Button} small disabled=${!u.can.reset || busy} onClick=${() => call('suite_scorebug_reset')}>Reset to defaults<//>
            <${Button} small disabled=${!u.can.import || busy} onClick=${pickPack}>Import pack…<//>
            <${Button} small disabled=${!u.can.export || busy} onClick=${doExport}>Export pack…<//>
            <${Button} small disabled=${!u.can.read || busy} onClick=${() => call('suite_scorebug_read')}>Read from game<//>
            <${Button} small kind="primary" disabled=${!u.can.apply || busy} onClick=${() => call('suite_scorebug_apply')}
              title=${isDefault ? "Replaces both scoreclock movies with the game's original EA default scorebug that Overtime saved before its first scorebug write. The game must be closed." : "Replaces both scoreclock movies after a backup. The game must be closed; Overtime uses its bundled style movie (or an optional style folder, your own CenterIceModdingSuite.exe or the game's own scoreclock movie)."}>${isDefault ? 'Restore EA default' : (older ? 'Write it again' : 'Write to game')}<//>
          </div>
        </div>
        ${isDefault ? html`<div class="cm-note">The game's original scorebug, with nothing to set. Pick ESPN+ or NHL on Prime Video to customise.</div>` : html`
        <div class="cm-chips">
          <${Tag}>${u.changed_count} setting(s) changed<//>
        </div>
        <code class="cm-code">${u.settings_string || '(defaults)'}</code>`}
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
        <div class="cm-note" role="status">${inGame.text || inGame.problem || (inGame.state === 'none' ? 'Nothing custom is written in the game yet.' : (inGame.state === 'unknown' ? 'Press Read from game to see it.' : ''))}</div>
        ${u.pack && u.pack.problem && html`<${Why} text=${u.pack.problem}/>`}
        ${u.pack && u.pack.note && html`<div class="cm-note" role="status">${u.pack.note}</div>`}
      </div>
    <//>

    <${Card} n="2" title="Live preview" aside=${!isDefault && previewer.available ? html`<${Tag} tone="good">Ruffle preview<//>` : null}>
      <div class="card-body cm-body">
        ${previewer.available ? html`
          <div class=${cls('cm-bugbox', shownView === 'full' ? 'cm-bug-full' : 'cm-bug-band')}>
            <iframe ref=${frameRef} class="cm-bugframe" title="Scorebug preview" src=${frameSrc} tabIndex=${-1}></iframe>
            ${!firstShown && html`<div class="cm-bugplaceholder" role="status">${failed ? PREVIEW_FAILED : 'Loading preview…'}</div>`}
          </div>
          ${failed && firstShown && html`<div class="cm-note" role="status">The preview stopped updating. Change something to try again; if it keeps happening, restart Overtime.</div>`}` : (u.preview && u.preview.url
          ? html`<img class="cm-preview cm-band" alt="Rough scorebug preview" src=${u.preview.url}/>`
          : html`<${Empty} small>${isDefault ? 'No preview for EA default.' : (previewer.note || 'No preview yet.')}<//>`)}
        ${!isDefault && html`
        <div class="cm-showrow">
          <span class="field-label">Show</span>
          ${SHOW_OPTIONS.map(([key, label]) => html`<${ShowCheck} key=${key} label=${label}
            on=${!!shown(key)} onChange=${(on) => setOption(key, on)}/>`)}
          <${ShowCheck} label="Animate" on=${!!shown('animate')} onChange=${(on) => setOption('animate', on)}/>
          <${ShowCheck} label="Whole screen" on=${!!shown('whole_screen')} onChange=${(on) => setOption('whole_screen', on)}/>
          <${ShowCheck} label="Dark background" on=${!!shown('dark')} onChange=${(on) => setOption('dark', on)}/>
        </div>
        <div class="cm-showrow cm-gamerow">
          <div class="cm-pickfield">
            <span class="field-label">Away</span>
            <${Select} className="cm-teampick" value=${away} options=${teamOptions}
              onChange=${(v) => call('suite_scorebug_teams', v, home)}/>
          </div>
          <div class="cm-numfield">
            <span class="field-label">Score</span>
            <${TextField} className="cm-numinput" value=${shown('away_score')}
              onChange=${(v) => setOption('away_score', v)} ariaLabel="Away score"/>
          </div>
          <div class="cm-pickfield">
            <span class="field-label">Home</span>
            <${Select} className="cm-teampick" value=${home} options=${teamOptions}
              onChange=${(v) => call('suite_scorebug_teams', away, v)}/>
          </div>
          <div class="cm-numfield">
            <span class="field-label">Score</span>
            <${TextField} className="cm-numinput" value=${shown('home_score')}
              onChange=${(v) => setOption('home_score', v)} ariaLabel="Home score"/>
          </div>
          <div class="cm-numfield cm-numwide">
            <span class="field-label">Period</span>
            <${TextField} className="cm-numinput" value=${shown('period')}
              onChange=${(v) => setOption('period', v)} ariaLabel="Period"/>
          </div>
          <div class="cm-numfield cm-numwide">
            <span class="field-label">Clock</span>
            <${TextField} className="cm-numinput" value=${shown('clock')}
              onChange=${(v) => setOption('clock', v)} ariaLabel="Clock"/>
          </div>
        </div>`}
      </div>
    <//>

    ${!isDefault ? html`<div class="cm-scorebug-cols" data-pad-group="scorebug-cols">
      <${Card} n="3" title="Scorebug settings">
        <div class="card-body cm-body">
          <div class="cm-folds">
            ${(u.groups || []).map((group, gi) => html`<details key=${group.group} class="cm-fold" open=${gi === 0}>
              <summary>${group.group}</summary>
              ${(group.items || []).map((item) => html`<${SettingRow} key=${item.key} item=${item}/>`)}
            </details>`)}
          </div>
        </div>
      <//>
      <div class="cm-side">
        <${Card} n="4" title="Teams & colours">
          <div class="card-body cm-body">
            <div class="cm-colours">
              ${editRows.map((row) => html`<${ColourRow} key=${row.abbr} row=${row}/>`)}
            </div>
            <div class="cm-note">Team names and colours come from your open roster. Colours can be changed here.</div>
          </div>
        <//>
        <${Card} n="5" title="Style movie">
          <div class="card-body cm-body">
            <${TemplateInfo} u=${u} isDefault=${isDefault}/>
          </div>
        <//>
      </div>
    </div>` : html`<${Card} n="3" title="Style movie">
      <div class="card-body cm-body">
        <${TemplateInfo} u=${u} isDefault=${isDefault}/>
      </div>
    <//>`}
  </div>`;
}
