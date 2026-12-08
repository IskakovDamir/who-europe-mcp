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
