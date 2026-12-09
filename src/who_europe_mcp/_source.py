"""The ``source`` block that every tool response carries."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

GATEWAY_URL = "https://gateway.euro.who.int"
WHO_LICENCE = (
    "WHO material is published under CC BY-NC-SA 3.0 IGO unless stated otherwise; "
    "see https://www.who.int/about/policies/publishing/copyright"
)
# WHO/Europe's note on under-registration names three regions and no countries: "the central Asian republics, the
# Caucasus countries and some countries in the Balkans region". The codes below are the five Central Asian republics
# (the members of WHO/Europe's group CARINFONET), the three Caucasus countries, and the members of WHO/Europe's
# country group WESTERN_BALKANS as the Data Warehouse listed them on 2026-12-09 (RS-XKX is its code for Kosovo).
# SCG is the former Serbia and Montenegro in the raw files. The group codes stand for a request by group.
UNDER_REGISTRATION_NOTE_CODES = frozenset(
    {"KAZ", "KGZ", "TJK", "TKM", "UZB", "CARINFONET", "CENTRAL_ASIA"}
    | {"ARM", "AZE", "GEO"}
    | {"ALB", "BIH", "MNE", "MKD", "SRB", "RS-XKX", "SCG", "WESTERN_BALKANS"}
)
UNDER_REGISTRATION_CAVEAT = (
    'WHO/Europe notes that "Mortality rates for some countries may be biased due to the under-registration of '
    "death cases, particularly in the central Asian republics, the Caucasus countries and some countries in the "
    'Balkans region" (measure note on HFAMDB_113). The note names regions and no countries. This server attaches it '
    "to the five Central Asian republics, to Armenia, Azerbaijan and Georgia, and to the members of WHO/Europe's "
    "Western Balkans country group. Low death counts or rates for these countries may reflect incomplete "
    "registration of deaths."
)


def utc_now() -> str:
    """Return the current UTC time as an ISO 8601 string with seconds precision."""
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def iso_time(epoch: float) -> str:
    """Format seconds since the epoch as an ISO 8601 UTC string with seconds precision."""
    return datetime.fromtimestamp(epoch, UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def accessed_date(iso: str) -> str:
    """Format an ISO timestamp as a citation access date, for example "8 December 2026"."""
    moment = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return f"{moment.day} {moment.strftime('%B %Y')}"


def who_europe_source(
    *,
    request_url: str,
    retrieved_at: str,
    api_version: str | None,
    title: str | None = None,
    data_set: str | None = None,
    data_updated_on: str | None = None,
    caveats: Iterable[str] = (),
) -> dict[str, Any]:
    """Build the ``source`` block for a WHO/Europe Data Warehouse response."""
    database = data_set or "WHO/Europe Data Warehouse"
    quoted_title = f'"{title}." ' if title else ""
    citation = (
        f"WHO Regional Office for Europe. {quoted_title}{database}. Web. {accessed_date(retrieved_at)}. {GATEWAY_URL}"
    )
    return {
        "publisher": "WHO Regional Office for Europe",
        "dataset": database,
        "request_url": request_url,
        "gateway_url": GATEWAY_URL,
        "api_version": api_version,
        "data_updated_on": data_updated_on,
        "retrieved_at": retrieved_at,
        "citation": citation,
        "licence": WHO_LICENCE,
        "caveats": list(caveats),
    }


def mortality_caveats(codes: Iterable[str], *, is_mortality: bool) -> list[str]:
    """Return the caveats that apply to mortality data for the given country or group codes."""
    if is_mortality and UNDER_REGISTRATION_NOTE_CODES.intersection(code.upper() for code in codes):
        return [UNDER_REGISTRATION_CAVEAT]
    return []


WMD_PAGE = "https://www.who.int/data/data-collection-tools/who-mortality-database"
WMD_TERMS = (
    "WHO's conditions for the WHO Mortality Database files (documentation, section on use of the data): "
    "acknowledge WHO as the source; credit analyses, interpretations and conclusions to their author, since WHO is "
    "responsible only for providing the original data; make no commercial use of the data; refer anyone who wants "
    "the files to WHO, which keeps them up to date. This server downloads the files from WHO on your machine and "
    "never redistributes them."
)
REGISTRATION_CAVEAT = (
    "These are deaths registered in national civil registration systems with the underlying cause as coded by the "
    "national authority. Registration can be incomplete, and coding practice differs between countries and years."
)


# The note under Table 9 of WHO's documentation for the raw files (WHO_Mortality_Database_Documentation.pdf), quoted
# word for word. The live tests check it against the PDF that WHO serves.
EXTERNAL_CAUSES_SENTENCE = (
    "In the absence of data on detailed external causes, the codes Y34 and Y349 represent respectively the sum of "
    "all deaths due to external causes (V00-Y89) in countries reporting with list 103 and 104."
)


def external_causes_caveat(where: str, lump: dict[str, int], external: int) -> str:
    """WHO's caveat on external causes lumped under Y34 or Y349, with the counts of one country-year."""
    codes = " and ".join(sorted(lump))
    return (
        f'WHO\'s documentation for the WHO Mortality Database says under Table 9: "{EXTERNAL_CAUSES_SENTENCE}" '
        f"{where} has {sum(lump.values()):,} of its {external:,} deaths from external causes (V01-Y89, all sexes "
        f"together) under {codes}, so the files cannot give a narrower external cause for those deaths. Ask for "
        "V01-Y89 to get all external causes together."
    )


YLL_CAVEAT = (
    "WHO does not publish these years of life lost. The server computes them from the deaths and the life table "
    "named in this block, undiscounted and without age weighting."
)


def yll_source(*, deaths: dict[str, Any] | None, life_table: dict[str, Any], computed_at: str) -> dict[str, Any]:
    """Build the ``source`` block for a years-of-life-lost answer, which joins a deaths source and a life table.

    ``deaths`` is the ``source`` block of the deaths answer, or None when the caller supplied the deaths. The keys
    shared with the other blocks (``dataset``, ``request_url``, ``files``, ``retrieved_at``, ``citation``,
    ``caveats``) keep their meaning, so code that reads them works unchanged. ``retrieved_at`` is the time the
    deaths were downloaded from WHO, and ``life_table.retrieved_at`` the time WHO's life table PDF was downloaded.
    """
    deaths = deaths or {}
    deaths_set = deaths.get("dataset") or "deaths supplied in the tool call"
    deaths_citation = deaths.get("citation") or "Deaths supplied by the caller in the tool call."
    return {
        "publisher": "Computed by who-europe-mcp from the deaths and the life table named here",
        "dataset": f"Years of life lost from {deaths_set} with the {life_table['name']} life table",
        "request_url": deaths.get("request_url"),
        "files": deaths.get("files", []),
        "life_table": {key: life_table.get(key) for key in ("name", "citation", "obtained_from", "retrieved_at")},
        "retrieved_at": deaths.get("retrieved_at"),
        "computed_at": computed_at,
        "citation": f"{deaths_citation} Life table: {life_table['citation']}",
        "terms": deaths.get("terms"),
        "caveats": [*deaths.get("caveats", []), YLL_CAVEAT],
    }


def wmd_source(*, files: list[dict[str, Any]], caveats: Iterable[str] = ()) -> dict[str, Any]:
    """Build the ``source`` block for answers computed from the WHO Mortality Database raw files.

    ``retrieved_at`` and the access date of the citation are the time the oldest file used was downloaded from WHO,
    since a file in the cache is reused for 30 days and the time of the tool call would overstate its freshness.
    """
    retrieved_at = min((f["downloaded_at"] for f in files if f.get("downloaded_at")), default=utc_now())
    names = ", ".join(f"{f['file']} (last modified {f.get('last_modified') or 'unknown'})" for f in files)
    citation = (
        f"World Health Organization. WHO Mortality Database, raw data files: {names}. Geneva: WHO. "
        f"Accessed {accessed_date(retrieved_at)}. {WMD_PAGE}"
    )
    return {
        "publisher": "World Health Organization",
        "dataset": "WHO Mortality Database (raw data files)",
        "request_url": " ; ".join(f["url"] for f in files),
        "page_url": WMD_PAGE,
        "files": [
            {k: f.get(k) for k in ("file", "url", "last_modified", "etag", "bytes", "downloaded_at")} for f in files
        ],
        "retrieved_at": retrieved_at,
        "citation": citation,
        "terms": WMD_TERMS,
        "caveats": [REGISTRATION_CAVEAT, *caveats],
    }
