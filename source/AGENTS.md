# Start here (for AI agents and new developers)

**Overtime NHL 24** is a Windows desktop app (Python 3.12, pywebview, React + htm with no build step). It starts NHL 24 on
one of three shadPS4-based builds (Tallcedar-native, hilals, HajDEO), changes their settings, updates them from GitHub, and edits custom roster saves. Read
`docs/CONTRACT.md` before changing anything: who owns which file, and how Python and the page talk.

| Folder | What is in it |
|---|---|
| `nhl24_core/` | The NHL 24 roster engine, no window (`docs/CORE24.md`) |
| `overtime_roster/app/` | The app's parts: one per tab, the open roster, the builds, settings |
| `overtime_roster/web/` | The page: `js/tabs/<tab>.js`, `css/tabs/<tab>.css` |
| `overtime_roster/window/` | The pywebview window, or a local server for a browser |
| `overtime_roster/hud/` | Drawing over the game: windows, GDI+, hotkeys (for the performance overlay) |
| `packaging/` | The exe (`build.ps1`) |
| `tests/` | pytest |

## Rules that must not be broken

1. **Never change a save by yourself.** Only the player's Save writes one, through `nhl24_core` (backup, write beside, read
   back, swap), and never while `nhl24.exe` runs.
2. **The builds stay apart.** Each has its own `user` folder; a shader cache from another build breaks it.
3. **No network at the app's start.** A request follows the player opening Patch or pressing a button, goes through
   `app/net.py`, and says nothing about the player. Never a server of Overtime's.
4. **Show only what is there.** No option the picked build does not have, no button that does nothing, no made-up data,
   no guessed meaning of a save's field.
5. **No game data in the repository** (`NOTICE.md`).
6. Tests and development use copies: set `OT24_HILALS_ROOT`, `OT24_HAJDEO_ROOT` and `OT24_APP_DIR`.

Write for the player in plain words, as the app does already. Code, comments and text in English.

Tests: `py -3.12 -m pytest -q`.
