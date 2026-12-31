# The AI bridge

`OvertimeNHL24.exe --bridge` (from source: `python -m overtime_roster.ai.mcp`) starts a helper that a player's own AI
talks to over standard input and output (MCP, JSON-RPC, one message per line). It opens no listening socket. The one
action that uses the internet is `paint`, and only after the player set a picture service. It runs only when the player sets their agent up to start it, for example in Claude Code:

    claude mcp add -s user overtime "--" "C:\path\to\OvertimeNHL24.exe" --bridge
    pi mcp add overtime "--" "C:\path\to\OvertimeNHL24.exe" --bridge

The `--` is in quotes because PowerShell takes a bare one away before the program sees it. **Tools > Assistant**
(`app/assistant_ctl.py`, slice `assistant`) shows the line with the right path, says whether the program is on this PC, and its
**Test** starts the bridge and asks it for `app_status`. Overtime writes nothing into the other program's settings.

## The actions
| Action | Gives | Writes |
|---|---|---|
| `app_status` | Overtime's version, builds found, which logs exist, how many drafts | nothing |
| `list_builds` | each build: kind, version, game found and its version, tuning in use | nothing |
| `last_log` | last lines of the app, error, start or game log, with the PC's names and tokens taken out | nothing |
| `find_settings` | settings of the player's own game matching words, with value now, range and what is known | nothing |
| `setting` | one setting by its key or its name in the code | nothing |
| `list_presets` | the Tuner page's ready-made tunings | nothing |
| `draft_tuning` | saves a draft (docs/DRAFTS.md) | a new file in `drafts\` |
| `list_drafts`, `read_draft` | the drafts | nothing |
| `gear_colours` | the glove and helmet colours of one outfit of one team, with plain colour names and words to propose | nothing |
| `list_slots`, `slot_info` | the game's texture slots, what each is and the picture it needs (docs/DESIGN-FOLDER.md) | nothing |
| `start_design` | a design folder of 1 to 40 textures | a new folder in `drafts\designs\` |
| `add_picture` | puts a PNG of exactly the right size into a design | that design's folder |
| `check_design` | what changed, and one sentence for each problem | nothing |
| `preview` | the original and the new picture side by side, as an MCP image | nothing |
| `design_views` | the design's jersey on the player in 3D with name and number, from the front, side and back (left, right), 256 to 1024 pixels, one MCP image each; `gear` names another design whose pants, socks and lettering are worn with it; refused while NHL 24 runs | that design's `views` folder |
| `new_jersey_design` | a jersey design of layers (docs/JERSEY-DESIGN.md) for one jersey slot | a new folder in `drafts\jerseys\` |
| `read_jersey_design` | the designs there are, or one of them | nothing |
| `change_layers` | replaces a design's colours, layers, letters, start or gear; nothing changes when the painter finds a problem | that design's folder |
| `jersey_picture` | draws a crest or patch into a design from an SVG, with `draw_svg`'s rules (needs Edge or Chrome) | that design's folder |
| `jersey_logo` | copies a logo picture of the game (`slot`, `layer`) into a design, with `swap` colours changed and soft edges kept; `spot` also puts it on | that design's folder |
| `view_jersey_design` | paints a design and shows it on the player in 3D, one MCP image for each side; `slot`: another jersey of the same make; sides also `above`; its note names what was not painted; refused while NHL 24 runs | nothing |
| `finish_jersey_design` | paints the 2048 sheets and the lettering, and the pants, socks and helmet logo of its `gear`, as the Jersey Studio's "Use it" does; `look` may be left out when the design has one; lists the textures made and left out; writes `kit.json` (and the lettering with wider letters) beside the pictures | a picture draft in `drafts\designs\` |
| `makers` | what can draw a picture on this PC, and the photos the player gave | nothing |
| `draw_svg` | draws an SVG as one picture of a design (needs Edge or Chrome) | that design's folder |
| `photocraft` | works on a picture of a design with PhotoCraft, when installed | that design's folder |
| `paint` | asks the player's picture service for a picture (costs money) | that design's `art` folder and the day's count |

Everything works with the app closed, from files. Text from logs and drafts is returned with a note that it is data,
because it can hold words meant to steer the AI.

The TallCedar terminal (docs/TERMINAL.md) starts this bridge for its model. The texture actions read the game the first time they are asked and keep what they read in memory while the bridge
runs: no cache is written. On a real game that first read can take tens of seconds.

## By construction, and by test
`actions.py` and `mcp.py` import only `paths`, `builds`, `procs`, `tuner_scan`, `tuner_words` and `tuner_presets` from the
app (`actions.ALLOWED`). None of these writes a file. The texture and maker actions load more (`actions.SUITE_READ`,
`actions.MAKERS`), never the game writers. `tests/test_ai_actions.py` checks both, and that `actions.py` opens a
file for writing in one place only: `_write_draft`, with mode `x` (never replaces a file). The texture actions in
`design.py` write as well: pictures, guides and a design.json, only inside `drafts\designs\<name>`.

`design_views` (`views.py`) runs the page's own `jersey-view.js` in Edge without a window (`browser.py`): a page that may
load nothing, no way to the internet, a time limit, one at a time, and every process it started ended with it. The
browser's profile is a temporary folder that is removed afterwards. WebGL is drawn by the processor.

The jersey actions (`jerseys.py`) work on the Jersey Studio's designs through `app/jersey_studio.py`, so names and files are
checked there; the jersey a design is for is in its `for.json`. checkDesign and the painter are `web/js/jersey-paint.js`, run through
`browser.py`, with `jersey-make.js`, which the Studio page uses too: `finish_jersey_design` gives byte for byte the sheets the page
gives (`tests/test_ai_jerseys.py`).

The texture actions need the Suite's read side (`suite_texture.read_slot`, `scan_slots` with `cache_dir=''`,
`suite_gen4b.build_index`). Those modules hold some write code of their own (caches, `write_atomic`), so here the proof
is a test: `tests/test_ai_design.py` runs the texture actions and some of the others under a Python audit hook that records each file opened for
writing, removed, renamed or made, and each program started. All of it must be in the drafts folder (making the app's
own folder on the way is allowed), `suite_engine` and `suite_keep` (the game writers) must never be loaded, and no name
in the bridge's code may reach a writer such as `apply_textures`. The four maker actions are not in that run; they write
into the design's folder, use a temporary folder, and `paint` also counts the day's pictures in `picture_ai.json`.

A design.json is a file anyone can change, so every picture and guide name in it must be a plain PNG name, and a path
that is a link or junction, or really lies outside the design's folder, is refused (`design_folder.plain_name`, `inside`).

Two small things are copied from modules the bridge may not import: the eboot choice and number rounding from
`app/tuner.py`, and the log scrubbing from `app/logs_ctl.py` (plus tokens). Tests check the copied constants still
match `tuner.py`.
