# Evaluator

Scores `output.csv` against the request file, the SQLite evidence and (optionally) agent traces and an LLM judge.

```bash
python code/main.py --input sample     # agent on the 37 worked samples -> code/runs/sample_output.csv
python code/evaluation/main.py --output output.csv --requests dataset/marketing_requests.csv \
    --samples dataset/sample_output.csv --sample-output code/runs/sample_output.csv
# development check against worked plans, offline:
python code/evaluation/main.py --output dataset/sample_output.csv --requests dataset/sample_marketing_requests.csv \
    --samples dataset/sample_output.csv --no-judge --out-dir <scratch dir>
```

Options: `--samples` (worked plans) with `--sample-output` (the agent's sample run, scored per column into `evaluation.md`), `--traces code/agent_traces`, `--calls code/runs/llm_calls.jsonl`, `--no-judge`, `--judge-limit N`, `--out-dir`.
Writes `evaluation.md` (one verdict per case) and `usage_report.md`. The judge needs `ANTHROPIC_API_KEY` (repo-root `.env`); results are cached in `code/evaluation/.judge_cache/` and judge calls logged to `code/runs/judge_calls.jsonl`.

## Checks

| Check | Severity | Meaning |
| --- | --- | --- |
| schema | FAIL | Header/order, one row per request, UTF-8 + LF, every `_json` cell is a list of objects with the keys in `dataset/output_json.md` |
| budget_sum | FAIL | allocations + unallocated equals budget (0.01) |
| scope_membership / eligibility | FAIL | allocated scope belongs to the case and is eligible |
| scope_cap | FAIL | per-scope total within `max_spend_usd` (null cap = unlimited) |
| ad_limit | FAIL | per (scope, ad) within the latest ad limit with `reported_on` and `effective_on` <= `as_of` |
| delivery_exists | FAIL | allocated ad has a delivery in that scope by `as_of` |
| secondary_limit | FAIL | funded pair's pooled secondary rate (latest report per delivery by `as_of`) is confirmed and meets the limit, compared as exact fractions |
| evidence_valid | FAIL | every `source_id` exists and is not dated after `as_of` |
| test_fits_budget | FAIL | `fits_budget` is consistent with the stated cost and available budget |
| primary_recompute | WARN | reported `cost_per_outcome` equals spend / outcomes recomputed from deliveries and outcome reports |
| trace / fallback / judge | WARN | no trace, LLM fallback recorded, fundable pairs but no allocation, judge grades weak or fail |

Verdict: FAIL if any FAIL check trips, else WARN if any warning, else PASS.
Sample scoring compares allocations, unallocated, per-pair metrics, comparisons, evidence refs and creative ad sets to the worked plans.
Tests: `python -m pytest code/tests/test_evaluation.py -q` (offline, judge disabled).
