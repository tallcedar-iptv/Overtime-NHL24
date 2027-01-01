// Settings (0.2.0; game builds since 0.2.1, setup-builds.js): five short groups — Game, Picture, Performance, Controllers, App — one shown at a time. Every
// setting row keeps its existing call; rows with a best value for this PC show Recommended and no paragraph below.
// The Settings builder owns this file and emusettings.js. Slices: `setup` (app/setup_ctl.py, docs/SETUP.md), `rosters`.
import { html, cls, useState, useEffect, useRef } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { Button, PathText, Empty, Modal, Segmented, Select, Switch, Checkbox, Tag, StepRow, Dropdown, Info } from '../ui.js';
import { readAppColour, setAppColour } from '../shell.js';
import { BuildsCard, useBuildItems } from './setup-builds.js';
import { GameSettings, Controllers, Keyboard, padLevels, GEAR_ICON, PAD_ICON, KEYS_ICON } from './emusettings.js';
import { GROUPS, recommendation, rowNote, labelOf } from '../setup-rules.js';
import { useRegisterMore, useRegisterBar } from '../pagemore.js';

export const tip = 'Pick the game, picture, controller and roster you use.';

const LOOK = 4000;          // ms between looks at what may change outside the app (the game, a settings file, memory)

// the window for copying a roster and the one that sets up the Tallcedar-native build; they are drawn over every tab (Modals)
const windows = { open: null };
const openWindow = (what) => windows.open && windows.open(what);

// Windows' folder picker; in a browser (no window to show it in) Python answers {type: true} and the path is typed
async function findGame(path) {
  const reply = await call('setup_find');
  if (!reply || !reply.type) return;
  const typed = window.prompt("The full path of NHL 24's game folder (with eboot.bin) or of a build (with nhl24.exe):", path || '');
  if (typed && typed.trim()) call('setup_find_set', typed.trim());
}

function Rec({ card, id, value, label }) {
  const r = recommendation(card, id, value, label);
  if (!r) return null;
  return r.same ? html`<span class="su-rec">Recommended</span>` : html`<span class="su-hint">${r.hint}</span>`;
}

// a row's note is behind its "?" (and the pad's Options), not on the page; a note that reports a problem marks the "?"
function About({ label, note }) {
  if (!note || !note.text) return null;
  const warn = note.tone === 'caution' || note.tone === 'bad';
  return html`<${Info} title=${label} text=${note.text} narrow warn=${warn}
    label=${warn ? `${label}: there is a problem. More about it` : `${label}: more about it`}/>`;
}
const hasNote = (note) => (note && note.text ? '' : undefined);

function Row({ label, rec, hint, note, children }) {
  return html`<div class="su-rrow" data-pad-info=${hasNote(note)}>
    <div class="su-rline"><span class="su-rl">${label}</span><${About} label=${label} note=${note}/>${rec || hint}
      <span class="su-rc">${children}</span></div>
  </div>`;
}

function NoteRow({ note }) {
  return note ? html`<div class=${cls('su-note', note.tone)}>${note.text}</div>` : null;
}

// a stepped setting row: label left, recommendation or hint, a dark ◂ value ▸ picker right
function PickRow({ label, rec, hint, note, value, options, onChange, disabled, title }) {
  const list = (options || []).map((o) => (o && typeof o === 'object' ? o : { value: o, label: String(o) }));
  let idx = list.findIndex((o) => String(o.value) === String(value));
  if (idx < 0) idx = list[0] ? 0 : -1;
  const cur = list[idx] || { value, label: value == null ? '' : String(value) };
  const go = (d) => {
    if (disabled || list.length < 2) return;
    let n = idx;
    for (let i = 0; i < list.length; i++) {
      n = (n + d + list.length) % list.length;
      if (!list[n].disabled) { if (n !== idx) onChange && onChange(list[n].value); break; }
    }
  };
  return html`<div class="su-rrow" data-pad-info=${hasNote(note)}>
    <div class="su-rline"><span class="su-rl">${label}</span><${About} label=${label} note=${note}/>${rec || hint}
      <span class="su-rc"><button type="button" class="su-stepbox" data-step=${String(list.length)} data-at=${String(idx)}
          disabled=${disabled} title=${title || cur.title || null} aria-label=${`${label}: ${cur.label}`}
          onClick=${() => go(1)} onKeyDown=${(e) => {
            if (e.key === 'ArrowRight') { e.preventDefault(); e.stopPropagation(); go(1); }
            if (e.key === 'ArrowLeft') { e.preventDefault(); e.stopPropagation(); go(-1); }
          }}><span class="su-arrow" aria-hidden="true">◂</span><span class="su-stepval">${cur.label}</span><span class="su-arrow" aria-hidden="true">▸</span></button></span></div>
  </div>`;
}

// --- Game -----------------------------------------------------------------------------------------------------------
function Folders({ b, busy }) {
  const gone = b.folders.filter((f) => !f.path).length;
  const mine = b.folders.filter((f) => f.custom).length;
  return html`<details class="su-folders">
    <summary><span class="su-fsum">Folders</span><span class=${cls('su-fcount', gone && 'caution', !gone && 'plain')}>${[mine && `${mine} set by you`, gone && `${gone} not there yet`].filter(Boolean).join(', ') || 'all found'}</span></summary>
    <div class="su-fgrid" data-pad-list="folders">${b.folders.map((f) => html`<div key=${f.label} class=${cls('su-folder', !f.path && 'bad')}>
      <span class="su-fl">${f.label}</span>
      <${PathText} path=${f.path} unset="Not there yet"/>
      ${f.custom ? html`<${Button} small disabled=${busy} onClick=${() => call('setup_auto', f.key)} title="Undo the folder you picked">Auto<//>`
        : html`<span></span>`}
      <${Button} small disabled=${!f.path} onClick=${() => call('open_path', f.path)}>Open<//>
    </div>`)}</div>
  </details>`;
}

function utahExeNote(e) {
  if (!e || !e.state) return '';
  if (e.needs) return 'not needed';
  if (e.state === 'updated') return 'rebuilt 1.0.2';
  if (e.state === 'stock') return `stock ${e.version || ''}`.trim();
  if (e.state === 'other') return 'another version';
  return '';
}

function GameGroup({ s, view, setView }) {
  const b = s.build;
  const g = b && b.game;
  const off = s.busy || s.running;
  const version = g && g.folder && [g.version && `v${g.version}`, g.update && `u${g.update}`, g.region].filter(Boolean).join(' ');
  const u = s.utah || {};
  return html`<div class="su-panel" data-pad-group="setup-game" data-pad-list="setup-game">
    <div class="su-cols">
     <div class="su-col">
      <section class="sec su-sec">
        <h2>Game and build</h2>
        <div class="su-rows">
          <div class="su-rrow"><div class="su-rline"><span class="su-rl">Game</span>
            <div class="su-path"><${PathText} path=${g && g.folder} unset=${b ? 'Not found' : 'No build'}/></div>
            <span class="su-rc"><${Button} small kind=${g && g.folder ? 'ghost' : 'primary'} disabled=${off} onClick=${() => findGame(g && g.folder)}>Find game...<//></span></div></div>
          ${b && html`<div class="su-rrow"><div class="su-rline"><span class="su-rl">Version</span>
            <span class="su-rc"><span class="su-val">${[version, b.name, b.id === 'hajdeo-vram' && b.version].filter(Boolean).join(' · ')}</span></span></div></div>`}
          ${s.builds.length > 0 ? html`<${Row} label="Build">
            <span class="su-buildbox"><${Select} className="su-buildpick" options=${s.current ? s.builds : [{ value: '', label: 'Pick a build' }, ...s.builds]} value=${s.current || ''} disabled=${off}
              title=${(s.builds.find((x) => x.value === s.current) || {}).title} onChange=${(id) => id && id !== s.current && call('setup_build', id)}/></span>
            ${s.vram && html`<${Button} small kind=${s.vram.ready ? 'ghost' : 'primary'} disabled=${off} onClick=${() => openWindow({ vram: true })}>${s.vram.ready ? 'Set up again' : 'Set it up'}<//>`}
          <//>` : html`<${Empty} small>No NHL 24 build was found beside this app.<//>`}
          ${(s.get || []).some((x) => !x.have) && html`<div class="su-inline">
            ${s.get.filter((x) => !x.have).map((x) => html`<${Button} key=${x.id} small disabled=${off} onClick=${() => call('setup_download', x.id)}
              title=${`${x.about}. The newest release is downloaded into this app's folder. The game is not copied: all builds play the one game folder.`}>Download ${x.name}<//>`)}
          </div>`}
          ${!b && html`<div class="su-note caution">No build yet.</div>`}
          ${s.problems.map((p) => html`<div key=${p.text} class=${cls('su-note', p.tone)} role=${p.stop ? 'alert' : undefined}>${p.text}</div>`)}
          ${s.ram && s.ram_low && html`<div class="su-note caution">${s.ram}</div>`}
          <div class="su-rrow"><div class="su-rline"><span class="su-ready">${s.running ? 'NHL 24 is running.' : (b && !s.problems.some((p) => p.stop)
            ? html`<span class="su-good-dot" aria-hidden="true"></span>Ready to play.` : '')}</span>
            <span class="su-rc"><${Button} small disabled=${s.busy} onClick=${() => call('setup_refresh')}>Check again<//>
              <${Button} small disabled=${!s.card || !!s.card.error} onClick=${() => setView('game')}>${GEAR_ICON}Game settings<//></span></div></div>
        </div>
      </section>
      <section class="sec su-sec">
        <h2>Utah and folders</h2>
        <div class="su-rows">
          ${u.have && html`<div class="su-utah">
            <div class="su-rline"><span class="su-rl">Utah</span>
              <span class="su-rc"><${Button} small disabled=${off} onClick=${() => call('setup_utah')}
                title="Puts the Utah Mammoth update into every hilals, HajDEO and Tallcedar-native build found here. It copies the Utah jersey, logo and menu pictures that come with Overtime into each build's texture_override folder (no download; a file of yours that it replaces is backed up first). Where a build's game has the 01.60 update, it also changes the Utah team colours (blue #4D88C0) in that game's databases and arena lighting file. For hilals only: when its game is version 01.00 and its nhl24.exe is hilals' original 1.0.2, that file is swapped for our rebuilt 1.0.2 (a download of about 60 MB; hilals' own file is kept as nhl24.exe.hilals-1.0.2.stock); otherwise hilals' nhl24.exe stays as it is. Nothing is applied by itself: every build, Tallcedar-native included, gets the textures and colours only when you press this button. Your roster saves are never changed. A build that cannot take part gets its own line in the message.">Apply Utah update to all builds<//></span></div>
            ${s.utah && s.utah.in_builds && (s.utah.in_builds.length
              ? html`<div class="su-line">${s.utah.out_builds && s.utah.out_builds.length ? `Utah textures are in: ${s.utah.in_builds.join(', ')}; not in: ${s.utah.out_builds.join(', ')}.` : `Utah textures are in: ${s.utah.in_builds.join(', ')}.`}</div>`
              : html`<div class="su-note caution">Utah textures are not in yet.</div>`)}
            ${u.installed && html`<div class="su-line">Applied${u.tag && u.tag !== 'local' ? ` ${u.tag}` : ''}${u.when ? ` (${u.when})` : ''}: ${u.textures} textures${u.where && u.where.length ? ` to ${u.where.join(', ')}` : ''}.</div>`}
            ${u.colours && u.colours.applied && html`<div class="su-line">Colours applied${u.colours.when ? ` (${u.colours.when})` : ''}.</div>`}
            ${u.colours && u.colours.problem && html`<div class="su-rnote caution">${u.colours.problem}</div>`}
            ${u.exe && utahExeNote(u.exe) && html`<div class="su-rrow"><div class="su-rline"><span class="su-rl">Hilals exe</span>
              <span class="su-rc"><span class="su-val">${utahExeNote(u.exe)}</span></span></div></div>`}
          </div>`}
          ${b && html`<${Folders} b=${b} busy=${off}/>`}
        </div>
      </section>
     </div>
     <div class="su-col">
      <${BuildsCard}/>
     </div>
    </div>
    ${view === 'game' && html`<${GameSettings} onClose=${() => setView(null)}/>`}
  </div>`;
}

// --- Picture and Performance -------------------------------------------------------------------------------------------
function Sharpness({ sharp, off, onSet }) {
  const [now, setNow] = useState(sharp.value);
  const held = useRef(false);
  useEffect(() => { if (!held.current) setNow(sharp.value); }, [sharp.value, sharp.id]);
  const done = () => { if (!held.current) return; held.current = false; if (now !== sharp.value) onSet(sharp.id, sharp.flip ? 1000 - now : now); };
  return html`<span class="emu-slider su-sharp"><input type="range" min="0" max="1000" step="10" value=${now} disabled=${off || sharp.off}
      aria-label="Sharpness" onInput=${(e) => { held.current = true; setNow(Number(e.target.value)); }}
      onPointerUp=${done} onKeyUp=${done} onBlur=${done}/><b>${Math.round(now / 10)} %</b></span>`;
}

function PictureGroup({ s }) {
  const c = s.card;
  const off = s.busy || s.running;
  if (!c || c.error) return html`<div class="su-panel"><div class="su-cols"><section class="sec su-sec"><h2>Picture and speed</h2>
    <div class="su-rows"><div class="su-note caution">${c && c.error}</div></div></section></div></div>`;
  const set = (id, v) => call('setup_set', id, v, c.rev);
  const rec = c.recommended || {};
  const recLabel = (id, opts, extra) => {
    const v = rec[id];
    if (v === undefined) return '';
    if (extra) return extra(v);
    return labelOf(opts, v);
  };
  const sizeNote = rowNote(c, 'size', c.size, c.size_note, c.size_tone);
  const sharpNote = rowNote(c, 'sharpness', c.sharp && c.sharp.value, c.sharp && c.sharp.off ? 'ReShade sharpens.' : '', '');
  return html`<div class="su-panel" data-pad-group="setup-picture" data-pad-list="setup-picture">
    <div class="su-cols">
      <section class="sec su-sec">
        <h2>Picture and speed</h2>
        <div class="su-rows">
          <${PickRow} label="Output size" rec=${html`<${Rec} card=${c} id="size" value=${c.size} label=${recLabel('size', c.sizes)}/>`} note=${sizeNote}
            value=${c.size} options=${c.sizes} disabled=${off} onChange=${(v) => set('size', v)}/>
          <${PickRow} label="Display" rec=${html`<${Rec} card=${c} id="mode" value=${c.mode} label=${labelOf(c.modes, rec.mode)}/>`}
            value=${c.mode} options=${c.modes} disabled=${off} onChange=${(v) => set('mode', v)}/>
          <${Row} label="V-Sync">
            <${Switch} on=${c.vsync} disabled=${off || c.frame_gen} aria-label="V-Sync" label="V-Sync"
              onChange=${(v) => set('vsync', v)}/>
          <//>
        </div>
      </section>
      <section class="sec su-sec">
        <h2>Upscaling and texture</h2>
        <div class="su-rows">
          <${PickRow} label="Upscaler" rec=${html`<${Rec} card=${c} id="upscaler" value=${c.upscaler} label=${recLabel('upscaler', c.upscalers)}/>`}
            note=${rowNote(c, 'upscaler', c.upscaler, c.dlss_why, 'caution')}
            value=${c.upscaler} options=${c.upscalers} disabled=${off} onChange=${(v) => set('upscaler', v)}/>
          ${c.qualities && html`<${PickRow} label="DLSS quality" rec=${html`<${Rec} card=${c} id="quality" value=${c.quality} label=${recLabel('quality', c.qualities)}/>`}
            value=${c.quality} options=${c.qualities} disabled=${off} onChange=${(v) => set('GPU.dlss_quality', v)}/>`}
          ${c.sharp && html`<${Row} label="Sharpness" note=${sharpNote}>
            <${Sharpness} sharp=${c.sharp} off=${off} onSet=${set}/>
          <//>`}
          ${'lod' in c && html`<${PickRow} label="Textures" rec=${html`<${Rec} card=${c} id="lod" value=${c.lod} label=${recLabel('lod', c.lods)}/>`}
            value=${c.lod} options=${c.lods} disabled=${off} onChange=${(v) => set('GPU.mip_lod_bias', v)}/>
          <${Row} label="16x filtering" rec=${html`<${Rec} card=${c} id="aniso" value=${c.aniso} label=${rec.aniso ? 'On' : 'Off'}/>`}>
            <${Switch} on=${c.aniso} disabled=${off} aria-label="16x filtering" label="16x filtering"
              onChange=${(v) => set('GPU.anisotropic_filtering', v)}/>
          <//>`}
          ${'stretch' in c && html`<${Row} label="Stretch to fill" rec=${html`<${Rec} card=${c} id="stretch" value=${c.stretch} label=${rec.stretch ? 'On' : 'Off'}/>`}>
            <${Switch} on=${c.stretch} disabled=${off} aria-label="Stretch to fill" label="Stretch to fill"
              onChange=${(v) => set('GPU.stretch_to_fill', v)}/>
          <//>`}
        </div>
      </section>
    </div>
  </div>`;
}

const VIEWS = [{ value: 'off', label: 'Off' }, { value: 'compact', label: 'Compact' }, { value: 'detailed', label: 'Detailed' }];

function PerformanceGroup({ s }) {
  const c = s.card || {};
  const off = s.busy || s.running;
  const v = s.vram;
  const p = s.perf;
  const rec = c.recommended || {};
  const set = (id, val) => call('setup_set', id, val, c.rev);
  return html`<div class="su-panel" data-pad-group="setup-performance" data-pad-list="setup-performance">
    <div class="su-cols">
      <section class="sec su-sec">
        <h2>Frame rate and memory</h2>
        <div class="su-rows">
          ${c.error && html`<div class="su-note caution">${c.error}</div>`}
          ${v && html`<${Row} label="Memory fix">
            <${Switch} on=${v.gc} disabled=${off} aria-label="Memory fix" label="Memory fix"
              onChange=${(on) => call('setup_vram_gc', on)}/>
          <//>`}
          ${'fps' in c && html`<${PickRow} label="Frame rate" rec=${html`<${Rec} card=${c} id="fps" value=${c.fps} label=${`${rec.fps} FPS`}/>`}
            note=${rowNote(c, 'fps', c.fps, c.fps_note, '')}
            value=${c.fps} options=${c.rates} disabled=${off} onChange=${(v2) => set('GPU.vblank_frequency', v2)}/>`}
          ${'cutscenes' in c && html`<${PickRow} label="Cutscenes and menus" note=${{ text: c.cutscene_note, tone: '' }}
            value=${c.cutscenes} options=${c.cutscene_choices} disabled=${off} onChange=${(v2) => set('GPU.ignore_flip_rate', v2)}/>`}
          ${s.render && html`<${PickRow} label="Render resolution" note=${{ text: s.render.note, tone: '' }}
            value=${s.render.value} options=${s.render.options} disabled=${off} onChange=${(v2) => call('setup_render', v2)}/>
          <${Row} label="Weaker PC">
            ${s.render.weaker ? html`<${Button} small disabled=${off} onClick=${() => call('setup_weaker_undo')}>Put my settings back<//>`
              : html`<${Button} small disabled=${off} onClick=${() => call('setup_weaker')}>Settings for a weaker PC<//>`}
          <//>`}
          ${'frame_gen' in c && html`<${Row} label=${`Experimental frame generation${c.frame_gen_times ? ` (${c.frame_gen_times}x)` : ''}`}
            note=${rowNote(c, 'frame_gen', c.frame_gen, c.frame_gen_note, c.frame_gen_why ? 'caution' : '')}>
            <${Switch} on=${c.frame_gen} disabled=${off} aria-label="Experimental frame generation" label="Experimental frame generation"
              onChange=${(v2) => set('frame_gen', v2)}/>
          <//>`}
          ${'pro' in c && html`<${Row} label="PS4 Pro mode" rec=${html`<${Rec} card=${c} id="pro" value=${c.pro} label=${rec.pro ? 'On' : 'Off'}/>`}>
            <${Switch} on=${c.pro} disabled=${off} aria-label="PS4 Pro mode" label="PS4 Pro mode"
              onChange=${(v2) => set('General.neo_mode', v2)}/>
          <//>`}
        </div>
      </section>
      <section class="sec su-sec">
        <h2>F9 overlay</h2>
        <div class="su-rows">
          <${Row} label="Overlay">
            <${Switch} on=${p.on} disabled=${off} aria-label="F9 overlay" label="Overlay" onChange=${(v2) => call('setup_perf', 'on', v2)}/>
          <//>
          ${p.on && html`<${PickRow} label="At the start"
            value=${p.view} options=${VIEWS} disabled=${off}
            onChange=${(v2) => call('setup_perf', 'view', v2)}/>`}
          ${p.on && html`<${Row} label="Show FPS">
            <${Switch} on=${p.fps} disabled=${off} aria-label="Show FPS" label="Show FPS"
              onChange=${(v2) => call('setup_perf', 'fps', v2)}/>
          <//>`}
        </div>
      </section>
    </div>
  </div>`;
}

// --- Controllers ------------------------------------------------------------------------------------------------------
const PAD_EVERY = 30000;
function padText(p, low) {
  const level = p.percent === null ? '' : `${p.percent}%`;
  if (p.state === 'full') return 'Full, plugged in';
  if (p.state === 'charging') return `${level} charging`;
  if (p.state === 'battery') return `${level} battery${p.percent <= low ? ', low' : ''}`;
  if (p.state === 'plugged') return 'Plugged in';
  if (p.state === 'asleep') return 'asleep';
  return 'Battery not reported';
}
const padState = (p, low) => (p.state === 'charging' || p.state === 'full' ? 'charging' : p.state === 'battery' ? (p.percent <= low ? 'low' : 'battery') : '');

function usePads() {
  const [pads, setPads] = useState([]);
  const look = () => { if (!document.hidden) call('setup_pads').then((d) => setPads(Array.isArray(d) ? d : [])); };
  useEffect(() => {
    let here = true;
    const run = () => { if (!document.hidden) call('setup_pads').then((d) => here && setPads(Array.isArray(d) ? d : [])); };
    run();
    const timer = setInterval(run, PAD_EVERY);
    window.addEventListener('focus', run);
    return () => { here = false; clearInterval(timer); window.removeEventListener('focus', run); };
  }, []);
  const wake = () => call('setup_pads', true).then((d) => setPads(Array.isArray(d) ? d : []));
  return { pads, wake, look };
}

function PadLines({ pads, s }) {
  if (!pads.length) return null;
  return html`<div class="su-pads">${pads.map((p, i) => html`<div key=${i} class="su-padline">
    <span class="su-rl">${i ? '' : 'Battery'}</span>
    <span style=${{ color: s.pad_colours[padState(p, s.pad_low)] || s.pad_defaults[padState(p, s.pad_low)] || '' }}>${p.name}${p.wireless ? ' (wireless)' : ''}: ${padText(p, s.pad_low)}</span>
  </div>`)}</div>`;
}

function PadMore({ s, pads, wake }) {
  const [draft, setDraft] = useState({});
  const rest = useRef({});
  const choose = (k, v) => {
    setDraft((d) => ({ ...d, [k]: v }));
    clearTimeout(rest.current[k]);
    rest.current[k] = setTimeout(() => call('setup_pad_colour', k, v), 300);
  };
  const reset = () => { Object.values(rest.current).forEach(clearTimeout); setDraft({}); padLevels(s.pad_low).forEach(([k]) => call('setup_pad_colour', k, '')); };
  const own = (k) => draft[k] || s.pad_colours[k] || s.pad_defaults[k];
  if (!pads.length) return null;
  return html`<div class="su-padmore">
    ${pads.map((p, i) => html`${p.state === 'asleep' ? html`<${Button} key=${`w${i}`} small onClick=${wake}
      title="Lets a wireless controller send its battery level now">Read level<//>` : null}`)}
    <div class="su-padpick">${padLevels(s.pad_low).map(([k, label]) => html`<label key=${k}>${label}
      <input type="color" class="emu-color" value=${own(k)} aria-label=${label} onChange=${(e) => choose(k, e.target.value)}/></label>`)}
      <${Button} small kind="ghost" disabled=${!Object.keys({ ...s.pad_colours, ...draft }).length} onClick=${reset}>Reset<//></div>
  </div>`;
}

function ControllersGroup({ s, pads, wake, view, setView }) {
  const none = !s.card || !!s.card.error;
  return html`<div class="su-panel" data-pad-group="setup-controllers" data-pad-list="setup-controllers">
    <div class="su-cols">
      <section class="sec su-sec">
        <h2>Controllers and keyboard</h2>
        <div class="su-rows">
          <div class="su-padbuttons">
            <${Button} small kind="ghost" className="su-padbtn" disabled=${none} onClick=${() => setView('pad')}>${PAD_ICON}Controllers…<//>
            <${Button} small kind="ghost" className="su-padbtn" disabled=${none} onClick=${() => setView('keys')}>${KEYS_ICON}Keyboard…<//>
          </div>
          <${PadLines} pads=${pads} s=${s}/>
        </div>
      </section>
    </div>
    ${view === 'pad' && html`<${Controllers} onClose=${() => setView(null)}/>`}
    ${view === 'keys' && html`<${Keyboard} onClose=${() => setView(null)}/>`}
  </div>`;
}

// --- App -------------------------------------------------------------------------------------------------------------
const onKey = (run) => (e) => {
  if (e.target === e.currentTarget && (e.key === ' ' || e.key === 'Enter')) { e.preventDefault(); e.stopPropagation(); run(); }
};

const APP_COLOUR_OPTIONS = [{ value: 'purple', label: 'Purple' }, { value: 'blue', label: 'Blue' }, { value: 'teal', label: 'Teal' },
  { value: 'slate', label: 'Slate' }, { value: 'plum', label: 'Plum' }];

function AppGroup({ s, r, colour, onColour }) {
  const f = s.franchise || { rows: [] };
  return html`<div class="su-panel" data-pad-group="setup-app" data-pad-list="setup-app">
    <div class="su-cols">
      <section class="sec su-sec">
        <h2>App</h2>
        <div class="su-rows">
          <${StepRow} className="su-appcolour" label="App colour" value=${colour}
            options=${APP_COLOUR_OPTIONS} onChange=${(v) => { onColour(v); setAppColour(v); }}/>
          <div class="su-rrow"><div class="su-rline"><span class="su-rl">Franchise copies</span>
            <span class="su-rc">${f.rows.length === 0 ? html`<span class="su-hint">None yet</span>` : html`<span class="su-hint">${f.rows.length} saved</span>`}</span></div></div>
          ${s.hide_play && s.hide_play.shown && html`<${Row} label="Hide Overtime">
            <${Switch} on=${s.hide_play.on} aria-label="Hide Overtime" label="Hide Overtime" onChange=${(on) => call('setup_hide_play', on)}/>
          <//>`}
          ${f.rows.length > 0 && html`<div class="su-flist" data-pad-list="franchise">${f.rows.map((x) => html`<div key=${x.id} class="su-frow">
            <span>${x.label}</span><span class="su-hint">${[x.when, x.size_text].filter(Boolean).join(' · ')}</span></div>`)}</div>`}
        </div>
      </section>
      <section class="sec su-sec">
        <h2>Roster you work on</h2>
        <div class="su-rows">
          <div class="su-rrow"><div class="su-rline"><span class="su-rl">Rosters</span>
            <span class="su-rc">${r.rows.length > 0 && html`<span class="su-count">${r.rows.length} saved</span>`}</span></div></div>
          ${r.rows.length === 0 ? html`<${Empty} small>${r.empty}<//>`
            : html`<div class="scroll su-rlist" data-pad-list="rosters"><div class="list su-list" role="radiogroup" aria-label="Your rosters">
            ${r.rows.map((x) => { const open = () => !x.open && call('rosters_open', x.id); return html`<div key=${x.id} class=${cls('su-row', x.open && 'sel')}
                role="radio" aria-checked=${x.open} tabindex="0" onClick=${open} onKeyDown=${onKey(open)}>
              <span class="su-dot"></span>
              <div class="main"><div class="su-name"><span class="n">${x.name}</span></div>
                ${x.problem && html`<div class="su-problem">${x.problem}</div>`}
                <div class="su-meta">${[x.place !== x.name && x.place, x.saved && `Saved ${x.saved}`].filter(Boolean).join(', ')}</div></div>
            </div>`; })}</div></div>`}
        </div>
      </section>
    </div>
  </div>`;
}

function PadColoursWindow({ s, onClose }) {
  const { pads, wake } = usePads();
  return html`<${Modal} title="Battery colours" onClose=${onClose} className="su-copy"
      buttons=${html`<${Button} kind="primary" big onClick=${onClose}>Close<//>`}>
    <p>The light on the controller follows its battery. Pick the colour for each level; changes apply straight away.</p>
    <${PadMore} s=${s} pads=${pads} wake=${wake}/>
  <//>`;
}

function CopyWindow({ roster, onClose }) {
  const [data, setData] = useState(null);
  const [to, setTo] = useState(null);
  useEffect(() => { call('setup_copy_targets', roster.id).then((d) => {
    setData(d || { error: 'The app did not answer.' });
    const first = d && d.targets && (d.targets.find((t) => t.id !== 'hajdeo-vram') || d.targets[0]);
    if (first) setTo({ build: first.id, slot: first.free || null });
  }); }, [roster.id]);
  const list = (data && data.targets) || [];
  const target = to && list.find((t) => t.id === to.build);
  const slot = target && target.slots.find((x) => x.id === to.slot);
  const go = () => { onClose(); call('setup_copy', roster.id, to.build, to.slot); };
  return html`<${Modal} title="Copy to another build" onClose=${onClose} className="su-copy"
      buttons=${html`<${Button} big onClick=${onClose}>Cancel<//>
        <${Button} kind="primary" big disabled=${!slot || !!data.blocked} onClick=${go}>${slot && slot.taken ? 'Write over it...' : 'Copy'}<//>`}>
    <p>Copy <b>${roster.name}</b>. The original stays where it is.</p>
    ${data && (data.error || data.blocked) && html`<p class="su-warn">${data.error || data.blocked}</p>`}
    ${data && data.unsaved > 0 && html`<p class="su-warn">Your ${data.unsaved} unsaved ${data.unsaved === 1 ? 'edit is' : 'edits are'} not in the copy. Save first to take them along.</p>`}
    ${list.length > 1 && html`<${Segmented} options=${list.map((t) => ({ value: t.id, label: t.name }))} value=${to && to.build}
      onChange=${(id) => setTo({ build: id, slot: list.find((t) => t.id === id).free || null })}/>`}
    ${target && html`<p class="sub">Slot in ${target.name}:</p>
      <div class="list" role="radiogroup" aria-label="Slots">${target.slots.map((x) => { const pick = () => setTo({ build: to.build, slot: x.id }); return html`<div key=${x.id}
          class=${cls('item', x.id === to.slot && 'sel')} role="radio" aria-checked=${x.id === to.slot} tabindex="0" onClick=${pick} onKeyDown=${onKey(pick)}>
        <div class="main"><div class="title">${x.label}</div>${x.taken && x.name && x.name !== 'Custom Roster' && html`<div class="sub">${x.name}</div>`}</div>
        <${Tag} tone=${x.taken ? 'caution' : 'good'}>${x.taken ? 'backed up, then replaced' : 'Free'}<//></div>`; })}</div>`}
  <//>`;
}

function VramWindow({ s, onClose }) {
  const v = s.vram;
  const now = s.build && s.build.game.folder;
  const [game, setGame] = useState(now || (v && v.games[0] && v.games[0].path) || '');
  const [settings, setSettings] = useState(!(v && v.ready));
  const [rosters, setRosters] = useState(false);
  const [error, setError] = useState('');
  if (!v) return null;
  const games = [...v.games];
  if (game && !games.some((g) => g.path === game)) games.push({ path: game, label: 'The folder in use' });
  const other = async () => {
    const reply = await call('pick_folder', game);
    const path = reply && reply.type ? window.prompt("The full path of NHL 24's game folder (with eboot.bin):", game) : reply && reply.path;
    if (path && path.trim()) setGame(path.trim());
  };
  const go = async () => {
    const r = await call('setup_vram', game, settings, rosters);
    if (r && r.error) setError(r.error); else onClose();
  };
  return html`<${Modal} title="Set up the Tallcedar-native build" onClose=${onClose} className="su-copy"
      buttons=${html`<${Button} big onClick=${onClose}>Cancel<//><${Button} kind="primary" big disabled=${!game || s.running || s.busy} onClick=${go}>Set it up<//>`}>
    <p>This is the Tallcedar-native build: HajDEO 0.9.5 with hilals 1.0.2 (DLSS, up to 144 FPS, PS4 Pro, Utah Mammoth, texture overrides)
      and our memory fix against the slowdown after a few games. Your other builds stay as they are.</p>
    <p>It has its own settings, rosters and saves. It uses a game folder you already have, so nothing large is copied.</p>
    <p class="sub">Game folder:</p>
    <div class="list" role="radiogroup" aria-label="Game folder">${games.map((g) => { const pick = () => setGame(g.path); return html`<div key=${g.path}
        class=${cls('item', g.path === game && 'sel')} role="radio" aria-checked=${g.path === game} tabindex="0" onClick=${pick} onKeyDown=${onKey(pick)}>
      <div class="main"><div class="title">${g.label}</div><${PathText} path=${g.path}/></div></div>`; })}</div>
    <p><${Button} small onClick=${other}>Another folder...<//></p>
    ${v.twin && html`<div class="check"><${Checkbox} on=${settings} onChange=${setSettings}>Copy the settings and controls of ${v.twin}<//></div>`}
    ${v.twin && v.rosters > 0 && html`<div class="check"><${Checkbox} on=${rosters} onChange=${setRosters}>Copy its ${v.rosters === 1 ? 'roster' : `${v.rosters} rosters`} too (the originals stay)<//></div>`}
    ${error && html`<p class="su-warn" role="alert">${error}</p>`}
  <//>`;
}

export function Modals() {
  const s = useSlice('setup');
  const [open, setOpen] = useState(null);
  windows.open = setOpen;
  useEffect(() => {
    const look = () => { if (!document.hidden && document.hasFocus()) call('setup_look'); };
    const timer = setInterval(look, LOOK);
    window.addEventListener('focus', look);
    return () => { clearInterval(timer); window.removeEventListener('focus', look); };
  }, []);
  const shut = () => setOpen(null);
  if (!open || !s) return null;
  if (open.padcolours) return html`<${PadColoursWindow} s=${s} onClose=${shut}/>`;
  return open.copy ? html`<${CopyWindow} roster=${open.copy} onClose=${shut}/>` : html`<${VramWindow} s=${s} onClose=${shut}/>`;
}

export default function Settings() {
  const s = useSlice('setup');
  const r = useSlice('rosters');
  const [group, setGroup] = useState('game');
  const [colour, setColour] = useState(readAppColour);
  const [view, setView] = useState(null);
  const { pads, wake } = usePads();
  const off = !!(s && (s.busy || s.running));
  const openRoster = r ? (r.rows.find((x) => x.open) || null) : null;
  const u = (s && s.utah) || {};
  const hasUtah = Boolean(u.installed || (u.colours && u.colours.applied));
  const has160 = Boolean(s && s.build && s.build.game && s.build.game.update === '01.60');
  const frows = (s && s.franchise && s.franchise.rows) || [];
  const copy = (roster) => openWindow({ copy: roster });
  const items = [];
  if (s && group === 'game') {
    if (hasUtah) items.push({ id: 'utah-restore', label: 'Restore stock Utah files', disabled: off,
      title: "Takes the Utah textures Overtime copied out of every build, puts back the files of yours it replaced, and undoes the Utah team colours in each game folder the update changed (through Suite backups). It does not put hilals' original nhl24.exe back. Your roster saves are not touched. Nothing applies Utah again until you press Apply Utah update to all builds.",
      run: () => call('setup_utah_restore') });
    if (has160) items.push({ id: 'utah-check', label: 'Check Utah colours', disabled: off,
      title: 'Reads the game files of every build and says whether the Utah team colours are in them. It changes nothing.',
      run: () => call('setup_utah_check') });
  }
  const buildItems = useBuildItems();
  if (s && group === 'game') items.push(...buildItems);
  if (s && group === 'controllers' && pads.length > 0) {
    items.push({ id: 'pad-colours', label: 'Battery colours...', disabled: off,
      run: () => openWindow({ padcolours: true }) });
    if (pads.some((p) => p.state === 'asleep')) items.push({ id: 'pad-read', label: 'Read battery level', disabled: off,
      title: 'Lets a wireless controller send its battery level now', run: () => wake() });
  }
  if (s && group === 'app') {
    if (openRoster) items.push({ id: 'roster-folder', label: 'Open roster folder', disabled: off,
      run: () => call('open_path', openRoster.folder) });
    if (openRoster && s.builds.length > 1) items.push({ id: 'roster-copy', label: 'Copy roster...', disabled: off,
      run: () => copy(openRoster) });
    frows.forEach((x) => items.push({ id: `franchise-${x.id}`, label: `Put back ${x.label}`, disabled: off,
      title: 'Copies the Franchise that is there now first, then puts this copy back',
      run: () => call('setup_franchise_put', x.id) }));
  }
  const pick = (id) => setGroup(id);
  useRegisterBar('setup', {
    main: html`<${Dropdown} which="main" glyph="L2" label="Group" value=${group}
      options=${GROUPS.map((g) => ({ value: g.id, label: g.label }))} onChange=${pick}/>`,
  });
  useRegisterMore('setup', items);
  if (!s || !r) return null;
  return html`<div class="su-wrap su" data-pad-group="setup">
    <div class="su-body" data-pad-list="setup-panel">
      ${group === 'game' && html`<${GameGroup} s=${s} view=${view} setView=${setView}/>`}
      ${group === 'picture' && html`<${PictureGroup} s=${s}/>`}
      ${group === 'performance' && html`<${PerformanceGroup} s=${s}/>`}
      ${group === 'controllers' && html`<${ControllersGroup} s=${s} pads=${pads} wake=${wake} view=${view} setView=${setView}/>`}
      ${group === 'app' && html`<${AppGroup} s=${s} r=${r} colour=${colour} onColour=${setColour}/>`}
    </div>
  </div>`;
}
