def test_overview_counts_the_last_24_hours(api):
    api.pay(31000)
    p = api.pay(12000).json()
    api.pay(4500, method="pm_test_declined_insufficient_funds")
    api.refund(p["id"], 4000)
    o = api.client.get("/v1/overview").json()
    t = o["last_24_hours"]
    assert (t["volume"], t["attempts"], t["approved"], t["declined"]) == (43000, 3, 2, 1)
    assert t["approval_rate"] == 0.6667
    assert (t["top_decline_code"], t["top_decline_count"]) == ("insufficient_funds", 1)
    assert (t["refund_count"], t["refund_volume"]) == (1, 4000)
    assert len(o["daily_volume"]) == 7 and o["daily_volume"][-1]["volume"] == 43000
    assert o["accounts"] == {"total": 1, "created_last_7_days": 1}
    assert o["time_to_first_payment_seconds"] is not None


def test_overview_is_for_secret_keys_and_checks_the_time_zone(api):
    agent = api.restricted_key(scopes=["payments:read"])
    assert api.client.get("/v1/overview", headers={"Authorization": f"Bearer {agent}"}).status_code == 403
    assert api.client.get("/v1/overview", params={"tz": "America/New_York"}).status_code == 200
    assert api.client.get("/v1/overview", params={"tz": "Mars/Olympus"}).json()["error"]["code"] == "unknown_timezone"
