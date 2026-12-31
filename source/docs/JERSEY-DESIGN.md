# A jersey design

A design is a list of layers in `jersey.json`, inside a design folder (docs/DESIGN-FOLDER.md). It is not a picture: it can be opened again,
shared, and written by a helper. One painter, `web/js/jersey-paint.js`, makes every picture from it: live on the page, for the game's sheets, and for a
helper (the same file, run by Edge without a window). So what is shown is what goes into the game. What lies around a painting (reading the
jersey's sheets, the sizes, the PNGs) is `web/js/jersey-make.js`, for the page and the helper alike.

```json
{
  "format": "overtime-nhl24-jersey", "version": 1,
  "name": "Halifax", "make": "adidas",
  "start": {"kind": "blank"},
  "colours": {
    "home":  {"main": "#0B1F33", "second": "#5FB7A8", "trim": "#F4F1E6"},
    "away":  {"main": "#F4F1E6", "second": "#0B1F33", "trim": "#5FB7A8"},
    "third": {"main": "#5FB7A8", "second": "#0B1F33", "trim": "#F4F1E6"}
  },
  "layers": [
    {"kind": "fill", "part": "body", "colour": "main"},
    {"kind": "fill", "part": "yoke", "colour": "second"},
    {"kind": "stripe", "place": "body", "from": 9, "width": 6, "colour": "second", "edge": "trim", "edgeWidth": 1},
    {"kind": "stripe", "place": "sleeves", "from": 14, "width": 6, "colour": "second", "edge": "trim", "edgeWidth": 1},
    {"kind": "picture", "spot": "crest", "file": "crest.png", "scale": 1},
    {"kind": "picture", "spot": "shoulders", "file": "patch.png", "scale": 1}
  ],
  "letters": {"fill": "trim", "edge": "second"},
  "gear": {"pants": {"colour": "main"}, "socks": {"colour": "main"}, "helmet": {"logo": "crest"}}
}
```

- **make**: `adidas`, `rbk` or `nineties`. Each has a cut and a sheet of its own. A design belongs to one make and is refused for another.
- **start**: `blank` (every part in `main`) or `jersey` (paint over the chosen jersey's own sheet without logos).
- **colours**: one set for each look: `home`, `away`, `third`, at least one of them. A colour in a layer or in `letters` is `main`, `second`, `trim`,
  `fourth`, or a fixed `#RRGGBB`.
- **layers**, painted from first to last, 60 at most:
  - `fill`: `part` is `all`, `body`, `gussets`, `yoke`, `sides`, `collar-ends`, `insert`, `collar`, `neck` or `sleeves`.
  - `stripe`: round the body, `from` cm above the hem, or round both sleeves, `from` cm above the cuff. `edge` and `edgeWidth` (cm on both sides) can be left out.
    A stripe round the sleeves can go up over the upper arm, past the sleeve numbers, to the armhole. On the adidas cut a ring is whole up to about 32 cm
    from the cuff; above that it ends at the armhole, the last of it on top of the shoulder at about 47 cm. It does not go onto the chest, the back, the yoke
    or a side panel. Lines along the sleeves go as far. A `fill` of `sleeves` is smaller: it ends at the armpit (about 22 cm at the front of the arm, 39 at the back).
    `place: "yoke-line"` is level with the ice: one height (`from` cm above the hem) across the chest, the back and over both shoulders.
  - `line`: `place: "sleeves"`: along both sleeves, `from` to `to` cm above the cuff, `at` degrees round the arm (0 its front, 90 its outer side, 180 its back),
    `width` cm. `place: "sides"`: a side panel `width` cm round each side seam, `from` to `to` cm above the hem (no `at`), `widthTop` its width at `to` with straight edges between. Edges as for a stripe.
  - `picture`: a PNG of the folder on a `spot`: `crest`, `shoulders`, `left-shoulder`, `right-shoulder`, or `free` with `x`, `y` (0 to 1 on the sheet, y down),
    `turn` (degrees, counter-clockwise on the sheet; 0 is as the picture stands, so upright on the front and upside down on the back) and `width` (0 to 1).
    `scale` 0.3 to 2 of the spot's own size. A picture keeps its shape: it is made as large as fits the spot. Left and right are the player's.
    `left-shoulder` and `right-shoulder` each take their own picture. `left-sleeve` and `right-sleeve`: down the outside of one sleeve, `width` cm wide, its
    lower edge `from` cm above the cuff, level with the arm and never mirrored (`at`: another place round the arm, 90 unless said). A column of small
    emblems is one tall picture.
  A picture is painted in its turn like the other layers, so a later stripe or fill covers it.
  - `clear`: takes the team's own logo off a `spot`: `crest`, `shoulders`, `left-shoulder`, `right-shoulder`, or `marks` for every other one
    (sponsor, maker, league), or `sponsor` for the sponsor's patch alone (a place named so in the kit's list;
    when none is, nothing comes off and the painter says so). Nothing takes its place. A spot with a `picture` needs no `clear`.
- **letters**: the colours of name and numbers: `fill`, `edge`; `line`, a second edge between them (both edges are then made from the letters' shape, so a
  dark `fill` gives hollow numbers); `name`, one colour for the alphabet of the names; `sleeve`, another fill for the small sleeve numbers.
- **letters**, also: `nameDown`, `numberDown` (cm, -6 to 10; lower on the player; `numberDown` moves the back number only, not the sleeve numbers),
  `closer` (digits) and `nameCloser` (0 to 0.4: how much narrower each character's place gets). Characters are drawn wider inside their cell of the
  sheet by the same factor, so they stay as wide and stand closer. It is held where the widest character (often 4 or W) would end up under 85% of its
  width, and the painter says so. `shapes`: the `font_..._color` of another outfit, for its letter shapes. `edgeWidth`, `lineWidth` (thousandths of the
  sheet, 1 to 20): the two edges of hollow numbers (without them about 5.9 and 4.9 on the back number, thinner on the sleeve numbers). Names are
  capitals only: the sheet has no small letters, its free cells are empty and no character is known to draw them, so "McDavid" cannot be written without
  changing every C. The 3D view sets characters side by side in fixed cells; how the game spaces them is not proven.
- **gear** (optional): the rest of the outfit, painted with the same look's colours. A part left out stays the game's own, and a design without `gear` changes
  the jersey only.
  - `pants`: `colour`; `stripe` `{colour, width, edge, edgeWidth}`, down the outer side of each leg, placed from the 3D model; `logos`: `keep` (as the game has
    them, painted in on the sheet with logos too), `clear`, or `crest` (the design's crest where the pants have their own place for a team logo).
  - `socks`: `colour`; `stripes`: `"sleeves"` (the default: the sleeve stripes, same order and proportions) or a list of level bands
    `{from, width, colour, edge, edgeWidth}`, `from` cm above the sock's lower end.
  - `gloves`: `{main, second (the cuff), trim, lettering}`; `helmet`: also `{shell, second, lettering}`. Not painted: they go into `kit.json` beside
    the draft's pictures (docs/CONTRACT.md).
  - `helmet`: `logo`: `crest`, `keep`, or a picture of the design. It replaces the game's helmet logo picture, which on many newer jerseys is a sponsor's or empty.
  Not painted: the pants' small laces and seams (the new pants are one colour), and every `_normal` and `_coeff` texture.
  A texture the outfit does not have, or that Overtime cannot write, is left out of the draft and named in the answer.

## The painter
Plain JavaScript with no page and no library in it, so Node and Edge run the same file and give the same bytes.

```js
export const PARTS, SPOTS, LIMITS;
export function checkDesign(design)                     // [] or plain sentences, one for each problem. Never throws, whatever comes in.
export function measure(parts, size)                    // shape: from the jersey's {pos, uv, idx} (jersey-view.js readModel)
export function regionsOf(rgba, size, shape, make)      // regions, from the game's own base sheet
export function whichSpots(spots, shape)                // {crest, 'left-shoulder', 'right-shoulder'}: a spot or null
export function paint(design, look, { size, shape, regions, start, pictures, spots, logos })
// -> { base, colour, replaced, missing, skipped (sentences for what has no place) }: base and colour are RGBA, size x size, row by row from the top.
// base: the cloth, with the design's own pictures (crest, shoulders, free) painted into it at any scale.
// colour: base with the kept game logos (`logos`) at their switched-on spots, without the spots a design picture replaces.
// replaced: the branding layer numbers whose game logo must be emptied, the design's picture being in the cloth instead. A logo
// that another spot of such a layer still shows is painted into base there. missing: files the design names that were not given.
// regions: size x size bytes, 0 to 7, the cloth part of each pixel, numbered as PARTS has them (body 1, gussets 2, yoke 3,
// sides 4, collar-ends 5, insert 6, collar 7)
// start: RGBA of the jersey's own base sheet, or null. pictures: {file: {w, h, rgba}}. spots: the logo places from the stamp
// logos: how the NHL shield and other marks that are not in the design are kept: {layer: {w, h, rgba}}
// The see-through part of base is never set by the painter: it is 255, and whoever writes the sheet puts the game's own back.
export function paintLetters(design, look, font)        // font: {w, h, rgba}. -> its RGBA in the design's colours, see-through part kept
export function paintGear(design, look, { pant, sock, pictures })  // pant: {parts, size, spot}, sock: {parts, size}. -> {pant, sock} RGBA or null
```

## The cloth parts
The base sheet's see-through part holds level k of N as k/N, and N differs from jersey to jersey (2 to 7), so the numbers are not the parts
themselves: `regionsOf` makes them. The body is level 1. On the adidas cut levels 2 to 5 are the yoke, the side panels, the collar ring with the
V insert, and the collar's front; higher levels, and those levels away from their place, are woven stripes and count as body. No jersey looked at
has `gussets` or `collar-ends` of its own. On `rbk` and `nineties` only `body` is known; `all`, `sleeves`, `neck` and stripes work on every cut.
`body` takes in the sleeves and the neck band (later layers win).

## The spots
`spots` come from the kit's stamp: `[{name, layer, enabled, turn, w, h, x, y}]`, brand spots only, y counted from the top, `turn` the stamp's own
`r`. A logo is drawn turned by r + 180 counter-clockwise, never mirrored.
