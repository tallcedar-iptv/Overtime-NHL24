// The Save bar under the team tabs: My edits (n), the open roster, save mode, name, Save, Ctrl+S.
// Edits wait in the open roster until Save writes it; Lines and Strategy changes count once applied.
import { html, useSyncExternalStore } from './lib.js';
import { call } from './bridge.js';
import { useSlice } from './store.js';
import { Button, Segmented, TextField, Modal, Keycap, Empty } from './ui.js';

// what a tab is editing and has not handed to Python yet (the Roster card's typed values): sent along with Save, so
// Ctrl+S never loses a half-typed edit. A tab calls setCardDraft and clears it after its own Apply.
export const cardDraft = { current: null };
export const cardDraftUndo = { run: null };   // the open player card's own Undo, for a draft the bar shows
const draftSubs = new Set();
const subscribeDraft = (fn) => { draftSubs.add(fn); return () => draftSubs.delete(fn); };
export function setCardDraft(v) {
  if (v === cardDraft.current || (v && cardDraft.current && v.id === cardDraft.current.id
      && JSON.stringify(v) === JSON.stringify(cardDraft.current))) return;
  cardDraft.current = v;
  draftSubs.forEach((fn) => fn());
}
export function useCardDraft() {
  return useSyncExternalStore(subscribeDraft, () => cardDraft.current);
}

export function saveRoster() {
  return call('save', cardDraft.current);
}

// s (the `save` slice): {roster: {id, name}, edits_count, edits: [{id, tab, code, label}], edits_open, can_undo, can_redo,
//   mode: 'update' | 'new', modes: [{value, label, disabled, title}], name, button: {text, enabled}, busy}
// One quiet change place: the state, Save and Undo; mode/new name and the list live behind My edits.
export function SaveBar({ s }) {
  const draft = useCardDraft();
  if (!s || !s.roster) return html`<div class="savebar card"></div>`;
  const pending = (s.edits_count || 0) + (draft ? 1 : 0);
  const canUndo = (s.can_undo || !!draft) && !s.busy;
  const canSave = (s.button.enabled || !!draft) && !s.busy;
  const undo = () => {
    if (draft) {
      if (cardDraftUndo.run) cardDraftUndo.run();
      else setCardDraft(null);
    } else call('edits_undo');
  };
  return html`<div class="savebar card">
    <${Button} kind=${s.edits_count ? 'gold-line' : 'ghost'} className="sb-edits" onClick=${() => call('edits_open', true)}>My edits (${s.edits_count})<//>
    <span class="sb-roster" title=${s.roster.name}>
      <span class=${pending ? 'unsaved sb-state' : 'sb-state'}>${pending ? `${pending} not saved yet` : 'Everything saved'}</span></span>
    <span class="sp"></span>
    <${Button} kind="ghost" className="sb-undo" disabled=${!canUndo} onClick=${undo}
      title=${draft ? 'Take back what you typed' : 'Take back the last change'}>Undo<//>
    <button type="button" class="btn primary go" data-pad-square disabled=${!canSave} onClick=${saveRoster}
      title="Ctrl+S">${s.button.text}</button>
    <${Keycap} k="Ctrl+S" title="Ctrl+S saves"/>
  </div>`;
}

// the list behind "My edits (n)": what the next Save writes, newest last, and the newest one's Undo
export function EditsWindow() {
  const s = useSlice('save');
  if (!s || !s.edits_open) return null;
  const close = () => call('edits_open', false);
  return html`<${Modal} title=${`My edits (${s.edits_count})`} wide onClose=${close}
    buttons=${html`<${Button} disabled=${!s.can_undo || s.busy} onClick=${() => call('edits_undo')}>Undo the last one<//>
      <${Button} disabled=${!s.can_redo || s.busy} onClick=${() => call('edits_redo')}>Redo<//>
      <${Button} kind="pick" big onClick=${close}>Close<//>`}>
    <p>These changes are in the open roster${s.roster ? `, ${s.roster.name}` : ''}. Save writes them; until then the game does not see them.</p>
    <div class="edits-save-mode">
      <span class="field-label">Save as</span>
      <${Segmented} options=${s.modes} value=${s.mode} disabled=${s.busy} onChange=${(v) => call('save_mode', v)}/>
      ${s.mode === 'new' && html`<${TextField} className="name" value=${s.name} disabled=${s.busy} placeholder="Name of the new roster"
        onChange=${(t) => call('save_name', t)}/>`}
    </div>
    ${s.edits.length === 0 ? html`<${Empty} small>No edits yet. Change a player, lines or a strategy, then come back here.<//>`
      : html`<div class="edits-list">${s.edits.map((e) => html`<div key=${e.id} class="item">
          <span class="chip">${e.tab}</span>${e.code && html`<span class="chip accent">${e.code}</span>`}
          <span class="main">${e.label}</span>
          ${!e.undone && html`<${Button} small disabled=${s.busy} onClick=${() => call('edits_undo_to', e.id)}
            title=${e.after ? `Takes back this edit and the ${e.after} made after it` : 'Takes back this edit'}
            >${e.after ? `Undo back to here (${e.after + 1})` : 'Undo'}<//>`}</div>`)}</div>`}
  <//>`;
}
