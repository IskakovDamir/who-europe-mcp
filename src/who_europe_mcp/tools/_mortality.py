"""Deaths by cause, sex and age group from the WHO Mortality Database raw files."""

from __future__ import annotations

from collections import Counter
from typing import Annotated, Any

from pydantic import Field

from who_europe_mcp import _names, _wmd, _wmd_docs
from who_europe_mcp._api import get_api
from who_europe_mcp._http import SourceError
from who_europe_mcp._source import external_causes_caveat, mortality_caveats, wmd_source
from who_europe_mcp._util import year_ranges
from who_europe_mcp.mcp import mcp
from who_europe_mcp.tools._params import Cause, Sex, WmdCountry, WmdYear, read_only

_files: _wmd.MortalityFiles | None = None


def get_files() -> _wmd.MortalityFiles:
    """Return the shared raw-file reader."""
    global _files
    if _files is None:
        _files = _wmd.MortalityFiles()
    return _files


def use_files(files: _wmd.MortalityFiles | None) -> None:
    """Replace the shared raw-file reader (used by tests); None resets it."""
    global _files
    _files = files


async def resolve_wmd_country(country: str) -> tuple[tuple[str, str, str], dict[str, str] | None]:
    """(iso3, wmd_code, wmd_name) for a code or a country name, with what a name was resolved to (None for codes).

    Names are looked up in the lists that ship with the server first (Unicode CLDR in Russian and Kazakh, and the
    English names of the WHO Mortality Database), then in WHO/Europe's Russian and English names, which are read
    from the Data Warehouse API.
    """
    try:
        return _wmd.resolve_country(country), None
    except SourceError:
        pass
    english = {iso3: entry["wmd_name"] for iso3, entry in _wmd.country_codes().items()}
    tables = [_names.shipped_country_names(english)]
    found = _names.resolve_name(country, tables)
    if found is None:
        try:
            api = get_api()
            tables.append(_names.who_europe_names(await api.countries("ru"), "RU"))
            tables.append(_names.who_europe_names(await api.countries(), "EN"))
        except SourceError as exc:
            raise SourceError(
                f"{country!r} is not an ISO3 code or a name in the lists that ship with the server, and WHO/Europe's "
                f"country names could not be read to look further: {exc}"
            ) from exc
        found = _names.resolve_name(country, tables[1:])
    if found is None:
        raise _names.unknown_name(country, tables)
    return _wmd.resolve_country(found["code"]), found


async def load_year(country: str, year: int) -> tuple[tuple[str, str, str], list[_wmd.Row], list[dict[str, Any]]]:
    """Rows for one country and year, looking in the ICD-10 part for that year and then in the ICD-9 file.

    The ICD-9 file is tried for every year, because some countries kept ICD-9 long after others had moved to ICD-10
    (the file holds Greece up to 2013).
    """
    iso3, code, name = _wmd.resolve_country(country)
    files = get_files()
    for file_name in (_wmd.file_for_year(int(year)), _wmd.ICD9_FILE):
        rows, meta = await files.rows(file_name, code)
        year_rows = [r for r in rows if r.year == int(year)]
        if year_rows:
            return (iso3, code, name), year_rows, [meta]
    # The year is missing, so every file is read once to tell the caller which years this country does have.
    years: set[int] = set()
    for file_name in _wmd.ALL_FILES:
        rows, _meta = await files.rows(file_name, code)
        years.update(r.year for r in rows)
    held = f"They hold {name} for {', '.join(year_ranges(years))}" if years else f"They hold no year for {name}"
    raise SourceError(
        f"The WHO Mortality Database has no deaths for {name} ({iso3}) in {year}. All of its ICD-9 and ICD-10 "
        f"files were checked. {held}."
    )


def _is_icd10_request(cause: str) -> bool:
    """Whether ``cause`` is written as ICD-10 codes or ranges, as opposed to "all" or a list-specific code."""
    return cause.strip().lower() not in ("all", "all causes", "*") and ":" not in cause


def _needs_list1(rows: list[_wmd.Row], cause: str) -> bool:
    """Whether a request in list 101 needs the names and ranges of List 1 from WHO's documentation.

    ICD-10 requests are rebuilt from List 1. A code of the list ("101:1036") needs it only when the country-year has
    no row for that code, to see whether its parent row holds deaths that no sub-item holds.
    """
    if _is_icd10_request(cause):
        return True
    spec = cause.strip()
    if ":" not in spec:
        return False
    wanted_list, code = (x.strip().upper() for x in spec.split(":", 1))
    return wanted_list == "101" and not any(r.cause.upper() == code for r in rows)


def _external_caveat(rows: list[_wmd.Row], icd_list: str, where: str) -> str | None:
    """WHO's caveat when Y34 and Y349 hold most of the external-cause deaths of a country-year."""
    if icd_list not in _wmd.DETAILED_LISTS:
        return None
    lump, external = _wmd.external_lump(rows, icd_list)
    if sum(lump.values()) * 2 <= external:
        return None
    return external_causes_caveat(where, lump, external)


def _country_entry(iso3: str, code: str, name: str, resolved: dict[str, str] | None) -> dict[str, Any]:
    """The country block of an answer; a country given by name says what the name was resolved to."""
    entry: dict[str, Any] = {"iso3": iso3, "wmd_code": code, "name": name}
    if resolved:
        entry["resolved_from"] = resolved
    return entry


def _sex_codes(sex: str) -> tuple[str, ...]:
    key = (sex or "ALL").strip().upper()
    if key not in _wmd.SEXES:
        raise SourceError(f"Unknown sex {sex!r}. Use MALE, FEMALE or ALL.")
    return _wmd.SEXES[key]


@mcp.tool(annotations=read_only("Get registered deaths by age from the WHO Mortality Database"))
async def get_deaths_by_age(
    country: WmdCountry, year: WmdYear, cause: Cause = "all", sex: Sex = "ALL"
) -> dict[str, Any]:
    """Get registered deaths by age group for one country, year, cause and sex from the WHO Mortality Database.

    This is the data that years-of-life-lost needs and that the WHO/Europe API does not publish (it has cause-specific
    deaths only for all ages combined). The first call for a period downloads one raw file from WHO (about 7 to 14 MB)
    into your cache; later calls are fast.

    - ``country``: ISO3 code of a country of the WHO European Region, for example KAZ, KGZ, TJK, TKM or UZB; Canada
      (CAN) and the United States (USA) are read as well.
    - ``cause``: "all"; ICD-10 codes or ranges such as "I20-I25" or "C00-C97,D00-D48"; or a code of the list in use,
      written "101:1067" or "09B:B27". Where a country-year uses the condensed ICD-10 list 101, ranges are rebuilt from
      its categories (read from WHO's documentation on your machine) and refused if the list cannot isolate them.
      ICD-9 years need "all" or a code of their list: 09B for the Basic Tabulation List, 09N for the list some
      former USSR countries used, whose chapters are CH01 to CH17 (for example "09N:CH07" for circulatory diseases).
      Portugal 2004 and 2005 need "all" or a code of the special list UE1, such as "UE1:CH09".
    - ``sex``: MALE, FEMALE or ALL (ALL includes deaths with sex not stated).

    Age groups follow the country's reporting format (``age_format``). ``unspecified_age`` deaths are reported
    separately, ``infant`` splits age 0 into neonatal and postneonatal deaths where the country reports it, and
    ``ill_defined_share`` (deaths coded R00-R99, or the ill-defined item of a condensed list, 1094, B46 or CH16, as a
    share of all deaths) indicates cause-of-death data quality. A cause without registered deaths returns a total
    of 0 and no age groups.

    A request that the files cannot answer exactly is refused, and the refusal names what to ask for instead. This
    happens for a code or range with a fourth character, such as "U07.1-U07.2", where the country reports that
    category at three characters; for a narrower external cause whose deaths the country reports only under Y34 or
    Y349, and for a range that holds Y34 with other codes there (Y34 alone is answered with WHO's caveat); for a bare
    code such as "B00" that is ICD-10 and also a code of the condensed list in use, where the refusal names both
    meanings; and for a year the country does not have, where the error lists the years it has. Where Y34 or Y349 hold
    most external-cause deaths, a narrower external cause that has deaths of its own is answered with WHO's
    statement on these codes in ``source.caveats``. ``retrieved_at`` in ``source`` is the time the raw file was
    downloaded from WHO.

    Example call: get_deaths_by_age(country="KAZ", year=2019, cause="I20-I25", sex="ALL")
    """
    sexes = _sex_codes(sex)
    (iso3, _code, _name), resolved = await resolve_wmd_country(country)
    (iso3, code, name), rows, metas = await load_year(iso3, year)
    icd_list = _wmd.choose_list(rows)
    list1 = None
    if icd_list == "101" and _needs_list1(rows, cause):
        list1 = (await _wmd_docs.load(get_files().http))["101"]
    where = f"{name} in {int(year)}"
    list_names = None
    if icd_list in ("09B", "09N") and _wmd.list_code_collision(cause, icd_list, rows):
        # The refusal names the list item that the ICD-10 code collides with. The name is optional: when WHO's
        # documentation cannot be read, the refusal points to list_mortality_causes instead.
        try:
            list_names = (await _wmd_docs.load(get_files().http)).get(icd_list)
        except SourceError:
            list_names = None
    selected, description = _wmd.select_cause(
        rows, icd_list, cause, list1=list1, where=where, sexes=sexes, list_names=list_names
    )
    selected = [r for r in selected if r.sex in sexes]
    aggregate = _wmd.aggregate_by_age(selected)
    lumped = None
    y34_only = False
    icd10 = _wmd.plain_icd10(cause, icd_list)
    if icd10 is not None:
        some_external, all_external = _wmd.inside_external_causes(icd10)
        narrower = some_external and not _wmd.covers_external_causes(icd10)
        lumped = _external_caveat(rows, icd_list, where) if narrower else None
        lumped_here = sum(_wmd.external_lump(rows, icd_list, sexes)[0].values()) if lumped else 0
        y34_only = _wmd.within_category(icd10, "Y34")
        if lumped_here and _wmd.touches_category(icd10, "Y34") and not y34_only:
            # Y34 and Y349 stand for every external cause here, so a range that holds them with other codes would
            # return all external causes under its own label. Y34 asked for alone is answered with the caveat.
            raise SourceError(
                f"{cause.strip().upper()} includes Y34, and in {where} Y34 and Y349 hold the external-cause deaths "
                f"of every kind, so the count would not be a count of {cause.strip().upper()}. Ask for Y34 alone to "
                f"get the deaths coded there. {lumped}"
            )
        if lumped_here and all_external and aggregate["total"] == 0:
            # The deaths exist under Y34 or Y349, so a count of 0 would be wrong.
            raise SourceError(f"The files hold no deaths under {cause.strip().upper()} for {where}. {lumped}")
    all_rows = _wmd.all_cause_rows(rows, icd_list)
    all_total = sum(r.deaths[0] or 0 for r in all_rows if r.sex in sexes) if all_rows else None
    ill_defined = None
    # Ill-defined causes: R00-R99 in detailed ICD-10, 1094 in list 101, B46 in the ICD-9 BTL, CH16 in list 09N.
    ill_defined_code = {"101": "1094", "09B": "B46", "09A": "B46", "09N": "CH16"}.get(icd_list)
    if icd_list in _wmd.DETAILED_LISTS or ill_defined_code:
        r_rows = [
            r
            for r in rows
            if r.icd_list == icd_list
            and r.sex in sexes
            and (r.cause == ill_defined_code if ill_defined_code else r.cause.startswith("R"))
        ]
        if all_total:
            ill_defined = round(sum(r.deaths[0] or 0 for r in r_rows) / all_total, 4)
    codes = Counter()
    for r in selected:
        codes[r.cause] += r.deaths[0] or 0
    age_sum = sum(g["deaths"] for g in aggregate["age_groups"])
    notes = []
    if all_total is None:
        notes.append(
            "This country-year has no all-causes row in the files, so all_causes_total and the shares are not given."
        )
    if not selected:
        notes.append("No rows matched: either no deaths were recorded for this cause or the code is not in this list.")
    if lumped and y34_only:
        notes.append(
            "Most external-cause deaths of this country-year are coded to Y34 or Y349 without detail, so this count "
            "of deaths coded Y34 stands for external causes of every kind and not only for events of undetermined "
            "intent. WHO's statement and the counts are in source.caveats."
        )
    elif lumped:
        notes.append(
            "Most external-cause deaths of this country-year are coded to Y34 or Y349 without detail, so a count for "
            "a narrower external cause is incomplete. WHO's statement and the counts are in source.caveats."
        )
    if aggregate["merged"]:
        notes.append("Rows used different age formats, so age groups were merged to the coarsest common grouping.")
    if aggregate["age_groups"] and age_sum + aggregate["unspecified_age"] != aggregate["total"]:
        notes.append("Deaths by age plus deaths of unspecified age do not add up to the all-ages total in the file.")
    return {
        "country": _country_entry(iso3, code, name, resolved),
        "year": int(year),
        "sex": (sex or "ALL").upper(),
        "cause": {
            "query": cause,
            "matched": description,
            "icd_list": icd_list,
            "codes_matched": len(codes),
            # A cause built as one row minus another lists the subtracted code with "subtracted": true.
            "top_codes": [
                {"code": c, "deaths": abs(d), **({"subtracted": True} if d < 0 else {})}
                for c, d in codes.most_common(20)
            ],
        },
        "age_format": {
            "codes": aggregate["age_formats"],
            "description": "; ".join(_wmd.AGE_FORMAT_NOTES.get(f, f) for f in aggregate["age_formats"]),
        },
        "age_groups": aggregate["age_groups"],
        "unspecified_age": aggregate["unspecified_age"],
        "total": aggregate["total"],
        "infant": aggregate["infant"],
        "all_causes_total": all_total,
        "share_of_all_deaths": round(aggregate["total"] / all_total, 4) if all_total else None,
        "ill_defined_share": ill_defined,
        "notes": notes,
        "source": wmd_source(
            files=metas, caveats=[*mortality_caveats([iso3], is_mortality=True), *([lumped] if lumped else [])]
        ),
    }


@mcp.tool(annotations=read_only("List the cause codes of a country and year in the WHO Mortality Database"))
async def list_mortality_causes(
    country: WmdCountry,
    year: WmdYear,
    prefix: Annotated[
        str | None,
        Field(description='Keep only the codes that start with this text, for example "I2" or "10".'),
    ] = None,
    limit: Annotated[int, Field(description="Number of codes to return, from 1 to 500.")] = 50,
) -> dict[str, Any]:
    """List the cause codes present for one country and year in the WHO Mortality Database, with their death counts.

    Use it to see which cause list a country-year uses (103, 104 and 10M are detailed ICD-10 codes, 101 is the
    condensed ICD-10 Mortality Tabulation List 1, UE1 is the special list Portugal used for 2004 and 2005, 09B is the
    ICD-9 Basic Tabulation List, 09N the ICD-9 list of some former USSR countries, with chapters CH01 to CH17) and
    which codes you can pass to get_deaths_by_age. ``prefix`` keeps codes that start with it, for example "I2" or
    "10". Codes are sorted by deaths, both sexes and all ages, highest first.

    Example call: list_mortality_causes(country="TJK", year=2019, prefix="I")
    """
    limit = max(1, min(int(limit), 500))
    (iso3, _code, _name), resolved = await resolve_wmd_country(country)
    (iso3, code, name), rows, metas = await load_year(iso3, year)
    icd_list = _wmd.choose_list(rows)
    totals: Counter[str] = Counter()
    for r in rows:
        if r.icd_list == icd_list and (not prefix or r.cause.upper().startswith(prefix.strip().upper())):
            totals[r.cause] += r.deaths[0] or 0
    ranked = totals.most_common()
    names: dict[str, dict[str, Any]] = {}
    note = "Codes in lists 103, 104 and 10M are ICD-10 codes; their names are in the ICD-10 itself."
    if icd_list == "UE1":
        note = "List UE1 is Portugal's special list for 2004 and 2005; Table 10 of WHO's documentation names its codes."
    if icd_list in ("101", "09B", "09N"):
        docs = await _wmd_docs.load(get_files().http)
        names = docs.get(icd_list, {})
        note = (
            f"Names and ICD ranges of list {icd_list} were read from WHO's documentation for the WHO Mortality "
            f"Database ({docs['source']['url']}) on this machine."
        )

    def describe(code: str, deaths: int) -> dict[str, Any]:
        entry = {"code": code, "deaths": deaths}
        if code in names:
            entry["name"] = names[code]["name"]
            ranges = names[code].get("icd10") or names[code].get("icd9")
            if ranges:
                entry["icd_codes"] = ranges
            if names[code].get("btl_items"):
                entry["btl_items"] = names[code]["btl_items"]
        return entry

    caveats = mortality_caveats([iso3], is_mortality=True)
    if not prefix or prefix.strip().upper()[:1] in ("V", "W", "X", "Y"):
        lumped = _external_caveat(rows, icd_list, f"{name} in {int(year)}")
        caveats += [lumped] if lumped else []
    return {
        "country": _country_entry(iso3, code, name, resolved),
        "year": int(year),
        "icd_list": icd_list,
        "lists_present": sorted({r.icd_list for r in rows}),
        "all_causes_code": _wmd.ALL_CAUSES.get(icd_list),
        "total_codes": len(ranked),
        "returned": min(limit, len(ranked)),
        "causes": [describe(c, d) for c, d in ranked[:limit]],
        "note": note,
        "source": wmd_source(files=metas, caveats=caveats),
    }
