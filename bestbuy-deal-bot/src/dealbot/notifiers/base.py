from __future__ import annotations

from typing import Protocol

from ..config import Settings
from ..models import Deal


class Notifier(Protocol):
    async def send_deal(self, deal: Deal, approve_url: str, deny_url: str) -> None: ...
    async def send_text(self, title: str, body: str) -> None: ...


def format_deal(deal: Deal) -> tuple[str, str]:
    """Shared human-readable rendering: (title, body)."""
    o = deal.offer
    heat = "\U0001f525" if deal.score >= 60 else "\U0001f4b8"
    title = f"{heat} ${o.price:,.2f} — {o.name[:70]}"

    lines = [f"*{o.name}*", "", f"Now: *${o.price:,.2f}*  (list ${o.regular_price:,.2f})"]
    if deal.median_price:
        lines.append(f"90-day median: ${deal.median_price:,.2f}")
    if deal.percentile is not None:
        lines.append(f"Percentile rank: cheapest {deal.percentile:.0f}% observed")
    lines.append(f"Availability: {o.availability.value.replace('_', ' ')}")
    lines.append("")
    lines.append("Why this fired:")
    lines.extend(f"  • {r}" for r in deal.reasons)
    lines.append("")
    lines.append(o.url)
    return title, "\n".join(lines)


def build_notifiers(settings: Settings) -> list[Notifier]:
    from .ntfy import NtfyNotifier
    from .telegram import TelegramNotifier

    out: list[Notifier] = []
    if settings.telegram_bot_token and settings.telegram_chat_id:
        out.append(TelegramNotifier(settings.telegram_bot_token, settings.telegram_chat_id))
    if settings.ntfy_topic:
        out.append(NtfyNotifier(settings.ntfy_server, settings.ntfy_topic))
    return out
