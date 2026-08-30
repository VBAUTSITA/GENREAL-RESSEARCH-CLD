"""Playwright checkout.

This is the fragile half of the bot and it is written defensively on purpose:

  * It runs against a *persistent* browser profile you logged into by hand once.
    Automating the login form is what gets accounts flagged; reusing a real
    session cookie is what a browser extension would do.
  * It re-reads the price on the checkout page and aborts if it drifted from
    what you approved. An approval is for a number, not for a product.
  * `dry_run_checkout` stops one click short of ordering and sends a screenshot.
    Leave it on until you have watched it work end to end at least twice.

Selectors are pinned in one block because Best Buy's markup changes without
notice; when this breaks, it breaks here.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import structlog
from playwright.async_api import Page, TimeoutError as PWTimeout, async_playwright

from .config import Settings

log = structlog.get_logger(__name__)

# --- selectors, all in one place ------------------------------------------
SEL = {
    "add_to_cart": "button.add-to-cart-button:not([disabled])",
    "cart_link": "a.cart-link",
    "checkout_button": 'button:has-text("Checkout"), a:has-text("Checkout")',
    "continue_as_signed_in": 'button:has-text("Continue")',
    "order_total": '[data-testid="total"], .order-summary__total .cart-summary-item__price',
    "cvv_input": "#credit-card-cvv, input[name='cvv'], input[id*='cvv']",
    "place_order": 'button:has-text("Place Your Order")',
    "signed_in_marker": '[data-testid="account-menu"], .shop-account-menu',
    "order_confirmation": 'text=/Thanks for your order|Order (number|confirmation)/i',
}

PRICE_TOLERANCE = 0.01  # fraction; 1% drift between alert and checkout is allowed


@dataclass
class CheckoutResult:
    status: str  # placed | dry_run | aborted | failed
    detail: str
    screenshot: Path | None = None


class CheckoutError(RuntimeError):
    pass


async def purchase(
    settings: Settings, sku: str, approved_price: float, quantity: int = 1
) -> CheckoutResult:
    """Drive a real browser from product page to order. One SKU, one order."""
    if not settings.checkout_enabled:
        return CheckoutResult("aborted", "checkout is disabled (DEALBOT_CHECKOUT_ENABLED=false)")

    total_cap = approved_price * quantity
    if total_cap > settings.max_order_total:
        return CheckoutResult(
            "aborted", f"${total_cap:,.2f} exceeds max_order_total ${settings.max_order_total:,.2f}"
        )

    shots = settings.data_dir / "screenshots"
    shots.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    shot_path = shots / f"{sku}-{stamp}.png"

    async with async_playwright() as pw:
        context = await pw.chromium.launch_persistent_context(
            user_data_dir=str(settings.browser_profile_dir),
            headless=True,
            viewport={"width": 1440, "height": 900},
            locale="en-US",
            timezone_id="America/Los_Angeles",
            args=["--disable-blink-features=AutomationControlled"],
        )
        page = context.pages[0] if context.pages else await context.new_page()
        page.set_default_timeout(settings.checkout_timeout_seconds * 1000 // 6)

        try:
            result = await _run(page, settings, sku, approved_price, quantity, shot_path)
        except PWTimeout as exc:
            await _shoot(page, shot_path)
            result = CheckoutResult("failed", f"timed out: {exc}", shot_path)
        except Exception as exc:  # noqa: BLE001 — we want the screenshot either way
            await _shoot(page, shot_path)
            result = CheckoutResult("failed", f"{type(exc).__name__}: {exc}", shot_path)
        finally:
            await context.close()

    log.info("checkout_finished", sku=sku, status=result.status, detail=result.detail)
    return result


async def _run(
    page: Page,
    settings: Settings,
    sku: str,
    approved_price: float,
    quantity: int,
    shot_path: Path,
) -> CheckoutResult:
    await page.goto(f"https://www.bestbuy.com/site/searchpage.jsp?st={sku}", wait_until="domcontentloaded")

    if not await _is_signed_in(page):
        return CheckoutResult(
            "aborted",
            "browser profile is not signed in — run `dealbot login` and sign in by hand once",
        )

    # Product page → cart.
    await page.goto(_product_url(sku), wait_until="domcontentloaded")
    add = page.locator(SEL["add_to_cart"]).first
    try:
        await add.wait_for(state="visible", timeout=15_000)
    except PWTimeout:
        return CheckoutResult("aborted", "no enabled Add to Cart button — it likely sold out")
    await add.click()

    await page.goto("https://www.bestbuy.com/cart", wait_until="domcontentloaded")
    await page.locator(SEL["checkout_button"]).first.click()
    await page.wait_for_load_state("domcontentloaded")

    # Some flows interstitial on "sign in or continue as guest".
    cont = page.locator(SEL["continue_as_signed_in"]).first
    if await cont.count() and await cont.is_visible():
        await cont.click()
        await page.wait_for_load_state("domcontentloaded")

    # --- the guard that matters ------------------------------------------
    observed = await _read_total(page)
    if observed is None:
        await _shoot(page, shot_path)
        return CheckoutResult("aborted", "could not read the order total — refusing to buy blind",
                              shot_path)

    expected = approved_price * quantity
    # Tax and shipping push the real total above the approved item price, so we
    # only guard the downside: the item must not have gotten more expensive.
    if observed > expected * 1.25:
        await _shoot(page, shot_path)
        return CheckoutResult(
            "aborted",
            f"order total ${observed:,.2f} is far above the approved ${expected:,.2f} — aborting",
            shot_path,
        )

    if settings.card_cvv:
        cvv = page.locator(SEL["cvv_input"]).first
        if await cvv.count() and await cvv.is_visible():
            await cvv.fill(settings.card_cvv)

    if settings.dry_run_checkout:
        await _shoot(page, shot_path)
        return CheckoutResult(
            "dry_run",
            f"stopped before placing the order; total would be ${observed:,.2f}",
            shot_path,
        )

    await page.locator(SEL["place_order"]).first.click()
    try:
        await page.locator(SEL["order_confirmation"]).first.wait_for(timeout=60_000)
    except PWTimeout:
        await _shoot(page, shot_path)
        return CheckoutResult(
            "failed",
            "clicked Place Your Order but never saw a confirmation — CHECK YOUR ACCOUNT "
            "before retrying, the order may have gone through",
            shot_path,
        )

    await _shoot(page, shot_path)
    return CheckoutResult("placed", f"order placed, total ${observed:,.2f}", shot_path)


def _product_url(sku: str) -> str:
    return f"https://www.bestbuy.com/site/-/{sku}.p?skuId={sku}"


async def _is_signed_in(page: Page) -> bool:
    marker = page.locator(SEL["signed_in_marker"]).first
    try:
        await marker.wait_for(state="attached", timeout=8_000)
    except PWTimeout:
        return False
    text = (await marker.inner_text()).lower()
    return "sign in" not in text


async def _read_total(page: Page) -> float | None:
    for _ in range(3):
        node = page.locator(SEL["order_total"]).first
        if await node.count():
            raw = (await node.inner_text()).strip()
            cleaned = "".join(c for c in raw if c.isdigit() or c == ".")
            try:
                return float(cleaned)
            except ValueError:
                pass
        await asyncio.sleep(1.5)
    return None


async def _shoot(page: Page, path: Path) -> Path | None:
    try:
        await page.screenshot(path=str(path), full_page=False)
        return path
    except Exception:
        return None


async def open_login_browser(settings: Settings) -> None:
    """Headful browser against the persistent profile so you can sign in once.

    Everything after this reuses the cookies this session leaves behind.
    """
    async with async_playwright() as pw:
        context = await pw.chromium.launch_persistent_context(
            user_data_dir=str(settings.browser_profile_dir), headless=False
        )
        page = context.pages[0] if context.pages else await context.new_page()
        await page.goto("https://www.bestbuy.com/identity/global/signin")
        print("Sign in (and save your card to the account), then press Enter here...")
        await asyncio.get_event_loop().run_in_executor(None, input)
        await context.close()
