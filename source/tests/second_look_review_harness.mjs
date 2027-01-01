// Live checks for the 06_second-look review fixes in the made-up app: hidden Tuner controls do not catch the
// keyboard/pad shortcuts, dialogs sit above the frame, Square saves on the page the footer/save row names,
// D-pad movement stays inside an open dropdown, and rendered text keeps at least 4.5:1 on every block in all themes.
// Run by tests/test_second_look_review.py. argv: <debug port> <app url>
const [, , dbg, url] = process.argv;
const pages = (await (await fetch(`http://127.0.0.1:${dbg}/json`)).json()).filter((x) => x.type === 'page');
const ws = new WebSocket(pages[0].webSocketDebuggerUrl);
await new Promise((r) => { ws.onopen = r; });
let n = 0, bad = 0;
const waiting = new Map();
ws.addEventListener('message', (e) => {
  const m = JSON.parse(e.data);
  if (m.id) { waiting.get(m.id)?.(m.result || m.error); waiting.delete(m.id); }
  if (m.method === 'Runtime.exceptionThrown') { bad++; console.log('PAGE ERROR', m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text); }
  if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') { bad++; console.log('CONSOLE ERROR', m.params.args.map((a) => a.value ?? a.description).join(' ').slice(0, 500)); }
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

const key = async (k) => {
  const code = k.length === 1 ? 'Key' + k.toUpperCase() : k;
  const vk = k.length === 1 ? k.toUpperCase().charCodeAt(0) : (k === 'Escape' ? 27 : 0);
  await send('Input.dispatchKeyEvent', { type: 'keyDown', key: k, code, text: k.length === 1 ? k : undefined, windowsVirtualKeyCode: vk });
  await send('Input.dispatchKeyEvent', { type: 'keyUp', key: k, code, windowsVirtualKeyCode: vk });
};

const STUB = ['save', 'roster_apply', 'lines_apply', 'strategy_apply', 'suite_tuner_open', 'suite_tuner_list',
  'suite_tuner_set', 'suite_tuner_apply', 'rosterupdate_check', 'rosterupdate_apply', 'prospectupdate_check',
  'prospectupdate_apply', 'setup_play'];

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
        if (m[1] === 'suite_tuner_list') reply = { rows: [], groups: [], total: 0, offset: 0, limit: 50, all: 0 };
        if (m[1] === 'roster_apply') reply = { applied: true, problems: [] };
        return new Response(JSON.stringify(reply), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }
    }
    return realFetch(url, opts);
  };
` });
await send('Page.navigate', { url });
for (let i = 0; i < 120 && !(await js('!!document.querySelector(".topstrip")')); i++) await wait(200);
await wait(1100);

const openRoster = async () => {
  await js(`window.__call = async (...a) => (await import('/js/bridge.js')).call(...a); 1`);
  await js(`window.__call('rosters_open', 'RosterCustom0')`);
  for (let i = 0; i < 100 && !(await js('!!(window.OT && window.OT.state.slices.save && window.OT.state.slices.save.roster)')); i++) await wait(200);
  await wait(700);
};
await openRoster();

await js(`(() => {
  const buttons = Array.from({ length: 16 }, () => ({ pressed: false, value: 0 }));
  const pad = { index: 0, id: 'made-up standard pad', connected: true, mapping: 'standard', axes: [0, 0, 0, 0], buttons };
  window.__pads = [pad];
  const ce = new Event('gamepadconnected');
  Object.defineProperty(ce, 'gamepad', { value: pad });
  window.dispatchEvent(ce);
  window.__sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  window.__frame = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  window.__press = async (i, hold = 18, rest = 30) => {
    const p = window.__pads[0];
    p.buttons[i] = { pressed: true, value: 1 };
    await window.__frame();
    if (hold) await window.__sleep(hold);
    p.buttons[i] = { pressed: false, value: 0 };
    await window.__frame();
    await window.__sleep(rest);
  };
  window.__norm = (s) => String(s || '').replace(/\\s+/g, ' ').trim();
  window.__tabName = () => window.__norm(document.querySelector('.shelflist [role=tab][aria-selected=true]')?.textContent);
  window.__goTab = async (label) => {
    const b = [...document.querySelectorAll('.shelflist [role=tab]')].find((x) => window.__norm(x.textContent) === label);
    if (b) b.click();
    await window.__sleep(450);
  };
  return 1;
})()`);
await wait(300);

const clickTab = async (label) => { await js(`window.__goTab(${JSON.stringify(label)})`); await wait(250); };
const setTheme = async (name) => {
  await js(`localStorage.setItem('overtime24.app.colour', ${JSON.stringify(name)}); location.reload(); 1`);
  for (let i = 0; i < 120 && !(await js('!!document.querySelector(".topstrip")')); i++) await wait(200);
  await wait(900);
  await openRoster();
  await js(`(() => {
    const buttons = Array.from({ length: 16 }, () => ({ pressed: false, value: 0 }));
    const pad = { index: 0, id: 'made-up standard pad', connected: true, mapping: 'standard', axes: [0, 0, 0, 0], buttons };
    window.__pads = [pad];
    window.__sleep = (ms) => new Promise((r) => setTimeout(r, ms));
    window.__frame = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    window.__press = async (i, hold = 18, rest = 30) => {
      const p = window.__pads[0];
      p.buttons[i] = { pressed: true, value: 1 };
      await window.__frame();
      if (hold) await window.__sleep(hold);
      p.buttons[i] = { pressed: false, value: 0 };
      await window.__frame();
      await window.__sleep(rest);
    };
    window.__norm = (s) => String(s || '').replace(/\\s+/g, ' ').trim();
    window.__tabName = () => window.__norm(document.querySelector('.shelflist [role=tab][aria-selected=true]')?.textContent);
    window.__goTab = async (label) => {
      const b = [...document.querySelectorAll('.shelflist [role=tab]')].find((x) => window.__norm(x.textContent) === label);
      if (b) b.click();
      await window.__sleep(450);
    };
    return 1;
  })()`);
  await wait(300);
};

try {
  // 1. After visiting Suite -> Tuner, its hidden Apply and search must not answer S/T or Triangle on Roster.
  try {
    await clickTab('Suite');
    await wait(500);
    const sub = await js(`(() => { const b = [...document.querySelectorAll('.cm-subnav button')].find((x) => window.__norm(x.textContent) === 'Tuner'); b && b.click(); return !!b; })()`);
    check(sub, 'Suite subnav did not have Tuner');
    await wait(900);
    await js(`window.OT.receive({ slices: { suite_tuner: { state: 'ready', version: '01.00', total: 2, changed: 1, can_apply: true,
      can_reset: true, pending: false, stale: '', presets: [], busy: false, gen: 1 } } })`);
    await wait(600);
    await clickTab('Roster');
    await wait(400);
    const hiddenApply = await js(`(() => { const b = document.querySelector('.tab-suite [data-pad-square]'); return !!(b && b.closest('[hidden]')); })()`);
    check(hiddenApply, 'Tuner apply in the hidden Suite pane was not found');
    await js(`(document.activeElement && document.activeElement.blur && document.activeElement.blur()); 1`);
    await key('t');
    await wait(300);
    const afterT = await js(`(() => { const a = document.activeElement; const p = a && a.closest('.tpane'); return { search: !!(a && a.matches('[data-pad-search]')), visible: !!(a && !a.closest('[hidden]') && a.getClientRects().length > 0), roster: !!(p && p.classList.contains('tab-roster')) }; })()`);
    check(afterT.search && afterT.visible && afterT.roster, 'keyboard T did not focus the visible Roster search: ' + JSON.stringify(afterT));
    await js(`(document.activeElement && document.activeElement.blur && document.activeElement.blur()); 1`);
    await js('window.__press(3)');
    await wait(250);
    const afterTri = await js(`(() => { const a = document.activeElement; const p = a && a.closest('.tpane'); return { search: !!(a && a.matches('[data-pad-search]')), visible: !!(a && !a.closest('[hidden]') && a.getClientRects().length > 0), roster: !!(p && p.classList.contains('tab-roster')) }; })()`);
    check(afterTri.search && afterTri.visible && afterTri.roster, 'pad Triangle did not focus the visible Roster search: ' + JSON.stringify(afterTri));
    const before = await js('window.__called.length');
    await js(`(document.activeElement && document.activeElement.blur && document.activeElement.blur()); 1`);
    await key('s');
    await wait(500);
    const callsS = await js(`window.__called.slice(${before}).map((c) => c.name)`);
    check(!callsS.includes('suite_tuner_apply'), 'keyboard S on Roster called the hidden Tuner Apply: ' + JSON.stringify(callsS));
    const beforePad = await js('window.__called.length');
    await js('window.__press(2)');
    await wait(500);
    const callsSq = await js(`window.__called.slice(${beforePad}).map((c) => c.name)`);
    check(!callsSq.includes('suite_tuner_apply'), 'pad Square on Roster called the hidden Tuner Apply: ' + JSON.stringify(callsSq));
  } catch (err) { failures.push('hidden controls check broke: ' + err.message); }

  // 2. A dialog sits above the header and page bar, and the header controls cannot be clicked behind it.
  try {
    await clickTab('Roster');
    await wait(300);
    await js(`document.querySelector('.sb-edits').click(); 1`);
    await wait(350);
    const modal = await js(`(() => {
      const back = document.querySelector('.modal-back');
      if (!back) return { error: 'no modal' };
      const top = document.querySelector('.topstrip'), bar = document.querySelector('.pagebar');
      const z = (el) => Number(getComputedStyle(el).zIndex) || 0;
      const brand = document.querySelector('.ts-brand');
      const r = brand.getBoundingClientRect();
      const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      return { zBack: z(back), zTop: z(top), zBar: z(bar), hitInModal: !!(hit && (hit === back || back.contains(hit))), hitHeader: !!(hit && hit.closest && hit.closest('.topstrip')) };
    })()`);
    check(!!modal.zBack && modal.zBack > modal.zTop && modal.zBack > modal.zBar, 'dialog z-index is under the header/page bar: ' + JSON.stringify(modal));
    check(modal.hitInModal && !modal.hitHeader, 'header brand is clickable behind the dialog: ' + JSON.stringify(modal));
    const r = await js(`(() => { const b = document.querySelector('.ts-brand').getBoundingClientRect(); return { x: b.left + b.width / 2, y: b.top + b.height / 2 }; })()`);
    await send('Input.dispatchMouseEvent', { type: 'mousePressed', x: r.x, y: r.y, button: 'left', clickCount: 1 });
    await send('Input.dispatchMouseEvent', { type: 'mouseReleased', x: r.x, y: r.y, button: 'left', clickCount: 1 });
    await wait(350);
    const afterClick = await js(`({ tab: window.__tabName(), modal: !!document.querySelector('.modal-back') })`);
    check(afterClick.tab === 'Roster', 'clicking the header behind the dialog changed the page: ' + JSON.stringify(afterClick));
    await key('Escape');
    await wait(250);
    await send('Emulation.setDeviceMetricsOverride', { width: 940, height: 640, deviceScaleFactor: 1, mobile: false });
    await wait(300);
    await js(`document.querySelector('#pagebar [data-drop="tools"] .dd-btn').click(); 1`);
    await wait(200);
    await js(`(() => { const b = [...document.querySelectorAll('#pagebar .pan-item')].find((x) => window.__norm(x.textContent) === 'About'); b && b.click(); return !!b; })()`);
    await wait(350);
    const about = await js(`(() => {
      const head = document.querySelector('.modal .m-head');
      if (!head) return { error: 'no About title' };
      const r = head.getBoundingClientRect();
      const hit = document.elementFromPoint(r.left + Math.min(120, r.width / 2), r.top + Math.min(12, r.height / 2));
      return { inHead: !!(hit && head.contains(hit)), inHeader: !!(hit && hit.closest && hit.closest('.topstrip')) };
    })()`);
    check(about.inHead && !about.inHeader, 'About title is covered by the header at 940x640: ' + JSON.stringify(about));
    await key('Escape');
    await wait(250);
    await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
    await wait(250);
  } catch (err) { failures.push('dialog check broke: ' + err.message); }

  // 3/4. Square saves on Roster and on Patch's Save row, never the hidden Tuner Apply.
  try {
    await clickTab('Roster');
    await wait(300);
    const nums = await js(`(() => {
      const face = document.querySelector('.tab-roster .ro-face');
      const num = document.querySelector('.tab-roster .ro-num');
      const ovr = document.querySelector('.tab-roster .ro-ovr');
      if (!face || !num || !ovr) return { error: 'missing number, face or overall on the player card' };
      const f = face.getBoundingClientRect(), n = num.getBoundingClientRect(), o = ovr.getBoundingClientRect();
      const size = (el) => parseFloat(getComputedStyle(el.querySelector('b') || el).fontSize);
      return { nf: size(num), of: size(ovr), n: [n.left, n.top, n.right, n.bottom], f: [f.left, f.top, f.right, f.bottom],
        insideFace: n.left >= f.left - 4 && n.right <= f.right + 4 && n.top >= f.top - 4 && n.bottom <= f.bottom + 4,
        awayFromOvr: n.right <= o.left || n.bottom <= o.top || n.top >= o.bottom,
        text: window.__norm(num.textContent), ovrText: window.__norm(ovr.textContent) };
    })()`);
    check(!nums.error, 'player card numbers check: ' + JSON.stringify(nums));
    if (!nums.error) {
      check(/\d/.test(nums.text) && /\d/.test(nums.ovrText), 'player card number or overall text missing: ' + JSON.stringify(nums));
      check(nums.nf <= 22 && nums.nf <= nums.of * 0.5, 'player number is not clearly smaller than the overall: ' + JSON.stringify(nums));
      check(nums.insideFace, 'player number is not next to the player\'s face: ' + JSON.stringify(nums));
      check(nums.awayFromOvr, 'player number overlaps the overall: ' + JSON.stringify(nums));
    }
    await js(`(() => { const s = window.OT.state.slices.save; window.OT.receive({ slices: { save: { ...s, edits_count: 1, button: { text: 'Save', enabled: true } } } }); return 1; })()`);
    await wait(300);
    let before = await js('window.__called.length');
    await js('window.__press(2)');
    await wait(400);
    let calls = await js(`window.__called.slice(${before}).map((c) => c.name)`);
    check(calls.includes('save') && !calls.includes('suite_tuner_apply') && !calls.includes('roster_apply'), 'Square on Roster with unsaved edits should call save only: ' + JSON.stringify(calls));

    await clickTab('Patch');
    await wait(500);
    await js(`(() => {
      const s = window.OT.state.slices.save || {};
      const u = window.OT.state.slices.rosterupdate || {};
      const roster = s.roster || { id: 'RosterCustom0', name: 'Made-up Custom Roster' };
      window.OT.receive({ slices: {
        save: { ...s, roster, edits_count: 1, unsaved: true, button: { text: 'Save', enabled: true } },
        rosterupdate: { ...u, roster, unsaved: true }
      } });
      return 1;
    })()`);
    await wait(400);
    const saveRow = await js(`(() => { const b = document.querySelector('.tab-patch .gp-save-go'); return { has: !!b, square: !!(b && b.matches('[data-pad-square]')) }; })()`);
    check(saveRow.has && saveRow.square, 'Patch Save row is not marked for Square: ' + JSON.stringify(saveRow));
    before = await js('window.__called.length');
    await js('window.__press(2)');
    await wait(400);
    calls = await js(`window.__called.slice(${before}).map((c) => c.name)`);
    check(calls.includes('save') && !calls.includes('suite_tuner_apply'), 'Square on Patch Save row should call save: ' + JSON.stringify(calls));
  } catch (err) { failures.push('Square check broke: ' + err.message); }

  // 5. D-pad movement stays inside an open dropdown, wrapping at its ends.
  try {
    await clickTab('Roster');
    await wait(300);
    await js('window.__press(9)');
    await wait(250);
    const opened = await js(`!!document.querySelector('#pagebar [data-drop="tools"].open .pan')`);
    check(opened, 'Options did not open the Tools dropdown');
    let escaped = null;
    for (let i = 0; i < 12; i++) {
      await js('window.__press(13)');
      await wait(45);
      const st = await js(`(() => { const pan = document.querySelector('.dd.open .pan'); const a = document.activeElement; return { open: !!pan, inPan: !!(a && pan && pan.contains(a)), tag: a && a.tagName, cls: String(a && a.className || '') }; })()`);
      if (!st.open || !st.inPan) { escaped = { dir: 'down', i: i + 1, ...st }; break; }
    }
    check(!escaped, 'D-pad Down left the open dropdown: ' + JSON.stringify(escaped));
    for (let i = 0; i < 12 && !escaped; i++) {
      await js('window.__press(12)');
      await wait(45);
      const st = await js(`(() => { const pan = document.querySelector('.dd.open .pan'); const a = document.activeElement; return { open: !!pan, inPan: !!(a && pan && pan.contains(a)), tag: a && a.tagName, cls: String(a && a.className || '') }; })()`);
      if (!st.open || !st.inPan) { escaped = { dir: 'up', i: i + 1, ...st }; break; }
    }
    check(!escaped, 'D-pad Up left the open dropdown: ' + JSON.stringify(escaped));
    await key('Escape');
    await wait(200);
  } catch (err) { failures.push('dropdown D-pad check broke: ' + err.message); }

  // 6. Rendered text keeps 4.5:1 on every block in all three themes, on every second-look page.
  try {
    const scan = `(() => {
      const hex = (s) => { s = String(s || '').trim().replace('#', ''); return [parseInt(s.slice(0, 2), 16), parseInt(s.slice(2, 4), 16), parseInt(s.slice(4, 6), 16)]; };
      const parse = (s) => {
        const m = String(s || '').match(/rgba?\\(([^)]+)\\)/);
        if (!m) return [0, 0, 0, 0];
        const p = m[1].split(',').map((x) => parseFloat(x));
        return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1];
      };
      const over = (fg, bg) => [0, 1, 2].map((i) => fg[i] * fg[3] + bg[i] * (1 - fg[3]));
      const lum = (c) => {
        const f = (x) => { x /= 255; return x <= .03928 ? x / 12.92 : Math.pow((x + .055) / 1.055, 2.4); };
        return .2126 * f(c[0]) + .7152 * f(c[1]) + .0722 * f(c[2]);
      };
      const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + .05) / (Math.min(x, y) + .05); };
      const base = hex(getComputedStyle(document.body).getPropertyValue('--g1'));
      const out = [];
      const seen = new Set();
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      while (walker.nextNode()) {
        const tn = walker.currentNode;
        const text = String(tn.nodeValue || '').trim();
        if (!text) continue;
        const el = tn.parentElement;
        if (!el || seen.has(el)) continue; seen.add(el);
        if (el.closest('script, style, svg, [hidden], [aria-hidden="true"], .backdrop, .pan')) continue;
        if (el.closest('[disabled], [aria-disabled="true"], .dim')) continue;
        const cs = getComputedStyle(el);
        if (cs.display === 'none' || cs.visibility === 'hidden') continue;
        const r = el.getBoundingClientRect();
        if (r.width < 2 || r.height < 2 || r.bottom <= 0 || r.top >= innerHeight || r.right <= 0 || r.left >= innerWidth) continue;
        if (!el.getClientRects().length) continue;
        // background: the theme's brightest ground (worst case), then ancestors' backgrounds within #app
        let bg = base.slice();
        const chain = [];
        for (let a = el; a && a !== document.body && a !== document.documentElement; a = a.parentElement) chain.push(a);
        chain.reverse();
        for (const a of chain) {
          if (!a.closest || !a.closest('#app')) continue;
          const c = parse(getComputedStyle(a).backgroundColor);
          if (c[3] > 0) bg = over(c, bg);
        }
        const tc = parse(cs.color);
        let op = 1;
        for (let a = el; a && a !== document.documentElement; a = a.parentElement) op *= parseFloat(getComputedStyle(a).opacity || '1');
        tc[3] = (isNaN(tc[3]) ? 1 : tc[3]) * op;
        const fg = over(tc, bg);
        const cr = ratio(fg, bg);
        if (cr < 4.5) out.push({ text: text.slice(0, 28), cls: String(el.className || el.tagName).slice(0, 50), ratio: Math.round(cr * 100) / 100, color: cs.color, bg: bg.map((x) => Math.round(x)) });
      }
      return out;
    })()`;
    for (const theme of ['purple', 'blue', 'teal']) {
      await setTheme(theme);
      const problems = [];
      for (const tab of ['Home', 'Settings', 'Patch', 'Roster', 'Lines', 'Strategy', 'Mods', 'Suite']) {
        await clickTab(tab);
        await wait(260);
        const badList = await js(scan);
        for (const b of badList) problems.push({ tab, ...b });
      }
      const uniq = [];
      const keys = new Set();
      for (const p of problems) { const k = p.cls + '|' + p.ratio + '|' + p.text; if (!keys.has(k)) { keys.add(k); uniq.push(p); } }
      check(uniq.length === 0, `${theme} contrast below 4.5: ${JSON.stringify(uniq.slice(0, 12))}`);
    }
  } catch (err) { failures.push('contrast check broke: ' + err.message); }

  if (bad) failures.push(`${bad} page or console errors`);
  if (failures.length) {
    console.log('SECOND LOOK REVIEW FAILED:');
    for (const f of failures) console.log(' - ' + f);
    process.exitCode = 1;
  } else {
    console.log('SECOND LOOK REVIEW OK');
  }
} catch (err) {
  console.log('SECOND LOOK REVIEW FAILED:', err && err.stack ? err.stack : String(err));
  process.exitCode = 1;
} finally {
  try { ws.close(); } catch (err) { /* gone */ }
}
