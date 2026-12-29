# Overtime NHL 24: app source

This folder is the app. What it does, how to install it and what each tab is for are in the
[main README](../README.md). The release history is in `CHANGELOG.md`.

| Folder | What is in it |
|---|---|
| `nhl24_core/` | The roster engine, no window (`docs\CORE24.md`) |
| `overtime_roster/app/` | The app's parts: one per tab, the open roster, the builds, settings |
| `overtime_roster/web/` | The page: `js/tabs/<tab>.js`, `css/tabs/<tab>.css` |
| `overtime_roster/window/` | The pywebview window, or a local server for a browser |
| `overtime_roster/assets/` | The bundled scorebug style movies and the Utah Mammoth bundle |
| `packaging/` | The exe build (`build.ps1`) |
| `tests/` | pytest |
| `tools/` | Calibration and validation scripts, and `screenshot_app.py` for the README pictures |

## Run from source

    py -3.12 -m pip install pywebview==6.2.1 certifi lz4 xxhash
    py -3.12 -m overtime_roster              # its own window
    py -3.12 -m overtime_roster --browser    # the same app in your browser

To run against made-up builds and a folder of your own for settings, logs and backups, set `OT24_HILALS_ROOT`,
`OT24_HAJDEO_ROOT`, `OT24_VRAM_ROOT` and `OT24_APP_DIR` (see `docs\CONTRACT.md`).

## Build the exe

    powershell -ExecutionPolicy Bypass -File packaging\build.ps1

It writes `OvertimeNHL24.exe` into the folder above `source\`. Without `-Python` it makes its own environment
(`.venv-build`) and installs the packages.

## Tests

    py -3.12 -m pip install pytest playwright lz4 xxhash
    py -3.12 -m pytest -q

Tests never reach a real install, your settings or the internet; they run on made-up builds and copies of saves. The
tests that read a real save copy run when `OT24_TEST_SAVES` names a folder holding copied `RosterCustomN` slots. The F9
overlay tests use the installed Edge for their stand-in window.

## Patch tab and the Ratings Model

Patch has two modes: **Roster update** and **Roster + ratings**. Roster + ratings applies today's NHL rosters and lines
and rates every NHL and AHL player in the open roster when you press Check. NHL players use MoneyPuck.com public
`seasonSummary` CSVs, NHL Edge and NHL.com club stats. AHL players use the AHL hockeytech feed. ECHL, European, junior,
legacy and free-agent players are left unchanged and counted separately. Nothing is fetched at startup and nothing
applies by itself. Check can be cancelled, says plainly when NHL.com sends bad data, and an update can be saved as an
`.otroster` file for use on another roster or PC without internet. The prospects update is on the same tab and keeps
existing stock prospect overalls from dropping.

There is no third mode and no ratings file picker. `ratings.json` is calibration-only data: the app never reads, imports
or ships it. Offline validation runs in tests when `OT24_CI_SNAPSHOT` and `OT24_CI_RAW_DIR` name an external snapshot,
and is skipped otherwise. Credit: **MoneyPuck.com** (free for non-commercial use, listed public CSVs only, cached per
user, raw data not redistributed).

## Mods tab and Suite tab

The **Mods** tab installs your own Centre Ice `.cimspkg` package through Overtime's own engine and backup
(`backups\mods`). None is bundled. It needs a US 01.00 base plus the US 1.60 update, the game closed and enough free
space, and it never runs `CIMS-Mod-Installer.exe`. An all-ticked install still restores originals the package writes over
and offers an optional **Even out player portraits** framing for oversized uncut portraits.

The **Suite tab** (Ctrl+7) reimplements the Centre Ice Modding Suite formats for your own game folder: textures,
scorebug, Center Ice logos, roster databases, a mod list and a `.cimspkg` builder, plus the US 1.60 update helper. A
replacement picture of another shape warns before it is added, and putting Utah colours into the open roster is one
undoable edit on the Roster tab.
Credit: **Centre Ice Mods** for the formats. No Centre Ice code, binaries, game files or package payloads are included.
The two scorebug style movies and the Ruffle previewer are credited in `..\NOTICE.md`.

## Documentation

- `docs\CONTRACT.md`: how the app is put together.
- `docs\CORE24.md`: the roster engine, Franchise save reading and changing a Franchise copy.
- `docs\STRATEGY24.md`: the evidence behind each strategy field.
- `docs\SETUP.md`: the Setup tab, its Boost performance card and Frame generation on a 1.1.6 or newer build.
- `docs\PROSPECTS.md`: the prospects seed, model and game-apply engine.
- `docs\PROSPECT_UPDATES.md`: how to refresh the prospects data for a new release.
- `docs\PERF.md`: the F9 overlay.

## Licence

GPL-2.0-or-later: `LICENSE`. See `..\NOTICE.md` and `LICENSES\`.
