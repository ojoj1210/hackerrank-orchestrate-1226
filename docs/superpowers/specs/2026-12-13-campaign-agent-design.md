# Campaign budget agent: design (Option A)

Approved 2026-12-13. Architecture: deterministic spine with the LLM at the edges (see CLAUDE.md, "Architecture options").

## Goal

For each row of `dataset/marketing_requests.csv`, write one plan row to `output.csv` (exact contract in CLAUDE.md). Every scored number comes from deterministic code. Models read free text and media, and write prose.

## Layout

```text
code/
  main.py                  CLI: python code/main.py [--input sample|scored] [--limit N] [--no-llm] [--workers N]
  requirements.txt
  DESIGN.md                decision register
  agent/
    config.py              paths, model ids, prices, .env loading
    data.py                L0: load tables; Toolbox(case) = as_of-filtered tool functions that log to the trace
    metrics.py             L2: controlling report selection, primary and secondary metrics, statuses, meets_limit
    allocate.py            L2: candidate filter + greedy allocation under scope caps, ad limits and budget
    experiments.py         L2: completed A/B arm pooling; proposed test cost, fit and timing
    perception.py          L1: request parser, creative-condition checker, media notes (cached)
    writer.py              L3: creative recs, proposed-test design, findings, evidence details, rationale
    guards.py              L4: row checks, repair, safe fallback
    llm.py                 Anthropic wrapper: disk cache, retries, JSONL call log with tokens and cost
    output.py              CSV writer (UTF-8, LF, compact JSON)
    pipeline.py            run_case(request) -> (row, trace)
  agent_traces/<case_id>.json
  cache/                   LLM and media caches (reproducible re-runs)
  runs/llm_calls.jsonl     one line per model call
  evaluation/              built in parallel (see the contract below)
tests/                     pytest engine tests against sample cases
```

## Engine rules (from the 37 worked samples)

- **Pairs:** every (ad, scope) with a delivery in an eligible scope (`eligible = 1`) of the case. Ineligible scopes are excluded from the metrics and cited only to explain an exclusion.
- **Cutoff:** a record is visible if `reported_on <= as_of`. Of the visible reports for the same delivery and metric, use the latest. Placeholder or dashboard measurement definitions never control. "Review still open" means the result is pending.
- **Primary:** `cost_per_outcome = spend / outcomes` (2 dp). `net_value = outcomes * outcome_value_usd - spend` (also subtract the incentive cost when given). `max_confirmed_outcomes = outcomes`.
- **Secondary:** `value = numerator / denominator * 100` (2 dp). It is `pending` when the numerator is null and `settles_on > as_of`, and `unavailable` when there is no report or the denominator is 0. `meets_limit` compares exact fractions, so 47/50 >= 94 passes.
- **Fundable:** the secondary status is confirmed and `meets_limit` is true, the pair meets the request's extra constraints (from the parser, e.g. minimum outcomes), the ad satisfies any creative condition in its ad limit (from the perception layer), and the ad limit's `effective_on <= as_of`.
- **Ranking:** cost per outcome ascending. Net value by net per dollar of spend, descending. Max confirmed outcomes by outcomes, descending.
- **Allocation:** greedy in rank order. `amount = min(ad limit max_spend, scope cap room left, budget left)`. Several ads may share one scope. Amounts are whole dollars as given by the caps. `unallocated = budget - sum(allocations)`.
- **Proposed test:** cost = the sum of arm prices plus fees. `available_for_test_usd = unallocated`. `fits_budget = cost <= available`. `fits_deadline` is set only when the request gives a date for the result.

## LLM layers (Sonnet 5.5; Haiku 5.5 is the evaluator judge)

- **parse_request(question, row) -> RequestSpec:** asks (list), markets named, min_outcomes, test prices per arm and fees, result-by date, creative or placement requirements, wants_test, wants_new_creative.
- **check_creative_condition(limit reason, ad copy, CTA, media notes) -> {applies, satisfied: true|false|null, evidence}:** an ad whose condition is not satisfied is not fundable.
- **describe_media(path):** images via vision; video via ffmpeg frames every ~1 s, labelled with mm:ss. Cached by file hash.
- **write_plan_text(facts) -> {creative_recommendations, proposed_comparisons, analyzed_findings, evidence_details, rationale}:** numbers come only from the facts. A guard checks that every number in the text appears in the facts.

All calls use strict tool schemas, temperature 0 and a disk cache. Any failure falls back to deterministic defaults and is flagged in the trace.

## Guards (every row)

- Header and order are exact; each `_json` cell is an array of objects; allocations plus unallocated equal the budget; no scope over its cap; every funded pair is fundable; cited IDs exist and are dated on or before `as_of`; no NaN.
- On failure: one repair attempt, then the deterministic fallback plan.

## Contract shared with the evaluator

- `output.csv`: the schema in CLAUDE.md.
- `code/agent_traces/<case_id>.json`: `{case_id, request, spec, tool_calls:[{tool, args, returned_ids}], pairs:[{ad_id, scope_id, spend, outcomes, primary, secondary, fundable, reasons}], allocations, guards:[{name, passed, detail}], llm_fallbacks:[...]}`
- `code/runs/llm_calls.jsonl`: `{ts, case_id, purpose, model, input_tokens, output_tokens, cache_read_tokens, cost_usd, cached}`

## Evaluator (`code/evaluation/main.py`)

Schema gate; per-column scoring against `sample_output.csv` (when run on the samples); invariants recomputed independently from the dataset for every case; Haiku judge on evidence, reasoning and decision; `evaluation.md` with one PASS/WARN/FAIL verdict and reasons per case; `usage_report.md` from the call log.

## Success criteria

- On the 37 samples: (ad, scope, amount) allocation set exact on >= 30, unallocated exact on >= 30, secondary status match >= 95%.
- All 500 scored rows pass the guards. A full run finishes within the time left. Per-request cost is reported.
