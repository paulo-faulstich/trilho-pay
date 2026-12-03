from tests.test_payouts import payout, settle


def agent_key(api):
    return api.restricted_key(
        scopes=["payments:read", "refunds:write", "payouts:request"],
        refund_limit_per_action=5000, refund_limit_per_day=20000,
    )


def pending(api, **headers):
    return api.client.get("/v1/approvals", params={"status": "pending"}, headers=headers).json()["data"]


def test_refund_over_the_limit_waits_and_moves_nothing(api):
    agent = agent_key(api)
    p = api.pay(31000).json()
    body = {"payment": p["id"], "amount": 8500, "reason": "Class cancelled", "note": "Studio asked for it."}
    r = api.client.post("/v1/refunds", json=body, headers=api.idem() | {"Authorization": f"Bearer {agent}"})
    assert r.status_code == 202
    request = r.json()
    assert (request["kind"], request["status"], request["note"]) == ("refund", "pending", "Studio asked for it.")
    assert api.client.get(f"/v1/payments/{p['id']}").json()["amount_refunded"] == 0
    assert api.balance()["pending"] == 30071
    assert pending(api)[0]["requested_by"] == "agent"


def test_approving_carries_it_out_as_the_key_that_asked(api):
    agent = agent_key(api)
    p = api.pay(31000).json()
    request = api.refund(p["id"], 8500, auth=agent).json()
    r = api.client.post(f"/v1/approvals/{request['id']}/approve")
    assert r.status_code == 200 and r.json()["status"] == "approved"
    detail = api.client.get(f"/v1/payments/{p['id']}").json()
    assert detail["amount_refunded"] == 8500
    refund = detail["refunds"][0]
    assert refund["id"] == r.json()["result"] and refund["approval"] == request["id"]
    assert refund["created_by"]["name"] == "agent"
    assert api.client.post(f"/v1/approvals/{request['id']}/approve").json()["error"]["code"] == "already_decided"


def test_approved_refunds_do_not_use_up_the_daily_allowance(api):
    agent = agent_key(api)
    p = api.pay(90000).json()
    request = api.refund(p["id"], 30000, auth=agent).json()
    api.client.post(f"/v1/approvals/{request['id']}/approve")
    for _ in range(4):
        assert api.refund(p["id"], 5000, auth=agent).status_code == 201


def test_rejecting_moves_nothing(api):
    agent = agent_key(api)
    p = api.pay(31000).json()
    request = api.refund(p["id"], 8500, auth=agent).json()
    r = api.client.post(f"/v1/approvals/{request['id']}/reject")
    assert r.json()["status"] == "rejected" and r.json()["result"] is None
    assert api.client.get(f"/v1/payments/{p['id']}").json()["amount_refunded"] == 0
    assert pending(api) == []


def test_agent_payout_waits_then_pays_when_approved(api):
    agent = agent_key(api)
    api.pay(31000)
    settle(api)
    request = payout(api, auth=agent).json()
    assert (request["kind"], request["params"]["amount"]) == ("payout", 30071)
    assert api.balance()["available"] == 30071
    done = api.client.post(f"/v1/approvals/{request['id']}/approve").json()
    assert done["status"] == "approved"
    assert api.balance()["available"] == 0
    assert api.client.get("/v1/payouts").json()["data"][0]["approval"] == request["id"]


def test_approval_that_no_longer_holds_fails_and_stays_pending(api):
    agent = agent_key(api)
    api.pay(31000)
    settle(api)
    request = payout(api, auth=agent).json()
    payout(api)                                    # a person pays it all out first
    r = api.client.post(f"/v1/approvals/{request['id']}/approve")
    assert r.status_code == 400 and r.json()["error"]["code"] == "insufficient_balance"
    assert pending(api)[0]["id"] == request["id"]


def test_the_agent_cannot_approve_its_own_request(api):
    agent = agent_key(api)
    p = api.pay(31000).json()
    request = api.refund(p["id"], 8500, auth=agent).json()
    r = api.client.post(f"/v1/approvals/{request['id']}/approve", headers={"Authorization": f"Bearer {agent}"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "secret_key_required"
    assert api.client.get(f"/v1/payments/{p['id']}").json()["amount_refunded"] == 0


def test_asking_again_does_not_queue_twice_and_keys_see_only_their_own(api):
    agent = agent_key(api)
    other = agent_key(api)
    p = api.pay(31000).json()
    first = api.refund(p["id"], 8500, auth=agent).json()
    again = api.refund(p["id"], 8500, auth=agent).json()
    assert first["id"] == again["id"] and len(pending(api)) == 1
    assert pending(api, Authorization=f"Bearer {other}") == []
    assert len(pending(api, Authorization=f"Bearer {agent}")) == 1


def test_run_id_is_logged(api):
    api.client.get("/v1/payments", headers={"Trilho-Run-Id": "run_3fa1"})
    logs = api.client.get("/v1/request_logs", params={"run_id": "run_3fa1"}).json()["data"]
    assert len(logs) == 1 and logs[0]["run_id"] == "run_3fa1"
