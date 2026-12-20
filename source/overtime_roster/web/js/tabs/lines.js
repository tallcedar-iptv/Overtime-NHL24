// The Lines tab: click a place, then the player for it. Python keeps a draft of each team's lines; Apply hands it to My
// edits. Slice `lines` (app/lines_ctl.py view()); calls lines_page, lines_slot, lines_set, lines_letter, lines_apply,
// lines_undo, lines_deal, lines_repair, lines_fill.
import { html, cls, useEffect, useRef } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { Button, Segmented, Why } from '../ui.js';
import { Code } from '../rail.js';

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

function Who({ p }) {
  if (!p) return html`<span class="ln-who ln-none"><b>Empty</b></span>`;
  return html`<span class="ln-who"><b>${p.name}</b>
    <span class="faint">${p.position} · ${p.position === 'G' ? 'catches' : 'shoots'} ${p.hand} · ${p.overall ?? 'no rating'}</span></span>`;
}

function Units({ s }) {
  return html`<div class="ln-units scroll">${s.units.map((u) => html`<div key=${u.title} class=${`ln-unit n${u.slots.length}`}>
      <div class="ln-unit-title subhead">${u.title}</div>
      <div class="ln-slots">${u.slots.map((sl) => html`<button type="button" key=${sl.place} data-place=${sl.place}
          class=${cls('ln-slot', sl.picked && 'on', sl.changed && 'changed', !sl.player && 'hole')} aria-pressed=${sl.picked}
          title=${`${sl.words[0].toUpperCase()}${sl.words.slice(1)}${sl.changed ? ' (changed)' : ''}`}
          onClick=${(e) => { byKey = e.detail === 0; call('lines_slot', sl.place); }}>
          <span class="k caps">${sl.label}</span><${Who} p=${sl.player}/></button>`)}</div>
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
      <span class="ln-side-title caps" title=${head}>${head}</span>
      ${!place && html`<span class="faint ln-count">${s.dressed} dressed</span>`}
    </div>
    ${!place && html`<p class="small-note faint ln-hint">Click a place first, then the player for it.</p>`}
    <div class="list scroll ln-list" ref=${list}>${s.players.map((p) => html`<button type="button" key=${p.id}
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
  return html`<div class="list scroll ln-letters">${s.players.map((p) => html`<div key=${p.id}
      class=${cls('ln-row', 'ln-letter-row', !p.dressed && 'scratch', p.letter_changed && 'changed')}>
      <${Who} p=${p}/>
      <span class="faint ln-where">${p.letter_changed ? 'Changed' : p.dressed ? '' : 'Scratched'}</span>
      <${Segmented} options=${LETTER_OPTIONS} value=${p.letter} onChange=${(v) => call('lines_letter', p.id, v)}/>
    </div>`)}</div>`;
}

// what is wrong with the lines in the roster, and the repair
function Broken({ s, full }) {
  const b = s.broken;
  return html`<div class=${cls('ln-broken note caution', full && 'full')}>
    <div class="ln-broken-text">
      ${full && html`<div class="subhead">These lines are mixed up</div>`}
      ${b.problems.map((t) => html`<div key=${t}>${t}</div>`)}
      ${b.can_repair ? html`<div class="faint">Repair would do this and leave the rest alone:</div>
          <ul>${b.steps.map((t) => html`<li key=${t}>${t}</li>`)}${b.more > 0 && html`<li>and ${b.more} more</li>`}</ul>`
        : html`<div class="faint">${b.reason}${b.can_deal && ' Deal all lines again works too.'}</div>`}
    </div>
    ${b.can_repair ? html`<${Button} kind="caution" small=${!full} disabled=${s.busy} onClick=${() => call('lines_repair')}
        title="One edit: Undo takes it back">Repair lines<//>`
      : full && b.can_deal && html`<${Button} disabled=${s.busy} onClick=${() => call('lines_deal')}>Deal all lines again<//>`}
  </div>`;
}

export default function Lines() {
  const s = useSlice('lines');
  picked = s && s.picked;
  if (!s) return null;
  if (s.why) return html`<${Why} className="ln-why" mark=${s.team && html`<${Code} team=${s.team}/>`} text=${s.why}/>`;
  return html`<section class="card grow ln-tab">
    <header class="card-head ln-head">
      <${Code} team=${s.team} small/>
      ${s.shown ? html`<${Segmented} className="ln-pages" options=${s.pages} value=${s.page} onChange=${(v) => call('lines_page', v)}/>`
        : html`<span class="title">${s.title}</span>`}
      ${s.touched && html`<span class="aside"><span class="pill">Not applied</span></span>`}
    </header>
    <div class="card-body fill ln-body">
      ${s.shown && html`<p class="small-note ln-note">${s.note}</p>`}
      ${s.broken && html`<${Broken} s=${s} full=${!s.shown}/>`}
      ${s.shown && (s.page === 'letters' ? html`<div class="ln-main letters"><${Letters} s=${s}/></div>`
        : html`<div class="ln-main"><${Units} s=${s}/><${Side} s=${s}/></div>`)}
    </div>
    <div class="card-foot ln-foot">
      <${Button} kind="primary" disabled=${!s.can_apply || s.busy} onClick=${() => call('lines_apply')}>Apply<//>
      <${Button} disabled=${!s.can_undo || s.busy} onClick=${() => call('lines_undo')}
        title="Drop your changes and put back the lines the roster had">Take back my lines<//>
      <span class="small-note faint ln-foot-note">${s.mine && !s.touched ? 'This team plays your lines. Save the roster to keep them.'
        : 'Changes wait here until you press Apply.'}</span>
      <span class="ln-more">
        ${s.can_fill && html`<${Button} disabled=${s.busy} onClick=${() => call('lines_fill')}
          title="Looks up this team's announced lines at dailyfaceoff.com and asks before it changes anything">Fill from Daily Faceoff<//>`}
        ${s.shown && s.deal && html`<${Button} disabled=${s.busy} onClick=${() => call('lines_deal')}
          title=${s.page === 'even' ? "Deal every place of this team again by the players' ratings"
            : "Deal the places of this page again by the players' ratings"}>${s.deal}<//>`}
      </span>
    </div>
  </section>`;
}
