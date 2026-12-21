"""Async HTTP access with retries and explicit, actionable errors."""

from __future__ import annotations

import asyncio
import ssl
from typing import Any

import certifi
import httpx
from mcp.server.mcpserver.exceptions import ToolError

USER_AGENT = "who-europe-mcp (https://github.com/IskakovDamir/who-europe-mcp)"
RETRY_STATUS = {429, 500, 502, 503, 504}


class SourceError(ToolError):
    """A failure while talking to a data source, with a message meant for the agent.

    ``status_code`` holds the HTTP status when the source answered with an error status.
    """

    status_code: int | None = None


class NotFoundError(SourceError):
    """The source answered 404 for the requested object."""


def _is_tls_failure(exc: BaseException) -> bool:
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, ssl.SSLCertVerificationError):
            return True
        if "CERTIFICATE_VERIFY_FAILED" in str(current) or "UNABLE_TO_VERIFY_LEAF_SIGNATURE" in str(current):
            return True
        current = current.__cause__ or current.__context__
    return False


def tls_error_message(host: str, exc: BaseException) -> str:
    """Build the message shown when certificate verification fails.

    A root store without the host's root and a host that leaves out its intermediate certificate give the
    same OpenSSL text ("unable to get local issuer certificate"), so the message names both causes and what
    to do about each.
    """
    return (
        f"TLS certificate verification failed for {host}: {exc}. "
        "Two causes give this error, and its text is the same for both. "
        "The first is a root store that lacks the root certificate of the host's chain. "
        f"This server trusts the installed certifi bundle, version {certifi.__version__}, "
        "or the file named in SSL_CERT_FILE when that variable is set. "
        "If the bundle is old, upgrade it with `pip install -U certifi` (or reinstall this package) and try again. "
        "A proxy, antivirus program or company network that intercepts TLS signs with its own root, "
        "which certifi does not hold: use a network without the interception, "
        "or add that root certificate as described at the end. "
        "The second cause is a host that sends its certificate without the intermediate certificate "
        "that links it to a root. Browsers often fill in a missing intermediate and Python does not, "
        "so the site can open in a browser and still fail here. "
        "If the host sends an incomplete chain, wait until the host sends its full chain, "
        "or add the missing intermediate as described at the end. "
        f"`openssl s_client -connect {host}:443 -showcerts` lists the certificates that reach this machine "
        "and shows which cause applies. "
        "To add a certificate, write a file that holds the certifi bundle (`python -m certifi` prints its path) "
        "followed by the certificate in PEM form, and set SSL_CERT_FILE to that file in the environment "
        "of this server, for example in the env block of the MCP client configuration. "
        "This server never turns certificate verification off."
    )


class HttpClient:
    """A small wrapper around ``httpx.AsyncClient`` with retries for transient failures."""

    def __init__(
        self,
        *,
        timeout: float = 60.0,
        retries: int = 3,
        backoff: float = 1.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._timeout = timeout
        self._retries = retries
        self._backoff = backoff
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=self._timeout,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            transport=self._transport,
            follow_redirects=True,
        )

    async def get_json(self, url: str, params: dict[str, str] | None = None) -> Any:
        """GET ``url`` and decode JSON, retrying timeouts, connection errors and 429/5xx answers."""
        response = await self.get(url, params=params)
        try:
            return response.json()
        except ValueError as exc:
            raise SourceError(f"{response.request.url} did not return JSON (status {response.status_code}).") from exc

    async def get(self, url: str, params: dict[str, str] | None = None) -> httpx.Response:
        """GET ``url`` and return the response, raising ``SourceError`` with a clear message on failure."""
        last_error: str = ""
        async with self._client() as client:
            for attempt in range(1, self._retries + 1):
                try:
                    response = await client.get(url, params=params)
                except httpx.HTTPError as exc:
                    if _is_tls_failure(exc):
                        raise SourceError(tls_error_message(httpx.URL(url).host, exc)) from exc
                    last_error = f"{type(exc).__name__}: {exc}"
                else:
                    if response.status_code == 404:
                        raise NotFoundError(f"{response.request.url} returned 404 (not found).")
                    if response.status_code not in RETRY_STATUS:
                        if response.status_code >= 400:
                            error = SourceError(
                                f"{response.request.url} returned HTTP {response.status_code}: {response.text[:300]}"
                            )
                            error.status_code = response.status_code
                            raise error
                        return response
                    last_error = f"HTTP {response.status_code}"
                if attempt < self._retries:
                    await asyncio.sleep(self._backoff * attempt)
        raise SourceError(f"{url} failed after {self._retries} attempts ({last_error}). The service may be down.")
