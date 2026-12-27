// A box whose text Python also holds: typing shows at once, and Python's answers to earlier letters never overwrite it.
// Python's text is taken over only when nothing was typed, sent or awaited for `quiet` ms.
export const tidy = (t) => String(t || '').split(/\s+/).filter(Boolean).join(' ').slice(0, 60);   // as Python keeps it

export function echo({ text, show, send, delay = 70, quiet = 400, late = 2500 }) {
  let shown = text, theirs = text, unsent = false, waiting = 0, sendTimer = null, quietTimer = null, answered = true;
  const held = () => unsent || waiting > 0 || quietTimer !== null;
  const follow = () => { if (tidy(shown) !== tidy(theirs)) { shown = theirs; show(theirs); } };
  const settle = () => {
    clearTimeout(quietTimer);
    quietTimer = setTimeout(() => {
      quietTimer = null;
      if (held()) return;
      if (answered) follow();         // not back to the text from before a slow answer, unless none comes
      else { answered = true; quietTimer = setTimeout(() => { quietTimer = null; if (!held()) follow(); }, late); }
    }, quiet);
  };
  const flush = () => {
    clearTimeout(sendTimer);
    unsent = false;
    waiting += 1;
    answered = false;
    const done = () => { waiting -= 1; settle(); };
    Promise.resolve(send(shown)).then(done, done);
  };
  return {
    type(t, now) { shown = t; unsent = true; show(t); clearTimeout(sendTimer); if (now) flush(); else sendTimer = setTimeout(flush, delay); },
    flush() { if (unsent) flush(); },
    python(t) { theirs = t; answered = true; if (!held()) follow(); },
    stop() { clearTimeout(sendTimer); clearTimeout(quietTimer); },
  };
}
