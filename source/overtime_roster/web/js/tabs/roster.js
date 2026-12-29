// Roster: the team's players (or the league's, or everybody) and the picked player's card, with the windows Move / trade, Release,
// New player, Check roster and the spreadsheets. Python holds the roster (app/roster_ctl.py). What is typed on the card stays here
// and goes to Python a moment later, which keeps it for each player until Apply, so a pick of another player loses nothing.
import { html, cls, useState, useEffect, useRef, useMemo } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { echo } from '../echo.js';
import { Card, Button, Segmented, Why } from '../ui.js';
import { Code } from '../rail.js';
import { cardDraft } from '../savebar.js';
import { Players, toRow } from './roster-table.js';
import { PlayerCard } from './roster-card.js';
import { MoveWindow, ReleaseWindow, NewPlayerWindow } from './roster-dialogs.js';
import { SheetsButtons, SheetsWindow, CheckWindow } from './roster-sheets.js';
import Franchise from './roster-franchise.js';

export const tip = 'Pick a player, change the card, then Apply. Ctrl+F finds a player.';

const now = { apply: null };            // the card's Apply while something is typed
export const enter = (s) => (s.card && s.drafts && s.drafts.includes(s.card.id) && !s.busy
  ? { label: 'Apply', run: () => now.apply && now.apply() } : null);

const searchBox = () => document.querySelector('.tab-roster .fr-search, .tab-roster .ro-search');
const focusRows = () => { const el = document.querySelector('.tab-roster .ro-rows'); if (el) el.focus(); };
const focusCard = () => { const el = document.querySelector('.tab-roster .ro-card input.field'); if (el) { el.focus(); el.select(); } };

export function onKey(e) {
  if (!(e.ctrlKey && !e.altKey && e.key.toLowerCase() === 'f')) return false;
  const box = searchBox();
  if (!box || box.offsetParent === null) return false;
  box.focus();
  box.select();
  return true;
}

// each message about the card carries a number that only grows: Python leaves out one that was overtaken on the way
let last = 0;
const stamp = () => { last = Math.max(last + 1, Date.now()); return last; };

function Search({ s }) {
  const [text, setText] = useState(s.query);
  const scope = useRef(s.scope);
  scope.current = s.scope;
  const box = useRef(null);
  if (!box.current) box.current = echo({ text: s.query, show: setText, send: (t) => call('roster_search', t, scope.current) });
  useEffect(() => box.current.python(s.query), [s.query]);
  useEffect(() => () => box.current.stop(), []);
  return html`<input class="field ro-search" value=${text} placeholder="Find a player" aria-label="Find a player" spellcheck="false"
    onFocus=${() => call('roster_warm')} onInput=${(e) => box.current.type(e.target.value)}
    onKeyDown=${(e) => {
      if (e.key === 'ArrowDown' || e.key === 'Enter') { e.preventDefault(); box.current.flush(); focusRows(); }
      if (e.key === 'Escape' && text) { e.stopPropagation(); box.current.type('', true); }
    }}/>`;
}

const SCOPES = [['team', 'Team', "The team's players"], ['league', 'League', 'Every player of this league'], ['all', 'All', 'Every player of the roster']];
const NOBODY = { key: null, teams: {}, rows: [] };

function List({ s, sel, onPick, open }) {
  const [list, setList] = useState(NOBODY);
  useEffect(() => {
    let live = true;
    call('roster_rows').then((r) => { if (live && r && r.rows) setList({ key: r.key, teams: r.teams, rows: r.rows.map(toRow) }); });
    return () => { live = false; };
  }, [s.rows_key]);
  const chips = (ids) => call('roster_chips', ids).then((r) => {
    if (r && r.teams) setList((l) => ({ ...l, teams: { ...l.teams, ...r.teams } }));
  });
  const own = s.scope === 'team';
  const withTeam = useMemo(() => !own || list.rows.some((r) => r.team !== s.team.id), [own, list, s.team.id]);
  const empty = list.key === null ? '' : s.query ? `Nobody called "${s.query}" ${own ? 'on this team. Try League or All.' : s.scope === 'league' ? 'in this league. Try All.' : 'in this roster.'}`
    : 'Nobody plays here.';
  const count = `${s.count.toLocaleString('en-US')} ${s.query ? 'found' : s.count === 1 ? 'player' : 'players'}`;
  return html`<${Card} title=${s.title} className="ro-players" aside=${html`${own && html`<${Code} team=${s.team} small/>`}<span>${count}</span>`}>
    <div class="ro-find">
      <${Search} s=${s}/>
      <${Segmented} className="ro-scope" value=${s.scope} options=${SCOPES.map(([value, label, title]) => ({ value, label, title }))}
        onChange=${(v) => call('roster_search', (searchBox() || {}).value || '', v)}/>
      <${Button} small className="ro-new-btn" disabled=${s.busy} onClick=${() => open('new')}
        title="Make a new player for any club or the free agents">New player...<//>
      <${Button} small className="ro-check-btn" disabled=${s.busy} onClick=${() => open('check')}
        title="What is wrong in this roster, and what the game accepts but looks odd">Check roster...<//>
      <${Button} small className="ro-utah-btn" disabled=${s.busy} onClick=${() => call('roster_utah_colours')}
        title="Writes the Utah Mammoth team colours into this roster. It is one edit: Undo takes it back. Press Save to keep it.">Utah colours<//>
      <${SheetsButtons} busy=${s.busy}/>
    </div>
    ${s.trouble.length > 0 && html`<button type="button" class="note caution ro-trouble" title=${s.trouble.join('\n')}
      onClick=${() => open('check')}>${s.trouble[0]}</button>`}
    <div class="card-body fill ro-table">
      <${Players} rows=${list.rows} teams=${list.teams} sel=${sel} place=${`${s.scope}|${s.team.id}|${s.query}`} edited=${s.edited} drafts=${s.drafts}
        onTeams=${chips} withTeam=${withTeam} empty=${empty} onPick=${onPick} onEnter=${focusCard}/>
    </div>
  <//>`;
}

// what differs from his card, as Python compares it; an overall typed along with ratings counts in any case
function differing(card, typed) {
  const same = (k) => (k === 'silver' ? typed[k].join() === card.values[k].join() : String(typed[k]).trim() === String(card.values[k]));
  const out = Object.fromEntries(Object.entries(typed).filter(([k]) => k in card.values && !same(k)));
  if ('overall' in typed && card.groups.some((g) => g.fields.some((f) => f.key in out))) out.overall = typed.overall;
  return out;
}

function Modes({ f }) {
  const value = f && f.view === 'franchise' ? 'franchise' : 'roster';
  return html`<div class="ro-modes"><${Segmented} value=${value} options=${[
      { value: 'roster', label: 'Roster', title: 'The open roster' },
      { value: 'franchise', label: 'Franchise', title: 'Look at a Franchise save' },
    ]} onChange=${(v) => call('franchise_view', v)}/></div>`;
}

export default function Roster({ go }) {
  const s = useSlice('roster');
  const f = useSlice('franchise');
  const c = s && s.card && !s.card.why ? s.card : null;
  const [draft, setDraft] = useState({ id: null, reset: null, typed: {} });
  const [check, setCheck] = useState(null);             // {id, version, reply}: what Python said about the typed values
  const [picked, setPicked] = useState(null);           // the pick, shown before Python answers
  const [shown, setShown] = useState(null);             // the window open: {what, id}
  const [sent, setSent] = useState(null);               // the card's reset when Apply or Undo was pressed: until Python fills it again
  const timer = useRef(null);
  const waiting = useRef(null);                         // typed and not sent yet: {id, typed}

  // another card, or Python applied or dropped what was typed: start from what Python keeps
  const mine = c && draft.id === c.id && draft.reset === c.reset;
  const typed = c ? differing(c, mine ? draft.typed : c.typed || {}) : {};
  const dirty = Object.keys(typed).length > 0;
  const working = !!c && sent === c.reset;
  const flush = () => {
    clearTimeout(timer.current);
    const w = waiting.current;
    waiting.current = null;
    return w ? call('roster_typed', w.id, w.typed, stamp()) : null;
  };
  useEffect(() => {
    if (waiting.current && (!c || waiting.current.id !== c.id)) flush();       // the rail moved on before it was sent
    if (c && !mine) setDraft({ id: c.id, reset: c.reset, typed: c.typed || {} });
  }, [c && c.id, c && c.reset]);
  useEffect(() => { setPicked(null); }, [s && s.selected, s && s.rows_key]);
  useEffect(() => () => flush(), []);

  const set = (k, v) => {
    const next = { ...(mine ? draft.typed : c.typed || {}), [k]: v };
    setDraft({ id: c.id, reset: c.reset, typed: next });
    const all = differing(c, next), id = c.id, version = c.version;
    waiting.current = { id, typed: all };
    clearTimeout(timer.current);
    timer.current = setTimeout(() => { const sent = flush(); if (sent) sent.then((reply) => reply && reply.problems && setCheck({ id, version, reply })); }, 250);
  };
  const stop = () => { clearTimeout(timer.current); waiting.current = null; };
  const apply = () => {
    if (!dirty || working) return Promise.resolve(true);
    stop();
    setSent(c.reset);
    const id = c.id, version = c.version;
    return call('roster_apply', id, typed, stamp()).then((r) => {
      if (r && r.applied) { setCheck(null); return true; }
      setSent(null);
      if (r && r.problems) setCheck({ id, version, reply: { ...((check && check.id === id && check.reply) || {}), problems: r.problems } });
      return false;
    });
  };
  const undo = () => {
    if (working) return;
    stop();
    setSent(c.reset);
    setCheck(null);
    const id = c.id, version = c.version;
    call('roster_undo', id, dirty ? 'typed' : 'applied', stamp()).then((r) => {
      if (!r || r.problems || r.error) setSent(null);
      if (r && r.problems) setCheck({ id, version, reply: { problems: r.problems } });
    });
  };
  const pick = (id) => {
    if (id === (picked ?? (s && s.selected))) return;
    const left = dirty ? { id: c.id, values: typed } : null;
    stop();
    setPicked(id);
    call('roster_pick', id, left, stamp());
  };
  const draftNow = dirty ? { id: c.id, values: typed } : null;
  cardDraft.current = draftNow;
  now.apply = dirty ? apply : null;

  if (f && f.view === 'franchise') {
    return html`<div class="ro-wrap"><${Modes} f=${f}/><${Franchise}/></div>`;
  }
  if (!s) return null;
  if (s.why) {
    return html`<div class="ro-wrap"><${Modes} f=${f}/><${Why} text=${s.why}>${!s.loaded && !s.busy && html`<${Button} kind="primary" onClick=${() => go('setup')}>Go to Setup<//>`}<//></div>`;
  }
  const said = check && c && check.id === c.id && check.version === c.version && dirty ? check.reply
    : check && c && check.id === c.id && check.reply.problems.some((p) => p.key === '') ? check.reply : dirty && c ? c.check : null;
  const close = () => setShown(null);
  const open = (what) => setShown({ what, id: c && c.id });
  return html`<div class="ro-wrap"><${Modes} f=${f}/>
    <div class=${cls('ro-tab', s.busy && 'busy')}>
    <${List} s=${s} sel=${picked ?? s.selected} onPick=${pick} open=${open}/>
    <${PlayerCard} c=${s.card} why=${s.count ? 'Pick a player in the list to see the card.' : 'Nobody is picked.'} busy=${s.busy} working=${working}
      values=${c ? { ...c.values, ...typed } : {}} typed=${typed} check=${said} dirty=${dirty} set=${set}
      onApply=${apply} onUndo=${undo} onMove=${() => open('move')} onRelease=${() => open('release')}/>
    ${shown && shown.what === 'move' && html`<${MoveWindow} id=${shown.id} name=${c ? c.title : ''} home=${c ? c.team.id : 0} onClose=${close}/>`}
    ${shown && shown.what === 'release' && html`<${ReleaseWindow} id=${shown.id} name=${c ? c.title : ''} onClose=${close}/>`}
    ${shown && shown.what === 'new' && html`<${NewPlayerWindow} team=${s.team.id} onClose=${close}/>`}
    ${shown && shown.what === 'check' && html`<${CheckWindow} onClose=${close}/>`}
    <${SheetsWindow}/>
  </div></div>`;
}
