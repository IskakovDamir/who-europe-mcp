"""Parsing of the cause list tables. The text below imitates the PDF's layout with invented names."""

import pytest

from who_europe_mcp import _wmd_docs
from who_europe_mcp._http import SourceError

TEXT = """Contents
Table 8.  ICD 10 Mortality Tabulation List 1 ...... 39
Table 8.  ICD 10 Mortality Tabulation List 1
Code Detailed List Numbers Cause
1000   All of them
1001 A00-B99 Group one
1002 A00 Part one
1025
A21-A32, A38, A65-
A79, B99
Rest of group one
 40
Code Detailed List Numbers Cause
1026 C00-D48 Group five
1027 C00-C14 Part five
1046 C15-C34, C40-C97 Rest of part five
1047 D00-D48 Rest of group five
1064 I00-I99 Group two
1067 I20-I25 Part two
1071 I00-I19, I26-I99 Rest of group two
1902 U070 Group four
1903 U071 - U072 Group three
Table 9.  ICD 10 detailed codes
Table 5. ICD 9 BTL (Basic Tabulation List) and some detailed
codes
ICD-9 BTL (Basic
Tabulation List)
Detailed List
Numbers
Cause
B00   All of them
B021 010, 012 Group four
B029  Rest of B02
 163 PART FIVE
 420+ (420-426,
428-429)
GROUP SIX
Table 6.  Additional codes
"""

TABLE6 = """Table 6.  Additional ICD9 BTL codes for specific countries
In addition to the ICD9 BTL codes (see Table 5 above), the following cause of  death codes
are uniquely used for some countries.
BTL items -
detailed items
Corresponding
code
Description
B01-B07 CH01 First chapter
B25-B30 CH07 Seventh chapter
B47-B56 CH17 Last chapter
B020, B021 S020 Part of a group
B010, B012-B016,
B019
S019 Rest of B01
 37
BTL items -
detailed items
Corresponding
code
Description
 S08x Rest of B08 - B13
Table 7.  Codes for China data
"""


def test_parse_list1_joins_wrapped_ranges():
    table = _wmd_docs.parse_list1(TEXT)
    assert table["1000"] == {"name": "All of them", "icd10": ""}
    assert table["1025"] == {"name": "Rest of group one", "icd10": "A21-A32, A38, A65-A79, B99"}
    assert table["1903"]["icd10"] == "U071 - U072"


def test_parse_btl_codes_and_detailed_codes():
    table = _wmd_docs.parse_btl(TEXT)
    assert table["B021"] == {"name": "Group four", "icd9": "010, 012"}
    assert table["B029"] == {"name": "Rest of B02", "icd9": ""}
    assert table["163"] == {"name": "PART FIVE", "icd9": "163"}


def test_units_cross_letters_and_keep_a_fourth_character():
    assert {unit[:2] for unit in _wmd_docs.units("A98-B01")} == {("A", 98), ("A", 99), ("B", 0), ("B", 1)}
    assert len(_wmd_docs.units("A98-B01")) == 40
    assert _wmd_docs.units("U071 - U072") == {("U", 7, 1), ("U", 7, 2)}
    assert _wmd_docs.units("U07.0") == {("U", 7, 0)}
    assert _wmd_docs.labels(_wmd_docs.units("C35-C36, C42, U07.1")) == ["C35-C36", "C42", "U07.1"]


def test_cover_prefers_aggregates_and_refuses_partial_categories():
    table = _wmd_docs.parse_list1(TEXT)
    present = {"1064", "1067", "1071", "1001", "1002", "1025"}
    cover = _wmd_docs.list1_cover("I20-I25", table, present)
    assert (cover.add, cover.subtract, cover.absent, cover.in_doubt) == (["1067"], [], [], 0)
    assert _wmd_docs.list1_cover("I00-I99", table, present).add == ["1064"]
    with pytest.raises(SourceError, match="ask for 101:1067"):
        _wmd_docs.list1_cover("I21", table, present)


def test_cover_counts_absent_codes_as_zero_and_reports_unlisted_categories():
    table = _wmd_docs.parse_list1(TEXT)
    cover = _wmd_docs.list1_cover("A00-A20", table, {"1001", "1025"})
    assert cover.add == [] and cover.absent == ["1002"] and cover.subtract == []
    assert _wmd_docs.labels(cover.left_out) == ["A01-A20"]


def test_cover_refuses_when_a_code_straddles_the_range():
    table = _wmd_docs.parse_list1(TEXT)
    with pytest.raises(SourceError, match="cannot be built exactly"):
        _wmd_docs.list1_cover("A00-A99", table, {"1001", "1002", "1025"})


def test_cover_keeps_entries_defined_at_four_characters_apart():
    """U07.0 used to be answered with the COVID-19 entry (U07.1-U07.2), because only three characters were kept."""
    table = _wmd_docs.parse_list1(TEXT)
    present = {"1902", "1903"}
    assert _wmd_docs.list1_cover("U07.0", table, present).add == ["1902"]
    assert _wmd_docs.list1_cover("U07.1-U07.2", table, present).add == ["1903"]
    assert _wmd_docs.list1_cover("U07", table, present).add == ["1902", "1903"]
    with pytest.raises(SourceError, match="ask for 101:1903"):
        _wmd_docs.list1_cover("U07.1", table, present)


def test_cover_uses_a_parent_minus_its_listed_remainder():
    """C00-C97 is "Group five" (C00-D48) minus its remainder (D00-D48); the sub-items miss C35 to C39."""
    table = _wmd_docs.parse_list1(TEXT)
    cover = _wmd_docs.list1_cover("C00-C97", table, {"1026", "1027", "1046", "1047"})
    assert cover.add == ["1026"] and cover.subtract == ["1047"] and cover.left_out == set()
    assert _wmd_docs.labels(cover.extra) == ["C98-C99"]
    # Without the parent row in the data, the sub-items are added and the unlisted categories are named.
    summed = _wmd_docs.list1_cover("C00-C97", table, {"1027", "1046", "1047"})
    assert summed.add == ["1027", "1046"] and summed.subtract == []
    assert _wmd_docs.labels(summed.left_out) == ["C35-C39"]
    # A remainder that the data lack is never subtracted as zero, since its deaths may sit in the parent row only
    # (Turkmenistan 1999: I00-I69 came out as the whole circulatory chapter). The sub-items are added instead.
    alone = _wmd_docs.list1_cover("C00-C97", table, {"1026", "1027", "1046"})
    assert alone.add == ["1027", "1046"] and alone.subtract == []


def test_parse_table6_reads_chapter_and_remainder_codes():
    table = _wmd_docs.parse_table6(TABLE6)
    assert table["CH07"] == {"name": "Seventh chapter", "btl_items": "B25-B30"}
    assert table["S019"] == {"name": "Rest of B01", "btl_items": "B010, B012-B016, B019"}
    assert table["S020"]["btl_items"] == "B020, B021"
    assert table["S08X"] == {"name": "Rest of B08 - B13", "btl_items": ""}
    assert set(table) == {"CH01", "CH07", "CH17", "S020", "S019", "S08X"}


def test_parse_table6_rejects_a_missing_table():
    with pytest.raises(SourceError):
        _wmd_docs.parse_table6(TEXT)


# Invented List 1 entries in the documented layout, for the check of codes without a row.
ABSENT_LIST1 = {
    "1000": {"name": "Everything", "icd10": ""},
    "1026": {"name": "Tumour group", "icd10": "C00-D48"},
    "1027": {"name": "Tumour part A", "icd10": "C00-C14"},
    "1046": {"name": "Tumour part B", "icd10": "C15-C34, C40-C97"},
    "1047": {"name": "Tumour rest", "icd10": "D00-D48"},
}


def _list101(counts):
    """List 101 rows from {(code, sex): deaths}, with all-ages deaths only."""
    from who_europe_mcp._wmd import Row

    return [Row(1999, "101", code, sex, "02", "01", [deaths] + [None] * 25) for (code, sex), deaths in counts.items()]


def test_an_absent_code_is_judged_on_the_unallocated_deaths_of_the_requested_sex():
    """The tumour group is fully allocated for females (10 = 10) and holds 15 deaths outside its parts for males."""
    rows = _list101({("1026", "1"): 20, ("1027", "1"): 5, ("1026", "2"): 10, ("1027", "2"): 10})
    _wmd_docs.check_absent(["1046"], rows, ABSENT_LIST1, ("2",), "Here", "101:1046")  # no refusal for females
    with pytest.raises(SourceError, match=r"holds 15 deaths \(for males\)"):
        _wmd_docs.check_absent(["1046"], rows, ABSENT_LIST1, ("1",), "Here", "101:1046")
    with pytest.raises(SourceError, match=r"holds 15 deaths \(all sexes together\)"):
        _wmd_docs.check_absent(["1046"], rows, ABSENT_LIST1, ("1", "2", "9"), "Here", "101:1046")


def test_a_code_with_a_row_for_one_sex_is_not_absent_for_the_other():
    """A code that the country reports for males is a reported code; its missing female row means no female deaths."""
    rows = _list101({("1026", "2"): 10, ("1027", "2"): 5, ("1046", "1"): 3, ("1026", "1"): 3})
    _wmd_docs.check_absent(["1046"], rows, ABSENT_LIST1, ("2",), "Here", "101:1046")
