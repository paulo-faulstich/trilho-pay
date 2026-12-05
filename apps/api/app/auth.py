"""API keys.

Two kinds. A secret key can do everything. A restricted key carries scopes and
money limits, and can never manage keys. Keys are shown once and stored hashed.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
from dataclasses import dataclass

from .errors import ApiError
from . import versions
from .ids import new_id, now

SCOPES = {
    "accounts:read",
    "payments:read",
    "payments:write",
    "refunds:write",
    "payouts:read",
    "payouts:request",
}


@dataclass(frozen=True)
class Key:
    id: str
    kind: str
    name: str
    scopes: frozenset[str]
    refund_limit_per_action: int | None
    refund_limit_per_day: int | None
    api_version: str | None = None

    def allows(self, scope: str) -> bool:
        return self.kind == "secret" or scope in self.scopes


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def create_key(
    conn: sqlite3.Connection,
    kind: str,
    name: str,
    scopes: list[str] | None = None,
    refund_limit_per_action: int | None = None,
    refund_limit_per_day: int | None = None,
    api_version: str | None = None,
) -> tuple[dict, str]:
    """Returns the public record and the raw key. The raw key is not stored."""
    prefix = "tp_test_sk_" if kind == "secret" else "tp_test_rk_"
    raw = prefix + secrets.token_urlsafe(24)
    key_id = new_id("key")
    conn.execute(
        """
        INSERT INTO api_keys (id, kind, name, key_hash, last4, scopes,
                              refund_limit_per_action, refund_limit_per_day, created_at, api_version)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            key_id,
            kind,
            name,
            _hash(raw),
            raw[-4:],
            json.dumps(sorted(scopes or [])),
            refund_limit_per_action,
            refund_limit_per_day,
            now(),
            versions.check(api_version) if api_version else versions.CURRENT,
        ),
    )
    return public(conn.execute("SELECT * FROM api_keys WHERE id = ?", (key_id,)).fetchone()), raw


def public(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "object": "api_key",
        "kind": row["kind"],
        "name": row["name"],
        "last4": row["last4"],
        "scopes": json.loads(row["scopes"]),
        "refund_limit_per_action": row["refund_limit_per_action"],
        "refund_limit_per_day": row["refund_limit_per_day"],
        "api_version": row["api_version"] or versions.VERSIONS[0],
        "created_at": row["created_at"],
        "revoked_at": row["revoked_at"],
    }


def authenticate(conn: sqlite3.Connection, authorization: str | None) -> Key:
    if not authorization or not authorization.startswith("Bearer "):
        raise ApiError(
            401, "authentication_error", "missing_key",
            "Send your API key as: Authorization: Bearer tp_test_...",
        )
    raw = authorization[len("Bearer "):].strip()
    row = conn.execute("SELECT * FROM api_keys WHERE key_hash = ?", (_hash(raw),)).fetchone()
    if row is None:
        raise ApiError(401, "authentication_error", "invalid_key", "This API key does not exist.")
    if row["revoked_at"] is not None:
        raise ApiError(401, "authentication_error", "revoked_key", "This API key was revoked.")
    return _key(row)


def _key(row: sqlite3.Row) -> Key:
    return Key(
        id=row["id"],
        kind=row["kind"],
        name=row["name"],
        scopes=frozenset(json.loads(row["scopes"])),
        refund_limit_per_action=row["refund_limit_per_action"],
        refund_limit_per_day=row["refund_limit_per_day"],
        api_version=row["api_version"],
    )


def key_by_id(conn: sqlite3.Connection, key_id: str) -> Key:
    row = conn.execute("SELECT * FROM api_keys WHERE id = ?", (key_id,)).fetchone()
    return _key(row)


def require(key: Key, scope: str) -> None:
    if not key.allows(scope):
        raise ApiError(
            403, "permission_error", "missing_scope",
            f"This key does not have the {scope} scope.",
        )


def require_secret(key: Key) -> None:
    if key.kind != "secret":
        raise ApiError(
            403, "permission_error", "secret_key_required",
            "Only a secret key can manage API keys.",
        )
