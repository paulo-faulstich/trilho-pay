# Platform guide

## What works today

- Payments and refunds for connected accounts, with a simulated processor driven by test tokens. A payment the processor leaves in `processing` moves no money until it resolves: the worker resolves it after 30 seconds, or a test helper resolves it at once as succeeded or failed. Either way a webhook goes out.
- A double-entry ledger. Balances are sums over ledger lines, never stored counters.
- Idempotency on every request that moves money.
- Secret and restricted API keys, stored hashed, with scopes and refund limits enforced on the server.
- Dated API versions: each key is pinned to the version current when it was made, a `Trilho-Version` header can ask for another, and every response says which version answered.
- Rate limits per key: 100 requests per second for a secret key, 25 for a restricted key. Over that, 429 with `Retry-After`; a refused write can be retried with the same `Idempotency-Key`.
- Card numbers are rejected at the door.
- Events for every state change, written in the same transaction as the change.
- Signed webhooks with retries and backoff, a delivery log with every attempt, and resend.
- A log of every API request, failed ones included.
- Settlement and payouts: funds move from pending to available two days after a payment, and only available funds can be paid out.
- An approval queue: a refund over a restricted key's limit and every payout that key asks for wait for a person. Approving runs the same checks again.
- Onboarding with risk tiers: a connected account starts in one of two flows, simulated checks set its tier, and the tier sets its payment limit and how long its funds take to settle. Flagged accounts wait for a person.
- An onboarding experiment on simulated accounts, with the metric, guardrail, sample size and decision rule fixed before the run.
- An MCP server that lets an AI agent work through a restricted key: read payments and balances, refund inside its limits, and ask for the rest.
- Agent runs: each request given to the agent is recorded with every API call its key made and what it answered. The steps come from the API's request log, not from the agent's own account.
- A console for developers and operations: overview, payments with their ledger lines and webhook deliveries, refunds, accounts with balances, payouts and onboarding, the experiment, API keys, webhooks and request logs. The console calls the API from its server, so the secret key never reaches the browser.

## Give an agent access (MCP)

The seed step also writes the agent's restricted key to `apps/mcp/.env.local`. Point any MCP client at the server:

```
cd apps/mcp
uv sync
uv run python server.py
```

The agent gets eight tools and the permissions of its key, nothing more. It refunds up to $50.00 on its own and $200.00 in 24 hours. Anything above that, and every payout, shows up in the console under Approvals. The server refuses to start work with a secret key.

### See the agent work

With the API running and seeded, this gives the agent the three requests the demo data was written for. It calls the Anthropic API (set `ANTHROPIC_API_KEY`, or put it in `evals/.env.local`) and costs a few cents:

```
cd evals
uv sync
uv run python live.py --demo
```

Each run then shows in the console under Agent: the request, the calls, the answer. Pass your own request in quotes instead of `--demo` to try another.

## Tests

```
cd apps/api
uv run pytest
```

## Not built yet

A second API version, so there is nothing yet to translate between versions. Rate limits are counted in memory, which holds for one API process; several processes would need a shared counter.

[Back to Trilho Pay](../README.md)
