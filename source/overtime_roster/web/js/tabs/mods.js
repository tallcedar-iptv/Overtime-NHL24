// Mods. Changes the game files in the shared game folder from the user's own .cimspkg, or one downloaded from a link.
// One column: what is installed now (Revert), then one main button at a time (Add from link or a file, Scan, Check game,
// Install) with a tick per kind of content, and everything else in Details and Tools. A package that brings a scorebug or
// tuner values asks first which ones to keep. Slices: `mods` (mods_ctl.py), `mods_download`. Non-team: no rail or Save bar.
import { html, cls, useState, useEffect, useRef } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { PutBack } from '../putback.js';
import { Button, Checkbox, Fold, InfoRow, Modal, PathText, ProgressBar, Segmented, Tag, TextField } from '../ui.js';
import { useRegisterBar, useRegisterMore } from '../pagemore.js';

export const tip = 'Add a mod package, tick what to install and press Install. A backup is made.';

const STATUS = {
  stock: { tone: 'good', text: 'Your game matches the stock version this mod needs. Ready to install.' },
  installed: { tone: 'good', text: 'Installed by Overtime. Suite synced to the current game files.' },
  partial: { tone: 'caution', text: 'A previous install did not finish. Revert it first.' },
  conflict: { tone: 'caution', text: 'Some game files are not the originals this mod needs.' },
  blocked: { tone: 'bad', text: 'This mod cannot be installed on this game folder right now.' },
  outdated: { tone: 'caution', text: 'A different version of this mod was installed by Overtime. Revert it first.' },
  'no-package': { tone: '', text: 'No mod package is chosen.' },
  unknown: { tone: '', text: 'Press Check game to see whether this mod can be installed.' },
};
// What a file in the way is, in the player's words (the checker's states).
const FILE_STATE = { installed: 'already has the mod', different: 'changed', missing: 'missing' };

function sizeText(n) {
  if (!n) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let v = n, i = 0;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i += 1; }
  return `${v >= 100 || i === 0 ? Math.round(v) : v.toFixed(1)} ${units[i]}`;
}

const checkGame = () => call('mods_check');
const sha64 = (t) => /^[0-9a-f]{64}$/.test(t);
const typeArt = (t) => html`<span class="md-typeinfo" title=${`${t.pictures} picture${t.pictures === 1 ? '' : 's'}`}><span class="md-count">${t.text}</span></span>`;

const Card = ({ title, aside, children, className }) => html`<section class=${cls('card', className)}>
  <header class="card-head"><span class="title">${title}</span>${aside && html`<span class="aside">${aside}</span>`}</header>
  <div class="card-body md-body">${children}</div></section>`;

const Main = ({ children, ...rest }) => html`<${Button} kind="primary" big className="md-main" ...${rest}>${children}<//>`;
const Second = ({ children, ...rest }) => html`<${Button} className="md-main md-second" ...${rest}>${children}<//>`;

// The kinds of content the package holds, a tick for each; after the install, what it changed.
function Types({ u }) {
  const s = u.scan;
  return html`<div class="md-types">${s.types.map((t) => html`<div key=${t.id} class="md-type">
      <${Checkbox} on=${t.on} disabled=${u.busy || s.installed || Boolean(t.locked)} onChange=${(on) => call('mods_choose', t.id, on)}
        title=${t.locked ? `This cannot be left out: ${t.locked}` : undefined}>${t.label}<//>
      ${typeArt(t)}
      ${t.locked && html`<div class="md-note">Cannot be left out: ${t.locked}.</div>`}
    </div>`)}</div>`;
}

// The link window: the packages Overtime knows are one press, anything else is typed. A SHA-256 is optional.
function LinkWindow({ packages, onClose }) {
  const [url, setUrl] = useState('');
  const [sha, setSha] = useState('');
  const go = (link, code) => { onClose(); call('mods_download_start', link, code || ''); };
  return html`<${Modal} title="Add from a link" wide onClose=${onClose} buttons=${html`
      <${Button} onClick=${onClose}>Cancel<//>
      <${Button} kind="primary" disabled=${!url.trim()} onClick=${() => go(url.trim(), sha.trim())}>Download<//>`}>
    <div class="tab-mods md-link">
      ${(packages || []).map((p) => html`<${Button} key=${p.url} kind="primary" className="md-main" onClick=${() => go(p.url, '')}
        title=${p.url}>${p.name} ${p.version} (${sizeText(p.size)})<//>
        ${p.notes && html`<div class="md-note">${p.notes}</div>`}`)}
      <span class="field-label">Another link</span>
      <${TextField} value=${url} delay=${0} placeholder="https://... .cimspkg" ariaLabel="Link to a mod package" onChange=${setUrl}/>
      <span class="field-label">Its SHA-256, if the author gave one</span>
      <${TextField} value=${sha} delay=${0} placeholder="SHA-256" ariaLabel="SHA-256 of the package" onChange=${setSha}/>
    </div>
  <//>`;
}

const gb = (n) => (n ? `${(n / (1 << 30)).toFixed(2)} GB` : '');

function DownloadCard({ d, onUse }) {
  const [given, setGiven] = useState('');
  const running = d.status === 'checking' || d.status === 'downloading';
  const share = d.total ? Math.min(1, d.done / d.total) : 0;
  const unverified = d.status === 'done' && d.verified === 'not verified';
  const typed = given.trim().toLowerCase();
  return html`<${Card} title=${d.name.replace(/\.cimspkg$/i, '')} aside=${unverified ? 'Not verified' : 'From your link'}>
      ${d.status !== 'done' && html`<${ProgressBar} value=${share} active=${running} indeterminate=${d.status === 'checking' && !d.done} label="Downloading"/>
        <div class="md-note" role="status">${d.status === 'checking' ? 'Checking…' : d.status === 'paused' ? 'Paused' : d.status === 'error' ? 'Stopped' : 'Downloading'}: ${d.total ? `${Math.round(share * 100)}%, ${gb(d.done)} of ${gb(d.total)}` : gb(d.done)}.</div>`}
      ${d.message && html`<div class="md-problem" role="alert">${d.message}</div>`}
      ${d.status === 'done' && !unverified && html`<div class="md-note" role="status">Checked: the file is what it should be.</div>`}
      ${unverified && html`<div class="md-warn" role="status">Not verified. Install it only if you trust where it came from.</div>
        <span class="field-label">SHA-256 of your file</span>
        <code class="md-sha">${d.sha256 || 'Working it out…'}</code>
        <span class="md-note">Have the author's SHA-256? Paste it to compare.</span>
        <${TextField} value=${given} delay=${0} placeholder="SHA-256" ariaLabel="The author's SHA-256" onChange=${setGiven}/>
        ${typed && d.sha256 && html`<div class=${sha64(typed) && typed === d.sha256 ? 'md-note' : 'md-problem'} role="status">${typed === d.sha256 ? 'They match.' : 'They do not match. Do not install this file.'}</div>`}`}
    <//>
    ${running && html`<${Main} onClick=${() => call('mods_download_pause')}>Pause<//>`}
    ${(d.status === 'paused' || d.status === 'error') && html`<${Main} onClick=${() => call('mods_download_resume')}>Resume<//>`}
    ${d.status === 'done' && html`<${Main} disabled=${Boolean(typed) && typed !== d.sha256} onClick=${onUse}>Use this package<//>`}
    <${Second} onClick=${() => call('mods_download_cancel')}>${d.status === 'done' ? 'Choose another' : 'Cancel'}<//>`;
}

// Which values to keep, before the install, when the package brings its own scorebug or tuner values.
function KeepWindow({ brings, onClose }) {
  const [pick, setPick] = useState({ scorebug: 'keep', tuner: 'keep' });
  const options = [{ value: 'keep', label: 'Keep mine' }, { value: 'mod', label: "Use the mod's" }];
  const row = (key, label) => html`<span class="field-label">${label}</span>
    <${Segmented} options=${options} value=${pick[key]} onChange=${(v) => setPick((p) => ({ ...p, [key]: v }))}/>`;
  const go = () => { onClose(); call('mods_apply', { ...(brings.scorebug ? { scorebug: pick.scorebug } : {}), ...(brings.tuner ? { tuner: pick.tuner } : {}) }); };
  return html`<${Modal} title="Which values do you want to keep?" wide onClose=${onClose} buttons=${html`
      <${Button} onClick=${onClose}>Cancel<//><${Button} kind="primary" onClick=${go}>Install<//>`}>
    <div class="tab-mods md-keep">
      <p>This mod brings its own ${[brings.scorebug && 'scorebug', brings.tuner && 'tuner values'].filter(Boolean).join(' and ')}.</p>
      ${brings.scorebug && row('scorebug', 'Scorebug')}
      ${brings.tuner && row('tuner', 'Tuner')}
    </div>
  <//>`;
}

// Why the package cannot go in, with the files in the way in a closed list.
function Trouble({ u }) {
  const c = u.changes, status = u.item.status;
  if (!c.conflict && !['partial', 'blocked', 'outdated'].includes(status)) return null;
  const st = STATUS[status] || STATUS.unknown;
  return html`<div class=${cls('md-status', st.tone)} role="status">${c.conflict || st.text}
    ${(c.problems || []).length > 0 && html`<details class="md-files">
      <summary>Show files (${c.problems.length})</summary>
      ${c.problems.map((pr, i) => html`<div key=${i} class="md-file"><span>${pr.path}</span><span>${FILE_STATE[pr.state] || pr.state}</span></div>`)}
    </details>`}
  </div>`;
}

// Everything about the package and the game folder that the page does not need to show at a glance.
function Facts({ u }) {
  const p = u.package, g = u.game, c = u.changes, backup = u.backup;
  const confirmed = Boolean(u.check_confirmed || u.check_state === 'confirmed');
  const st = STATUS[u.item.status] || STATUS.unknown;
  return html`<${Fold} label="Details" className="md-fold">
    <div class=${cls('md-status', st.tone)} role="status">${c.conflict || st.text}</div>
    ${p.name && html`<${InfoRow} label="Package" value=${`${p.name} ${p.version}`}/>
      <${InfoRow} label="Files" value=${p.file_count}/><${InfoRow} label="Size" value=${sizeText(p.size)}/>
      ${p.requires && html`<${InfoRow} label="Needs" value=${p.requires}/>`}`}
    ${p.path && html`<div class="field path" title=${p.path}><span class="tail">${p.path.split(/[\\/]/).pop()}</span></div>`}
    <span class="field-label">Game folder</span>
    <${PathText} path=${g.root} unset="No game folder found."/>
    <div class="md-chips">
      ${g.region && html`<${Tag}>${g.region}<//>`}
      ${g.version && html`<${Tag}>${g.version}<//>`}
      <${Tag} tone=${g.has_update ? 'good' : 'caution'}>${g.has_update ? (g.update || 'game-UPDATE') : 'no game-UPDATE'}<//>
      ${confirmed && html`<${Tag} tone="good">checked<//>`}
    </div>
    ${g.shared_with && g.shared_with.length > 0 && html`<div class="md-note">Shared game folder used by ${g.shared_with.join(' and ')}.</div>`}
    ${(g.warnings || []).map((w, i) => html`<div key=${i} class="md-note">${w}</div>`)}
    ${(u.notes || []).map((n, i) => html`<div key=${i} class="md-note">${n}</div>`)}
    ${p.name && html`<div class="md-note">Changes: ${c.files} files (${c.game_files} in game, ${c.update_files} in game-UPDATE), ${c.patch} patch, ${c.add} add.
        About ${c.need_game_text} on the game drive and ${c.need_backup_text} on the backup drive; free ${(c.game_free / (1 << 30)).toFixed(1)} GB and ${(c.backup_free / (1 << 30)).toFixed(1)} GB.
        ${c.same_volume && ` Both are on the same drive: about ${c.need_total_text} is needed in all.`}</div>`}
    ${c.own && html`<div class="md-note">Overtime takes its own edits off first: ${c.own}.</div>`}
    ${backup.dir && html`<div class="md-note">Last backup: ${backup.dir}${backup.when ? ` (${backup.when})` : ''}${backup.status ? ` · ${backup.status}` : ''}</div>`}
    <div class="md-buttons">
      ${p.name && html`<${Button} small disabled=${u.busy || !(u.can && u.can.check)} onClick=${checkGame}
        title="Reads every game file this package changes and compares it with the stock version">${confirmed ? 'Game checked' : 'Check game'}<//>`}
      ${backup.dir && html`<${Button} small onClick=${() => call('mods_open_backup')}>Open backup folder<//>`}
    </div>
  <//>`;
}

export default function Mods({ active, go }) {
  const u = useSlice('mods');
  const d = useSlice('mods_download');
  const [typing, setTyping] = useState(false);
  const [typed, setTyped] = useState('');
  const [linking, setLinking] = useState(false);
  const [asking, setAsking] = useState(false);
  const typedRef = useRef('');
  const changeTyped = (t) => { typedRef.current = t; setTyped(t); };
  const choose = () => call('mods_pick').then((r) => { if (r && r.type) { typedRef.current = ''; setTyped(''); setTyping(true); } });
  const usePath = () => { const v = typedRef.current.trim(); if (v) call('mods_import', v); };
  const close = () => { typedRef.current = ''; setTyped(''); setTyping(false); };

  const p = (u && u.package) || {};
  const s = (u && u.scan) || { types: [] };
  const scanning = Boolean(u && u.busy && u.run === 'scan');
  const tools = !u ? [] : [
    { id: 'md-scan', label: 'Scan again', disabled: !u.can.scan || !s.ready, run: () => call('mods_scan') },
    { id: 'md-check', label: 'Check game', disabled: !u.can.check, run: checkGame },
    { id: 'md-whole', label: 'Install everything without scanning', disabled: !u.can.apply || s.ready, run: () => call('mods_apply') },
    { id: 'md-backup', label: 'Open backup folder', disabled: !u.backup.dir, run: () => call('mods_open_backup') },
  ];
  useRegisterBar('mods', null);
  useRegisterMore('mods', tools);
  if (!u) return null;

  const downloading = Boolean(d && d.status !== 'idle' && !(d.status === 'done' && d.path && d.path === p.path));
  const chosen = Boolean(p.name && p.path);
  const installedHere = Boolean(s.installed);
  const installed = u.installed;
  const pending = chosen && !installedHere;
  const confirmed = Boolean(u.check_confirmed);
  const brings = u.brings || {};
  const install = () => (brings.scorebug || brings.tuner ? setAsking(true) : call('mods_apply'));
  const cancel = u.can.cancel && u.busy;

  const links = html`<${Main} disabled=${Boolean(u.busy)} onClick=${() => setLinking(true)}>Add from link<//>
    <${Second} disabled=${!u.can.pick} onClick=${choose} title="Choose a mod package (.cimspkg) you already have">Choose a file<//>`;

  return html`<div class="md-page" data-pad-group="mods" data-pad-list="mods">
    <div class="md-center">
      <${PutBack}/>
      ${p.problem && html`<div class="md-problem" role="alert">${p.problem}</div>`}
      ${u.game.problem && html`<div class="md-problem" role="alert">${u.game.problem}</div>`}
      ${u.backup.problem && html`<div class="md-problem" role="alert">${u.backup.problem}</div>`}
      <${Trouble} u=${u}/>
      ${!downloading && html`<${Card} title="Installed now">
        ${installed ? html`<div class="md-inst"><span><b>${installed.name}</b><span>Version ${installed.version}${installed.when ? ` · installed ${installed.when}` : ''}</span></span>
            <${Button} small disabled=${!u.can.revert} onClick=${() => call('mods_revert')} title="Puts the stock game files back from Overtime's backup">Revert<//></div>`
          : html`<div class="md-note">No mod installed. Your game is stock.</div>`}
      <//>`}

      ${downloading ? html`<${DownloadCard} d=${d} onUse=${() => call('mods_download_add')}/>`
        : pending ? html`<${Card} title=${`${p.name} ${p.version} changes`}>
            ${!s.ready && html`<div class="md-note">Scan the package once to choose what to install. It takes ${s.expected} and changes nothing.</div>`}
            ${s.ready && html`<${Types} u=${u}/>`}
            ${s.ready && !s.types.length && html`<div class="md-note">Nothing in this package was recognised, so it can only be installed whole.</div>`}
            ${s.ready && s.types.some((t) => t.id === 'portraits' && t.on) && html`<div class="md-type md-even">
              <${Checkbox} on=${Boolean(u.even_portraits)} disabled=${u.busy} onChange=${(on) => call('mods_even_portraits', on)}
                title="Shrinks oversized portraits so the top of the head sits lower. Portraits cut off at the top stay as they are.">Even out player portraits<//>
            </div>`}
            ${s.problem && html`<div class="md-problem" role="alert">${s.problem}</div>`}
          <//>
          ${u.busy && html`<${ProgressBar} active=${true} indeterminate=${true} label="Mods step running"/>`}
          ${cancel ? html`<${Main} onClick=${() => call('mods_cancel')}>Cancel<//>`
            : !s.ready ? html`<${Main} disabled=${!u.can.scan} onClick=${() => call('mods_scan')}
                title="Compares the package with your original game files and lists what it changes, by type">${scanning ? 'Scanning…' : 'Scan package'}<//>`
            : !u.can.apply && u.can.check && !confirmed ? html`<${Main} disabled=${Boolean(u.busy)} onClick=${checkGame}>Check game<//>`
            : html`<${Main} disabled=${!u.can.apply} onClick=${install} title="Backs up the original game bytes first, then installs this mod">${s.ready && !s.all ? 'Install ticked' : 'Install'}<//>`}
          <${Second} disabled=${!u.can.pick} onClick=${choose}>Choose another<//>`
        : html`${installedHere && s.ready && html`<${Card} title="What it changed"><${Types} u=${u}/><//>`}
          ${u.busy && html`<${ProgressBar} active=${true} indeterminate=${true} label="Mods step running"/>`}
          ${cancel && html`<${Main} onClick=${() => call('mods_cancel')}>Cancel<//>`}
          ${links}`}

      ${typing && html`<div class="md-typed">
        <${TextField} value=${typed} placeholder="Full path to the .cimspkg file" onChange=${changeTyped} onEnter=${usePath} ariaLabel="Full path to the .cimspkg file"/>
        <${Button} small disabled=${!u.can.pick || !typed.trim()} onClick=${usePath}>Use this package<//>
        <${Button} small onClick=${close}>Close<//>
      </div>`}
      <${Facts} u=${u}/>
    </div>
    ${linking && html`<${LinkWindow} packages=${d && d.packages} onClose=${() => setLinking(false)}/>`}
    ${asking && html`<${KeepWindow} brings=${brings} onClose=${() => setAsking(false)}/>`}
  </div>`;
}
