# Overtime NHL 24

Overtime NHL 24 is a Windows app that starts NHL 24 on PC, sets its picture options, and edits the rosters, lines and
strategies in your custom roster saves. It can update a roster to today's NHL from NHL.com, Daily Faceoff and the AHL,
rate NHL and AHL players from raw stats with a Ratings Model, and install Utah Mammoth textures. A Suite
tab handles textures, the scorebug and the arena center logos.

You supply your own NHL 24 game files. The repository holds none.

| | | |
|---|---|---|
| ![Setup tab](docs/screenshots/setup.png) | ![Roster tab](docs/screenshots/roster.png) | ![Scorebug page in the Suite tab](docs/screenshots/suite-scorebug.png) |

Current version: **0.1.43**. Every version is on the
[Releases page](https://github.com/tallcedar-iptv/Overtime-NHL24/releases), newest first.

## Getting started

You need Windows 11 or 10 (64-bit) and your own dumped NHL 24 game files (`game\eboot.bin` and `game\Data\`). The
emulator reserves 8.2 GB of memory when the game starts, and Setup warns you when less than 5 GB of RAM is free. The
DLSS upscaler needs an NVIDIA graphics card and `nvngx_dlss.dll`.

1. Open the [Releases page](https://github.com/tallcedar-iptv/Overtime-NHL24/releases). Download
   `Overtime-NHL24-X.Y.Z.zip` and extract it to a folder you can write to, for example
   `C:\Apps\PC Gaming\Overtime-NHL24`. The ZIP holds `OvertimeNHL24.exe`, the included emulator build in
   `emulator\dist\` and the source. If you download only `OvertimeNHL24.exe`, put it in its own folder; Setup can
   download an emulator build for you.
2. Copy your NHL 24 game files into a `game\` folder.
3. Start `OvertimeNHL24.exe`. If Windows SmartScreen warns about an unsigned app, choose **More info**, then
   **Run anyway**.
4. On **Setup**, press **Find game...** and pick that `game\` folder. Pick a build in the list: **Tallcedar-native** is
   included in the ZIP. With only the exe, press **Download hilals** or **Download Hajdeo**.
5. Press **Play NHL 24** (top right). In the game, open **Customize Rosters** and save a custom roster once, so the app has
   one to work on.
6. Back in Overtime, pick that roster under **Which roster do you work on?**. Open **Patch** and press **Check**, **Apply**,
   then **Save**. In NHL 24, use **Customize Rosters**, **Load Custom Roster**, then start a new Franchise or Season.

Suite writes and the Mods tab also need your own US 1.60 update. See [What you bring](#what-you-bring).

## A tour of the app

The app has seven tabs: Setup, Patch, Roster, Lines, Strategy, Mods and Suite. Click one in the rail at the top. The
Help bar at the bottom says what the tab in front of you does and what Enter will do. On Roster, Lines and Strategy the
Save bar sits above the Help bar. **My edits** lists every change and can undo it.

| Key | What it does |
|---|---|
| **Ctrl+1** to **Ctrl+7** | Go to a tab |
| **Q** and **E**, or **Ctrl+Page Up** and **Ctrl+Page Down** | Go one tab left or right |
| **Alt+Up** and **Alt+Down** | Previous or next team on Roster, Lines and Strategy |
| **D** | Open the Details drawer (session log) |
| **Ctrl+S** | Save |
| **F9** (in the game) | Cycle the performance overlay |

### Setup
![Setup tab](docs/screenshots/setup.png)

- Pick the game folder, the build and the roster you work on.
- Set output size, display mode, frame rate and upscaler for the build, and rebind controls.
- **Experimental frame generation** (on a 1.1.6 or newer Tallcedar-native build, an RTX 40 or 50 card and with NVIDIA's
  six files beside `nhl24.exe`; those files do not come with Overtime). It works the card much harder:
  use it with 12 GB or more of graphics memory. Turning it on turns V-Sync off and turning it off puts V-Sync back as it was.
- **Hide Overtime while you play** (on by default, in Boost performance) steps the app aside once NHL 24's window is there and
  brings it back when the game closes.
- **Franchise copies** lists changed `BeAGM` Franchise saves copied before Play, with **Put back**.
- **Apply Utah update to all builds** adds the Utah Mammoth textures and colours to hilals, HajDEO and Tallcedar-native,
  with a line per build. Nothing is applied by itself; every build gets Utah only when you press this. **Restore stock
  Utah files** takes them out of every game folder the button changed, and nothing puts them back until you press Apply
  again. **Check Utah colours** says whether the colours are in your game files.
- Press **Check again** if a warning (a missing DLL, low memory) is shown, then **Play NHL 24**.

### Patch
![Patch tab](docs/screenshots/patch.png)

- **Roster update** brings the open roster to today's NHL: moves, new players, who left, jersey numbers, captains,
  Daily Faceoff lines and AHL clubs. Each part has a switch.
- **Roster + ratings** adds the Ratings Model, which rates NHL and AHL players from raw stats.
- Press **Check** to see what would change. Nothing is written until you press **Apply**, then **Save**.
  **Update & save** does all three. After a Check, **Save this update as a file** writes an `.otroster` file and **Use an update
  file** opens it on another folder or PC without internet; **Check for today's update** goes back to live sites.
- **Franchise ages** moves birth dates 3 years back, because Franchise starts in 2023. Players then have their real ages
  in a new Franchise. The app goes on showing real ages, and **Back to real birth dates** takes it back.
- **Prospects update** adds real draft prospects and keeps drafted players with the NHL club that holds them today.
  Those no club keeps go into the 2024 draft. **Add a CSV folder** adds your own, and **Save CSV templates** gives you
  the files to fill in. **Check prospects** can be cancelled and says plainly when NHL.com sends bad data.
- A card for checking newer hilals and HajDEO builds is on the same tab.

### Roster
![Roster tab](docs/screenshots/roster.png)

- Pick a team on the left, a player in the middle, and edit his card on the right: attributes, overall, number,
  position, type, role, potential, X-Factors.
- **New player...**, **Move / trade...** and **Release...** change who is on which club.
- **Export to spreadsheet** and **Import spreadsheet** edit many players at once. **Check roster...** lists problems.
- **Make Franchise-ready** (in **Check roster...**) fixes players whose overall would change in Franchise, as one Undo step.
- **Franchise.** At the top of Roster, switch to **Franchise** to open a copy of your newest Franchise save: pick a club
  to see its players, **Prospects** and **Rights**, search every club by name, and press **Export CSV...** to write the
  list. Select a player and press **Change...** to change his contract years, contract amount or rights club;
  **Save as a copy...** writes a new Franchise save in a free place without changing your own.
- **Utah colours** writes Utah's colours into this custom roster as one undoable edit; Save keeps it.
- Press **Apply** on the card, then save with the Save bar.

### Lines
![Lines tab](docs/screenshots/lines.png)

- Even strength, power play, penalty kill, 4 on 4, 3 on 3, extra attacker, shootout and letters.
- Click a place, then click a player for it.
- **Fill from Daily Faceoff** shows the lines the site lists before you apply them. **Deal all lines again** fills every
  unit by overall and position.

### Strategy
![Strategy tab](docs/screenshots/strategy.png)

- Team, forward line and defence pair strategies for each club. Fields whose effect is not known are hidden. Tick **Show the 4 hidden values** to see them.
- Penalty kill and power play strategies are not editable and keep their values.

### Mods
![Mods tab](docs/screenshots/mods.png)

- Installs a `.cimspkg` mod package that you already have. Overtime does not include or download one.
- **Scan package** lists what any `.cimspkg` holds by type, such as jerseys, portraits, masks or ice. Tick what you want;
  rosters and ratings start unticked. With portraits in the package, an off-by-default **Even out player portraits** option
  shrinks oversized portraits while leaving cut-off ones alone.
- The steps are 1 Mod package, 2 Game, 3 Changes. Overtime backs the game files up first and can revert the install.
- It checks file sizes and SHA-256 hashes, needs the game closed, and never runs `CIMS-Mod-Installer.exe`.

### Suite
The Suite has ten pages along the top: Game, Settings, Textures, Jerseys, Center Ice, Scorebug, Teams & DB, Tuner, Mods & restore and Package.

![Game page](docs/screenshots/suite-game.png)

- **Game** checks the game folder and installs your own US 1.60 update (**Choose PKG...** or **Choose game-UPDATE
  folder...**, then **Check update** and **Install update**).
- **Settings** sets the Oodle library and an optional style movie folder.
- **Textures** shows the game's pictures by type (logos, jerseys, gear, arenas and more) and by team, or searches them by
  name. Pick one to preview it, export it as PNG, or add a replacement picture to the mod list. A picture of another shape
  says it will be stretched to fit.

![Textures page](docs/screenshots/suite-textures.png)

- **Jerseys** shows every team's jerseys as cards, with the picked one in 3D and its pictures beside it: replace a picture
  with your own, export it, or restore the old one. **Unused** lists jerseys that are in the game's files but on no team's
  list, and **Add to a team...** puts any jersey on any team's list in the open roster. New jerseys of a mod package come into
  the roster here too.
- **Scorebug** writes the ESPN+ or NHL on Prime Video scorebug to the game, with a live preview. Pick **EA default** as the style and press
  **Restore EA default** to put the original back. Packs import and export as `.nhl24bug` files.

![Scorebug page](docs/screenshots/suite-scorebug.png)

- **Center Ice** sets an arena's center logo for slots 0 to 33 from a picture file, or from a TheFaceoff.net link when
  you press **Fetch**.

![Center Ice page](docs/screenshots/suite-centerice.png)

- **Teams & DB** shows each team's pictures and colours; its **Database** switch opens the game's roster databases and loose `.db` files. **Mods & restore** applies and undoes your mod
  list. **Package** builds and inspects `.cimspkg` files.

### About
![About window](docs/screenshots/about.png)

- **About** (top left) lists credits and has **Check for updates**. **Logs** shows the app's log.

## Features

**Play and emulator settings.** Starts NHL 24 on Tallcedar-native, hilals or HajDEO builds. Sets output size, display,
frame rate, V-Sync, upscaler and (with a 1.1.6 or newer Tallcedar-native build and NVIDIA's six files) **Experimental
frame generation**, for cards with 12 GB or more of graphics memory; NVIDIA's six files do not come with Overtime.
Shows a warning when a DLL is missing. Each build keeps its own saves, settings and shader cache.

**Editing rosters, lines and strategy.** Edits attributes, bio, role and potential, creates players, trades, releases,
sets all lines and strategies, with undo and a backup before every save. Never saves while NHL 24 is running.

**Roster update.** Pulls rosters, numbers, captains, injuries and lines from NHL.com, Daily Faceoff and theahl.com
only when you press Check.

**Ratings Model.** In **Roster + ratings** mode, every NHL and AHL player in the open roster is rated from raw stats:
MoneyPuck.com public `seasonSummary` data, NHL Edge, NHL.com club stats and the AHL feed. The numbers are fetched only when
you press **Check**. The ratings are written as card attributes and an overall that Franchise keeps. The roster's own
rating is only a starting point that ages with the player. A slump counts for 80% of the drop, and nobody falls more than 6
below the season's start. Each rating is marked high, medium or low confidence. Players with 3 or fewer games this season
or very little recent ice time are rated from earlier seasons and age, and are marked low. AHL players get a rough
rating that moves by at most 3 points, always low confidence. If MoneyPuck.com is down, skaters are rated from NHL.com stats alone and marked medium at
most. Other leagues are left unchanged. The model is built on the Centre Ice rating model ideas (see
[NOTICE.md](NOTICE.md)). It is an estimate, not an exact copy of any other ratings set.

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

## What you bring

<img width="1540" height="1030" alt="image" src="https://github.com/user-attachments/assets/7fd26efb-acd2-4d5f-baec-38778294c974" />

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

## Updating

Press **Check for updates** in the bottom bar or in **About**. If a newer published release has an `OvertimeNHL24.exe`
asset, **Update to X** downloads it, checks its size and hash, closes the app, replaces the exe and starts it again with a clean environment. The new version tells you once that it was
updated. If the update could not finish, the next start says so. Builds, the game folder, saves, rosters, settings and backups are not touched. When you run from source, the button
only tells you that a newer version exists.

The update button replaces only the app. To get a newer emulator, download the ZIP, close the game, and copy
`emulator\dist\nhl24.exe` from it over the one in your Overtime folder. Leave the `user` folder next to it as it is: it
holds your saves and settings.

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

## What's new in 0.1.43

- **Render resolution:** Setup's Boost performance card can draw the game at 720p, 1080p, 1440p or 4K on the
  Tallcedar-native build. **Automatic** picks 720p for a card with 4 GB or less and 1080p for the rest.
- **Settings for a weaker PC:** one button for 720p without PS4 Pro mode and frame generation, and one to put your settings back.
- **Meant for cards with little memory:** when graphics memory is full, the new emulator (1.1.7) uses the PC's own memory,
  which is slower, instead of closing the game.
- **Says why it stops:** a graphics card that does nothing for 30 seconds closes the game with the reason in its log.
- **Overlay programs:** Play says once for each known one that it can make the game stutter or close.

Ideas and parts of the emulator's code come from NHL24PC V3.2 by LEVASTAK. This ZIP holds the new emulator 1.1.7. The
update button in the app does not replace the emulator, so use the whole ZIP. Nothing in this version has been checked in the
game yet.

## What's new in 0.1.42

- **Fewer crashes:** the new emulator (1.1.6) leaves patches it cannot read one way alone, meant to stop a crash
  at the start of some matches; not checked in the game yet. A missing patch signature no longer crashes, and a signature
  found twice changes nothing.
- **Experimental frame generation:** on the new 1.1.6 emulator, an RTX 40 or 50 card and with NVIDIA's six frame generation
  files beside `nhl24.exe`, Setup's Boost performance card shows an **Experimental frame generation** switch. Nobody has
  seen a generated frame in NHL 24 yet, and NVIDIA's six files do not come with Overtime. If the files are missing, one
  line names what is missing. Turning it on tells you V-Sync goes off and puts V-Sync back as it was when you turn it off;
  Game settings refuses V-Sync while it is on and remembers a Present mode picked there. It does not speed up the game or
  lower memory use.

This ZIP holds the new emulator 1.1.6. The update button in the app does not replace the emulator, so use the whole ZIP.
Not checked in the game yet: anything in 0.1.41, the crash fix, generated frames, the frame-rate gain and V-Sync with frame generation on.

## What's new in 0.1.41

- **See inside a Franchise:** in Roster, switch to **Franchise** to open a copy of your newest Franchise save, pick a
  club and see its players, **Prospects** and **Rights**, search every club by name, and **Export CSV...** the list.
  Values the game only hints at carry a quiet **?** saying why they are likely.
- **Change a player in a new Franchise copy:** select a player and press **Change...** to change his contract years,
  contract amount or rights club, then **Save as a copy...** to write the changes into a new Franchise save in a free
  place. The dialog says "This is new. Your own Franchise stays as it is."; your own Franchise is never changed.
- **Your own saves first:** the Franchise list shows your saves, then the game's automatic backups, and a copy never goes
  where NHL 24 keeps its backups.
- **Utah only when you ask:** Utah's textures and colours are written only when you press **Apply Utah update to all builds**.
- **Mods starts empty:** it no longer fills in a package from another Overtime folder or one that is gone.
- **More Tuner settings:** about 670 more, including **Computer's effort when guarding you**, now part of The Ice House's preset.
- **Prime power play:** the label and time are drawn again when the power play shows without a turn, such as after a goal.

Not checked in the game yet: whether NHL 24 lists the new Franchise save and opens it with the changed values (tested on
copies of real saves), and where the Prime power play label stands after a goal or a warning.

## What's new in 0.1.40

- **Hide Overtime while you play:** the app steps aside while NHL 24 is open and comes back when it closes, with a
  switch in Setup.
- **Franchise copies:** changed Franchise saves are copied before Play (newest 10 kept) and can be put back from Setup.
- **Update files on Patch:** save a checked roster update as an `.otroster` file and use it on another roster, folder or PC
  without internet.
- **Prospects and roster fixes:** no doubled twins or prospects whose birthday differs, a Cancel button and plain NHL.com
  messages on the prospects check, stock prospect ratings never lowered, and no false "every prospect is in the roster" message.
- **Utah colours in a custom roster:** one undoable **Utah colours** edit on the Roster tab.
- **Mods and Suite leftovers:** Restore stock no longer asks a wrong question after a damaged undo list; Mods keeps pictures
  a package writes over and its database art on all-ticked installs, with an optional **Even out player portraits** framing;
  replacement pictures of another shape warn that they will be stretched.

Not checked in the game yet: hiding Overtime while playing; Franchise copies with a real Franchise save; update files with
live sites or on a second PC; the Suite safety fixes on a real game install; the in-game look of evened-out portraits from a
real package; and Utah colours in a custom roster.

## What's new in 0.1.39

- **A Teams page in the Suite:** each team's logos, center ice, crests and menu pictures together, with Replace, Export and
  Restore, and the team's colours.
- **Your changes:** every Suite edit in one list, each with its own Restore.
- **Safer Undo** when a game file is in use.

## What's new in 0.1.37

- **A new Jerseys page in the Suite:** each team's jerseys, the chosen one in 3D on the game's own models, and its pictures with
  Replace, Export and Restore, all in one place.
- **Unused jerseys:** see the jerseys that are in the game's files but on no team's list, and add them to any team in your roster.
- **Tuner presets:** five groups of settings from Sonku and The Ice House, each with its own switch.

## What's new in 0.1.36

- **Tuner in plain words:** the best understood settings have plain names and come first, and the search takes your own words,
  such as "stick reach" or "tired goalies".
- **1% lows and freezes:** 1% lows show in the compact F9 view, and the summary of a session lists the freezes and their times.
- **Prime scorebug:** the power play text is drawn again once the circle has turned. Apply your scorebug again in the Suite to
  get this.
- **Closing Overtime ends it fully,** so a hidden copy no longer blocks the update button.
- **Emulator 1.1.5:** less work for each frame, from HajDEO's PR #57. The update button in the app does not replace the
  emulator: see Updating.

## What's new in 0.1.35

- **The scorebug stays hidden until the game has sent the teams,** so AWAY and HOME no longer show before the opening faceoff.
  Apply your scorebug again in the Suite to get this.
- **Less in the way:** the note about putting your edits back shows on Mods only, and the jerseys button is on the Suite's
  Jerseys page, not on Patch.
- **Emulator 1.1.4:** the controller's light keeps its colour after the controller is switched off and on, and a likely cause of
  jerseys that look blocky for a moment is fixed. The update button in the app does not replace the emulator: see Updating.

## What's new in 0.1.34

- **Jerseys from a mod package in your roster.** Every roster keeps its own jersey list. On the new **Jerseys** page in the
  Suite you see each team's jerseys and tick which to add. **Add all teams' new jerseys** adds every one at once.
- **Tuner page in the Suite:** change the game's own gameplay settings, within the game's own ranges, without changing a
  game file.
- **Center ice logos show for every team.** For eleven teams the game uses the 1.60 update's copy, which Overtime did not write.
- **Put my edits back:** after a mod install or Revert took your logos, scorebug or Utah colours off, one button puts them back.
- **Rights on the Roster tab:** a drafted player on a junior club shows which NHL club holds him.
- **The controller's light can follow its battery,** and the Roster search box no longer drops letters.
- **Emulator 1.1.3,** which the Tuner and the light need. The update button in the app does not replace the emulator: see
  Updating.

## What's new in 0.1.33

- **Emulator 1.1.2, with a fix for the crash with mod packages.** The game could close while loading or while you looked
  through jerseys, once a package had put new textures in. The update button in the app does not replace the emulator:
  see Updating.
- **Center Ice sizes every team's logo right.** Vegas, Boston, Los Angeles and Florida came out far too big or too small.
- **Controller battery on Setup:** how full it is, and whether it is charging or on battery. You pick the colours.
- **The app starts again** when it reopens a roster while the Utah colours are not on yet.
- **Safer mod installs and Reverts,** for example when another program has a game file open for a moment.

## What's new in 0.1.32

- **Mods by type.** Scan any `.cimspkg` package, see what is in it and install only what you tick, for example the
  goalie masks and jerseys without the rosters.
- **Overtime's own Utah colours and center ice logos no longer block a mod package.** They are taken off by themselves
  before an install.
- **The Mods and Suite pages say less** and name no particular mod.
- **More prospects are with their NHL club:** recent picks who were already in the game, such as Caleb Desnoyers, picks who
  were missing, and Arizona's picks, who are Utah's.
- **Recent high picks on AHL clubs are rated higher,** and nobody is added twice under two spellings.

## What's new in 0.1.31

- **Drafted players stay with their NHL club** by default, and traded ones are with the club that holds them today (read
  from NHL.com).
- **Prospects no club keeps go into the 2024 draft,** and drafted and older ones really show up there now.
- **Rookies have contracts.** Players without one get an estimated contract, entry level for the young.

## What's new in 0.1.30

- **Three new prospect options** on the Patch tab, all off by default and not checked in the game yet: keep drafted
  players with their NHL club, order real prospects by public rankings, and make the strongest first-rounders surer.
- **Prospects from a CSV folder:** a season with only points is rated on its points.
- **Patch tab:** the progress bar and the green "already applied" line are right in two more cases.

From 0.1.29:

- **Patch tab:** the progress bar runs from 0 to 100% once and never jumps back. The notes are one short line each, and a
  green line tells you when an update is already applied.

From 0.1.28:

- **Textures** can be browsed by type and team, with small pictures and readable names. You no longer need to know a file
  name.
- **Emulator 1.1.1** is in the ZIP: a faster start, controller sticks without smoothing, steadier frame pacing and video
  memory clean-up in long games. The update button in the app does not replace the emulator. See Updating.

From 0.1.27:

- **Scorebug preview:** team logos are centred and the same size as in the game, and the logo size settings show in the
  preview again.

From 0.1.26:

- **Four real draft classes.** The prospects update has 677 real players for the 2027 to 2030 drafts. A new Franchise gets
  them as its 2024 to 2027 drafts, and they go to junior and European clubs that Franchise keeps.
- **Franchise ages** on the Patch tab moves birth dates to the year Franchise starts in, so players are their real age
  there. The app goes on showing real ages, and you can go back at any time.
- Your own prospects can be added from a CSV folder.
- One roster update is enough. Checking again no longer proposes the same goalies or ratings.
- The Ratings Model keeps each player's own profile, and a skater with no NHL Edge numbers keeps his skating.
- **Center Ice** puts new logos in the middle at the right size and shows the logo in the game next to the new one.
- **Check Utah colours** in Setup says whether the Utah colours are in your game files.

Older versions are in [source/CHANGELOG.md](source/CHANGELOG.md) and on the Releases page. If you are on 0.1.22 or older,
expect the one-time box described under Updating.

## Problems

Report bugs on the [Issues page](https://github.com/tallcedar-iptv/Overtime-NHL24/issues). Open **Logs** in the app,
copy the log and paste it into the issue.

## Notes

- **Ratings data.** The Ratings Model credits MoneyPuck.com for its public `seasonSummary` CSVs, free for non-commercial
  use. Only listed public files are read, cached on your PC, and not redistributed.
- **Network use.** Nothing is fetched at startup. Only buttons such as Check, Fetch and Check for updates use the
  internet.
- **What it writes.** `%LOCALAPPDATA%\OvertimeNHL24` (settings, logs, cache, roster backups), a roster slot when you press
  Save, a new Franchise save when you press **Save as a copy**, and each build's own `user\` folder. Suite, Mods and the Utah colours write to `game-UPDATE` and keep backups in
  `game-UPDATE.ot24-backup-*`. Nothing is written into `game\`.
- **Folder layout.** `OvertimeNHL24.exe`, `source\` (the app), `emulator\` (the included build and its source patches),
  `game\` (yours), `docs\screenshots\` (the pictures above).

## Credits and licence

The source is GPL-2.0-or-later (`LICENSE`). Overtime NHL 24 is built on Overtime by MatusRiedl and Iksperial (MIT),
hilals' NHL 24 Roster Tool, the NHL 24 PC builds by hilals and HajDEO, and shadPS4. The Suite reimplements formats of
Centre Ice Mods and contains no Centre Ice packages. The 3D jersey view, adding jerseys to a team, and the Tuner's plain names and
presets follow the work of Sonku and nkerling10 (Nick) in
[Hockey Modding Suite](https://github.com/sonkumodz/hockeymoddingsuite) and The Ice House's realism list. The Tallcedar-native build is GPL-2.0-or-later with its
source patch in `emulator\dist\nhl24-tallcedar-native.patch`. The rebuilt hilals `nhl24.exe` has its patch in
`emulator\hilals-1.0.2-utah.patch`. See [NOTICE.md](NOTICE.md) for the full list.

For developers: [source/README.md](source/README.md) covers running from source, tests and the build. The app's
structure is in `source\docs\CONTRACT.md`. The emulator source and build notes are in `emulator\README.md`.
