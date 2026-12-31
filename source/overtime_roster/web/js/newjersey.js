// "Put it in the game" (Python: app/newjersey_ctl.py): a picture draft goes into the game, two ways: as a new jersey (a jersey no
// team uses, put onto a team), or in place of an outfit a team has.
// newjersey: {open, design, state, error, free: [{id, team_name, style, pic, why}], teams, own, kinds, roster, plan, outfit_team,
// outfits: null while they are looked at, or [{id, style, title, pic, why}]}.
import { html, cls, useState, useEffect } from './lib.js';
import { Button, Checkbox, Modal, ProgressBar, Select, TextField } from './ui.js';
import { call } from './bridge.js';
import { useSlice, useMeta } from './store.js';

const WAYS = [['new', 'Add as a new jersey'], ['swap', 'Swap one that is in the game']];
const NO_ROSTER = 'To add a new jersey, pick a roster in Settings first.';
const PARTS = [['gloves', 'Gloves', [['main', 'Main'], ['second', 'Second'], ['trim', 'Trim'], ['lettering', 'Lettering']]],
  ['helmet', 'Helmet', [['shell', 'Shell'], ['second', 'Second'], ['lettering', 'Lettering']]]];
const kitOf = (s) => s.kit || { colours: {}, places: false, note: '' };
const hasKit = (s) => Object.keys(kitOf(s).colours).length > 0;
// what the fields show: what the player typed, else the draft's kit.json, else what the outfit has now
function colourOf(s, choice, now, what, part) {
  return choice.edit[`${what}.${part}`] || (kitOf(s).colours[what] || {})[part] || now[what][part];
}
function coloursFor(s, choice, now) {
  return Object.fromEntries(PARTS.filter(([what]) => Object.keys(now[what]).length).map(([what, , parts]) =>
    [what, Object.fromEntries(parts.map(([part]) => [part, colourOf(s, choice, now, what, part)]))]));
}

// "Gloves and helmet": the box, and when it is on the colours, which the player can change
function Gear({ s, choice, setChoice, gearKey, on }) {
  const g = s.gear && s.gear.for === gearKey ? s.gear : null;
  const set = (key, v) => setChoice((c) => ({ ...c, edit: { ...c.edit, [key]: v.toUpperCase() } }));
  const said = kitOf(s).note;
  const note = said && html`<p class="lg-note" role="status">${said}</p>`;
  return html`<div class="nj-gear">${note}
    <${Checkbox} on=${on} onChange=${(v) => setChoice((c) => ({ ...c, gear: v }))}>Gloves and helmet<//>
    ${on && !g && html`<p class="lg-help">Pick the outfit to see its colours.</p>`}
    ${on && g && !g.now && html`<p class="lg-help" role="status">${g.error || 'Reading the colours…'}</p>`}
    ${on && g && g.now && PARTS.map(([what, title, parts]) => (!Object.keys(g.now[what]).length
      ? html`<p key=${what} class="lg-help">The game has no ${title.toLowerCase()} colours for this outfit.</p>`
      : html`<div key=${what} class="nj-colours" role="group" aria-label=${title}><span class="field-label">${title}</span>
        ${parts.map(([part, label]) => {
          const value = colourOf(s, choice, g.now, what, part), name = `${title}: ${label.toLowerCase()}`;
          return html`<div key=${part} class="nj-colour"><span>${label}</span>
            <input type="color" value=${value.toLowerCase()} aria-label=${`${name}: any colour`} onInput=${(e) => set(`${what}.${part}`, e.target.value)}/>
            <${TextField} value=${value} delay=${0} ariaLabel=${`${name} as #RRGGBB`}
              onChange=${(t) => { if (/^#[0-9a-f]{6}$/i.test(t.trim())) set(`${what}.${part}`, t.trim()); }}/></div>`;
        })}</div>`))}
  </div>`;
}
const PLACES_NOTE = 'As the draft was drawn.';
const Thumb = ({ base, pic }) => html`<img src=${`${base}tex-thumb/${pic}.png`} alt="" loading="lazy"/>`;

function Pick({ s, base, choice, setChoice }) {
  const set = (k) => (v) => setChoice({ ...choice, [k]: v });
  const good = s.free.filter((f) => !f.why), no = s.free.length - good.length;
  if (!s.roster) return html`<p class="lg-note" role="status">${NO_ROSTER}</p>`;
  return html`
    <p class="lg-help">No team loses a jersey: your pictures go into one that the game has but no team shows.</p>
    <div class="nj-form">
      <label class="cm-pickfield"><span class="field-label">Name</span><${TextField} value=${choice.name} delay=${0} ariaLabel="Name of the jersey" onChange=${set('name')}/></label>
      <label class="cm-pickfield"><span class="field-label">For the team</span><${Select} value=${choice.team} options=${s.teams} onChange=${set('team')}/></label>
      <label class="cm-pickfield"><span class="field-label">As</span><${Select} value=${choice.kind} options=${s.kinds} onChange=${set('kind')}/></label>
      <${Checkbox} on=${choice.light} onChange=${set('light')}>It is a light jersey<//>
    </div>
    <div class="field-label">Which unused jersey gives its place</div>
    ${good.length === 0 && html`<p class="lg-note" role="status">None of the unused jerseys fits this design. ${s.free[0] ? s.free[0].why : ''}</p>`}
    <div class="nj-free" data-pad-list="free">${good.map((f) => html`<button type="button" key=${f.id} class=${cls('nj-one', f.id === choice.jersey && 'on')} aria-pressed=${f.id === choice.jersey}
      onClick=${() => set('jersey')(f.id)}><${Thumb} base=${base} pic=${f.pic}/><b>${f.team_name}</b><span>${f.style}</span></button>`)}</div>
    ${no > 0 && good.length > 0 && html`<p class="lg-help">${no} more cannot be used for this design.</p>`}`;
}

function Swap({ s, base, choice, setChoice }) {
  const list = s.outfit_team === choice.swapTeam ? s.outfits : null;
  const good = (list || []).filter((o) => !o.why), no = (list || []).length - good.length;
  return html`
    <p class="lg-help">Your pictures take the place of that outfit's own. You can restore them.</p>
    <div class="nj-form">
      <label class="cm-pickfield"><span class="field-label">Team</span><${Select} value=${choice.swapTeam} options=${s.teams}
        onChange=${(v) => setChoice({ ...choice, swapTeam: v, outfit: '' })}/></label>
    </div>
    <div class="field-label">Which outfit</div>
    ${list === null && html`<p class="lg-help" role="status">Looking at the outfits…</p>`}
    ${list && good.length === 0 && html`<p class="lg-note" role="status">None of this team's outfits fits this design. ${list[0] ? list[0].why : ''}</p>`}
    <div class="nj-free" data-pad-list="outfits">${good.map((o) => html`<button type="button" key=${o.id} class=${cls('nj-one', o.id === choice.outfit && 'on')} aria-pressed=${o.id === choice.outfit}
      onClick=${() => setChoice({ ...choice, outfit: o.id })}><${Thumb} base=${base} pic=${o.pic}/><b>${o.style}</b><span>${o.title}</span></button>`)}</div>
    ${no > 0 && good.length > 0 && html`<p class="lg-help">${no} more cannot be used for this design.</p>`}`;
}

function Plan({ p }) {
  const list = (title, rows) => rows.length > 0 && html`<div class="field-label">${title}</div><p class="lg-help">${rows.join(', ')}</p>`;
  return html`<p class="dr-ask">${p.swap ? `${p.team}, ${p.name}` : `${p.name}, for ${p.team}, in the roster ${p.roster}`}</p>
    ${p.warnings.map((w) => html`<p key=${w} class="lg-note dr-warn" role="status">${w}</p>`)}
    ${list('Pictures that go in', p.writes)}${list('Also goes in', p.more || [])}${list('Pictures that stay as they are', p.stays)}
    <ul class="nj-notes">${p.notes.map((n) => html`<li key=${n}>${n}</li>`)}</ul>
    ${(p.says || []).length > 0 && html`<ul class="nj-notes">${p.says.map((n) => html`<li key=${n}>${n}</li>`)}</ul>`}
    <p class="lg-help">Restore in Mods & restore, Your changes, ${p.swap ? `puts the old pictures ${(p.more || []).length ? 'and the rest ' : ''}back.` : 'takes the pictures and the jersey back together.'}</p>`;
}

export function NewJerseyWindow() {
  const s = useSlice('newjersey'), meta = useMeta();
  const blank = { name: '', team: 0, kind: 2, light: false, jersey: '', swapTeam: 0, outfit: '', gear: null, edit: {}, places: null };
  const [choice, setChoice] = useState(blank);
  const [way, setWay] = useState('new');
  const teams = s && s.teams;
  useEffect(() => { if (s && s.state === 'pick' && teams.length && !choice.team) setChoice((c) => ({ ...c, name: s.design.slice(0, 40), team: s.own || teams[0].value })); }, [s && s.state]);
  useEffect(() => { if (s && s.state === 'pick' && teams.length && !choice.swapTeam) setChoice((c) => ({ ...c, swapTeam: s.own || teams[0].value })); }, [s && s.state]);
  useEffect(() => { if (s && s.state === 'pick' && way === 'swap' && choice.swapTeam && s.outfit_team !== choice.swapTeam) call('newjersey_outfits', choice.swapTeam); },
    [s && s.state, way, choice.swapTeam, s && s.outfit_team]);
  useEffect(() => { if (s && !s.open) { setChoice(blank); setWay('new'); } }, [s && s.open]);
  const swapping = way === 'swap';
  const ident = swapping ? choice.outfit : choice.jersey, team = swapping ? choice.swapTeam : choice.team;
  const gearOn = !!s && (choice.gear === null ? hasKit(s) : choice.gear);
  const gearKey = `${way}:${ident}:${team}`;
  const hasPlaces = !!(s && kitOf(s).places), placesOn = hasPlaces && choice.places !== false;
  useEffect(() => { if (s && s.state === 'pick' && gearOn && ident && team && !(s.gear && s.gear.for === gearKey)) call('newjersey_gear', way, ident, team); },
    [s && s.state, gearOn, gearKey, s && s.gear && s.gear.for]);
  if (!s || !s.open) return null;
  const kitArgs = (more) => (more[0] || more[1] ? more : []);     // nothing of a kit: the check as it always was
  const wait = s.state === 'reading' || s.state === 'checking', close = () => call('newjersey_close');
  const base = String((meta && meta.preview_base) || '/scorebug-preview/');
  const swap = way === 'swap';
  const got = s.gear && s.gear.for === gearKey ? s.gear : null;
  const colours = gearOn && got && got.now ? coloursFor(s, choice, got.now) : null;
  const ready = (swap ? !!choice.outfit && s.outfit_team === choice.swapTeam : !!(s.roster && choice.jersey && choice.team && choice.name.trim()))
    && !(gearOn && ident && !(got && (got.now || got.error)));
  return html`<${Modal} title="Put it in the game" wide className="logs-win nj-win" onClose=${close} buttons=${html`
      ${s.state === 'ready' && html`<${Button} kind="ghost" onClick=${() => call('newjersey_open', s.design)}>Change it<//>`}
      <span class="sp"></span><${Button} kind="ghost" onClick=${close}>Cancel<//>
      ${s.state === 'unread' && html`<${Button} kind="primary" onClick=${() => call('newjersey_read')}>Read the jerseys<//>`}
      ${s.state === 'pick' && html`<${Button} kind="primary" disabled=${!ready} onClick=${() => (swap ? call('newjersey_swap_check', choice.outfit, choice.swapTeam, ...kitArgs([colours, placesOn]))
        : call('newjersey_check', choice.jersey, choice.team, choice.name, choice.kind, choice.light, ...kitArgs([colours, placesOn])))}>Check it<//>`}
      ${s.state === 'ready' && s.plan && html`<${Button} kind="primary" onClick=${() => call('newjersey_apply')}>${s.plan.swap ? 'Swap' : 'Add it to the game'}<//>`}`}>
    ${s.error && html`<p class="lg-note bad" role="alert">${s.error}</p>`}
    ${wait && html`<div role="status"><p class="lg-help">${s.state === 'reading' ? 'Looking for jerseys that fit…' : 'Checking every picture…'}</p>
      <${ProgressBar} active=${true} indeterminate=${true} label="Working"/></div>`}
    ${s.state === 'pick' && html`<div class="nj-ways" role="group" aria-label="How it goes into the game">${WAYS.map(([id, label]) => html`<${Button} key=${id} small
        kind=${way === id ? 'primary' : 'ghost'} aria-pressed=${way === id} onClick=${() => setWay(id)}>${label}<//>`)}</div>
      ${swap ? html`<${Swap} s=${s} base=${base} choice=${choice} setChoice=${setChoice}/>` : html`<${Pick} s=${s} base=${base} choice=${choice} setChoice=${setChoice}/>`}
      ${(swap || !!s.roster) && html`<${Gear} s=${s} choice=${choice} setChoice=${setChoice} gearKey=${gearKey} on=${gearOn}/>`}
      ${(swap || !!s.roster) && hasPlaces && html`<div class="nj-gear"><${Checkbox} on=${placesOn} onChange=${(v) => setChoice((c) => ({ ...c, places: v }))}>Place of name and numbers<//>
        <p class="lg-help">${PLACES_NOTE}</p></div>`}`}
    ${s.state === 'ready' && s.plan && html`<${Plan} p=${s.plan}/>`}
  <//>`;
}
