# Changelog

All notable changes to this project are listed here. Versions follow [semantic versioning](https://semver.org/).

## 0.1.4

This release follows an audit of 0.1.3 on 2026-12-09 by an AI model (Claude) run as a separate reviewer. It starts with the answers that were wrong.

Wrong counts and wrong refusals that are fixed:

- A cause with a fourth character returned 0 deaths where a country reports the category at three characters. `get_deaths_by_age(country="FIN", year=2020, cause="U07.1-U07.2")` gave 0 with "No rows matched", while Finland holds its 558 COVID-19 deaths as `U07`, and `compute_years_of_life_lost` then said that the country reports no age breakdown. Both tools now refuse such a request and name the code to ask for with its death count. This concerns the 28 country-years that code COVID-19 as bare `U07`, 99,977 deaths in all: Bosnia and Herzegovina 2020 to 2024, Finland 2020 to 2024, Ireland 2020 to 2022, North Macedonia 2020 to 2024, Serbia 2020 to 2024 and Slovenia 2020 to 2024. The same rule applies to every category that a country reports at three characters, or at both lengths, so an ICD-10 request is answered only when the rows give it exactly. A range that covers a whole category, such as `U07` or `I21.0-I21.9`, counts the three-character rows.
- All causes for Portugal 2004 and 2005 returned 0 deaths, because list UE1 was mapped to an all-causes code that it does not have. Its code is CH00 (Table 10 of WHO's documentation), and the totals are 102,371 and 107,839. A country-year whose all-causes row is absent now gets an error that points to `list_mortality_causes`, where 0.1.3 returned a total of 0.
- Greece 2011 to 2013 were refused as having no deaths, although the ICD-9 file holds them (111,099; 116,668; 111,794). The ICD-9 file is now read for every year.
- The Netherlands 1996 to 1999 and Sweden 1997 and 1998 were refused, because their cause list 10M had no all-causes code and was treated as a condensed list. WHO's documentation calls it the "ICD10 3 and 4 (detailed) character list"; it is now read like lists 103 and 104.
- External causes that a country reports only as Y34 gave 0 or a small count without a warning: Slovakia 2007 returned 0 deaths for `X60-X84` and Bosnia and Herzegovina 2019 returned 7, while Y34 held 2,968 of 2,968 and 918 of 927 external-cause deaths. Where Y34 and Y349 hold more than half of the external-cause deaths of a country-year, an answer for a narrower external cause now carries WHO's sentence on these codes (under Table 9 of its documentation) with the counts, also in the YLL answer, and a request whose own count would be 0 is refused. This concerns 19 country-years: Montenegro 2000 to 2004 and 2006, Azerbaijan 2007, Slovakia 2006 and 2007, and Bosnia and Herzegovina 2011 and 2016 to 2024.
- In the condensed list 101, `U07.0` for Andorra 2020 returned the 81 COVID-19 deaths, because only three characters of the list's entries were compared. Entries that the list defines at four characters now stay apart, so `U07.0` returns 0 and `U07.1-U07.2` returns 81.
- In list 101, `C00-C97` was the sum of the listed malignant sub-items, which misses deaths that the Neoplasms row holds and no sub-item row holds. It is now Neoplasms (1026) minus Remainder of neoplasms (1047), as WHO's table of the list defines the two rows; a difference is used only when every row it subtracts is present in the data, and otherwise the sub-items are added. The same rule changes a few other ranges that end at a parent's edge, for example `C15-C97`. Turkmenistan 2013 changes from 2,471 to 2,472 and Turkmenistan 1999 from 1,116 to 1,820, the values of `HFAMDB_619`. Kazakhstan 2008 and 2010 and the Russian Federation 2015 to 2018 rise by one or two deaths and now lie that much above `HFAMDB_619`, which equals the sum of the sub-items in those six country-years. The other 94 country-years in list 101 do not change.
- `get_deaths_by_age(cause="")` returned a total of 0. An empty cause is now refused.
- After these fixes a sweep over all 1,984 country-years in WHO's ICD-9 and ICD-10 files for the countries the server reads compared the all-cause totals, for both sexes together and for each sex, with an independent parse of the files. All 1,984 match; 1,973 matched in 0.1.3.

Caveats and sources:

- The under-registration caveat follows WHO/Europe's note, which names the central Asian republics, the Caucasus countries and some countries in the Balkans region. It used to go only with Central Asian countries, and `list_mortality_causes` did not carry it. It now also goes with Armenia, Azerbaijan and Georgia and with the members of WHO/Europe's Western Balkans group (Albania, Bosnia and Herzegovina, Montenegro, North Macedonia and Serbia), in every tool that returns mortality data. The note names no countries, and the caveat says how the set was chosen.
- `retrieved_at` and the access date of the citation are now the time the data left WHO: the download time of the raw file, which is reused for 30 days, or the time a cached catalogue answer of the API was stored. They used to be the time of the tool call. The YLL answer gives the download time of WHO's life table PDF in `source.life_table.retrieved_at`.
- `get_measure_metadata` returns `lower_bound` and `upper_bound` for the YEAR dimension, with a note that they are bounds of the measure over all countries. It used to promise the years with data and return an empty list.

Errors and arguments:

- Sessions that share a cache directory no longer fail on a first download. Raw files, their metadata, extracts and the other cache files are written through a temporary file of their own and an atomic rename, and an error from the cache is reported as a message that asks to try the call again. In 0.1.3 the agent saw a bare "Error executing tool".
- `compute_years_of_life_lost` explains a group such as "0-4" with the WHO GHE table (give "0" and "1-4" as two rows), tells a cause without deaths from deaths that a country reports without ages, and refuses negative deaths. It reads the deaths before the life table.
- An unknown measure code together with a filter is answered with the "use search_measures" message. The API answers it with HTTP 400 about the COUNTRY attribute, which 0.1.3 passed on. Measure codes may have surrounding spaces.
- When a country has no deaths for a year, the error lists the years the country has in all files. For Turkmenistan in 2019 it used to say "no years"; it now gives 1981-1982 and 1985-2015.
- `get_measure_data` accepts a single year as a number (`years=2019`).
- A wrong value for `life_table` or `unspecified_age` gets a sentence that names the accepted values.

Changes in the shape of answers:

- `get_measure_data` returns 100 rows by default (500 before) and at most 1,000 (5,000 before). `note` says how many rows match and how to narrow the request or read on, and a field with the same value in every matching row is given once in `same_in_every_row` and left out of the rows. The call `get_measure_data(measure_code="HFAMDB_98")` shrinks from about 114,000 to about 18,000 characters.
- In `get_measure_metadata`, `dimensions.YEAR` has `lower_bound`, `upper_bound` and `note` in place of `values`.
- In `get_deaths_by_age`, `cause.top_codes` marks a code that is subtracted with `"subtracted": true`, `all_causes_total` is null when the all-causes row is absent, and `cause.matched` no longer speaks of three-character codes that were not counted, since such requests are refused.
- `list_countries` without a group names both requests in `source.request_url`.

For MCP clients and registries:

- The server reports its version in the initialize answer, every tool is annotated as read-only with a title, every parameter has a description in the input schema, and `sex`, `life_table` and `unspecified_age` are enumerations there.
- The package metadata declares the licence as the SPDX expression `MIT` with the licence file, lists Python 3.14, and names `pydantic` as a direct dependency. The tests run on Python 3.11 and 3.14.
- The issue forms ask for the version, the Python version, the tool, its arguments and the answer, and blank issues are allowed.

Known limits of 0.1.4, found by a second review of these fixes (an AI model run as a separate reviewer) and left for the next version:

- In list 101, a code whose row is absent from a country-year is counted as zero with a note, also where the parent row holds deaths that no sub-item row holds. Turkmenistan 1999 is the one such country-year: `C50` and ten other codes return 0 there, while the Neoplasms row holds 704 deaths outside the sub-item rows.
- The refusal for a category that a country reports at three characters looks at all sexes together, so a request with a sex filter can be refused although the rows of that sex answer it exactly (for example United Kingdom 2023, `I21.9`, females).
- A code written with its list, such as `103:U071`, is matched literally and returns 0 where the plain code `U07.1` is refused with the code to ask for.
- In a country-year where Y34 holds the external-cause deaths, a range that contains Y34 (for example `Y10-Y34`) returns all external causes together, with WHO's caveat.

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
