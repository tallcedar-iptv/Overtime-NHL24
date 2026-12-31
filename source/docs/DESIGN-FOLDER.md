# Design folders

A design folder hands a player's textures out as plain PNG files and takes them back as a draft. It is the whole
connection to whatever makes the pictures: an AI, PhotoCraft, Photoshop, Krita or a person. Code:
`overtime_roster/app/design_folder.py` (save, load, check) and, for an AI, `overtime_roster/ai/design.py`.

## What is in a folder
| File | What |
|---|---|
| `<name>.png` | one picture for each texture, or `<name>_layer<n>.png` for each layer of a layered one, at the texture's own size |
| `guides/<same name>.png` | a faint teal border, centre cross and eighth lines: a **separate** picture, never painted into the design |
| `design.json` | what each picture is for (below) |
| `views/front.png`, ... | what `design_views` drew last: the jersey on the player. Loading takes no notice of them |
| `READ ME.txt` | the same in plain words, and that the pictures are the game's and stay on the player's PC |

## design.json
```json
{
 "format": "overtime-nhl24-design",
 "version": 1,
 "game": "01.60",
 "made": "2026-12-30T01:00:00+00:00",
 "note": "These pictures come from your own copy of NHL 24. ...",
 "items": [
  {"slot": "<the texture's name in the game>", "layer": 0, "file": "centerice.png", "guide": "guides/centerice.png",
   "w": 2048, "h": 2048, "fmt": "bc7", "label": "...", "team": "...", "category": "...", "part": "main",
   "see_through": "none", "see_through_means": "The see-through part is not used: keep the picture solid.",
   "original": "<SHA-256 of width, height and the original's RGBA pixels>"}
 ]
}
```
`see_through` is `none` when every pixel of the original is solid, `used` otherwise. `original` is how loading tells a
changed picture from an untouched one.

## Saving
Only colour pictures (formats bc1, bc3, bc7, and not a normal, mask or light map by `suite_texcat`) unless maps are asked
for; their pixels are never judged as colours. At most 40 textures. The folder must be empty.

## Loading
Nothing is written. In this order:
1. `design.json` must be there and be Overtime's, and its `game` must be this game's version, or one sentence says so.
2. Each item finds its picture by its `file`, else by the texture's own name (`<leaf>.png`, `<leaf>_layer<n>.png`).
   A name never leaves the folder.
3. Each picture must be a real PNG (a JPG named `.png` is told apart), exactly the texture's size (read from the PNG's
   header first, so a 4096 picture is refused before it is decoded), and readable. **Another size is never stretched.**
4. A picture whose pixels match `original` is "same"; others are "changed". See-through parts in a texture that does
   not use them get a note.

Any problem means nothing is offered. With no problem and no change the answer is **"Nothing changed."** and nothing is
applied. `replacements(result)` gives what the Suite's `suite_texture.apply_textures` takes: the page applies through
it, with the Suite's own backup and undo. 

## In the app
Suite > Teams & DB > **Design it yourself** (one picture) or **Design them all**, and Suite > Textures > **Design it yourself**, make a folder in
`drafts/designs` and open it (`app/design_ctl.py`). It then stands under Tools > Drafts (`app/draft_design.py`): each changed picture beside
the one in the game. **Use these** copies the ticked pictures to `mods/pictures/<design>` and lists them as a mod on Mods & restore, where Apply,
Undo and Restore are. A picture that changes between looking and pressing is not used.

## What the AI gets
`list_slots`, `slot_info`, `start_design`, `add_picture`, `check_design`, `preview`, `design_views` (see `docs/BRIDGE.md`). A design
started by an AI lives in `drafts\designs\<name>` in the app's folder, and only there.

## What makes the pictures
`overtime_roster/ai/makers.py`, four actions of the bridge. All write only into the design's folder.

| Action | With | Limits |
|---|---|---|
| `makers` | - | Says what is ready, and which photos the player gave |
| `draw_svg` | Edge (or Chrome) without a window, about a second | Known elements and attributes only, written out again; no scripts, style sheets, web or file links; 5,000 parts, 50,000 drawn; 40 seconds; the page may load nothing |
| `photocraft` | `photocraft-cli.exe`, when installed | A list of commands that open and save no file |
| `paint` | A picture service the player set under Tools, Assistant | Costs the player money: 20 a day; sends only the prompt; the key is in Windows' Credential Manager |

`paint` sends `{model, prompt}` to the address given and takes `data[0].b64_json`, or `data[0].url` (https). That is the shape of OpenAI's, OpenRouter's and
Together's image endpoints; it was tried only with a made-up service on this PC. The painted picture is `art:<name>`; an SVG lays it out at the right size.
