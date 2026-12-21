# Overtime NHL 24

A Windows desktop app that plays NHL 24 on PC through the community shadPS4-based builds, changes their picture
settings, updates them from GitHub, and edits rosters, lines and strategies in NHL 24's custom roster saves. Rosters,
lines, injuries, numbers and captains can be updated from NHL.com, Daily Faceoff and the AHL, and an optional,
clearly approximate attribute-based rating refresh is included.

It is a fork of [Overtime](https://github.com/MatusRiedl/nhl19-pc-online-overtime) by MatusRiedl / Iksperial for NHL 19,
with the same window and way of working. There is no online play and no analytics: nothing connects to the internet
when the app starts.

## You need

- Windows 10/11 (x64).
- Your own dumped NHL 24 game files in `game\` in this folder: `game\eboot.bin` must be there. No game files are in
  this repository.
- An emulator build. One is included: `emulator\dist\` (HajDEO v0.9.5 with a video-memory fix, experimental; see
  `emulator\README.md`). hilals' DLSS build and HajDEO's own build can be downloaded from their GitHub pages inside
  the app (Setup, *Download hilals* / *Download HajDEO*).

## Folder layout

    Overtime-NHL24\
      source\        the app's source (Python 3.12, pywebview, React + htm)
      emulator\
        dist\        the included build: nhl24.exe, its DLLs, a clean user\ template, licences, source patch
        src\         the source of that build (GPL-2.0-or-later)
        README.md    about that build and how to rebuild it
      game\          your NHL 24 game files (you add these)
      NHL24-PC-v...  hilals / HajDEO builds you add or download
      OvertimeNHL24.exe   the app, ready to run (source\packaging\build.ps1 rebuilds it)

The app looks for builds only inside this folder: a subfolder with `nhl24.exe` is hilals' build when `bbport_dlss.dll`
is beside it, HajDEO's without; `emulator\dist\` is the memory-fix build, which is picked first. Every build plays the
one game in `game\` and keeps its own saves, settings and shader cache in its own `user\` folder.

## Run it

`OvertimeNHL24.exe` in this folder is ready to run (Windows 10/11 x64): start it. It was built from `source\` with
PyInstaller; `source\packaging\build.ps1` rebuilds it.

Or run it from source (Python 3.12):

    cd source
    py -3.12 -m pip install pywebview==6.2.1 certifi lz4 xxhash
    py -3.12 -m overtime_roster              # its own window
    py -3.12 -m overtime_roster --browser    # or in your browser

Or rebuild `OvertimeNHL24.exe` into this folder (one level above `source\`):

    cd source
    powershell -ExecutionPolicy Bypass -File packaging\build.ps1

First start: open **Setup**. Press *Find game…* and pick the `game\` folder (this points every build at it). Pick a build
in the list; the included memory-fix build needs nothing more, or download hilals or HajDEO. Then:

- **Setup** — build, graphics settings, controls, the F9 overlay, and the roster to edit.
- **Patch** — updates the open roster to today's NHL (NHL.com, Daily Faceoff, AHL; preview, apply, undo, save), and
  updates the hilals / HajDEO builds from GitHub (Check, Update, Roll back, Versions… to install any older release).
  *Attribute-based rating refresh (approximate — not EA-accurate)* is an off-by-default part of the roster update:
  it rewrites the attributes behind the overall, by position and playing type, from up to three seasons of NHL numbers
  and NHL Edge. Players without enough data are skipped and listed. It is a guess from numbers, not EA's formula.
- **Roster**, **Lines**, **Strategy** — edit players, lines and strategies in the open roster.
- **F9** in the game — an overlay with FPS, frame time, GPU, temperature, video memory, CPU and RAM, and a session log.

## What it writes

- Its own folder, `%LOCALAPPDATA%\OvertimeNHL24`: settings, logs, cache and a backup of a roster before each Save.
- A roster only when you press Save, and never while NHL 24 runs; backups are kept.
- Each build's own `user\` folder: its settings, controls and saves. Nothing is written into `game\`.

## Licences and credits

The app's source is licensed under **GPL-2.0-or-later** (`LICENSE`). It is built on Overtime (MIT), hilals' NHL 24 Roster
Tool, hilals' and HajDEO's NHL 24 PC builds, shadPS4 (GPL-2.0-or-later), React, htm and Titillium Web. The memory-fix
build under `emulator\` is a modified HajDEO build, distributed under GPL-2.0-or-later with its source in
`emulator\src\`. See `NOTICE.md` for the full list.

## How the code is put together

`source\docs\CONTRACT.md` (the app), `source\docs\CORE24.md` (the roster engine) and `emulator\README.md` (the
build). Tests: from `source\`, `py -3.12 -m pytest -q` (the roster tests need `OT24_TEST_SAVES`, a folder with copies of
saves).
