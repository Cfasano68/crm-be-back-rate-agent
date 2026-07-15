"""
CRM Be-Back Rate Agent — Demo Entrypoint
===========================================

Run it:  python run_demo.py

Seeds a fresh in-memory mock CRM (see src/crm_mock.py), then runs the
BeBackRateAgent against a demo be-back list the same way you'd point it
at a real CRM export. No API keys, no live CRM connection, no external
dependencies — just standard Python 3.10+. The run is self-contained and
reproducible, including a simulated batch failure recovering on retry.
"""

import logging
import random

from seed_data import RATES, make_demo_members
from src import crm_mock
from src.agent import BeBackRateAgent

logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger("be_back_agent")


def main():
    random.seed(42)  # reproducible demo run
    target_rate = "Premier Option One"

    conn = crm_mock.get_connection(":memory:")
    crm_mock.init_schema(conn)
    members = make_demo_members(95, target_rate)
    crm_mock.reset_and_seed(conn, RATES, members)

    # In production this list would come from a CRM query/export
    # ("all members flagged be-back"). Here, the whole demo population
    # stands in for it.
    be_back_ids = [m.member_id for m in members]

    agent = BeBackRateAgent(conn)
    report = agent.run(be_back_ids, target_rate)

    log.info("=" * 48)
    log.info("RUN REPORT")
    log.info("=" * 48)
    log.info(f"Rate applied            : {target_rate}")
    log.info(f"Total members           : {report.total_members}")
    log.info(f"Batches (total)         : {report.batches_total}")
    log.info(f"Batches succeeded       : {report.batches_succeeded}")
    log.info(f"Batches failed          : {report.batches_failed}")
    log.info(f"Members sent            : {report.members_sent}")
    log.info(f"Members skipped (inelig): {report.members_skipped_ineligible}")
    if report.failed_batches:
        log.info(f"Failed batch member IDs : {report.failed_batches}")

    conn.close()


if __name__ == "__main__":
    main()
