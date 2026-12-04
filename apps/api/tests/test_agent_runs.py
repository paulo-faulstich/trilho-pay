def test_a_run_is_the_request_log_under_its_id(api):
    agent = api.restricted_key(scopes=["payments:read", "refunds:write"], refund_limit_per_action=5000)
    h = {"Authorization": f"Bearer {agent}"}
    payment = api.pay(amount=12000).json()["id"]

    run = api.client.post("/v1/agent_runs", json={"task": "Refund $20.00 of it.", "model": "test"}, headers=h).json()
    assert run["status"] == "running" and run["calls"] == 0
    tagged = h | {"Trilho-Run-Id": run["id"]}
    api.client.get("/v1/payments", params={"limit": 5}, headers=tagged)
    api.client.post("/v1/refunds", json={"payment": payment, "amount": 2000}, headers=tagged | {"Idempotency-Key": "a"})
    api.client.post("/v1/refunds", json={"payment": payment, "amount": 9000}, headers=tagged | {"Idempotency-Key": "b"})
    api.client.post(f"/v1/agent_runs/{run['id']}/finish", json={"summary": "Refunded $20.00."}, headers=tagged)

    seen = api.client.get(f"/v1/agent_runs/{run['id']}").json()
    assert (seen["status"], seen["summary"], seen["api_key_name"]) == ("finished", "Refunded $20.00.", "agent")
    assert [(s["method"], s["status"]) for s in seen["steps"]] == [("GET", 200), ("POST", 201), ("POST", 202)]
    assert seen["steps"][0]["path"] == "/v1/payments?limit=5"
    assert (seen["executed"], seen["waiting_for_approval"], seen["refused"]) == (1, 1, 0)
    assert api.client.get("/v1/agent_runs").json()["data"][0]["id"] == run["id"]


def test_only_a_secret_key_reads_runs_and_only_the_owner_finishes(api):
    agent = api.restricted_key(scopes=["payments:read"])
    other = api.restricted_key(scopes=["payments:read"])
    run = api.client.post("/v1/agent_runs", json={"task": "Look."}, headers={"Authorization": f"Bearer {agent}"}).json()
    assert api.client.get("/v1/agent_runs", headers={"Authorization": f"Bearer {agent}"}).status_code == 403
    r = api.client.post(f"/v1/agent_runs/{run['id']}/finish", json={"summary": "x"}, headers={"Authorization": f"Bearer {other}"})
    assert r.status_code == 404
    assert api.client.get("/v1/agent_runs/run_nope").status_code == 404
