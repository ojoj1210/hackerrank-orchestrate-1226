import csv
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "code"))

from evaluation import pipeline, schema, usage  # noqa: E402

DATASET = REPO / "dataset"
SAMPLE_OUT = DATASET / "sample_output.csv"
SAMPLE_REQ = DATASET / "sample_marketing_requests.csv"


def _write(tmp_path, rows, name="out.csv"):
    p = tmp_path / name
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=schema.HEADER, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return p


def _sample_rows(n=2):
    with open(SAMPLE_OUT, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))[:n]


def _requests_for(tmp_path, ids):
    with open(SAMPLE_REQ, encoding="utf-8", newline="") as f:
        rd = csv.DictReader(f)
        rows = [r for r in rd if r["case_id"] in ids]
    p = tmp_path / "req.csv"
    with open(p, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return p


def _run(tmp_path, rows, samples=None):
    out = _write(tmp_path, rows)
    req = _requests_for(tmp_path, {r["case_id"] for r in rows})
    return pipeline.evaluate(out, req, DATASET, samples_path=samples, use_judge=False)


def test_worked_samples_pass_invariants(tmp_path):
    res = _run(tmp_path, _sample_rows(2))
    assert res["file_errors"] == []
    assert all(v["verdict"] != "FAIL" for v in res["cases"].values())


def test_budget_sum_break_fails(tmp_path):
    rows = _sample_rows(2)
    rows[0]["unallocated_budget_usd"] = "9999"
    res = _run(tmp_path, rows)
    v = res["cases"][rows[0]["case_id"]]
    assert v["verdict"] == "FAIL" and any(f.startswith("budget_sum") for f in v["fails"])
    assert res["cases"][rows[1]["case_id"]]["verdict"] != "FAIL"


def test_overspending_scope_or_ad_limit_fails(tmp_path):
    rows = _sample_rows(1)
    allocs = json.loads(rows[0]["allocations_json"])
    allocs[0]["allocation_usd"] += 1000
    rows[0]["allocations_json"] = json.dumps(allocs, separators=(",", ":"))
    rows[0]["unallocated_budget_usd"] = str(float(rows[0]["unallocated_budget_usd"]) - 1000)
    res = _run(tmp_path, rows)
    fails = res["cases"][rows[0]["case_id"]]["fails"]
    assert any(f.startswith(("scope_cap", "ad_limit")) for f in fails)


def test_unknown_evidence_and_bad_json_fail(tmp_path):
    rows = _sample_rows(2)
    refs = json.loads(rows[0]["evidence_refs_json"]) + [{"source_id": "outcome-report_99999", "detail": "x"}]
    rows[0]["evidence_refs_json"] = json.dumps(refs)
    rows[1]["comparisons_json"] = "not json"
    res = _run(tmp_path, rows)
    assert any(f.startswith("evidence_valid") for f in res["cases"][rows[0]["case_id"]]["fails"])
    assert any(f.startswith("schema") for f in res["cases"][rows[1]["case_id"]]["fails"])


def test_missing_row_and_header(tmp_path):
    rows = _sample_rows(2)
    out = _write(tmp_path, rows[:1])
    req = _requests_for(tmp_path, {r["case_id"] for r in rows})
    res = pipeline.evaluate(out, req, DATASET, use_judge=False)
    assert res["cases"][rows[1]["case_id"]]["verdict"] == "FAIL"
    assert res["file_errors"]
    bad = tmp_path / "bad.csv"
    bad.write_text("case_id,foo\nx,y\n", encoding="utf-8")
    _, errs = schema.load_output(bad)
    assert any("header" in e for e in errs)


def test_sample_vs_itself_scores_100(tmp_path):
    rows = _sample_rows(3)
    res = _run(tmp_path, rows, samples=SAMPLE_OUT)
    agg = res["sample"]["aggregate"]
    assert agg["alloc_exact"] == 1.0 and agg["unallocated"] == 1.0 and agg["evidence_recall"] == 1.0


def test_sample_scoring_detects_difference(tmp_path):
    rows = _sample_rows(2)
    allocs = json.loads(rows[0]["allocations_json"])
    allocs[0]["allocation_usd"] -= 1
    rows[0]["allocations_json"] = json.dumps(allocs, separators=(",", ":"))
    res = _run(tmp_path, rows, samples=SAMPLE_OUT)
    assert res["sample"]["per_case"][rows[0]["case_id"]]["alloc_exact"] == 0.0
    assert res["sample"]["per_case"][rows[0]["case_id"]]["alloc_pairs"] == 1.0


def test_usage_report_missing_log(tmp_path):
    txt = usage.build_usage_report(tmp_path / "nope.jsonl", tmp_path / "nope2.jsonl", 500)
    assert "not found" in txt and "$" not in txt.split("## Evaluator")[0].replace("Estimated", "")


def test_usage_report_totals(tmp_path):
    p = tmp_path / "c.jsonl"
    p.write_text(json.dumps({"model": "m", "input_tokens": 100, "output_tokens": 50, "cache_read_tokens": 0,
                             "cost_usd": 1.0, "cached": False}) + "\n", encoding="utf-8")
    txt = usage.build_usage_report(p, tmp_path / "x", 2)
    assert "| Anthropic | m | 1 | 1 | 0 |" in txt and "Average fresh-call tokens per request: 75" in txt


def test_usage_report_scoped_to_requests(tmp_path):
    p = tmp_path / "c.jsonl"
    rows = [{"case_id": "case_1", "model": "m", "input_tokens": 100, "output_tokens": 0, "cost_usd": 1.0},
            {"case_id": "case_2", "model": "m", "input_tokens": 100, "output_tokens": 0, "cost_usd": 1.0},
            {"case_id": "case_99", "model": "m", "input_tokens": 999, "output_tokens": 0, "cost_usd": 9.0},
            {"case_id": "media/x/a.mp4", "model": "m", "input_tokens": 10, "output_tokens": 0, "cost_usd": 0.5}]
    p.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    txt = usage.build_usage_report(p, tmp_path / "x", 2, case_ids=["case_1", "case_2"])
    assert "| Anthropic | m | 2 |" in txt
    assert "| Anthropic | m (one-time media pass) | 1 |" in txt
    assert "Total model calls: 3" in txt and "1 logged calls for other case ids" in txt
    assert "Total estimated cost: $2.5000" in txt


def test_usage_report_fresh_vs_replayed_and_media_once(tmp_path):
    p = tmp_path / "c.jsonl"
    rows = [{"case_id": "case_1", "model": "m", "input_tokens": 100, "output_tokens": 0, "cost_usd": 1.0,
             "cached": False},
            {"case_id": "case_2", "model": "m", "cost_usd": 0.0, "cached": True, "original_cost_usd": 2.0},
            {"case_id": "media/a.png", "purpose": "describe_media", "model": "m", "cost_usd": 0.0,
             "cached": True, "original_cost_usd": 0.25},
            {"case_id": "media/a.png", "purpose": "describe_media", "model": "m", "cost_usd": 0.0,
             "cached": True, "original_cost_usd": 0.25}]
    p.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    txt = usage.build_usage_report(p, tmp_path / "x", 2, case_ids=["case_1", "case_2"])
    assert "Cost of fresh calls in this run: $1.0000" in txt
    assert "Original cost of cache-replayed calls: $2.2500" in txt
    assert "Total estimated cost: $3.2500" in txt
    assert "1 creatives described once each (0 fresh, 1 from the media cache), original cost $0.2500" in txt
