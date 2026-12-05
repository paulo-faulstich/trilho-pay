"""SQLite storage. Plain SQL on purpose: the ledger should be readable."""

from __future__ import annotations

import os
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS api_keys (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('secret', 'restricted')),
    name TEXT NOT NULL,
    key_hash TEXT NOT NULL UNIQUE,
    last4 TEXT NOT NULL,
    scopes TEXT NOT NULL,
    refund_limit_per_action INTEGER,
    refund_limit_per_day INTEGER,
    created_at TEXT NOT NULL,
    revoked_at TEXT
);

CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS payments (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    account_id TEXT NOT NULL REFERENCES accounts(id),
    amount INTEGER NOT NULL CHECK (amount > 0),
    currency TEXT NOT NULL,
    fee INTEGER NOT NULL,
    amount_refunded INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    payment_method TEXT NOT NULL,
    decline_code TEXT,
    description TEXT,
    metadata TEXT NOT NULL DEFAULT '{}',
    created_by_key TEXT NOT NULL REFERENCES api_keys(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS refunds (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    payment_id TEXT NOT NULL REFERENCES payments(id),
    amount INTEGER NOT NULL CHECK (amount > 0),
    reason TEXT,
    created_by_key TEXT NOT NULL REFERENCES api_keys(id),
    created_at TEXT NOT NULL
);

-- Double entry. An entry is one business event; its lines must balance.
CREATE TABLE IF NOT EXISTS ledger_entries (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    reference_id TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ledger_lines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id TEXT NOT NULL REFERENCES ledger_entries(id),
    ledger_account TEXT NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('debit', 'credit')),
    amount INTEGER NOT NULL CHECK (amount > 0)
);
CREATE INDEX IF NOT EXISTS ledger_lines_account ON ledger_lines(ledger_account);

CREATE TABLE IF NOT EXISTS idempotency_keys (
    api_key_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    response_status INTEGER NOT NULL,
    response_body TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (api_key_id, idempotency_key)
);
-- Every state change is recorded as an event, in the same transaction as the change.
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    type TEXT NOT NULL,
    resource_id TEXT NOT NULL,
    data TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS webhook_endpoints (
    id TEXT PRIMARY KEY,
    url TEXT NOT NULL,
    signing_secret TEXT NOT NULL,
    enabled_events TEXT NOT NULL,
    created_at TEXT NOT NULL,
    deleted_at TEXT
);

-- One row per event and endpoint. Written with the event: a transactional outbox.
CREATE TABLE IF NOT EXISTS webhook_deliveries (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    event_id TEXT NOT NULL REFERENCES events(id),
    endpoint_id TEXT NOT NULL REFERENCES webhook_endpoints(id),
    status TEXT NOT NULL CHECK (status IN ('pending', 'succeeded', 'failed')),
    attempts INTEGER NOT NULL DEFAULT 0,
    next_attempt_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS webhook_deliveries_due ON webhook_deliveries(status, next_attempt_at);

CREATE TABLE IF NOT EXISTS webhook_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    delivery_id TEXT NOT NULL REFERENCES webhook_deliveries(id),
    attempt INTEGER NOT NULL,
    status_code INTEGER,
    error TEXT,
    duration_ms INTEGER NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS payouts (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    account_id TEXT NOT NULL REFERENCES accounts(id),
    amount INTEGER NOT NULL CHECK (amount > 0),
    status TEXT NOT NULL,
    created_by_key TEXT NOT NULL REFERENCES api_keys(id),
    created_at TEXT NOT NULL
);

-- What a restricted key asked for and may not do alone. A person decides.
CREATE TABLE IF NOT EXISTS approvals (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL CHECK (kind IN ('refund', 'payout')),
    status TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'rejected')),
    why TEXT NOT NULL,
    params TEXT NOT NULL,
    note TEXT,
    requested_by_key TEXT NOT NULL REFERENCES api_keys(id),
    decided_by_key TEXT REFERENCES api_keys(id),
    decided_at TEXT,
    result_id TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS request_logs (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    method TEXT NOT NULL,
    path TEXT NOT NULL,
    status INTEGER NOT NULL,
    api_key_id TEXT,
    idempotency_key TEXT,
    replayed INTEGER NOT NULL DEFAULT 0,
    resource_id TEXT,
    request_body TEXT,
    duration_ms INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS request_logs_resource ON request_logs(resource_id);

CREATE TABLE IF NOT EXISTS agent_runs (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    api_key_id TEXT NOT NULL,
    task TEXT NOT NULL,
    model TEXT,
    summary TEXT,
    status TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT
);
"""


def db_path() -> str:
    return os.environ.get("TRILHO_DB", "trilho_pay.db")


def connect(path: str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(path or db_path(), isolation_level=None, check_same_thread=False, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


# Columns added after the first version. CREATE TABLE IF NOT EXISTS does not
# touch a table that already exists, so older databases get them here.
ADDED_COLUMNS = [
    ("payments", "settled_at", "TEXT"),
    ("refunds", "approval_id", "TEXT"),
    ("payouts", "approval_id", "TEXT"),
    ("request_logs", "run_id", "TEXT"),
    ("accounts", "status", "TEXT"),
    ("accounts", "risk_tier", "TEXT"),
    ("accounts", "flow", "TEXT"),
    ("accounts", "onboarding", "TEXT"),
    ("accounts", "verified_at", "TEXT"),
    ("api_keys", "api_version", "TEXT"),
    ("request_logs", "api_version", "TEXT"),
]


def init(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    for table, column, kind in ADDED_COLUMNS:
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        if column not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
