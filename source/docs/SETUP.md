# The Setup tab

| File (`overtime_roster/app/`) | What it does |
|---|---|
| `setup_ctl.py` | the part: the `setup` slice and the `setup_*` calls |
| `builds.py` | finds the builds; the game's version (`param.sfo`), missing DLLs |
| `configfile.py` | the only way a build's own settings files are written |
| `emusettings.py` | `user\config.json`: the Boost performance card and the Game settings window |
| `emuinput.py` | `user\input_config\default.ini`, `global.ini`: Controllers and Keyboard |
| `launch.py` | the checks before the start, the start, the game's end |
| `pcinfo.py` | free memory, what uses the most, the screen |
| `rostercopy.py` | a roster to another build |
| `ghrelease.py` | the builds' GitHub releases: finding a release, the Utah Mammoth pack, checked downloads and safe unzip |

## Where the builds are

Only inside the app's own folder: the subfolders beside `OvertimeNHL24.exe` (or beside `source` when run from source). The
newest version of each kind is taken (hilals: a `bbport_dlss.dll` beside `nhl24.exe`; HajDEO: no such DLL); `hajdeo-vram` is
the Tallcedar-native build, marked by `tallcedar-native.txt` beside `nhl24.exe`, and `emulator\dist` of the same folder. Nothing above
or beside that folder is searched, so the app stays self-contained if other folders move or go. A folder picked in Setup
(`setup_find_set`) is remembered in `settings.json` and used before the search.

## Writing a build's files

Looking writes nothing except the once-per-session automatic Utah update (`_auto_utah` in `SetupCtl.look()`): it may copy
Utah textures into `user\texture_override` and, for a hilals build on APP_VER 01.00 whose `nhl24.exe` is hilals' shipped
v1.0.2 file, replace `nhl24.exe` with the pinned rebuilt hilals 1.0.2 (keeping `nhl24.exe.hilals-1.0.2.stock`). Every other
write goes through `configfile.write(build, path, bytes, rev)`:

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
| Upscaler: Off | `GPU.fsr_enabled`, `rcas_enabled` (and `dlss_enabled`) false | all |
| Upscaler: FSR | `fsr_enabled` true, the others false | all |
| Upscaler: FSR + sharpening | `fsr_enabled`, `rcas_enabled` true | all |
| Upscaler: DLSS | `dlss_enabled` true, the others false | hilals, Tallcedar-native |
| DLSS quality | `GPU.dlss_quality`: DLAA 0, Quality 1, Balanced 2, Performance 3, Ultra Performance 4 | hilals, Tallcedar-native |
| Sharpness (FSR) | `GPU.rcas_attenuation` 0 to 1000. 0 is the sharpest, so the card's slider shows it turned round | all |
| Sharpness (DLSS) | `GPU.dlss_sharpness` and `Launcher.builtin_sharpness` 0 to 1000 | hilals, Tallcedar-native |
| DLSS sharpening by ReShade | `Launcher.sharpen_mode` 1, `GPU.dlss_sharpness` 0; the built-in value stays in `Launcher.builtin_sharpness` | hilals, Tallcedar-native |
| Frame rate | `GPU.vblank_frequency` 30 to 240 | hilals, Tallcedar-native (HajDEO's launcher always writes 60) |
| Stretch to fill | `GPU.stretch_to_fill` | hilals, Tallcedar-native |
| Textures | `GPU.mip_lod_bias` and `Launcher.mip_lod_bias`: 0, -0.1, -0.25 | hilals, Tallcedar-native |
| 16x filtering | `GPU.anisotropic_filtering` and `Launcher.anisotropic_filtering`: 16 or 0 | hilals, Tallcedar-native |
| PS4 Pro mode | `General.neo_mode` | hilals, Tallcedar-native |
| Every controller is player 1 | `Input.merge_controllers` | all |

Where this app differs on purpose:

- A launcher writes all its choices at every save. This app writes the changed one only.
- The launchers take `General.redzone_patches` out of the file at every save. This app leaves it.
- `GPU.internal_screen_width` / `_height` (1920 x 1080) are added when they are missing, never changed.

HajDEO's emulator can read `neo_mode`, but its launcher does not offer it and the fix for Pro mode's black screen is only in
hilals' source, so it is not shown for HajDEO.

**Restore defaults** fills in what the builds ship (`release/user/config.json`), else the launcher's defaults. It asks first, and nothing
is written before Save.

`user\custom_configs\CUSA37933.json` would win over `config.json`. No build makes one by itself; when it is there the tab says so.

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

## Utah Mammoth textures and the rebuilt hilals exe (`setup_utah`)

`ghrelease.utah_for(release)` finds hilals' separate Utah asset (a zip with `slot/` and `user/texture_override/*.dds`);
`ghrelease.unpack_utah` safely extracts it (same name/link/size checks as the builds) and refuses a zip without a roster
slot or textures. `setup_ctl.install_utah` (`setup_utah`) applies the Utah update to **all** hilals-based builds in one
step (the hilals build and the Tallcedar-native build):

1. **Textures first.** If any of those builds already has `.dds` files in `user\texture_override`, those are used as the
   source (no download). Otherwise it downloads the newest hilals release that has the Utah asset (checked against
   GitHub's sha256) and takes its `user/texture_override/*.dds`. The pack's own scripts are never run. The `.dds` files
   are copied into every hilals/Tallcedar-native build's `user\texture_override` (created if missing). Roster saves are
   never read or written: no custom roster slot is added, nothing is replaced.
2. **The hilals build's `nhl24.exe`** (hilals build only; the Tallcedar-native exe is never touched). hilals' shipped
   v1.0.2 exe only has the Utah hook for APP_VER 01.60, so on 01.00 the app replaces it with the pinned rebuilt hilals
   1.0.2 (hook tries 01.00 then 01.60; see below).

Without a hilals or Tallcedar-native build the action is refused; nothing is written while NHL 24 runs or the app is
busy; `game\` and other builds' `user\` folders are untouched. The result is remembered in `setup.utah` (`tag, textures,
builds, when, source, exe`) and shown on the Setup card (`installed`, `textures`, `where`, and `exe`).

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

The same rule runs for a manual press and for the automatic update; a re-check immediately before the swap aborts if the
game started, the version changed or the exe hash changed during the download. The Tallcedar-native exe is never hashed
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

### Failure isolation and the Setup card

Textures are copied before the exe step. A download error (offline, 404), wrong/truncated/oversized payload, backup
conflict, running game or permission error is recorded as `result['exe'] = {'state': 'failed', 'version': ..., 'why': ...}`:
the status tone is `caution`, the text says `Hilals' nhl24.exe was not changed: <why>` and the copied textures stay.
Intentional no-ops (01.60, unknown version, other hash, missing, already updated) keep tone `good`. A texture failure still
aborts the whole job with tone `bad` as before. The live `exe` view (`_exe_view`) reports `{build, state, version, needs}`
with state `updated`, `stock`, `other`, `missing` or `unknown`; `needs` is true only for stock + 01.00. The card shows a
short note for the hilals exe state (nothing for missing/unknown) and still handles an older slice without `utah.exe`.

### Automatic on a fresh install

In `SetupCtl.look()` (`_auto_utah`) the app checks once per session and calls `install_utah` by itself when a hilals or
Tallcedar-native build exists (with its `user` folder) and either:

- any of those builds' `user\texture_override` has no `.dds` files, or
- the hilals build still has hilals' shipped exe (`HILALS_102`) and the game's effective APP_VER is 01.00.

On APP_VER 01.60 with textures already present nothing is fetched (no exe download); with textures missing only the
textures are fetched and the hilals exe stays as hilals ships it. On 01.00 with a stock exe and missing textures the one
automatic job shows progress in the Help bar and downloads the Utah pack and the ~57 MB (59,892,224 byte) rebuilt exe.
If the game is running, the app is busy or `configfile.blocked()` says no, the check is skipped and its once-per-session
try is not used up, so a later look tries again. The try flag is set only after a job actually starts, and is reset by
`build_changed()` (also after a hilals build downloaded through Setup) and `setup_refresh`/`refresh()`. After a failed
fetch (offline) it does not retry until **Check again** or the button resets it. No roster is involved.

Effective versions are cached per eboot and the `param.sfo` mtime/size; exe sha256 digests are cached by `(mtime_ns,
size)`; the auto need is cached by a cheap stat signature (target exe, eboot/param.sfo, `texture_override`). `__init__`,
`build_changed()`, `refresh()` and a replacement clear these caches, so the ~57 MB exe is not re-hashed on every look or
view.

The **Tallcedar-native** `nhl24.exe` renames Arizona to Utah, the Mammoth name/abbreviation and the arena in game through
its UI-string hook for **APP_VER 01.00 and 01.60**, and hides the leftover Coyotes crest on the Utah jerseys
(`ARRAYBLANK`); the textures alone do not need a Utah roster file. The button is also the restore when a build is missing
the textures (e.g. a freshly downloaded hilals build).

## The Tallcedar-native build (`hajdeo-vram`)

`emulator\dist`, when its `nhl24.exe` is there: HajDEO v0.9.5 + hilals v1.0.2 + Utah Mammoth textures + the VRAM
reclaim memory fix, with hilals' DLSS/FPS/Pro options, Utah Mammoth branding and `user\texture_override` loader.
Because it has the same `bbport_dlss.dll` as hilals' build, `tallcedar-native.txt` beside `nhl24.exe` marks it as the
Tallcedar-native build. Its set-up
writes `user\game_path.txt` with the game folder the player picks, and copies HajDEO's (or hilals') settings, controls and
rosters when ticked. Nothing is moved. No other folder under `emulator` is ever taken for a build, not even when picked by
hand: `emulator\records` holds an unsafe old exe.

The **Memory fix** switch sets `NHLPORT_VRAM_GC` to `1` (on) or `0` (off). `0` turns the superseded-image
reclaim and the backported tiled-image download-back GC (and its edge hashes and 60-tick aggressive pass)
off, so the texture cache uses the v0.9.5 GC/download paths for an A/B comparison; the other fork
features are not gated by the variable. The experimental arena reclaim (bit 2, value `4`) is opt-in
only and not part of the default mask (`1`). See `docs/PERF.md` and `emulator\dist\README.md`.

`game_path.txt` is read by the emulator in Windows' own code page and by the launchers as UTF-8, so only plain letters work in both;
other paths are refused.
