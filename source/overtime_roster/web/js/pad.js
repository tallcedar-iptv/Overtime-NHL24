// The controller: one pad with the `standard` mapping moves the page's focus by where controls are on screen.
// No pad, no timer. A hidden window, a blurred window or a running game is never read; a held button from behind the
// game must be let go before it can fire here. Pure parts are exported for tests (docs/CONTRACT.md "The pad").
export const DEAD = 0.35;
export const RDEAD = 0.5;
export const REPEAT_DELAY = 420;
export const REPEAT_RATE = 160;
export const FAST_DELAY = 420;
export const FAST_RATE = 160;
export const TOUCH_NOTE_KEY = 'overtime24.pad.touchnote';
export const TOUCH_NOTE = 'Use the Windows touch keyboard to type.';

const PICK = 0, BACK = 1, SQUARE = 2, TRIANGLE = 3, L1 = 4, R1 = 5, L2 = 6, R2 = 7, SHARE = 8, OPTIONS = 9, L3 = 10, R3 = 11;
const DUP = 12, DDOWN = 13, DLEFT = 14, DRIGHT = 15;

const btn = (b) => !!(b && (typeof b === 'object' ? (b.pressed || (b.value || 0) > 0.5) : b));

// the one standard-mapped connected pad; a pad without the standard mapping, or a duplicate, is left alone
export function standardPad(pads) {
  if (!pads) return null;
  for (const p of pads) {
    if (p && p.connected !== false && p.mapping === 'standard') return p;
  }
  return null;
}

// the pad's own kind from its id: PlayStation glyphs otherwise, Xbox glyphs for an Xbox pad
export function padKind(pad) {
  const id = String((pad && pad.id) || '').toLowerCase();
  return /xbox|xinput|045e|series [xs]|gamesir.*xbox|8bitdo.*xbox/.test(id) ? 'xbox' : 'ps';
}

// one pad frame as booleans: D-pad or left stick for moving, right stick for subpages and fast lists
export function readPad(pad) {
  const b = (i) => btn(pad && pad.buttons && pad.buttons[i]);
  const axes = (pad && pad.axes) || [];
  const x = Number(axes[0]) || 0, y = Number(axes[1]) || 0;
  const live = Math.hypot(x, y) > DEAD;
  const horizontal = live && Math.abs(x) >= Math.abs(y);
  const vertical = live && Math.abs(y) > Math.abs(x);
  const rx = Number(axes[2]) || 0, ry = Number(axes[3]) || 0;
  const rlive = Math.hypot(rx, ry) > RDEAD;
  const rh = rlive && Math.abs(rx) >= Math.abs(ry);
  const rv = rlive && Math.abs(ry) > Math.abs(rx);
  return {
    pick: b(PICK), back: b(BACK), square: b(SQUARE), triangle: b(TRIANGLE),
    l1: b(L1), r1: b(R1), l2: b(L2), r2: b(R2), options: b(OPTIONS), share: b(SHARE), l3: b(L3), r3: b(R3),
    up: b(DUP) || (vertical && y < 0),
    down: b(DDOWN) || (vertical && y > 0),
    left: b(DLEFT) || (horizontal && x < 0),
    right: b(DRIGHT) || (horizontal && x > 0),
    rleft: rh && rx < 0, rright: rh && rx > 0,
    rup: rv && ry < 0, rdown: rv && ry > 0,
  };
}

export function neutral(input) {
  return !input || !(input.pick || input.back || input.square || input.triangle || input.l1 || input.r1
    || input.l2 || input.r2 || input.options || input.share || input.l3 || input.r3 || input.up || input.down || input.left || input.right
    || input.rleft || input.rright || input.rup || input.rdown);
}

export function initialPadState() {
  return { wait: false, pick: false, back: false, square: false, triangle: false, l1: false, r1: false,
    l2: false, r2: false, options: false, share: false, sticks: false, rleft: false, rright: false,
    dir: '', dirAt: 0, fast: '', fastAt: 0 };
}

// pause/blur/disconnect: drop repeats and require every button to be up before accepting input again
export function pausePad(state) {
  return { ...initialPadState(), wait: true };
}

// rising edge for the buttons; calm repeat for held directions and for fast list moves on the right stick
export function stepPad(state, input, now) {
  if (state.wait) {
    if (!neutral(input)) return { state, actions: [] };
    return { state: { ...initialPadState(), wait: false }, actions: [] };
  }
  const actions = [];
  const next = { ...state, wait: false };
  const edge = (flag, name) => {
    if (input[flag] && !state[flag]) actions.push(name);
    next[flag] = input[flag];
  };
  edge('pick', 'pick'); edge('back', 'back'); edge('square', 'square'); edge('triangle', 'triangle');
  edge('l1', 'l1'); edge('r1', 'r1'); edge('l2', 'l2'); edge('r2', 'r2'); edge('options', 'options');
  edge('share', 'share');
  edge('rleft', 'rside:left'); edge('rright', 'rside:right');
  // L3 and R3 together, once: both must be let go before the pair can fire again
  if (!state.sticks && input.l3 && input.r3) { actions.push('play'); next.sticks = true; }
  else next.sticks = !!(state.sticks && (input.l3 || input.r3));

  const dir = input.up ? 'up' : input.down ? 'down' : input.left ? 'left' : input.right ? 'right' : '';
  if (dir) {
    if (dir !== state.dir) { actions.push(`move:${dir}`); next.dir = dir; next.dirAt = now + REPEAT_DELAY; }
    else if (now >= state.dirAt) { actions.push(`move:${dir}`); next.dirAt = now + REPEAT_RATE; }
  } else { next.dir = ''; next.dirAt = 0; }

  const fast = input.rup ? 'up' : input.rdown ? 'down' : '';
  if (fast) {
    if (fast !== state.fast) { actions.push(`fast:${fast}`); next.fast = fast; next.fastAt = now + FAST_DELAY; }
    else if (now >= state.fastAt) { actions.push(`fast:${fast}`); next.fastAt = now + FAST_RATE; }
  } else { next.fast = ''; next.fastAt = 0; }
  return { state: next, actions };
}

// the loop starts only after a standard pad is known or seen once; no pad means no frame is scheduled
export function createPadLoop(env) {
  let raf = 0, known = false, state = pausePad(initialPadState());
  const flag = (v) => (typeof v === 'function' ? v() : v);
  const allowed = () => !!(flag(env.visible) && flag(env.focused) && !flag(env.running));
  const stop = () => {
    if (raf) { env.cancel(raf); raf = 0; }
    state = pausePad(state);
  };
  function tick() {
    raf = 0;
    if (!allowed()) { stop(); return; }
    const pads = env.getGamepads() || [];
    const pad = standardPad(pads);
    if (!pad) { known = false; stop(); return; }
    const out = stepPad(state, readPad(pad), env.now());
    state = out.state;
    if (out.actions.length && env.onActions) env.onActions(out.actions);
    if (allowed() && known) raf = env.raf(tick);
  }
  function wake() {
    if (raf || !allowed() || !known) return;
    raf = env.raf(tick);
  }
  return {
    start() {
      if (known || !allowed()) return;
      const pads = env.getGamepads() || [];
      known = !!standardPad(pads);
      if (!known) return;
      state = pausePad(initialPadState());
      raf = env.raf(tick);
    },
    connected(e) {
      if (e && e.gamepad && e.gamepad.mapping !== 'standard') return;
      known = true;
      state = pausePad(initialPadState());
      wake();
    },
    disconnected() { known = false; stop(); },
    pause() { stop(); },
    resume() { wake(); },
    tick,
    active: () => !!raf,
  };
}

// the nearest control in a direction: same marked group first, then any group; by place on the screen.
// A control whose band overlaps the current one along the other axis wins over a far row that only lines up on its centre.
export function nextInDirection(items, currentId, dir) {
  const cur = items.find((i) => i.id === currentId);
  if (!cur) return null;
  const a = { left: cur.x, top: cur.y, right: cur.x + cur.w, bottom: cur.y + cur.h };
  const down = dir === 'down', up = dir === 'up', right = dir === 'right';
  const best = (list) => {
    let found = null, score = Infinity, foundBand = null, bandScore = Infinity;
    for (const el of list) {
      if (el.id === currentId) continue;
      const b = { left: el.x, top: el.y, right: el.x + el.w, bottom: el.y + el.h };
      const dx = (b.left + b.right) / 2 - (a.left + a.right) / 2;
      const dy = (b.top + b.bottom) / 2 - (a.top + a.bottom) / 2;
      let along, across, band;
      if (down || up) {
        if (down ? b.top < a.bottom - 2 : b.bottom > a.top + 2) continue;
        along = Math.abs(dy); across = Math.abs(dx);
        band = b.left < a.right - 2 && b.right > a.left + 2;
      } else {
        if (right ? b.left < a.right - 2 : b.right > a.left + 2) continue;
        along = Math.abs(dx); across = Math.abs(dy);
        band = b.top < a.bottom - 2 && b.bottom > a.top + 2;
      }
      const s = along + across * 3;
      if (s < score) { score = s; found = el.id; }
      const bs = along * 1000 + across;
      if (band && bs < bandScore) { bandScore = bs; foundBand = el.id; }
    }
    return foundBand || found;
  };
  const same = (el) => cur.group !== undefined && cur.group !== null && el.group === cur.group;
  const rest = items.filter((i) => !same(i));
  return best(items.filter((i) => i !== cur && same(i))) || best(rest);
}

export const FOCUSABLE = 'button, a[href], input, select, textarea, summary, [tabindex], [role="tab"], [data-pad]';

// A setting's row with a note carries data-pad-info and a "?" (ui.js Info). Options, with the focus on or inside such a
// row, opens and closes that note; so no one has to steer to the "?".
export function infoRow(doc) {
  const el = doc.activeElement;
  return el && el.closest ? el.closest('[data-pad-info]') : null;
}

const openInfo = (doc) => doc.querySelector('.info-dot[aria-expanded="true"]');

function closeInfo(win) {
  win.dispatchEvent(new win.KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
}

// true when the focus is on such a row: its note was opened or closed
export function toggleInfo(win) {
  const row = infoRow(win.document);
  const dot = row && row.querySelector('.info-dot');
  if (!dot) return false;
  if (dot.getAttribute('aria-expanded') === 'true') closeInfo(win); else dot.click();
  return true;
}

// the "?" of a row is no stop for the pad while the row has a control of its own
function extraDot(el) {
  const row = el.matches && el.matches('.info-dot') && el.closest('[data-pad-info]');
  return !!row && Array.from(row.querySelectorAll(FOCUSABLE)).some((o) => !o.matches('.info-dot') && usable(o));
}

function usable(el) {
  if (!el) return false;
  if (el.disabled || el.getAttribute('aria-disabled') === 'true') return false;
  if (el.closest && el.closest('[hidden], [aria-hidden="true"]')) return false;
  const shut = el.closest && el.closest('details:not([open])');
  if (shut && !(el.tagName === 'SUMMARY' && el.parentElement === shut)) return false;
  if (el.tabIndex < 0 && !el.hasAttribute('data-pad')) return false;
  const win = el.ownerDocument && el.ownerDocument.defaultView;
  const view = win && win.getComputedStyle ? win.getComputedStyle(el) : null;
  if (view && (view.visibility === 'hidden' || view.visibility === 'collapse')) return false;
  return typeof el.getClientRects === 'function' ? el.getClientRects().length > 0 : true;
}

function topModal(doc) {
  const modals = Array.from(doc.querySelectorAll('.modal-back')).filter((m) => usable(m) || m.getClientRects().length > 0);
  return modals.length ? modals[modals.length - 1] : null;
}

function pageRoot(doc, tab) {
  if (!tab) return null;
  return doc.querySelector(`.pane:not([hidden]).tab-${tab}, .tpane:not([hidden]).tab-${tab}`);
}

function controls(doc, scope) {
  if (!scope) return [];
  const all = Array.from(scope.querySelectorAll(FOCUSABLE)).filter((el) => usable(el) && !extraDot(el));
  return all.map((el) => {
    const r = el.getBoundingClientRect();
    return { el, id: el, group: el.closest('[data-pad-group]'), x: r.left, y: r.top, w: r.width, h: r.height };
  }).filter((i) => i.w > 0 && i.h > 0);
}

function isText(el) {
  if (!el) return false;
  if (el.matches('textarea')) return true;
  if (el.isContentEditable) return true;
  if (!el.matches('input')) return false;
  return !/^(checkbox|radio|range|button|submit|reset|file|hidden)$/i.test(el.type || 'text');
}

function firstControl(scope) {
  if (!scope) return null;
  return Array.from(scope.querySelectorAll(FOCUSABLE)).find((el) => usable(el) && !extraDot(el)) || null;
}

function setMode(win, mode) {
  const cl = win.document.documentElement.classList;
  cl.toggle('input-pad', mode === 'pad');
  cl.toggle('input-key', mode === 'key');
}

function dispatchKey(win, el, key) {
  el.dispatchEvent(new win.KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }));
}

function changeSelect(el, delta) {
  const opts = Array.from(el.options || []).filter((o) => !o.disabled);
  if (opts.length < 2) return;
  let at = opts.indexOf(el.options[el.selectedIndex]);
  if (at < 0) at = 0;
  const next = opts[(at + delta + opts.length) % opts.length];
  if (el.value !== next.value) {
    el.value = next.value;
    el.dispatchEvent(new Event('change', { bubbles: true }));
  }
}

function changeRange(el, delta) {
  const min = Number(el.min || 0), max = Number(el.max || 100), step = Number(el.step || 1) || 1;
  const now = Number(el.value || 0);
  const next = Math.min(max, Math.max(min, Math.round((now + step * delta) / step) * step));
  if (next === now) return;
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value');
  if (setter && setter.set) setter.set.call(el, String(next)); else el.value = String(next);
  el.dispatchEvent(new Event('input', { bubbles: true }));
  el.dispatchEvent(new Event('change', { bubbles: true }));
}

// Install the runtime on the real page. All reading is event driven; `getRunning` is the app's own play state.
export function installPad(options = {}) {
  const win = options.window || window;
  const doc = win.document;
  const nav = options.navigator || win.navigator;
  const getRunning = options.getRunning || (() => false);
  const getBusy = options.getBusy || (() => false);
  const getTab = options.getTab || (() => '');
  const remembered = new Map();
  let phase = null;                    // last modal/scope remembered
  let noteShown = false;

  function rememberKey(el) {
    if (el && el.closest && el.closest('.modal-back')) return 'dialog';
    return getTab() || 'page';
  }
  function noteText(el) {
    if (!isText(el) || noteShown) return;
    noteShown = true;
    try {
      if (win.localStorage && win.localStorage.getItem(TOUCH_NOTE_KEY) === '1') return;
      if (win.localStorage) win.localStorage.setItem(TOUCH_NOTE_KEY, '1');
    } catch (err) { /* storage is a memory: the note still shows once this run */ }
    win.dispatchEvent(new win.CustomEvent('ot-toast', { detail: { text: TOUCH_NOTE, tone: '' } }));
  }
  function focusEl(el) {
    if (!el) return;
    setMode(win, 'pad');
    try { el.focus({ preventScroll: true }); } catch (err) { try { el.focus(); } catch (err2) { /* gone */ } }
    if (el.closest) {
      const list = el.closest('[data-pad-list]');
      if (list && list.scrollIntoView && el.scrollIntoView) el.scrollIntoView({ block: 'nearest', inline: 'nearest' });
      noteText(el);
    }
    remembered.set(rememberKey(el), el);
  }
  function scopeNow() {
    const modal = topModal(doc);
    return modal ? { scope: modal, modal: true } : { scope: doc.getElementById('app') || doc.body, modal: false };
  }
  function defaultFor(scope, modal) {
    if (modal) return firstControl(scope);
    const tab = getTab();
    return firstControl(pageRoot(doc, tab)) || firstControl(scope);
  }
  function currentTarget(scope, modal) {
    let cur = doc.activeElement;
    if (cur && cur !== doc.body && cur !== scope && scope.contains(cur) && usable(cur)) return cur;
    const key = modal ? 'dialog' : (getTab() || 'page');
    const mem = remembered.get(key);
    if (mem && scope.contains(mem) && usable(mem)) return mem;
    return defaultFor(scope, modal);
  }
  function move(dir) {
    const { scope, modal } = scopeNow();
    let cur = currentTarget(scope, modal);
    if (!cur) return;
    setMode(win, 'pad');
    const active = doc.activeElement;
    const live = active && active !== doc.body && active !== scope && scope.contains(active) && usable(active);
    if (!live) { focusEl(cur); return; }
    remembered.set(modal ? 'dialog' : (getTab() || 'page'), cur);
    const openPan = doc.querySelector('.dd.open .pan');
    if (openPan) {
      // an open dropdown keeps the highlight inside its own panel; the panel's Arrow keys wrap round its items
      const inside = active && openPan.contains(active);
      if (!inside) {
        const first = openPan.querySelector('.pan-item:not(:disabled), button:not(:disabled), [role="menuitem"]:not(:disabled)');
        if (first && usable(first)) { focusEl(first); return; }
      }
      if (dir === 'left' || dir === 'right') {
        if (inside && active.matches && active.matches('select') && usable(active)) {
          changeSelect(active, dir === 'right' ? 1 : -1);
          return;
        }
      }
      const key = dir === 'up' || dir === 'left' ? 'ArrowUp' : 'ArrowDown';
      dispatchKey(win, inside ? active : openPan, key);
      return;
    }
    if (cur.matches && cur.matches('.tbl-body') && (dir === 'up' || dir === 'down')) {
      dispatchKey(win, cur, dir === 'up' ? 'ArrowUp' : 'ArrowDown');
      return;
    }
    if (cur.matches && cur.matches('[data-step], [data-slider]') && (dir === 'left' || dir === 'right')) {
      dispatchKey(win, cur, dir === 'left' ? 'ArrowLeft' : 'ArrowRight');
      return;
    }
    if (cur.matches && cur.matches('select.st-select') && (dir === 'left' || dir === 'right')) {
      // the arrows round a Strategy choice are the step buttons; left/right reaches them, Cross cycles the list
      const sib = dir === 'left' ? cur.previousElementSibling : cur.nextElementSibling;
      if (sib && sib.matches && sib.matches('button.st-arrow') && usable(sib)) { focusEl(sib); return; }
    }
    if (cur.matches && cur.matches('select') && (dir === 'left' || dir === 'right')) {
      changeSelect(cur, dir === 'right' ? 1 : -1);
      return;
    }
    if (cur.matches && cur.matches('input[type=range]') && (dir === 'left' || dir === 'right')) {
      changeRange(cur, dir === 'right' ? 1 : -1);
      return;
    }
    const items = controls(doc, scope);
    if (!modal && dir === 'down' && active.closest && active.closest('.pagebar')) {
      const page = pageRoot(doc, getTab());
      const curItem = items.find((i) => i.el === cur);
      const inner = page && curItem ? controls(doc, page) : [];
      const into = inner.length ? nextInDirection([curItem, ...inner], cur, dir) : null;
      if (into) { focusEl(into); return; }
    }
    const next = nextInDirection(items, cur, dir);
    if (next) focusEl(next);
    else if (doc.activeElement !== cur) focusEl(cur);
  }
  function pick() {
    const { scope, modal } = scopeNow();
    const cur = currentTarget(scope, modal);
    if (!cur) return;
    setMode(win, 'pad');
    focusEl(cur);
    if (cur.matches && cur.matches('.tbl-body')) { dispatchKey(win, cur, 'Enter'); return; }
    if (cur.matches && cur.matches('select')) { changeSelect(cur, 1); return; }
    if (cur.matches && cur.matches('input[type=range]')) return;
    if (isText(cur)) { noteText(cur); return; }
    if (cur.click) cur.click();
  }
  function back() {
    if (openInfo(doc)) { closeInfo(win); return; }
    const modal = topModal(doc);
    if (modal) { win.dispatchEvent(new win.KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true })); return; }
    if (doc.querySelector('.dd.open')) { win.dispatchEvent(new win.KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true })); return; }
    if (options.onBack) options.onBack(); else if (remembered.size) { /* tab history is main.js's job */ }
  }
  function openDrop(which) {
    const scope = topModal(doc) || doc.getElementById('app') || doc;
    const btn = Array.from(doc.querySelectorAll(`[data-drop="${which}"] .dd-btn, [data-drop="${which}"] > button`))
      .find((el) => scope.contains(el) && usable(el));
    if (!btn) return;
    setMode(win, 'pad');
    if (btn.closest('.dd').classList.contains('open')) {
      const first = btn.closest('.dd').querySelector('.pan button:not(:disabled), .pan [role="menuitem"]:not(:disabled)');
      if (first && usable(first)) focusEl(first);
      return;
    }
    btn.click();
  }
  function focusSearch() {
    const modal = topModal(doc);
    const scope = modal || doc.getElementById('app') || doc;
    const el = Array.from(scope.querySelectorAll('[data-pad-search]')).find(usable);
    if (el) focusEl(el);
  }
  function squareAct() {
    const modal = topModal(doc);
    const scope = modal || doc;
    const list = Array.from(scope.querySelectorAll('[data-pad-square]')).filter(usable);
    const el = list.find((x) => !x.disabled && x.getAttribute('aria-disabled') !== 'true');
    if (el) { setMode(win, 'pad'); focusEl(el); if (el.click) el.click(); }
  }
  function fastMove(dir) {
    for (let i = 0; i < 3; i++) move(dir);
  }
  function doActions(actions) {
    setMode(win, 'pad');
    for (const action of actions) {
      const modal = topModal(doc);
      if (modal && (action === 'l1' || action === 'r1')) continue;   // a dialog holds focus until it closes
      const typing = isText(doc.activeElement);
      if ((modal || getBusy() || typing) && (action === 'share' || action === 'play')) continue;   // nothing starts behind a window, during a job or while text is typed
      if (action.startsWith('move:')) move(action.slice(5));
      else if (action.startsWith('fast:')) fastMove(action.slice(5));
      else if (action.startsWith('rside:')) { const d = action.slice(6) === 'left' ? -1 : 1; if (options.onSub) options.onSub(d); }
      else if (action === 'pick') pick();
      else if (action === 'back') back();
      else if (action === 'l1') { if (options.onTab) options.onTab(-1); }
      else if (action === 'r1') { if (options.onTab) options.onTab(1); }
      else if (action === 'l2') openDrop('main');
      else if (action === 'r2') openDrop('second');
      else if (action === 'options') { if (!toggleInfo(win)) openDrop('tools'); }
      else if (action === 'square') squareAct();
      else if (action === 'triangle') focusSearch();
      else if (action === 'share') { if (options.onShare) options.onShare(); }
      else if (action === 'play') { if (options.onPlay) options.onPlay(); }
    }
  }
  const loop = createPadLoop({
    visible: () => doc.visibilityState === 'visible',
    focused: () => doc.hasFocus(),
    running: () => !!getRunning(),
    getGamepads: () => {
      const pads = (nav && nav.getGamepads ? nav.getGamepads() : []) || [];
      const p = standardPad(pads);
      if (p) noteKind(p);
      return pads;
    },
    now: () => (win.performance && win.performance.now ? win.performance.now() : Date.now()),
    raf: (fn) => win.requestAnimationFrame(fn),
    cancel: (id) => win.cancelAnimationFrame(id),
    onActions: doActions,
  });
  const noteKind = (pad) => {
    const kind = padKind(pad);
    win.document.documentElement.dataset.padKind = kind;
    if (options.onKind) options.onKind(kind);
  };
  const onConn = (e) => {
    if (e && e.gamepad) noteKind(e.gamepad);
    loop.connected(e);
  };
  const onDisc = () => loop.disconnected();
  const onFocus = () => loop.resume();
  const onBlur = () => loop.pause();
  const onVis = () => { if (doc.visibilityState === 'visible') loop.resume(); else loop.pause(); };
  const onPointer = () => setMode(win, 'pointer');
  const onKey = (e) => { if (e.isTrusted !== false) setMode(win, 'key'); };
  const onFocusIn = (e) => {
    if (!e.target || !e.target.closest) return;
    remembered.set(rememberKey(e.target), e.target);
  };
  let started = false;
  return {
    start() {
      if (started) return;
      started = true;
      win.addEventListener('gamepadconnected', onConn);
      win.addEventListener('gamepaddisconnected', onDisc);
      win.addEventListener('focus', onFocus);
      win.addEventListener('blur', onBlur);
      win.addEventListener('keydown', onKey, true);
      win.addEventListener('pointerdown', onPointer, true);
      doc.addEventListener('visibilitychange', onVis);
      doc.addEventListener('focusin', onFocusIn, true);
      loop.start();
    },
    destroy() {
      if (!started) return;
      started = false;
      win.removeEventListener('gamepadconnected', onConn);
      win.removeEventListener('gamepaddisconnected', onDisc);
      win.removeEventListener('focus', onFocus);
      win.removeEventListener('blur', onBlur);
      win.removeEventListener('keydown', onKey, true);
      win.removeEventListener('pointerdown', onPointer, true);
      doc.removeEventListener('visibilitychange', onVis);
      doc.removeEventListener('focusin', onFocusIn, true);
      loop.pause();
    },
    setRunning(on) { if (on) loop.pause(); else loop.resume(); },
    refresh() { loop.resume(); },
    focusPage() {
      const { scope, modal } = scopeNow();
      if (modal) return;
      const el = defaultFor(scope, false);
      if (el) focusEl(el);
    },
  };
}
