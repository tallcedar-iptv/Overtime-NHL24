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

## Documentation

- `docs\CONTRACT.md` — how the app is put together.
- `docs\CORE24.md` — the roster engine (`nhl24_core\`).
- `docs\STRATEGY24.md` — the evidence behind each strategy field.
- `docs\SETUP.md` — the Setup tab: builds, settings, controls, launching.
- `docs\PERF.md` — the F9 overlay.

## Licence

GPL-2.0-or-later: `LICENSE`. See `..\NOTICE.md`, `..\LICENSE` and `LICENSES\`.
