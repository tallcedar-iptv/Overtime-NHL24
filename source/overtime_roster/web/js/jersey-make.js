// How a design becomes pictures, the same on the page (tabs/jersey-studio.js) and for a helper (ai/jerseys.py, which runs this file in a
// browser without a window): what the painter gets, and what is handed on to the game's sheets. No page and no React in it.
import { lettering, measure, movedSpots, paint, paintGear, paintLetters, regionsOf, widenLetters } from './jersey-paint.js';

// what the server sends for one jersey (app/jersey_studio.py, `source`)
export function readSource(buffer) {
  if (String.fromCharCode(...new Uint8Array(buffer, 0, 4)) !== 'OTJ1') throw new Error('not a jersey');
  const size = new DataView(buffer).getUint32(4, true), head = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 8, size)));
  const blob = (n) => new Uint8Array(buffer, 8 + size + head.blobs[n][0], head.blobs[n][1]);
  return { side: head.side, make: head.make, start: blob(head.start), spots: head.spots, gear: head.gear || null, perCm: head.perCm || {},
    font: head.font && { w: head.font.w, h: head.font.h, rgba: blob(head.font.at) },
    logos: Object.fromEntries(head.logos.map((l) => [l.layer, { w: l.w, h: l.h, rgba: blob(l.at) }])) };
}

export function shaped(src, parts) {                   // with the model laid over the sheet. parts: from readModel, the pants and socks too
  const shape = measure(parts, src.side);
  return { ...src, shape, regions: regionsOf(src.start, src.side, shape, src.make), parts };
}

// The design's pants and socks, at most `limit` on a side. -> {pant, sock}, each {w, h, rgba} or null.
export function gearAt(src, design, look, pictures, limit) {
  const out = { pant: null, sock: null };
  if (!design.gear || !src.gear) return out;
  const of = (piece) => {
    const size = Math.min(src.gear[piece] || 0, limit), parts = src.parts.filter((p) => p.piece === piece);
    return size && parts.length ? { parts, size } : null;
  };
  const pant = of('pant'), sock = of('sock');
  const done = paintGear(design, look, { pant: pant && { ...pant, spot: src.gear.spot }, sock, pictures });
  if (done.pant) out.pant = { w: pant.size, h: pant.size, rgba: done.pant };
  if (done.sock) out.sock = { w: sock.size, h: sock.size, rgba: done.sock };
  return out;
}

export const paintAt = (src, design, look, pictures, size) => paint(design, look, { size, shape: src.shape, regions: src.regions, start: src.start, pictures, spots: src.spots, logos: src.logos });

// The lettering of a design: its sheet in the design's colours as the game would get it without moved places (`sheet`), the same
// drawn wider for closer digits or letters (`closer`, or null), how far the places move (`places`, or null) and what to say.
export function letteringOf(src, design, look) {
  const painted = src.font && paintLetters(design, look, src.font), l = design.letters || {};
  const sheet = painted && { ...src.font, rgba: painted.rgba || painted };
  const got = lettering(design, src.font && src.font), said = got.said.slice();
  const places = { nameDown: l.nameDown || 0, numberDown: l.numberDown || 0, closer: got.closer, nameCloser: got.nameCloser };
  const closer = sheet && (got.closer || got.nameCloser) ? { ...src.font, rgba: widenLetters(sheet, design) } : null;
  return { sheet, closer, places: Object.values(places).some(Boolean) ? places : null, said };
}
export const placedSpots = (src, spots, places) => (places ? movedSpots(spots, places, src.perCm) : spots);

export async function readPicture(blob) {              // a PNG of a design
  const bitmap = await createImageBitmap(blob, { premultiplyAlpha: 'none', colorSpaceConversion: 'none' });
  const c = new OffscreenCanvas(bitmap.width, bitmap.height), x = c.getContext('2d', { willReadFrequently: true });
  x.drawImage(bitmap, 0, 0);
  return { w: bitmap.width, h: bitmap.height, rgba: new Uint8Array(x.getImageData(0, 0, bitmap.width, bitmap.height).data.buffer) };
}

export async function png(size, rgba) {                // every pixel is solid (paint says so), so a canvas keeps the bytes as they are
  const c = new OffscreenCanvas(size, size);
  c.getContext('2d').putImageData(new ImageData(new Uint8ClampedArray(rgba.buffer, rgba.byteOffset, rgba.byteLength), size, size), 0, 0);
  const url = await new Promise(async (done) => { const r = new FileReader(); r.onload = () => done(r.result); r.readAsDataURL(await c.convertToBlob({ type: 'image/png' })); });
  return url.slice(url.indexOf(',') + 1);
}

export const solid = (rgba) => { const o = new Uint8Array(rgba); for (let i = 3; i < o.length; i += 4) o[i] = 255; return o; };

// What "Use it" hands to Python: the finished sheets as PNG text, and which of the game's logos to empty. src: shaped, at `size`.
export async function finalSheets(src, design, look, pictures, size) {
  const done = paintAt(src, design, look, pictures, size), letters = letteringOf(src, design, look);
  const painted = { base: await png(size, done.base), colour: await png(size, solid(done.colour)), font: letters.sheet ? await png(src.font.w, solid(letters.sheet.rgba)) : null };
  if (letters.closer) painted.fontCloser = await png(src.font.w, solid(letters.closer.rgba));
  if (letters.places) painted.places = letters.places;
  for (const [piece, pic] of Object.entries(gearAt(src, design, look, pictures, size))) if (pic) painted[piece] = await png(pic.w, pic.rgba);
  return { painted, replaced: done.replaced, said: [...done.skipped, ...letters.said] };
}
