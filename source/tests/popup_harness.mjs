// Settings' notes as popups, in headless Edge against the made-up app of tools/screenshot_app.py.
// Run by test_setting_popups.py. argv: <debug port> <app url>.
const [, , dbg, url] = process.argv;
const t = (await (await fetch(`http://127.0.0.1:${dbg}/json`)).json()).filter((x) => x.type === 'page')[0];
const ws = new WebSocket(t.webSocketDebuggerUrl);
await new Promise((r) => { ws.onopen = r; });
let n = 0, bad = 0;
const waiting = new Map();
ws.addEventListener('message', (e) => {
  const m = JSON.parse(e.data);
  if (m.id) { waiting.get(m.id)?.(m.result || m.error); waiting.delete(m.id); }
  if (m.method === 'Runtime.exceptionThrown') { bad++; console.log('PAGE ERROR', m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text); }
});
const send = (method, params = {}) => new Promise((r) => { const id = ++n; waiting.set(id, r); ws.send(JSON.stringify({ id, method, params })); });
const js = async (e) => {
  const r = await send('Runtime.evaluate', { expression: e, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error((r.exceptionDetails.exception?.description || r.exceptionDetails.text || 'page error').split('\n')[0] + ' :: ' + e.slice(0, 200));
  return r.result?.value;
};
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const must = (ok, why) => { if (!ok) throw new Error(why); };
async function waitFor(expr, ms = 10000) {
  const end = Date.now() + ms;
  while (Date.now() < end) { if (await js(expr)) return true; await wait(100); }
  throw new Error('Timed out: ' + expr);
}

await send('Page.enable');
await send('Runtime.enable');
await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
await send('Emulation.setFocusEmulationEnabled', { enabled: true });
await send('Page.bringToFront');
await send('Page.addScriptToEvaluateOnNewDocument', { source: `
  window.__pads = [];
  Object.defineProperty(navigator, 'getGamepads', { configurable: true, value: () => window.__pads });` });
await send('Page.navigate', { url });
await waitFor('!!document.querySelector(".topstrip")', 20000);
await wait(900);
await js(`document.querySelector('.shelflist [role=tab].tab-setup').click()`);
await wait(900);

const group = async (label) => {
  await js(`document.querySelector('.pagebar [data-drop="main"] .dd-btn').click()`); await wait(200);
  await js(`[...document.querySelectorAll('.pagebar .pan button')].find((b) => b.textContent.trim() === ${JSON.stringify(label)}).click()`); await wait(500);
};
const NOTES = {
  'Frame rate': 'NHL 24 is made for 60: a higher limit gives rougher dips.',
  'Cutscenes and menus': 'At your limit of 90, these run at 45.',
  'Render resolution': '1080p, the size the game draws at by itself.',
  'Experimental frame generation (2x)': 'Once off, it cannot be switched on again. Missing beside nhl24.exe: sl.common.dll.',
};
await group('Performance');
await js(`(() => { const s = window.OT.state.slices.setup;
  const card = { ...s.card, fps: 90, fps_note: ${JSON.stringify(NOTES['Frame rate'])}, cutscenes: true,
    cutscene_choices: [{ value: true, label: 'Full speed' }, { value: false, label: 'Half the limit (45)' }],
    cutscene_note: ${JSON.stringify(NOTES['Cutscenes and menus'])}, frame_gen: true, frame_gen_times: 2,
    frame_gen_why: 'Missing beside nhl24.exe: sl.common.dll', frame_gen_note: ${JSON.stringify(NOTES['Experimental frame generation (2x)'])} };
  const render = { value: 'auto', drawn: '1920 x 1080', weaker: false, note: ${JSON.stringify(NOTES['Render resolution'])},
    options: [{ value: 'auto', label: 'Automatic' }, { value: '1920x1080', label: '1080p' }] };
  window.OT.receive({ slices: { setup: { ...s, card, render } } }); return 1; })()`);
await wait(400);

await js(`(() => {
  window.__norm = (s) => String(s || '').replace(/\\s+/g, ' ').trim();
  window.__row = (label) => [...document.querySelectorAll('.tab-setup .su-panel .su-rrow')].find((r) =>
    window.__norm(r.querySelector('.su-rl')?.textContent) === label);
  window.__dot = (label) => window.__row(label)?.querySelector('.info-dot');
  window.__tip = () => window.__norm(document.querySelector('[role=tooltip]')?.textContent);
  window.__control = (label) => window.__row(label).querySelector('.su-rc button').focus();
  window.__where = () => window.__norm(document.activeElement.closest('.su-rrow')?.querySelector('.su-rl')?.textContent);
  window.__help = () => window.__norm(document.querySelector('.helpbar .keys').textContent);
  window.__tools = () => !!document.querySelector('[data-drop="tools"] .pan, .dd.open .pan');
  return 1; })()`);

// 1. the long notes are not on the page; each of those rows has a "?"; a row that cannot work says so without colour alone
const shown = await js(`window.__norm(document.querySelector('.tab-setup').innerText)`);
for (const [label, text] of Object.entries(NOTES)) {
  must(!shown.includes(text), `"${label}" still has its note on the page`);
  must(await js(`!!window.__dot(${JSON.stringify(label)})`), `"${label}" has no "?"`);
}
const mark = async (label) => js(`(() => { const d = window.__dot(${JSON.stringify(label)}); const m = d.querySelector('.info-mark');
  return { mark: !!m && m.getClientRects().length > 0 && m.textContent.trim(), name: d.getAttribute('aria-label') }; })()`);
let m = await mark('Experimental frame generation (2x)');
must(m.mark === '!' && /problem/i.test(m.name), 'missing files need a mark and a name: ' + JSON.stringify(m));
m = await mark('Cutscenes and menus');
must(!m.mark && !/problem/i.test(m.name), 'a plain note has no mark: ' + JSON.stringify(m));
must(await js(`!window.__dot('PS4 Pro mode')`), 'a row with nothing to say has no "?"');

// 2. mouse over the "?" shows it, keyboard focus too
const at = await js(`(() => { const r = window.__dot('Cutscenes and menus').getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2 }; })()`);
await send('Input.dispatchMouseEvent', { type: 'mouseMoved', ...at });
await wait(250);
must((await js('window.__tip()')).includes(NOTES['Cutscenes and menus']), 'hover should show the note');
await send('Input.dispatchMouseEvent', { type: 'mouseMoved', x: 1300, y: 700 });
await wait(400);
must(await js('!window.__tip()'), 'the note should go when the mouse leaves');
await js(`window.__dot('Render resolution').focus()`);
await wait(250);
must((await js('window.__tip()')).includes(NOTES['Render resolution']), 'keyboard focus should show the note');
await js('document.activeElement.blur()');
await wait(400);

// 3. the controller
await js(`(() => {
  const buttons = Array.from({ length: 16 }, () => ({ pressed: false, value: 0 }));
  const pad = { index: 0, id: 'made-up standard pad', connected: true, mapping: 'standard', axes: [0, 0, 0, 0], buttons };
  window.__pads = [pad];
  const ce = new Event('gamepadconnected');
  Object.defineProperty(ce, 'gamepad', { value: pad });
  window.dispatchEvent(ce);
  const frame = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  window.__press = async (i) => { pad.buttons[i] = { pressed: true, value: 1 }; await frame(); await sleep(20);
    pad.buttons[i] = { pressed: false, value: 0 }; await frame(); await sleep(260); };
  return 1; })()`);
await wait(300);
const BACK = 1, OPTIONS = 9, DOWN = 13;
const press = (i) => js(`window.__press(${i})`);
await press(DOWN);                                   // a first press, so the pad is in use

await js(`window.__control('Cutscenes and menus')`);
await wait(150);
must(/Info/.test(await js('window.__help()')), 'the help line should say Info on such a row');
await press(OPTIONS);
must((await js('window.__tip()')).includes(NOTES['Cutscenes and menus']), 'Options on the setting should open its note');
must(await js('!window.__tools()'), 'and not Tools');
await press(OPTIONS);
must(await js('!window.__tip()'), 'Options again should close it');
await press(OPTIONS);
await press(BACK);
must(await js('!window.__tip()'), 'Back should close it');
must(await js(`window.__where() === 'Cutscenes and menus'`), 'Back should leave the focus on the row');
await press(OPTIONS);
must(await js('!!window.__tip()'), 'open again');
await press(DOWN);
must(await js(`window.__where() === 'Render resolution' && document.activeElement.matches('.su-stepbox')`), 'down goes to the next setting, not to a "?": ' + await js('window.__where()'));
must(await js('!window.__tip()'), 'moving to another row should close it');

await js(`window.__control('PS4 Pro mode')`);
await wait(150);
must(!/Info/.test(await js('window.__help()')), 'no Info on a row without a note');
await press(OPTIONS);
must(await js('window.__tools() && !window.__tip()'), 'Options elsewhere should open Tools');
await press(BACK);

// the keyboard mirror of Options
await js(`window.__control('Frame rate')`);
await js(`document.activeElement.dispatchEvent(new KeyboardEvent('keydown', { key: 'o', bubbles: true }))`);
await wait(250);
must((await js('window.__tip()')).includes(NOTES['Frame rate']), 'the O key should open the note like Options');
await js(`window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))`);
await wait(200);

// 4. Game settings: lists, no boxes that step by one on Graphics, and the focused row's help in the bottom line
await group('Game');
await js(`[...document.querySelectorAll('.tab-setup button')].find((b) => /Game settings/.test(b.textContent)).click()`);
await waitFor(`!!document.querySelector('.modal-back .emu-tabs')`, 12000);
await js(`[...document.querySelectorAll('.modal-back .emu-tab')].find((b) => b.textContent.trim() === 'Graphics').click()`);
await wait(300);
must(await js(`!document.querySelector('.modal-back .emu-groups input[type=number]')`), 'no number boxes on Graphics');
for (const label of ['Frame rate limit', 'Window size']) {
  must(await js(`(() => { const row = [...document.querySelectorAll('.modal-back .emu-row')].find((r) => r.querySelector('.emu-label')?.textContent === ${JSON.stringify(label)});
    const s = row && row.querySelector('select'); if (!s) return false; s.focus(); return true; })()`), `${label} should be a list`);
  await wait(200);
  must(await js(`document.querySelector('.modal-back .emu-help b')?.textContent === ${JSON.stringify(label)}`), `the bottom line should follow the focus to ${label}`);
}
must(bad === 0, 'page errors');
console.log('POPUPS OK');
process.exit(0);
