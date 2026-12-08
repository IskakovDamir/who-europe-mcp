# Release check: 0.1.0

Checked 2026-12-08 (2026-12-08T16:14:57+00:00) on macOS after the release workflow published 0.1.0 to PyPI.

- `uvx --refresh --from who-europe-mcp==0.1.0 who-europe-mcp` started the server from PyPI, and an MCP client called every tool once with the arguments below.
- `uv pip install who-europe-mcp==0.1.0` into a fresh Python 3.12 virtual environment installed version 0.1.0, and the `who-europe-mcp` command ran.
- Data caches on this machine were already filled by earlier development runs, so the check covers the published package and not a first download.

| Tool | Arguments | Result | Source block |
|---|---|---|---|
| `list_datasets` | `{}` | answered | yes |
| `search_measures` | `{"query": "ischaemic heart disease", "limit": 3}` | answered | yes |
| `get_measure_metadata` | `{"measure_code": "HFAMDB_113"}` | answered | yes |
| `get_measure_data` | `{"measure_code": "HFAMDB_113", "countries": ["KAZ"], "years": "2019", "sex": ["ALL"]}` | answered | yes |
| `compare_countries` | `{"measure_code": "HFAMDB_113", "countries": ["KAZ", "KGZ", "UZB"], "year": 2019}` | answered | yes |
| `list_countries` | `{"group": "CARINFONET"}` | answered | yes |
| `get_deaths_by_age` | `{"country": "KAZ", "year": 2019, "cause": "I20-I25", "sex": "ALL"}` | answered | yes |
| `list_mortality_causes` | `{"country": "TJK", "year": 2019, "prefix": "I", "limit": 3}` | answered | yes |
| `compute_years_of_life_lost` | `{"country": "KGZ", "year": 2019, "cause": "I20-I25"}` | answered | no top-level `source`; the life table citation and `deaths_source` are in the answer |
