// Drives Overtime in headless Edge with a made-up controller: the ten tasks of docs/UI-INVENTORY.md use only the pad.
// Run by test_pad_tasks.py. argv: <debug port> <app url> <made-up package path> [shot directory].
// The app is the made-up app of tools/screenshot_app.py; every call that would touch the network, the game or a real
// save is answered here and recorded in window.__called. No mouse events or element clicks are used for the tasks:
// the pad helper only changes navigator.getGamepads and lets js/pad.js move and pick. Typing uses the Windows
// touch-keyboard path (Input.insertText), and the file picker paths stop at the typed field and its reason.
import fs from 'node:fs';
import path from 'node:path';

const [, , dbg, url, packagePath, shotDir] = process.argv;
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

async function shoot(name, w = 1440, h = 900) {
  if (!shotDir) return;
  await send('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: 1, mobile: false });
  await wait(250);
  const png = await send('Page.captureScreenshot', { format: 'png' });
  fs.mkdirSync(shotDir, { recursive: true });
  fs.writeFileSync(path.join(shotDir, `${name}-${w}x${h}.png`), Buffer.from(png.data, 'base64'));
  if (w !== 1440 || h !== 900) {
    await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
    await wait(200);
  }
}

await send('Page.enable');
await send('Runtime.enable');
await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
await send('Emulation.setFocusEmulationEnabled', { enabled: true });
await send('Page.bringToFront');

const STUB = ['setup_play', 'rosterupdate_check', 'rosterupdate_apply', 'prospectupdate_check', 'prospectupdate_apply',
  'roster_apply', 'lines_apply', 'save', 'suite_jerseys_replace',
  'suite_tuner_open', 'suite_tuner_list', 'suite_tuner_set', 'suite_tuner_apply',
  'appupdate_check', 'appupdate_install'];
await send('Page.addScriptToEvaluateOnNewDocument', { source: `
  window.__pads = [];
  Object.defineProperty(navigator, 'getGamepads', { configurable: true, value: () => window.__pads });
  const realFetch = window.fetch.bind(window);
  window.__called = [];
  const stubs = new Set(${JSON.stringify(STUB)});
  window.fetch = async function(url, opts) {
    const s = String(url);
    const m = s.match(/\\/api\\/([A-Za-z0-9_]+)/);
    if (m) {
      let args = [];
      try { args = JSON.parse((opts && opts.body) || '{}').args || []; } catch (err) { args = []; }
      window.__called.push({ name: m[1], args });
      if (stubs.has(m[1])) {
        let reply = { ok: true };
        if (m[1] === 'roster_apply') reply = { applied: true, problems: [] };
        if (m[1] === 'suite_jerseys_replace') reply = { type: true };
        if (m[1] === 'suite_tuner_list') reply = { rows: window.__tuneRows || [], groups: [{ id: 'game', label: 'Game', count: 2 }], total: 2, offset: 0, limit: 50, all: 2 };
        if (m[1] === 'suite_tuner_set') {
          const rows = window.__tuneRows || [];
          const row = rows.find((r) => r.key === args[0]);
          if (row) { row.value = Number(args[1]); row.changed = true; }
          reply = { row: row ? { ...row } : null };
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

// the page-side helpers: a fake standard pad, no mouse, and a planner that only decides which direction a person
// looking at the screen would press towards the named control. The app's own js/pad.js does the rest.
await js(`(() => {
  const buttons = Array.from({ length: 16 }, () => ({ pressed: false, value: 0 }));
  const pad = { index: 0, id: 'made-up standard pad', connected: true, mapping: 'standard', axes: [0, 0], buttons };
  window.__pads = [pad];
  const ce = new Event('gamepadconnected');
  Object.defineProperty(ce, 'gamepad', { value: pad });
  window.dispatchEvent(ce);
  window.__sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  window.__frame = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  window.__press = async (i, ms = 40) => {
    const p = window.__pads[0];
    p.buttons[i] = { pressed: true, value: 1 };
    await window.__frame();
    if (ms) await window.__sleep(ms);
    p.buttons[i] = { pressed: false, value: 0 };
    await window.__frame();
    await window.__sleep(90);
  };
  window.__norm = (s) => String(s || '').replace(/\\s+/g, ' ').trim();
  window.__label = (el) => window.__norm([
    el.getAttribute('aria-label'), el.getAttribute('placeholder'), el.textContent,
  ].filter(Boolean).join(' '));
  window.__usable = (el) => {
    if (!el || el.disabled || el.getAttribute('aria-disabled') === 'true') return false;
    if (el.closest && el.closest('[hidden], [aria-hidden="true"]')) return false;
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
    // prefer the last dialog's own controls; a modal root already scoped it
    return all.length ? all[0] : null;
  };
  window.__focusIn = (root, el) => {
    if (!el) return false;
    return !!(root && root.contains && root.contains(el));
  };
  window.__padGo = async (spec, max = 320) => {
    const seen = new Map();
    for (let i = 0; i < max; i++) {
      const root = window.__root();
      const target = window.__target(spec);
      if (!target) {
        const m = document.querySelector('.modal-back');
        const labs = [...document.querySelectorAll('.pane:not([hidden]) button')].slice(0, 8).map((el) => window.__norm(el.textContent).slice(0, 40));
        throw new Error('No control for ' + JSON.stringify(spec) + ' root=' + (root === document ? 'doc' : 'modal') + ' modal=' + (m ? window.__norm(m.textContent).slice(0, 160) : 'none') + ' buttons=' + JSON.stringify(labs) + ' tab=' + (window.__norm(document.querySelector('.shelflist [role=tab][aria-selected=true]')?.textContent)));
      }
      const active = document.activeElement;
      if (active === target) return window.__norm(window.__label(target));
      if (active && active.matches && active.matches('select, input[type=range]') && window.__usable(active)) {
        // arrows left/right change the value; move with up/down instead
        const ar = active.getBoundingClientRect(), tr = target.getBoundingClientRect();
        const dy = (tr.top + tr.height / 2) - (ar.top + ar.height / 2);
        await window.__press(dy >= 0 ? 13 : 12);
        continue;
      }
      if (active && active.matches && active.matches('.tbl-body') && window.__usable(active)) {
        // up/down choose a row in this list; leave it with left or right when the target is elsewhere
        const ar = active.getBoundingClientRect(), tr = target.getBoundingClientRect();
        const dx = (tr.left + tr.width / 2) - (ar.left + ar.width / 2);
        await window.__press(dx < -20 ? 14 : 15);
        continue;
      }
      if (!active || active === document.body || active === root || !window.__focusIn(root, active) || !window.__usable(active)) {
        await window.__press(12);       // no live focus: any direction brings focus to the page's first control
        continue;
      }
      const ar = active.getBoundingClientRect(), tr = target.getBoundingClientRect();
      const dx = (tr.left + tr.width / 2) - (ar.left + ar.width / 2);
      const dy = (tr.top + tr.height / 2) - (ar.top + ar.height / 2);
      const v = dy > 0 ? 13 : 12, h = dx > 0 ? 15 : 14;
      const overlapX = !(ar.right < tr.left || ar.left > tr.right);
      const verticalFirst = overlapX || Math.abs(dy) <= Math.abs(dx);
      const choices = verticalFirst ? [v, h, v === 12 ? 13 : 12] : [h, v, h === 14 ? 15 : 14];
      const count = seen.get(active) || 0;
      seen.set(active, count + 1);
      await window.__press(choices[count % choices.length]);
    }
    const t = window.__target(spec);
    throw new Error('Could not reach ' + JSON.stringify(spec) + ', focus is ' + (document.activeElement && document.activeElement.outerHTML.slice(0, 160)));
  };
  window.__goTab = async (label) => {
    for (let i = 0; i < 10; i++) {
      const cur = window.__norm(document.querySelector('.shelflist [role=tab][aria-selected=true]')?.textContent);
      if (cur === label) {
        await window.__sleep(300);
        const active = document.activeElement;
        const pane = document.querySelector('.pane:not([hidden]), .tpane:not([hidden])');
        if (!active || active === document.body || (pane && !pane.contains(active))) {
          // a live focus on a control in the new page is expected when the pad changes tabs
          await window.__padGo(pane ? { sel: 'button, a[href], input, select, textarea, [tabindex]' } : { text: 'Home' });
        }
        return cur;
      }
      await window.__press(5);
    }
    throw new Error('Tab not reached: ' + label);
  };
  window.__active = () => {
    const a = document.activeElement;
    if (!a) return null;
    return { tag: a.tagName, cls: String(a.className || ''), label: window.__norm(a.getAttribute('aria-label') || a.textContent || a.getAttribute('placeholder') || '').slice(0, 140), sel: a.matches ? a.matches('input, select, textarea') : false };
  };
  window.__calls = (name) => window.__called.filter((c) => c.name === name);
  window.__hasCall = (name) => window.__called.some((c) => c.name === name);
  window.__toasts = () => [...document.querySelectorAll('.toast')].map((x) => x.textContent);
  window.__htmlClass = () => document.documentElement.className;
  window.__wait = async (fn, ms = 9000) => {
    const end = performance.now() + ms;
    let last;
    while (performance.now() < end) {
      try { const v = fn(); if (v) return v; } catch (err) { last = err; }
      await window.__sleep(100);
    }
    throw new Error('Timed out: ' + (last ? last.message : String(fn).slice(0, 200)));
  };
  return 'helpers';
})()`);
await wait(300);

function must(cond, message) { if (!cond) throw new Error(message); }
async function step(name, fn) {
  process.stdout.write(name + '... ');
  await fn();
  console.log('OK');
}
async function insertText(text) {
  await send('Input.insertText', { text });
  await wait(300);
}

try {
  await step('Home focus block with the pad, then Play', async () => {
    // no control has focus yet: the first direction puts the ring on Home's first control
    await js(`(async () => { await window.__padGo({ text: 'Play NHL 24' }); return window.__active(); })()`);
    const a = await js('window.__active()');
    must(/Play NHL 24/.test(a.label), 'focus should be on Play NHL 24: ' + JSON.stringify(a));
    must((await js('window.__htmlClass()')).includes('input-pad'), 'html should carry input-pad');
    const focus = await js(`(() => { const c = getComputedStyle(document.activeElement); return c.backgroundColor + '|' + c.color + '|' + c.outlineStyle; })()`);
    must(focus.startsWith('rgb(31, 227, 223)|rgb(2, 25, 28)|') && focus.endsWith('|none'),
      'pad focus should be a solid teal block with ink text and no ring, got ' + focus);
    await shoot('home-focus');
    await shoot('home-focus', 940, 640);
    await js('window.__press(0)');
    await wait(400);
    must(await js(`window.__hasCall('setup_play')`), 'Cross on Play should call setup_play');
  });

  await step('Patch: Update the roster', async () => {
    await js(`window.__goTab('Patch')`);
    const a = await js('window.__active()');
    must(a && a.label !== '', 'a tab change with the pad should focus the new page');
    await shoot('patch-focus');
    await js(`window.__padGo({ text: 'Update', exact: true })`);
    await js('window.__press(0)');
    await wait(300);
    const call = await js(`window.__calls('rosterupdate_check').pop()`);
    must(call && call.args && call.args[0] === 'all', 'Update should call rosterupdate_check with all');
    await js(`(() => {
      const s = window.OT.state.slices;
      const u = { ...s.rosterupdate, plan: { clubs: [], total: 3, when: 'today', counts: [], conflicts: [], notes: [], sources: [], ratings: [], old: false },
        chosen: 3, chosen_all: 3, together: { chosen: 0, changes: [], skipped: [], classes: [] }, busy: false, done: '' };
      window.OT.receive({ slices: { rosterupdate: u } });
      return 1;
    })()`);
    await wait(250);
    await js(`window.__padGo({ text: 'Apply 3 changes' })`);
    await js('window.__press(0)');
    await wait(250);
    const applied = await js(`window.__calls('rosterupdate_apply').pop()`);
    must(applied && applied.args && applied.args[0] === 'all', 'Apply should call rosterupdate_apply with all');
  });

  await step('Patch: Add prospects', async () => {
    await js(`(() => {
      const s = window.OT.state.slices;
      const u = { ...s.rosterupdate, plan: null, chosen: 0, chosen_all: 0, together: null, done: '', busy: false };
      window.OT.receive({ slices: { rosterupdate: u } });
      return 1;
    })()`);
    await wait(200);
    await js(`window.__padGo({ text: 'Enable prospects update' })`);
    await js('window.__press(0)');
    await js(`window.__wait(() => window.OT.state.slices.prospectupdate && window.OT.state.slices.prospectupdate.enabled)`);
    await js(`window.__padGo({ text: 'Check prospects' })`);
    await js('window.__press(0)');
    await wait(300);
    must(await js(`window.__hasCall('prospectupdate_check')`), 'Check prospects should call prospectupdate_check');
    // the made-up roster has no editable core here: show the checked plan the page draws after Check
    await js(`(() => {
      const s = window.OT.state.slices;
      const u = { ...s.prospectupdate, checked: true, counts: { add: 2, update: 1, same: 0, skip: 0 },
        can: { check: true, apply: true, undo: false, cancel: false }, classes: [], changes: [], skipped: [], meta: {} };
      const save = { ...s.save, edits_count: 1, button: { text: 'Save', enabled: true } };
      const ru = { ...s.rosterupdate, unsaved: 1 };
      window.OT.receive({ slices: { prospectupdate: u, save, rosterupdate: ru } });
      return 1;
    })()`);
    await wait(300);
    await js(`window.__padGo({ text: 'Apply 3 changes' })`);
    await js('window.__press(0)');
    await wait(250);
    must(await js(`window.__hasCall('prospectupdate_apply')`), 'Apply should call prospectupdate_apply');
    await js(`window.__padGo({ text: 'Save', exact: true })`);
    await js('window.__press(0)');
    await wait(250);
    must(await js(`window.__hasCall('save')`), 'Save after prospects should call save');
  });

  await step('Roster: Change a player (row -> card field -> Apply -> Save)', async () => {
    await js(`window.__goTab('Roster')`);
    await js(`window.__padGo({ sel: '.tab-roster .ro-rows' })`);
    await shoot('roster-list-focus');
    await shoot('roster-list-focus', 940, 640);
    await js('window.__press(13)');        // Down picks the first row
    await js(`window.__wait(() => window.OT.state.slices.roster && window.OT.state.slices.roster.card && window.OT.state.slices.roster.card.id)`);
    await js(`window.__padGo({ sel: '.tab-roster .ro-card input.field' })`);
    const a = await js('window.__active()');
    must(a && a.sel, 'focus should be on a card text field: ' + JSON.stringify(a));
    const toast = await js('window.__toasts()');
    must(toast.some((x) => x.includes('touch keyboard')), 'first text field focused by the pad should say the touch keyboard line: ' + JSON.stringify(toast));
    must(await js(`localStorage.getItem('overtime24.pad.touchnote') === '1'`), 'the touch note should be remembered');
    await shoot('roster-card-focus-touchnote');
    await shoot('roster-card-focus-touchnote', 940, 640);
    // Windows touch keyboard is enough: type a new first name through the real input path
    await send('Input.dispatchKeyEvent', { type: 'rawKeyDown', key: 'a', code: 'KeyA', windowsVirtualKeyCode: 65, modifiers: 2 });
    await send('Input.dispatchKeyEvent', { type: 'keyUp', key: 'a', code: 'KeyA', windowsVirtualKeyCode: 65, modifiers: 2 });
    await insertText('Rowan');
    await js(`window.__wait(() => !document.querySelector('.ro-apply').disabled, 4000)`);
    await js(`window.__padGo({ text: 'Apply', exact: true })`);
    await js('window.__press(0)');
    await wait(300);
    must(await js(`window.__hasCall('roster_apply')`), 'Apply should call roster_apply');
    const args = await js(`window.__calls('roster_apply').pop().args`);
    must(args && args[1] && args[1].first, 'the typed first name should be in the Apply call: ' + JSON.stringify(args));
    await js(`(() => {
      const s = window.OT.state.slices;
      window.OT.receive({ slices: { save: { ...s.save, edits_count: 1, button: { text: 'Save', enabled: true } } } });
      return 1;
    })()`);
    await wait(250);
    await js(`window.__padGo({ sel: '.savebar button.go' })`);
    await js('window.__press(0)');
    await wait(300);
    must(await js(`window.__hasCall('save')`), 'Save on the bar should call save');
  });

  await step('Lines: place -> player -> Apply -> Save', async () => {
    await js(`window.__goTab('Lines')`);
    await js(`window.__padGo({ sel: '.tab-lines .ln-slot' })`);
    await js('window.__press(0)');
    await js(`window.__wait(() => window.OT.state.slices.lines && window.OT.state.slices.lines.picked)`);
    await js(`window.__padGo({ sel: '.tab-lines .ln-list .ln-row:not(:disabled):not(.here)' })`);
    await js('window.__press(0)');
    await js(`window.__wait(() => window.OT.state.slices.lines && window.OT.state.slices.lines.touched)`);
    await js(`window.__padGo({ sel: '.tab-lines .ln-foot button', text: 'Apply', exact: true })`);
    await js('window.__press(0)');
    await wait(300);
    must(await js(`window.__hasCall('lines_apply')`), 'Apply should call lines_apply');
    await js(`(() => {
      const s = window.OT.state.slices;
      window.OT.receive({ slices: { save: { ...s.save, edits_count: 1, button: { text: 'Save', enabled: true } } } });
      return 1;
    })()`);
    await wait(250);
    await js(`window.__padGo({ sel: '.savebar button.go' })`);
    await js('window.__press(0)');
    await wait(300);
    must(await js(`window.__hasCall('save')`), 'Save after lines should call save');
  });

  await step('Mods: Install a package (typed path -> Scan -> Install)', async () => {
    await js(`window.__goTab('Mods')`);
    await js(`window.__padGo({ text: 'Choose a mod package…' })`);
    await js('window.__press(0)');
    await js(`window.__wait(() => document.querySelector('.tab-mods input[placeholder*="Full path"]'))`);
    await js(`window.__padGo({ sel: '.tab-mods input[placeholder*="Full path"]' })`);
    const toast2 = await js('window.__toasts()');
    must(!toast2.length || !toast2.some((x) => x.includes('touch keyboard')), 'the touch note should only show once');
    await insertText(packagePath);
    await js(`window.__padGo({ text: 'Use this package' })`);
    await js('window.__press(0)');
    await js(`window.__wait(() => window.OT.state.slices.mods && window.OT.state.slices.mods.package && window.OT.state.slices.mods.package.name, 12000)`);
    must(await js(`window.__hasCall('mods_import')`), 'Use this package should call mods_import');
    await js(`window.__padGo({ text: 'Scan package' })`);
    await js('window.__press(0)');
    await js(`window.__wait(() => { const u = window.OT.state.slices.mods; return u && !u.busy && ((u.scan && u.scan.ready) || (u.item && u.item.status !== 'no-package')); }, 20000)`);
    await wait(300);
    // the made-up package has only unknown files, so its Other type starts unticked; tick it with the pad
    const needTick = await js(`(() => { const u = window.OT.state.slices.mods; return !!(u.scan && u.scan.types && u.scan.types.some((x) => !x.on)); })()`);
    if (needTick) {
      await js(`window.__padGo({ sel: '.tab-mods .md-types [role=checkbox]' })`);
      await js('window.__press(0)');
      await js(`window.__wait(() => window.OT.state.slices.mods.scan.types.every((x) => x.on), 4000)`);
    }
    // the game must be checked against the package before Install is offered
    const canCheck = await js(`(() => { const u = window.OT.state.slices.mods; return !!(u.can.check && u.item.status !== 'stock'); })()`);
    if (canCheck) {
      await js(`window.__padGo({ sel: '.tab-mods .md-game button' })`);
      await js('window.__press(0)');
      await js(`window.__wait(() => { const u = window.OT.state.slices.mods; return u && !u.busy && u.item.status === 'stock' && u.can.apply; }, 25000)`);
    }
    const btn = await js(`[...document.querySelectorAll('.md-changes .card-foot button')].find((b) => !b.disabled && /^Install/.test(b.textContent))?.textContent.trim() || ''`);
    must(/^Install/.test(btn), 'an enabled Install button should follow the scan, got ' + btn);
    await js(`window.__padGo({ sel: '.md-changes .card-foot button', text: 'Install', exact: false })`);
    await js('window.__press(0)');
    await js(`window.__wait(() => document.querySelector('.modal-back'), 4000)`);
    const q = await js(`document.querySelector('.modal-back .m-head')?.textContent || ''`);
    must(/^Install "/.test(q.trim()), 'Install should ask first: ' + q);
    must(await js(`(() => { const m = document.querySelector('.modal-back'); return !!(m && m.contains(document.activeElement)); })()`), 'the install question should hold focus');
    await js(`window.__padGo({ sel: '.modal-back button', text: 'Install', exact: true })`);
    await js('window.__press(0)');
    await js(`window.__wait(() => window.OT.state.slices.mods && !window.OT.state.slices.mods.busy && window.OT.state.slices.mods.item.status === 'installed', 25000)`);
    must(await js(`window.__hasCall('mods_apply')`), 'Install should call mods_apply');
  });

  await step('Suite: Change a jersey (read, then card -> Replace -> typed path)', async () => {
    await js(`window.__goTab('Suite')`);
    await js(`window.__padGo({ text: 'Jerseys', exact: true })`);
    await js('window.__press(0)');
    await js(`window.__wait(() => window.OT.state.slices.suite && window.OT.state.slices.suite.page === 'jerseys', 5000)`);
    await js(`window.__wait(() => document.querySelector('.tab-suite .cm-texstart'), 5000)`);
    await js(`window.__padGo({ text: 'Read the game\\'s jerseys' })`);
    await js('window.__press(0)');
    await js(`window.__wait(() => { const u = window.OT.state.slices.suite_jerseys; return u && u.state === 'error'; }, 12000)`);
    const err = await js(`window.OT.state.slices.suite_jerseys.error`);
    must(/Oodle support/.test(err), 'the made-up game cannot read jerseys without Oodle, said in words: ' + err);
    await js(`(() => {
      const cur = window.OT.state.slices.suite_jerseys;
      const jersey = { id: '1-0', title: 'Home', sub: '', pic: 'madeup', status: 'in', team: 1, style: 0, on: true, fixed: false, give: false, why: '', light: true };
      const picked = { ...jersey, team_name: 'Anaheim Ducks', folder: 'home/',
        files: [{ slot: 'home_0', label: 'Nameplate', size: '128x32', main: true, pic: 'madeup', changed: false, why: '' }] };
      window.OT.receive({ slices: { suite_jerseys: { ...cur, state: 'ready', game: true, roster: 'Made-up Custom Roster', key: 'madeup-key',
        team: 1, teams: [{ id: 1, name: 'Anaheim Ducks', league: 'nhl', league_name: 'NHL', new: 0 }], unused: 0, picked,
        groups: [{ id: 'in', name: 'In this roster', league: 'nhl', jerseys: [jersey] }],
        total: { new: 0, gone: 0, ticked: 0 }, other: { fixed: 0, gone: 0, changed: 0 }, can: { read: true, add: false, all: false }, problem: '', write_problem: '', busy: false } } });
      return 1;
    })()`);
    await wait(500);
    await js(`window.__padGo({ sel: '.cm-jp button', text: 'Replace', exact: true })`);
    await js('window.__press(0)');
    await js(`window.__wait(() => document.querySelector('.cm-jp input[placeholder*="Path of your picture"]'))`);
    must(await js(`window.__hasCall('suite_jerseys_replace')`), 'Replace should call suite_jerseys_replace');
    const args = await js(`window.__calls('suite_jerseys_replace').pop().args`);
    must(args && args[0] === 'home_0' && args[1] === '', 'Replace should ask for the slot with no path (the picker): ' + JSON.stringify(args));
    await js(`window.__padGo({ sel: '.cm-jp input[placeholder*="Path of your picture"]' })`);
    await shoot('jersey-typed-path');
  });

  await step('Suite: Scorebug (style -> Write to game -> confirm holds focus) -> Tune', async () => {
    await js(`window.OT.receive({ slices: { status: { text: '', tone: '', busy: false, progress: null } } })`);
    await js(`window.__padGo({ text: 'Scorebug', exact: true })`);
    await js('window.__press(0)');
    await js(`window.__wait(() => window.OT.state.slices.suite && window.OT.state.slices.suite.page === 'scorebug', 5000)`);
    await js(`window.__wait(() => document.querySelector('.tab-suite .cm-scorebug-page .cm-topbar select'), 5000)`);
    await js(`window.__padGo({ sel: '.tab-suite .cm-scorebug-page .cm-topbar select' })`);
    await js('window.__press(15)');       // Right changes the select
    await js(`window.__wait(() => window.OT.state.slices.suite_scorebug && window.OT.state.slices.suite_scorebug.style !== 'ea', 6000)`);
    must(await js(`window.__hasCall('suite_scorebug_style')`), 'changing the style should call suite_scorebug_style');
    await js(`window.__padGo({ text: 'Write to game', exact: true })`);
    await js('window.__press(0)');
    await js(`window.__wait(() => document.querySelector('.modal-back'), 5000)`);
    const title = await js(`document.querySelector('.modal-back .m-head')?.textContent || ''`);
    must(/scorebug/i.test(title) && /Write the/i.test(title), 'Write to game should ask first: ' + title);
    const inside = await js(`(() => { const m = document.querySelector('.modal-back'); return !!(m && m.contains(document.activeElement)); })()`);
    must(inside, 'a dialog should hold focus while it is open');
    await js('window.__press(5)');        // R1 must not change tabs under a dialog
    await wait(250);
    must(await js(`!!document.querySelector('.modal-back')`), 'a dialog should stay open under L1/R1');
    must((await js(`window.__norm(document.querySelector('.shelflist [role=tab][aria-selected=true]')?.textContent)`)) === 'Suite', 'a dialog should hold the tab too');
    await shoot('dialog-focus-question');
    await shoot('dialog-focus-question', 940, 640);
    await js('window.__press(1)');        // Circle/B goes back: answers Cancel
    await js(`window.__wait(() => !document.querySelector('.modal-back'), 4000)`);
    must(await js(`window.__hasCall('answer')`), 'B should answer the question (cancel)');

    // Tuner: the made-up game is not the Tallcedar-native build, so use a made-up ready tuner state for the pad path.
    await js(`(() => {
      window.__tuneRows = [
        { key: 'period', name: 'PeriodLength', words: 'Period length', kind: 'int', lo: 1, hi: 20, value: 5, game: 5, changed: false, waiting: false, about: 'How long a period lasts.' },
        { key: 'fatigue', name: 'Fatigue', words: 'Fatigue', kind: 'float', lo: 0, hi: 2, value: 1, game: 1, changed: false, waiting: false, about: '' },
      ];
      return 1;
    })()`);
    await js(`window.__padGo({ text: 'Tuner', exact: true })`);
    await js('window.__press(0)');
    await js(`window.__wait(() => document.querySelector('.cm-tuner'), 4000)`);
    // suite_page's own push says unread; draw the ready state the Tuner has once the build check passed
    await js(`window.OT.receive({ slices: { suite_tuner: { state: 'ready', version: '01.00', total: 2, changed: 0, can_apply: true,
      can_reset: false, pending: false, stale: '', presets: [], busy: false, gen: 1 } } })`);
    await js(`window.__wait(() => document.querySelector('.tab-suite .cm-tunelist input[type=range]'), 5000)`);
    await js(`window.__padGo({ sel: '.tab-suite .cm-tunelist input[type=range]' })`);
    await js('window.__press(15)');       // Right changes the range value
    await js(`window.__wait(() => window.__hasCall('suite_tuner_set'), 4000)`);
    const setCall = await js(`window.__calls('suite_tuner_set').pop().args`);
    must(setCall && setCall[0] === 'period' && Number(setCall[1]) === 6, 'Right on the slider should set 6: ' + JSON.stringify(setCall));
    await wait(350);
    await js(`window.__padGo({ sel: '.tab-suite .cm-tunefoot button', text: 'Apply', exact: false })`);
    await js('window.__press(0)');
    await js(`window.__wait(() => window.__hasCall('suite_tuner_apply'), 4000)`);
    must(await js(`window.__hasCall('suite_tuner_apply')`), 'Apply on Tuner should call suite_tuner_apply');
  });

  await step('Home: Update the app (Check for updates -> Update to 0.2.1)', async () => {
    await js(`window.__goTab('Home')`);
    await js(`window.__padGo({ text: 'Check for updates' })`);
    await js('window.__press(0)');
    await wait(300);
    must(await js(`window.__hasCall('appupdate_check')`), 'Check for updates should call appupdate_check');
    await js(`(() => {
      const u = window.OT.state.slices.appupdate;
      window.OT.receive({ slices: { appupdate: { ...u, latest: '0.2.1', newer: true, can_install: true, can_check: false, can_cancel: false,
        busy: false, text: 'A newer version of Overtime is ready to install.' } } });
      return 1;
    })()`);
    await wait(300);
    await js(`window.__padGo({ text: 'Update to 0.2.1' })`);
    await js('window.__press(0)');
    await wait(300);
    must(await js(`window.__hasCall('appupdate_install')`), 'Update to 0.2.1 should call appupdate_install');
  });

  await step('Suite: Teams & DB shows the Database view without an error', async () => {
    await js(`window.__goTab('Suite')`);
    await js(`window.__call('suite_page', 'teams')`);
    await js(`window.__wait(() => window.OT.state.slices.suite && window.OT.state.slices.suite.page === 'teams', 5000)`);
    await js(`window.__wait(() => document.querySelector('.tab-suite .cm-teamsview'), 5000)`);
    await js(`window.__padGo({ text: 'Database', exact: true })`);
    await js('window.__press(0)');
    await js(`window.__wait(() => document.querySelector('.tab-suite .cm-teamsview .columns.cm, .tab-error'), 4000)`);
    const err = await js(`document.querySelector('.tab-suite .tab-error')?.textContent || ''`);
    must(!err, 'Teams Database view crashed: ' + err);
    must(await js(`!!document.querySelector('.tab-suite .cm-teamsview .columns.cm')`), 'Teams Database view should render');
  });

  // no timer without a pad: destroying the pad in the browser is covered by the pure rules; here ensure no errors
  must(bad === 0, `${bad} page or console problem(s)`);
  console.log('PAD TASKS OK');
} catch (err) {
  console.log('FAILED:', err.message);
  if (bad) console.log('page problems:', bad);
  process.exitCode = 1;
} finally {
  ws.close();
  process.exit(process.exitCode || 0);
}
