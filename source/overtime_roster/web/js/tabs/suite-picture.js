// One picture-change block for every Suite page that puts a picture into the game: see the picture the game has,
// choose/replace, compare before and after, then Apply. Each page passes its own calls and keeps its own checks.
import { html, cls, useState, useRef, useEffect } from '../lib.js';
import { Button, Empty, Fold, TextField } from '../ui.js';
import { setPageBar, setPageMore } from '../pagemore.js';
import { TerminalButton } from '../terminal.js';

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

// ---- what the Suite pages of 0.2.1 share: one column, the page bar, a typed path, the Details fold ------------------------

// The page's L2 / R2 dropdowns (main, second) and its Tools rows (items). The page fills `page` while it renders; the bar
// reads it afterwards, and it leaves the bar with the page: Game and Settings have none.
export function useSuiteBar(page) {
  useEffect(() => {
    setPageBar('suite', page.main || page.second ? { main: page.main, second: page.second } : null);
    setPageMore('suite', (page.items || []).filter(Boolean));
  });
  useEffect(() => () => { setPageBar('suite', null); setPageMore('suite', []); }, []);
}

// the same for a page that has no component of its own to register from while something else owns the bar
export function SuiteBar({ page }) {
  useSuiteBar(page);
  return null;
}

// The TallCedar Terminal button ("TallCedar Terminal", or "Get TallCedar Terminal" until it is downloaded), drawn on
// Textures and Jerseys under the main button, with the page's cm-main width rule.
export function TerminalSlot() {
  return html`<${TerminalButton} className="cm-main"/>`;
}

export function Details({ children, aside }) {
  return html`<${Fold} label="Details" aside=${aside} className="cm-details">${children}<//>`;
}

// In a browser there is no file window: the path is typed.
export function PathAsk({ label, use = 'Use this path', onUse, onClose }) {
  const [path, setPath] = useState('');
  const pathRef = useRef('');
  const run = () => { const v = pathRef.current.trim(); if (v) onUse(v); };
  return html`<div class="cm-typed">
    <${TextField} value=${path} delay=${0} placeholder=${label} ariaLabel=${label} onEnter=${run} onChange=${(t) => { pathRef.current = t; setPath(t); }}/>
    <${Button} small disabled=${!path.trim()} onClick=${run}>${use}<//>
    <${Button} small onClick=${onClose}>Close<//>
  </div>`;
}
