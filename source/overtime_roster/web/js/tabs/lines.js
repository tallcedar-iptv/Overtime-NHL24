// The Lines tab: click a place, then the player for it. Python keeps a draft of each team's lines; Apply hands it to My
// edits. Slice `lines` (app/lines_ctl.py view()); calls lines_page, lines_slot, lines_set, lines_letter, lines_apply,
// lines_undo, lines_deal, lines_repair, lines_fill.
import { html, cls, useEffect, useRef } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { Button, Dropdown, Segmented, StepRow, Why } from '../ui.js';
import { Code } from '../rail.js';
import { useRegisterMore, useRegisterBar } from '../pagemore.js';

export const tip = 'Click a place in a line, then the player for it. Apply when the lines are right.';

let picked = null;                       // the place picked in the slice drawn last
let byKey = false;                       // it was picked with the keyboard: the focus goes to the players and back

const slotOf = (place) => document.querySelector(`.tab-lines .ln-slot[data-place="${place}"]`);

// Escape lets go of a picked place (before the shell's Escape closes the details); Up and Down walk through the players
export function onKey(e) {
  if (e.altKey || e.ctrlKey || e.metaKey) return false;
  if (e.key === 'Escape' && picked) {
    const back = byKey && slotOf(picked);
    call('lines_slot', picked);
    if (back) back.focus();
    return true;
  }
  const row = e.target.closest && e.target.closest('.tab-lines .ln-list .ln-row');
  if (!row || (e.key !== 'ArrowDown' && e.key !== 'ArrowUp')) return false;
  const rows = [...row.parentElement.querySelectorAll('.ln-row:not(:disabled)')];
  const to = rows[rows.indexOf(row) + (e.key === 'ArrowDown' ? 1 : -1)];
  if (to) to.focus();
  return true;
}

export const enter = (s) => (s.can_apply && !s.busy ? { label: 'Apply', run: () => call('lines_apply') } : null);

function Who({ p, compact }) {
  if (!p) return html`<span class="ln-who ln-none"><b>Empty</b></span>`;
  const detail = compact
    ? `${p.position}, ${p.overall ?? 'no rating'}`
    : `${p.position} · ${p.position === 'G' ? 'catches' : 'shoots'} ${p.hand} · ${p.overall ?? 'no rating'}`;
  return html`<span class="ln-who"><b>${p.name}</b><span class="faint">${detail}</span></span>`;
}

function Units({ s }) {
  return html`<div class="ln-units">${s.units.map((u) => html`<div key=${u.title} class=${`ln-unit n${u.slots.length}`}>
      <div class="ln-unit-title">${u.title}</div>
      <div class="ln-slots">${u.slots.map((sl) => html`<button type="button" key=${sl.place} data-place=${sl.place}
          class=${cls('ln-slot', sl.picked && 'on', sl.changed && 'changed', !sl.player && 'hole')} aria-pressed=${sl.picked}
          title=${`${sl.words[0].toUpperCase()}${sl.words.slice(1)}${sl.changed ? ' (changed)' : ''}${sl.player ? ` · ${sl.player.name} · ${sl.player.position} · ${sl.player.position === 'G' ? 'catches' : 'shoots'} ${sl.player.hand} · ${sl.player.overall ?? 'no rating'}` : ''}`}
          onClick=${(e) => { byKey = e.detail === 0; call('lines_slot', sl.place); }}>
          <span class="k caps">${sl.label}</span><${Who} p=${sl.player} compact/></button>`)}</div>
    </div>`)}</div>`;
}

function Side({ s }) {
  const list = useRef(null);
  useEffect(() => {
    if (!s.picked || !list.current) return;
    if (byKey) {
      const first = list.current.querySelector('.ln-row:not(:disabled)');
      if (first) first.focus();
    }
  }, [s.picked]);
  const place = s.picked;
  const put = (id) => call('lines_set', place, id).then(() => { if (byKey) { const b = slotOf(place); if (b) b.focus(); } });
  const head = place ? `Who plays ${s.picked_words}?` : 'Players';
  return html`<div class="ln-side">
    <div class=${cls('ln-side-head', place && 'picked')}>
      <span class="ln-side-title" title=${head}>${head}</span>
      ${!place && html`<span class="ln-count">${s.dressed} dressed</span>`}
    </div>
    <div class="list scroll ln-list" data-pad-list="players" ref=${list}>${s.players.map((p) => html`<button type="button" key=${p.id}
        class=${cls('ln-row', !p.dressed && 'scratch', place && !p.fits && 'off', p.here && 'here')}
        disabled=${!place || !p.fits} title=${p.why || p.all || 'Scratched'} onClick=${() => put(p.id)}>
        <${Who} p=${p}/>
        ${p.letter ? html`<span class="ln-letter">${p.letter}</span>` : html`<span></span>`}
        <span class=${cls('faint ln-where', p.other && 'other')}>${p.places.length
          ? p.places.map((w, i) => html`<span key=${i}>${w}</span>`) : p.dressed ? '' : 'Scratched'}</span>
      </button>`)}</div>
  </div>`;
}

const LETTER_OPTIONS = [{ value: 'C', label: 'C' }, { value: 'A', label: 'A' }, { value: '', label: 'None' }];

function Letters({ s }) {
  return html`<div class="ln-letters">
    <div class="ln-side-head"><span class="ln-side-title">Letters</span></div>
    <div class="list scroll ln-letter-list" data-pad-list="letters">${s.players.map((p) => html`<div key=${p.id}
        class=${cls('ln-row', 'ln-letter-row', !p.dressed && 'scratch', p.letter_changed && 'changed')}>
        <${Who} p=${p}/>
        <span class="faint ln-where">${p.letter_changed ? 'Changed' : p.dressed ? '' : 'Scratched'}</span>
        <${Segmented} options=${LETTER_OPTIONS} value=${p.letter} onChange=${(v) => call('lines_letter', p.id, v)}/>
      </div>`)}</div>
  </div>`;
}

// what is wrong with the lines in the roster; the repair and deal actions sit in Tools
function Broken({ s, full }) {
  const b = s.broken;
  return html`<div class=${cls('ln-broken note caution', full && 'full')} role="status">
    <span class="ln-warn-mark" aria-hidden="true">!</span>
    <div class="ln-broken-text">
      ${full && html`<div class="ln-broken-head">These lines are mixed up</div>`}
      ${b.problems.map((t) => html`<div key=${t}>${t}</div>`)}
      ${b.can_repair ? html`<ul>${b.steps.map((t) => html`<li key=${t}>${t}</li>`)}${b.more > 0 && html`<li>and ${b.more} more</li>`}</ul>`
        : html`<div class="faint">${b.reason}${b.can_deal && ' Deal all lines again works too.'}</div>`}
    </div>
  </div>`;
}

export default function Lines() {
  const s = useSlice('lines');
  const rail = useSlice('rail');
  picked = s && s.picked;
  const more = [];
  if (s && s.broken && s.broken.can_repair) {
    more.push({ id: 'repair', label: 'Repair lines', title: 'One edit: Undo takes it back',
      disabled: !!s.busy, run: () => call('lines_repair') });
  } else if (s && s.broken && !s.shown && s.broken.can_deal) {
    more.push({ id: 'deal-broken', label: 'Deal all lines again', disabled: !!s.busy, run: () => call('lines_deal') });
  }
  if (s && s.can_fill) {
    more.push({ id: 'fill', label: 'Fill from Daily Faceoff',
      title: "Looks up this team's announced lines at dailyfaceoff.com and asks before it changes anything",
      disabled: !!s.busy, run: () => call('lines_fill') });
  }
  if (s && s.shown && s.deal) {
    more.push({ id: 'deal', label: s.deal,
      title: s.page === 'even' ? "Deal every place of this team again by the players' ratings"
        : "Deal the places of this page again by the players' ratings",
      disabled: !!s.busy, run: () => call('lines_deal') });
  }
  if (s && s.can_undo) {
    more.push({ id: 'undo', label: 'Take back my lines', title: 'Drop your changes and put back the lines the roster had',
      disabled: !!s.busy, run: () => call('lines_undo') });
  }
  const trows = rail && rail.rows ? rail.rows : [];
  const leagues = rail && rail.leagues ? rail.leagues : [];
  const teamHeader = leagues.length > 1 ? html`<${StepRow} label="League" value=${rail.league} options=${leagues}
    disabled=${!rail || !rail.loaded} onChange=${(v) => call('rail_league', v)}/>` : null;
  const teamMain = html`<${Dropdown} which="main" glyph="L2" value=${rail && rail.team != null ? rail.team : null}
    options=${trows.map((r) => ({ value: r.id, label: r.name }))} header=${teamHeader} big
    disabled=${!rail || !rail.loaded || trows.length === 0} title="Team" onChange=${(v) => call('rail_team', v)}/>`;
  const pages = s && s.pages ? s.pages : [];
  const linesSecond = html`<${Dropdown} which="second" glyph="R2" label="Lines" value=${s && s.pages ? s.page : null}
    options=${pages} disabled=${!s || !!s.busy || !s.shown || !pages.length} title="Lines"
    onChange=${(v) => call('lines_page', v)}/>`;
  useRegisterBar('lines', { main: teamMain, second: linesSecond });
  useRegisterMore('lines', more);
  if (!s) return null;
  if (s.why) {
    return html`<div class="ln-wrap" data-pad-group="lines"><${Why} className="ln-why" mark=${s.team && html`<${Code} team=${s.team}/>`} text=${s.why}/></div>`;
  }
  const apply = html`<${Button} kind="primary" disabled=${!s.can_apply || s.busy} onClick=${() => call('lines_apply')}>Apply<//>`;
  return html`<section class="ln-tab" data-pad-group="lines">
    <div class="ln-top">
      <span class="ln-titleline"><${Code} team=${s.team} small/><span class="title">${s.title}</span></span>
      ${s.touched && html`<span class="aside"><span class="pill">Not applied</span></span>`}
    </div>
    ${s.shown && html`<p class="small-note ln-note">${s.note}</p>`}
    ${s.broken && html`<${Broken} s=${s} full=${!s.shown}/>`}
    ${s.shown ? (s.page === 'letters'
      ? html`<div class="ln-main letters"><div class="ln-left">
          <div class="ln-left-scroll letters scroll" data-pad-list="letters"><${Letters} s=${s}/></div>
          <div class="ln-foot">${apply}</div>
        </div></div>`
      : html`<div class="ln-main">
          <div class="ln-left">
            <div class="ln-left-scroll scroll" data-pad-list="lines"><${Units} s=${s}/></div>
            <div class="ln-foot">${apply}</div>
          </div>
          <${Side} s=${s}/>
        </div>`)
      : html`<div class="ln-foot ln-foot-only">${apply}</div>`}
  </section>`;
}
