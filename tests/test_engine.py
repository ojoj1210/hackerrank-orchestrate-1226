"""Engine tests against worked sample plans (deterministic path, no model calls)."""
import csv
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "code"))

from agent.data import Dataset, Toolbox, Trace, load_requests  # noqa: E402
from agent.metrics import compute_pairs  # noqa: E402
from agent.pipeline import run_case  # noqa: E402
from agent.experiments import test_feasibility as feasibility  # noqa: E402


@pytest.fixture(scope="module")
def ds():
    return Dataset.load()


@pytest.fixture(scope="module")
def reqs():
    return {r["case_id"]: r for r in load_requests(ROOT / "dataset/sample_marketing_requests.csv")}


@pytest.fixture(scope="module")
def gold():
    with open(ROOT / "dataset/sample_output.csv", encoding="utf-8", newline="") as f:
        return {r["case_id"]: r for r in csv.DictReader(f)}


def _pairs(ds, req):
    pairs, _ = compute_pairs(Toolbox(ds, req, Trace(req["case_id"])))
    return {(p.ad_id, p.scope_id): p for p in pairs}


def test_cutoff_hides_later_reports(ds, reqs):
    tb = Toolbox(ds, reqs["case_01"], Trace("case_01"))
    ids = {r["report_id"] for r in tb.secondary(["delivery_04"])}
    assert ids == {"secondary-report_04"}


def test_metrics_case_01(ds, reqs):
    p = _pairs(ds, reqs["case_01"])
    assert p[("ad_13", "scope_110")].primary["value"] == 6
    assert p[("ad_13", "scope_110")].secondary["meets_limit"] is False
    assert p[("ad_12", "scope_29")].secondary["status"] == "pending"


def test_net_value_and_floor_operator(ds, reqs):
    assert _pairs(ds, reqs["case_12"])[("ad_53", "scope_46")].primary["value"] == 343
    assert _pairs(ds, reqs["case_25"])[("ad_113", "scope_94")].secondary["meets_limit"] is True


def test_ineligible_scope_excluded(ds, reqs):
    assert not any(s == "scope_35" for _, s in _pairs(ds, reqs["case_02"]))


@pytest.mark.parametrize("case_id", ["case_01", "case_02", "case_12", "case_16", "case_26", "case_35", "case_636"])
def test_allocations_match_worked_plan(ds, reqs, gold, case_id):
    row, trace = run_case(ds, reqs[case_id], None)
    g = gold[case_id]
    want = sorted((a["ad_variant_id"], a["scope"]["scope_id"], float(a["allocation_usd"]))
                  for a in json.loads(g["allocations_json"]))
    got = sorted((a["ad_variant_id"], a["scope"]["scope_id"], float(a["allocation_usd"]))
                 for a in row["allocations_json"])
    assert got == want
    assert abs(float(row["unallocated_budget_usd"]) - float(g["unallocated_budget_usd"])) < 0.01
    assert all(x["passed"] for x in trace["guards"])


def test_test_feasibility():
    f = feasibility({"cost_per_arm_usd": 25, "n_arms": 2}, 60, "2026-11-22")
    assert f["estimated_cost_usd"] == 50 and f["fits_budget"] is True
    f = feasibility({"cost_per_arm_usd": 25, "n_arms": 2}, 30, "2026-11-22")
    assert f["fits_budget"] is False and f["shortfall_usd"] == 20
