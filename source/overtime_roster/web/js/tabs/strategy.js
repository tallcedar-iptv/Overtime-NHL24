// The Strategy tab: one group at a time (R2: forward lines, defence pairs, team strategies), every line of it in view. A
// choice is arrows round the value, a tendency a slider between its two words. Python keeps a draft for each team; Apply hands it to My edits. Slice `strategy` (app/strategy_ctl.py view()); calls strategy_set,
// strategy_apply, strategy_undo, strategy_hidden.
import { html, cls, useState, useEffect, useRef } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { Button, Dropdown, Select, StepRow, Why } from '../ui.js';
import { Code } from '../rail.js';
import { useRegisterMore, useRegisterBar } from '../pagemore.js';

export const tip = 'Change a strategy, then Apply. Save writes it into the roster.';

export const enter = (s) => (s.can_apply && !s.busy ? { label: 'Apply', run: () => call('strategy_apply') } : null);

const SETTLE = 250;     // ms after the last answer until Python's value shows again: its older pushes must not undo a drag

// the value just picked, shown at once; Python's when the two have settled. Returns [value, pick]
function useValue(r, team) {
  const [mine, setMine] = useState(null);
  const live = useRef({ n: 0, timer: 0, now: null });
  useEffect(() => () => clearTimeout(live.current.timer), []);
  const pick = (v) => {
    const l = live.current;
    if (v === (l.now === null ? r.value : l.now)) return;
    clearTimeout(l.timer);
    l.n += 1;
    l.now = v;
    setMine(v);
    call('strategy_set', r.field, v, team).finally(() => {
      l.n -= 1;
      if (!l.n) l.timer = setTimeout(() => { l.now = null; setMine(null); }, SETTLE);
    });
  };
  return [mine === null ? r.value : mine, pick];
}

const Arrow = ({ left }) => html`<svg viewBox="0 0 8 12" aria-hidden="true">
  <path d=${left ? 'M8 0v12L0 6z' : 'M0 0v12l8-6z'} fill="currentColor"/></svg>`;

// a choice: arrows round the value; the value opens the whole list
function Choice({ r, team }) {
  const [value, pick] = useValue(r, team);
  const odd = value === null || value > r.top;
  const options = odd ? [...r.options, { value: String(value), disabled: true,
    label: value === null ? 'Units differ' : `${value}: not a game value` }] : r.options;
  return html`<div class="st-step" title=${value === null ? `The units hold: ${r.mixed}. A pick sets all of them.` : ''}>
    <button type="button" class="st-arrow prev" disabled=${odd || value <= 0} title="The one before" aria-label=${`${r.label}: the one before`}
      onClick=${() => pick(value - 1)}><${Arrow} left/></button>
    <${Select} className="st-select" value=${String(value)} options=${options} title=${value === null ? undefined : r.label}
      onChange=${(v) => pick(v)}/>
    <button type="button" class="st-arrow next" disabled=${odd || value >= r.top} title="The one after" aria-label=${`${r.label}: the one after`}
      onClick=${() => pick(value + 1)}><${Arrow}/></button>
  </div>`;
}

// a tendency: a slider between its two words, the value at the end
function Slider({ r, team }) {
  const [value, pick] = useValue(r, team);
  const mixed = value === null;
  const at = Math.max(0, Math.min(r.top, mixed ? r.middle : value));
  return html`<div class=${cls('st-slider', mixed && 'mixed')} title=${mixed ? `The units hold: ${r.mixed}. Moving it sets all of them.` : ''}>
    <span class="st-words left" title=${r.left}>${r.left}</span>
    <div class="st-track">
      <input type="range" min="0" max=${r.top} step="1" value=${at} aria-label=${r.label}
        aria-valuetext=${mixed ? `Units differ: ${r.mixed}` : `${value}, 0 is ${r.left}, ${r.top} is ${r.right}`}
        style=${{ '--p': mixed ? '0%' : `${(at / r.top) * 100}%` }} onChange=${(e) => pick(Number(e.target.value))}
        onClick=${(e) => { if (mixed) pick(Number(e.target.value)); }}/>
    </div>
    <span class="st-words" title=${r.right}>${r.right}</span>
    <b class="st-v" title=${r.bad ? `${value} is not a game value: pick one from 0 to ${r.top}` : undefined}>${mixed ? 'differ' : value}</b>
  </div>`;
}

const GROUPS = [['forwards', 'Forward lines'], ['defence', 'Defence pairs'], ['team', 'Team strategies']];
const groupName = (g) => GROUPS.find(([v]) => v === g)[1];
let lastGroup = 'forwards';                     // kept while the app runs

function Row({ r, team, label, head }) {
  return html`<div data-field=${r.field} class=${cls('st-row', head && 'in-head', r.changed && 'changed', r.hidden && 'hidden', r.bad && 'bad')}>
    <span class="st-label"><span class=${r.likely ? 'st-likely' : ''} title=${r.likely || (r.changed ? 'Changed, not applied' : undefined)}>${label || r.label}</span>
      ${r.hidden && html`<span class="st-tag">Not in the game's menu</span>`}</span>
    ${r.kind === 'choice' ? html`<${Choice} r=${r} team=${team}/>` : html`<${Slider} r=${r} team=${team}/>`}
  </div>`;
}

// a line's or pair's block: its offence choice sits in the head, the tendencies under it
function Section({ sec, team }) {
  const lead = sec.group === 'forwards' ? sec.rows.find((r) => r.kind === 'choice') : null;
  return html`<div class=${cls('st-sec', sec.group)}>
    <div class="st-sec-title"><span>${sec.title.replace(/^(Forward|Defence) /, '')}</span>
      ${lead && html`<${Row} r=${lead} team=${team} label="Offence" head/>`}</div>
    <div class="st-sec-rows">
      ${sec.rows.filter((r) => r !== lead).map((r) => html`<${Row} key=${r.field} r=${r} team=${team}/>`)}
    </div>
  </div>`;
}

export default function Strategy() {
  const s = useSlice('strategy');
  const rail = useSlice('rail');
  const [group, setGroup] = useState(lastGroup);
  const more = [];
  if (s && s.can_undo) {
    more.push({ id: 'undo', label: 'Take back my strategies', title: 'Drop your changes and put back the strategies the roster had',
      disabled: !!s.busy, run: () => call('strategy_undo') });
  }
  if (s && s.hidden_count > 0) {
    more.push({ id: 'hidden', switch: true, label: `Show the ${s.hidden_count} hidden values`, on: !!s.show_hidden,
      title: "Values the game keeps but its strategy menu does not show",
      run: (on) => call('strategy_hidden', on) });
  }
  const trows = rail && rail.rows ? rail.rows : [];
  const leagues = rail && rail.leagues ? rail.leagues : [];
  const teamHeader = leagues.length > 1 ? html`<${StepRow} label="League" value=${rail.league} options=${leagues}
    disabled=${!rail || !rail.loaded} onChange=${(v) => call('rail_league', v)}/>` : null;
  const teamMain = html`<${Dropdown} which="main" glyph="L2" label="Team" value=${rail && rail.team != null ? rail.team : null}
    options=${trows.map((r) => ({ value: r.id, label: r.name }))} header=${teamHeader}
    disabled=${!rail || !rail.loaded || trows.length === 0} title="Team" onChange=${(v) => call('rail_team', v)}/>`;
  const groupDrop = html`<${Dropdown} which="second" glyph="R2" label="Group" value=${group}
    options=${GROUPS.map(([value, label]) => ({ value, label }))} disabled=${!s || !!s.why}
    onChange=${(v) => { lastGroup = v; setGroup(v); }}/>`;
  useRegisterBar('strategy', { main: teamMain, second: groupDrop });
  useRegisterMore('strategy', more);
  if (!s) return null;
  if (s.why) {
    return html`<div class="st-wrap" data-pad-group="strategy"><${Why} className="st-why" mark=${s.team && html`<${Code} team=${s.team}/>`} text=${s.why}/></div>`;
  }
  const shown = s.sections.filter((sec) => sec.group === group);
  // Apply writes every group's changes at once, so the ones not on the screen are named
  const elsewhere = [...new Set(s.sections.filter((sec) => sec.group !== group && sec.rows.some((r) => r.changed)).map((sec) => groupName(sec.group)))];
  return html`<section class="st-tab" data-pad-group="strategy">
    <div class="st-body scroll" data-pad-list="strategy">
      <div class="st-col">
        ${s.problems.length > 0 && html`<div class="note bad st-problems" role="alert">
          <span class="st-warn-mark" aria-hidden="true">!</span>
          <div class="st-problems-text">
            ${s.problems.map((t) => html`<div key=${t}>${t}</div>`)}
            <div class="faint">Pick a value in the red row, then Apply.</div>
          </div>
        </div>`}
        <div class="st-grid">${shown.map((sec) => html`<${Section} key=${`${s.team.id} ${sec.title}`} sec=${sec} team=${s.team.id}/>`)}</div>
      </div>
    </div>
    <div class="st-col st-below">
      ${s.touched && html`<div class="st-pending" role="status"><span class="pill">Not applied</span>
        ${elsewhere.length > 0 && html`<span>Also changed in ${elsewhere.join(' and ')}: Apply writes those too.</span>`}</div>`}
      <div class="st-foot">
        <${Button} kind="primary" disabled=${!s.can_apply || s.busy} onClick=${() => call('strategy_apply')}>Apply<//>
      </div>
      <p class="small-note st-left-out">${s.left_out}</p>
    </div>
  </section>`;
}
