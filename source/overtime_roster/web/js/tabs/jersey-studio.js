// The Jersey Studio, on the Suite's Jerseys page: layers on the left, the jersey in 3D in the middle, the picked layer on the right.
// A design is a list of layers (docs/JERSEY-DESIGN.md); jersey-paint.js makes every picture from it, here and for the game, so what is shown is
// what goes in. It is kept as you go (Python: app/studio_ctl.py). Use it makes a draft with pictures: only Tools, Drafts puts it in the game.
import { html, cls, useState, useRef, useEffect, useMemo } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { Button, Card, Modal, ProgressBar, Segmented, Select, SliderRow, TextField, Toggle } from '../ui.js';
import { JerseyView, readModel } from './jersey-view.js';
import { STARTS, band, blank, checkDesign, withEdge } from '../jersey-paint.js';
import { finalSheets, gearAt, letteringOf, paintAt, placedSpots, readPicture, readSource, shaped } from '../jersey-make.js';

const copy = (x) => JSON.parse(JSON.stringify(x));
const first = (d) => d.colours.home || Object.values(d.colours)[0];       // a design may have one look only
const inLook = (d, look) => (d.colours[look] ? d : { ...d, colours: { ...d.colours, [look]: copy(first(d)) } });   // a look it lacks is in the first one's colours
const SIDE = 1024, FINAL = 2048, KEEP = 60;
const LOOKS = [['home', 'Home'], ['away', 'Away'], ['third', 'Third']];
const TONES = [['main', 'Main'], ['second', 'Second'], ['trim', 'Trim'], ['fourth', 'Fourth']];
const PART_NAMES = { all: 'Whole jersey', body: 'Body', sleeves: 'Sleeves', yoke: 'Shoulders (yoke)', sides: 'Side panels', gussets: 'Under the arms', neck: 'Neck band',
  collar: 'Collar', insert: 'Collar insert', 'collar-ends': 'Collar ends' };
const SPOT_NAMES = { crest: 'Chest', shoulders: 'Both shoulders', 'left-shoulder': 'Left shoulder', 'right-shoulder': 'Right shoulder', free: 'Anywhere', 'left-sleeve': 'Down the left sleeve', 'right-sleeve': 'Down the right sleeve' };
const onArm = (spot) => spot === 'left-sleeve' || spot === 'right-sleeve';
const CLEAR_NAMES = { crest: 'chest', shoulders: 'both shoulders', 'left-shoulder': 'left shoulder', 'right-shoulder': 'right shoulder', marks: 'small marks', sponsor: 'sponsor only' };
const SWATCHES = ['#0B1F33', '#14213D', '#1D4E9E', '#5FB7A8', '#0F6B6B', '#1F6B3A', '#7A1420', '#C8102E', '#E8702A', '#F2B632', '#B49759', '#5B2A86', '#111111', '#6B7280', '#C9CED6', '#F4F1E6'];
export function layerName(l) {
  if (l.kind === 'fill') return PART_NAMES[l.part] || l.part;
  if (l.kind === 'stripe') return `${{ body: 'Body', sleeves: 'Sleeve', 'yoke-line': 'Shoulder' }[l.place]} stripe, ${l.from} cm up`;
  if (l.kind === 'clear') return `No logo: ${CLEAR_NAMES[l.spot] || l.spot}`;
  if (l.kind === 'line') return l.place === 'sides' ? `Side panel, ${l.width} cm` : `Line down the sleeve, ${l.at}° round`;
  return `${SPOT_NAMES[l.spot] || l.spot}: ${l.file.replace(/\.png$/, '')}`;
}
// how far two colours are apart, 0 to 1, as the eye weighs them
export function apart(a, b) {
  const n = (h) => [1, 3, 5].map((i) => parseInt(String(h).slice(i, i + 2), 16));
  const [r, g, bl] = n(a), [R, G, B] = n(b);
  return Math.sqrt(0.3 * (r - R) ** 2 + 0.59 * (g - G) ** 2 + 0.11 * (bl - B) ** 2) / 255;
}

async function get(url, signal) {
  for (let i = 0; ; i++) {
    const r = await fetch(url, { signal });
    if (r.ok) return r.arrayBuffer();
    if (r.status !== 503 || i > 3) throw new Error((await r.text()) || 'This jersey could not be read.');
    await new Promise((done) => setTimeout(done, 800));
  }
}
function Colour({ label, value, onChange }) {
  return html`<div class="js-colour"><span class="field-label">${label}</span>
    <input type="color" value=${value} aria-label=${`${label}: any colour`} onChange=${(e) => onChange(e.target.value.toUpperCase(), 'drag')}/>
    <${TextField} value=${value} ariaLabel=${`${label} as #RRGGBB`} onChange=${(t) => { if (/^#[0-9a-f]{6}$/i.test(t.trim())) onChange(t.trim().toUpperCase()); }}/>
    <div class="js-swatches" role="group" aria-label=${label}>${SWATCHES.map((s) => html`<button key=${s} type="button" class=${cls('js-sw', s === value && 'on')} style=${{ background: s }}
      aria-label=${s} aria-pressed=${s === value} onClick=${() => onChange(s)}></button>`)}</div></div>`;
}
const toneOptions = (colours, none) => [...(none ? [{ value: '', label: 'None' }] : []), ...TONES.filter(([k]) => colours[k]).map(([k, l]) => ({ value: k, label: l }))];

function Layer({ l, colours, onChange }) {
  const set = (k) => (v, how) => onChange({ ...l, [k]: v }, how);
  const tone = (k, label, none) => html`<label class="cm-pickfield"><span class="field-label">${label}</span>
    <${Select} value=${l[k] || ''} options=${toneOptions(colours, none)} onChange=${(v) => onChange(k === 'edge' ? withEdge(l, v) : { ...l, [k]: v })}/></label>`;
  if (l.kind === 'fill') return html`<label class="cm-pickfield"><span class="field-label">Part</span>
      <${Select} value=${l.part} options=${Object.entries(PART_NAMES).map(([value, label]) => ({ value, label }))} onChange=${set('part')}/></label>${tone('colour', 'Colour')}`;
  if (l.kind === 'clear') return html`<label class="cm-pickfield"><span class="field-label">Take the team's logo off</span>
      <${Select} value=${l.spot} options=${Object.entries(CLEAR_NAMES).map(([value, label]) => ({ value, label: label[0].toUpperCase() + label.slice(1) }))} onChange=${set('spot')}/></label>
    <div class="cm-note">Small marks are all the others: sponsor, maker and league. Sponsor only leaves the other two.</div>`;
  if (l.kind === 'stripe') return html`
    <${Segmented} options=${[{ value: 'body', label: 'Body' }, { value: 'sleeves', label: 'Sleeves' }, { value: 'yoke-line', label: 'Shoulders' }]} value=${l.place} onChange=${set('place')}/>
    <${SliderRow} label=${l.place === 'sleeves' ? 'Up the arm' : 'Height'} value=${l.from} max=${l.place === 'sleeves' ? 45 : l.place === 'body' ? 60 : 75} step=${0.5} format=${(v) => `${v} cm`} onChange=${set('from')}/>
    <${SliderRow} label="Width" value=${l.width} min=${0.5} max=${30} step=${0.5} format=${(v) => `${v} cm`} onChange=${set('width')}/>
    ${tone('colour', 'Colour')}${tone('edge', 'Edge', true)}
    ${l.edge && html`<${SliderRow} label="Edge width" value=${l.edgeWidth || 0} max=${5} step=${0.25} format=${(v) => `${v} cm`} onChange=${set('edgeWidth')}/>`}`;
  if (l.kind === 'line') return html`
    ${l.place === 'sleeves' && html`<${SliderRow} label="Round the arm" value=${l.at} min=${-180} max=${180} step=${5} format=${(v) => `${v}°`} onChange=${set('at')}/>`}
    <${SliderRow} label=${l.place === 'sleeves' ? 'From the cuff' : 'From the hem'} value=${l.from} max=${60} step=${0.5} format=${(v) => `${v} cm`} onChange=${set('from')}/>
    <${SliderRow} label="Up to" value=${l.to} max=${60} step=${0.5} format=${(v) => `${v} cm`} onChange=${set('to')}/>
    <${SliderRow} label="Width" value=${l.width} min=${0.5} max=${25} step=${0.5} format=${(v) => `${v} cm`} onChange=${set('width')}/>
    ${tone('colour', 'Colour')}${tone('edge', 'Edge', true)}`;
  return html`<label class="cm-pickfield"><span class="field-label">Place</span>
      <${Select} value=${l.spot} options=${Object.entries(SPOT_NAMES).map(([value, label]) => ({ value, label }))}
        onChange=${(spot) => { const { x, y, turn, width, from, at, ...rest } = l, more = spot === 'free' ? { x: x ?? 0.5, y: y ?? 0.8, turn: turn ?? 0, width: 0.1 } : onArm(spot) ? { from: 4, width: 7 } : {}; onChange({ ...rest, ...more, spot }); }}/></label>
    ${onArm(l.spot) && html`<${SliderRow} label="From the cuff" value=${l.from} max=${45} step=${0.5} format=${(v) => `${v} cm`} onChange=${set('from')}/>
      <${SliderRow} label="Width" value=${l.width} min=${1} max=${20} step=${0.5} format=${(v) => `${v} cm`} onChange=${set('width')}/>`}
    <${SliderRow} label="Size" value=${Math.round((l.scale || 1) * 100)} min=${30} max=${200} step=${5} format=${(v) => `${v}%`} onChange=${(v, how) => onChange({ ...l, scale: v / 100 }, how)}/>
    ${l.spot === 'free' && html`<${SliderRow} label="Across" value=${Math.round(l.x * 100)} onChange=${(v, how) => onChange({ ...l, x: v / 100 }, how)}/>
      <${SliderRow} label="Down" value=${Math.round(l.y * 100)} onChange=${(v, how) => onChange({ ...l, y: v / 100 }, how)}/>
      <${SliderRow} label="Turn" value=${l.turn || 0} min=${-180} max=${180} step=${5} format=${(v) => `${v}°`} onChange=${set('turn')}/>`}`;
}

// Pants, socks and helmet: the design's `gear`. A part it does not have stays the game's own.
function Gear({ design, colours, onChange }) {
  const gear = design.gear, set = (part, more) => onChange({ ...design, gear: { ...gear, [part]: { ...gear[part], ...more } } });
  const on = (yes) => {
    const { gear: had, ...rest } = design;
    onChange(yes ? { ...design, gear: { pants: { colour: 'main' }, socks: { colour: 'main', stripes: 'sleeves' } } } : rest);
  };
  const tone = (part, label) => html`<label class="cm-pickfield"><span class="field-label">${label}</span>
    <${Select} value=${(gear[part] || {}).colour || ''} options=${[...(gear[part] ? [] : [{ value: '', label: "The team's own" }]), ...toneOptions(colours)]}
      onChange=${(colour) => colour && set(part, { colour })}/></label>`;
  return html`<div class="field-label">Pants, socks and helmet</div>
    <${Toggle} on=${!!gear} onChange=${on}>Paint them too<//>
    ${gear && html`${tone('pants', 'Pants')}${tone('socks', 'Socks')}
      ${gear.socks && html`<${Toggle} on=${gear.socks.stripes === undefined || gear.socks.stripes === 'sleeves'} onChange=${(yes) => set('socks', { stripes: yes ? 'sleeves' : [] })}>Stripes from the sleeves<//>`}
      <${Toggle} on=${!!gear.helmet && !!gear.helmet.logo && gear.helmet.logo !== 'keep'} onChange=${(yes) => set('helmet', { logo: yes ? 'crest' : 'keep' })}>Crest on the helmet<//>`}`;
}

function Pick({ designs, make, say, onStart, onLoad, onClose }) {
  const [name, setName] = useState(''), [first, setFirst] = useState(0), [gone, setGone] = useState('');
  const fits = designs.filter((d) => d.make === make), good = /^[A-Za-z0-9][A-Za-z0-9 _-]{0,49}$/.test(name.trim()) && !designs.some((d) => d.name.toLowerCase() === name.trim().toLowerCase());
  return html`<${Modal} title="Design a jersey" onClose=${onClose} buttons=${html`<${Button} kind="primary" disabled=${!good} onClick=${() => onStart(name.trim(), STARTS[first][1]())}>Start<//>
      <${Button} onClick=${onClose}>Cancel<//>`}>
    <div class="tab-suite js-pick">
      <${TextField} value=${name} delay=${0} placeholder="Name, for example Halifax" ariaLabel="Name of the design" onChange=${setName}/>
      <${Segmented} options=${STARTS.map(([label], value) => ({ value, label }))} value=${first} onChange=${setFirst}/>
      ${fits.length > 0 && html`<div class="field-label">Go on with one of yours</div>
        <div class="js-mine">${fits.map((d) => html`<div key=${d.name}><button type="button" class="r" onClick=${() => onLoad(d.name)}><span>${d.name}</span></button>
          ${gone === d.name ? html`<${Button} small kind="danger" onClick=${() => { setGone(''); call('studio_delete', d.name); }}>Delete for good<//>` : html`<${Button} small onClick=${() => setGone(d.name)}>Delete<//>`}</div>`)}</div>`}
      ${designs.length > fits.length && html`<div class="cm-note">Your other designs are for another make of jersey.</div>`}
      ${say && html`<div class="cm-problem" role="alert">${say}</div>`}
    </div><//>`;
}

export function JerseyStudio({ jersey, base, version, onClose }) {
  const slice = useSlice('studio') || { designs: [] };
  const [from, setFrom] = useState(null), [say, setSay] = useState(''), [design, setDesign] = useState(null), [look, setLook] = useState('home'), [fault, setFault] = useState('');
  const [notes, setNotes] = useState([]);
  const [at, setAt] = useState(0), [pictures, setPictures] = useState({}), [typing, setTyping] = useState(false), [busy, setBusy] = useState(false), [painted, setPainted] = useState(null);
  const past = useRef([]), next = useRef([]), kept = useRef(''), painting = useRef(false), alive = useRef(true), last = useRef({ key: '', at: 0 });
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const [, more] = useState(0);

  const shapes = (design && design.letters && design.letters.shapes) || '';
  const sourceOf = (side, other) => `${base}jersey-studio/${jersey.pic}-${side}.bin${other ? `/${other}` : ''}`;
  useEffect(() => {                                      // the model, the cloth parts and the places for logos; again for other letter shapes
    const stop = new AbortController();
    (async () => {
      const [model, src] = await Promise.all([get(`${base}jersey-3d/${jersey.pic}.bin?v=${encodeURIComponent(version)}`, stop.signal), get(sourceOf(SIDE, shapes), stop.signal)]);
      const got = readModel(model), parts = got.parts;
      setFrom({ parts, letterSpots: got.letters && got.letters.spots, ...shaped(readSource(src), parts) });
    })().catch((e) => { if (!stop.signal.aborted) setSay(e.message || 'This jersey could not be read.'); });
    return () => stop.abort();
  }, [jersey.pic, shapes]);

  const loadPictures = async (name, files) => {
    const got = {};
    for (const f of files) {
      try { got[f] = await readPicture(await (await fetch(`${base}jersey-studio/pic/${encodeURIComponent(name)}/${encodeURIComponent(f)}`)).blob()); }
      catch { throw new Error(`The picture ${f} of this design cannot be read.`); }
    }
    setPictures((p) => ({ ...p, ...got }));
  };
  const open = async (name) => {                         // one of yours: what a new design has fills what it lacks; one with a problem is not opened
    setSay('');
    try {
      const r = await call('studio_load', name);
      if (!r || r.error) { setSay((r && r.error) || 'This design could not be read.'); return; }
      const d = r.design, empty = blank(name, from.make);    // without letters the game's own lettering stays, as for a helper
      const full = d && typeof d === 'object' && !Array.isArray(d)
        ? { ...d, colours: d.colours && typeof d.colours === 'object' && Object.keys(d.colours).length ? d.colours : empty.colours } : d;
      if (checkDesign(full).length) { setSay('This design is damaged, so it cannot be opened. You can delete it here.'); return; }
      await loadPictures(name, r.pictures || []);
      kept.current = JSON.stringify(d); begin(full);
    } catch (e) { setSay(String(e.message || e)); }
  };
  const change = (d, key = '') => {                     // the changes of one drag (the same key, each soon after the last) are one step of Undo
    if (painting.current) return;
    const now = Date.now(), same = key && key === last.current.key && now - last.current.at < 700;
    last.current = { key, at: now };
    if (!same) { past.current = [...past.current.slice(-KEEP), design]; next.current = []; }
    setDesign(d);
  };
  const step = (a, b) => { if (!painting.current && a.current.length) { last.current = { key: '', at: 0 }; b.current.push(design); setDesign(a.current.pop()); more((n) => n + 1); } };
  const begin = (d) => { past.current = []; next.current = []; last.current = { key: '', at: 0 }; setAt(0); setLook(['home', 'away', 'third'].find((k) => d.colours[k]) || 'home'); setDesign(d); };
  const save = async (d) => { const text = JSON.stringify(d); if (text !== kept.current) { const r = await call('studio_save', d.name, d); if (r && r.error) setSay(r.error); else { kept.current = text; setSay(''); } } };
  useEffect(() => { if (!design) return undefined; const t = setTimeout(() => save(design), 600); return () => clearTimeout(t); }, [design]);

  const problems = useMemo(() => (design ? checkDesign(design) : []), [design]);
  useEffect(() => {
    if (!from || !design || problems.length) return undefined;
    const id = requestAnimationFrame(() => {
      try {
        const shown = inLook(design, look), done = paintAt(from, shown, look, pictures, SIDE), letters = letteringOf(from, shown, look);
        const gear = gearAt(from, shown, look, pictures, SIDE);
        setNotes([...(done.skipped || []), ...letters.said]);
        setPainted({ jersey: { w: SIDE, h: SIDE, rgba: done.colour }, font: letters.closer || letters.sheet,
          spots: from.letterSpots && placedSpots(from, from.letterSpots, letters.places),
          ...(gear.pant && { pant: gear.pant }), ...(gear.sock && { sock: gear.sock }) });
        setFault('');
      } catch (e) { setFault(String(e.message || e)); }
    });
    return () => cancelAnimationFrame(id);
  }, [from, design, look, pictures, problems.length]);

  if (say && !from) return html`<${Card} title="Jersey Studio" grow=${true}><div class="card-body cm-texstart"><div class="cm-problem" role="alert">${say}</div><${Button} onClick=${onClose}>Back<//></div><//>`;
  if (!from) return html`<${Card} title="Jersey Studio" grow=${true}><div class="card-body cm-texstart" role="status"><p>Reading the jersey…</p><${ProgressBar} active=${true} indeterminate=${true} label="Reading the jersey"/></div><//>`;
  if (!design) {
    return html`<${Pick} designs=${slice.designs} make=${from.make} say=${say} onClose=${onClose} onStart=${(name, layers) => { setSay(''); begin(blank(name, from.make, layers)); }}
      onLoad=${open}/>`;
  }

  const colours = design.colours[look] || first(design), layers = design.layers, l = layers[at];
  const setLayers = (list, key) => change({ ...design, layers: list }, key);
  const add = (one) => { setLayers([...layers, one]); setAt(layers.length); };
  const move = (by) => { const list = [...layers], to = at + by; [list[at], list[to]] = [list[to], list[at]]; setLayers(list); setAt(to); };
  const setTone = (k, v, how) => change({ ...design, colours: { ...design.colours, [look]: { ...colours, [k]: v } } }, how === 'drag' ? `tone ${look} ${k}` : '');
  const swapFrom = (turned) => { const { main, second, trim, ...rest } = first(design); change({ ...design, colours: { ...design.colours, [look]: turned ? { ...rest, main: trim, second: main, trim: second } : copy(first(design)) } }); };
  const addPicture = async (path = '') => {
    await save(design);
    const r = await call('studio_picture', design.name, path);
    if (r.type) { setTyping(true); return; }
    setTyping(false);
    if (r.error) setSay(r.error);
    if (r.file) { await loadPictures(design.name, [r.file]); add({ kind: 'picture', spot: layers.some((x) => x.spot === 'crest') ? 'shoulders' : 'crest', file: r.file, scale: 1 }); }
  };
  const use = async () => {
    const d = inLook(design, look);                      // a look it lacks is kept in Home's colours, as it was shown
    if (d !== design) change(d);
    painting.current = true; setBusy(true); setSay('');
    try {
      await save(d);
      const src = shaped(readSource(await get(sourceOf(FINAL, (d.letters && d.letters.shapes) || ''))), from.parts);
      const { painted: made, replaced } = await finalSheets(src, d, look, pictures, FINAL);
      if (!alive.current) return;                        // closed meanwhile: no draft
      const r = await call('studio_use', d.name, look, jersey.pic, made, replaced);
      if (r && r.error && alive.current) setSay(r.error);
    } catch (e) { if (alive.current) setSay(String(e.message || e)); }
    painting.current = false;
    if (alive.current) setBusy(false);
  };
  const close = LOOKS.flatMap(([a, A], i) => LOOKS.slice(i + 1).map(([b, B]) => [a, A, b, B]))   // every two looks the design has
    .find(([a, , b]) => design.colours[a] && design.colours[b] && apart(design.colours[a].main, design.colours[b].main) < 0.25);
  const letters = design.letters && apart(colours[design.letters.fill] || design.letters.fill, colours.main) < 0.25;
  return html`<div class="cm-jerseys js-studio" data-pad-group="studio">
    <${Card} title=${design.name} className="cm-jt"><div class="card-body js-side">
      <div class="js-layers" data-pad-list="layers">${layers.map((x, i) => html`<button key=${i} type="button" class=${cls('cm-team', i === at && 'on')} aria-pressed=${i === at} onClick=${() => setAt(i)}><span>${layerName(x)}</span></button>`)}
        ${layers.length === 0 && html`<div class="cm-note">Nothing on it yet. Add a stripe or a picture.</div>`}</div>
      <div class="field-label">Add</div>
      <div class="cm-buttons"><${Button} small disabled=${busy || layers.length >= 60} onClick=${() => add(band('body', 10, 5))}>Stripe<//><${Button} small disabled=${busy || layers.length >= 60} onClick=${() => add({ kind: 'fill', part: 'yoke', colour: 'second' })}>Part<//>
        <${Button} small disabled=${busy || layers.length >= 60} onClick=${() => addPicture()}>Picture…<//>
        <${Button} small disabled=${busy || layers.length >= 60} title="Take one of the team's logos off" onClick=${() => add({ kind: 'clear', spot: ['crest', 'shoulders', 'marks'].find((k) => !layers.some((x) => x.spot === k)) || 'crest' })}>No logo<//></div>
      ${typing && !busy && html`<${TextField} value="" delay=${0} placeholder="Path of your picture" ariaLabel="Path of your picture" onChange=${() => {}} onEnter=${addPicture}/>`}
      ${l && html`<div class="cm-buttons"><${Button} small disabled=${busy || at === 0} onClick=${() => move(-1)}>Up<//><${Button} small disabled=${busy || at === layers.length - 1} onClick=${() => move(1)}>Down<//>
        <${Button} small disabled=${busy} onClick=${() => { setLayers(layers.filter((_, i) => i !== at)); setAt(Math.max(0, at - 1)); }}>Remove<//></div>`}
      <div class="cm-note">A lower one covers those above it.</div>
    </div><//>
    <${Card} title=${`On ${[jersey.team_name, jersey.title].filter(Boolean).join(': ')}`} className="cm-jc js-mid"><div class="card-body cm-jerseylarge">
      <${Segmented} options=${LOOKS.map(([value, label]) => ({ value, label }))} value=${look} onChange=${setLook}/>
      <div class="cm-jerseystage"><${JerseyView} jersey=${jersey} base=${base} version=${version} painted=${painted}/></div>
      ${!painted && !problems.length && !say && !fault && html`<div class="cm-note" role="status">Painting your design…</div>`}
      <div class="cm-buttons"><${Button} small disabled=${busy || !past.current.length} onClick=${() => step(past, next)}>Undo<//><${Button} small disabled=${busy || !next.current.length} onClick=${() => step(next, past)}>Redo<//>
        <${Button} small onClick=${async () => { alive.current = false; try { await save(design); } finally { onClose(); } }}>Close<//><${Button} small kind="primary" disabled=${busy || slice.busy || problems.length > 0} onClick=${use}>${busy ? 'Painting…' : 'Use it…'}<//></div>
      ${(say || fault) && html`<div class="cm-problem" role="alert">${say || fault}</div>`}${problems[0] && html`<div class="cm-problem" role="status">${problems[0]}</div>`}
      ${notes.map((n) => html`<div key=${n} class="cm-note cm-bad" role="status">${n}</div>`)}
      ${close && html`<div class="cm-note cm-bad">${close[1]} and ${close[3].toLowerCase()} look alike. On the ice they are hard to tell apart.</div>`}${letters && html`<div class="cm-note cm-bad">The numbers are hard to read on this colour.</div>`}
      <div class="cm-note">Kept as you go. Pants and socks are the team's unless you paint them. Use it puts the pictures in Drafts, beside the ones in the game. Nothing goes into the game from this page.</div>
    </div><//>
    <${Card} title="Change it" className="cm-jl"><div class="card-body js-side" inert=${busy ? '' : undefined} aria-busy=${busy ? 'true' : undefined}>
      ${l && html`<div class="field-label">${layerName(l)}</div><${Layer} key=${at} l=${l} colours=${colours} onChange=${(x, how) => setLayers(layers.map((y, i) => (i === at ? x : y)), how === 'drag' ? `layer ${at}` : '')}/>`}
      <div class="field-label">Colours of ${LOOKS.find(([k]) => k === look)[1]}</div>
      ${look !== 'home' && html`<div class="cm-buttons"><${Button} small onClick=${() => swapFrom(true)}>Home, turned round<//><${Button} small onClick=${() => swapFrom(false)}>Same as home<//></div>`}
      ${TONES.filter(([k]) => colours[k]).map(([k, label]) => html`<${Colour} key=${look + k} label=${label} value=${colours[k]} onChange=${(v, how) => setTone(k, v, how)}/>`)}
      ${!colours.fourth && html`<${Button} small onClick=${() => change({ ...design, colours: Object.fromEntries(Object.entries(design.colours).map(([k, c]) => [k, { ...c, fourth: '#C9CED6' }])) })}>Add a fourth colour<//>`}
      <${Gear} design=${design} colours=${colours} onChange=${(d) => change(d)}/>
      <div class="field-label">Name and numbers</div>
      ${[['fill', 'Inside'], ['edge', 'Edge']].map(([k, label]) => html`<label key=${k} class="cm-pickfield"><span class="field-label">${label}</span>
        <${Select} value=${(design.letters || {})[k] || ''} options=${[...(design.letters ? [] : [{ value: '', label: "The team's own" }]), ...toneOptions(colours)]}
          onChange=${(v) => v && change({ ...design, letters: { fill: 'trim', ...design.letters, [k]: v } })}/></label>`)}
      ${[['nameDown', 'Name lower', -6, 10, 0.5], ['numberDown', 'Number lower', -6, 10, 0.5], ['closer', 'Digits closer', 0, 40, 1]].map(([k, label, min, max, step]) => {
        const by = k === 'closer' ? 100 : 1, set = (v, how) => change({ ...design, letters: { fill: 'trim', edge: 'second', ...design.letters, [k]: v / by } }, how === 'drag' ? `letters ${k}` : '');
        return html`<${SliderRow} key=${k} label=${label} value=${Math.round(((design.letters || {})[k] || 0) * by * 10) / 10} min=${min} max=${max} step=${step}
          format=${(v) => (k === 'closer' ? `${v}%` : `${v} cm`)} onChange=${set}/>`;
      })}
      <div class="cm-note">Where name and numbers sit is not a picture: it goes in when the outfit is swapped in. Not tried in the game yet.</div>
    </div><//>
  </div>`;
}
