"""Payments and refunds. Every money movement goes through the ledger."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone

from . import events, ledger, onboarding, processor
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
        "approval": row["approval_id"],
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
    account_row = conn.execute("SELECT * FROM accounts WHERE id = ?", (account,)).fetchone()
    if account_row is None:
        raise not_found("account", account)
    onboarding.check_can_take_payment(conn, account_row, amount)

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
        _post_payment(conn, payment_id, account, amount, fee)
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


def _post_payment(conn: sqlite3.Connection, payment_id: str, account: str, amount: int, fee: int) -> None:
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


# ---------------------------------------------------------------- payments left in processing

# How long the simulated processor takes to answer a payment it left in processing.
PROCESSING_DELAY = timedelta(seconds=int(os.environ.get("TRILHO_PROCESSING_SECONDS", "30")))
RESOLUTIONS = ("succeeded", "failed")


def resolve_payment(conn: sqlite3.Connection, payment_id: str, outcome: str) -> dict:
    """Give a payment in processing its final status.

    No money moves while a payment is processing. If it succeeds, the ledger
    lines are written now; if it fails, the fee is dropped and nothing is
    written. Either way an event goes out, so an integration that waits for
    the webhook learns the result without polling.
    """
    if outcome not in RESOLUTIONS:
        raise invalid("unknown_outcome", "outcome is succeeded or failed.", "outcome")
    row = conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)).fetchone()
    if row is None:
        raise not_found("payment", payment_id)
    if row["status"] != "processing":
        raise invalid(
            "payment_not_processing",
            f"This payment is {row['status']}. Only a payment in processing can be resolved.",
            "id",
        )
    if outcome == "succeeded":
        conn.execute("UPDATE payments SET status = 'succeeded' WHERE id = ?", (payment_id,))
        _post_payment(conn, payment_id, row["account_id"], row["amount"], row["fee"])
    else:
        conn.execute(
            "UPDATE payments SET status = 'failed', fee = 0, decline_code = 'processing_failed' WHERE id = ?",
            (payment_id,),
        )
    body = payment_json(conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)).fetchone())
    events.emit(conn, f"payment.{outcome}", body)
    return body


def resolve_processing_due(conn: sqlite3.Connection, now_dt: datetime | None = None) -> int:
    """The simulated processor answers: every payment processing for longer than the delay succeeds."""
    now_dt = now_dt or datetime.now(timezone.utc)
    cutoff = (now_dt - PROCESSING_DELAY).isoformat(timespec="milliseconds")
    due = conn.execute(
        "SELECT id FROM payments WHERE status = 'processing' AND created_at <= ? ORDER BY seq", (cutoff,)
    ).fetchall()
    for row in due:
        resolve_payment(conn, row["id"], "succeeded")
    return len(due)


def _refunded_by_key_last_day(conn: sqlite3.Connection, key_id: str) -> int:
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(timespec="milliseconds")
    row = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) AS total FROM refunds "
        "WHERE created_by_key = ? AND created_at >= ? AND approval_id IS NULL",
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
    note: str | None = None,
    approval_id: str | None = None,
) -> tuple[int, dict]:
    """`approval_id` is set when a person approved this refund: limits no longer apply."""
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
    # Over a limit, the refund is not refused: it waits for a person.
    if approval_id is None:
        why = None
        if key.refund_limit_per_action is not None and amount > key.refund_limit_per_action:
            why = f"Over this key's limit of {key.refund_limit_per_action} cents per refund."
        elif key.refund_limit_per_day is not None:
            used = _refunded_by_key_last_day(conn, key.id)
            if used + amount > key.refund_limit_per_day:
                why = (
                    f"Over this key's limit of {key.refund_limit_per_day} cents in 24 hours. "
                    f"It has already refunded {used}."
                )
        if why:
            return request_approval(
                conn, key, "refund", why, {"payment": payment, "amount": amount, "reason": reason}, note
            )

    # Before settlement the money is still pending; after it, it is available.
    merchant_side = ledger.merchant_available if row["settled_at"] else ledger.merchant_pending
    refund_id = new_id("re")
    conn.execute(
        "INSERT INTO refunds (id, payment_id, amount, reason, created_by_key, created_at, approval_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (refund_id, payment, amount, reason, key.id, now(), approval_id),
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

    Runs two days after the payment, or later for a riskier tier. Each payment settles exactly once. If
    refunds already took more than the merchant's share (the fee is not
    returned), the shortfall moves too, so pending ends at zero for it.
    """
    now_dt = now_dt or datetime.now(timezone.utc)
    candidates = conn.execute(
        """
        SELECT p.id, p.account_id, p.amount, p.fee, p.amount_refunded, p.created_at, a.risk_tier
        FROM payments p JOIN accounts a ON a.id = p.account_id
        WHERE p.settled_at IS NULL AND p.created_at <= ?
          AND p.status IN ('succeeded', 'partially_refunded', 'refunded')
        ORDER BY p.seq
        """,
        ((now_dt - SETTLEMENT_DELAY).isoformat(timespec="milliseconds"),),
    ).fetchall()
    # A riskier tier waits longer before its money becomes available.
    due = [
        row for row in candidates
        if datetime.fromisoformat(row["created_at"])
        <= now_dt - timedelta(days=onboarding.TIERS[row["risk_tier"] or "standard"]["settlement_days"])
    ]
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
        "approval": row["approval_id"],
        "created_by_key": row["created_by_key"],
        "created_at": row["created_at"],
    }


def create_payout(
    conn: sqlite3.Connection,
    key: Key,
    *,
    account: str,
    amount: int | None,
    note: str | None = None,
    approval_id: str | None = None,
) -> tuple[int, dict]:
    """Send an account's available balance to its bank. The bank is simulated,
    so a payout is paid as soon as it is created. A restricted key never sends
    one alone: its request waits for a person."""
    account_row = conn.execute("SELECT * FROM accounts WHERE id = ?", (account,)).fetchone()
    if account_row is None:
        raise not_found("account", account)
    if onboarding.status_of(account_row) != "active":
        raise ApiError(
            403, "account_error", "account_not_verified",
            f"This account is {onboarding.status_of(account_row)}. Payouts wait until it is verified.", "account",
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
    if key.kind != "secret" and approval_id is None:
        return request_approval(
            conn, key, "payout", "Payouts always need a person.", {"account": account, "amount": amount}, note
        )
    payout_id = new_id("po")
    conn.execute(
        "INSERT INTO payouts (id, account_id, amount, status, created_by_key, created_at, approval_id) "
        "VALUES (?, ?, ?, 'paid', ?, ?, ?)",
        (payout_id, account, amount, key.id, now(), approval_id),
    )
    ledger.post(
        conn, "payout", payout_id,
        [(ledger.merchant_available(account), "debit", amount), (ledger.BANK_PAYOUTS, "credit", amount)],
    )
    body = payout_json(conn.execute("SELECT * FROM payouts WHERE id = ?", (payout_id,)).fetchone())
    events.emit(conn, "payout.paid", body)
    return 201, body


# ---------------------------------------------------------------- approvals

def approval_json(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "object": "approval_request",
        "kind": row["kind"],
        "status": row["status"],
        "why": row["why"],
        "params": json.loads(row["params"]),
        "note": row["note"],
        "requested_by_key": row["requested_by_key"],
        "decided_by_key": row["decided_by_key"],
        "decided_at": row["decided_at"],
        "result": row["result_id"],
        "created_at": row["created_at"],
    }


def request_approval(
    conn: sqlite3.Connection, key: Key, kind: str, why: str, params: dict, note: str | None
) -> tuple[int, dict]:
    """Record what the key asked for. Nothing moves until a person approves.

    An identical request that is still waiting is returned instead of queued
    twice, so an agent that asks again does not flood the queue.
    """
    encoded = json.dumps(params, sort_keys=True)
    existing = conn.execute(
        "SELECT * FROM approvals WHERE status = 'pending' AND kind = ? AND params = ? AND requested_by_key = ?",
        (kind, encoded, key.id),
    ).fetchone()
    if existing is not None:
        return 202, approval_json(existing)
    approval_id = new_id("apr")
    conn.execute(
        """
        INSERT INTO approvals (id, kind, status, why, params, note, requested_by_key, created_at)
        VALUES (?, ?, 'pending', ?, ?, ?, ?, ?)
        """,
        (approval_id, kind, why, encoded, (note or None), key.id, now()),
    )
    body = approval_json(conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone())
    events.emit(conn, "approval.requested", body)
    return 202, body


def decide_approval(conn: sqlite3.Connection, decider: Key, requester: Key, approval_id: str, approve: bool) -> dict:
    row = conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
    if row is None:
        raise not_found("approval request", approval_id)
    if row["status"] != "pending":
        raise invalid("already_decided", f"This request was already {row['status']}.", "id")
    result_id = None
    if approve:
        # Runs the same code path as a direct call, as the key that asked, with
        # every other check still on. If it no longer holds (the balance moved,
        # the payment was refunded meanwhile), the error surfaces and the
        # request stays pending.
        params = json.loads(row["params"])
        if row["kind"] == "refund":
            _, result = create_refund(conn, requester, approval_id=approval_id, **params)
        else:
            _, result = create_payout(conn, requester, approval_id=approval_id, **params)
        result_id = result["id"]
    conn.execute(
        "UPDATE approvals SET status = ?, decided_by_key = ?, decided_at = ?, result_id = ? WHERE id = ?",
        ("approved" if approve else "rejected", decider.id, now(), result_id, approval_id),
    )
    body = approval_json(conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone())
    events.emit(conn, "approval.approved" if approve else "approval.rejected", body)
    return body
