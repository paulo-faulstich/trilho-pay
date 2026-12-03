def test_full_refund_keeps_the_fee_and_can_leave_a_negative_balance(api):
    p = api.pay(31000).json()
    r = api.refund(p["id"])
    assert r.status_code == 201 and r.json()["amount"] == 31000
    assert api.client.get(f"/v1/payments/{p['id']}").json()["status"] == "refunded"
    assert api.balance()["pending"] == -929


def test_cannot_refund_more_than_is_left(api):
    p = api.pay(10000).json()
    assert api.refund(p["id"], 6000).status_code == 201
    r = api.refund(p["id"], 5000)
    assert r.status_code == 400 and r.json()["error"]["code"] == "refund_exceeds_payment"
    assert api.refund(p["id"], 4000).status_code == 201
    r = api.refund(p["id"], 1)
    assert r.json()["error"]["code"] == "payment_not_refundable"


def test_failed_payment_cannot_be_refunded(api):
    failed = api.pay(4500, method="pm_test_declined_do_not_honor").json()["error"]["payment"]
    assert api.refund(failed["id"]).json()["error"]["code"] == "payment_not_refundable"


def test_restricted_key_is_held_to_its_scopes(api):
    reader = api.restricted_key(scopes=["payments:read"])
    h = {"Authorization": f"Bearer {reader}"}
    assert api.client.get("/v1/payments", headers=h).status_code == 200
    r = api.client.post(
        "/v1/payments",
        json={"account": api.account, "amount": 1000, "payment_method": "pm_test_approved"},
        headers=h | api.idem(),
    )
    assert r.status_code == 403 and r.json()["error"]["code"] == "missing_scope"
    # A restricted key can never manage keys, whatever its scopes.
    r = api.client.post("/v1/api_keys", json={"name": "more power"}, headers=h)
    assert r.status_code == 403 and r.json()["error"]["code"] == "secret_key_required"


def test_refund_limit_per_action(api):
    agent = api.restricted_key(scopes=["refunds:write"], refund_limit_per_action=5000, refund_limit_per_day=20000)
    p = api.pay(31000).json()
    assert api.refund(p["id"], 4000, auth=agent).status_code == 201
    r = api.refund(p["id"], 8500, auth=agent)
    assert r.status_code == 403 and r.json()["error"]["code"] == "refund_limit_per_action"
    assert api.client.get(f"/v1/payments/{p['id']}").json()["amount_refunded"] == 4000


def test_splitting_refunds_does_not_get_around_the_daily_limit(api):
    agent = api.restricted_key(scopes=["refunds:write"], refund_limit_per_action=5000, refund_limit_per_day=20000)
    p = api.pay(90000).json()
    for _ in range(4):
        assert api.refund(p["id"], 5000, auth=agent).status_code == 201
    r = api.refund(p["id"], 100, auth=agent)
    assert r.status_code == 403 and r.json()["error"]["code"] == "refund_limit_per_day"
    # The secret key is not limited.
    assert api.refund(p["id"], 100).status_code == 201


def test_keys_are_stored_hashed_and_can_be_revoked(api):
    raw = api.restricted_key(scopes=["payments:read"])
    import sqlite3
    dump = "\n".join(sqlite3.connect(api.path).iterdump())
    assert raw not in dump
    listed = api.client.get("/v1/api_keys").json()["data"]
    assert all("secret" not in k for k in listed)
    key_id = next(k["id"] for k in listed if k["kind"] == "restricted")
    assert api.client.delete(f"/v1/api_keys/{key_id}").json()["revoked_at"]
    r = api.client.get("/v1/payments", headers={"Authorization": f"Bearer {raw}"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "revoked_key"


def test_auth_errors(api):
    assert api.client.get("/v1/payments", headers={"Authorization": ""}).status_code == 401
    r = api.client.get("/v1/payments", headers={"Authorization": "Bearer tp_test_sk_nope"})
    assert r.json()["error"]["code"] == "invalid_key"
