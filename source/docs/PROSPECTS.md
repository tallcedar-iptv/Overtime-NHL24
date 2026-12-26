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
  gets a roster row on a club Franchise keeps (his own CHL or European club when the game has it, else the emptiest
  CHL club, else the emptiest European one; European clubs only for players born 2004 or later on the game's
  calendar), plus refilled lines. Never a national team, teams 264-268 or the free agents (Franchise drops
  prospects there), and no team-0 key-only rows. A new prospect no such club has room for is not added; the plan
  names him. Drafted amateurs no club
  keeps are folded into the 2027 class and therefore also map to game 2024 (see "Rights mode" below); undrafted 2028 prospects map to game 2025, and 2029, 2030 and 2031 to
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

## Bundled seed (2027 to 2030)

`nhl24_core/prospects_2027.seed.json` holds **677 real prospects** as of 2026-12-25:

| Real class | Game draft | Players |
|---|---|---|
| 2027, with undrafted and unsigned older players | 2024 | 247 |
| 2028 | 2025 | 250 |
| 2029 | 2026 | 150 |
| 2030 | 2027 | 30 |

Every player has a published birth date and a source. The sources are listed in the seed's `credits` and in `NOTICE.md`.

On a copy of a real roster save the update adds 639 players and updates 38 who were there already. All of them go to CHL
and European clubs, no other player's overall changes, and a second Check finds nothing to do.

## Draft-board order (option, off by default)

`nhl24_core/prospect_board.py`, on the Patch tab's Prospects card as **Order real prospects by public rankings** and
**Make the strongest first-rounders surer**. Both are off by default; off, the plan is made exactly as before
(`load_plan(board=None)`).

What it fixes. The model derives role (`QoMA`), likelihood (`mBef`) and current overall from one number, the player's
place, plus a few hand-set extras that are not monotone in it (+1 overall a year past 19, +1 likelihood for thin
stats). Two players of one class can then sit on the game's board in the opposite order to the public lists; real
players rated high on scoring alone can be pushed under the 2027 class's ranked players, or the other way round.

What it does. `calibrate(entries, certainty=0)`: per real draft class and position group (F, D, G) the class's own
(role, likelihood, overall) triples are sorted best first by `board_key` and handed out in real-board order: the
public consensus rank where the player is on public lists, else the model's place (both on the scale of an NHL draft
position). It is a permutation, so each class's distribution of overall, role, likelihood and peak is unchanged:
nobody's potential goes up; some players get a lower overall or role than the model gave them. Peak, group ratings and
attribute targets are made again from the new triple with the model's own rules, so a card stays one the game takes.

The surer step (`certainty=32`, only with the order): the first 32 of each class's real board who have strong public
evidence (two or more public lists, or an NHL first- or second-round pick whose stats the model could read) get one
likelihood step; never a role or an overall. It is the only part that can raise a peak, by one or two (31 players on
the bundled seed).

What the player sees. The Check list says, for each reordered player, what the model gave him; the summary counts the
reordered and surer players, and a note says that no rating was added. Apply, Undo and Save are the usual ones: the
option changes only what the plan holds.

**The one assumption.** How NHL 24 sorts its draft board is not published. `prospect_board.BOARD_KEY` is the key the
order is built for: `'tier'` (role, then likelihood, then overall; the comment in `prospect_model.py`) or `'overall'`
(CHANGELOG 0.1.23). It is `'tier'` until the in-game check says otherwise; changing it is that one line.

The in-game check (`tools/draft_board_probe.py`, sheet `tools/draft_board_probe_sheet.csv`): apply the update with the
option off, save, start a new Franchise and write each named player's position on the first draft's board in the sheet's
`seen_position`. The sheet's players are picked (`probe_players`) so the two keys disagree on as many pairs as possible
(8 on the bundled seed; `if_tier` / `if_overall` give each key's prediction among real players). Then
`python tools/draft_board_probe.py tools/draft_board_probe_sheet.csv` counts which way each of those pairs went and names
the key, or says the board did not tell them apart. If every 20+ year old sits far down whatever his ratings, the board
has an age discount that reordering cannot fix (the H4 hypothesis); keep the option off then.

With rights mode on, drafted players are in no draft class, so the order neither moves them nor hands their ratings to
anybody else. Fill in the probe sheet with all three options off.

## Rights mode (option, on by default since 0.1.31)

**Keep drafted players with their NHL club** on the Prospects card (`board_rights`; `rights=True` of `load_plan`,
`preview` and the time shift's two previews). It is about players an NHL club drafted but has not signed
(`drafted_amateur`: 80 on the bundled seed, Letourneau, Hage and Perron among them).

- **Off:** all of them go into the game's 2024 draft.
- **On:** each is written as a prospect of the club that holds him today, and is in no draft class. He goes to the same
  junior or European club as with it off. No NHL or AHL roster changes, and nobody is dropped.

| field | written | why |
|---|---|---|
| `vgWu`, `ccjU`, `tTfW` | club, round, **overall** pick | his real draft |
| `YKzW` | real draft year - 3 (2024 -> 2021) | moves as far as his birth date |
| `dbBW` | the club that holds him today; without NHL.com, the one that drafted him | the club with his rights |
| `GowQ` | 1 | meaning unknown; 1 on every rights-held player off the NHL and AHL clubs, 0 on undrafted ones |
| `BQVU`, `oENT` | 0, draft year + 1 | `BQVU`'s meaning is unknown; the common pattern on those players |

The last two rows copy what a real roster holds (304 such players with nothing in `DECd`: `GowQ` 1 on all, `BQVU` 0 on
283, and `oENT` one year after the draft on 263 of those). The other 21, Danny Nelson among them, have `BQVU` 1 and
`oENT` 0. Players who were unsigned are in both groups, so neither field says "signed". If the game ignores rights mode,
that second pattern is the next thing to try.

A drafted player whose club the game does not know, or whose draft year, round or overall pick the data does not give,
is left out by name with the reason; the others are applied. Turning the option off and applying again puts the same
players back in the draft.

**Checked in the game** on 26 December 2026: in a new Franchise 78 of the 79 drafted prospects found kept their NHL
club, Letourneau on Boston and Nesbitt on Philadelphia among them.

### Who holds whom (`nhl24_core/prospect_rights.py`)

Rights are traded, so the club that drafted a player is not always the one that holds him. Check reads NHL.com's public
player search, which lists every player an NHL club holds with that club (about 2,000 in one page), and its club
prospect lists and last four drafts. Nothing is kept up by hand. Drafted players the bundled list does not have are
added and rated on their pick and age. Without a connection the bundled list is used and the card says so.

The club lists leave many picks out. One of the first two rounds who is on none is read from his own NHL.com page
(`PAGE_ROUNDS`; about 100 pages the first time, kept for a week). ARI is read as UTA (`code`). A player who has played in the
NHL never lends his club to a prospect with a similar name (`Holders`).

### Drafted players the game already has

`in_game` finds the drafted players in the game's own roster, by birth date and name, and the update writes to their row:
their club's rights off the NHL and AHL clubs, their real draft on them. Someone who could be two people is left out. When
NHL.com names no holder, a pick of the last two drafts is his drafting club's; an older one is left alone. This needs a
roster on Franchise ages; on real dates a note says to check again after they were applied. A recent pick on an AHL club is
raised to what his pick and age give, and never lowered.

A Franchise club has about 50 places, its NHL and AHL players included, and lets go of the rest itself. So a club
keeps its best 8 unsigned prospects (`KEEP`, a choice, not measured) and the others go into the 2024 draft.

### The draft class is the birth date

Franchise ignores `YKzW` on an undrafted player and works his class out from his birth date: the year he is 18 by 15
September (2,573 of 2,573 undrafted players of a new Franchise). A prospect older than the first class would be a free
agent nobody sees, so he is written with his birthday in the year his class needs, and the list says how much younger he
is. When he signs with an NHL or AHL club the roster update gives him his real date back. The time shift never moves such
a player.

### The draft-round bump

A drafted player who goes into the draft again gets 3, 2 or 1 overall for round 1, 2 or 3 (`DRAFT_BUMP`), and a
first-rounder one likelihood step, so that he is not found among the late picks. A design choice, not fitted to anything.
It is left out while the public-rankings order is on.

## Next steps

1. Keep the bundled seed credited and facts-only. The 2030 class can grow once those players reach junior leagues.
2. Add non-Canada WJC 2027 rosters and tournament stats after the WJC finishes, plus user-triggered refresh/CSV import
   for rankings/Europe/WJC entries (no network at startup or tab open).
3. Test the game 2024/2025 draft classes in a new Franchise/Season draft (load the saved custom roster first), continue
to base `nhl_game.db`/mode DB coverage if needed, and add backup/journal metadata.
