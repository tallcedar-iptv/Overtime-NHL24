// 08_words-and-walk on the running page, with a real mouse. argv: <debug port> <app url> <package path>
// 1. The ten things players do most: every press is a click on something that is on the screen and not covered, and is
//    counted. A pick in a dropdown or a Windows file window counts as one. 2. What a label says is really readable.
const [, , dbg, url, packagePath] = process.argv;
const pages = (await (await fetch(`http://127.0.0.1:${dbg}/json`)).json()).filter((x) => x.type === 'page');
const ws = new WebSocket(pages[0].webSocketDebuggerUrl);
await new Promise((r) => { ws.onopen = r; });
let n = 0, bad = 0, presses = 0;
const waiting = new Map();
ws.addEventListener('message', (e) => {
  const m = JSON.parse(e.data);
  if (m.id) { waiting.get(m.id)?.(m.result || m.error); waiting.delete(m.id); }
  if (m.method === 'Runtime.exceptionThrown') { bad++; console.log('PAGE ERROR', m.params.exceptionDetails.exception?.description || m.params.exceptionDetails.text); }
});
const send = (method, params = {}) => new Promise((r) => { const id = ++n; waiting.set(id, r); ws.send(JSON.stringify({ id, method, params })); });
const js = async (e) => {
  const r = await send('Runtime.evaluate', { expression: e, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error((r.exceptionDetails.exception?.description || r.exceptionDetails.text || 'page error').split('\n')[0]);
  return r.result?.value;
};
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const until = async (e, what, ms = 8000) => { for (let t = 0; t < ms; t += 80) { if (await js(`!!(${e})`)) return; await wait(80); } throw new Error('waited for ' + (what || e)); };
const must = (ok, what) => { if (!ok) throw new Error(what); };
const STUB = ['setup_play', 'rosterupdate_run', 'prospectupdate_check', 'prospectupdate_apply', 'roster_apply', 'lines_apply', 'save',
  'suite_jerseys_open', 'suite_jerseys_replace', 'suite_scorebug_apply', 'suite_tuner_open', 'suite_tuner_list', 'suite_tuner_set', 'suite_tuner_apply',
  'appupdate_check', 'appupdate_install'];
await send('Page.enable'); await send('Runtime.enable');
await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
await send('Page.addScriptToEvaluateOnNewDocument', { source: `
  const real = window.fetch.bind(window), stubs = new Set(${JSON.stringify(STUB)});
  window.__called = [];
  window.fetch = async (url, opts) => {
    const m = String(url).match(/\\/api\\/([A-Za-z0-9_]+)/);
    if (!m) return real(url, opts);
    window.__called.push(m[1]);
    if (!stubs.has(m[1])) return real(url, opts);
    const reply = m[1] === 'roster_apply' ? { applied: true, problems: [] } : m[1] === 'suite_tuner_list'
      ? { rows: [{ key: 'period', name: 'PeriodLength', words: 'Period length', kind: 'int', lo: 1, hi: 20, value: 5, game: 5, changed: false, waiting: false, about: '' }],
          groups: [{ id: 'game', label: 'Game', count: 1 }], total: 1, offset: 0, limit: 50, all: 1 } : { ok: true };
    return new Response(JSON.stringify(reply), { status: 200, headers: { 'Content-Type': 'application/json' } });
  };
  // the element with this text (or selector) that is on the screen and that a mouse would really hit
  window.__spot = (what) => {
    const norm = (x) => (x || '').replace(/\\s+/g, ' ').trim();
    const all = [...document.querySelectorAll(what.sel || 'button,[role=tab],[role=switch],[role=checkbox]')];
    for (const el of all) {
      const name = norm(el.getAttribute('aria-label') || el.textContent);
      if (what.text && !(what.starts ? name.startsWith(what.text) : name === what.text || norm(el.textContent) === what.text)) continue;
      if (el.disabled || !el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })) continue;
      el.scrollIntoView({ block: 'nearest' });
      const r = el.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2, hit = document.elementFromPoint(x, y);
      if (hit && (el.contains(hit) || hit.contains(el))) return { x, y };
    }
    return null;
  };
  window.__reads = (sel, text) => [...document.querySelectorAll(sel)].some((el) => el.innerText.replace(/\\s+/g, ' ').includes(text)
    && el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true }) && el.getBoundingClientRect().width > 0
    && parseFloat(getComputedStyle(el).fontSize) >= 10);
` });
await send('Page.navigate', { url });
await until('document.querySelector(".topstrip")', 'the app', 25000);
await wait(500);
const push = (body) => js(`(() => { const s = window.OT.state.slices; window.OT.receive({ slices: ${body} }); return 1; })()`);
const call = (...a) => js(`import('/js/bridge.js').then((b) => b.call(${a.map((x) => JSON.stringify(x)).join(',')})).then(() => 1)`);
async function press(what) {
  if (typeof what === 'string') what = { text: what };
  let at = null;
  for (let t = 0; t < 20000 && !(at = await js(`window.__spot(${JSON.stringify(what)})`)); t += 100) await wait(100);
  must(at, 'nothing to press on the screen: ' + JSON.stringify(what));
  for (const type of ['mousePressed', 'mouseReleased']) await send('Input.dispatchMouseEvent', { type, x: at.x, y: at.y, button: 'left', clickCount: 1 });
  presses++;
  await wait(180);
}
const called = (name) => until(`window.__called.includes(${JSON.stringify(name)})`, 'the call ' + name);
const counts = {};
async function task(name, most, fn) {
  await press({ sel: '.shelflist [role=tab]', text: 'Home' });
  await js('window.__called.length = 0; 1');
  presses = 0;
  await fn();
  counts[name] = presses;
  must(presses <= most, `${name} took ${presses} presses, at most ${most}`);
}
const tab = (text) => press({ sel: '.shelflist [role=tab]', text });
const page = (text) => press({ sel: '.cm-subnav .cm-subpage', text });
const SAVE = `{ save: { ...s.save, edits_count: 1, button: { text: 'Save', enabled: true } } }`;
const see = async (sel, text) => must(await js(`window.__reads(${JSON.stringify(sel)}, ${JSON.stringify(text)})`), `"${text}" cannot be read in ${sel}`);

try {
  await call('rosters_open', 'RosterCustom0');
  await until('window.OT.state.slices.save && window.OT.state.slices.save.roster', 'the made-up roster', 20000);
  await task('Play', 1, async () => { await press({ text: 'Play NHL 24', starts: true }); await called('setup_play'); });
  await task('Update the roster', 2, async () => { await tab('Patch'); await see('.gp-now', 'Press Update to compare.'); await press('Update & save'); await called('rosterupdate_run'); });
  await task('Add prospects', 5, async () => {
    await tab('Patch');
    await press('Enable prospects update');
    await press('Check prospects');
    await called('prospectupdate_check');
    await push(`{ prospectupdate: { ...s.prospectupdate, checked: true, counts: { add: 2, update: 1, same: 0, skip: 0 }, can: { check: true, apply: true, undo: false, cancel: false }, classes: [], changes: [], skipped: [], meta: {} } }`);
    await press('Apply 3 changes');
    await called('prospectupdate_apply');
    await push(`{ save: { ...s.save, edits_count: 1, button: { text: 'Save', enabled: true } }, rosterupdate: { ...s.rosterupdate, unsaved: 1 } }`);
    await press('Save');
    await called('save');
    await push(`{ rosterupdate: { ...s.rosterupdate, unsaved: 0 } }`);
  });
  await task('Change a player', 5, async () => {
    await tab('Roster');
    await press({ sel: '.tab-roster .ro-rows .ro-row, .tab-roster .ro-rows [role=row], .tab-roster .ro-rows tr' });
    await until('window.OT.state.slices.roster.card && window.OT.state.slices.roster.card.id', 'the card');
    await wait(300);
    await see('.ro-ovr', 'OVR');
    must(await js(`document.querySelector('.ro-line').innerText.trim().length > 8 && window.__reads('.ro-line', 'years')`), "the player's own line cannot be read");
    await press({ sel: '.tab-roster .ro-card input.field' });      // stands for the pick in a card field
    await send('Input.insertText', { text: 'Rowan' });
    await until(`!document.querySelector('.ro-apply').disabled`, 'Apply');
    await press({ sel: '.ro-apply' });
    await called('roster_apply');
    await push(SAVE);
    await press({ sel: '.savebar button.go' });
    await called('save');
  });
  await push(`{ roster: { ...s.roster, card: { ...s.roster.card, rights: 'Montreal Canadiens' } } }`);
  await tab('Roster');
  await see('.ro-rightsline', 'Rights: Montreal Canadiens');
  await js(`document.querySelector('.ro-card .btn-revert, .ro-revert')?.click(); 1`);
  await task('Lines', 5, async () => {
    await tab('Lines');
    await press({ sel: '.tab-lines .ln-slot' });
    await until('window.OT.state.slices.lines.picked', 'a picked place');
    await press({ sel: '.tab-lines .ln-list .ln-row:not(:disabled):not(.here)' });
    await until('window.OT.state.slices.lines.touched', 'a changed line');
    await press({ sel: '.tab-lines .ln-foot button', text: 'Apply', starts: true });
    await called('lines_apply');
    await push(SAVE);
    await press({ sel: '.savebar button.go' });
    await called('save');
  });
  await tab('Lines');
  await push(`{ lines: { ...s.lines, players: s.lines.players.map((p, i) => i ? p : { ...p, dressed: false, places: [] }) } }`);
  await wait(200);
  await see('.tab-lines .ln-list', 'Scratched');
  await task('Install a package', 6, async () => {
    await tab('Mods');
    await press({ sel: '.tab-mods button', text: 'Choose a mod package…', starts: true });
    presses++;                                                       // the pick in the Windows file window
    await call('mods_import', packagePath);
    await until('window.OT.state.slices.mods.package && window.OT.state.slices.mods.package.name', 'the package', 12000);
    await press('Scan package');
    await until('!window.OT.state.slices.mods.busy && window.OT.state.slices.mods.scan && window.OT.state.slices.mods.scan.ready', 'the scan', 20000);
    // the made-up package holds only files of no known kind, which start unticked, and the game was never checked: not part of the usual path
    await js(`(async () => { const b = await import('/js/bridge.js'); for (const t of window.OT.state.slices.mods.scan.types) if (!t.on) await b.call('mods_choose', t.id, true); if (window.OT.state.slices.mods.can.check) await b.call('mods_check'); return 1; })()`);
    await until('!window.OT.state.slices.mods.busy && window.OT.state.slices.mods.can.apply', 'the checked game', 25000);
    await press({ sel: '.md-changes .card-foot button', text: 'Install', starts: true });
    await press({ sel: '.modal-back button', text: 'Install' });
    await called('mods_apply').catch(() => called('answer'));
    await until(`!window.OT.state.slices.mods.busy && window.OT.state.slices.mods.item.status === 'installed'`, 'the installed package', 25000);
  });
  await tab('Mods');
  await push(`{ mods: { ...s.mods, game: { ...s.mods.game, shared_with: ['HajDEO', 'hilals'] }, scan: { ...s.mods.scan, types: s.mods.scan.types.map((t) => ({ ...t, locked: 'other parts need it' })) } } }`);
  await wait(200);
  await see('.md-note', 'Shared game folder used by HajDEO and hilals.');
  await see('.md-note', 'Cannot be left out: other parts need it.');
  await push(`{ status: { text: '', tone: '', busy: false, progress: null } }`);
  await task('Change a jersey or logo', 7, async () => {
    await tab('Suite');
    await page('Jerseys');
    await press({ text: "Read the game's jerseys" });
    await push(`(() => { const jersey = { id: '1-0', title: 'Home', sub: '', pic: 'madeup', status: 'in', team: 1, style: 0, on: true, fixed: false, give: false, why: '', light: true };
      return { suite_jerseys: { ...s.suite_jerseys, state: 'ready', error: '', game: true, roster: 'Made-up Custom Roster', key: 'k', team: 1, teams: [{ id: 1, name: 'Anaheim Ducks', league: 'nhl', league_name: 'NHL', new: 0 }],
        unused: 0, picked: { ...jersey, team_name: 'Anaheim Ducks', folder: 'home/', files: [{ slot: 'home_0', label: 'Nameplate', size: '128x32', main: true, pic: 'madeup', changed: false, why: '' }] },
        groups: [{ id: 'in', name: 'In this roster', league: 'nhl', jerseys: [jersey] }], total: { new: 0, gone: 0, ticked: 0 }, other: { fixed: 0, gone: 0, changed: 0 },
        can: { read: true, add: false, all: false }, problem: '', write_problem: '', busy: false } }; })()`);
    presses++;                                                       // the pick of the jersey card, already made above
    await press({ sel: '.cm-jp button', text: 'Replace' });
    await called('suite_jerseys_replace');
    presses += 2;                                                    // the Windows file window and the question after it
  });
  await task('Scorebug', 5, async () => {
    await tab('Suite');
    await page('Scorebug');
    await until(`document.querySelector('.cm-scorebug-page .cm-topbar select')`, 'the style list');
    await call('suite_scorebug_style', await js(`[...document.querySelector('.cm-scorebug-page .cm-topbar select').options].map((o) => o.value).find((v) => v !== 'ea')`));
    presses++;                                                       // the pick in the dropdown
    await push(`{ suite_scorebug: { ...s.suite_scorebug, can: { ...s.suite_scorebug.can, apply: true } } }`);
    await press({ text: 'Write to game', starts: true });
    await called('suite_scorebug_apply');
    presses++;                                                       // the question
  });
  await task('Tune', 4, async () => {
    await tab('Suite');
    await page('Tuner');
    await push(`{ suite_tuner: { state: 'ready', version: '01.00', total: 1, changed: 1, can_apply: true, can_reset: false, pending: true, stale: '', presets: [], busy: false, gen: 1 } }`);
    await press({ sel: '.cm-tunelist input[type=range]' });
    await press({ sel: '.cm-tunefoot button', text: 'Apply', starts: true });
    await called('suite_tuner_apply');
  });
  await task('Update the app', 2, async () => {
    await press('Check for updates');
    await called('appupdate_check');
    await push(`{ appupdate: { ...s.appupdate, latest: '9.9.9', newer: true, can_install: true, can_check: false, can_cancel: false, busy: false, text: 'A newer version of Overtime is ready to install.' } }`);
    await press({ text: 'Update to', starts: true });
    await called('appupdate_install');
  });
  must(bad === 0, `${bad} page error(s)`);
  console.log('PRESSES', JSON.stringify(counts));
  console.log('PRESS WALK OK');
} catch (err) {
  console.log('FAILED:', err.message, JSON.stringify(counts), 'called', JSON.stringify((await js('window.__called').catch(() => [])).slice(-12)));
  process.exitCode = 1;
}
ws.close();
process.exit(process.exitCode || 0);
