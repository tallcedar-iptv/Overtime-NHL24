# How the app is put together

For whoever builds a tab. The roster engine has its own contract: `docs/CORE24.md`.

Upstream's finished NHL 19 tabs are the model for look and behaviour. They are not in this tree; read them in the reference
clone (`overtime_roster/app/*_ctl.py`, `web/js/tabs/*.js`). This tree's `css/tabs/*.css` still holds their rules, so markup
with the same class names looks the same at once.

## Who owns which file

| Tab | Python (`overtime_roster/app/`) | Page (`overtime_roster/web/`) |
|---|---|---|
| **Setup** (`docs/SETUP.md`) | `setup_ctl.py`, `builds.py`, `configfile.py`, `emusettings.py`, `emuinput.py`, `padbattery.py`, `launch.py`, `pcinfo.py`, `rostercopy.py`, `gpuinfo.py` | `js/tabs/setup.js`, `js/tabs/emusettings.js`, `css/tabs/setup.css` |
| **Patch** | `patch_ctl.py` (Game builds), `rosterupdate_ctl.py` (Roster update + Ratings Model), `prospectupdate_ctl.py`, `ages_ctl.py` (Franchise ages), `ghrelease.py` | `js/tabs/patch.js`, `css/tabs/patch.css` |
| **Roster** | `roster_ctl.py`, `roster_check.py`, `roster_trial.py`, `trade_ctl.py`, `newplayer_ctl.py`, `sheets_ctl.py`, `sheets_xlsx.py`, `session.py`, `save_ctl.py`, `myedits.py`, `teamlook.py`, `franchise_ctl.py` | `js/tabs/roster.js`, `js/tabs/roster-*.js` (Franchise view: `roster-franchise.js`), `js/savebar.js`, `css/tabs/roster.css` |
| **Lines** | `lines_ctl.py` | `js/tabs/lines.js`, `css/tabs/lines.css` |
| **Strategy** | `strategy_ctl.py` | `js/tabs/strategy.js`, `css/tabs/strategy.css` |
| **Mods** (`docs/CONTRACT.md` "Mods") | `mods_ctl.py`, `mods_pkg.py`, `mods_engine.py`, `mods_scan.py`, `mods_part.py`, `mods_own.py`, `putback_ctl.py` | `js/tabs/mods.js`, `js/putback.js`, `css/tabs/mods.css` (prefix `md-`; `pb-` in `app.css`) |
| **Suite** (`docs/CONTRACT.md` "Suite", "Tuner") | `suite_ctl.py`, `suite_*.py`, `mods_pkg.py`; the Tuner page: `tuner_ctl.py`, `tuner.py`, `tuner_scan.py` | `js/tabs/suite.js`, `js/tabs/suite-*.js`, `js/tabs/jersey-view.js`, `css/tabs/suite.css` (prefix `cm-`) |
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
`rail_number(team)`, `roster_changed()`, `build_changed()`, `drafts()`, `dirty(team)`, `idle()` (no job runs now,
after a job's done/failed; a part may start one it waited to start).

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
work in your own thread. A thread that reads game files beside the jobs (the look behind Suite's list of changes) holds `ctl.reading`
and gives up when `busy` is set; `job` waits for that lock before its work starts, because Windows does not replace a file that is open.

### Questions

`ctl.shell.ask(title, [lines], [(label, answer, style)], {answer: function}, tone='')`. Styles: `primary`, `danger`,
`plain`. An answer without a function only closes the dialog. `ctl.shell.ask_unsaved('open the other roster', go=function)`
asks about unsaved edits first, or runs `go` at once when there are none.

### Settings

Keys in use: `build` (the picked id), `builds` (`{id: {root}}`, folders picked by hand), `rosters` (`{build id: slot}`, the
roster open last). Use one key per part for yours: `setup`, `patch`, `roster`, `lines`, `strategy`, `rosterupdate`, `mods`,
`suite`, `perf`, `jerseys_added`, `pad_colours` (the colours of the battery line, and of the light on the controller where it follows the battery: `battery`, `low`, `charging`). The `rosterupdate` key also keeps `mode` (`'roster' | 'ratings'`). The `prospectupdate` key keeps `enabled`, `csv_folder`, `board_order`, `board_certainty` and `board_rights` (`board_rights` is on by default, the other two off; they change only what the next Check plans). The per-slot rating bases (`{start, prior_g, written, league}`) are no longer in settings.json: they are in `rosterupdate/bases.json` in the app's folder, keyed `<build>/<slot>` (a roster copied to another slot starts without anchors), and moved there from an old settings.json at start. settings.json is written compact, and `ctl.remember` writes it outside `ctl.lock` (an older snapshot never replaces a newer one); `ctl.flush_prefs()` makes sure the newest is on disk (tests that restart the controller call it). The `suite` key keeps paths and short strings only:
`page`, `tex_mod`, `scorebug_style`, `scorebug_away`, `scorebug_home`, `oodle`, `style_dir`, `pkg_modded`,
`pkg_stock`, `pkg_output`, `pkg_name`, `pkg_version`, `pkg_notes`, `update_source`, `update_kind`,
`update_backup`, `update_installed` (persisted rollback state; paths/roots only, never file contents).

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

## Franchise view under Roster (`franchise_ctl.py`, `roster-franchise.js`)

Roster's top switch (`franchise_view('roster' | 'franchise')`) shows the Franchise view in the same tab;
`FranchiseCtl` has slice `franchise` and no `TAB`. The list reads every `BeAGM<n>` folder of the current build with
`franchise.save_info`: own saves (`IsBackup` false) come first newest first, named `Franchise Mode <n+1> · <club> · <date>`;
the game's backups follow newest first, labelled `Backup of Franchise Mode <CurrentSaveId+1> · <date>`; an unreadable save
stays in the list as `BeAGM<n> · unreadable` with a one-sentence `problem`. Opening picks the newest readable own save by
default (a backup only when there is no own save), then reads a copy of only `DATA` and `INDEX` from that folder, under
`paths.CACHE/franchise`, with the core's `franchise.open_folder`; the save folder itself is never written, and the copy is
removed on another open, a build change and `shutdown`. Leftover `view-*` and
`copy-*` folders from a killed run are cleaned at startup, before each open and on shutdown. The slice: `view`,
`saves` (`{slot, label, modified_text, backup, backup_of, club, problem}`), `loaded`, `busy`, `slot`, `season`, `clubs` (`{number, name}` by name), `club`, `scope`, `scopes` (`club`,
`prospects`, `rights`), `query`, `count`, `rows_key`, `warning`, `problem`, `changes` (`[{index, name, old, new, fields}]`
staged in memory, never written to the source), `saving` (a save job runs), `saved_slot` (the new slot just written); no
app folder path is sent to the page. Pressing Franchise while another job runs waits for it, then opens the newest save
(the slice says busy meanwhile); changing build drops the view back to Roster and removes the copy. Calls:
`franchise_list`, `franchise_open(slot)` (a job; a failure keeps the old view and one sentence), `franchise_pick_club(number)`
(clears the search, keeps the scope), `franchise_search(text, scope)` (every word in the player's name over all clubs,
`roster_ctl.norm`), `franchise_rows()` -> `{key, rows}` for `rows_key`, `franchise_export(folder=None)` -> opens the folder
picker or takes a typed folder; writes every player to a UTF-8 CSV with `free_path`/`durable.replace`, refuses folders
inside a build, and never touches a save; `franchise_change(index, years, amount, rights)` validates with
`franchise.check_edit` and stages one complete change for that player (`rights` is a club number 1..32 or `None`, `amount`
dollars in $5,000 steps); `franchise_drop_change(index)` removes a staged change; staged changes count as typed work (`drafts()` says
`N Franchise change(s) not saved yet.`), so closing and switching build ask first, and `franchise_open(slot)` asks before
replacing them; `franchise_save_copy()` (a job) writes
only a new copy: it stages the save folder under `paths.CACHE/franchise/copy-*`, packs with
`franchise.pack_edits(fr, edits, name)`, patches `sce_sys/param.sfo` (`codec.patch_sfo({'SAVEDATA_DIRECTORY': name,
'MAINTITLE': slots.franchise_title(name)})`), writes `NAME`, then puts it into the lowest free `BeAGM<n>`
(`slots.FRANCHISE_SLOTS`, 0..14; `BeAGM15` and up are backups) with `slots.put_franchise_copy` and `franchise.verify_copy` as its verify step
(checking the INDEX name, save-info JSON and `MAINTITLE`/`SAVEDATA_DIRECTORY` on disk); it refuses while NHL 24 runs, when the source's `DATA`/`INDEX` no longer equal `fr.raw` (`This Franchise was played
since you opened it. Open it again first.`), when the slots are full, when nothing is staged, and when a change or the
round trip is not understood; failure keeps the staged changes and leaves the source untouched; success clears `changes`, sets
`saved_slot`, refreshes `saves`, and says `Saved as <slot>.` The page's `Save as a copy` dialog says `This is new. Your own
Franchise stays as it is.` Rows carry facts `{value, how}` / `{name, how}`; `sure` plain, `likely` a quiet dotted value with
`Info` (`?`), `unknown` shown `-`. While NHL 24 runs (or Windows will not say) `warning` says the view may be old.
`.teamstage.fr-mode` hides the league rail and Save bar only while Roster shows the Franchise view; Lines and Strategy keep
them.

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
Keys taken by the window: Ctrl+Page Up / Down and Q / E (tabs), Ctrl+1 to 7 (Mods = Ctrl+6, Suite = Ctrl+7), Ctrl+S, Alt+Up / Down (teams), D (Details), Escape.

## Look

Parts in `ui.js`: `Button Toggle Checkbox Segmented Card Panel Field Featured Keycap Tag Why Empty PathText ProgressBar
TextField Select Info Modal Table money`. Colours, fonts and sizes only from `tokens.css`. Class prefixes: `su-` and `emu-`
Setup, `gp-` Patch, `ro-` Roster, `ln-` Lines, `st-` Strategy, `md-` Mods, `cm-` Suite. Red is for what can be pressed or is picked, green for on and good.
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
the builds, and inside the core those that `docs/CORE24.md` names under "Update to today's NHL". Mods never uses the network: it reads the user's local `.cimspkg` and checks local game files only. Patch's Roster + ratings mode adds the additive `moneypuck` (MoneyPuck.com public `seasonSummary` CSVs) and `ahl_stats` (AHL hockeytech feed) core sources to the existing `stats`/`ratings`/NHL Edge calls, and only a user-triggered Check fetches (`refresh=True`); app start, tab show, Apply/Undo/Save/re-plan use cached/in-memory data only. There is no third ratings mode and no ratings-file picker or import. `tests/test_app.py` starts the app with every socket
watched; `tests/conftest.py` fails any test that reaches outside this PC.

## Ratings Model (Patch)

Patch has exactly two modes: **Roster update** (`mode='roster'`) and **Roster + ratings** (`mode='ratings'`). They are
app-level choices over the update switches; `ratings` is not shown in the parts list. Roster + ratings runs the normal
roster/line update and `update.Run` together in the same preview/apply/undo/save step.
Check calls `roster.preview_update(options, refresh=True, bases=...)` -> `sources.gather({'nhl','stats','ratings',
'moneypuck','ahl_stats'}, ...)` -> `centre_ice.plan_estimated`; only Check may fetch (never at start/tab show/Apply/Undo/
Save/re-plan). The model rates every NHL (clubs 1-32) and AHL (clubs 37-68) player in the open roster; ECHL, European,
junior, legacy and free-agent players are left unchanged and counted as `outside`, not as skipped rows. The ratings come from `nhl24_core/ratings_model.py`, a model of raw
statistics whose fitted constants (aggregate coefficients only) are in `ratings_constants.py`; a player with few games is
rated from earlier seasons and age (low confidence, with the reason) and a player with no usable numbers keeps his rating.
The model is a dev-time fit against an external ratings list: the app never reads, imports, bundles or exposes any
ratings list (`ratings.json` is calibration-only: the test target of `tools/validate_ratings.py --model` and a gated test), and no
per-player rating from any list is in the repository; there is no `feed` slice, no `rosterupdate_ci_*` call and no
ratings-file picker. The Franchise invariant holds: every stored `hFLF` equals `overall.value()` of the attributes
written, and only `overall.default_movable` attributes move. Slice `rosterupdate` carries `mode {ratings}`;
slice `rosterupdate_ratings` carries the modal rows and metadata. Settings key `rosterupdate`: `mode`, `options`, `done` and `version` (2 = AHL clubs + new AHL players on by default); the per-slot
`{start, prior_g, written, league, S, season, since, grow, who}` anchors (about 190 bytes a player) (so a re-Check after Apply is idempotent) are in `rosterupdate/bases.json`. If that file cannot be written, the anchors stay in settings.json (key `bases`) and are read from there. An old
`mode: 'ci'` pref is migrated to `mode: 'ratings'` (with the `ratings` option on) and stale feed/ratings-file keys are
dropped at startup. Slice `rosterupdate` carries `mode {ratings}`, `plan.rating_counts` with confidence (high, medium, low) plus scope counts
(`nhl`, `ahl`, `modeled`/`nhl_ahl`, `outside`, `total`), and rating rows with `league`, `groups`, `confidence`, `reason`,
`status` and `attrs`; the modal title is "Ratings Model (MoneyPuck.com + NHL Edge + NHL.com + AHL stats)".
The controller never fetches except on Check. MoneyPuck.com
CSVs and AHL stats use the existing per-user web cache (listed public `seasonSummary` CSVs only, free for non-commercial
use, no redistribution, credit MoneyPuck.com; AHL hockeytech feed credited). Credited: MoneyPuck.com, NHL Edge, NHL.com, AHL hockeytech and Centre Ice (the rating idea).

## Franchise ages (Patch)

`AgesCtl` (`ages_ctl.py`): slice `ages`, calls `ages_check`, `ages_apply`, `ages_back`. Apply and Back ask first and are
one step for Undo (`timeshift.apply_to_roster` without prospects). It never saves and never runs by itself.

A moved roster stores earlier birth dates, and the app shows and takes real ones. Every place that shows an age or a birth
date, or takes one, goes through the part: `ctl.parts['ages'].calendar()` (`Calendar.real`, `.stored`, `.span`),
`.births()`, `.player(Player)`. The calendar is measured once for each state of the open roster.

## Prospects update (Patch)

`ProspectUpdateCtl` (`prospectupdate_ctl.py`, slice `prospectupdate`): calls `prospectupdate_toggle`, `prospectupdate_check`,
`prospectupdate_apply`, `prospectupdate_undo`, `prospectupdate_cancel`, `prospectupdate_csv`, `prospectupdate_templates`,
`prospectupdate_board`, `prospectupdate_save_file`, `prospectupdate_use_file`. Check passes its cancel event through
`prospect_rights.gather(..., cancelled=)` to `sources.Web`/`Web.each`, so Cancel returns at once with `Cancelled. Nothing was
changed.` and the view exposes `can.cancel`. Malformed page values become `sources.FormatError` (plain message); bad CSV rows
stay on the card. `update.Matcher` matches a prospect made younger for his draft class by full name within `DATED` years even
when the listed birthday differs in day/month, and `Run` marks twins across the NHL and AHL lists together. The prospects
update never lowers an existing stock prospect's overall; its plan and edits keep the higher value. The view's `all_in` is
true only when `same > 0` and `add`, `update` and `skip` are all 0, so the card does not say every prospect is in the roster
when some were skipped.

## Utah colours in the roster (Roster)

`RosterCtl` (`roster_ctl.py`) adds call `roster_utah_colours` (Roster tab **Utah colours** button): `utah_colours.apply_to_roster(roster)`
writes the bundled savedata colour edits into the open roster's database with `plan_db` as one undoable edit (`Roster._edit`),
reports how many values changed, and leaves saving to the player. Nothing calls `utah_colours.apply_to_saves()` or this edit
automatically; the Setup automatic colour step still never touches roster saves.

## Jerseys in the roster (Suite, Jerseys)

`JerseysCtl` (`jerseys_ctl.py`): slice `suite_jersey_match` (`roster`, `busy`, `problem`), call `suite_jerseys_match`. A save carries its own
jersey lists (`xjgw`, `hHbv`); the call reads the installed game's `nhl_game` database and gives both to the open roster
(`Roster.match_jerseys`, `nhl24_core/jerseys.py`), one step for Undo. Jerseys the player added stay. It changes no game file and never saves. Picking single
jerseys is the Suite's Jerseys page.

## Mods

Settings key `mods`: `{package: '<abs path to .cimspkg>'}` (path only; no package content or hashes). A remembered path is
used only while that file still exists and is not inside another Overtime folder (`OvertimeNHL24.exe`, `emulator/dist/nhl24.exe`
or `source/overtime_roster` above it); otherwise the tab starts empty with Choose a mod package. The full path is only the
hover title, never the visible text. The package's own name appears only after the player chose it or while its install
record exists (installed or part installed); a gone package file still lets that install be reverted, named from the record.
Folders: `backups/mods` (Overtime's own mod backups), `mods/imports` (validated manifest snapshots), `cache/mods` (hash-check cache,
and `scan-<package hash>.json.gz`, the last 8 scans).
Overtime never reads, modifies or deletes Centre Ice's `user\cims_mod_backup` (its presence only blocks Apply with a note).
Mods is a non-team tab after Strategy (no rail, no Save bar); Ctrl+1..6, Q/E and L1/R1 cycle through it; Ctrl+S and Alt+Up/Down stay team tabs only.
The package reader (`mods_pkg.py`) validates the local `CIMSPKG1` container strictly (magic, manifest schema, safe paths,
ranges, blob tiling) and stores only a manifest snapshot. The engine (`mods_engine.py`) is headless: root/version facts,
refusal matrix, per-entry stock/installed state, its own disk-headroom formula, backup (`backups/mods/<stamp>/state.json`,
`manifest.json`, `data.bin`), atomic temp+flush+replace writes with read-back, rollback, cancel and clean revert.
Credit: "Centre Ice Mods" for the rating model and the `.cimspkg` format/engine ideas; this is an independent stdlib
reimplementation and ships no Centre Ice code, binaries, `.cimspkg` payloads or game files; the two scorebug style movies
are bundled and credited in `NOTICE.md`. Tests use synthetic packages and temp fake
game trees (`tests/fake_mods.py`); no live `S:/`, no 17 GB package.
**Scan** (`mods_scan.py`, read only) works for any `.cimspkg` and names none. It rebuilds the package's `.toc` files in
memory, compares every bundle, chunk and loose file with the stock game, streams the package once (4 threads; only the
pieces it needs are kept, in a temporary file) and sorts what changed into types by the game's own folders
(`suite_texcat.classify`). It refuses when the game's `.toc` files are not the stock ones the package names. The result is kept by package hash: that hash covers the stock hashes too. A type is
**locked** (always installed, with the reason) when its originals cannot be proven intact: the package writes over them,
rebuilt how they are stored, or shares them with another type. `OFF` types (rosters, Other) start unticked. Other holds
what no folder or owner explains; it is never guessed.
**Install by type** (`mods_part.py`): the package is installed whole by the engine, whose `finish` hook then points each
changed thing of an unticked type back at its original bytes, before the backup is marked installed. It writes only at the
end of `.cas` files the package changed, and to `.toc` files (backed up whole in this mode). `state.json` records both
the package's and the final size and hash before the first byte changes, so Revert works after a stop at any point. Then
everything unticked is read back from the disk and must equal the original. New things of an unticked type stay in the
files unused. Databases: with rosters unticked, `art_db` starts from the stock database and copies only the ticked types'
art (jersey list, team gear and colours, team and arena details, a goalie's mask and gear and missing portraits by name and
birth year); ratings and Franchise settings in the teams table stay stock. With everything ticked, or without a scan, the
install is the package as made, except that originals a package writes over in place (`raw_refs`) are always copied aside
and repointed, even when every type is ticked. The Utah colours are applied over a package only when its installed types bring no team art (`mods_engine.sets_teams`); in an install by type Rosters alone brings none, because the team, jersey and arena tables stay original (`state.json` `split`).
**Even out player portraits** (`mods_even_portraits`, top-level `mods` slice field `even_portraits`, off by default and reset after a successful install) is an install option for ticked portraits: only textures whose first visible alpha row is 1 to 9 are shrunk around the bottom centre by `(height - 22) / (height - first_row)`; row 0 (cut off at the top) and row 10 or more stay byte for byte. The rewritten chunk and manifest bytes go through `mods_part._Plan` and `state.json`, so Revert stays exact.
Every type is locked when the package deletes, shortens or replaces a whole `.cas`, or deletes a `.toc`. One type is locked for a
changed `layout.toc`, a loose file the original does not have, or one that two index chunks list.
**Overtime's own edits** (`mods_own.py`): Utah colours and Suite edits only append to `.cas` files and rewrite `.toc` files,
with the originals in `backups/suite`. `look` follows that history back from the newest edit, as long as each step fits the
files. Check and Scan read the originals under it and change nothing; Install and Revert call `take_off` (`undo_last`, newest
first) before the engine runs. Revert takes off only edits newer than the package. History that does not fit is ignored.
**Your edits came off** (`putback_ctl.py`, slice `putback`, `suite_keep.py`): just before a take-off, `_take_off` hands the
edits to `before`, which writes what is needed to make them again to `suite/edits/off-<game folder key>.json`; `after`
keeps only what really came off (an app that stopped half way does the same at its next start, from the undo list). The
notice (a card on Mods only) stays until Put back or Leave them off, and never acts by itself. Put
back makes each ticked edit again through its normal Suite write, so each has its own Undo and the next Revert takes it
off first. What cannot be made again for certain (database edits, pictures of an older Overtime's mod list, team colours
under a package with its own) is named with what to do. An item whose place was edited again since is not shown.
The Mods page is ordered 1 Mod package -> 2 Game / Check game -> 3 Changes. A fresh confirmed check shows Game checked and
disables repeated checking until the package or a target file's stat signature changes; suite apply never triggers a
mod check. After a successful Install or Revert, `ModsCtl` calls `SuiteCtl.on_mods_changed(action)`: Suite clears cached
game facts/index/slot state, refreshes, and shows `Mod package installed/reverted; Suite synced to current game files.`
The Mods tab is the `.cimspkg` package installer only; Scorebug and the Suite tools need no package.

## Suite

The Suite tab (`SuiteCtl`, `suite_ctl.py`) is a non-team tab appended after Mods (after Strategy when Mods is absent),
with no rail and no Save bar; Ctrl+1..9 follows `TABS`, so Suite is Ctrl+7 after Mods. Its pages come from the `suite`
slice `pages` list (only built pages; no dead buttons): `game`/`settings` (slice `suite`), `textures`
(`suite_textures`), `jerseys` (`suite_jerseys`), `scorebug` (`suite_scorebug`), `teams` (`suite_teams`), `tuner` (`suite_tuner`, another part's: see "Tuner"), `mods`
(`suite_mods`), `package` (`suite_package`). There are no `suite_game`/`suite_settings` slices. Every `suite_*` call and slice name starts with
`suite`; the base calls are the 46 in the stage 02 design plus the US 1.60 update helper calls
`suite_update_pick`, `suite_update_check`, `suite_update_apply`, `suite_update_rollback` (no `suite_pkg_install` or
`suite_pkg_revert`: `.cimspkg` install/revert is the Mods tab; Suite builds and inspects only). Jobs are one at a time
(`self.run`, `self._stop`), slice views take `ctl.lock` only to copy state and never hash/scan/create folders/call the
network, and writes go through `suite_engine.write_transaction` (gate, process check, fresh index, disk plan, snapshot
journal, readback, undo entry) with backups under `backups/suite`. A write uses the controller's in-memory index when its key still equals the current `index_key` (`known_index`), else it loads or builds one. A write changes the TOC or CAS files, so the key changes and the next Suite job rebuilds the index (known cost), unless the writer asked for `follow` (below).

Undo last change, Restore stock and a Restore of the newest edit put the .toc files back first and cut the .cas files last
(`suite_engine._put_back`). When a file cannot be written (`durable.replace` tries for under a second), the ones before it go back as they
were: "Nothing was changed". When that fails too, or after a .cas file was cut, or when the undo list cannot be written, the error's code is
`half_undone`. Then every file is as it was either before or after that edit; `suite_engine.half_undone` sees it from the files and the undo
list alone, so also after a restart, and Undo last change, Restore stock and a package's take-off go on from there. `mods_own.interrupted` counts it.
Restore stock over several edits is finished by pressing it again (`half_stock`): files already matching the oldest snapshot or `matches_before` of the newest snapshot are accepted without a changed-files question, and an undo-list write error at the end is reported as `half_stock` rather than escaping.

Large games are supported: the bundle index caps are 4,000,000 entries / 1.6 GB decompressed JSON / 192 MB gzip and
500,000 texture rows; non-bundle TOCs such as `layout.toc` are skipped by bounds checking, index building is linear and
scoped CAS handles make a real 1.41M-entry index build about 20-35 s and a ~213k-RES texture scan about 8-12 s with the
optional Oodle library (slot rows cached). Suite writes are allowed on top of an installed Mods package with the
labelled layering note (`game.mods_installed`/`mods_state`/`mods_note`), not a revert-first block. Suite Game exposes
`check_state`/`check_needed`/`check_confirmed`; redundant Check game is disabled once confirmed and re-enabled when the
root or files change. The Suite sub-tab selected state is an accent shaded pill (`index.html` links `mods.css` and
`suite.css`); scorebug styles are **EA default**, **ESPN+** and **NHL on Prime Video** (`scorebug_style` pref `ea`,
`espn` or `prime`; new settings default to `ea`). The two custom style movies are bundled in
`overtime_roster/assets/scorebug/score_clock_<id>.gfx` and used by default (`source: bundled`), with optional overrides
from the style folder preference, the user's `CenterIceModdingSuite.exe` bundle or the game's legacy scoreclock movie;
nothing is downloaded. `suite_scorebug.capture_default` saves the game's original `scoreclock.gfx` / `score_clock.gfx`
(hashes in `stock.json`) under `backups/scorebug-stock/<rootkey>/` before the first custom write;
`suite_scorebug.restore_default` writes them back through the normal replace/backup/undo transaction (and can recover
them from the oldest active Suite snapshot if the stock copy is missing).

Textures: the scan's rows and their `suite_texcat.Catalog` stay in `SuiteCtl`; the slice only has `gen`, which changes
with every finished scan. The page asks `suite_tex_browse({cat, group, team, text, maps, offset, limit})` for one slice of
rows plus the counts, and loads `<preview_base>tex-thumb/<row key>.png`. `suite_texthumb` makes those on request (two at
a time, 200 MB disk cache under `cache/suite/thumbs`) and only after a scan. `text` is `search_slots`' syntax and means
file names; a team's nickname gives a `suggest` entry instead.

Jerseys (`suite_jerseys.py`, `JerseysPage`, a piece of `SuiteCtl`; the page is `js/tabs/suite-jerseys.js`): teams, a team's
jerseys as cards, the picked one large (`JerseyView`), its pictures. `suite_jerseys_read` is a job the player starts: it takes the
game index and reads `nhl_game` once (`game_facts`), and the lists stay in memory until the game files change.
- The slice: `teams`, `team` (the core's team number; 0 is "Unused"), `groups` (`{id, name, league, jerseys}`; ids `new`, `own`,
  `in`, `game`, `gone`, `unused`, and in "Unused" one group per team and `other`), `picked` (the jersey shown large: its tile,
  `team_name`, `folder`, `light`, `give`, `why`, `files`), `unused` (how many whose team is known), `names` (what a jersey can be
  added as), `total`, `other`, `can`, `write_problem`. A tile's `id` is `j:<team>:<style>`, `o:<team>:<style>` (one the player added:
  its number can be one of the game's too) or `u:<picture key>`.
- `suite_jerseys_team(team)`, `suite_jerseys_pick(id)` choose what is shown. `suite_jerseys_tick(team, style, on)` keeps the ticks
  (every new jersey starts ticked; another roster resets them) and `suite_jerseys_add(everything=False)` makes one edit of the open
  roster through `Roster.match_jerseys(game, leave_out, keep)`: the shown team's ticked jerseys, or every team's.
- `suite_jerseys_give(id, team, kind=2, light=None)` puts any jersey on any team's list (`Roster.add_jersey`), one edit. `kind` is
  2 or 6 only: a second home or away row is unlike the game's own lists, and which one the game takes is not known. It refuses a
  full table, a team without room and a jersey the team has. `suite_jerseys_remove(team, style)` takes off one the player added.
  Settings key `jerseys_added` (a list of `team:art:era:folder:kind`, at most 400) says which those are: a jersey of a package that
  was taken out again looks the same in the roster, and that one has to leave. `match_jerseys` keeps the added ones (`keep`, from
  `added_here`), also from `suite_jersey_match`; one the game lists itself for that team gives way to the game's.
- Unused (`unused`) is a colour sheet whose art number, make and look neither the game's list nor the open roster's names. The list
  names the art, not the team, so a sheet whose folder belongs to no known team cannot be looked up: it is under `other`, can be on
  a list already, and cannot be added.
- `suite_jerseys_export(slot, folder='')`, `suite_jerseys_replace(slot, path='')`, `suite_jerseys_restore(slot)`: one picture of the
  picked jersey, with the Textures engine (`suite_texture.apply_textures`, `restore_textures`) and the Suite's backups. Replace and
  Restore ask first; `{'type': True}` means there is no file window and the page asks for a path. Restore writes the picture from
  before the first replacement as a new change of its own (so Undo takes it back), and refuses when something else changed the
  files since. While our own write runs the page keeps its lists (`jersey_writing`), and the index follows the one moved chunk
  (`suite_gen4b.follow_chunks`) instead of being read again; the slice's `key` changes, so every picture and the 3D view load anew.

The adds edit only the open roster: no game file, never a save. A jersey's picture is
`content/character/skater/league/<league>/<team>/<nineties|rbk|adidas>/<look>/jersey_<make>_<team>_<look>_color`. NHL folders come
from `suite_texcat.nhl_folders`; other teams have pictures only when their name is the folder's inside their own league, else
the page says "no picture". The pictures are `tex-thumb/` ones (`<key>-l.png` is the large one), made without a texture scan
(`suite_texture.slot_row`). "Open in Textures" opens that page with the jersey's folder as the search text (`browseFor` in
`suite-texbrowse.js`). It has not been seen in the game yet where added jerseys show; the page must not claim it.

The 3D view of one jersey (`suite_mesh.py` reads a model, `suite_jersey3d.py` puts one jersey together, `js/tabs/jersey-view.js`
draws it; read only everywhere). There is no `call()` for it: the page fetches `<preview_base>jersey-3d/<jersey.pic>.bin`, where
`pic` is the tile's picture key, once `suite_jerseys_read` is done (`JerseysPage.jersey_model_source(key)` answers any jersey sheet
of the read game, also one no list uses). 200: `OTJ1`, u32 length, a JSON head (`parts`, `missing`, `letters`, `blobs`) and the
blobs, about 3.9 MB; 404: a sentence for the player; 503: ask again. Only the app's own pages on this PC may read the answer
(`Access-Control-Allow-Origin` for a loopback origin: in the window the page is on another port). The colour sheets go out block
compressed at 1024 at most and the page's WebGL 2 unpacks them, so nothing is decoded in Python. One jersey is read at a time, a
closed request stops it, and the last ones stay in memory up to 24 MB until the game files change.
`<JerseyView jersey base version name number lettersOn onLetters className>flat picture</JerseyView>`: `jersey` is `{pic, title}`
(a tile of the slice as it is), `base` is `meta.preview_base`, `version` the slice's `key`, `name` and `number` the lettering to
show (a made-up one when left out), `lettersOn` whether it starts on, `onLetters(on)` tells when the player switches it, the
children are shown with the message when there is no model or no WebGL. It fills its parent, which must have a height, needs
`.tab-suite` above it for its CSS (`.cm-view3d`), takes another `jersey` without being made anew and gives the drawing back when it
goes away. It draws only on a change, because the window draws without the graphics card (`--disable-gpu`; WebGL then runs on the
processor). The lettering's places are the kit's `stamp_jersey_*` file, else its older `hotspots_*` file, which names no angles: the
sleeves then get the 90 and 270 degrees of nearly every stamp. A kit with neither has no lettering and no switch. Arched names
(`fcurve`) are drawn straight, and which of the two files the game itself uses when a kit has both is not known.

A style movie is written with `suite_scorehold.hold`: its outer layer stays hidden until the game sends the first team colours,
team name or practice text (before that the movie would show AWAY and HOME); an unknown movie is written as it is.
`suite_scorehold.redraw` adds the Prime circle repair: when the turn ends, and when `setFace('pp')` shows the power play face
without a turn (`showClock`, `hideGoal`, `hideShootout`, `onAdded`, `warningChanged`), it makes the label and draws the time
again with the movie's own instructions; a movie that already has both is left alone. `suite_scorehold.versions(movie)`
returns `(movie, held, turned, redraw(held))` so the earlier 0.1.36 movie with only the turn repair is recognised and offered
Write it again.
The Scorebug preview iframe loads once; the page sends each new `previewer.query` with `postMessage` (`ot24-preview`,
`ot24-preview-idle`; the frame answers `ot24-preview-ready`, `ot24-preview-shown` and `ot24-preview-failed`) and the
frame swaps in a second Ruffle player when it has drawn, so there is no reload and no flash. A load has 20 s; a first
load that fails is retried once, and a failed change keeps the picture that is showing. While the page is not visible
the frame pauses the player (no reload) and holds new queries. The page's own 10 s "could not start" timer applies
only to a frame that never sent `ot24-preview-ready`. `preview.url` is empty while the Ruffle previewer is
available (the rough PNG is only the fallback). The scorebug mutators run one at a time (`_scorebug_serial`, taken
before `ctl.lock`, never inside it); the preview, team and style prefs are written to settings.json at most once per
`PREF_SAVE_DELAY` and at exit (`ctl.shutdown()` → `SuiteCtl.flush_prefs`, which cancels the pending timer), and a preview edit pushes only the `suite_scorebug` slice. The
preview route (`window/server.py` `preview_reply`) sends hashed Ruffle files as `immutable`, keeps asset bytes in memory
and answers logo requests with an `ETag` and a 304.

Every center ice, scorebug and mod list write keeps its recipe (`suite_keep.py`) in the `mod` field of its own
`snapshot.json`, and the pictures or a movie that is not bundled in `suite/edits/<sha256><.ext>`. An edit without a recipe
(0.1.33 and older) is read back from the game before it comes off: a logo from the very bytes that edit added, so also one
that was written to a copy the game does not show; a scorebug from its movie. Kept files that no edit and no notice names
are deleted after 30 days.

Your changes (`suite_mods` key `changes`, `changes_ctl.py`, engine `suite_restore.py`): every edit that is in the game, newest first,
plus one row for the tuner's file. A row: `id` (the backup folder's name, or `tuner`), `kind`, `label`, `when`, `about` (picture names),
`pic` (path after `preview_base`: `edits/<kept file>`, only pictures a browser shows), `note`, `why` (why it cannot be taken out alone),
`problem` (why the last try failed), `checking`, `can`. A thread checks whether the history fits the files (`mods_own.look`), once per state
of the files. `suite_change_restore(id)` asks, then `suite_restore.restore` takes out that one edit: the newest by the normal undo; an older
one by a new write of kind `restored`, planned from the .toc copies in the backups (edits only append to .cas, so the bytes from
before are still there). It points only the edit's own chunks back; a database gets the edit's cells back one by one. A
newer edit of the same thing, bytes that are not what the history says, another program's change or an edit without
the details refuse with the reason, and nothing is written. The recipe `{'kind': 'restored', 'off': {backup folder: None | [pictures]}}`
says what is out. The Jerseys page's Restore stays a write of its own (`restore_textures`, recipe `restored`: the pictures it put back to before
the first replacement): it needs only the newest entry to fit the files and one backup, not the whole history. `suite_keep._walk` is the
one place that reads both, so whoever asks whether an edit is in the game asks `in_place`, not the undo list's kinds. The list, the "Replaced" tags on Jerseys (`replaced`), Teams, "Put my edits back", Setup's Utah restore and a package install agree;
what was put back and not changed again also leaves an older notice. After a Restore from the list or Teams the index in memory follows. A
`restored` write can itself be undone with "Undo last change". A mod list applied again names pictures the game had already: the recipe keeps
those in `same` (`suite_keep.note_same`). They belong to the older edit, so they neither cover it nor keep the newer row in the list. The tuner row's Restore removes the tuner's file; the numbers stay on the Tuner page.
A database opened on Teams & DB is refused at Save when the game's own has changed since (`MSG_DB_MOVED`).

Teams (`teams_ctl.py`, slice `suite_team`, page `suite-team.js`; the database editor stays under "Database" on the same page, slice
`suite_teams`): `suite_team_read` is a job the player starts (the index, then `nhl_game`). `state`: idle, reading, ready, stale (the game files
changed: the page reads again by itself, once, then it shows a button until the player presses or comes back), error. Replace, Restore and
the colours refuse when the folder or its files are not the ones that were read (`MSG_CHANGED`), also after a file dialog. `teams` (`id` = the core's team number, `league`), `team`, `groups` of `pictures` (`key` for `tex-thumb/`, `title`, `file`, `w`,
`h`, `mine`, `ice` = the Center Ice page's number), `colours` (`field`, `value` RRGGBB), `shared` (teams with the same logo files or center line). A team's
logo files carry its `artid` (`lOnr`), its center line `bEYE`, and its center ice logo `KFqt` when `qhxt` says it has one of its own, else
`artid`; jersey crests are found by the name `suite_texcat` gives the team. Online-mode teams and the Spengler Cup's own files are left out.
Calls: `suite_team_pick(id)`, `suite_team_replace(key, path='')`, `suite_team_export(key, folder='')` (`{type: true}`: no dialog, send a path),
`suite_team_restore(key)` (every Overtime change of that picture, `suite_restore` with `slot=`), `suite_team_colours({field: RRGGBB})` (one change of
`nhl_game`; its recipe keeps the `cells`). The Utah update leaves a cell alone while it still has the colour set here
(`suite_keep.own_cells`, `utah_colours.leave_own`) and says so; any other unexpected value still stops it. Center ice numbers 0-33 go through `suite_centerice`, everything else through `suite_texture`.
`write_transaction(follow=True)` returns the index brought up to date in place (`suite_gen4b.follow`; None when any other .toc
file is not the one the index was made from), so this page and its Restore need no
45 s rebuild after a write.

Settings key `suite` keeps paths and short strings only (see "Settings" above). Folders: `backups/suite` (snapshots and
undo JSON), `mods/suite` (mod JSON + history), `cache/suite` (index/slots/legacy caches), `backups/scorebug-stock/<rootkey>/`
(original EA default scoreclock movies per root + `stock.json` hashes), `suite/scorebug` (per-style settings JSON and
user-sourced style movie cache), `suite/meta` (user-picked `nhl_game-meta.xml` cache),
`suite/meta-cache` (game legacy `nhl_game-meta.xml` auto-discovery cache), `exports/suite`
(created only by package build/exports). External inputs come from the user's own files only: texture replacement
pictures (PNG/DDS/BMP/TGA) and `.db` files via picker; scorebug style movies bundled in `overtime_roster/assets/scorebug/`
(optional overrides from an explicit/env style path, the user's `CenterIceModdingSuite.exe` bundle
`data/scorebug/score_clock_<id>.gfx`, or the game legacy scoreclock files cached in `suite/scorebug`); Utah textures and
team colours are bundled in `overtime_roster/assets/utah/` (`manifest.json` + `colours.json`, applied by Setup to the game's databases and the arena lighting file only, never to a roster save, with
backups/undo, no hilals download); game metadata/DBs from the game legacy/cache; `.nhl24bug` packs via picker/auto-scan; `.cimspkg`
via picker; the US 1.60 update from the user's fake-signed US 1.60 PKG or extracted `game-UPDATE` folder. Oodle
(`oo2core_9_win64.dll`) is auto-discovered read-only from the app/Centre Ice folders or set explicitly; it is never
bundled or copied and its SHA-256 is logged short. Missing inputs get plain messages (never downloads; the two bundled
scorebug style movies ship in `overtime_roster/assets/scorebug/`). The Suite never uses the network; it reads local files only. Team names/colours come from the open roster
(or the 32-abbreviation fallback).

US 1.60 update helper: `suite_update_pick(kind='pkg'|'folder', path='')` records the user's source (picker, app
`updates/` folder or fixed Centre Ice materials folder discovery); `suite_update_check` inspects a PKG with the bundled
`emulator/dist/nhl24.exe --extract-pkg ... --pkg-info` (requires `CUSA37933`, `patch`, `01.60`) or verifies an extracted
folder against the 21 stock patch targets + 3 absent add targets; `suite_update_apply` extracts into a temp staging
folder on the game drive, verifies, then swaps `game-UPDATE` into place (never touching `game/`), requiring the game
closed and ~6 GB free. Both `suite_update_apply` and `suite_update_rollback` ask for confirmation first, enforce the
US write gates (EU/unknown/wrong base/Centre Ice backup/`<root>-mods` are refused; an installed Mods package is layered
like every Suite write and shown as a note on Suite Game, except that `suite_update_rollback` refuses while one is installed
or half installed, because it deletes the current `game-UPDATE` with the package's files in it; it refuses the same way while one
of Overtime's own Suite edits that wrote into `game-UPDATE` is still in the game (`suite_update.own_edits_in_update`), or
when that undo list cannot be read or is locked), and validate that any
rollback backup is a plain
`game-UPDATE.ot24-backup-*` folder directly under the current root. When the game already has the stock US 01.60 update
(`game-UPDATE` with `01.60`, `patch_layer`), the view exposes `game.update_present` and `update.already_installed`/
`state='installed'` with `can.apply=false`; Suite Game shows US 1.60 already installed and hides the install/choose UI
(rollback remains only when Overtime installed it or a backup exists). `suite_update_rollback`
restores the previous `game-UPDATE` or removes it, and rollback state is persisted (`update_backup`/`update_installed`),
revalidated when the game root changes, and rediscovered from `game-UPDATE.ot24-backup-*` after a restart. A retail Sony
package gets the plain fake-signed message (`MSG_DECRYPT`). No `NHL24PC Install.bat` dependency, no S: drive access.

Slices/calls and error messages follow `02_integration-design/output/formats-and-engine.md` §13 and `ui-and-tabs.md`
§5. Tests (`tests/test_suite_tab.py`, engine tests) use synthetic temp fixtures only (no real game tree, no S:/, no
network, no copyrighted assets). Credit: "Centre Ice Mods" (independent reimplementation of the Centre Ice Modding
Suite formats: textures, scorebugs, roster databases and mod packaging; no Centre Ice code, binaries, game files or
`.cimspkg` payloads are shipped; the bundled scorebug style movies are credited in `NOTICE.md`).

## Tuner

The Suite's Tuner page changes gameplay settings of the player's own game. It never changes a game file: it writes one file,
`user\patches\nhl24.overtime.xml` in the Tallcedar-native build, only on Apply. Reset all, or Apply with nothing changed, removes it.

- **It is not there until it is opened.** The part `tuner` (`tuner_ctl.py`: slice `suite_tuner`, calls `suite_tuner_*`) holds names
  only and imports `tuner.py` with the page's first call; the page's file is loaded with `import()` inside its own error
  boundary (`suite.js`). `tests/test_tuner.py` starts the app and checks that neither module is loaded.
- **Where it works.** `tuner.locate`: the build `hajdeo-vram` whose `nhl24.exe` itself says 1.1.3 or newer. The eboot read is the one the
  emulator runs: `<game>-UPDATE\eboot.bin` (or `-patch`), else the game's own; an eboot in `<game>-mods` is refused. An eboot with
  fewer than `FEWEST` readable settings is not known, and the page then offers nothing.
- **Reading** is a job (about a second), done once for each eboot (path, size, time, version) and kept in memory only.
  `tuner_scan` reads the value and its smallest and largest from the instructions that fill the setting's record: two numbers
  loaded from a constant, one number loaded a word at a time with its smallest left zero, a 32-bit or 64-bit immediate whole
  number (the 64-bit one holds value and smallest together), a yes/no byte, or a number kept in a data place. A description set
  in its register more than 400 bytes before it is stored falls back to the setting's code name; names and category stored up to
  300 bytes before the kind are still found. Where the place is not certain it is left out, never guessed: of Hockey Modding
  Suite's 22,925 names in the 1.60 list, 2,408 are left unread. They are settings whose starting number is first stored as zero
  and set somewhere else (1,170), whole numbers carried in a shared register (588), defaults outside the range the record itself
  holds (562), a negative whole number stored with its smallest in one 64-bit immediate (69), smallest equal to largest (12),
  yes/no not written by a one-byte store (6), and one other form.
  A name the game uses more than once gets ` #2`, ` #3`...: first the settings 0.1.40 could read, then the ones read since, so a
  saved change or tuning file never moves to another setting.
- **Rows** are asked for with `suite_tuner_list({text, group, changed, offset})`: at most `PAGE` at a time. Names are the game's; the groups
  are found from words in the names (`tuner.GROUPS`). `tuner_words.NAMES` gives a plain name, other words and what is known to the settings
  somebody tried or the game itself describes (group `known`, always first); the page must not claim more of the others. The
  search also reads the game's code name and category, and `tuner_words.ALSO` adds words of the same meaning.
- **Presets** (`tuner_presets.PRESETS`, call `suite_tuner_preset(id, on)`) put a group's values into the page's changes, or take its settings
  back to the game's own; other changes stay, and nothing is written before Apply. `presets` in the slice says which are on. Only
  values that somebody played with belong there, with their name.
- **Changes** are kept in `tuner\<build id>.json` in the app's folder, in the format players share: `{format, game, values: {name: number}}`.
  A number is moved into the setting's range; anything else is refused.
- **Writing**: `tuner.write_file` -> `tuner_scan.xml` -> `configfile.write` (never while the game runs, a copy of the old file first, never
  over a file that changed since it was read). Every line is `Type="bytes"` with `Address`, `Value` and `Expect`, the bytes that must be
  there first; the emulator applies all lines of the file or none. `tuner_scan.applied` reads a file back, and is how the page
  knows what is in the build.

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
`OT24_GPU=1` (draw with the graphics card), `OT24_NO_WEBVIEW2=1` (use the browser), `OT24_CI_SNAPSHOT` (a folder with
the external Centre Ice `ratings.json`/`weeks.json` for the gated 799-row validation; skipped when unset, no snapshot
data is in the repository).
