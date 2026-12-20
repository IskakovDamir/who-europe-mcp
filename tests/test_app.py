import pytest
from mcp.client import Client

import who_europe_mcp

EXPECTED_TOOLS = {
    "compare_countries",
    "compute_years_of_life_lost",
    "get_data_quality",
    "get_deaths_by_age",
    "get_measure_data",
    "get_measure_metadata",
    "list_countries",
    "list_datasets",
    "list_mortality_causes",
    "search_measures",
}


def test_package_has_version():
    assert who_europe_mcp.__version__ is not None


@pytest.fixture
async def tools():
    async with Client(who_europe_mcp.mcp) as client:
        return {tool.name: tool for tool in (await client.list_tools()).tools}


async def test_server_reports_the_package_version():
    """The initialize answer carried an empty version."""
    async with Client(who_europe_mcp.mcp) as client:
        info = client.server_info
    assert info.name == "who-europe-mcp"
    assert info.version == who_europe_mcp.__version__ != ""


async def test_tools_are_registered_once_with_descriptions(tools):
    assert set(tools) == EXPECTED_TOOLS
    for tool in tools.values():
        assert tool.description and "Example call" in tool.description


async def test_every_tool_is_annotated_as_read_only(tools):
    for name, tool in tools.items():
        hints = tool.annotations
        assert hints is not None and hints.title, name
        assert hints.read_only_hint is True and hints.destructive_hint is False, name
        assert hints.idempotent_hint is True and hints.open_world_hint is True, name


async def test_every_parameter_has_a_description(tools):
    for name, tool in tools.items():
        for parameter, schema in tool.input_schema.get("properties", {}).items():
            assert len(schema.get("description", "")) > 20, f"{name}.{parameter}"


async def test_every_country_parameter_says_that_names_work(tools):
    """compare_countries and compute_years_of_life_lost accepted names while their descriptions said codes only."""
    for name, parameter in (
        ("compare_countries", "countries"),
        ("get_measure_data", "countries"),
        ("compute_years_of_life_lost", "country"),
        ("get_deaths_by_age", "country"),
        ("get_data_quality", "country"),
    ):
        description = tools[name].input_schema["properties"][parameter].get("description", "")
        assert "Russian or Kazakh" in description and "Казахстан" in description, f"{name}.{parameter}"


async def test_fixed_choices_are_enumerations_in_the_schema(tools):
    sexes = ["MALE", "FEMALE", "ALL"]
    for name in ("get_deaths_by_age", "compute_years_of_life_lost"):
        assert tools[name].input_schema["properties"]["sex"]["enum"] == sexes, name
    compare = tools["compare_countries"].input_schema["properties"]["sex"]
    assert {"type": "string", "enum": sexes} in [
        {key: option[key] for key in ("type", "enum") if key in option} for option in compare["anyOf"]
    ]
    items = tools["get_measure_data"].input_schema["properties"]["sex"]["anyOf"][0]["items"]
    assert items["enum"] == sexes
    yll = tools["compute_years_of_life_lost"].input_schema["properties"]
    assert yll["life_table"]["enum"] == ["who_ghe", "gbd", "custom"]
    assert yll["unspecified_age"]["enum"] == ["redistribute", "exclude"]


async def test_a_value_outside_an_enumeration_gets_a_plain_sentence(call_tool):
    deaths = [{"age_group": "50-54", "deaths": 1}]
    table = await call_tool("compute_years_of_life_lost", {"deaths": deaths, "life_table": "gbd2023"})
    assert table.is_error
    assert "Unknown life_table 'gbd2023'. Use one of who_ghe, gbd, custom; who_ghe is the default." in (
        table.content[0].text
    )
    handling = await call_tool("compute_years_of_life_lost", {"deaths": deaths, "unspecified_age": "drop"})
    assert handling.is_error
    assert "Unknown unspecified_age 'drop'. Use one of redistribute, exclude." in handling.content[0].text
    sex = await call_tool("compute_years_of_life_lost", {"country": "KAZ", "year": 2019, "sex": "both"})
    assert sex.is_error and "Unknown sex 'both'. Use MALE, FEMALE or ALL." in sex.content[0].text
