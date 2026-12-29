// The Franchise view under Roster: read a copy of a Franchise save, show clubs/players/prospects/rights, search all
// clubs and export CSV. Python holds the loaded save (app/franchise_ctl.py, slice `franchise`); read only.
import { html, cls, useState, useEffect, useRef, useMemo, useCallback } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { echo } from '../echo.js';
import { Card, Button, Segmented, Select, Field, Info, Why, Modal } from '../ui.js';
import { VirtualTable } from './roster-table.js';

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
  return html`<span class="fr-draft" title=${whole}>${text}${d.club && html`<span class="fr-sub">, ${d.club}</span>`}</span>`;
}

function Search({ s }) {
  const [text, setText] = useState(s.query);
  const scope = useRef(s.scope);
  scope.current = s.scope;
  const box = useRef(null);
  if (!box.current) box.current = echo({ text: s.query, show: setText, send: (t) => call('franchise_search', t, scope.current) });
  useEffect(() => box.current.python(s.query), [s.query]);
  useEffect(() => () => box.current.stop(), []);
  return html`<input class="field ro-search fr-search" value=${text} placeholder="Find a player in any club" aria-label="Find a player in any club"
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

function List({ s }) {
  const [list, setList] = useState({ key: null, rows: [] });
  useEffect(() => {
    let live = true;
    call('franchise_rows').then((r) => {
      if (live && r && r.rows) setList({ key: r.key, rows: r.rows });
    });
    return () => { live = false; };
  }, [s.rows_key]);
  const draft = s.scope === 'prospects' || s.scope === 'rights';
  const columns = useMemo(() => [
    { key: 'name', label: 'Player', width: 'minmax(130px, 2fr)', bold: true,
      sort: (r) => `${r.last} ${r.first}`.toLowerCase(),
      cell: (r) => html`<span class="fr-nm" title=${r.name}>${r.name}</span>` },
    { key: 'club', label: draft ? 'Club now' : 'Club', width: 'minmax(100px, 1.3fr)',
      sort: (r) => (r.club.name || '').toLowerCase(),
      cell: (r) => html`<${ClubFact} fact=${r.club} field="club"/>` },
    { key: 'draft', label: 'Draft', width: 'minmax(115px, 1.3fr)',
      sort: (r) => (r.draft.how === 'unknown' ? '' : `${r.draft.year} ${r.draft.round} ${r.draft.pick}`),
      cell: (r) => html`<${Draft} d=${r.draft}/>` },
    { key: 'age', label: 'Age', width: '54px', align: 'r', num: true,
      sort: (r) => (r.age.value == null ? -1 : r.age.value),
      cell: (r) => html`<${Fact} fact=${r.age} field="age"/>` },
    { key: 'overall', label: 'OVR', width: '58px', align: 'r', num: true, title: 'Overall',
      sort: (r) => (r.overall.value == null ? -1 : r.overall.value),
      cell: (r) => html`<${Fact} fact=${r.overall} field="overall"/>` },
    { key: 'amount', label: 'Contract', width: '98px', align: 'r', num: true,
      sort: (r) => (r.amount.value == null ? -1 : r.amount.value),
      cell: (r) => html`<${Fact} fact=${r.amount} field="amount" fmt=${usd}/>` },
    { key: 'years', label: 'Years', width: '56px', align: 'r', num: true,
      sort: (r) => (r.years.value == null ? -1 : r.years.value),
      cell: (r) => html`<${Fact} fact=${r.years} field="years"/>` },
  ], [draft]);
  const empty = s.query ? `Nobody called "${s.query}" in any club.`
    : s.scope === 'prospects' ? 'No prospects for this club.'
    : s.scope === 'rights' ? "Nobody's rights are held by this club." : 'Nobody plays for this club.';
  const count = `${s.count.toLocaleString('en-US')} ${s.query ? 'found in all clubs' : s.count === 1 ? 'player' : 'players'}`;
  const title = s.query ? 'Search all clubs' : s.scope === 'club' ? 'Players' : SCOPES.find(([v]) => v === s.scope)[1];
  return html`<${Card} title=${title} className="fr-players"
      aside=${html`<span class="fr-count">${count}</span>`}>
    <div class="fr-find">
      <${Search} s=${s}/>
      ${!s.query && html`<${Segmented} className="fr-scope" value=${s.scope}
        options=${SCOPES.map(([value, label, title]) => ({ value, label, title }))}
        onChange=${(v) => call('franchise_search', '', v)}/>`}
    </div>
    <div class="card-body fill fr-table">
      <${VirtualTable} columns=${columns} rows=${list.rows} rowKey="i" place=${`${s.slot}|${s.scope}|${s.club}|${s.query}`}
        empty=${empty} label="Franchise players" className="fr-list"/>
    </div>
  <//>`;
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

export default function Franchise() {
  const s = useSlice('franchise');
  const [asking, setAsking] = useState(false);
  useEffect(() => { call('franchise_list'); }, []);
  if (!s) return null;
  const busy = !!s.busy;
  const loaded = !!(s.loaded && s.slot);
  const exportCsv = () => call('franchise_export').then((r) => {
    if (r && r.type) setAsking(true);
  });
  return html`<div class="fr-page">
    ${s.saves.length > 0 && html`<div class="fr-bar">
      <${Field} label="Franchise save" className="fr-save-pick">
        <${Select} value=${s.slot || s.saves[0].slot} options=${s.saves.map((x) => ({ value: x.slot, label: x.label }))}
          disabled=${busy} onChange=${(slot) => call('franchise_open', slot)}/></${Field}>
      ${loaded && html`<${Field} label="Club" className="fr-club-pick">
        <${Select} value=${s.club ?? ''} options=${s.clubs.map((c) => ({ value: c.number, label: c.name }))}
          disabled=${busy} onChange=${(n) => call('franchise_pick_club', n)}/></${Field}>`}
      <span class="sp"></span>
      ${loaded && html`<${Button} small className="fr-export" disabled=${busy} onClick=${exportCsv}
        title="Write every player of this Franchise to a CSV file in a folder you pick">Export CSV...<//>`}
    </div>`}
    ${s.warning && html`<div class="note caution fr-warn" role="status">${s.warning}</div>`}
    ${loaded && s.problem && html`<div class="note bad fr-problem" role="alert">${s.problem}</div>`}
    ${!loaded && html`<${Why} text=${s.problem || 'Reading the Franchise...'} busy=${busy && !s.problem}/>`}
    ${loaded && html`<${List} s=${s}/>`}
    ${asking && html`<${PathModal} onClose=${() => setAsking(false)}/>`}
  </div>`;
}
