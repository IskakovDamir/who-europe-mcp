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
CENTRAL_ASIA = frozenset({"KAZ", "KGZ", "TJK", "TKM", "UZB", "CARINFONET", "CENTRAL_ASIA"})
UNDER_REGISTRATION_CAVEAT = (
    'WHO/Europe notes that "Mortality rates for some countries may be biased due to the under-registration of '
    "death cases, particularly in the central Asian republics, the Caucasus countries and some countries in the "
    'Balkans region" (measure note on HFAMDB_113). Low death counts or rates for these countries may reflect '
    "incomplete registration of deaths."
)


def utc_now() -> str:
    """Return the current UTC time as an ISO 8601 string with seconds precision."""
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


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
    if is_mortality and CENTRAL_ASIA.intersection(code.upper() for code in codes):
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


def wmd_source(*, files: list[dict[str, Any]], retrieved_at: str, caveats: Iterable[str] = ()) -> dict[str, Any]:
    """Build the ``source`` block for answers computed from the WHO Mortality Database raw files."""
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
