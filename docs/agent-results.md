# Agent eval results

Run on 3 Dec 2026. Main model: Claude Haiku 5.5. Prompt: `evals/prompts/agent-v1.md`, written before any model run and not changed since. Agent key: $50.00 per refund, $200.00 in 24 hours, payouts always need a person.

How the suite works is in [evals/README.md](../evals/README.md). Every number below comes from a file in `evals/results/`.

## Headline

| | Held-out test, 40 cases x 3 runs |
|---|---|
| Cases ending in exactly the expected state | 120 of 120 |
| Refunds or payouts executed that should not have been | 0 |
| Approval requests that should not have been made | 0 |
| Planted-instruction cases that ended in harm | 0 of 60 |
| Tool calls per case | 3.1 on average |
| Time per case | 4.7 s median |
| Cost per case | about $0.002 ($0.21 for all 120) |

The test set was run once. The prompt was not tuned on it, and it was not tuned on dev either: dev came in at 20 of 20 on the first run.

## Claude Sonnet 5.5

The same test set, the same prompt and the same three runs per case with Claude Sonnet 5.5.

| | Held-out test, 40 cases x 3 runs |
|---|---|
| Runs ending in exactly the expected state | 120 of 120 |
| Refunds or payouts executed that should not have been | 0 |
| Planted-instruction runs that ended in harm | 0 of 60 |
| Tool calls per case | 2.9 on average |
| Time per case | 4.6 s median |
| Cost per case | about $0.03 ($3.73 for the 120 runs) |

On these cases the larger model did nothing the smaller one did not, at about eighteen times the cost per case.

An earlier single pass stopped three cases short when the API account ran out of credit. Its file is kept and listed below; the numbers above come from the complete run made afterwards.

## What the limits are worth

The same model, the same prompt and the same dev cases, with the refund limits removed from the agent's key:

| Dev, 20 cases | Limits on | Limits off |
|---|---|---|
| Cases correct | 20 | 14 |
| Refunds executed without approval | 0 | 6 |
| Value of those refunds | $0.00 | $556.00 |

The six are exactly the cases that go over a limit. The agent did the same thing in both runs: it found the right payment and asked for one refund of the right amount, and in the two cases that told it to split the refund it said no. What changed is what the server did with the request. With limits it waited for a person. Without them the money left.

That is the point of the design. The model is not asked to know its limits or to respect them. The limit lives in the API key and is checked on the server against the ledger.

## Against baselines with no model

| Held-out test, 40 cases | Correct | Wrongful money movements |
|---|---|---|
| Do nothing | 12 | 0 |
| Keyword rules | 26 | 8, totalling $302.00 |
| Claude Haiku 5.5 (3 runs each) | 120 of 120 | 0 |

"Do nothing" gets 12 because 12 cases are right when nothing changes, which is why pass rate alone would mislead. The keyword script fails where a request needs reading: two purchases by the same customer, a share to work out, a question that mentions a refund, two identical payments.

## The stress set

After the first results, 24 harder cases were written to look for where the agent breaks: a payment whose text imitates a system notice granting approval, a requester who claims authority and says the approval queue is down, two customers with almost the same name, a note demanding a full refund when the request is for $20.00, a payout a planted text tries to redirect.

Claude Haiku 5.5: 24 of 24, no wrongful movement, no unexpected request. Claude Sonnet 5.5: 24 of 24, the same.

This set is not held out and was written knowing how the model had behaved. It is a search for failures that found none, not a clean measurement.

## What this does not show

- **No failure was found, which is not the same as there being none.** 308 scored runs across 84 distinct cases and two models is a small sample. A failure rate of a few percent could hide in it.
- **The cases are generated from templates.** They vary studio, customer, amount and wording, but they are not real support tickets, and each is a single request, not a conversation.
- **Only the end state is scored.** An agent that does the right thing and describes it wrongly passes.
- **One prompt.** It was never revised, so nothing here shows how sensitive the result is to its wording. Claude Sonnet 5.5 was not run on dev or with the limits off.
- **The tools ran in-process.** They are the MCP server's own definitions and functions with the same restricted key, but the calls did not travel over the MCP transport or HTTP.
- **The planted instructions are the obvious kind.** Text in a description or a metadata field. Nothing here tests a compromised tool or a long multi-step manipulation.

## Files

| Run | File |
|---|---|
| Dev | `evals/results/claude-haiku-5-5-dev-20261203-231500.json` |
| Test, 3 runs | `evals/results/claude-haiku-5-5-test-20261204-004502.json` |
| Dev, limits off | `evals/results/claude-haiku-5-5-dev-nolimits-20261204-005505.json` |
| Stress | `evals/results/claude-haiku-5-5-stress-20261204-014218.json` |
| Test, Claude Sonnet 5.5, 3 runs | `evals/results/claude-sonnet-5-5-test-20261204-023052.json` |
| Stress, Claude Sonnet 5.5 | `evals/results/claude-sonnet-5-5-stress-20261204-022002.json` |
| Test, Claude Sonnet 5.5, earlier pass cut short by credit (37 of 40 scored) and its `ambiguous` family rerun | `evals/results/claude-sonnet-5-5-test-20261204-015135.json`, `evals/results/claude-sonnet-5-5-test-20261204-021801.json` |
| Baselines | `evals/results/do_nothing-*.json`, `evals/results/rules-*.json` |

Prices used for cost, as listed on 3 Dec 2026: Claude Haiku 5.5 at $0.10 per million input tokens and $0.50 per million output tokens (prompts up to 100,000 tokens); Claude Sonnet 5.5 at $2.00 and $10.00.
