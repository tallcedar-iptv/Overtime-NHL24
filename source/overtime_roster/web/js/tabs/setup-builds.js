// Settings > Game > Game builds: what each emulator build has, what GitHub has newer, update, repair, roll back, versions
// and the once-a-day look. Slice `patch` and calls `patch_*` (app/patch_ctl.py). The release-notes and versions windows
// are drawn by patch.js's Modals, which main.js mounts over every tab.
import { html, cls } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { Button, Empty, Fold, SwitchRow } from '../ui.js';

const NOT_LOOKED = 'Press Check to see what is the newest.';

function BuildRow({ b, s, quiet }) {
  const running = s.run && s.run.id === b.id;
  const state = quiet && b.state === NOT_LOOKED ? '' : b.state;
  return html`<div class=${cls('su-build', b.can_update && 'new')} data-build=${b.id}>
    <div class="su-build-head"><span>${b.name}</span><span class="su-build-v" title=${b.folder}>${b.installed || 'version unknown'}</span></div>
    <div class="su-build-sub">${state}${b.newest && !b.can_update ? ` Newest: ${b.newest}${b.date ? ` (${b.date})` : ''}.` : ''}${
      b.can_update && b.date ? ` Released ${b.date}.` : ''}</div>
    ${(b.can_update || b.broken || running) && html`<div class="su-build-acts">
      ${running && s.run.can_cancel && html`<${Button} small onClick=${() => call('patch_cancel')}>Cancel<//>`}
      ${b.broken && html`<${Button} small kind="primary" disabled=${s.busy} onClick=${() => call('patch_repair', b.id)}>Put the files back<//>`}
      ${b.can_update && !running && html`<${Button} small kind="primary" disabled=${s.busy} onClick=${() => call('patch_update', b.id)}>Update to ${b.newest}<//>`}
    </div>`}
  </div>`;
}

const toolText = (t) => `hilals' roster tool ${t.version} (${t.date})${
  t.newer === true ? ' is newer than the one this app reads saves with. Only to know: the app works without it.'
  : t.newer === false ? ': nothing newer than what this app is built on.' : ' is the newest.'}`;

// what a build offers beyond Update: [{id, label, disabled, title, run}]
function extras(s) {
  const out = [];
  const run = s.run && s.run.id;
  s.builds.forEach((b) => {
    const isRun = run === b.id;
    if (b.notes) out.push({ id: `notes-${b.id}`, label: `What is new in ${b.name}`, disabled: s.busy, run: () => call('patch_notes', b.id) });
    if (b.notes) out.push({ id: `versions-${b.id}`, label: `Versions for ${b.name}...`, disabled: s.busy || isRun, run: () => call('patch_versions', b.id) });
    if (b.rollback && !isRun) out.push({ id: `rollback-${b.id}`, label: `Roll back ${b.name} to ${b.rollback.version || 'the one before'}`,
      disabled: s.busy, title: `Replaced ${b.rollback.when || ''}`, run: () => call('patch_rollback', b.id) });
  });
  return out;
}

// the same actions for the page bar's Tools menu
export function useBuildItems() {
  const s = useSlice('patch');
  if (!s) return [];
  const items = extras(s);
  return items.length ? [{ head: 'Game builds' }, ...items] : [];
}

export function BuildsCard() {
  const s = useSlice('patch');
  if (!s) return null;
  const unlooked = s.builds.some((b) => b.state === NOT_LOOKED);
  const items = extras(s);
  return html`<section class="sec su-sec" data-pad-group="setup-builds">
    <h2>Game builds</h2>
    <div class="su-rows su-builds">
      ${s.builds.length === 0 ? html`<${Empty} small>No NHL 24 build was found.<//>`
        : s.builds.map((b) => html`<${BuildRow} key=${b.id} b=${b} s=${s} quiet=${unlooked}/>`)}
      <div class="su-build-acts"><${Button} small disabled=${s.busy} onClick=${() => call('patch_check')}>Check builds<//></div>
      <div class="su-line">${unlooked ? 'Press Check builds to see the newest.' : s.checked ? `Checked ${s.checked}` : 'Not checked yet'}</div>
      ${(items.length > 0 || s.tool) && html`<${Fold} label="Versions and notes" aside="What is new, other versions, roll back">
        <div class="su-build-acts su-inline">${items.map((x) => html`<${Button} key=${x.id} small disabled=${x.disabled} title=${x.title} onClick=${x.run}>${x.label}<//>`)}</div>
        ${s.tool && html`<div class="su-line">${toolText(s.tool)}</div>`}
      <//>`}
      <${SwitchRow} label="Check once a day" on=${s.auto} onChange=${(on) => call('patch_auto', on)}/>
    </div>
  </section>`;
}
