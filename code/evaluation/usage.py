"""usage_report.md from the agent call log and the judge call log."""
import json
from collections import defaultdict
from pathlib import Path


def read_calls(path):
    p = Path(path)
    if not p.exists():
        return None
    calls = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                calls.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return calls


def _table(calls):
    agg = defaultdict(lambda: dict(calls=0, cached=0, inp=0, out=0, cr=0, cost=0.0))
    for c in calls:
        a = agg[c.get("model", "unknown")]
        a["calls"] += 1
        a["cached"] += 1 if c.get("cached") else 0
        a["inp"] += c.get("input_tokens") or 0
        a["out"] += c.get("output_tokens") or 0
        a["cr"] += c.get("cache_read_tokens") or 0
        a["cost"] += c.get("cost_usd") or 0.0
    lines = ["| Provider | Model | Calls | Cached calls | Input tokens | Output tokens | Cache-read tokens | Total tokens | Cost USD |",
             "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    tot = dict(calls=0, cached=0, inp=0, out=0, cr=0, cost=0.0)
    for m, a in sorted(agg.items()):
        lines.append(f"| Anthropic | {m} | {a['calls']} | {a['cached']} | {a['inp']:,} | {a['out']:,} | {a['cr']:,} | "
                     f"{a['inp'] + a['out'] + a['cr']:,} | {a['cost']:.4f} |")
        for k in tot:
            tot[k] += a[k]
    lines.append(f"| **Total** | | {tot['calls']} | {tot['cached']} | {tot['inp']:,} | {tot['out']:,} | {tot['cr']:,} | "
                 f"{tot['inp'] + tot['out'] + tot['cr']:,} | {tot['cost']:.4f} |")
    return lines, tot


def build_usage_report(calls_path, judge_calls_path, n_requests, calls_label=None):
    L = ["# Token usage and cost report", "",
         f"Requests in run: {n_requests}", ""]
    calls = read_calls(calls_path)
    L.append("## Agent run")
    if calls is None:
        L += ["", f"Call log not found at `{calls_label or calls_path}`; no agent usage numbers are reported."]
    elif not calls:
        L += ["", "Call log is empty; no model calls were recorded."]
    else:
        table, tot = _table(calls)
        total_tokens = tot["inp"] + tot["out"] + tot["cr"]
        L += ["", *table, "",
              f"- Total model calls: {tot['calls']} ({tot['cached']} served from cache)",
              f"- Total tokens: {total_tokens:,} (input {tot['inp']:,}, output {tot['out']:,}, cache-read {tot['cr']:,})",
              f"- Total estimated cost: ${tot['cost']:.4f}"]
        if n_requests:
            L += [f"- Average tokens per request: {total_tokens / n_requests:,.0f}",
                  f"- Estimated cost per request: ${tot['cost'] / n_requests:.5f}"]
    L += ["", "## Evaluator judge calls"]
    jc = read_calls(judge_calls_path)
    if not jc:
        L += ["", "No judge calls recorded (judge skipped, fully cached, or log missing)."]
    else:
        table, tot = _table(jc)
        L += ["", *table, "", f"Judge cost is separate from the agent run and is not included above."]
    return "\n".join(L) + "\n"
