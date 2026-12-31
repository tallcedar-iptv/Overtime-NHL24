// The Drafts window (Python: app/drafts_ctl.py): what an AI helper suggested, looked through before anything is used.
// drafts: {open, count, list: [{id, kind, title, by, why, made, count, problem}], picked, error, gen}. Its words come from a file:
// they are shown as text only.
import { html, cls, useState, useEffect, useRef } from './lib.js';
import { Button, Checkbox, Modal, Select, Tag } from './ui.js';
import { JerseyView } from './tabs/jersey-view.js';
import { call } from './bridge.js';
import { useSlice, useMeta } from './store.js';

const TOP = 10;                     // the largest changes come first, the rest by group
const SURE = { seen: ['good', 'seen'], reported: ['info', 'reported'], guess: ['caution', 'guess'] };
const unit = (d) => (d.id.startsWith('design:') ? 'picture' : 'change');
const many = (n, one = 'change') => `${n} ${one}${n === 1 ? '' : 's'}`;

function Picture({ row, on, onTick }) {
  return html`<div class="dr-pics">
    <${Checkbox} on=${on} onChange=${onTick}><span class="dr-name">${row.words}</span> <i>${row.then}</i><//>
    <div class="dr-pair"><figure><img src=${row.before} alt="In the game now"/><figcaption>In the game now</figcaption></figure>
      <figure><img src=${row.after} alt="Your picture"/><figcaption>New</figcaption></figure></div>
    ${row.why && html`<span class="dr-why">${row.why}</span>`}
  </div>`;
}

function Change({ row, on, onTick }) {
  if (row.after) return html`<${Picture} row=${row} on=${on} onTick=${onTick}/>`;
  const [tone, word] = SURE[row.sure] || SURE.guess;
  return html`<div class=${cls('dr-row', !row.ok && 'off')}>
    <${Checkbox} on=${on} disabled=${!row.ok} onChange=${onTick}><span class="dr-name">${row.words}</span><//>
    <span class="dr-now">${row.now && html`${row.now} <i aria-hidden="true">→</i> `}<b>${row.then}</b></span>
    <${Tag} tone=${tone}>${word}${row.sure === 'reported' && row.by ? ` · ${row.by}` : ''}<//>
    <span class="dr-why">${row.problem ? html`<b>${row.problem}.</b> ` : row.same ? html`<b>Already so.</b> ` : ''}${row.why}</span>
  </div>`;
}

// One picture of a draft as the app's own server gives it: width, height, then the pixels.
async function sheetOf(url, signal) {
  const reply = await fetch(url, { signal });
  if (!reply.ok) throw new Error('no picture');
  const buffer = await reply.arrayBuffer(), head = new DataView(buffer);
  return { w: head.getUint32(0, true), h: head.getUint32(4, true), rgba: new Uint8Array(buffer, 8) };
}

// The draft on the player: its jersey, lettering, pants and socks; what it lacks is the game's own. `view`: {pieces, gear}.
function Kit({ name, title, view, rev }) {
  const meta = useMeta(), base = String((meta && meta.preview_base) || '/scorebug-preview/');
  const [from, setFrom] = useState('');                // the draft the pants and socks come from; '' is this one
  const [got, setGot] = useState(null);                // {painted, missing}
  const gear = view.gear.find((g) => g.name === from);
  useEffect(() => {
    const stop = new AbortController();
    const wanted = ['jersey', 'font', 'pant', 'sock'].map((piece) => [piece, gear && gear.pieces.includes(piece) ? gear.name
      : view.pieces.includes(piece) ? name : '']).filter(([, owner]) => owner);
    Promise.allSettled(wanted.map(([piece, owner]) => sheetOf(`${base}draft-3d/${encodeURIComponent(owner)}/${piece}.rgba?v=${rev}`, stop.signal))).then((all) => {
      if (stop.signal.aborted) return;
      const painted = {};
      all.forEach((one, i) => { if (one.status === 'fulfilled') painted[wanted[i][0]] = one.value; });
      setGot({ painted, missing: all.some((one) => one.status !== 'fulfilled') });
    });
    return () => stop.abort();
  }, [name, from, rev, base]);
  const own = view.pieces.some((p) => p === 'pant' || p === 'sock');
  return html`<div class="dr-kit">
    ${view.gear.length > 0 && html`<label class="cm-pickfield"><span class="field-label">Pants and socks from</span><${Select} value=${from}
      options=${[{ value: '', label: own ? 'This draft' : 'The game' }, ...view.gear.map((g) => ({ value: g.name, label: g.name }))]} onChange=${setFrom}/></label>`}
    ${got ? html`<${JerseyView} jersey=${{ model: `draft-3d/${encodeURIComponent(name)}/model.bin`, title }} base=${base} version=${rev} painted=${got.painted}/>`
      : html`<p class="lg-help" role="status">Drawing your draft…</p>`}
    ${got && got.missing && html`<p class="lg-help" role="status">A picture could not be shown, so the game's own is on the player.</p>`}
  </div>`;
}

function One({ draft, gen, onTicked }) {
  const [res, setRes] = useState(null);
  const [ticks, setTicks] = useState({});           // {key: bool}: only what the player changed
  const seen = useRef('');
  useEffect(() => {
    let here = true, timer = 0;
    const ask = () => call('drafts_rows', draft.id).then((r) => {
      if (!here || !r) return;
      if (r.rev !== seen.current) { seen.current = r.rev || ''; setTicks({}); }
      setRes(r);
      if (r.state === 'waiting') timer = setTimeout(ask, 1200);
    });
    ask();
    return () => { here = false; clearTimeout(timer); };
  }, [draft.id, gen]);
  const rows = (res && res.rows) || [];
  const on = (r) => r.ok && (r.key in ticks ? ticks[r.key] : r.tick);
  const picked = rows.filter(on).map((r) => r.key);
  useEffect(() => { onTicked({ keys: picked, rev: res && res.rev }); }, [picked.join('\n'), res && res.rev]);
  const line = (r) => html`<${Change} key=${r.key} row=${r} on=${on(r)} onTick=${(v) => setTicks((t) => ({ ...t, [r.key]: v }))}/>`;
  const good = rows.filter((r) => r.ok), bad = rows.filter((r) => !r.ok);
  const top = good.length && good[0].after ? good.length : TOP;      // pictures are all shown, in one list
  const rest = good.slice(top);
  const groups = Object.entries((res && res.groups) || {}).map(([id, label]) => [label, rest.filter((r) => r.group === id)]).filter(([, l]) => l.length);
  const kit = res && res.view;
  const body = html`
    <p class="lg-help">${[draft.by && `From ${draft.by}`, draft.made, many(draft.count, unit(draft))].filter(Boolean).join(' · ')}</p>
    ${draft.why && html`<p class="dr-ask">“${draft.why}”</p>`}
    ${res && res.other && html`<p class="lg-note dr-warn" role="status">${res.other}</p>`}
    ${(!res || res.state === 'waiting') && html`<p class="lg-help" role="status">Reading your game...</p>`}
    ${res && res.state === 'refused' && html`<p class="lg-note bad" role="alert">${res.text}</p>`}
    ${good.length > 0 && html`<div class="dr-list" data-pad-list="draft">
      ${rest.length > 0 && !good[0].after && html`<div class="lg-gh caps">Largest changes</div>`}
      ${good.slice(0, top).map(line)}
      ${groups.map(([label, list]) => html`<div key=${label}><div class="lg-gh caps">${label}</div>${list.map(line)}</div>`)}</div>`}
    ${bad.length > 0 && html`<div class="dr-list"><div class="lg-gh caps">Cannot be used</div>${bad.map(line)}</div>`}
    ${res && res.cut > 0 && html`<p class="lg-help">${res.cut} more are not shown.</p>`}`;
  if (!kit) return body;
  return html`<div class="dr-split"><div class="dr-left">${body}</div>
    <${Kit} name=${draft.id.slice(7)} title=${draft.title} view=${kit} rev=${res.rev}/></div>`;
}

export function DraftsWindow() {
  const s = useSlice('drafts');
  const [ticked, setTicked] = useState({ keys: [], rev: '' });
  // a helper works in another window: look again when the player comes back to this one
  useEffect(() => {
    const look = () => call('drafts_look');
    window.addEventListener('focus', look);
    return () => window.removeEventListener('focus', look);
  }, []);
  if (!s || !s.open) return null;
  const list = s.list || [];
  const draft = list.find((d) => d.id === s.picked);
  const close = () => call('drafts_close');
  return html`<${Modal} title=${draft ? draft.title : 'Drafts'} wide className="logs-win drafts-win" onClose=${close}
    buttons=${html`
      ${draft && list.length > 1 && html`<${Button} kind="ghost" onClick=${() => call('drafts_pick', '')}>All drafts<//>`}
      ${draft && html`<${Button} kind="ghost" onClick=${() => call('drafts_delete', draft.id)}>Delete<//>`}
      ${draft && draft.id.startsWith('design:') && html`<${Button} kind="ghost" onClick=${() => call('design_open_folder', draft.id)}>Open the folder<//>`}
      ${draft && draft.jersey && html`<${Button} kind="ghost" onClick=${() => call('newjersey_open', draft.id.slice(7))}>Put it in the game…<//>`}
      <span class="sp"></span>
      <${Button} kind="ghost" onClick=${close}>Close<//>
      ${draft && html`<${Button} kind="primary" disabled=${!ticked.keys.length}
        onClick=${() => call('drafts_use', draft.id, ticked.keys, ticked.rev)}>Use these (${ticked.keys.length})<//>`}`}>
    ${s.error && html`<p class="lg-note bad" role="alert">${s.error}</p>`}
    ${draft
      ? html`<${One} key=${draft.id} draft=${draft} gen=${s.gen} onTicked=${setTicked}/>
        <p class="lg-help">Use these puts the ticked changes on their page. Your game changes only when you press Apply there.</p>`
      : html`<div class="dr-list" data-pad-list="drafts">
        ${list.map((d) => html`<button type="button" key=${d.id} class="dr-pick" onClick=${() => call('drafts_pick', d.id)}>
          <b>${d.title}</b><span>${d.kind} · ${many(d.count, unit(d))}</span><i>${d.problem || [d.by, d.made].filter(Boolean).join(' · ')}</i></button>`)}
        ${!list.length && html`<p class="lg-help">No drafts.</p>`}</div>`}
  <//>`;
}
