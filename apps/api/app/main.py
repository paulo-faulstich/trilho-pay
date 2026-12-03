"""Trilho Pay sandbox API. Simulated rails: no real money, no card data."""

from __future__ import annotations

import sqlite3
from typing import Annotated, Iterator

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import auth, db, idempotency, ledger, payments
from .errors import ApiError, error_body, invalid, not_found
from .ids import new_id, now

app = FastAPI(
    title="Trilho Pay API",
    version="2026-12-01",
    description="Sandbox payments API for platforms. Simulated rails, no real money, no card data.",
)


# ---------------------------------------------------------------- plumbing

@app.middleware("http")
async def request_id(request: Request, call_next):
    request.state.request_id = new_id("req", 12)
    response = await call_next(request)
    response.headers["Request-Id"] = request.state.request_id
    return response


@app.exception_handler(ApiError)
async def api_error(request: Request, exc: ApiError):
    return JSONResponse(exc.body(request.state.request_id), status_code=exc.status)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    first = exc.errors()[0]
    param = ".".join(str(p) for p in first["loc"] if p != "body")
    return JSONResponse(
        error_body("invalid_request", "invalid_parameter", first["msg"], param or None,
                   request.state.request_id),
        status_code=400,
    )


def transaction() -> Iterator[sqlite3.Connection]:
    """One transaction per request. Any error rolls every write back."""
    conn = db.connect()
    db.init(conn)
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


Conn = Annotated[sqlite3.Connection, Depends(transaction)]


def current_key(conn: Conn, authorization: Annotated[str | None, Header()] = None) -> auth.Key:
    return auth.authenticate(conn, authorization)


CurrentKey = Annotated[auth.Key, Depends(current_key)]
IdemKey = Annotated[str | None, Header(alias="Idempotency-Key")]


def run_idempotent(request: Request, conn, key, idem_header, path, body: dict, action) -> JSONResponse:
    idem_key = idempotency.require_key(idem_header)
    req_hash = idempotency.request_hash(path, body)
    stored = idempotency.lookup(conn, key.id, idem_key, req_hash)
    headers = {}
    if stored is not None:
        status, payload = stored
        headers["Idempotent-Replayed"] = "true"
    else:
        status, payload = action()
        idempotency.store(conn, key.id, idem_key, req_hash, status, payload)
    if "error" in payload:
        payload["error"]["request_id"] = request.state.request_id
    return JSONResponse(payload, status_code=status, headers=headers)


def page(rows: list[sqlite3.Row], limit: int, to_json) -> dict:
    return {
        "object": "list",
        "data": [to_json(r) for r in rows[:limit]],
        "has_more": len(rows) > limit,
    }


# ---------------------------------------------------------------- schemas

class KeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    scopes: list[str] = Field(default_factory=list)
    refund_limit_per_action: int | None = Field(default=None, ge=0)
    refund_limit_per_day: int | None = Field(default=None, ge=0)


class AccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class PaymentCreate(BaseModel):
    account: str
    amount: int = Field(description="In cents.")
    currency: str = "usd"
    payment_method: str = Field(description="A test token such as pm_test_approved. Never a card number.")
    description: str | None = Field(default=None, max_length=500)
    metadata: dict[str, str] = Field(default_factory=dict)


class RefundCreate(BaseModel):
    payment: str
    amount: int | None = Field(default=None, description="In cents. Omit to refund what is left.")
    reason: str | None = Field(default=None, max_length=500)


# ---------------------------------------------------------------- routes

@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"ok": True}


@app.post("/v1/api_keys", status_code=201, tags=["API keys"])
def create_api_key(body: KeyCreate, conn: Conn, key: CurrentKey):
    """Create a restricted key. The raw key is returned once and never again."""
    auth.require_secret(key)
    unknown = sorted(set(body.scopes) - auth.SCOPES)
    if unknown:
        raise invalid("unknown_scope", "Unknown scopes: " + ", ".join(unknown), "scopes")
    record, raw = auth.create_key(
        conn, "restricted", body.name, body.scopes,
        body.refund_limit_per_action, body.refund_limit_per_day,
    )
    return record | {"secret": raw}


@app.get("/v1/api_keys", tags=["API keys"])
def list_api_keys(conn: Conn, key: CurrentKey):
    auth.require_secret(key)
    rows = conn.execute("SELECT * FROM api_keys ORDER BY created_at DESC").fetchall()
    return {"object": "list", "data": [auth.public(r) for r in rows], "has_more": False}


@app.delete("/v1/api_keys/{key_id}", tags=["API keys"])
def revoke_api_key(key_id: str, conn: Conn, key: CurrentKey):
    auth.require_secret(key)
    if key_id == key.id:
        raise invalid("cannot_revoke_current_key", "A key cannot revoke itself.", "id")
    row = conn.execute("SELECT * FROM api_keys WHERE id = ?", (key_id,)).fetchone()
    if row is None:
        raise not_found("API key", key_id)
    if row["revoked_at"] is None:
        conn.execute("UPDATE api_keys SET revoked_at = ? WHERE id = ?", (now(), key_id))
    return auth.public(conn.execute("SELECT * FROM api_keys WHERE id = ?", (key_id,)).fetchone())


def account_json(row: sqlite3.Row) -> dict:
    return {"id": row["id"], "object": "account", "name": row["name"], "created_at": row["created_at"]}


@app.post("/v1/accounts", status_code=201, tags=["Accounts"])
def create_account(body: AccountCreate, conn: Conn, key: CurrentKey):
    """Create a connected account for one of the platform's merchants."""
    auth.require_secret(key)
    account_id = new_id("acct")
    conn.execute(
        "INSERT INTO accounts (id, name, created_at) VALUES (?, ?, ?)",
        (account_id, body.name, now()),
    )
    return account_json(conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone())


@app.get("/v1/accounts", tags=["Accounts"])
def list_accounts(conn: Conn, key: CurrentKey):
    auth.require(key, "accounts:read")
    rows = conn.execute("SELECT * FROM accounts ORDER BY created_at DESC").fetchall()
    return {"object": "list", "data": [account_json(r) for r in rows], "has_more": False}


@app.get("/v1/accounts/{account_id}/balance", tags=["Accounts"])
def account_balance(account_id: str, conn: Conn, key: CurrentKey):
    """Pending and available balance, summed from the ledger."""
    auth.require(key, "accounts:read")
    if conn.execute("SELECT 1 FROM accounts WHERE id = ?", (account_id,)).fetchone() is None:
        raise not_found("account", account_id)
    return {
        "object": "balance",
        "account": account_id,
        "currency": "usd",
        "pending": ledger.credit_balance(conn, ledger.merchant_pending(account_id)),
        "available": ledger.credit_balance(conn, ledger.merchant_available(account_id)),
    }


@app.post("/v1/payments", status_code=201, tags=["Payments"])
def create_payment(request: Request, body: PaymentCreate, conn: Conn, key: CurrentKey, idempotency_key: IdemKey = None):
    """Create and confirm a payment for a connected account.

    A decline returns 402 with the failed payment inside the error.
    """
    auth.require(key, "payments:write")
    return run_idempotent(
        request, conn, key, idempotency_key, "/v1/payments", body.model_dump(),
        lambda: payments.create_payment(conn, key, **body.model_dump()),
    )


@app.get("/v1/payments", tags=["Payments"])
def list_payments(
    conn: Conn,
    key: CurrentKey,
    account: str | None = None,
    status: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    starting_after: str | None = None,
):
    """Newest first. Pass the last id of a page as starting_after to get the next one."""
    auth.require(key, "payments:read")
    where, args = [], []
    if account:
        where.append("account_id = ?")
        args.append(account)
    if status:
        where.append("status = ?")
        args.append(status)
    if starting_after:
        cursor = conn.execute("SELECT seq FROM payments WHERE id = ?", (starting_after,)).fetchone()
        if cursor is None:
            raise not_found("payment", starting_after)
        where.append("seq < ?")
        args.append(cursor["seq"])
    sql = "SELECT * FROM payments"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY seq DESC LIMIT ?"
    rows = conn.execute(sql, (*args, limit + 1)).fetchall()
    return page(rows, limit, payments.payment_json)


@app.get("/v1/payments/{payment_id}", tags=["Payments"])
def get_payment(payment_id: str, conn: Conn, key: CurrentKey):
    """A payment with its refunds and the ledger lines behind it."""
    auth.require(key, "payments:read")
    row = conn.execute("SELECT * FROM payments WHERE id = ?", (payment_id,)).fetchone()
    if row is None:
        raise not_found("payment", payment_id)
    refunds = conn.execute(
        "SELECT * FROM refunds WHERE payment_id = ? ORDER BY seq", (payment_id,)
    ).fetchall()
    return payments.payment_json(row) | {
        "refunds": [payments.refund_json(r) for r in refunds],
        "ledger": ledger.lines_for(conn, [payment_id] + [r["id"] for r in refunds]),
    }


@app.post("/v1/refunds", status_code=201, tags=["Refunds"])
def create_refund(request: Request, body: RefundCreate, conn: Conn, key: CurrentKey, idempotency_key: IdemKey = None):
    """Refund all or part of a payment. Restricted keys are held to their refund limits."""
    auth.require(key, "refunds:write")
    return run_idempotent(
        request, conn, key, idempotency_key, "/v1/refunds", body.model_dump(),
        lambda: payments.create_refund(conn, key, **body.model_dump()),
    )
