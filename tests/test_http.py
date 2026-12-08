import ssl

import httpx
import pytest

from who_europe_mcp._http import HttpClient, NotFoundError, SourceError


def client_for(handler):
    return HttpClient(transport=httpx.MockTransport(handler), backoff=0)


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
async def test_non_json_answer_is_reported():
    def handler(request):
        return httpx.Response(200, text="<html>maintenance</html>")

    with pytest.raises(SourceError, match="did not return JSON"):
        await client_for(handler).get_json("https://example.test/x")
