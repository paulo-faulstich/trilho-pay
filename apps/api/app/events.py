"""Events and the webhook outbox.

An event is written in the same transaction as the change it describes, along
with one pending delivery per subscribed endpoint. If the change rolls back,
so do the event and its deliveries. If it commits, delivery is guaranteed to
be attempted. Nothing is sent from inside a request.
"""

from __future__ import annotations

import json
import sqlite3

from .ids import new_id, now

EVENT_TYPES = {
    "account.created",
    "account.updated",
    "payment.succeeded",
    "payment.failed",
    "refund.created",
    "payout.paid",
    "approval.requested",
    "approval.approved",
    "approval.rejected",
}


def event_json(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "object": "event",
        "type": row["type"],
        "created_at": row["created_at"],
        "data": json.loads(row["data"]),
    }


def emit(conn: sqlite3.Connection, type_: str, resource: dict) -> str:
    assert type_ in EVENT_TYPES, type_
    event_id = new_id("evt")
    created = now()
    conn.execute(
        "INSERT INTO events (id, type, resource_id, data, created_at) VALUES (?, ?, ?, ?, ?)",
        (event_id, type_, resource["id"], json.dumps(resource), created),
    )
    endpoints = conn.execute(
        "SELECT id, enabled_events FROM webhook_endpoints WHERE deleted_at IS NULL"
    ).fetchall()
    for endpoint in endpoints:
        enabled = json.loads(endpoint["enabled_events"])
        if "*" in enabled or type_ in enabled:
            conn.execute(
                """
                INSERT INTO webhook_deliveries (id, event_id, endpoint_id, status, next_attempt_at, created_at)
                VALUES (?, ?, ?, 'pending', ?, ?)
                """,
                (new_id("whd"), event_id, endpoint["id"], created, created),
            )
    return event_id
