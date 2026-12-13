"""Run all checks for every request and produce per-case verdicts."""
import json
from pathlib import Path

from . import invariants, judge, sample_score, schema
from .data import Dataset, read_requests


def load_traces(trace_dir):
    out = {}
    p = Path(trace_dir) if trace_dir else None
    if p and p.is_dir():
        for f in p.glob("*.json"):
            try:
                out[f.stem] = json.loads(f.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                pass
    return out


def trace_steps(t):
    if not t:
        return "no trace"
    tools = {}
    for c in t.get("tool_calls", []):
        tools[c.get("tool")] = tools.get(c.get("tool"), 0) + 1
    guards = t.get("guards", [])
    failed = [g.get("name") for g in guards if not g.get("passed")]
    s = "tools[" + ", ".join(f"{k}x{v}" for k, v in tools.items()) + f"]; {len(t.get('pairs', []))} pairs"
    s += f"; guards {len(guards) - len(failed)}/{len(guards)} ok"
    if failed:
        s += f" (failed: {', '.join(failed)})"
    return s


def evaluate(output_path, requests_path, dataset_dir, samples_path=None, trace_dir=None, use_judge=True,
             judge_limit=None, cache_dir=None, judge_log=None, sample_output_path=None):
    requests = read_requests(requests_path)
    req_by_id = {r["case_id"]: r for r in requests}
    ds = Dataset(dataset_dir)
    rows, file_errors = schema.load_output(output_path)
    file_errors += schema.file_check(rows, [r["case_id"] for r in requests])
    row_by_id = {}
    for r in rows:
        row_by_id.setdefault(r["case_id"], r)
    traces = load_traces(trace_dir)
    known = set(req_by_id)

    cases = {}
    parsed_rows = {}
    for cid, req in req_by_id.items():
        v = {"fails": [], "warns": [], "checks": {}, "trace": traces.get(cid)}
        cases[cid] = v
        row = row_by_id.get(cid)
        if row is None:
            v["fails"].append("schema: row missing from output")
            continue
        p, errs = schema.parse_row(row)
        errs += schema.validate_shapes(p)
        v["checks"]["schema"] = not errs
        if errs:
            v["fails"] += [f"schema: {e}" for e in errs[:4]] + ([f"schema: +{len(errs) - 4} more"] if len(errs) > 4 else [])
            continue
        parsed_rows[cid] = p
        issues = invariants.check_row(ds, req, p, known)
        bad = {i.check for i in issues if i.severity == "FAIL"} | {i.check for i in issues if i.severity == "WARN"}
        for c in invariants.ALL_CHECKS:
            v["checks"][c] = c not in bad
        for i in issues:
            (v["fails"] if i.severity == "FAIL" else v["warns"]).append(f"{i.check}: {i.detail}")
        t = v["trace"]
        if not t:
            v["warns"].append("no trace")
        else:
            if t.get("llm_fallbacks"):
                v["warns"].append(f"LLM fallback recorded ({len(t['llm_fallbacks'])})")
            if not p["allocations_json"] and any(x.get("fundable") for x in t.get("pairs", [])):
                v["warns"].append("no allocation although trace lists fundable pairs")

    judge_info = {"model": None, "n": 0, "errors": 0}
    if use_judge and judge.judge_available():
        items = [(cid, judge.build_prompt(req_by_id[cid], cases[cid]["trace"], row_by_id[cid]))
                 for cid in cases if cid in parsed_rows]
        res = judge.run_judge(items, cache_dir, judge_log, limit=judge_limit)
        judge_info["model"] = judge.MODEL
        for cid, r in res.items():
            if "error" in r:
                judge_info["errors"] += 1
                cases[cid]["warns"].append(f"judge error: {r['error']}")
                continue
            judge_info["n"] += 1
            cases[cid]["judge"] = r
            weak = [k for k in ("evidence", "reasoning", "decision") if r[k] != "pass"]
            if weak:
                cases[cid]["warns"].append("judge " + "/".join(f"{k}={r[k]}" for k in weak) + f": {r['notes']}")

    sample = None
    if samples_path:
        srows, _ = schema.load_output(samples_path)
        graded = parsed_rows
        if sample_output_path:
            # The worked samples have their own case ids, so a separate sample run is scored here.
            prows, _ = schema.load_output(sample_output_path)
            graded = {}
            for pr in prows:
                got, errs = schema.parse_row(pr)
                if not errs:
                    graded[pr["case_id"]] = got
        per_case = {}
        for sr in srows:
            cid = sr["case_id"]
            if cid in graded:
                exp, errs = schema.parse_row(sr)
                if not errs:
                    per_case[cid] = sample_score.score_case(graded[cid], exp)
        sample = {"per_case": per_case, "aggregate": sample_score.aggregate(per_case)}

    for cid, v in cases.items():
        v["verdict"] = "FAIL" if v["fails"] else ("WARN" if v["warns"] else "PASS")
    return {"requests": requests, "cases": cases, "file_errors": file_errors, "sample": sample,
            "judge": judge_info}
