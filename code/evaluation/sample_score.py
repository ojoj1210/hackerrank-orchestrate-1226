"""Per-column comparison of an output against worked sample plans."""
import json

COLUMNS = ["alloc_exact", "alloc_pairs", "unallocated", "metric_primary_value", "metric_primary_status",
           "metric_secondary_value", "metric_secondary_status", "metric_meets_limit",
           "comparison_counts", "comparison_ids", "evidence_precision", "evidence_recall", "creative_ad_set"]


def _f(x):
    return None if x is None else round(float(x), 2)


def _close(a, b):
    if a is None or b is None:
        return a is None and b is None
    return abs(a - b) <= 0.01


def _set(items, fn):
    return {fn(i) for i in items}


def score_case(got, exp):
    """got/exp: parsed rows (schema.parse_row output). Returns {column: float in [0,1]}."""
    s = {}
    ga = _set(got["allocations_json"], lambda a: (a["ad_variant_id"], a["scope"]["scope_id"], _f(a["allocation_usd"])))
    ea = _set(exp["allocations_json"], lambda a: (a["ad_variant_id"], a["scope"]["scope_id"], _f(a["allocation_usd"])))
    s["alloc_exact"] = float(ga == ea)
    s["alloc_pairs"] = float({x[:2] for x in ga} == {x[:2] for x in ea})
    s["unallocated"] = float(got["unallocated"] is not None and abs(got["unallocated"] - exp["unallocated"]) < 0.01)

    gm = {(m["ad_variant_id"], m["scope"]["scope_id"]): m for m in got["decision_metrics_json"]}
    em = {(m["ad_variant_id"], m["scope"]["scope_id"]): m for m in exp["decision_metrics_json"]}
    fields = {
        "metric_primary_value": lambda g, e: _close(_f(g["primary"].get("value")), _f(e["primary"].get("value"))),
        "metric_primary_status": lambda g, e: g["primary"].get("status") == e["primary"].get("status"),
        "metric_secondary_value": lambda g, e: _close(_f(g["secondary"].get("value")), _f(e["secondary"].get("value"))),
        "metric_secondary_status": lambda g, e: g["secondary"].get("status") == e["secondary"].get("status"),
        "metric_meets_limit": lambda g, e: g["secondary"].get("meets_limit") == e["secondary"].get("meets_limit"),
    }
    for name, fn in fields.items():
        if not em:
            s[name] = None
            continue
        s[name] = sum(1 for k, e in em.items() if k in gm and fn(gm[k], e)) / len(em)

    gc, ec = got["comparisons_json"], exp["comparisons_json"]
    cnt = lambda cs, st: sum(1 for c in cs if c.get("status") == st)
    s["comparison_counts"] = float(cnt(gc, "analyzed") == cnt(ec, "analyzed") and cnt(gc, "proposed") == cnt(ec, "proposed"))
    s["comparison_ids"] = float(_set([c for c in gc if c.get("comparison_id")], lambda c: c["comparison_id"])
                                == _set([c for c in ec if c.get("comparison_id")], lambda c: c["comparison_id"]))

    gs = {e["source_id"] for e in got["evidence_refs_json"]}
    es = {e["source_id"] for e in exp["evidence_refs_json"]}
    s["evidence_precision"] = (len(gs & es) / len(gs)) if gs else (1.0 if not es else 0.0)
    s["evidence_recall"] = (len(gs & es) / len(es)) if es else 1.0
    s["creative_ad_set"] = float(_set(got["creative_recommendations_json"], lambda c: c.get("ad_variant_id"))
                                 == _set(exp["creative_recommendations_json"], lambda c: c.get("ad_variant_id")))
    return s


def aggregate(per_case):
    out = {}
    for col in COLUMNS:
        vals = [v[col] for v in per_case.values() if v.get(col) is not None]
        out[col] = sum(vals) / len(vals) if vals else None
    return out
