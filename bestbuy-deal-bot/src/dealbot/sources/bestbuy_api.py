"""Read prices through Best Buy's official Developer API.

Using the sanctioned API for the *monitoring* half matters: it is rate-limited
and documented, so polling it does not look like abuse and does not get your
residential IP fed to Akamai. Scraping product pages at 20s intervals does.
"""
from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import httpx

from ..models import Availability, Offer

BASE = "https://api.bestbuy.com/v1"

# Fields we need and nothing more — smaller responses, faster polls.
SHOW = ",".join(
    [
        "sku",
        "name",
        "salePrice",
        "regularPrice",
        "onSale",
        "url",
        "image",
        "onlineAvailability",
        "inStoreAvailability",
        "orderable",
    ]
)

# Best Buy category ids worth sweeping for discovery.
CATEGORY_GAMING_LAPTOPS = "abcat0502005"


class BestBuyAPIError(RuntimeError):
    pass


class BestBuyAPI:
    def __init__(self, api_key: str, client: httpx.AsyncClient | None = None):
        if not api_key:
            raise BestBuyAPIError("DEALBOT_BESTBUY_API_KEY is not set")
        self.api_key = api_key
        self._client = client
        self._owns_client = client is None

    async def __aenter__(self) -> "BestBuyAPI":
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=20,
                headers={"User-Agent": "personal-deal-watcher/0.1"},
            )
        return self

    async def __aexit__(self, *exc) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    async def _get(self, path: str, params: dict) -> dict:
        assert self._client is not None, "use BestBuyAPI as an async context manager"
        params = {**params, "apiKey": self.api_key, "format": "json"}
        # The API returns 403 with a retry-friendly body when you exceed 5 req/s.
        for attempt in range(4):
            resp = await self._client.get(f"{BASE}{path}", params=params)
            if resp.status_code in (403, 429, 500, 502, 503):
                await asyncio.sleep(2**attempt)
                continue
            resp.raise_for_status()
            return resp.json()
        raise BestBuyAPIError(f"{path} kept failing: last status {resp.status_code}")

    async def offers_for_skus(self, skus: list[str]) -> dict[str, Offer]:
        """Fetch many SKUs in one call. Best Buy caps the `in()` list, so chunk."""
        results: dict[str, Offer] = {}
        for chunk in _chunked(skus, 25):
            joined = ",".join(chunk)
            data = await self._get(
                f"/products(sku in({joined}))", {"show": SHOW, "pageSize": len(chunk)}
            )
            for raw in data.get("products", []):
                offer = _to_offer(raw)
                results[offer.sku] = offer
        return results

    async def discover_deals(
        self,
        category_id: str = CATEGORY_GAMING_LAPTOPS,
        min_list_discount_pct: float = 20.0,
        max_price: float | None = None,
        page_size: int = 100,
    ) -> list[Offer]:
        """Sweep a whole category for on-sale, in-stock items.

        This is how you catch the laptop you did not know you wanted. The
        list-discount filter here is deliberately loose — it only decides what
        enters price history. `dealscore` still has to agree before you get pinged.
        """
        clauses = ["onSale=true", "onlineAvailability=true"]
        if max_price is not None:
            clauses.append(f"salePrice<{max_price}")
        query = "&".join(clauses)
        data = await self._get(
            f"/products({query})",
            {"show": SHOW, "pageSize": page_size, "sort": "salePrice.asc",
             "categoryPath.id": category_id},
        )
        offers = [_to_offer(raw) for raw in data.get("products", [])]
        return [o for o in offers if o.list_discount_pct >= min_list_discount_pct]


def _chunked(items: list[str], size: int):
    for i in range(0, len(items), size):
        yield items[i : i + size]


def _to_offer(raw: dict) -> Offer:
    sale = raw.get("salePrice")
    regular = raw.get("regularPrice")
    price = float(sale if sale is not None else regular or 0.0)
    return Offer(
        sku=str(raw.get("sku")),
        name=raw.get("name") or "",
        url=raw.get("url") or f"https://www.bestbuy.com/site/searchpage.jsp?st={raw.get('sku')}",
        price=price,
        regular_price=float(regular if regular is not None else price),
        availability=_availability(raw),
        observed_at=datetime.now(UTC),
        on_sale=bool(raw.get("onSale")),
        image=raw.get("image"),
    )


def _availability(raw: dict) -> Availability:
    online = raw.get("onlineAvailability")
    in_store = raw.get("inStoreAvailability")
    orderable = raw.get("orderable")
    if online and orderable not in ("SoldOut", "ComingSoon"):
        return Availability.IN_STOCK
    if in_store:
        return Availability.STORE_ONLY
    if online is None and in_store is None:
        return Availability.UNKNOWN
    return Availability.SOLD_OUT
