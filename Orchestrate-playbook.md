# HackerRank Orchestrate: best solutions, repos, playbook and architecture

Compiled 12 Dec 2026 from the public leaderboards, the official starter repos and public solution repos for the May to October 2026 editions. There was no July or November edition. The December Holiday Edition runs 12 Dec 10:30 PM AEST to 13 Dec 10:30 PM AEST, and the AI interview must be finished by 11:30 PM AEST on 13 Dec.

---

## 1. Scoring (100 points, same weights every edition)

| Artifact | Max | What is judged |
| --- | --- | --- |
| Chat transcript (`log.txt`) | 10 | Your AI coding-tool log, appended automatically by the repo's `AGENTS.md`. Judges look for clear, scoped prompts and for you checking and steering the AI. |
| AI judge interview | 30 | 30-minute voice interview, camera on, opens after you submit. Covers design decisions, rejected alternatives, failure modes, and which parts you wrote versus the AI. |
| Output CSV | 30 | Row-by-row comparison against hidden labels. |
| Code zip | 30 | AI review of `code/`: architecture, separation of concerns, reproducibility, secrets in env vars, runnable README. From October it also required `code/evaluation/evaluation_report.md` and `code/evaluation/usage_report.md`. |

Rules that cost points if missed:

- Start your coding agent from the repo root so it reads `AGENTS.md` and keeps appending to `log.txt`.
- The code judge ignores `.csv`, `.json`, `.log` files, so write metrics in Markdown.
- Do not put `dataset/`, virtualenvs or nested archives in `code.zip` (nested archives get the submission rejected).
- Keep API keys out of the zip, the log and the README.

## 2. Past problems

| Edition | Challenge | Task | Output | Ranked |
| --- | --- | --- | --- | --- |
| Oct 2026 | Ghost Data Still Exists | Audit whether a user's personal data was really deleted; resolve current and past identities; read logs, JSON, SQL dumps, PDFs, screenshots; apply 15 deletion rules at an `audit_at` time | `case_id, deletion_status, steps_json` (518 rows) | 4,090 |
| Sep 2026 | Buy or Wait? | Decide whether a user can afford a purchase; rebuild cash flow, forecast 90 days, choose a payment plan | 8 columns (safe amount, status, method, plan, earliest date, spending changes, explanation), 250 rows | 3,062 |
| Aug 2026 | Message Notification Router | Route WhatsApp messages (text, image posters, voice notes) to notify, digest or mute, personalised per user | `action, message_type, reason, confidence, evidence_message_ids` | 1,983 |
| Jun 2026 | Multi-Modal Evidence Review | Check photos of car, laptop or package damage against the claim, user history and evidence rules | 14 columns incl. claim status, evidence met, issue type, object part, risk flags, supporting image IDs | 1,773 |
| May 2026 | Support Triage Agent | Answer or escalate tickets for HackerRank, Claude and Visa using only a local help corpus | `status, product_area, response, justification, request_type` | 1,349 |

Common shape: fictional company, several linked CSVs plus a media folder, a small labelled sample (20 to 70 rows), a few hundred unlabelled rows, explicit conflict-resolution rules, and planted prompt injections or scams.

## 3. Leaderboard results

Scores shown as total (transcript / interview / output / code).

| Edition | #1 | #2 | #3 | Rank 10 | Rank 100 |
| --- | --- | --- | --- | --- | --- |
| Oct | G Karthik Koundinya 88.6 (8.8/25.8/28.8/25.2) | Marcin Czownicki 88.5 | Aayush Anand 87.6 | 85.8 | 76.8 |
| Sep | Sunny 80.0 (9.5/26.7/18.9/24.9) | Shaurya Gupta 79.6 | Vaivaswat Dubey 77.8 | 75.7 | 67.4 |
| Aug | Mrinal Desai 84.2 (8.9/26.1/23.1/26.1) | Caleb Andersen 83.2 | Rifqi Haikal 83.0 | 80.8 | 71.1 |
| Jun | Sristee Shrivastava 72.5 (6.5/25.2/13.5/27.3) | Hitakshi Arora 70.5 | Swayam Mishra 70.1 | 67.5 | 60.9 |
| May | Saai Syvendra 76.0 (8.2/18.6/22.8/26.4) | Bhavya Khatri 75.7 | Faraaz Khan 74.7 | 72.3 | 61.8 |

Where top-10 finishers beat the median entrant (average over five editions): code review +12.7, AI interview +9.9, output CSV +6.6, chat transcript +5.4. In September and October the median code score fell below 5/30, mostly from missing or broken zips.

Repeat performers: Rifqi Haikal (5th May, 3rd Aug, 10th Oct), Hitakshi Arora (2nd Jun, 8th Aug), Caleb Andersen (5th Jun, 2nd Aug), Marcin Czownicki (10th Jun, 2nd Oct), Sunny (42nd Jun, 15th Aug, 1st Sep).

## 4. Best solutions and repos

### Public solution repos

| Edition | Repo | Rank | Notes |
| --- | --- | --- | --- |
| May | https://github.com/saai-syvendra/hackerrank-orchestrate | #1 (76.0) | Winner. One agent, one tool (search / read / grep). Write-up: https://saai.syvendra.com/myspace/hackerrank-orchestrate |
| Jun | https://github.com/swayyaam/hackerrank-orchestrate (folder `hackerrank-orchestrate-june`) | #3 (70.1) | Vision model describes, code decides. Same repo is also at https://github.com/swayam-mishra/hackerrank-orchestrate |
| Aug | https://github.com/swayyaam/hackerrank-orchestrate (folder `hackerrank-orchestrate-august`) | #37 | 16 ordered rules; model never writes a scored value |
| Sep | https://github.com/swayyaam/hackerrank-orchestrate (folder `hackerrank-orchestrate-september`) | #48 | Deterministic financial solver; 28-entry decision register |
| May (also) | same swayyaam repo (folder `hackerrank-orchestrate-may`) | #60 | Support triage with Claude Haiku 4.5 |
| Oct | https://github.com/tusharjayanti/hackerrank-orchestrate-october26 | #62 (79.0) | Five-layer engine, best-documented October repo |
| Oct | https://github.com/Ragrawal2004/hackerrank-orchestrate-october26 | #127 | Standard-library core, 8 evidence adapters |
| Oct | https://github.com/Dangalcan/ghost-data-audit-agent | #538 (65.4) | Strong code score, weak interview (see section 7) |
| Oct | https://github.com/karthik-0211/hackerrank-orchestrate-october26 | unranked | 100% status accuracy on the 32 public samples, deterministic and offline-safe |

Other October repos found (read for variety, not verified for rank): https://github.com/mfreyeso/hackerrank-orchestrate-october26 (LangGraph), https://github.com/Tabfires/ghost-data-deletion-audit, https://github.com/nikhil-0420/hackerrank-orchestrate-october26, https://github.com/DareDevil317/ghost-data-deletion-audit-agent (#856), https://github.com/codewithdamon/hackerrank-orchestrate-october26 (#2579), https://github.com/Aditya-Ranjan1234/hackerrank-orchestrate-october26 (#411, 69.5).

Other May repos: https://github.com/ajbarea/orchestrate-triage (site: https://ajbarea.github.io/orchestrate-triage/).

Most winners of June to October did not publish code. The swayyaam README's "What went wrong" sections for August and September are the most useful honest post-mortems.

### Core idea of each

- **May winner:** one agent with one read-only tool. Hybrid retrieval (BM25 plus dense vectors fused with Reciprocal Rank Fusion, then a reranker), `read` for full articles, `grep` for exact tokens. Injection filtered before the model is called. Cheap model handles trivial tickets. A citation only counts if the agent opened that file. When in doubt, escalate.
- **June #3:** the vision model only describes what it sees; plain code makes the verdict. Observations are cached so the decision logic re-runs offline. History can add caution but cannot flip a verdict alone.
- **August (winner quote: "let the model describe, let deterministic code decide"):** the model returns structured claims; 16 rules in fixed precedence make the call. Each rule declares which inputs it reads, so injected text cannot reach it.
- **September:** the model only reads amounts off images and turns messages into typed changes to existing transactions, so scam messages with nothing to change drop out. Everything else (forecast, safe amount, plan ranking) is code.
- **October #62:** parsers turn every evidence file into one observation table; a pure-function engine computes state at `audit_at` and diffs it against policy; the LLM is used only for intent, screenshots (read twice with a tiebreak) and a small reviewer on flagged cases; guards check every row.

## 5. Recommended architecture

This is the common pattern across every top finisher, written out as a template.

```
inputs (CSVs, media, docs)
  -> L0 ingest: typed tables, parse once, cache to disk
  -> L1 perception (LLM only where code cannot read):
        images, audio, free text, language, intent
        strict JSON schema out (enums, booleans), never the final answer
        read risky inputs twice and flag disagreement
  -> L2 decision engine (deterministic, pure functions):
        rules in the spec's own order of precedence
        each rule declares the inputs it reads
        safety-critical rules never read raw text
  -> L3 optional reviewer agent on flagged cases only,
        allowed to choose only stricter outcomes
  -> L4 guards on every row:
        schema, allowed values, cited IDs exist,
        regenerate then repair, cross-row checks,
        when in doubt choose the safer answer
  -> output.csv + traces + llm_calls log + run manifest
```

Principles:

1. Load everything into typed tables first. Parse media once and cache the result so the decision logic can be re-run offline with no API calls.
2. Use the LLM only where code cannot read. Make it return a strict schema, never the final answer.
3. Final columns come from deterministic rules, written in the order the spec gives. Record every ambiguity in a decision register (rule, choice, reason).
4. Treat request text, messages and images as untrusted data. Keep it out of the rules that decide safety-critical columns. That handles injection by design and is what the interview judge wants to hear.
5. Add guards on every row.
6. Prefer one well-built agent with few tools over multi-agent systems, unless the problem forces it.
7. Log every model call (model, tokens, cost) from the start so `usage_report.md` is a copy-paste job.

Suggested repo layout:

```
README.md                 one run command, setup, env vars
code/
  main.py                 entry point, writes ../output.csv
  ingest/  perception/  engine/  guards/
  evaluation/
    main.py
    evaluation_report.md  accuracy, 3+ custom cases, failures and fixes
    usage_report.md       models, calls, tokens, cost
  DESIGN.md               architecture and decision register
log.txt                   repo root, from AGENTS.md
output.csv                repo root
```

## 6. Playbook for a 24-hour edition

1. **Hour 0 to 1:** read `problem_statement.md` in full, then every labelled sample row. Write the decision register before any code.
2. **By about hour 4:** a deterministic baseline that writes a valid `output.csv`, plus an eval script scored against the sample rows.
3. **Hours 4 to 18:** add the LLM perception layer, fix the worst-scoring column first, re-score after every change. Do not claim an improvement smaller than two sample rows when the sample is tiny.
4. **Hours 18 to 21:** write 3+ custom test cases, `evaluation_report.md`, `usage_report.md`, and the README.
5. **Hour 21 to 22:** package `code.zip` without the dataset, venvs or nested archives. Validate `output.csv` (exact header, row count, sort order, valid JSON fields).
6. **Submit with time to spare**, because the interview only opens after submission and has its own deadline.

Transcript (10 points): give the AI short, scoped instructions; push back in writing and ask it to justify trade-offs, so the log shows you steering.

Interview (30 points): rehearse aloud before submitting: the architecture in 60 seconds, three alternatives you rejected and why, your two worst failure modes and their fixes, your measured accuracy, and exactly which parts the AI wrote.

## 7. Lessons from the post-mortems

- **October #538 (Dangalcan):** output 26.7 and code 21.6 were close to the winners', but an interview of 11.7/30 and a transcript of 5.4/10 cost roughly 20 points.
- **August #37 (swayyaam):** Output Evaluation was the weakest stage (577th). The model drew the notify/digest boundary in a different place than the labels; moving the boundary in prompts twice did not fix it.
- **September #48 (swayyaam):** output held up on simple cases and failed where the right answer needed a constrained plan with specific spending cuts. The pipeline called all three such sample cases "affordable now".
- **Reproducibility:** one participant measured that `temperature=0.0` still gave different results on 43 of 140 repeated readings. Determinism comes from your deterministic layers, so cache model outputs.
- **Measure what is graded:** build the eval around the sample rows and the exact output schema, not an adjacent metric.

## 8. Official starter repos and leaderboards

Starter repos (full problem statements, datasets, `AGENTS.md`):

- May: https://github.com/interviewstreet/hackerrank-orchestrate-may26
- June: https://github.com/interviewstreet/hackerrank-orchestrate-june26
- August: https://github.com/interviewstreet/hackerrank-orchestrate-august26
- September: https://github.com/interviewstreet/hackerrank-orchestrate-september26
- October: https://github.com/interviewstreet/hackerrank-orchestrate-october26

Leaderboards:

- May: https://www.hackerrank.com/contests/hackerrank-orchestrate-may26/challenges/support-agent/leaderboard
- June: https://www.hackerrank.com/contests/hackerrank-orchestrate-june26/challenges/multi-modal-review/leaderboard
- August: https://www.hackerrank.com/contests/hackerrank-orchestrate-august26/challenges/message-notification-router/leaderboard
- September: https://www.hackerrank.com/contests/hackerrank-orchestrate-september26/challenges/buy-or-wait/leaderboard
- October: https://www.hackerrank.com/contests/hackerrank-orchestrate-october26/challenges/ghost-data-still-exists/leaderboard

Other:

- December event page: https://www.hackerrank.com/hackerrank-orchestrate-december26
- Behind the Scenes of HackerRank Orchestrate: https://www.hackerrank.com/blog/behind-the-scenes-of-hackerrank-orchestrate/
- Leaderboard scraper (public endpoint, 30 rows per page, no login): https://github.com/swayyaam/hackerrank-orchestrate/blob/main/scrape_leaderboard.py. Endpoint pattern: `https://www.hackerrank.com/community/hackathon/leaderboard?contest_id=<id>&challenge_id=<id>&page=<n>`. October ids: contest 399009, challenge 609189.

## 9. Caveats

- Final scores, ranks and repo claims come from the public leaderboards and the authors' own READMEs. Repo contents were read for May (full README), the swayyaam archive and the October repos (READMEs); code was not run or audited.
- Winner write-ups for June to October (other than the repos above) were not found publicly.
- Starter-repo file lists and problem statements were taken from the cloned official repos; the November edition does not exist on HackerRank.
