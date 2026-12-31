# UI inventory - what was on every page in 0.1.42, and where it is now

This is the complete list of what Overtime NHL 24 0.1.42 shows (the baseline), and beside every row where that ability is now in 0.2.0 after the second look. It was written from the page JavaScript (`source/overtime_roster/web/js/`) and a made-up-data run of the app; no real game, save, emulator or install was used.

## How to read the tables

Each row is one item on the 0.1.42 page or in the window, in the old screen order. `Kind` is `button`, `switch`, `field`, `list`, `warning` or `text`. `Call` is the backend call the item makes (one or more names, `—` when it makes none). `Verdict` is the 0.1.42 verdict: `keep`, `more`, `auto`, `quiet` or `drop` (text only), as below. `Now (0.2.0)` says where the same ability is found now (a group, Tools menu, fold, dialog or page subpage); `Presses` shows the 0.1.42 → 0.2.0 presses to reach that row's control from the page, group or window named in `Now`. Switching to that page, group or window is not counted; a control visible on the open group/page is 0 presses, behind one open dropdown/fold/Tools menu is 1, behind two is 2. A new 0.2.0 ability shows `new` where a baseline press count would be. Every `keep` and `more` row still exists and none takes more than one press more than in 0.1.42. The old verdicts and counts below stay as the baseline record; 07 rebuilds Mods and Suite and updates their rows. `Verdict` is one of:

- `keep` - a main thing the player needs on the page.
- `more` - a real option that can sit behind More or a smaller place.
- `auto` - the app can do or show it alone.
- `quiet` - shown only when something is wrong or exceptional.
- `drop` - text that explains the inside or repeats what the page already shows; used only on `Kind = text` rows.

A call may be the handler of more than one control (for example `lines_deal` is on two buttons), and that is noted on its rows. The `## Calls by name` table lists every registered call exactly once, with the part that owns it; the three registered calls that no page calls are marked `no page caller` there.

## Counts

Counted in the same made-up-data run at 1440x900, with the page settled, over the visible screen (including the shared header, tab row, Help bar, and the rail and Save bar on team tabs; every Suite page includes the Suite sub-navigation). `buttons` counts visible `<button>`, `[role=switch]` and `[role=checkbox]` elements; `words` counts whitespace-separated tokens of the visible page text (`document.body.innerText`); `warnings` counts visible elements with class `caution`, `err` or `warn`, or `role=alert`. Hidden panes, closed dialogs and the Details drawer are not included.

| Page | Buttons | Words | Warnings |
|---|---:|---:|---:|
| Setup | 62 | 293 | 0 |
| Patch | 44 | 449 | 4 |
| Roster | 34 | 400 | 0 |
| Roster - Franchise view | 24 | 486 | 0 |
| Lines | 67 | 612 | 0 |
| Strategy | 40 | 422 | 0 |
| Mods | 14 | 136 | 0 |
| Suite - Game | 25 | 201 | 0 |
| Suite - Settings | 27 | 234 | 0 |
| Suite - Textures | 25 | 131 | 0 |
| Suite - Jerseys | 22 | 93 | 0 |
| Suite - Center Ice | 28 | 366 | 0 |
| Suite - Scorebug | 26 | 204 | 0 |
| Suite - Teams & DB | 24 | 143 | 0 |
| Suite - Tuner | 21 | 65 | 0 |
| Suite - Mods & restore | 25 | 157 | 0 |
| Suite - Package | 26 | 115 | 0 |

## Shell

The shared frame drawn around every tab: the puck header, page bar (page pickers plus Tools), bottom tab shelf, the Team rail (Franchise only) and Save bar (team pages), the bottom bar, toasts, errors and the global dialogs.

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Logs header button | button | Icon + "Logs", title "Every log in one place" | logs_open | more | Tools menu on every page (Options) > Logs | 0 → 1 |
| About header button | button | "About", opens the About window | — | more | Tools menu on every page (Options) > About | 0 → 1 |
| Play NHL 24 button | button | `play.text`, default "Play NHL 24"; green/ready when play.can, grey and disabled otherwise, title `play.why`; shows a progress fill when `play.progress` is a number | setup_play | keep | Header on every page (also Home) | 0 → 0 |
| Wordmark | text | App name (`meta.title[0]`) | — | keep | Header brand button: original puck + OVERTIME | 0 → 0 |
| Header game line | text | Game name (`meta.title[1]`) | — | keep | Header brand button tooltip | 0 → 0 |
| Header version | text | "version {meta.title[2]}", beside the game name | — | keep | Header brand button tooltip | 0 → 0 |
| L1 keycap | button | PS4 "L1" keycap button, title "Ctrl+Page Up", goes to previous tab | tab | keep | Bottom tab shelf left glyph (also Help bar Tabs) | 0 → 0 |
| Setup tab | button | "Setup", title "Ctrl+1"; active tab shown red-orange with sliding bar | tab | keep | Bottom tab shelf, label Settings | 0 → 0 |
| Patch tab | button | "Patch", title "Ctrl+2"; active tab shown red-orange with sliding bar | tab | keep | Bottom tab shelf | 0 → 0 |
| Roster tab | button | "Roster", title "Ctrl+3"; team tab, shows Rail + SaveBar stage | tab | keep | Bottom tab shelf | 0 → 0 |
| Lines tab | button | "Lines", title "Ctrl+4"; team tab, shows Rail + SaveBar stage | tab | keep | Bottom tab shelf | 0 → 0 |
| Strategy tab | button | "Strategy", title "Ctrl+5"; team tab, shows Rail + SaveBar stage | tab | keep | Bottom tab shelf | 0 → 0 |
| Mods tab | button | "Mods", title "Ctrl+6"; active tab shown red-orange with sliding bar | tab | keep | Bottom tab shelf | 0 → 0 |
| Suite tab | button | "Suite", title "Ctrl+7"; active tab shown red-orange with sliding bar | tab | keep | Bottom tab shelf | 0 → 0 |
| R1 keycap | button | PS4 "R1" keycap button, title "Ctrl+Page Down", goes to next tab | tab | keep | Bottom tab shelf right glyph (also Help bar Tabs) | 0 → 0 |
| Teams header title | text | "Teams" heading of the left rail (team tabs only) | — | keep | Franchise rail (L2 Team dropdown on Roster, Lines, Strategy) | 0 → 0 |
| Teams unit word | text | `s.unit` in the rail header, title `s.tip` (word over the row numbers) | — | keep | Franchise rail (L2 Team dropdown on Roster, Lines, Strategy) | 0 → 0 |
| League select | field | League list (`s.leagues` options), value `s.league`, aria-label "League", disabled until `s.loaded` | rail_league | keep | Franchise rail (L2 Team dropdown panel on Roster, Lines, Strategy) | 0 → 0 |
| Teams listbox | list | Listbox aria-label "Teams": scrollable team rows with code chip and name, selected row scrolled into view; click, Enter or Space picks the team | rail_team | keep | Franchise rail (L2 Team dropdown panel on Roster, Lines, Strategy) | 0 → 0 |
| Team code chip | text | `team.code` in team colours (no logos), title `team.name` | — | keep | Franchise rail and L2 Team dropdown | 0 → 0 |
| Team name | text | `r.name`, title `r.name` | — | keep | Franchise rail and L2 Team dropdown | 0 → 0 |
| Farm team tag | text | `r.farm` small suffix after the team name, shown when the team has a farm club | — | keep | Franchise rail and L2 Team dropdown | 0 → 0 |
| Team changed dot | text | Small dot when `r.dirty`, title "Changed, not saved yet" | — | quiet | — | — |
| Team row number | text | `r.number.text` with `r.number.tone`, title `r.number.tip`; shown when the rail slice supplies a number (players, games or cap space) | — | keep | Franchise rail | 0 → 0 |
| All-Stars separator | text | `s.extra_label` (default "All-Stars") divider, inserted once before the first `r.extra` team row | — | keep | Franchise rail | 0 → 0 |
| Rail loading/empty status | text | `s.status` in the empty list area, shown when `!s.loaded` | — | auto | — | — |
| My edits button | button | "My edits ({s.edits_count})", gold-line when edits exist else ghost (team tabs, when roster open) | edits_open | keep | Save bar on team pages (Roster, Lines, Strategy, Franchise) | 0 → 0 |
| Save status line | text | "{edits_count} not saved yet" when edits exist else "Everything saved", then " · {s.roster.name}" (title roster name) | — | quiet | — | — |
| Save mode segmented control | field | Choices from `s.modes` (e.g. update / new, each with disabled and title), value `s.mode`, disabled while `s.busy` | save_mode | keep | Window: My edits > Save as (opened from My edits) | 0 → 1 |
| New roster name field | field | Condition `s.mode === 'new'`: text input value `s.name`, placeholder "Name of the new roster", disabled while busy | save_name | keep | Window: My edits > Save as New | 0 → 1 |
| Save button | button | Primary button `s.button.text`, disabled when `!s.button.enabled` or busy, title "Ctrl+S"; also Ctrl+S on team tabs (sends any typed card draft) | save | keep | Save bar white Save (Square saves) | 0 → 0 |
| Ctrl+S keycap hint | text | "Ctrl+S" keycap, title "Ctrl+S saves" | — | quiet | — | — |
| Update version text | text | "v{u.version}", title "You have version {u.version}; last checked {u.checked}" (when appupdate slice present) | — | keep | Header Check for updates tooltip (version in title) | 0 → 0 |
| Update check button (HelpBar) | button | "Checking…" when busy else "Check for updates", disabled while busy or `!u.can_check`; shown when no update install or cancel is pending | appupdate_check | keep | Header Check for updates button | 0 → 0 |
| Update to {latest} button (HelpBar) | button | Condition `u.can_install` and not `u.can_cancel`: primary "Update to {u.latest}", disabled while busy; title "Downloads the newer app from {u.repo} and starts it again. Only the app exe is replaced." | appupdate_install | keep | Header Update to {latest} button | 0 → 0 |
| Update cancel button (HelpBar) | button | Condition `u.can_cancel`: "Cancel" while an update is downloading/cancelling | appupdate_cancel | keep | Header Cancel button | 0 → 0 |
| HelpBar progress bar | text | Progress bar shown while busy or progress is under 100%; active when busy, indeterminate when progress is below 0; aria-label "Working" | — | auto | — | — |
| HelpBar percent | text | "NN%" beside the progress bar, empty when indeterminate | — | auto | — | — |
| HelpBar done tick | text | "✓" when status tone is "good" and not busy | — | auto | — | — |
| HelpBar amount | text | "[{s.amount}]" short count beside the status when present | — | keep | Bottom bar | 0 → 0 |
| HelpBar status / tip | text | `s.text` or the tab's `tip`, with tone class when status text exists else tip; title holds the full text | — | keep | Bottom bar status line | 0 → 0 |
| Enter action hint | button | "✕ / Enter {enter label}" from the active tab's `enter(slice)` while ready and not busy, title "✕ or Enter"; click runs the tab's Enter action | — | keep | Bottom bar key hint (Enter) | 0 → 0 |
| Back key hint | button | "○ Back" shown when details are open, title "Esc"; click closes Details | — | keep | Bottom bar key hint (Circle Back) | 0 → 0 |
| Details key hint | button | "D Details" or "D Hide details", title "D"; click toggles Details | — | keep | Bottom bar key hint (D Details / Hide details) | 0 → 0 |
| Toast notice | text | Short note from the app's "toast" event, tone class, auto-removed after 5 s, up to 4 shown | — | auto | — | — |
| Tab load error | warning | "The {id} tab did not load: {error.message}" when a tab module import fails | — | quiet | — | — |
| Tab draw error | warning | "{name} stopped: {error.stack or error}" when a tab component throws while drawing | — | quiet | — | — |
| App connect error | warning | "The app did not answer: {err.message}" passed to `window.__otFail` when the backend connection fails | — | quiet | — | — |
| Alt+Up / Alt+Down team shortcut | button | Keyboard shortcut on team tabs: picks previous/next team; no visible hint in the frame | rail_step | keep | Team pages, previous/next team | 0 → 0 |
| Home tab | button | "Home", title "Ctrl+1"; active tab teal; first tab | tab | keep | New bottom tab shelf | new |

## Window: About

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| About title | text | Window title "About" (wide modal) | — | keep | Same window | 0 → 0 |
| App name and version | text | "{meta.app_name} {meta.version}" | — | keep | Same window | 0 → 0 |
| App updates heading | text | "App updates" (shown when the appupdate slice is present) | — | keep | Same window | 0 → 0 |
| Update status text | text | `u.text`, plus " Checked {u.checked}." when checked, latest known and not newer; role status | — | keep | Same window | 0 → 0 |
| Update scope sentence | text | "Only {meta.app_name} is replaced: builds, the game, saves, rosters and settings are not touched." | — | drop | — | — |
| Check for updates / Check again button | button | "Check again" when already checked, else "Check for updates"; disabled while busy or `!u.can_check` | appupdate_check | keep | Same window | 0 → 0 |
| Update to {latest} button | button | Condition `u.can_install`: primary small "Update to {u.latest}", disabled while busy; title "Downloads the newer app from its GitHub repository, then the app closes and starts it again" | appupdate_install | keep | Same window | 0 → 0 |
| Update cancel button | button | Condition `u.can_cancel`: small "Cancel" | appupdate_cancel | keep | Same window | 0 → 0 |
| Credits list | list | One row per `meta.credits`: bold name, licence chip, description `c.text` | — | keep | Same window | 0 → 0 |
| Open page button | button | Per credit when `c.url` exists: small "Open page", title `c.url` | open_link | more | Same window | 0 → 0 |
| About note | text | `meta.note` disclaimer (not endorsed by EA SPORTS, NHL or Sony; own copy of NHL 24; holds no game files) | — | keep | Same window | 0 → 0 |
| Close button | button | Big pick button "Close"; Escape or clicking beside also closes the window | — | keep | Same window | 0 → 0 |

## Window: Assistant
Shown from Tools > Assistant, on every page (0.2.0).

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Which helper | field | TallCedar terminal / Claude Code / pi, and whether it is on this PC | assistant_open, assistant_close | keep | New: Tools menu on every page > Assistant | new |
| Copy the line | button | "Copy the line": the one line that connects the picked helper | — | keep | New: same window | new |
| Test | button | "Test": starts the bridge and says "It answers", or that it did not | assistant_test | keep | New: same window | new |
| Download, Download again | button | "Download": gets the TallCedar terminal from GitHub; the exe does not carry it | terminal_get | keep | New: same window (0.2.0) | new |
| Open | button | "Open": opens the TallCedar terminal in its own window; greyed while pi cannot be used | terminal_start | keep | New: same window (0.2.0) | new |
| Terminal steps | text | Three steps: pi (found and its version, missing, too old; a quiet note for a newer one), the terminal (downloaded or not), your AI (service, model, whether it sees pictures; or "type /login, then /test") | — | keep | New: same window (0.2.0) | new |
| Get pi, Update pi | button | Only when pi is missing, too old or does not start, and Node.js is there: installs pi from npm into Overtime's folder | terminal_pi | keep | New: same window (0.2.0) | new |
| Open pi's page, Check again | button | Only while pi cannot be used: "Open pi's page" opens pi.dev in the browser; "Check again" looks for pi again | terminal_pi_page, terminal_pi_check | keep | New: same window (0.2.0) | new |
| Sign out | button | While the terminal's key file is there (only looked at, never opened), or once the terminal answered well: asks first, then deletes every key typed in the terminal | terminal_signout | keep | New: same window (0.2.0) | new |
| Picture service | field | A fold with address, model and key, "Save" and "Remove"; says that each picture costs money | painter_save, painter_forget | more | New: same window (0.2.0) | new |
| Guides for it | button | "Guides for it": opens the page of the AI guides in the browser | assistant_skills | keep | New: same window | new |

## Window: Drafts
Shown from Tools > Drafts, on every page, once a helper saved a draft (0.2.0).

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Drafts list | button | One row for each draft: title, kind, number of changes, who made it, when | drafts_open, drafts_pick, drafts_look, drafts_close | keep | New: Tools menu on every page > Drafts | new |
| Changes of a draft | button | A tick for each change: setting, now, then, why, how sure; what cannot be used and why | drafts_rows | keep | New: same window | new |
| Open the folder | button | "Open the folder": shows the pictures of a design, to paint on | design_open_folder | keep | New: same window (0.2.0) | new |
| Put it in the game… | button | "Put it in the game…", for a draft with a jersey: a window with two ways, "Add as a new jersey" and "Swap one that is in the game" | newjersey_open | keep | New: same window (0.2.0) | new |
| Which jersey and team | list | Window Add as a new jersey: name, team, Third or Older or extra, light, and the unused jerseys; Check it | newjersey_check | keep | New: same window (0.2.0) | new |
| What will be done | text | The pictures that go in and stay, warnings, and that every roster keeps its own list | — | keep | New: same window (0.2.0) | new |
| Add it to the game | button | "Add it to the game" (primary), after Check it | newjersey_apply | keep | New: same window (0.2.0) | new |
| Team and outfit to swap | list | Way "Swap one that is in the game": team, then its outfits with a small picture and the style; Check it | newjersey_outfits, newjersey_swap_check | keep | New: same window (0.2.0) | new |
| Swap | button | "Swap" (primary), after Check it | newjersey_apply | keep | New: same window (0.2.0) | new |
| Gloves and helmet | switch | Both ways of the window: a box, on when the draft has colours; when on, the colours of gloves and helmet as colour fields with their #RRGGBB text | newjersey_gear | keep | New: same window (0.2.0) | new |
| Place of name and numbers | switch | Both ways of the window, for a draft that says where they go: a box, on | — | keep | New: same window (0.2.0) | new |
| Draft on the player | list | A draft with a jersey sheet: the kit in 3D beside the changes; "Pants and socks from" when another draft has them; Front, Side, Back, Name and number | — | keep | New: same window (0.2.0) | new |
| Read the jerseys | button | Shown when they were not read yet | newjersey_read | keep | New: same window (0.2.0) | new |
| Cancel | button | "Cancel" | newjersey_close | keep | New: same window (0.2.0) | new |
| Use these | button | Puts the ticked changes on the Tuner page, or the ticked pictures on the Suite's mod list; not applied | drafts_use | keep | New: same window | new |
| Delete | button | Asks once, deletes the draft | drafts_delete | keep | New: same window | new |

## Window: Logs

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Logs title | text | Window title "Logs" (wide modal; shown when the logs slice is open) | — | keep | Same window | 0 → 0 |
| Logs help paragraph | text | "What to look at when something goes wrong, in one place. The zip goes to your Downloads folder, with your folder path, user name and computer name taken out. Nothing is sent anywhere." | — | drop | — | — |
| Logs note | text | `s.note` in the good status line, role status, when present after an action | — | keep | Same window | 0 → 0 |
| Logs error | warning | `s.error` in the bad alert line, role alert, when present | — | quiet | — | — |
| Log group headings | text | "NHL 24", "This PC" and "Overtime" above their file groups; a group shows only when it has files | — | keep | Same window | 0 → 0 |
| Log file checkbox | switch | One per log file: Checkbox labelled `f.label`, checked per `f.pick` or the player's change, disabled while busy; selection is local and chosen ids go with Save as one zip | — | keep | Same window | 0 → 0 |
| Log file metadata | text | "{f.when} · {size}" (size as B, KB or MB) beside each log file | — | keep | Same window | 0 → 0 |
| No logs text | text | "No logs yet." when there are no log files | — | keep | Same window | 0 → 0 |
| Open folder button | button | Ghost "Open folder" | logs_folder | more | Same window | 0 → 0 |
| Copy summary button | button | Ghost "Copy summary"; calls for a summary then copies it to the clipboard and shows "Copied" for about 1.6 s | logs_summary | keep | Same window | 0 → 0 |
| Save as one zip button | button | Primary "Save as one zip", or "Saving..." while zipping; disabled while busy or no files are ticked; sends the ticked file ids | logs_zip | keep | Same window | 0 → 0 |
| Close button | button | Ghost "Close"; Escape or clicking beside also closes the window | logs_close | keep | Same window | 0 → 0 |

## Window: My edits

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| My edits title | text | Window title "My edits ({s.edits_count})" (wide modal; shown when `s.edits_open`) | — | keep | Same window | 0 → 0 |
| My edits intro text | text | "These changes are in the open roster, {s.roster.name}. Save writes them; until then the game does not see them." (roster name only when a roster is open) | — | drop | — | — |
| No edits text | text | "No edits yet. Change a player, lines or a strategy, then come back here." shown when the edits list is empty | — | keep | Same window | 0 → 0 |
| Edits list | list | One row per edit, newest last: tab chip `e.tab`, optional code chip `e.code`, label `e.label`; undone edits have no undo button | — | keep | Same window | 0 → 0 |
| Undo back to here / Undo button | button | Per edit when not undone: "Undo back to here ({e.after + 1})" when `e.after` else "Undo"; disabled while busy; title "Takes back this edit and the {e.after} made after it" or "Takes back this edit" | edits_undo_to | keep | Same window | 0 → 0 |
| Undo the last one button | button | "Undo the last one", disabled when `!s.can_undo` or busy | edits_undo | keep | Same window | 0 → 0 |
| Redo button | button | "Redo", disabled when `!s.can_redo` or busy | edits_redo | keep | Same window | 0 → 0 |
| Close button | button | Big pick button "Close"; Escape or clicking beside also closes the window | edits_open | keep | Same window | 0 → 0 |

## Window: Question

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Question title | text | `dialog.title`; tone `dialog.tone` paints the title red when set (shown when a question dialog exists) | — | keep | Same window | 0 → 0 |
| Question lines | text | One paragraph per `dialog.lines` (question text from Python, e.g. delete or unsaved edits) | — | keep | Same window | 0 → 0 |
| Question buttons | button | One big button per `dialog.buttons`: label `b.label`, style primary pick / danger / plain ghost, sends answer `b.answer` for `dialog.id`; Escape or click beside answers plain cancel/back (or first plain, or the only button) | answer | keep | Same window | 0 → 0 |
| Ask why (in "NHL 24 closed by itself", only once the TallCedar terminal was set up) | button | Plain "Ask why" beside OK: opens the terminal with what happened and the last 25 lines of the game's log, without names and paths, in its line, not sent | answer | more | New: the question after a crash (0.2.0) | new |

## Window: Details

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Details heading | text | Drawer title "Details" (open when Details is toggled, Esc closes, or `?details=1` at start) | — | keep | Same window | 0 → 0 |
| Error log button | button | Small "Error log" | open_error_log | quiet | — | — |
| Close button | button | Small "Close", closes the drawer (Esc also closes) | — | keep | Same window | 0 → 0 |
| Details log output | text | `useLog()` lines joined by newline in a monospace block; auto-scrolls to the bottom while following, pauses if scrolled up | — | keep | Same window | 0 → 0 |

## Window: Putback notice

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Putback title | text | Card title "Your edits came off" (Mods tab only, when `putback` has items, until answered) | — | keep | Same window | 0 → 0 |
| Putback lead | text | "Overtime took these edits of yours out of the game files so that the originals fit." plus, when put-back-able items exist, " Put them back on top of the files that are there now?"; role status | — | keep | Same window | 0 → 0 |
| Putback item checkbox | switch | One per put-back-able item: Checkbox labelled `i.label`, ticked by default, disabled while busy; unticked ids are left out of `putback_apply` | — | keep | Same window | 0 → 0 |
| Putback problem warning | warning | "Not put back: {i.problem}" per item when `i.problem` exists; role alert | — | quiet | — | — |
| Cannot put back item | warning | Bold `i.label` plus reason `i.cannot`, shown instead of a checkbox when the item cannot be put back | — | quiet | — | — |
| Putback package/leave note | text | When put-back-able items exist: "If the installed package changed the same thing, yours replaces the package's. What you leave unticked stays off." (package sentence only when `u.package`) | — | drop | — | — |
| Put back button | button | Primary "Put back", shown when put-back-able items exist; disabled while busy or nothing ticked; title "Makes each ticked edit again, with a backup. The game must be closed. Undo is on Suite, Mods & restore."; sends ticked ids | putback_apply | keep | Same window | 0 → 0 |
| Cancel button | button | "Cancel", shown while `u.running` | putback_cancel | keep | Same window | 0 → 0 |
| Leave them off / OK button | button | "Leave them off" when put-back-able items exist else "OK"; disabled while busy; title "Closes this note. Overtime will not ask again." | putback_drop | keep | Same window | 0 → 0 |

## Page: Setup

This page is called **Settings** since 0.2.0.

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Page tip | text | "Pick the build you play and the roster you work on. Everything else follows them." (exported `tip`, shown by shell help bar) | — | more | Bottom bar tip | 0 → 0 |
| Automatic look | text | Not drawn: re-reads the setup state every 4 s (and on window focus) while the window is visible and focused | setup_look | auto | — | — |
| Card 1 heading | text | "Where is NHL 24?" (step 1) | — | keep | Settings > Game heading (Game and build) | 0 → 0 |
| Card 1 info "?" button | button | "?" help button (aria-label "More about this", title "Where is NHL 24?"); opens the popover | — | more | Settings > Game row title tooltips (no ? button) | 0 → 0 |
| Card 1 info "?" popover text | text | Popover "Where is NHL 24?" with sections Find game, Get a build, Folders, Memory (explains eboot.bin, per-build user folders, GitHub downloads, hilals/HajDEO/Tallcedar-native, Utah exe swap, memory use) | — | drop | — | — |
| Game folder row | text | Label "Game"; path of the game folder (template), or "Not found" / "No NHL 24 build was found" | — | keep | Settings > Game, Game | 0 → 0 |
| Find game... button | button | "Find game..." (primary when no game folder yet, ghost otherwise; title "Pick the folder with eboot.bin, or a build's folder"). In a browser with no folder picker it falls back to a typed-path prompt | setup_find, setup_find_set | keep | Settings > Game, Find game... | 0 → 0 |
| Game and build line | text | "NHL 24 version <version>, update <update>, <region>" or "No game yet", plus "<build name>" and ", version <v>" for the Tallcedar-native build | — | keep | Settings > Game, Version line | 0 → 0 |
| Get a build label | text | "Get a build from GitHub:" (shown when some build is not present) | — | keep | Settings > Game, Download buttons | 0 → 0 |
| Download build button | button | "Download <build name>" per missing build (hilals, HajDEO); title explains newest release goes in the app folder, game not copied | setup_download | keep | Settings > Game, Download <build> | 0 → 0 |
| Utah label | text | "Utah Mammoth:" (shown when the Utah update is available in this app folder) | — | keep | Settings > Game, Utah | 0 → 0 |
| Apply Utah update button | button | "Apply Utah update to all builds"; long title lists textures, 01.60 colours, hilals 01.00 exe swap and backup, rosters untouched | setup_utah | keep | Settings > Game, Apply Utah update to all builds | 0 → 0 |
| Restore stock Utah files button | button | "Restore stock Utah files"; disabled when nothing installed and no colours applied; title explains undo through Suite backups, exe not restored | setup_utah_restore | more | Settings > Game > Tools > Restore stock Utah files | 0 → 1 |
| Check Utah colours button | button | "Check Utah colours"; title "Reads the game files of every build and says whether the Utah team colours are in them. It changes nothing." | setup_utah_check | more | Settings > Game > Tools > Check Utah colours | 0 → 1 |
| Utah status note (applied) | text | Shown when installed: "Applied <tag> (<when>): <n> textures to <build list>." (tag and when omitted when absent) | — | keep | Settings > Game, Utah notes | 0 → 0 |
| Utah idle note | text | Shown when not installed: "Mammoth jersey, logo and Utah blue textures into every hilals, HajDEO and Tallcedar-native build (no download), and the Utah colours into their games. Rosters are kept." | — | drop | — | — |
| Utah colours note | text | Shown when colours applied: "Utah team colours: applied (<when>). Restore stock Utah files reverses this." | — | keep | Settings > Game, Colours applied note | 0 → 0 |
| Utah colours problem | warning | Shown when colours failed: "Utah team colours were not changed: <problem>" | — | quiet | — | — |
| Hilals exe note | text | Shown when exe state is known: "Hilals nhl24.exe: hilals' own; Apply Utah update replaces it with the rebuilt 1.0.2 for APP_VER 01.00." / "rebuilt 1.0.2 with the Utah rename (APP_VER 01.00 and 01.60)." / "hilals' own (APP_VER 01.60, rename included)." / "hilals' own, left as it is for APP_VER <v or not known>." / "Hilals nhl24.exe is not hilals' shipped 1.0.2 file; it is left as it is." | — | keep | Settings > Game, Hilals exe row | 0 → 0 |
| Folders summary | text | Collapsible "Folders" with count "all found" or "<n> set by you" / "<n> not there yet" | — | keep | Settings > Game, Folders fold | 0 → 0 |
| Folder rows | list | One row per folder: labels from Python (Build, Game, Settings and controls, Rosters, Overtime's backups); path or "Not there yet" | — | keep | Settings > Game, Folders fold | 1 → 1 |
| Auto folder button | button | "Auto" (only on a folder the user picked); title "Undo the folder you picked" | setup_auto | quiet | — | — |
| Open folder button | button | "Open"; disabled when the folder is not there | open_path | keep | Settings > App > Tools > Open roster folder | 0 → 1 |
| No build warning | warning | Shown when no build: "No build yet: download hilals or HajDEO above, or press Find game and pick the folder of a build you already have." | — | quiet | — | — |
| Problems list | warning | One status banner per problem from Python (tone; role alert when it stops play) | — | quiet | — | — |
| Low memory warning | warning | Shown when RAM is low: RAM message text from Python | — | quiet | — | — |
| Status row | text | Running: "NHL 24 is running. Settings can be changed when it is closed." Otherwise: "Ready to play. " (when a build is ready with no stopping problem) plus the RAM text (when not low) | — | keep | Settings > Game, Ready to play line | 0 → 0 |
| Check again button | button | "Check again" | setup_refresh | keep | Settings > Game, Check again | 0 → 0 |
| Card 2 heading | text | "Boost performance" | — | keep | Settings > Picture and Performance headings | 0 → 0 |
| Card 2 info "?" button | button | "?" help button (aria-label "More about this", title "Boost performance"); opens the popover | — | more | Settings > Picture and Performance row title tooltips | 0 → 0 |
| Card 2 info "?" popover text | text | Popover "Boost performance": sections Build, Output size, Upscaler, Frame rate, V-Sync, Frame generation, PS4 Pro mode, Textures, F9 overlay (conditional sections/texts by build features: Tallcedar-native line, DLSS text) | — | drop | — | — |
| No build empty state | text | "No NHL 24 build was found beside this app." (shown when builds list is empty) | — | quiet | — | — |
| Build row label | text | Label "Build" | — | keep | Settings > Game, Build label | 0 → 0 |
| Build picker | field | Select of builds (labels from Python; first option "Pick a build" when none current; title from build about) | setup_build | keep | Settings > Game, Build select | 0 → 0 |
| Set up build button | button | "Set it up" (primary) or "Set up again" (ghost when memory fix already ready); opens the "Set up the Tallcedar-native build" window | — | keep | Settings > Game, Set it up / Set up again | 0 → 0 |
| Build about line | text | Shown when a build is picked: "<build.about>. It has its own settings, rosters and saves." | — | drop | — | — |
| Settings read error | warning | Shown when the card could not be read: error text from Python | — | quiet | — | — |
| Memory fix note | text | Shown with the memory-fix switch: "On passes NHLPORT_VRAM_GC=1 to the Tallcedar-native build; Off passes 0 to compare without it (superseded-image reclaim and the backported tiled-image download-back GC are turned off; other fork features still run)." | — | drop | — | — |
| Memory fix switch | switch | Label "Memory fix"; switch "Give graphics memory back" | setup_vram_gc | keep | Settings > Performance, Memory fix | 0 → 0 |
| Render resolution control | field | "Automatic", "1080p", "1440p" (from 8 GB), "4K" (from 12 GB); shown for the Tallcedar-native build from emulator 1.1.7; new in 0.1.43 | setup_render | keep | Settings > Performance, Render resolution | 0 → 0 |
| Settings for a weaker PC button | button | "Settings for a weaker PC"; asks first and lists what changes; new in 0.1.43 | setup_weaker | keep | Settings > Performance, Weaker PC | 0 → 0 |
| Put my settings back button | button | Conditional render.weaker: "Put my settings back"; new in 0.1.43 | setup_weaker_undo | keep | Settings > Performance, Weaker PC | 0 → 0 |
| Output size control | field | Label "Output size"; segmented of sizes from Python | setup_set | keep | Settings > Picture, Output size | 0 → 0 |
| Output size note | text | "The game draws at 1920 x 1080 and is scaled to this size (W x H)." (window) or "scaled to your screen." (fullscreen), plus a size note from Python | — | more | Settings > Picture, Output size note | 0 → 0 |
| Display control | field | Label "Display"; segmented of modes from Python | setup_set | keep | Settings > Picture, Display | 0 → 0 |
| V-Sync switch | switch | "V-Sync" inside the Display row; title varies: "Frame generation keeps V-Sync off" / "Present mode is Immediate (Game settings): frames can tear" / "On: no tearing, a little more delay"; disabled while frame generation is on | setup_set | keep | Settings > Picture, V-Sync | 0 → 0 |
| Frame generation control | switch | Shown only while the file has it on; label "Experimental frame generation (2x)" with the multiple in use; note says it is no longer offered and that V-Sync comes back, and names missing NVIDIA files | setup_set | keep | Settings > Performance, Experimental frame generation | 0 → 0 |
| Frame rate control | field | Shown when the build has frame rate; label "Frame rate"; segmented of rates from Python (e.g. "60 FPS"); above 60 a note: "NHL 24 is made for 60: a higher limit gives rougher dips." | setup_set | keep | Settings > Performance, Frame rate | 0 → 0 |
| Cutscenes and menus control | field | Label "Cutscenes and menus"; "Full speed" or "Steady 30, as on the console" ("Half the limit (N)" at another limit); one note on what happens | setup_set | keep | Settings > Performance, new row Cutscenes and menus | new |
| Upscaler control | field | Label "Upscaler"; segmented of upscalers from Python (DLSS option disabled with its reason as title) | setup_set | keep | Settings > Picture, Upscaler | 0 → 0 |
| Upscaler caution note | warning | Shown when DLSS is chosen and unusable: "DLSS needs an NVIDIA RTX card" or "<dll> is missing beside nhl24.exe" | — | quiet | — | — |
| DLSS quality control | field | Shown when DLSS is on; label "DLSS quality"; segmented of qualities from Python | setup_set | keep | Settings > Picture, DLSS quality | 0 → 0 |
| Sharpness control | field | Shown for FSR/DLSS; label "Sharpness"; slider 0-1000 shown as "<n> %", written when let go; disabled when ReShade sharpening is on; note "ReShade does the sharpening (Game settings, Graphics)." | setup_set | keep | Settings > Picture, Sharpness | 0 → 0 |
| Textures control | field | Shown when the build has texture options; label "Textures"; segmented of LODs from Python | setup_set | keep | Settings > Picture, Textures | 0 → 0 |
| 16x filtering switch | switch | "16x filtering" inside the Textures row | setup_set | keep | Settings > Picture, 16x filtering | 0 → 0 |
| Stretch to fill switch | switch | "Stretch to fill" inside the Picture row (shown when the build has it); title "No black bars on a screen that is not 16:9, but shapes get wider or taller" | setup_set | keep | Settings > Picture, Stretch to fill | 0 → 0 |
| PS4 Pro mode switch | switch | "PS4 Pro mode" inside the Picture row (shown when the build has it); title "Experimental: finer shadows and reflections, needs more graphics memory" | setup_set | keep | Settings > Performance, PS4 Pro mode | 0 → 0 |
| F9 overlay switch | switch | Label "F9 overlay"; switch toggles the overlay on/off | setup_perf | keep | Settings > Performance, Overlay (aria-label F9 overlay) | 0 → 0 |
| F9 overlay note | text | Shown when on: "The game starts with <perf_env vars> for the FPS." or "Without FPS: the game starts as its own launcher starts it." | — | more | Settings > Performance, Experimental frame generation note | 0 → 0 |
| Overlay view label | text | "At the start" (shown when overlay is on) | — | keep | Settings > Performance, At the start label | 0 → 0 |
| Overlay view control | field | Shown when overlay is on: segmented Off / Compact / Detailed; Off title "Hidden until you press F9" | setup_perf | keep | Settings > Performance, At the start | 0 → 0 |
| Show FPS switch | switch | Shown when overlay is on: "Show FPS" | setup_perf | keep | Settings > Performance, Show FPS | 0 → 0 |
| Overtime window note | text | Shown with the hide switch: "It comes back when the game closes." | — | drop | — | — |
| Hide Overtime switch | switch | Label "Overtime window"; switch "Hide Overtime while you play" (shown when the app can hide while playing) | setup_hide_play | keep | Settings > App, Hide Overtime | 0 → 0 |
| Settings row label | text | Label "Settings" | — | keep | Settings > Game heading (Game and build) | 0 → 0 |
| Game settings button | button | Gear icon + "Game settings"; disabled when the build has no settings file or it could not be read; opens the Game settings window | — | keep | Settings > Game, Game settings... | 0 → 0 |
| Controllers button | button | Gamepad icon + "Controllers"; same disabled rule; opens the Controllers window | — | keep | Settings > Controllers, Controllers... | 0 → 0 |
| Keyboard button | button | Keyboard icon + "Keyboard"; same disabled rule; opens the Keyboard window | — | keep | Settings > Controllers, Keyboard... | 0 → 0 |
| Battery label | text | Label "Battery" (only when a controller is found) | — | keep | Settings > Controllers, Battery label | 0 → 0 |
| Battery lines | list | One line per controller from Python: "<name> (wireless): <battery text>", coloured by state; battery text variants: "Full, plugged in", "About <n>%, charging", "Charging", "About <n>%, on battery", "About <n>%, on battery. Charge it soon", "Plugged in", "level not sent yet", "Battery level not reported"; polled every 30 s and on focus | setup_pads | keep | Settings > Controllers, Battery lines | 0 → 0 |
| Colours button | button | "Colours" / "Done" on the first controller line; opens the battery colour picker | — | more | Settings > Controllers > Tools > Battery colours... | 0 → 1 |
| Read level button | button | Shown on a controller that is asleep: "Read level"; title explains Bluetooth battery level is only sent when asked | setup_pads | quiet | — | — |
| Battery colour inputs | field | Shown when the colour picker is open: three colour inputs labelled "On battery", "Low (<low>% or less)", "Charging or full"; saved 300 ms after the pick rests | setup_pad_colour | keep | Window: Battery colours (from Settings > Controllers > Tools) | 0 → 1 |
| Reset battery colours button | button | "Reset" in the colour picker; disabled when no colour is set; clears all three back to defaults | setup_pad_colour | quiet | — | — |
| Card 3 heading | text | "Franchise copies" | — | keep | Settings > App heading | 0 → 0 |
| Card 3 info "?" button | button | "?" help button (aria-label "More about this", title "Franchise copies"); opens the popover | — | more | Settings | 0 → 0 |
| Card 3 info "?" popover text | text | Popover "Franchise copies": a copy is made before Play when a saved Franchise changed, newest 10 kept; Put back keeps the current Franchise first; close NHL 24 first | — | drop | — | — |
| Franchise empty state | text | "No Franchise copies yet. They are made when you press Play." (shown when no copies) | — | keep | Settings > App, Franchise copies | 0 → 0 |
| Franchise copy list | list | One row per copy: label from Python (date/name), meta "<when> · <size>" | — | keep | Settings > App, Franchise copies list | 0 → 0 |
| Put back button | button | "Put back" per copy; disabled while busy or game running; title "Copies the Franchise that is there now first, then puts this copy back" or "Close NHL 24 first" | setup_franchise_put | more | Settings > App > Tools > Put back <copy> | 0 → 1 |
| Card 4 heading | text | "Which roster do you work on?" (step 2) | — | keep | Settings > App heading (Roster you work on) | 0 → 0 |
| Card 4 info "?" button | button | "?" help button (aria-label "More about this", title "Which roster do you work on?"); opens the popover | — | more | Settings > App row title tooltips | 0 → 0 |
| Card 4 info "?" popover text | text | Popover "Which roster do you work on?": sections Your rosters (custom rosters of the picked build) and Copy to another build (per-build rosters, backups kept) | — | drop | — | — |
| Roster count line | text | Shown when rosters exist: "<n> saved" + "in <build name>" | — | keep | Settings > App, Rosters count | 0 → 0 |
| Roster empty state | text | Text from Python (rosters slice `empty`) when the build has no custom roster | — | keep | Settings > App, Roster empty line | 0 → 0 |
| Roster list | list | Radio group "Your rosters": one row per roster with name, meta "<place>" (when different from name), "Saved <date>"; picked row is marked; clicking picks it | rosters_open | keep | Settings > App, Your rosters list | 0 → 0 |
| Roster problem line | warning | Shown on a roster row with a problem: problem text from Python | — | quiet | — | — |
| Open folder button | button | "Open folder" on a roster row; opens the roster's folder | open_path | more | Settings > App > Tools > Open roster folder | 0 → 1 |
| Copy... button | button | Shown on a roster row without a problem when another build exists; disabled while busy or game running; title "Copy this roster to another build" / "Close NHL 24 first"; opens the Copy to another build window | — | more | Settings > App > Tools > Copy roster... | 0 → 1 |
| App colour | field | Row "App colour" in Settings > App: Purple / Blue / Teal; saves at once in localStorage and changes the whole app colour | — | keep | New Settings > App step row | new |

## Window: Game settings

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Window title | text | "Game settings: <build name>" (plain "Game settings" while loading) | — | keep | Same window | 0 → 0 |
| Loading text | text | "Reading the settings..." (until the settings are read) | setup_settings | keep | Same window | 0 → 0 |
| Tab strip | button | Tabs from Python (General, Graphics, Input, Log, Debug; only tabs with fields are sent); one button per tab, picked tab marked | — | keep | Same window | 0 → 0 |
| Blocked banner | warning | Shown when the file may not be written: "Close NHL 24 first: it reads its settings when it starts and may write over them." or "Windows did not say whether NHL 24 is running, so nothing can be changed now." | — | quiet | — | — |
| Locked tab banner | text | Shown when every field on the tab is fixed: the lock reason text from Python | — | quiet | — | — |
| Group headings | text | One heading per field group from Python on the open tab (e.g. System, Volume, Audio, Trophies, GPU, Input, Log, Vulkan) | — | keep | Same window | 0 → 0 |
| Setting rows | field | One row per setting from Python on the open tab: label, control by kind (checkbox, select, device, GPU select, slider with value and unit, number field, text field), help tip on hover/focus, "Fixed" chip when locked, shown only when show_if matches the current values | — | keep | Same window | 0 → 0 |
| Field warnings | warning | Shown when the current value has a warning from Python (e.g. "Fullscreen can hide the F9 overlay. Borderless looks the same and keeps it.") | — | quiet | — | — |
| Help line | text | "Point at a setting to see what it does." or "<label> <help>" plus the lock text in italics; title is the settings file path | — | more | Same window | 0 → 0 |
| Restore defaults button | button | "Restore defaults" (footer, left); disabled while loading, busy or blocked | — | more | Same window | 0 → 0 |
| Restore confirm text | text | After pressing Restore defaults: "Every page back to what the build ships?" (alertdialog "Restore defaults?") | — | keep | Same window | 0 → 0 |
| Yes, restore button | button | "Yes, restore" (danger, small); fills every unlocked field with its default | — | keep | Same window | 0 → 0 |
| No button | button | "No" (ghost, small); closes the confirm | — | keep | Same window | 0 → 0 |
| Message note | text | Status message in the footer: "The settings could not be read." or a Python error (bad); "Saved. NHL 24 uses them from its next start." (good) | — | keep | Same window | 0 → 0 |
| Refused note | warning | Save refused because the file changed outside: reply error or "Not saved.", then the settings are read again | setup_settings | quiet | — | — |
| Defaults note | text | After restore: "Defaults filled in: Save or Apply to keep them." | — | keep | Same window | 0 → 0 |
| Close button | button | "Close" (ghost) | — | keep | Same window | 0 → 0 |
| Apply button | button | "Apply" (ghost); disabled when nothing changed, busy or blocked; saves without closing | setup_settings_save, setup_settings | keep | Same window | 0 → 0 |
| Save button | button | "Save" (primary); disabled while busy or when blocked with unsaved changes; saves and closes; re-reads the settings when refused with changed file | setup_settings_save, setup_settings | keep | Same window | 0 → 0 |

## Window: Controllers

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Window title | text | "Controllers" | — | keep | Same window | 0 → 0 |
| Loading text | text | "Reading the bindings..." (until the bindings are read) | setup_input | keep | Same window | 0 → 0 |
| Blocked banner | warning | Shown when the file may not be written: text from Python (`configfile.blocked()`) | — | quiet | — | — |
| File line | text | "For <build name> and any controller it sees (DualShock 4, DualSense, Xbox). Each PS4 button takes the button you pick on your controller. File: <path>" | — | keep | Same window | 0 → 0 |
| Buttons heading | text | "Buttons" | — | keep | Same window | 0 → 0 |
| Button mapping selects | field | One select per PS4 output from Python (Cross, Circle, Square, Triangle, L1, R1, L2, R2, L3, R3, Options, Touchpad click, D-pad up/down/left/right); options from Python (Cross / A, Circle / B, ... Touchpad / Back, D-pad ..., Nothing) | — | keep | Same window | 0 → 0 |
| Sticks heading | text | "Sticks" | — | keep | Same window | 0 → 0 |
| Left stick select | field | Label "Left stick"; options Left stick / Right stick | — | keep | Same window | 0 → 0 |
| Right stick select | field | Label "Right stick"; options Left stick / Right stick | — | keep | Same window | 0 → 0 |
| Deadzones heading | text | "Deadzones" | — | keep | Same window | 0 → 0 |
| Deadzones help | text | "How far a stick moves before the game sees it (inner), and where it counts as all the way (outer). 1 to 127." | — | more | Same window | 0 → 0 |
| Deadzone sliders | field | Label "Left stick" and "Right stick", each with Inner and Outer sliders 1-127 showing the number (aria-label "<side> stick <Inner/Outer>") | — | keep | Same window | 0 → 0 |
| Lightbar heading | text | "Lightbar" | — | keep | Same window | 0 → 0 |
| Light select | field | Label "Light"; options "The game's own", "One colour", and "Follow the battery" only when the build supports it | — | keep | Same window | 0 → 0 |
| Lightbar colour input | field | Shown when Light is "One colour": "Colour", colour input | — | keep | Same window | 0 → 0 |
| Lightbar battery colours | field | Shown when Light is "Follow the battery": three colour inputs "On battery", "Low (<low>% or less)", "Charging or full" | — | keep | Same window | 0 → 0 |
| Lightbar battery help | text | Shown with the battery colours: "While NHL 24 runs, the light on the controller has the colour of its battery's state. The battery line on Setup uses the same three colours: a change here changes both." | — | more | Same window | 0 → 0 |
| Newer lightbar note | text | Shown when the build is older: "From version 1.1.3 of this build on, the light can also follow the controller's battery." | — | drop | — | — |
| Restore defaults button | button | "Restore defaults" (footer); disabled while loading, busy or blocked | — | more | Same window | 0 → 0 |
| Restore confirm text | text | "Every button back to its own?" (alertdialog "Restore defaults?") | — | keep | Same window | 0 → 0 |
| Yes, restore button | button | "Yes, restore" (danger, small); fills the shipped defaults | — | keep | Same window | 0 → 0 |
| No button | button | "No" (ghost, small) | — | keep | Same window | 0 → 0 |
| Message note | text | Footer status: "The bindings could not be read." / "Saved. NHL 24 uses them from its next start." / "Defaults filled in: Save or Apply to keep them." | — | keep | Same window | 0 → 0 |
| Refused note | warning | Save refused because the file changed outside: reply error or "Not saved.", then the bindings are read again | setup_input | quiet | — | — |
| Close button | button | "Close" (ghost) | — | keep | Same window | 0 → 0 |
| Apply button | button | "Apply" (ghost); disabled when nothing changed, busy or blocked | setup_input_save, setup_input | keep | Same window | 0 → 0 |
| Save button | button | "Save" (primary); disabled while busy or when blocked with unsaved changes; saves and closes; re-reads when refused with changed file | setup_input_save, setup_input | keep | Same window | 0 → 0 |

## Window: Keyboard

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Window title | text | "Keyboard" | — | keep | Same window | 0 → 0 |
| Loading text | text | "Reading the bindings..." (until the bindings are read) | setup_input | keep | Same window | 0 → 0 |
| Blocked banner | warning | Shown when the file may not be written: text from Python (`configfile.blocked()`) | — | quiet | — | — |
| File line | text | "Keys of <build name>. Click a slot, then press a key, a combination (up to 3 keys) or a mouse button. Right-click a slot to clear it. L2 is <keys>, R2 is <keys>. File: <path>" (trigger keys read from the current bindings, "no key yet" when empty) | — | keep | Same window | 0 → 0 |
| Buttons and sticks heading | text | "Buttons and sticks" | — | keep | Same window | 0 → 0 |
| Key slot rows | button | One row per PS4 output from Python (Cross ... Right stick half speed); 3 slots each (more if bound); each slot button shows the pretty key combo or is empty; title "<combo> (right-click clears)" or "Click, then press a key"; right-click clears a slot; a combo used elsewhere is taken from that other action | — | keep | Same window | 0 → 0 |
| Capturing slot | button | While capturing, the slot button reads "Press a key..."; other slots are disabled; Escape cancels; up to 3 keys or modifiers or mouse buttons or wheel | — | keep | Same window | 0 → 0 |
| Mouse wheel error | warning | "The mouse wheel cannot move a stick." (whilst capturing a stick axis slot and the wheel is rolled) | — | quiet | — | — |
| Mouse as a stick heading | text | "Mouse as a stick" | — | keep | Same window | 0 → 0 |
| Mouse moves select | field | Label "Mouse moves"; options Nothing / The left stick / The right stick | — | keep | Same window | 0 → 0 |
| Mouse parameter sliders | field | Shown when Mouse moves is not Nothing: one slider per mouse parameter from Python with label from map (Deadzone offset, Speed, Speed offset), own range and step, value shown (speed 1 decimal, others 3) | — | keep | Same window | 0 → 0 |
| Mouse as a stick help | text | "F7 in the game switches it on and off." | — | more | Same window | 0 → 0 |
| Emulator keys heading | text | "Emulator keys" | — | keep | Same window | 0 → 0 |
| Emulator key slots | button | One label + slot button per emulator hotkey from Python (Fullscreen on / off, The emulator's FPS counter, Pause the emulator, Reload these bindings, Quit the game, Mouse as a stick on / off, Mouse as motion on / off, Mouse as touchpad on / off, Volume up, Volume down, Screenshot, Screenshot with overlays, Emulator settings, Add a player, Remove a player, Mark a glitch in the log); shows pretty combo or "None"; click captures, right-click clears | — | keep | Same window | 0 → 0 |
| F9 note | text | "F9 belongs to Overtime's overlay while the game is in front. To pause with a key as well, give Pause another one. File: global.ini." | — | more | Same window | 0 → 0 |
| Restore defaults button | button | "Restore defaults" (footer); disabled while loading, busy, capturing or blocked | — | more | Same window | 0 → 0 |
| Restore confirm text | text | "Every key back to its own?" (alertdialog "Restore defaults?") | — | keep | Same window | 0 → 0 |
| Yes, restore button | button | "Yes, restore" (danger, small); fills the shipped default keys | — | keep | Same window | 0 → 0 |
| No button | button | "No" (ghost, small) | — | keep | Same window | 0 → 0 |
| Message note | text | Footer status: "The bindings could not be read." / "Saved. NHL 24 uses them from its next start." / "Defaults filled in: Save or Apply to keep them." | — | keep | Same window | 0 → 0 |
| Refused note | warning | Save refused because the file changed outside: reply error or "Not saved.", then the bindings are read again | setup_input | quiet | — | — |
| Close button | button | "Close" (ghost); while capturing it cancels the capture instead | — | keep | Same window | 0 → 0 |
| Apply button | button | "Apply" (ghost); disabled when nothing changed, busy, capturing or blocked | setup_input_save, setup_input | keep | Same window | 0 → 0 |
| Save button | button | "Save" (primary); disabled while busy, capturing or when blocked with unsaved changes; saves and closes; re-reads when refused with changed file | setup_input_save, setup_input | keep | Same window | 0 → 0 |

## Window: Copy to another build

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Window title | text | "Copy to another build" | — | keep | Same window | 0 → 0 |
| Intro line | text | "Copy <roster name>. The original stays where it is." | — | keep | Same window | 0 → 0 |
| Error or blocked warning | warning | Shown when targets failed or are blocked: reply error, "The app did not answer." or the blocked text | setup_copy_targets | quiet | — | — |
| Unsaved edits warning | warning | Shown when the roster has unsaved edits: "Your <n> unsaved edit is not in the copy. Save first to take them along." (plural "edits are") | — | quiet | — | — |
| Target build control | field | Shown when more than one build is a target: segmented of target build names from Python; first pick defaults to the Tallcedar-native build if present | setup_copy_targets | keep | Same window | 0 → 0 |
| Slot label | text | "Slot in <target build name>:" | — | keep | Same window | 0 → 0 |
| Slot list | list | Radio group "Slots": one row per slot of the target build with label from Python (slot label), the roster name under it when taken and not "Custom Roster", and a tag "Free" (good) or "In use: backed up, then replaced" (caution) | setup_copy_targets | keep | Same window | 0 → 0 |
| Cancel button | button | "Cancel" (big) | — | more | Same window | 0 → 0 |
| Copy button | button | "Copy" (primary, big), or "Write over it..." when the chosen slot is taken; disabled when no slot is picked or the copy is blocked; closes the window and copies | setup_copy | keep | Same window | 0 → 0 |

## Window: Set up the Tallcedar-native build

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Window title | text | "Set up the Tallcedar-native build" | — | keep | Same window | 0 → 0 |
| Intro paragraph 1 | text | "This is the Tallcedar-native build: HajDEO 0.9.5 with hilals 1.0.2 (DLSS, up to 144 FPS, PS4 Pro, Utah Mammoth, texture overrides) and our memory fix against the slowdown after a few games. Your other builds stay as they are." | — | more | Same window | 0 → 0 |
| Intro paragraph 2 | text | "It has its own settings, rosters and saves. It uses a game folder you already have, so nothing large is copied." | — | more | Same window | 0 → 0 |
| Game folder label | text | "Game folder:" | — | keep | Same window | 0 → 0 |
| Game folder list | list | Radio group "Game folder": one row per game folder from Python with its label and path; "The folder in use" is appended when the current game folder is not already listed; picked row is marked | — | keep | Same window | 0 → 0 |
| Another folder button | button | "Another folder..."; opens the folder picker (typed path prompt in a browser); adds the picked folder as the choice | pick_folder | more | Same window | 0 → 0 |
| Copy settings checkbox | switch | Shown when a twin build exists: "Copy the settings and controls of <twin build name>" (on by default when the build is not ready yet) | — | keep | Same window | 0 → 0 |
| Copy rosters checkbox | switch | Shown when a twin build exists and it has rosters: "Copy its roster too (the originals stay)" or "Copy its <n> rosters too (the originals stay)" | — | keep | Same window | 0 → 0 |
| Setup error | warning | Shown when setting up failed: role alert error text from Python | — | quiet | — | — |
| Cancel button | button | "Cancel" (big) | — | more | Same window | 0 → 0 |
| Set it up button | button | "Set it up" (primary, big); disabled when no game folder is picked, the game is running or the app is busy; closes on success | setup_vram | keep | Same window | 0 → 0 |

## Page: Patch

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Roster update card (no roster open) | text | Card n 1, title "Roster update", featured; shown when no roster is open (u.roster missing) | — | keep | Patch Update card empty state | 0 → 0 |
| Empty-state prompt | text | "No roster is open. Pick a saved roster of this build to update, or open one in Setup:" (same card) | — | keep | Patch Update card empty state | 0 → 0 |
| Saved roster list | list | Conditional r.rows.length > 0: each item shows roster name, optional problem text, optional "Saved {date}" | rosters_open | keep | Patch Update card empty state, saved rosters list | 0 → 0 |
| Saved roster Open button | button | "Open" inside each saved roster row; the row itself also opens | rosters_open | keep | Patch Update card empty state, Open | 0 → 0 |
| Empty-state fallback note | text | Conditional no saved rows: r.empty message or "No saved rosters in this build yet." | — | quiet | — | — |
| Go to Setup button | button | "Go to Setup" in the empty Roster update card | — | keep | Patch Update card empty state, Go to Settings | 0 → 0 |
| Roster update card heading | text | Card n 1, title "Roster update", featured; shown when a roster is open | — | keep | Patch Update card title | 0 → 0 |
| Saved status tag | text | "Not saved yet" (caution) or "Saved" (good) in card aside | — | keep | Patch Update card Saved / Not saved yet tag | 0 → 0 |
| Header Check again button | button | Conditional checked and step > 0: "Check again" or "Check for today's update" (u.file); title "Gets today's rosters and compares again" | rosterupdate_check | more | Patch > Tools > Check again | 0 → 1 |
| Roster state line | text | u.state.text with tone mark, role status | — | keep | Patch Update card state line | 0 → 0 |
| From-file note | text | Conditional u.file: "From your file, {when}." plus "The file has no {parts} part; those changes are left out." when missing | — | quiet | — | — |
| Order stepper | list | Ordered list Check, Apply, Save; current step highlighted, earlier steps done | — | keep | Patch Update card 1-2-3 order | 0 → 0 |
| Cancel button (running) | button | Conditional u.run.can_cancel: "Cancel" | rosterupdate_cancel | keep | Patch Update card main button while running | 0 → 0 |
| Apply button | button | When step is Apply and not running: "Apply {N} change(s)" | rosterupdate_apply | keep | Patch Update card main button (Apply when changes are listed) | 0 → 0 |
| Check button | button | Otherwise, not running: "Check", "Check again" (plan exists) or "Check for today's update" (u.file) | rosterupdate_check | keep | Patch Update card main button (Update/Check) | 0 → 0 |
| Update & save button | button | "Update & save"; disabled busy or u.done; title one step check/apply/save with backup, hand changes stay for review | rosterupdate_run | keep | Patch > Update & save | 0 → 1 |
| Save this update as a file button | button | Conditional checked or u.can_save_file: "Save this update as a file"; title save the pages this check used for another roster, folder or PC | rosterupdate_save_file | more | Patch > Tools > Save this update as a file | 0 → 1 |
| Save-update folder prompt | field | Conditional reply.type: window.prompt "The full path of a folder to save the update file:" | rosterupdate_save_file | more | Patch > Tools > Save this update as a file prompt | 1 → 1 |
| Use an update file button | button | "Use an update file"; title open an update file saved by a check, also without internet | rosterupdate_use_file | more | Patch > Tools > Use an update file | 0 → 1 |
| Use-update file path prompt | field | Conditional reply.type: window.prompt "The full path of the update file (.otroster):" | rosterupdate_use_file | more | Patch > Tools > Use an update file prompt | 1 → 1 |
| Roster update Info button | button | "?" with label "What the roster update does"; popover title "The roster update" and sections How it goes, What to patch, Ratings Model, What it does not do | — | more | Patch > Choose what short note and row tooltips | 0 → 1 |
| Roster update help text | text | Help paragraphs on check/apply/save/update step, NHL loading, roster update vs roster + ratings sources, ratings model sources and formula, contract/injury limits | — | drop | — | — |
| Undo the update button | button | Conditional u.can_undo: "Undo the update"; title "Takes the whole update back" | rosterupdate_undo | more | Patch > Tools > Undo the update | 0 → 1 |
| Current roster label | text | "Roster" label plus u.roster.name (title shows u.roster.place) | — | keep | Page bar R2 Roster dropdown | 0 → 1 |
| Change it in Setup button | button | "Change it in Setup" | — | keep | Page bar R2 Roster dropdown > Change in Settings | 0 → 1 |
| Done note | text | Conditional u.done: u.done message | — | keep | Patch Update card done line | 0 → 0 |
| Save to label | text | Conditional SaveRow (save and save.roster and u.unsaved): "Save to" | — | keep | Patch Update card Save to label (when unsaved) | 0 → 0 |
| Save mode segmented | field | Options save.modes, value save.mode; disabled save.busy | save_mode | keep | Patch Update card Save as segmented | 0 → 0 |
| New roster name field | field | Conditional save.mode === 'new': placeholder "Name of the new roster", value save.name | save_name | keep | Patch Update card Save as New name field | 0 → 0 |
| Save button | button | save.button.text; disabled when not save.button.enabled; title "Writes the roster, after a backup" | save | keep | Patch Update card Save (white, Square) | 0 → 0 |
| Load hint note | text | "After saving, load {roster name} in NHL 24 under Customize Rosters."; dimmed once done and saved | — | keep | Patch Update card note under Save | 0 → 0 |
| What to patch label | text | Conditional u.mode: "What to patch" | — | keep | Page bar L2 What to patch dropdown | 0 → 0 |
| Patch mode segmented | field | Conditional u.mode: options "Roster update" and "Roster + ratings" (with titles); value u.mode.ratings | rosterupdate_mode | keep | Page bar L2 What to patch dropdown choices | 0 → 1 |
| Patch mode help note | text | Conditional u.mode: "Today's rosters and lines, and ratings from real stats." or "Today's rosters and lines. Ratings stay as they are." | — | keep | Page bar L2 What to patch option titles | 1 → 1 |
| What the update puts in heading | text | "What the update puts in" | — | keep | Patch Update card What will change heading | 0 → 0 |
| Comparison hint | text | "Compared {when}" when a plan exists, otherwise "Looking changes nothing." | — | keep | Patch Update card What will change note | 0 → 0 |
| Troubled source warning | warning | Conditional per p.sources with problem: "{name}: {problem}" plus "The copy of {as_of} is used." when saved | — | quiet | — | — |
| Stale comparison warning | warning | Conditional p.old and not busy: "The roster was changed after this comparison. Press Check again." | — | quiet | — | — |
| Changed by you fold button | button | Conditional conflicts exist: chevron button, title "Fold" or "Show" | — | more | Patch > Tools > Changed by you | 0 → 1 |
| Changed by you heading | text | Title "Changed by you", count "{n} of {m} ticked", sub "The real NHL says otherwise. They stay as you made them, unless you tick them." | — | more | Window: Changed by you title | 0 → 1 |
| Changed by you list | list | Each conflict row: name, team tag (conditional x.team), text and optional reason | — | more | Window: Changed by you list (from Patch Tools) | 0 → 1 |
| Change it checkbox | switch | Per conflict row: label "Change it", on = x.on, disabled busy | rosterupdate_take | more | Window: Changed by you Change it (from Patch Tools) | 1 → 1 |
| Changes by club fold button | button | Chevron button, title "Fold" or "Show" | — | keep | Patch Update card What will change list | 0 → 0 |
| Changes by club heading | text | Title "Changes by club", count "{total} in {n} NHL clubs", sub "Untick a club to leave it as it is; press its name to see each change." | — | keep | Patch Update card What will change list | 0 → 0 |
| Change kind chips | list | Conditional p.counts.length > 0: tags "{n} {kind}" per change kind | — | keep | Patch Update card change kind chips | 0 → 0 |
| Club checkbox | switch | Per club with total > 0: ticked when c.on > 0; title "Leave {name} as it is" or "Update {name}"; disabled busy | rosterupdate_club | keep | Patch Update card club checkboxes | 0 → 0 |
| Club name button | button | Club name with count "{on} of {total}" or total; sub c.text; title "{name}: {text}. Show each change"; opens club changes window | rosterupdate_list | keep | Patch Update card club name button | 0 → 0 |
| Ratings Model fold button | button | Conditional rating_counts present: chevron button, title "Fold" or "Show" | — | more | Patch > Tools > Ratings Model | 0 → 1 |
| Ratings Model heading | text | Title "Ratings Model", count "{changed} would change" or "already applied", sub scope text plus high/medium/low confidence and skipped counts | — | more | Patch > Tools > Ratings Model heading | 0 → 1 |
| Ratings Model summary text | text | Paragraph "Ratings Model from real stats (MoneyPuck.com + NHL Edge + NHL.com + AHL stats): ... Fetched only when you press Check." | — | drop | — | — |
| See every player's overalls button | button | "See every NHL/AHL player's old and new overall"; opens Ratings Model window | rosterupdate_ratings | more | Patch > Tools > See every NHL/AHL player's old and new overall | 1 → 1 |
| Parts of the update fold button | button | Chevron button, title "Fold" or "Show" | — | more | Patch > Choose what > Parts of the update | 0 → 1 |
| Parts of the update heading | text | Title "Parts of the update", count "{on} of {n} on", sub "Clubs, new players, numbers, letters, lines, AHL." | — | more | Patch > Choose what > Parts of the update heading | 0 → 1 |
| Part row sub text | text | Per switch: w.sub, or "Switch on AHL clubs first." when w.locked | — | more | Patch > Choose what > Parts of the update > What each part does | 1 → 2 |
| Part row Info button | button | "?" with title w.title and text "{sub} Source: {source}." | — | more | Patch > Choose what > Parts of the update > What each part does | 1 → 2 |
| Part row switch | switch | Per part: on = w.on, label w.title, disabled busy or w.locked | rosterupdate_option | more | Patch > Choose what > Parts of the update switches | 1 → 1 |
| To know fold button | button | Conditional u.failed or p.notes exist: chevron button, title "Fold" or "Show" | — | more | Patch > Choose what > Parts of the update > What each part does | 0 → 1 |
| To know heading | text | Title "To know", count of failed plus notes, sub first item | — | more | Patch > Choose what > Parts of the update > What each part does | 1 → 2 |
| To know notes list | list | List of u.failed followed by p.notes strings | — | quiet | — | — |
| Franchise ages card heading | text | Conditional ages.open: card title "Franchise ages" | — | keep | Patch side column Franchise ages card | 0 → 0 |
| Ages state line | text | u.text with tone dot; role status | — | keep | Patch side column Franchise ages state | 0 → 0 |
| Check ages button | button | "Check ages"; disabled when not u.can.check | ages_check | keep | Patch side column Check ages | 0 → 0 |
| Apply ages button | button | "Apply..."; disabled when not u.can.apply | ages_apply | keep | Patch side column Apply... | 0 → 0 |
| Back to real birth dates button | button | "Back to real birth dates"; disabled when not u.can.back | ages_back | more | Patch side column Back to real birth dates | 0 → 0 |
| Ages summary tags | list | Conditional report: "{n} players move" (or "player moves"), "Under 18 in a new Franchise: {now} now, {after} after" | — | keep | Patch side column Franchise ages tags | 0 → 0 |
| Ages sample table | list | Conditional report.samples.length > 0: table columns Player, Franchise now, After, Real age | — | more | Patch side column Franchise ages sample table | 0 → 0 |
| Ages warnings | warning | Conditional report.warnings: each warning string; first is warn-styled when report.blocked > 0 | — | quiet | — | — |
| Ages save note | text | "Press Save to keep it, then start a new Franchise." when applied and unsaved; otherwise "Only a Franchise you start after saving uses the new ages." (dimmed when applied) | — | keep | Patch side column Franchise ages note | 0 → 0 |
| Prospects update card heading | text | Conditional pr slice exists: card title "Prospects update (experimental)" | — | keep | Patch > Prospects > Prospects heading | 0 → 1 |
| Prospects intro note | text | "Adds real draft prospects for a new Franchise."; dimmed when applied | — | keep | Patch > Prospects > Prospects short note | 0 → 1 |
| Enable prospects update switch | switch | "Enable prospects update"; on = u.enabled, disabled busy | prospectupdate_toggle | keep | Patch > Prospects > Enable prospects update | 0 → 1 |
| Prospects Info button | button | "?" with label "What the prospects update does"; popover "The prospects update" and sections What it adds, How it goes, Draft-board order, Drafted players, Your own prospects | — | more | Patch > Prospects > Enable prospects update tooltip | 1 → 1 |
| Prospects help text | text | Long help on draft-class years, club placement, check/apply/save, draft-board order, drafted players, CSV templates | — | drop | — | — |
| Prospects roster label | text | Conditional u.roster: "Roster: {name}" | — | keep | Patch > Prospects > Prospects Roster line | 0 → 1 |
| Prospects all-in status | text | Conditional enabled and allIn: "Already applied: every prospect is in this roster. No need to run it again."; role status | — | quiet | — | — |
| Check prospects button | button | Conditional u.enabled: "Check prospects" or "Check again" when u.checked; disabled when not u.can.check | prospectupdate_check | keep | Patch > Prospects > Check prospects | 0 → 1 |
| Prospects Cancel button | button | Conditional u.enabled and u.can.cancel: "Cancel" | prospectupdate_cancel | keep | Patch > Prospects > Cancel prospects | 0 → 1 |
| Prospects Apply button | button | Conditional u.enabled: "Apply {N} change(s)"; disabled when not u.can.apply | prospectupdate_apply | keep | Patch > Prospects > Apply N changes (prospects) | 0 → 1 |
| Undo prospects edit button | button | Conditional u.enabled: "Undo prospects edit"; disabled when not u.can.undo | prospectupdate_undo | more | Patch > Prospects > Undo prospects edit | 0 → 1 |
| Prospects Save this update as a file button | button | Conditional u.enabled and u.checked: "Save this update as a file" | rosterupdate_save_file | more | Patch > Tools > Save this update as a file | 0 → 1 |
| Prospects Use an update file button | button | Conditional u.enabled: "Use an update file" | rosterupdate_use_file | more | Patch > Tools > Use an update file | 0 → 1 |
| Prospects from-file note | text | Conditional u.enabled and u.file: "From your file, {when}." | — | quiet | — | — |
| Order real prospects checkbox | switch | Conditional u.enabled: "Order real prospects by public rankings"; on = !!b.order, disabled busy | prospectupdate_board | more | Patch > Prospects > Order real prospects by public rankings | 0 → 1 |
| Order help Info button | button | "?" with label "What ordering by public rankings does" and reordering explanation | — | more | Patch > Prospects > Prospects help note | 1 → 2 |
| Make first-rounders surer checkbox | switch | "Make the strongest first-rounders surer"; on = !!b.certainty, disabled busy or not b.order | prospectupdate_board | more | Patch > Prospects > Make the strongest first-rounders surer | 0 → 1 |
| Surer help Info button | button | "?" with label "What making first-rounders surer does" and up-to-32-players explanation | — | more | Patch > Prospects > Prospects help note | 1 → 2 |
| Keep drafted players checkbox | switch | "Keep drafted players with their NHL club"; on = !!b.rights, disabled busy | prospectupdate_board | more | Patch > Prospects > Keep drafted players with their NHL club | 0 → 1 |
| Rights help Info button | button | "?" with label "What keeping drafted players with their club does" and rights explanation | — | more | Patch > Prospects > Prospects help note | 1 → 2 |
| Board options help text | text | Explanations of rankings order, surer first-rounders, drafted players with their club | — | drop | — | — |
| Your own prospects label | text | Conditional u.enabled: "Your own prospects: {csv_folder}" or "none (bundled prospects only)" | — | more | Patch > Prospects > Your own prospects line | 0 → 1 |
| Add/Change CSV folder button | button | "Add a CSV folder" or "Change CSV folder"; disabled busy | pick_folder, prospectupdate_csv | more | Patch > Prospects > Add/Change CSV folder | 0 → 1 |
| CSV folder path prompt | field | Conditional reply.type: window.prompt "The full path of your prospects CSV folder (with prospects.csv):" | prospectupdate_csv | more | Patch > Prospects > Add/Change CSV folder prompt | 1 → 1 |
| Stop using it button | button | Conditional u.csv_folder: "Stop using it"; disabled busy | prospectupdate_csv | more | Patch > Prospects > Stop using it | 0 → 1 |
| Save CSV templates button | button | "Save CSV templates"; disabled busy | pick_folder, prospectupdate_templates | more | Patch > Prospects > Save CSV templates | 0 → 1 |
| Templates folder prompt | field | Conditional reply.type: window.prompt "The full path of an empty folder for the templates:" | prospectupdate_templates | more | Patch > Prospects > Save CSV templates prompt | 1 → 1 |
| No roster note | text | Conditional not u.roster_open: "Open a roster in Setup first." | — | quiet | — | — |
| Prospects problem text | warning | Conditional u.problem: Why text showing the problem | — | quiet | — | — |
| Prospects running status | text | Conditional u.running: "Applying prospects…" or "Checking prospects…"; role status | — | keep | Patch > Prospects > Prospects running note | 0 → 1 |
| Prospects summary tags | list | Conditional u.checked: tags "{n} new", "{n} updated", "{n} already up to date", "{n} skipped"; conditional meta.board tag "{n} ordered by public rankings", "{n} surer first-rounders", meta.rights tag "{n} kept with their NHL club", and dataset id with "as of {date}" | — | keep | Patch > Prospects > Prospects summary tags | 0 → 1 |
| Prospects warnings notes | warning | Conditional u.checked: each meta.warnings string as a note | — | quiet | — | — |
| Prospect classes list | list | Conditional u.checked and u.classes: "{year} draft (game {game_year}): {add} new, {update} updated, {same} already up to date, {skip} skipped" per class | — | more | Patch > Prospects > Draft classes fold | 1 → 2 |
| Prospects to add/update fold | list | Conditional u.changes.length > 0: details summary "Prospects to add or update ({n})" or add/update variant, open by default; rows show action tag, name, position, team, text or reason | — | keep | Patch > Prospects > Prospects change list | 0 → 1 |
| Skipped prospects fold | list | Conditional u.skipped.length > 0: details summary "Skipped ({n})"; rows show name or "(unknown)" and reason or text | — | more | Patch > Prospects > Skipped fold | 1 → 2 |
| Prospects save note | text | "After Apply, press Save, then start a new Franchise."; dimmed when applied and not u.can.undo | — | keep | Patch > Prospects > Prospects note | 0 → 1 |
| What's in your roster now heading | text | Conditional u.roster: card n 2, title "What's in your roster now" | — | keep | Patch side column What's in your roster now | 0 → 0 |
| Now state line | text | "Updated here, not saved yet." / "Updated {when}, {n} changes." / "Not updated with this app yet." at tone dot | — | keep | Patch side column roster state | 0 → 0 |
| Players fact | text | "Players" and "{nhl} on {clubs} NHL clubs, {free} free agents" | — | keep | Patch side column Players fact | 0 → 0 |
| Real NHL fact | text | Conditional left and left.real > 0: "Real NHL" and "{matching} of {real} players are on their club" | — | keep | Patch side column Real NHL fact | 0 → 0 |
| Left fact | text | "Left" and "Press Check to compare." when no left data, otherwise "{n} difference(s)" or "No differences" plus "· before your last edit" or "{when}" | — | keep | Patch side column Left fact | 0 → 0 |
| Game builds card heading | text | Card n 3 when a roster is open, else n 2; title "Game builds" | — | keep | Patch side column Game builds | 0 → 0 |
| Game builds Check button | button | Card aside: "Check"; title "Asks GitHub for the newest versions"; disabled s.busy | patch_check | keep | Patch side column Check builds | 0 → 0 |
| No-build empty text | text | Conditional s.builds empty: "No NHL 24 build was found." | — | quiet | — | — |
| Build row | list | Per build: name, installed version or "version unknown" (title folder), state sub line with newest version/date or release date, tone class | — | keep | Patch side column build row | 0 → 0 |
| What is new button | button | Conditional b.notes: "What is new"; opens patch notes window | patch_notes | more | Patch > Tools > What is new in <build> | 0 → 1 |
| Versions button | button | Conditional b.notes: "Versions..."; title "Every version on GitHub: install an older one if a newer one does not work"; disabled while running | patch_versions | more | Patch > Tools > Versions for <build>... | 0 → 1 |
| Build Cancel button | button | Conditional running build and s.run.can_cancel: "Cancel" | patch_cancel | keep | Patch side column build Cancel | 0 → 0 |
| Put the files back button | button | Conditional b.broken: "Put the files back"; disabled s.busy | patch_repair | quiet | — | — |
| Update to newest button | button | Conditional b.can_update and not running: "Update to {newest}"; title "Replaces the program files only. Your game, saves, settings and controls stay." | patch_update | keep | Patch side column Update to <newest> | 0 → 0 |
| Roll back button | button | Conditional b.rollback and not running: "Roll back to {version or 'the one before'}"; title "Replaced {when}" | patch_rollback | more | Patch > Tools > Roll back <build> | 0 → 1 |
| Daily auto-check switch | switch | "Check once a day when I open Patch"; on = s.auto | patch_auto | more | Patch > Tools > Check once a day | 0 → 1 |
| Checked label | text | "Checked {when}" when s.checked, otherwise "Not checked yet" | — | keep | Patch side column Checked line | 0 → 0 |
| Roster tool note | text | Conditional s.tool: "hilals' roster tool {version} ({date})" plus newer / nothing newer / is the newest note | — | more | Patch > Tools > hilals' roster tool note | 0 → 1 |

## Window: {club name}: {n} change(s)

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Club changes title | text | Modal title "{club name}: {n} change(s)" (singular "change" when 1) | — | keep | Same window | 0 → 0 |
| No-changes empty note | text | Conditional rows.length === 0: "Nothing to change here." | — | quiet | — | — |
| Change rows list | list | Per change row: name, position, text and optional reason after "·" | — | keep | Same window | 0 → 0 |
| Per-change checkbox | switch | Ticked when r.on; disabled l.busy; title "Leave this one out" when on, "Make this change" when off | rosterupdate_pick | keep | Same window | 0 → 0 |
| Close button | button | "Close"; Escape and click outside also close | rosterupdate_list | keep | Same window | 0 → 0 |

## Window: {build label}: what is new

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Release notes title | text | Modal title from slice f.title, "{build label}: what is new" | — | keep | Same window | 0 → 0 |
| Release notes list | list | Per version section: heading "{version} · {date}" and preformatted release text (up to 12 entries; fallback "This release has no notes.") | — | keep | Same window | 0 → 0 |
| GitHub page button | button | "GitHub page"; title "Opens GitHub in your browser" | open_link | more | Same window | 0 → 0 |
| Close button | button | "Close"; Escape and click outside also close | patch_notes | keep | Same window | 0 → 0 |

## Window: {build label}: versions on GitHub

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Versions title | text | Modal title from slice v.title, "{build label}: versions on GitHub" | — | keep | Same window | 0 → 0 |
| Versions intro note | text | "You have {installed or 'an unknown version'}. Another version replaces only the program files beside nhl24.exe: your game, saves, settings and controls stay. Going back keeps the version you had, so Roll back brings it back." | — | more | Same window | 0 → 0 |
| Version rows list | list | Per version: version label, date, and "yours" for the installed one | — | keep | Same window | 0 → 0 |
| Install version button | button | "Install {version}"; disabled v.busy or running this build; closes the window and installs that tag | patch_versions, patch_update | more | Same window | 0 → 0 |
| Close button | button | "Close"; Escape and click outside also close | patch_versions | keep | Same window | 0 → 0 |

## Window: Ratings Model (MoneyPuck.com + NHL Edge + NHL.com + AHL stats)

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Ratings Model title | text | Modal title "Ratings Model (MoneyPuck.com + NHL Edge + NHL.com + AHL stats)" | — | keep | Same window | 0 → 0 |
| Ratings Model intro text | text | Paragraph "Ratings Model from real stats: ... Credit: MoneyPuck.com (non-commercial use, listed public CSVs only)." describing sources, scope and fetching | — | drop | — | — |
| Ratings legend counts | text | "{changed} would change", scope text, "{n} high confidence", "{n} medium confidence", "{n} low confidence", "{n} left unchanged for too little data" | — | keep | Same window | 0 → 0 |
| Player ratings list | list | Per row: confidence tag, name, league · team · position · type, overall "old → new" or "old (kept)" / "old, no change", groups text, attribute changes or reason note | — | keep | Same window | 0 → 0 |
| Close button | button | "Close"; Escape and click outside also close | rosterupdate_ratings | keep | Same window | 0 → 0 |

## Page: Roster

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Mode switch | field | Segmented "Roster" / "Franchise" (titles "The open roster" / "Look at a Franchise save"); when Franchise is picked the Franchise view is shown instead of the roster below | franchise_view | keep | Page bar subpages (Roster / Franchise) | 0 → 0 |
| Empty state reason (when s.why, e.g. no roster open) | text | s.why message in a Why block | — | auto | — | — |
| Button "Go to Setup" (only in the empty state, when not loaded and not busy) | button | "Go to Setup" opens the Setup tab | — | keep | Roster empty state, Go to Settings | 0 → 0 |
| Players card title | text | s.title: team name, league name, or "All players" | — | auto | — | — |
| Team chip (only when scope is Team) | text | team code chip in the team's colours (title = team name) | — | auto | — | — |
| Player count | text | "<N> players" or "<N> found" | — | auto | — | — |
| Search box | field | input placeholder "Find a player", aria-label "Find a player"; focus warms the search; typing searches; Enter / ArrowDown flush and focus the list; Escape clears | roster_warm, roster_search | keep | Roster white search box (Triangle focuses it) | 0 → 0 |
| Scope switch | field | Segmented "Team" / "League" / "All" (titles "The team's players" / "Every player of this league" / "Every player of the roster"); searches again in the new scope | roster_search | keep | Roster page bar R2 Show dropdown (This team / This league / Everyone) | 0 → 1 |
| Button "New player..." | button | title "Make a new player for any club or the free agents"; opens the New player window; disabled while busy | — | keep | Roster search row New player... raised button | 0 → 0 |
| Button "Check roster..." | button | title "What is wrong in this roster, and what the game accepts but looks odd"; opens the Check roster window; disabled while busy | — | more | Roster > Tools > Check roster... | 0 → 1 |
| Button "Utah colours" | button | title "Writes the Utah Mammoth team colours into this roster. It is one edit: Undo takes it back. Press Save to keep it."; disabled while busy | roster_utah_colours | more | Roster > Tools > Utah colours | 0 → 1 |
| Button "Export to spreadsheet" | button | title "Write every player's ratings to an .xlsx file in a folder you pick"; disabled while busy; in browser mode Python asks for a typed path and the Export to spreadsheet path window opens | sheets_export | more | Roster > Tools > Export to spreadsheet | 0 → 1 |
| Button "Import spreadsheet" | button | title "Read a spreadsheet you changed. You see what would change first"; disabled while busy; in browser mode Python asks for a typed path and the Import spreadsheet path window opens | sheets_import | more | Roster > Tools > Import spreadsheet | 0 → 1 |
| Trouble note (when s.trouble has items) | warning | caution button showing the first team problem (title lists every problem); click opens the Check roster window | — | quiet | — | — |
| Players table | list | virtual player list; columns Pos, #, Name, Team (only when rows of other teams are shown), Age (width 340px or more), Type (width 420px or more), OVR; sortable headers (click or Enter / Space); row click picks; Up / Down / PageUp / PageDown / Home / End move the pick; Enter goes to the card; double-click also goes to the card | roster_rows, roster_chips, roster_pick | keep | Roster page purple-head players table | 0 → 0 |
| Team chips in table rows | text | team code chip in team colours, fetched on demand for rows in view | roster_chips | auto | — | — |
| Name cell badges | text | captain / alternate letter badge; "Rights: <team>" when NHL rights are held (title "<team> holds the NHL rights"); dot "Typed on the card, not applied yet" for a draft, or "Changed, not saved yet" for an edited player | — | auto | — | — |
| Empty list message (when no rows) | text | with a query: `Nobody called "<query>" on this team. Try League or All.` or `... in this league. Try All.` or `... in this roster.`; without: "Nobody plays here." | — | auto | — | — |
| Player card title | text | picked player's name (c.title) | — | auto | — | — |
| Card status pill (when dirty or edited) | text | "not applied" (title "Press Apply or Enter") while typed changes wait; "edited" (title "Applied. Save writes it to the roster.") when applied but not saved | — | auto | — | — |
| Empty card text (no pick, or c.why) | text | "Pick a player in the list to see the card." when the list has players; "Nobody is picked." when none; or c.why | — | auto | — | — |
| Hero overall badge | text | overall value (Python's checked overall when typed, else c.values.overall) with "OVR", or "was <old>" when the overall moved; background is the team's first colour | — | auto | — | — |
| Player note line | text | c.note: "POS · #number · Captain / Alternate" | — | auto | — | — |
| Player sub line | text | c.sub: "<age> years · <role name>" | — | auto | — | — |
| Player team line | text | team code chip + team name (title = team name) | — | auto | — | — |
| Player rights line (when c.rights) | text | "Rights: <team>" with title "<team> holds the NHL rights. The team above is where the player plays now." | — | auto | — | — |
| No photo placeholder | text | silhouette figure, title "A roster file holds no photos." | — | auto | — | — |
| Summary rating bars | list | one bar per rating group: label (Hands, Shooting, Skating, Senses, Physical, Defence; goalie card: High, Low, Quickness, Positioning, Rebounds, Handling), track and value; title "<label>: the average of its ratings" | — | auto | — | — |
| Button "Move / trade..." | button | title "To another club, or in a trade for other players"; opens the Move / trade window; disabled while busy | — | keep | Roster card actions Move / trade... | 0 → 0 |
| Button "Release..." | button | title "To the free agents", or "Already a free agent." and disabled when the player is a free agent; opens the Release window | — | keep | Roster card actions Release... | 0 → 0 |
| Dressed / Scratch status (when c.status is set) | text | "Dressed" (title "On the lines of the club.") or "Scratch" (title "On the roster but not on the lines.") | — | auto | — | — |
| Card general problem alert (problems with empty key) | warning | role=alert text from the check reply | — | quiet | — | — |
| Section heading "Player" | text | caps heading over the bio fields | — | auto | — | — |
| Field "First name" | field | text input; typed changes are sent shortly after each key | roster_typed | keep | Roster card Player block | 0 → 0 |
| Field "Last name" | field | text input | roster_typed | keep | Roster card Player block | 0 → 0 |
| Field "Number" | field | numeric input, maxLength 3 | roster_typed | keep | Roster card Player block | 0 → 0 |
| Field "Position" | field | Select of positions; title "A goalie stays a goalie." or "A forward stays a forward and a defenceman a defenceman."; disabled when fewer than two options (goalie) | roster_typed | keep | Roster card Player block | 0 → 0 |
| Field "Shoots" / "Catches" (goalie card) | field | Segmented "Left" / "Right" | roster_typed | keep | Roster card Player block | 0 → 0 |
| Field "Letter" | field | Segmented "None" / "C" / "A"; disabled with title "A goalie wears no letter." for a goalie, or "A free agent wears no letter. Move the player to a club first." for a free agent | roster_typed | keep | Roster card Player block | 0 → 0 |
| Field "Born" | field | date input labelled "Born", placeholder "1997-01-13", maxLength 10 | roster_typed | keep | Roster card Player block | 0 → 0 |
| Field "Height (in)" | field | numeric input maxLength 3; aside shows feet and inches (e.g. 6'1") | roster_typed | keep | Roster card Player block | 0 → 0 |
| Field "Weight (lb)" | field | numeric input maxLength 3; aside shows kilograms (e.g. 85 kg) | roster_typed | keep | Roster card Player block | 0 → 0 |
| Field "Type" | field | Select of player types for the position group | roster_typed | keep | Roster card Player block | 0 → 0 |
| Field "Role" | field | Select of roles for the position group | roster_typed | keep | Roster card Player block | 0 → 0 |
| Field "Potential" | field | Select High / Med / Low (from the Python card fields) | roster_typed | keep | Roster card Player block | 0 → 0 |
| Field problem messages (when the check reply has p.key) | warning | role=alert text under the field or row, row marked red | roster_typed | quiet | — | — |
| Section heading "X-Factors" | text | caps heading | — | auto | — | — |
| Field "Gold" | field | Select "None" plus X-Factor ability names (title = ability description); a current unknown code stays as "Ability <code>" | roster_typed | keep | Roster card Ratings block | 0 → 0 |
| Fields "Silver 1" ... "Silver N" | field | Selects "None" plus ability names; shown up to min(slots, silver count + 1); title = ability description; the last row carries the problem "The same X-Factor is picked twice." | roster_typed | keep | Roster card Ratings block | 0 → 0 |
| Section heading "Ratings" | text | heading "Ratings" with faint range "<low>-<high>" | — | auto | — | — |
| Field "Overall" | field | numeric input maxLength 2; label "Overall <low>-<high>"; title "Changing ratings moves the overall with them. Type only an overall and the ratings move to give it. If you type both, the overall the ratings give is the one saved." | roster_typed | keep | Roster card Ratings block | 0 → 0 |
| Overall warning or hint line | warning | problems.overall (red), else check.warning, else c.overall_check when nothing is typed | roster_typed | quiet | — | — |
| Rating group heading "Puck Skills" (skater card) | text | group heading | — | auto | — | — |
| Puck Skills rating inputs | field | numeric inputs Deking, Hand-Eye, Passing, Puck Control (maxLength 3, title label or problem) | roster_typed | keep | Roster card Ratings block | 0 → 0 |
| Rating group heading "Shooting" (skater card) | text | group heading | — | auto | — | — |
| Shooting rating inputs | field | numeric inputs Slap Shot Accuracy, Slap Shot Power, Wrist Shot Accuracy, Wrist Shot Power | roster_typed | keep | Roster card Ratings block | 0 → 0 |
| Rating group heading "Skating" (skater card) | text | group heading | — | auto | — | — |
| Skating rating inputs | field | numeric inputs Acceleration, Agility, Balance, Endurance, Speed | roster_typed | keep | Roster card Ratings block | 0 → 0 |
| Rating group heading "Senses" (skater card) | text | group heading | — | auto | — | — |
| Senses rating inputs | field | numeric inputs Discipline, Offensive Awareness, Poise | roster_typed | keep | Roster card Ratings block | 0 → 0 |
| Rating group heading "Physical" (skater card) | text | group heading | — | auto | — | — |
| Physical rating inputs | field | numeric inputs Aggressiveness, Body Checking, Durability, Fighting Skill, Strength | roster_typed | keep | Roster card Ratings block | 0 → 0 |
| Rating group heading "Defence" (skater card) | text | group heading | — | auto | — | — |
| Defence rating inputs | field | numeric inputs Defensive Awareness, Faceoffs, Shot Blocking, Stick Checking | roster_typed | keep | Roster card Ratings block | 0 → 0 |
| Rating group heading "High" (goalie card) | text | group heading | — | auto | — | — |
| High rating inputs | field | numeric inputs Glove Side High, Stick Side High | roster_typed | keep | Roster card Ratings block | 0 → 0 |
| Rating group heading "Low" (goalie card) | text | group heading | — | auto | — | — |
| Low rating inputs | field | numeric inputs Glove Side Low, Stick Side Low, Five Hole | roster_typed | keep | Roster card Ratings block | 0 → 0 |
| Rating group heading "Quickness" (goalie card) | text | group heading | — | auto | — | — |
| Quickness rating inputs | field | numeric inputs Speed, Agility, Shot Recovery, Endurance | roster_typed | keep | Roster card Ratings block | 0 → 0 |
| Rating group heading "Positioning" (goalie card) | text | group heading | — | auto | — | — |
| Positioning rating inputs | field | numeric inputs Aggressiveness, Angles, Breakaway, Vision, Poise | roster_typed | keep | Roster card Ratings block | 0 → 0 |
| Rating group heading "Rebound Control" (goalie card) | text | group heading | — | auto | — | — |
| Rebound Control rating inputs | field | numeric inputs Rebound Control, Durability | roster_typed | keep | Roster card Ratings block | 0 → 0 |
| Rating group heading "Puck Handling" (goalie card) | text | group heading | — | auto | — | — |
| Puck Handling rating inputs | field | numeric inputs Passing, Poke Check, Puck Playing Frequency | roster_typed | keep | Roster card Ratings block | 0 → 0 |
| Rating problem alerts (under a group, when problems[f.key]) | warning | role=alert text per wrong rating | roster_typed | quiet | — | — |
| Button "Apply" | button | primary; disabled while busy, working, or nothing is typed; title "Something typed is wrong: it is marked red" when wrong; Enter in an input also applies | roster_apply | keep | Roster card raised Apply button | 0 → 0 |
| Button "Undo my edit" | button | disabled while busy, working, or nothing to undo; title "Forget what you typed" when dirty, else c.undo_label ("Take back: <message>") or "Nothing on this card was changed" | roster_undo | keep | Roster card quiet Undo my edit | 0 → 0 |
| Text "Enter applies" | text | faint hint beside the card footer buttons | — | drop | — | — |
| Help bar tab tip (Roster tab, when status is empty) | text | "Pick a player, change the card, then Apply. Ctrl+F finds a player." | — | drop | — | — |
| Help bar Enter action (only while the card has typed changes and is not busy) | button | key hint "✕ / Enter Apply"; runs the card's apply | roster_apply | keep | Bottom bar Enter action (Save stays Square) | 0 → 0 |

## Page: Roster - Franchise view

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Mode switch | field | Segmented "Roster" / "Franchise" (titles "The open roster" / "Look at a Franchise save"); switches back to the open roster | franchise_view | keep | Page bar subpages (Roster / Franchise) | 0 → 0 |
| Field "Franchise save" (when there are saves) | field | Select of saves labelled "<slot name> · <date>"; save list is read when the view opens; picking a save opens it | franchise_list, franchise_open | keep | Page bar Roster/Franchise row Franchise save picker | 0 → 0 |
| Field "Club" (only when a save is loaded) | field | Select of the save's clubs by name; picking one shows that club | franchise_pick_club | keep | Franchise page Club picker and L2 Team dropdown | 0 → 0 |
| Button "Export CSV..." (only when a save is loaded) | button | title "Write every player of this Franchise to a CSV file in a folder you pick"; disabled while busy; in browser mode Python asks for a typed path and the Export to CSV window opens | franchise_export | more | Franchise > Tools > Export CSV... | 0 → 1 |
| Warning note (when s.warning is set) | warning | role=status caution: "NHL 24 is running. This view may be old." or "Windows did not say whether NHL 24 is running. This view may be old." | — | quiet | — | — |
| Problem note (loaded and s.problem) | warning | role=alert bad note with the problem | — | quiet | — | — |
| Changes not saved yet region (loaded and changes exist) | list | region aria-label "Changes not saved yet": heading "Changes not saved yet" + count, one row per changed player (name, what changed, Undo) | — | keep | Franchise changes block | 0 → 0 |
| Change summary text (per change) | text | changeSummary: "Years <old> → <new>", "Contract $0.775M → $0.900M", "Rights <club> → <club>" joined by " · " (title = summary) | — | auto | — | — |
| Button "Undo" (per change) | button | ghost; drops that pending change; disabled while busy | franchise_drop_change | keep | Franchise changes block Undo | 0 → 0 |
| Button "Save as a copy..." (in the changes header) | button | primary; title "Save these changes into a new Franchise save"; disabled while busy; opens the Save as a copy window | — | keep | Franchise changes header Save as a copy... | 0 → 0 |
| Saved note (loaded, saved_slot set, no problem) | text | role=status good note: "Saved as <slot>. Your own Franchise stays as it is." | — | auto | — | — |
| Loading / empty state (not loaded) | text | Why block: s.problem or "Reading the Franchise...", with a spinner while busy | — | auto | — | — |
| Franchise players card title | text | "Search all clubs" when a query is set; "Players" in Club scope; "Prospects" or "Rights" in those scopes | — | auto | — | — |
| Player count | text | "<N> players" or "<N> found in all clubs" | — | auto | — | — |
| Button "Change..." | button | title "Change this player's contract years, amount or rights in a new copy"; disabled while busy or no player picked; opens the Change player window | — | keep | Franchise change row Change... | 0 → 0 |
| Search box | field | input placeholder "Find a player in any club", aria-label "Find a player in any club"; Enter / ArrowDown flush and focus the list; Escape clears | franchise_search | keep | Franchise white search box | 0 → 0 |
| Scope switch (only when no search query) | field | Segmented "Club" / "Prospects" / "Rights" (titles "This club's current players" / "Drafted by this club, not on its roster" / "Players whose rights this club holds") | franchise_search | keep | Franchise search row scope choices | 0 → 0 |
| Franchise players table | list | virtual table; columns Player, Club ("Club now" in Prospects / Rights), Draft, Age, OVR, Contract, Years; sortable headers; row click picks; Enter opens Change player | franchise_rows | keep | Franchise table | 0 → 0 |
| Draft cell | text | "<year> · R<round> · #<pick>" plus ", <club>" when drafted from a club (title = full text) | — | auto | — | — |
| Likely value marker | text | values flagged likely get the likely style (values read from a comparison with roster saves, not named by the game) | — | auto | — | — |
| Info "?" button on a likely value or draft | button | title "How this is known", aria-label "Why this value is likely" or "Why this draft is likely"; opens a tooltip | — | more | Franchise likely value tooltip | 0 → 0 |
| Info tooltip text | text | title "How this is known" plus "Likely: read from a comparison with roster saves, not named by the game." | — | drop | — | — |
| Empty table message | text | query: `Nobody called "<query>" in any club.`; Prospects: "No prospects for this club."; Rights: "Nobody's rights are held by this club."; Club: "Nobody plays for this club." | — | auto | — | — |

## Window: Move / trade

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Window title | text | "Move / trade" | — | auto | — | — |
| Help paragraph | text | "Pick a club. For a trade, also pick who comes back. Nothing changes until you press <action word>." | — | drop | — | — |
| Label "Leaves <home club>" | text | field label with the player's club name | — | auto | — | — |
| Leaves side player list | list | players going out: name + faint "POS · OVR OVR"; loaded from the player's club | trade_club | keep | Same window | 0 → 0 |
| Remove button "×" (per picked player, except the player being moved) | button | title "Take out", aria-label "Take <name> out"; disabled while working | — | keep | Same window | 0 → 0 |
| Select "Add another player..." (when the club has players left) | field | options "<position> · <overall> · <name>"; adds a player; disabled while working | — | keep | Same window | 0 → 0 |
| Label "Goes to" | text | field label | — | auto | — | — |
| League select (ro-to) | field | Select of leagues (Free agents hidden when a free agent is moved); changing it clears the club pick and reloads clubs | trade_leagues, trade_clubs | keep | Same window | 0 → 0 |
| Club select (ro-to, hidden when league is Free agents) | field | placeholder "Pick a club" (disabled option) + clubs of the league except the home club; disabled while working or clubs loading | trade_clubs, trade_club | keep | Same window | 0 → 0 |
| Label "Comes back from <club> (for a trade)" (when a club is picked and the player is not a free agent) | text | field label | — | auto | — | — |
| Comes-back side player list | list | picked club's players: name + faint "POS · OVR OVR" | trade_club | keep | Same window | 0 → 0 |
| Remove button "×" (comes-back side) | button | title "Take out", aria-label "Take <name> out"; disabled while working | — | keep | Same window | 0 → 0 |
| Select "Pick a player..." (comes-back side, when players remain) | field | options "<position> · <overall> · <name>"; disabled while working | — | keep | Same window | 0 → 0 |
| Trial working note | text | "Working out what would happen..." while the trial runs | trade_try | auto | — | — |
| Trial hint | text | hint for what is missing, e.g. "Pick who goes.", "Pick where they go.", "They are already there.", "A trade is between two clubs.", "Everybody who goes must be on the same club." | trade_try | auto | — | — |
| Trial problem alert | warning | role=alert bad note: what the game could not take after the picks | trade_try | quiet | — | — |
| Heading "What happens" | text | shown when the trial works | trade_try | auto | — | — |
| Changes list | list | ul of change lines from the trial | trade_try | auto | — | — |
| Club size line | text | per club: team chip + club name + "<before> → <after> of at most <limit> players" | trade_try | auto | — | — |
| Club line changes list | list | per club: line change lines, or "The lines stay as they are." when none | trade_try | auto | — | — |
| Undo note | text | "One Undo takes it back." when the trial works; "Each player is one edit in My edits." when more than one player moves without a trade coming back | — | drop | — | — |
| Main action button | button | pick button; label "Make the trade" (players come back), "Release" (to Free agents), "Move N players" (more than one goes) or "Move"; disabled while working or the trial cannot run | trade_make | keep | Same window | 0 → 0 |
| Button "Cancel" | button | closes the window | — | keep | Same window | 0 → 0 |
| Failure note | warning | role=alert bad note: problem or error from the make, else "That did not work. Nothing was changed." | trade_make | quiet | — | — |

## Window: Release player

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Window title | text | "Release <player name>" | — | auto | — | — |
| Help paragraph | text | "To the free agents, with the same ratings." | — | drop | — | — |
| Trial working note | text | "Working out what would happen..." while the trial runs | trade_try | auto | — | — |
| Trial hint | text | hint when the trial has one (e.g. "They are already there.") | trade_try | auto | — | — |
| Trial problem alert | warning | role=alert bad note: what the game could not take | trade_try | quiet | — | — |
| Heading "What happens" | text | shown when the trial works | trade_try | auto | — | — |
| Changes list | list | ul of change lines from the trial | trade_try | auto | — | — |
| Club size line | text | free agents chip + name + "<before> → <after> of at most <limit> players" | trade_try | auto | — | — |
| Club line changes list | list | line change lines at the old club, or "The lines stay as they are." | trade_try | auto | — | — |
| Undo note | text | "One Undo takes it back." when the trial works | — | drop | — | — |
| Button "Release" | button | kind danger; disabled while working or the trial cannot run | trade_make | keep | Same window | 0 → 0 |
| Button "Cancel" | button | closes the window | — | keep | Same window | 0 → 0 |
| Failure note | warning | role=alert bad note: problem or error from the make, else "That did not work. Nothing was changed." | trade_make | quiet | — | — |

## Window: New player

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Window title | text | "New player"; the window appears once the options and the club lookup have answered | — | auto | — | — |
| Help paragraph 1 | text | "The ratings start from the most similar player in the game and fit the overall you give. Change them on the card after. What you leave empty or automatic is filled in for you." | — | drop | — | — |
| Help paragraph 2 | text | "The overall here is yours to choose, up to <high>. Players the roster update on the Patch tab makes get an estimated one, never above <estimate_cap>." | — | drop | — | — |
| Field "First name" | field | text input, focused first | newplayer_try | keep | Same window | 0 → 0 |
| Field "Last name" | field | text input | newplayer_try | keep | Same window | 0 → 0 |
| Field "Position" | field | Select C, LW, RW, LD, RD, G (options from newplayer_options); changing it clears Type and Role when the position group changes | newplayer_options, newplayer_try | keep | Same window | 0 → 0 |
| Field "Shoots" / "Catches" (goalie) | field | Segmented "Left" / "Right"; label is "Catches" for a goalie | newplayer_try | keep | Same window | 0 → 0 |
| Field "Born" | field | text input placeholder "2004-05-17", maxLength 10; hint "Year-month-day" | newplayer_try | keep | Same window | 0 → 0 |
| Field "Overall" | field | numeric input maxLength 2; hint "<low> to <high>" | newplayer_try | keep | Same window | 0 → 0 |
| Field "Club" | field | league select + club select (id ro-np-club); start league comes from the open team's league when it exists; hint "<size> of at most <limit> players" when a real club is picked | trade_leagues, trade_clubs, trade_club, newplayer_try | keep | Same window | 0 → 0 |
| Field "Number" | field | numeric input maxLength 2, placeholder "Automatic"; disabled until a club is picked; hint "The club that signs a free agent gives the number." for free agents, else "Free: 1, 2, 3, 4, 5, 6..."; problem only when a club is picked | newplayer_try | keep | Same window | 0 → 0 |
| Field "Type" | field | Select "Automatic" plus types for the position group | newplayer_try | keep | Same window | 0 → 0 |
| Field "Role" | field | Select "Automatic" plus roles for the position group | newplayer_try | keep | Same window | 0 → 0 |
| Field "Potential" | field | Select "Automatic" plus High / Med / Low | newplayer_try | keep | Same window | 0 → 0 |
| Field "Height (in)" | field | numeric input maxLength 2, placeholder "Automatic"; hint shows feet and inches when typed, else "<low> to <high>" | newplayer_try | keep | Same window | 0 → 0 |
| Field "Weight (lb)" | field | numeric input maxLength 3, placeholder "Automatic"; hint "<low> to <high>" | newplayer_try | keep | Same window | 0 → 0 |
| Field hints | text | small hints under fields: "Year-month-day", "40 to 99", "N of at most 64 players", "Free: ...", reversed height in feet | — | drop | — | — |
| Field problem messages (only after a field is touched) | warning | role=alert bad note per field when the trial reports a problem | newplayer_try | quiet | — | — |
| General problems note | warning | role=alert bad note lines for problems with empty key, e.g. "That did not work. Nothing was changed." | newplayer_make, newplayer_try | quiet | — | — |
| Undo note | text | "One Undo takes it back." | — | drop | — | — |
| Button "Make player" | button | kind pick; disabled while working; Enter in an input also makes the player | newplayer_make | keep | Same window | 0 → 0 |
| Button "Cancel" | button | closes the window | — | keep | Same window | 0 → 0 |

## Window: Change player (franchise)

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Window title | text | "Change player" | — | auto | — | — |
| Player name | text | strong line with the picked player's name | — | auto | — | — |
| Field "Contract years" | field | numeric input, focused first, hint "0 to 255"; Enter saves | — | keep | Same window | 0 → 0 |
| Field "Contract amount ($)" | field | numeric input, hint "Whole steps of $5,000"; Enter saves | — | keep | Same window | 0 → 0 |
| Field "Rights club" | field | Select "No club" plus clubs numbered up to 32 | — | keep | Same window | 0 → 0 |
| Info note | text | "Only these three values change, and only in a new copy. Your Franchise save stays as it is." | — | drop | — | — |
| Problem note | warning | role=alert bad note: refused or error from the change | franchise_change | quiet | — | — |
| Button "Save change" | button | primary; disabled while working | franchise_change | keep | Same window | 0 → 0 |
| Button "Cancel" | button | disabled while working; closes the window | — | keep | Same window | 0 → 0 |

## Window: Export to CSV

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Window title | text | "Export to CSV"; shown only when Python asks for a typed path (no folder picker) | — | auto | — | — |
| Field "Full path of a folder" | field | input, focused first, spellcheck off; Enter runs the export | — | keep | Same window | 0 → 0 |
| Problem note | warning | role=alert bad note: refused or error from the export | franchise_export | quiet | — | — |
| Button "Export" | button | kind pick; disabled when the field is empty | franchise_export | keep | Same window | 0 → 0 |
| Button "Cancel" | button | closes the window | — | keep | Same window | 0 → 0 |

## Window: Save as a copy

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Window title | text | "Save as a copy" | — | auto | — | — |
| New-save note | text | "This is new. Your own Franchise stays as it is." | — | drop | — | — |
| Copy explanation | text | "The changed player(s) will be written into a new Franchise save in the first free place (BeAGM0 to BeAGM15). Nothing is replaced." (singular "player" when one change) | — | drop | — | — |
| Changed players list | list | one row per change: player name + what changes (Years / Contract / Rights summary) | — | auto | — | — |
| Problem note | warning | role=alert bad note: refused or error from the save, or "Wait for the current action to finish, then try again."; also s.problem | franchise_save_copy | quiet | — | — |
| Button "Save as a copy" / "Saving..." | button | primary; disabled while busy or nothing changed; text is "Saving..." while busy; the window closes by itself after the save when no changes are left | franchise_save_copy | keep | Same window | 0 → 0 |
| Button "Cancel" | button | disabled while busy; closes the window | — | keep | Same window | 0 → 0 |

## Window: Check roster

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Window title | text | "Check roster" | — | auto | — | — |
| Loading note | text | "Looking through every team..." while the check runs | roster_check | auto | — | — |
| Failed note | warning | role=alert bad note: "The check did not work. The Logs say why." | roster_check | quiet | — | — |
| Fine note | text | good note: "Nothing stops Save." | roster_check | auto | — | — |
| Blocking intro | warning | bad note: "Save will not write the roster until these are fixed, because the game could not take it." | roster_check | quiet | — | — |
| Group heading | text | "<rule title> (<N>)" per group; the count is left off the "Overall differs in Franchise" (franchise_overall) group | roster_check | auto | — | — |
| Group help line | text | small-note plain-words advice for the rule (e.g. "Use Move / trade to put the player on the right club.", "Set them on the cards.") | — | drop | — | — |
| Group rows list | list | ul of the check's problem lines | roster_check | keep | Same window | 0 → 0 |
| Button "Go there" | button | kind link on a row when it has r.team or r.player; shows that team / player on the roster and closes the window | roster_show | keep | Same window | 0 → 0 |
| Button "Make Franchise-ready" | button | kind pick, shown only for the franchise_overall warning group (label "Working..." while busy); runs the fix, then reloads the check | roster_franchise_fix, roster_check | keep | Same window | 0 → 0 |
| Button "Show the other N" | button | kind link, when a group has more than 40 rows and not all are shown; shows the rest | — | more | Same window | 0 → 0 |
| Warnings intro | text | small-note: "The rest does not stop Save. It was in the roster already, or the game accepts it." | roster_check | drop | — | — |
| Button "Close" | button | kind pick; closes the window | — | keep | Same window | 0 → 0 |

## Window: Export/Import spreadsheet path

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Window title | text | Export variant: "Export to spreadsheet"; Import variant: "Import spreadsheet"; shown only when Python answers {type: true} (no native file picker) | — | auto | — | — |
| Field path input | field | Export variant label "Full path of a folder"; Import variant label "Full path of the spreadsheet (.xlsx or .csv)"; input, focused first, spellcheck off; Enter runs it | — | keep | Same window | 0 → 0 |
| Problem note | warning | role=alert bad note: refused or error from the call | sheets_export, sheets_import_path | quiet | — | — |
| Button "Export" / "Read it" | button | kind pick; disabled when the field is empty; Export variant label "Export", Import variant label "Read it" | sheets_export, sheets_import_path | keep | Same window | 0 → 0 |
| Button "Cancel" | button | closes the window | — | keep | Same window | 0 → 0 |

## Window: Import spreadsheet

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Window title | text | "Import <file name>" (the preview window, shown when the sheets slice has a read file) | — | auto | — | — |
| Rows read note | text | "<N> row(s) read. Nothing is changed yet." | — | auto | — | — |
| Caution notes | warning | caution notes from the reader (e.g. "X-Factors are left as they are: the file does not have all six of their columns.", notes that some rows have another club, position or birth date) | — | quiet | — | — |
| Heading "Left out (<N>)" | text | h4, shown when refused_count is above 0 | — | auto | — | — |
| Refused table | list | scroll table with columns Where, Player, Why; rows from the refused list (first SHOWN rows) | — | auto | — | — |
| More refused note | text | "and <N> more" when refused_count is above the rows shown | — | auto | — | — |
| Heading "Will change (<N>)" | text | h4 | — | auto | — | — |
| Changes list | list | ul of "<player>: <what changes>" per change; last item "and <N> more players" when changes_count is above the rows shown | — | auto | — | — |
| No changes note | text | "Every player in the file is already like this in the roster." when there are no changes | — | auto | — | — |
| Undo note | text | "One Undo takes the whole import back." when there are changes | — | drop | — | — |
| Apply button | button | kind pick; label "Change <N> player(s)" or "Nothing to change"; disabled while busy or with no changes | sheets_apply | keep | Same window | 0 → 0 |
| Button "Cancel" | button | calls close (also on Escape or clicking beside); drops the preview | sheets_close | keep | Same window | 0 → 0 |

## Page: Lines

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Why card (when s.why is set: no roster, unreadable roster or a team that cannot be shown) | text | Centred "why" card with the team chip when s.team and the s.why message | — | quiet | — | — |
| Team chip in the header | text | Small team Code (logo/code) from s.team | — | keep | Page bar L2 Team dropdown panel header | 0 → 1 |
| Page switcher (when s.shown) | field | Segmented control over s.pages from Python: Even strength, Power play, Penalty kill, 4 on 4, 3 on 3, Extra attackers, Shootout, Letters; the picked value is s.page | lines_page | keep | Page bar R2 Lines dropdown | 0 → 1 |
| Header title (when not s.shown, e.g. the Letters-only view) | text | s.title, template "{team}: lines" | — | keep | Lines page heading | 0 → 0 |
| Not applied pill (when s.touched) | text | Pill in the header aside: "Not applied" | — | quiet | — | — |
| Page note (when s.shown) | text | Small note s.note for the page, e.g. "Who dresses and who plays together at five on five. A player you bring in takes every place of the one who goes out." or "Pick C, A or none for each player. A new C takes the C from the old one. A team wears at most three letters." | — | keep | Lines page note | 0 → 0 |
| Broken lines block (when s.broken) | warning | Caution note listing b.problems, then either the repair preview (b.can_repair) or the reason line; carries the heading "These lines are mixed up" only when full (not s.shown) | — | quiet | — | — |
| Broken heading (s.broken and full, i.e. not s.shown) | text | Subhead "These lines are mixed up" | — | quiet | — | — |
| Broken problem line (one per b.problems entry) | text | Message template from Python, e.g. "{label} ({title}) holds {value}, but the game's values go from 0 to {high}." and other problem texts | — | quiet | — | — |
| Repair preview lead (b.can_repair) | text | Faint line "Repair would do this and leave the rest alone:" | — | drop | — | — |
| Repair steps list (b.can_repair) | list | Bulleted b.steps what Repair would do, plus "and {b.more} more" when b.more > 0 | — | quiet | — | — |
| Broken reason line (not b.can_repair) | text | Faint b.reason, plus " Deal all lines again works too." when b.can_deal | — | quiet | — | — |
| Repair lines button (b.can_repair; caution button, small when not full) | button | "Repair lines", title "One edit: Undo takes it back", disabled while s.busy | lines_repair | more | Lines > Tools > Repair lines | 0 → 1 |
| Deal all lines again button (not b.can_repair, full, b.can_deal) | button | "Deal all lines again", disabled while s.busy | lines_deal | more | Lines > Tools > Deal all lines again | 0 → 1 |
| Unit title (one per unit in s.units) | text | Subhead u.title, templates "Forward line {n}", "Defence pair {n}", "Goalies", "Unit {n}: 5 men", "Unit {n}: 4 men", "Unit {n}: 3 men", "Unit {n}", "Extra attackers", "Shooters" | — | keep | Lines unit block heading | 0 → 0 |
| Slot button (one per slot in each unit) | button | Place button with label K (LW, C, RW, LD, RD, G or letter slot label), player name or "Empty", and faint "{position} · catches/shoots {hand} · {overall ?? 'no rating'}" (catches for G, shoots otherwise); title "{Place words} (changed)" when changed; on when picked, changed class, hole class when empty, aria-pressed; click picks the place | lines_slot | keep | Lines dark slot blocks | 0 → 0 |
| Escape key on a picked place | button | Releases the picked place (calls lines_slot with no player) and returns focus to its slot when it was picked by keyboard | lines_slot | keep | Lines page, Circle/Escape clears the picked place | 0 → 0 |
| Up/Down arrow in the player list | button | Moves focus to the previous/next enabled player row | — | keep | Lines player list, D-pad/arrow moves | 0 → 0 |
| Side heading | text | "Who plays {s.picked_words}?" when a place is picked, else "Players"; title is the same text | — | keep | Lines side column heading | 0 → 0 |
| Dressed count (when no place is picked) | text | Faint "{s.dressed} dressed" | — | keep | Lines side column Dressed count | 0 → 0 |
| Side hint (when no place is picked) | text | Small faint note "Click a place first, then the player for it." | — | drop | — | — |
| Player list (on any page except the letters page) | list | Scroll list of player row buttons: name, faint "{position} · catches/shoots {hand} · {overall ?? 'no rating'}", letter badge when p.letter, places as "{unit title} · {slot label}" or "Scratched" (nothing when dressed with no place); classes scratch, off (when a place is picked and not p.fits) and here; disabled until a place is picked or when not p.fits; title p.why or p.all or "Scratched"; click sets the picked place to that player | lines_set | keep | Lines side column player list | 0 → 0 |
| Letters list (when s.page === 'letters') | list | Scroll list of letter rows: player name and faint details, faint "Changed" when p.letter_changed else "Scratched" when not dressed, and the letter choice; row classes scratch and changed | lines_letter | keep | Lines full-width Letters list | 0 → 0 |
| Letter choice per player (letters page) | field | Segmented with fixed options C, A, None; value is p.letter; picking calls lines_letter for p.id | lines_letter | keep | Lines Letters C / A / None segmented row | 0 → 0 |
| Apply button (footer, primary) | button | "Apply", disabled when not s.can_apply or s.busy | lines_apply | keep | Lines pinned footer Apply (white) | 0 → 0 |
| Enter key Apply | button | Applies when s.can_apply and not s.busy (enter action, label "Apply") | lines_apply | keep | Lines pinned footer Enter action | 0 → 0 |
| Take back my lines button (footer) | button | "Take back my lines", title "Drop your changes and put back the lines the roster had", disabled when not s.can_undo or s.busy | lines_undo | more | Lines > Tools > Take back my lines | 0 → 1 |
| Footer note | text | Small faint line: "This team plays your lines. Save the roster to keep them." when s.mine and not s.touched, else "Changes wait here until you press Apply." | — | drop | — | — |
| Fill from Daily Faceoff button (footer, when s.can_fill) | button | "Fill from Daily Faceoff", title "Looks up this team's announced lines at dailyfaceoff.com and asks before it changes anything", disabled while s.busy | lines_fill | more | Lines > Tools > Fill from Daily Faceoff | 0 → 1 |
| Page deal button (footer, when s.shown and s.deal) | button | Label s.deal from Python, e.g. "Deal all lines again" on the even page, "Deal the power play again", "Deal the penalty kill again", "Deal 4 on 4 again", "Deal 3 on 3 again", "Deal the extra attackers again"; title "Deal every place of this team again by the players' ratings" on even else "Deal the places of this page again by the players' ratings"; disabled while s.busy | lines_deal | more | Lines > Tools > Deal all lines again | 0 → 1 |

## Page: Strategy

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Why card (when s.why is set, e.g. "Pick a team in the list first." or no roster) | text | Centred "why" card with the team chip when s.team and the s.why message | — | quiet | — | — |
| Team chip in the header | text | Small team Code (logo/code) from s.team | — | keep | Page bar L2 Team dropdown panel header | 0 → 1 |
| Header title | text | s.title, template "{team}: strategies" | — | keep | Strategy page heading | 0 → 0 |
| Not applied pill (when s.touched) | text | Pill in the header aside: "Not applied" | — | quiet | — | — |
| Page note | text | Small note s.note: "The strategies this team takes into every game. Change any of them, then Apply." | — | keep | Strategy page note | 0 → 0 |
| Problems block (when s.problems has entries) | warning | Bad note with one line per problem, template "{label} ({title}) holds {value}, but the game's values go from 0 to {high}.", plus faint "Pick a value in the red row, then Apply." | — | quiet | — | — |
| Section title (one per section in s.sections, e.g. "Team strategies", "Forecheck", "Neutral Zone" and the other core sections) | text | Subhead sec.title from Python's strategy layout | — | keep | Strategy filled section block heading | 0 → 0 |
| Strategy row label (one per row in a section) | text | r.label; shown dotted with title r.likely when not proven (likely text explains why) or title "Changed, not applied" when r.changed; row classes changed, hidden, bad | — | keep | Strategy row label | 0 → 0 |
| Hidden value tag (when r.hidden) | text | Faint tag "Not in the game's menu" beside the label; hidden rows are shown only when s.show_hidden is on | — | quiet | — | — |
| Choice: the one before (r.kind === 'choice') | button | Left arrow button, title "The one before", aria-label "{r.label}: the one before", disabled when the value is odd (null or above r.top) or is 0 or less; picks value - 1 | strategy_set | keep | Strategy row dark arrow box left / left direction | 0 → 0 |
| Choice select (r.kind === 'choice') | field | Select over r.options from game data (values 0..r.top, labels from Python), title r.label; when the value is odd an extra disabled option "Units differ" (value null) or "{value}: not a game value" is appended; control title "The units hold: {r.mixed}. A pick sets all of them." when value is null; picking sends r.field and the value for the team | strategy_set | keep | Strategy row dark choice box | 0 → 0 |
| Choice: the one after (r.kind === 'choice') | button | Right arrow button, title "The one after", aria-label "{r.label}: the one after", disabled when the value is odd or at or above r.top; picks value + 1 | strategy_set | keep | Strategy row dark arrow box right / right direction | 0 → 0 |
| Slider (r.kind is not 'choice') | field | Range slider min 0, max r.top, step 1, aria-label r.label; aria-valuetext "{value}, 0 is {left}, {top} is {right}" or "Units differ: {r.mixed}" when mixed; track fill from the value (0% when mixed); control title "The units hold: {r.mixed}. Moving it sets all of them." when mixed; moving sends r.field and the value for the team, a click on a mixed slider picks too | strategy_set | keep | Strategy dark slider row (left/right changes) | 0 → 0 |
| Slider end words | text | The two tendency words r.left and r.right under the slider ends, each with a title of its own text | — | keep | Strategy slider end words | 0 → 0 |
| Slider value readout | text | Bold value at the end of the row: the number, or "differ" when the value is null; title "{value} is not a game value: pick one from 0 to {r.top}" when r.bad | — | keep | Strategy slider value readout | 0 → 0 |
| Left-out note | text | Small faint note s.left_out: "Penalty kill and power play strategies can't be edited yet and keep the values they have. A dotted name is likely right but not proven; point at it to read why." | — | keep | Strategy hidden-value note when on | 0 → 0 |
| Apply button (footer, primary) | button | "Apply", disabled when not s.can_apply or s.busy | strategy_apply | keep | Strategy pinned footer Apply (white) | 0 → 0 |
| Enter key Apply | button | Applies when s.can_apply and not s.busy (enter action, label "Apply") | strategy_apply | keep | Strategy pinned footer Enter action | 0 → 0 |
| Take back my strategies button (footer) | button | "Take back my strategies", title "Drop your changes and put back the strategies the roster had", disabled when not s.can_undo or s.busy | strategy_undo | more | Strategy > Tools > Take back my strategies | 0 → 1 |
| Footer note | text | Small faint line: "This team plays your strategies. Save the roster to keep them." when s.mine and not s.touched, else "Changes wait here until you press Apply." | — | drop | — | — |
| Show hidden values checkbox (footer, when s.hidden_count > 0) | switch | Checkbox label "Show the {s.hidden_count} hidden values", title "Values the game keeps but its strategy menu does not show", on when s.show_hidden | strategy_hidden | more | Strategy > Tools > Show hidden values switch | 0 → 1 |

## Page: Mods

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Help bar tip | text | Mods changes the game files in your game folder. Pick a .cimspkg mod package from your PC, scan it, tick what you want and check your game. | — | more | Bottom bar tip | 0 → 0 |
| Card 1 heading | text | 1 Mod package | — | keep | Mods page (second look) | 0 → 0 |
| Package file field | field | Label "Package file"; picked path, or "No mod package picked yet." when none | — | keep | Mods page (second look) | 0 → 0 |
| Choose mod package… | button | Primary button, title "Pick the .cimspkg file you downloaded from your own files"; disabled when cannot pick. Opens the typed-path row after a pick | mods_pick | keep | Mods page (second look) | 0 → 0 |
| Typed path field | field | Shown only after Choose mod package returns a file type, until Close; placeholder and aria-label "Full path to the .cimspkg file" | — | more | Mods page (second look) | 0 → 0 |
| Use this package | button | Shown with typed path field; disabled when cannot pick or path empty; Enter in field also submits | mods_import | more | Mods page (second look) | 0 → 0 |
| Close | button | Shown with typed path field; clears the typed path and hides the row | — | more | Mods page (second look) | 0 → 0 |
| Package facts list | list | Shown when a package is picked: Name, Version, Files, Size; Needs shown only when required | — | keep | Mods page (second look) | 0 → 0 |
| Package problem | warning | Alert with the package error, shown only when picked package has a problem | — | quiet | — | — |
| Package item head | text | Package item name (or "Mod package"), version tag when present, status tag showing status code | — | keep | Mods page (second look) | 0 → 0 |
| Scan intro note | text | Shown when scan not ready: "Scan the package to see what is in it and choose what to install. It takes X, only the first time. It changes nothing." | — | drop | — | — |
| No-scan note | text | Shown when scan not ready: "Without a scan, everything in the package is installed, rosters and ratings too." | — | drop | — | — |
| Scan package | button | Primary; label "Scanning…" while scanning; disabled when cannot scan; title "Compares the package with your original game files and lists what it changes, by type" | mods_scan | keep | Mods page (second look) | 0 → 0 |
| Scanning Cancel | button | Shown only while scanning; disabled when cannot cancel | mods_cancel | quiet | — | — |
| Contents heading | text | Shown when scan ready: "Installed from this package" if installed, else "Install from this package" | — | keep | Mods page (second look) | 0 → 0 |
| Content type checkboxes | switch | Shown when scan ready: one checkbox per recognised content type with its label and count text; disabled when busy, installed or locked; title gives lock reason | mods_choose | keep | Mods page (second look) | 0 → 0 |
| Locked type note | text | Shown under a locked content type: "Cannot be left out: X." | — | more | Mods page (second look) | 0 → 0 |
| Even out player portraits | switch | Checkbox shown when scan ready, not installed, and portraits type is ticked; title "Shrinks oversized portraits so the top of the head sits lower. Portraits cut off at the top stay as they are." | mods_even_portraits | more | Mods page (second look) | 0 → 0 |
| Nothing recognised note | text | Shown when scan ready with no content types: "Nothing in this package was recognised, so it can only be installed whole." | — | quiet | — | — |
| Unticked note | text | Shown when scan ready: "What you leave unticked stays as in the original game. To change it later, revert and install again." | — | more | Mods page (second look) | 0 → 0 |
| Scan again | button | Small link button, shown when scan allowed or scanning; label "Scanning…" while scanning; title "Reads the package again and forgets the remembered list" | mods_scan | more | Mods page (second look) | 0 → 0 |
| Card 2 heading | text | 2 Game | — | keep | Mods page (second look) | 0 → 0 |
| Game folder field | field | Label "Game folder"; game root path, or "No game folder found." when unset | — | keep | Mods page (second look) | 0 → 0 |
| Game tags | list | Region tag if known; version tag if known; tag "game-UPDATE" or fallback, else "no game-UPDATE"; "checked" tag shown when check confirmed | — | keep | Mods page (second look) | 0 → 0 |
| Shared folder note | text | Shown when game folder is shared: "Shared game folder used by X and Y." | — | more | Mods page (second look) | 0 → 0 |
| Game warnings | warning | One note per game warning from the backend, when present | — | quiet | — | — |
| Game problem | warning | Alert with the game folder problem, when present | — | quiet | — | — |
| Notes | text | One note per backend note, when present | — | more | Mods page (second look) | 0 → 0 |
| Check game / Game checked | button | Shown when check confirmed or checking allowed; label "Game checked" after confirmation else "Check game"; primary unless confirmed or game problem, then ghost; disabled while busy or cannot check; titles differ for checked vs check | mods_check | keep | Mods page (second look) | 0 → 0 |
| PutBack card heading | text | Your edits came off. Card shows only when putback slice has items, i.e. after an install or Revert on Mods took Overtime's own edits off, until answered | — | keep | Mods page (second look) | 0 → 0 |
| PutBack lead | text | "Overtime took these edits of yours out of the game files so that the originals fit." plus " Put them back on top of the files that are there now?" when any can be put back | — | keep | Mods page (second look) | 0 → 0 |
| PutBack item checkboxes | switch | One checkbox per edited item of the player's, ticked by default; unticking leaves it off; disabled while busy | — | keep | Mods page (second look) | 0 → 0 |
| PutBack cannot item | text | Shown instead of checkbox for an item that cannot be put back: item label in bold and the reason note | — | quiet | — | — |
| PutBack item problem | warning | Alert "Not put back: X" shown for an item with a problem | — | quiet | — | — |
| PutBack note | text | Shown when any item can be put back: "If the installed package changed the same thing, yours replaces the package's. " (only if package) plus "What you leave unticked stays off." | — | more | Mods page (second look) | 0 → 0 |
| Put back | button | Primary; shown only when something can be put back; disabled while busy or nothing ticked; title "Makes each ticked edit again, with a backup. The game must be closed. Undo is on Suite, Mods & restore." | putback_apply | keep | Mods page (second look) | 0 → 0 |
| PutBack Cancel | button | Shown only while putback is running | putback_cancel | quiet | — | — |
| Leave them off / OK | button | Shown when not running; label "Leave them off" if anything can be put back else "OK"; disabled while busy; title "Closes this note. Overtime will not ask again." | putback_drop | more | Mods page (second look) | 0 → 0 |
| Card 3 heading | text | 3 Changes | — | keep | Mods page (second look) | 0 → 0 |
| Status line | text | Status message by state: stock "Your game matches the stock version this mod needs. Ready to install."; installed "Installed by Overtime. Suite synced to the current game files."; partial "A previous install did not finish. Revert it first."; conflict "Some game files are not the originals this mod needs; they are listed below. " plus hint; blocked "This mod cannot be installed on this game folder right now."; outdated "A different version of this mod was installed by Overtime. Revert it first."; no-package "Choose a .cimspkg mod package from your PC."; unknown "Press Check game to see whether this mod can be installed." | — | keep | Mods page (second look) | 0 → 0 |
| Synced note | text | Shown when check confirmed: "Suite synced to the current game files." | — | quiet | — | — |
| Progress bar | text | Shown while busy: indeterminate bar labelled "Mods step running" | — | quiet | — | — |
| Own edits note | text | Shown when Overtime has own edits: "Overtime takes its own edits off first: X." | — | drop | — | — |
| Change facts list | list | Files: count (in game, in game-UPDATE); Actions: patch count, add count; Growth: space needed on game drive; Backup: space needed on backup drive | — | keep | Mods page (second look) | 0 → 0 |
| Disk space block | text | About X on game drive and Y on backup drive; Free space: X GB on game drive and Y GB on backup drive; when same drive: "Both are on the same drive: about X is needed in all." | — | more | Mods page (second look) | 0 → 0 |
| File problems list | warning | Up to 15 conflict rows, each path in bold and its state | — | quiet | — | — |
| Backup problem | warning | Alert with backup drive or backup problem, when present | — | quiet | — | — |
| Last backup note | text | Shown when backup exists: "Last backup: path (when · status)" with parts shown when present | — | more | Mods page (second look) | 0 → 0 |
| Install mod / Install ticked | button | Primary; label "Install ticked" when scan ready and not all types ticked, else "Install mod"; disabled when cannot apply; title "Backs up the original game bytes first, then installs this mod" | mods_apply | keep | Mods page (second look) | 0 → 0 |
| Revert to stock | button | Gold-line; shown when revert allowed or a backup exists or has status; disabled when cannot revert; title "Puts the stock game files back from Overtime's backup" | mods_revert | keep | Mods page (second look) | 0 → 0 |
| Changes Cancel | button | Disabled when cannot cancel | mods_cancel | quiet | — | — |
| Open backup folder | button | Small link button; shown when a backup folder exists | mods_open_backup | more | Mods page (second look) | 0 → 0 |

## Page: Suite - Game

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Sub-navigation page buttons (all Suite pages) | button | Pages from `pages[]` (Game, Settings, Textures, Jerseys, Center Ice, Scorebug, Teams & DB, Tuner, Mods & restore, Package); active page marked `aria-current=page` | suite_page | keep | Same page (second look) | 0 → 0 |
| Busy status strip (condition u.busy) | text | ProgressBar with `u.run` or "Suite step running", label "Working…" or `u.run` | — | quiet | — | — |
| Cancel (condition u.busy, strip) | button | "Cancel" | suite_cancel | keep | Same page (second look) | 0 → 0 |
| Suite status message (condition u.message) | text | `u.message` (e.g. "Suite synced to the current game files.") | — | keep | Same page (second look) | 0 → 0 |
| Write problem in strip (condition on write pages and game.write_problem) | warning | `game.write_problem` | — | quiet | — | — |
| Game warnings in strip (condition game.warnings) | warning | Each warning line from `game.warnings` | — | quiet | — | — |
| Card 1 heading | text | "Game folder" | — | keep | Same page (second look) | 0 → 0 |
| Game folder path | field | PathText `game.root`; unset "No game folder was found. Set the game on Setup first." | — | keep | Same page (second look) | 0 → 0 |
| Region tag (condition g.region) | text | Tag `game.region` | — | keep | Same page (second look) | 0 → 0 |
| Version tag (condition g.version) | text | Tag `game.version` | — | keep | Same page (second look) | 0 → 0 |
| Update tag | text | "update {g.update}" or "no game-UPDATE" | — | keep | Same page (second look) | 0 → 0 |
| Patch layer tag | text | "Patch layer" or "no Patch layer" | — | keep | Same page (second look) | 0 → 0 |
| Writable tag | text | "Writes available" or "Read only" | — | keep | Same page (second look) | 0 → 0 |
| Mod package installed tag (condition mods_installed) | text | "Mod package installed" | — | keep | Same page (second look) | 0 → 0 |
| Suite synced tag (condition message synced) | text | "Suite synced" | — | keep | Same page (second look) | 0 → 0 |
| Mods note (condition mods_installed or mods_note) | text | `game.mods_note` or "A mod package is installed by the Mods tab. Suite changes are layered on top of it and stay synced to the game files." | — | keep | Same page (second look) | 0 → 0 |
| Synced note (condition synced) | text | "Suite synced to the current game files." | — | keep | Same page (second look) | 0 → 0 |
| Write problem (condition game.write_problem) | warning | `game.write_problem` | — | quiet | — | — |
| Read-only reason (condition read_only_reason and differs from write_problem) | warning | `game.read_only_reason` | — | quiet | — | — |
| Used by (condition shared_with non-empty) | text | "Used by: {game.shared_with joined}" | — | quiet | — | — |
| Game warnings (condition game.warnings) | warning | Each warning from `game.warnings` | — | quiet | — | — |
| Backups note | text | "Overtime keeps its own backups of everything it changes." | — | drop | — | — |
| Go to Setup | button | "Go to Setup" (navigates to Setup) | — | more | Same page (second look) | 0 → 0 |
| Check game / Game checked | button | "Check game"; becomes "Game checked" (ghost, disabled) once checked; title "Reads the game folder again." / "The game folder is already checked…" | suite_refresh | auto | — | — |
| Card 2 heading | text | "Backups" | — | keep | Same page (second look) | 0 → 0 |
| Backups folder path | field | PathText `u.backups_dir`; unset "No backups yet." | — | keep | Same page (second look) | 0 → 0 |
| Undo count | text | "{u.undo_count} change(s) can be undone" | — | keep | Same page (second look) | 0 → 0 |
| Open backup folder | button | "Open backup folder" | suite_open_folder | more | Same page (second look) | 0 → 0 |
| Card 3 heading | text | "Not in this version" | — | keep | Same page (second look) | 0 → 0 |
| Not-in-this-version notes (condition u.notes) | list | Each note from `u.notes` | — | keep | Same page (second look) | 0 → 0 |
| Card 4 heading | text | "US 1.60 update" | — | keep | Same page (second look) | 0 → 0 |
| Update installed status (condition updInstalled) | text | "US 1.60 already installed in game-UPDATE." | — | keep | Same page (second look) | 0 → 0 |
| Update installed tags (condition updInstalled) | text | "US 1.60 installed"; "game-UPDATE {g.update}"; "installed by Overtime"; "backup kept" | — | keep | Same page (second look) | 0 → 0 |
| Update ready note (condition updInstalled) | text | "US 01.00 base plus the US 1.60 update is ready. There is nothing to install." | — | keep | Same page (second look) | 0 → 0 |
| Previous backup note (condition upd.backup) | text | "Previous game-UPDATE backup: {upd.backup}" | — | keep | Same page (second look) | 0 → 0 |
| Update problem (condition upd.problem) | warning | `upd.problem` | — | quiet | — | — |
| Update status message (condition upd.message and not problem) | text | `upd.message` | — | keep | Same page (second look) | 0 → 0 |
| Update intro note (condition not installed) | text | "Install the US 1.60 update from your own fake-signed US 1.60 PKG or an extracted game-UPDATE folder. Overtime never edits game/ and never downloads the update." | — | keep | Same page (second look) | 0 → 0 |
| Update source path (condition not installed) | field | PathText `src.path`; unset "No US 1.60 update package or game-UPDATE folder was found. Choose the fake-signed US 1.60 PKG or the extracted game-UPDATE folder." | — | keep | Same page (second look) | 0 → 0 |
| Updates folder note (condition not installed and !src.exists) | text | "Overtime also looks in its updates folder." | — | keep | Same page (second look) | 0 → 0 |
| Update source tags (condition not installed and src.exists) | text | "game-UPDATE folder" or "US 1.60 PKG"; "installed by Overtime"; "checked" | — | keep | Same page (second look) | 0 → 0 |
| Choose PKG… | button | "Choose PKG…" (condition not installed; disabled when cannot pick/busy) | suite_update_pick | keep | Same page (second look) | 0 → 0 |
| Choose game-UPDATE folder… | button | "Choose game-UPDATE folder…" (condition not installed) | suite_update_pick | keep | Same page (second look) | 0 → 0 |
| Typed update path (condition pickKind after choose) | field | Placeholder "Full path to the US 1.60 .pkg" or "Full path to the extracted game-UPDATE folder" | suite_update_pick | more | Same page (second look) | 0 → 0 |
| Use this path | button | "Use this path" | suite_update_pick | keep | Same page (second look) | 0 → 0 |
| Close | button | "Close" (typed path row) | — | more | Same page (second look) | 0 → 0 |
| Package info note (condition upd.info.app_ver) | text | "Package: {title_id} · {kind} · {app_ver}" | — | keep | Same page (second look) | 0 → 0 |
| Verify note (condition upd.verify.ok and checked > 0) | text | "{checked} file(s) checked against stock US 1.60." | — | keep | Same page (second look) | 0 → 0 |
| Update problem (not-installed branch) | warning | `upd.problem` | — | quiet | — | — |
| Update message (not-installed branch) | text | `upd.message` | — | keep | Same page (second look) | 0 → 0 |
| Roll back update (installed branch) | button | "Roll back update"; condition canRollback; title "Puts the previous game-UPDATE folder back, or removes the one Overtime installed" | suite_update_rollback | keep | Same page (second look) | 0 → 0 |
| Check update (not-installed branch) | button | "Check update"; title "Checks the package info or the extracted folder without changing the game" | suite_update_check | more | Same page (second look) | 0 → 0 |
| Install update (not-installed branch) | button | "Install update" (primary); title "Extracts to a temporary folder, verifies every stock hash, then swaps game-UPDATE into place. The game must be closed and about 6 GB free." | suite_update_apply | keep | Same page (second look) | 0 → 0 |
| Roll back update (not-installed branch) | button | "Roll back update" (condition canRollback) | suite_update_rollback | keep | Same page (second look) | 0 → 0 |
| Card 5 heading | text | "About the Suite" | — | keep | Same page (second look) | 0 → 0 |
| Suite credit | text | `u.credit` | — | keep | Same page (second look) | 0 → 0 |
| Suite reassurance note | text | "Your game stays as you installed it until you apply a change here." | — | drop | — | — |
| Open Setup | button | "Open Setup" (navigates to Setup) | — | more | Same page (second look) | 0 → 0 |

## Page: Suite - Settings

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Card 1 heading | text | "Tools & folders" | — | keep | Same page (second look) | 0 → 0 |
| Oodle field label | text | "Oodle library (optional)" | — | keep | Same page (second look) | 0 → 0 |
| Oodle path | field | PathText `settings.oodle`; unset "Not set — Oodle-compressed game data cannot be read." | — | keep | Same page (second look) | 0 → 0 |
| Oodle Choose… | button | "Choose…" | suite_pick_setting | keep | Same page (second look) | 0 → 0 |
| Oodle Clear | button | "Clear" | suite_setting | more | Same page (second look) | 0 → 0 |
| Oodle typed path (condition typing) | field | Placeholder "Full path to oo2core_9_win64.dll" | — | more | Same page (second look) | 0 → 0 |
| Oodle Use this path | button | "Use this path" | suite_setting | keep | Same page (second look) | 0 → 0 |
| Oodle typed Close | button | "Close" | — | more | Same page (second look) | 0 → 0 |
| Oodle problem (condition settings.oodle_problem) | warning | `settings.oodle_problem` (Why) | — | quiet | — | — |
| Oodle note | text | "Overtime never searches your drives for this file. It is your own copy of oo2core_9_win64.dll." | — | keep | Same page (second look) | 0 → 0 |
| Style movie folder field label | text | "Style movie folder (optional override)" | — | keep | Same page (second look) | 0 → 0 |
| Style movie folder path | field | PathText `settings.style_dir`; unset "Automatic: Overtime uses its bundled ESPN+/Prime style movies." | — | keep | Same page (second look) | 0 → 0 |
| Style folder Choose… | button | "Choose…" | suite_pick_setting | keep | Same page (second look) | 0 → 0 |
| Style folder Clear | button | "Clear" | suite_setting | more | Same page (second look) | 0 → 0 |
| Style folder typed path (condition typing) | field | Placeholder "Full path to the folder" | — | more | Same page (second look) | 0 → 0 |
| Style folder Use this path | button | "Use this path" | suite_setting | keep | Same page (second look) | 0 → 0 |
| Style folder typed Close | button | "Close" | — | more | Same page (second look) | 0 → 0 |
| Style folder note | text | "Optional override: only set this folder if you want a different style movie. Overtime uses its bundled ESPN+ and NHL on Prime Video style movies by default; a folder or the game's own scoreclock movie can override them. Nothing is downloaded." | — | keep | Same page (second look) | 0 → 0 |
| Suite folders note | text | "Overtime's Suite folder keeps scorebug settings, style movies and your mod list; backups are in the Suite backups folder and caches in the Suite cache folder." | — | keep | Same page (second look) | 0 → 0 |
| Open Suite folder | button | "Open Suite folder" | suite_open_folder | more | Same page (second look) | 0 → 0 |
| Card 2 heading | text | "About" | — | keep | Same page (second look) | 0 → 0 |
| About credit | text | `u.credit` | — | keep | Same page (second look) | 0 → 0 |
| Choose the game and build on Setup | button | "Choose the game and build on Setup" (navigates to Setup) | — | more | Same page (second look) | 0 → 0 |

## Page: Suite - Textures

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Card 1 heading | text | "Textures" | — | keep | Same page (second look) | 0 → 0 |
| Scan again (condition scan.state is ready, card aside) | button | "Scan again"; title "Reads the list of textures from the game again." | suite_tex_list | more | Same page (second look) | 0 → 0 |
| Scan note block heading | text | Scan state note when Oodle files were skipped (condition scan.skipped.oodle > 0); shows `scan.note` | — | quiet | — | — |
| Open Suite settings (condition Oodle skipped) | button | "Open Suite settings" | suite_page | more | Same page (second look) | 0 → 0 |
| Idle intro text (condition scan.state idle) | text | "Overtime reads the list of pictures in your game once. Then you can browse them by type and team." | — | keep | Same page (second look) | 0 → 0 |
| Scan the game's textures (condition scan.state idle) | button | "Scan the game's textures" (primary) | suite_tex_list | keep | Same page (second look) | 0 → 0 |
| Idle note (condition scan.state idle) | text | "Nothing in the game is changed." | — | keep | Same page (second look) | 0 → 0 |
| Scanning status (condition scan.state scanning) | text | "Reading the game's textures…" with ProgressBar (determinate when total known) | — | keep | Same page (second look) | 0 → 0 |
| Scanning note (condition scan.state scanning) | text | "This can take a while the first time." | — | keep | Same page (second look) | 0 → 0 |
| Scan error (condition scan.state error) | warning | `scan.error` or "The texture scan failed." | — | quiet | — | — |
| Try scanning again (condition scan.state error) | button | "Try scanning again" | suite_tex_list | keep | Same page (second look) | 0 → 0 |
| Texture search field | field | Placeholder "Search in {where}" or "Search all textures"; aria-label "Search textures (words, part*, kind:texturearray)" | suite_tex_browse | keep | Same page (second look) | 0 → 0 |
| Show technical maps | switch | "Show technical maps"; tooltip "Also list the helper pictures the game uses for shine and shape (normal, coeff, mask, roughness)." | suite_tex_browse | more | Same page (second look) | 0 → 0 |
| Breadcrumb: All textures | button | "All textures" | suite_tex_browse | more | Same page (second look) | 0 → 0 |
| Breadcrumb: category (condition filt.cat) | button | `{catName}` | suite_tex_browse | more | Same page (second look) | 0 → 0 |
| Breadcrumb: group (condition filt.group) | text | `{groupName}` (current, non-clickable) | — | keep | Same page (second look) | 0 → 0 |
| Breadcrumb: team (condition teamName) | text | `{teamName}` | — | keep | Same page (second look) | 0 → 0 |
| Result count status | text | "Loading…" while fresh data absent; otherwise "{total} texture(s)" or blank while tiles shown | — | keep | Same page (second look) | 0 → 0 |
| Team list label | text | "Team" | — | keep | Same page (second look) | 0 → 0 |
| All teams | button | "All teams" | suite_tex_browse | more | Same page (second look) | 0 → 0 |
| Team buttons (list) | list | One per facet team: label and count; selected marked | suite_tex_browse | keep | Same page (second look) | 0 → 0 |
| Other leagues label | text | "Other leagues" (condition first non-NHL id after NHL ids) | — | keep | Same page (second look) | 0 → 0 |
| Utah/Arizona note (condition team UTA or arizona) | text | "These are the game's Arizona pictures: the Utah update covers many of them with Mammoth ones while you play, but not the ones you replace here." | — | keep | Same page (second look) | 0 → 0 |
| Team suggestions group (condition searching and res.suggest non-empty) | list | "Team:" + button per suggested team with title "Everything of {label} that matches \"{text}\"" | suite_tex_browse | keep | Same page (second look) | 0 → 0 |
| Narrow-down chips (condition chips present) | list | "All" (when in a category) + group or category chip buttons with labels and counts | suite_tex_browse | more | Same page (second look) | 0 → 0 |
| List failed empty state (condition failed) | text | "The list could not be read." | — | quiet | — | — |
| Try again (condition failed) | button | "Try again" | suite_tex_browse | keep | Same page (second look) | 0 → 0 |
| Category tiles (condition tiles and fresh) | list | Tile per category: preview pictures, label, count; click opens category | suite_tex_browse | keep | Same page (second look) | 0 → 0 |
| Texture pictures grid | list | Picture tile per row: thumbnail (or "no picture" / size and format fallback), `label` or file leaf, file leaf; title is `row.slot`; selected state | suite_tex_pick | keep | Same page (second look) | 0 → 0 |
| Empty result (condition fresh and no tiles/rows) | text | `Nothing matches "{text}" in {where}.` or "Nothing here." | — | quiet | — | — |
| Search everything / Show everything (condition empty and team or cat set) | button | "Search everything" when searching else "Show everything" | suite_tex_browse | more | Same page (second look) | 0 → 0 |
| Show more (condition rows < total) | button | "Loading…" or "Show {n} more" | suite_tex_browse | more | Same page (second look) | 0 → 0 |
| Shown count note | text | "{rows} of {total} shown" | — | keep | Same page (second look) | 0 → 0 |
| Card 2 heading | text | "Selected texture" | — | keep | Same page (second look) | 0 → 0 |
| No selection empty (condition !picked) | text | "Pick a picture on the left." | — | keep | Same page (second look) | 0 → 0 |
| Selected slot path | field | PathText `picked.slot`; unset "No texture slot." | — | keep | Same page (second look) | 0 → 0 |
| Texture info tags | text | "{w}×{h}", `{fmt}`, "{mips} mip(s)", "{slices} slice(s)", formatted bytes | — | keep | Same page (second look) | 0 → 0 |
| Preview loading (condition picked.loading) | text | ProgressBar label "Making the texture preview"; "Making the preview…" | — | quiet | — | — |
| Preview hint (condition preview.hint) | text | `picked.preview.hint` | — | keep | Same page (second look) | 0 → 0 |
| Preview image (condition preview.src or url) | text | Image with alt "Texture preview" | — | keep | Same page (second look) | 0 → 0 |
| Preview note (condition preview.note) | text | `picked.preview.note` | — | keep | Same page (second look) | 0 → 0 |
| Selected texture problem (condition picked.problem) | warning | `picked.problem` (Why) | — | quiet | — | — |
| Layer field (condition picked.slices > 1) | field | Label "Layer"; Select options "Whole texture (layer 0)" and "Layer {i}" | suite_tex_layer | keep | Same page (second look) | 0 → 0 |
| Design it yourself | button | "Design it yourself": a folder with this picture opens, to paint on | suite_tex_design | keep | New: same page (0.2.0) | new |
| Export PNG… | button | "Export PNG…" | suite_tex_export | keep | Same page (second look) | 0 → 0 |
| Export folder typed field (condition exportTyping) | field | Placeholder "Full path to an existing folder" | — | more | Same page (second look) | 0 → 0 |
| Export to this folder | button | "Export to this folder" | suite_tex_export | keep | Same page (second look) | 0 → 0 |
| Export typed Close | button | "Close" | — | more | Same page (second look) | 0 → 0 |
| Exported status (condition u.exported) | text | "Saved {u.exported}" | — | keep | Same page (second look) | 0 → 0 |
| Card 3 heading | text | "Replacement" | — | keep | Same page (second look) | 0 → 0 |
| Replacement picture field | field | Label "Replacement picture"; PathText `replacement.path`; unset "No replacement picked." | — | keep | Same page (second look) | 0 → 0 |
| Choose replacement… | button | "Choose replacement…" | suite_tex_replace_pick | keep | Same page (second look) | 0 → 0 |
| Replacement Clear | button | "Clear" | suite_tex_clear | more | Same page (second look) | 0 → 0 |
| Replacement typed field (condition replTyping) | field | Placeholder "Full path to a PNG, DDS, BMP or TGA picture" | — | more | Same page (second look) | 0 → 0 |
| Use this picture | button | "Use this picture" | suite_tex_replace_path | keep | Same page (second look) | 0 → 0 |
| Replacement typed Close | button | "Close" | — | more | Same page (second look) | 0 → 0 |
| Replacement problem (condition replacement.problem) | warning | `replacement.problem` (Why) | — | quiet | — | — |
| Replacement warning (condition replacement.warning) | text | `replacement.warning` | — | quiet | — | — |
| Mod name field | field | Label "Mod name"; TextField placeholder "Texture replacements"; aria-label "Texture mod name (defaults to Texture replacements)" | suite_setting | keep | Same page (second look) | 0 → 0 |
| Add to mod list | button | "Add to mod list" (primary); disabled when no replacement or busy | suite_tex_add_mod | keep | Same page (second look) | 0 → 0 |
| Apply note | text | "Nothing is written to the game. Apply the mod list on Mods & restore." | — | keep | Same page (second look) | 0 → 0 |
| Formats note | text | "PNG, DDS, BMP and TGA pictures work. JPEG is not supported yet." | — | keep | Same page (second look) | 0 → 0 |

## Page: Suite - Jerseys

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Idle intro (condition state idle) | text | "Overtime reads the list of jerseys in your game. Then you can see every team's jerseys, change their pictures, and add jerseys to your roster." or "No game folder was found. Set the game on Setup first." | — | keep | Same page (second look) | 0 → 0 |
| Read the game's jerseys (condition state idle and game) | button | "Read the game's jerseys" (primary) | suite_jerseys_read | keep | Same page (second look) | 0 → 0 |
| Idle note (condition idle and game) | text | "The first time can take about a minute. Nothing in the game is changed." | — | keep | Same page (second look) | 0 → 0 |
| Go to Setup (condition idle and no game) | button | "Go to Setup" | — | more | Same page (second look) | 0 → 0 |
| Reading status (condition state reading) | text | "Reading the game's jerseys…" with ProgressBar | — | keep | Same page (second look) | 0 → 0 |
| Reading note | text | "This can take about a minute the first time." | — | keep | Same page (second look) | 0 → 0 |
| Read error (condition state error) | warning | `u.error` or "The jerseys could not be read." | — | quiet | — | — |
| Try again (condition error) | button | "Try again" | suite_jerseys_read | keep | Same page (second look) | 0 → 0 |
| Open Suite settings (condition error) | button | "Open Suite settings" | suite_page | more | Same page (second look) | 0 → 0 |
| Card heading Teams | text | "Teams" | — | keep | Same page (second look) | 0 → 0 |
| Search teams field | field | Placeholder "Search teams"; aria-label "Search teams" | — | keep | Same page (second look) | 0 → 0 |
| League filter select | field | "All leagues" or league names with "(N new)" | — | keep | Same page (second look) | 0 → 0 |
| Unused button | button | "Unused" with `u.unused` count; aria-pressed when active | suite_jerseys_team | keep | Same page (second look) | 0 → 0 |
| Team list | list | Team button per team: name and "{n} new" when new; selected marked | suite_jerseys_team | keep | Same page (second look) | 0 → 0 |
| No team match note | text | "No team has that name." | — | quiet | — | — |
| Read again | button | "Read again"; title "Reads the list of jerseys from the game again." | suite_jerseys_read | more | Same page (second look) | 0 → 0 |
| Jerseys card heading | text | "Unused jerseys" or team name or "Jerseys" | — | keep | Same page (second look) | 0 → 0 |
| Unused intro note (condition team is Unused) | text | "In the game's files, but on no team's list. Pick one, then add it to a team." | — | keep | Same page (second look) | 0 → 0 |
| Jersey group heading | text | Group title from GROUPS (or group name) and "(count)": New: only in the installed game; Added by you; In this roster; In the game; In this roster, but no longer in the game's list; Unused; Other | — | keep | Same page (second look) | 0 → 0 |
| Jersey group notes (condition group note exists) | text | GROUPS notes: "Tick the ones you want in this roster."; "They leave the list with the next jerseys you add."; "In the game's files, but on no team's list."; "Overtime cannot tell which team these belong to, so some of them can be on a team's list already. You can look at them and change their pictures, but not add them to a team." | — | keep | Same page (second look) | 0 → 0 |
| Jersey cards | list | Card per jersey: thumbnail or "no picture", `j.title`, `j.sub`; click picks jersey | suite_jerseys_pick | keep | Same page (second look) | 0 → 0 |
| Jersey Add checkbox (condition j.status is new) | switch | "Add" or "Always added" (fixed home/away); title when fixed "A home or away jersey always comes in: a team must never be without one." | suite_jerseys_tick | keep | Same page (second look) | 0 → 0 |
| Empty groups (condition groups empty) | text | "No unused jersey fits this league and search." or "This team has no jerseys in the list." | — | keep | Same page (second look) | 0 → 0 |
| Large jersey card heading | text | "{team_name}: {title}" or "Jersey" | — | keep | Same page (second look) | 0 → 0 |
| No jersey picked empty | text | "Pick a jersey." | — | keep | Same page (second look) | 0 → 0 |
| 3D jersey view loading (JerseyView) | text | Status "Reading the jersey…" with ProgressBar; label "Reading the jersey" | — | keep | Same page (second look) | 0 → 0 |
| 3D jersey view error (JerseyView) | warning | "The 3D view does not work on this PC."; "The 3D view could not be loaded."; "The 3D view stopped. Close it and open it again."; "This jersey has no 3D view." or server message; flat picture fallback | — | quiet | — | — |
| 3D view Front / Side / Back | button | "Front", "Side", "Back" (disabled until model ready; sets view angle) | — | more | Same page (second look) | 0 → 0 |
| Name and number toggle (condition JerseyView ready and has letters) | switch | "Name and number" (default on) | — | more | Same page (second look) | 0 → 0 |
| 3D view help/missing note | text | "Drag to turn, wheel to zoom."; "The game has no {pants/socks} for this one."; aria-label "3D view of {title}. Drag or use the arrow keys to turn it." | — | keep | Same page (second look) | 0 → 0 |
| Add to a team… | button | "Add to a team…" (primary); disabled without roster/problem or busy; title `picked.why` or "Open a roster on Setup first." | — | keep | Same page (second look) | 0 → 0 |
| Design your own… | button | "Design your own…" beside "Add to a team…": opens the Jersey Studio on the picked jersey | — | keep | New: same page (0.2.0) | new |
| Start or go on | list | Jersey Studio: a name and a first pattern, or one of your designs of this make | studio_load | keep | New: same page (0.2.0) | new |
| Delete a design | button | "Delete", then "Delete for good" | studio_delete | keep | New: same page (0.2.0) | new |
| Layers | list | Stripe, Part, Picture; Up, Down, Remove; Undo, Redo. The design is kept as you go | studio_save | keep | New: same page (0.2.0) | new |
| Picture… | button | "Picture…": a picture of yours on the chest, the shoulders or anywhere | studio_picture | keep | New: same page (0.2.0) | new |
| Layer and colours | field | Place, height in cm, width, edge; colours for home, away and third; name and number colours. A slider goes down and up by drag on its bar, a click left or right of its value, the arrow keys or the controller; one drag is one step of Undo | — | keep | New: same page (0.2.0) | new |
| Pants, socks and helmet | switch | "Paint them too", Pants and Socks colour, "Stripes from the sleeves", "Crest on the helmet"; a part left alone stays the team's | studio_save | keep | New: same page (0.2.0) | new |
| Name lower, Number lower, Digits closer | field | Three sliders under Name and numbers; -6 to 10 cm, 0 to 40% | studio_save | keep | New: same page (0.2.0) | new |
| Not painted | text | A sentence for each thing this jersey has no place or room for | — | keep | New: same page (0.2.0) | new |
| Hard to see | warning | "{Look} and {look} look alike." for the first two looks whose main colours are close (Home and away, Home and third, Away and third) and "The numbers are hard to read on this colour." | — | keep | New: same page (0.2.0) | new |
| Use it… | button | "Use it…" (primary): a draft with the finished pictures opens in Drafts; the game changes only from there | studio_use | keep | New: same page (0.2.0) | new |
| Remove from this team (condition status own) | button | "Remove from this team" | suite_jerseys_remove | keep | Same page (second look) | 0 → 0 |
| Jersey subtitle note (condition picked.sub) | text | `picked.sub` | — | keep | Same page (second look) | 0 → 0 |
| Jersey why note (condition picked.why) | text | `picked.why` | — | quiet | — | — |
| Its pictures card heading | text | "Its pictures" | — | keep | Same page (second look) | 0 → 0 |
| Pictures empty states | text | "Pick a jersey to see its pictures." or "Overtime found no pictures of this jersey in the game." | — | keep | Same page (second look) | 0 → 0 |
| Write problem (condition u.write_problem) | warning | `u.write_problem` | — | quiet | — | — |
| Picture row (main file) | list | Thumbnail or "no picture", `f.label`, `f.size`, "Replaced" tag when changed; title `f.slot` | — | keep | Same page (second look) | 0 → 0 |
| Picture Replace | button | "Replace"; title `f.why` or write_problem or "Put your own picture into the game" | suite_jerseys_replace | keep | Same page (second look) | 0 → 0 |
| Picture Export | button | "Export"; title "Save this picture as a file" | suite_jerseys_export | keep | Same page (second look) | 0 → 0 |
| Picture Restore (condition f.changed) | button | "Restore"; title write_problem or "Put the old picture back" | suite_jerseys_restore | keep | Same page (second look) | 0 → 0 |
| More files fold (condition more than main files) | list | Summary "More files ({n})" with remaining picture rows inside | — | more | Same page (second look) | 0 → 0 |
| Picture note | text | "Every team that wears this jersey shows the picture you put in." | — | keep | Same page (second look) | 0 → 0 |
| Open in Textures | button | "Open in Textures"; title "The Textures page with only this jersey's files"; may also trigger texture scan when needed | suite_page, suite_tex_list | more | Same page (second look) | 0 → 0 |
| No roster bar (condition !u.roster) | text | "No roster is open, so there is nothing to add jerseys to. Pick one in Setup." | — | keep | Same page (second look) | 0 → 0 |
| Go to Setup (no roster bar) | button | "Go to Setup" | — | more | Same page (second look) | 0 → 0 |
| Roster problem (condition u.problem) | warning | `u.problem` | — | quiet | — | — |
| Roster status line | text | "N jersey(s) in the game is/are not in {roster}." or "{roster} has every jersey of the installed game." | — | keep | Same page (second look) | 0 → 0 |
| Roster follow-on note (condition total.new > 0) | text | "None is ticked." or "With either button: {follows}" describing other teams' fixed jerseys, gone jerseys, changed jerseys, gear colours | — | keep | Same page (second look) | 0 → 0 |
| Roster old-jerseys note (condition total.new is 0 and old) | text | "{gone} jersey(s) in this roster is/are not in the game's list any more." or "The game changed {changed} jersey(s) of this roster. Match the game's jerseys puts that right." | — | keep | Same page (second look) | 0 → 0 |
| Roster mods hint note (condition total.new 0 and not old) | text | "New ones come with a mod package that has jerseys: install it on the Mods tab, then press Read again." | — | keep | Same page (second look) | 0 → 0 |
| Match problem note (condition match.problem and total.new 0) | warning | `match.problem` (`cm-bad`, role alert) | — | quiet | — | — |
| Roster save note | text | "Only the open roster changes: Save on the Roster tab keeps it, Undo there takes it back. A Franchise you already started keeps its old list, so start a new one after saving." | — | keep | Same page (second look) | 0 → 0 |
| Add ticked jerseys (N) (condition total.new > 0) | button | "Add ticked jerseys ({u.ticked})" (primary); title "Only the new jerseys of {shown.name}" | suite_jerseys_add | keep | Same page (second look) | 0 → 0 |
| Add all teams' new jerseys (N) (condition total.new > 0) | button | "Add all teams' new jerseys ({total.ticked})"; title "The new jerseys of every team, without the ones you unticked" | suite_jerseys_add | keep | Same page (second look) | 0 → 0 |
| Match the game's jerseys (condition total.new 0 and old) | button | "Match the game's jerseys" (primary); title "Copies the installed game's whole jersey list into the open roster" | suite_jerseys_match | keep | Same page (second look) | 0 → 0 |
| Go to Mods (condition total.new 0 and not old) | button | "Go to Mods" (navigates to Mods) | — | more | Same page (second look) | 0 → 0 |
| Go to Roster | button | "Go to Roster" (navigates to Roster) | — | more | Same page (second look) | 0 → 0 |

## Page: Suite - Center Ice

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Card 1 heading | text | "Center ice" | — | keep | Same page (second look) | 0 → 0 |
| Slot label | text | "Slot" | — | keep | Same page (second look) | 0 → 0 |
| Slot select | field | Options from `u.slots` (slot 0-33 labels) | suite_centerice_slot | keep | Same page (second look) | 0 → 0 |
| Slot label status (condition u.slot_label) | text | `u.slot_label` | — | keep | Same page (second look) | 0 → 0 |
| Link field | field | Label "Link"; placeholder `u.link_placeholder` or "Paste the arena's TheFaceoff.net link"; aria-label "TheFaceoff.net link" | suite_centerice_link | keep | Same page (second look) | 0 → 0 |
| Fetch from TheFaceoff.net | button | "Fetch from TheFaceoff.net" (primary); title "Fetches one picture from TheFaceoff.net into the local cache (personal use only)." | suite_centerice_fetch | keep | Same page (second look) | 0 → 0 |
| From file… | button | "From file…" | suite_centerice_pick | keep | Same page (second look) | 0 → 0 |
| Rebuild result (condition u.can.build) | button | "Rebuild result" | suite_centerice_build | more | Same page (second look) | 0 → 0 |
| Center ice file typed field (condition fileTyping) | field | Placeholder "Full path to a PNG, JPG, JPEG, DDS, TGA or BMP picture"; aria-label "Full path to a center ice picture" | — | more | Same page (second look) | 0 → 0 |
| Use this picture | button | "Use this picture" | suite_centerice_path | keep | Same page (second look) | 0 → 0 |
| Center ice file typed Close | button | "Close" | — | more | Same page (second look) | 0 → 0 |
| Center ice help note | text | "From file accepts PNG, JPG, JPEG, BMP, TGA and DDS. A transparent picture is used as a decal; a full rink picture is keyed and laid out into the slot. Network is used only when you press Fetch, one request at a time." | — | drop | — | — |
| Center ice status (condition u.status) | text | `u.status` | — | keep | Same page (second look) | 0 → 0 |
| Center ice problem (condition u.problem) | warning | `u.problem` (Why) | — | quiet | — | — |
| Busy status (condition busy) | text | ProgressBar label "Working on the center ice slot"; "Working…" | — | quiet | — | — |
| Card 4 heading | text | "Slot guide & credit" | — | keep | Same page (second look) | 0 → 0 |
| Slot note | text | `u.slot_note` | — | keep | Same page (second look) | 0 → 0 |
| Credit note | text | `u.credit` or "Center ice art from TheFaceoff.net (thefaceoff.net), personal use only." | — | keep | Same page (second look) | 0 → 0 |
| Backups note | text | "Overtime keeps its own backups in the Suite backups folder." | — | drop | — | — |
| Card 2 heading | text | "In the game now" | — | keep | Same page (second look) | 0 → 0 |
| Stock preview image (condition stock.loaded) | text | Image alt "Stock center ice preview" | — | keep | Same page (second look) | 0 → 0 |
| Stock tags (condition stock.loaded) | text | "{w}×{h}", "{mips} mip(s)", "BC7" | — | keep | Same page (second look) | 0 → 0 |
| Stock size note (condition stock.loaded) | text | `stock.size_text` | — | keep | Same page (second look) | 0 → 0 |
| No stock empty (condition !stock.loaded) | text | "Read the slot to see what is in the game now." | — | keep | Same page (second look) | 0 → 0 |
| Read stock slot (condition !stock.loaded) | button | "Read stock slot" | suite_centerice_slot | keep | Same page (second look) | 0 → 0 |
| Card 3 heading | text | "New logo" | — | keep | Same page (second look) | 0 → 0 |
| Result preview image (condition result.ready) | text | Image alt "Center ice result preview" | — | keep | Same page (second look) | 0 → 0 |
| Result tags (condition result.ready) | text | "{w}×{h}", "BC7", result kind tag | — | keep | Same page (second look) | 0 → 0 |
| Template summary (condition result.ready) | text | `template.summary` | — | keep | Same page (second look) | 0 → 0 |
| Template issues (condition result.ready and tpl.issues) | warning | `tpl.issues` joined | — | quiet | — | — |
| Result mode note (condition result.mode_text) | text | `result.mode_text` | — | keep | Same page (second look) | 0 → 0 |
| No result empty (condition !result.ready) | text | "No result yet. Fetch from TheFaceoff.net or choose a file." | — | keep | Same page (second look) | 0 → 0 |
| Apply to this game | button | "Apply to this game" (primary); title `u.write_problem` or "Writes the result into the game after a backup and reads it back. The game must be closed." | suite_centerice_apply | keep | Same page (second look) | 0 → 0 |
| Verify all vs template | button | "Verify all vs template"; title "Reads every center ice slot in the game and checks it against the template guides. Nothing is written." | suite_centerice_verify | more | Same page (second look) | 0 → 0 |
| Export PNG… | button | "Export PNG…" | suite_centerice_export | more | Same page (second look) | 0 → 0 |
| Undo last change | button | "Undo last change"; title "Puts the game files back from Overtime's backup" | suite_centerice_undo | keep | Same page (second look) | 0 → 0 |
| Exported status (condition u.exported) | text | "Saved {u.exported}" | — | keep | Same page (second look) | 0 → 0 |
| Verify message (condition verify.state not idle) | text | `verify.message` | — | keep | Same page (second look) | 0 → 0 |
| Verify log lines (condition verify.lines) | list | One line per entry in `verify.lines` | — | keep | Same page (second look) | 0 → 0 |

## Page: Suite - Scorebug

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Card 1 heading | text | "Scorebug" | — | keep | Same page (second look) | 0 → 0 |
| Style label | text | "Style" | — | keep | Same page (second look) | 0 → 0 |
| Style select | field | Options from `u.styles` (EA default, ESPN+, NHL on Prime Video style ids/names) | suite_scorebug_style | keep | Same page (second look) | 0 → 0 |
| Reset to defaults | button | "Reset to defaults" | suite_scorebug_reset | more | Same page (second look) | 0 → 0 |
| Import pack… | button | "Import pack…" | suite_scorebug_pack_pick | more | Same page (second look) | 0 → 0 |
| Export pack… | button | "Export pack…" | suite_scorebug_pack_export | more | Same page (second look) | 0 → 0 |
| Read from game | button | "Read from game" | suite_scorebug_read | more | Same page (second look) | 0 → 0 |
| Write to game / Restore EA default / Write it again | button | "Write to game" (primary); "Restore EA default" when style is EA; "Write it again" when an older custom write matches; titles describe backup and game closed | suite_scorebug_apply | keep | Same page (second look) | 0 → 0 |
| EA default note (condition style ea) | text | "EA's default scorebug is the game's original scorebug. There are no layout or colour settings to edit; choose ESPN+ or NHL on Prime Video to customise a style, or press Restore EA default to put the original scorebug back." | — | keep | Same page (second look) | 0 → 0 |
| Changed count tag (condition not EA) | text | "{u.changed_count} setting(s) changed" | — | keep | Same page (second look) | 0 → 0 |
| Settings string code (condition not EA) | text | `u.settings_string` or "(defaults)" | — | drop | — | — |
| Write note (condition u.write_note) | text | `u.write_note` | — | quiet | — | — |
| Pack typed field (condition packTyping) | field | Placeholder "Full path to a .nhl24bug pack"; aria-label "Full path to a .nhl24bug pack" | — | more | Same page (second look) | 0 → 0 |
| Import this pack | button | "Import this pack" | suite_scorebug_pack_import | keep | Same page (second look) | 0 → 0 |
| Pack typed Close | button | "Close" | — | more | Same page (second look) | 0 → 0 |
| Export typed field (condition expTyping) | field | Placeholder "Full path to an existing folder" | — | more | Same page (second look) | 0 → 0 |
| Export to this folder | button | "Export to this folder" | suite_scorebug_pack_export | keep | Same page (second look) | 0 → 0 |
| Export typed Close | button | "Close" | — | more | Same page (second look) | 0 → 0 |
| In-game readout status | text | `inGame.text` or `inGame.problem` or "Nothing custom is written in the game yet." or "Read the scorebug from the game to see what is written now." | — | keep | Same page (second look) | 0 → 0 |
| Pack problem (condition u.pack.problem) | warning | `u.pack.problem` (Why) | — | quiet | — | — |
| Pack note (condition u.pack.note) | text | `u.pack.note` | — | keep | Same page (second look) | 0 → 0 |
| Card 2 heading | text | "Live preview" | — | keep | Same page (second look) | 0 → 0 |
| Ruffle preview tag (condition not EA and previewer.available) | text | "Ruffle preview" | — | keep | Same page (second look) | 0 → 0 |
| Preview frame (condition previewer.available) | text | iframe title "Scorebug preview"; sends preview query and idle messages | — | keep | Same page (second look) | 0 → 0 |
| Preview placeholder (condition not firstShown) | text | "Loading preview…" or "The live preview could not start. Restart Overtime; if it keeps happening, reinstall it." | — | quiet | — | — |
| Preview stopped note (condition failed and firstShown) | warning | "The preview stopped updating. Change something to try again; if it keeps happening, restart Overtime." | — | quiet | — | — |
| Rough preview image (fallback, condition u.preview.url) | text | Image alt "Rough scorebug preview" | — | keep | Same page (second look) | 0 → 0 |
| Preview empty (condition no previewer and no preview url) | text | "No preview for EA default." or `previewer.note` or "No preview yet." | — | keep | Same page (second look) | 0 → 0 |
| Show label (condition not EA) | text | "Show" | — | keep | Same page (second look) | 0 → 0 |
| Power play checkbox | switch | "Power play" | suite_scorebug_preview | more | Same page (second look) | 0 → 0 |
| Penalty kill checkbox | switch | "Penalty kill" | suite_scorebug_preview | more | Same page (second look) | 0 → 0 |
| Shots checkbox | switch | "Shots" | suite_scorebug_preview | more | Same page (second look) | 0 → 0 |
| Player info checkbox | switch | "Player info" | suite_scorebug_preview | more | Same page (second look) | 0 → 0 |
| Goal checkbox | switch | "Goal" | suite_scorebug_preview | more | Same page (second look) | 0 → 0 |
| Message checkbox | switch | "Message" | suite_scorebug_preview | more | Same page (second look) | 0 → 0 |
| Animate checkbox | switch | "Animate" | suite_scorebug_preview | more | Same page (second look) | 0 → 0 |
| Whole screen checkbox | switch | "Whole screen" | suite_scorebug_preview | more | Same page (second look) | 0 → 0 |
| Dark background checkbox | switch | "Dark background" | suite_scorebug_preview | more | Same page (second look) | 0 → 0 |
| Away label | text | "Away" | — | keep | Same page (second look) | 0 → 0 |
| Away team select | field | Team options "{abbr} — {name}" or abbr | suite_scorebug_teams | keep | Same page (second look) | 0 → 0 |
| Away score label | text | "Score" | — | keep | Same page (second look) | 0 → 0 |
| Away score field | field | TextField aria-label "Away score" | suite_scorebug_preview | keep | Same page (second look) | 0 → 0 |
| Home label | text | "Home" | — | keep | Same page (second look) | 0 → 0 |
| Home team select | field | Team options "{abbr} — {name}" or abbr | suite_scorebug_teams | keep | Same page (second look) | 0 → 0 |
| Home score label | text | "Score" | — | keep | Same page (second look) | 0 → 0 |
| Home score field | field | TextField aria-label "Home score" | suite_scorebug_preview | keep | Same page (second look) | 0 → 0 |
| Period label | text | "Period" | — | keep | Same page (second look) | 0 → 0 |
| Period field | field | TextField aria-label "Period" | suite_scorebug_preview | keep | Same page (second look) | 0 → 0 |
| Clock label | text | "Clock" | — | keep | Same page (second look) | 0 → 0 |
| Clock field | field | TextField aria-label "Clock" | suite_scorebug_preview | keep | Same page (second look) | 0 → 0 |
| Card 3 heading (condition not EA) | text | "Scorebug settings" | — | keep | Same page (second look) | 0 → 0 |
| Setting group folds (condition not EA) | list | `<details>` per settings group, summary is group name; first group open by default; items are SettingRow | — | keep | Same page (second look) | 0 → 0 |
| Setting row label (per item) | text | `item.label`; title `item.tip` | — | keep | Same page (second look) | 0 → 0 |
| Setting row control: Flag (per Flag item) | switch | Checkbox checked when value is 1; aria-label `item.label` | suite_scorebug_set | keep | Same page (second look) | 0 → 0 |
| Setting row control: Colour (per Colour item) | field | TextField value placeholder "RRGGBB" with colour swatch | suite_scorebug_set | keep | Same page (second look) | 0 → 0 |
| Setting row control: text (other items) | field | TextField value; aria-label `item.label` | suite_scorebug_set | keep | Same page (second look) | 0 → 0 |
| Setting reset (condition item.changed) | button | "↺"; title "Default" | suite_scorebug_set | more | Same page (second look) | 0 → 0 |
| Card 4 heading (condition not EA) | text | "Teams & colours" | — | keep | Same page (second look) | 0 → 0 |
| Colour row (per team) | list | Team abbr, primary colour TextField placeholder "RRGGBB", swatch, secondary colour TextField, swatch | suite_scorebug_colour | keep | Same page (second look) | 0 → 0 |
| Teams and colours note | text | "Team names and colours come from your open roster. Colours can be changed here." | — | keep | Same page (second look) | 0 → 0 |
| Card 5 heading (condition not EA) | text | "Style movie" | — | keep | Same page (second look) | 0 → 0 |
| Card 3 heading (EA default branch) | text | "Style movie" | — | keep | Same page (second look) | 0 → 0 |
| Style template path | field | PathText `template.path` when not EA; unset "EA default uses no style movie file." or "No style movie file needs to be picked: Overtime finds it automatically." | — | keep | Same page (second look) | 0 → 0 |
| Style template tags (condition template) | text | "EA default" or "Style movie ready" or "No settings block" or "Automatic source"; source tag (EA default (game stock), Bundled with Overtime, CenterIceModdingSuite.exe, Game's own scoreclock movie, Local Suite cache, Optional style folder); "Live preview ready" when previewer available | — | keep | Same page (second look) | 0 → 0 |
| Style template note (condition template.note) | text | `template.note` | — | keep | Same page (second look) | 0 → 0 |
| Style template problem (condition template.problem) | warning | `template.problem` | — | quiet | — | — |
| Bundled styles note | text | "The ESPN+ and NHL on Prime Video style movies are included with Overtime and used automatically; no mod package is needed. An optional style folder or the game's own scoreclock movie can override them. Nothing is downloaded." | — | keep | Same page (second look) | 0 → 0 |

## Page: Suite - Teams & DB

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| View switch | field | Segmented "Teams" / "Database" (remembered while app open) | — | keep | Same page (second look) | 0 → 0 |
| Unsaved edits tag (condition view not Database and u.dirty) | text | "The database has edits that are not saved yet" | — | quiet | — | — |
| Database card heading | text | "Database" | — | keep | Same page (second look) | 0 → 0 |
| Database source path | field | PathText `source.path`; unset "No database open." | — | keep | Same page (second look) | 0 → 0 |
| Database source tags (condition source.label) | text | `source.label`; and `source.db` when present | — | keep | Same page (second look) | 0 → 0 |
| Game database label | text | "Game database" | — | keep | Same page (second look) | 0 → 0 |
| Game database select | field | Options nhl_game, initial_experience, entry_draft, expansion_draft, threes_campaign | — | keep | Same page (second look) | 0 → 0 |
| Open game database | button | "Open game database"; title "Open one of the five game roster databases from the game files" | suite_db_open | keep | Same page (second look) | 0 → 0 |
| Open .db file… | button | "Open .db file…" | suite_db_pick | keep | Same page (second look) | 0 → 0 |
| Close database (condition source.kind not none) | button | "Close" | suite_db_close | more | Same page (second look) | 0 → 0 |
| .db file typed field (condition fileTyping) | field | Placeholder "Full path to a .db file" | — | more | Same page (second look) | 0 → 0 |
| Open this file | button | "Open this file" | suite_db_open | keep | Same page (second look) | 0 → 0 |
| .db typed Close | button | "Close" | — | more | Same page (second look) | 0 → 0 |
| Database source problem (condition source.problem) | warning | `source.problem` (Why) | — | quiet | — | — |
| Metadata label | text | "Metadata (nhl_game-meta.xml)" | — | keep | Same page (second look) | 0 → 0 |
| Metadata path | field | PathText `u.meta.path`; unset "No nhl_game-meta.xml picked: fields show their 4-letter names." | — | keep | Same page (second look) | 0 → 0 |
| Pick meta XML… | button | "Pick meta XML…" | suite_db_pick_meta | more | Same page (second look) | 0 → 0 |
| Meta XML typed field (condition metaTyping) | field | Placeholder "Full path to nhl_game-meta.xml" | — | more | Same page (second look) | 0 → 0 |
| Use this file | button | "Use this file" | suite_db_pick_meta | keep | Same page (second look) | 0 → 0 |
| Meta typed Close | button | "Close" | — | more | Same page (second look) | 0 → 0 |
| Metadata problem (condition u.meta.problem) | warning | `u.meta.problem` (Why) | — | quiet | — | — |
| Table filter field | field | Label "Table filter"; TextField placeholder "Filter tables or rows"; aria-label "Filter tables or rows" | suite_db_filter | keep | Same page (second look) | 0 → 0 |
| Tables list | list | Button per table: "{tag} · {name}" and tag "{used}/{slots}"; selected table marked | suite_db_table | keep | Same page (second look) | 0 → 0 |
| No tables empty (condition tables empty) | text | "Open a database to see its tables." | — | keep | Same page (second look) | 0 → 0 |
| Table card heading | text | "Table" | — | keep | Same page (second look) | 0 → 0 |
| No table empty (condition !table) | text | "Pick a table on the left." | — | keep | Same page (second look) | 0 → 0 |
| Table header | text | `table.tag` bold + `table.name`; tags "{used} used of {slots} slots", "{total} row(s)", and "{shown} shown" when filtered | — | keep | Same page (second look) | 0 → 0 |
| Table row list | list | Button per row: "#{index}" and first two cells joined with " · "; selected row marked | — | keep | Same page (second look) | 0 → 0 |
| No rows match empty (condition rows empty) | text | "No rows match." | — | keep | Same page (second look) | 0 → 0 |
| Row editor heading (condition row selected) | text | "Row #{selRow.index}" | — | keep | Same page (second look) | 0 → 0 |
| Row field label (per field) | text | "{f.name} ({f.short})" | — | keep | Same page (second look) | 0 → 0 |
| Row field readonly value (condition f.readonly) | field | Code displaying cell value | — | keep | Same page (second look) | 0 → 0 |
| Row field editable value (condition not readonly) | field | TextField value with aria-label `f.name` | suite_db_set | keep | Same page (second look) | 0 → 0 |
| Export CSV… | button | "Export CSV…" | suite_db_export_csv | more | Same page (second look) | 0 → 0 |
| Import CSV… | button | "Import CSV…" | suite_db_import_csv | more | Same page (second look) | 0 → 0 |
| Revert | button | "Revert" | suite_db_revert | more | Same page (second look) | 0 → 0 |
| Save… | button | "Save…" (primary); title "Writes the edits after a backup; in-game saves keep the same size and need the game closed" | suite_db_save | keep | Same page (second look) | 0 → 0 |
| Copy roster tables to the other four (condition can.copy_five) | button | "Copy roster tables to the other four" | suite_db_copy_five | keep | Same page (second look) | 0 → 0 |
| CSV typed field (condition csvMode) | field | Placeholder "Full path to an existing folder" | — | more | Same page (second look) | 0 → 0 |
| CSV confirm button | button | "Export to this folder" or "Import this folder" | suite_db_export_csv, suite_db_import_csv | keep | Same page (second look) | 0 → 0 |
| CSV typed Close | button | "Close" | — | more | Same page (second look) | 0 → 0 |
| Dirty tables status | text | "Editing {dirty_tables} — not saved yet." or "No changes yet." | — | keep | Same page (second look) | 0 → 0 |
| Database error (condition u.error) | warning | `u.error` (Why) | — | quiet | — | — |
| Near-full note (condition u.near_full) | warning | "Some tables are full; you cannot add a record there." | — | quiet | — | — |
| Game database save note (condition source.kind is game) | text | "Saving the game database needs the US 1.60 update, the game closed, and keeps the same size." | — | keep | Same page (second look) | 0 → 0 |
| Local database note (condition source.kind not game) | text | "The original is kept once as <name>.ot24-original." | — | keep | Same page (second look) | 0 → 0 |
| Team card heading (Teams view) | text | "Pictures of {team.name}" when ready, else "Teams" | — | keep | Same page (second look) | 0 → 0 |
| Team Read again aside (condition ready, card aside) | button | "Read again"; title "Reads the teams from the game again." | suite_team_read | more | Same page (second look) | 0 → 0 |
| Teams idle intro (condition state idle) | text | "Overtime reads the teams in your game. Then you can see each team's logos, center ice and colours, and change them." or "No game folder was found. Set the game on Setup first." | — | keep | Same page (second look) | 0 → 0 |
| Read the game's teams (condition state idle and game) | button | "Read the game's teams" (primary) | suite_team_read | keep | Same page (second look) | 0 → 0 |
| Teams idle note (condition idle and game) | text | "The first time can take about a minute. Nothing in the game is changed." | — | keep | Same page (second look) | 0 → 0 |
| Teams Go to Setup (condition idle and no game) | button | "Go to Setup" | — | more | Same page (second look) | 0 → 0 |
| Teams stale prompt (condition state stale, auto-read allowed) | text | "The game files changed again since they were read. If another program is copying files, wait until it is done." | — | quiet | — | — |
| Teams stale Read again (condition stale auto-read allowed) | button | "Read again" (primary) | suite_team_read | keep | Same page (second look) | 0 → 0 |
| Teams reading status (condition state reading or auto-read suppressed stale) | text | "The game files changed. Reading them again…" or "Reading the game's teams…" with ProgressBar | suite_team_read | auto | — | — |
| Teams reading note | text | "This can take about a minute." | — | keep | Same page (second look) | 0 → 0 |
| Teams read error (condition state error) | warning | `u.error` or "The teams could not be read." | — | quiet | — | — |
| Teams Try again (condition error) | button | "Try again" | suite_team_read | keep | Same page (second look) | 0 → 0 |
| Teams Open Suite settings (condition error) | button | "Open Suite settings" | suite_page | more | Same page (second look) | 0 → 0 |
| League select (condition ready) | field | Options from teams leagues (league_name), title "League"; disabled while searching | — | keep | Same page (second look) | 0 → 0 |
| Search all teams field (condition ready) | field | Placeholder "Search all teams"; aria-label "Search all teams" | — | keep | Same page (second look) | 0 → 0 |
| Team list (condition ready) | list | Team button per team: name; selected marked | suite_team_pick | keep | Same page (second look) | 0 → 0 |
| No team name match empty (condition ready, list empty) | text | "No team has that in its name." | — | keep | Same page (second look) | 0 → 0 |
| Team note (condition ready and u.note) | text | `u.note` | — | keep | Same page (second look) | 0 → 0 |
| Shared picture note (condition ready, u.shared) | text | "This team's {what} is also the one of {names} and {n} more: a change shows for all of them." | — | keep | Same page (second look) | 0 → 0 |
| Picture group heading (condition ready) | text | "{g.label} ({count})" | — | keep | Same page (second look) | 0 → 0 |
| Team picture grid (condition ready) | list | Picture button per picture: thumbnail or "no picture", title, size "{w} × {h}", "changed" when mine; title attr is file name; selected marked | — | keep | Same page (second look) | 0 → 0 |
| No logos empty (condition ready, no pictures) | text | "The game has no logo files for this team." | — | keep | Same page (second look) | 0 → 0 |
| This picture card heading (condition ready and picture) | text | "This picture" | — | keep | Same page (second look) | 0 → 0 |
| Picked picture title | text | `p.title` | — | keep | Same page (second look) | 0 → 0 |
| Picked picture dimensions (condition p.w > 0) | text | "{w} × {h} pixels" | — | keep | Same page (second look) | 0 → 0 |
| Picked picture changed note | text | "Changed by you." or "Not changed by you." | — | keep | Same page (second look) | 0 → 0 |
| Replace… | button | "Replace…" (primary); title "Puts a picture of yours in the game. The game must be closed." | suite_team_replace | keep | Same page (second look) | 0 → 0 |
| Design it yourself | button | "Design it yourself": a folder with this picture opens, to paint on | suite_team_design | keep | New: same page (0.2.0) | new |
| Design them all | button | "Design them all": a folder with every picture of the team opens | suite_team_design | keep | New: same page (0.2.0) | new |
| Design with AI (only once the TallCedar terminal was set up) | button | Small quiet "Design with AI" beside "Design them all": opens the terminal with the team, its colours and the picked picture in its line, not sent; nothing of it shows otherwise | helper_look, helper_ask | more | New: same card head (0.2.0) | new |
| Export… | button | "Export…"; title "Saves this picture as a PNG file" | suite_team_export | more | Same page (second look) | 0 → 0 |
| Restore | button | "Restore"; disabled unless mine; title "Brings back the picture from before your changes" or "You have not changed this picture" | suite_team_restore | more | Same page (second look) | 0 → 0 |
| Open Center Ice (condition p.ice not null) | button | "Open Center Ice"; title "Finds or lays out a center ice picture and shows it before it goes in" | suite_page, suite_centerice_slot | more | Same page (second look) | 0 → 0 |
| PathAsk field (condition asking) | field | Placeholder "Full path of the folder" (export) or "Full path of the picture" (replace) | — | more | Same page (second look) | 0 → 0 |
| PathAsk Use this path | button | "Use this path" | suite_team_replace, suite_team_export | keep | Same page (second look) | 0 → 0 |
| PathAsk Close | button | "Close" | — | more | Same page (second look) | 0 → 0 |
| Team write problem (condition !u.can.write and u.why) | warning | `u.why` | — | quiet | — | — |
| Picture help note | text | "Use a logo with a see-through background, or a photo of a whole rink." or "Your picture is fitted to this size, so use one of the same shape. Each size is its own picture in the game." | — | keep | Same page (second look) | 0 → 0 |
| Picture file name | text | `p.file` (title) | — | keep | Same page (second look) | 0 → 0 |
| Colours card heading (condition ready and colours exist) | text | "Colours" | — | keep | Same page (second look) | 0 → 0 |
| Colour group label | text | `g.label` | — | keep | Same page (second look) | 0 → 0 |
| Colour row (per colour) | list | Native colour input, `c.label`, and text field "six letters and numbers"; aria-label "{group}: {label}" | — | keep | Same page (second look) | 0 → 0 |
| Colour validation note (condition changed and invalid) | warning | "Type a colour as six letters and numbers, for example 1D428A." | — | quiet | — | — |
| Save colours | button | "Save colours" (primary); title "Writes these colours into the game's own database. The game must be closed." | suite_team_colours | keep | Same page (second look) | 0 → 0 |
| Put back | button | "Put back" (resets unsaved typed colours) | — | more | Same page (second look) | 0 → 0 |
| Colours restore note | text | "To take saved colours out again, press Restore beside them on Mods & restore." | — | keep | Same page (second look) | 0 → 0 |
| What you can do here heading (condition not ready) | text | "What you can do here" | — | keep | Same page (second look) | 0 → 0 |
| What you can do note 1 | text | "Pick a team, then a picture: put in your own, save it as a file, or bring back the one from before your changes. The team's colours are here too." | — | keep | Same page (second look) | 0 → 0 |
| What you can do note 2 | text | "Database at the top opens the tables of the game's own databases and of .db files." | — | keep | Same page (second look) | 0 → 0 |

## Page: Suite - Tuner

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Refused state (condition state refused) | warning | `u.text` (Why) | — | quiet | — | — |
| Reading states (condition unread or reading) | text | Why busy: "Waiting for the other step to finish..." or "Reading the game's settings..." | suite_tuner_open | auto | — | — |
| Card title | text | "Tuner"; aside "{total} settings · game {version}" | — | keep | Same page (second look) | 0 → 0 |
| Help me tune (only once the TallCedar terminal was set up) | button | Small quiet "Help me tune" in the card's head: opens the terminal with the changed settings in its line, not sent; nothing of it shows otherwise | helper_look, helper_ask | more | New: Tuner card head (0.2.0) | new |
| Tuner intro note | text | "Press Apply, then start the game. Your game files are never changed. Some settings are the game makers' own test switches: if the game acts up, press Reset all." | — | keep | Tuner page under the title | 0 → 0 |
| Stale problem (condition u.stale) | warning | `u.stale` | — | quiet | — | — |
| Presets header (condition u.presets) | button | "▾ Presets" / "▸ Presets"; subtitle "N of M on" or "groups of settings that others have played with"; toggles fold | — | more | Same page (second look) | 0 → 0 |
| Preset row (list, condition presets open) | list | `p.name`, `p.about`, "From {by} · {count} setting(s)", ", {left} not in this game", "· {part} on" | — | keep | Same page (second look) | 0 → 0 |
| Preset Take out (condition p.part > 0) | button | "Take out"; title "Takes this preset's settings off the page" | suite_tuner_preset | more | Same page (second look) | 0 → 0 |
| Preset toggle | switch | Label `p.name`; disabled when busy or no count | suite_tuner_preset | keep | Same page (second look) | 0 → 0 |
| Tuner search field | field | Placeholder "Search in your own words: stick reach, tired goalies..."; aria-label "Search the settings" | suite_tuner_list | keep | Same page (second look) | 0 → 0 |
| Changed only toggle | switch | "Changed only" | suite_tuner_list | more | Same page (second look) | 0 → 0 |
| Group list | list | "All" with total count, then group buttons with labels and counts (groups with count > 0 or selected) | suite_tuner_list | keep | Same page (second look) | 0 → 0 |
| Tuner list failed (condition failed) | text | "The settings could not be listed." | — | quiet | — | — |
| Tuner Try again (condition failed) | button | "Try again" | suite_tuner_list | keep | Same page (second look) | 0 → 0 |
| Tuner row (per setting) | list | `row.words` bold; line "{name} · Game: {own} · range {lo} to {hi} · not applied yet"; `row.about`; changed row highlighted | — | keep | Same page (second look) | 0 → 0 |
| Tuner row bool toggle (condition kind bool) | switch | Label `row.words`; on/off | suite_tuner_set | keep | Same page (second look) | 0 → 0 |
| Tuner row slider (condition kind not bool) | field | Range input aria-label `row.words`; min lo, max hi, step computed | suite_tuner_set | keep | Same page (second look) | 0 → 0 |
| Tuner row number box (condition kind not bool) | field | Number input aria-label "{words}, a number" | suite_tuner_set | keep | Same page (second look) | 0 → 0 |
| Tuner row Reset (condition row.changed) | button | "Reset"; title "Back to the game's own value: {own}" | suite_tuner_reset | more | Same page (second look) | 0 → 0 |
| Tuner empty list (condition no rows) | text | "Nothing is changed yet." or "No setting fits." | — | keep | Same page (second look) | 0 → 0 |
| Look in all groups (condition empty with group and res.all > 0) | button | "Look in all groups ({res.all})" | suite_tuner_list | more | Same page (second look) | 0 → 0 |
| Pagination (condition total > limit) | list | Previous button, "{offset+1} to {end} of {total}", Next button | suite_tuner_list | more | Same page (second look) | 0 → 0 |
| Tuner path typed field (condition typing) | field | Placeholder "Full path to a folder" (save) or "Full path to a tuning file (.json)" (load) | — | more | Same page (second look) | 0 → 0 |
| Tuner Use this path | button | "Use this path" | suite_tuner_save, suite_tuner_load | keep | Same page (second look) | 0 → 0 |
| Tuner typed Close | button | "Close" | — | more | Same page (second look) | 0 → 0 |
| Tuner footer status | text | "Every setting is the game's own." or "{n} change(s), not applied yet" / ", applied" | — | keep | Same page (second look) | 0 → 0 |
| Load… | button | "Load…"; title "Loads a tuning file that you or another player saved" | suite_tuner_load | more | Same page (second look) | 0 → 0 |
| Save… | button | "Save…"; title "Saves your changes as a small file to share: names and values only" | suite_tuner_save | more | Same page (second look) | 0 → 0 |
| Reset all | button | "Reset all" with " ({n})" when changed | suite_tuner_reset_all | more | Same page (second look) | 0 → 0 |
| Apply | button | "Apply" (primary) with " ({n})" when changed | suite_tuner_apply | keep | Same page (second look) | 0 → 0 |

## Page: Suite - Mods & restore

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Card 1 heading | text | "Your changes" | — | keep | Same page (second look) | 0 → 0 |
| Change history status | text | `problem` or STATE_TEXT: "No changes from Overtime yet."; "Overtime has changes for this game folder."; "A previous change did not finish. Undo will put the files back from Overtime's backup."; "This game folder cannot be changed right now."; "The change history for this game folder could not be read." | — | keep | Same page (second look) | 0 → 0 |
| No changes empty (condition no changes and no undo) | text | "You have not changed this game with Overtime yet." | — | keep | Same page (second look) | 0 → 0 |
| Unfinished change entry (condition orphan undo entries) | list | `e.note` or "Change", tag "unfinished", time `whenText(e.when)` | — | quiet | — | — |
| Change rows | list | Thumbnail or kind icon (Pictures, Center ice, Scorebug, Database, Colours, Tuner, Other), `r.label`, time, `r.about` joined "; ", `r.note`, `r.why`, `r.problem`, Restore button | — | keep | Same page (second look) | 0 → 0 |
| Change Restore | button | "Restore" or "Checking…"; disabled when busy or cannot; title "Takes out only this change" or `r.why` | suite_change_restore | keep | Same page (second look) | 0 → 0 |
| Restore explanation note (condition changes exist) | text | "Restore takes out one change and leaves the others. It puts back what was there before that change, also when a mod package is installed." | — | keep | Same page (second look) | 0 → 0 |
| Undo last change | button | "Undo last change"; title "Undoes: {note}" or "Puts the game files back from Overtime's backup" | suite_mods_undo | keep | Same page (second look) | 0 → 0 |
| Restore stock game… | button | "Restore stock game…" (danger); title "Puts the game's TOC files and CAS lengths back to before Overtime changed them. The backups are kept." | suite_mods_restore_stock | keep | Same page (second look) | 0 → 0 |
| Open backup folder | button | "Open backup folder" | suite_mods_open_backup | more | Same page (second look) | 0 → 0 |
| Backups note | text | "Backups live in Overtime's own backups folder." | — | keep | Same page (second look) | 0 → 0 |
| Mods tab note (condition u.mods_tab) | text | "Installing a .cimspkg package is on the Mods tab; the Suite mod list here is only for texture replacements added on Textures." | — | keep | Same page (second look) | 0 → 0 |
| Mods problem (condition u.problem and state not blocked) | warning | `u.problem` (Why) | — | quiet | — | — |
| Busy progress (condition busy) | text | Indeterminate ProgressBar | — | quiet | — | — |
| Card 2 heading | text | "Mod list" | — | keep | Same page (second look) | 0 → 0 |
| Mods installed notes (condition u.mods_installed) | text | `u.mods_note` or "A Mods package is installed by the Mods tab. Suite changes are layered on top of it."; plus "That package is applied by the Mods tab and is already in the game files. This list is the separate Suite mod list for texture replacements you add on Textures." | — | keep | Same page (second look) | 0 → 0 |
| Mods not installed note (condition !u.mods_installed) | text | "Mod packages (.cimspkg) install on the Mods tab. The Suite tab is a toolkit (textures, scorebug styles, database editor, package builder), not a catalogue of mods; this list holds only texture replacements you add on Textures." | — | keep | Same page (second look) | 0 → 0 |
| No mods empty (condition mods empty) | text | "No Suite texture replacements yet. Add one on Textures." | — | keep | Same page (second look) | 0 → 0 |
| Mod list rows | list | `m.name`, kind Tag, "{replacements} replacement(s) · {saved}", missing sources warning "Missing source(s): {list}", Delete button | — | keep | Same page (second look) | 0 → 0 |
| Mod Delete | button | "Delete" | suite_mods_delete | keep | Same page (second look) | 0 → 0 |
| Apply mod list to game | button | "Apply mod list to game" (primary); title "Backs up the TOC files first, applies the replacements and reads the result back. The game must be closed." | suite_mods_apply | keep | Same page (second look) | 0 → 0 |
| Mod list Cancel (condition busy, foot) | button | "Cancel" | suite_cancel | keep | Same page (second look) | 0 → 0 |

## Page: Suite - Package

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Card 1 heading | text | "Build a mod package" | — | keep | Same page (second look) | 0 → 0 |
| Modded folder label | text | "Modded folder" | — | keep | Same page (second look) | 0 → 0 |
| Modded folder path | field | PathText `u.modded.path`; unset "No folder picked." | — | keep | Same page (second look) | 0 → 0 |
| Modded folder Choose… | button | "Choose…" | suite_pkg_pick | keep | Same page (second look) | 0 → 0 |
| Modded folder typed field (condition typing) | field | Placeholder "Full path to the folder"; aria-label "Modded folder full path" | — | more | Same page (second look) | 0 → 0 |
| Modded folder Use this path | button | "Use this path" | suite_setting | keep | Same page (second look) | 0 → 0 |
| Modded folder typed Close | button | "Close" | — | more | Same page (second look) | 0 → 0 |
| Modded folder problem (condition state.problem) | warning | `state.problem` (Why) | — | quiet | — | — |
| Stock folder label | text | "Stock folder" | — | keep | Same page (second look) | 0 → 0 |
| Stock folder path | field | PathText `u.stock.path`; unset "No folder picked." | — | keep | Same page (second look) | 0 → 0 |
| Stock folder Choose… | button | "Choose…" | suite_pkg_pick | keep | Same page (second look) | 0 → 0 |
| Stock folder typed field (condition typing) | field | Placeholder "Full path to the folder"; aria-label "Stock folder full path" | — | more | Same page (second look) | 0 → 0 |
| Stock folder Use this path | button | "Use this path" | suite_setting | keep | Same page (second look) | 0 → 0 |
| Stock folder typed Close | button | "Close" | — | more | Same page (second look) | 0 → 0 |
| Stock folder problem (condition state.problem) | warning | `state.problem` (Why) | — | quiet | — | — |
| Output folder label | text | "Output folder" | — | keep | Same page (second look) | 0 → 0 |
| Output folder path | field | PathText `u.output.path`; unset "No folder picked." | — | keep | Same page (second look) | 0 → 0 |
| Output folder Choose… | button | "Choose…" | suite_pkg_pick | keep | Same page (second look) | 0 → 0 |
| Output folder typed field (condition typing) | field | Placeholder "Full path to the folder"; aria-label "Output folder full path" | — | more | Same page (second look) | 0 → 0 |
| Output folder Use this path | button | "Use this path" | suite_setting | keep | Same page (second look) | 0 → 0 |
| Output folder typed Close | button | "Close" | — | more | Same page (second look) | 0 → 0 |
| Output folder problem (condition state.problem) | warning | `state.problem` (Why) | — | quiet | — | — |
| Name field | field | Label "Name"; placeholder "My Mod" | suite_setting | keep | Same page (second look) | 0 → 0 |
| Version field | field | Label "Version"; placeholder "2026.12.23" | suite_setting | keep | Same page (second look) | 0 → 0 |
| Notes field | field | Label "Notes"; placeholder "Short note for the package" | suite_setting | keep | Same page (second look) | 0 → 0 |
| Build package… | button | "Build package…" (primary); title "Compares the two folders, writes the .cimspkg and reads it back with Overtime's own reader" | suite_pkg_build | keep | Same page (second look) | 0 → 0 |
| Building status (condition build running or busy) | text | ProgressBar label "Building the mod package"; "Building the mod package…" | — | quiet | — | — |
| Build message | text | `build.message` | — | keep | Same page (second look) | 0 → 0 |
| Build log (condition log non-empty) | list | Last 40 lines of `build.log` | — | keep | Same page (second look) | 0 → 0 |
| Package builder note | text | "Overtime builds the package and reads it back with its own reader. It does not include any game files." | — | drop | — | — |
| Build done detail (condition build done and package_path) | text | "Saved {package_path} ({files} files, {bytes} bytes)." | — | keep | Same page (second look) | 0 → 0 |
| Open output folder (condition build done) | button | "Open output folder" | suite_pkg_open | more | Same page (second look) | 0 → 0 |
| Card 2 heading | text | "Inspect a package" | — | keep | Same page (second look) | 0 → 0 |
| Choose a package… | button | "Choose a package…" | suite_pkg_inspect | more | Same page (second look) | 0 → 0 |
| Inspect typed field (condition inspectTyping) | field | Placeholder "Full path to a .cimspkg package"; aria-label "Full path to a .cimspkg package" | — | more | Same page (second look) | 0 → 0 |
| Inspect this package | button | "Inspect this package" | suite_pkg_inspect | keep | Same page (second look) | 0 → 0 |
| Inspect typed Close | button | "Close" | — | more | Same page (second look) | 0 → 0 |
| Inspected package path (condition inspect.path) | field | PathText `inspect.path`; unset "No package picked." | — | keep | Same page (second look) | 0 → 0 |
| Inspected package tags (condition inspect.path) | text | `inspect.name`, `inspect.version`, "{files} file(s)", "{size} bytes" | — | keep | Same page (second look) | 0 → 0 |
| Actions note (condition inspect.path) | text | "Actions: {patch} patch, {add} add, {put} put, {delete} delete" | — | keep | Same page (second look) | 0 → 0 |
| Requires note (condition inspect.requires) | text | "Requires: {inspect.requires}" | — | keep | Same page (second look) | 0 → 0 |
| Package notes (condition inspect.notes) | text | `inspect.notes` | — | keep | Same page (second look) | 0 → 0 |
| Inspect problem (condition inspect.problem) | warning | `inspect.problem` (Why) | — | quiet | — | — |
| Inspect status note | text | "Inspected with Overtime's own package reader." or "Pick a .cimspkg package to see its name, version and file counts." | — | keep | Same page (second look) | 0 → 0 |

## Window: Add this jersey to a team

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Dialog title | text | "Add this jersey to a team" | — | keep | Same window | 0 → 0 |
| League label | text | "League" | — | keep | Same window | 0 → 0 |
| League select | field | League options from `u.teams` leagues; changes team to first of league | — | keep | Same window | 0 → 0 |
| Team label | text | "Team" | — | keep | Same window | 0 → 0 |
| Team select | field | Team options in chosen league: `t.name` | — | keep | Same window | 0 → 0 |
| Add it as label | text | "Add it as" | — | keep | Same window | 0 → 0 |
| Add it as select | field | Options from `u.names` (jersey kinds, default id 2) | — | keep | Same window | 0 → 0 |
| It is a light jersey | switch | Checkbox "It is a light jersey"; default `jersey.light` | — | keep | Same window | 0 → 0 |
| Add dialog note | text | "It goes into {u.roster}. Undo on the Roster tab takes it back." | — | keep | Same window | 0 → 0 |
| Add | button | "Add" (primary) | suite_jerseys_give | keep | Same window | 0 → 0 |
| Cancel | button | "Cancel" | — | more | Same window | 0 → 0 |

## Window: Suite path/save dialog

| Item | Kind | Text / what it shows | Call | Verdict | Now (0.2.0) | Presses (0.1.42 → 0.2.0) |
|---|---|---|---|---|---|---|
| Update path field (Game page, condition pickKind after suite_update_pick) | field | Placeholder "Full path to the US 1.60 .pkg" or "Full path to the extracted game-UPDATE folder" | suite_update_pick | more | Same window | 0 → 0 |
| Update path Use this path | button | "Use this path" | suite_update_pick | keep | Same window | 0 → 0 |
| Update path Close | button | "Close" | — | more | Same window | 0 → 0 |
| Settings path field (Settings page, condition typing; Oodle or style folder) | field | Placeholder "Full path to oo2core_9_win64.dll" or "Full path to the folder" | — | more | Same window | 0 → 0 |
| Settings path Use this path | button | "Use this path" | suite_setting | keep | Same window | 0 → 0 |
| Settings path Close | button | "Close" | — | more | Same window | 0 → 0 |
| Texture export folder field (Textures page, condition exportTyping) | field | Placeholder "Full path to an existing folder" | — | more | Same window | 0 → 0 |
| Texture export confirm | button | "Export to this folder" | suite_tex_export | keep | Same window | 0 → 0 |
| Texture export Close | button | "Close" | — | more | Same window | 0 → 0 |
| Texture replacement picture field (Textures page, condition replTyping) | field | Placeholder "Full path to a PNG, DDS, BMP or TGA picture"; aria-label "Full path to a replacement picture" | — | more | Same window | 0 → 0 |
| Texture replacement confirm | button | "Use this picture" | suite_tex_replace_path | keep | Same window | 0 → 0 |
| Texture replacement Close | button | "Close" | — | more | Same window | 0 → 0 |
| Jersey picture path field (Jerseys page, condition typing) | field | Placeholder "Path of your picture" (replace) or "Folder to save it in" (export) | — | more | Same window | 0 → 0 |
| Jersey picture confirm | button | "Use" | suite_jerseys_replace, suite_jerseys_export | keep | Same window | 0 → 0 |
| Jersey picture Cancel | button | "Cancel" | — | more | Same window | 0 → 0 |
| Center ice picture path field (Center Ice page, condition fileTyping) | field | Placeholder "Full path to a PNG, JPG, JPEG, DDS, TGA or BMP picture"; aria-label "Full path to a center ice picture" | — | more | Same window | 0 → 0 |
| Center ice picture confirm | button | "Use this picture" | suite_centerice_path | keep | Same window | 0 → 0 |
| Center ice picture Close | button | "Close" | — | more | Same window | 0 → 0 |
| Scorebug pack path field (Scorebug page, condition packTyping) | field | Placeholder "Full path to a .nhl24bug pack" | — | more | Same window | 0 → 0 |
| Scorebug pack confirm | button | "Import this pack" | suite_scorebug_pack_import | keep | Same window | 0 → 0 |
| Scorebug pack Close | button | "Close" | — | more | Same window | 0 → 0 |
| Scorebug export folder field (Scorebug page, condition expTyping) | field | Placeholder "Full path to an existing folder" | — | more | Same window | 0 → 0 |
| Scorebug export confirm | button | "Export to this folder" | suite_scorebug_pack_export | keep | Same window | 0 → 0 |
| Scorebug export Close | button | "Close" | — | more | Same window | 0 → 0 |
| Database file path field (Teams & DB page, condition fileTyping) | field | Placeholder "Full path to a .db file" | — | more | Same window | 0 → 0 |
| Database file confirm | button | "Open this file" | suite_db_open | keep | Same window | 0 → 0 |
| Database file Close | button | "Close" | — | more | Same window | 0 → 0 |
| Meta XML path field (Teams & DB page, condition metaTyping) | field | Placeholder "Full path to nhl_game-meta.xml"; aria-label "Full path to nhl_game-meta.xml" | — | more | Same window | 0 → 0 |
| Meta XML confirm | button | "Use this file" | suite_db_pick_meta | keep | Same window | 0 → 0 |
| Meta XML Close | button | "Close" | — | more | Same window | 0 → 0 |
| CSV folder field (Teams & DB page, condition csvMode) | field | Placeholder "Full path to an existing folder" | — | more | Same window | 0 → 0 |
| CSV confirm | button | "Export to this folder" or "Import this folder" | suite_db_export_csv, suite_db_import_csv | keep | Same window | 0 → 0 |
| CSV Close | button | "Close" | — | more | Same window | 0 → 0 |
| Team picture folder/path field (Teams view, condition asking) | field | Placeholder "Full path of the folder" or "Full path of the picture" | — | more | Same window | 0 → 0 |
| Team picture confirm | button | "Use this path" | suite_team_replace, suite_team_export | keep | Same window | 0 → 0 |
| Team picture Close | button | "Close" | — | more | Same window | 0 → 0 |
| Tuner save/load path field (Tuner page, condition typing) | field | Placeholder "Full path to a folder" (save) or "Full path to a tuning file (.json)" (load) | — | more | Same window | 0 → 0 |
| Tuner path confirm | button | "Use this path" | suite_tuner_save, suite_tuner_load | keep | Same window | 0 → 0 |
| Tuner path Close | button | "Close" | — | more | Same window | 0 → 0 |
| Package folder path field (Package page, condition FolderRow typing) | field | Placeholder "Full path to the folder"; aria-label "{label} full path" | — | more | Same window | 0 → 0 |
| Package folder confirm | button | "Use this path" | suite_setting | keep | Same window | 0 → 0 |
| Package folder Close | button | "Close" | — | more | Same window | 0 → 0 |
| Package inspect path field (Package page, condition inspectTyping) | field | Placeholder "Full path to a .cimspkg package" | — | more | Same window | 0 → 0 |
| Package inspect confirm | button | "Inspect this package" | suite_pkg_inspect | keep | Same window | 0 → 0 |
| Package inspect Close | button | "Close" | — | more | Same window | 0 → 0 |

## Calls by name

Every call returned by `overtime_roster.app.registry.calls()` exactly once. The part column is the part in `registry.PARTS`; the last column names a page or window and the row item that uses it (or marks that no page calls it).

| Call | Part | Where it is used |
|---|---|---|
| ages_apply | ages | Page: Patch - Apply ages button |
| ages_back | ages | Page: Patch - Back to real birth dates button |
| ages_check | ages | Page: Patch - Check ages button |
| answer | shell | Window: Question - Question buttons |
| appupdate_cancel | appupdate | Shell - Update cancel button (HelpBar) (also Window: About) |
| appupdate_check | appupdate | Shell - Update check button (HelpBar) (also Window: About) |
| appupdate_install | appupdate | Shell - Update to {latest} button (HelpBar) (also Window: About) |
| edits_open | save | Shell - My edits button (also Window: My edits) |
| edits_redo | save | Window: My edits - Redo button |
| edits_undo | save | Window: My edits - Undo the last one button |
| edits_undo_to | save | Window: My edits - Undo back to here / Undo button |
| franchise_change | franchise | Window: Change player (franchise) - Problem note |
| franchise_drop_change | franchise | Page: Roster - Franchise view - Button "Undo" (per change) |
| franchise_export | franchise | Page: Roster - Franchise view - Button "Export CSV..." (only when a save is loaded) (also Window: Export to CSV) |
| franchise_list | franchise | Page: Roster - Franchise view - Field "Franchise save" (when there are saves) |
| franchise_open | franchise | Page: Roster - Franchise view - Field "Franchise save" (when there are saves) |
| franchise_pick_club | franchise | Page: Roster - Franchise view - Field "Club" (only when a save is loaded) |
| franchise_rows | franchise | Page: Roster - Franchise view - Franchise players table |
| franchise_save_copy | franchise | Window: Save as a copy - Problem note |
| franchise_search | franchise | Page: Roster - Franchise view - Search box |
| franchise_view | franchise | Page: Roster - Mode switch (also Page: Roster - Franchise view) |
| lines_apply | lines | Page: Lines - Apply button (footer, primary) |
| lines_deal | lines | Page: Lines - Deal all lines again button (not b.can_repair, full, b.can_deal) |
| lines_fill | lines | Page: Lines - Fill from Daily Faceoff button (footer, when s.can_fill) |
| lines_letter | lines | Page: Lines - Letters list (when s.page === 'letters') |
| lines_page | lines | Page: Lines - Page switcher (when s.shown) |
| lines_repair | lines | Page: Lines - Repair lines button (b.can_repair; caution button, small when not full) |
| lines_set | lines | Page: Lines - Player list (on any page except the letters page) |
| lines_slot | lines | Page: Lines - Slot button (one per slot in each unit) |
| lines_undo | lines | Page: Lines - Take back my lines button (footer) |
| assistant_open | assistant | Tools menu on every page - Assistant |
| assistant_close | assistant | Window: Assistant - Close button |
| assistant_test | assistant | Window: Assistant - Test |
| terminal_get | assistant | Window: Assistant - Download |
| terminal_start | assistant | Window: Assistant - Open |
| helper_ask | assistant | Page: Suite - Tuner - Help me tune; Page: Suite - Teams & DB - Design with AI (only once the terminal was set up) |
| helper_look | assistant | Page: Suite - Tuner and Teams & DB - on showing, looks whether the terminal was set up (local files only) |
| terminal_pi | assistant | Window: Assistant - Get pi, Update pi |
| terminal_pi_check | assistant | Window: Assistant - Check again |
| terminal_pi_page | assistant | Window: Assistant - Open pi's page |
| terminal_signout | assistant | Window: Assistant - Sign out |
| painter_save | assistant | Window: Assistant - Picture service, Save |
| painter_forget | assistant | Window: Assistant - Picture service, Remove |
| assistant_skills | assistant | Window: Assistant - Guides for it |
| design_open_folder | design | Window: Drafts - Open the folder |
| drafts_open | drafts | Tools menu on every page - Drafts |
| drafts_close | drafts | Window: Drafts - Close button |
| drafts_look | drafts | Looked at again when the window comes to the front |
| drafts_pick | drafts | Window: Drafts - a draft in the list |
| drafts_rows | drafts | Window: Drafts - the changes of a draft |
| drafts_use | drafts | Window: Drafts - Use these |
| drafts_delete | drafts | Window: Drafts - Delete |
| logs_close | logs | Window: Logs - Close button |
| logs_folder | logs | Window: Logs - Open folder button |
| logs_open | logs | Shell - Logs header button |
| logs_summary | logs | Window: Logs - Copy summary button |
| logs_zip | logs | Window: Logs - Save as one zip button |
| mods_apply | mods | Page: Mods - Install mod / Install ticked |
| mods_cancel | mods | Page: Mods - Scanning Cancel |
| mods_check | mods | Page: Mods - Check game / Game checked |
| mods_choose | mods | Page: Mods - Content type checkboxes |
| mods_even_portraits | mods | Page: Mods - Even out player portraits |
| mods_import | mods | Page: Mods - Use this package |
| mods_open_backup | mods | Page: Mods - Open backup folder |
| mods_pick | mods | Page: Mods - Choose mod package… |
| mods_revert | mods | Page: Mods - Revert to stock |
| mods_scan | mods | Page: Mods - Scan package |
| newjersey_apply | newjersey | Window: Drafts - Add it to the game |
| newjersey_check | newjersey | Window: Drafts - Which jersey and team |
| newjersey_close | newjersey | Window: Drafts - Cancel |
| newjersey_gear | newjersey | Window: Drafts - Gloves and helmet |
| newjersey_open | newjersey | Window: Drafts - Put it in the game… |
| newjersey_outfits | newjersey | Window: Drafts - Team and outfit to swap |
| newjersey_read | newjersey | Window: Drafts - Read the jerseys |
| newjersey_swap_check | newjersey | Window: Drafts - Team and outfit to swap |
| newplayer_make | newplayer | Window: New player - General problems note |
| newplayer_options | newplayer | Window: New player - Field "Position" |
| newplayer_try | newplayer | Window: New player - Field "First name" |
| open_error_log | shell | Window: Details - Error log button |
| open_link | shell | Window: About - Open page button (also Window: {build label}: what is new) |
| open_path | shell | Page: Setup - Open folder button |
| patch_auto | patch | Page: Patch - Daily auto-check switch |
| patch_cancel | patch | Page: Patch - Build Cancel button |
| patch_check | patch | Page: Patch - Game builds Check button |
| patch_notes | patch | Page: Patch - What is new button (also Window: {build label}: what is new) |
| patch_repair | patch | Page: Patch - Put the files back button |
| patch_rollback | patch | Page: Patch - Roll back button |
| patch_update | patch | Page: Patch - Update to newest button (also Window: {build label}: versions on GitHub) |
| patch_versions | patch | Page: Patch - Versions button (also Window: {build label}: versions on GitHub) |
| pick_folder | shell | Window: Set up the Tallcedar-native build - Another folder button (also Page: Patch) |
| prospectupdate_apply | prospectupdate | Page: Patch - Prospects Apply button |
| prospectupdate_board | prospectupdate | Page: Patch - Order real prospects checkbox |
| prospectupdate_cancel | prospectupdate | Page: Patch - Prospects Cancel button |
| prospectupdate_check | prospectupdate | Page: Patch - Check prospects button |
| prospectupdate_csv | prospectupdate | Page: Patch - Add/Change CSV folder button |
| prospectupdate_save_file | prospectupdate | no page caller (registered in `registry.py`, no page JavaScript call) |
| prospectupdate_templates | prospectupdate | Page: Patch - Save CSV templates button |
| prospectupdate_toggle | prospectupdate | Page: Patch - Enable prospects update switch |
| prospectupdate_undo | prospectupdate | Page: Patch - Undo prospects edit button |
| prospectupdate_use_file | prospectupdate | no page caller (registered in `registry.py`, no page JavaScript call) |
| putback_apply | putback | Window: Putback notice - Put back button (also Page: Mods) |
| putback_cancel | putback | Window: Putback notice - Cancel button (also Page: Mods) |
| putback_drop | putback | Window: Putback notice - Leave them off / OK button (also Page: Mods) |
| rail_league | rail | Shell - League select |
| rail_step | rail | Shell - Alt+Up / Alt+Down team shortcut |
| rail_team | rail | Shell - Teams listbox |
| roster_apply | roster | Page: Roster - Button "Apply" |
| roster_check | roster | Window: Check roster - Loading note |
| roster_chips | roster | Page: Roster - Players table |
| roster_franchise_fix | roster | Window: Check roster - Button "Make Franchise-ready" |
| roster_pick | roster | Page: Roster - Players table |
| roster_rows | roster | Page: Roster - Players table |
| roster_search | roster | Page: Roster - Search box |
| roster_show | roster | Window: Check roster - Button "Go there" |
| roster_typed | roster | Page: Roster - Field "First name" |
| roster_undo | roster | Page: Roster - Button "Undo my edit" |
| roster_utah_colours | roster | Page: Roster - Button "Utah colours" |
| roster_warm | roster | Page: Roster - Search box |
| rosters_open | save | Page: Setup - Roster list (also Page: Patch) |
| rosters_refresh | save | no page caller (registered in `registry.py`, no page JavaScript call) |
| rosterupdate_apply | rosterupdate | Page: Patch - Apply button |
| rosterupdate_cancel | rosterupdate | Page: Patch - Cancel button (running) |
| rosterupdate_check | rosterupdate | Page: Patch - Header Check again button |
| rosterupdate_club | rosterupdate | Page: Patch - Club checkbox |
| rosterupdate_list | rosterupdate | Page: Patch - Club name button (also Window: {club name}: {n} change(s)) |
| rosterupdate_mode | rosterupdate | Page: Patch - Patch mode segmented |
| rosterupdate_option | rosterupdate | Page: Patch - Part row switch |
| rosterupdate_pick | rosterupdate | Window: {club name}: {n} change(s) - Per-change checkbox |
| rosterupdate_ratings | rosterupdate | Page: Patch - See every player's overalls button (also Window: Ratings Model (MoneyPuck.com + NHL Edge + NHL.com + AHL stats)) |
| rosterupdate_run | rosterupdate | Page: Patch - Update & save button |
| rosterupdate_save_file | rosterupdate | Page: Patch - Save this update as a file button |
| rosterupdate_take | rosterupdate | Page: Patch - Change it checkbox |
| rosterupdate_undo | rosterupdate | Page: Patch - Undo the update button |
| rosterupdate_use_file | rosterupdate | Page: Patch - Use an update file button |
| save | save | Shell - Save button (also Page: Patch) |
| save_mode | save | Shell - Save mode segmented control (also Page: Patch) |
| save_name | save | Shell - New roster name field (also Page: Patch) |
| setup_auto | setup | Page: Setup - Auto folder button |
| setup_build | setup | Page: Setup - Build picker |
| setup_copy | setup | Window: Copy to another build - Copy button |
| setup_copy_targets | setup | Window: Copy to another build - Error or blocked warning |
| setup_download | setup | Page: Setup - Download build button |
| setup_find | setup | Page: Setup - Find game... button |
| setup_find_set | setup | Page: Setup - Find game... button |
| setup_franchise_put | setup | Page: Setup - Put back button |
| setup_hide_play | setup | Page: Setup - Hide Overtime switch |
| setup_input | setup | Window: Controllers - Loading text (also Window: Keyboard) |
| setup_input_save | setup | Window: Controllers - Apply button (also Window: Keyboard) |
| setup_look | setup | Page: Setup - Automatic look |
| setup_pad_colour | setup | Page: Setup - Battery colour inputs |
| setup_pads | setup | Page: Setup - Battery lines |
| setup_perf | setup | Page: Setup - F9 overlay switch |
| setup_play | setup | Shell - Play NHL 24 button |
| setup_refresh | setup | Page: Setup - Check again button |
| setup_render | setup | Page: Setup - Render resolution control |
| setup_set | setup | Page: Setup - Output size control |
| setup_settings | setup | Window: Game settings - Loading text |
| setup_settings_save | setup | Window: Game settings - Apply button |
| setup_utah | setup | Page: Setup - Apply Utah update button |
| setup_utah_check | setup | Page: Setup - Check Utah colours button |
| setup_utah_restore | setup | Page: Setup - Restore stock Utah files button |
| setup_vram | setup | Window: Set up the Tallcedar-native build - Set it up button |
| setup_vram_gc | setup | Page: Setup - Memory fix switch |
| setup_weaker | setup | Page: Setup - Settings for a weaker PC button |
| setup_weaker_undo | setup | Page: Setup - Put my settings back button |
| sheets_apply | sheets | Window: Import spreadsheet - Apply button |
| sheets_close | sheets | Window: Import spreadsheet - Button "Cancel" |
| sheets_export | sheets | Page: Roster - Button "Export to spreadsheet" (also Window: Export/Import spreadsheet path) |
| sheets_import | sheets | Page: Roster - Button "Import spreadsheet" |
| sheets_import_path | sheets | Window: Export/Import spreadsheet path - Problem note |
| strategy_apply | strategy | Page: Strategy - Apply button (footer, primary) |
| strategy_hidden | strategy | Page: Strategy - Show hidden values checkbox (footer, when s.hidden_count > 0) |
| strategy_set | strategy | Page: Strategy - Choice: the one before (r.kind === 'choice') |
| strategy_undo | strategy | Page: Strategy - Take back my strategies button (footer) |
| studio_delete | studio | Page: Suite - Jerseys - Delete a design |
| studio_load | studio | Page: Suite - Jerseys - Start or go on |
| studio_picture | studio | Page: Suite - Jerseys - Picture… |
| studio_save | studio | Page: Suite - Jerseys - Layers |
| studio_use | studio | Page: Suite - Jerseys - Use it… |
| suite_cancel | suite | Page: Suite - Game - Cancel (condition u.busy, strip) (also Page: Suite - Mods & restore) |
| suite_centerice_apply | suite | Page: Suite - Center Ice - Apply to this game |
| suite_centerice_build | suite | Page: Suite - Center Ice - Rebuild result (condition u.can.build) |
| suite_centerice_export | suite | Page: Suite - Center Ice - Export PNG… |
| suite_centerice_fetch | suite | Page: Suite - Center Ice - Fetch from TheFaceoff.net |
| suite_centerice_link | suite | Page: Suite - Center Ice - Link field |
| suite_centerice_path | suite | Page: Suite - Center Ice - Use this picture (also Window: Suite path/save dialog) |
| suite_centerice_pick | suite | Page: Suite - Center Ice - From file… |
| suite_centerice_slot | suite | Page: Suite - Center Ice - Slot select (also Page: Suite - Teams & DB) |
| suite_centerice_undo | suite | Page: Suite - Center Ice - Undo last change |
| suite_centerice_verify | suite | Page: Suite - Center Ice - Verify all vs template |
| suite_change_restore | changes | Page: Suite - Mods & restore - Change Restore |
| suite_db_close | suite | Page: Suite - Teams & DB - Close database (condition source.kind not none) |
| suite_db_copy_five | suite | Page: Suite - Teams & DB - Copy roster tables to the other four (condition can.copy_five) |
| suite_db_export_csv | suite | Page: Suite - Teams & DB - Export CSV… (also Window: Suite path/save dialog) |
| suite_db_filter | suite | Page: Suite - Teams & DB - Table filter field |
| suite_db_import_csv | suite | Page: Suite - Teams & DB - Import CSV… (also Window: Suite path/save dialog) |
| suite_db_open | suite | Page: Suite - Teams & DB - Open game database (also Window: Suite path/save dialog) |
| suite_db_pick | suite | Page: Suite - Teams & DB - Open .db file… |
| suite_db_pick_meta | suite | Page: Suite - Teams & DB - Pick meta XML… (also Window: Suite path/save dialog) |
| suite_db_revert | suite | Page: Suite - Teams & DB - Revert |
| suite_db_save | suite | Page: Suite - Teams & DB - Save… |
| suite_db_set | suite | Page: Suite - Teams & DB - Row field editable value (condition not readonly) |
| suite_db_table | suite | Page: Suite - Teams & DB - Tables list |
| suite_jerseys_add | suite | Page: Suite - Jerseys - Add ticked jerseys (N) (condition total.new > 0) |
| suite_jerseys_export | suite | Page: Suite - Jerseys - Picture Export (also Window: Suite path/save dialog) |
| suite_jerseys_give | suite | Window: Add this jersey to a team - Add |
| suite_jerseys_match | jerseys | Page: Suite - Jerseys - Match the game's jerseys (condition total.new 0 and old) |
| suite_jerseys_pick | suite | Page: Suite - Jerseys - Jersey cards |
| suite_jerseys_read | suite | Page: Suite - Jerseys - Read the game's jerseys (condition state idle and game) |
| suite_jerseys_remove | suite | Page: Suite - Jerseys - Remove from this team (condition status own) |
| suite_jerseys_replace | suite | Page: Suite - Jerseys - Picture Replace (also Window: Suite path/save dialog) |
| suite_jerseys_restore | suite | Page: Suite - Jerseys - Picture Restore (condition f.changed) |
| suite_jerseys_team | suite | Page: Suite - Jerseys - Unused button |
| suite_jerseys_tick | suite | Page: Suite - Jerseys - Jersey Add checkbox (condition j.status is new) |
| suite_mods_apply | suite | Page: Suite - Mods & restore - Apply mod list to game |
| suite_mods_delete | suite | Page: Suite - Mods & restore - Mod Delete |
| suite_mods_open_backup | suite | Page: Suite - Mods & restore - Open backup folder |
| suite_mods_restore_stock | suite | Page: Suite - Mods & restore - Restore stock game… |
| suite_mods_undo | suite | Page: Suite - Mods & restore - Undo last change |
| suite_open_folder | suite | Page: Suite - Game - Open backup folder (also Page: Suite - Settings) |
| suite_page | suite | Page: Suite - Game - Sub-navigation page buttons (all Suite pages) (also Page: Suite - Textures, Page: Suite - Jerseys, Page: Suite - Teams & DB) |
| suite_pick_setting | suite | Page: Suite - Settings - Oodle Choose… |
| suite_pkg_build | suite | Page: Suite - Package - Build package… |
| suite_pkg_inspect | suite | Page: Suite - Package - Choose a package… (also Window: Suite path/save dialog) |
| suite_pkg_open | suite | Page: Suite - Package - Open output folder (condition build done) |
| suite_pkg_pick | suite | Page: Suite - Package - Modded folder Choose… |
| suite_refresh | suite | Page: Suite - Game - Check game / Game checked |
| suite_scorebug_apply | suite | Page: Suite - Scorebug - Write to game / Restore EA default / Write it again |
| suite_scorebug_colour | suite | Page: Suite - Scorebug - Colour row (per team) |
| suite_scorebug_pack_export | suite | Page: Suite - Scorebug - Export pack… (also Window: Suite path/save dialog) |
| suite_scorebug_pack_import | suite | Page: Suite - Scorebug - Import this pack (also Window: Suite path/save dialog) |
| suite_scorebug_pack_pick | suite | Page: Suite - Scorebug - Import pack… |
| suite_scorebug_preview | suite | Page: Suite - Scorebug - Power play checkbox |
| suite_scorebug_read | suite | Page: Suite - Scorebug - Read from game |
| suite_scorebug_reset | suite | Page: Suite - Scorebug - Reset to defaults |
| suite_scorebug_set | suite | Page: Suite - Scorebug - Setting row control: Flag (per Flag item) |
| suite_scorebug_style | suite | Page: Suite - Scorebug - Style select |
| suite_scorebug_teams | suite | Page: Suite - Scorebug - Away team select |
| suite_setting | suite | Page: Suite - Settings - Oodle Clear (also Page: Suite - Textures, Page: Suite - Package, Window: Suite path/save dialog) |
| suite_team_colours | teams | Page: Suite - Teams & DB - Save colours |
| suite_team_design | teams | Page: Suite - Teams & DB - Design it yourself, Design them all |
| suite_team_export | teams | Page: Suite - Teams & DB - Export… (also Window: Suite path/save dialog) |
| suite_team_pick | teams | Page: Suite - Teams & DB - Team list (condition ready) |
| suite_team_read | teams | Page: Suite - Teams & DB - Team Read again aside (condition ready, card aside) |
| suite_team_replace | teams | Page: Suite - Teams & DB - Replace… (also Window: Suite path/save dialog) |
| suite_team_restore | teams | Page: Suite - Teams & DB - Restore |
| suite_tex_add_mod | suite | Page: Suite - Textures - Add to mod list |
| suite_tex_browse | suite | Page: Suite - Textures - Texture search field |
| suite_tex_clear | suite | Page: Suite - Textures - Replacement Clear |
| suite_tex_design | suite | Page: Suite - Textures - Design it yourself |
| suite_tex_export | suite | Page: Suite - Textures - Export PNG… (also Window: Suite path/save dialog) |
| suite_tex_layer | suite | Page: Suite - Textures - Layer field (condition picked.slices > 1) |
| suite_tex_list | suite | Page: Suite - Textures - Scan again (condition scan.state is ready, card aside) (also Page: Suite - Jerseys) |
| suite_tex_pick | suite | Page: Suite - Textures - Texture pictures grid |
| suite_tex_replace_path | suite | Page: Suite - Textures - Use this picture (also Window: Suite path/save dialog) |
| suite_tex_replace_pick | suite | Page: Suite - Textures - Choose replacement… |
| suite_tuner_apply | tuner | Page: Suite - Tuner - Apply |
| suite_tuner_list | tuner | Page: Suite - Tuner - Tuner search field |
| suite_tuner_load | tuner | Page: Suite - Tuner - Tuner Use this path (also Window: Suite path/save dialog) |
| suite_tuner_open | tuner | Page: Suite - Tuner - Reading states (condition unread or reading) |
| suite_tuner_preset | tuner | Page: Suite - Tuner - Preset Take out (condition p.part > 0) |
| suite_tuner_reset | tuner | Page: Suite - Tuner - Tuner row Reset (condition row.changed) |
| suite_tuner_reset_all | tuner | Page: Suite - Tuner - Reset all |
| suite_tuner_save | tuner | Page: Suite - Tuner - Tuner Use this path (also Window: Suite path/save dialog) |
| suite_tuner_set | tuner | Page: Suite - Tuner - Tuner row bool toggle (condition kind bool) |
| suite_update_apply | suite | Page: Suite - Game - Install update (not-installed branch) |
| suite_update_check | suite | Page: Suite - Game - Check update (not-installed branch) |
| suite_update_pick | suite | Page: Suite - Game - Choose PKG… (also Window: Suite path/save dialog) |
| suite_update_rollback | suite | Page: Suite - Game - Roll back update (installed branch) |
| tab | shell | Shell - L1 keycap |
| trade_club | trade | Window: Move / trade - Leaves side player list (also Window: New player) |
| trade_clubs | trade | Window: Move / trade - League select (ro-to) (also Window: New player) |
| trade_leagues | trade | Window: Move / trade - League select (ro-to) (also Window: New player) |
| trade_make | trade | Window: Move / trade - Main action button (also Window: Release player) |
| trade_try | trade | Window: Move / trade - Trial working note (also Window: Release player) |

## Ten things players do most

Presses are counted from the app open with the build already set up and a roster open (the normal ready state), except Play and Update the app, which need only the build or the app open. One press is one click or tap on a tab, button, switch, row or field pick, including a pick in a system file window, and one press on a page-bar dropdown or Tool item; opening a dropdown to choose an item counts as one press for the item. Typing text, pressing Enter and waiting are not counted as presses. If a step needs a precondition the path says so. Paths name the controls as they read on screen.

| Task | Presses | Today's path |
|---|---:|---|
| Play | 1 | `Play NHL 24` in the header on any page. |
| Update the roster | 2 | `Patch` tab -> `Update & save` (one step: check, apply the ticked changes and save the roster). The main `Update` button does the same in four presses: `Update` -> `Apply N changes` -> `Save`. |
| Add prospects | 5 | `Patch` tab -> `Enable prospects update` switch -> `Check prospects` -> `Apply N changes` -> `Save`. |
| Change a player | 5 | `Roster` tab -> pick a player row -> pick a different option in a card field (for example Position) -> `Apply` -> `Save`. |
| Lines | 5 | `Lines` tab -> pick a place slot -> pick a player in the list -> `Apply` -> `Save`. |
| Install a package | 6 | `Mods` tab -> `Choose mod package…` -> pick the `.cimspkg` in the file window -> `Scan package` -> `Install mod` (or `Install ticked`) -> `Install` in the question dialog. |
| Change a jersey or logo | 7 | `Suite` tab -> `Jerseys` sub-nav -> `Read the game's jerseys` -> pick a jersey card -> `Replace` -> pick the picture in the file window -> `Replace` in the question dialog. (The same route through `Suite` -> `Center Ice` -> `From file…` -> `Use this picture` -> confirm changes a centre-ice logo.) |
| Scorebug | 5 | `Suite` tab -> `Scorebug` sub-nav -> pick a style in the Style list (for example ESPN+) -> `Write to game` -> confirm in the question dialog. |
| Tune | 4 | `Suite` tab -> `Tuner` sub-nav -> change one setting (toggle, slider or number) -> `Apply`. |
| Update the app | 2 | `Check for updates` in the header -> `Update to vX.Y.Z` when it is offered (the app downloads, replaces only the exe and starts again). |

Notes on these counts as the pages stand today: the Patch main `Update` ladder (`Update` -> `Apply N changes` -> `Save`) is the front route, `Update & save` stands beside it, prospects have their own switch below, and `Choose what` keeps each part; the Roster tab has a separate `New player...` window for making a new player; Suite pages all start from the Suite tab (their look and dropdowns come in 07); and the Save bar is on the team pages, so the Patch `Save` press is the Save control in the Update card (or the Save bar on Roster, Lines or Strategy).

## Before pictures

Every picture is 1440x900, made from made-up data only, and appears twice: in `releases/0.2.0/01_inventory/output/shots/before/` and as a byte-identical copy in `releases/0.2.0/before/` (checked by SHA-256 when copied).

| Picture | What it shows |
|---|---|
| `lines.png` | Lines tab, even strength. |
| `mods.png` | Mods tab, no package picked. |
| `patch.png` | Patch tab, as opened with a roster open. |
| `roster-franchise.png` | Roster tab with the Franchise view selected. |
| `roster.png` | Roster tab, team scope. |
| `setup-boost.png` | Setup tab scrolled to Boost performance. |
| `setup.png` | Setup tab, top of the page (made-up hilals build and open roster). |
| `strategy.png` | Strategy tab. |
| `suite-centerice.png` | Suite - Center Ice. |
| `suite-game.png` | Suite - Game. |
| `suite-jerseys.png` | Suite - Jerseys before reading. |
| `suite-mods.png` | Suite - Mods & restore. |
| `suite-package.png` | Suite - Package. |
| `suite-scorebug.png` | Suite - Scorebug. |
| `suite-settings.png` | Suite - Settings. |
| `suite-teams.png` | Suite - Teams & DB. |
| `suite-textures.png` | Suite - Textures. |
| `suite-tuner.png` | Suite - Tuner. |
| `window-about.png` | About window. |
| `window-check-roster.png` | Check roster window. |
| `window-controllers.png` | Controllers window. |
| `window-copy-roster.png` | Copy to another build window. |
| `window-export-spreadsheet.png` | Export to spreadsheet path window. |
| `window-franchise-change-player.png` | Change player window in the Franchise view. |
| `window-franchise-export-csv.png` | Export to CSV window. |
| `window-franchise-save-copy.png` | Save as a copy window in the Franchise view. |
| `window-game-settings.png` | Game settings window. |
| `window-import-spreadsheet.png` | Import spreadsheet path prompt window. |
| `window-import-spreadsheet-preview.png` | Import spreadsheet preview window (made-up import data). |
| `window-keyboard.png` | Keyboard window. |
| `window-logs.png` | Logs window. |
| `window-move-trade.png` | Move / trade window. |
| `window-my-edits.png` | My edits window. |
| `window-new-player.png` | New player window. |
| `window-release.png` | Release window. |
| `mods-putback.png` | Mods tab with the PutBack card (made-up putback data). |
| `setup-native.png` | Setup tab with the made-up Tallcedar-native build current. |
| `suite-settings-typed.png` | Suite - Settings with one typed-path row open. |
| `window-add-jersey-to-team.png` | Add this jersey to a team window (made-up jersey list). |
| `window-details.png` | Details drawer. |
| `window-patch-club-changes.png` | Patch club changes window (made-up changes). |
| `window-patch-ratings-model.png` | Ratings Model window (made-up ratings plan). |
| `window-patch-versions.png` | Patch versions on GitHub window (made-up releases). |
| `window-patch-what-is-new.png` | Patch what is new window (made-up release notes). |
| `window-question.png` | Question dialog, opened by Deal all lines again. |
| `window-setup-tallcedar.png` | Set up the Tallcedar-native build window (made-up native build). |

### Not pictured separately

- The Windows file and folder pickers themselves are system dialogs, not page elements, so they are outside these browser pictures. The typed-path rows the pages show in their place are represented by `suite-settings-typed.png`; the other Suite pages use the same `Typed` row, and the Patch update-file prompts are browser prompt dialogs.
- The Tallcedar-native setup, suite update, and package states that need a real install or a real game folder were not photographed; the made-up Tallcedar-native build shows the setup window, and the made-up suite jersey list shows the Add this jersey window.
- Putback, patch notes/versions/club changes, the Ratings Model and the import preview are shown with made-up backend data in `mods-putback.png`, `window-patch-what-is-new.png`, `window-patch-versions.png`, `window-patch-club-changes.png`, `window-patch-ratings-model.png` and `window-import-spreadsheet-preview.png`; the normal pages are the other pictures.
- No real game, save, emulator or exe was started or read for these pictures.
