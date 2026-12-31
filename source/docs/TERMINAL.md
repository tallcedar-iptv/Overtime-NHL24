# The TallCedar terminal

The only assistant in Overtime. It is pi, started with a set-up that has Overtime's bridge actions, Overtime's
guides, and nothing else.

**Overtime does not carry it.** Tools > Assistant > TallCedar terminal > **Download** fetches one zip of the
TallCedar-Terminal-Skills repository (the tag in `ai/terminal/pack.py`) into `<app folder>/terminal/pack`. No request is made before
that press. `terminal/` in the zip is code, so every file of it must have the sha256 in `pack.py`; it is checked again each time the terminal is
opened. The guides (`.md` in `skills/` and `knowledge/`) are text. Nothing else is unpacked. A `TallCedar-Terminal.zip` beside
the exe is used instead of the internet, under the same checks.

## What is where
| Where | What it does |
|---|---|
| `overtime_roster/ai/terminal/fetch.py` | Downloads, checks and unpacks the pack |
| `overtime_roster/ai/terminal/launch.py` | Checks pi's version, writes the terminal's own pi folder, the exact command line and the shortcut that opens it |
| `overtime_roster/ai/terminal/pack.py` | The tag and the sha256 of each code file. Written by `_tools/make_pack.py` of the skills repository |
| skills repository, `terminal/` | The extension (header, `/help`, `/tune`, `/texture`, `/fix`, `/photo`, `/drafts`, `/check`, the `guide` tool, the lock on every other tool), theme, system text, name as text art, icon, `start.mjs` |

## How it is kept away from the player's files
The command line does it; `tests/test_terminal.py` reads it word for word.

- `--no-builtin-tools`: no read, bash, edit, write, grep, find, ls or powershell. The model has no shell.
- `--no-extensions -e builtin:mcp -e extension/tallcedar.ts`: only MCP and ours. No codemode, no tool search.
- `--no-skills --skill <guides>/skills`, `--no-prompt-templates`, `--no-themes --theme ...`, `--no-context-files`
  (no AGENTS.md or CLAUDE.md), `--no-approve` (no project files of the folder it starts in).
- `--agent-dir <app>/terminal/agent --session-dir <app>/terminal/sessions`: its own settings, sign-in and history.
  The player's own pi in `~/.pi` is never read or changed, and no key is copied from it.
- The terminal's `settings.json` has `"defaultTools": []`, a second lock if a flag were ever lost.
- The extension blocks any tool call that is not a bridge action or `guide`.

pi lists skills only for a model that can read files. With file tools off, `guide` reads `.md` files inside the
guides folder (the skills repository's top) and nothing else: no `..`, no full paths, no links, no other kinds of file.

`/check` shows the tools the model has, from pi's own list: 27 tools, the 26 bridge actions
and `guide`.

## Starting it
`launch.start()` writes `terminal/start.json` (arguments and environment, UTF-8) and a shortcut, `TallCedar Terminal.lnk`, that starts
the plain console (`conhost.exe`) with `node start.mjs`. The shortcut gives the window our title and icon on the taskbar; in Windows Terminal
the icon would be Windows Terminal's own. pi starts the bridge from `mcp.json`. When pi closes, the bridge ends too.

## The first time
Tools > Assistant > TallCedar terminal shows three steps, each one sentence and one way on:
1. **pi**: found and its version, missing, too old, or does not start. `launch.check_pi()` runs `pi --version` when the window
   opens, on a thread of its own (the window shows "Looking for pi on this PC..." meanwhile), with `PI_SKIP_VERSION_CHECK=1` as the
   terminal itself has, so pi is told not to look online for a newer pi (not proven with pi). Missing or too old, with Node.js on the PC: **Get pi** / **Update pi** runs npm, only after that press:
   `npm install --prefix <app folder>/terminal/pi @earendil-works/pi-coding-agent@1.11.0` (`launch.install_pi`). That pi comes first
   in `find_pi()`. Without Node.js: **Open pi's page** (https://pi.dev). No internet: "pi could not be downloaded. Check the internet connection, then try again."
2. **The terminal**: Download, as above.
3. **Your AI**: in the terminal, `/login`, then `/test`. Once the terminal answered well, the service and model show here, whether it
   sees pictures, and **Sign out**. Sign out shows as well while the terminal's key file (`agent/auth.json`) is there, even before a
   good answer (`launch.has_key` only looks whether it is there; it never opens it).

## Versions
Needs pi 1.11.0 or newer. Tried with 1.11.0 on Windows and 1.12.0 on Linux (`launch.TRIED`). Get pi installs 1.11.0.
Older: "pi 1.10.4 is too old for the TallCedar terminal. It needs 1.11.0 or newer. Update it with: ...".
Newer than 1.12.0: a quiet note beside the version.

## Model and key
`/login` inside the terminal signs in; pi keeps it in `terminal/agent/auth.json`. pi also reads provider keys from
environment variables (like `DEEPSEEK_API_KEY`), as it does anywhere. **Overtime never opens `auth.json`**, and no key goes
through its page, settings or logs (`tests/test_terminal_start.py` runs a made-up pi with a made-up key and searches every file).

The terminal (the extension) adds:
- `/test`: one short question and one call of `app_status`. A failed answer is said in one sentence: the key was not accepted,
  no key yet, no connection, no money left, the service is busy.
- after its first good answer that used Overtime's actions it writes `terminal/ready.json`: `{service, model, images}`, never a key.
  This is the only file of the terminal's that Overtime reads (`launch.ready()`), and only while the pack is checked.
- `/account`: the service, the model, what it can do, the cost of this talk; `/account remove` takes that service's key out of
  `auth.json` (other services' keys stay) and removes `ready.json`.
- when the model changes: "It can see pictures" or "It cannot see pictures: use another one for photos".

**Sign out** in the Assistant window asks first, then deletes `auth.json` and `ready.json` without opening them (`launch.sign_out`).
The player's own pi in `~/.pi` is never read or changed.

## Three places that open it with a question (0.2.0)
Only once the terminal was set up (`launch.ready()`: the pack is checked and `ready.json` is there). The pages get one fact,
slice `helper` = `{ready}`; until it is true nothing of this is drawn (`web/js/askai.js`), proved by `tests/test_context_buttons.py`.
- **Help me tune**, small, in the Tuner card's head: the build, up to 12 changed settings with yours and the game's value, the presets that are on.
- **Design with AI**, small, beside "Design them all" on a team's page (Suite, Teams & DB): the team, its colours, the picked picture.
- **Ask why**, in the question "NHL 24 closed by itself" (`app/launch.Game._ended`): what happened, the build, and the last 25 lines
  of the game's log with names, e-mails, tokens and the folders of paths taken out (`ai/redact.scrub_paths`).

`assistant_ctl.open_with()` writes the text to `terminal/ask.txt` and opens the terminal; a plain Open removes an old one. The extension
reads it once, deletes it, and puts it in pi's input line (pi's `ctx.ui.setEditorText`, used only where pi has it; otherwise the
text is shown to copy). It is not sent: the player reads it, changes it if they like, and presses Enter. No chat page in the app.

## A photo
`/photo "C:\path\logo.png" words` copies the photo into `terminal/photos` and gives it to the model the player signed in with. A model that
cannot see pictures is said before anything is sent. PNG, JPG and WebP by their content, up to 10 MB.
