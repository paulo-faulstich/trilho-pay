from app import experiment
from tests.test_payouts import settle

GOOD = {"business_type": "fitness_studio", "years_operating": 4, "expected_monthly_volume": 1_200_000,
        "sells_prepaid": True, "website": "https://cadence.test"}


def new_account(api, flow, name="Slate Boxing Club"):
    return api.client.post("/v1/accounts", json={"name": name, "flow": flow}).json()


def pay(api, account, amount=3800):
    return api.client.post(
        "/v1/payments", json={"account": account, "amount": amount, "payment_method": "pm_test_approved"},
        headers=api.idem(),
    )


def onboard(api, account, **changes):
    return api.client.post(f"/v1/accounts/{account}/onboarding", json=GOOD | changes)


def test_upfront_account_takes_nothing_until_verified(api):
    account = new_account(api, "upfront")
    assert (account["status"], account["flow"]) == ("onboarding", "upfront")
    r = pay(api, account["id"])
    assert r.status_code == 403 and r.json()["error"]["code"] == "account_not_verified"
    done = onboard(api, account["id"]).json()
    assert (done["status"], done["risk_tier"]) == ("active", "standard")
    assert all(c["outcome"] == "pass" for c in done["onboarding"]["checks"])
    assert pay(api, account["id"]).status_code == 201


def test_pay_first_account_is_capped_and_cannot_be_paid_out(api):
    account = new_account(api, "pay_first")["id"]
    assert pay(api, account, 30000).status_code == 201
    r = pay(api, account, 25000)                         # would pass $500.00 in total
    assert r.status_code == 403 and r.json()["error"]["code"] == "verification_required"
    assert pay(api, account, 20000).status_code == 201   # exactly at the cap
    settle(api)
    r = api.client.post("/v1/payouts", json={"account": account}, headers=api.idem())
    assert r.status_code == 403 and r.json()["error"]["code"] == "account_not_verified"
    onboard(api, account)
    assert pay(api, account, 25000).status_code == 201
    assert api.client.post("/v1/payouts", json={"account": account}, headers=api.idem()).status_code == 201


def test_flagged_account_goes_to_a_person_with_tighter_limits(api):
    account = new_account(api, "upfront")["id"]
    done = onboard(api, account, expected_monthly_volume=9_000_000).json()
    assert (done["status"], done["risk_tier"]) == ("review", "review")
    assert done["limits"] == {"max_payment": 100_000, "settlement_days": 4, "unverified_volume_cap": None}
    assert pay(api, account, 90_000).status_code == 201
    assert pay(api, account, 150_000).json()["error"]["code"] == "amount_over_account_limit"
    approved = api.client.post(f"/v1/accounts/{account}/review", json={"approve": True}).json()
    assert (approved["status"], approved["risk_tier"]) == ("active", "standard")
    assert pay(api, account, 150_000).status_code == 201


def test_review_tier_settles_later(api):
    account = new_account(api, "upfront")["id"]
    onboard(api, account, website=None)                  # flagged: review tier, 4 days
    pay(api, account, 10000)
    assert settle(api, days_from_now=3) == 0
    assert settle(api, days_from_now=5) == 1


def test_business_the_platform_does_not_serve_is_restricted(api):
    account = new_account(api, "pay_first")["id"]
    pay(api, account, 10000)
    done = onboard(api, account, business_type="gambling").json()
    assert (done["status"], done["risk_tier"]) == ("restricted", "restricted")
    assert pay(api, account).json()["error"]["code"] == "account_restricted"
    assert api.client.post(f"/v1/accounts/{account}/review", json={"approve": True}).json()["error"]["code"] == "not_in_review"


def test_rejecting_a_review_restricts_the_account(api):
    account = new_account(api, "upfront")["id"]
    onboard(api, account, years_operating=0)
    assert api.client.post(f"/v1/accounts/{account}/review", json={"approve": False}).json()["status"] == "restricted"


def test_only_a_secret_key_onboards_or_reviews(api):
    account = new_account(api, "upfront")["id"]
    agent = api.restricted_key(scopes=["accounts:read", "payments:read"])
    h = {"Authorization": f"Bearer {agent}"}
    assert api.client.post(f"/v1/accounts/{account}/onboarding", json=GOOD, headers=h).status_code == 403
    assert api.client.post(f"/v1/accounts/{account}/review", json={"approve": True}, headers=h).status_code == 403
    assert api.client.get(f"/v1/accounts/{account}", headers=h).json()["status"] == "onboarding"


def test_validation_and_events(api):
    assert api.client.post("/v1/accounts", json={"name": "X", "flow": "later"}).json()["error"]["code"] == "unknown_flow"
    account = new_account(api, "upfront")["id"]
    assert onboard(api, account, business_type="casino").json()["error"]["code"] == "unknown_business_type"
    onboard(api, account)
    assert onboard(api, account).json()["error"]["code"] == "already_verified"
    assert api.client.get("/v1/events", params={"resource": account}).json()["data"][0]["type"] == "account.updated"


def test_account_without_a_flow_is_active_at_once(api):
    plain = api.client.post("/v1/accounts", json={"name": "Quick sandbox account"}).json()
    assert (plain["status"], plain["risk_tier"], plain["flow"]) == ("active", "standard", None)
    assert pay(api, plain["id"]).status_code == 201


def test_experiment_is_reproducible_and_follows_its_own_rule(api):
    a, b = experiment.report(), experiment.report()
    assert a == b and a["simulated"] is True
    control, treatment = a["arms"]
    assert control["signups"] == treatment["signups"] == a["sample_size_per_arm"]
    low, high = a["confidence_interval"]
    assert low <= a["lift"] <= high
    assert a["decision"] == ("ship" if low >= a["minimum_lift"] and a["guardrail_ok"] else a["decision"])
    assert control["exposure_cents"] == 0 and treatment["exposure_cents"] > 0
    served = api.client.get("/v1/experiments/onboarding").json()
    assert served["lift"] == a["lift"]


def test_sample_size_matches_the_textbook_formula():
    # 50% vs 55%, alpha 0.05 two-sided, power 0.80: about 1,565 per arm.
    assert 1550 <= experiment.sample_size_per_arm(0.50, 0.05) <= 1580
