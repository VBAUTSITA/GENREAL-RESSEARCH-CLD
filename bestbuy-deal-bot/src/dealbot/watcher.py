"""The polling loop: fetch prices, log them, score them, alert on the winners."""
from __future__ import annotations

import asyncio
import random
from urllib.parse import quote

import structlog

from . import approval, dealscore
from .config import Settings
from .db import Database
from .models import Deal, Offer, WatchItem
from .notifiers.base import Notifier
from .sources import BestBuyAPI
from .watchlist import load as load_watchlist

log = structlog.get_logger(__name__)


class Watcher:
    def __init__(self, settings: Settings, db: Database, notifiers: list[Notifier]):
        self.settings = settings
        self.db = db
        self.notifiers = notifiers

    async def run_forever(self) -> None:
        while True:
            try:
                await self.poll_once()
            except Exception:  # a bad poll must never kill the loop
                log.exception("poll_failed")
            # Jitter keeps us off a fixed cadence and spreads API load.
            delay = self.settings.poll_seconds + random.uniform(
                0, self.settings.poll_jitter_seconds
            )
            await asyncio.sleep(delay)

    async def poll_once(self) -> list[Deal]:
        items, discovery = load_watchlist(self.settings.watchlist_path)
        by_sku = {item.sku: item for item in items}
        deals: list[Deal] = []

        async with BestBuyAPI(self.settings.bestbuy_api_key) as api:
            if by_sku:
                offers = await api.offers_for_skus(list(by_sku))
                log.info("polled_watchlist", count=len(offers))
                for sku, offer in offers.items():
                    deal = self._process(offer, by_sku[sku])
                    if deal:
                        deals.append(deal)

            if discovery.get("enabled"):
                found = await api.discover_deals(
                    category_id=discovery.get("category_id", "abcat0502005"),
                    min_list_discount_pct=float(discovery.get("min_list_discount_pct", 25)),
                    max_price=discovery.get("max_price"),
                )
                log.info("polled_discovery", count=len(found))
                for offer in found:
                    if offer.sku in by_sku:
                        continue  # already handled with the user's own thresholds
                    item = WatchItem(
                        sku=offer.sku,
                        label=offer.name,
                        min_discount_pct=float(discovery.get("min_discount_pct", 22)),
                        ceiling_price=discovery.get("max_price"),
                        autobuy_eligible=False,  # never auto-buy something you did not pick
                    )
                    deal = self._process(offer, item)
                    if deal:
                        deals.append(deal)

        for deal in sorted(deals, key=lambda d: d.score, reverse=True):
            await self.alert(deal)
        return deals

    def _process(self, offer: Offer, item: WatchItem) -> Deal | None:
        # Log every observation first — history is worth more than any single alert.
        self.db.record_offer(offer)
        return dealscore.evaluate(self.db, offer, item)

    async def alert(self, deal: Deal) -> None:
        eligible = (
            deal.item.autobuy_eligible
            and self.settings.checkout_enabled
            and deal.offer.price * deal.item.quantity <= self.settings.max_order_total
        )

        base = self.settings.public_base_url.rstrip("/")
        if eligible:
            token = approval.issue(
                self.db, deal, self.settings.approval_secret, self.settings.approval_ttl_seconds
            )
            approve_url = f"{base}/approve/{quote(token)}"
            deny_url = f"{base}/deny/{quote(token)}"
        else:
            # Alert-only: the buttons point at the product page, not at a purchase.
            approve_url = deny_url = deal.offer.url

        self.db.record_alert(
            deal.offer.sku,
            deal.offer.price,
            {"reasons": deal.reasons, "score": deal.score, "autobuy": eligible},
        )

        for notifier in self.notifiers:
            try:
                await notifier.send_deal(deal, approve_url, deny_url)
            except Exception:
                log.exception("notify_failed", notifier=type(notifier).__name__)

        log.info(
            "deal_alerted",
            sku=deal.offer.sku,
            price=deal.offer.price,
            score=round(deal.score, 1),
            autobuy=eligible,
        )
