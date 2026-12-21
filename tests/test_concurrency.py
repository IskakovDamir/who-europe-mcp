"""Sessions that share one cache directory.

Several MCP clients on one machine start one server process each, and all of them use the same cache. The first
calls after an empty cache then download the same raw file at the same moment.
"""

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from synthetic import row, zipped

from who_europe_mcp import _cache

PROCESSES = 6
CHILD = """
import asyncio, json, sys
from who_europe_mcp import _wmd
from who_europe_mcp._http import HttpClient

async def main():
    files = _wmd.MortalityFiles(http=HttpClient(timeout=30, retries=1), base_url=sys.argv[1])
    rows, meta = await files.rows("morticd10_part5", "4182")
    print(json.dumps({"rows": len(rows), "deaths": sum(r.deaths[0] for r in rows), "bytes": meta["bytes"]}))

asyncio.run(main())
"""


def big_synthetic_file() -> bytes:
    """A raw file of a few megabytes: two rows for Kazakhstan and filler rows for a country code nobody asks for."""
    rows = [row("4182", 2019, "104", "AAA", 1, "00", {18: 7}), row("4182", 2019, "104", "AAA", 2, "00", {19: 5})]
    rows += [row("9999", 2019, "104", f"X{n % 100:02d}", 1, "00", {18: n % 9}) for n in range(40_000)]
    return zipped("Morticd10_part5", rows)


@pytest.fixture
def raw_file_server():
    """A local HTTP server that holds every request until all processes have asked, then answers them together."""
    body = big_synthetic_file()
    together = threading.Barrier(PROCESSES)
    served = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            served.append(self.path)
            try:
                together.wait(timeout=20)
            except threading.BrokenBarrierError:
                pass
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Last-Modified", "Wed, 02 Sep 2026 04:38:49 GMT")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}/", served, len(body)
    server.shutdown()
    server.server_close()


def test_processes_that_share_an_empty_cache_all_get_the_file(raw_file_server, isolated_cache):
    """Three sessions on an empty cache failed 5 times in 24 with FileNotFoundError on a shared temporary name."""
    base_url, served, size = raw_file_server
    source = str(Path(__file__).resolve().parent.parent / "src")
    env = {**os.environ, "WHO_EUROPE_MCP_CACHE_DIR": str(isolated_cache), "PYTHONPATH": source}
    children = [
        subprocess.Popen(
            [sys.executable, "-c", CHILD, base_url], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
        )
        for _ in range(PROCESSES)
    ]
    results = [(child.wait(timeout=120), *child.communicate()) for child in children]
    failures = [stderr.strip().splitlines()[-1] for code, _stdout, stderr in results if code != 0]
    assert failures == []
    # A process that starts late may find the file already in the cache, so at least one download is enough; what
    # matters is that every process read the complete file.
    assert 1 <= len(served) <= PROCESSES
    for _code, stdout, _stderr in results:
        assert json.loads(stdout) == {"rows": 2, "deaths": 12, "bytes": size}
    folder = isolated_cache / "who-mortality-database"
    assert sorted(p.name for p in folder.iterdir()) == [
        "morticd10_part5.4182.json",
        "morticd10_part5.json",
        "morticd10_part5.zip",
    ]
    assert (folder / "morticd10_part5.zip").stat().st_size == size


def test_atomic_writes_from_many_threads_leave_one_complete_file(tmp_path):
    target = tmp_path / "nested" / "value.json"
    payloads = [json.dumps({"writer": n, "padding": "x" * 200_000}) for n in range(8)]
    errors = []

    def write(payload):
        try:
            for _ in range(20):
                _cache.write_atomic(target, payload)
        except OSError as exc:
            errors.append(exc)

    threads = [threading.Thread(target=write, args=(payload,)) for payload in payloads]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert target.read_text() in payloads
    assert [p.name for p in target.parent.iterdir()] == ["value.json"]  # no temporary file is left behind


def test_a_write_that_fails_before_the_rename_keeps_the_old_file(tmp_path, monkeypatch):
    """The test above also passes with a plain write; this one fails unless the new file only appears whole."""
    target = tmp_path / "value.json"
    _cache.write_atomic(target, "old")

    def fail(source, destination):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(_cache.os, "replace", fail)
    with pytest.raises(OSError):
        _cache.write_atomic(target, "new and longer")
    assert target.read_text() == "old"
    assert [p.name for p in tmp_path.iterdir()] == ["value.json"]


def test_half_written_cache_files_count_as_missing(tmp_path):
    broken = tmp_path / "broken.json"
    broken.write_text('{"stamp": "1|None|')
    assert _cache.read_json(broken) is None
    assert _cache.read_json(tmp_path / "absent.json") is None


async def test_a_half_written_extract_or_metadata_file_is_read_again(call_tool, isolated_cache):
    """The test above checks the helper only; this one breaks the files that the tools themselves read."""
    import httpx

    from who_europe_mcp import _wmd
    from who_europe_mcp._http import HttpClient
    from who_europe_mcp.tools import _mortality

    served = zipped("Morticd10_part5", [row("4182", 2019, "104", "AAA", 1, "00", {18: 7})])
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=served))
    _mortality.use_files(_wmd.MortalityFiles(http=HttpClient(transport=transport, backoff=0)))
    try:
        first = await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2019})
        assert first.structured_content["total"] == 7
        folder = isolated_cache / "who-mortality-database"
        for name in ("morticd10_part5.4182.json", "morticd10_part5.json"):
            (folder / name).write_text('{"stamp": "1|None|')
        result = await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2019})
    finally:
        _mortality.use_files(None)
    assert not result.is_error, result.content[0].text
    assert result.structured_content["total"] == 7


async def test_a_cache_error_tells_the_agent_to_try_again(call_tool, monkeypatch):
    """A FileNotFoundError from the cache reached the agent as a bare "Error executing tool get_deaths_by_age"."""
    import httpx

    from who_europe_mcp import _wmd
    from who_europe_mcp._http import HttpClient
    from who_europe_mcp.tools import _mortality

    served = zipped("Morticd10_part5", [row("4182", 2019, "104", "AAA", 1, "00", {18: 7})])
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=served))
    _mortality.use_files(_wmd.MortalityFiles(http=HttpClient(transport=transport, backoff=0)))

    def fail(source, target):
        raise FileNotFoundError(2, "No such file or directory", str(source))

    monkeypatch.setattr(_cache.os, "replace", fail)
    try:
        result = await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2019})
    finally:
        _mortality.use_files(None)
    assert result.is_error
    text = result.content[0].text
    assert "The local cache in" in text and "FileNotFoundError" in text and "Try the call again." in text
