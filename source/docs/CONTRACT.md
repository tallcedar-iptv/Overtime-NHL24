# How the app is put together

For whoever builds a tab. The roster engine has its own contract: `docs/CORE24.md`.

Upstream's finished NHL 19 tabs are the model for look and behaviour. They are not in this tree; read them in the reference
clone (`overtime_roster/app/*_ctl.py`, `web/js/tabs/*.js`). This tree's `css/tabs/*.css` still holds their rules, so markup
with the same class names looks the same at once.

## Who owns which file

| Tab | Python (`overtime_roster/app/`) | Page (`overtime_roster/web/`) |
|---|---|---|
| **Setup** (`docs/SETUP.md`) | `setup_ctl.py`, `builds.py`, `configfile.py`, `emusettings.py`, `emuinput.py`, `launch.py`, `pcinfo.py`, `rostercopy.py`, `gpuinfo.py` | `js/tabs/setup.js`, `js/tabs/emusettings.js`, `css/tabs/setup.css` |
| **Patch** | `patch_ctl.py` (Game builds), `rosterupdate_ctl.py` (Roster update), `ghrelease.py` | `js/tabs/patch.js`, `css/tabs/patch.css` |
| **Roster** | `roster_ctl.py`, `roster_check.py`, `roster_trial.py`, `trade_ctl.py`, `newplayer_ctl.py`, `sheets_ctl.py`, `sheets_xlsx.py`, `session.py`, `save_ctl.py`, `myedits.py`, `teamlook.py` | `js/tabs/roster.js`, `js/tabs/roster-*.js`, `js/savebar.js`, `css/tabs/roster.css` |
| **Lines** | `lines_ctl.py` | `js/tabs/lines.js`, `css/tabs/lines.css` |
| **Strategy** | `strategy_ctl.py` | `js/tabs/strategy.js`, `css/tabs/strategy.css` |
| **Performance overlay (F9)** | reserved: the new package `overtime_roster/perf/`, and `overtime_roster/hud/` | its switch goes on Setup, through Setup's builder |
| **About: app updates** | `update_ctl.py` | `js/shell.js` (AboutWindow), `css/app.css` |

`nhl24_core/` and `tests/core24/` belong to the core's builder. Shared, changed only with care and additions at the end:
`controller.py`, `registry.py`, `shell.py`, `rail.py`, `jobs.py`, `paths.py`, `settings.py`, `net.py`, `durable.py`,
`procs.py`, `logs_ctl.py`, `about.py`, `window/`, `js/main.js`, `js/shell.js`, `js/rail.js`, `js/logs.js`, `js/ui.js`,
`js/bridge.js`, `js/store.js`, `css/app.css`, `css/look.css`, `css/tokens.css`.

A new dialog of a tab goes into that tab's files. A new file of the page must be added to `NEEDED` in `window/main.py`.

## A part: how Python answers the page

Each module in `registry.PARTS` has one class:

```python
from .registry import Part

class LinesCtl(Part):
    SLICES = {'lines': 'view'}             # slice name -> method that returns plain data (JSON)
    CALLS = {'lines_slot': 'slot'}         # call name -> method
    TAB = 'lines'                          # only for the part that draws a tab
    rail_unit = 'dressed'                  # the word over the rail's numbers (default 'players')

    def view(self):
        c = self.ctl
        with c.lock:                       # every look at the open roster is under the lock
            ...
```

- A **slice** is a tab's whole state. Say `ctl.changed('lines')` when it may be different; it is sent at most 25 times a
  second and only the newest counts. A slice must be quick: no disk search, no network.
- A **call** answers quickly. Return `None` (the page gets `{ok: true}`), a dict, or `{'error': text}`. Never raise for
  something the player did; an unexpected exception is logged and answered as an error. `controller.Busy` is answered and
  said on the Help bar for you.
- Call and slice names start with the part's name. A name claimed twice stops the app at the start.
- `tests/test_app.py` fails when the page uses a call or slice that does not exist.

Hooks a part may have (`registry.Part` says when each is called): `started()`, `shown()`, `hide()`, `follow(team)`,
`rail_number(team)`, `roster_changed()`, `build_changed()`, `drafts()`, `dirty(team)`.

## The Controller (`self.ctl`)

| | |
|---|---|
| `lock` | an RLock around the open roster and the picks |
| `builds` | the installs, below |
| `session` | the open roster, or `None`, below |
| `league`, `team` | the rail's pick: a league key (`'free'`: free agents) and a team number (`0`: free agents) |
| `player` | the player id picked on the Roster tab; `None` after another roster opens |
| `tab_name` | the tab in view |
| `prefs`, `remember(**kv)` | settings: read, write |
| `parts['roster']`, `shell`, `rail` | the other parts |
| `changed(*slices)`, `changed_all()` | push slices again |
| `say(text, tone='info', progress=None, amount=None)` | the Help bar's line. tone `info good caution bad`; progress 0..1, or `-1` for "running"; amount `'312 of 640 MB'` |
| `toast(text, tone='info')` | a note over the page that goes away after 5 seconds |
| `goto(tab)` | show another tab |
| `host.log(*lines)` | the Details drawer and `logs/app.log` |
| `busy` | what the running job does, or `None` |

### Jobs

```python
def work():                                       # in a background thread; take ctl.lock only where you need it
    for part, whole in download():
        self.ctl.say('Downloading...', 'info', part / whole, f'{part >> 20} of {whole >> 20} MB')
    return path
self.ctl.job('Downloading...', work, done=lambda path: ..., failed=lambda text: ..., expected=(ReleaseError,))
```

One job at a time: `job` raises `Busy` when another runs, and every tab's slice is pushed at its start and end so buttons
can grey out (`busy: bool(ctl.busy)`). `expected` lists exceptions whose text is already plain words; anything else is
written to `logs/error.log` and told as "Something went wrong". Without `failed` the text goes to the Help bar in red.
`done` runs after the busy flag is free, so it may start the next job. `with ctl.working(text):` holds the same flag around
work in your own thread.

### Questions

`ctl.shell.ask(title, [lines], [(label, answer, style)], {answer: function}, tone='')`. Styles: `primary`, `danger`,
`plain`. An answer without a function only closes the dialog. `ctl.shell.ask_unsaved('open the other roster', go=function)`
asks about unsaved edits first, or runs `go` at once when there are none.

### Settings

Keys in use: `build` (the picked id), `builds` (`{id: {root}}`, folders picked by hand), `rosters` (`{build id: slot}`, the
roster open last). Use one key per part for yours: `setup`, `patch`, `roster`, `lines`, `strategy`, `perf`.

Folders: `paths.app_dir('cache', ...)`, `'backups'`, `'logs'`. Each is made when asked for.

## `builds`: the two installs

`ctl.builds` (`builds.Builds`). **Read only**: it never writes into a build's folder. The builds are looked for only
inside the app's own folder (`builds._parents()`: the folder with `OvertimeNHL24.exe`, or the folder above `source` when
run from source); nothing above it is searched, see `docs/SETUP.md` "Where the builds are".

| | |
|---|---|
| `all()` | `[Build]` found, hilals first |
| `get(id)` | `Build` or `None` |
| `current` | the `Build` Play starts and whose saves are edited, or `None` |
| `pick(id)` | remember the pick only. From a tab use `ctl.pick_build(id)`: it asks about unsaved edits, closes the open roster and opens the other build's last one |
| `set_root(id, folder)` | a folder picked by hand, checked; `ValueError` in plain words. Then call `ctl.builds_changed()` |
| `refresh()` | look at the disk again (after an update). Then call `ctl.builds_changed()` |

**Build** (frozen): `id` (`'hilals'`, `'hajdeo'`, `'hajdeo-vram'`: the Tallcedar-native build, HajDEO v0.9.5 + hilals v1.0.2 + Utah Mammoth textures + our memory fix, in `emulator\dist`; it is the default build when it is there, `current` falls back to hilals then HajDEO), `label`, `root`, `exe`, `version` (`'1.0.2'`), `version_from` (`'exe'`:
the program's own file version; `'folder'`: the folder's name; `''`), `user_dir`, `config`, `save_dir`, `eboot` (`''`: no
game), `name` (`'hilals 1.0.2'`), `playable`, `as_dict()`. `builds.version_key(text)` compares versions.

A folder's name can be wrong about its version: an updated build keeps its old folder. Trust `version`.

`procs.game_running()` is true while any `nhl24.exe` runs; it raises `OSError` when Windows does not answer, and then
nothing may be written. `procs.clean_environment()` is the environment for a program you start.

**Saves, settings and shader caches stay apart for each build.**

Never start `nhl24.exe` to ask it something: even `--version` starts the emulator, which writes into its `user` folder.

### `launch` and `emusettings`

`launch.play_state(ctl)` -> `{can, text, why, running, progress?}` fills the green button; pressing it calls `setup_play`.
`running: True` also stops the moving background. `emusettings.read(build)` -> the `config.json` as a dict. To change a file in a
build's user folder go through `configfile.write`: it refuses while the game runs or when the file changed, and keeps copies.

On Windows a build uses the `user` folder beside its `nhl24.exe`, and `%APPDATA%\shadPS4` when there is none: it is never started
without one. `NHLPORT_USER_DIR` is read on Linux only.

What differs between the builds: hilals has `dlss_enabled`, `dlss_quality`, `dlss_sharpness`, `stretch_to_fill`,
`anisotropic_filtering`, `mip_lod_bias`, `vblank_frequency` 30 to 240; HajDEO has FSR / RCAS and 60 FPS only. Neither has DLSS 5
or frame generation. The game draws at 1920x1080 in both; "resolution" is the size it is scaled to, and the page must say so.

## `session`: the open roster

`ctl.session` is a `session.RosterSession` or `None`. It wraps the core's `Roster`.

| | |
|---|---|
| `roster` | the core's `Roster`. Read anything from it, under `ctl.lock`. Never call its editing methods, `undo` or `save` directly |
| `build_id`, `slot`, `folder` | where it is from |
| `label`, `name` | `'Custom Roster 2'`; the player's own name for it, or the label |
| `dirty`, `pending()` | `[{id, tab, team, message, undone}]`: what the next Save writes |
| `can_undo`, `can_redo` | |

### Changing it

```python
def slot(self, unit, ids):
    team = self.ctl.team
    made = self.ctl.edit(lambda r: r.set_lines(team, {unit: ids}), team=team)
    return made if 'error' in made else None
```

`ctl.edit(work, team=None, tab=None, slices=(), in_job=False)` is the only way to change the roster. `work(roster)` calls
**one** of the core's editing methods and returns its Edit. It runs under the lock, is one step for Undo, shows in My edits
with the tab's name and the team's code, says the Edit's message and logs its changes, and pushes `save`, `rail`, `roster`,
`lines`, `strategy` and your `slices`. It returns the Edit, or `{'error': text}` with nothing changed (already said on the
Help bar). While a job runs it refuses; a job's own edit passes `in_job=True`.

A long one (`preview_update`, `apply_update`) runs in a job. The Roster is not thread safe, so the job holds `ctl.lock` while it
runs and the team tabs wait; the Help bar does not (`ctl.say` takes no lock). Show progress with the `progress` callback.

Do not keep your own undo. Typed values that are not applied yet stay in your part or in the page: say so in `drafts()` and
`dirty(team)`, so Save asks before it leaves them out.

### Opening and saving (`save_ctl.py`)

| Call / slice | |
|---|---|
| slice `rosters` | `{rows: [{id, name, place, saved, folder, problem, open}], empty, busy}`: the current build's rosters |
| `rosters_open(slot)`, `rosters_refresh()` | asks about unsaved edits; opens as a job |
| slice `save` | `{roster: {id, name} or null, edits_count, edits, edits_open, can_undo, can_redo, mode, modes, name, button, busy}` |
| `save(draft)`, `save_mode('update' or 'new')`, `save_name(text)`, `edits_open(on)`, `edits_undo()`, `edits_redo()` | |

`parts['save'].save(draft, then=function)` runs `then` after a good save. `draft` is what the Roster card has typed and not
applied; it goes to `RosterCtl.apply_draft(draft)` first, which Roster's builder writes (return `{'error': ...}` to stop).
Until then no draft is ever sent. Saving goes through the core: backup to `backups`, write beside, read back, swap. When NHL 24
saved the roster meanwhile, the player is asked; when NHL 24 runs, nothing is written.

## The rail

Drawn once for the three team tabs. `follow(team)` tells the tab in view about a pick; another tab hears of it when it
is opened. `ctl.rail.chip(number)` -> `{id, code, name, colours}` for the page's `Code` chip; `ctl.rail.why()` -> why there is
nothing to show (`'Pick a roster in Setup first.'`), or `''`. `rail_number(team_row)` returns `{text, tone, tip}` in place of the
player count. Full names, codes outside the NHL and all colours come from `teamlook.py`, which keeps what the core's Team says.

## A tab's page

`js/tabs/<id>.js` exports:

| | |
|---|---|
| `default` | the component; props `active` and `go(tab id)`. Drawn the first time the tab shows, then kept |
| `tip` | the Help bar's line when there is no status (or `tip` in the slice) |
| `Modals` | optional: a component for the tab's dialogs, always mounted |
| `onKey(event)` | optional: the tab's own keys first; return true when used |
| `enter(slice)` | optional: `{label, run}` for Enter, shown on the Help bar, or `null` |

```js
import { html } from '../lib.js';                  // htm: html`<${Button} onClick=${f}>Text<//>`
import { useSlice } from '../store.js';            // const s = useSlice('lines')
import { call } from '../bridge.js';               // call('lines_slot', 'F', ids).then((reply) => ...)
import { Card, Panel, Button, Modal } from '../ui.js';
```

`style` is an object, never a string. `cardDraft.current` (`savebar.js`) holds the Roster card's typed values for Ctrl+S.
Keys taken by the window: Ctrl+Page Up / Down and Q / E (tabs), Ctrl+1 to 5, Ctrl+S, Alt+Up / Down (teams), D (Details), Escape.

## Look

Parts in `ui.js`: `Button Toggle Checkbox Segmented Card Panel Field Featured Keycap Tag Why Empty PathText ProgressBar
TextField Select Info Modal Table money`. Colours, fonts and sizes only from `tokens.css`. Class prefixes: `su-` and `emu-`
Setup, `gp-` Patch, `ro-` Roster, `ln-` Lines, `st-` Strategy. Red is for what can be pressed or is picked, green for on and good.
Only the dim behind a dialog may use `backdrop-filter`: the window draws without the graphics card. The window is never smaller
than 940 x 640; under 720 lines `#app` has the class `compact`.

Text: plain words, short, no button without a function, nothing about online play, no made-up numbers.

## The overlay (`hud/`, reserved for `perf/`)

`hud/` draws over the game: `native.Surface` is one click-through, never-activated window with GDI+ drawing (`surface.gfx`),
`native.register_hotkey` / `pump` give system-wide keys, `hud.game_rect()` finds NHL 24's window, `anim.py` and `cards.py` hold
easing, colours and fonts. One thread makes the windows, draws them and pumps their messages. Nothing starts it yet.
The F9 performance overlay (FPS, frame time, graphics card, memory, processor) goes into `overtime_roster/perf/` with its own
part in `registry.PARTS`. It must not slow the game or change its files.

## Network

Only `net.urlopen(net.request(url), timeout)`, which sends the User-Agent `overtime-nhl24` and nothing about the player. Never at the
app's start: only after the player opens Patch or presses a button. Addresses: `api.github.com` and GitHub's download hosts for
the builds, and inside the core those that `docs/CORE24.md` names under "Update to today's NHL". `tests/test_app.py` starts the app with every socket
watched; `tests/conftest.py` fails any test that reaches outside this PC.

## Running and testing

```
set OT24_HILALS_ROOT=<a made-up or copied build folder>
set OT24_HAJDEO_ROOT=<another, or a folder that does not exist>
set OT24_VRAM_ROOT=<the Tallcedar-native build, or a folder that does not exist>
set OT24_APP_DIR=<a folder for settings, logs and backups>
py -3.12 -m overtime_roster --browser            (--no-open prints the address only, --port N)
py -3.12 -m pytest -q
```

When any `OT24_..._ROOT` is set, only those are used and no real install is looked for. A made-up build is a folder
with `nhl24.exe` (any bytes), `bbport_dlss.dll` for hilals and the Tallcedar-native build, `tallcedar-native.txt` for the Tallcedar-native build (`hajdeo-vram`), `game\eboot.bin`, and copied saves in
`user\home\1000\savedata\CUSA37933`; `tests/fake_builds.py` has `make_build`, `tests/conftest.py` the fixture `two_builds`.
`tests/fake_core.py` stands in for an open roster; `tests/test_real_save.py` uses the real core when `OT24_TEST_SAVES` names a
folder with a copied `RosterCustom0`. Other switches: `OT24_DEVTOOLS=1` (the window's developer tools),
`OT24_GPU=1` (draw with the graphics card), `OT24_NO_WEBVIEW2=1` (use the browser).
