// One jersey as a 3D model to turn: jersey, pants and socks on the game's own models, with plain WebGL 2 and no library.
// <JerseyView jersey base ...> asks the preview server for jersey-3d/<jersey.pic>.bin (suite_jersey3d.py, `pack`) and draws only
// when something changed: the window draws without the graphics card, so every picture costs processor time.
// The lettering follows Core/KitStamp.cs of Sonku's Hockey Modding Suite: the game's places on the sheet, the kit's own font.
import { html, cls, useState, useRef, useEffect } from '../lib.js';
import { Button, ProgressBar, Toggle } from '../ui.js';

const RETRY_MS = [500, 1500, 3000];                    // another jersey is being read: asked again
const SIDES = [['Front', 0], ['Side', Math.PI / 2], ['Back', Math.PI]];
const START = { turn: 0.35, tilt: 0.08, zoom: 1 };
const TILT = 0.7, NEAREST = 3.2, MAX_PIXELS = 1_100_000;
const NO_WEBGL = 'The 3D view does not work on this PC.';
const NO_ANSWER = 'The 3D view could not be loaded.';

// --- what the server sends --------------------------------------------------------------------------------------------
export function readModel(buffer) {
  const magic = String.fromCharCode(...new Uint8Array(buffer, 0, 4));
  if (magic !== 'OTJ1') throw new Error('not a jersey');
  const size = new DataView(buffer).getUint32(4, true);
  const head = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 8, size)));
  const blob = (n, Type = Uint8Array) => new Type(buffer, 8 + size + head.blobs[n][0], head.blobs[n][1] / Type.BYTES_PER_ELEMENT);
  const sheet = (s) => ({ fmt: s.fmt, levels: s.levels.map(([w, h, n]) => ({ w, h, data: blob(n) })) });
  return {
    missing: head.missing,
    parts: head.parts.map((p) => ({ piece: p.piece, sheet: sheet(p.sheet), pos: blob(p.pos, Float32Array), nrm: blob(p.nrm, Float32Array),
      uv: blob(p.uv, Float32Array), idx: blob(p.idx, Uint32Array) })),
    letters: head.letters && { font: sheet(head.letters.font), spots: head.letters.spots },
  };
}

// --- the name and the numbers -----------------------------------------------------------------------------------------
// Where each character is on a font sheet, in 2048ths: [x, y, width, height]. Every kit has the same layout.
const CELLS = {};
[[0, 'A128 B128 C128 D128 E128 F128 G128 H128 I64 _64 J128 K128 L128 \'64 M128 .64 N128 O128'],
  [192, 'P128 Q128 R128 S128 T128 U128 V128 ?64 W128 ?64 X128 Y128 Z128 ?64 -64']].forEach(([y, row]) => {
  let x = 0;
  row.split(' ').forEach((cell) => {
    const w = Number(cell.slice(1));
    if (cell[0] !== '?') CELLS[cell[0] === '_' ? ' ' : cell[0]] = [x, y, w, 192];
    x += w;
  });
});
function cellsOf(spot, { name, number }) {
  if (spot === 'name') return [...String(name || '').normalize('NFD').toUpperCase().replace(/’/g, '\'')].map((c) => CELLS[c]).filter(Boolean);
  const digits = [...String(number ?? '')].filter((c) => c >= '0' && c <= '9').slice(0, 2).map(Number);
  return digits.map((d) => (spot === 'number_back' ? [(d % 5) * 320, d < 5 ? 448 : 960, 320, 512] : [d * 192, 1472, 192, 320]));
}

// The corners [x, y, u, v] (0 to 1, y down) of two triangles for every character of one place on a w x h sheet: the text is
// fitted into its box, centred, and turned.
export function letterCorners(spot, text, w, h) {
  const cells = cellsOf(spot.name, text), out = [];
  if (!cells.length) return out;
  const bw = spot.w * w, bh = spot.h * h, tw = cells.reduce((n, c) => n + c[2], 0), th = Math.max(...cells.map((c) => c[3]));
  const scale = Math.min(bw / tw, bh / th), sx = scale * spot.fx, sy = scale * spot.fy;
  const turn = (spot.turn + 180) * Math.PI / 180, c = Math.cos(turn), s = Math.sin(turn);
  let x = -tw * sx / 2 + spot.dx * bw;
  cells.forEach(([cx, cy, cw, ch]) => {
    const y = -ch * sy / 2 + spot.dy * bh;
    const corner = (i, j) => {
      const px = x + i * cw * sx, py = y + j * ch * sy;
      return [spot.x + (px * c + py * s) / w, spot.y + (py * c - px * s) / h, (cx + i * cw) / 2048, (cy + j * ch) / 2048];
    };
    out.push(corner(0, 0), corner(1, 0), corner(0, 1), corner(0, 1), corner(1, 0), corner(1, 1));
    x += cw * sx;
  });
  return out;
}

// --- drawing ----------------------------------------------------------------------------------------------------------
const MODEL_VS = `#version 300 es
in vec3 p; in vec3 n; in vec2 t; uniform mat4 view; uniform mat3 turn; out vec3 N; out vec2 T;
void main() { N = turn * n; T = t; gl_Position = view * vec4(p, 1.0); }`;
const MODEL_FS = `#version 300 es
precision highp float; in vec3 N; in vec2 T; uniform sampler2D sheet; out vec4 colour;
void main() {
  vec3 n = normalize(N); float inside = gl_FrontFacing ? 1.0 : 0.45;
  if (!gl_FrontFacing) n = -n;
  float light = 0.42 + 0.60 * max(dot(n, vec3(0.32, 0.50, 0.80)), 0.0) + 0.16 * max(dot(n, vec3(-0.91, 0.23, 0.34)), 0.0);
  colour = vec4(texture(sheet, T).rgb * light * inside, 1.0);
}`;
// a flat picture on a sheet; `see`: 0 the sheet itself, 1 a font made ready (colour times alpha, so edges stay clean), 2 a made one
const FLAT_VS = `#version 300 es
in vec4 at; out vec2 T; void main() { T = at.zw; gl_Position = vec4(at.xy * 2.0 - 1.0, 0.0, 1.0); }`;
const FLAT_FS = `#version 300 es
precision highp float; in vec2 T; uniform sampler2D sheet; uniform int see; out vec4 colour;
void main() { vec4 c = texture(sheet, T); colour = see == 0 ? vec4(c.rgb, 1.0) : see == 1 ? vec4(c.rgb * c.a, c.a) : c; }`;
const WHOLE = [[0, 0, 0, 0], [1, 0, 1, 0], [0, 1, 0, 1], [0, 1, 0, 1], [1, 0, 1, 0], [1, 1, 1, 1]];

function makeProgram(gl, vs, fs) {
  const prog = gl.createProgram();
  [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]].forEach(([kind, text]) => {
    const one = gl.createShader(kind);
    gl.shaderSource(one, text); gl.compileShader(one); gl.attachShader(prog, one); gl.deleteShader(one);
  });
  gl.linkProgram(prog);
  if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog) || 'shader');
  return prog;
}

// null when this PC cannot do it. After a throw the caller drops the whole thing with free().
// ai/views.py draws with this same function in a browser without a window, to show a helper its own design.
export function makeViewer(canvas) {
  const gl = canvas.getContext('webgl2', { antialias: true, alpha: true });
  const s3tc = gl && gl.getExtension('WEBGL_compressed_texture_s3tc'), bptc = gl && gl.getExtension('EXT_texture_compression_bptc');
  if (!gl || !s3tc) return null;
  const FORMAT = { bc1: s3tc.COMPRESSED_RGB_S3TC_DXT1_EXT, bc3: s3tc.COMPRESSED_RGBA_S3TC_DXT5_EXT, bc7: bptc && bptc.COMPRESSED_RGBA_BPTC_UNORM_EXT };
  const sharp = gl.getExtension('EXT_texture_filter_anisotropic');
  const model = makeProgram(gl, MODEL_VS, MODEL_FS), flat = makeProgram(gl, FLAT_VS, FLAT_FS);
  const U = Object.fromEntries(['view', 'turn'].map((k) => [k, gl.getUniformLocation(model, k)]));
  const see = gl.getUniformLocation(flat, 'see');
  let made = [];                                       // [delete function, object] of the shown jersey
  let parts = [], middle = 0, low = 0, high = 0, wide = 0, shirt = null, lettered = null, font = null, spots = [], stock = [];
  let own = {}, gameFont = null, text = null;           // pictures of a design in place of the game's; the lettering asked for
  const keep = (what, thing) => { made.push([what, thing]); return thing; };
  const filters = (min) => {
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, min);
    if (sharp) gl.texParameteri(gl.TEXTURE_2D, sharp.TEXTURE_MAX_ANISOTROPY_EXT, 4);
  };
  const texture = ({ fmt, levels }) => {
    if (!FORMAT[fmt]) throw new Error(`no ${fmt}`);
    const tex = keep('deleteTexture', gl.createTexture());
    gl.bindTexture(gl.TEXTURE_2D, tex);
    levels.forEach((l, i) => gl.compressedTexImage2D(gl.TEXTURE_2D, i, FORMAT[fmt], l.w, l.h, 0, l.data));
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAX_LEVEL, levels.length - 1);
    filters(gl.LINEAR_MIPMAP_LINEAR);
    return { tex, w: levels[0].w, h: levels[0].h };
  };
  const quads = (corners, tex, mode) => {
    const buf = gl.createBuffer(), at = gl.getAttribLocation(flat, 'at');
    gl.useProgram(flat); gl.uniform1i(see, mode); gl.bindVertexArray(null);
    gl.bindBuffer(gl.ARRAY_BUFFER, buf); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(corners.flat()), gl.STREAM_DRAW);
    gl.enableVertexAttribArray(at); gl.vertexAttribPointer(at, 4, gl.FLOAT, false, 0, 0);
    gl.bindTexture(gl.TEXTURE_2D, tex); gl.drawArrays(gl.TRIANGLES, 0, corners.length);
    gl.disableVertexAttribArray(at); gl.deleteBuffer(buf);
  };
  // a new sheet drawn from another one, with something on top of it
  const painted = (into, from, mode, onTop) => {
    const { w, h } = from;
    const tex = into || keep('deleteTexture', gl.createTexture()), frame = gl.createFramebuffer();
    gl.bindTexture(gl.TEXTURE_2D, tex);
    if (!into) { gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, null); filters(gl.LINEAR_MIPMAP_LINEAR); }
    gl.bindFramebuffer(gl.FRAMEBUFFER, frame); gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, tex, 0);
    gl.viewport(0, 0, w, h); gl.disable(gl.DEPTH_TEST); gl.disable(gl.BLEND);
    quads(WHOLE, from.tex, mode);
    if (onTop) { gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); onTop(w, h); gl.disable(gl.BLEND); }
    gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.deleteFramebuffer(frame);
    gl.bindTexture(gl.TEXTURE_2D, tex); gl.generateMipmap(gl.TEXTURE_2D);
    return tex;
  };
  const drop = () => { made.forEach(([what, thing]) => gl[what](thing)); made = []; parts = []; shirt = lettered = font = gameFont = text = null; own = {}; };
  const forget = (tex) => { if (tex) { gl.deleteTexture(tex); made = made.filter(([, thing]) => thing !== tex); } };
  // an RGBA picture, row by row from the top, as a sheet
  const picture = ({ w, h, rgba }) => {
    const tex = keep('deleteTexture', gl.createTexture());
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, rgba);
    filters(gl.LINEAR_MIPMAP_LINEAR); gl.generateMipmap(gl.TEXTURE_2D);
    return { tex, w, h };
  };
  const write = () => {
    parts.forEach((p) => { p.use = null; });
    if (!text || !shirt || !font) return;
    lettered = painted(lettered, own.jersey || shirt, 0, (w, h) => {
      const corners = spots.flatMap((s) => letterCorners(s, text, w, h));
      if (corners.length) quads(corners, font, 2);
    });
    parts.forEach((p) => { if (p.tex === shirt.tex) p.use = lettered; });
  };
  return {
    load(got) {
      drop();
      low = Infinity; high = -Infinity; wide = 0;
      const sheets = new Map();
      parts = got.parts.map((p) => {
        const vao = keep('deleteVertexArray', gl.createVertexArray());
        gl.bindVertexArray(vao);
        [['p', p.pos, 3], ['n', p.nrm, 3], ['t', p.uv, 2]].forEach(([name, data, n]) => {
          const at = gl.getAttribLocation(model, name);
          gl.bindBuffer(gl.ARRAY_BUFFER, keep('deleteBuffer', gl.createBuffer())); gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
          gl.enableVertexAttribArray(at); gl.vertexAttribPointer(at, n, gl.FLOAT, false, 0, 0);
        });
        gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, keep('deleteBuffer', gl.createBuffer()));
        gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, p.idx, gl.STATIC_DRAW);
        gl.bindVertexArray(null);
        for (let i = 0; i < p.pos.length; i += 3) {
          low = Math.min(low, p.pos[i + 1]); high = Math.max(high, p.pos[i + 1]); wide = Math.max(wide, Math.hypot(p.pos[i], p.pos[i + 2]));
        }
        const first = p.sheet.levels[0].data;           // two sections of one piece have the same sheet
        if (!sheets.has(first)) sheets.set(first, texture(p.sheet));
        return { piece: p.piece, vao, n: p.idx.length, ...sheets.get(first) };
      });
      middle = (low + high) / 2;
      shirt = parts.find((p) => p.piece === 'jersey');
      spots = stock = got.letters ? got.letters.spots : [];
      if (got.letters) { const f = texture(got.letters.font); font = gameFont = painted(null, f, 1); }
      if (gl.getError()) throw new Error('webgl');
    },
    // text: {name, number}, or null for the plain sheet
    letter(said) {
      if (!shirt || !font) return;
      text = said;
      write();
    },
    // A picture {w, h, rgba} in place of the game's sheet of 'jersey', 'pant' or 'sock'; null: the game's again. Call after load.
    sheet(piece, pic) {
      if (own[piece]) forget(own[piece].tex);
      own[piece] = pic ? picture(pic) : null;
      if (piece === 'jersey') { forget(lettered); lettered = null; }
      write();
    },
    // The same for the lettering's font sheet, its see-through part being the letters' shape.
    font(pic) {
      if (!gameFont) return;
      if (font !== gameFont) forget(font);
      if (pic) { const flat = picture(pic); font = painted(null, flat, 1); forget(flat.tex); } else font = gameFont;
      write();
    },
    spots: () => stock,                                // the jersey's own places of name and numbers
    places(moved) { spots = moved || stock; write(); },
    draw({ turn, tilt, zoom }) {
      const w = canvas.width, h = canvas.height, f = 1 / Math.tan(0.25);
      const tall = (high - low) / 2, near = 0.1, far = 20;
      const back = Math.max(tall * f, wide * f * h / w) * 1.06 + wide * 0.5;           // the whole kit fits at zoom 1
      const away = Math.max(back / zoom, wide + 0.25);
      const aim = middle + (high - tall * 0.45 - middle) * Math.min(1, (zoom - 1) / 1.2); // closer goes to the jersey
      const c = Math.cos(turn), s = -Math.sin(turn), k = Math.cos(tilt), t = Math.sin(tilt);
      const R = [[c, 0, -s], [s * t, k, c * t], [s * k, -t, c * k]];                   // rows: turned, then tilted
      const a = f * h / w, z1 = (far + near) / (near - far), z2 = 2 * far * near / (near - far);
      const m = [0, 1, 2].flatMap((i) => [a * R[0][i], f * R[1][i], z1 * R[2][i], -R[2][i]]);
      const y = R.map((r) => -r[1] * aim);
      m.push(a * y[0], f * y[1], z1 * (y[2] - away) + z2, away - y[2]);
      gl.viewport(0, 0, w, h); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT); gl.enable(gl.DEPTH_TEST);
      gl.useProgram(model); gl.uniformMatrix4fv(U.view, false, m); gl.uniformMatrix3fv(U.turn, false, [0, 1, 2].flatMap((i) => R.map((r) => r[i])));
      parts.forEach((p) => {
        gl.bindVertexArray(p.vao); gl.bindTexture(gl.TEXTURE_2D, p.use || (own[p.piece] || p).tex); gl.drawElements(gl.TRIANGLES, p.n, gl.UNSIGNED_INT, 0);
      });
      gl.bindVertexArray(null);
    },
    free() { drop(); const lose = gl.getExtension('WEBGL_lose_context'); if (lose) lose.loseContext(); },
  };
}

async function fetchModel(url, signal) {
  for (let i = 0; ; i++) {
    const reply = await fetch(url, { signal });
    if (reply.ok) return readModel(await reply.arrayBuffer());
    if (reply.status !== 503 || i >= RETRY_MS.length) throw Object.assign(new Error(), { say: (await reply.text()) || NO_ANSWER });
    await new Promise((done) => setTimeout(done, RETRY_MS[i]));
    signal.throwIfAborted();
  }
}

// Props: jersey {pic, title}, or {model, title} with `model` the path of its model under `base`; base: meta.preview_base; version: what changes when the game's files do; name, number: the lettering
// to begin with; onLetters(on): the switch; children: what to show in place of the model when there is none (the flat picture);
// painted: {jersey, font, pant, sock}, each {w, h, rgba} or absent: pictures drawn over the game's (absent: the game's own).
export function JerseyView({ jersey, base, version = '', name = 'Player', number = 24, lettersOn = true, onLetters, painted = null, className, children }) {
  const canvas = useRef(null), box = useRef(null), viewer = useRef(null), at = useRef({ ...START }), frame = useRef(0), letters = useRef(null);
  const [state, setState] = useState({ now: 'loading', say: '', missing: [], letters: false });
  const [round, setRound] = useState(0);               // the browser took the drawing away: once more from the start
  const [shown, setShown] = useState(lettersOn);
  letters.current = shown ? { name, number } : null;
  const redraw = () => {
    if (!frame.current) frame.current = requestAnimationFrame(() => { frame.current = 0; if (viewer.current) viewer.current.draw(at.current); });
  };

  // the drawing lives as long as the component; each jersey is loaded into it
  useEffect(() => {
    const el = canvas.current;
    const lost = (e) => { e.preventDefault(); viewer.current = null; setState((s) => ({ ...s, now: 'error', say: 'The 3D view stopped. Close it and open it again.' })); };
    const back = () => setRound((n) => n + 1);
    const size = () => {
      if (!box.current) return;                        // the page is closing
      const { clientWidth: w, clientHeight: h } = box.current;
      if (!w || !h) return;                            // a tab that is not shown
      const k = Math.min(window.devicePixelRatio || 1, 2, Math.sqrt(MAX_PIXELS / (w * h)));
      const [cw, ch] = [Math.round(w * k), Math.round(h * k)];
      if (el.width !== cw || el.height !== ch) { el.width = cw; el.height = ch; }
      if (viewer.current) viewer.current.draw(at.current);
    };
    const wheel = (e) => {
      e.preventDefault();
      at.current.zoom = Math.min(NEAREST, Math.max(1, at.current.zoom * Math.exp(-e.deltaY * 0.0012)));
      redraw();
    };
    size();
    const watch = new ResizeObserver(size);
    watch.observe(box.current);
    el.addEventListener('webglcontextlost', lost); el.addEventListener('webglcontextrestored', back);
    el.addEventListener('wheel', wheel, { passive: false });
    return () => {
      watch.disconnect(); cancelAnimationFrame(frame.current); frame.current = 0;
      el.removeEventListener('webglcontextlost', lost); el.removeEventListener('webglcontextrestored', back); el.removeEventListener('wheel', wheel);
      if (viewer.current) viewer.current.free();
      viewer.current = null;
    };
  }, []);

  useEffect(() => {
    const stop = new AbortController();
    setState({ now: 'loading', say: '', missing: [], letters: false });
    (async () => {
      if (!jersey || !(jersey.pic || jersey.model)) throw Object.assign(new Error(), { say: 'This jersey has no 3D view.' });
      if (!viewer.current) viewer.current = makeViewer(canvas.current);
      if (!viewer.current) throw Object.assign(new Error(), { say: NO_WEBGL });
      const got = await fetchModel(`${base}${jersey.model || `jersey-3d/${jersey.pic}.bin`}?v=${encodeURIComponent(version)}`, stop.signal);
      if (stop.signal.aborted || !viewer.current) return;
      viewer.current.load(got);
      viewer.current.letter(letters.current);
      viewer.current.draw(at.current);
      setState({ now: 'ready', say: '', missing: got.missing, letters: !!got.letters });
    })().catch((err) => { if (!stop.signal.aborted) setState({ now: 'error', say: err.say || NO_ANSWER, missing: [], letters: false }); });
    return () => stop.abort();
  }, [jersey && jersey.pic, jersey && jersey.model, base, version, round]);

  useEffect(() => {
    if (state.now !== 'ready' || !viewer.current) return;
    viewer.current.letter(letters.current);
    redraw();
  }, [shown, name, number]);

  // the Studio's or a draft's own pictures over the game's; any of them may be absent
  useEffect(() => {
    if (state.now !== 'ready' || !viewer.current || !painted) return;
    ['jersey', 'pant', 'sock'].forEach((piece) => viewer.current.sheet(piece, painted[piece]));
    viewer.current.font(painted.font);
    viewer.current.places(painted.spots);
    redraw();
  }, [painted, state.now]);

  const turnTo = (turn) => { at.current = { ...at.current, turn, tilt: 0 }; redraw(); };
  const turnBy = (x, y) => {
    at.current.turn += x;
    at.current.tilt = Math.min(TILT, Math.max(-TILT, at.current.tilt + y));
    redraw();
  };
  const drag = (e) => { if (e.buttons & 1 && e.currentTarget.hasPointerCapture(e.pointerId)) turnBy(e.movementX * 0.011, e.movementY * 0.007); };
  const key = (e) => {
    const by = { ArrowLeft: [-0.2, 0], ArrowRight: [0.2, 0], ArrowUp: [0, -0.1], ArrowDown: [0, 0.1] }[e.key];
    if (by) { e.preventDefault(); e.stopPropagation(); turnBy(...by); }
  };
  const ready = state.now === 'ready';
  const gone = state.missing.map((p) => ({ pant: 'pants', sock: 'socks' }[p] || p)).join(' and ');
  return html`<div class=${cls('cm-view3d', className)} data-pad-group="jersey-view">
    <div class="cm-stage" ref=${box}>
      <canvas ref=${canvas} class=${ready ? '' : 'off'} tabindex="0" role="img"
        aria-label=${`3D view of ${(jersey && jersey.title) || 'the jersey'}. Drag or use the arrow keys to turn it.`}
        onPointerDown=${(e) => { if (e.button === 0) e.currentTarget.setPointerCapture(e.pointerId); }} onPointerMove=${drag} onKeyDown=${key}></canvas>
      ${state.now === 'loading' && html`<div class="cm-stagenote" role="status"><p>Reading the jersey…</p>
        <${ProgressBar} active=${true} indeterminate=${true} label="Reading the jersey"/></div>`}
      ${state.now === 'error' && html`<div class="cm-stagenote" role="status">${children && html`<span class="cm-stageflat">${children}</span>`}<p>${state.say}</p></div>`}
    </div>
    <div class="cm-buttons">
      ${SIDES.map(([label, turn]) => html`<${Button} key=${label} small disabled=${!ready} onClick=${() => turnTo(turn)}>${label}<//>`)}
      ${ready && state.letters && html`<${Toggle} on=${shown} onChange=${(on) => { setShown(on); if (onLetters) onLetters(on); }}>Name and number<//>`}
      <span class="cm-note">${gone ? `The game has no ${gone} for this one.` : ready ? 'Drag to turn, wheel to zoom.' : ''}</span>
    </div>
  </div>`;
}
