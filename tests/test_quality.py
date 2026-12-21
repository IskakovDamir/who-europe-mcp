"""Tests for get_data_quality. Every raw file here is synthetic: invented numbers in the layout of WHO's files."""

import json
from importlib import resources

import httpx
import pytest
from synthetic import row, zipped

from who_europe_mcp import _quality, _wmd
from who_europe_mcp._http import HttpClient

# Estonia (invented): list 101 in 2012, the three-character list 103 in 2013 and the detailed list 104 in 2014.
PART3 = [
    row("4055", 2012, "101", "1000", 1, "02", {20: 1000}),
    row("4055", 2012, "101", "1094", 1, "02", {20: 200}),
    # Latvia (invented): 2009 and 2014 in list 104, with no year between, so the G chapter drifts over five years.
    row("4186", 2009, "104", "AAA", 1, "00", {20: 1000}),
    row("4186", 2009, "104", "G934", 1, "00", {20: 10}),
    row("4186", 2009, "104", "I219", 1, "00", {20: 990}),
]
PART4 = [
    row("4055", 2013, "103", "AAA", 1, "01", {20: 1000}),
    row("4055", 2013, "103", "R99", 1, "01", {20: 30}),
    row("4055", 2013, "103", "R54", 1, "01", {20: 20}),
    row("4055", 2013, "103", "G93", 1, "01", {20: 15}),
    row("4055", 2013, "103", "I50", 1, "01", {20: 40}),
    row("4055", 2013, "103", "I21", 1, "01", {20: 895}),
    row("4055", 2014, "104", "AAA", 1, "00", {20: 1000}),
    row("4055", 2014, "104", "R99", 1, "00", {20: 10}),
    row("4055", 2014, "104", "R960", 1, "00", {20: 5}),
    row("4055", 2014, "104", "G934", 1, "00", {20: 100}),
    row("4055", 2014, "104", "G930", 1, "00", {20: 5}),
    row("4055", 2014, "104", "I500", 1, "00", {20: 40}),
    row("4055", 2014, "104", "X599", 1, "00", {20: 5}),
    row("4055", 2014, "104", "I219", 1, "00", {20: 835}),
    row("4186", 2014, "104", "AAA", 1, "00", {20: 1000}),
    row("4186", 2014, "104", "G934", 1, "00", {20: 100}),
    row("4186", 2014, "104", "I219", 1, "00", {20: 900}),
]
# Estonia 1999 and 2000 in the detailed list 10M, which the amendment of 2026-12-21 to METHOD.md admits.
PART1 = [
    row("4055", 1999, "10M", "AAA", 1, "00", {20: 1000}),
    row("4055", 1999, "10M", "G934", 1, "00", {20: 10}),
    row("4055", 1999, "10M", "I219", 1, "00", {20: 990}),
    row("4055", 2000, "10M", "AAA", 1, "00", {20: 1000}),
    row("4055", 2000, "10M", "G934", 1, "00", {20: 100}),
    row("4055", 2000, "10M", "I219", 1, "00", {20: 900}),
]
# Estonia 1995 in the ICD-9 Basic Tabulation List.
ICD9 = [
    row("4055", 1995, "09B", "B00", 1, "00", {20: 100}),
    row("4055", 1995, "09B", "B46", 1, "00", {20: 7}),
]
FAKE_LIST1 = {
    "1000": {"name": "Everything", "icd10": ""},
    "1094": {"name": "Ill-defined group", "icd10": "R00-R99"},
}


@pytest.fixture
def quality_files(monkeypatch):
    from who_europe_mcp import _wmd_docs
    from who_europe_mcp.tools import _mortality

    served = {f"{name}.zip": zipped(name, []) for name in _wmd.ALL_FILES}
    served |= {
        "morticd10_part1.zip": zipped("Morticd10_part1", PART1),
        "morticd10_part3.zip": zipped("Morticd10_part3", PART3),
        "morticd10_part4.zip": zipped("Morticd10_part4", PART4),
        "morticd09.zip": zipped("Morticd09", ICD9),
    }

    def handler(request):
        name = request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, content=served[name], headers={"last-modified": "Wed, 02 Sep 2026 04:38:49 GMT"})

    async def fake_load(http=None):
        return {"101": FAKE_LIST1, "source": {"url": "https://example.test/docs.zip"}}

    monkeypatch.setattr(_wmd_docs, "load", fake_load)
    _mortality.use_files(_wmd.MortalityFiles(http=HttpClient(transport=httpx.MockTransport(handler), backoff=0)))
    yield
    _mortality.use_files(None)


async def test_data_quality_by_year(quality_files, call_tool):
    result = await call_tool("get_data_quality", {"country": "EST", "years": "2012-2014"})
    assert not result.is_error, result.content[0].text
    data = result.structured_content
    by_year = {y["year"]: y for y in data["years"]}
    assert [y["icd_list"] for y in data["years"]] == ["101", "103", "104"]
    assert [y["list_changed"] for y in data["years"]] == [None, True, True]
    assert by_year[2013]["previous_icd_list"] == "101" and by_year[2012]["previous_year_in_files"] is None

    # Ill-defined causes: item 1094 in list 101, chapter R in the detailed lists, with R54 and R95-R99 apart.
    assert by_year[2012]["ill_defined"]["deaths"] == 200 and by_year[2012]["ill_defined"]["share"] == 0.2
    assert (
        by_year[2012]["ill_defined"]["r54_senility"] is None
        and "one item, 1094" in by_year[2012]["ill_defined"]["note"]
    )
    ill_2013 = by_year[2013]["ill_defined"]
    assert (ill_2013["deaths"], ill_2013["share"]) == (50, 0.05)
    assert ill_2013["r54_senility"] == {"deaths": 20, "share": 0.02}
    assert ill_2013["r95_r99_sudden_or_unknown"] == {"deaths": 30, "share": 0.03}
    assert by_year[2014]["ill_defined"]["r95_r99_sudden_or_unknown"]["deaths"] == 15

    # Garbage codes of Naghavi et al. (2010): R99 and R54 (type 1), I50 (type 2); G93 at three characters is apart.
    garbage_2013 = by_year[2013]["garbage_codes"]
    assert garbage_2013["deaths"] == 90 and garbage_2013["share"] == 0.09
    assert garbage_2013["by_type"]["1"]["deaths"] == 50 and garbage_2013["by_type"]["2"]["deaths"] == 40
    assert garbage_2013["not_separable"] == [{"code": "G93", "deaths": 15, "share": 0.015}]
    # In list 104, G93.4 is type 2 and G93.0 is not in the list; X59.9 is type 4.
    garbage_2014 = by_year[2014]["garbage_codes"]
    assert garbage_2014["deaths"] == 10 + 5 + 100 + 40 + 5 and garbage_2014["not_separable"] == []
    g93 = next(c for c in garbage_2014["largest_categories"] if c["category"] == "G93")
    assert g93 == {
        "category": "G93",
        "garbage_deaths": 100,
        "share": 0.1,
        "category_deaths": 105,
        "category_share": 0.105,
    }
    # In list 101 only the items whose whole range is in the list count, as a lower bound.
    garbage_2012 = by_year[2012]["garbage_codes"]
    assert garbage_2012["lower_bound"] is True and garbage_2012["deaths"] == 200

    # Coding-shift flags: the G chapter rises by 9.0 points and the R chapter falls, each with a change of list.
    flags_2014 = {(f["chapter"], f["kind"]): f for f in by_year[2014]["coding_shift_flags"]}
    assert set(flags_2014) == {("G00-G99", "step"), ("R00-R99", "step")}
    g = flags_2014[("G00-G99", "step")]
    assert (g["from_share"], g["to_share"], g["change_points"]) == (0.015, 0.105, 9.0)
    assert g["labels"] == ["cause list changed (103 to 104)"]
    assert g["leading_code_in_to_year"] == {"code": "G934", "deaths": 100, "share_of_all_deaths": 0.1}
    flags_2013 = by_year[2013]["coding_shift_flags"]
    assert [(f["chapter"], f["kind"], f["change_points"]) for f in flags_2013] == [("R00-R99", "step", -15.0)]
    # List 101 cannot build the chapters that the documentation does not list.
    assert "G00-G99" in by_year[2012]["chapters_not_built"]

    definitions = data["definitions"]
    assert "R00-R99" in definitions["ill_defined"] and "HFAMDB_782" in definitions["ill_defined"]
    assert "10.1186/1478-7954-8-9" in definitions["garbage_codes"]["citation"]
    assert "CC BY 2.0" in definitions["garbage_codes"]["licence"]
    flags = definitions["coding_shift_flags"]
    assert _quality.METHOD_URL in flags["method"]
    assert "candidate for a change in coding or certification and no proof of one" in flags["what_a_flag_means"]
    assert data["completeness_of_registration"]["value"] is None
    assert "SP.REG.DTHS.ZS" in json.dumps(data["completeness_of_registration"])
    assert any("does not prove that the data are good" in note for note in data["notes"])
    assert any("under-registration" not in c and "CC BY 2.0" in c for c in data["source"]["caveats"])
    assert {f["file"] for f in data["source"]["files"]} == {"morticd10_part3.zip", "morticd10_part4.zip"}
    assert by_year[2013]["source_file"] == "morticd10_part4.zip"


async def test_icd9_years_and_years_without_data(quality_files, call_tool):
    data = (await call_tool("get_data_quality", {"country": "EST", "years": "1995-1996"})).structured_content
    assert data["years_without_data"] == ["1996"]
    year = data["years"][0]
    assert year["icd_list"] == "09B" and year["ill_defined"]["deaths"] == 7 and year["ill_defined"]["share"] == 0.07
    assert year["garbage_codes"]["deaths"] is None and "ICD-10 codes" in year["garbage_codes"]["note"]
    assert year["coding_shift_flags"] is None and "lists 101, 103, 104 and 10M" in year["coding_shift_note"]


async def test_wrong_years_are_explained(quality_files, call_tool):
    nothing = await call_tool("get_data_quality", {"country": "EST", "years": "2030"})
    assert nothing.is_error and "hold no deaths for Estonia (EST) in 2030" in nothing.content[0].text
    too_many = await call_tool("get_data_quality", {"country": "EST", "years": "1900-2024"})
    assert too_many.is_error and "at most 60 years" in too_many.content[0].text
    unreadable = await call_tool("get_data_quality", {"country": "EST", "years": "last decade"})
    assert unreadable.is_error and "Cannot read the year specification" in unreadable.content[0].text


async def test_list_10m_is_in_the_scope_of_the_method(quality_files, call_tool):
    """METHOD.md admits list 10M since its amendment of 2026-12-21, so its years get flags like lists 103 and 104."""
    data = (await call_tool("get_data_quality", {"country": "EST", "years": "1999-2000"})).structured_content
    by_year = {y["year"]: y for y in data["years"]}
    assert by_year[1999]["coding_shift_flags"] == [] and "coding_shift_note" not in by_year[1999]
    flags = by_year[2000]["coding_shift_flags"]
    assert [(f["chapter"], f["kind"], f["change_points"]) for f in flags] == [("G00-G99", "step", 9.0)]
    assert flags[0]["labels"] == [] and flags[0]["from_list"] == flags[0]["to_list"] == "10M"
    assert "amended 2026-12-09 and 2026-12-21" in data["definitions"]["coding_shift_flags"]["method"]


def test_the_thresholds_of_the_method():
    def point(year, deaths, total=1000, chapter="G00-G99", icd_list="104"):
        return _quality.Point(year, icd_list, chapter, deaths, total)

    # 2.0 points and half the earlier share are both needed for a step.
    assert _quality.is_step(point(1, 20, 100_000), point(2, 40, 100_000)) is False  # 0.02 points
    assert _quality.is_step(point(1, 2000, 100_000), point(2, 4000, 100_000)) is True
    assert _quality.is_step(point(1, 10_000, 100_000), point(2, 12_000, 100_000)) is False  # less than half
    # The noise condition keeps small countries out: the same shares over 100 deaths are not a step.
    assert _quality.is_step(point(1, 2, 100), point(2, 4, 100)) is False
    # A drift needs 5.0 points and a doubling or halving.
    assert _quality.is_drift(point(1, 5000, 100_000), point(6, 10_000, 100_000)) is True
    assert _quality.is_drift(point(1, 10_000, 100_000), point(6, 15_000, 100_000)) is False
    assert _quality.flag_labels(
        point(2019, 0, chapter="U00-U99"), point(2020, 1, chapter="U00-U99", icd_list="103")
    ) == [
        "expected: COVID-19",
        "cause list changed (104 to 103)",
    ]


async def test_a_drift_partner_five_years_before_the_first_requested_year_is_read(quality_files, call_tool):
    """The years five before the first requested year have to be read, or a drift that ends there is lost."""
    data = (await call_tool("get_data_quality", {"country": "LVA", "years": "2014"})).structured_content
    assert data["years_requested"] == ["2014"] and [y["year"] for y in data["years"]] == [2014]
    flags = data["years"][0]["coding_shift_flags"]
    assert [(f["chapter"], f["kind"], f["from_year"], f["change_points"]) for f in flags] == [
        ("G00-G99", "drift", 2009, 9.0)
    ]
    assert data["years"][0]["previous_year_in_files"] == 2009


def _point(year, deaths, total=100_000, chapter="G00-G99", icd_list="104"):
    return _quality.Point(year, icd_list, chapter, deaths, total)


def test_each_condition_of_a_drift_is_needed():
    # 6.0 points and four standard errors, but a ratio of 1.6: no drift.
    assert _quality.is_drift(_point(1, 10_000), _point(6, 16_000)) is False
    # 4.9 points with a ratio of 2.2: no drift. 5.1 points with the same kind of ratio: a drift.
    assert _quality.is_drift(_point(1, 4_000), _point(6, 8_900)) is False
    assert _quality.is_drift(_point(1, 4_000), _point(6, 9_100)) is True
    # 7.0 points and a ratio of 2.4 pass over 100,000 deaths and fail the noise condition over 100 deaths.
    assert _quality.is_drift(_point(1, 5_000), _point(6, 12_000)) is True
    assert _quality.is_drift(_point(1, 5, 100), _point(6, 12, 100)) is False
    # A halving counts like a doubling.
    assert _quality.is_drift(_point(1, 12_000), _point(6, 5_000)) is True


def test_the_covid_label_is_given_only_from_2020_to_2023():
    u = "U00-U99"
    assert _quality.flag_labels(_point(2019, 0, chapter=u), _point(2020, 1, chapter=u)) == ["expected: COVID-19"]
    assert _quality.flag_labels(_point(2022, 9, chapter=u), _point(2023, 1, chapter=u)) == ["expected: COVID-19"]
    assert _quality.flag_labels(_point(2023, 9, chapter=u), _point(2024, 1, chapter=u)) == []
    assert _quality.flag_labels(_point(2018, 0, chapter=u), _point(2019, 1, chapter=u)) == []
    assert _quality.flag_labels(_point(2019, 0), _point(2020, 1)) == []


def _rows(icd_list, counts, year=2014, sex="1"):
    """Rows of one country-year with all-ages deaths only."""
    return [_wmd.Row(year, icd_list, code, sex, "00", "01", [deaths] + [None] * 25) for code, deaths in counts.items()]


def test_a_code_under_two_garbage_types_counts_once():
    """I45 is printed under types 2 and 3 of Naghavi et al. (2010); it appears under both and counts once."""
    result = _quality.garbage(_rows("104", {"AAA": 1000, "I459": 10, "I500": 20}), "104", 1000, None)
    assert result["deaths"] == 30 and result["share"] == 0.03
    assert result["by_type"]["2"]["deaths"] == 30 and result["by_type"]["3"]["deaths"] == 10


def test_portugal_list_ue1_shows_r95_to_r99_apart():
    rows = _rows("UE1", {"CH00": 1000, "CH18": 50, "UE56": 5, "UE57": 7}, year=2004)
    result = _quality.ill_defined(rows, "UE1", 1000)
    assert (result["deaths"], result["share"], result["codes"]) == (50, 0.05, "code CH18 of list UE1")
    assert result["r95_r99_sudden_or_unknown"] == {"deaths": 12, "share": 0.012}
    assert result["r54_senility"] is None and "no item for R54" in result["note"]


def test_list_101_counts_only_items_whose_whole_range_is_garbage():
    """An item that holds garbage codes together with others (I00-I99 holds I50) is left out of the lower bound."""
    list1 = {
        "1000": {"name": "Everything", "icd10": ""},
        "1064": {"name": "Circulatory group", "icd10": "I00-I99"},
        "1094": {"name": "Ill-defined group", "icd10": "R00-R99"},
    }
    rows = _rows("101", {"1000": 1000, "1064": 300, "1094": 200})
    result = _quality.garbage(rows, "101", 1000, list1)
    assert result["deaths"] == 200 and result["lower_bound"] is True
    assert [item["code"] for item in result["items_counted"]] == ["1094"]


def test_the_garbage_list_matches_its_printed_table_except_where_the_notes_say():
    data = json.loads(
        resources.files("who_europe_mcp").joinpath("data/garbage_codes_naghavi2010.json").read_text("utf-8")
    )
    assert "CC BY 2.0" in data["licence"] and data["url"] == "https://doi.org/10.1186/1478-7954-8-9"
    for key, entry in data["types"].items():
        printed = [p.strip() for p in entry["printed"].split(",")]
        read = [p.strip() for p in entry["codes"].split(",")]
        _wmd.parse_ranges(entry["codes"])  # every reading is a code or range the server can match
        changed = [p for p in printed if p not in read]
        expected = {"1": ["B949.9"], "2": ["K71-K72 (except K71.7)"], "3": [], "4": ["E88.9 I51"]}[key]
        assert changed == expected, key
