"""Record the WHO/Europe API answers that the offline tests replay.

Run from the repository root with network access:

    uv run python scripts/record_fixtures.py            # every answer
    uv run python scripts/record_fixtures.py --russian  # only the answers with lang=RU, added to index.json

Large catalogue answers are trimmed to a subset so the fixtures stay small. The recorded answers are WHO data;
see tests/fixtures/who_europe/README.md for their licence.
"""

from __future__ import annotations

import json
import sys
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


RU = {"lang": "RU"}
# Russian answers: names with Latin look-alike letters (HFA_1), truncated full names (HFA_221 to HFA_235) and
# HFA-MDB measures, whose names have no Russian version.
KEEP_CODES_RU = {"HFA_1", "HFA_107", "HFA_221", "HFA_227", "HFA_275", "HFA_284", "HFAMDB_799", "HFAMDB_852"}
RU_REQUESTS: list[tuple[str, dict[str, str]]] = [
    ("/data_sets", RU),
    ("/data_sets/HFAMDB", RU),
    ("/measures", RU),
    ("/countries", RU),
    ("/country_groups", RU),
    ("/country_groups/CARINFONET", RU),
    ("/measures/HFA_275", {"output": "metadata,notes,data_sets,dimensions,classifications", **RU}),
    ("/measures/HFAMDB_113", {"output": "metadata,notes,data_sets,dimensions,classifications", **RU}),
]


def key(path: str, params: dict[str, str]) -> str:
    """Canonical key for a request, shared with the test transport."""
    query = "&".join(f"{k}={v}" for k, v in sorted(params.items()))
    return f"{path}?{query}" if query else path


def keep(measure: dict) -> bool:
    """Keep the measures the tests search for."""
    name = f"{measure.get('short_name', '')} {measure.get('full_name', '')}".lower()
    return any(word in name for word in KEEP_WORDS)


def keep_ru(measure: dict, english: set[str]) -> bool:
    """Keep the Russian answers of the measures kept in English, and the measures named in KEEP_CODES_RU."""
    return measure.get("code") in english or measure.get("code") in KEEP_CODES_RU


def trim(path: str, answer):
    """Trim large catalogue answers to the kept measures."""
    if path == "/measures":
        return [m for m in answer if keep(m)]
    if path.startswith("/data_sets/"):
        return {**answer, "measures": [m for m in answer.get("measures", []) if keep(m)]}
    return answer


def trim_ru(path: str, answer, english: set[str]):
    """Trim large Russian catalogue answers like the English ones."""
    if path == "/measures":
        return [m for m in answer if keep_ru(m, english)]
    if path.startswith("/data_sets/"):
        return {**answer, "measures": [m for m in answer.get("measures", []) if keep_ru(m, english)]}
    return answer


def main(russian_only: bool = False) -> None:
    """Record the requests and write index.json; with ``russian_only`` record RU_REQUESTS and add them to it."""
    OUT.mkdir(parents=True, exist_ok=True)
    index = json.loads((OUT / "index.json").read_text()) if russian_only else {}
    english = {m["code"] for m in json.loads((OUT / "03_measures.json").read_text())} if russian_only else set()
    plan = [] if russian_only else [(n, path, params) for n, (path, params) in enumerate(REQUESTS)]
    plan += [(n, path, params) for n, (path, params) in enumerate(RU_REQUESTS, start=len(REQUESTS))]
    with httpx.Client(base_url=BASE, timeout=120) as client:
        for n, path, params in plan:
            response = client.get(path, params=params)
            response.raise_for_status()
            suffix = "_ru" if params.get("lang") == "RU" else ""
            name = f"{n:02d}{path.replace('/', '_')}{suffix}.json"
            answer = response.json()
            answer = trim_ru(path, answer, english) if suffix else trim(path, answer)
            if path == "/measures" and not suffix:
                english = {m["code"] for m in answer}
            (OUT / name).write_text(json.dumps(answer, indent=1, ensure_ascii=False) + "\n")
            index[key(path, params)] = name
            print(response.request.url, "->", name)
    (OUT / "index.json").write_text(json.dumps(index, indent=1) + "\n")


if __name__ == "__main__":
    main(russian_only="--russian" in sys.argv[1:])
