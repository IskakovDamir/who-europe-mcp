"""Download and read the WHO Mortality Database raw files on the user's machine.

WHO asks that the files are not passed on to third parties, so this module downloads them from WHO into the user
cache directory and never ships them. Each file is read once per country and the extract is cached.
"""

from __future__ import annotations

import csv
import io
import json
import re
import time
import zipfile
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

from who_europe_mcp import _cache
from who_europe_mcp._http import HttpClient, SourceError

WMD_BASE = "https://cdn.who.int/media/docs/default-source/world-health-data-platform/mortality-raw-data/"
WMD_PAGE = "https://www.who.int/data/data-collection-tools/who-mortality-database"
REFRESH_SECONDS = 30 * 24 * 3600
EXTRACT_VERSION = 1

# ICD-10 data are split into parts by year (documentation, section 3); ICD-9 data are in one file.
ICD10_PARTS: list[tuple[str, int | None, int | None]] = [
    ("morticd10_part1", None, 2002),
    ("morticd10_part2", 2003, 2007),
    ("morticd10_part3", 2008, 2012),
    ("morticd10_part4", 2013, 2016),
    ("morticd10_part5", 2017, 2020),
    ("morticd10_part6", 2021, None),
]
ICD9_FILE = "morticd09"
ALL_FILES = [ICD9_FILE, *(name for name, _first, _last in ICD10_PARTS)]
# The all-causes code of each list in WHO's documentation: Table 5 (B00 in the ICD-9 Basic Tabulation List), Table 8
# (1000 in list 101), the note under Table 9 (AAA in the detailed lists) and Table 10 (CH00 in Portugal's list UE1).
ALL_CAUSES = {
    "103": "AAA",
    "104": "AAA",
    "10M": "AAA",
    "101": "1000",
    "09B": "B00",
    "09A": "B00",
    "09N": "B00",
    "UE1": "CH00",
}
SEXES = {"MALE": ("1",), "FEMALE": ("2",), "ALL": ("1", "2", "9")}
ALL_SEXES = SEXES["ALL"]


def sex_words(sexes: tuple[str, ...]) -> str:
    """How a refusal names the sexes it counted: "for males", "for females" or "all sexes together"."""
    return {("1",): "for males", ("2",): "for females"}.get(tuple(sexes), "all sexes together")


def _deaths_column_ages(n: int) -> tuple[int, int | None]:
    """Age range of column Deaths<n> in the standard format 00 (Deaths2 is age 0, Deaths25 is 95+)."""
    if 2 <= n <= 6:
        return n - 2, n - 2
    start = 5 * (n - 6)
    return start, (None if n == 25 else start + 4)


def _standard(first: int, last: int) -> list[tuple[int, int, int | None]]:
    return [(n, *_deaths_column_ages(n)) for n in range(first, last + 1)]


# Annex 1 of the WHO Mortality Database documentation: which Deaths column holds which age group per format.
AGE_FORMATS: dict[str, list[tuple[int, int, int | None]]] = {
    "00": _standard(2, 25),
    "01": _standard(2, 22) + [(23, 85, None)],
    "02": [(2, 0, 0), (3, 1, 4)] + _standard(7, 22) + [(23, 85, None)],
    "03": _standard(2, 20) + [(21, 75, None)],
    "04": [(2, 0, 0), (3, 1, 4)] + _standard(7, 20) + [(21, 75, None)],
    "05": [(2, 0, 0), (3, 1, 4)] + _standard(7, 19) + [(20, 70, None)],
    "06": [(2, 0, 0), (3, 1, 4)] + _standard(7, 18) + [(19, 65, None)],
    "07": [(2, 0, 0), (3, 1, 4), (7, 5, 14), (9, 15, 24), (11, 25, 34), (13, 35, 44), (15, 45, 54), (17, 55, 64)]
    + [(19, 65, 74), (21, 75, None)],
    "08": [(2, 0, 0), (3, 1, 4), (7, 5, 14), (9, 15, 24), (11, 25, 34), (13, 35, 44), (15, 45, 54), (17, 55, 64)]
    + [(19, 65, None)],
    "09": [],
}
AGE_FORMAT_NOTES = {
    "00": "single years 0-4, five-year groups 5-9 to 90-94, 95+",
    "01": "single years 0-4, five-year groups 5-9 to 80-84, 85+",
    "02": "0, 1-4, five-year groups 5-9 to 80-84, 85+",
    "03": "single years 0-4, five-year groups 5-9 to 70-74, 75+",
    "04": "0, 1-4, five-year groups 5-9 to 70-74, 75+",
    "05": "0, 1-4, five-year groups 5-9 to 65-69, 70+",
    "06": "0, 1-4, five-year groups 5-9 to 60-64, 65+",
    "07": "0, 1-4, ten-year groups 5-14 to 65-74, 75+",
    "08": "0, 1-4, ten-year groups 5-14 to 55-64, 65+",
    "09": "no breakdown by age",
}
# Infant deaths by age in days (IM_Deaths1 to IM_Deaths4) for the infant formats in Annex 1.
INFANT_FORMATS = {
    "01": "0 day, 1-6 days, 7-27 days, 28-364 days",
    "02": "0-6 days, 7-27 days, 28-364 days",
    "08": "0-364 days in one group, no breakdown",
    "09": "no data",
}


def file_for_year(year: int) -> str:
    """Name of the ICD-10 part that holds ``year``."""
    for name, first, last in ICD10_PARTS:
        if (first is None or year >= first) and (last is None or year <= last):
            return name
    raise SourceError(f"No ICD-10 file covers {year}.")


def country_codes() -> dict[str, dict[str, str]]:
    """ISO3 to WHO Mortality Database country code mapping shipped with the package."""
    text = resources.files("who_europe_mcp").joinpath("data/wmd_countries.json").read_text(encoding="utf-8")
    return json.loads(text)["countries"]


def resolve_country(country: str) -> tuple[str, str, str]:
    """Return (iso3, wmd_code, wmd_name) for an ISO3 code or a numeric WHO Mortality Database code."""
    code = country.strip().upper()
    mapping = country_codes()
    if code in mapping:
        return code, mapping[code]["wmd_code"], mapping[code]["wmd_name"]
    for iso3, entry in mapping.items():
        if entry["wmd_code"] == code:
            return iso3, code, entry["wmd_name"]
    raise SourceError(
        f"Unknown country {country!r}. Use the ISO3 code of a country of the WHO European Region (for example "
        "KAZ), CAN or USA, or the numeric WHO Mortality Database code of one of these countries."
    )


@dataclass
class Row:
    """One national row of a raw file, reduced to the fields this server uses."""

    year: int
    icd_list: str
    cause: str
    sex: str
    age_format: str
    infant_format: str
    deaths: list[int | None]
    infant_deaths: list[int | None] = field(default_factory=list)

    def to_json(self) -> list[Any]:
        return [
            self.year,
            self.icd_list,
            self.cause,
            self.sex,
            self.age_format,
            self.infant_format,
            self.deaths,
            self.infant_deaths,
        ]

    @classmethod
    def from_json(cls, value: list[Any]) -> Row:
        return cls(*value)

    def negated(self) -> Row:
        """The same row with every count negated, for a cause that is computed as one row minus another."""

        def flip(values: list[int | None]) -> list[int | None]:
            return [None if v is None else -v for v in values]

        return Row(
            self.year,
            self.icd_list,
            self.cause,
            self.sex,
            self.age_format,
            self.infant_format,
            flip(self.deaths),
            flip(self.infant_deaths),
        )


def _int(value: str) -> int | None:
    value = value.strip()
    if not value:
        return None
    try:
        return int(float(value))
    except ValueError:
        return None


class MortalityFiles:
    """Downloads raw files into the cache and serves per-country extracts."""

    def __init__(self, http: HttpClient | None = None, base_url: str = WMD_BASE) -> None:
        self.http = http or HttpClient(timeout=300.0)
        self.base_url = base_url

    def _dir(self) -> Path:
        path = _cache.cache_dir() / "who-mortality-database"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def url(self, name: str) -> str:
        """Download URL of a raw file."""
        return f"{self.base_url}{name}.zip"

    @_cache.guarded
    async def download(self, name: str) -> dict[str, Any]:
        """Make sure ``name`` is in the cache and return its metadata (URL, Last-Modified, size, download time).

        Sessions that share a cache may download the same file at the same moment. Each writes through a temporary
        file of its own, so the last complete download wins and no session sees a partial file.
        """
        folder = self._dir()
        meta_path = folder / f"{name}.json"
        zip_path = folder / f"{name}.zip"
        meta = _cache.read_json(meta_path)
        if meta and zip_path.exists() and time.time() - meta.get("downloaded_epoch", 0) < REFRESH_SECONDS:
            return meta
        response = await self.http.get(self.url(name))
        _cache.write_atomic(zip_path, response.content)
        meta = {
            "file": f"{name}.zip",
            "url": self.url(name),
            "last_modified": response.headers.get("last-modified"),
            "etag": response.headers.get("etag"),
            "bytes": len(response.content),
            "downloaded_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "downloaded_epoch": time.time(),
        }
        _cache.write_atomic(meta_path, json.dumps(meta))
        return meta

    @_cache.guarded
    async def rows(self, name: str, wmd_code: str) -> tuple[list[Row], dict[str, Any]]:
        """All national rows of one country in one raw file, with the file's metadata."""
        meta = await self.download(name)
        extract = self._dir() / f"{name}.{wmd_code}.json"
        stamp = f"{EXTRACT_VERSION}|{meta.get('etag')}|{meta.get('last_modified')}|{meta.get('bytes')}"
        cached = _cache.read_json(extract)
        if cached and cached.get("stamp") == stamp:
            return [Row.from_json(r) for r in cached["rows"]], meta
        try:
            rows = self._parse(self._dir() / f"{name}.zip", wmd_code)
        except zipfile.BadZipFile as exc:
            # Forget the download, so that the next call fetches the file again.
            (self._dir() / f"{name}.json").unlink(missing_ok=True)
            raise SourceError(
                f"{name}.zip in the local cache is not a complete zip archive ({exc}). The server will download it "
                "from WHO again on the next call. Try the call again."
            ) from exc
        _cache.write_atomic(extract, json.dumps({"stamp": stamp, "rows": [r.to_json() for r in rows]}))
        return rows, meta

    @staticmethod
    def _parse(zip_path: Path, wmd_code: str) -> list[Row]:
        rows: list[Row] = []
        with zipfile.ZipFile(zip_path) as archive:
            members = [m for m in archive.namelist() if not m.endswith("/")]
            if len(members) != 1:
                raise SourceError(f"{zip_path.name} holds {len(members)} files; expected one data file.")
            with archive.open(members[0]) as raw:
                reader = csv.DictReader(io.TextIOWrapper(raw, encoding="latin-1", newline=""))
                for rec in reader:
                    if rec.get("Country") != wmd_code or rec.get("Admin1") or rec.get("SubDiv"):
                        continue
                    rows.append(
                        Row(
                            year=int(rec["Year"]),
                            icd_list=rec["List"].strip(),
                            cause=rec["Cause"].strip(),
                            sex=rec["Sex"].strip(),
                            age_format=rec["Frmat"].strip().zfill(2),
                            infant_format=(rec.get("IM_Frmat") or "").strip().zfill(2),
                            deaths=[_int(rec.get(f"Deaths{n}", "")) for n in range(1, 27)],
                            infant_deaths=[_int(rec.get(f"IM_Deaths{n}", "")) for n in range(1, 5)],
                        )
                    )
        return rows


_ICD10 = re.compile(r"^([A-Z])(\d{2})(\d?)$")
_RANGE = re.compile(r"^([A-Z]\d{2}\d?)\s*-\s*([A-Z]\d{2}\d?)$")
Bound = tuple[str, int, int]


def _bound(code: str, *, upper: bool, widen: bool = True) -> Bound:
    """A range bound as (letter, number, fourth character); a missing fourth character opens the whole category.

    In a range, a lower bound that ends in 0 and an upper bound that ends in 9 also open the whole category, so
    "I21.0-I21.9" is the same request as "I21".
    """
    match = _ICD10.match(code)
    assert match is not None
    edge = 10 if upper else -1
    fourth = int(match.group(3)) if match.group(3) else edge
    if widen and fourth == (9 if upper else 0):
        fourth = edge
    return match.group(1), int(match.group(2)), fourth


def parse_ranges(spec: str) -> list[tuple[str, Bound, Bound]]:
    """Read "I20-I25, C34, U07.1-U07.2" into (text, lower bound, upper bound) parts."""
    parts = [p.strip().upper().replace(".", "") for p in spec.split(",") if p.strip()]
    if not parts:
        raise SourceError(
            "The cause is empty. Use 'all' for all causes, ICD-10 codes or ranges such as I21, I20-I25 or C00-C97, "
            "or a list-specific code such as 101:1067."
        )
    parsed = []
    for part in parts:
        match = _RANGE.match(part)
        if match:
            lo, hi = _bound(match.group(1), upper=False), _bound(match.group(2), upper=True)
            if lo > hi:
                raise SourceError(f"Cannot read the ICD-10 range {part!r}.")
            parsed.append((part, lo, hi))
        elif _ICD10.match(part):
            parsed.append((part, _bound(part, upper=False, widen=False), _bound(part, upper=True, widen=False)))
        else:
            raise SourceError(
                f"Cannot read the cause {part!r}. Use ICD-10 codes or ranges such as I21, I20-I25, U07.1-U07.2 or "
                "C00-C97, 'all', or a list-specific code such as 101:1067."
            )
    return parsed


def icd10_matcher(spec: str):
    """Return a predicate that tells whether a detailed ICD-10 code falls within ``spec``.

    ``spec`` is a comma-separated list of codes or ranges at the three- or four-character level, such as "I20-I25",
    "C00-C97,D00-D48", "I21", "I219" or "U07.1-U07.2". A bound without a fourth character covers its whole category.
    A code reported at three characters matches only when its whole category lies inside ``spec``, so "U07.1-U07.2"
    does not match a bare "U07" (which may hold U07.0); :func:`partial_categories` finds those codes.
    """
    parsed = parse_ranges(spec)

    def predicate(code: str) -> bool:
        match = _ICD10.match(code)
        if not match:
            return False
        letter, number, fourth = match.group(1), int(match.group(2)), match.group(3)
        first = (letter, number, int(fourth) if fourth else -1)
        last = (letter, number, int(fourth) if fourth else 10)
        return any(lo <= first and last <= hi for _part, lo, hi in parsed)

    return predicate


def partial_categories(spec: str, codes: Iterable[str]) -> list[str]:
    """Three-character codes in ``codes`` whose category ``spec`` covers only in part."""
    parsed = parse_ranges(spec)
    matches = icd10_matcher(spec)
    partial = set()
    for code in codes:
        match = _ICD10.match(code)
        if not match or match.group(3) or matches(code):
            continue
        letter, number = match.group(1), int(match.group(2))
        if any(lo <= (letter, number, 10) and (letter, number, -1) <= hi for _part, lo, hi in parsed):
            partial.add(code)
    return sorted(partial)


def inside_external_causes(spec: str) -> tuple[bool, bool]:
    """Whether any part, and whether every part, of an ICD-10 ``spec`` lies inside the external causes (V to Y)."""
    inside = [lo[0] in "VWXY" and hi[0] in "VWXY" for _part, lo, hi in parse_ranges(spec)]
    return any(inside), all(inside)


def _categories(first: tuple[str, int], last: tuple[str, int]) -> Iterable[str]:
    letter, number = first
    while (letter, number) <= last:
        yield f"{letter}{number:02d}"
        number += 1
        if number == 100:
            letter, number = chr(ord(letter) + 1), 0


def covers_external_causes(spec: str) -> bool:
    """Whether ``spec`` covers all external causes, V01 to Y89, in one part or in several parts together."""
    matches = icd10_matcher(spec)
    return all(matches(code) for code in _categories(("V", 1), ("Y", 89)))


def touches_category(spec: str, code: str) -> bool:
    """Whether any part of ``spec`` includes the three-character category ``code`` in whole or in part."""
    letter, number = code[0], int(code[1:3])
    return any(lo <= (letter, number, 10) and (letter, number, -1) <= hi for _part, lo, hi in parse_ranges(spec))


def within_category(spec: str, code: str) -> bool:
    """Whether every part of ``spec`` lies inside the three-character category ``code`` ("Y34", "Y34.9", "103:Y34")."""
    letter, number = code[0], int(code[1:3])
    return all((letter, number, -1) <= lo and hi <= (letter, number, 10) for _part, lo, hi in parse_ranges(spec))


def external_lump(rows: list[Row], icd_list: str, sexes: tuple[str, ...] = ALL_SEXES) -> tuple[dict[str, int], int]:
    """Deaths coded Y34 and Y349, and deaths from all external causes (V01-Y89), for ``sexes`` (all by default).

    WHO's documentation says that Y34 and Y349 hold all external-cause deaths of a country that did not report
    detailed external causes, so a large share there means that narrower external causes cannot be counted.
    """
    lump: dict[str, int] = {}
    external = 0
    for code, deaths in deaths_by_code(rows, icd_list, sexes).items():
        match = _ICD10.match(code)
        if match and ("V", 0) <= (match.group(1), int(match.group(2))) <= ("Y", 89):
            external += deaths
            if code in ("Y34", "Y349") and deaths:
                lump[code] = deaths
    return lump, external


def deaths_by_code(rows: list[Row], icd_list: str, sexes: tuple[str, ...] = ALL_SEXES) -> Counter[str]:
    """All-ages deaths of every cause code of ``icd_list`` for ``sexes`` (all sexes together by default)."""
    totals: Counter[str] = Counter()
    for r in rows:
        if r.icd_list == icd_list and r.sex in sexes:
            totals[r.cause] += r.deaths[0] or 0
    return totals


def _three_character_refusal(
    spec: str, partial: list[str], totals: Counter[str], where: str, sexes: tuple[str, ...] = ALL_SEXES
) -> SourceError:
    """The refusal for a request that splits a category which the country reports at three characters."""
    described = []
    for code in partial:
        finer = sum(deaths for other, deaths in totals.items() if len(other) == 4 and other.startswith(code))
        if finer:
            described.append(
                f"{code} at three characters for {totals[code]:,} deaths and at four characters for {finer:,} deaths"
            )
        else:
            described.append(f"{code} only at three characters ({totals[code]:,} deaths)")
    whole = "the whole category" if len(partial) == 1 else "the whole categories"
    return SourceError(
        f"{where} reports {' and '.join(described)}, {sex_words(sexes)}, so {spec.strip().upper()} cannot be counted "
        f"exactly. Ask for {', '.join(partial)} to get {whole}. list_mortality_causes shows every code that is "
        "present."
    )


LIST_PREFERENCE = ["104", "10M", "103", "101", "UE1", "09B", "09A", "09N"]
# Lists whose rows are ICD-10 codes. WHO's documentation calls 10M the "ICD10 3 and 4 (detailed) character list" and
# says that a death given with a fourth character is not included in the three-character code, so its rows add up
# like those of lists 103 and 104.
DETAILED_LISTS = {"103", "104", "10M"}


def _label(start: int, end: int | None) -> str:
    if end is None:
        return f"{start}+"
    return str(start) if start == end else f"{start}-{end}"


def choose_list(rows: list[Row]) -> str:
    """The most detailed cause list present in ``rows``."""
    lists = {r.icd_list for r in rows}
    for name in LIST_PREFERENCE:
        if name in lists:
            return name
    return sorted(lists)[0]


def all_cause_rows(rows: list[Row], icd_list: str) -> list[Row]:
    """The all-causes rows of ``icd_list``; empty when the list has no such row in ``rows``."""
    code = ALL_CAUSES.get(icd_list)
    return [r for r in rows if r.icd_list == icd_list and r.cause == code] if code else []


def plain_icd10(cause: str, icd_list: str) -> str | None:
    """The ICD-10 request in ``cause``, or None for "all" and for a code of a condensed list.

    A code written with a detailed list, such as "103:U071", is the ICD-10 code U071, so it is read like the plain
    code and gets the same refusals. Only the all-causes code AAA of these lists stays a list code.
    """
    spec = cause.strip()
    if spec.lower() in ("all", "all causes", "*"):
        return None
    if ":" in spec:
        wanted_list, code = (x.strip().upper() for x in spec.split(":", 1))
        if wanted_list in DETAILED_LISTS and wanted_list == icd_list and code != "AAA":
            return code
        return None
    return spec


def list_code_collision(cause: str, icd_list: str, rows: list[Row]) -> str | None:
    """The bare code in ``cause`` when it reads as ICD-10 and is also a code of the condensed list ``icd_list``.

    ICD-9 list codes such as B00 to B56 and S06 are also valid ICD-10 codes with another meaning (B00 is herpes in
    ICD-10 and all causes in lists 09B and 09N), so such a string is never taken as the list code.
    """
    bare = cause.strip().upper().replace(" ", "")
    if icd_list in DETAILED_LISTS or not _ICD10.match(bare):
        return None
    return bare if any(r.icd_list == icd_list and r.cause.upper() == bare for r in rows) else None


def _list_meaning(code: str, names: dict[str, dict[str, Any]] | None) -> str:
    """What WHO's documentation calls ``code`` of a condensed list, as a clause, or "" when it is not known."""
    entry = (names or {}).get(code)
    if not entry or not entry.get("name"):
        return ""
    ranges = f"ICD-9 {entry['icd9']}" if entry.get("icd9") else ""
    ranges = ranges or (f"Basic Tabulation List items {entry['btl_items']}" if entry.get("btl_items") else "")
    return f" ({entry['name']!r} in WHO's documentation" + (f", {ranges})" if ranges else ")")


def _condensed_hint(
    spec: str, icd_list: str, codes: set[str], where: str, names: dict[str, dict[str, Any]] | None = None
) -> SourceError | None:
    """The answer to a code of a condensed or ICD-9 list written without its list, such as "CH07" for "09N:CH07".

    A code that cannot be read as ICD-10 (CH07, UE56) gets the hint to write it with its list. A code that is also
    a valid ICD-10 code (B00, S06) is read as ICD-10 and refused like any ICD-10 code in a condensed list; the
    refusal adds that the same string is a code of the list with another meaning, so the caller can choose.
    """
    bare = spec.upper().replace(" ", "")
    if bare not in codes:
        return None
    if not _ICD10.match(bare):
        return SourceError(
            f"{bare} is a code of the cause list {icd_list}, which {where} uses. Write it with the list, as "
            f"{icd_list}:{bare}. list_mortality_causes shows the codes that are present."
        )
    meaning = _list_meaning(bare, names)
    where_named = "" if meaning else " list_mortality_causes names it."
    return SourceError(
        f"{_condensed_list_error(icd_list)} {bare} was read as an ICD-10 code. The same string is also code {bare} "
        f"of list {icd_list}{meaning}, a different cause from ICD-10 {bare}.{where_named} Ask for "
        f"{icd_list}:{bare} only if that list item is the cause you mean."
    )


def select_cause(
    rows: list[Row],
    icd_list: str,
    cause: str,
    list1: dict[str, dict[str, Any]] | None = None,
    where: str = "This country-year",
    sexes: tuple[str, ...] = ALL_SEXES,
    list_names: dict[str, dict[str, Any]] | None = None,
) -> tuple[list[Row], str]:
    """Rows of ``icd_list`` that match ``cause``; returns them with a description of the match.

    ``list1`` (names and ICD-10 ranges of cause list 101, from WHO's documentation) lets ICD-10 ranges be answered
    for country-years that use the condensed list 101. ``where`` names the country and year in a refusal, and
    ``sexes`` are the sex codes the caller counts; the rows of the other sexes are returned too and the caller
    filters them. ``list_names`` (names of the codes of a condensed list, from WHO's documentation) lets a refusal
    name the list item that a bare ICD-10 code collides with.

    A request that splits a category which the country reports at three characters for these sexes is refused,
    because the rows cannot answer it exactly. Returning the matching four-character rows alone would give 0 or an
    undercount. A code written with a detailed list ("103:U071") is read like the plain ICD-10 code.
    """
    spec = cause.strip()
    in_list = [r for r in rows if r.icd_list == icd_list]
    if spec.lower() in ("all", "all causes", "*"):
        code = ALL_CAUSES.get(icd_list)
        found = all_cause_rows(rows, icd_list)
        if not found:
            # A total of 0 here would be read as "no deaths", so the absence of the row is an error.
            row = f"code {code} of list {icd_list}" if code else f"list {icd_list} is not one this server knows"
            raise SourceError(
                f"{where} has no all-causes row in the WHO Mortality Database files ({row}), so the total cannot "
                f"be read. list_mortality_causes shows the codes that are present. Ask for one of them as "
                f"{icd_list}:<code>."
            )
        return found, f"all causes (code {code} of list {icd_list})"
    if ":" in spec:
        wanted_list, code = (x.strip().upper() for x in spec.split(":", 1))
        if wanted_list != icd_list:
            plain = ""
            if wanted_list in DETAILED_LISTS and icd_list in DETAILED_LISTS:
                # AAA alone cannot be read, so the all-causes code is offered with the list of the country-year.
                plain = (
                    f" Ask for 'all' or {icd_list}:AAA."
                    if code == "AAA"
                    else f" Ask for {code} without the list prefix."
                )
            raise SourceError(
                f"This country-year uses cause list {icd_list}, so a code from list {wanted_list} cannot match.{plain}"
            )
        if icd_list in DETAILED_LISTS and code != "AAA":
            spec = code  # an ICD-10 code; read below like the plain code
        else:
            found = [r for r in in_list if r.cause.upper() == code]
            if icd_list == "101" and list1 is not None and not found:
                from who_europe_mcp._wmd_docs import check_absent

                check_absent([code], in_list, list1, sexes, where, f"101:{code}")
            return found, f"code {code} of list {icd_list}"
    condensed = icd_list not in DETAILED_LISTS and not (icd_list == "101" and list1 is not None)
    if condensed and spec:
        hint = _condensed_hint(spec, icd_list, {r.cause.upper() for r in in_list}, where, list_names)
        if hint is not None:
            raise hint
    try:
        matches = icd10_matcher(spec)  # also refuses an empty or unreadable cause with the usual message
    except SourceError:
        if not condensed or not spec.replace(",", "").strip():
            raise  # an empty cause keeps its own message
        raise _condensed_list_error(icd_list) from None
    if icd_list == "101" and list1 is not None:
        from who_europe_mcp._wmd_docs import list1_rows

        return list1_rows(in_list, spec, list1, sexes=sexes, where=where)
    if icd_list not in DETAILED_LISTS:
        raise _condensed_list_error(icd_list)
    totals = deaths_by_code(rows, icd_list, sexes)
    partial = [code for code in partial_categories(spec, totals) if totals[code] > 0]
    if partial:
        raise _three_character_refusal(spec, partial, totals, where, sexes)
    selected = [r for r in in_list if r.cause != "AAA" and matches(r.cause)]
    return selected, f"ICD-10 {spec.upper()} in list {icd_list}"


def _condensed_list_error(icd_list: str) -> SourceError:
    return SourceError(
        f"This country-year reports causes in the condensed list {icd_list}, which has no detailed ICD-10 codes. "
        f"Ask for 'all', or for a code of that list written as {icd_list}:<code> "
        f"(list_mortality_causes shows the codes present)."
    )


def _groups_for(row: Row) -> list[tuple[int, int | None, int]]:
    layout = AGE_FORMATS.get(row.age_format)
    if layout is None:
        raise SourceError(f"Unknown age format {row.age_format!r} in the raw file.")
    return [(start, end, row.deaths[n - 1] or 0) for n, start, end in layout]


def aggregate_by_age(rows: list[Row]) -> dict[str, Any]:
    """Sum deaths by age group across rows, merging to the coarsest common grouping when formats differ."""
    total = sum(r.deaths[0] or 0 for r in rows)
    unspecified = sum(r.deaths[25] or 0 for r in rows)
    formats = sorted({r.age_format for r in rows})
    per_row = [_groups_for(r) for r in rows]
    if not per_row or any(not g for g in per_row):
        return {
            "age_groups": [],
            "total": total,
            "unspecified_age": unspecified,
            "age_formats": formats,
            "merged": False,
            "infant": None,
        }
    starts = set.intersection(*({s for s, _, _ in groups} for groups in per_row))
    ordered = sorted(starts)
    bounds = {s: (ordered[i + 1] - 1 if i + 1 < len(ordered) else None) for i, s in enumerate(ordered)}
    sums = dict.fromkeys(ordered, 0)
    for groups in per_row:
        for start, _end, deaths in groups:
            key = max(s for s in ordered if s <= start)
            sums[key] += deaths
    age_groups = [
        {"age_group": _label(s, bounds[s]), "age_start": s, "age_end": bounds[s], "deaths": sums[s]} for s in ordered
    ]
    return {
        "age_groups": age_groups,
        "total": total,
        "unspecified_age": unspecified,
        "age_formats": formats,
        "merged": len({tuple(s for s, _, _ in g) for g in per_row}) > 1,
        "infant": infant_split(rows),
    }


def infant_split(rows: list[Row]) -> dict[str, Any] | None:
    """Neonatal (0-27 days) and postneonatal (28-364 days) deaths, when every row reports infant deaths by age."""
    if not rows or any(r.infant_format not in ("01", "02") for r in rows):
        return None
    if all(all(v is None for v in r.infant_deaths) for r in rows):
        return None
    neonatal = sum(sum(v or 0 for v in r.infant_deaths[:3]) for r in rows)
    postneonatal = sum((r.infant_deaths[3] or 0) for r in rows)
    infant_total = sum((r.deaths[1] or 0) for r in rows)
    return {
        "neonatal": neonatal,
        "postneonatal": postneonatal,
        "age_0_deaths": infant_total,
        "consistent": neonatal + postneonatal == infant_total,
    }
