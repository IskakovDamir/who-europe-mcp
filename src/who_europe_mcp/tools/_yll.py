"""The years-of-life-lost calculator."""

from __future__ import annotations

import math
import os
from typing import Annotated, Any

from pydantic import Field

from who_europe_mcp import _yll
from who_europe_mcp._http import SourceError
from who_europe_mcp._source import utc_now, yll_source
from who_europe_mcp.mcp import mcp
from who_europe_mcp.tools._mortality import get_deaths_by_age
from who_europe_mcp.tools._params import LIFE_TABLES, UNSPECIFIED_AGE, WMD_COUNTRY_DESCRIPTION, Cause, Sex, read_only

GBD_ENV = "WHO_EUROPE_MCP_GBD_LIFE_TABLE"


async def _table(
    life_table: str,
    life_table_path: str | None,
    custom_life_table: list[dict[str, Any]] | None,
    custom_citation: str | None,
) -> _yll.LifeTable:
    name = (life_table or "who_ghe").strip().lower()
    if name == "who_ghe":
        return await _yll.load_who_ghe()
    if name == "gbd":
        path = life_table_path or os.environ.get(GBD_ENV)
        if not path:
            raise SourceError(
                "The GBD reference life table cannot be shipped or downloaded by this server: IHME's user agreement "
                "does not allow redistribution and the file sits behind a login. With your own IHME account, "
                "download 'Theoretical Minimum Risk Life Table [CSV]' (IHME_GBD_2023_DEMOGRAPHICS_1950_2023_TMRLT_"
                "Y2025M06D09.CSV) from the Files tab of the GHDx record "
                "https://ghdx.healthdata.org/record/ihme-data/gbd-2023-demographics-1950-2023, then pass its path "
                f"as life_table_path or set {GBD_ENV}."
            )
        return _yll.load_life_table_csv(path)
    if name == "custom":
        if not custom_life_table:
            raise SourceError(
                'life_table="custom" needs custom_life_table rows such as {"age": 0, "life_expectancy": 86}.'
            )
        return _yll.custom_table(custom_life_table, custom_citation)
    raise SourceError(
        f"Unknown life_table {life_table!r}. Use one of {', '.join(LIFE_TABLES)}; who_ghe is the default."
    )


def _count(value: Any, what: str) -> float:
    """A number of deaths, which has to be a finite number that is zero or more."""
    number = float(value)
    if not math.isfinite(number) or number < 0:
        raise SourceError(f"{what} must be a number that is zero or more; got {value!r}.")
    return number


def _groups(rows: list[dict[str, Any]]) -> list[_yll.AgeGroup]:
    groups = []
    for row in rows:
        try:
            if "age_start" in row:
                start, end = int(row["age_start"]), (None if row.get("age_end") is None else int(row["age_end"]))
            else:
                start, end = _yll.parse_age_group(row["age_group"])
            float(row["deaths"])
        except (KeyError, TypeError, ValueError) as exc:
            raise SourceError(
                'Each deaths row needs "deaths" and either "age_group" ("0", "1-4", "85+") or "age_start" and '
                f'"age_end"; could not read {row!r}.'
            ) from exc
        if start < 0 or (end is not None and end < start):
            raise SourceError(f"The age group in {row!r} ends before it starts or starts below age 0.")
        what = f"The deaths of age group {row.get('age_group', start)}"
        groups.append(_yll.AgeGroup(start, end, _count(row["deaths"], what)))
    groups.sort(key=lambda g: g.start)
    for a, b in zip(groups, groups[1:], strict=False):
        if a.end is None or a.end >= b.start:
            raise SourceError(f"The age groups {a.label} and {b.label} overlap.")
    return groups


def _supplied_infant(groups: list[_yll.AgeGroup], infant_deaths: dict[str, float]) -> dict[str, Any]:
    """Check a caller's neonatal and postneonatal split against the deaths of age group 0."""
    try:
        neonatal, postneonatal = float(infant_deaths["neonatal"]), float(infant_deaths["postneonatal"])
    except (KeyError, TypeError, ValueError) as exc:
        raise SourceError('infant_deaths must be {"neonatal": number, "postneonatal": number}.') from exc
    neonatal, postneonatal = _count(neonatal, "Neonatal deaths"), _count(postneonatal, "Postneonatal deaths")
    age0 = [g for g in groups if g.start == 0 and g.end == 0]
    if not age0:
        raise SourceError('infant_deaths needs an age group "0" in deaths to split.')
    if abs(neonatal + postneonatal - age0[0].deaths) > 1e-6 * max(1.0, age0[0].deaths):
        raise SourceError(
            f"infant_deaths add up to {neonatal + postneonatal:g}, but age group 0 has {age0[0].deaths:g} deaths."
        )
    return {"neonatal": neonatal, "postneonatal": postneonatal, "age_0_deaths": age0[0].deaths, "consistent": True}


@mcp.tool(annotations=read_only("Compute years of life lost"))
async def compute_years_of_life_lost(
    country: Annotated[
        str | None,
        Field(
            description="The country whose registered deaths are read from the WHO Mortality Database. "
            f"{WMD_COUNTRY_DESCRIPTION} Leave it out when you supply deaths."
        ),
    ] = None,
    year: Annotated[
        int | None, Field(description="Calendar year of death, for example 2019. Needed together with country.")
    ] = None,
    cause: Cause = "all",
    sex: Sex = "ALL",
    deaths: Annotated[
        list[dict[str, Any]] | None,
        Field(
            description='Your own deaths by age group, as rows such as {"age_group": "1-4", "deaths": 12} or '
            '{"age_start": 85, "age_end": null, "deaths": 3}. With the who_ghe table give age "0" and "1-4" as '
            "separate rows and older ages in five-year groups."
        ),
    ] = None,
    unspecified_age_deaths: Annotated[
        float, Field(description="Deaths of unknown age that belong to the deaths you supply; zero or more.")
    ] = 0,
    life_table: Annotated[
        str,
        Field(
            description="Reference life table: who_ghe (WHO Global Health Estimates standard loss function, the "
            "default), gbd (a CSV you downloaded from IHME, see life_table_path) or custom (rows in "
            "custom_life_table).",
            json_schema_extra={"enum": list(LIFE_TABLES)},
        ),
    ] = "who_ghe",
    life_table_path: Annotated[
        str | None,
        Field(description="Path on this machine of the GBD reference life table CSV, for life_table gbd."),
    ] = None,
    custom_life_table: Annotated[
        list[dict[str, Any]] | None,
        Field(
            description='Rows for life_table custom, either {"age": 0, "life_expectancy": 86.0} by exact age or '
            '{"age_group": "45-49", "loss_per_death": 40.1} for the age groups of your deaths.'
        ),
    ] = None,
    custom_citation: Annotated[
        str | None, Field(description="Citation of the custom life table, repeated in the answer.")
    ] = None,
    unspecified_age: Annotated[
        str,
        Field(
            description="What to do with deaths of unknown age: redistribute spreads them over the age groups in "
            "proportion to the deaths of known age, exclude leaves them out.",
            json_schema_extra={"enum": list(UNSPECIFIED_AGE)},
        ),
    ] = "redistribute",
    infant_deaths: Annotated[
        dict[str, float] | None,
        Field(
            description='With your own deaths, the split of age group "0" as {"neonatal": n, "postneonatal": p}, '
            "adding up to its deaths."
        ),
    ] = None,
) -> dict[str, Any]:
    """Compute years of life lost (YLL): deaths in each age group times the remaining life expectancy at that age.

    Give either ``country`` and ``year`` (with optional ``cause`` and ``sex``, read from the WHO Mortality Database
    exactly as in get_deaths_by_age), or your own ``deaths`` as [{"age_group": "1-4", "deaths": 12}, ...] plus any
    ``unspecified_age_deaths``. With your own deaths, ``infant_deaths`` as {"neonatal": n, "postneonatal": p} (adding
    up to the deaths of age group "0") lets the WHO GHE table value the two parts of age 0 separately.

    Reference life tables (``life_table``):
    - "who_ghe" (default): the WHO Global Health Estimates standard loss function, Table 2.1 of WHO's GHE 2000-2023
      methods report. The table is read from WHO's PDF on your machine; no values ship with this server.
    - "gbd": the GBD reference life table, read from a CSV you download from IHME yourself (``life_table_path`` or
      the WHO_EUROPE_MCP_GBD_LIFE_TABLE variable), since IHME does not allow redistribution.
    - "custom": ``custom_life_table`` rows, either {"age": exact age, "life_expectancy": years} or
      {"age_group": "45-49", "loss_per_death": years} matching your deaths' age groups, cited with ``custom_citation``.

    With "who_ghe", age 0 is valued with separate neonatal and postneonatal values when the data split infant deaths,
    and groups at 85 and above use the 85+ value. With life expectancy by exact age, closed groups use the midpoint
    and open groups the starting age plus 2.5 years. Deaths of unspecified age are spread in proportion to the deaths
    of known age unless ``unspecified_age`` is "exclude". YLL here are undiscounted and not age-weighted.

    With "who_ghe", give age "0" and ages "1-4" as separate rows and older ages in five-year groups; a group such as
    "0-4" is refused. Deaths have to be zero or more. A refusal from get_deaths_by_age is passed on unchanged, a
    cause without deaths in the files gets an error that says so, and so do deaths that a country reports without
    ages. The caveats of the deaths, such as WHO's statement on Y34, are repeated in ``source.caveats``.

    Example call: compute_years_of_life_lost(country="KGZ", year=2019, cause="I20-I25")
    """
    computed_at = utc_now()
    unspecified_age = (unspecified_age or "redistribute").strip().lower()
    if unspecified_age not in UNSPECIFIED_AGE:
        raise SourceError(f"Unknown unspecified_age {unspecified_age!r}. Use one of {', '.join(UNSPECIFIED_AGE)}.")
    infant = None
    deaths_source: dict[str, Any] | str
    query: dict[str, Any] = {}
    # The deaths are read before the life table, so that a refusal about them needs no download of the table.
    if deaths:
        groups = _groups(deaths)
        deaths_source = "deaths supplied in the tool call"
        unspecified = _count(unspecified_age_deaths or 0, "unspecified_age_deaths")
        if infant_deaths is not None:
            infant = _supplied_infant(groups, infant_deaths)
    else:
        if not country or year is None:
            raise SourceError("Give country and year (to read deaths from the WHO Mortality Database) or deaths.")
        data = await get_deaths_by_age(country=country, year=int(year), cause=cause, sex=sex)
        place = f"{data['country']['name']} in {data['year']}"
        if data["total"] == 0:
            raise SourceError(
                f"The WHO Mortality Database files hold no deaths for {place} under the cause {cause!r} "
                f"({data['cause']['matched']}; sex {data['sex']}), so there are no years of life lost to compute. "
                "list_mortality_causes shows the codes that have deaths."
            )
        if not data["age_groups"]:
            raise SourceError(
                f"{place} reports its {data['total']:,} deaths for this cause without a breakdown by age (age "
                f"format {', '.join(data['age_format']['codes'])}: {data['age_format']['description']}), so YLL "
                "cannot be computed from the files."
            )
        groups = [_yll.AgeGroup(g["age_start"], g["age_end"], g["deaths"]) for g in data["age_groups"]]
        infant = data["infant"]
        unspecified = float(data["unspecified_age"])
        deaths_source = data["source"]
        query = {
            "country": data["country"],
            "year": data["year"],
            "sex": data["sex"],
            "cause": data["cause"],
            "ill_defined_share": data["ill_defined_share"],
        }
    table = await _table(life_table, life_table_path, custom_life_table, custom_citation)
    result = _yll.compute(
        table, groups, infant=infant, unspecified_age_deaths=unspecified, unspecified_age=unspecified_age
    )
    life_table_info = table.describe()
    return {
        **({"query": query} if query else {}),
        "life_table": life_table_info,
        **result,
        "computed_at": computed_at,
        # Kept for callers of 0.1.x; "source" carries the same deaths source and will replace it in 0.2.0.
        "deaths_source": deaths_source,
        "source": yll_source(
            deaths=deaths_source if isinstance(deaths_source, dict) else None,
            life_table=life_table_info,
            computed_at=computed_at,
        ),
    }
