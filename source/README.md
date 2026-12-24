# Overtime NHL 24 — app source

This folder is the app's source. The project README, requirements, folder layout and general usage are in `..\README.md`.

## Run from source

    py -3.12 -m pip install pywebview==6.2.1 certifi lz4 xxhash
    py -3.12 -m overtime_roster              # its own window
    py -3.12 -m overtime_roster --browser    # the same app in your browser

To run against made-up builds and a folder of your own for settings, logs and backups, set `OT24_HILALS_ROOT`,
`OT24_HAJDEO_ROOT`, `OT24_VRAM_ROOT` and `OT24_APP_DIR` (see `docs\CONTRACT.md`).

## Build the exe

    powershell -ExecutionPolicy Bypass -File packaging\build.ps1

It writes `OvertimeNHL24.exe` into the folder above `source\`, beside the builds. A build of it is already in the
repository at `..\OvertimeNHL24.exe`. Without `-Python` it makes its own
environment (`.venv-build`) and installs the packages.

## Tests

    py -3.12 -m pip install pytest playwright lz4 xxhash
    py -3.12 -m pytest -q

Tests never reach a real install, your settings or the internet; they run on made-up builds and copies of saves. The
tests that read a real save copy run when `OT24_TEST_SAVES` names a folder holding copied `RosterCustomN` slots
(`docs\CONTRACT.md`). The F9 overlay tests use the installed Edge for its stand-in window.

## Ratings Model in Patch

Patch has two modes: **Roster update** and **Roster + ratings**. Roster + ratings applies today's NHL rosters and lines
and computes ratings for every NHL and AHL player in the open roster on a user-triggered Check:
MoneyPuck.com public `seasonSummary` CSVs + NHL Edge + NHL.com club stats for NHL players and the AHL hockeytech feed
(skaters + goalies) for AHL players feed a calibrated raw-stat model (embedded constants) that maps groups to card
attributes and writes the proven overall. ECHL, European, junior, legacy and free-agent players are left
unchanged and counted separately as other leagues unchanged; the preview shows total roster players evaluated, NHL/AHL
modelled and other leagues unchanged; missing/thin stats keep the prior rating with a low-confidence reason. Nothing is
fetched at startup and nothing applies automatically. There is no third mode and no ratings-file picker/import: the app
never reads or exposes `ratings.json` (calibration-only, never read, imported or shipped by the app). Credit: **MoneyPuck.com** for the public `seasonSummary` CSVs (free for non-commercial use, listed public CSVs
only, per-user local cache, raw data not redistributed), NHL Edge/NHL.com and the **AHL hockeytech feed**. Known limits:
not an exact reproduction; hidden prior group vectors/prior Edge are approximated. Offline validation (skater
5-fold OOF MAE ~0.84, 99% within +/-3; goalie LOO MAE ~0.81, 99% within +/-3) runs in tests when
`OT24_CI_SNAPSHOT`/`OT24_CI_RAW_DIR` names an external snapshot (skipped when unset; no snapshot data is in the repo).

## Mods tab

Overtime 0.1.21 keeps the **Mods** tab that reads your own local Centre Ice `.cimspkg` package (none is bundled) and
installs/reverts it through Overtime's own engine and backup (`backups/mods`, never Centre Ice's `user\cims_mod_backup`).
It needs a US NHL 24 01.00 base plus the US 1.60 update (`game-UPDATE`), the game closed, and enough free space; it gates
on stock sizes and SHA-256 hashes and never runs `CIMS-Mod-Installer.exe`. Credit for the `.cimspkg` format and engine
ideas: **Centre Ice Mods** (independent reimplementation; no Centre Ice binaries, `.cimspkg` payloads or game files are shipped; the two scorebug style movies are bundled and credited in `NOTICE.md`).
The page runs 1 Mod package -> 2 Game / Check game -> 3 Changes. Confirmed checks show Game checked and are not repeated
until the package or target files change; Install/Revert automatically syncs the Suite tab's cached game state. The
package changes game data only: Scorebug and the other Suite tools need no package.

## Suite tab

Overtime adds a **Suite** tab after Mods (Ctrl+7) that reimplements the Centre Ice Modding Suite formats for
your own NHL 24 game folder: texture browser with PNG preview/export, replacement pictures and a mod list; scorebug
(EA default, ESPN+ and NHL on Prime Video; EA default restores the original stock movies saved before the first custom
write; 56/52 settings, `.nhl24bug` packs, movie settings block read/write, in-game readout, schematic preview and a
bundled high-resolution Ruffle previewer with Show controls, apply with backup/read-back/rollback); Center Ice (arena
center-logo slots 0-33 with stock/result previews, PNG/JPG/BMP/TGA/DDS import, optional user-triggered allow-listed
Fetch from TheFaceoff.net with local credit/cache, template check, apply/verify/undo); a generic T3DB roster database editor (loose `.db` always,
the five game databases read from the game with CSV export/import and copy from `nhl_game` to the other four); mod
list apply/undo/restore stock under `backups/suite`; Center Ice; and a `.cimspkg` builder + read-only inspect. Installing a
`.cimspkg` is the Mods tab. The **US 1.60 update helper** installs your own fake-signed US 1.60 PKG or extracted
`game-UPDATE` folder with the bundled emulator extractor, checks the 24 stock targets and swaps `game-UPDATE` with
rollback; `game\` is never changed and a retail Sony package gets a plain message.

The Suite handles the full real game index (about 1.41M entries, cached) and scans ~171k textures in seconds with the
optional Oodle library; Suite writes are layered on top of an installed Mods package (auto-synced after Mods
Install/Revert), and the Suite Game page shows US 1.60 already installed instead of asking to install it again when
`game-UPDATE` 01.60 is present. The selected Suite sub-tab is highlighted. US 01.00 base only is read-only for game
files (reads, previews, PNG exports, loose DBs, packs, package build work); US 01.00 + US 1.60 allows gated writes; EU is
read-only. The game must be closed for writes and Overtime backs up
first. The ESPN+ and NHL on Prime Video scorebug style movies are included in `overtime_roster/assets/scorebug/`
and bundled into the exe, so **Write to game** works without `CenterIceModdingSuite.exe`, a Centre Ice package or a
manual `score_clock_*.gfx`; an optional style folder, your own `CenterIceModdingSuite.exe` bundle or the game's legacy
movie can override them. No game data, meta XML, Oodle DLL or other external input is bundled or downloaded: `nhl_game-meta.xml` is discovered
automatically from the game legacy files (cached under `suite/meta-cache`) or picked from your own files, the Oodle
library is optional and discovered read-only next to Overtime or in your Centre Ice folder, team colours come from the
open roster, and missing inputs show plain messages. The Suite uses the network only when you press **Fetch from TheFaceoff.net** on the Center Ice page (allow-listed hosts, one request at a time, local cache with credit); nothing is fetched on startup or tab open. Credit: **Centre Ice Mods** for the formats (independent
reimplementation; no Centre Ice code, binaries, game files, `.cimspkg` payloads or other mod assets; the bundled scorebug style movies and Ruffle previewer are credited in `NOTICE.md`). The Ratings Model in Patch credits
**MoneyPuck.com** for its public `seasonSummary` CSVs (free for non-commercial use, listed public CSVs only, per-user
local cache, raw data not redistributed).

## Documentation

- `docs\CONTRACT.md` — how the app is put together.
- `docs\CORE24.md` — the roster engine (`nhl24_core\`).
- `docs\STRATEGY24.md` — the evidence behind each strategy field.
- `docs\SETUP.md` — the Setup tab: builds, settings, controls, launching.
- `docs\PROSPECTS.md` — the 2027/2028 prospects seed, model and game-apply engine (offline; Patch card included).
- `docs\PROSPECT_UPDATES.md` — repeatable playbook for future prospect refreshes (rankings, CHL/NCAA/Europe, WJC
  rosters + tournament stats especially goalies, schema/goalie fields, merge, validation and release).
- `docs\PERF.md` — the F9 overlay.

## Licence

GPL-2.0-or-later: `LICENSE`. See `..\NOTICE.md`, `..\LICENSE` and `LICENSES\`.
