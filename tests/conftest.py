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


@pytest.fixture(autouse=True)
def isolated_cache(tmp_path, monkeypatch):
    """Point the cache at a fresh directory for every test and reset the shared API client."""
    from who_europe_mcp import _api

    monkeypatch.setenv("WHO_EUROPE_MCP_CACHE_DIR", str(tmp_path / "cache"))
    _api.use_api(None)
    yield tmp_path / "cache"
    _api.use_api(None)
