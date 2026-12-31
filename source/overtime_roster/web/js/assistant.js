// The Assistant window (Python: app/assistant_ctl.py): connects the player's own AI helper to Overtime.
// assistant: {open, tools: [{id, name, there, line}], state: '' | 'busy' | 'good' | 'bad', text, skills,
//             terminal: true when the TallCedar terminal was downloaded, painter: {url, model} | null,
//             pi: {state: '' | 'looking' | 'ok' | 'missing' | 'nonode' | 'old' | 'broken', text, note, can},
//             ready: {service, model, images} once the terminal answered well once | null,
//             key: true while the terminal's key file is there (Sign out shows)}. No key ever comes here.
import { html, useState } from './lib.js';
import { Button, Modal, Segmented, TextField } from './ui.js';
import { call } from './bridge.js';
import { useSlice } from './store.js';
import { copyText } from './logs.js';

// A picture service of the player's own. The key goes to Python once and never comes back.
function Painter({ set }) {
  const [v, setV] = useState({ url: (set && set.url) || '', model: (set && set.model) || '', key: '' });
  const put = (name) => (t) => setV((old) => ({ ...old, [name]: t }));
  const save = () => { call('painter_save', v.url, v.model, v.key); put('key')(''); };
  return html`<details class="as-more"><summary>Picture service${set ? ` · ${set.model}` : ' (not set)'}</summary>
    <p class="lg-help">Only for painted pictures; drawing works without it. Each picture costs money there. A helper can ask for up to 20 a day,
      and sends only its description of the picture. Your key is kept in Windows, not in a file.</p>
    <${TextField} value=${v.url} placeholder="Address, for example https://.../v1/images/generations" ariaLabel="Address of the picture service" onChange=${put('url')}/>
    <${TextField} value=${v.model} placeholder="Name of the model" ariaLabel="Name of the model" onChange=${put('model')}/>
    <${TextField} type="password" value=${v.key} placeholder=${set ? 'Key (kept; type to change it)' : 'Key'} ariaLabel="Key" onChange=${put('key')}/>
    <div class="cm-buttons"><${Button} small disabled=${!v.url.trim() || !v.model.trim()} onClick=${save}>Save<//>
      ${set && html`<${Button} small kind="ghost" onClick=${() => call('painter_forget')}>Remove<//>`}</div>
  </details>`;
}

// The TallCedar terminal in three steps: pi, the terminal's files, the AI signed in with inside the terminal.
function TerminalSteps({ s, busy }) {
  const pi = s.pi || {};
  const ok = pi.state === 'ok';
  const ready = s.ready;
  const signOut = html`<div class="cm-buttons"><${Button} small kind="ghost" disabled=${busy} onClick=${() => call('terminal_signout')}>Sign out<//></div>`;
  return html`<ol class="as-steps">
    <li><b>pi</b> <span role="status">${pi.text}</span>${ok && pi.note && html` <i class="as-quiet">${pi.note}</i>`}
      <div class="cm-buttons">
        ${(pi.state === 'missing' || pi.state === 'broken' || pi.state === 'old') && pi.can && html`<${Button} small disabled=${busy}
          onClick=${() => call('terminal_pi')} title="Downloads pi from npm, its own source, into Overtime's folder">${pi.state === 'old' ? 'Update pi' : 'Get pi'}<//>`}
        ${!ok && pi.state !== 'looking' && html`<${Button} small kind="ghost" onClick=${() => call('terminal_pi_page')}>Open pi's page<//>
          <${Button} small kind="ghost" disabled=${busy} onClick=${() => call('terminal_pi_check')}>Check again<//>`}
      </div></li>
    <li><b>The terminal</b> ${s.terminal ? 'It is downloaded.' : 'It is not part of Overtime until you download it (under 1 MB, from GitHub).'}</li>
    <li><b>Your AI</b> ${ready ? html`${ready.service}${ready.model ? `, ${ready.model}` : ''}. ${ready.images ? 'It can see pictures.'
        : 'It cannot see pictures: for photos, pick another one in the terminal with /model.'}
      ${signOut}`
      : html`Open the terminal and type /login. Pick your AI service and paste its key there: the terminal keeps it, not Overtime. Then type /test.
      ${s.key && signOut}`}</li>
  </ol>`;
}

export function AssistantWindow() {
  const s = useSlice('assistant');
  const [pick, setPick] = useState('');
  const [copied, setCopied] = useState('');
  if (!s || !s.open) return null;
  const tool = s.tools.find((t) => t.id === pick);       // none: the TallCedar terminal
  const busy = s.state === 'busy';
  const close = () => call('assistant_close');
  const copy = () => copyText(tool.line).then((ok) => { if (ok) { setCopied(tool.id); setTimeout(() => setCopied(''), 1600); } });
  return html`<${Modal} title="Assistant" wide className="logs-win assistant-win" onClose=${close}
    buttons=${html`
      ${s.skills && html`<${Button} kind="ghost" onClick=${() => call('assistant_skills')}>Guides for it<//>`}
      ${tool && html`<${Button} kind="ghost" disabled=${busy} onClick=${() => call('assistant_test')}>${busy ? 'Asking...' : 'Test'}<//>`}
      <span class="sp"></span>
      <${Button} kind="ghost" onClick=${close}>Close<//>
      ${tool ? html`<${Button} kind="primary" onClick=${copy}>${copied === tool.id ? 'Copied' : 'Copy the line'}<//>` : html`
        ${s.terminal && html`<${Button} kind="ghost" disabled=${busy} onClick=${() => call('terminal_get')}>Download again<//>`}
        <${Button} kind="primary" disabled=${busy || (s.terminal && s.pi && s.pi.state !== 'ok')} onClick=${() => (s.terminal ? call('terminal_start') : call('terminal_get'))}>
          ${busy ? 'One moment...' : s.terminal ? 'Open' : 'Download'}<//>`}`}>
    <p class="lg-help">Your own AI helper can look things up in Overtime and save drafts. Only you apply them.</p>
    <${Segmented} options=${[{ value: '', label: 'TallCedar terminal' }, ...s.tools.map((t) => ({ value: t.id, label: t.name }))]} value=${pick} onChange=${setPick}/>
    ${tool ? html`<p class="lg-help" role="status">${tool.there ? `${tool.name} is on this PC.` : `${tool.name} was not found on this PC. Install it first.`}</p>
    <p class="lg-help">Paste this line in a terminal once, then start ${tool.name}:</p>
    <code class="as-line" tabindex="0">${tool.line}</code>` : html`
    <img class="as-logo" src="brand/tallcedar-wide.png" alt="TallCedar"/>
    <p class="lg-help">Overtime's own helper, in a window of its own. It needs pi, a free program, and an AI account of yours. That account may cost money.</p>
    <${TerminalSteps} s=${s} busy=${busy}/>
    <${Painter} key=${s.painter ? s.painter.url + s.painter.model : ''} set=${s.painter}/>`}
    ${(s.state === 'good' || s.state === 'bad') && html`<p class=${`lg-note ${s.state}`} role=${s.state === 'bad' ? 'alert' : 'status'}>${s.text}</p>`}
    <p class="lg-help">What you ask, and what it looks up here (settings, pictures, log lines without your name), goes to the maker of the
      AI you use. Overtime itself sends nothing, except a picture's description to a picture service you set.</p>
  <//>`;
}
