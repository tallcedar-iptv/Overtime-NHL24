// One picture-change block for every Suite page that puts a picture into the game: see the picture the game has,
// choose/replace, compare before and after, then Apply. Each page passes its own calls and keeps its own checks.
import { html, cls } from '../lib.js';
import { Empty } from '../ui.js';

export function BeforeAfter({ before, after, beforeLabel = 'Before', afterLabel = 'After', note, className }) {
  const side = (node, label, empty) => html`<div class="pc-side">
    <div class="pc-pic"><div class="cm-picbox">${node || html`<${Empty} small>${empty}<//>`}</div></div>
    <span class="pc-cap">${label}</span>
  </div>`;
  return html`<div class=${cls('pc-compare', className)}>
    ${side(before, beforeLabel, 'Nothing yet.')}
    ${side(after, afterLabel, 'No new picture yet.')}
    ${note && html`<div class="cm-note pc-note" role="status">${note}</div>`}
  </div>`;
}

export function PictureChange({ title, before, after, beforeLabel, afterLabel, note, replace, extra, apply, className, busy }) {
  return html`<section class=${cls('pc-change', busy && 'busy', className)}>
    ${title && html`<div class="field-label">${title}</div>`}
    <${BeforeAfter} before=${before} after=${after} beforeLabel=${beforeLabel} afterLabel=${afterLabel} note=${note}/>
    <div class="pc-actions">
      ${replace && html`<div class="pc-replace">${replace}</div>`}
      ${extra && html`<div class="pc-extra">${extra}</div>`}
      ${apply && html`<div class="pc-apply">${apply}</div>`}
    </div>
  </section>`;
}
