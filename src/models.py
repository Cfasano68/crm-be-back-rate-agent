"""
Data models shared across the mock CRM, the tool layer, and the agent.
"""

from dataclasses import dataclass, field


@dataclass
class Member:
    member_id: str
    name: str
    # A member is ineligible if they already hold the target rate (or, in a
    # real CRM, have a billing hold — that check would live in crm_mock.py).
    active_rate: str | None = None


@dataclass
class RunReport:
    total_members: int = 0
    batches_total: int = 0
    batches_succeeded: int = 0
    batches_failed: int = 0
    members_sent: int = 0
    members_skipped_ineligible: int = 0
    failed_batches: list = field(default_factory=list)
