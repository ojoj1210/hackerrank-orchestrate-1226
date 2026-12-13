"""L0: load the read-only dataset once and expose as_of-filtered tools per case.

Every tool call is recorded in the case trace with the record IDs it returned,
so evidence citations can be restricted to records the agent actually opened.
"""
from __future__ import annotations

import csv
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from .config import DATASET_DIR

TABLES = {
    "case_scopes": ("case_scopes.sqlite", "scope_id"),
    "delivery_report": ("delivery_report.sqlite", "delivery_id"),
    "outcome_reports": ("outcome_reports.sqlite", "report_id"),
    "secondary_reports": ("secondary_reports.sqlite", "report_id"),
    "ad_limits": ("ad_limits.sqlite", "limit_id"),
    "ab_tests": ("ab_tests.sqlite", None),
    "video_segment_metrics": ("video_segment_metrics.sqlite", "segment_report_id"),
    "ads": ("ads.sqlite", "ad_id"),
}


def _read_table(path: Path, table: str) -> list[dict]:
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute(f'SELECT * FROM "{table}"')]
    finally:
        con.close()


def _group(rows: list[dict], key: str) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for r in rows:
        out.setdefault(r[key], []).append(r)
    return out


@dataclass
class Dataset:
    root: Path
    tables: dict[str, list[dict]]
    briefs: dict[str, str]

    @classmethod
    def load(cls, root: Path = DATASET_DIR) -> "Dataset":
        tables = {name: _read_table(root / f, name) for name, (f, _) in TABLES.items()}
        briefs = {}
        for p in sorted((root / "campaign_briefs").glob("*.md")):
            text = p.read_text(encoding="utf-8")
            m = re.search(r"`(campaign_\d+)`", text)
            if m:
                briefs[m.group(1)] = text
        ds = cls(root, tables, briefs)
        ds._index()
        return ds

    def _index(self) -> None:
        t = self.tables
        self.scopes_by_case = _group(t["case_scopes"], "case_id")
        self.deliveries_by_scope = _group(t["delivery_report"], "scope_id")
        self.outcomes_by_delivery = _group(t["outcome_reports"], "delivery_id")
        self.secondary_by_delivery = _group(t["secondary_reports"], "delivery_id")
        self.limits_by_scope = _group(t["ad_limits"], "scope_id")
        self.ab_by_delivery = _group(t["ab_tests"], "delivery_id")
        self.ab_by_comparison = _group(t["ab_tests"], "comparison_id")
        self.segments_by_delivery = _group(t["video_segment_metrics"], "delivery_id")
        self.ads = {a["ad_id"]: a for a in t["ads"]}
        self.ids: dict[str, dict] = {}
        for name, (_, key) in TABLES.items():
            if key:
                for r in t[name]:
                    self.ids[r[key]] = r
        for r in t["ab_tests"]:
            self.ids.setdefault(r["comparison_id"], r)
            self.ids.setdefault(r["arm_id"] + "@" + r["comparison_id"], r)


def load_requests(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def visible(record: dict, as_of: str) -> bool:
    rep = record.get("reported_on")
    return rep is None or rep <= as_of


@dataclass
class Trace:
    case_id: str
    tool_calls: list[dict] = field(default_factory=list)

    def log(self, tool: str, args: dict, ids: list[str]) -> None:
        self.tool_calls.append({"tool": tool, "args": args, "returned_ids": ids})

    def opened(self) -> set[str]:
        return {i for c in self.tool_calls for i in c["returned_ids"]}


class Toolbox:
    """The agent's read-only tools for one request. All of them honour as_of."""

    def __init__(self, ds: Dataset, request: dict, trace: Trace):
        self.ds, self.req, self.trace = ds, request, trace
        self.as_of = request["as_of"]

    def brief(self) -> str:
        cid = self.req["campaign_id"]
        self.trace.log("get_brief", {"campaign_id": cid}, [cid])
        return self.ds.briefs.get(cid, "")

    def scopes(self) -> list[dict]:
        rows = self.ds.scopes_by_case.get(self.req["case_id"], [])
        self.trace.log("list_scopes", {"case_id": self.req["case_id"]}, [r["scope_id"] for r in rows])
        return rows

    def deliveries(self, scope_ids: list[str]) -> list[dict]:
        rows = [d for s in scope_ids for d in self.ds.deliveries_by_scope.get(s, [])
                if (d.get("delivery_date") or "") <= self.as_of]
        self.trace.log("query_deliveries", {"scope_ids": scope_ids}, [r["delivery_id"] for r in rows])
        return rows

    def _by_delivery(self, index: dict, tool: str, key: str, delivery_ids: list[str]) -> list[dict]:
        rows = [r for d in delivery_ids for r in index.get(d, []) if visible(r, self.as_of)]
        self.trace.log(tool, {"delivery_ids": delivery_ids}, [r[key] for r in rows])
        return rows

    def outcomes(self, delivery_ids: list[str]) -> list[dict]:
        return self._by_delivery(self.ds.outcomes_by_delivery, "get_outcomes", "report_id", delivery_ids)

    def secondary(self, delivery_ids: list[str]) -> list[dict]:
        return self._by_delivery(self.ds.secondary_by_delivery, "get_secondary", "report_id", delivery_ids)

    def segments(self, delivery_ids: list[str]) -> list[dict]:
        return self._by_delivery(self.ds.segments_by_delivery, "get_video_segments", "segment_report_id", delivery_ids)

    def ab_tests(self, delivery_ids: list[str]) -> dict[str, list[dict]]:
        comps = {r["comparison_id"] for d in delivery_ids for r in self.ds.ab_by_delivery.get(d, [])
                 if visible(r, self.as_of)}
        out = {c: [r for r in self.ds.ab_by_comparison[c] if visible(r, self.as_of)] for c in sorted(comps)}
        self.trace.log("get_ab_tests", {"delivery_ids": delivery_ids}, sorted(out))
        return out

    def ad_limits(self, scope_ids: list[str]) -> list[dict]:
        rows = [r for s in scope_ids for r in self.ds.limits_by_scope.get(s, []) if visible(r, self.as_of)]
        self.trace.log("get_ad_limits", {"scope_ids": scope_ids}, [r["limit_id"] for r in rows])
        return rows

    def scope(self, scope_id: str) -> dict:
        """Fetch one scope row by ID (it may belong to another case or to none).

        Scope rows carry no report or delivery dates, so there is nothing to filter by as_of.
        """
        r = self.ds.ids.get(scope_id)
        r = r if r and "audience" in r else None
        self.trace.log("get_scope", {"scope_id": scope_id}, [scope_id] if r else [])
        return r or {}

    def ad(self, ad_id: str) -> dict:
        self.trace.log("get_ad", {"ad_id": ad_id}, [ad_id])
        return self.ds.ads.get(ad_id, {})

    def delivery(self, delivery_id: str) -> dict:
        """Fetch one delivery by ID (any scope), e.g. a peer delivery named in a test arm.

        A delivery dated after as_of is not returned (empty dict) and not marked as opened.
        """
        d = self.ds.ids.get(delivery_id)
        if d and "delivery_date" not in d:
            d = None
        if d and (d.get("delivery_date") or "") > self.as_of:
            self.trace.log("get_delivery", {"delivery_id": delivery_id, "hidden": "dated after as_of"}, [])
            return {}
        self.trace.log("get_delivery", {"delivery_id": delivery_id}, [delivery_id] if d else [])
        return d or {}

    def delivery_after_cutoff(self, delivery_id: str) -> bool:
        """True if the ID is a delivery dated after as_of; reveals nothing else about it."""
        d = self.ds.ids.get(delivery_id) or {}
        return (d.get("delivery_date") or "") > self.as_of
