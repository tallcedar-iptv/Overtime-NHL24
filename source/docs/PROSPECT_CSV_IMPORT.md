# Hand-filled prospect import (CSV)

Use this when you want prospects the bundled seed does not have, or newer numbers than it has. You copy facts by
hand from public pages (Elite Prospects, NHL Central Scouting, team sites, rankings) into four CSV files, and
`prospect_data.import_csv_folder(folder, base_dataset=None)` turns them into a canonical dataset. No network is
used. The files in `docs/prospect_csv_templates/` are ready to copy; delete their example rows first.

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
- `birth_date`: `YYYY-MM-DD`. A player without one is skipped by the game update with a reason.
- `position` (`C`, `LW`, `RW`, `D`, `LD`, `RD`, `G`, or `LW/C`), `position_group` (`F`, `D`, `G`), `shoots` (`L`/`R`).
- `height_cm`, `weight_kg`, `nationality` (3-letter code such as `CAN`, `SWE`).
- `draft_class_year`, `roster_status` (`undrafted_amateur`, `drafted_amateur`, ...), `include_in_draft_pool_default`
  (`true`/`false`), draft columns when drafted.
- `current_team`, `current_league_id`, `current_team_level` (`junior`, `euro_junior`, `euro_pro`, `ncaa`, ...).
- `source_ids`: `;`-separated ids of where the facts came from. Each one becomes a credit and a provenance entry.

### season_stats.csv

- `season` as `YYYY-YY` (`2026-27`), `season_type` (`regular_season` rows are rated), `league_id`, `team`, `gp`.
- Skaters: `goals`, `assists`, `points`. A blank `points` cell counts goals plus assists.
- Goalies: `sv_pct` as `0.918` or `91.8`; or leave it blank and give `saves` and `shots_against` (or
  `goals_against` and `shots_against`). `gaa`, `minutes`, `wins`, `losses`, `ot_losses`, `shutouts` are optional.
  Without a save percentage a goalie is rated at his league's average.
- `league_id` takes the schema ids (`ohl`, `whl`, `qmjhl`, `ncaa_big_ten`, `shl`, `liiga`, `j20_nationell`,
  `usntdp_u18`, ...) or a common spelling of them (`lhjmq`, `SM-liiga`, `NLA`, `Extraliga`, `Big Ten`, `NTDP`,
  `J20`). An unknown id falls back to `league_name`. `prospect_data.unknown_leagues(dataset)` lists rows that still
  have no NHL-equivalency factor (they are rated with the cautious UNKNOWN factor).

## Rules the importer keeps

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

Seasons are aged by the NHL draft cutoff: a player's age on September 15 of the season's first year. Everyone in one
draft class is 17 in his draft season, whatever his birth month.
