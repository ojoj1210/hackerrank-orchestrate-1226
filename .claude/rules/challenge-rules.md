# Challenge rules (HackerRank Orchestrate, December 2026)

- Never modify anything under `dataset/`. It is the read-only kickoff input.
- Never hardcode test labels, case IDs, expected answers, or file-specific outputs. The agent must derive every plan from the data at run time. `dataset/sample_output.csv` is for developing and checking logic only.
- The solution must be model-driven (LLM/VLM tools, structured prompting, evaluation). Pure regex or deterministic rule engines score lower; deterministic code is for retrieval, arithmetic and verification.
- Use only evidence dated on or before each request's `as_of`. Respect eligible markets, audiences, placements, budgets, ad limits and the secondary-metric limit.
- `output.csv` at the repo root is only ever produced by running the solution. Never edit, patch or post-process it by hand; fix the code and rerun.
- Keep API keys and `.env` files out of code, logs, traces and submission archives.
- Append one entry per user turn to `log.txt` in the format in `AGENTS.md`. Never rewrite earlier entries.
- Keep `log.txt`, staged traces, `code.zip`, `output.csv`, `chat_transcript.zip` and `submission-stage/` out of version control.
