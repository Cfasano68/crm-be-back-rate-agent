"""
Mock CRM — Simulated Data Layer
================================

A small SQLite-backed stand-in for a real CRM's membership rate system.
It mirrors the shape of a real integration: a `members` table, a `rates`
table, and functions that "call the CRM" to read and write them —
including simulated network latency and an occasional failed write, so
the retry logic in the agent has something real to react to.

TO CONNECT A LIVE CRM: replace the SQLite queries in this file with real
API calls (or a real DB connection). Nothing in tools.py or agent.py
needs to change — they only know about this file's function signatures.
"""

from __future__ import annotations

import random
import sqlite3
import time

from .models import Member

SEND_FAILURE_RATE = 0.20  # ~20% of batch sends fail, to exercise retry logic
SEND_LATENCY_SECONDS = 0.05


def get_connection(db_path: str = ":memory:") -> sqlite3.Connection:
    """Open a connection to the mock CRM database.

    `:memory:` (the default) gives every run/test a clean, throwaway CRM.
    Pass a file path to persist data between runs.
    """
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS rates (
            rate_name TEXT PRIMARY KEY,
            initiation_fee REAL NOT NULL,
            monthly REAL NOT NULL,
            upfront TEXT NOT NULL,
            annual_fee REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS members (
            member_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            active_rate TEXT
        );
        """
    )
    conn.commit()


def reset_and_seed(conn: sqlite3.Connection, rates: dict, members: list[Member]) -> None:
    """Wipe and reload both tables. Used by run_demo.py and the test suite."""
    conn.executescript("DELETE FROM rates; DELETE FROM members;")
    conn.executemany(
        "INSERT INTO rates (rate_name, initiation_fee, monthly, upfront, annual_fee) "
        "VALUES (:name, :initiation_fee, :monthly, :upfront, :annual_fee)",
        [{"name": name, **details} for name, details in rates.items()],
    )
    conn.executemany(
        "INSERT INTO members (member_id, name, active_rate) VALUES (?, ?, ?)",
        [(m.member_id, m.name, m.active_rate) for m in members],
    )
    conn.commit()


def list_rates(conn: sqlite3.Connection) -> dict:
    rows = conn.execute("SELECT * FROM rates").fetchall()
    return {r["rate_name"]: dict(r) for r in rows}


def rate_exists(conn: sqlite3.Connection, rate_name: str) -> bool:
    row = conn.execute("SELECT 1 FROM rates WHERE rate_name = ?", (rate_name,)).fetchone()
    return row is not None


def get_all_members(conn: sqlite3.Connection) -> list[Member]:
    rows = conn.execute("SELECT * FROM members").fetchall()
    return [Member(r["member_id"], r["name"], r["active_rate"]) for r in rows]


def get_members(conn: sqlite3.Connection, member_ids: list[str]) -> list[Member]:
    """Fetch a specific set of members by id, in the order given."""
    placeholders = ",".join("?" for _ in member_ids)
    rows = conn.execute(
        f"SELECT * FROM members WHERE member_id IN ({placeholders})", member_ids
    ).fetchall()
    by_id = {r["member_id"]: Member(r["member_id"], r["name"], r["active_rate"]) for r in rows}
    return [by_id[mid] for mid in member_ids if mid in by_id]


def get_member(conn: sqlite3.Connection, member_id: str) -> Member | None:
    row = conn.execute("SELECT * FROM members WHERE member_id = ?", (member_id,)).fetchone()
    return Member(row["member_id"], row["name"], row["active_rate"]) if row else None


def send_batch_update(conn: sqlite3.Connection, member_ids: list[str], rate_name: str) -> bool:
    """Simulate firing a batch rate change at the CRM.

    Returns a batch-level ack, same as a real fire-and-forget API call
    would. On success, updates each member's active_rate so a re-fetch
    reflects the change actually landing. ~20% simulated failure rate so
    the retry logic has something real to recover from.
    """
    time.sleep(SEND_LATENCY_SECONDS)
    success = random.random() > SEND_FAILURE_RATE
    if success:
        conn.executemany(
            "UPDATE members SET active_rate = ? WHERE member_id = ?",
            [(rate_name, mid) for mid in member_ids],
        )
        conn.commit()
    return success
