import pytest
from fastapi.testclient import TestClient

from app import auth, db
from app.main import app


@pytest.fixture
def api(tmp_path, monkeypatch):
    """A fresh database, a secret key and one connected account."""
    path = str(tmp_path / "test.db")
    monkeypatch.setenv("TRILHO_DB", path)
    conn = db.connect(path)
    db.init(conn)
    _, secret = auth.create_key(conn, "secret", "test secret")
    conn.close()
    client = TestClient(app)
    client.headers["Authorization"] = f"Bearer {secret}"
    account = client.post("/v1/accounts", json={"name": "Cadence Cycling"}).json()["id"]
    return Api(client, account, path)


class Api:
    def __init__(self, client, account, path):
        self.client = client
        self.account = account
        self.path = path
        self._n = 0

    def idem(self) -> dict:
        self._n += 1
        return {"Idempotency-Key": f"test-{self._n}"}

    def pay(self, amount=31000, method="pm_test_approved", headers=None, **extra):
        body = {"account": self.account, "amount": amount, "payment_method": method} | extra
        return self.client.post("/v1/payments", json=body, headers=headers or self.idem())

    def refund(self, payment, amount=None, headers=None, auth=None):
        body = {"payment": payment} | ({"amount": amount} if amount is not None else {})
        h = dict(headers or self.idem())
        if auth:
            h["Authorization"] = f"Bearer {auth}"
        return self.client.post("/v1/refunds", json=body, headers=h)

    def balance(self):
        return self.client.get(f"/v1/accounts/{self.account}/balance").json()

    def restricted_key(self, **body):
        return self.client.post("/v1/api_keys", json={"name": "agent"} | body).json()["secret"]

    def ledger_totals(self):
        from app import ledger
        conn = db.connect(self.path)
        try:
            return ledger.totals(conn)
        finally:
            conn.close()
