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


def dedupe_media(calls):
    """The media pass runs once per creative: keep one row per media path (a fresh row if any)."""
    out, media = [], {}
    for c in calls:
        if _is_case_call(c):
            out.append(c)
            continue
        key = (c.get("purpose"), c.get("case_id"))
        prev = media.get(key)
        if prev is None or (prev.get("cached") and not c.get("cached")):
            media[key] = c
    return out + list(media.values())


def _orig(c) -> float:
    return float(c.get("original_cost_usd") or 0.0) if c.get("cached") else float(c.get("cost_usd") or 0.0)


def _table(calls):
    agg = defaultdict(lambda: dict(calls=0, cached=0, inp=0, out=0, cr=0, cost=0.0, orig=0.0))
    for c in calls:
        model = c.get("model", "unknown")
        a = agg[model if _is_case_call(c) else f"{model} ({MEDIA_LABEL})"]
        a["calls"] += 1
        a["cached"] += 1 if c.get("cached") else 0
        a["inp"] += c.get("input_tokens") or 0
        a["out"] += c.get("output_tokens") or 0
        a["cr"] += c.get("cache_read_tokens") or 0
        a["cost"] += c.get("cost_usd") or 0.0
        a["orig"] += _orig(c) if c.get("cached") else 0.0
    lines = ["| Provider | Model | Calls | Fresh API calls | Cache-replayed calls | Input tokens (fresh) | "
             "Output tokens (fresh) | Cache-read tokens (fresh) | Cost of fresh calls USD | "
             "Original cost of replayed calls USD |",
             "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
    tot = dict(calls=0, cached=0, inp=0, out=0, cr=0, cost=0.0, orig=0.0)
    for m, a in sorted(agg.items()):
        lines.append(f"| Anthropic | {m} | {a['calls']} | {a['calls'] - a['cached']} | {a['cached']} | {a['inp']:,} | "
                     f"{a['out']:,} | {a['cr']:,} | {a['cost']:.4f} | {a['orig']:.4f} |")
        for k in tot:
            tot[k] += a[k]
    lines.append(f"| **Total** | | {tot['calls']} | {tot['calls'] - tot['cached']} | {tot['cached']} | {tot['inp']:,} | "
                 f"{tot['out']:,} | {tot['cr']:,} | {tot['cost']:.4f} | {tot['orig']:.4f} |")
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
        calls = dedupe_media(calls)
        table, tot = _table(calls)
        if dropped:
            L += ["", f"Counted only calls for the {n_requests} evaluated requests plus the {MEDIA_LABEL}; "
                      f"{dropped} logged calls for other case ids (e.g. sample runs) are excluded."]
        media = [c for c in calls if not _is_case_call(c)]
        total_tokens = tot["inp"] + tot["out"] + tot["cr"]
        fresh = tot["calls"] - tot["cached"]
        L += ["", "Fresh calls went to the API in this run and are billed at the cost shown. Cache-replayed calls "
                  "were served from the on-disk response cache (no API call, $0 in this run); their original cost "
                  "is what the call cost when it was first made. Token counts cover fresh calls only.",
              "", *table, "",
              f"- Total model calls: {tot['calls']} ({fresh} fresh API calls, {tot['cached']} replayed from cache)",
              f"- Fresh-call tokens: {total_tokens:,} (input {tot['inp']:,}, output {tot['out']:,}, "
              f"cache-read {tot['cr']:,})",
              f"- Cost of fresh calls in this run: ${tot['cost']:.4f}",
              f"- Original cost of cache-replayed calls: ${tot['orig']:.4f}",
              f"- Total estimated cost: ${tot['cost'] + tot['orig']:.4f} (fresh plus original cost of replayed calls, "
              "i.e. the cost of this run on a cold cache)"]
        if media:
            m_fresh = sum(1 for c in media if not c.get("cached"))
            m_cost = sum(_orig(c) for c in media)
            L += [f"- {MEDIA_LABEL.capitalize()}: {len(media)} creatives described once each "
                  f"({m_fresh} fresh, {len(media) - m_fresh} from the media cache), original cost ${m_cost:.4f}"]
        if n_requests:
            L += [f"- Average fresh-call tokens per request: {total_tokens / n_requests:,.0f}",
                  f"- Estimated cost per request (cold cache): ${(tot['cost'] + tot['orig']) / n_requests:.5f}"]
    L += ["", "## Evaluator judge calls"]
    jc = read_calls(judge_calls_path)
    if not jc:
        L += ["", "No judge calls recorded (judge skipped, fully cached, or log missing)."]
    else:
        table, tot = _table(jc)
        L += ["", *table, "", f"Judge cost is separate from the agent run and is not included above."]
    return "\n".join(L) + "\n"
