"""Independent recomputation of hard and soft checks from the dataset SQLite files.

Each check returns a list of Issue; severity "FAIL" for hard invariants, "WARN" for soft ones.
"""
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction


@dataclass
class Issue:
    check: str
    severity: str
    detail: str


ALL_CHECKS = ["budget_sum", "scope_membership", "eligibility", "scope_cap", "ad_limit", "delivery_exists",
              "secondary_limit", "evidence_valid", "primary_recompute", "test_fits_budget"]


def _cmp(op, lhs, rhs):
    return {"<=": lhs <= rhs, ">=": lhs >= rhs, "<": lhs < rhs, ">": lhs > rhs}[op]


def check_row(ds, req, p, known_cases):
    """req: request dict; p: parsed row (see schema.parse_row). Returns list[Issue]."""
    out = []
    as_of = req["as_of"]
    budget = float(req["budget_usd"])
    allocs = p["allocations_json"]
    total = sum(a.get("allocation_usd", 0) for a in allocs if isinstance(a.get("allocation_usd"), (int, float)))
    if p["unallocated"] is not None and abs(total + p["unallocated"] - budget) > 0.01:
        out.append(Issue("budget_sum", "FAIL",
                         f"allocations {total:g} + unallocated {p['unallocated']:g} != budget {budget:g}"))

    per_scope = defaultdict(float)
    per_pair = defaultdict(float)
    for a in allocs:
        sid, ad, amt = a["scope"]["scope_id"], a["ad_variant_id"], a["allocation_usd"]
        per_scope[sid] += amt
        per_pair[(ad, sid)] += amt
        scope = ds.scopes.get(sid)
        if scope is None or scope["case_id"] != req["case_id"]:
            out.append(Issue("scope_membership", "FAIL", f"{sid} is not a scope of {req['case_id']}"))
            continue
        if not scope["eligible"]:
            out.append(Issue("eligibility", "FAIL", f"{sid} is not eligible"))
        if not any(d["delivery_date"] <= as_of for d in ds.pair_deliveries.get((ad, sid), [])):
            out.append(Issue("delivery_exists", "FAIL", f"{ad} has no delivery in {sid} at {as_of}"))
    for sid, amt in per_scope.items():
        scope = ds.scopes.get(sid)
        cap = scope["max_spend_usd"] if scope else None
        if cap is not None and amt > cap + 1e-9:
            out.append(Issue("scope_cap", "FAIL", f"{sid} allocation {amt:g} exceeds scope cap {cap:g}"))
    for (ad, sid), amt in per_pair.items():
        lim = ds.latest_ad_limit(sid, ad, as_of)
        if lim and lim["max_spend_usd"] is not None and amt > lim["max_spend_usd"] + 1e-9:
            out.append(Issue("ad_limit", "FAIL",
                             f"{ad}@{sid} allocation {amt:g} exceeds {lim['limit_id']} max {lim['max_spend_usd']:g}"))

    op, limit = req["secondary_operator"], Fraction(str(req["secondary_limit_pct"]))
    metric = req["secondary_metric"]
    for (ad, sid), amt in per_pair.items():
        if amt <= 0:
            continue
        num, den, missing = ds.pair_secondary(ad, sid, as_of, metric)
        if num is None or missing or not den:
            out.append(Issue("secondary_limit", "FAIL",
                             f"funded {ad}@{sid}: secondary metric unconfirmed (missing/pending/zero denominator)"))
        elif not _cmp(op, Fraction(num, den) * 100, limit):
            out.append(Issue("secondary_limit", "FAIL",
                             f"funded {ad}@{sid}: {num}/{den}={num / den * 100:.2f}% violates {op} {req['secondary_limit_pct']}"))

    for e in p["evidence_refs_json"]:
        sid = e["source_id"]
        exists, date = ds.source_date(sid)
        if sid.startswith("case_"):
            exists = sid in known_cases or exists
        if not exists:
            out.append(Issue("evidence_valid", "FAIL", f"source_id {sid} does not exist"))
        elif date and date > as_of:
            out.append(Issue("evidence_valid", "FAIL", f"source_id {sid} dated {date} is after as_of {as_of}"))

    event = req["success_event"]
    if req["objective"] == "cost_per_outcome":
        for m in p["decision_metrics_json"]:
            pr = m["primary"]
            if pr.get("name") != "cost_per_outcome" or pr.get("status") != "confirmed" or pr.get("value") is None:
                continue
            exp = ds.pair_cost_per_outcome(m["ad_variant_id"], m["scope"]["scope_id"], as_of, event)
            if exp is None or abs(exp - pr["value"]) > 0.01:
                out.append(Issue("primary_recompute", "WARN",
                                 f"{m['ad_variant_id']}@{m['scope']['scope_id']}: reported {pr['value']} vs recomputed {exp}"))

    for c in p["comparisons_json"]:
        if c.get("status") == "proposed" and isinstance(c.get("estimated_cost_usd"), (int, float)) \
                and isinstance(c.get("available_for_test_usd"), (int, float)) and isinstance(c.get("fits_budget"), bool):
            if c["fits_budget"] != (c["estimated_cost_usd"] <= c["available_for_test_usd"]):
                out.append(Issue("test_fits_budget", "FAIL",
                                 f"fits_budget={c['fits_budget']} inconsistent with cost {c['estimated_cost_usd']} vs available {c['available_for_test_usd']}"))
    return out
