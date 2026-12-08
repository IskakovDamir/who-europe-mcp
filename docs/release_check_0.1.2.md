# Release check: 0.1.2

Checked 2026-12-09 on macOS after the release workflow published 0.1.2 to PyPI (wheel uploaded 2026-12-08T21:59:31Z) and the registry workflow listed `io.github.IskakovDamir/who-europe-mcp` 0.1.2 as the latest active version in the official MCP registry.

`uvx --refresh --from who-europe-mcp==0.1.2 who-europe-mcp` started the server from PyPI, and an MCP client called every tool once with the arguments of the 0.1.0 release check. Every call answered without an error and carried a top-level `source` block, now including `compute_years_of_life_lost` (Kyrgyzstan, 2019, I20-I25: 206,883.02 YLL; `source.dataset` "Years of life lost from WHO Mortality Database (raw data files) with the who_ghe life table").

The first download with an empty cache was checked on the same code before the release (`clean_cache_check_2026-12-09.md`).
