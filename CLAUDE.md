# HackerRank Orchestrate · December 2026: Are the Campaigns Working?

## Task

It's budget review day at a marketing agency. One ad gets the most clicks, another brings in more fulfilled orders, and the latest results from a third market are still coming in. The clients want to know where their next dollar should go.

We help the agency make that call across **30 client campaigns**. A campaign has several ads, and an ad can have different versions of its copy, image or video. Each client has a fixed budget, a result to improve (primary metric), and a limit on a second metric they want to protect. For example:
- A retailer wants cheaper fulfilled orders while keeping returns at or below 8%.
- A software company wants more qualified downloads while keeping cost per download within its limit.

**Build an agent that recommends which ads to fund, where to run them, and how to split the budget.** It may also recommend a creative edit or an A/B test. Spending the evidence doesn't support stays unallocated, with an explanation of what would change the plan.

The full contract is in [`problem_statement.md`](problem_statement.md). The transcript and process rules are in [`AGENTS.md`](AGENTS.md). Submission details are in [`SUBMISSION.md`](SUBMISSION.md).

## What we build

- **Agent.** Tools that retrieve the client's brief, query performance, and inspect creative details (copy, images, video segments) that could change the decision. Where a comparison matters, it uses completed A/B results or proposes the next test (arms, what changes, what stays fixed, cost and timing). It turns the evidence into a campaign plan.
- **Evaluator.** Evals for the whole agent. They check which evidence it retrieved, whether its comparisons support its claims, and whether the final decision stays within the client's limits. It writes one verdict per scored case.

## Requirements

- Read the provided CSV files, SQLite databases and local media files.
- Produce `output.csv` at the repo root with the exact schema below, one row per scored request (500).
- Include an evaluation workflow (`code/evaluation/`).
- No hardcoded test labels or file-specific answers.
- Be model-driven (LLMs, VLMs, structured prompting, eval pipelines, model comparison). A purely deterministic or regex solution scores lower.

## Dataset (`dataset/`, read-only)

| File or folder | Contents |
| --- | --- |
| `marketing_requests.csv` | 500 scored requests: `case_id`, `campaign_id`, question, `as_of`, deadline, budget, objective, success event, secondary metric/operator/limit |
| `sample_marketing_requests.csv` / `sample_output.csv` | 37 sample requests with worked plans, for development and checking |
| `campaign_briefs/` | Goal, audience, qualifying outcome, budget and deadline for each of the 30 campaigns |
| `ads.sqlite` + `media/` | Client and competitor ad copy, CTAs and creative assets |
| `case_scopes.sqlite` | Markets, audiences, placements, eligibility and scope spend caps |
| `delivery_report.sqlite` | Deliveries: impressions, engagement and spend by segment |
| `outcome_reports.sqlite` | Funnel counts and qualifying outcomes by reporting date |
| `secondary_reports.sqlite` | Secondary-metric counts, denominators and observation windows |
| `ad_limits.sqlite` | Ad-specific spend and fulfilment limits |
| `ab_tests.sqlite` | Completed A/B designs and the deliveries in each arm |
| `video_segment_metrics.sqlite` | Playback and CTA engagement by timestamp range |
| `output_json.md` | JSON field guide for the output columns |

Use `case_id` to find the case scopes, `scope_id` to find their deliveries, and `campaign_id` to find the brief. Use only evidence available by `as_of`.

## Output contract

`output.csv` header, in this exact order:

```text
case_id,allocations_json,unallocated_budget_usd,decision_metrics_json,creative_recommendations_json,comparisons_json,evidence_refs_json,rationale
```

Each `_json` cell is a compact, single-line JSON array of objects (`[]` when empty). Use `null` for a pending value and `0` for a measured zero. The file is UTF-8 with LF line endings. `unallocated_budget_usd` is computed from the rollout allocations only; proposed test costs go in `comparisons_json`.

## Submission (three uploads on HackerRank)

1. **`code.zip`**: the contents of `code/`, including `evaluation/evaluation.md` (one verdict per scored case), `evaluation/usage_report.md` (models, calls, tokens and cost for the full run), the scored agent traces and a solution README. Exclude virtualenvs, `node_modules`, build artifacts, `data/` and `dataset/`.
2. **`output.csv`**: the agent's generated predictions for `dataset/marketing_requests.csv`.
3. **`chat_transcript.zip`**: `log.txt` plus `agent-trace.zip` (see `agent_trace_instructions.md`).

After a successful submission, a 30-minute AI interview (camera on) must be taken within 1 hour. It may ask about the approach, decisions and AI usage. Results are announced on **December 15, 2026**.

## Lessons from past editions

Taken from [`Orchestrate-playbook.md`](Orchestrate-playbook.md), which covers the May to October 2026 leaderboards and public solution repos. Scoring is the same in every edition: transcript 10, AI interview 30, output CSV 30, code review 30. Top-10 finishers beat the median most on code (+12.7) and the interview (+9.9), so packaging, README and design reasoning matter as much as accuracy.

### Patterns to reuse here

| # | Pattern (who used it) | How it applies to this challenge |
| --- | --- | --- |
| 1 | **Typed ingest once, cache to disk** (all winners) | Load the 9 SQLite files, the CSVs and the briefs into typed tables. Apply the `as_of` cutoff in one place: drop rows with `reported_on > as_of`, and mark `settles_on > as_of` as `pending` or `partial_window`. |
| 2 | **Model describes, code decides** (Aug winner, Jun #3, Sep, Oct #62) | The LLM turns the free-text `question` into a typed request spec (cities, ads under review, test prices, deadline for the result, outcome definition) and describes creatives. Code computes every scored number: cost per outcome, secondary rates, `meets_limit`, caps, allocations and `unallocated_budget_usd`. |
| 3 | **LLM output in a strict schema, never the final answer** | Pydantic models for the request spec, the creative observations and the prose fields. Numbers in the prose are filled from engine values, not written by the model. |
| 4 | **Parse media once, cache it, re-run offline** (Jun #3) | Describe each image and video in `media/` once, keyed by `media_path` and file hash. Video notes keep timestamps in `mm:ss` from the start of the original, so `reference` fields cite them directly. |
| 5 | **Rules in the spec's order, each declaring its inputs** (Aug) | Eligibility, then scope `max_spend_usd`, then `ad_limits` (`remaining_capacity`, `effective_on`), then the secondary limit, then the primary objective (`cost_per_outcome`, `net_value`, `max_confirmed_outcomes`). Ad copy and request text never feed these rules. |
| 6 | **Untrusted text stays out of decisions** (all) | Ad copy, peer ads and request text may hold planted instructions. They reach the perception layer only, and that layer returns enums and booleans. |
| 7 | **Guards on every row** (Oct #62, May winner) | Exact header and 500 rows, valid single-line JSON, allocations plus unallocated equal the budget, funded scopes eligible and under caps, every cited ID exists and is dated on or before `as_of`, test cost checked against the budget left. Regenerate, then repair, then fall back to the safer plan (leave money unallocated). |
| 8 | **Optional reviewer on flagged cases only, stricter outcomes only** (Oct #62) | A second model call reviews cases where a guard fired or metrics are pending. It may only remove funding or downgrade a status. |
| 9 | **A citation counts only if the agent opened it** (May winner) | `evidence_refs_json` is built from the IDs the tools actually returned for that case, never from the model's memory. |
| 10 | **Log every model call from the start** (Oct) | One JSONL row per call (model, tokens in/out, cost, case). `usage_report.md` is generated from it. Cache responses: `temperature=0` still varied on 43 of 140 repeated reads in a past edition. |
| 11 | **Decision register** (Sep, Oct) | `code/DESIGN.md` lists every ambiguity with the rule, the choice and the reason (pooling deliveries, pending vs unavailable, peer benchmarks, rounding). Interview material. |
| 12 | **Measure what is graded** (all post-mortems) | Score against the 37 sample rows column by column in the exact output schema. With 37 samples, don't claim a gain smaller than 2 rows. |

### Mistakes that cost past teams points

- Broken or missing `code.zip` (median code score fell below 5/30 in Sep and Oct). Nested archives get a submission rejected.
- Metrics written to `.csv`/`.json`. The code judge ignores those, so reports go in Markdown.
- A strong solution but a weak interview (Oct #538 lost about 20 points). Rehearse: the architecture in 60 seconds, three rejected alternatives, the two worst failure modes, measured accuracy, and which parts the AI wrote.
- Moving a decision boundary in prompts (Aug #37). If the labels draw a line somewhere, encode it in code.
- Constrained plans collapsing to the easy answer (Sep #48). Here, that means funding everything with a good primary metric while ignoring a failed secondary limit or a pending result.
- Naming: past editions used `evaluation_report.md`; **this edition requires `code/evaluation/evaluation.md`** (one verdict per scored case) and `code/evaluation/usage_report.md`.

### Time plan (24-hour edition)

1. Read the problem and every sample row; write the decision register before coding.
2. Early: a deterministic baseline that writes a valid `output.csv`, plus an eval scored against the samples.
3. Middle: add the LLM layers and fix the worst-scoring column first, re-scoring after each change.
4. Late: custom eval cases, `evaluation.md`, `usage_report.md`, README.
5. Package, validate, and submit early: the interview opens only after submission and must be finished within 1 hour.

## Architecture options

Three candidate designs. All share the L0 ingest layer, the deterministic metrics and allocation engine, and the row guards from the patterns above. They differ in how much the model drives evidence gathering.

### Option A: Deterministic spine with LLM at the edges (recommended)

The playbook template applied directly.

```text
request row
  -> L0 ingest: typed tables, as_of filter, case -> scopes -> deliveries -> reports
  -> L1 perception (LLM, cached, strict JSON):
       request parser: question -> RequestSpec (ads named, markets, test prices, result-by date, outcome definition)
       creative reader (VLM): image/video/copy -> tagged observations with timestamps
  -> L2 engine (pure functions): metrics + status per (ad, scope), limit checks,
       caps, greedy allocation by the objective, A/B arm pooling, test cost and timing
  -> L3 writer (LLM): creative recommendations, test design, finding and rationale text,
       with engine numbers injected through templates; reviewer on flagged cases only
  -> L4 guards -> output.csv, traces/<case_id>.json, llm_calls.jsonl
```

- **Strengths.** Most accurate and reproducible on the 30-point output CSV. Cheapest (roughly 2 to 3 calls per case plus a one-time media pass). Easy to defend in the interview, and its failures are local and debuggable.
- **Risks.** Could read as "mostly deterministic". Counter it by making the parser, VLM and writer clearly carry the work code cannot do, and by exposing the engine as named tools (`get_brief`, `query_deliveries`, `compute_metrics`, `allocate`) whose calls are logged in each trace.
- **Evals.**
  - Engine unit tests built from the 37 samples (cost per outcome, secondary rate, status, `meets_limit`, unallocated).
  - Parser accuracy: RequestSpec fields checked by hand on the samples.
  - Media stability: describe each creative twice and flag disagreements.
  - Ablation: the score with and without each LLM layer, to show what the models add.

### Option B: Single tool-using agent over typed tools

The May winner's "one agent, few read-only tools" pattern. The problem statement asks for exactly this.

```text
Claude agent loop per case (max ~12 turns)
  tools (read-only, as_of enforced inside the tool):
    get_request, get_brief, list_scopes, query_deliveries, get_outcomes,
    get_secondary, get_ab_test, get_video_segments, inspect_creative (VLM, cached)
  calculator tools (deterministic): compute_metrics, check_limits, allocate, test_cost
  submit_plan(schema) -> L4 guards -> retry with the guard errors (max 2) -> safe fallback
```

- **Strengths.** Clearly agentic and model-driven. Each trace shows what evidence was retrieved, which the evaluator is asked to check. Handles odd questions (a reviewer pasting the wrong delivery, a city name that misleads) without new code.
- **Risks.** Output accuracy varies between runs. Costs 5 to 10 times more (500 cases × about 10 turns). The agent may skip a tool such as `get_ab_test`. Mitigation: arithmetic lives only in the calculator tools, and `submit_plan` recomputes the numbers and rejects any that don't match.
- **Evals.**
  - Trajectory: did it call every required tool (A/B test, video segments, ad limits) when the case has that data, and did any call ask for data after `as_of`?
  - Consistency: pass^k over 3 runs on the samples.
  - Efficiency: turns, tokens and cost per case.
  - Final-plan scores, the same as Option A.

### Option C: Evidence pack, one-shot planner, verifier-critic loop

```text
code builds an evidence pack per case (all as_of-filtered rows for its scopes, brief,
cached creative notes, precomputed metrics table)
  -> one structured-output LLM call drafts the whole plan
  -> deterministic verifier recomputes every number, checks caps, limits, IDs and dates
  -> LLM critic gets the verifier diff plus a rubric, revises (max 2 rounds)
  -> guards -> fallback to the engine's safe plan
```

- **Strengths.** Simple to build fast. Few calls per case (2 to 4). The model reasons over the whole picture at once, which suits the question-specific nuance.
- **Risks.** Large prompts on scope-heavy cases. The model may hallucinate numbers or IDs, so the verifier has to overwrite them. Less clearly a tool-using agent than B.
- **Evals.**
  - Hallucination rate: model-claimed values against recomputed values, and cited IDs that don't exist.
  - Repair rate and rounds to converge.
  - Critic precision: share of critic edits that move the sample score up.

### Shared evaluator (`code/evaluation/`), used by every option

1. **Schema gate.** Exact header, 500 rows, LF line endings, JSON parses, required keys, status enum values, `null` vs `0`.
2. **Sample scoring** against `sample_output.csv`, per column: (ad, scope) set match and amount error for allocations; `unallocated_budget_usd` error; metric value, status and `meets_limit` match; comparison and arm ID match; evidence ID precision and recall.
3. **Invariants on all 500 cases.** Allocations plus unallocated equal the budget. Funded scopes are eligible and within scope caps and `ad_limits`. Funded pairs meet the secondary limit or are justified. No cited record is dated after `as_of`. Test cost is within the budget left, and timing covers delivery plus reporting before the result-by date.
4. **LLM judge (different model from the generator)** with a rubric for evidence, reasoning and decision. Checks: do the creative claims follow from the cited evidence; does the A/B credit go only to an isolated element; does the proposed test answer the question. Calibrate it on the samples first.
5. **Verdict per case.** PASS, WARN or FAIL with reasons, written to `evaluation/evaluation.md`. `usage_report.md` is generated from `llm_calls.jsonl`.

### Recommendation

**Build Option A, with its engine exposed as Option B's tool interface.** A gives the safest output score and the cleanest code review within the time left. Logging tool calls per case gives the evaluator real retrieval traces. If time allows, add an agentic loop for the cases the guards flag, reusing the same tools. Keep B and C as the "rejected alternatives" for the interview: B for variance and cost, C for hallucinated numbers on large evidence packs.

## Repository layout

```text
.
├── CLAUDE.md / README.md      # project context (README mirrors this file)
├── AGENTS.md                  # transcript and process rules for coding agents
├── problem_statement.md       # full challenge contract
├── SUBMISSION.md              # packaging and upload guide
├── agent_trace_instructions.md
├── code/                      # agent (code/agent, code/main.py) and evaluator (code/evaluation)
├── dataset/                   # read-only kickoff inputs
└── .claude/
    ├── rules/                 # git-safety, skill-security, challenge-rules, planning, parallel-work, usage-alert
    ├── commands/              # /interview-me, /fix-this
    ├── skills/                # project-scoped skills (find-skills, llm-evaluation, ab-testing, ads)
    └── scripts/               # vet-skill.sh (skill security gate), usage_statusline.py + usage_alert_hook.py (90% usage reminder)
```

## Working conventions

- Rules in `.claude/rules/` apply to all code Claude writes or runs. Highlights: no `git pull`, no force pushes, `dataset/` stays untouched, `output.csv` is never hand-edited, and every skill is vetted before install.
- **Planning** (`planning.md`): before writing any plan, run `superpowers:brainstorming` and validate the design with the user.
- **Parallel work** (`parallel-work.md`): independent tasks each get their own git worktree (`superpowers:using-git-worktrees`) and subagent (`superpowers:subagent-driven-development`). Opus orchestrates; subagents run on Sonnet, and on Opus only for exceptionally hard tasks.
- **Usage alert** (`usage-alert.md`): Claude reminds you when plan usage reaches 90% in any window, using data from the status line and hook in setup step 8.
- Commands can be added to the end of any prompt:
  - `/interview-me`: Claude interviews you with a few rounds of questions to confirm details before acting.
  - `/fix-this`: Claude reproduces the issue, finds the root cause, fixes it and verifies the fix.
- Skills are installed project-level only (`npx skills add <owner/repo@skill>`, never `-g`), after passing `.claude/scripts/vet-skill.sh`.
- Keep `README.md` in sync with this file.

### Project skills

| Skill | Source | Use | Vetting (2026-12-13) |
| --- | --- | --- | --- |
| `find-skills` | vercel-labs/skills | Discover skills at inception | SkillSpector SAFE (12/100) |
| `llm-evaluation` | wshobson/agents | Designing the evaluator (LLM-as-judge, metrics, regression checks) | Gen Safe · Socket 0 alerts · Snyk Low · SkillSpector SAFE (0/100) · manual read OK |
| `ab-testing` | coreyhaines31/marketingskills | Reading completed A/B tests and proposing new ones | Gen Safe · Socket 0 alerts · Snyk Medium (external calculator links) · SkillSpector SAFE (0/100) · manual read OK |
| `ads` | coreyhaines31/marketingskills | Paid-ads judgement: budget splits, channel choice, kill/keep calls, CPA diagnosis | **User override (2026-12-13).** Gen Safe · Socket 0 alerts · Snyk Medium (3 issues) · SkillSpector **58/100 DO NOT INSTALL** · manual read OK |

**Security override: `ads`.** SkillSpector flagged three "Memory Manipulation" hits (`references/b2b-paid-playbook.md:69`, `references/meta-decision-system.md:15` and `:107`, all on the phrase "swap rules" for ad creatives) and one "Anti-Refusal" hit (`references/reading-google-ads-data.md:64`, "don't judge performance" on campaigns in learning). The manual read judged these keyword false positives: the skill is prose only, with no scripts, links to official platform docs, and its own prompt-injection and read-only-by-default guidance. The user approved installing it after reviewing the findings. Re-vet it on every `npx skills update`.

Not installed:
- `axiomhq/skills@writing-evals`: no longer exists in that repo.

## Setup (after cloning)

1. **Clone and open at the repo root**
   ```bash
   git clone https://github.com/ojoj1210/hackerrank-orchestrate-1226.git
   cd hackerrank-orchestrate-1226
   git remote add upstream https://github.com/interviewstreet/hackerrank-orchestrate-december26.git   # challenge source
   ```
2. **Prerequisites**: Python 3.12+, Node.js 18+ (for the skills CLI and Cloudflare audit scripts), git, and [uv](https://docs.astral.sh/uv/).
3. **Python environment**
   ```bash
   uv venv --python 3.12 .venv
   source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
   # once code/requirements.txt exists:
   uv pip install -r code/requirements.txt
   ```
4. **Model credentials**: put API keys in a local `.env` (never committed), e.g. `ANTHROPIC_API_KEY=...`.
5. **Restore project skills**: `npx skills install` restores everything in `skills-lock.json` into `.claude/skills/` (skills already committed under `.claude/skills/` need no action).
6. **Install the skill security scanners** (required before adding any new skill):
   ```bash
   # NVIDIA SkillSpector (CLI)
   uv tool install --python 3.13 git+https://github.com/NVIDIA/skillspector.git
   skillspector --version
   # Cloudflare security-audit (kept as a tool, not installed as a skill)
   git clone --depth 1 https://github.com/cloudflare/security-audit-skill.git ~/.claude/tools/security-audit-skill
   ```
   The skills.sh audit (Gen, Socket, Snyk) is built into the `skills` CLI (v1.4.0+) and needs no setup.
7. **Vet and add a skill**
   ```bash
   bash .claude/scripts/vet-skill.sh <owner/repo@skill>   # add --llm for SkillSpector's LLM pass
   npx skills add <owner/repo> --skill <skill> --agent claude-code
   ```
8. **Enable the 90% usage reminder** (optional; claude.ai Pro/Max/Ultra plans only, since API-key users get no `rate_limits` data). Copy the scripts and add this to your user settings, `~/.claude/settings.json`, keeping any hooks you already have:
   ```bash
   mkdir -p ~/.claude/scripts && cp .claude/scripts/usage_*.py ~/.claude/scripts/
   ```
   ```json
   {
     "statusLine": { "type": "command", "command": "python ~/.claude/scripts/usage_statusline.py" },
     "hooks": {
       "UserPromptSubmit": [
         { "hooks": [ { "type": "command", "command": "python ~/.claude/scripts/usage_alert_hook.py", "timeout": 10 } ] }
       ]
     }
   }
   ```
   The status line shows model, context and 5h/7d usage, and adds a `!!` warning at 90%. The hook adds a one-time reminder per window, which `usage-alert.md` tells Claude to pass on.
9. **Start Claude Code** from the repo root and follow the `log.txt` format in `AGENTS.md`.
10. **Run**
   ```bash
   python code/main.py               # writes ./output.csv (flags: --input sample|scored, --no-llm, --workers, --cases, --fresh-log)
   python code/evaluation/main.py --output output.csv --requests dataset/marketing_requests.csv   # writes code/evaluation/evaluation.md and usage_report.md
   python -m pytest code/tests -q         # offline tests
   ```
