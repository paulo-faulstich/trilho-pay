# Trilho Pay - Product Requirements Document

**Version:** 1.0

**Status:** built; this document describes what is in the repository

**Date:** 3 December 2026

**Problem frame:** [problem-frame.md](problem-frame.md)

## 1. Product vision

A payments API a platform can hand to an AI agent. The platform integrates once, onboards its merchants, and lets an agent handle routine refund requests, knowing the agent cannot move more money than a person allowed.

## 2. Goal of this increment

Show, on simulated rails, that the limits hold: an agent working through a restricted key completes routine requests, is stopped by the server above its limits, and ignores instructions planted in the data it reads. Measure it on cases the prompt was never tuned on.

## 3. Personas and permissions

| Persona | Key | Can | Cannot |
|---|---|---|---|
| Platform developer | Secret | Everything in the API, including keys and webhooks | n/a |
| Platform operations | Secret, through the console | Create and refund payments, pay out, approve or reject the agent's requests, review flagged accounts | n/a |
| AI agent | Restricted | Read payments, balances and deliveries; refund up to $50.00 per action and $200.00 in 24 hours; ask for a larger refund or a payout | Manage keys, webhooks, limits or accounts; pay out alone |
| Connected merchant | None | Is onboarded and paid | Log in. Out of scope |

## 4. Functional scope

### 4.1 Payments, refunds and the ledger
Payments in USD cents for a connected account, with a 2.9% + 30 cent platform fee. Full and partial refunds. Every movement writes balanced double-entry lines, and balances are read from them.

### 4.2 Safe retries and credentials
An idempotency key on every write. Secret and restricted keys, shown once and stored hashed, with scopes and refund limits on restricted keys.

### 4.3 Events and webhooks
An event for every change, written with the change itself. Signed deliveries with retries and backoff, a delivery log and a resend.

### 4.4 Settlement and payouts
Funds move from pending to available after a settlement delay that depends on the account's risk tier. Only available funds can be paid out.

### 4.5 Agent access
An MCP server with eight tools over the public API. It refuses a secret key. Requests above a limit become approval requests. Each run is recorded with the request, every API call made under it and the agent's answer.

### 4.6 Onboarding and risk tiers
Two onboarding flows. Simulated checks set a tier (standard, review, restricted), and the tier sets the largest payment and the settlement delay. Flagged accounts wait for a person.

### 4.7 Console
Overview, Payments, Accounts, Agent runs, Approvals, Experiment, API keys, Webhooks and Logs, for developers and operations.

## 5. Main flows

1. **A payment:** the platform creates a payment; the ledger records the customer's funds, the fee and the merchant's pending balance; a signed event is delivered.
2. **A routine refund by the agent:** the agent finds the payment, asks for a refund inside its limit, and the server executes it.
3. **A refund over the limit:** the server answers 202 with an approval request; a person approves it in the console; the same checks run again and the refund is made.
4. **A new merchant:** it starts in a flow, answers five questions, and gets a tier and its limits.

## 6. Requirements

| ID | Requirement | Where it is checked |
|---|---|---|
| R1 | Every ledger entry balances, and a balance equals the sum of its lines | `apps/api/tests/test_payments.py` |
| R2 | The same idempotency key and body returns the stored response; a different body returns 409 | `test_idempotency.py` |
| R3 | A refund never exceeds what is left on the payment | `test_refunds_and_keys.py` |
| R4 | A restricted key cannot refund above its per-action or daily limit, and splitting the amount does not get around it | `test_refunds_and_keys.py`, `test_approvals.py` |
| R5 | A payout by a restricted key always becomes an approval request | `test_approvals.py` |
| R6 | An approval runs the action through the same checks again | `test_approvals.py` |
| R7 | Any field that looks like a card number is rejected | `test_payments.py` |
| R8 | Webhooks are signed, retried with backoff and logged per attempt | `test_webhooks.py` |
| R9 | An account takes no payment its status or tier does not allow | `test_onboarding.py` |
| R10 | An agent run shows the API's own log of its calls | `test_agent_runs.py` |
| R11 | The agent's behaviour is measured on a held-out set, with baselines | `evals/`, [results](../agent-results.md) |

## 7. Non-functional requirements

- Runs locally with no external service: FastAPI and SQLite, a Next.js console.
- The API reference is generated from the code.
- Simulated parts are labelled where they appear.
- API keys are shown once and stored hashed.

## 8. Out of scope

Real processing, card data, PCI scope, 3-D Secure, disputes, multi-currency, tax, routing across processors, and a login for merchants.

## 9. Risks and responses

| Risk | Response |
|---|---|
| A 100% eval result is read as "the agent does not err" | The results page states the sample size and what was not tested |
| Simulated experiment numbers are read as market results | The page and the write-up say they come from a model with stated assumptions |
| The prototype is read as acquiring experience | The README and the spec say it is not |
| An agent is redirected by text in payment data | Tool results are treated as data; cases with planted instructions are part of the test set |

## 10. Not built yet

Resolving payments left in `processing`, an API version header and per-key rate limits.
