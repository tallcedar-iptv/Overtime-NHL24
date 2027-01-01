// Suite - Scorebug page. A big live preview (the bundled Ruffle), the style on L2, one group of settings at a time on R2
// (the style's groups, team colours, what the preview shows, the style movie) and one button that writes the scorebug into
// the game. Packs, Reset and Read from game are in Tools. Slice `suite_scorebug`.
import { html, cls, useState, useRef, useEffect } from '../lib.js';
import { useSlice, useMeta } from '../store.js';
import { call } from '../bridge.js';
import { Button, Dropdown, PathText, Why, Empty, Tag, TextField, Select, SwitchRow, Info } from '../ui.js';
import { PathAsk, useSuiteBar } from './suite-picture.js';

const SHOW_OPTIONS = [
  ['pp', 'Power play'],
  ['pk', 'Penalty kill'],
  ['shots', 'Shots'],
  ['info', 'Player info'],
  ['goal', 'Goal'],
  ['popup', 'Message'],
];

const TEAMS = 'Teams and colours', SHOWS = 'Preview shows', MOVIE = 'Style movie';
let picked = '';            // the group of settings stays while the app is open
const PREVIEW_START_MS = 10000;
const LOCAL_HOLD_MS = 2000;     // how long a local value waits for the slice after the reply
const LOCAL_WAIT_MS = 15000;    // ... and for the reply itself
const PREVIEW_FAILED = 'The live preview could not start. Restart Overtime; if it keeps happening, reinstall it.';

const norm = (v) => String(v === undefined || v === null ? '' : v).trim().toUpperCase();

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
  const busy = !!(u && u.busy);
  const styleOptions = ((u && u.styles) || []).map((s) => ({ value: s.id, label: s.name }));
  const teamOptions = (u && u.teams && u.teams.list ? u.teams.list : []).map((t) => ({ value: t.abbr, label: t.name && t.name !== t.abbr ? `${t.abbr} — ${t.name}` : t.abbr }));
  const away = u && u.teams ? u.teams.away : '';
  const home = u && u.teams ? u.teams.home : '';
  const options = (u && u.preview_options) || { show: {}, animate: false, whole_screen: false, dark: false,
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
  for (const c of ((u && u.colours) || [])) {
    if (!seen.has(c.abbr)) { seen.add(c.abbr); editRows.push({ abbr: c.abbr, primary: c.primary, secondary: c.secondary }); }
  }
  for (const abbr of [away, home]) {
    if (seen.has(abbr)) continue;
    const t = (u && u.teams && u.teams.list ? u.teams.list : []).find((x) => x.abbr === abbr);
    if (t) { seen.add(abbr); editRows.push({ abbr: t.abbr, primary: t.primary, secondary: t.secondary }); }
  }
  const [groupName, setGroupName] = useState(picked);
  picked = groupName;
  const [ask, setAsk] = useState('');
  const page = {};
  useSuiteBar(page);
  if (!u) return null;
  const doExport = () => call('suite_scorebug_pack_export').then((r) => { if (r && r.type) setAsk('export'); });
  const pickPack = () => call('suite_scorebug_pack_pick').then((r) => { if (r && r.type) setAsk('pack'); });
  const inGame = u.in_game || { state: 'unknown' };
  const isDefault = u.style === 'ea';
  const older = !isDefault && inGame.state === 'custom' && inGame.current === false && inGame.style === u.style
    && inGame.settings === u.settings_string && u.can.apply;
  const groups = u.groups || [];
  const names = [...groups.map((g) => g.group), TEAMS, SHOWS, MOVIE];
  const at = names.includes(groupName) ? groupName : names[0];
  const group = groups.find((g) => g.group === at);
  page.main = html`<${Dropdown} which="main" glyph="L2" label="Style" value=${u.style} options=${styleOptions}
    onChange=${(v) => call('suite_scorebug_style', v)}/>`;
  page.second = html`<${Dropdown} which="second" glyph="R2" label="Settings" value=${isDefault ? undefined : at} disabled=${isDefault}
    options=${names.map((n) => ({ value: n, label: n }))} onChange=${setGroupName}/>`;
  page.items = [
    { id: 'sb-import', label: 'Import pack…', disabled: !u.can.import || busy, run: pickPack },
    { id: 'sb-export', label: 'Export pack…', disabled: !u.can.export || busy, run: doExport },
    { id: 'sb-reset', label: 'Reset to defaults', disabled: !u.can.reset || busy, run: () => call('suite_scorebug_reset') },
    { id: 'sb-read', label: 'Read from game', disabled: !u.can.read || busy, run: () => call('suite_scorebug_read') },
  ];
  const note = inGame.text || inGame.problem || (inGame.state === 'none' ? 'Nothing custom is written in the game yet.' : (inGame.state === 'unknown' ? 'Choose Read from game in Tools to see what is in it.' : ''));
  return html`<div class="cm-scorebug-page" data-pad-group="scorebug" data-pad-list="scorebug">
    <div class="cm-ice">
      ${previewer.available ? html`
        <div class=${cls('cm-bugbox', shownView === 'full' ? 'cm-bug-full' : 'cm-bug-band')}>
          <iframe ref=${frameRef} class="cm-bugframe" title="Scorebug preview" src=${frameSrc} tabIndex=${-1}></iframe>
          ${!firstShown && html`<div class="cm-bugplaceholder" role="status">${failed ? PREVIEW_FAILED : 'Loading preview…'}</div>`}
        </div>` : (u.preview && u.preview.url
        ? html`<img class="cm-preview cm-band" alt="Rough scorebug preview" src=${u.preview.url}/>`
        : html`<${Empty} small>${isDefault ? 'No preview for EA default.' : (previewer.note || 'No preview yet.')}<//>`)}
    </div>
    ${failed && firstShown && html`<div class="cm-note" role="status">The preview stopped updating. Change something to try again; if it keeps happening, restart Overtime.</div>`}

    <div class="cm-scorebug-cols" data-pad-group="scorebug-cols">
      <section class="card">
        <header class="card-head"><span class="title">${isDefault ? 'EA default' : at}</span>
          ${!isDefault && html`<span class="aside">${u.changed_count ? `${u.changed_count} setting(s) changed` : 'Nothing changed'}</span>`}</header>
        <div class="card-body cm-body cm-group-body" key=${isDefault ? 'ea' : at}>
          ${isDefault && html`<div class="cm-note">The game's original scorebug, with nothing to set. Pick ESPN+ or NHL on Prime Video on L2 to customise.</div>`}
          ${!isDefault && group && (group.items || []).map((item) => html`<${SettingRow} key=${item.key} item=${item}/>`)}
          ${!isDefault && at === TEAMS && html`<div class="cm-colours">
              ${editRows.map((row) => html`<${ColourRow} key=${row.abbr} row=${row}/>`)}
            </div>
            <div class="cm-note">Team names and colours come from your open roster. Colours can be changed here.</div>`}
          ${!isDefault && at === SHOWS && html`
            ${SHOW_OPTIONS.map(([key, label]) => html`<${SwitchRow} key=${key} label=${label} on=${!!shown(key)} onChange=${(on) => setOption(key, on)}/>`)}
            <${SwitchRow} label="Animate" on=${!!shown('animate')} onChange=${(on) => setOption('animate', on)}/>
            <${SwitchRow} label="Whole screen" on=${!!shown('whole_screen')} onChange=${(on) => setOption('whole_screen', on)}/>
            <${SwitchRow} label="Dark background" on=${!!shown('dark')} onChange=${(on) => setOption('dark', on)}/>
            <div class="cm-showrow cm-gamerow">
              <div class="cm-pickfield"><span class="field-label">Away</span>
                <${Select} className="cm-teampick" value=${away} options=${teamOptions} onChange=${(v) => call('suite_scorebug_teams', v, home)}/></div>
              <div class="cm-pickfield"><span class="field-label">Home</span>
                <${Select} className="cm-teampick" value=${home} options=${teamOptions} onChange=${(v) => call('suite_scorebug_teams', away, v)}/></div>
              ${[['away_score', 'Away score'], ['home_score', 'Home score'], ['period', 'Period'], ['clock', 'Clock']].map(([key, label]) => html`<div key=${key} class="cm-numfield">
                <span class="field-label">${label}</span>
                <${TextField} className="cm-numinput" value=${shown(key)} onChange=${(v) => setOption(key, v)} ariaLabel=${label}/>
              </div>`)}
            </div>`}
          ${(isDefault || at === MOVIE) && html`<${TemplateInfo} u=${u} isDefault=${isDefault}/>`}
        </div>
      </section>
    </div>

    ${ask === 'pack' && html`<${PathAsk} label="Full path to a .nhl24bug pack" use="Import this pack" onUse=${(v) => call('suite_scorebug_pack_import', v)} onClose=${() => setAsk('')}/>`}
    ${ask === 'export' && html`<${PathAsk} label="Full path to an existing folder" use="Export to this folder" onUse=${(v) => call('suite_scorebug_pack_export', v)} onClose=${() => setAsk('')}/>`}
    ${u.pack && u.pack.problem && html`<${Why} text=${u.pack.problem}/>`}
    ${u.pack && u.pack.note && html`<div class="cm-note" role="status">${u.pack.note}</div>`}
    ${!isDefault && u.changed_count > 0 && html`<code class="cm-code">${u.settings_string}</code>`}
    <div class="cm-write">
      ${u.write_note && html`<div class="cm-note" role="status">${u.write_note}</div>`}
      <div class="cm-note" role="status">${note}</div>
      <${Button} kind="primary" big className="cm-main" disabled=${!u.can.apply || busy} onClick=${() => call('suite_scorebug_apply')}
        title=${isDefault ? "Replaces both scoreclock movies with the game's original EA default scorebug that Overtime saved before its first scorebug write. The game must be closed." : "Replaces both scoreclock movies after a backup. The game must be closed; Overtime uses its bundled style movie (or an optional style folder, your own CenterIceModdingSuite.exe or the game's own scoreclock movie)."}>${isDefault ? 'Restore EA default' : (older ? 'Write it again' : 'Write to game')}<//>
    </div>
  </div>`;
}
