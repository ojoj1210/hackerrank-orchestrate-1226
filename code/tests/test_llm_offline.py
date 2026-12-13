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
