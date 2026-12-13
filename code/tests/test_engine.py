"""Engine tests against worked sample plans (deterministic path, no model calls)."""
import csv
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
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


@pytest.fixture(scope="module")
def scored():
    return {r["case_id"]: r for r in load_requests(ROOT / "dataset/marketing_requests.csv")}


def _stated_terms_case(scored):
    """A scored request whose text states signed per-ad contribution terms (found by pattern, not by id)."""
    import re
    for r in scored.values():
        if (r["objective"] == "net_value" and not r["outcome_value_usd"]
                and re.search(r"effective on \d{4}-\d{2}-\d{2} are \$\d+ per qualifying unit for ad_\d+", r["question"])):
            return r
    pytest.skip("no request with stated value terms")


def test_stated_value_terms_effective_compute_net(ds, scored):
    import re
    req = _stated_terms_case(scored)
    row, trace = run_case(ds, req)
    terms = {a: float(v) for v, a in re.findall(r"\$(\d+)(?: per qualifying unit)? for (ad_\d+)", req["question"])}
    for p in trace["pairs"]:
        assert p["primary"]["status"] == "confirmed"
        assert p["primary"]["value"] == round(p["outcomes"] * terms[p["ad_id"]] - p["spend"], 2)
    assert row["allocations_json"], "an effective signed value makes the pairs fundable"


@pytest.mark.parametrize("edit", ["future", "unsigned"])
def test_stated_value_terms_not_usable_are_not_confirmed(ds, scored, edit):
    import re
    req = dict(_stated_terms_case(scored))
    if edit == "future":
        req["question"] = re.sub(r"effective on \d{4}-\d{2}-\d{2}", "effective on 2099-01-01", req["question"])
    else:
        req["question"] = req["question"].replace("The signed contribution terms", "The proposed contribution terms")
    row, trace = run_case(ds, req)
    assert all(p["primary"]["status"] == "unavailable" and p["primary"]["value"] is None for p in trace["pairs"])
    assert row["allocations_json"] == [] and row["unallocated_budget_usd"] == float(req["budget_usd"])


def _peer_reference_case(ds, scored):
    import re
    for r in scored.values():
        m = re.search(r"Use (delivery_\d+) as the reference", r["question"])
        if m:
            d = ds.ids[m.group(1)]
            if d["scope_id"] not in {s["scope_id"] for s in ds.scopes_by_case[r["case_id"]]}:
                return r, m.group(1)
    pytest.skip("no peer reference request")


def test_reference_outside_scopes_opened_cited_allocation_unchanged(ds, scored):
    req, did = _peer_reference_case(ds, scored)
    row, trace = run_case(ds, req)
    assert any(did in c["returned_ids"] for c in trace["tool_calls"] if c["tool"] == "get_delivery")
    ref = next(r for r in row["evidence_refs_json"] if r["source_id"] == did)
    assert "not used as a benchmark" in ref["detail"]
    v = trace["reference_deliveries"][0]
    assert v["usable"] is False and not v["pooled"]
    stripped = dict(req, question=req["question"].replace(did, "the reference"))
    row2, _ = run_case(ds, stripped)
    assert row2["allocations_json"] == row["allocations_json"]
    assert row2["unallocated_budget_usd"] == row["unallocated_budget_usd"]


def test_reference_verdict_needs_qualifying_event():
    from agent.references import reference_verdict
    req = {"case_id": "c", "campaign_id": "k", "as_of": "2026-05-01", "success_event": "sale"}
    elig = [{"scope_id": "s2", "region": "R", "audience": "A"}]
    d = {"delivery_id": "d1", "scope_id": "s1", "ad_id": "a1", "delivery_date": "2026-04-01", "spend_usd": 10}
    scope = {"scope_id": "s1", "case_id": "c", "eligible": 0, "region": "R", "audience": "A"}
    ad = {"campaign_id": "k", "ad_source": "campaign"}
    funnel = [{"report_id": "outcome-report_1", "event": "click", "stage": "funnel", "count": 5, "reported_on": "2026-04-02"}]
    assert reference_verdict(req, d, scope, ad, elig, funnel, [])["usable"] is False
    sale = funnel + [{"report_id": "outcome-report_2", "event": "sale", "stage": "outcome", "count": 3, "reported_on": "2026-04-03"}]
    v = reference_verdict(req, d, scope, ad, elig, sale, [])
    assert v["usable"] is True and v["qualifying_outcomes"] == 3
    assert reference_verdict(req, dict(d, delivery_date="2026-06-01"), scope, ad, elig, sale, [])["usable"] is False


def test_future_dated_reference_exposes_no_numbers(ds, scored):
    from datetime import date, timedelta
    req, did = _peer_reference_case(ds, scored)
    d = ds.ids[did]
    early = (date.fromisoformat(d["delivery_date"]) - timedelta(days=1)).isoformat()
    req = dict(req, as_of=early)
    row, trace = run_case(ds, req)
    v = trace["reference_deliveries"][0]
    assert set(v) == {"delivery_id", "usable", "pooled", "reasons"} and v["usable"] is False
    assert did not in {r["source_id"] for r in row["evidence_refs_json"]}
    assert not any(did in c["returned_ids"] for c in trace["tool_calls"])


def test_named_deliveries_only_from_question_text():
    from agent.references import named_deliveries
    q = "Use delivery_12 as the reference extract for this review."
    assert named_deliveries({"reference_ids": ["delivery_999", "delivery_12", "ad_3"]}, q) == ["delivery_12"]


def test_arm_value_basis_matches_pair_terms():
    from agent.pipeline import _arm_value_basis, _pair_value_basis
    req = {"as_of": "2026-12-16", "incentive_cost_usd": "", "outcome_value_usd": ""}
    spec = {"value_terms": [{"ad_id": "ad_1", "value_per_outcome_usd": 22.0, "effective_on": "2026-12-15", "signed": True},
                            {"ad_id": "ad_2", "value_per_outcome_usd": 25.0, "effective_on": "2026-12-15", "signed": True}]}
    arm = _arm_value_basis(req, ["ad_1"], ["s1"], {}, {}, spec)
    assert arm == _pair_value_basis(req, "ad_1", "s1", {}, {}, spec) and arm["value_per_outcome_usd"] == 22.0
    assert _arm_value_basis(req, ["ad_1", "ad_2"], ["s1"], {}, {}, spec)["usable"] is False


def test_operational_export_never_overrides_signed_reconciliation():
    from agent.metrics import controlling_report
    signed_early = {"report_id": "outcome-report_1", "reported_on": "2026-01-26", "count": 23,
                    "measurement_definition": "Signed seven-day reconciliation. One request per household."}
    signed_late = {"report_id": "outcome-report_2", "reported_on": "2026-01-28", "count": 13,
                   "measurement_definition": "Signed seven-day reconciliation. One request per household."}
    export = {"report_id": "outcome-report_3", "reported_on": "2026-01-29", "count": 27,
              "measurement_definition": "Operational dashboard export. Rolling 14-day request submissions at "
                                        "refresh time. Includes repeated household submissions."}
    assert controlling_report([signed_early, signed_late, export])["report_id"] == "outcome-report_2"
    assert controlling_report([signed_early, export])["report_id"] == "outcome-report_1"
    assert controlling_report([export])["report_id"] == "outcome-report_3"
    plain_early = {"report_id": "outcome-report_4", "reported_on": "2026-01-20", "count": 30,
                   "measurement_definition": ""}
    assert controlling_report([plain_early, signed_early])["report_id"] == "outcome-report_1"


def test_evaluator_mirrors_controlling_rule():
    from evaluation.data import controlling_key
    signed = {"reported_on": "2026-01-26", "measurement_definition": "Signed seven-day reconciliation."}
    export = {"reported_on": "2026-01-29", "measurement_definition": "Operational dashboard export. Rolling 14-day."}
    assert max([signed, export], key=controlling_key) is signed


def test_metrics_for_no_deliveries_is_unavailable(reqs):
    from agent.metrics import metrics_for
    req = next(iter(reqs.values()))
    m = metrics_for(req, "ad_x", "scope_x", [], {}, {})
    assert m.primary["status"] == "unavailable" and m.secondary["status"] == "unavailable"
    assert m.secondary["meets_limit"] is None


def test_failed_case_leaves_budget_unallocated(reqs):
    from agent.pipeline import failed_case
    req = next(iter(reqs.values()))
    row, trace = failed_case(req, RuntimeError("boom"))
    assert row["allocations_json"] == [] and float(row["unallocated_budget_usd"]) == float(req["budget_usd"])
    assert "boom" in trace["error"] and "unallocated" in row["rationale"]


def test_test_timing_only_from_explicit_statements():
    from agent.perception import validate_test_timing
    q = ("Recommend a test. Credit one household when lines are active within seven days of the ad click. "
         "Say whether both arms can report by January 31.")
    t = validate_test_timing([{"result_needed_by": "2026-01-31", "reporting_days": 7}], q)[0]
    assert t["result_needed_by"] == "2026-01-31" and t["reporting_days"] is None
    t = validate_test_timing([{"result_needed_by": "2026-03-15"}], "Recommend a test and any stated review date.")[0]
    assert t["result_needed_by"] is None
    t = validate_test_timing([{"reporting_days": 3}], "Results need three days to settle after delivery.")[0]
    assert t["reporting_days"] == 3


def test_pair_with_only_superseded_limits_is_blocked():
    from agent.allocate import Constraints, fundability, latest_limits, ungoverned_pairs
    from agent.metrics import PairMetric
    lims = [{"limit_id": "ad-limit_1", "scope_id": "scope_1", "ad_id": "ad_1", "max_spend_usd": 50,
             "effective_on": "2026-01-01", "reported_on": "2026-01-01"}]
    terms = {"ad-limit_1": {"status": "superseded"}}
    gov = latest_limits(lims, "2026-02-01", terms)
    assert gov == {}
    c = Constraints(ungoverned=ungoverned_pairs(lims, "2026-02-01", gov))
    p = PairMetric("ad_1", "scope_1", ["d"], 10.0, 5,
                   {"name": "cost_per_outcome", "value": 2, "status": "confirmed", "_raw": 2.0},
                   {"name": "x", "value": 1, "status": "confirmed", "meets_limit": True})
    assert any("none governs" in r for r in fundability(p, None, c))
    future = [{**lims[0], "effective_on": "2026-03-01"}]
    assert ungoverned_pairs(future, "2026-02-01", {}) == set()


def test_guard_checks_governing_ad_limit(ds, reqs):
    from agent.guards import check_row
    req = next(iter(reqs.values()))
    sid = next(s["scope_id"] for s in ds.scopes_by_case[req["case_id"]] if s.get("eligible") == 1)
    budget = float(req["budget_usd"])
    row = {"case_id": req["case_id"], "allocations_json": [{"ad_variant_id": "ad_1", "scope": {"scope_id": sid},
                                                            "allocation_usd": 1.0}],
           "unallocated_budget_usd": budget - 1.0, "decision_metrics_json": [], "creative_recommendations_json": [],
           "comparisons_json": [], "evidence_refs_json": []}
    g = {x["name"]: x["passed"] for x in check_row(row, req, ds, {("ad_1", sid)}, {("ad_1", sid): 0.5})}
    assert g[f"ad_limit:ad_1@{sid}"] is False
    g = {x["name"]: x["passed"] for x in check_row(row, req, ds, {("ad_1", sid)}, {("ad_1", sid): 5})}
    assert g[f"ad_limit:ad_1@{sid}"] is True


def test_limit_numbers_must_be_stated_in_reason():
    from agent.perception import validate_limit_numbers
    reason = "Signed. Contribution is $18 per outcome. Media is $23 per arm with no setup charge."
    t = validate_limit_numbers({"contribution_per_outcome_usd": 18.0, "test_cost_per_arm_usd": 25.0,
                                "test_one_time_fee_usd": 0.0}, reason)
    assert t == {"contribution_per_outcome_usd": 18.0, "test_cost_per_arm_usd": None, "test_one_time_fee_usd": 0.0}
    t = validate_limit_numbers({"test_one_time_fee_usd": 0.0}, "Media is $23 per arm.")
    assert t["test_one_time_fee_usd"] is None
