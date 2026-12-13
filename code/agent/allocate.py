"""L2: decide which pairs are fundable and split the budget greedily under every cap."""
from __future__ import annotations

from dataclasses import dataclass, field

from .metrics import PairMetric, num


@dataclass
class Constraints:
    """Request-specific limits found by the request parser (L1)."""
    min_outcomes: int | None = None
    excluded_ads: set[str] = field(default_factory=set)
    excluded_scopes: set[str] = field(default_factory=set)
    creative_blocked: dict[tuple[str, str], str] = field(default_factory=dict)  # (ad, scope) -> reason


def latest_limits(limits: list[dict], as_of: str) -> dict[tuple[str, str], dict]:
    """The controlling ad limit per (scope, ad): latest visible one already in effect."""
    out: dict[tuple[str, str], dict] = {}
    for r in sorted(limits, key=lambda r: (r.get("reported_on") or "", r["limit_id"])):
        if (r.get("effective_on") or "") > as_of:
            continue
        out[(r["scope_id"], r["ad_id"])] = r
    return out


def fundability(p: PairMetric, limit: dict | None, c: Constraints) -> list[str]:
    """Reasons a pair cannot be funded; an empty list means fundable."""
    reasons = []
    if p.primary["status"] != "confirmed" or p.primary.get("_raw") is None:
        reasons.append(f"primary {p.primary['status']}")
    s = p.secondary
    if s["status"] != "confirmed":
        reasons.append(f"secondary {s['status']}")
    elif not s["meets_limit"]:
        reasons.append(f"secondary {s['value']}% fails {s['operator']} {s['limit']}%")
    if limit is not None and (limit.get("max_spend_usd") or 0) <= 0:
        reasons.append(f"ad limit {limit['limit_id']} allows $0")
    if c.min_outcomes and (p.outcomes or 0) < c.min_outcomes:
        reasons.append(f"{p.outcomes} outcomes below the required {c.min_outcomes}")
    if p.ad_id in c.excluded_ads:
        reasons.append("ad excluded by the request")
    if p.scope_id in c.excluded_scopes:
        reasons.append("scope excluded by the request")
    if (p.ad_id, p.scope_id) in c.creative_blocked:
        reasons.append(c.creative_blocked[(p.ad_id, p.scope_id)])
    return reasons


def rank_key(objective: str):
    if objective == "cost_per_outcome":
        return lambda p: (p.primary["_raw"], -(p.outcomes or 0))
    return lambda p: (-p.primary["_raw"], p.primary["_raw"])


def allocate(pairs: list[PairMetric], eligible_scopes: list[dict], limits: dict[tuple[str, str], dict],
             budget: float, objective: str, c: Constraints) -> tuple[list[dict], float, dict]:
    """Greedy allocation in rank order: amount = min(ad limit, scope room, budget left)."""
    caps = {s["scope_id"]: s.get("max_spend_usd") for s in eligible_scopes}
    room = {sid: (cap if cap is not None else float("inf")) for sid, cap in caps.items()}
    reasons = {}
    fundable = []
    for p in pairs:
        r = fundability(p, limits.get((p.scope_id, p.ad_id)), c)
        if p.scope_id in caps and room[p.scope_id] <= 0 and not r:
            r = [f"scope cap ${num(caps[p.scope_id])}"]
        reasons[(p.ad_id, p.scope_id)] = r
        if not r:
            fundable.append(p)
    fundable.sort(key=rank_key(objective))

    left = float(budget)
    allocations = []
    for p in fundable:
        if left <= 0:
            reasons[(p.ad_id, p.scope_id)] = ["budget exhausted"]
            continue
        lim = limits.get((p.scope_id, p.ad_id))
        ad_cap = lim["max_spend_usd"] if lim else float("inf")
        amount = min(ad_cap, room.get(p.scope_id, float("inf")), left)
        if amount <= 0:
            reasons[(p.ad_id, p.scope_id)] = ["no room left in scope"]
            continue
        allocations.append({"ad_variant_id": p.ad_id, "scope": {"scope_id": p.scope_id},
                            "allocation_usd": num(amount)})
        room[p.scope_id] = room.get(p.scope_id, float("inf")) - amount
        left -= amount
    return allocations, num(left), reasons
