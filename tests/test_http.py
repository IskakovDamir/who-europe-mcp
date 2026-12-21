import ssl
from pathlib import Path

import certifi
import httpx
import pytest

from who_europe_mcp._http import HttpClient, NotFoundError, SourceError, client_setup_error_message

ISSUER_NOT_FOUND = "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local issuer certificate"


@pytest.fixture(autouse=True)
def default_trust_store(monkeypatch):
    # The TLS advice depends on these variables, so each test starts without them.
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.delenv("SSL_CERT_DIR", raising=False)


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
    message = await tls_failure_message(ISSUER_NOT_FOUND, url="https://example.test/data")
    assert message.startswith("TLS certificate verification failed for example.test: ")
    assert "Two causes give this error" in message
    assert "a root store that lacks the root certificate of the host's chain" in message
    assert "pip install -U certifi" in message
    assert "intercepts TLS signs with its own root, which this store lacks unless someone added it" in message
    assert "use a network without the interception" in message
    assert "sends its certificate without the intermediate certificate that links it to a root" in message
    assert "Browsers often fill in a missing intermediate and Python does not" in message
    assert "wait until the host sends its full chain" in message
    # The path comes from the server's own certifi: `python -m certifi` in a shell may run another interpreter.
    assert f"write a file that holds this server's certifi bundle ({certifi.where()}) followed by" in message
    assert "python -m certifi" not in message
    assert "followed by the certificate in PEM form, and set SSL_CERT_FILE to that file" in message
    assert "in the env block of the MCP client configuration" in message
    assert message.endswith("This server never turns certificate verification off.")


@pytest.mark.asyncio
async def test_tls_failure_names_the_certifi_bundle_when_no_variable_is_set():
    message = await tls_failure_message(ISSUER_NOT_FOUND)
    assert f"the installed certifi bundle, version {certifi.__version__}" in message
    assert "since neither SSL_CERT_FILE nor SSL_CERT_DIR is set" in message
    assert "pip install -U certifi" in message


@pytest.mark.asyncio
async def test_tls_failure_names_the_file_in_ssl_cert_file_in_place_of_certifi(monkeypatch, tmp_path):
    bundle = tmp_path / "company-bundle.pem"
    bundle.write_text(Path(certifi.where()).read_text())
    monkeypatch.setenv("SSL_CERT_FILE", str(bundle))
    message = await tls_failure_message(ISSUER_NOT_FOUND)
    assert f"trusts the certificates in {bundle}, the file named in SSL_CERT_FILE" in message
    assert "an upgrade of certifi changes nothing here" in message
    assert f"put it in PEM form at the end of {bundle}" in message
    assert "pip install -U certifi" not in message
    assert "version" not in message


@pytest.mark.asyncio
async def test_tls_failure_names_the_directory_in_ssl_cert_dir_in_place_of_certifi(monkeypatch, tmp_path):
    monkeypatch.setenv("SSL_CERT_DIR", str(tmp_path))
    message = await tls_failure_message(ISSUER_NOT_FOUND)
    assert f"trusts the certificates in {tmp_path}, the directory named in SSL_CERT_DIR" in message
    assert "only under its hashed name, which `openssl rehash` creates" in message
    assert "an upgrade of certifi changes nothing here" in message
    assert f"no longer reads {tmp_path}" in message
    assert "pip install -U certifi" not in message


@pytest.mark.asyncio
async def test_tls_failure_names_ssl_cert_file_when_both_variables_are_set(monkeypatch, tmp_path):
    # httpx reads SSL_CERT_FILE before SSL_CERT_DIR, so the directory is out of use when both are set.
    bundle = tmp_path / "company-bundle.pem"
    bundle.write_text(Path(certifi.where()).read_text())
    cert_dir = tmp_path / "certs"
    cert_dir.mkdir()
    monkeypatch.setenv("SSL_CERT_FILE", str(bundle))
    monkeypatch.setenv("SSL_CERT_DIR", str(cert_dir))
    message = await tls_failure_message(ISSUER_NOT_FOUND)
    assert f"trusts the certificates in {bundle}, the file named in SSL_CERT_FILE" in message
    assert f"put it in PEM form at the end of {bundle}" in message
    assert str(cert_dir) not in message
    assert "SSL_CERT_DIR" not in message


@pytest.mark.asyncio
async def test_tls_failure_says_that_ssl_cert_dir_names_no_directory(monkeypatch, tmp_path):
    # httpx 0.29 reads SSL_CERT_DIR as soon as it is set and does not check the path, so a missing
    # directory leaves the server with no trusted certificates and the certifi bundle out of use.
    missing = tmp_path / "missing"
    monkeypatch.setenv("SSL_CERT_DIR", str(missing))
    message = await tls_failure_message(ISSUER_NOT_FOUND)
    assert f"SSL_CERT_DIR is set to {missing}, which is not a directory on this machine" in message
    assert "a directory of certificates prepared with `openssl rehash`" in message
    assert "this server reads no certificates from it" in message
    assert "or unset it so that the server uses the certifi bundle" in message
    assert "neither SSL_CERT_FILE nor SSL_CERT_DIR is set" not in message
    assert "pip install -U certifi" not in message
    assert "no longer reads" not in message
    assert "set SSL_CERT_FILE to that file" in message


async def setup_failure_message(url="https://127.0.0.1:9/"):
    # A real client, with no mock transport, so that httpx loads SSL_CERT_FILE as it does in the server.
    # The client fails while it is built, so no request is sent and the test needs no network.
    with pytest.raises(SourceError) as info:
        await HttpClient(retries=1, backoff=0).get(url)
    return str(info.value)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("make", "problem"),
    [
        (lambda tmp_path: tmp_path / "missing.pem", "which does not exist on this machine"),
        (lambda tmp_path: tmp_path, "which is a directory"),
        (lambda tmp_path: _write(tmp_path / "empty.pem", ""), "which this server could not load as certificates"),
        (lambda tmp_path: _write(tmp_path / "junk.pem", "not a certificate\n"), "which this server could not load"),
    ],
)
async def test_ssl_cert_file_that_cannot_be_loaded_names_the_variable_and_sends_nothing(
    monkeypatch, tmp_path, make, problem
):
    path = make(tmp_path)
    monkeypatch.setenv("SSL_CERT_FILE", str(path))
    message = await setup_failure_message()
    assert f"SSL_CERT_FILE is set to {path}, {problem}" in message
    assert "no request was sent" in message
    assert f"this server's certifi bundle ({certifi.where()})" in message
    assert "or unset it so that the server uses the certifi bundle" in message


@pytest.mark.asyncio
async def test_a_loadable_ssl_cert_file_builds_the_client(monkeypatch, tmp_path):
    bundle = _write(tmp_path / "bundle.pem", Path(certifi.where()).read_text())
    monkeypatch.setenv("SSL_CERT_FILE", str(bundle))
    client = HttpClient()._client()
    await client.aclose()


def test_client_setup_error_without_ssl_cert_file_keeps_the_original_error():
    message = client_setup_error_message(PermissionError(13, "Permission denied"))
    assert message.startswith("This server could not set up its HTTP client, and no request was sent")
    assert "PermissionError" in message
    assert "SSL_CERT_FILE" not in message


@pytest.mark.asyncio
async def test_tls_failure_treats_empty_variables_as_unset(monkeypatch):
    monkeypatch.setenv("SSL_CERT_FILE", "")
    monkeypatch.setenv("SSL_CERT_DIR", "")
    message = await tls_failure_message(ISSUER_NOT_FOUND)
    assert "since neither SSL_CERT_FILE nor SSL_CERT_DIR is set" in message
    assert "pip install -U certifi" in message


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("reason", "how_to_read"),
    [
        (
            "unable to get local issuer certificate",
            "a chain of one certificate means that the host sends no intermediate",
        ),
        (
            "self-signed certificate in certificate chain",
            "the last certificate is the root that this server does not trust",
        ),
    ],
)
async def test_tls_failure_gives_the_openssl_command_for_the_host_and_how_to_read_it(reason, how_to_read):
    text = f"[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: {reason}"
    message = await tls_failure_message(text, url="https://example.test/data")
    assert "`openssl s_client -connect example.test:443 -servername example.test -showcerts`" in message
    assert "lists the certificates that the host sends on a direct connection" in message
    assert "when one is set in HTTPS_PROXY" in message
    assert "the command needs `-proxy` with that proxy's host and port" in message
    assert how_to_read in message
    assert "shows which cause applies" not in message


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


def _write(path, text):
    path.write_text(text)
    return path
