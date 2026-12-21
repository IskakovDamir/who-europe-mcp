# Release check: 0.1.5

Checked 2026-12-21 on macOS after the release workflow published 0.1.5 to PyPI (wheel uploaded 2026-12-21T01:59:28Z) and the registry workflow listed `io.github.IskakovDamir/who-europe-mcp` 0.1.5 as the latest active version in the official MCP registry (published 2026-12-21T01:59:50Z).

The files on PyPI have these SHA-256 digests:

| File | SHA-256 |
|---|---|
| `who_europe_mcp-0.1.5-py3-none-any.whl` | `9ea271a230c2800ee71a0acc2e52f2034f89c6d32092b4dc03560852496bc065` |
| `who_europe_mcp-0.1.5.tar.gz` | `8f7365da296ad6751fe431e5b0accddc54cd449ee71d91998209a15141e81c55` |

The wheel declares its licence as `MIT AND CC-BY-2.0 AND Unicode-3.0`, carries `LICENSE` and `NOTICE` as licence files, and holds the two data files under other licences that `NOTICE` names.

`uvx --refresh --from who-europe-mcp==0.1.5 who-europe-mcp` started the server from PyPI. It reports version 0.1.5 in its initialize answer and lists ten tools. An MCP client called each of the ten tools in one session, `search_measures` twice (once in English and once in Russian). Every call answered without an error and carried a top-level `source` block.

Values from the PyPI package that this version changed or added:

| Call | Answer |
|---|---|
| `get_deaths_by_age(country="GBR", year=2023, cause="I21.9", sex="FEMALE")` | 7,946 deaths (0.1.4 refused the request) |
| `get_data_quality(country="KAZ", years="2012-2013")` | ill-defined causes 22.2 % of deaths in 2012 (31,770) and 6.6 % in 2013 (9,005); a drift flag on R00-R99 from 2007 to 2012 and a step flag on G00-G99 from 2012 to 2013, where the cause list changed from 101 to 103 |
| `list_mortality_causes(country="Казахстан", year=2013, prefix="G93")` | the name resolved to KAZ through the Russian names of Unicode CLDR 49.0.0 |
| `compute_years_of_life_lost(country="Қазақстан", year=2019)` | the name resolved to KAZ through the Kazakh names of Unicode CLDR 49.0.0 |
| `list_countries(group="CARINFONET", language="ru")` | Russian short names from WHO/Europe's API, such as Казахстан and Кыргызстан |

Before the release, the 142 offline tests and the 20 live tests passed on the release commit, and CI passed on Python 3.11 and 3.14. The merge commit on `main` has the same tree as that commit. The known limits of 0.1.5 are listed in `CHANGELOG.md`.
