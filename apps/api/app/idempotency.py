"""Idempotency for POST requests.

Same key and same body: the stored response is returned and nothing runs
again. Same key and a different body: 409. Keys expire after 24 hours.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone

from .errors import ApiError, invalid
from .ids import now

TTL = timedelta(hours=24)


def request_hash(path: str, body: dict) -> str:
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(f"{path}\n{canonical}".encode()).hexdigest()


def require_key(header: str | None) -> str:
    if not header:
        raise invalid(
            "idempotency_key_required",
            "POST requests that move money need an Idempotency-Key header.",
            "Idempotency-Key",
        )
    if len(header) > 255:
        raise invalid("idempotency_key_too_long", "Idempotency-Key is limited to 255 characters.")
    return header


def lookup(
    conn: sqlite3.Connection, api_key_id: str, idem_key: str, req_hash: str
) -> tuple[int, dict] | None:
    row = conn.execute(
        "SELECT * FROM idempotency_keys WHERE api_key_id = ? AND idempotency_key = ?",
        (api_key_id, idem_key),
    ).fetchone()
    if row is None:
        return None
    created = datetime.fromisoformat(row["created_at"])
    if datetime.now(timezone.utc) - created > TTL:
        conn.execute(
            "DELETE FROM idempotency_keys WHERE api_key_id = ? AND idempotency_key = ?",
            (api_key_id, idem_key),
        )
        return None
    if row["request_hash"] != req_hash:
        raise ApiError(
            409, "idempotency_error", "idempotency_key_reused",
            "This Idempotency-Key was already used with a different request body.",
            "Idempotency-Key",
        )
    return int(row["response_status"]), json.loads(row["response_body"])


def store(
    conn: sqlite3.Connection,
    api_key_id: str,
    idem_key: str,
    req_hash: str,
    status: int,
    body: dict,
) -> None:
    conn.execute(
        """
        INSERT INTO idempotency_keys
            (api_key_id, idempotency_key, request_hash, response_status, response_body, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (api_key_id, idem_key, req_hash, status, json.dumps(body), now()),
    )
