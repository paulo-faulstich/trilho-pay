# Trilho Pay

A sandbox payments API for software platforms that take payments on behalf of their merchants, with a developer console and an MCP server that lets an AI agent operate the API under a restricted key.

"Trilho" is Portuguese for rail, as in payment rails.

**Status: in progress.** Simulated rails only. No real money moves, no card data is accepted, and nothing here connects to a card network or a bank. The full plan is in [docs/spec.md](docs/spec.md).

## What works today

- Payments and refunds for connected accounts, with a simulated processor driven by test tokens.
- A double-entry ledger. Balances are sums over ledger lines, never stored counters.
- Idempotency on every request that moves money.
- Secret and restricted API keys, stored hashed, with scopes and refund limits enforced on the server.
- Card numbers are rejected at the door.

## Run it

```
cd apps/api
uv sync
uv run python -m app.bootstrap        # prints a secret key once
uv run uvicorn app.main:app --port 8417
```

Interactive reference: http://127.0.0.1:8417/docs

## Tests

```
cd apps/api
uv run pytest
```

## Not built yet

Webhooks and request logs, payouts and settlement, the console, the MCP server, the eval suite, onboarding with risk tiers and the activation experiment. See the build order in the spec.
