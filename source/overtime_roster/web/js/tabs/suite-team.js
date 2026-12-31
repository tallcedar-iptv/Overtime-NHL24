// Suite - Teams page, one team: its logos in every size and use the game has, its center ice and its colours. The picked
// picture has Replace, Export and Restore; every change is a Suite change of its own (Mods & restore lists it). Slice
// `suite_team`. The database editor of the same page is suite-teams.js.
import { html, cls, useState, useRef, useEffect } from '../lib.js';
import { useSlice, useMeta } from '../store.js';
import { call } from '../bridge.js';
import { Card, Button, Empty, ProgressBar, Select, TextField } from '../ui.js';
import { Thumb } from './suite-texbrowse.js';
import { PictureChange } from './suite-picture.js';
import { AskAI } from '../askai.js';

const NO_PICTURE = { none: 'no picture' };
const plain = (text) => String(text).normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const isColour = (text) => /^#?[0-9a-f]{6}$/i.test(text.trim());

// In a browser there is no file dialog: the path is typed.
function PathAsk({ label, onUse, onClose }) {
  const [path, setPath] = useState('');
  const pathRef = useRef('');
  const use = () => { const v = pathRef.current.trim(); if (v) onUse(v); };
  return html`<div class="cm-typed">
    <${TextField} value=${path} placeholder=${label} ariaLabel=${label} onEnter=${use} onChange=${(t) => { pathRef.current = t; setPath(t); }}/>
    <${Button} small disabled=${!path.trim()} onClick=${use}>Use this path<//>
    <${Button} small onClick=${onClose}>Close<//>
  </div>`;
}

function Picked({ u, p, src }) {
  const [asking, setAsking] = useState('');
  useEffect(() => { setAsking(''); }, [p.key]);
  const send = (name, path) => call(name, p.key, path || '').then((r) => { setAsking(r && r.type ? name : ''); });
  const ice = () => { call('suite_page', 'centerice'); call('suite_centerice_slot', p.ice); };
  const off = u.busy || !u.can.write;
  const pic = html`<${Thumb} key=${src} row=${NO_PICTURE} src=${src}/>`;
  return html`<div class="card-body cm-body">
    <${PictureChange} title=${p.title} before=${pic} after=${p.mine ? pic : html`<span class="cm-note">Your new picture</span>`}
      beforeLabel=${p.mine ? 'The game now has your picture' : 'In the game now'} afterLabel=${p.mine ? 'Changed by you' : 'After Replace'}
      note=${html`<span>${p.w > 0 ? `${p.w} × ${p.h} pixels · ` : ''}${p.mine ? 'Changed by you.' : 'Not changed by you.'}</span>`}
      replace=${html`<${Button} kind="primary" disabled=${off} onClick=${() => send('suite_team_replace')}
        title="Puts a picture of yours in the game. The game must be closed.">Replace…<//>`}
      extra=${html`<${Button} disabled=${u.busy} onClick=${() => send('suite_team_export')} title="Saves this picture as a PNG file">Export…<//>
        <${Button} disabled=${u.busy} onClick=${() => call('suite_team_design', p.key)}
          title="Opens a folder with this picture at the right size. Paint on it, then look at it under Tools, Drafts">Design it yourself<//>
        <${Button} disabled=${off || !p.mine} onClick=${() => call('suite_team_restore', p.key)}
          title=${p.mine ? 'Brings back the picture from before your changes' : 'You have not changed this picture'}>Restore<//>
        ${p.ice != null && html`<${Button} disabled=${u.busy} onClick=${ice} title="Finds or lays out a center ice picture and shows it before it goes in">Open Center Ice<//>`}`}/>
    ${asking && html`<${PathAsk} label=${asking === 'suite_team_export' ? 'Full path of the folder' : 'Full path of the picture'}
      onUse=${(v) => send(asking, v)} onClose=${() => setAsking('')}/>`}
    ${!u.can.write && u.why && html`<div class="cm-problem" role="status">${u.why}</div>`}
    <div class="cm-note">${p.ice != null ? 'Use a logo with a see-through background, or a photo of a whole rink.'
      : 'Your picture is fitted to this size, so use one of the same shape. Each size is its own picture in the game.'}</div>
    <div class="cm-note cm-filename" title=${p.file}>${p.file}</div>
  </div>`;
}

function Colours({ u }) {
  const [typed, setTyped] = useState({});
  const sig = JSON.stringify([u.team, u.colours]);
  useEffect(() => { setTyped({}); }, [sig]);            // another team, or the game has them now
  const changed = Object.keys(typed);
  const good = changed.every((f) => isColour(typed[f]));
  const put = (c, text) => setTyped((old) => {
    const next = { ...old, [c.field]: text };
    if (text.trim().replace('#', '').toUpperCase() === c.value) delete next[c.field];
    return next;
  });
  return html`<div class="card-body cm-body">
    ${u.colours.map((g) => html`<div key=${g.label} class="cm-colourgroup">
      <div class="field-label">${g.label}</div>
      <div class="cm-colours">${g.colours.map((c) => {
        const text = c.field in typed ? typed[c.field] : c.value;
        const name = `${g.label}: ${c.label}`;
        return html`<div key=${c.field} class=${cls('cm-colour', c.field in typed && 'on')}>
          <input type="color" aria-label=${name} title=${name} disabled=${u.busy}
            value=${'#' + (isColour(text) ? text.trim().replace('#', '') : c.value).toLowerCase()} onInput=${(e) => put(c, e.target.value.slice(1).toUpperCase())}/>
          <span>${c.label}</span>
          <${TextField} value=${text} disabled=${u.busy} ariaLabel=${name + ', as six letters and numbers'} onChange=${(t) => put(c, t)}/>
        </div>`;
      })}</div>
    </div>`)}
    ${changed.length > 0 && !good && html`<div class="cm-note cm-bad">Type a colour as six letters and numbers, for example 1D428A.</div>`}
    <div class="cm-buttons">
      <${Button} kind="primary" disabled=${u.busy || !u.can.write || !changed.length || !good} onClick=${() => call('suite_team_colours', typed)}
        title="Writes these colours into the game's own database. The game must be closed.">Save colours<//>
      <${Button} disabled=${!changed.length} onClick=${() => setTyped({})}>Put back<//>
    </div>
    <div class="cm-note">To take saved colours out again, press Restore beside them on Mods & restore.</div>
  </div>`;
}

export default function TeamPage({ go, active }) {
  const u = useSlice('suite_team');
  const meta = useMeta();
  const [league, setLeague] = useState('');
  const [find, setFind] = useState('');
  const [pick, setPick] = useState('');
  const state = u ? u.state : '';
  const free = !!u && u.can.read;
  // After the files changed the page is read again without another press, but once: while another program is still copying files
  // they change all the time. The next press, or coming back to the page, allows it again.
  const [again, setAgain] = useState(false);
  const read = () => { setAgain(false); call('suite_team_read'); };
  useEffect(() => { if (active === false) setAgain(false); }, [active]);
  useEffect(() => { if (active !== false && state === 'stale' && free && !again) { setAgain(true); call('suite_team_read'); } }, [state, free, active]);
  if (!u) return null;
  const base = String((meta && meta.preview_base) || '/scorebug-preview/');
  const src = (key) => `${base}tex-thumb/${key}.png?v=${encodeURIComponent(u.key || '')}`;
  const team = u.teams.find((t) => t.id === u.team);
  const at = league || (team && team.league) || 'nhl';
  const leagues = [];
  u.teams.forEach((t) => { if (!leagues.some((l) => l.value === t.league)) leagues.push({ value: t.league, label: t.league_name }); });
  const rank = (l) => (l.value === 'nhl' ? 0 : l.value === 'other' ? 2 : 1);
  leagues.sort((a, b) => rank(a) - rank(b) || a.label.localeCompare(b.label));
  const wanted = plain(find.trim());
  const listed = u.teams.filter((t) => (wanted ? plain(t.name).includes(wanted) : t.league === at));
  const all = u.groups.flatMap((g) => g.pictures);
  // the same kind of picture stays picked from team to team
  const p = all.find((x) => x.key === pick) || all.find((x) => x.title === pick) || all[0];
  const choose = (id) => { setAgain(false); if (p) setPick(p.title); call('suite_team_pick', id); };
  const ready = state === 'ready' && team;
  return html`<div class="columns cm cm-teampage" data-pad-group="team">
    <div class="col" data-pad-group="team-left">
      <${Card} n="1" title=${ready ? `Pictures of ${team.name}` : 'Teams'} grow=${true}
          aside=${ready && html`<${Button} small disabled=${u.busy || !all.length} title="A folder with all of these pictures, to paint on"
            onClick=${() => call('suite_team_design')}>Design them all<//>
            <${AskAI} kind="team" label="Design with AI" picture=${p ? p.key : ''}
              title="Opens the TallCedar terminal with this team's colours and the picked picture in its line. You read it there and press Enter to send it."/>
            <${Button} small disabled=${!u.can.read} title="Reads the teams from the game again." onClick=${read}>Read again<//>`}>
        <div class="card-body cm-body cm-texbody">
          ${state === 'idle' && html`<div class="cm-texstart">
            <p>${u.game ? "Read the teams once. Then change logos, center ice and colours."
              : 'No game folder was found. Set the game in Settings first.'}</p>
            ${u.game ? html`<${Button} kind="primary" disabled=${!u.can.read} onClick=${read}>Read the game's teams<//>
              <div class="cm-note">The first time can take about a minute. Nothing in the game is changed.</div>`
              : html`<${Button} onClick=${() => go('setup')}>Go to Settings<//>`}
          </div>`}
          ${state === 'stale' && again && free && html`<div class="cm-texstart" role="status">
            <p>The game files changed again since they were read. If another program is copying files, wait until it is done.</p>
            <${Button} kind="primary" onClick=${read}>Read again<//>
          </div>`}
          ${(state === 'reading' || state === 'stale' && !(again && free)) && html`<div class="cm-texstart" role="status">
            <p>${state === 'stale' ? 'The game files changed. Reading them again…' : "Reading the game's teams…"}</p>
            <${ProgressBar} active=${true} indeterminate=${true} label="Reading the game's teams"/>
            <div class="cm-note">This can take about a minute.</div>
          </div>`}
          ${state === 'error' && html`<div class="cm-texstart">
            <div class="cm-problem" role="status">${u.error || 'The teams could not be read.'}</div>
            <div class="cm-buttons"><${Button} disabled=${!u.can.read} onClick=${read}>Try again<//>
              <${Button} onClick=${() => call('suite_page', 'settings')}>Open Suite settings<//></div>
          </div>`}
          ${ready && html`<div class="cm-texsplit">
            <div class="cm-jerseyteams">
              <${Select} value=${at} options=${leagues} disabled=${!!wanted} title="League" onChange=${(v) => { setLeague(v);
                const first = u.teams.find((t) => t.league === v); if (first) choose(first.id); }}/>
              <${TextField} value=${find} placeholder="Search all teams" ariaLabel="Search all teams" onChange=${setFind}/>
              <div class="cm-teamlist" role="group" aria-label="Team" data-pad-list="team-teams">
                ${listed.map((t) => html`<button key=${t.id} type="button" class=${cls('cm-team', t.id === u.team && 'on')}
                  aria-pressed=${t.id === u.team} onClick=${() => { setLeague(t.league); choose(t.id); }}><span>${t.name}</span></button>`)}
                ${listed.length === 0 && html`<${Empty} small>No team has that in its name.<//>`}
              </div>
            </div>
            <div class="cm-texmain" key=${u.team} data-pad-list="team-pictures">
              ${u.note && html`<div class="cm-note">${u.note}</div>`}
              ${u.shared.map((s) => html`<div key=${s.what} class="cm-note">This team's ${s.what} is also the one of ${s.names.join(', ')}${s.more ? ` and ${s.more} more` : ''}: a change shows for all of them.</div>`)}
              ${u.groups.map((g) => html`<section key=${g.id} class="cm-jerseygroup">
                <div class="field-label">${g.label} (${g.pictures.length})</div>
                <div class="cm-grid">${g.pictures.map((x) => html`<button key=${x.key} type="button" class=${cls('cm-pic', p && x.key === p.key && 'on')}
                    title=${x.file} aria-pressed=${!!p && x.key === p.key} onClick=${() => setPick(x.key)}>
                  <span class="cm-picbox"><${Thumb} row=${NO_PICTURE} src=${src(x.key)}/></span>
                  <b class="cm-picname">${x.title}</b>
                  <i class="cm-picsize">${x.w > 0 ? `${x.w} × ${x.h}` : ''}${x.mine ? html` <em>changed</em>` : ''}</i>
                </button>`)}</div>
              </section>`)}
              ${all.length === 0 && html`<${Empty} small>The game has no logo files for this team.<//>`}
            </div>
          </div>`}
        </div>
      <//>
    </div>
    <div class="col" data-pad-group="team-right">
      ${ready && p && html`<${Card} n="2" title="This picture"><${Picked} u=${u} p=${p} src=${src(p.key)}/><//>`}
      ${ready && u.colours.length > 0 && html`<${Card} n="3" title="Colours"><${Colours} u=${u}/><//>`}
      ${!ready && html`<${Card} title="What you can do here">
        <div class="card-body cm-body">
          <div class="cm-note">Pick a team, then a picture. Replace it, save it, or bring yours back.</div>
          <div class="cm-note"><b>Database</b> opens the game's tables and .db files.</div>
        </div>
      <//>`}
    </div>
  </div>`;
}
