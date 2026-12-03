"""Simulated card processor.

A payment carries a test token, never a card number. The token decides the
outcome, so integrators can exercise every path on purpose.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Outcome:
    status: str  # succeeded | failed | processing
    decline_code: str | None = None


OUTCOMES: dict[str, Outcome] = {
    "pm_test_approved": Outcome("succeeded"),
    "pm_test_declined_insufficient_funds": Outcome("failed", "insufficient_funds"),
    "pm_test_declined_do_not_honor": Outcome("failed", "do_not_honor"),
    "pm_test_timeout": Outcome("failed", "processor_timeout"),
    "pm_test_processing_delay": Outcome("processing"),
}


def authorize(payment_method: str) -> Outcome | None:
    return OUTCOMES.get(payment_method)
