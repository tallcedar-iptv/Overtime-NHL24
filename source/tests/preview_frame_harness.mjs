// Drives the script of assets/scorebug/preview/preview.html with a fake DOM and a fake Ruffle (run by
// test_preview_frame.py). argv: <html file> <scenario>. Prints the log as JSON.
import fs from 'node:fs';
import vm from 'node:vm';

const [file, scenario] = process.argv.slice(2);
const html = fs.readFileSync(file, 'utf8');
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1]);
const script = scripts[scripts.length - 1];
const log = [];
const parentPosts = [];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const handlers = {};
const parent = { postMessage: (data, origin) => parentPosts.push({ ...data, origin }) };
let players = 0;
const behaviour = { load: async () => {} };

function element() {
  return { style: {}, className: '', children: [], appendChild(c) { this.children.push(c); },
           addEventListener() {}, remove() {} };
}
const wrap = element(), bg = element();
class Player {
  constructor() { this.style = {}; this.id = ++players; this.ls = {}; }
  addEventListener(t, f) { this.ls[t] = f; }
  async load(cfg) {
    log.push(['load', this.id, cfg.url, cfg.frameRate, cfg.parameters.k]);
    await behaviour.load(this, cfg);
    if (this.ls.loadeddata) this.ls.loadeddata();
  }
  remove() { log.push(['remove', this.id]); }
  pause() { log.push(['pause', this.id]); }
  play() { log.push(['play', this.id]); }
}
const ctx = {
  document: { getElementById: (id) => (id === 'wrap' ? wrap : bg) },
  location: { search: '' }, URLSearchParams, console: { warn() {}, log() {} },
  requestAnimationFrame: (f) => setTimeout(f, 1),
  setTimeout: (f, ms) => setTimeout(f, Math.min(ms || 0, 30)), clearTimeout,
  Promise,
};
ctx.window = ctx;
ctx.parent = parent;
ctx.addEventListener = (type, f) => { handlers[type] = f; };
ctx.RufflePlayer = { newest: () => ({ createPlayer: () => new Player() }) };
vm.createContext(ctx);
const send = (data) => handlers.message({ source: parent, origin: 'http://127.0.0.1:1', data });
const q = (n) => ({ type: 'ot24-preview', seq: n, query: 'movie=espn.swf&k=' + n });

if (scenario === 'noruffle') ctx.RufflePlayer = { config: {} };
vm.runInContext(script, ctx);
handlers.load();
await sleep(20);

if (scenario === 'idle') {
  send(q(1)); await sleep(150);
  send({ type: 'ot24-preview-idle', idle: true }); await sleep(50);
  send({ type: 'ot24-preview-idle', idle: false }); await sleep(150);
  send({ type: 'ot24-preview-idle', idle: true }); await sleep(50);
  send(q(2)); await sleep(100);                       // held while idle
  log.push(['loads-while-idle', log.filter((l) => l[0] === 'load').length]);
  send({ type: 'ot24-preview-idle', idle: false }); await sleep(200);
} else if (scenario === 'noruffle') {
  send(q(1)); await sleep(100);
  send(q(2)); await sleep(100);
} else if (scenario === 'hang') {
  behaviour.load = (p) => (p.id === 2 ? new Promise(() => {}) : Promise.resolve());
  send(q(1)); await sleep(150);
  send(q(2)); await sleep(300);
  send(q(3)); await sleep(300);
} else if (scenario === 'cold-retry') {                // the first load never finishes; the one retry works
  behaviour.load = (p) => (p.id === 1 ? new Promise(() => {}) : Promise.resolve());
  send(q(1)); await sleep(400);
} else if (scenario === 'cold-fail') {                 // both tries hang: one failure, only after the second
  behaviour.load = () => new Promise(() => {});
  send(q(1)); await sleep(400);
} else if (scenario === 'failure-keeps-picture') {
  behaviour.load = async (p) => { if (p.id === 2) throw new Error('boom'); };
  send(q(1)); await sleep(150);
  send(q(2)); await sleep(150);
  send(q(2)); await sleep(150);                       // the same query again: tried again, not ignored
  send(q(1)); await sleep(150);                       // back to the showing query: answered without a load
} else if (scenario === 'coalesce') {
  for (let i = 1; i <= 5; i++) send(q(i));
  await sleep(300);
}
console.log(JSON.stringify({ log, parentPosts }));
