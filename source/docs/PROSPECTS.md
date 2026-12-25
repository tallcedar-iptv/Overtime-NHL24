# Prospects update — model and data core (2027 + 2028 draft classes)

This is the data/model foundation for the optional prospects update. It is offline and deterministic; nothing here
fetches from the network or applies to the game automatically. The Patch card exposes the enable switch, Check/preview,
Apply and Undo.

## Files

- `docs/PROSPECT_UPDATES.md` — the repeatable update playbook (rankings, league sources, unsigned draftees, WJC rosters
  and stats especially goalies, schema/goalie fields, validation and release checklist).
- `nhl24_core/prospects_schema.json` — canonical dataset schema (`schema_version` 1.0.0). Facts, derived features and
  model outputs are kept separate so derived/model blocks can be recomputed safely.
- `nhl24_core/prospect_model.py` — deterministic two-season model producing:
  - projected current overall and projected peak overall (40–99 card scale);
  - potential tier (`QoMA` role code) and likelihood (`mBef`: HIGH/MED/LOW → 1/3/5);
  - player type (`QgFs`), confidence and warnings;
  - six skater / three goalie group ratings and card attribute targets using the same mappings as
    `centre_ice.attribute_targets` / `overall_of`.
- `nhl24_core/prospect_data.py` — validation, derived features, model enrichment, merge and flat CSV import:
  - `validate_dataset(data)` / `load_dataset(path=None)` / `assert_valid(data)`;
  - `derive_features(dataset, computed_at=None)` — NHLe factors (`league_strength.csv` seed + public Frozen Tools
    values), age-growth adaptation, transition flags, consensus ranking, shrunk WJC feature and flags;
  - `enrich_dataset(dataset, computed_at=None)` — adds `derived` and required schema `model_outputs` for every
    prospect; validates the result;
  - `merge_prospects(low, high)` — precedence merge preserving provenance, merging seasons/rankings/tournaments by
    their natural keys;
  - `import_csv_folder(folder, base_dataset=None)` — upserts the four flat CSV templates (`prospects.csv`,
    `season_stats.csv`, `rankings.csv`, `tournaments.csv`) into a valid canonical dataset; idempotent, blank cells
    keep existing facts, every bad cell reported as `file:line: column` (see `docs/PROSPECT_CSV_IMPORT.md` and the
    templates in `nhl24_core/prospect_csv_templates/`);
  - `canonical_league_id(league_id, league_name=None)`, `unknown_leagues(dataset)`, `name_parts(...)` and
    `find_duplicates(dataset)` — league spellings, game name split and one-player-two-records detection;
  - `dataset_summary(dataset)` and `dataset_hash(data)`.
- `nhl24_core/prospect_update.py` — headless game apply on an open roster `World`:
  `load_plan()`, `preview(world, dataset=...)`, `apply(world, plan_or_dataset, skip=...)`. It creates
  `YKzW` from the fixed game calendar: real 2027 class -> game **2024** (`YKzW=124`), real 2028 class -> game **2025**
  (`YKzW=125`), because Franchise starts in 2023-24 and the draft year cannot be changed; `vgWu=ccjU=tTfW=dbBW=0`,
  `VrPQ=0` (matches stock), generic heads, rookie/junior flags, the model attribute shape, shifted so NHL 24's formula (which Franchise uses) gives the projected current overall. Every prospect
  gets a visible team row (matching CHL/European club when known, otherwise national junior/worlds/senior team or Top
  Prospects) plus refilled lines; no team-0 key-only rows (Franchise/BeAGM drops them). Unsigned drafted amateurs are
  folded into the 2027 class and therefore also map to game 2024; undrafted 2028 prospects map to game 2025, and 2029, 2030 and 2031 to
  game 2026, 2027 and 2028.
  Existing matching players outside NHL/AHL are updated in place, so re-running the same dataset plans no changes;
  NHL/AHL players are left alone. A prospect with only a birth year is added as born on 1 July and the list says the day is an estimate; one with neither a date nor a year is skipped with a reason.
- `tests/core24/test_prospect_data.py` and `tests/core24/test_prospect_update.py` — validation, derived features,
  model enrichment determinism, merge, CSV import, missing-birthdate/goalie handling, seed plan and a gated real-save
  preview/apply/idempotency roundtrip.

## Model summary

## Several draft classes

The data may hold classes from 2027 to 2035; each is draft eligible under its own year. A record with only a published
birth year keeps `birth_date` null, sets `birth_year` and is flagged `birth_year_only`; `birth_for_game()` gives the
estimate (July 1) to anything that needs a date, and says that it is one. A player of 16 or younger with no games, fewer
than 10 a season, or a league that has no NHLe factor (youth hockey) is rated on his place only, with a low likelihood.
So is an older player with fewer than 10 games who has a place.

## How a rating is made

1. **One place for everybody**: where he would go in an ordinary NHL draft. It is his NHL pick, else his mean rank on the
   public lists, else his junior draft pick. Pick p of a junior league's draft counts as about place 3p, stretched for
   the WHL and QMJHL by their public scoring factors and more for import picks. It is kept in `junior_draft` and never
   enters the consensus rank. With no place, his scoring gives one, never inside the first 33 (2027), 20 (2028) or 8.
2. **Scoring moves the place**: points a game on the NHL scale, this season and the one before at half weight, against
   what drafted players of his place and age score. One step moves the place by about half a step in
   his draft year, and by more each season after it (`PLACE_FIT_AFTER`). A goalie moves a
   little with his save percentage.
3. **The place gives the ratings** for the years left to his draft: current overall (`PLACE_OVERALL` + 6), role
   (`PLACE_ROLE`), likelihood 1 to 6 and the peak the game shows for that role and likelihood (`GAME_PEAK`).

`PLACE_FIT` is fitted on the 2008 to 2019 drafts, from the draft tables and the players' career tables on
en.wikipedia.org (text CC BY-SA 4.0) and the published league factors. With whole draft years held out, the order it
gives agrees better with what players became than model 0.2 did, for forwards and defencemen. For goalies nothing was
shown to work well. Everything else is an ESTIMATE set by hand: the junior draft scale, the goalie step, the limits for
unlisted players, and the spread by class, which follows the game's own prospects.

Model version: `prospects-0.3`; features version: `1.0.0`. Inputs are up to two regular seasons of box-score data
(GP/G/A/points), league NHLe factor, age, height/weight, draft slot and consensus ranking, and optional WJC
roster/played flags. The model is deliberately conservative and flags low confidence; it does not pretend to replace
the calibrated NHL/AHL Centre Ice ratings model, and NHL/AHL roster players are out of scope (`centre_ice` owns them).
Nobody in the pool passes 85 overall before his first NHL game. The current overall keeps the +6 calibration as part of
`PLACE_OVERALL`: the first player of the 2027 class is 76, #32 is 67 and #100 is 58, as in the game's own next class.
Once a player is an NHL regular, the central Ratings Model owns his rating and his potential is the limit.

Limitations of this first model:

- Goalkeeper save percentage/shot volume are optional fields in the schema (`sv_pct`, `shots_against`, `goals_against`,
  `saves`, `gaa`, `minutes`, `wins`, `losses`, `ot_losses`, `shutouts`) on both season and tournament rows. Missing SV%
  uses the league baseline (never 0.0) and is flagged. WJC played rows with ≥3 games and SV% apply a heavily shrunk
  tournament save-percentage adjustment (up to +2.0 peak, 0.4× current). Current seed goalie season rows mostly lack
  SV% data, so they use the baseline and rate 58–59 current / 84–86 peak; future refreshes should collect goalie stats.
- European and non-Canada WJC data are manual/CSV inputs for now; CHL and College Hockey News are the clean automated
  sources identified in the source report.
- No franchise start-date changes and no BeAGM save editing; stock 2023–2026 classes are not mass-deleted.

## Data provenance and credits

Facts carry `provenance` entries with source id, date, URL, credit and method; credits are declared at dataset level.
A dataset is only valid when every provenance source has a credit. The planned precedence for refreshes is: shipped
seed/coefficients → shipped manual overrides → user-triggered allow-listed cache → user CSV/manual overrides. Raw
scraped pages are never stored in the repository; per-user cache will live under the app data folder when refresh
fetching is added. Public sources credited in `NOTICE.md`.

## Bundled seed (expanded 2027/2028 pack)

The credited seed at `nhl24_core/prospects_2027.seed.json` contains **235 prospects** as of 2026-12-24:
- 141 undrafted 2027-eligible amateurs (CHL OHL/WHL/QMJHL, NCAA, USHL/NTDP, European junior/pro, ranked names);
- 35 undrafted 2028-eligible amateurs (CHL 2010/late-2009-born class);
- 59 unsigned drafted amateurs from draft years 2023–2026 (NCAA/CHL original draft rights kept in model pedigree),
  folded into the 2027 draft class by default;
- 17 credited sources with per-fact provenance (CHL HockeyTech, College Hockey News, Hockey Canada, TSN, Daily Faceoff,
  Tankathon, USA Hockey NTDP, Swedish Ice Hockey Association, National League, Kärpät/Ilves, MHL/CSKA, Český hokej and
  HokejPortal.cz, Frozen Tools/MoneyPuck-related methodology references).

On a copy of a real `RosterCustom0`, the update evaluates 227 default-pool prospects (204 new + 23 existing stock
updates), creates 192 in the game 2024 class (`YKzW=124`) and 35 in the game 2025 class (`YKzW=125`), assigns every one
a visible team row, skips 8 (7 missing exact birth date: USHL/Slovak/Czech players; 1 with fewer than 10 games in both
seasons), and re-runs to 227 already-up-to-date with no blocking roster problems. Re-running on an older 0.1.19–0.1.22
save migrates the 127/128 rows to 124/125 and moves team-0-only entries onto teams.

## Next steps

1. Keep the bundled seed credited and facts-only; the 7 remaining missing-DOB players (USHL/Czech/Slovak) can be added
   after a profile refresh, and the 2028 class can grow beyond CHL skaters.
2. Add non-Canada WJC 2027 rosters and tournament stats after the WJC finishes, plus user-triggered refresh/CSV import
   for rankings/Europe/WJC entries (no network at startup or tab open).
3. Test the game 2024/2025 draft classes in a new Franchise/Season draft (load the saved custom roster first), continue
to base `nhl_game.db`/mode DB coverage if needed, and add backup/journal metadata.
