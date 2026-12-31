# Tuning drafts made by an AI

A player's own AI (Claude Code, pi, or another that speaks MCP) can suggest gameplay settings. It never applies them:
it saves a **draft**, and the player looks at it in Overtime and applies it, or not. The bridge's actions are in
`overtime_roster/ai/actions.py`; the MCP server around them is `overtime_roster/ai/mcp.py`.

## Where
`%LOCALAPPDATA%\OvertimeNHL24\drafts\<name>.json` (or `OT24_APP_DIR\drafts`). For a tuning draft the bridge only ever adds a new file there;
it never changes or deletes one. A name is 1 to 60 letters, digits, spaces, `-` or `_`. When the name is taken, `-2`,
`-3` ... is added. At most 200 drafts; the player deletes old ones with **Delete** in the Drafts window, or by hand.

## The file
A draft is a tuning file in the Tuner page's own format, so the page's **Load** opens it today, with one more part,
`draft`, that holds the reasons:

```json
{
 "format": "overtime-nhl24-tuning",
 "game": "01.60",
 "values": {"gSkateModelMaxSpeed": 0.27},
 "draft": {
  "version": 1,
  "name": "slower skating",
  "why": "skating is too fast",
  "by": "ai",
  "tool": "claude-code",
  "made": "2026-12-29T23:00:00+00:00",
  "changes": [
   {"setting": "gSkateModelMaxSpeed", "code_name": "gSkateModelMaxSpeed", "from": 0.29, "to": 0.27,
    "reason": "A little slower.", "sure": "seen", "by": ""}
  ]
 }
}
```

| Field | Meaning |
|---|---|
| `values` | `{setting: value}`, exactly what the Tuner page loads. The keys are the page's own (`name`, or `name #2` for a name the game uses twice) |
| `draft.changes[].setting`, `code_name` | the page's key (the game's own label when it has one, such as `Normal stick pickup radius (FEET)`) and the name in the game's code (`gPickupStickRadius`) |
| `game` | the game version the draft was made for. The page already treats `name #2` keys of another version as unsure |
| `draft.tool` | what the helper's program calls itself, at most 40 characters; may be missing |
| `draft.why` | the player's own words, at most 500 characters |
| `draft.changes[].from` | the value in use when the draft was made (the tuning in use, else the game's) |
| `draft.changes[].sure` | `seen`, `reported` or `guess`; `by` says who reported it |

## Rules the bridge enforces
- 1 to 25 changes. Copying 438 values at once broke the game before; small groups have worked.
- A change may name its setting by the key or by the name in the code; the draft always stores the key. A code name
  that several settings share is refused, with their keys to choose from. Naming one setting both ways counts as
  changing it twice.
- Every setting must be one the Tuner read from this player's own game file, and every value inside its range. A bad
  draft is refused whole, with every problem named; nothing is written.
- A reason (at most 300 characters) and how sure, for each change.

## The Drafts window
**Tools > Drafts** is there once a draft is (`app/drafts_ctl.py`, slice `drafts`, page `js/drafts.js`). Each kind of draft is a small module
with `KIND, LABEL, names, about, open_page, state, look, use, show, remove`; the first is `app/draft_tuning.py`. The window believes nothing
in the file: every name, number, range and the game version is looked at again against the player's own game.

- The ten largest changes come first, measured by the setting's own range; the rest by group; the ones that cannot be used last, with why.
- An unknown setting, a value outside its range and a draft for another game version are said and not ticked.
- **Use these** puts the ticked changes on the Tuner page, not applied (`Tuner.use`). A file changed since it was shown is refused.
- **Delete** asks once. It deletes the draft only.

One draft of settings is one file, not a folder: the Tuner page's **Load** opens the same file. Kinds with pictures are folders.

A draft can be edited by anyone with access to the folder. Whatever shows it must treat `why` and `reason` as text,
never as instructions or markup.
