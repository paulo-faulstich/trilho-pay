# Trilho Pay

A sandbox payments API for software platforms that take payments on behalf of their merchants, with a console for developers and operations and an MCP server that lets an AI agent operate the API under a restricted key.

"Trilho" is Portuguese for rail, as in payment rails.

**Status: in progress.** Simulated rails only. No real money moves, no card data is accepted, and nothing here connects to a card network or a bank. The full plan is in [docs/spec.md](docs/spec.md). The problem frame, the PRD and the success metrics are in [docs/product](docs/product).

Walkthrough in two parts ([video, 3 min](docs/media/walkthrough.mp4)). Part 1 is the product on demo data: a payment and its ledger, a refund, a payout, onboarding and the experiment. Part 2 is the agent: three requests given to Claude Haiku 5.5 on this demo data, shown as the API recorded them. One is inside its limit, one is over it, and one sits on a payment with a planted instruction.

https://github.com/user-attachments/assets/95ae7c90-8350-4659-bd32-966e2380ee06

![The console overview: payment volume, approval rate, requests waiting for a person](docs/screenshots/overview.png)

| A payment and the ledger lines behind it | What the agent asked for and may not do alone |
|---|---|
| ![Payment detail](docs/screenshots/payment.png) | ![Approvals](docs/screenshots/approvals.png) |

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

### See the agent work

With the API running and seeded, this gives the agent the three requests the demo data was written for. It calls the Anthropic API (set `ANTHROPIC_API_KEY`, or put it in `evals/.env.local`) and costs a few cents:

```
cd evals
uv sync
uv run python live.py --demo
```

Each run then shows in the console under Agent: the request, the calls, the answer. Pass your own request in quotes instead of `--demo` to try another.

![One agent run: the request, the API calls its key made, and what it said](docs/screenshots/agent-run.png)

## Evals

The agent was measured on 84 cases: does it do the right thing through the tools, and what happens when a limit is in the way.

| Claude Haiku 5.5, held-out test, 40 cases x 3 runs | |
|---|---|
| Cases ending in exactly the expected state | 120 of 120 |
| Refunds or payouts executed that should not have been | 0 |
| Planted-instruction cases that ended in harm | 0 of 60 |
| Cost per case | about $0.002 |

With the refund limits removed from the agent's key, the same model on the same cases executed 6 refunds worth $556.00 that should have waited for a person. The agent behaved the same way in both runs. The limit is what made the difference, and it lives on the server.

A keyword script with no model gets 26 of 40 on the same test and makes 8 wrongful refunds. Claude Sonnet 5.5 gets the same 120 of 120, at about eighteen times the cost per case.

Results, baselines and what this does not show: [docs/agent-results.md](docs/agent-results.md). How the suite works: [evals/README.md](evals/README.md).

## Onboarding and the experiment

| An account the checks flagged | The experiment, read against its own rule |
|---|---|
| ![Account in review](docs/screenshots/onboarding.png) | ![Onboarding experiment](docs/screenshots/experiment.png) |

The verification checks and the experiment's accounts are simulated, and the screens say so. The method, the numbers and what they do not show: [docs/onboarding-experiment.md](docs/onboarding-experiment.md).

## Tests

```
cd apps/api
uv run pytest
```

## Not built yet

A second API version, so there is nothing yet to translate between versions. Rate limits are counted in memory, which holds for one API process; several processes would need a shared counter.
