"""Async HTTP access with retries and explicit, actionable errors."""

from __future__ import annotations

import asyncio
import os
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


def _exception_chain(exc: BaseException) -> list[BaseException]:
    chain: list[BaseException] = []
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        chain.append(current)
        current = current.__cause__ or current.__context__
    return chain


def _is_tls_failure(exc: BaseException) -> bool:
    for current in _exception_chain(exc):
        if isinstance(current, ssl.SSLCertVerificationError):
            return True
        if "CERTIFICATE_VERIFY_FAILED" in str(current) or "UNABLE_TO_VERIFY_LEAF_SIGNATURE" in str(current):
            return True
    return False


# OpenSSL's text for X509_V_ERR_UNABLE_TO_GET_ISSUER_CERT_LOCALLY (20).
_ISSUER_NOT_FOUND = "unable to get local issuer certificate"
# X509_V_ERR_SELF_SIGNED_CERT_IN_CHAIN (19); OpenSSL 3 writes "self-signed", OpenSSL 1.1 "self signed".
_ROOT_NOT_TRUSTED = ("self-signed certificate in certificate chain", "self signed certificate in certificate chain")
# X509_V_ERR_CERT_HAS_EXPIRED (10) and X509_V_ERR_CERT_NOT_YET_VALID (9).
_OUTSIDE_VALIDITY = ("certificate has expired", "certificate is not yet valid")
# Python's text for X509_V_ERR_HOSTNAME_MISMATCH (62).
_HOSTNAME_MISMATCH = "hostname mismatch"


def _trust_store() -> tuple[str, str]:
    """Return the kind and the path of the certificates that httpx trusts by default.

    httpx 0.28 and 0.29 read SSL_CERT_FILE, then SSL_CERT_DIR, when ``trust_env`` is on (the default, kept by
    HttpClient), and fall back to the certifi bundle. They take a variable as soon as it is set and not empty, without
    checking the path. A file in SSL_CERT_FILE that cannot be loaded stops the client from being built (see
    ``client_setup_error_message``), and a directory in SSL_CERT_DIR that does not exist leaves no trusted
    certificates. OpenSSL finds certificates in that directory only under their hashed names.
    """
    cert_file = os.environ.get("SSL_CERT_FILE", "")
    if cert_file:
        return "file", cert_file
    cert_dir = os.environ.get("SSL_CERT_DIR", "")
    if cert_dir:
        return "dir", cert_dir
    return "certifi", certifi.where()


def _store_advice() -> str:
    kind, path = _trust_store()
    if kind == "dir" and not os.path.isdir(path):
        return (
            f"SSL_CERT_DIR is set to {path}, which is not a directory on this machine, so this server reads no "
            "certificates from it. Set SSL_CERT_DIR to a directory of certificates prepared with `openssl rehash`, "
            "or unset it so that the server uses the certifi bundle. "
        )
    if kind == "file":
        return (
            f"This server trusts the certificates in {path}, the file named in SSL_CERT_FILE, in place of the "
            "certifi bundle, so an upgrade of certifi changes nothing here. "
        )
    if kind == "dir":
        return (
            f"This server trusts the certificates in {path}, the directory named in SSL_CERT_DIR, in place of the "
            "certifi bundle, so an upgrade of certifi changes nothing here. OpenSSL finds a certificate in that "
            "directory only under its hashed name, which `openssl rehash` creates. "
        )
    return (
        f"This server trusts the installed certifi bundle, version {certifi.__version__}, "
        "since neither SSL_CERT_FILE nor SSL_CERT_DIR is set. "
        "If the bundle is old, upgrade it with `pip install -U certifi` (or reinstall this package) and try again. "
    )


def client_setup_error_message(exc: OSError) -> str:
    """Explain an error raised while the HTTP client loads its trusted certificates, before any request."""
    kind, path = _trust_store()
    detail = f"{type(exc).__name__}: {exc}"
    if kind != "file":
        return f"This server could not set up its HTTP client, and no request was sent ({detail})."
    if not os.path.exists(path):
        problem = "which does not exist on this machine"
    elif os.path.isdir(path):
        problem = "which is a directory"
    else:
        problem = "which this server could not load as certificates in PEM form"
    return (
        f"This server could not set up TLS, and no request was sent, because SSL_CERT_FILE is set to {path}, "
        f"{problem} ({detail}). Set SSL_CERT_FILE to a file of certificates in PEM form, for example a copy of "
        f"this server's certifi bundle ({certifi.where()}) with the certificate you need added at the end, "
        "or unset it so that the server uses the certifi bundle."
    )


def _add_certificate_advice() -> str:
    kind, path = _trust_store()
    if kind == "file" and os.path.isfile(path):
        return (
            f"To add a certificate, put it in PEM form at the end of {path}, or at the end of a copy of that file "
            "that SSL_CERT_FILE then names. "
        )
    advice = (
        f"To add a certificate, write a file that holds this server's certifi bundle ({certifi.where()}) "
        "followed by the certificate in PEM form, and set SSL_CERT_FILE to that file in the environment "
        "of this server, for example in the env block of the MCP client configuration. "
    )
    if kind == "dir" and os.path.isdir(path):
        advice += f"The server then reads that file and no longer reads {path}. "
    return advice


def _openssl_advice(host: str) -> str:
    return (
        f"`openssl s_client -connect {host}:443 -servername {host} -showcerts` lists the certificates that the "
        "host sends on a direct connection. This server's requests go through a proxy when one is set in "
        "HTTPS_PROXY or, on macOS and Windows, in the system's proxy settings, and then the command needs "
        "`-proxy` with that proxy's host and port to see the same certificates. "
    )


def _issuer_not_found_advice(host: str) -> str:
    return (
        "Two causes give this error, and its text is the same for both. "
        "The first is a root store that lacks the root certificate of the host's chain. "
        + _store_advice()
        + "A proxy, antivirus program or company network that intercepts TLS signs with its own root, "
        "which this store lacks unless someone added it: use a network without the interception, "
        "or add that root certificate as described at the end. "
        "The second cause is a host that sends its certificate without the intermediate certificate "
        "that links it to a root. Browsers often fill in a missing intermediate and Python does not, "
        "so the site can open in a browser and still fail here. "
        "If the host sends an incomplete chain, wait until the host sends its full chain, "
        "or add the missing intermediate as described at the end. "
        + _openssl_advice(host)
        + "In its output, a chain of one certificate means that the host sends no intermediate, and an issuer "
        "that names a proxy, an antivirus program or a company points to interception. " + _add_certificate_advice()
    )


def _root_not_trusted_advice(host: str) -> str:
    return (
        "The chain that reached this machine ends in a self-signed root certificate that this server does not "
        "trust. "
        + _store_advice()
        + "A proxy, antivirus program or company network that intercepts TLS signs with its own root, "
        "and it gives this error when it sends that root along: use a network without the interception, "
        "or add that root certificate as described at the end. "
        + _openssl_advice(host)
        + "In its output, the last certificate is the root that this server does not trust, and its name shows "
        "whether it belongs to a proxy, an antivirus program or a company. " + _add_certificate_advice()
    )


def _other_reason_advice(reason: str) -> str:
    if any(phrase in reason for phrase in _OUTSIDE_VALIDITY):
        return (
            "A certificate outside its dates of validity gives this reason, and so does a wrong date or time "
            "on this machine, so check the clock first. "
        )
    if _HOSTNAME_MISMATCH in reason:
        return (
            "The certificate that reached this machine is for another name. A host that serves the wrong "
            "certificate gives this reason, and so does a captive portal or proxy that answers in place of the host. "
        )
    return ""


def tls_error_message(host: str, exc: BaseException) -> str:
    """Build the message shown when certificate verification fails.

    The advice follows OpenSSL's reason. "unable to get local issuer certificate" has two causes with the same
    text, a root store without the host's root and a host that leaves out its intermediate certificate, so the
    message names both. "self-signed certificate in certificate chain" means a root that the store lacks, which
    an intercepting proxy gives when it sends its own root. Other reasons, such as an expired certificate or a
    host name mismatch, get no advice about the root store or the chain.
    """
    reason = " ".join(str(current) for current in _exception_chain(exc)).lower()
    if _ISSUER_NOT_FOUND in reason:
        advice = _issuer_not_found_advice(host)
    elif any(phrase in reason for phrase in _ROOT_NOT_TRUSTED):
        advice = _root_not_trusted_advice(host)
    else:
        advice = _other_reason_advice(reason)
    return (
        f"TLS certificate verification failed for {host}: {exc}. "
        + advice
        + "This server never turns certificate verification off."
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
        try:
            return httpx.AsyncClient(
                timeout=self._timeout,
                headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                transport=self._transport,
                follow_redirects=True,
            )
        except OSError as exc:  # ssl.SSLError is an OSError; httpx loads SSL_CERT_FILE here
            raise SourceError(client_setup_error_message(exc)) from exc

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
