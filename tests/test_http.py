import ssl

import httpx
import pytest

from who_europe_mcp._http import HttpClient, NotFoundError, SourceError


def client_for(handler):
    return HttpClient(transport=httpx.MockTransport(handler), backoff=0)


async def tls_failure_message(text, url="https://dw.euro.who.int/api/v5/version"):
    """Return the SourceError text for a certificate failure with OpenSSL's ``text``, as httpx raises it."""

    def handler(request):
        cause = ssl.SSLCertVerificationError(1, text)
        raise httpx.ConnectError(text, request=request) from cause

    with pytest.raises(SourceError) as info:
        await client_for(handler).get_json(url)
    return str(info.value)


@pytest.mark.asyncio
async def test_retries_transient_status_then_succeeds():
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) < 3:
            return httpx.Response(503)
        return httpx.Response(200, json={"ok": True})

    assert await client_for(handler).get_json("https://example.test/x") == {"ok": True}
    assert len(calls) == 3


@pytest.mark.asyncio
async def test_gives_up_after_retries_with_reason():
    def handler(request):
        return httpx.Response(502)

    with pytest.raises(SourceError, match="failed after 3 attempts \\(HTTP 502\\)"):
        await client_for(handler).get_json("https://example.test/x")


@pytest.mark.asyncio
async def test_404_raises_not_found_without_retry():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(404)

    with pytest.raises(NotFoundError):
        await client_for(handler).get_json("https://example.test/missing")
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_tls_failure_names_host_and_fix():
    def handler(request):
        cause = ssl.SSLCertVerificationError(1, "certificate verify failed: unable to get local issuer certificate")
        raise httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED]", request=request) from cause

    with pytest.raises(SourceError) as info:
        await client_for(handler).get_json("https://dw.euro.who.int/api/v5/version")
    message = str(info.value)
    assert "dw.euro.who.int" in message
    assert "pip install -U certifi" in message
    assert "never turns certificate verification off" in message


@pytest.mark.asyncio
async def test_tls_failure_names_missing_intermediate_and_its_fix():
    # A host that leaves out its intermediate certificate gives the same OpenSSL text as an old root store.
    text = "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local issuer certificate"

    def handler(request):
        cause = ssl.SSLCertVerificationError(1, text)
        raise httpx.ConnectError(text, request=request) from cause

    with pytest.raises(SourceError) as info:
        await client_for(handler).get_json("https://dw.euro.who.int/api/v5/version")
    message = str(info.value)
    assert "Two causes give this error" in message
    assert "pip install -U certifi" in message
    assert "intermediate certificate" in message
    assert "wait until the host sends its full chain" in message
    assert "intercepts TLS" in message
    assert "use a network without the interception" in message
    assert "`openssl s_client -connect dw.euro.who.int:443 -showcerts`" in message
    assert "set SSL_CERT_FILE to that file" in message
    assert "`python -m certifi`" in message
    assert "never turns certificate verification off" in message


@pytest.mark.asyncio
@pytest.mark.parametrize("spelling", ["self-signed", "self signed"])
async def test_tls_failure_with_untrusted_root_in_chain_names_the_root_store_only(spelling):
    # An intercepting proxy that sends its own root gives this text (code 19), and the chain is complete.
    text = f"[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: {spelling} certificate in certificate chain"
    message = await tls_failure_message(text)
    assert "ends in a self-signed root certificate that this server does not trust" in message
    assert "pip install -U certifi" in message
    assert "it gives this error when it sends that root along" in message
    assert "use a network without the interception" in message
    assert "set SSL_CERT_FILE to that file" in message
    assert "Two causes" not in message
    assert "intermediate" not in message
    assert "never turns certificate verification off" in message


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("reason", "advice"),
    [
        ("certificate has expired", "check the clock first"),
        ("certificate is not yet valid", "check the clock first"),
        ("Hostname mismatch, certificate is not valid for 'dw.euro.who.int'.", "captive portal or proxy"),
        ("self-signed certificate", None),
    ],
)
async def test_tls_failure_for_another_reason_gives_no_root_store_or_chain_advice(reason, advice):
    text = f"[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: {reason}"
    message = await tls_failure_message(text)
    assert reason in message
    if advice:
        assert advice in message
    for other in ("Two causes", "certifi bundle", "pip install", "intermediate", "SSL_CERT_FILE", "intercepts TLS"):
        assert other not in message
    for other_advice in ("check the clock first", "captive portal or proxy"):
        if other_advice != advice:
            assert other_advice not in message
    assert "never turns certificate verification off" in message


@pytest.mark.asyncio
async def test_non_json_answer_is_reported():
    def handler(request):
        return httpx.Response(200, text="<html>maintenance</html>")

    with pytest.raises(SourceError, match="did not return JSON"):
        await client_for(handler).get_json("https://example.test/x")
