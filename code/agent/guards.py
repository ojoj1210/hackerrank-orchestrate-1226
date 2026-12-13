"""L4: checks every row must pass before it is written."""
from __future__ import annotations

import math

from .data import Dataset

STATUSES = {"confirmed", "pending", "unavailable", "partial_window", "projected"}


def check_row(row: dict, req: dict, ds: Dataset, fundable: set[tuple[str, str]],
              ad_caps: dict[tuple[str, str], float | None] | None = None) -> list[dict]:
    """ad_caps maps (ad, scope) to the governing ad limit's max_spend_usd."""
    results = []

    def add(name: str, ok: bool, detail: str = "") -> None:
        results.append({"name": name, "passed": bool(ok), "detail": detail})

    for k in ("allocations_json", "decision_metrics_json", "creative_recommendations_json",
              "comparisons_json", "evidence_refs_json"):
        v = row[k]
        add(f"{k}_is_array_of_objects", isinstance(v, list) and all(isinstance(x, dict) for x in v))

    budget = float(req["budget_usd"])
    total = sum(a["allocation_usd"] for a in row["allocations_json"])
    un = row["unallocated_budget_usd"]
    add("budget_balances", isinstance(un, (int, float)) and not math.isnan(un) and abs(total + un - budget) < 0.01,
        f"allocated {total} + unallocated {un} vs budget {budget}")
    add("unallocated_non_negative", un >= -0.005, str(un))

    scopes = {s["scope_id"]: s for s in ds.scopes_by_case.get(req["case_id"], [])}
    per_scope: dict[str, float] = {}
    for a in row["allocations_json"]:
        sid, ad = a["scope"]["scope_id"], a["ad_variant_id"]
        s = scopes.get(sid)
        add(f"scope_in_case:{sid}", s is not None)
        add(f"scope_eligible:{sid}", bool(s and s.get("eligible") == 1))
        add(f"pair_fundable:{ad}@{sid}", (ad, sid) in fundable)
        per_scope[sid] = per_scope.get(sid, 0) + a["allocation_usd"]
    per_pair: dict[tuple[str, str], float] = {}
    for a in row["allocations_json"]:
        k = (a["ad_variant_id"], a["scope"]["scope_id"])
        per_pair[k] = per_pair.get(k, 0) + a["allocation_usd"]
    for (ad, sid), amt in per_pair.items():
        cap = (ad_caps or {}).get((ad, sid))
        add(f"ad_limit:{ad}@{sid}", cap is None or amt <= cap + 0.005, f"{amt} vs governing limit {cap}")
    for sid, amt in per_scope.items():
        cap = (scopes.get(sid) or {}).get("max_spend_usd")
        add(f"scope_cap:{sid}", cap is None or amt <= cap + 0.005, f"{amt} vs cap {cap}")

    for m in row["decision_metrics_json"]:
        ok = m["primary"]["status"] in STATUSES and m["secondary"]["status"] in STATUSES
        add(f"status_enum:{m['ad_variant_id']}@{m['scope']['scope_id']}", ok)

    as_of = req["as_of"]
    bad = []
    for e in row["evidence_refs_json"]:
        sid = e.get("source_id")
        if sid == req["case_id"] or sid == req["campaign_id"]:
            continue
        rec = ds.ids.get(sid)
        if rec is None or (rec.get("reported_on") and rec["reported_on"] > as_of):
            bad.append(sid)
    add("evidence_ids_exist_and_visible", not bad, ",".join(bad))
    return results
