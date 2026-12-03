import json
from datetime import datetime, timedelta, timezone

from app import db, webhooks


class FakeReceiver:
    """Stands in for the integrator's server."""

    def __init__(self, statuses):
        self.statuses = list(statuses)
        self.calls = []

    def __call__(self, url, body, headers):
        self.calls.append((url, body, headers))
        status = self.statuses.pop(0) if self.statuses else 200
        if status is None:
            return webhooks.SendResult(None, "ConnectionRefusedError: refused", 3)
        return webhooks.SendResult(status, None, 12)


def endpoint(api, **body):
    return api.client.post(
        "/v1/webhook_endpoints", json={"url": "https://api.studioatlas.test/hooks"} | body
    ).json()


def run_worker(api, receiver, at=None):
    conn = db.connect(api.path)
    try:
        return webhooks.deliver_due(conn, sender=receiver, now_dt=at or datetime.now(timezone.utc))
    finally:
        conn.close()


def deliveries(api, **params):
    return api.client.get("/v1/webhook_deliveries", params=params).json()["data"]


def test_payment_event_is_delivered_signed(api):
    ep = endpoint(api)
    payment = api.pay(31000).json()
    receiver = FakeReceiver([200])
    assert run_worker(api, receiver) == 1
    url, body, headers = receiver.calls[0]
    event = json.loads(body)
    assert url == "https://api.studioatlas.test/hooks"
    assert event["type"] == "payment.succeeded" and event["data"]["id"] == payment["id"]
    assert headers["Trilho-Event-Id"] == event["id"]
    assert webhooks.verify(ep["signing_secret"], body, headers["Trilho-Signature"])
    d = deliveries(api)[0]
    assert (d["status"], d["attempts"]) == ("succeeded", 1)
    assert d["attempt_log"][0]["status_code"] == 200


def test_signature_rejects_tampering_wrong_secret_and_old_timestamps():
    body = b'{"id":"evt_1"}'
    header = webhooks.sign("whsec_a", body, 1_800_000_000)
    assert webhooks.verify("whsec_a", body, header, now_ts=1_800_000_000 + 60)
    assert not webhooks.verify("whsec_a", body + b" ", header, now_ts=1_800_000_000)
    assert not webhooks.verify("whsec_b", body, header, now_ts=1_800_000_000)
    assert not webhooks.verify("whsec_a", body, header, now_ts=1_800_000_000 + 301)
    assert not webhooks.verify("whsec_a", body, "garbage", now_ts=1_800_000_000)


def test_failed_delivery_retries_with_backoff_then_succeeds(api):
    endpoint(api)
    api.pay(31000)
    receiver = FakeReceiver([500, None, 200])
    t0 = datetime.now(timezone.utc)
    run_worker(api, receiver, t0)
    d = deliveries(api)[0]
    assert (d["status"], d["attempts"]) == ("pending", 1)
    assert run_worker(api, receiver, t0 + timedelta(seconds=5)) == 0       # not due yet
    assert run_worker(api, receiver, t0 + timedelta(seconds=11)) == 1      # 10 s later
    assert run_worker(api, receiver, t0 + timedelta(seconds=30)) == 0      # next wait is 60 s
    assert run_worker(api, receiver, t0 + timedelta(seconds=75)) == 1
    d = deliveries(api)[0]
    assert (d["status"], d["attempts"]) == ("succeeded", 3)
    assert [a["status_code"] for a in d["attempt_log"]] == [500, None, 200]
    assert d["attempt_log"][1]["error"].startswith("ConnectionRefusedError")


def test_delivery_fails_for_good_after_eight_attempts(api):
    endpoint(api)
    api.pay(31000)
    receiver = FakeReceiver([500] * 20)
    at = datetime.now(timezone.utc)
    for _ in range(12):
        run_worker(api, receiver, at)
        at += timedelta(days=1)
    d = deliveries(api)[0]
    assert (d["status"], d["attempts"]) == ("failed", webhooks.MAX_ATTEMPTS)
    assert len(receiver.calls) == 8


def test_resend_queues_a_failed_delivery_again(api):
    endpoint(api)
    api.pay(31000)
    at = datetime.now(timezone.utc)
    bad = FakeReceiver([500] * 8)
    for _ in range(8):
        run_worker(api, bad, at)
        at += timedelta(days=1)
    d = deliveries(api, status="failed")[0]
    r = api.client.post(f"/v1/webhook_deliveries/{d['id']}/resend")
    assert r.json()["status"] == "pending"
    run_worker(api, FakeReceiver([200]), datetime.now(timezone.utc) + timedelta(seconds=1))
    again = deliveries(api)[0]
    assert again["status"] == "succeeded" and len(again["attempt_log"]) == 9


def test_endpoint_only_gets_the_events_it_subscribed_to(api):
    endpoint(api, enabled_events=["refund.created"])
    p = api.pay(31000).json()
    assert deliveries(api) == []
    api.refund(p["id"], 4000)
    receiver = FakeReceiver([200])
    run_worker(api, receiver)
    assert json.loads(receiver.calls[0][1])["type"] == "refund.created"


def test_rejected_request_emits_nothing(api):
    endpoint(api)
    api.pay(10)                                         # invalid amount, rolled back
    assert api.client.get("/v1/events").json()["data"][0]["type"] == "account.created"
    assert deliveries(api) == []


def test_decline_emits_payment_failed(api):
    endpoint(api)
    api.pay(4500, method="pm_test_declined_insufficient_funds")
    types = [e["type"] for e in api.client.get("/v1/events").json()["data"]]
    assert types[0] == "payment.failed"
    assert len(deliveries(api)) == 1


def test_deleted_endpoint_gets_nothing_more(api):
    ep = endpoint(api)
    api.pay(31000)
    api.client.delete(f"/v1/webhook_endpoints/{ep['id']}")
    receiver = FakeReceiver([200])
    assert run_worker(api, receiver) == 0
    api.pay(1000)
    assert len(deliveries(api)) == 1 and receiver.calls == []


def test_only_a_secret_key_manages_webhooks(api):
    agent = api.restricted_key(scopes=["payments:read", "refunds:write"])
    h = {"Authorization": f"Bearer {agent}"}
    r = api.client.post("/v1/webhook_endpoints", json={"url": "https://evil.test/hook"}, headers=h)
    assert r.status_code == 403 and r.json()["error"]["code"] == "secret_key_required"
    assert api.client.get("/v1/webhook_deliveries", headers=h).status_code == 200


def test_validation(api):
    assert endpoint(api, url="ftp://x")["error"]["code"] == "invalid_url"
    assert endpoint(api, enabled_events=["payment.exploded"])["error"]["code"] == "unknown_event_type"
