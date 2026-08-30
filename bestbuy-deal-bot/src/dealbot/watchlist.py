"""Load the user's watchlist from YAML."""
from __future__ import annotations

from dataclasses import fields
from pathlib import Path

import yaml

from .models import WatchItem

_ALLOWED = {f.name for f in fields(WatchItem)}


class WatchlistError(ValueError):
    pass


def load(path: Path) -> tuple[list[WatchItem], dict]:
    """Returns (items, discovery_config)."""
    if not path.exists():
        raise WatchlistError(f"watchlist not found at {path}")
    raw = yaml.safe_load(path.read_text()) or {}

    items: list[WatchItem] = []
    for entry in raw.get("items", []) or []:
        if isinstance(entry, (str, int)):
            entry = {"sku": str(entry)}
        unknown = set(entry) - _ALLOWED
        if unknown:
            raise WatchlistError(f"unknown watchlist key(s): {', '.join(sorted(unknown))}")
        if "sku" not in entry:
            raise WatchlistError(f"watchlist entry missing 'sku': {entry}")
        entry["sku"] = str(entry["sku"])
        items.append(WatchItem(**entry))

    discovery = raw.get("discovery") or {}
    return items, discovery
