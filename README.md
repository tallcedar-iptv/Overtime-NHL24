# Overtime NHL 24

A Windows desktop app that plays NHL 24 on PC through the community shadPS4-based builds, changes their picture
settings, updates them from GitHub, and edits rosters, lines and strategies in NHL 24's custom roster saves. Rosters,
lines, injuries, numbers and captains can be updated from NHL.com, Daily Faceoff and the AHL, and a clearly
approximate ratings model rates NHL and AHL players from real stats on demand.

Current version: **0.1.24** — every version is tagged `vX.Y.Z` and listed on the
[Releases page](https://github.com/tallcedar-iptv/Overtime-NHL24/releases), newest first (the changes are in
`source/CHANGELOG.md`).

## What's new in 0.1.24

- **Updater restart verification release.** 0.1.24 contains the same prospect update as 0.1.23 plus a slightly broader
  PyInstaller environment cleanup (`PYINSTALLER_RESET_ENVIRONMENT` and `_MEI` PATH entries). It exists so an install
  already running **0.1.23** can press Update and confirm the fixed helper closes the app, swaps `OvertimeNHL24.exe` and
  reopens it automatically without the Python DLL error. No other behavior changes.
- If you are still on 0.1.22 or older, update once manually (replace `OvertimeNHL24.exe` with 0.1.24) or install 0.1.24
  and start it once; older helpers cannot reopen the new app.

## What's new in 0.1.23

- **Prospects update now populates the game's 2024 draft class:** because the Franchise calendar starts in 2023-24 and the start date cannot be changed, the real 2027 class (undrafted 2027 prospects plus unsigned drafted amateurs such as Michael Hage and Dean Letourneau folded into it) is written to the game's **2024** draft year, alongside Cayden Lindstrom; the 2028 class maps to **2025**. Re-running the prospects update on a save written by 0.1.19–0.1.22 migrates old 2027/2028 entries to 2024/2025 in place.
- **Prospects are visible in Franchise and the draft rankings:** every prospect now gets a visible team row (matching CHL/European club when known, otherwise a national junior/worlds/senior team or Top Prospects) instead of a team-0 key that Franchise/BeAGM drops. Michael Hage, Dean Letourneau and other team-0 entries from earlier versions are moved onto teams when the update runs again.
- **Draft ranking calibration:** current overall for prospects is calibrated +6 to the stock draft-class scale (`prospects-0.2`), so the recommended 2027 class heads the game's 2024 draft board (about 45 of the top 50, with Hage/Letourneau top 10); peak/potential and the 85/94 caps are unchanged.
- **In-app updater restart fixed:** the update helper now clears inherited PyInstaller environment variables (`_PYI_APPLICATION_HOME_DIR`, `_PYI_ARCHIVE_FILE`, etc.) before starting the new exe. That fixes the “Failed to load Python DLL …\_MEI…\python312.dll” error after replacing the exe. Updating from 0.1.22 (whose helper still has the old bug) writes 0.1.23 in place but may not reopen it; dismiss the error and start `OvertimeNHL24.exe` once, and later updates restart automatically.
- **After installing:** in NHL 24 load the saved custom roster under **Customize Rosters**, then start a **new Franchise/Season** or a new Draft so the 2024 class is picked up (existing Franchise saves keep their stored draft state).

## What's new in 0.1.22

- **Emulator version and standalone repository clarified:** the bundled Tallcedar-native emulator is **NHL24 PC v1.1.0**
  (FileVersion 1.1.0.0), with its own version series separate from Overtime app versions. The standalone emulator
  repository is now [tallcedar-iptv/NHL24-TallCedar-Native](https://github.com/tallcedar-iptv/NHL24-TallCedar-Native)
  (renamed from `OT-NHL24-Memfix-Utah`) and contains the same refreshed v1.1.0 build as `emulator\dist`.
- **Repository metadata updated:** `NOTICE.md` and `emulator/README.md` now document the emulator version and standalone
  repository, and `.gitignore` excludes temporary updater files (`*.ot24-new`, `*.ot24-replace`, `*.ot24-old`).
- No app behavior changes from 0.1.21.

## What's new in 0.1.21

- **In-app updater fixed:** pressing Update now downloads the new version, replaces `OvertimeNHL24.exe` in place and
  restarts the app. Previous builds could leave the new file as `OvertimeNHL24.exe.ot24-new` because the update helper
  did not run. Since older builds still contain the old updater, **0.1.21 must be installed manually once** (replace
  `OvertimeNHL24.exe` with this release's exe); updates after that work from inside the app.
- **Faster Scorebug "Read from game":** uses cached game data and no longer waits for team-logo cache generation
  (logos finish in the background after the read). Shows progress and can be cancelled.
- **Cancel running work:** Cancel is now available for in-app update downloads, Center Ice fetch, Patch "Update & save",
  and Scorebug read/write jobs, and cancellation is checked during the long file reads.
- **Prospect updates ready for WJC goalies:** prospect season and tournament data now supports goalie statistics
  (save percentage, shots, goals against, GAA, minutes, wins/losses/shutouts), and World Juniors goalie performances with
  enough games affect potential and overall. Added `docs/PROSPECT_UPDATES.md` with the repeatable process for future
  prospect-pack refreshes (rankings, league sources, unsigned drafted players, and WJC rosters/stats including goalies).
- Everything from 0.1.20 (prospect peak cap at 94; goalie rating fix) and 0.1.19 (235-player 2027/2028 prospects pack) is
  unchanged.

## What's new in 0.1.20

- **Prospect peak cap at 94:** projected prospect peak overall is capped at 94, down from 97. Existing mid-80s ceilings
  are unchanged, and the 90+ range remains available for top prospects.
- **Goalie ratings fixed:** missing save-percentage data was treated as 0.000, which produced 44–46 overall / 67–69
  potential goalies. Missing data now uses the league baseline and shows a warning; seed goalies now rate 58–59 overall
  with 84–86 potential.
- Everything from 0.1.19 (235-player 2027/2028 prospects pack, unsigned draftees in 2027, pre-NHL 85 current cap) and
  0.1.18 is unchanged.

## What's new in 0.1.19

- **Expanded prospects pack — 235 credited players, two draft classes:** 141 undrafted 2027 amateurs, 35 undrafted 2028
  amateurs (CHL 2010/late-2009 class) and 59 unsigned drafted amateurs from 2023–2026 assigned to the 2027 draft class.
  Includes Michael Hage, Dean Letourneau, additional NCAA/CHL unsigned drafted players, and ranked CHL/European/USHL/
  NTDP names. New sources are credited in the seed and `NOTICE.md`.
- **Roster apply:** applying the pack evaluates 227 prospects; 192 go into the 2027 class and 35 into the 2028 class.
  8 are skipped (missing exact birth date or fewer than 10 games), and applying again makes no further changes.
- **Pre-NHL 85 cap:** current overall is capped at 85 while a player has zero NHL regular-season games; potential is not
  capped and the cap no longer applies once the player has played an NHL game.
- **Prospects update card:** renamed from **2027 Prospects update** to **Prospects update (experimental)**, displays the
  draft classes found in the seed, and shows the draft class on each new-prospect row. Still off by default with
  Check/Apply/Undo/Save.
- Everything from 0.1.18 (AHL Update & save fix, review flow, and Utah documentation correction — Utah logos/naming work,
  red background colours remain unfixed) is unchanged.

## What's new in 0.1.18

- **No more phantom Update & save differences:** fixed the AHL release/fill loop where fringe goalies were sent to free
  agents and immediately re-signed to meet the 2-goalie minimum, leaving repeating release/fill (and number/rating)
  changes after Apply and Save. Releases now keep each club's 12 F / 6 D / 2 G minimum; genuine surplus unlisted players
  are still released, and minimum fillers stay, so Check/Update & save converges to 0 changes.
- **Update & save review fixes:** ticked hand-edit conflicts are now included in the one-click chosen count, only
  untaken conflicts are reported as left for review, and a no-op Apply no longer saves/reports fake changes.
- Everything from 0.1.17 (Patch 2027 Prospects update card, seed/model/apply engine, off by default) is unchanged.

## What's new in 0.1.17

- **2027 Prospects update is now in Patch** (off by default): a separate **2027 Prospects update (experimental)** card
  with an enable switch, Check/Preview, Apply and Undo. It uses the bundled credited 37-player 2027 seed and the
  deterministic NHLe/age/pedigree/WJC model to add/update the 22 default-pool prospects in the open roster as normal
  draft-year entries (skipped players without an exact birth date are listed). Apply is one edit for Save/Undo; nothing
  runs at startup, no network is used, and nothing is written until Save. Load the saved custom roster in NHL 24 and
  start a new Franchise/Season for the 2027 draft class.
- Everything from 0.1.16 (Utah naming/preview logo, Center Ice direct apply; note the Utah colour/background patch is still not a fix — red backgrounds remain) is unchanged.

## What's new in 0.1.16

- **Utah naming and preview logo; red backgrounds are NOT fixed:** Setup now retries and writes the `#4D88C0` /
  `#18181A` team-colour edits to `nhl_game.db`, `initial_experience.db` and existing `RosterCustom*` saves, but the
  **in-game team-select, favourite-team and menu backgrounds still show Arizona red/maroon**. The colour patch did not
  fix those backgrounds; Utah logos, textures and naming remain the working parts. Existing Franchise (BeAGM) saves
  also keep their own stored colours.
- **Utah Mammoth naming:** removed the last "Utah Hockey Club" label from the scorebug preview team list.
- **Scorebug previewer Utah logo:** Utah's preview logo now uses the bundled Utah Mammoth logo from
  `assets/utah/dc0c3002269e44ef.dds` (medium/t22) instead of the stock Arizona Coyotes game logo, and preview logo
  responses are served no-cache so an old cached Arizona badge does not stick. Other teams keep the real cached game
  logo or fallback badge.
- **Center Ice Apply:** writes directly (still backed up, read back and undoable; game must be closed) so pressing
  Apply actually writes the fetched Nashville picture without a missed second confirmation.
- Everything from 0.1.15 (previewer logo sizing/goal/Message fixes) and 0.1.14 is unchanged.

## What's new in 0.1.15

- **Scorebug live preview fixes:** team logos now use 256px fallback badges and preview-only layout caps so they
  stay inside the team rows and goal banner instead of appearing tiny, clipped or out of frame (ESPN+ and Prime).
  The Prime goal-banner logo is resized to fit its panel.
- **Message Show option:** the preview movie now shows the selected **Message** even when Goal or the power-play /
  penalty-kill warning is also selected (message takes over the bottom bar instead of being hidden by the goal state).
  The preview movies also carry the 0.1.13 wrapped stat-label fix.
- Everything from 0.1.14 (Ruffle previewer with Show controls, Center Ice tab) and 0.1.13 is unchanged.

## What's new in 0.1.14

- **Scorebug high-resolution previewer with Show controls:** the Scorebug page now includes a bundled Ruffle/Flash
  preview of the real ESPN+ and NHL on Prime Video scorebug movies, with Show toggles (Power play, Penalty kill, Shots,
  Player info, Goal, Message, Animate, Whole screen, Dark background), score/period/clock/team controls and debounced
  reload. It is lazy-loaded only when the Scorebug page opens and uses no network.
- **Center Ice tab (Phase 2):** Suite now has a Center Ice page for arena logos (slots 0–33, Utah = 22): stock and
  result previews, From file (PNG/JPG/JPEG/BMP/TGA/DDS), optional user-triggered **Fetch from TheFaceoff.net** (one
  request at a time, cached locally with credit, personal use only), template check, apply, verify and undo through the
  normal Suite backup/read-back transaction. No automatic fetch on startup or tab open.
- **Prospects update foundation (2027 draft class):** bundled a credited 37-player 2027 seed (27 undrafted 2027, 9
  drafted amateurs, 1 2028 context player; 54 season rows, 11 WJC named), the canonical dataset schema, a deterministic
  two-season NHLe/age/rankings/WJC rating and potential model, provenance-preserving merge/CSV import, and a headless
  game-apply engine verified on a copy of a real `RosterCustom` save (18 new, 4 updated, idempotent re-run, save CRC
  checks pass). The game-facing Patch toggle/preview UI is the next step and is not exposed yet.
- Everything from 0.1.13 (wrapped scorebug stat labels, Utah logo/texture fixes, division-logo DDS fix; the Utah
  colour/background patch did not fix the red backgrounds) is unchanged.

## What's new in 0.1.13

- **Utah logos/textures and colour-patch retry:** Setup now retries the team-colour edit after Setup points at the game
  folder and patches existing `RosterCustom*` saves too (backup/readback/reversible), but **this did not fix the
  persistent red Arizona backgrounds in game** — team select, favourite team and menus still show red. The working
  Utah changes are the naming/logos/textures: fixed the corrupted Division Realignment logo DDS headers and bundled
  **64 valid Utah textures** (logos/jerseys/banners/arena/UI assets; including a team-select background image, but the
  game still shows its red background).
- **Scorebug stat labels** now wrap onto two lines inside the pop-out stat column (FACEOFFS WON no longer clips/spills);
  numbers stay in the corrected 0.1.12 positions. Ruffle verified; in-game retest still recommended.
- Boston helmet colour observation was investigated and is not a 0.1.12 change (identical roster/equipment bytes and
  override usage to 0.1.11); treated as a base-game/new-player visual quirk.
- Everything from 0.1.12 (already-in-game scorebug gate, EA default/ESPN+/Prime, bundled textures, reversible restore)
  is unchanged.

## What's new in 0.1.12

- **Scorebug:** after Write to game / Read from game, the button is disabled with "Current selection is already in
  the game (most recent write to the game)" when the selected style+settings match; **EA default** reports "EA default
  is already in the game." Long in-game stat labels (FACEOFFS WON) now fit inside the shots column and numbers no
  longer shift upward (patched bundled ESPN+/Prime GFX movies).
- **Utah textures are bundled (red backgrounds remain):** Setup applies **64 bundled Utah DDS textures** (no hilals
  download) with a pinned manifest and atomic copy/repair: hilals' Utah pack plus missing Coyotes logo tiers (fixes
  division-realignment), arena banners/tarps/scoreboard/wall/entrance/locker-room logos and jersey thumbnails. Setup
  also attempts the `#4D88C0` / `#18181A` team-colour edits to `nhl_game.db`, `initial_experience.db` and existing
  `RosterCustom*` saves through one backed-up Suite transaction, but **did not fix the persistent red menu/team-select
  backgrounds in game**. The colour edit remains reversible: **Restore stock Utah files** in Setup removes/restores
  the textures and undoes the colour change (or use Suite → Mods & restore). Existing franchise (BeAGM) saves keep their
  stored colours until a new Franchise is created.
- Everything from 0.1.11 (EA default/ESPN+/Prime scorebug options, saved EA stock movies, bundled scorebug GFX) is
  unchanged.

## What's new in 0.1.11

- **Scorebug now offers EA default, ESPN+ or NHL on Prime Video.** New settings default to **EA default**; the
  Scorebug page explains there are no EA settings to edit and its button is **Restore EA default**. Before the first
  custom scorebug write, Overtime saves the game's original `scoreclock.gfx` and `score_clock.gfx` under
  `%LOCALAPPDATA%\OvertimeNHL24\backups\scorebug-stock\` (hashes checked). Restoring EA default puts those original
  movies back through the normal Suite backup/read-back/rollback transaction without undoing textures/DB/other Overtime
  changes. A game already on EA default is a no-op; an older modified game can be recovered from the oldest active Suite
  snapshot, otherwise Overtime gives a plain message. Switching back to ESPN+/Prime still uses the bundled style movies.
- **Scorebug Read from game** now recognises the bundled ESPN+ / Prime movies even without a style folder/cache.
- Everything from 0.1.10 (bundled scorebug style movies, full release ZIP + exe assets, rollback docs) is unchanged.

## What's new in 0.1.10

- **Scorebug style movies are now included:** the ESPN+ (`score_clock_espn.gfx`) and NHL on Prime Video
  (`score_clock_prime.gfx`) style movies live in `source\overtime_roster\assets\scorebug\` and are bundled in
  `OvertimeNHL24.exe`. **Suite → Scorebug → Write to game** works out of the box — no `CenterIceModdingSuite.exe`, no
  Centre Ice `.cimspkg` package and no game style movie are needed. An optional style folder, Centre Ice suite files or
  the game's own scoreclock movie can still override them; nothing is downloaded.
- Everything from 0.1.9 (Ratings Model in Patch, optional Mods tab, Suite tools including textures/DB/US 1.60 update)
  is unchanged.

## What's new in 0.1.9

- **Ratings Model** in Patch (Roster + ratings mode, alongside Roster update): computes group
  ratings and the proven overall for every NHL and AHL player in the open roster from your own user-triggered stats check
  (MoneyPuck.com public `seasonSummary` CSVs + NHL Edge + NHL.com club stats for NHL; AHL hockeytech feed for AHL) with
  an embedded calibrated model. ECHL/European/junior/legacy/free agents stay unchanged and are counted separately;
  `ratings.json` is calibration-only and never read or shipped by the app. Nothing is fetched at startup and nothing
  applies automatically. Credit: **MoneyPuck.com** (public CSVs, non-commercial, no
  raw redistribution) and the **AHL hockeytech feed**.
- **Mods** tab (Ctrl+6): installs/reverts your own local Centre Ice `.cimspkg` package through Overtime's engine with
  hash gates, backups, atomic writes, rollback and clean stock revert. No package is bundled.
- **Suite** tab (Ctrl+7): reimplements the Centre Ice Modding Suite formats for your own game folder - texture
  browser and replacements, scorebug settings/packs/apply, generic T3DB roster database editor, Suite mod list with
  undo/restore, `.cimspkg` builder/inspect, and the **US 1.60 update helper** (fake-signed US 1.60 PKG or extracted
  `game-UPDATE`, 24 stock targets verified, backup/rollback, never edits `game/`).
- External inputs (Oodle DLL, optional scorebug style overrides, game meta XML, packages, update PKG) come from your
  own Centre Ice materials or game files; missing inputs show plain messages. The two scorebug style movies are now
  included; no Centre Ice code, binaries, `.cimspkg` payloads or game files are shipped. Credit: **Centre Ice Mods**.
- This repository and the `v0.1.24` GitHub Release carry the rebuilt 0.1.24 `OvertimeNHL24.exe` (Windows x64).

It is a fork of [Overtime](https://github.com/MatusRiedl/nhl19-pc-online-overtime) by MatusRiedl / Iksperial for NHL 19,
with the same window and way of working. There is no online play and no analytics: nothing connects to the internet
when the app starts.

## Download and first-time setup (start here)

**You need:** Windows 10/11 (64-bit), your own dumped NHL 24 game files (no game files are in this repository or
linked from it), and the downloaded folder somewhere you can write to (for example `C:\Apps\PC Gaming\Overtime-NHL24`).

1. **Get the app.**
   - **Easiest — everything in one ZIP:** on the repository page press **Code → Download ZIP**, extract it. The ZIP
     contains `OvertimeNHL24.exe`, the included emulator build (`emulator\dist\`, the Tallcedar-native build: HajDEO
     v0.9.5 + hilals v1.0.2 + Utah Mammoth + the video-memory fix) and the source. The build renames Arizona to Utah in
     game on APP_VER 01.00 and 01.60 by itself; the 64 bundled Mammoth logos/textures are applied by Setup automatically
     when missing (or with **Apply Utah update to all builds**; **Restore stock Utah files** reverts them). Setup also
     attempts the team-colour edits to the game's databases and arena lighting (fixed in code in 0.1.25, needs an in-game check; your roster saves are not edited). A hilals build whose game is APP_VER 01.00 gets the
     rebuilt hilals v1.0.2 `nhl24.exe` from release `v0.1.7` (backup `nhl24.exe.hilals-1.0.2.stock` kept); on 01.60
     hilals' own exe stays. Then skip to step 3.
   - **Or just the app:** download `OvertimeNHL24.exe` from the
     [Releases page](https://github.com/tallcedar-iptv/Overtime-NHL24/releases) into its own folder. You will then
     download a build from inside the app in step 4.
2. **Put your game files in `game\`.** Inside the extracted folder create `game\` (if it is not there) and copy your
   dumped NHL 24 game files into it. `game\eboot.bin` must be there. No game files are included.
3. **Start `OvertimeNHL24.exe`.** Windows SmartScreen may warn because the exe is unsigned: **More info → Run anyway**.
4. **In Setup:**
   - press **Find game…** and pick your `game\` folder (this points every build at the one game folder);
   - pick a build in the list — *Tallcedar-native* is included and picked first — or press
     **Download hilals** / **Download HajDEO** to fetch one of those builds from GitHub into this folder (needs the
     internet). Setup applies the 64 bundled Utah logos/textures to the Tallcedar-native build (no internet needed), and
     attempts the team-colour edits to the game's databases and arena lighting (fixed in code in 0.1.25, needs an in-game check); **Apply Utah update to all builds**
     re-applies them to every hilals/Tallcedar-native build (no custom roster slot, your roster saves untouched), and
     **Restore stock Utah files** reverses the textures and colour edits. On a hilals
     build with APP_VER 01.00 and hilals' shipped v1.0.2 `nhl24.exe`, the same update (or the automatic first Setup
     look) also replaces `nhl24.exe` with the rebuilt hilals 1.0.2 from release `v0.1.7` (about 60 MB, pinned SHA-256,
     hilals' own file kept beside it as `nhl24.exe.hilals-1.0.2.stock`; on APP_VER 01.60 hilals' own exe is kept);
   - open a roster under **Which roster do you work on?** (if the list is empty, start NHL 24 once, go to **Customize
     Rosters** and save a custom roster), or press **Play NHL 24**.
6. **To update rosters to today's NHL:** open **Patch** → choose **Roster update** (today's NHL rosters and lines
   only) or **Roster + ratings** (also the Ratings Model for every NHL and AHL player) → **Check** →
   **Apply** → **Save**. The full walk-through is below under *Update your rosters to today's NHL*.

Everything after this section is the detailed reference: folder layout, every setting, the rating model, how the app
updates itself, and how to rebuild it.

## You need

- Windows 10/11 (x64).
- Your own dumped NHL 24 game files in `game\` in this folder: `game\eboot.bin` must be there. No game files are in
  this repository.
- An emulator build. One is included: `emulator\dist\` (the Tallcedar-native build: HajDEO v0.9.5 + hilals v1.0.2 +
  Utah Mammoth + the video-memory fix; see `emulator\README.md`). hilals' DLSS build and HajDEO's own build can be downloaded from their
  GitHub pages inside the app (Setup, *Download hilals* / *Download HajDEO*).

## What you get and what you must supply

**Included in the repository ZIP / release:**
- `OvertimeNHL24.exe` — the Windows app (also attached to each GitHub Release; the app updates itself from the newest
  published Release that has this asset).
- `source\` — the app source and tests.
- `emulator\dist\` — the included Tallcedar-native emulator build (patched HajDEO + hilals build with the Utah rename and
  memory fix). **Only the repository ZIP contains `emulator\dist\`**; if you download only the release `OvertimeNHL24.exe`,
  use Setup → **Download hilals** or **Download HajDEO** to fetch a build (or extract the repository ZIP).
- The **scorebug style movies** `score_clock_espn.gfx` (ESPN+) and `score_clock_prime.gfx` (NHL on Prime Video), plus
  the offline high-resolution previewer (`preview.html`, `espn.swf`, `prime.swf`, Ruffle) are included in
  `source\overtime_roster\assets\scorebug\` and bundled in `OvertimeNHL24.exe`.
- The **Utah Mammoth bundle** (`source\overtime_roster\assets\utah\`: 64 DDS textures, manifest and team-colour
  edit values) is included and applied by Setup; the logos/textures and naming work, while the team-colour edits do
  **not** fix the persistent red in-game backgrounds. **Restore stock Utah files** removes/restores the bundle.
- No NHL 24 game files, no US 1.60 update, no Oodle DLL, no `nhl_game-meta.xml`, no `.cimspkg` mod package and no
  `ratings.json` are bundled or shipped. All other game-derived/third-party inputs come from your own copy.

**You must supply:**
1. **Your own dumped NHL 24 US base 01.00 game files** (`CUSA37933`) in `game\` (`game\eboot.bin` and `game\Data\`).
   EU `CUSA37934` is read-only/unsupported for writes.
2. **Your own US 1.60 update** — **YES, you need to bring this file.** Overtime does not include or download it. Supply
   either your fake-signed US 1.60 PKG (`CUSA37933`, patch 01.60) or an extracted `game-UPDATE` folder. In Overtime open
   **Suite → Game → US 1.60 update**, press **Choose PKG…** or **Choose game-UPDATE folder…**, then **Check update** and
   **Install update**. Close NHL 24 first and have about 6 GB free; Overtime verifies the 24 stock US 1.60 targets, backs
   up the previous `game-UPDATE`, swaps atomically and can roll back. It never edits `game\`. Without US 1.60, Overtime
   can read/preview but Suite game-file writes and Mods install are refused (US 01.00 base alone is read-only for writes).
3. **Optional Oodle library `oo2core_9_win64.dll`** — **not required for playing the game or for Patch roster updates**,
   but needed for Oodle-compressed game data (most Suite texture reading/previews and some Suite game-file reads/writes).
   Bring your own copy, put it next to `OvertimeNHL24.exe`, in the app folder or in your Centre Ice Mods folder (Overtime
   discovers it read-only, never downloads or bundles it), or set it explicitly in **Suite → Settings**.
4. **Scorebug — EA default, ESPN+ or NHL on Prime Video; style movies included.** **You do not need
   `CenterIceModdingSuite.exe` or the Centre Ice mod package for the Scorebug tab.** Overtime saves the game's original
   EA scorebug before its first scorebug write, so choosing **EA default → Restore EA default** puts EA's original
   scorebug back without undoing other Overtime changes. **ESPN+** and **NHL on Prime Video** use the bundled style
   movies automatically (`Source: Bundled with Overtime`), alongside the settings editor, `.nhl24bug` pack
   import/export, schematic preview, in-game readout and gated apply engine. When the selected style/settings are
   already in the game, Write to game is disabled with a clear note; editing a setting re-enables it. If you want a
   different style movie, point Suite → Settings at a style folder; a `CenterIceModdingSuite.exe` bundle or the game's
   own legacy scoreclock movie (when it carries a settings block) also still work as overrides/fallbacks. Nothing is
   downloaded.
5. **Optional Centre Ice `.cimspkg` mod package** (for example `Center Ice mod 2026.12.15.cimspkg`) — your own local
   package for the **Mods** tab; none is bundled or downloaded. It is **not needed** for the roster patch, Scorebug,
   game setup or Suite tools; the scorebug styles are already included in Overtime. The 2026.12.15 package is one
   whole-package install (59 TOC/CAS entries): rosters as of
   2026-12-14 (trades, call-ups, AHL rosters, Daily Faceoff lines), 2026-27 captains/alternates, NHL goalie home masks
   and changed-team goalie gear colours. It contains **no scorebugs, no jersey/arena visual mods, no Be A Pro goalie
   changes and no NHL 27 jersey/texture catalogue**, and it does not give the Suite extra textures to load. It changes
   game files (so it affects Play Now/Franchise until you load a custom roster); Overtime backs it up and can revert it.
6. **Optional `nhl_game-meta.xml`** for the Teams & DB editor's field labels — auto-discovered from your game files/cache
   or chosen from your own files; without it fields fall back to short tags.
7. **Utah Mammoth bundle** — the 64 DDS textures and team-colour edit values are bundled (`assets/utah/`, owner-authorized);
   Setup copies the textures/logos and patches `nhl_game.db` / `initial_experience.db` and the arena lighting file (never your `RosterCustom*` saves)
   through a backed-up Suite transaction (hilals' Utah pack plus Overtime additions, credited in `NOTICE.md`). **The
   colour edits do not fix the red team-select/menu backgrounds; they remain red in game.** A hilals build on APP_VER
   01.00 also gets the pinned rebuilt hilals 1.0.2 exe (backup kept). The Tallcedar-native `nhl24.exe` already renames
   Arizona to Utah in game. **Restore stock Utah files** reverts the textures and colour edits.

### Fresh slate: from only your US 01.00 game files to playing

1. On the GitHub repository page press **Code → Download ZIP** (recommended: it includes `emulator\dist\`), or download
   `OvertimeNHL24.exe` from the Releases page; extract/move it to a writable folder such as `C:\Apps\PC Gaming\Overtime-NHL24`.
2. Put your dumped US 01.00 game files in `game\` (`game\eboot.bin` and `game\Data\` must be there).
3. Start `OvertimeNHL24.exe` (SmartScreen: **More info → Run anyway**), open **Setup**, press **Find game…**, pick `game\`,
   and pick the included **Tallcedar-native** build (or press **Download hilals** / **Download HajDEO** if you downloaded
   only the exe). Setup applies the bundled Utah Mammoth logos/textures automatically and attempts the team-colour
   edits (fixed in code in 0.1.25, needs an in-game check); use **Apply Utah update to all builds** for the other builds
   or **Restore stock Utah files** to revert.
4. Bring your own US 1.60 update and apply it with **Suite → Game → US 1.60 update** (`Choose PKG…` or
   `Choose game-UPDATE folder…` → `Check update` → `Install update`, game closed, ~6 GB free). This is required for
   Mods and Suite writes; `game\` is never changed.
5. Press **Play NHL 24** once; in NHL 24 go to **Customize Rosters** and save a custom roster (create one if needed).
   Return to Overtime and open that roster under Setup → **Which roster do you work on?**.
6. Open **Patch** → choose **Roster update** or **Roster + ratings** (AHL clubs and New AHL players are on by default) →
   **Check** → **Apply** → **Save**. Then in NHL 24 go to **Customize Rosters → Load Custom Roster**, pick the saved
   custom roster, and start a new Play Now, Season or Franchise. A Franchise already in progress keeps the roster it was
   created with; Overtime only edits the custom roster save, not the game's base database or existing Franchise saves.
7. Optional: put your own `oo2core_9_win64.dll` beside the exe for Suite texture tools and the Utah colour database edits;
   install your own `.cimspkg` on the **Mods** tab; use **Suite** for textures/scorebug/DB/package/US 1.60 tools — the
   Scorebug page offers **EA default** (restores the game's original scorebug), **ESPN+** and **NHL on Prime Video**
   (bundled style movies), so it works without `CenterIceModdingSuite.exe` or the mod package. **What changes with the Centre Ice mod?**
   Without it you have stock game files plus whatever you change in your custom roster saves (Overtime's roster patch does
   not need the mod). With it, the mod's 59 game-file entries replace the stock rosters/lines/captains/goalie masks/gear
   dataset as above; its ratings/rosters are its own 2026-12-14 data, not Overtime's custom roster. Loading a custom
   roster switches gameplay/roster use to that save.

## Folder layout

    Overtime-NHL24\
      OvertimeNHL24.exe   the app, ready to run (source\packaging\build.ps1 rebuilds it)
      source\        the app's source (Python 3.12, pywebview, React + htm)
      emulator\
        dist\        the included Tallcedar-native build: nhl24.exe, its DLLs, user\ (settings, patches; Utah textures are added by the app), licences, source patch
        hilals-1.0.2-utah.patch  GPL source patch for the rebuilt hilals v1.0.2 nhl24.exe (release asset hilals-nhl24-1.0.2-utah.exe, not bundled in dist\)
        src\         the earlier HajDEO memory-fix baseline source (GPL-2.0-or-later)
        README.md    about the included Tallcedar-native build and its source
      game\          your NHL 24 game files (you add these)
      NHL24-PC-v...  hilals / HajDEO builds you add or download

The app looks for builds only inside this folder: a subfolder with `nhl24.exe` is hilals' build when `bbport_dlss.dll`
is beside it, HajDEO's without; `emulator\dist\` (with its `tallcedar-native.txt` marker) is the Tallcedar-native build, which
is picked first. Every build plays the one game in `game\` and keeps its own saves, settings and shader cache in its own
`user\` folder.

## Run it

Double-click `OvertimeNHL24.exe`. (Windows SmartScreen may warn because it is unsigned: **More info → Run anyway**.) It
was built from `source\` with PyInstaller; `source\packaging\build.ps1` rebuilds it.

**First start**

1. Put your dumped NHL 24 game files in `game\` (`game\eboot.bin` must be there).
2. Start `OvertimeNHL24.exe` and open **Setup**.
3. Press **Find game…** and pick the `game\` folder. This points every build at that one game folder.
4. Pick the build in the build list: *Tallcedar-native* is included and picked first; press
   **Download hilals** or **Download HajDEO** to fetch one of those builds from GitHub into this folder.
5. Open a roster (Setup → **Which roster do you work on?**) — see the roster guide below — or press **Play NHL 24**.

Or run it from source (Python 3.12):

    cd source
    py -3.12 -m pip install pywebview==6.2.1 certifi lz4 xxhash
    py -3.12 -m overtime_roster              # its own window
    py -3.12 -m overtime_roster --browser    # or in your browser

## Update your rosters to today's NHL — step by step

The roster update works on **the open roster** of the build picked in Setup. Everything happens in the app first and is
written to disk only when you press **Save**. Your rosters are never touched while NHL 24 is running.

### Before you start

- Close NHL 24: the app refuses to save while the game is open.
- In **Setup**, pick the build (each build has its own rosters) and open the roster you want to update: under **Which
  roster do you work on?** click it. If the list is empty, start NHL 24 once, go to **Customize Rosters** and save a
  custom roster; it then appears in the list.
- First time: save the result as a **new** roster (step 6) so the one you started from stays as it was.

### The steps (Patch tab)

1. Open **Patch**. The **Roster update** card is the big one at the left.
2. Under **What to patch**, pick one of the two:
   - **Roster update** — today's NHL rosters, lines and numbers only. Nobody's existing rating is changed (a new
     player's overall is still an estimate from this season's numbers).
   - **Roster + ratings** — the same roster/line update, plus the calibrated raw-stat Ratings Model for
     every NHL and AHL player in the open roster. It is not an exact reproduction (calibrated estimate:
     see *The Ratings Model* below). Once applied, a later Check finds it already applied and says the
     roster is up to date; roster and line changes that appear later still apply. The app remembers each roster's
     ratings from before the model wrote them (per build and slot), so the model does not stack on itself. If you
     change a player's rating by hand or restore an older backup, that rating becomes his new starting point.

   Then, under **Parts of the update**, choose what the roster update may change:

   | Part | Default | What it does |
   |---|---|---|
   | Player moves | on | Puts every real NHL player who is in the roster on his current club (NHL.com). |
   | New players | on | Creates real NHL players the roster does not have yet. Their overall is an estimate from this season's numbers, capped at 84. Source: NHL.com. |
   | Players who left | on | Takes off an NHL club the players no longer on its real list: to the AHL club that lists them if AHL data is on, else to the free agents. Players Daily Faceoff lists as hurt stay. Sources: NHL.com, Daily Faceoff, AHL. |
   | Jersey numbers | on | The numbers the players wear now; whoever wore it gives way. Source: NHL.com. |
   | Captains | on | The C and the A's from each club's last game report. A captain who missed that game keeps his C. Source: NHL.com game reports. |
   | Real lines | on | Lines, defence pairs, goalies, power play and penalty kill as Daily Faceoff last listed them. What it does not list is dealt. Source: Daily Faceoff. |
   | AHL clubs | on | Puts players the game has on the AHL club that lists them; AHL players on no AHL list go to free agents. Source: theahl.com. |
   | New AHL players | on | Also makes the AHL players the game does not have (a few hundred, estimated ratings). Needs AHL clubs. |

   The Ratings Model is not in this list: the two **What to patch** modes above choose it. You can change
   the switches at any time; with a comparison on the page it is made again without downloading again.
3. Press **Check** (or **Update & save** below for Check + Apply + Save in one step). The app downloads today's numbers
   and compares the open roster with them. **Nothing has changed yet.** Where the numbers come from: NHL.com rosters,
   season numbers and game reports; Daily Faceoff lines and injuries; theahl.com when AHL is on; and in **Roster +
   ratings** the Ratings Model reads MoneyPuck.com public `seasonSummary` CSVs, NHL Edge, NHL.com club stats
   and the AHL hockeytech feed stats. Nothing is fetched at startup or on tab show; only Check downloads. Copies are
   cached for 10 minutes (the first Check in Roster + ratings takes a minute or so: every skater's Edge numbers are
   fetched). If a site cannot be reached, the copy saved from before is used and the source line says so; without a
   saved copy, that part is left out and the preview tells you (for example, without Daily Faceoff the update holds
   back releases, because it cannot tell who is hurt).
4. Review the preview:
   - **Changed by you** — changes that would undo what you edited by hand (moved, created, traded or released a player,
     gave a number or letter, set a club's lines). They are kept unless you tick **Change it**.
   - **Changes by club** — press a club's name to see each change and untick single ones; the tick beside the club
     leaves the whole club as it is.
   - **Ratings Model** — shown in the Roster + ratings mode: how many roster players were evaluated,
     how many NHL/AHL players were modelled (NHL and AHL counts), how many other-league players (ECHL, European,
     junior, legacy, free agents) stay unchanged, and how many would change or kept their prior rating with a
     low-confidence reason. Press **See every NHL/AHL player's old and new overall** for the whole list: league,
     old → new overall, group ratings, every attribute that would change, confidence tag (`high`, `low`, `skipped`)
     and reason. Untick a player in his club's list to leave him out.
   - **To know** — warnings and notes from the download.
   - **What's in your roster now** (right) — the counts from the open roster itself, and how far it is from today's NHL.
5. Press **Apply N changes**. The changes go into the open roster as one undo step; **Undo the update** takes the whole
   update back. Nothing is on disk yet: the game does not see it until you save.
6. Press **Save**: the Save row directly under the update on Patch, or the Save bar at the bottom of Roster / Lines /
   Strategy (Ctrl+S also saves). **Update this roster** writes over the open roster; choose **Save as a new roster**,
   type a name and press **Save as new** to keep the original and write a new slot. Before writing, the app keeps a backup copy of the slot in `%LOCALAPPDATA%\OvertimeNHL24\backups`,
   writes, reads back and checks. It will not save while NHL 24 is running. **Update & save** on the Patch card does
   Check, Apply and Save together (changes you made by hand stay for review); the Patch card also lets you pick a saved
   roster directly when none is open, and remembers the last roster per build.
7. In NHL 24 go to **Customize Rosters**, **Load Custom Roster** and pick the slot the app saved (its label is shown on
   the card). The game uses it for a new **Franchise** or Season started after loading it; a Franchise already in
   progress keeps the roster it was created with. Only real roster files are changed — nothing in game\ is touched.

### The Ratings Model (Roster + ratings)

- Off by default: the default mode is **Roster update**, which changes no existing rating; only new players get the
  estimated overall above. Choose **Roster + ratings** to include the model. A model run is not stacked on itself:
  after it is applied, the next Check plans no rating change and the roster shows **up to date — changes already
  applied**; roster and line changes that appear later still apply.
- **What it reads (user-triggered Check only):** NHL players use MoneyPuck.com public `seasonSummary` skater/goalie CSVs
  (current + prior seasons; listed public CSVs only, free for non-commercial use, cached per user, credit
  **MoneyPuck.com**), NHL Edge current-season skater numbers and NHL.com club stats. AHL players use the public AHL
  hockeytech feed (bootstrap seasons/teams plus skater and goalie season stats, current + prior regular seasons,
  cached). Nothing is fetched at startup or on tab show, and nothing is applied automatically.
- **Scope:** every NHL (clubs 1-32) and AHL (clubs 37-68) player in the open roster is rated. ECHL, European, junior,
  legacy and free-agent players are outside the model scope: their ratings are left unchanged and the preview counts
  them as **other leagues unchanged**, not as skipped noise. The counts show the total roster players evaluated, the
  NHL/AHL players modelled (with NHL and AHL split) and the other-league players left unchanged.
- **How it works:** calibrated constants embedded in the app compute six skater group ratings (shoot, puck, sense,
  skate, physical, defense) or three goalie groups (reflex, control, athletics) from blended current/prior stats with
  exposure shrinkage; the overall uses the proven formula: forwards 16/16/16/20/10/22, defencemen
  9/11/10/11/9/50, goalies 60/20/20, `floor((sum + 30) / 100)` (drop cap `max(start-6, overall)`). Groups map to all 25
  skater / 19 goalie card attributes using this app's estimated offsets; type, role, potential, position, number and
  letters are left alone. Only changed attributes are written and the proven overall is written directly.
- **Limits:** this is not an exact reproduction. Offline validation against the 799-row calibration
  snapshot: skater 5-fold OOF MAE ~0.84 (99% within +/-3), goalie LOO MAE ~0.81 (99% within +/-3); hidden prior
  group vectors and prior-season Edge are approximated. AHL ratings are calibrated to the game's AHL range (mean
  ~70.5, median ~71, range ~54-82; top scorers/starters high 70s/low 80s, depth mid-60s/low 70s) with the same
  overall formulas and attribute mapping. Missing or thin raw data keeps the prior rating with a low-confidence
  reason (picked/hand-set goalies are preserved); skater `gp <= 3` uses the prior season and start.
- **Confidence flags:** `high` — enough current data and confidence; `low` — thin/missing data or anchored to the
  prior rating (reason shown); `skipped` — no usable raw statistics, prior rating kept with the reason shown.
- **Calibration-only file:** `ratings.json` is calibration/validation data only. The app never reads, imports, ships
  or exposes it; there is no third mode, no ratings-file picker and no feed import. External 799-row validation runs
  only in env-gated tests when `OT24_CI_SNAPSHOT`/`OT24_CI_RAW_DIR` are set (skipped when unset; no snapshot data in
  the repo). Credit: **MoneyPuck.com**
  and the **AHL hockeytech feed**.

### Utah Mammoth textures and rename (all builds)

**Utah colours: fixed in code, needs an in-game check.** Earlier releases never wrote the team-colour edits, because Setup looked at the `game` folder instead of the folder above it (this is fixed in 0.1.25). The colours (and the Utah arena lighting) are written the next time Setup runs, and a skipped step is now reported as a problem. Franchises created before the fix keep their stored colours. Roster saves are not edited by the app; existing `RosterCustom*` saves keep their stored (Arizona) colours. After installing a Centre Ice package, apply Utah again.

Overtime bundles the Utah Mammoth textures and team-colour edit values in `source/overtime_roster/assets/utah/` (64 DDS
textures, manifest, colours; hilals' Utah pack plus Overtime additions, credited in `NOTICE.md`, bundled with repository
owner authorization). Setup copies the textures into the build's `user\texture_override`, applies the team-colour edits
through a backed-up Suite transaction, and for a hilals build on APP_VER 01.00 also installs our rebuilt hilals v1.0.2
`nhl24.exe` from release `v0.1.7`:

- **Automatic on a fresh install:** the first time Setup looks at a hilals/Tallcedar-native build whose
  `user\texture_override` has no `.dds` files, the app copies the bundled textures into every hilals/Tallcedar-native
  build and applies the team-colour edits (red backgrounds still remain in game). It also runs automatically when a hilals build has hilals' shipped v1.0.2
  `nhl24.exe` and the game's effective APP_VER (the update overlay in `game-UPDATE` wins) is **01.00**: it downloads the
  rebuilt exe (about 60 MB; progress in the Help bar), checks its pinned SHA-256 and size, keeps hilals' own file as
  `nhl24.exe.hilals-1.0.2.stock` beside it and replaces `nhl24.exe` atomically. Skipped while the game runs or a job is
  busy; **no custom roster is involved**.
- **Apply Utah update to all builds** does the same by hand (or retries after Setup points at the game folder): it
  copies/repairs the bundled textures and applies the colour edits (red backgrounds still remain); no texture download
  is needed. Close NHL 24 first: the app refuses while it is running.
- **Restore stock Utah files** removes/restores the Utah textures and reverses the colour edits.
- Which `nhl24.exe` the hilals build keeps:

  | hilals build's exe | Game APP_VER | What the app does |
  |---|---|---|
  | hilals' shipped v1.0.2 (sha256 `a527ce47…f09a3`) | 01.00 | Replaces it with the rebuilt hilals 1.0.2 (sha256 `b9e6488a…60bed`, 59,892,224 bytes); backup kept as `nhl24.exe.hilals-1.0.2.stock` |
  | hilals' shipped v1.0.2 | 01.60 | Left as hilals ships it (its own exe already has the 01.60 rename hook); no exe download |
  | hilals' shipped v1.0.2 | unknown / other | Left untouched; the status line says which APP_VER was seen |
  | already the rebuilt exe | any | Left alone; no download, no new backup |
  | other version or modified exe | any | Left untouched; the status line says it is not hilals' shipped v1.0.2 program |

  The rebuilt exe is hilals' v1.0.2 with the APP_VER-aware Utah branding hook (tries 01.00 offset `0x25e9580`, then
  01.60 offset `0x256cab0`, with the same 17-byte prologue check, and logs which APP_VER installed). 01.60 is kept as
  hilals ships it; the rebuilt exe's 01.60 branch is source-identical to the Tallcedar-native hook, and was not run on
  01.60 locally (no 01.60 eboot was available to test). All other hilals code, DLLs and the launcher are unchanged. The source patch is `emulator\hilals-1.0.2-utah.patch` (GPL-2.0-or-later).
- **Manual rollback:** close NHL 24, then copy `nhl24.exe.hilals-1.0.2.stock` over `nhl24.exe` in the hilals build
  folder. A 01.00 → 01.60 game update does not auto-restore; the rebuilt exe works on both and the stock backup stays
  beside it.
- **Failures don't undo textures:** the textures are copied first; if the exe download, hash check, backup or replace
  fails (offline, disk, file in use, game started, a conflicting `.stock` file), the status is shown as a caution and
  the copied textures stay. Nothing is ever left half-written.
- Textures: **no roster file or custom roster slot is installed or changed**. Your own rosters are left alone.
- The **Tallcedar-native** `nhl24.exe` (unchanged, bundled in `emulator\dist`) renames the team in game (Arizona →
  Utah, Coyotes → Mammoth, ARI/ARZ/PHX → UTA, arena → Delta Center; the red background colours still remain unfixed)
  and hides the leftover Coyotes crest on the Utah jerseys. This works on **APP_VER 01.00 and 01.60**, needs no Utah
  roster file, and no roster steps: just keep
  updating your own roster with **Patch → Roster update**.
- The Setup card shows the release (or that local textures were used), how many textures and which builds were updated,
  and the hilals `nhl24.exe` state.

Build updates replace program files only, so the installed textures stay.

### What the roster update does not change

- Contracts and salaries (not in this kind of save), injuries (the game stores none in a roster), player photos, and
  leagues other than the NHL and the AHL.
- Existing players' ratings — unless you chose **Roster + ratings**; and then a Check after applying finds no rating
  changes left.
- Anything on disk before you press Save.

### If something looks wrong

- **Undo the update** (in the Roster update card) takes the whole update back while it is the newest edit and unsaved.
  Individual steps can be undone in **My edits** (bottom bar on Roster / Lines / Strategy).
- Every Save keeps the previous slot in `%LOCALAPPDATA%\OvertimeNHL24\backups`.
- The preview always shows what would happen before **Apply**; untick a club, a change or a player to leave it out.

## The other tabs

- **Roster** — the team's players; edit a player's card (attributes, overall, number, position, type, role, potential,
  X-Factors), make a new player, move/trade/release, export/import a spreadsheet. Press **Apply** on the card, then
  save; **My edits** (bottom bar) shows every change and can undo it.
- **Lines** — even strength, power play, penalty kill, 4-on-4, 3-on-3, extra attacker, shootout and letters; click a
  place, then a player. **Deal all lines again** fills them; **Fill from Daily Faceoff** shows what the site lists,
  then applies it. Press **Apply** on the tab, then save.
- **Strategy** — team, forward line and defence pair strategies. Only fields with solid evidence are shown; penalty
  kill and power play are not editable and keep their values. Apply and save as above.
- **F9** in the game — an overlay with FPS, frame time, 1% lows, GPU use, temperature, video memory, CPU, RAM and
  memory growth, colour-coded near the limits, and a session log in the app folder.

## Updating the app itself

Press **Check for updates** in the bottom bar on any tab (its left end also shows the version you have), or open
**About** (top left) and press **Check for updates** there. The app asks GitHub for the newest **published Release**
of its repository ([tallcedar-iptv/Overtime-NHL24](https://github.com/tallcedar-iptv/Overtime-NHL24/releases)) that has
`OvertimeNHL24.exe` attached. If that release's version is newer than the one running, **Update to X** downloads the
asset, checks its size and the release's sha256, puts it beside OvertimeNHL24.exe, then the app closes, replaces itself
and starts the new version. Drafts, pre-releases and ordinary commits to `main` are not offered: only a published
release goes out.

Only the app exe is replaced: builds, the game folder, saves, rosters, settings and backups are never touched. If you run
from source (`py -3.12 -m overtime_roster`), the button only tells you when a newer version exists — update with
`git pull` (or build the exe).

### Full release ZIP and rolling back to an older release

Every GitHub Release carries **two** assets:
- `OvertimeNHL24.exe` — the single-file app for the in-app updater (replaces only the exe).
- `Overtime-NHL24-X.Y.Z.zip` — the complete release snapshot at that tag: `OvertimeNHL24.exe`, `source\` and
  `emulator\` (including `emulator\dist\` and docs/notices). It contains no `game\`, no `game-UPDATE\`, no saves or
  settings, no Oodle DLL, no `.cimspkg` packages and no runtime caches; those are yours and never travel in a release.

To fully reset or roll back to an older release:
1. Close Overtime and NHL 24. Keep your own `game\`, any downloaded hilals/HajDEO builds, and your saves back up.
2. Download that version's `Overtime-NHL24-X.Y.Z.zip` from the Releases page and extract it to a clean folder (or
   `git checkout vX.Y.Z` / download the tag's source ZIP from GitHub).
3. Copy your `game\` folder (and any build/save folders you want to keep) into or beside it. Keep each release's ZIP;
   the old app exe plus the old `emulator\dist\` are the matching pair.
4. Start that release's `OvertimeNHL24.exe`. Game-file changes already applied (US 1.60 update, Mods package, Suite
   texture/scorebug writes) live in `game\`/build folders, not in the exe, so revert them in the app first if you want
   stock game files. Overtime's `%LOCALAPPDATA%\OvertimeNHL24\backups` and the release ZIP do not include your saves or
   game files.

### Publishing a new version (maintainer)

1. Change `VERSION` in `source/overtime_roster/__init__.py` and `version` in `source/pyproject.toml` (for example
   `0.1.2` → `0.1.3`), and add a line for it at the top of `source/CHANGELOG.md`.
2. Build the exe: `cd source` then `powershell -ExecutionPolicy Bypass -File packaging\build.ps1` (it writes
   `OvertimeNHL24.exe` into the repository folder).
3. Commit the source change and `OvertimeNHL24.exe` with the version in the message, and push to `main`.
4. Tag it and push the tag: `git tag -a v0.1.3 -m "Overtime NHL 24 0.1.3"` then `git push origin v0.1.3`.
5. Make the full snapshot ZIP from the tag (not the working tree):
   `git archive --format=zip --prefix=Overtime-NHL24-0.1.3/ v0.1.3 -o Overtime-NHL24-0.1.3.zip`.
6. Make a GitHub Release for the tag (Releases → Draft a new release → tag `v0.1.3`, not a draft, not a pre-release →
   attach `OvertimeNHL24.exe` **and** `Overtime-NHL24-0.1.3.zip` → Publish). The exe asset is what *Check for updates*
   reads; the full ZIP is for clean installs and full rollback.

**This release is the update:** the app's *Check for updates* offers the newest published Release that has
`OvertimeNHL24.exe` attached and whose version is newer than the running app. Pushing to `main` (step 3), a draft or a
pre-release does not reach users — only step 5 does. Tags (step 4) are what make each version point at its commit on
GitHub.

## What it writes

- Its own folder, `%LOCALAPPDATA%\OvertimeNHL24`: settings, logs, cache, and backups of a roster before each Save.
- A roster only when you press Save, and never while NHL 24 runs.
- Each build's own `user\` folder: its settings, controls and saves. Nothing is written into `game\`.

## Licences and credits

The app's source is licensed under **GPL-2.0-or-later** (`LICENSE`). It is built on Overtime (MIT), hilals' NHL 24 Roster
Tool, hilals' and HajDEO's NHL 24 PC builds, shadPS4 (GPL-2.0-or-later), React, htm and Titillium Web. The
Tallcedar-native build under `emulator\dist\` is a modified HajDEO + hilals build, distributed under GPL-2.0-or-later
with its source patch in `emulator\dist\nhl24-tallcedar-native.patch`. The separately released rebuilt hilals v1.0.2
`nhl24.exe` (`hilals-nhl24-1.0.2-utah.exe`, release `v0.1.7`; hilals/nhl24pc tag `v1.0.2` plus our APP_VER-aware Utah
branding hook in `src/common/memory_patcher.cpp`, GPL-2.0-or-later) has its source patch in
`emulator\hilals-1.0.2-utah.patch`. See `NOTICE.md` for the full list.

## How the code is put together

`source\docs\CONTRACT.md` (the app), `source\docs\CORE24.md` (the roster engine) and `emulator\README.md` (the
build). Tests: from `source\`, `py -3.12 -m pytest -q` (the roster tests need `OT24_TEST_SAVES`, a folder with copies of
saves).
