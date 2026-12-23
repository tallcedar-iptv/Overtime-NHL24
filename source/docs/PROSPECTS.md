# Prospects update — model and data core (2027 draft class)

This is the data/model foundation for the optional 2027 prospects update. It is offline and deterministic; nothing
here fetches from the network or applies to the game automatically. The game-facing Patch toggle and apply path are the
next step.

## Files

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
    `season_stats.csv`, `rankings.csv`, `tournaments.csv`) into a valid canonical dataset;
  - `dataset_summary(dataset)` and `dataset_hash(data)`.
- `nhl24_core/prospect_update.py` — headless game apply on an open roster `World`:
  `load_plan()`, `preview(world, dataset=...)`, `apply(world, plan_or_dataset, skip=...)`. It creates
  `YKzW=target-1900` (127 for 2027), `vgWu=ccjU=tTfW=dbBW=0`, `VrPQ=0` (matches stock; in-game draft-pool test still
  recommended), generic heads, rookie/junior flags, exact model attributes/growth fields; matching CHL/Europe club
  row plus refilled lines, or team-0 `ZBac` key only (not in `VoEQ`). Existing matching players outside NHL/AHL are
  updated in place, so re-running the same dataset plans no changes; NHL/AHL players are left alone. Prospects without
  an exact birth date are skipped with a reason rather than guessing.
- `tests/core24/test_prospect_data.py` and `tests/core24/test_prospect_update.py` — validation, derived features,
  model enrichment determinism, merge, CSV import, missing-birthdate/goalie handling, seed plan and a gated real-save
  preview/apply/idempotency roundtrip.

## Model summary

Model version: `prospects-0.1`; features version: `1.0.0`. Inputs are up to two regular seasons of box-score data
(GP/G/A/points), league NHLe factor, age, height/weight, draft slot and consensus ranking, and optional WJC
roster/played flags. The model is deliberately conservative and flags low confidence; it does not pretend to replace
the calibrated NHL/AHL Centre Ice ratings model, and NHL/AHL roster players are out of scope (`centre_ice` owns them).

Limitations of this first model:

- Goalkeeper save percentage/shot volume are not yet in the canonical season schema, so goalie outputs use the
  prototype's league baseline/shrinkage and are lower confidence; a later schema revision can add optional `sv_pct`,
  `shots_against`, `gaa` fields without changing existing rows.
- European and non-Canada WJC data are manual/CSV inputs for now; CHL and College Hockey News are the clean automated
  sources identified in the source report.
- No franchise start-date changes and no BeAGM save editing; stock 2023–2026 classes are not mass-deleted.

## Data provenance and credits

Facts carry `provenance` entries with source id, date, URL, credit and method; credits are declared at dataset level.
A dataset is only valid when every provenance source has a credit. The planned precedence for refreshes is: shipped
seed/coefficients → shipped manual overrides → user-triggered allow-listed cache → user CSV/manual overrides. Raw
scraped pages are never stored in the repository; per-user cache will live under the app data folder when refresh
fetching is added. Public sources credited in `NOTICE.md`.

## Next steps

1. Bundled curated, credited 2027 seed dataset (`nhl24_core/prospects_2027.seed.json`): 37 players (27 undrafted 2027, 9 drafted amateurs, 1 2028 context; 54 season rows, 11 WJC named). Keep refreshes credited and facts-only.
2. Headless game apply is implemented and verified on a copy of a real save (`prospect_update.py`). Next: add the
   off-by-default **Prospects update** toggle/preview/apply/undo UI in Patch (separate from Roster update / Roster +
   ratings), wire it to the open RosterCustom save, then add backup/journal storage and optionally base `nhl_game.db`
   and mode DBs after in-game testing.
3. Fill exact birth dates for the 14 seed players missing them (Tankathon-only) via CHL/CHN profile fetches so they
   can be created in game; add optional user-triggered fetch with local cache and CSV/manual fallback for rankings,
   Europe and non-Canada WJC entries; no network at startup or tab open.
