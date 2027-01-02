# Overtime NHL 24

Play NHL 24 on PC, bring its rosters up to date, and change how it looks and plays, all from one Windows app.

**[Download the latest release](https://github.com/tallcedar-iptv/Overtime-NHL24/releases/latest)** · [First-time setup](#first-time-setup) · [Guide](docs/GUIDE.md) · [Report a problem](https://github.com/tallcedar-iptv/Overtime-NHL24/issues)

Current version: **0.2.2** · [What's new in 0.2.2](https://github.com/tallcedar-iptv/Overtime-NHL24/releases/tag/v0.2.2)

## Screenshots

Click a picture to see it full size.

| **Home** | **Roster** | **Lines** |
|:---:|:---:|:---:|
| [![Home](docs/screenshots/home.png)](docs/screenshots/home.png) | [![Roster](docs/screenshots/roster.png)](docs/screenshots/roster.png) | [![Lines](docs/screenshots/lines.png)](docs/screenshots/lines.png) |
| **Jerseys in 3D** | **Jersey Studio** | **Textures** |
| [![Jerseys in 3D](docs/screenshots/jerseys.png)](docs/screenshots/jerseys.png) | [![Jersey Studio](docs/screenshots/jersey-studio.png)](docs/screenshots/jersey-studio.png) | [![Textures](docs/screenshots/textures.png)](docs/screenshots/textures.png) |
| **Scorebug: Prime Video** | **Scorebug: ESPN+** | **Center Ice** |
| [![Scorebug: Prime Video](docs/screenshots/scorebug-prime.png)](docs/screenshots/scorebug-prime.png) | [![Scorebug: ESPN+](docs/screenshots/scorebug-espn.png)](docs/screenshots/scorebug-espn.png) | [![Center Ice](docs/screenshots/center-ice.png)](docs/screenshots/center-ice.png) |
| **Roster update** | **Strategy** | **Gameplay Tuner** |
| [![Roster update](docs/screenshots/patch.png)](docs/screenshots/patch.png) | [![Strategy](docs/screenshots/strategy.png)](docs/screenshots/strategy.png) | [![Gameplay Tuner](docs/screenshots/tuner.png)](docs/screenshots/tuner.png) |
| **Team pictures and colours** | **Mods** | **Settings** |
| [![Team pictures and colours](docs/screenshots/teams.png)](docs/screenshots/teams.png) | [![Mods](docs/screenshots/mods.png)](docs/screenshots/mods.png) | [![Settings](docs/screenshots/settings.png)](docs/screenshots/settings.png) |

## First-time setup

You need Windows 10 or 11 (64-bit) and your own NHL 24 files. **No game files are included.**

**1. Download.** Get `Overtime-NHL24-0.2.2.zip` from [Releases](https://github.com/tallcedar-iptv/Overtime-NHL24/releases) and extract it to a folder you can write to, such as `C:\Games\Overtime`.

**2. Add your files** next to `OvertimeNHL24.exe`:

| Add | What it is | Needed for |
|---|---|---|
| `game\` | Your NHL 24 US base game, version 01.00 (`CUSA37933`) | Playing |
| `game-UPDATE\` | Your US 1.60 update, extracted | Suite changes and mods |
| `oo2core_9_win64.dll` | The Oodle library | Viewing and changing textures |

<img width="640" alt="The Overtime folder with game, game-UPDATE and oo2core_9_win64.dll added" src="https://github.com/user-attachments/assets/7fd26efb-acd2-4d5f-baec-38778294c974" />

**3. Start `OvertimeNHL24.exe`.** If Windows warns about it, choose **More info**, then **Run anyway**.

**4. Choose your game.** On **Home**, press **Find game...** and pick the `game` folder. Leave the build on **Tallcedar-native**.

**5. Make a roster.** Press **Play NHL 24**. In the game, open **Customize Rosters**, save a custom roster, and close the game.

**6. Update it to today's NHL.** In Overtime, open that roster. Go to **Patch** and press **Update all**. It makes a backup and saves by itself.

**7. Load it.** In the game: **Customize Rosters**, **Load Custom Roster**. Then start a new Franchise or Season.

## What you can do

- **Design and change jerseys.** See any team's kits in 3D, replace their pictures, or make your own in the Jersey Studio.
- **Change the presentation.** ESPN+ or Prime Video scorebug with a live preview, center ice logos, team logos and any other texture. All of this is in the **Suite** tab.
- **Tune the gameplay.** Search the game's own settings in plain words, or switch on a ready-made preset.
- **Edit your roster.** Players, trades, lines and strategies, with undo and a backup before every save.
- **Update to today's NHL with one button.** Moves, numbers, captains, lines and AHL clubs; ratings from real stats with the Ratings Model (data from MoneyPuck.com, the NHL and the AHL); right ages and real draft prospects for Franchise. Tick what you want.
- **Improve Franchise.** Change contracts and rights in a copy of your save.
- **Install mods.** Add a `.cimspkg` package from a link or a file, and take it out again.
- **Use a controller, or an AI helper.** Both are optional. The AI only makes drafts; you decide what goes in the game.

## Updating

Press **Check for updates** in the app. This replaces the app only. When a release has a newer emulator, its notes say so: download the ZIP and copy `emulator\Tallcedar-native\nhl24.exe` over yours (`emulator\dist` if your folder still has that). Keep the `user` folder beside it, because it holds your saves.

## Good to know

- Suite changes need the US version with the 1.60 update. European copies can be viewed but not changed.
- Roster changes go into your custom roster. A Franchise you already started keeps its old players.
- 0.2.2 was tried in one 24-minute session before its last changes (Scan photos, faster texture copying). If something looks wrong, please [report it](https://github.com/tallcedar-iptv/Overtime-NHL24/issues) with the log from **Tools**, **Logs**.
- More limits and details are in the [Guide](docs/GUIDE.md).

## Related

- [The original look](https://github.com/tallcedar-iptv/Overtime-NHL24-OG-UI), if you prefer it
- [TallCedar-Native](https://github.com/tallcedar-iptv/NHL24-TallCedar-Native), the included emulator
- [TallCedar Terminal and skills](https://github.com/tallcedar-iptv/TallCedar-Terminal-Skills), for the optional AI helper

## Credits

Built on Overtime by MatusRiedl (Iksperial), hilals' NHL 24 Roster Tool, the NHL 24 PC builds by hilals and HajDEO, and shadPS4. The Suite uses formats from Centre Ice Mods. The 3D jersey view and Tuner follow the work of Sonku and nkerling10 in [Hockey Modding Suite](https://github.com/sonkumodz/hockeymoddingsuite) and The Ice House's realism list. Emulator ideas and code also come from NHL24PC V3.2 by LEVASTAK. Full list: [NOTICE.md](NOTICE.md). Would not have been possible without the work of Iksperial, as well as the Ice House and the PuckPeak teams.

Licensed under [GPL-2.0-or-later](LICENSE). Developers: see [source/README.md](source/README.md).
