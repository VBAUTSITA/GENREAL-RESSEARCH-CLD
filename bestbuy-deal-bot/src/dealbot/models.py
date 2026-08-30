"""Plain dataclasses shared across the bot."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class Availability(StrEnum):
    IN_STOCK = "in_stock"
    STORE_ONLY = "store_only"
    SOLD_OUT = "sold_out"
    UNKNOWN = "unknown"


@dataclass(slots=True)
class Offer:
    """One observation of a product at a point in time."""

    sku: str
    name: str
    url: str
    price: float
    regular_price: float
    availability: Availability
    observed_at: datetime
    on_sale: bool = False
    image: str | None = None

    @property
    def list_discount_pct(self) -> float:
        """Discount vs. the retailer's own 'regular price' — the number to distrust."""
        if self.regular_price <= 0:
            return 0.0
        return (self.regular_price - self.price) / self.regular_price * 100.0


@dataclass(slots=True)
class WatchItem:
    """A row of the user's watchlist."""

    sku: str
    label: str = ""
    # Fire when the price lands at or below this, regardless of history.
    target_price: float | None = None
    # Fire when the price is at least this far below the trailing median.
    min_discount_pct: float = 15.0
    # Never fire above this, even if the discount math says yes.
    ceiling_price: float | None = None
    # Require the price to be in the cheapest N% of everything we have seen.
    percentile_threshold: float = 10.0
    require_in_stock: bool = True
    # Approving a deal on this item may trigger checkout.
    autobuy_eligible: bool = False
    quantity: int = 1
    notes: str = ""


@dataclass(slots=True)
class Deal:
    """An offer that cleared the scoring rules and is worth waking someone for."""

    offer: Offer
    item: WatchItem
    reasons: list[str] = field(default_factory=list)
    median_price: float | None = None
    percentile: float | None = None
    score: float = 0.0
