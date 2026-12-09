"""Small helpers shared by the tools."""

from __future__ import annotations

import difflib
import html
import re
from collections.abc import Iterable

from who_europe_mcp._http import SourceError

_TAG = re.compile(r"<[^>]+>")
_BR = re.compile(r"<br\s*/?>", re.IGNORECASE)
_YEAR_SPEC = re.compile(r"^\s*(\d{4})\s*(?:-\s*(\d{4})\s*)?$")


def strip_html(text: str | None) -> str:
    """Turn the HTML fragments used in WHO/Europe notes into plain text."""
    if not text:
        return ""
    text = _BR.sub("\n", text)
    text = html.unescape(_TAG.sub("", text))
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def year_ranges(years: Iterable[int]) -> list[str]:
    """Compress years into ranges, for example [1981, 1982, 1985, 1986] -> ["1981-1982", "1985-1986"]."""
    ordered = sorted(set(years))
    ranges: list[str] = []
    start = prev = None
    for year in ordered:
        if start is None:
            start = prev = year
        elif year == prev + 1:
            prev = year
        else:
            ranges.append(f"{start}-{prev}" if start != prev else str(start))
            start = prev = year
    if start is not None:
        ranges.append(f"{start}-{prev}" if start != prev else str(start))
    return ranges


def year_filter(years: str | int | None) -> str | None:
    """Validate a year specification and return it in the API's filter syntax.

    Accepted forms: "2019", "2000-2019", or a comma-separated list of years and ranges such as "1990,2000-2005".
    A single year may also be an integer.
    """
    if years is None or not str(years).strip():
        return None
    parts = []
    for part in str(years).split(","):
        match = _YEAR_SPEC.match(part)
        if not match:
            raise SourceError(
                f"Cannot read the year specification {years!r}. Use a year (2019), a range (2000-2019) "
                "or a comma-separated list of both (1990,2000-2005)."
            )
        first, last = match.group(1), match.group(2)
        if last and int(last) < int(first):
            raise SourceError(f"The year range {part.strip()!r} ends before it starts.")
        parts.append(f"{first}-{last}" if last else first)
    return ",".join(parts)


def unknown_code_message(kind: str, code: str, known: Iterable[str]) -> str:
    """Explain that ``code`` is unknown and suggest the closest known codes."""
    known = sorted(set(known))
    close = difflib.get_close_matches(code.upper(), known, n=3, cutoff=0.5)
    hint = f" Did you mean {', '.join(close)}?" if close else ""
    return f"Unknown {kind} code {code!r}.{hint}"
