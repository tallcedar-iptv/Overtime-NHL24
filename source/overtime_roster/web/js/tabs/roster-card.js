// The Roster tab's player card: his overall and rating groups, the windows' buttons, and every field nhl24_core can write.
// c: the slice's card (roster_ctl.py card()). It opens read only; Edit opens the boxes. What is typed is kept by roster.js
// until Apply, and a closed card says what is typed and not applied.
import { html, cls, useState, useEffect, useRef } from '../lib.js';
import { Button, Empty } from '../ui.js';
import { Code } from '../rail.js';
import { Face } from './roster-face.js';

const digits = (text) => String(text).replace(/[^0-9]/g, '');
const feet = (inches) => { const n = Number(inches); return n > 0 ? `${Math.floor(n / 12)}'${n % 12}"` : ''; };
const kilos = (pounds) => { const n = Math.round(Number(pounds) / 2.20462); return n > 0 ? `${n} kg` : ''; };

function Row({ label, problem, typed, children, aside }) {
  return html`<div class=${cls('ro-row', problem ? 'bad' : typed && 'typed')}>
    <span class="ro-lab">${label}</span><span class="ro-ctl">${children}</span>
    ${aside ? html`<span class="ro-aside">${aside}</span>` : null}
    ${problem && html`<span class="ro-problem" role="alert">${problem}</span>`}
  </div>`;
}

// a stepped choice row: label left, dark arrow box right; left/right or Cross change it
function ChooseRow({ fieldKey, label, value, options, onChange, disabled, typed, problem, title }) {
  const list = options || [];
  let at = list.findIndex((o) => String(o.value) === String(value));
  if (at < 0) at = 0;
  const cur = list[at] || { value, label: value == null ? '' : String(value) };
  const go = (d) => {
    if (disabled || list.length < 2) return;
    let n = at;
    for (let i = 0; i < list.length; i++) {
      n = (n + d + list.length) % list.length;
      if (!list[n].disabled) { if (n !== at) onChange && onChange(list[n].value); break; }
    }
  };
  return html`<div class="ro-choice-wrap">
    <button type="button" class=${cls('r', 'ro-choice', problem ? 'bad' : typed && 'typed')} data-k=${fieldKey}
        data-step=${String(list.length)} data-at=${at} disabled=${disabled} title=${title || cur.title || null}
        aria-label=${typeof label === 'string' ? label : fieldKey} onClick=${() => go(1)}
        onKeyDown=${(e) => {
          if (e.key === 'ArrowRight') { e.preventDefault(); e.stopPropagation(); go(1); }
          if (e.key === 'ArrowLeft') { e.preventDefault(); e.stopPropagation(); go(-1); }
        }}><span class="ro-lab">${label}</span><span class="v">${cur.label}</span></button>
    ${problem && html`<div class="ro-problem" role="alert">${problem}</div>`}
  </div>`;
}

const LETTERS = { C: 'Captain', A: 'Alternate' };
const LABELS = { height: 'Height (in)', weight: 'Weight (lb)', birth: 'Born' };
const COMMON = ['first', 'last', 'number', 'position', 'hand', 'letter'];
const EXTRA = ['birth', 'height', 'weight', 'type', 'role', 'potential'];

export function PlayerCard({ scans, c, why, busy, working, values, typed, check, dirty, set, onApply, onUndo, onMove, onRelease }) {
  const body = useRef(null);
  const problems = {};
  ((check && check.problems) || []).forEach((p) => { problems[p.key] = p.text; });
  const wrong = Object.keys(problems).join(' ');
  const id = c ? c.id : null;
  const [openFor, setOpenFor] = useState(null);                  // the player whose boxes are open
  const editing = id !== null && openFor === id;
  const box = useRef(null);
  const toFocus = useRef('');
  useEffect(() => { if (body.current) body.current.scrollTop = 0; setOpenFor((was) => (was === id ? was : null)); }, [id]);
  useEffect(() => { if (wrong && id !== null) setOpenFor(id); }, [wrong, id]);      // a red field is never hidden
  useEffect(() => {
    const what = toFocus.current;
    toFocus.current = '';
    const el = what && box.current && box.current.querySelector(what);
    if (el) el.focus();
  }, [editing]);
  if (!c || c.why) {
    return html`<section class="card ro-card"><div class="card-body fill"><${Empty}>${(c && c.why) || why}<//></div></section>`;
  }
  const at = (k) => (values[k] === null || values[k] === undefined ? '' : values[k]);
  const isTyped = (k) => k in typed;
  const row = Object.fromEntries(c.fields.map((f) => [f.key, f]));

  const apply = () => {
    onApply().then((ok) => {            // what is wrong comes into view, ready to type
      if (ok || !body.current) return;
      setOpenFor(c.id);
      const el = body.current.querySelector('.bad input, .bad select, .bad .ro-choice');
      if (el) { el.scrollIntoView({ block: 'center' }); el.focus(); }
    });
  };
  const input = (f, numeric, extra = {}) => html`<input class="field" data-k=${f.key} value=${at(f.key)} disabled=${busy} spellcheck="false"
    aria-label=${f.label} aria-invalid=${!!problems[f.key]} inputmode=${numeric ? 'numeric' : undefined} ...${extra}
    onInput=${(e) => set(f.key, numeric ? digits(e.target.value) : e.target.value)}/>`;
  const fieldRow = (k) => {
    const f = row[k];
    const label = LABELS[k] || f.label;
    const off = busy || !!c.locked[f.key];
    if (f.kind === 'choice') {
      return html`<${ChooseRow} key=${k} fieldKey=${k} label=${label} value=${at(k)} options=${f.options}
        onChange=${(v) => set(k, v)} disabled=${off} typed=${isTyped(k)} problem=${problems[k]}
        title=${c.locked[f.key] || (k !== 'position' ? undefined : c.goalie ? 'A goalie stays a goalie.' : 'A forward stays a forward and a defenceman a defenceman.')}/>`;
    }
    return html`<${Row} key=${k} label=${label} typed=${isTyped(k)} problem=${problems[k]}
      aside=${asideFor[k]}>${input(f, f.kind === 'int', f.kind === 'date' ? { placeholder: '1997-01-13', maxLength: 10 } : f.kind === 'int' ? { maxLength: 3 } : {})}<//>`;
  };
  const asideFor = { height: feet(at('height')), weight: kilos(at('weight')) };

  const overall = check && check.overall != null ? check.overall : c.values.overall;
  const shownOverall = isTyped('overall') ? at('overall') : overall;
  const moved = overall !== c.values.overall;
  const warning = problems.overall || (check && check.warning) || (!dirty && c.overall_check) || '';

  const xf = c.abilities;
  const abilityOptions = (keep) => [{ value: 0, label: 'None' }, ...xf.options.map((o) => ({ value: o.code, label: o.name })),
    ...(keep && !xf.options.some((o) => o.code === keep) ? [{ value: keep, label: `Ability ${keep}` }] : [])];
  const about = (code) => (xf.options.find((o) => o.code === code) || {}).description;
  const silver = values.silver || [];
  const setSilver = (i, code) => {
    const next = [...silver];
    next[i] = code;
    set('silver', next.filter(Boolean));
  };
  const average = (g) => {
    const nums = g.fields.map((f) => Number(values[f.key])).filter((n) => !Number.isNaN(n));
    return nums.length ? Math.round(nums.reduce((a, b) => a + b, 0) / nums.length) : null;
  };

  const status = dirty ? html`<span class="pill" title="Press Apply or Enter">not applied</span>`
    : c.edited ? html`<span class="ro-unsaved" title="Applied. Save writes it to the roster.">edited</span>` : '';
  const line = [c.values.position, c.sub, LETTERS[c.values.letter], c.status].filter(Boolean).join(' \u00b7 ');
  const shownValue = (k) => {
    const f = row[k], v = c.values[k];
    if (f.kind !== 'choice') return v === null || v === undefined || v === '' ? '-' : String(v);
    return ((f.options || []).find((o) => String(o.value) === String(v)) || { label: String(v ?? '-') }).label;
  };
  const size = () => [feet(c.values.height), kilos(c.values.weight)].filter(Boolean).join(' \u00b7 ') || '-';
  const facts = [['hand', 'Shoots'], ['birth', 'Born'], ['height', 'Size'], ['role', 'Role'], ['type', 'Type'], ['potential', 'Potential']]
    .filter(([k]) => row[k]);
  const ability = (code) => (xf.options.find((o) => o.code === code) || { name: `Ability ${code}` }).name;
  const typedNames = Object.keys(typed).map((k) => LABELS[k] || (row[k] && row[k].label)
    || (c.groups.flatMap((g) => g.fields).find((f) => f.key === k) || {}).label || (k === 'gold' || k === 'silver' ? 'X-Factors' : k));
  const open = () => { toFocus.current = 'input[data-k="first"], input.field'; setOpenFor(c.id); };
  const shut = () => { toFocus.current = '.ro-edit'; setOpenFor(null); };
  return html`<section class=${cls('card', 'ro-card', editing && 'editing')} ref=${box}>
    <div class="ro-card-in" data-pad-group="roster-card">
    <div class="card-body scroll ro-card-body" data-pad-list="card" ref=${body}
      onKeyDown=${(e) => {
        if (e.key === 'Enter' && e.target.tagName === 'INPUT') { e.preventDefault(); if (dirty) apply(); }
        if (e.key === 'Escape' && editing) { e.stopPropagation(); shut(); }
      }}>
      <div class="ro-hero">
        <div class="ro-portrait">
          <${Face} id=${c.id} version=${c.version} scans=${scans} title=${c.title}/>
          <div class="ro-num" title="Player number"><span>No.</span><b>${c.values.number}</b></div>
        </div>
        <div class="ro-who">
          <h1 class="ro-name">${c.title}</h1>
          <div class="ro-line">${line}</div>
          <div class="ro-teamline"><${Code} team=${c.team} small/><span title=${c.team.name}>${c.team.name}</span></div>
          ${c.rights && html`<div class="ro-rightsline" title=${`${c.rights} holds the NHL rights. The team above is where the player plays now.`}>Rights: <b>${c.rights}</b></div>`}
        </div>
        <div class="ro-ovr"><b>${overall}</b><span>${moved ? `was ${c.values.overall}` : 'OVR'}</span></div>
      </div>
      <div class="ro-buttons">
        <${Button} small className="ro-trade-btn" disabled=${busy} onClick=${onMove}
          title="To another club, or in a trade for other players">Move / trade...<//>
        <${Button} small className="ro-release-btn" disabled=${busy || c.free} onClick=${onRelease}
          title=${c.free ? 'Already a free agent.' : 'To the free agents'}>Release...<//>
        ${status}
      </div>
      ${problems[''] && html`<div class="ro-problem" role="alert">${problems['']}</div>`}

      ${!editing && html`
      ${dirty && html`<div class="ro-kept" role="status">Typed and not applied: ${typedNames.join(', ')}. It is kept: Apply writes it, Edit shows it.</div>`}
      ${!dirty && c.overall_check && html`<div class="small-note ro-hint">${c.overall_check}</div>`}
      <div class="ro-facts">${facts.map(([k, label]) => html`<div class="ro-fact" key=${k}>
        <span>${label}</span><b>${k === 'height' ? size() : shownValue(k)}</b></div>`)}</div>
      ${c.groups.map((g) => {
        const nums = g.fields.map((f) => Number(c.values[f.key])).filter((n) => !Number.isNaN(n));
        return html`<details class="ro-fold ro-vfold" key=${`${c.id} ${g.title}`}>
          <summary><span>${g.title}</span><span class="faint">${nums.length ? `${Math.round(nums.reduce((a, b) => a + b, 0) / nums.length)} average` : `${g.fields.length} ratings`}</span></summary>
          <div class="ro-ratings">${g.fields.map((f) => html`<div key=${f.key} class="ro-rt" title=${f.label}>
            <span>${f.label}</span><b>${c.values[f.key]}</b></div>`)}</div></details>`;
      })}
      <details class="ro-fold ro-vfold" key=${`${c.id} x`}>
        <summary><span>X-Factors</span><span class="faint">${c.values.gold && c.values.silver.length ? 'Gold and silver'
          : c.values.gold ? 'Gold' : c.values.silver.length ? 'Silver' : 'None set'}</span></summary>
        <div class="ro-facts one">
          ${c.values.gold ? html`<div class="ro-fact"><span>Gold</span><b title=${about(c.values.gold)}>${ability(c.values.gold)}</b></div>` : null}
          ${c.values.silver.map((code, i) => html`<div class="ro-fact" key=${i}><span>Silver ${i + 1}</span><b title=${about(code)}>${ability(code)}</b></div>`)}
        </div></details>`}

      ${editing && html`
      <div class="ro-block ro-selfold">
        <div class="ro-block-h"><span>Player</span></div>
        <div class="ro-form ro-common">
          ${COMMON.filter((k) => row[k]).map((k) => fieldRow(k))}
        </div>
      </div>

      ${EXTRA.some((k) => row[k]) && html`<details class="ro-fold ro-biofold" open=${EXTRA.some((k) => problems[k])}>
        <summary><span>Bio</span><span class="faint">Born, size, type, role, potential</span></summary>
        <div class="ro-form">
          ${EXTRA.filter((k) => row[k]).map((k) => fieldRow(k))}
        </div></details>`}

      <div class="ro-sec">Ratings <span class="faint">${c.groups[0].fields[0].low}-${c.groups[0].fields[0].high}</span></div>
      <${Row} label=${html`Overall <i class="faint">${row.overall.low}-${row.overall.high}</i>`}
          typed=${isTyped('overall') || moved} problem=${problems.overall}>
        <input class="field" data-k="overall" inputmode="numeric" maxLength="2" disabled=${busy} value=${shownOverall ?? ''}
          aria-label="Overall" aria-invalid=${!!problems.overall} onInput=${(e) => set('overall', digits(e.target.value))}/>
      <//>
      ${warning && html`<div class=${problems.overall ? 'ro-problem' : 'small-note ro-hint'}>${warning}</div>`}
      ${c.groups.map((g) => {
        const bad = g.fields.filter((f) => problems[f.key]);
        const avg = average(g);
        return html`<details class="ro-fold ro-rfold" key=${g.title} open=${bad.length > 0}>
          <summary><span>${g.title}</span><span class="faint">${avg == null ? `${g.fields.length} ratings` : `${avg} average`}</span></summary>
          <div class="ro-ratings">${g.fields.map((f) => html`<label key=${f.key} class=${cls('ro-rt', problems[f.key] ? 'bad' : isTyped(f.key) && 'typed')}
              title=${problems[f.key] || f.label}>
            <span>${f.label}</span>
            <input class="field" data-k=${f.key} inputmode="numeric" maxLength="3" disabled=${busy} value=${at(f.key)} aria-invalid=${!!problems[f.key]}
              onInput=${(e) => set(f.key, digits(e.target.value))}/></label>`)}</div>
          ${bad.map((f) => html`<div key=${f.key} class="ro-problem" role="alert">${problems[f.key]}</div>`)}
        </details>`;
      })}

      <details class="ro-fold ro-xfold" open=${!!(problems.gold || problems.silver)}>
        <summary><span>X-Factors</span><span class="faint">${values.gold ? 'Gold and silver' : 'None set'}</span></summary>
        <div class="ro-form">
          <${ChooseRow} fieldKey="gold" label="Gold" value=${values.gold || 0} options=${abilityOptions(values.gold)}
            onChange=${(v) => set('gold', v)} disabled=${busy} typed=${isTyped('gold')} problem=${problems.gold}
            title=${about(values.gold)}/>
          ${Array.from({ length: Math.min(xf.slots, silver.length + 1) }, (_, i) => html`<${ChooseRow} key=${i}
              fieldKey="silver" label=${`Silver ${i + 1}`} value=${silver[i] || 0} options=${abilityOptions(silver[i])}
              onChange=${(v) => setSilver(i, v)} disabled=${busy} typed=${isTyped('silver')}
              problem=${i === Math.min(xf.slots, silver.length + 1) - 1 ? problems.silver : ''} title=${about(silver[i])}/>`)}
        </div>
      </details>`}
    </div>
    <div class="card-foot ro-foot">
      ${!editing && html`<${Button} className="ro-edit" disabled=${busy} onClick=${open}>Edit<//>`}
      ${(editing || dirty) && html`<${Button} className="ro-apply" disabled=${busy || working || !dirty} onClick=${apply}
        title=${wrong ? 'Something typed is wrong: it is marked red' : undefined}>Apply<//>
      <${Button} className="ro-undo" disabled=${busy || working || !(dirty || c.can_undo)} onClick=${onUndo}
        title=${dirty ? 'Forget what you typed' : c.undo_label || 'Nothing on this card was changed'}>Undo my edit<//>`}
      ${editing && html`<${Button} className="ro-close" onClick=${shut}>Close edit<//>`}
    </div>
    </div>
  </section>`;
}
