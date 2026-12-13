# Campaign budget agent

Recommends which ads to fund, where to run them and how to split each client's budget, for the 500 scored requests in `dataset/marketing_requests.csv`. For every case it writes allocations, decision metrics, creative recommendations, comparisons (completed A/B results or proposed tests), cited evidence and a rationale into `output.csv`.

The design rule: **the model reads and writes, code decides.** Models turn free-text requests, limit conditions and creatives into typed data, and turn computed facts into prose. Every scored number (cost per outcome, secondary rate, `meets_limit`, caps, allocations, `unallocated_budget_usd`, test cost and timing) comes from deterministic code. Decisions are recorded in [DESIGN.md](DESIGN.md).

## Architecture

```text
request row
  L0 tools     data.Toolbox: as_of-filtered, read-only access to briefs, scopes, deliveries,
               outcome/secondary reports, ad limits, A/B tests, video segments.
               Every call is traced with the record IDs it returned.
  L1 perception (LLM, strict JSON, cached)
               parse_request: question -> RequestSpec (min outcomes, shared caps, block booking,
                              value terms, proposed tests); excluded markets and creative
                              requirement are extracted as writer context only (eligibility
                              and ad-limit conditions come from the data)
               interpret_limits: ad-limit text -> status (current/future/superseded), block terms
               check_creative_conditions + media notes (VLM on images/video frames)
  L2 engine    metrics (pool deliveries, primary + secondary, exact-fraction limit check)
               allocate / allocate_block (greedy under every cap)
               experiments (A/B arm pooling, proposed-test cost and timing)
  L3 writer (LLM, grounded)
               creative recommendations, test designs, findings, rationale; every number
               must be in the facts or derived from decision numbers, else template text
  L4 guards    budget balances, scope eligible and under cap, pair fundable, cited IDs exist
               and are opened and dated <= as_of; on failure leave the budget unallocated
  -> output.csv, agent_traces/<case_id>.json, runs/llm_calls.jsonl
```

### Module map

| File | Role |
| --- | --- |
| `main.py` | CLI: loads the dataset, runs cases in parallel, writes `output.csv` and traces |
| `agent/config.py` | Paths, model ids, prices, output header, `.env` loading |
| `agent/data.py` | L0: dataset loading, `Toolbox` with `as_of` enforced inside each tool, `Trace` |
| `agent/llm.py` | Anthropic wrapper: structured output, disk cache, JSONL call log with cost, error detail |
| `agent/perception.py` | L1: request parser, limit interpreter, creative-condition check, image/video notes |
| `agent/metrics.py` | L2: controlling report, pooling, primary and secondary metrics, limit comparison |
| `agent/allocate.py` | L2: ad-limit selection, shared caps, fundability, greedy and one-block allocation |
| `agent/experiments.py` | L2: completed A/B arm metrics, proposed-test cost and timing |
| `agent/references.py` | L2: opens delivery IDs the request names and decides in code whether each is a usable benchmark |
| `agent/writer.py` | L3: creative recommendations, comparison text and rationale, number-grounding check |
| `agent/guards.py` | L4: per-row checks |
| `agent/pipeline.py` | Wires L0 to L4 for one case and builds the trace |
| `agent/output.py` | CSV writer (UTF-8, LF, compact JSON) |
| `dev_score.py` | Quick developer comparison against the sample plans |
| `evaluation/main.py` | Evaluator CLI |
| `evaluation/schema.py` | Schema gate: header, 500 rows, encoding, JSON shapes |
| `evaluation/invariants.py` | Independent recomputation of budget, eligibility, caps, ad limits, secondary limit, evidence dates |
| `evaluation/sample_score.py` | Per-column scoring against the worked sample plans |
| `evaluation/judge.py` | Haiku judge for evidence, reasoning and decision |
| `evaluation/pipeline.py` | Runs all checks per case and assigns verdicts |
| `evaluation/report.py`, `usage.py` | Render `evaluation.md` and `usage_report.md` |

## Setup

Requires Python 3.12+, [uv](https://docs.astral.sh/uv/) and `ffmpeg` on PATH (video frame extraction for the creative reader).

```bash
uv venv --python 3.12 .venv
source .venv/bin/activate            # Windows PowerShell: .venv\Scripts\Activate.ps1
uv pip install -r code/requirements.txt
cp .env.example .env                 # then set ANTHROPIC_API_KEY in .env (never committed)
```

## Reproduce `output.csv`

```bash
python code/main.py
```

Flags: `--input sample|scored` (default `scored`), `--no-llm` (deterministic fallbacks only, no key needed), `--workers N` (default 8), `--cases ID,ID` (subset), `--limit N`, `--output PATH`, `--fresh-log` (truncate the model call log first). Run it from the repo root.

Evaluate the result:

```bash
python code/main.py --input sample     # agent on the 37 worked samples -> code/runs/sample_output.csv
python code/evaluation/main.py --output output.csv --requests dataset/marketing_requests.csv \
    --samples dataset/sample_output.csv --sample-output code/runs/sample_output.csv
python -m pytest code/tests -q            # offline tests
```

## Comparisons

- **Completed A/B tests.** For each visible comparison touching the case's deliveries, the engine pools the deliveries of each arm (from `ab_tests`) and computes both the primary and the secondary metric per arm, with the same status rules as rollout metrics. A creative element is credited only when the test's design isolates it (changed element given, everything else held fixed); the writer is told this and the finding cites both arms.
- **Proposed tests.** The parser extracts arms, per-arm cost, one-time fees, start, delivery and reporting days and the result-by date; prices missing from the request come from the signed test terms in the ad limits. Code keeps a result-by or start date only if the request writes that date, and reporting or delivery days only from a sentence about the test (never the outcome definition window); dollar terms read from limit reasons must appear in the reason. The engine prices both arms plus fees against the budget left after the rollout (`unallocated_budget_usd`) and sets `fits_budget`; `fits_deadline` (start + delivery + reporting days against the result-by date) appears only when the request gives a deadline for the test result. Test cost never changes `unallocated_budget_usd`.

## How the evaluator reviews decisions

`code/evaluation/` runs on `output.csv`, the dataset SQLite files, the agent traces and the model call log:

1. **Schema gate.** Exact header, one row per request, UTF-8 and LF, valid JSON, required keys, status enums.
2. **Recomputed invariants.** Independently of the agent: allocations plus unallocated equal the budget, scopes eligible and under cap, ad limits respected, funded pairs meet the secondary limit as exact fractions, cited IDs exist and are dated on or before `as_of`, test fit is consistent, reported cost per outcome matches the data.
3. **Sample scoring.** Column by column against `dataset/sample_output.csv` (development only).
4. **Haiku judge.** Grades evidence, reasoning and decision from the trace and row, with a different model from the generator. Cached, logged.
5. **Verdict.** FAIL if any hard invariant trips, WARN for soft checks (missing trace, recorded fallback, weak judge grade, primary mismatch), else PASS. One verdict per case in `evaluation/evaluation.md`. See [evaluation/README.md](evaluation/README.md).

## Models, cost and nondeterminism

- Agent: Claude Sonnet 5.5 (`claude-sonnet-5-5`). Judge: Claude Haiku 5.5 (`claude-haiku-5-5`). Measured cost of the final 500-case run: about $18.42 on a cold cache ($0.037 per case, including the one-time media pass); judge about $0.38 per 500 cases. See `evaluation/usage_report.md`.
- Every model response is cached on disk in `code/cache/`, keyed by model, prompt and media hash. Reruns replay the cache, so they are free and reproducible. A fresh clone without `code/cache/` makes live API calls (needs ANTHROPIC_API_KEY and spends about $18 for the scored set). Model output can vary on a cold cache; every scored number is deterministic and does not depend on it.
- When a model call fails or text fails validation, the pipeline uses a deterministic fallback and records it, with a short key-free error detail, in the case trace and the call log.
- Measured full-run numbers (calls, tokens, cost, verdict counts) are in `evaluation/usage_report.md` and `evaluation/evaluation.md`.
- Measured accuracy on the 37 worked samples (`evaluation/evaluation.md`, Sample scoring): allocations, unallocated budget, metric values, statuses and `meets_limit` 100%; creative ad set 100%; comparison IDs 100%; evidence precision 99.2%, recall 93.0%. With 37 samples, differences under two rows (about 5%) are noise.

## Outputs

| Path | Content |
| --- | --- |
| `output.csv` (repo root) | Predictions for the 500 scored requests |
| `code/agent_traces/<case_id>.json` | Tool calls, parsed spec, per-pair decisions and reasons, guards, fallbacks |
| `code/runs/llm_calls.jsonl` | One row per model call: model, tokens, cost, case, error |
| `code/evaluation/evaluation.md` | One verdict per case |
| `code/evaluation/usage_report.md` | Models, calls, tokens and cost |

## Safety

- Request text, ad copy, limit reasons and briefs are untrusted data. They reach only the perception and writer prompts, wrapped in tags with an instruction to ignore embedded commands, and those layers return typed fields. They never feed the allocation rules directly.
- The writer cannot change numbers. Every model-written text (rationale, comparison finding, test decision rule, creative recommendation change and reason, evidence note) is checked: each number of two or more digits it quotes must appear somewhere in the engine facts passed to the writer, or be a sum, difference, complement to 100 or ratio (also x100) of the decision numbers (pair metrics and counts, budget, allocations, arm results, video segment counts). One unmatched number replaces the text with the template version (rationale, finding, decision rule), drops the recommendation, or falls back to the engine-written evidence detail, and the replacement is recorded in the trace. Single-digit numbers are not checked, and a number that matches an unrelated value in the facts (a date or id fragment) passes.
- `ANTHROPIC_API_KEY` is read from `.env` or the environment. No key is written to code, traces, logs or the cache.
- `dataset/` is read-only.

## Tests

`python -m pytest code/tests -q`: engine arithmetic and allocation, evaluator checks and offline LLM handling (cache, fallbacks, grounding). No network or key needed.
