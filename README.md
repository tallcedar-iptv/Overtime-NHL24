# Overtime NHL 24

A Windows desktop app that plays NHL 24 on PC through the community shadPS4-based builds, changes their picture
settings, updates them from GitHub, and edits rosters, lines and strategies in NHL 24's custom roster saves. Rosters,
lines, injuries, numbers and captains can be updated from NHL.com, Daily Faceoff and the AHL, and an optional,
clearly approximate attribute-based rating refresh is included.

Current version: **0.1.7** — every version is tagged `vX.Y.Z` and listed on the
[Releases page](https://github.com/tallcedar-iptv/Overtime-NHL24/releases), newest first (the changes are in
`source/CHANGELOG.md`).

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
     game on APP_VER 01.00 and 01.60 by itself; the Mammoth jersey textures are fetched automatically on first Setup
     when missing (or with **Apply Utah update to all builds**). A hilals build whose game is APP_VER 01.00 gets the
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
     internet). The first time Setup opens with the Tallcedar-native build and no Utah textures in its `user` folder, the
     app fetches hilals' Utah Mammoth textures in the background (needs the internet); **Apply Utah update to all builds**
     re-applies them to every hilals/Tallcedar-native build (no custom roster slot, your rosters untouched). On a hilals
     build with APP_VER 01.00 and hilals' shipped v1.0.2 `nhl24.exe`, the same update (or the automatic first Setup
     look) also replaces `nhl24.exe` with the rebuilt hilals 1.0.2 from release `v0.1.7` (about 60 MB, pinned SHA-256,
     hilals' own file kept beside it as `nhl24.exe.hilals-1.0.2.stock`; on APP_VER 01.60 hilals' own exe is kept);
   - open a roster under **Which roster do you work on?** (if the list is empty, start NHL 24 once, go to **Customize
     Rosters** and save a custom roster), or press **Play NHL 24**.
5. **To update rosters to today's NHL:** open **Patch** → choose **Roster update** (raw updates only) or
   **Roster + ratings** (also the approximate rating refresh) → **Check** → **Apply** → **Save**. The full walk-through
   is below under *Update your rosters to today's NHL*.

Everything after this section is the detailed reference: folder layout, every setting, the rating model, how the app
updates itself, and how to rebuild it.

## You need

- Windows 10/11 (x64).
- Your own dumped NHL 24 game files in `game\` in this folder: `game\eboot.bin` must be there. No game files are in
  this repository.
- An emulator build. One is included: `emulator\dist\` (the Tallcedar-native build: HajDEO v0.9.5 + hilals v1.0.2 +
  Utah Mammoth + the video-memory fix; see `emulator\README.md`). hilals' DLSS build and HajDEO's own build can be downloaded from their
  GitHub pages inside the app (Setup, *Download hilals* / *Download HajDEO*).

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
   - **Roster + ratings** — the same, plus the attribute-based rating refresh (approximate — not EA-accurate). Once
     it is applied, a later Check finds it already applied and says the roster is up to date instead of offering it
     again; roster and line changes that appear later still apply. The app remembers each roster's ratings from before
     the refresh (per build and slot), so the refresh does not stack on itself. If you change a player's rating by
     hand or restore an older backup, that rating becomes his new starting point and the refresh can apply to him
     again.

   Then, under **Parts of the update**, choose what the roster update may change:

   | Part | Default | What it does |
   |---|---|---|
   | Player moves | on | Puts every real NHL player who is in the roster on his current club (NHL.com). |
   | New players | on | Creates real NHL players the roster does not have yet. Their overall is an estimate from this season's numbers, capped at 84. Source: NHL.com. |
   | Players who left | on | Takes off an NHL club the players no longer on its real list: to the AHL club that lists them if AHL data is on, else to the free agents. Players Daily Faceoff lists as hurt stay. Sources: NHL.com, Daily Faceoff, AHL. |
   | Jersey numbers | on | The numbers the players wear now; whoever wore it gives way. Source: NHL.com. |
   | Captains | on | The C and the A's from each club's last game report. A captain who missed that game keeps his C. Source: NHL.com game reports. |
   | Real lines | on | Lines, defence pairs, goalies, power play and penalty kill as Daily Faceoff last listed them. What it does not list is dealt. Source: Daily Faceoff. |
   | AHL clubs | off | Puts players the game has on the AHL club that lists them. Source: theahl.com. |
   | New AHL players | off | Also makes the AHL players the game does not have (a few hundred, estimated ratings). Needs AHL clubs. |

   The attribute-based rating refresh is not in this list: the **What to patch** mode above chooses it (see the
   section below). You can change the switches at any time; with a comparison on the page it is made again without
   downloading again.
   The rating refresh is not in this list: the two modes above choose it.
3. Press **Check** (or **Update & save** below for Check + Apply + Save in one step). The app downloads today's numbers
   and compares the open roster with them. **Nothing has changed yet.** Where the numbers come from: NHL.com rosters,
   season numbers and game reports; Daily Faceoff lines and injuries; theahl.com when AHL is on; and for the rating
   refresh NHL Edge. They are cached for 10 minutes (the first Check with the rating refresh on takes a minute or so:
   every skater's Edge numbers are fetched). If a site cannot be reached, the copy saved from before is used and the
   source line says so; without a saved copy, that part is left out and the preview tells you (for example, without
   Daily Faceoff the update holds back releases, because it cannot tell who is hurt).
4. Review the preview:
   - **Changed by you** — changes that would undo what you edited by hand (moved, created, traded or released a player,
     gave a number or letter, set a club's lines). They are kept unless you tick **Change it**.
   - **Changes by club** — press a club's name to see each change and untick single ones; the tick beside the club
     leaves the whole club as it is.
   - **Attribute-based rating refresh (approximate — not EA-accurate)** — shown in the Roster + ratings mode: how
     many players would change and how many were skipped and why, or that no rating changes are left (already
     applied — up to date). Press **See every player's old and new overall** for the whole list: old →
     new overall, every attribute that would change, and a confidence tag (`high`, `low`, `skipped`). Players with
     enough games change (`high` and `low`); `skipped` players are left as they are, unless they are under 75 (then
     they are raised to 75 and marked `low`). Untick a player in his club's list to leave him out.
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

### The attribute-based rating refresh (approximate — not EA-accurate)

- Off by default: the default mode is **Roster update**, which changes no existing rating; only new players get the
  estimated overall above. Choose **Roster + ratings** to include it. A refresh is not stacked on itself: after it is
  applied, the next Check asks for no rating change and the roster shows **up to date — changes already applied**.
- It is a guess from numbers, **not EA's ratings formula**, and does not claim to reproduce it.
- **What it reads:** what a player does *per 60 minutes of ice time* over up to three seasons (the current one and the
  two before, weighted 0.5 / 0.3 / 0.2): points, goals, assists, shots and power-play goals per 60, plus ice time per
  game, plus/minus, face-offs, and NHL Edge (skating speed, speed bursts per 60, shot speed, defensive-zone share).
  Rate stats put a 13-minute third-liner on the same scale as a 20-minute first-liner. Goalies: save percentage, goals
  against per 60, shots against per game, starts and wins — used only to nudge them: save percentage alone cannot
  tell a good goalie from a busy one, so a goalie's stored rating keeps most of the weight (at most ±4 points plus
  the age curve's pull). Goalies have their own age curve, declining from 33 and steep after 35: an old goalie on a
  poor year drops further, while a starter in his prime keeps his rating.
- **Small samples are pulled toward the league rate** (per-60 rates by minutes played, save percentage by shots), so a
  hot streak in a handful of games cannot make a superstar; a player needs at least one season of 20 NHL games (10 for
  goalies) to be rated at all. Playing time counts too, and so does **age**: a young player on a rising rate gets a
  few points more (around +4 at 21–22, +3 at 24, falling to 0 by 27–28 and a little less past 30) — that is why
  young players are no longer stuck at an old low rating. So a top young scorer can sit near the stars, and an
  ordinary season barely moves a settled player.
- **Defencemen keep much of their stored rating.** Their defensive play (positioning, blocks, matchups) is not in the
  numbers read here, so the model may only pull them so far: 85% of the model at 23 and under, 50% at 24–28, 35% at
  29 and over. A refresh lifts a defenceman at most 15 points (10 at 24 and over) and drops him at most 4 points (3
  at 24–28, 2 at 29 and over). A big offensive season lifts a defenceman without making him the league's best; a
  good defensive defenceman such as a top-pair shutdown player cannot be buried by a low-scoring year.
- **Nobody on an NHL club roster ends below 75.** A target under 75 is lifted to 75. A player the numbers cannot rate
  (too few NHL games, no type or numbers, too few peers) but who is on an NHL roster is lifted to 75 too, by the same
  attribute shift, and marked `low` with the reason "below the 75 roster minimum". AHL and free-agent players are not
  touched by this.
- Players are compared inside their position group (forwards, defencemen, goalies); a group under 10 players with
  enough data is skipped. Playing type (Sniper, Playmaker, Two-way forward, Power forward, Grinder, Enforcer,
  Offensive / Defensive / Two-way / Enforcer defenceman; goalies) decides which attributes carry the change and how the
  stat profile shapes them.
- It writes **attributes only**: shooting (wrist and slap accuracy and power), hands (puck control, passing, deking),
  skating (speed, acceleration, agility), face-offs for centres, and awareness, defence, body and strength as fits the
  type; goalies get goalie attributes only (angles, rebound control, vision, shot recovery, poise). The stored overall
  then follows the attributes through the same formula the app uses when attributes are edited on a player's card; it
  is never set on its own. Playing type, role, position, potential and X-Factors are left alone. An attribute changes
  only when it would move by **2 points or more**.
- **Confidence flags** in the preview:
  - `high` — two or more seasons, a full season's games over them (82 skaters, 40 goalies), and NHL Edge for skaters.
  - `low` — fewer games, one season, or no NHL Edge numbers. Computed the same way and **applied too** when ticked,
    but listed as low confidence so you know the sample is thin (or you can untick him). **No NHL Edge numbers** is not
    a skip: Edge is only the skating and shot-speed supplement, so without it he is still rated from his NHL.com
    season numbers (missing Edge inputs count as neutral). A player with too few NHL games (under 20 in every season,
    or 10 for goalies — usually a rookie or a first few games) is `skipped` instead and keeps his stored rating, except
    that the 75 floor lifts him if he is under it: a stored 77 stays 77.
  - `skipped` — too few NHL games to rate (no season of 20 for skaters, 10 for goalies), no type in the roster, or the
    roster is not the format this reads. Nothing is written for him, and the reason is shown — except the roster floor:
    if he is on an NHL club roster and under 75 he becomes `low` and is raised to 75.

### Utah Mammoth textures and rename (all builds)

The hilals build ships its **Utah Mammoth** textures as a separate release asset (`NHL24-Utah-Roster-*.zip`). The app
uses only the `.dds` textures (not committed to this repository — they are modified game art), and for a hilals build on
APP_VER 01.00 it also installs our rebuilt hilals v1.0.2 `nhl24.exe` from release `v0.1.7`:

- **Automatic on a fresh install:** the first time Setup looks at a hilals/Tallcedar-native build whose
  `user\texture_override` has no `.dds` files, the app fetches the textures on its own (downloads hilals' pack asset,
  takes the textures only) and copies them into every hilals/Tallcedar-native build. It also runs automatically when a
  hilals build has hilals' shipped v1.0.2 `nhl24.exe` and the game's effective APP_VER (the update overlay in
  `game-UPDATE` wins) is **01.00**: it downloads the rebuilt exe (about 60 MB; progress in the Help bar), checks its
  pinned SHA-256 and size, keeps hilals' own file as `nhl24.exe.hilals-1.0.2.stock` beside it and replaces `nhl24.exe`
  atomically. Skipped while the game runs or a job is busy; **no custom roster is involved**.
- **Apply Utah update to all builds** does the same by hand (or retries after an offline first start): if any of those
  builds already has the textures they are copied to the others without downloading; otherwise the newest hilals release
  with the Utah asset is downloaded and checked against GitHub's sha256. The scripts inside hilals' zip are never run.
  Close NHL 24 first: the app refuses while it is running.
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
  Utah, Coyotes → Mammoth, ARI/ARZ/PHX → UTA, arena → Delta Center) and hides the leftover Coyotes crest on the Utah
  jerseys. This works on **APP_VER 01.00 and 01.60**, needs no Utah roster file, and no roster steps: just keep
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

### Publishing a new version (maintainer)

1. Change `VERSION` in `source/overtime_roster/__init__.py` and `version` in `source/pyproject.toml` (for example
   `0.1.2` → `0.1.3`), and add a line for it at the top of `source/CHANGELOG.md`.
2. Build the exe: `cd source` then `powershell -ExecutionPolicy Bypass -File packaging\build.ps1` (it writes
   `OvertimeNHL24.exe` into the repository folder).
3. Commit the source change and `OvertimeNHL24.exe` with the version in the message, and push to `main`.
4. Tag it and push the tag: `git tag -a v0.1.3 -m "Overtime NHL 24 0.1.3"` then `git push origin v0.1.3`.
5. Make a GitHub Release for the tag (Releases → Draft a new release → tag `v0.1.3`, not a draft, not a pre-release →
   attach `OvertimeNHL24.exe` → Publish).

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
