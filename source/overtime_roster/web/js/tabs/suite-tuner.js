// The Tuner: the game's own gameplay settings, one page of rows at a time (suite_tuner_list). suite.js loads this file when
// the page is first opened. Nothing is written into the build before Apply.
import { html, cls, useState, useRef, useEffect } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { echo } from '../echo.js';
import { Card, Button, Empty, TextField, Toggle, Why } from '../ui.js';
import { AskAI } from '../askai.js';

const num = (n) => Number(n || 0).toLocaleString('en-US');
const many = (n) => `${num(n)} ${n === 1 ? 'change' : 'changes'}`;
const SEND = 200;       // ms a slider rests before its value is sent
let memory = { presets: null, text: '', group: 'known', changed: false };     // the choice stays while the app is open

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

function Row({ row, onSet, selected, onPick }) {
  const named = row.words !== row.name;
  const own = row.kind === 'bool' ? (row.game ? 'on' : 'off') : String(row.game);
  return html`<div class=${cls('cm-tunerow', row.changed && 'on', selected && 'sel')} onFocus=${() => onPick(row.key)}
      onMouseDown=${() => onPick(row.key)}>
    <div class="cm-tunename">
      <b>${row.words}</b>
      ${named && html`<i title=${row.name}>${row.name}</i>`}
      ${row.waiting && html`<i class="wait">not applied yet</i>`}
    </div>
    <span class="cm-tunegame" title=${`Game value: ${own}`}>${own}</span>
    <div class="cm-tunecontrol">
      ${row.kind === 'bool'
        ? html`<${Toggle} on=${!!row.value} label=${row.words} onChange=${(on) => onSet(row.key, on)}/>`
        : html`<${Slider} row=${row} onSet=${onSet}/><${NumberBox} row=${row} onSet=${onSet}/>`}
    </div>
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

// Small groups of settings that others played with. One click puts a group into the changes, another takes it out.
function Presets({ list, busy, onPick }) {
  const [open, setOpen] = useState(memory.presets === null ? window.innerHeight >= 850 : memory.presets);     // folded in a low window
  const on = list.filter((p) => p.on).length;
  memory.presets = open;
  return html`<div class="cm-presets">
    <button type="button" class="cm-presethead" aria-expanded=${open} onClick=${() => setOpen(!open)}><b>${open ? '▾' : '▸'} Presets</b>
      <i>${on ? `${on} of ${list.length} on` : 'groups of settings that others have played with'}</i></button>
    ${open && html`<div class="cm-presetlist" data-pad-list="presets">${list.map((p) => html`<div key=${p.id} class=${cls('cm-preset', p.on && 'on')}>
      <div><b>${p.name}</b><i>${p.about}</i><i class="by">From ${p.by} · ${p.count} ${p.count === 1 ? 'setting' : 'settings'}${p.left ? `, ${p.left} not in this game` : ''}${p.part ? ` · ${p.part} on` : ''}</i></div>
      ${p.part > 0 && html`<${Button} small disabled=${busy} onClick=${() => onPick(p.id, false)} title="Takes this preset's settings off the page">Take out<//>`}
      <${Toggle} on=${p.on} label=${p.name} disabled=${busy || !p.count} onChange=${(v) => onPick(p.id, v)}/>
    </div>`)}</div>`}
  </div>`;
}

function Settings({ u, busy }) {
  const [filt, setFilt] = useState({ ...memory, offset: 0 });
  const [res, setRes] = useState(null);
  const [failed, setFailed] = useState(false);
  const [sel, setSel] = useState('');
  const [typing, setTyping] = useState(null);     // {what: 'save' | 'load'}: no Windows picker here, so the path is typed
  const path = useRef('');
  const seq = useRef(0);
  const list = useRef(null);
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
    if (r && r.type) { path.current = ''; setTyping({ what }); } else if (r && !r.error) setTyping(null);
  });
  const usePath = () => { if (path.current.trim()) file(typing.what, path.current.trim()); };

  const rows = (res && res.rows) || [];
  const groups = (res && res.groups) || [];
  const end = res ? Math.min(res.total, res.offset + rows.length) : 0;
  const plainOnly = filt.group === 'known';
  const picked = rows.find((r) => r.key === sel) || rows[0] || null;
  const group = (id, label, count) => html`<button key=${id || 'all'} type="button" class=${cls('cm-team', filt.group === id && 'on')}
    aria-pressed=${filt.group === id} onClick=${() => change({ group: id })}><span>${label}</span><i>${num(count)}</i></button>`;

  return html`<${Card} title="Tuner" aside=${html`${`${num(res ? res.all : u.total)} settings · game ${u.version}`}<${AskAI} kind="tune"
      label="Help me tune" title="Opens the TallCedar terminal with your changes in its line. You read it there and press Enter to send it."/>`}>
    <div class="card-body cm-tunebody">
      <div class="cm-note">Press Apply, then start the game. Your game files are never changed. Some settings are the game makers' own test switches: if the game acts up, press Reset all.</div>
      ${u.stale && html`<div class="cm-problem" role="status">${u.stale}</div>`}
      ${u.presets && html`<${Presets} list=${u.presets} busy=${busy} onPick=${(id, on) => settled().then(() => call('suite_tuner_preset', id, on))}/>`}
      <div class="cm-findrow">
        <${Search} text=${filt.text} onText=${(text) => change({ text })}/>
        <${Toggle} on=${filt.changed} onChange=${(changed) => change({ changed })} label="Changed only">Changed only<//>
        <${Button} small kind="ghost" onClick=${() => change({ group: plainOnly ? '' : 'known' })}>${plainOnly ? 'All settings' : 'Plain names'}<//>
      </div>
      <div class=${cls('cm-tunesplit', plainOnly && 'plain')}>
        ${!plainOnly && html`<div class="cm-teamlist" role="group" aria-label="Groups" data-pad-list="groups">
          ${group('', 'All', res ? res.all : 0)}
          ${groups.map((g) => (g.count > 0 || g.id === filt.group) && group(g.id, g.label, g.count))}
        </div>`}
        <div class="cm-tunelist" data-pad-list="tuner" ref=${list}>
          ${failed && html`<${Empty} small>The settings could not be listed. <${Button} small onClick=${ask}>Try again<//><//>`}
          ${rows.map((row) => html`<${Row} key=${row.key} row=${row} onSet=${set} selected=${picked && picked.key === row.key} onPick=${setSel}/>`)}
          ${res && !failed && rows.length === 0 && html`<${Empty} small>${filt.changed && !u.changed ? 'Nothing is changed yet.' : 'No setting fits.'}
            ${filt.group && res.all > 0 && html` <${Button} small onClick=${() => change({ group: '' })}>Look in all groups (${num(res.all)})<//>`}<//>`}
        </div>
        <aside class="cm-tunedetail" aria-label="Setting details">
          <div class="field-label">Setting</div>
          ${picked ? html`<b>${picked.words}</b>
            <div class="cm-note">${picked.about || 'No description.'}</div>
            <dl class="cm-tunefacts">
              <div><dt>Game</dt><dd>${picked.kind === 'bool' ? (picked.game ? 'on' : 'off') : picked.game}</dd></div>
              <div><dt>Yours</dt><dd class=${cls(picked.changed && 'changed')}>${picked.kind === 'bool' ? (picked.value ? 'on' : 'off') : picked.value}</dd></div>
              ${picked.kind !== 'bool' && html`<div><dt>Range</dt><dd>${picked.lo} to ${picked.hi}</dd></div>`}
              <div><dt>Name</dt><dd><code>${picked.name}</code></dd></div>
            </dl>
            <div class="cm-buttons">
              <${Button} small disabled=${!picked.changed || busy} onClick=${() => reset(picked.key)}
                title=${`Back to the game's own value: ${picked.game}`}>Reset<//>
            </div>` : html`<div class="cm-note">Pick a setting to see what it does, its range and its code name.</div>`}
        </aside>
      </div>
      ${res && res.total > res.limit && html`<div class="cm-tunepages">
        <${Button} small disabled=${res.offset === 0} onClick=${() => change({ offset: res.offset - res.limit })}>Previous<//>
        <span class="cm-note" role="status">${num(res.offset + 1)} to ${num(end)} of ${num(res.total)}</span>
        <${Button} small disabled=${end >= res.total} onClick=${() => change({ offset: res.offset + res.limit })}>Next<//>
      </div>`}
      ${typing && html`<div class="cm-typed">
        <${TextField} value="" placeholder=${typing.what === 'save' ? 'Full path to a folder' : 'Full path to a tuning file (.json)'} delay=${0}
          ariaLabel=${typing.what === 'save' ? 'Full path to a folder' : 'Full path to a tuning file'}
          onChange=${(t) => { path.current = t; }} onEnter=${usePath}/>
        <${Button} small onClick=${usePath}>Use this path<//>
        <${Button} small onClick=${() => setTyping(null)}>Close<//>
      </div>`}
    </div>
    <div class="card-foot cm-buttons cm-tunefoot">
      <span class="cm-note" role="status">${!u.changed && !u.pending ? "Every setting is the game's own."
        : `${many(u.changed)}${u.pending ? ', not applied yet' : ', applied'}`}</span>
      <${Button} disabled=${busy} onClick=${() => file('load')} title="Loads a tuning file that you or another player saved">Load…<//>
      <${Button} disabled=${busy || !u.changed} onClick=${() => settled().then(() => file('save'))}
        title="Saves your changes as a small file to share: names and values only">Save…<//>
      <${Button} disabled=${busy || !u.can_reset} onClick=${() => call('suite_tuner_reset_all')}>Reset all${u.changed ? ` (${num(u.changed)})` : ''}<//>
      <${Button} kind="primary" data-pad-square disabled=${busy || !u.can_apply} onClick=${() => settled().then(() => call('suite_tuner_apply'))}>Apply${u.changed ? ` (${num(u.changed)})` : ''}<//>
    </div>
  <//>`;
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
  return html`<div class="cm-tuner" data-pad-group="tuner">
    ${u.state === 'refused' && html`<${Why} text=${u.text}/>`}
    ${(unread || u.state === 'reading') && html`<${Why} busy=${true} text=${unread && busy ? 'Waiting for the other step to finish...' : "Reading the game's settings..."}/>`}
    ${u.state === 'ready' && html`<${Settings} u=${u} busy=${busy}/>`}
  </div>`;
}
