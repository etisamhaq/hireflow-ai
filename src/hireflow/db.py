"""A small SQLite database for the simulated outside world.

Temporal keeps the state of every hiring process. This database only plays the systems a real
company would call: email, calendars, the HR system, IT accounts, laptop orders. It also keeps
job specs, an audit log of every AI call, and switches to simulate failures.
"""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

from hireflow.config import get_settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    spec TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS emails (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    to_addr TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    action TEXT,
    done INTEGER NOT NULL DEFAULT 0,
    -- Set by the activity, so a retried activity does not send the same email twice.
    idempotency_key TEXT UNIQUE,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bookings (
    booking_id TEXT PRIMARY KEY,
    interviewer TEXT NOT NULL,
    slot TEXT NOT NULL,
    candidate_id TEXT NOT NULL,
    UNIQUE (interviewer, slot)
);
CREATE TABLE IF NOT EXISTS accounts (
    work_email TEXT PRIMARY KEY,
    candidate_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS hr_records (
    candidate_id TEXT PRIMARY KEY,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS laptop_orders (
    order_id TEXT PRIMARY KEY,
    candidate_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS faults (
    name TEXT PRIMARY KEY,
    enabled INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    activity TEXT NOT NULL,
    workflow_id TEXT,
    attempt INTEGER,
    duration_ms INTEGER,
    outcome TEXT NOT NULL,
    detail TEXT
);
"""

FAULTS = {
    "groq_down": "Groq fails, so every AI call falls back to Cloudflare",
    "calendar_conflict": "The next interview booking fails (the saga cancels the others)",
    "background_check_fails": "Background checks report a problem",
    "laptop_out_of_stock": "Laptop orders fail during onboarding (the saga undoes earlier steps)",
}


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = get_settings().database_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def fault(name: str) -> bool:
    with connect() as db:
        row = db.execute("SELECT enabled FROM faults WHERE name = ?", (name,)).fetchone()
        return bool(row and row["enabled"])


def set_fault(name: str, enabled: bool) -> None:
    if name not in FAULTS:
        raise KeyError(name)
    with connect() as db:
        db.execute(
            "INSERT INTO faults (name, enabled) VALUES (?, ?) "
            "ON CONFLICT (name) DO UPDATE SET enabled = excluded.enabled",
            (name, int(enabled)),
        )


def list_faults() -> list[dict]:
    with connect() as db:
        rows = {r["name"]: bool(r["enabled"]) for r in db.execute("SELECT * FROM faults")}
    return [{"name": n, "description": d, "enabled": rows.get(n, False)} for n, d in FAULTS.items()]


def audit(activity: str, workflow_id: str | None, attempt: int, duration_ms: int,
          outcome: str, detail: dict | None = None) -> None:
    with connect() as db:
        db.execute(
            "INSERT INTO audit (at, activity, workflow_id, attempt, duration_ms, outcome, detail)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (now(), activity, workflow_id, attempt, duration_ms, outcome,
             json.dumps(detail) if detail else None),
        )
