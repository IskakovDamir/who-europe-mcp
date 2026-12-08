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
1064 I00-I99 Group two
1067 I20-I25 Part two
1071 I00-I19, I26-I99 Rest of group two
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


def test_categories_cross_letters():
    cats = _wmd_docs.categories("A98-B01")
    assert cats == {("A", 98), ("A", 99), ("B", 0), ("B", 1)}


def test_cover_prefers_aggregates_and_refuses_partial_categories():
    table = _wmd_docs.parse_list1(TEXT)
    present = {"1064", "1067", "1071", "1001", "1002", "1025"}
    assert _wmd_docs.list1_cover("I20-I25", table, present) == (["1067"], [], [])
    assert _wmd_docs.list1_cover("I00-I99", table, present)[0] == ["1064"]
    with pytest.raises(SourceError, match="ask for 101:1067"):
        _wmd_docs.list1_cover("I21", table, present)


def test_cover_counts_absent_codes_as_zero_and_reports_unlisted_categories():
    table = _wmd_docs.parse_list1(TEXT)
    chosen, absent, left_out = _wmd_docs.list1_cover("A00-A20", table, {"1001", "1025"})
    assert chosen == [] and absent == ["1002"]
    assert left_out[0] == "A01" and left_out[-1] == "A20"


def test_cover_refuses_when_a_code_straddles_the_range():
    table = _wmd_docs.parse_list1(TEXT)
    with pytest.raises(SourceError, match="cannot be built exactly"):
        _wmd_docs.list1_cover("A00-A99", table, {"1001", "1002", "1025"})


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
