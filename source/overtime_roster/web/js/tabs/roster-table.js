// The Roster tab's player list. It looks and sorts like ui.js's Table, but draws only the rows in view, so ten thousand
// players scroll as a team does. Up / Down, Page Up / Down, Home and End move the pick; Enter goes to his card.
// VirtualTable is the same list with columns from its caller, used by the Franchise view too.
import { html, cls, useState, useEffect, useLayoutEffect, useRef, useMemo, useCallback } from '../lib.js';
import { sortRows, Empty } from '../ui.js';
import { Code } from '../rail.js';

const SPARE = 8;        // rows drawn above and under the view

const POS = { C: 0, LW: 1, RW: 2, LD: 3, RD: 4, G: 5 };

// rows come as short lists (roster_ctl.py rows())
export const toRow = (r) => ({ id: r[0], pos: r[1], num: r[2], name: r[3], letter: r[4], age: r[5], type: r[6], typeName: r[7], ovr: r[8], team: r[9], rights: r[10] });

const nameOf = (team) => (team && team.name) || team || '';

function columnsFor(width, withTeam, teams, edited, drafts) {
  const cols = {
    pos: { key: 'pos', label: 'Pos', width: '44px', align: 'm', sort: (r) => POS[r.pos] },
    num: { key: 'num', label: '#', width: '34px', align: 'r', num: true },
    name: { key: 'name', label: 'Name', width: 'minmax(120px, 2fr)', bold: true,
      cell: (r) => html`<span class="ro-nm" title=${r.name}>${r.name}</span>${r.letter && html`<span class="ro-letter">${r.letter}</span>`}${
        r.rights && html`<span class="ro-rights" title=${`${r.rights[1]} holds the NHL rights`}>Rights: ${r.rights[0]}</span>`}${
        drafts.has(r.id) ? html`<i class="ro-dot typed" title="Typed on the card, not applied yet"></i>`
          : edited.has(r.id) && html`<i class="ro-dot" title="Changed, not saved yet"></i>`}` },
    team: { key: 'team', label: 'Team', width: '56px', sort: (r) => nameOf(teams[r.team]).toLowerCase(),
      cell: (r) => (typeof teams[r.team] === 'object' ? html`<${Code} team=${teams[r.team]} small/>` : null) },
    age: { key: 'age', label: 'Age', width: '40px', align: 'r', num: true },
    type: { key: 'type', label: 'Type', width: '50px', align: 'm', title: 'Player type', cell: (r) => html`<span title=${r.typeName}>${r.type}</span>` },
    ovr: { key: 'ovr', label: 'OVR', width: '48px', align: 'r', num: true, title: 'Overall', cell: (r) => html`<span class="ovr">${r.ovr}</span>` },
  };
  const keys = ['pos', 'num', 'name', withTeam && 'team', width >= 340 && 'age', width >= 360 && 'type', 'ovr'].filter(Boolean);
  return keys.map((k) => cols[k]);
}

// columns: as ui.js's Table; rows keyed by rowKey; sel/onPick/onEnter/place optional; teams/onTeams for team chips.
export function VirtualTable({ columns, rows, rowKey = 'id', sel, onPick, onEnter, empty, place, label = 'List',
                                teams, onTeams, className, sort: given, onSort }) {
  const body = useRef(null);
  const [view, setView] = useState({ top: 0, height: 600, width: 900, row: 40 });
  const [own, setOwn] = useState(null);
  const sort = onSort ? given : own, setSort = onSort || setOwn;       // onSort: the caller keeps the order
  const cols = useMemo(() => (typeof columns === 'function' ? columns(view.width) : columns), [columns, view.width]);
  const shown = useMemo(() => sortRows(rows, cols, sort), [rows, cols, sort]);

  useLayoutEffect(() => {
    const el = body.current;
    const measure = () => {
      if (!el.offsetWidth) return;
      const one = el.querySelector('.tbl-row');
      setView((v) => {
        const next = { top: el.scrollTop, height: el.clientHeight, width: el.offsetWidth, row: one ? one.offsetHeight : v.row };
        return Object.keys(next).every((k) => next[k] === v[k]) ? v : next;
      });
    };
    measure();
    const watch = new ResizeObserver(measure);
    watch.observe(el);
    return () => watch.disconnect();
  }, [rows.length === 0]);

  const at = useMemo(() => shown.findIndex((r) => r[rowKey] === sel), [shown, sel, rowKey]);
  const intoView = (i) => {
    const el = body.current;
    if (i < 0 || !el.clientHeight) return;
    const top = i * view.row;
    if (top < el.scrollTop) el.scrollTop = top;
    else if (top + view.row > el.scrollTop + el.clientHeight) el.scrollTop = top + view.row - el.clientHeight;
  };
  const was = useRef(place);
  useLayoutEffect(() => {
    if (was.current !== place) { was.current = place; body.current.scrollTop = 0; }
    intoView(at);
  }, [place, sel, sort, rows.length, view.row]);

  const key = (e) => {
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key === 'Enter') { e.preventDefault(); if (onEnter) onEnter(); return; }
    if (!onPick) return;
    const page = Math.max(1, Math.floor(view.height / view.row) - 1);
    const to = { ArrowDown: at + 1, ArrowUp: at - 1, PageDown: at + page, PageUp: at - page, Home: 0, End: shown.length - 1 }[e.key];
    if (to === undefined || !shown.length) return;
    e.preventDefault();
    const next = shown[Math.max(0, Math.min(shown.length - 1, to))];
    if (next && next[rowKey] !== sel) onPick(next[rowKey]);
  };
  const turn = (col) => setSort(sort && sort.key === col.key ? { key: col.key, dir: -sort.dir } : { key: col.key, dir: col.num ? -1 : 1 });
  const align = (c) => cls(c.align, c.num && 'n', c.bold && 'b');
  let from = Math.max(0, Math.floor(view.top / view.row) - SPARE);
  from = Math.min(from - (from % 2), Math.max(0, shown.length - 2));           // even: the stripes stay where they are
  from -= from % 2;
  const drawn = shown.slice(from, Math.ceil((view.top + view.height) / view.row) + SPARE);
  // the chips of the teams in view, when they are not here yet
  const missing = onTeams && teams ? [...new Set(drawn.map((r) => r.team))].filter((n) => typeof teams[n] === 'string').join() : '';
  useEffect(() => {
    if (!missing) return undefined;
    const t = setTimeout(() => onTeams(missing.split(',').map(Number)), 40);
    return () => clearTimeout(t);
  }, [missing]);
  return html`<div class=${cls('tbl', className)} data-pad-group="table" style=${{ '--cols': cols.map((c) => c.width).join(' ') }}>
    <div class="tbl-head" role="row">
      ${cols.map((c) => html`<div key=${c.key} role="columnheader" title=${c.title} tabindex="0"
          aria-sort=${sort && sort.key === c.key ? (sort.dir < 0 ? 'descending' : 'ascending') : 'none'}
          class=${cls('th', align(c), 'sortable', sort && sort.key === c.key && 'on')} onClick=${() => turn(c)}
          onKeyDown=${(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); turn(c); } }}
          >${c.label}${sort && sort.key === c.key && html`<i class="arrow">${sort.dir < 0 ? '▼' : '▲'}</i>`}</div>`)}
    </div>
    <div class="tbl-body ro-rows" data-pad-list="players" ref=${body} tabindex="0" role="grid" aria-label=${label} aria-rowcount=${shown.length} onKeyDown=${key}
        onScroll=${(e) => { const top = e.currentTarget.scrollTop; setView((v) => (v.top === top ? v : { ...v, top })); }}>
      ${shown.length === 0 && html`<${Empty} small>${empty}<//>`}
      ${shown.length > 0 && html`<div class="ro-all" style=${{ height: `${shown.length * view.row}px` }}>
        <div class="ro-seen" style=${{ transform: `translateY(${from * view.row}px)` }}>
          ${drawn.map((r, i) => html`<div key=${r[rowKey]} role="row" aria-rowindex=${from + i + 1} aria-selected=${r[rowKey] === sel} data-id=${r[rowKey]}
              class=${cls('tbl-row', r[rowKey] === sel && 'sel')} onClick=${() => onPick && onPick(r[rowKey])} onDoubleClick=${() => onEnter && onEnter()}>
            ${cols.map((c) => html`<div key=${c.key} role="gridcell" class=${cls('c', align(c))}>${c.cell ? c.cell(r) : r[c.key]}</div>`)}
          </div>`)}
        </div></div>`}
    </div>
  </div>`;
}

// place: what the list shows (a team, a search): another one starts at the top. onEnter: to his card.
export function Players({ rows, teams, sel, place, edited, drafts, withTeam, empty, onPick, onEnter, onTeams }) {
  const marks = useMemo(() => [new Set(edited), new Set(drafts)], [edited, drafts]);
  const columns = useCallback((width) => columnsFor(width, withTeam, teams, ...marks), [withTeam, teams, marks]);
  return html`<${VirtualTable} columns=${columns} rows=${rows} sel=${sel} place=${place} empty=${empty}
      onPick=${onPick} onEnter=${onEnter} teams=${teams} onTeams=${onTeams} label="Players"/>`;
}
