// Mods. Changes the game files in the shared game folder from the user's local Centre Ice .cimspkg.
// Left: 1 Mod package, 2 Game. Right: 3 Changes. Slices: `mods` (mods_ctl.py). Non-team: no rail or Save bar.
import { html, cls, useState, useRef } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { Card, Button, Field, PathText, Why, Empty, Tag, ProgressBar, TextField } from '../ui.js';

export const tip = 'Mods changes the game files in your game folder. Pick a Centre Ice mod package from your PC and check your game first.';

const STATUS = {
  stock: { tone: 'good', text: 'Your game matches the stock version this mod needs. Ready to install.' },
  installed: { tone: 'good', text: 'Installed by Overtime. Suite synced to the current game files.' },
  partial: { tone: 'caution', text: 'A previous install did not finish. Revert it first.' },
  conflict: { tone: 'caution', text: 'Some files differ from the stock game files this mod needs. Press Check game to see them.' },
  blocked: { tone: 'bad', text: 'This mod cannot be installed on this game folder right now.' },
  outdated: { tone: 'caution', text: 'A different version of this mod was installed by Overtime. Revert it first.' },
  'no-package': { tone: '', text: 'Choose a Centre Ice mod package from your PC.' },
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

function PackageCard({ u, typing, setTyping, typed, setTyped, typedRef, changeTyped }) {
  const p = u.package;
  const it = u.item;
  const choose = () => call('mods_pick').then((r) => { if (r && r.type) { typedRef.current = ''; setTyped(''); setTyping(true); } });
  const usePath = () => { const v = typedRef.current.trim(); if (v) call('mods_import', v); };
  const close = () => { typedRef.current = ''; setTyped(''); setTyping(false); };
  return html`<${Card} n="1" title="Mod package" className="md-package">
    <div class="card-body md-body">
      <${Field} label="Package file">
        <${PathText} path=${p.path} unset="No mod package picked yet."/>
      <//>
      <div class="md-buttons">
        <${Button} kind="primary" disabled=${!u.can.pick} onClick=${choose}
          title="Pick the .cimspkg file you downloaded from your own files">Choose mod package…<//>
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
          <b>${it.name || 'Centre Ice mod'}</b>
          ${it.version && html`<${Tag}>${it.version}<//>`}
          <${Tag} tone=${(STATUS[it.status] || STATUS.unknown).tone}>${it.status}<//>
        </div>
        <div class="field-label">Included in this package — cannot be selected separately</div>
        <ul class="md-features">${(it.features || []).map((f) => html`<li key=${f.id}>${f.text}</li>`)}</ul>
        <div class="md-note">Nothing in this package can be chosen separately.</div>
        <div class="md-note">This package changes game data (rosters, lines, captains, goalie masks and gear).</div>
        <div class="md-note">Scorebug and other tools are in the Suite tab and need no mod package.</div>
        <div class="md-note">Scorebug style movies are included with Overtime; no CenterIceModdingSuite.exe is needed. An optional style folder, Centre Ice suite files or the game's own files can override them.</div>
      </div>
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
      <div class=${cls('md-status', st.tone)} role="status">${st.text}</div>
      ${u.check_confirmed && html`<div class="md-note" role="status">Suite synced to the current game files.</div>`}
      ${u.busy && html`<${ProgressBar} active=${true} indeterminate=${true} label="Mods step running"/>`}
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
        <div class="md-note">Centre Ice's own installer needs ${c.centre_ice_reference.toLocaleString('en')} bytes; Overtime checks its own headroom.</div>
      </div>
      ${(c.problems || []).slice(0, 15).map((pr, i) => html`<div key=${i} class="md-problem"><b>${pr.path}</b>: ${pr.state}</div>`)}
      ${backup.problem && html`<div class="md-problem" role="alert">${backup.problem}</div>`}
      ${backup.dir && html`<div class="md-note">Last backup: ${backup.dir}${backup.when ? ` (${backup.when})` : ''}${backup.status ? ` · ${backup.status}` : ''}</div>`}
    </div>
    <div class="card-foot md-buttons">
      <${Button} kind="primary" disabled=${!u.can.apply} onClick=${() => call('mods_apply')}
        title="Backs up the original game bytes first, then installs this mod">Install mod<//>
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
      <${ChangesCard} u=${u}/>
    </div>
  </div>`;
}
