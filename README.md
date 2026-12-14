# Trilho Pay

**When should an AI agent ask before it pays?** Trilho Pay is a payments sandbox for exploring that question from both sides of checkout. All transactions are simulated. No real money moves.

## Consumer side · One pass, two decisions

<details>
<summary><picture><img src="docs/media/consumer.svg" width="95%" alt="Expand consumer checkout demo, 45 seconds with English narration"></picture></summary>

**Consumer checkout · 0:45** · English narration

https://github.com/user-attachments/assets/38bcf51f-f884-4563-a858-81cfa9bb6bb8

</details>

**Did I just pay twice?** If checkout freezes and I tap again, both requests carry the same reference. The second tap returns the original payment.

**Did I agree to that price?** I asked my assistant to renew my yoga pass. I never said it could spend $120. At 0:17 the demo switches to the agent and shows what changes when the payment system enforces a limit.

| Same $120 renewal | Outcome | Charged |
| --- | --- | ---: |
| No spending limit | Paid once | $120 |
| $50 limit | Waiting for my approval | $0 |

I’d let the agent handle purchases within the limit and keep the extra tap above it. Asking every time defeats the purpose of delegating. Skipping approval above the limit makes the budget meaningless.

The video illustrates a scripted checkout simulation. It tests payment rules, not a model’s judgment. The setup below runs the merchant platform.

## Merchant side · What happens when we remove the limit?

A merchant can delegate refunds to an agent through a restricted API key. The server checks each request against a $50 refund limit and a $200 daily cap. Payouts always require approval.

<details>
<summary><picture><img src="docs/media/merchant.svg" width="95%" alt="Expand merchant console demo, 3 minutes 4 seconds with on-screen captions and no audio"></picture></summary>

**Merchant console · 3:04** · Silent with on-screen captions

https://github.com/user-attachments/assets/8d5fad05-0275-4441-aeb8-598ab719ac4b

</details>

In **20 development cases** with Claude Haiku 5.5, removing the refund limits let six refunds totaling **$556** go through without the required approval. With the limits in place, none did.

In a separate held-out test, the agent reached the expected state in **120 of 120 runs** across 40 cases with limits enabled. These results cover simulated merchant tasks.

[Evaluation results and limitations](docs/agent-results.md) · [Test design](evals/README.md) · [Console screenshots](docs/console-tour.md)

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

## Explore the project

- [Product decisions](docs/product/README.md) · Problem, requirements and success metrics
- [Platform guide](docs/platform-guide.md) · Payments, ledger, webhooks, MCP tools and tests
- [API specification](docs/spec.md) · Design and implementation plan
- [Onboarding experiment](docs/onboarding-experiment.md) · Simulated accounts, decision rule and results
