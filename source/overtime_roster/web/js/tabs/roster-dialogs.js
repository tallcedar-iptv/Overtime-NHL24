// The Roster tab's windows Move / trade, Release (app/trade_ctl.py) and New player (app/newplayer_ctl.py). The picks live here;
// Python says what they would do, tried on a copy of the roster, and makes the change.
import { html, cls, useState, useEffect, useRef } from '../lib.js';
import { call } from '../bridge.js';
import { Button, Modal, Select, Segmented } from '../ui.js';
import { Code } from '../rail.js';

const PICK = '';
const option = (p) => ({ value: p.id, label: `${p.position} · ${p.overall} · ${p.name}` });

// a league, then one of its clubs; the free agents are a league of one. team: the club picked, or null.
// start: the league shown first. Without the club `but`.
function Where({ team, start, but, disabled, onPick, id }) {
  const [leagues, setLeagues] = useState([]);
  const [league, setLeague] = useState(start);
  const [clubs, setClubs] = useState(null);
  useEffect(() => { call('trade_leagues').then((r) => r && r.leagues && setLeagues(r.leagues)); }, []);
  useEffect(() => {
    let live = true;
    setClubs(null);
    if (league && league !== 'free') call('trade_clubs', league).then((r) => { if (live && r && r.clubs) setClubs(r.clubs); });
    return () => { live = false; };
  }, [league]);
  useEffect(() => { if (leagues.length && !leagues.some((l) => l.value === league)) setLeague(leagues[0].value); }, [leagues]);
  const list = (clubs || []).filter((t) => t.value !== but);
  return html`<span class="ro-tr-where">
    <${Select} className="ro-tr-league" value=${league} options=${leagues.filter((l) => l.value !== 'free' || but !== 0)} disabled=${disabled}
      onChange=${(v) => { setLeague(v); onPick(v === 'free' ? 0 : null); }}/>
    ${league !== 'free' && html`<${Select} className=${cls('ro-tr-team', id)} value=${team ?? PICK} disabled=${disabled || !clubs}
      options=${[{ value: PICK, label: 'Pick a club', disabled: true }, ...list]} onChange=${(v) => onPick(v)}/>`}
  </span>`;
}

// What the picks would do, asked again after each change: null while it is worked out
function useTrial(spec) {
  const [got, setGot] = useState(null);
  const key = JSON.stringify(spec);
  useEffect(() => {
    let live = true;
    setGot(null);
    const t = setTimeout(() => call('trade_try', spec).then((r) => { if (live) setGot(r); }), 60);
    return () => { live = false; clearTimeout(t); };
  }, [key]);
  return got;
}

function Outcome({ t }) {
  if (!t) return html`<div class="small-note ro-tr-out">Working out what would happen...</div>`;
  if (t.hint) return html`<div class="small-note ro-tr-out">${t.hint}</div>`;
  if (t.problem) return html`<div class="note bad ro-tr-out" role="alert">${t.problem}</div>`;
  return html`<div class="ro-tr-out" aria-live="polite">
    <h4 class="ro-sheet-h">What happens</h4>
    <ul class="ro-sheet-list">${t.changes.map((x) => html`<li key=${x}>${x}</li>`)}</ul>
    ${t.clubs.map((x) => html`<div key=${x.team.id} class="ro-tr-club">
      <div class="ro-tr-size"><${Code} team=${x.team} small/><b>${x.team.name}</b><span class="faint">${x.before} → ${x.after} of at most ${t.limit} players</span></div>
      ${x.lines.length ? html`<ul class="ro-sheet-list ro-tr-lines">${x.lines.map((l) => html`<li key=${l}>${l}</li>`)}</ul>`
        : html`<div class="small-note">The lines stay as they are.</div>`}
    </div>`)}
  </div>`;
}

function useMake(spec, onClose) {
  const [problem, setProblem] = useState('');
  const [working, setWorking] = useState(false);
  const make = () => {
    setWorking(true);
    setProblem('');
    call('trade_make', spec).then((r) => {
      setWorking(false);
      if (r && r.made && !r.problem) onClose();
      else setProblem((r && r.problem) || (r && r.error) || 'That did not work. Nothing was changed.');
    });
  };
  return [make, working, problem];
}

// players of one side: the ones picked, and a list to add another
function Side({ title, ids, players, onAdd, onDrop, keep, disabled, add }) {
  const left = players.filter((p) => !ids.includes(p.id));
  return html`<div class="ro-tr-side">
    <span class="field-label">${title}</span>
    ${ids.map((id) => { const p = players.find((x) => x.id === id) || { name: '' };
      return html`<div key=${id} class="ro-tr-row ro-tr-one"><b>${p.name}</b><span class="faint">${[p.position, p.overall && `${p.overall} OVR`].filter(Boolean).join(' · ')}</span>
        ${id !== keep && html`<button type="button" class="ro-tr-drop" title="Take out" aria-label=${`Take ${p.name} out`} disabled=${disabled} onClick=${() => onDrop(id)}>×</button>`}</div>`; })}
    ${left.length > 0 && html`<${Select} className="ro-tr-add" value=${PICK} disabled=${disabled}
      options=${[{ value: PICK, label: add, disabled: true }, ...left.map(option)]} onChange=${(v) => onAdd(v)}/>`}
  </div>`;
}

export function MoveWindow({ id, name, home, onClose }) {
  const [from, setFrom] = useState(null);
  const [a, setA] = useState([id]);
  const [to, setTo] = useState(null);
  const [other, setOther] = useState(null);
  const [b, setB] = useState([]);
  useEffect(() => { call('trade_club', home).then((r) => r && r.players && setFrom(r)); }, []);
  useEffect(() => {
    let live = true;
    setB([]);
    setOther(null);
    if (to) call('trade_club', to).then((r) => { if (live && r && r.players) setOther(r); });
    return () => { live = false; };
  }, [to]);
  const spec = { a, to, b };
  const trial = useTrial(spec);
  const [make, working, problem] = useMake(spec, onClose);
  const word = b.length ? 'Make the trade' : to === 0 ? 'Release' : a.length > 1 ? `Move ${a.length} players` : 'Move';
  const mine = from && from.players.length ? from.players : [{ id, name, position: '', overall: '' }];
  return html`<${Modal} wide className="ro-trade" title="Move / trade" onClose=${onClose} buttons=${html`
      <span class="ro-mnote">${trial && trial.can ? (a.length > 1 && !b.length ? 'Each player is one edit in My edits.' : 'One Undo takes it back.') : ''}</span>
      <${Button} kind="pick" className="ro-tr-apply" disabled=${working || !trial || !trial.can} onClick=${make}>${word}<//>
      <${Button} onClick=${onClose}>Cancel<//>`}>
    <p class="small-note">Pick a club. For a trade, also pick who comes back. Nothing changes until you press <b>${word}</b>.</p>
    ${from && html`<div class="ro-tr-grid" data-pad-group="trade-grid">
      <${Side} title=${`Leaves ${from.team.name}`} ids=${a} players=${mine} keep=${id} disabled=${working} add="Add another player..."
        onAdd=${(x) => setA([...a, x])} onDrop=${(x) => setA(a.filter((y) => y !== x))}/>
      <div class="ro-tr-side"><span class="field-label">Goes to</span>
        <${Where} id="ro-to" team=${to} start=${home === 0 || from.league === 'free' ? 'nhl' : from.league} but=${home} disabled=${working} onPick=${setTo}/>
        ${other && home !== 0 && html`<${Side} title=${`Comes back from ${other.team.name} (for a trade)`} ids=${b} players=${other.players} disabled=${working}
          add="Pick a player..." onAdd=${(x) => setB([...b, x])} onDrop=${(x) => setB(b.filter((y) => y !== x))}/>`}
      </div>
    </div>`}
    <${Outcome} t=${trial}/>
    ${problem && html`<div class="note bad" role="alert">${problem}</div>`}
  <//>`;
}

export function ReleaseWindow({ id, name, onClose }) {
  const spec = { a: [id], to: 0, b: [] };
  const trial = useTrial(spec);
  const [make, working, problem] = useMake(spec, onClose);
  return html`<${Modal} wide className="ro-trade" title=${`Release ${name}`} onClose=${onClose} buttons=${html`
      <span class="ro-mnote">${trial && trial.can ? 'One Undo takes it back.' : ''}</span>
      <${Button} kind="danger" className="ro-tr-apply" disabled=${working || !trial || !trial.can} onClick=${make}>Release<//>
      <${Button} onClick=${onClose}>Cancel<//>`}>
    <p class="small-note">To the free agents, with the same ratings.</p>
    <${Outcome} t=${trial}/>
    ${problem && html`<div class="note bad" role="alert">${problem}</div>`}
  <//>`;
}

// --- New player ------------------------------------------------------------------------------------------------------------
const GROUP = { C: 'F', LW: 'F', RW: 'F', LD: 'D', RD: 'D', G: 'G' };
const AUTO = { value: '', label: 'Automatic' };
const feet = (n) => (Number(n) > 0 ? `${Math.floor(Number(n) / 12)}'${Number(n) % 12}"` : '');

function NewRow({ label, problem, hint, children }) {
  return html`<div class=${cls('ro-np-row', problem && 'bad')}><span class="field-label">${label}</span>
    <span class="ro-np-ctl">${children}</span>
    ${problem ? html`<span class="ro-problem" role="alert">${problem}</span>` : hint && html`<span class="hint">${hint}</span>`}</div>`;
}

export function NewPlayerWindow({ team, onClose }) {
  const [o, setO] = useState(null);
  const [start, setStart] = useState(null);
  const [v, setV] = useState({ first: '', last: '', position: 'C', hand: 'L', birth: '', overall: '70', number: '', height: '', weight: '', type: '', role: '', potential: '', team: null });
  const [touched, setTouched] = useState({});
  const [problems, setProblems] = useState([]);
  const [working, setWorking] = useState(false);
  const [club, setClub] = useState(null);
  const first = useRef(null);
  useEffect(() => {
    call('newplayer_options').then((r) => r && r.positions && setO(r));
    call('trade_leagues').then((all) => call('trade_club', team).then((r) => {
      const fits = r && all && all.leagues && all.leagues.some((l) => l.value === r.league);   // a national team borrows its players
      setStart({ league: fits ? r.league : 'nhl' });
      if (fits) setV((x) => ({ ...x, team }));
    }));
  }, []);
  useEffect(() => { if (o && start && first.current) first.current.focus(); }, [!!(o && start)]);
  useEffect(() => {
    let live = true;
    setClub(null);
    if (v.team) call('trade_club', v.team).then((r) => { if (live && r && r.free) setClub(r); });
    return () => { live = false; };
  }, [v.team]);
  const key = JSON.stringify(v);
  useEffect(() => {
    const t = setTimeout(() => call('newplayer_try', v).then((r) => r && r.problems && setProblems(r.problems)), 200);
    return () => clearTimeout(t);
  }, [key]);
  if (!o || !start) return null;
  const group = GROUP[v.position];
  const set = (k) => (x) => {
    setTouched((t) => ({ ...t, [k]: true }));
    setV((old) => ({ ...old, [k]: x, ...(k === 'position' && GROUP[x] !== GROUP[old.position] ? { type: '', role: '' } : {}) }));
  };
  const said = (k) => (touched[k] ? (problems.find((p) => p.key === k) || {}).text : '');
  const text = (k, extra = {}) => html`<input class="field" data-k=${k} value=${v[k]} disabled=${working} spellcheck="false" ...${extra}
    onInput=${(e) => set(k)(extra.inputMode ? e.target.value.replace(/[^0-9]/g, '') : e.target.value)}/>`;
  const make = () => {
    if (working) return;
    setWorking(true);
    setTouched(Object.fromEntries(Object.keys(v).map((k) => [k, true])));
    call('newplayer_make', v).then((r) => {
      setWorking(false);
      if (r && r.id != null) onClose();
      else setProblems((r && r.problems) || [{ key: '', text: 'That did not work. Nothing was changed.' }]);
    });
  };
  const span = (x) => `${x.low} to ${x.high}`;
  const general = problems.filter((p) => !p.key);
  return html`<${Modal} wide className="ro-newplayer" title="New player" onClose=${onClose} buttons=${html`
      <span class="ro-mnote">One Undo takes it back.</span>
      <${Button} kind="pick" className="ro-np-make" disabled=${working} onClick=${make}>Make player<//>
      <${Button} onClick=${onClose}>Cancel<//>`}>
    <p class="small-note">The ratings start from the most similar player in the game and fit the overall you give. Change them on the card
      after. What you leave empty or automatic is filled in for you.</p>
    <p class="small-note">The overall here is yours to choose, up to ${o.overall.high}. Players the roster update on the Patch tab makes get an
      estimated one, never above ${o.estimate_cap}.</p>
    <div class="ro-np-grid" data-pad-group="new-player" onKeyDown=${(e) => { if (e.key === 'Enter' && e.target.tagName === 'INPUT') { e.preventDefault(); make(); } }}>
      <${NewRow} label="First name" problem=${said('first')}>${text('first', { ref: first })}<//>
      <${NewRow} label="Last name" problem=${said('last')}>${text('last')}<//>
      <${NewRow} label="Position" problem=${said('position')}><${Select} value=${v.position} disabled=${working}
        options=${o.positions.map((p) => ({ value: p, label: p }))} onChange=${set('position')}/><//>
      <${NewRow} label=${group === 'G' ? 'Catches' : 'Shoots'}><${Segmented} className="ro-seg" value=${v.hand} disabled=${working}
        options=${[{ value: 'L', label: 'Left' }, { value: 'R', label: 'Right' }]} onChange=${set('hand')}/><//>
      <${NewRow} label="Born" problem=${said('birth')} hint="Year-month-day">${text('birth', { placeholder: '2004-05-17', maxLength: 10 })}<//>
      <${NewRow} label="Overall" problem=${said('overall')} hint=${span(o.overall)}>${text('overall', { inputMode: 'numeric', maxLength: 2 })}<//>
      <${NewRow} label="Club" problem=${said('team')} hint=${club ? `${club.size} of at most ${club.limit} players` : ''}>
        <${Where} id="ro-np-club" team=${v.team} start=${start.league} disabled=${working} onPick=${set('team')}/><//>
      <${NewRow} label="Number" problem=${v.team ? said('number') : ''} hint=${v.team === 0 ? 'The club that signs a free agent gives the number.'
        : club ? `Free: ${club.free.slice(0, 6).join(', ')}...` : ''}>
        ${text('number', { inputMode: 'numeric', maxLength: 2, placeholder: 'Automatic', disabled: working || !v.team })}<//>
      <${NewRow} label="Type"><${Select} value=${v.type} disabled=${working} options=${[AUTO, ...o.types[group]]} onChange=${set('type')}/><//>
      <${NewRow} label="Role"><${Select} value=${v.role} disabled=${working} options=${[AUTO, ...o.roles[group]]} onChange=${set('role')}/><//>
      <${NewRow} label="Potential"><${Select} value=${v.potential} disabled=${working}
        options=${[AUTO, ...o.potentials.map((p) => ({ value: p, label: p[0] + p.slice(1).toLowerCase() }))]} onChange=${set('potential')}/><//>
      <div class="ro-np-two">
        <${NewRow} label="Height (in)" problem=${said('height')} hint=${feet(v.height) || span(o.height)}>${text('height', { inputMode: 'numeric', maxLength: 2, placeholder: 'Automatic' })}<//>
        <${NewRow} label="Weight (lb)" problem=${said('weight')} hint=${span(o.weight)}>${text('weight', { inputMode: 'numeric', maxLength: 3, placeholder: 'Automatic' })}<//>
      </div>
    </div>
    ${general.length > 0 && html`<div class="note bad" role="alert">${general.map((p) => html`<div key=${p.text}>${p.text}</div>`)}</div>`}
  <//>`;
}
