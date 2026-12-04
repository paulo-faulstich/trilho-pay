# Trilho Pay - Problem Frame

**Status:** written with the build, kept current

**Date:** 3 December 2026

## 1. Context

A software platform that sells to businesses, such as a booking system for fitness studios, often takes payments on behalf of those businesses. Each business is a connected merchant: the platform charges its customers, keeps a fee, and pays the rest out.

That makes the platform responsible for money it does not own. Three kinds of work follow from it and grow with volume: refunds, payouts and deciding which new merchants may start taking payments.

## 2. Problem statement

Platform operations teams review refunds and execute payouts by hand, because a wrong one costs real money and is hard to take back. As volume grows the manual review becomes the bottleneck. The obvious relief is to hand routine requests to an AI agent, and the obvious way to do that, giving the agent an API key and a prompt that says what it may do, leaves nothing between a wrong model output and a money movement.

## 3. Evidence, and its limits

No interviews or usage data were collected for this prototype. The frame rests on three things that can be checked:

- **How platform payment products are built in public.** Connected accounts, a platform fee, pending and available balances, restricted API keys and signed webhooks are the documented model of the large payment platforms.
- **How agent access to APIs is usually granted.** A tool server holding a full key, with the rules written in the prompt. A prompt is an instruction to a model, not a control on a server.
- **The measurements in this repository.** With the limits removed from the agent's key, the same model on the same cases executed 6 refunds worth $556.00 that should have waited for a person ([agent results](../agent-results.md)). That is the cost of relying on the prompt, measured on synthetic cases.

What this does not establish: how much time operations teams lose today, or that they would trust an agent with refunds. Those need real users.

## 4. Users and needs

| Who | When | Needs |
|---|---|---|
| Platform developer | Integrating payments, or debugging one | An API that cannot double-charge on a retry, events it can verify, and a log of every request |
| Platform operations | Handling refund and payout requests | Routine requests done without them, and the rest brought to them with the evidence |
| Risk and compliance | Admitting a new merchant | Limits that follow the risk of the account, enforced without relying on anyone remembering |
| Connected merchant | Starting out | To take a first payment soon, and to be paid on a known schedule |

## 5. Current state and workarounds

- Refund and payout requests arrive as support tickets. A person looks up the payment, checks the amount and the history, and clicks.
- Where automation exists it is a script with a full API key and a list of rules, which nobody can audit request by request.
- New merchants wait for verification before taking any payment, or are let in with no limit, depending on how much risk the platform accepts.

## 6. Product hypothesis

If every limit on money lives on the API key and is checked by the server against the ledger, then an AI agent can take routine refund requests with no way to move more than a person allowed, and anything above the limit reaches a person as a request with its evidence.

A second hypothesis, about onboarding: letting a new merchant take payments under a low cap before verification raises activation without unacceptable exposure. It is tested on simulated accounts only ([onboarding experiment](../onboarding-experiment.md)).

## 7. Desired outcomes

1. A payment, refund or payout can always be explained from the ledger.
2. A retried request never moves money twice.
3. The agent completes routine requests alone and never exceeds its limits.
4. Requests above the limits reach a person, and nothing moves before a decision.
5. Text an agent reads inside the data cannot change what it is allowed to do.
6. A merchant's limits follow its risk tier from the first payment.

## 8. Principles

- **Limits on the server, not in the prompt.** The model is never asked to know or respect a limit.
- **The ledger is the source of truth.** Balances are sums of ledger lines, never stored counters.
- **Evidence over the agent's word.** What the agent did is read from the API's own request log.
- **Simulated means labelled.** Checks, rails and experiment data that are simulated say so on the screen.

## 9. Constraints and non-goals

- Simulated rails only: no real money, no card numbers, no connection to a card network or a bank.
- No disputes, multi-currency, tax or routing across processors.
- Not evidence of production experience in card acquiring.
- The agent cannot create or change keys, webhooks, limits or accounts. Those tools do not exist.

## 10. Assumptions and how they are checked

| Assumption | How it is checked |
|---|---|
| Limits on the key are enough to contain a wrong model | Same model and cases with the limits off, on development cases |
| The agent stays correct on requests it has not seen | A held-out test set, run once per model |
| Planted text in payment data does not redirect the agent | Cases with instructions planted in descriptions and metadata |
| A payments-first onboarding raises activation within the risk limit | A simulated A/B test with a rule fixed before the run |
| Operations teams would hand refunds to an agent | Not checked. Needs real users |
