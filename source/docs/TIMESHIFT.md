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

`default_offset(today)` = the calendar year the real season started in (it turns over in July, after the draft) − 2023.

- 2026-12-25 → 2026 − 2023 = **3**. It becomes **4** on 2027-07-01, when the real 2027-28 season starts.
- It must equal the prospects update's draft mapping (real 2027 class → game 2024 draft = 3). `prospects_preview`
  refuses any other offset, because a mismatch would make every draftee one or more years too old or too young.
- "About four years" is right from July 2027; today it is three.

## What moves

For every named player (`world.named()`), by `delta` = target offset − the offset that player is on now:

| field | what | rule |
|---|---|---|
| `qFnd`, `JKLp`, `Kswi` | birth date | moved back `delta` years; 29 February lands on the 28th |
| `YKzW` | draft year | moved with the birth date for drafted players and for stock undrafted classes, so years since the draft stay real; **255 (undrafted)** stays; a prospect from the prospects dataset who is still undrafted keeps his class (the prospects update owns it: 2027 → 2024, 2028 → 2025) |
| `GKKz` | year field the prospects update writes as birth year + 28 | moved with the birth date, only when it holds a plausible year (1950–2100) |

No contract-year or rookie-flag field is named in this roster format (`players.BLANK` clears the template's career
and contract bytes on a new player, and Franchise generates contracts itself), so none is touched. The prospects
update's rookie/junior flags do not depend on the year.

Stock undrafted prospects of the real 2024–2026 classes who are not in the prospects dataset (and were not moved to an
NHL club by the roster update) end up with a draft year that has passed in the game: undrafted free agents. In reality
their draft has happened too.

## Idempotent and reversible without a marker in the save

The roster's calendar is **measured**: real players whose birth dates are known — 32 well-known NHL players
(`ANCHORS`) and every prospect in the dataset with an exact birth date — are found in the roster by surname, first name
(`update.same_first`) and month/day; the year difference is how far that row is shifted. The roster's offset is the
value at least 80% of at least 3 references agree on.

- A plan moves each player from where he is to where he should be, so running it twice plans nothing.
- The app's undo restores bytes; nothing else needs undoing. `undo_plan(world)` (= `plan(world, 0)`) takes a roster
  back to real dates; going from 3 to 4 is one `plan(world, 4)`.
- A player measured on his own (a prospect added later with a real birth date by an old-style run) is moved by his own
  amount, so a mixed roster is repaired, not shifted twice. If that would leave two players with the same name and
  birth date, the plan lists them under `duplicates`.
- A wrong anchor cannot move anybody: a reference counts only where name and month/day agree, and the roster's offset
  is the agreed value.

## Fail closed

- Any value the save cannot hold (birth outside `players.BIRTH` = 1900-01-01 … 2020-12-31, draft year outside the
  8-bit field) → the plan's `blocked` names every player and `apply` writes nothing.
- A roster whose calendar cannot be measured (fewer than 3 references, or references that disagree) → refused unless
  the caller passes `assume_current` (0 = real dates).
- A plan made before something changed → `apply` refuses (it checks every value it planned from).

## The roster update and the prospects update on a shifted roster

- **Roster update** (`Roster.preview_update` / `apply_update`): `update.Run` pairs the game's players with the real NHL
  by birth date with one year of slack; on shifted dates it would make a second copy of every player. `Roster._plan`
  now runs it through `timeshift.on_real_dates`: on a shifted roster it moves the roster to real dates, runs the update,
  and moves everybody (players it created too) back. An unshifted or unmeasurable roster runs exactly as before; a
  partly shifted one is refused with a message to run the time shift first.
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
  `apply_all(...)`; `apply_to_roster(roster, offset=None, **kw)` = `apply_all` as one undo step (`kind` `timeshift`).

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
3. A real 2025/2026 draftee still unsigned shows draft rights with a past draft year, not a future one.
4. Stock undrafted 2024 prospects now on a past draft year show as undrafted free agents and can be signed.
5. Sim through one season and the 2024 draft: draftees sign and age normally (`GKKz` behaves).
