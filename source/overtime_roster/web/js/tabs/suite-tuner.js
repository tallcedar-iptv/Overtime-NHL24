// The Tuner: the game's own gameplay settings in one column, one page of rows at a time (suite_tuner_list). Presets are
// folded, only the highlighted preset and setting show their text, the groups are on R2 and Load, Save, Reset all are in
// Tools. suite.js loads this file when the page is first opened. Nothing is written into the build before Apply.
import { html, cls, useState, useRef, useEffect } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { echo } from '../echo.js';
import { Button, Dropdown, Empty, Fold, SwitchRow, Toggle, Why } from '../ui.js';
import { PathAsk, useSuiteBar } from './suite-picture.js';
import { AskAI } from '../askai.js';

const num = (n) => Number(n || 0).toLocaleString('en-US');
const many = (n) => `${num(n)} ${n === 1 ? 'change' : 'changes'}`;
const SEND = 200;       // ms a slider rests before its value is sent
let memory = { presets: false, text: '', group: 'known', changed: false };     // the choice stays while the app is open

// The slider's step: a hundredth of the range, rounded to 1, 0.1, 0.01...
export function stepOf(row) {
  const step = 10 ** Math.floor(Math.log10((row.hi - row.lo) / 100) + 1e-9);
  return row.kind === 'int' ? Math.max(1, step) : step;
}

function Slider({ row, onSet }) {
  const [held, setHeld] = useState(null);       // where the player's hand is; null: the setting's value
  const timer = useRef(null);
  const latest = useRef(null);
  const send = () => {
    clearTimeout(timer.current);
    const v = latest.current;
    if (v === null) return;
    latest.current = null;
    onSet(row.key, v).then(() => { if (latest.current === null) setHeld(null); });
  };
  const unmount = useRef(null);
  unmount.current = send;
  useEffect(() => () => unmount.current(), []);
  const step = stepOf(row);
  const digits = Math.max(0, Math.round(-Math.log10(step)));
  return html`<input type="range" aria-label=${row.words} min=${row.lo} max=${row.hi} step=${step} value=${held === null ? row.value : held}
    onInput=${(e) => {
      const v = Math.min(row.hi, Math.max(row.lo, Number(Number(e.target.value).toFixed(digits))));
      latest.current = v; setHeld(v); clearTimeout(timer.current); timer.current = setTimeout(send, SEND);
    }}/>`;
}

// What is typed is sent on Enter or when the box is left; until then no answer changes it.
function NumberBox({ row, onSet }) {
  const [text, setText] = useState(null);       // null: nothing typed
  const put = () => {
    if (text === null) return;
    if (text.trim() === '' || text.trim() === String(row.value)) { setText(null); return; }
    const sent = text;
    onSet(row.key, sent).then(() => setText((now) => (now === sent ? null : now)));
  };
  return html`<input class="field" inputmode="decimal" spellcheck="false" aria-label=${`${row.words}, a number`}
    value=${text === null ? String(row.value) : text} onInput=${(e) => setText(e.target.value)} onBlur=${put}
    onKeyDown=${(e) => {
      if (e.key === 'Enter') put();
      if (e.key === 'Escape' && text !== null) { e.stopPropagation(); setText(null); }
    }}/>`;
}

function Row({ row, onSet, onReset, busy, selected, onPick }) {
  const own = row.kind === 'bool' ? (row.game ? 'on' : 'off') : String(row.game);
  return html`<div class=${cls('cm-tunerow', row.changed && 'on', selected && 'sel')} onFocus=${() => onPick(row.key)}
      onMouseDown=${() => onPick(row.key)}>
    <div class="cm-tunename">
      <b>${row.words}</b>
      ${row.waiting && html`<i class="wait">not applied yet</i>`}
    </div>
    <div class="cm-tunecontrol">
      ${row.kind === 'bool'
        ? html`<${Toggle} on=${!!row.value} label=${row.words} onChange=${(on) => onSet(row.key, on)}/>`
        : html`<${Slider} row=${row} onSet=${onSet}/><span class="cm-tunevalue">${row.value}</span>`}
    </div>
    ${selected && html`<div class="cm-tunedetail" aria-label="Setting details">
      <div class="cm-note">${row.about || 'No description.'} ${row.kind !== 'bool' ? `Range ${row.lo} to ${row.hi}. ` : ''}<code title="Its name in the game">${row.name}</code></div>
      <div class="cm-inline">
        <span class="cm-note">Game ${own}</span>
        ${row.kind !== 'bool' && html`<${NumberBox} row=${row} onSet=${onSet}/>`}
        <${Button} small data-pad-square disabled=${!row.changed || busy} onClick=${() => onReset(row.key)}
          title=${`Back to the game's own value: ${own}`}>Reset<//>
      </div>
    </div>`}
  </div>`;
}

function Search({ text, onText }) {
  const [shown, setShown] = useState(text);
  const box = useRef(null);
  const tell = useRef(null);
  tell.current = onText;
  if (!box.current) box.current = echo({ text, show: setShown, send: (t) => tell.current(t), delay: 150 });
  useEffect(() => { box.current.python(text); }, [text]);
  useEffect(() => () => box.current.stop(), []);
  return html`<input class="field" data-pad-search value=${shown} placeholder="Search in your own words: stick reach, tired goalies..." spellcheck="false"
    aria-label="Search the settings" onInput=${(e) => box.current.type(e.target.value)}
    onKeyDown=${(e) => {
      if (e.key === 'Enter') box.current.flush();
      if (e.key === 'Escape' && shown) { e.stopPropagation(); box.current.type('', true); }
    }}/>`;
}

// Small groups of settings that others played with. A switch puts a group into the changes, or takes it out.
function Presets({ list, busy, onPick }) {
  const [open, setOpen] = useState(memory.presets);
  const [at, setAt] = useState('');
  const on = list.filter((p) => p.on).length;
  memory.presets = open;
  const hi = list.find((p) => p.id === at) || list[0];
  return html`<${Fold} label="Presets" aside=${`${on} of ${list.length} on`} open=${open} onToggle=${setOpen} className="cm-details">
    <div class="cm-presetlist" data-pad-list="presets">${list.map((p) => html`<div key=${p.id} class=${cls('cm-preset', p.on && 'on', hi.id === p.id && 'hi')}
        onFocus=${() => setAt(p.id)} onMouseEnter=${() => setAt(p.id)}>
      <${SwitchRow} label=${p.name} on=${p.on} disabled=${busy || !p.count} onChange=${(v) => onPick(p.id, v)}/>
      ${hi.id === p.id && html`<div class="cm-inline">
        <span class="cm-note">${p.about} From ${p.by} · ${p.count} ${p.count === 1 ? 'setting' : 'settings'}${p.left ? `, ${p.left} not in this game` : ''}${p.part ? ` · ${p.part} on` : ''}</span>
        ${p.part > 0 && html`<${Button} small disabled=${busy} onClick=${() => onPick(p.id, false)} title="Takes this preset's settings off the page">Take out<//>`}
      </div>`}
    </div>`)}</div>
  <//>`;
}

function Settings({ u, busy }) {
  const [filt, setFilt] = useState({ ...memory, offset: 0 });
  const [res, setRes] = useState(null);
  const [failed, setFailed] = useState(false);
  const [sel, setSel] = useState('');
  const [typing, setTyping] = useState(null);     // {what: 'save' | 'load'}: no Windows picker here, so the path is typed
  const seq = useRef(0);
  const list = useRef(null);
  const page = {};
  useSuiteBar(page);
  memory = { presets: memory.presets, text: filt.text, group: filt.group, changed: filt.changed };
  const sig = JSON.stringify(filt);

  const ask = () => {
    const n = ++seq.current;                      // only the newest question's answer is used
    call('suite_tuner_list', filt).then((r) => {
      if (n !== seq.current) return;
      setFailed(!r || !r.rows);
      if (r && r.rows) setRes({ ...r, sig });
    });
  };
  useEffect(ask, [sig, u.gen]);
  useEffect(() => { if (list.current) list.current.scrollTop = 0; }, [res && res.sig]);

  const change = (patch) => setFilt((old) => ({ ...old, offset: 0, ...patch }));
  const answer = (r) => {
    if (r && r.row) setRes((old) => old && { ...old, rows: old.rows.map((x) => (x.key === r.row.key ? r.row : x)) });
    return r;
  };
  const last = useRef(Promise.resolve());
  const set = (key, value) => (last.current = call('suite_tuner_set', key, value).then(answer));
  // A number just typed or a slider just moved is sent first: Apply and Save never leave it out.
  const settled = () => new Promise((go) => setTimeout(go, SEND + 50)).then(() => last.current);
  const reset = (key) => call('suite_tuner_reset', key).then(answer);
  const file = (what, typed) => call(`suite_tuner_${what}`, typed || '').then((r) => {
    if (r && r.type) setTyping({ what }); else if (r && !r.error) setTyping(null);
  });

  const rows = (res && res.rows) || [];
  const groups = (res && res.groups) || [];
  const end = res ? Math.min(res.total, res.offset + rows.length) : 0;
  const plainOnly = filt.group === 'known';
  const picked = rows.find((r) => r.key === sel) || rows[0] || null;
  const groupOptions = [{ value: '', label: `All (${num(res ? res.all : 0)})` },
    ...groups.filter((g) => g.count > 0 || g.id === filt.group).map((g) => ({ value: g.id, label: `${g.label} (${num(g.count)})` }))];

  if (!plainOnly) {
    page.second = html`<${Dropdown} which="second" glyph="R2" label="Group" value=${filt.group} options=${groupOptions}
      onChange=${(group) => change({ group })}/>`;
  }
  page.items = [
    { id: 'tu-load', label: 'Load…', disabled: busy, run: () => file('load') },
    { id: 'tu-save', label: 'Save…', disabled: busy || !u.changed, run: () => settled().then(() => file('save')) },
    { id: 'tu-reset', label: `Reset all${u.changed ? ` (${num(u.changed)})` : ''}`, disabled: busy || !u.can_reset, run: () => call('suite_tuner_reset_all') },
    { id: 'tu-all', label: plainOnly ? 'All settings' : 'Plain names', run: () => change({ group: plainOnly ? '' : 'known' }) },
    { id: 'tu-changed', switch: true, label: 'Changed only', on: filt.changed, run: (changed) => change({ changed }) },
  ];

  return html`<div class="cm-center">
    ${u.stale && html`<div class="cm-problem" role="status">${u.stale}</div>`}
    ${u.presets && html`<${Presets} list=${u.presets} busy=${busy} onPick=${(id, on) => settled().then(() => call('suite_tuner_preset', id, on))}/>`}
    <section class="card">
      <header class="card-head"><span class="title">Settings</span><span class="aside">${`${num(res ? res.all : u.total)} settings · game ${u.version}`}</span></header>
      <div class="card-body cm-body">
        <${Search} text=${filt.text} onText=${(text) => change({ text })}/>
        ${filt.changed && html`<div class="cm-inline"><span class="cm-note">Showing only what you changed.</span><${Button} small onClick=${() => change({ changed: false })}>Show all<//></div>`}
        <div class="cm-tunelist" data-pad-list="tuner" ref=${list}>
          ${failed && html`<${Empty} small>The settings could not be listed. <${Button} small onClick=${ask}>Try again<//><//>`}
          ${rows.map((row) => html`<${Row} key=${row.key} row=${row} onSet=${set} onReset=${reset} busy=${busy} selected=${picked && picked.key === row.key} onPick=${setSel}/>`)}
          ${res && !failed && rows.length === 0 && html`<${Empty} small>${filt.changed && !u.changed ? 'Nothing is changed yet.' : 'No setting fits.'}
            ${filt.group && res.all > 0 && html` <${Button} small onClick=${() => change({ group: '' })}>Look in all groups (${num(res.all)})<//>`}<//>`}
        </div>
        ${res && res.total > res.limit && html`<div class="cm-tunepages">
          <${Button} small disabled=${res.offset === 0} onClick=${() => change({ offset: res.offset - res.limit })}>Previous<//>
          <span class="cm-note" role="status">${num(res.offset + 1)} to ${num(end)} of ${num(res.total)}</span>
          <${Button} small disabled=${end >= res.total} onClick=${() => change({ offset: res.offset + res.limit })}>Next<//>
        </div>`}
      </div>
    </section>
    ${typing && html`<${PathAsk} label=${typing.what === 'save' ? 'Full path to a folder' : 'Full path to a tuning file (.json)'}
      onUse=${(path) => file(typing.what, path)} onClose=${() => setTyping(null)}/>`}
    <${Button} kind="primary" big className="cm-main" data-pad-square disabled=${busy || !u.can_apply} onClick=${() => settled().then(() => call('suite_tuner_apply'))}>Apply${u.changed ? ` (${num(u.changed)})` : ''}<//>
    <div class="cm-inline cm-under">
      <span class="cm-note" role="status">${!u.changed && !u.pending ? "Every setting is the game's own. Press Apply, then start the game."
        : `${many(u.changed)}${u.pending ? ', not applied yet' : ', applied'}. Your game files are never changed.`}</span>
      <${AskAI} kind="tune" label="Help me tune" title="Opens the TallCedar terminal with your changes in its line. You read it there and press Enter to send it."/>
    </div>
  </div>`;
}

export default function TunerPage({ active, busy }) {
  const u = useSlice('suite_tuner') || { state: 'unread' };
  const unread = u.state === 'unread';
  // On every visit the build is looked at again; the settings are read once for each game file. Another job goes first.
  useEffect(() => { if (active && !unread) call('suite_tuner_open'); }, [active]);
  useEffect(() => {
    if (!active || !unread || busy) return undefined;
    call('suite_tuner_open');
    const again = setInterval(() => call('suite_tuner_open'), 1500);
    return () => clearInterval(again);
  }, [active, unread, busy]);
  return html`<div class="cm-view cm-tuner" data-pad-group="tuner">
    ${u.state === 'refused' && html`<${Why} text=${u.text}/>`}
    ${(unread || u.state === 'reading') && html`<${Why} busy=${true} text=${unread && busy ? 'Waiting for the other step to finish...' : "Reading the game's settings..."}/>`}
    ${u.state === 'ready' && html`<${Settings} u=${u} busy=${busy}/>`}
  </div>`;
}
