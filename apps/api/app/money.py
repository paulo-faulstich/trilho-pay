"""Money is integer cents everywhere. No floats touch an amount."""

from __future__ import annotations

FEE_BASIS_POINTS = 290  # 2.9%
FEE_FIXED_CENTS = 30
MIN_AMOUNT = 50
MAX_AMOUNT = 99_999_999


def platform_fee(amount: int) -> int:
    """2.9% + 30 cents, rounded half up to the cent, never above the amount."""
    percent = (amount * FEE_BASIS_POINTS + 5_000) // 10_000
    return min(amount, percent + FEE_FIXED_CENTS)


def looks_like_card_number(value: str) -> bool:
    """True for 13 to 19 digits (spaces or dashes allowed) that pass the Luhn check.

    The sandbox never accepts card data. Rejecting it at the door keeps the
    whole system out of PCI scope and teaches integrators to send tokens.
    """
    digits = [c for c in value if c.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    if any(not (c.isdigit() or c in " -") for c in value.strip()):
        return False
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0
