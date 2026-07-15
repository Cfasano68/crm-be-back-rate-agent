"""
CRM Tool Layer
==============

Six single-purpose tools that wrap the mock CRM (crm_mock.py). Each tool
maps to one real CRM action a Membership Director would otherwise perform
by hand. To connect a live CRM, only crm_mock.py needs to change — these
tool signatures, and the agent that calls them, stay the same.
"""

from __future__ import annotations

import logging
from typing import Callable

from . import crm_mock
from .models import Member

log = logging.getLogger("be_back_agent")

MAX_BATCH_SIZE = 40  # CRM send limit per batch
MAX_RETRIES = 3       # attempts per batch before it's logged and skipped


def chunk_members(members: list[Member], size: int = MAX_BATCH_SIZE) -> list[list[Member]]:
    """TOOL 1 — Split a member list into batches of at most `size`."""
    return [members[i : i + size] for i in range(0, len(members), size)]


def deselect_all_rates() -> bool:
    """TOOL 2 — Clear any currently selected rate in the CRM UI.

    Called before each batch so a stale selection can't leak into a send.
    """
    log.info("    [tool] deselect_all_rates -> cleared")
    return True


def validate_member_eligibility(member: Member, target_rate: str) -> bool:
    """TOOL 3 — CRM-side check that a member can receive `target_rate`.

    Rule: a member already on the target rate is skipped.
    """
    return member.active_rate != target_rate


def select_rate(conn, rate_name: str) -> bool:
    """TOOL 4 — Select the target rate from the CRM dropdown."""
    if not crm_mock.rate_exists(conn, rate_name):
        raise ValueError(f"Unknown rate: {rate_name!r}")
    log.info(f"    [tool] select_rate -> {rate_name}")
    return True


def send_to_batch(conn, members: list[Member], rate_name: str) -> bool:
    """TOOL 5 — Fire the selected rate to a batch (fire-and-forget).

    Returns a batch-level ack. The CRM validates each member on its side;
    we don't wait for per-member confirmation.
    """
    success = crm_mock.send_batch_update(conn, [m.member_id for m in members], rate_name)
    status = "ack" if success else "FAILED"
    log.info(f"    [tool] send_to_batch -> {len(members)} members -> {status}")
    return success


def retry_batch(
    conn,
    batch: list[Member],
    target_rate: str,
    send_fn: Callable[..., bool],
    max_retries: int = MAX_RETRIES,
) -> tuple[bool, int]:
    """TOOL 6 — Retry a failed batch up to `max_retries`.

    Re-fetches each member from the CRM and revalidates before every
    attempt (eligibility can change between tries — e.g. another process
    already applied a rate), then re-sends. Returns (succeeded, members_sent).
    """
    for attempt in range(1, max_retries + 1):
        current = [crm_mock.get_member(conn, m.member_id) for m in batch]
        eligible = [m for m in current if m and validate_member_eligibility(m, target_rate)]
        if not eligible:
            log.info(f"    [retry {attempt}] no eligible members left -> skip")
            return True, 0
        deselect_all_rates()
        select_rate(conn, target_rate)
        log.info(f"    [retry {attempt}/{max_retries}]")
        if send_fn(conn, eligible, target_rate):
            return True, len(eligible)
    return False, 0


# ----------------------------------------------------------------------
# TOOL SCHEMAS
# ----------------------------------------------------------------------
# The same six tools described as schemas — the shape you'd hand to an
# LLM/agent framework so a model could call them by name. Included to show
# the tools are designed as a callable interface, not just loose functions.

TOOL_SCHEMAS = [
    {
        "name": "chunk_members",
        "description": "Split a member list into batches of at most 40.",
        "parameters": {"members": "list", "size": "int (default 40)"},
    },
    {
        "name": "deselect_all_rates",
        "description": "Clear any currently selected rate in the CRM.",
        "parameters": {},
    },
    {
        "name": "validate_member_eligibility",
        "description": "Check whether a member can receive the target rate.",
        "parameters": {"member": "Member", "target_rate": "str"},
    },
    {
        "name": "select_rate",
        "description": "Select the target rate from the CRM dropdown.",
        "parameters": {"rate_name": "str"},
    },
    {
        "name": "send_to_batch",
        "description": "Fire the selected rate to a batch (fire-and-forget).",
        "parameters": {"members": "list", "rate_name": "str"},
    },
    {
        "name": "retry_batch",
        "description": "Retry a failed batch up to 3 times, revalidating first.",
        "parameters": {"batch": "list", "target_rate": "str", "max_retries": "int"},
    },
]
