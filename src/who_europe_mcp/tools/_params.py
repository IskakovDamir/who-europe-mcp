"""Parameter types and tool annotations shared by the tools.

Every parameter carries a description in the input schema, and parameters with a fixed set of values list them as an
enumeration there. The tools check those values themselves, without regard to case, so that a wrong value gets a
plain sentence that names the accepted ones.
"""

from __future__ import annotations

from typing import Annotated, Any

from mcp.types import ToolAnnotations
from pydantic import Field

SEX_VALUES = ("MALE", "FEMALE", "ALL")
LIFE_TABLES = ("who_ghe", "gbd", "custom")
UNSPECIFIED_AGE = ("redistribute", "exclude")


def read_only(title: str) -> ToolAnnotations:
    """Annotations for a tool that only reads from WHO; its one side effect is the download cache on this machine."""
    return ToolAnnotations(
        title=title, read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True
    )


def _enum(values: tuple[str, ...]) -> dict[str, Any]:
    return {"enum": list(values)}


MeasureCode = Annotated[
    str, Field(description="Measure code such as HFAMDB_98 or HFA_43. search_measures finds the code of an indicator.")
]
Countries = Annotated[
    list[str] | None,
    Field(
        description="Country codes such as KAZ or UZB, or group codes such as CARINFONET, which expand to their "
        "member countries. list_countries shows the codes."
    ),
]
RegionalAverages = Annotated[
    list[str] | None,
    Field(description='Group codes whose WHO/Europe average is wanted, for example ["WHO_EURO"].'),
]
DimensionFilters = Annotated[
    dict[str, str] | None,
    Field(
        description='Other dimensions by code, for example {"AGE_GRP_LIST": "TOTAL"}. get_measure_metadata lists the '
        "dimensions of a measure and their codes."
    ),
]
Sex = Annotated[
    str,
    Field(
        description="MALE, FEMALE or ALL. In the WHO Mortality Database tools, ALL includes deaths with sex not "
        "stated.",
        json_schema_extra=_enum(SEX_VALUES),
    ),
]
SexItem = Annotated[str, Field(json_schema_extra=_enum(SEX_VALUES))]
WmdCountry = Annotated[
    str,
    Field(
        description="ISO3 code of a country, for example KAZ, KGZ, TJK, TKM or UZB. The WHO Mortality Database "
        "files are read for the 53 countries of the WHO European Region, Canada and the United States."
    ),
]
WmdYear = Annotated[int, Field(description="Calendar year of death, for example 2019.")]
Cause = Annotated[
    str,
    Field(
        description='"all" for all causes; ICD-10 codes or ranges such as "I20-I25", "C00-C97,D00-D48" or "U07"; or a '
        'code of the cause list that the country-year uses, written "101:1067", "09B:B27", "09N:CH07" or '
        '"UE1:CH09". list_mortality_causes shows the list and the codes of a country-year.'
    ),
]
