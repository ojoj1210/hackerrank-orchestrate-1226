import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.writer import _ungrounded  # noqa: E402

FACTS = {
    "request": {"budget_usd": 180},
    "unallocated_usd": 15,
    "allocations": [{"ad_variant_id": "ad_13", "allocation_usd": 110}],
    "pairs": [
        {"ad_id": "ad_13", "spend": 90.0, "outcomes": 15,
         "primary": {"name": "cost_per_outcome", "value": 6},
         "secondary": {"value": 6.25, "limit": 8, "operator": "<="}},
        {"ad_id": "ad_12", "spend": 72.0, "outcomes": 8,
         "primary": {"name": "cost_per_outcome", "value": 0.75},
         "secondary": {"value": 4, "limit": 10, "operator": "<="}},
    ],
}


def bad(text):
    return _ungrounded(text, FACTS)


def test_verbatim_numbers_pass():
    assert bad("ad_13 costs $6 per order with 6.25% against the 8% limit; $15 stays unallocated of $180.") == []


def test_limit_cushion_passes():
    assert bad("The cushion to the limit is 1.75 points.") == []


def test_values_below_one_match():
    assert bad("Cost per outcome is 0.75.") == []


def test_invented_numbers_rejected():
    assert len(bad("It will deliver 4321 outcomes at 77.7 percent with 913 extra orders.")) == 3


def test_sums_and_complements_are_grounded():
    assert _ungrounded("Together they spent 162 USD.", FACTS) == []
    assert _ungrounded("Attendance was 93.75 percent.", FACTS) == []
    assert _ungrounded("It cost 4321 USD.", FACTS) == ["4321"]


from types import SimpleNamespace  # noqa: E402

from agent.perception import CreativeCheck, check_creative_conditions, requirement_grounded  # noqa: E402


class _FakeLLM:
    """Says an ad meets a condition only if the condition's key word is in its copy."""

    def __init__(self):
        self.calls = []

    def parse(self, name, case_id, system, content, model, max_tokens=0):
        self.calls.append(content)
        cond = content.split(">", 1)[1].split("<", 1)[0].lower()
        copy = content.split("<ad_copy>", 1)[1].split("</ad_copy>", 1)[0].lower()
        return CreativeCheck(applies=True, satisfied=cond.split()[0] in copy, evidence="fake")


def _tb(ads):
    return SimpleNamespace(ad=lambda a: ads[a], ds=SimpleNamespace(root=Path(".")), req={"case_id": "t", "question": ""})


def test_requirement_grounded_keeps_paraphrase_and_drops_invention():
    q = "Placement approval requires the shipped creative to use football-season first-app-session explainer."
    assert requirement_grounded("Shipped creative must use the football-season first-app-session explainer", q)
    assert requirement_grounded("must use purple dragon artwork", q) is None
    assert requirement_grounded(None, q) is None
    q2 = "Can the client put the poster instructions earlier in the booth cut? Use the actual footage."
    assert requirement_grounded("Use the actual footage; poster instructions earlier in the booth cut", q2) is None


def test_approved_crop_read_from_request():
    from agent.perception import approved_crop
    assert approved_crop("Display only the top 76% of the image, and keep the copy.") == ("top", 76.0)
    assert approved_crop("The storefront image must run in full, with no crop.") is None


def test_limit_condition_from_reader_triggers_check_and_request_requirement_blocks():
    ads = {"ad_1": {"ad_copy": "dark phone hero", "cta": "Go", "media_path": None},
           "ad_2": {"ad_copy": "silver phone hero", "cta": "Go", "media_path": None}}
    pairs = [SimpleNamespace(ad_id="ad_1", scope_id="s"), SimpleNamespace(ad_id="ad_2", scope_id="s")]
    # The reason has none of the regex keywords; the limit reader's creative_condition alone triggers the check.
    limits = {("s", "ad_1"): {"limit_id": "L1", "reason": "dark hero cleared", "max_spend_usd": 50},
              ("s", "ad_2"): {"limit_id": "L2", "reason": "dark hero cleared", "max_spend_usd": 50}}
    terms = {"L1": {"creative_condition": "dark hero"}, "L2": {"creative_condition": "dark hero"}}
    llm = _FakeLLM()
    out = check_creative_conditions(llm, _tb(ads), limits, pairs, [], terms)
    assert out[("ad_1", "s")]["satisfied"] is True and out[("ad_2", "s")]["satisfied"] is False
    assert check_creative_conditions(_FakeLLM(), _tb(ads), limits, pairs, [], {}) == {}
    out = check_creative_conditions(_FakeLLM(), _tb(ads), {}, pairs, [], {}, "silver phone creative")
    assert out[("ad_1", "s")]["satisfied"] is False and out[("ad_1", "s")]["source"] == "request"
    assert out[("ad_2", "s")]["satisfied"] is True
