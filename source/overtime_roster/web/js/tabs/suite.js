// Suite: the Centre Ice Modding Suite formats reimplemented for your own NHL 24 game folder.
// Top: sub-navigation (pages from the `suite` slice) and the shared status strip. Pages: Game + Settings (this file),
// Textures, Jerseys, Scorebug, Teams & DB, Tuner, Mods & restore, Package (each its own module and slice). Non-team: no rail or Save bar.
// Slices: `suite` (suite_ctl.py) plus one slice per page. No network; local files only.
import { html, cls, useState, useRef, useEffect } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { Card, Button, Tag, Why, Empty, PathText, TextField, ProgressBar, Info } from '../ui.js';
import TexturesPage from './suite-textures.js';
import JerseysPage from './suite-jerseys.js';
import CenterIcePage from './suite-centerice.js';
import ScorebugPage from './suite-scorebug.js';
import TeamsPage from './suite-teams.js';
import ModsPage from './suite-mods.js';
import PackagePage from './suite-package.js';

export const tip = 'Suite: textures, jerseys, scorebug, tuner, package builder and game updates.';

const WRITE_PAGES = new Set(['textures', 'centerice', 'scorebug', 'teams', 'mods']);

// The bar's three headings, every page one press. A page no heading names goes under Manage, so none can drop out.
const GROUPS = [['Create', ['textures', 'jerseys', 'centerice', 'scorebug', 'teams']], ['Gameplay', ['tuner']],
  ['Manage', ['game', 'settings', 'mods', 'package']]];
const grouped = (pages) => {
  const named = GROUPS.flatMap(([, ids]) => ids);
  return GROUPS.map(([label, ids]) => ({ label, pages: [
    ...ids.map((id) => pages.find((p) => p.id === id)).filter(Boolean),
    ...(label === 'Manage' ? pages.filter((p) => !named.includes(p.id)) : [])] })).filter((g) => g.pages.length);
};

let pageNow = 'game';
let pagesNow = [];
// Right stick left/right steps through the Suite pages in the order the bar shows them.
export const subStep = (d) => {
  const ids = pagesNow.map((p) => p.id);
  if (ids.length < 2) return;
  const at = Math.max(0, ids.indexOf(pageNow));
  const next = ids[(at + d + ids.length) % ids.length];
  if (next && next !== pageNow) call('suite_page', next);
};

// The Tuner's page is loaded when it is first opened, and an error in it stays in its own place.
class Alone extends window.React.Component {
  constructor(props) { super(props); this.state = { error: null }; }
  static getDerivedStateFromError(error) { return { error }; }
  componentDidCatch(error) { console.error('tuner:', error); }
  render() { return this.state.error ? html`<${Why} text="The Tuner page stopped. The rest of Overtime is not affected."/>` : this.props.children; }
}

function TunerPage(props) {
  const [page, setPage] = useState(null);
  useEffect(() => {
    let here = true;
    import('./suite-tuner.js').then((m) => here && setPage({ View: m.default }),
      (error) => { console.error('tuner:', error); if (here) setPage({ error }); });
    return () => { here = false; };
  }, []);
  if (!page) return null;
  if (page.error) return html`<${Why} text="The Tuner page could not be loaded. The rest of Overtime is not affected."/>`;
  return html`<${Alone}><${page.View} ...${props}/><//>`;
}

function GamePage({ u, go }) {
  const g = u.game;
  const upd = u.update || {};
  const src = upd.source || {};
  const updInstalled = Boolean(upd.already_installed || upd.present || g.update_present || upd.state === 'installed');
  const checkState = u.check_state || g.check_state || '';
  const gameChecked = checkState === 'confirmed' || Boolean(g.checked);
  const canRefresh = u.can ? Boolean(u.can.refresh) : !u.busy;
  const canRollback = Boolean(upd.installed || upd.backup || (upd.can && upd.can.rollback));
  const synced = /synced/i.test(u.message || '');
  const [pickKind, setPickKind] = useState('');
  const [pickPath, setPickPath] = useState('');
  const pickPathRef = useRef('');
  const changePickPath = (t) => { pickPathRef.current = t; setPickPath(t); };
  const pickUpdate = (kind) => call('suite_update_pick', kind).then((r) => {
    if (r && r.type) { setPickKind(kind); pickPathRef.current = ''; setPickPath(''); }
  });
  const useTyped = () => { const v = pickPathRef.current.trim(); if (v) call('suite_update_pick', pickKind, v); };
  const closeTyped = () => { pickPathRef.current = ''; setPickPath(''); setPickKind(''); };
  return html`<div class="columns cm" data-pad-group="suite">
    <div class="col" data-pad-group="suite-left" data-pad-list="suite-left">
      <${Card} n="1" title="Game folder">
        <div class="card-body cm-body">
          <${PathText} path=${g.root} unset="No game folder was found. Set the game in Settings first."/>
          <div class="cm-chips">
            ${g.region && html`<${Tag}>${g.region}<//>`}
            ${g.version && html`<${Tag}>${g.version}<//>`}
            <${Tag} tone=${g.has_update ? 'good' : 'caution'}>${g.has_update ? 'update ' + (g.update || '?') : 'no game-UPDATE'}<//>
            <${Tag} tone=${g.patch_layer ? 'good' : ''}>${g.patch_layer ? 'Patch layer' : 'no Patch layer'}<//>
            <${Tag} tone=${g.writable ? 'good' : 'caution'}>${g.writable ? 'Writes available' : 'Read only'}<//>
            ${g.mods_installed && html`<${Tag} tone="caution">Mod package installed<//>`}
            ${synced && html`<${Tag} tone="good">Suite synced<//>`}
          </div>
          ${(g.mods_installed || g.mods_note) && html`<div class="cm-note" role="status">${g.mods_note || 'A mod package is installed by the Mods tab. Suite changes are layered on top of it and stay synced to the game files.'}</div>`}
          ${synced && html`<div class="cm-note" role="status">Suite synced to the current game files.</div>`}
          ${g.write_problem && html`<${Why} text=${g.write_problem}/>`}
          ${g.read_only_reason && g.read_only_reason !== g.write_problem && html`<div class="cm-note">${g.read_only_reason}</div>`}
          ${(g.shared_with || []).length > 0 && html`<div class="cm-note">Used by: ${g.shared_with.join(', ')}</div>`}
          ${(g.warnings || []).map((w, i) => html`<div key=${i} class="cm-note">${w}</div>`)}
          <div class="cm-note">Overtime keeps its own backups of everything it changes.</div>
        </div>
        <div class="card-foot cm-buttons">
          <${Button} onClick=${() => go('setup')}>Go to Settings<//>
          <${Button} kind=${gameChecked ? 'ghost' : 'primary'} disabled=${u.busy || !canRefresh}
            title=${gameChecked ? 'The game folder is already checked. It is checked again when the game folder or files change.' : 'Reads the game folder again.'}
            onClick=${() => call('suite_refresh')}>${gameChecked ? 'Game checked' : 'Check game'}<//>
        </div>
      <//>

      <${Card} n="2" title="Backups">
        <div class="card-body cm-body">
          <${PathText} path=${u.backups_dir} unset="No backups yet."/>
          <div class="cm-note">${u.undo_count} change(s) can be undone</div>
        </div>
        <div class="card-foot cm-buttons">
          <${Button} disabled=${u.busy} onClick=${() => call('suite_open_folder', 'backups')}>Open backup folder<//>
        </div>
      <//>

      <${Card} n="3" title="Not in this version">
        <div class="card-body cm-body">
          ${(u.notes || []).map((n, i) => html`<div key=${i} class="cm-note">${n}</div>`)}
        </div>
      <//>
    </div>
    <div class="col" data-pad-group="suite-right" data-pad-list="suite-right">
      <${Card} n="4" title="US 1.60 update">
        <div class="card-body cm-body">
          ${updInstalled
            ? html`<div class="cm-status cm-confirm" role="status">US 1.60 already installed in game-UPDATE.</div>
              <div class="cm-chips">
                <${Tag} tone="good">US 1.60 installed<//>
                ${g.update && html`<${Tag}>game-UPDATE ${g.update}<//>`}
                ${upd.installed && html`<${Tag} tone="good">installed by Overtime<//>`}
                ${upd.backup && html`<${Tag} tone="info">backup kept<//>`}
              </div>
              <div class="cm-note">There is nothing to install.</div>
              ${upd.backup && html`<div class="cm-note">Previous game-UPDATE backup: ${upd.backup}</div>`}
              ${upd.problem && html`<div class="cm-problem" role="status">${upd.problem}</div>`}
              ${upd.message && !upd.problem && html`<div class="cm-note" role="status">${upd.message}</div>`}`
            : html`<div class="cm-note">Install the US 1.60 update from your own fake-signed US 1.60 PKG or an extracted game-UPDATE folder.
                Overtime never edits game/ and never downloads the update.</div>
              <${PathText} path=${src.path} unset="No US 1.60 update package or game-UPDATE folder was found. Choose the fake-signed US 1.60 PKG or the extracted game-UPDATE folder."/>
              ${!src.exists && html`<div class="cm-note">Overtime also looks in its updates folder.</div>`}
              ${src.exists && html`<div class="cm-chips">
                <${Tag} tone=${src.kind === 'folder' ? 'info' : 'accent'}>${src.kind === 'folder' ? 'game-UPDATE folder' : 'US 1.60 PKG'}<//>
                ${upd.installed && html`<${Tag} tone="good">installed by Overtime<//>`}
                ${upd.verified && html`<${Tag} tone="good">checked<//>`}
              </div>`}
              <div class="cm-buttons">
                <${Button} small disabled=${upd.can ? !upd.can.pick : u.busy} onClick=${() => pickUpdate('pkg')}>Choose PKG…<//>
                <${Button} small disabled=${upd.can ? !upd.can.pick : u.busy} onClick=${() => pickUpdate('folder')}>Choose game-UPDATE folder…<//>
              </div>
              ${pickKind && html`<div class="cm-typed">
                <${TextField} value=${pickPath} placeholder=${pickKind === 'folder' ? 'Full path to the extracted game-UPDATE folder' : 'Full path to the US 1.60 .pkg'}
                  onChange=${changePickPath} onEnter=${useTyped}
                  ariaLabel=${pickKind === 'folder' ? 'Full path to the extracted game-UPDATE folder' : 'Full path to the US 1.60 pkg'}/>
                <${Button} small disabled=${!pickPath.trim()} onClick=${useTyped}>Use this path<//>
                <${Button} small onClick=${closeTyped}>Close<//>
              </div>`}
              ${upd.info && upd.info.app_ver && html`<div class="cm-note">Package: ${upd.info.title_id || 'CUSA37933'} · ${upd.info.kind || 'patch'} · ${upd.info.app_ver}</div>`}
              ${upd.verify && upd.verify.ok && upd.verify.checked > 0 && html`<div class="cm-note">${upd.verify.checked} file(s) checked against stock US 1.60.</div>`}
              ${upd.backup && html`<div class="cm-note">Previous game-UPDATE backup: ${upd.backup}</div>`}
              ${upd.problem && html`<div class="cm-problem" role="status">${upd.problem}</div>`}
              ${upd.message && !upd.problem && html`<div class="cm-note" role="status">${upd.message}</div>`}`}
        </div>
        ${updInstalled
          ? canRollback && html`<div class="card-foot cm-buttons">
              <${Button} disabled=${upd.can ? !upd.can.rollback : u.busy} onClick=${() => call('suite_update_rollback')}
                title="Puts the previous game-UPDATE folder back, or removes the one Overtime installed">Roll back update<//>
            </div>`
          : html`<div class="card-foot cm-buttons">
              <${Button} disabled=${upd.can ? !upd.can.check : u.busy} onClick=${() => call('suite_update_check')}
                title="Checks the package info or the extracted folder without changing the game">Check update<//>
              <${Button} kind="primary" disabled=${upd.can ? !upd.can.apply : u.busy} onClick=${() => call('suite_update_apply')}
                title="Extracts to a temporary folder, verifies every stock hash, then swaps game-UPDATE into place. The game must be closed and about 6 GB free.">Install update<//>
              ${canRollback && html`<${Button} disabled=${upd.can ? !upd.can.rollback : u.busy} onClick=${() => call('suite_update_rollback')}
                title="Puts the previous game-UPDATE folder back, or removes the one Overtime installed">Roll back update<//>`}
            </div>`}
      <//>

      <${Card} n="5" title="About the Suite" aside=${html`<${Info} title="Centre Ice Mods" text=${u.credit}/>`}>
        <div class="card-body cm-body">
          <div class="cm-note">Built on the formats of Centre Ice Mods.</div>
          <div class="cm-note">Your game stays as you installed it until you apply a change here.</div>
          <div class="cm-buttons">
            <${Button} onClick=${() => go('setup')}>Open Settings<//>
          </div>
        </div>
      <//>
    </div>
  </div>`;
}

function SettingPath({ u, settingKey, label, unset, note, folder }) {
  const [typing, setTyping] = useState(false);
  const [typed, setTyped] = useState('');
  const typedRef = useRef('');
  const changeTyped = (t) => { typedRef.current = t; setTyped(t); };
  const choose = () => call('suite_pick_setting', settingKey).then((r) => {
    if (r && r.type) { typedRef.current = ''; setTyped(''); setTyping(true); }
  });
  const usePath = () => { const v = typedRef.current.trim(); if (v) call('suite_setting', settingKey, v); };
  const closeTyped = () => { typedRef.current = ''; setTyped(''); setTyping(false); };
  return html`<div class="cm-detail">
    <div class="field-label">${label}</div>
    <${PathText} path=${u.settings[settingKey]} unset=${unset}/>
    <div class="cm-buttons">
      <${Button} small disabled=${u.busy} onClick=${choose}>Choose…<//>
      <${Button} small disabled=${u.busy || !u.settings[settingKey]} onClick=${() => call('suite_setting', settingKey, '')}>Clear<//>
    </div>
    ${typing && html`<div class="cm-typed">
      <${TextField} value=${typed} placeholder=${folder ? 'Full path to the folder' : 'Full path to oo2core_9_win64.dll'}
        onChange=${changeTyped} onEnter=${usePath}
        ariaLabel=${folder ? 'Full path to the folder' : 'Full path to oo2core_9_win64.dll'}/>
      <${Button} small disabled=${!typed.trim()} onClick=${usePath}>Use this path<//>
      <${Button} small onClick=${closeTyped}>Close<//>
    </div>`}
    ${settingKey === 'oodle' && u.settings.oodle_problem && html`<${Why} text=${u.settings.oodle_problem}/>`}
    ${note && html`<div class="cm-note">${note}</div>`}
  </div>`;
}

const FOLDER_INFO = [
  { head: 'Style movie folder', items: ["Overtime uses its bundled ESPN+ and NHL on Prime Video style movies by default. A folder or the game's own scoreclock movie can override them. Nothing is downloaded."] },
  { head: 'Suite folder', items: ['It keeps scorebug settings, style movies and your mod list. Backups are in the Suite backups folder and caches in the Suite cache folder.'] },
];

function SettingsPage({ u, go }) {
  return html`<div class="columns cm" data-pad-group="suite">
    <div class="col">
      <${Card} n="1" title="Tools & folders" aside=${html`<${Info} title="Tools & folders" sections=${FOLDER_INFO}/>`}>
        <div class="card-body cm-body">
          <${SettingPath} u=${u} settingKey="oodle" label="Oodle library (optional)"
            unset="Not set — Oodle-compressed game data cannot be read."
            note="Overtime never searches your drives for this file. It is your own copy of oo2core_9_win64.dll."/>
          <${SettingPath} u=${u} settingKey="style_dir" label="Style movie folder (optional override)" folder=${true}
            unset="Automatic: Overtime uses its bundled ESPN+/Prime style movies."
            note="Only needed for a different style movie."/>
        </div>
        <div class="card-foot cm-buttons">
          <${Button} disabled=${u.busy} onClick=${() => call('suite_open_folder', 'suite')}>Open Suite folder<//>
        </div>
      <//>
    </div>
    <div class="col">
      <${Card} n="2" title="About" aside=${html`<${Info} title="Centre Ice Mods" text=${u.credit}/>`}>
        <div class="card-body cm-body">
          <div class="cm-note">Built on the formats of Centre Ice Mods.</div>
          <div class="cm-buttons">
            <${Button} onClick=${() => go('setup')}>Choose the game and build in Settings<//>
          </div>
        </div>
      <//>
    </div>
  </div>`;
}

export default function Suite({ active, go }) {
  const u = useSlice('suite');
  if (!u) return null;
  const page = u.page || 'game';
  const pages = u.pages || [];
  pageNow = page;
  const groups = grouped(pages);
  pagesNow = groups.flatMap((g) => g.pages);
  return html`<div class="cm-suite" data-pad-group="suite-root">
    <nav class="cm-subnav" aria-label="Suite pages" data-pad-group="suite-nav" data-pad-list="suite-nav">
      ${groups.map((g) => html`<div key=${g.label} class="cm-subgroup" role="group" aria-label=${g.label}>
        <h4>${g.label}</h4>
        <div>${g.pages.map((p) => {
          const on = p.id === page;
          return html`<button key=${p.id} type="button" class=${cls('cm-subpage', on && 'on')}
              aria-current=${on ? 'page' : null} onClick=${() => call('suite_page', p.id)}>${p.label}</button>`;
        })}</div>
      </div>`)}
    </nav>
    <div class="cm-strip">
      ${u.busy && html`<span class="cm-busy" role="status"><${ProgressBar} active=${true} indeterminate=${true} label=${u.run || 'Suite step running'}/> ${u.run || 'Working…'}</span>
        <${Button} small disabled=${!u.busy} onClick=${() => call('suite_cancel')}>Cancel<//>`}
      ${u.message && html`<span class="cm-note" role="status">${u.message}</span>`}
      ${WRITE_PAGES.has(page) && u.game && u.game.write_problem && html`<span class="cm-note" role="status">${u.game.write_problem}</span>`}
      ${u.game && (u.game.warnings || []).map((w, i) => html`<span key=${i} class="cm-note">${w}</span>`)}
    </div>
    ${page === 'game' && html`<${GamePage} u=${u} go=${go}/>`}
    ${page === 'settings' && html`<${SettingsPage} u=${u} go=${go}/>`}
    ${page === 'textures' && html`<${TexturesPage} go=${go} active=${active}/>`}
    ${page === 'jerseys' && html`<${JerseysPage} go=${go} active=${active}/>`}
    ${page === 'centerice' && html`<${CenterIcePage} go=${go} active=${active}/>`}
    ${page === 'scorebug' && html`<${ScorebugPage} go=${go} active=${active}/>`}
    ${page === 'teams' && html`<${TeamsPage} go=${go} active=${active}/>`}
    ${page === 'tuner' && html`<${TunerPage} busy=${u.busy} active=${active}/>`}
    ${page === 'mods' && html`<${ModsPage} go=${go} active=${active}/>`}
    ${page === 'package' && html`<${PackagePage} go=${go} active=${active}/>`}
  </div>`;
}
