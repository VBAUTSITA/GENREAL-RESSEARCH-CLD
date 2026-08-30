"""Decide whether an offer is a real discount.

The naive version of this bot alerts on `regular_price - price`, which is the
number the retailer controls. It fires constantly on laptops that carry a
permanent "was $1,499" tag and never actually sell for it.

So the rules here lean on observed history instead:

  * trailing median  — what this SKU actually costs, week in week out
  * percentile rank  — how this price ranks against every price we have logged
  * trailing minimum — has it ever been cheaper, and by how much

A list-price discount only contributes once history agrees with it.
"""
from __future__ import annotations

import statistics
from datetime import UTC, datetime, timedelta

from .db import Database
from .models import Availability, Deal, Offer, WatchItem

# Below this many observations we do not trust percentile math yet.
MIN_OBSERVATIONS_FOR_HISTORY = 24

# Re-alerting rules: don't wake someone twice for the same price.
REALERT_COOLDOWN_HOURS = 12
REALERT_PRICE_DROP_PCT = 3.0


def percentile_rank(series: list[float], value: float) -> float:
    """Percent of observations at or below `value` (0 = cheapest ever seen)."""
    if not series:
        return 100.0
    at_or_below = sum(1 for p in series if p <= value)
    return at_or_below / len(series) * 100.0


def evaluate(db: Database, offer: Offer, item: WatchItem) -> Deal | None:
    """Return a Deal if this offer is worth an alert, else None."""
    reasons: list[str] = []

    if item.require_in_stock and offer.availability not in (
        Availability.IN_STOCK,
        Availability.STORE_ONLY,
    ):
        return None

    if item.ceiling_price is not None and offer.price > item.ceiling_price:
        return None

    series = db.price_series(offer.sku, days=90)
    have_history = len(series) >= MIN_OBSERVATIONS_FOR_HISTORY
    median = statistics.median(series) if series else None
    pct_rank = percentile_rank(series, offer.price) if series else None

    # --- rule 1: hard target price ----------------------------------------
    hit_target = item.target_price is not None and offer.price <= item.target_price
    if hit_target:
        reasons.append(f"at or below your target of ${item.target_price:,.2f}")

    # --- rule 2: discount against observed median -------------------------
    median_discount = 0.0
    if median and median > 0:
        median_discount = (median - offer.price) / median * 100.0
        if have_history and median_discount >= item.min_discount_pct:
            reasons.append(
                f"{median_discount:.0f}% below its 90-day median of ${median:,.2f}"
            )

    # --- rule 3: percentile rank ------------------------------------------
    if have_history and pct_rank is not None and pct_rank <= item.percentile_threshold:
        reasons.append(f"cheapest {pct_rank:.0f}% of prices we have logged")

    # --- rule 4: list discount, but only as corroboration -----------------
    # On its own this is marketing. Alongside a history-backed reason it is
    # worth mentioning, and on a SKU too new to have history it is all we have.
    if offer.list_discount_pct >= item.min_discount_pct:
        if reasons:
            reasons.append(f"tagged {offer.list_discount_pct:.0f}% off list")
        elif not have_history and offer.on_sale:
            reasons.append(
                f"tagged {offer.list_discount_pct:.0f}% off list "
                f"(no price history yet — treat with suspicion)"
            )

    if not reasons:
        return None

    if _suppressed_by_cooldown(db, offer):
        return None

    return Deal(
        offer=offer,
        item=item,
        reasons=reasons,
        median_price=median,
        percentile=pct_rank,
        score=_score(offer, median_discount, pct_rank, hit_target),
    )


def _score(
    offer: Offer, median_discount: float, pct_rank: float | None, hit_target: bool
) -> float:
    """Rough 0-100 urgency, used to pick the alert's priority and emoji."""
    score = max(median_discount, 0.0)
    if pct_rank is not None:
        score += max(0.0, 20.0 - pct_rank)
    if hit_target:
        score += 25.0
    if offer.availability is Availability.IN_STOCK:
        score += 10.0
    return min(score, 100.0)


def _suppressed_by_cooldown(db: Database, offer: Offer) -> bool:
    """True if we already alerted recently and the price has not meaningfully moved."""
    last = db.last_alert(offer.sku)
    if last is None:
        return False
    sent_at, last_price = last
    if datetime.now(UTC) - sent_at > timedelta(hours=REALERT_COOLDOWN_HOURS):
        return False
    if last_price <= 0:
        return True
    further_drop = (last_price - offer.price) / last_price * 100.0
    return further_drop < REALERT_PRICE_DROP_PCT
