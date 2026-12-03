def logs(api, **params):
    return api.client.get("/v1/request_logs", params=params).json()["data"]


def test_request_is_logged_with_body_and_resource(api):
    r = api.pay(31000, description="Spin class, 4 guests", headers={"Idempotency-Key": "bk_58121"})
    entry = logs(api, resource=r.json()["id"])[0]
    assert entry["id"] == r.headers["Request-Id"]
    assert (entry["method"], entry["path"], entry["status"]) == ("POST", "/v1/payments", 201)
    assert entry["idempotency_key"] == "bk_58121" and entry["replayed"] is False
    assert entry["request_body"]["amount"] == 31000
    assert entry["duration_ms"] >= 0


def test_replays_and_failures_are_logged_too(api):
    h = {"Idempotency-Key": "bk_1"}
    p = api.pay(31000, headers=h).json()
    api.pay(31000, headers=h)
    api.pay(10)
    entries = logs(api)
    assert [e["status"] for e in entries[:3]] == [400, 201, 201]
    assert entries[1]["replayed"] is True and entries[1]["resource"] == p["id"]
    assert len(logs(api, resource=p["id"])) == 2


def test_declined_payment_is_linked_to_its_log(api):
    r = api.pay(4500, method="pm_test_declined_do_not_honor")
    payment_id = r.json()["error"]["payment"]["id"]
    assert logs(api, resource=payment_id)[0]["status"] == 402


def test_secrets_never_reach_the_log(api):
    raw = api.restricted_key(scopes=["payments:read"])
    hook = api.client.post("/v1/webhook_endpoints", json={"url": "https://a.test/h"}).json()
    import sqlite3
    dump = "\n".join(
        str(row) for row in sqlite3.connect(api.path).execute("SELECT * FROM request_logs")
    )
    assert raw not in dump and hook["signing_secret"] not in dump


def test_restricted_key_cannot_read_logs(api):
    agent = api.restricted_key(scopes=["payments:read"])
    r = api.client.get("/v1/request_logs", headers={"Authorization": f"Bearer {agent}"})
    assert r.status_code == 403
