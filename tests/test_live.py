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


async def test_external_causes_lumped_under_y34(call_tool):
    """Slovakia 2007 holds all 2,968 external-cause deaths under Y34, Bosnia and Herzegovina 2019 918 of 927."""
    from who_europe_mcp._source import EXTERNAL_CAUSES_SENTENCE

    refused = await call_tool("get_deaths_by_age", {"country": "SVK", "year": 2007, "cause": "X60-X84"})
    assert refused.is_error and "has 2,968 of its 2,968 deaths from external causes" in refused.content[0].text
    args = {"country": "BIH", "year": 2019, "cause": "X60-X84"}
    data = (await call_tool("get_deaths_by_age", args)).structured_content
    assert data["total"] == 7
    assert "has 918 of its 927 deaths from external causes" in data["source"]["caveats"][-1]
    everything = (
        await call_tool("get_deaths_by_age", {"country": "BIH", "year": 2019, "cause": "V01-Y89"})
    ).structured_content
    assert everything["total"] == 927
    yll = (await call_tool("compute_years_of_life_lost", args)).structured_content
    assert any(EXTERNAL_CAUSES_SENTENCE in c for c in yll["source"]["caveats"])


async def test_statements_quoted_from_whos_documentation_are_in_the_pdf():
    """The sentences this server attributes to WHO's documentation are read from the PDF that WHO serves."""
    from who_europe_mcp import _wmd_docs
    from who_europe_mcp._source import EXTERNAL_CAUSES_SENTENCE

    text, source = await _wmd_docs.documentation_text()
    flat = " ".join(text.split())
    assert source["url"].startswith("https://cdn.who.int/")
    assert EXTERNAL_CAUSES_SENTENCE in flat
    assert "10M ICD10 3 and 4 (detailed) character list." in flat
    assert "CH00 A00-Y89 ALL CAUSES OF DEATH" in flat
    assert 'cause "AAA" refers to total deaths from all causes combined' in flat


async def test_list_101_special_codes_and_malignant_neoplasms(call_tool):
    """Andorra 2020 and Turkmenistan 1999 and 2013 report in the condensed list 101 (checked 2026-12-09)."""
    api = (
        await call_tool(
            "get_measure_data",
            {"measure_code": "HFAMDB_619", "countries": ["TKM"], "years": "1999,2013", "sex": ["ALL"]},
        )
    ).structured_content
    hfa = {r["year"]: r["value"] for r in api["rows"]}
    # The listed malignant sub-items add up to 1,116 and 2,471; "Neoplasms" minus "Remainder of neoplasms" gives
    # the values that HFAMDB_619 (malignant neoplasms, number of deaths) holds.
    for year, deaths in {1999: 1820, 2013: 2472}.items():
        raw = (
            await call_tool("get_deaths_by_age", {"country": "TKM", "year": year, "cause": "C00-C97"})
        ).structured_content
        assert raw["total"] == hfa[year] == deaths, year
        assert "1026 (Neoplasms) minus 1047 (Remainder of neoplasms)" in raw["cause"]["matched"]
    vaping = (
        await call_tool("get_deaths_by_age", {"country": "AND", "year": 2020, "cause": "U07.0"})
    ).structured_content
    assert vaping["total"] == 0 and "1903" not in vaping["cause"]["matched"]
    covid = (
        await call_tool("get_deaths_by_age", {"country": "AND", "year": 2020, "cause": "U07.1-U07.2"})
    ).structured_content
    assert covid["total"] == 81 and "1903 (COVID-19)" in covid["cause"]["matched"]


async def test_under_registration_caveat_for_the_caucasus_and_the_raw_files(call_tool):
    geo = (
        await call_tool("get_measure_data", {"measure_code": "HFAMDB_98", "countries": ["GEO"], "years": "2019"})
    ).structured_content
    assert any("under-registration" in c for c in geo["source"]["caveats"])
    tjk = (await call_tool("list_mortality_causes", {"country": "TJK", "year": 2019, "prefix": "I"})).structured_content
    assert any("under-registration" in c for c in tjk["source"]["caveats"])
    groups = (await call_tool("list_countries", {"group": "WESTERN_BALKANS"})).structured_content
    # The members of WHO/Europe's group, which the server uses for "some countries in the Balkans region".
    assert {c["code"] for c in groups["countries"]} == {"ALB", "BIH", "MNE", "MKD", "SRB", "RS-XKX"}


async def test_measure_metadata_gives_the_year_bounds(call_tool):
    data = (await call_tool("get_measure_metadata", {"measure_code": "HFAMDB_113"})).structured_content
    years = data["dimensions"]["YEAR"]
    assert isinstance(years["lower_bound"], int) and years["lower_bound"] <= 1980
    assert isinstance(years["upper_bound"], int) and years["upper_bound"] >= 2019
    assert "KAZ" in data["dimensions"]["COUNTRY"]["values"]


async def test_an_unknown_measure_code_with_a_filter(call_tool):
    result = await call_tool("get_measure_data", {"measure_code": "HFAMDB_XYZ", "countries": ["KAZ"]})
    assert result.is_error
    assert "Measure 'HFAMDB_XYZ' was not found" in result.content[0].text


async def test_the_known_limits_of_0_1_4_are_closed(call_tool):
    """Values read from WHO's files on 2026-12-21 with who-europe-mcp 0.1.5."""
    tkm = await call_tool("get_deaths_by_age", {"country": "TKM", "year": 1999, "cause": "C50"})
    assert tkm.is_error and "1026 (Neoplasms) holds 704 deaths (all sexes together)" in tkm.content[0].text
    gbr = (
        await call_tool("get_deaths_by_age", {"country": "GBR", "year": 2023, "cause": "I21.9", "sex": "FEMALE"})
    ).structured_content
    assert gbr["total"] == 7946
    svk = await call_tool("get_deaths_by_age", {"country": "SVK", "year": 2007, "cause": "Y10-Y34"})
    assert svk.is_error and "includes Y34" in svk.content[0].text
    prefixed = await call_tool("get_deaths_by_age", {"country": "FIN", "year": 2020, "cause": "103:U071"})
    assert prefixed.is_error and "Ask for U07" in prefixed.content[0].text


async def test_the_points_of_the_review_of_0_1_5(call_tool):
    """Values read from WHO's files on 2026-12-21 after the review of 0.1.5."""
    # B00 is herpes in ICD-10 and all causes in list 09N, which Kyrgyzstan used in 1995.
    kgz = await call_tool("get_deaths_by_age", {"country": "KGZ", "year": 1995, "cause": "B00"})
    text = kgz.content[0].text
    assert kgz.is_error and "B00 was read as an ICD-10 code" in text and "('All causes' in WHO's documentation" in text
    # Y34 alone is answered with WHO's caveat; a range that holds it with other codes is refused.
    mne = (await call_tool("get_deaths_by_age", {"country": "MNE", "year": 2006, "cause": "Y34"})).structured_content
    assert mne["total"] == 293 and any("Table 9" in c for c in mne["source"]["caveats"])
    bih = (
        await call_tool("get_deaths_by_age", {"country": "BIH", "year": 2020, "cause": "Y34", "sex": "MALE"})
    ).structured_content
    assert bih["total"] == 665
    # List 10M is in the scope of the coding-shifts method since its amendment of 2026-12-21, and adds no flag.
    nld = (await call_tool("get_data_quality", {"country": "NLD", "years": "1996-1999"})).structured_content
    assert [y["coding_shift_flags"] for y in nld["years"]] == [[], [], [], []]


async def test_data_quality_for_kazakhstan_georgia_and_austria(call_tool):
    """Values read from WHO's files on 2026-12-21; the flags equal those of coding-shifts' flags.csv."""
    kaz = (await call_tool("get_data_quality", {"country": "KAZ", "years": "2012-2013,2024"})).structured_content
    by_year = {y["year"]: y for y in kaz["years"]}
    assert by_year[2012]["ill_defined"]["share"] == 0.2224 and by_year[2013]["ill_defined"]["share"] == 0.0661
    assert by_year[2013]["list_changed"] is True and by_year[2013]["icd_list"] == "103"
    g93_2013 = next(c for c in by_year[2013]["garbage_codes"]["not_separable"] if c["code"] == "G93")
    assert (g93_2013["deaths"], g93_2013["share"]) == (2193, 0.0161)
    g93_2024 = next(c for c in by_year[2024]["garbage_codes"]["largest_categories"] if c["category"] == "G93")
    assert g93_2024["category_share"] == 0.1411
    flags = {(f["chapter"], f["kind"], f["from_year"]) for f in by_year[2013]["coding_shift_flags"]}
    assert flags == {
        ("G00-G99", "step", 2012),
        ("G00-G99", "drift", 2008),
        ("J00-J99", "step", 2012),
        ("J00-J99", "drift", 2008),
        ("K00-K93", "drift", 2008),
        ("R00-R99", "step", 2012),
    }
    geo = (await call_tool("get_data_quality", {"country": "GEO", "years": "2010"})).structured_content
    assert geo["years"][0]["ill_defined"]["share"] == 0.5501
    assert ("R00-R99", "step", 2009) in {
        (f["chapter"], f["kind"], f["from_year"]) for f in geo["years"][0]["coding_shift_flags"]
    }
    aut = (await call_tool("get_data_quality", {"country": "AUT", "years": "2010-2024"})).structured_content
    labels = [f["labels"] for y in aut["years"] for f in y["coding_shift_flags"]]
    assert labels and all(label == ["expected: COVID-19"] for label in labels)


async def test_russian_names_notes_and_aliases(call_tool):
    """Checked on 2026-12-21 against the Data Warehouse with lang=RU."""
    from who_europe_mcp import _names

    countries = (await call_tool("list_countries", {"language": "ru"})).structured_content
    assert {c["code"]: c["short_name"] for c in countries["countries"]}["KGZ"] == "Кыргызстан"
    found = (
        await call_tool("search_measures", {"query": "численность населения", "language": "ru"})
    ).structured_content
    assert "HFA_1" in [m["code"] for m in found["matches"]]
    meta = (await call_tool("get_measure_metadata", {"measure_code": "HFA_221", "language": "ru"})).structured_content
    assert meta["full_name"].lower().startswith("скс бронхит") and meta["api_full_name"].startswith("Ронхит")
    hfamdb = (
        await call_tool("get_measure_metadata", {"measure_code": "HFAMDB_113", "language": "ru"})
    ).structured_content
    assert "language_note" in hfamdb
    kgz = (await call_tool("get_deaths_by_age", {"country": "Кыргызстан", "year": 2019})).structured_content
    assert kgz["country"]["iso3"] == "KGZ"
    # Every Russian cause name finds at least one HFA-MDB measure through its English search words.
    for entry in _names._data(_names.CAUSES_FILE)["causes"]:
        data = (
            await call_tool("search_measures", {"query": entry["search"], "data_set": "HFAMDB", "limit": 1})
        ).structured_content
        assert data["match_mode"] == "all_words" and data["matches"], entry["search"]
