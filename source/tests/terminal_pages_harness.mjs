// The pages that show something of the TallCedar terminal, drawn with React in jsdom with made-up slices:
// node terminal_pages_harness.mjs <web/js folder> <scenario> [<web/js folder of the files before 02_context-buttons>].
// OT24_JSDOM is a folder whose node_modules holds jsdom. Made up: Python (call) and the slices. Real: the pages, ui.js, store.js.
// Scenarios: assistant (the Assistant window's three steps, 01_easy-start), off (02: without a set-up terminal not one trace on the
// Tuner and a team's page, and with a third folder each page's HTML is the same as before the feature), on (one button each).
import assert from 'node:assert/strict';
import { createRequire, register } from 'node:module';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const [, , WEB, scenario, BEFORE] = process.argv;
const { JSDOM } = createRequire(join(process.env.OT24_JSDOM || '.', 'x.js'))('jsdom');
const dom = new JSDOM('<!doctype html><body><div id="root"></div></body>', { pretendToBeVisual: true, runScripts: 'outside-only', url: 'http://127.0.0.1/' });
const W = dom.window;
for (const f of ['react.production.min.js', 'react-dom.production.min.js']) W.eval(readFileSync(join(WEB, '..', 'vendor', f), 'utf8'));
globalThis.window = W;
W.ResizeObserver = globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} };
W.IntersectionObserver = globalThis.IntersectionObserver = class { observe() {} unobserve() {} disconnect() {} };
for (const k of ['document', 'HTMLElement', 'HTMLInputElement', 'Node', 'Event', 'MouseEvent', 'KeyboardEvent', 'requestAnimationFrame', 'cancelAnimationFrame',
  'getComputedStyle', 'location', 'navigator', 'Image']) Object.defineProperty(globalThis, k, { configurable: true, value: W[k] });
const errors = [];
W.console.error = (...a) => errors.push(a.join(' '));
console.error = (...a) => { errors.push(a.join(' ')); };
process.on('unhandledRejection', (e) => { errors.push('unhandled: ' + (e && e.message)); });

// Python is made up: one bridge.js in place of the real one, for every web folder drawn here
const fakes = mkdtempSync(join(tmpdir(), 'terminal-fakes-'));
writeFileSync(join(fakes, 'bridge.js'), `export const call = (...a) => globalThis.__call(...a); export const params = new URLSearchParams(); export const mode = 'window'; export const offline = false;`);
const folders = [WEB, BEFORE].filter(Boolean).map((f) => pathToFileURL(f).href.replace(/\/?$/, '/'));
const table = Object.fromEntries(folders.map((f) => [f + 'bridge.js', pathToFileURL(join(fakes, 'bridge.js')).href]));
register('data:text/javascript,' + encodeURIComponent(`const T = ${JSON.stringify(table)};
export async function resolve(spec, ctx, next) { const r = await next(spec, ctx); return T[r.url] ? { url: T[r.url], shortCircuit: true } : r; }`));

const wait = (ms = 25) => new Promise((r) => setTimeout(r, ms));
const settle = async (n = 8) => { for (let i = 0; i < n; i++) await wait(); };
const $$ = (sel) => [...W.document.querySelectorAll(sel)];
const text = () => W.document.body.textContent.replace(/\s+/g, ' ');
const button = (label) => $$('button').find((b) => b.textContent.trim() === label);
const press = async (b) => { assert.ok(b, 'no such button'); b.dispatchEvent(new W.MouseEvent('click', { bubbles: true, cancelable: true, detail: 1 })); await settle(); };

const calls = [];
let answers = {};
globalThis.__call = async (name, ...args) => { calls.push([name, ...args]); const a = answers[name]; return typeof a === 'function' ? a(...args) : (a ?? {}); };
globalThis.fetch = async () => ({ ok: true, status: 200, arrayBuffer: async () => new ArrayBuffer(8), text: async () => '', json: async () => ({}), blob: async () => new W.Blob(['PNG']) });

let root = null;
async function show(node) {
  if (root) root.unmount();
  W.document.body.innerHTML = '<div id="root"></div>';
  root = W.ReactDOM.createRoot(W.document.getElementById('root'));
  root.render(node);
  await settle();
}

// made-up slices of a ready Tuner and a team's page that has been read
const TUNER = { state: 'ready', text: '', gen: 1, total: 2, changed: 1, applied: 0, version: '01.00', pending: true, stale: '', can_apply: true,
  can_reset: true, presets: [{ id: 'p', name: 'Heavier skating', by: 'someone', about: 'x', count: 2, left: 0, on: false, part: 0 }] };
const ROWS = { gen: 1, total: 2, offset: 0, limit: 50, all: 2, groups: [{ id: 'known', label: 'Best known', count: 2 }],
  rows: [{ key: 'a', name: 'StickReach', words: 'Stick reach', about: 'How far a stick reaches', kind: 'float', value: 1.2, game: 1, lo: 0, hi: 2, changed: true, waiting: true },
    { key: 'b', name: 'Burst', words: 'Burst kick', about: '', kind: 'bool', value: true, game: true, lo: 0, hi: 1, changed: false, waiting: false }] };
const TEAM = { state: 'ready', error: '', busy: false, game: true, key: 'k1', team: 7, note: '', shared: [], why: '', can: { read: true, write: true },
  teams: [{ id: 7, name: 'Halifax Mooseheads', league: 'qmjhl', league_name: 'QMJHL' }, { id: 8, name: 'Moncton Wildcats', league: 'qmjhl', league_name: 'QMJHL' }],
  groups: [{ id: 'logo', label: 'Logos', pictures: [{ key: 'p1', title: 'Primary logo', file: 'logo_7.dds', ice: null, w: 512, h: 512, fmt: 'BC3', mine: false }] }],
  colours: [{ label: 'Home', colours: [{ field: 'c1', label: 'Primary', value: '1D428A' }] }] };

async function pages(web, helper) {
  const store = await import(web + 'store.js');
  const { html } = await import(web + 'lib.js');
  const Tuner = (await import(web + 'tabs/suite-tuner.js')).default;
  const Team = (await import(web + 'tabs/suite-team.js')).default;
  answers = { suite_tuner_list: () => JSON.parse(JSON.stringify(ROWS)), helper_look: () => helper || {} };
  const slices = { suite_tuner: TUNER, suite_team: TEAM };
  if (helper !== undefined) slices.helper = helper;
  store.receive({ meta: { preview_base: '/p/' }, slices });
  const out = {};
  await show(html`<${Tuner} active=${true} busy=${false}/>`);
  out.tuner = W.document.body.innerHTML;
  await show(html`<${Team} active=${true} go=${() => {}}/>`);
  out.team = W.document.body.innerHTML;
  return { out, store, html, Tuner, Team };
}

const WORDS = ['Ask why', 'Help me tune', 'Design with AI', 'TallCedar', 'terminal', 'askai'];
const S = {
  async off() {
    const here = WEB && pathToFileURL(WEB).href.replace(/\/?$/, '/');
    for (const helper of [undefined, { ready: false }, { ready: 'yes' }]) {
      const { out } = await pages(here, helper);
      for (const [page, h] of Object.entries(out)) {
        assert.ok(h.includes('Stick reach') || h.includes('Halifax'), `${page} was drawn`);
        for (const w of WORDS) assert.ok(!h.toLowerCase().includes(w.toLowerCase()), `${page} shows "${w}" without a set-up terminal (${JSON.stringify(helper)})`);
      }
      if (BEFORE) {
        const before = (await pages(pathToFileURL(BEFORE).href.replace(/\/?$/, '/'), helper)).out;
        assert.equal(out.tuner, before.tuner, 'the Tuner is drawn as before 02_context-buttons');
        assert.equal(out.team, before.team, "a team's page is drawn as before 02_context-buttons");
      }
    }
  },
  async on() {
    const { store, html, Tuner, Team } = await pages(pathToFileURL(WEB).href.replace(/\/?$/, '/'), { ready: true });
    answers.helper_look = () => ({ ready: true });
    store.receive({ slices: { helper: { ready: true } } });
    await show(html`<${Tuner} active=${true} busy=${false}/>`);
    assert.equal($$('button.askai').length, 1);
    calls.length = 0;
    await press(button('Help me tune'));
    assert.deepEqual(calls.filter((c) => c[0] === 'helper_ask'), [['helper_ask', 'tune', '']]);
    await show(html`<${Team} active=${true} go=${() => {}}/>`);
    assert.equal($$('button.askai').length, 1);
    calls.length = 0;
    await press(button('Design with AI'));
    assert.deepEqual(calls.filter((c) => c[0] === 'helper_ask'), [['helper_ask', 'team', 'p1']]);
    assert.ok(!text().includes('Ask why'), 'Ask why is only in the question after a crash');
    store.receive({ slices: { helper: { ready: false } } });     // signed out: gone at once
    await settle();
    assert.equal($$('button.askai').length, 0);
  },
  async assistant() {
    const web = pathToFileURL(WEB).href.replace(/\/?$/, '/');
    const store = await import(web + 'store.js');
    const { html } = await import(web + 'lib.js');
    const { AssistantWindow } = await import(web + 'assistant.js');
    const base = { open: true, tools: [], state: '', text: '', skills: '', terminal: true, painter: null };
    const put = async (s) => { store.receive({ slices: { assistant: { ...base, ...s } } }); await show(html`<${AssistantWindow}/>`); };
    await put({ pi: { state: 'missing', text: 'pi, a free program, is not on this PC yet.', can: true }, ready: null });
    assert.ok(button('Get pi') && button("Open pi's page") && button('Check again'), 'missing pi: Get pi, its page, Check again');
    assert.ok(button('Open').disabled, 'Open waits for pi');
    assert.ok(text().includes('type /login') && !button('Sign out'));
    await put({ pi: { state: 'ok', text: 'pi 1.12.0 is on this PC.', can: true }, ready: null, key: true });
    assert.ok(text().includes('type /login') && button('Sign out'), 'a key typed in the terminal can be removed before it ever worked');
    await put({ pi: { state: 'missing', text: 'pi, a free program, is not on this PC yet.', can: true }, ready: null });
    calls.length = 0;
    await press(button('Get pi'));
    assert.deepEqual(calls, [['terminal_pi']]);
    await put({ pi: { state: 'nonode', text: 'pi needs Node.js.', can: false }, ready: null });
    assert.ok(!button('Get pi') && button("Open pi's page"), 'no Node.js: no install, the page is the way on');
    await put({ pi: { state: 'old', text: 'pi 1.10.4 is too old.', can: true }, ready: null });
    assert.ok(button('Update pi'));
    await put({ pi: { state: 'ok', text: 'pi 1.13.0 is on this PC.', note: 'pi 1.13.0 is newer than the ones tried.', can: true }, ready: null });
    assert.ok(!button('Get pi') && !button("Open pi's page") && !button('Open').disabled && text().includes('newer than the ones tried'));
    await put({ pi: { state: 'ok', text: 'pi 1.12.0 is on this PC.', can: true }, ready: { service: 'deepseek', model: 'deepseek-v4-pro', images: false } });
    assert.ok(text().includes('deepseek, deepseek-v4-pro. It cannot see pictures') && button('Sign out'));
    assert.equal($$('input[type="password"]').filter((i) => !i.closest('.as-more')).length, 0, 'no key field for the terminal');
    calls.length = 0;
    await press(button('Sign out'));
    assert.deepEqual(calls, [['terminal_signout']]);
    await put({ pi: { state: 'ok', text: 'pi 1.12.0 is on this PC.', can: true }, ready: { service: 'deepseek', model: 'deepseek-flash', images: true } });
    assert.ok(text().includes('It can see pictures.'));
  },
};

await S[scenario]();
const bad = errors.filter((e) => !/Warning:|act\(/.test(e));
assert.deepEqual(bad, [], 'no errors on the page');
console.log('OK', scenario);
process.exit(0);
