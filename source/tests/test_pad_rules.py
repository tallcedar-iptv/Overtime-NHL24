"""The controller's pure rules: standard mapping only, calm repeats, dead zone, no read while hidden/running, geometry."""
import pathlib
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PAD = ROOT / 'overtime_roster' / 'web' / 'js' / 'pad.js'
NODE = shutil.which('node')

SCRIPT = r'''
const must = (ok, why) => { if (!ok) throw new Error(why); };
const eq = (a, b, why) => must(JSON.stringify(a) === JSON.stringify(b), why + ' got ' + JSON.stringify(a));
const mkBtns = () => Array.from({ length: 16 }, () => ({ pressed: false, value: 0 }));
const mkPad = (over) => Object.assign({ index: 0, connected: true, mapping: 'standard', axes: [0, 0], buttons: mkBtns() }, over || {});
const press = (pad, i, v = 1) => { pad.buttons[i] = { pressed: true, value: v }; };
const center = (id, x, y, group, w = 80, h = 30) => ({ id, x, y, w, h, group });

// standard mapping only; duplicates left alone
const bad = mkPad({ mapping: '', id: 'bad' });
const std = mkPad({ index: 2, id: 'std' });
must(standardPad([bad]) === null, 'non-standard ignored');
must(standardPad([bad, std, mkPad({ index: 3, id: 'second' })]) === std, 'first standard wins');
const untethered = mkPad({ connected: false });
must(standardPad([untethered]) === null, 'disconnected ignored');

// stick drift and dead zone
let p = mkPad();
let r = readPad(p);
must(!r.up && !r.down && !r.left && !r.right && !r.pick && !r.back, 'neutral');
p.axes = [0.2, 0.1]; r = readPad(p);
must(!r.up && !r.down && !r.left && !r.right, 'drift under dead zone');
p.axes = [0.34, 0]; r = readPad(p);
must(!r.right, '0.34 is drift');
p.axes = [0.5, 0]; r = readPad(p);
must(r.right && !r.left && !r.up && !r.down, '0.5 right');
p.axes = [0, -0.6]; r = readPad(p);
must(r.up, 'stick up');
press(p, 12); r = readPad(p);
must(r.up, 'dpad up');

// rising edge, calm repeat
let st = initialPadState();
const tick = (pad, now) => { const out = stepPad(st, readPad(pad), now); st = out.state; return out.actions; };
p = mkPad(); press(p, 0);
eq(tick(p, 0), ['pick'], 'press once');
eq(tick(p, 100), [], 'held pick does not repeat');
p.buttons[0] = { pressed: false, value: 0 }; eq(tick(p, 150), [], 'release');
press(p, 0); eq(tick(p, 200), ['pick'], 'second press');
p.buttons[0] = { pressed: false, value: 0 }; tick(p, 210);

p = mkPad(); press(p, 13);
eq(tick(p, 0), ['move:down'], 'direction first');
eq(tick(p, 419), [], 'not before delay');
eq(tick(p, 420), ['move:down'], 'first repeat at 420');
eq(tick(p, 579), [], 'calm rate');
eq(tick(p, 580), ['move:down'], 'repeat at 160');

// face buttons other than pick; L1/R1, Square, Triangle, L2, R2, Options once per press
p = mkPad(); press(p, 1); press(p, 4); press(p, 5);
eq(tick(p, 0), ['back', 'l1', 'r1'], 'back and tabs');
eq(tick(p, 1000), [], 'face/buttons never repeat');

p = mkPad(); press(p, 2); press(p, 3); press(p, 6); press(p, 7); press(p, 9);
eq(tick(p, 0), ['square', 'triangle', 'l2', 'r2', 'options'], 'new buttons');
eq(tick(p, 1000), [], 'new buttons never repeat');

// right stick: left/right once per push, up/down fast moves with calm repeats
p = mkPad(); p.axes = [0, 0, 0.8, 0];
eq(tick(p, 0), ['rside:right'], 'right stick right');
eq(tick(p, 1000), [], 'right stick side once');
p.axes = [0, 0, -0.8, 0];
eq(tick(p, 1100), ['rside:left'], 'right stick left');
p.axes = [0, 0, 0, 0.8];
eq(tick(p, 2000), ['fast:down'], 'right stick down first');
eq(tick(p, 2419), [], 'fast waits');
eq(tick(p, 2420), ['fast:down'], 'fast repeats');
eq(tick(p, 2579), [], 'fast calm rate');
eq(tick(p, 2580), ['fast:down'], 'fast repeat at 160');
p.axes = [0, 0, 0, -0.8];
eq(tick(p, 2700), ['fast:up'], 'right stick up');
// a drifting right stick does nothing
p = mkPad(); p.axes = [0, 0, 0.2, 0.2];
eq(tick(p, 0), [], 'right stick drift ignored');

// pad kind from the pad id
must(padKind(mkPad({ id: 'Xbox Wireless Controller (STANDARD GAMEPAD)' })) === 'xbox', 'xbox id');
must(padKind(mkPad({ id: 'DualSense Wireless Controller (STANDARD GAMEPAD)' })) === 'ps', 'ps id');

// pause and return with a button still held: no action until released
p = mkPad(); press(p, 0); st = initialPadState();
eq(tick(p, 0), ['pick'], 'before pause');
st = pausePad(st);
eq(tick(p, 100), [], 'still held after pause does not pick');
p.buttons[0] = { pressed: false, value: 0 };
eq(tick(p, 200), [], 'release clears wait');
press(p, 0);
eq(tick(p, 300), ['pick'], 'new press after release');

// loop: no pad, no timer; hidden/running is not read at all
function fakeEnv(over) {
  const timers = [], calls = { get: 0, raf: 0, cancel: 0 }, env = Object.assign({
    visible: true, focused: true, running: false, pad: null,
    now: () => 0,
    getGamepads: () => { calls.get++; return env.pad ? [env.pad] : []; },
    raf: (fn) => { calls.raf++; timers.push(fn); return timers.length; },
    cancel: (id) => { calls.cancel++; timers[id - 1] = null; },
    onActions: null,
  }, over || {});
  return { env, timers, calls };
}
function flush(t) {
  const fn = t.timers.find(Boolean);
  if (!fn) throw new Error('no timer');
  const i = t.timers.indexOf(fn); t.timers[i] = null;
  fn();
}
let f = fakeEnv();
let loop = createPadLoop(f.env);
loop.start();
must(f.calls.raf === 0, 'no pad: no frame runs');
must(f.calls.get === 1, 'one look at start');
loop.resume(); loop.resume();
must(f.calls.get === 1 && f.calls.raf === 0, 'no pad stays quiet');

for (const over of [{ visible: false }, { focused: false }, { running: true }]) {
  f = fakeEnv(Object.assign({ pad: mkPad() }, over));
  loop = createPadLoop(f.env);
  loop.start(); loop.connected({ gamepad: mkPad() }); loop.resume();
  must(f.calls.get === 0, 'never read when hidden/blurred/running: ' + JSON.stringify(over));
  must(f.calls.raf === 0, 'no timer when hidden/blurred/running');
}

// hidden mid-frame: cancels and does not read; coming back schedules again
f = fakeEnv({ pad: mkPad() });
loop = createPadLoop(f.env);
loop.start();
flush(f);
must(f.calls.raf === 2 && f.calls.get === 2, 'active frame poll');
f.env.visible = false;
loop.pause();
must(f.calls.get === 2 && f.calls.cancel === 1 && !loop.active(), 'hidden frame does not read');
f.env.visible = true;
loop.resume();
must(f.calls.get === 2 && f.calls.raf === 3, 'visible again schedules a frame');
flush(f);
must(f.calls.get === 3 && f.calls.raf === 4, 'visible frame reads again');

// running mid-hold: no reads, then held Cross does not fire on return
const got = [];
f = fakeEnv({ pad: mkPad() });
f.env.onActions = (a) => got.push(...a);
loop = createPadLoop(f.env);
loop.start();
flush(f);                      // neutral frame clears the first-connect wait
press(f.env.pad, 0);
flush(f);
eq(got, ['pick'], 'first pick');
f.env.running = true;
loop.pause();
const before = f.calls.get;
must(!loop.active() && f.calls.cancel === 1, 'paused');
f.env.running = false;
loop.resume();
flush(f);
must(f.calls.get === before + 1, 'resumed read');
must(got.length === 1, 'held Cross after game did nothing');
f.env.pad.buttons[0] = { pressed: false, value: 0 };
flush(f);
press(f.env.pad, 0);
flush(f);
eq(got, ['pick', 'pick'], 'new press after release works');

// the press that brings a pad in must not act: wait for every button to be up, as pause does
f = fakeEnv({ pad: mkPad() });
const gotStart = [];
f.env.onActions = (a) => gotStart.push(...a);
press(f.env.pad, 0);
loop = createPadLoop(f.env);
loop.start();
flush(f);
eq(gotStart, [], 'held Cross at start does not pick');
f.env.pad.buttons[0] = { pressed: false, value: 0 };
flush(f);
press(f.env.pad, 0);
flush(f);
eq(gotStart, ['pick'], 'new press after release works at start');

f = fakeEnv({ pad: mkPad() });
const gotConnect = [];
f.env.onActions = (a) => gotConnect.push(...a);
press(f.env.pad, 0);
loop = createPadLoop(f.env);
loop.connected({ gamepad: f.env.pad });
flush(f);
eq(gotConnect, [], 'held Cross on gamepadconnected does not pick');
f.env.pad.buttons[0] = { pressed: false, value: 0 };
flush(f);
press(f.env.pad, 0);
flush(f);
eq(gotConnect, ['pick'], 'new press after release works after connect');

// Share once per press; L3+R3 once, only both together, and both must be let go before it can fire again
const sticks = (share, l3, r3) => readPad({ buttons: Array.from({ length: 16 }, (_, i) => ({ pressed: (i === 8 && share) || (i === 10 && l3) || (i === 11 && r3) })), axes: [0, 0, 0, 0] });
let both = initialPadState();
const run = (input, now = 0) => { const out = stepPad(both, input, now); both = out.state; return out.actions; };
eq(run(sticks(true, false, false)), ['share'], 'share fires');
eq(run(sticks(true, false, false), 5000), [], 'share does not repeat');
run(sticks(false, false, false));
eq(run(sticks(false, true, false)), [], 'L3 alone');
eq(run(sticks(false, true, true)), ['play'], 'both sticks');
eq(run(sticks(false, true, true), 5000), [], 'held sticks do not repeat');
eq(run(sticks(false, true, false)), [], 'one let go');
eq(run(sticks(false, true, true)), [], 'pressed again while the other stayed down');
run(sticks(false, false, false));
eq(run(sticks(false, true, true)), ['play'], 'after both were let go');
both = pausePad(both);
eq(run(sticks(false, true, true)), [], 'held from behind the game');
eq(run(sticks(true, false, false)), [], 'share held from behind the game');

// geometry: same group first, then nearest group
const items = [
  center('a1', 0, 0, 'A'), center('a2', 100, 0, 'A'), center('a3', 0, 80, 'A'),
  center('b1', 300, 0, 'B'), center('b2', 300, 80, 'B'),
];
must(nextInDirection(items, 'a1', 'right') === 'a2', 'same group right');
must(nextInDirection(items, 'a1', 'down') === 'a3', 'same group down');
must(nextInDirection(items, 'a2', 'right') === 'b1', 'next group right');
must(nextInDirection(items, 'b1', 'left') === 'a2', 'group left');
must(nextInDirection(items, 'a2', 'up') === null, 'nothing up');
// a near row whose box overlaps the current one wins over a far row that only lines up on its centre
const bands = [
  center('s', 20, 0, 'G', 159, 28), center('near', 1, 31, 'G', 148, 16), center('far', 20, 90, 'G', 159, 28),
];
must(nextInDirection(bands, 's', 'down') === 'near', 'the overlapping row wins');
console.log('OK');
'''


@pytest.mark.skipif(NODE is None, reason='node is not installed')
def test_pad_rules():
    text = PAD.read_text(encoding='utf-8')
    code = '\n'.join(line for line in text.splitlines() if not line.strip().startswith('//')).replace('export ', '')
    done = subprocess.run([NODE, '--input-type=module', '-'], input=code + SCRIPT, capture_output=True, text=True,
                          encoding='utf-8', timeout=60)
    assert done.returncode == 0 and done.stdout.strip() == 'OK', done.stderr or done.stdout
    assert 'setInterval' not in text
    assert 'summary' in text and 'select.st-select' in text
