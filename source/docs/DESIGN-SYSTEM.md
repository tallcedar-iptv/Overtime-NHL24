# Design system (from 0.2.0, the second look)

This is the look of `mockup-3/`, agreed on 2026-12-29. Every page follows this file; it replaces the old console-shelves rules and wins over earlier design rules. The mockup pictures are the reference; its names and numbers are samples and `source/docs/UI-INVENTORY.md` decides what a page holds. No menu leads only to another menu: Cross on a Home row does it at once, Right goes to the settings beside it, and tabs reach pages.

## Page frame
The window fills the screen, never below 940 x 640. The ground is one calm gradient: `linear-gradient(115deg, var(--g1) 0, var(--g2) 45%, var(--g3) 100%) fixed`, with no drawing, glow, blur or moving background. Top to bottom: header with puck mark, OVERTIME wordmark, build and roster, `Check for updates`, and `Play NHL 24` on every page; page bar with that page's dropdowns and Tools; scrollable stage; quiet save bar when edited; bottom command shelf. The stage pads with `clamp(20px, 3.4vw, 56px)` and uses two columns (about 1.2fr / 1fr, gap `clamp(22px, 3vw, 48px)`). Home shows the puck large, or `original-wide-no-terminal.png` when the build is TallCedar. Mods and Suite keep their pages until 07, inside this frame.

## Navigation
The bottom shelf carries eight tabs in this order: Home, Settings, Patch, Roster, Lines, Strategy, Mods, Suite. The active tab is a solid teal block with `#02191C` text; the others are white. L1 and R1 glyphs sit at the ends. Suite's ten subpages sit in a row at the top, active one a white block with dark text; Roster and Franchise use the same row. Each page has at most three dropdowns: main opens with L2, second with R2, Tools with Options. Every dropdown shows its button; a button never does two things on one page. Tools holds the page's `more` items, then Logs, About, Error log and Open backups folder. The footer has status left and hints right. Every page is one tab step away.

## Controller
| Button | Does |
|---|---|
| D-pad, left stick | moves the highlight in reading order; left and right change a stepped or slider setting |
| Cross | selects, opens a fold or dropdown item |
| Circle | back: closes a dropdown, leaves a dialog, or backs out |
| L1, R1 | the tab before, the tab after |
| Right stick, left and right | the next page inside a tab: Suite's ten, Roster and Franchise |
| Right stick, up and down | moves through a long list faster |
| L2 | the page's main dropdown: Team, Build, What to patch, Group |
| R2 | the second dropdown: Show, Lines, Presets, Roster |
| Options | Tools |
| Square | Save; on the Tuner, Apply |
| Triangle | focuses search |

Keyboard mirrors this: arrows, Enter, Esc, Q/E, Z/C/O, S, T, comma/full stop. A PlayStation pad shows L2, R2, Options, Square, Triangle; an Xbox pad shows LT, RT, Menu, X, Y. Only `standard` mapping is read. A dropdown stays inside the window, closes on Circle/Esc and returns focus. Focus is only drawn during pad or keyboard use. Nothing dangerous happens on one press. On the highlighted 3D jersey, left/right turn it, up/down leave it.

## Brand and art
Overtime's mark is the puck from Alexander's own art (`material/brand/original-puck.png`, copied byte for byte to `web/brand/puck.png`), left of the uppercase wordmark on every page. Home shows the puck large unless the build is TallCedar, when it shows `material/brand/original-wide-no-terminal.png` (copied to `web/brand/tallcedar-wide.png`). Never redraw it; do not use the redrawn `tallcedar-icon`, `tallcedar-badge` or `tallcedar-wide` files. The puck clock is gone from header, window, taskbar, exe, installer and README. The icon crops close so the puck fills the width at 16 to 32 px, checked at real size. The splash uses the puck and OVERTIME from the same art. The 3D jersey viewer (`web/js/tabs/jersey-view.js`) stays exactly as it is: the game's model, drag and wheel, Front, Side, Back, name and number, for every jersey it shows today; only the frame and buttons round it change, and it keeps at least the room it has now.

## List
Tables and long lists fill their block. The table head is a purple bar with white bold caps; rows sit on a `#FFFFFF1C` line. Columns line up, numbers right aligned. The picked row has a white bar left and bold text, never colour alone. Long lists group under filled section heads; short rows stay short. Search is the only white field above the list: magnifier left, Triangle glyph right. Tables scroll inside their block and never widen the page or hide a column at 940. Every row is reachable by pad and keyboard.

## Row
A row is a real `button` or list row: label left, value or status right, one line, `#FFFFFF1C` rule below. Setting rows show `◂`/`▸`; plain rows do not. Long help is beside the list or behind `Details`. An unusable row is disabled or says why in a few words. Words follow `UI-INVENTORY.md`.

## Button
One main action per page or card: a white block with `#1B1A30` bold caps. The header play button is a white block; the highlighted Home row is solid teal with `#02191C` text. Other actions and dropdown triggers are dark raised blocks (`rgba(0, 0, 0, .20)`), quiet actions raised links, folds `rgba(0, 0, 0, .08)` turning `rgba(0, 0, 0, .20)` when open, with `+`/`–` right. Disabled is 45% opacity. No purple button; teal means press, picked or focused only. Focus makes a control solid teal with `#02191C` text and no outline.

## Switch
A small pill on the right of the row: dark when off, white track with a knob in the theme head colour when on. The label says what it switches and the row carries the state, so it is never colour alone. Use a real `button role="switch" aria-checked="true|false"` with Space or Enter toggling it. A switch inside a compact row keeps the same look.

## Dialog
Use the existing `Modal` part. Dialogs are only a choice, confirmation or short path/file prompt. The dim is flat dark `rgba(6, 7, 13, .7)`, no blur. The card is a filled block with purple head, `--deep` body, 8px corners, max 520px (wide 760px), no shadow. Title white bold caps; one short sentence plus controls; buttons bottom-right, cancel left, main action right. Destructive uses the bad colour with its own word and asks first. Escape closes; focus stays inside and returns to its opener.

## Cards and wells
A section is a filled block: `#FFFFFF12` body, purple head (`--head`) with white bold caps, 12px gap below. Detail columns stack the same blocks, name and big value at top, folds below. No floating cards, shadows, outlines round blocks or glows. Folds show `+`/`–`. The main action never hides behind the bottom shelf; columns scroll inside the stage. A warning that protects a save stays visible, never in a closed fold.

## Colours
| Theme | g1 | g2 | g3 | head | deep |
|---|---|---|---|---|---|
| Purple (default) | `#6A2FA3` | `#43237F` | `#2A2466` | `#7A45BD` | `#1F1548` |
| Blue | `#2F55A8` | `#213D85` | `#1B2B63` | `#4467C4` | `#111F4A` |
| Teal | `#14707A` | `#13505F` | `#143A4D` | `#1A7480` | `#0A2A36` |

`body[data-c="0"]` is Purple, `"1"` Blue, `"2"` Teal; `App colour` in Settings chooses, remembers and changes it at once. Other colours stay: teal `#1FE3DF` with ink `#02191C`; text `#FFFFFF`; dark on white `#1B1A30`; line `#FFFFFF38`; row line `#FFFFFF1C`; raised `rgba(0, 0, 0, .20)`; filled `#FFFFFF12`; warning `#F8C53A`; bad `#FF5A6A`; good `#3DD68C`. White text is at least 4.5:1 on `g1`, `g2`, `g3`, `head`, `deep`, filled blocks and raised blocks; ink on teal at least 4.5:1. Warning, bad and good carry a word, sign or `!`, never colour alone.

## Sizes
Minimum window 940 x 640. Header 58px; page bar 20px; section head 1.05em; body `clamp(16px, 1.3vw, 21px)` at 600; headings 1.9em at 800; Home rows `clamp(38px, 4.1vw, 66px)`, lit row `clamp(46px, 5vw, 80px)`. Ordinary text 14px minimum; tabs and keycaps 10.5px minimum. Controls 32px high (24px compact). Tabs Archivo 800 `clamp(11.5px, .95vw, 15px)`; Suite subpages `clamp(10.5px, .84vw, 13.5px)`. No radii on blocks, arrows or rows; dropdowns and dialogs 8px, white fields 4px. No borders round blocks.

## Spacing
Use the mockup's rhythm: header padding `18px var(--pad) 0`; page bar `12px var(--pad) 8px`; stage `0 var(--pad) 8px`; section gaps 12px; row padding `.27em .45em` (`.6em` inside a section); folds and buttons `padding .32em .7em`; row gaps `clamp(22px, 3vw, 48px)` between page columns. Do not add arbitrary margins. At 940 the side pad shrinks with `--pad` and text stays readable.

## Focus
While a pad or keyboard is in use, the focused control becomes a solid teal block with `#02191C` text; on a white search field the field turns teal too. Rows and tabs the player picked keep the whites in the list rules (white bar, white block for the active subpage). Do not use an outline ring, do not rely on colour alone, and never leave focus invisible during pad or keyboard use. Mouse and touch do not show a fake focus. Dialogs trap focus and Escape returns it. Controller focus moves in visual order and scrolls the picked row into view.

## Motion
Use 150ms `cubic-bezier(.2, .8, .2, 1)` for background, colour and opacity only. No blur, no moving background, no sheen, video or parallax; the page is drawn without the graphics card. Honour `prefers-reduced-motion`: changes are instant. Changing theme colour changes at once.

## Text
Barlow Condensed 600/700/800 for body, headings, rows and buttons; Archivo wide 100-900 (weight 800, width 118-125%) for tabs and wordmark. Both are bundled with OFL licences; no network font request. Text is white except dark on white blocks, teal blocks and white search. Ordinary words are plain case; caps for wordmark, section heads, tabs and short buttons. One label and at most one short line; longer help beside the list or behind `Details`. Use the real names in `UI-INVENTORY.md`; no placeholders or internal code names. Numbers carry their unit. Say a thing once.

## Rare actions
A rare action goes in the page's single `Tools` dropdown, opened with Options shown on it; never repeated in a card or main button row. Tools lists that page's `more` items, then Logs, About, Error log and Open backups folder. Read-only detail or long fields go behind `Details`, not Tools. A rare action is never a white main block and never unreachable: the visible Tools control is always there. Folds hold less-used fields, never a save-protecting warning.

## Warnings
A warning looks like a quiet amber box: a 4px `#F8C53A` left bar, a `!` in amber, and one plain white sentence on a 9% amber tint (for example "The 3D view does not work on this PC."). It shows only when the condition is true and the player can act; it is never colour alone because `!`, bar and words carry it. A blocking error uses `#FF5A6A` with a word or sign and `role="alert"`; a destructive action asks in a dialog first. A good state uses good green with a word or dot; never show a check when nothing is wrong. Warnings never cover the main action or bottom shelf.
