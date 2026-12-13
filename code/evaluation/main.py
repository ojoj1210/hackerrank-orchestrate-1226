"""Evaluator CLI. Run: python code/evaluation/main.py --output output.csv --requests dataset/marketing_requests.csv"""
import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "code"))

from evaluation import pipeline, report, usage  # noqa: E402


def _p(s):
    p = Path(s)
    return p if p.is_absolute() else REPO / p


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", default="output.csv")
    ap.add_argument("--requests", default="dataset/marketing_requests.csv")
    ap.add_argument("--samples", default=None, help="worked sample plans to score against")
    ap.add_argument("--sample-output", default=None, help="agent run on the sample requests (scored against --samples)")
    ap.add_argument("--traces", default="code/agent_traces")
    ap.add_argument("--calls", default="code/runs/llm_calls.jsonl")
    ap.add_argument("--judge-calls", default="code/runs/judge_calls.jsonl")
    ap.add_argument("--dataset", default="dataset")
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--judge-limit", type=int, default=None)
    ap.add_argument("--out-dir", default="code/evaluation")
    ap.add_argument("--note", default=None, help="free-text note written into evaluation.md")
    a = ap.parse_args(argv)

    use_judge = not a.no_judge
    if use_judge:
        try:
            from dotenv import load_dotenv
            load_dotenv(REPO / ".env")
        except ImportError:
            pass

    res = pipeline.evaluate(_p(a.output), _p(a.requests), _p(a.dataset), _p(a.samples) if a.samples else None,
                            _p(a.traces), use_judge, a.judge_limit,
                            cache_dir=Path(__file__).parent / ".judge_cache", judge_log=_p(a.judge_calls),
                            sample_output_path=_p(a.sample_output) if a.sample_output else None)
    out = _p(a.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    meta = {"output": a.output, "requests": a.requests, "traces": a.traces, "samples": a.samples, "sample_output": a.sample_output, "note": a.note}
    (out / "evaluation.md").write_text(report.build_report(res, meta), encoding="utf-8", newline="\n")
    (out / "usage_report.md").write_text(
        usage.build_usage_report(_p(a.calls), _p(a.judge_calls), len(res["requests"]), a.calls,
                                 case_ids=[r["case_id"] for r in res["requests"]]), encoding="utf-8", newline="\n")

    from collections import Counter
    c = Counter(v["verdict"] for v in res["cases"].values())
    print(f"PASS={c['PASS']} WARN={c['WARN']} FAIL={c['FAIL']}")
    if res["sample"]:
        for k, v in res["sample"]["aggregate"].items():
            print(f"  {k}: {'n/a' if v is None else f'{v * 100:.1f}%'}")
    print(f"wrote {out / 'evaluation.md'} and {out / 'usage_report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
