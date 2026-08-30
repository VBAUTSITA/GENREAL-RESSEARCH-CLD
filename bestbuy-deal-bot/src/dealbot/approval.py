"""Approval tokens.

The link in your phone notification is the only thing standing between a price
drop and a charge on your card, so it has to behave like a payment nonce:

  * HMAC-signed, so a guessed URL is not an order
  * bound to sku + price + quantity, so an approval cannot be replayed against
    a different, pricier deal
  * short-lived
  * single-use, enforced by a conditional UPDATE in SQLite, not by an if-check
"""
from __future__ import annotations

import hmac
import json
import secrets
from datetime import UTC, datetime
from hashlib import sha256

from .db import Database
from .models import Deal


class ApprovalError(RuntimeError):
    pass


def _sign(secret: str, nonce: str, sku: str, price: float, quantity: int) -> str:
    msg = f"{nonce}|{sku}|{price:.2f}|{quantity}".encode()
    return hmac.new(secret.encode(), msg, sha256).hexdigest()[:32]


def issue(db: Database, deal: Deal, secret: str, ttl_seconds: int) -> str:
    """Mint a token for this specific deal and persist it."""
    if not secret:
        raise ApprovalError("DEALBOT_APPROVAL_SECRET must be set before issuing approvals")
    nonce = secrets.token_urlsafe(16)
    sig = _sign(secret, nonce, deal.offer.sku, deal.offer.price, deal.item.quantity)
    token = f"{nonce}.{sig}"
    db.create_approval(
        token=token,
        sku=deal.offer.sku,
        price=deal.offer.price,
        quantity=deal.item.quantity,
        ttl_seconds=ttl_seconds,
        payload={
            "name": deal.offer.name,
            "url": deal.offer.url,
            "reasons": deal.reasons,
            "median_price": deal.median_price,
            "autobuy_eligible": deal.item.autobuy_eligible,
        },
    )
    return token


def redeem(db: Database, token: str, secret: str, decision: str) -> dict:
    """Validate and burn a token. Raises ApprovalError on anything suspicious."""
    row = db.get_approval(token)
    if row is None:
        raise ApprovalError("unknown approval token")

    try:
        nonce, sig = token.split(".", 1)
    except ValueError as exc:
        raise ApprovalError("malformed approval token") from exc

    expected = _sign(secret, nonce, row["sku"], row["price"], row["quantity"])
    if not hmac.compare_digest(sig, expected):
        raise ApprovalError("approval signature does not match")

    if row["consumed_at"] is not None:
        raise ApprovalError(f"approval already {row['decision']} at {row['consumed_at']}")

    if datetime.now(UTC) > datetime.fromisoformat(row["expires_at"]):
        db.consume_approval(token, "expired")
        raise ApprovalError("approval expired — prices move, so these are deliberately short")

    if not db.consume_approval(token, decision):
        # Lost a race with a second tap on the same button.
        raise ApprovalError("approval was consumed concurrently")

    payload = json.loads(row["payload"])
    return {
        "sku": row["sku"],
        "price": row["price"],
        "quantity": row["quantity"],
        "name": payload.get("name", ""),
        "url": payload.get("url", ""),
        "autobuy_eligible": payload.get("autobuy_eligible", False),
    }
