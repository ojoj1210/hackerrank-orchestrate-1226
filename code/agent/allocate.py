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
    ungoverned: set[tuple[str, str]] = field(default_factory=set)  # (scope, ad) with effective limits, none governing


def latest_limits(limits: list[dict], as_of: str, terms: dict | None = None) -> dict[tuple[str, str], dict]:
    """The governing ad limit per (scope, ad).

    With interpreted terms, the latest limit classed 'current' governs; otherwise
    the latest visible limit already in effect.
    """
    terms = terms or {}
    out: dict[tuple[str, str], dict] = {}
    for r in sorted(limits, key=lambda r: (r.get("effective_on") or "", r.get("reported_on") or "", r["limit_id"])):
        if (r.get("effective_on") or "") > as_of:
            continue
        st = (terms.get(r["limit_id"]) or {}).get("status", "current")
        if st in ("current",) or (r["scope_id"], r["ad_id"]) not in out and st not in ("future", "superseded"):
            out[(r["scope_id"], r["ad_id"])] = r
    return out


def ungoverned_pairs(limits: list[dict], as_of: str, governing: dict) -> set[tuple[str, str]]:
    """(scope, ad) pairs with a visible limit already in effect but no governing limit.

    The interpreter classed every such limit superseded, future or backup; funding the pair
    uncapped would ignore them, so it is blocked instead.
    """
    return {(r["scope_id"], r["ad_id"]) for r in limits
            if (r.get("effective_on") or "") <= as_of and (r["scope_id"], r["ad_id"]) not in governing}


def current_shared_caps(shared_caps: list[dict], as_of: str) -> list[dict]:
    """Per covered ad set, the latest cap already effective at as_of."""
    best: dict[frozenset, dict] = {}
    for c in shared_caps or []:
        if not c.get("ad_ids") or c.get("max_usd") is None:
            continue
        if (c.get("effective_on") or "") > as_of:
            continue
        k = frozenset(c["ad_ids"])
        if k not in best or (c.get("effective_on") or "") >= (best[k].get("effective_on") or ""):
            best[k] = c
    return list(best.values())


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
    if limit is None and (p.scope_id, p.ad_id) in c.ungoverned:
        reasons.append("ad limits in effect but none governs today's booking")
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
             budget: float, objective: str, c: Constraints,
             shared_caps: list[dict] | None = None) -> tuple[list[dict], float, dict]:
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
    shared = [{"ads": set(sc["ad_ids"]), "room": float(sc["max_usd"])} for sc in shared_caps or []]
    for p in fundable:
        if left <= 0:
            reasons[(p.ad_id, p.scope_id)] = ["budget exhausted"]
            continue
        lim = limits.get((p.scope_id, p.ad_id))
        ad_cap = lim["max_spend_usd"] if lim else float("inf")
        groups = [g for g in shared if p.ad_id in g["ads"]]
        amount = min([ad_cap, room.get(p.scope_id, float("inf")), left] + [g["room"] for g in groups])
        if amount <= 0:
            reasons[(p.ad_id, p.scope_id)] = ["no room left in scope"]
            continue
        allocations.append({"ad_variant_id": p.ad_id, "scope": {"scope_id": p.scope_id},
                            "allocation_usd": num(amount)})
        room[p.scope_id] = room.get(p.scope_id, float("inf")) - amount
        for g in groups:
            g["room"] -= amount
        left -= amount
    return allocations, num(left), reasons


def allocate_block(pairs: list[PairMetric], eligible_scopes: list[dict], limits: dict[tuple[str, str], dict],
                   terms: dict, budget: float, req: dict, c: Constraints) -> tuple[list[dict], float, dict, list[dict]]:
    """Book at most one whole block: project whole outcomes at the block price, pick the best.

    projected = floor(block_price / historical_spend * historical_outcomes); for net value,
    projected * (value - incentive) - block_price must be positive, with the per-outcome value
    resolved per pair (metrics.resolve_value): ad-limit contribution, then signed request terms.
    """
    import math
    objective = req["objective"]
    caps = {s["scope_id"]: s.get("max_spend_usd") for s in eligible_scopes}
    reasons, options = {}, []
    for p in pairs:
        lim = limits.get((p.scope_id, p.ad_id))
        r = fundability(p, lim, c)
        price = lim["max_spend_usd"] if lim else None
        if price is None:
            r = r + ["no signed block price"]
        elif price > budget + 1e-9:
            r = r + [f"block ${num(price)} exceeds budget ${num(budget)}"]
        elif caps.get(p.scope_id) is not None and price > caps[p.scope_id] + 1e-9:
            r = r + [f"block ${num(price)} exceeds scope cap"]
        proj = None
        if price is not None and p.outcomes is not None and p.spend:
            proj = math.floor(price / p.spend * p.outcomes + 1e-9)
            basis = p.value_basis or {}
            contrib = basis.get("value_per_outcome_usd")
            net = None
            if objective == "net_value":
                if basis.get("usable") and contrib is not None:
                    net = proj * (contrib - basis.get("incentive_per_outcome_usd", 0.0)) - price
                    if net <= 0:
                        r = r + [f"projected net value ${num(net)} not positive"]
                else:
                    r = r + [basis.get("reason") or "no usable per-outcome value"]
            options.append({"pair": p, "price": price, "projected_outcomes": proj,
                            "projected_net_value": num(net), "contribution_per_outcome_usd": contrib,
                            "limit_id": lim["limit_id"]})
            if proj <= 0:
                r = r + ["projects zero outcomes"]
        reasons[(p.ad_id, p.scope_id)] = r
    ok = [o for o in options if not reasons[(o["pair"].ad_id, o["pair"].scope_id)]]
    if objective == "net_value":
        ok.sort(key=lambda o: -(o["projected_net_value"] or 0))
    elif objective == "max_confirmed_outcomes":
        ok.sort(key=lambda o: (-o["projected_outcomes"], o["price"]))
    else:
        ok.sort(key=lambda o: o["price"] / o["projected_outcomes"])
    alloc = []
    if ok:
        b = ok[0]
        alloc = [{"ad_variant_id": b["pair"].ad_id, "scope": {"scope_id": b["pair"].scope_id},
                  "allocation_usd": num(b["price"])}]
        for o in ok[1:]:
            reasons[(o["pair"].ad_id, o["pair"].scope_id)] = ["alternative block ranked lower"]
    left = budget - sum(a["allocation_usd"] for a in alloc)
    proj = [{"ad_variant_id": o["pair"].ad_id, "scope_id": o["pair"].scope_id, "block_price_usd": num(o["price"]),
             "projected_outcomes": o["projected_outcomes"], "projected_net_value": o["projected_net_value"],
             "contribution_per_outcome_usd": o["contribution_per_outcome_usd"], "limit_id": o["limit_id"]}
            for o in options]
    return alloc, num(left), reasons, proj
