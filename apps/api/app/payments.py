"""Payments and refunds. Every money movement goes through the ledger."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone

from . import events, ledger, processor
from .auth import Key
from .errors import ApiError, invalid, not_found
from .ids import new_id, now
from .money import MAX_AMOUNT, MIN_AMOUNT, looks_like_card_number, platform_fee

REFUNDABLE = ("succeeded", "partially_refunded")


def payment_json(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "object": "payment",
        "account": row["account_id"],
        "amount": row["amount"],
        "currency": row["currency"],
        "fee": row["fee"],
        "net": row["amount"] - row["fee"] if row["status"] != "failed" else 0,
        "amount_refunded": row["amount_refunded"],
        "status": row["status"],
        "payment_method": row["payment_method"],
        "decline_code": row["decline_code"],
        "description": row["description"],
        "metadata": json.loads(row["metadata"]),
        "created_at": row["created_at"],
    }


def refund_json(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "object": "refund",
        "payment": row["payment_id"],
        "amount": row["amount"],
        "reason": row["reason"],
        "created_by_key": row["created_by_key"],
        "created_at": row["created_at"],
    }


def _reject_card_data(fields: dict[str, str | None]) -> None:
    for param, value in fields.items():
        if value and looks_like_card_number(value):
            raise invalid(
                "card_data_not_accepted",
                "This looks like a card number. Trilho Pay never accepts card data. "
                "Send a test payment method token such as pm_test_approved.",
                param,
            )


def create_payment(
    conn: sqlite3.Connection,
    key: Key,
    *,
    account: str,
    amount: int,
    currency: str,
    payment_method: str,
    description: str | None,
    metadata: dict[str, str],
) -> tuple[int, dict]:
    if currency != "usd":
        raise invalid("unsupported_currency", "Only usd is supported in the sandbox.", "currency")
    if not MIN_AMOUNT <= amount <= MAX_AMOUNT:
        raise invalid(
            "amount_out_of_range",
            f"Amount is in cents and must be between {MIN_AMOUNT} and {MAX_AMOUNT}.",
            "amount",
        )
    _reject_card_data(
        {"payment_method": payment_method, "description": description}
        | {f"metadata.{k}": v for k, v in metadata.items()}
    )
    outcome = processor.authorize(payment_method)
    if outcome is None:
        raise invalid(
            "unknown_payment_method",
            "Unknown test payment method. Use one of: " + ", ".join(sorted(processor.OUTCOMES)),
            "payment_method",
        )
    if conn.execute("SELECT 1 FROM accounts WHERE id = ?", (account,)).fetchone() is None:
        raise not_found("account", account)

    payment_id = new_id("pay")
    fee = platform_fee(amount) if outcome.status != "failed" else 0
    conn.execute(
        """
        INSERT INTO payments (id, account_id, amount, currency, fee, status, payment_method,
                              decline_code, description, metadata, created_by_key, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            payment_id, account, amount, currency, fee, outcome.status, payment_method,
            outcome.decline_code, description, json.dumps(metadata), key.id, now(),
        ),
    )
    if outcome.status == "succeeded":
        ledger.post(
            conn,
            "payment",
            payment_id,
            [
                (ledger.CUSTOMER_FUNDS, "debit", amount),
                (ledger.PLATFORM_FEES, "credit", fee),
                (ledger.merchant_pending(account), "credit", amount - fee),
            ],
        )
    body = payment_json(conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)).fetchone())
    if outcome.status != "processing":
        events.emit(conn, f"payment.{outcome.status}", body)
    if outcome.status == "failed":
        # A decline is a result, not a malformed request: it is recorded and replayable.
        return 402, {
            "error": {
                "type": "payment_error",
                "code": outcome.decline_code,
                "message": "The payment was declined by the simulated processor.",
                "param": "payment_method",
                "payment": body,
            }
        }
    return 201, body


def _refunded_by_key_last_day(conn: sqlite3.Connection, key_id: str) -> int:
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(timespec="milliseconds")
    row = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) AS total FROM refunds WHERE created_by_key = ? AND created_at >= ?",
        (key_id, since),
    ).fetchone()
    return int(row["total"])


def create_refund(
    conn: sqlite3.Connection,
    key: Key,
    *,
    payment: str,
    amount: int | None,
    reason: str | None,
) -> tuple[int, dict]:
    row = conn.execute("SELECT * FROM payments WHERE id = ?", (payment,)).fetchone()
    if row is None:
        raise not_found("payment", payment)
    if row["status"] not in REFUNDABLE:
        raise invalid(
            "payment_not_refundable",
            f"A payment with status {row['status']} cannot be refunded.",
            "payment",
        )
    remaining = row["amount"] - row["amount_refunded"]
    if amount is None:
        amount = remaining
    if amount <= 0:
        raise invalid("amount_out_of_range", "Refund amount must be positive.", "amount")
    if amount > remaining:
        raise invalid(
            "refund_exceeds_payment",
            f"Only {remaining} cents of this payment are left to refund.",
            "amount",
        )

    # Money limits live on the key, checked here against stored refunds.
    # Splitting one refund into several does not get around the daily limit.
    if key.refund_limit_per_action is not None and amount > key.refund_limit_per_action:
        raise ApiError(
            403, "limit_error", "refund_limit_per_action",
            f"This key can refund at most {key.refund_limit_per_action} cents per refund. "
            "A person has to approve this one.",
            "amount",
        )
    if key.refund_limit_per_day is not None:
        used = _refunded_by_key_last_day(conn, key.id)
        if used + amount > key.refund_limit_per_day:
            raise ApiError(
                403, "limit_error", "refund_limit_per_day",
                f"This key can refund at most {key.refund_limit_per_day} cents in 24 hours "
                f"and has already refunded {used}. A person has to approve this one.",
                "amount",
            )

    refund_id = new_id("re")
    conn.execute(
        "INSERT INTO refunds (id, payment_id, amount, reason, created_by_key, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (refund_id, payment, amount, reason, key.id, now()),
    )
    refunded = row["amount_refunded"] + amount
    status = "refunded" if refunded == row["amount"] else "partially_refunded"
    conn.execute(
        "UPDATE payments SET amount_refunded = ?, status = ? WHERE id = ?",
        (refunded, status, payment),
    )
    # The merchant returns the full amount. The platform fee is not returned,
    # so a merchant balance can go negative; it is recovered from later payments.
    ledger.post(
        conn,
        "refund",
        refund_id,
        [
            (ledger.merchant_pending(row["account_id"]), "debit", amount),
            (ledger.CUSTOMER_FUNDS, "credit", amount),
        ],
    )
    body = refund_json(conn.execute("SELECT * FROM refunds WHERE id = ?", (refund_id,)).fetchone())
    events.emit(conn, "refund.created", body)
    return 201, body
