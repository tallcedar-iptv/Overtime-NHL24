# Ratings model presets

Patch's **Roster + ratings** mode rates NHL and AHL players from real stats. There are two presets; the Patch tab's
**Ratings model** switch picks one (saved as `rating_model` in the `rosterupdate` prefs; default `centre_ice`).

| Preset | Code | What it is |
|---|---|---|
| Calibrated (`centre_ice`) | `nhl24_core/centre_ice.py` | The calibrated raw-stat regression fitted to one Centre Ice ratings snapshot. Unchanged; it is the baseline. |
| Realistic, beta (`realistic`) | `nhl24_core/ratings_model.py` | NHL skaters rebuilt from stats with named, tunable settings. Goalies and AHL players use the calibrated preset's rows. |

Both presets write groups through the proven overall formula (`centre_ice.overall_of`) and the same group-to-card
mapping (`centre_ice.attribute_targets`, which keeps each player's attribute profile).

## How the realistic preset works

1. **Seasons.** Up to three NHL seasons, each weighted by `seasons.recency` x minutes (default 1.0 / 0.55 / 0.3).
   NHL Edge numbers come from the current season only. Players under `seasons.min_minutes` (60) keep the calibrated row.
2. **Reliability shrinkage.** Each stat is pulled toward its position's league mean by `K / (minutes + K)`, with `K`
   from `reliability` (for example `hits60` 150, `goals60` 900, `shooting_talent` 2500 minutes).
3. **League fitted every run.** Means and spreads come from this run's NHL players at the same position: centres
   (`C`), wingers (`W`) and defencemen (`D`) separately. With fewer than `scale.min_peers` (20) players, the calibrated
   preset's constants are used.
4. **Group scores.** Each group is a weighted mean of a short list of distinct stats (`groups.<C|W|D>.<group>`), so
   nothing is counted twice.
5. **Same scale as the calibrated preset.** Each group score is standardised over the position and mapped onto the
   mean and spread of the calibrated preset's groups for the same players in the same run, then soft-capped
   (`scale.soft_cap`, `scale.soft_k`).
6. **Age.** `age.curves.<group>` gives a shift in league standard deviations by age; `age.weight` scales it (0 off).
7. **Credibility with the card.** `final = card + c x (stat - card)`, `c = minutes / (minutes + prior.K[F|D][group])`.
   Defence keeps the most card weight (900 F / 1200 D minutes), skating with Edge the least (125). The card's
   groups are read back with `centre_ice.card_groups`, which counts face-offs only for centres.
8. **Caps.** The overall moves at most `caps.rise` (8) up and `caps.drop` (6) down from the start rating; the groups
   move with it.

Every row the realistic preset rates carries `baseline_groups` and `baseline_overall` (the calibrated answer) and a
note with both overalls. `ratings_model.compare(rows)` summarises the difference (mean change, mean absolute change,
share within 2, largest).

## Evidence: a simulated league with known truth

`python tools/evaluate_presets.py [--seeds ...] [--detail]` simulates about 200 forwards and 110 defencemen with a
hidden true rating per group, an ageing curve, an EA-style card (last season's ability with a shared and a per-group
error), three seasons of MoneyPuck-shaped rows, NHL.com club rows and NHL Edge (missing for about 15%), runs both
presets through `ratings_model.plan()` and scores them against the truth (Spearman rank correlation and mean absolute
error, overall and by ice time and age). Median over seeds 1-5 (used for tuning) and 101-105 (held out):

| | calibrated rho | realistic rho (tuning) | realistic rho (held out) |
|---|---|---|---|
| overall | 0.950 / 0.949 | 0.956 | 0.958 |
| shoot | 0.802 / 0.821 | 0.951 | 0.951 |
| puck | 0.790 / 0.781 | 0.903 | 0.884 |
| sense | 0.785 / 0.791 | 0.890 | 0.889 |
| skate | 0.862 / 0.861 | 0.913 | 0.927 |
| physical | 0.874 / 0.888 | 0.934 | 0.933 |
| defense | 0.876 / 0.867 | 0.922 | 0.925 |

The simulation is only as good as its assumptions, and its stats depend on ability in ways the realistic preset's
inputs were chosen to read, so this is evidence that the mechanics (shrinkage, seasons, age, credibility) work as
intended, not proof on the real league. `tests/core24/test_ratings_presets_eval.py` runs a small version on every test
run so a change that makes the realistic preset rank players worse than the calibrated one fails.

## Tuning

`ratings_model.plan(..., preset='realistic', config_overrides={...})` merges a partial dict over `REALISTIC`, for
example `{'age': {'weight': 0}}` or `{'groups': {'D': {'defense': {'xgagainst60_neg': 0.5, 'toi_g': 0.5}}}}`.
Because the league means and spreads are fitted from each run's data, a new season needs no re-fit; the weights,
reliabilities, age curves and credibility constants are the settings to review once a season.

## Known limits

- Goalies and AHL players use the calibrated preset.
- Defence is measured poorly by public stats; the large `prior.K` for defence is deliberate.
- Edge has current-season numbers only; a skater without them keeps the card's skating.
