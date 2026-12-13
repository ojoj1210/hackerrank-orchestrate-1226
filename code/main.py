"""Entry point: python code/main.py [--input scored|sample] [--limit N] [--no-llm] [--workers N]

Writes ./output.csv (scored) or code/runs/sample_output.csv (sample), plus one
trace per case in code/agent_traces/ and the model call log in code/runs/.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from agent.config import AGENT_MODEL, CALL_LOG, DATASET_DIR, REPO_ROOT, RUNS_DIR, TRACE_DIR, has_api_key  # noqa: E402
from agent.data import Dataset, load_requests  # noqa: E402
from agent.output import write_csv  # noqa: E402
from agent.pipeline import failed_case, run_case  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", choices=["scored", "sample"], default="scored")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--cases", default="", help="comma-separated case ids to run")
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--output", default="")
    ap.add_argument("--fresh-log", action="store_true", help="truncate the model call log before the run")
    args = ap.parse_args()

    src = DATASET_DIR / ("marketing_requests.csv" if args.input == "scored" else "sample_marketing_requests.csv")
    out = Path(args.output) if args.output else (REPO_ROOT / "output.csv" if args.input == "scored"
                                                  else RUNS_DIR / "sample_output.csv")
    requests = load_requests(src)
    if args.cases:
        wanted = set(args.cases.split(","))
        requests = [r for r in requests if r["case_id"] in wanted]
    if args.limit:
        requests = requests[: args.limit]

    llm = None
    if not args.no_llm:
        if not has_api_key():
            sys.exit("ANTHROPIC_API_KEY not set (add it to .env) - or run with --no-llm")
        from agent.llm import LLM
        if args.fresh_log and CALL_LOG.exists():
            CALL_LOG.unlink()
        llm = LLM(AGENT_MODEL)

    ds = Dataset.load()
    TRACE_DIR.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    def one(req):
        try:
            row, trace = run_case(ds, req, llm)
        except Exception as e:  # noqa: BLE001 - one bad case must not stop the other 499
            row, trace = failed_case(req, e)
        (TRACE_DIR / f"{req['case_id']}.json").write_text(json.dumps(trace, indent=1, default=str), encoding="utf-8")
        return row, trace

    with ThreadPoolExecutor(max_workers=max(1, args.workers if llm else 1)) as pool:
        results = list(pool.map(one, requests))
    rows = [r for r, _ in results]
    write_csv(rows, out)
    failed = sum(1 for _, t in results if not all(g["passed"] for g in t["guards"]))
    fb = sum(1 for _, t in results if t["llm_fallbacks"])
    errs = sum(1 for _, t in results if t.get("error"))
    print(f"wrote {len(rows)} rows to {out} in {time.time() - t0:.0f}s; guard failures {failed}; "
          f"cases with fallbacks {fb}; case errors {errs}")


if __name__ == "__main__":
    main()
