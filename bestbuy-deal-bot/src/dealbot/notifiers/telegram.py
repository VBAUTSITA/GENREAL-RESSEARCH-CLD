"""Telegram delivery. Inline buttons give you a one-tap Approve on a lock screen."""
from __future__ import annotations

import httpx

from ..models import Deal
from .base import format_deal


class TelegramNotifier:
    def __init__(self, bot_token: str, chat_id: str):
        self.api = f"https://api.telegram.org/bot{bot_token}"
        self.chat_id = chat_id

    async def _post(self, method: str, payload: dict) -> None:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(f"{self.api}/{method}", json=payload)
            resp.raise_for_status()

    async def send_deal(self, deal: Deal, approve_url: str, deny_url: str) -> None:
        _, body = format_deal(deal)
        await self._post(
            "sendMessage",
            {
                "chat_id": self.chat_id,
                "text": body,
                "parse_mode": "Markdown",
                "disable_web_page_preview": False,
                "reply_markup": {
                    "inline_keyboard": [
                        [
                            {"text": f"Buy at ${deal.offer.price:,.2f}", "url": approve_url},
                            {"text": "Dismiss", "url": deny_url},
                        ],
                        [{"text": "Open on Best Buy", "url": deal.offer.url}],
                    ]
                },
            },
        )

    async def send_text(self, title: str, body: str) -> None:
        await self._post(
            "sendMessage",
            {"chat_id": self.chat_id, "text": f"*{title}*\n\n{body}", "parse_mode": "Markdown"},
        )
