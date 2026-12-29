// Mods. Changes the game files in the shared game folder from the user's local .cimspkg.
// Left: 1 Mod package, 2 Game. Right: 3 Changes. Slices: `mods` (mods_ctl.py). Non-team: no rail or Save bar.
import { html, cls, useState, useRef } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { PutBack } from '../putback.js';
import { Card, Button, Checkbox, Field, PathText, Tag, ProgressBar, TextField } from '../ui.js';

export const tip = 'Mods changes the game files in your game folder. Pick a .cimspkg mod package from your PC, scan it, tick what you want and check your game.';

const STATUS = {
  stock: { tone: 'good', text: 'Your game matches the stock version this mod needs. Ready to install.' },
  installed: { tone: 'good', text: 'Installed by Overtime. Suite synced to the current game files.' },
  partial: { tone: 'caution', text: 'A previous install did not finish. Revert it first.' },
  conflict: { tone: 'caution', text: 'Some game files are not the originals this mod needs; they are listed below. ' },
  blocked: { tone: 'bad', text: 'This mod cannot be installed on this game folder right now.' },
  outdated: { tone: 'caution', text: 'A different version of this mod was installed by Overtime. Revert it first.' },
  'no-package': { tone: '', text: 'Choose a .cimspkg mod package from your PC.' },
  unknown: { tone: '', text: 'Press Check game to see whether this mod can be installed.' },
};

function sizeText(n) {
  if (!n) return '0 B';
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let v = n, i = 0;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i += 1; }
  return `${v >= 100 || i === 0 ? Math.round(v) : v.toFixed(1)} ${units[i]}`;
}

function GameCard({ u }) {
  const g = u.game;
  const confirmed = Boolean(u.check_confirmed || u.check_state === 'confirmed');
  const showCheck = confirmed || Boolean(u.can && u.can.check);
  const checkBusy = Boolean(u.busy || u.check_state === 'busy');
  return html`<${Card} n="2" title="Game" className="md-game">
    <div class="card-body md-body">
      <${Field} label="Game folder">
        <${PathText} path=${g.root} unset="No game folder found."/>
      <//>
      <div class="md-chips">
        ${g.region && html`<${Tag}>${g.region}<//>`}
        ${g.version && html`<${Tag}>${g.version}<//>`}
        <${Tag} tone=${g.has_update ? 'good' : 'caution'}>${g.has_update ? (g.update || 'game-UPDATE') : 'no game-UPDATE'}<//>
        ${confirmed && html`<${Tag} tone="good">checked<//>`}
      </div>
      ${g.shared_with && g.shared_with.length > 0 && html`<div class="md-note">Shared game folder used by ${g.shared_with.join(' and ')}.</div>`}
      ${(g.warnings || []).map((w, i) => html`<div key=${i} class="md-note">${w}</div>`)}
      ${g.problem && html`<div class="md-problem" role="alert">${g.problem}</div>`}
      ${(u.notes || []).map((n, i) => html`<div key=${i} class="md-note">${n}</div>`)}
    </div>
    ${showCheck && html`<div class="card-foot md-buttons">
      <${Button} kind=${confirmed || g.problem ? 'ghost' : 'primary'} disabled=${checkBusy || !(u.can && u.can.check)}
        onClick=${() => call('mods_check')}
        title=${confirmed ? 'The package matches this game folder. Check again after the game files or package change.' : 'Reads every game file this package changes and compares it with the stock version'}>${confirmed ? 'Game checked' : 'Check game'}<//>
    </div>`}
  <//>`;
}

// What the package really holds, by type. Python finds it (mods_scan.py); nothing here knows any package.
function Contents({ u }) {
  const s = u.scan;
  const scanning = u.busy && u.run === 'scan';
  if (!s.ready) {
    return html`<div class="md-item">
      <div class="md-note">Scan the package to see what is in it and choose what to install. It takes ${s.expected}, only the first time. It changes nothing.</div>
      <div class="md-note">Without a scan, everything in the package is installed, rosters and ratings too.</div>
      <div class="md-buttons">
        <${Button} kind="primary" disabled=${!u.can.scan} onClick=${() => call('mods_scan')}
          title="Compares the package with your original game files and lists what it changes, by type">${scanning ? 'Scanning…' : 'Scan package'}<//>
        ${scanning && html`<${Button} disabled=${!u.can.cancel} onClick=${() => call('mods_cancel')}>Cancel<//>`}
      </div>
    </div>`;
  }
  return html`<div class="md-item">
    <div class="field-label">${s.installed ? 'Installed from this package' : 'Install from this package'}</div>
    <div class="md-types">${s.types.map((t) => html`<div key=${t.id} class="md-type">
      <${Checkbox} on=${t.on} disabled=${u.busy || s.installed || Boolean(t.locked)} onChange=${(on) => call('mods_choose', t.id, on)}
        title=${t.locked ? `This cannot be left out: ${t.locked}` : undefined}>${t.label}<//>
      <span class="md-count">${t.text}</span>
      ${t.locked && html`<div class="md-note">Cannot be left out: ${t.locked}.</div>`}
    </div>`)}</div>
    ${s.problem && html`<div class="md-problem" role="alert">${s.problem}</div>`}
    ${!s.installed && s.types.some((t) => t.id === 'portraits' && t.on) && html`<div class="md-type md-even">
      <${Checkbox} on=${Boolean(u.even_portraits)} disabled=${u.busy} onChange=${(on) => call('mods_even_portraits', on)}
        title="Shrinks oversized portraits so the top of the head sits lower. Portraits cut off at the top stay as they are.">Even out player portraits<//>
    </div>`}
    ${!s.types.length && html`<div class="md-note">Nothing in this package was recognised, so it can only be installed whole.</div>`}
    <div class="md-note">What you leave unticked stays as in the original game. To change it later, revert and install again.</div>
    ${(u.can.scan || scanning) && html`<div class="md-buttons">
      <${Button} small kind="link" disabled=${!u.can.scan} onClick=${() => call('mods_scan')}
        title="Reads the package again and forgets the remembered list">${scanning ? 'Scanning…' : 'Scan again'}<//>
    </div>`}
  </div>`;
}

function PackageCard({ u, typing, setTyping, typed, setTyped, typedRef, changeTyped }) {
  const p = u.package;
  const it = u.item;
  const choose = () => call('mods_pick').then((r) => { if (r && r.type) { typedRef.current = ''; setTyped(''); setTyping(true); } });
  const usePath = () => { const v = typedRef.current.trim(); if (v) call('mods_import', v); };
  const close = () => { typedRef.current = ''; setTyped(''); setTyping(false); };
  return html`<${Card} n="1" title="Mod package" className="md-package">
    <div class="card-body md-body">
      <${Field} label="Package file">
        ${p.path
          ? html`<div class="field path" title=${p.path}><span class="tail">${p.path.split(/[\\/]/).pop()}</span></div>`
          : html`<div class="field path unset">No mod package picked yet.</div>`}
      <//>
      <div class="md-buttons">
        <${Button} kind="primary" disabled=${!u.can.pick} onClick=${choose}
          title="Pick the .cimspkg file you downloaded from your own files">Choose a mod package…<//>
      </div>
      ${typing && html`<div class="md-typed">
        <${TextField} value=${typed} placeholder="Full path to the .cimspkg file" onChange=${changeTyped} onEnter=${usePath}
          ariaLabel="Full path to the .cimspkg file"/>
        <${Button} small disabled=${!u.can.pick || !typed.trim()} onClick=${usePath}>Use this package<//>
        <${Button} small onClick=${close}>Close<//>
      </div>`}
      ${p.name && html`<dl class="md-facts">
        <div><dt>Name</dt><dd>${p.name}</dd></div>
        <div><dt>Version</dt><dd>${p.version}</dd></div>
        <div><dt>Files</dt><dd>${p.file_count}</dd></div>
        <div><dt>Size</dt><dd>${sizeText(p.size)}</dd></div>
        ${p.requires && html`<div><dt>Needs</dt><dd>${p.requires}</dd></div>`}
      </dl>`}
      ${p.problem && html`<div class="md-problem" role="alert">${p.problem}</div>`}
      <div class="md-item">
        <div class="md-item-head">
          <b>${it.name || 'Mod package'}</b>
          ${it.version && html`<${Tag}>${it.version}<//>`}
          <${Tag} tone=${(STATUS[it.status] || STATUS.unknown).tone}>${it.status}<//>
        </div>
      </div>
      ${p.name && html`<${Contents} u=${u}/>`}
    </div>
  <//>`;
}

function ChangesCard({ u }) {
  const c = u.changes;
  const st = STATUS[u.item.status] || STATUS.unknown;
  const backup = u.backup;
  const showRevert = Boolean(u.can.revert || backup.dir || backup.status);
  return html`<${Card} n="3" title="Changes" grow className="md-changes">
    <div class="card-body md-body">
      <div class=${cls('md-status', st.tone)} role="status">${st.text}${u.item.status === 'conflict' ? c.hint : ''}</div>
      ${u.check_confirmed && html`<div class="md-note" role="status">Suite synced to the current game files.</div>`}
      ${u.busy && html`<${ProgressBar} active=${true} indeterminate=${true} label="Mods step running"/>`}
      ${c.own && html`<div class="md-note">Overtime takes its own edits off first: ${c.own}.</div>`}
      <dl class="md-facts">
        <div><dt>Files</dt><dd>${c.files} (${c.game_files} in game, ${c.update_files} in game-UPDATE)</dd></div>
        <div><dt>Actions</dt><dd>${c.patch} patch, ${c.add} add</dd></div>
        <div><dt>Growth</dt><dd>${c.need_game_text} needed on the game drive</dd></div>
        <div><dt>Backup</dt><dd>${c.need_backup_text} needed on the backup drive</dd></div>
      </dl>
      <div class="md-disk">
        <div>About ${c.need_game_text} on the game drive and ${c.need_backup_text} on the backup drive.</div>
        <div>Free space: ${(c.game_free / (1 << 30)).toFixed(1)} GB on the game drive and ${(c.backup_free / (1 << 30)).toFixed(1)} GB on the backup drive.</div>
        ${c.same_volume && html`<div>Both are on the same drive: about ${c.need_total_text} is needed in all.</div>`}
      </div>
      ${(c.problems || []).slice(0, 15).map((pr, i) => html`<div key=${i} class="md-problem"><b>${pr.path}</b>: ${pr.state}</div>`)}
      ${backup.problem && html`<div class="md-problem" role="alert">${backup.problem}</div>`}
      ${backup.dir && html`<div class="md-note">Last backup: ${backup.dir}${backup.when ? ` (${backup.when})` : ''}${backup.status ? ` · ${backup.status}` : ''}</div>`}
    </div>
    <div class="card-foot md-buttons">
      <${Button} kind="primary" disabled=${!u.can.apply} onClick=${() => call('mods_apply')}
        title="Backs up the original game bytes first, then installs this mod">${u.scan.ready && !u.scan.all ? 'Install ticked' : 'Install mod'}<//>
      ${showRevert && html`<${Button} kind="gold-line" disabled=${!u.can.revert} onClick=${() => call('mods_revert')}
        title="Puts the stock game files back from Overtime's backup">Revert to stock<//>`}
      <${Button} disabled=${!u.can.cancel} onClick=${() => call('mods_cancel')}>Cancel<//>
      ${backup.dir && html`<${Button} small kind="link" onClick=${() => call('mods_open_backup')}>Open backup folder<//>`}
    </div>
  <//>`;
}

export default function Mods({ active, go }) {
  const u = useSlice('mods');
  const [typing, setTyping] = useState(false);
  const [typed, setTyped] = useState('');
  const typedRef = useRef('');
  const changeTyped = (t) => { typedRef.current = t; setTyped(t); };
  if (!u) return null;
  return html`<div class="columns md">
    <div class="col">
      <${PackageCard} u=${u} typing=${typing} setTyping=${setTyping} typed=${typed} setTyped=${setTyped}
        typedRef=${typedRef} changeTyped=${changeTyped}/>
      <${GameCard} u=${u}/>
    </div>
    <div class="col">
      <${PutBack}/>
      <${ChangesCard} u=${u}/>
    </div>
  </div>`;
}
