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


MEDIA_LABEL = "one-time media pass"


def _is_case_call(c) -> bool:
    """Media descriptions are logged under their media path, not a case id."""
    cid = c.get("case_id")
    return c.get("purpose") != "describe_media" and (cid is None or str(cid).startswith("case_"))


def scope_calls(calls, case_ids):
    """Keep calls for the evaluated requests plus non-case calls (media descriptions keyed by path).

    Returns (kept, dropped_count). Calls logged for other case ids, e.g. sample runs appended
    after a scored run, are dropped so they do not inflate the scored usage.
    """
    if case_ids is None:
        return calls, 0
    ids = set(case_ids)
    kept = [c for c in calls if not _is_case_call(c) or c.get("case_id") is None or c.get("case_id") in ids]
    return kept, len(calls) - len(kept)


def _table(calls):
    agg = defaultdict(lambda: dict(calls=0, cached=0, inp=0, out=0, cr=0, cost=0.0))
    for c in calls:
        model = c.get("model", "unknown")
        a = agg[model if _is_case_call(c) else f"{model} ({MEDIA_LABEL})"]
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


def build_usage_report(calls_path, judge_calls_path, n_requests, calls_label=None, case_ids=None):
    L = ["# Token usage and cost report", "",
         f"Requests in run: {n_requests}", ""]
    calls = read_calls(calls_path)
    L.append("## Agent run")
    if calls is None:
        L += ["", f"Call log not found at `{calls_label or calls_path}`; no agent usage numbers are reported."]
    elif not calls:
        L += ["", "Call log is empty; no model calls were recorded."]
    else:
        calls, dropped = scope_calls(calls, case_ids)
        table, tot = _table(calls)
        if dropped:
            L += ["", f"Counted only calls for the {n_requests} evaluated requests plus the {MEDIA_LABEL}; "
                      f"{dropped} logged calls for other case ids (e.g. sample runs) are excluded."]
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
