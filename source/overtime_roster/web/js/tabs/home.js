// Home: the start page. A large Play NHL 24, what is worth doing now, the two folders for a new player, and a grouped
// list of everything else. Facts come from the existing slices only; Python rules are in docs/CONTRACT.md.
import { html, cls, useState } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { Button } from '../ui.js';
import { saveRoster } from '../savebar.js';
import { homePrompts, firstSteps, MENU } from '../home-rules.js';

export const tip = 'Start here: play NHL 24, or pick what to do next.';

const SKIP_KEY = 'overtime24.home.skip';

function loadSkip() {
  try {
    const value = JSON.parse(window.localStorage.getItem(SKIP_KEY) || '[]');
    return Array.isArray(value) ? value.filter((x) => typeof x === 'string') : [];
  } catch (err) {
    return [];
  }
}

function saveSkip(list) {
  try { window.localStorage.setItem(SKIP_KEY, JSON.stringify(list)); } catch (err) { /* private mode: skip for now */ }
}

// Windows' folder picker; in a browser (no window to show it in) Python answers {type: true} and the path is typed
async function findGame() {
  const reply = await call('setup_find');
  if (!reply || !reply.type) return;
  const typed = window.prompt("The full path of NHL 24's game folder (with eboot.bin) or of a build (with nhl24.exe):", '');
  if (typed && typed.trim()) call('setup_find_set', typed.trim());
}

function openRoster(id) {
  return call('rosters_open', id);
}

function goMenu(entry, go) {
  if (entry.type === 'suite') {
    go('suite');
    call('suite_page', entry.id);
  } else {
    go(entry.id);
  }
}

function RosterChoices({ rows }) {
  if (!rows.length) return null;
  return html`<div class="hm-chooselist" data-pad-list="rosters">
    ${rows.map((r) => html`<button type="button" key=${r.id} class="hm-chooserow" disabled=${!!r.problem}
        title=${r.problem || 'Open this roster'} onClick=${() => openRoster(r.id)}>
      <b>${r.name}</b><span>${[r.place !== r.name && r.place, r.saved && `Saved ${r.saved}`].filter(Boolean).join(', ')}</span>
    </button>`)}
  </div>`;
}

function PromptAction({ prompt, rows, busy, rosterBusy, go }) {
  const a = prompt.action;
  if (!a) return null;
  if (a.kind === 'find-game') {
    return html`<${Button} kind="primary" disabled=${busy} onClick=${findGame}>Find game...<//>`;
  }
  if (a.kind === 'choose-roster') {
    return html`<${RosterChoices} rows=${rows}/>`;
  }
  if (a.kind === 'setup') {
    return html`<${Button} onClick=${() => go('setup')}>Open Settings<//>`;
  }
  if (a.kind === 'save') {
    return html`<${Button} disabled=${rosterBusy} onClick=${saveRoster}>Save<//>`;
  }
  if (a.kind === 'goto') {
    return html`<${Button} disabled=${rosterBusy && a.tab === 'patch'} onClick=${() => go(a.tab)}>${a.label}<//>`;
  }
  if (a.kind === 'move') {
    return html`<${Button} kind="primary" disabled=${busy} onClick=${() => call('setup_move')}
      title="Copies saves and settings from emulator\\dist into emulator\\Tallcedar-native. The old folder stays as it is.">${a.label}<//>`;
  }
  if (a.kind === 'app-update') {
    return html`<${Button} disabled=${busy} onClick=${() => call('appupdate_install')}>${a.label}<//>`;
  }
  return null;
}

function Prompt({ prompt, rows, busy, rosterBusy, go }) {
  return html`<article class=${cls('hm-prompt', prompt.tone)}>
    ${prompt.tone === 'caution' && html`<span class="hm-mark" aria-hidden="true">!</span>`}
    <div class="hm-prompt-main"><p>${prompt.text}</p>
      ${prompt.id === 'choose-roster' && html`<${RosterChoices} rows=${rows}/>`}</div>
    ${prompt.action && prompt.action.kind !== 'choose-roster' && html`<div class="hm-prompt-act">
      <${PromptAction} prompt=${prompt} rows=${rows} busy=${busy} rosterBusy=${rosterBusy} go=${go}/></div>`}
  </article>`;
}

function Step({ step, rows, busy, rosterBusy, go, onSkip }) {
  return html`<article class="hm-step">
    <div class="hm-step-main">
      <strong>${step.label}</strong>
      <span>${step.text}</span>
      ${step.id === 'choose-roster' && html`<${RosterChoices} rows=${rows}/>`}
    </div>
    <div class="hm-step-act">
      ${step.action && step.action.kind === 'find-game' && html`<${Button} kind="primary" disabled=${busy}
        onClick=${findGame}>Find game...<//>`}
      ${step.action && step.action.kind === 'choose-roster' && !rows.length && html`<${Button}
        onClick=${() => go('setup')}>Open Settings<//>`}
      <button type="button" class="btn ghost small hm-notnow" title="Hide this step from Home"
        onClick=${() => onSkip(step.id)}>Not now</button>
    </div>
  </article>`;
}

// No game yet: where it goes. Both folders sit beside the app's exe.
function NewHere({ busy, onSkip }) {
  return html`<section class="hm-shelf hm-new" data-pad-group="home-steps">
    <h2 class="hm-shelf-title">New here? Two folders, then you play</h2>
    <ol class="hm-two">
      <li><b aria-hidden="true">1</b><span>Put the unpacked game in the folder <code>game</code>.</span></li>
      <li><b aria-hidden="true">2</b><span>Put the update in the folder <code>game-UPDATE</code>.</span></li>
    </ol>
    <p class="hm-newnote">Both sit next to OvertimeNHL24.exe.</p>
    <div class="hm-newacts">
      <${Button} onClick=${() => call('open_path', 'app')}>Open that folder<//>
      <${Button} disabled=${busy} onClick=${findGame}>Find game...<//>
      <button type="button" class="btn ghost hm-notnow" title="Hide this from Home" onClick=${() => onSkip('find-game')}>Not now</button>
    </div>
  </section>`;
}

export default function Home({ go }) {
  const app = useSlice('app') || {};
  const save = useSlice('save') || {};
  const rosters = useSlice('rosters') || {};
  const setup = useSlice('setup') || {};
  const patch = useSlice('patch') || {};
  const rosterupdate = useSlice('rosterupdate') || {};
  const appupdate = useSlice('appupdate') || {};
  const [skipped, setSkipped] = useState(loadSkip);
  const facts = { app, save, rosters, setup, patch, rosterupdate, appupdate };
  const rows = rosters.rows || [];
  const play = app.play || {};
  const prompts = homePrompts(facts);
  const steps = firstSteps(facts, skipped);
  const newHere = !app.build && !skipped.includes('find-game');
  // The New here card covers finding the game; a step of its own or a second line about it is not drawn.
  const shownSteps = newHere ? [] : steps.filter((s) => s.id !== 'find-game');
  const stepIds = new Set(shownSteps.map((s) => s.id));
  const shownPrompts = prompts.filter((p) => !((p.id === 'no-build' && newHere)
    || ((p.id === 'choose-roster' || p.id === 'no-roster') && stepIds.has('choose-roster'))));
  const busy = !!(setup && (setup.busy || setup.running));
  const rosterBusy = !!rosterupdate.busy;
  const edits = Number(save.edits_count) || 0;
  const roster = save.roster || null;
  const build = app.build || null;
  const sub = play.running ? 'Close NHL 24, then start it again.'
    : !build ? 'Add the game first.'
      : !play.can ? (play.why || 'Check the build and roster in Settings.')
        : [build.name || build.label, roster && roster.name].filter(Boolean).join(' · ');
  const part = typeof play.progress === 'number' ? Math.max(0, Math.min(1, play.progress)) : null;
  const copies = (setup.franchise && setup.franchise.rows) || [];
  const glanceCopies = copies.length === 0 ? 'None yet' : `${copies.length} saved`;

  const skipStep = (id) => {
    const next = skipped.includes(id) ? skipped : [...skipped, id];
    setSkipped(next);
    saveSkip(next);
  };

  const wide = !!(build && (build.id === 'hajdeo-vram' || /tallcedar/i.test(`${build.label || ''} ${build.name || ''}`)));
  return html`<div class="hm" data-pad-group="home" data-pad-list="home">
    <div class="hm-grid">
      <div class="hm-col hm-left">
        <section class="hm-hero" data-pad-group="home-hero">
          <button type="button" class=${cls('hm-play', play.can && 'ready', part !== null && 'getting')}
              data-pad-play disabled=${!play.can} title=${play.why || 'Start NHL 24'} onClick=${() => call('setup_play')}>
            ${part !== null && html`<span class="hm-fill" style=${{ width: `${part * 100}%` }}></span>`}
            <span class="hm-big">${play.text || 'Play NHL 24'}</span>
            <small>${sub}</small>
          </button>
        </section>

        ${newHere && html`<${NewHere} busy=${busy} onSkip=${skipStep}/>`}

        ${shownPrompts.length > 0 && html`<section class="hm-shelf hm-worth" data-pad-group="home-prompts">
          <h2 class="hm-shelf-title">Worth doing now</h2>
          <div class="hm-prompts" data-pad-list="prompts">
            ${shownPrompts.map((p) => html`<${Prompt} key=${p.id} prompt=${p} rows=${rows} busy=${busy}
              rosterBusy=${rosterBusy} go=${go}/>`)}
          </div>
        </section>`}

        ${shownSteps.length > 0 && html`<section class="hm-shelf hm-start" data-pad-group="home-steps">
          <h2 class="hm-shelf-title">Start here</h2>
          <div class="hm-steps" data-pad-list="steps">
            ${shownSteps.map((s) => html`<${Step} key=${s.id} step=${s} rows=${rows} busy=${busy} rosterBusy=${rosterBusy}
              go=${go} onSkip=${skipStep}/>`)}
          </div>
        </section>`}
      </div>

      <aside class="hm-col hm-right" data-pad-group="home-glance">
        <section class="hm-shelf hm-beside">
          <h2 class="hm-shelf-title">Beside Play</h2>
          <button type="button" class="r plain hm-pick" title="Change which build is in use"
              onClick=${() => go('setup')}>
            <span>Build</span><b class="v">${build ? (build.label || build.name || build.id) : 'No game yet'}</b>
          </button>
          <button type="button" class="r plain hm-pick" title="Change which roster is open"
              onClick=${() => go('setup')}>
            <span>Roster</span><b class="v">${roster ? (roster.name || roster.id) : 'No roster yet'}</b>
          </button>
          <div class="r plain"><span>Memory</span><b class="v">${setup.ram || 'Not known yet'}</b></div>
          <div class="r plain"><span>App version</span><b class="v">${appupdate.version || 'Not known yet'}</b></div>
        </section>
        <div class="hm-brand" aria-hidden="true">
          <img class="hm-art" src=${wide ? 'brand/tallcedar-wide.png' : 'brand/puck.png'} alt=""/>
        </div>
      </aside>
      <details class="fold hm-all">
        <summary class="fold-head"><span>Everything else</span><span class="hm-all-aside">Every page</span></summary>
        <div class="hm-menu" data-pad-list="menu">
          ${MENU.map((g) => html`<div class="hm-group" key=${g.label}>
            <h3>${g.label}</h3>
            <div class="hm-items">
              ${g.rows.map((r) => html`<button type="button" key=${`${r.type}-${r.id}`} class="hm-item"
                  title=${r.hint} onClick=${() => goMenu(r, go)}>
                <b>${r.label}</b>
              </button>`)}
            </div>
          </div>`)}
        </div>
        <div class="r plain hm-copies"><span>Franchise copies</span><b class="v">${glanceCopies}</b></div>
      </details>
    </div>
  </div>`;
}
