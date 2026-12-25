// The Textures page's left side: browse by category and team instead of having to know file names. The list itself
// is asked for in small pieces (suite_tex_browse) and kept here, never in the store. What is picked is remembered
// in `memory` while the app is open.
import { html, cls, useState, useRef, useEffect, useLayoutEffect } from '../lib.js';
import { call } from '../bridge.js';
import { Button, Empty, TextField, Toggle } from '../ui.js';

const PAGE = 60;
const RETRY_MS = [700, 2000];   // a picture that did not come is asked for again (the server can be busy)
const START = { cat: '', group: '', team: '', text: '', maps: false };
let memory = { ...START };
const names = { cat: {}, group: {}, team: {} };   // id -> label, so a choice keeps its name while a list is asked for

const NHL = /^[A-Z]{3}$/;     // the catalog's NHL team ids; other leagues have longer ones and come after
// The emulator lays a Mammoth picture over a texture only while that texture is exactly the game's own.
const UTAH = 'These are the game\'s Arizona pictures: the Utah update covers many of them with Mammoth ones while you play, but not the ones you replace here.';
const num = (n) => Number(n || 0).toLocaleString('en-US');
const leaf = (slot) => slot.slice(slot.lastIndexOf('/') + 1);

// Arrow keys (and a controller mapped to them) move to the nearest button that way; the same list first.
function step(root, from, key) {
  const down = key === 'ArrowDown', up = key === 'ArrowUp', right = key === 'ArrowRight';
  const a = from.getBoundingClientRect();
  const zone = from.closest('[data-zone]');
  const best = (list) => {
    let found = null, score = Infinity;
    for (const el of list) {
      if (el === from) continue;
      const b = el.getBoundingClientRect();
      const dx = (b.left + b.width / 2) - (a.left + a.width / 2), dy = (b.top + b.height / 2) - (a.top + a.height / 2);
      let along, across;
      if (down || up) {
        if (down ? b.top < a.bottom - 2 : b.bottom > a.top + 2) continue;
        along = Math.abs(dy); across = Math.abs(dx);
      } else {
        if (right ? b.left < a.right - 2 : b.right > a.left + 2) continue;
        along = Math.abs(dx); across = Math.abs(dy);
      }
      const s = along + across * 3;
      if (s < score) { score = s; found = el; }
    }
    return found;
  };
  const all = Array.from(root.querySelectorAll('[data-nav]'));
  return best(all.filter((el) => el.closest('[data-zone]') === zone))
    || best(all.filter((el) => el.closest('[data-zone]') !== zone));
}

// The small picture, or the size and format while there is none. A tile that goes away drops its request.
function Thumb({ row, src }) {
  const [state, setState] = useState({ src, tries: 0, bad: false });
  const now = state.src === src ? state : { src, tries: 0, bad: false };
  const img = useRef(null);
  const timer = useRef(null);
  useEffect(() => () => clearTimeout(timer.current), [src]);
  useLayoutEffect(() => () => { if (img.current) img.current.removeAttribute('src'); }, []);
  const onError = () => {
    setState({ ...now, bad: true });
    if (now.tries < RETRY_MS.length) {
      timer.current = setTimeout(() => setState({ src, tries: now.tries + 1, bad: false }), RETRY_MS[now.tries]);
    }
  };
  if (now.bad && !row.fmt) return html`<span class="cm-noimg"></span>`;
  if (now.bad) return html`<span class="cm-noimg"><b>${row.w}×${row.h}</b><i>${String(row.fmt || '').toUpperCase()}</i></span>`;
  return html`<img ref=${img} loading="lazy" decoding="async" fetchpriority="low" alt="" src=${now.tries ? `${src}&again=${now.tries}` : src} onError=${onError}/>`;
}

function Picture({ row, on, waiting, src, onPick }) {
  return html`<button type="button" data-nav class=${cls('cm-pic', on && 'on')} title=${row.slot}
      aria-pressed=${on} aria-busy=${waiting || null} onClick=${() => onPick(row.slot)}>
    <span class="cm-picbox"><${Thumb} row=${row} src=${src}/></span>
    <b class="cm-picname">${row.label || leaf(row.slot)}</b>
    <i class="cm-picfile"><bdi>${leaf(row.slot)}</bdi></i>
  </button>`;
}

export default function TextureBrowser({ u, previewBase }) {
  const [filt, setFilt] = useState(memory);
  const [res, setRes] = useState(null);
  const [failed, setFailed] = useState(false);
  const seq = useRef(0);            // only the newest question's answer is used
  const loaded = useRef(0);
  const focusMain = useRef(null);   // after a choice removed the focused button: where focus goes
  const root = useRef(null);
  const main = useRef(null);
  const [next, setNext] = useState('');     // picked while the last preview is still being made
  const sig = JSON.stringify(filt);
  const searching = !!filt.text.trim();
  const tiles = !filt.cat && !searching;
  memory = filt;

  const ask = (offset, limit, add) => {
    const n = ++seq.current;
    setFailed(false);
    call('suite_tex_browse', { ...filt, offset, limit }).then((r) => {
      if (n !== seq.current) return;
      if (!r || !r.rows) { setFailed(true); setRes((old) => old && { ...old, more: false }); return; }
      ['cats', 'groups', 'teams'].forEach((k) => (r.facets[k] || []).forEach((f) => { names[k.slice(0, -1)][f.id] = f.label; }));
      setRes((old) => {
        const rows = add && old && old.sig === sig ? old.rows.concat(r.rows) : r.rows;
        loaded.current = rows.length;
        return { sig, cat: filt.cat, gen: r.gen, total: r.total, rows, facets: r.facets, suggest: r.suggest || [], more: false };
      });
    });
  };

  useEffect(() => {
    // a new scan of the same choice keeps as many pictures as were on the screen
    const same = res && res.sig === sig;
    ask(0, tiles ? 1 : Math.min(200, Math.max(PAGE, same ? loaded.current : 0)), false);
  }, [sig, u.gen]);

  useEffect(() => { if (main.current) main.current.scrollTop = 0; }, [sig]);

  const fresh = !!res && res.sig === sig;
  const rows = fresh && !tiles ? res.rows : [];
  const facets = (res && res.facets) || { cats: [], groups: [], teams: [] };
  const change = (patch, move) => {
    if (move) focusMain.current = 0;
    setFilt({ ...filt, ...patch });
  };

  useEffect(() => {
    const at = focusMain.current;
    if (at == null || !fresh || !root.current) return;
    focusMain.current = null;
    if (root.current.contains(document.activeElement)) return;
    const list = root.current.querySelectorAll(at ? '.cm-pic' : '.cm-texmain [data-nav]');
    if (list[at]) list[at].focus();
  });

  const up = () => {
    if (filt.text) change({ text: '' }, true);
    else if (filt.group) change({ group: '' }, true);
    else if (filt.cat) change({ cat: '' }, true);
    else return false;
    return true;
  };
  const onKey = (e) => {
    const typing = e.target.tagName === 'INPUT';
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    if ((e.key === 'Escape' || (e.key === 'Backspace' && !typing)) && up()) { e.preventDefault(); e.stopPropagation(); return; }
    if (typing) {
      const first = e.key === 'ArrowDown' && root.current.querySelector('.cm-texmain [data-nav]');
      if (first) { e.preventDefault(); first.focus(); }
      return;
    }
    if (!e.key.startsWith('Arrow') || !e.target.closest('[data-nav]')) return;
    const next = step(root.current, e.target, e.key);
    e.preventDefault();
    if (next) { next.focus(); next.scrollIntoView({ block: 'nearest' }); }
  };

  const teams = (facets.teams || []).slice();
  if (filt.team && !teams.some((t) => t.id === filt.team)) teams.unshift({ id: filt.team, label: names.team[filt.team] || filt.team, count: 0 });
  const teamName = filt.team ? names.team[filt.team] || filt.team : '';
  const catName = filt.cat ? names.cat[filt.cat] || filt.cat : '';
  const groupName = filt.group ? names.group[filt.group] || filt.group : '';
  const where = [groupName || catName, teamName].filter(Boolean).join(', ');

  const chips = filt.cat
    ? (res && res.cat === filt.cat && facets.groups.length > 1 ? facets.groups : null)
    : (searching && facets.cats.length > 1 ? facets.cats : null);
  const chipKey = filt.cat ? 'group' : 'cat';

  const teamButton = (id, label, count) => html`<button key=${id || 'all'} type="button" data-nav
      class=${cls('cm-team', filt.team === id && 'on')} aria-pressed=${filt.team === id}
      onClick=${() => change({ team: id })}>
    <span>${label}</span>${count != null && html`<i>${fresh ? num(count) : ''}</i>`}
  </button>`;

  const more = () => {
    if (res.more) return;
    setRes({ ...res, more: true });
    focusMain.current = res.rows.length;
    ask(res.rows.length, PAGE, true);
  };

  const src = (key) => `${previewBase}tex-thumb/${key}.png?v=${encodeURIComponent((u.scan && u.scan.key) || '')}`;
  const picked = next || (u.picked && u.picked.slot);

  // One preview is made at a time. A picture clicked meanwhile is the one shown next (only the last one clicked).
  const pick = (slot) => {
    if (u.busy && u.picked && u.picked.loading) { setNext(slot === u.picked.slot ? '' : slot); return; }
    setNext('');
    call('suite_tex_pick', slot);
  };
  useEffect(() => {
    if (!next || u.busy) return;
    setNext('');
    call('suite_tex_pick', next);
  }, [next, u.busy]);

  return html`<div class="cm-browse" ref=${root} onKeyDown=${onKey}>
    <div class="cm-findrow">
      <${TextField} value=${filt.text} placeholder=${where ? `Search in ${where}` : 'Search all textures'}
        ariaLabel="Search textures (words, part*, kind:texturearray)" onChange=${(text) => change({ text })}/>
      <${Toggle} on=${filt.maps} onChange=${(maps) => change({ maps })} label="Show technical maps">
        <span title="Also list the helper pictures the game uses for shine and shape (normal, coeff, mask, roughness).">Show technical maps</span>
      <//>
    </div>
    <nav class="cm-crumbs" data-zone="crumbs" aria-label="Where you are">
      <button type="button" data-nav class="cm-crumb" aria-current=${!filt.cat && !searching ? 'page' : null}
        onClick=${() => change({ cat: '', group: '', text: '' }, true)}>All textures</button>
      ${filt.cat && html`<span aria-hidden="true">›</span><button type="button" data-nav class="cm-crumb"
        aria-current=${!filt.group ? 'page' : null} onClick=${() => change({ group: '', text: '' }, true)}>${catName}</button>`}
      ${filt.group && html`<span aria-hidden="true">›</span><span class="cm-crumb here">${groupName}</span>`}
      ${teamName && html`<span class="cm-crumbteam">${teamName}</span>`}
      <span class="cm-count" role="status">${!fresh ? (failed ? '' : 'Loading…') : tiles ? '' : `${num(res.total)} ${res.total === 1 ? 'texture' : 'textures'}`}</span>
    </nav>
    <div class="cm-texsplit">
      <div class="cm-teamlist" data-zone="teams" role="group" aria-label="Team">
        <div class="field-label">Team</div>
        ${teamButton('', 'All teams')}
        ${teams.map((t, i) => [
          i > 0 && NHL.test(teams[i - 1].id) && !NHL.test(t.id) && html`<div key="others" class="field-label">Other leagues</div>`,
          teamButton(t.id, t.label, t.count)])}
      </div>
      <div class="cm-texmain" data-zone="main" ref=${main}>
        ${(filt.team === 'UTA' || filt.team === 'arizona') && html`<div class="cm-note">${UTAH}</div>`}
        ${fresh && searching && res.suggest.length > 0 && html`<div class="cm-groups" role="group" aria-label="Teams with that name">
          <span class="cm-note">Team:</span>
          ${res.suggest.map((t) => html`<button key=${t.id} type="button" data-nav class="cm-group" title=${`Everything of ${t.label}${t.text ? ` that matches "${t.text}"` : ''}`}
            onClick=${() => { names.team[t.id] = t.label; change({ team: t.id, text: t.text }, true); }}>${t.label}</button>`)}
        </div>`}
        ${chips && html`<div class="cm-groups" role="group" aria-label="Narrow down">
          ${filt.cat && html`<button type="button" data-nav class=${cls('cm-group', !filt.group && 'on')}
            aria-pressed=${!filt.group} onClick=${() => change({ group: '' })}>All</button>`}
          ${chips.map((g) => html`<button key=${g.id} type="button" data-nav class=${cls('cm-group', filt[chipKey] === g.id && 'on')}
            aria-pressed=${filt[chipKey] === g.id} onClick=${() => change({ [chipKey]: g.id }, chipKey === 'cat')}>
            ${g.label} <i>${fresh ? num(g.count) : ''}</i></button>`)}
        </div>`}
        ${failed && html`<${Empty} small>The list could not be read. <${Button} small onClick=${() => ask(0, PAGE, false)}>Try again<//><//>`}
        ${tiles && fresh && html`<div class="cm-tiles">
          ${facets.cats.map((c) => html`<button key=${c.id} type="button" data-nav class="cm-tile"
              onClick=${() => change({ cat: c.id, group: '' }, true)}>
            <span class="cm-tilepics">${(c.pics || []).map((key) => html`<span key=${key} class="cm-picbox"><${Thumb} row=${{}} src=${src(key)}/></span>`)}</span>
            <b>${c.label}</b><i>${num(c.count)}</i>
          </button>`)}
        </div>`}
        ${rows.length > 0 && html`<div class="cm-grid">
          ${rows.map((row) => html`<${Picture} key=${row.key} row=${row} on=${picked === row.slot} src=${src(row.key)}
            waiting=${next === row.slot} onPick=${pick}/>`)}
        </div>`}
        ${fresh && (tiles ? facets.cats.length === 0 : res.total === 0) && html`<${Empty} small>
          ${searching ? `Nothing matches "${filt.text.trim()}"${where ? ` in ${where}` : ''}.` : 'Nothing here.'}
          ${(filt.team || filt.cat) && html` <${Button} small onClick=${() => change({ cat: '', group: '', team: '' }, true)}>${searching ? 'Search everything' : 'Show everything'}<//>`}
        <//>`}
        ${rows.length > 0 && rows.length < res.total && html`<div class="cm-more" data-zone="more">
          <button type="button" data-nav class="btn ghost" onClick=${more}>${res.more ? 'Loading…' : `Show ${num(Math.min(PAGE, res.total - rows.length))} more`}</button>
          <span class="cm-note">${num(rows.length)} of ${num(res.total)} shown</span>
        </div>`}
      </div>
    </div>
  </div>`;
}
