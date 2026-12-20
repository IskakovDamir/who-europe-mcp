"""Tests for the WHO Mortality Database tools.

WHO asks that the raw files are not passed on, so every file here is synthetic: invented numbers in the real layout.
"""

import httpx
import pytest
from synthetic import row, zipped

from who_europe_mcp import _wmd
from who_europe_mcp._http import HttpClient, SourceError
from who_europe_mcp.tools import _mortality

# Kazakhstan 2019 in the full format 00 with detailed ICD-10 codes (list 104).
KAZ_I219_M = {2: 1, 16: 10, 18: 20, 22: 5, 23: 3, 24: 2, 25: 1}
KAZ_I251_F = {20: 7, 22: 9, 26: 1}
KAZ_C349_M = {18: 30}
KAZ_R99_M = {20: 4}
KAZ_OTHER_F = {2: 6, 3: 2, 7: 1}
PART5 = [
    row("4182", 2019, "104", "I219", 1, "00", KAZ_I219_M),
    row("4182", 2019, "104", "I251", 2, "00", KAZ_I251_F),
    row("4182", 2019, "104", "C349", 1, "00", KAZ_C349_M),
    row("4182", 2019, "104", "R99", 1, "00", KAZ_R99_M),
    row("4182", 2019, "104", "J189", 2, "00", KAZ_OTHER_F, infant=("2", "1", "1", "2")),
    row(
        "4182",
        2019,
        "104",
        "AAA",
        1,
        "00",
        {2: 1, 16: 10, 18: 50, 20: 4, 22: 5, 23: 3, 24: 2, 25: 1},
        infant=("0", "1", "0", "0"),
    ),
    row("4182", 2019, "104", "AAA", 2, "00", {2: 6, 3: 2, 7: 1, 20: 7, 22: 9, 26: 1}, infant=("2", "1", "1", "2")),
    row("4182", 2019, "104", "AAA", 1, "00", {16: 99}, admin1="901"),  # sub-national row, must be ignored
    # Uzbekistan 2019 in format 01 (85+) with three-character codes (list 103); infant format 08 has no breakdown.
    row("4335", 2019, "103", "I21", 1, "01", {18: 3, 23: 4}, infant=("1", "", "", ""), im_frmat="08"),
    row("4335", 2019, "103", "AAA", 1, "01", {2: 1, 18: 3, 23: 4}, infant=("1", "", "", ""), im_frmat="08"),
    # Slovakia 2019 (invented) reports every external-cause death under Y34, and Bosnia and Herzegovina 2019 nearly all.
    row("4274", 2019, "103", "Y34", 1, "01", {18: 9}),
    row("4274", 2019, "103", "AAA", 1, "01", {18: 9}),
    row("4025", 2019, "103", "Y34", 1, "01", {18: 8}),
    row("4025", 2019, "103", "X70", 1, "01", {16: 1}),
    row("4025", 2019, "103", "AAA", 1, "01", {16: 1, 18: 8}),
    # Finland 2020 (list 103) codes COVID-19 as U07 without a fourth character.
    row("4070", 2020, "103", "U07", 1, "01", {22: 5}),
    row("4070", 2020, "103", "U07", 2, "01", {23: 3}),
    row("4070", 2020, "103", "I21", 1, "01", {18: 2}),
    row("4070", 2020, "103", "AAA", 1, "01", {18: 2, 22: 5}),
    row("4070", 2020, "103", "AAA", 2, "01", {23: 3}),
    # Serbia 2020 (invented) reports U07 at three characters for males only and U071 for females.
    row("4273", 2020, "103", "U07", 1, "01", {20: 3}),
    row("4273", 2020, "103", "U071", 2, "01", {21: 5}),
    row("4273", 2020, "103", "AAA", 1, "01", {20: 3}),
    row("4273", 2020, "103", "AAA", 2, "01", {21: 5}),
    # Bosnia and Herzegovina 2020 (list 103) mixes U07 at three characters with U071 at four.
    row("4025", 2020, "103", "U07", 1, "01", {20: 4}),
    row("4025", 2020, "103", "U071", 1, "01", {21: 6}),
    row("4025", 2020, "103", "AAA", 1, "01", {20: 4, 21: 6}),
]
# Kazakhstan 2005 in the condensed list 101.
PART2 = [
    row("4182", 2005, "101", "1000", 1, "02", {2: 3, 3: 2, 23: 5}),
    row("4182", 2005, "101", "1067", 1, "02", {23: 2}),
    # Portugal 2004 in its special list UE1, whose all-causes code is CH00, without a breakdown by age (format 09).
    row("4240", 2004, "UE1", "CH00", 1, "09", {}, total=70, im_frmat="09"),
    row("4240", 2004, "UE1", "CH00", 2, "09", {}, total=50, im_frmat="09"),
    row("4240", 2004, "UE1", "CH09", 1, "09", {}, total=30, im_frmat="09"),
    # A country-year whose all-causes row is missing from the file (Moldova 2005 here, invented).
    row("4260", 2005, "104", "I219", 1, "00", {18: 4}),
]
# Turkmenistan 2013 in list 101: the tumour group holds one death more than its two listed parts and its remainder,
# as when a death is coded to a category that no sub-item lists. Andorra 2013 has the two special codes.
PART4 = [
    row("4302", 2013, "101", "1000", 1, "02", {20: 30}),
    row("4302", 2013, "101", "1026", 1, "02", {2: 1, 20: 19}, infant=("0", "1", "0", "0")),
    row("4302", 2013, "101", "1027", 1, "02", {20: 5}),
    row("4302", 2013, "101", "1046", 1, "02", {2: 1, 20: 11}, infant=("0", "1", "0", "0")),
    row("4302", 2013, "101", "1047", 1, "02", {20: 2}),
    row("4008", 2013, "101", "1000", 2, "02", {21: 7}),
    row("4008", 2013, "101", "1902", 2, "02", {}),
    row("4008", 2013, "101", "1903", 2, "02", {21: 7}),
]
# The Netherlands 1996 in list 10M, which mixes three- and four-character codes that do not overlap.
PART1 = [
    # Turkmenistan 1999 in list 101 (invented): the tumour group holds 15 deaths that no listed part holds, part B and
    # the rest have no row, and the circulatory group has no row while all causes hold 10 deaths outside the groups.
    row("4302", 1999, "101", "1000", 1, "02", {20: 30}),
    row("4302", 1999, "101", "1026", 1, "02", {20: 20}),
    row("4302", 1999, "101", "1027", 1, "02", {20: 5}),
    row("4210", 1996, "10M", "I21", 1, "00", {20: 3}),
    row("4210", 1996, "10M", "I219", 1, "00", {21: 4}),
    row("4210", 1996, "10M", "R99", 2, "00", {22: 1}),
    row("4210", 1996, "10M", "AAA", 1, "00", {20: 3, 21: 4}),
    row("4210", 1996, "10M", "AAA", 2, "00", {22: 1}),
]
# Kyrgyzstan 1995 in the ICD-9 Basic Tabulation List, and Greece 2011, which still reported in ICD-9.
ICD9 = [
    # Uzbekistan 1995 in the ICD-9 list of former USSR countries, with a chapter code.
    row("4335", 1995, "09N", "B00", 1, "00", {22: 6}),
    row("4335", 1995, "09N", "CH07", 1, "00", {22: 4}),
    row("4184", 1995, "09B", "B00", 2, "00", {22: 8}),
    row("4184", 1995, "09B", "B27", 2, "00", {22: 3}),
    row("4140", 2011, "09B", "B00", 1, "01", {20: 6, 23: 5}),
    row("4140", 2011, "09B", "B27", 1, "01", {23: 2}),
]


@pytest.fixture
def wmd_files():
    served = {f"{name}.zip": zipped(name, []) for name, _first, _last in _wmd.ICD10_PARTS}
    served |= {
        "morticd10_part1.zip": zipped("Morticd10_part1", PART1),
        "morticd10_part4.zip": zipped("Morticd10_part4", PART4),
        "morticd10_part5.zip": zipped("Morticd10_part5", PART5),
        "morticd10_part2.zip": zipped("Morticd10_part2", PART2),
        "morticd09.zip": zipped("Morticd09", ICD9),
    }
    requests = []

    def handler(request):
        name = request.url.path.rsplit("/", 1)[-1]
        requests.append(name)
        if name not in served:
            return httpx.Response(404)
        return httpx.Response(200, content=served[name], headers={"last-modified": "Wed, 02 Sep 2026 04:38:49 GMT"})

    files = _wmd.MortalityFiles(http=HttpClient(transport=httpx.MockTransport(handler), backoff=0))
    _mortality.use_files(files)
    files.requests = requests
    yield files
    _mortality.use_files(None)


def test_age_layouts_cover_documented_columns():
    assert [(s, e) for _, s, e in _wmd.AGE_FORMATS["00"]][:6] == [(0, 0), (1, 1), (2, 2), (3, 3), (4, 4), (5, 9)]
    assert _wmd.AGE_FORMATS["00"][-1] == (25, 95, None)
    assert _wmd.AGE_FORMATS["01"][-1] == (23, 85, None)
    assert _wmd.AGE_FORMATS["07"][2] == (7, 5, 14)
    assert _wmd.AGE_FORMATS["09"] == []


def test_icd10_ranges():
    match = _wmd.icd10_matcher("I20-I25,C34")
    assert match("I219") and match("I25") and match("C349")
    assert not match("I26") and not match("C33") and not match("AAA")
    with pytest.raises(SourceError):
        _wmd.icd10_matcher("heart")


def test_icd10_ranges_respect_a_fourth_character():
    covid = _wmd.icd10_matcher("U07.1-U07.2")
    assert covid("U071") and covid("U072")
    assert not covid("U070") and not covid("U07")
    assert _wmd.partial_categories("U07.1-U07.2", {"U07", "I21", "U071"}) == ["U07"]
    one = _wmd.icd10_matcher("U07.1")
    assert one("U071") and not one("U07") and not one("U072")
    assert _wmd.partial_categories("U07.1", {"U07", "U071", "U08"}) == ["U07"]
    full = _wmd.icd10_matcher("I21.0-I21.9")
    assert full("I21") and full("I214")  # the ten fourth characters are the whole category
    assert _wmd.partial_categories("I21.0-I21.9", {"I21"}) == []
    acute = _wmd.icd10_matcher("I21.0-I21.4")
    assert acute("I210") and acute("I214") and not acute("I215") and not acute("I21")
    whole = _wmd.icd10_matcher("I20-I25")
    assert whole("I20") and whole("I209") and whole("I25")
    assert _wmd.partial_categories("I20-I25", {"I21", "I26"}) == []
    mixed = _wmd.icd10_matcher("I21-I22.1")
    assert mixed("I21") and mixed("I219") and mixed("I221") and not mixed("I222") and not mixed("I22")


async def test_deaths_by_age_for_a_cause_range(wmd_files, call_tool):
    data = (
        await call_tool("get_deaths_by_age", {"country": "kaz", "year": 2019, "cause": "I20-I25"})
    ).structured_content
    assert data["country"] == {"iso3": "KAZ", "wmd_code": "4182", "name": "Kazakhstan"}
    assert data["cause"]["icd_list"] == "104"
    assert {c["code"] for c in data["cause"]["top_codes"]} == {"I219", "I251"}
    expected_total = sum(KAZ_I219_M.values()) + sum(KAZ_I251_F.values())
    assert data["total"] == expected_total
    assert data["unspecified_age"] == 1
    ages = {g["age_group"]: g["deaths"] for g in data["age_groups"]}
    assert ages["0"] == 1 and ages["50-54"] == 10 and ages["95+"] == 1 and ages["80-84"] == 5 + 9
    assert sum(ages.values()) + data["unspecified_age"] == data["total"]
    assert data["all_causes_total"] == 102
    assert data["ill_defined_share"] == round(4 / 102, 4)
    source = data["source"]
    assert source["dataset"] == "WHO Mortality Database (raw data files)"
    assert "morticd10_part5.zip" in source["citation"]
    assert "commercial" in source["terms"]
    assert any("under-registration" in c for c in source["caveats"])


async def test_sex_filter_and_subnational_rows_ignored(wmd_files, call_tool):
    male = (await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2019, "sex": "MALE"})).structured_content
    assert male["total"] == 76  # the sub-national row with 99 deaths is not counted
    assert male["infant"] is not None and male["infant"]["consistent"] is True


async def test_infant_split_and_format_01(wmd_files, call_tool):
    kaz = (await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2019})).structured_content
    assert kaz["infant"] == {"neonatal": 5, "postneonatal": 2, "age_0_deaths": 7, "consistent": True}
    uzb = (await call_tool("get_deaths_by_age", {"country": "UZB", "year": 2019, "cause": "I21"})).structured_content
    assert uzb["age_groups"][-1] == {"age_group": "85+", "age_start": 85, "age_end": None, "deaths": 4}
    assert uzb["infant"] is None  # infant format 08 has no neonatal breakdown
    assert uzb["cause"]["icd_list"] == "103"


@pytest.fixture
def fake_ghe(monkeypatch):
    """Replace the WHO GHE loader with invented values, so that no test downloads WHO's PDF."""
    from who_europe_mcp import _yll

    values = dict(zip(_yll.GHE_LABELS, [90.0, 89.5, 88.0] + [85.0 - 5 * i for i in range(16)] + [4.0], strict=True))

    async def fake_loader(http=None):
        return _yll.LifeTable(name="who_ghe", citation="invented", obtained_from="test", group_values=values)

    monkeypatch.setattr(_yll, "load_who_ghe", fake_loader)
    return values


# Invented names in the documented layout; the real tables are read from WHO's documentation at run time.
FAKE_LIST1 = {
    "1000": {"name": "Everything", "icd10": ""},
    "1026": {"name": "Tumour group", "icd10": "C00-D48"},
    "1027": {"name": "Tumour part A", "icd10": "C00-C14"},
    "1046": {"name": "Tumour part B", "icd10": "C15-C34, C40-C97"},
    "1047": {"name": "Tumour rest", "icd10": "D00-D48"},
    "1902": {"name": "Special code A", "icd10": "U070"},
    "1903": {"name": "Special code B", "icd10": "U071 - U072"},
    "1064": {"name": "Circulatory group", "icd10": "I00-I99"},
    "1067": {"name": "Heart group A", "icd10": "I20-I25"},
    "1068": {"name": "Heart group B", "icd10": "I26-I51"},
    "1071": {"name": "Circulatory rest", "icd10": "I00-I19, I52-I99"},
}


@pytest.fixture
def fake_docs(monkeypatch):
    from who_europe_mcp import _wmd_docs

    async def fake_load(http=None):
        return {
            "101": FAKE_LIST1,
            "09B": {"B27": {"name": "Invented BTL group", "icd9": "390-398"}},
            "source": {"url": "https://example.test/docs.zip"},
        }

    monkeypatch.setattr(_wmd_docs, "load", fake_load)


async def test_condensed_list_answers_ranges_it_can_build(wmd_files, fake_docs, call_tool):
    data = (
        await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2005, "cause": "I20-I25"})
    ).structured_content
    assert data["total"] == 2 and "1067 (Heart group A)" in data["cause"]["matched"]
    refused = await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2005, "cause": "I21"})
    assert refused.is_error and "ask for 101:1067" in refused.content[0].text
    by_code = (
        await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2005, "cause": "101:1067"})
    ).structured_content
    assert by_code["total"] == 2 and by_code["age_groups"][-1]["age_group"] == "85+"
    everything = (await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2005})).structured_content
    assert everything["total"] == 10
    assert {"age_group": "1-4", "age_start": 1, "age_end": 4, "deaths": 2} in everything["age_groups"]


async def test_condensed_list_codes_get_names(wmd_files, fake_docs, call_tool):
    data = (await call_tool("list_mortality_causes", {"country": "KAZ", "year": 2005})).structured_content
    by_code = {c["code"]: c for c in data["causes"]}
    assert by_code["1067"]["name"] == "Heart group A" and by_code["1067"]["icd_codes"] == "I20-I25"
    assert "example.test" in data["note"]


async def test_icd9_years_come_from_the_icd9_file(wmd_files, call_tool):
    data = (
        await call_tool("get_deaths_by_age", {"country": "KGZ", "year": 1995, "cause": "09B:B27"})
    ).structured_content
    assert data["total"] == 3 and data["cause"]["icd_list"] == "09B"
    assert "morticd09.zip" in data["source"]["citation"]
    assert wmd_files.requests == ["morticd10_part1.zip", "morticd09.zip"]


async def test_missing_year_lists_the_years_of_every_file(wmd_files, call_tool):
    """The message used to name only the files it had tried, so a country could appear to have no years at all."""
    result = await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2018})
    assert result.is_error
    text = result.content[0].text
    assert "no deaths for Kazakhstan (KAZ) in 2018" in text
    assert "They hold Kazakhstan for 2005, 2019." in text
    assert set(wmd_files.requests) == {f"{name}.zip" for name in _wmd.ALL_FILES}
    nothing = await call_tool("get_deaths_by_age", {"country": "TJK", "year": 2019})
    assert nothing.is_error and "They hold no year for Tajikistan." in nothing.content[0].text


async def test_unknown_inputs_are_explained(wmd_files, call_tool):
    assert (await call_tool("get_deaths_by_age", {"country": "XYZ", "year": 2019})).is_error
    bad_sex = await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2019, "sex": "BOTH"})
    assert bad_sex.is_error and "MALE, FEMALE or ALL" in bad_sex.content[0].text


async def test_files_are_downloaded_once_and_extracts_cached(wmd_files, call_tool, monkeypatch):
    """The download count alone also passed when every call parsed the raw file again."""
    parsed = []
    parse = _wmd.MortalityFiles._parse

    def counting(path, code):
        parsed.append(code)
        return parse(path, code)

    monkeypatch.setattr(_wmd.MortalityFiles, "_parse", staticmethod(counting))
    await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2019})
    await call_tool("get_deaths_by_age", {"country": "UZB", "year": 2019})
    await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2019, "cause": "I20-I25"})
    assert wmd_files.requests.count("morticd10_part5.zip") == 1
    assert parsed == ["4182", "4335"]  # one parse per country and file; the third call reads the extract


async def test_list_mortality_causes(wmd_files, call_tool):
    data = (
        await call_tool("list_mortality_causes", {"country": "KAZ", "year": 2019, "prefix": "I"})
    ).structured_content
    assert data["icd_list"] == "104" and data["all_causes_code"] == "AAA"
    assert [c["code"] for c in data["causes"]] == ["I219", "I251"]


async def test_yll_from_registered_deaths(wmd_files, call_tool, fake_ghe):
    values = fake_ghe
    data = (
        await call_tool("compute_years_of_life_lost", {"country": "KAZ", "year": 2019, "cause": "I20-I25"})
    ).structured_content
    assert data["query"]["cause"]["icd_list"] == "104"
    # 58 deaths of known age plus 1 of unspecified age spread pro rata, so 59 deaths are valued.
    assert data["deaths_used"] == pytest.approx(59)
    by_age = {r["age_group"]: r for r in data["by_age"]}
    factor = 59 / 58
    assert by_age["50-54"]["yll"] == pytest.approx(10 * factor * values["50-54"], abs=1e-3)
    assert by_age["95+"]["loss_per_death"] == 4.0
    assert data["deaths_source"]["dataset"] == "WHO Mortality Database (raw data files)"
    source = data["source"]
    assert source["dataset"] == (
        "Years of life lost from WHO Mortality Database (raw data files) with the who_ghe life table"
    )
    assert source["files"] == data["deaths_source"]["files"] and source["files"]
    assert source["request_url"] == data["deaths_source"]["request_url"]
    assert source["retrieved_at"] == data["deaths_source"]["retrieved_at"]
    assert source["terms"] == data["deaths_source"]["terms"]
    assert source["citation"].startswith(data["deaths_source"]["citation"])
    assert source["citation"].endswith("Life table: invented")
    # Kazakhstan's under-registration caveat travels with the deaths into the YLL answer.
    assert any("under-registration" in c for c in source["caveats"])
    assert "WHO does not publish these years of life lost" in source["caveats"][-1]


async def test_a_cause_without_deaths_returns_zero(wmd_files, call_tool):
    result = await call_tool("get_deaths_by_age", {"country": "KGZ", "year": 1995, "cause": "09B:B55"})
    assert not result.is_error, result.content[0].text
    data = result.structured_content
    assert data["total"] == 0 and data["age_groups"] == []
    assert any("No rows matched" in n for n in data["notes"])


async def test_ill_defined_share_for_icd9_lists(wmd_files, call_tool):
    data = (await call_tool("get_deaths_by_age", {"country": "KGZ", "year": 1995, "cause": "all"})).structured_content
    assert data["ill_defined_share"] == 0.0


async def test_a_four_character_cause_is_refused_where_the_country_reports_three(wmd_files, call_tool, fake_ghe):
    """Finland 2020 holds COVID-19 as bare U07, so U07.1-U07.2 used to return 0 deaths with "No rows matched"."""
    for cause in ("U07.1-U07.2", "U07.1"):
        refused = await call_tool("get_deaths_by_age", {"country": "FIN", "year": 2020, "cause": cause})
        assert refused.is_error, cause
        text = refused.content[0].text
        assert "Finland in 2020 reports U07 only at three characters (8 deaths)" in text
        assert f"{cause} cannot be counted exactly" in text and "Ask for U07 to get the whole category" in text
    whole = (await call_tool("get_deaths_by_age", {"country": "FIN", "year": 2020, "cause": "U07"})).structured_content
    assert whole["total"] == 8 and whole["cause"]["matched"] == "ICD-10 U07 in list 103"
    # A range that covers the whole category counts the three-character rows.
    wide = (
        await call_tool("get_deaths_by_age", {"country": "FIN", "year": 2020, "cause": "U00-U49"})
    ).structured_content
    assert wide["total"] == 8
    # The calculator gives the same refusal, where it used to say that the country reports no age breakdown.
    yll = await call_tool("compute_years_of_life_lost", {"country": "FIN", "year": 2020, "cause": "U07.1-U07.2"})
    assert yll.is_error and "Ask for U07 to get the whole category" in yll.content[0].text
    assert "no age breakdown" not in yll.content[0].text


async def test_a_category_reported_at_both_lengths_is_refused_with_both_counts(wmd_files, call_tool):
    refused = await call_tool("get_deaths_by_age", {"country": "BIH", "year": 2020, "cause": "U07.1-U07.2"})
    assert refused.is_error
    assert "U07 at three characters for 4 deaths and at four characters for 6 deaths" in refused.content[0].text
    whole = (await call_tool("get_deaths_by_age", {"country": "BIH", "year": 2020, "cause": "U07"})).structured_content
    assert whole["total"] == 10
    assert {c["code"]: c["deaths"] for c in whole["cause"]["top_codes"]} == {"U071": 6, "U07": 4}


async def test_all_causes_for_portugal_2004_come_from_code_ch00(wmd_files, call_tool):
    """List UE1 was mapped to code 1000, which it does not have, so all causes returned 0 deaths."""
    data = (await call_tool("get_deaths_by_age", {"country": "PRT", "year": 2004})).structured_content
    assert data["total"] == 120 and data["all_causes_total"] == 120
    assert data["cause"]["matched"] == "all causes (code CH00 of list UE1)"
    assert data["age_groups"] == [] and data["age_format"]["description"] == "no breakdown by age"
    male = (await call_tool("get_deaths_by_age", {"country": "PRT", "year": 2004, "sex": "MALE"})).structured_content
    assert male["total"] == 70
    chapter = (
        await call_tool("get_deaths_by_age", {"country": "PRT", "year": 2004, "cause": "UE1:CH09"})
    ).structured_content
    assert chapter["total"] == 30 and chapter["share_of_all_deaths"] == 0.25
    causes = (await call_tool("list_mortality_causes", {"country": "PRT", "year": 2004})).structured_content
    assert causes["all_causes_code"] == "CH00"


async def test_a_missing_all_causes_row_is_an_error_and_never_zero(wmd_files, call_tool):
    refused = await call_tool("get_deaths_by_age", {"country": "MDA", "year": 2005})
    assert refused.is_error
    text = refused.content[0].text
    assert "Republic of Moldova in 2005 has no all-causes row" in text and "code AAA of list 104" in text
    assert "list_mortality_causes" in text
    one = (await call_tool("get_deaths_by_age", {"country": "MDA", "year": 2005, "cause": "I21"})).structured_content
    assert one["total"] == 4 and one["all_causes_total"] is None and one["share_of_all_deaths"] is None
    assert any("no all-causes row" in note for note in one["notes"])


async def test_a_late_icd9_year_is_found_in_the_icd9_file(wmd_files, call_tool):
    """Greece 2011 to 2013 are in the ICD-9 file, which used to be tried only for years up to 2010."""
    data = (await call_tool("get_deaths_by_age", {"country": "GRC", "year": 2011})).structured_content
    assert data["total"] == 11 and data["cause"]["icd_list"] == "09B"
    assert "morticd09.zip" in data["source"]["citation"]
    assert wmd_files.requests == ["morticd10_part3.zip", "morticd09.zip"]


async def test_list_10m_is_read_as_a_detailed_list(wmd_files, call_tool):
    """The Netherlands 1996 to 1999 and Sweden 1997 to 1998 use list 10M, which had no all-causes code here."""
    everything = (await call_tool("get_deaths_by_age", {"country": "NLD", "year": 1996})).structured_content
    assert everything["total"] == 8 and everything["cause"]["matched"] == "all causes (code AAA of list 10M)"
    assert everything["ill_defined_share"] == 0.125
    heart = (
        await call_tool("get_deaths_by_age", {"country": "NLD", "year": 1996, "cause": "I20-I25"})
    ).structured_content
    assert heart["total"] == 7 and heart["cause"]["icd_list"] == "10M"
    assert {c["code"]: c["deaths"] for c in heart["cause"]["top_codes"]} == {"I219": 4, "I21": 3}
    causes = (await call_tool("list_mortality_causes", {"country": "NLD", "year": 1996})).structured_content
    assert causes["icd_list"] == "10M" and causes["all_causes_code"] == "AAA"


async def test_external_causes_lumped_under_y34_carry_whos_caveat(wmd_files, call_tool, fake_ghe):
    """Slovakia 2007 returned 0 suicides and Bosnia and Herzegovina 2019 returned 7 with no word about Y34."""
    from who_europe_mcp._source import EXTERNAL_CAUSES_SENTENCE

    refused = await call_tool("get_deaths_by_age", {"country": "SVK", "year": 2019, "cause": "X60-X84"})
    assert refused.is_error
    text = refused.content[0].text
    assert "The files hold no deaths under X60-X84 for Slovakia in 2019." in text
    assert EXTERNAL_CAUSES_SENTENCE in text
    assert "has 9 of its 9 deaths from external causes" in text and "under Y34" in text
    assert "Ask for V01-Y89" in text

    args = {"country": "BIH", "year": 2019, "cause": "X60-X84"}
    data = (await call_tool("get_deaths_by_age", args)).structured_content
    assert data["total"] == 1
    caveat = data["source"]["caveats"][-1]
    assert EXTERNAL_CAUSES_SENTENCE in caveat and "Bosnia and Herzegovina in 2019 has 8 of its 9 deaths" in caveat
    assert any("Y34 or Y349" in note for note in data["notes"])

    yll = (await call_tool("compute_years_of_life_lost", args)).structured_content
    assert any(EXTERNAL_CAUSES_SENTENCE in c for c in yll["source"]["caveats"])
    refused_yll = await call_tool("compute_years_of_life_lost", {"country": "SVK", "year": 2019, "cause": "X60-X84"})
    assert refused_yll.is_error and EXTERNAL_CAUSES_SENTENCE in refused_yll.content[0].text

    # All external causes together are complete, and so are other chapters and countries without the lump.
    everything = (
        await call_tool("get_deaths_by_age", {"country": "SVK", "year": 2019, "cause": "V01-Y89"})
    ).structured_content
    assert everything["total"] == 9 and not any("Y34" in c for c in everything["source"]["caveats"])
    kaz = await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2019, "cause": "X60-X84"})
    assert not kaz.is_error and kaz.structured_content["total"] == 0
    assert not any("Y34" in c for c in kaz.structured_content["source"]["caveats"])
    listed = (await call_tool("list_mortality_causes", {"country": "BIH", "year": 2019})).structured_content
    assert any(EXTERNAL_CAUSES_SENTENCE in c for c in listed["source"]["caveats"])


async def test_list_101_keeps_the_fourth_character_of_its_special_codes(wmd_files, fake_docs, call_tool):
    """Andorra 2020 answered U07.0 with its 81 COVID-19 deaths, matched to both special codes."""
    vaping = (
        await call_tool("get_deaths_by_age", {"country": "AND", "year": 2013, "cause": "U07.0"})
    ).structured_content
    assert vaping["total"] == 0
    assert vaping["cause"]["matched"] == "ICD-10 U07.0 as list 101 codes 1902 (Special code A)"
    covid = (
        await call_tool("get_deaths_by_age", {"country": "AND", "year": 2013, "cause": "U07.1-U07.2"})
    ).structured_content
    assert covid["total"] == 7 and covid["cause"]["top_codes"] == [{"code": "1903", "deaths": 7}]
    refused = await call_tool("get_deaths_by_age", {"country": "AND", "year": 2013, "cause": "U07.1"})
    assert refused.is_error and "ask for 101:1903" in refused.content[0].text


async def test_list_101_range_from_a_parent_minus_its_remainder(wmd_files, fake_docs, call_tool):
    """Turkmenistan 2013 gave 2,471 for C00-C97 from the sub-items, one death short of Neoplasms minus the remainder."""
    data = (
        await call_tool("get_deaths_by_age", {"country": "TKM", "year": 2013, "cause": "C00-C97"})
    ).structured_content
    assert data["total"] == 18  # 20 in the group minus 2 in its remainder; the listed parts add up to 17 only
    assert data["cause"]["matched"] == (
        "ICD-10 C00-C97 as list 101 code 1026 (Tumour group) minus 1047 (Tumour rest); this difference also covers "
        "C98-C99, for which List 1 has no entry of its own"
    )
    assert data["cause"]["top_codes"] == [
        {"code": "1026", "deaths": 20},
        {"code": "1047", "deaths": 2, "subtracted": True},
    ]
    ages = {g["age_group"]: g["deaths"] for g in data["age_groups"]}
    assert ages["0"] == 1 and ages["70-74"] == 17 and sum(ages.values()) == 18
    assert data["infant"] == {"neonatal": 1, "postneonatal": 0, "age_0_deaths": 1, "consistent": True}
    whole = (
        await call_tool("get_deaths_by_age", {"country": "TKM", "year": 2013, "cause": "C00-D48"})
    ).structured_content
    assert whole["total"] == 20 and whole["cause"]["top_codes"] == [{"code": "1026", "deaths": 20}]


async def test_under_registration_caveat_follows_the_regions_of_whos_note(wmd_files, call_tool):
    """list_mortality_causes carried no such caveat, and only Central Asia had it in the other tools."""
    kaz = (await call_tool("list_mortality_causes", {"country": "KAZ", "year": 2019})).structured_content
    assert any("under-registration" in c for c in kaz["source"]["caveats"])
    bih = (await call_tool("get_deaths_by_age", {"country": "BIH", "year": 2020})).structured_content
    assert any("some countries in the Balkans region" in c for c in bih["source"]["caveats"])
    fin = (await call_tool("get_deaths_by_age", {"country": "FIN", "year": 2020})).structured_content
    assert not any("under-registration" in c for c in fin["source"]["caveats"])
    fin_list = (await call_tool("list_mortality_causes", {"country": "FIN", "year": 2020})).structured_content
    assert not any("under-registration" in c for c in fin_list["source"]["caveats"])


async def test_retrieved_at_is_the_time_the_file_was_downloaded(wmd_files, call_tool, fake_ghe, isolated_cache):
    """A raw file is reused for 30 days, and the answers used to give the time of the call as the access date."""
    import json
    import time

    from who_europe_mcp._source import accessed_date, iso_time

    await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2019})
    meta_path = isolated_cache / "who-mortality-database" / "morticd10_part5.json"
    meta = json.loads(meta_path.read_text())
    meta["downloaded_epoch"] = time.time() - 10 * 24 * 3600
    meta["downloaded_at"] = downloaded = iso_time(meta["downloaded_epoch"])
    meta_path.write_text(json.dumps(meta))

    for tool, args in (
        ("get_deaths_by_age", {"country": "KAZ", "year": 2019}),
        ("list_mortality_causes", {"country": "KAZ", "year": 2019}),
        ("compute_years_of_life_lost", {"country": "KAZ", "year": 2019}),
    ):
        source = (await call_tool(tool, args)).structured_content["source"]
        assert source["retrieved_at"] == downloaded, tool
        assert source["files"][0]["downloaded_at"] == downloaded, tool
        assert f"Accessed {accessed_date(downloaded)}." in source["citation"], tool
    assert wmd_files.requests.count("morticd10_part5.zip") == 1


async def test_yll_tells_no_deaths_from_no_age_breakdown(wmd_files, call_tool):
    """A cause with zero deaths was reported as a country that gives no age breakdown."""
    nothing = await call_tool("compute_years_of_life_lost", {"country": "KGZ", "year": 1995, "cause": "09B:B55"})
    assert nothing.is_error
    text = nothing.content[0].text
    assert "hold no deaths for Kyrgyzstan in 1995 under the cause '09B:B55'" in text
    assert "list_mortality_causes" in text and "breakdown" not in text
    # Portugal 2004 has deaths in age format 09, which has no columns by age.
    no_ages = await call_tool("compute_years_of_life_lost", {"country": "PRT", "year": 2004})
    assert no_ages.is_error
    text = no_ages.content[0].text
    assert "Portugal in 2004 reports its 120 deaths for this cause without a breakdown by age (age format 09" in text


async def test_an_empty_cause_is_refused(wmd_files, call_tool, fake_ghe):
    """cause="" returned a total of 0 deaths."""
    for cause in ("", "  ", ","):
        result = await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2019, "cause": cause})
        assert result.is_error, repr(cause)
        assert "The cause is empty. Use 'all' for all causes" in result.content[0].text
    yll = await call_tool("compute_years_of_life_lost", {"country": "KAZ", "year": 2019, "cause": ""})
    assert yll.is_error and "The cause is empty" in yll.content[0].text
    icd9 = await call_tool("get_deaths_by_age", {"country": "KGZ", "year": 1995, "cause": ""})
    assert icd9.is_error and "The cause is empty" in icd9.content[0].text


async def test_a_range_that_holds_y34_is_refused_where_y34_holds_the_external_causes(wmd_files, call_tool):
    """Y10-Y34 for Slovakia 2019 returned all 9 external-cause deaths, labelled as events of undetermined intent."""
    from who_europe_mcp._source import EXTERNAL_CAUSES_SENTENCE

    for cause in ("Y10-Y34", "X85-Y35", "I20-I25,Y34", "Y34,X60"):
        refused = await call_tool("get_deaths_by_age", {"country": "SVK", "year": 2019, "cause": cause})
        assert refused.is_error, cause
        text = refused.content[0].text
        assert "includes Y34" in text and EXTERNAL_CAUSES_SENTENCE in text and "Ask for V01-Y89" in text, cause
        assert "Ask for Y34 alone" in text, cause
    # Y34 asked for alone is a count of deaths coded Y34, answered with WHO's caveat as in 0.1.4.
    for cause in ("Y34", "103:Y34", "Y34.0-Y34.9"):
        exact = await call_tool("get_deaths_by_age", {"country": "SVK", "year": 2019, "cause": cause})
        assert not exact.is_error, exact.content[0].text
        data = exact.structured_content
        assert data["total"] == 9 and any(EXTERNAL_CAUSES_SENTENCE in c for c in data["source"]["caveats"]), cause
        assert any("count of deaths coded Y34 stands for external causes of every kind" in n for n in data["notes"])
    # All external causes, in one range or in two that join, are answered without the caveat.
    for cause in ("V01-Y89", "V01-X59,X60-Y89"):
        whole = (
            await call_tool("get_deaths_by_age", {"country": "SVK", "year": 2019, "cause": cause})
        ).structured_content
        assert whole["total"] == 9 and not any("Y34" in c for c in whole["source"]["caveats"]), cause
    # Where Y34 holds no deaths of the requested sex, there is nothing to refuse.
    female = await call_tool("get_deaths_by_age", {"country": "SVK", "year": 2019, "cause": "Y34", "sex": "FEMALE"})
    assert not female.is_error and female.structured_content["total"] == 0
    # Without the lump, Y34 is an ordinary code.
    kaz = await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2019, "cause": "Y10-Y34"})
    assert not kaz.is_error


async def test_the_three_character_refusal_counts_the_requested_sex(wmd_files, call_tool):
    """United Kingdom 2023, I21.9, females was refused because males reported I21 at three characters."""
    female = await call_tool("get_deaths_by_age", {"country": "SRB", "year": 2020, "cause": "U07.1", "sex": "FEMALE"})
    assert not female.is_error, female.content[0].text
    assert female.structured_content["total"] == 5
    male = await call_tool("get_deaths_by_age", {"country": "SRB", "year": 2020, "cause": "U07.1", "sex": "MALE"})
    assert male.is_error
    assert "Serbia in 2020 reports U07 only at three characters (3 deaths), for males" in male.content[0].text
    both = await call_tool("get_deaths_by_age", {"country": "SRB", "year": 2020, "cause": "U07.1"})
    assert both.is_error
    assert "U07 at three characters for 3 deaths and at four characters for 5 deaths, all sexes together" in (
        both.content[0].text
    )


async def test_a_code_written_with_a_detailed_list_is_read_like_the_plain_code(wmd_files, call_tool):
    """103:U071 returned 0 for Finland 2020 where U07.1 is refused, and 104:I21 returned 0 for Kazakhstan 2019."""
    refused = await call_tool("get_deaths_by_age", {"country": "FIN", "year": 2020, "cause": "103:U071"})
    assert refused.is_error and "Ask for U07 to get the whole category" in refused.content[0].text
    heart = (
        await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2019, "cause": "104:I21"})
    ).structured_content
    assert heart["total"] == sum(KAZ_I219_M.values()) and heart["cause"]["matched"] == "ICD-10 I21 in list 104"
    everything = (
        await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2019, "cause": "104:AAA"})
    ).structured_content
    assert everything["total"] == 102
    other = await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2019, "cause": "103:I21"})
    assert other.is_error and "Ask for I21 without the list prefix" in other.content[0].text


async def test_the_all_causes_code_of_another_detailed_list_gets_a_hint_that_works(wmd_files, call_tool):
    """103:AAA for a year in list 104 got the hint to ask for AAA without the prefix, which cannot be read."""
    refused = await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2019, "cause": "103:AAA"})
    text = refused.content[0].text
    assert refused.is_error and "Ask for 'all' or 104:AAA." in text and "without the list prefix" not in text
    for cause in ("all", "104:AAA"):
        followed = (
            await call_tool("get_deaths_by_age", {"country": "KAZ", "year": 2019, "cause": cause})
        ).structured_content
        assert followed["total"] == 102, cause


async def test_a_bare_code_of_a_condensed_or_icd9_list_gets_the_hint(wmd_files, fake_docs, call_tool):
    """CH07 for an ICD-9 year in list 09N got "Cannot read the cause", without the hint to write 09N:CH07."""
    chapter = await call_tool("get_deaths_by_age", {"country": "UZB", "year": 1995, "cause": "CH07"})
    assert chapter.is_error and "Write it with the list, as 09N:CH07" in chapter.content[0].text
    unknown = await call_tool("get_deaths_by_age", {"country": "UZB", "year": 1995, "cause": "CH99"})
    assert unknown.is_error and "written as 09N:<code>" in unknown.content[0].text
    assert (
        await call_tool("get_deaths_by_age", {"country": "UZB", "year": 1995, "cause": "09N:CH07"})
    ).structured_content["total"] == 4


async def test_a_list_101_code_without_a_row_is_refused_under_a_parent_with_unallocated_deaths(
    wmd_files, fake_docs, call_tool
):
    """Turkmenistan 1999 returned 0 for C50 and ten other codes, while Neoplasms held 704 deaths outside its parts."""
    for cause, parent, gap in (("C15-C97", "1026 (Tumour group)", 15), ("101:1046", "1026 (Tumour group)", 15)):
        refused = await call_tool("get_deaths_by_age", {"country": "TKM", "year": 1999, "cause": cause})
        assert refused.is_error, cause
        text = refused.content[0].text
        assert "Turkmenistan in 1999 has no row for list 101 code 1046 (Tumour part B" in text, cause
        assert f"the row of {parent} holds {gap} deaths (all sexes together) that none of its" in text, cause
        assert f"between 0 and {gap}" in text and "Ask for 101:1026" in text, cause
    # A chapter without a row is checked against the all-causes row.
    chapter = await call_tool("get_deaths_by_age", {"country": "TKM", "year": 1999, "cause": "I00-I99"})
    assert chapter.is_error and "1000 (all causes) holds 10 deaths" in chapter.content[0].text
    # A code whose own row exists is answered.
    part_a = (
        await call_tool("get_deaths_by_age", {"country": "TKM", "year": 1999, "cause": "C00-C14"})
    ).structured_content
    assert part_a["total"] == 5
    # Where the parent row equals the sum of its parts, a missing row is counted as zero as before.
    zero = (
        await call_tool("get_deaths_by_age", {"country": "AND", "year": 2013, "cause": "101:1027"})
    ).structured_content
    assert zero["total"] == 0


async def test_a_bare_icd10_code_that_is_also_a_list_code_is_never_sent_to_the_list(wmd_files, fake_docs, call_tool):
    """B00 (herpes in ICD-10) for Kyrgyzstan 1995 got the hint to ask for 09N:B00, which is all causes there."""
    for country, cause, icd_list in (("KGZ", "B27", "09B"), ("KGZ", "b00", "09B"), ("UZB", "B00", "09N")):
        refused = await call_tool("get_deaths_by_age", {"country": country, "year": 1995, "cause": cause})
        assert refused.is_error, cause
        text = refused.content[0].text
        code = cause.upper()
        assert f"condensed list {icd_list}, which has no detailed ICD-10 codes" in text, cause
        assert "Write it with the list" not in text, cause
        assert f"{code} was read as an ICD-10 code" in text, cause
        assert f"also code {code} of list {icd_list}" in text and f"a different cause from ICD-10 {code}" in text
        assert f"Ask for {icd_list}:{code} only if that list item is the cause you mean" in text, cause
    named = await call_tool("get_deaths_by_age", {"country": "KGZ", "year": 1995, "cause": "B27"})
    assert "('Invented BTL group' in WHO's documentation, ICD-9 390-398)" in named.content[0].text
    unnamed = await call_tool("get_deaths_by_age", {"country": "KGZ", "year": 1995, "cause": "B00"})
    assert "list_mortality_causes names it" in unnamed.content[0].text


async def test_the_collision_refusal_stands_when_the_documentation_cannot_be_read(wmd_files, monkeypatch, call_tool):
    from who_europe_mcp import _wmd_docs

    async def unreachable(http=None):
        raise SourceError("The documentation could not be downloaded.")

    monkeypatch.setattr(_wmd_docs, "load", unreachable)
    refused = await call_tool("get_deaths_by_age", {"country": "UZB", "year": 1995, "cause": "B00"})
    assert refused.is_error and "also code B00 of list 09N, a different cause" in refused.content[0].text
