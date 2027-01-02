// Drives the team pages (Roster, Lines, Strategy, Franchise) in headless Edge against the made-up app of
// tools/screenshot_app.py. Run by test_team_workspace.py. argv: <debug port> <app url>.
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
async function waitFor(expr, ms = 10000) {
  const end = Date.now() + ms;
  while (Date.now() < end) { if (await js(expr)) return true; await wait(100); }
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
  'roster_typed', 'roster_apply', 'roster_undo', 'roster_pick', 'roster_utah_colours', 'roster_photos',
  'sheets_export', 'sheets_import', 'sheets_import_path', 'sheets_close', 'sheets_apply',
  'save', 'edits_undo', 'edits_redo', 'edits_undo_to',
  'lines_set', 'lines_apply', 'lines_undo', 'lines_letter', 'lines_deal', 'lines_repair', 'lines_fill',
  'strategy_set', 'strategy_apply', 'strategy_undo', 'strategy_hidden',
  'franchise_export', 'franchise_pick_club', 'franchise_rows', 'franchise_change', 'franchise_save_copy', 'franchise_drop_change',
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
        let reply = { ok: true };
        if (m[1] === 'sheets_import') reply = { type: false };
        if (m[1] === 'franchise_pick_club') {
          const num = Number(args[0]);
          const fr = window.__fr;
          const railNow = window.OT && window.OT.state.slices.rail;
          const hasRail = !!(railNow && (railNow.rows || []).some((r) => r.id === num));
          if (fr && (fr.clubs || []).some((c) => c.number === num)) {
            window.__fr = { ...fr, club: num, query: '' };
            const slices = { franchise: window.__fr };
            if (hasRail && railNow) slices.rail = { ...railNow, team: num, rows: railNow.rows.map((r) => ({ ...r, sel: r.id === num })) };
            if (window.OT) window.OT.receive({ slices });
          }
          return new Response(JSON.stringify({ ok: true }), { status: 200, headers: { 'Content-Type': 'application/json' } });
        }
        if (m[1] === 'franchise_rows') reply = { key: 'fake', rows: [{ i: 0, name: 'Beta Two', last: 'Two', first: 'Beta',
          club: { name: 'Fake Club 0', how: 'sure' }, draft: { how: 'sure', year: 2019, round: 2, pick: 40, club: 'Fake Club 0' },
          age: { value: 24, how: 'sure' }, overall: { value: 77, how: 'sure' }, amount: { value: 2500000, how: 'sure' },
          years: { value: 2, how: 'sure' }, rights: { name: 'Fake Club 0', how: 'sure' } }] };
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

await js(`(() => {
  window.__norm = (s) => String(s || '').replace(/\\s+/g, ' ').trim();
  window.__tab = (id) => { const b = document.querySelector('.shelflist [role=tab].tab-' + id); if (!b) return false; b.click(); return true; };
  window.__set = (el, v) => { const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
    set.call(el, v); el.dispatchEvent(new Event('input', { bubbles: true })); return el.value; };
  window.__last = (name) => window.__called.filter((c) => c.name === name).pop() || null;
  window.__openMore = () => { if (!document.querySelector('.ts-more-menu')) { const b = document.querySelector('.pagebar [data-drop="tools"] .dd-btn'); if (!b) return null; b.click(); } return 1; };
  window.__closeMore = () => { if (document.querySelector('.ts-more-menu')) { document.querySelector('.pagebar [data-drop="tools"] .dd-btn').click(); } return 1; };
  window.__menuLabels = () => [...document.querySelectorAll('.ts-more-menu .ts-more-item, .ts-more-menu .pan-switch > span:first-child')]
    .filter((x) => x.getClientRects().length > 0).map((x) => window.__norm(x.textContent));
  window.__menu = (text) => {
    const root = document.querySelector('.ts-more-menu'); if (!root) return null;
    const b = [...root.querySelectorAll('button.ts-more-item, .pan-switch button, button')]
      .find((x) => window.__norm(x.textContent) === text || window.__norm(x.getAttribute('aria-label')) === text);
    if (!b) return null; b.click(); return window.__norm(b.textContent || b.getAttribute('aria-label'));
  };
  window.__modalBtn = (text) => {
    const root = document.querySelector('.modal-back'); if (!root) return null;
    const b = [...root.querySelectorAll('button')].find((x) => window.__norm(x.textContent) === text);
    if (!b) return null; b.click(); return window.__norm(b.textContent);
  };
  window.__overflow = () => {
    const stage = document.querySelector('.stage'); const pane = document.querySelector('.tpane:not([hidden])');
    const card = pane && pane.querySelector('.card');
    return { win: window.innerWidth, doc: document.documentElement.scrollWidth,
      stage: stage ? [stage.scrollWidth, stage.clientWidth] : null,
      pane: pane ? [pane.scrollWidth, pane.clientWidth] : null,
      card: card ? [card.scrollWidth, card.clientWidth] : null };
  };
  return 'helpers';
})()`);

try {
  await step('Roster: three parts, folds, common fields first', async () => {
    await js(`window.__tab('roster')`);
    await waitFor('!!document.querySelector(".tab-roster .ro-card .ro-edit")');
    must(await js(`!document.querySelector('.tab-roster .ro-card input')`), 'the card opens with no boxes');
    await js(`document.querySelector('.tab-roster .ro-edit').click()`);
    await waitFor('!!document.querySelector(".tab-roster .ro-card .ro-common")');
    await wait(400);
    const info = await js(`(() => {
      const root = document.querySelector('.tab-roster');
      const common = root.querySelector('.ro-common');
      const keys = [...common.querySelectorAll('input, select, button.ro-choice')].map((x) => x.matches('button.ro-choice') ? x.querySelector('.ro-lab')?.textContent.trim() : (x.getAttribute('data-k') || x.closest('.ro-row')?.querySelector('.ro-lab')?.textContent.trim()));
      const folds = root.querySelectorAll('.ro-fold').length;
      const closed = [...root.querySelectorAll('.ro-fold')].every((d) => !d.open && d.querySelector('summary'));
      const card = root.querySelector('.ro-card').getBoundingClientRect();
      const list = root.querySelector('.ro-players').getBoundingClientRect();
      return { keys, folds, closed, order: card.left > list.left };
    })()`);
    must(info.folds >= 4, 'card should have folds: ' + JSON.stringify(info));
    must(info.closed, 'folds should start closed');
    must(info.keys.includes('first') && info.keys.includes('last') && info.keys.includes('number') && info.keys.includes('Position'), 'common fields first: ' + JSON.stringify(info.keys));
    must(info.order, 'card is to the right of the list');
    // opening a fold still shows and sends the fields inside
    await js(`(() => { const d = [...document.querySelectorAll('.tab-roster .ro-fold')][0]; d.querySelector('summary').click(); return d.open; })()`);
    await wait(150);
    must(await js(`(() => { const d = [...document.querySelectorAll('.tab-roster .ro-fold')][0]; return d.open && !!d.querySelector('input, select'); })()`), 'fold opens with its inputs');
    await js(`(() => { const d = [...document.querySelectorAll('.tab-roster .ro-fold')][0]; d.querySelector('summary').click(); return 1; })()`);
  });

  await step('Roster: New player stays on the page; the rare tools live only behind More', async () => {
    must(await js(`(() => { const b = document.querySelector('.tab-roster .ro-new-btn'); if (!b) return false; const r = b.getBoundingClientRect(); return r.width > 0 && r.height > 0 && window.__norm(b.textContent) === 'New player...'; })()`), 'New player stays visible on Roster');
    must(await js(`!document.querySelector('.tab-roster .ro-check-btn, .tab-roster .ro-utah-btn, .tab-roster .ro-sheet-btn')`), 'rare tools should not be inside the page');
    must(await js(`(() => { const b = document.querySelector('.tab-roster .ro-photos-btn'); const r = b && b.getBoundingClientRect(); if (!b || b.disabled || window.__norm(b.textContent) !== 'Scan photos'
      || r.width < 40 || r.right > document.querySelector('.tab-roster .ro-players').getBoundingClientRect().right + 1) return false; b.click(); return true; })()`), 'Scan photos is on Roster and fits');
    await wait(120);
    must((await last('roster_photos')) !== null, 'Scan photos should call roster_photos');
    await js(`window.__openMore()`);
    await wait(150);
    const labels = await js(`window.__menuLabels()`);
    must(!labels.includes('New player...'), 'New player is not hidden in More: ' + JSON.stringify(labels));
    for (const want of ['Check roster...', 'Utah colours', 'Export to spreadsheet', 'Import spreadsheet']) {
      must(labels.includes(want), 'More misses ' + want + ': ' + JSON.stringify(labels));
    }
    await js(`window.__menu('Utah colours')`);
    await wait(120);
    must((await last('roster_utah_colours')) !== null, 'Utah colours should call roster_utah_colours');
    await js(`window.__openMore()`); await wait(100);
    await js(`window.__menu('Export to spreadsheet')`); await wait(120);
    must((await last('sheets_export')) !== null, 'Export to spreadsheet should call sheets_export');
    await js(`window.__closeMore()`); await wait(80);
  });

  await step('Roster: typing keeps every letter, flushes on tab change, and the quiet bar shows it', async () => {
    const input = '.tab-roster .ro-common input.field';
    await js(`(() => { const el = document.querySelector(${JSON.stringify(input)}); el.focus(); return 1; })()`);
    await js(`(() => { const el = document.querySelector(${JSON.stringify(input)}); for (const t of ['P','a','v','e','l',' ','X']) el.dispatchEvent(new Event('input', { bubbles: true })); window.__set(el, 'Pavel X'); return el.value; })()`);
    must(await js(`document.querySelector(${JSON.stringify(input)}).value`) === 'Pavel X', 'typed text stays');
    await wait(350);
    let c = await last('roster_typed');
    must(c && c.args[1] && Object.values(c.args[1]).includes('Pavel X'), 'roster_typed carries the typed name: ' + JSON.stringify(c));
    must((await js(`window.__norm(document.querySelector('.savebar .sb-state')?.textContent)`)) === '1 not saved yet', 'quiet bar counts the card draft');
    const buttons = await js(`(() => { const bar = document.querySelector('.savebar'); return { save: bar.querySelector('.go')?.disabled, undo: bar.querySelector('.sb-undo')?.disabled }; })()`);
    must(buttons.save === false && buttons.undo === false, 'a card draft makes the bar Save and Undo work: ' + JSON.stringify(buttons));
    await js(`document.querySelector('.savebar .go').click()`);
    await wait(120);
    const saved = await last('save');
    must(saved && saved.args[0] && saved.args[0].values && saved.args[0].values.first === 'Pavel X', 'the bar Save sends the card draft: ' + JSON.stringify(saved));
    await js(`document.querySelector('.savebar .sb-undo').click()`);
    await wait(150);
    const undone = await last('roster_undo');
    must(undone && undone.args[1] === 'typed', 'the bar Undo drops the typed draft: ' + JSON.stringify(undone));
    // clearing it back to the card value returns the bar to saved
    await js(`(() => { const el = document.querySelector(${JSON.stringify(input)}); window.__set(el, 'Pavel'); return 1; })()`);
    await wait(50);
    // type once more and leave the tab at once: the values must be sent before the 250 ms timer
    await js(`(() => { const el = document.querySelector(${JSON.stringify(input)}); window.__set(el, 'Pavel Y'); return 1; })()`);
    await js(`window.__tab('lines')`);
    await wait(50);
    const flushed = await js(`window.__called.filter((c) => c.name === 'roster_typed').map((c) => JSON.stringify(c.args)).join('|')`);
    must(flushed.includes('Pavel Y'), 'leaving the page must flush the typed card at once: ' + flushed);
    await js(`window.__tab('roster')`); await wait(500);
  });

  await step('Roster: search keeps the last text typed fast', async () => {
    await js(`(() => { const el = document.querySelector('.tab-roster .ro-search'); el.focus(); return 1; })()`);
    await js(`(() => { const el = document.querySelector('.tab-roster .ro-search'); let v = ''; for (const ch of 'Vance') { v += ch; window.__set(el, v); } return el.value; })()`);
    must(await js(`document.querySelector('.tab-roster .ro-search').value`) === 'Vance', 'search keeps the last letter');
    await wait(300);
    let c = await last('roster_search');
    must(c && c.args[0] === 'Vance', 'last search query is the whole word: ' + JSON.stringify(c));
    await js(`(() => { const el = document.querySelector('.tab-roster .ro-search'); window.__set(el, ''); return 1; })()`);
    await wait(250);
  });

  await step('Quiet change bar: My edits holds the save mode and name; Save and Undo are present', async () => {
    const bar = await js(`(() => { const b = document.querySelector('.savebar'); return b ? window.__norm(b.textContent) : ''; })()`);
    must(/Everything saved|not saved yet/.test(bar), 'quiet bar state: ' + bar);
    must(await js(`!!document.querySelector('.savebar .sb-undo')`), 'Undo in the quiet bar');
    await js(`document.querySelector('.savebar .sb-edits').click()`);
    await wait(250);
    must(await js(`!!document.querySelector('.modal-back .edits-save-mode .seg')`), 'My edits holds Save as');
    await js(`window.__modalBtn('Close')`);
    await wait(150);
  });

  await step('Lines: units, players on the right, More actions, dropped notes', async () => {
    await js(`window.__tab('lines')`);
    await waitFor('!!document.querySelector(".tab-lines .ln-slot")');
    await wait(350);
    must(await js(`!!document.querySelector('.tab-lines .ln-main .ln-unit') && !!document.querySelector('.tab-lines .ln-main .ln-side')`), 'lines middle units + right players');
    must(await js(`!document.querySelector('.tab-lines .ln-hint') && !document.querySelector('.tab-lines .ln-foot-note')`), 'dropped notes are gone');
    await js(`document.querySelector('.tab-lines .ln-slot').click()`);
    await waitFor(`!!document.querySelector('.tab-lines .ln-row:not(:disabled)')`);
    await wait(150);
    await js(`document.querySelector('.tab-lines .ln-list .ln-row:not(:disabled)').click()`);
    await wait(220);
    must((await last('lines_set')) !== null, 'clicking a player should call lines_set');
    await js(`window.__openMore()`); await wait(150);
    const labels = await js(`window.__menuLabels()`);
    must(labels.includes('Fill from Daily Faceoff') && labels.some((x) => x.startsWith('Deal ')), 'Lines More: ' + JSON.stringify(labels));
    await js(`window.__menu('Fill from Daily Faceoff')`); await wait(150);
    must((await last('lines_fill')) !== null, 'Fill calls lines_fill');
    must(await js(`!!document.querySelector('.tab-lines .ln-foot .btn.primary')`), 'Apply is still the primary');
  });

  await step('Strategy: sections and More switch; no footer note', async () => {
    await js(`window.__tab('strategy')`);
    await waitFor('!!document.querySelector(".tab-strategy .st-grid .st-sec")');
    await wait(350);
    must(await js(`!document.querySelector('.tab-strategy .st-foot-note') && !document.querySelector('.tab-strategy .st-hidden-box')`), 'dropped note and inline switch are gone');
    await js(`window.__openMore()`); await wait(150);
    const labels = await js(`window.__menuLabels()`);
    must(labels.some((x) => x.includes('hidden values')), 'Strategy More has the hidden switch: ' + JSON.stringify(labels));
    await js(`(() => { const b = document.querySelector('.ts-more-menu .pan-switch button[role=switch]'); if (!b) return null; b.click(); return 1; })()`);
    await wait(200);
    must((await last('strategy_hidden')) !== null, 'switch calls strategy_hidden');
    await js(`window.__closeMore()`);
  });

  await step('Franchise: rail stays, table shows, Export CSV behind More', async () => {
    await js(`window.__tab('roster')`);
    await waitFor('!!document.querySelector(".pagebar .sub")');
    await js(`(() => { const b = document.querySelector('.pagebar .sub button[data-sub="franchise"]'); b.click(); return 1; })()`);
    await wait(500);
    await js(`(() => {
      window.__fr = { view: 'franchise', savedata: 'fake', saves: [{ slot: 'BeAGM7', label: 'BeAGM7 · 14 Nov 2023' }],
        loaded: true, slot: 'BeAGM7', clubs: [{ number: 1, name: 'Anaheim Ducks' }, { number: 2, name: 'Winnipeg Jets' },
          { number: 3, name: 'Boston Bruins' }, { number: 4, name: 'Montreal Canadiens' }, { number: 5, name: 'Seattle Kraken' },
          { number: 99, name: 'Nowhere Club' }], club: 1, scope: 'club', query: '',
        rows_key: 'fake1', count: 1, changes: [], busy: false, saving: false, warning: '', problem: '', saved_slot: '' };
      window.OT.receive({ slices: { franchise: window.__fr } });
    })()`);
    await waitFor('!!document.querySelector(".tab-roster .fr-page .fr-list .tbl-row")');
    await wait(500);
    must(await js(`(() => { const r = document.querySelector('.teamstage .rail'); return !!r && r.getClientRects().length > 0; })()`), 'rail stays visible in Franchise');
    must(await js(`!document.querySelector('.tab-roster .fr-export')`), 'Export CSV is not inline');
    await js(`window.__openMore()`); await wait(150);
    const labels = await js(`window.__menuLabels()`);
    must(labels.includes('Export CSV...'), 'Franchise More has Export CSV: ' + JSON.stringify(labels));
    await js(`window.__menu('Export CSV...')`); await wait(150);
    must((await last('franchise_export')) !== null, 'Export CSV calls franchise_export');
    await js(`window.__closeMore()`); await wait(100);
    // Club select works, moves the rail, and an unmatched club does not snap back
    await js(`window.__called.length = 0`);
    await js(`(() => { const el = document.querySelector('.tab-roster .fr-club-pick select'); const set = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set; set.call(el, '2'); el.dispatchEvent(new Event('change', { bubbles: true })); return 1; })()`);
    await wait(500);
    let f2 = await js(`(() => ({ club: window.OT.state.slices.franchise.club, rail: window.OT.state.slices.rail.team, sel: document.querySelector('.tab-roster .fr-club-pick select')?.value, calls: window.__called.filter((c) => c.name === 'franchise_pick_club').map((c) => Number(c.args[0])) }))()`);
    must(f2.club === 2 && f2.rail === 2 && f2.sel === '2' && f2.calls.length >= 1 && f2.calls.every((x) => x === 2), 'Club select moves the rail and sticks: ' + JSON.stringify(f2));
    await js(`window.__called.length = 0`);
    await js(`(() => { const el = document.querySelector('.tab-roster .fr-club-pick select'); const set = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, 'value').set; set.call(el, '99'); el.dispatchEvent(new Event('change', { bubbles: true })); return 1; })()`);
    await wait(500);
    let f99 = await js(`(() => ({ club: window.OT.state.slices.franchise.club, rail: window.OT.state.slices.rail.team, sel: document.querySelector('.tab-roster .fr-club-pick select')?.value, calls: window.__called.filter((c) => c.name === 'franchise_pick_club').map((c) => Number(c.args[0])) }))()`);
    must(f99.club === 99 && f99.sel === '99' && f99.rail === 2 && f99.calls.length >= 1 && !f99.calls.includes(1), 'an unmatched club stays put without snapping back: ' + JSON.stringify(f99));
    await js(`window.__called.length = 0`);
    await js(`(() => { const b = [...document.querySelectorAll('.teamstage .rail .rteam')].find((x) => window.__norm(x.textContent).includes('Boston')); if (b) b.click(); return b ? 1 : 0; })()`);
    await wait(600);
    let f3 = await js(`(() => ({ club: window.OT.state.slices.franchise.club, rail: window.OT.state.slices.rail.team, sel: document.querySelector('.tab-roster .fr-club-pick select')?.value, calls: window.__called.filter((c) => c.name === 'franchise_pick_club').map((c) => Number(c.args[0])) }))()`);
    must(f3.club === 3 && f3.rail === 3 && f3.sel === '3' && f3.calls.includes(3), 'the rail pick follows into Franchise: ' + JSON.stringify(f3));
  });

  await step('940 x 640: no sideways scroll on any team page', async () => {
    await send('Emulation.setDeviceMetricsOverride', { width: 940, height: 640, deviceScaleFactor: 1, mobile: false });
    await wait(350);
    for (const [tab, sel] of [['roster', '.tab-roster .ro-card'], ['lines', '.tab-lines .ln-tab'], ['strategy', '.tab-strategy .st-tab']]) {
      await js(`window.__tab(${JSON.stringify(tab)})`);
      await wait(550);
      const o = await js(`window.__overflow()`);
      must(o.doc <= o.win + 1, `${tab}: document scrolls sideways ${JSON.stringify(o)}`);
      must(o.stage && o.stage[0] <= o.stage[1] + 1, `${tab}: stage scrolls sideways ${JSON.stringify(o)}`);
      must(o.pane && o.pane[0] <= o.pane[1] + 1, `${tab}: pane scrolls sideways ${JSON.stringify(o)}`);
    }
    await js(`window.__tab('roster')`); await wait(500);
    if (!(await js(`!!document.querySelector('.tab-roster .fr-page')`))) {
      await js(`(() => { const b = document.querySelector('.pagebar .sub button[data-sub="franchise"]'); if (b) b.click(); return 1; })()`);
      await wait(500);
      await js(`window.OT.receive({ slices: { franchise: { view: 'franchise', savedata: 'fake', saves: [{ slot: 'BeAGM7', label: 'BeAGM7 · 14 Nov 2023' }],
        loaded: true, slot: 'BeAGM7', clubs: [{ number: 1, name: 'Fake Club 0' }], club: 1, scope: 'club', query: '',
        rows_key: 'fake1', count: 1, changes: [], busy: false, saving: false, warning: '', problem: '', saved_slot: '' } } })`);
    }
    await waitFor('!!document.querySelector(".tab-roster .fr-page .fr-list .tbl-row")');
    await wait(300);
    const fo = await js(`window.__overflow()`);
    must(fo.doc <= fo.win + 1 && fo.stage[0] <= fo.stage[1] + 1 && fo.pane[0] <= fo.pane[1] + 1, 'franchise scrolls sideways ' + JSON.stringify(fo));
    await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
  });

  must(bad === 0, `${bad} page or console errors`);
  console.log('TEAM OK');
} catch (err) {
  console.error('FAILED:', err.message);
  process.exitCode = 1;
} finally {
  try { ws.close(); } catch (err) { /* ignore */ }
}
