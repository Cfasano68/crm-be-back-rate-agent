# CRM Be-Back Rate Agent

![tests](https://github.com/Cfasano68/crm-be-back-rate-agent/actions/workflows/tests.yml/badge.svg)

A tool-based automation agent that applies a target membership rate to a
list of "be-back" members in a CRM — in batches, with validation and
automatic retries. Built from a real Membership Director workflow.

## The Problem

Applying a rate to a group of members by hand means repeatedly
deselecting old rates, re-selecting the target, and sending in small
batches — over and over, for however many hundred members are on the
list. It's slow, easy to fumble under a CRM's send limits, and a poor
use of a manager's time. This agent handles the whole loop: chunk the
list, check who's actually eligible, send, retry what fails, and report
back what happened.

## What It Does

Give it a **list of member IDs** and a **target rate**. It then:

1. Splits the list into batches (max 40 per send — a CRM send limit)
2. Clears any stale rate selection before each batch
3. Validates who's eligible and skips the rest
4. Selects the target rate and sends the batch
5. Retries a failed batch up to 3 times, re-checking eligibility each time
6. Logs any batch that still fails, then moves on — one bad batch never stops the run
7. Prints a summary report (sent, skipped, failed)

## Run It

```bash
python run_demo.py
```

No API keys, no live CRM connection, no external dependencies to run it —
just standard Python 3.10+. The demo seeds an in-memory mock CRM with 95
members and runs the full agent against it, including a simulated batch
failure recovering on retry, so you can watch the whole thing happen.

Sample output (abridged):

```
Applying 'Premier Option One' to 95 members in 3 batch(es) of <= 40

Batch 2/3 (40 members)
    [tool] deselect_all_rates -> cleared
    3 ineligible member(s) skipped
    [tool] select_rate -> Premier Option One
    [tool] send_to_batch -> 37 members -> FAILED
    send failed -> retrying
    [retry 1/3]
    [tool] send_to_batch -> 37 members -> ack
    recovered on retry

================================================
RUN REPORT
================================================
Rate applied            : Premier Option One
Total members           : 95
Batches (total)         : 3
Batches succeeded       : 3
Batches failed          : 0
Members sent            : 89
Members skipped (inelig): 6
```

## Architecture

```
run_demo.py / seed_data.py
        │
        ▼
┌───────────────────┐
│  BeBackRateAgent   │   src/agent.py — orchestrator, fixed sequence
│    (agent.py)      │
└─────────┬──────────┘
          │ calls, in order
          ▼
┌────────────────────────────────────────────┐
│              Tool Layer (tools.py)           │
│  chunk_members → deselect_all_rates →        │
│  validate_member_eligibility → select_rate → │
│  send_to_batch → retry_batch (on failure)    │
└─────────────────────┬────────────────────────┘
                       │ reads / writes
                       ▼
┌────────────────────────────────────────────┐
│         Mock CRM Data Layer (crm_mock.py)    │
│   SQLite: members table + rates table        │
│   Simulates latency + ~20% send failure       │
└────────────────────────────────────────────┘
```

Six single-purpose tools, sequenced by one orchestrator:

| Tool | Job |
|------|-----|
| `chunk_members` | Split the list into batches of ≤ 40 |
| `deselect_all_rates` | Clear the current CRM selection |
| `validate_member_eligibility` | Confirm a member can receive the rate |
| `select_rate` | Pick the target rate from the dropdown |
| `send_to_batch` | Fire the rate to a batch (fire-and-forget) |
| `retry_batch` | Re-attempt a failed batch, up to 3 times, revalidating first |

Each tool is also described as a schema (`tools.TOOL_SCHEMAS`) — the shape
you'd hand to an LLM/agent framework so a model could call these by name.
Included to show the tools are designed as a callable interface, not just
loose functions, even though nothing calls them that way in this build.

The data layer (`crm_mock.py`) is a small SQLite database standing in for
a real CRM — a `members` table and a `rates` table, with a simulated
network call (latency + ~20% failure rate) on every batch send, so the
retry logic has something real to recover from instead of a hard-coded
failure sequence.

## Design Note — Why There's No LLM in This Loop

This workflow has exactly one correct path: deselect stale selection,
validate eligibility, select the rate, send, retry on failure. There's no
decision to make at any step. Putting an LLM in the execution loop —
asking it to choose the next tool call, or judge whether a batch "looks
okay" — would add latency, API cost, and a non-zero chance of
unpredictable behavior to a process that touches real member billing.
None of that buys anything here. A deterministic script is strictly
better for this job, and building it that way was a deliberate choice,
not a limitation.

The place an LLM *would* earn its keep in a system like this is at the
edges, where real ambiguity actually lives — turning a plain-English
request ("move these 150 be-backs to Premier Option One") into
structured input, narrating a run report in plain language for a
non-technical manager, or triaging a genuinely messy member record that
doesn't reduce cleanly to a rule. None of those change what happens to a
member's billing; they only change how a human talks to the system
before or after the deterministic core runs. That line — what's safe to
hand to a model and what isn't — is the actual design decision this
project is meant to demonstrate.

## Making It Real

Two layers, two different jobs:

- **`crm_mock.py`** simulates the CRM itself. To connect a live CRM,
  replace its SQLite queries with real API calls (or a real DB
  connection). Nothing in `tools.py` or `agent.py` needs to change —
  they only depend on this file's function signatures.
- **`tools.py` / `agent.py`** are the orchestration logic and don't know
  or care whether they're talking to SQLite or a real CRM API.

## Project Structure

```
crm-be-back-rate-agent/
├── run_demo.py              # entrypoint — python run_demo.py
├── seed_data.py              # demo member population + sample rates
├── src/
│   ├── models.py             # Member, RunReport dataclasses
│   ├── crm_mock.py           # SQLite-backed mock CRM (swap for real API)
│   ├── tools.py               # the six tools
│   └── agent.py               # BeBackRateAgent orchestrator
├── tests/
│   └── test_agent.py         # pytest suite, 11 tests
└── .github/workflows/tests.yml  # CI — runs pytest on every push
```

## Testing

```bash
pip install -r requirements-dev.txt
pytest -v
```

11 tests cover batch chunking, eligibility validation, a full successful
run, the retry-then-recover path, exhausting retries and logging a failed
batch without stopping the run, and rejecting an unknown rate. Batch
send success/failure is controlled by monkeypatching the mock CRM's
random call rather than relying on a fixed seed, so tests stay stable
even if the simulation's internals change.

## Sample Rates

Two example rates ship in `seed_data.py`'s `RATES` config — `Premier
Option One` and `Premier Option Two` — with their fee details. That's
the one spot to edit when wiring up real dropdown names.

---

*Portfolio proof of concept demonstrating tool-based agent architecture,
orchestration, and resilience design. Not a production deployment.*
