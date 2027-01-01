// The window: the slim top status strip, the stage, the bottom tab shelf and help line. Each tab is its own module
// (js/tabs/<id>.js, loaded at start, drawn the first time it shows), so one tab's error never stops the others.
// docs/CONTRACT.md "A tab's page".
import { html, useState, useEffect, useRef, cls } from './lib.js';
import { useSlice, useMeta, onEvent } from './store.js';
import { connect, call } from './bridge.js';
import { Backdrop, TopStrip, PageBar, TabShelf, HelpBar, Details, Question, Toasts, AboutWindow,
  readAppColour, setAppColour, playGame, checkUpdates } from './shell.js';
import { Rail } from './rail.js';
import { SaveBar, EditsWindow, saveRoster, cardDraft } from './savebar.js';
import { LogsWindow } from './logs.js';
import { DraftsWindow } from './drafts.js';
import { NewJerseyWindow } from './newjersey.js';
import { AssistantWindow } from './assistant.js';
import { installPad, toggleInfo } from './pad.js';

// Python moves to a tab itself (ctl.goto): the event 'goto' (tab id)
const goto = { pick: null };
onEvent('goto', (id) => goto.pick && goto.pick(id));

const R = window.React;
const params = new URLSearchParams(location.search);
// the app colour from storage (bad or missing is Purple) goes on body[data-c] before the first draw
setAppColour(readAppColour(), false);

export const TABS = [
  { id: 'home', label: 'Home' },
  { id: 'setup', label: 'Settings' },
  { id: 'patch', label: 'Patch' },
  { id: 'roster', label: 'Roster', team: true },
  { id: 'lines', label: 'Lines', team: true },
  { id: 'strategy', label: 'Strategy', team: true },
  { id: 'mods', label: 'Mods' },
  { id: 'suite', label: 'Suite' },
];
const IDS = TABS.map((t) => t.id);
const TEAM = new Set(TABS.filter((t) => t.team).map((t) => t.id));
const SHORT = 720;                 // window lines under which the compact layout is used

// every tab module, imported once: {id: {mod} | {error}}
const loading = Promise.all(IDS.map((id) => import(`./tabs/${id}.js`)
  .then((mod) => [id, { mod }])
  .catch((error) => { console.error(`tab ${id} did not load:`, error); return [id, { error }]; })))
  .then((pairs) => Object.fromEntries(pairs));

// a tab that throws while drawing shows its error instead of taking the window down
class Boundary extends R.Component {
  constructor(props) { super(props); this.state = { error: null }; }
  static getDerivedStateFromError(error) { return { error }; }
  componentDidCatch(error) { console.error(`${this.props.name}:`, error); }
  render() {
    if (this.state.error) return html`<pre class="tab-error">${this.props.name} stopped: ${String(this.state.error && this.state.error.stack || this.state.error)}</pre>`;
    return this.props.children;
  }
}

function TabPane({ id, entry, active, go }) {
  if (!entry) return null;
  if (entry.error) return html`<pre class="tab-error">The ${id} tab did not load: ${String(entry.error && entry.error.message || entry.error)}</pre>`;
  const Tab = entry.mod.default;
  return Tab ? html`<${Boundary} name=${id}><${Tab} active=${active} go=${go}/><//>` : null;
}

function useShort() {
  const [short, setShort] = useState(window.innerHeight < SHORT);
  useEffect(() => {
    const check = () => setShort(window.innerHeight < SHORT);
    window.addEventListener('resize', check);
    return () => window.removeEventListener('resize', check);
  }, []);
  return short;
}

const typingIn = (el) => el && (el.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(el.tagName));
// controls on the page in front of the user: not disabled and not inside a hidden pane (an old tab stays mounted)
const onPage = (el) => !!el && !el.disabled && el.getAttribute('aria-disabled') !== 'true'
  && !(el.closest && el.closest('[hidden], [aria-hidden="true"]'))
  && (typeof el.getClientRects !== 'function' || el.getClientRects().length > 0);
const findOnPage = (sel) => Array.from(document.querySelectorAll(sel)).find(onPage);

function App() {
  const meta = useMeta();
  const app = useSlice('app');
  const status = useSlice('status');
  const rail = useSlice('rail');
  const save = useSlice('save');
  const franchise = useSlice('franchise');
  const question = useSlice('question');
  const short = useShort();
  const asked = params.get('tab');
  const [tab, setTab] = useState(IDS.includes(asked) ? asked : null);
  const own = useSlice(tab || 'app');
  const [seen, setSeen] = useState(() => new Set(tab ? [tab] : []));
  const [dir, setDir] = useState('');
  const [mods, setMods] = useState({});
  const [details, setDetails] = useState(params.get('details') === '1');
  const [about, setAbout] = useState(false);
  const state = useRef({});
  const padRef = useRef(null);
  const history = useRef([]);

  useEffect(() => { loading.then(setMods); }, []);
  useEffect(() => { if (!tab && app && app.start) pickTab(app.start); }, [app && app.start]);
  useEffect(() => { if (tab) call('tab', tab); }, [tab]);

  goto.pick = pickTab;
  function pickTab(id, keep = true) {
    if (!IDS.includes(id) || id === state.current.tab) return;
    if (keep && state.current.tab) history.current.push(state.current.tab);
    const from = IDS.indexOf(state.current.tab), to = IDS.indexOf(id);
    setDir(from < 0 ? '' : to > from ? 'from-right' : 'from-left');
    setTab(id);
    setSeen((s) => (s.has(id) ? s : new Set([...s, id])));
  }
  const stepTab = (d) => {
    const now = state.current.tab || tab;
    pickTab(IDS[(IDS.indexOf(now) + d + IDS.length) % IDS.length]);
  };
  const back = () => {
    if (state.current.details) { setDetails(false); return; }
    const prev = history.current.pop();
    pickTab(prev && prev !== state.current.tab ? prev : 'home', false);
  };

  const mod = tab && mods[tab] && mods[tab].mod;
  // what Enter does on this tab, with its word on the footer: {label, run} from the module's `enter(slice)`, or null
  const act = mod && mod.enter && own && !(status && status.busy) ? mod.enter(own) : null;
  // the right stick changes the page's subpage: Roster/Franchise, Suite's ten pages
  const subStep = mod && mod.subStep ? (d) => mod.subStep(d) : null;
  // Ctrl+S does what the Save button does: only while it is on (or the Roster card has typed values to apply)
  const canSave = !!(save && save.button && save.button.enabled && !save.busy);
  const play = () => playGame(app && app.play);
  state.current = { tab, act, details, canSave, stepTab, back, subStep, play,
    running: !!(app && app.play && app.play.running), busy: !!(status && status.busy) };

  useEffect(() => {
    const key = (e) => {
      const { tab: now, act: enter } = state.current;
      const typing = typingIn(e.target);
      const dialog = document.querySelector('.modal-back');
      const shownMod = mods[now] && mods[now].mod;
      if (e.key === 'F5' || (e.ctrlKey && e.key.toLowerCase() === 'r')) { e.preventDefault(); return; }
      if (dialog) return;                                       // a dialog keeps its own keys (Escape closes it)
      if (shownMod && shownMod.onKey && shownMod.onKey(e)) { e.preventDefault(); return; }
      const step = (d) => pickTab(IDS[(IDS.indexOf(now) + d + IDS.length) % IDS.length]);
      if (e.ctrlKey && (e.key === 'PageUp' || e.key === 'PageDown')) { e.preventDefault(); step(e.key === 'PageUp' ? -1 : 1); return; }
      if (e.ctrlKey && !e.altKey && /^[1-9]$/.test(e.key)) { e.preventDefault(); pickTab(IDS[Number(e.key) - 1]); return; }
      if (e.ctrlKey && e.key.toLowerCase() === 's') {
        e.preventDefault();
        if (TEAM.has(now) && (state.current.canSave || cardDraft.current)) saveRoster();
        return;
      }
      if (e.altKey && (e.key === 'ArrowUp' || e.key === 'ArrowDown') && TEAM.has(now)) {
        e.preventDefault(); call('rail_step', e.key === 'ArrowUp' ? -1 : 1); return;
      }
      if (e.key === 'Escape' && state.current.details) { setDetails(false); return; }
      if (typing || e.ctrlKey || e.altKey || e.metaKey) return;
      const k = e.key.toLowerCase();
      if (k === 'd') { setDetails((v) => !v); return; }
      if (k === 'q' || k === 'e') { step(k === 'q' ? -1 : 1); return; }
      // the mockup's keyboard mirror: Z L2, C R2, O Options, S Square, T Triangle, , / . subpages
      const openDrop = (which) => { const b = findOnPage(`[data-drop="${which}"] .dd-btn`); if (b) b.click(); };
      if (k === 'z') { openDrop('main'); return; }
      if (k === 'c') { openDrop('second'); return; }
      if (k === 'o') { if (!toggleInfo(window)) openDrop('tools'); return; }
      if (k === 's') {
        const sq = findOnPage('[data-pad-square]');
        if (sq) sq.click();
        return;
      }
      if (k === 't') {
        const find = findOnPage('[data-pad-search]');
        if (find) find.focus();
        return;
      }
      if (e.key === ',' || e.key === '.') {
        if (state.current.subStep) state.current.subStep(e.key === ',' ? -1 : 1);
        return;
      }
      if (e.key === 'Enter' && enter && !(e.target.closest && e.target.closest('button, a, [role=option], [tabindex]'))) {
        e.preventDefault(); enter.run();
      }
    };
    const menu = (e) => { if (!typingIn(e.target)) e.preventDefault(); };
    window.addEventListener('keydown', key);
    window.addEventListener('contextmenu', menu);
    return () => { window.removeEventListener('keydown', key); window.removeEventListener('contextmenu', menu); };
  }, [mods]);

  const ready = !!(app && app.play);
  useEffect(() => {
    if (!ready) return undefined;
    const pad = installPad({
      getRunning: () => !!state.current.running,
      getBusy: () => !!state.current.busy,
      getTab: () => state.current.tab || '',
      onTab: (d) => state.current.stepTab && state.current.stepTab(d),
      onBack: () => state.current.back && state.current.back(),
      onSub: (d) => state.current.subStep && state.current.subStep(d),
      onShare: checkUpdates,
      onPlay: () => state.current.play && state.current.play(),
      onKind: (kind) => { document.documentElement.dataset.padKind = kind === 'xbox' ? 'xbox' : 'ps'; },
    });
    padRef.current = pad;
    pad.start();
    return () => { pad.destroy(); padRef.current = null; };
  }, [ready]);
  useEffect(() => { if (padRef.current) padRef.current.setRunning(!!(app && app.play && app.play.running)); },
    [app && app.play && app.play.running]);
  useEffect(() => {
    if (!tab || !padRef.current) return;
    if (document.documentElement.classList.contains('input-pad') || document.documentElement.classList.contains('input-key')) padRef.current.focusPage();
  }, [tab]);

  const tip = (own && own.tip) || (mod && mod.tip);   // a tab's slice may say a tip for its state
  const teamTab = TEAM.has(tab);

  return html`<div id="app" class=${cls('app', short && 'compact', params.has('still') && 'still')}>
    <${Backdrop} running=${!!(app && app.play && app.play.running)}/>
    <${TopStrip} meta=${meta} go=${pickTab} tab=${tab}/>
    <${PageBar} tab=${tab} onAbout=${() => setAbout(true)}/>
    <main class="stage" data-pad-group="stage">
      ${TABS.filter((t) => !t.team && seen.has(t.id)).map((t) => html`<section key=${t.id}
          class=${cls('pane', `tab-${t.id}`, 'enter')} hidden=${tab !== t.id}>
        <${TabPane} id=${t.id} entry=${mods[t.id]} active=${tab === t.id} go=${pickTab}/>
      </section>`)}
      <section class=${cls('pane', 'teamstage', tab === 'roster' && franchise && franchise.view === 'franchise' && 'fr-mode',
          (tab === 'lines' || tab === 'strategy'
            || (tab === 'roster' && !(franchise && franchise.view === 'franchise'))) && 'rail-off')} hidden=${!teamTab}>
        <${Rail} s=${rail}/>
        <div class="tpanes">
          ${TABS.filter((t) => t.team && seen.has(t.id)).map((t) => html`<div key=${t.id}
              class=${cls('tpane', `tab-${t.id}`, tab === t.id && dir)} hidden=${tab !== t.id}>
            <${TabPane} id=${t.id} entry=${mods[t.id]} active=${tab === t.id} go=${pickTab}/>
          </div>`)}
        </div>
        <${SaveBar} s=${save}/>
      </section>
    </main>
    <div class="bottomshelf">
      <${TabShelf} tabs=${TABS} tab=${tab} onTab=${pickTab}/>
      <${HelpBar} status=${status} tip=${tip} enter=${act && act.label} detailsOpen=${details}
        onDetails=${() => setDetails((v) => !v)} onEnter=${() => act && act.run()} onStep=${stepTab}
        onShare=${checkUpdates} onPlay=${play}/>
    </div>
    <${Details} open=${details} onClose=${() => setDetails(false)}/>
    ${IDS.map((id) => mods[id] && mods[id].mod && mods[id].mod.Modals
      && html`<${Boundary} key=${id} name=${id}><${mods[id].mod.Modals}/><//>`)}
    <${EditsWindow}/>
    <${LogsWindow}/>
    <${Boundary} name="Drafts"><${DraftsWindow}/><//>
    <${Boundary} name="New jersey"><${NewJerseyWindow}/><//>
    <${Boundary} name="Assistant"><${AssistantWindow}/><//>
    ${about && html`<${AboutWindow} meta=${meta} onClose=${() => setAbout(false)}/>`}
    <${Question} dialog=${question} onAnswer=${(id, answer) => call('answer', id, answer)}/>
    <${Toasts}/>
  </div>`;
}

window.ReactDOM.createRoot(document.getElementById('root')).render(html`<${App}/>`);
connect().then(() => setTimeout(() => window.__otOk && window.__otOk(), 0),
  (err) => window.__otFail && window.__otFail(`The app did not answer: ${err && err.message || err}`));
