// The frame around the tabs (the second look): puck + OVERTIME header with build, roster and Play NHL 24, the page
// bar with the page's dropdowns and one Tools menu, the bottom tabs and footer, Details, About, questions and toasts.
// Tab modules stay in js/tabs/<id>.js.
import { html, cls, useRef, useLayoutEffect, useState, useEffect } from './lib.js';
import { ProgressBar, Button, Modal, Glyph, Dropdown, Switch } from './ui.js';
import { usePageMore, usePageBar } from './pagemore.js';
import { call } from './bridge.js';
import { useLog, onEvent, useSlice, useMeta } from './store.js';
import { infoRow } from './pad.js';
import { openTerminal, useTerminal, terminalLabel } from './terminal.js';

// App colour: Purple is the default; bad or missing storage is Purple too. Kept in localStorage and on body[data-c].
export const APP_COLOUR_KEY = 'overtime24.app.colour';
export const APP_COLOURS = ['purple', 'blue', 'teal', 'slate', 'plum'];
export function appColourIndex(name) {
  const i = APP_COLOURS.indexOf(String(name || '').toLowerCase());
  return i < 0 ? 0 : i;
}
export function readAppColour() {
  try {
    const saved = window.localStorage.getItem(APP_COLOUR_KEY);
    return APP_COLOURS[appColourIndex(saved)];
  } catch (err) { return 'purple'; }
}
export function setAppColour(name, store = true) {
  const i = appColourIndex(name);
  if (typeof document !== 'undefined' && document.body) document.body.dataset.c = String(i);
  try { if (store) window.localStorage.setItem(APP_COLOUR_KEY, APP_COLOURS[i]); } catch (err) { /* memory only */ }
  return APP_COLOURS[i];
}

// The ground is one CSS gradient; the old backdrop layers stay as an empty node so nothing moves or repaints.
export function Backdrop() {
  return html`<div class="backdrop" aria-hidden="true"></div>`;
}

// The two things a press can ask for from any page (the help line, Share and L3+R3 on a pad). Play goes through the same
// gate as the Play buttons: nothing is sent unless `play.can`, and Python asks and checks again (setup_play).
export function playGame(play) {
  if (play && play.can) return call('setup_play');
  window.dispatchEvent(new CustomEvent('ot-toast', { detail: { text: (play && play.why) || 'The game is not ready to start.', tone: 'caution' } }));
  return null;
}
export const checkUpdates = () => call('appupdate_check');

// The header on every page: puck mark + OVERTIME wordmark, the build and roster in use and Play NHL 24.
export function TopStrip({ meta, go, tab }) {
  const app = useSlice('app');
  const save = useSlice('save');
  const build = app && app.build;
  const play = (app && app.play) || {};
  const roster = save && save.roster;
  const [name, game, version] = (meta && meta.title) || ['', '', ''];
  const part = typeof play.progress === 'number' ? Math.max(0, Math.min(1, play.progress)) : null;
  return html`<header class="topstrip" data-pad-group="top">
    <button type="button" class="ts-brand" title=${[name, game, version && `v${version}`].filter(Boolean).join(' · ') || 'Overtime'}
        onClick=${() => go('home')}>
      <img class="ts-puck" src="brand/puck.png" alt=""/>
      <span class="wordmark">OVERTIME</span>
    </button>
    <div class="ts-pills">
      <button type="button" class=${cls('ts-pill', !build && 'quiet')}
          title="Which build is in use. Opens Settings."
          onClick=${() => go('setup')}><span class="ts-pill-k">Build</span><b>${build ? build.name || build.label : 'No build'}</b></button>
      <button type="button" class=${cls('ts-pill', !roster && 'quiet')}
          title=${`${roster ? roster.name : 'No roster'}. Opens Settings.`}
          onClick=${() => go('setup')}><span class="ts-pill-k">Roster</span><b>${roster ? roster.name : 'No roster'}</b></button>
    </div>
    <div class="ts-tools">
      <button type="button" class=${cls('cta', 'ts-play', play.can && 'ready')} data-pad-play
          disabled=${!play.can} title=${play.why || 'Start NHL 24'} onClick=${() => call('setup_play')}>
        ${part !== null && html`<span class="hm-fill" style=${{ width: `${part * 100}%` }}></span>`}
        <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M4 2.5v11l9.5-5.5z" fill="currentColor"/></svg>
        <span class="hm-play-label">${play.text || 'Play NHL 24'}</span>
      </button>
    </div>
  </header>`;
}

// The page bar: the active page's own dropdowns (main with L2, second with R2) and one Tools menu (Options)
// holding that page's more items, then Logs, About, Error log and Open backups folder.
export function PageBar({ tab, onAbout }) {
  const page = usePageMore(tab || '');
  const bar = usePageBar(tab || '');
  const drafts = useSlice('drafts');
  const terminal = useTerminal(tab);
  const tools = [
    ...page,
    ...(page.length ? [{ sep: true }] : []),
    ...(drafts && drafts.count ? [{ id: 'drafts', label: `Drafts (${drafts.count})`, run: () => call('drafts_open') }] : []),
    { id: 'terminal', label: terminalLabel(terminal), run: () => openTerminal(terminal) },
    { id: 'assistant', label: 'Assistant setup', run: () => call('assistant_open') },
    { id: 'logs', label: 'Logs', run: () => call('logs_open') },
    { id: 'about', label: 'About', run: onAbout },
    { id: 'errlog', label: 'Error log', run: () => call('open_error_log') },
    { id: 'backups', label: 'Open backups folder', run: () => call('open_path', 'backups') },
  ];
  return html`<div class="pagebar" id="pagebar" data-pad-group="bar">
    ${bar && bar.lead}
    ${bar && bar.main}
    ${bar && bar.second}
    <${Dropdown} key=${`tools-${tab || ''}`} which="tools" glyph="OPTIONS" label="Tools" items=${tools}/>
  </div>`;
}

// The bottom tab shelf: the eight pages in order, active one a solid teal block, L1 / R1 at the ends.
export function TabShelf({ tabs, tab, onTab }) {
  return html`<nav class="tabshelf" aria-label="Pages" data-pad-group="shelf">
    <${Glyph} k="L1" className="shelf-glyph shelf-l1"/>
    <div class="shelflist" role="tablist">
      ${tabs.map((t, k) => html`<button type="button" key=${t.id} role="tab" aria-selected=${t.id === tab}
          class=${cls('shelf-tab', t.id === tab && 'on', `tab-${t.id}`)} title=${`${t.label} (Ctrl+${k + 1})`}
          onClick=${() => onTab(t.id)}>${t.label}</button>`)}
    </div>
    <${Glyph} k="R1" className="shelf-glyph shelf-r1"/>
  </nav>`;
}

// the app's own update, details ...
export function AboutWindow({ meta, onClose }) {
  const u = useSlice('appupdate');
  return html`<${Modal} title="About" wide onClose=${onClose}
    buttons=${html`<${Button} kind="pick" big onClick=${onClose}>Close<//>`}>
    <p><b>${meta.app_name} ${meta.version}</b></p>
    ${u && html`<div class="about-update">
      <div class="main"><b>App updates</b>
        <div class="sub" role="status">${u.text}${u.checked && u.latest && !u.newer ? ` Checked ${u.checked}.` : ''}</div>
        <div class="sub faint">Only ${meta.app_name} is replaced: builds, the game, saves, rosters and settings are not touched.</div>
      </div>
      <div class="about-update-buttons">
        <${Button} small disabled=${u.busy || !u.can_check} onClick=${() => call('appupdate_check')}>${u.checked ? 'Check again' : 'Check for updates'}<//>
        ${u.can_install && html`<${Button} small kind="primary" disabled=${u.busy} onClick=${() => call('appupdate_install')}
          title="Downloads the newer app from its GitHub repository, then the app closes and starts it again">Update to ${u.latest}<//>`}
        ${u.can_cancel && html`<${Button} small onClick=${() => call('appupdate_cancel')}>Cancel<//>`}
      </div>
    </div>`}
    <div class="about-list">${(meta.credits || []).map((c) => html`<div key=${c.id} class="about-row">
      <div class="main"><b>${c.name}</b> <span class="chip">${c.licence}</span><div class="sub">${c.text}</div></div>
      ${c.url && html`<${Button} small onClick=${() => call('open_link', c.id)} title=${c.url}>Open page<//>`}</div>`)}</div>
    <p class="sub">${meta.note}</p>
  <//>`;
}

// The footer: progress, the status (its own slice, pushed first: it never waits for the others), the keys.
// status: {text, tone, busy, progress: 0..1 | < 0 (running, no end known) | null, amount: a short count beside the %, or
// none}; tip: shown when the status is empty; enter: what Enter does on this tab, or null
export function HelpBar({ status, tip, enter, detailsOpen, onDetails, onEnter, onStep, onShare, onPlay }) {
  const [info, setInfo] = useState(false);       // the focus is on a setting with a note: Options opens it
  useEffect(() => {
    const look = () => setInfo(!!infoRow(document));
    document.addEventListener('focusin', look);
    document.addEventListener('focusout', look);
    return () => { document.removeEventListener('focusin', look); document.removeEventListener('focusout', look); };
  }, []);
  const s = status || {};
  const p = s.progress;
  const has = p != null;
  const indeterminate = has && p < 0;
  const value = has && !indeterminate ? p : 0;
  const text = s.text || tip || '';
  return html`<footer class="helpbar" data-pad-group="help">
    ${(s.busy || (has && value < 1)) && html`<${ProgressBar} value=${value} active=${!!s.busy && !indeterminate} indeterminate=${indeterminate}/>`}
    ${(s.busy || (has && value < 1)) && html`<span class="pct">${has && !indeterminate ? Math.round(value * 100) + '%' : ''}</span>`}
    ${!s.busy && s.tone === 'good' && html`<span class="done-dot" aria-hidden="true"></span>`}
    ${s.amount && html`<span class="amount">[${s.amount}]</span>`}
    <span class=${cls('status', s.text ? s.tone : 'tip')} title=${text}>${text}</span>
    <span class="keys">
      <span class="key key-step" title="Ctrl+Page Up / Ctrl+Page Down"><${Glyph} k="L1" title="Previous page" onClick=${() => onStep && onStep(-1)}/><${Glyph} k="R1" title="Next page" onClick=${() => onStep && onStep(1)}/>Tabs</span>
      <span class="key key-static" title="Select"><${Glyph} k="CROSS" round/>Select</span>
      <span class="key key-static" title="Back"><${Glyph} k="CIRCLE" round/>Back</span>
      ${info && html`<span class="key key-static" title="Info"><${Glyph} k="OPTIONS"/>Info</span>`}
      ${enter && html`<span class="key" title="Enter" onClick=${onEnter}><${Glyph} k="Enter"/>${enter}</span>`}
      ${detailsOpen && html`<span class="key" title="Esc" onClick=${onDetails}><${Glyph} k="CIRCLE" round/>Back</span>`}
      <span class="key" title="D" onClick=${onDetails}><${Glyph} k="D"/>${detailsOpen ? 'Hide details' : 'Details'}</span>
      <span class="key key-share" title="Check for a newer version of Overtime" onClick=${onShare}><${Glyph} k="SHARE"/><span class="key-word">Check for updates</span></span>
      <span class="key key-play" title="Start NHL 24" onClick=${onPlay}><${Glyph} k="L3R3"/>Play</span>
    </span>
  </footer>`;
}

// everything the program said (the log), over the bottom of the window
export function Details({ open, onClose }) {
  const lines = useLog();
  const box = useRef(null);
  const follow = useRef(true);
  useEffect(() => {
    const el = box.current;
    if (el && open && follow.current) el.scrollTop = el.scrollHeight;
  }, [lines, open]);
  return html`<div class=${cls('details', open && 'open')} aria-hidden=${!open} data-pad-group="details">
    <div class="d-head">Details<span class="sp"></span>
      <${Button} small onClick=${() => call('open_error_log')}>Error log<//>
      <${Button} small onClick=${onClose}>Close<//></div>
    <pre ref=${box} onScroll=${(e) => { const el = e.target; follow.current = el.scrollTop + el.clientHeight >= el.scrollHeight - 8; }}
      >${lines.join('\n')}</pre>
  </div>`;
}

// a question from Python (Delete, unsaved edits, Go over edits...): {id, title, lines, buttons: [{label, answer, style}]}
// style: primary (the white pick) | danger | plain. Escape answers the plain Go back / Cancel (a question can hold
// another plain button), else the first plain one
export function Question({ dialog, onAnswer }) {
  if (!dialog) return null;
  const plain = dialog.buttons.filter((b) => b.style === 'plain');
  const cancel = plain.find((b) => b.answer === 'back' || b.answer === 'cancel') || plain[0]
    || (dialog.buttons.length === 1 ? dialog.buttons[0] : null);
  const kinds = { primary: 'pick', danger: 'danger', plain: 'ghost' };
  const order = { plain: 0, primary: 1, danger: 1 };
  const shown = dialog.buttons.map((b, k) => ({ b, k }))
    .sort((a, c) => (order[a.b.style] ?? 0) - (order[c.b.style] ?? 0) || a.k - c.k).map((x) => x.b);
  return html`<${Modal} title=${dialog.title} tone=${dialog.tone} onClose=${cancel ? () => onAnswer(dialog.id, cancel.answer) : null}
    buttons=${shown.map((b, k) => html`<${Button} key=${k} kind=${kinds[b.style] || 'ghost'} big
      onClick=${() => onAnswer(dialog.id, b.answer)}>${b.label}<//>`)}>
    ${dialog.lines.map((line, k) => html`<p key=${k}>${line}</p>`)}
  <//>`;
}

// short notes that go away by themselves (Python: ctl.toast). {text, tone}
const TOAST_MS = 5000;
export function Toasts() {
  const [list, setList] = useState([]);
  useEffect(() => {
    let next = 0;
    const add = (t) => {
      const id = next++;
      setList((l) => [...l.slice(-3), { ...t, id }]);
      setTimeout(() => setList((l) => l.filter((x) => x.id !== id)), TOAST_MS);
    };
    onEvent('toast', add);
    const local = (e) => { if (e.detail && e.detail.text) add(e.detail); };
    window.addEventListener('ot-toast', local);
    return () => window.removeEventListener('ot-toast', local);
  }, []);
  return html`<div class="toasts" role="status">${list.map((t) => html`<div key=${t.id} class=${cls('toast', t.tone)}>${t.text}</div>`)}</div>`;
}
