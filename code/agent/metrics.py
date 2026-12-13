"""L2: primary and secondary metrics for every (ad, eligible scope) pair. Pure arithmetic."""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction

from .data import Toolbox

PRIMARY_UNITS = {"cost_per_outcome": "USD", "net_value": "USD", "max_confirmed_outcomes": "count"}


def num(x) -> float | int | None:
    """Round to 2 dp and drop a trailing .0 so JSON shows 55 rather than 55.0."""
    if x is None:
        return None
    x = round(float(x), 2)
    return int(x) if x == int(x) else x


def _f(x) -> float | None:
    if x in (None, ""):
        return None
    return float(x)


@dataclass
class PairMetric:
    ad_id: str
    scope_id: str
    delivery_ids: list[str]
    spend: float
    outcomes: int | None
    primary: dict
    secondary: dict
    outcome_report_ids: list[str] = field(default_factory=list)
    secondary_report_ids: list[str] = field(default_factory=list)
    sec_num: int | None = None
    sec_den: int | None = None
    funnel: dict = field(default_factory=dict)
    value_basis: dict = field(default_factory=dict)

    @property
    def rank_value(self) -> float | None:
        return self.primary.get("_raw")

    def as_decision_metric(self) -> dict:
        p = {k: v for k, v in self.primary.items() if not k.startswith("_")}
        return {
            "ad_variant_id": self.ad_id,
            "scope": {"scope_id": self.scope_id},
            "spend_usd": num(self.spend),
            "qualifying_outcomes": self.outcomes,
            "primary": p,
            "secondary": self.secondary,
        }


_EXPORT_MARKERS = ("dashboard export", "operational", "rolling", "repeated", "at refresh time")


def is_operational_export(definition: str | None) -> bool:
    """A non-reconciled operational or dashboard export (rolling counts, repeat submissions)."""
    d = (definition or "").lower()
    if not any(m in d for m in _EXPORT_MARKERS):
        return False
    reconciled = "signed" in d or "final" in d or ("reconcil" in d and "pending" not in d)
    return not reconciled


def controlling_report(reports: list[dict]) -> dict | None:
    """Latest visible report wins; dashboard placeholders never control.

    A non-reconciled operational export (rolling, repeat submissions) never overrides a
    reconciled or plain report for the same delivery, however late it is dated; it controls
    only when nothing else is visible. Ties on reported_on prefer a signed/final
    reconciliation over a snapshot.
    """
    cands = [r for r in reports if "placeholder" not in (r.get("measurement_definition") or "").lower()]
    if not cands:
        return None

    def key(r):
        d = (r.get("measurement_definition") or "").lower()
        signed = ("signed" in d) or ("final" in d)
        return (not is_operational_export(d), r.get("reported_on") or "", signed,
                int(r["report_id"].rsplit("_", 1)[-1]))

    return max(cands, key=key)


def _status_of(report: dict | None, value_field: str, as_of: str) -> str:
    if report is None:
        return "unavailable"
    if report.get(value_field) is None:
        settles = report.get("settles_on")
        return "pending" if settles and settles > as_of else "unavailable"
    return "confirmed"


def meets(num_: int, den: int, op: str, limit: float) -> bool:
    rate = Fraction(num_, den) * 100
    lim = Fraction(str(limit))
    return rate <= lim if op.strip() == "<=" else rate >= lim if op.strip() == ">=" else \
        rate < lim if op.strip() == "<" else rate > lim


def metrics_for(req: dict, ad_id: str, scope_id: str, ds: list[dict],
                out_by_d: dict, sec_by_d: dict) -> PairMetric:
    """Pool the given deliveries and compute primary and secondary metrics."""
    as_of = req["as_of"]
    event = req["success_event"]
    objective = req["objective"]
    sec_name = req["secondary_metric"]
    op, limit = req["secondary_operator"], float(req["secondary_limit_pct"])
    if not ds:
        return PairMetric(ad_id, scope_id, [], 0.0, None,
                          {"name": objective, "value": None, "unit": PRIMARY_UNITS.get(objective, "USD"),
                           "status": "unavailable", "_raw": None},
                          {"name": sec_name, "value": None, "unit": "percent", "status": "unavailable",
                           "operator": op, "limit": num(limit), "meets_limit": None})

    spend = sum(d["spend_usd"] or 0 for d in ds)
    o_reports, o_status, total_out = [], "confirmed", 0
    funnel: dict[str, int] = {}
    for d in ds:
        evs = out_by_d.get(d["delivery_id"], [])
        rep = controlling_report([r for r in evs if r["event"] == event and r["stage"] == "outcome"])
        st = _status_of(rep, "count", as_of)
        if rep:
            o_reports.append(rep["report_id"])
        if st != "confirmed":
            o_status = st if o_status == "confirmed" else o_status
        else:
            total_out += rep["count"]
        for r in evs:
            if r["stage"] == "funnel" and r.get("count") is not None:
                funnel[r["event"]] = funnel.get(r["event"], 0) + r["count"]
    outcomes_n = total_out if o_status == "confirmed" else None

    raw = None
    if outcomes_n is None:
        pval = None
    elif objective == "cost_per_outcome":
        pval = spend / outcomes_n if outcomes_n else None
        raw = pval
        if not outcomes_n:
            o_status = "unavailable"
    elif objective == "net_value":
        pval = None  # set by apply_value_basis once the per-outcome value is resolved
    else:
        pval = raw = outcomes_n
    primary = {"name": objective, "value": num(pval), "unit": PRIMARY_UNITS.get(objective, "USD"),
               "status": o_status, "_raw": raw}

    s_reports, s_status, n_sum, d_sum = [], "confirmed", 0, 0
    for d in ds:
        rep = controlling_report([r for r in sec_by_d.get(d["delivery_id"], []) if r["metric"] == sec_name])
        st = _status_of(rep, "numerator", as_of)
        if rep:
            s_reports.append(rep["report_id"])
        if st == "confirmed" and not rep.get("denominator"):
            st = "unavailable"
        if st != "confirmed":
            s_status = st if s_status == "confirmed" else s_status
        else:
            n_sum += rep["numerator"]
            d_sum += rep["denominator"]
    if s_status == "confirmed":
        sval, ok = num(n_sum / d_sum * 100), meets(n_sum, d_sum, op, limit)
    else:
        sval, ok = None, None
    secondary_m = {"name": sec_name, "value": sval, "unit": "percent", "status": s_status,
                   "operator": op, "limit": num(limit), "meets_limit": ok}
    confirmed = s_status == "confirmed"
    pm = PairMetric(ad_id, scope_id, [d["delivery_id"] for d in ds], spend, outcomes_n,
                    primary, secondary_m, o_reports, s_reports,
                    n_sum if confirmed else None, d_sum if confirmed else None, funnel)
    if objective == "net_value":
        apply_value_basis(pm, resolve_value(req, ad_id))
    return pm


def resolve_value(req: dict, ad_id: str, limit_term: dict | None = None, stated: list[dict] | None = None) -> dict:
    """Per-outcome value behind net value, in precedence order.

    1. Contribution in the governing (signed, in-effect) ad limit.
    2. Signed value terms stated in the request text, effective on or before as_of.
    3. The request's outcome_value_usd field.
    Terms stated for this ad that are unsigned or not yet effective are never used and,
    with no higher-precedence value, leave the metric unavailable rather than invented.
    """
    as_of = req["as_of"]
    incentive = _f(req.get("incentive_cost_usd")) or 0.0
    if limit_term and limit_term.get("contribution_per_outcome_usd") is not None:
        return {"value_per_outcome_usd": float(limit_term["contribution_per_outcome_usd"]),
                "incentive_per_outcome_usd": incentive, "source": limit_term.get("limit_id") or "ad_limit",
                "usable": True}
    blocked = None
    for t in stated or []:
        if t.get("ad_id") != ad_id or t.get("value_per_outcome_usd") is None:
            continue
        eff = t.get("effective_on")
        if not t.get("signed"):
            blocked = f"request-stated value ${num(t['value_per_outcome_usd'])} for {ad_id} is not signed"
        elif eff and eff > as_of:
            blocked = (f"request-stated value ${num(t['value_per_outcome_usd'])} for {ad_id} takes effect "
                       f"{eff}, after the {as_of} cutoff")
        else:
            inc = t.get("incentive_per_outcome_usd")
            return {"value_per_outcome_usd": float(t["value_per_outcome_usd"]),
                    "incentive_per_outcome_usd": float(inc) if inc is not None else incentive,
                    "source": "request", "effective_on": eff, "usable": True}
    if blocked:
        return {"value_per_outcome_usd": None, "source": "request", "usable": False, "reason": blocked}
    v = _f(req.get("outcome_value_usd"))
    if v is not None:
        return {"value_per_outcome_usd": v, "incentive_per_outcome_usd": incentive, "source": "outcome_value_usd",
                "usable": True}
    return {"value_per_outcome_usd": None, "source": None, "usable": False,
            "reason": "no per-outcome value is stated for this ad"}


def apply_value_basis(p: PairMetric, basis: dict) -> None:
    """Net value = outcomes x (value - incentive) - spend, ranked per dollar of spend."""
    p.value_basis = basis
    pr = p.primary
    if p.outcomes is None:
        pr.update(value=None, _raw=None)
        return
    if not basis.get("usable"):
        pr.update(value=None, status="unavailable", _raw=None)
        return
    if pr.get("status") == "unavailable" and p.outcomes is not None:
        pr["status"] = "confirmed"
    net = p.outcomes * (basis["value_per_outcome_usd"] - basis["incentive_per_outcome_usd"]) - p.spend
    pr.update(value=num(net), _raw=net / p.spend if p.spend else None)


def index_by_delivery(rows: list[dict]) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for r in rows:
        out.setdefault(r["delivery_id"], []).append(r)
    return out


def compute_pairs(tb: Toolbox) -> tuple[list[PairMetric], dict]:
    """Metrics for each (ad, eligible scope) pair plus the raw records retrieved."""
    scopes = tb.scopes()
    eligible = [s for s in scopes if s.get("eligible") == 1]
    deliveries = tb.deliveries([s["scope_id"] for s in eligible])
    dids = [d["delivery_id"] for d in deliveries]
    outcomes = tb.outcomes(dids)
    secondary = tb.secondary(dids)
    out_by_d, sec_by_d = index_by_delivery(outcomes), index_by_delivery(secondary)
    groups: dict[tuple[str, str], list[dict]] = {}
    for d in deliveries:
        groups.setdefault((d["ad_id"], d["scope_id"]), []).append(d)
    pairs = [metrics_for(tb.req, a, s, ds, out_by_d, sec_by_d) for (a, s), ds in groups.items()]
    records = {"scopes": scopes, "eligible": eligible, "deliveries": deliveries,
               "outcomes": outcomes, "secondary": secondary}
    return pairs, records
