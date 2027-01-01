// Suite - Teams page, one team: the team on L2 and any of its pictures on R2 (logos in every size and use, center ice,
// crest), before and after side by side, six quick tiles, one Replace button, colours and Details folded. Every change is a
// Suite change of its own (Mods & restore lists it). Slice `suite_team`. The database editor of the same page is suite-teams.js.
import { html, cls, useState, useRef, useEffect } from '../lib.js';
import { useSlice, useMeta } from '../store.js';
import { call } from '../bridge.js';
import { Card, Button, Dropdown, Fold, ProgressBar, StepRow, TextField } from '../ui.js';
import { Thumb } from './suite-texbrowse.js';
import { Details, PathAsk, PictureChange, useSuiteBar } from './suite-picture.js';
import { AskAI } from '../askai.js';

const NO_PICTURE = { none: 'no picture' };
const plain = (text) => String(text).normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const isColour = (text) => /^#?[0-9a-f]{6}$/i.test(text.trim());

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
  return html`<div class="cm-body">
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

// the six tiles under the two pictures: one of each kind the team has
const QUICK = [['Logo', (g, x) => g === 'logo' && /^logo(, large)?$/i.test(x.title)], ['Logo', (g) => g === 'logo'],
  ['Center ice', (g, x) => g === 'rink' && x.ice != null], ['Center ice', (g) => g === 'rink'], ['Crest', (g) => g === 'crest'],
  ['One colour', (g) => g === 'styled'], ['City', (g, x) => g === 'menu' && /city|background/i.test(x.title)],
  ['Arena', (g, x) => g === 'menu' && /arena/i.test(x.title)]];
function quickTiles(groups) {
  const all = groups.flatMap((g) => g.pictures.map((x) => [g.id, x]));
  const out = [];
  QUICK.forEach(([label, fits]) => {
    if (out.some(([l]) => l === label)) return;
    const found = all.find(([g, x]) => fits(g, x));
    if (found) out.push([label, found[1]]);
  });
  return out;
}

export default function TeamPage({ go, active, onDatabase }) {
  const u = useSlice('suite_team');
  const meta = useMeta();
  const [league, setLeague] = useState('');
  const [find, setFind] = useState('');
  const [pick, setPick] = useState('');
  const [asking, setAsking] = useState('');
  const state = u ? u.state : '';
  const free = !!u && u.can.read;
  // After the files changed the page is read again without another press, but once: while another program is still copying files
  // they change all the time. The next press, or coming back to the page, allows it again.
  const [again, setAgain] = useState(false);
  const read = () => { setAgain(false); call('suite_team_read'); };
  useEffect(() => { if (active === false) setAgain(false); }, [active]);
  useEffect(() => { if (active !== false && state === 'stale' && free && !again) { setAgain(true); call('suite_team_read'); } }, [state, free, active]);
  useEffect(() => { setAsking(''); }, [pick, u && u.team]);
  const page = {};
  useSuiteBar(page);
  page.items = [{ id: 't-db', label: 'Database', run: onDatabase }];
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

  if (!ready) {
    return html`<div class="cm-view" data-pad-group="team"><div class="cm-center"><section class="card"><div class="card-body cm-body">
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
    </div></section></div></div>`;
  }

  const off = u.busy || !u.can.write;
  const send = (name, path) => p && call(name, p.key, path || '').then((r) => { setAsking(r && r.type ? name : ''); });
  const ice = () => { call('suite_page', 'centerice'); call('suite_centerice_slot', p.ice); };
  const pictures = u.groups.flatMap((g, i) => [...(i ? [{ sep: true }] : []),
    ...g.pictures.map((x) => ({ value: x.key, label: x.title + (x.mine ? ' (changed)' : ''), title: `${g.label}: ${x.file}` }))]);
  page.main = html`<${Dropdown} which="main" glyph="L2" label="Team" value=${u.team}
    options=${listed.map((t) => ({ value: t.id, label: t.name }))} onChange=${(id) => { const t = u.teams.find((x) => x.id === id); if (t) setLeague(t.league); choose(id); }}
    header=${html`<${StepRow} label="League" value=${at} options=${leagues} disabled=${!!wanted}
        onChange=${(v) => { setLeague(v); const first = u.teams.find((t) => t.league === v); if (first) choose(first.id); }}/>
      <${TextField} value=${find} placeholder="Search all teams" ariaLabel="Search all teams" onChange=${setFind}/>`}/>`;
  page.second = html`<${Dropdown} which="second" glyph="R2" label="Picture" value=${p ? p.key : ''} options=${pictures}
    disabled=${!all.length} onChange=${setPick}/>`;
  page.items = [
    { id: 't-db', label: 'Database', run: onDatabase },
    { id: 't-design', label: 'Design them all', disabled: u.busy || !all.length, run: () => call('suite_team_design') },
    p && p.ice != null && { id: 't-ice', label: 'Open Center Ice', disabled: u.busy, run: ice },
    { id: 't-read', label: 'Read again', disabled: !u.can.read, run: read },
  ];
  const pic = p && html`<${Thumb} key=${src(p.key)} row=${NO_PICTURE} src=${src(p.key)}/>`;
  const tiles = quickTiles(u.groups);
  const colourNames = u.colours.map((g) => g.label).join(', ');

  return html`<div class="cm-view cm-teampage" data-pad-group="team">
    <div class="cm-center" data-pad-list="team-pictures" key=${u.team}>
      ${!p && html`<div class="cm-note">The game has no logo files for this team.</div>`}
      ${p && html`<${PictureChange} before=${pic} after=${p.mine ? pic : html`<span class="cm-note">Your new picture</span>`}
        beforeLabel=${p.mine ? 'The game now has your picture' : 'In the game now'} afterLabel=${p.mine ? 'Changed by you' : 'After Replace'}/>`}
      ${tiles.length > 0 && html`<div class="cm-quick">${tiles.map(([label, x]) => html`<button key=${label} type="button"
          class=${cls('cm-pic', p && x.key === p.key && 'on')} title=${x.file} aria-pressed=${!!p && x.key === p.key} onClick=${() => setPick(x.key)}>
        <span class="cm-picbox"><${Thumb} row=${NO_PICTURE} src=${src(x.key)}/></span><b class="cm-picname">${label}</b></button>`)}</div>`}
      ${p && html`<${Button} kind="primary" big className="cm-main" disabled=${off} onClick=${() => send('suite_team_replace')}
        title="Puts a picture of yours in the game. The game must be closed.">Replace…<//>`}
      ${p && html`<div class="cm-row-buttons">
        <${Button} small disabled=${u.busy} onClick=${() => call('suite_team_design', p.key)}
          title="Opens a folder with this picture at the right size. Paint on it, then look at it under Tools, Drafts">Design it yourself<//>
        <${Button} small disabled=${u.busy} onClick=${() => send('suite_team_export')} title="Saves this picture as a PNG file">Export<//>
        <${Button} small disabled=${off || !p.mine} onClick=${() => call('suite_team_restore', p.key)}
          title=${p.mine ? 'Brings back the picture from before your changes' : 'You have not changed this picture'}>Restore<//>
        <${AskAI} kind="team" label="Design with AI" picture=${p.key}
          title="Opens the TallCedar terminal with this team's colours and the picked picture in its line. You read it there and press Enter to send it."/>
      </div>`}
      ${asking && html`<${PathAsk} label=${asking === 'suite_team_export' ? 'Full path of the folder' : 'Full path of the picture'}
        onUse=${(v) => send(asking, v)} onClose=${() => setAsking('')}/>`}
      ${!u.can.write && u.why && html`<div class="cm-problem" role="status">${u.why}</div>`}
      ${u.dirty && html`<div class="cm-note">The database has edits that are not saved yet.</div>`}
      ${u.colours.length > 0 && html`<${Fold} label="Colours" aside=${colourNames} className="cm-details"><${Colours} u=${u}/><//>`}
      <${Details}>
        ${p && html`<div class="cm-note">${p.title}${p.w > 0 ? ` · ${p.w} × ${p.h} pixels` : ''} · ${p.mine ? 'Changed by you.' : 'Not changed by you.'}</div>
          <div class="cm-note">${p.ice != null ? 'Use a logo with a see-through background, or a photo of a whole rink.'
            : 'Your picture is fitted to this size, so use one of the same shape. Each size is its own picture in the game.'}</div>
          <div class="cm-note cm-filename" title=${p.file}>${p.file}</div>`}
        ${u.note && html`<div class="cm-note">${u.note}</div>`}
        ${u.shared.map((s) => html`<div key=${s.what} class="cm-note">This team's ${s.what} is also the one of ${s.names.join(', ')}${s.more ? ` and ${s.more} more` : ''}: a change shows for all of them.</div>`)}
      <//>
    </div>
  </div>`;
}
