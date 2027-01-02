# Guide

What every page does, in detail. To install and start, see the [README](../README.md).

## Contents

- [A tour of the app](#a-tour-of-the-app)
  - [Home](#home)
  - [Settings](#settings)
  - [Patch](#patch)
  - [Roster](#roster)
  - [Lines](#lines)
  - [Strategy](#strategy)
  - [Mods](#mods)
  - [Suite](#suite)
  - [About](#about)
- [Features](#features)
- [What you need](#what-you-need)
- [Updating](#updating)
- [Known limitations](#known-limitations)
- [Notes](#notes)

## A tour of the app

The app has eight tabs: Home, Settings, Patch, Roster, Lines, Strategy, Mods and Suite. Click one in the row along the
bottom. The Help bar under it says what the tab in front of you does and what Enter will do. An Xbox or PlayStation
controller reaches every page too; typing and Windows' file windows still need a keyboard, a mouse or touch. On Roster, Lines and Strategy
the Save bar sits above the tabs. **My edits** lists every change and can undo it. Rarer actions of a page are in its
**Tools** menu.

| Key | What it does |
|---|---|
| **Ctrl+1** to **Ctrl+8** | Go to a tab (Home is 1, Suite is 8) |
| **Q** and **E**, or **Ctrl+Page Up** and **Ctrl+Page Down** | Go one tab left or right |
| **Alt+Up** and **Alt+Down** | Previous or next team on Roster, Lines and Strategy |
| **D** | Open the Details drawer (session log) |
| **Ctrl+S** | Save |
| **F9** (in the game) | Cycle the performance overlay |
| **Share** (controller) | Check for updates |
| **L3 + R3** (controller) | Start the game, from any page |

### Home
- A large **Play NHL 24** button, what is worth doing now, first-start steps, and a list of every
  page under **Everything else**.

### Settings

Five groups, picked from the **Group** menu: Game, Picture, Performance, Controllers and App.

- Pick the game folder, the build and the roster you work on.
- Set output size, display mode, frame rate and upscaler for the build, and rebind controls.
- **Cutscenes and menus** (group Performance): full speed, or half the frame rate limit as the game asks (30 FPS at a limit of 60).
  The slower choice also shows a late frame as soon as it is ready. With the included emulator (1.1.9) there is a third choice,
  **Automatic**: menus at full speed, heavy cutscenes at 30. It needs a limit of 60 and is off until you pick it. Not yet seen in the game.
- **App colour** (group App): Purple, Blue, Teal, Slate or Plum.
- **Game builds** (group Game) checks for newer hilals and HajDEO builds.
- **Hide Overtime while you play** (on by default, in **Settings**, group App) steps the app aside once NHL 24's window is there and
  brings it back when the game closes.
- **Franchise copies** (group App) lists changed `BeAGM` Franchise saves copied before Play. **Put back** for each one is
  under **Tools** there.
- **Apply Utah update to all builds** adds the Utah Mammoth textures and colours to hilals, HajDEO and Tallcedar-native,
  with a line per build. Nothing is applied by itself; every build gets Utah only when you press this. **Restore stock
  Utah files** (under **Tools**) takes them out of every game folder the button changed, and nothing puts them back until you press Apply
  again. **Check Utah colours** (under **Tools**, for a game with the 1.60 update) says whether the colours are in your game files.
- Press **Check again** if a warning (a missing DLL, low memory) is shown, then **Play NHL 24**.

### Patch

Four cards, in the order they run. Tick what you want; **Settings** on a card holds its choices.

- **1 Roster** brings the open roster to today's NHL: moves, new players, who left, jersey numbers, captains, Daily Faceoff lines and AHL clubs.
- **2 Ratings** rates NHL and AHL players from raw stats with the Ratings Model.
- **3 Ages** moves birth dates 3 years back, because Franchise starts in 2023. Players then have their real ages in a new Franchise.
  The app goes on showing real ages, and **Back to real birth dates** takes it back.
- **4 Prospects** adds real draft prospects and keeps drafted players with the NHL club that holds them today. Those no club keeps go into
  the 2024 draft. **Add a CSV folder** adds your own, and **Save CSV templates** gives you the files to fill in.

**Save to** picks a new roster or one to replace, and **Update all** (**Update selected** with a card unticked) does everything and saves once,
with a backup first. If one card fails, nothing is saved and it says which one and why. Each card then has **View changes**.

**Tools** has **Check first** (see and untick changes before anything is saved), **Save this update as a file**, **Use an update file**
for a PC without internet, and **Undo the update**.

### Roster

- Pick a league and a team, then a player. The card shows the face from your own game files, or the back of the jersey when there is none.
  **Edit** opens the boxes: attributes, overall, number, position, type, role, potential, X-Factors.
- **Scan photos** reads the player photos in the game, also those of a mod installed without its rosters, and gives them to players who have
  none. It is one undoable edit; Save keeps it. The first scan after a mod was installed takes about a minute.
- **New player...**, **Move / trade...** and **Release...** change who is on which club.
- **Export to spreadsheet** and **Import spreadsheet** (under **Tools**) edit many players at once. **Check roster...**
  (also under **Tools**) lists problems.
- **Make Franchise-ready** (in **Check roster...**) fixes players whose overall would change in Franchise, as one Undo step.
- **Franchise.** At the top of Roster, switch to **Franchise** to open a copy of your newest Franchise save: pick a club
  to see its players, **Prospects** and **Rights**, search every club by name, and press **Export CSV...** to write the
  list. Select a player and press **Change...** to change his contract years, contract amount or rights club;
  **Save as a copy...** writes a new Franchise save in a free place without changing your own.
- **Utah colours** (under **Tools**) writes Utah's colours into this custom roster as one undoable edit; Save keeps it.
- Press **Apply** on the card, then save with the Save bar.

### Lines

- Even strength, power play, penalty kill, 4 on 4, 3 on 3, extra attacker, shootout and letters.
- Click a place, then click a player for it.
- **Fill from Daily Faceoff** (under **Tools**) shows the lines the site lists before you apply them. The deal action
  there fills the places by overall and position.

### Strategy

- Team, forward line and defence pair strategies for each club. Fields whose effect is not known are hidden.
  Switch on **Show the 4 hidden values** under **Tools** to see them.
- Penalty kill and power play strategies are not editable and keep their values.

### Mods

- Installs a `.cimspkg` mod package. **Add from link** downloads one (you can pause it, and it goes on after a restart); **Choose a file**
  takes one you already have. Overtime includes none. A package it knows is checked piece by piece; another one says "not verified".
- **Scan package** lists what any `.cimspkg` holds by type, such as jerseys, portraits, masks or ice. Tick what you want;
  rosters and ratings start unticked. With portraits in the package, an off-by-default **Even out player portraits** option
  shrinks oversized portraits while leaving cut-off ones alone.
- Press **Check game**, then **Install** (**Install ticked** when you left something out). Overtime backs the game files
  up first, and **Revert** takes the mod out again.
- When a mod brings its own scorebug or tuner values, Overtime asks whether to keep yours. **Revert** can put your earlier tuning back too.
- It checks file sizes and SHA-256 hashes, needs the game closed, and never runs `CIMS-Mod-Installer.exe`.

### Suite
The Suite has ten pages under three headings. **Create:** Textures, Jerseys, Center Ice, Scorebug, Teams & DB. **Gameplay:** Tuner. **Manage:** Game, Settings, Mods & restore, Package.

- **Game** checks the game folder and installs your own US 1.60 update (**Choose PKG...** or **Choose game-UPDATE
  folder...**, then **Check update** and **Install update**).
- **Settings** sets the Oodle library and an optional style movie folder.
- **Textures** shows the game's pictures by type (logos, jerseys, gear, arenas and more) and by team, or searches them by
  name. Pick one to preview it, export it as PNG, or add a replacement picture to the mod list. A picture of another shape
  says it will be stretched to fit.

- **Jerseys** shows any team's jersey in 3D. Pick one of its pictures and replace it with your own, export it, or restore the old one. **Unused** lists jerseys that are in the game's files but on no team's
  list, and **Add to a team...** puts any jersey on any team's list in the open roster. New jerseys of a mod package come into
  the roster here too. **Design your own...** opens the Jersey Studio.
- **Scorebug** writes the ESPN+ or NHL on Prime Video scorebug to the game, with a live preview. Pick **EA default** as the style and press
  **Restore EA default** to put the original back. Packs import and export as `.nhl24bug` files.

- **Center Ice** sets an arena's center logo for slots 0 to 33 from a picture file, or from a TheFaceoff.net link when
  you press **Fetch**.

- **Teams & DB** shows each team's pictures and colours; its **Database** switch opens the game's roster databases and loose `.db` files. **Mods & restore** applies and undoes your mod
  list. **Package** builds and inspects `.cimspkg` files.

### About

- **Tools** has **About** (credits and **Check for updates**) and **Logs**, which shows the app's log.

## Features

**Play and emulator settings.** Starts NHL 24 on Tallcedar-native, hilals or HajDEO builds. Sets output size, display,
frame rate, V-Sync, upscaler and whether cutscenes and menus run at full speed.
Shows a warning when a DLL is missing. Each build keeps its own saves, settings and shader cache.

**Editing rosters, lines and strategy.** Edits attributes, bio, role and potential, creates players, trades, releases,
sets all lines and strategies, with undo and a backup before every save. Never saves while NHL 24 is running.

**Roster update.** Pulls rosters, numbers, captains, injuries and lines from NHL.com, Daily Faceoff and theahl.com
only when you press a button on Patch.

**Ratings Model.** With the **Ratings** card ticked, every NHL and AHL player in the open roster is rated from raw stats:
MoneyPuck.com public `seasonSummary` data, NHL Edge, NHL.com club stats and the AHL feed. The numbers are fetched only when
you check or update. The ratings are written as card attributes and an overall that Franchise keeps. The roster's own
rating is only a starting point that ages with the player. A slump counts for 80% of the drop, and nobody falls more than 6
below the season's start. Each rating is marked high, medium or low confidence. Players with 3 or fewer games this season
or very little recent ice time are rated from earlier seasons and age, and are marked low. AHL players get a rough
rating that moves by at most 3 points, always low confidence. If MoneyPuck.com is down, skaters are rated from NHL.com stats alone and marked medium at
most. Other leagues are left unchanged. The model is built on the Centre Ice rating model ideas (see
[NOTICE.md](../NOTICE.md)). It is an estimate, not an exact copy of any other ratings set.

**Prospects update.** Adds 677 real prospects from the 2027, 2028, 2029 and 2030 draft classes to the game's 2024 to 2027
drafts, so a new Franchise has real players to draft for four years. They play for junior and European clubs until then.

**Utah Mammoth.** The included build renames Arizona to Utah in game. Press **Apply Utah update to all builds** for any
build: it adds 64 bundled Utah logos and textures and says what it did for each build. Nothing applies Utah by itself; the
Tallcedar-native build, hilals and HajDEO get it only when you press the button. With the US 1.60 update and the Oodle DLL
it also sets Utah blue in the game's databases and the Utah arena lights, with a backup. **Restore stock Utah files**
undoes every game folder the button changed. The Utah update never edits a roster save; the Roster tab's **Utah colours**
button can put Utah's colours into your custom roster as one undoable edit. Some menu backgrounds can still show Arizona red. On a hilals build at version
01.00, Apply can replace `nhl24.exe` with a rebuilt hilals 1.0.2 file and keeps the original as
`nhl24.exe.hilals-1.0.2.stock`. Installing a package's rosters replaces the roster databases, so press Apply again
afterwards.

**Suite.** Texture browser and replacements, scorebug styles with a live preview, Center Ice logos, a roster database
editor and a `.cimspkg` builder. Overtime reads and writes the Centre Ice Modding Suite formats with its own code.

**Mods package installer.** Installs your own `.cimspkg` package, whole or by type, with backup and revert.

**Performance overlay.** **F9** in the game cycles the overlay through off, compact and detailed. It shows FPS, frame time,
1% lows, GPU use, temperature, video memory, CPU and RAM. F9 is also the emulator's pause key, and the overlay takes it
while the game is in front. Session logs are written to `%LOCALAPPDATA%\OvertimeNHL24\logs\perf`.

**In-app updater.** Downloads and installs the newest published release.

## What you need

You need Windows 11 or 10 (64-bit) and your own dumped NHL 24 game files (`game\eboot.bin` and `game\Data\`). The
emulator reserves 8.2 GB of memory when the game starts, and Settings warns you when less than 5 GB of RAM is free. The
DLSS upscaler needs an NVIDIA graphics card and `nvngx_dlss.dll`.

- **Your NHL 24 US base game, version 01.00** (`CUSA37933`) in `game\`. EU copies can be read but not written.
- **A US 1.60 update**, as a fake-signed PKG or an extracted `game-UPDATE` folder. Overtime does not include or
  download it. Suite writes and the Mods tab need it. Install it from **Suite**, **Game**, **US 1.60 update**.
  You need about 6 GB free. Overtime never edits `game\`.
- **Optional:** `oo2core_9_win64.dll` next to the exe. It is needed to read most Suite textures. Overtime never downloads
  or ships it.
- **Optional:** a `.cimspkg` package for the Mods tab, and `nhl_game-meta.xml` for field names in Teams & DB.

Included in the release: the exe, the Tallcedar-native emulator build with its source patch, the two scorebug style movies
(ESPN+ and NHL on Prime Video) and their previewer, and the Utah bundle. Not included: game files, the US 1.60 update, the
Oodle DLL, `.cimspkg` packages and any ratings data.

If you downloaded only `OvertimeNHL24.exe`, put it in its own folder. It can download the hilals or HajDEO build for you: press **Download hilals** or **Download Hajdeo** in **Settings**.

## Updating

Press **Check for updates** in **About** (under **Tools**), or **Share** on a controller. If a newer published release has an `OvertimeNHL24.exe`
asset, **Update to X** downloads it, checks its size and hash, closes the app, replaces the exe and starts it again with a clean environment. The new version tells you once that it was
updated. If the update could not finish, the next start says so. Builds, the game folder, saves, rosters, settings and backups are not touched. When you run from source, the button
only tells you that a newer version exists.

The update button replaces only the app. To get a newer emulator, download the ZIP, close the game, and copy
`emulator\Tallcedar-native\nhl24.exe` from it over the one in your Overtime folder. Leave the `user` folder next to it as
it is: it holds your saves and settings.

Up to 0.2.0 that folder was called `emulator\dist`. It keeps working there. If you unpack a newer ZIP over an old folder you
have both, and Overtime keeps using `emulator\dist`, where your saves are, until you have copied saves and settings across.
The old folder is never moved or deleted. Builds you download go to `emulator\Hilals-v...` and `emulator\Hajdeo-v...`;
ones already in the main folder stay and keep working.

Each release also has `Overtime-NHL24-X.Y.Z.zip`, the full snapshot. To roll back, extract an older ZIP to a clean folder
and copy your `game\` folder into it. Game changes made with the Suite or Mods live in the game folders, not the exe,
so revert them in the app first if you want stock files.

If you started on 0.1.22 or older and a "Failed to load Python DLL" box appears after the update, click OK and start
`OvertimeNHL24.exe` again. You are already updated, and this happens once.

## Known limitations

- The Ratings Model is an estimate. On a test against a published rating list kept out of its fit, the average miss is
  about 1 point and 97% of players are within 3. Goalies are less close than skaters. AHL ratings are rough and low
  confidence. After a Franchise season moves ratings, **Check** proposes to move those players back toward the model's
  number; untick them in the preview to keep the progression.
- NHL 24 Franchise works out each player's overall from his attributes. Overtime writes attributes that match the
  overall, but a Franchise already in progress keeps its own ratings. Start a new Franchise from the saved roster. For a
  roster saved with an older version, press **Check roster...**, then **Make Franchise-ready**.
- Existing Franchise saves keep the colours they were created with. The Utah update never edits a roster save; use
  the Roster tab's **Utah colours** button on a custom roster if it still shows Arizona red.
- The Utah colours need the US 1.60 update and the Oodle DLL. Some menu backgrounds still show Arizona red.
- Roster updates change the custom roster save only. Load it under **Customize Rosters**.
- Contracts are only filled in, with an estimate, for players who have none. Injuries and player photos are not edited.
- US 01.00 alone is read-only for the Suite. US 01.00 with the US 1.60 update allows writes, with the game closed. EU is
  read-only.
- The scorebug preview is rendered with Ruffle and may differ in small ways from the game.

## Notes

- **Ratings data.** The Ratings Model credits MoneyPuck.com for its public `seasonSummary` CSVs, free for non-commercial
  use. Only listed public files are read, cached on your PC, and not redistributed.
- **Network use.** Nothing is fetched at startup. Only buttons such as Check, Fetch and Check for updates use the
  internet.
- **What it writes.** `%LOCALAPPDATA%\OvertimeNHL24` (settings, logs, cache, roster backups), a roster slot when you press
  Save, a new Franchise save when you press **Save as a copy**, and each build's own `user\` folder. Suite, Mods and the Utah colours write to `game-UPDATE` and keep backups in
  `game-UPDATE.ot24-backup-*`. Nothing is written into `game\`.
- **Folder layout.** `OvertimeNHL24.exe`, `source\` (the app), `emulator\` (the included build and its source patches),
  `game\` (yours).

