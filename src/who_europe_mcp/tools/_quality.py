"""A summary of cause-of-death data quality for one country and a range of years."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import Field

from who_europe_mcp import _quality, _wmd, _wmd_docs
from who_europe_mcp._http import SourceError
from who_europe_mcp._source import mortality_caveats, wmd_source
from who_europe_mcp._util import year_filter, year_ranges
from who_europe_mcp.mcp import mcp
from who_europe_mcp.tools._mortality import _country_entry, get_files, resolve_wmd_country
from who_europe_mcp.tools._params import WmdCountry, read_only

MAX_YEARS = 60
LOW_SHARE_NOTE = (
    "A low share of deaths coded to ill-defined causes does not prove that the data are good. Deaths can be coded "
    "to other codes that say little about the cause, which the garbage-code share counts only where the cause list "
    "allows, and deaths that were never registered appear in no share at all."
)
COMPLETENESS = {
    "value": None,
    "note": "Neither source that this server reads publishes the completeness of death registration. The WHO/Europe "
    "Data Warehouse has no measure of it (all 2,668 measure names and their notes were searched on 2026-12-20), and "
    "the WHO Mortality Database files hold registered deaths only. The shares in this answer are shares of "
    "registered deaths and say nothing about deaths that were not registered.",
    "other_sources": [
        {
            "name": "World Bank, World Development Indicators: Completeness of death registration with "
            "cause-of-death information (%), indicator SP.REG.DTHS.ZS (from WHO's Global Health Observatory)",
            "url": "https://data.worldbank.org/indicator/SP.REG.DTHS.ZS",
            "api": "https://api.worldbank.org/v2/country/{ISO3}/indicator/SP.REG.DTHS.ZS?format=json",
        },
        {
            "name": "United Nations, World Population Prospects: estimated deaths by country and year, against "
            "which registered deaths can be compared",
            "url": "https://population.un.org/wpp/",
        },
    ],
}
RELATED_MEASURES = [
    {
        "code": "HFAMDB_772",
        "what": "WHO/Europe's number of deaths from ill-defined causes (R00-R99); divided by HFAMDB_98 (all causes) it "
        "gives the same share for most country-years. get_measure_data reads it.",
    },
    {
        "code": "HFAMDB_851",
        "what": "The classification version that WHO/Europe records for each country and year, which ends earlier "
        "than the deaths (Kazakhstan 2015).",
    },
    {
        "code": "HFA_275",
        "what": "WHO/Europe's death rate from ill-defined conditions, which leaves out R54 (senility), so it uses "
        "another definition.",
    },
]


def _years(spec: str | int) -> list[int]:
    text = year_filter(spec)
    if text is None:
        raise SourceError('Give the years as "2019", "2010-2024" or "2005,2010-2015".')
    years: set[int] = set()
    for part in text.split(","):
        first, _, last = part.partition("-")
        years.update(range(int(first), int(last or first) + 1))
    if len(years) > MAX_YEARS:
        raise SourceError(f"Ask for at most {MAX_YEARS} years at a time; {len(years)} were asked for.")
    return sorted(years)


@mcp.tool(annotations=read_only("Summarise the quality of cause-of-death data"))
async def get_data_quality(
    country: WmdCountry,
    years: Annotated[
        str | int,
        Field(description='Years as "2019", "2010-2024" or "2005,2010-2015"; a single year may be a number.'),
    ],
) -> dict[str, Any]:
    """Summarise how usable the cause-of-death data of one country are, year by year, from the WHO Mortality Database.

    For each year it returns, from registered deaths of both sexes and all ages:

    - ``ill_defined``: deaths coded to ill-defined causes (ICD-10 R00-R99, WHO/Europe's definition) as a count and a
      share of all registered deaths, with R54 (senility) and R95-R99 (sudden or unknown cause) apart where the cause
      list has them;
    - ``garbage_codes``: deaths coded to the garbage codes of Naghavi et al. (2010), Table 2, by type, with the largest
      categories and the codes that the list cannot separate (a lower bound in the condensed list 101, none in ICD-9);
    - the cause list of the year and ``list_changed`` when it differs from the year before;
    - ``coding_shift_flags``: the step and drift flags of the coding-shifts method (METHOD.md, linked in the answer) on
      the shares of the ICD-10 chapters, each with its labels and the leading code of the chapter. A flag is a
      candidate for a change in coding or certification and no proof of one.

    Completeness of death registration is not in either source this server reads, so the answer gives none and names
    where it is published. A low share of ill-defined causes does not prove that the data are good. The first call
    for a country reads several raw files (7 to 14 MB each) and can take a minute; later calls are fast.

    Example call: get_data_quality(country="KAZ", years="2010-2024")
    """
    wanted = _years(years)
    (iso3, code, name), resolved = await resolve_wmd_country(country)
    files = get_files()
    window = range(wanted[0] - 5, wanted[-1] + 1)
    names = [
        part for part, first, last in _wmd.ICD10_PARTS if (first or 0) <= window[-1] and (last or 9999) >= window[0]
    ]
    if window[0] <= 2013:
        names.append(_wmd.ICD9_FILE)
    by_year: dict[int, list[_wmd.Row]] = {}
    metas: dict[str, dict[str, Any]] = {}
    source_file: dict[int, str] = {}
    for file_name in names:
        rows, meta = await files.rows(file_name, code)
        for r in rows:
            if r.year in window and source_file.get(r.year, file_name) == file_name:
                by_year.setdefault(r.year, []).append(r)
                source_file[r.year] = file_name
                metas[file_name] = meta
    list1 = None
    if any(_wmd.choose_list(rows) == "101" for rows in by_year.values()):
        list1 = (await _wmd_docs.load(files.http))["101"]

    series: dict[int, dict[str, _quality.Point]] = {}
    leading: dict[int, dict[str, dict[str, Any]]] = {}
    missing_chapters: dict[int, list[str]] = {}
    lists: dict[int, str] = {}
    totals: dict[int, int | None] = {}
    for year, rows in sorted(by_year.items()):
        icd_list = _wmd.choose_list(rows)
        lists[year] = icd_list
        all_rows = _wmd.all_cause_rows(rows, icd_list)
        totals[year] = sum(r.deaths[0] or 0 for r in all_rows) if all_rows else None
        if icd_list in _quality.METHOD_LISTS and totals[year]:
            points, lead, missing = _quality.chapter_points(
                rows, year, icd_list, totals[year], list1, f"{name} in {year}"
            )
            series[year], leading[year], missing_chapters[year] = points, lead, missing
    flags = _quality.flags_for(series, leading, set(wanted))

    entries = []
    for year in wanted:
        if year not in by_year:
            continue
        rows, icd_list, total = by_year[year], lists[year], totals[year]
        earlier = [y for y in lists if y < year]
        previous = max(earlier) if earlier else None
        entry: dict[str, Any] = {
            "year": year,
            "source_file": f"{source_file[year]}.zip",
            "icd_list": icd_list,
            "previous_year_in_files": previous,
            "previous_icd_list": lists.get(previous) if previous else None,
            "list_changed": (lists[previous] != icd_list) if previous else None,
            "all_deaths": total,
            "ill_defined": _quality.ill_defined(rows, icd_list, total),
            "garbage_codes": _quality.garbage(rows, icd_list, total, list1),
        }
        if previous is None:
            entry["list_note"] = "No earlier year within five years is in the files, so a change of list is not known."
        if icd_list in _quality.METHOD_LISTS:
            entry["coding_shift_flags"] = flags.get(year, [])
            if missing_chapters.get(year):
                entry["chapters_not_built"] = missing_chapters[year]
        else:
            entry["coding_shift_flags"] = None
            entry["coding_shift_note"] = (
                "The coding-shifts method covers the ICD-10 lists 101, 103, 104 and 10M (10M since its amendment of "
                f"2026-12-21), and this year uses list {icd_list}."
            )
        if total is None:
            entry["note"] = "This year has no all-causes row in the files, so no share can be given."
        entries.append(entry)
    without = [year for year in wanted if year not in by_year]
    if not entries:
        held = year_ranges(by_year) or []
        raise SourceError(
            f"The WHO Mortality Database files hold no deaths for {name} ({iso3}) in {', '.join(year_ranges(wanted))}."
            + (f" Within five years before them they hold {', '.join(held)}." if held else "")
            + " get_deaths_by_age lists the years a country has when a year is missing."
        )
    return {
        "country": _country_entry(iso3, code, name, resolved),
        "years_requested": year_ranges(wanted),
        "years_without_data": year_ranges(without),
        "years": entries,
        "definitions": {
            "all_deaths": "Registered deaths from all causes, both sexes and all ages, from the all-causes row of the "
            "cause list in the WHO Mortality Database files. Every share in this answer has it as denominator.",
            "ill_defined": _quality.ILL_DEFINED_DEFINITION,
            "garbage_codes": _quality.garbage_definition(),
            "coding_shift_flags": {
                "method": _quality.METHOD_CITATION,
                "rules": "Step: two consecutive years with data in which the chapter's share changes by at least 2.0 "
                "percentage points and by at least half of the earlier share, and by more than four standard errors "
                "of a difference between two proportions. Drift: two years five apart with a change of at least 5.0 "
                "points, a doubling or halving, and the same condition on the standard error. Labels: 'expected: "
                "COVID-19' for chapter U00-U99 in 2020 to 2023, and 'cause list changed' when the two years use "
                "different lists. Chapters that list 101 cannot rebuild are missing for that year.",
                "what_a_flag_means": _quality.FLAG_SENTENCE,
            },
        },
        "completeness_of_registration": COMPLETENESS,
        "related_who_europe_measures": RELATED_MEASURES,
        "notes": [
            LOW_SHARE_NOTE,
            "Every count and share is computed by this server from the WHO Mortality Database files named in "
            "source, for the year's source_file; WHO does not publish these shares in this form.",
        ],
        "source": wmd_source(
            files=list(metas.values()),
            caveats=[*mortality_caveats([iso3], is_mortality=True), _quality.garbage_list()["licence"]],
        ),
    }
