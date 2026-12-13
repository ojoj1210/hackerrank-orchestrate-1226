"""L3: the model turns engine facts into creative recommendations, test designs and rationale.

Numbers come only from the facts: a grounding check rejects text that quotes a
number the facts don't contain, and the template fallback is used instead.
"""
from __future__ import annotations

import json
import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

from pydantic import BaseModel, Field

from .llm import errdetail
from .metrics import num
from .perception import UNTRUSTED


class CreativeRec(BaseModel):
    ad_variant_id: Optional[str] = Field(description="Base ad, or null for a brand-new creative")
    element: str = Field(description="The creative element to keep/edit/make, e.g. 'video opening', 'headline', 'image background'")
    proposed_change: str
    reference: Optional[str] = Field(default=None, description="Exact timestamp range (mm:ss-mm:ss), image detail, or quoted line of copy")
    reason: str
    source_id: Optional[str] = Field(default=None, description="ID of the record that supports it (video-segment_..., ad_..., ab-test_...)")


class AnalyzedText(BaseModel):
    comparison_id: str
    varied: list[str]
    held_fixed: list[str]
    finding: str = Field(description="What the test showed: both arms' primary and secondary results, which met the limit, what is pending, and what element (if any) it isolates")


class ProposedText(BaseModel):
    arms: list[str]
    varied: list[str]
    held_fixed: list[str]
    decision_rule: str = Field(description="The primary and secondary result that would make the client switch")


class EvidenceNote(BaseModel):
    source_id: str
    detail: str


class PlanText(BaseModel):
    creative_recommendations: list[CreativeRec]
    analyzed: list[AnalyzedText]
    proposed: list[ProposedText]
    evidence_notes: list[EvidenceNote] = Field(description="Short notes for the most important cited records")
    rationale: str = Field(description="2-4 sentences: how the plan fits the goal, budget and secondary limit, and what would change it")


SYSTEM = ("You are a performance-marketing analyst writing the text parts of a budget plan. The allocation and every "
          "metric are already computed by code and are final: never change, recompute or invent numbers, and only "
          "quote numbers that appear in the facts (you may restate percentages or simple differences shown there). "
          "Give a specific element credit only when a comparison isolates it. Cite exact timestamps "
          "(from video segment start/end ms or media timelines), image details or lines of copy. Propose tests only "
          "if the request asks for one or if more evidence would change the decision; hold audience, placement, "
          "offer and spend fixed and vary one element. Be concise and plain. Quote numbers exactly as they appear in the facts. " + UNTRUSTED)


MAX_UNGROUNDED = 0  # numbers a model-written text may quote that are neither in the facts nor derived


def _norm(x) -> str:
    """One canonical string for a number: 2 dp half-up, trailing zeros dropped, no exponent."""
    d = Decimal(str(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    t = format(d, "f").rstrip("0").rstrip(".")
    return "0" if t in ("", "-0") else t


def _numbers(text: str) -> set[str]:
    return {_norm(n) for n in re.findall(r"\d+(?:\.\d+)?", text.replace(",", ""))}


def _pool(facts: dict) -> list[float]:
    """Decision numbers a text may combine: per-pair metrics and counts, budget, allocations, unallocated,
    completed-test arm results and video segment counts."""
    vals: list = [facts.get("unallocated_usd"), facts.get("request", {}).get("budget_usd")]
    for p in facts.get("pairs", []):
        vb = p.get("value_basis") or {}
        vals += [p.get("spend", p.get("spend_usd")), p.get("outcomes", p.get("qualifying_outcomes")),
                 (p.get("primary") or {}).get("value"), (p.get("secondary") or {}).get("value"),
                 (p.get("secondary") or {}).get("limit"), vb.get("value_per_outcome_usd"),
                 vb.get("incentive_per_outcome_usd")]
        vals += list(p.get("secondary_counts") or []) + list((p.get("funnel") or {}).values())
    for r in facts.get("reference_deliveries", []):
        vals += [r.get("spend_usd"), r.get("qualifying_outcomes")]
    for c in facts.get("completed_comparisons", []):
        for a in c.get("arms", []):
            vals += [a.get("spend_usd"), a.get("qualifying_outcomes"), (a.get("primary") or {}).get("value"),
                     (a.get("secondary") or {}).get("value"), *(a.get("secondary_counts") or [])]
    for sg in facts.get("video_segments", []):
        vals += [sg.get("playbacks_at_start"), sg.get("playbacks_at_end"), sg.get("cta_clicks")]
    vals += [a.get("allocation_usd") for a in facts.get("allocations", [])]
    out = set()
    for v in vals:
        try:
            out.add(float(v))
        except (TypeError, ValueError):
            pass
    return sorted(out)


def _derived(pool: list[float]) -> set[str]:
    """Sums, differences, complements to 100 and ratios (also x100) of pool values, at 2 dp or 1 dp."""
    out = set()
    for a in pool:
        for b in [*pool, 100.0]:
            cands = [abs(a - b), a + b]
            if b:
                cands += [a / b, a / b * 100]
            for v in cands:
                for q in ("0.01", "0.1"):
                    out.add(format(Decimal(repr(v)).quantize(Decimal(q), rounding=ROUND_HALF_UP), "f")
                            .rstrip("0").rstrip(".") or "0")
    return out


def _ungrounded(text: str, facts: dict) -> list[str]:
    allowed = _numbers(json.dumps(facts, default=str))
    extra = [n for n in sorted(_numbers(text)) if n not in allowed and len(n.replace(".", "")) > 1]
    if extra:
        derived = _derived(_pool(facts))
        extra = [n for n in extra if n not in derived]
    return extra


def _template(facts: dict) -> dict:
    alloc = facts["allocations"]
    pairs = {(p["ad_variant_id"], p["scope"]["scope_id"]): p for p in facts["pairs"]}
    parts = []
    for a in alloc:
        p = pairs.get((a["ad_variant_id"], a["scope"]["scope_id"]), {})
        pr, se = p.get("primary", {}), p.get("secondary", {})
        parts.append(f"Fund {a['ad_variant_id']} in {a['scope']['scope_id']} with ${a['allocation_usd']} "
                     f"({pr.get('name')} {pr.get('value')}, {se.get('name')} {se.get('value')}%).")
    blocked = [p for p in facts["pairs"] if not p["fundable"]]
    if not alloc:
        parts.append("No pair is both confirmed and within the secondary limit, so the budget stays unallocated.")
    elif blocked:
        parts.append(f"{len(blocked)} other pairs are excluded for pending, failing or capped results.")
    parts.append(f"${facts['unallocated_usd']} stays unallocated until more evidence settles.")
    for r in facts.get("reference_deliveries", []):
        parts.append(f"Named reference {r['delivery_id']} is {'used as a benchmark' if r['usable'] else 'not used as a benchmark'}: "
                     f"{'; '.join(r['reasons'])}.")
    analyzed = {}
    for c in facts["completed_comparisons"]:
        a0 = c["arms"][0] if c["arms"] else {}
        analyzed[c["comparison_id"]] = {"varied": [str(a0.get("changed_element") or "see arms")[:160]],
                                        "held_fixed": [str(a0.get("held_fixed") or "")[:160]],
                                        "finding": "; ".join(f"{a['arm_id']}: {a['primary']['value']} {a['primary']['name']}, "
                                                             f"{a['secondary']['value']}% {a['secondary']['name']}"
                                                             for a in c["arms"])}
    proposed = [{"arms": ["current version", "edited version"], "varied": [t.get("idea") or "one creative element"],
                 "held_fixed": ["audience", "placement", "offer", "spend per arm"],
                 "decision_rule": f"Switch if the edit improves {facts['request']['objective']} and "
                                  f"{facts['request']['secondary_metric']} stays {facts['request']['secondary_operator']} "
                                  f"{facts['request']['secondary_limit_pct']}% after both arms settle."}
                for t in facts["proposed_tests"]]
    return {"creative_recommendations": [], "analyzed": analyzed, "proposed": proposed,
            "evidence_details": {}, "rationale": " ".join(parts), "segments_cited": [], "ads_cited": []}


def write_plan_text(llm, facts: dict, fallbacks: list) -> dict:
    if llm is None:
        return _template(facts)
    blob = json.dumps(facts, default=str)
    content = (f"<request>{facts['question']}</request>\nFacts (JSON, computed by code):\n{blob[:150000]}\n\n"
               "Write: creative_recommendations (one per proposed test design WHEN that test varies a creative element - copy, image, "
               "video opening, CTA, framing - naming the element with its timestamp/image/copy reference and source_id; none for "
               "tests that vary audience, placement or budget; also one if the request explicitly asks for a creative edit; "
               "otherwise [] - never list generic suggestions), "
               f"analyzed (one per completed comparison id: {[c['comparison_id'] for c in facts['completed_comparisons']]}), "
               f"proposed (exactly {len(facts['proposed_tests'])} test design(s)), evidence_notes, rationale."
               + (" The rationale must say, for each entry in reference_deliveries, whether code accepted it as a "
                  "benchmark (usable) and the reasons given; a reference never changes the allocation."
                  if facts.get("reference_deliveries") else "")
               + (" For net value, state the per-outcome value used (value_basis) or why it is unavailable."
                  if facts["request"].get("objective") == "net_value" else ""))
    try:
        out: PlanText = llm.parse("write_plan_text", facts["request"]["case_id"], SYSTEM, content, PlanText,
                                  max_tokens=8000)
    except Exception as e:  # noqa: BLE001
        fallbacks.append(f"write_plan_text: {errdetail(e)}")
        return _template(facts)
    text = out.model_dump()
    tmpl = _template(facts)
    bad = _ungrounded(text["rationale"], facts)
    if len(bad) > MAX_UNGROUNDED:
        fallbacks.append(f"write_plan_text: rationale ungrounded numbers {bad}")
        text["rationale"] = tmpl["rationale"]
    valid_ids = {c["comparison_id"] for c in facts["completed_comparisons"]}
    seg_ids = {s["segment_report_id"] for s in facts["video_segments"]}
    recs = []
    for r in text["creative_recommendations"]:
        r = {k: v for k, v in r.items() if v is not None or k == "ad_variant_id"}
        if r.get("source_id") and r["source_id"] not in seg_ids | set(facts["ads"]) | valid_ids:
            r.pop("source_id")
        bad = _ungrounded(" ".join(str(r.get(k) or "") for k in ("proposed_change", "reason")), facts)
        if len(bad) > MAX_UNGROUNDED:
            fallbacks.append(f"write_plan_text: creative recommendation dropped, ungrounded numbers {bad}")
            continue
        recs.append(r)
    proposed = text["proposed"][:len(facts["proposed_tests"])]
    for i, t in enumerate(proposed):
        bad = _ungrounded(t["decision_rule"], facts)
        if len(bad) > MAX_UNGROUNDED:
            fallbacks.append(f"write_plan_text: decision rule ungrounded numbers {bad}")
            t["decision_rule"] = tmpl["proposed"][i]["decision_rule"]
    if len(proposed) < len(facts["proposed_tests"]):
        proposed += tmpl["proposed"][len(proposed):]
    analyzed = {}
    for a in text["analyzed"]:
        if a["comparison_id"] not in valid_ids:
            continue
        finding = a["finding"]
        bad = _ungrounded(finding, facts)
        if len(bad) > MAX_UNGROUNDED:
            fallbacks.append(f"write_plan_text: finding ungrounded numbers {bad}")
            finding = tmpl["analyzed"][a["comparison_id"]]["finding"]
        analyzed[a["comparison_id"]] = {"varied": a["varied"], "held_fixed": a["held_fixed"], "finding": finding}
    for cid, v in tmpl["analyzed"].items():
        analyzed.setdefault(cid, v)
    notes = {}
    for e in text["evidence_notes"]:
        if _ungrounded(e["detail"], facts):
            fallbacks.append(f"write_plan_text: evidence note for {e['source_id']} replaced by the engine detail")
            continue
        notes[e["source_id"]] = e["detail"]
    cited = [r.get("source_id") for r in recs if r.get("source_id")]
    return {
        "creative_recommendations": recs,
        "analyzed": analyzed,
        "proposed": proposed,
        "evidence_details": notes,
        "rationale": text["rationale"],
        "segments_cited": [c for c in cited if c in seg_ids],
        "ads_cited": sorted({r["ad_variant_id"] for r in recs if r.get("ad_variant_id")} | {c for c in cited if c in facts["ads"]}),
    }
