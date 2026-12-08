"""Acceptance test: reproduce a published YLL table.

Source: Martinez R, Soliz P, Caixeta R, Ordunez P. Int J Epidemiol 2019;48(4):1367-1376, Table 1 (CC BY 4.0), stored in
tests/fixtures/published/martinez_2019_table1.json with its citation.

The tolerance was fixed before the comparison, from the rounding of the printed numbers: deaths are printed as whole
numbers (up to 0.5 deaths off, so up to 0.5 x SLE years), SLE to two decimals (up to 0.005 x deaths years) and YLL as
whole numbers (up to 0.5 years). Each row may differ by at most 0.5 x SLE + 0.005 x deaths + 0.5, and the total by the
sum of the row bounds.
"""

import json
from pathlib import Path

import pytest

TABLE = json.loads((Path(__file__).parent / "fixtures" / "published" / "martinez_2019_table1.json").read_text())


def row_tolerance(row):
    return 0.5 * row["sle"] + 0.005 * row["deaths"] + 0.5


async def test_reproduces_martinez_2019_table_1(call_tool):
    args = {
        "deaths": [{"age_group": r["age_group"], "deaths": r["deaths"]} for r in TABLE["rows"]],
        "life_table": "custom",
        "custom_life_table": [{"age_group": r["age_group"], "loss_per_death": r["sle"]} for r in TABLE["rows"]],
        "custom_citation": TABLE["citation"],
    }
    data = (await call_tool("compute_years_of_life_lost", args)).structured_content
    by_age = {r["age_group"]: r for r in data["by_age"]}
    for row in TABLE["rows"]:
        assert by_age[row["age_group"]]["yll"] == pytest.approx(row["yll"], abs=row_tolerance(row)), row["age_group"]
    assert data["deaths_used"] == TABLE["total"]["deaths"]
    total_tolerance = sum(row_tolerance(r) for r in TABLE["rows"])
    assert data["yll_total"] == pytest.approx(TABLE["total"]["yll"], abs=total_tolerance)
    assert data["life_table"]["citation"] == TABLE["citation"]
