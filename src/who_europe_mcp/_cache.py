"""A small JSON cache in the per-user cache directory."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any

import platformdirs

CACHE_ENV = "WHO_EUROPE_MCP_CACHE_DIR"


def cache_dir() -> Path:
    """Return the cache directory, creating it if needed.

    The location is ``platformdirs.user_cache_dir("who-europe-mcp")`` unless the environment variable
    ``WHO_EUROPE_MCP_CACHE_DIR`` points elsewhere.
    """
    root = os.environ.get(CACHE_ENV) or platformdirs.user_cache_dir("who-europe-mcp", appauthor=False)
    path = Path(root)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _path_for(key: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", key)[:80]
    digest = hashlib.sha256(key.encode()).hexdigest()[:12]
    return cache_dir() / "json" / f"{safe}-{digest}.json"


def get(key: str, *, max_age: float | None = None, stamp: str | None = None) -> Any | None:
    """Return the cached value for ``key``, or None if it is missing, older than ``max_age`` seconds or has another stamp."""
    path = _path_for(key)
    try:
        entry = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if max_age is not None and time.time() - entry.get("stored_at", 0) > max_age:
        return None
    if stamp is not None and entry.get("stamp") != stamp:
        return None
    return entry.get("value")


def put(key: str, value: Any, *, stamp: str | None = None) -> None:
    """Store ``value`` under ``key``; failures to write are ignored because the cache is only an optimisation."""
    path = _path_for(key)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"stored_at": time.time(), "stamp": stamp, "value": value}), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass
