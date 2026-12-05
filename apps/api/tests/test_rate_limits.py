from app import ratelimit


def test_over_the_limit_a_key_gets_429_with_retry_after(api, monkeypatch):
    monkeypatch.setenv("TRILHO_RATE_LIMIT", "3")
    ratelimit.reset()  # the fixture's own setup call counts too
    remaining = [api.client.get("/v1/payments").headers["RateLimit-Remaining"] for _ in range(3)]
    assert remaining == ["2", "1", "0"]
    r = api.client.get("/v1/payments")
    assert r.status_code == 429 and r.headers["Retry-After"] == "1"
    assert r.json()["error"]["type"] == "rate_limit_error"
    assert r.json()["error"]["request_id"] == r.headers["Request-Id"]


def test_each_key_has_its_own_window(api, monkeypatch):
    agent = api.restricted_key(scopes=["payments:read"])
    monkeypatch.setenv("TRILHO_RATE_LIMIT", "2")
    for _ in range(2):
        api.client.get("/v1/payments")
    assert api.client.get("/v1/payments").status_code == 429
    r = api.client.get("/v1/payments", headers={"Authorization": f"Bearer {agent}"})
    assert r.status_code == 200


def test_a_limited_write_can_be_retried_with_the_same_idempotency_key(api, monkeypatch):
    monkeypatch.setenv("TRILHO_RATE_LIMIT", "1")
    api.client.get("/v1/payments")
    retry = {"Idempotency-Key": "after-429"}
    assert api.pay(1000, headers=retry).status_code == 429
    ratelimit.reset()
    r = api.pay(1000, headers=retry)
    assert r.status_code == 201 and "Idempotent-Replayed" not in r.headers


def test_window_slides_and_refused_requests_do_not_count():
    ratelimit.reset()
    for n in range(25):
        assert ratelimit.hit("key_agent", "restricted", now=100 + n * 0.01).allowed
    refused = ratelimit.hit("key_agent", "restricted", now=100.5)
    assert not refused.allowed and refused.retry_after == 1
    assert ratelimit.hit("key_agent", "restricted", now=101.001).allowed
    assert ratelimit.limit("secret") == 100
