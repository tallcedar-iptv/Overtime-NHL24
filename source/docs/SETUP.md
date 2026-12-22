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

Looking never writes. A write goes through `configfile.write(build, path, bytes, rev)`:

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

## Utah Mammoth textures (`setup_utah`)

`ghrelease.utah_for(release)` finds hilals' separate Utah asset (a zip with `slot/` and `user/texture_override/*.dds`);
`ghrelease.unpack_utah` safely extracts it (same name/link/size checks as the builds) and refuses a zip without a roster
slot or textures. `setup_ctl.install_utah` (`setup_utah`) applies the textures to **all** hilals-based builds in one step
(the hilals build and the Tallcedar-native build):

- If any of those builds already has `.dds` files in `user\texture_override`, those are used as the source (no download).
  Otherwise it downloads the newest hilals release that has the Utah asset (checked against GitHub's sha256) and takes
  its `user/texture_override/*.dds`. The pack's own scripts are never run.
- The `.dds` files are copied into every hilals/Tallcedar-native build's `user\texture_override` (created if missing).
  Roster saves are never read or written: no custom roster slot is added, nothing is replaced.
- Without a hilals or Tallcedar-native build the action is refused; nothing is written while NHL 24 runs; `game\` and
  other builds' `user\` folders are untouched. The result is remembered in `setup.utah` (`tag, textures, builds, when`)
  and shown on the Setup card (`installed`, `textures`, `where`).

The **Tallcedar-native** `nhl24.exe` renames Arizona to Utah, the Mammoth name/abbreviation and the arena in game through
its UI-string hook for **APP_VER 01.00 and 01.60**, and hides the leftover Coyotes crest on the Utah jerseys
(`ARRAYBLANK`); the textures alone do not need a Utah roster file. The button is also the restore when a build is missing
the textures (e.g. a freshly downloaded hilals build).

**Automatic on a fresh install:** the `.dds` textures are not in git. In `SetupCtl.look()` (`_auto_utah`) the app checks
once per session whether the Tallcedar-native build exists and its `user\texture_override` has any `.dds`; if not, and
NHL 24 is not running, it calls `install_utah` by itself (copying from another build that has them, or downloading
hilals' asset). After a failed fetch (offline) it does not retry until **Check again** or the button resets it; a build
switch or `setup_refresh` also resets the check. No roster is involved.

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
