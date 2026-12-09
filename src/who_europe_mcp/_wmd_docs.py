"""Names and ICD ranges of the condensed cause lists, read from WHO's documentation on the user's machine.

The WHO Mortality Database documentation (a PDF inside ``mort_documentation*.zip``) prints the ICD-10 Mortality
Tabulation List 1 (cause list 101, Table 8) and the ICD-9 Basic Tabulation List (cause list 09B, Table 5). The tables
are WHO material whose reuse terms are restrictive, so this module downloads the documentation from WHO, reads the
tables locally and caches the result, without shipping any of it.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from typing import Any

from who_europe_mcp import _cache
from who_europe_mcp._http import HttpClient, NotFoundError, SourceError
from who_europe_mcp._wmd import WMD_BASE, WMD_PAGE

DOCS_NAME = "mort_documentation71f9e29d-7e3f-41e6-aafc-c4c1775c7aa3.zip"
PARSER_VERSION = 2
_LINK = re.compile(r"https://cdn\.who\.int/[^\"'\s]*mort_documentation[^\"'\s?]*\.zip")
_ICD10 = r"[A-Z]\d{2,3}"
_ICD10_RANGE = rf"{_ICD10}(?:\s*-\s*{_ICD10})?"
_ICD10_LIST = re.compile(rf"^\s*({_ICD10_RANGE}(?:\s*,\s*{_ICD10_RANGE})*)\s*(.*)$")
_L1_CODE = re.compile(r"^(1\d{3})(?:\s+(.*))?$")
_BTL_CODE = re.compile(r"^(B\d{2,3}|\d{3,4}\+?)(?:\s+(.*))?$")
_ICD9_PREFIX = re.compile(r"^((?:E?\d{3}(?:\.\d)?(?:\s*-\s*E?\d{3}(?:\.\d)?)?\s*,?\s*)+)(.*)$")
_PAGE_NUMBER = re.compile(r"^\s*\d{1,3}\s*$")


def _entries(lines: list[str], code_re: re.Pattern[str], skip: tuple[str, ...]) -> list[tuple[str, str]]:
    """Group lines into (code, text) entries; continuation lines join the entry above them."""
    entries: list[list[str]] = []
    for raw in lines:
        line = raw.strip()
        if not line or _PAGE_NUMBER.match(line) or any(line.startswith(s) for s in skip):
            continue
        match = code_re.match(line)
        if match:
            entries.append([match.group(1), match.group(2) or ""])
        elif entries:
            prev = entries[-1][1].rstrip()
            entries[-1][1] = prev + line if prev.endswith("-") else f"{prev} {line}".strip()
    return [(code, " ".join(text.split())) for code, text in entries]


def _section(text: str, start: str, end: str) -> list[str]:
    i = text.rfind(start)
    if i < 0:
        raise SourceError(f"{start!r} was not found in the WHO Mortality Database documentation.")
    j = text.find(end, i + len(start))
    return text[i + len(start) : j if j > 0 else None].splitlines()


def parse_list1(text: str) -> dict[str, dict[str, Any]]:
    """Table 8: ICD-10 Mortality Tabulation List 1 codes with their ICD-10 ranges and names."""
    lines = _section(text, "Table 8.  ICD 10 Mortality Tabulation List 1", "Table 9.")
    result: dict[str, dict[str, Any]] = {}
    for code, body in _entries(lines, _L1_CODE, ("Code Detailed List", "Code ")):
        match = _ICD10_LIST.match(body)
        if match and code != "1000":
            icd, name = match.group(1), match.group(2)
        else:
            icd, name = "", body
        result[code] = {"name": name.strip(), "icd10": " ".join(icd.split())}
    if "1000" not in result or "1067" not in result:
        raise SourceError("Table 8 of the WHO Mortality Database documentation could not be read as expected.")
    return result


def parse_btl(text: str) -> dict[str, dict[str, Any]]:
    """Table 5: ICD-9 Basic Tabulation List codes (B00 to B56 and their subdivisions) with ICD-9 ranges and names."""
    lines = _section(text, "Table 5. ICD 9 BTL (Basic Tabulation List)", "Table 6.")
    result: dict[str, dict[str, Any]] = {}
    for code, body in _entries(
        lines, _BTL_CODE, ("ICD-9 BTL", "Tabulation List", "LIST)", "Detailed List", "Numbers", "Cause", "codes")
    ):
        if code.startswith("B"):
            match = _ICD9_PREFIX.match(body)
            icd, name = (match.group(1).strip().rstrip(","), match.group(2)) if match else ("", body)
        else:
            icd, name = code.rstrip("+"), body
        result[code] = {"name": name.strip(), "icd9": " ".join(icd.split())}
    if "B00" not in result:
        raise SourceError("Table 5 of the WHO Mortality Database documentation could not be read as expected.")
    return result


_T6_RECORD = re.compile(r"(?:^|\s)(CH\d{2}|S\d{2,3}[Xx]?)\s+(\S.*)$")
_T6_SKIP = ("BTL items", "detailed items", "Corresponding", "code", "Description", "In addition", "are uniquely",
            "Federation")  # fmt: skip


def parse_table6(text: str) -> dict[str, dict[str, Any]]:
    """Table 6: the chapter (CH) and remainder (S) codes that former USSR countries use with ICD-9 (list 09N).

    Each code is returned with its name and the BTL items it groups, for example CH07 with B25-B30.
    """
    lines = _section(text, "Table 6.  Additional ICD9 BTL codes for specific countries", "Table 7.")
    result: dict[str, dict[str, Any]] = {}
    pending: list[str] = []
    for raw in lines:
        line = raw.strip()
        if not line or _PAGE_NUMBER.match(line) or any(line.startswith(s) for s in _T6_SKIP):
            continue
        match = _T6_RECORD.search(line)
        if match:
            items = " ".join([*pending, line[: match.start()].strip()]).strip().rstrip(",")
            result[match.group(1).upper()] = {
                "name": " ".join(match.group(2).split()),
                "btl_items": " ".join(items.split()),
            }
            pending = []
        else:
            pending.append(line)
    if "CH01" not in result or "CH17" not in result:
        raise SourceError("Table 6 of the WHO Mortality Database documentation could not be read as expected.")
    return result


def _key(code: str) -> tuple[str, int]:
    return code[0], int(code[1:3])


def categories(spec: str) -> set[tuple[str, int]]:
    """Expand ICD-10 codes and ranges ("I20-I25, I70") to the set of three-character categories they cover."""
    found: set[tuple[str, int]] = set()
    for part in spec.replace(" ", "").split(","):
        if not part:
            continue
        lo, _, hi = part.partition("-")
        a, b = _key(lo), _key(hi or lo)
        if b < a:
            raise SourceError(f"The ICD-10 range {part!r} ends before it starts.")
        letter, number = a
        while (letter, number) <= b:
            found.add((letter, number))
            number += 1
            if number == 100:
                letter, number = chr(ord(letter) + 1), 0
    return found


def list1_cover(
    spec: str, list1: dict[str, dict[str, Any]], present: set[str]
) -> tuple[list[str], list[str], list[str]]:
    """Choose List 1 codes whose deaths add up to the ICD-10 ``spec`` without double counting.

    Returns the codes to sum, the List 1 codes inside ``spec`` that are absent from the data (counted as zero), and
    three-character categories inside ``spec`` that List 1 keeps only in a wider aggregate (left out, with a note).
    Raises ``SourceError`` when List 1 cannot isolate ``spec``, naming the smallest List 1 code that contains it.
    """
    wanted = categories(spec)
    defined = {code: categories(entry["icd10"]) for code, entry in list1.items() if entry.get("icd10")}
    inside = {code: cats for code, cats in defined.items() if cats <= wanted}

    def maximal(codes: dict[str, set[tuple[str, int]]]) -> list[str]:
        return sorted(c for c, cats in codes.items() if not any(cats < other for o, other in codes.items() if o != c))

    chosen = maximal({c: cats for c, cats in inside.items() if c in present})
    covered = set().union(*(defined[c] for c in chosen)) if chosen else set()
    absent = [
        c for c in maximal({c: cats for c, cats in inside.items() if c not in present}) if not defined[c] <= covered
    ]
    covered |= set().union(*(defined[c] for c in absent)) if absent else set()

    def smallest_hint() -> str:
        containing = [c for c, cats in defined.items() if wanted & cats and wanted <= cats]
        best = min(containing, key=lambda c: len(defined[c]), default=None)
        if best is None:
            return ""
        return (
            f" The smallest List 1 code that contains it is {best} ({list1[best]['name']}, "
            f"{list1[best]['icd10']}); ask for 101:{best}."
        )

    if not inside:
        raise SourceError(f"ICD-10 {spec} cannot be built from the condensed cause list 101.{smallest_hint()}")
    residual: set[tuple[str, int]] = set()
    for code, cats in defined.items():
        straddle = cats & wanted
        if not straddle or cats <= wanted:
            continue
        gap = straddle - covered
        if not gap:
            continue
        children = [c for c, other in defined.items() if c != code and other < cats]
        listed = set().union(*(defined[c] for c in children)) if children else set()
        if not children or gap & listed:
            raise SourceError(
                f"ICD-10 {spec} cannot be built exactly from the condensed cause list 101.{smallest_hint()}"
            )
        residual |= gap
    left_out = sorted(f"{letter}{number:02d}" for letter, number in residual)
    return chosen, absent, left_out


async def _download_documentation(http: HttpClient) -> tuple[str, Any]:
    url = f"{WMD_BASE}{DOCS_NAME}"
    try:
        return url, await http.get(url)
    except NotFoundError:
        page = await http.get(WMD_PAGE)
        match = _LINK.search(page.text)
        if not match:
            raise SourceError("The WHO Mortality Database page no longer links to its documentation.") from None
        return match.group(0), await http.get(match.group(0))


async def documentation_text(http: HttpClient | None = None) -> tuple[str, dict[str, Any]]:
    """Download WHO's documentation and return the text of its PDF with the URL, date and checksum of the file."""
    url, response = await _download_documentation(http or HttpClient(timeout=120.0))
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        pdfs = [m for m in archive.namelist() if m.lower().endswith(".pdf")]
        if not pdfs:
            raise SourceError("The WHO Mortality Database documentation archive holds no PDF.")
        data = archive.read(pdfs[0])
    from pypdf import PdfReader

    text = "\n".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages)
    source = {
        "url": url,
        "last_modified": response.headers.get("last-modified"),
        "pdf_sha256": hashlib.sha256(data).hexdigest(),
    }
    return text, source


async def load(http: HttpClient | None = None) -> dict[str, Any]:
    """Return {"101": ..., "09B": ..., "source": ...}, reading WHO's documentation once and caching the result."""
    folder = _cache.cache_dir() / "who-mortality-database"
    folder.mkdir(parents=True, exist_ok=True)
    parsed_path = folder / "documentation_lists.json"
    if parsed_path.exists():
        cached = json.loads(parsed_path.read_text())
        if cached.get("parser") == PARSER_VERSION:
            return cached
    text, source = await documentation_text(http)
    result = {
        "parser": PARSER_VERSION,
        "101": parse_list1(text),
        "09B": parse_btl(text),
        "09N": {**parse_btl(text), **parse_table6(text)},
        "source": source,
    }
    parsed_path.write_text(json.dumps(result))
    return result
