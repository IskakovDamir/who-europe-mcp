"""Catalogue tools: data sets, measure search, measure metadata, countries and groups."""

from __future__ import annotations

import re
from typing import Annotated, Any

from pydantic import Field

from who_europe_mcp import _names
from who_europe_mcp._api import get_api, lang_key
from who_europe_mcp._http import NotFoundError, SourceError
from who_europe_mcp._source import utc_now, who_europe_source
from who_europe_mcp._util import strip_html, unknown_code_message
from who_europe_mcp.mcp import mcp
from who_europe_mcp.tools._params import Language, MeasureCode, check_language, read_only

_WORD = re.compile(r"[a-z0-9\u0430-\u044f]+")
_CODE = re.compile(r"^[A-Za-z0-9]+_[A-Za-z0-9_]+$")
MAX_LIMIT = 100
HFAMDB_NOT_IN_RUSSIAN = (
    "WHO/Europe's API has no Russian version of the names and notes of HFA-MDB measures (codes HFAMDB_), so they "
    "are given in English. Measures of the other data sets, such as HFA, have Russian names."
)
TRUNCATED_NOTE = (
    "WHO/Europe's Russian full name of this measure lacks its first letter, so the Russian short name is given as "
    "full_name. The name as the API gives it is in api_full_name."
)


def _words(text: str) -> list[str]:
    """Lower-case words with British and American spellings folded together (haemorrhage, tumour).

    Russian words are read with Latin look-alike letters replaced and ё read as е, since WHO/Europe's Russian
    labels hold such letters ("чиcленноcть" with a Latin c).
    """
    text = _names.fix_lookalikes(text).lower().replace("ё", "е")
    text = text.replace("ae", "e").replace("oe", "e").replace("tumour", "tumor")
    return _WORD.findall(text)


def _hits(query_words: list[str], text_words: list[str]) -> int:
    return sum(
        1
        for w in query_words
        if any(t == w or (len(w) >= 3 and t.startswith(w)) or _names.word_matches(w, t) for t in text_words)
    )


def russian_names(measure: dict[str, Any]) -> dict[str, Any]:
    """A Russian measure with its full name fixed where WHO/Europe's label lost its first letter.

    On 2026-12-21 this was the case for HFA_221 to HFA_235 ("Ронхит" for "Бронхит", "Олезни" for "Болезни"), whose
    short names are intact. The short name is used when the first word of the full name is not among its words.
    """
    full, short = str(measure.get("full_name") or ""), str(measure.get("short_name") or "")
    first = _words(full)[:1]
    if not first or not _names.has_cyrillic(full) or not short or first[0] in _words(short):
        return measure
    if not any(len(w) > len(first[0]) and w.endswith(first[0]) for w in _words(short)):
        return measure
    return {**measure, "full_name": short, "api_full_name": full, "name_note": TRUNCATED_NOTE}


def _summary(measure: dict[str, Any]) -> dict[str, Any]:
    entry = {
        "code": measure.get("code"),
        "short_name": measure.get("short_name"),
        "full_name": measure.get("full_name"),
        "data_updated_on": measure.get("data_updated_on"),
    }
    for key in ("api_full_name", "name_note"):
        if key in measure:
            entry[key] = measure[key]
    return entry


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
async def list_datasets(language: Language = "en") -> dict[str, Any]:
    """List the data sets of the WHO/Europe Data Warehouse with their codes and last update dates.

    Use this first to find a data set code, for example HFAMDB (European mortality database: deaths and death
    rates by cause, sex and broad age band) or HFA (European Health for All database). Pass the code to
    search_measures to look inside one data set.

    With ``language="ru"`` the names come in Russian, as WHO/Europe's API serves them with lang=RU.

    Example call: list_datasets()
    """
    lang = check_language(language)
    api = get_api()
    data_sets = await api.data_sets(lang)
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
        **({"language": lang} if lang != "en" else {}),
        "source": who_europe_source(
            request_url=api.url("/data_sets", _lang_query(lang)),
            retrieved_at=api.retrieved_at(lang_key("data_sets", lang)),
            api_version=await api.version(),
        ),
    }


def _lang_query(lang: str) -> dict[str, str] | None:
    return {"lang": "RU"} if lang == "ru" else None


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
    language: Language = "en",
) -> dict[str, Any]:
    """Find WHO/Europe indicators ("measures") by keywords or by code.

    The API has no search endpoint, so this searches a locally cached list of measure names (refreshed daily).
    Every query word must appear in a measure's code or name, and British and American spellings count as the
    same word (ischaemic and ischemic). If no measure matches all words, the best partial matches are returned
    and ``match_mode`` is "some_words". Restrict the search to one data set with ``data_set`` (for example
    "HFAMDB" for the European mortality database). ``limit`` is capped at 100; ``total_matches`` tells you how
    many exist.

    With ``language="ru"`` the search runs on WHO/Europe's Russian names, and Latin letters that look like Cyrillic
    ones are read as Cyrillic on both sides. HFA-MDB measures have no Russian names, so a common Russian cause name
    in the query (ишемическая болезнь сердца, инсульт, туберкулез, ДТП and others) is also searched with its
    English words, in either language; ``query_resolved`` says what it was searched as. A query that names two
    different causes is refused instead of guessing one.

    Example call: search_measures(query="ischaemic heart disease deaths", data_set="HFAMDB")
    """
    if not query or not query.strip():
        raise SourceError("The query is empty. Give a few words from the indicator name or a measure code.")
    lang = check_language(language)
    limit = max(1, min(int(limit), MAX_LIMIT))
    api = get_api()
    data_set_name = data_updated_on = None
    if data_set:
        ds = await api.data_set(data_set, lang)
        measures = ds.get("measures", [])
        request_url = api.url(f"/data_sets/{data_set.upper()}", _lang_query(lang))
        retrieved_at = api.retrieved_at(lang_key(f"data_set_{data_set.upper()}", lang))
        data_set_name = ds.get("full_name")
        data_updated_on = ds.get("data_updated_on")
    else:
        measures = await api.all_measures(lang)
        request_url = api.url("/measures", _lang_query(lang))
        retrieved_at = api.retrieved_at(lang_key("measures_all", lang))
    if lang == "ru":
        measures = [russian_names(m) for m in measures]

    ranked, mode = rank_measures(query, measures)
    cause = _names.find_cause(query)
    if cause:
        by_cause, cause_mode = rank_measures(cause["searched_as"], measures)
        if by_cause and cause_mode == "all_words":
            seen = {m.get("code") for m in ranked} if mode in ("all_words", "code") else set()
            extra = [m for m in by_cause if m.get("code") not in seen]
            ranked = (ranked + extra) if mode in ("all_words", "code") else (extra + ranked)
            mode = mode if mode in ("all_words", "code") else "cause_name"
    note = None
    if not ranked:
        note = "Nothing matched. Try fewer words, another spelling, or list_datasets to pick a data set."
    elif mode == "some_words":
        note = "No measure matched every word; these match some of them. Try fewer or different words."
    if lang == "en" and _names.has_cyrillic(query) and not cause:
        note = (note or "") + " The query is in Russian; pass language='ru' to search WHO/Europe's Russian names."
    language_note = None
    returned = ranked[:limit]
    if lang == "ru" and (
        any(str(m.get("code", "")).startswith("HFAMDB_") for m in returned) or (data_set or "").upper() == "HFAMDB"
    ):
        language_note = HFAMDB_NOT_IN_RUSSIAN
    return {
        "query": query.strip(),
        "data_set": data_set.upper() if data_set else None,
        "match_mode": mode,
        "total_matches": len(ranked),
        "returned": len(returned),
        "matches": [_summary(m) for m in returned],
        "note": note.strip() if note else None,
        **({"language": lang} if lang != "en" else {}),
        **({"language_note": language_note} if language_note else {}),
        **({"query_resolved": cause} if cause else {}),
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
async def get_measure_metadata(measure_code: MeasureCode, language: Language = "en") -> dict[str, Any]:
    """Describe one WHO/Europe indicator: unit, definition notes, data sets, countries with data and the year range.

    ``dimensions`` lists the values that have data: ``COUNTRY`` as country codes, ``COUNTRY_GRP`` as the country
    groups with regional averages, and the other dimensions as codes with labels. For ``YEAR`` the API gives only
    ``lower_bound`` and ``upper_bound``, the first and last year of the measure over all countries, so a single
    country may have fewer years; get_measure_data shows the years with data for each country. Read ``notes`` before
    you interpret the numbers; they hold WHO/Europe's own definitions and warnings. With ``language="ru"`` names,
    labels and notes come in Russian where WHO/Europe has them; HFA-MDB names and notes have no Russian version.

    Example call: get_measure_metadata(measure_code="HFAMDB_113")
    """
    lang = check_language(language)
    api = get_api()
    retrieved_at = utc_now()
    answer, url = await api.measure(
        measure_code, output="metadata,notes,data_sets,dimensions,classifications", lang=lang
    )
    if lang == "ru":
        answer = russian_names(answer)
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
    extra: dict[str, Any] = {}
    if lang != "en":
        extra["language"] = lang
        if str(answer.get("code", "")).startswith("HFAMDB_"):
            extra["language_note"] = HFAMDB_NOT_IN_RUSSIAN
        for key in ("api_full_name", "name_note"):
            if key in answer:
                extra[key] = answer[key]
    return {
        "code": answer.get("code"),
        "short_name": answer.get("short_name"),
        "full_name": answer.get("full_name"),
        **extra,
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
    language: Language = "en",
) -> dict[str, Any]:
    """List the countries and country groups of the WHO/Europe Data Warehouse, or the members of one group.

    Group codes include WHO_EURO (WHO European Region, 53 Member States), EU_MEMBERS, CIS and CARINFONET (the
    Central Asian Republics Information Network: Kazakhstan, Kyrgyzstan, Tajikistan, Turkmenistan and Uzbekistan).
    Country and group codes can be passed to get_measure_data; a group code in ``countries`` expands to its members,
    and a group code in ``regional_averages`` returns WHO/Europe's average for the group.

    With ``language="ru"`` the names come in Russian, as WHO/Europe writes them (Кыргызстан, Российская Федерация).

    Example calls: list_countries(), list_countries(group="CARINFONET")
    """
    lang = check_language(language)
    api = get_api()
    version = await api.version()
    if group:
        groups = await api.country_groups(lang)
        codes = {g.get("code") for g in groups}
        if group.upper() not in codes:
            raise NotFoundError(unknown_code_message("country group", group, codes))
        detail = await api.country_group(group, lang)
        members = [
            {"code": c.get("code"), "iso2": c.get("iso2"), "short_name": c.get("short_name")}
            for c in detail.get("countries", [])
        ]
        return {
            "group": {"code": detail.get("code"), "short_name": detail.get("short_name"), "type": detail.get("type")},
            "countries": members,
            "count": len(members),
            **({"language": lang} if lang != "en" else {}),
            "source": who_europe_source(
                request_url=api.url(f"/country_groups/{group.upper()}", _lang_query(lang)),
                retrieved_at=api.retrieved_at(lang_key(f"country_group_{group.upper()}", lang)),
                api_version=version,
            ),
        }
    countries = [
        {"code": c.get("code"), "iso2": c.get("iso2"), "short_name": c.get("short_name")}
        for c in await api.countries(lang)
    ]
    groups = [
        {"code": g.get("code"), "short_name": g.get("short_name"), "type": g.get("type")}
        for g in await api.country_groups(lang)
    ]
    return {
        "countries": countries,
        "country_groups": groups,
        **({"language": lang} if lang != "en" else {}),
        "source": who_europe_source(
            request_url=f"{api.url('/countries', _lang_query(lang))} ; {api.url('/country_groups', _lang_query(lang))}",
            retrieved_at=api.retrieved_at(lang_key("countries", lang), lang_key("country_groups", lang)),
            api_version=version,
        ),
    }
