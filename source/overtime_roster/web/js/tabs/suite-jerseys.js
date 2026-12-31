// Suite - Jerseys page. Left the teams and "Unused", then a team's jerseys as cards, the picked one large, and its pictures with
// Replace, Export and Restore. Jerseys go into the open roster (one edit each); only the pictures change the game's files, and
// the backend asks before that. Slice `suite_jerseys` (suite_jerseys.py). The team list and the cards follow Hockey Modding
// Suite's Uniforms and Unused pages.
import { html, cls, useState, useRef, useEffect } from '../lib.js';
import { useSlice, useMeta } from '../store.js';
import { call } from '../bridge.js';
import { Card, Button, Checkbox, Empty, Modal, ProgressBar, Select, Tag, TextField } from '../ui.js';
import { Thumb, browseFor, step } from './suite-texbrowse.js';
import { JerseyView } from './jersey-view.js';
import { JerseyStudio } from './jersey-studio.js';
import { PictureChange } from './suite-picture.js';

const UNUSED = 0;                    // the id of "Unused" in the list of teams
const num = (n) => Number(n || 0).toLocaleString('en-US');
const many = (n, one, more) => `${num(n)} ${n === 1 ? one : more}`;
const plain = (s) => String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const NO_PICTURE = { none: 'no picture' };
const GROUPS = {
  new: ['New: only in the installed game', 'Tick the ones you want in this roster.'],
  own: ['Added by you', ''],
  in: ['In this roster', ''],
  game: ['In the game', ''],
  gone: ['In this roster, but no longer in the game\'s list', 'They leave the list with the next jerseys you add.'],
  unused: ['Unused', 'In the game\'s files, but on no team\'s list.'],
  other: ['Other', 'Overtime cannot tell which team these belong to, so some of them can be on a team\'s list already. You can look at them and change their pictures, but not add them to a team.'],
};

const Flat = ({ pic, src }) => (pic ? html`<${Thumb} row=${NO_PICTURE} src=${src}/>` : html`<span class="cm-noimg">${NO_PICTURE.none}</span>`);

function JerseyCard({ j, team, on, src, busy }) {
  return html`<div class=${cls('cm-jersey', on && 'on')}>
    <button type="button" data-nav class="cm-jerseypick" aria-pressed=${on} onClick=${() => call('suite_jerseys_pick', j.id)}>
      <span class="cm-picbox"><${Flat} pic=${j.pic} src=${src(j.pic)}/></span>
      <b>${j.title}</b>
      ${j.sub && html`<i>${j.sub}</i>`}
    </button>
    ${j.status === 'new' && html`<${Checkbox} on=${j.on} disabled=${j.fixed || busy}
      title=${j.fixed ? 'A home or away jersey always comes in: a team must never be without one.' : ''}
      onChange=${(on2) => call('suite_jerseys_tick', team, j.style, on2)}>${j.fixed ? 'Always added' : 'Add'}<//>`}
  </div>`;
}

// Which team, and as what: the one question before a jersey goes on a team's list.
function AddDialog({ u, jersey, leagues, onClose }) {
  const start = u.teams.find((t) => t.id === (u.team || jersey.team)) || u.teams[0];
  const [league, setLeague] = useState(start.league);
  const [team, setTeam] = useState(start.id);
  const [kind, setKind] = useState(2);
  const [light, setLight] = useState(jersey.light);
  const teams = u.teams.filter((t) => t.league === league);
  const pickLeague = (value) => { setLeague(value); setTeam(u.teams.find((t) => t.league === value).id); };
  const add = () => { onClose(); call('suite_jerseys_give', jersey.id, team, kind, light); };
  return html`<${Modal} title="Add this jersey to a team" onClose=${onClose} buttons=${html`
      <${Button} kind="primary" onClick=${add}>Add<//><${Button} onClick=${onClose}>Cancel<//>`}>
    <div class="tab-suite cm-jerseyadd">
      <label class="cm-pickfield"><span class="field-label">League</span><${Select} value=${league} options=${leagues} onChange=${pickLeague}/></label>
      <label class="cm-pickfield"><span class="field-label">Team</span>
        <${Select} value=${team} options=${teams.map((t) => ({ value: t.id, label: t.name }))} onChange=${setTeam}/></label>
      <label class="cm-pickfield"><span class="field-label">Add it as</span><${Select} value=${kind} options=${u.names} onChange=${setKind}/></label>
      <${Checkbox} on=${light} onChange=${setLight}>It is a light jersey<//>
      <div class="cm-note">It goes into ${u.roster}. Undo on the Roster tab takes it back.</div>
    </div>
  <//>`;
}

// A path typed by hand, where Windows shows no file window.
function Typed({ label, onUse, onClose }) {
  const [text, setText] = useState('');
  const use = (value) => { if (value.trim()) { onClose(); onUse(value.trim()); } };
  return html`<div class="cm-typed"><${TextField} value=${text} placeholder=${label} ariaLabel=${label} delay=${0} onChange=${setText} onEnter=${use}/>
    <${Button} small disabled=${!text.trim()} onClick=${() => use(text)}>Use<//><${Button} small onClick=${onClose}>Cancel<//></div>`;
}

function PictureRow({ f, u, src }) {
  const [typing, setTyping] = useState('');
  const off = u.busy || !!u.write_problem;
  const run = (what, path) => call(`suite_jerseys_${what}`, f.slot, path || '').then((r) => { if (r && r.type) setTyping(what); });
  const pic = html`<${Flat} pic=${f.pic} src=${src(f.pic)}/>`;
  return html`<div class="cm-jerseyfile" title=${f.slot}>
    <${PictureChange} title=${f.label} before=${pic} after=${f.changed ? pic : html`<span class="cm-note">Your new picture</span>`}
      beforeLabel=${f.changed ? 'The game now has your picture' : 'In the game now'} afterLabel=${f.changed ? 'Replaced' : 'After Replace'}
      note=${html`<span>${f.size}${f.changed ? html` <${Tag} tone="good">Replaced<//>` : ''}</span>`}
      replace=${html`<${Button} small disabled=${off || !!f.why} title=${f.why || u.write_problem || 'Put your own picture into the game'} onClick=${() => run('replace')}>Replace<//>`}
      extra=${html`<${Button} small disabled=${u.busy} title="Save this picture as a file" onClick=${() => run('export')}>Export<//>
        ${f.changed && html`<${Button} small disabled=${off} title=${u.write_problem || 'Put the old picture back'} onClick=${() => run('restore')}>Restore<//>`}`}/>
    ${typing && html`<${Typed} label=${typing === 'replace' ? 'Path of your picture' : 'Folder to save it in'} onUse=${(path) => run(typing, path)} onClose=${() => setTyping('')}/>`}
  </div>`;
}

function Pictures({ u, src, onTextures }) {
  const p = u.picked;
  const files = (p && p.files) || [];
  const rest = files.filter((f) => !f.main);
  const row = (f) => html`<${PictureRow} key=${f.slot} f=${f} u=${u} src=${src}/>`;
  if (!p) return html`<${Empty} small>Pick a jersey to see its pictures.<//>`;
  if (!files.length) return html`<${Empty} small>Overtime found no pictures of this jersey in the game.<//>`;
  return html`${u.write_problem && html`<div class="cm-problem" role="status">${u.write_problem}</div>`}
    ${files.filter((f) => f.main).map(row)}
    ${rest.length > 0 && html`<details key=${p.folder} class="cm-fold"><summary>More files (${num(rest.length)})</summary><div class="cm-jerseyfiles">${rest.map(row)}</div></details>`}
    <div class="cm-note">Every team that wears this jersey shows the picture you put in.</div>
    <div class="cm-buttons"><${Button} small onClick=${() => onTextures(p.folder)} title="The Textures page with only this jersey's files">Open in Textures<//></div>`;
}

// Everything about the open roster: what is new in the game, and what adding it means.
function RosterBar({ u, match, shown, go }) {
  const total = u.total || {}, other = u.other || {};
  const old = total.gone > 0 || other.changed > 0;
  const follows = [
    other.fixed > 0 && `${many(other.fixed, 'new home or away jersey of another team comes', 'new home or away jerseys of other teams come')} in too.`,
    total.gone > 0 && `${many(total.gone, 'jersey that the game no longer lists leaves', 'jerseys that the game no longer lists leave')} this roster's list too.`,
    other.changed > 0 && `${many(other.changed, 'jersey the roster has already takes', 'jerseys the roster has already take')} over what the game changed.`,
    'Gear colours come from the game. Jerseys you added stay, unless the game lists the same one.',
  ].filter(Boolean);
  if (!u.roster) {
    return html`<div class="cm-jerseybar"><span class="cm-note">No roster is open, so there is nothing to add jerseys to. Pick one in Settings.</span>
      <${Button} small onClick=${() => go('setup')}>Go to Settings<//></div>`;
  }
  if (u.problem) return html`<div class="cm-jerseybar"><div class="cm-problem" role="status">${u.problem}</div></div>`;
  return html`<div class="cm-jerseybar">
    <div class="cm-jerseysay" role="status">
      <b>${total.new > 0 ? `${many(total.new, 'jersey', 'jerseys')} in the game ${total.new === 1 ? 'is' : 'are'} not in ${u.roster}.`
        : `${u.roster} has every jersey of the installed game.`}</b>
      ${total.new > 0 ? html`<span class="cm-note">${total.ticked > 0 ? `With either button: ${follows.join(' ')}` : 'None is ticked.'}</span>`
        : old ? html`<span class="cm-note">${total.gone > 0
            ? `${many(total.gone, 'jersey', 'jerseys')} in this roster ${total.gone === 1 ? 'is' : 'are'} not in the game's list any more.`
            : `The game changed ${many(other.changed, 'jersey', 'jerseys')} of this roster.`} <b>Match the game's jerseys</b> puts that right.</span>`
          : html`<span class="cm-note">New ones come with a mod package that has jerseys: install it on the Mods tab, then press Read again.</span>`}
      ${match && match.problem && total.new === 0 && html`<span class="cm-note cm-bad" role="alert">${match.problem}</span>`}
      <span class="cm-note">Only the open roster changes: <b>Save</b> on the Roster tab keeps it, Undo there takes it back. A Franchise you already started keeps its old list, so start a new one after saving.</span>
    </div>
    <div class="cm-buttons">
      ${total.new > 0 && html`<${Button} small kind="primary" disabled=${!u.can.add} onClick=${() => call('suite_jerseys_add')}
          title=${shown ? `Only the new jerseys of ${shown.name}` : ''}>Add ticked jerseys (${num(u.ticked)})<//>
        <${Button} small disabled=${!u.can.all} onClick=${() => call('suite_jerseys_add', true)}
          title="The new jerseys of every team, without the ones you unticked">Add all teams' new jerseys (${num(total.ticked)})<//>`}
      ${total.new === 0 && old && html`<${Button} small kind="primary" disabled=${!match || match.busy} onClick=${() => call('suite_jerseys_match')}
        title="Copies the installed game's whole jersey list into the open roster">Match the game's jerseys<//>`}
      ${total.new === 0 && !old && html`<${Button} small onClick=${() => go('mods')}>Go to Mods<//>`}
      <${Button} small onClick=${() => go('roster')}>Go to Roster<//>
    </div>
  </div>`;
}

export default function SuiteJerseys({ go }) {
  const u = useSlice('suite_jerseys');
  const textures = useSlice('suite_textures');
  const match = useSlice('suite_jersey_match');
  const meta = useMeta();
  const [league, setLeague] = useState('nhl');
  const [text, setText] = useState('');
  const [adding, setAdding] = useState(false);
  const [studio, setStudio] = useState(null);                // the jersey the Studio is open on
  const [letters, setLetters] = useState(true);
  const root = useRef(null), cards = useRef(null);
  const team = u && u.team, picked = u && u.picked;
  useEffect(() => { if (cards.current) cards.current.scrollTop = 0; }, [team, league, text]);
  useEffect(() => {                                     // a jersey that was just added is further down
    const on = cards.current && cards.current.querySelector('.cm-jersey.on');
    if (on) on.scrollIntoView({ block: 'nearest' });
  }, [picked && picked.id]);
  if (!u) return null;

  const previewBase = String((meta && meta.preview_base) || '/scorebug-preview/');
  const src = (key) => `${previewBase}tex-thumb/${key}.png?v=${encodeURIComponent(u.key || '')}`;
  const teams = u.teams || [];
  const shown = teams.find((t) => t.id === team);
  const leagues = [];
  teams.forEach((t) => {
    let one = leagues.find((l) => l.value === t.league);
    if (!one) { one = { value: t.league, name: t.league_name, fresh: 0 }; leagues.push(one); }
    one.fresh += t.new;
  });
  const options = [{ value: '', label: 'All leagues' }, ...leagues.map((l) => ({ value: l.value, label: l.fresh ? `${l.name} (${num(l.fresh)} new)` : l.name }))];
  const fits = (name, of) => (!league || of === league) && plain(name).includes(plain(text.trim()));
  // a search looks in every league when the chosen one has no such team
  let list = teams.filter((t) => fits(t.name, t.league));
  const wide = list.length === 0 && text.trim() !== '';
  if (wide) list = teams.filter((t) => plain(t.name).includes(plain(text.trim())));
  const all = u.groups || [];
  const groups = team !== UNUSED ? all : all.filter((g) => (g.id === 'other' ? !league && !text.trim() : wide ? plain(g.name).includes(plain(text.trim())) : fits(g.name, g.league)));
  const toTextures = (folder) => {                      // that page needs its own list: asked for here
    browseFor(folder);
    call('suite_page', 'textures');
    if (textures && textures.can.scan && textures.scan.state !== 'ready') call('suite_tex_list');
  };
  const onKey = (e) => {
    if (e.altKey || e.ctrlKey || e.metaKey || !e.key.startsWith('Arrow')) return;
    if (e.target.tagName === 'INPUT') {
      const first = e.key === 'ArrowDown' && e.target.closest('.cm-jerseyteams') && root.current.querySelector('.cm-teamlist [data-nav]');
      if (first) { e.preventDefault(); first.focus(); }
      return;
    }
    if (!e.target.closest('[data-nav]')) return;
    const next = step(root.current, e.target, e.key);
    e.preventDefault();
    if (next) { next.focus(); next.scrollIntoView({ block: 'nearest' }); }
  };

  if (u.state !== 'ready') {
    return html`<${Card} title="Jerseys" grow=${true}><div class="card-body cm-body cm-texbody">
      ${u.state === 'idle' && html`<div class="cm-texstart">
        <p>${u.game ? 'Read the jerseys once. Then change their pictures or add jerseys.'
          : 'No game folder was found. Set the game in Settings first.'}</p>
        ${u.game ? html`<${Button} kind="primary" disabled=${!u.can.read} onClick=${() => call('suite_jerseys_read')}>Read the game's jerseys<//>
          <div class="cm-note">The first time can take about a minute. Nothing in the game is changed.</div>`
          : html`<${Button} onClick=${() => go('setup')}>Go to Settings<//>`}
      </div>`}
      ${u.state === 'reading' && html`<div class="cm-texstart" role="status">
        <p>Reading the game's jerseys…</p>
        <${ProgressBar} active=${true} indeterminate=${true} label="Reading the game's jerseys"/>
        <div class="cm-note">This can take about a minute the first time.</div>
      </div>`}
      ${u.state === 'error' && html`<div class="cm-texstart">
        <div class="cm-problem" role="status">${u.error || 'The jerseys could not be read.'}</div>
        <div class="cm-buttons"><${Button} disabled=${!u.can.read} onClick=${() => call('suite_jerseys_read')}>Try again<//>
          <${Button} onClick=${() => call('suite_page', 'settings')}>Open Suite settings<//></div>
      </div>`}
    </div><//>`;
  }

  if (studio) return html`<${JerseyStudio} key=${studio.pic} jersey=${studio} base=${previewBase} version=${u.key || ''} onClose=${() => setStudio(null)}/>`;

  const canGive = u.roster && !u.problem && picked && picked.give;
  return html`<div class="cm-jerseys" data-pad-group="jerseys" ref=${root} onKeyDown=${onKey}>
    <${Card} title="Teams" className="cm-jt">
      <div class="card-body cm-jerseyteams">
        <${TextField} value=${text} placeholder="Search teams" ariaLabel="Search teams" delay=${120} onChange=${setText}/>
        <${Select} value=${league} options=${options} title="League" onChange=${setLeague}/>
        <button type="button" data-nav data-zone="teams" class=${cls('cm-team cm-unused', team === UNUSED && 'on')} aria-pressed=${team === UNUSED}
          onClick=${() => call('suite_jerseys_team', UNUSED)}><span>Unused</span><i>${num(u.unused)}</i></button>
        <div class="cm-teamlist" data-zone="teams" role="group" aria-label="Team" data-pad-list="teams">
          ${list.map((t) => html`<button key=${t.id} type="button" data-nav class=${cls('cm-team', t.id === team && 'on')} aria-pressed=${t.id === team}
              onClick=${() => call('suite_jerseys_team', t.id)}>
            <span>${t.name}</span>${t.new > 0 && html`<i>${num(t.new)} new</i>`}</button>`)}
          ${list.length === 0 && html`<div class="cm-note">No team has that name.</div>`}
        </div>
        <${Button} small disabled=${!u.can.read} title="Reads the list of jerseys from the game again." onClick=${() => call('suite_jerseys_read')}>Read again<//>
      </div>
    <//>
    <${Card} title=${team === UNUSED ? 'Unused jerseys' : shown ? shown.name : 'Jerseys'} className="cm-jc">
      <div class="card-body cm-texmain" data-zone="cards" data-pad-list="jerseys" ref=${cards}>
        ${team === UNUSED && html`<div class="cm-note">${GROUPS.unused[1]} Pick one, then add it to a team.</div>`}
        ${groups.map((g) => {
          const [title, note] = g.id in GROUPS ? GROUPS[g.id] : [g.name, ''];
          return html`<section key=${g.id} class="cm-jerseygroup">
            <div class="field-label">${title} (${num(g.jerseys.length)})</div>
            ${note && html`<div class="cm-note">${note}</div>`}
            <div class="cm-grid">${g.jerseys.map((j) => html`<${JerseyCard} key=${j.id} j=${j} team=${team} on=${!!picked && picked.id === j.id} busy=${u.busy} src=${src}/>`)}</div>
          </section>`;
        })}
        ${groups.length === 0 && html`<${Empty} small>${team === UNUSED ? 'No unused jersey fits this league and search.' : 'This team has no jerseys in the list.'}<//>`}
      </div>
    <//>
    <${Card} title=${picked ? [picked.team_name, picked.title].filter(Boolean).join(': ') : 'Jersey'} className="cm-jl">
      <div class="card-body cm-jerseylarge">
        <div class="cm-jerseystage">${picked ? html`<${JerseyView} jersey=${picked} base=${previewBase} version=${u.key || ''}
            lettersOn=${letters} onLetters=${setLetters}><${Flat} key=${picked.pic} pic=${picked.pic} src=${src(`${picked.pic}-l`)}/><//>`
          : html`<span class="cm-note">Pick a jersey.</span>`}</div>
        ${picked && html`<div class="cm-jerseyacts">
          <div class="cm-buttons">
            <${Button} small kind="primary" disabled=${!canGive || u.busy} title=${picked.why || (!u.roster ? 'Open a roster in Settings first.' : '')} onClick=${() => setAdding(true)}>Add to a team…<//>
            <${Button} small disabled=${u.busy} onClick=${() => setStudio(picked)}>Design your own…<//>
            ${picked.status === 'own' && html`<${Button} small disabled=${u.busy} onClick=${() => call('suite_jerseys_remove', team, picked.style)}>Remove from this team<//>`}
            ${picked.sub && html`<span class="cm-note">${picked.sub}</span>`}
          </div>
          ${picked.why && html`<div class="cm-note">${picked.why}</div>`}
        </div>`}
      </div>
    <//>
    <${Card} title="Its pictures" className="cm-jp"><div class="card-body cm-jerseyfiles"><${Pictures} u=${u} src=${src} onTextures=${toTextures}/></div><//>
    <${RosterBar} u=${u} match=${match} shown=${shown} go=${go}/>
    ${adding && picked && html`<${AddDialog} key=${picked.id} u=${u} jersey=${picked} leagues=${leagues.map((l) => ({ value: l.value, label: l.name }))} onClose=${() => setAdding(false)}/>`}
  </div>`;
}
