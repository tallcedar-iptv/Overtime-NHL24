# nhl24_core: the NHL 24 roster engine

A headless Python package. It opens an NHL 24 custom roster (`RosterCustomN`), edits it in memory and writes it back
safely. No UI, no HTTP server, no threads, nothing read or written at import time. Every return value is made of plain
`dict`, `list`, `str`, `int`, `float`, `bool` and `None`, so it goes straight through `json.dumps`.

Runtime packages: `lz4`, `xxhash` (both compiled; a PyInstaller build must collect them) and, when present, `certifi`.
Ship `nhl24_core/vendor/rostertool/data/xfactors.json` as package data.

```python
import nhl24_core as core

core.use_cache_dir(app_dir('cache'))                 # downloads, and what was edited by hand per slot
slots = core.list_slots(savedata)                    # ...\user\home\1000\savedata\CUSA37933
r = core.open_slot(savedata, 'RosterCustom1')
r.edit_player(2494, {'overall': 90, 'letter': 'C'})
r.undo()
r.save(backups=app_dir('backups'))                   # same slot; or slot='RosterCustom4'
```

A `Roster` is not thread safe: call it from one thread at a time (a lock in the controller is enough). Opening takes
well under a second; `preview_update` with `refresh=True` uses the network and takes 10 to 60 seconds.

## Words used below

| Word | Meaning |
|---|---|
| player id, `id` | The game's own number of the player. The same after undo, after a save and in other rosters made from the same one. |
| team number, `number` | 1-32 NHL, 37-68 AHL, others see `leagues()`. `0` = free agents. |
| `team` argument | A team number (`16` or `'16'`) or an NHL code (`'MTL'`). |
| group | `'F'`, `'D'` or `'G'`. |
| position | `C LW RW LD RD G`. |

## Errors

All are `core.CoreError` (a `ValueError`). `str(e)` is a plain sentence to show the user; `e.code` is for the program, `e.detail` is what the
system said (`'URLError: ...'`, or `''`), for the log.

| Class | `code` | When |
|---|---|---|
| `SlotError` | `missing`, `unreadable`, `link` | The slot or backup is not there, cannot be decoded, or is a link to another folder |
| `EditError` | `edit` | The change is not allowed. Nothing was changed. |
| `SaveError` | `problems` | There are blocking problems (`e.problems` lists them). Nothing was written. |
| | `slot` | The slot name is not `RosterCustom0` to `RosterCustom14` |
| | `exists` | The target slot is another roster that exists and `overwrite` was not given |
| | `changed` | The slot on disk is not what was opened (the game or another program saved it) and `overwrite` was not given |
| | `write` | Writing or verifying failed. The slot is as it was. `e.backup` is the backup made, or `None` |
| `GameRunningError` (a `SaveError`) | `game_running` | `nhl24.exe` is running |
| `SyncError` | `network`, `format`, `preview` | No download and no saved copy; a site that changed; `apply_update` without a preview |

## Module functions

| Function | Returns |
|---|---|
| `use_cache_dir(folder)` | `None`. Where downloads are kept. Default: `%LOCALAPPDATA%\OvertimeNHL24\cache` (or `OT24_APP_DIR\cache`). |
| `list_slots(savedata)` | `[Slot]`, in slot order. `[]` when the folder does not exist. Never raises for a bad slot. |
| `next_free_slot(savedata)` | `'RosterCustom2'`, or `None` when all 15 are used |
| `open_slot(savedata, slot)` | `Roster` |
| `open_folder(folder, savedata=None)` | `Roster` for any folder holding a slot (a backup, a copy). `savedata` is where it will be saved; without it, beside the folder itself |
| `game_running()` | `bool`: an `nhl24.exe` process exists |
| `list_backups(backups=None, savedata=None)` | `[Backup]`, newest first; `savedata` limits it to backups of that save folder |
| `restore_backup(backup_id, savedata, slot=None, backups=None)` | `SaveResult`. `slot=None`: the slot it came from. What is there now is backed up first. |
| `strategy_layout()` | the Strategy tab's layout, see Strategy |
| `create_options()` | choices and ranges for a new player, see Create |
| `update_options()` | the switches of the update, see Update to today's NHL |
| `player_fields(group)` | the same field list `player()` gives, without values |

`backups=None` means `%LOCALAPPDATA%\OvertimeNHL24\backups` (or `OT24_APP_DIR\backups`).

**Slot**: `{slot, label, name, folder, modified, modified_text, readable, problem}`. `label` is what the game shows
(`'Custom Roster 2'` for `RosterCustom1`), `name` the name stored in the file, `modified` seconds since 1970,
`modified_text` `'2026-12-09 17:57'`, `problem` a sentence or `''`.

**Backup**: `{id, slot, label, reason, created, created_text, folder, size, readable, problem}`. `reason` is
`'save'` or `'restore'`.

## Roster

Properties: `slot`, `folder`, `savedata`, `name`, `dirty` (differs from what is on disk), `can_undo`, `can_redo`.

| Method | Returns |
|---|---|
| `info()` | `{slot, label, name, folder, dirty, can_undo, can_redo, edits, players}` (two counts last) |
| `leagues()` | `[{key, name, teams, playable, lines_editable, note}]` (`teams` = count) |
| `teams(league='nhl')` | `[Team]` in team number order, empty teams left out |
| `team(team)` | `{team: Team, players: [PlayerRow]}`; free agents with `0` |
| `search(text='', team=None, league=None, position=None, free_agents=False, limit=200)` | `{total, players: [PlayerRow]}`, best overall first. `position` also takes `F` and `D`. |
| `player(id)` | `Player` |
| `preview_overall(id, attributes)` | `{overall, derived, warning}`: the overall after changing those attributes |

**Team**: `{number, code, name, full_name, short, colours, league, players, rostered, dressed_skaters, dressed_goalies, lines_editable, problems}`.
`code` is the NHL code or `''`. `name` is as the game's menus have it
(`'NY Rangers'`), `full_name` `'New York Rangers'`, `short` a code for any team (`'NYR'`, `'BELV'`), `colours` the team's
`['#RRGGBB', '#RRGGBB']` from the roster, or `None`. Names come from the roster itself: an old one still says Arizona for Utah. When the app opens a Tallcedar-native build's roster it turns on a display-only override (`Roster.set_utah_display(True)`): team 23 is then named Utah (full name Utah Mammoth, short UTA, Utah colours) in every team name and lookup, while the save bytes stay unchanged; rosters of the other builds keep the roster's own names. `players` counts everybody whose club it is (for national and classic teams: everybody
on the team's roster rows), `rostered` those with a roster row. `problems` is a list of sentences. Free agents:
number 0, name `'Free agents'`.

**PlayerRow**: `{id, first, last, name, number, position, group, age, birth_year, type, type_name, role, role_name,
potential, overall, letter, hand, team, team_code, team_name, parent, dressed, rostered, gold, silver}`.
`type` is `'SNP'`, `type_name` `'Sniper'`; `role` is the number behind `role_name` (`'Top 6 F'`); `potential` is
`HIGH`, `MED` or `LOW`; `letter` is `'C'`, `'A'` or `''`; `parent` the owning NHL club's code or `''`; `gold` an
ability code or `0`, `silver` a list of codes. `age` is the real age today. Players with no rating row have
`overall: None`.

**Player** is a PlayerRow plus:
- `fields`: `[Field]` in card order
- `abilities`: `{gold, silver, slots, options: [{code, name, description}]}`
- `overall_check`: a sentence when the overall is far from the attributes, else `None`
- `free_numbers`: numbers nobody else on the team wears
- `edited`: changed since it was opened

**Field**: `{key, section, label, kind, value, ...}`
- `kind: 'int'` has `low`, `high` (and `unit` for height and weight)
- `kind: 'choice'` has `options: [{value, label}]`
- `kind: 'text'` has `max_bytes` (UTF-8 bytes)
- `kind: 'date'` is `'YYYY-MM-DD'` with `low`, `high`
- `section`: `'bio'`, `'card'` or `'attributes'`. An attribute's key is its name (`'speed'`) and it has `group`, the heading on
  the card it stands under (`'Skating'`)

Ranges: overall 40-99, attributes 1-99, number 1-99, height 54-85 inches, weight 120-375 lb.

## Edits

Every method below changes the open roster only, is one step for `undo`, and returns an **Edit**:
`{changed, message, changes, players, edit_id}`. `changed: False` means the values were already so (no undo step,
`edit_id: None`). `changes` is a list of sentences, `players` the ids it touched. A refused edit raises `EditError` and
leaves every byte as it was.

| Method | Notes |
|---|---|
| `edit_player(id, changes)` | `changes` keys: any Field key (`first`, `last`, `number`, `birth`, `height`, `weight`, `hand`, `position`, `type`, `letter`, `overall`, `role`, `potential`, `speed`, ...), plus `gold` (code) and `silver` (list of codes). Editing attributes without `overall` moves the overall by the same rule the preview uses. `position` stays within the group. Giving a `C` takes it from the team's present captain; at most 3 letters on a team. |
| `create_player(spec)` | See Create. The Edit also has `id`, the new player. |
| `move_player(id, team)` | To any playable team with room (40 players at most); `0` releases. He joins as a scratch. The best player left of his group takes the line spots he leaves; a spot nobody can take is a blocking problem until somebody does. |
| `trade(ids_a, ids_b)` | An id or a list on each side, any sizes, two clubs. One for one in the same group: each takes the other's line spots. |
| `release(id)` | Same as `move_player(id, 0)` |

Numbers stay unique on a team after a move: the newcomer gives way. Letters stay behind.

### Create
`create_options()` -> `{positions, hands, roles: {F, D, G: [{value, label}]}, types: {F, D, G}, potentials, overall: {low, high},
height: {low, high, unit}, weight: {...}, birth: {low, high}, number: {low, high}, name_max_bytes}`.

`spec`: `first`, `last`, `position`, `birth`, `overall` are required. Optional: `team` (default 0, a free agent),
`number`, `role`, `potential`, `type`, `hand`, `height`,
`weight`.

## Lines

`lines(team)` -> `{team: Team, readable, problem, editable, units: [Unit], players: [LinePlayer]}`

**Unit**: `{key, tab, label, slots: [{label, position}], players: [id or None]}`, same order in `slots` and `players`.

| `tab` | `key` | Slots |
|---|---|---|
| `even` | `F` | 12: line 1 LW, C, RW, line 2 ... |
| `even` | `D` | 6: pair 1 LD, RD, pair 2 ... |
| `even` | `G` | 2: starter, backup |
| `pp` | `PP1`, `PP2` | C, LD, LW, RW, RD |
| `pp` | `PP4A`, `PP4B` (4-man) | C, LW, RD, LD |
| `pk` | `PK1`, `PK2`, `PK3` | C, LW, LD, RD |
| `pk` | `PM1`, `PM2`, `PM3` (3-man) | C, LD, RD |
| `4v4` | `V41`, `V42`, `V43` | LW, C, LD, RD |
| `3v3` | `V31`, `V32`, `V33` | LW, C, RD |
| `extra` | `XA` | 2 extra attackers |
| `shootout` | `SO` | 5 shooters |

**LinePlayer**: `{id, name, number, position, group, type, letter, hand, overall, dressed, rostered, club}`.

When `readable` is false, `problem` says why and `units` is `[]`; see `repair_preview`.

| Method | Returns |
|---|---|
| `set_lines(team, units)` | Edit. `units` = `{key: [ids]}`; a unit left out stays as it is. `F`+`D`+`G` are the 20 dressed players, each once; the other units may only use those 20. Somebody who stops dressing hands his special-team spots to whoever takes his even-strength spot. |
| `auto_lines(team, units=None)` | `{units: {key: [ids]}, changed: [keys]}`: the best players by overall, position and the attributes that matter for the unit. Changes nothing; pass `units` to `set_lines`. `units=['PP1']` deals only those. |
| `check_lines_health(league='nhl')` | `[{number, code, name, problems: [str], repair}]`, only teams with problems; `repair` is true when `repair_lines` can fix it |
| `repair_preview(team)` | `{can_repair, steps: [str], reason}` |
| `repair_lines(team)` | Edit |

## CSV

`export_csv()` -> text (one row per named player with a rating; the Roster Tool's columns).
`preview_csv(text)` -> `{players, changes: [{id, name, changes: [str]}], errors: [str]}`; changes nothing.
`import_csv(text)` -> Edit plus `errors`. Columns read: `ovr role pot gold silver1-5 attr:* gattr:*`; a row counts only when
id, first and last name match the open roster.

## Update to today's NHL

One pair of calls brings the open roster up to today's real rosters: `preview_update` downloads, works everything out and
changes nothing; `apply_update` does it as one undo step. On the default path nobody's ratings are changed; the
`ratings` switch (off by default) is the one exception, see Rating refresh below. The app presents the switch as two
modes (**Roster update** / **Roster + ratings**). `preview_update` takes an optional `bases` map
(`{str(player id): [rating before the refresh, what it wrote]}`) that the app keeps per build/slot and player; the core
uses it so defencemen and goalies keep their anchor across runs and an already-refreshed roster plans no rating change
(up to date). A hand edit or a restored backup makes the current rating differ from `written`, so it becomes the new
base. Write it with `save()` as any other edit (backup, read back, verify).

`preview_update(options=None, refresh=True, teams=None, progress=None, bases=None)` -> `Update`
`apply_update(skip=(), take=(), progress=None)` -> Edit plus `done: {switch: count}` and `failed: [str]`

- `options`: `{switch: bool}`; a switch left out has its default. `core.update_options()` ->
  `[{key, label, note, default, source}]`, in the order to show them.
- `refresh=False` works from the saved downloads only. `refresh=True` downloads again, except parts under 10 minutes old.
- `teams`: NHL codes (`['MTL']`) to look at; default all 32. Just the lines of one club:
  `preview_update({'moves': False, 'create': False, 'releases': False, 'numbers': False, 'letters': False, 'lines': True}, teams=['MTL'])`
- `progress(text, done, total)` is called from the calling thread, often; an exception raised in it cancels the call
  and leaves the roster as it was.
- `apply_update` plans again against the roster as it is now, from the downloads and options of the last preview.
  Without one it raises `SyncError` (`code 'preview'`).

| Switch | Default | What it does | Source |
|---|---|---|---|
| `moves` | on | Puts every real NHL player who is in the game on his NHL club | NHL.com |
| `create` | on | Makes the real NHL players the game does not have. The overall is estimated from this season's numbers. | NHL.com |
| `releases` | on | Players on an NHL club here but on no real list: to the AHL club that lists them when that is known, else to the free agents. Injured players Daily Faceoff lists with a club stay there. | NHL.com, Daily Faceoff |
| `numbers` | on | Real jersey numbers | NHL.com |
| `letters` | on | C and A as worn in each club's last game. A captain who missed it keeps his C. | NHL.com game reports |
| `lines` | on | The real lines, pairs, goalies, PP1-2 and PK1-2. Spots nobody real is found for, and the units the site does not list, are dealt. Clubs with no usable page get dealt lines. | Daily Faceoff |
| `ahl` | off | Puts players who are in the game on the AHL club that lists them | theahl.com's feed |
| `ahl_create` | off | Also makes the AHL players the game does not have (a few hundred, estimated ratings); needs `ahl` | same |
| `ratings` | off | **Attribute-based rating refresh (approximate — not EA-accurate).** Rewrites the attributes behind the overall of matched NHL players from up to three seasons of NHL.com numbers and NHL Edge, by position and playing type; the overall follows them. Defencemen keep much of their stored rating (trust 85/60/50% by age, cap 15/10); nobody on an NHL club roster ends under 75 (skipped players under it are lifted to 75, marked low); goalies have their own age curve. Skipped when a player has too little data or fewer than ten like players exist. See Rating refresh below. | NHL.com, NHL Edge |

**Update**: `{options, sources: [{key, name, as_of, saved, problem, detail}], changes: [Change], conflicts: [Change], notes: [str],
teams: [{code, name, game, real, matching, after}], counts: {switch: n}, ratings: [Rating]}`. `matching` is how many of the `real` players are on
the club now, `after` how many will be. `ratings` lists every matched NHL player the rating refresh looked at
(empty when its switch is off).

**Change**: `{key, switch, kind, id, name, position, team, text, reason}`. `team` is the NHL code it concerns, `text` the
whole change in words (`'Toronto -> Montreal'`), `id` is `None` for a player to be made. `kind`: `move create release number letter
lines`. Pass keys in `skip` to leave changes out.

**Conflicts** are changes that would undo something the user did by hand (moved, created, traded or released a player, gave a
number or letter, set a club's lines). They are not made unless their key is in `take`. What was done by hand is remembered
with the slot between sessions (in the cache folder).

### Rating refresh (approximate — not EA-accurate)

Part of the update, behind the `ratings` switch (off by default). `nhl24_core/rating_refresh.py` holds the model and its
reasoning. It writes attributes only (`players.set_attributes`), never the overall on its own: the stored overall moves
by what those same attributes are worth in `ovr_calc`'s fitted formula (`players.overall_after`), as when a card is
edited. A change is one tickable `Change` of `kind 'rating'`, `switch 'ratings'`, key `rating:<id>`, one per player;
the player's type, role, position, potential and X-Factors are not touched.

The model is **performance-anchored**: per-60-minute production (points, goals, assists, shots, power-play goals) over
up to three seasons weighted toward the current one, shrunk toward the position group's mean by minutes played (or
shots for save %) for small samples, plus ice time, power-play usage, plus/minus and defensive-zone share (NHL Edge
too), and an age curve that lifts young players and trims older ones. That becomes a target overall; attributes get a
metric-driven profile and a uniform shift weighted by position and playing type, solved so `ovr_calc` values them at
the target. An attribute is written only when it would move by at least 2 points. A group under 10 players is skipped.
Defencemen keep much of their stored rating (`D_TRUST_AGE`: 85% model at 23 and under, 50% at 24-28, 35% at 29+;
`D_CAP_AGE`: lifts at most 15 / 10; `D_DROP_AGE`: drops at most 4 / 3 / 2) because their defensive value is not in
these numbers. Goalie numbers
only nudge the stored rating (`GOALIE_TRUST` 0.3 of the gap, at most `GOALIE_MAX_MOVE` 4 points) plus their own age
curve (`GOALIE_AGE_TABLE`, declining from 33 and steep after 35): save percentage alone does not say how much of it is
the goalie and how much is the defence in front of him. Both anchors are relative to the rating before the first
refresh (`bases`, falling back to the current rating when it no longer equals what the refresh wrote). A target under
`FLOOR` (75) is lifted to 75, and a skipped player on an NHL club roster under 75 is lifted to 75 as well by the same
attribute shift and reported as `low` reason "below the 75 roster minimum". A roster of another format fails closed
and is not floor-lifted. Attribute shares (`_weights_for`) depend only on numbers and playing type, never on the
current attributes, so running the refresh again over a roster it already changed plans no change.

**Rating**: `{id, name, team, team_name, position, type, bucket, overall, new_overall, confidence, reason, attrs: [{key, label,
old, new}]}`. `confidence`: `'high'` (two or more seasons of enough games, a full season's games — 82 skaters, 40
goalies — and NHL Edge numbers for skaters), `'low'` (at least one season of enough games but fewer games, one season or
no Edge numbers; computed the same way and written when ticked), `'skipped'` (no season of 20 NHL games for skaters,
10 for goalies, no type or ratings, or a roster format this does not read; nothing written). `reason` says why for
`low` and `skipped`, and `new_overall == overall` when nothing changes. A `skipped` player raised to the 75 roster
floor is reported `low` with the floor reason. Sources: the current season's and the two
before it (`club-stats/<club>/<season>/2`), and NHL Edge (`edge/skater-comparison/<id>/<season>/2`) for the current
season.

## Strategy

`strategy_layout()` -> `[{title, fields: [StrategyField]}]`. Titles: `Team`, `Forward Line 1-4`, `Defence Pair 1-3`.

**StrategyField**: `{field, label, kind, low, high, confidence, note, options | words}`
- `kind: 'choice'`: `options` is a list of words, the value is the index
- `kind: 'slider'`: `words` is `[left, right]`, `low`-`high` the range
- `confidence`: `'proven'` or `'likely'`; for `likely`, show `note` (a sentence)

`strategy(team)` -> `{team: Team, available, values: {field: int or None}, mixed: {field: [values]}}`. `available` is false for a
team with no strategy row. `mixed` is always empty: one field is one value in the save.

`set_strategy(team, values)` -> Edit. Unknown fields and values out of range raise `EditError`.

There is no Penalty Kill or Power Play choice: NHL 24 replaced both with new fields, and which of them is which could not
be shown. They keep their values. See `docs/STRATEGY24.md` for the evidence behind every field.

## Undo, problems, saving

| Method | Returns |
|---|---|
| `undo()` / `redo()` | `{message, players}`; `EditError` when there is nothing. The bytes are exactly as before. |
| `edits()` | `[{id, kind, message, changes, players, when}]`, newest first, undone ones left out. `kind`: `player create move trade release lines repair strategy csv update` |
| `discard()` | Takes back every edit since it was opened or last saved; redo is cleared |
| `problems()` | `{blocking: [Problem], warnings: [Problem]}` |
| `save(slot=None, name=None, backups=None, overwrite=False)` | SaveResult |

**Problem**: `{rule, message, team, player}`. Blocking ones are damage the edits made (a roster row without a player, a player
on two clubs, a goalie in a skater's spot, a line spot held by nobody or twice, a table over its size, a strategy value out of
range). The same kind of damage already in the file when it was opened is a warning, as are roster oddities the game
accepts (two players with one number, a wrong number of letters, an empty roster row).

**SaveResult**: `{slot, label, folder, backup, size, changed_tables: [tag]}`; `backup` is a Backup id, or `None` when the slot was new.

`save` in order: refuse while `nhl24.exe` runs; refuse blocking problems; check that the slot on disk is still the one opened;
copy the slot to the backup folder and compare the copy; write the new slot to a temporary folder beside it; read that back,
check every CRC, the `CRCValue` text and that the database equals the one in memory; rename the old folder away and the new one
in; delete the old one. A failure at any step puts the old folder back. After saving to another slot the Roster is that slot.
Undo still works after a save. Backups are never deleted by this package.

If the power fails between the two renames, the next `list_slots`, `open_slot` or `save` puts the old slot back.

## Known limits

- Contracts, salaries and portraits are not exposed.
- `CRCValue` holds nine checks. Eight cover one table each and are kept right. The first covers a group of tables in an order
  known for NHL 19 but not for NHL 24; it is left as it was, as the Roster Tool does.
- "Custom Roster 1 to 15" is NHL 19's list; NHL 24 is assumed to show the same.
