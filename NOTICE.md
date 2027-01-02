# Notice

Overtime NHL 24 is not connected to or endorsed by EA SPORTS, the NHL, Sony, shadPS4, hilals or HajDEO, and holds no
game files. You need your own dumped NHL 24 game files and your own copy of NHL 24.

## Licence of this repository

The app's source in `source\` is licensed under the GNU General Public License, version 2 or (at your option) any later
version (`LICENSE`). Parts keep their own licences, whose notices are kept in this repository.

| Work | By | Licence | What is used here |
|---|---|---|---|
| [Overtime](https://github.com/MatusRiedl/nhl19-pc-online-overtime) | MatusRiedl / Iksperial | MIT (`source/LICENSES/Overtime-MIT.txt`) | The app this is a fork of: the window, the look, the shared code and the app icon |
| [NHL 24 Roster Tool](https://github.com/hilals/nhl24-roster-tool) | hilals | no licence file in its repository | The roster save code in `source/nhl24_core/vendor/rostertool` (commit 7310d0e55ea1, recorded in `source/nhl24_core/vendor/SOURCE.json`) |
| nhl27-save-editor | Bobic1983 | MIT (`source/LICENSES/nhl27-save-editor-MIT.txt`) | LZ4 frame reading/encoding ideas and the padded-name record scan ported into `source/nhl24_core/franchise.py` for reading NHL 24 Franchise saves and writing changed copies into a new folder; no game data or editor UI |
| [NHL24 PC](https://github.com/hilals/nhl24pc) | hilals | GPL-2.0-or-later | The DLSS/FPS/PS4 Pro features and Utah Mammoth work merged into the Tallcedar-native build in `emulator\Tallcedar-native` (v1.0.2); the app can also download its releases and start them; also the base of the rebuilt standalone hilals v1.0.2 `nhl24.exe` distributed as release asset `hilals-nhl24-1.0.2-utah.exe` (tag v1.0.2 plus our APP_VER-aware Utah hook, source patch `emulator\hilals-1.0.2-utah.patch`), separate from `emulator\Tallcedar-native` |
| NHL24PC V3.2 | LEVASTAK | GPL-2.0-or-later | Ideas and parts of the code of emulator 1.1.9 in `emulator\Tallcedar-native`: memory fallbacks for small cards, stopping on a hung graphics card, the render resolution |
| [NHL24 PC](https://github.com/HajDEO/nhl24pc) | HajDEO | GPL-2.0-or-later | The base of the Tallcedar-native build in `emulator\Tallcedar-native` (v0.9.5, commit 035d65c9) |
| [shadPS4](https://github.com/shadps4-emu/shadPS4) | the shadPS4 team | GPL-2.0-or-later | The emulator all the builds are made from |
| React, htm | Meta, Jason Miller | MIT, Apache-2.0 | `source/overtime_roster/web/vendor` (`LICENSES.txt`) |
| Barlow Condensed | The Barlow Project Authors | OFL 1.1 | `source/overtime_roster/web/fonts` (`barlow-condensed-LICENSE.txt`) |
| Archivo | The Archivo Project Authors | OFL 1.1 | `source/overtime_roster/web/fonts` (`archivo-LICENSE.txt`) |
| Utah Mammoth texture/colour bundle | hilals/nhl24pc (Utah pack), Overtime additions | GPL-2.0-or-later (hilals build assets) / modified game art bundled with repository owner authorization | `source/overtime_roster/assets/utah/` (64 DDS, manifest.json, colours.json): hilals' Utah jersey/logo textures plus Utah logo/UI/background overrides and team-colour DB edit values. Applied only to the user's local build/game; no roster saves are bundled |
| Centre Ice Mods | Centre Ice Mods | third-party (scorebug style movies and preview SWFs included; no code, binaries, game data or `.cimspkg` payloads shipped) | Independent reimplementation of the Centre Ice Modding Suite formats and engine ideas: textures, scorebugs, roster databases, mod packaging and the US 1.60 update helper. Also the Centre Ice rating model ideas: the ratings model (`source/nhl24_core/ratings_model.py`) is an independent reimplementation of the idea of rating players from raw statistics, and its constants (`ratings_constants.py`, aggregate coefficients only) were fitted offline against a published Centre Ice rating list that is not part of this repository; no Centre Ice rating list or per-player rating is included. The two scorebug style movies (`source/overtime_roster/assets/scorebug/score_clock_espn.gfx`, `score_clock_prime.gfx`) are bundled from the Centre Ice Modding Suite's `data/scorebug` assets; no Centre Ice code, binaries, `.cimspkg` payloads, game files or other mod assets are included |
| ICEHOUSE (`nhl24-pc-icehouse`) | MatusRiedl | used with permission | The `.cimspkg` format 2 (copies from the player's own game, the rest LZMA; `mods_slim.py`), the checked download in pieces and its list of the Center Ice package (`mods_download.py`, `assets/mods/known.json`). No game data or package is shipped |
| [Hockey Modding Suite](https://github.com/sonkumodz/hockeymoddingsuite) | Sonku, with nkerling10 (Nick) and The Ice House | used with their permission | How the game's jersey models, lettering and logo places are read (`suite_mesh.py`, `suite_jersey3d.py`, `suite_stamp.py`), the idea of a jersey studio and how cloth, stripes and logos are laid on a jersey (`jersey_studio.py`, `web/js/jersey-paint.js`) and how a jersey is added to a team (`nhl24_core/jerseys.py`); what NHL 24's gameplay settings do and tested values, for the Tuner's plain names and presets (`tuner_words.py`, `tuner_presets.py`) |
| Ruffle | Ruffle contributors | MIT / Apache-2.0 (`source/overtime_roster/assets/scorebug/preview/ruffle/LICENSE_MIT`, `LICENSE_APACHE`) | Bundled Flash emulator used only by the offline Scorebug high-resolution previewer (`source/overtime_roster/assets/scorebug/preview/`); no network and not used to read/write game files |
| TheFaceoff.net | TheFaceoff.net | personal use only; user-triggered fetch with local cache/credit | Center Ice tab optional fetch of arena center-logo pictures from thefaceoff.net/wixstatic.com allow-listed hosts only, one request at a time, cached under the user's app data with a `.source.txt` credit; no raw images or cached data are bundled |
| MoneyPuck.com | MoneyPuck.com | free for non-commercial use (listed public CSVs only; no raw data redistributed) | Public `seasonSummary` skater/goalie CSVs used by the user-triggered Roster + ratings Check in Patch (the primary NHL raw-stat source), cached per user only; credit MoneyPuck.com. No MoneyPuck data is bundled or redistributed |
| NHL.com and NHL Edge | NHL (api-web.nhle.com) | public NHL.com data; user-triggered fetch, per-user cache, nothing redistributed | Rosters (birth date, height, weight, numbers), club season stats, game reports and NHL Edge skating and shot numbers, fetched when you press Check or Update and cached only on your PC. NHL Edge and the past-season club stats are fetched only in Roster + ratings mode, as raw input to the ratings model. No NHL.com data is bundled or redistributed |
| AHL hockeytech feed | theahl.com / hockeytech | public league stats feed | AHL skater/goalie season stats used by the user-triggered Roster + ratings Check for AHL players, cached per user only; credited; no raw data bundled or redistributed |
| Prospects data sources | CHL HockeyTech feeds (OHL, WHL, QMJHL), USHL HockeyTech feed, CHL draft results, College Hockey News, Wikipedia, Swedish Ice Hockey Association, Swiss Ice Hockey Federation, National League (Switzerland), Kärpät, MHL/KHL, HC CSKA Moscow, HokejPortal.cz, The Hockey News, Bleacher Nation, Hockey Draft Board, Frozen Tools | facts with attribution; no raw pages bundled | The optional prospects update (677 players of the 2027 to 2030 draft classes) uses factual player, season, draft and ranking data, with a credit and source for each player. Nothing is fetched by the app; no raw pages are shipped |

## The Tallcedar-native build (`emulator\`)

`emulator\Tallcedar-native\nhl24.exe` is the Tallcedar-native build: HajDEO's NHL24 PC v0.9.5 (commit 035d65c9; itself a shadPS4
fork) with hilals' v1.0.2 features (DLSS, frame-rate cap, PS4 Pro mode, Utah Mammoth, `user\texture_override`) and the
VRAM reclaim memory fix, distributed under GPL-2.0-or-later. The emulator has its own version series: this build is
**NHL24 PC v1.1.9** (FileVersion 1.1.9.0), separate from Overtime's app version. Its source patch is
`emulator\Tallcedar-native\nhl24-tallcedar-native.patch`. The emulator source and ready-to-run build live in the standalone
repository [tallcedar-iptv/NHL24-TallCedar-Native](https://github.com/tallcedar-iptv/NHL24-TallCedar-Native) (renamed
from `OT-NHL24-Memfix-Utah`); `emulator\Tallcedar-native` in this repository is the same v1.1.9 build used by Overtime. The repository no longer carries a full
source copy: the source is the standalone repository above plus the patch against HajDEO v0.9.5, and older commits of
this repository still hold an earlier source copy. Third-party licence texts are in `emulator\Tallcedar-native\LICENSES\`. See
`emulator\SOURCE.md` and `emulator\README.md`.

## The rebuilt hilals v1.0.2 exe

`hilals-nhl24-1.0.2-utah.exe` (release `v0.1.7`, 59,892,224 bytes, sha256
`b9e6488ae22704b87de3ff9cbbe68f2d9f5455b0d9e1af4324f943e3da960bed`) is hilals/nhl24pc tag `v1.0.2` (commit `dc163d66`)
with only `src/common/memory_patcher.cpp` changed: the Utah branding hook tries APP_VER 01.00 (`0x25e9580`) then 01.60
(`0x256cab0`) with the same 17-byte prologue check. GPL-2.0-or-later; the source patch is
`emulator\hilals-1.0.2-utah.patch`, and hilals' stock v1.0.2 `nhl24.exe` (sha256
`a527ce47ab7d365bc936faf46c52416952b1b5da7eb0923cc6e72628150f09a3`) is kept as backup when the app replaces it on APP_VER
01.00. It is separate from, and does not change, `emulator\Tallcedar-native`.

## Game files

NHL 24's game files are not included and must not be added to this repository. The app reads and edits roster saves
that the game itself makes.
