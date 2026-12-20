// The Logs window (Python: app/logs_ctl.py): the files that help to find out why something went wrong, as one zip or a
// short summary. Nothing is sent anywhere.
// logs: {open, busy: '' | 'zip', note, error, zip, files: [{id, label, group: 'game' | 'system' | 'app', size, when, pick}]}
import { html, useState, useEffect } from './lib.js';
import { Button, Checkbox, Modal } from './ui.js';
import { call } from './bridge.js';
import { useSlice } from './store.js';

export function size(n) {
  if (n == null) return '';
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${Math.round(n / 1024)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

// the clipboard, with the old copy command where the page may not use the clipboard API; resolves true when copied
export function copyText(text) {
  const old = () => {
    const box = document.createElement('textarea');
    box.value = text;
    box.style.position = 'fixed';
    box.style.opacity = '0';
    document.body.appendChild(box);
    box.select();
    const ok = document.execCommand('copy');
    box.remove();
    return ok;
  };
  if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text).then(() => true, old);
  return Promise.resolve(old());
}

export function LogsWindow() {
  const s = useSlice('logs');
  const [picked, setPicked] = useState(null);     // {id: bool} the player changed; null: the defaults
  const [copied, setCopied] = useState(false);
  const shown = !!(s && s.open);
  useEffect(() => { if (!shown) setPicked(null); }, [shown]);
  if (!shown) return null;
  const files = s.files || [];
  const on = (f) => (picked && f.id in picked ? picked[f.id] : f.pick);
  const ids = files.filter(on).map((f) => f.id);
  const busy = s.busy;
  const close = () => call('logs_close');
  const copy = () => call('logs_summary').then((r) => r && r.text && copyText(r.text)).then((ok) => {
    if (ok) { setCopied(true); setTimeout(() => setCopied(false), 1600); }
  });
  const group = (g, title) => {
    const rows = files.filter((f) => f.group === g);
    return rows.length > 0 && html`<div class="lg-group">
      <div class="lg-gh caps">${title}</div>
      ${rows.map((f) => html`<div class="lg-file" key=${f.id}>
        <${Checkbox} on=${on(f)} disabled=${!!busy} onChange=${(v) => setPicked({ ...(picked || {}), [f.id]: v })}>
          <span class="lg-name">${f.label}</span><//>
        <span class="lg-meta">${[f.when, size(f.size)].filter(Boolean).join(' · ')}</span>
      </div>`)}
    </div>`;
  };
  return html`<${Modal} title="Logs" wide className="logs-win" onClose=${close}
    buttons=${html`
      <${Button} kind="ghost" onClick=${() => call('logs_folder')}>Open folder<//>
      <${Button} kind="ghost" onClick=${copy}>${copied ? 'Copied' : 'Copy summary'}<//>
      <span class="sp"></span>
      <${Button} kind="primary" disabled=${!!busy || !ids.length} onClick=${() => call('logs_zip', ids)}>${busy === 'zip' ? 'Saving...' : 'Save as one zip'}<//>
      <${Button} kind="ghost" onClick=${close}>Close<//>`}>
    <p class="lg-help">What to look at when something goes wrong, in one place. The zip goes to your Downloads folder, with
      your folder path, user name and computer name taken out. Nothing is sent anywhere.</p>
    ${s.note && html`<p class="lg-note good" role="status">${s.note}</p>`}
    ${s.error && html`<p class="lg-note bad" role="alert">${s.error}</p>`}
    <div class="lg-files">
      ${group('game', 'NHL 24')}
      ${group('system', 'This PC')}
      ${group('app', 'Overtime')}
      ${!files.length && html`<p class="lg-help">No logs yet.</p>`}
    </div>
  <//>`;
}

export function LogsButton() {
  return html`<button type="button" class="htool" title="Every log in one place" onClick=${() => call('logs_open')}>
    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 2h9l5 5v15H6zM14 3.5V8h4.5M9 12h8M9 15.5h8M9 19h5"
      fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg>
    <span class="t">Logs</span></button>`;
}
