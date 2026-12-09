"""Catalogue tools: data sets, measure search, measure metadata, countries and groups."""

from __future__ import annotations

import re
from typing import Annotated, Any

from pydantic import Field

from who_europe_mcp._api import get_api
from who_europe_mcp._http import NotFoundError, SourceError
from who_europe_mcp._source import utc_now, who_europe_source
from who_europe_mcp._util import strip_html, unknown_code_message
from who_europe_mcp.mcp import mcp
from who_europe_mcp.tools._params import MeasureCode, read_only

_WORD = re.compile(r"[a-z0-9]+")
_CODE = re.compile(r"^[A-Za-z0-9]+_[A-Za-z0-9_]+$")
MAX_LIMIT = 100


def _words(text: str) -> list[str]:
    """Lower-case words with British and American spellings folded together (haemorrhage, tumour)."""
    text = text.lower().replace("ae", "e").replace("oe", "e").replace("tumour", "tumor")
    return _WORD.findall(text)


def _hits(query_words: list[str], text_words: list[str]) -> int:
    return sum(1 for w in query_words if any(t == w or (len(w) >= 3 and t.startswith(w)) for t in text_words))


def _summary(measure: dict[str, Any]) -> dict[str, Any]:
    return {
        "code": measure.get("code"),
        "short_name": measure.get("short_name"),
        "full_name": measure.get("full_name"),
        "data_updated_on": measure.get("data_updated_on"),
    }


def rank_measures(query: str, measures: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str]:
    """Rank measures for a query; return them with the match mode ("code", "all_words" or "some_words")."""
    q = query.strip()
    if _CODE.match(q):
        exact = [m for m in measures if str(m.get("code", "")).upper() == q.upper()]
        if exact:
            return exact, "code"
    q_words = _words(q)
    scored = []
    for m in measures:
        all_words = _words(f"{m.get('code', '')} {m.get('short_name', '')} {m.get('full_name', '')}")
        matched = _hits(q_words, all_words)
        if matched:
            in_short = _hits(q_words, _words(str(m.get("short_name", ""))))
            scored.append((matched, in_short, -len(str(m.get("full_name", ""))), m))
    complete = [s for s in scored if s[0] == len(q_words)]
    pool = complete or scored
    pool.sort(key=lambda s: s[:3], reverse=True)
    return [s[3] for s in pool], ("all_words" if complete else "some_words")


@mcp.tool(annotations=read_only("List WHO/Europe data sets"))
async def list_datasets() -> dict[str, Any]:
    """List the data sets of the WHO/Europe Data Warehouse with their codes and last update dates.

    Use this first to find a data set code, for example HFAMDB (European mortality database: deaths and death
    rates by cause, sex and broad age band) or HFA (European Health for All database). Pass the code to
    search_measures to look inside one data set.

    Example call: list_datasets()
    """
    api = get_api()
    data_sets = await api.data_sets()
    rows = [
        {
            "code": d.get("code"),
            "short_name": d.get("short_name"),
            "full_name": d.get("full_name"),
            "data_updated_on": d.get("data_updated_on"),
        }
        for d in data_sets
    ]
    return {
        "data_sets": rows,
        "count": len(rows),
        "source": who_europe_source(
            request_url=api.url("/data_sets"),
            retrieved_at=api.retrieved_at("data_sets"),
            api_version=await api.version(),
        ),
    }


@mcp.tool(annotations=read_only("Search WHO/Europe indicators"))
async def search_measures(
    query: Annotated[str, Field(description="Words from the indicator name, or a measure code such as HFAMDB_98.")],
    data_set: Annotated[
        str | None,
        Field(
            description="Code of the data set to search in, for example HFAMDB. list_datasets shows the codes. "
            "Leave it out to search every data set."
        ),
    ] = None,
    limit: Annotated[int, Field(description="Number of matches to return, from 1 to 100.")] = 20,
) -> dict[str, Any]:
    """Find WHO/Europe indicators ("measures") by keywords or by code.

    The API has no search endpoint, so this searches a locally cached list of measure names (refreshed daily).
    Every query word must appear in a measure's code or name, and British and American spellings count as the
    same word (ischaemic and ischemic). If no measure matches all words, the best partial matches are returned
    and ``match_mode`` is "some_words". Restrict the search to one data set with ``data_set`` (for example
    "HFAMDB" for the European mortality database). ``limit`` is capped at 100; ``total_matches`` tells you how
    many exist.

    Example call: search_measures(query="ischaemic heart disease deaths", data_set="HFAMDB")
    """
    if not query or not query.strip():
        raise SourceError("The query is empty. Give a few words from the indicator name or a measure code.")
    limit = max(1, min(int(limit), MAX_LIMIT))
    api = get_api()
    data_set_name = data_updated_on = None
    if data_set:
        ds = await api.data_set(data_set)
        measures = ds.get("measures", [])
        request_url = api.url(f"/data_sets/{data_set.upper()}")
        retrieved_at = api.retrieved_at(f"data_set_{data_set.upper()}")
        data_set_name = ds.get("full_name")
        data_updated_on = ds.get("data_updated_on")
    else:
        measures = await api.all_measures()
        request_url = api.url("/measures")
        retrieved_at = api.retrieved_at("measures_all")

    ranked, mode = rank_measures(query, measures)
    note = None
    if not ranked:
        note = "Nothing matched. Try fewer words, another spelling, or list_datasets to pick a data set."
    elif mode == "some_words":
        note = "No measure matched every word; these match some of them. Try fewer or different words."
    return {
        "query": query.strip(),
        "data_set": data_set.upper() if data_set else None,
        "match_mode": mode,
        "total_matches": len(ranked),
        "returned": min(limit, len(ranked)),
        "matches": [_summary(m) for m in ranked[:limit]],
        "note": note,
        "source": who_europe_source(
            request_url=request_url,
            retrieved_at=retrieved_at,
            api_version=await api.version(),
            data_set=data_set_name,
            data_updated_on=data_updated_on,
        ),
    }


def _metadata_value(value: Any) -> Any:
    if isinstance(value, dict):
        return value.get("label") or value.get("code")
    if isinstance(value, str):
        return strip_html(value)
    return value


BOUNDS_NOTE = (
    "The API gives the first and last value of this dimension for the measure as a whole. A single country may hold "
    "fewer of them; get_measure_data lists the years with data for each country in `coverage`."
)


def _dimension(dim: dict[str, Any]) -> dict[str, Any]:
    """One dimension of a measure: its bounds when the API gives a range, otherwise the values that have data."""
    entry: dict[str, Any] = {"label": dim.get("label")}
    if "lower_bound" in dim or "upper_bound" in dim:
        entry |= {"lower_bound": dim.get("lower_bound"), "upper_bound": dim.get("upper_bound"), "note": BOUNDS_NOTE}
        return entry
    present = [v for v in dim.get("values", []) if v.get("present")]
    if dim.get("data_type") == "country_ref":
        entry["values"] = [v.get("code") for v in present]
    else:
        entry["values"] = [{"code": v.get("code"), "label": v.get("label") or v.get("short_name")} for v in present]
    return entry


@mcp.tool(annotations=read_only("Describe a WHO/Europe indicator"))
async def get_measure_metadata(measure_code: MeasureCode) -> dict[str, Any]:
    """Describe one WHO/Europe indicator: unit, definition notes, data sets, countries with data and the year range.

    ``dimensions`` lists the values that have data: ``COUNTRY`` as country codes, ``COUNTRY_GRP`` as the country
    groups with regional averages, and the other dimensions as codes with labels. For ``YEAR`` the API gives only
    ``lower_bound`` and ``upper_bound``, the first and last year of the measure over all countries, so a single
    country may have fewer years; get_measure_data shows the years with data for each country. Read ``notes`` before
    you interpret the numbers; they hold WHO/Europe's own definitions and warnings.

    Example call: get_measure_metadata(measure_code="HFAMDB_113")
    """
    api = get_api()
    retrieved_at = utc_now()
    answer, url = await api.measure(measure_code, output="metadata,notes,data_sets,dimensions,classifications")
    metadata = [
        {"code": m.get("code"), "label": m.get("label"), "value": _metadata_value(m.get("value"))}
        for m in answer.get("metadata", [])
        if m.get("value") not in (None, "", {})
    ]
    unit = next((m["value"] for m in metadata if m["code"] == "UNIT_TYPE"), None)
    notes = [
        strip_html(v.get("value"))
        for note in answer.get("notes", [])
        for v in note.get("values", [])
        if strip_html(v.get("value"))
    ]
    dimensions = {d.get("code"): _dimension(d) for d in answer.get("dimensions", []) if not d.get("is_obsolete")}
    data_sets = [{"code": d.get("code"), "full_name": d.get("full_name")} for d in answer.get("data_sets", [])]
    classification = [
        v.get("label") for c in answer.get("classifications", []) for v in c.get("values", []) if v.get("label")
    ]
    return {
        "code": answer.get("code"),
        "short_name": answer.get("short_name"),
        "full_name": answer.get("full_name"),
        "unit": unit,
        "data_sets": data_sets,
        "classification": sorted(set(classification)),
        "dimensions": dimensions,
        "notes": notes,
        "metadata": metadata,
        "data_updated_on": answer.get("data_updated_on"),
        "source": who_europe_source(
            request_url=url,
            retrieved_at=retrieved_at,
            api_version=await api.version(),
            title=answer.get("full_name"),
            data_set=data_sets[0]["full_name"] if data_sets else None,
            data_updated_on=answer.get("data_updated_on"),
        ),
    }


@mcp.tool(annotations=read_only("List WHO/Europe countries and country groups"))
async def list_countries(
    group: Annotated[
        str | None,
        Field(
            description="Group code whose member countries are wanted, for example CARINFONET or WHO_EURO. Leave it "
            "out to list every country and every group."
        ),
    ] = None,
) -> dict[str, Any]:
    """List the countries and country groups of the WHO/Europe Data Warehouse, or the members of one group.

    Group codes include WHO_EURO (WHO European Region, 53 Member States), EU_MEMBERS, CIS and CARINFONET (the
    Central Asian Republics Information Network: Kazakhstan, Kyrgyzstan, Tajikistan, Turkmenistan and Uzbekistan).
    Country and group codes can be passed to get_measure_data; a group code in ``countries`` expands to its members,
    and a group code in ``regional_averages`` returns WHO/Europe's average for the group.

    Example calls: list_countries(), list_countries(group="CARINFONET")
    """
    api = get_api()
    version = await api.version()
    if group:
        groups = await api.country_groups()
        codes = {g.get("code") for g in groups}
        if group.upper() not in codes:
            raise NotFoundError(unknown_code_message("country group", group, codes))
        detail = await api.country_group(group)
        members = [
            {"code": c.get("code"), "iso2": c.get("iso2"), "short_name": c.get("short_name")}
            for c in detail.get("countries", [])
        ]
        return {
            "group": {"code": detail.get("code"), "short_name": detail.get("short_name"), "type": detail.get("type")},
            "countries": members,
            "count": len(members),
            "source": who_europe_source(
                request_url=api.url(f"/country_groups/{group.upper()}"),
                retrieved_at=api.retrieved_at(f"country_group_{group.upper()}"),
                api_version=version,
            ),
        }
    countries = [
        {"code": c.get("code"), "iso2": c.get("iso2"), "short_name": c.get("short_name")} for c in await api.countries()
    ]
    groups = [
        {"code": g.get("code"), "short_name": g.get("short_name"), "type": g.get("type")}
        for g in await api.country_groups()
    ]
    return {
        "countries": countries,
        "country_groups": groups,
        "source": who_europe_source(
            request_url=f"{api.url('/countries')} ; {api.url('/country_groups')}",
            retrieved_at=api.retrieved_at("countries", "country_groups"),
            api_version=version,
        ),
    }
