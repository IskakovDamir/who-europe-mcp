import pytest
from mcp.client import Client

import who_europe_mcp

EXPECTED_TOOLS = {
    "compare_countries",
    "get_measure_data",
    "get_measure_metadata",
    "list_countries",
    "list_datasets",
    "search_measures",
}


def test_package_has_version():
    assert who_europe_mcp.__version__ is not None


@pytest.mark.asyncio
async def test_tools_are_registered_once_with_descriptions():
    async with Client(who_europe_mcp.mcp) as client:
        tools = (await client.list_tools()).tools
    names = [t.name for t in tools]
    assert len(names) == len(set(names))
    assert EXPECTED_TOOLS <= set(names)
    for tool in tools:
        assert tool.description and "Example call" in tool.description
