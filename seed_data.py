"""
Demo data — stands in for "pulling a be-back list out of the real CRM."

Not part of the agent itself. Produces a realistic member population (a
handful already on the target rate, to exercise the eligibility-skip
path) plus the two sample rates, exactly as they'd appear in the CRM's
rate dropdown.
"""

from src.models import Member

# Two example rates with their fee details. In production this would be
# pulled from the CRM's rate table, not hard-coded — this is the one spot
# to edit when wiring up the real dropdown names.
RATES = {
    "Premier Option One": {
        "initiation_fee": 99.00,
        "monthly": 29.99,
        "upfront": "first_and_last_month",
        "annual_fee": 69.00,
    },
    "Premier Option Two": {
        "initiation_fee": 0.00,
        "monthly": 39.99,
        "upfront": "last_month",
        "annual_fee": 69.00,
    },
}


def make_demo_members(n: int, target_rate: str) -> list[Member]:
    """Build a fake member population; ~1 in 15 already holds the target
    rate, so the demo run actually exercises the ineligible-skip path."""
    members = []
    for i in range(1, n + 1):
        active = target_rate if i % 15 == 0 else None
        members.append(Member(member_id=f"M{i:04d}", name=f"Member {i}", active_rate=active))
    return members
