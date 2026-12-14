# Merchant console tour

[Watch the walkthrough with on-screen captions (3:04, silent)](https://cdn.jsdelivr.net/gh/paulo-faulstich/trilho-pay@f798c04b6755834d15c2068ebff3a39b50225cf3/docs/media/walkthrough.mp4)

Follow a payment from checkout to the ledger, then review refunds, payouts and onboarding. The second half shows how the API recorded three agent requests, including one above the refund limit.

![The console overview: payment volume, approval rate, requests waiting for a person](screenshots/overview.png)

| A payment and the ledger lines behind it | What the agent asked for and may not do alone |
|---|---|
| ![Payment detail](screenshots/payment.png) | ![Approvals](screenshots/approvals.png) |

![One agent run: the request, the API calls its key made, and what it said](screenshots/agent-run.png)

| An account the checks flagged | The experiment, read against its own rule |
|---|---|
| ![Account in review](screenshots/onboarding.png) | ![Onboarding experiment](screenshots/experiment.png) |

[Back to Trilho Pay](../README.md)
