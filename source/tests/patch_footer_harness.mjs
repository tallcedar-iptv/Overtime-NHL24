// Layout checks for the Patch footer and all bottom hints at 940x640 and 1440x900 in the made-up app.
// Run by tests/test_patch_footer_and_tips.py. argv: <debug port> <app url>
const [, , dbg, url] = process.argv;
const pages = (await (await fetch(`http://127.0.0.1:${dbg}/json`)).json()).filter((x) => x.type === 'page');
const ws = new WebSocket(pages[0].webSocketDebuggerUrl);
await new Promise((r) => { ws.onopen = r; });
let n = 0;
const waiting = new Map();
ws.addEventListener('message', (e) => {
  const m = JSON.parse(e.data);
  if (m.id) { waiting.get(m.id)?.(m.result || m.error); waiting.delete(m.id); }
});
const send = (method, params = {}) => new Promise((r) => { const id = ++n; waiting.set(id, r); ws.send(JSON.stringify({ id, method, params })); });
const js = async (e) => {
  const r = await send('Runtime.evaluate', { expression: e, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error((r.exceptionDetails.exception?.description || r.exceptionDetails.text || 'page error').split('\n')[0] + ' :: ' + e.slice(0, 200));
  return r.result?.value;
};
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const failures = [];
const check = (ok, msg) => { if (!ok) failures.push(msg); };

await send('Page.enable');
await send('Runtime.enable');
await send('Page.bringToFront');
await send('Page.navigate', { url });
for (let i = 0; i < 150 && !(await js('!!document.querySelector(".topstrip")')); i++) await wait(200);
await wait(1100);
await js(`window.__call = async (...a) => (await import('/js/bridge.js')).call(...a); 1`);
await js(`window.__call('rosters_open', 'RosterCustom0')`);
for (let i = 0; i < 100 && !(await js('!!(window.OT && window.OT.state.slices.save && window.OT.state.slices.save.roster)')); i++) await wait(200);
await wait(700);
await js(`window.__norm = (s) => String(s || '').replace(/\\s+/g, ' ').trim();
  window.__goTab = async (label) => {
    const b = [...document.querySelectorAll('.shelflist [role=tab]')].find((x) => window.__norm(x.textContent) === label);
    if (b) b.click();
    await new Promise((r) => setTimeout(r, 700));
    return !!b;
  }; 1`);
const tabLabels = await js(`[...document.querySelectorAll('.shelflist [role=tab]')].map((b) => window.__norm(b.textContent))`);

const inspectPatch = async () => js(`(() => {
  const btn = document.querySelector('.gp-patch');
  if (!btn) return { missing: true };
  const rect = (el) => { const r = el.getBoundingClientRect(); return { top: r.top, bottom: r.bottom, left: r.left, right: r.right, width: r.width, height: r.height }; };
  const clip = (el) => {
    const r = rect(el);
    let top = Math.max(0, r.top), bottom = Math.min(innerHeight, r.bottom);
    let left = Math.max(0, r.left), right = Math.min(innerWidth, r.right);
    let p = el.parentElement;
    while (p) {
      const s = getComputedStyle(p);
      if (/(auto|scroll|hidden|clip)/.test(s.overflowY + ' ' + s.overflowX)) {
        const pr = p.getBoundingClientRect();
        top = Math.max(top, pr.top); bottom = Math.min(bottom, pr.bottom);
        left = Math.max(left, pr.left); right = Math.min(right, pr.right);
      }
      p = p.parentElement;
    }
    return { top, bottom, left, right, width: Math.max(0, right - left), height: Math.max(0, bottom - top) };
  };
  const target = document.querySelector('.gp-to .r');
  const note = document.querySelector('.gp-to .gp-note');
  const info = (el) => {
    if (!el) return null;
    const own = rect(el), c = clip(el);
    return { own, clipped: c, visible: c.width > 1 && c.height > 1,
      whole: c.width > 1 && c.height > 1 && c.top <= own.top + 1 && c.bottom >= own.bottom - 1 };
  };
  const b = { own: rect(btn), clipped: clip(btn) };
  b.visible = b.clipped.width > 1 && b.clipped.height > 1;
  return { button: b, target: info(target), note: info(note), noteText: note ? note.textContent.trim() : '',
    patch: btn.textContent.trim(),
    scroll: (() => { let p = btn.parentElement, a = []; while (p) { const s = getComputedStyle(p); if (/(auto|scroll)/.test(s.overflowY)) a.push({ cls: p.className, top: p.scrollTop, max: p.scrollHeight - p.clientHeight }); p = p.parentElement; } return a; })() };
})()`);

const setScroll = async (frac) => js(`(() => {
  const btn = document.querySelector('.gp-patch');
  let p = btn && btn.parentElement;
  while (p) {
    const s = getComputedStyle(p);
    if (/(auto|scroll)/.test(s.overflowY) && p.scrollHeight > p.clientHeight) break;
    p = p.parentElement;
  }
  if (!p) return false;
  p.scrollTop = Math.round((p.scrollHeight - p.clientHeight) * ${frac});
  return true;
})()`);

const setCards = async (open) => js(`(async () => {
  for (let i = 0; i < 4; i++) {
    const b = document.querySelectorAll('.gp-card .fold > button')[i];
    if (b && (b.getAttribute('aria-expanded') === 'true') !== ${open}) {
      b.click();
      await new Promise((r) => setTimeout(r, 350));
    }
  }
  return [...document.querySelectorAll('.gp-card .fold > button')].map((b) => b.getAttribute('aria-expanded'));
})()`);

for (const [w, h] of [[940, 640], [1440, 900]]) {
  await send('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: 1, mobile: false });
  await wait(600);
  const found = await js(`window.__goTab('Patch')`);
  check(found, `no Patch tab at ${w}x${h}`);
  await wait(500);
  for (const open of [false, true]) {
    const states = await setCards(open);
    check(Array.isArray(states) && states.length > 0 && states.every((x) => (x === 'true') === open),
      `could not set cards open=${open} at ${w}x${h}: ${JSON.stringify(states)}`);
    await wait(400);
    for (const frac of [0, 0.25, 0.5, 0.75, 1]) {
      await setScroll(frac);
      await wait(250);
      const g = await inspectPatch();
      if (!g || g.missing) { check(false, `no Patch button at ${w}x${h}`); break; }
      if (g.button.visible) {
        const mode = open ? 'all cards open' : 'cards closed';
        check(!!g.target && g.target.whole, `at ${w}x${h} ${mode} scroll ${frac}: Save to row not fully in view while button is: ${JSON.stringify({ button: g.button, target: g.target })}`);
        check(!!g.note && g.note.whole, `at ${w}x${h} ${mode} scroll ${frac}: footer sentence not fully in view while button is: ${JSON.stringify({ button: g.button, note: g.note, text: g.noteText })}`);
        check(/backup is made first/i.test(g.noteText), `at ${w}x${h}: footer sentence is not the target sentence: ${JSON.stringify(g.noteText)}`);
      }
    }
  }
}

await send('Emulation.setDeviceMetricsOverride', { width: 940, height: 640, deviceScaleFactor: 1, mobile: false });
await wait(500);
for (const label of tabLabels) {
  const found = await js(`window.__goTab(${JSON.stringify(label)})`);
  if (!found) { check(false, `tab not found: ${label}`); continue; }
  await wait(300);
  await js(`window.OT.receive({ slices: { status: { text: '', tone: 'info', progress: null, busy: false } } }); 1`);
  await wait(150);
  const ts = await js(`(() => [...document.querySelectorAll('.helpbar .status')]
    .filter((el) => el.getClientRects().length > 0 && el.getBoundingClientRect().width > 0)
    .map((el) => ({ text: el.textContent.trim(), cls: el.className, scroll: el.scrollWidth, client: el.clientWidth,
      width: el.getBoundingClientRect().width })))()`);
  check(ts.length === 1, `expected one visible hint on ${label}, got ${JSON.stringify(ts)}`);
  for (const t of ts) {
    check(/\btip\b/.test(t.cls), `status on ${label} is not the hint: ${JSON.stringify(t)}`);
    check(t.scroll <= t.client + 1, `hint cut off on ${label} at 940x640: ${JSON.stringify(t)}`);
  }
}
if (failures.length) {
  for (const f of failures) console.log('FAIL', f);
  process.exit(1);
}
console.log('PATCH FOOTER AND TIPS OK', JSON.stringify({ tabs: tabLabels }));
process.exit(0);
