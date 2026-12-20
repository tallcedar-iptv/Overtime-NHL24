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
| [NHL24 PC](https://github.com/hilals/nhl24pc) | hilals | GPL-2.0-or-later | Not included. The app can download a release from its GitHub page and start it |
| [NHL24 PC](https://github.com/HajDEO/nhl24pc) | HajDEO | GPL-2.0-or-later | The basis of the memory-fix build in `emulator\dist` (v0.9.5, commit 035d65c9) |
| [shadPS4](https://github.com/shadps4-emu/shadPS4) | the shadPS4 team | GPL-2.0-or-later | The emulator the builds are made from |
| React, htm | Meta, Jason Miller | MIT, Apache-2.0 | `source/overtime_roster/web/vendor` (`LICENSES.txt`) |
| Titillium Web | Accademia di Belle Arti di Urbino | OFL 1.1 | `source/overtime_roster/web/fonts` (`OFL.txt`) |

## The memory-fix build (`emulator\`)

`emulator\dist\nhl24.exe` is a modified build of HajDEO's NHL24 PC v0.9.5 (commit 035d65c9; itself a shadPS4 fork),
distributed under GPL-2.0-or-later. Its corresponding source is in `emulator\src\`, and the changes as a patch in
`emulator\dist\nhl24-vram-reclaim-v0.9.5.patch`. Third-party licence texts are in `emulator\dist\LICENSES\` and
`emulator\src\LICENSES\`. See `emulator\README.md`.

## Game files

NHL 24's game files are not included and must not be added to this repository. The app reads and edits roster saves
that the game itself makes.
