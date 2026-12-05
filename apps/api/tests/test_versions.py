from app import versions


def test_every_response_says_which_version_answered(api):
    r = api.client.get("/v1/payments")
    assert r.headers["Trilho-Version"] == versions.CURRENT
    assert api.client.get("/v1/payments", headers={"Authorization": "Bearer nope"}).headers["Trilho-Version"]


def test_new_keys_are_pinned_to_the_current_version(api):
    key = api.client.post("/v1/api_keys", json={"name": "agent"}).json()
    assert key["api_version"] == versions.CURRENT
    r = api.client.post("/v1/api_keys", json={"name": "old", "api_version": "1999-01-01"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "unsupported_api_version"


def test_an_unknown_version_is_refused_before_anything_happens(api):
    r = api.pay(1000, headers=api.idem() | {"Trilho-Version": "2020-01-01"})
    assert r.status_code == 400
    err = r.json()["error"]
    assert (err["code"], err["param"]) == ("unsupported_api_version", "Trilho-Version")
    assert api.client.get("/v1/payments").json()["data"] == []


def test_the_request_log_records_the_version(api):
    api.pay(1000, headers=api.idem() | {"Trilho-Version": versions.CURRENT})
    entry = api.client.get("/v1/request_logs", params={"writes_only": True}).json()["data"][0]
    assert entry["api_version"] == versions.CURRENT
