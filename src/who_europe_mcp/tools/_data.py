"""Data tools: indicator values as tidy rows, and side-by-side country comparisons."""

from __future__ import annotations

from collections import defaultdict
from typing import Annotated, Any

from pydantic import Field

from who_europe_mcp import _names
from who_europe_mcp._api import WhoEuropeApi, get_api
from who_europe_mcp._http import NotFoundError, SourceError
from who_europe_mcp._source import mortality_caveats, utc_now, who_europe_source
from who_europe_mcp._util import unknown_code_message, year_filter, year_ranges
from who_europe_mcp.mcp import mcp
from who_europe_mcp.tools._params import (
    SEX_VALUES,
    Countries,
    DimensionFilters,
    MeasureCode,
    RegionalAverages,
    Sex,
    SexItem,
    read_only,
)

SEXES = SEX_VALUES
KNOWN_DIMS = {"COUNTRY", "COUNTRY_GRP", "YEAR", "SEX"}
DEFAULT_LIMIT = 100
MAX_LIMIT = 1000
PLACE_FIELDS = ("country", "country_group", "year", "sex")
MORTALITY_WORDS = ("death", "mortality", "dying", "life expectancy")


def _codes(values: list[str] | str | None) -> list[str]:
    if values is None:
        return []
    if isinstance(values, str):
        values = values.split(",")
    return [v.strip().upper() for v in values if v and v.strip()]


async def _resolve_names(api: WhoEuropeApi, values: list[str] | str | None) -> tuple[list[str], list[dict[str, str]]]:
    """Country codes for ``values``, where a value that is no code may be a country name; with what each name became.

    Names are looked up in Unicode CLDR (Russian and Kazakh, shipped with the server) and in WHO/Europe's Russian
    and English names from the Data Warehouse. A value that is neither stays as it is, so that the usual check
    reports it as unknown.
    """
    if values is None:
        return [], []
    raw = values.split(",") if isinstance(values, str) else list(values)
    known = {c.get("code") for c in await api.countries()} | {g.get("code") for g in await api.country_groups()}
    codes: list[str] = []
    resolved: list[dict[str, str]] = []
    tables: list[dict[str, dict[str, str]]] | None = None
    for value in (v.strip() for v in raw if v and v.strip()):
        if value.upper() in known:
            codes.append(value.upper())
            continue
        if tables is None:
            from who_europe_mcp import _wmd

            english = {iso3: entry["wmd_name"] for iso3, entry in _wmd.country_codes().items()}
            tables = [
                _names.shipped_country_names(english),
                _names.who_europe_names(await api.countries("ru"), "RU"),
                _names.who_europe_names(await api.countries(), "EN"),
            ]
        found = _names.resolve_name(value, tables)
        if found is None or found["code"] not in known:
            codes.append(value.upper())
            continue
        codes.append(found["code"])
        resolved.append(found)
    return codes, resolved


async def _check_codes(api: WhoEuropeApi, codes: list[str], *, groups_only: bool = False) -> None:
    groups = {g.get("code") for g in await api.country_groups()}
    countries = set() if groups_only else {c.get("code") for c in await api.countries()}
    known = countries | groups
    for code in codes:
        if code not in known:
            kind = "country group" if groups_only else "country or country group"
            raise NotFoundError(unknown_code_message(kind, code, known) + " Use list_countries to see the codes.")


async def _expand(api: WhoEuropeApi, codes: list[str]) -> list[str]:
    groups = {g.get("code") for g in await api.country_groups()}
    expanded: list[str] = []
    for code in codes:
        if code in groups:
            detail = await api.country_group(code)
            expanded.extend(c.get("code") for c in detail.get("countries", []))
        else:
            expanded.append(code)
    return list(dict.fromkeys(expanded))


def _sex_filter(sex: list[str] | str | None) -> list[str]:
    values = _codes(sex)
    for value in values:
        if value not in SEXES:
            raise SourceError(f"Unknown sex {value!r}. Use MALE, FEMALE or ALL.")
    return values


def _filter_string(
    *, countries: list[str], groups: list[str], years: str | None, sex: list[str], extra: dict[str, Any] | None
) -> str:
    parts = []
    if countries:
        parts.append("COUNTRY:" + ",".join(countries))
    if groups:
        parts.append("COUNTRY_GRP:" + ",".join(groups))
    if years:
        parts.append(f"YEAR:{years}")
    if sex:
        parts.append("SEX:" + ",".join(sex))
    for key, value in (extra or {}).items():
        values = _codes(value) if not isinstance(value, str) else [v.strip() for v in value.split(",") if v.strip()]
        if not key or not values:
            continue
        parts.append(f"{key.strip().upper()}:{','.join(values)}")
    return ";".join(parts)


def _year(value: str | None) -> int | str | None:
    if value and str(value).isdigit():
        return int(value)
    return value or None


def tidy_rows(answer: dict[str, Any]) -> list[dict[str, Any]]:
    """Turn the API's facts into flat rows sorted by place, sex, other dimensions and year."""
    rows = []
    for fact in answer.get("data", []):
        dims = fact.get("dimensions", {})
        value = fact.get("value", {}) or {}
        row: dict[str, Any] = {
            "country": dims.get("COUNTRY") or None,
            "country_group": dims.get("COUNTRY_GRP") or None,
            "year": _year(dims.get("YEAR")),
            "sex": dims.get("SEX") or None,
            "value": value.get("numeric"),
            "display": value.get("display"),
        }
        other = {k: v for k, v in dims.items() if v and k not in KNOWN_DIMS}
        if other:
            row["dimensions"] = other
        rows.append(row)
    rows.sort(
        key=lambda r: (
            r["country"] or "",
            r["country_group"] or "",
            r["sex"] or "",
            sorted((r.get("dimensions") or {}).items()),
            r["year"] if isinstance(r["year"], int) else 0,
        )
    )
    return rows


def shared_fields(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Fields (place, year, sex and other dimensions) that hold one and the same value in every row.

    An answer names them once instead of repeating them in each row; null fields are the usual case. A single row
    keeps all its fields.
    """
    if len(rows) < 2:
        return {}
    first = rows[0]
    same: dict[str, Any] = {f: first[f] for f in PLACE_FIELDS if all(r[f] == first[f] for r in rows)}
    dimensions = {
        key: value
        for key, value in (first.get("dimensions") or {}).items()
        if all((r.get("dimensions") or {}).get(key) == value for r in rows)
    }
    if dimensions:
        same["dimensions"] = dimensions
    return same


def without_shared(row: dict[str, Any], same: dict[str, Any]) -> dict[str, Any]:
    """``row`` without the fields that ``same`` already gives for every row."""
    slim = {key: value for key, value in row.items() if key not in same or key == "dimensions"}
    rest = {k: v for k, v in (row.get("dimensions") or {}).items() if k not in same.get("dimensions", {})}
    slim.pop("dimensions", None)
    if rest:
        slim["dimensions"] = rest
    return slim


def _coverage(rows: list[dict[str, Any]], key: str, requested: list[str]) -> tuple[dict[str, list[str]], list[str]]:
    years: dict[str, set[int]] = defaultdict(set)
    for row in rows:
        if row[key] and isinstance(row["year"], int) and row["value"] is not None:
            years[row[key]].add(row["year"])
    coverage = {code: year_ranges(years[code]) for code in sorted(years)}
    missing = [code for code in requested if code not in years]
    return coverage, missing


def _is_mortality(answer: dict[str, Any]) -> bool:
    name = f"{answer.get('short_name', '')} {answer.get('full_name', '')}".lower()
    return str(answer.get("code", "")).upper().startswith("HFAMDB") or any(w in name for w in MORTALITY_WORDS)


async def _fetch(
    api: WhoEuropeApi,
    measure_code: str,
    *,
    countries: list[str],
    groups: list[str],
    years: str | None,
    sex: list[str],
    extra: dict[str, Any] | None,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[str]]:
    """Fetch country rows and regional-average rows (two requests when both are asked for)."""
    answers, rows, urls = [], [], []
    plans = []
    if countries or not groups:
        plans.append({"countries": countries, "groups": []})
    if groups:
        plans.append({"countries": [], "groups": groups})
    for plan in plans:
        filter_ = _filter_string(years=years, sex=sex, extra=extra, **plan)
        answer, url = await api.measure(measure_code, output="data,data_sets", filter_=filter_ or None)
        part = tidy_rows(answer)
        if not plan["groups"]:
            part = [r for r in part if r["country"]]
        answers.append(answer)
        rows.extend(part)
        urls.append(url)
    return answers[0], rows, urls


@mcp.tool(annotations=read_only("Get the values of a WHO/Europe indicator"))
async def get_measure_data(
    measure_code: MeasureCode,
    countries: Countries = None,
    regional_averages: RegionalAverages = None,
    years: Annotated[
        str | int | None,
        Field(
            description='Years as "2019", "2000-2019" or "1990,2000-2005"; a single year may be a number. Leave it '
            "out for every year."
        ),
    ] = None,
    sex: Annotated[
        list[SexItem] | None,
        Field(description='Any of MALE, FEMALE and ALL, for example ["ALL"]. Leave it out for every sex.'),
    ] = None,
    dimension_filters: DimensionFilters = None,
    limit: Annotated[int, Field(description="Number of rows to return, from 1 to 1000.")] = DEFAULT_LIMIT,
    offset: Annotated[int, Field(description="Number of rows to skip, for reading on after a first answer.")] = 0,
) -> dict[str, Any]:
    """Get the values of one WHO/Europe indicator as tidy rows, with explicit coverage and gaps.

    - ``countries``: country codes (KAZ, UZB) or group codes, which expand to the member countries (CARINFONET is
      the five Central Asian countries). Leave empty to get every country.
    - ``regional_averages``: group codes whose WHO/Europe averages you want, for example ["WHO_EURO"].
    - ``years``: "2019", "2000-2019" or "1990,2000-2005"; a single year may also be given as a number.
    - ``sex``: any of MALE, FEMALE, ALL.
    - ``dimension_filters``: other dimensions by code, for example {"AGE_GRP_LIST": "TOTAL"}; get_measure_metadata
      lists a measure's dimensions.

    Rows are sorted and paginated with ``limit`` (default 100, at most 1000) and ``offset``. ``total_rows`` says how
    many rows match, ``has_more`` says if rows remain, and ``note`` then says how to narrow the request or read on.
    A field that holds the same value in every matching row (often ``country_group``, ``sex`` or a dimension) is
    given once in ``same_in_every_row`` and left out of the rows. ``coverage`` gives the years with data for each
    country or group over all rows (not only this page), and ``without_data`` lists requested countries or groups
    that returned nothing, so a gap is never silent. For deaths by age group, which this API does not publish, use
    get_deaths_by_age.

    Example call: get_measure_data(measure_code="HFAMDB_98", countries=["CARINFONET"], years="2015-2019", sex=["ALL"])
    """
    limit = max(1, min(int(limit), MAX_LIMIT))
    offset = max(0, int(offset))
    api = get_api()
    retrieved_at = utc_now()
    country_codes, resolved = await _resolve_names(api, countries)
    group_codes = _codes(regional_averages)
    await _check_codes(api, country_codes)
    await _check_codes(api, group_codes, groups_only=True)
    years_spec = year_filter(years)
    sexes = _sex_filter(sex)

    answer, rows, urls = await _fetch(
        api,
        measure_code,
        countries=country_codes,
        groups=group_codes,
        years=years_spec,
        sex=sexes,
        extra=dimension_filters,
    )
    expanded = await _expand(api, country_codes) if country_codes else []
    country_coverage, countries_missing = _coverage(rows, "country", expanded)
    group_coverage, groups_missing = _coverage(rows, "country_group", group_codes)
    same = shared_fields(rows)
    page = [without_shared(row, same) for row in rows[offset : offset + limit]]
    has_more = offset + len(page) < len(rows)
    note = None
    if has_more:
        note = (
            f"{len(rows):,} rows match and this answer holds rows {offset + 1} to {offset + len(page)}. Narrow the "
            "request with countries, years, sex or dimension_filters, or read the next rows with "
            f"offset={offset + len(page)} (limit may be up to {MAX_LIMIT})."
        )
    data_sets = answer.get("data_sets", [])
    caveat_codes = country_codes + group_codes + [r["country"] or r["country_group"] or "" for r in rows]
    return {
        "measure": {
            "code": answer.get("code"),
            "short_name": answer.get("short_name"),
            "full_name": answer.get("full_name"),
        },
        "filters": {
            "countries": country_codes,
            "regional_averages": group_codes,
            "years": years_spec,
            "sex": sexes,
            "dimension_filters": dimension_filters or {},
        },
        "total_rows": len(rows),
        "offset": offset,
        "returned": len(page),
        "has_more": has_more,
        "note": note,
        "same_in_every_row": same,
        "rows": page,
        "coverage": {"countries": country_coverage, "regional_averages": group_coverage},
        "without_data": {"countries": countries_missing, "regional_averages": groups_missing},
        **({"resolved_names": resolved} if resolved else {}),
        "source": who_europe_source(
            request_url=" ; ".join(urls),
            retrieved_at=retrieved_at,
            api_version=await api.version(),
            title=answer.get("full_name"),
            data_set=data_sets[0].get("full_name") if data_sets else None,
            data_updated_on=answer.get("data_updated_on"),
            caveats=mortality_caveats(caveat_codes, is_mortality=_is_mortality(answer)),
        ),
    }


@mcp.tool(annotations=read_only("Compare countries on a WHO/Europe indicator"))
async def compare_countries(
    measure_code: MeasureCode,
    countries: Annotated[
        list[str],
        Field(
            description="Country codes such as KAZ or UZB, or group codes such as CARINFONET, which expand to their "
            "member countries. list_countries shows the codes."
        ),
    ],
    year: Annotated[int, Field(description="Year to compare, for example 2019.")],
    sex: Annotated[
        Sex | None,
        Field(description="MALE, FEMALE or ALL, which is the default. Pass null to rank every sex the measure has."),
    ] = "ALL",
    regional_averages: RegionalAverages = None,
    dimension_filters: DimensionFilters = None,
    years_back: Annotated[
        int,
        Field(description="How many earlier years to search when a country has no value for the year, from 0 to 30."),
    ] = 10,
) -> dict[str, Any]:
    """Compare one indicator across countries for one year, ranked from highest to lowest value.

    When a country has no value for ``year``, its most recent earlier value within ``years_back`` years is used and
    ``year_used`` shows which year that is. Countries with nothing in that window are listed in ``without_data``.
    Group codes in ``countries`` expand to their members; ``regional_averages`` (for example ["WHO_EURO"]) adds the
    WHO/Europe average of each group. Prefer age-standardised measures (names starting with "SDR") when you compare
    countries with different age structures.

    Example call: compare_countries(measure_code="HFAMDB_113", countries=["CARINFONET"], year=2019,
    regional_averages=["WHO_EURO"])
    """
    if not countries:
        raise SourceError("Give at least one country or group code in countries.")
    years_back = max(0, min(int(years_back), 30))
    api = get_api()
    retrieved_at = utc_now()
    country_codes, resolved = await _resolve_names(api, countries)
    group_codes = _codes(regional_averages)
    await _check_codes(api, country_codes)
    await _check_codes(api, group_codes, groups_only=True)
    sexes = _sex_filter(sex)
    window = f"{int(year) - years_back}-{int(year)}" if years_back else str(int(year))

    answer, rows, urls = await _fetch(
        api, measure_code, countries=country_codes, groups=group_codes, years=window, sex=sexes, extra=dimension_filters
    )
    if not rows and sexes:
        answer, rows, urls = await _fetch(
            api,
            measure_code,
            countries=country_codes,
            groups=group_codes,
            years=window,
            sex=[],
            extra=dimension_filters,
        )
        sexes = []

    best: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in rows:
        if row["value"] is None or not isinstance(row["year"], int):
            continue
        place = row["country"] or row["country_group"] or ""
        variant = str(sorted((row.get("dimensions") or {}).items()))
        key = (place, row["sex"] or "", variant)
        if key not in best or row["year"] > best[key]["year"]:
            best[key] = row
    ranked = sorted(best.values(), key=lambda r: r["value"], reverse=True)
    entries = [
        {
            "place": r["country"] or r["country_group"],
            "is_regional_average": r["country"] is None,
            "sex": r["sex"],
            "value": r["value"],
            "display": r["display"],
            "year_used": r["year"],
            "is_requested_year": r["year"] == int(year),
            **({"dimensions": r["dimensions"]} if r.get("dimensions") else {}),
        }
        for r in ranked
    ]
    expanded = await _expand(api, country_codes)
    present = {e["place"] for e in entries}
    data_sets = answer.get("data_sets", [])
    return {
        "measure": {
            "code": answer.get("code"),
            "short_name": answer.get("short_name"),
            "full_name": answer.get("full_name"),
        },
        "year": int(year),
        "sex": sexes,
        "ranking": entries,
        "without_data": [c for c in expanded + group_codes if c not in present],
        **({"resolved_names": resolved} if resolved else {}),
        "source": who_europe_source(
            request_url=" ; ".join(urls),
            retrieved_at=retrieved_at,
            api_version=await api.version(),
            title=answer.get("full_name"),
            data_set=data_sets[0].get("full_name") if data_sets else None,
            data_updated_on=answer.get("data_updated_on"),
            caveats=mortality_caveats(country_codes + group_codes + list(present), is_mortality=_is_mortality(answer)),
        ),
    }
