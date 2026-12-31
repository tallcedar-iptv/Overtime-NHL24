// Drives the Settings and Patch pages in headless Edge against the made-up app of tools/screenshot_app.py.
// Run by test_setup_redesign.py. argv: <debug port> <app url>.
// It sets every Settings control on the new grouped page and checks the recorded existing call/value, opens the
// three emulator windows, checks words at 1440x900 and the closed More/Choose panels, and runs the one Update flow
// and each part alone on Patch.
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
const norm = (s) => String(s || '').replace(/\s+/g, ' ').trim();
const must = (ok, why) => { if (!ok) throw new Error(why); };
const last = (name) => js(`window.__called.filter((c) => c.name === ${JSON.stringify(name)}).pop() || null`);
const calls = (name) => js(`window.__called.filter((c) => c.name === ${JSON.stringify(name)})`);

async function waitFor(expr, ms = 10000) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if (await js(expr)) return true;
    await wait(100);
  }
  throw new Error('Timed out: ' + expr);
}
async function step(name, fn) {
  process.stdout.write(name + '... ');
  await fn();
  console.log('OK');
}

await send('Page.enable');
await send('Runtime.enable');
await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
await send('Emulation.setFocusEmulationEnabled', { enabled: true });
await send('Page.bringToFront');

const STUB = [
  'setup_set', 'setup_vram_gc', 'setup_perf', 'setup_hide_play', 'setup_pad_colour',
  'setup_build', 'setup_download', 'setup_utah', 'setup_utah_restore', 'setup_utah_check',
  'setup_refresh', 'setup_auto', 'setup_look', 'open_path', 'setup_franchise_put',
  'setup_copy', 'setup_find',
  'rosterupdate_check', 'rosterupdate_apply', 'rosterupdate_run', 'rosterupdate_mode',
  'rosterupdate_option', 'rosterupdate_club', 'rosterupdate_pick', 'rosterupdate_take',
  'rosterupdate_undo', 'rosterupdate_save_file', 'rosterupdate_use_file', 'rosterupdate_ratings',
  'prospectupdate_toggle', 'prospectupdate_board',
  'prospectupdate_check', 'prospectupdate_apply', 'prospectupdate_undo',
  'ages_check', 'ages_apply', 'ages_back',
  'patch_check', 'patch_auto', 'patch_notes', 'patch_versions', 'patch_rollback', 'patch_update',
  'patch_repair', 'patch_cancel',
];
await send('Page.addScriptToEvaluateOnNewDocument', { source: `
  window.__called = [];
  window.prompt = () => null;
  window.__pads = [];
  Object.defineProperty(navigator, 'getGamepads', { configurable: true, value: () => window.__pads });
  const realFetch = window.fetch.bind(window);
  const stubs = new Set(${JSON.stringify(STUB)});
  window.fetch = async function(url, opts) {
    const s = String(url);
    const m = s.match(/\\/api\\/([A-Za-z0-9_]+)/);
    if (m) {
      let args = [];
      try { args = JSON.parse((opts && opts.body) || '{}').args || []; } catch (err) { args = []; }
      window.__called.push({ name: m[1], args });
      if (stubs.has(m[1])) {
        // the stubbed settings calls still move the slice the page reads, as the real backend does
        if (window.OT && window.OT.state.slices.setup) {
          const s = window.OT.state.slices.setup;
          if (m[1] === 'setup_set' && s.card) {
            const card = { ...s.card };
            const map = { size: 'size', mode: 'mode', upscaler: 'upscaler', 'GPU.dlss_quality': 'quality',
              'GPU.mip_lod_bias': 'lod', 'GPU.vblank_frequency': 'fps', 'GPU.anisotropic_filtering': 'aniso',
              'GPU.stretch_to_fill': 'stretch', vsync: 'vsync', frame_gen: 'frame_gen', 'General.neo_mode': 'pro',
              'GPU.ignore_flip_rate': 'cutscenes' };
            if (map[args[0]]) card[map[args[0]]] = args[1];
            if ((args[0] === 'GPU.dlss_sharpness' || args[0] === 'GPU.rcas_attenuation') && card.sharp) card.sharp = { ...card.sharp, value: args[1] };
            window.OT.receive({ slices: { setup: { ...s, card } } });
          }
          if (m[1] === 'setup_perf') {
            const perf = { ...(s.perf || {}) };
            if (args[0] === 'view') perf.view = args[1];
            if (args[0] === 'fps') perf.fps = args[1];
            if (args[0] === 'on') perf.on = args[1];
            window.OT.receive({ slices: { setup: { ...s, perf } } });
          }
        }
        let reply = { ok: true };
        if (m[1] === 'setup_find') reply = { type: false };
        if (m[1] === 'rosterupdate_use_file') reply = { type: false };
        if (m[1] === 'prospectupdate_csv' || m[1] === 'prospectupdate_templates') reply = { type: false };
        return new Response(JSON.stringify(reply), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }
    }
    return realFetch(url, opts);
  };
` });
await send('Page.navigate', { url });
await waitFor('!!document.querySelector(".topstrip")', 20000);
await wait(900);
await js(`window.__call = async (...a) => (await import('/js/bridge.js')).call(...a); 1`);
await js(`window.__call('rosters_open', 'RosterCustom0')`);
await waitFor('!!(window.OT && window.OT.state.slices.save && window.OT.state.slices.save.roster)', 15000);
await wait(500);

// page helpers: visible controls by real text or label; no mouse is needed
await js(`(() => {
  window.__norm = (s) => String(s || '').replace(/\\s+/g, ' ').trim();
  window.__visible = (el) => !!el && (el.getClientRects().length > 0 || el.closest('.tab-setup, .tab-patch'));
  window.__tab = (id) => { const b = document.querySelector('.shelflist [role=tab].tab-' + id); if (!b) return false; b.click(); return true; };
  window.__group = async (label) => {
    for (let i = 0; i < 30; i++) {
      const btn = document.querySelector('.pagebar [data-drop="main"] .dd-btn');
      if (!btn) return null;
      const pan = document.querySelector('.pagebar [data-drop="main"] .pan');
      const shown = window.__norm(btn.textContent).toUpperCase().includes(label.toUpperCase());
      if (shown && !pan) return label;
      if (!pan) { btn.click(); await new Promise((r) => setTimeout(r, 40)); continue; }
      const item = [...pan.querySelectorAll('button')].find((x) => window.__norm(x.textContent) === label);
      if (!item) return null;
      item.click(); await new Promise((r) => setTimeout(r, 80));
    }
    const btn = document.querySelector('.pagebar [data-drop="main"] .dd-btn');
    return btn && window.__norm(btn.textContent).toUpperCase().includes(label.toUpperCase()) ? label : null;
  };
  window.__row = (label) => [...document.querySelectorAll('.tab-setup .su-panel .su-rrow')].find((r) =>
    window.__norm(r.querySelector('.su-rl') && r.querySelector('.su-rl').textContent) === label) || null;
  window.__seg = async (rowLabel, optionLabel, scope = '.tab-setup') => {
    const root = document.querySelector(scope);
    if (!root) return null;
    const row = [...root.querySelectorAll('.su-rrow, .gp-choose-part')].find((r) =>
      (window.__norm((r.querySelector('.su-rl, .field-label') || {}).textContent) || '').includes(rowLabel));
    const host = row || root;
    const b = [...host.querySelectorAll('.seg button')].find((x) => window.__norm(x.textContent) === optionLabel && !x.disabled);
    if (b) { b.click(); return window.__norm(b.textContent); }
    // the second look's stepped setting row: click the dark value box until the wanted choice shows
    const first = row && row.querySelector('.su-stepbox');
    if (!first || first.disabled) return null;
    const n = Number(first.getAttribute('data-step') || 0);
    const want = window.__norm(optionLabel);
    const shown = () => {
      const now = row.querySelector('.su-stepbox');
      return window.__norm((now && now.querySelector('.su-stepval') || now || {}).textContent);
    };
    for (let i = 0; i < n; i++) {
      const before = shown();
      row.querySelector('.su-stepbox').click();
      for (let t = 0; t < 12; t++) {
        await new Promise((r) => setTimeout(r, 60));
        const cur = shown();
        if (cur === want) return cur;
        if (cur !== before) break;
      }
    }
    return null;
  };
  window.__sw = (label) => {
    const all = [...document.querySelectorAll('.tab-setup button[role=switch], .tab-patch button[role=switch]')];
    const b = all.find((x) => x.getAttribute('aria-label') === label && !x.disabled && x.getClientRects().length > 0);
    if (!b) return null; b.click(); return label;
  };
  window.__btn = (text, scope = '.tab-setup', exact = true) => {
    const root = document.querySelector(scope); if (!root) return null;
    const all = [...root.querySelectorAll('button')].filter((b) => b.getClientRects().length > 0);
    const b = all.find((x) => exact ? window.__norm(x.textContent) === text || window.__norm(x.getAttribute('aria-label')) === text
      : window.__norm(x.textContent).includes(text) || window.__norm(x.getAttribute('aria-label') || '').includes(text));
    if (!b) return null; b.click(); return window.__norm(b.textContent || b.getAttribute('aria-label'));
  };
  window.__click = (text, scope = '.tab-setup', exact = true) => window.__btn(text, scope, exact);
  window.__openMore = () => { if (!document.querySelector('.ts-more-menu')) { const b = document.querySelector('.pagebar [data-drop="tools"] .dd-btn'); if (!b) return null; b.click(); } return 1; };
  window.__menu = (text, exact = true) => {
    const root = document.querySelector('.ts-more-menu'); if (!root) return null;
    const all = [...root.querySelectorAll('button')].filter((b) => window.__norm(b.textContent || b.getAttribute('aria-label')));
    const b = all.find((x) => exact ? window.__norm(x.textContent) === text || window.__norm(x.getAttribute('aria-label')) === text
      : window.__norm(x.textContent).includes(text) || window.__norm(x.getAttribute('aria-label') || '').includes(text));
    if (!b) return null; b.click(); return window.__norm(b.textContent || b.getAttribute('aria-label'));
  };
  window.__modalBtn = (text, exact = true) => {
    const root = document.querySelector('.modal-back'); if (!root) return null;
    const b = [...root.querySelectorAll('button')].find((x) => exact ? window.__norm(x.textContent) === text : window.__norm(x.textContent).includes(text));
    if (!b) return null; b.click(); return window.__norm(b.textContent);
  };
  window.__words = (sel) => window.__norm((document.querySelector(sel) || {}).innerText || '').split(/\\s+/).filter(Boolean).length;
  window.__last = (name) => window.__called.filter((c) => c.name === name).pop() || null;
  return 'helpers';
})()`);

const setupState = async () => js('window.OT.state.slices.setup');

try {
  await js(`window.__tab('setup')`);
  await waitFor('!!document.querySelector(".tab-setup .su-panel")');
  await wait(300);

  await step('Settings: five groups and words', async () => {
    const labels = await js(`(async () => {
      const btn = document.querySelector('.pagebar [data-drop="main"] .dd-btn');
      if (!btn) return null;
      btn.click(); await new Promise((r) => setTimeout(r, 60));
      const xs = [...document.querySelectorAll('.pagebar [data-drop="main"] .pan button')].map((x) => window.__norm(x.textContent));
      btn.click(); await new Promise((r) => setTimeout(r, 60));
      return xs;
    })()`);
    must(JSON.stringify(labels) === JSON.stringify(['Game', 'Picture', 'Performance', 'Controllers', 'App']), 'group labels: ' + JSON.stringify(labels));
    for (const g of labels) {
      await js(`window.__group(${JSON.stringify(g)})`);
      await wait(180);
      const words = await js(`window.__words('.tab-setup')`);
      must(words <= 146, `${g} has ${words} words, over 146`);
      const closed = await js(`!document.querySelector('.ts-more-menu')`);
      must(closed, `${g}: More should start closed`);
    }
  });

  await step('Settings: Game controls, More, folders, build picker, downloads and windows', async () => {
    await js(`window.__group('Game')`);
    await wait(150);
    await js(`window.__click('Find game...')`);
    await wait(100);
    must((await last('setup_find')) !== null, 'Find game... should call setup_find');
    must(await js(`(() => { const s = document.querySelector('.tab-setup .su-buildpick'); if (!s) return false; s.value = 'hajdeo'; s.dispatchEvent(new Event('change', { bubbles: true })); return true; })()`), 'build picker missing');
    await wait(100);
    let c = await last('setup_build');
    must(c && c.args[0] === 'hajdeo', 'build picker should send setup_build hajdeo: ' + JSON.stringify(c));
    await js(`window.__click('Apply Utah update to all builds')`);
    await wait(100);
    must((await last('setup_utah')) !== null, 'Utah button should call setup_utah');
    // folders: open details, Auto and Open
    await js(`(() => { const d = document.querySelector('.tab-setup .su-folders'); if (!d) return false; d.open = true; return true; })()`);
    await wait(100);
    await js(`(() => { const b = [...document.querySelectorAll('.tab-setup .su-folder button')].find((x) => window.__norm(x.textContent) === 'Auto' && !x.disabled); if (!b) return null; b.click(); return 1; })()`);
    await wait(100);
    must((await last('setup_auto')) !== null, 'Auto folder button should call setup_auto');
    await js(`(() => { const b = [...document.querySelectorAll('.tab-setup .su-folder button')].find((x) => window.__norm(x.textContent) === 'Open' && !x.disabled); if (!b) return null; b.click(); return 1; })()`);
    await wait(100);
    must((await last('open_path')) !== null, 'Open folder should call open_path');
    await js(`window.__click('Check again')`);
    await wait(100);
    must((await last('setup_refresh')) !== null, 'Check again should call setup_refresh');
    // inject data the made-up world lacks: missing download, installed Utah files, a franchise copy
    await js(`(() => {
      const s = window.OT.state.slices.setup;
      window.OT.receive({ slices: { setup: { ...s,
        get: [{ id: 'hajdeo', name: 'Hajdeo', about: 'FSR, 60 FPS', have: false }],
        utah: { ...s.utah, installed: true, installed_tag: '', when: 'today', textures: 2, where: ['Hilals'],
          colours: { ...s.utah.colours, applied: true, when: 'today' }, exe: s.utah.exe },
        franchise: { rows: [{ id: 'fc1', label: 'Franchise 1', when: 'today', size_text: '1 MB' }] },
      } } });
      return 1;
    })()`);
    await wait(180);
    await js(`window.__click('Download Hajdeo')`);
    await wait(100);
    c = await last('setup_download');
    must(c && c.args[0] === 'hajdeo', 'Download Hajdeo should call setup_download hajdeo: ' + JSON.stringify(c));
    // More is the one top-strip menu, closed until pressed; then restore/check
    must(await js(`!document.querySelector('.ts-more-menu')`), 'More should start closed');
    await js(`window.__openMore()`);
    await waitFor('!!document.querySelector(".ts-more-menu")');
    await js(`window.__menu('Check Utah colours')`);
    await wait(100);
    must((await last('setup_utah_check')) !== null, 'Check Utah colours should call setup_utah_check');
    await js(`window.__openMore()`);
    await waitFor('!!document.querySelector(".ts-more-menu")');
    await js(`window.__menu('Restore stock Utah files')`);
    await wait(100);
    must((await last('setup_utah_restore')) !== null, 'Restore stock Utah files should call setup_utah_restore');
    // three emulator windows open
    await js(`window.__click('Game settings')`);
    await waitFor(`!!document.querySelector('.modal-back .emu-tabs')`, 12000);
    must(/Game settings/.test(await js(`document.querySelector('.modal-back .m-head')?.textContent || ''`)), 'Game settings window should open');
    must((await js(`[...document.querySelectorAll('.modal-back .emu-tab')].map((x) => window.__norm(x.textContent))`)).includes('Graphics'), 'Game settings tabs missing');
    await js(`window.__modalBtn('Close')`);
    await waitFor(`!document.querySelector('.modal-back')`);
  });

  await step('Settings: Picture controls and Recommended', async () => {
    await js(`window.__group('Picture')`);
    await wait(180);
    const card = await js(`window.OT.state.slices.setup.card`);
    const rev = card.rev;
    const picked = await js(`window.__seg('Output size', '1080p')`);
    must(picked === '1080p', 'size picker should reach 1080p: ' + JSON.stringify(picked));
    await wait(100);
    let c = await last('setup_set');
    must(c && c.args[0] === 'size' && c.args[1] === '1920x1080' && c.args[2] === rev, 'size: ' + JSON.stringify(c));
    await js(`window.__seg('Display', 'Borderless')`);
    await wait(100);
    c = await last('setup_set');
    must(c && c.args[0] === 'mode' && c.args[1] === 'borderless', 'mode: ' + JSON.stringify(c));
    await js(`window.__sw('V-Sync')`);
    await wait(100);
    c = await last('setup_set');
    must(c && c.args[0] === 'vsync' && c.args[1] === true, 'vsync: ' + JSON.stringify(c));
    await js(`window.__seg('Upscaler', 'FSR')`);
    await wait(100);
    c = await last('setup_set');
    must(c && c.args[0] === 'upscaler' && c.args[1] === 'fsr', 'upscaler: ' + JSON.stringify(c));
    await js(`window.__seg('Textures', 'Standard')`);
    await wait(100);
    c = await last('setup_set');
    must(c && c.args[0] === 'GPU.mip_lod_bias' && c.args[1] === 0, 'lod: ' + JSON.stringify(c));
    await js(`window.__sw('16x filtering')`);
    await wait(100);
    c = await last('setup_set');
    must(c && c.args[0] === 'GPU.anisotropic_filtering' && c.args[1] === false, 'aniso: ' + JSON.stringify(c));
    await js(`window.__sw('Stretch to fill')`);
    await wait(100);
    c = await last('setup_set');
    must(c && c.args[0] === 'GPU.stretch_to_fill' && c.args[1] === true, 'stretch: ' + JSON.stringify(c));
    // a row at its best value says Recommended and has no paragraph below it
    const rec = await js(`window.__norm(document.querySelector('.tab-setup .su-rec')?.textContent || '')`);
    must(rec === 'Recommended', 'a recommended value should show the Recommended chip');
    // inject DLSS quality and sharpness values this made-up card does not carry
    await js(`(() => {
      const s = window.OT.state.slices.setup;
      const card = { ...s.card, rev: 'revtest', upscaler: 'dlss', quality: 1,
        qualities: [{ value: 0, label: 'DLAA' }, { value: 1, label: 'Quality' }, { value: 2, label: 'Balanced' }],
        sharp: { id: 'GPU.dlss_sharpness', value: 500, flip: false, off: false },
        frame_gen: true, frame_gen_why: '', frame_gen_note: '', pro: false,
        lods: s.card.lods };
      window.OT.receive({ slices: { setup: { ...s, card,
        vram: { gc: false, ready: true, games: [], twin: '', rosters: 0 },
        hide_play: { on: true, shown: true },
      } } });
      return 1;
    })()`);
    await wait(180);
    await js(`window.__seg('DLSS quality', 'DLAA')`);
    await wait(100);
    c = await last('setup_set');
    must(c && c.args[0] === 'GPU.dlss_quality' && c.args[1] === 0 && c.args[2] === 'revtest', 'quality: ' + JSON.stringify(c));
    await js(`(() => {
      const row = window.__row('Sharpness');
      const inp = row && row.querySelector('input[type=range]');
      if (!inp) return null;
      inp.focus();
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
      setter.call(inp, '650');
      inp.dispatchEvent(new Event('input', { bubbles: true }));
      return 1;
    })()`);
    await wait(120);
    await js(`(() => {
      const row = window.__row('Sharpness');
      const inp = row && row.querySelector('input[type=range]');
      if (!inp) return null;
      inp.dispatchEvent(new KeyboardEvent('keyup', { key: 'ArrowRight', bubbles: true }));
      inp.dispatchEvent(new FocusEvent('blur', { bubbles: true }));
      return 1;
    })()`);
    await wait(180);
    c = await last('setup_set');
    must(c && c.args[0] === 'GPU.dlss_sharpness' && c.args[1] === 650 && c.args[2] === 'revtest', 'sharpness: ' + JSON.stringify(c));
  });

  await step('Settings: Performance controls', async () => {
    await js(`window.__group('Performance')`);
    await wait(200);
    await js(`window.__seg('Frame rate', '120 FPS')`);
    await wait(100);
    let c = await last('setup_set');
    must(c && c.args[0] === 'GPU.vblank_frequency' && c.args[1] === 120 && c.args[2] === 'revtest', 'fps: ' + JSON.stringify(c));
    await js(`window.__sw('Experimental frame generation')`);
    await wait(100);
    c = await last('setup_set');
    must(c && c.args[0] === 'frame_gen' && c.args[1] === false, 'frame gen off: ' + JSON.stringify(c));
    await js(`window.__seg('Cutscenes and menus', 'Steady 30, as on the console')`);
    await wait(100);
    c = await last('setup_set');
    must(c && c.args[0] === 'GPU.ignore_flip_rate' && c.args[1] === false, 'cutscenes: ' + JSON.stringify(c));
    await js(`window.__sw('PS4 Pro mode')`);
    await wait(100);
    c = await last('setup_set');
    must(c && c.args[0] === 'General.neo_mode' && c.args[1] === true, 'pro: ' + JSON.stringify(c));
    await js(`window.__sw('Memory fix')`);
    await wait(100);
    c = await last('setup_vram_gc');
    must(c && c.args[0] === true, 'memory fix: ' + JSON.stringify(c));
    await js(`window.__seg('At the start', 'Compact', '.tab-setup')`);
    await wait(100);
    c = await last('setup_perf');
    must(c && c.args[0] === 'view' && c.args[1] === 'compact', 'overlay view: ' + JSON.stringify(c));
    await js(`window.__sw('Show FPS')`);
    await wait(100);
    c = await last('setup_perf');
    must(c && c.args[0] === 'fps' && c.args[1] === false, 'show fps: ' + JSON.stringify(c));
    await js(`window.__sw('Overlay')`);
    await wait(100);
    c = await last('setup_perf');
    must(c && c.args[0] === 'on' && c.args[1] === false, 'overlay on: ' + JSON.stringify(c));
  });

  await step('Settings: Controllers, battery colours and the Controllers/Keyboard windows', async () => {
    await js(`window.__group('Controllers')`);
    await wait(250);
    await waitFor(`!!document.querySelector('.tab-setup .su-padline')`, 6000);
    await js(`window.__click('Controllers…', '.tab-setup .su-padbuttons')`);
    await waitFor(`!!document.querySelector('.modal-back .emu-map')`, 12000);
    must(/Controllers/.test(await js(`document.querySelector('.modal-back .m-head')?.textContent || ''`)), 'Controllers window should open');
    await js(`window.__modalBtn('Close')`);
    await waitFor(`!document.querySelector('.modal-back')`);
    await js(`window.__click('Keyboard…', '.tab-setup .su-padbuttons')`);
    await waitFor(`!!document.querySelector('.modal-back .emu-keys')`, 12000);
    must(/Keyboard/.test(await js(`document.querySelector('.modal-back .m-head')?.textContent || ''`)), 'Keyboard window should open');
    await js(`window.__modalBtn('Close')`);
    await waitFor(`!document.querySelector('.modal-back')`);
    // battery colours live in the one More menu
    must(await js(`!document.querySelector('.ts-more-menu')`), 'More should start closed');
    await js(`window.__openMore()`);
    await waitFor('!!document.querySelector(".ts-more-menu")');
    await js(`window.__menu('Battery colours...')`);
    await waitFor(`!!document.querySelector('.modal-back .su-padpick input[type=color]')`, 6000);
    await js(`(() => {
      const inp = document.querySelector('.modal-back .su-padpick input[type=color]');
      if (!inp) return null;
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
      setter.call(inp, '#112233');
      inp.dispatchEvent(new Event('input', { bubbles: true }));
      inp.dispatchEvent(new Event('change', { bubbles: true }));
      return 1;
    })()`);
    await wait(500);
    let all = await calls('setup_pad_colour');
    must(all.some((x) => x.args[1] === '#112233'), 'battery colour input should call setup_pad_colour #112233: ' + JSON.stringify(all));
    await js(`window.__modalBtn('Reset')`);
    await wait(200);
    all = await calls('setup_pad_colour');
    must(all.some((x) => x.args[1] === ''), 'Reset should clear the battery colours: ' + JSON.stringify(all));
    await js(`window.__modalBtn('Close')`);
    await waitFor(`!document.querySelector('.modal-back')`);
  });

  await step('Settings: App group, roster row, More open/copy, Hide Overtime', async () => {
    await js(`window.__group('App')`);
    await wait(180);
    await js(`window.__sw('Hide Overtime')`);
    await wait(100);
    let c = await last('setup_hide_play');
    must(c && c.args[0] === false, 'Hide Overtime should call setup_hide_play false: ' + JSON.stringify(c));
    await js(`(() => { const row = document.querySelector('.tab-setup .su-row:not(.sel)'); if (!row) return null; row.click(); return 1; })()`);
    await waitFor(`!!document.querySelector('.tab-setup .su-row.sel')`, 6000);
    c = await last('rosters_open');
    must(c && typeof c.args[0] === 'string' && c.args[0], 'a roster row should call rosters_open: ' + JSON.stringify(c));
    await wait(500);
    must(await js(`!document.querySelector('.ts-more-menu')`), 'More should start closed');
    await js(`window.__openMore()`);
    await waitFor('!!document.querySelector(".ts-more-menu")');
    await js(`window.__menu('Open roster folder')`);
    await wait(100);
    c = await last('open_path');
    must(c && c.args[0], 'Open roster folder should call open_path with the folder: ' + JSON.stringify(c));
    await js(`(() => {
      const s = window.OT.state.slices.setup;
      window.OT.receive({ slices: { setup: { ...s, franchise: { rows: [{ id: 'fc1', label: 'Franchise 1', when: 'today', size_text: '1 MB' }] } } } });
      return 1;
    })()`);
    await wait(180);
    await js(`window.__openMore()`);
    await waitFor('!!document.querySelector(".ts-more-menu")');
    await js(`window.__menu('Put back Franchise 1')`);
    await wait(100);
    c = await last('setup_franchise_put');
    must(c && c.args[0] === 'fc1', 'Put back should call setup_franchise_put fc1: ' + JSON.stringify(c));
    await js(`window.__openMore()`);
    await waitFor('!!document.querySelector(".ts-more-menu")');
    await js(`window.__menu('Copy roster...')`);
    await waitFor(`!!document.querySelector('.modal-back')`, 6000);
    await waitFor(`!!document.querySelector('.modal-back .m-head')`, 6000);
    must(/Copy to another build/.test(await js(`document.querySelector('.modal-back .m-head')?.textContent || ''`)), 'Copy window should open');
    await js(`window.__modalBtn('Cancel')`);
    await waitFor(`!document.querySelector('.modal-back')`);
  });

  await step('Patch: words, closed Choose/More, one Update and combined Apply', async () => {
    await js(`window.__tab('patch')`);
    await waitFor('!!document.querySelector(".tab-patch .gp-patch")');
    await wait(300);
    const words = await js(`window.__words('.tab-patch')`);
    must(words <= 224, `Patch has ${words} words, over 224`);
    must(await js(`!document.querySelector('.tab-patch .gp-choose-body')`), 'Choose what should start closed');
    must(await js(`!document.querySelector('.ts-more-menu')`), 'More should start closed');
    must(await js(`window.__norm(document.querySelector('.tab-patch .gp-patch').textContent) === 'Update'`), 'first primary button should be Update');
    await js(`window.__called = []; 1`);
    await js(`window.__click('Update', '.tab-patch')`);
    await wait(150);
    let c = await last('rosterupdate_check');
    must(c && JSON.stringify(c.args) === JSON.stringify(['all']), 'Update should call rosterupdate_check all: ' + JSON.stringify(c));
    // draw one combined plan with a club, a prospect and a rating row
    await js(`(() => {
      const s = window.OT.state.slices.rosterupdate;
      const plan = { total: 2, when: 'today', old: false,
        clubs: [{ code: 'ANA', name: 'Anaheim Ducks', on: 1, total: 1, text: '1 move' }],
        counts: [{ key: 'moves', n: 1, title: 'Moves' }],
        conflicts: [{ key: 'c1', name: 'Made-up Player', team: 'ANA', text: 'Changed by you', reason: 'NHL says otherwise', on: false }],
        notes: [], sources: [], rating_counts: { total: 700, modeled: 400, nhl: 300, ahl: 100, outside: 300,
          changed: 2, high: 1, medium: 1, low: 0, skipped: 0 } };
      const together = { chosen: 1, changes: [{ key: 'p1', action: 'add', name: 'Made-up Prospect', position: 'C', team: 'ANA', text: 'New prospect' }], skipped: [], classes: [{ year: 2009, game_year: 2009, add: 1, update: 0, same: 2, skip: 0 }], warnings: ['Drafted players are with the club that drafted them, even if they were traded since. Check again later.'] };
      window.OT.receive({ slices: { rosterupdate: { ...s, plan, together, chosen: 2, chosen_all: 3,
        state: { tone: 'good', text: '1 roster change, 1 prospect ready.' } } } });
      return 1;
    })()`);
    await wait(250);
    must(await js(`window.__norm(document.querySelector('.tab-patch .gp-patch').textContent) === 'Apply 3 changes'`), 'the one button should become Apply 3 changes');
    must(await js(`/Made-up Prospect/.test(document.querySelector('.tab-patch .gp-changes')?.innerText || '')`), 'one combined list should show the prospect');
    must(await js(`/Drafted players are with the club/.test(document.querySelector('.tab-patch .gp-changes')?.textContent || '')`), 'one combined list should show the prospect warning');
    must(await js(`/2009 draft/.test(document.querySelector('.tab-patch .gp-changes')?.textContent || '')`), 'one combined list should show the prospect draft classes');
    must(await js(`!document.querySelector('.tab-patch .gp-choose-body') && !document.querySelector('.ts-more-menu')`), 'the lists should not open Choose/More');
    await js(`window.__click('Apply 3 changes', '.tab-patch')`);
    await wait(150);
    c = await last('rosterupdate_apply');
    must(c && JSON.stringify(c.args) === JSON.stringify(['all']), 'Apply should call rosterupdate_apply all: ' + JSON.stringify(c));
    const order = await js(`window.__called.map((x) => x.name).filter((x) => x === 'rosterupdate_check' || x === 'rosterupdate_apply')`);
    must(JSON.stringify(order) === JSON.stringify(['rosterupdate_check', 'rosterupdate_apply']), 'combined calls in order: ' + JSON.stringify(order));
  });

  await step('Patch: each part alone and More', async () => {
    await js(`window.__called = []; 1`);
    await js(`window.__click('Choose what', '.tab-patch')`);
    await waitFor('!!document.querySelector(".tab-patch .gp-choose-body")');
    await js(`window.__click('Check again', '.tab-patch .gp-choose-body')`);
    await wait(100);
    let c = await last('rosterupdate_check');
    must(c && JSON.stringify(c.args) === JSON.stringify([]), 'standalone roster Check should send no all: ' + JSON.stringify(c));
    await js(`window.__click('Apply 2 roster changes', '.tab-patch .gp-choose-body')`);
    await wait(100);
    c = await last('rosterupdate_apply');
    must(c && JSON.stringify(c.args) === JSON.stringify([]), 'standalone roster Apply should send no all: ' + JSON.stringify(c));
    // prospects alone
    await js(`(() => {
      const s = window.OT.state.slices.prospectupdate;
      window.OT.receive({ slices: { prospectupdate: { ...s, enabled: true, checked: false,
        counts: { add: 0, update: 0, same: 0, skip: 0 }, changes: [], skipped: [], classes: [],
        can: { check: true, apply: false, undo: false, cancel: false } } } });
      return 1;
    })()`);
    await wait(150);
    await js(`window.__click('Check prospects', '.tab-patch .gp-prospects')`);
    await wait(100);
    c = await last('prospectupdate_check');
    must(c && JSON.stringify(c.args) === JSON.stringify([]), 'standalone Check prospects should call prospectupdate_check: ' + JSON.stringify(c));
    await js(`(() => {
      const s = window.OT.state.slices.prospectupdate;
      window.OT.receive({ slices: { prospectupdate: { ...s, checked: true,
        counts: { add: 1, update: 0, same: 2, skip: 0 },
        changes: [{ key: 'p1', action: 'add', name: 'Made-up Prospect', position: 'C', team: 'ANA', text: 'New prospect' }],
        classes: [{ year: 2009, game_year: 2009, add: 1, update: 0, same: 2, skip: 0 }],
        can: { check: true, apply: true, undo: false, cancel: false } } } });
      return 1;
    })()`);
    await wait(150);
    must(await js(`/2009 draft/.test(document.querySelector('.tab-patch .gp-prospects')?.textContent || '')`), 'the prospects chooser should show the draft classes');
    await js(`window.__click('Apply 1 change', '.tab-patch .gp-prospects')`);
    await wait(100);
    c = await last('prospectupdate_apply');
    must(c && JSON.stringify(c.args) === JSON.stringify([]), 'standalone Apply prospects should call prospectupdate_apply: ' + JSON.stringify(c));
    // Ages alone
    await js(`(() => {
      const s = window.OT.state.slices.ages;
      window.OT.receive({ slices: { ages: { ...s, can: { check: true, apply: true, back: true } } } });
      return 1;
    })()`);
    await wait(150);
    await js(`window.__click('Check ages', '.tab-patch .gp-ages')`);
    await wait(100);
    must((await last('ages_check')) !== null, 'Check ages should call ages_check');
    await js(`window.__click('Apply...', '.tab-patch .gp-ages')`);
    await wait(100);
    must((await last('ages_apply')) !== null, 'Apply ages should call ages_apply');
    await js(`window.__click('Back to real birth dates', '.tab-patch .gp-ages')`);
    await wait(100);
    must((await last('ages_back')) !== null, 'Back to real birth dates should call ages_back');
    // More: update files, ratings model window, conflicts, builds and auto-check
    await js(`(() => {
      const s = window.OT.state.slices.rosterupdate;
      const p = window.OT.state.slices.patch;
      window.OT.receive({ slices: {
        rosterupdate: { ...s, can_undo: true },
        patch: { ...p, auto: false, builds: p.builds.map((b, i) => i === 0 ? { ...b, notes: true, rollback: { version: '1.0.1' }, can_update: true, newest: '1.0.3' } : b) },
      } });
      return 1;
    })()`);
    await wait(150);
    await js(`window.__openMore()`);
    await waitFor('!!document.querySelector(".ts-more-menu")');
    const moreText = await js(`document.querySelector('.ts-more-menu').innerText`);
    must(/Ratings Model/i.test(moreText) && /Changed by you/i.test(moreText) && /Game builds/i.test(moreText), 'More should hold Ratings Model, conflicts and build extras');
    await js(`window.__menu('Save this update as a file')`);
    await wait(100);
    must((await last('rosterupdate_save_file')) !== null, 'Save update file should call rosterupdate_save_file');
    await js(`window.__openMore()`);
    await waitFor('!!document.querySelector(".ts-more-menu")');
    await js(`window.__menu('Use an update file')`);
    await wait(100);
    must((await last('rosterupdate_use_file')) !== null, 'Use update file should call rosterupdate_use_file');
    await js(`window.__openMore()`);
    await waitFor('!!document.querySelector(".ts-more-menu")');
    await js(`window.__menu('Undo the update')`);
    await wait(100);
    must((await last('rosterupdate_undo')) !== null, 'Undo update should call rosterupdate_undo');
    await js(`window.__openMore()`);
    await waitFor('!!document.querySelector(".ts-more-menu")');
    await js(`window.__menu("See every NHL/AHL player's old and new overall")`);
    await wait(100);
    must((await last('rosterupdate_ratings')) !== null, 'See every overall should call rosterupdate_ratings');
    await js(`window.__openMore()`);
    await waitFor('!!document.querySelector(".ts-more-menu")');
    await js(`window.__menu('Changed by you', false)`);
    await waitFor('!!document.querySelector(".modal-back")', 6000);
    await js(`(() => { const b = [...document.querySelectorAll('.modal-back [role=checkbox]')].find((x) => window.__norm(x.textContent).includes('Change it')); if (!b) return null; b.click(); return 1; })()`);
    await wait(100);
    must((await last('rosterupdate_take')) !== null, 'Change it should call rosterupdate_take');
    await js(`window.__modalBtn('Close')`);
    await waitFor(`!document.querySelector('.modal-back')`);
    await js(`window.__openMore()`);
    await waitFor('!!document.querySelector(".ts-more-menu")');
    await js(`window.__menu('Versions for Hilals...')`);
    await wait(100);
    must((await last('patch_versions')) !== null, 'Versions should call patch_versions');
    await js(`window.__openMore()`);
    await waitFor('!!document.querySelector(".ts-more-menu")');
    await js(`window.__menu('What is new in Hilals')`);
    await wait(100);
    must((await last('patch_notes')) !== null, 'What is new should call patch_notes');
    await js(`window.__openMore()`);
    await waitFor('!!document.querySelector(".ts-more-menu")');
    await js(`window.__menu('Roll back Hilals to 1.0.1')`);
    await wait(100);
    must((await last('patch_rollback')) !== null, 'Roll back should call patch_rollback');
    await js(`window.__openMore()`);
    await waitFor('!!document.querySelector(".ts-more-menu")');
    await js(`window.__menu('Check once a day')`);
    await wait(100);
    must((await last('patch_auto')) !== null, 'Auto-check switch should call patch_auto');
  });

  must(bad === 0, `${bad} page or console problem(s)`);
  console.log('SETUP PATCH OK');
} catch (err) {
  console.log('FAILED:', err.message);
  process.exitCode = 1;
} finally {
  ws.close();
}
