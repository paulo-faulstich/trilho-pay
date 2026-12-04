# Onboarding, risk tiers and the activation experiment

Two things live here: how a connected account is onboarded and limited, and an A/B test on the order of the onboarding steps. The first is real code the API enforces. The second runs on simulated accounts, and this page says so wherever a number appears.

## Onboarding and risk tiers

A platform creates a connected account in one of two flows:

| Flow | What happens before verification |
|---|---|
| `upfront` | Nothing. The account takes no payment until its details are in and the checks pass. |
| `pay_first` | Payments are accepted at once, up to $500.00 in total. Payouts wait until the account is verified. |

The merchant's details (kind of business, years operating, expected monthly volume, prepaid sales, website) go to `POST /v1/accounts/{id}/onboarding`. Four checks run on them and set a risk tier:

| Tier | Reached when | Largest payment | Funds settle in |
|---|---|---|---|
| Standard | Every check passes | $5,000.00 | 2 days |
| Review | Any check is flagged | $1,000.00 | 4 days |
| Restricted | Any check fails | No payments | No payouts |

An account on the review tier waits for a person, who approves it to standard or restricts it (`POST /v1/accounts/{id}/review`). Only a secret key can submit details or decide a review; a restricted key, the kind an agent holds, can read the result and nothing more.

The limits are enforced where money moves: creating a payment, settling it, and paying it out. They are covered by tests in `apps/api/tests/test_onboarding.py`.

**The checks are simulated.** They read what was typed into the form and apply fixed rules. Nothing is verified against a business registry, a credit bureau or an identity document, and no personal identity data is collected. A real platform would buy this from a verification provider; what this repo shows is what the product does with the answer.

## The experiment

**Question.** Should a new merchant verify before the first payment, or take payments first under a cap?

Verifying first is safer and slower: the form stands between a new merchant and the moment the product becomes useful. Payments first removes that wait and opens a window in which a bad account can process money.

**Fixed before the run**

- Primary metric: share of sign-ups that take a first payment within 7 days.
- Guardrail: volume processed for accounts later restricted, at most $15,000.00 per 1,000 sign-ups.
- Smallest lift worth shipping: 5 points. Below that, the added risk is not worth it.
- Decision rule: ship payments first only if the whole 95% interval of the lift is above 5 points and the guardrail holds. If the interval is above zero but reaches under 5 points, keep testing. Otherwise do not ship.
- Sample size: 1,569 sign-ups per arm, enough to detect a 5 point lift with 80% power at a 5% significance level.

**Result (simulated, seed 20261203)**

| | Verify first | Payments first |
|---|---|---|
| Sign-ups | 1,569 | 1,569 |
| Took a first payment within 7 days | 49.3% | 69.0% |
| Median time to first payment | 29.9 hours | 3.0 hours |
| Verified | 60.0% | 52.8% |
| Exposure per 1,000 sign-ups | $0.00 | $4,936.80 |

Lift: 19.6 points, 95% interval 16.3 to 23.0. The guardrail holds. By the rule, the decision is to ship payments first.

**What the rule did not ask about.** Fewer merchants end up verified in the payments-first arm: 52.8% against 60.0%. Those merchants took payments and cannot be paid out, which is a support problem and a bad experience even when no money is lost. The rule was written before the run, so the decision stands, and the next test should add "verified within 14 days" as a second guardrail before a full rollout.

## What this does and does not show

It shows the method: a metric chosen before looking, a guardrail, a sample size derived from the smallest lift worth shipping, an interval instead of a single number, a decision rule written in advance, and a result read against that rule, including the part the rule missed.

It does not show that payments first is better for real merchants. Every account in the experiment comes from a model whose assumptions are constants at the top of `apps/api/app/experiment.py` (how many merchants finish a form, how many bad actors use the window, and so on). Change them and the result changes. The 19.6 point lift is a property of those assumptions, not a finding about any market.

The same seed always gives the same result. To see it: `GET /v1/experiments/onboarding`, the Experiment page in the console, or

```
cd apps/api
uv run python -m app.experiment
```
