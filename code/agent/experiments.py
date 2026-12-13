"""L2: completed A/B comparisons (arm metrics) and proposed-test feasibility arithmetic."""
from __future__ import annotations

from datetime import date, timedelta

from .data import Toolbox
from .metrics import PairMetric, apply_value_basis, index_by_delivery, metrics_for, num


def analyze_ab(tb: Toolbox, delivery_ids: list[str], value_for=None) -> list[dict]:
    """For each visible completed comparison touching these deliveries, pool each arm.

    value_for(ad_ids, scope_ids) gives the per-outcome value basis for net value, the same
    one the pair metrics use, so arm and pair net values agree.
    """
    out = []
    for comp_id, rows in tb.ab_tests(delivery_ids).items():
        arm_rows: dict[str, list[dict]] = {}
        for r in rows:
            arm_rows.setdefault(r["arm_id"], []).append(r)
        arm_dids = {a: [r["delivery_id"] for r in rs] for a, rs in arm_rows.items()}
        all_dids = [d for ds in arm_dids.values() for d in ds]
        deliveries = {d: tb.delivery(d) for d in all_dids}
        out_by_d = index_by_delivery(tb.outcomes(all_dids))
        sec_by_d = index_by_delivery(tb.secondary(all_dids))
        arms = []
        for arm_id in sorted(arm_rows):
            ds = [deliveries[d] for d in arm_dids[arm_id] if deliveries[d]]
            ad_ids = sorted({d["ad_id"] for d in ds})
            m: PairMetric = metrics_for(tb.req, ",".join(ad_ids), ",".join(sorted({d["scope_id"] for d in ds})),
                                        ds, out_by_d, sec_by_d)
            if tb.req["objective"] == "net_value" and value_for is not None:
                apply_value_basis(m, value_for(ad_ids, sorted({d["scope_id"] for d in ds})))
            first = arm_rows[arm_id][0]
            arms.append({
                "arm_id": arm_id, "ad_ids": ad_ids, "delivery_ids": arm_dids[arm_id],
                "spend_usd": num(m.spend), "qualifying_outcomes": m.outcomes,
                "primary": {k: v for k, v in m.primary.items() if not k.startswith("_")},
                "secondary": m.secondary,
                **({"value_basis": m.value_basis} if m.value_basis else {}),
                "secondary_counts": [m.sec_num, m.sec_den],
                "outcome_report_ids": m.outcome_report_ids, "secondary_report_ids": m.secondary_report_ids,
                "changed_element": first.get("changed_element"), "held_fixed": first.get("held_fixed"),
                "assignment_method": first.get("assignment_method"),
            })
        out.append({"comparison_id": comp_id, "arms": arms})
    return out


def _d(s: str | None) -> date | None:
    try:
        return date.fromisoformat(s) if s else None
    except ValueError:
        return None


def test_feasibility(test: dict, unallocated: float, as_of: str) -> dict:
    """Cost, fit and timing of a proposed test, from prices/dates the parser extracted."""
    out: dict = {}
    per_arm, n_arms = test.get("cost_per_arm_usd"), test.get("n_arms") or 2
    fees = test.get("one_time_fees_usd") or 0
    if per_arm is not None:
        cost = per_arm * n_arms + fees
        out["estimated_cost_usd"] = num(cost)
        out["available_for_test_usd"] = num(unallocated)
        out["fits_budget"] = cost <= unallocated + 1e-9
        if cost > unallocated:
            out["shortfall_usd"] = num(cost - unallocated)
        out["affordable_per_arm_usd"] = num(max(unallocated - fees, 0) / n_arms)
    result_by = _d(test.get("result_needed_by"))
    days = (test.get("delivery_days") or 0) + (test.get("reporting_days") or 0)
    if result_by and days:
        start = _d(test.get("start_date")) or _d(as_of)
        ready = start + timedelta(days=days)
        out["expected_result_date"] = ready.isoformat()
        out["fits_deadline"] = ready <= result_by
    return out
