"""Schema gate: header, row coverage, JSON cell shapes, encoding."""
import csv
import io
import json
import math

HEADER = ["case_id", "allocations_json", "unallocated_budget_usd", "decision_metrics_json",
          "creative_recommendations_json", "comparisons_json", "evidence_refs_json", "rationale"]
JSON_COLS = HEADER[1:2] + HEADER[3:7]
STATUSES = {"confirmed", "pending", "unavailable", "partial_window", "projected"}


def load_output(path):
    """Return (rows, file_errors). rows: list of dicts of raw strings."""
    errors = []
    raw = open(path, "rb").read()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        return [], [f"file is not valid UTF-8: {e}"]
    if text.startswith("﻿"):
        errors.append("file starts with a UTF-8 BOM")
        text = text[1:]
    if "\r\n" in text:
        errors.append("file uses CRLF line endings (LF required)")
    reader = csv.reader(io.StringIO(text, newline=""))
    try:
        header = next(reader)
    except StopIteration:
        return [], errors + ["file is empty"]
    if header != HEADER:
        errors.append(f"header mismatch: got {header}")
        return [], errors
    rows = []
    for i, rec in enumerate(reader, start=2):
        if not rec:
            continue
        if len(rec) != len(HEADER):
            errors.append(f"line {i}: expected {len(HEADER)} fields, got {len(rec)}")
            continue
        rows.append(dict(zip(HEADER, rec)))
    return rows, errors


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _scope_ok(o):
    return isinstance(o.get("scope"), dict) and isinstance(o["scope"].get("scope_id"), str)


def _strlist(v):
    return isinstance(v, list) and all(isinstance(x, str) for x in v)


def parse_row(row):
    """Parse JSON cells. Returns (parsed dict, errors list)."""
    errs, parsed = [], {}
    for col in JSON_COLS:
        cell = row[col]
        try:
            val = json.loads(cell)
        except json.JSONDecodeError as e:
            errs.append(f"{col}: invalid JSON ({e.msg})")
            parsed[col] = []
            continue
        if not isinstance(val, list) or not all(isinstance(x, dict) for x in val):
            errs.append(f"{col}: not a list of objects")
            parsed[col] = []
            continue
        if "\n" in cell:
            errs.append(f"{col}: not single-line")
        parsed[col] = val
    try:
        u = float(row["unallocated_budget_usd"])
        if not math.isfinite(u):
            raise ValueError
        parsed["unallocated"] = u
    except ValueError:
        errs.append("unallocated_budget_usd: not a number")
        parsed["unallocated"] = None
    return parsed, errs


def validate_shapes(p):
    errs = []
    for i, a in enumerate(p["allocations_json"]):
        if not isinstance(a.get("ad_variant_id"), str) or not _scope_ok(a) or not _num(a.get("allocation_usd")):
            errs.append(f"allocations[{i}]: needs ad_variant_id, scope.scope_id, numeric allocation_usd")
        elif a["allocation_usd"] < 0:
            errs.append(f"allocations[{i}]: negative allocation")
    for i, m in enumerate(p["decision_metrics_json"]):
        if not isinstance(m.get("ad_variant_id"), str) or not _scope_ok(m):
            errs.append(f"decision_metrics[{i}]: needs ad_variant_id and scope.scope_id")
        for k in ("primary", "secondary"):
            o = m.get(k)
            if not isinstance(o, dict):
                errs.append(f"decision_metrics[{i}].{k}: missing")
                continue
            for f in ("name", "unit"):
                if not isinstance(o.get(f), str):
                    errs.append(f"decision_metrics[{i}].{k}.{f}: missing")
            if "value" not in o or not (o["value"] is None or _num(o["value"])):
                errs.append(f"decision_metrics[{i}].{k}.value: must be number or null")
            if o.get("status") not in STATUSES:
                errs.append(f"decision_metrics[{i}].{k}.status: invalid {o.get('status')!r}")
        s = m.get("secondary")
        if isinstance(s, dict):
            if s.get("operator") not in ("<=", ">=", "<", ">"):
                errs.append(f"decision_metrics[{i}].secondary.operator: invalid")
            if not _num(s.get("limit")):
                errs.append(f"decision_metrics[{i}].secondary.limit: missing")
            if s.get("meets_limit") not in (True, False, None) or "meets_limit" not in s:
                errs.append(f"decision_metrics[{i}].secondary.meets_limit: must be true/false/null")
    for i, c in enumerate(p["creative_recommendations_json"]):
        if "ad_variant_id" not in c or not (c["ad_variant_id"] is None or isinstance(c["ad_variant_id"], str)):
            errs.append(f"creative[{i}]: ad_variant_id must be string or null")
        for f in ("element", "proposed_change"):
            if not isinstance(c.get(f), str):
                errs.append(f"creative[{i}].{f}: missing")
    for i, c in enumerate(p["comparisons_json"]):
        st = c.get("status")
        if st not in ("analyzed", "proposed"):
            errs.append(f"comparisons[{i}]: invalid status {st!r}")
            continue
        for f in ("arms", "varied", "held_fixed"):
            if not _strlist(c.get(f)):
                errs.append(f"comparisons[{i}].{f}: must be list of strings")
        if st == "proposed":
            if c.get("comparison_id") is not None:
                errs.append(f"comparisons[{i}]: proposed needs comparison_id null")
            if not isinstance(c.get("decision_rule"), str) or not c["decision_rule"]:
                errs.append(f"comparisons[{i}]: proposed needs decision_rule")
        else:
            if not isinstance(c.get("comparison_id"), str):
                errs.append(f"comparisons[{i}]: analyzed needs comparison_id")
            if not isinstance(c.get("finding"), str):
                errs.append(f"comparisons[{i}]: analyzed needs finding")
        for f in ("fits_budget", "fits_deadline"):
            if f in c and c[f] is not None and not isinstance(c[f], bool):
                errs.append(f"comparisons[{i}].{f}: must be boolean")
    for i, e in enumerate(p["evidence_refs_json"]):
        if not isinstance(e.get("source_id"), str) or not isinstance(e.get("detail"), str):
            errs.append(f"evidence_refs[{i}]: needs source_id and detail")
    return errs


def file_check(rows, request_ids):
    """Coverage errors: missing, extra and duplicate case ids."""
    ids = [r["case_id"] for r in rows]
    errs = []
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        errs.append(f"duplicate case_ids: {dupes[:10]}")
    missing = [i for i in request_ids if i not in set(ids)]
    extra = [i for i in set(ids) if i not in set(request_ids)]
    if missing:
        errs.append(f"{len(missing)} request case_ids missing from output (e.g. {missing[:5]})")
    if extra:
        errs.append(f"{len(extra)} unexpected case_ids in output (e.g. {sorted(extra)[:5]})")
    return errs
