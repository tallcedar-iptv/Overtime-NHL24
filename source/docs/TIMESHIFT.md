# Time shift — the 2026-27 season on NHL 24's 2023-24 calendar

NHL 24's Franchise starts in 2023-24 and the start year cannot be changed (CHANGELOG 0.1.23). The roster update and the
prospects update write **real** birth dates, so on the game's calendar:

| | real (Dec 2026) | in game, unshifted | in game, shifted 3 years |
|---|---|---|---|
| Connor McDavid, born 1997-01-13 | 29 | 26 | 29 |
| a real 2025 draftee | drafted 2025 | drafted 2025, i.e. in the game's future | drafted 2022, two seasons ago |
| a real 2027-class prospect born March 2009 (game 2024 draft since 0.1.23) | 18 at the 2027 draft | 15 at the game's 2024 draft | 18 at the game's 2024 draft |

`nhl24_core/timeshift.py` moves every date-dependent field of the roster back by one offset so that the game's ages,
draft years and draft classes line up with the real season.

## The offset

`default_offset()` = `draft_offset()` = the prospects dataset's target draft class (2027) - the game draft it is written
into (2024) = **3**. There is one source, so birth dates and draft classes cannot disagree. It does not change with
today's date; it changes when a later dataset targets a later class.

## What moves

For every named player (`world.named()`), by `delta` = target offset − the offset that player is on now:

| field | what | rule |
|---|---|---|
| `qFnd`, `JKLp`, `Kswi` | birth date | moved back `delta` years; 29 February becomes the 28th in a year without one, and comes back when the real birth date is known |
| `YKzW` | draft year | moved with the birth date for drafted players and for stock undrafted classes, so years since the draft stay real; **255 (undrafted)** stays; a prospect from the prospects dataset who is still undrafted keeps his class (the prospects update owns it: 2027 → 2024 ... 2031 → 2028) |
| `GKKz` | year the player can leave as a free agent (stock: birth year + 27 born January to June, + 28 else, or sooner after seven seasons) | moved with the birth date, only when it holds a plausible year (1920–2100) |
| `oENT` | year the player first signed (stock: draft year + 1 or 2) | the same rule |

A drafted, unsigned player the prospects update wrote with its rights option on (`_rights_made`) is on the game's
calendar already, birth date and draft year both, like the rest of that update's players: shifting the roster does not
move his draft year a second time, and going back to real dates leaves him where the prospects update put him.

No contract-year or rookie-flag field is named in this roster format (`players.BLANK` clears the template's career
and contract bytes on a new player, and Franchise generates contracts itself), so none is touched. The prospects
update's rookie/junior flags do not depend on the year.

Stock undrafted prospects of the real 2024–2026 classes who are not in the prospects dataset (and were not moved to an
NHL club by the roster update) end up with a draft year that has passed in the game: undrafted free agents. In reality
their draft has happened too.

## Idempotent and reversible without a marker in the save

The roster's calendar is **measured**: real players whose birth dates are known — 32 well-known NHL players
(`ANCHORS`) and every prospect in the dataset with an exact birth date — are found in the roster by surname, first name
(`update.same_first`) and month/day; the year difference is how far that row is shifted. The roster update also measures
against the NHL and AHL lists it has read. The roster's offset is the value at least two thirds of the voting references
agree on: the anchors when at least 3 are found, else every reference. A few hand-typed birth years therefore do not
block anything, and players added later cannot outvote the established ones.

- A plan moves each player from where he is to where he should be, so running it twice plans nothing.
- The app's undo restores bytes; nothing else needs undoing. `undo_plan(world)` (= `plan(world, 0)`) takes a roster
  back to real dates; going from 3 to 4 is one `plan(world, 4)`.
- A player measured on his own (a prospect added later with a real birth date by an old-style run) is moved by his own
  amount, so a mixed roster is repaired, not shifted twice. If that would leave two players with the same name and
  birth date, the plan lists them under `duplicates`.
- A wrong anchor cannot move anybody: a reference counts only where name and month/day agree, and the roster's offset
  is the agreed value.

## Players who are never moved

- Born before 1922: historical players on the all-time teams, some born in 1900, the first year the save can hold.
- A player the prospects update made whose real birth date is not at hand (a CSV file): he is on the game's calendar
  from the start. He is known by his new-player id, undrafted, a class the game has not drafted, the update's flags.

## Prospects are always on the game's calendar

`prospect_update.preview` moves every birth date by the same three years as the draft classes, also on a roster whose
other players still have real dates. Franchise keeps a prospect only on a CHL club (teams 99-158) or a European one
(163-262, born 2004 or later), so he is never put on a national team, teams 264-268 or among the free agents; one
already there is moved by the next update. Clubs are filled to 32 before any goes to 40.

## Fail closed

- Any value the save cannot hold (birth outside `players.BIRTH` = 1900-01-01 … 2020-12-31, draft year outside the
  8-bit field) → the plan's `blocked` names every player and `apply` writes nothing.
- A roster whose calendar cannot be measured (fewer than 3 references, or references that disagree) → refused unless
  the caller passes `assume_current` (0 = real dates).
- A plan made before something changed → `apply` refuses (it checks every value it planned from).

## The roster update and the prospects update on a shifted roster

- **Roster update** (`Roster.preview_update` / `apply_update`): `update.Run` pairs the game's players with the real NHL
  by birth date with one year of slack; on shifted dates it would make a second copy of every player. `Roster._plan`
  runs it through `timeshift.on_real_dates`: on a shifted roster it moves the roster to real dates, runs the update
  (matching and ratings see real ages), and puts it back. A player the update did not change gets back exactly the bytes
  he had; players it created are shifted; a player who already stood on real dates is shifted and named in the notes. An
  unshifted or unmeasurable roster runs exactly as before; a partly shifted one is refused, naming the players that do
  not match.
- **Prospects update**: `prospect_update.preview(..., birth_shift=-offset)` rates every prospect on his **real** birth
  date (the model's ages, season ages and growth curves are unchanged) and then plans with the shifted date, so
  existing prospects are matched and new ones are created at their real age. `timeshift.prospects_preview` /
  `import_prospects` do this and refuse a roster that is not on the right offset yet.
- **Bulk import of many real prospects**: pass any canonical dataset, or the four CSV templates of
  `prospect_data.import_csv_folder` on top of the seed (`--csv` below). Every prospect goes through the prospects
  update's own planner and apply engine (team rows, capacity, lines, 0.1.23 migration).
- A 0.1.19–0.1.22 save (prospects at 127/128) keeps those draft years through the shift; the prospects import that
  follows migrates them to 124/125 once, as 0.1.23 does.

## API (`nhl24_core.timeshift`)

- `default_offset(today=None)`, `draft_offset(dataset=None)`, `shift_date(text, years)`, `age_on(born, on)`
- `references(dataset=None, extra=(), anchors=True)`, `detect(world, refs)`
- `plan(world, offset=None, *, refs=None, dataset=None, assume_current=None, today=None)` → `{target_offset,
  current_offset, measured, references, votes, agreement, changes, blocked, duplicates, feb29, counts, notes}`; each
  change: `{id, name, club, reason, years, birth_before, birth_after, game_age_before, game_age_after, draft_before,
  draft_after, before, bio}` (game ages on 2023-10-10, the game's opening night)
- `apply(world, plan_or_offset=None, **kw)`, `undo_plan(world, **kw)`, `run_on_real_calendar(world, work, ...)`,
  `on_real_dates(world, work, refs=None)`
- `prospects_preview(world, dataset=None, ..., offset=None, ...)`, `import_prospects(world, plan_or_dataset=None, **kw)`
- `dry_run(world, offset=None, *, dataset=None, prospects=True, ...)` → `{shift, prospects}` on a copy;
  `apply_all(...)`; `apply_to_roster(roster, offset=None, *, message=None, **kw)` = `apply_all` as one undo step (`kind` `timeshift`).

## Command line

```
python tools/timeshift.py SAVEDATA RosterCustom0                     # dry run: every change, nothing written
python tools/timeshift.py SAVEDATA RosterCustom0 --json report.json  # the full report
python tools/timeshift.py SAVEDATA RosterCustom0 --csv my_prospects  # dry run with a bulk CSV import on top
python tools/timeshift.py SAVEDATA RosterCustom0 --apply             # shift + prospects, save (backup first)
python tools/timeshift.py SAVEDATA RosterCustom0 --undo --apply      # back to real dates, save (backup first)
```

`--years N` sets the offset, `--assume-current N` says which calendar an unmeasurable roster is on, `--no-prospects`
shifts only. Saving goes through `Roster.save`, which refuses while the game runs and keeps a backup.

## Check in the game

These need the game; the save format and the tests cannot show them:

1. Load the shifted custom roster, open a player card: McDavid shows 29, Bedard 21, Celebrini 20.
2. Start a new Franchise: the 2024 draft class lists the real 2027 class at 17–18, the 2025 class the real 2028 class.
3. With "Keep drafted players with their NHL club" on, a real 2025/2026 draftee still unsigned shows draft rights with a
   past draft year, not a future one. With it off he is in the 2024 draft class.
4. Stock undrafted 2024 prospects now on a past draft year show as undrafted free agents and can be signed.
5. Sim through one season and the 2024 draft: draftees sign and age normally (`GKKz` behaves).
