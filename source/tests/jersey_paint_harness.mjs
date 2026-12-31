// The jersey painter (web/js/jersey-paint.js) on a made-up jersey: node jersey_paint_harness.mjs <jersey-paint.js> <scenario>
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { pathToFileURL } from 'node:url';

const P = await import(pathToFileURL(process.argv[2]).href);
const SIZE = 256, R = 0.2, HEM = 1.0, TALL = 0.8, ARM = 0.35, THICK = 0.08, DOWN = 0.35;

// --- the made-up jersey: a tube body (front in the sheet's lower half, back in the upper half upside down), two tube sleeves and
// a neck band of its own
function grid(nu, nv, at) {
  const pos = [], uv = [], idx = [];
  for (let j = 0; j <= nv; j++) for (let i = 0; i <= nu; i++) { const [p, t] = at(i / nu, j / nv); pos.push(...p); uv.push(...t); }
  for (let j = 0; j < nv; j++) for (let i = 0; i < nu; i++) {
    const a = j * (nu + 1) + i, b = a + 1, c = a + nu + 1;
    idx.push(a, b, c, b, c + 1, c);
  }
  return { piece: 'jersey', pos: Float32Array.from(pos), uv: Float32Array.from(uv), idx: Uint32Array.from(idx) };
}
const around = (turn, radius) => [radius * Math.sin(turn), radius * Math.cos(turn)];
const front = grid(24, 16, (s, t) => { const [x, z] = around((s - 0.5) * Math.PI, R); return [[x, HEM + t * TALL, z], [0.3 + 0.4 * s, 0.95 - 0.4 * t]]; });
const back = grid(24, 16, (s, t) => { const [x, z] = around(Math.PI * (1.5 - s), R); return [[x, HEM + t * TALL, z], [0.3 + 0.4 * s, 0.05 + 0.4 * t]]; });
const sleeve = (side) => grid(20, 24, (s, t) => {                   // s: shoulder to cuff, t: round it
  const dx = Math.cos(DOWN), dy = -Math.sin(DOWN), turn = (t - 0.5) * 2 * Math.PI, q = THICK * Math.sin(turn);
  return [[side * (R + s * ARM * dx - q * dy), 1.65 + s * ARM * dy + q * dx, THICK * Math.cos(turn)],
    [side > 0 ? 0.74 + 0.24 * s : 0.26 - 0.24 * s, 0.35 + 0.3 * t]];
});
const neck = grid(16, 2, (s, t) => { const [x, z] = around(s * 2 * Math.PI, 0.07); return [[x, 1.82 + 0.02 * t, z], [0.05 + 0.15 * s, 0.82 + 0.06 * t]]; });
const PIECES = [front, back, sleeve(1), sleeve(-1), neck];

const shape = P.measure([...PIECES, { piece: 'pant', pos: new Float32Array([9, 9, 9]), uv: new Float32Array(2), idx: new Uint32Array(0) }], SIZE);
// the parts: a block of the front for each number 2 to 7, the rest body
const BLOCK = { gussets: 2, yoke: 3, sides: 4, 'collar-ends': 5, insert: 6, collar: 7 };
const regions = new Uint8Array(SIZE * SIZE).fill(1);
for (let n = 2; n <= 7; n++) for (let y = 145; y < 160; y++) for (let x = 82 + (n - 2) * 15; x < 92 + (n - 2) * 15; x++) regions[y * SIZE + x] = n;

const picture = (w, h, colour) => {
  const rgba = new Uint8Array(w * h * 4);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) { const c = colour((x + 0.5) / w, (y + 0.5) / h); if (c) rgba.set([...c, 255], (y * w + x) * 4); }
  return { w, h, rgba };
};
const F = picture(64, 64, (u, v) => ((u > 0.2 && u < 0.4 && v > 0.1 && v < 0.9) || (u >= 0.4 && u < 0.8 && v > 0.1 && v < 0.3) || (u >= 0.4 && u < 0.7 && v > 0.45 && v < 0.6) ? [255, 0, 0] : null));
const spot = (name, layer, turn, w, x, y, enabled = true) => ({ name, layer, enabled, turn, w, h: w, x, y });
const SPOTS = [spot('mainlogo', 0, 180, 0.2, 0.5, 0.75), spot('shield', 1, 180, 0.03, 0.5, 0.57), spot('left_shoulder', 2, 270, 0.08, 0.79, 0.5),
  spot('right_shoulder', 3, 90, 0.08, 0.21, 0.5), spot('sponsor', 4, 180, 0.06, 0.4, 0.62), spot('small_back', 5, 0, 0.04, 0.5, 0.35)];
const logo = (c) => picture(32, 32, () => c);
const LOGOS = { 0: logo([1, 2, 3]), 1: logo([10, 200, 10]), 2: logo([200, 10, 200]), 3: logo([9, 9, 200]), 4: logo([200, 200, 9]) };

const COLOURS = { main: '#102030', second: '#40a0c0', trim: '#f0e0d0' };
const design = (layers, more = {}) => ({
  format: 'overtime-nhl24-jersey', version: 1, name: 'Made up', make: 'adidas', start: { kind: 'blank' },
  colours: { home: COLOURS, away: { main: '#ffffff', second: '#000000', trim: '#808080', fourth: '#123456' } }, layers, ...more,
});
const paint = (layers, args = {}, more = {}, look = 'home') => P.paint(design(layers, more), look, { size: SIZE, shape, regions, spots: SPOTS, logos: LOGOS, ...args });
const rgb = (sheet, x, y) => [...sheet.subarray((y * SIZE + x) * 4, (y * SIZE + x) * 4 + 3)];
const at = (sheet, u, v) => rgb(sheet, Math.floor(u * SIZE), Math.floor(v * SIZE));
const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const [MAIN, SECOND, TRIM] = ['main', 'second', 'trim'].map((k) => hex(COLOURS[k]));
const near = (got, want, by = 2) => assert.ok(got.every((v, i) => Math.abs(v - want[i]) <= by), `${got} is not ${want}`);
const stripe = (place, from, width, more = {}) => ({ kind: 'stripe', place, from, width, colour: 'second', ...more });
const shot = (spotName, file = 'f.png', more = {}) => ({ kind: 'picture', spot: spotName, file, ...more });

// the rows of the sheet the body stripe covers in one column
const rows = (sheet, x, from, to) => { const got = []; for (let y = from; y < to; y++) if (rgb(sheet, x, y)[1] > 96) got.push(y); return got; };

const SCENARIOS = {
  body_stripe() {
    const { base } = paint([stripe('body', 20, 10)]);
    const cm = SIZE * 0.4 / 80;                                     // sheet rows for one cm of height
    let first = null;
    for (let x = 79; x <= 177; x++) {                               // the front, side seam to side seam
      const got = rows(base, x, 141, 243);
      first ||= got;
      assert.deepEqual(got, first, `column ${x} of the front is not level`);
      assert.deepEqual(rows(base, x, 13, 115), got.map((y) => SIZE - 1 - y).reverse(), `column ${x} of the back`);
    }
    assert.ok(Math.abs(first[0] - (0.95 * SIZE - 30 * cm)) <= 1.5 && Math.abs(first.at(-1) - (0.95 * SIZE - 20 * cm)) <= 1.5, `${first}`);
    // the sleeves have no body stripe
    for (let x = 192; x < 248; x++) near(rgb(base, x, 128), MAIN);
  },
  sleeve_stripes() {
    const { base } = paint([stripe('sleeves', 5, 6)]);
    assert.ok(Math.abs(shape.cuff * 100 - 32) < 9, `sleeve length ${shape.cuff}`);
    const span = (x0, x1, y) => { const got = []; for (let x = x0; x < x1; x++) if (rgb(base, x, y)[1] > 96) got.push(x); return got; };
    const cm = SIZE * 0.24 / (ARM * 100);
    for (let y = 92; y <= 164; y += 8) {
      const right = span(190, 251, y), left = span(5, 66, y);
      assert.deepEqual(right, left.map((x) => SIZE - 1 - x).reverse(), `the arms differ in row ${y}`);
      assert.ok(Math.abs(right[0] - (0.98 * SIZE - 11 * cm)) <= 2 && Math.abs(right.at(-1) - (0.98 * SIZE - 5 * cm)) <= 2, `row ${y}: ${right}`);
    }
    for (let y = 13; y < 243; y++) near(at(base, 0.5, y / SIZE), MAIN);
  },
  edges() {
    const { base } = paint([stripe('body', 20, 10, { edge: 'trim', edgeWidth: 3 })]);
    const column = Array.from({ length: 70 }, (_, k) => rgb(base, 128, 160 + k).join());
    const bands = column.filter((c, i) => c !== column[i - 1] && [MAIN, SECOND, TRIM].some((w) => c === w.join()));
    assert.deepEqual(bands, [MAIN, TRIM, SECOND, TRIM, MAIN].map(String));
    // an edge width without an edge colour, and an edge colour without a width, paint no edge
    for (const more of [{ edgeWidth: 3 }, { edge: 'trim' }]) assert.deepEqual(paint([stripe('body', 20, 10, more)]).base, paint([stripe('body', 20, 10)]).base);
    // from the hem: solid right to the hem
    near(at(paint([stripe('body', 0, 6)]).base, 0.5, 242.5 / SIZE), SECOND);
  },
  fills() {
    const count = (part) => {
      const { base } = paint([{ kind: 'fill', part, colour: '#ff00ff' }]);
      let n = 0;
      for (let i = 0; i < SIZE * SIZE; i++) {
        const hit = base[i * 4] === 255 && base[i * 4 + 2] === 255;
        const j = shape.src[i];
        const want = part === 'all' || (j >= 0 && (part === 'sleeves' ? shape.sleeve[j] : part === 'neck' ? shape.neck[j] : regions[i] === (part === 'body' ? 1 : BLOCK[part])));
        assert.equal(hit, !!want, `${part} at ${i % SIZE},${Math.floor(i / SIZE)}`);
        n += hit;
      }
      return n;
    };
    for (const part of P.PARTS) assert.ok(count(part) > 50, `${part} is empty`);
    assert.equal(count('all'), SIZE * SIZE);
    const painted = paint([{ kind: 'fill', part: 'neck', colour: 'trim' }, { kind: 'fill', part: 'sleeves', colour: 'second' }]).base;
    near(at(painted, 0.12, 0.85), TRIM); near(at(painted, 0.9, 0.5), SECOND); near(at(painted, 0.1, 0.5), SECOND); near(at(painted, 0.5, 0.8), MAIN);
    // the seam bleed: a few pixels past the island are painted as its edge
    near(rgb(painted, 226, 87), SECOND); near(rgb(painted, 226, 80), MAIN);
  },
  crest_not_mirrored() {
    const { base, colour, replaced } = paint([shot('crest')], { pictures: { 'f.png': F } });
    const crest = (sheet, u, v) => rgb(sheet, Math.floor((0.4 + 0.2 * u) * SIZE), Math.floor((0.65 + 0.2 * v) * SIZE));
    for (const sheet of [base, colour]) {
      near(crest(sheet, 0.3, 0.5), [255, 0, 0]); near(crest(sheet, 0.6, 0.2), [255, 0, 0]);
      near(crest(sheet, 0.7, 0.8), MAIN); near(crest(sheet, 0.1, 0.2), MAIN);
    }
    assert.deepEqual(replaced, [0]);
  },
  shoulders() {
    const found = P.whichSpots(SPOTS, shape);
    assert.equal(found.crest.name, 'mainlogo');
    assert.equal(found['left-shoulder'].name, 'left_shoulder');
    assert.equal(found['right-shoulder'].name, 'right_shoulder');
    assert.deepEqual(P.whichSpots([], shape), { crest: null, 'left-shoulder': null, 'right-shoulder': null });
    const { base, replaced } = paint([shot('shoulders')], { pictures: { 'f.png': F } });
    // the stem of the F: the left one is turned a quarter counter-clockwise (270 + 180), the right one a quarter clockwise
    const on = (name, u, v) => { const s = SPOTS.find((q) => q.name === name); return rgb(base, Math.floor((s.x + (u - 0.5) * s.w) * SIZE), Math.floor((s.y + (v - 0.5) * s.h) * SIZE)); };
    near(on('left_shoulder', 0.5, 0.7), [255, 0, 0], 40);             // the stem lies along the bottom
    near(on('right_shoulder', 0.5, 0.3), [255, 0, 0], 40);            // and along the top
    near(on('left_shoulder', 0.5, 0.15), MAIN, 40); near(on('right_shoulder', 0.5, 0.85), MAIN, 40);
    assert.deepEqual(replaced, [2, 3]);
    assert.deepEqual(paint([shot('left-shoulder')], { pictures: { 'f.png': F } }).replaced, [2]);
  },
  logos() {
    const { base, colour, replaced, missing } = paint([shot('crest')], { pictures: { 'f.png': F } });
    for (const [s, c] of [[SPOTS[1], [10, 200, 10]], [SPOTS[2], [200, 10, 200]], [SPOTS[4], [200, 200, 9]]]) {
      near(at(colour, s.x, s.y), c); near(at(base, s.x, s.y), MAIN);
    }
    assert.notDeepEqual(at(colour, 0.5, 0.75), [1, 2, 3]);              // the game's crest is not drawn
    assert.deepEqual([replaced, missing], [[0], []]);
    const none = paint([shot('crest', 'gone.png')], { pictures: {} });
    assert.deepEqual([none.replaced, none.missing], [[], ['gone.png']]);
    near(at(none.colour, 0.5, 0.75), [1, 2, 3]);
    // a switched-off spot shows nothing
    near(at(paint([], { spots: [{ ...SPOTS[4], enabled: false }] }).colour, 0.4, 0.62), MAIN);
    // two spots of one layer, one replaced: the other keeps its logo in the cloth, the layer being emptied
    const shared = SPOTS.map((s) => (s.name === 'sponsor' ? { ...s, layer: 0 } : s));
    near(at(paint([shot('crest')], { pictures: { 'f.png': F }, spots: shared }).base, 0.4, 0.62), [1, 2, 3]);
    // later layers cover a picture; a free picture goes where it is put
    near(at(paint([shot('crest'), { kind: 'fill', part: 'all', colour: 'trim' }], { pictures: { 'f.png': F } }).base, 0.46, 0.75), TRIM);
    const free = paint([shot('free', 'f.png', { x: 0.5, y: 0.25, width: 0.2, turn: 180 })], { pictures: { 'f.png': F } });
    near(at(free.base, 0.54, 0.25), [255, 0, 0]); near(at(free.base, 0.44, 0.2), MAIN);
    assert.deepEqual(free.replaced, []);
    // a logo taken off leaves the cloth, and the others stay
    const bare = paint([{ kind: 'clear', spot: 'crest' }]);
    near(at(bare.colour, 0.5, 0.75), MAIN); assert.deepEqual(bare.replaced, [0]);
    near(at(bare.colour, SPOTS[1].x, SPOTS[1].y), [10, 200, 10]);
    const plain = paint([{ kind: 'clear', spot: 'crest' }, { kind: 'clear', spot: 'shoulders' }, { kind: 'clear', spot: 'marks' }]);
    assert.deepEqual(Buffer.from(plain.colour), Buffer.from(plain.base));
    for (const s of SPOTS) near(at(plain.colour, s.x, s.y), MAIN);
    assert.deepEqual(P.checkDesign({ ...P.blank('A', 'adidas'), layers: [{ kind: 'clear', spot: 'marks' }] }), []);
    assert.equal(P.checkDesign({ ...P.blank('A', 'adidas'), layers: [{ kind: 'clear', spot: 'free' }] }).length, 1);
  },
  scaling() {
    // a red dot on clear black, far smaller and larger than it is: every pixel is between the dot's red and the cloth
    const dot = picture(400, 400, (u, v) => ((u - 0.5) ** 2 + (v - 0.5) ** 2 < 0.16 ? [255, 0, 0] : null));
    const tiny = picture(5, 5, (u, v) => (u > 0.2 && u < 0.8 && v > 0.2 && v < 0.8 ? [255, 0, 0] : null));
    for (const p of [dot, tiny]) {
      const { base } = paint([{ kind: 'fill', part: 'all', colour: '#ffffff' }, shot('free', 'd.png', { x: 0.5, y: 0.5, width: 0.3, turn: 33 })], { pictures: { 'd.png': p } });
      let red = 0;
      for (let i = 0; i < SIZE * SIZE; i++) {
        assert.ok(base[i * 4] === 255 && Math.abs(base[i * 4 + 1] - base[i * 4 + 2]) <= 1, `a fringe: ${[...base.subarray(i * 4, i * 4 + 3)]}`);
        red += base[i * 4 + 1] < 8;
      }
      assert.ok(red > 500);
    }
    // area averaging: a checkerboard of single pixels made small is an even grey
    const checks = { w: 256, h: 256, rgba: new Uint8Array(256 * 256 * 4) };
    for (let y = 0; y < 256; y++) for (let x = 0; x < 256; x++) checks.rgba.set([...Array(3).fill((x + y) % 2 ? 255 : 0), 255], (y * 256 + x) * 4);
    const { base } = paint([shot('free', 'c.png', { x: 0.5, y: 0.5, width: 0.125 })], { pictures: { 'c.png': checks } });
    for (let y = 118; y < 138; y++) for (let x = 118; x < 138; x++) near(rgb(base, x, y), [128, 128, 128], 1);
  },
  fixed_bytes() {
    const layers = [{ kind: 'fill', part: 'body', colour: 'main' }, { kind: 'fill', part: 'yoke', colour: 'second' },
      stripe('body', 9, 6, { edge: 'trim', edgeWidth: 1 }), stripe('sleeves', 14, 6, { edge: 'trim', edgeWidth: 1 }), shot('crest'), shot('shoulders'),
      shot('free', 'f.png', { x: 0.45, y: 0.3, width: 0.1, turn: 17.5 })];
    const got = paint(layers, { pictures: { 'f.png': F } }), again = paint(layers, { pictures: { 'f.png': F } });
    assert.deepEqual(got, again);
    const sum = createHash('sha256').update(got.base).update(got.colour).digest('hex');
    console.log(sum);
    assert.equal(sum, FIXED);
  },
  as_before() {                                          // what ends below the armpit plane is painted to the byte as before the
    const low = [{ kind: 'fill', part: 'sleeves', colour: 'trim' }, { kind: 'fill', part: 'yoke', colour: 'second' },     // upper sleeve
      stripe('sleeves', 0, 6), stripe('sleeves', 12, 5, { edge: 'trim', edgeWidth: 1 }), stripe('sleeves', 26, 4), stripe('body', 60, 12),
      { kind: 'line', place: 'sleeves', at: 0, from: 0, to: 20, width: 2, colour: 'second' },
      { kind: 'line', place: 'sleeves', at: 135, from: 2, to: 18, width: 3, colour: 'main', edge: 'trim', edgeWidth: 1 },
      { kind: 'picture', spot: 'left-sleeve', file: 'f.png', from: 8, width: 8 }];
    const sum = createHash('sha256').update(paint(low, { pictures: { 'f.png': F } }).base).digest('hex');
    console.log(sum);
    assert.equal(sum, BEFORE);
  },
  upper_sleeve() {                                       // stripes and lines go on up past the armpit plane; fills do not
    const plain = paint([]).base, band = paint([stripe('sleeves', 33, 2)]).base, filled = paint([{ kind: 'fill', part: 'sleeves', colour: 'second' }]).base;
    const past = shape.cloth.filter((i) => { const j = shape.src[i]; return shape.upper[j] && !shape.sleeve[j] && shape.along[j] > 33.3 && shape.along[j] < 34.7; });
    assert.ok(past.length > 100, `${past.length} pixels past the armpit plane`);
    const xy = (i) => [i % SIZE, Math.floor(i / SIZE)];
    for (const i of past) { near(rgb(band, ...xy(i)), SECOND); near(rgb(filled, ...xy(i)), rgb(plain, ...xy(i)), 0); }
    for (const i of shape.cloth) {                      // nothing but the band: not the chest, the back or the neck
      const j = shape.src[i];
      if (!shape.upper[j] || shape.along[j] < 32 || shape.along[j] > 36) near(rgb(band, ...xy(i)), rgb(plain, ...xy(i)), 0);
    }
    const parted = regions.slice();
    for (const i of past) parted[i] = BLOCK.yoke;
    const kept = paint([stripe('sleeves', 33, 2)], { regions: parted }).base;
    for (const i of past) near(rgb(kept, ...xy(i)), MAIN, 0);
    const line = paint([{ kind: 'line', place: 'sleeves', at: 90, from: 0, to: 60, width: 3, colour: 'second' }]).base;
    assert.ok(shape.cloth.some((i) => { const j = shape.src[i]; return shape.upper[j] && !shape.sleeve[j] && rgb(line, ...xy(i)).join() === SECOND.join(); }), 'the line goes on');
  },
  looks() {
    const layers = [{ kind: 'fill', part: 'all', colour: 'main' }, stripe('body', 20, 10), { kind: 'fill', part: 'sleeves', colour: '#AABBCC' }];
    const away = paint(layers, {}, {}, 'away').base;
    near(at(away, 0.5, 0.6), [255, 255, 255]); near(at(away, 0.5, 0.83), [0, 0, 0]); near(at(away, 0.9, 0.5), [170, 187, 204]);
    near(at(paint(layers).base, 0.5, 0.6), MAIN);
    near(at(paint([{ kind: 'fill', part: 'all', colour: 'fourth' }], {}, { colours: { home: { ...COLOURS, fourth: '#010203' } } }).base, 0.5, 0.5), [1, 2, 3]);
    assert.throws(() => paint(layers, {}, {}, 'third'), /no third colours/);
    assert.throws(() => paint(layers, {}, {}, '__proto__'));
  },
  start_jersey() {
    const start = new Uint8Array(SIZE * SIZE * 4).map((_, i) => (i % 251));
    const { base } = paint([], { start, logos: {} }, { start: { kind: 'jersey' } });
    for (let i = 0; i < base.length; i++) assert.equal(base[i], i % 4 === 3 ? 255 : start[i]);
    assert.throws(() => paint([], {}, { start: { kind: 'jersey' } }), /own sheet/);
  },
  regions_of() {
    // level k of 5 in the see-through part, placed on the made-up jersey
    const sheet = new Uint8Array(SIZE * SIZE * 4), set = (level, u, v) => {
      for (let y = -4; y <= 4; y++) for (let x = -4; x <= 4; x++) sheet[((Math.floor(v * SIZE) + y) * SIZE + Math.floor(u * SIZE) + x) * 4 + 3] = level * 51;
    };
    for (let i = 0; i < SIZE * SIZE; i++) sheet[i * 4 + 3] = 51;
    set(2, 0.5, 0.58); set(3, 0.6, 0.6); set(4, 0.45, 0.56); set(5, 0.55, 0.56);       // high on the chest
    set(4, 0.5, 0.85); set(3, 0.4, 0.9);                                              // woven stripes near the hem
    for (let x = 80; x < 170; x++) sheet[(200 * SIZE + x) * 4 + 3] = 102;               // a thin line: no part
    const got = P.regionsOf(sheet, SIZE, shape);
    const read = (u, v) => got[Math.floor(v * SIZE) * SIZE + Math.floor(u * SIZE)];
    assert.deepEqual([read(0.5, 0.58), read(0.6, 0.6), read(0.45, 0.56), read(0.55, 0.56)], [3, 4, 6, 7]);
    assert.deepEqual([read(0.5, 0.85), read(0.4, 0.9), read(0.5, 200 / SIZE), read(0.5, 0.7)], [1, 1, 1, 1]);
    const other = P.regionsOf(sheet, SIZE, shape, 'rbk');
    assert.equal(other[Math.floor(0.6 * SIZE) * SIZE + Math.floor(0.6 * SIZE)], 1);
    assert.throws(() => P.regionsOf(sheet, 128, shape));
  },
  letters() {
    // a font: white squares with a gold rim and a darker dot, clear around
    const font = { w: 128, h: 128, rgba: new Uint8Array(128 * 128 * 4) };
    for (let y = 0; y < 128; y++) for (let x = 0; x < 128; x++) {
      const i = x % 32, j = y % 32, inside = i >= 4 && i < 28 && j >= 4 && j < 28, rim = inside && (i < 8 || i >= 24 || j < 8 || j >= 24);
      font.rgba.set([...(rim || !inside ? [180, 160, 90] : i === 16 && j === 16 ? [215, 215, 215] : [235, 235, 235]), inside ? 255 : 0], (y * 128 + x) * 4);
    }
    const read = (got, x, y) => [...got.subarray((y * 128 + x) * 4, (y * 128 + x) * 4 + 4)];
    const got = P.paintLetters(design([], { letters: { fill: '#204060', edge: '#e00000' } }), 'home', font);
    near(read(got, 14, 14), [32, 64, 96, 255]); near(read(got, 5, 16), [224, 0, 0, 255]); near(read(got, 1, 1), [224, 0, 0, 0]);
    const dot = read(got, 16, 16);
    assert.ok(dot[2] < 90 && dot[2] > 60, `the dot is kept as lightness: ${dot}`);
    for (let i = 3; i < got.length; i += 4) assert.equal(got[i], font.rgba[i]);
    near(read(P.paintLetters(design([], { letters: { fill: 'second' } }), 'home', font), 5, 16), [...SECOND, 255]);
    assert.deepEqual(P.paintLetters(design([]), 'home', font), font.rgba);
    // one colour only: it takes `fill`
    const one = { w: 8, h: 8, rgba: new Uint8Array(8 * 8 * 4).map((_, i) => (i % 4 === 3 ? 255 : 30)) };
    near(read(P.paintLetters(design([], { letters: { fill: 'trim', edge: 'second' } }), 'home', one), 0, 0), [...TRIM, 255]);
  },
  lengthwise() {                                         // a line down the sleeve: along its length, at one place round it
    const line = { kind: 'line', place: 'sleeves', at: 0, from: 0, to: 30, width: 2, colour: 'second' };
    assert.deepEqual(P.checkDesign(design([line])), []);
    assert.ok(P.checkDesign(design([{ ...line, at: 400 }])).length && P.checkDesign(design([{ ...line, place: 'body' }])).length);
    const got = paint([line]).base, plain = paint([]).base;
    const changed = (sheet, u) => { let n = 0; for (let y = Math.floor(0.35 * SIZE); y < Math.floor(0.65 * SIZE); y++) if (at(sheet, u, y / SIZE).join() !== at(plain, u, y / SIZE).join()) n++; return n; };
    for (const u of [0.8, 0.85, 0.9, 0.18, 0.13]) {
      const n = changed(got, u), share = n / (0.3 * SIZE);
      assert.ok(share > 0.02 && share < 0.2, `a thin band at every point along the sleeve: ${u} ${share}`);
    }
    assert.deepEqual(at(got, 0.5, 0.75), at(plain, 0.5, 0.75), 'not on the body');
    const back = paint([{ ...line, at: 180 }]).base;
    assert.notDeepEqual(back, got, 'another place round the arm');
    const short = paint([{ ...line, to: 8 }]).base;
    assert.ok(short.some((v, i) => v !== got[i]), 'from and to are kept');
    // folds in the cloth: the back of some slices hangs lower, so their middle moves. The line must not jump from slice to slice.
    const folded = { ...shape, pos: shape.pos.slice() };
    for (let j = 0; j < shape.sleeve.length; j++) {
      if (!shape.covered[j] || !shape.sleeve[j] || !(shape.dist[j] < 999)) continue;
      const k = Math.floor(shape.dist[j] / 2);
      if (k % 4 < 2 && shape.pos[j * 3 + 2] < -0.03) folded.pos[j * 3 + 1] -= 0.06;
    }
    const bent = paint([{ ...line, at: 45 }], { shape: folded }).base, middles = [];
    for (let x = Math.floor(0.8 * SIZE); x < Math.floor(0.92 * SIZE); x++) {
      const ys = [];
      for (let y = Math.floor(0.35 * SIZE); y < Math.floor(0.65 * SIZE); y++) if (at(bent, x / SIZE, y / SIZE).join() !== at(plain, x / SIZE, y / SIZE).join()) ys.push(y);
      if (ys.length) middles.push((ys[0] + ys[ys.length - 1]) / 2);
    }
    const jump = Math.max(...middles.slice(1).map((v, i) => Math.abs(v - middles[i])));
    assert.ok(middles.length > 10 && jump <= 2, `the line jumps ${jump} pixels`);
  },
  hollow() {                                             // two edges, and a name of its own colour
    const font = { w: 512, h: 512, rgba: new Uint8Array(512 * 512 * 4) };
    for (const [x0, y0] of [[40, 20], [40, 200]]) for (let y = y0; y < y0 + 60; y++) for (let x = x0; x < x0 + 60; x++) font.rgba.set([255, 255, 255, 255], (y * 512 + x) * 4);
    const read = (got, x, y) => [...got.subarray((y * 512 + x) * 4, (y * 512 + x) * 4 + 3)];
    const d = design([], { letters: { fill: 'main', line: 'trim', edge: 'second', name: 'second' } });
    assert.deepEqual(P.checkDesign(d), []);
    const got = P.paintLetters(d, 'home', font);
    assert.deepEqual(read(got, 70, 45), SECOND, 'the name is solid');
    assert.deepEqual(read(got, 41, 230), SECOND, 'outer edge');
    assert.deepEqual(read(got, 44, 230), TRIM, 'the line inside it');
    assert.deepEqual(read(got, 70, 230), MAIN, 'the dark inside');
    for (let i = 3; i < got.length; i += 4) assert.equal(got[i], font.rgba[i]);
    // the small numbers of the sleeves (below 1472 of 2048) can have a fill of their own, to read on a wide band
    for (let y = 400; y < 460; y++) for (let x = 40; x < 100; x++) font.rgba.set([255, 255, 255, 255], (y * 512 + x) * 4);
    const more = design([], { letters: { fill: 'second', sleeve: 'trim' } });
    assert.deepEqual(P.checkDesign(more), []);
    const painted = P.paintLetters(more, 'home', font);
    assert.deepEqual([read(painted, 70, 430), read(painted, 70, 230)], [TRIM, SECOND]);
  },
  patches() {                                            // a different patch on each shoulder
    const R_ = picture(16, 16, () => [250, 0, 0]), B_ = picture(16, 16, () => [0, 0, 250]);
    const got = paint([shot('left-shoulder', 'r.png'), shot('right-shoulder', 'b.png')], { pictures: { 'r.png': R_, 'b.png': B_ } });
    assert.deepEqual(at(got.colour, 0.79, 0.5), [250, 0, 0]);
    assert.deepEqual(at(got.colour, 0.21, 0.5), [0, 0, 250]);
  },
  gear_check() {
    const good = { pants: { colour: 'second', stripe: { colour: 'trim', width: 4 }, logos: 'crest' }, socks: { colour: 'main', stripes: 'sleeves' }, helmet: { logo: 'crest' } };
    assert.deepEqual(P.checkDesign(design([], { gear: good })), []);
    assert.deepEqual(P.checkDesign(design([], { gear: { socks: { colour: '#112233', stripes: [{ from: 10, width: 3, colour: 'trim' }] }, helmet: { logo: 'a.png' } } })), []);
    for (const bad of [7, { boots: {} }, { pants: {} }, { pants: { colour: 'red' } }, { pants: { colour: 'main', logos: 'none' } }, { pants: { colour: 'main', stripe: 'trim' } },
      { socks: { colour: 'main', stripes: 'body' } }, { socks: { colour: 'main', stripes: [{ from: 1, width: 0, colour: 'trim' }] } }, { helmet: { logo: '../a.png' } }, { helmet: {} }]) {
      assert.ok(P.checkDesign(design([], { gear: bad })).length, JSON.stringify(bad));
    }
  },
  gear_socks() {                                         // level bands, in the order and proportions of the sleeve stripes
    const legs = [1, -1].map((side) => grid(16, 16, (s, t) => { const [x, z] = around(s * 2 * Math.PI, 0.08); return [[side * 0.12 + x, 0.9 - t * 0.7, z], [0.1 + 0.8 * s, t]]; }));
    const stripes = [{ ...stripe('sleeves', 5, 3), colour: 'trim' }, { ...stripe('sleeves', 10, 6), colour: 'second' }];
    const got = P.paintGear(design(stripes, { gear: { socks: { colour: 'main' } } }), 'home', { sock: { parts: legs, size: SIZE } }).sock;
    const column = (x) => Array.from({ length: SIZE }, (_, y) => rgb(got, x, y).join());
    assert.deepEqual(column(3), column(200), 'level from edge to edge');
    const runs = column(128).reduce((r, c) => { if (r.length && r[r.length - 1][0] === c) r[r.length - 1][1]++; else r.push([c, 1]); return r; }, []);
    const solid = runs.filter(([c, n]) => n > 3 && (c === SECOND.join() || c === TRIM.join()));
    assert.deepEqual(solid.map(([c]) => c), [SECOND.join(), TRIM.join()], 'higher on the arm is higher on the sock');
    assert.ok(Math.abs(solid[0][1] / solid[1][1] - 2) < 0.35, `6 to 3 cm: ${solid[0][1]} to ${solid[1][1]}`);
    const own_ = P.paintGear(design(stripes, { gear: { socks: { colour: 'main', stripes: [{ from: 20, width: 5, colour: 'trim' }] } } }), 'home', { sock: { parts: legs, size: SIZE } }).sock;
    assert.deepEqual(rgb(own_, 10, Math.round(SIZE - 22.5 * SIZE / 70)), TRIM, 'cm above the bottom of the sock');
    assert.equal(P.paintGear(design(stripes), 'home', { sock: { parts: legs, size: SIZE } }).sock, null, 'no gear, nothing');
  },
  gear_pants() {
    const legs = [1, -1].map((side) => grid(32, 8, (s, t) => { const [x, z] = around(s * 2 * Math.PI, 0.1); return [[side * 0.12 + x, 0.7 + t * 0.6, z], [(side > 0 ? 0.02 : 0.52) + 0.46 * s, 0.05 + 0.5 * t]]; }));
    const run = (pants, more = {}) => P.paintGear(design([shot('crest', 'c.png')], { gear: { pants } }), 'home', { pant: { parts: legs, size: SIZE, spot: { w: 0.1, h: 0.1, x: 0.3, y: 0.8, turn: 180 } }, pictures: { 'c.png': F }, ...more }).pant;
    const plain = run({ colour: 'second' });
    assert.deepEqual(rgb(plain, 40, 200), SECOND);
    assert.ok(!plain.some((v, i) => i % 4 === 0 && v === 255), 'no crest unless asked');
    const striped = run({ colour: 'second', stripe: { colour: 'trim', width: 5 } });
    // s = 0.25 is the outer side of the right-hand (+x) leg, s = 0.75 of the other one
    for (const [u, on] of [[0.02 + 0.46 * 0.25, true], [0.02 + 0.46 * 0.75, false], [0.52 + 0.46 * 0.75, true], [0.52 + 0.46 * 0.25, false]]) {
      assert.deepEqual(at(striped, u, 0.3), on ? TRIM : SECOND, `u ${u}`);
    }
    const crest = run({ colour: 'second', logos: 'crest' });
    assert.ok(crest.some((v, i) => i % 4 === 0 && v === 255), 'the crest is painted at the pants\' own logo place');
    assert.deepEqual(rgb(crest, 40, 40), SECOND);
  },
  yoke_line() {                                          // level with the ground, across the chest, the back and out over the arms
    const line = { ...stripe('body', 62, 4), place: 'yoke-line' };
    assert.deepEqual(P.checkDesign(design([line])), []);
    const got = paint([line]).base, chest = paint([stripe('body', 62, 4)]).base;
    let arms = 0, torso = 0;
    for (const i of shape.cloth) { const j = shape.src[i]; const hit = rgb(got, i % SIZE, Math.floor(i / SIZE)).join() === SECOND.join(); if (hit && shape.sleeve[j]) arms++; if (hit) torso++; }
    assert.ok(arms > 20 && torso > arms, `on the arms too: ${arms} of ${torso}`);
    assert.notDeepEqual(got, chest);
  },
  side_panel() {
    const panel = { kind: 'line', place: 'sides', from: 0, to: 50, width: 12, colour: 'second' };
    assert.deepEqual(P.checkDesign(design([panel])), []);
    const got = paint([panel]).base;
    assert.deepEqual(at(got, 0.31, 0.75), SECOND, 'the side seam, front half');
    assert.deepEqual(at(got, 0.31, 0.25), SECOND, 'the side seam, back half');
    assert.deepEqual(at(got, 0.5, 0.75), MAIN, 'not the middle of the front');
  },
  sleeve_picture() {                                     // a picture down the outside of one sleeve, level with the arm
    const two = picture(16, 64, (u, v) => (v < 0.5 ? [250, 0, 0] : [0, 0, 250]));
    const layer = { kind: 'picture', spot: 'left-sleeve', file: 't.png', from: 4, width: 6 };
    assert.deepEqual(P.checkDesign(design([layer])), []);
    assert.ok(P.checkDesign(design([{ ...layer, width: 0 }])).length && P.checkDesign(design([{ kind: 'picture', spot: 'left-sleeve', file: 't.png' }])).length);
    const got = paint([layer], { pictures: { 't.png': two } }).base, other = paint([{ ...layer, spot: 'right-sleeve' }], { pictures: { 't.png': two } }).base;
    const count = (sheet, c, left) => { let n = 0, sum = 0; for (const i of shape.cloth) { const j = shape.src[i]; if (rgb(sheet, i % SIZE, Math.floor(i / SIZE)).join() === c && (shape.pos[j * 3] > 0) === left) { n++; sum += shape.dist[j]; } } return [n, sum / n]; };
    const [top, topAt] = count(got, '250,0,0', true), [low, lowAt] = count(got, '0,0,250', true);
    assert.ok(top > 30 && low > 30 && topAt > lowAt + 8, `the picture's top is up the arm: ${topAt} ${lowAt}`);
    assert.equal(count(got, '250,0,0', false)[0], 0, 'one arm only');
    assert.ok(count(other, '250,0,0', false)[0] > 30);
    // never mirrored: seen from outside, the player's left arm has the back to the viewer's right, the right arm the front
    const halves = picture(64, 16, (u) => (u < 0.5 ? [250, 0, 0] : [0, 0, 250]));
    for (const [spot_, left, way] of [['left-sleeve', true, -1], ['right-sleeve', false, 1]]) {
      const sheet = paint([{ ...layer, spot: spot_, file: 'h.png' }], { pictures: { 'h.png': halves } }).base;
      const z = (c) => { let n = 0, sum = 0; for (const i of shape.cloth) { const j = shape.src[i]; if ((shape.pos[j * 3] > 0) === left && rgb(sheet, i % SIZE, Math.floor(i / SIZE)).join() === c) { n++; sum += shape.pos[j * 3 + 2]; } } return sum / n; };
      assert.ok((z('0,0,250') - z('250,0,0')) * way > 0.02, `${spot_}: the picture's right half is to the viewer's right`);
    }
  },
  one_look() {
    const d = design([], {}); d.colours = { away: COLOURS };
    assert.deepEqual(P.checkDesign(d), []);
    assert.deepEqual(rgb(P.paint(d, 'away', { size: SIZE, shape, regions }).base, 3, 3), MAIN);
    assert.throws(() => P.paint(d, 'home', { size: SIZE, shape, regions }), /no home colours/);
    assert.ok(P.checkDesign({ ...d, colours: {} }).length);
  },
  places_check() {                                        // moved and narrowed name and numbers, and other letter shapes
    const l = { fill: 'trim', nameDown: 3, numberDown: -2, closer: 0.2, nameCloser: 0.1, edgeWidth: 4, lineWidth: 3,
      shapes: 'content/character/skater/league/nhl/edmonton/adidas/four/font_adidas_edmonton_four_color' };
    assert.deepEqual(P.checkDesign(design([], { letters: l })), []);
    for (const bad of [{ nameDown: 11 }, { numberDown: -7 }, { closer: 0.5 }, { nameCloser: -0.1 }, { edgeWidth: 40 }, { shapes: '../x_color' }, { shapes: 'content/a/jersey_x_color' }]) {
      assert.ok(P.checkDesign(design([], { letters: { ...l, ...bad } })).length, JSON.stringify(bad));
    }
    const gear = { gloves: { main: 'main', second: '#112233', trim: 'trim', lettering: 'second' }, helmet: { logo: 'keep', shell: '#FFFFFF', second: 'second', lettering: 'main' } };
    assert.deepEqual(P.checkDesign(design([], { gear })), []);
    assert.deepEqual(P.checkDesign(design([], { gear: { helmet: { shell: 'main' } } })), []);
    assert.ok(P.checkDesign(design([], { gear: { gloves: { thumb: 'main' } } })).length && P.checkDesign(design([], { gear: { helmet: { shell: 'red' } } })).length);
  },
  widen() {                                              // closer digits: each glyph wider in its own cell, the place narrower by the same
    const W = 512, font = { w: W, h: W, rgba: new Uint8Array(W * W * 4) };
    const block = (x0, y0, x1, y1) => { for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) font.rgba.set([250, 250, 250, 255], (y * W + x) * 4); };
    const span = (sheet, x0, x1, y) => { const at_ = []; for (let x = x0; x < x1; x++) if (sheet[(y * W + x) * 4 + 3] > 127) at_.push(x - x0); return [at_[0], at_[at_.length - 1] + 1]; };
    block(20, 120, 60, 230);                             // "0": 40 of its cell's 80 px
    block(80 + 2, 120, 80 + 78, 230);                    // "1": 76 of 80: hardly any room
    block(8, 4, 24, 40);                                 // "A": 16 of 32
    const d = design([], { letters: { fill: 'trim', closer: 0.2, nameCloser: 0.2 } });
    const said = P.lettering(d, font);
    assert.ok(said.closer > 0.1 && said.closer < 0.2, `clamped by the widest glyph: ${said.closer}`);
    assert.equal(said.nameCloser, 0.2);
    assert.equal(said.said.length, 1);
    const got = P.widenLetters(font, d), [a, b] = span(got, 0, 80, 170);
    assert.ok(Math.abs((b - a) * (1 - said.closer) - 40) <= 2, `as wide as drawn once its place is narrower: ${b - a}`);
    assert.ok(Math.abs((a + b) / 2 - 40) <= 2, 'still in the middle of its cell');
    const [c, e] = span(got, 80, 160, 170);
    assert.ok(e - c <= 80 && c >= 0, 'never past its own cell');
    const [f, g] = span(got, 0, 32, 20);
    assert.ok(Math.abs((g - f) - 20) <= 2, `the letter too: ${g - f}`);
    assert.deepEqual(P.widenLetters(font, design([], { letters: { fill: 'trim' } })), font.rgba, 'nothing asked, nothing changed');
    const spots = [{ name: 'name', y: 0.4, fx: 1 }, { name: 'number_back', y: 0.25, fx: 1 }, { name: 'number_front', y: 0.7, fx: 1 }];
    const moved = P.movedSpots(spots, { nameDown: 4, numberDown: 0, closer: 0.2, nameCloser: 0 }, { name: 0.01, number_back: 0.01 });
    assert.ok(Math.abs(moved[0].y - 0.36) < 1e-9, 'lower on the player is higher up on the sheet for the back');
    assert.deepEqual([moved[0].fx, moved[1].y, moved[1].fx, moved[2]], [1, 0.25, 0.8, spots[2]]);
  },
  sponsor() {                                            // only the sponsor comes off; the shield and the maker's mark stay
    const layer = { kind: 'clear', spot: 'sponsor' };
    assert.deepEqual(P.checkDesign(design([layer])), []);
    const got = paint([layer]);
    assert.deepEqual(got.replaced, [4]);
    assert.deepEqual(at(got.colour, 0.5, 0.57), [10, 200, 10], 'the shield stays');
    assert.deepEqual(at(got.colour, 0.4, 0.62), MAIN);
    assert.deepEqual(got.skipped, []);
    const none = paint([layer], { spots: SPOTS.filter((x) => x.name !== 'sponsor') });
    assert.deepEqual(none.replaced, []);
    assert.match(none.skipped[0], /sponsor/);
  },
  taper() {                                              // a side panel narrower (or wider) at its upper end
    const panel = { kind: 'line', place: 'sides', from: 0, to: 70, width: 20, widthTop: 2, colour: 'second' };
    assert.deepEqual(P.checkDesign(design([panel])), []);
    assert.ok(P.checkDesign(design([{ kind: 'line', place: 'sleeves', at: 0, from: 1, to: 2, width: 2, widthTop: 1, colour: 'main' }])).length);
    const wide = (sheet, lo, hi) => { let n = 0; for (const i of shape.cloth) { const j = shape.src[i], d = (shape.pos[j * 3 + 1] - shape.hem) * 100; if (d >= lo && d < hi && rgb(sheet, i % SIZE, Math.floor(i / SIZE)).join() === SECOND.join()) n++; } return n; };
    const got = paint([panel]).base, straight = paint([{ ...panel, widthTop: 20 }]).base;
    const kept = (lo, hi) => wide(got, lo, hi) / wide(straight, lo, hi);        // of the straight panel's cloth at that height
    assert.ok(kept(5, 20) > 0.7 && kept(50, 65) < 0.45, `${kept(5, 20)} ${kept(50, 65)}`);
    assert.deepEqual(straight, paint([{ ...panel, widthTop: undefined }].map((l) => { const { widthTop, ...rest } = l; return rest; })).base);
  },
  not_drawn() {                                          // a picture on a place the jersey does not have is named, not dropped in silence
    const layer = { kind: 'picture', spot: 'shoulders', file: 'p.png' };
    const got = paint([layer], { spots: SPOTS.filter((x) => !x.name.includes('shoulder')), pictures: { 'p.png': F } });
    assert.deepEqual(got.skipped.length, 1);
    assert.match(got.skipped[0], /p\.png.*shoulder/);
    assert.deepEqual(paint([layer], { pictures: { 'p.png': F } }).skipped, []);
    assert.match(paint([{ ...layer, spot: 'left-shoulder' }], { spots: [], pictures: { 'p.png': F } }).skipped[0], /left shoulder/);
  },
  bad_designs() {
    const good = design([stripe('body', 1, 2), shot('crest'), shot('free', 'a b_-1.png', { x: 0, y: 1, width: 1, turn: -90, scale: 2 })], { letters: { fill: 'trim' } });
    assert.deepEqual(P.checkDesign(good), []);
    const layer = (l) => ({ ...good, layers: [l] });
    const bad = [null, undefined, 7, 'design', [], [good], new Map(), Object.create(good), JSON.parse('{"__proto__":{"format":"overtime-nhl24-jersey"}}'),
      { ...good, format: 'x' }, { ...good, version: 2 }, { ...good, version: '1' }, { ...good, name: '' }, { ...good, name: 'x'.repeat(61) },
      { ...good, make: 'ccm' }, { ...good, make: 'constructor' }, { ...good, start: null }, { ...good, start: { kind: 'photo' } }, { ...good, extra: 1 },
      { ...good, layers: {} }, { ...good, layers: Array(61).fill(stripe('body', 1, 2)) }, { ...good, layers: Array(5) },
      layer(null), layer({ kind: 'glow' }), layer({ kind: 'fill', part: 'toString', colour: 'main' }), layer({ kind: 'fill', part: 'all', colour: 'red' }),
      layer({ kind: 'fill', part: 'all', colour: '#12345' }), layer({ kind: 'fill', part: 'all', colour: 'fourth' }), layer(stripe('neck', 1, 2)),
      layer(stripe('body', -1, 2)), layer(stripe('body', 1, 0)), layer(stripe('body', NaN, 2)), layer(stripe('body', 1, Infinity)), layer(stripe('body', '1', 2)),
      layer(stripe('body', 1, 2, { edgeWidth: 1e9 })), layer(stripe('body', 1, 2, { edge: null })), layer(shot('belly')), layer(shot('crest', '../a.png')),
      layer(shot('crest', 'a/b.png')), layer(shot('crest', 'C:\\a.png')), layer(shot('crest', 'a.jpg')), layer(shot('crest', `${'a'.repeat(61)}.png`)),
      layer(shot('crest', '.png')), layer(shot('crest', 'a.png\n')), layer(shot('crest', 'a.png', { scale: 3 })), layer(shot('crest', 'a.png', { x: 0.5 })),
      layer(shot('free')), layer(shot('free', 'a.png', { x: 2, y: 0, width: 0.1 })), layer(shot('free', 'a.png', { x: 0, y: 0, width: 0 })),
      { ...good, colours: null }, { ...good, colours: {} }, { ...good, colours: { home: { main: '#000000' } } },
      { ...good, colours: { home: COLOURS, fourth: COLOURS } }, { ...good, colours: { home: { ...COLOURS, main: 'main' } } },
      { ...good, letters: [] }, { ...good, letters: { edge: 'trim' } }, JSON.parse(JSON.stringify(good).replace('"layers"', '"__proto__":{},"layers"'))];
    assert.ok(bad.length >= 25);
    bad.forEach((d, i) => {
      const got = P.checkDesign(d);
      assert.ok(Array.isArray(got) && got.length && got.every((s) => typeof s === 'string' && s.length < 300), `design ${i} passed: ${JSON.stringify(d)}`);
      assert.throws(() => P.paint(d, 'home', { size: SIZE, shape, regions }), Error, `design ${i} was painted`);
    });
  },
  junk() {
    let seed = 7;
    const rand = (n) => { seed = (Math.imul(seed, 48271) >>> 0) % 2147483647; return seed % n; };
    const words = ['format', 'version', 'name', 'make', 'start', 'colours', 'layers', 'letters', 'kind', 'part', 'colour', 'file', 'spot', 'home', 'main', '__proto__',
      'constructor', 'toString', 'hasOwnProperty', 'fill', 'stripe', 'picture', 'free', '#000000', 'overtime-nhl24-jersey', 'x', 'length'];
    const value = (deep) => {
      const pick = rand(deep > 4 ? 6 : 9);
      if (pick === 0) return null;
      if (pick === 1) return [NaN, -Infinity, 1, 1e308, -5, 0][rand(6)];
      if (pick === 2) return words[rand(words.length)];
      if (pick === 3) return rand(2) === 1;
      if (pick === 4) return undefined;
      if (pick === 5) return 'x'.repeat(rand(3000));
      if (pick === 6) return Array.from({ length: rand(5) }, () => value(deep + 1));
      return JSON.parse(`{${Array.from({ length: rand(6) }, () => `${JSON.stringify(words[rand(words.length)])}:${JSON.stringify(value(deep + 1) ?? null)}`).join()}}`);
    };
    const check = (d) => { const got = P.checkDesign(d); assert.ok(Array.isArray(got) && got.length <= P.LIMITS.problems && got.every((s) => typeof s === 'string' && s.length < 300)); };
    for (let i = 0; i < 4000; i++) check(value(0));
    const good = design([{ kind: 'fill', part: 'all', colour: 'main' }, stripe('body', 1, 2), shot('crest')], { letters: { fill: 'trim' } });
    const spoil = (o) => {
      const keys = Object.keys(o), k = keys[rand(keys.length)];
      if (o[k] && typeof o[k] === 'object' && rand(3)) spoil(o[k]); else if (rand(4)) o[k] = value(3); else o[words[rand(words.length)]] = value(3);
    };
    for (let i = 0; i < 4000; i++) { const d = structuredClone(good); spoil(d); check(d); }
    const loop = structuredClone(good);
    loop.layers.push(loop);
    check(loop);
    check({ get format() { throw new Error('no'); } });
    check(new Proxy({}, { ownKeys() { throw new Error('no'); } }));
    check({ ...good, layers: Array(1e6) });
    check(Object.fromEntries(Array.from({ length: 1e5 }, (_, i) => [`k${i}`, i])));
  },
  starts() {                                             // every way to begin in the Studio, and every edge on its list, is a design the check takes
    for (const make of ['adidas', 'rbk']) {
      for (const [label, layers] of P.STARTS) {
        const d = P.blank('A name', make, layers());
        assert.deepEqual([label, P.checkDesign(d)], [label, []]);
        for (const edge of ['', 'main', 'second', 'trim']) assert.deepEqual(P.checkDesign({ ...d, layers: [...d.layers, P.band('body', 10, 5)].map((l) => (l.kind === 'stripe' ? P.withEdge(l, edge) : l)) }), []);
      }
    }
    const none = P.withEdge(P.band('body', 10, 5), '');
    assert.deepEqual('edge' in none, false);
    assert.deepEqual(P.withEdge(none, 'trim').edgeWidth, 1);
  },
};

const BEFORE = '4964c2caab68d43ba9c34057e0a8fac442509643cb83d84a72d64e580c45d287';
const FIXED = '7ee8d61492dbe93d62351356683d50106b279a395f88da5fddb33b6b263ba34d';
SCENARIOS[process.argv[3]]();
console.log('ok');
