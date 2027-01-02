// Roster: the team's players (or the league's, or everybody) and the picked player's card, with the windows Move / trade, Release,
// New player, Check roster and the spreadsheets. Python holds the roster (app/roster_ctl.py). What is typed on the card stays here
// and goes to Python a moment later, which keeps it for each player until Apply, so a pick of another player loses nothing.
import { html, cls, useState, useEffect, useRef, useMemo } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { echo } from '../echo.js';
import { Button, Dropdown, Glyph, StepRow, Why } from '../ui.js';
import { setCardDraft, cardDraftUndo } from '../savebar.js';
import { useRegisterMore, useRegisterBar } from '../pagemore.js';
import { Players, toRow } from './roster-table.js';
import { PlayerCard } from './roster-card.js';
import { MoveWindow, ReleaseWindow, NewPlayerWindow } from './roster-dialogs.js';
import { PathWindow, SheetsWindow, CheckWindow } from './roster-sheets.js';
import Franchise, { franchiseMore } from './roster-franchise.js';

export const tip = 'Pick a player. Edit opens the boxes. Ctrl+F finds a player.';
let viewNow = null;                    // which subpage of the team tab is showing (Roster / Franchise)
export const subStep = () => call('franchise_view', viewNow === 'franchise' ? 'roster' : 'franchise');

const now = { apply: null };            // the card's Apply while something is typed
export const enter = (s) => (s.card && s.drafts && s.drafts.includes(s.card.id) && !s.busy
  ? { label: 'Apply', run: () => now.apply && now.apply() } : null);

const searchBox = () => document.querySelector('.tab-roster .fr-search, .tab-roster .ro-search');
const focusRows = () => { const el = document.querySelector('.tab-roster .ro-rows'); if (el) el.focus(); };
const focusCard = () => {                       // the first box when the card is open, else its Edit button
  const el = document.querySelector('.tab-roster .ro-card input.field') || document.querySelector('.tab-roster .ro-card .ro-edit');
  if (el) { el.focus(); if (el.select) el.select(); }
};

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
  return html`<input class="ro-search" data-pad-search value=${text} placeholder="Find a player" aria-label="Find a player" spellcheck="false"
    onFocus=${() => call('roster_warm')} onInput=${(e) => box.current.type(e.target.value)}
    onKeyDown=${(e) => {
      if (e.key === 'ArrowDown' || e.key === 'Enter') { e.preventDefault(); box.current.flush(); focusRows(); }
      if (e.key === 'Escape' && text) { e.stopPropagation(); box.current.type('', true); }
    }}/>`;
}

const SCOPES = [['team', 'This team', "The team's players"], ['league', 'This league', 'Every player of this league'], ['all', 'Everyone', 'Every player of the roster']];
const NOBODY = { key: null, teams: {}, rows: [] };
const sortOf = (key, dir) => ({ key, dir });
const PROSPECT_SORTS = [['name', 'Name', 1], ['position', 'Position', 1], ['club', 'Team', 1], ['overall', 'Overall', -1],
  ['draft', 'Draft', 1], ['age', 'Age', 1], ['amount', 'Contract', -1], ['years', 'Years', -1]];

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
  const empty = list.key === null ? '' : s.query ? `Nobody called "${s.query}" ${own ? 'on this team. Try This league or Everyone.' : s.scope === 'league' ? 'in this league. Try Everyone.' : 'in this roster.'}`
    : 'Nobody plays here.';
  const count = `${s.count.toLocaleString('en-US')} ${s.query ? 'found' : s.count === 1 ? 'player' : 'players'}`;
  return html`<div class="ro-players">
    <div class="ro-find">
      <label class="find ro-findbox">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" aria-hidden="true"
          ><circle cx="10" cy="10" r="6.5"/><path d="m15 15 6 6"/></svg>
        <${Search} s=${s}/>
        <${Glyph} k="TRIANGLE" round/>
      </label>
      <span class="ro-count">${count}</span>
      <${Button} small className="ro-new-btn" disabled=${!!s.busy} onClick=${() => open('new')}
        title="Make a new player for any club or the free agents">New player...<//>
      <${Button} small className="ro-new-btn ro-photos-btn" disabled=${!!s.busy} onClick=${() => call('roster_photos')}
        title="Reads the player photos in the game, also those of a mod, and gives them to players who have none. It is one edit: Undo takes it back. Press Save to keep it.">Scan photos<//>
    </div>
    <div class="ro-scope" role="group" aria-label="Show">
      ${SCOPES.map(([value, label, title]) => html`<button type="button" key=${value} data-scope=${value} title=${title}
        aria-pressed=${s.scope === value} class=${cls(s.scope === value && 'on')} disabled=${!!s.busy}
        onClick=${() => call('roster_search', (searchBox() || {}).value || '', value)}>${label}</button>`)}
    </div>
    ${s.trouble.length > 0 && html`<button type="button" class="note caution ro-trouble" title=${s.trouble.join('\n')}
      onClick=${() => open('check')}>${s.trouble[0]}</button>`}
    <div class="ro-table">
      <${Players} rows=${list.rows} teams=${list.teams} sel=${sel} place=${`${s.scope}|${s.team.id}|${s.query}`} edited=${s.edited} drafts=${s.drafts}
        onTeams=${chips} withTeam=${withTeam} empty=${empty} onPick=${onPick} onEnter=${focusCard}/>
    </div>
  </div>`;
}

// what differs from his card, as Python compares it; an overall typed along with ratings counts in any case
function differing(card, typed) {
  const same = (k) => (k === 'silver' ? typed[k].join() === card.values[k].join() : String(typed[k]).trim() === String(card.values[k]));
  const out = Object.fromEntries(Object.entries(typed).filter(([k]) => k in card.values && !same(k)));
  if ('overall' in typed && card.groups.some((g) => g.fields.some((f) => f.key in out))) out.overall = typed.overall;
  return out;
}


export default function Roster({ active, go }) {
  const s = useSlice('roster');
  const f = useSlice('franchise');
  const rail = useSlice('rail');
  const c = s && s.card && !s.card.why ? s.card : null;
  const [draft, setDraft] = useState({ id: null, reset: null, typed: {} });
  const [check, setCheck] = useState(null);             // {id, version, reply}: what Python said about the typed values
  const [picked, setPicked] = useState(null);           // the pick, shown before Python answers
  const [shown, setShown] = useState(null);             // the window open: {what, id}
  const [sheetPath, setSheetPath] = useState(null);     // the browser typed-path window: 'sheets_export' | 'sheets_import'
  const [sent, setSent] = useState(null);               // the card's reset when Apply or Undo was pressed: until Python fills it again
  const [sort, setSort] = useState(sortOf('overall', -1));     // Franchise: Sort by, in Tools and on the headings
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
  useEffect(() => () => { flush(); cardDraftUndo.run = null; }, []);
  useEffect(() => { if (active === false && waiting.current) flush(); }, [active]);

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
  useEffect(() => { setCardDraft(draftNow); }, [draftNow && draftNow.id, JSON.stringify(typed)]);
  now.apply = dirty ? apply : null;
  cardDraftUndo.run = dirty ? undo : null;
  const press = (name) => call(name).then((r) => { if (r && r.type) setSheetPath(name); });
  const fr = !!(f && f.view === 'franchise');
  viewNow = fr ? 'franchise' : 'roster';
  const blocked = !s || !!s.why || !!s.busy;
  const more = fr
    ? [{ head: 'Sort by' }, ...PROSPECT_SORTS.map(([key, label, dir]) => ({
        id: `sort-${key}`, label: html`<span>${label}</span><span>${sort.key === key ? '\u2713' : ''}</span>`, run: () => setSort(sortOf(key, dir)) })),
      { sep: true }, { id: 'csv', label: 'Export CSV...', title: 'Write every player of this Franchise to a CSV file in a folder you pick',
        disabled: !f || !f.loaded || !!(f.busy || f.saving), run: () => franchiseMore.exportCsv && franchiseMore.exportCsv() }]
    : [
      { id: 'check', label: 'Check roster...', title: 'What is wrong in this roster, and what the game accepts but looks odd',
        disabled: blocked, run: () => setShown({ what: 'check', id: c && c.id }) },
      { id: 'utah', label: 'Utah colours', title: 'Writes the Utah Mammoth team colours into this roster. It is one edit: Undo takes it back. Press Save to keep it.',
        disabled: blocked, run: () => call('roster_utah_colours') },
      { sep: true },
      { id: 'export', label: 'Export to spreadsheet', title: "Write every player's ratings to an .xlsx file in a folder you pick",
        disabled: blocked, run: () => press('sheets_export') },
      { id: 'import', label: 'Import spreadsheet', title: 'Read a spreadsheet you changed. You see what would change first',
        disabled: blocked, run: () => press('sheets_import') },
    ];
  const sub = html`<div class="sub" aria-label="Roster pages">
    <span class="sub-cap" aria-hidden="true">◂ R ▸</span>
    ${[['roster', 'Roster'], ['franchise', 'Franchise']].map(([value, label]) => html`<button type="button" key=${value}
      data-sub=${value} aria-current=${fr === (value === 'franchise') ? 'page' : undefined}
      class=${cls(fr === (value === 'franchise') && 'on')} onClick=${() => call('franchise_view', value)}>${label}</button>`)}
  </div>`;
  const trows = rail && rail.rows ? rail.rows : [];
  const leagues = rail && rail.leagues ? rail.leagues : [];
  const noRail = !rail || !rail.loaded;
  const teamOptions = trows.map((r) => ({ value: r.id, label: r.name }));
  const team = rail && rail.team != null ? rail.team : null;
  // Roster: L2 every league at once, R2 the team. Franchise: L2 the team (its league inside), R2 what to show
  const leagueDrop = html`<${Dropdown} which="main" glyph="L2" label="League" className="ro-leagues"
    value=${rail && rail.league != null ? rail.league : null} options=${leagues} disabled=${noRail || leagues.length === 0}
    title="League" onChange=${(v) => call('rail_league', v)}/>`;
  const teamDrop = (which, glyph, header) => html`<${Dropdown} which=${which} glyph=${glyph} label="Team" value=${team}
    options=${teamOptions} header=${header} disabled=${noRail || trows.length === 0} title="Team" onChange=${(v) => call('rail_team', v)}/>`;
  const leagueRow = leagues.length > 1 ? html`<${StepRow} label="League" value=${rail.league} options=${leagues}
    disabled=${noRail} onChange=${(v) => call('rail_league', v)}/>` : null;
  const frScope = (f && f.scope) || 'club';
  const showDrop = html`<${Dropdown} which="second" glyph="R2" label="Show" value=${frScope}
    options=${[['club', 'Club', "This club's current players"], ['prospects', 'Prospects', 'Drafted by this club, not on its roster'],
      ['rights', 'Rights', 'Players whose rights this club holds']].map(([value, label, title]) => ({ value, label, title }))}
    disabled=${!(f && f.loaded) || !!(f && f.query)} onChange=${(v) => call('franchise_search', '', v)}/>`;
  useRegisterBar('roster', { lead: sub, main: fr ? teamDrop('main', 'L2', leagueRow) : leagueDrop,
    second: fr ? showDrop : teamDrop('second', 'R2', null) });
  useRegisterMore('roster', more);

  if (fr) {
    return html`<div class="ro-wrap" data-pad-group="roster"><${Franchise} sort=${sort} onSort=${setSort}/></div>`;
  }
  if (!s) return null;
  if (s.why) {
    return html`<div class="ro-wrap" data-pad-group="roster"><${Why} text=${s.why}>${!s.loaded && !s.busy && html`<${Button} kind="primary" onClick=${() => go('setup')}>Go to Settings<//>`}<//></div>`;
  }
  const said = check && c && check.id === c.id && check.version === c.version && dirty ? check.reply
    : check && c && check.id === c.id && check.reply.problems.some((p) => p.key === '') ? check.reply : dirty && c ? c.check : null;
  const close = () => setShown(null);
  const open = (what) => setShown({ what, id: c && c.id });
  return html`<div class="ro-wrap" data-pad-group="roster">
    <div class=${cls('ro-tab', s.busy && 'busy')}>
    <${List} s=${s} sel=${picked ?? s.selected} onPick=${pick} open=${open}/>
    <${PlayerCard} scans=${s.photos} c=${s.card} why=${s.count ? 'Pick a player in the list to see the card.' : 'Nobody is picked.'} busy=${s.busy} working=${working}
      values=${c ? { ...c.values, ...typed } : {}} typed=${typed} check=${said} dirty=${dirty} set=${set}
      onApply=${apply} onUndo=${undo} onMove=${() => open('move')} onRelease=${() => open('release')}/>
    ${shown && shown.what === 'move' && html`<${MoveWindow} id=${shown.id} name=${c ? c.title : ''} home=${c ? c.team.id : 0} onClose=${close}/>`}
    ${shown && shown.what === 'release' && html`<${ReleaseWindow} id=${shown.id} name=${c ? c.title : ''} onClose=${close}/>`}
    ${shown && shown.what === 'new' && html`<${NewPlayerWindow} team=${s.team.id} onClose=${close}/>`}
    ${shown && shown.what === 'check' && html`<${CheckWindow} onClose=${close}/>`}
    ${sheetPath && html`<${PathWindow} name=${sheetPath} onClose=${() => setSheetPath(null)}/>`}
    <${SheetsWindow}/>
  </div></div>`;
}
