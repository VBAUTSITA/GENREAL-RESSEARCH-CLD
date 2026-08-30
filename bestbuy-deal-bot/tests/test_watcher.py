"""End-to-end wiring: fake price source -> history -> scoring -> alert -> approval link."""
from __future__ import annotations

import pytest

from dealbot import watcher as watcher_mod
from dealbot.config import Settings
from dealbot.db import Database
from dealbot.models import Deal
from dealbot.watcher import Watcher
from tests.test_dealscore import offer, seed_history

WATCHLIST = """
items:
  - sku: "123"
    label: "Test Gaming Laptop"
    min_discount_pct: 15
    autobuy_eligible: true
discovery:
  enabled: false
"""


class StubNotifier:
    def __init__(self):
        self.deals: list[tuple[Deal, str, str]] = []

    async def send_deal(self, deal, approve_url, deny_url):
        self.deals.append((deal, approve_url, deny_url))

    async def send_text(self, title, body):
        pass


class StubAPI:
    """Stands in for BestBuyAPI; returns whatever offer the test hands it."""

    current: dict = {}

    def __init__(self, *a, **kw):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return None

    async def offers_for_skus(self, skus):
        return {sku: StubAPI.current[sku] for sku in skus if sku in StubAPI.current}

    async def discover_deals(self, **kw):
        return []


@pytest.fixture
def rig(tmp_path, monkeypatch):
    wl = tmp_path / "watchlist.yml"
    wl.write_text(WATCHLIST)
    settings = Settings(
        data_dir=tmp_path,
        watchlist_path=wl,
        bestbuy_api_key="test-key",
        approval_secret="test-secret",
        checkout_enabled=True,
        max_order_total=2500.0,
        public_base_url="https://bot.example.com",
    )
    db = Database(settings.db_path)
    notifier = StubNotifier()
    monkeypatch.setattr(watcher_mod, "BestBuyAPI", StubAPI)
    return settings, db, notifier, Watcher(settings, db, [notifier])


async def test_flat_price_produces_no_alert(rig):
    settings, db, notifier, w = rig
    seed_history(db, [1199.0] * 40)
    StubAPI.current = {"123": offer(1199.0)}
    assert await w.poll_once() == []
    assert notifier.deals == []


async def test_real_drop_alerts_with_signed_approval_link(rig):
    settings, db, notifier, w = rig
    seed_history(db, [1199.0] * 40)
    StubAPI.current = {"123": offer(899.0)}

    deals = await w.poll_once()
    assert len(deals) == 1
    assert len(notifier.deals) == 1

    _, approve_url, deny_url = notifier.deals[0]
    assert approve_url.startswith("https://bot.example.com/approve/")
    assert deny_url.startswith("https://bot.example.com/deny/")

    # The link must redeem exactly once.
    from dealbot.approval import ApprovalError, redeem

    token = approve_url.rsplit("/", 1)[1]
    info = redeem(db, token, settings.approval_secret, "approved")
    assert info["sku"] == "123" and info["autobuy_eligible"] is True
    with pytest.raises(ApprovalError):
        redeem(db, token, settings.approval_secret, "approved")


async def test_over_cap_deal_is_alert_only(rig, monkeypatch):
    settings, db, notifier, w = rig
    monkeypatch.setattr(settings, "max_order_total", 500.0)
    seed_history(db, [1199.0] * 40)
    StubAPI.current = {"123": offer(899.0)}

    await w.poll_once()
    _, approve_url, _ = notifier.deals[0]
    # Above the spend cap the button points at Best Buy, never at a purchase.
    assert "/approve/" not in approve_url


async def test_every_poll_records_history_even_without_a_deal(rig):
    settings, db, notifier, w = rig
    StubAPI.current = {"123": offer(1199.0)}
    await w.poll_once()
    await w.poll_once()
    assert db.observation_count("123") == 2
