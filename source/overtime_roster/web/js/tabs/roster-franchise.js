// The Franchise view under Roster: read a copy of a Franchise save, show clubs/players/prospects/rights, search all
// clubs, export CSV, and change a player's contract years/amount/rights in a new copy. Python holds the loaded save
// (app/franchise_ctl.py, slice `franchise`); the original Franchise save is never written.
import { html, cls, useState, useEffect, useRef, useMemo, useCallback } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { echo } from '../echo.js';
import { Card, Button, Select, Field, Info, Why, Modal, Glyph } from '../ui.js';
import { VirtualTable } from './roster-table.js';
import { sortRows } from '../ui.js';

// the shared roster More calls this while the Franchise view is shown
export const franchiseMore = { exportCsv: null };

const DASH = '-';
const REASON = {
  overall: 'Likely: read from a comparison with roster saves, not named by the game.',
  years: 'Likely: read from a comparison with roster saves, not named by the game.',
  amount: 'Likely: read from a comparison with roster saves, not named by the game.',
  rights: 'Likely: read from a comparison with roster saves, not named by the game.',
  club: 'Likely: read from a comparison with roster saves, not named by the game.',
  other: 'Likely: read from a comparison with roster saves, not named by the game.',
};

// money as people write it: $0.775M (dollars in the save)
export function usd(dollars) {
  if (dollars == null) return DASH;
  return `$${(Number(dollars) / 1000000).toFixed(3)}M`;
}

export function changeSummary(c, clubs) {
  const name = (n) => {
    if (n == null) return 'No club';
    const club = (clubs || []).find((x) => x.number === n);
    return club ? club.name : `Club ${n}`;
  };
  const bits = [];
  if (c.fields.includes('years')) bits.push(`Years ${c.old.years} → ${c.new.years}`);
  if (c.fields.includes('amount')) bits.push(`Contract ${usd(c.old.amount)} → ${usd(c.new.amount)}`);
  if (c.fields.includes('rights')) bits.push(`Rights ${name(c.old.rights)} → ${name(c.new.rights)}`);
  return bits.join(' · ');
}

function WithHow({ fact, text, field, value }) {
  if (!fact || fact.how === 'unknown' || value == null) return DASH;
  const shown = html`<span class=${cls('fr-val', fact.how === 'likely' && 'fr-likely')}>${text}</span>`;
  if (fact.how !== 'likely') return shown;
  return html`<span class="fr-how">${shown}<span class="fr-q"><${Info} title="How this is known"
        text=${REASON[field] || REASON.other} label="Why this value is likely"/></span></span>`;
}

function Fact({ fact, field, fmt }) {
  const value = fact ? fact.value : null;
  return html`<${WithHow} fact=${fact} field=${field} value=${value}
      text=${value == null ? DASH : (fmt ? fmt(value) : String(value))}/>`;
}

function ClubFact({ fact, field }) {
  const name = fact ? fact.name : null;
  return html`<${WithHow} fact=${fact} field=${field} value=${name} text=${name || DASH}/>`;
}

function Draft({ d }) {
  if (!d || d.how === 'unknown' || d.year == null) return DASH;
  const line = `${d.year} · R${d.round} · #${d.pick}`;
  const text = d.how === 'likely'
    ? html`<span class="fr-val fr-likely">${line}</span><span class="fr-q"><${Info} title="How this is known"
        text=${REASON.other} label="Why this draft is likely"/></span>` : html`<span class="fr-val">${line}</span>`;
  const whole = d.club ? `${line}, ${d.club}` : line;
  return html`<span class="fr-draft" title=${whole}><span class="fr-main">${text}</span>${d.club && html`<span class="fr-sub">${d.club}</span>`}</span>`;
}

function Search({ s }) {
  const [text, setText] = useState(s.query);
  const scope = useRef(s.scope);
  scope.current = s.scope;
  const box = useRef(null);
  if (!box.current) box.current = echo({ text: s.query, show: setText, send: (t) => call('franchise_search', t, scope.current) });
  useEffect(() => box.current.python(s.query), [s.query]);
  useEffect(() => () => box.current.stop(), []);
  return html`<input class="ro-search fr-search" data-pad-search value=${text} placeholder="Find a player in any club" aria-label="Find a player in any club"
    spellcheck="false" onInput=${(e) => box.current.type(e.target.value)}
    onKeyDown=${(e) => {
      if (e.key === 'ArrowDown' || e.key === 'Enter') {
        e.preventDefault(); box.current.flush();
        const el = document.querySelector('.tab-roster .fr-page .ro-rows'); if (el) el.focus();
      }
      if (e.key === 'Escape' && text) { e.stopPropagation(); box.current.type('', true); }
    }}/>`;
}

const SCOPES = [['club', 'Club', "This club's current players"], ['prospects', 'Prospects', "Drafted by this club, not on its roster"],
                ['rights', 'Rights', 'Players whose rights this club holds']];

const parseNum = (text) => {
  const clean = String(text || '').replace(/\$/g, '').replace(/,/g, '').replace(/\s/g, '');
  return clean === '' ? null : Number(clean);
};
const commas = (value) => (value == null ? '' : Number(value).toLocaleString('en-US'));

function EditModal({ s, row, onClose }) {
  const existing = (s.changes || []).find((c) => c.index === row.i);
  const startRights = existing ? existing.new.rights
    : (row.rights.name ? ((s.clubs || []).find((c) => c.name === row.rights.name) || {}).number ?? 0 : 0);
  const [years, setYears] = useState(existing ? String(existing.new.years) : row.years.value == null ? '' : String(row.years.value));
  const [amount, setAmount] = useState(existing ? commas(existing.new.amount) : commas(row.amount.value));
  const [rights, setRights] = useState(startRights);
  const [problem, setProblem] = useState('');
  const [working, setWorking] = useState(false);
  const options = useMemo(() => [
    { value: 0, label: 'No club' },
    ...(s.clubs || []).filter((c) => c.number <= 32).map((c) => ({ value: c.number, label: c.name })),
  ], [s.clubs]);
  const submit = () => {
    if (working) return;
    const y = parseNum(years), a = parseNum(amount);
    setWorking(true);
    call('franchise_change', row.i, y, a, rights || null).then((r) => {
      setWorking(false);
      if (r && (r.refused || r.error)) { setProblem(r.refused || r.error); return; }
      onClose();
    });
  };
  return html`<${Modal} className="fr-edit" title="Change player" onClose=${onClose} buttons=${html`
      <${Button} kind="primary" disabled=${working} onClick=${submit}>Save change<//>
      <${Button} disabled=${working} onClick=${onClose}>Cancel<//>`}>
    <div class="fr-edit-who"><strong>${row.name}</strong></div>
    <div class="fr-edit-fields" data-pad-group="franchise-edit">
      <${Field} label="Contract years" hint="0 to 8">
        <input class="field fr-edit-in" value=${years} autoFocus inputmode="numeric" spellcheck="false"
          onInput=${(e) => setYears(e.target.value)} onKeyDown=${(e) => { if (e.key === 'Enter') submit(); }}/><//>
      <${Field} label="Contract amount ($)" hint="Whole steps of $5,000">
        <input class="field fr-edit-in" value=${amount} inputmode="numeric" spellcheck="false"
          onInput=${(e) => setAmount(e.target.value)} onKeyDown=${(e) => { if (e.key === 'Enter') submit(); }}/><//>
      <${Field} label="Rights club">
        <${Select} className="fr-edit-sel" value=${rights} options=${options} onChange=${setRights}/></${Field}>
    </div>
    <div class="note info fr-edit-note">Only these three values change, and only in a new copy. Your Franchise save stays as it is.</div>
    ${problem && html`<div class="note bad" role="alert">${problem}</div>`}
  <//>`;
}

const PLACE = ['C', 'LW', 'RW', 'LD', 'RD', 'G'];
const num = (fact) => (fact && fact.value != null ? fact.value : null);
const placeOf = (r) => (r.position && r.position.value) || '';
// what Sort by can order: the four columns of the short rows, and what the card beside them holds
const SORTS = [
  { key: 'name', sort: (r) => `${r.last} ${r.first}`.toLowerCase() },
  { key: 'position', sort: (r) => (placeOf(r) ? PLACE.indexOf(placeOf(r)) : null) },
  { key: 'club', sort: (r) => (r.club.name || '').toLowerCase() },
  { key: 'overall', sort: (r) => num(r.overall) },
  { key: 'draft', sort: (r) => (r.draft.how === 'unknown' || r.draft.year == null ? ''
    : [r.draft.year, r.draft.round, r.draft.pick].map((n) => String(n).padStart(4, '0')).join()) },
  { key: 'age', sort: (r) => num(r.age) },
  { key: 'amount', sort: (r) => num(r.amount) },
  { key: 'years', sort: (r) => num(r.years) },
];
const COLUMNS = [
  { key: 'name', label: 'Name', width: 'minmax(90px, 1.6fr)', bold: true, sort: SORTS[0].sort,
    cell: (r) => html`<span class="fr-nm" title=${r.name}>${r.name}</span>` },
  { key: 'position', label: 'Pos', width: '40px', sort: SORTS[1].sort, cell: (r) => placeOf(r) || DASH },
  { key: 'club', label: 'Team', width: 'minmax(76px, 1.3fr)', sort: SORTS[2].sort,
    cell: (r) => html`<${ClubFact} fact=${r.club} field="club"/>` },
  { key: 'overall', label: 'OVR', width: '66px', align: 'r', num: true, title: 'Overall', sort: SORTS[3].sort,
    cell: (r) => html`<${Fact} fact=${r.overall} field="overall"/>` },
];

function One({ row, busy, onChange }) {
  const line = (label, value) => html`<div class="fr-line"><span>${label}</span><b>${value}</b></div>`;
  return html`<section class="card fr-one" data-pad-group="franchise-one">
    <header class="fr-one-head"><span class="fr-one-name">${row.name}</span>
      <span>${[placeOf(row) || DASH, row.club.name || DASH, row.overall.value ?? DASH].join(' \u00b7 ')}</span></header>
    <div class="fr-one-body">
      ${line('Age', html`<${Fact} fact=${row.age} field="age"/>`)}
      ${line('Draft', html`<${Draft} d=${row.draft}/>`)}
      ${line('Contract', html`<${Fact} fact=${row.amount} field="amount" fmt=${usd}/>`)}
      ${line('Years', html`<${Fact} fact=${row.years} field="years"/>`)}
      ${line('Rights', html`<${ClubFact} fact=${row.rights} field="rights"/>`)}
      <${Button} small className="fr-change-open" disabled=${busy} onClick=${onChange}
        title="Change this player's contract years, amount or rights in a new copy">Change contract...<//>
    </div>
  </section>`;
}

function List({ s, sort, onSort, onClub }) {
  const [list, setList] = useState({ key: null, rows: [] });
  const [sel, setSel] = useState(null);
  const [editing, setEditing] = useState(null);
  useEffect(() => {
    let live = true;
    call('franchise_rows').then((r) => {
      if (live && r && r.rows) setList({ key: r.key, rows: r.rows });
    });
    return () => { live = false; };
  }, [s.rows_key]);
  useEffect(() => { setSel(null); setEditing(null); }, [s.rows_key]);
  const rows = useMemo(() => sortRows(list.rows, SORTS, sort), [list.rows, sort]);
  const chosen = list.rows.find((r) => r.i === sel);
  useEffect(() => { if (!chosen && rows.length) setSel(rows[0].i); }, [chosen, rows]);
  const empty = s.query ? `Nobody called "${s.query}" in any club.`
    : s.scope === 'prospects' ? 'No prospects for this club.'
    : s.scope === 'rights' ? "Nobody's rights are held by this club." : 'Nobody plays for this club.';
  const count = `${s.count.toLocaleString('en-US')} ${s.query ? 'found in all clubs' : s.count === 1 ? 'player' : 'players'}`;
  const title = s.query ? 'Search all clubs' : s.scope === 'club' ? 'Players' : SCOPES.find(([v]) => v === s.scope)[1];
  const busy = !!s.busy || !!s.saving;
  const toCard = () => { const el = document.querySelector('.tab-roster .fr-change-open'); if (el) el.focus(); };
  return html`<div class="fr-two">
    <${Card} title=${title} className="fr-players" aside=${html`<span class="fr-aside"><span class="fr-count">${count}</span></span>`}>
      <${Picks} s=${s} onClub=${onClub}/>
      <div class="fr-find">
        <label class="find fr-findbox">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" aria-hidden="true"
            ><circle cx="10" cy="10" r="6.5"/><path d="m15 15 6 6"/></svg>
          <${Search} s=${s}/>
          <${Glyph} k="TRIANGLE" round/>
        </label>
      </div>
      <div class="card-body fill fr-table" data-pad-group="franchise-table">
        <${VirtualTable} columns=${COLUMNS} rows=${rows} rowKey="i" place=${`${s.slot}|${s.scope}|${s.club}|${s.query}`}
          sel=${sel} onPick=${setSel} onEnter=${toCard} sort=${sort} onSort=${onSort}
          empty=${empty} label="Franchise players" className="fr-list"/>
      </div>
    <//>
    ${chosen ? html`<${One} row=${chosen} busy=${busy} onChange=${() => setEditing(sel)}/>` : html`<div></div>`}
    ${editing != null && list.rows.some((r) => r.i === editing) && html`<${EditModal} s=${s}
      row=${list.rows.find((r) => r.i === editing)} onClose=${() => setEditing(null)}/>`}
  </div>`;
}

// the Franchise save, and the club: the team dropdown (L2) moves it too, but it lists only the roster's teams
function Picks({ s, onClub }) {
  const busy = !!s.busy || !!s.saving;
  if (!s.saves.length) return null;
  return html`<div class="fr-bar">
    <${Field} label="Franchise save" className="fr-save-pick">
      <${Select} value=${s.slot || s.saves[0].slot} options=${s.saves.map((x) => ({ value: x.slot, label: x.label }))}
        disabled=${busy} onChange=${(slot) => call('franchise_open', slot)}/></${Field}>
    ${s.loaded && html`<${Field} label="Club" className="fr-club-pick">
      <${Select} value=${s.club ?? ''} options=${s.clubs.map((c) => ({ value: c.number, label: c.name }))}
        disabled=${busy} onChange=${onClub}/></${Field}>`}
  </div>`;
}

function PathModal({ onClose }) {
  const [text, setText] = useState('');
  const [problem, setProblem] = useState('');
  const run = () => {
    if (!text.trim()) return;
    call('franchise_export', text.trim()).then((r) => {
      if (r && (r.refused || r.error)) setProblem(r.refused || r.error);
      else if (!r || !r.type) onClose();
    });
  };
  return html`<${Modal} className="fr-path" title="Export to CSV" onClose=${onClose} buttons=${html`
      <${Button} kind="pick" disabled=${!text.trim()} onClick=${run}>Export<//>
      <${Button} onClick=${onClose}>Cancel<//>`}>
    <${Field} label="Full path of a folder">
      <input class="field fr-path-in" value=${text} autoFocus spellcheck="false" onInput=${(e) => setText(e.target.value)}
        onKeyDown=${(e) => { if (e.key === 'Enter') run(); }}/><//>
    ${problem && html`<div class="note bad" role="alert">${problem}</div>`}
  <//>`;
}

const NEW_SENTENCE = 'This is new. Your own Franchise stays as it is.';

function SaveModal({ s, onClose }) {
  const [problem, setProblem] = useState('');
  const busy = !!s.busy || !!s.saving;
  const close = () => { if (!busy) onClose(); };
  useEffect(() => { if (!busy && !(s.changes || []).length && s.saved_slot) onClose(); }, [busy, (s.changes || []).length, s.saved_slot]);
  const run = () => {
    if (busy) return;
    setProblem('');
    call('franchise_save_copy').then((r) => {
      if (r && (r.refused || r.error)) setProblem(r.refused || r.error);
      else if (r && r.busy) setProblem('Wait for the current action to finish, then try again.');
    });
  };
  const shown = problem || s.problem;
  return html`<${Modal} className="fr-save" title="Save as a copy" onClose=${close} buttons=${html`
      <${Button} kind="primary" disabled=${busy || !(s.changes || []).length} onClick=${run}>${busy ? 'Saving...' : 'Save as a copy'}<//>
      <${Button} disabled=${busy} onClick=${close}>Cancel<//>`}>
    <p class="fr-new">${NEW_SENTENCE}</p>
    <p class="fr-save-copy">The changed player${(s.changes || []).length === 1 ? '' : 's'} will be written into a new
      Franchise save in the first free place (BeAGM0 to BeAGM14). Nothing is replaced.</p>
    <div class="fr-save-list" role="list" data-pad-list="franchise-save-list">
      ${(s.changes || []).map((c) => html`<div class="fr-save-row" role="listitem" key=${c.index}>
        <span class="fr-change-name">${c.name}</span>
        <span class="fr-change-what">${changeSummary(c, s.clubs)}</span>
      </div>`)}
    </div>
    ${shown && html`<div class="note bad" role="alert">${shown}</div>`}
  <//>`;
}

export default function Franchise({ sort, onSort }) {
  const s = useSlice('franchise');
  const rail = useSlice('rail');
  const [asking, setAsking] = useState(false);
  const [savingCopy, setSavingCopy] = useState(false);
  const follow = useRef('');
  const picked = useRef(null);
  useEffect(() => { call('franchise_list'); }, []);
  const loaded = !!(s && s.loaded && s.slot);
  const wanted = rail && rail.rows ? (rail.rows.find((r) => r.sel) || {}).id : null;
  const pickClub = (n) => { picked.current = Number(n); call('franchise_pick_club', n); };
  useEffect(() => {
    if (!s || !loaded || wanted == null) { follow.current = ''; picked.current = null; return; }
    if (picked.current != null && s.club === picked.current) picked.current = null;
    const key = `${s.slot}|${wanted}`;
    if (follow.current === key) return;
    follow.current = key;
    const clubs = s.clubs || [];
    if (!clubs.length) return;
    if (picked.current != null) {
      const mine = picked.current;
      picked.current = null;
      if (Number(wanted) === mine) return;
    }
    if (s.club === wanted) return;
    if (clubs.some((c) => c.number === wanted)) call('franchise_pick_club', wanted);
  }, [wanted, loaded, s && s.slot, s && s.club]);
  if (!s) return null;
  const busy = !!s.busy || !!s.saving;
  const exportCsv = () => call('franchise_export').then((r) => {
    if (r && r.type) setAsking(true);
  });
  franchiseMore.exportCsv = loaded ? exportCsv : null;
  return html`<div class="fr-page" data-pad-group="franchise">
    ${!loaded && html`<${Picks} s=${s} onClub=${pickClub}/>`}
    ${s.warning && html`<div class="note caution fr-warn" role="status">${s.warning}</div>`}
    ${loaded && s.problem && html`<div class="note bad fr-problem" role="alert">${s.problem}</div>`}
    ${loaded && (s.changes || []).length > 0 && html`<div class="fr-changes" role="region" aria-label="Changes not saved yet" data-pad-list="franchise-changes">
      <div class="fr-changes-head"><span class="fr-changes-title">Changes not saved yet</span><span class="fr-count">${s.changes.length}</span>
        <span class="sp"></span>
        <${Button} small kind="primary" className="fr-save-as" disabled=${busy}
          onClick=${() => setSavingCopy(true)}
          title="Save these changes into a new Franchise save">Save as a copy...<//>
      </div>
      ${s.changes.map((c) => html`<div class="fr-change" key=${c.index}>
        <span class="fr-change-name">${c.name}</span>
        <span class="fr-change-what" title=${changeSummary(c, s.clubs)}>${changeSummary(c, s.clubs)}</span>
        <${Button} small kind="ghost" className="fr-change-drop" disabled=${busy}
          onClick=${() => call('franchise_drop_change', c.index)}>Undo<//>
      </div>`)}
    </div>`}
    ${loaded && s.saved_slot && !s.problem && html`<div class="note good fr-saved" role="status">Saved as ${s.saved_slot}. Your own Franchise stays as it is.</div>`}
    ${!loaded && html`<${Why} text=${s.problem || 'Reading the Franchise...'} busy=${busy && !s.problem}/>`}
    ${loaded && html`<${List} s=${s} sort=${sort} onSort=${onSort} onClub=${pickClub}/>`}
    ${asking && html`<${PathModal} onClose=${() => setAsking(false)}/>`}
    ${savingCopy && html`<${SaveModal} s=${s} onClose=${() => setSavingCopy(false)}/>`}
  </div>`;
}
