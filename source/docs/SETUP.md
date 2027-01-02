# The Settings tab

| File (`overtime_roster/app/`) | What it does |
|---|---|
| `setup_ctl.py` | the part: the `setup` slice and the `setup_*` calls |
| `builds.py` | finds the builds; the game's version (`param.sfo`), missing DLLs |
| `configfile.py` | the only way a build's own settings files are written |
| `emusettings.py` | `user\config.json`: the Picture and Performance groups' choices, the Game settings window, and `recommended` |
| `emuinput.py` | `user\input_config\default.ini`, `global.ini`: Controllers and Keyboard |
| `padbattery.py` | connected controllers: charge left, and charging or on battery (DualShock 4, DualSense, Xbox) |
| `launch.py` | the checks before the start, the start, the game's end |
| `pcinfo.py` | free memory, what uses the most, the screen |
| `rostercopy.py` | a roster to another build |
| `ghrelease.py` | the builds' GitHub releases: finding a release, checked builds/exe downloads and safe unzip |
| `utah_bundle.py` | the bundled Utah textures manifest, hash verification, atomic copy/repair and backup/restore |
| `utah_colours.py` | the bundled Utah team-colour edits for `nhl_game.db` / `initial_experience.db` |

## Where the builds are

Only inside the app's own folder: the subfolders beside `OvertimeNHL24.exe` (or beside `source` when run from source) and
the downloaded ones in its `emulator` folder (`Hilals-v*`, `Hajdeo-v*`, where downloads go since 0.2.1). The
newest version of each kind is taken (hilals: a `bbport_dlss.dll` beside `nhl24.exe`; HajDEO: no such DLL); `hajdeo-vram` is
the Tallcedar-native build, marked by `tallcedar-native.txt` beside `nhl24.exe`, and `emulator\Tallcedar-native` of the same folder (below). Nothing above
or beside that folder is searched, so the app stays self-contained if other folders move or go. A folder picked in Settings
(`setup_find_set`) is remembered in `settings.json` and used before the search.

## The Settings page

Settings has five groups, picked from the page bar's **Group** dropdown (L2 on a pad), in this order: **Game** (the
default), **Picture**, **Performance**, **Controllers**, **App**. Every choice that was on the old page is still there;
the table below stays its one home. A group's less-used actions (restore or check Utah files, controller battery colours,
roster folder and copy, franchise put back) sit in the page bar's **Tools** dropdown (Options on a pad), and a warning
line shows only when something is wrong.

Rows that have a best value for this PC show **Recommended** when the value matches, and otherwise a short
`Recommended: ...` hint. A row has no paragraph below it: its note or requirement is in the popup of the "?" on the row (mouse, keyboard
focus, or Options on a pad anywhere on the row), and a "!" on the "?" marks a setting with a problem. A row at its best value
has no note. Warnings about a save, a game file or a build stay on the page. `emusettings.card(build, screen, gpu)`
puts that best value in `card.recommended` (screen size or 1920x1080, borderless; a 1920x1080 window on a screen above 1440p with 8 GB or less; DLSS when the card and build allow it
else FSR, DLAA at 1920x1080 or smaller else Quality, 60 FPS, Standard textures, 16x filtering on, stretch off, PS4 Pro
off). Cutscene speed and frame generation have no best value. Only settings the card exposes are in that map; an
unreadable settings file has no `recommended`.

## Writing a build's files

Looking writes nothing, and nothing applies the Utah textures or colours by itself: only the player's press of **Apply
Utah update to all builds** changes the builds (see `setup_ctl.install_utah` below). Every write goes through
`configfile.write(build, path, bytes, rev)`:

1. refused while any `nhl24.exe` runs, and when Windows does not say;
2. refused when the file is not the one the page showed (`rev`, its SHA-1). The page loads it again;
3. a copy first, in `backups\settings\<build>`: `first-<name>` is kept for good, then the newest 5;
4. written beside the file, read back, flushed to the disk, swapped in.

Only the keys of the choice change. Others stay in place, with their types, also ones this app does not know.

## What a choice writes

The same as the build's own launcher. Checked by compiling each fork's `launcher/Launcher.cs` with a small host that sets the
launcher's controls and calls its `SaveConfig()` on copies of real files: `tests/setup_data/launcher_writes.json`.

| Choice | Keys | Builds |
|---|---|---|
| Output size | `GPU.window_width` 640 to 7680, `GPU.window_height` 360 to 4320 | all |
| Display: Window | `GPU.full_screen` false, `GPU.full_screen_mode` `"Windowed"` | all |
| Display: Borderless | true, `"Windowed"` | all |
| Display: Fullscreen | true, `"Fullscreen"` | all |
| V-Sync on / off | `GPU.present_mode` `"Fifo"` / `"Mailbox"` | all |
| Frame generation off | `GPU.frame_gen` `"off"`; `GPU.present_mode` back to the mode it had before | only while the file has it on; it cannot be switched on |
| Upscaler: Off | `GPU.fsr_enabled`, `rcas_enabled` (and `dlss_enabled`) false | all |
| Upscaler: FSR | `fsr_enabled` true, the others false | all |
| Upscaler: FSR + sharpening | `fsr_enabled`, `rcas_enabled` true | all |
| Upscaler: DLSS | `dlss_enabled` true, the others false | hilals, Tallcedar-native |
| DLSS quality | `GPU.dlss_quality`: DLAA 0, Quality 1, Balanced 2, Performance 3, Ultra Performance 4 | hilals, Tallcedar-native |
| Sharpness (FSR) | `GPU.rcas_attenuation` 0 to 1000. 0 is the sharpest, so the card's slider shows it turned round | all |
| Sharpness (DLSS) | `GPU.dlss_sharpness` and `Launcher.builtin_sharpness` 0 to 1000 | hilals, Tallcedar-native |
| DLSS sharpening by ReShade | `Launcher.sharpen_mode` 1, `GPU.dlss_sharpness` 0; the built-in value stays in `Launcher.builtin_sharpness` | hilals, Tallcedar-native |
| Frame rate | `GPU.vblank_frequency` 30 to 240 | hilals, Tallcedar-native (HajDEO's launcher always writes 60) |
| Cutscenes and menus | Full speed: `GPU.ignore_flip_rate` true, `GPU.flip_when_ready` back to what it was (false). Steady 30: false and true. Automatic (Tallcedar-native from 1.1.8): `GPU.flip_rate_auto` true, `GPU.ignore_flip_rate` true, `GPU.flip_when_ready` back to what it was | all; Automatic only Tallcedar-native from 1.1.8 |
| Stretch to fill | `GPU.stretch_to_fill` | hilals, Tallcedar-native |
| Textures | `GPU.mip_lod_bias` and `Launcher.mip_lod_bias`: 0, -0.1, -0.25 | hilals, Tallcedar-native |
| 16x filtering | `GPU.anisotropic_filtering` and `Launcher.anisotropic_filtering`: 16 or 0 | hilals, Tallcedar-native |
| PS4 Pro mode | `General.neo_mode` | hilals, Tallcedar-native |
| Every controller is player 1 | `Input.merge_controllers` | all |

**Frame generation** cannot be switched on from the app: it did not help on normal cards. The row shows in Settings, group
Performance, only while `GPU.frame_gen` is `"dlss"` in the file, whatever the build or card, so that it can be switched off.
Turning it off writes `"off"`, puts back the present mode kept under `setup.frame_gen_vsync.<build>` in Overtime's
`settings.json` (a present mode picked in Game settings while it is on is the one put back) and the row is gone. While it
is on, V-Sync's switch is disabled and setting it on is refused, both on the card and in Game settings. The note names any
of NVIDIA's six files that is missing beside `nhl24.exe`.

**Cutscenes and menus.** The game asks for every second frame there (`sceVideoOutSetFlipRate 1`). With
`GPU.ignore_flip_rate` true, the default, the emulator shows a frame at every tick of the frame rate limit; with false, at
every second tick: 30 FPS at a limit of 60, 45 at 90, 60 at 120. The row says which. That choice also writes
`GPU.flip_when_ready` true: without it a frame that just misses its tick waits for the next second one (up to 66 ms); with
it the frame is shown as soon as it is ready, never sooner than the interval allows. It works in play too (play asks for
every frame and keeps the frame rate limit). Full speed puts `flip_when_ready` back to what it was (kept under
`setup.flip_before.<build>`; false when nothing is kept).

**Automatic** is a third choice only in the Tallcedar-native build whose own `nhl24.exe` says 1.1.8 or newer
(`emusettings.AUTO_FROM`). It writes `GPU.flip_rate_auto` true (the emulator's own key, off when absent, so nothing turns it
on by itself) and `GPU.ignore_flip_rate` true, and puts `GPU.flip_when_ready` back to what it was like Full speed. The
emulator runs light menus at full speed and heavy cutscenes at 30, with late frames shown at once while it picks 30; play is
untouched. Choosing Full speed or Steady 30 again puts `GPU.flip_rate_auto` back as it was before Automatic (off, or
absent when the file had no such key). Older and other
builds do not offer Automatic, do not show it in Settings or Game settings, and no new key is written into their config.
Game settings' Graphics page shows the same three choices and labels as the Settings row (its `GPU.ignore_flip_rate` field
is the same setting). Automatic has not been checked in the game yet.

**Render resolution** (`app/render.py`) is kept in Overtime's `settings.json` as `setup.render_res` (`auto` or a size) and handed
to the emulator at the start as `NHLPORT_RENDER_RES`; at 1920x1080 nothing is handed over. The emulator changes the size in
memory, so no game file and no setting of the build is written. The row is shown when the build's own `nhl24.exe` says 1.1.7 or
newer. Automatic is 1920x1080 on every card. 1440p is offered from 10 GB, 4K from 12 GB (`gpuinfo.game_vram`). 720p, which
0.1.43 offered, is read as Automatic.

**Settings for a weaker PC** never changes a resolution. It sets `General.neo_mode` off, a `GPU.vblank_frequency` above 60
back to 60, and, at a limit of 60, `GPU.ignore_flip_rate` off with `GPU.flip_when_ready` on and `GPU.flip_rate_auto` off
written out even when it was absent (Tallcedar-native from 1.1.8). It keeps what it changed under
`setup.weaker.<build>`; **Put my settings back** restores exactly that, except what the player changed since: all three
cutscene keys come back to their values, and keys that were not there before are taken out again. After 0.1.43's button it
also brings back the render resolution from before (never 720p) and leaves frame generation off. Before Play,
`pcinfo.overlays` names a running overlay or recording program once (`setup.overlays_told`).

Where this app differs on purpose:

- A launcher writes all its choices at every save. This app writes the changed one only.
- The launchers take `General.redzone_patches` out of the file at every save. This app leaves it.
- `GPU.internal_screen_width` / `_height` (1920 x 1080) are added when they are missing, never changed.

HajDEO's emulator can read `neo_mode`, but its launcher does not offer it and the fix for Pro mode's black screen is only in
hilals' source, so it is not shown for HajDEO.

**Restore defaults** fills in what the builds ship (`release/user/config.json`), else the launcher's defaults. It asks first, and nothing
is written before Save.

`user\custom_configs\CUSA37933.json` would win over `config.json`. No build makes one by itself; when it is there the tab says so.

## The light on the controller

Controllers > Lightbar writes one of three things into the input file: the game's own colour (`override_controller_color`
off), one colour (on, with three numbers), or following the battery, which only the Tallcedar-native build from version
1.1.3 on knows:

`battery_controller_color = true|false, <on battery>, <low>, <charging or full>` (three numbers from 0 to 255 a colour)

- Low is 20 percent or less, for the light and for the battery line in Settings (`padbattery.LOW`).
- The colours are the battery line's (`pad_colours` in settings.json). A change in either place changes both; one made while
  the game runs reaches the input file at the next Play.
- The version is the one in `nhl24.exe`. For any other build, or an older one, the choice is not offered, the line is never
  written, and one that is there stays as it is. A file without the line gets it only when the player picks the battery.
- Overtime sets no light itself. While the game is closed the light belongs to Windows, Steam or DS4Windows, and a write
  over Bluetooth would also switch the controller to its full reports, which some older games cannot read.

## Starting the game

`nhl24.exe` without arguments, in its own folder, as the launchers do. Added to the environment:

| Variable | When |
|---|---|
| `DISABLE_VK_LAYER_reshade_1=1` | hilals and the Tallcedar-native build, sharpening by the build |
| `NHLPORT_FORCE_ANISO`, `NHLPORT_LOD_BIAS` | hilals and the Tallcedar-native build, from their settings |
| `NHLPORT_DIAG`, `_FRAMES`, `_INTERVAL`, `_F1_CS` | the F9 overlay is on with Show FPS (`docs/PERF.md`); shown on the card |
| `NHLPORT_VRAM_GC=1` / `0` | the Tallcedar-native build's **Memory fix** switch: on passes `1`, off passes `0`. `0` turns the memory fix off (superseded-image reclaim and the backported tiled-image download-back GC / edge hashes); the other fork features are not gated by it |

Never started: while the app is busy (a build update, a save, a copy), a build without its own `user` folder (it would use `%APPDATA%\shadPS4`), without the game, with DLLs missing, or while
another `nhl24.exe` runs. Asked about first: unsaved edits, and less than 5 GB of free RAM or less free commit than the 8.2 GB the
emulator takes at its start (`src/core/address_space.cpp`).

When the game ends with an error code, or within 20 seconds, the app says so in words and offers the log. The emulator may start itself
again (`Emulator::Relaunch`): the new process is followed, its exit code is not known.

**Hide Overtime while you play** is in Settings, group App (on by default; settings key
`setup.hide_play`; not shown in browser mode). The app window hides once the game's own window is visible (`hud.game_rect`), or after 20
seconds of the game's process still living. It comes back before the end message or crash question, also after a crash or an emulator
restart, and if the wait for the game stops with an error. A start that ends before its window appears never hides the app.

**Franchise copies**: before Play, each `BeAGM<n>` save in the build's save folder is compared by contents with its newest copy
and copied when it changed; the newest 10 of each are kept under `backups\franchises\<build>\<save folder>`. Only `BeAGM<n>`
is copied (`Profile0` and the rosters are not). Under 2 GB free skips the copy and says so; a failed copy says so in one line and
never stops the game. Settings, group App, lists the current build's copies (date, size) under **Franchise copies**; **Put back**
for each is in the page bar's **Tools** menu. Put back
refuses while NHL 24 runs, copies the Franchise that is there now first (so Put back can itself be put back), then swaps the
chosen copy in with `nhl24_core.slots.swap_folder` (lock, read back, atomic rename).

## Utah Mammoth textures and the rebuilt hilals exe (`setup_utah`)

**Known limitation: the Utah colours/backgrounds are not fixed.** The team-select, favourite-team and menu backgrounds
still show red/Arizona in game. Settings still applies the reversible team-colour edits described below, but those edits
did not resolve the red backgrounds; the working Utah changes are the naming and logos/textures.

`setup_ctl.install_utah` (`setup_utah`, the button **Apply Utah update to all builds**) applies the Utah update to **every**
build found (hilals, HajDEO and the Tallcedar-native build) in one step, with **no network for textures**. No build gets
the update by itself: the Tallcedar-native build, hilals, HajDEO and the hilals exe swap change only when the player
presses the button. A build with no user folder, no game, a game folder that is not laid out right or a game without the
01.60 update gets its own plain line in the message; the other builds are still done.

1. **Bundled textures first.** `overtime_roster/assets/utah/` contains 64 DDS files (hilals' Utah pack plus Overtime's
   missing Coyotes logo tiers, including the division-realignment `extrasmall/t22` slot, and a Utah-blue team-select
   city background) with `manifest.json` (sizes and SHA-256, pinned by `MANIFEST_SHA256` in `utah_bundle.py`).
   `setup_ctl` verifies the manifest and every source hash, then atomically copies/repairs those files into every
   build's `user\texture_override` (created if missing). Existing differing files are backed up
   under `backups/utah/<build>/` before replacement; unrelated `.dds` files are left alone. Roster saves are never
   read or written.
2. **Utah team-colour edits in the game database (reversible; red backgrounds remain).** When the pointed game is US 01.00 + 1.60 and writable,
   `utah_colours.apply_to_game` uses `suite_t3db` + `suite_legacy.replace_legacy`/`suite_engine.write_transaction` to
   change team 22's stock red colours to `#4D88C0` / `#18181A` in `nhl_game.db` and `initial_experience.db` (one
   snapshot/undo entry, backup/readback; preflight refuses unexpected cell values from other mods), and the arena lighting file. Roster saves are not written. Requires the user's Oodle DLL;
   base-only, running game, Oodle missing or conflicts leave textures applied and report the colour note. Existing
   BeAGM franchise saves are separate and need a new Franchise.
3. **The hilals build's `nhl24.exe`** (hilals build only, button only; the HajDEO and Tallcedar-native exes are never touched). hilals' shipped
   v1.0.2 exe only has the Utah hook for APP_VER 01.60, so on 01.00 the app replaces it with the pinned rebuilt hilals
   1.0.2 (hook tries 01.00 then 01.60; see below); this is the only remaining download in the Utah step.

Without a hilals, HajDEO or Tallcedar-native build the action is refused; nothing is written while NHL 24 runs or the app is
busy; `game\` is never touched by the texture copy itself (only the explicit Utah team-colour transaction writes game
DBs). The result is remembered in `setup.utah` (`tag, textures, builds, when, source, exe, colours`) and
`setup.utah_colours` (`applied, root, when, backup_dir, counts, roots`; `roots` has one entry per game folder the colours were applied to, as builds can play different folders). **Restore stock Utah files** (`setup_utah_restore`)
removes/restores the bundled textures in every build (only files matching the bundle or with a saved backup), undoes every `utah-colours` Suite transaction in a row in each recorded game folder (never the folder pointed at now; a folder it cannot undo is named and the record is kept so Restore can be pressed again) (database and lighting steps alike); nothing puts Utah back by itself, only pressing Apply Utah update to all builds does; if a newer Suite change is on top it refuses and says to undo in Suite → Mods & restore first. The old `setup.utah_restored` setting is left unread and untouched. Existing BeAGM franchise saves keep their own stored colours
until a new Franchise is created. The app edits the game's databases and the arena lighting file only; it never writes `RosterCustom*` saves for the colours (existing saves keep their stored (Arizona) colours; for a custom roster use **Utah colours** under **Tools** on the Roster tab).
**Check Utah colours** (`setup_utah_check`) reads both databases and the arena lighting of each game folder and asks the same
planner Apply uses (`utah_colours.check_game`, `plan_db`) what is left to change. It changes no game file and no
setting; the list of the game's files it makes is kept in the app's own cache folder.

### The pinned rebuilt hilals exe

`ghrelease.py` pins two values:

- `HILALS_102 = 'a527ce47ab7d365bc936faf46c52416952b1b5da7eb0923cc6e72628150f09a3'` - hilals v1.0.2's `nhl24.exe` as shipped.
- `UTAH_EXE` - the rebuilt hilals v1.0.2 exe with the APP_VER-aware hook, as the immutable release asset
  `hilals-nhl24-1.0.2-utah.exe` at
  `https://github.com/tallcedar-iptv/Overtime-NHL24/releases/download/v0.1.7/hilals-nhl24-1.0.2-utah.exe`,
  SHA-256 `b9e6488ae22704b87de3ff9cbbe68f2d9f5455b0d9e1af4324f943e3da960bed`, size `59892224` bytes (~57 MB).

The app downloads that URL directly with `gh.download` (no GitHub API lookup; size and SHA-256 checked while streaming
and re-read from disk after writing) and never fetches it on APP_VER 01.60. The rebuilt exe's source differs from
hilals/nhl24pc tag v1.0.2 only in `src/common/memory_patcher.cpp`: it tries the 01.00 offset `0x25e9580` first, then the
01.60 offset `0x256cab0`, both guarded by the same 17-byte prologue check, and logs which APP_VER installed. The 01.60
branch is byte-identical to the already-tested combined build's hook, but no local 01.60 eboot exists: 01.60 is
statically verified only, not runtime-tested here. The GPL source patch is `emulator\hilals-1.0.2-utah.patch`.

### Gating (effective APP_VER and exe hash)

The effective APP_VER is `(builds.game_info(eboot)['update'] or ['version']).strip()` - a `game-UPDATE`/`game-patch`
overlay wins over the game's own `param.sfo`. The hilals `nhl24.exe` is handled by its SHA-256:

| State on this PC | APP_VER | What the app does |
|---|---|---|
| already the pinned rebuilt exe | any | nothing; no download, no new backup; note says already rebuilt |
| hilals' shipped v1.0.2 (`HILALS_102`) | **01.00** | downloads, verifies, backs up once and replaces atomically; note says replaced |
| hilals' shipped v1.0.2 | **01.60** | keeps hilals' own exe (it already renames the team); no rebuilt-exe download, no backup |
| hilals' shipped v1.0.2 | anything else, empty or unknown | keeps hilals' own exe; note names the APP_VER |
| another hash (other hilals version or modified exe) | any | keeps it; note says it is not hilals' shipped v1.0.2 |
| `nhl24.exe` missing | any | keeps everything; note says it was not found |

The same rule runs for every press of Apply Utah update to all builds; a re-check immediately before the swap aborts if
the game started, the version changed or the exe hash changed during the download. The Tallcedar-native exe is never hashed
for replacement, backed up or swapped; its bundled build is unchanged and already has both APP_VER targets.

### Safe replace, backup and rollback

Order for the hilals exe (inside its own safe wrapper; a failure here never raises from the job):

1. refuse unless the pinned asset has a sha256 and size and `nhl24.exe` is a plain regular file (not a link/reparse);
2. download to a temp folder under the app's cache `download` directory (old entries cleared), re-check size and sha256;
3. check free disk space for the new exe plus the backup, copy to `nhl24.exe.ot24-new`, flush to disk and verify the
   pinned sha256;
4. re-check `configfile.blocked()`, the game not running (`Game.running(fresh=True)`), effective APP_VER still 01.00 and
   the current exe still `HILALS_102` - any change aborts and leaves the exe alone;
5. back up once to `nhl24.exe.hilals-1.0.2.stock` beside `nhl24.exe` (copied to a temp name, flushed, verified as
   `HILALS_102`, then renamed). If that backup name already exists its sha256 must be `HILALS_102`; a wrong or
   non-file backup refuses the replace and leaves `nhl24.exe` unchanged;
6. replace via `durable.replace` (flush then `os.replace`), verify the new sha256 equals the pinned value; on a mismatch
   copy the backup back through the same verified staged path (failure says so) and report that hilals' own file was put
   back;
7. the `finally` removes `.ot24-new` temps and the download temp folder, and clears the digest cache.

Manual rollback: close NHL 24, then copy `nhl24.exe.hilals-1.0.2.stock` over `nhl24.exe` in the hilals build folder. The
app never auto-restores the backup on a later 01.00 -> 01.60 game update: the rebuilt exe works on both (the 01.00
candidate fails its prologue check on 01.60 and the unchanged 01.60 target applies).

### Failure isolation and the Settings card

Textures are copied before the exe step. A download error (offline, 404), wrong/truncated/oversized payload, backup
conflict, running game or permission error is recorded as `result['exe'] = {'state': 'failed', 'version': ..., 'why': ...}`:
the status tone is `caution`, the text says `Hilals' nhl24.exe was not changed: <why>` and the copied textures stay.
Intentional no-ops (01.60, unknown version, other hash, missing, already updated) keep tone `good`. A texture failure still
aborts the whole job with tone `bad` as before. The live `exe` view (`_exe_view`) reports `{build, state, version, needs}`
with state `updated`, `stock`, `other`, `missing` or `unknown`; `needs` is true only for stock + 01.00. The card shows a
short note for the hilals exe state (nothing for missing/unknown) and still handles an older slice without `utah.exe`.

### Nothing applies by itself

No look, start, refresh, update or install writes Utah textures or colours: only the player's press of **Apply Utah
update to all builds** does (it covers hilals, HajDEO and the Tallcedar-native build, `_button_targets`). **Restore stock
Utah files** and **Check Utah colours** stay as they are. What an earlier version already installed stays as it is. The
old `setup.utah_restored` setting is left unread and untouched. The Settings card's Utah row says in one line which builds
have the bundled textures in (`utah.in_builds` / `utah.out_builds` in the slice), read from their `texture_override`
folders without hashing.

Effective versions are cached per eboot and the `param.sfo` mtime/size; exe sha256 digests are cached by `(mtime_ns,
size)`. `__init__`, `build_changed()`, `refresh()` and a replacement clear these caches, so the ~57 MB exe is not
re-hashed on every look or view.

The **Tallcedar-native** `nhl24.exe` renames Arizona to Utah, the Mammoth name/abbreviation and the arena in game through
its UI-string hook for **APP_VER 01.00 and 01.60**, and hides the leftover Coyotes crest on the Utah jerseys
(`ARRAYBLANK`); the textures alone do not need a Utah roster file. The button is also the restore when a build is missing
the textures (e.g. a freshly downloaded hilals build).

## Patch: one Update button

Patch's main button is **Update**. It calls `rosterupdate_check('all')`, which downloads today's NHL data and compares
the open roster; when the prospects update is on it also computes the prospects plan on a copy of the roster after the
roster update would run (`update_together.twin_after_roster`), so prospects are never added twice. One list shows the
roster changes and the prospects changes together before Apply; the same button then reads **Apply N changes** and
calls `rosterupdate_apply('all')`, which makes the roster edit first and the prospects edit second, each one undo step.
If the prospects edit fails or raises, the roster edit made just before it is taken back, so an error means nothing
changed. If anything in the plan or the open roster changed since the combined Check, the combined plan is ignored and
only the roster plan applies.

The page bar picks the mode from the L2 **What to patch** dropdown (**Roster update** or **Roster + ratings**) and the
open roster from the R2 **Roster** dropdown (its last entry, **Change in Settings**, opens Settings). The left card has
the Update button, **Update & save** (all in one step, the roster alone), the **Prospects** switch with its own Check, Apply,
options and CSV, and **Choose what**; the right column holds **Game builds** (Check builds), **Franchise ages**
(Check ages / Apply... / Back to real birth dates) and **What's in your roster now**. **Choose what** opens the parts of
the update (one row each with On, Off and a switch; the descriptions and sources sit behind **What each part does**),
and the roster update alone (Check / Check again, Apply).
**Tools** (Options) holds Save/Use an update file, Undo, the Ratings Model summary and every-player list, the players
you changed yourself, the build's What is new / Versions / Roll back, and the once-a-day Check switch.

## Patch: Ratings Model

**Update files.** After a Check on Patch, **Save this update as a file** (under **Tools**) writes `Overtime roster YYYY-MM-DD.otroster` (a ZIP with `about.json` and the cache pages that check used, including prospects' rights pages when a Prospects check ran) into a folder you pick. **Use an update file** on any roster or PC opens it into its own folder under `rosterupdate\files\`, validates it as a stranger's file (format 1, plain names, size limits, URLs and tags the app asks for, check numbers and body shapes), never overwrites the normal cache, reads it with `refresh=False` and shows **From your file, DD Month YYYY** with the same changes; Apply/Undo/Save work as always and ages/contracts/ratings use the file's date instead of today. **Check for today's update** clears the file and goes back to the live sites. A damaged, huge, renamed or newer-format file is refused with one plain sentence and changes nothing; a missing part is named and the rest goes on. Browser mode asks for the folder or file path in a prompt.

Patch has exactly two modes: **Roster update** and **Roster + ratings**. Roster + ratings applies today's NHL rosters
and lines and also computes ratings for every NHL and AHL player in the open roster: press Check and the
app fetches current and prior season raw stats from MoneyPuck.com public `seasonSummary` CSVs (NHL; cached per user;
listed public CSVs only, free for non-commercial use, no redistribution, credit **MoneyPuck.com**), NHL Edge current
skater numbers, NHL.com club stats and the AHL hockeytech feed (AHL skaters and goalies), works out group ratings with a
model fitted offline to those numbers, maps them to card attributes and writes the overall they give. Nothing is fetched at startup or tab show and nothing is applied until you press Apply; roster moves, line
changes and rating changes share one preview/apply/undo/save step. ECHL, European, junior, legacy and free-agent players
are left unchanged and counted separately as outside the model scope; a player with few games is rated from earlier
seasons and age (low confidence) and a player with no usable stats keeps the rating. This is not an exact reproduction
(measured against the rating list it was fitted on, held out by player: average miss about 1 point, 97% within 3). There is no third ratings mode and no local ratings-file picker/import; the app
never reads or exposes `ratings.json` or any ratings list (calibration-only: only dev tools and a gated test read one, as an answer key). Credit: **MoneyPuck.com**, **NHL.com / NHL Edge**, the
**AHL hockeytech feed** and **Centre Ice** for the rating idea. External 799-row validation runs only when `OT24_CI_SNAPSHOT`/`OT24_CI_RAW_DIR` names an
external snapshot (skipped when unset; no snapshot data is in the repo).

## Mods

The **Mods** tab installs and reverts a Centre Ice mod package (`.cimspkg`) through Overtime's own engine. You supply the
package yourself: none is bundled, downloaded or committed. It never runs `CIMS-Mod-Installer.exe`.

Requirements: NHL24PC V3.2 layout with the US game (`CUSA37933`) base `01.00` plus the US `01.60` update in `game-UPDATE`
(a US `01.00` base alone or the EU build is refused with a plain message), the game closed, and enough free space on the
game and backup drives (checked in bytes; the 2026.12.15 package needs about 17.2 GB on the game drive and 3.3 GB for its
backup, more than Centre Ice's 18,239,479,953-byte formula when the drives are counted separately).

One game folder is shared by the builds (`game\` and `game-UPDATE\` through `game_path.txt`): the tab warns when more than
one build uses the same folder. Build kind never enables or blocks a mod; `game\eboot.bin`, `package.mft`, `sce_sys\`
metadata and `.orig` files are never mod targets.

Overtime backs up the original bytes in `%LOCALAPPDATA%\OvertimeNHL24\backups\mods\<timestamp>\` (`manifest.json`,
`state.json`, `data.bin`), writes each target through a temporary file beside it, flushes and replaces atomically, verifies
the written hash, rolls back on failure and reverts cleanly. It never reads, changes or deletes Centre Ice's own
`user\cims_mod_backup`; if that backup exists, Apply is refused so Centre Ice's own Uninstall stays intact. A backup left
by an interrupted install or a corrupt backup is reported and left alone, never silently rewritten.

**Scan package** compares the package with your original game files and lists what is in it, by type (jerseys, masks,
portraits, ice, text, sound, rosters and so on). It works for any `.cimspkg` and changes nothing. A large package takes a
minute or two, once; the result is remembered. Tick the types you want: rosters and ratings, and Other, start unticked.
What you leave unticked stays as in the original game. To change your choice later, revert and install again. Overtime's own
edits (Utah colours, centre ice logos and other Suite changes) do not get in the way: they are taken off by themselves just
before an install, and the question names them. If the scan says the game files are not original, something else changed
them: copy fresh `game` and `game-UPDATE` folders in.
Without a scan the whole package is installed. A roster you saved before keeps its old jersey list: save a new custom
roster in the game after installing jerseys. Pictures a package writes over in place are always put back from the backup,
even with every type ticked. If portraits are in the package, **Even out player portraits** appears in the checklist, off
by default: ticked, it shrinks only oversized portraits whose first visible row is 1 to 9; portraits cut off at the top or
starting at row 10 or later are left exactly as they are. Revert still puts every file back.

The Mods page is ordered
**1 Mod package -> 2 Game / Check game -> 3 Changes**. Once a fresh check confirms the game matches stock, the button
reads Game checked and is disabled until the package or a game file changes. Installing or reverting a package
automatically syncs the Suite tab (its cached game facts/index/slots are cleared and the Suite Game page shows the
synced state). Scorebug and
the other Suite tools are in the Suite tab and need no package. The ESPN+ and NHL on Prime Video scorebug style movies
are included with Overtime, so Scorebug works out of the box without `CenterIceModdingSuite.exe`; an optional style
folder, Centre Ice suite files or the game's own files can override them.
Credit for the `.cimspkg` format and engine ideas: **Centre Ice Mods** (independent reimplementation; no Centre Ice
binaries, `.cimspkg` payloads or game files included; the bundled scorebug style movies are credited in `NOTICE.md`).

## Suite

When a replacement picture has a different shape from the texture, the Replacement card now says so before it is added and
that it will be stretched to fit.

The **Suite** tab (after Mods, Ctrl+8; non-team, no rail or Save bar) reimplements the Centre Ice Mods Suite formats
for your own game folder: Gen4b textures (list, search, PNG preview/export, replacement pictures added to a mod list),
scorebug settings (EA default plus ESPN+ 56 / NHL on Prime Video 52, `.nhl24bug` pack import/export, movie settings
block read/write, in-game readout, schematic preview, apply through both scoreclock game movies; the game's original
stock movies are saved under `backups/scorebug-stock` before the first custom write so EA default can be restored
without undoing other changes), the generic T3DB roster database
editor (loose `.db` files always; the five game databases read from the game, CSV export/import, copy from
`nhl_game` to the other four), the Suite mod list with apply/undo/restore stock, and a `.cimspkg` builder + read-only
inspect. It also includes the **US 1.60 update helper**: choose your own fake-signed US 1.60 PKG (CUSA37933, patch
01.60) or an extracted `game-UPDATE` folder (Overtime also looks in its `updates` folder and your Centre Ice folder).
For a PKG Overtime runs the bundled `emulator\Tallcedar-native\nhl24.exe --extract-pkg ... --pkg-info`, extracts to a temporary
staging folder on the game drive, checks every one of the 24 stock `game-UPDATE` targets (21 patch hashes/sizes plus 3
absent add paths), requires the game closed and about 6 GB free, swaps `game-UPDATE` atomically and keeps a rollback;
`game\` is never edited. Install and roll back both ask for confirmation first and use the same US write gates (EU,
unknown and Centre Ice backup roots are refused; an installed Mods package is layered on top of and shown as a note on
Suite Game). When the game already has the US 01.60 update in `game-UPDATE`, Suite Game shows **US 1.60 already
installed** and hides the install/choose controls; the install flow only appears for a missing or other update, and
rollback only when Overtime installed it or a backup exists. A retail Sony package gets the plain message that only the
fake-signed (scene) update package can be installed on PC. No `NHL24PC Install.bat` dependency and no S: drive access.

What works where:

- **US 01.00 base alone** (`CUSA37933`, no `game-UPDATE`/Patch layer): reads, texture preview/export, scorebug
  settings/packs/readout/preview, loose `.db` editing, package build/inspect and mod-list authoring. Game-file
  writes are refused with a plain explanation; the US 1.60 update helper can install your own US 1.60 package.
- **US 01.00 + US 1.60 update** (`game-UPDATE\Patch` present): writes are allowed when the game is closed and
  every gate passes (blanket, same-size/append-only writes with backup, read-back and rollback; undo/restore stock
  under `%LOCALAPPDATA%\OvertimeNHL24\backups\suite`).
- **EU build** (`CUSA37934`): labelled unverified and read-only; no game-file writes.

The Suite tab works on large real games: the bundle index handles the full game (about 1.41M entries; cached), and the
texture browser scans about 171k real textures in roughly 8-12 seconds with the optional Oodle library loaded (slot rows
are cached; the scan shows progress and can be cancelled). Suite writes are allowed on top of an installed Mods package
(shown with a layering note); Mods Install/Revert automatically clears stale Suite caches and refreshes the tab. The
selected Suite sub-tab is highlighted in the accent colour. Nothing external is bundled or downloaded: the Oodle library
(`oo2core_9_win64.dll`) is optional and auto-discovered read-only next to Overtime or in your Centre Ice folder (or set
explicitly; its SHA-256 is logged); the ESPN+ and NHL on Prime Video scorebug style movies are bundled in Overtime
and used automatically (`Bundled with Overtime`), so no `CenterIceModdingSuite.exe` is needed; choose **EA default →
Restore EA default** to put the game's original scorebug back (Overtime saved it before its first custom write); an
optional style folder override, your own `CenterIceModdingSuite.exe` Centre Ice suite bundle or the game's legacy
scoreclock movie still work;
`nhl_game-meta.xml` is found automatically in the game legacy files (cached
under `suite/meta-cache`) or picked from your own files, and pictures are picked from your own files; team names and
colours come from the open roster (with the 32-club fallback) and can be edited. Missing inputs show a plain message
and nothing is copied from Centre Ice or downloaded. The Suite never uses the network. Centre Ice's own backups are
never read, changed or deleted. Credit: **Centre Ice Mods** for the formats Overtime reimplements (independent
reimplementation; no Centre Ice code, binaries, game files, `.cimspkg` payloads or other mod assets are shipped; the
bundled scorebug style movies are credited in `NOTICE.md`).

## The Tallcedar-native build (`hajdeo-vram`)

`emulator\Tallcedar-native` (called `emulator\dist` up to 0.2.0), when its `nhl24.exe` is there: HajDEO v0.9.5 + hilals v1.0.2 + Utah Mammoth textures + the VRAM
reclaim memory fix, with hilals' DLSS/FPS/Pro options, Utah Mammoth branding and `user\texture_override` loader.
Because it has the same `bbport_dlss.dll` as hilals' build, `tallcedar-native.txt` beside `nhl24.exe` marks it as the
Tallcedar-native build. Its set-up
writes `user\game_path.txt` with the game folder the player picks, and copies HajDEO's (or hilals') settings, controls and
rosters when ticked. Nothing is moved. No other folder under `emulator` is ever taken for a build, not even when picked by
hand (only `Tallcedar-native`, `dist` and the downloaded `Hilals-v*` and `Hajdeo-v*`): `emulator\records` holds an unsafe
old exe. The folder has no version in its name: a newer release is unpacked over it and its saves are inside.

**Both folders** (a 0.2.1 ZIP unpacked over 0.2.0): `dist` stays in use while it has saves (or only it has a chosen game or
textures) until they were copied over. `setup` `move` says so and `setup_move` copies `dist\user` (not the logs, and not
over the new release's `patches\nhl24.xml`) into `Tallcedar-native\user`, after backing up what was there to
`backups\tallcedar-move`, and copies the list of Franchise copies. `dist` is only read. Refused while NHL 24 runs. The
marker `user\ot24-moved.json` is written last, so a copy that stops half way changes nothing the app uses.

The **Memory fix** switch sets `NHLPORT_VRAM_GC` to `1` (on) or `0` (off). `0` turns the superseded-image
reclaim and the backported tiled-image download-back GC (and its edge hashes and 60-tick aggressive pass)
off, so the texture cache uses the v0.9.5 GC/download paths for an A/B comparison; the other fork
features are not gated by the variable. The experimental arena reclaim (bit 2, value `4`) is opt-in
only and not part of the default mask (`1`). See `docs/PERF.md` and `emulator\Tallcedar-native\README.md`.

`game_path.txt` is read by the emulator in Windows' own code page and by the launchers as UTF-8, so only plain letters work in both;
other paths are refused.
