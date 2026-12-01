"""Money helpers.

Prices are stored as integer cents so that sums and comparisons are exact. The API still speaks
in decimal amounts ("12.50"); these helpers convert at the boundary.
"""

from decimal import ROUND_HALF_UP, Decimal

_CENT = Decimal("0.01")


def to_cents(amount: Decimal) -> int:
    return int((amount * 100).to_integral_value(rounding=ROUND_HALF_UP))


def from_cents(cents: int) -> Decimal:
    return (Decimal(cents) / 100).quantize(_CENT)
