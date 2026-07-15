"""
Test suite for the CRM Be-Back Rate Agent.

Uses a fresh in-memory mock CRM per test (see the `conn` fixture) so tests
never touch a real file or share state. Batch-send success/failure is
controlled by monkeypatching `random.random` inside crm_mock, rather than
relying on a fixed seed reproducing the same pass/fail pattern — that
would be fragile if crm_mock's internals ever change how often random()
gets called.
"""

import pytest

from src import crm_mock, tools
from src.agent import BeBackRateAgent
from src.models import Member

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


@pytest.fixture
def conn():
    connection = crm_mock.get_connection(":memory:")
    crm_mock.init_schema(connection)
    yield connection
    connection.close()


def seed(connection, members):
    crm_mock.reset_and_seed(connection, RATES, members)


def always_succeed(monkeypatch):
    """Force every simulated CRM send to succeed."""
    monkeypatch.setattr(crm_mock.random, "random", lambda: 0.99)


def always_fail(monkeypatch):
    """Force every simulated CRM send to fail."""
    monkeypatch.setattr(crm_mock.random, "random", lambda: 0.01)


# ----------------------------------------------------------------------
# Tool-level tests
# ----------------------------------------------------------------------

def test_chunk_members_splits_into_batches_of_max_size():
    members = [Member(f"M{i}", f"Member {i}") for i in range(95)]
    batches = tools.chunk_members(members, size=40)
    assert len(batches) == 3
    assert [len(b) for b in batches] == [40, 40, 15]


def test_chunk_members_empty_list_returns_no_batches():
    assert tools.chunk_members([], size=40) == []


def test_validate_member_eligibility_skips_member_already_on_target_rate():
    on_target = Member("M1", "A", active_rate="Premier Option One")
    not_on_target = Member("M2", "B", active_rate=None)
    assert tools.validate_member_eligibility(on_target, "Premier Option One") is False
    assert tools.validate_member_eligibility(not_on_target, "Premier Option One") is True


def test_select_rate_raises_on_unknown_rate(conn):
    seed(conn, [Member("M1", "A")])
    with pytest.raises(ValueError):
        tools.select_rate(conn, "Not A Real Rate")


# ----------------------------------------------------------------------
# Agent-level tests
# ----------------------------------------------------------------------

def test_agent_rejects_unknown_target_rate(conn):
    seed(conn, [Member("M1", "A")])
    agent = BeBackRateAgent(conn)
    with pytest.raises(ValueError):
        agent.run(["M1"], "Not A Real Rate")


def test_agent_sends_all_eligible_members(conn, monkeypatch):
    always_succeed(monkeypatch)
    members = [Member(f"M{i}", f"Member {i}") for i in range(10)]
    seed(conn, members)

    agent = BeBackRateAgent(conn)
    report = agent.run([m.member_id for m in members], "Premier Option One")

    assert report.total_members == 10
    assert report.members_sent == 10
    assert report.members_skipped_ineligible == 0
    assert report.batches_failed == 0


def test_agent_skips_members_already_on_target_rate(conn, monkeypatch):
    always_succeed(monkeypatch)
    members = [Member("M1", "A", active_rate="Premier Option One"), Member("M2", "B")]
    seed(conn, members)

    agent = BeBackRateAgent(conn)
    report = agent.run(["M1", "M2"], "Premier Option One")

    assert report.members_sent == 1
    assert report.members_skipped_ineligible == 1


def test_agent_updates_member_active_rate_on_successful_send(conn, monkeypatch):
    always_succeed(monkeypatch)
    seed(conn, [Member("M1", "A")])

    agent = BeBackRateAgent(conn)
    agent.run(["M1"], "Premier Option One")

    updated = crm_mock.get_member(conn, "M1")
    assert updated.active_rate == "Premier Option One"


def test_agent_recovers_on_retry_after_one_failure(conn, monkeypatch):
    """First send attempt fails, retry succeeds — the batch should still
    end up reported as sent, and the retry should actually happen."""
    seed(conn, [Member("M1", "A"), Member("M2", "B")])

    calls = {"n": 0}

    def flaky_random():
        calls["n"] += 1
        # First call (the initial send) fails; every call after succeeds.
        return 0.01 if calls["n"] == 1 else 0.99

    monkeypatch.setattr(crm_mock.random, "random", flaky_random)

    agent = BeBackRateAgent(conn)
    report = agent.run(["M1", "M2"], "Premier Option One")

    assert report.members_sent == 2
    assert report.batches_failed == 0
    assert calls["n"] >= 2  # confirms a retry attempt actually occurred


def test_agent_logs_and_continues_after_exhausting_retries(conn, monkeypatch):
    always_fail(monkeypatch)
    members = [Member(f"M{i}", f"Member {i}") for i in range(5)]
    seed(conn, members)

    agent = BeBackRateAgent(conn)
    report = agent.run([m.member_id for m in members], "Premier Option One")

    assert report.batches_failed == 1
    assert report.members_sent == 0
    assert len(report.failed_batches) == 1
    assert sorted(report.failed_batches[0]) == sorted(m.member_id for m in members)


def test_agent_handles_multiple_batches(conn, monkeypatch):
    always_succeed(monkeypatch)
    members = [Member(f"M{i:04d}", f"Member {i}") for i in range(95)]
    seed(conn, members)

    agent = BeBackRateAgent(conn)
    report = agent.run([m.member_id for m in members], "Premier Option One")

    assert report.batches_total == 3
    assert report.members_sent == 95
