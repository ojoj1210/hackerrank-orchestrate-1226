"""Read-only access to the dataset SQLite files and request CSVs."""
import csv
import sqlite3
from collections import defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def read_requests(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _rows(dataset, name, table):
    con = sqlite3.connect(f"file:{(Path(dataset) / name).as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute(f"select * from {table}")]
    finally:
        con.close()


_EXPORT_MARKERS = ("dashboard export", "operational", "rolling", "repeated", "at refresh time")


def controlling_key(r):
    """Sort key for the report that controls a delivery: reconciled before operational export, then latest.

    Mirrors the agent's rule independently: a non-reconciled operational or dashboard export
    never overrides another visible report for the same delivery, whatever its date.
    """
    d = (r.get("measurement_definition") or "").lower()
    export = any(m in d for m in _EXPORT_MARKERS) and not (
        "signed" in d or "final" in d or ("reconcil" in d and "pending" not in d))
    return (not export, r["reported_on"])


class Dataset:
    """In-memory index of the evidence tables, used for independent recomputation."""

    def __init__(self, dataset_dir):
        d = Path(dataset_dir)
        self.scopes = {r["scope_id"]: r for r in _rows(d, "case_scopes.sqlite", "case_scopes")}
        self.deliveries = {r["delivery_id"]: r for r in _rows(d, "delivery_report.sqlite", "delivery_report")}
        self.outcomes = {r["report_id"]: r for r in _rows(d, "outcome_reports.sqlite", "outcome_reports")}
        self.secondary = {r["report_id"]: r for r in _rows(d, "secondary_reports.sqlite", "secondary_reports")}
        self.limits = {r["limit_id"]: r for r in _rows(d, "ad_limits.sqlite", "ad_limits")}
        self.segments = {r["segment_report_id"]: r for r in _rows(d, "video_segment_metrics.sqlite", "video_segment_metrics")}
        self.ads = {r["ad_id"]: r for r in _rows(d, "ads.sqlite", "ads")}
        self.ab_tests = defaultdict(list)
        for r in _rows(d, "ab_tests.sqlite", "ab_tests"):
            self.ab_tests[r["comparison_id"]].append(r)
        self.pair_deliveries = defaultdict(list)
        for r in self.deliveries.values():
            self.pair_deliveries[(r["ad_id"], r["scope_id"])].append(r)
        self.delivery_outcomes = defaultdict(list)
        for r in self.outcomes.values():
            self.delivery_outcomes[r["delivery_id"]].append(r)
        self.delivery_secondary = defaultdict(list)
        for r in self.secondary.values():
            self.delivery_secondary[r["delivery_id"]].append(r)
        self.scope_limits = defaultdict(list)
        for r in self.limits.values():
            self.scope_limits[(r["scope_id"], r["ad_id"])].append(r)
        self.case_scope_ids = defaultdict(set)
        for r in self.scopes.values():
            self.case_scope_ids[r["case_id"]].add(r["scope_id"])

    def pair_secondary(self, ad_id, scope_id, as_of, metric=None):
        """Pooled secondary (numerator, denominator, any_missing) from the latest report per delivery at as_of."""
        num = den = 0
        missing = False
        seen = False
        for d in self.pair_deliveries.get((ad_id, scope_id), []):
            if d["delivery_date"] > as_of:
                continue
            reps = [r for r in self.delivery_secondary.get(d["delivery_id"], [])
                    if r["reported_on"] <= as_of and (metric is None or r["metric"] == metric)]
            if not reps:
                continue
            r = max(reps, key=controlling_key)
            seen = True
            if r["numerator"] is None or r["denominator"] in (None, 0):
                missing = True
                continue
            num += r["numerator"]
            den += r["denominator"]
        return (num, den, missing) if seen else (None, None, True)

    def pair_cost_per_outcome(self, ad_id, scope_id, as_of, event):
        spend = 0.0
        outcomes = 0
        found = False
        for d in self.pair_deliveries.get((ad_id, scope_id), []):
            if d["delivery_date"] > as_of:
                continue
            reps = [r for r in self.delivery_outcomes.get(d["delivery_id"], [])
                    if r["reported_on"] <= as_of and r["event"] == event and r["stage"] == "outcome"
                    and r["count"] is not None]
            if not reps:
                continue
            found = True
            outcomes += max(reps, key=controlling_key)["count"]
            spend += d["spend_usd"] or 0.0
        if not found or outcomes == 0:
            return None
        return round(spend / outcomes, 2)

    def latest_ad_limit(self, scope_id, ad_id, as_of):
        cands = [r for r in self.scope_limits.get((scope_id, ad_id), [])
                 if r["reported_on"] <= as_of and r["effective_on"] <= as_of]
        if not cands:
            return None
        return max(cands, key=lambda r: (r["effective_on"], r["reported_on"]))

    def source_date(self, source_id):
        """(exists, date-or-None) for an evidence source id."""
        sid = source_id
        if sid.startswith("outcome-report_"):
            r = self.outcomes.get(sid); return (r is not None, r and r["reported_on"])
        if sid.startswith("secondary-report_"):
            r = self.secondary.get(sid); return (r is not None, r and r["reported_on"])
        if sid.startswith("ad-limit_"):
            r = self.limits.get(sid); return (r is not None, r and r["reported_on"])
        if sid.startswith("video-segment_"):
            r = self.segments.get(sid); return (r is not None, r and r["reported_on"])
        if sid.startswith("delivery_"):
            r = self.deliveries.get(sid); return (r is not None, r and r["delivery_date"])
        if sid.startswith("ab-test_"):
            rs = self.ab_tests.get(sid)
            return (bool(rs), min(x["reported_on"] for x in rs) if rs else None)
        if sid.startswith("scope_"):
            return (sid in self.scopes, None)
        if sid.startswith("ad_"):
            return (sid in self.ads, None)
        if sid.startswith("case_"):
            return (sid in self.case_scope_ids or sid.startswith("case_"), None)
        return (False, None)
