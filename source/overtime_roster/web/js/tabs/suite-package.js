// Suite - Package page. Builds a CIMSPKG1 .cimspkg from two local game folders (stock and modded) and reads a package
// back with Overtime's own reader; inspects an existing package read-only. Installing is on the Mods tab. Slice
// `suite_package`.
import { html, cls, useState, useRef } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { Card, Button, Field, PathText, Why, Tag, ProgressBar, TextField } from '../ui.js';

function FolderRow({ which, label, state, busy }) {
  const [typing, setTyping] = useState(false);
  const [typed, setTyped] = useState('');
  const typedRef = useRef('');
  const changeTyped = (t) => { typedRef.current = t; setTyped(t); };
  const choose = () => call('suite_pkg_pick', which).then((r) => {
    if (r && r.type) { typedRef.current = ''; setTyping(true); setTyped(''); }
  });
  const usePath = () => { const v = typedRef.current.trim(); if (v) call('suite_setting', 'pkg_' + which, v); };
  const closeTyped = () => { typedRef.current = ''; setTyped(''); setTyping(false); };
  return html`<div class="cm-pkgrow">
    <div class="cm-inline">
      <span class="field-label">${label}</span>
      <${PathText} path=${state ? state.path : ''} unset="No folder picked."/>
    </div>
    <div class="cm-buttons">
      <${Button} small disabled=${busy} onClick=${choose}>Choose…<//>
    </div>
    ${typing && html`<div class="cm-typed">
      <${TextField} value=${typed} placeholder="Full path to the folder" onChange=${changeTyped} onEnter=${usePath}
        ariaLabel=${label + ' full path'}/>
      <${Button} small disabled=${!typed.trim()} onClick=${usePath}>Use this path<//>
      <${Button} small onClick=${closeTyped}>Close<//>
    </div>`}
    ${state && state.problem && html`<${Why} text=${state.problem}/>`}
  </div>`;
}

export default function SuitePackage({ go, active }) {
  const u = useSlice('suite_package');
  const [inspectTyping, setInspectTyping] = useState(false);
  const [inspectPath, setInspectPath] = useState('');
  const inspectRef = useRef('');
  if (!u) return null;
  const busy = !!u.busy;
  const build = u.build || { state: 'idle', message: '', files: 0, bytes: 0, package_path: '', log: [] };
  const inspect = u.inspect || {};
  const changeInspect = (t) => { inspectRef.current = t; setInspectPath(t); };
  const pickInspect = () => call('suite_pkg_inspect').then((r) => { if (r && r.type) { inspectRef.current = ''; setInspectTyping(true); setInspectPath(''); } });
  const useInspectPath = () => { const v = inspectRef.current.trim(); if (v) call('suite_pkg_inspect', v); };
  const closeInspect = () => { inspectRef.current = ''; setInspectPath(''); setInspectTyping(false); };
  const log = (build.log || []).slice(-40);
  return html`<div class="columns cm">
    <div class="col">
      <${Card} n="1" title="Build a mod package">
        <div class="card-body cm-body">
          <${FolderRow} which="modded" label="Modded folder" state=${u.modded} busy=${busy}/>
          <${FolderRow} which="stock" label="Stock folder" state=${u.stock} busy=${busy}/>
          <${FolderRow} which="output" label="Output folder" state=${u.output} busy=${busy}/>
          <div class="cm-fields">
            <${Field} label="Name">
              <${TextField} value=${u.name} placeholder="My Mod" onChange=${(t) => call('suite_setting', 'pkg_name', t)}/>
            <//>
            <${Field} label="Version">
              <${TextField} value=${u.version} placeholder="2026.12.23" onChange=${(t) => call('suite_setting', 'pkg_version', t)}/>
            <//>
          </div>
          <${Field} label="Notes">
            <${TextField} value=${u.notes} placeholder="Short note for the package" onChange=${(t) => call('suite_setting', 'pkg_notes', t)}/>
          <//>
          <div class="cm-buttons">
            <${Button} kind="primary" disabled=${!u.can.build || busy} onClick=${() => call('suite_pkg_build')}
              title="Compares the two folders, writes the .cimspkg and reads it back with Overtime's own reader">Build package…<//>
          </div>
          ${(build.state === 'running' || busy) && html`<div class="cm-busy" role="status">
            <${ProgressBar} active=${true} indeterminate=${true} label="Building the mod package"/> Building the mod package…
          </div>`}
          <div class="cm-note" role="status">${build.message}</div>
          ${log.length > 0 && html`<div class="cm-log">${log.map((line, i) => html`<div key=${i}>${line}</div>`)}</div>`}
          <div class="cm-note">Overtime builds the package and reads it back with its own reader. It does not include Centre Ice's installer or any game files.</div>
          ${build.state === 'done' && build.package_path && html`<div class="cm-detail">
            <div class="cm-note" role="status">Saved ${build.package_path} (${build.files} files, ${build.bytes} bytes).</div>
            <${Button} small disabled=${busy} onClick=${() => call('suite_pkg_open')}>Open output folder<//>
          </div>`}
        </div>
      <//>
    </div>
    <div class="col">
      <${Card} n="2" title="Inspect a package">
        <div class="card-body cm-body">
          <div class="cm-buttons">
            <${Button} disabled=${!u.can.inspect || busy} onClick=${pickInspect}>Choose a package…<//>
          </div>
          ${inspectTyping && html`<div class="cm-typed">
            <${TextField} value=${inspectPath} placeholder="Full path to a .cimspkg package"
              onChange=${changeInspect} onEnter=${useInspectPath} ariaLabel="Full path to a .cimspkg package"/>
            <${Button} small disabled=${!inspectPath.trim()} onClick=${useInspectPath}>Inspect this package<//>
            <${Button} small onClick=${closeInspect}>Close<//>
          </div>`}
          ${inspect.path && html`<div class="cm-detail">
            <${PathText} path=${inspect.path} unset="No package picked."/>
            <div class="cm-chips">
              ${inspect.name && html`<${Tag}>${inspect.name}<//>`}
              ${inspect.version && html`<${Tag}>${inspect.version}<//>`}
              <${Tag}>${inspect.files} file(s)<//>
              <${Tag}>${inspect.size} bytes<//>
            </div>
            <div class="cm-note">Actions: ${inspect.patch} patch, ${inspect.add} add, ${inspect.put} put, ${inspect.delete} delete</div>
            ${inspect.requires && html`<div class="cm-note">Requires: ${inspect.requires}</div>`}
            ${inspect.notes && html`<div class="cm-note">${inspect.notes}</div>`}
          </div>`}
          ${inspect.problem && html`<${Why} text=${inspect.problem}/>`}
          <div class="cm-note" role="status">${inspect.path ? 'Inspected with Overtime\'s own package reader.' : 'Pick a .cimspkg package to see its name, version and file counts.'}</div>
        </div>
      <//>
    </div>
  </div>`;
}
