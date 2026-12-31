// The jersey painter: a design (docs/JERSEY-DESIGN.md) becomes the game's jersey sheets. Plain JavaScript with no page and no
// library, so Node and Edge run the same file and give the same bytes: only + - * / and sqrt decide a pixel (turns go through
// sin and cos rounded to 12 places), and everything is rounded once, at the end.
//
// Ported from Sonku's Hockey Modding Suite (https://github.com/sonkumodz/hockeymoddingsuite), used with their permission:
// SurfaceMap.cs (which 3D point each pixel of the sheet is), JerseyStudio.cs (the jersey's shape, stripes in cm from the hem and
// the cuff, part fills, the neck band) and KitStamp.cs (where and which way up a logo goes).

export const PARTS = ['all', 'body', 'gussets', 'yoke', 'sides', 'collar-ends', 'insert', 'collar', 'neck', 'sleeves'];
export const SPOTS = ['crest', 'shoulders', 'left-shoulder', 'right-shoulder', 'free', 'left-sleeve', 'right-sleeve'];
export const CLEAR = ['crest', 'shoulders', 'left-shoulder', 'right-shoulder', 'marks', 'sponsor'];      // marks: every other logo
export const LIMITS = {
  layers: 60, name: 60, problems: 40,
  from: [0, 200], width: [0.1, 100], edgeWidth: [0, 50], scale: [0.3, 2], free: [0.01, 1], turn: [-360, 360], at: [-180, 180], bands: 20,
  down: [-6, 10], closer: [0, 0.4], band: [1, 20],            // lettering: cm lower, how much closer, edges in thousandths
};
const SHAPES = /^content\/(?:[A-Za-z0-9_-]+\/){1,12}font_[A-Za-z0-9_-]+_color$/;
const MAKES = ['adidas', 'rbk', 'nineties'], LOOKS = ['home', 'away', 'third'], COLOURS = ['main', 'second', 'trim', 'fourth'];
const REGION = { body: 1, gussets: 2, yoke: 3, sides: 4, 'collar-ends': 5, insert: 6, collar: 7 };
const HEX = /^#[0-9A-Fa-f]{6}$/, FILE = /^[A-Za-z0-9 _-]{1,60}\.png$/;
const MAX_PICTURE = 4096;

// --- checking a design -------------------------------------------------------------------------------------------------
const plain = (v) => v !== null && typeof v === 'object' && !Array.isArray(v)
  && (Object.getPrototypeOf(v) === Object.prototype || Object.getPrototypeOf(v) === null);
const own = (o, k) => (Object.hasOwn(o, k) ? o[k] : undefined);
const show = (v) => (typeof v === 'string' ? JSON.stringify(v.length > 40 ? `${v.slice(0, 40)}...` : v)
  : typeof v === 'number' || typeof v === 'boolean' || v == null ? String(v) : Array.isArray(v) ? 'a list' : 'an object');

export function checkDesign(design) {
  const out = [];
  const say = (text) => { if (out.length < LIMITS.problems) out.push(text); };
  try {
    if (!plain(design)) return ['The design is not an object.'];
    const only = (o, keys, what) => {
      for (const k of Object.keys(o)) { if (!keys.includes(k)) say(`${what} has something unknown: ${show(k)}.`); if (out.length >= LIMITS.problems) return; }
    };
    const one = (o, k, list, what) => { if (!list.includes(own(o, k))) say(`${what}: ${k} must be one of ${list.join(', ')}, not ${show(own(o, k))}.`); };
    const number = (o, k, [low, high], what, optional) => {
      const v = own(o, k);
      if (v === undefined && optional) return;
      if (!(typeof v === 'number' && v >= low && v <= high)) say(`${what}: ${k} must be a number from ${low} to ${high}, not ${show(v)}.`);
    };
    let fourth = false;
    const colour = (o, k, what, optional) => {
      const v = own(o, k);
      if (v === undefined && optional) return;
      if (v === 'fourth') fourth = true;
      if (!(typeof v === 'string' && (COLOURS.includes(v) || HEX.test(v)))) say(`${what}: ${k} must be main, second, trim, fourth or #RRGGBB, not ${show(v)}.`);
    };

    only(design, ['format', 'version', 'name', 'make', 'start', 'colours', 'layers', 'letters', 'gear'], 'The design');
    if (own(design, 'format') !== 'overtime-nhl24-jersey') say('This is not an Overtime jersey design.');
    if (own(design, 'version') !== 1) say(`This design's version is not 1: ${show(own(design, 'version'))}.`);
    const name = own(design, 'name');
    if (!(typeof name === 'string' && name.length >= 1 && name.length <= LIMITS.name)) say(`The name must be 1 to ${LIMITS.name} characters.`);
    one(design, 'make', MAKES, 'The design');
    const start = own(design, 'start');
    if (!plain(start)) say('The design has no start.');
    else { only(start, ['kind'], 'start'); one(start, 'kind', ['blank', 'jersey'], 'start'); }

    const layers = own(design, 'layers');
    if (!Array.isArray(layers)) say('layers must be a list.');
    else if (layers.length > LIMITS.layers) say(`There are more than ${LIMITS.layers} layers.`);
    else {
      for (let i = 0; i < layers.length; i++) {
        const l = layers[i], what = `Layer ${i + 1}`;
        if (!plain(l)) { say(`${what} is not an object.`); continue; }
        const kind = own(l, 'kind');
        if (kind === 'fill') {
          only(l, ['kind', 'part', 'colour'], what); one(l, 'part', PARTS, what); colour(l, 'colour', what);
        } else if (kind === 'stripe') {
          only(l, ['kind', 'place', 'from', 'width', 'colour', 'edge', 'edgeWidth'], what);
          one(l, 'place', ['body', 'sleeves', 'yoke-line'], what); number(l, 'from', LIMITS.from, what); number(l, 'width', LIMITS.width, what);
          colour(l, 'colour', what); colour(l, 'edge', what, true); number(l, 'edgeWidth', LIMITS.edgeWidth, what, true);
        } else if (kind === 'picture') {
          const spot = own(l, 'spot'), free = spot === 'free', arm = spot === 'left-sleeve' || spot === 'right-sleeve';
          only(l, ['kind', 'spot', 'file', 'scale', ...(free ? ['x', 'y', 'turn', 'width'] : []), ...(arm ? ['from', 'width', 'at'] : [])], what);
          if (arm) { number(l, 'from', LIMITS.from, what); number(l, 'width', LIMITS.width, what); number(l, 'at', LIMITS.at, what, true); }
          one(l, 'spot', SPOTS, what);
          const file = own(l, 'file');
          if (!(typeof file === 'string' && FILE.test(file))) say(`${what}: the file must be a plain name ending in .png, not ${show(file)}.`);
          number(l, 'scale', LIMITS.scale, what, true);
          if (free) { number(l, 'x', [0, 1], what); number(l, 'y', [0, 1], what); number(l, 'turn', LIMITS.turn, what, true); number(l, 'width', LIMITS.free, what); }
        } else if (kind === 'line') {
          const sides = own(l, 'place') === 'sides';
          only(l, ['kind', 'place', 'from', 'to', 'width', 'colour', 'edge', 'edgeWidth', ...(sides ? ['widthTop'] : ['at'])], what);
          if (sides) number(l, 'widthTop', LIMITS.width, what, true);
          one(l, 'place', ['sleeves', 'sides'], what); number(l, 'at', LIMITS.at, what, sides); number(l, 'from', LIMITS.from, what); number(l, 'to', LIMITS.from, what);
          number(l, 'width', LIMITS.width, what); colour(l, 'colour', what); colour(l, 'edge', what, true); number(l, 'edgeWidth', LIMITS.edgeWidth, what, true);
        } else if (kind === 'clear') { only(l, ['kind', 'spot'], what); one(l, 'spot', CLEAR, what); }
        else say(`${what}: kind must be fill, stripe, line, picture or clear, not ${show(kind)}.`);
      }
    }
    const letters = own(design, 'letters');
    if (letters !== undefined) {
      if (!plain(letters)) say('letters is not an object.');
      else {
        only(letters, ['fill', 'edge', 'line', 'name', 'sleeve', 'nameDown', 'numberDown', 'closer', 'nameCloser', 'shapes', 'edgeWidth', 'lineWidth'], 'letters');
        colour(letters, 'fill', 'letters');
        for (const [k, range] of [['nameDown', LIMITS.down], ['numberDown', LIMITS.down], ['closer', LIMITS.closer], ['nameCloser', LIMITS.closer], ['edgeWidth', LIMITS.band], ['lineWidth', LIMITS.band]]) number(letters, k, range, 'letters', true);
        const shapes = own(letters, 'shapes');
        if (shapes !== undefined && !(typeof shapes === 'string' && shapes.length <= 400 && SHAPES.test(shapes))) say(`letters: shapes must be a font_..._color texture of the game, not ${show(shapes)}.`);
        for (const k of ['edge', 'line', 'name', 'sleeve']) colour(letters, k, 'letters', true);
      }
    }
    const gear = own(design, 'gear');
    if (gear !== undefined) {
      const part = (k, keys) => {
        const v = own(gear, k);
        if (v === undefined) return undefined;
        if (!plain(v)) { say(`gear: ${k} is not an object.`); return undefined; }
        only(v, keys, `gear: ${k}`);
        return v;
      };
      if (!plain(gear)) say('gear is not an object.');
      else {
        only(gear, ['pants', 'socks', 'gloves', 'helmet'], 'gear');
        const pants = part('pants', ['colour', 'stripe', 'logos']);
        if (pants) {
          colour(pants, 'colour', 'gear: pants');
          if (own(pants, 'logos') !== undefined) one(pants, 'logos', ['keep', 'clear', 'crest'], 'gear: pants');
          const line = own(pants, 'stripe'), what = 'gear: pants: stripe';
          if (line !== undefined && !plain(line)) say(`${what} is not an object.`);
          else if (line !== undefined) {
            only(line, ['colour', 'width', 'edge', 'edgeWidth'], what); colour(line, 'colour', what); number(line, 'width', LIMITS.width, what, true);
            colour(line, 'edge', what, true); number(line, 'edgeWidth', LIMITS.edgeWidth, what, true);
          }
        }
        const socks = part('socks', ['colour', 'stripes']);
        if (socks) {
          colour(socks, 'colour', 'gear: socks');
          const list = own(socks, 'stripes');
          if (list !== undefined && list !== 'sleeves') {
            if (!Array.isArray(list) || list.length > LIMITS.bands) say(`gear: socks: stripes must be "sleeves" or a list of ${LIMITS.bands} bands at most.`);
            else for (let i = 0; i < list.length; i++) {
              const b = list[i], what = `gear: socks: band ${i + 1}`;
              if (!plain(b)) { say(`${what} is not an object.`); continue; }
              only(b, ['from', 'width', 'colour', 'edge', 'edgeWidth'], what); number(b, 'from', LIMITS.from, what); number(b, 'width', LIMITS.width, what);
              colour(b, 'colour', what); colour(b, 'edge', what, true); number(b, 'edgeWidth', LIMITS.edgeWidth, what, true);
            }
          }
        }
        const gloves = part('gloves', ['main', 'second', 'trim', 'lettering']);
        if (gloves) for (const k of Object.keys(gloves)) colour(gloves, k, 'gear: gloves');
        const helmet = part('helmet', ['logo', 'shell', 'second', 'lettering']);
        if (helmet) {
          const v = own(helmet, 'logo');
          for (const k of ['shell', 'second', 'lettering']) colour(helmet, k, 'gear: helmet', true);
          const painted = ['shell', 'second', 'lettering'].some((k) => own(helmet, k) !== undefined);
          if (!(v === undefined && painted) && !(v === 'crest' || v === 'keep' || (typeof v === 'string' && FILE.test(v)))) say(`gear: helmet: logo must be crest, keep or a picture's name ending in .png, not ${show(v)}.`);
        }
      }
    }

    const colours = own(design, 'colours');
    if (!plain(colours)) say('The design has no colours.');
    else {
      only(colours, LOOKS, 'colours');
      if (!LOOKS.some((look) => own(colours, look) !== undefined)) say('There are no colours for home, away or third.');
      for (const look of LOOKS) {
        const set = own(colours, look);
        if (set === undefined) continue;
        if (!plain(set)) { say(`The ${look} colours are not an object.`); continue; }
        only(set, COLOURS, `The ${look} colours`);
        for (const k of COLOURS) {
          const v = own(set, k);
          if (v === undefined && k === 'fourth' && !fourth) continue;
          if (!(typeof v === 'string' && HEX.test(v))) say(`The ${look} colours: ${k} must be #RRGGBB, not ${show(v)}.`);
        }
      }
    }
  } catch { say('The design cannot be read.'); }
  return out;
}

const rgbOf = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));

// design -> (colour word) -> [r, g, b] in one look; refuses what checkDesign refuses.
function coloursOf(design, look) {
  const problems = checkDesign(design);
  if (problems.length) throw new Error(problems.join(' '));
  if (!LOOKS.includes(look) || !Object.hasOwn(design.colours, look)) throw new Error(`This design has no ${String(look).slice(0, 10)} colours.`);
  const set = design.colours[look];
  return (c) => rgbOf(c[0] === '#' ? c : set[c]);
}

// --- the jersey's shape ------------------------------------------------------------------------------------------------
// Which 3D point each pixel is. The sheet's top row is V = 0. A pixel's centre inside a triangle, with half a pixel of slack so
// neighbouring triangles leave no gaps; a pixel already filled from inside its own triangle keeps it.
function rasterize(parts, size, far) {
  const n = size * size, pos = new Float32Array(n * 3), covered = new Uint8Array(n), fromCuff = new Float32Array(n);
  for (const [part, { pos: p, uv, idx }] of parts.entries()) {
    const d = far && far[part];
    for (let t = 0; t + 2 < idx.length; t += 3) {
      const a = idx[t], b = idx[t + 1], c = idx[t + 2];
      const ax = uv[a * 2] * size, ay = uv[a * 2 + 1] * size, bx = uv[b * 2] * size, by = uv[b * 2 + 1] * size;
      const cx = uv[c * 2] * size, cy = uv[c * 2 + 1] * size;
      const area = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax);
      if (!(Math.abs(area) >= 1e-9)) continue;
      const x0 = Math.max(0, Math.floor(Math.min(ax, bx, cx) - 1)), x1 = Math.min(size - 1, Math.ceil(Math.max(ax, bx, cx)));
      const y0 = Math.max(0, Math.floor(Math.min(ay, by, cy) - 1)), y1 = Math.min(size - 1, Math.ceil(Math.max(ay, by, cy)));
      const slack = -0.75 / Math.sqrt(Math.abs(area));
      for (let y = y0; y <= y1; y++) {
        const py = y + 0.5;
        for (let x = x0; x <= x1; x++) {
          const px = x + 0.5;
          const wa = ((bx - px) * (cy - py) - (by - py) * (cx - px)) / area;
          const wb = ((cx - px) * (ay - py) - (cy - py) * (ax - px)) / area;
          const wc = 1 - wa - wb;
          if (!(wa >= slack && wb >= slack && wc >= slack)) continue;
          const o = y * size + x;
          if (covered[o] && !(wa >= 0 && wb >= 0 && wc >= 0)) continue;
          covered[o] = 1;
          for (let k = 0; k < 3; k++) pos[o * 3 + k] = wa * p[a * 3 + k] + wb * p[b * 3 + k] + wc * p[c * 3 + k];
          if (d) fromCuff[o] = wa * d[a] + wb * d[b] + wc * d[c];
        }
      }
    }
  }
  return { pos, covered, fromCuff };
}

// How far each corner of the model is from the cuffs along the cloth, in metres (999 where no cuff leads). The arms of this game's
// models bend forward, so a flat cut across them would not run level round a sleeve. A cuff is the open edge farthest out on its
// side. Corners in one place are one (the sheet's seams split them). -> one array for each part, by its own corner numbers.
function cuffDistances(parts, pitX) {
  const places = new Map(), at = [], triangles = [];
  const ids = parts.map(({ pos }) => Int32Array.from({ length: pos.length / 3 }, (_, i) => {
    const key = `${Math.round(pos[i * 3] * 1e5)},${Math.round(pos[i * 3 + 1] * 1e5)},${Math.round(pos[i * 3 + 2] * 1e5)}`;
    let id = places.get(key);
    if (id === undefined) { places.set(key, id = at.length); at.push([pos[i * 3], pos[i * 3 + 1], pos[i * 3 + 2]]); }
    return id;
  }));
  const n = at.length, of = Array.from({ length: n }, () => []), edges = new Map();
  parts.forEach(({ idx }, part) => {
    for (let t = 0; t + 2 < idx.length; t += 3) {
      const tri = [ids[part][idx[t]], ids[part][idx[t + 1]], ids[part][idx[t + 2]]];
      if (tri[0] === tri[1] || tri[1] === tri[2] || tri[0] === tri[2]) continue;
      triangles.push(tri);
      for (let k = 0; k < 3; k++) {
        const a = tri[k], b = tri[(k + 1) % 3], key = a < b ? a * n + b : b * n + a;
        of[a].push(tri);
        edges.set(key, (edges.get(key) || 0) + 1);
      }
    }
  });
  // the open edges, joined into loops
  const up = Int32Array.from({ length: n }, (_, i) => i), open = new Uint8Array(n);
  const root = (i) => { while (up[i] !== i) i = up[i] = up[up[i]]; return i; };
  for (const [key, count] of edges) {
    if (count !== 1) continue;
    const a = Math.floor(key / n), b = key % n;
    open[a] = open[b] = 1; up[root(a)] = root(b);
  }
  const loops = new Map();
  for (let i = 0; i < n; i++) {
    if (!open[i]) continue;
    const loop = loops.get(root(i)) || [0, 0];
    loop[0] += at[i][0]; loop[1]++; loops.set(root(i), loop);
  }
  const far = new Float64Array(n).fill(999), done = new Uint8Array(n), cuffs = new Set();
  for (const side of [1, -1]) {
    let best = null, out = pitX;
    for (const [loop, [sum, count]] of loops) if (count > 2 && sum / count * side > out) { out = sum / count * side; best = loop; }
    if (best !== null) cuffs.add(best);
  }
  for (let i = 0; i < n; i++) if (open[i] && cuffs.has(root(i))) far[i] = 0;
  // outwards from the cuffs, always from the nearest corner not yet settled, across each triangle's face
  const apart = (a, b) => Math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2);
  const across = (a, b, c) => {
    const e = [at[b][0] - at[a][0], at[b][1] - at[a][1], at[b][2] - at[a][2]], w = [at[c][0] - at[a][0], at[c][1] - at[a][1], at[c][2] - at[a][2]];
    const length = Math.sqrt(e[0] * e[0] + e[1] * e[1] + e[2] * e[2]), along = (w[0] * e[0] + w[1] * e[1] + w[2] * e[2]) / length;
    const off = Math.sqrt(Math.max(0, w[0] * w[0] + w[1] * w[1] + w[2] * w[2] - along * along)), d = far[b] - far[a], k = d / length;
    if (!(k > -1 && k < 1)) return Infinity;
    const t = (along - k * off / Math.sqrt(1 - k * k)) / length;
    return t > 0 && t < 1 ? far[a] + d * t + Math.sqrt((t * length - along) ** 2 + off * off) : Infinity;
  };
  for (;;) {
    let v = -1;
    for (let i = 0; i < n; i++) if (!done[i] && far[i] < 999 && (v < 0 || far[i] < far[v])) v = i;
    if (v < 0) break;
    done[v] = 1;
    for (const tri of of[v]) {
      for (const c of tri) {
        if (done[c]) continue;
        const other = tri[0] + tri[1] + tri[2] - v - c;
        let d = far[v] + apart(at[v], at[c]);
        if (done[other]) d = Math.min(d, far[other] + apart(at[other], at[c]), across(v, other, c));
        if (d < far[c]) far[c] = d;
      }
    }
  }
  return ids.map((list) => Float64Array.from(list, (id) => far[id]));
}

// The armhole on the sheet, in 1024ths, as [row, column] for the left half (the right half mirrors it): the inner edge of the
// yoke and side panels on the game's own sheets. Every cut lays its cloth out alike, and the cloth of the sleeves lies outside it.
const ARMHOLE = [[330, 326], [335, 340], [350, 352], [372, 361], [400, 365], [620, 365], [650, 361], [672, 352], [686, 338], [695, 325]];
function inSleevePiece(i, size) {
  const row = (Math.floor(i / size) + 0.5) * 1024 / size, column = (i % size + 0.5) * 1024 / size;
  if (row < ARMHOLE[0][0] || row > ARMHOLE[ARMHOLE.length - 1][0]) return false;
  let k = 1;
  while (ARMHOLE[k][0] < row) k++;
  const [r0, c0] = ARMHOLE[k - 1], [r1, c1] = ARMHOLE[k], edge = c0 + (c1 - c0) * (row - r0) / (r1 - r0);
  return Math.min(column, 1024 - column) < edge;
}

// The seam bleed: src[i] is the covered pixel that pixel i is painted as (itself, or a near one within `rings` pixels), else -1.
function bleed(covered, size, rings) {
  const n = size * size, src = new Int32Array(n).fill(-1);
  let edge = [];
  for (let i = 0; i < n; i++) if (covered[i]) { src[i] = i; edge.push(i); }
  const steps = [[-1, 0], [1, 0], [0, -1], [0, 1], [-1, -1], [1, -1], [-1, 1], [1, 1]];
  for (let r = 0; r < rings; r++) {
    const next = [];
    for (const i of edge) {
      const x = i % size, y = (i - x) / size;
      for (const [dx, dy] of steps) {
        const u = x + dx, v = y + dy;
        if (u < 0 || v < 0 || u >= size || v >= size || src[v * size + u] >= 0) continue;
        src[v * size + u] = src[i]; next.push(v * size + u);
      }
    }
    edge = next;
  }
  return src;
}

// The neck band: a piece of its own on the sheet (under a twentieth of it) whose top is at the model's top.
function neckBand(covered, pos, size, top) {
  const n = size * size, neck = new Uint8Array(n), seen = new Uint8Array(n), queue = new Int32Array(n);
  for (let start = 0; start < n; start++) {
    if (seen[start] || !covered[start]) continue;
    let head = 0, tail = 0, high = -Infinity;
    const add = (j) => { if (!seen[j] && covered[j]) { seen[j] = 1; queue[tail++] = j; } };
    add(start);
    while (head < tail) {
      const i = queue[head++], x = i % size;
      high = Math.max(high, pos[i * 3 + 1]);
      if (x > 0) add(i - 1);
      if (x < size - 1) add(i + 1);
      if (i >= size) add(i - size);
      if (i < n - size) add(i + size);
    }
    if (tail < n / 20 && high > top - 0.05) for (let k = 0; k < tail; k++) neck[queue[k]] = 1;
  }
  return neck;
}

// parts: [{pos, uv, idx}] as readModel() gives for the jersey's pieces (others are left out by their `piece`).
export function measure(parts, size) {
  if (!(Number.isInteger(size) && size >= 64 && size <= MAX_PICTURE)) throw new Error('The sheet must be 64 to 4096 pixels.');
  const mine = parts.filter((p) => (p.piece === undefined || p.piece === 'jersey') && p.uv);
  const low = [Infinity, Infinity, Infinity], high = [-Infinity, -Infinity, -Infinity];
  for (const { pos } of mine) for (let i = 0; i < pos.length; i++) { const k = i % 3; if (pos[i] < low[k]) low[k] = pos[i]; if (pos[i] > high[k]) high[k] = pos[i]; }
  if (!(high[1] > low[1])) throw new Error('This jersey has no model.');
  const n = size * size, hem = low[1], maxX = high[0], top = high[1];
  const { pos, covered } = rasterize(mine, size);

  // the body's width near the hem, and a straight fit of height against |x| out along the sleeves (they slope down: A-pose)
  let sx = 0, sy = 0, sxx = 0, sxy = 0, torso = 0, k = 0;
  for (let i = 0; i < n; i++) {
    if (!covered[i]) continue;
    const ax = Math.abs(pos[i * 3]), y = pos[i * 3 + 1];
    if (y < hem + 0.12 && ax > torso) torso = ax;
    if (ax < maxX * 0.55) continue;
    sx += ax; sy += y; sxx += ax * ax; sxy += ax * y; k++;
  }
  const slope = k > 1 ? (k * sxy - sx * sy) / (k * sxx - sx * sx) : 0, len = Math.sqrt(1 + slope * slope);
  const dirX = 1 / len, dirY = slope / len, pitX = torso;
  // the armpit: the lowest point just outside the body (the hem flares as wide as the arms start)
  let pitY = Infinity;
  for (let i = 0; i < n; i++) {
    if (!covered[i]) continue;
    const ax = Math.abs(pos[i * 3]);
    if (ax >= torso + 0.015 && ax < torso + 0.045 && pos[i * 3 + 1] < pitY) pitY = pos[i * 3 + 1];
  }
  if (pitY === Infinity) pitY = (hem + top) / 2;

  // sleeves are what lies past the armpit plane and outside the body; then cm above the hem (body) or above the cuff (sleeves),
  // the sleeves' along the cloth
  const { fromCuff } = rasterize(mine, size, cuffDistances(mine, pitX));
  // Stripes and lines along the sleeves go on up the arm to the armhole (`upper`), past the armpit plane that `sleeve`, the
  // fills' part, ends at. `along`: cm from the cuff there.
  const dist = new Float32Array(n), sleeve = new Uint8Array(n), upper = new Uint8Array(n), along = new Float32Array(n);
  let cuff = 0;
  for (let i = 0; i < n; i++) {
    if (!covered[i]) continue;
    const ax = Math.abs(pos[i * 3]);
    if (ax > pitX && dirX * (ax - pitX) + dirY * (pos[i * 3 + 1] - pitY) > 0) sleeve[i] = 1;
    dist[i] = sleeve[i] ? fromCuff[i] * 100 : (pos[i * 3 + 1] - hem) * 100;
    upper[i] = sleeve[i] || (fromCuff[i] < 999 && inSleevePiece(i, size)) ? 1 : 0;
    along[i] = fromCuff[i] * 100;
    if (sleeve[i] && fromCuff[i] < 999 && fromCuff[i] > cuff) cuff = fromCuff[i];
  }
  const src = bleed(covered, size, Math.max(3, Math.ceil(size / 256)));
  let count = 0;
  for (let i = 0; i < n; i++) if (src[i] >= 0) count++;
  const cloth = new Int32Array(count);
  for (let i = 0, j = 0; i < n; i++) if (src[i] >= 0) cloth[j++] = i;
  return {
    size, pos, covered, src, cloth, dist, sleeve, upper, along, neck: neckBand(covered, pos, size, top),
    hem, top, cuff, pitX, pitY, dirX, dirY, front: (low[2] + high[2]) / 2,
    soft: Math.max(top - hem, 0.5) / size * 160,       // about the cm one pixel covers on the cloth, for a soft edge
  };
}

// --- the parts of the cloth from the game's base sheet ------------------------------------------------------------------
// The base sheet's see-through part holds level k of N as k/N, and N differs from jersey to jersey (N = 2 to 7): the body is
// level 1 and nearly the whole sheet. On the adidas cut levels 2 to 5 are the yoke, the side panels, the collar round the neck
// with its V insert, and the collar's front: they get the numbers PARTS has for them. Higher levels, and these levels away from
// their place (stripes woven in), are cloth like the body. On the other cuts only the body has a number. -> bytes 0 to 7.
export function regionsOf(rgba, size, shape, make = 'adidas') {
  const n = size * size;
  if (!shape || shape.size !== size || rgba.length !== n * 4) throw new Error('The base sheet and the shape are not the same size.');
  const seen = new Int32Array(256), out = new Uint8Array(n);
  for (let i = 0; i < n; i++) if (shape.covered[i]) seen[rgba[i * 4 + 3]]++;
  let most = 0;
  for (let v = 1; v < 256; v++) if (seen[v] > seen[most]) most = v;
  const levels = most > 24 ? Math.round(255 / most) : 1;
  const names = [0, REGION.body, REGION.yoke, REGION.sides, REGION.insert, REGION.collar];
  const raw = new Uint8Array(n);
  if (levels > 1) for (let i = 0; i < n; i++) if (shape.covered[i]) raw[i] = Math.round(rgba[i * 4 + 3] * levels / 255);
  // where two parts meet, the compressed sheet has a thin line of the levels between: a pixel in the minority takes its neighbours'
  const r = Math.max(1, Math.round(size / 1024)), count = new Int32Array(8), clean = new Uint8Array(n);
  for (let i = 0; i < n; i++) {
    if (levels === 1 || !shape.covered[i]) continue;
    const x = i % size, y = (i - x) / size, level = raw[i];
    let same = 0, all = 0;
    for (let v = Math.max(0, y - r); v <= Math.min(size - 1, y + r); v++) {
      for (let u = Math.max(0, x - r); u <= Math.min(size - 1, x + r); u++) if (shape.covered[v * size + u]) { all++; if (raw[v * size + u] === level) same++; }
    }
    clean[i] = level;
    if (same * 2 >= all) continue;
    count.fill(0);
    for (let v = Math.max(0, y - r); v <= Math.min(size - 1, y + r); v++) {
      for (let u = Math.max(0, x - r); u <= Math.min(size - 1, x + r); u++) if (shape.covered[v * size + u]) count[raw[v * size + u] & 7]++;
    }
    count[level] = 0;                  // so that a tie with one side does not keep the line
    for (let k = 1, best = 0; k < 8; k++) if (count[k] > best) { best = count[k]; clean[i] = k; }
  }
  for (const i of shape.cloth) {
    const j = shape.src[i], level = levels === 1 ? 1 : clean[j];
    const x = Math.abs(shape.pos[j * 3]), y = shape.pos[j * 3 + 1];
    const collar = y > shape.top - 0.19 && x < 0.14;
    let part;
    if (level <= 1) part = level;
    else if (make !== 'adidas') part = collar ? 0 : REGION.body;
    else if (level <= 3) part = y > shape.pitY - 0.1 ? names[level] : REGION.body;
    else part = collar ? names[level] || 0 : REGION.body;
    out[i] = part;
  }
  return out;
}

// --- the logo places ---------------------------------------------------------------------------------------------------
const drawable = (s) => s && s.w > 0 && s.w <= 1 && s.h > 0 && s.h <= 1 && s.x >= 0 && s.x <= 1 && s.y >= 0 && s.y <= 1;

function pointAt(shape, x, y) {
  const { size, src, pos } = shape, cx = Math.min(size - 1, Math.floor(x * size)), cy = Math.min(size - 1, Math.floor(y * size));
  for (let r = 0; r <= size / 64; r++) {
    for (let v = Math.max(0, cy - r); v <= Math.min(size - 1, cy + r); v++) {
      for (let u = Math.max(0, cx - r); u <= Math.min(size - 1, cx + r); u++) {
        const j = src[v * size + u];
        if (j >= 0) return [pos[j * 3], pos[j * 3 + 1], pos[j * 3 + 2]];
      }
    }
  }
  return null;
}

// Which of the brand spots are the crest and the shoulders, by where they lie on the model: the crest is the largest at the
// front centre of the chest, the shoulders the largest far out to the left and right above the armpit. Left is the player's
// left (+x). -> {crest, 'left-shoulder', 'right-shoulder'}, each a spot of the list or null.
export function whichSpots(spots, shape) {
  const found = { crest: null, 'left-shoulder': null, 'right-shoulder': null };
  for (const s of spots || []) {
    if (!drawable(s)) continue;
    const p = pointAt(shape, s.x, s.y);
    if (!p) continue;
    const [x, y, z] = p;
    let which = null;
    if (Math.abs(x) < 0.08 && z > shape.front && y < shape.top - 0.12 && s.w >= 0.08) which = 'crest';
    else if (Math.abs(x) > 0.18 && y > shape.pitY) which = x > 0 ? 'left-shoulder' : 'right-shoulder';
    const had = which && found[which];
    if (which && (!had || s.w * s.h > had.w * had.h || (s.w * s.h === had.w * had.h && s.enabled && !had.enabled))) found[which] = s;
  }
  return found;
}

// --- pictures ----------------------------------------------------------------------------------------------------------
function checkPicture(p) {
  const ok = p && Number.isInteger(p.w) && Number.isInteger(p.h) && p.w > 0 && p.h > 0 && p.w <= MAX_PICTURE && p.h <= MAX_PICTURE
    && p.rgba && p.rgba.length === p.w * p.h * 4;
  if (!ok) throw new Error('A picture is not the size it says it is.');
  return p;
}

// One axis' resampling, `from` pixels to `to` (never more than from): each new pixel is the average of the span it covers.
function spans(from, to) {
  const step = from / to;
  return Array.from({ length: to }, (_, i) => {
    const low = i * step, high = Math.min(from, (i + 1) * step), first = Math.floor(low), weights = [];
    for (let j = first; j < high; j++) weights.push((Math.min(j + 1, high) - Math.max(j, low)) / step);
    return { first, weights };
  });
}

// The picture as premultiplied r, g, b (0 to 255) and a (0 to 1), averaged down to at most w x h.
function premultiplied({ w: pw, h: ph, rgba }, w, h) {
  const across = spans(pw, w), down = spans(ph, h), rows = new Float32Array(w * ph * 4), out = new Float32Array(w * h * 4);
  for (let y = 0; y < ph; y++) {
    for (let x = 0; x < w; x++) {
      const { first, weights } = across[x];
      let r = 0, g = 0, b = 0, a = 0;
      for (let k = 0; k < weights.length; k++) {
        const o = (y * pw + first + k) * 4, al = rgba[o + 3] / 255 * weights[k];
        r += rgba[o] * al; g += rgba[o + 1] * al; b += rgba[o + 2] * al; a += al;
      }
      const d = (y * w + x) * 4;
      rows[d] = r; rows[d + 1] = g; rows[d + 2] = b; rows[d + 3] = a;
    }
  }
  for (let y = 0; y < h; y++) {
    const { first, weights } = down[y];
    for (let k = 0; k < weights.length; k++) {
      const weight = weights[k], s = (first + k) * w * 4, d = y * w * 4;
      for (let i = 0; i < w * 4; i++) out[d + i] += rows[s + i] * weight;
    }
  }
  return out;
}

// The picture into `buf` (size x size, 3 floats a pixel): dw x dh pixels, its middle at (cx, cy), turned `turn` degrees
// counter-clockwise on the sheet. Turning never mirrors.
function stamp(buf, size, picture, cx, cy, dw, dh, turn) {
  const w = Math.max(1, Math.min(picture.w, Math.ceil(dw))), h = Math.max(1, Math.min(picture.h, Math.ceil(dh)));
  const pic = premultiplied(picture, w, h);
  const angle = (((turn % 360) + 360) % 360) * Math.PI / 180;
  const cos = Math.round(Math.cos(angle) * 1e12) / 1e12, sin = Math.round(Math.sin(angle) * 1e12) / 1e12;
  const halfX = (Math.abs(dw * cos) + Math.abs(dh * sin)) / 2 + 1, halfY = (Math.abs(dw * sin) + Math.abs(dh * cos)) / 2 + 1;
  const y1 = Math.min(size - 1, Math.floor(cy + halfY)), x1 = Math.min(size - 1, Math.floor(cx + halfX));
  for (let y = Math.max(0, Math.floor(cy - halfY)); y <= y1; y++) {
    const py = y + 0.5 - cy;
    for (let x = Math.max(0, Math.floor(cx - halfX)); x <= x1; x++) {
      const px = x + 0.5 - cx;
      const u = (px * cos - py * sin) / dw + 0.5, v = (px * sin + py * cos) / dh + 0.5;
      if (!(u >= 0 && u < 1 && v >= 0 && v < 1)) continue;
      const fx = u * w - 0.5, fy = v * h - 0.5, ix = Math.floor(fx), iy = Math.floor(fy), tx = fx - ix, ty = fy - iy;
      const xa = ix < 0 ? 0 : ix, xb = ix + 1 < w ? ix + 1 : w - 1, ya = (iy < 0 ? 0 : iy) * w, yb = (iy + 1 < h ? iy + 1 : h - 1) * w;
      const o0 = (ya + xa) * 4, o1 = (ya + xb) * 4, o2 = (yb + xa) * 4, o3 = (yb + xb) * 4;
      const w0 = (1 - tx) * (1 - ty), w1 = tx * (1 - ty), w2 = (1 - tx) * ty, w3 = tx * ty;
      const a = pic[o0 + 3] * w0 + pic[o1 + 3] * w1 + pic[o2 + 3] * w2 + pic[o3 + 3] * w3;
      if (!(a > 0)) continue;
      const d = (y * size + x) * 3, rest = 1 - a;
      for (let c = 0; c < 3; c++) buf[d + c] = pic[o0 + c] * w0 + pic[o1 + c] * w1 + pic[o2 + c] * w2 + pic[o3 + c] * w3 + buf[d + c] * rest;
    }
  }
}

// --- painting ----------------------------------------------------------------------------------------------------------
const blend = (buf, i, c, a) => {
  const o = i * 3, rest = 1 - a;
  buf[o] = c[0] * a + buf[o] * rest; buf[o + 1] = c[1] * a + buf[o + 1] * rest; buf[o + 2] = c[2] * a + buf[o + 2] * rest;
};

function fillPart(buf, shape, regions, part, c) {
  if (part === 'all') { for (let i = 0; i < buf.length / 3; i++) blend(buf, i, c, 1); return; }
  const { cloth, src, sleeve, neck } = shape;
  const mask = part === 'sleeves' ? sleeve : part === 'neck' ? neck : null, want = REGION[part];
  if (!mask && !(regions && regions.length === shape.size * shape.size)) throw new Error("The jersey's parts were not given.");
  for (let k = 0; k < cloth.length; k++) {
    const i = cloth[k];
    if (mask ? mask[src[i]] : regions[i] === want) blend(buf, i, c, 1);
  }
}

// Is cloth pixel i (painted as j) part of a sleeve for a stripe or a line? Above the armpit plane the game's own parts, where
// they are known, keep the yoke and the side panels out.
const onArm = (shape, regions, i, j) => shape.sleeve[j] === 1 || (shape.upper[j] === 1 && (!regions || regions[i] === REGION.body));

// From `from` cm above the hem or the cuff, `width` cm, with an edge on both sides; soft over about a pixel. A stripe that
// reaches the hem or the cuff is solid right to it.
function stripe(buf, shape, line, colour, regions) {
  const { cloth, src, sleeve, dist, along, pos, hem, soft } = shape, arms = line.place === 'sleeves', level = line.place === 'yoke-line';
  const a0 = line.from, a1 = line.from + line.width, e = line.edge !== undefined ? line.edgeWidth || 0 : 0;
  const c = colour(line.colour), edge = e > 0 ? colour(line.edge) : null;
  const unit = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);
  const cover = (d, lo, hi) => (lo <= 0 ? 1 : unit((d - lo) / soft + 0.5)) * unit((hi - d) / soft + 0.5);
  const from = a0 - e - soft, to = a1 + e + soft;
  for (let k = 0; k < cloth.length; k++) {
    const i = cloth[k], j = src[i];
    if (!level && (arms ? !onArm(shape, regions, i, j) : sleeve[j])) continue;
    const d = level ? (pos[j * 3 + 1] - hem) * 100 : arms ? along[j] : dist[j];      // yoke-line: by height alone, over the arms too
    if (d < from || d > to) continue;
    if (edge) { const a = cover(d, a0 - e, a1 + e); if (a > 0) blend(buf, i, edge, a); }
    const a = cover(d, a0, a1);
    if (a > 0) blend(buf, i, c, a);
  }
}

// A line along the sleeves: `from` to `to` cm above the cuff, at one place round the arm (`at` degrees: 0 the arm's front, 90 its
// outer side, 180 its back; the same on both arms). The arms bend, so each arm's middle is found slice by slice along it.
const SLICE = 2, SMOOTH = 3;                           // cm of arm in one slice; slices on each side for its middle and its way
// Past `sleeve` only a part of each slice is there, which pulls its middle to the arm's back. So above FULL[0] cm, for lines alone,
// the middles come from `upper`, whose slices are whole up to RING cm (blended in up to FULL[1]).
const FULL = [21, 27], RING = 32;
function armMiddles(shape, mask = shape.sleeve, top = 999) {
  const { covered, pos, along } = shape, sides = [new Map(), new Map()];
  for (let j = 0; j < covered.length; j++) {
    if (!covered[j] || !mask[j] || !(along[j] < top)) continue;
    const map = sides[pos[j * 3] > 0 ? 0 : 1], k = Math.floor(along[j] / SLICE);
    let box = map.get(k);
    if (!box) map.set(k, box = [Infinity, Infinity, Infinity, -Infinity, -Infinity, -Infinity]);
    for (let c = 0; c < 3; c++) { const v = pos[j * 3 + c]; if (v < box[c]) box[c] = v; if (v > box[c + 3]) box[c + 3] = v; }
  }
  return sides.map((map) => {
    const keys = [...map.keys()].sort((a, b) => a - b);
    const rough = keys.map((k) => ({ d: (k + 0.5) * SLICE, c: [0, 1, 2].map((i) => (map.get(k)[i] + map.get(k)[i + 3]) / 2) }));
    // folds in the cloth move a slice's middle: the mean of its neighbours keeps a line along the arm from jumping at every slice
    const near = (n) => rough.slice(Math.max(0, n - Math.min(n, rough.length - 1 - n, SMOOTH)), n + Math.min(n, rough.length - 1 - n, SMOOTH) + 1);
    const arm = rough.map((one, n) => ({ d: one.d, c: [0, 1, 2].map((i) => near(n).reduce((sum, m) => sum + m.c[i], 0) / near(n).length) }));
    arm.forEach((one, n) => {
      const a = arm[Math.max(0, n - SMOOTH)].c, b = arm[Math.min(arm.length - 1, n + SMOOTH)].c;
      one.axis = arm.length > 1 ? unit3([b[0] - a[0], b[1] - a[1], b[2] - a[2]]) : [0, 1, 0];
    });
    return arm;
  });
}
const unit3 = (v) => { const n = Math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]) || 1; return [v[0] / n, v[1] / n, v[2] / n]; };
const dot3 = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const off = (v, a) => { const k = dot3(v, a); return [v[0] - a[0] * k, v[1] - a[1] * k, v[2] - a[2] * k]; };

const clamp01 = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);

// Where each sleeve pixel of one arm (side 0: the player's left) lies, seen from a place `at` degrees round it: fn(pixel, cm above the
// cuff, cm across the cloth from that place, positive the way the degrees go).
function roundArm(shape, at, only, fn, on = null) {
  const { cloth, src, sleeve, along, pos } = shape, arms = armMiddles(shape), whole = on && armMiddles(shape, shape.upper, RING);
  const angle = at * Math.PI / 180, cos = Math.round(Math.cos(angle) * 1e12) / 1e12, sin = Math.round(Math.sin(angle) * 1e12) / 1e12;
  // the arm's middle and its way, d cm above the cuff
  const spine = (arm, d) => {
    let n = 1;
    while (n < arm.length - 1 && arm[n].d < d) n++;
    const a = arm[n - 1], b = arm[n], t = (d - a.d) / (b.d - a.d), way01 = clamp01(t);
    return { c: [0, 1, 2].map((q) => a.c[q] + (b.c[q] - a.c[q]) * t), axis: unit3([0, 1, 2].map((q) => a.axis[q] + (b.axis[q] - a.axis[q]) * way01)) };
  };
  for (let k = 0; k < cloth.length; k++) {
    const i = cloth[k], j = src[i];
    if (!(on ? on(i, j) : sleeve[j]) || !(along[j] < 999)) continue;
    const d = along[j], side = pos[j * 3] > 0 ? 0 : 1, arm = arms[side];
    if (arm.length < 2 || (only !== null && side !== only)) continue;
    let { c, axis } = spine(arm, d);
    const more = whole && whole[side].length > 1 ? clamp01((d - FULL[0]) / (FULL[1] - FULL[0])) : 0;
    if (more > 0) {
      const to = spine(whole[side], d);
      c = [0, 1, 2].map((q) => c[q] + (to.c[q] - c[q]) * more);
      axis = unit3([0, 1, 2].map((q) => axis[q] + (to.axis[q] - axis[q]) * more));
    }
    const r = off([0, 1, 2].map((q) => pos[j * 3 + q] - c[q]), axis);
    const front = unit3(off([0, 0, 1], axis)), out = unit3(off(off([side === 0 ? 1 : -1, 0, 0], axis), front));
    const radius = Math.sqrt(dot3(r, r));
    const apart_ = [0, 1, 2].map((q) => r[q] - radius * (cos * front[q] + sin * out[q]));
    const way = dot3(r, [0, 1, 2].map((q) => cos * out[q] - sin * front[q])) < 0 ? -1 : 1;
    fn(i, d, way * Math.sqrt(dot3(apart_, apart_)) * 100);
  }
}

// A panel down each side, from the hem up: `width` cm round the side seam.
function sidePanel(buf, shape, line, colour) {
  const { cloth, src, sleeve, pos, hem, pitX, front, soft } = shape;
  const low = line.width / 2, high = (line.widthTop ?? line.width) / 2, e = line.edge !== undefined ? line.edgeWidth || 0 : 0;
  const c = colour(line.colour), edge = e > 0 ? colour(line.edge) : null;
  for (let k = 0; k < cloth.length; k++) {
    const i = cloth[k], j = src[i];
    if (sleeve[j] || !(Math.abs(pos[j * 3]) > pitX * 0.6)) continue;
    const d = (pos[j * 3 + 1] - hem) * 100, along = (line.from <= 0 ? 1 : clamp01((d - line.from) / soft + 0.5)) * clamp01((line.to - d) / soft + 0.5);
    if (!(along > 0)) continue;
    const far = Math.abs(pos[j * 3 + 2] - front) * 100;
    const half = low === high ? low : low + (high - low) * clamp01((d - line.from) / (line.to - line.from || 1));
    if (edge) { const v = clamp01((half + e - far) / soft + 0.5) * along; if (v > 0) blend(buf, i, edge, v); }
    const v = clamp01((half - far) / soft + 0.5) * along;
    if (v > 0) blend(buf, i, c, v);
  }
}

// A picture down the outside of one sleeve, `width` cm wide, its lower edge `from` cm above the cuff. Never mirrored.
function onSleeve(buf, shape, layer, picture) {
  const w = Math.min(picture.w, 256), h = Math.max(1, Math.round(picture.h * w / picture.w)), pic = premultiplied(picture, w, Math.min(h, picture.h));
  const ph = Math.min(h, picture.h), width = layer.width * (layer.scale ?? 1), tall = width * picture.h / picture.w;
  const side = layer.spot === 'left-sleeve' ? 0 : 1;
  roundArm(shape, layer.at ?? 90, side, (i, d, across) => {
    const u = 0.5 + (side === 0 ? across : -across) / width, v = 1 - (d - layer.from) / tall;
    if (!(u >= 0 && u < 1 && v >= 0 && v < 1)) return;
    const x = Math.max(0, Math.min(w - 1, u * w - 0.5)), y = Math.max(0, Math.min(ph - 1, v * ph - 0.5));
    const ix = Math.floor(x), iy = Math.floor(y), tx = x - ix, ty = y - iy, xb = Math.min(w - 1, ix + 1), yb = Math.min(ph - 1, iy + 1);
    const at4 = [(iy * w + ix) * 4, (iy * w + xb) * 4, (yb * w + ix) * 4, (yb * w + xb) * 4], wt = [(1 - tx) * (1 - ty), tx * (1 - ty), (1 - tx) * ty, tx * ty];
    const mix = (c) => pic[at4[0] + c] * wt[0] + pic[at4[1] + c] * wt[1] + pic[at4[2] + c] * wt[2] + pic[at4[3] + c] * wt[3];
    const a = mix(3);
    if (!(a > 0)) return;
    for (let c = 0; c < 3; c++) buf[i * 3 + c] = mix(c) + buf[i * 3 + c] * (1 - a);
  });
}

function lengthwise(buf, shape, line, colour, regions) {
  if (line.place === 'sides') { sidePanel(buf, shape, line, colour); return; }
  const { soft } = shape;
  const half = line.width / 2, e = line.edge !== undefined ? line.edgeWidth || 0 : 0;
  const c = colour(line.colour), edge = e > 0 ? colour(line.edge) : null;
  roundArm(shape, line.at, null, (i, d, across) => {
    const along = clamp01((d - line.from) / soft + 0.5) * clamp01((line.to - d) / soft + 0.5), far = Math.abs(across);
    if (!(along > 0)) return;
    const cover = (w) => clamp01((w - far) / soft + 0.5) * along;
    if (edge) { const v = cover(half + e); if (v > 0) blend(buf, i, edge, v); }
    const v = cover(half);
    if (v > 0) blend(buf, i, c, v);
  }, (i, j) => onArm(shape, regions, i, j));
}

// The brand spots a design picture goes to.
function spotsFor(layer, found) {
  if (layer.spot === 'shoulders') return [found['left-shoulder'], found['right-shoulder']].filter(Boolean);
  return found[layer.spot] ? [found[layer.spot]] : [];
}

function toRgba(buf, n) {
  const out = new Uint8Array(n * 4);
  for (let i = 0; i < n; i++) {
    out[i * 4] = buf[i * 3] + 0.5; out[i * 4 + 1] = buf[i * 3 + 1] + 0.5; out[i * 4 + 2] = buf[i * 3 + 2] + 0.5;
    out[i * 4 + 3] = 255;
  }
  return out;
}

const NO_SPONSOR = 'Overtime found no sponsor patch on this jersey, so none was taken off.';
const noPlace = (layer) => `${layer.file} was not painted: this jersey has no ${{ crest: 'chest', shoulders: 'shoulder', 'left-shoulder': 'left shoulder', 'right-shoulder': 'right shoulder' }[layer.spot]} place for a picture. Use spot "free" instead.`;

// What of the design this jersey has no place for, as sentences (as paint says them), without painting it.
export function notDrawn(design, shape, spots) {
  const found = whichSpots(spots, shape), others = (spots || []).filter((x) => !Object.values(found).includes(x)), out = [];
  for (const l of design.layers) {
    if (l.kind === 'clear' && l.spot === 'sponsor' && !others.some((x) => x.enabled && /sponsor/i.test(x.name))) out.push(NO_SPONSOR);
    if (l.kind === 'picture' && ['crest', 'shoulders', 'left-shoulder', 'right-shoulder'].includes(l.spot) && !spotsFor(l, found).length) out.push(noPlace(l));
  }
  return out;
}

// -> {base, colour, replaced, missing, skipped}. base: the cloth with the design's own pictures; colour: base with the kept game logos.
// replaced: the branding layers whose game logo has to be emptied, the design's picture being in the cloth instead. missing:
// files the design names that were not given (their spot keeps the game's logo).
export function paint(design, look, { size, shape, regions = null, start = null, pictures = {}, spots = [], logos = {} }) {
  const colour = coloursOf(design, look);
  if (!shape || shape.size !== size) throw new Error('The shape was measured at another size.');
  const n = size * size, buf = new Float32Array(n * 3);
  if (design.start.kind === 'jersey') {
    if (!start || start.length !== n * 4) throw new Error("This design paints over the jersey's own sheet, and none of the right size was given.");
    for (let i = 0; i < n; i++) { buf[i * 3] = start[i * 4]; buf[i * 3 + 1] = start[i * 4 + 1]; buf[i * 3 + 2] = start[i * 4 + 2]; }
  } else {
    const main = colour('main');
    for (let i = 0; i < n; i++) { buf[i * 3] = main[0]; buf[i * 3 + 1] = main[1]; buf[i * 3 + 2] = main[2]; }
  }

  const found = whichSpots(spots, shape), taken = new Set(), missing = [], skipped = [];
  const parted = regions && regions.length === n ? regions : null;
  for (const layer of design.layers) {
    if (layer.kind === 'fill') fillPart(buf, shape, regions, layer.part, colour(layer.colour));
    else if (layer.kind === 'stripe') stripe(buf, shape, layer, colour, parted);
    else if (layer.kind === 'line') lengthwise(buf, shape, layer, colour, parted);
    else if (layer.kind === 'clear') {                    // the team's logo comes off, and nothing takes its place
      const known = Object.values(found), others = (spots || []).filter((x) => !known.includes(x));
      const off = layer.spot === 'marks' ? others : layer.spot === 'sponsor' ? others.filter((x) => /sponsor/i.test(x.name)) : spotsFor(layer, found);
      if (layer.spot === 'sponsor' && !off.some((x) => x.enabled)) skipped.push(NO_SPONSOR);
      for (const s of off) if (s.enabled) taken.add(s);
    }
    else {
      if (!pictures || !Object.hasOwn(pictures, layer.file)) { if (!missing.includes(layer.file)) missing.push(layer.file); continue; }
      const picture = checkPicture(pictures[layer.file]), scale = layer.scale ?? 1;
      if (layer.spot === 'left-sleeve' || layer.spot === 'right-sleeve') { onSleeve(buf, shape, layer, picture); continue; }
      if (layer.spot === 'free') {
        const dw = layer.width * scale * size;
        stamp(buf, size, picture, layer.x * size, layer.y * size, dw, dw * picture.h / picture.w, layer.turn || 0);
        continue;
      }
      const places = spotsFor(layer, found);
      if (!places.length) skipped.push(noPlace(layer));
      for (const s of places) {
        // as large as fits the spot's box, keeping the picture's own shape
        const k = Math.min(s.w * scale * size / picture.w, s.h * scale * size / picture.h);
        stamp(buf, size, picture, s.x * size, s.y * size, picture.w * k, picture.h * k, s.turn + 180);
        taken.add(s);
      }
    }
  }

  // the kept logos, as the game stamps them. A layer that has to be emptied for one spot cannot draw its other spots any more,
  // so the logo goes into the cloth there.
  const replaced = [...new Set([...taken].map((s) => s.layer))].sort((a, b) => a - b);
  const logoOn = (into, s) => stamp(into, size, checkPicture(logos[s.layer]), s.x * size, s.y * size, s.w * size, s.h * size, s.turn + 180);
  const kept = (spots || []).filter((s) => drawable(s) && s.enabled && !taken.has(s) && logos && Object.hasOwn(logos, s.layer));
  for (const s of kept) if (replaced.includes(s.layer)) logoOn(buf, s);
  const top = buf.slice();
  for (const s of kept) if (!replaced.includes(s.layer)) logoOn(top, s);
  return { base: toRgba(buf, n), colour: toRgba(top, n), replaced, missing, skipped };
}

// --- the lettering ------------------------------------------------------------------------------------------------------
const light = (r, g, b) => 0.299 * r + 0.587 * g + 0.114 * b;
const apart = (p, i, c) => (p[i] - c[0]) * (p[i] - c[0]) + (p[i + 1] - c[1]) * (p[i + 1] - c[1]) + (p[i + 2] - c[2]) * (p[i + 2] - c[2]);

// The one or two colours inside the see-through shape of a font sheet, the fill (the inner one) first.
function fontColours(rgba, w, h) {
  const bins = new Map();
  let inside = 0;
  for (let i = 0; i < rgba.length; i += 4) {
    if (rgba[i + 3] < 250) continue;
    const key = (rgba[i] >> 4) << 8 | (rgba[i + 1] >> 4) << 4 | rgba[i + 2] >> 4;
    let bin = bins.get(key);
    if (!bin) bins.set(key, bin = [0, 0, 0, 0]);
    bin[0] += rgba[i]; bin[1] += rgba[i + 1]; bin[2] += rgba[i + 2]; bin[3]++; inside++;
  }
  if (!inside) return [];
  const all = [...bins.values()].sort((a, b) => b[3] - a[3]).map((b) => ({ c: [b[0] / b[3], b[1] / b[3], b[2] / b[3]], n: b[3] }));
  const first = all[0].c, far = all.find((b) => apart(b.c, 0, first) > 48 * 48);
  if (!far) return [first];
  let centres = [first, far.c];
  for (let round = 0; round < 4; round++) {
    const sums = [[0, 0, 0, 0], [0, 0, 0, 0]];
    for (const { c, n } of all) {
      const s = sums[apart(c, 0, centres[1]) < apart(c, 0, centres[0]) ? 1 : 0];
      s[0] += c[0] * n; s[1] += c[1] * n; s[2] += c[2] * n; s[3] += n;
    }
    centres = sums.map((s, i) => (s[3] ? [s[0] / s[3], s[1] / s[3], s[2] / s[3]] : centres[i]));
    if (sums[1][3] < inside * 0.03 || sums[0][3] < inside * 0.03) return [centres[sums[1][3] > sums[0][3] ? 1 : 0]];
  }
  // the edge is the colour that more often lies beside the outside of the shape
  const total = [0, 0], rim = [0, 0], step = Math.max(2, Math.round(w / 256));
  const out = (x, y) => x < 0 || y < 0 || x >= w || y >= h || rgba[(y * w + x) * 4 + 3] < 128;
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const i = (y * w + x) * 4;
      if (rgba[i + 3] < 250) continue;
      const k = apart(rgba, i, centres[1]) < apart(rgba, i, centres[0]) ? 1 : 0;
      total[k]++;
      if (out(x - step, y) || out(x + step, y) || out(x, y - step) || out(x, y + step)) rim[k]++;
    }
  }
  return rim[0] / total[0] > rim[1] / total[1] ? [centres[1], centres[0]] : centres;
}

// How far inside the see-through shape each pixel is, in fifths of a pixel (5 across, 7 on a slant).
function insideBy(rgba, w, h) {
  const d = new Int32Array(w * h).map((_, i) => (rgba[i * 4 + 3] < 128 ? 0 : 1e6));
  const near = (i, x, y, step) => { const v = x < 0 || y < 0 || x >= w || y >= h ? 0 : d[y * w + x]; if (v + step < d[i]) d[i] = v + step; };
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const i = y * w + x; if (d[i]) { near(i, x - 1, y, 5); near(i, x, y - 1, 5); near(i, x - 1, y - 1, 7); near(i, x + 1, y - 1, 7); } }
  for (let y = h - 1; y >= 0; y--) for (let x = w - 1; x >= 0; x--) { const i = y * w + x; if (d[i]) { near(i, x + 1, y, 5); near(i, x, y + 1, 5); near(i, x + 1, y + 1, 7); near(i, x - 1, y + 1, 7); } }
  return d;
}

// Where the font sheet of every kit has what, in 2048ths: the alphabet for names above 384, the large digits below it down to 1472 and
// left of 1600, then the captain's letters and the small digits of the sleeves.
const NAME_ROWS = 384, BIG_ROWS = 1472, BIG_COLUMNS = 1600, BANDS = { big: [12, 10], small: [9, 7] };     // [edge, line] wide

// `line`: two edges made from the letters' shape, edge outside, line inside it, then the fill. `name`: the alphabet in one colour.
function bandLetters(out, rgba, w, h, letters, colour) {
  const inside = letters.line === undefined ? null : insideBy(rgba, w, h);
  const fill = colour(letters.fill), edge = letters.edge === undefined ? fill : colour(letters.edge);
  const line = inside && colour(letters.line), name = letters.name === undefined ? null : colour(letters.name);
  const unit = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);
  for (let y = 0; y < h; y++) {
    const row = (y + 0.5) * 2048 / h;
    for (let x = 0; x < w; x++) {
      const i = (y * w + x) * 4;
      if (row < NAME_ROWS && name) { for (let c = 0; c < 3; c++) out[i + c] = name[c]; continue; }
      if (!inside) continue;
      const size = row < BIG_ROWS && (x + 0.5) * 2048 / w < BIG_COLUMNS ? 'big' : 'small', k = w / 2048;
      const e = letters.edgeWidth === undefined ? BANDS[size][0] : letters.edgeWidth * 2.048 * BANDS[size][0] / BANDS.big[0];
      const l = letters.lineWidth === undefined ? BANDS[size][1] : letters.lineWidth * 2.048 * BANDS[size][1] / BANDS.big[1];
      const d = inside[y * w + x] / 5 - 0.5;
      const outer = unit(e * k - d + 0.5), band = unit((e + l) * k - d + 0.5);
      for (let c = 0; c < 3; c++) {
        const v = fill[c] + (line[c] - fill[c]) * band;
        out[i + c] = v + (edge[c] - v) * outer + 0.5;
      }
    }
  }
  return out;
}

// font: the font sheet {w, h, rgba}. -> its RGBA in the design's lettering colours; small shading (the dot pattern) is kept as
// lightness, the see-through part as it is. A design without `letters` leaves the sheet as it is.
export function paintLetters(design, look, font) {
  if (design.letters && design.letters.sleeve !== undefined) {        // the small numbers of the sleeves, painted with their own fill
    const { sleeve, ...rest } = design.letters, out = paintLetters({ ...design, letters: rest }, look, font);
    const small = paintLetters({ ...design, letters: { ...rest, fill: sleeve } }, look, font), from = Math.ceil(BIG_ROWS * font.h / 2048) * font.w * 4;
    out.set(small.subarray(from), from);
    return out;
  }
  const colour = coloursOf(design, look), { w, h, rgba } = checkPicture(font), out = new Uint8Array(rgba);
  if (!design.letters) return out;
  const more = design.letters.line !== undefined || design.letters.name !== undefined;
  const [from, rim] = fontColours(rgba, w, h);
  if (!from) return out;
  const fill = colour(design.letters.fill), edge = design.letters.edge === undefined ? fill : colour(design.letters.edge);
  const way = rim ? [rim[0] - from[0], rim[1] - from[1], rim[2] - from[2]] : null;
  const length = way ? way[0] * way[0] + way[1] * way[1] + way[2] * way[2] : 1;
  for (let i = 0; i < rgba.length; i += 4) {
    const r = rgba[i], g = rgba[i + 1], b = rgba[i + 2];
    let t = way ? ((r - from[0]) * way[0] + (g - from[1]) * way[1] + (b - from[2]) * way[2]) / length : 0;
    t = t < 0 ? 0 : t > 1 ? 1 : t;
    let shade = light(r, g, b) - (way ? light(from[0] + way[0] * t, from[1] + way[1] * t, from[2] + way[2] * t) : light(...from));
    shade = shade < -40 ? -40 : shade > 40 ? 40 : shade;
    for (let c = 0; c < 3; c++) {
      const v = fill[c] + (edge[c] - fill[c]) * t + shade;
      out[i + c] = v < 0 ? 0 : v > 255 ? 255 : v + 0.5;
    }
  }
  return more ? bandLetters(out, rgba, w, h, design.letters, colour) : out;
}

// --- closer and lower name and numbers ----------------------------------------------------------------------------------
// Every character has a cell of its own on the font sheet, in 2048ths: [x, y, width, height]. A place can be made narrower only if
// the characters are drawn wider in their cells by the same factor, so that each is as wide as before and they stand closer.
const nameCells = () => {
  const cells = [];
  for (const [y, row] of [[0, 'ABCDEFGHI_JKL_M_NO'], [192, 'PQRSTUV?W?XYZ?_-']]) {
    let x = 0;
    for (const c of row) {
      const width = y === 0 ? (c === 'I' || c === '_' ? 64 : 128) : (c === '?' || c === '-' || c === '_' ? 64 : 128);
      if (c !== '?' && c !== '_') cells.push([x, y, width, 192]);
      x += width;
    }
  }
  return cells;
};
const DIGIT_CELLS = Array.from({ length: 10 }, (_, d) => [(d % 5) * 320, d < 5 ? 448 : 960, 320, 512]);
const SQUEEZE = 0.85;                                   // the widest characters may end up this much of their drawn width, no less

// Where each cell's character is and how much wider it can be drawn inside it. -> [{x0, y0, cw, ch, from, to, room}] in pixels
function glyphs(cells, { w, h, rgba }) {
  const out = [], pad = w / 1024;
  for (const cell of cells) {
    const x0 = Math.round(cell[0] * w / 2048), y0 = Math.round(cell[1] * h / 2048), cw = Math.round(cell[2] * w / 2048), ch = Math.round(cell[3] * h / 2048);
    let from = cw, to = 0;
    for (let y = y0; y < y0 + ch && y < h; y++) for (let x = 0; x < cw; x++) if (rgba[(y * w + x0 + x) * 4 + 3] > 16) { if (x < from) from = x; if (x + 1 > to) to = x + 1; }
    if (to > from) out.push({ x0, y0, cw, ch, from, to, room: Math.max(1, (cw - 2 * pad) / (to - from)) });
  }
  return out;
}
const safest = (list) => Math.floor(Math.max(0, Math.min(LIMITS.closer[1], ...list.map((g) => 1 - SQUEEZE / g.room))) * 1000) / 1000;

// How much closer the digits and the letters of this font sheet can go for what the design asks. -> {closer, nameCloser, said}
export function lettering(design, font) {
  const l = design.letters || {}, said = [], out = {};
  for (const [key, cells, words] of [['closer', DIGIT_CELLS, 'Digits'], ['nameCloser', nameCells(), 'Letters']]) {
    const want = l[key] || 0;
    const most = want && font ? safest(glyphs(cells, font)) : 0;
    out[key] = Math.min(want, most);
    if (want > out[key]) said.push(`${words} closer was held at ${out[key]}: more would make the widest ones clearly narrower than the game draws them.`);
  }
  return { ...out, said };
}

// The font sheet with its big digits and its letters drawn wider for `closer` and `nameCloser`. -> RGBA (the same when neither is asked)
export function widenLetters(font, design) {
  const { w, rgba } = checkPicture(font), out = new Uint8Array(rgba), got = lettering(design, font), pad = w / 1024;
  for (const [closer, cells] of [[got.closer, DIGIT_CELLS], [got.nameCloser, nameCells()]]) {
    if (!(closer > 0)) continue;
    for (const g of glyphs(cells, font)) {
      const by = Math.min(1 / (1 - closer), g.room), wide = (g.to - g.from) * by, middle = (g.from + g.to) / 2;
      const at = Math.max(pad + wide / 2, Math.min(g.cw - pad - wide / 2, g.cw / 2 + (middle - g.cw / 2) * by));
      for (let y = g.y0; y < g.y0 + g.ch && y < font.h; y++) {
        for (let x = 0; x < g.cw; x++) {
          const from = Math.max(0, Math.min(g.cw - 1, middle + (x + 0.5 - at) / by - 0.5));
          const a = Math.floor(from), b = Math.min(g.cw - 1, a + 1), t = from - a;
          const i = (y * w + g.x0 + x) * 4, p = (y * w + g.x0 + a) * 4, q = (y * w + g.x0 + b) * 4;
          const pa = rgba[p + 3] * (1 - t), qa = rgba[q + 3] * t, alpha = pa + qa;
          for (let c = 0; c < 3; c++) out[i + c] = alpha ? (rgba[p + c] * pa + rgba[q + c] * qa) / alpha + 0.5 : rgba[p + c] * (1 - t) + rgba[q + c] * t + 0.5;
          out[i + 3] = alpha + 0.5;
        }
      }
    }
  }
  return out;
}

// The 3D view's places of name and numbers, moved and narrowed. places: {nameDown, numberDown (cm), closer, nameCloser};
// perCm: {name, number_back}: how much of the sheet's height (with its sign, y from the top) is one cm up on the player.
export function movedSpots(spots, places, perCm) {
  const how = { name: ['nameDown', 'nameCloser'], number_back: ['numberDown', 'closer'] };
  return spots.map((s) => {
    const [down, closer] = how[s.name] || [], move = (places[down] || 0) * ((perCm || {})[s.name] || 0), narrow = places[closer] || 0;
    return move || narrow ? { ...s, y: s.y - move, fx: s.fx * (1 - narrow) } : s;
  });
}

// --- pants and socks ---------------------------------------------------------------------------------------------------
const PANT_STRIPE = 4, PANT_SLICE = 0.04;                    // cm wide when not said; metres of leg in one slice
const SOCK_MIDDLE = 0.73, SOCK_MOST = 0.25;                  // where the sleeves' stripes go: parts of the sheet's height from its top

const flat = (n, c) => { const buf = new Float32Array(n * 3); for (let i = 0; i < n; i++) buf.set(c, i * 3); return buf; };

// The side stripe: round each leg's outer side, found from the model slice by slice.
function sideStripe(buf, parts, size, line, colour) {
  const slices = new Map();
  const key = (x, y) => (x > 0 ? 1 : -1) * (Math.floor(y / PANT_SLICE) + 1000);
  for (const { pos } of parts) {
    for (let i = 0; i < pos.length; i += 3) {
      const k = key(pos[i], pos[i + 1]), ax = Math.abs(pos[i]), z = pos[i + 2];
      let box = slices.get(k);
      if (!box) slices.set(k, box = [ax, ax, z, z]);
      if (ax < box[0]) box[0] = ax; if (ax > box[1]) box[1] = ax; if (z < box[2]) box[2] = z; if (z > box[3]) box[3] = z;
    }
  }
  const { pos, covered } = rasterize(parts, size), src = bleed(covered, size, Math.max(3, Math.ceil(size / 256)));
  const half = (line.width ?? PANT_STRIPE) / 2, e = line.edge !== undefined ? line.edgeWidth || 0 : 0;
  const c = colour(line.colour), edge = e > 0 ? colour(line.edge) : null, soft = 70 / size;
  const unit = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);
  for (let i = 0; i < src.length; i++) {
    const j = src[i];
    if (j < 0) continue;
    const x = pos[j * 3], at = key(x, pos[j * 3 + 1]);
    let box = slices.get(at);
    for (let k = 1; !box && k <= 3; k++) box = slices.get(at + k) || slices.get(at - k);    // a slice with no corner of the model in it
    if (!box || !(Math.abs(x) > (box[0] + box[1]) / 2)) continue;
    const far = Math.abs(pos[j * 3 + 2] - (box[2] + box[3]) / 2) * 100;
    if (edge) { const a = unit((half + e - far) / soft + 0.5); if (a > 0) blend(buf, i, edge, a); }
    const a = unit((half - far) / soft + 0.5);
    if (a > 0) blend(buf, i, c, a);
  }
}

// Level bands across the whole sheet. from: cm above the sock's lower end, which the sheet has at its largest V.
function sockBands(buf, parts, size, design, socks, colour) {
  let lowV = Infinity, highV = -Infinity, lowY = Infinity, highY = -Infinity;
  for (const { pos, uv } of parts) {
    for (let i = 0; i < pos.length / 3; i++) {
      const y = pos[i * 3 + 1], v = uv[i * 2 + 1];
      if (y < lowY) lowY = y; if (y > highY) highY = y; if (v < lowV) lowV = v; if (v > highV) highV = v;
    }
  }
  if (!(highY > lowY && highV > lowV)) return;
  let px = (highV - lowV) * size / ((highY - lowY) * 100), bottom = Math.min(1, highV) * size;
  let bands = socks.stripes;
  if (bands === undefined || bands === 'sleeves') {
    bands = design.layers.filter((l) => l.kind === 'stripe' && l.place === 'sleeves');
    if (!bands.length) return;
    const edges = bands.map((b) => (b.edge !== undefined ? b.edgeWidth || 0 : 0));
    const low = Math.min(...bands.map((b, i) => b.from - edges[i])), high = Math.max(...bands.map((b, i) => b.from + b.width + edges[i]));
    if ((high - low) * px > SOCK_MOST * size) px = SOCK_MOST * size / (high - low);
    bottom = SOCK_MIDDLE * size + (low + high) / 2 * px;
  }
  const unit = (v) => (v < 0 ? 0 : v > 1 ? 1 : v);
  for (const b of bands) {
    const e = b.edge !== undefined ? b.edgeWidth || 0 : 0, c = colour(b.colour), edge = e > 0 ? colour(b.edge) : null;
    for (let y = 0; y < size; y++) {
      const cm = (bottom - (y + 0.5)) / px;
      const cover = (lo, hi) => unit((cm - lo) * px + 0.5) * unit((hi - cm) * px + 0.5);
      const outer = edge ? cover(b.from - e, b.from + b.width + e) : 0, inner = cover(b.from, b.from + b.width);
      if (!(outer > 0 || inner > 0)) continue;
      for (let x = 0; x < size; x++) {
        if (outer > 0) blend(buf, y * size + x, edge, outer);
        if (inner > 0) blend(buf, y * size + x, c, inner);
      }
    }
  }
}

// The design's `gear` in one look. pant: {parts, size, spot} and sock: {parts, size}, parts being the model's pieces and spot the pants'
// own place for a team logo; either may be left out. -> {pant, sock}: RGBA of the sheet without the game's logos, or null.
export function paintGear(design, look, { pant = null, sock = null, pictures = {} }) {
  const colour = coloursOf(design, look), gear = design.gear || {}, out = { pant: null, sock: null };
  if (gear.pants && pant && pant.parts.length) {
    const { parts, size, spot } = pant, buf = flat(size * size, colour(gear.pants.colour));
    if (gear.pants.stripe) sideStripe(buf, parts, size, gear.pants.stripe, colour);
    const crest = design.layers.find((l) => l.kind === 'picture' && l.spot === 'crest');
    if (gear.pants.logos === 'crest' && spot && crest && Object.hasOwn(pictures, crest.file)) {
      const picture = checkPicture(pictures[crest.file]), k = Math.min(spot.w * size / picture.w, spot.h * size / picture.h);
      stamp(buf, size, picture, spot.x * size, spot.y * size, picture.w * k, picture.h * k, spot.turn + 180);
    }
    out.pant = toRgba(buf, size * size);
  }
  if (gear.socks && sock && sock.parts.length) {
    const { parts, size } = sock, buf = flat(size * size, colour(gear.socks.colour));
    sockBands(buf, parts, size, design, gear.socks, colour);
    out.sock = toRgba(buf, size * size);
  }
  return out;
}

// --- what the Studio starts from ---------------------------------------------------------------------------------------------------
const COLOURS_AT_FIRST = {
  home: { main: '#0B1F33', second: '#5FB7A8', trim: '#F4F1E6' },
  away: { main: '#F4F1E6', second: '#0B1F33', trim: '#5FB7A8' },
  third: { main: '#5FB7A8', second: '#0B1F33', trim: '#F4F1E6' },
};
// a stripe's or a letter's edge: a colour, or '' for none (then the design has no `edge` at all)
export function withEdge(layer, colour) {
  const { edge, edgeWidth, ...rest } = layer;
  return colour ? { ...rest, edge: colour, edgeWidth: edgeWidth || 1 } : rest;
}
export const band = (place, from, width, edge = 'trim') => withEdge({ kind: 'stripe', place, from, width, colour: 'second' }, edge);
export const STARTS = [
  ['One band', () => [band('body', 9, 6), band('sleeves', 14, 6)]],
  ['Three stripes', () => [6, 11, 16].flatMap((cm) => [band('body', cm, 3, ''), band('sleeves', cm + 4, 3, '')])],
  ['Shoulders', () => [{ kind: 'fill', part: 'yoke', colour: 'second' }, band('body', 5, 5), band('sleeves', 9, 5)]],
  ['Plain', () => []],
];
export function blank(name, make, layers = []) {
  return { format: 'overtime-nhl24-jersey', version: 1, name, make, start: { kind: 'blank' }, colours: JSON.parse(JSON.stringify(COLOURS_AT_FIRST)),
    layers, letters: { fill: 'trim', edge: 'second' } };
}
