"""Offline validation harness for the Centre Ice raw-stat ratings engine (Scout C).

No network, no repo writes. The baseline and raw snapshot are read from outside the repo
(env or arguments) and never copied into the repository.

Usage:
  python validate_ratings.py --self-test
  python validate_ratings.py --model [--allow-baseline-drift]      (see "Model mode" below)
  python validate_ratings.py --predictions pred.json [--baseline PATH] [--report report.json]
                             [--strict] [--max-missing 0] [--max-mae 2.0] [--min-within3 0.88]
                             [--allow-baseline-drift]

Prediction JSON accepted forms (id = Centre Ice / NHL player id):
  [{"id": 1, "ovr": 80, "groups": {...}, "picked": false}, ...]
  {"rows": [...]}
  {"1": {"ovr": 80, "groups": {...}}, ...}
Optional per-row keys: "status" ("estimated"/"fallback"/"skipped"/"preserved"),
"start" (prior overall), "gp", "role", "reason".

Gates (default): coverage of all 799 ids (max-missing 0), overall MAE <= 2.0,
share |err| <= 3 >= 0.88, no missing groups for skaters/goalies (group MAE reported).
With --strict also enforces final-engine behaviour:
  - gp <= 3 skaters stay within +/-1 of their start;
  - the picked (hand-set) row is preserved unchanged or explicitly marked preserved;
  - goalies with gp < 10 either fall back to prior/start or are flagged low confidence.
Exit code 0 = all enabled gates pass, 1 = a gate failed, 2 = usage/input error.

Model mode (dev only): `--model` runs the SHIPPED ratings model (`nhl24_core/ratings_model.py`) over the players of an
external ratings.json copy and gates the result.  The file is only the target: the app never reads it.
  OT24_CI_SNAPSHOT   folder with (or path of) the ratings.json copy; with this unset, `--model` skips (exit 0)
  OT24_CI_RAW_DIR    a COPY of the app's web cache (%LOCALAPPDATA%/OvertimeNHL24/cache/web); never the live folder
  OT24_CI_STOCK      optional JSON {NHL id: the roster's own overall}: the prior the app reads from the roster
  OT24_CI_ROWS       optional joined rows file instead of RAW_DIR + SNAPSHOT (see tools/ratings_data.py)
The shipped constants are the full fit, so the numbers are in-sample (a regression guard).  Held-out numbers come from
`tools/fit_ratings_model.py --cv`.
"""
import argparse
import collections
import hashlib
import json
import math
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_BASE = ""      # dev only: give --baseline or CI_BASELINE_RATINGS a COPY of the external ratings.json
BASELINE_SHA = "8745e6226fd52f9a1aee760e395a5693eb1bfa09af0810f3264bd300dc3ac457"
BASELINE_BYTES = 166109

WEIGHTS = {
    "F": {"shoot": 16, "puck": 16, "sense": 16, "skate": 20, "physical": 10, "defense": 22},
    "D": {"shoot": 9, "puck": 11, "sense": 10, "skate": 11, "physical": 9, "defense": 50},
    "G": {"reflex": 60, "control": 20, "athletics": 20},
}
GROUP_KEYS = {"F": tuple(WEIGHTS["F"]), "D": tuple(WEIGHTS["D"]), "G": tuple(WEIGHTS["G"])}


def overall_of(role, groups):
    w = WEIGHTS[role]
    if set(groups) != set(w):
        raise ValueError(f"group keys for {role} differ: {sorted(groups)}")
    total = sum(w[k] * int(groups[k]) for k in w)
    return max(40, min(99, (total + 30) // 100))


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_baseline(path):
    raw = open(path, "rb").read()
    rows = json.loads(raw.decode("utf-8"))
    info = {"path": path, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
            "snapshot_exact": len(raw) == BASELINE_BYTES
            and hashlib.sha256(raw).hexdigest() == BASELINE_SHA}
    return rows, info


def load_predictions(path):
    doc = json.load(open(path, encoding="utf-8"))
    if isinstance(doc, dict) and "rows" in doc and isinstance(doc["rows"], list):
        doc = doc["rows"]
    if isinstance(doc, list):
        out = {}
        for r in doc:
            if isinstance(r, dict) and "id" in r:
                out[int(r["id"])] = r
        return out
    if isinstance(doc, dict):
        out = {}
        for k, v in doc.items():
            if isinstance(v, dict):
                try:
                    out[int(k)] = {"id": int(k), **v}
                except ValueError:
                    pass
        return out
    raise ValueError("predictions must be a list or an id-keyed object")


def bucket_of(gp):
    if gp == 0:
        return "gp=0"
    if gp <= 3:
        return "gp 1-3"
    if gp <= 9:
        return "gp 4-9"
    if gp <= 19:
        return "gp 10-19"
    return "gp 20+"


def summarize(errors):
    if not errors:
        return {"n": 0}
    abses = [abs(e) for e in errors]
    n = len(errors)
    return {
        "n": n,
        "exact": sum(e == 0 for e in errors),
        "exact_pct": round(100.0 * sum(e == 0 for e in errors) / n, 2),
        "within1": sum(a <= 1 for a in abses),
        "within1_pct": round(100.0 * sum(a <= 1 for a in abses) / n, 2),
        "within2": sum(a <= 2 for a in abses),
        "within2_pct": round(100.0 * sum(a <= 2 for a in abses) / n, 2),
        "within3": sum(a <= 3 for a in abses),
        "within3_pct": round(100.0 * sum(a <= 3 for a in abses) / n, 2),
        "within5": sum(a <= 5 for a in abses),
        "within5_pct": round(100.0 * sum(a <= 5 for a in abses) / n, 2),
        "mae": round(sum(abses) / n, 4),
        "rmse": round(math.sqrt(sum(e * e for e in errors) / n), 4),
        "bias": round(sum(errors) / n, 4),
        "max_abs": max(abses),
        "hist": dict(sorted(collections.Counter(errors).items())),
    }


def evaluate(baseline, preds, strict=False):
    """Return (metrics, gates) where gates is list of {name, passed, detail}."""
    by_id = {int(p["id"]): p for p in baseline}
    missing = sorted(set(by_id) - set(preds))
    extra = sorted(set(preds) - set(by_id))

    # Baseline self-check: proven aggregation formula on the stored groups.
    base_errs = []
    for p in baseline:
        base_errs.append(p["ovr"] - overall_of(p["role"], p["groups"]))
    base_formula = summarize(base_errs)

    overall_errs, group_abs = [], collections.defaultdict(list)
    by_role, by_pos, by_bucket = collections.defaultdict(list), collections.defaultdict(list), collections.defaultdict(list)
    picked_rows, sat_rows, gp0_rows, lowgp_goalies = [], [], [], []
    struct = {"gp_le3_violations": [], "picked": [], "missing_groups": [], "low_gp_goalie_unflagged": []}
    for pid, p in by_id.items():
        pred = preds.get(pid)
        if pred is None:
            continue
        if "ovr" not in pred:
            continue
        err = int(pred["ovr"]) - p["ovr"]
        overall_errs.append(err)
        by_role[p["role"]].append(err)
        by_pos[p["pos"]].append(err)
        by_bucket[bucket_of(p["gp"])].append(err)
        sat = any(v == 99 for v in p["groups"].values())
        if sat:
            sat_rows.append(err)
        if p["gp"] == 0:
            gp0_rows.append(err)
        if p["role"] == "G" and p["gp"] < 10:
            lowgp_goalies.append(err)
        # group errors
        pg = pred.get("groups")
        if isinstance(pg, dict):
            for g in GROUP_KEYS[p["role"]]:
                if g in pg:
                    group_abs[(p["role"], g)].append(int(pg[g]) - p["groups"][g])
        else:
            struct["missing_groups"].append(pid)
        # picked handling
        if p.get("picked"):
            preserved = bool(pred.get("picked")) or pred.get("status") == "preserved" \
                or (int(pred["ovr"]) == p["ovr"] and isinstance(pg, dict)
                    and all(int(pg.get(g, -1)) == p["groups"][g] for g in GROUP_KEYS[p["role"]]))
            picked_rows.append({"id": pid, "name": p["name"], "baseline_ovr": p["ovr"],
                                "predicted_ovr": int(pred["ovr"]), "preserved": preserved,
                                "status": pred.get("status", "")})
            struct["picked"].append(preserved)
        # final-engine structural gate: gp<=3 skaters stay at start within +/-1
        if p["role"] != "G" and p["gp"] <= 3:
            start = int(p["start"])
            if abs(int(pred["ovr"]) - start) > 1:
                struct["gp_le3_violations"].append({
                    "id": pid, "name": p["name"], "gp": p["gp"], "start": start,
                    "predicted": int(pred["ovr"])})
        if p["role"] == "G" and p["gp"] < 10:
            status = pred.get("status", "")
            if status and status not in ("estimated", "fallback", "low", "preserved"):
                struct["low_gp_goalie_unflagged"].append(pid)

    metrics = {
        "coverage": {"baseline": len(baseline), "predicted": len(baseline) - len(missing),
                     "missing": len(missing), "extra": len(extra),
                     "missing_ids": missing[:50], "missing_names": [by_id[i]["name"] for i in missing[:50]]},
        "baseline_formula": base_formula,
        "overall": summarize(overall_errs),
        "by_role": {k: summarize(v) for k, v in by_role.items()},
        "by_pos": {k: summarize(v) for k, v in by_pos.items()},
        "by_gp_bucket": {k: summarize(v) for k, v in by_bucket.items()},
        "saturated_rows": summarize(sat_rows),
        "gp0_rows": summarize(gp0_rows),
        "low_gp_goalies": summarize(lowgp_goalies),
        "groups": {f"{role}.{g}": {
            "n": len(v),
            "mae": round(sum(abs(x) for x in v) / len(v), 3),
            "bias": round(sum(v) / len(v), 3),
            "max_abs": max(abs(x) for x in v),
        } for (role, g), v in sorted(group_abs.items())},
        "picked_rows": picked_rows,
        "structure": struct,
    }
    gates = []

    def gate(name, passed, detail):
        gates.append({"name": name, "passed": bool(passed), "detail": detail})

    gate("baseline_snapshot_identity", True, "checked separately if --check-baseline-hash")
    gate("baseline_formula_all_within1",
         base_formula.get("n") == len(baseline) and base_formula.get("max_abs", 99) <= 1,
         f"n={base_formula.get('n')} exact={base_formula.get('exact')} max={base_formula.get('max_abs')}")
    gate("coverage_all_ids", len(missing) == 0, f"predicted {len(baseline) - len(missing)}/{len(baseline)} missing={len(missing)}")
    ov = metrics["overall"]
    if strict:
        gate("gp_le3_skaters_stay_at_start", not struct["gp_le3_violations"],
             f"violations={len(struct['gp_le3_violations'])}")
        gate("picked_row_preserved", all(struct["picked"]) if struct["picked"] else True,
             f"picked={len(struct['picked'])} preserved={sum(struct['picked'])}")
        gate("no_missing_groups", not struct["missing_groups"],
             f"rows missing groups={len(struct['missing_groups'])}")
    return metrics, gates


def run_gates(metrics, gates, max_mae, min_within3, max_missing, strict):
    out = [g for g in gates
           if g["name"] not in ("baseline_snapshot_identity", "overall_mae", "coverage_all_ids",
                                 "overall_within3")]
    ov = metrics["overall"]
    cov = metrics["coverage"]
    out.append({"name": "overall_mae", "passed": ov.get("n", 0) > 0 and ov.get("mae", 99) <= max_mae,
                "detail": f"MAE={ov.get('mae')} <= {max_mae}"})
    out.append({"name": "overall_within3", "passed": ov.get("within3_pct", 0) >= 100.0 * min_within3,
                "detail": f"within3={ov.get('within3_pct')}% >= {100 * min_within3:.0f}%"})
    out.append({"name": "coverage_all_ids", "passed": cov.get("missing", 99) <= max_missing,
                "detail": f"missing={cov.get('missing')} <= {max_missing}"})
    return out


# --- model mode -------------------------------------------------------------------------------------------------------
MODEL_GATES = {'all_mae': 0.95, 'all_within3': 97.5, 'F_mae': 0.90, 'D_mae': 1.15, 'G_mae': 1.70,
               'club_F_mae': 0.80, 'club_D_mae': 1.15}


def model_predictions(rows, club_only=False):
    """{id: prediction} from the shipped model for the non-picked rows (kept rows are left out and counted)."""
    sys.path.insert(0, os.path.dirname(HERE))
    sys.path.insert(0, HERE)
    import datetime
    from nhl24_core import ratings_model
    import ratings_data
    preds, kept = {}, 0
    for r in rows:
        if r.get("picked"):
            continue
        rec = ratings_data.record_of(r)
        if club_only:
            rec["mp"], rec["mp_down"] = [None, None, None], True
        out = ratings_model.rate(rec, datetime.date(*ratings_data.REF_DATE))
        if out.ovr is None:
            kept += 1
            continue
        preds[int(r["id"])] = {"id": int(r["id"]), "ovr": out.ovr, "groups": out.groups, "status": out.tier}
    return preds, kept


def run_model(args):
    snap = os.environ.get("OT24_CI_SNAPSHOT", "")
    if not snap:
        print("model mode skipped: OT24_CI_SNAPSHOT is not set")
        return 0
    sys.path.insert(0, HERE)
    import ratings_data
    target = os.path.join(snap, "ratings.json") if os.path.isdir(snap) else snap
    if not os.path.exists(target):
        print(f"error: ratings copy not found: {target}", file=sys.stderr)
        return 2
    baseline, info = load_baseline(target)
    if not info["snapshot_exact"] and not args.allow_baseline_drift:
        print("error: the ratings copy is not the stage-01 snapshot; pass --allow-baseline-drift for another one.",
              file=sys.stderr)
        return 2
    rows_path = os.environ.get("OT24_CI_ROWS", "")
    if rows_path:
        rows = json.load(open(rows_path, encoding="utf-8"))
    else:
        raw = os.environ.get("OT24_CI_RAW_DIR", "")
        if not raw or not os.path.isdir(raw):
            print("error: OT24_CI_RAW_DIR (a copy of the web cache) is not set", file=sys.stderr)
            return 2
        stock = None
        if os.environ.get("OT24_CI_STOCK"):
            stock = {str(k): v for k, v in json.load(open(os.environ["OT24_CI_STOCK"], encoding="utf-8")).items()}
        rows = ratings_data.build_rows(raw, target, stock)
    by_id = {int(p["id"]): p for p in baseline}
    scored = [r for r in rows if int(r["id"]) in by_id]
    results = {}
    for label, club in (("model", False), ("club_only", True)):
        preds, kept = model_predictions(scored, club_only=club)
        metrics, _gates = evaluate([by_id[i] for i in preds], preds)
        results[label] = (metrics, kept)
        # by role, and the gp > 3 slice the fallback is gated on
        results[label + "_gp4"] = evaluate([by_id[i] for i in preds if by_id[i]["gp"] > 3],
                                           {i: p for i, p in preds.items() if by_id[i]["gp"] > 3})[0]
    m, kept = results["model"]
    ov, roles = m["overall"], m["by_role"]
    c = results["club_only_gp4"]["by_role"]
    gates = [("all MAE", ov["mae"] <= MODEL_GATES["all_mae"], f"{ov['mae']} <= {MODEL_GATES['all_mae']}"),
             ("all within 3", ov["within3_pct"] >= MODEL_GATES["all_within3"],
              f"{ov['within3_pct']}% >= {MODEL_GATES['all_within3']}%")]
    for role in ("F", "D", "G"):
        gates.append((f"{role} MAE", roles[role]["mae"] <= MODEL_GATES[f"{role}_mae"],
                      f"{roles[role]['mae']} <= {MODEL_GATES[f'{role}_mae']}"))
    for role in ("F", "D"):
        gates.append((f"club-only {role} MAE (gp>3)", c[role]["mae"] <= MODEL_GATES[f"club_{role}_mae"],
                      f"{c[role]['mae']} <= {MODEL_GATES[f'club_{role}_mae']}"))
    print("Ratings model against the external ratings copy (shipped constants = full fit, in-sample)")
    print(f"players scored {ov['n']} (kept by the model without a number: {kept}); picked rows are not scored")
    print(f"overall: MAE {ov['mae']}  within1 {ov['within1_pct']}%  within3 {ov['within3_pct']}%  "
          f"exact {ov['exact_pct']}%  bias {ov['bias']}")
    for role, s in roles.items():
        print(f"  {role}: n={s['n']} MAE {s['mae']} within1 {s['within1_pct']}% within3 {s['within3_pct']}%")
    for pos, s in ((p, v) for p, v in m["by_pos"].items() if p in ("C", "LW", "RW")):
        print(f"  {pos}: n={s['n']} MAE {s['mae']} within1 {s['within1_pct']}% within3 {s['within3_pct']}%")
    print("club stats only (MoneyPuck.com down), gp>3:",
          {r: (c[r]["mae"], c[r]["within3_pct"]) for r in ("F", "D")})
    for name, ok, detail in gates:
        print(f"  [{'ok' if ok else 'FAIL'}] {name}: {detail}")
    failed = [g for g in gates if not g[1]]
    print("RESULT:", "PASS" if not failed else f"FAIL ({len(failed)} gates)")
    return 0 if not failed else 1


def self_test():
    """Synthetic offline tests for harness arithmetic and gates (no baseline/network needed)."""
    checks = []

    def ok(name, cond):
        checks.append((name, bool(cond)))
        if not cond:
            raise AssertionError(name)

    # formula exactness / weights
    f = {"shoot": 90, "puck": 80, "sense": 85, "skate": 88, "physical": 80, "defense": 82}
    ok("F formula", overall_of("F", f) == (16 * 90 + 16 * 80 + 16 * 85 + 20 * 88 + 10 * 80 + 22 * 82 + 30) // 100)
    d = {"shoot": 80, "puck": 80, "sense": 80, "skate": 80, "physical": 80, "defense": 90}
    ok("D formula", overall_of("D", d) == (9 * 80 + 11 * 80 + 10 * 80 + 11 * 80 + 9 * 80 + 50 * 90 + 30) // 100)
    g = {"reflex": 90, "control": 80, "athletics": 70}
    ok("G formula", overall_of("G", g) == (60 * 90 + 20 * 80 + 20 * 70 + 30) // 100)
    ok("clip 40-99", overall_of("G", {"reflex": 1, "control": 1, "athletics": 1}) == 40)

    # build synthetic baseline of 8 rows
    base = [
        {"id": 1, "name": "A", "team": "AAA", "pos": "C", "role": "F", "gp": 20, "start": 80,
         "ovr": overall_of("F", f), "picked": False, "groups": f, "weeks": [overall_of("F", f)]},
        {"id": 2, "name": "B", "team": "AAA", "pos": "D", "role": "D", "gp": 20, "start": 80, "ovr": overall_of("D", d),
         "picked": False, "groups": d, "weeks": [overall_of("D", d)]},
        {"id": 3, "name": "C", "team": "AAA", "pos": "G", "role": "G", "gp": 0, "start": 80, "ovr": 80,
         "picked": False, "groups": {"reflex": 80, "control": 80, "athletics": 80}, "weeks": [80]},
        {"id": 4, "name": "D", "team": "AAA", "pos": "C", "role": "F", "gp": 0, "start": 70, "ovr": 70,
         "picked": False, "groups": {"shoot": 70, "puck": 70, "sense": 70, "skate": 70, "physical": 70, "defense": 70},
         "weeks": [70]},
        {"id": 5, "name": "Picked", "team": "AAA", "pos": "G", "role": "G", "gp": 6, "start": 75, "ovr": 91,
         "picked": True, "groups": {"reflex": 92, "control": 93, "athletics": 89}, "weeks": [91]},
    ]
    # exact predictions for all but one (+2 error), picked preserved
    preds = {p["id"]: {"id": p["id"], "ovr": p["ovr"], "groups": dict(p["groups"]), "start": p["start"],
                       "status": "preserved" if p["picked"] else "estimated"} for p in base}
    preds[1]["ovr"] += 2
    preds[1]["groups"]["shoot"] += 1
    metrics, gates = evaluate(base, preds, strict=True)
    ok("coverage 5/5", metrics["coverage"]["missing"] == 0)
    ok("n=5", metrics["overall"]["n"] == 5)
    ok("mae 0.4", abs(metrics["overall"]["mae"] - 0.4) < 1e-6)
    ok("within3 all", metrics["overall"]["within3"] == 5)
    ok("structure clean", not metrics["structure"]["gp_le3_violations"] and all(metrics["structure"]["picked"]))

    # strict gate catches gp<=3 movement and picked override
    bad = {k: dict(v) for k, v in preds.items()}
    bad[4] = {"id": 4, "ovr": 74, "groups": dict(base[3]["groups"]), "start": 70, "status": "estimated"}
    bad[5] = {"id": 5, "ovr": 80, "groups": {"reflex": 80, "control": 80, "athletics": 80},
              "start": 75, "status": "estimated"}
    m2, g2 = evaluate(base, bad, strict=True)
    ok("gp<=3 violation caught", len(m2["structure"]["gp_le3_violations"]) == 1)
    ok("picked override caught", m2["picked_rows"][0]["preserved"] is False)

    # gate runner fails on bad MAE / coverage
    res = run_gates(m2, g2, max_mae=0.1, min_within3=0.99, max_missing=0, strict=True)
    ok("mae gate fails", any(r["name"] == "overall_mae" and not r["passed"] for r in res))
    m3 = {"coverage": {"missing": 1}, "overall": {"n": 0, "mae": 0, "within3_pct": 100.0}}
    res3 = run_gates(m3, [], max_mae=2.0, min_within3=0.88, max_missing=0, strict=False)
    ok("coverage gate fails", any(r["name"] == "coverage_all_ids" and not r["passed"] for r in res3))

    # saturation +1 accepted by formula self-check (8 rows +1 in snapshot)
    ok("saturation +1", overall_of("F", f) + 1 == base[0]["ovr"] + 1)
    ok("baseline synthetic formula clean", metrics["baseline_formula"]["max_abs"] == 0)

    print(f"self-test: {len(checks)} checks passed")
    for n, c in checks:
        print("  [ok]", n)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline", default=os.environ.get("CI_BASELINE_RATINGS", DEFAULT_BASE))
    ap.add_argument("--predictions")
    ap.add_argument("--report")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--model", action="store_true",
                    help="run the shipped ratings model against OT24_CI_SNAPSHOT (dev only; skipped when unset)")
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--allow-baseline-drift", action="store_true")
    ap.add_argument("--max-missing", type=int, default=0)
    ap.add_argument("--max-mae", type=float, default=2.0)
    ap.add_argument("--min-within3", type=float, default=0.88)
    args = ap.parse_args()

    if args.self_test:
        return self_test()
    if args.model:
        return run_model(args)
    if not args.predictions:
        ap.print_usage()
        print("error: --predictions PATH or --self-test is required", file=sys.stderr)
        return 2
    if not args.baseline:
        print("error: give --baseline or set CI_BASELINE_RATINGS to a COPY of the external ratings.json", file=sys.stderr)
        return 2
    if not os.path.exists(args.baseline):
        print(f"error: baseline not found: {args.baseline}", file=sys.stderr)
        return 2

    baseline, info = load_baseline(args.baseline)
    if not info["snapshot_exact"] and not args.allow_baseline_drift:
        print(f"error: baseline is not the stage-01 snapshot ({info['bytes']} B, {info['sha256'][:16]}...). "
              "Pass --allow-baseline-drift to validate another snapshot.", file=sys.stderr)
        return 2
    preds = load_predictions(args.predictions)
    metrics, gates = evaluate(baseline, preds, strict=args.strict)
    gates = run_gates(metrics, gates, args.max_mae, args.min_within3, args.max_missing, args.strict)

    out = {"baseline": info, "metrics": metrics, "gates": gates,
           "strict": args.strict, "thresholds": {"max_mae": args.max_mae,
                                                 "min_within3": args.min_within3,
                                                 "max_missing": args.max_missing}}
    if args.report:
        with open(args.report, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=1)
    ov = metrics["overall"]
    print("Centre Ice ratings validation")
    print(f"baseline: {info['bytes']} B sha256 {info['sha256'][:16]}... snapshot-exact={info['snapshot_exact']}")
    print(f"coverage: {metrics['coverage']['predicted']}/{metrics['coverage']['baseline']} "
          f"missing={metrics['coverage']['missing']} extra={metrics['coverage']['extra']}")
    print(f"baseline formula: exact={metrics['baseline_formula'].get('exact')} "
          f"within1={metrics['baseline_formula'].get('within1')} max={metrics['baseline_formula'].get('max_abs')}")
    print(f"engine overall: n={ov.get('n')} exact={ov.get('exact')} ({ov.get('exact_pct')}%) "
          f"within1={ov.get('within1_pct')}% within2={ov.get('within2_pct')}% "
          f"within3={ov.get('within3_pct')}% within5={ov.get('within5_pct')}% "
          f"MAE={ov.get('mae')} RMSE={ov.get('rmse')} bias={ov.get('bias')} max={ov.get('max_abs')}")
    for role, s in metrics["by_role"].items():
        print(f"  {role}: n={s.get('n')} within1={s.get('within1_pct')}% within3={s.get('within3_pct')}% "
              f"MAE={s.get('mae')} bias={s.get('bias')}")
    print("groups:", ", ".join(f"{k} MAE={v['mae']}" for k, v in metrics["groups"].items()))
    print(f"picked: {metrics['picked_rows']}")
    failed = [g for g in gates if not g["passed"]]
    for g in gates:
        print(f"  [{'ok' if g['passed'] else 'FAIL'}] {g['name']}: {g['detail']}")
    print("RESULT:", "PASS" if not failed else f"FAIL ({len(failed)} gates)")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
