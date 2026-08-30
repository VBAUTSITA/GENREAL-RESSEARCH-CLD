"""Command line entry point."""
from __future__ import annotations

import argparse
import asyncio
import sys

import structlog

from . import checkout
from .config import get_settings
from .db import Database
from .notifiers.base import build_notifiers
from .watcher import Watcher

structlog.configure(processors=[structlog.processors.TimeStamper(fmt="iso"),
                                structlog.dev.ConsoleRenderer()])
log = structlog.get_logger(__name__)


def main() -> int:
    parser = argparse.ArgumentParser(prog="dealbot")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve", help="run the watcher + approval server (the cloud process)")
    sub.add_parser("poll", help="run one poll cycle and print what would fire")
    sub.add_parser("login", help="open a browser to sign into Best Buy once")
    test = sub.add_parser("test-notify", help="send a test notification")
    test.add_argument("--text", default="dealbot is wired up correctly")
    buy = sub.add_parser("buy", help="run the checkout flow manually against one SKU")
    buy.add_argument("sku")
    buy.add_argument("--price", type=float, required=True, help="price you are approving")
    buy.add_argument("--quantity", type=int, default=1)

    args = parser.parse_args()
    settings = get_settings()

    if args.cmd == "serve":
        import uvicorn

        uvicorn.run("dealbot.server:app", host=settings.host, port=settings.port, log_level="info")
        return 0

    if args.cmd == "poll":
        db = Database(settings.db_path)
        watcher = Watcher(settings, db, build_notifiers(settings))
        deals = asyncio.run(watcher.poll_once())
        if not deals:
            print("no deals cleared the thresholds this cycle")
        for d in deals:
            print(f"{d.offer.sku}  ${d.offer.price:>9,.2f}  score {d.score:5.1f}  {d.offer.name}")
            for r in d.reasons:
                print(f"    - {r}")
        return 0

    if args.cmd == "login":
        asyncio.run(checkout.open_login_browser(settings))
        return 0

    if args.cmd == "test-notify":
        async def _go():
            for n in build_notifiers(settings):
                await n.send_text("dealbot test", args.text)
        notifiers = build_notifiers(settings)
        if not notifiers:
            print("no notifiers configured — set Telegram or ntfy env vars", file=sys.stderr)
            return 1
        asyncio.run(_go())
        return 0

    if args.cmd == "buy":
        result = asyncio.run(checkout.purchase(settings, args.sku, args.price, args.quantity))
        print(f"{result.status}: {result.detail}")
        if result.screenshot:
            print(f"screenshot: {result.screenshot}")
        return 0 if result.status in ("placed", "dry_run") else 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
