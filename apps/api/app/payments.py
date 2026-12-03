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
        "settled_at": row["settled_at"],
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

    # Before settlement the money is still pending; after it, it is available.
    merchant_side = ledger.merchant_available if row["settled_at"] else ledger.merchant_pending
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
            (merchant_side(row["account_id"]), "debit", amount),
            (ledger.CUSTOMER_FUNDS, "credit", amount),
        ],
    )
    body = refund_json(conn.execute("SELECT * FROM refunds WHERE id = ?", (refund_id,)).fetchone())
    events.emit(conn, "refund.created", body)
    return 201, body


# ---------------------------------------------------------------- settlement

SETTLEMENT_DELAY = timedelta(days=2)


def settle_due(conn: sqlite3.Connection, now_dt: datetime | None = None) -> int:
    """Move what each payment still owes its merchant from pending to available.

    Runs two days after the payment. Each payment settles exactly once. If
    refunds already took more than the merchant's share (the fee is not
    returned), the shortfall moves too, so pending ends at zero for it.
    """
    now_dt = now_dt or datetime.now(timezone.utc)
    cutoff = (now_dt - SETTLEMENT_DELAY).isoformat(timespec="milliseconds")
    due = conn.execute(
        """
        SELECT id, account_id, amount, fee, amount_refunded FROM payments
        WHERE settled_at IS NULL AND created_at <= ?
          AND status IN ('succeeded', 'partially_refunded', 'refunded')
        ORDER BY seq
        """,
        (cutoff,),
    ).fetchall()
    stamp = now_dt.isoformat(timespec="milliseconds")
    for row in due:
        owed = row["amount"] - row["fee"] - row["amount_refunded"]
        pending = ledger.merchant_pending(row["account_id"])
        available = ledger.merchant_available(row["account_id"])
        if owed > 0:
            ledger.post(conn, "settlement", row["id"], [(pending, "debit", owed), (available, "credit", owed)])
        elif owed < 0:
            ledger.post(conn, "settlement", row["id"], [(available, "debit", -owed), (pending, "credit", -owed)])
        conn.execute("UPDATE payments SET settled_at = ? WHERE id = ?", (stamp, row["id"]))
    return len(due)


# ---------------------------------------------------------------- payouts

def payout_json(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "object": "payout",
        "account": row["account_id"],
        "amount": row["amount"],
        "status": row["status"],
        "created_by_key": row["created_by_key"],
        "created_at": row["created_at"],
    }


def create_payout(conn: sqlite3.Connection, key: Key, *, account: str, amount: int | None) -> tuple[int, dict]:
    """Send an account's available balance to its bank. The bank is simulated,
    so a payout is paid as soon as it is created."""
    if conn.execute("SELECT 1 FROM accounts WHERE id = ?", (account,)).fetchone() is None:
        raise not_found("account", account)
    if key.kind != "secret":
        raise ApiError(
            403, "limit_error", "payout_needs_approval",
            "A restricted key cannot send a payout on its own. A person has to approve it.",
        )
    available = ledger.credit_balance(conn, ledger.merchant_available(account))
    if amount is None:
        amount = available
    if amount <= 0:
        raise invalid("nothing_to_pay_out", "This account has no available balance to pay out.", "amount")
    if amount > available:
        raise invalid(
            "insufficient_balance",
            f"Only {available} cents are available. Pending funds cannot be paid out yet.",
            "amount",
        )
    payout_id = new_id("po")
    conn.execute(
        "INSERT INTO payouts (id, account_id, amount, status, created_by_key, created_at) VALUES (?, ?, ?, 'paid', ?, ?)",
        (payout_id, account, amount, key.id, now()),
    )
    ledger.post(
        conn, "payout", payout_id,
        [(ledger.merchant_available(account), "debit", amount), (ledger.BANK_PAYOUTS, "credit", amount)],
    )
    body = payout_json(conn.execute("SELECT * FROM payouts WHERE id = ?", (payout_id,)).fetchone())
    events.emit(conn, "payout.paid", body)
    return 201, body
