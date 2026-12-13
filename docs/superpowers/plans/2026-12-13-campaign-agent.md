# Campaign budget agent: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development for the parallel evaluator task; the other tasks run inline in the orchestrator session. Steps use `- [ ]` checkboxes.

**Goal:** Generate `output.csv` (500 plans) with a deterministic engine plus LLM perception and writing, and an evaluator that writes `evaluation.md` and `usage_report.md`.

**Architecture:** L0 typed tools with an `as_of` cutoff, L1 LLM request parser and creative checker, L2 pure metrics and allocation, L3 LLM writer, L4 guards. Every call and trace is logged.

**Tech Stack:** Python 3.12, sqlite3 and csv from the standard library, `anthropic`, `pydantic`, `python-dotenv`, `pytest`, ffmpeg (video frames).

**Spec:** `docs/superpowers/specs/2026-12-13-campaign-agent-design.md`

## Global Constraints

- Never modify `dataset/`. Never hand-edit `output.csv`. No case IDs or answers hardcoded in code.
- Only evidence with `reported_on <= as_of`. API key read from `.env` (`ANTHROPIC_API_KEY`) only.
- Models: `claude-sonnet-5-5` for agent calls, `claude-haiku-5-5` for the evaluator judge.
- Output header: `case_id,allocations_json,unallocated_budget_usd,decision_metrics_json,creative_recommendations_json,comparisons_json,evidence_refs_json,rationale`. UTF-8, LF, compact JSON.
- Trace and call-log schemas exactly as in the spec ("Contract shared with the evaluator").
- Commit after each verified task on `feat/agent` (evaluator: `feat/evaluator` worktree).

---

### Task 1: L0 data and tools (`code/agent/config.py`, `code/agent/data.py`)
**Produces:** `Dataset.load(root) -> Dataset`; `Toolbox(ds, request: dict, trace: Trace)` with methods `brief()`, `scopes(eligible_only=False)`, `deliveries(scope_ids)`, `outcomes(delivery_ids)`, `secondary(delivery_ids)`, `ad_limits(scope_ids)`, `ab_tests(delivery_ids)`, `video_segments(delivery_ids)`, `ad(ad_id)`. Each returns dicts filtered by `as_of` and appends `{tool,args,returned_ids}` to `trace.tool_calls`.
- [ ] Test: for case_01, `deliveries` returns delivery_01..04; `secondary` excludes secondary-report_05 (reported 06-08 > as_of 06-05).
- [ ] Implement, run `pytest tests/test_data.py`, commit.

### Task 2: L2 metrics (`code/agent/metrics.py`)
**Consumes:** Toolbox. **Produces:** `pair_metrics(tb, spec) -> list[PairMetric]` (ad_id, scope_id, delivery_ids, spend, outcomes, primary{name,value,unit,status}, secondary{...,meets_limit}, report_ids).
- [ ] Tests (sample values): case_01 ad_13/scope_110 cost per outcome 6.0, secondary 12.0, meets false; ad_12/scope_29 secondary pending; case_12 ad_53/scope_46 net_value 343; case_25 ad_113 94.0 >= 94 meets true; case_02 excludes ineligible scope_35.
- [ ] Implement controlling-report selection (latest visible; skip placeholder definitions; open review means pending), run tests, commit.

### Task 3: L2 allocation and experiments (`code/agent/allocate.py`, `code/agent/experiments.py`)
**Produces:** `allocate(pairs, scopes, limits, budget, objective, spec, creative_ok) -> (allocations, unallocated, reasons)`; `analyze_ab(tb, pairs) -> list[dict]`; `test_feasibility(spec, unallocated, as_of) -> dict`.
- [ ] Tests: case_01 gives [(ad_12,scope_110,55),(ad_13,scope_29,110)] with 15 left; case_16 places three allocations with 36 left; case_26 gives 0 left; case_35 gives ad_76 50 with 20 left; case_636 gives a test cost of 50 with 60 available, fits true.
- [ ] Implement, run tests, commit.

### Task 4: Pipeline, output and guards without the LLM (`pipeline.py`, `output.py`, `guards.py`, `code/main.py`)
**Produces:** `run_case(ds, request, llm|None) -> (row: dict, trace: dict)`; `write_csv(rows, path)`; `check_row(row, request, ds) -> list[GuardResult]`.
- [ ] `python code/main.py --input sample --no-llm` writes `code/runs/sample_output.csv`; a quick scorer prints allocation and unallocated match counts against `dataset/sample_output.csv`. Iterate on the engine until >= 30/37.
- [ ] `python code/main.py --no-llm` writes a valid 500-row `output.csv`. Commit.

### Task 5 (parallel, Sonnet subagent, worktree `feat/evaluator`): evaluator (`code/evaluation/`)
**Consumes:** only the contract files (output CSV, traces, call log) plus `dataset/`.
- [ ] `python code/evaluation/main.py --output <csv> [--samples]`: schema gate; per-column sample scoring; independent invariants recomputed from the dataset; Haiku judge (skipped if there is no key or `--no-judge` is passed); writes `evaluation.md` (a summary plus one verdict per case) and `usage_report.md` (per model, totals, per-request averages, cost).
- [ ] Unit tests with tiny fixtures; run against the Task 4 CSV; commit on the branch; the orchestrator reviews and merges.

### Task 6: LLM client and L1 perception (`llm.py`, `perception.py`)
**Produces:** `LLM.call(purpose, case_id, model, system, messages, tool_schema) -> dict` (cached, logged); `parse_request(llm, request) -> RequestSpec`; `check_creative_condition(llm, limit, ad, media_notes) -> dict`; `media_notes(llm, path) -> dict`.
- [ ] Run on 5 samples; check the RequestSpec fields by hand; wire into allocation (min_outcomes, creative conditions); re-score the samples; commit.

### Task 7: L3 writer (`writer.py`)
**Produces:** `write_plan_text(llm, facts) -> dict` with creative_recommendations, proposed comparisons, analyzed findings, evidence details and rationale; number-grounding guard with a template fallback.
- [ ] Run the samples; inspect 5 rows; commit.

### Task 8: Full run and docs
- [ ] Full scored run with the LLM, then the evaluator on output and samples; `code/README.md`, `code/DESIGN.md` (decision register); sync the root README/CLAUDE.md run commands; commit.
- [ ] Package `code.zip` only when the user asks.
