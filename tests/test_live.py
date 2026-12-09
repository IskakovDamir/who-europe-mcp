"""Checks against the real WHO services. Run with `pytest --live`; CI skips them."""

import pytest

pytestmark = pytest.mark.live


async def test_api_version_is_v5(call_tool):
    data = (await call_tool("list_datasets")).structured_content
    assert data["source"]["api_version"].startswith("5.")
    assert "HFAMDB" in {d["code"] for d in data["data_sets"]}


async def test_all_cause_deaths_match_between_api_and_raw_files(call_tool):
    """The two WHO sources agree on all-cause deaths in Kazakhstan, 2019 (checked by hand on 2026-12-08)."""
    api = (
        await call_tool(
            "get_measure_data", {"measure_code": "HFAMDB_98", "countries": ["KAZ"], "years": "2019", "sex": ["ALL"]}
        )
    ).structured_content
    raw = (await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2019})).structured_content
    assert api["rows"][0]["value"] == raw["total"] == 133128


async def test_ischaemic_heart_disease_deaths_by_age(call_tool):
    data = (
        await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2019, "cause": "I20-I25"})
    ).structured_content
    assert data["cause"]["icd_list"] == "104"
    assert data["total"] == sum(g["deaths"] for g in data["age_groups"]) + data["unspecified_age"]


async def test_who_ghe_table_reads_from_the_real_pdf():
    from who_europe_mcp import _yll

    table = await _yll.load_who_ghe()
    assert list(table.group_values) == _yll.GHE_LABELS
    assert any("75-79" in note for note in table.notes)
    assert table.obtained_from.endswith(f"sha256 {_yll.GHE_PDF_SHA256})")


async def test_condensed_list_range_for_turkmenistan(call_tool):
    data = (
        await call_tool("get_deaths_by_age", {"country": "TKM", "year": 2013, "cause": "I20-I25", "sex": "MALE"})
    ).structured_content
    assert data["cause"]["icd_list"] == "101"
    assert "1067" in data["cause"]["matched"]
    assert data["total"] > 0 and data["ill_defined_share"] is not None


async def test_covid_19_coded_at_three_characters_is_refused_and_matches_hfa_mdb(call_tool):
    """Finland 2020 and Serbia 2021 code COVID-19 as U07 without a fourth character (checked 2026-12-09)."""
    refused = await call_tool("get_deaths_by_age", {"country": "FIN", "year": 2020, "cause": "U07.1-U07.2"})
    assert refused.is_error and "U07 only at three characters (558 deaths)" in refused.content[0].text
    fin = (await call_tool("get_deaths_by_age", {"country": "FIN", "year": 2020, "cause": "U07"})).structured_content
    api = (
        await call_tool(
            "get_measure_data",
            {"measure_code": "HFAMDB_862", "countries": ["FIN", "SRB"], "years": "2020-2021", "sex": ["ALL"]},
        )
    ).structured_content
    hfa = {(r["country"], r["year"]): r["value"] for r in api["rows"]}
    assert fin["total"] == hfa[("FIN", 2020)] == 558
    refused = await call_tool("get_deaths_by_age", {"country": "SRB", "year": 2021, "cause": "U07.1"})
    assert refused.is_error and "U07 only at three characters (27,702 deaths)" in refused.content[0].text
    srb = (await call_tool("get_deaths_by_age", {"country": "SRB", "year": 2021, "cause": "U07"})).structured_content
    assert srb["total"] == 27702
    # HFAMDB_862 (COVID-19, number of deaths) also counts U09 and U10, which Serbia reports for 40 deaths in 2021.
    wider = (
        await call_tool("get_deaths_by_age", {"country": "SRB", "year": 2021, "cause": "U07,U09,U10"})
    ).structured_content
    assert wider["total"] == hfa[("SRB", 2021)] == 27742


async def test_all_causes_for_portugal_2004_and_2005(call_tool):
    """Portugal reported 2004 and 2005 in the special list UE1; HFAMDB_98 holds 2004 (checked 2026-12-09)."""
    api = (
        await call_tool(
            "get_measure_data", {"measure_code": "HFAMDB_98", "countries": ["PRT"], "years": "2004", "sex": ["ALL"]}
        )
    ).structured_content
    raw = (await call_tool("get_deaths_by_age", {"country": "PRT", "year": 2004})).structured_content
    assert raw["cause"]["icd_list"] == "UE1"
    assert raw["total"] == api["rows"][0]["value"] == 102371
    assert (await call_tool("get_deaths_by_age", {"country": "PRT", "year": 2005})).structured_content[
        "total"
    ] == 107839


async def test_greece_2011_to_2013_come_from_the_icd9_file(call_tool):
    """HFAMDB_98 holds Greece for 2011 and 2012; 2013 is checked against the raw file alone (2026-12-09)."""
    api = (
        await call_tool(
            "get_measure_data",
            {"measure_code": "HFAMDB_98", "countries": ["GRC"], "years": "2011-2012", "sex": ["ALL"]},
        )
    ).structured_content
    hfa = {r["year"]: r["value"] for r in api["rows"]}
    expected = {2011: 111099, 2012: 116668, 2013: 111794}
    assert hfa == {2011: 111099, 2012: 116668}
    for year, deaths in expected.items():
        raw = (await call_tool("get_deaths_by_age", {"country": "GRC", "year": year})).structured_content
        assert raw["total"] == deaths and raw["cause"]["icd_list"] == "09B", year
        assert "morticd09.zip" in raw["source"]["citation"]


async def test_list_10m_years_match_hfa_mdb(call_tool):
    """The Netherlands 1996 to 1999 and Sweden 1997 to 1998 use list 10M (checked 2026-12-09)."""
    api = (
        await call_tool(
            "get_measure_data",
            {"measure_code": "HFAMDB_98", "countries": ["NLD", "SWE"], "years": "1996-1999", "sex": ["ALL"]},
        )
    ).structured_content
    hfa = {(r["country"], r["year"]): r["value"] for r in api["rows"]}
    expected = {
        ("NLD", 1996): 137561,
        ("NLD", 1997): 135783,
        ("NLD", 1998): 137482,
        ("NLD", 1999): 140487,
        ("SWE", 1997): 93349,
        ("SWE", 1998): 93628,
    }
    for (country, year), deaths in expected.items():
        raw = (await call_tool("get_deaths_by_age", {"country": country, "year": year})).structured_content
        assert raw["cause"]["icd_list"] == "10M", (country, year)
        assert raw["total"] == hfa[(country, year)] == deaths, (country, year)


async def test_a_missing_year_names_the_years_that_exist(call_tool):
    """Turkmenistan is in the files for 1981 to 2015 with a gap in 1983 and 1984 (checked 2026-12-09)."""
    result = await call_tool("get_deaths_by_age", {"country": "TKM", "year": 2019})
    assert result.is_error
    assert "They hold Turkmenistan for 1981-1982, 1985-2015." in result.content[0].text
