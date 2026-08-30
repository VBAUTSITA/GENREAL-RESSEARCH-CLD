"""SQLite persistence: price history, fired alerts, approval tokens, order log.

Price history is the whole point — without it you cannot tell a real discount
from a retailer inflating 'regular price' the week before a sale.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Iterator

from .models import Availability, Offer

SCHEMA = """
CREATE TABLE IF NOT EXISTS price_history (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    sku           TEXT    NOT NULL,
    price         REAL    NOT NULL,
    regular_price REAL    NOT NULL,
    availability  TEXT    NOT NULL,
    observed_at   TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_history_sku_time ON price_history(sku, observed_at);

CREATE TABLE IF NOT EXISTS alerts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    sku         TEXT    NOT NULL,
    price       REAL    NOT NULL,
    sent_at     TEXT    NOT NULL,
    payload     TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_alerts_sku_time ON alerts(sku, sent_at);

CREATE TABLE IF NOT EXISTS approvals (
    token        TEXT PRIMARY KEY,
    sku          TEXT NOT NULL,
    price        REAL NOT NULL,
    quantity     INTEGER NOT NULL DEFAULT 1,
    created_at   TEXT NOT NULL,
    expires_at   TEXT NOT NULL,
    consumed_at  TEXT,
    decision     TEXT,
    payload      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    token       TEXT NOT NULL,
    sku         TEXT NOT NULL,
    price       REAL NOT NULL,
    quantity    INTEGER NOT NULL,
    status      TEXT NOT NULL,
    detail      TEXT,
    created_at  TEXT NOT NULL
);
"""


class Database:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # --- price history -----------------------------------------------------

    def record_offer(self, offer: Offer) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO price_history (sku, price, regular_price, availability, observed_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (
                    offer.sku,
                    offer.price,
                    offer.regular_price,
                    str(offer.availability),
                    offer.observed_at.isoformat(),
                ),
            )

    def price_series(self, sku: str, days: int = 90) -> list[float]:
        """In-stock prices observed in the trailing window, oldest first.

        Sold-out observations are excluded: a price attached to something you
        cannot buy is not a price the market ever offered.
        """
        cutoff = (datetime.now(UTC) - timedelta(days=days)).isoformat()
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT price FROM price_history"
                " WHERE sku = ? AND observed_at >= ? AND availability != ?"
                " ORDER BY observed_at",
                (sku, cutoff, str(Availability.SOLD_OUT)),
            ).fetchall()
        return [r["price"] for r in rows]

    def observation_count(self, sku: str) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM price_history WHERE sku = ?", (sku,)
            ).fetchone()
        return int(row["n"])

    # --- alert de-duplication ---------------------------------------------

    def last_alert(self, sku: str) -> tuple[datetime, float] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT sent_at, price FROM alerts WHERE sku = ? ORDER BY sent_at DESC LIMIT 1",
                (sku,),
            ).fetchone()
        if row is None:
            return None
        return datetime.fromisoformat(row["sent_at"]), row["price"]

    def record_alert(self, sku: str, price: float, payload: dict) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO alerts (sku, price, sent_at, payload) VALUES (?, ?, ?, ?)",
                (sku, price, datetime.now(UTC).isoformat(), json.dumps(payload)),
            )

    # --- approvals ---------------------------------------------------------

    def create_approval(
        self, token: str, sku: str, price: float, quantity: int, ttl_seconds: int, payload: dict
    ) -> None:
        now = datetime.now(UTC)
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO approvals (token, sku, price, quantity, created_at, expires_at,"
                " payload) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    token,
                    sku,
                    price,
                    quantity,
                    now.isoformat(),
                    (now + timedelta(seconds=ttl_seconds)).isoformat(),
                    json.dumps(payload),
                ),
            )

    def get_approval(self, token: str) -> sqlite3.Row | None:
        with self.connect() as conn:
            return conn.execute("SELECT * FROM approvals WHERE token = ?", (token,)).fetchone()

    def consume_approval(self, token: str, decision: str) -> bool:
        """Mark an approval used. Returns False if it was already spent — the
        guard that stops a re-tapped button from buying a second laptop."""
        with self.connect() as conn:
            cur = conn.execute(
                "UPDATE approvals SET consumed_at = ?, decision = ?"
                " WHERE token = ? AND consumed_at IS NULL",
                (datetime.now(UTC).isoformat(), decision, token),
            )
            return cur.rowcount == 1

    # --- orders ------------------------------------------------------------

    def record_order(
        self, token: str, sku: str, price: float, quantity: int, status: str, detail: str = ""
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO orders (token, sku, price, quantity, status, detail, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (token, sku, price, quantity, status, detail, datetime.now(UTC).isoformat()),
            )

    def recent_orders(self, limit: int = 20) -> list[sqlite3.Row]:
        with self.connect() as conn:
            return conn.execute(
                "SELECT * FROM orders ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
