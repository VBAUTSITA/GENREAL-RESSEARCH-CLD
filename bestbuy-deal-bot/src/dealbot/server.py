"""HTTP surface: the approve/deny endpoints your phone notification links to."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse

from . import approval, checkout
from .config import get_settings
from .db import Database
from .notifiers.base import build_notifiers
from .watcher import Watcher

log = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    db = Database(settings.db_path)
    notifiers = build_notifiers(settings)
    watcher = Watcher(settings, db, notifiers)

    app.state.settings = settings
    app.state.db = db
    app.state.notifiers = notifiers

    task = asyncio.create_task(watcher.run_forever())
    log.info("watcher_started", poll_seconds=settings.poll_seconds)
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="Best Buy deal bot", lifespan=lifespan)


@app.get("/healthz")
async def healthz() -> dict:
    return {"ok": True}


@app.get("/orders")
async def orders(request: Request) -> dict:
    rows = request.app.state.db.recent_orders()
    return {"orders": [dict(r) for r in rows]}


@app.api_route("/deny/{token}", methods=["GET", "POST"])
async def deny(token: str, request: Request) -> HTMLResponse:
    settings = request.app.state.settings
    try:
        info = approval.redeem(request.app.state.db, token, settings.approval_secret, "denied")
    except approval.ApprovalError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _page("Dismissed", f"No purchase made for {info['name'] or info['sku']}.")


@app.api_route("/approve/{token}", methods=["GET", "POST"])
async def approve(token: str, request: Request) -> HTMLResponse:
    settings = request.app.state.settings
    db = request.app.state.db

    # Burn the token first. If checkout then fails, you get told — you do not
    # get a token still live for a second, accidental order.
    try:
        info = approval.redeem(db, token, settings.approval_secret, "approved")
    except approval.ApprovalError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    if not info["autobuy_eligible"]:
        return _page("Not auto-buy eligible", "This item is alert-only. Open Best Buy to order.")

    db.record_order(token, info["sku"], info["price"], info["quantity"], "started")

    async def _buy() -> None:
        result = await checkout.purchase(
            settings, info["sku"], info["price"], info["quantity"]
        )
        db.record_order(
            token, info["sku"], info["price"], info["quantity"], result.status, result.detail
        )
        for n in request.app.state.notifiers:
            try:
                await n.send_text(f"Checkout {result.status}", result.detail)
            except Exception:
                log.exception("result_notify_failed")

    asyncio.create_task(_buy())

    mode = "DRY RUN — will stop before the final click" if settings.dry_run_checkout else "LIVE"
    return _page(
        "Approved",
        f"Buying {info['name'] or info['sku']} at ${info['price']:,.2f} ({mode}). "
        "You will get a follow-up notification with the outcome.",
    )


def _page(title: str, body: str) -> HTMLResponse:
    return HTMLResponse(
        f"""<!doctype html><meta name=viewport content="width=device-width,initial-scale=1">
<style>body{{font:16px/1.5 system-ui;margin:0;display:grid;place-items:center;height:100vh;
background:#0f1115;color:#e8eaed}}div{{max-width:32rem;padding:2rem;text-align:center}}
h1{{font-size:1.25rem;margin:0 0 .75rem}}</style>
<div><h1>{title}</h1><p>{body}</p></div>"""
    )
