# Changelog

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
