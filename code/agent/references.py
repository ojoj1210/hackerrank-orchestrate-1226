"""Delivery IDs the request names as a reference or benchmark: open them, then decide in code whether they count.

A reference never changes allocations. If it sits in one of the case's eligible scopes it is
already pooled with that scope's deliveries; otherwise it is context only, or at most a usable
benchmark for the narrative when it is the same campaign, market and audience and reports the
request's qualifying event by as_of.
"""
from __future__ import annotations

import re

from .metrics import controlling_report, num

DELIVERY_RE = re.compile(r"\bdelivery_\d+\b")


def named_deliveries(spec: dict, question: str) -> list[str]:
    ids = [i for i in (spec.get("reference_ids") or []) if DELIVERY_RE.fullmatch(i)]
    ids += DELIVERY_RE.findall(question)
    return list(dict.fromkeys(ids))


def reference_verdict(req: dict, delivery: dict, scope: dict, ad: dict, eligible: list[dict],
                      outcomes: list[dict], secondary: list[dict]) -> dict:
    """Pure decision: is this named delivery a usable benchmark for this case, and why (not)."""
    did = delivery.get("delivery_id")
    elig = {s["scope_id"]: s for s in eligible}
    sid = delivery.get("scope_id")
    rep = controlling_report([r for r in outcomes if r["event"] == req["success_event"] and r["stage"] == "outcome"])
    q_out = rep["count"] if rep and rep.get("count") is not None else None
    v = {"delivery_id": did, "scope_id": sid, "ad_id": delivery.get("ad_id"),
         "ad_source": ad.get("ad_source"), "brand": ad.get("brand"), "region": scope.get("region"),
         "audience": scope.get("audience"), "delivery_date": delivery.get("delivery_date"),
         "spend_usd": num(delivery.get("spend_usd")), "qualifying_outcomes": q_out,
         "events_reported": sorted({r["event"] for r in outcomes}),
         "report_ids": [r["report_id"] for r in outcomes] + [r["report_id"] for r in secondary]}
    if not delivery:
        return {**v, "usable": False, "pooled": False, "reasons": ["delivery not found"]}
    if (delivery.get("delivery_date") or "") > req["as_of"]:
        return {**v, "usable": False, "pooled": False, "reasons": [f"delivered after the {req['as_of']} cutoff"]}
    if sid in elig:
        return {**v, "usable": True, "pooled": True,
                "reasons": [f"in eligible scope {sid}; already pooled into that scope's metrics"]}
    reasons = []
    if ad.get("campaign_id") != req["campaign_id"] or ad.get("ad_source") not in (None, "campaign"):
        reasons.append(f"different client/campaign ({ad.get('brand') or 'unknown brand'}, "
                       f"{ad.get('ad_source') or 'unknown'} ad {ad.get('campaign_id')})")
    if not any(s.get("region") == scope.get("region") and s.get("audience") == scope.get("audience")
               for s in eligible):
        reasons.append(f"market/audience ({scope.get('region')}) does not match an eligible scope")
    if scope.get("case_id") == req["case_id"] and scope.get("eligible") != 1:
        reasons.append(f"scope {sid} is not eligible for this booking")
    if q_out is None:
        reasons.append(f"no visible {req['success_event']} outcome report by {req['as_of']}; reports only "
                       f"{', '.join(v['events_reported']) or 'nothing'}")
    usable = not reasons or reasons == [f"scope {sid} is not eligible for this booking"]
    if usable:
        reasons = reasons or ["same campaign, market and audience with the qualifying event reported"]
        reasons.append("benchmark context only; it is not an eligible placement and does not change the allocation")
    return {**v, "usable": usable, "pooled": False, "reasons": reasons}


def detail(v: dict) -> str:
    head = (f"Named reference {v['ad_id']} in {v['scope_id']}"
            + (f" ({v['brand']} {v['ad_source']} ad)" if v.get("brand") else ""))
    verdict = "used as benchmark" if v["usable"] else "not used as a benchmark"
    return f"{head}: {verdict} - {'; '.join(v['reasons'])}."[:300]


def open_references(tb, req: dict, spec: dict, eligible: list[dict], pooled_ids: set[str]) -> list[dict]:
    """Open every named delivery through the as_of-aware tools (logged in the trace) and judge it."""
    out = []
    for did in named_deliveries(spec, req["question"]):
        d = tb.delivery(did)
        if not d:
            out.append(reference_verdict(req, {"delivery_id": did}, {}, {}, eligible, [], []))
            continue
        scope = tb.scope(d["scope_id"])
        ad = tb.ad(d["ad_id"]) if d.get("ad_id") else {}
        visible = (d.get("delivery_date") or "") <= req["as_of"]
        outs = tb.outcomes([did]) if visible else []
        secs = tb.secondary([did]) if visible else []
        v = reference_verdict(req, d, scope, ad, eligible, outs, secs)
        v["pooled"] = v["pooled"] and did in pooled_ids
        out.append(v)
    return out
