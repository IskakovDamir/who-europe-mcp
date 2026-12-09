"""Years of life lost: reference life tables and the calculation.

No life table values ship with this package. The licence of the WHO GHE standard loss function is unclear and the
IHME GBD reference life table may not be redistributed, so the WHO table is read from WHO's own PDF on the user's
machine and the GBD table from a file the user downloads from IHME with their own account.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from who_europe_mcp import _cache
from who_europe_mcp._http import HttpClient, SourceError
from who_europe_mcp._source import iso_time

GHE_PDF_URL = (
    "https://cdn.who.int/media/docs/default-source/gho-documents/global-health-estimates/ghe2023_daly_methods.pdf"
)
GHE_PDF_SHA256 = "ce928a753647d82809fa85f3c3b52ab849b77dee5132414e5445f704de30d39c"
GHE_CITATION = (
    "World Health Organization. WHO methods and data sources for global burden of disease estimates 2000-2023. "
    "Global Health Estimates Technical Paper WHO/HSD/DDA/GHE/2026.3. Geneva: WHO; September 2026. Table 2.1, "
    "standard loss function, WHO GHE, persons."
)
GHE_LABELS = ["Neonatal", "Postneonatal", "1-4"] + [f"{a}-{a + 4}" for a in range(5, 85, 5)] + ["85+"]
# GHDx's suggested citation for the record, and the source line that IHME's Free-of-Charge Non-Commercial User
# Agreement (section 6) requires in any publication that includes or is derived from IHME data (both read 2026-12-08).
GBD_CITATION_HINT = (
    "Global Burden of Disease Collaborative Network, Institute for Health Metrics and Evaluation (IHME). Global "
    "Burden of Disease Study 2023 (GBD 2023) Demographics 1950-2023 (theoretical minimum risk life table). Seattle, "
    "United States of America: Institute for Health Metrics and Evaluation (IHME), 2025. "
    "https://doi.org/10.6069/6HTR-RB51. Source: Institute for Health Metrics and Evaluation. Used with permission. "
    "All rights reserved."
)
PARSER_VERSION = 1
_ROW = re.compile(r"^\s*(Neonatal|Postneonatal|\d{1,2}-\d{1,2}|85\+)\s+((?:[\d]+[.,]\d+\s+){5}[\d]+[.,]\d+)\s*$")


@dataclass
class LifeTable:
    """A reference life table, either as loss values per age group or as life expectancy by exact age."""

    name: str
    citation: str
    obtained_from: str
    group_values: dict[str, float] = field(default_factory=dict)
    exact_ages: list[tuple[float, float]] = field(default_factory=list)
    custom_groups: dict[str, float] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    retrieved_at: str | None = None  # when the server downloaded the table from its publisher, if it did

    def describe(self) -> dict[str, Any]:
        """Metadata about the table for the response (no values)."""
        if self.custom_groups:
            kind = "loss per death by age group, supplied by the caller"
        elif self.group_values:
            kind = "loss per death by age group"
        else:
            kind = "life expectancy by exact age"
        return {
            "name": self.name,
            "kind": kind,
            "citation": self.citation,
            "obtained_from": self.obtained_from,
            "retrieved_at": self.retrieved_at,
            "notes": self.notes,
        }

    def life_expectancy_at(self, age: float) -> float:
        """Life expectancy at an exact age, by linear interpolation between the table's ages."""
        ages = self.exact_ages
        if age <= ages[0][0]:
            return ages[0][1]
        for (a0, e0), (a1, e1) in zip(ages, ages[1:], strict=False):
            if a0 <= age <= a1:
                return e0 + (e1 - e0) * (age - a0) / (a1 - a0)
        return ages[-1][1]


def parse_ghe_table(text: str) -> tuple[dict[str, float], list[str]]:
    """Read the WHO GHE column of Table 2.1 from the PDF's text; return the values and any corrections made."""
    start = text.find("Table 2.1 Standard loss functions")
    if start < 0:
        raise SourceError("Table 2.1 was not found in the WHO GHE methods PDF; the document layout may have changed.")
    values: dict[str, float] = {}
    corrections: list[str] = []
    for line in text[start:].splitlines():
        match = _ROW.match(line)
        if not match:
            if values and len(values) == len(GHE_LABELS):
                break
            continue
        label, numbers = match.group(1), match.group(2).split()
        raw = numbers[-1]
        if "," in raw:
            corrections.append(f'The PDF prints the {label} value as "{raw}"; it is read as {raw.replace(",", ".")}.')
        values[label] = float(raw.replace(",", "."))
    if list(values) != GHE_LABELS:
        raise SourceError(
            f"Table 2.1 in the WHO GHE methods PDF did not have the expected age groups (found {list(values)})."
        )
    series = [values[label] for label in GHE_LABELS]
    if any(b >= a for a, b in zip(series, series[1:], strict=False)):
        raise SourceError("The WHO GHE loss values read from the PDF do not decrease with age; refusing to use them.")
    return values, corrections


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


@_cache.guarded
async def load_who_ghe(http: HttpClient | None = None) -> LifeTable:
    """Download WHO's GHE methods PDF into the cache (once) and read the standard loss function from Table 2.1."""
    folder = _cache.cache_dir() / "life-tables"
    pdf = folder / "ghe2023_daly_methods.pdf"
    if not pdf.exists():
        response = await (http or HttpClient(timeout=120.0)).get(GHE_PDF_URL)
        _cache.write_atomic(pdf, response.content)
    data = pdf.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    parsed_path = folder / "who_ghe_2023.json"
    parsed = _cache.read_json(parsed_path)
    if parsed and (parsed.get("sha256") != digest or parsed.get("parser") != PARSER_VERSION):
        parsed = None
    if parsed is None:
        values, corrections = parse_ghe_table(_pdf_text(data))
        parsed = {"sha256": digest, "parser": PARSER_VERSION, "values": values, "corrections": corrections}
        _cache.write_atomic(parsed_path, json.dumps(parsed))
    notes = list(parsed["corrections"])
    if digest != GHE_PDF_SHA256:
        notes.append(
            f"The PDF downloaded from WHO (sha256 {digest[:12]}...) differs from the version this server was "
            f"checked against (sha256 {GHE_PDF_SHA256[:12]}...); WHO may have revised it."
        )
    return LifeTable(
        name="who_ghe",
        citation=GHE_CITATION,
        obtained_from=f"{GHE_PDF_URL} (read on this machine, sha256 {digest})",
        group_values=parsed["values"],
        notes=notes,
        # The PDF is downloaded once and kept, so the time of its download is the time the file was written.
        retrieved_at=iso_time(pdf.stat().st_mtime),
    )


_AGE_TEXT = re.compile(r"(\d+(?:\.\d+)?)")


def _age_start(value: str) -> float | None:
    text = value.strip().lower()
    if text in ("<1 year", "under 1", "<1", "0-1", "early neonatal", "birth"):
        return 0.0
    match = _AGE_TEXT.search(text)
    return float(match.group(1)) if match else None


def load_life_table_csv(path: str, *, name: str = "gbd", citation: str = GBD_CITATION_HINT) -> LifeTable:
    """Read life expectancy by age from a CSV file, such as the IHME GBD reference life table.

    The file needs one column with the age (a number such as 0, 1, 5, or text such as "<1 year" or "95 plus") and one
    with life expectancy. Recognised column names: age, age_group_name, age_group, age_start, precise_age for the
    age, and life_expectancy, ex, val, mean, value for life expectancy (case does not matter, and a space or hyphen
    counts as an underscore, so IHME's GBD 2023 header "Age,Life Expectancy" is read as it is).
    """
    file = Path(path).expanduser()
    if not file.is_file():
        raise SourceError(f"Life table file {str(file)!r} does not exist.")
    try:
        text = file.read_text(encoding="utf-8-sig")
        digest = hashlib.sha256(file.read_bytes()).hexdigest()
    except (OSError, UnicodeDecodeError) as exc:
        raise SourceError(f"Life table file {str(file)!r} could not be read as UTF-8 text ({exc}).") from exc
    with io.StringIO(text, newline="") as handle:
        reader = csv.DictReader(handle)
        # IHME's GBD 2023 file is headed "Age,Life Expectancy", so spaces and hyphens count as underscores.
        columns = {re.sub(r"[\s-]+", "_", c.strip().lower()): c for c in reader.fieldnames or []}
        age_col = next(
            (columns[c] for c in ("precise_age", "age_start", "age", "age_group_name", "age_group") if c in columns),
            None,
        )
        le_col = next((columns[c] for c in ("life_expectancy", "ex", "val", "mean", "value") if c in columns), None)
        if age_col is None or le_col is None:
            raise SourceError(
                f"Could not find an age column and a life expectancy column in {file.name}; columns are "
                f"{reader.fieldnames}. Rename them to 'age' and 'life_expectancy'."
            )
        pairs = []
        for row in reader:
            age = _age_start(row[age_col])
            try:
                le = float(row[le_col])
            except (TypeError, ValueError):
                continue
            if age is not None:
                pairs.append((age, le))
    pairs = sorted(dict(pairs).items())
    if len(pairs) < 2:
        raise SourceError(f"{file.name} has fewer than two usable rows of age and life expectancy.")
    return LifeTable(
        name=name,
        citation=citation,
        obtained_from=f"local file {file} (sha256 {digest})",
        exact_ages=[(float(a), float(e)) for a, e in pairs],
    )


def custom_table(rows: list[dict[str, Any]], citation: str | None) -> LifeTable:
    """A table supplied by the caller.

    Rows are either life expectancy by exact age, [{"age": 0, "life_expectancy": 86.0}, ...], or loss per death by
    age group, [{"age_group": "0-4", "loss_per_death": 89.41}, ...], which must then match the deaths' age groups.
    """
    citation = citation or "Life table supplied by the caller (no citation given)."
    if rows and all("age_group" in row for row in rows):
        groups: dict[str, float] = {}
        for row in rows:
            try:
                start, end = parse_age_group(row["age_group"])
                groups[AgeGroup(start, end, 0).label] = float(row["loss_per_death"])
            except (KeyError, TypeError, ValueError) as exc:
                raise SourceError(
                    'Each grouped row needs "age_group" (such as "0-4" or "85+") and "loss_per_death".'
                ) from exc
        return LifeTable(
            name="custom", citation=citation, obtained_from="supplied in the tool call", custom_groups=groups
        )
    pairs = []
    for row in rows:
        try:
            pairs.append((float(row["age"]), float(row["life_expectancy"])))
        except (KeyError, TypeError, ValueError) as exc:
            raise SourceError('Each custom life table row needs numeric "age" and "life_expectancy".') from exc
    if len(pairs) < 2:
        raise SourceError("A custom life table needs at least two rows.")
    return LifeTable(
        name="custom", citation=citation, obtained_from="supplied in the tool call", exact_ages=sorted(pairs)
    )


@dataclass
class AgeGroup:
    """Deaths in one age group; ``end`` is None for an open-ended group such as 85+."""

    start: int
    end: int | None
    deaths: float

    @property
    def label(self) -> str:
        if self.end is None:
            return f"{self.start}+"
        return str(self.start) if self.start == self.end else f"{self.start}-{self.end}"


def parse_age_group(text: str) -> tuple[int, int | None]:
    """Read labels such as "0", "1-4", "85+", "95 plus" into (start, end)."""
    value = str(text).strip().lower().replace(" ", "")
    if value.endswith("+") or value.endswith("plus"):
        return int(value.rstrip("+").removesuffix("plus")), None
    if "-" in value:
        a, b = value.split("-", 1)
        return int(a), int(b)
    return int(value), int(value)


def _ghe_value(table: LifeTable, group: AgeGroup) -> tuple[float, str]:
    """Loss per death for a group under the WHO GHE loss function, and how it was obtained."""
    values = table.group_values
    start, end = group.start, group.end
    if start == 0 and end == 0:
        mean = (values["Neonatal"] + values["Postneonatal"]) / 2
        return mean, "age 0 without a neonatal breakdown: mean of the neonatal and postneonatal values"
    if start >= 85:
        return values["85+"], "85+ value"
    if start == 0:
        raise SourceError(
            f"The age group {group.label} cannot be valued with the WHO GHE loss function, which has one value for "
            'the first year of life and another for ages 1 to 4. Give the deaths of age "0" and of ages "1-4" as '
            "two rows, and any older ages in five-year groups."
        )
    if end is None:
        raise SourceError(
            f"The open age group {group.label} is wider than the WHO GHE loss function allows: it splits ages from "
            f"{start} into separate groups up to 85+. Supply deaths with finer age groups."
        )
    if 1 <= start and end <= 4:
        return values["1-4"], "1-4 value"
    if start % 5 == 0 and end == start + 4:
        return values[f"{start}-{end}"], "matching group"
    if start % 5 == 0 and (end + 1) % 5 == 0 and end < 85:
        parts = [values[f"{a}-{a + 4}"] for a in range(start, end + 1, 5)]
        return sum(parts) / len(parts), "mean of the five-year values inside the group (approximation)"
    raise SourceError(f"The age group {group.label} does not line up with the WHO GHE age groups.")


def _exact_value(table: LifeTable, group: AgeGroup) -> tuple[float, str]:
    if group.start == 0 and group.end == 0:
        return table.life_expectancy_at(0.0), "life expectancy at age 0"
    if group.end is None:
        age = group.start + 2.5
        return table.life_expectancy_at(age), f"life expectancy at {age:g} (open group: start plus 2.5 years)"
    age = (group.start + group.end + 1) / 2
    return table.life_expectancy_at(age), f"life expectancy at the group midpoint {age:g}"


def compute(
    table: LifeTable,
    groups: list[AgeGroup],
    *,
    infant: dict[str, Any] | None = None,
    unspecified_age_deaths: float = 0,
    unspecified_age: str = "redistribute",
) -> dict[str, Any]:
    """YLL by age group and in total."""
    if unspecified_age not in ("redistribute", "exclude"):
        raise SourceError('unspecified_age must be "redistribute" or "exclude".')
    known = sum(g.deaths for g in groups)
    factor = 1.0
    notes = []
    if unspecified_age_deaths:
        if unspecified_age == "redistribute" and known > 0:
            factor = (known + unspecified_age_deaths) / known
            notes.append(
                f"{unspecified_age_deaths:g} deaths of unspecified age were spread over the age groups in proportion "
                "to the deaths of known age."
            )
        else:
            notes.append(f"{unspecified_age_deaths:g} deaths of unspecified age were left out.")
    rows = []
    total_deaths = 0.0
    total = 0.0
    for group in groups:
        deaths = group.deaths * factor
        if table.group_values and group.start == 0 and group.end == 0 and infant and infant.get("consistent"):
            neonatal = infant["neonatal"] * factor
            postneonatal = infant["postneonatal"] * factor
            value_n, value_p = table.group_values["Neonatal"], table.group_values["Postneonatal"]
            yll = neonatal * value_n + postneonatal * value_p
            loss = yll / deaths if deaths else value_n
            method = "neonatal and postneonatal deaths valued separately"
        elif table.custom_groups:
            if group.label not in table.custom_groups:
                raise SourceError(
                    f"The supplied table has no value for age group {group.label}; it has "
                    f"{', '.join(table.custom_groups)}."
                )
            loss, method = table.custom_groups[group.label], "value supplied for this age group"
            yll = deaths * loss
        else:
            loss, method = _ghe_value(table, group) if table.group_values else _exact_value(table, group)
            yll = deaths * loss
        total_deaths += deaths
        total += yll
        rows.append(
            {
                "age_group": group.label,
                "deaths": round(deaths, 4),
                "loss_per_death": round(loss, 4),
                "yll": round(yll, 4),
                "method": method,
            }
        )
    return {
        "by_age": rows,
        "deaths_used": round(total_deaths, 4),
        "yll_total": round(total, 2),
        "yll_per_death": round(total / total_deaths, 4) if total_deaths else None,
        "unspecified_age": {"deaths": unspecified_age_deaths, "handling": unspecified_age},
        "notes": notes,
    }
