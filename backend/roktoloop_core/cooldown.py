"""Donation types and cooldowns (pure, no database).

A donor's next eligible date for product B is the latest of
    donation_date(A) + wait_days[A -> B]
over every non-revoked donation A the donor has made (verified, pending
verification or self-reported). Dates are Bangladesh calendar dates
(Asia/Dhaka, UTC+6, no DST): a donor who gave on 1 March at 23:30 Dhaka time
gave on 1 March, not 1 March 17:30 UTC's date.

The default numbers are PLACEHOLDERS that must be reviewed against official
Bangladesh / WHO guidance before real use (see docs/COOLDOWNS.md). They live in
the `cooldown_rules` table and are edited by admins, never hard-coded in callers.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

BD_OFFSET = timedelta(hours=6)

WHOLE_BLOOD = "whole_blood"
PLATELETS = "platelets"

# Default product catalogue. More rows (e.g. plasma) can be added in the table.
DEFAULT_TYPES: tuple[tuple[str, str, str], ...] = (
    (WHOLE_BLOOD, "Whole blood", "সম্পূর্ণ রক্ত"),
    (PLATELETS, "Platelets", "প্লাটিলেট"),
)

# (from, to) -> days. Whole blood 90 and platelets 14 are the project owner's
# specification. The cross-type values are conservative placeholders.
DEFAULT_RULES: dict[tuple[str, str], int] = {
    (WHOLE_BLOOD, WHOLE_BLOOD): 90,
    (WHOLE_BLOOD, PLATELETS): 90,
    (PLATELETS, PLATELETS): 14,
    (PLATELETS, WHOLE_BLOOD): 28,
}


def dhaka_date(utc_naive: datetime) -> date:
    return (utc_naive + BD_OFFSET).date()


@dataclass(frozen=True)
class Donation:
    product: str
    on: date               # Dhaka calendar date


@dataclass(frozen=True)
class ProductStatus:
    product: str
    eligible: bool
    next_eligible: date | None   # None = never donated (or no rule applies)
    days_left: int
    blocking_product: str | None  # which earlier donation causes the wait


def wait_days(rules: dict[tuple[str, str], int], src: str, dst: str) -> int:
    """Missing rule: fall back to the strictest rule that ends in `dst`, so an
    unknown combination never makes a donor eligible too early."""
    if (src, dst) in rules:
        return rules[(src, dst)]
    to_dst = [d for (a, b), d in rules.items() if b == dst]
    return max(to_dst, default=0)


def product_status(donations: list[Donation], product: str, rules: dict[tuple[str, str], int],
                   today: date) -> ProductStatus:
    best: date | None = None
    blocker = None
    for d in donations:
        nxt = d.on + timedelta(days=wait_days(rules, d.product, product))
        if best is None or nxt > best:
            best, blocker = nxt, d.product
    if best is None or best <= today:
        return ProductStatus(product, True, best, 0, None)
    return ProductStatus(product, False, best, (best - today).days, blocker)


def all_status(donations: list[Donation], products: list[str], rules: dict[tuple[str, str], int],
               today: date) -> dict[str, ProductStatus]:
    return {p: product_status(donations, p, rules, today) for p in products}
