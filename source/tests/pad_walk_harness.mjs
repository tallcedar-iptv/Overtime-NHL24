// Walks every page of the made-up app with a fake standard pad only: every enabled control on the page is reached,
// every page-bar dropdown opens with its own button and stays inside 1440x900 and 940x640, Xbox signs switch,
// Square saves, Triangle focuses search and the right stick steps subpages / moves faster. No mouse event is sent.
// Run by tests/test_pad_tasks.py. argv: <debug port> <app url>
import fs from 'node:fs';

const [, , dbg, url] = process.argv;
const pages = (await (await fetch(`http://127.0.0.1:${dbg}/json`)).json()).filter((x) => x.type === 'page');
const t = pages[0];
const ws = new WebSocket(t.webSocketDebuggerUrl);
await new Promise((r) => { ws.onopen = r; });
let n = 0, bad = 0;
const waiting = new Map();
ws.addEventListener('message', (e) => {
  const m = JSON.parse(e.data);
  if (m.id) { waiting.get(m.id)?.(m.result || m.error); waiting.delete(m.id); }
  if (m.method === 'Runtime.exceptionThrown') { bad++; console.log('PAGE ERROR', m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text); }
  if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') { bad++; console.log('CONSOLE ERROR', m.params.args.map((a) => a.value ?? a.description).join(' ').slice(0, 600)); }
});
const send = (method, params = {}) => new Promise((r) => { const id = ++n; waiting.set(id, r); ws.send(JSON.stringify({ id, method, params })); });
const js = async (e) => {
  const r = await send('Runtime.evaluate', { expression: e, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error((r.exceptionDetails.exception?.description || r.exceptionDetails.text || 'page error').split('\n')[0] + ' :: ' + e.slice(0, 240));
  return r.result?.value;
};
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

await send('Page.enable');
await send('Runtime.enable');
await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
await send('Emulation.setFocusEmulationEnabled', { enabled: true });
await send('Page.bringToFront');
await send('Page.addScriptToEvaluateOnNewDocument', { source: `
  window.__pads = [];
  Object.defineProperty(navigator, 'getGamepads', { configurable: true, value: () => window.__pads });
  const realFetch = window.fetch.bind(window);
  window.__called = [];
  window.fetch = async function(url, opts) {
    const s = String(url);
    const m = s.match(/\\/api\\/([A-Za-z0-9_]+)/);
    if (m) {
      let args = [];
      try { args = JSON.parse((opts && opts.body) || '{}').args || []; } catch (err) { args = []; }
      window.__called.push({ name: m[1], args });
      if (m[1] === 'save') return new Response(JSON.stringify({ ok: true }), { status: 200, headers: { 'Content-Type': 'application/json' } });
    }
    return realFetch(url, opts);
  };
` });
await send('Page.navigate', { url });
for (let i = 0; i < 120 && !(await js('!!document.querySelector(".topstrip")')); i++) await wait(200);
await wait(1200);
await js(`window.__call = async (...a) => (await import('/js/bridge.js')).call(...a); 1`);
await js(`window.__call('rosters_open', 'RosterCustom0')`);
for (let i = 0; i < 100 && !(await js('!!(window.OT && window.OT.state.slices.save && window.OT.state.slices.save.roster)')); i++) await wait(200);
await wait(900);

await js(`(() => {
  const buttons = Array.from({ length: 16 }, () => ({ pressed: false, value: 0 }));
  const pad = { index: 0, id: 'made-up standard pad', connected: true, mapping: 'standard', axes: [0, 0, 0, 0], buttons };
  window.__pads = [pad];
  const ce = new Event('gamepadconnected');
  Object.defineProperty(ce, 'gamepad', { value: pad });
  window.dispatchEvent(ce);
  window.__sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  window.__frame = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  window.__press = async (i, hold = 18, rest = 28) => {
    const p = window.__pads[0];
    p.buttons[i] = { pressed: true, value: 1 };
    await window.__frame();
    if (hold) await window.__sleep(hold);
    p.buttons[i] = { pressed: false, value: 0 };
    await window.__frame();
    await window.__sleep(rest);
  };
  window.__rstick = async (dx, dy) => {
    const p = window.__pads[0];
    p.axes[2] = dx; p.axes[3] = dy;
    await window.__frame();
    await window.__sleep(55);
    p.axes[2] = 0; p.axes[3] = 0;
    await window.__frame();
    await window.__sleep(60);
  };
  window.__norm = (s) => String(s || '').replace(/\\s+/g, ' ').trim();
  window.__label = (el) => window.__norm([
    el.getAttribute('aria-label'), el.getAttribute('placeholder'), el.textContent,
  ].filter(Boolean).join(' '));
  window.__usable = (el) => {
    if (!el || el.disabled || el.getAttribute('aria-disabled') === 'true') return false;
    if (el.closest && el.closest('[hidden], [aria-hidden="true"]')) return false;
    const shut = el.closest && el.closest('details:not([open])');
    if (shut && !(el.tagName === 'SUMMARY' && el.parentElement === shut)) return false;
    if (el.tabIndex < 0 && !el.hasAttribute('data-pad')) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && el.getClientRects().length > 0;
  };
  window.__root = () => {
    const modals = [...document.querySelectorAll('.modal-back')];
    return modals.length ? modals[modals.length - 1] : document;
  };
  window.__target = (spec) => {
    const root = window.__root();
    const sel = typeof spec === 'string' ? 'button, a[href], input, select, textarea, [tabindex], [role="tab"], [data-pad]' : (spec.sel || 'button, a[href], input, select, textarea, [tabindex], [role="tab"], [data-pad]');
    const text = typeof spec === 'string' ? spec : spec.text;
    const exact = typeof spec === 'object' && !!spec.exact;
    const tag = typeof spec === 'object' && spec.tag;
    const all = [...root.querySelectorAll(sel)].filter(window.__usable).filter((el) => {
      if (tag && !el.matches(tag)) return false;
      if (!text) return true;
      const l = window.__label(el);
      return exact ? l === window.__norm(text) : l.toLowerCase().includes(String(text).toLowerCase());
    });
    return all.length ? all[0] : null;
  };
  window.__focusIn = (root, el) => !!(root && root.contains && root.contains(el));
  window.__allItems = () => {
    const root = (typeof window.__root === 'function' && window.__root()) || document.getElementById('app') || document.body;
    const sel = 'button, a[href], input, select, textarea, summary, [tabindex], [role="tab"], [data-pad]';
    return [...root.querySelectorAll(sel)].filter(window.__usable).map((el) => {
      const r = el.getBoundingClientRect();
      return { el, id: el, group: el.closest('[data-pad-group]'), x: r.left, y: r.top, w: r.width, h: r.height };
    }).filter((i) => i.w > 0 && i.h > 0);
  };
  window.__neighbors = (items, cur) => {
    const z = items.find((i) => i.el === cur);
    if (!z) return {};
    const same = (el) => z.group !== null && z.group !== undefined && el.group === z.group;
    const next = (dir) => {
      const a = { left: z.x, top: z.y, right: z.x + z.w, bottom: z.y + z.h };
      const down = dir === 'down', up = dir === 'up', right = dir === 'right';
      const best = (list) => {
        let found = null, score = Infinity, foundBand = null, bandScore = Infinity;
        for (const el of list) {
          if (el.id === z.id) continue;
          const b = { left: el.x, top: el.y, right: el.x + el.w, bottom: el.y + el.h };
          const dx = (b.left + b.right) / 2 - (a.left + a.right) / 2;
          const dy = (b.top + b.bottom) / 2 - (a.top + a.bottom) / 2;
          let along, across, band;
          if (down || up) {
            if (down ? b.top < a.bottom - 2 : b.bottom > a.top + 2) continue;
            along = Math.abs(dy); across = Math.abs(dx);
            band = b.left < a.right - 2 && b.right > a.left + 2;
          } else {
            if (right ? b.left < a.right - 2 : b.right > a.left + 2) continue;
            along = Math.abs(dx); across = Math.abs(dy);
            band = b.top < a.bottom - 2 && b.bottom > a.top + 2;
          }
          const sc = along + across * 3;
          if (sc < score) { score = sc; found = el.id; }
          const bs = along * 1000 + across;
          if (band && bs < bandScore) { bandScore = bs; foundBand = el.id; }
        }
        return foundBand || found;
      };
      if (dir === 'down' && cur.closest && cur.closest('.pagebar')) {
        const pane = [...document.querySelectorAll('.pane:not([hidden]), .tpane:not([hidden])')]
          .find((el) => String(el.className || '').split(/\\s+/).some((c) => c.startsWith('tab-')));
        if (pane) {
          const inner = best(items.filter((i) => i !== z && pane.contains(i.el)));
          if (inner) return inner;
        }
      }
      const sameList = items.filter((i) => i !== z && same(i));
      const rest = items.filter((i) => !same(i));
      return best(sameList) || best(rest);
    };
    const out = {};
    for (const dir of ['up', 'down', 'left', 'right']) {
      let dest = null;
      if (cur.matches && cur.matches('select.st-select') && (dir === 'left' || dir === 'right')) {
        const sib = dir === 'left' ? cur.previousElementSibling : cur.nextElementSibling;
        if (sib && sib.matches && sib.matches('button.st-arrow') && window.__usable(sib)) dest = sib;
      } else if (cur.matches && cur.matches('select') && (dir === 'left' || dir === 'right')) {
        dest = null;
      } else if (cur.matches && cur.matches('[data-step], [data-slider]') && (dir === 'left' || dir === 'right')) {
        dest = null;
      } else if (cur.matches && cur.matches('.tbl-body') && (dir === 'up' || dir === 'down')) {
        dest = null;
      } else if (cur.matches && cur.matches('input[type=range]') && (dir === 'left' || dir === 'right')) {
        dest = null;
      } else {
        dest = next(dir);
      }
      out[dir] = dest || null;
    }
    return out;
  };
  window.__nextPress = (items, active, target) => {
    const map = new Map(items.map((i) => [i.el, i]));
    const key = (el) => el;
    const prev = new Map();
    const seen = new Set([active]);
    const queue = [active];
    let found = false;
    while (queue.length) {
      const cur = queue.shift();
      if (cur === target) { found = true; break; }
      const ns = window.__neighbors(items, cur);
      for (const dir of ['up', 'down', 'left', 'right']) {
        const to = ns[dir];
        if (!to || seen.has(to) || !map.has(to)) continue;
        if (cur === active) prev.set(to, dir);
        else prev.set(to, { from: cur, dir });
        if (to === target) { found = true; queue.length = 0; break; }
        seen.add(to);
        queue.push(to);
      }
    }
    if (!found) return null;
    let cur = target;
    let lastDir = null;
    while (cur !== active) {
      const step = prev.get(cur);
      if (!step) return null;
      if (typeof step === 'string') { lastDir = step; break; }
      lastDir = step.dir;
      cur = step.from;
    }
    return lastDir;
  };
  window.__padGo = async (spec, max = 260) => {
    const trace = [];
    for (let i = 0; i < max; i++) {
      const root = (typeof window.__root === 'function' && window.__root()) || document;
      const target = window.__target(spec);
      if (!target) throw new Error('No control for ' + JSON.stringify(spec));
      const active = document.activeElement;
      trace.push((active && active.tagName) + '.' + String((active && active.className) || '').slice(0, 16) + ':' + (active ? window.__label(active).slice(0, 18) : ''));
      if (trace.length > 24) trace.shift();
      if (active === target) return window.__norm(window.__label(target));
      const items = window.__allItems();
      if (!active || active === document.body || active === root || !items.some((x) => x.el === active)) {
        await window.__press(12);
        continue;
      }
      const dir = window.__nextPress(items, active, target);
      if (!dir) {
        const tt = target;
        throw new Error('Could not reach ' + JSON.stringify(spec) + ', target is ' + tt.outerHTML.slice(0, 220) + ' rect ' + JSON.stringify(tt.getBoundingClientRect()) + ', focus is ' + (active && active.outerHTML.slice(0, 160)) + ', trace ' + JSON.stringify(trace));
      }
      await window.__press({ up: 12, down: 13, left: 14, right: 15 }[dir]);
    }
    throw new Error('Could not reach ' + JSON.stringify(spec) + ' after ' + max + ' steps, trace ' + JSON.stringify(trace));
  };
  window.__tabName = () => window.__norm(document.querySelector('.shelflist [role=tab][aria-selected=true]')?.textContent);
  window.__goTab = async (label) => {
    for (let i = 0; i < 12; i++) {
      if (window.__tabName() === label) {
        await window.__sleep(420);
        const active = document.activeElement;
        const pane = document.querySelector('.pane:not([hidden])');
        if (!active || active === document.body || (pane && !pane.contains(active))) {
          await window.__padGo({ sel: '.pane:not([hidden]) button, .pane:not([hidden]) input' });
        }
        return label;
      }
      await window.__press(5);
      await window.__sleep(120);
    }
    throw new Error('Tab not reached: ' + label + ' at ' + window.__tabName());
  };
  window.__walkSel = 'button, a[href], input, select, textarea, summary, [tabindex], [role="tab"], [role="button"], [role="radio"], [role="switch"]';
  window.__startWalk = () => {
    document.querySelectorAll('[data-walk]').forEach((el) => el.removeAttribute('data-walk'));
    window.__walkSeq = 0;
    document.querySelectorAll('.pane *').forEach((el) => { if (el.__walked) el.__walked = false; });
    return 1;
  };
  window.__newControls = () => {
    const root = document.querySelector('.pane:not([hidden])');
    if (!root) return [];
    const els = [...root.querySelectorAll(window.__walkSel)].filter(window.__usable).filter((el) => !el.closest('.pan') && !el.__walked);
    return els.map((el) => {
      const id = window.__walkSeq++;
      el.__walked = true;
      el.setAttribute('data-walk', String(id));
      return { id, tag: el.tagName, cls: String(el.className || '').slice(0, 60), label: window.__label(el).slice(0, 90), fold: !!(el.matches('summary') && el.parentElement && el.parentElement.matches('details:not([open])')) };
    });
  };
  window.__walkPage = async (name) => {
    await window.__startWalk();
    let count = 0;
    for (let round = 0; round < 16; round++) {
      const list = window.__newControls();
      if (!list.length) break;
      for (const c of list) {
        await window.__padGo({ sel: '[data-walk="' + c.id + '"]' });
        const ok = await (() => { const el = document.activeElement; return el && el.getAttribute('data-walk') === String(c.id); })();
        if (!ok) throw new Error(name + ': control ' + c.id + ' (' + c.tag + ' ' + c.label + ') was not focused');
        count++;
        if (c.fold) {
          await window.__press(0);
          await window.__sleep(160);
        }
      }
    }
    return count;
  };
  window.__drawer = () => [...document.querySelectorAll('#pagebar [data-drop]')].map((d) => ({
    which: d.getAttribute('data-drop'),
    glyph: window.__norm(d.querySelector('.dd-btn .ps-only')?.textContent),
    xbox: window.__norm(d.querySelector('.dd-btn .xb-only')?.textContent),
    disabled: !!d.querySelector('.dd-btn')?.disabled,
  }));
  window.__wait = async (fn, ms = 9000) => {
    const end = performance.now() + ms;
    let last;
    while (performance.now() < end) {
      try { const v = fn(); if (v) return v; } catch (err) { last = err; }
      await window.__sleep(100);
    }
    throw new Error('Timed out: ' + (last ? last.message : String(fn).slice(0, 200)));
  };
  window.__panelRect = (which) => {
    const d = document.querySelector('#pagebar [data-drop="' + which + '"]');
    const pan = d && d.querySelector('.pan');
    if (!pan) return null;
    const r = pan.getBoundingClientRect();
    return { left: r.left, top: r.top, right: r.right, bottom: r.bottom, w: window.innerWidth, h: window.innerHeight,
      open: d.classList.contains('open'), activeInside: !!(document.activeElement && pan.contains(document.activeElement)),
      items: [...pan.querySelectorAll('button:not(:disabled)')].length };
  };
  return 'walk helpers';
})()`);
await wait(350);

function must(cond, message) { if (!cond) throw new Error(message); }
async function step(name, fn) { process.stdout.write(name + '... '); await fn(); console.log('OK'); }
async function size(w, h) { await send('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: 1, mobile: false }); await wait(260); }

const walked = [];
const tabs = [
  { name: 'Home', file: 'home.js' }, { name: 'Settings', file: 'setup.js' }, { name: 'Patch', file: 'patch.js' },
  { name: 'Roster', file: 'roster.js' }, { name: 'Lines', file: 'lines.js' }, { name: 'Strategy', file: 'strategy.js' },
  { name: 'Mods', file: 'mods.js' }, { name: 'Suite', file: 'suite.js' },
];

try {
  await size(1440, 900);
  for (const tab of tabs) {
    await step(`Walk ${tab.name}`, async () => {
      await js(`window.__goTab(${JSON.stringify(tab.name)})`);
      if (tab.name === 'Home') await wait(300);
      const count = await js(`window.__walkPage(${JSON.stringify(tab.name)})`);
      must(count > 0, `${tab.name}: no controls found`);
      walked.push({ tab: tab.name, controls: count });
    });
  }

  await step('Walk Roster Franchise view with the right stick', async () => {
    await js(`window.__goTab('Roster')`);
    const before = await js(`window.__called.filter((c) => c.name === 'franchise_view').length`);
    await js(`window.__rstick(1, 0)`);
    await js(`window.__wait(() => window.OT.state.slices.franchise && window.OT.state.slices.franchise.view === 'franchise', 5000)`);
    await wait(450);
    must(await js(`window.__called.filter((c) => c.name === 'franchise_view').length > ${before}`), 'right stick should call franchise_view');
    const count = await js(`window.__walkPage('Franchise view')`);
    must(count > 0, 'Franchise view: no controls found');
    walked.push({ tab: 'Roster - Franchise view', controls: count });
    await js(`window.__rstick(-1, 0)`);
    await js(`window.__wait(() => window.OT.state.slices.franchise && window.OT.state.slices.franchise.view === 'roster', 5000)`);
    await wait(350);
  });

  await step('Walk every Suite subpage with the right stick', async () => {
    await js(`window.__goTab('Suite')`);
    await wait(400);
    const seen = [];
    for (let k = 0; k < 12; k++) {
      const page = await js(`(window.OT.state.slices.suite && window.OT.state.slices.suite.page) || ''`);
      if (seen.includes(page)) break;
      seen.push(page);
      const count = await js(`window.__walkPage(${JSON.stringify('Suite ' + page)})`);
      must(count > 0, `Suite ${page}: no controls found`);
      walked.push({ tab: `Suite - ${page}`, controls: count });
      const calls = await js(`window.__called.filter((c) => c.name === 'suite_page').length`);
      await js(`window.__rstick(1, 0)`);
      await wait(420);
      const nextCalls = await js(`window.__called.filter((c) => c.name === 'suite_page').length`);
      if (nextCalls > calls) {
        for (let i = 0; i < 30; i++) {
          const after = await js(`(window.OT.state.slices.suite && window.OT.state.slices.suite.page) || ''`);
          if (after !== page) break;
          await wait(120);
        }
      } else break;
    }
    must(seen.length >= 2, 'right stick should step Suite subpages, saw ' + JSON.stringify(seen));
    await js(`window.__called.length`);
  });

  await step('Each page-bar dropdown opens with its own button and stays inside 1440x900 and 940x640', async () => {
    const opened = new Set();
    for (const tab of tabs) {
      await js(`window.__goTab(${JSON.stringify(tab.name)})`);
      const drawer = await js('window.__drawer()');
      for (const d of drawer) {
        if (d.disabled) continue;
        const key = `${tab.name}:${d.which}`;
        const glyph = { main: 'L2', second: 'R2', tools: 'OPTIONS' }[d.which];
        const idx = { main: 6, second: 7, tools: 9 }[d.which];
        must(d.glyph === glyph, `${key}: trigger glyph ${d.glyph} should be ${glyph}`);
        for (const [w, h] of [[1440, 900], [940, 640]]) {
          await size(w, h);
          if (await js(`!!document.querySelector('.dd.open')`)) { await js(`window.__press(1)`); await wait(120); }
          await js(`document.querySelector('#pagebar [data-drop="${d.which}"] .dd-btn')?.focus()`);
          await js(`window.__press(${idx})`);
          await wait(180);
          const rect = await js(`window.__panelRect(${JSON.stringify(d.which)})`);
          must(rect && rect.open, `${key} at ${w}x${h}: did not open with its button`);
          must(rect.activeInside, `${key} at ${w}x${h}: focus is not inside the panel`);
          must(rect.left >= 0 && rect.top >= 0 && rect.right <= rect.w + 0.5 && rect.bottom <= rect.h + 0.5,
            `${key} at ${w}x${h}: panel escapes the window: ${JSON.stringify(rect)}`);
          if (rect.items > 1) {
            const first = await js(`window.__norm(window.__label(document.activeElement))`);
            await js(`window.__press(13)`);
            await wait(80);
            const after = await js(`({ inPan: !!document.activeElement.closest('.pan'), label: window.__norm(window.__label(document.activeElement)) })`);
            must(after.inPan, `${key} at ${w}x${h}: D-pad left the menu`);
          }
          await js(`window.__press(1)`);
          await wait(120);
          const closed = await js(`(() => { const d = document.querySelector('#pagebar [data-drop="${d.which}"]'); return { open: d.classList.contains('open'), focus: !!(document.activeElement && document.activeElement === d.querySelector('.dd-btn')) }; })()`);
          must(!closed.open, `${key} at ${w}x${h}: Circle did not close the menu`);
          must(closed.focus, `${key} at ${w}x${h}: focus did not return to its button`);
          opened.add(`${tab.name}:${d.which}`);
        }
      }
    }
    await size(1440, 900);
    must(opened.size >= 10, 'expected page-bar dropdowns on the pages, saw ' + [...opened].join(','));
  });

  await step('Xbox pad shows Xbox glyphs', async () => {
    await js(`(() => { window.__pads[0].id = 'Xbox Series X Controller'; return 1; })()`);
    for (let i = 0; i < 40; i++) {
      if (await js(`document.documentElement.dataset.padKind === 'xbox'`)) break;
      await js('window.__frame()');
    }
    must(await js(`document.documentElement.dataset.padKind === 'xbox'`), 'pad kind should switch to xbox');
    const glyphs = await js(`(() => { const g = document.querySelector('#pagebar .dd-btn'); return { ps: getComputedStyle(g.querySelector('.ps-only')).display, xb: getComputedStyle(g.querySelector('.xb-only')).display, lt: window.__norm(document.querySelector('#pagebar .xb-only')?.textContent) }; })()`);
    must(glyphs.ps === 'none' && glyphs.xb !== 'none', 'Xbox CSS should show the Xbox sign only: ' + JSON.stringify(glyphs));
    await js(`window.__goTab('Patch')`);
    const dr = await js('window.__drawer()');
    must(dr.some((d) => d.xbox === 'RT') && dr.some((d) => d.xbox === 'MENU'),
      'Xbox dropdown glyphs on Patch should be RT/MENU: ' + JSON.stringify(dr));
    await js(`(() => { window.__pads[0].id = 'made-up standard pad'; return 1; })()`);
    for (let i = 0; i < 40; i++) {
      if (await js(`document.documentElement.dataset.padKind === 'ps'`)) break;
      await js('window.__frame()');
    }
    must(await js(`document.documentElement.dataset.padKind === 'ps'`), 'pad kind should switch back to ps');
  });

  await step('Triangle focuses search, Square saves, right stick moves faster', async () => {
    await js(`window.__goTab('Roster')`);
    await wait(300);
    const hasSearch = `(() => [...document.querySelectorAll('.pane:not([hidden]) [data-pad-search]')].some(window.__usable))()`;
    must(await js(hasSearch), 'Roster should have a search field');
    await js('window.__press(3)');
    await wait(120);
    must(await js(`!!(document.activeElement && document.activeElement.matches('[data-pad-search]'))`), 'Triangle should focus the search field');
    await js(`window.__goTab('Lines')`);
    await wait(300);
    if (await js(hasSearch)) {
      await js('window.__press(3)');
      await wait(120);
      must(await js(`!!(document.activeElement && document.activeElement.matches('[data-pad-search]'))`), 'Triangle should focus the Lines search field');
    }
    // Square saves: give the roster an unsaved edit through the same slice the backend pushes, then press Square
    await js(`window.__goTab('Roster')`);
    await wait(300);
    await js(`(() => { const s = window.OT.state.slices.save; window.__savedBefore = window.__called.filter((c) => c.name === 'save').length;
      window.OT.receive({ slices: { save: { ...s, edits_count: 1, button: { text: 'Save', enabled: true } } } }); return 1; })()`);
    await wait(250);
    await js('window.__press(2)');
    await wait(250);
    must(await js(`window.__called.filter((c) => c.name === 'save').length > window.__savedBefore`), 'Square should call save');
    // right stick down fast-moves through the players list
    const rows = await js(`(() => { const t = document.querySelector('.tab-roster .ro-rows, .tab-roster .tbl-body'); if (!t) return 0; return t.querySelectorAll('[role=row]').length; })()`);
    must(rows > 4, 'Roster should have a long players list');
    await js(`window.__padGo({ sel: '.tab-roster .tbl-body' })`);
    await js('window.__press(13)');
    await wait(200);
    const before = await js(`document.querySelector('.tab-roster .tbl-body [role=row][aria-selected="true"]')?.getAttribute('data-id') || ''`);
    await js(`window.__rstick(0, 1)`);
    await wait(200);
    const after = await js(`document.querySelector('.tab-roster .tbl-body [role=row][aria-selected="true"]')?.getAttribute('data-id') || ''`);
    must(after && after !== before, 'right stick down should move the selected row faster: ' + before + ' -> ' + after);
  });

  if (bad) throw new Error(`${bad} page or console errors during the walk`);
  console.log('WALKED', JSON.stringify(walked));
  console.log('PAD WALK OK');
} catch (err) {
  console.log('PAD WALK FAILED:', err && err.stack ? err.stack : String(err));
  process.exitCode = 1;
} finally {
  try { ws.close(); } catch (err) { /* gone */ }
}
