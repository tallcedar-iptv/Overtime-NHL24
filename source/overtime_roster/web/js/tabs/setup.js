// Setup: which NHL 24 build you play, how it looks and runs, and which roster you work on. Overtime's SetupTab for the two
// NHL 24 builds. Setup's builder owns this file and emusettings.js.
// Slices: `setup` (app/setup_ctl.py, docs/SETUP.md) and `rosters` (save_ctl.py; docs/CONTRACT.md "rosters").
// A control shows only when the build in use has it: the card leaves out what it does not (emusettings.card).
import { html, cls, useState, useEffect, useRef } from '../lib.js';
import { useSlice } from '../store.js';
import { call } from '../bridge.js';
import { Card, Button, PathText, Empty, Info, Modal, Segmented, Select, Switch, Checkbox, Tag } from '../ui.js';
import { GameSettings, Controllers, Keyboard, padLevels, GEAR_ICON, PAD_ICON, KEYS_ICON } from './emusettings.js';

export const tip = 'Pick the build you play and the roster you work on. Everything else follows them.';

const LOOK = 4000;          // ms between looks at what may change outside the app (the game, a settings file, memory)

// the window for copying a roster and the one that sets up the Tallcedar-native build; they are drawn over every tab (Modals)
const windows = { open: null };
const openWindow = (what) => windows.open && windows.open(what);

// --- 1 Where is NHL 24? ---------------------------------------------------------------------------------------------------
const WHERE_INFO = [
  { head: 'Find game', items: ["Pick the folder the game is in (the one with eboot.bin). All the builds play the game from that one folder; it is not copied.",
    'Each build keeps its own saves, settings and controls apart, in its own user folder.'] },
  { head: 'Get a build', items: ["Download hilals or HajDEO from its GitHub page into this app's folder. A build brings no game.",
    'Our Tallcedar-native build (HajDEO + hilals + Utah Mammoth + memory fix) is already in this folder and is the one picked first.',
    "Apply Utah update to all builds copies Overtime's bundled Utah textures (no download) into every hilals, HajDEO and Tallcedar-native build and, where a game has the 01.60 update, applies the Utah colours to it. On a hilals build whose game is APP_VER 01.00 and whose nhl24.exe is hilals' shipped v1.0.2 file, it also replaces that exe with our rebuilt hilals 1.0.2 (Utah rename on 01.00 and 01.60, pinned SHA-256, hilals' own file kept as nhl24.exe.hilals-1.0.2.stock); on 01.60 hilals' own exe is kept. Nothing is applied by itself: every build, Tallcedar-native included, gets the textures and colours only when you press this. Rosters are not touched."] },
  { head: 'Folders', items: ['Where the build, the game, its settings and its rosters are.',
    'Auto undoes a folder you picked.'] },
  { head: 'Memory', items: ['NHL 24 takes about 8 GB from Windows at its start. With little free, Windows uses the disk instead and the game slows down.',
    'If the game gets slow after a few games, close it and start it again: that gives the memory back.'] },
];

// Windows' folder picker; in a browser (no window to show it in) Python answers {type: true} and the path is typed
async function findGame(path) {
  const reply = await call('setup_find');
  if (!reply || !reply.type) return;
  const typed = window.prompt("The full path of NHL 24's game folder (with eboot.bin) or of a build (with nhl24.exe):", path || '');
  if (typed && typed.trim()) call('setup_find_set', typed.trim());
}

function Folders({ b, busy }) {
  const gone = b.folders.filter((f) => !f.path).length;
  const mine = b.folders.filter((f) => f.custom).length;
  return html`<details class="su-folders">
    <summary>Folders <span class=${cls('su-fsum', gone && 'caution')}>${[mine && `${mine} set by you`, gone && `${gone} not there yet`].filter(Boolean).join(', ') || 'all found'}</span></summary>
    <div class="su-fgrid">${b.folders.map((f) => html`<div key=${f.label} class=${cls('su-folder', !f.path && 'bad')}>
      <span class="su-fl">${f.label}</span>
      <${PathText} path=${f.path} unset="Not there yet"/>
      ${f.custom ? html`<${Button} small disabled=${busy} onClick=${() => call('setup_auto', f.key)} title="Undo the folder you picked">Auto<//>`
        : html`<span></span>`}
      <${Button} small disabled=${!f.path} onClick=${() => call('open_path', f.path)}>Open<//>
    </div>`)}</div>
  </details>`;
}

// What the Setup card says about the hilals build's nhl24.exe (setup slice utah.exe); nothing for missing/unknown
function utahExeNote(e) {
  if (!e || !e.state) return '';
  if (e.needs) return "Hilals nhl24.exe: hilals' own; Apply Utah update replaces it with the rebuilt 1.0.2 for APP_VER 01.00.";
  if (e.state === 'updated') return 'Hilals nhl24.exe: rebuilt 1.0.2 with the Utah rename (APP_VER 01.00 and 01.60).';
  if (e.state === 'stock' && e.version === '01.60') return "Hilals nhl24.exe: hilals' own (APP_VER 01.60, rename included).";
  if (e.state === 'stock') return `Hilals nhl24.exe: hilals' own, left as it is for APP_VER ${e.version || 'not known'}.`;
  if (e.state === 'other') return "Hilals nhl24.exe is not hilals' shipped 1.0.2 file; it is left as it is.";
  return '';
}

function WhereCard({ s }) {
  const b = s.build;
  const g = b && b.game;
  const off = s.busy || s.running;
  const version = g && g.folder && [g.version && `NHL 24 version ${g.version}`, g.update && `update ${g.update}`, g.region].filter(Boolean).join(', ');
  return html`<${Card} n="1" title="Where is NHL 24?" className="su-where"
      aside=${html`<${Info} title="Where is NHL 24?" sections=${WHERE_INFO}/>`}>
    <div class="card-body">
      <div class="row su-pathrow">
        <div class="su-paths"><div class="su-path"><span class="su-pl">Game</span>
          <${PathText} path=${g && g.folder} unset=${b ? 'Not found' : 'No NHL 24 build was found'}/></div></div>
        <${Button} kind=${g && g.folder ? 'ghost' : 'primary'} disabled=${off} onClick=${() => findGame(g && g.folder)}
          title="Pick the folder with eboot.bin, or a build's folder">Find game...<//>
      </div>
      ${b && html`<div class="su-meta su-vers"><span>${version || 'No game yet'}</span><span>${b.name}${b.id === 'hajdeo-vram' && b.version ? `, version ${b.version}` : ''}</span></div>`}
      ${(s.get || []).some((g) => !g.have) && html`<div class="su-get">
        <span class="su-gl">Get a build from GitHub:</span>
        ${s.get.filter((g) => !g.have).map((g) => html`<${Button} small disabled=${off} onClick=${() => call('setup_download', g.id)}
          title=${`${g.about}. The newest release is downloaded into this app's folder. The game is not copied: all builds play the one game folder.`}>Download ${g.name}<//>`)}
      </div>`}
      ${s.utah && s.utah.have && html`<div class="su-get su-utah">
        <span class="su-gl">Utah Mammoth:</span>
        <${Button} small disabled=${off} onClick=${() => call('setup_utah')}
          title="Puts the Utah Mammoth update into every hilals, HajDEO and Tallcedar-native build found here. It copies the Utah jersey, logo and menu pictures that come with Overtime into each build's texture_override folder (no download; a file of yours that it replaces is backed up first). Where a build's game has the 01.60 update, it also changes the Utah team colours (blue #4D88C0) in that game's databases and arena lighting file. For hilals only: when its game is version 01.00 and its nhl24.exe is hilals' original 1.0.2, that file is swapped for our rebuilt 1.0.2 (a download of about 60 MB; hilals' own file is kept as nhl24.exe.hilals-1.0.2.stock); otherwise hilals' nhl24.exe stays as it is. Nothing is applied by itself: every build, Tallcedar-native included, gets the textures and colours only when you press this button. Your roster saves are never changed. A build that cannot take part gets its own line in the message.">Apply Utah update to all builds<//>
        <${Button} small disabled=${off || (!s.utah.installed && !(s.utah.colours && s.utah.colours.applied))} onClick=${() => call('setup_utah_restore')}
          title="Takes the Utah textures Overtime copied out of every build, puts back the files of yours it replaced, and undoes the Utah team colours in each game folder the update changed (through Suite backups). It does not put hilals' original nhl24.exe back. Your roster saves are not touched. Nothing applies Utah again until you press Apply Utah update to all builds.">Restore stock Utah files<//>
        <${Button} small disabled=${off} onClick=${() => call('setup_utah_check')}
          title="Reads the game files of every build and says whether the Utah team colours are in them. It changes nothing.">Check Utah colours<//>
        <span class="small-note su-utah-in">${s.utah.in_builds && s.utah.in_builds.length
          ? (s.utah.out_builds && s.utah.out_builds.length
            ? `Utah textures are in: ${s.utah.in_builds.join(', ')}; not in: ${s.utah.out_builds.join(', ')}.`
            : `Utah textures are in: ${s.utah.in_builds.join(', ')}.`)
          : 'Utah textures are not in yet.'}</span>
        ${s.utah.installed && html`<span class="small-note">Applied${s.utah.tag && s.utah.tag !== 'local' ? ` ${s.utah.tag}` : ''}${s.utah.when ? ` (${s.utah.when})` : ''}: ${s.utah.textures} textures${s.utah.where && s.utah.where.length ? ` to ${s.utah.where.join(', ')}` : ''}.</span>`}
        ${s.utah.colours && s.utah.colours.applied && html`<span class="small-note">Utah team colours: applied${s.utah.colours.when ? ` (${s.utah.colours.when})` : ''}. Restore stock Utah files reverses this.</span>`}
        ${s.utah.colours && s.utah.colours.problem && html`<span class="small-note caution-text">Utah team colours were not changed: ${s.utah.colours.problem}</span>`}
        ${s.utah.exe && utahExeNote(s.utah.exe) && html`<span class="small-note">${utahExeNote(s.utah.exe)}</span>`}
      </div>`}
      ${b && html`<${Folders} b=${b} busy=${off}/>`}
      ${!b && html`<div class="su-state caution"><span class="su-st">No build yet: download hilals or HajDEO above, or press Find game and pick the folder of a build you already have.</span></div>`}
      ${s.problems.map((p) => html`<div key=${p.text} class=${cls('su-state', p.tone)} role=${p.stop ? 'alert' : undefined}><span class="su-st">${p.text}</span></div>`)}
      ${s.ram && s.ram_low && html`<div class="su-state caution"><span class="su-st">${s.ram}</span></div>`}
      <div class="su-state su-checkrow">
        ${s.running ? html`<span class="su-st info">NHL 24 is running. Settings can be changed when it is closed.</span>`
          : html`<span class="su-st">${b && !s.problems.some((p) => p.stop) ? 'Ready to play. ' : ''}${s.ram_low ? '' : s.ram}</span>`}
        <${Button} small disabled=${s.busy} onClick=${() => call('setup_refresh')}>Check again<//>
      </div>
    </div>
  <//>`;
}

// --- Boost performance ------------------------------------------------------------------------------------------------------
const BOOST_INFO = [
  { head: 'Build', items: ["Both builds are shadPS4, changed for NHL 24. Each has its own settings, rosters and saves.",
    'HajDEO: the steadier one. FSR, 60 FPS.', 'hilals: based on it, with DLSS, frame rates above 60, PS4 Pro mode and texture options.',
    { vram: 'Tallcedar-native build: HajDEO 0.9.5 with hilals 1.0.2 (DLSS, up to 144 FPS, PS4 Pro, Utah Mammoth, texture overrides) and our memory fix that gives graphics memory back in long sessions.' }] },
  { head: 'Output size', items: ['The size the picture is scaled to, not how finely the game draws. By itself NHL 24 draws at 1920 x 1080, as on the PS4.',
    'A larger size costs a little for the scaling only.'] },
  { head: 'Upscaler', items: ['How the game\'s picture is scaled up. Off: plain scaling. FSR: sharper edges, on any card.',
    { dlss: "DLSS: NVIDIA's, on RTX cards. The quality mode only tells DLSS how to work, not the size the game draws at. DLAA is meant for an output of 1920 x 1080." },
    'Sharpness: to the right is sharper. Too much gives bright edges.'] },
  { render: true, head: 'Render resolution', items: ['How finely the game draws. 720p is the lightest on the graphics card, 1080p is the game\'s own size.',
    'Automatic picks 720p for a card with 4 GB or less and 1080p for the rest. Nothing in the game folder is changed.'] },
  { need: 'fps', head: 'Frame rate', items: ['The most frames a second. Above 60 needs a fast processor. With uneven frames, try 60 or 90.'] },
  { head: 'V-Sync', items: ['On: no tearing, a little more delay. Off: the newest finished frame is shown, with little delay.'] },
  { need: 'frame_gen', head: 'Experimental frame generation', items: [
    "It works the graphics card much harder: an RTX 5050 laptop with 8 GB went to 99%. Use it with 12 GB or more of graphics memory, and leave it off if the game already runs well. NVIDIA frame generation adds frames between the game's own. It needs an RTX 40 or 50 card and NVIDIA's six files beside nhl24.exe; those six files do not come with Overtime.",
    'V-Sync goes off while it is on. It comes back as it was when you turn it off.'] },
  { need: 'pro', head: 'PS4 Pro mode', items: ['The game runs as on a PS4 Pro, with finer shadows and reflections. Experimental, and it needs plenty of graphics memory: leave it off on a card with 8 GB or less if the game slows down.'] },
  { need: 'lod', head: 'Textures', items: ['Subtle and Sharp show more detail on jerseys and ice. Sharp can shimmer.', '16x filtering keeps ice and boards sharp at an angle.'] },
  { head: 'F9 overlay', items: ['F9 in the game shows FPS, graphics card, memory and more: off, compact, detailed.',
    "FPS comes from the emulator's own log. Show FPS turns that log on for the game with the variables shown there. It writes about 50 MB an hour; the file starts again with every game.",
    'With Display on Fullscreen the overlay can stay hidden. Borderless shows it.'] },
];
function boostInfo(s) {
  const c = s.card || {};
  const has = { vram: s.builds.some((b) => b.value === 'hajdeo-vram'), dlss: c.upscalers && c.upscalers.some((u) => u.value === 'dlss') };
  return BOOST_INFO.filter((x) => (!x.need || x.need in c) && (!x.render || s.render)).map((x) => ({ head: x.head,
    items: x.items.map((t) => (typeof t === 'string' ? t : Object.entries(t).map(([k, v]) => has[k] && v)[0])).filter(Boolean) }));
}

// 0 to 1000 as a percentage; written once the slider is let go
function Sharpness({ sharp, off, onSet }) {
  const [now, setNow] = useState(sharp.value);
  const held = useRef(false);
  useEffect(() => { if (!held.current) setNow(sharp.value); }, [sharp.value, sharp.id]);
  const done = () => { if (!held.current) return; held.current = false; if (now !== sharp.value) onSet(sharp.id, sharp.flip ? 1000 - now : now); };
  return html`<span class="emu-slider su-sharp"><input type="range" min="0" max="1000" step="10" value=${now} disabled=${off || sharp.off}
      aria-label="Sharpness" onInput=${(e) => { held.current = true; setNow(Number(e.target.value)); }}
      onPointerUp=${done} onKeyUp=${done} onBlur=${done}/><b>${Math.round(now / 10)} %</b></span>`;
}

function Row({ label, title, note, tone, wide, children }) {
  return html`<div class=${cls('su-state su-res', wide && 'su-wide')} title=${title}><span class="su-st">${label}</span>${children}</div>
    ${note && html`<div class=${cls('su-news', tone)}>${note}</div>`}`;
}

function RenderRow({ r, off }) {
  return html`<${Row} label="Render resolution" note=${r.note}>
      <${Segmented} options=${r.options} value=${r.value} disabled=${off} onChange=${(v) => call('setup_render', v)}/><//>
    <${Row} label="Weaker PC">
      ${r.weaker ? html`<${Button} small disabled=${off} onClick=${() => call('setup_weaker_undo')}>Put my settings back<//>`
        : html`<${Button} small disabled=${off} onClick=${() => call('setup_weaker')}>Settings for a weaker PC<//>`}<//>`;
}

function Choices({ c, r, off }) {
  const set = (id, v) => call('setup_set', id, v, c.rev);
  return html`
    <${Row} label="Output size" note=${html`The game draws at ${r ? r.drawn : '1920 x 1080'} and is scaled to ${c.mode === 'window' ? `this size (${c.size.replace('x', ' x ')})` : 'your screen'}.${c.size_note && html` <span class=${c.size_tone}>${c.size_note}</span>`}`}>
      <${Segmented} options=${c.sizes} value=${c.size} disabled=${off} onChange=${(v) => set('size', v)}/><//>
    <${Row} label="Display">
      <${Segmented} options=${c.modes} value=${c.mode} disabled=${off} onChange=${(v) => set('mode', v)}/>
      <span class="su-every" title=${c.frame_gen ? 'Frame generation keeps V-Sync off' : c.present === 'Immediate' ? 'Present mode is Immediate (Game settings): frames can tear' : 'On: no tearing, a little more delay'}>
        <${Switch} on=${c.vsync} disabled=${off || c.frame_gen} onChange=${(v) => set('vsync', v)}>V-Sync<//></span><//>
    ${'frame_gen' in c && html`<${Row} label="Experimental frame generation" wide
      note=${c.frame_gen_note} tone=${c.frame_gen_why ? 'caution' : ''}>
      <${Switch} on=${c.frame_gen} disabled=${off || (!c.frame_gen && !!c.frame_gen_why)} label="Experimental frame generation"
        onChange=${(v) => set('frame_gen', v)}>${c.frame_gen ? 'On' : 'Off'}<//><//>`}
    ${'fps' in c && html`<${Row} label="Frame rate"><${Segmented} options=${c.rates} value=${c.fps} disabled=${off}
      onChange=${(v) => set('GPU.vblank_frequency', v)}/><//>`}
    <${Row} label="Upscaler" note=${c.dlss_why} tone="caution">
      <${Segmented} options=${c.upscalers} value=${c.upscaler} disabled=${off} onChange=${(v) => set('upscaler', v)}/><//>
    ${c.qualities && html`<${Row} label="DLSS quality"><${Segmented} options=${c.qualities} value=${c.quality} disabled=${off}
      onChange=${(v) => set('GPU.dlss_quality', v)}/><//>`}
    ${c.sharp && html`<${Row} label="Sharpness" note=${c.sharp.off && 'ReShade does the sharpening (Game settings, Graphics).'}>
      <${Sharpness} sharp=${c.sharp} off=${off} onSet=${set}/><//>`}
    ${'lod' in c && html`<${Row} label="Textures"><${Segmented} options=${c.lods} value=${c.lod} disabled=${off}
        onChange=${(v) => set('GPU.mip_lod_bias', v)}/>
      <span class="su-every"><${Switch} on=${c.aniso} disabled=${off} onChange=${(v) => set('GPU.anisotropic_filtering', v)}>16x filtering<//></span><//>`}
    ${('stretch' in c || 'pro' in c) && html`<${Row} label="Picture">
      ${'stretch' in c && html`<span title="No black bars on a screen that is not 16:9, but shapes get wider or taller">
        <${Switch} on=${c.stretch} disabled=${off} onChange=${(v) => set('GPU.stretch_to_fill', v)}>Stretch to fill<//></span>`}
      ${'pro' in c && html`<span class="su-every" title="Experimental: finer shadows and reflections, needs more graphics memory">
        <${Switch} on=${c.pro} disabled=${off} onChange=${(v) => set('General.neo_mode', v)}>PS4 Pro mode<//></span>`}<//>`}`;
}

const VIEWS = [{ value: 'off', label: 'Off', title: 'Hidden until you press F9' }, { value: 'compact', label: 'Compact' }, { value: 'detailed', label: 'Detailed' }];

function OverlayRow({ s }) {
  const p = s.perf;
  return html`<${Row} label="F9 overlay" note=${p.on && (p.fps ? html`The game starts with <code>${s.perf_env.join(' ')}</code> for the FPS.` : 'Without FPS: the game starts as its own launcher starts it.')}>
    <${Switch} on=${p.on} label="F9 overlay" onChange=${(v) => call('setup_perf', 'on', v)}/>
    ${p.on && html`<span class="su-every su-view">At the start</span><${Segmented} options=${VIEWS} value=${p.view} onChange=${(v) => call('setup_perf', 'view', v)}/>
      <span class="su-every"><${Switch} on=${p.fps} onChange=${(v) => call('setup_perf', 'fps', v)}>Show FPS<//></span>`}
  <//>`;
}

const PAD_EVERY = 30000;                      // ms between looks at the controllers' batteries
function padText(p, low) {
  const level = p.percent === null ? '' : `About ${p.percent}%`;
  if (p.state === 'full') return 'Full, plugged in';
  if (p.state === 'charging') return level ? `${level}, charging` : 'Charging';
  if (p.state === 'battery') return `${level}, on battery${p.percent <= low ? '. Charge it soon' : ''}`;
  if (p.state === 'plugged') return 'Plugged in';
  if (p.state === 'asleep') return 'level not sent yet';
  return 'Battery level not reported';
}

const padState = (p, low) => (p.state === 'charging' || p.state === 'full' ? 'charging' : p.state === 'battery' ? (p.percent <= low ? 'low' : 'battery') : '');

function PadRows({ colours, defaults, low }) {
  const [pick, setPick] = useState(false);
  const [draft, setDraft] = useState({});     // the colour being dragged: shown at once, saved when it rests
  const rest = useRef({});
  const choose = (k, v) => {
    setDraft((d) => ({ ...d, [k]: v }));
    clearTimeout(rest.current[k]);
    rest.current[k] = setTimeout(() => call('setup_pad_colour', k, v), 300);
  };
  const reset = () => { Object.values(rest.current).forEach(clearTimeout); setDraft({}); padLevels(low).forEach(([k]) => call('setup_pad_colour', k, '')); };
  const [pads, setPads] = useState([]);
  useEffect(() => {
    let here = true;
    const look = () => { if (!document.hidden) call('setup_pads').then((d) => here && setPads(Array.isArray(d) ? d : [])); };
    look();
    const timer = setInterval(look, PAD_EVERY);
    window.addEventListener('focus', look);
    return () => { here = false; clearInterval(timer); window.removeEventListener('focus', look); };
  }, []);
  const own = (k) => draft[k] || colours[k] || defaults[k];
  const wake = () => call('setup_pads', true).then((d) => setPads(Array.isArray(d) ? d : []));
  if (!pads.length) return null;
  return html`${pads.map((p, i) => html`<div key=${i} class="su-state su-pad"><span class="su-st">${i ? '' : 'Battery'}</span>
      <span style=${{ color: own(padState(p, low)) }}>${p.name}${p.wireless ? ' (wireless)' : ''}: ${padText(p, low)}</span>
      ${i === 0 && html`<${Button} small kind="ghost" onClick=${() => setPick(!pick)}>${pick ? 'Done' : 'Colours'}<//>`}
      ${p.state === 'asleep' && html`<${Button} small onClick=${wake} title="Over Bluetooth a PlayStation controller sends its battery level only after a program asks. NHL 24 asks when it runs. Until the controller is turned off, a few older games may not read it right.">Read level<//>`}</div>`)}
    ${pick && html`<div class="su-state su-pad su-padpick"><span class="su-st"></span>
      ${padLevels(low).map(([k, label]) => html`<label key=${k}>${label}
        <input type="color" class="emu-color" value=${own(k)} onChange=${(e) => choose(k, e.target.value)}/></label>`)}
      <${Button} small kind="ghost" disabled=${!Object.keys({ ...colours, ...draft }).length} onClick=${reset}>Reset<//></div>`}`;
}

function BoostCard({ s }) {
  const [view, setView] = useState(null);     // 'game' | 'pad' | 'keys': the open settings window
  const c = s.card;
  const v = s.vram;
  const off = s.busy || s.running;
  const shut = () => setView(null);
  const none = !c || !!c.error;
  return html`<${Card} title="Boost performance" className="su-boost"
      aside=${html`<${Info} title="Boost performance" sections=${boostInfo(s)}/>`}>
    <div class="card-body">
      ${s.builds.length === 0 ? html`<${Empty} small>No NHL 24 build was found beside this app.<//>` : html`
      <div class="su-state su-build"><span class="su-st">Build</span>
        <${Select} className="su-buildpick" options=${s.current ? s.builds : [{ value: '', label: 'Pick a build' }, ...s.builds]} value=${s.current || ''} disabled=${off}
          title=${(s.builds.find((b) => b.value === s.current) || {}).title} onChange=${(id) => id && id !== s.current && call('setup_build', id)}/>
        ${v && html`<${Button} small kind=${v.ready ? 'ghost' : 'primary'} disabled=${off} onClick=${() => openWindow({ vram: true })}>${v.ready ? 'Set up again' : 'Set it up'}<//>`}
      </div>
      ${s.build && html`<div class="su-news">${s.build.about}. It has its own settings, rosters and saves.</div>`}
      ${c && c.error && html`<div class="su-state bad"><span class="su-st">${c.error}</span></div>`}
      ${v && html`<${Row} label="Memory fix" note="On passes NHLPORT_VRAM_GC=1 to the Tallcedar-native build; Off passes 0 to compare without it (superseded-image reclaim and the backported tiled-image download-back GC are turned off; other fork features still run).">
        <${Switch} on=${v.gc} disabled=${off} onChange=${(on) => call('setup_vram_gc', on)}>Give graphics memory back<//><//>`}
      ${!none && html`<${Choices} c=${c} r=${s.render} off=${off}/>`}
      ${!none && s.render && html`<${RenderRow} r=${s.render} off=${off}/>`}
      <${OverlayRow} s=${s}/>
      ${s.hide_play && s.hide_play.shown && html`<${Row} label="Overtime window" note="It comes back when the game closes.">
        <${Switch} on=${s.hide_play.on} onChange=${(on) => call('setup_hide_play', on)}>Hide Overtime while you play<//><//>`}
      <div class="su-state su-emu"><span class="su-st">Settings</span>
        <${Button} small disabled=${none} onClick=${() => setView('game')}>${GEAR_ICON}Game settings<//>
        <${Button} small disabled=${none} onClick=${() => setView('pad')}>${PAD_ICON}Controllers<//>
        <${Button} small disabled=${none} onClick=${() => setView('keys')}>${KEYS_ICON}Keyboard<//>
      </div>
      <${PadRows} colours=${s.pad_colours} defaults=${s.pad_defaults} low=${s.pad_low}/>`}
    </div>
    ${view === 'game' && html`<${GameSettings} onClose=${shut}/>`}
    ${view === 'pad' && html`<${Controllers} onClose=${shut}/>`}
    ${view === 'keys' && html`<${Keyboard} onClose=${shut}/>`}
  <//>`;
}

// --- Franchise copies ------------------------------------------------------------------------------------------------------------
const FRANCHISE_INFO = [
  { head: 'Franchise copies', items: ['A copy is made before Play when a Franchise saved in NHL 24 has changed. The newest 10 of each are kept.',
    'Put back copies the Franchise that is there now first, so you can put that one back in turn. Close NHL 24 first.'] },
];

function FranchiseCard({ s }) {
  const f = s.franchise || { rows: [] };
  return html`<${Card} title="Franchise copies" className="su-franchise"
      aside=${html`<${Info} title="Franchise copies" sections=${FRANCHISE_INFO}/>`}>
    <div class="card-body">
      ${f.rows.length === 0 ? html`<${Empty} small>No Franchise copies yet. They are made when you press Play.<//>`
        : html`<div class="list su-flist">${f.rows.map((x) => html`<div key=${x.id} class="su-state su-frow">
          <div class="su-fmain"><div class="su-fname">${x.label}</div>
            <div class="su-meta">${[x.when, x.size_text].filter(Boolean).join(' · ')}</div></div>
          <${Button} small disabled=${s.busy || s.running}
            title=${s.running ? 'Close NHL 24 first' : 'Copies the Franchise that is there now first, then puts this copy back'}
            onClick=${() => call('setup_franchise_put', x.id)}>Put back<//>
        </div>`)}</div>`}
    </div>
  <//>`;
}

// --- 2 Which roster do you work on? ---------------------------------------------------------------------------------------------
const ROSTER_INFO = [
  { head: 'Your rosters', items: ['The custom rosters saved in the build you picked. Click one to work on it: Roster, Lines, Strategy and Patch change that one.',
    'Make a new one in NHL 24 under Customize Rosters, or here with Save as a new roster.'] },
  { head: 'Copy to another build', items: ['Each build has its own rosters. Copy puts one into a slot you pick; the original stays.', 'A roster that is in that slot goes to the backups folder first.'] },
];
const onKey = (run) => (e) => {
  if (e.target === e.currentTarget && (e.key === ' ' || e.key === 'Enter')) { e.preventDefault(); e.stopPropagation(); run(); }
};

function Rosters({ s, r }) {
  const others = s.builds.some((b) => b.value !== s.current);
  return html`<${Card} n="2" title="Which roster do you work on?" grow className="su-rosters"
      aside=${html`<${Info} title="Which roster do you work on?" sections=${ROSTER_INFO}/>`}>
    <div class="card-body fill">
      ${r.rows.length > 0 && html`<div class="su-room good"><span class="su-count">${r.rows.length} saved</span>
        <span class="su-room-text">${s.build ? `in ${s.build.name}` : ''}</span></div>`}
      ${r.rows.length === 0 ? html`<${Empty}>${r.empty}<//>`
        : html`<div class="scroll su-rlist"><div class="list su-list" role="radiogroup" aria-label="Your rosters">
        ${r.rows.map((x) => { const open = () => !x.open && call('rosters_open', x.id); return html`<div key=${x.id} class=${cls('su-row', x.open && 'sel')}
            role="radio" aria-checked=${x.open} tabindex="0" onClick=${open} onKeyDown=${onKey(open)}>
          <span class="su-dot"></span>
          <div class="main"><div class="su-name"><span class="n">${x.name}</span></div>
            ${x.problem && html`<div class="su-problem">${x.problem}</div>`}
            <div class="su-meta">${[x.place !== x.name && x.place, x.saved && `Saved ${x.saved}`].filter(Boolean).join(', ')}</div></div>
          <div class="su-acts" onClick=${(e) => e.stopPropagation()}>
            <${Button} small onClick=${() => call('open_path', x.folder)}>Open folder<//>
            ${others && !x.problem && html`<${Button} small disabled=${s.busy || s.running} title=${s.running ? 'Close NHL 24 first' : 'Copy this roster to another build'}
              onClick=${() => openWindow({ copy: x })}>Copy...<//>`}
          </div>
        </div>`; })}</div></div>`}
    </div>
  <//>`;
}

function CopyWindow({ roster, onClose }) {
  const [data, setData] = useState(null);
  const [to, setTo] = useState(null);         // {build, slot}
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
        <${Tag} tone=${x.taken ? 'caution' : 'good'}>${x.taken ? 'In use: backed up, then replaced' : 'Free'}<//></div>`; })}</div>`}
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
    ${v.twin && html`<${Checkbox} on=${settings} onChange=${setSettings}>Copy the settings and controls of ${v.twin}<//>`}
    ${v.twin && v.rosters > 0 && html`<${Checkbox} on=${rosters} onChange=${setRosters}>Copy its ${v.rosters === 1 ? 'roster' : `${v.rosters} rosters`} too (the originals stay)<//>`}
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
  return open.copy ? html`<${CopyWindow} roster=${open.copy} onClose=${shut}/>` : html`<${VramWindow} s=${s} onClose=${shut}/>`;
}

export default function Setup() {
  const s = useSlice('setup');
  const r = useSlice('rosters');
  if (!s || !r) return null;
  return html`<div class="columns su"><div class="col"><${WhereCard} s=${s}/><${BoostCard} s=${s}/><${FranchiseCard} s=${s}/></div>
    <div class="col"><${Rosters} s=${s} r=${r}/></div></div>`;
}
