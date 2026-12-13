"""Developer loop: compare a predicted CSV with the worked sample plans (allocations focus).

Usage: python code/dev_score.py [--pred pred.csv] (default code/runs/sample_output.csv). The full evaluator lives in code/evaluation/.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load(p):
    with open(p, encoding="utf-8", newline="") as f:
        return {r["case_id"]: r for r in csv.DictReader(f)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pred_pos", nargs="?", default=None, help="predicted CSV (positional form)")
    ap.add_argument("--pred", default=None, help="predicted CSV")
    a = ap.parse_args()
    pred = load(a.pred or a.pred_pos or ROOT / "code/runs/sample_output.csv")
    gold = load(ROOT / "dataset/sample_output.csv")
    n = ok_alloc = ok_un = sec_ok = sec_n = 0
    for cid, g in gold.items():
        p = pred.get(cid)
        if not p:
            continue
        n += 1
        ga = sorted((a["ad_variant_id"], a["scope"]["scope_id"], float(a["allocation_usd"])) for a in json.loads(g["allocations_json"]))
        pa = sorted((a["ad_variant_id"], a["scope"]["scope_id"], float(a["allocation_usd"])) for a in json.loads(p["allocations_json"]))
        a_ok = ga == pa
        u_ok = abs(float(g["unallocated_budget_usd"]) - float(p["unallocated_budget_usd"])) < 0.01
        ok_alloc += a_ok
        ok_un += u_ok
        gm = {(m["ad_variant_id"], m["scope"]["scope_id"]): m for m in json.loads(g["decision_metrics_json"])}
        pm = {(m["ad_variant_id"], m["scope"]["scope_id"]): m for m in json.loads(p["decision_metrics_json"])}
        for k, m in gm.items():
            sec_n += 1
            q = pm.get(k)
            sec_ok += bool(q and q["secondary"]["status"] == m["secondary"]["status"]
                           and q["secondary"].get("meets_limit") == m["secondary"].get("meets_limit")
                           and abs((q["primary"]["value"] or 0) - (m["primary"]["value"] or 0)) < 0.011)
        if not (a_ok and u_ok):
            print(f"{cid}: gold {ga} un={g['unallocated_budget_usd']} | pred {pa} un={p['unallocated_budget_usd']}")
    print(f"cases {n}: allocations exact {ok_alloc}, unallocated exact {ok_un}, metric rows matched {sec_ok}/{sec_n}")


if __name__ == "__main__":
    main()
