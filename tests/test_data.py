import httpx

ARGS_98 = {"measure_code": "HFAMDB_98", "countries": ["CARINFONET"], "years": "2013-2019"}


async def test_deaths_central_asia_values_and_gaps(who_api, call_tool):
    data = (await call_tool("get_measure_data", ARGS_98)).structured_content
    rows = {(r["country"], r["sex"], r["year"]): r["value"] for r in data["rows"]}
    # Same cells as the cross-check against the WHO Mortality Database raw files on 2026-12-08.
    assert rows[("KAZ", "MALE", 2019)] == 72222
    assert rows[("KAZ", "FEMALE", 2019)] == 60906
    assert rows[("UZB", "MALE", 2019)] == 84264
    coverage = data["coverage"]["countries"]
    assert coverage["TKM"] == ["2013-2015"]
    assert coverage["TJK"] == ["2016-2019"]
    assert data["without_data"]["countries"] == []
    assert data["has_more"] is False
    assert data["source"]["caveats"] and "under-registration" in data["source"]["caveats"][0]
    assert data["source"]["citation"].startswith('WHO Regional Office for Europe. "All causes, number of deaths')


async def test_pagination(who_api, call_tool):
    first = (await call_tool("get_measure_data", {**ARGS_98, "limit": 5})).structured_content
    second = (await call_tool("get_measure_data", {**ARGS_98, "limit": 5, "offset": 5})).structured_content
    assert first["returned"] == 5 and first["has_more"] is True
    assert first["total_rows"] == second["total_rows"] > 10
    assert first["rows"] != second["rows"]
    assert first["coverage"] == second["coverage"]
    assert first["note"].startswith(f"{first['total_rows']} rows match and this answer holds rows 1 to 5.")
    assert "offset=5" in first["note"] and "countries, years, sex or dimension_filters" in first["note"]
    assert "holds rows 6 to 10" in second["note"]


async def test_default_answer_is_small_and_names_shared_fields_once(who_api, call_tool):
    """The default was 500 rows, and every row repeated a null country_group and the same dimension."""
    from who_europe_mcp.tools import _data

    assert (_data.DEFAULT_LIMIT, _data.MAX_LIMIT) == (100, 1000)
    data = (await call_tool("get_measure_data", ARGS_98)).structured_content
    assert data["total_rows"] == 84 and data["returned"] == 84 and data["note"] is None
    assert data["same_in_every_row"] == {"country_group": None, "dimensions": {"AGE_GRP_LIST": "TOTAL"}}
    assert set(data["rows"][0]) == {"country", "year", "sex", "value", "display"}
    capped = (await call_tool("get_measure_data", {**ARGS_98, "limit": 50000})).structured_content
    assert capped["returned"] == 84
    # A field that differs between rows stays in the rows, and a single row keeps every field.
    mixed = (
        await call_tool(
            "get_measure_data",
            {
                "measure_code": "HFAMDB_113",
                "countries": ["CARINFONET"],
                "regional_averages": ["WHO_EURO"],
                "years": "2009-2019",
                "sex": ["ALL"],
            },
        )
    ).structured_content
    assert mixed["same_in_every_row"]["sex"] == "ALL" and "country_group" not in mixed["same_in_every_row"]
    assert all("sex" not in row and "country_group" in row for row in mixed["rows"])


def test_shared_fields_leave_one_row_whole():
    from who_europe_mcp.tools._data import shared_fields, without_shared

    one = {"country": "KAZ", "country_group": None, "year": 2019, "sex": "ALL", "value": 1.0, "display": "1"}
    assert shared_fields([one]) == {}
    two = [{**one, "dimensions": {"A": "x", "B": "y"}}, {**one, "year": 2020, "dimensions": {"A": "x", "B": "z"}}]
    same = shared_fields(two)
    assert same == {"country": "KAZ", "country_group": None, "sex": "ALL", "dimensions": {"A": "x"}}
    assert without_shared(two[1], same) == {"year": 2020, "value": 1.0, "display": "1", "dimensions": {"B": "z"}}


async def test_regional_average_alongside_countries(who_api, call_tool):
    args = {
        "measure_code": "HFAMDB_113",
        "countries": ["CARINFONET"],
        "regional_averages": ["WHO_EURO"],
        "years": "2009-2019",
        "sex": ["ALL"],
    }
    data = (await call_tool("get_measure_data", args)).structured_content
    euro = [r for r in data["rows"] if r["country_group"] == "WHO_EURO" and r["year"] == 2019]
    assert euro and euro[0]["value"] == 656.18
    assert data["coverage"]["regional_averages"]["WHO_EURO"] == ["2009-2019"]
    assert len(who_api.requests) >= 2


async def test_bad_inputs_are_explained(who_api, call_tool):
    bad_sex = await call_tool("get_measure_data", {**ARGS_98, "sex": ["BOTH"]})
    assert bad_sex.is_error and "MALE, FEMALE or ALL" in bad_sex.content[0].text
    bad_years = await call_tool("get_measure_data", {**ARGS_98, "years": "2019-2013"})
    assert bad_years.is_error and "ends before it starts" in bad_years.content[0].text
    bad_country = await call_tool("get_measure_data", {**ARGS_98, "countries": ["KAZZ"]})
    assert bad_country.is_error and "KAZ" in bad_country.content[0].text


async def test_compare_countries_uses_latest_earlier_year(who_api, call_tool):
    args = {"measure_code": "HFAMDB_113", "countries": ["CARINFONET"], "year": 2019, "regional_averages": ["WHO_EURO"]}
    data = (await call_tool("compare_countries", args)).structured_content
    ranking = {e["place"]: e for e in data["ranking"]}
    assert ranking["TKM"]["year_used"] == 2013 and ranking["TKM"]["is_requested_year"] is False
    assert ranking["TJK"]["year_used"] == 2017
    assert ranking["KAZ"]["value"] == 966.25 and ranking["KAZ"]["is_requested_year"] is True
    assert ranking["WHO_EURO"]["is_regional_average"] is True
    values = [e["value"] for e in data["ranking"]]
    assert values == sorted(values, reverse=True)
    assert data["without_data"] == []


# Values read by hand from the gateway website on 2026-12-08: Indicators Explorer, "Deaths(#), All causes",
# table view, sex "All" (https://gateway.euro.who.int/en/hfa-explorer/). These are the acceptance spot checks.
GATEWAY_SPOT_CHECKS = {
    ("KAZ", 2019): 133128,
    ("KGZ", 2019): 33295,
    ("TJK", 2019): 33461,
    ("UZB", 2019): 154569,
    ("TKM", 2015): 32247,
}


async def test_values_match_the_gateway_website(who_api, call_tool):
    data = (await call_tool("get_measure_data", ARGS_98)).structured_content
    rows = {(r["country"], r["year"]): r["value"] for r in data["rows"] if r["sex"] == "ALL"}
    for cell, expected in GATEWAY_SPOT_CHECKS.items():
        assert rows[cell] == expected, cell


def test_under_registration_note_covers_the_three_regions_it_names():
    """WHO/Europe's note names Central Asia, the Caucasus and the Balkans; only Central Asia carried it."""
    from who_europe_mcp._source import mortality_caveats

    for code in (
        "KAZ",
        "KGZ",
        "TJK",
        "TKM",
        "UZB",
        "ARM",
        "AZE",
        "GEO",
        "ALB",
        "BIH",
        "MNE",
        "MKD",
        "SRB",
        "carinfonet",
    ):
        assert mortality_caveats([code], is_mortality=True), code
    for code in ("FIN", "DEU", "GRC", "RUS", "WHO_EURO"):
        assert mortality_caveats([code], is_mortality=True) == [], code
    assert mortality_caveats(["GEO"], is_mortality=False) == []
    text = mortality_caveats(["GEO"], is_mortality=True)[0]
    assert "the Caucasus countries" in text and "names regions and no countries" in text


async def test_measure_data_for_a_caucasus_country_carries_the_caveat(who_api_with, call_tool):
    """Invented values in the API's layout, served for Georgia by a mocked transport."""

    def georgia(request: httpx.Request) -> httpx.Response | None:
        if not request.url.path.endswith("/measures/HFAMDB_98"):
            return None
        fact = {"dimensions": {"COUNTRY": "GEO", "YEAR": "2019", "SEX": "ALL"}, "value": {"numeric": 12.0}}
        return httpx.Response(200, json={"code": "HFAMDB_98", "full_name": "All causes, deaths", "data": [fact]})

    who_api_with(georgia)
    data = (
        await call_tool("get_measure_data", {"measure_code": "HFAMDB_98", "countries": ["GEO"], "years": "2019"})
    ).structured_content
    assert data["rows"][0]["value"] == 12.0
    assert any("the Caucasus countries" in c for c in data["source"]["caveats"])


async def test_an_unknown_measure_code_with_a_filter_is_named_as_unknown(who_api_with, call_tool):
    """With a filter, the API answers an unknown code with HTTP 400 about the COUNTRY attribute."""

    def api(request: httpx.Request) -> httpx.Response | None:
        measure = request.url.path.rsplit("/", 1)[-1]
        if "/measures/" not in request.url.path or "filter" not in request.url.params:
            return None
        if measure == "HFAMDB_XYZ":
            message = "Bad Request --- invalid attribute in filter string: COUNTRY"
            return httpx.Response(400, json={"error_code": 400, "message": message})
        if "NOPE" in request.url.params["filter"]:
            message = "Bad Request --- invalid attribute in filter string: NOPE"
            return httpx.Response(400, json={"error_code": 400, "message": message})
        return None

    who_api_with(api)
    unknown = await call_tool("get_measure_data", {"measure_code": "HFAMDB_XYZ", "countries": ["KAZ"]})
    assert unknown.is_error
    text = unknown.content[0].text
    assert "Measure 'HFAMDB_XYZ' was not found" in text and "search_measures" in text
    assert "invalid attribute" not in text
    compared = await call_tool("compare_countries", {"measure_code": "HFAMDB_XYZ", "countries": ["KAZ"], "year": 2019})
    assert compared.is_error and "search_measures" in compared.content[0].text
    # A code that exists keeps the API's message about the filter, with a pointer to the dimensions.
    bad_filter = await call_tool(
        "get_measure_data", {"measure_code": "HFAMDB_98", "countries": ["KAZ"], "dimension_filters": {"NOPE": "1"}}
    )
    assert bad_filter.is_error
    text = bad_filter.content[0].text
    assert "invalid attribute in filter string: NOPE" in text and "The measure HFAMDB_98 exists" in text


async def test_a_measure_code_with_spaces_or_lower_case_is_accepted(who_api, call_tool):
    args = {**ARGS_98, "measure_code": "  hfamdb_98 "}
    data = (await call_tool("get_measure_data", args)).structured_content
    assert data["measure"]["code"] == "HFAMDB_98" and data["total_rows"] > 10


async def test_a_single_year_may_be_a_number(who_api_with, call_tool):
    """years=2019 failed with a pydantic message, although year is an integer in the other tools."""
    seen = []

    def api(request: httpx.Request) -> httpx.Response | None:
        if not request.url.path.endswith("/measures/HFAMDB_98"):
            return None
        seen.append(request.url.params["filter"])
        fact = {"dimensions": {"COUNTRY": "KAZ", "YEAR": "2019", "SEX": "ALL"}, "value": {"numeric": 12.0}}
        return httpx.Response(200, json={"code": "HFAMDB_98", "full_name": "Invented", "data": [fact]})

    who_api_with(api)
    args = {"measure_code": "HFAMDB_98", "countries": ["KAZ"], "years": 2019}
    data = (await call_tool("get_measure_data", args)).structured_content
    assert data["filters"]["years"] == "2019" and data["rows"][0]["year"] == 2019
    assert seen == ["COUNTRY:KAZ;YEAR:2019"]
