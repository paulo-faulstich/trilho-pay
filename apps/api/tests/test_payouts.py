from datetime import datetime, timedelta, timezone

from app import db, payments


def settle(api, days_from_now=3):
    conn = db.connect(api.path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        n = payments.settle_due(conn, datetime.now(timezone.utc) + timedelta(days=days_from_now))
        conn.execute("COMMIT")
        return n
    finally:
        conn.close()


def payout(api, amount=None, auth=None):
    h = api.idem()
    if auth:
        h["Authorization"] = f"Bearer {auth}"
    body = {"account": api.account} | ({"amount": amount} if amount is not None else {})
    return api.client.post("/v1/payouts", json=body, headers=h)


def test_funds_settle_after_two_days_and_only_once(api):
    api.pay(31000)
    assert settle(api, days_from_now=1) == 0
    assert api.balance()["available"] == 0
    assert settle(api) == 1
    b = api.balance()
    assert (b["pending"], b["available"]) == (0, 30071)
    assert settle(api) == 0
    assert api.balance()["available"] == 30071


def test_pending_funds_cannot_be_paid_out(api):
    api.pay(31000)
    r = payout(api)
    assert r.status_code == 400 and r.json()["error"]["code"] == "nothing_to_pay_out"
    settle(api)
    r = payout(api, 40000)
    assert r.json()["error"]["code"] == "insufficient_balance"


def test_payout_moves_available_balance_to_the_bank(api):
    api.pay(31000)
    settle(api)
    r = payout(api, 20000)
    assert r.status_code == 201 and r.json()["status"] == "paid"
    assert api.balance()["available"] == 10071
    assert payout(api).json()["amount"] == 10071
    assert api.balance() == {"object": "balance", "account": api.account, "currency": "usd", "pending": 0, "available": 0}
    listed = api.client.get("/v1/accounts").json()["data"][0]
    assert (listed["pending"], listed["available"], listed["paid_out"]) == (0, 0, 30071)
    assert api.client.get("/v1/events").json()["data"][0]["type"] == "payout.paid"
    debits, credits = api.ledger_totals()
    assert debits == credits


def test_refund_before_settlement_reduces_what_settles(api):
    p = api.pay(31000).json()
    api.refund(p["id"], 4000)
    settle(api)
    assert api.balance() == {"object": "balance", "account": api.account, "currency": "usd", "pending": 0, "available": 26071}


def test_refund_after_settlement_comes_out_of_available(api):
    p = api.pay(31000).json()
    settle(api)
    api.refund(p["id"], 4000)
    b = api.balance()
    assert (b["pending"], b["available"]) == (0, 26071)


def test_full_refund_before_settlement_carries_the_fee_shortfall(api):
    p = api.pay(31000).json()
    api.refund(p["id"])
    settle(api)
    b = api.balance()
    assert (b["pending"], b["available"]) == (0, -929)


def test_restricted_key_cannot_send_a_payout_alone(api):
    api.pay(31000)
    settle(api)
    agent = api.restricted_key(scopes=["payouts:request"])
    r = payout(api, auth=agent)
    assert r.status_code == 403 and r.json()["error"]["code"] == "payout_needs_approval"
    assert api.balance()["available"] == 30071
    no_scope = api.restricted_key(scopes=["payments:read"])
    assert payout(api, auth=no_scope).json()["error"]["code"] == "missing_scope"


def test_payout_is_idempotent(api):
    api.pay(31000)
    settle(api)
    h = {"Idempotency-Key": "po-1"}
    a = api.client.post("/v1/payouts", json={"account": api.account, "amount": 10000}, headers=h)
    b = api.client.post("/v1/payouts", json={"account": api.account, "amount": 10000}, headers=h)
    assert a.json()["id"] == b.json()["id"]
    assert api.balance()["available"] == 20071


def test_old_databases_get_the_new_column(tmp_path):
    import sqlite3
    path = str(tmp_path / "old.db")
    raw = sqlite3.connect(path)
    raw.execute("CREATE TABLE payments (seq INTEGER PRIMARY KEY, id TEXT, status TEXT)")
    raw.commit()
    raw.close()
    conn = db.connect(path)
    db.init(conn)
    assert "settled_at" in {r["name"] for r in conn.execute("PRAGMA table_info(payments)")}
