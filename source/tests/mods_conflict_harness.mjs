// The Mods page on a game folder a mod was in before: what it says, the closed file list, and buttons that never lie on
// text. argv: <debug port> <app url> <package> [folder for pictures]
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
});
const send = (method, params = {}) => new Promise((r) => { const id = ++n; waiting.set(id, r); ws.send(JSON.stringify({ id, method, params })); });
const js = async (e) => {
  const r = await send('Runtime.evaluate', { expression: e, awaitPromise: true, returnByValue: true });
  if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
  return r.result?.value;
};
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const until = async (expr) => { for (let i = 0; i < 150 && !(await js(expr)); i++) await wait(150); };
const failures = [];
async function shoot(name) {
  if (!shotDir) return;
  const png = await send('Page.captureScreenshot', { format: 'png' });
  fs.writeFileSync(path.join(shotDir, `${name}.png`), Buffer.from(png.data, 'base64'));
}
const check = (ok, msg) => { if (!ok) failures.push(msg); };

await send('Page.enable');
await send('Runtime.enable');
await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
await send('Page.navigate', { url });
await until('!!document.querySelector(".topstrip")');
await wait(800);
await js(`window.__call = async (...a) => (await import('/js/bridge.js')).call(...a); 1`);
await js(`window.__call('mods_import', ${JSON.stringify(packagePath)})`);
await until('!!window.OT?.state.slices.mods?.package?.name');
await js(`[...document.querySelectorAll('.shelflist [role=tab]')].find((x) => x.textContent.trim() === 'Mods').click(); 1`);
await wait(500);
await js(`window.__call('mods_check')`);
await until(`window.OT.state.slices.mods.item.status === 'conflict' && !window.OT.state.slices.mods.busy`);
await wait(500);

// Text the player can see (a closed list's rows have no box), and every button lying on any of it.
const look = () => js(`(() => {
  const card = document.querySelector('.tab-mods .md-center');
  const buttons = [...card.querySelectorAll('button.md-main')].map((b) => b.getBoundingClientRect());
  const seen = [], under = [];
  const walk = document.createTreeWalker(card, NodeFilter.SHOW_TEXT);
  for (let t = walk.nextNode(); t; t = walk.nextNode()) {
    if (!t.textContent.trim() || !t.parentElement.checkVisibility() || t.parentElement.closest('button.md-main')) continue;
    const range = document.createRange();
    range.selectNodeContents(t);
    for (const r of range.getClientRects()) {
      if (buttons.some((b) => r.left < b.right - 1 && r.right > b.left + 1 && r.top < b.bottom - 1 && r.bottom > b.top + 1)) under.push(t.textContent.trim().slice(0, 60));
    }
    seen.push(t.textContent.trim());
  }
  return { text: seen.join(' '), under, buttons: buttons.length };
})()`);

for (const [w, h] of [[1440, 900], [940, 640], [1280, 560]]) {
  await send('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: 1, mobile: false });
  await js(`document.querySelectorAll('.tab-mods details').forEach((d) => { d.open = false; }); 1`);
  await wait(300);
  const shut = await look();
  await shoot(`closed-${w}x${h}`);
  check(shut.buttons >= 2, `${w}x${h}: no buttons`);
  check(/Copy your original game/.test(shut.text), `${w}x${h}: the page does not say what to do: ${shut.text.slice(0, 200)}`);
  check(!/fileNN|\.cas/.test(shut.text), `${w}x${h}: the file list is open without being asked for`);
  check(!shut.under.length, `${w}x${h}, list closed: a button lies on: ${shut.under.slice(0, 3).join(' | ')}`);
  const opened = await js(`(() => { const s = [...document.querySelectorAll('.tab-mods summary')].find((x) => /Show files/.test(x.textContent)); if (s) s.click(); return !!s; })()`);
  check(opened, `${w}x${h}: no "Show files"`);
  await wait(300);
  const open = await look();
  await shoot(`open-${w}x${h}`);
  check(/\.cas/.test(open.text), `${w}x${h}: "Show files" shows no files`);
  check(!/\binstalled\b/i.test(await js(`document.querySelector('.tab-mods .md-files').textContent`)), `${w}x${h}: a file is still called "installed"`);
  check(!open.under.length, `${w}x${h}, list open: a button lies on: ${open.under.slice(0, 3).join(' | ')}`);
}
check(!bad, 'the page raised errors');
console.log(failures.length ? 'FAILED\n' + failures.join('\n') : 'MODS CONFLICT PAGE OK');
ws.close();
process.exit(failures.length ? 1 : 0);
