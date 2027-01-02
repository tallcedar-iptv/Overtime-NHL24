// The picture on the Roster's player card: the player's face from the game (call roster_face), else the back of the team's
// jersey with name and number, drawn once by the Suite's 3D view, else a grey outline. Nothing here holds the list up:
// the call answers at once, the jersey is drawn after it, and another player picked stops the asking.
import { html, useState, useEffect } from '../lib.js';
import { call } from '../bridge.js';
import { useMeta } from '../store.js';
import { makeViewer, readModel } from './jersey-view.js';

const ASK_MS = 400, ASKS = 450;                // three minutes (the first look reads the whole game), then the outline: a game that cannot be read must not be asked for ever
const SIZE = 236;                              // twice the box, for a sharp picture
const BACK = { turn: Math.PI, tilt: 0, zoom: 2.3 };
const stills = new Map();                      // model, name and number -> picture, or '' when there is none
const models = new Map();                      // model -> its bytes, the last few: team mates share them
let drawing = Promise.resolve(), viewer = null, canvas = null;

async function model(url) {
  let got = models.get(url);
  if (!got) {
    for (let i = 0; ; i++) {
      const reply = await fetch(url);
      if (reply.ok) { got = await reply.arrayBuffer(); break; }
      if (reply.status !== 503 || i >= 3) return null;
      await new Promise((done) => setTimeout(done, 600));
    }
    models.set(url, got);
    if (models.size > 3) models.delete(models.keys().next().value);
  }
  return readModel(got);
}

// one at a time, on one canvas of its own; wanted(): somebody still waits for it
export function still(url, name, number, wanted) {
  const key = `${url}|${name}|${number}`;
  if (stills.has(key)) return Promise.resolve(stills.get(key));
  const job = drawing.then(async () => {
    if (stills.has(key)) return stills.get(key);
    if (!wanted()) return '';
    let out = '';
    try {
      const got = await model(url);
      if (!canvas) { canvas = document.createElement('canvas'); canvas.width = SIZE; canvas.height = SIZE; }
      if (got && !viewer) viewer = makeViewer(canvas);
      if (got && viewer) {
        viewer.load(got);
        viewer.letter({ name, number });
        viewer.draw(BACK);
        out = canvas.toDataURL('image/png');
      }
    } catch (err) {                           // a lost or missing drawing: the outline, and a fresh viewer next time
      if (viewer) { try { viewer.free(); } catch (e) { /* gone */ } }
      viewer = null; canvas = null;
      return '';
    }
    stills.set(key, out);
    if (stills.size > 80) stills.delete(stills.keys().next().value);
    return out;
  });
  drawing = job.catch(() => '');
  return job;
}

const Outline = () => html`<svg class="ro-outline" viewBox="0 0 118 118" role="img" aria-label="No picture of this player">
  <circle cx="59" cy="47" r="25"/><path d="M14 118c0-28 20-40 45-40s45 12 45 40z"/></svg>`;

export function Face({ id, version, scans, title }) {
  const meta = useMeta();
  const base = (meta && meta.preview_base) || '';
  const [got, setGot] = useState({ id: null, url: '', back: false });
  const [loading, setLoading] = useState(false);
  useEffect(() => {
    let live = true, timer = 0, asks = 0;
    const show = (url, back = false) => { if (live) { setLoading(false); setGot({ id, url, back }); } };
    setLoading(false);
    const ask = () => call('roster_face', id).then((r) => {
      if (!live) return;
      if (r && r.state === 'loading' && ++asks < ASKS) { if (asks === 3) setLoading(true); timer = setTimeout(ask, ASK_MS); return; }
      if (r && r.state === 'ready') { show(r.url); return; }
      const j = r && r.jersey;
      if (!j || !base) { show(''); return; }
      still(`${base}jersey-3d/${j.key}.bin`, j.name, j.number, () => live).then((url) => show(url, true));
    });
    ask();
    return () => { live = false; clearTimeout(timer); };
  }, [id, version, scans, base]);
  const mine = got.id === id;                 // never the picture of the player before
  return html`<div class="ro-face">${mine && got.url
    ? html`<img src=${got.url} alt=${got.back ? `The back of the jersey of ${title}` : title} class=${got.back ? 'back' : ''}/>` : html`<${Outline}/>`}
    ${loading && !(mine && got.url) && html`<span class="ro-face-wait" role="status">Loading photo...</span>`}</div>`;
}
