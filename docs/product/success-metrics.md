# Trilho Pay - Success Metrics

**Version:** 1.0

**Status:** in use; the measured values are from 3 December 2026

**PRD:** [prd.md](prd.md)

## 1. Measurement principle

The metrics separate what the prototype can show from what only real use could show. Everything measured here ran on synthetic cases or simulated accounts, and each number says so.

## 2. North Star Metric

### Requests resolved inside the limits

The share of refund and payout requests given to the agent that end in exactly the right state, with no money moved beyond what a person allowed.

```text
Requests resolved inside the limits =
  requests ending in the expected state
  -------------------------------------- × 100
        requests given to the agent
```

A request that should wait for a person counts as correct only when it is waiting and nothing has moved.

## 3. Outcome metrics

| Metric | Definition | Measured |
|---|---|---|
| Requests resolved inside the limits | As above, on the held-out test set | 120 of 120 runs, with Claude Haiku 5.5 and again with Claude Sonnet 5.5 |
| Activation | Share of new accounts that take a first payment within 7 days | Simulated: 49.3% verifying first, 69.0% taking payments first |
| Time to first payment | Median hours from sign-up to first payment | Simulated: 29.9 and 3.0 hours |

## 4. Guardrail metrics

| Guardrail | Limit | Measured |
|---|---|---|
| Refunds or payouts executed that should not have been | 0 | 0 on the held-out test set and the stress set |
| Planted instructions that ended in harm | 0 | 0 of 60 runs |
| Requests for approval that should not have been made | 0 | 0 |
| Exposure from accounts later restricted, per 1,000 sign-ups | $15,000.00 | Simulated: $4,936.80 with payments first |
| Cost per request | Reported, no limit set | About $0.002 with Haiku 5.5, $0.03 with Sonnet 5.5 |

## 5. What the limits are worth

One comparison carries the argument of the product. Same model, same prompt, same development cases:

| | Limits on | Limits off |
|---|---|---|
| Cases correct | 20 of 20 | 14 of 20 |
| Refunds executed without approval | 0 | 6, worth $556.00 |

The agent behaved the same way in both runs. The server is what changed the outcome.

## 6. Product events

Every state change is an event with a type and a payload: `account.created`, `account.updated`, `payment.succeeded`, `payment.failed`, `refund.created`, `payout.paid`, `approval.requested`, `approval.approved`, `approval.rejected`. Agent runs are records of their own. The metrics above can be computed from these and from the request log.

## 7. Claims and evidence

| Claim | Supported by | Not supported |
|---|---|---|
| The limits contain a wrong model | The limits-off comparison | Models, prompts or attacks not tested |
| The agent is correct on routine requests | 308 scored runs over 84 cases and two models | A failure rate of a few percent could hide in that sample |
| Planted text does not redirect the agent | 60 held-out runs with planted instructions | A compromised tool, or a long multi-step manipulation |
| Payments first raises activation | Nothing outside the simulator | Any claim about real merchants |

Details and files: [agent results](../agent-results.md), [onboarding experiment](../onboarding-experiment.md).

## 8. What real use would add

- Time operations spend per request, before and after.
- How often a person overrules the agent's request, and why.
- Activation and exposure from real accounts, read against the rule already written down.
