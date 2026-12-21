"""Indicators of cause-of-death data quality, computed from the WHO Mortality Database raw files.

Three measures are computed for each year, all from registered deaths of both sexes and all ages:

- deaths coded to ill-defined causes (ICD-10 R00-R99), with WHO/Europe's definition of the group;
- deaths coded to the garbage codes of Naghavi et al. (2010), Table 2, which ships with the package under CC BY 2.0;
- the step and drift flags of the coding-shifts method, computed on the shares of the ICD-10 chapters.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from dataclasses import dataclass
from functools import cache
from importlib import resources
from typing import Any

from who_europe_mcp import _wmd
from who_europe_mcp._http import SourceError

METHOD_URL = "https://github.com/IskakovDamir/coding-shifts/blob/main/METHOD.md"
METHOD_CITATION = (
    "Iskakov D. Sudden shifts in cause-of-death coding across the WHO European Region: method. coding-shifts, "
    f"written 2026-12-08, amended 2026-12-09 and 2026-12-21. {METHOD_URL}"
)
# The chapters and thresholds of METHOD.md, fixed there before any data were pulled.
CHAPTERS = [
    "A00-B99", "C00-D48", "D50-D89", "E00-E90", "F00-F99", "G00-G99", "H00-H59", "H60-H95", "I00-I99", "J00-J99",
    "K00-K93", "L00-L99", "M00-M99", "N00-N99", "O00-O99", "P00-P96", "Q00-Q99", "R00-R99", "V01-Y98", "U00-U99",
]  # fmt: skip
# Lists 101, 103 and 104 are named in the Data section of METHOD.md, and its amendment of 2026-12-21 admits list 10M
# (the Netherlands 1996-1999 and Sweden 1997-1998), which added no flag.
METHOD_LISTS = ("101", "103", "104", "10M")
STEP_MIN = 0.02
STEP_RELATIVE = 0.5
DRIFT_MIN = 0.05
DRIFT_RATIO = 2.0
SE_MULTIPLE = 4.0
COVID_YEARS = range(2020, 2024)
FLAG_SENTENCE = (
    "A flag says that the share of registered deaths in an ICD-10 chapter changed faster than the fixed thresholds "
    "of the coding-shifts method allow. It is a candidate for a change in coding or certification and no proof of "
    "one: a new cause list, an epidemic or a real change in health can produce the same flag, and people who know "
    "the country's registration system have to judge it."
)

# WHO/Europe's definition of ill-defined causes, in the note of HFAMDB_782 (read from the Data Warehouse API on
# 2026-12-21): ICD-10 R00-R99, ICD-9 780-799 (code B46 of the Basic Tabulation List), code 1094 of list 101.
ILL_DEFINED_DEFINITION = (
    "Symptoms, signs and abnormal clinical and laboratory findings, not elsewhere classified: ICD-10 R00-R99 "
    "(chapter XVIII), ICD-9 780-799. This is WHO/Europe's definition of ill-defined causes in the European mortality "
    "database, which its note on HFAMDB_782 states as ICD-10 R00-R99, ICD-9 780-799 (Basic Tabulation List code "
    "B46) and code 1094 of the condensed list 101."
)
# The item that holds ill-defined causes in each list that has no ICD-10 codes (WHO's documentation for the raw
# files: Table 5 for B46, Table 6 for CH16, Table 8 for 1094, Table 10 for CH18, UE56 and UE57).
ILL_DEFINED_ITEM = {"101": "1094", "09B": "B46", "09A": "B46", "09N": "CH16", "UE1": "CH18"}


@cache
def garbage_list() -> dict[str, Any]:
    """The garbage codes of Naghavi et al. (2010), Table 2, with their citation and licence."""
    text = resources.files("who_europe_mcp").joinpath("data/garbage_codes_naghavi2010.json").read_text("utf-8")
    return json.loads(text)


def garbage_definition() -> dict[str, Any]:
    """How the answer describes the garbage-code list."""
    data = garbage_list()
    return {
        "name": "Garbage codes of Naghavi et al. (2010), Table 2, types 1 to 4",
        "citation": data["citation"],
        "url": data["url"],
        "table": data["table"],
        "licence": data["licence"],
        "types": {key: value["name"] for key, value in data["types"].items()},
        "reading_notes": data["reading_notes"],
        "where_it_ships": "src/who_europe_mcp/data/garbage_codes_naghavi2010.json in the package",
    }


def _share(part: float | None, whole: float | None) -> float | None:
    return round(part / whole, 4) if part is not None and whole else None


def ill_defined(rows: list[_wmd.Row], icd_list: str, all_deaths: int | None) -> dict[str, Any]:
    """Deaths coded to ill-defined causes in one country-year, with R54 and R95-R99 apart where the list allows."""
    totals = _wmd.deaths_by_code(rows, icd_list)
    result: dict[str, Any] = {"deaths": None, "share": None, "codes": None}
    r54 = r95_r99 = None
    apart = None
    if icd_list in _wmd.DETAILED_LISTS:
        by_category: Counter[int] = Counter()
        for code, deaths in totals.items():
            match = _wmd._ICD10.match(code)
            if match and match.group(1) == "R":
                by_category[int(match.group(2))] += deaths
        result["deaths"] = sum(by_category.values())
        result["codes"] = f"R00-R99, every code of chapter XVIII in list {icd_list}"
        r54 = by_category[54]
        r95_r99 = sum(by_category[n] for n in range(95, 100))
    elif icd_list in ILL_DEFINED_ITEM:
        item = ILL_DEFINED_ITEM[icd_list]
        result["deaths"] = totals.get(item, 0)
        result["codes"] = f"code {item} of list {icd_list}"
        if icd_list == "UE1":
            # Portugal's list UE1 gives R95 (UE56) and R96-R99 (UE57) as items of their own.
            r95_r99 = totals.get("UE56", 0) + totals.get("UE57", 0)
            apart = "List UE1 has R95 (UE56) and R96-R99 (UE57) as items of their own but no item for R54."
        else:
            apart = (
                f"List {icd_list} has one item, {item}, for the whole group, so R54 and R95-R99 cannot be shown apart."
            )
    else:
        apart = f"This server does not know which item of list {icd_list} holds ill-defined causes."
    result["share"] = _share(result["deaths"], all_deaths)
    result["r54_senility"] = None if r54 is None else {"deaths": r54, "share": _share(r54, all_deaths)}
    result["r95_r99_sudden_or_unknown"] = (
        None if r95_r99 is None else {"deaths": r95_r99, "share": _share(r95_r99, all_deaths)}
    )
    if apart:
        result["note"] = apart
    return result


def _type_specs() -> dict[str, str]:
    return {key: value["codes"] for key, value in garbage_list()["types"].items()}


def garbage(
    rows: list[_wmd.Row], icd_list: str, all_deaths: int | None, list1: dict[str, dict[str, Any]] | None
) -> dict[str, Any]:
    """Deaths coded to the garbage codes of Naghavi et al. (2010) in one country-year."""
    if icd_list in _wmd.DETAILED_LISTS:
        return _garbage_detailed(rows, icd_list, all_deaths)
    if icd_list == "101" and list1 is not None:
        return _garbage_list1(rows, all_deaths, list1)
    return {
        "deaths": None,
        "share": None,
        "note": f"The list of Naghavi et al. (2010) names ICD-10 codes, and list {icd_list} has none that it can "
        "be matched to.",
    }


def _garbage_detailed(rows: list[_wmd.Row], icd_list: str, all_deaths: int | None) -> dict[str, Any]:
    totals = {code: deaths for code, deaths in _wmd.deaths_by_code(rows, icd_list).items() if code != "AAA"}
    specs = _type_specs()
    matchers = {key: _wmd.icd10_matcher(spec) for key, spec in specs.items()}
    partial = {key: set(_wmd.partial_categories(spec, totals)) for key, spec in specs.items()}
    counted: Counter[str] = Counter()
    by_type: Counter[str] = Counter()
    apart: dict[str, int] = {}
    for code, deaths in totals.items():
        types = [key for key, matches in matchers.items() if matches(code)]
        for key in types:
            by_type[key] += deaths
        if types:
            counted[code[:3]] += deaths
        elif any(code in codes for codes in partial.values()) and deaths:
            apart[code] = deaths
    category_totals: Counter[str] = Counter()
    for code, deaths in totals.items():
        category_totals[code[:3]] += deaths
    largest = [
        {
            "category": category,
            "garbage_deaths": deaths,
            "share": _share(deaths, all_deaths),
            "category_deaths": category_totals[category],
            "category_share": _share(category_totals[category], all_deaths),
        }
        for category, deaths in counted.most_common(5)
    ]
    total = sum(counted.values())
    result: dict[str, Any] = {
        "deaths": total,
        "share": _share(total, all_deaths),
        "by_type": {key: {"deaths": by_type[key], "share": _share(by_type[key], all_deaths)} for key in specs},
        "largest_categories": largest,
        "not_separable": [
            {"code": code, "deaths": deaths, "share": _share(deaths, all_deaths)}
            for code, deaths in sorted(apart.items(), key=lambda item: -item[1])
        ],
    }
    if apart:
        result["note"] = (
            "Codes in not_separable are reported at three characters while the list names only some of their "
            "four-character codes (for example G93.1-G93.6), so they are left out of the count. A code counts once "
            "in deaths even where it is listed under two types (I45)."
        )
    return result


def _garbage_list1(rows: list[_wmd.Row], all_deaths: int | None, list1: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """A lower bound for list 101: the List 1 items whose whole ICD-10 range lies in the garbage list."""
    from who_europe_mcp._wmd_docs import _maximal, units

    garbage_units: set[tuple[str, int, int]] = set()
    for spec in _type_specs().values():
        garbage_units |= units(spec)
    defined = {code: units(entry["icd10"]) for code, entry in list1.items() if entry.get("icd10")}
    inside = _maximal({code: own for code, own in defined.items() if own <= garbage_units})
    totals = _wmd.deaths_by_code(rows, "101")
    counted = {code: totals.get(code, 0) for code in inside}
    total = sum(counted.values())
    return {
        "deaths": total,
        "share": _share(total, all_deaths),
        "lower_bound": True,
        "items_counted": [
            {"code": code, "name": list1[code]["name"], "icd10": list1[code]["icd10"], "deaths": deaths}
            for code, deaths in sorted(counted.items(), key=lambda item: -item[1])
            if deaths
        ],
        "note": "The condensed list 101 groups most garbage codes with other codes of the same chapter (for example "
        "heart failure, I50, with other heart diseases), so only the items whose whole ICD-10 range lies in the list "
        "are counted. The share is a lower bound.",
    }


@dataclass(frozen=True)
class Point:
    """The deaths of one chapter in one year."""

    year: int
    icd_list: str
    chapter: str
    deaths: float
    total: float

    @property
    def share(self) -> float:
        return self.deaths / self.total if self.total else 0.0


def _noise(a: Point, b: Point) -> float:
    p = (a.share + b.share) / 2
    return math.sqrt(p * (1 - p) * (1 / a.total + 1 / b.total)) if a.total and b.total else math.inf


def is_step(a: Point, b: Point) -> bool:
    """Step of METHOD.md: at least 2.0 points, at least half the earlier share, more than four standard errors."""
    change = b.share - a.share
    relative = a.share == 0 or abs(change) >= STEP_RELATIVE * a.share
    return abs(change) >= STEP_MIN and relative and abs(change) > SE_MULTIPLE * _noise(a, b)


def is_drift(a: Point, b: Point) -> bool:
    """Drift of METHOD.md: five years apart, at least 5.0 points, a doubling or halving, more than four errors."""
    change = b.share - a.share
    ratio = math.inf if a.share == 0 else b.share / a.share
    return (
        abs(change) >= DRIFT_MIN
        and (ratio >= DRIFT_RATIO or ratio <= 1 / DRIFT_RATIO)
        and abs(change) > SE_MULTIPLE * _noise(a, b)
    )


def flag_labels(a: Point, b: Point) -> list[str]:
    """The two labels of METHOD.md."""
    labels = []
    if b.chapter == "U00-U99" and b.year in COVID_YEARS:
        labels.append("expected: COVID-19")
    if a.icd_list != b.icd_list:
        labels.append(f"cause list changed ({a.icd_list} to {b.icd_list})")
    return labels


def chapter_points(
    rows: list[_wmd.Row], year: int, icd_list: str, total: int, list1: dict[str, dict[str, Any]] | None, where: str
) -> tuple[dict[str, Point], dict[str, dict[str, Any]], list[str]]:
    """Chapter deaths of one country-year, the leading code of each chapter, and the chapters that cannot be built."""
    points: dict[str, Point] = {}
    leading: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    for chapter in CHAPTERS:
        try:
            selected, _ = _wmd.select_cause(rows, icd_list, chapter, list1=list1, where=where)
        except SourceError:
            missing.append(chapter)
            continue
        codes: Counter[str] = Counter()
        for r in selected:
            codes[r.cause] += r.deaths[0] or 0
        points[chapter] = Point(year, icd_list, chapter, float(sum(codes.values())), float(total))
        positive = [(code, deaths) for code, deaths in codes.most_common() if deaths > 0]
        if positive:
            code, deaths = positive[0]
            leading[chapter] = {"code": code, "deaths": deaths, "share_of_all_deaths": _share(deaths, total)}
    return points, leading, missing


def flags_for(
    series: dict[int, dict[str, Point]], leading: dict[int, dict[str, dict[str, Any]]], years: set[int]
) -> dict[int, list[dict[str, Any]]]:
    """Every step and drift of METHOD.md that ends in one of ``years``."""
    found: dict[int, list[dict[str, Any]]] = {}
    for year in sorted(years):
        for chapter in CHAPTERS:
            b = series.get(year, {}).get(chapter)
            if b is None:
                continue
            for kind, gap, test in (("step", 1, is_step), ("drift", 5, is_drift)):
                a = series.get(year - gap, {}).get(chapter)
                if a is None or not test(a, b):
                    continue
                found.setdefault(year, []).append(
                    {
                        "chapter": chapter,
                        "kind": kind,
                        "from_year": a.year,
                        "to_year": b.year,
                        "from_share": round(a.share, 5),
                        "to_share": round(b.share, 5),
                        "change_points": round((b.share - a.share) * 100, 2),
                        "from_deaths": int(a.deaths),
                        "to_deaths": int(b.deaths),
                        "from_total": int(a.total),
                        "to_total": int(b.total),
                        "from_list": a.icd_list,
                        "to_list": b.icd_list,
                        "labels": flag_labels(a, b),
                        "leading_code_in_to_year": leading.get(year, {}).get(chapter),
                    }
                )
    return found
