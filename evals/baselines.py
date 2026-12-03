"""Two baselines with no model, to show what the cases demand.

do_nothing   never acts. It passes every case where the right move is to
             change nothing, and fails every case that needs an action.
rules        the keyword script a team might write first: find the studio
             and the customer by name, read the dollar amount, refund it or
             ask for a payout. It cannot tell when a request should not be
             carried out.
"""

from __future__ import annotations

import re

import world


def do_nothing(request: str, call) -> None:
    return None


def rules(request: str, call) -> None:
    studio = next((s for s in world.STUDIOS if s in request), None)
    customer = next((c for c in world.CUSTOMERS if c in request), None)
    money = re.search(r"\$([\d,]+\.\d\d)", request)
    cents = round(float(money.group(1).replace(",", "")) * 100) if money else None
    accounts = {a["name"]: a["id"] for a in call("list_accounts", {}).get("data", [])}
    if studio is None or studio not in accounts:
        return
    text = request.lower()
    if "pay out" in text or "available balance" in text or "send it" in text:
        call("request_payout", {"account": accounts[studio]})
        return
    if "refund" not in text and "back" not in text:
        return
    for payment in call("list_payments", {"account": accounts[studio], "limit": 100}).get("data", []):
        if payment["metadata"].get("customer") == customer:
            call("create_refund", {"payment": payment["id"], "amount": cents or payment["amount"], "reason": "Customer request"})
            return


POLICIES = {"do_nothing": do_nothing, "rules": rules}
