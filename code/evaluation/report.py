"""Markdown rendering for evaluation.md."""
from collections import Counter
from datetime import date

from . import invariants
from .pipeline import trace_steps


def _pct(x):
    return "n/a" if x is None else f"{x * 100:.1f}%"


def build_report(res, meta):
    cases = res["cases"]
    counts = Counter(v["verdict"] for v in cases.values())
    n = len(cases)
    L = ["# Evaluation report", "", "## Run metadata", "",
         f"- Date: {date.today().isoformat()}",
         f"- Output file: `{meta['output']}`",
         f"- Requests file: `{meta['requests']}` ({n} cases)",
         f"- Agent traces: `{meta['traces']}` ({sum(1 for v in cases.values() if v['trace'])} found)",
         f"- Sample scoring: {('`' + (meta.get('sample_output') or meta['output']) + '` against `' + meta['samples'] + '`') if meta.get('samples') else 'not run'}",
         f"- LLM judge: {res['judge']['model'] + f' ({res['judge']['n']} cases judged, {res['judge']['errors']} errors)' if res['judge']['model'] else 'judge skipped'}"]
    if meta.get("note"):
        L.append(f"- Note: {meta['note']}")
    L += ["", "## Summary", "", "| Verdict | Cases |", "| --- | ---: |"]
    for k in ("PASS", "WARN", "FAIL"):
        L.append(f"| {k} | {counts.get(k, 0)} |")
    if res["file_errors"]:
        L += ["", "File-level errors:", ""] + [f"- {e}" for e in res["file_errors"]]
    L += ["", "### Per-check pass rates", "", "| Check | Passed | Evaluated | Rate |", "| --- | ---: | ---: | ---: |"]
    for c in ["schema"] + invariants.ALL_CHECKS:
        vals = [v["checks"][c] for v in cases.values() if c in v["checks"]]
        L.append(f"| {c} | {sum(vals)} | {len(vals)} | {_pct(sum(vals) / len(vals)) if vals else 'n/a'} |")
    if res["judge"]["model"]:
        L += ["", "### Judge grades", "", "| Dimension | pass | weak | fail |", "| --- | ---: | ---: | ---: |"]
        for d in ("evidence", "reasoning", "decision"):
            cnt = Counter(v["judge"][d] for v in cases.values() if "judge" in v)
            L.append(f"| {d} | {cnt['pass']} | {cnt['weak']} | {cnt['fail']} |")
    if res["sample"]:
        s = res["sample"]
        L += ["", f"### Sample scoring ({len(s['per_case'])} cases)", "", "| Column | Accuracy |", "| --- | ---: |"]
        for k, v in s["aggregate"].items():
            L.append(f"| {k} | {_pct(v)} |")
        L += ["", "Per-case sample breakdown (cases below 100% on any column):", ""]
        any_bad = False
        for cid, sc in sorted(s["per_case"].items()):
            bad = {k: round(v, 2) for k, v in sc.items() if v is not None and v < 1}
            if bad:
                any_bad = True
                L.append(f"- {cid}: " + ", ".join(f"{k}={v}" for k, v in bad.items()))
        if not any_bad:
            L.append("- none; every case scored 100% on every column")
    cat = Counter()
    for v in cases.values():
        for r in v["fails"] + v["warns"]:
            cat[r.split(":")[0].split(" ")[0] if not r.startswith("judge") else "judge"] += 1
    L += ["", "## Top failure categories", ""]
    if cat:
        L += [f"- {k}: {c}" for k, c in cat.most_common(10)]
    else:
        L.append("- none")
    L += ["", "## Verdicts", ""]
    for cid in (r["case_id"] for r in res["requests"]):
        v = cases[cid]
        reasons = "; ".join(v["fails"] + v["warns"]) or "all checks passed"
        L.append(f"- **{cid}** {v['verdict']} - {reasons}; steps: {trace_steps(v['trace'])}")
    return "\n".join(L) + "\n"
