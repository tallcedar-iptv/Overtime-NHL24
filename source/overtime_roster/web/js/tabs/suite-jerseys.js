// Suite - Jerseys page. One team's jerseys as pictures: what the open roster has and what only the installed game has
// (from a mod package). The ticked new ones go into the open roster as one edit; no game file is changed. Slice
// `suite_jerseys`. "Edit its pictures" opens the Textures page on that jersey's folder.
import { html, cls, useState } from '../lib.js';
import { useSlice, useMeta } from '../store.js';
import { call } from '../bridge.js';
import { Card, Button, Checkbox, Empty, ProgressBar, Select } from '../ui.js';
import { Thumb, browseFor } from './suite-texbrowse.js';
import { JerseyView } from './jersey-view.js';

const num = (n) => Number(n || 0).toLocaleString('en-US');
const many = (n, one, more) => `${num(n)} ${n === 1 ? one : more}`;
const NO_PICTURE = { none: 'no picture' };
const GROUPS = [
  ['new', 'New: only in the installed game', 'Tick the ones you want in this roster.'],
  ['in', 'In this roster already', ''],
  ['game', 'In the game', ''],
  ['gone', 'In this roster, but no longer in the game\'s list', 'They leave the list with the next jerseys you add.'],
];

function Jersey({ j, team, src, busy, onEdit, onTurn }) {
  return html`<div class=${cls('cm-jersey', j.status === 'new' && j.on && 'on')}>
    <span class="cm-picbox">${j.pic ? html`<${Thumb} row=${NO_PICTURE} src=${src}/>` : html`<span class="cm-noimg">${NO_PICTURE.none}</span>`}</span>
    <b>${j.title}</b>
    <i>${j.sub}</i>
    ${j.status === 'new' && html`<${Checkbox} on=${j.on} disabled=${j.fixed || busy}
      title=${j.fixed ? 'A home or away jersey always comes in: a team must never be without one.' : ''}
      onChange=${(on) => call('suite_jerseys_tick', team, j.style, on)}>${j.fixed ? 'Always added' : 'Add'}<//>`}
    ${j.pic && html`<${Button} small onClick=${() => onTurn(j)} title="The jersey, pants and socks as a model you can turn">See it in 3D<//>`}
    ${j.folder && html`<${Button} small onClick=${() => onEdit(j.folder)} title="Opens the Textures page with only this jersey's pictures">Edit its pictures<//>`}
  </div>`;
}

export default function SuiteJerseys({ go }) {
  const u = useSlice('suite_jerseys');
  const textures = useSlice('suite_textures');
  const match = useSlice('suite_jersey_match');
  const meta = useMeta();
  const [picked, setLeague] = useState('');
  const [turned, setTurned] = useState(null);          // the jersey shown in 3D
  if (!u) return null;
  const previewBase = String((meta && meta.preview_base) || '/scorebug-preview/');
  const src = (key) => `${previewBase}tex-thumb/${key}.png?v=${encodeURIComponent(u.key || '')}`;
  const teams = u.teams || [];
  const shown = teams.find((t) => t.id === u.team);
  const league = picked || (shown && shown.league) || 'nhl';
  const leagues = [];
  teams.forEach((t) => {
    let one = leagues.find((l) => l.value === t.league);
    if (!one) { one = { value: t.league, name: t.league_name, fresh: 0 }; leagues.push(one); }
    one.fresh += t.new;
  });
  const options = leagues.map((l) => ({ value: l.value, label: l.fresh ? `${l.name} (${num(l.fresh)} new)` : l.name }));
  const pickLeague = (value) => {
    setLeague(value);
    const first = teams.find((t) => t.league === value);
    if (first) call('suite_jerseys_team', first.id);
  };
  // the Textures page needs its own list: asked for here, so that the player lands on the jersey's pictures
  const edit = (folder) => {
    browseFor(folder);
    call('suite_page', 'textures');
    if (textures && textures.can.scan && textures.scan.state !== 'ready') call('suite_tex_list');
  };
  const total = u.total || {};
  const other = u.other || {};
  const old = total.gone > 0 || other.changed > 0;
  const ready = u.state === 'ready';
  const in3d = turned && (u.jerseys || []).find((j) => j.pic && j.pic === turned.pic);
  const follows = [
    other.fixed > 0 && `${many(other.fixed, 'new home or away jersey of another team comes', 'new home or away jerseys of other teams come')} in too.`,
    total.gone > 0 && `${many(total.gone, 'jersey that the game no longer lists leaves', 'jerseys that the game no longer lists leave')} this roster's list too.`,
    other.changed > 0 && `${many(other.changed, 'jersey the roster has already takes', 'jerseys the roster has already take')} over what the game changed.`,
    'The colours of all jerseys come from the game.',
  ].filter(Boolean);
  return html`<div class="columns cm cm-jerseys">
    <div class="col">
      <${Card} n="1" title=${ready && shown ? `Jerseys of ${shown.name}` : 'Jerseys'} grow=${true}
          aside=${ready && html`<${Button} small disabled=${!u.can.read} title="Reads the list of jerseys from the game again."
            onClick=${() => call('suite_jerseys_read')}>Read again<//>`}>
        <div class="card-body cm-body cm-texbody">
          ${u.state === 'idle' && html`<div class="cm-texstart">
            <p>${u.game ? 'Overtime reads the list of jerseys in your game. Then you can see every team\'s jerseys and pick which new ones go into your roster.'
              : 'No game folder was found. Set the game on Setup first.'}</p>
            ${u.game ? html`<${Button} kind="primary" disabled=${!u.can.read} onClick=${() => call('suite_jerseys_read')}>Read the game's jerseys<//>
              <div class="cm-note">The first time can take about a minute. Nothing in the game is changed.</div>`
              : html`<${Button} onClick=${() => go('setup')}>Go to Setup<//>`}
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
          ${ready && html`<div class="cm-texsplit">
            <div class="cm-jerseyteams">
              <${Select} value=${league} options=${options} title="League" onChange=${pickLeague}/>
              <div class="cm-teamlist" role="group" aria-label="Team">
                ${teams.filter((t) => t.league === league).map((t) => html`<button key=${t.id} type="button"
                    class=${cls('cm-team', t.id === u.team && 'on')} aria-pressed=${t.id === u.team}
                    onClick=${() => call('suite_jerseys_team', t.id)}>
                  <span>${t.name}</span>${t.new > 0 && html`<i>${num(t.new)} new</i>`}
                </button>`)}
              </div>
            </div>
            <div class="cm-texmain" key=${u.team}>
              ${in3d && html`<section class="cm-jersey3d">
                <div class="cm-inline"><${Button} small onClick=${() => setTurned(null)}>Back to the jerseys<//><b>${in3d.title}</b><span class="cm-note">${in3d.sub}</span></div>
                <${JerseyView} jersey=${in3d} base=${previewBase} version=${u.key}><${Thumb} row=${NO_PICTURE} src=${src(in3d.pic)}/><//>
              </section>`}
              ${!in3d && GROUPS.map(([id, title, note]) => {
                const list = (u.jerseys || []).filter((j) => j.status === id);
                return list.length > 0 && html`<section key=${id} class="cm-jerseygroup">
                  <div class="field-label">${title} (${num(list.length)})</div>
                  ${note && html`<div class="cm-note">${note}</div>`}
                  <div class="cm-grid">${list.map((j) => html`<${Jersey} key=${j.style} j=${j} team=${u.team} busy=${u.busy} src=${src(j.pic)} onEdit=${edit} onTurn=${setTurned}/>`)}</div>
                </section>`;
              })}
              ${(u.jerseys || []).length === 0 && html`<${Empty} small>This team has no jerseys in the list.<//>`}
            </div>
          </div>`}
        </div>
      <//>
    </div>
    <div class="col">
      <${Card} n="2" title="Add to your roster">
        <div class="card-body cm-body">
          ${!u.roster && html`<div class="cm-note">No roster is open, so there is nothing to add to. Pick one in Setup.</div>
            <div class="cm-buttons"><${Button} onClick=${() => go('setup')}>Go to Setup<//></div>`}
          ${u.roster && !u.problem && html`<div class="cm-status" role="status">${!ready ? u.roster
            : total.new > 0 ? `${many(total.new, 'jersey', 'jerseys')} in the game ${total.new === 1 ? 'is' : 'are'} not in ${u.roster}.`
              : `${u.roster} has every jersey of the installed game.`}</div>`}
          ${u.problem && html`<div class="cm-problem" role="status">${u.problem}</div>`}
          ${u.roster && ready && total.new > 0 && html`<div class="cm-buttons">
              <${Button} kind="primary" disabled=${!u.can.add} onClick=${() => call('suite_jerseys_add')}
                title=${shown ? `Only the new jerseys of ${shown.name}` : ''}>Add ticked jerseys (${num(u.ticked)})<//>
              <${Button} disabled=${!u.can.all} onClick=${() => call('suite_jerseys_add', true)}
                title="The new jerseys of every team, without the ones you unticked">Add all teams' new jerseys (${num(total.ticked)})<//>
            </div>
            ${total.ticked > 0 && html`<div class="cm-note">With either button:</div>
              <ul class="cm-note cm-list">${follows.map((line) => html`<li key=${line}>${line}</li>`)}</ul>`}`}
          ${ready && u.roster && !u.problem && total.new === 0 && html`<div class="cm-note">There are no new jerseys to add. New ones come with a mod package that has jerseys: install it on the Mods tab, then read the game's jerseys again.</div>
            ${old && html`<div class="cm-note">${total.gone > 0
              ? `${many(total.gone, 'jersey', 'jerseys')} in this roster ${total.gone === 1 ? 'is' : 'are'} not in the game's list any more.`
              : `The game changed ${many(other.changed, 'jersey', 'jerseys')} of this roster.`}${' '}
              <b>Match the game's jerseys</b> puts that right.</div>`}
            ${match && match.problem && html`<div class="cm-problem" role="alert">${match.problem}</div>`}
            <div class="cm-buttons"><${Button} onClick=${() => go('mods')}>Go to Mods<//>
              ${old && html`<${Button} kind="primary" disabled=${!match || match.busy} onClick=${() => call('suite_jerseys_match')}
                title="Copies the installed game's whole jersey list into the open roster">Match the game's jerseys<//>`}</div>`}
        </div>
      <//>
      <${Card} n="3" title="Then">
        <div class="card-body cm-body">
          <div class="cm-note">Adding changes only the open roster. Press <b>Save</b> on the Roster tab to keep it, or Undo there under My edits.</div>
          <div class="cm-note">A Franchise copies the jersey list when it starts. One you already started keeps its old list, so start a new one after saving.</div>
          ${u.roster && html`<div class="cm-buttons"><${Button} onClick=${() => go('roster')}>Go to Roster<//></div>`}
        </div>
      <//>
      <${Card} n="4" title="Change how a jersey looks">
        <div class="card-body cm-body">
          <div class="cm-note"><b>Edit its pictures</b> opens Textures with the files of that one jersey. The Textures page has everything else of the game.</div>
        </div>
      <//>
    </div>
  </div>`;
}
