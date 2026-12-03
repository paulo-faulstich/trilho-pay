"""Double-entry ledger.

Balances are never stored. They are sums over ledger lines, so a balance can
always be explained line by line and cannot drift from the record.

Ledger accounts:
    customer_funds              money received from, or returned to, payers
    platform_fees               what the platform keeps
    merchant_pending:<acct>     owed to a merchant, not yet settled
    merchant_available:<acct>   owed to a merchant, settled, can be paid out
    bank_payouts                money sent to merchants' bank accounts
"""

from __future__ import annotations

import sqlite3

from .ids import new_id, now

CUSTOMER_FUNDS = "customer_funds"
PLATFORM_FEES = "platform_fees"
BANK_PAYOUTS = "bank_payouts"


def merchant_pending(account_id: str) -> str:
    return f"merchant_pending:{account_id}"


def merchant_available(account_id: str) -> str:
    return f"merchant_available:{account_id}"


class UnbalancedEntry(Exception):
    pass


def post(
    conn: sqlite3.Connection,
    kind: str,
    reference_id: str,
    lines: list[tuple[str, str, int]],
) -> str:
    """Write one entry. `lines` is (ledger_account, 'debit'|'credit', cents).

    Refuses to write unless total debits equal total credits.
    """
    lines = [line for line in lines if line[2] != 0]
    debits = sum(a for _, d, a in lines if d == "debit")
    credits = sum(a for _, d, a in lines if d == "credit")
    if debits != credits or debits == 0:
        raise UnbalancedEntry(f"{kind} {reference_id}: debits {debits} != credits {credits}")
    entry_id = new_id("le")
    conn.execute(
        "INSERT INTO ledger_entries (id, kind, reference_id, created_at) VALUES (?, ?, ?, ?)",
        (entry_id, kind, reference_id, now()),
    )
    conn.executemany(
        "INSERT INTO ledger_lines (entry_id, ledger_account, direction, amount) VALUES (?, ?, ?, ?)",
        [(entry_id, acct, direction, amount) for acct, direction, amount in lines],
    )
    return entry_id


def credit_balance(conn: sqlite3.Connection, ledger_account: str) -> int:
    """Credits minus debits. Positive means the platform owes this account."""
    row = conn.execute(
        """
        SELECT COALESCE(SUM(CASE direction WHEN 'credit' THEN amount ELSE -amount END), 0) AS bal
        FROM ledger_lines WHERE ledger_account = ?
        """,
        (ledger_account,),
    ).fetchone()
    return int(row["bal"])


def lines_for(conn: sqlite3.Connection, reference_ids: list[str]) -> list[dict]:
    if not reference_ids:
        return []
    marks = ",".join("?" for _ in reference_ids)
    rows = conn.execute(
        f"""
        SELECT e.id AS entry_id, e.kind, e.reference_id, e.created_at,
               l.ledger_account, l.direction, l.amount
        FROM ledger_entries e JOIN ledger_lines l ON l.entry_id = e.id
        WHERE e.reference_id IN ({marks})
        ORDER BY e.created_at, l.id
        """,
        reference_ids,
    ).fetchall()
    return [dict(r) for r in rows]


def totals(conn: sqlite3.Connection) -> tuple[int, int]:
    """Total debits and credits across the whole ledger. They must be equal."""
    row = conn.execute(
        """
        SELECT COALESCE(SUM(CASE direction WHEN 'debit' THEN amount END), 0) AS d,
               COALESCE(SUM(CASE direction WHEN 'credit' THEN amount END), 0) AS c
        FROM ledger_lines
        """
    ).fetchone()
    return int(row["d"]), int(row["c"])
