def test_approved_payment_splits_fee_and_merchant_share(api):
    r = api.pay(31000, description="Spin class, 4 guests")
    assert r.status_code == 201
    p = r.json()
    assert (p["status"], p["fee"], p["net"]) == ("succeeded", 929, 30071)
    assert api.balance() == {
        "object": "balance", "account": api.account, "currency": "usd",
        "pending": 30071, "available": 0,
    }


def test_ledger_always_balances(api):
    api.pay(31000)
    p = api.pay(12000).json()
    api.refund(p["id"], 4000)
    api.pay(4500, method="pm_test_declined_insufficient_funds")
    debits, credits = api.ledger_totals()
    assert debits == credits == 31000 + 12000 + 4000


def test_decline_returns_402_and_moves_no_money(api):
    r = api.pay(4500, method="pm_test_declined_insufficient_funds")
    assert r.status_code == 402
    err = r.json()["error"]
    assert err["code"] == "insufficient_funds"
    assert err["payment"]["status"] == "failed"
    assert err["request_id"] == r.headers["Request-Id"]
    assert api.balance()["pending"] == 0
    assert api.ledger_totals() == (0, 0)


def test_card_numbers_are_rejected_everywhere(api):
    for extra in (
        {"method": "4242 4242 4242 4242"},
        {"description": "4242424242424242"},
        {"metadata": {"note": "4242-4242-4242-4242"}},
    ):
        r = api.pay(1000, **extra)
        assert r.status_code == 400, extra
        assert r.json()["error"]["code"] == "card_data_not_accepted"
    assert api.client.get("/v1/payments").json()["data"] == []


def test_validation(api):
    assert api.pay(10).json()["error"]["code"] == "amount_out_of_range"
    assert api.pay(1000, currency="eur").json()["error"]["code"] == "unsupported_currency"
    assert api.pay(1000, method="pm_nope").json()["error"]["code"] == "unknown_payment_method"
    r = api.client.post("/v1/payments", json={"amount": "abc"}, headers=api.idem())
    assert r.status_code == 400 and r.json()["error"]["type"] == "invalid_request"
    r = api.client.post(
        "/v1/payments",
        json={"account": "acct_missing", "amount": 1000, "payment_method": "pm_test_approved"},
        headers=api.idem(),
    )
    assert r.status_code == 404


def test_list_is_newest_first_with_cursor(api):
    ids = [api.pay(1000 + i).json()["id"] for i in range(5)]
    first = api.client.get("/v1/payments", params={"limit": 2}).json()
    assert [p["id"] for p in first["data"]] == ids[:-3:-1] and first["has_more"]
    rest = api.client.get(
        "/v1/payments", params={"limit": 10, "starting_after": first["data"][-1]["id"]}
    ).json()
    assert [p["id"] for p in rest["data"]] == ids[2::-1] and not rest["has_more"]


def test_payment_detail_shows_refunds_and_ledger_lines(api):
    p = api.pay(31000).json()
    api.refund(p["id"], 4000)
    detail = api.client.get(f"/v1/payments/{p['id']}").json()
    assert detail["status"] == "partially_refunded" and detail["amount_refunded"] == 4000
    assert len(detail["refunds"]) == 1
    lines = [(l["kind"], l["ledger_account"].split(":")[0], l["direction"], l["amount"]) for l in detail["ledger"]]
    assert lines == [
        ("payment", "customer_funds", "debit", 31000),
        ("payment", "platform_fees", "credit", 929),
        ("payment", "merchant_pending", "credit", 30071),
        ("refund", "merchant_pending", "debit", 4000),
        ("refund", "customer_funds", "credit", 4000),
    ]
