"""Run one request end to end: tools -> perception -> engine -> writer -> guards."""
from __future__ import annotations

from .allocate import Constraints, allocate, allocate_block, current_shared_caps, latest_limits, ungoverned_pairs
from .data import Dataset, Toolbox, Trace
from .experiments import analyze_ab, test_feasibility
from .guards import check_row
from .metrics import apply_value_basis, compute_pairs, num, resolve_value
from . import perception, references, writer
from .llm import errdetail


def _evidence(req, pairs, alloc, limits_used, ab, segments_cited, ads_cited, scopes_used, details,
              reference_verdicts=()) -> list[dict]:
    refs: list[dict] = []
    seen = set()

    def add(sid, detail, force=False):
        if sid and sid not in seen:
            seen.add(sid)
            refs.append({"source_id": sid, "detail": detail if force else (details.get(sid) or detail)})

    add(req["case_id"], f"Budget ${num(float(req['budget_usd']))}, objective {req['objective']}, "
                        f"{req['secondary_metric']} {req['secondary_operator']} {req['secondary_limit_pct']}%")
    by_scope: dict[str, list] = {}
    for p in pairs:
        by_scope.setdefault(p.scope_id, []).append(p)
    for sid in scopes_used:
        add(sid, "Eligible scope considered for this plan")
        for p in by_scope.get(sid, []):
            for rid in p.outcome_report_ids:
                add(rid, f"{p.ad_id} qualifying outcomes in {sid}: {p.outcomes}")
            for rid in p.secondary_report_ids:
                s = p.secondary
                add(rid, f"{p.ad_id} {s['name']} in {sid}: " +
                    (f"{p.sec_num} of {p.sec_den}" if s["status"] == "confirmed" else s["status"]))
    for lid, text in limits_used.items():
        add(lid, text)
    for c in ab:
        add(c["comparison_id"], "Completed comparison used for this plan")
    for sid in segments_cited:
        add(sid, "Video segment engagement cited")
    for aid in ads_cited:
        add(aid, "Creative copy inspected")
    for v in reference_verdicts:
        if not v.get("delivery_date") or v["delivery_date"] > req["as_of"]:
            continue
        add(v["delivery_id"], references.detail(v), force=True)
        for rid in v["report_ids"]:
            add(rid, f"Report for named reference {v['delivery_id']} ({'used' if v['usable'] else 'context only'})")
    pmap = {(p.ad_id, p.scope_id): p for p in pairs}
    for a in alloc:
        p = pmap.get((a["ad_variant_id"], a["scope"]["scope_id"]))
        if p:
            for d in p.delivery_ids:
                add(d, f"{p.ad_id} delivery in {p.scope_id}: ${num(p.spend)} spend")
    return refs


def _pair_value_basis(req, ad_id, scope_id, limits, terms, spec) -> dict:
    lim = limits.get((scope_id, ad_id))
    lt = {**terms.get(lim["limit_id"], {}), "limit_id": lim["limit_id"]} if lim else None
    return resolve_value(req, ad_id, lt, spec.get("value_terms") or [])


def _arm_value_basis(req, ad_ids, scope_ids, limits, terms, spec) -> dict:
    """An arm uses its ads' value basis when every (ad, scope) in it resolves to the same usable value."""
    bases = [_pair_value_basis(req, a, s, limits, terms, spec) for a in ad_ids for s in scope_ids] or \
            [resolve_value(req, "", None, spec.get("value_terms") or [])]
    usable = [b for b in bases if b.get("usable")]
    keys = {(b["value_per_outcome_usd"], b["incentive_per_outcome_usd"]) for b in usable}
    if len(usable) == len(bases) and len(keys) == 1:
        return usable[0]
    if not usable:
        return bases[0]
    return {"value_per_outcome_usd": None, "source": None, "usable": False,
            "reason": "arm pools ads or scopes with different per-outcome values"}


def _decision_metrics(pairs, projections) -> list[dict]:
    proj = {(p["ad_variant_id"], p["scope_id"]): p for p in projections}
    out = []
    for p in pairs:
        m = p.as_decision_metric()
        pr = proj.get((p.ad_id, p.scope_id))
        if pr:
            m["projection"] = {"status": "projected", "block_price_usd": pr["block_price_usd"],
                               "projected_outcomes": pr["projected_outcomes"]}
            if pr["projected_net_value"] is not None:
                m["projection"]["projected_net_value_usd"] = pr["projected_net_value"]
                m["projection"]["contribution_per_outcome_usd"] = pr["contribution_per_outcome_usd"]
        out.append(m)
    return out


def run_case(ds: Dataset, req: dict, llm=None) -> tuple[dict, dict]:
    trace = Trace(req["case_id"])
    tb = Toolbox(ds, req, trace)
    fallbacks: list[str] = []
    brief = tb.brief()

    spec = perception.parse_request(llm, req, brief, fallbacks)
    pairs, rec = compute_pairs(tb)
    eligible = rec["eligible"]
    ref_verdicts = references.open_references(tb, req, spec, eligible,
                                              {d["delivery_id"] for d in rec["deliveries"]})
    elig_ids = [s["scope_id"] for s in eligible]
    visible_limits = tb.ad_limits(elig_ids)
    terms = perception.interpret_limits(llm, req, visible_limits, fallbacks)
    limits = latest_limits(visible_limits, req["as_of"], terms)
    if req["objective"] == "net_value":
        for p in pairs:
            apply_value_basis(p, _pair_value_basis(req, p.ad_id, p.scope_id, limits, terms, spec))

    constraints = Constraints(min_outcomes=spec.get("min_outcomes"),
                              ungoverned=ungoverned_pairs(visible_limits, req["as_of"], limits))
    spec["creative_requirement"] = perception.requirement_grounded(spec.get("creative_requirement"), req["question"])
    creative_checks = perception.check_creative_conditions(llm, tb, limits, pairs, fallbacks, terms,
                                                           spec["creative_requirement"])
    for (ad, sid), chk in creative_checks.items():
        if chk.get("satisfied") is False:
            constraints.creative_blocked[(ad, sid)] = f"creative condition not met: {chk.get('evidence', '')}"[:200]

    projections: list[dict] = []
    shared = current_shared_caps(spec.get("shared_caps") or [], req["as_of"])
    if spec.get("booking_mode") == "one_full_block":
        alloc, unallocated, reasons, projections = allocate_block(pairs, eligible, limits, terms,
                                                                  float(req["budget_usd"]), req, constraints)
    else:
        alloc, unallocated, reasons = allocate(pairs, eligible, limits, float(req["budget_usd"]),
                                               req["objective"], constraints, shared)
    fundable = {k for k, r in reasons.items() if not r or r == ["budget exhausted"] or r == ["no room left in scope"]}

    all_scope_dids = [d["delivery_id"] for d in tb.deliveries([s["scope_id"] for s in rec["scopes"]])]
    ab = analyze_ab(tb, all_scope_dids, lambda ads, sids: _arm_value_basis(req, ads, sids, limits, terms, spec))

    video_ads = {p.ad_id for p in pairs if (ds.ads.get(p.ad_id, {}).get("media_path") or "").endswith(".mp4")}
    seg_dids = [d for p in pairs if p.ad_id in video_ads for d in p.delivery_ids]
    segments = tb.segments(seg_dids) if seg_dids else []

    tests = []
    test_terms = [t for t in terms.values() if t.get("test_cost_per_arm_usd") is not None and t["status"] != "superseded"]
    for t in spec.get("proposed_tests") or []:
        t = dict(t)
        if t.get("cost_per_arm_usd") is None and test_terms:
            tt = test_terms[-1]
            t["cost_per_arm_usd"] = tt["test_cost_per_arm_usd"]
            t["one_time_fees_usd"] = t.get("one_time_fees_usd") or tt.get("test_one_time_fee_usd")
            t["start_date"] = t.get("start_date") or tt.get("test_start_date")
            if tt.get("test_result_days") and not (t.get("delivery_days") or t.get("reporting_days")):
                t["delivery_days"] = tt["test_result_days"]
            t["priced_from"] = tt["limit_id"]
        tests.append({**t, "feasibility": test_feasibility(t, unallocated, req["as_of"])})

    limits_used = {}
    for (sid, ad), lim in limits.items():
        if sid in elig_ids:
            limits_used[lim["limit_id"]] = f"{ad} in {sid}: max ${num(lim['max_spend_usd'])}. {lim.get('reason') or ''}"[:220]

    facts = {
        "request": {k: req[k] for k in req if k != "question"}, "question": req["question"],
        "spec": spec, "brief": brief[:2500],
        "pairs": [{**p.as_decision_metric(), **({"value_basis": p.value_basis} if p.value_basis else {}),
                   "fundable": not reasons[(p.ad_id, p.scope_id)],
                   "blocked_by": reasons[(p.ad_id, p.scope_id)], "funnel": p.funnel,
                   "secondary_counts": [p.sec_num, p.sec_den]} for p in pairs],
        "scopes": [{k: s[k] for k in ("scope_id", "region", "country", "audience", "platform", "channel",
                                       "os", "language", "age_band", "eligible", "max_spend_usd")}
                   for s in rec["scopes"]],
        "ad_limits": [{**{k: lim[k] for k in ("limit_id", "scope_id", "ad_id", "max_spend_usd", "remaining_capacity",
                                                 "effective_on", "reason")},
                       "creative_check": creative_checks.get((lim["ad_id"], lim["scope_id"]))}
                      for lim in limits.values()],
        "limit_terms": terms, "shared_caps_applied": shared, "block_projections": projections,
        **({"reference_deliveries": ref_verdicts} if ref_verdicts else {}),
        **({"request_creative_requirement": spec["creative_requirement"],
            "request_creative_checks": [{"ad_id": a, "scope_id": s, "meets_requirement": c.get("satisfied"),
                                         "evidence": c.get("evidence")}
                                        for (a, s), c in creative_checks.items() if c.get("source") == "request"]}
           if any(c.get("source") == "request" for c in creative_checks.values()) else {}),
        "allocations": alloc, "unallocated_usd": unallocated,
        "completed_comparisons": ab, "proposed_tests": tests,
        "ads": {a: {k: ds.ads[a].get(k) for k in ("ad_copy", "cta", "media_path", "ad_source", "brand")}
                for a in sorted({p.ad_id for p in pairs}) if a in ds.ads},
        "video_segments": segments,
        "media_notes": perception.media_notes_for(llm, ds, {p.ad_id for p in pairs}, fallbacks),
    }
    text = writer.write_plan_text(llm, facts, fallbacks)

    comparisons = []
    for c in ab:
        comparisons.append({"status": "analyzed", "comparison_id": c["comparison_id"],
                            "arms": [a["arm_id"] for a in c["arms"]],
                            **text["analyzed"].get(c["comparison_id"], {}),
                            "arm_results": [{"arm_id": a["arm_id"], "ad_ids": a["ad_ids"],
                                             "delivery_ids": a["delivery_ids"], "spend_usd": a["spend_usd"],
                                             "qualifying_outcomes": a["qualifying_outcomes"],
                                             "primary": a["primary"], "secondary": a["secondary"]}
                                            for a in c["arms"]]})
    for i, t in enumerate(text["proposed"]):
        feas = tests[i]["feasibility"] if i < len(tests) else {}
        comparisons.append({"status": "proposed", "comparison_id": None, **t, **feas})

    scopes_used = sorted({p.scope_id for p in pairs}, key=lambda s: elig_ids.index(s) if s in elig_ids else 0)
    refs = _evidence(req, pairs, alloc, limits_used, ab, text["segments_cited"], text["ads_cited"],
                     scopes_used, text["evidence_details"], ref_verdicts)
    opened = trace.opened() | {req["case_id"]}
    refs = [r for r in refs if r["source_id"] in opened]

    row = {
        "case_id": req["case_id"],
        "allocations_json": alloc,
        "unallocated_budget_usd": unallocated,
        "decision_metrics_json": _decision_metrics(pairs, projections),
        "creative_recommendations_json": text["creative_recommendations"],
        "comparisons_json": comparisons,
        "evidence_refs_json": refs,
        "rationale": text["rationale"],
    }
    ad_caps = {(ad, sid): lim.get("max_spend_usd") for (sid, ad), lim in limits.items()}
    guards = check_row(row, req, ds, fundable, ad_caps)
    if not all(g["passed"] for g in guards):
        hard = [g for g in guards if not g["passed"] and g["name"].split(":")[0] in
                ("budget_balances", "scope_eligible", "pair_fundable", "scope_cap", "scope_in_case", "ad_limit")]
        if hard:
            budget = num(float(req["budget_usd"]))
            row["allocations_json"], row["unallocated_budget_usd"] = [], budget
            fallbacks.append("guard_fallback_unallocated")
            names = sorted({g["name"] for g in hard})
            row["rationale"] = (f"The computed plan failed the row checks ({', '.join(names)}), so nothing is "
                                f"funded and the full ${budget} stays unallocated. The plan would change once "
                                f"those checks pass on the same evidence.")
            proposed = [c for c in row["comparisons_json"] if c.get("status") == "proposed"]
            for c, t in zip(proposed, tests):
                for k in ("estimated_cost_usd", "available_for_test_usd", "fits_budget", "shortfall_usd",
                          "affordable_per_arm_usd"):
                    c.pop(k, None)
                c.update(test_feasibility(t, budget, req["as_of"]))
        row["evidence_refs_json"] = [r for r in row["evidence_refs_json"]
                                     if r["source_id"] in (req["case_id"],) or r["source_id"] in ds.ids]
        guards = check_row(row, req, ds, fundable, ad_caps)

    trace_out = {
        "case_id": req["case_id"], "request": req, "spec": spec, "tool_calls": trace.tool_calls,
        "pairs": [{"ad_id": p.ad_id, "scope_id": p.scope_id, "spend": p.spend, "outcomes": p.outcomes,
                   "primary": {k: v for k, v in p.primary.items() if not k.startswith("_")},
                   "secondary": p.secondary, "fundable": not reasons[(p.ad_id, p.scope_id)],
                   "reasons": reasons[(p.ad_id, p.scope_id)]} for p in pairs],
        "creative_checks": {f"{a}@{s}": v for (a, s), v in creative_checks.items()},
        "limit_terms": terms, "governing_limits": {f"{a}@{s}": l["limit_id"] for (s, a), l in limits.items()},
        "block_projections": projections, "shared_caps_applied": shared,
        "reference_deliveries": ref_verdicts,
        "value_basis": {f"{p.ad_id}@{p.scope_id}": p.value_basis for p in pairs if p.value_basis},
        "allocations": row["allocations_json"], "guards": guards, "llm_fallbacks": fallbacks,
    }
    return row, trace_out


def failed_case(req: dict, err: Exception) -> tuple[dict, dict]:
    """Safe row when a case raises: nothing funded, the failure stated, the error kept in the trace."""
    budget = num(float(req["budget_usd"]))
    detail = errdetail(err)
    row = {
        "case_id": req["case_id"], "allocations_json": [], "unallocated_budget_usd": budget,
        "decision_metrics_json": [], "creative_recommendations_json": [], "comparisons_json": [],
        "evidence_refs_json": [{"source_id": req["case_id"],
                                "detail": f"Budget ${budget}, objective {req['objective']}"}],
        "rationale": (f"The agent could not complete the evidence review for this request, so the full "
                      f"${budget} stays unallocated. Rerun the case once the processing error recorded in "
                      f"its trace is fixed; no spending is recommended without that review."),
    }
    trace = {"case_id": req["case_id"], "request": req, "error": detail, "guards": [],
             "llm_fallbacks": [f"case_error: {detail}"], "allocations": []}
    return row, trace
