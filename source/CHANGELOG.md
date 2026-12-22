# Changelog

## 0.1.6

- The Setup card's **Memory fix** switch now passes `NHLPORT_VRAM_GC=1` when on and `0` when off. The bundled Tallcedar-native `nhl24.exe` was rebuilt from the updated source: the default mask is `1` (superseded-image reclaim and the backported tiled-image download-back GC / edge hashes), `0` runs the v0.9.5 GC/download/edge-hash paths for a real A/B, and the experimental arena reclaim (bit 2, value `4`) is opt-in with its bind-batch wait chain starting only after it has queued an unbind. Patch, docs and tests updated to match.
- Fixed the Tallcedar-native build's Utah Mammoth branding on the **01.00** eboot. The UI-string hook was pinned to the 01.60 offset; `nhl24.exe` now tries both known APP_VER targets (01.00 and 01.60) with the same prologue check, so Arizona becomes Utah everywhere in game (team name, city, abbreviation, arena, colours) on 01.00 as well as 01.60. `emulator\dist\nhl24.exe` and its source patch rebuilt.
- **Get Utah Mammoth pack** is now **Apply Utah update to all builds**: it copies the Mammoth `.dds` textures into every hilals-based build (hilals and the Tallcedar-native build), textures only — no roster file or custom roster slot is installed, and it uses textures already present instead of downloading when they exist. Renamed the card/notes and updated tests and docs.
- Patch tab: **Update & save** does Check, Apply and Save in one step; when no roster is open it lists this build's saved rosters to open directly; a note reminds that in NHL 24 the custom roster must be loaded under Customize Rosters and that a new Franchise/Season is needed for roster updates to apply.
- Tests and docs updated for the new Utah flow, one-click update and the 01.00/01.60 Utah branding hook.
- Fresh installs: the Tallcedar-native build gets the Utah Mammoth textures automatically the first time Setup opens when its `user\texture_override` has no `.dds` files (copied from another build or downloaded from hilals' release asset; textures only, no roster/custom-roster step). The Tallcedar-native `nhl24.exe` renames the team on 01.00 by itself. `emulator/dist/user/texture_override/` is now git-ignored (game art is never committed); README/setup docs updated to match.

## 0.1.5

- The included emulator build is now the **Tallcedar-native build**: HajDEO v0.9.5 with hilals' v1.0.2 features
  (DLSS, frame-rate cap, PS4 Pro, Utah Mammoth, texture overrides) and the VRAM reclaim memory fix, bundled in
  `emulator\dist` and picked first. Setup can still download hilals' or HajDEO's own build on demand.
- Renamed the earlier working name to **Tallcedar-native** throughout the app, docs and marker file.

## 0.1.4

- Setup's **Get Utah Mammoth pack** for the hilals build: downloads hilals' separate Utah Mammoth release asset from
  GitHub (checked against GitHub's sha256), unpacks it safely and in one step installs it into the hilals build —
  `user\texture_override\*.dds` (the Mammoth jerseys/logos) into that build's own `user` folder and the Utah roster
  into the next free custom roster slot (`RosterCustom0`..`9`). Existing rosters are never overwritten; if all slots
  are taken the textures are still installed and the message says so. The scripts in the pack are never run, nothing
  in `game\` or in the other builds is touched, and the textures and roster survive hilals build updates (updates
  replace program files only). The Setup card shows the installed pack's release, texture count and roster slot, and
  the game must be closed.

## 0.1.3

- Patch's Roster update card has **What to patch**: **Roster update** (today's NHL rosters, numbers and lines only —
  existing ratings stay as they are) or **Roster + ratings** (also the attribute-based rating refresh, approximate).
- **Check for updates** now also sits in the bottom bar on every tab, with the version you have beside it (the About
  window keeps its button too). It reads published GitHub Releases only, as before, and turns into **Update to X**
  when a newer one is out.
- Once a change is applied, a later Check says the roster is **up to date — changes already applied** instead of
  offering the same changes again. The rating refresh remembers each roster's ratings from before the refresh (per
  build and slot, in the app's settings, matching only while the rating is still what the refresh wrote): the
  attributes are now computed from shares that do not depend on the current attributes, so a second Check plans no
  rating change. A rating edited by hand or restored from a backup becomes the new starting point and is refreshed
  again.
- Rating model: defencemen keep much of their stored rating (85% of the model at 23 and under, 50% at 24-28, 35% at
  29 and over; a refresh lifts them at most 15 / 10 points and drops them at most 4 / 3 / 2) because a defenceman's
  defensive value is not in the numbers read here — a big offensive season lifts one without making him the league's
  best, and a good defensive defenceman (Slavin, K'Andre Miller, Pesce, Carlo) is no longer buried by a low-scoring
  year.
- **Nobody on an NHL club roster ends below 75.** A player the numbers cannot rate (too few NHL games, no type, no
  numbers, too few peers) but who is on an NHL roster is raised to 75 as well, with the same attribute shift and a low
  confidence note; it is never a bare overall.
- Goalies have their own age curve (declining from 33 and steep after 35), so an old goalie on a poor year drops
  further while a starter in his prime keeps his rating.

## 0.1.2

- About → **Check for updates** now reads **published GitHub Releases** only (the newest release with
  `OvertimeNHL24.exe` attached); a push to `main` no longer reaches users until it is released. The download is
  checked against the release's sha256.

## 0.1.1

- About → **Check for updates**: reads the app's GitHub repository (`tallcedar-iptv/Overtime-NHL24`, main branch),
  downloads the newer `OvertimeNHL24.exe`, checks it and replaces only the app exe.

## 0.1.0

The first version for NHL 24, made from Overtime 1.05.0 for NHL 19.

- Tabs: Setup, Patch, Roster, Lines, Strategy.
- Finds the hilals and HajDEO builds only inside its own folder and reads their versions, saves and settings; the
  HajDEO build with the memory fix (`emulator\dist`) is the default one. Setup can download a missing hilals or
  HajDEO build from its GitHub releases into this folder.
- One game folder for every build (`game\`): each build's `user\game_path.txt` points at it, each keeps its own
  saves, settings and shader cache.
- Patch: roster update to today's NHL rosters (NHL.com, Daily Faceoff, AHL; preview, apply, undo), the builds' releases
  from GitHub (Check, Update, Roll back, and Versions... to install any older release), and an off-by-default
  **Attribute-based rating refresh (approximate — not EA-accurate)**: attributes only, by position and playing type,
  from up to three seasons of NHL numbers and NHL Edge; players with too little data are skipped and listed.
- Its own settings, logs and backups in `%LOCALAPPDATA%\OvertimeNHL24`, apart from the NHL 19 app.
- Left out: online play, the server, replays, calendars, front office, jerseys, crash reports and
  the app's self-update. Nothing connects to the internet when the app starts.

Overtime's own history up to 1.05.0 is in its repository.
