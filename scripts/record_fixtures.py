"""Record the WHO/Europe API answers that the offline tests replay.

Run from the repository root with network access:

    uv run python scripts/record_fixtures.py

Large catalogue answers are trimmed to a subset so the fixtures stay small. The recorded answers are WHO data;
see tests/fixtures/who_europe/README.md for their licence.
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx

BASE = "https://dw.euro.who.int/api/v5"
OUT = Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "who_europe"
KEEP_WORDS = ("all causes", "heart", "cerebrovascular", "mid-year population")

REQUESTS: list[tuple[str, dict[str, str]]] = [
    ("/version", {}),
    ("/data_sets", {}),
    ("/data_sets/HFAMDB", {}),
    ("/measures", {}),
    ("/countries", {}),
    ("/country_groups", {}),
    ("/country_groups/CARINFONET", {}),
    ("/measures/HFAMDB_113", {"output": "metadata,notes,data_sets,dimensions,classifications"}),
    ("/measures/HFAMDB_98", {"output": "data,data_sets", "filter": "COUNTRY:CARINFONET;YEAR:2013-2019"}),
    ("/measures/HFAMDB_113", {"output": "data,data_sets", "filter": "COUNTRY:CARINFONET;YEAR:2009-2019;SEX:ALL"}),
    ("/measures/HFAMDB_113", {"output": "data,data_sets", "filter": "COUNTRY_GRP:WHO_EURO;YEAR:2009-2019;SEX:ALL"}),
]


def key(path: str, params: dict[str, str]) -> str:
    """Canonical key for a request, shared with the test transport."""
    query = "&".join(f"{k}={v}" for k, v in sorted(params.items()))
    return f"{path}?{query}" if query else path


def keep(measure: dict) -> bool:
    """Keep the measures the tests search for."""
    name = f"{measure.get('short_name', '')} {measure.get('full_name', '')}".lower()
    return any(word in name for word in KEEP_WORDS)


def trim(path: str, answer):
    """Trim large catalogue answers to the kept measures."""
    if path == "/measures":
        return [m for m in answer if keep(m)]
    if path.startswith("/data_sets/"):
        return {**answer, "measures": [m for m in answer.get("measures", []) if keep(m)]}
    return answer


def main() -> None:
    """Record every request in REQUESTS and write index.json."""
    OUT.mkdir(parents=True, exist_ok=True)
    index = {}
    with httpx.Client(base_url=BASE, timeout=120) as client:
        for n, (path, params) in enumerate(REQUESTS):
            response = client.get(path, params=params)
            response.raise_for_status()
            name = f"{n:02d}{path.replace('/', '_')}.json"
            (OUT / name).write_text(json.dumps(trim(path, response.json()), indent=1, ensure_ascii=False) + "\n")
            index[key(path, params)] = name
            print(response.request.url, "->", name)
    (OUT / "index.json").write_text(json.dumps(index, indent=1) + "\n")


if __name__ == "__main__":
    main()
