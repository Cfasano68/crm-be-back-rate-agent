"""
Orchestrator — BeBackRateAgent
================================

Sequences the six CRM tools (tools.py) against the mock CRM (crm_mock.py)
to apply a target membership rate across a "be-back" member list, in
batches, with validation and automatic retries.

DESIGN NOTE — WHY THERE'S NO LLM IN THIS LOOP
-----------------------------------------------
This workflow has exactly one correct path: deselect stale selection,
validate eligibility, select the rate, send, retry on failure. There is
no decision to make at any step — putting an LLM in the execution loop
(asking it to choose the next tool call, or to decide whether a batch
"looks okay") would add latency, API cost, and a non-zero chance of
unpredictable behavior to a process that touches real member billing.
None of that buys anything here; a deterministic script is strictly
better for this job.

That is a judgment call, not a limitation. The place an LLM *would* earn
its keep in this system is at the edges, where real ambiguity lives:
turning a plain-English request ("move these 150 be-backs to Premier
Option One") into structured input, or narrating a run report in plain
language for a non-technical manager, or triaging a genuinely messy
member record that doesn't reduce cleanly to a rule. None of those
change what happens to a member's billing — they only change how a
human talks to the system before or after the deterministic core runs.
Knowing where that line sits — and not moving it just to make a demo
look more "AI" — is the actual point of this proof of concept.
"""

from __future__ import annotations

import logging
import sqlite3

from . import crm_mock, tools
from .models import Member, RunReport

log = logging.getLogger("be_back_agent")


class BeBackRateAgent:
    """Sequences the six tools to apply a target rate across a member list."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        max_batch_size: int = tools.MAX_BATCH_SIZE,
        max_retries: int = tools.MAX_RETRIES,
    ):
        self.conn = conn
        self.max_batch_size = max_batch_size
        self.max_retries = max_retries

    def run(self, member_ids: list[str], target_rate: str) -> RunReport:
        if not crm_mock.rate_exists(self.conn, target_rate):
            valid = list(crm_mock.list_rates(self.conn))
            raise ValueError(f"Unknown rate {target_rate!r}. Valid: {valid}")

        members: list[Member] = crm_mock.get_members(self.conn, member_ids)

        report = RunReport(total_members=len(members))
        batches = tools.chunk_members(members, self.max_batch_size)
        report.batches_total = len(batches)

        log.info(
            f"Applying '{target_rate}' to {len(members)} members "
            f"in {len(batches)} batch(es) of <= {self.max_batch_size}\n"
        )

        for i, batch in enumerate(batches, start=1):
            log.info(f"Batch {i}/{len(batches)} ({len(batch)} members)")

            # 1. Clear stale selection
            tools.deselect_all_rates()

            # 2. Validate eligibility up front
            eligible = [m for m in batch if tools.validate_member_eligibility(m, target_rate)]
            skipped = len(batch) - len(eligible)
            report.members_skipped_ineligible += skipped
            if skipped:
                log.info(f"    {skipped} ineligible member(s) skipped")
            if not eligible:
                log.info("    nothing to send\n")
                report.batches_succeeded += 1
                continue

            # 3. Select rate, 4. Send
            tools.select_rate(self.conn, target_rate)
            if tools.send_to_batch(self.conn, eligible, target_rate):
                report.batches_succeeded += 1
                report.members_sent += len(eligible)
                log.info("    batch OK\n")
                continue

            # 5. Failed send -> retry
            log.info("    send failed -> retrying")
            ok, sent = tools.retry_batch(
                self.conn, eligible, target_rate, tools.send_to_batch, self.max_retries
            )
            if ok:
                report.batches_succeeded += 1
                report.members_sent += sent
                log.info("    recovered on retry\n")
            else:
                # 6. Log and skip; continue to next batch
                report.batches_failed += 1
                report.failed_batches.append([m.member_id for m in eligible])
                log.info(
                    f"    batch {i} failed after {self.max_retries} retries "
                    f"-> logged and skipped\n"
                )

        return report
