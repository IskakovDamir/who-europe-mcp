# First download with an empty cache: 2026-12-09

The 0.1.0 release check ran with caches that earlier development runs had already filled (see `release_check_0.1.0.md`), so it did not cover a first download. This check covers it for the code of 0.1.2 (commit `eed0f7f`), before the PyPI release.

The server ran from the repository over stdio with `WHO_EUROPE_MCP_CACHE_DIR` pointing at a new, empty directory, and an MCP client called every tool once with the arguments of the 0.1.0 release check. Every call answered without an error and carried a top-level `source` block.

| Tool | Seconds | What it downloaded on the first call |
|---|---|---|
| `list_datasets` | 1.2 | WHO/Europe API data sets and version |
| `search_measures` | 1.4 | WHO/Europe API measure list |
| `get_measure_metadata` | 0.9 | metadata of `HFAMDB_113` |
| `get_measure_data` | 1.1 | country groups, countries and the requested values |
| `compare_countries` | 0.4 | the requested values |
| `list_countries` | 0.3 | members of `CARINFONET` |
| `get_deaths_by_age` | 4.0 | `morticd10_part5.zip` from WHO (Kazakhstan, 2019, I20-I25: 10,784 deaths) |
| `list_mortality_causes` | 1.7 | nothing new; read the file above |
| `compute_years_of_life_lost` | 3.2 | WHO's GHE methods PDF (Kyrgyzstan, 2019, I20-I25: 206,883.02 YLL) |

The cache held 14,847,147 bytes after the run. The script is a small MCP client that is not part of the package; it lists the calls above, starts the server with the empty cache directory in its environment, and prints one line per call.
