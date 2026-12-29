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
| `Cancelled` | `cancelled` | The player cancelled a check that was downloading pages (`Web`/`each` and `prospect_rights.gather` stop) |
| `FranchiseError` (in `nhl24_core.franchise`, not `core`) | `franchise` | A Franchise folder missing, a roster save given, or a damaged/unknown Franchise; `str(e)` is one plain sentence |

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
| `overall_of(role, groups)` | `int`: the proven overall formula (`floor((sum(weights * groups) + 30) / 100)`, clipped 40-99; 791/799 exact and 799/799 within 1 on the 799-row snapshot); the only overall writer for the raw-stat engines |
| `estimate_groups(record, today=None)` | `(groups or None, reason)`: raw-stat -> groups from one offline skater/goalie record (`cur`/`prev`/`prev2` features or raw season rows; see Ratings Model below); no network; honest `(None, reason)` when sources are missing |
| `plan_estimated(world, placed, data, bases=None, edited=None, today=None)` | `FeedPlan` shape: raw-stat ratings plan against `world` from `sources.gather` data (`nhl`, `stats`, `ratings`, `moneypuck`, `ahl_stats`); rates every NHL and AHL player, leaves outside-scope players unchanged and counted separately; changes nothing and never fetches |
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
`['#RRGGBB', '#RRGGBB']` from the roster, or `None`. Names come from the roster itself: an old one still says Arizona for Utah. When the app opens a Tallcedar-native build's roster it turns on a display-only override with `set_utah_display(on=True)` on the roster: team 23 is then named Utah (full name Utah Mammoth, short UTA, Utah colours) in every team name and lookup, while the save bytes stay unchanged; rosters of the other builds keep the roster's own names. `players` counts everybody whose club it is (for national and classic teams: everybody
on the team's roster rows), `rostered` those with a roster row. `problems` is a list of sentences. Free agents:
number 0, name `'Free agents'`.

**PlayerRow**: `{id, first, last, name, number, position, group, age, birth_year, type, type_name, role, role_name,
potential, overall, letter, hand, team, team_code, team_name, parent, rights, dressed, rostered, gold, silver}`.
`type` is `'SNP'`, `type_name` `'Sniper'`; `role` is the number behind `role_name` (`'Top 6 F'`); `potential` is
`HIGH`, `MED` or `LOW`; `letter` is `'C'`, `'A'` or `''`; `parent` the owning NHL club's code or `''`; `rights` the short name of the NHL
club that holds the rights of a player outside the NHL and the AHL (`'Detroit'`), else `''`; `gold` an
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
| `edit_player(id, changes)` | `changes` keys: any Field key (`first`, `last`, `number`, `birth`, `height`, `weight`, `hand`, `position`, `type`, `letter`, `overall`, `role`, `potential`, `speed`, ...), plus `gold` (code) and `silver` (list of codes). Editing attributes sets the overall to what Franchise works out from them (see Overall); typing only `overall` moves the attributes to back it. `position` stays within the group. Giving a `C` takes it from the team's present captain; at most 3 letters on a team. |
| `create_player(spec)` | See Create. The Edit also has `id`, the new player. |
| `move_player(id, team)` | To any playable team with room (40 players at most); `0` releases. He joins as a scratch. The best player left of his group takes the line spots he leaves; a spot nobody can take is a blocking problem until somebody does. |
| `trade(ids_a, ids_b)` | An id or a list on each side, any sizes, two clubs. One for one in the same group: each takes the other's line spots. |
| `release(id)` | Same as `move_player(id, 0)` |
| `franchise_fix(ids=None, keep='stored')` | Makes the attributes and the overall agree for every player `franchise_check` lists (or for `ids`). `keep='stored'` re-solves the attributes so the shown overall stays; `keep='attributes'` sets the overall to what the attributes give. |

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
| `match_jerseys(game, leave_out=(), keep=())` | Edit: the jersey lists of the installed game's `nhl_game` database (bytes, or `jerseys.read` of them). `leave_out`: `(team, style)` of new jerseys that stay out. A new home or away jersey always comes in, what the roster already lists follows the game, and `hHbv` is always taken whole. EditError when a team would lose its home or away jersey. `keep`: `(team, style)` of the roster's own jerseys that stay though the game does not list them, with their gear colours |
| `add_jersey(team, art, era, folder, kind=2, light=None, source=None, game=None, name='')` | Edit: one more jersey on a team's list, any team's: `art` is `kOtt`'s artid (`jerseys.arts`), `era` and `folder` the make and look. `source`: the team it comes from, whose gear colours in `hHbv` are copied. `xjgw` stays sorted by team and number. EditError when the team has it, or the list or the team is full |
| `remove_jersey(team, style, art=None, name='')` | Edit: takes a jersey off a team's list, and the gear colours of foreign art (`art`: the team's own) with its last jersey. Never the team's last home or away one |
| `jersey_lists()` | The roster's own lists as `jerseys.read` gives them; `jerseys.entries` and `jerseys.compare` read them, `jerseys.teams` the game's team names |

## CSV

`export_csv()` -> text (one row per named player with a rating; the Roster Tool's columns).
`preview_csv(text)` -> `{players, changes: [{id, name, changes: [str]}], errors: [str]}`; changes nothing.
`import_csv(text)` -> Edit plus `errors`. Columns read: `ovr role pot gold silver1-5 attr:* gattr:*`; a row counts only when
id, first and last name match the open roster.

## Update to today's NHL

One pair of calls brings the open roster up to today's real rosters: `preview_update` downloads, works everything out and
changes nothing; `apply_update` does it as one undo step. On a time-shifted roster (docs/TIMESHIFT.md) both match players on real dates and put the roster back on its calendar afterwards. On the default path nobody's ratings are changed; the
`ratings` switch (off by default) is the one exception. The app presents exactly two modes: **Roster update** and
**Roster + ratings**. Roster + ratings runs today's roster/line update and the calibrated Raw-stat Ratings
model for every NHL and AHL player in the same preview/apply/undo step (MoneyPuck.com public `seasonSummary` CSVs +
NHL Edge + NHL.com club stats for NHL players; AHL hockeytech stats for AHL players; no fetch at app start, tab show,
Apply, Undo or Save). There is no third mode and no ratings-file picker or import: the app never reads or exposes
`ratings.json`. `preview_update` takes an optional `bases` map
(`{str(player id): {start, prior_g, written, league}}`) that the app keeps per build/slot and player; the core uses it
so a second Check after Apply plans no rating change (idempotent) and a hand edit or restored backup makes the current
rating the new base. Write it with `save()` as any other edit (backup, read back, verify).

`preview_update(options=None, refresh=True, teams=None, progress=None, bases=None, cache=None, today=None, used=None)` -> `Update`
`apply_update(skip=(), take=(), progress=None)` -> Edit plus `done: {switch: count}` and `failed: [str]`

`cache`: a folder whose `web/` holds the same cache records (`sources.Web(folder=...)`) so a check reads only from an update file; `today`: a `date` used for contracts, young AHL players, fill-ins and the Ratings Model (default today); `used`: a dict filled with the page records the check read (`sources.gather` and `prospect_rights.gather` take the same `cache`/`used`). The date is kept with the preview and `apply_update` re-plans on it.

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
| `contracts` | on | Gives NHL players, and AHL players under 25 an NHL club holds, who have no contract an estimated one: $900,000, entry level with 1 to 3 seasons by age, two seasons from 25. Contracts that are there stay. | Estimated from age |
| `releases` | on | Players on an NHL club here but on no real list: to the AHL club that lists them when that is known, else to the free agents. Injured players Daily Faceoff lists with a club stay there. | NHL.com, Daily Faceoff |
| `numbers` | on | Real jersey numbers | NHL.com |
| `letters` | on | C and A as worn in each club's last game. A captain who missed it keeps his C. | NHL.com game reports |
| `lines` | on | The real lines, pairs, goalies, PP1-2 and PK1-2. Spots nobody real is found for, and the units the site does not list, are dealt. Clubs with no usable page get dealt lines. | Daily Faceoff |
| `ahl` | on | Puts players who are in the game on the AHL club that lists them; AHL players on no AHL list (when most AHL clubs were read) go to free agents | theahl.com's feed |
| `ahl_create` | on | Also makes the AHL players the game does not have (a few hundred, estimated ratings); needs `ahl` | same |
| `ratings` | off | **Ratings Model.** Roster + ratings: rates every NHL and AHL player in the open roster from raw stats with the fitted ratings model (MoneyPuck.com + NHL Edge + NHL.com club stats for NHL; AHL hockeytech stats for AHL), maps groups to card attributes and writes the overall the attributes give to `hFLF`. Players outside the NHL/AHL scope (ECHL, European, junior, legacy, free agents) stay unchanged and are counted separately; players with few games are rated from earlier seasons and age with a low-confidence reason, and players with no usable numbers keep their rating. See Ratings Model below. | MoneyPuck.com, NHL Edge, NHL.com, AHL hockeytech |

**Update**: `{options, sources: [{key, name, as_of, saved, problem, detail}], changes: [Change], conflicts: [Change], notes: [str],
teams: [{code, name, game, real, matching, after}], counts: {switch: n}, ratings: [Rating]}`. `matching` is how many of the `real` players are on
the club now, `after` how many will be. `ratings` lists every NHL/AHL row the ratings model looked at
(empty when its switch is off). When `ratings` is on, `counts` also carries `ratings_total` (all rated roster players
evaluated by the model, NHL/AHL plus outside scope) and `ratings_outside` (ECHL/European/junior/legacy/free agents
left unchanged), so the app can show total evaluated, NHL/AHL modelled and other leagues unchanged without inflating
the skipped count; the plan's outside-scope note is included in `notes`.

**Rating**: `{id, nhl_id, name, team, team_name, position, league, type, overall, new_overall, groups, weeks, status, confidence, reason, attrs, notes, tier, S, season, grow}`. One raw-stat rating row (the same shape as **CiRating** below): `league` is `'NHL'` or `'AHL'`, `overall` the current overall, `new_overall` the model target, `groups` the six skater or three goalie groups, `status` `change`/`same`/`skipped`, `confidence` `high`/`medium`/`low`, `attrs` the changed card attributes in card order, `notes` the plain notes. A `change` row is one tickable `Change` with key `rating:<id>`.

**Change**: `{key, switch, kind, id, name, position, team, text, reason}`. `team` is the NHL code it concerns, `text` the
whole change in words (`'Toronto -> Montreal'`), `id` is `None` for a player to be made. `kind`: `move create release number letter
lines`. Pass keys in `skip` to leave changes out.

**Conflicts** are changes that would undo something the user did by hand (moved, created, traded or released a player, gave a
number or letter, set a club's lines). They are not made unless their key is in `take`. What was done by hand is remembered
with the slot between sessions (in the cache folder).

### Ratings Model (raw stats)

Part of Roster + ratings, behind the `ratings` switch (off by default). `nhl24_core/centre_ice.py` holds the plan and
the attribute mapping; `nhl24_core/ratings_model.py` is the model (pure standard library, no I/O); its fitted constants
are in `nhl24_core/ratings_constants.py` (generated, aggregate coefficients only: no player data, no ratings list, no
statistics). It runs inside `update.Run` on the copy that is previewed and on the real roster when applied, so roster
moves/lines and rating changes are one preview, one undo step and one save. There is **no** runtime ratings-file loader,
picker, import or third Patch mode; a ratings list (`ratings.json`) is calibration-only and the app never reads it, and does not need one: the model is worked out from raw numbers
and applies to every player the sources cover, including players no list has ever rated.

**What the model is.** A least-squares model fitted once, offline, on public statistics against a published Centre Ice
rating list that stayed on the developer's computer (the rating idea is Centre Ice's; this is an independent
reimplementation; see `NOTICE.md`). The fit is `tools/fit_ratings_model.py` (stdlib; takes the developer's own copies of
the web cache and the list through `--raw`/`--snapshot`; `--cv` prints held-out numbers, `--write` rewrites the constants).
`tools/validate_ratings.py --model` rates the players of such a list with the shipped model and gates the result; it is
skipped without `OT24_CI_SNAPSHOT` and the app never reads the file.

**Scope and counts.** Every player on an NHL club (1-32) is rated by `ratings_model.rate`, every player on an AHL club
(37-68) by `ratings_model.rate_ahl`. Players outside those leagues (ECHL, European, junior, legacy, free agents) are left
unchanged and counted separately as `outside`; they are not listed as skipped rows. A player with no usable numbers keeps
his rating (`status='skipped'`, `confidence='low'`, a plain `reason`). The plan's `counts` is `{change, same, skipped,
unmatched, outside, total, nhl_ahl}` with `change + same + skipped + unmatched == nhl_ahl` and `nhl_ahl + outside ==
total`; `feed.row_count` is the number of NHL/AHL rows in `plan['rows']`, with `feed.total_rows` and `feed.outside`.

**NHL skaters (C/LW/RW as F, D separately).** Per-season rates per 60 minutes of ice time from MoneyPuck.com
(`situation=all`: goals, expected goals, primary and secondary assists, shots, hits, blocks, takeaways, giveaways,
penalty minutes, on-ice expected goals for and against, game score, zone starts, faceoffs), blended over the current and
two earlier seasons with weights 0.6/0.3/0.1 (by ice time) and shrunk toward the role mean by `hours / (hours + 4)`;
volume (log ice hours, this season and over three), TOI and points per game; NHL Edge top speed, bursts per hour of this season (Edge counts this season only), shot speeds (a
player with no Edge row is rated by a second fit without them); age, height, weight from the roster's own bio. The 31 features go through
a ridge model on z-scores clipped at +/-3 to the six groups; each group is rounded to 1..99 and the proven formula gives
the overall.
**Prior and thin data.** `prior` is the mean of the roster's first-seen rating plus a growth term (`+2.08`, `+2.18` per
year under 25, `-0.50` per year over 31) and the same model run on the two earlier seasons only (a league-average player
when there are none). Growth is added once, to the first-seen (original) rating: `bases.json` keeps that `start`, the
season it was first seen in (`since`) and `grow` (False when growth was not added). The age terms of the growth use
his age in that season, so the prior does not fall every year he gets older (what he does later is in the statistics). Growth is decided per player. A player with a stored entry (same name) keeps his first-seen `start`, `since` and
`grow` whatever his rating is now, so a hand edit, Franchise progression or a restored save never adds growth again. A
player without an entry starts from the rating in the roster, which is taken to be from `ratings_model.STOCK_SEASON`
(2023, the stock rosters of the game): growth is added, unless the roster is shown to be a current one. That is decided
from the model's own numbers (no prior, three seasons of data) for the NHL skaters who have no entry and at least
20 hours of ice time over three seasons, so it works in preseason and October too: if there are at least 100 of them and
the median "model minus roster" is 0.75 or less, the roster is current (a 2023 roster sits near +2, a roster the model
wrote near 0); fewer players or a doubtful median never switch growth off (`ratings_model.roster_is_current`). The result is
stored only through the entries: rows written under a "current" verdict keep `grow` False, and a slot whose entries are
mostly `grow` False passes that on to its players without an entry (a partly applied slot does not change its other
targets). A "stock" verdict is never stored, it costs nothing to work out again. A player whose stored entry no longer
matches his rating (`written` differs) is held like a current-roster player (see below). `who` is a six-character tag of
the name only (the NHL.com id is missing while he is in the AHL, so a call-up keeps his entry): an entry that does not match
the player now holding that world id is ignored, an Apply drops the entries of players no longer in the plan, and of this
build's slots that no longer exist on disk. **HOLD.** For a player whose rating is a current one but not vouched for
(a roster judged current, or a rating moved since it was written), the model's number replaces the rating only when it
differs by more than `HOLD` = 1. Measured on 796 dev rows and the 9,000-player test world: HOLD off, 1 and 2
give, for three repeated lost-bases passes (MAE on the dev rows) 0.888/0.923/0.940, 0.884/0.903/0.906 and
0.884/0.888/0.888; for a current roster that is the target plus or minus 3 (dev rows, MAE after the Check) 0.808, 0.957 and 1.283. HOLD 2 left
a noisy current roster at MAE 1.27 against 0.81 without a hold, off lets repeated passes creep (0.94), 1 keeps both
inside 0.92 and 0.96. N4 note: after Franchise progression of 2 or more points a Check pulls those players back toward the
model's number (they are outside HOLD); untick them in the preview to keep the progression. AHL players of a current roster
are kept as they are. A player with three games or fewer this season, or under 5 hours of NHL ice time in three
seasons, gets the prior and never the shrunk new numbers (low confidence, with the reason). Otherwise the result is
`gp / (gp + 3)` of the model plus the rest of the prior.
**Weekly behaviour.** `S`, the season's reference, is the prior at the first run of a season; it is kept in
`rosterupdate/bases.json` next to `start`, `written` and `season`, and is dropped when the season changes or the
roster rating was changed by hand. A rise over `S` counts in full, a fall counts 0.8 of the way, and nobody ends more than
6 below `S`. Every run is worked out again from the raw numbers, so the same input always gives the same result.
**Goalies.** MoneyPuck.com goals saved above expected per shot, shrunk save percentage, high-danger and rebound control,
games, start share and wins from NHL.com, AHL save percentage and games, age: ridge (lambda 15) to reflex, control and
athletics. A goalie with no games in three seasons gets the prior (roster rating plus growth), no groups. A goalie with one to three games
this season is rated like a thin skater: the mean of his earlier seasons' model number and the roster rating plus growth
(only the roster rating when there are no earlier seasons), low confidence.
**Confidence.** high: 20+ games and 15+ ice hours (goalies 10+ games); medium: more than 3 games and 5+ hours, or the
club-stats fallback; low: the prior path, any AHL player, a thin sample. `groups` is empty when only an overall could be
worked out; the player's own attributes are then moved to it and keep their shape.
**When a source is down.** MoneyPuck.com missing: skaters are rated from NHL.com club stats alone (its own fitted
constants, confidence at most medium) and goalies keep the roster rating plus age. Edge missing: the player is rated
with a second fit made without the Edge terms (`SKATER_NO_EDGE`; with MoneyPuck.com down, the Edge terms take the means
of the fit), so the overall barely changes (held-out MAE 0.97 against 0.96, bias +0.10). AHL stats missing: AHL players keep their rating. Every source missing: nobody gets
an invented number.
**Measured accuracy** against the rating list used for the fit (one weekly snapshot, 2026-12-21; 5-fold by player, 3
seeds; the stock NHL 24 roster rating as the prior): all 796 players MAE 0.96, within 1 79.6%, within 3 97.5%; F 0.84, D
1.05, G 1.45; players with 20+ games 0.79; low confidence about 2.2 (within 3 82%). Club-stats-only fallback, more than 3
games: F 0.83, D 1.16. The full fit on the same data: MAE 0.86. Where it does not match: players with three games or
fewer and prospects (the list uses information we do not have), injured or returning stars, exact rounding (about 40%
exact), goalies, AHL players.

**AHL players.** `sources.gather` adds the `ahl_stats` part (bootstrap seasons/teams + `view=players&season=<id>&position=
skaters` and `position=goalies&qualified=all` for the current and two earlier regular seasons) using the existing `Web`
cache and user-triggered Check only. Players are matched to the game's AHL clubs by normalised name + role (F/D/G), with
team/club and position disambiguating same-name players. `rate_ahl` gives an overall only (no groups), always low
confidence. It is fitted on the 106 skaters the list rates who have AHL numbers and little NHL time (held-out MAE 2.47,
within 3 73%; a constant gives 2.68): AHL box scores say little about NHL level and no ice time is published. So it only
nudges the roster rating: no growth is added for AHL players (a 19-year-old rated 58 stays near 58), the AHL numbers
move the rating by what they say against those call-ups (production, not the call-up level), only players whose roster
rating is at the call-up range (`st_lo`, fading in to `st_hi`) are moved at all, and nobody moves more than
`AHL_MAX_MOVE` (3). Players with fewer than 5 AHL games keep their rating. AHL players who are not close to the NHL have
no published target, so that part is untested.

The overall formula is PROVEN against the 799-row calibration snapshot: F weights shoot 16, puck 16, sense 16, skate 20,
physical 10, defense 22; D shoot 9, puck 11, sense 10, skate 11, physical 9, defense 50; G reflex 60, control 20,
athletics 20; `overall_of(role, groups)` = `floor((sum(weight * group) + 30) / 100)` clipped to the Overtime schema range
40-99. Mapping group ratings to NHL 24 card attributes is ESTIMATED (`SKATER_ATTR_OFFSET`, `GOALIE_ATTR_OFFSET`, goalie
`vision` = `floor((reflex + control) / 2 + 0.5)`, `faceoffs` only for centres); all 25 skater and all 19 goalie card
attributes are covered exactly once using `players.tags(group)` and `players.card(group)`. Only changed attributes are
passed to `players.set_attributes`; then `world.set_rating(w, 'hFLF', target)` writes the proven overall directly (not
`ovr_calc.apply_delta`). The attributes are the model's attribute shape shifted by `overall.solve` so NHL 24's own formula gives that overall, and `new_overall` is the value achieved. Player type,
role, potential, position, number, letter and X-Factors are left alone. A change is one tickable `Change` of kind
`'rating'`, switch `'ratings'`, key `rating:<id>`, one per player; `skip` with that key leaves that player alone.

Credit: **MoneyPuck.com** for the public
seasonSummary CSVs (free for non-commercial use, listed public CSVs only, local per-user cache, no redistribution),
**NHL.com and NHL Edge** (api-web.nhle.com: rosters, club stats and Edge numbers, user-triggered, per-user cache,
nothing redistributed), the **AHL hockeytech feed** (theahl.com's statviewfeed) and **Centre Ice** for the rating idea. Credit shown in
About/CORE24/README/CHANGELOG/SETUP.

**FeedPlan**: `{rows, counts, unmatched, notes, feed}`. `rows` contains every NHL and AHL player in the open roster
(change, same, or skipped with a low-confidence reason); outside-scope players are counted in `counts['outside']` and
not listed. `counts` is `{change, same, skipped, unmatched, outside, total, nhl_ahl}`; `unmatched` is the subset with
status `'unmatched'` (always empty in this engine); `notes` holds summary notes including the outside-scope count; `feed`
is `{season, weeks, source, row_count, total_rows, outside, warning_count, warnings}` where `row_count` is the modeled
NHL/AHL row count (`len(rows)`), `total_rows` all rated roster players and `outside` the out-of-scope count.

**CiRating**: `{id, nhl_id, name, team, team_name, position, league, type, overall, new_overall, groups, weeks, status,
confidence, reason, attrs, notes, tier, S, season, grow}`. `tier` is `model`, `blend`, `prior` or `ahl` (empty on a kept row);
`S` and `season` are the season's frozen reference and its label, kept in `rosterupdate/bases.json`; `grow` is False when the roster was judged current, so no growth was added to the start. `id` is the roster player id, `nhl_id` the NHL.com id for NHL rows (`None` for AHL),
`league` `'NHL'` or `'AHL'`, `overall` the current roster overall, `new_overall` the target, `status` one of
`change`/`same`/`skipped`/`unmatched`, `confidence` `'high'`, `'medium'` or `'low'` (`low` for few games, little ice time, the prior path and every AHL player), `groups` the six skater or three goalie groups (empty when skipped), `attrs` entries `{key, label, old, new}`
(changed attributes only, in card order), and `notes` plain notes (low games, prior season used, no Edge, changed by
hand, set by hand). Each row's per-row key is `rating:<roster player id>`.

## Overall

NHL 24 **Franchise recomputes every player's overall from his attributes** and ignores the stored `hFLF`. For players nobody
touched the two agree (2251 of 2251 measured). `nhl24_core/overall.py` is the only place that knows the formula: our own
least-squares fit (weights in `overall_weights.json`, regenerate with `tools/fit_overall.py`; F = C/LW/RW, D = LD/RD, G),
95.35% exact and 99.64% within 1 against the 3657 skaters of a Franchise save (96.7% exact on all 9067 rated players of a stock roster). The few slightly negative weights (endurance, pokeCheck) are kept: clipping them to 0 drops it to 87.5%. `solve` moves only attributes with weight 0.01 or more (not fighting, discipline, aggression, and not faceoffs for anyone, a centre included: their weight is 0.004 for F and 0.008 for D). `value(kind, attrs)` is the overall; `solve(kind, base, target,
movable=None, profile=None)` shifts the movable attributes by one common amount so `value` hits the target.

**Invariant: every write of `hFLF` equals `overall.value()` of the attributes written.** Writers: `players.write_overall`
(card edit with only an overall, `create`, Make Franchise-ready), `players.edit` (attributes typed: the overall follows),
`prospect_update._write_prospect` and the Ratings model (both solve the model's attribute shape to the projected overall). Both pass only the attributes `default_movable` allows, so for an existing player fightingSkill, discipline, aggression and faceoffs keep the value on his card (the model does not set them). A new prospect is made from a template of his position: those four, and every attribute the model has no target for, are the template's; the model's shape is then set on the movable attributes and shifted to the projected overall.
The old `ovr_calc` stays in `vendor/` for reference and is used only by the unused `rating_refresh.py`.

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
| `edits()` | `[{id, kind, message, changes, players, when}]`, newest first, undone ones left out. `kind`: `player create move trade release lines repair strategy csv update franchise` |
| `discard()` | Takes back every edit since it was opened or last saved; redo is cleared |
| `problems(odd=True)` | `{blocking: [Problem], warnings: [Problem]}`; `odd=False` skips the oddities (numbers, letters, Franchise overall), about 2.4 times faster, for callers that need only `blocking` |
| `franchise_check()` | `{count, rows: [{id, name, team, stored, franchise}]}`: players whose stored overall is 2 or more from what Franchise works out (at most 500 rows); cards the formula gives 99 for (rounded up: Lemieux raw 98.7, Gretzky 98.9, not a clamp) with a stored overall of 95 or more are left out; `players.edit` has no such exclusion, so editing one of their attributes still writes 99. Needs an in-game check of what Franchise shows for them |
| `save(slot=None, name=None, backups=None, overwrite=False)` | SaveResult |

**Problem**: `{rule, message, team, player}`. Blocking ones are damage the edits made (a roster row without a player, a player
on two clubs, a goalie in a skater's spot, a line spot held by nobody or twice, a table over its size, a strategy value out of
range). The same kind of damage already in the file when it was opened is a warning, as are roster oddities the game
accepts (two players with one number, a wrong number of letters, an empty roster row, and rule `franchise_overall`: one summary item when `franchise_check` finds players; it never blocks Save).

**SaveResult**: `{slot, label, folder, backup, size, changed_tables: [tag]}`; `backup` is a Backup id, or `None` when the slot was new.

`save` in order: refuse while `nhl24.exe` runs; refuse blocking problems; check that the slot on disk is still the one opened;
copy the slot to the backup folder and compare the copy; write the new slot to a temporary folder beside it; read that back,
check every CRC, the `CRCValue` text and that the database equals the one in memory; rename the old folder away and the new one
in; delete the old one. A failure at any step puts the old folder back. After saving to another slot the Roster is that slot.
Undo still works after a save. Backups are never deleted by this package.

If the power fails between the two renames, the next `list_slots`, `open_slot` or `save` puts the old slot back.

`slots.swap_folder(source, savedata, name, skip=())` puts a raw save folder (not a roster database), such as a Franchise
`BeAGM<n>`, in for `savedata/name` with the same lock, refusal while `nhl24.exe` runs, temporary folder beside it, read-back
comparison and two renames. `skip` names files not copied (a backup's own note). `tidy` recovers a `BeAGM<n>` folder left
between the renames the same way as a roster slot. `slots.FRANCHISE_SLOTS` is 15 (`BeAGM0` to `BeAGM14`; `BeAGM15` and up are the game's backups, never written);
`slots.free_franchise(savedata)` returns the lowest free name or `None`; `slots.put_franchise_copy(source, savedata, name,
verify=None)` writes only into a free name: it locks, refuses while playing or when the name is taken, copies beside,
compares every file, calls `verify(temp folder)` before the swap and removes only its own temp folder on failure. It never
replaces an existing save.

## Franchise saves

`nhl24_core.franchise` reads an NHL 24 Franchise folder (`BeAGM<n>` with `DATA` and `INDEX`) without changing it.
It is separate from the roster engine above and returns dataclasses, not JSON-ready dicts.

| Function / method | Returns |
|---|---|
| `open_folder(folder)` | `Franchise`: `slot`, `season_date` (a `date` from `__SaveLoadMetaData`'s `SeasonYear`), `clubs` (128 `Club`), `players`, `packed`, `roles` |
| `save_info(folder)` | `{slot, is_backup, backup_of, club}` without reading players: `is_backup` and `backup_of` come from the save's own `__SaveLoadMetaData` (`IsBackup`, `CurrentSaveId`), never from the slot number; `backup_of` is the zero-based `CurrentSaveId` of a backup or `None` (an own save has -1 when new and the slot it was loaded from after that, which is not checked); the outer frame is decoded to prove the save is readable |
| `Franchise.pack()` | `(INDEX, DATA)`: the save put together again. Unchanged frames reuse their original bytes; changed frames are re-encoded |
| `unpack(data, index)` | `Packed`: INDEX entries, outer `Frame`, inner `Frame` list with `decoded` bytes that may be changed before `pack` |
| `pack(packed)` | `(INDEX, DATA)` from a `Packed` |

A `Fact` has `value` and `how`: `'sure'` (text from the save, database tables, metadata date, or values two saves agree
on), `'likely'` (comparison-only offsets such as overall and contract), or `'unknown'` with `value is None`. Draft
year/round/pick/club are `'sure'` because same-state copies agree on all common drafted ids as well as being fixed
record offsets; overall, contract and rights stay `'likely'`. A `Club` has `number` (1-128), `name`, `city` and
`short`. A `Player` has `index`, `first_name`, `last_name`, `name`, `club` (current club), `age` (from birth date on
the season date; a future birth date is `unknown`), `overall`, `contract_years`, `contract_amount` (dollars, stored u16
x $5,000), `draft_year`, `draft_round`, `draft_pick`, `draft_club`, `rights` and `id`, each a `Fact`. Unknown or deleted
rows are `unknown`, never guessed.

The reader finds the BeAGM record and metadata by name (regardless of INDEX order), decodes the outer LZ4 frame after
the leading `0x01`, finds inner frames by their magic and identifies roles by structure, not tags or position: a
`DB\0\x08` stream whose `codec.tables` and `bad_crcs` pass (the database), a stream with the padded-name record
structure (the player records), the club table (128 rows with city/full/short names and `vfEq` 0..127) and the roster
rows (`dXSB`/`XSWT`/`sVRt`/`QgFs`/`toWX`). Deleted DB08 rows (marked by a table's `last_bit`) are skipped. Missing,
duplicate or damaged roles raise `FranchiseError` with one plain sentence, never a partial result. `season_date` is
also available as `Franchise.date`.

`source/tools/franchise_outline.py folder` prints a names-free outline (season date, inner frame sizes and roles,
table/CRC/club/record counts, how many facts are sure/likely/unknown); a damaged save prints one sentence and exits 1.

### Changing a copy

`nhl24_core.franchise` can change exactly three fields of a player's record inside a **copy**: contract years
(`base + 238`, one byte, 0..8), contract amount (`base + 87`, u16 little-endian in steps of $5,000, $0..$327,675,000)
and rights club (`base + 336`, signed byte: club number 1..32 minus one, or -1 for none), with
`base = record_start + 0x41`. These are the fixed fields from `_shared/facts/franchise-save.md`; `01` shows them as
`likely` Facts because the game does not name them, and every other field stays read only.

`open_folder` keeps the copy's raw `(INDEX, DATA)` on `Franchise.raw`. `check_edit(fr, index, years, amount, rights)`
validates one complete edit and returns `{index, name, old, new}`; it refuses a player whose record is not fully
understood (no sure id, contract/rights bytes that do not match the read player, rights byte outside -1..31), a bad
amount or years, or a rights club outside 1..32, each with one plain sentence. `pack_edits(fr, edits, slot=None)` takes complete
edits (`[{index, years, amount, rights}]`), first proves that every file in `fr.pack()` equals the one in `fr.raw` byte for byte (NHL 24 can leave gaps, old
bytes at the end or a file in two pieces when it saves over a save; the copy is written without them), writes only the
changed bytes on a copy of the record frame, writes the copy as an own save of `slot` (or the source slot when None):
the BeAGM INDEX entry is renamed, `__SaveLoadFileInfo` and `__SaveLoadMetaData` say `"IsBackup":false` and
`"CurrentSaveId":-1` in the JSON layout they already had, reuses untouched 64-KiB blocks, re-encodes touched blocks
and the outer frame with their LZ4 checksums, and decodes the result again: it raises unless only the wanted record
bytes, those save-info values and the checksums differ, all other inner streams and outer gaps are byte-identical,
the DB checks are still right and the non-BeAGM INDEX records keep their bytes (their offsets may move with the save
info). It returns `(INDEX, DATA, report)` with `report['slot']`, leaving the source untouched, and refuses a save whose
unchanged pack is not exact (`03` writes `blocked.md` if that ever happens). `verify_copy(folder, fr, edits,
packed=None)` reads a beside copy back from disk and compares the raw pair, every player and `sce_sys/param.sfo`'s
`MAINTITLE`/`SAVEDATA_DIRECTORY` with the expected result.

## Known limits

- Contracts are only filled in where a player has none (`contracts.py`, an estimate from his age); salaries and portraits
  are not editable.
- `CRCValue` holds nine checks. Eight cover one table each and are kept right. The first covers a group of tables in an order
  known for NHL 19 but not for NHL 24; it is left as it was, as the Roster Tool does.
- "Custom Roster 1 to 15" is NHL 19's list; NHL 24 is assumed to show the same.
