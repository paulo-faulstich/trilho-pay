"""Merchant onboarding and risk tiers.

Every check here is simulated. It reads the details a merchant typed in and
applies fixed rules; nothing is verified against a registry, a bureau or a
document, and no real identity data is collected. What is real is the
consequence: the tier sets what the account may do, and the API enforces it.

    standard     payments up to $5,000.00, settles in 2 days
    review       payments up to $1,000.00, settles in 4 days, a person decides
    restricted   no payments, no payouts

An account can be created in one of two onboarding flows:

    upfront      nothing moves until the details are in and the account is verified
    pay_first    payments are accepted at once, up to $500.00 in total, and
                 payouts wait until the account is verified
"""

from __future__ import annotations

import json
import sqlite3

from . import events
from .errors import invalid, not_found
from .ids import now

TIERS = {
    "standard": {"max_payment": 500_000, "settlement_days": 2},
    "review": {"max_payment": 100_000, "settlement_days": 4},
    "restricted": {"max_payment": 0, "settlement_days": 7},
}
PAY_FIRST_CAP = 50_000
FLOWS = ("upfront", "pay_first")
BUSINESS_TYPES = ("fitness_studio", "wellness", "sports_club", "education", "retail", "gambling", "other")
NOT_SERVED = {"gambling"}


def status_of(row: sqlite3.Row) -> str:
    return row["status"] or "active"       # accounts from before onboarding existed


def tier_of(row: sqlite3.Row) -> str:
    return row["risk_tier"] or "standard"


def account_json(row: sqlite3.Row) -> dict:
    tier = tier_of(row)
    details = json.loads(row["onboarding"]) if row["onboarding"] else None
    return {
        "id": row["id"],
        "object": "account",
        "name": row["name"],
        "status": status_of(row),
        "risk_tier": tier,
        "flow": row["flow"],
        "limits": {
            "max_payment": TIERS[tier]["max_payment"],
            "settlement_days": TIERS[tier]["settlement_days"],
            "unverified_volume_cap": PAY_FIRST_CAP if status_of(row) == "onboarding" and row["flow"] == "pay_first" else None,
        },
        "onboarding": details,
        "verified_at": row["verified_at"],
        "created_at": row["created_at"],
    }


def run_checks(details: dict) -> tuple[str, list[dict]]:
    """Simulated verification. Returns the tier and each check with its outcome."""
    checks = []

    def add(name: str, outcome: str, note: str) -> None:
        checks.append({"check": name, "outcome": outcome, "note": note})

    if details["business_type"] in NOT_SERVED:
        add("Business type", "fail", "Trilho Pay does not serve this kind of business.")
    else:
        add("Business type", "pass", "A kind of business the platform serves.")
    if details["expected_monthly_volume"] > 5_000_000:
        add("Expected volume", "flag", "Over $50,000.00 a month. A person looks at accounts this size.")
    else:
        add("Expected volume", "pass", "Within what is approved automatically.")
    if details["years_operating"] < 1 and details["sells_prepaid"]:
        add("Prepaid sales", "flag", "A new business selling passes paid in advance carries refund risk.")
    else:
        add("Prepaid sales", "pass", "No prepaid sales by a business under a year old.")
    if not details.get("website"):
        add("Web presence", "flag", "No website given.")
    else:
        add("Web presence", "pass", "A website was given. It was not visited: this check is simulated.")

    outcomes = {c["outcome"] for c in checks}
    tier = "restricted" if "fail" in outcomes else "review" if "flag" in outcomes else "standard"
    return tier, checks


def submit(conn: sqlite3.Connection, account_id: str, details: dict) -> dict:
    row = conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
    if row is None:
        raise not_found("account", account_id)
    if status_of(row) not in ("onboarding", "review"):
        raise invalid("already_verified", f"This account is already {status_of(row)}.", "id")
    tier, checks = run_checks(details)
    status = {"standard": "active", "review": "review", "restricted": "restricted"}[tier]
    stamp = now()
    conn.execute(
        "UPDATE accounts SET status = ?, risk_tier = ?, onboarding = ?, verified_at = ? WHERE id = ?",
        (status, tier, json.dumps(details | {"checks": checks, "submitted_at": stamp}),
         stamp if status == "active" else None, account_id),
    )
    return _updated(conn, account_id)


def decide(conn: sqlite3.Connection, account_id: str, approve: bool) -> dict:
    """A person settles an account the checks flagged."""
    row = conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
    if row is None:
        raise not_found("account", account_id)
    if status_of(row) != "review":
        raise invalid("not_in_review", f"This account is {status_of(row)}, not in review.", "id")
    if approve:
        conn.execute(
            "UPDATE accounts SET status = 'active', risk_tier = 'standard', verified_at = ? WHERE id = ?",
            (now(), account_id),
        )
    else:
        conn.execute("UPDATE accounts SET status = 'restricted', risk_tier = 'restricted' WHERE id = ?", (account_id,))
    return _updated(conn, account_id)


def _updated(conn: sqlite3.Connection, account_id: str) -> dict:
    body = account_json(conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone())
    events.emit(conn, "account.updated", body)
    return body


def check_can_take_payment(conn: sqlite3.Connection, row: sqlite3.Row, amount: int) -> None:
    """Raises if this account may not take this payment right now."""
    from .errors import ApiError

    status, tier = status_of(row), tier_of(row)
    if status == "restricted":
        raise ApiError(403, "account_error", "account_restricted", "This account is restricted and cannot take payments.", "account")
    if status == "onboarding":
        if row["flow"] != "pay_first":
            raise ApiError(
                403, "account_error", "account_not_verified",
                "This account has to finish onboarding before it can take payments.", "account",
            )
        taken = conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total FROM payments WHERE account_id = ? "
            "AND status IN ('succeeded', 'partially_refunded', 'refunded')",
            (row["id"],),
        ).fetchone()["total"]
        if taken + amount > PAY_FIRST_CAP:
            raise ApiError(
                403, "account_error", "verification_required",
                f"An unverified account can take {PAY_FIRST_CAP} cents in total and has taken {taken}. "
                "It has to finish onboarding to take more.", "account",
            )
    limit = TIERS[tier]["max_payment"]
    if amount > limit:
        raise invalid(
            "amount_over_account_limit",
            f"This account's risk tier ({tier}) allows payments up to {limit} cents.", "amount",
        )
