"""Numbers for the console's overview screen. Read only."""

from __future__ import annotations

import sqlite3
from collections import Counter
from datetime import datetime, timedelta, timezone
from statistics import median
from zoneinfo import ZoneInfo

APPROVED = ("succeeded", "partially_refunded", "refunded")


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="milliseconds")


def build(conn: sqlite3.Connection, tz_name: str = "UTC", now_dt: datetime | None = None) -> dict:
    """Headline numbers cover the last 24 hours, so they mean the same thing at
    9 AM and at 9 PM. The daily chart is cut at midnight in the given time zone."""
    tz = ZoneInfo(tz_name)
    now_dt = (now_dt or datetime.now(timezone.utc)).astimezone(tz)
    today = now_dt.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = today - timedelta(days=6)
    day_ago = now_dt - timedelta(hours=24)
    two_days_ago = now_dt - timedelta(hours=48)

    rows = conn.execute(
        "SELECT amount, status, decline_code, created_at FROM payments WHERE created_at >= ?",
        (_iso(min(week_start, two_days_ago)),),
    ).fetchall()

    by_day = {(week_start + timedelta(days=offset)).date().isoformat(): 0 for offset in range(7)}
    volume = previous_volume = attempts = approved = 0
    declines: Counter[str] = Counter()
    for row in rows:
        created = datetime.fromisoformat(row["created_at"])
        day = created.astimezone(tz).date().isoformat()
        ok = row["status"] in APPROVED
        if ok and day in by_day:
            by_day[day] += row["amount"]
        if two_days_ago <= created < day_ago and ok:
            previous_volume += row["amount"]
        if created >= day_ago and row["status"] != "processing":
            attempts += 1
            if ok:
                approved += 1
                volume += row["amount"]
            else:
                declines[row["decline_code"] or "unknown"] += 1

    top_decline = declines.most_common(1)[0] if declines else None

    refunds = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(amount), 0) AS total FROM refunds WHERE created_at >= ?",
        (_iso(day_ago),),
    ).fetchone()

    first_payments = conn.execute(
        """
        SELECT a.created_at AS created, MIN(p.created_at) AS first_paid
        FROM accounts a JOIN payments p ON p.account_id = a.id
        WHERE p.status IN ('succeeded', 'partially_refunded', 'refunded') AND a.created_at >= ?
        GROUP BY a.id
        """,
        (_iso(week_start),),
    ).fetchall()
    seconds = [
        (datetime.fromisoformat(r["first_paid"]) - datetime.fromisoformat(r["created"])).total_seconds()
        for r in first_payments
    ]

    accounts = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(created_at >= ?), 0) AS recent FROM accounts",
        (_iso(week_start),),
    ).fetchone()

    deliveries = conn.execute(
        """
        SELECT COUNT(*) AS n,
               COALESCE(SUM(status = 'succeeded' AND attempts = 1), 0) AS first_try,
               COALESCE(SUM(status = 'pending' AND attempts > 0), 0) AS retrying,
               COALESCE(SUM(status = 'failed'), 0) AS failed
        FROM webhook_deliveries WHERE attempts > 0
        """
    ).fetchone()

    return {
        "object": "overview",
        "timezone": tz_name,
        "last_24_hours": {
            "volume": volume,
            "previous_volume": previous_volume,
            "attempts": attempts,
            "approved": approved,
            "declined": attempts - approved,
            "approval_rate": round(approved / attempts, 4) if attempts else None,
            "top_decline_code": top_decline[0] if top_decline else None,
            "top_decline_count": top_decline[1] if top_decline else 0,
            "refund_count": refunds["n"],
            "refund_volume": refunds["total"],
        },
        "daily_volume": [{"date": day, "volume": amount} for day, amount in by_day.items()],
        "time_to_first_payment_seconds": round(median(seconds)) if seconds else None,
        "accounts": {"total": accounts["n"], "created_last_7_days": accounts["recent"]},
        "webhooks": {
            "attempted": deliveries["n"],
            "first_attempt_rate": round(deliveries["first_try"] / deliveries["n"], 4) if deliveries["n"] else None,
            "retrying": deliveries["retrying"],
            "failed": deliveries["failed"],
        },
    }
