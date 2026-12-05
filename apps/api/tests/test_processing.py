from datetime import datetime, timedelta, timezone

from app import db, payments


def events_for(api, resource):
    return [e["type"] for e in api.client.get("/v1/events", params={"resource": resource}).json()["data"]]


def test_processing_moves_no_money_and_cannot_be_refunded(api):
    r = api.pay(31000, method="pm_test_processing_delay")
    assert r.status_code == 201 and r.json()["status"] == "processing"
    assert api.balance()["pending"] == 0
    assert api.ledger_totals() == (0, 0)
    assert events_for(api, r.json()["id"]) == []
    assert api.refund(r.json()["id"]).json()["error"]["code"] == "payment_not_refundable"


def test_resolving_as_succeeded_writes_the_ledger_and_sends_the_event(api):
    p = api.pay(31000, method="pm_test_processing_delay").json()
    r = api.client.post(f"/v1/test_helpers/payments/{p['id']}/resolve", json={"outcome": "succeeded"})
    assert r.status_code == 200
    assert (r.json()["status"], r.json()["fee"], r.json()["net"]) == ("succeeded", 929, 30071)
    assert api.balance()["pending"] == 30071
    assert api.ledger_totals() == (31000, 31000)
    assert events_for(api, p["id"]) == ["payment.succeeded"]
    again = api.client.post(f"/v1/test_helpers/payments/{p['id']}/resolve", json={"outcome": "failed"})
    assert again.status_code == 400 and again.json()["error"]["code"] == "payment_not_processing"


def test_resolving_as_failed_drops_the_fee_and_moves_nothing(api):
    p = api.pay(31000, method="pm_test_processing_delay").json()
    r = api.client.post(f"/v1/test_helpers/payments/{p['id']}/resolve", json={"outcome": "failed"}).json()
    assert (r["status"], r["fee"], r["net"], r["decline_code"]) == ("failed", 0, 0, "processing_failed")
    assert api.ledger_totals() == (0, 0)
    assert events_for(api, p["id"]) == ["payment.failed"]


def test_the_worker_resolves_payments_older_than_the_delay(api):
    p = api.pay(31000, method="pm_test_processing_delay").json()
    conn = db.connect(api.path)
    try:
        now = datetime.now(timezone.utc)
        assert payments.resolve_processing_due(conn, now) == 0
        assert payments.resolve_processing_due(conn, now + payments.PROCESSING_DELAY + timedelta(seconds=1)) == 1
    finally:
        conn.close()
    assert api.client.get(f"/v1/payments/{p['id']}").json()["status"] == "succeeded"
    assert api.balance()["pending"] == 30071


def test_only_a_secret_key_can_answer_for_the_processor(api):
    p = api.pay(31000, method="pm_test_processing_delay").json()
    agent = api.restricted_key(scopes=["payments:read", "payments:write"])
    r = api.client.post(
        f"/v1/test_helpers/payments/{p['id']}/resolve", json={"outcome": "succeeded"},
        headers={"Authorization": f"Bearer {agent}"},
    )
    assert r.status_code == 403
    bad = api.client.post(f"/v1/test_helpers/payments/{p['id']}/resolve", json={"outcome": "maybe"})
    assert bad.json()["error"]["code"] == "unknown_outcome"
