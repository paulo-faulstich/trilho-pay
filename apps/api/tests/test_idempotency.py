def test_same_key_same_body_charges_once(api):
    h = {"Idempotency-Key": "bk_58121"}
    first = api.pay(31000, headers=h)
    again = api.pay(31000, headers=h)
    assert first.status_code == again.status_code == 201
    assert first.json() == again.json()
    assert again.headers["Idempotent-Replayed"] == "true"
    assert "Idempotent-Replayed" not in first.headers
    assert len(api.client.get("/v1/payments").json()["data"]) == 1
    assert api.balance()["pending"] == 30071


def test_same_key_different_body_is_a_conflict(api):
    h = {"Idempotency-Key": "bk_58121"}
    api.pay(31000, headers=h)
    r = api.pay(99900, headers=h)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "idempotency_key_reused"
    assert api.balance()["pending"] == 30071


def test_key_is_required_to_move_money(api):
    r = api.client.post(
        "/v1/payments",
        json={"account": api.account, "amount": 1000, "payment_method": "pm_test_approved"},
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "idempotency_key_required"


def test_declines_are_replayed_too(api):
    h = {"Idempotency-Key": "decl-1"}
    first = api.pay(4500, method="pm_test_declined_do_not_honor", headers=h)
    again = api.pay(4500, method="pm_test_declined_do_not_honor", headers=h)
    assert first.status_code == again.status_code == 402
    assert first.json()["error"]["payment"]["id"] == again.json()["error"]["payment"]["id"]


def test_rejected_requests_do_not_burn_the_key(api):
    h = {"Idempotency-Key": "retry-1"}
    assert api.pay(10, headers=h).status_code == 400          # invalid amount
    assert api.pay(1000, headers=h).status_code == 201        # fixed and retried


def test_refund_replay_refunds_once(api):
    p = api.pay(31000).json()
    h = {"Idempotency-Key": "refund-1"}
    api.refund(p["id"], 4000, headers=h)
    api.refund(p["id"], 4000, headers=h)
    assert api.client.get(f"/v1/payments/{p['id']}").json()["amount_refunded"] == 4000
