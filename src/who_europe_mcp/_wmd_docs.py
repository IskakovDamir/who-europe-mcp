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
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from who_europe_mcp import _cache
from who_europe_mcp._http import HttpClient, NotFoundError, SourceError
from who_europe_mcp._wmd import ALL_SEXES, WMD_BASE, WMD_PAGE, Row, parse_ranges, sex_words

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


Unit = tuple[str, int, int]


def units(spec: str) -> set[Unit]:
    """Expand ICD-10 codes and ranges to four-character units (letter, category number, fourth character).

    "I20-I25" gives every code from I20.0 to I25.9, and "U071 - U072" gives U07.1 and U07.2 alone, so the entries
    that List 1 defines at four characters (U04.9, U07.0 and U07.1-U07.2) stay apart.
    """
    found: set[Unit] = set()
    for _part, lo, hi in parse_ranges(spec):
        letter, number = lo[0], lo[1]
        while (letter, number) <= hi[:2]:
            first = max(lo[2], 0) if (letter, number) == lo[:2] else 0
            last = min(hi[2], 9) if (letter, number) == hi[:2] else 9
            found.update((letter, number, fourth) for fourth in range(first, last + 1))
            number += 1
            if number == 100:
                letter, number = chr(ord(letter) + 1), 0
    return found


def labels(codes: set[Unit]) -> list[str]:
    """Write units back as ICD-10 codes, with whole categories as "C35" or "C98-C99" and the rest as "U07.3"."""
    by_category: dict[tuple[str, int], set[int]] = {}
    for letter, number, fourth in codes:
        by_category.setdefault((letter, number), set()).add(fourth)
    result: list[str] = []
    run: list[tuple[str, int]] = []

    def close_run() -> None:
        if run:
            first, last = (f"{letter}{number:02d}" for letter, number in (run[0], run[-1]))
            result.append(first if first == last else f"{first}-{last}")
            run.clear()

    for (letter, number), fourths in sorted(by_category.items()):
        if len(fourths) < 10:
            close_run()
            result.extend(f"{letter}{number:02d}.{fourth}" for fourth in sorted(fourths))
        elif run and run[-1] == (letter, number - 1):
            run.append((letter, number))
        else:
            close_run()
            run.append((letter, number))
    close_run()
    return result


@dataclass
class Cover:
    """How an ICD-10 request is built from List 1 rows: codes to add and, for a difference, codes to subtract."""

    add: list[str]
    subtract: list[str] = field(default_factory=list)
    absent: list[str] = field(default_factory=list)  # codes of the cover that the data lack, counted as zero
    left_out: set[Unit] = field(default_factory=set)  # requested codes for which List 1 has no entry of its own
    extra: set[Unit] = field(default_factory=set)  # codes outside the request that a difference also covers

    @property
    def in_doubt(self) -> int:
        return len(self.left_out) + len(self.extra)


def _maximal(codes: dict[str, set[Unit]]) -> list[str]:
    return sorted(c for c, own in codes.items() if not any(own < other for o, other in codes.items() if o != c))


def _union(sets: Iterable[set[Unit]]) -> set[Unit]:
    return set().union(*sets)


def _sum_cover(spec: str, wanted: set[Unit], defined: dict[str, set[Unit]], list1: dict, present: set[str]) -> Cover:
    """The largest List 1 codes inside the request, added up."""
    inside = {code: own for code, own in defined.items() if own <= wanted}
    chosen = _maximal({c: own for c, own in inside.items() if c in present})
    covered = _union(defined[c] for c in chosen)
    absent = [
        c for c in _maximal({c: own for c, own in inside.items() if c not in present}) if not defined[c] <= covered
    ]
    covered |= _union(defined[c] for c in absent)

    def smallest_hint() -> str:
        containing = [c for c, own in defined.items() if wanted <= own]
        best = min(containing, key=lambda c: len(defined[c]), default=None)
        if best is None:
            return ""
        return (
            f" The smallest List 1 code that contains it is {best} ({list1[best]['name']}, "
            f"{list1[best]['icd10']}); ask for 101:{best}."
        )

    if not inside:
        raise SourceError(f"ICD-10 {spec} cannot be built from the condensed cause list 101.{smallest_hint()}")
    residual: set[Unit] = set()
    for code, own in defined.items():
        straddle = own & wanted
        if not straddle or own <= wanted:
            continue
        gap = straddle - covered
        if not gap:
            continue
        children = [c for c, other in defined.items() if c != code and other < own]
        if not children or gap & _union(defined[c] for c in children):
            raise SourceError(
                f"ICD-10 {spec} cannot be built exactly from the condensed cause list 101.{smallest_hint()}"
            )
        residual |= gap
    return Cover(add=chosen, absent=absent, left_out=residual)


def _difference_cover(wanted: set[Unit], defined: dict[str, set[Unit]], present: set[str]) -> Cover | None:
    """The smallest List 1 code that contains the request, minus the listed parts of it that lie outside.

    Malignant neoplasms (C00-C97) are the case that matters: List 1 has "Neoplasms" (C00-D48) and "Remainder of
    neoplasms" (D00-D48), and their difference also counts deaths in categories that no sub-item lists.
    """
    parents = [c for c, own in defined.items() if wanted < own and c in present]
    if not parents:
        return None
    parent = min(parents, key=lambda c: len(defined[c]))
    children = {c: own for c, own in defined.items() if own < defined[parent]}
    outside = defined[parent] - wanted
    parts = _maximal({c: own for c, own in children.items() if own <= outside})
    leftover = outside - _union(defined[c] for c in parts)
    if not parts or leftover & _union(children.values()):
        return None
    if any(c not in present for c in parts):
        # A row that the data lack cannot be subtracted as zero: its deaths may sit in the parent row only,
        # as in Turkmenistan 1999, where I00-I69 would otherwise come out as the whole circulatory chapter.
        return None
    return Cover(add=[parent], subtract=list(parts), extra=leftover)


def list1_cover(spec: str, list1: dict[str, dict[str, Any]], present: set[str]) -> Cover:
    """Choose List 1 codes whose deaths give the ICD-10 ``spec`` without double counting.

    Two constructions are tried: a sum of the largest codes inside ``spec``, and the smallest code that contains
    ``spec`` minus its listed parts outside ``spec``. The one that leaves fewer ICD-10 codes in doubt is used, and a
    sum wins a tie. Raises ``SourceError`` when List 1 cannot isolate ``spec``, naming the smallest List 1 code that
    contains it.
    """
    wanted = units(spec)
    defined = {code: units(entry["icd10"]) for code, entry in list1.items() if entry.get("icd10")}
    candidates: list[Cover] = []
    problem: SourceError | None = None
    try:
        candidates.append(_sum_cover(spec, wanted, defined, list1, present))
    except SourceError as exc:
        problem = exc
    difference = _difference_cover(wanted, defined, present)
    if difference is not None:
        candidates.append(difference)
    if not candidates:
        assert problem is not None
        raise problem
    return min(candidates, key=lambda cover: (cover.in_doubt, bool(cover.subtract)))


def check_absent(
    codes: Iterable[str],
    rows: list[Row],
    list1: dict[str, dict[str, Any]],
    sexes: tuple[str, ...],
    where: str,
    request: str,
) -> None:
    """Refuse when a List 1 code without a row in the country-year sits under a parent row with unallocated deaths.

    A missing row usually means no deaths, and the parent row then equals the sum of its sub-items. Where the parent
    holds more (Turkmenistan 1999: Neoplasms holds 704 deaths outside its sub-item rows), the deaths of the missing
    code may be among them, so counting it as zero could be wrong. ``codes`` are codes that no row of any sex holds;
    the unallocated deaths are counted for ``sexes``, so a sex whose parent row is fully allocated gets zero. Codes
    that lie directly under all causes (the chapters) are checked against the all-causes row 1000.
    """
    defined = {code: units(entry["icd10"]) for code, entry in list1.items() if entry.get("icd10")}
    totals: Counter[str] = Counter()
    present = {r.cause for r in rows}
    for r in rows:
        if r.sex in sexes:
            totals[r.cause] += r.deaths[0] or 0
    for code in codes:
        if code in present or code not in defined:
            continue
        parents = [c for c, own in defined.items() if defined[code] < own and c in present]
        if parents:
            parent = min(parents, key=lambda c: len(defined[c]))
            children = _maximal({c: own for c, own in defined.items() if own < defined[parent]})
            parent_text, ask = f"{parent} ({list1[parent]['name']})", f"101:{parent}"
        elif "1000" in present:
            parent, children = "1000", _maximal(defined)
            parent_text, ask = "1000 (all causes)", "'all'"
        else:
            continue
        unallocated = totals[parent] - sum(totals[c] for c in children)
        if unallocated > 0:
            entry = list1[code]
            raise SourceError(
                f"{where} has no row for list 101 code {code} ({entry['name']}, {entry['icd10']}), and the row of "
                f"{parent_text} holds {unallocated:,} deaths ({sex_words(sexes)}) that none of its "
                f"listed sub-items holds. Those deaths may belong to {code}, so {request} cannot be counted exactly: "
                f"its deaths lie between 0 and {unallocated:,}. Ask for {ask} to get the whole group."
            )


def list1_rows(
    rows: list[Row],
    spec: str,
    list1: dict[str, dict[str, Any]],
    *,
    sexes: tuple[str, ...] = ALL_SEXES,
    where: str = "This country-year",
) -> tuple[list[Row], str]:
    """Rows of list 101 that give the ICD-10 ``spec``, with a description; subtracted rows come back negated.

    A code of the construction that the country-year lacks is refused when its parent row holds deaths that no
    sub-item row holds for ``sexes`` (see :func:`check_absent`).
    """
    spec = spec.strip().upper()
    cover = list1_cover(spec, list1, {r.cause for r in rows})
    check_absent(cover.absent, rows, list1, sexes, where, f"ICD-10 {spec}")

    def named(codes: list[str]) -> str:
        return ", ".join(f"{c} ({list1[c]['name']})" for c in codes)

    selected = [r for r in rows if r.cause in cover.add]
    selected += [r.negated() for r in rows if r.cause in cover.subtract]
    if cover.subtract or cover.extra:
        described = f"ICD-10 {spec} as list 101 code {named(cover.add)}"
        if cover.subtract:
            described += f" minus {named(cover.subtract)}"
    elif cover.add:
        described = f"ICD-10 {spec} as list 101 codes {named(cover.add)}"
    else:
        described = f"ICD-10 {spec} in list 101"
    if cover.absent:
        described += f"; codes absent from the data and counted as zero: {', '.join(cover.absent)}"
    if cover.left_out:
        described += (
            f"; List 1 does not list {', '.join(labels(cover.left_out))} separately, so deaths coded there (if any) "
            "are only in a wider aggregate and are not included"
        )
    if cover.extra:
        described += (
            f"; this difference also covers {', '.join(labels(cover.extra))}, for which List 1 has no entry of its own"
        )
    return selected, described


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


@_cache.guarded
async def load(http: HttpClient | None = None) -> dict[str, Any]:
    """Return {"101": ..., "09B": ..., "source": ...}, reading WHO's documentation once and caching the result."""
    parsed_path = _cache.cache_dir() / "who-mortality-database" / "documentation_lists.json"
    cached = _cache.read_json(parsed_path)
    if cached and cached.get("parser") == PARSER_VERSION:
        return cached
    text, source = await documentation_text(http)
    result = {
        "parser": PARSER_VERSION,
        "101": parse_list1(text),
        "09B": parse_btl(text),
        "09N": {**parse_btl(text), **parse_table6(text)},
        "source": source,
    }
    _cache.write_atomic(parsed_path, json.dumps(result))
    return result
