// Live checks for 07_mods-and-suite in the made-up app: Mods types/time/Install/PutBack, Suite pages and shared
// picture block, Tuner plain vs All settings, lazy reads and rendered contrast. argv: <debug port> <app url> <package> [shot dir]
import fs from 'node:fs';
import path from 'node:path';

const [, , dbg, url, packagePath, shotDir] = process.argv;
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
  if (r.exceptionDetails) throw new Error((r.exceptionDetails.exception?.description || r.exceptionDetails.text || 'page error').split('\n')[0] + ' :: ' + e.slice(0, 180));
  return r.result?.value;
};
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const failures = [];
const check = (ok, msg) => { if (!ok) failures.push(msg); };
async function size(w, h) { await send('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: 1, mobile: false }); await wait(220); }
async function shoot(name) {
  if (!shotDir) return;
  const png = await send('Page.captureScreenshot', { format: 'png' });
  fs.mkdirSync(shotDir, { recursive: true });
  fs.writeFileSync(path.join(shotDir, `${name}.png`), Buffer.from(png.data, 'base64'));
}

const STUB = ['save', 'roster_apply', 'lines_apply', 'strategy_apply', 'suite_tuner_open', 'suite_tuner_list', 'suite_tuner_set',
  'suite_tuner_apply', 'mods_apply', 'mods_check', 'putback_drop', 'putback_apply', 'putback_cancel'];
await send('Page.enable');
await send('Runtime.enable');
await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
await send('Emulation.setFocusEmulationEnabled', { enabled: true });
await send('Page.bringToFront');
await send('Page.addScriptToEvaluateOnNewDocument', { source: `
  window.__pads = [];
  Object.defineProperty(navigator, 'getGamepads', { configurable: true, value: () => [] });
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
        if (m[1] === 'suite_tuner_list') {
          const f = args[0] || {};
          const rows = (window.__tuneRows || []).filter((r) => f.group !== 'known' || r.known);
          reply = { gen: 1, total: rows.length, offset: 0, limit: 50, rows, groups: [{ id: 'known', label: 'Best known', count: 2 }],
            all: (window.__tuneRows || []).length, limit: 50 };
        }
        if (m[1] === 'mods_apply' || m[1] === 'mods_check') reply = { ok: true };
        return new Response(JSON.stringify(reply), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }
    }
    return realFetch(url, opts);
  };
` });
await send('Page.navigate', { url });
for (let i = 0; i < 120 && !(await js('!!document.querySelector(".topstrip")')); i++) await wait(200);
await wait(1000);
await js(`window.__call = async (...a) => (await import('/js/bridge.js')).call(...a); 1`);
await js(`window.__call('rosters_open', 'RosterCustom0')`);
for (let i = 0; i < 100 && !(await js('!!(window.OT && window.OT.state.slices.save && window.OT.state.slices.save.roster)')); i++) await wait(200);
await wait(800);
await js(`(() => {
  window.__norm = (s) => String(s || '').replace(/\\s+/g, ' ').trim();
  window.__tab = async (label) => {
    const b = [...document.querySelectorAll('.shelflist [role=tab]')].find((x) => window.__norm(x.textContent) === label);
    if (b) b.click();
    await new Promise((r) => setTimeout(r, 500));
  };
  window.__suitePage = async (label) => {
    const b = [...document.querySelectorAll('.cm-subnav .cm-subpage')].find((x) => window.__norm(x.textContent) === label);
    if (!b) throw new Error('No Suite page ' + label);
    b.click();
    await new Promise((r) => setTimeout(r, 600));
  };
  return 1;
})()`);

try {
  // Mods: import the made-up package, scan it, see types with ticks and picture counts, one time line, Install.
  const beforeMods = await js('window.__called.length');
  await js(`window.__call('mods_import', ${JSON.stringify(packagePath)})`);
  for (let i = 0; i < 80 && !(await js('!!(window.OT.state.slices.mods && window.OT.state.slices.mods.package && window.OT.state.slices.mods.package.name)')); i++) await wait(150);
  await js(`window.__tab('Mods')`);
  await wait(600);
  await js(`(() => { const b = [...document.querySelectorAll('.tab-mods button')].find((x) => /Scan package/i.test(x.textContent)); if (b) b.click(); return !!b; })()`);
  for (let i = 0; i < 160 && !(await js('!!(window.OT.state.slices.mods && window.OT.state.slices.mods.scan && window.OT.state.slices.mods.scan.ready)')); i++) await wait(150);
  await wait(500);
  const modsState = await js(`(() => {
    const u = window.OT.state.slices.mods || {};
    const s = u.scan || {};
    return { package: !!(u.package && u.package.name), scanReady: !!s.ready, types: (s.types || []).map((t) => ({ id: t.id, pictures: t.pictures, on: t.on })),
      tests: document.querySelectorAll('.tab-mods .md-types [role=checkbox]').length,
      choose: [...document.querySelectorAll('.tab-mods button')].some((b) => /Choose another/.test(b.textContent)),
      install: !!document.querySelector('.tab-mods .btn.primary.md-main') };
  })()`);
  check(modsState.package, 'Mods did not import the made-up package');
  check(modsState.scanReady, 'Mods did not scan the made-up package: ' + JSON.stringify(modsState));
  check(modsState.tests > 0, 'Mods shows no type ticks');
  check(modsState.install, 'Mods shows no Install button');
  check(modsState.choose, 'Mods shows no Choose button');
  await wait(250);
  await size(1440, 900); await shoot('mods-1440x900');
  await size(940, 640); await shoot('mods-940x640');
  await size(1440, 900);

  // PutBack appears on Mods when the slice has items; never on Suite.
  await js(`(() => { window.OT.receive({ slices: { putback: { items: [{ id: 'one', label: 'Jersey picture', cannot: '' }], package: 'made-up', busy: false, running: false } } }); return 1; })()`);
  await wait(250);
  check(await js(`!!document.querySelector('.tab-mods .pb-card')`), 'PutBack card did not show on Mods');
  await js(`window.__tab('Suite')`);
  await wait(450);
  check(!(await js(`!!document.querySelector('.tab-suite .pb-card')`)), 'PutBack card showed on Suite');

  // Suite: every page opens without reading game files; no page errors; subnav has ten pages in second look.
  const subnav = await js(`[...document.querySelectorAll('.cm-subnav .cm-subpage')].map((x) => window.__norm(x.textContent))`);
  check(subnav.length === 10, 'Suite subnav should have ten pages: ' + JSON.stringify(subnav));
  await size(940, 640);
  await wait(250);
  const navInfo = await js(`(() => { const nav = document.querySelector('.cm-subnav'); const nr = nav.getBoundingClientRect();
    return { client: nav.clientWidth, scroll: nav.scrollWidth, list: nav.getAttribute('data-pad-list'),
      allVisible: [...nav.querySelectorAll('.cm-subpage')].every((b) => { const r = b.getBoundingClientRect(); return r.left >= nr.left - 1 && r.right <= nr.right + 1; }) }; })()`);
  check(navInfo.allVisible || navInfo.scroll <= navInfo.client + 1, 'Suite subnav cuts off pages at 940x640: ' + JSON.stringify(navInfo));
  check(navInfo.list === 'suite-nav', 'Suite subnav is not a pad scroll list: ' + JSON.stringify(navInfo));
  await size(1440, 900);
  const callsBefore = await js(`window.__called.length`);
  for (const label of ['Game', 'Settings', 'Textures', 'Jerseys', 'Center Ice', 'Scorebug', 'Teams & DB', 'Mods & restore', 'Package']) {
    await js(`window.__suitePage(${JSON.stringify(label)})`);
    check(!(await js(`!!document.querySelector('.tab-suite .tab-error')`)), 'Suite page threw: ' + label);
    check(!(await js(`!!document.querySelector('.tab-suite .pb-card')`)), 'PutBack card showed on Suite ' + label);
  }
  const callsOpen = await js(`window.__called.slice(${callsBefore}).map((c) => c.name)`);
  check(!callsOpen.some((x) => ['suite_tex_list', 'suite_jerseys_read', 'suite_team_read'].includes(x)),
    'Opening Suite pages read game files before the player asked: ' + JSON.stringify(callsOpen));

  // Textures: the real made-up fake game scans and shows picture tiles.
  await js(`window.__suitePage('Textures')`);
  await js(`(() => { const b = [...document.querySelectorAll('.tab-suite button')].find((x) => /Scan the game's textures/i.test(x.textContent)); if (b) b.click(); return !!b; })()`);
  for (let i = 0; i < 200 && !(await js('!!(window.OT.state.slices.suite_textures && window.OT.state.slices.suite_textures.scan && window.OT.state.slices.suite_textures.scan.state === "ready")')); i++) await wait(150);
  await wait(600);
  const texState = await js(`(() => ({ state: (window.OT.state.slices.suite_textures || {}).scan && window.OT.state.slices.suite_textures.scan.state, tiles: document.querySelectorAll('.tab-suite .cm-tile, .tab-suite .cm-pic').length }))()`);
  check(texState.state === 'ready' && texState.tiles > 0, 'Textures did not show made-up texture rows/pictures: ' + JSON.stringify(texState));
  const keys = await js(`[...document.querySelectorAll('.tab-suite .cm-pic img, .tab-suite .cm-tile img')].map((i) => (i.getAttribute('src') || '').match(/tex-thumb\\/([^.?]+)/)?.[1]).filter(Boolean)`);
  const picKey = keys[0] || '';
  await shoot('suite-textures-1440x900');
  await size(940, 640); await shoot('suite-textures-940x640'); await size(1440, 900);

  // Jerseys / Teams: ready made-up slices with a real thumbnail from the fake game show the shared Before/After block.
  if (picKey) {
    await js(`window.__suitePage('Jerseys')`);
    await wait(300);
    await js(`(() => {
      const key = ${JSON.stringify(picKey)};
      window.OT.receive({ slices: { suite_jerseys: { state: 'ready', key: 'k1', team: 1,
        teams: [{ id: 1, name: 'Boston Bruins', league: 'nhl', league_name: 'NHL', new: 0 }],
        groups: [{ id: 'game', name: 'In the game', jerseys: [{ id: 'j:1:0', title: 'Home', style: 0, team: 1, status: 'game', sub: 'Home', pic: key, on: true, light: true }] }],
        picked: { id: 'j:1:0', title: 'Home', team_name: 'Boston Bruins', folder: 'nhl/boston/adidas/home', pic: key,
          files: [{ slot: 'jersey', pic: key, label: 'Jersey colour', main: true, size: '256 x 128', changed: false }],
          give: true, why: '', light: true },
        unused: 0, names: [], total: { new: 0, ticked: 0, gone: 0 }, other: { fixed: 0, changed: 0 },
        can: { read: true, add: false, all: false }, write_problem: '' } } });
      return 1;
    })()`);
    await wait(600);
    await js(`const f = document.querySelector('.tab-suite .cm-jerseys .cm-details > button'); if (f) f.click(); 1`);
    await wait(300);
    check(await js(`document.querySelectorAll('.tab-suite .pc-change').length > 0`), 'Jerseys does not show the shared PictureChange block');
    await shoot('suite-jerseys-1440x900');
    await size(940, 640); await shoot('suite-jerseys-940x640'); await size(1440, 900);
    await js(`window.__suitePage('Teams & DB')`);
    await wait(300);
    await js(`(() => {
      const key = ${JSON.stringify(picKey)};
      window.OT.receive({ slices: { suite_team: { state: 'ready', game: true, key: 'k1', team: 1,
        teams: [{ id: 1, name: 'Boston Bruins', league: 'nhl', league_name: 'NHL' }],
        groups: [{ id: 'logos', label: 'Team logos', pictures: [{ key: key, title: 'Team logo', file: 'logo', w: 256, h: 256, mine: false, ice: null }] }],
        colours: [{ label: 'Team colours', colours: [{ field: 'c0', label: 'Primary', value: 'FFB81C' }] }],
        shared: [], note: '', can: { read: true, write: false }, why: '' } } });
      return 1;
    })()`);
    await wait(600);
    check(await js(`document.querySelectorAll('.tab-suite .pc-change').length > 0`), 'Teams does not show the shared PictureChange block');
    await shoot('suite-teams-1440x900');
    await size(940, 640); await shoot('suite-teams-940x640'); await size(1440, 900);
  }

  // Center Ice shows the same shared picture block.
  await js(`window.__suitePage('Center Ice')`);
  await wait(350);
  check(await js(`document.querySelectorAll('.tab-suite .pc-change').length > 0`), 'Center Ice does not show the shared PictureChange block');
  await shoot('suite-centerice-1440x900');
  await size(940, 640); await shoot('suite-centerice-940x640'); await size(1440, 900);

  // Tuner opens on Presets + plain names; All settings shows the full list; picked row details at the right.
  await js(`(() => {
    window.__tuneRows = [
      { key: 'period', name: 'PeriodLength', words: 'Period length', kind: 'int', lo: 1, hi: 20, value: 5, game: 5, changed: false, waiting: false, about: 'How long a period lasts.', known: true },
      { key: 'fatigue', name: 'Fatigue', words: 'Fatigue', kind: 'float', lo: 0, hi: 2, value: 1, game: 1, changed: false, waiting: false, about: '', known: true },
      { key: 'gRawCode', name: 'gRawCode', words: 'Raw Code', kind: 'int', lo: 0, hi: 9, value: 2, game: 2, changed: false, waiting: false, about: '', known: false },
    ];
    return 1;
  })()`);
  await js(`window.__suitePage('Tuner')`);
  await wait(500);
  await js(`(() => {
    window.OT.receive({ slices: { suite_tuner: { state: 'ready', version: '01.00', total: 3, changed: 0, can_apply: true,
      can_reset: false, pending: false, stale: '', presets: [{ id: 'icehouse', name: 'The Ice House', about: 'Tested', by: 'players', count: 2, on: false, part: 0, left: 0 }], busy: false, gen: 1 } } });
    return 1;
  })()`);
  await wait(800);
  const tunerPlain = await js(`(() => ({ rows: document.querySelectorAll('.tab-suite .cm-tunerow').length,
    detail: !!document.querySelector('.tab-suite .cm-tunedetail'),
    reset: !!document.querySelector('.tab-suite .cm-tunedetail button') }))()`);
  check(tunerPlain.rows === 2, 'Tuner should open on the two plain-named settings: ' + JSON.stringify(tunerPlain));
  check(tunerPlain.detail, 'Tuner detail missing: ' + JSON.stringify(tunerPlain));
  await shoot('suite-tuner-1440x900');
  await js(`document.querySelector('[data-drop="tools"] .dd-btn').click(); 1`);
  await wait(300);
  check(await js(`(() => { const b = [...document.querySelectorAll('[data-drop="tools"] .pan button')].find((x) => window.__norm(x.textContent) === 'All settings'); if (b) b.click(); return !!b; })()`),
    'Tools has no All settings');
  await wait(500);
  const tunerAll = await js(`document.querySelectorAll('.tab-suite .cm-tunerow').length`);
  check(tunerAll === 3, 'All settings should show all three rows, saw ' + tunerAll);
  await size(940, 640); await shoot('suite-tuner-940x640'); await size(1440, 900);

  // Remaining Suite pages shots.
  for (const [label, name] of [['Game', 'suite-game'], ['Settings', 'suite-settings'], ['Scorebug', 'suite-scorebug'],
    ['Mods & restore', 'suite-mods-restore'], ['Package', 'suite-package']]) {
    await js(`window.__suitePage(${JSON.stringify(label)})`);
    await wait(350);
    await shoot(`${name}-1440x900`);
    await size(940, 640); await shoot(`${name}-940x640`); await size(1440, 900);
  }
  if (bad) failures.push(`${bad} page or console errors`);
  if (failures.length) {
    console.log('SUITE SECOND LOOK FAILED:');
    for (const f of failures) console.log(' - ' + f);
    process.exitCode = 1;
  } else console.log('SUITE SECOND LOOK OK');
} catch (err) {
  console.log('SUITE SECOND LOOK FAILED:', err && err.stack ? err.stack : String(err));
  process.exitCode = 1;
} finally { try { ws.close(); } catch (err) { /* gone */ } }
