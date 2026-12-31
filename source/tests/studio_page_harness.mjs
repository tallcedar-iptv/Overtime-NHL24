// The Jersey Studio page (web/js/tabs/jersey-studio.js) and the slider row of ui.js, drawn with React in jsdom, the jersey and its painter
// made up: node studio_page_harness.mjs <web/js folder> <scenario>. OT24_JSDOM is a folder whose node_modules holds jsdom.
// What is real: the page, ui.js, store.js, lib.js, jersey-paint.js (checkDesign, blank). What is made up: Python (call), the 3D view,
// the jersey's sheets and the painter (paintAt and finalSheets refuse a look the design has no colours for, as coloursOf does).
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
const fakes = mkdtempSync(join(tmpdir(), 'studio-fakes-'));
const lib = pathToFileURL(join(WEB, 'lib.js')).href;
writeFileSync(join(fakes, 'bridge.js'), `export const call = (...a) => globalThis.__call(...a); export const params = new URLSearchParams(); export const mode = 'window'; export const offline = false;`);
writeFileSync(join(fakes, 'jersey-view.js'), `import { html } from ${JSON.stringify(lib)};
export const readModel = () => ({ parts: [{ piece: 'jersey' }] });
export function JerseyView({ painted }) { return html\`<div class="fake-view">\${painted ? 'painted' : 'blank'}</div>\`; }`);
writeFileSync(join(fakes, 'jersey-make.js'), `
const check = (design, look) => { if (!design.colours || !Object.hasOwn(design.colours, look)) throw new Error('This design has no ' + look + ' colours.'); };
export const readSource = () => ({ side: 1024, make: 'adidas', start: new Uint8Array(4), spots: {}, font: null, logos: {} });
export const shaped = (src) => src;
export const letteringOf = () => ({ sheet: null, closer: null, places: null, said: [] });
export const placedSpots = (src, spots) => spots;
export const gearAt = () => ({ pant: null, sock: null });
export function paintAt(src, design, look) { globalThis.__painted.push(look); if (globalThis.__paintFail) { globalThis.__paintFail = false; throw new Error('It could not be painted.'); } check(design, look); return { colour: new Uint8Array(4) }; }
export async function readPicture(blob) { const t = await blob.text(); if (t === 'BAD') throw new Error('not a picture'); return { w: 1, h: 1, rgba: new Uint8Array(4) }; }
export async function finalSheets(src, design, look) { check(design, look); await globalThis.__finalWait; return { painted: { a: 1 }, replaced: [] }; }`);
const swap = { 'bridge.js': 'bridge.js', 'tabs/jersey-view.js': 'jersey-view.js', 'jersey-make.js': 'jersey-make.js' };
const web = pathToFileURL(WEB).href.replace(/\/?$/, '/');
const table = Object.fromEntries(Object.entries(swap).map(([k, v]) => [web + k, pathToFileURL(join(fakes, v)).href]));
register('data:text/javascript,' + encodeURIComponent(`const T = ${JSON.stringify(table)};
export async function resolve(spec, ctx, next) { const r = await next(spec, ctx); return T[r.url] ? { url: T[r.url], shortCircuit: true } : r; }`));

const { html, useState } = await import(web + 'lib.js');
const store = await import(web + 'store.js');
const { SliderRow } = await import(web + 'ui.js');
const { JerseyStudio } = await import(web + 'tabs/jersey-studio.js');
const { blank } = await import(web + 'jersey-paint.js');

const wait = (ms = 30) => new Promise((r) => setTimeout(r, ms));
const settle = async (n = 6) => { for (let i = 0; i < n; i++) await wait(25); };
const $$ = (sel) => [...W.document.querySelectorAll(sel)];
const text = () => W.document.body.textContent.replace(/\s+/g, ' ');
const button = (label) => $$('button').find((b) => b.textContent.trim() === label);
const press = async (b, detail = 1, at = {}) => { assert.ok(b, 'no such button'); b.dispatchEvent(new W.MouseEvent('click', { bubbles: true, cancelable: true, detail, ...at })); await settle(); };
const key = async (el, k) => { el.dispatchEvent(new W.KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true })); await settle(2); };
const pointer = (el, type, x) => el.dispatchEvent(new W.MouseEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: 5, button: 0, buttons: type === 'pointerup' ? 0 : 1 }));
const alerts = () => $$('[role="alert"], .cm-problem').map((e) => e.textContent.trim()).filter(Boolean);
const setValue = (el, v) => { Object.getOwnPropertyDescriptor(W.HTMLInputElement.prototype, 'value').set.call(el, v); el.dispatchEvent(new W.Event('input', { bubbles: true })); };

let root = null;
function show(node) {
  if (root) root.unmount();
  W.document.body.innerHTML = '<div id="root"></div>';
  root = W.ReactDOM.createRoot(W.document.getElementById('root'));
  root.render(node);
}
const calls = [];
let answers = {};
globalThis.__call = async (name, ...args) => { calls.push([name, ...args]); const a = answers[name]; return typeof a === 'function' ? a(...args) : (a ?? {}); };
globalThis.__painted = [];
const pics = {};
globalThis.fetch = async (url) => {
  const name = decodeURIComponent(String(url).split('/').pop());
  return { ok: true, status: 200, arrayBuffer: async () => new ArrayBuffer(8), text: async () => '', blob: async () => new Blob([pics[name] || 'PNG']) };
};

const JERSEY = { pic: 'abc', team_name: 'Halifax', title: 'Home' };
const good = (over = {}) => ({ ...blank('Halifax', 'adidas', [{ kind: 'stripe', place: 'body', from: 10, width: 5, colour: 'second' }]), ...over });
async function studio(design, { designs } = {}) {
  store.receive({ slices: { studio: { designs: designs || [{ name: design ? design.name : 'Halifax', make: 'adidas' }], busy: false } } });
  answers = { studio_load: () => ({ design: copy(design), pictures: [] }), studio_save: () => ({}), studio_use: () => ({ draft: 'x' }) };
  calls.length = 0; errors.length = 0;
  show(html`<${JerseyStudio} jersey=${JERSEY} base="/" version="1" onClose=${() => { calls.push(['onClose']); }}/>`);
  await settle();
  if (design !== undefined) await press($$('.js-mine button.r')[0]);
}
const copy = (x) => (x === undefined ? x : JSON.parse(JSON.stringify(x)));
const opened = () => !!W.document.querySelector('.js-studio');

const S = {
  // 3: a slider row goes down and up with the mouse, by drag, arrow keys and the controller (which sends arrow keys, and Cross as a click)
  async slider() {
    let seen = [];
    function T() { const [v, set] = useState(50); return html`<${SliderRow} label="Size" value=${v} min=${0} max=${100} step=${5} onChange=${(x) => { seen.push(x); set(x); }}/>`; }
    show(html`<${T}/>`); await settle(2);
    const row = () => W.document.querySelector('button.sl'), track = () => W.document.querySelector('.slide'), now = () => row().querySelector('b').textContent;
    const box = { left: 100, width: 100, right: 200, top: 0, bottom: 10, height: 10, x: 100, y: 0 };
    W.HTMLElement.prototype.getBoundingClientRect = function () { return this.classList.contains('slide') ? box : { left: 0, width: 300, right: 300, top: 0, bottom: 10, height: 10, x: 0, y: 0 }; };
    await key(row(), 'ArrowLeft'); assert.equal(now(), '45', 'ArrowLeft goes down a step');
    await key(row(), 'ArrowRight'); assert.equal(now(), '50', 'ArrowRight goes up a step');
    await press(row(), 0); assert.equal(now(), '55', 'Cross (a click with no mouse) goes up a step, as before');
    await press(row(), 1, { clientX: 20 }); assert.equal(now(), '50', 'a click left of the value goes down');
    await press(row(), 1, { clientX: 290 }); assert.equal(now(), '55', 'a click right of the value goes up');
    seen = [];
    pointer(track(), 'pointerdown', 120); await settle(2);
    assert.equal(now(), '20', 'pressing on the bar puts the value there');
    pointer(track(), 'pointermove', 180); await settle(2);
    assert.equal(now(), '80', 'dragging moves it');
    pointer(track(), 'pointerup', 180); row().dispatchEvent(new W.MouseEvent('click', { bubbles: true, detail: 1, clientX: 180 })); await settle(2);
    assert.equal(now(), '80', 'the click that ends a drag does not move it again');
    assert.deepEqual(seen, [20, 80]);
  },
  // 4: a design without letters or home colours opens with what a new design has; one with a bad layer is said and not opened
  async defaults() {
    const d = good(); delete d.letters; delete d.colours.home;
    await studio(d);
    assert.ok(opened(), 'a design without letters or home colours opens: ' + text().slice(0, 300));
    assert.deepEqual(errors.filter((e) => !/act\(/.test(e)), [], 'no page error');
    const noLetters = good(); delete noLetters.letters;
    await studio(noLetters); await wait(900);
    assert.ok(opened(), 'a design without letters opens');
    assert.match(text(), /Use it puts the pictures in Drafts, beside the ones in the game\. Nothing goes into the game from this page\./, 'the note says where Use it leads');
    assert.ok(!calls.some(([n]) => n === 'studio_save'), 'opening it does not change it: without letters the game keeps its own');
    const bad = good({ layers: [{ kind: 'picture', spot: 'crest' }] });
    await studio(bad);
    assert.ok(!opened(), 'a design with a bad layer is not opened');
    assert.match(text(), /cannot be opened/i, 'it says so in a sentence');
    assert.equal(W.document.querySelector('.js-pick') !== null, true, 'the start window stays');
    assert.deepEqual(errors.filter((e) => !/act\(/.test(e)), [], 'no page error');
  },
  // 6: "Go on with one of yours" says what went wrong in the start window
  async load_errors() {
    await studio(undefined);
    answers.studio_load = () => ({ error: 'This design could not be read.' });
    await press($$('.js-mine button.r')[0]);
    assert.ok(!opened());
    assert.match(text(), /This design could not be read\./, 'the error is in the start window');
    pics['crest.png'] = 'BAD';
    answers.studio_load = () => ({ design: good({ layers: [{ kind: 'picture', spot: 'crest', file: 'crest.png' }] }), pictures: ['crest.png'] });
    await press($$('.js-mine button.r')[0]);
    assert.ok(!opened(), 'a design whose picture cannot be read is not opened');
    assert.match(text(), /crest/, 'the picture is named: ' + text().slice(0, 400));
    assert.ok(!errors.some((e) => e.startsWith('unhandled')), 'no unhandled error: ' + errors.join(' | '));
  },
  // 8: Close while it paints: no draft, and nothing can be changed meanwhile
  async close_while_painting() {
    await studio(good());
    let go; globalThis.__finalWait = new Promise((r) => { go = r; });
    await press(button('Use it…'));
    assert.ok(button('Painting…'), 'it says it paints');
    const before = $$('.js-layers button').length;
    await press(button('Stripe'));
    assert.equal($$('.js-layers button').length, before, 'no layer is added while it paints');
    assert.ok(W.document.querySelector('.cm-jl .card-body').hasAttribute('inert'), 'the Change it part cannot be used while it paints');
    assert.ok(button('Remove').disabled && button('Undo').disabled, 'Remove and Undo are grey while it paints');
    await press(button('Close'));
    go(); await settle(8);
    assert.ok(!calls.some(([n]) => n === 'studio_use'), 'no draft is made after Close');
    globalThis.__finalWait = undefined;
  },
  // the small part for pants, socks and helmet writes the design's `gear`, and taking it off removes it
  async gear() {
    await studio(good());
    const row = (label) => $$('.switch-row').find((r) => r.textContent.trim() === label);
    const saved = async () => { await wait(900); return calls.filter(([n]) => n === 'studio_save').pop()[2]; };
    await press(row('Paint them too').querySelector('button'));
    assert.deepEqual((await saved()).gear, { pants: { colour: 'main' }, socks: { colour: 'main', stripes: 'sleeves' } });
    await press(row('Stripes from the sleeves').querySelector('button'));
    await press(row('Crest on the helmet').querySelector('button'));
    const { gear } = await saved();
    assert.deepEqual([gear.socks.stripes, gear.helmet], [[], { logo: 'crest' }]);
    await press(row('Paint them too').querySelector('button'));
    assert.equal('gear' in (await saved()), false, 'off: the team\'s own again, and no gear in the design');
    assert.deepEqual(errors, []);
  },
  // 9: the look-alike warning compares every two looks and names them
  async look_alike() {
    const d = good(); d.colours.home.main = '#111111'; d.colours.away.main = '#F4F1E6'; d.colours.third.main = '#141414';
    await studio(d);
    assert.match(text(), /Home and third look alike/, 'on Home: ' + text());
    await press(button('Third'));
    assert.match(text(), /Home and third look alike/, 'on Third');
    assert.doesNotMatch(text(), /Home and away look alike/);
  },
  // 10: a design with Home colours only paints the other looks in Home's colours, and a good painting clears an old message
  async home_only() {
    const d = good(); delete d.colours.away; delete d.colours.third;
    await studio(d);
    await press(button('Away')); await settle(4);
    assert.deepEqual(alerts(), [], 'no message on Away: ' + alerts());
    globalThis.__paintFail = true;
    await press(button('Third')); await settle(4);
    assert.deepEqual(alerts(), ['It could not be painted.'], 'a failed painting is said');
    await press(button('Home')); await settle(4);
    assert.deepEqual(alerts(), [], 'a good painting clears the message: ' + alerts());
    assert.ok(text().includes('painted'));
  },
  // 11: one drag in the colour picker, or on a slider, is one step of Undo
  async undo_drag() {
    await studio(good());
    const input = W.document.querySelector('input[type="color"]');
    const first = input.value;
    for (let i = 0; i < 80; i++) setValue(input, '#' + (0x100000 + i * 3).toString(16).toUpperCase());
    await settle(30);
    await press(button('Undo'));
    assert.equal(W.document.querySelector('input[type="color"]').value.toUpperCase(), first.toUpperCase(), 'one Undo takes the whole drag back');
    assert.ok(button('Undo').disabled, 'and that was the only step');
    const height = () => $$('button.sl').find((b) => b.textContent.startsWith('Height'));
    for (let i = 0; i < 3; i++) await key(height(), 'ArrowRight');
    assert.match(height().textContent, /11\.5 cm/);
    await press(button('Undo'));
    assert.match(height().textContent, /11 cm/, 'three presses of an arrow are three steps of Undo');
    W.HTMLElement.prototype.getBoundingClientRect = function () { return { left: 100, width: 120, right: 220, top: 0, bottom: 10, height: 10, x: 100, y: 0 }; };
    const track = () => height().querySelector('.slide');
    pointer(track(), 'pointerdown', 130); await wait(40); pointer(track(), 'pointermove', 160); await wait(40); pointer(track(), 'pointermove', 190); await wait(40); pointer(track(), 'pointerup', 190);
    await settle();
    assert.match(height().textContent, /45 cm/, 'the drag moved it: ' + height().textContent);
    await press(button('Undo'));
    assert.match(height().textContent, /Height11 cm/, 'one drag on a slider is one step of Undo: ' + height().textContent);
  },
  // Task F: "Add as a new jersey" says how many unused jerseys cannot take the design, and names no reason that may be wrong
  async new_jersey_words() {
    const { NewJerseyWindow } = await import(web + 'newjersey.js');
    const free = [{ id: 'u:a', team_name: 'Halifax', style: 'Adidas, style 4', pic: 'a', why: '' },
      { id: 'u:b', team_name: 'Quebec', style: 'Adidas, style 5', pic: 'b', why: 'You already put your own pictures on this jersey.' },
      { id: 'u:c', team_name: 'Hartford', style: 'Reebok, style 3', pic: 'c', why: 'The game has this jersey in two folders, and Overtime cannot tell which one it shows.' }];
    store.receive({ slices: { newjersey: { open: true, design: 'Halifax home', state: 'pick', error: '', free, teams: [{ value: 1, label: 'Halifax' }], own: 1,
      kinds: [{ value: 2, label: 'Third' }], roster: 'Mine', plan: null } } });
    show(html`<${NewJerseyWindow}/>`);
    await settle();
    assert.match(text(), /2 more cannot be used for this design\./, text().slice(0, 400));
    assert.doesNotMatch(text(), /another make or another kind of kit/, 'the two here have other reasons');
  },
  // Task F: the Assistant does not say that Overtime sends nothing, where its bridge sends a picture's description to a picture service
  async assistant_words() {
    const { AssistantWindow } = await import(web + 'assistant.js');
    store.receive({ slices: { assistant: { open: true, tools: [], state: '', text: '', skills: '', terminal: false, painter: { url: 'https://example.test/v1', model: 'm' } } } });
    show(html`<${AssistantWindow}/>`);
    await settle();
    assert.match(text(), /Overtime itself sends nothing, except a picture's description to a picture service you set\./, text().slice(-300));
  },
};

if (!S[scenario]) throw new Error('no scenario ' + scenario);
try { await S[scenario](); } finally { console.error = realError; if (root) root.unmount(); }
console.log('ok', scenario);
process.exit(0);
