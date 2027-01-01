// Suite - Jerseys page. The team on L2 and its jersey on R2, the picked jersey large in the middle, the picture that Replace
// changes, one main button, and Details. Adding jerseys to the roster, the Studio, Export and Restore are in Tools. Jerseys go
// into the open roster (one edit each); only the pictures change the game's files, and the backend asks before that. Slice
// `suite_jerseys` (suite_jerseys.py). The team list and the jerseys follow Hockey Modding Suite's Uniforms and Unused pages.
import { html, cls, useState, useEffect } from '../lib.js';
import { useSlice, useMeta } from '../store.js';
import { call } from '../bridge.js';
import { Card, Button, Checkbox, Dropdown, Modal, ProgressBar, Select, StepRow, Tag, TextField } from '../ui.js';
import { Thumb, browseFor } from './suite-texbrowse.js';
import { JerseyView } from './jersey-view.js';
import { JerseyStudio } from './jersey-studio.js';
import { Details, PathAsk, PictureChange, TerminalSlot, useSuiteBar } from './suite-picture.js';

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

// Everything about the open roster: what is new in the game and what adding it means. The buttons are in Tools.
function RosterNote({ u, match, go }) {
  const total = u.total || {}, other = u.other || {};
  const old = total.gone > 0 || other.changed > 0;
  const follows = [
    other.fixed > 0 && `${many(other.fixed, 'new home or away jersey of another team comes', 'new home or away jerseys of other teams come')} in too.`,
    total.gone > 0 && `${many(total.gone, 'jersey that the game no longer lists leaves', 'jerseys that the game no longer lists leave')} this roster's list too.`,
    other.changed > 0 && `${many(other.changed, 'jersey the roster has already takes', 'jerseys the roster has already take')} over what the game changed.`,
    'Gear colours come from the game. Jerseys you added stay, unless the game lists the same one.',
  ].filter(Boolean);
  if (!u.roster) {
    return html`<div class="cm-said"><span class="cm-note">No roster is open, so there is nothing to add jerseys to. Pick one in Settings.</span>
      <${Button} small onClick=${() => go('setup')}>Go to Settings<//></div>`;
  }
  if (u.problem) return html`<div class="cm-problem" role="status">${u.problem}</div>`;
  if (!(total.new > 0) && !old) return null;
  return html`<div class="cm-said" role="status">
    <b>${total.new > 0 ? `${many(total.new, 'jersey', 'jerseys')} in the game ${total.new === 1 ? 'is' : 'are'} not in ${u.roster}. Tools adds them.`
      : total.gone > 0 ? `${many(total.gone, 'jersey', 'jerseys')} in this roster ${total.gone === 1 ? 'is' : 'are'} not in the game's list any more.`
        : `The game changed ${many(other.changed, 'jersey', 'jerseys')} of this roster.`}</b>
    ${total.new > 0 ? html`<span class="cm-note">${total.ticked > 0 ? `With either button: ${follows.join(' ')}` : 'None is ticked.'}</span>`
      : html`<span class="cm-note"><b>Match the game's jerseys</b> in Tools puts that right.</span>`}
    ${match && match.problem && total.new === 0 && html`<span class="cm-note cm-bad" role="alert">${match.problem}</span>`}
    <span class="cm-note">Only the open roster changes: <b>Save</b> on the Roster tab keeps it, Undo there takes it back. A Franchise you already started keeps its old list, so start a new one after saving.</span>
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
  const [slot, setSlot] = useState('');                      // the picture Replace changes
  const [typing, setTyping] = useState('');                  // 'replace' | 'export': no file window, the path is typed
  const picked = u && u.picked;
  useEffect(() => { setSlot(''); setTyping(''); }, [picked && picked.id]);
  const page = {};
  useSuiteBar(page);
  if (!u) return null;

  const previewBase = String((meta && meta.preview_base) || '/scorebug-preview/');
  const src = (key) => `${previewBase}tex-thumb/${key}.png?v=${encodeURIComponent(u.key || '')}`;
  const team = u.team;
  const teams = u.teams || [];
  const shown = teams.find((t) => t.id === team);
  const leagues = [];
  teams.forEach((t) => {
    let one = leagues.find((l) => l.value === t.league);
    if (!one) { one = { value: t.league, name: t.league_name, fresh: 0 }; leagues.push(one); }
    one.fresh += t.new;
  });
  const leagueOptions = [{ value: '', label: 'All leagues' }, ...leagues.map((l) => ({ value: l.value, label: l.fresh ? `${l.name} (${num(l.fresh)} new)` : l.name }))];
  const fits = (name, of) => (!league || of === league) && plain(name).includes(plain(text.trim()));
  // a search looks in every league when the chosen one has no such team
  let list = teams.filter((t) => fits(t.name, t.league));
  const wide = list.length === 0 && text.trim() !== '';
  if (wide) list = teams.filter((t) => plain(t.name).includes(plain(text.trim())));
  const all = u.groups || [];
  const groups = team !== UNUSED ? all : all.filter((g) => (g.id === 'other' ? !league && !text.trim() : wide ? plain(g.name).includes(plain(text.trim())) : fits(g.name, g.league)));
  const groupTitle = (g) => (g.id in GROUPS ? GROUPS[g.id][0] : g.name);
  const jerseys = [];
  groups.forEach((g, i) => {
    if (i) jerseys.push({ sep: true });
    g.jerseys.forEach((j) => jerseys.push({ value: j.id, label: j.title + (j.status === 'new' ? ' (new)' : ''), title: groupTitle(g) }));
  });
  const toTextures = (folder) => {                      // that page needs its own list: asked for here
    browseFor(folder);
    call('suite_page', 'textures');
    if (textures && textures.can.scan && textures.scan.state !== 'ready') call('suite_tex_list');
  };

  if (u.state !== 'ready') {
    return html`<${Card} title="Jerseys" grow=${true}><div class="card-body cm-body cm-texbody">
      ${u.state === 'idle' && html`<div class="cm-texstart">
        <p>${u.game ? 'Read the jerseys once. Then change their pictures or add jerseys.'
          : 'No game folder was found. Set the game in Settings first.'}</p>
        ${u.game ? html`<${Button} kind="primary" disabled=${!u.can.read} onClick=${() => call('suite_jerseys_read')}>Read the game's jerseys<//>
          <div class="cm-note">The first time can take about a minute. Nothing in the game is changed.</div>`
          : html`<${Button} onClick=${() => go('setup')}>Go to Settings<//>`}
        <${TerminalSlot}/>
      </div>`}
      ${u.state === 'reading' && html`<div class="cm-texstart" role="status">
        <p>Reading the game's jerseys…</p>
        <${ProgressBar} active=${true} indeterminate=${true} label="Reading the game's jerseys"/>
        <div class="cm-note">This can take about a minute the first time.</div>
        <${TerminalSlot}/>
      </div>`}
      ${u.state === 'error' && html`<div class="cm-texstart">
        <div class="cm-problem" role="status">${u.error || 'The jerseys could not be read.'}</div>
        <div class="cm-buttons"><${Button} disabled=${!u.can.read} onClick=${() => call('suite_jerseys_read')}>Try again<//>
          <${Button} onClick=${() => call('suite_page', 'settings')}>Open Suite settings<//></div>
        <${TerminalSlot}/>
      </div>`}
    </div><//>`;
  }

  if (studio) return html`<${JerseyStudio} key=${studio.pic} jersey=${studio} base=${previewBase} version=${u.key || ''} onClose=${() => setStudio(null)}/>`;

  const files = (picked && picked.files) || [];
  const file = files.find((f) => f.slot === slot) || files.find((f) => f.main) || files[0] || null;
  const off = u.busy || !!u.write_problem;
  const run = (what, path) => file && call(`suite_jerseys_${what}`, file.slot, path || '').then((r) => { if (r && r.type) setTyping(what); });
  const canGive = u.roster && !u.problem && picked && picked.give;
  const total = u.total || {}, other = u.other || {};
  const old = total.gone > 0 || other.changed > 0;
  const fresh = groups.flatMap((g) => g.jerseys).filter((j) => j.status === 'new');

  page.main = html`<${Dropdown} which="main" glyph="L2" label="Team" value=${team}
    options=${[...list.map((t) => ({ value: t.id, label: t.name + (t.new > 0 ? ` (${num(t.new)} new)` : '') })),
      { sep: true }, { value: UNUSED, label: `Unused (${num(u.unused)})` }]}
    onChange=${(id) => call('suite_jerseys_team', id)}
    header=${html`<${StepRow} label="League" value=${league} options=${leagueOptions} onChange=${setLeague}/>
      <${TextField} value=${text} placeholder="Search teams" ariaLabel="Search teams" delay=${120} onChange=${setText}/>`}/>`;
  page.second = html`<${Dropdown} which="second" glyph="R2" label="Jersey" value=${picked ? picked.id : ''} options=${jerseys}
    disabled=${!jerseys.length} onChange=${(id) => call('suite_jerseys_pick', id)}/>`;
  page.items = [
    ...fresh.map((j) => ({ id: `tick-${j.style}`, switch: true, label: j.fixed ? `${j.title} (always added)` : `Add ${j.title}`, on: j.on,
      disabled: j.fixed || u.busy, run: (on) => call('suite_jerseys_tick', team, j.style, on) })),
    total.new > 0 && { id: 'j-add', label: `Add ticked jerseys (${num(u.ticked)})`, disabled: !u.can.add, run: () => call('suite_jerseys_add') },
    total.new > 0 && { id: 'j-all', label: `Add all teams' new jerseys (${num(total.ticked)})`, disabled: !u.can.all, run: () => call('suite_jerseys_add', true) },
    total.new === 0 && old && { id: 'j-match', label: "Match the game's jerseys", disabled: !match || match.busy, run: () => call('suite_jerseys_match') },
    { id: 'j-give', label: 'Add to a team…', disabled: !canGive || u.busy, run: () => setAdding(true) },
    picked && picked.status === 'own' && { id: 'j-remove', label: 'Remove from this team', disabled: u.busy, run: () => call('suite_jerseys_remove', team, picked.style) },
    { id: 'j-studio', label: 'Design your own…', disabled: !picked || u.busy, run: () => setStudio(picked) },
    { id: 'j-export', label: 'Export this picture…', disabled: !file || u.busy, run: () => run('export') },
    { id: 'j-restore', label: 'Restore this picture', disabled: !file || !file.changed || off, run: () => run('restore') },
    { id: 'j-textures', label: 'Open in Textures', disabled: !picked || !picked.folder, run: () => toTextures(picked.folder) },
    { id: 'j-read', label: 'Read again', disabled: !u.can.read, run: () => call('suite_jerseys_read') },
    { id: 'j-mods', label: 'Go to Mods', run: () => go('mods') },
    { id: 'j-roster', label: 'Go to Roster', run: () => go('roster') },
  ];

  const pic = file && html`<${Flat} pic=${file.pic} src=${src(file.pic)}/>`;
  return html`<div class="cm-view cm-jerseys" data-pad-group="jerseys">
    <div class="cm-center" data-pad-list="jerseys">
      <div class="cm-stagebox">${picked ? html`<${JerseyView} jersey=${picked} base=${previewBase} version=${u.key || ''}
          lettersOn=${letters} onLetters=${setLetters}><${Flat} key=${picked.pic} pic=${picked.pic} src=${src(`${picked.pic}-l`)}/><//>`
        : html`<span class="cm-note">${groups.length ? 'Pick a jersey on R2.' : team === UNUSED ? 'No unused jersey fits this league and search.' : 'This team has no jerseys in the list.'}</span>`}</div>
      ${files.length > 0 && html`<${StepRow} label="Picture" value=${file.slot} options=${files.map((f) => ({ value: f.slot, label: f.label }))} onChange=${setSlot}/>`}
      ${picked && !files.length && html`<div class="cm-note">Overtime found no pictures of this jersey in the game.</div>`}
      ${file && html`<${Button} kind="primary" big className="cm-main" disabled=${off || !!file.why} title=${file.why || u.write_problem || 'Put your own picture into the game'}
        onClick=${() => run('replace')}>Replace picture…<//>`}
      <${TerminalSlot}/>
      ${typing && html`<${PathAsk} label=${typing === 'replace' ? 'Path of your picture' : 'Folder to save it in'} use="Use"
        onUse=${(path) => { setTyping(''); run(typing, path); }} onClose=${() => setTyping('')}/>`}
      ${u.write_problem && html`<div class="cm-problem" role="status">${u.write_problem}</div>`}
      ${picked && picked.why && html`<div class="cm-note">${picked.why}</div>`}
      <${RosterNote} u=${u} match=${match} go=${go}/>
      <${Details}>
        <div class="cm-note">${picked ? [picked.team_name, picked.title, picked.sub].filter(Boolean).join(' · ') : 'No jersey is picked.'}</div>
        ${file && html`<${PictureChange} title=${file.label} before=${pic} after=${file.changed ? pic : html`<span class="cm-note">Your new picture</span>`}
          beforeLabel=${file.changed ? 'The game now has your picture' : 'In the game now'} afterLabel=${file.changed ? 'Replaced' : 'After Replace'}
          note=${html`<span title=${file.slot}>${file.size}${file.changed ? html` <${Tag} tone="good">Replaced<//>` : ''}</span>`}/>
          <div class="cm-note">Every team that wears this jersey shows the picture you put in.</div>`}
        ${picked && team === UNUSED && html`<div class="cm-note">${GROUPS.unused[1]} Pick one, then Add to a team in Tools.</div>`}
        ${picked && picked.status === 'new' && GROUPS.new && html`<div class="cm-note">${GROUPS.new[1]}</div>`}
        ${!(total.new > 0) && !old && u.roster && !u.problem && html`<div class="cm-note">${u.roster} has every jersey of the installed game. New ones come with a mod package that has jerseys: install it on the Mods tab, then Read again in Tools.</div>`}
      <//>
    </div>
    ${adding && picked && html`<${AddDialog} key=${picked.id} u=${u} jersey=${picked} leagues=${leagues.map((l) => ({ value: l.value, label: l.name }))} onClose=${() => setAdding(false)}/>`}
  </div>`;
}
