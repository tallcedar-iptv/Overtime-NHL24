// The Drafts window's 3D view and the "Put it in the game" window, drawn with React in jsdom: node drafts_3d_harness.mjs <web/js> <scenario>.
// What is real: drafts.js, newjersey.js, ui.js, store.js. What is made up: Python (call), the 3D view, the server's pictures.
import assert from 'node:assert/strict';
import { createRequire, register } from 'node:module';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const [, , WEB, scenario] = process.argv;
const { JSDOM } = createRequire(join(process.env.OT24_JSDOM || '.', 'x.js'))('jsdom');
const dom = new JSDOM('<!doctype html><body><div id="root"></div></body>', { pretendToBeVisual: true, runScripts: 'outside-only', url: 'http://127.0.0.1/' });
const W = dom.window;
for (const f of ['react.production.min.js', 'react-dom.production.min.js']) W.eval(readFileSync(join(WEB, '..', 'vendor', f), 'utf8'));
globalThis.window = W;
W.ResizeObserver = globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} };
for (const k of ['document', 'HTMLElement', 'HTMLInputElement', 'Node', 'Event', 'MouseEvent', 'KeyboardEvent', 'requestAnimationFrame', 'cancelAnimationFrame',
  'getComputedStyle', 'location']) Object.defineProperty(globalThis, k, { configurable: true, value: W[k] });
const errors = [];
W.console.error = (...a) => errors.push(a.join(' '));
const realError = console.error;
console.error = (...a) => { errors.push(a.join(' ')); };
process.on('unhandledRejection', (e) => { errors.push('unhandled: ' + (e && e.message)); });

// the made-up parts, in files of their own, put in place of the real ones
const fakes = mkdtempSync(join(tmpdir(), 'drafts-fakes-'));
const lib = pathToFileURL(join(WEB, 'lib.js')).href;
writeFileSync(join(fakes, 'bridge.js'), `export const call = (...a) => globalThis.__call(...a); export const params = new URLSearchParams(); export const mode = 'window'; export const offline = false;`);
writeFileSync(join(fakes, 'jersey-view.js'), `import { html } from ${JSON.stringify(lib)};
export function JerseyView({ jersey, painted }) { globalThis.__painted = painted; return html\`<div class="fake-view">\${jersey.model}</div>\`; }`);
const web = pathToFileURL(WEB).href.replace(/\/?$/, '/');
const table = { [web + 'bridge.js']: pathToFileURL(join(fakes, 'bridge.js')).href, [web + 'tabs/jersey-view.js']: pathToFileURL(join(fakes, 'jersey-view.js')).href };
register('data:text/javascript,' + encodeURIComponent(`const T = ${JSON.stringify(table)};
export async function resolve(spec, ctx, next) { const r = await next(spec, ctx); return T[r.url] ? { url: T[r.url], shortCircuit: true } : r; }`));
const { html } = await import(web + 'lib.js');
const store = await import(web + 'store.js');
const wait = (ms = 30) => new Promise((r) => setTimeout(r, ms));
const settle = async (n = 6) => { for (let i = 0; i < n; i++) await wait(25); };
const $$ = (sel) => [...W.document.querySelectorAll(sel)];
const text = () => W.document.body.textContent.replace(/\s+/g, ' ');
const button = (label) => $$('button').find((b) => b.textContent.trim().startsWith(label));
const press = async (b) => { assert.ok(b, 'no such button'); b.dispatchEvent(new W.MouseEvent('click', { bubbles: true, cancelable: true, detail: 1 })); await settle(); };
const choose = async (sel, value) => { sel.value = value; sel.dispatchEvent(new W.Event('change', { bubbles: true })); await settle(); };
let root = null;
function show(node) {
  if (root) root.unmount();
  W.document.body.innerHTML = '<div id="root"></div>';
  root = W.ReactDOM.createRoot(W.document.getElementById('root'));
  root.render(node);
}
const calls = [];
let answers = {};
globalThis.__call = async (name, ...args) => { calls.push([name, ...args]); return answers[name] ?? {}; };
// a picture as the server gives it: width, height, pixels; the first pixel says whose and which it is
const asked = [];
const SEEDS = { 'Home set/jersey': 1, 'Home set/font': 2, 'Home set/pant': 3, 'Home set/sock': 4, 'Red gear/pant': 7, 'Red gear/sock': 8 };
globalThis.fetch = async (url) => {
  asked.push(String(url));
  const [name, file] = decodeURIComponent(String(url).split('?')[0]).split('/').slice(-2);
  const buffer = new ArrayBuffer(12), head = new DataView(buffer);
  head.setUint32(0, 1, true); head.setUint32(4, 1, true); new Uint8Array(buffer)[8] = SEEDS[`${name}/${file.replace('.rgba', '')}`];
  return { ok: true, status: 200, arrayBuffer: async () => buffer };
};
const seeds = () => Object.fromEntries(Object.entries(globalThis.__painted).map(([k, v]) => [k, v.rgba[0]]));

const draft = (jersey) => ({ id: 'design:Home set', kind: 'Pictures', title: 'Home set', by: '', why: '', made: '', count: 1, problem: '', jersey });
const rows = (view) => ({ state: 'ready', rev: 'r1', view, rows: [], groups: {}, cut: 0, other: '' });
const S = {
  async kit() {
    const { DraftsWindow } = await import(web + 'drafts.js');
    answers = { drafts_rows: rows({ pieces: ['jersey', 'font', 'pant', 'sock'], gear: [{ name: 'Red gear', pieces: ['pant', 'sock'] }] }) };
    store.receive({ slices: { drafts: { open: true, list: [draft(true)], picked: 'design:Home set', error: '', gen: 1 } } });
    show(html`<${DraftsWindow}/>`);
    await settle(10);
    assert.deepEqual(seeds(), { jersey: 1, font: 2, pant: 3, sock: 4 }, 'the pixels of the draft, pants and socks too');
    assert.equal($$('.fake-view')[0].textContent, 'draft-3d/Home%20set/model.bin');
    assert.ok(asked.every((u) => u.startsWith('/scorebug-preview/draft-3d/')), asked.join());
    await choose($$('.dr-kit select')[0], 'Red gear');
    await settle(10);
    assert.deepEqual(seeds(), { jersey: 1, font: 2, pant: 7, sock: 8 });
    assert.ok(button('Put it in the game'), 'the button that covers both ways');
  },
  async no_view() {
    const { DraftsWindow } = await import(web + 'drafts.js');
    answers = { drafts_rows: rows(null) };
    store.receive({ slices: { drafts: { open: true, list: [draft(false)], picked: 'design:Home set', error: '', gen: 1 } } });
    show(html`<${DraftsWindow}/>`);
    await settle(10);
    assert.equal($$('.fake-view, .dr-kit').length, 0);
    assert.equal(asked.length, 0);
  },
  async gear() {
    const { NewJerseyWindow } = await import(web + 'newjersey.js');
    const base = { open: true, design: 'Home set', state: 'pick', error: '', free: [], teams: [{ value: 1, label: 'Halifax' }], own: 1, kinds: [], roster: '',
      plan: null, outfit_team: 1, outfits: [{ id: 'o1', style: 'Adidas, home', title: 'Home', pic: 'a', why: '' }], gear: null,
      kit: { colours: { helmet: { shell: '#1040C0' } }, places: true, note: '' } };
    const receive = async (more) => { Object.assign(base, more); store.receive({ slices: { newjersey: { ...base } } }); await settle(); };
    const box = (label) => $$('[role=checkbox]').find((c) => c.textContent.trim() === label);
    await receive({});
    show(html`<${NewJerseyWindow}/>`);
    await settle();
    await press(button('Swap one that is in the game'));
    await press(button('Adidas, home'));
    assert.equal(box('Gloves and helmet').getAttribute('aria-checked'), 'true', 'the draft has colours');
    assert.equal(box('Place of name and numbers').getAttribute('aria-checked'), 'true');
    assert.deepEqual(calls.at(-1), ['newjersey_gear', 'swap', 'o1', 1]);
    assert.ok(button('Check it').disabled, 'the colours are still being read');
    const now = { gloves: { main: '#000000', second: '#111111', trim: '#222222', lettering: '#333333' }, helmet: { shell: '#444444', second: '#555555', lettering: '#666666' } };
    await receive({ gear: { for: 'swap:o1:1', now, error: '' } });
    assert.equal($$('.nj-colours input[type=color]').length, 7);
    await press(button('Check it'));
    assert.deepEqual(calls.at(-1), ['newjersey_swap_check', 'o1', 1, { ...now, helmet: { ...now.helmet, shell: '#1040C0' } }, true]);
    await press(box('Gloves and helmet'));
    await press(box('Place of name and numbers'));
    await press(button('Check it'));
    assert.deepEqual(calls.at(-1), ['newjersey_swap_check', 'o1', 1], 'both boxes off');
    await receive({ kit: { colours: {}, places: false, note: '' } });
    assert.equal(box('Place of name and numbers'), undefined);
  },
  async swap() {
    const { NewJerseyWindow } = await import(web + 'newjersey.js');
    const base = { open: true, design: 'Home set', state: 'pick', error: '', free: [], teams: [{ value: 1, label: 'Halifax' }, { value: 2, label: 'Quebec' }], own: 1,
      kinds: [{ value: 2, label: 'Third' }], roster: '', plan: null, outfit_team: 0, outfits: null };
    const receive = async (more) => { Object.assign(base, more); store.receive({ slices: { newjersey: { ...base } } }); await settle(); };
    await receive({});
    show(html`<${NewJerseyWindow}/>`);
    await settle();
    assert.match(text(), /pick a roster in Settings first/, 'the new way needs a roster');
    await press(button('Swap one that is in the game'));
    assert.deepEqual(calls.at(-1), ['newjersey_outfits', 1]);
    await receive({ outfit_team: 1, outfits: [{ id: 'o1', style: 'Adidas, home', title: 'Home', pic: 'a', why: '' },
      { id: 'o2', style: 'Reebok, style 3', title: 'Unused', pic: 'b', why: 'Cut differently.' }] });
    assert.match(text(), /1 more cannot be used for this design\./);
    assert.ok(button('Check it').disabled);
    await press(button('Adidas, home'));
    await press(button('Check it'));
    assert.deepEqual(calls.at(-1), ['newjersey_swap_check', 'o1', 1]);
    await receive({ state: 'ready', plan: { swap: true, team: 'Halifax', name: 'Adidas, home', roster: '', writes: ['Jersey'], stays: [], warnings: ['One sheet.'], notes: [] } });
    assert.match(text(), /Halifax, Adidas, home.*puts the old pictures back/);
    await press(button('Swap'));
    assert.equal(calls.at(-1)[0], 'newjersey_apply');
  },
};
if (!S[scenario]) throw new Error('no scenario ' + scenario);
try { await S[scenario](); } finally { console.error = realError; if (root) root.unmount(); }
assert.deepEqual(errors, []);
console.log('ok', scenario);
process.exit(0);
