# Prospects update playbook — how to refresh the pack

This is the repeatable runbook for a future agent/owner update of the bundled prospects seed
(`nhl24_core/prospects_2027.seed.json`). The feature is offline at runtime; all gathering is done now, by a person/agent,
with facts + per-fact provenance committed to the seed. Do not add automatic fetching to the app.

## Current snapshot (v0.1.23, 2026-12-24)

- Seed: **235 prospects** / **17 credited sources**.
  - 141 undrafted 2027-eligible amateurs
  - 35 undrafted 2028-eligible amateurs (CHL 2010/late-2009 class)
  - 59 unsigned drafted amateurs (2023–2026 classes), folded into the **2027** canonical class by default; in game that maps to the **2024** draft year
- Apply check on a temp copy of a real `RosterCustom0`: **227 applied** (204 new + 23 existing stock updates), 8 skipped:
  - 7 missing exact birth date: Gunnar Conboy, Oliver Botka, Tomas Selic, Jon Kavcic, Matas Janulis, Daniil Butin, Maxim Simko
  - 1 with fewer than 10 games in both seasons: Douglas Johnsson
- WJC 2027 is **Canada named-roster only** right now; non-Canada teams and tournament stats are the next refresh (see
  WJC section below).
- Credits live in the seed `credits[]`, each prospect's `provenance[]`, and both `NOTICE.md` files.

## Hard rules

- Never modify the repo's `game/` or `game-UPDATE/`, and never touch `S:/`.
- Never kill the owner's `OvertimeNHL24.exe` or `nhl24.exe` processes; tests use temp copies only.
- Do not modify real saves for testing; copy to `%TEMP%` first.
- Keep raw scraped pages out of the repo. Store only factual fields with source id/URL/date/credit in provenance;
  attribution goes in `NOTICE.md` (root and `source/NOTICE.md`).
- Do not bypass login/Cloudflare/auth. **Do not use** EliteProspects or HockeyDB (Cloudflare) or scrape HockeyStats
  (terms prohibit bulk/scraping); the IIHF game-center API returns 401 — never try to bypass it.
- Polite low-rate fetching: sequential requests, ~1 s spacing, browser-like User-Agent identifying local research,
  reasonable request counts.
- **Never invent a birth date, save percentage, draft slot or stat.** Missing means null or skip with a reason. A missing
  goalie `sv_pct` must stay null (the model uses the league baseline); never write `0.0` for missing SV%.
- Apply updates are exact and reversible: seed → `enrich_dataset` → tests → real-save temp-copy preview/apply/idempotence.

## Goalie data (new schema fields)

Goalies matter (WJC breakouts especially), so the canonical schema now accepts these **optional** fields on both
`seasons[]` and `tournaments[]` rows:

- `sv_pct` (0..1 fraction, e.g. `0.927`), `shots_against`, `goals_against`, `saves`, `gaa`, `minutes`,
  `wins`, `losses`, `ot_losses`, `shutouts`

How the model uses them:
- Season rows: `_model_seasons` passes `sv_pct`/`shots_against` through; goalie model shrinks SV% toward the league
  baseline (`K=300` shots) and computes `sv_z` (0.012 SV = 1.0, clipped ±2.5). Missing SV% = league baseline with a
  warning, never zero.
- WJC `tournaments[]` with `status: "played"`: `canonical_to_model_player` aggregates `wjc_gp`, `wjc_sv_pct`
  (from saved shots/goals, or weighted GP average if only SV% exists), `wjc_shots_against` and other goalie stats into
  flags. With **≥3 WJC games** and SV% present, the model shrinks WJC SV% hard toward the league baseline (`K=120`) and
  applies up to **+2.0 peak OVR** (and `0.4×` to current) — deliberately conservative because WJC samples are short.
- Current goalie curve (v0.1.20): seed goalies are 58–59 current / 84–86 peak; missing-SV% goalies use baseline and get
  a warning. Do not turn a 1–2 game WJC hot streak into a superstar: record stats as facts, let the model shrink them,
  and keep confidence low/medium as appropriate.

## Step 1 — decide the snapshot and scope

- Set an `as_of_date` and UTC stamp for this refresh; keep all facts dated.
- Target minimum **100 applied prospects**; keep at least two classes (2027 + 2028 unless owner changes this), plus
  unsigned drafted amateurs from 2023–2026 folded into **2027**.
- Scope rules in the canonical dataset:
  - `undrafted_amateur` (2027 or 2028): `include_in_draft_pool_default = true`, `draft.status = "not_drafted"`.
  - `drafted_amateur` (not on an NHL/AHL roster): `include_in_draft_pool_default = true`, keep real
    `draft {status:"drafted", year, round, pick/overall, team}` and `draft_class_year = actual draft year` for model
    pedigree; the game updater maps the 2027 class to the game 2024 draft (`YKzW=124`).
  - `nhl_roster` / `ahl_roster`: leave out or mark `include_in_draft_pool_default = false`.
  - 2028 players keep `draft_class_year = 2028`, `include_in_draft_pool_default = true`; the updater writes game 2025 (`YKzW=125`).

## Step 2 — rankings and names

Gather named facts (rank, name, position, team/league, list size, author, published date, URL); do not copy article text
or full copyrighted lists into the repo. Store ranking rows on each prospect; `consensus_rank` is derived (mean rank).

Known reachable sources (URLs change; search current pages if stale):

- TSN Craig's List (Craig Button, 64 ranked): `https://www.tsn.ca/nhl/article/craigs-list-michigans-dupont-separating-from-the-pack-at-no-1/`
- Daily Faceoff 2027 rankings (top 50): current URL in the seed `dailyfaceoff_rankings` credit
- Tankathon 2027 mock board (95 picks): `https://www.tankathon.com/nhl/mock-draft`
- For 2028, no ranking board was reachable at the last update; use CHL 2010/late-2009 leaders and federation rosters
  (Tankathon 2028 URL returned 404). Check for post-WJC lists in January.

Resolving aliases and duplicates:
- Merge spelling/punctuation variants (John/Johnny, Cam/Cameron, Alexey/Aleksei, accents, hyphens, apostrophes).
- Dedupe by `prospect_id` first, then exact name+birth, then same **birth date + surname** with first-name aliases.
  Merge seasons/rankings/tournaments/provenance into the canonical record; never leave two rows for one player.
- Resolve ranking-vs-feed team/league conflicts by current official roster and note the conflict in `notes`.
- Priority names: consensus top-ranked players, high-scoring/young CHL + NCAA + European names, and goalies.

## Step 3 — league/player data sources

### CHL (OHL / WHL / LHJMQ) — HockeyTech feeds

Public site key `f1aa699db3d81487`, base `https://cluster.leaguestat.com/feed/index.php`.

- Season IDs: `feed=modulekit&view=seasons&key=...&client_code=ohl|whl|lhjmq&lang=en`
  (2026-27 IDs were OHL 88, WHL 295, LHJMQ 214).
- Player stats table: `feed=statviewfeed&view=players&key=...&client_code=<ohl|whl|lhjmq>&lang=en&season=<id>&stats_type=skaters|goalies&limit=2000`
  (top-20 only without higher limit; use roster endpoints for full coverage).
- Team roster (has DOB, shoots/catches, height, weight, hometown): `view=roster&season_id=<id>&team_id=<id>`.
- Player profile (DOB, shoots, height/weight, full career regular-season + playoff stats, `info.drafts` including NHL
  draft entries): `view=player&player_id=<id>&...`.
- `client_code` for QMJHL is `lhjmq`; map to seed `league_id` `qmjhl`.
- Filter 2027 first-time eligibles by birth window (2008-09-16..2009-09-15; older 2008-born are 2027 re-entries if
  undrafted in 2026); 2028 window is 2009-09-16..2010-09-15. Exclude players with an NHL draft entry from the undrafted
  class; drafted unsigned CHL players can be included as `drafted_amateur` instead.
- Team names may be split across trades (keep each team row); QMJHL team names may come as “City, Nickname” — normalise.

### NCAA — College Hockey News (CHN)

- Skater scoring table: `https://www.collegehockeynews.com/stats/overall.php` (one ~1 MB page).
- Player career/bio page: `https://www.collegehockeynews.com/players/career/<Slug>/<id>` — DOB, hometown, height/weight,
  position, NHL draft line, and every college season.
- For goalie stats, use CHN's goalie leaderboard/player pages (add `sv_pct`, `shots_against`, `saves`, `gaa`, `minutes`,
  wins/losses/shutouts when listed); do not leave goalie SV% at 0.
- Conference IDs: `ncaa_big_ten`, `ncaa_hockey_east`, `ncaa_nchc`, `ncaa_ccha`, `ncaa_ecac`, `ncaa_wcha` (Atlantic
  Hockey/Independent are not among the canonical IDs; note if adding a historical/other row).
- Unsigned drafted NCAA players: CHN bio shows NHL draft year/round/team; include drafted 2023–2026 players with only
  NCAA seasons as `drafted_amateur` folded into 2027. Freshmen/sophomores with strong production are good priority names
  (Michael Hage was added this way).

### USHL / USA NTDP

- USA Hockey NTDP U18 roster/show pages (e.g. `usahockeyntdp.com/roster/show/...`) gave DOB/shoots/measurements/hometown
  and stats for 6 players; use current roster page.
- USHL team rosters/pages are needed for exact DOB of USHL-only names (the last refresh left 5 USHL names missing DOB:
  Gunnar Conboy, Jon Kavcic, Matas Janulis, Daniil Butin, Maxim Simko). Fetch team roster/profile pages instead of
  guessing; add their 2026-27 seasons.

### Europe

- Sweden: `https://stats.swehockey.se/` team rosters (SHL, HockeyAllsvenskan, U20 Nationell) — DOB, position, shoots,
  height/weight, nationality.
- Switzerland: `https://www.nationalleague.ch/api/player/<id>` (2026-27 current; add `?season=2025` for 2025-26 prior
  stats; `?season=2024` etc.). `hand` may be null.
- Finland: club official pages, e.g. `karpat.fi/pelaaja/<slug>`, `ilves.com/joukkue/pelaaja/<slug>/`; federation
  U20/U18 pages for other names.
- MHL/KHL: `mhl.khl.ru` player pages and club official pages (e.g. `cska-hockey.ru/team/staff/<id>/`); KHL API returns
  403 — do not bypass.
- Czech/Slovak: `https://ceskyhokej.cz/player/detail/<id>` (national-team roster pages link player ids; gives DOB,
  shoots, measurements), `hokejportal.cz` for DOB/player lookup. `hokej.cz` returns 403 — do not bypass. The last refresh
  left Oliver Botka (Slovak) and Tomas Selic (Czech) missing exact DOB; resolve via federation/club pages when possible.

## Step 4 — WJC 2027 (do this after the tournament finishes)

The 2027 WJC runs **26 Dec 2026 – 5 Jan 2027**. Before the event the seed has Canada `status: "named"` rows only.
After the event, refresh for **all participating teams** (Canada, USA, Sweden, Finland, Czechia, Slovakia, Switzerland,
Germany, Latvia, Norway — confirm actual participants/rosters):

1. **Rosters + identities:** Hockey Canada roster page; USA Hockey/NTDP; Swedish/Finnish/Czech/Slovak/Swiss federation
   pages; IIHF tournament pages. If a federation page is unreachable, use a manual/CSV entry; never bypass IIHF API
   auth/Cloudflare. Record exact DOB for players not already in the seed.
2. **Tournament stat rows:** for each WJC player already in the seed, update/add a `tournaments[]` row:
   `event_id: "wjc-20-2027"`, `season: "2026-27"`, `team: "CAN"|"USA"|...`, `status: "played"`, `gp`, `goals`,
   `assists`, `points`, `ppg`, `role` if known, `source_id`, `as_of_date`, plus goalie fields below.
3. **WJC goalies — priority:** capture for every goalie who played:
   `gp`, `shots_against`, `goals_against`, `saves`, `sv_pct` (0..1 fraction), `gaa`, `minutes`, `wins`, `losses`,
   `ot_losses`, `shutouts`. Put them on the tournament row with `status: "played"`. The model uses ≥3 GP + SV% with
   heavy shrinkage (up to +2 peak / 0.4× current); a 4-game .950 WJC breakout will get a real boost without becoming a
   franchise goalie automatically. Also add domestic-league goalie season fields wherever available.
4. **New WJC names (especially goalies and breakout skaters):** add any strong WJC performers not yet in the seed:
   - DOB in 2009 window (or 2008 late) → 2027 class if undrafted; 2010 window → 2028 class;
   - drafted unsigned amateurs → `drafted_amateur` folded into 2027 (keep real draft rights in draft fields);
   - if they are already NHL/AHL roster players, leave them out (`nhl_roster`/`ahl_roster`).
   Include decent prior/current season rows (CHL/NCAA/Europe) as well as WJC stats; WJC alone must not be the only
   evidence.
5. Update the seed's scope/notes and `docs/PROSPECTS.md` to say WJC stats are now included (and which teams).

## Step 5 — build/merge canonical JSON

Each prospect object (schema `nhl24_core/prospects_schema.json`, version 1.0.0):

- `prospect_id`: slug + 4-digit birth year, unique (`michael-hage-2006`).
- `identity`: `name`, exact `birth_date` (ISO; required to apply), `position`, `position_group` (F/D/G), `shoots`,
  `height_cm`, `weight_kg`, `nationality` (ISO3 or null), `hometown`, `external_ids` (CHL/CHN/etc ids).
- `draft_class_year` and `status` (roster status, include flag, draft block, current team/league/level/source/date).
- `seasons[]`: `regular_season` rows with `season` (`YYYY-YY`), `league_id` (must be in `league_strength.csv`), team,
  `gp`, `goals`, `assists`, `points` (points = goals + assists), optional pim/plus_minus/shots/age and goalie fields.
- `rankings[]`: factual rank rows (`source_id`, `source_name`, `author`, `published_date`, `list_name`, `rank`,
  `list_size`, `url`).
- `tournaments[]`: WJC `event_id: "wjc-20-2027"`, team, season, status `named|played`, stats incl. goalie fields.
- `provenance[]`: non-empty; every `source_id` must exist in top-level `credits[]`; include `covers`, `fetched_at_utc`,
  `as_of_date`, `url`, `credit`, `license_note`, `method` (`user_fetch`/`browser_export`/`manual_entry`/`csv_import`/`seed`).
- Add new sources to `credits[]` and both `NOTICE.md` rows.

Merge rules:
- Merge into `nhl24_core/prospects_2027.seed.json` (never overwrite existing rankings/tournaments with empty values).
- Merge records by `prospect_id`; if a new object matches an existing player by exact name+birth or same birth+surname
  alias, merge seasons/rankings/tournaments/provenance into the existing record instead of adding a duplicate.
- Re-compute `derived` and `model_outputs` for every prospect with `prospect_data.enrich_dataset` and write the seed
  with stable JSON formatting (example):

```python
import json, pathlib, sys
sys.path.insert(0, r'C:/Apps/PC Gaming/Overtime-NHL24-Github/source')
from nhl24_core import prospect_data as pd
p = pathlib.Path(r'C:/Apps/PC Gaming/Overtime-NHL24-Github/source/nhl24_core/prospects_2027.seed.json')
data = pd.load_dataset(p)
assert pd.validate_dataset(data) == []
enriched = pd.enrich_dataset(data)
assert pd.validate_dataset(enriched) == []
p.write_text(json.dumps(enriched, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
```

## Step 6 — validate against the game

Run from `source/`:

```powershell
py -3.12 -m pytest -q tests/core24/test_prospect_data.py tests/core24/test_prospect_update.py tests/test_patch_roster.py
```

Then preview/apply on a **temp copy** of a real `RosterCustom0` (never the owner's actual save) with network blocked:

```python
import shutil, tempfile, pathlib, sys
sys.path.insert(0, r'C:/Apps/PC Gaming/Overtime-NHL24-Github/source')
import nhl24_core as core
from nhl24_core import prospect_update, sources
sources._get = lambda *a, **k: (_ for _ in ()).throw(AssertionError('network blocked'))
src = pathlib.Path(r'C:/Apps/Overtime-NHL24-0.1.16/emulator/dist/user/home/1000/savedata/CUSA37933')  # or a fresh copy
tmp = pathlib.Path(tempfile.mkdtemp()); shutil.copytree(src, tmp/'CUSA37933')
r = core.open_slot(str(tmp/'CUSA37933'), 'RosterCustom0')
plan = prospect_update.preview(r._world)
print(plan['counts'], plan['draft_classes'], len(plan['skipped']))
res = prospect_update.apply(r._world, plan); r._world.flush()
print(len(res['added']), len(res['updated']), res['failed'], r.problems()['blocking'])
again = prospect_update.preview(r._world)
assert again['counts']['add'] == 0 and again['counts']['update'] == 0
```

Expected checks:
- **≥100 applied** (current pack: 227); skipped entries have clear reasons; no duplicate names/IDs; no invented DOB.
- The fixed game calendar maps canonical 2027 -> game **2024** (`YKzW=124`) and canonical 2028 -> game **2025**
  (`YKzW=125`), including unsigned drafted amateurs folded into the 2027 class; 2029, 2030 and 2031 follow as game
  2026, 2027 and 2028 (`timeshift` shifts births by the same 3 years), and a later or earlier class is skipped by name.
  Every entry has a visible team row while a team has room: his club, else his league, his country's national teams or
  leagues, Top Prospects, the junior and European leagues (`club > 0`, `club_row != None`); one that fits nowhere is a
  free agent without a team and is listed in the plan's `unplaced`; `VrPQ=0` matches stock; 0 failed; `problems()['blocking'] == []`; idempotent second preview.
- Model sanity (v0.1.23, `prospects-0.2`): current OVR skaters roughly 60–75 after the +6 draft-scale calibration
  (pre-NHL current cap 85), goalies roughly 64–65; peaks capped at **94**
  (mid-80s preserved, plenty 90+ defencemen); no player over 94; WJC goalie rows show `wjc_sv_pct`/`wjc_adj`.

Update tests/docs when counts change:
- `tests/core24/test_prospect_update.py` uses dynamic checks (`entries >= 100`, 2028 + drafted amateurs + Hage exist,
  all peaks <= 94, at least one goalie peak >=85); keep those true and add named WJC coverage assertions after WJC.
- `docs/PROSPECTS.md`, this file's snapshot counts, `README.md`/`CHANGELOG.md` for the release version.
- `NOTICE.md` and `source/NOTICE.md` credits.

## Step 7 — build and release (only when the owner asks)

- Bump version in `source/overtime_roster/__init__.py`, `source/pyproject.toml`, static tests, README/CHANGELOG.
- Run full pytest (`-k "not test_play_says_why_it_is_off"` while the game may be running), build with
  `packaging/build.ps1 -Python .venv-build/Scripts/python.exe`, run `OvertimeNHL24.exe --selftest` and `--selftest-window`.
- Commit + push `main`, annotated tag `vX.Y.Z` (never move old tags), create GitHub Release with both assets:
  `OvertimeNHL24.exe` (in-app updater) and `Overtime-NHL24-X.Y.Z.zip` from `git archive --format=zip --prefix=... vX.Y.Z`.
  Never rename published assets; release body warns GitHub's "Source code (zip)" is incomplete.
- In-app updates replace only `OvertimeNHL24.exe`; rosters/saves/game files/textures/scorebugs/settings/backups stay.

## Known gaps after the v0.1.20 snapshot

- 7 missing exact DOBs (5 USHL, 1 Slovak, 1 Czech) and Douglas Johnsson (<10 GP both seasons) are skipped.
- WJC is Canada named-only until the post-tournament refresh; no non-Canada WJC stats yet.
- 2028 class is CHL skaters only (no NTDP/European 2028 yet).
- Goalies currently have no SV% in domestic season rows (schema supports it now; capture on future refreshes).
- Franchise draft-list ordering/selection behavior: game 2024 draft ranking follows current overall; the +6 calibration
  and team-row assignment put ~45 of the top 50 in our class, with Michael Hage/Dean Letourneau top 10. Base `nhl_game.db`
  is still not patched by the prospects update; only the open `RosterCustom` save is changed (load it before starting a
  new Franchise).
