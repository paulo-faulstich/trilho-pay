"""Webhook signing and delivery.

Signature header:  Trilho-Signature: t=<unix seconds>,v1=<hex hmac-sha256>
Signed content:    "<t>.<raw request body>"

Delivery is at least once. A receiver should verify the signature, reject
timestamps older than five minutes, and treat the event id as the dedupe key.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable

from . import db, payments
from .events import event_json

# Wait before attempt 2, 3, ... 8. After the eighth attempt the delivery fails.
BACKOFF_SECONDS = [10, 60, 300, 1800, 7200, 21600, 43200]
MAX_ATTEMPTS = len(BACKOFF_SECONDS) + 1
TOLERANCE_SECONDS = 300
TIMEOUT_SECONDS = 5


def sign(secret: str, body: bytes, timestamp: int) -> str:
    mac = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={mac}"


def verify(secret: str, body: bytes, header: str, now_ts: int | None = None) -> bool:
    """What a receiver should run. Copy this into your integration."""
    try:
        parts = dict(part.split("=", 1) for part in header.split(","))
        timestamp = int(parts["t"])
        received = parts["v1"]
    except (KeyError, ValueError):
        return False
    now_ts = int(time.time()) if now_ts is None else now_ts
    if abs(now_ts - timestamp) > TOLERANCE_SECONDS:
        return False
    expected = sign(secret, body, timestamp).split("v1=")[1]
    return hmac.compare_digest(expected, received)


@dataclass
class SendResult:
    status_code: int | None
    error: str | None
    duration_ms: int

    @property
    def ok(self) -> bool:
        return self.status_code is not None and 200 <= self.status_code < 300


Sender = Callable[[str, bytes, dict[str, str]], SendResult]


def http_send(url: str, body: bytes, headers: dict[str, str]) -> SendResult:
    started = time.monotonic()
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            status, error = response.status, None
    except urllib.error.HTTPError as exc:
        status, error = exc.code, None
    except Exception as exc:  # connection refused, timeout, DNS
        status, error = None, f"{type(exc).__name__}: {exc}"[:300]
    return SendResult(status, error, int((time.monotonic() - started) * 1000))


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="milliseconds")


def deliver_due(
    conn: sqlite3.Connection,
    sender: Sender = http_send,
    now_dt: datetime | None = None,
    limit: int = 20,
) -> int:
    """Attempt every delivery that is due. Returns how many were attempted.

    The network call happens outside any transaction, so a slow receiver
    never holds the database write lock.
    """
    now_dt = now_dt or datetime.now(timezone.utc)
    due = conn.execute(
        """
        SELECT d.id, d.attempts, e.id AS event_id, e.type, e.data, e.created_at AS event_created,
               w.url, w.signing_secret
        FROM webhook_deliveries d
        JOIN events e ON e.id = d.event_id
        JOIN webhook_endpoints w ON w.id = d.endpoint_id
        WHERE d.status = 'pending' AND d.next_attempt_at <= ? AND w.deleted_at IS NULL
        ORDER BY d.seq LIMIT ?
        """,
        (_iso(now_dt), limit),
    ).fetchall()
    for row in due:
        payload = {
            "id": row["event_id"],
            "object": "event",
            "type": row["type"],
            "created_at": row["event_created"],
            "data": json.loads(row["data"]),
        }
        body = json.dumps(payload, separators=(",", ":")).encode()
        headers = {
            "Content-Type": "application/json",
            "User-Agent": "TrilhoPay-Webhooks/1",
            "Trilho-Signature": sign(row["signing_secret"], body, int(now_dt.timestamp())),
            "Trilho-Event-Id": row["event_id"],
        }
        result = sender(row["url"], body, headers)
        attempt = row["attempts"] + 1
        if result.ok:
            status, next_at = "succeeded", None
        elif attempt >= MAX_ATTEMPTS:
            status, next_at = "failed", None
        else:
            status = "pending"
            next_at = _iso(now_dt + timedelta(seconds=BACKOFF_SECONDS[attempt - 1]))
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "UPDATE webhook_deliveries SET status = ?, attempts = ?, next_attempt_at = ? WHERE id = ?",
            (status, attempt, next_at, row["id"]),
        )
        conn.execute(
            """
            INSERT INTO webhook_attempts (delivery_id, attempt, status_code, error, duration_ms, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (row["id"], attempt, result.status_code, result.error, result.duration_ms, _iso(now_dt)),
        )
        conn.execute("COMMIT")
    return len(due)


def delivery_json(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    attempts = conn.execute(
        "SELECT attempt, status_code, error, duration_ms, created_at FROM webhook_attempts "
        "WHERE delivery_id = ? ORDER BY attempt",
        (row["id"],),
    ).fetchall()
    return {
        "id": row["id"],
        "object": "webhook_delivery",
        "event": row["event_id"],
        "endpoint": row["endpoint_id"],
        "status": row["status"],
        "attempts": row["attempts"],
        "next_attempt_at": row["next_attempt_at"],
        "created_at": row["created_at"],
        "attempt_log": [dict(a) for a in attempts],
    }


def _in_transaction(conn: sqlite3.Connection, job: Callable[[sqlite3.Connection], int]) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        job(conn)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


class Worker(threading.Thread):
    """Sends due webhooks every second, resolves payments left in processing
    every 5 and settles due payments every 30. One thread is enough for a sandbox."""

    def __init__(self, interval: float = 1.0) -> None:
        super().__init__(daemon=True, name="webhook-worker")
        self.interval = interval
        self._halt = threading.Event()

    def run(self) -> None:
        conn = db.connect()
        db.init(conn)
        tick = 0
        try:
            while not self._halt.is_set():
                try:
                    deliver_due(conn)
                    if tick % 5 == 0:
                        _in_transaction(conn, payments.resolve_processing_due)
                    if tick % 30 == 0:
                        _in_transaction(conn, payments.settle_due)
                    tick += 1
                except sqlite3.OperationalError:
                    pass  # database busy; try again on the next tick
                self._halt.wait(self.interval)
        finally:
            conn.close()

    def stop(self) -> None:
        self._halt.set()


__all__ = ["sign", "verify", "deliver_due", "delivery_json", "Worker", "SendResult", "event_json"]
