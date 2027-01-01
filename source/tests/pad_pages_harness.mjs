// Every page of the made-up app, filled as in step 4, driven with a fake standard pad only. Checks points 1 to 6 of
// HANDOFF-0.2.1-B step 5: every control reachable and used with a visible focus inside the window, Down order,
// L2/R2/Options/Circle, windows focus/scroll/return, Share and L3+R3, and focus over a redraw. No mouse event.
// Run by tests/test_pad_every_page.py. argv: <debug port> <app url>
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
      const stub = ['save', 'roster_apply', 'lines_apply', 'patchall_run', 'setup_play', 'appupdate_check', 'appupdate_install',
        'suite_tuner_open', 'suite_tuner_list', 'suite_tuner_set', 'suite_tuner_apply', 'suite_jerseys_replace',
        'suite_centerice_pick', 'suite_centerice_apply', 'suite_centerice_verify', 'suite_tex_add_mod', 'suite_team_replace',
        'mods_apply', 'edits_open'].includes(m[1]);
      if (stub) {
        let reply = { ok: true };
        if (m[1] === 'roster_apply') reply = { applied: true, problems: [] };
        if (m[1] === 'suite_tuner_list') reply = { gen: 1, total: (window.__tuneRows || []).length, offset: 0, limit: 50,
          rows: window.__tuneRows || [], groups: [{ id: 'game', label: 'Game', count: (window.__tuneRows || []).length }],
          all: (window.__tuneRows || []).length };
        if (m[1] === 'suite_tuner_set') {
          const row = (window.__tuneRows || []).find((r) => r.key === args[0]);
          if (row) { row.value = Number(args[1]); row.changed = true; }
          reply = { row };
        }
        return new Response(JSON.stringify(reply), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }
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
    const view = getComputedStyle(el);
    if (view.visibility === 'hidden' || view.visibility === 'collapse') return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && el.getClientRects().length > 0;
  };
  window.__root = () => {
    const modals = [...document.querySelectorAll('.modal-back')];
    return modals.length ? modals[modals.length - 1] : document;
  };
  window.__focusInfo = () => {
    const el = document.activeElement;
    const out = { ok: false };
    if (!el || el === document.body || el === document.documentElement) return { ...out, why: 'no active control' };
    const r = el.getBoundingClientRect();
    out.tag = el.tagName; out.cls = String(el.className || '').slice(0, 60); out.label = window.__label(el).slice(0, 80);
    out.rect = { l: r.left, t: r.top, r: r.right, b: r.bottom, w: r.width, h: r.height };
    out.vw = window.innerWidth; out.vh = window.innerHeight;
    out.inWin = r.width > 0 && r.height > 0 && r.left >= -1 && r.top >= -1 && r.right <= window.innerWidth + 1 && r.bottom <= window.innerHeight + 1;
    const teal = (c) => {
      const m = String(c || '').match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([\\d.]+))?\\)/);
      if (!m) return false;
      const [rr, gg, bb, aa] = [+m[1], +m[2], +m[3], m[4] == null ? 1 : +m[4]];
      return Math.abs(rr - 31) <= 12 && Math.abs(gg - 227) <= 12 && Math.abs(bb - 223) <= 12 && aa >= 0.85;
    };
    const bg = (x) => (x ? getComputedStyle(x).backgroundColor : '');
    let seen = teal(bg(el));
    if (!seen && el.closest && el.closest('.find') && teal(bg(el.closest('.find')))) seen = true;
    if (!seen && el.matches && el.matches('.tbl-body')) {
      const sel = el.querySelector('.tbl-row.sel');
      if (sel && teal(bg(sel))) seen = true;
    }
    if (!seen && el.matches && el.matches('input[type=range]')) {
      const box = el.closest('.r.sl') || el.parentElement;
      const slide = box && box.querySelector('.slide');
      const bgi = slide ? getComputedStyle(slide).backgroundImage : '';
      if (/\\(2,\\s*25,\\s*28\\)/.test(bgi)) seen = true;
    }
    out.bg = bg(el);
    out.padMode = document.documentElement.classList.contains('input-pad');
    out.seen = seen;
    out.ok = out.inWin && out.seen && out.padMode;
    return out;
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
    let count = 0, moved = 0, skipped = 0;
    for (let round = 0; round < 16; round++) {
      const list = window.__newControls();
      if (!list.length) break;
      for (const c of list) {
        if (!document.querySelector('[data-walk="' + c.id + '"]')) { skipped++; continue; }
        try {
          await window.__padGo({ sel: '[data-walk="' + c.id + '"]' });
        } catch (err) {
          throw new Error(name + ': control ' + JSON.stringify(c) + ' not reachable: ' + err.message + ' active ' + (document.activeElement && document.activeElement.outerHTML.slice(0, 180)));
        }
        const ok = await (() => { const el = document.activeElement; return el && el.getAttribute('data-walk') === String(c.id); })();
        if (!ok) throw new Error(name + ': control ' + c.id + ' (' + c.tag + ' ' + c.label + ') was not focused');
        let fi = window.__focusInfo();
        if (!fi.ok) { await window.__sleep(190); fi = window.__focusInfo(); }
        if (!fi.ok) { await window.__sleep(260); fi = window.__focusInfo(); }
        if (!fi.ok) throw new Error(name + ': focus not visible/inside for ' + c.id + ' (' + c.tag + ' ' + c.label + '): ' + JSON.stringify(fi));
        count++;
        if (c.fold) {
          await window.__press(0);
          await window.__sleep(160);
        }
        // Right: only moves sideways or changes the value under the focus
        const el0 = document.activeElement;
        const r0 = el0.getBoundingClientRect();
        const v0 = window.__paneValues();
        await window.__pressNoScroll(15);
        const elR = document.activeElement;
        const rR = elR.getBoundingClientRect();
        const vR = window.__paneValues();
        const diffsR = window.__diffValues(v0, vR);
        if (elR !== el0) {
          const movedRight = (rR.left + rR.right) / 2 > (r0.left + r0.right) / 2 + 2;
          if (!movedRight) throw new Error(name + ': Right moved left/still from ' + JSON.stringify(c) + ' to ' + JSON.stringify(window.__label(elR)) + ' rects ' + JSON.stringify([{ l: r0.left, t: r0.top, r: r0.right, b: r0.bottom }, { l: rR.left, t: rR.top, r: rR.right, b: rR.bottom }]));
          if (diffsR.length) throw new Error(name + ': Right moved focus AND changed values on ' + JSON.stringify(c) + ': ' + JSON.stringify(diffsR));
          moved++;
        } else if (diffsR.length) {
          const own = el0.__vid;
          const badChange = diffsR.some((d) => String(d.key) !== String(own));
          if (badChange) throw new Error(name + ': Right changed another control while focus stayed on ' + JSON.stringify(c) + ': ' + JSON.stringify(diffsR));
          const allowed = el0.matches('input[type=range], select, [data-step], [data-slider], [role="slider"]');
          if (!allowed) throw new Error(name + ': Right changed the value of ' + JSON.stringify(c) + ' which is not a slider/stepper/select: ' + JSON.stringify(diffsR));
          await window.__pressNoScroll(14);
        }
        window.__scrollActive();
        // Down: goes down (or stays), never up; changes no values
        const elD0 = document.activeElement;
        const rD0 = elD0.getBoundingClientRect();
        const vD0 = window.__paneValues();
        await window.__pressNoScroll(13);
        const elD = document.activeElement;
        const rD = elD.getBoundingClientRect();
        const vD = window.__paneValues();
        if (elD !== elD0) {
          if (rD.top < rD0.bottom - 4) throw new Error(name + ': Down went up/overlap from ' + JSON.stringify(window.__label(elD0).slice(0, 50)) + ' (after ' + JSON.stringify(c.label.slice(0, 30)) + ') to ' + JSON.stringify(window.__label(elD).slice(0, 50)) + ' y ' + rD0.top + '+' + rD0.height + '->' + rD.top + ' x ' + rD0.left + '->' + rD.left);
          const diffsD = window.__diffValues(vD0, vD);
          if (diffsD.length) throw new Error(name + ': Down changed values from ' + JSON.stringify(c) + ': ' + JSON.stringify(diffsD));
        }
        window.__scrollActive();
      }
    }
    window.__lastWalk = { count, moved, skipped };
    return count;
  };
  window.__vidSeq = window.__vidSeq || 0;
  window.__layoutBox = (el) => {
    let x = 0, y = 0, e = el;
    while (e && e.offsetParent !== undefined) { x += e.offsetLeft || 0; y += e.offsetTop || 0; e = e.offsetParent; }
    return { x, y, w: el.offsetWidth || 0, h: el.offsetHeight || 0 };
  };
  window.__pressNoScroll = async (i, hold = 16, rest = 35) => {
    const proto = Element.prototype;
    const orig = proto.scrollIntoView;
    proto.scrollIntoView = function () {};
    try { await window.__press(i, hold, rest); }
    finally { proto.scrollIntoView = orig; }
  };
  window.__scrollActive = () => {
    const a = document.activeElement;
    if (a && a.scrollIntoView) { try { a.scrollIntoView({ block: 'nearest' }); } catch (err) { /* no scroll */ } }
  };
  window.__paneValues = () => {
    const root = document.querySelector('.pane:not([hidden])');
    const out = {};
    if (!root) return out;
    let n = 0;
    root.querySelectorAll('input, select, textarea, [role="checkbox"], [role="switch"], [role="slider"], [aria-checked]').forEach((el) => {
      if (!el.__vid) el.__vid = ++window.__vidSeq;
      const role = el.getAttribute('role') || '';
      out[el.__vid] = {
        tag: el.tagName, cls: String(el.className || '').slice(0, 40),
        val: el.type === 'checkbox' ? String(!!el.checked) : String(el.value == null ? '' : el.value),
        checked: el.getAttribute('aria-checked'), hi: el.getAttribute('aria-valuenow'),
      };
      n++;
    });
    return out;
  };
  window.__diffValues = (a, b) => {
    const diffs = [];
    const keys = new Set([...Object.keys(a), ...Object.keys(b)]);
    for (const k of keys) {
      const x = a[k], y = b[k];
      if (!x || !y) continue;
      if (x.val !== y.val || x.checked !== y.checked || x.hi !== y.hi) diffs.push({ key: k, tag: y.tag, cls: y.cls, from: x, to: y });
    }
    return diffs;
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
const ONLY = process.env.PAD_PAGES_ONLY || '';
async function maybe(name, fn) { if (ONLY && !name.toLowerCase().includes(ONLY.toLowerCase())) return; await step(name, fn); }
async function size(w, h) { await send('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: 1, mobile: false }); await wait(260); }

const PIX = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==';
const walked = [];
const tabs = [
  { name: 'Home', file: 'home.js' }, { name: 'Settings', file: 'setup.js' }, { name: 'Patch', file: 'patch.js' },
  { name: 'Roster', file: 'roster.js' }, { name: 'Lines', file: 'lines.js' }, { name: 'Strategy', file: 'strategy.js' },
  { name: 'Mods', file: 'mods.js' }, { name: 'Suite', file: 'suite.js' },
];
const suitePages = ['Game', 'Textures', 'Jerseys', 'Center Ice', 'Scorebug', 'Teams & DB', 'Tuner', 'Mods & restore', 'Settings', 'Package'];

async function suitePage(label) {
  await js(`window.__goTab('Suite')`);
  const got = await js(`(async () => {
    const b = [...document.querySelectorAll('.cm-subnav .cm-subpage, .tab-suite [data-sub]')].find((x) => window.__norm(x.textContent) === ${JSON.stringify(label)});
    if (!b) return 'missing subnav ' + ${JSON.stringify(label)};
    b.setAttribute('data-want-page', '1');
    return 1;
  })()`);
  if (got !== 1) throw new Error(String(got));
  await js(`window.__padGo({ sel: '[data-want-page="1"]' })`);
  await js(`window.__press(0)`);
  await js(`document.querySelectorAll('[data-want-page="1"]').forEach((x) => x.removeAttribute('data-want-page')); 1`);
  await wait(450);
}

async function pushJerseys(key) {
  await js(`(() => {
    window.OT.receive({ slices: { suite_jerseys: { state: 'ready', key: 'k1', team: 1,
      teams: [{ id: 1, name: 'Boston Bruins', league: 'nhl', league_name: 'NHL', new: 0 }],
      groups: [{ id: 'game', name: 'In the game', jerseys: [{ id: 'j:1:0', title: 'Home', style: 0, team: 1, status: 'game', sub: 'Home', pic: ${JSON.stringify(key)}, on: true, light: true }] }],
      picked: { id: 'j:1:0', title: 'Home', team_name: 'Boston Bruins', folder: 'nhl/boston/adidas/home', pic: ${JSON.stringify(key)},
        files: [{ slot: 'jersey', pic: ${JSON.stringify(key)}, label: 'Jersey colour', main: true, size: '256 x 128', changed: false }],
        give: true, why: '', light: true },
      unused: 0, names: [], total: { new: 0, ticked: 0, gone: 0 }, other: { fixed: 0, changed: 0 },
      can: { read: true, add: false, all: false }, write_problem: '' } } });
    return 1;
  })()`);
}

async function pushTeams(key) {
  await js(`(() => {
    const key = ${JSON.stringify(key)};
    const pic = (title, file, extra = {}) => ({ key, title, file, w: 256, h: 256, mine: false, ice: null, ...extra });
    window.OT.receive({ slices: { suite_team: { state: 'ready', game: true, key: 'k1', team: 1,
      teams: [{ id: 1, name: 'Boston Bruins', league: 'nhl', league_name: 'NHL' }],
      groups: [
        { id: 'logo', label: 'Team logos', pictures: [pic('Team logo', 'logo')] },
        { id: 'rink', label: 'Center ice', pictures: [pic('Center ice', 'rink', { ice: 1 })] },
        { id: 'crest', label: 'Crest', pictures: [pic('Crest', 'crest')] },
        { id: 'styled', label: 'One colour', pictures: [pic('One colour', 'styled')] },
        { id: 'menu', label: 'Menu', pictures: [pic('City background', 'menu'), pic('Arena', 'menu')] },
      ],
      colours: [{ label: 'Team colours', colours: [{ field: 'c0', label: 'Primary', value: 'FFB81C' }, { field: 'c1', label: 'Secondary', value: '000000' }] }],
      shared: [], note: '', can: { read: true, write: false }, why: '' } } });
    return 1;
  })()`);
}

async function pushTuner() {
  await js(`(() => {
    window.__tuneRows = [
      { key: 'period', name: 'PeriodLength', words: 'Period length', kind: 'int', lo: 1, hi: 20, value: 5, game: 5, changed: false, waiting: false, about: 'How long a period lasts.', known: true },
      { key: 'fatigue', name: 'Fatigue', words: 'Fatigue', kind: 'float', lo: 0, hi: 2, value: 1, game: 1, changed: false, waiting: false, about: '', known: true },
      { key: 'gRawCode', name: 'gRawCode', words: 'Raw Code', kind: 'int', lo: 0, hi: 9, value: 2, game: 2, changed: false, waiting: false, about: '', known: false },
    ];
    window.OT.receive({ slices: { suite_tuner: { state: 'ready', version: '01.00', total: 3, changed: 0, can_apply: true,
      can_reset: false, pending: false, stale: '', presets: [{ id: 'icehouse', name: 'The Ice House', about: 'Tested', by: 'players', count: 2, on: false, part: 0, left: 0 }], busy: false, gen: 1 } } });
    return 1;
  })()`);
  await wait(500);
}

async function pushCenterIce() {
  await js(`(() => {
    const url = ${JSON.stringify(PIX)};
    window.OT.receive({ slices: { suite_centerice: { state: 'ready', game: true, key: 'k1', team: 1,
      teams: [{ id: 1, name: 'Boston Bruins', league: 'nhl', league_name: 'NHL' }],
      slots: [{ slot: 22, label: 'Center ice', file: 'centerice', w: 1024, h: 1024, mips: 11, ours: false, pic: 'k1' }],
      picked: { slot: 22, label: 'Center ice', file: 'centerice', w: 1024, h: 1024, mips: 11, ours: false, pic: 'k1' },
      stock: { state: 'ready', pic: 'k1' }, job: null, note: '', can: { read: true, pick: true, write: true, verify: true }, why: '' } } });
    return 1;
  })()`);
}

try {
  await size(1440, 900);
  for (const tab of tabs) {
    await maybe(`Walk ${tab.name}`, async () => {
      await js(`window.__goTab(${JSON.stringify(tab.name)})`);
      await wait(350);
      const n = await js(`window.__walkPage(${JSON.stringify(tab.name)})`);
      must(n > 0, tab.name + ': walked 0 controls');
      walked.push({ page: tab.name, controls: n, sideways: (await js('window.__lastWalk')).moved });
    });
  }
  // Franchise view through the pad (right stick down on Roster).
  await maybe('Walk Roster: Franchise view', async () => {
    await js(`window.__goTab('Roster')`); await wait(300);
    await js(`window.__rstick(0, 1)`); await wait(350);
    const n = await js(`window.__walkPage('Roster Franchise')`);
    must(n > 0, 'Roster Franchise: walked 0 controls');
    walked.push({ page: 'Roster Franchise', controls: n, sideways: (await js('window.__lastWalk')).moved });
  });
  // Textures filled by a pad scan on the made-up game.
  await maybe('Walk Suite: Textures (scanned)', async () => {
    await suitePage('Textures');
    const scan = await js(`(() => { const b = [...document.querySelectorAll('.tab-suite button')].find((x) => /Scan the game's textures/i.test(x.textContent)); if (!b) return 'no scan button'; b.setAttribute('data-want-scan', '1'); return 1; })()`);
    must(scan === 1, String(scan));
    await js(`window.__padGo({ sel: '[data-want-scan="1"]' })`);
    await js(`window.__press(0)`);
    await js(`document.querySelectorAll('[data-want-scan="1"]').forEach((x) => x.removeAttribute('data-want-scan')); 1`);
    await js(`window.__wait(() => window.OT.state.slices.suite_textures && window.OT.state.slices.suite_textures.scan && window.OT.state.slices.suite_textures.scan.state === 'ready', 20000)`);
    await wait(450);
    const tile = await js(`!!document.querySelector('.tab-suite .cm-tile, .tab-suite .cm-pic')`);
    must(tile, 'Textures scan showed no tiles');
    // pick the first tile, then the first picture
    if (await js(`!!document.querySelector('.tab-suite .cm-tile')`)) {
      await js(`document.querySelector('.tab-suite .cm-tile').setAttribute('data-want-tile', '1')`);
      await js(`window.__padGo({ sel: '[data-want-tile="1"]' })`);
      await js(`window.__press(0)`);
      await js(`document.querySelectorAll('[data-want-tile="1"]').forEach((x) => x.removeAttribute('data-want-tile')); 1`);
      await wait(500);
    }
    if (await js(`!!document.querySelector('.tab-suite .cm-pic')`)) {
      await js(`document.querySelector('.tab-suite .cm-pic').setAttribute('data-want-pic', '1')`);
      await js(`window.__padGo({ sel: '[data-want-pic="1"]' })`);
      await js(`window.__press(0)`);
      await js(`document.querySelectorAll('[data-want-pic="1"]').forEach((x) => x.removeAttribute('data-want-pic')); 1`);
      await wait(700);
    }
    const n = await js(`window.__walkPage('Suite Textures')`);
    must(n > 0, 'Suite Textures: walked 0 controls');
    walked.push({ page: 'Suite Textures', controls: n, sideways: (await js('window.__lastWalk')).moved });
  });
  for (const label of suitePages.filter((x) => x !== 'Textures')) {
    await maybe(`Walk Suite: ${label}`, async () => {
      await suitePage(label);
      if (label === 'Jerseys') await pushJerseys('k1');
      if (label === 'Teams & DB') await pushTeams('k1');
      if (label === 'Tuner') await pushTuner();
      if (label === 'Center Ice') await pushCenterIce();
      await wait(450);
      const n = await js(`window.__walkPage(${JSON.stringify('Suite ' + label)})`);
      must(n > 0, 'Suite ' + label + ': walked 0 controls');
      walked.push({ page: 'Suite ' + label, controls: n, sideways: (await js('window.__lastWalk')).moved });
    });
  }

  const allPages = [...tabs.map((x) => ({ kind: 'tab', name: x.name })), ...suitePages.map((x) => ({ kind: 'suite', name: 'Suite ' + x, label: x }))];
  async function gotoAny(pg) {
    if (pg.kind === 'tab') { await js(`window.__goTab(${JSON.stringify(pg.name)})`); await wait(250); }
    else {
      await suitePage(pg.label);
      if (pg.label === 'Jerseys') await pushJerseys('k1');
      if (pg.label === 'Teams & DB') await pushTeams('k1');
      if (pg.label === 'Tuner') await pushTuner();
      if (pg.label === 'Center Ice') await pushCenterIce();
      await wait(350);
    }
  }
  async function openAbout() {
    await js(`window.__padGo({ sel: '#pagebar [data-drop="tools"] .dd-btn' })`);
    await js(`window.__press(9)`); await wait(180);
    await js(`window.__padGo({ sel: '#pagebar [data-drop="tools"] .pan button', text: 'About', exact: true })`);
    await js(`window.__press(0)`);
    await js(`window.__wait(() => !!document.querySelector('.modal-back'), 4000)`);
    await wait(220);
  }
  async function modalFacts() {
    return js(`(() => {
      const m = document.querySelector('.modal-back:last-child .modal');
      const body = m && m.querySelector('.m-body');
      const act = document.activeElement;
      const list = m ? [...m.querySelectorAll('button, a[href], input, select, textarea, [tabindex]:not([tabindex="-1"])')].filter((el) => !el.disabled && el.getClientRects().length > 0) : [];
      return {
        open: !!m, inside: !!(act && m && m.contains(act)), focus: window.__focusInfo(), act: act && window.__label(act).slice(0, 60),
        count: list.length, at: list.indexOf(act), bodyH: body && body.clientHeight, bodySH: body && body.scrollHeight,
        bodyTop: body && body.scrollTop, bodyBottom: body && body.getBoundingClientRect().bottom,
        lastRect: list.length ? list[list.length - 1].getBoundingClientRect().toJSON() : null,
      };
    })()`);
  }

  await maybe('L2, R2 and Options open their page-bar menus on every page', async () => {
    for (const pg of allPages) {
      await gotoAny(pg);
      const drawer = await js('window.__drawer()');
      for (const d of drawer) {
        if (d.disabled) continue;
        const glyph = { main: 'L2', second: 'R2', tools: 'OPTIONS' }[d.which];
        const idx = { main: 6, second: 7, tools: 9 }[d.which];
        must(d.glyph === glyph, `${pg.name}:${d.which}: trigger glyph ${d.glyph} should be ${glyph}`);
        for (const [w, h] of [[1440, 900], [940, 640]]) {
          await size(w, h);
          if (await js(`!!document.querySelector('.dd.open')`)) { await js(`window.__press(1)`); await wait(120); }
          await js(`document.querySelector('#pagebar [data-drop="${d.which}"] .dd-btn')?.focus()`);
          await js(`window.__press(${idx})`); await wait(170);
          const rect = await js(`window.__panelRect(${JSON.stringify(d.which)})`);
          must(rect && rect.open, `${pg.name}:${d.which} at ${w}x${h}: did not open with its button`);
          must(rect.activeInside, `${pg.name}:${d.which} at ${w}x${h}: focus not inside the panel`);
          must(rect.left >= 0 && rect.top >= 0 && rect.right <= rect.w + 0.5 && rect.bottom <= rect.h + 0.5,
            `${pg.name}:${d.which} at ${w}x${h}: panel escapes the window: ${JSON.stringify(rect)}`);
          if (rect.items > 1) {
            await js(`window.__press(13)`); await wait(70);
            must(await js(`!!document.activeElement.closest('.pan')`), `${pg.name}:${d.which}: D-pad left the menu`);
          }
          await js(`window.__press(1)`); await wait(110);
          const closed = await js(`(() => { const d = document.querySelector('#pagebar [data-drop="${d.which}"]'); return { open: d.classList.contains('open'), focus: !!(document.activeElement && document.activeElement === d.querySelector('.dd-btn')) }; })()`);
          must(!closed.open, `${pg.name}:${d.which}: Circle did not close the menu`);
          must(closed.focus, `${pg.name}:${d.which}: focus did not return to its button`);
        }
        await size(1440, 900);
      }
    }
  });

  await maybe('Changing a Settings group from L2 lets Down reach the page', async () => {
    await size(1440, 900);
    await js(`window.__goTab('Settings')`); await wait(300);
    await js(`window.__press(6)`); await wait(180);
    await js(`window.__wait(() => document.querySelector('[data-drop="main"] .pan'), 4000)`);
    await js(`window.__padGo({ sel: '[data-drop="main"] .pan button', text: 'Performance', exact: true })`);
    await js(`window.__press(0)`); await wait(350);
    must(await js(`!!document.querySelector('.su-panel[data-pad-group="setup-performance"]')`), 'L2 did not open the Performance group');
    await js(`window.__press(13)`); await wait(250);
    const where = await js(`(() => { const a = document.activeElement; const pane = document.querySelector('.pane:not([hidden])'); return { label: window.__label(a).slice(0, 70), inside: !!(pane && pane.contains(a)), cls: String((a && a.className) || '') }; })()`);
    must(where.inside, 'Down from L2 after choosing Performance went outside the page: ' + JSON.stringify(where));
    await js(`window.__press(6)`); await wait(180);
    await js(`window.__padGo({ sel: '[data-drop="main"] .pan button', text: 'Game', exact: true })`);
    await js(`window.__press(0)`); await wait(300);
  });

  await maybe('Circle goes one step back and keeps a typed change', async () => {
    await js(`window.__goTab('Home')`);
    await js(`window.__press(5)`); await wait(300);
    must((await js('window.__tabName()')) === 'Settings', 'R1 from Home should reach Settings');
    await js(`window.__press(1)`); await wait(300);
    must((await js('window.__tabName()')) === 'Home', 'Circle from Settings should reach Home');
    await js(`window.__press(4)`); await wait(300);
    must((await js('window.__tabName()')) === 'Suite', 'L1 from Home should reach Suite');
    await js(`window.__press(1)`); await wait(300);
    must((await js('window.__tabName()')) === 'Home', 'Circle from Suite should reach Home');
    await js(`window.__press(5)`); await wait(220);
    await js(`window.__press(5)`); await wait(260);
    must((await js('window.__tabName()')) === 'Patch', 'R1 twice from Home should reach Patch');
    await js(`window.__press(1)`); await wait(260);
    must((await js('window.__tabName()')) === 'Settings', 'Circle from Patch should reach Settings');
    await js(`window.__goTab('Roster')`); await wait(250);
    await js(`window.__padGo({ sel: '.tab-roster .tbl-body' })`);
    await js(`window.__press(13)`);
    await js(`window.__wait(() => window.OT.state.slices.roster && window.OT.state.slices.roster.card && window.OT.state.slices.roster.card.id, 6000)`);
    await js(`window.__padGo({ sel: '.tab-roster .ro-edit' })`);
    await js(`window.__press(0)`);
    await js(`window.__wait(() => !!document.querySelector('.tab-roster .ro-card input.field'), 5000)`);
    await js(`window.__padGo({ sel: '.tab-roster .ro-card input.field' })`);
    const oldVal = await js(`document.activeElement.value`);
    await send('Input.insertText', { text: 'Z' }); await wait(200);
    const newVal = await js(`document.querySelector('.tab-roster .ro-card input.field').value`);
    must(newVal !== oldVal && newVal.includes('Z'), 'typing into the card did not change the field: ' + oldVal + ' -> ' + newVal);
    await js(`window.__press(1)`); await wait(350);
    const afterCircle = await js(`({ tab: window.__tabName(), info: !!document.querySelector('.info-dot[aria-expanded="true"]'), dd: !!document.querySelector('.dd.open'), modal: !!document.querySelector('.modal-back'), active: window.__label(document.activeElement).slice(0, 60) })`);
    must(afterCircle.tab === 'Patch', 'Circle from Roster should go back to the tab before it (Patch): ' + JSON.stringify(afterCircle));
    await js(`window.__goTab('Roster')`); await wait(350);
    const kept = await js(`(() => { const i = document.querySelector('.tab-roster .ro-card input.field'); return { val: i ? i.value : '', kept: (document.querySelector('.tab-roster .ro-kept') || {}).textContent || '' }; })()`);
    must(kept.val.includes('Z') || kept.kept.includes('Not applied') || kept.kept.includes('kept'), 'typed change was lost on Circle: ' + JSON.stringify(kept));
  });

  await maybe('About window opens inside, scrolls to its last line, and gives focus back', async () => {
    await js(`window.__goTab('Patch')`); await wait(260);
    await size(940, 640);
    await openAbout();
    const f0 = await modalFacts();
    must(f0.open && f0.inside, 'About did not open with focus inside: ' + JSON.stringify(f0));
    must(f0.focus.ok, 'About focus not visible/inside: ' + JSON.stringify(f0.focus));
    await js(`window.__wait(() => !!document.querySelector('.modal-back .m-body'), 3000)`);
    // mark the last control inside the scrolling body
    const bodyInfo = await js(`(() => {
      const m = document.querySelector('.modal-back:last-child .modal');
      const b = m.querySelector('.m-body');
      const list = [...b.querySelectorAll('button, a[href], input, select, textarea, [tabindex]:not([tabindex="-1"])')].filter((el) => !el.disabled && el.getClientRects().length > 0);
      if (list.length) list[list.length - 1].setAttribute('data-last-body', '1');
      return { n: list.length, h: b.clientHeight, sh: b.scrollHeight };
    })()`);
    must(bodyInfo.n > 0, 'About body has no control to reach');
    // move to the last control in the body with Down only
    for (let i = 0; i < 100; i++) {
      const at = await js(`document.activeElement && document.activeElement.hasAttribute('data-last-body')`);
      if (at) break;
      await js(`window.__press(13, 16, 35)`); await wait(55);
      const f = await modalFacts();
      must(f.open && f.inside, 'focus left the About window while going down');
      must(f.focus.ok, 'focus not visible inside About while going down: ' + JSON.stringify(f.focus));
    }
    must(await js(`document.activeElement && document.activeElement.hasAttribute('data-last-body')`), 'could not reach the last control inside the About body');
    const last = await modalFacts();
    must(last.focus.ok, 'last body control focus not visible: ' + JSON.stringify(last.focus));
    const vis = await js(`(() => { const m = document.querySelector('.modal-back:last-child .modal'); const b = m.querySelector('.m-body'); const r = document.activeElement.getBoundingClientRect(); const br = b.getBoundingClientRect(); const inBody = r.top >= br.top - 2 && r.bottom <= br.bottom + 2; const inWin = r.top >= -1 && r.bottom <= window.innerHeight + 1; return { ok: inBody && inWin, inBody, inWin, r: r.toJSON(), br: br.toJSON(), scrollTop: b.scrollTop, scrollH: b.scrollHeight, clientH: b.clientHeight }; })()`);
    must(vis.ok, 'last body control is not visible in the window: ' + JSON.stringify(vis));
    if (bodyInfo.sh > bodyInfo.h + 2) must(vis.scrollTop > 0, 'About body did not scroll to its last line: ' + JSON.stringify(vis));
    await js(`window.__press(1)`); await wait(300);
    const after = await js(`(() => ({ open: !!document.querySelector('.modal-back'), info: window.__focusInfo(), label: window.__label(document.activeElement).slice(0, 60), tools: !!(document.activeElement && document.activeElement.closest('#pagebar [data-drop="tools"] .dd-btn')) }))()`);
    must(!after.open, 'Circle did not close About');
    must(after.info.ok, 'focus after closing About is not visible: ' + JSON.stringify(after));
    await size(1440, 900);
  });

  await maybe('My edits window opens inside and gives focus back to its button', async () => {
    await js(`window.__goTab('Roster')`); await wait(250);
    await js(`(() => { const s = window.OT.state.slices.save; window.OT.receive({ slices: { save: { ...s, edits_count: 1, button: { text: 'Save', enabled: true } } } }); return 1; })()`);
    await wait(220);
    await js(`window.__padGo({ sel: '.sb-edits' })`);
    await js(`window.__press(0)`);
    await wait(250);
    await js(`(() => { const s = window.OT.state.slices.save; window.OT.receive({ slices: { save: { ...s, edits_open: true } } }); return 1; })()`);
    await js(`window.__wait(() => !!document.querySelector('.modal-back'), 4000)`); await wait(220);
    const f = await modalFacts();
    must(f.open && f.inside && f.focus.ok, 'My edits did not open with focus inside: ' + JSON.stringify(f));
    await js(`window.__press(1)`); await wait(250);
    await js(`(() => { const s = window.OT.state.slices.save; window.OT.receive({ slices: { save: { ...s, edits_open: false } } }); return 1; })()`);
    await wait(250);
    const b = await js(`(() => ({ open: !!document.querySelector('.modal-back'), info: window.__focusInfo(), onBtn: !!(document.activeElement && document.activeElement.matches('.sb-edits')) }))()`);
    must(!b.open && b.info.ok && b.onBtn, 'My edits focus did not return to its button: ' + JSON.stringify(b));
  });

  await maybe('Share and L3+R3 work on every page and do nothing when blocked', async () => {
    const count = () => js(`({ share: window.__called.filter((c) => c.name === 'appupdate_check').length, play: window.__called.filter((c) => c.name === 'setup_play').length })`);
    for (const pg of allPages) {
      await gotoAny(pg);
      await js(`window.__padGo({ sel: '.pane:not([hidden]) button:not([disabled])' })`);
      const before = await count();
      await js(`window.__press(8)`); await wait(180);
      const s1 = await count();
      must(s1.share > before.share, `${pg.name}: Share did not check for updates`);
      const toastBefore = await js(`[...document.querySelectorAll('.toast')].length`);
      await js(`(async () => { const p = window.__pads[0]; p.buttons[10] = { pressed: true, value: 1 }; p.buttons[11] = { pressed: true, value: 1 };
        await window.__frame(); await window.__sleep(35); p.buttons[10] = { pressed: false, value: 0 }; p.buttons[11] = { pressed: false, value: 0 };
        await window.__frame(); await window.__sleep(80); return 1; })()`);
      await wait(180);
      const s2 = await count();
      const playCan = await js(`!!(window.OT.state.slices.app && window.OT.state.slices.app.play && window.OT.state.slices.app.play.can)`);
      if (playCan) must(s2.play > s1.play, `${pg.name}: L3+R3 did not start the game gate`);
      else must((await js(`[...document.querySelectorAll('.toast')].length`)) > toastBefore, `${pg.name}: L3+R3 gave no message`);
    }
    // behind an open window
    await js(`window.__goTab('Patch')`); await wait(250);
    await openAbout();
    const m0 = await count();
    await js(`window.__press(8)`); await wait(120);
    await js(`(async () => { const p = window.__pads[0]; p.buttons[10] = { pressed: true, value: 1 }; p.buttons[11] = { pressed: true, value: 1 };
      await window.__frame(); await window.__sleep(35); p.buttons[10] = { pressed: false, value: 0 }; p.buttons[11] = { pressed: false, value: 0 };
      await window.__frame(); await window.__sleep(80); return 1; })()`);
    await wait(160);
    const m1 = await count();
    must(m1.share === m0.share && m1.play === m0.play, 'Share/L3+R3 acted behind an open window: ' + JSON.stringify([m0, m1]));
    must(await js(`!!document.querySelector('.modal-back')`), 'About closed after Share/L3+R3 behind it');
    await js(`window.__press(1)`); await wait(250);
    // during a job
    await js(`(() => { const s = window.OT.state.slices.status || {}; window.OT.receive({ slices: { status: { ...s, busy: true, text: 'Working', tone: 'busy', progress: 0.5 } } }); return 1; })()`);
    await wait(200);
    await js(`window.__padGo({ sel: '.pane:not([hidden]) button:not([disabled])' })`);
    const j0 = await count();
    await js(`window.__press(8)`); await wait(140);
    await js(`(async () => { const p = window.__pads[0]; p.buttons[10] = { pressed: true, value: 1 }; p.buttons[11] = { pressed: true, value: 1 };
      await window.__frame(); await window.__sleep(35); p.buttons[10] = { pressed: false, value: 0 }; p.buttons[11] = { pressed: false, value: 0 };
      await window.__frame(); await window.__sleep(80); return 1; })()`);
    await wait(160);
    const j1 = await count();
    must(j1.share === j0.share && j1.play === j0.play, 'Share/L3+R3 acted during a job: ' + JSON.stringify([j0, j1]));
    await js(`(() => { const s = window.OT.state.slices.status || {}; window.OT.receive({ slices: { status: { ...s, busy: false, text: '', tone: '', progress: null } } }); return 1; })()`);
    await wait(180);
    // while text is typed
    await js(`window.__goTab('Roster')`); await wait(250);
    await js(`window.__padGo({ sel: '.tab-roster [data-pad-search]' })`); await wait(120);
    must(await js(`document.activeElement && document.activeElement.matches('input,textarea')`), 'search field was not focused for the typing guard');
    const t0 = await count();
    await js(`window.__press(8)`); await wait(140);
    await js(`(async () => { const p = window.__pads[0]; p.buttons[10] = { pressed: true, value: 1 }; p.buttons[11] = { pressed: true, value: 1 };
      await window.__frame(); await window.__sleep(35); p.buttons[10] = { pressed: false, value: 0 }; p.buttons[11] = { pressed: false, value: 0 };
      await window.__frame(); await window.__sleep(80); return 1; })()`);
    await wait(160);
    const t1 = await count();
    must(t1.share === t0.share && t1.play === t0.play, 'Share/L3+R3 acted while text was typed: ' + JSON.stringify([t0, t1]));
  });

  await maybe('Focus survives a redraw under it (download, patch run, scan)', async () => {
    // download card on Mods
    await js(`window.__goTab('Mods')`); await wait(300);
    await js(`(() => { window.OT.receive({ slices: { mods_download: { status: 'downloading', name: 'Demo roster pack.cimspkg', done: 1, total: 10, verified: '', sha256: '', message: '', path: '', packages: [] } } }); return 1; })()`);
    await js(`window.__wait(() => [...document.querySelectorAll('.tab-mods button')].some((b) => /^Pause$/.test(window.__norm(b.textContent))), 4000)`);
    await js(`window.__padGo({ sel: '.tab-mods button', text: 'Pause', exact: true })`);
    await js(`document.activeElement.__redraw = 'download'; 1`);
    for (const done of [3, 6, 9]) {
      await js(`(() => { const d = window.OT.state.slices.mods_download; window.OT.receive({ slices: { mods_download: { ...d, done: ${done}, total: 10 } } }); return 1; })()`);
      await wait(160);
      const ok = await js(`(() => { const a = document.activeElement; return { same: a && a.__redraw === 'download', info: window.__focusInfo() }; })()`);
      must(ok.same && ok.info.ok, 'download redraw moved the focus at done=' + done + ': ' + JSON.stringify(ok));
    }
    await js(`(() => { window.OT.receive({ slices: { mods_download: { status: 'idle', done: 0, total: 0, packages: [], path: '', sha256: '', verified: '', message: '' } } }); return 1; })()`);
    await wait(200);
    // patch run
    await js(`window.__goTab('Patch')`); await wait(300);
    await js(`window.__padGo({ sel: '.tab-patch [data-step-card] [role=checkbox], .tab-patch button:not([disabled])' })`);
    await js(`document.activeElement.__redraw = 'patch'; 1`);
    for (const f of [0.2, 0.6, 0.9]) {
      await js(`(() => { const p = window.OT.state.slices.patchall || {}; window.OT.receive({ slices: { patchall: { ...p, busy: true, running: 'Updating', progress: ${f} } } }); return 1; })()`);
      await wait(170);
      const ok = await js(`(() => { const a = document.activeElement; return { same: a && a.__redraw === 'patch', info: window.__focusInfo() }; })()`);
      must(ok.same && ok.info.ok, 'patch redraw moved the focus at ' + f + ': ' + JSON.stringify(ok));
    }
    await js(`(() => { const p = window.OT.state.slices.patchall || {}; window.OT.receive({ slices: { patchall: { ...p, busy: false, running: '', progress: null } } }); return 1; })()`);
    await wait(180);
    // texture scan
    await suitePage('Textures');
    await js(`window.__wait(() => !!document.querySelector('.tab-suite .cm-findrow input, .tab-suite button'), 4000)`);
    await js(`window.__padGo({ sel: '.tab-suite .cm-findrow input, .tab-suite button:not([disabled])' })`);
    await js(`document.activeElement.__redraw = 'scan'; 1`);
    for (const gen of [101, 102, 103]) {
      await js(`(() => { const u = window.OT.state.slices.suite_textures || {}; const s = u.scan || {}; window.OT.receive({ slices: { suite_textures: { ...u, scan: { ...s, state: 'scanning', gen: ${gen}, done: ${gen - 100} } } } }); return 1; })()`);
      await wait(170);
      const ok = await js(`(() => { const a = document.activeElement; return { same: a && a.__redraw === 'scan', info: window.__focusInfo() }; })()`);
      must(ok.same && ok.info.ok, 'scan redraw moved the focus at gen=' + gen + ': ' + JSON.stringify(ok));
    }
  });

  if (bad) throw new Error(bad + ' page or console errors');
  console.log('WALKED', JSON.stringify(walked));
  console.log('PAD PAGES OK');
} catch (err) {
  console.log('PAD PAGES FAILED:', err && err.stack ? err.stack : String(err));
  process.exitCode = 1;
} finally { try { ws.close(); } catch (err) { /* gone */ } }
