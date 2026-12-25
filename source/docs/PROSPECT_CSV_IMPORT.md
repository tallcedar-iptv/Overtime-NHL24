# Hand-filled prospect import (CSV)

Use this when you want prospects the bundled seed does not have, or newer numbers than it has. You copy facts by
hand from public pages (Elite Prospects, NHL Central Scouting, team sites, rankings) into four CSV files, and
`prospect_data.import_csv_folder(folder, base_dataset=None)` turns them into a canonical dataset. No network is
used. **Save CSV templates** on the Patch tab's prospects card puts the four files into a folder you pick (they live in
`nhl24_core/prospect_csv_templates/`). Put your own rows in place of the example ones; an untouched example row
(an `example-` id with the name `Example Forward` or `Example Goalie`) and the stats under its id are never imported, and
the Patch card lists it as left out. A row that keeps the example id or the example name but not both is refused.

## What the importer reads

- CSV as Excel saves it: "CSV UTF-8", plain "CSV" (Windows-1252) or "Unicode Text"; comma, semicolon or tab
  between cells. With semicolons or tabs a decimal comma (`183,5`) is a decimal point.
- Dates as `YYYY-MM-DD`, `14.03.2009`, `3/14/2009` or `14/3/2009`. A date such as `3/4/2009` is read the way the
  other slash dates in the same file are written, and refused when there is none to go by.
- Extra columns of your own are ignored; a column name that is almost one of the template's is reported.
- At most 5 MB and 20,000 rows a file.

## The four files

| File | One row per | Needed |
|---|---|---|
| `prospects.csv` | player | yes |
| `season_stats.csv` | player, season, league and team | to rate the player |
| `rankings.csv` | player and ranking list | no |
| `tournaments.csv` | player and tournament (WJC) | no |

Every row in the last three files names a `prospect_id` that is in `prospects.csv` or in the base dataset.

### prospects.csv

- `prospect_id`: lower-case slug plus birth year, unique (`gavin-mckenna-2007`).
- `name`: the full name. `first_name` / `last_name` are optional and win over `name` when filled. Use them for
  double surnames such as `Vilmer` + `Salén Forsberg`, which can't be told from a middle name. Suffixes (`Jr.`,
  `III`) and particles (`Van`, `de la`, `St.`) stay with the surname without them.
- `birth_date`: `YYYY-MM-DD`. A player with only a birth year is added to the game as born on 1 July, and the list says
  the day is an estimate; one with neither is skipped with a reason.
- `birth_year`: fill this (or type just the year under `birth_date`) when only the year is published. No day is stored:
  the record keeps the date empty and is marked `birth_year_only`.
- A new player with a blank `draft_class_year` gets the first draft he is old enough for (18 by September 15), 2027 at
  the earliest. With a blank `roster_status` and `include_in_draft_pool_default` he is an undrafted amateur in the pool.
- `position` (`C`, `LW`, `RW`, `D`, `LD`, `RD`, `G`, or `LW/C`), `position_group` (`F`, `D`, `G`), `shoots` (`L`/`R`).
- `height_cm`, `weight_kg`, `nationality` (3-letter code such as `CAN`, `SWE`).
- `draft_class_year`, `roster_status` (`undrafted_amateur`, `drafted_amateur`, ...), `include_in_draft_pool_default`
  (`true`/`false`), draft columns when drafted.
- `junior_draft_league` (`OHL`, `WHL`, `QMJHL`, `CHL_IMPORT`), `junior_draft_year`, `junior_draft_round`,
  `junior_draft_overall`: his place in a junior league's own draft. League, year and overall are needed together. This
  is not an NHL ranking and never counts as one. Older files that hold it in `rankings.csv` under a source such as
  `whl_draft_2026` are read as a junior pick.
- `current_team`, `current_league_id`, `current_team_level` (`junior`, `euro_junior`, `euro_pro`, `ncaa`, ...).
- `source_ids`: `;`-separated ids of where the facts came from. Each one becomes a credit and a provenance entry.
  A new player with none gets `hand_entry`.
- A new player needs `name`; an id is used on one row only.

### season_stats.csv

- `season` as `YYYY-YY` (`2026-27`), `season_type` (`regular_season` rows are rated), `league_id`, `team`, `gp`.
- Skaters: `goals`, `assists`, `points`. A blank `points` cell counts goals plus assists. When only one of
  `goals` and `assists` is blank, the points give it. Points alone are rated as they are; without the split he is a
  two-way player unless his other stats say otherwise. Points alone that contradict goals and assists already there
  for that season are refused.
- Goalies: `sv_pct` as `0.918` or `91.8`; or leave it blank and give `saves` and `shots_against` (or
  `goals_against` and `shots_against`). `gaa`, `minutes`, `wins`, `losses`, `ot_losses`, `shutouts` are optional.
  Without a save percentage a goalie is rated at his league's average.
- `league_id` takes the schema ids (`ohl`, `whl`, `qmjhl`, `ncaa_big_ten`, `shl`, `liiga`, `j20_nationell`,
  `usntdp_u18`, ...) or a common spelling of them (`lhjmq`, `SM-liiga`, `NLA`, `Extraliga`, `Big Ten`, `NTDP`,
  `J20`). An unknown id falls back to `league_name`. `prospect_data.unknown_leagues(dataset)` lists rows that still
  have no NHL-equivalency factor (they are rated with the cautious UNKNOWN factor).

## Rules the importer keeps

- **A row for a season the player already has corrects it.** Same season, season type and league, and the same team
  (written shorter or longer). Only the filled cells change. A different team is a second row, as after a trade.

- **Re-importing is safe.** Importing the same folder over its own result changes nothing; provenance is not
  duplicated.
- **Blank cells never erase.** With a base dataset, a blank cell keeps the value that is already there, so an update
  file can hold only `prospect_id` and the columns that changed.
- **Every bad cell is reported at once.** `CsvImportError` lists each problem as `file:line: column: message (got
  'value')`, for example `season_stats.csv:4: gp: expected a whole number (got '12a')`, and has the list in
  `.problems`. Nothing is imported until all of them are fixed.
- **One player, one record.** `prospect_data.find_duplicates(dataset)` finds one player under two ids (same birth
  date, a name that can be the same man's: accents, suffixes, `Yegorov`/`Egorov`-style transliterations, first-name
  nicknames). The game update uses only the richer record and lists the other as skipped.

## Matching players already in the game

The game update matches a prospect to a game player born the same day whose surname is the same, or a suffix,
compound or transliteration variant of it, and whose first name can be the same man's. A player with the same name
but another birth date, or the same birth date but another first name, is never matched.

## Ages

A season's age is the season's first year minus the birth year.
