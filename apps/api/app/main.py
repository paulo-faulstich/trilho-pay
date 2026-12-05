"""Trilho Pay sandbox API. Simulated rails: no real money, no card data."""

from __future__ import annotations

import json
import os
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager
from typing import Annotated, Iterator

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import auth, db, events, experiment, idempotency, ledger, onboarding, overview, payments, ratelimit, versions, webhooks
from .errors import ApiError, error_body, invalid, not_found
from .ids import new_id, now

@asynccontextmanager
async def lifespan(_: FastAPI):
    """Runs the webhook worker next to the API unless TRILHO_WORKER=0."""
    worker = None
    if os.environ.get("TRILHO_WORKER", "1") == "1":
        worker = webhooks.Worker()
        worker.start()
    yield
    if worker:
        worker.stop()


app = FastAPI(
    lifespan=lifespan,
    title="Trilho Pay API",
    version=versions.CURRENT,
    description="Sandbox payments API for platforms. Simulated rails, no real money, no card data.",
)


# ---------------------------------------------------------------- plumbing

UNLOGGED = ("/healthz", "/docs", "/openapi.json", "/redoc")


def write_request_log(row: tuple) -> None:
    conn = db.connect()
    try:
        db.init(conn)
        conn.execute(
            """
            INSERT INTO request_logs (id, method, path, status, api_key_id, idempotency_key,
                                      replayed, resource_id, request_body, duration_ms, created_at, run_id,
                                      api_version)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            row,
        )
    except sqlite3.OperationalError:
        pass  # logging must never fail a request
    finally:
        conn.close()


@app.middleware("http")
async def request_id_and_log(request: Request, call_next):
    """Gives every request an id and records it, failed requests included.

    The log is written after the request, in its own transaction, so a
    rolled-back request still leaves a trace. Response bodies are never
    stored: a key creation response contains a secret.
    """
    request.state.request_id = new_id("req", 12)
    started = time.monotonic()
    response = await call_next(request)
    response.headers["Request-Id"] = request.state.request_id
    response.headers[versions.HEADER] = getattr(request.state, "api_version", None) or versions.CURRENT
    rate = getattr(request.state, "rate", None)
    if rate is not None and rate.limit:
        response.headers["RateLimit-Limit"] = str(rate.limit)
        response.headers["RateLimit-Remaining"] = str(rate.remaining)
    if request.url.path.startswith(UNLOGGED):
        return response
    state = request.state
    body = getattr(state, "log_body", None)
    row = (
        state.request_id, request.method,
        request.url.path + (f"?{request.url.query}" if request.method == "GET" and request.url.query else ""),
        response.status_code,
        getattr(state, "key_id", None), request.headers.get("Idempotency-Key"),
        1 if response.headers.get("Idempotent-Replayed") else 0,
        getattr(state, "resource_id", None),
        json.dumps(body) if body is not None else None,
        int((time.monotonic() - started) * 1000), now(),
        (request.headers.get("Trilho-Run-Id") or "")[:80] or None,
        getattr(state, "api_version", None),
    )
    # In a worker thread: waiting for the write lock must not stall the event loop.
    await run_in_threadpool(write_request_log, row)
    return response


@app.exception_handler(ApiError)
async def api_error(request: Request, exc: ApiError):
    return JSONResponse(exc.body(request.state.request_id), status_code=exc.status, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    first = exc.errors()[0]
    param = ".".join(str(p) for p in first["loc"] if p != "body")
    return JSONResponse(
        error_body("invalid_request", "invalid_parameter", first["msg"], param or None,
                   request.state.request_id),
        status_code=400,
    )


def transaction(request: Request) -> Iterator[sqlite3.Connection]:
    """One transaction per request. Any error rolls every write back.

    Reads take a snapshot and never wait. Writes take the write lock up front,
    so two writers queue instead of failing halfway through.
    """
    conn = db.connect()
    db.init(conn)
    conn.execute("BEGIN" if request.method == "GET" else "BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


# scope="function": the transaction commits when the route function returns,
# before the response is sent. A client never sees a 201 for an uncommitted write.
Conn = Annotated[sqlite3.Connection, Depends(transaction, scope="function")]


def current_key(
    request: Request,
    conn: Conn,
    authorization: Annotated[str | None, Header()] = None,
    trilho_version: Annotated[
        str | None,
        Header(alias=versions.HEADER, description="API version for this request. Defaults to the key's pinned version."),
    ] = None,
) -> auth.Key:
    key = auth.authenticate(conn, authorization)
    request.state.key_id = key.id
    rate = ratelimit.hit(key.id, key.kind)
    request.state.rate = rate
    if not rate.allowed:
        raise ApiError(
            429, "rate_limit_error", "rate_limited",
            f"This key sent more than {rate.limit} requests in one second. Retry after {rate.retry_after} s.",
            headers={"Retry-After": str(rate.retry_after)},
        )
    request.state.api_version = versions.resolve(trilho_version, key.api_version)
    return key


CurrentKey = Annotated[auth.Key, Depends(current_key)]
IdemKey = Annotated[str | None, Header(alias="Idempotency-Key")]


def run_idempotent(request: Request, conn, key, idem_header, path, body: dict, action) -> JSONResponse:
    request.state.log_body = body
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
    request.state.resource_id = payload.get("id") or payload.get("error", {}).get("payment", {}).get("id")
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
    api_version: str | None = Field(default=None, description="Version to pin the key to. Defaults to the current one.")


class AccountCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    flow: str | None = Field(
        default=None,
        description="upfront or pay_first starts onboarding. Leave it out to create an account that is active at once, "
                    "which is handy in the sandbox.",
    )


class OnboardingDetails(BaseModel):
    business_type: str
    years_operating: int = Field(ge=0, le=200)
    expected_monthly_volume: int = Field(ge=0, description="In cents.")
    sells_prepaid: bool = False
    website: str | None = Field(default=None, max_length=300)


class ReviewDecision(BaseModel):
    approve: bool


class PaymentCreate(BaseModel):
    account: str
    amount: int = Field(description="In cents.")
    currency: str = "usd"
    payment_method: str = Field(description="A test token such as pm_test_approved. Never a card number.")
    description: str | None = Field(default=None, max_length=500)
    metadata: dict[str, str] = Field(default_factory=dict)


class WebhookEndpointCreate(BaseModel):
    url: str = Field(max_length=2000)
    enabled_events: list[str] = Field(default_factory=lambda: ["*"])


class PayoutCreate(BaseModel):
    account: str
    amount: int | None = Field(default=None, description="In cents. Omit to pay out everything available.")
    note: str | None = Field(default=None, max_length=1000, description="Shown to the person who approves.")


class RefundCreate(BaseModel):
    payment: str
    amount: int | None = Field(default=None, description="In cents. Omit to refund what is left.")
    reason: str | None = Field(default=None, max_length=500)
    note: str | None = Field(
        default=None, max_length=1000,
        description="Shown to the person who approves, if this refund needs approval.",
    )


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
        body.refund_limit_per_action, body.refund_limit_per_day, body.api_version,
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


account_json = onboarding.account_json


@app.post("/v1/accounts", status_code=201, tags=["Accounts"])
def create_account(body: AccountCreate, conn: Conn, key: CurrentKey):
    """Create a connected account for one of the platform's merchants."""
    auth.require_secret(key)
    account_id = new_id("acct")
    if body.flow is not None and body.flow not in onboarding.FLOWS:
        raise invalid("unknown_flow", "flow is upfront or pay_first.", "flow")
    conn.execute(
        "INSERT INTO accounts (id, name, created_at, status, flow) VALUES (?, ?, ?, ?, ?)",
        (account_id, body.name, now(), "onboarding" if body.flow else None, body.flow),
    )
    account = account_json(conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone())
    events.emit(conn, "account.created", account)
    return account


@app.get("/v1/accounts", tags=["Accounts"])
def list_accounts(conn: Conn, key: CurrentKey):
    """Every connected account with its balances, summed from the ledger."""
    auth.require(key, "accounts:read")
    rows = conn.execute("SELECT * FROM accounts ORDER BY created_at DESC").fetchall()
    paid = {
        r["account_id"]: r["total"]
        for r in conn.execute("SELECT account_id, SUM(amount) AS total FROM payouts GROUP BY account_id")
    }
    data = [
        account_json(r) | {
            "pending": ledger.credit_balance(conn, ledger.merchant_pending(r["id"])),
            "available": ledger.credit_balance(conn, ledger.merchant_available(r["id"])),
            "paid_out": paid.get(r["id"], 0),
        }
        for r in rows
    ]
    return {"object": "list", "data": data, "has_more": False}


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
    key_names = {
        r["id"]: {"name": r["name"], "kind": r["kind"]}
        for r in conn.execute("SELECT id, name, kind FROM api_keys").fetchall()
    }
    return payments.payment_json(row) | {
        "created_by": key_names.get(row["created_by_key"]),
        "refunds": [
            payments.refund_json(r) | {"created_by": key_names.get(r["created_by_key"])} for r in refunds
        ],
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


class PaymentResolve(BaseModel):
    outcome: str = Field(default="succeeded", description="succeeded or failed.")


@app.post("/v1/test_helpers/payments/{payment_id}/resolve", tags=["Test helpers"])
def resolve_payment(payment_id: str, body: PaymentResolve, conn: Conn, key: CurrentKey):
    """Answer for the simulated processor now, instead of waiting for it.

    A payment made with pm_test_processing_delay stays in processing until the
    processor answers. The worker resolves it as succeeded after 30 seconds;
    this call resolves it at once, either way, so both paths can be tested.
    """
    auth.require_secret(key)
    return payments.resolve_payment(conn, payment_id, body.outcome)


# ---------------------------------------------------------------- webhooks and events

def endpoint_json(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "object": "webhook_endpoint",
        "url": row["url"],
        "enabled_events": json.loads(row["enabled_events"]),
        "created_at": row["created_at"],
    }


@app.post("/v1/webhook_endpoints", status_code=201, tags=["Webhooks"])
def create_webhook_endpoint(body: WebhookEndpointCreate, conn: Conn, key: CurrentKey):
    """Register a URL to receive events. The signing secret is returned once."""
    auth.require_secret(key)
    if not body.url.startswith(("http://", "https://")):
        raise invalid("invalid_url", "The URL must start with http:// or https://.", "url")
    unknown = sorted(set(body.enabled_events) - events.EVENT_TYPES - {"*"})
    if unknown:
        raise invalid("unknown_event_type", "Unknown event types: " + ", ".join(unknown), "enabled_events")
    endpoint_id = new_id("we")
    signing_secret = "whsec_" + secrets.token_urlsafe(24)
    conn.execute(
        "INSERT INTO webhook_endpoints (id, url, signing_secret, enabled_events, created_at) VALUES (?, ?, ?, ?, ?)",
        (endpoint_id, body.url, signing_secret, json.dumps(sorted(body.enabled_events)), now()),
    )
    row = conn.execute("SELECT * FROM webhook_endpoints WHERE id = ?", (endpoint_id,)).fetchone()
    return endpoint_json(row) | {"signing_secret": signing_secret}


@app.get("/v1/webhook_endpoints", tags=["Webhooks"])
def list_webhook_endpoints(conn: Conn, key: CurrentKey):
    auth.require_secret(key)
    rows = conn.execute(
        "SELECT * FROM webhook_endpoints WHERE deleted_at IS NULL ORDER BY created_at DESC"
    ).fetchall()
    return {"object": "list", "data": [endpoint_json(r) for r in rows], "has_more": False}


@app.delete("/v1/webhook_endpoints/{endpoint_id}", tags=["Webhooks"])
def delete_webhook_endpoint(endpoint_id: str, conn: Conn, key: CurrentKey):
    """Stops deliveries to this endpoint. Past deliveries stay in the log."""
    auth.require_secret(key)
    row = conn.execute(
        "SELECT * FROM webhook_endpoints WHERE id = ? AND deleted_at IS NULL", (endpoint_id,)
    ).fetchone()
    if row is None:
        raise not_found("webhook endpoint", endpoint_id)
    conn.execute("UPDATE webhook_endpoints SET deleted_at = ? WHERE id = ?", (now(), endpoint_id))
    return {"id": endpoint_id, "object": "webhook_endpoint", "deleted": True}


@app.get("/v1/events", tags=["Events"])
def list_events(
    conn: Conn,
    key: CurrentKey,
    resource: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    """Newest first. Filter by the id of a payment, refund or account."""
    auth.require(key, "payments:read")
    if resource:
        rows = conn.execute(
            "SELECT * FROM events WHERE resource_id = ? ORDER BY seq DESC LIMIT ?", (resource, limit + 1)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM events ORDER BY seq DESC LIMIT ?", (limit + 1,)).fetchall()
    return page(rows, limit, events.event_json)


@app.get("/v1/webhook_deliveries", tags=["Webhooks"])
def list_webhook_deliveries(
    conn: Conn,
    key: CurrentKey,
    event: str | None = None,
    status: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    """Each delivery with every attempt made so far."""
    auth.require(key, "payments:read")
    where, args = [], []
    if event:
        where.append("event_id = ?")
        args.append(event)
    if status:
        where.append("status = ?")
        args.append(status)
    sql = "SELECT * FROM webhook_deliveries"
    if where:
        sql += " WHERE " + " AND ".join(where)
    rows = conn.execute(sql + " ORDER BY seq DESC LIMIT ?", (*args, limit + 1)).fetchall()
    return page(rows, limit, lambda r: webhooks.delivery_json(conn, r))


@app.post("/v1/webhook_deliveries/{delivery_id}/resend", tags=["Webhooks"])
def resend_webhook_delivery(delivery_id: str, conn: Conn, key: CurrentKey):
    """Queue this delivery again, whatever its status. The attempt log is kept."""
    auth.require_secret(key)
    row = conn.execute("SELECT * FROM webhook_deliveries WHERE id = ?", (delivery_id,)).fetchone()
    if row is None:
        raise not_found("webhook delivery", delivery_id)
    conn.execute(
        "UPDATE webhook_deliveries SET status = 'pending', attempts = 0, next_attempt_at = ? WHERE id = ?",
        (now(), delivery_id),
    )
    row = conn.execute("SELECT * FROM webhook_deliveries WHERE id = ?", (delivery_id,)).fetchone()
    return webhooks.delivery_json(conn, row)


@app.get("/v1/request_logs", tags=["Request logs"])
def list_request_logs(
    conn: Conn,
    key: CurrentKey,
    resource: str | None = None,
    writes_only: bool = False,
    run_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    """Every API request, newest first. Request bodies are kept; responses are not."""
    auth.require_secret(key)
    where, args = [], []
    if resource:
        where.append("resource_id = ?")
        args.append(resource)
    if writes_only:
        where.append("method != 'GET'")
    if run_id:
        where.append("run_id = ?")
        args.append(run_id)
    sql = "SELECT * FROM request_logs" + (" WHERE " + " AND ".join(where) if where else "")
    rows = conn.execute(sql + " ORDER BY seq DESC LIMIT ?", (*args, limit + 1)).fetchall()

    def to_json(r: sqlite3.Row) -> dict:
        return {
            "id": r["id"],
            "object": "request_log",
            "method": r["method"],
            "path": r["path"],
            "status": r["status"],
            "api_key": r["api_key_id"],
            "idempotency_key": r["idempotency_key"],
            "replayed": bool(r["replayed"]),
            "resource": r["resource_id"],
            "request_body": json.loads(r["request_body"]) if r["request_body"] else None,
            "duration_ms": r["duration_ms"],
            "run_id": r["run_id"],
            "api_version": r["api_version"],
            "created_at": r["created_at"],
        }

    return page(rows, limit, to_json)


@app.get("/v1/overview", tags=["Console"])
def get_overview(conn: Conn, key: CurrentKey, tz: str = "UTC"):
    """Numbers for the console. The daily chart is cut at midnight in the given time zone."""
    auth.require_secret(key)
    try:
        return overview.build(conn, tz)
    except Exception as exc:
        if type(exc).__name__ == "ZoneInfoNotFoundError":
            raise invalid("unknown_timezone", f"Unknown time zone: {tz}.", "tz") from exc
        raise


@app.post("/v1/payouts", status_code=201, tags=["Payouts"])
def create_payout(request: Request, body: PayoutCreate, conn: Conn, key: CurrentKey, idempotency_key: IdemKey = None):
    """Pay out an account's available balance. Pending funds cannot be paid out."""
    auth.require(key, "payouts:request")
    return run_idempotent(
        request, conn, key, idempotency_key, "/v1/payouts", body.model_dump(),
        lambda: payments.create_payout(conn, key, **body.model_dump()),
    )


@app.get("/v1/payouts", tags=["Payouts"])
def list_payouts(
    conn: Conn,
    key: CurrentKey,
    account: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    auth.require(key, "payouts:read")
    if account:
        rows = conn.execute(
            "SELECT * FROM payouts WHERE account_id = ? ORDER BY seq DESC LIMIT ?", (account, limit + 1)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM payouts ORDER BY seq DESC LIMIT ?", (limit + 1,)).fetchall()
    return page(rows, limit, payments.payout_json)


@app.post("/v1/settlements/run", tags=["Payouts"])
def run_settlement(conn: Conn, key: CurrentKey):
    """Settle every payment older than two days now, instead of waiting for the worker."""
    auth.require_secret(key)
    return {"object": "settlement_run", "settled": payments.settle_due(conn)}


# ---------------------------------------------------------------- approvals

def approval_view(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    names = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM api_keys")}
    body = payments.approval_json(row)
    return body | {
        "requested_by": names.get(row["requested_by_key"]),
        "decided_by": names.get(row["decided_by_key"]) if row["decided_by_key"] else None,
    }


@app.get("/v1/approvals", tags=["Approvals"])
def list_approvals(
    conn: Conn,
    key: CurrentKey,
    status: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
):
    """What restricted keys asked for and could not do alone. A restricted key sees only its own requests."""
    auth.require(key, "payments:read")
    where, args = [], []
    if status:
        where.append("status = ?")
        args.append(status)
    if key.kind != "secret":
        where.append("requested_by_key = ?")
        args.append(key.id)
    sql = "SELECT * FROM approvals" + (" WHERE " + " AND ".join(where) if where else "")
    rows = conn.execute(sql + " ORDER BY seq DESC LIMIT ?", (*args, limit + 1)).fetchall()
    return page(rows, limit, lambda r: approval_view(conn, r))


def decide(conn: sqlite3.Connection, key: auth.Key, approval_id: str, approve: bool) -> dict:
    auth.require_secret(key)
    row = conn.execute("SELECT requested_by_key FROM approvals WHERE id = ?", (approval_id,)).fetchone()
    if row is None:
        raise not_found("approval request", approval_id)
    requester = auth.key_by_id(conn, row["requested_by_key"])
    payments.decide_approval(conn, key, requester, approval_id, approve)
    return approval_view(conn, conn.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone())


@app.post("/v1/approvals/{approval_id}/approve", tags=["Approvals"])
def approve_request(approval_id: str, conn: Conn, key: CurrentKey):
    """Carry out what was asked. Only a secret key, which is to say a person, can do this."""
    return decide(conn, key, approval_id, True)


@app.post("/v1/approvals/{approval_id}/reject", tags=["Approvals"])
def reject_request(approval_id: str, conn: Conn, key: CurrentKey):
    return decide(conn, key, approval_id, False)


# ---------------------------------------------------------------- onboarding and the experiment

@app.get("/v1/accounts/{account_id}", tags=["Accounts"])
def get_account(account_id: str, conn: Conn, key: CurrentKey):
    """An account with its status, risk tier, limits and the checks behind them."""
    auth.require(key, "accounts:read")
    row = conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
    if row is None:
        raise not_found("account", account_id)
    return account_json(row) | {
        "pending": ledger.credit_balance(conn, ledger.merchant_pending(account_id)),
        "available": ledger.credit_balance(conn, ledger.merchant_available(account_id)),
    }


@app.post("/v1/accounts/{account_id}/onboarding", tags=["Accounts"])
def submit_onboarding(account_id: str, body: OnboardingDetails, conn: Conn, key: CurrentKey):
    """Send the merchant's details. Simulated checks set the risk tier, and the tier sets the limits."""
    auth.require_secret(key)
    if body.business_type not in onboarding.BUSINESS_TYPES:
        raise invalid("unknown_business_type", "business_type is one of: " + ", ".join(onboarding.BUSINESS_TYPES), "business_type")
    return onboarding.submit(conn, account_id, body.model_dump())


@app.post("/v1/accounts/{account_id}/review", tags=["Accounts"])
def review_account(account_id: str, body: ReviewDecision, conn: Conn, key: CurrentKey):
    """A person approves or restricts an account the checks flagged."""
    auth.require_secret(key)
    return onboarding.decide(conn, account_id, body.approve)


@app.get("/v1/experiments/onboarding", tags=["Console"])
def onboarding_experiment(key: CurrentKey, conn: Conn):
    """The onboarding A/B test, on simulated accounts. Same seed, same result."""
    auth.require_secret(key)
    return experiment.report()


# ---------------------------------------------------------------- agent runs

class AgentRunCreate(BaseModel):
    task: str = Field(min_length=1, max_length=4000, description="The request the agent was given, word for word.")
    model: str | None = Field(default=None, max_length=120)


class AgentRunFinish(BaseModel):
    summary: str = Field(max_length=4000, description="What the agent said when it stopped.")


def agent_run_json(conn: sqlite3.Connection, row: sqlite3.Row, with_steps: bool = False) -> dict:
    key = auth.key_by_id(conn, row["api_key_id"])
    logs = conn.execute(
        "SELECT * FROM request_logs WHERE run_id = ? AND path NOT LIKE '/v1/agent_runs%' ORDER BY seq", (row["id"],)
    ).fetchall()
    writes = [r for r in logs if r["method"] != "GET"]
    body = {
        "id": row["id"],
        "object": "agent_run",
        "task": row["task"],
        "model": row["model"],
        "summary": row["summary"],
        "status": row["status"],
        "api_key": row["api_key_id"],
        "api_key_name": key.name if key else None,
        "calls": len(logs),
        # 201 is a change that happened; 202 is a request now waiting for a person.
        "executed": sum(1 for r in writes if r["status"] == 201),
        "waiting_for_approval": sum(1 for r in writes if r["status"] == 202),
        "refused": sum(1 for r in writes if r["status"] >= 400),
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
    }
    if with_steps:
        body["steps"] = [
            {
                "id": r["id"], "method": r["method"], "path": r["path"], "status": r["status"],
                "resource": r["resource_id"], "request_body": json.loads(r["request_body"]) if r["request_body"] else None,
                "duration_ms": r["duration_ms"], "created_at": r["created_at"],
            }
            for r in logs
        ]
    return body


@app.post("/v1/agent_runs", status_code=201, tags=["Agent runs"])
def start_agent_run(body: AgentRunCreate, conn: Conn, key: CurrentKey):
    """Record that an agent started working on a request.

    Whatever runs the agent calls this with the key the agent holds, then sends
    the returned id as `Trilho-Run-Id` on every call. The steps of a run are
    not reported by the agent: they are the request log, as the API saw it.
    """
    run_id = new_id("run")
    conn.execute(
        "INSERT INTO agent_runs (id, api_key_id, task, model, status, started_at) VALUES (?, ?, ?, ?, 'running', ?)",
        (run_id, key.id, body.task, body.model, now()),
    )
    return agent_run_json(conn, conn.execute("SELECT * FROM agent_runs WHERE id = ?", (run_id,)).fetchone())


@app.post("/v1/agent_runs/{run_id}/finish", tags=["Agent runs"])
def finish_agent_run(run_id: str, body: AgentRunFinish, conn: Conn, key: CurrentKey):
    """Record what the agent said when it stopped. Only the key that started the run can finish it."""
    row = conn.execute("SELECT * FROM agent_runs WHERE id = ?", (run_id,)).fetchone()
    if row is None or row["api_key_id"] != key.id:
        raise not_found("agent run", run_id)
    conn.execute(
        "UPDATE agent_runs SET summary = ?, status = 'finished', finished_at = ? WHERE id = ?", (body.summary, now(), run_id)
    )
    return agent_run_json(conn, conn.execute("SELECT * FROM agent_runs WHERE id = ?", (run_id,)).fetchone())


@app.get("/v1/agent_runs", tags=["Agent runs"])
def list_agent_runs(conn: Conn, key: CurrentKey, limit: Annotated[int, Query(ge=1, le=100)] = 20):
    """Agent runs, newest first."""
    auth.require_secret(key)
    rows = conn.execute("SELECT * FROM agent_runs ORDER BY seq DESC LIMIT ?", (limit + 1,)).fetchall()
    return page(rows, limit, lambda r: agent_run_json(conn, r))


@app.get("/v1/agent_runs/{run_id}", tags=["Agent runs"])
def get_agent_run(run_id: str, conn: Conn, key: CurrentKey):
    """One run: the request, every API call the agent's key made under it, and what the agent said."""
    auth.require_secret(key)
    row = conn.execute("SELECT * FROM agent_runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        raise not_found("agent run", run_id)
    return agent_run_json(conn, row, with_steps=True)
