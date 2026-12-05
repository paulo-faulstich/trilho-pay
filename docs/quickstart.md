# Quickstart: your first payment

Everything here runs on your machine against simulated rails. No real money moves.

## 1. Start the API

```
cd apps/api
uv sync
uv run python -m app.bootstrap        # prints your secret key once
uv run uvicorn app.main:app --port 8417
```

Put the key in your shell so the commands below can use it:

```
export TRILHO_KEY=tp_test_sk_your_key_here
```

## 2. Create a connected account

A connected account is one of your merchants.

```
curl -s -X POST http://127.0.0.1:8417/v1/accounts \
  -H "Authorization: Bearer $TRILHO_KEY" \
  -H "Content-Type: application/json" \
  -d '{"name": "Cadence Cycling"}'
```

Copy the `id` from the response. It starts with `acct_`.

## 3. Create a payment

Amounts are in cents. The payment method is a test token, never a card number.

```
curl -s -X POST http://127.0.0.1:8417/v1/payments \
  -H "Authorization: Bearer $TRILHO_KEY" \
  -H "Idempotency-Key: booking-58121" \
  -H "Content-Type: application/json" \
  -d '{"account": "acct_your_account_id", "amount": 31000, "payment_method": "pm_test_approved", "description": "Spin class, 4 guests"}'
```

You get a payment with `status: succeeded`, `fee: 929` and `net: 30071`.

Run the same command again. You get the same payment back with the header `Idempotent-Replayed: true`, and nothing is charged twice. That is what the `Idempotency-Key` is for: if your request times out, retry it with the same key.

## 4. Try the other outcomes

| Token | Result |
|---|---|
| `pm_test_approved` | Succeeds |
| `pm_test_declined_insufficient_funds` | 402, decline code `insufficient_funds` |
| `pm_test_declined_do_not_honor` | 402, decline code `do_not_honor` |
| `pm_test_timeout` | 402, decline code `processor_timeout` |
| `pm_test_processing_delay` | `processing`, then `succeeded` after 30 seconds |

Use a new `Idempotency-Key` for each new payment.

A payment in `processing` moves no money and cannot be refunded yet. Listen for `payment.succeeded` or `payment.failed` instead of polling. To see both endings without waiting, answer for the processor yourself:

```
curl -s -X POST http://127.0.0.1:8417/v1/test_helpers/payments/pay_your_payment_id/resolve \
  -H "Authorization: Bearer $TRILHO_KEY" \
  -H "Content-Type: application/json" \
  -d '{"outcome": "failed"}'
```

## 5. Refund part of it

```
curl -s -X POST http://127.0.0.1:8417/v1/refunds \
  -H "Authorization: Bearer $TRILHO_KEY" \
  -H "Idempotency-Key: refund-58121-1" \
  -H "Content-Type: application/json" \
  -d '{"payment": "pay_your_payment_id", "amount": 4000, "reason": "One guest cancelled"}'
```

Then look at the payment. It shows the refund and the ledger lines behind every cent:

```
curl -s http://127.0.0.1:8417/v1/payments/pay_your_payment_id -H "Authorization: Bearer $TRILHO_KEY"
```

## 6. Receive webhooks

Register a URL. The response includes a `signing_secret`, shown once.

```
curl -s -X POST http://127.0.0.1:8417/v1/webhook_endpoints \
  -H "Authorization: Bearer $TRILHO_KEY" \
  -H "Content-Type: application/json" \
  -d '{"url": "http://127.0.0.1:9000/hooks"}'
```

Every event is sent as a POST with a `Trilho-Signature: t=<timestamp>,v1=<signature>` header. Verify it before trusting the body:

```python
import hashlib, hmac, time

def verify(signing_secret: str, raw_body: bytes, header: str) -> bool:
    parts = dict(p.split("=", 1) for p in header.split(","))
    timestamp = int(parts["t"])
    if abs(time.time() - timestamp) > 300:          # older than five minutes: reject
        return False
    expected = hmac.new(
        signing_secret.encode(), f"{timestamp}.".encode() + raw_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, parts["v1"])
```

Three things to know:

- Answer with any 2xx within 5 seconds. Anything else is retried up to 8 times, after 10 seconds, 1 minute, 5 minutes, 30 minutes, 2 hours, 6 hours and 12 hours.
- Delivery is at least once. Use the event `id` to ignore an event you already handled.
- `GET /v1/webhook_deliveries` shows every attempt, and `POST /v1/webhook_deliveries/{id}/resend` sends one again.

## 7. Give an agent a restricted key

A restricted key carries scopes and refund limits. The limits are enforced on the server.

```
curl -s -X POST http://127.0.0.1:8417/v1/api_keys \
  -H "Authorization: Bearer $TRILHO_KEY" \
  -H "Content-Type: application/json" \
  -d '{"name": "support agent", "scopes": ["payments:read", "refunds:write"], "refund_limit_per_action": 5000, "refund_limit_per_day": 20000}'
```

With this key, a refund of $50.00 or less goes through. A larger one answers 202 with an `approval_request`: nothing is refunded until a person approves it with `POST /v1/approvals/{id}/approve` or in the console. The same happens once the key has refunded $200.00 in 24 hours, however the refunds are split.

## 8. Versions and rate limits

Every response carries `Trilho-Version`, the API version that answered. Your key is pinned to the version current when you created it, so later changes do not break you; send `Trilho-Version: 2026-12-01` to ask for a version explicitly.

A secret key can send 100 requests per second and a restricted key 25. Over that the API answers 429 with `Retry-After`. Responses carry `RateLimit-Limit` and `RateLimit-Remaining`. A write refused with 429 did nothing, so retry it with the same `Idempotency-Key`.

The full reference is at http://127.0.0.1:8417/docs while the API is running.
