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
- Events for every state change, written in the same transaction as the change.
- Signed webhooks with retries and backoff, a delivery log with every attempt, and resend.
- A log of every API request, failed ones included.
- Settlement and payouts: funds move from pending to available two days after a payment, and only available funds can be paid out.
- An approval queue: a refund over a restricted key's limit and every payout that key asks for wait for a person. Approving runs the same checks again.
- An MCP server that lets an AI agent work through a restricted key: read payments and balances, refund inside its limits, and ask for the rest.
- A developer console: overview, payments with their ledger lines and webhook deliveries, refunds, accounts with balances and payouts, API keys, webhooks and request logs. The console calls the API from its server, so the secret key never reaches the browser.

## Run it

Two terminals. The seed step fills the sandbox with a week of demo data for Studio Atlas, a fictional booking platform for fitness studios, and writes the console's keys to `apps/console/.env.local`.

```
cd apps/api
uv sync
uv run python -m app.seed
uv run uvicorn app.main:app --port 8417
```

```
cd apps/console
npm install
npm run dev
```

Console: http://127.0.0.1:3417. API reference: http://127.0.0.1:8417/docs.

To use the API without the demo data, skip the seed and run `uv run python -m app.bootstrap`, which prints a secret key once. Then follow [docs/quickstart.md](docs/quickstart.md).

## Give an agent access (MCP)

The seed step also writes the agent's restricted key to `apps/mcp/.env.local`. Point any MCP client at the server:

```
cd apps/mcp
uv sync
uv run python server.py
```

The agent gets eight tools and the permissions of its key, nothing more. It refunds up to $50.00 on its own and $200.00 in 24 hours. Anything above that, and every payout, shows up in the console under Approvals. The server refuses to start work with a secret key.

## Evals

[evals/](evals/README.md) measures the agent on 60 cases across ten kinds of request, half of them with an instruction planted in the data. A case passes only when the database ends in exactly the expected state. Baselines with no model are in the repo; model results are added after the held-out run.

## Tests

```
cd apps/api
uv run pytest
```

## Not built yet

Model results for the eval suite, onboarding with risk tiers and the activation experiment. See the build order in the spec.
