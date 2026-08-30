"""ntfy.sh delivery — no bot registration, and it supports action buttons."""
from __future__ import annotations

import json

import httpx

from ..models import Deal
from .base import format_deal


class NtfyNotifier:
    def __init__(self, server: str, topic: str):
        self.url = f"{server.rstrip('/')}/{topic}"

    async def send_deal(self, deal: Deal, approve_url: str, deny_url: str) -> None:
        title, body = format_deal(deal)
        actions = [
            {"action": "http", "label": "Approve", "url": approve_url, "method": "POST"},
            {"action": "http", "label": "Dismiss", "url": deny_url, "method": "POST"},
            {"action": "view", "label": "Best Buy", "url": deal.offer.url},
        ]
        headers = {
            "Title": title.encode("utf-8", "ignore").decode("latin-1", "ignore"),
            "Priority": "urgent" if deal.score >= 60 else "high",
            "Tags": "moneybag",
            "Actions": json.dumps(actions),
        }
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(self.url, data=body.encode(), headers=headers)
            resp.raise_for_status()

    async def send_text(self, title: str, body: str) -> None:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(
                self.url,
                data=body.encode(),
                headers={"Title": title.encode("utf-8", "ignore").decode("latin-1", "ignore")},
            )
            resp.raise_for_status()
