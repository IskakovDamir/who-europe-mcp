# Changelog

All notable changes to this project are listed here. Versions follow [semantic versioning](https://semver.org/).

## 0.1.3

- The README, which PyPI shows as the package description, has an Evaluation section with this server's results in the agent evaluation [health-mcp-eval](https://github.com/IskakovDamir/health-mcp-eval) and a link to its results. No change to the code.

## 0.1.2

- `compute_years_of_life_lost` now returns a `source` block like every other tool: the deaths source (WHO Mortality Database files with their dates, request URL, retrieval time and terms, or a note that the caller supplied the deaths), the life table with its citation and where it was read, one combined citation, and the caveats. WHO's under-registration caveat for Central Asian countries now travels with the deaths into the YLL answer, and a caveat states that the YLL are computed by the server and are not a WHO publication.
- `deaths_source` stays in the answer for callers of 0.1.x and will be removed in 0.2.0; read `source` instead.

## 0.1.1

- The package description on PyPI now gives the PyPI install commands; version 0.1.0 still showed the earlier text saying that the package was not on PyPI yet. No change to the code.

## 0.1.0 (first release)

- Tools on the WHO/Europe data warehouse API (European Health for All database, European mortality database and the other WHO/Europe data sets): `list_datasets`, `search_measures`, `get_measure_metadata`, `get_measure_data`, `compare_countries` and `list_countries`, with explicit coverage and gaps in every answer.
- Tools on the raw files of the WHO Mortality Database, downloaded to the user's cache and never shipped: `get_deaths_by_age` (deaths by cause, sex and age group for every cause list the database uses, including ICD-9 lists and the condensed ICD-10 list 101) and `list_mortality_causes`.
- `compute_years_of_life_lost` with the WHO Global Health Estimates standard loss function read from WHO's own PDF, the GBD reference life table from a file the user downloads from IHME (tested on IHME's GBD 2023 file), or a table the caller supplies.
- Every answer carries a `source` block with the source, retrieval time and the caveats that WHO attaches to the data.
