// The Roster tab's player card: his overall and attribute bars, the windows' buttons, and every field nhl24_core can write.
// c: the slice's card (roster_ctl.py card()). What is typed is kept by roster.js until Apply.
import { html, cls, Fragment, useEffect, useRef } from '../lib.js';
import { Card, Button, Select, Segmented, Empty } from '../ui.js';
import { Code } from '../rail.js';

const digits = (text) => String(text).replace(/[^0-9]/g, '');
const feet = (inches) => { const n = Number(inches); return n > 0 ? `${Math.floor(n / 12)}'${n % 12}"` : ''; };
const kilos = (pounds) => { const n = Math.round(Number(pounds) / 2.20462); return n > 0 ? `${n} kg` : ''; };

// a figure in the place of a photo: a roster file has none
function NoPhoto() {
  return html`<div class="ro-photo" title="A roster file holds no photos."><svg viewBox="0 0 92 64" aria-hidden="true">
    <circle cx="46" cy="25" r="12"/><path d="M20 64c2-16 12-23 26-23s24 7 26 23z"/></svg></div>`;
}

function Row({ label, problem, typed, children, aside }) {
  return html`<div class=${cls('ro-row', problem ? 'bad' : typed && 'typed')}>
    <span class="ro-lab">${label}</span><span class="ro-ctl">${children}</span>
    ${aside ? html`<span class="ro-aside">${aside}</span>` : null}
    ${problem && html`<span class="ro-problem" role="alert">${problem}</span>`}
  </div>`;
}

const LABELS = { height: 'Height (in)', weight: 'Weight (lb)', birth: 'Born' };
const ORDER = ['first', 'last', 'number', 'position', 'hand', 'letter', 'birth', 'height', 'weight', 'type', 'role', 'potential'];

export function PlayerCard({ c, why, busy, working, values, typed, check, dirty, set, onApply, onUndo, onMove, onRelease }) {
  const body = useRef(null);
  const problems = {};
  ((check && check.problems) || []).forEach((p) => { problems[p.key] = p.text; });
  const wrong = Object.keys(problems).join(' ');
  const id = c ? c.id : null;
  useEffect(() => { if (body.current) body.current.scrollTop = 0; }, [id]);
  if (!c || c.why) {
    return html`<${Card} title="Player" className="ro-card"><div class="card-body fill"><${Empty}>${(c && c.why) || why}<//></div><//>`;
  }
  const at = (k) => (values[k] === null || values[k] === undefined ? '' : values[k]);
  const isTyped = (k) => k in typed;
  const row = Object.fromEntries(c.fields.map((f) => [f.key, f]));

  const apply = () => {
    onApply().then((ok) => {            // what is wrong comes into view, ready to type
      if (ok || !body.current) return;
      const el = body.current.querySelector('.bad input, .bad select');
      if (el) { el.scrollIntoView({ block: 'center' }); el.focus(); }
    });
  };
  const input = (f, numeric, extra = {}) => html`<input class="field" data-k=${f.key} value=${at(f.key)} disabled=${busy} spellcheck="false"
    aria-label=${f.label} aria-invalid=${!!problems[f.key]} inputmode=${numeric ? 'numeric' : undefined} ...${extra}
    onInput=${(e) => set(f.key, numeric ? digits(e.target.value) : e.target.value)}/>`;
  const control = (f) => {
    const off = busy || !!c.locked[f.key];
    if (f.kind === 'choice' && (f.key === 'hand' || f.key === 'letter')) {
      return html`<${Segmented} className="ro-seg" value=${at(f.key)} disabled=${off} onChange=${(v) => set(f.key, v)}
        options=${f.options.map((o) => ({ ...o, title: c.locked[f.key] || undefined }))}/>`;
    }
    if (f.kind === 'choice') {
      return html`<${Select} value=${at(f.key)} options=${f.options} disabled=${off || f.options.length < 2} onChange=${(v) => set(f.key, v)}
        title=${f.key !== 'position' ? undefined : c.goalie ? 'A goalie stays a goalie.' : 'A forward stays a forward and a defenceman a defenceman.'}/>`;
    }
    return input(f, f.kind === 'int', f.kind === 'date' ? { placeholder: '1997-01-13', maxLength: 10 } : f.kind === 'int' ? { maxLength: 3 } : {});
  };
  const aside = { height: feet(at('height')), weight: kilos(at('weight')) };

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

  const status = dirty ? html`<span class="pill" title="Press Apply or Enter">not applied</span>`
    : c.edited ? html`<span class="ro-unsaved" title="Applied. Save writes it to the roster.">edited</span>` : '';
  return html`<${Card} title=${c.title} className="ro-card" aside=${status}>
    <div class="card-body scroll ro-card-body" ref=${body}
      onKeyDown=${(e) => { if (e.key === 'Enter' && e.target.tagName === 'INPUT') { e.preventDefault(); if (dirty) apply(); } }}>
      <div class="ro-hero">
        <div class="ro-ovr" style=${{ '--team': c.team.colours[0] }}><b>${overall}</b><span>${moved ? `was ${c.values.overall}` : 'OVR'}</span></div>
        <div class="ro-who">
          <div class="ro-sub ro-strong">${c.note}</div>
          <div class="ro-sub" title=${c.sub}>${c.sub}</div>
          <div class="ro-sub ro-teamline"><${Code} team=${c.team} small/><span title=${c.team.name}>${c.team.name}</span></div>
          ${c.rights && html`<div class="ro-sub ro-rightsline" title=${`${c.rights} holds the NHL rights. The game keeps an unsigned player on the club he plays for.`}>Rights: <b>${c.rights}</b></div>`}
        </div>
        <${NoPhoto}/>
      </div>
      <div class="ro-sum">${c.bars.map((x) => html`<div key=${x.label} class="ro-bar">
        <span title=${`${x.label}: the average of its ratings`}>${x.label}</span><span class="ro-track"><i style=${{ width: `${x.value}%` }}></i></span><b>${x.value}</b>
      </div>`)}</div>
      <div class="ro-buttons">
        <${Button} small className="ro-trade-btn" disabled=${busy} onClick=${onMove}
          title="To another club, or in a trade for other players">Move / trade...<//>
        <${Button} small className="ro-release-btn" disabled=${busy || c.free} onClick=${onRelease}
          title=${c.free ? 'Already a free agent.' : 'To the free agents'}>Release...<//>
        ${c.status && html`<span class="ro-status faint" title=${c.status === 'Dressed' ? 'On the lines of the club.' : 'On the roster but not on the lines.'}>${c.status}</span>`}
      </div>
      ${problems[''] && html`<div class="ro-problem" role="alert">${problems['']}</div>`}

      <div class="ro-sec caps">Player</div>
      <div class="ro-form">
        ${ORDER.filter((k) => row[k]).map((k) => html`<${Row} key=${k} label=${LABELS[k] || row[k].label} typed=${isTyped(k)}
          problem=${problems[k]} aside=${aside[k]}>${control(row[k])}<//>`)}
      </div>

      <div class="ro-sec caps">X-Factors</div>
      <div class="ro-form">
        <${Row} label="Gold" typed=${isTyped('gold')}><${Select} value=${values.gold || 0} options=${abilityOptions(values.gold)} disabled=${busy}
          title=${about(values.gold)} onChange=${(v) => set('gold', v)}/><//>
        ${Array.from({ length: Math.min(xf.slots, silver.length + 1) }, (_, i) => html`<${Row} key=${i} label=${`Silver ${i + 1}`} typed=${isTyped('silver')}
            problem=${i === Math.min(xf.slots, silver.length + 1) - 1 ? problems.silver : ''}>
          <${Select} value=${silver[i] || 0} options=${abilityOptions(silver[i])} disabled=${busy} title=${about(silver[i])}
            onChange=${(v) => setSilver(i, v)}/><//>`)}
      </div>

      <div class="ro-sec caps">Ratings <span class="faint">${c.groups[0].fields[0].low}-${c.groups[0].fields[0].high}</span></div>
      <label class=${cls('ro-rt ro-overall', problems.overall ? 'bad' : (isTyped('overall') || moved) && 'typed')}>
        <span title="Changing ratings moves the overall with them. Type only an overall and the ratings move to give it. If you type both, the overall the ratings give is the one saved.">Overall <i class="faint">${row.overall.low}-${row.overall.high}</i></span>
        <input class="field" data-k="overall" inputmode="numeric" maxLength="2" disabled=${busy} value=${shownOverall ?? ''}
          aria-invalid=${!!problems.overall} onInput=${(e) => set('overall', digits(e.target.value))}/></label>
      ${warning && html`<div class=${problems.overall ? 'ro-problem' : 'small-note ro-hint'}>${warning}</div>`}
      ${c.groups.map((g) => html`<${Fragment} key=${g.title}>
        <div class="ro-group">${g.title}</div>
        <div class="ro-ratings">${g.fields.map((f) => html`<label key=${f.key} class=${cls('ro-rt', problems[f.key] ? 'bad' : isTyped(f.key) && 'typed')}
            title=${problems[f.key] || f.label}>
          <span>${f.label}</span>
          <input class="field" data-k=${f.key} inputmode="numeric" maxLength="3" disabled=${busy} value=${at(f.key)} aria-invalid=${!!problems[f.key]}
            onInput=${(e) => set(f.key, digits(e.target.value))}/></label>`)}</div>
        ${g.fields.filter((f) => problems[f.key]).map((f) => html`<div key=${f.key} class="ro-problem" role="alert">${problems[f.key]}</div>`)}
      <//>`)}
    </div>
    <div class="card-foot ro-foot">
      <${Button} kind="primary" className="ro-apply" disabled=${busy || working || !dirty} onClick=${apply}
        title=${wrong ? 'Something typed is wrong: it is marked red' : undefined}>Apply<//>
      <${Button} className="ro-undo" disabled=${busy || working || !(dirty || c.can_undo)} onClick=${onUndo}
        title=${dirty ? 'Forget what you typed' : c.undo_label || 'Nothing on this card was changed'}>Undo my edit<//>
      <span class="sp"></span>
      <span class="ro-enter faint">Enter applies</span>
    </div>
  <//>`;
}
