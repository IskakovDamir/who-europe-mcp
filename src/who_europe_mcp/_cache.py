"""A small JSON cache in the per-user cache directory."""

from __future__ import annotations

import contextlib
import functools
import hashlib
import json
import os
import re
import secrets
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, ParamSpec, TypeVar

import platformdirs

from who_europe_mcp._http import SourceError

CACHE_ENV = "WHO_EUROPE_MCP_CACHE_DIR"
P = ParamSpec("P")
T = TypeVar("T")


def cache_dir() -> Path:
    """Return the cache directory, creating it if needed.

    The location is ``platformdirs.user_cache_dir("who-europe-mcp")`` unless the environment variable
    ``WHO_EUROPE_MCP_CACHE_DIR`` points elsewhere.
    """
    root = os.environ.get(CACHE_ENV) or platformdirs.user_cache_dir("who-europe-mcp", appauthor=False)
    path = Path(root)
    path.mkdir(parents=True, exist_ok=True)
    return path


def write_atomic(path: Path, data: bytes | str) -> None:
    """Write ``data`` to ``path`` through a temporary file with a name of its own, then ``os.replace``.

    Several sessions can share one cache directory. With a temporary name of its own, no writer can take or
    truncate the file of another, and a reader sees either the old file or the complete new one.

    The file gets the permissions of any other new file of this user (0666 minus the umask). ``tempfile.mkstemp``
    would give 0600, which locks other accounts out of a cache directory that they share.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(8)}.tmp")
    try:
        with open(temporary, "xb") as file:
            file.write(data.encode("utf-8") if isinstance(data, str) else data)
        os.replace(temporary, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temporary)
        raise


def read_json(path: Path) -> Any | None:
    """Return the JSON in ``path``, or None when the file is missing or does not hold complete JSON."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def guarded(func: Callable[P, Awaitable[T]]) -> Callable[P, Awaitable[T]]:
    """Turn an ``OSError`` from the cache into a ``SourceError`` that tells the agent to try again."""

    @functools.wraps(func)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
        try:
            return await func(*args, **kwargs)
        except OSError as exc:
            where = os.environ.get(CACHE_ENV) or platformdirs.user_cache_dir("who-europe-mcp", appauthor=False)
            raise SourceError(
                f"The local cache in {where} could not be read or written ({type(exc).__name__}: {exc}). Another "
                "session that shares this cache may have been updating it at the same moment. Try the call again."
            ) from exc

    return wrapper


def _path_for(key: str) -> Path:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", key)[:80]
    digest = hashlib.sha256(key.encode()).hexdigest()[:12]
    return cache_dir() / "json" / f"{safe}-{digest}.json"


def get_entry(key: str, *, max_age: float | None = None, stamp: str | None = None) -> tuple[Any, float] | None:
    """Return the cached value for ``key`` with the time it was stored (seconds since the epoch).

    The answer is None if the entry is missing, older than ``max_age`` seconds or has another stamp.
    """
    try:
        entry = json.loads(_path_for(key).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    stored_at = entry.get("stored_at", 0)
    if max_age is not None and time.time() - stored_at > max_age:
        return None
    if stamp is not None and entry.get("stamp") != stamp:
        return None
    if entry.get("value") is None:
        return None
    return entry["value"], stored_at


def get(key: str, *, max_age: float | None = None, stamp: str | None = None) -> Any | None:
    """Return the cached value for ``key``, or None if it is missing, older than ``max_age`` seconds or has another stamp."""
    entry = get_entry(key, max_age=max_age, stamp=stamp)
    return None if entry is None else entry[0]


def put(key: str, value: Any, *, stamp: str | None = None) -> None:
    """Store ``value`` under ``key``; failures to write are ignored because the cache is only an optimisation."""
    with contextlib.suppress(OSError):
        write_atomic(_path_for(key), json.dumps({"stored_at": time.time(), "stamp": stamp, "value": value}))
