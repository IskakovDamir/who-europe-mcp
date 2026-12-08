# Changelog

All notable changes to this project are listed here. Versions follow [semantic versioning](https://semver.org/).

## 0.1.1

- The package description on PyPI now gives the PyPI install commands; version 0.1.0 still showed the earlier text saying that the package was not on PyPI yet. No change to the code.

## 0.1.0 (first release)

- Tools on the WHO/Europe data warehouse API (European Health for All database, European mortality database and the other WHO/Europe data sets): `list_datasets`, `search_measures`, `get_measure_metadata`, `get_measure_data`, `compare_countries` and `list_countries`, with explicit coverage and gaps in every answer.
- Tools on the raw files of the WHO Mortality Database, downloaded to the user's cache and never shipped: `get_deaths_by_age` (deaths by cause, sex and age group for every cause list the database uses, including ICD-9 lists and the condensed ICD-10 list 101) and `list_mortality_causes`.
- `compute_years_of_life_lost` with the WHO Global Health Estimates standard loss function read from WHO's own PDF, the GBD reference life table from a file the user downloads from IHME (tested on IHME's GBD 2023 file), or a table the caller supplies.
- Every answer carries a `source` block with the source, retrieval time and the caveats that WHO attaches to the data.
