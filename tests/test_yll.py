"""Tests for the YLL calculator. Life table values here are invented; no real reference values ship in this repo."""

import os

import httpx
import pytest

from who_europe_mcp import _yll
from who_europe_mcp._http import HttpClient, SourceError

LABELS = _yll.GHE_LABELS
# Invented, strictly decreasing values laid out like Table 2.1 (six numeric columns, WHO GHE last).
FAKE_GHE = dict(zip(LABELS, [90.0, 89.5, 88.0] + [85.0 - 5 * i for i in range(16)] + [4.0], strict=True))


def fake_table_text(comma_label="75-79"):
    lines = ["Some text", "Table 2.1 Standard loss functions used in Global Burden of Disease studies and for", "x"]
    for label in LABELS:
        value = f"{FAKE_GHE[label]:.2f}"
        if label == comma_label:
            value = value.replace(".", ",")
        lines.append(f"{label} 1.00 2.00 3.00 4.00 5.00 {value} ")
    lines.append("2.3 Age weighting and time discounting")
    return "\n".join(lines)


def ghe_table():
    return _yll.LifeTable(name="who_ghe", citation="c", obtained_from="test", group_values=dict(FAKE_GHE))


def test_parse_reads_last_column_and_reports_comma():
    values, corrections = _yll.parse_ghe_table(fake_table_text())
    assert values == FAKE_GHE
    assert corrections == ['The PDF prints the 75-79 value as "15,00"; it is read as 15.00.']


def test_parse_rejects_missing_or_inconsistent_tables():
    with pytest.raises(SourceError, match="not found"):
        _yll.parse_ghe_table("no table here")
    broken = fake_table_text().replace("85+ 1.00 2.00 3.00 4.00 5.00 4.00", "85+ 1.00 2.00 3.00 4.00 5.00 99.00")
    with pytest.raises(SourceError, match="do not decrease"):
        _yll.parse_ghe_table(broken)


def test_compute_with_group_values():
    groups = [
        _yll.AgeGroup(0, 0, 10),
        _yll.AgeGroup(1, 4, 2),
        _yll.AgeGroup(50, 54, 4),
        _yll.AgeGroup(85, 89, 1),
        _yll.AgeGroup(95, None, 1),
    ]
    infant = {"neonatal": 6, "postneonatal": 4, "age_0_deaths": 10, "consistent": True}
    result = _yll.compute(ghe_table(), groups, infant=infant)
    by_age = {r["age_group"]: r for r in result["by_age"]}
    assert by_age["0"]["yll"] == 6 * 90.0 + 4 * 89.5
    assert by_age["1-4"]["yll"] == 2 * 88.0
    assert by_age["50-54"]["yll"] == 4 * FAKE_GHE["50-54"]
    assert by_age["85-89"]["loss_per_death"] == by_age["95+"]["loss_per_death"] == 4.0
    assert result["yll_total"] == round(sum(r["yll"] for r in result["by_age"]), 2)


def test_unspecified_age_redistribution_and_exclusion():
    groups = [_yll.AgeGroup(50, 54, 3), _yll.AgeGroup(60, 64, 1)]
    spread = _yll.compute(ghe_table(), groups, unspecified_age_deaths=4)
    assert spread["deaths_used"] == 8
    assert spread["yll_total"] == round(6 * FAKE_GHE["50-54"] + 2 * FAKE_GHE["60-64"], 2)
    left_out = _yll.compute(ghe_table(), groups, unspecified_age_deaths=4, unspecified_age="exclude")
    assert left_out["deaths_used"] == 4


def test_age_zero_without_split_and_ten_year_groups():
    result = _yll.compute(ghe_table(), [_yll.AgeGroup(0, 0, 2), _yll.AgeGroup(5, 14, 1)])
    by_age = {r["age_group"]: r for r in result["by_age"]}
    assert by_age["0"]["loss_per_death"] == (90.0 + 89.5) / 2
    assert by_age["5-14"]["loss_per_death"] == (FAKE_GHE["5-9"] + FAKE_GHE["10-14"]) / 2
    assert "approximation" in by_age["5-14"]["method"]


def test_wide_open_group_is_refused():
    with pytest.raises(SourceError, match="finer age groups"):
        _yll.compute(ghe_table(), [_yll.AgeGroup(75, None, 3)])


def test_exact_age_tables_use_midpoints():
    table = _yll.custom_table([{"age": 0, "life_expectancy": 80}, {"age": 100, "life_expectancy": 0}], "test table")
    result = _yll.compute(table, [_yll.AgeGroup(50, 54, 1), _yll.AgeGroup(90, None, 1), _yll.AgeGroup(0, 0, 1)])
    by_age = {r["age_group"]: r["loss_per_death"] for r in result["by_age"]}
    assert by_age["50-54"] == pytest.approx(80 * (1 - 52.5 / 100))
    assert by_age["90+"] == pytest.approx(80 * (1 - 92.5 / 100))
    assert by_age["0"] == 80


def test_gbd_style_csv(tmp_path):
    path = tmp_path / "tmrlt.csv"
    path.write_text("age_group_name,val\n<1 year,90\n1 to 4,89\n5 to 9,85\n95 plus,3\n")
    table = _yll.load_life_table_csv(str(path))
    assert table.exact_ages == [(0.0, 90.0), (1.0, 89.0), (5.0, 85.0), (95.0, 3.0)]
    assert "sha256" in table.obtained_from
    bad = tmp_path / "bad.csv"
    bad.write_text("x,y\n1,2\n")
    with pytest.raises(SourceError, match="age column"):
        _yll.load_life_table_csv(str(bad))


def test_ihme_gbd_2023_tmrlt_header(tmp_path):
    # Header and layout of IHME_GBD_2023_DEMOGRAPHICS_1950_2023_TMRLT_Y2025M06D09.CSV as published on GHDx
    # (checked 2026-12-08); the values here are invented, since IHME's file may not be redistributed.
    path = tmp_path / "IHME_TMRLT.CSV"
    path.write_text("Age,Life Expectancy\n0,90.5\n1,89.5\n5,85.5\n110,4.5\n")
    table = _yll.load_life_table_csv(str(path))
    assert table.exact_ages == [(0.0, 90.5), (1.0, 89.5), (5.0, 85.5), (110.0, 4.5)]


async def test_who_ghe_loader_downloads_once_and_flags_a_changed_pdf(monkeypatch, isolated_cache):
    calls = []

    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(200, content=b"%PDF-not-the-checked-version")

    monkeypatch.setattr(_yll, "_pdf_text", lambda data: fake_table_text())
    http = HttpClient(transport=httpx.MockTransport(handler), backoff=0)
    first = await _yll.load_who_ghe(http)
    # The PDF is kept once downloaded, so the table reports the time of that download and never the time of the call.
    pdf = isolated_cache / "life-tables" / "ghe2023_daly_methods.pdf"
    os.utime(pdf, (1_790_000_000, 1_790_000_000))
    second = await _yll.load_who_ghe(http)
    assert len(calls) == 1
    assert second.retrieved_at == "2026-09-21T14:13:20Z" and second.describe()["retrieved_at"] == second.retrieved_at
    assert first.group_values == second.group_values == FAKE_GHE
    assert any("differs from the version this server was checked against" in n for n in first.notes)


async def test_tool_with_supplied_deaths_and_custom_table(call_tool):
    args = {
        "deaths": [{"age_group": "50-54", "deaths": 2}, {"age_group": "85+", "deaths": 1}],
        "life_table": "custom",
        "custom_life_table": [{"age": 0, "life_expectancy": 80}, {"age": 100, "life_expectancy": 0}],
        "custom_citation": "Invented table for a test",
    }
    data = (await call_tool("compute_years_of_life_lost", args)).structured_content
    assert data["life_table"]["citation"] == "Invented table for a test"
    assert data["deaths_source"] == "deaths supplied in the tool call"
    assert data["yll_total"] == pytest.approx(2 * 38 + 80 * (1 - 87.5 / 100), abs=0.01)
    source = data["source"]
    assert source["dataset"] == "Years of life lost from deaths supplied in the tool call with the custom life table"
    assert source["citation"] == "Deaths supplied by the caller in the tool call. Life table: Invented table for a test"
    assert source["files"] == [] and source["request_url"] is None
    assert source["life_table"]["obtained_from"] == "supplied in the tool call"
    assert "WHO does not publish these years of life lost" in source["caveats"][-1]


async def test_gbd_without_a_file_explains_how_to_get_it(call_tool, monkeypatch):
    monkeypatch.delenv("WHO_EUROPE_MCP_GBD_LIFE_TABLE", raising=False)
    result = await call_tool(
        "compute_years_of_life_lost", {"deaths": [{"age_group": "1-4", "deaths": 1}], "life_table": "gbd"}
    )
    assert result.is_error and "IHME" in result.content[0].text


async def test_overlapping_groups_are_refused(call_tool, monkeypatch):
    monkeypatch.setattr(_yll, "_pdf_text", lambda data: fake_table_text())
    result = await call_tool(
        "compute_years_of_life_lost",
        {
            "deaths": [{"age_group": "50-59", "deaths": 1}, {"age_group": "55-59", "deaths": 1}],
            "life_table": "custom",
            "custom_life_table": [{"age": 0, "life_expectancy": 80}, {"age": 100, "life_expectancy": 0}],
        },
    )
    assert result.is_error and "overlap" in result.content[0].text


async def test_supplied_deaths_can_split_age_zero(call_tool, monkeypatch):
    async def fake_loader(http=None):
        return ghe_table()

    monkeypatch.setattr(_yll, "load_who_ghe", fake_loader)
    deaths = [{"age_group": "0", "deaths": 10}, {"age_group": "1-4", "deaths": 2}]
    split = (
        await call_tool(
            "compute_years_of_life_lost", {"deaths": deaths, "infant_deaths": {"neonatal": 6, "postneonatal": 4}}
        )
    ).structured_content
    assert split["yll_total"] == pytest.approx(
        6 * FAKE_GHE["Neonatal"] + 4 * FAKE_GHE["Postneonatal"] + 2 * FAKE_GHE["1-4"]
    )
    assert split["by_age"][0]["method"] == "neonatal and postneonatal deaths valued separately"
    bad = await call_tool(
        "compute_years_of_life_lost", {"deaths": deaths, "infant_deaths": {"neonatal": 6, "postneonatal": 5}}
    )
    assert bad.is_error and "add up to 11" in bad.content[0].text


async def test_a_group_that_joins_age_zero_to_older_ages_is_explained(call_tool, monkeypatch):
    """deaths=[{"age_group": "0-4", ...}] failed with a KeyError, which reached the agent as a bare error."""

    async def fake_loader(http=None):
        return ghe_table()

    monkeypatch.setattr(_yll, "load_who_ghe", fake_loader)
    for label in ("0-4", "0-14", "0+"):
        result = await call_tool("compute_years_of_life_lost", {"deaths": [{"age_group": label, "deaths": 10}]})
        assert result.is_error, label
        text = result.content[0].text
        assert f"The age group {label} cannot be valued with the WHO GHE loss function" in text
        assert 'Give the deaths of age "0" and of ages "1-4" as two rows' in text
    split = await call_tool(
        "compute_years_of_life_lost",
        {"deaths": [{"age_group": "0", "deaths": 4}, {"age_group": "1-4", "deaths": 6}]},
    )
    assert not split.is_error and split.structured_content["deaths_used"] == 10


async def test_negative_counts_are_refused(call_tool, monkeypatch):
    """Negative deaths were accepted and gave negative years of life lost."""

    async def fake_loader(http=None):
        return ghe_table()

    monkeypatch.setattr(_yll, "load_who_ghe", fake_loader)
    negative = await call_tool("compute_years_of_life_lost", {"deaths": [{"age_group": "50-54", "deaths": -3}]})
    assert negative.is_error
    assert "The deaths of age group 50-54 must be a number that is zero or more; got -3." in negative.content[0].text
    deaths = [{"age_group": "0", "deaths": 2}, {"age_group": "50-54", "deaths": 3}]
    unknown_age = await call_tool("compute_years_of_life_lost", {"deaths": deaths, "unspecified_age_deaths": -1})
    assert unknown_age.is_error and "unspecified_age_deaths must be a number that is zero or more" in (
        unknown_age.content[0].text
    )
    infant = await call_tool(
        "compute_years_of_life_lost", {"deaths": deaths, "infant_deaths": {"neonatal": 3, "postneonatal": -1}}
    )
    assert infant.is_error and "Postneonatal deaths must be a number that is zero or more" in infant.content[0].text
    backwards = await call_tool("compute_years_of_life_lost", {"deaths": [{"age_group": "54-50", "deaths": 1}]})
    assert backwards.is_error and "ends before it starts" in backwards.content[0].text
