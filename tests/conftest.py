import json
import shutil
from pathlib import Path

import httpx
import pytest

pytest_plugins = ("pytest_asyncio",)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--live", action="store_true", default=False, help="run tests that call the real WHO services")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("--live"):
        return
    skip_live = pytest.mark.skip(reason="live test; run with --live")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip_live)


@pytest.fixture(scope="session")
def live_cache(tmp_path_factory):
    """One cache directory for all live tests of a run, so each WHO file is downloaded once; removed afterwards."""
    path = tmp_path_factory.mktemp("live-cache")
    yield path
    shutil.rmtree(path, ignore_errors=True)


@pytest.fixture(autouse=True)
def isolated_cache(request, tmp_path, monkeypatch):
    """Point the cache at a fresh directory for every offline test and reset the shared API client.

    Live tests share the session's ``live_cache`` instead. The user's own cache is never touched.
    """
    from who_europe_mcp import _api

    path = request.getfixturevalue("live_cache") if "live" in request.keywords else tmp_path / "cache"
    monkeypatch.setenv("WHO_EUROPE_MCP_CACHE_DIR", str(path))
    _api.use_api(None)
    yield path
    _api.use_api(None)


@pytest.fixture(autouse=True)
def no_network(request, monkeypatch):
    """Make an offline test fail at once if it reaches for the network; only live tests may call WHO."""
    if "live" in request.keywords:
        return

    async def refuse(self, http_request):
        raise RuntimeError(f"An offline test tried to reach {http_request.url}; use a mocked transport.")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", refuse)


FIXTURES = Path(__file__).parent / "fixtures" / "who_europe"


def replay_handler(fixtures: Path = FIXTURES):
    """An httpx handler that answers from the recorded files and returns 404 for anything not recorded."""
    index = json.loads((fixtures / "index.json").read_text())
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/api/v5")
        query = "&".join(f"{k}={v}" for k, v in sorted(request.url.params.items()))
        key = f"{path}?{query}" if query else path
        seen.append(key)
        name = index.get(key)
        if name is None:
            return httpx.Response(404, json={"message": "not recorded"})
        return httpx.Response(200, content=(fixtures / name).read_bytes(), headers={"content-type": "application/json"})

    handler.seen = seen
    return handler


@pytest.fixture
def who_api():
    """Install a WhoEuropeApi that replays the recorded answers."""
    from who_europe_mcp._api import WhoEuropeApi, use_api
    from who_europe_mcp._http import HttpClient

    handler = replay_handler()
    api = WhoEuropeApi(http=HttpClient(transport=httpx.MockTransport(handler), backoff=0))
    use_api(api)
    api.requests = handler.seen
    return api


@pytest.fixture
def who_api_with():
    """Install a WhoEuropeApi that asks ``override(request)`` first and replays the recorded answers otherwise."""
    from who_europe_mcp._api import WhoEuropeApi, use_api
    from who_europe_mcp._http import HttpClient

    def install(override):
        replay = replay_handler()

        def handler(request: httpx.Request) -> httpx.Response:
            answer = override(request)
            return answer if answer is not None else replay(request)

        api = WhoEuropeApi(http=HttpClient(transport=httpx.MockTransport(handler), backoff=0))
        use_api(api)
        return api

    return install


async def call(name: str, arguments: dict | None = None):
    """Call a tool through an in-memory MCP client and return the CallToolResult."""
    from mcp.client import Client

    import who_europe_mcp

    async with Client(who_europe_mcp.mcp) as client:
        return await client.call_tool(name, arguments or {})


@pytest.fixture
def call_tool():
    """Return the in-memory tool caller."""
    return call
