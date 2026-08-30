from datetime import UTC, datetime, timedelta

import pytest

from dealbot.db import Database
from dealbot.dealscore import evaluate, percentile_rank
from dealbot.models import Availability, Offer, WatchItem


@pytest.fixture
def db(tmp_path):
    return Database(tmp_path / "test.sqlite3")


def offer(price: float, regular: float = 1500.0, **kw) -> Offer:
    return Offer(
        sku="123",
        name="Test Gaming Laptop",
        url="https://example.com",
        price=price,
        regular_price=regular,
        availability=kw.pop("availability", Availability.IN_STOCK),
        observed_at=kw.pop("observed_at", datetime.now(UTC)),
        on_sale=kw.pop("on_sale", True),
    )


def seed_history(db, prices, sku="123"):
    for i, p in enumerate(prices):
        o = offer(p)
        o.sku = sku
        o.observed_at = datetime.now(UTC) - timedelta(hours=len(prices) - i)
        db.record_offer(o)


def test_percentile_rank_edges():
    series = [100.0, 200.0, 300.0, 400.0]
    assert percentile_rank(series, 50.0) == 0.0
    assert percentile_rank(series, 400.0) == 100.0
    assert percentile_rank([], 10.0) == 100.0


def test_fake_list_discount_alone_does_not_fire(db):
    """A permanent 'was $1,499' tag with a flat real price must stay quiet."""
    seed_history(db, [1199.0] * 40)
    item = WatchItem(sku="123", min_discount_pct=15)
    assert evaluate(db, offer(1199.0, regular=1500.0), item) is None


def test_real_drop_below_median_fires(db):
    seed_history(db, [1199.0] * 40)
    item = WatchItem(sku="123", min_discount_pct=15)
    deal = evaluate(db, offer(949.0, regular=1500.0), item)
    assert deal is not None
    assert any("below its 90-day median" in r for r in deal.reasons)
    assert deal.score > 0


def test_target_price_fires_without_history(db):
    item = WatchItem(sku="123", target_price=1000.0)
    deal = evaluate(db, offer(999.0), item)
    assert deal is not None
    assert any("target" in r for r in deal.reasons)


def test_ceiling_price_blocks(db):
    item = WatchItem(sku="123", target_price=2000.0, ceiling_price=800.0)
    assert evaluate(db, offer(999.0), item) is None


def test_sold_out_is_skipped(db):
    seed_history(db, [1199.0] * 40)
    item = WatchItem(sku="123", min_discount_pct=15, require_in_stock=True)
    assert evaluate(db, offer(500.0, availability=Availability.SOLD_OUT), item) is None


def test_cooldown_suppresses_repeat_alert(db):
    seed_history(db, [1199.0] * 40)
    item = WatchItem(sku="123", min_discount_pct=15)
    first = evaluate(db, offer(949.0), item)
    assert first is not None
    db.record_alert("123", 949.0, {})
    assert evaluate(db, offer(945.0), item) is None       # trivial further drop
    assert evaluate(db, offer(800.0), item) is not None   # real further drop


def test_thin_history_does_not_trigger_percentile_rule(db):
    seed_history(db, [1199.0, 1199.0, 1150.0])
    item = WatchItem(sku="123", min_discount_pct=90, percentile_threshold=50)
    assert evaluate(db, offer(1100.0, regular=1150.0), item) is None
